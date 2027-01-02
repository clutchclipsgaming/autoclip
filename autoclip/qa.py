"""Automated checks on rendered videos before they can be uploaded."""
import json
import os
import shutil
import re
import subprocess
import numpy as np


class QualityError(Exception):
    pass


def _seconds(ts):
    h, m, s = ts.strip().split(":")
    return int(h)*3600 + int(m)*60 + float(s)


def intersection(a, b):
    w = max(0.0, min(a[2], b[2])-max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3])-max(a[1], b[1]))
    return w*h


def text_events(ass):
    """Estimate the rendered bounds of each ASS text event, including pop animations."""
    styles = {}
    sfmt = []
    events = []
    for line in ass.splitlines():
        if line.startswith("Format:") and "Fontname" in line:
            sfmt = [x.strip() for x in line.split(":", 1)[1].split(",")]
        elif line.startswith("Style:"):
            vals = [x.strip() for x in line.split(":", 1)[1].split(",")]
            d = dict(zip(sfmt, vals))
            styles[d.get("Name", "")] = d
    for line in ass.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        p = line.split(":", 1)[1].split(",", 9)
        if len(p) < 10:
            continue
        layer, st, en, style = p[0].strip(), _seconds(p[1]), _seconds(p[2]), p[3].strip()
        content = p[9]
        d = styles.get(style, {})
        size = float(d.get("Fontsize", 100))
        align = int(float(d.get("Alignment", 5)))
        outline = float(d.get("Outline", 0) or 0)
        shadow = float(d.get("Shadow", 0) or 0)
        tags = " ".join(re.findall(r"\{([^}]*)\}", content))
        m = re.search(r"\\fs([0-9.]+)", tags)
        if m:
            size = float(m.group(1))
        m = re.search(r"\\an([1-9])", tags)
        if m:
            align = int(m.group(1))
        m = re.search(r"\\pos\(([-\d.]+),([-\d.]+)\)", tags)
        x, y = (float(m.group(1)), float(m.group(2))) if m else (540.0, 960.0)
        sx = [100.0] + [float(v) for v in re.findall(r"\\fscx([0-9.]+)", tags)]
        sy = [100.0] + [float(v) for v in re.findall(r"\\fscy([0-9.]+)", tags)]
        plain = re.sub(r"\{[^}]*\}", "", content)
        lines = plain.split(r"\N")
        widths = []
        for text in lines:
            width = len(text)*size*.50
            widths.append(width)
        pad = outline + shadow
        width = max(widths or [0])*max(sx)/100 + 2*pad
        height = len(lines)*size*1.20*max(sy)/100 + 2*pad
        col = (align-1) % 3
        if col == 0:
            x1 = x
        elif col == 1:
            x1 = x-width/2
        else:
            x1 = x-width
        if align >= 7:
            y1 = y
        elif align >= 4:
            y1 = y-height/2
        else:
            y1 = y-height
        events.append({"start": st, "end": en, "style": style, "layer": layer, "text": plain,
                       "box": [round(x1, 1), round(y1, 1), round(x1+width, 1), round(y1+height, 1)]})
    return events


def overlapping_text(events, source_regions=None):
    overlaps = []
    ev = sorted(events, key=lambda e: e["start"])
    for i, a in enumerate(ev):
        for b in ev[i+1:]:
            if b["start"] >= a["end"]:
                break
            st, en = max(a["start"], b["start"]), min(a["end"], b["end"])
            if en-st <= .02:
                continue
            # Two simultaneous captions mean duplicate caption tracks.
            duplicate = a["style"] == "Cap" and b["style"] == "Cap"
            if duplicate or intersection(a["box"], b["box"]) > 100:
                overlaps.append({"start": round(st, 2), "end": round(en, 2),
                                 "a": re.sub(r"\\N", " ", a["text"]),
                                 "b": re.sub(r"\\N", " ", b["text"]),
                                 "reason": "multiple caption layers" if duplicate else "overlapping text"})
    for r in source_regions or []:
        if r.get("hidden"):
            continue
        for e in ev:
            st, en = max(e["start"], r.get("start", 0)), min(e["end"], r.get("end", 9999))
            if en-st > .02 and intersection(e["box"], r["box"]) > 100:
                overlaps.append({"start": round(st, 2), "end": round(en, 2), "a": e["text"],
                                 "b": "source captions", "reason": "overlapping source captions"})
    return overlaps


def is_black(frame):
    import cv2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    # Ignore bright overlay text: a black video with captions is still a black video.
    return float(np.mean(gray < 20)) >= .90 or float(np.median(gray)) < 12 and float(np.mean(gray)) < 22


