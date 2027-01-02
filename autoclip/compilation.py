"""Weekly long-form compilation: the week's best clips as one 16:9 countdown video (8-12 min).

Usage:
  python -m autoclip.compilation --dry-run --out out/compilation   # render only, no upload, state untouched
  python -m autoclip.compilation                                 # render + upload (weekly GitHub run)

Reuses the Shorts pipeline: Twitch listing/download (source.py), transcription (edit.transcribe),
blocklist and title cleaning (common.py), transcript de-duplication (dedupe.py), face precheck (faces.py),
source-caption masking (source_captions.py), YouTube upload (youtube.py) and the upload log (uploadlog.py).
"""
import argparse, datetime, json, math, os, re, shutil, subprocess, sys, time, traceback

from .common import ROOT, FONT_DIR, Blocklist, append_log, clean_text, load_config, load_state, log, title_is_weak, utcnow
from .source import download_clip, list_clips
from .edit import duration_of, probe, transcribe, ass_time, ass_escape, single_caption_words
from .metadata import transcript_text, phrase_from_transcript
from .dedupe import find_duplicate, _grams
from .uploadlog import append_upload_record, UPLOADS_JSONL
from .notify import notify

W, H, FPS = 1920, 1080, 30
LOGO = os.path.join(ROOT, "branding", "logo.png")
ANTON = os.path.join(FONT_DIR, "Anton-Regular.ttf")
INTRO_S, OUTRO_S, CARD_S = 4.0, 6.0, 1.6
DEFAULTS = {
    "enabled": True,
    "min_minutes": 8.0,          # 8+ minutes allows mid-roll ads
    "max_minutes": 12.0,
    "max_clips": 18,             # more clips are added (up to this) until the video reaches min_minutes
    "target_clips": 15,
    "min_clips": 6,
    "candidates_per_streamer": 40,
    "max_candidates_to_check": 30,
    "min_clip_seconds": 12,
    "max_clip_seconds": 60.5,
    "lacy_share": 0.70,          # Lacy majority, like the Shorts mix
    "preset": "veryfast",
    "crf": 21,
    "loudness_lufs": -14,
}
MIN_OWN_AGE_HOURS = 24

STREAMER_LINKS = {"lacy": "https://www.twitch.tv/lacy", "yourragegaming": "https://www.twitch.tv/yourragegaming"}
CAMPAIGN_TAGS = {"lacy": "#Lacy", "yourragegaming": "#YourRAGE"}


def ccfg(cfg):
    c = dict(DEFAULTS)
    c.update(cfg.get("compilation") or {})
    return c


def run_ff(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + p.stderr.strip()[-800:])
    return p


def has_audio(path):
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


# ---------------------------------------------------------------- selection

def slug_of(url):
    m = re.search(r"/clip/([^/?#]+)", str(url or ""))
    return m.group(1) if m else None


def own_performance(state):
    """slug -> views of our own Short made from that Twitch clip (from state/style_stats.json)."""
    try:
        from .learning import read_uploads, video_id, stats_path
        stats = {}
        if os.path.exists(stats_path()):
            stats = (json.load(open(stats_path(), encoding="utf-8")).get("videos") or {})
    except Exception as e:
        log(f"compilation: own performance unavailable ({e})")
        return {}
    pairs = []
    for slug, v in (state.get("used") or {}).items():
        if isinstance(v, dict) and v.get("status") == "posted":
            pairs.append((slug_of(v.get("source")) or slug, video_id(v.get("youtube"))))
    for r in read_uploads():
        if r.get("type") == "long":
            continue
        pairs.append((slug_of(r.get("source")), r.get("video_id") or video_id(r.get("youtube"))))
    out = {}
    for slug, vid in pairs:
        if slug and vid and vid in stats and "views" in stats[vid]:
            # Very new Shorts (a few hours old) have no meaningful view count yet.
            if float(stats[vid].get("age_hours") or 0) < MIN_OWN_AGE_HOURS:
                continue
            out[slug] = max(out.get(slug, 0), int(stats[vid]["views"]))
    return out


