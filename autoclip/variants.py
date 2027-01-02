"""Heuristic hooks, title templates and tag sets. No paid APIs."""
import re
from .common import clean_text, title_is_weak
from .metadata import make_metadata, make_hook, make_title, _trim_tail
from . import hooks as hq

HOOK_TYPES = ["curiosity", "question", "quote", "wait_for_it", "stakes"]
HOOK_STYLES = ["top_yellow", "white_box", "red_accent", "mid_frame_pop"]
CAPTION_STYLES = ["word_pop", "two_line_subtitle", "keyword_highlight"]
LENGTHS = {"12-20": (12.0, 20.0), "20-35": (20.0, 35.0), "35-50": (35.0, 50.0)}
TITLE_TEMPLATES = ["streamer_prefix", "streamer_suffix", "streamer_question", "streamer_reaction"]
TAG_SETS = ["streamer_focus", "gaming_general", "funny_moments", "shorts_discovery"]

OPTIONS = {
    "hook_type": HOOK_TYPES,
    "hook_style": HOOK_STYLES,
    "caption_style": CAPTION_STYLES,
    "length": list(LENGTHS),
    "title_template": TITLE_TEMPLATES,
    "tag_set": TAG_SETS,
}
CORE = ("hook_type", "hook_style", "caption_style", "length")

STOP = set("""a an the and or but if to of in on at for with from by is am are was were be been being it its it's
this that these those i i'm i've me my we we're you you're your he he's him his she her they they're them their
what who which when where why how do does did don't not no yes so just like um uh oh okay ok well yeah then there
here have has had can could would should will gonna wanna really very all one about as into out up get got go
going know mean say said want need thing things something some any""".split())
FUNNY = set("""laugh laughing haha hilarious funny crazy insane ridiculous wild crazy stupid bro dude damn lmao
weird awkward cringe joke joking never nevermind unbelievable absurd shut die died dead lost fail failed""".split())
STAKES = set("""money dollar dollars bucks thousand million billion hundred win won lose lost bet wager prize prize
tournament challenge risk risked first last contract paid pay prize cash percent million seconds minutes hours
days final wins loses winning losing record""".split())
NUMWORD = set("""one two three four five six seven eight nine ten twenty thirty fifty hundred thousand million
billion""".split())
BAD = set("""fuck fucking fucks shit bullshit bitch bitches ass asshole dick pussy nigga nigger""".split())


def combo_id(style):
    return "|".join(str(style.get(k, "")) for k in CORE)


def all_words(segments):
    return [w for s in segments for w in s.get("words", []) if w.get("word")]


def feasible_lengths(src_dur, max_len=58.0):
    d = min(float(src_dur), float(max_len))
    return [name for name, (lo, hi) in LENGTHS.items() if d + 0.001 >= lo]


def choose_cut(src_dur, segments, bucket, max_len=58.0):
    """Return (start, end) inside the requested bucket, preferring sentence boundaries."""
    lo, hi = LENGTHS[bucket]
    limit = min(float(src_dur), float(max_len))
    words = all_words(segments)
    # If the source itself fits the bucket, keep all of it.
    if limit <= hi + 0.001 and limit >= lo:
        return 0.0, round(limit, 3)
    full = min(float(src_dur), max(limit, float(max_len)))
    starts = [0.0]
    for i, w in enumerate(words):
        if i > 0 and (words[i - 1]["word"].endswith((".", "!", "?")) or w["start"] - words[i - 1]["end"] > 0.8):
            st = max(0.0, w["start"] - 0.1)
            if st <= 12.0 and float(src_dur) - st >= lo:
                starts.append(st)
    target = (lo + hi) / 2.0
    best = None
    for st in starts:
        upper = min(hi, float(src_dur) - st, float(max_len))
        if upper + 0.001 < lo:
            continue
        ends = [(st + target if target <= upper else st + upper, 0)]
        for w in words:
            e = w["end"] + 0.12
            if lo <= e - st <= upper:
                ends.append((e, 2 if w["word"].endswith((".", "!", "?")) else 1))
        for en, boundary in ends:
            length = en - st
            if length < lo - 0.001:
                continue
            spoken = sum(1 for w in words if w["start"] >= st and w["end"] <= en)
            density = spoken / max(length, 1)
            # Keep the opening unless a later sentence is clearly richer in speech.
            score = density + 0.65 * boundary - abs(length - target) * 0.025 - st * 0.18
            if best is None or score > best[0]:
                best = (score, st, en)
    if best is None:
        return 0.0, round(limit, 3)
    return round(best[1], 3), round(best[2], 3)


