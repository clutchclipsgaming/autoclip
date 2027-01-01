"""ASS subtitle variants for styled renders."""
import re
from .edit import ass_time, ass_escape

STOP = set("""a an the and or but to of in on at for with from is am are was were be it i you he she we they
this that my your our their me him her them do did does have has had so just like um uh oh okay yeah""".split())


def hook_lines(hook):
    if "|" in hook:
        parts = [p.strip() for p in hook.split("|") if p.strip()]
    else:
        from .variants import two_lines
        parts = two_lines(hook).split("|")
    return parts[:3]


def _font_size(lines, base):
    longest = max((len(x) for x in lines), default=1)
    if longest <= 16:
        return base
    return max(52, int(base * 16 / longest))


def build_styled_ass(words, duration, hook, credit, hook_seconds, cap_y, hook_y, style):
    hs = style.get("hook_style", "top_yellow")
    cs = style.get("caption_style", "word_pop")

    looks = {
        "top_yellow": ("&H0000E6FF", "&H00000000", "&H90000000", 1, 10, 5),
        "white_box": ("&H00000000", "&H00FFFFFF", "&H00FFFFFF", 3, 16, 0),
        "red_accent": ("&H00FFFFFF", "&H002020E6", "&H002020E6", 3, 16, 0),
        "mid_frame_pop": ("&H00FFFFFF", "&H006020C0", "&H90000000", 1, 11, 5),
    }
    primary, outline, back, border, ow, shadow = looks.get(hs, looks["top_yellow"])
    cap_size = {"word_pop": 118, "two_line_subtitle": 66, "keyword_highlight": 88}.get(cs, 96)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Anton,{cap_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,8,3,5,60,60,0,1
Style: Hook,Anton,112,{primary},&H000000FF,{outline},{back},0,0,0,0,100,100,1,0,{border},{ow},{shadow},8,50,50,0,1
Style: Credit,Anton,58,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,3,14,0,8,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if hook:
        lines = [ass_escape(x.upper()) for x in hook_lines(hook)]
        size = _font_size(lines, 112 if hs != "mid_frame_pop" else 120)
        tags = f"\\pos(540,{hook_y})\\fs{size}"
        if hs == "red_accent" and len(lines) > 1:
            lines[1:] = ["{\\c&H0000E6FF&}" + x for x in lines[1:]]
        if hs == "mid_frame_pop":
            tags = (f"\\an5\\pos(540,930)\\fs{size}\\fscx45\\fscy45"
                    "\\t(0,160,\\fscx112\\fscy112)\\t(160,280,\\fscx100\\fscy100)")
        text = "\\N".join(lines)
        ev.append(f"Dialogue: 1,{ass_time(0)},{ass_time(min(hook_seconds, duration))},Hook,,0,0,0,,{{{tags}}}{text}")

    if credit:
        ev.append(f"Dialogue: 2,{ass_time(0)},{ass_time(duration)},Credit,,0,0,0,,{{\\pos(540,150)}}{ass_escape(credit)}")

    def add(st, en, text):
        st = max(0.0, st); en = min(duration, en)
        if en > st + 0.005:
            ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{text}")

    words = [w for w in words if w.get("word")]
    max_words = {"word_pop": 1, "two_line_subtitle": 7, "keyword_highlight": 3}.get(cs, 3)
    chunks, cur = [], []
    for w in words:
        cur_len = len(" ".join(x["word"] for x in cur))
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > 0.8
                    or cur[-1]["word"].endswith((".", "!", "?", ","))
                    or (cs == "two_line_subtitle" and cur_len + len(w["word"]) + 1 > 42)
                    or (cs == "keyword_highlight" and cur_len + len(w["word"]) + 1 > 24)):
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
        toks = [ass_escape(w["word"]) for w in c]
        pos = f"\\pos(540,{cap_y})"

        if cs == "word_pop":
            t = toks[0].upper()
            size = min(cap_size, max(54, int(cap_size * 12 / max(len(t), 1))))
            add(st, en, "{" + pos + f"\\fs{size}\\fscx70\\fscy70\\t(0,90,\\fscx115\\fscy115)"
                "\\t(90,180,\\fscx100\\fscy100)}" + t)
        elif cs == "two_line_subtitle":
            if len(toks) >= 3:
                k = min(range(1, len(toks)),
                        key=lambda j: max(len(" ".join(toks[:j])), len(" ".join(toks[j:]))))
                lines = [" ".join(toks[:k]), " ".join(toks[k:])]
            else:
                lines = [" ".join(toks)]
            longest = max(len(x) for x in lines)
            size = min(cap_size, max(44, int(cap_size * 25 / max(longest, 1))))
            add(st, en, "{" + pos + f"\\fs{size}" + "}" + "\\N".join(lines))
        else:
            upper = [t.upper() for t in toks]
            candidates = []
            for j, t in enumerate(upper):
                clean = re.sub(r"[^A-Za-z0-9$%]", "", t).lower()
                if clean and clean not in STOP:
                    candidates.append((100 if any(ch.isdigit() for ch in clean) else len(clean), j))
            if not candidates:
                candidates = [(len(t), j) for j, t in enumerate(upper)]
            key = max(candidates)[1]
            upper[key] = "{\\c&H0066FF00&}" + upper[key] + "{\\c&H00FFFFFF&}"
            longest = len(" ".join(toks))
            size = min(cap_size, max(48, int(cap_size * 20 / max(longest, 1))))
            add(st, en, "{" + pos + f"\\fs{size}" + "}" + " ".join(upper))
    return header + "\n".join(ev) + "\n"