def previously_compiled():
    slugs = set()
    if os.path.exists(UPLOADS_JSONL):
        for line in open(UPLOADS_JSONL, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("type") == "long":
                slugs.update(r.get("clips") or [])
    return slugs


def list_week_clips(cfg, cc):
    out, seen = [], set()
    for s in cfg["streamers"]:
        if not s.get("enabled", True):
            continue
        for c in list_clips(s["login"], "7d", int(cc["candidates_per_streamer"])):
            if c["slug"] in seen:
                continue
            seen.add(c["slug"])
            if not (float(cc["min_clip_seconds"]) <= c["duration"] <= float(cc["max_clip_seconds"])):
                continue
            c["display"] = s.get("display") or s["login"]
            out.append(c)
    return out


def rank_candidates(clips, own, compiled=()):
    """Clips we posted as Shorts are ranked by our views first; the rest by Twitch views.
    Clips used in an earlier compilation go last."""
    def key(c):
        mine = own.get(c["slug"])
        return (c["slug"] in compiled, 0 if mine is not None else 1, -(mine if mine is not None else 0), -c["views"])
    return sorted(clips, key=key)


def streamer_targets(ranked, cc, n):
    """How many clips per streamer: Lacy gets about lacy_share, others share the rest."""
    logins = []
    for c in ranked:
        if c["login"] not in logins:
            logins.append(c["login"])
    targets = {}
    if "lacy" in logins:
        targets["lacy"] = int(math.ceil(n * float(cc["lacy_share"])))
    others = [l for l in logins if l != "lacy"]
    rest = n - targets.get("lacy", 0)
    for i, l in enumerate(others):
        targets[l] = rest // len(others) + (1 if i < rest % len(others) else 0)
    return targets


def similar(text_a, text_b):
    a, b = _grams(text_a), _grams(text_b)
    if not a or not b:
        return False
    shared = len(a & b)
    return shared >= 6 and shared / min(len(a), len(b)) >= 0.35


SENSITIVE = re.compile(r"\b(autis\w*|down syndrome|suicid\w*|rape\w*)\b", re.I)


GENERIC_CAPTIONS = ["Chat lost it here", "No one expected this", "Wait for it...", "This got out of hand",
                    "Pure chaos", "Watch till the end", "Things escalated quickly", "An instant classic",
                    "Nobody saw this coming", "The timing was perfect"]


def rough_caption(t):
    """True when a caption reads like an incomplete or rough transcript fragment."""
    words = re.findall(r"[a-zA-Z']+", t.lower())
    if len(words) < 3:
        return True
    if t.rstrip().endswith(("...", "..")):
        return True
    dangling = {"and", "but", "the", "a", "to", "i", "also", "you", "is", "about", "of", "so", "that", "then",
                "my", "your", "he", "she", "it", "we", "they", "or", "if", "with", "for", "in", "on", "at"}
    if words[-1] in dangling or words[0] in {"and", "but", "or"}:
        return True
    if re.search(r"[?!]\s+\w", t):          # two sentences glued together, e.g. "Swear How? got a crack"
        return True
    if "?" in t and not t.rstrip().endswith("?"):
        return True
    return False


def transcript_caption(segments, max_words=7):
    """Short caption from the clip's first confident sentence, cut at a sentence end when possible."""
    words = [w for s in segments for w in s.get("words", []) if float(w.get("p", 1)) >= 0.5]
    picked = []
    for w in words:
        tok = clean_text(w["word"])
        if not tok:
            continue
        picked.append(tok)
        if len(picked) >= 3 and re.search(r"[.!?]$|\.\.\.$", w["word"].strip()):
            break
        if len(picked) >= max_words:
            break
    t = clean_text(" ".join(picked)).strip(" .,!?")
    ended = bool(picked) and bool(re.search(r"[.!?]$|\.\.\.$", picked[-1] + ("" if not words else "")))
    if len(t.split()) < 3 or SENSITIVE.search(t) or rough_caption(t):
        return ""
    return t


def context_caption(clip, segments):
    t = clean_text(clip.get("title", ""))
    if title_is_weak(t) or len(t) < 6 or not re.search(r"[a-zA-Z]{3}", t):
        t = transcript_caption(segments) or f"{clip.get('display', '')} moment"
    t = t.strip(" .")
    if SENSITIVE.search(t):
        t = f"{clip.get('display', '')} moment"
    if len(t) > 48:
        t = t[:48].rsplit(" ", 1)[0] + "..."
    return t[:1].upper() + t[1:]


def select_clips(cfg, cc, state, work, blocklist, model_name, ignore_previous=False):
    own = own_performance(state)
    compiled = set() if ignore_previous else previously_compiled()
    ranked = rank_candidates(list_week_clips(cfg, cc), own, compiled)
    log(f"compilation: {len(ranked)} clips from the last 7 days; own-Short performance known for "
        f"{sum(1 for c in ranked if c['slug'] in own)}")
    n_target = int(cc.get("target_clips", 15))
    n_max = max(n_target, int(cc["max_clips"]))
    targets = streamer_targets(ranked, cc, n_target)
    max_total = float(cc["max_minutes"]) * 60 - INTRO_S - OUTRO_S
    min_total = float(cc["min_minutes"]) * 60 - INTRO_S - OUTRO_S
    chosen, checked, rejected = [], 0, []
    counts = {}

    def total():
        return sum(c["use_dur"] for c in chosen) + CARD_S * max(0, len(chosen) - 1) + CARD_S

    queues = {}
    for c in ranked:
        queues.setdefault(c["login"], []).append(c)
    order = sorted(queues, key=lambda l: (l != "lacy", l))
    # Pass 1 respects the streamer mix; pass 2 fills from anyone if the mix or length can't be met.
    for strict in (True, False):
        progressed = True
        while progressed and len(chosen) < n_max and checked < int(cc["max_candidates_to_check"]):
            progressed = False
            for login in order:
                if len(chosen) >= n_max or checked >= int(cc["max_candidates_to_check"]):
                    break
                if strict and len(chosen) < n_target and counts.get(login, 0) >= targets.get(login, 0):
                    continue
                if not strict and total() >= min_total and len(chosen) >= int(cc["min_clips"]):
                    break
                while queues[login]:
                    clip = queues[login].pop(0)
                    label = f"{login}/{clip['slug']}"
                    if blocklist.hits(clip["title"]):
                        rejected.append((label, "title blocklist")); continue
                    checked += 1
                    progressed = True
                    try:
                        src = download_clip(clip["url"], os.path.join(work, clip["slug"]))
                    except Exception as e:
                        rejected.append((label, f"download failed: {str(e)[:80]}")); continue
                    if (cfg.get("quality") or {}).get("face_gate", True):
                        try:
                            from .faces import analyse
                            pre = analyse(src, count=6)
                            visible = sum(1 for f in pre["frames"] if f["faces"])
                            if not pre["frames"] or visible <= 2:
                                rejected.append((label, f"face quality ({visible}/{len(pre['frames'])})"))
                                continue
                        except Exception as e:
                            log(f"compilation: face precheck unavailable for {label}: {e}")
                    try:
                        segments = transcribe(src, model_name)
                    except Exception as e:
                        rejected.append((label, f"transcription failed: {str(e)[:80]}")); continue
                    text = transcript_text(segments)
                    if blocklist.hits(text):
                        rejected.append((label, "transcript blocklist")); continue
                    if sum(len(s.get("words", [])) for s in segments) < 3:
                        rejected.append((label, "almost no speech")); continue
                    dup = find_duplicate(text, login, state)
                    # Clips already posted as Shorts are fine here; only repeats inside this compilation are skipped.
                    if any(similar(text, c["transcript"]) for c in chosen if c["login"] == login):
                        rejected.append((label, f"duplicate moment ({dup or 'another selected clip'})")); continue
                    dur = duration_of(src)
                    use = min(dur, 60.0)
                    if total() + use + CARD_S > max_total:
                        # try to trim a long clip to fit; otherwise skip it
                        room = max_total - total() - CARD_S
                        if room >= 20:
                            use = room
                        else:
                            rejected.append((label, "would exceed max length")); continue
                    chosen.append(dict(clip, src=src, segments=segments, transcript=text, use_dur=use,
                                       own_views=own.get(clip["slug"]), context=context_caption(clip, segments),
                                       previously_posted_short=dup))
                    counts[login] = counts.get(login, 0) + 1
                    log(f"compilation: picked {label} ({use:.1f}s, twitch {clip['views']} views, "
                        f"own {own.get(clip['slug'])}); total {total():.0f}s, {len(chosen)} clips")
                    break
            if total() >= min_total and len(chosen) >= n_target:
                break
        if total() >= min_total and len(chosen) >= int(cc["min_clips"]):
            break
    for label, why in rejected:
        log(f"compilation: skipped {label}: {why}")
    return chosen, {"checked": checked, "rejected": rejected, "total_clip_seconds": round(total(), 1)}


def countdown_order(chosen):
    """Worst-to-best so the video counts down to #1.

    Base score: Twitch views relative to the best clip of the same streamer in this compilation.
    Clips whose own Short has views form the top group (toward #1), ordered by our Short views;
    a Short with 0 views gets no boost.
    """
    top = {}
    for c in chosen:
        top[c["login"]] = max(top.get(c["login"], 0), c["views"])
    best_own = max([c["own_views"] for c in chosen if c.get("own_views")] or [0])

    def score(c):
        base = c["views"] / top[c["login"]] if top.get(c["login"]) else 0
        if c.get("own_views") and best_own:
            # Proven on our channel: ranks in the top group, ordered by our Short views.
            return 1.0 + c["own_views"] / best_own
        return base
    return sorted(chosen, key=score)


# ---------------------------------------------------------------- rendering

ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Anton,72,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,6,3,2,80,80,70,1
Style: Rank,Anton,120,&H0000E6FF,&H000000FF,&H00101010,&HC0101010,0,0,0,0,100,100,1,0,3,10,0,7,0,0,0,1
Style: Ctx,Anton,58,&H00FFFFFF,&H000000FF,&H00101010,&HC0101010,0,0,0,0,100,100,2,0,3,12,0,7,0,0,0,1
Style: Who,Anton,44,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,4,2,9,0,0,0,1
Style: Card,Anton,230,&H0000E6FF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,2,0,1,10,6,5,60,60,0,1
Style: CardSub,Anton,70,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,2,0,1,6,3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def caption_events(words, duration, max_words=5):
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > 0.8
                    or cur[-1]["word"].endswith((".", "!", "?", ","))):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    ev = []
    for i, c in enumerate(chunks):
        st, en = c[0]["start"], c[-1]["end"] + 0.15
        if i + 1 < len(chunks):
            en = min(en, chunks[i + 1][0]["start"])
        en = min(en, duration)
        if en <= st:
            continue
        text = " ".join(w["word"] for w in c).upper()
        ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{ass_escape(text)}")
    return ev


