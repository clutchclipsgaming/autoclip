"""Face-framing quality gate and facecam crop planning."""
import os
import numpy as np


class FaceQualityError(Exception):
    """The clip cannot be framed with a sufficiently large, consistently visible face."""


_CASCADES = None


def cascades():
    global _CASCADES
    if _CASCADES is None:
        import cv2
        base = cv2.data.haarcascades
        cs = [cv2.CascadeClassifier(os.path.join(base, n)) for n in
              ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml",
               "haarcascade_profileface.xml")]
        _CASCADES = [(i, c) for i, c in enumerate(cs) if not c.empty()]
    return _CASCADES


MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "assets", "face_detection_yunet_2023mar.onnx")
_YUNET = None


def detect_faces(frame, detailed=False):
    """Detect faces with the bundled YuNet model; fall back to Haar cascades if unavailable."""
    global _YUNET
    import cv2
    if os.path.exists(MODEL_PATH) and hasattr(cv2, "FaceDetectorYN"):
        try:
            h, w = frame.shape[:2]
            target = 960 if detailed else 640
            if h > w:
                target = 480 if not detailed else 540
            scale = min(1.0, target/float(w))
            small = cv2.resize(frame, (int(round(w*scale)), int(round(h*scale))), interpolation=cv2.INTER_AREA) if scale < 1 else frame
            size = (small.shape[1], small.shape[0])
            if _YUNET is None:
                _YUNET = cv2.FaceDetectorYN.create(MODEL_PATH, "", size, .70, .30, 5000)
            _YUNET.setInputSize(size)
            _, found = _YUNET.detect(small)
            out = []
            if found is not None:
                sx, sy = w/float(size[0]), h/float(size[1])
                for b in found:
                    x1 = max(0.0, float(b[0])*sx); y1 = max(0.0, float(b[1])*sy)
                    x2 = min(float(w), float(b[0]+b[2])*sx); y2 = min(float(h), float(b[1]+b[3])*sy)
                    if x2-x1 >= 4 and y2-y1 >= 4:
                        out.append([x1, y1, x2-x1, y2-y1])
            return out
        except cv2.error:
            pass
    return _detect_haar(frame, detailed)


def _detect_haar(frame, detailed=False):
    """Return faces as [x, y, w, h] in pixels."""
    import cv2
    h, w = frame.shape[:2]
    target = 960.0 if w >= h else 540.0
    scale = min(1.0, target / w)
    small = cv2.resize(frame, (int(round(w*scale)), int(round(h*scale))), interpolation=cv2.INTER_AREA) if scale < 1 else frame
    gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    found = []
    mins = max(16, int(min(small.shape[:2]) * 0.035))
    for i, c in cascades():
        if i == 1 and not detailed:
            continue
        views = [(gray, False)]
        if i == 2:
            views.append((cv2.flip(gray, 1), True))
        for g, flipped in views:
            for (x, y, fw, fh) in c.detectMultiScale(g, scaleFactor=1.12, minNeighbors=5, minSize=(mins, mins)):
                if flipped:
                    x = small.shape[1] - x - fw
                box = [float(x/scale), float(y/scale), float(fw/scale), float(fh/scale)]
                if not any(iou(box, b) > 0.3 or centre_close(box, b) for b in found):
                    found.append(box)
    return found


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0]+a[2], b[0]+b[2]), min(a[1]+a[3], b[1]+b[3])
    inter = max(0, x2-x1) * max(0, y2-y1)
    return inter / float(a[2]*a[3] + b[2]*b[3] - inter or 1)


def centre_close(a, b):
    ax, ay = a[0]+a[2]/2, a[1]+a[3]/2
    bx, by = b[0]+b[2]/2, b[1]+b[3]/2
    return abs(ax-bx) < .35*max(a[2], b[2]) and abs(ay-by) < .35*max(a[3], b[3])


def sample(path, count=12, start=0.0, dur=None):
    import cv2
    cap = cv2.VideoCapture(path)
    out = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        total = n / fps if fps else 0
        d = float(dur) if dur is not None else max(0, total-start)
        d = min(d, max(0, total-start)) if total else d
        for i in range(count):
            t = start + d * (i + .5) / count
            cap.set(cv2.CAP_PROP_POS_MSEC, t*1000)
            ok, frame = cap.read()
            if ok:
                out.append((t-start, frame))
    finally:
        cap.release()
    return out


