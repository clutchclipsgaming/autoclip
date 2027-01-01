"""Contact sheets for dry-run review, made with ffmpeg (no extra Python dependency)."""
import os, subprocess, tempfile, shutil
from .common import FONT_DIR, log


def _label(text):
    return "".join(c if c.isalnum() or c in " -_./|" else " " for c in str(text))


def _times(record):
    dur = float(record["render"].get("duration", 1))
    start = float(record["render"].get("start", 0))
    hooks = []
    later = []
    text = record.get("transcript", "")
    words = record.get("render_words") or []
    for w in words:
        t = (float(w["start"]) + float(w["end"])) / 2 - start
        if 0.35 <= t < 2.1:
            hooks.append(t)
        elif t >= 3 and t < dur - 0.3:
            later.append(t)
    first = hooks[0] if hooks else min(1.0, dur / 3)
    def choose(target, low, high):
        options = [t for t in later if low <= t <= high]
        if options:
            return min(options, key=lambda t: abs(t-target))
        return max(0.0, min(target, dur-0.1))

    second = choose(dur*.45, dur*.28, dur*.60)
    third = choose(dur*.78, dur*.63, max(dur*.63, dur-.1))
    return [min(max(0, t), max(0, dur - 0.1)) for t in (first, second, third)]


def make_contact_sheet(video, out, record):
    font = os.path.join(FONT_DIR, "Anton-Regular.ttf")
    style = record.get("style") or {}
    inputs, filters = [], []
    times = _times(record)
    for i, t in enumerate(times):
        inputs += ["-ss", f"{t:.2f}", "-i", video]
        filters.append(f"[{i}:v]scale=360:640,setsar=1,trim=end_frame=1,setpts=PTS-STARTPTS[v{i}]")
    line1 = _label(" | ".join(str(style.get(k, "legacy")) for k in ("hook_type", "hook_style")))
    line2 = _label(" | ".join([str(style.get("caption_style", "")), str(style.get("length", "")),
                               str(record.get("source", {}).get("display", ""))]))
    textfile = out + ".label.txt"
    with open(textfile, "w") as f:
        f.write(line1)
    textfile2 = out + ".label2.txt"
    with open(textfile2, "w") as f:
        f.write(line2)

    def esc(p):
        return p.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    filters.append(
        "[v0][v1][v2]hstack=inputs=3,pad=1080:724:0:84:color=0x111111,"
        f"drawtext=fontfile='{esc(font)}':textfile='{esc(textfile)}':fontcolor=white:fontsize=30:x=16:y=8,"
        f"drawtext=fontfile='{esc(font)}':textfile='{esc(textfile2)}':fontcolor=0xffe600:fontsize=30:x=16:y=44[out]")
    # textfile paths above are safe because template output directories are ours; still use argv, not shell.
    try:
        subprocess.check_call(["ffmpeg", "-v", "error", "-y"] + inputs +
                              ["-filter_complex", ";".join(filters), "-map", "[out]", "-frames:v", "1", out])
    finally:
        for p in (textfile, textfile2):
            if os.path.exists(p):
                os.remove(p)
    return out


def write_contact_sheets(results, out_dir):
    sheets = []
    for r in results:
        base = os.path.splitext(r["file"])[0]
        out = base + ".contact.jpg"
        try:
            make_contact_sheet(r["file"], out, r)
            r["contact_sheet"] = out
            sheets.append(out)
        except Exception as e:
            log(f"contact sheet failed for {r['file']}: {e}")
    if len(sheets) > 1:
        combined = os.path.join(out_dir, "contact_sheet.jpg")
        inputs = []
        for p in sheets:
            inputs += ["-i", p]
        chain = "".join(f"[{i}:v]" for i in range(len(sheets))) + f"vstack=inputs={len(sheets)}[out]"
        try:
            subprocess.check_call(["ffmpeg", "-v", "error", "-y"] + inputs +
                                  ["-filter_complex", chain, "-map", "[out]", "-frames:v", "1", combined])
        except Exception as e:
            log(f"combined contact sheet failed: {e}")
    return sheets