def clip_ass(clip, rank, duration):
    words = []
    for s in clip["segments"]:
        for w in s.get("words", []):
            if w["start"] < duration and w["end"] > 0:
                words.append({"start": max(0.0, w["start"]), "end": min(duration, w["end"]), "word": w["word"]})
    words = single_caption_words(words)
    ev = [f"Dialogue: 1,{ass_time(0)},{ass_time(duration)},Rank,,0,0,0,,{{\\pos(60,40)\\fad(250,0)}}#{rank}",
          f"Dialogue: 1,{ass_time(0)},{ass_time(duration)},Ctx,,0,0,0,,{{\\pos(250,78)\\fad(250,0)}}{ass_escape(clip['context'])}",
          f"Dialogue: 1,{ass_time(0)},{ass_time(duration)},Who,,0,0,0,,{{\\pos(1860,50)}}{ass_escape(clip['display'])} clip"]
    ev += caption_events(words, duration)
    return ASS_HEADER + "\n".join(ev) + "\n", len(words)


def esc_path(p):
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-video_track_timescale", "30000"]


def render_clip(clip, rank, out, cfg, cc):
    dur = float(clip["use_dur"])
    ass_path = out + ".ass"
    text, n_words = clip_ass(clip, rank, dur)
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(text)
    src = clip["src"]
    inputs = ["-i", src]
    if not has_audio(src):
        inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    base = (f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}")
    parts = [f"[0:v]{base}[sc0]"]
    last = "sc0"
    quality = cfg.get("quality") or {}
    if quality.get("enabled", True) and quality.get("hide_source_captions", True):
        try:
            from .source_captions import detect_source_captions, blur_filter
            info = probe(src)
            vs = [s for s in info["streams"] if s.get("codec_type") == "video"][0]
            sw, sh = vs["width"], vs["height"]
            streamer_cfg = next((s for s in cfg.get("streamers", []) if s.get("login") == clip["login"]), {})
            bands = streamer_cfg.get("source_caption_bands") if sw > sh else None
            intervals, _ = detect_source_captions(src, configured=bands)
            if intervals and (sw, sh) != (W, H):
                fx, fy = W / sw, H / sh
                intervals = [dict(iv, box=[iv["box"][0]*fx, iv["box"][1]*fy, iv["box"][2]*fx, iv["box"][3]*fy])
                             for iv in intervals]
            if intervals:
                bp, last = blur_filter(intervals, W, H)
                parts += bp
        except Exception as e:
            log(f"compilation: source caption masking skipped for {clip['slug']}: {e}")
    fade_out = max(0.0, dur - 0.25)
    parts.append(f"[{last}]ass='{esc_path(ass_path)}':fontsdir='{FONT_DIR}',"
                 f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.3f}:d=0.25,format=yuv420p[v]")
    amap = "0:a:0" if has_audio(src) else "1:a:0"
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-t", f"{dur:.3f}", "-filter_complex", ";".join(parts),
           "-map", "[v]", "-map", amap, "-af",
           f"aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.15,afade=t=out:st={fade_out:.3f}:d=0.25,apad",
           "-t", f"{dur:.3f}", *ENC, out]
    run_ff(cmd)
    return {"words": n_words}