def slice_segments(segments, start, end):
    out = []
    for s in segments:
        ws = [dict(w) for w in s.get("words", []) if w["start"] >= start - 0.05 and w["end"] <= end + 0.05]
        if ws:
            out.append({"start": ws[0]["start"], "end": ws[-1]["end"],
                        "text": " ".join(w["word"] for w in ws), "words": ws})
        elif not s.get("words") and s.get("start", 0) >= start and s.get("end", 0) <= end:
            out.append(dict(s))
    return out


def _norm(w):
    return re.sub(r"[^a-z0-9'$%]", "", w.lower().replace("’", "'"))


def sentences(segments):
    out = []
    for s in segments:
        ws = s.get("words") or []
        if ws:
            cur = []
            for w in ws:
                cur.append(w)
                if w["word"].endswith((".", "!", "?")):
                    out.append(cur); cur = []
            if cur:
                out.append(cur)
        elif s.get("text"):
            for part in re.split(r"(?<=[.!?])\s+", s["text"]):
                if part.strip():
                    out.append([{"word": x, "p": 0.8, "start": 0, "end": 0} for x in part.split()])
    return out


def phrases(segments, max_words=7):
    """Candidate short transcript phrases with confidence."""
    out, seen = [], set()
    for sent in sentences(segments):
        raw = [w for w in sent if w.get("word")]
        # Remove immediate repetitions common in ASR.
        ws = []
        for w in raw:
            if ws and _norm(ws[-1]["word"]) == _norm(w["word"]):
                continue
            ws.append(w)
        for i in range(len(ws)):
            if i > 0 and _norm(ws[i]["word"]) in {"um", "uh", "and", "but", "so", "like"}:
                continue
            for n in range(3, max_words + 1):
                if i + n > len(ws):
                    break
                part = ws[i:i+n]
                full = i == 0 and i + n == len(ws)
                first, last = _norm(part[0]["word"]), _norm(part[-1]["word"])
                if first in {"um", "uh", "and", "but", "so", "like", "oh", "okay"}:
                    continue
                toks = [clean_text(w["word"]).replace("|", "") for w in part]
                text = " ".join(t for t in toks if t).strip(" ,;:-")
                text = text.replace('"', "")
                if not full:
                    text = _trim_tail(text)
                if last in BAD:
                    continue
                tw = text.split()
                if len(tw) < 3 or len(text) > 42:
                    continue
                conf = sum(float(w.get("p", 1)) for w in part) / len(part)
                if conf < 0.45:
                    continue
                words = [_norm(x) for x in tw]
                if any(x in BAD for x in words):
                    continue
                content = sum(1 for x in words if x and x not in STOP)
                if content < 1:
                    continue
                key = text.lower()
                if key in seen:
                    continue
                bigrams = list(zip(words, words[1:]))
                if len(bigrams) != len(set(bigrams)):
                    continue
                seen.add(key)
                ends = len(tw) == len(part) and (i + n == len(ws) or part[-1]["word"].endswith((".", "!", "?", ",")))
                begins = i == 0 or (i > 0 and ws[i - 1]["word"].endswith(","))
                score = (conf * 2 + min(content, 3) * 0.45 + (2.0 if full else 0)
                         + (1.5 if begins else 0) + (1.2 if ends else 0)
                         - abs(len(tw) - 5) * 0.12)
                if _norm(tw[0]) in {"of", "to", "in", "on", "with", "from", "the", "a", "an"} and not begins:
                    score -= 1.5
                final_word = part[len(tw) - 1]["word"]
                if final_word.endswith(","):
                    score -= 1.3
                if _norm(tw[-1]) in {"yes", "has", "have", "had", "is", "are", "was", "of", "the", "a", "an", "to",
                                      "and", "or", "but", "with", "my", "your", "his", "her", "their"}:
                    score -= 2.0
                original = " ".join(w["word"] for w in part[:len(tw)])
                out.append({"text": text, "score": score, "words": words, "original": original,
                            "begins": begins, "complete": begins and ends})
    out.sort(key=lambda p: -p["score"])
    return out


