"""Render a vertical 1080x1920 Short with burned captions, hook and credit."""
import json, os, subprocess, tempfile
from .common import FONT_DIR, log


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", path])
    return json.loads(out)


def duration_of(path):
    return float(probe(path)["format"]["duration"])


def transcribe(path, model_name, threads=None):
    from faster_whisper import WhisperModel
    threads = threads or (os.cpu_count() or 4)
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=threads)
    segs, _ = model.transcribe(path, word_timestamps=True, vad_filter=True, beam_size=5, language="en")
    out = []
    for s in segs:
        out.append({"start": s.start, "end": s.end, "text": s.text.strip(),
                    "words": [{"start": w.start, "end": w.end, "word": w.word.strip(), "p": round(w.probability, 3)} for w in (s.words or [])]})
    return out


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

    layout = rcfg.get("layout", "auto")
    plan = {"mode": "fit", "segments": [], "stats": {}}
    if layout in ("auto", "crop") and W > H:
        plan = plan_crops(seg, float(rcfg.get("crop_segment_seconds", 3.0)))
        if layout == "crop" and plan["mode"] != "crop":
            plan = {"mode": "crop", "segments": [[0, dur, 0.5]], "stats": plan["stats"]}
    layout = plan["mode"] if layout == "auto" else (plan["mode"] if layout == "crop" else "fit")
    if W <= H:
        layout = "fit"

    if layout == "crop":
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
    with open(ass, "w", encoding="utf-8") as f:
        if style:
            from .styled_ass import build_styled_ass
            f.write(build_styled_ass(words, dur, hook, credit, float(rcfg.get("hook_seconds", 2.2)),
                                     cap_y, hook_y, style))
        else:
            f.write(build_ass(words, dur, hook, credit, float(rcfg.get("hook_seconds", 2.2)), cap_y, hook_y,
                              int(rcfg.get("max_caption_words", 3))))
    ass_f = ass.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    chain = vf + f",ass='{ass_f}':fontsdir='{FONT_DIR}',format=yuv420p"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", seg]
    cmd += ["-filter_complex", chain] if fc else ["-vf", chain]
    cmd += ["-c:v", "libx264", "-preset", rcfg.get("preset", "veryfast"), "-crf", str(rcfg.get("crf", 21)),
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", out]
    subprocess.check_call(cmd)
    res = {"out": out, "duration": round(dur, 2), "words": len(words), "layout": layout,
           "crop_plan": plan["segments"] if layout == "crop" else [], "face_stats": plan["stats"]}
    if style:
        res["style"] = dict(style)
        res["start"] = start
    log("rendered", json.dumps(res))
    return res