def dt(text, size, color, x, y, extra=""):
    tf = dt.files
    path = tf + f"_{len(dt.n)}.txt"
    dt.n.append(1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return (f"drawtext=fontfile='{ANTON}':textfile='{esc_path(path)}':fontsize={size}:fontcolor={color}:"
            f"x={x}:y={y}:borderw=4:bordercolor=black{extra}")


def render_card(out, seconds, lines, tmp, logo_h=300, logo_y=90):
    """Branded card: dark background, logo, text lines [(text, size, color, y)], silent audio."""
    dt.files = os.path.join(tmp, "txt")
    filters = [f"[1:v]scale=-1:{logo_h}[lg]", f"[0:v][lg]overlay=(W-w)/2:{logo_y}[b0]"]
    last = "b0"
    for i, (text, size, color, y) in enumerate(lines):
        filters.append(f"[{last}]" + dt(text, size, color, "(w-text_w)/2", y) + f"[b{i+1}]")
        last = f"b{i+1}"
    filters.append(f"[{last}]fade=t=in:st=0:d=0.3,fade=t=out:st={seconds-0.3:.2f}:d=0.3,format=yuv420p[v]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", f"{seconds}", "-i", f"color=c=0x0d0d14:s={W}x{H}:r={FPS}",
           "-loop", "1", "-t", f"{seconds}", "-i", LOGO, "-f", "lavfi", "-t", f"{seconds}", "-i", "anullsrc=r=48000:cl=stereo",
           "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "2:a", "-t", f"{seconds}", *ENC, out]
    run_ff(cmd)


def render_rank_card(out, rank, clip, tmp):
    render_card(out, CARD_S, [(f"#{rank}", 300, "0xFFE600", 470),
                              (clip["context"], 64, "white", 830)], tmp, logo_h=170, logo_y=60)


def concat(parts, out, tmp):
    lst = os.path.join(tmp, "concat.txt")
    with open(lst, "w") as f:
        for p in parts:
            f.write("file '" + os.path.abspath(p).replace("'", "'\\''") + "'\n")
    run_ff(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])


def loudnorm(src, out, target=-14.0):
    """Two-pass EBU R128 loudness normalisation."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af",
                        f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr, re.S)
    af = f"loudnorm=I={target}:TP=-1.5:LRA=11"
    if m:
        d = json.loads(m.group(0))
        af += (f":measured_I={d['input_i']}:measured_TP={d['input_tp']}:measured_LRA={d['input_lra']}:"
               f"measured_thresh={d['input_thresh']}:offset={d['target_offset']}:linear=true")
    run_ff(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v", "-map", "0:a", "-c:v", "copy",
            "-af", af + ",aresample=48000", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-map_metadata", "-1", "-movflags", "+faststart", out])


def render_compilation(ordered, out_dir, cfg, cc, week_label):
    tmp = os.path.join(out_dir, "parts")
    os.makedirs(tmp, exist_ok=True)
    dt.n = []
    n = len(ordered)
    parts, timeline, t = [], [], 0.0
    intro = os.path.join(tmp, "00_intro.mp4")
    render_card(intro, INTRO_S, [("TOP CLIPS OF THE WEEK", 120, "0xFFE600", 470),
                                 (f"COUNTDOWN: #{n} TO #1", 80, "white", 640),
                                 (week_label, 54, "white", 770)], tmp)
    parts.append(intro); timeline.append(("Intro", 0.0)); t += duration_of(intro)
    for i, clip in enumerate(ordered):
        rank = n - i
        if i > 0:
            card = os.path.join(tmp, f"{i:02d}_card.mp4")
            render_rank_card(card, rank, clip, tmp)
            parts.append(card); t += duration_of(card)
        seg = os.path.join(tmp, f"{i:02d}_clip.mp4")
        render_clip(clip, rank, seg, cfg, cc)
        timeline.append((f"#{rank} {clip['context']} ({clip['display']})", t))
        parts.append(seg); t += duration_of(seg)
        log(f"compilation: rendered #{rank} {clip['login']}/{clip['slug']}")
    outro = os.path.join(tmp, "99_outro.mp4")
    render_card(outro, OUTRO_S, [("SUBSCRIBE", 170, "0xFFE600", 450),
                                 ("FOR NEW CLIPS EVERY DAY", 80, "white", 670),
                                 ("CLUTCH CLIPS GAMING", 60, "white", 790)], tmp)
    parts.append(outro); timeline.append(("Subscribe", t))
    raw = os.path.join(tmp, "joined.mp4")
    concat(parts, raw, tmp)
    final = os.path.join(out_dir, "compilation.mp4")
    loudnorm(raw, final, float(cc["loudness_lufs"]))
    shutil.rmtree(tmp, ignore_errors=True)
    return final, timeline


# ---------------------------------------------------------------- metadata + thumbnail

TITLE_TEMPLATES = [
    "Lacy's Craziest Moments This Week #{n}",
    "Top {k} Lacy & YourRAGE Moments This Week",
    "Lacy's Most Unhinged Moments Ranked (Week {n})",
    "Top {k} Stream Moments This Week: Lacy & YourRAGE",
    "Lacy & YourRAGE Best Moments This Week #{n}",
    "Ranking Lacy's Funniest Moments This Week (Top {k})",
]


def chapter_time(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}" if t < 3600 else f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def make_compilation_metadata(ordered, timeline, now=None):
    now = now or utcnow()
    week = now.isocalendar()[1]
    k = len(ordered)
    logins = []
    for c in ordered:
        if c["login"] not in logins:
            logins.append(c["login"])
    title = TITLE_TEMPLATES[week % len(TITLE_TEMPLATES)].format(n=week, k=k)
    if "lacy" not in logins:
        title = f"Top {k} Stream Moments This Week #{week}"
    title = title[:100]
    chapters = [f"{chapter_time(t)} {name}" for name, t in timeline]
    credits = []
    for l in logins:
        disp = next(c["display"] for c in ordered if c["login"] == l)
        credits.append(f"{disp}: {STREAMER_LINKS.get(l, 'https://www.twitch.tv/' + l)}")
    tags_h = [CAMPAIGN_TAGS[l] for l in logins if l in CAMPAIGN_TAGS]
    desc = "\n".join([
        f"The top {k} moments from this week's streams, counted down from #{k} to #1.",
        "",
        "Chapters:",
        *chapters,
        "",
        "All clips belong to the original streamers. Watch them live:",
        *credits,
        "",
        "Subscribe to Clutch Clips Gaming for new clips every day.",
        "",
        " ".join(tags_h + ["#gaming", "#twitchclips", "#funnymoments"]),
    ])
    tags = ["clutch clips gaming", "best moments", "top 10", "weekly compilation", "funny moments",
            "twitch clips", "streamer highlights", "gaming"]
    for c in ordered:
        if c["display"] not in tags:
            tags = [c["display"], c["display"] + " clips"] + tags
    return {"title": title, "description": desc[:4900], "tags": tags[:30],
            "hashtags": tags_h + ["#gaming", "#twitchclips"]}


def make_thumbnail(video, ordered, timeline, out):
    """1280x720 thumbnail: a frame from the #1 clip, darkened, with logo and big title text."""
    import cv2
    n = len(ordered)
    t1 = next((t for name, t in timeline if name.startswith("#1 ")), max(0.0, duration_of(video) - OUTRO_S - 5))
    best = None
    for off in (2.0, 4.0, 6.0, 8.0, 1.0):
        cap = cv2.VideoCapture(video)
        cap.set(cv2.CAP_PROP_POS_MSEC, (t1 + off) * 1000)
        ok, frame = cap.read()
        cap.release()
        if ok and frame is not None:
            if best is None or frame.std() > best.std():
                best = frame
    tmp = out + ".base.jpg"
    if best is None:
        best = __import__("numpy").zeros((H, W, 3), dtype="uint8")
    cv2.imwrite(tmp, cv2.resize(best, (1280, 720)))
    dt.files = out + "_txt"
    dt.n = []
    logo = cv2.imread(LOGO)
    filters = ["[0:v]eq=brightness=-0.06:saturation=1.25[bg]", "[1:v]scale=-1:150[lg]", "[bg][lg]overlay=30:25[a]",
               "[a]" + dt(f"TOP {n}", 190, "0xFFE600", "w-text_w-50", "330") + "[b]",
               "[b]" + dt("MOMENTS THIS WEEK", 80, "white", "w-text_w-50", "540") + "[c]",
               "[c]drawbox=x=0:y=690:w=iw:h=30:color=0xFFE600:t=fill[v]"]
    run_ff(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-i", LOGO, "-filter_complex", ";".join(filters),
            "-map", "[v]", "-frames:v", "1", "-q:v", "3", out])
    os.remove(tmp)
    for f in os.listdir(os.path.dirname(out) or "."):
        if f.startswith(os.path.basename(dt.files) + "_"):
            os.remove(os.path.join(os.path.dirname(out) or ".", f))
    return out