def two_lines(text, limit=20):
    """Balance a hook into at most two lines where possible."""
    text = text.upper().strip()
    if "|" in text:
        parts = [p.strip() for p in text.split("|") if p.strip()]
        if len(parts) == 2 and all(len(p) <= 34 for p in parts):
            return "|".join(parts)
        text = " ".join(parts)
    words = text.split()
    if len(text) <= limit or len(words) < 2:
        return text
    best = min(range(1, len(words)),
               key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:]))))
    return " ".join(words[:best]) + "|" + " ".join(words[best:])


def _best(ps, bonus=None):
    if not ps:
        return None
    if bonus is None:
        return ps[0]
    return max(ps, key=lambda p: p["score"] + bonus(p))


def generate_hook(hook_type, clip, segments):
    """Generate a validated hook, or use a vetted template for the clip's mood."""
    if not hq.enough_transcript(segments):
        return hq.fallback_hook(clip, segments, hook_type), "template_fallback"
    hook, origin = _generate_hook(hook_type, clip, segments)
    if origin != "transcript" or hq.hook_problem(hook, segments, clip):
        if hook_type == "question" or not hq.enough_transcript(segments):
            return hq.fallback_hook(clip, segments, hook_type), "template_fallback"
        return _generate_short_fallback(hook_type, clip, segments)
    if any(len(line) > 34 for line in hook.split("|")):
        return _generate_short_fallback(hook_type, clip, segments)
    if len(hook.split("|")) > 3:
        return hq.fallback_hook(clip, segments, hook_type), "template_fallback"
    return hook, origin


def _generate_short_fallback(hook_type, clip, segments):
    """Use another valid complete phrase when the first hook is too wide."""
    for p in phrases(segments):
        if p["complete"] and p["original"].rstrip().endswith((".", "!", "?")) and len(p["text"]) <= 30 and not hq.grammar_problem(p["text"]):
            text = p["text"].upper().rstrip(" .,")
            if hook_type == "curiosity":
                return two_lines((text if text.endswith(("?", "!")) else text + "...") + "|HERE'S WHAT HAPPENED"), "transcript"
            if hook_type == "wait_for_it":
                return two_lines(text), "transcript"
            if hook_type == "quote":
                return '"' + two_lines(text) + '"', "transcript"
            return two_lines(text), "transcript"
    return hq.fallback_hook(clip, segments, hook_type), "template_fallback"