def opening_frames(path):
    import cv2
    cap = cv2.VideoCapture(path)
    out = []
    try:
        for t in (.15, .65):
            cap.set(cv2.CAP_PROP_POS_MSEC, t*1000)
            ok, frame = cap.read()
            if ok:
                out.append((t, frame))
    finally:
        cap.release()
    return out


def dense_frames(path, count):
    """Decode once and sample evenly; more samples keep fast-moving faces inside zoomed crops."""
    import cv2
    cap = cv2.VideoCapture(path)
    out = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if n <= 0:
            return sample(path, count)
        duration = n/fps
        count = max(count, min(60, int(duration*2+1)))
        times = [duration*(i+.5)/count for i in range(count)]
        times += [.1, .5, 1.0, 1.5, 2.0]
        indices = sorted(set(min(n-1, max(0, int(round(t*fps)))) for t in times if t < duration))
        wanted = set(indices)
        last = indices[-1] if indices else -1
        for i in range(last+1):
            if not cap.grab():
                break
            if i in wanted:
                ok, frame = cap.retrieve()
                if ok:
                    out.append((i/fps, frame))
    finally:
        cap.release()
    return out


def analyse(path, count=12, start=0.0, dur=None, detailed=False, opening=False):
    frames = dense_frames(path, count) if opening and start == 0 else sample(path, count, start, dur)
    if not frames:
        return {"width": 0, "height": 0, "frames": []}
    h, w = frames[0][1].shape[:2]
    return {"width": w, "height": h,
                        "frames": sorted(
                [{"t": round(t, 3), "faces": detect_faces(f, detailed=detailed)} for t, f in frames]
                + ([{"t": round(t, 3), "faces": detect_faces(f, detailed=detailed)}
                    for t, f in opening_frames(path)
                    if all(abs(t-u) > .2 for u, _ in frames)] if opening and start != 0 else []),
                key=lambda item: item["t"])}