# ---------------------------------------------------------------- checks, upload, main

def check_compilation(path, cc):
    from .qa import audio_check, is_black
    import cv2
    reasons = []
    info = probe(path)
    dur = float(info["format"]["duration"])
    vs = [s for s in info["streams"] if s.get("codec_type") == "video"]
    if not vs or (vs[0]["width"], vs[0]["height"]) != (W, H):
        reasons.append("not 1920x1080")
    if dur < float(cc["min_minutes"]) * 60 - 1:
        reasons.append(f"shorter than {cc['min_minutes']} min ({dur:.0f}s)")
    if dur > float(cc["max_minutes"]) * 60 + 5:
        reasons.append(f"longer than {cc['max_minutes']} min ({dur:.0f}s)")
    au = audio_check(path, dur)
    if not au["passed"]:
        reasons.append(au["reason"])
    black = 0
    cap = cv2.VideoCapture(path)
    for i in range(20):
        cap.set(cv2.CAP_PROP_POS_MSEC, dur * (i + .5) / 20 * 1000)
        ok, fr = cap.read()
        if ok and is_black(fr):
            black += 1
    cap.release()
    if black > 3:
        reasons.append(f"{black}/20 sampled frames are black")
    return {"passed": not reasons, "reasons": reasons, "duration": round(dur, 2), "audio": au, "black_frames": black}