def _generate_hook(hook_type, clip, segments):
    """Build a candidate hook from complete transcript phrases."""
    display = (clip.get("display") or clip.get("login") or "Streamer").upper()
    ps = [p for p in phrases(segments) if p["complete"] and p["original"].rstrip().endswith((".", "!", "?")) and not hq.grammar_problem(p["text"])]
    complete = [p for p in ps if p["complete"]]
    begins = [p for p in ps if p["begins"]]
    # Prefer whole sentences; allow beginnings of sentences before taking interior fragments.
    preferred = complete or begins or ps
    if not ps:
        base = make_hook(clip.get("title", ""), segments, clip.get("display") or display)
        return two_lines(base), "title_fallback"

    def pool(limit):
        return ([p for p in preferred if len(p["text"]) <= limit]
                or [p for p in preferred if len(p["text"]) <= 34]
                or [p for p in begins if len(p["text"]) <= limit]
                or [p for p in ps if len(p["text"]) <= limit]
                or ps)

    p = pool(26)[0]
    q = p["text"].upper().rstrip(" .,!?")

    if hook_type == "question":
        starters = {"what", "who", "why", "how", "when", "where", "did", "didn't", "do", "does", "is", "are",
                    "can", "could", "will", "would", "have", "has", "was", "should", "am", "aren't", "isn't"}
        qs = [x for x in ps if x["begins"] and x["original"].rstrip().endswith("?")
              and x["words"][0] in starters and len(x["text"]) <= 40]
        if qs:
            return two_lines(qs[0]["text"].rstrip(" ?!.,") + "?"), "transcript"
        return hq.fallback_hook(clip, segments, "question"), "template_fallback"

    if hook_type == "quote":
        def funny(x):
            b = sum(1.8 for w in x["words"] if w in FUNNY)
            if x["original"].rstrip().endswith("!"):
                b += 1.5
            if x["original"].rstrip().endswith("?"):
                b += 0.4
            return b
        x = _best(pool(36), funny)
        text = x["text"].upper().strip(" .,")
        return '"' + two_lines(text) + '"', "transcript"

    if hook_type == "wait_for_it":
        prefix = f"{display} SAID"
        if len(prefix) <= 24:
            return two_lines(f'{prefix}|"{q}"') if len(q) <= 34 else two_lines(q), "transcript"
        return two_lines(q), "transcript"

    if hook_type == "stakes":
        def stake(x):
            return sum(3.0 if re.search(r"\d", w) else 1.5 if w in STAKES or (w in NUMWORD and w != "one") else 0
                       for w in x["words"])
        extra = [x for x in ps if len(x["text"]) <= 34 and x["complete"]]
        x = _best(extra or pool(30), stake)
        xtext = x["text"].upper().rstrip(" .,")
        return two_lines(xtext), "transcript"

    # curiosity / story
    def story(x):
        return sum(0.8 for w in x["words"] if w in {"secret", "secrets", "story", "suddenly", "truth", "remember",
                                                     "yesterday", "today", "actually", "plan", "told"})
    p = _best(pool(28), story)
    raw = p["text"].upper().rstrip(" .,")
    q = raw if raw.endswith(("?", "!")) else raw + "..."
    return two_lines(f"{q}|HERE'S WHAT HAPPENED"), "transcript"


def _finish_title(text, display):
    text = text.replace("<", "").replace(">", "")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?i)#shorts\b", "", text).strip()
    if display.lower() not in text.lower():
        text = f"{display}: {text}"
    limit = 100 - len(" #shorts")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(" -|:,")
        if display.lower() not in text.lower():
            text = f"{display}: " + text[:limit - len(display) - 2]
    return text + " #shorts"