def _even(x):
    return max(2, int(x)//2*2)


def base_crop(W, H):
    if W / H > 9/16:
        ch = _even(H)
        cw = min(_even(W), _even(ch*9/16))
    else:
        cw = _even(W)
        ch = min(_even(H), _even(cw*16/9))
    return cw, ch


def place(W, H, cw, ch, cx, cy, target_y=.48):
    x = max(0, min(W-cw, cx-cw/2))
    y = max(0, min(H-ch, cy-ch*target_y))
    return int(x)//2*2, int(y)//2*2


def face_in_crop(faces, crop):
    x, y, cw, ch = crop
    best = None
    for f in faces:
        fx, fy, fw, fh = f
        ix = max(0, min(fx+fw, x+cw)-max(fx, x))
        iy = max(0, min(fy+fh, y+ch)-max(fy, y))
        if ix*iy < .85*fw*fh:
            continue
        area = fw*fh/(cw*ch)
        if best is None or area > best[0]:
            best = (area, f)
    return best


def _position(s, t, axis):
    end = s.get(axis+"2", s[axis])
    length = s["end"]-s["start"]
    if end == s[axis] or length <= 0:
        return s[axis]
    r = max(0.0, min(1.0, (t-s["start"])/length))
    return s[axis] + (end-s[axis])*r


def crop_at(plan, t):
    segs = plan["segments"]
    for s in segs:
        if s["start"] <= t < s["end"]:
            return [_position(s, t, "x"), _position(s, t, "y"), plan["w"], plan["h"]]
    s = segs[-1]
    return [s["x"], s["y"], plan["w"], plan["h"]]


def evaluate(analysis, plan, min_presence=.7, min_area=.12):
    frames = analysis["frames"]
    if not frames:
        return {"passed": False, "presence": 0.0, "qualifying": 0.0, "median_area": 0.0, "sampled": 0}
    areas = []
    for f in frames:
        b = face_in_crop(f["faces"], crop_at(plan, f["t"]))
        if b:
            areas.append(b[0])
    n = len(frames)
    presence = len(areas)/n
    qualifying = sum(1 for a in areas if a >= min_area)/n
    median = float(np.median(areas)) if areas else 0.0
    # Require most frames to contain a face, and most frames (with a small tolerance) to have a large one.
    passed = presence >= min_presence and median >= min_area and qualifying >= min_presence - .1
    return {"passed": bool(passed), "presence": round(presence, 3), "qualifying": round(qualifying, 3),
            "median_area": round(median, 4), "sampled": n}


def _similar(a, b, W, H):
    ax, ay = a[0]+a[2]/2, a[1]+a[3]/2
    bx, by = b[0]+b[2]/2, b[1]+b[3]/2
    ratio = max(a[2], b[2]) / max(1, min(a[2], b[2]))
    dist = max(abs(ax-bx)/W, abs(ay-by)/H)
    return ratio < 2.2 and (dist < .12 or (abs(ax-bx) < 1.8*max(a[2], b[2]) and abs(ay-by) < 1.5*max(a[3], b[3])))


def _build(W, H, duration, observations, cw, ch, zoom):
    """Follow sampled faces with smooth movement between nearby positions and cuts for large jumps."""
    known = [i for i, o in enumerate(observations) if o is not None]
    target = .50 if zoom else .5
    anchors = []
    for i, t in enumerate(_TIMES):
        o = observations[i]
        if o is None:
            o = observations[min(known, key=lambda j: abs(j-i))]
        x, y = place(W, H, cw, ch, o[0]+o[2]/2, o[1]+o[3]/2, target)
        if not zoom and H == ch:
            y = 0
        if anchors and abs(anchors[-1]["x"]-x) <= cw*.03 and abs(anchors[-1]["y"]-y) <= ch*.02:
            prev = anchors[-1]
            if face_in_crop([o], [prev["x"], prev["y"], cw, ch]) is not None:
                x, y = prev["x"], prev["y"]
        anchors.append({"t": round(t, 3), "x": x, "y": y})

    # Convert anchors to piecewise-linear segments.
    segs = []
    if not anchors:
        raise FaceQualityError("no face observations")
    first = anchors[0]
    if first["t"] > 0:
        segs.append({"start": 0.0, "end": first["t"], "x": first["x"], "y": first["y"],
                     "x2": first["x"], "y2": first["y"]})
    for i in range(len(anchors)-1):
        u, v = anchors[i], anchors[i+1]
        if abs(v["x"]-u["x"]) > cw*1.0 or abs(v["y"]-u["y"]) > ch*.7:
            mid = round((u["t"]+v["t"])/2, 3)
            segs.append({"start": u["t"], "end": mid, "x": u["x"], "y": u["y"], "x2": u["x"], "y2": u["y"]})
            segs.append({"start": mid, "end": v["t"], "x": v["x"], "y": v["y"], "x2": v["x"], "y2": v["y"]})
        else:
            segs.append({"start": u["t"], "end": v["t"], "x": u["x"], "y": u["y"], "x2": v["x"], "y2": v["y"]})
    last = anchors[-1]
    segs.append({"start": last["t"], "end": round(duration+.1, 3), "x": last["x"], "y": last["y"],
                 "x2": last["x"], "y2": last["y"]})
    merged = []
    for s in segs:
        if s["end"] <= s["start"]:
            continue
        if merged:
            m = merged[-1]
            if m["x"] == m["x2"] == s["x"] == s["x2"] and m["y"] == m["y2"] == s["y"] == s["y2"]:
                m["end"] = s["end"]
                continue
        merged.append(dict(s))
    return {"w": int(cw), "h": int(ch), "segments": merged, "zoomed": bool(zoom)}


def plan_face(analysis, duration, qcfg=None):
    global _TIMES
    qcfg = qcfg or {}
    min_presence = float(qcfg.get("min_face_presence", .70))
    min_area = float(qcfg.get("min_face_area", .12))
    W, H = analysis["width"], analysis["height"]
    frames = analysis["frames"]
    if not frames or not W or not H:
        raise FaceQualityError("no frames available for face analysis")
    ratio = sum(1 for f in frames if f["faces"]) / len(frames)
    if ratio < min_presence:
        raise FaceQualityError(f"face detected in {ratio:.0%} of sampled frames; need {min_presence:.0%}")
    _TIMES = [f["t"] for f in frames]

    def largest(faces):
        return max(faces, key=lambda f: f[2]*f[3]) if faces else None

    bw, bh = base_crop(W, H)
    initial = _build(W, H, duration, [largest(f["faces"]) for f in frames], bw, bh, False)
    first = evaluate(analysis, initial, min_presence, min_area)
    if first["passed"]:
        initial.update(before=first, after=first)
        return initial

    # Find consistent facecam regions. Each frame contributes at most one face per cluster.
    clusters = []
    for fi, f in enumerate(frames):
        for face in f["faces"]:
            options = []
            for ci, c in enumerate(clusters):
                if fi not in c["items"] and _similar(c["center"], face, W, H):
                    d = abs((c["center"][0]+c["center"][2]/2)-(face[0]+face[2]/2))/W
                    d += abs((c["center"][1]+c["center"][3]/2)-(face[1]+face[3]/2))/H
                    options.append((d, ci))
            if options:
                c = clusters[min(options)[1]]
                c["items"][fi] = face
                c["center"] = list(np.median(list(c["items"].values()), axis=0))
            else:
                clusters.append({"center": list(face), "items": {fi: face}})
    clusters.sort(key=lambda c: (len(c["items"]), c["center"][2]*c["center"][3]), reverse=True)

    min_h = max(120.0, H / float(qcfg.get("max_zoom", 5.0)))
    attempts = []
    # Also try temporal tracking so a moving streamer can still be followed.
    tracks = [c["items"] for c in clusters[:4]]
    track = {}
    prev = None
    for fi, f in enumerate(frames):
        if not f["faces"]:
            continue
        if prev is None:
            face = largest(f["faces"])
        else:
            nearby = [x for x in f["faces"] if _similar(prev, x, W, H)]
            face = min(nearby, key=lambda x: abs(x[0]-prev[0])+abs(x[1]-prev[1])) if nearby else largest(f["faces"])
        track[fi] = face
        prev = face
    tracks.append(track)

    best = None
    for items in tracks:
        if len(items) / len(frames) < min_presence:
            continue
        faces = list(items.values())
        # Target slightly above the minimum so small tracking errors still pass.
        target = min(.30, max(min_area + .04, .16))
        fh = float(np.percentile([np.sqrt(f[2]*f[3]) for f in faces], 35))
        ch = fh / np.sqrt(target * 9/16)
        ch = min(float(bh), max(min_h, float(ch)))
        cw = ch * 9/16
        if cw > W:
            cw = float(W); ch = cw*16/9
        cw, ch = _even(cw), _even(ch)
        obs = [items.get(i) for i in range(len(frames))]
        # If the tracked person is absent, use another visible face; otherwise hold the nearest position.
        known = sorted(items)
        for i in range(len(obs)):
            if obs[i] is None:
                nearest = items[min(known, key=lambda j: abs(j-i))]
                visible = frames[i]["faces"]
                if visible:
                    obs[i] = min(visible, key=lambda b: abs((b[0]+b[2]/2)-(nearest[0]+nearest[2]/2))/W
                                 + abs((b[1]+b[3]/2)-(nearest[1]+nearest[3]/2))/H)
                else:
                    obs[i] = nearest
        plan = _build(W, H, duration, obs, cw, ch, True)
        score = evaluate(analysis, plan, min_presence, min_area)
        attempts.append(score)
        key = (score["passed"], score["qualifying"], score["presence"], score["median_area"])
        if best is None or key > best[0]:
            plan.update(before=first, after=score)
            best = (key, plan)
        if score["passed"]:
            return plan
    if best and best[1]["after"]["passed"]:
        return best[1]
    detail = max(attempts, key=lambda s: (s["qualifying"], s["presence"])) if attempts else first
    raise FaceQualityError(
        f"face too small or inconsistent after crop: presence {detail['presence']:.0%}, "
        f"frames with face >= {min_area:.0%} of frame: {detail['qualifying']:.0%}, "
        f"median face area {detail['median_area']:.1%}")


def crop_filter(plan):
    def value(s, axis):
        end = s.get(axis+"2", s[axis])
        if end == s[axis] or s["end"] <= s["start"]:
            return str(int(s[axis]))
        slope = (end-s[axis])/(s["end"]-s["start"])
        return f"({int(s[axis])}+({slope:.4f})*(t-{s['start']:.3f}))"

    def expr(axis):
        segs = plan["segments"]

        # A balanced expression keeps ffmpeg's parser depth low.
        def tree(lo, hi):
            if lo == hi:
                return value(segs[lo], axis)
            mid = (lo+hi)//2
            return f"if(lt(t,{segs[mid]['end']:.3f}),{tree(lo, mid)},{tree(mid+1, hi)})"
        return tree(0, len(segs)-1)

    return (f"crop={plan['w']}:{plan['h']}:x='{expr('x')}':y='{expr('y')}',"
            "scale=1080:1920:flags=lanczos,setsar=1")
