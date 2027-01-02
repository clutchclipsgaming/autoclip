"""Render a vertical 1080x1920 Short with burned captions, hook and credit."""
import json, os, shutil, subprocess, tempfile
from .common import FONT_DIR, log


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", path])
    return json.loads(out)


def duration_of(path):
    return float(probe(path)["format"]["duration"])


def transcribe(path, model_name, threads=None):
    from .transcription import transcribe as run_transcription
    return run_transcription(path, model_name, threads)


def _tracks(path, samples=16):
    """Sample frames; return list of (time, [(cx_frac, size_frac), ...]) using frontal + profile cascades."""
    import cv2
    base = cv2.data.haarcascades
    cascades = [cv2.CascadeClassifier(os.path.join(base, n)) for n in
                ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml")]
    cascades = [c for c in cascades if not c.empty()]
    cap = cv2.VideoCapture(path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    out = []
    if n <= 0 or not cascades:
        cap.release()
        return out
    for i in range(samples):
        idx = int(n * (i + 0.5) / samples)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            continue
        h, w = frame.shape[:2]
        scale = 640.0 / w if w > 640 else 1.0
        small = cv2.resize(frame, None, fx=scale, fy=scale) if scale != 1.0 else frame
        gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
        found = []
        for k, c in enumerate(cascades):
            views = [(gray, False)] + ([(cv2.flip(gray, 1), True)] if k == 1 else [])
            for g, flipped in views:
                for (x, y, fw, fh) in c.detectMultiScale(g, scaleFactor=1.1, minNeighbors=5,
                                                         minSize=(int(small.shape[0] * 0.07), int(small.shape[0] * 0.07))):
                    cx = (x + fw / 2) / small.shape[1]
                    if flipped:
                        cx = 1.0 - cx
                    if not any(abs(cx - f[0]) < 0.05 for f in found):
                        found.append((cx, fw / small.shape[1]))
        out.append((idx / fps, found))
    cap.release()
    return out


def plan_crops(path, seg_len=3.0, samples=16):
    """Plan a 9:16 crop that follows the main subject.

    Returns dict(mode='crop'|'fit', segments=[(start, end, cx_frac)], stats=...).
    Picks the largest face in each sampled frame, smooths the track, and splits the clip into
    segments of about seg_len seconds, each with its own fixed crop centre (hard cuts between them).
    Falls back to 'fit' when faces are rarely found.
    """
    try:
        frames = _tracks(path, samples)
    except ImportError:
        return {"mode": "fit", "segments": [], "stats": {"reason": "opencv missing"}}
    if not frames:
        return {"mode": "fit", "segments": [], "stats": {"reason": "no frames"}}
    obs = []
    for t, found in frames:
        if found:
            cx, size = max(found, key=lambda f: f[1])
            obs.append((t, cx))
    ratio = len(obs) / len(frames)
    stats = {"face_ratio": round(ratio, 2), "samples": len(frames)}
    if ratio < 0.35:
        return {"mode": "fit", "segments": [], "stats": stats}
    # reject isolated outliers: an observation far from both neighbours
    clean = []
    for i, (t, cx) in enumerate(obs):
        nb = [obs[j][1] for j in (i - 1, i + 1) if 0 <= j < len(obs)]
        if len(nb) == 2 and all(abs(cx - b) > 0.18 for b in nb) and abs(nb[0] - nb[1]) < 0.12:
            continue
        clean.append((t, cx))
    obs = clean or obs
    dur = frames[-1][0] + (frames[1][0] - frames[0][0]) / 2 if len(frames) > 1 else frames[-1][0]
    nseg = max(1, int(round(dur / seg_len)))
    segs = []
    all_cx = sorted(c for _, c in obs)
    global_med = all_cx[len(all_cx) // 2]
    for k in range(nseg):
        a, b = dur * k / nseg, dur * (k + 1) / nseg
        cs = sorted(c for t, c in obs if a <= t < b or (k == nseg - 1 and t >= b))
        if cs:
            cx = cs[len(cs) // 2]
        elif segs:
            cx = segs[-1][2]
        else:
            cx = global_med
        segs.append([round(a, 3), round(b, 3), round(cx, 4)])
    # merge neighbours with nearly identical centres
    merged = [segs[0]]
    for sgm in segs[1:]:
        if abs(sgm[2] - merged[-1][2]) < 0.03:
            merged[-1][1] = sgm[1]
        else:
            merged.append(sgm)
    stats["centres"] = [m[2] for m in merged]
    return {"mode": "crop", "segments": merged, "stats": stats}


def ass_time(t):
    t = max(0.0, t)
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ass_escape(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def wrap_hook(hook, max_chars=16):
    if "|" in hook:
        return [x.strip() for x in hook.split("|") if x.strip()][:3]
    words, lines, cur = hook.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines[:3]


def build_ass(words, duration, hook, credit, hook_seconds, cap_y, hook_y, max_words=3):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Anton,104,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,9,4,5,60,60,0,1
Style: Hook,Anton,112,&H0000E6FF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,10,5,8,50,50,0,1
Style: Credit,Anton,58,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,3,14,0,8,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if hook:
        lines = "\\N".join(ass_escape(x.upper()) for x in wrap_hook(hook))
        ev.append(f"Dialogue: 1,{ass_time(0)},{ass_time(min(hook_seconds, duration))},Hook,,0,0,0,,{{\\pos(540,{hook_y})}}{lines}")
    if credit:
        ev.append(f"Dialogue: 1,{ass_time(0)},{ass_time(duration)},Credit,,0,0,0,,{{\\pos(540,150)}}{ass_escape(credit)}")
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > 0.8 or cur[-1]["word"].endswith((".", "!", "?", ","))):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    for i, c in enumerate(chunks):
        st = c[0]["start"]
        en = c[-1]["end"] + 0.15
        if i + 1 < len(chunks):
            en = min(en, chunks[i + 1][0]["start"])
        en = min(en, duration)
        if en <= st:
            continue
        text = " ".join(w["word"] for w in c).upper()
        ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{{\\pos(540,{cap_y})}}{ass_escape(text)}")
    return header + "\n".join(ev) + "\n"


def single_caption_words(words):
    """Return one chronological caption sequence without duplicate or overlapping words."""
    out = []
    for original in sorted(words, key=lambda w: (w["start"], w["end"])):
        w = dict(original)
        if not str(w.get("word", "")).strip():
            continue
        if out:
            prev = out[-1]
            if (w["word"].strip().lower() == prev["word"].strip().lower()
                    and abs(w["start"]-prev["start"]) < .03):
                continue
            if w["start"] <= prev["start"] + .005:
                # Keep timeline strictly increasing so two caption events cannot overlap.
                w["start"] = round(prev["start"] + .02, 3)
            if prev["end"] > w["start"]:
                prev["end"] = w["start"]
        if w["end"] < w["start"]:
            w["end"] = w["start"]
        out.append(w)
    return out


def add_peak_cta(ass_text, seg, dur, credit, src, rcfg, layout, plan, face_plan, cap_y):
    """Add a one-second text-only CTA to a new Short, skipping it if no clear space exists."""
    import re
    from .qa import text_events, overlapping_text, intersection
    from .faces import crop_at, detect_faces

    ident = " ".join(str(x or "") for x in (
        rcfg.get("campaign"), rcfg.get("login"), credit,
        os.path.basename(src) if not rcfg.get("login") else "")).lower()
    if "trollheim" in re.sub(r"[^a-z0-9]", "", ident):
        return ass_text
    tyr = bool(re.search(r"(?<![a-z])tyr(?![a-z])", ident)) or ident.startswith("tyr")

    point = None
    for key in ("payoff", "payoff_time", "payoff_at", "peak", "peak_time", "peak_at"):
        value = rcfg.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            point = float(value)
            break
    if point is None or not (0 <= point <= dur - 1.0):
        point = max(0.0, dur - 1.5)
    st = round(point, 2)
    en = round(min(dur, st + 1.0), 2)
    if en <= st:
        return ass_text

    header = "Style: CTA,Anton,40,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,4,2,8,80,160,0,1\n"
    base = ass_text.replace("[Events]", header + "[Events]", 1)
    events = text_events(ass_text)

    import cv2
    obstacles = []
    cap = cv2.VideoCapture(seg)
    frames = []
    try:
        for t in (st + .1, st + .5, max(st, en - .1)):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                return ass_text
            frames.append((t, frame))
    finally:
        cap.release()

    def mapping(t, frame):
        h, w = frame.shape[:2]
        if face_plan is not None:
            x, y, cw, ch = crop_at(face_plan, t)
            return lambda b: [(b[0]-x)*1080/cw, (b[1]-y)*1920/ch,
                              (b[2]-x)*1080/cw, (b[3]-y)*1920/ch]
        if layout == "crop":
            cw = int(h * 9 / 16) // 2 * 2
            segs = plan["segments"] or [[0, dur, .5]]
            cx = segs[-1][2]
            for a, b, c in segs:
                if t < b:
                    cx = c
                    break
            x = max(0, min(w-cw, int(cx*w-cw/2)))
            return lambda b: [(b[0]-x)*1080/cw, b[1]*1920/h,
                              (b[2]-x)*1080/cw, b[3]*1920/h]
        # ffmpeg scale=1080:-2 rounds to the nearest even height.
        fh = max(2, int(h * 1080 / w / 2 + .5) * 2)
        return lambda b: [b[0]*1080/w, b[1]*fh/h+560, b[2]*1080/w, b[3]*fh/h+560]

    for t, frame in frames:
        transform = mapping(t, frame)
        for x, y, w, h in detect_faces(frame):
            obstacles.append(transform([x-w*.1, y-h*.15, x+w*1.1, y+h*1.1]))
        if tyr:
            # Keep the official Tyr logo visible; avoid any source text during this second.
            import csv, io
            exe = shutil.which("tesseract")
            if not exe:
                return ass_text
            _, buf = cv2.imencode(".png", frame)
            r = subprocess.run([exe, "stdin", "stdout", "--psm", "11", "tsv"], input=buf.tobytes(),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
            if r.returncode:
                return ass_text
            for row in csv.DictReader(io.StringIO(r.stdout.decode("utf-8", "replace")),
                                      delimiter="\t", quoting=csv.QUOTE_NONE):
                if (row.get("text") or "").strip():
                    x, y = float(row["left"]), float(row["top"])
                    obstacles.append(transform([x-40, y-40, x+float(row["width"])+40,
                                                y+float(row["height"])+40]))
    # Include neighbouring analysed faces in case the video moves between samples.
    if face_plan is not None:
        for f in rcfg.get("_cta_frames", []):
            if abs(f["t"] - (st + .5)) <= 1.0:
                transform = mapping(f["t"], frames[0][1])
                for x, y, w, h in f["faces"]:
                    obstacles.append(transform([x, y, x+w, y+h]))
    if tyr:
        if rcfg.get("logo_box"):
            x, y, w, h = rcfg["logo_box"]
            obstacles.append([x*1080, y*1920, (x+w)*1080, (y+h)*1920])
        else:
            # Tyr is normally assembled manually. Keep the usual corner logo areas clear too.
            obstacles.extend([[0, 0, 400, 480], [680, 0, 1080, 480],
                              [0, 1300, 400, 1920], [680, 1300, 1080, 1920]])

    text = "Subscribe for more" if tyr else "Subscribe for daily Twitch moments"
    # Prefer mid-upper space; use another safe band only if the face occupies it.
    for y in list(range(270, 721, 30)) + list(range(750, int(cap_y)-120, 30)):
        tags = "{\\an8\\pos(500," + str(y) + ")}"
        line = f"Dialogue: 2,{ass_time(st)},{ass_time(en)},CTA,,0,0,0,,{tags}{text}\n"
        candidate = base.rstrip("\n") + "\n" + line
        e = text_events(candidate)[-1]
        box = e["box"]
        if box[0] < 60 or box[2] > 900 or box[3] > cap_y - 120:
            continue
        if any(intersection(box, o) > 0 for o in obstacles):
            continue
        if overlapping_text(events + [e]):
            continue
        return candidate
    log("peak CTA skipped: no clear space")
    return ass_text


def render(src, out, segments, hook, credit, rcfg, max_len=58.0, style=None, start=0.0):
    tmp = tempfile.mkdtemp(prefix="autoclip_")
    start = max(0.0, float(start or 0.0))
    dur = min(duration_of(src) - start, max_len)
    seg = os.path.join(tmp, "seg.mp4")
    seek = ["-ss", f"{start:.3f}"] if start > 0 else []
    if start > 0:
        segments = [dict(s, words=[dict(w, start=w["start"] - start, end=w["end"] - start)
                                   for w in s.get("words", [])]) for s in segments]
    subprocess.check_call(["ffmpeg", "-v", "error", "-y"] + seek + ["-i", src, "-t", f"{dur:.3f}",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-c:a", "aac", "-b:a", "192k",
                           "-r", "30", "-pix_fmt", "yuv420p", seg])
    words = []
    for s in segments:
        for w in s.get("words", []):
            if w["start"] < dur and w["end"] > 0:
                words.append({"start": max(0.0, w["start"]), "end": min(dur, w["end"]), "word": w["word"]})

    info = probe(seg)
    vs = [s for s in info["streams"] if s.get("codec_type") == "video"][0]
    W, H = vs["width"], vs["height"]

    quality = rcfg.get("quality") or {}
    hide_captions = quality.get("enabled", False) and quality.get("hide_source_captions", True)
    source_intervals, source_summary = [], {}
    if hide_captions:
        from .source_captions import detect_source_captions
        source_intervals, source_summary = detect_source_captions(
            seg, configured=rcfg.get("source_caption_bands") if W > H else None)
        words = single_caption_words(words)

    face_plan = None
    if quality.get("enabled", False) and quality.get("face_gate", True):
        from .faces import analyse, plan_face, FaceQualityError
        count = int(quality.get("face_samples", 12))

        def choose(analysis):
            # Exclude bottom caption bands from the crop when the face remains fully visible.
            bottom = [iv["box"][1] for iv in source_intervals if iv["box"][1] >= H*.75]
            if bottom and W > H:
                limit = min(bottom)//2*2
                limited = dict(analysis, height=limit)
                try:
                    fp = plan_face(limited, dur, quality)
                    fp["excluded_bottom_captions"] = True
                    return fp
                except FaceQualityError:
                    pass
            return plan_face(analysis, dur, quality)

        analysis = analyse(seg, count=count, opening=True)
        try:
            face_plan = choose(analysis)
        except FaceQualityError:
            # Retry with a larger detection input before rejecting the clip.
            ratio = (sum(1 for f in analysis["frames"] if f["faces"]) / len(analysis["frames"])
                     if analysis["frames"] else 0)
            if ratio < float(quality.get("min_face_presence", .7)) - .2:
                shutil.rmtree(tmp, ignore_errors=True)
                raise
            try:
                analysis = analyse(seg, count=count, detailed=True, opening=True)
                face_plan = choose(analysis)
            except FaceQualityError:
                shutil.rmtree(tmp, ignore_errors=True)
                raise

    layout = rcfg.get("layout", "auto")
    plan = {"mode": "fit", "segments": [], "stats": {}}
    if face_plan is not None:
        layout = "crop"
    elif layout in ("auto", "crop") and W > H:
        plan = plan_crops(seg, float(rcfg.get("crop_segment_seconds", 3.0)))
        if layout == "crop" and plan["mode"] != "crop":
            plan = {"mode": "crop", "segments": [[0, dur, 0.5]], "stats": plan["stats"]}
    if face_plan is None:
        layout = plan["mode"] if layout == "auto" else (plan["mode"] if layout == "crop" else "fit")
        if W <= H:
            layout = "fit"

    if face_plan is not None:
        from .faces import crop_filter
        vf = crop_filter(face_plan)
        cap_y, hook_y = 1510, 300
        fc = False
        plan = {"mode": "crop",
                "segments": [[s["start"], s["end"], round((s["x"]+face_plan["w"]/2)/W, 4)]
                             for s in face_plan["segments"]],
                "stats": dict(face_plan["after"], before=face_plan["before"],
                              zoomed=face_plan["zoomed"], crop_size=[face_plan["w"], face_plan["h"]],
                              crops=face_plan["segments"])}
    elif layout == "crop":
        cw = int(H * 9 / 16) // 2 * 2
        def xpos(cx):
            return max(0, min(W - cw, int(cx * W - cw / 2)))
        segs = plan["segments"] or [[0, dur, 0.5]]
        if len(segs) == 1:
            xexpr = str(xpos(segs[0][2]))
        else:
            xexpr = str(xpos(segs[-1][2]))
            for a_, b_, cx in reversed(segs[:-1]):
                xexpr = f"if(lt(t,{b_:.3f}),{xpos(cx)},{xexpr})"
        vf = f"crop={cw}:{H}:x='{xexpr}':y=0,scale=1080:1920:flags=lanczos"
        cap_y, hook_y = 1380, 300
        fc = False
    else:
        fit_y = 560
        vf = ("split[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:2,"
              f"eq=brightness=-0.08[b];[fg]scale=1080:-2:flags=lanczos[f];[b][f]overlay=0:{fit_y}")
        cap_y, hook_y = 1380, 250
        fc = True

    ass = os.path.join(tmp, "subs.ass")
    if style:
        from .styled_ass import build_styled_ass
        ass_text = build_styled_ass(words, dur, hook, credit, float(rcfg.get("hook_seconds", 2.2)),
                                    cap_y, hook_y, style)
    else:
        ass_text = build_ass(words, dur, hook, credit, float(rcfg.get("hook_seconds", 2.2)), cap_y, hook_y,
                             int(rcfg.get("max_caption_words", 3)))
    if face_plan is not None and style and style.get("hook_style") == "mid_frame_pop":
        # Keep the pop animation, but don't cover the enlarged face.
        ass_text = ass_text.replace(r"\an5\pos(540,930)", r"\an8\pos(540,300)")
    if rcfg.get("peak_cta"):
        try:
            cta_cfg = dict(rcfg)
            if face_plan is not None:
                cta_cfg["_cta_frames"] = analysis["frames"]
            ass_text = add_peak_cta(ass_text, seg, dur, credit, src, cta_cfg, layout, plan, face_plan, cap_y)
        except Exception as e:
            log(f"peak CTA skipped: {e}")
    with open(ass, "w", encoding="utf-8") as f:
        f.write(ass_text)
    ass_f = ass.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    chain = vf + f",ass='{ass_f}':fontsdir='{FONT_DIR}',format=yuv420p"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", seg]
    excluded = bool(face_plan and face_plan.get("excluded_bottom_captions"))
    if source_intervals and not excluded:
        from .source_captions import blur_filter
        parts, last = blur_filter(source_intervals, W, H)
        chain = "[0:v]null[sc0];" + ";".join(parts) + f";[{last}]" + chain
        cmd += ["-filter_complex", chain]
    else:
        cmd += ["-filter_complex", chain] if fc else ["-vf", chain]
    cmd += ["-c:v", "libx264", "-preset", rcfg.get("preset", "veryfast"), "-crf", str(rcfg.get("crf", 21)),
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", out]
    subprocess.check_call(cmd)
    res = {"out": out, "duration": round(dur, 2), "words": len(words), "layout": layout,
           "crop_plan": plan["segments"] if layout == "crop" else [], "face_stats": plan["stats"]}
    if style:
        res["style"] = dict(style)
        res["start"] = start
    if quality.get("enabled", False):
        from .qa import text_events
        res["text_events"] = text_events(ass_text)
        res["source_captions"] = dict(source_summary, intervals=source_intervals, hidden=bool(source_intervals))
        # The source-caption bands above are masked before our single caption track is burned in.
        res["source_caption_regions"] = []
        res["caption_tracks"] = 1 if words else 0
        shutil.rmtree(tmp, ignore_errors=True)
        log("rendered", json.dumps({k: v for k, v in res.items() if k != "text_events"}))
    else:
        log("rendered", json.dumps(res))
    return res