def apply_variants(clip, segments, cfg, style):
    meta = make_metadata(clip, segments, cfg)
    display = clip.get("display") or clip["login"]
    hook, origin = generate_hook(style["hook_type"], clip, segments)
    meta["hook"] = hook
    meta["hook_origin"] = origin

    hook_plain = hook.replace("|", " ").replace('"', "").strip()
    # Sentence case keeps titles readable.
    hook_base = hook_plain.lower()
    hook_base = re.sub(r"\b" + re.escape(display.lower()) + r"\b", display, hook_base)
    hook_base = re.sub(r"\bi\b", "I", hook_base)
    if hook_base:
        hook_base = hook_base[0].upper() + hook_base[1:]
    enough = hq.enough_transcript(segments)
    good_ps = [p for p in phrases(segments) if p["complete"] and p["original"].rstrip().endswith((".", "!", "?")) and not hq.grammar_problem(p["text"])] if enough else []
    source_title_ok = not hq.title_problem(clip.get("title", ""), display)
    fallback_title = hq.fallback_title(clip, segments, style["title_template"])
    if source_title_ok:
        base = clean_text(clip["title"])
    elif good_ps:
        base = good_ps[0]["text"]
    else:
        base = fallback_title
    base = base.strip(" .")
    if len(base) > 58:
        base = _trim_tail(base[:58].rsplit(" ", 1)[0])
        tail = base.split()
        while len(tail) > 2 and _norm(tail[-1]) in {"has", "have", "had", "is", "are", "was", "were", "in", "of", "the", "a", "and", "to", "with"}:
            tail.pop()
        base = " ".join(tail)
    base = re.sub(r"\b" + re.escape(display) + r"\b", display, base, flags=re.I)
    if base:
        base = base[0].upper() + base[1:]
    has_name = display.lower() in base.lower()
    # Remove the streamer's own name from the start so suffix/other templates don't repeat it.
    without = re.sub(r"^" + re.escape(display) + r"\s*[:,|—-]\s*", "", base, flags=re.I).strip() or base
    if without != base:
        without = without[0].upper() + without[1:]
    tt = style["title_template"]
    quote_fallback = False
    if tt == "streamer_prefix":
        title = base if has_name else f"{display}: {base}"
    elif tt == "streamer_suffix":
        title = base if display.lower() in without.lower() else f"{without} | {display}"
    elif tt == "streamer_question":
        good = good_ps
        quote_fallback = not bool(good)
        quote = (good[0]["text"] if good else base).strip(" ?!.,")
        if len(quote) > 42:
            quote_fallback = True
        quote = quote[0].upper() + quote[1:] if quote else quote
        title = f'Why did {display} say "{quote}"?'
        if display.lower() in quote.lower():
            title = f'Did you catch this {display} moment: "{quote}"?'
    elif tt == "streamer_reaction":
        title = f"{without} — highlight with {display}" if display.lower() not in without.lower() else f"Watch this moment: {without}"
    else:
        title = make_title(clip.get("title", ""), segments, display)
    title_base_bad = not source_title_ok and not good_ps
    final_base_bad = bool(hq.title_problem(base, display))
    meta["title_origin"] = "source_or_transcript"
    if title_base_bad or final_base_bad:
        title = fallback_title
        meta["title_origin"] = "template_fallback"
    elif tt == "streamer_question" and quote_fallback:
        title = fallback_title
        meta["title_origin"] = "template_fallback"
    meta["title"] = _finish_title(title, display)
    meta["mood"] = hq.mood_of(clip, segments)

    tag_name = re.sub(r"[^A-Za-z0-9]", "", display)
    sets = {
        "streamer_focus": (list(clip.get("streamer_tags", [])) + [f"{display} funniest moments", f"{display} twitch"],
                           [f"#{tag_name}", "#streamerclips"]),
        "gaming_general": (["gaming", "gaming clips", "twitch", "twitch clips", "video games"],
                           ["#gaming", "#twitchclips"]),
        "funny_moments": (["funny moments", "funny gaming", "streamer fails", "gaming reactions"],
                          ["#funny", "#gamingmemes"]),
        "shorts_discovery": (["youtube shorts", "shorts", "viral shorts", "stream highlights", "best stream moments"],
                             ["#shortsfeed", "#streamer"]),
    }
    extra, hs = sets[style["tag_set"]]
    tags = list(dict.fromkeys([display, "shorts", f"{display} clips"] + extra + ["clutch clips gaming"]))
    kept, total = [], 0
    for t in tags:
        if total + len(t) + 1 <= 480:
            kept.append(t); total += len(t) + 1
    meta["tags"] = kept

    # Rotate supplementary hashtags, always retaining #shorts and the campaign's streamer hashtag.
    unique, seen = [], set()
    for h in ["#shorts", f"#{tag_name}"] + hs:
        if h.lower() not in seen:
            unique.append(h); seen.add(h.lower())
    old = " ".join(meta.get("hashtags", []))
    new = " ".join(unique)
    if old and old in meta["description"]:
        meta["description"] = meta["description"].replace(old, new)
    meta["hashtags"] = unique
    return meta