def already_done_this_week(now):
    if not os.path.exists(UPLOADS_JSONL):
        return False
    wk = now.isocalendar()[:2]
    for line in open(UPLOADS_JSONL, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("type") == "long" and r.get("video_id"):
            try:
                t = datetime.datetime.fromisoformat(r.get("uploaded_at"))
            except (TypeError, ValueError):
                continue
            if t.isocalendar()[:2] == wk:
                return True
    return False


def set_thumbnail(yt, vid, path):
    try:
        from googleapiclient.http import MediaFileUpload
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(path, mimetype="image/jpeg")).execute()
        return "set"
    except Exception as e:
        log(f"compilation: custom thumbnail not set ({str(e)[:200]}); continuing")
        return "skipped: " + str(e)[:150]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="render only; no upload, no state changes")
    ap.add_argument("--out", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--force", action="store_true", help="make a compilation even if one was uploaded this week")
    a = ap.parse_args()
    t0 = time.time()
    cfg = load_config(a.config)
    cc = ccfg(cfg)
    state = load_state()
    now = utcnow()
    if not cc.get("enabled", True):
        log("compilation disabled in config"); return 0
    if not a.dry_run and not a.force and already_done_this_week(now):
        log("a compilation was already uploaded this week; nothing to do"); return 0
    out_dir = a.out or os.path.join(ROOT, "out", "compilation-" + now.strftime("%Y%m%d-%H%M"))
    work = os.path.join(out_dir, "work")
    os.makedirs(work, exist_ok=True)
    model_name = os.environ.get("WHISPER_MODEL") or cfg["render"].get("whisper_model", "small.en")

    yt = None
    if not a.dry_run:
        from . import youtube
        yt = youtube.youtube_client()
        cid, ctitle = youtube.check_channel(yt)
        expected = os.environ.get("YT_EXPECTED_CHANNEL_ID", "").strip()
        log(f"uploading to channel: {ctitle} ({cid})")
        if expected and cid != expected:
            log(f"token belongs to channel {cid}, expected {expected}; refusing to upload")
            return 2

    chosen, sel = select_clips(cfg, cc, state, work, Blocklist(), model_name)
    if len(chosen) < int(cc["min_clips"]):
        log(f"compilation: only {len(chosen)} usable clips; skipping this week")
        return 0 if a.dry_run else 1
    ordered = countdown_order(chosen)
    n_all = len(ordered)
    for i, c in enumerate(ordered):
        rank = n_all - i
        if rough_caption(c["context"]) or c["context"].lower().endswith(" moment"):
            c["context"] = GENERIC_CAPTIONS[(rank + n_all) % len(GENERIC_CAPTIONS)]
    seen = set()
    for i, c in enumerate(ordered):
        if c["context"] in seen:
            c["context"] = next(g for g in GENERIC_CAPTIONS if g not in seen)
        seen.add(c["context"])
    from .metadata import is_generic, specific_quote
    for i, c in enumerate(ordered):
        if is_generic(c["context"]):
            quote = specific_quote(c.get("segments") or [])
            name = c.get("display") or c.get("login") or ""
            specific = f'{name}: "{quote}"' if quote and name else ""
            if specific and not is_generic(specific) and specific not in seen:
                replacement = specific
            else:
                replacement = next((g for g in GENERIC_CAPTIONS[1:] + GENERIC_CAPTIONS[:1]
                                    if not is_generic(g) and g not in seen), f"{name} on stream".strip())
            c["context"] = replacement
            seen.add(replacement)
    week_label = "WEEK OF " + (now - datetime.timedelta(days=now.weekday())).strftime("%b %d, %Y").upper()
    video, timeline = render_compilation(ordered, out_dir, cfg, cc, week_label)
    meta = make_compilation_metadata(ordered, timeline, now)
    thumb = make_thumbnail(video, ordered, timeline, os.path.join(out_dir, "thumbnail.jpg"))
    qa = check_compilation(video, cc)
    summary = {"dry_run": a.dry_run, "file": video, "thumbnail": thumb, "title": meta["title"],
               "clips": [{"rank": len(ordered) - i, "slug": c["slug"], "streamer": c["login"],
                          "seconds": round(c["use_dur"], 1), "twitch_views": c["views"], "own_views": c["own_views"],
                          "context": c["context"]} for i, c in enumerate(ordered)],
               "chapters": [f"{chapter_time(t)} {n}" for n, t in timeline], "qa": qa,
               "selection": {"checked": sel["checked"], "rejected": sel["rejected"]},
               "bytes": os.path.getsize(video), "seconds": round(time.time() - t0, 1)}
    with open(os.path.join(out_dir, "compilation.metadata.txt"), "w", encoding="utf-8") as f:
        f.write(f"TITLE:\n{meta['title']}\n\nDESCRIPTION:\n{meta['description']}\n\nTAGS:\n{', '.join(meta['tags'])}\n")
    if not qa["passed"]:
        log("compilation QA failed: " + "; ".join(qa["reasons"]))

    if not a.dry_run and qa["passed"]:
        from . import youtube
        ucfg = dict(cfg.get("uploads", {}), category_id="20", privacy_status="public", made_for_kids=False)
        try:
            vid, _ = youtube.upload(yt, video, meta, ucfg)
        except Exception as e:
            log(f"compilation upload failed: {e}")
            notify(f"Weekly compilation upload failed: {str(e)[:200]}", priority="high", tags="warning")
            return 1
        url = f"https://www.youtube.com/watch?v={vid}"
        thumb_status = set_thumbnail(yt, vid, thumb)
        privacy = youtube.video_privacy(yt, vid)
        at = utcnow().isoformat(timespec="seconds")
        extra = {}
        try:
            from . import creator
            quota = creator.Quota(persist=True)
            quota.charge("upload", note="compilation")
            if thumb_status == "set":
                quota.charge("list", note="thumbnail")
            extra = creator.after_upload(yt, vid, cid, None, None, quota, long=True)
        except Exception as e:
            log(f"compilation: comment/playlist skipped: {e}")
        # campaign stays a plain label (not an object) so the submission-alert email never treats a
        # long video as a Short to submit.
        append_upload_record({"type": "long", "posted_at": at, "uploaded_at": at, "video_id": vid,
                              "youtube": url, "url": url, "title": meta["title"], "privacy": privacy,
                              "streamer": "lacy" if any(c["login"] == "lacy" for c in ordered) else ordered[0]["login"],
                              "streamers": sorted({c["login"] for c in ordered}),
                              "clips": [c["slug"] for c in ordered], "duration": qa["duration"],
                              "thumbnail": thumb_status, "tags": meta["tags"], "hashtags": meta["hashtags"],
                              "campaign": "-", "instagram": None, "submitted_to_campaign": False,
                              "run_id": os.environ.get("GITHUB_RUN_ID") or now.isoformat(timespec="seconds"),
                              **extra})
        append_log([f"| {at[:16].replace('T', ' ')} | weekly compilation | {meta['title'].replace('|', '/')} | {url} | - | "
                    f"{len(ordered)} clips | - | {privacy} |"])
        summary.update(youtube=url, thumbnail_status=thumb_status, privacy=privacy)
        notify(f"Weekly compilation posted: {meta['title']}\n{url}", tags="clapper", click=url)
    shutil.rmtree(work, ignore_errors=True)
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    log("compilation done " + json.dumps({k: v for k, v in summary.items() if k != "clips"}))
    return 0 if qa["passed"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        traceback.print_exc()
        if "--dry-run" not in sys.argv:
            notify(f"Weekly compilation crashed: {type(e).__name__}: {str(e)[:300]}", priority="high", tags="warning")
        sys.exit(1)
