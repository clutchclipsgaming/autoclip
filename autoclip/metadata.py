"""Titles, hooks, descriptions and tags."""
import re
from .common import clean_text, title_is_weak

FILLER = {"um", "uh", "like", "so", "and", "but", "the", "i", "you", "yeah", "okay", "ok", "oh"}


def transcript_text(segments):
    return " ".join(s["text"] for s in segments).strip()


def phrase_from_transcript(segments, max_words=7, min_conf=0.6):
    """Pick a short phrase from the transcript, using only words Whisper was confident about."""
    words = [w for s in segments for w in s.get("words", [])]
    # sentences built from confident words only
    sentences, cur = [], []
    for w in words:
        if w.get("p", 1.0) < 0.45:
            if cur:
                sentences.append(cur); cur = []
            continue
        cur.append(w)
        if w["word"].endswith((".", "!", "?")):
            sentences.append(cur); cur = []
    if cur:
        sentences.append(cur)
    for sent in sentences:
        conf = sum(w.get("p", 1.0) for w in sent) / len(sent)
        toks = clean_text(" ".join(w["word"] for w in sent)).split()
        while toks and toks[0].lower().strip(".,!?") in FILLER | {"oh", "good", "hey"}:
            toks = toks[1:]
        content = [t for t in toks if t.lower().strip(".,!?") not in FILLER]
        if conf >= min_conf and len(content) >= 3:
            return " ".join(toks[:max_words]).strip(" .,!?")
    return ""


TAIL_WORDS = {"in", "on", "at", "to", "the", "a", "an", "of", "and", "or", "for", "with", "his", "her", "their",
              "is", "was", "that", "this", "from", "by", "as", "but", "so", "my", "your"}


def _trim_tail(text):
    words = text.split()
    while len(words) > 2 and words[-1].lower().strip(".,!?\"'") in TAIL_WORDS:
        words.pop()
    return " ".join(words).rstrip(" ,.-")


def make_hook(clip_title, segments, display):
    if not title_is_weak(clip_title):
        base = clean_text(clip_title)
    else:
        base = f"{display} funny moment"  # transcript text is too unreliable for on-screen hooks
    words = base.upper().split()
    # keep hooks short: max 8 words / 40 chars
    out = []
    for w in words:
        if len(out) >= 8 or len(" ".join(out + [w])) > 40:
            break
        out.append(w)
    return _trim_tail(" ".join(out)) or display.upper()


def make_title(clip_title, segments, display):
    if not title_is_weak(clip_title):
        base = clean_text(clip_title)
    else:
        base = "Funny Moment"
    base = base[0].upper() + base[1:] if base else "Funny Moment"
    suffix = " #shorts"
    if display.lower() not in base.lower():
        head = f"{display}: "
    else:
        head = ""
    room = 70 - len(suffix) - len(head) - 1
    if len(base) > room:
        cut = base[:room].rsplit(" ", 1)[0] or base[:room]
        base = cut.rstrip(" ,.-")
    base = _trim_tail(base)
    title = f"{head}{base}{suffix}"
    return title.replace("<", "").replace(">", "")[:100]


def make_metadata(clip, segments, cfg):
    display = clip["display"]
    mcfg = cfg.get("metadata", {})
    title = make_title(clip["title"], segments, display)
    hook = make_hook(clip["title"], segments, display)
    tag_name = re.sub(r"[^A-Za-z0-9]", "", display)
    hashtags = ["#shorts", f"#{tag_name}"] + [h for h in mcfg.get("hashtags", []) if h.lower() not in ("#shorts",)]
    hashtags = list(dict.fromkeys(hashtags))[:5]
    desc_lines = [
        f"{display} clip.",
        "",
        f"Credit: @{display} on Twitch",
        f"Source clip: {clip['url']}",
        "",
        mcfg.get("description_footer", ""),
        "",
        " ".join(hashtags),
    ]
    description = "\n".join(desc_lines).strip() + "\n"
    tags = list(dict.fromkeys([display, display.lower()] + clip.get("streamer_tags", []) + mcfg.get("base_tags", [])))
    # YouTube tag list limit is 500 chars total
    kept, total = [], 0
    for t in tags:
        if total + len(t) + 1 > 480:
            break
        kept.append(t); total += len(t) + 1
    return {"title": title, "hook": hook, "description": description, "tags": kept,
            "hashtags": hashtags, "credit": f"@{display}"}


def vet_legacy_metadata(meta, clip, segments):
    """Apply the same hook and title checks to the original single-style output."""
    from . import hooks
    meta = dict(meta)
    display = clip["display"]
    problem = hooks.hook_problem(meta.get("hook", ""), segments, clip)
    if problem:
        meta["hook"] = hooks.fallback_hook(clip, segments, "curiosity")
        meta["hook_origin"] = "template_fallback"
    else:
        meta["hook_origin"] = "title_or_transcript"
    if hooks.title_problem(clip.get("title", ""), display):
        ps = []
        if hooks.enough_transcript(segments):
            from .variants import phrases
            ps = [p for p in phrases(segments) if p["complete"] and not hooks.grammar_problem(p["text"])]
        if ps:
            text = ps[0]["text"]
            title = text if display.lower() in text.lower() else f"{display}: {text}"
            meta["title"] = title[:92].rstrip() + " #shorts"
            meta["title_origin"] = "transcript"
        else:
            meta["title"] = hooks.fallback_title(clip, segments) + " #shorts"
            meta["title_origin"] = "template_fallback"
    else:
        meta["title_origin"] = "source"
    meta["mood"] = hooks.mood_of(clip, segments)
    return meta