def audio_check(path, duration):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-vn",
                        "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0 or not p.stdout:
        return {"passed": False, "reason": "missing audio"}
    a = np.frombuffer(p.stdout, dtype=np.float32)
    a = np.nan_to_num(a)
    ad = len(a)/16000
    rms = float(np.sqrt(np.mean(a.astype(np.float64)**2)))
    db = 20*np.log10(max(rms, 1e-10))
    win = 8000
    chunks = [a[i:i+win] for i in range(0, len(a), win) if len(a[i:i+win]) >= 1600]
    audible = [float(np.sqrt(np.mean(c.astype(np.float64)**2))) > 10**(-50/20) for c in chunks]
    ratio = sum(audible)/len(audible) if audible else 0
    result = {"passed": True, "duration": round(ad, 2), "rms_db": round(float(db), 1),
              "audible_ratio": round(ratio, 3)}
    if db < -50 or ratio < .25:
        result.update(passed=False, reason="audio is silent or nearly silent")
    elif ad + .6 < duration:
        result.update(passed=False, reason=f"audio ends early ({ad:.2f}s of {duration:.2f}s)")
    return result


UI_WORDS = {
    "suggested": "Suggested", "uggested": "Suggested",
    "settings": "Settings", "setting": "Settings",
}


def source_ui_text(path, duration, events=None):
    """Read the final rendered frames for leaked game menus or Twitch interface text."""
    import csv, io, tempfile
    import cv2
    exe = shutil.which("tesseract")
    if not exe:
        return {"available": False, "hits": []}
    count = max(6, min(30, int(duration / 2) + 1))
    times = sorted({round(min(duration - .1, .2 + (duration - .4) * i / max(1, count - 1)), 3)
                    for i in range(count)})
    frames = []
    cap = cv2.VideoCapture(path)
    try:
        for t in times:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0, t) * 1000)
            ok, frame = cap.read()
            if ok:
                frames.append((t, frame))
    finally:
        cap.release()

    def inspect(item):
        t, frame = item
        ok, buf = cv2.imencode(".png", frame)
        if not ok:
            raise RuntimeError(f"could not encode frame at {t:.2f}s for text check")
        env = dict(os.environ, OMP_THREAD_LIMIT="1")
        r = subprocess.run([exe, "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
                           input=buf.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=20, env=env)
        if r.returncode:
            raise RuntimeError("text check failed: " + r.stderr.decode("utf-8", "replace")[:120])
        found = []
        own_tokens = []
        for e in events or []:
            if e["start"] - .3 <= t < e["end"] + .3:
                own_tokens.append(set(re.findall(r"[a-z]+", e.get("text", "").lower())))
        for row in csv.DictReader(io.StringIO(r.stdout.decode("utf-8", "replace")),
                                  delimiter="\t", quoting=csv.QUOTE_NONE):
            try:
                conf = float(row.get("conf") or -1)
            except ValueError:
                continue
            word = re.sub(r"[^a-z]", "", (row.get("text") or "").lower())
            label = UI_WORDS.get(word)
            if label and conf >= 55:
                if any(word in own or label.lower() in own for own in own_tokens):
                    # Ignore this occurrence only if it is on our own rendered text.
                    try:
                        x = float(row["left"]) + float(row["width"]) / 2
                        y = float(row["top"]) + float(row["height"]) / 2
                        sx = frame.shape[1] / 1080
                        sy = frame.shape[0] / 1920
                        inside = False
                        for e in events or []:
                            if e["start"] - .3 <= t < e["end"] + .3 and \
                                    (word in set(re.findall(r"[a-z]+", e.get("text", "").lower())) or
                                     label.lower() in set(re.findall(r"[a-z]+", e.get("text", "").lower()))):
                                b = e["box"]
                                if b[0]*sx-20 <= x <= b[2]*sx+20 and b[1]*sy-20 <= y <= b[3]*sy+20:
                                    inside = True
                        if inside:
                            continue
                    except (KeyError, TypeError, ValueError):
                        pass
                found.append({"time": t, "text": label, "confidence": round(conf, 1)})
        return found

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        hits = [h for group in pool.map(inspect, frames) for h in group]
    return {"available": True, "sampled": len(frames), "hits": hits}


def check_video(path, info=None, qcfg=None):
    import cv2
    from .faces import detect_faces
    info = info or {}
    qcfg = qcfg or {}
    reasons = []
    report = {"passed": False, "reasons": reasons}
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,width,height:format=duration", "-of", "json", path],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        meta = json.loads(p.stdout)
        duration = float(meta.get("format", {}).get("duration") or 0)
    except Exception:
        reasons.append("unreadable video")
        return report
    streams = meta.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video"]
    if not video or duration <= 0:
        reasons.append("missing video")
        return report

    events = info.get("text_events") or []
    overlaps = overlapping_text(events, info.get("source_caption_regions"))
    if overlaps:
        reasons.append(f"overlapping text ({len(overlaps)} occurrence(s)): "
                       f"{overlaps[0]['a']!r} / {overlaps[0]['b']!r}")
    report["text_overlaps"] = overlaps[:10]

    if not any(s.get("codec_type") == "audio" for s in streams):
        report["audio"] = {"passed": False, "reason": "missing audio"}
        reasons.append("missing audio")
    else:
        au = audio_check(path, duration)
        report["audio"] = au
        if not au["passed"]:
            reasons.append(au["reason"])

    count = int(qcfg.get("qa_frames", 12))
    times = {round(duration*(i+.5)/count, 3) for i in range(count)}
    # Add samples while the opening hook and styled captions are on screen.
    added = 0
    for style in ("Hook", "Cap"):
        added = 0
        for e in events:
            if e["style"] == style and e["end"]-e["start"] > .04:
                times.add(round(min(duration-.05, (e["start"]+e["end"])/2), 3))
                added += 1
                if added >= (1 if style == "Hook" else 2):
                    break

    face_required = bool(qcfg.get("face_gate", True))
    opening_times = sorted(set(round(t, 3) for t in (.15, .5, .9, 1.2, 1.6, 2.0) if t < duration))
    if not opening_times:
        opening_times = [round(duration/4, 3)]
    if face_required:
        times.update(opening_times)
    black, frames = [], []
    presence = qualifying = 0
    areas = []
    min_area = float(qcfg.get("min_face_area", .12))
    cap = cv2.VideoCapture(path)
    try:
        for t in sorted(times):
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0, t)*1000)
            ok, frame = cap.read()
            if not ok:
                reasons.append(f"could not decode frame at {t:.2f}s")
                continue
            b = is_black(frame)
            if b:
                black.append(t)
            entry = {"time": t, "black": bool(b),
                     "text": [e["style"] for e in events if e["start"] <= t < e["end"]]}
            if face_required:
                h, w = frame.shape[:2]
                fs = detect_faces(frame)
                if not fs:
                    fs = detect_faces(frame, detailed=True)
                if fs:
                    presence += 1
                    area = max(f[2]*f[3]/(w*h) for f in fs)
                    areas.append(area)
                    entry["face_area"] = round(area, 4)
                    if area >= min_area*.85:
                        qualifying += 1
            # Active text events at this sampled frame are checked against each other.
            active = [e for e in events if e["start"] <= t < e["end"]]
            for i in range(len(active)):
                for j in range(i+1, len(active)):
                    if intersection(active[i]["box"], active[j]["box"]) > 100:
                        msg = "overlapping text in sampled frame"
                        if not any(r.startswith("overlapping") for r in reasons):
                            reasons.append(msg)
            frames.append(entry)
    finally:
        cap.release()

    report["frames"] = frames
    report["black_frames"] = black
    if not frames:
        reasons.append("no video frames decoded")
    elif black:
        reasons.append(f"black frames at {', '.join(f'{t:.2f}s' for t in black[:6])}")

    if face_required and frames:
        opening = [f for f in frames if f["time"] in opening_times]
        good_opening = sum(1 for f in opening if f.get("face_area", 0) >= min_area*.75)
        if opening and good_opening < max(1, len(opening)-1):
            reasons.append("face is missing or cut off during the opening hook")
        n = len(frames)
        pr = presence/n
        median = float(np.median(areas)) if areas else 0.0
        need = float(qcfg.get("min_face_presence", .70))
        report["faces"] = {"presence": round(pr, 3), "median_area": round(median, 4),
                           "qualifying": round(qualifying/n, 3), "sampled": n}
        if pr < need:
            reasons.append(f"face detected in {pr:.0%} of rendered frames; need {need:.0%}")
        elif median < min_area or qualifying/n < need-.10:
            reasons.append(f"face too small after rendering: median area {median:.1%}; need {min_area:.0%}")

        # Overall presence can hide a broken ending. Reject a sustained faceless tail.
        tail = []
        for f in reversed(frames):
            if "face_area" not in f:
                tail.append(f)
            else:
                break
        if len(tail) >= 2:
            tail_start = tail[-1]["time"]
            # Include half a sampling interval before the first missing frame.
            previous = [f["time"] for f in frames if f["time"] < tail_start]
            start = (previous[-1] + tail_start) / 2 if previous else 0.0
            missing = duration - start
            report["faces"]["faceless_tail_seconds"] = round(missing, 2)
            if missing >= float(qcfg.get("max_faceless_tail", 4.0)):
                reasons.append(f"face is missing for the final {missing:.1f}s of the video")

    if qcfg.get("source_ui_check", False):
        ui = source_ui_text(path, duration, events)
        report["source_ui"] = ui
        if not ui["available"]:
            reasons.append("source interface text check unavailable (tesseract is not installed)")
        elif len({h["time"] for h in ui["hits"]}) >= 2:
            h = ui["hits"][0]
            reasons.append(f"source menu or Twitch interface visible ({h['text']!r} at {h['time']:.1f}s)")

    report["passed"] = not reasons
    return report
