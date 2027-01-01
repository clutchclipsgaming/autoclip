"""Detect and hide captions that are already burned into the original stream."""
import numpy as np


def _even(x):
    return int(x) // 2 * 2


def detect_frame(frame):
    """Detect a centered line of white, dark-outlined subtitle text near the bottom.

    Returns [x, y, w, h] in source pixels, or None.
    """
    import cv2
    h0, w0 = frame.shape[:2]
    scale = 960.0 / w0
    small = cv2.resize(frame, (960, int(round(h0*scale))), interpolation=cv2.INTER_AREA)
    h, w = small.shape[:2]
    y0 = int(h*.62)
    x0 = int(w*.15)
    roi = small[y0:, x0:int(w*.85)]
    mn = roi.min(axis=2)
    mx = roi.max(axis=2)
    white = ((mn > 195) & ((mx.astype(np.int16)-mn.astype(np.int16)) < 60)).astype(np.uint8)
    dark = (mx < 65).astype(np.uint8)
    near = cv2.dilate(dark, np.ones((5, 5), np.uint8))
    text = white * near
    joined = cv2.morphologyEx(text*255, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(joined, 8)
    boxes = []
    for i in range(1, n):
        x, y, bw, bh, _ = [int(v) for v in stats[i]]
        if 10 <= bh <= 43 and bw >= 3:
            comp = lab[y:y+bh, x:x+bw] == i
            if int(text[y:y+bh, x:x+bw][comp].sum()) > 15:
                boxes.append([x, y, x+bw, y+bh])
    best = []
    center = w*.5-x0
    # Only consider text around the horizontal centre.
    boxes = [b for b in boxes if b[0] < center+230 and b[2] > center-230]
    for b in boxes:
        cy = (b[1]+b[3])/2
        g = [c for c in boxes if abs((c[1]+c[3])/2-cy) < 10]
        if sum(c[2]-c[0] for c in g) > sum(c[2]-c[0] for c in best):
            best = g
    if len(best) < 2:
        return None
    x1 = min(b[0] for b in best); x2 = max(b[2] for b in best)
    y1 = min(b[1] for b in best); y2 = max(b[3] for b in best)
    if abs((x1+x2)/2-center) > 40:
        return None
    X1 = max(0, int((x1+x0-5)/scale)); Y1 = max(0, int((y1+y0-5)/scale))
    X2 = min(w0, int((x2+x0+5)/scale)); Y2 = min(h0, int((y2+y0+5)/scale))
    return [X1, Y1, X2-X1, Y2-Y1]


def sample_frames(path, fps=1, start=0.0, dur=None):
    """Yield (time, BGR frame), decoding sequentially."""
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
        if start > 0:
            cap.set(cv2.CAP_PROP_POS_MSEC, start*1000)
        i = 0
        next_t = 0.0
        while True:
            if not cap.grab():
                break
            t = i/src_fps
            if dur is not None and t >= dur:
                break
            if t + 1e-6 >= next_t:
                ok, frame = cap.retrieve()
                if ok:
                    yield t, frame
                next_t += 1.0/fps
            i += 1
    finally:
        cap.release()


def fixed_band(box, width, height):
    x, y, w, h = box
    X, Y = _even(max(0, x)*width), _even(max(0, y)*height)
    W = min(_even(w*width), _even(width-X))
    H = min(_even(h*height), _even(height-Y))
    return {"start": 0.0, "end": 9999.0, "box": [X, Y, max(2, W), max(2, H)]}


def detect_source_captions(path, fps=1, configured=None):
    """Find caption bands in the source.

    Known streamer bands can be supplied as normalized [x, y, w, h] boxes. A detected band is
    hidden throughout the clip, including short words that individual frames may miss.
    """
    found = []
    total = 0
    size = None
    for _, frame in sample_frames(path, fps=fps):
        total += 1
        size = (frame.shape[1], frame.shape[0])
        b = detect_frame(frame)
        if b:
            found.append(b)
    summary = {"sampled": total, "detected": len(found)}
    if not size:
        return [], summary
    W, H = size
    intervals = [fixed_band(b, W, H) for b in (configured or [])]
    if configured:
        summary["configured"] = len(configured)
        # Known streamer bands are fixed; avoid adding unrelated scene elements as extra bands.
        return intervals, summary

    remaining = list(found)
    while remaining:
        best = []
        for b in remaining:
            cy = b[1]+b[3]/2
            group = [c for c in remaining if abs((c[1]+c[3]/2)-cy) <= H*.025]
            if len(group) > len(best):
                best = group
        remaining = [c for c in remaining if not any(c is g for g in best)]
        if len(best) < 2:
            break
        y1 = min(b[1] for b in best)
        y2 = max(b[1]+b[3] for b in best)
        # Use robust bounds if outliers extend the band.
        y1 = int(np.percentile([b[1] for b in best], 5))-int(H*.008)
        y2 = int(np.percentile([b[1]+b[3] for b in best], 95))+int(H*.010)
        half = max(W*.36, max(max(abs(W/2-b[0]), abs(b[0]+b[2]-W/2)) for b in best))
        half = min(W*.45, half)
        if any(iv["box"][1] <= (y1+y2)/2 <= iv["box"][1]+iv["box"][3] for iv in intervals):
            continue
        intervals.append(fixed_band([(W/2-half)/W, max(0, y1)/H, 2*half/W,
                                     (min(H, y2)-max(0, y1))/H], W, H))
        if len(intervals) >= 3:
            break
    return intervals, summary


def blur_filter(intervals, width, height):
    """Build filters starting at [sc0]. Returns (filter parts, output label)."""
    parts = []
    last = "sc0"
    for i, iv in enumerate(intervals):
        x, y, w, h = iv["box"]
        x = max(0, min(_even(x), width-2)); y = max(0, min(_even(y), height-2))
        w = max(2, min(_even(w), _even(width-x))); h = max(2, min(_even(h), _even(height-y)))
        enable = ""
        if iv["end"] < 9999:
            enable = f":enable='between(t,{iv['start']:.3f},{iv['end']:.3f})'"
        # Heavy downsampling makes the original lettering unreadable.
        dw, dh = max(2, _even(w/24)), max(2, _even(h/24))
        parts.append(f"[{last}]split[scb{i}][scf{i}]")
        parts.append(f"[scf{i}]crop={w}:{h}:{x}:{y},scale={dw}:{dh}:flags=area,"
                     f"gblur=sigma=1,scale={w}:{h}:flags=bicubic,setsar=1[scd{i}]")
        parts.append(f"[scb{i}][scd{i}]overlay={x}:{y}{enable}[sc{i+1}]")
        last = f"sc{i+1}"
    return parts, last
