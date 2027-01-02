"""Validation of hooks and titles, with vetted fallback templates for each mood."""
import re
import zlib
from .common import clean_text, title_is_weak

MIN_TRANSCRIPT_WORDS = 20
MIN_CONFIDENCE = 0.55

# Each template is a complete, grammatical sentence. Keep lines short enough for vertical video.
TEMPLATES = {
    "funny": ["THIS GETS FUNNIER|AS IT GOES", "{name} SAID SOMETHING|VERY FUNNY", "NOBODY EXPECTED|THIS TO HAPPEN",
              "CAN YOU WATCH THIS|WITHOUT LAUGHING?"],
    "rage": ["WATCH WHAT MADE|{name} LOSE PATIENCE", "{name} SAID SOMETHING|WHILE ANGRY", "THIS MOMENT MADE|{name} VERY ANGRY",
             "WHY DID {name}|GET SO UPSET?"],
    "shock": ["NOBODY SAW|THIS COMING", "{name} SAID SOMETHING|VERY SURPRISING", "DID YOU EXPECT|THIS TO HAPPEN?",
              "THIS CAUGHT {name}|BY SURPRISE"],
    "competitive": ["EVERYTHING COMES DOWN|TO THIS MOMENT", "WATCH {name}|TRY TO PULL THIS OFF", "CAN {name}|MAKE THIS WORK?",
                    "{name} SAID SOMETHING|ABOUT THIS ROUND"],
    "curious": ["{name} SAID SOMETHING|ON STREAM", "WHAT WILL {name}|SAY NEXT?", "HERE IS WHAT|{name} HAD TO SAY",
                "LISTEN UNTIL|THE END OF THIS"],
}

TITLES = {
    "funny": ["{name} shares a hilarious stream moment", "Why is this {name} moment so funny?",
              "Watch this hilarious moment from {name}", "You have to hear what happened to {name}"],
    "rage": ["{name} loses patience during a stream", "Watch what made {name} lose patience",
             "This stream moment frustrated {name}", "Why did {name} get so upset?"],
    "shock": ["This unexpected moment surprised {name}", "Watch {name} react to a surprise",
              "Did you expect this from {name}?", "{name} did not see this coming"],
    "competitive": ["{name} tries to make this round count", "Watch {name} take on a challenge",
                    "Can {name} pull off this play?", "Everything comes down to this for {name}"],
    "curious": ["{name} tells a story on stream", "Listen to what {name} said on stream",
                "What did {name} say on stream?", "Watch this conversation with {name}"],
}

MOOD_WORDS = {
    "rage": set("rage raged raging angry mad furious quit annoyed pissed frustrated crash".split()),
    "funny": set("laugh laughing laughed hilarious funny haha lmao lol joke joking joked kidding cringe awkward prank".split()),
    "shock": set("crazy insane unbelievable shocked shock died dead die holy wild impossible omg scared".split()),
    "competitive": set("win won winning lose lost tournament challenge bet dollars money final round clutch game".split()),
}

VERBS = set("""am is are was were be been being i'm you're he's she's it's we're they're that's there's what's who's
here's where's how's let's isn't aren't wasn't weren't don't doesn't didn't can't couldn't won't wouldn't shouldn't
haven't hasn't hadn't i've i'd i'll you've you'll you'd we've we'll we'd they've they'll they've he's can't cannot
have has had do does did can could will would shall should may might must want wants wanted need needs needed
go goes going went gone get gets got gotten getting make makes made take takes took taken know knows knew think
thinks thought say says said tell tells told see sees saw seen look looks looked looking come comes came coming
give gives gave play plays played playing win wins won lose loses lost try tries trying tried start starts started
keep keeps kept let puts put pay pays paid expect expected expects feel feels felt find found hear heard leave left
love loves like likes liked hate hates remember know mean means meant believe believes believed wait watch stop
stopped run ran eat ate live lives lived die died dies kill killed help helps use used work works worked ask asks
asked guess finish finishes happened happens happen seem seems stay hold talk talking laugh laughing laugh fight
turn turned change changed show showed bring brought buy bought sell sold send sent call called move moved
sit sat stand stood write wrote read throw threw catch caught hit break broke broken understand forgot forget
choose chose meet met teach taught wear wore wears drive drove become became care cares cost costs deserve""".split())

END_BAD = set("""getting another started keeps trying a an the and or but if to of in on at for with from by as into than because that which who whom my your
his her their our its is am are was were be been being have has had do does did will would should can could
not very so i i'm he she we they it's just really um uh w l gonna wanna""".split())
START_BAD = set("""and or but of in on at for with from by as into than because which whom to um uh w l
is_ are_ the_ my_ him himself then also""".split())
SLANG = set("lmao lmfao lol xd omg wtf wtff ngl fr frfr bruh gg ggs".split())
BAD_WORDS = set("fuck fucking fucks shit bullshit bitch bitches ass asshole dick pussy nigga nigger".split())

# Common transcription and chat typos.
TYPOS = set("ti teh thier becuase becouse definately seperate alot ur u dont doesnt didnt cant wont im gonna_ wana wanna_ wat wht pls plz".split())
TYPOS = {x for x in TYPOS if not x.endswith("_")}

BAD_PATTERNS = [
    r"\bi (is|are|was were|has|does|don't is)\b", r"\bi am am\b",
    r"\b(he|she|it) (are|am|were|have|do|don't|go|want|need)\b",
    r"\b(you|we|they) (is|am|has|does|doesn't|was)\b",
    r"\b(you|they|we) am\b",
    r"\b(a|an|the|my|your|his|their|our) (a|an|the|my|your|and|or)\b",
    r"\b(is|are|was|were) (is|are|am|was|were)\b",
    r"\b(to|of|for|with) (and|or|but|of|to)\b",
    r"\b(and|or|but) (and|or|but)\b",
    r"\bwho's \w+'s\b", r"\b(who's|what) \w+'s (dead|gone|here)\b",
    r"\b(rage quit|raging)$",
    r"\bi (goes|wants|needs|says|thinks|knows)\b",
    r"\bmore better\b", r"\bcan able\b",
    r"\b(did|does|could|would|should|will|can) (you|he|she|it|we|they|i) (went|saw|took|paid|made|knew)\b",
]


def tokens(text):
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?|\$[0-9]+", (text or "").lower().replace("’", "'"))


def transcript_words(segments):
    out = []
    for s in segments or []:
        if s.get("words"):
            out.extend(w for w in s["words"] if tokens(w.get("word", "")))
        else:
            out.extend({"word": w, "p": .8} for w in (s.get("text") or "").split() if tokens(w))
    return out


def enough_transcript(segments):
    ws = transcript_words(segments)
    good = [w for w in ws if float(w.get("p", 1.0)) >= MIN_CONFIDENCE]
    if len(good) < MIN_TRANSCRIPT_WORDS:
        return False
    unique = set(t for w in good for t in tokens(w["word"]))
    return len(unique) >= 10 and len(good) >= .6 * len(ws)


def grammar_problem(text):
    """Return a reason string if the text is incomplete, slangy or ungrammatical; otherwise None."""
    raw = (text or "").replace("|", " ").strip()
    ts = tokens(raw)
    if len(ts) < 3:
        return "too few words"
    if any(len(t) == 1 and t.isalpha() and t not in {"i", "a"} for t in ts):
        return "isolated letter or chat abbreviation"
    if any(t in SLANG for t in ts):
        return "chat shorthand"
    if any(t in {"uh", "um", "uhh", "umm", "hmm", "hm", "huh", "erm", "mm", "mhm", "nah", "cuz"} for t in ts):
        return "filler or incomplete speech"
    if ts[-1] in {"want", "wants", "wanted", "need", "needs", "needed", "think", "thinks", "said",
                  "tell", "told", "give", "gave", "take", "took", "make", "made", "really", "actually",
                  "because", "when", "where", "while", "yes", "yeah", "like"}:
        return "ends mid-sentence"
    if any(t in BAD_WORDS for t in ts):
        return "profanity"
    if any(t in TYPOS for t in ts):
        return "misspelled word"
    if any(a == b for a, b in zip(ts, ts[1:])):
        return "repeated word"
    if ts[0] in START_BAD or ts[0] in {"used", "was", "were", "been", "being", "am"}:
        return "starts mid-sentence"
    if ts[-1] in END_BAD:
        return "ends mid-sentence"
    joined = " ".join(ts)
    for p in BAD_PATTERNS:
        if re.search(p, joined):
            return "grammatical mismatch"
    for a, b in zip(ts, ts[1:]):
        if a == "a" and b[0] in "aeio" and b not in {"one", "once"}:
            return "wrong article"
        if a == "an" and b[0] not in "aeiouh" and not b.isdigit():
            return "wrong article"
    verb = any(t in VERBS or (len(t) > 4 and t.endswith(("ed", "ing")) and t not in
                              {"something", "anything", "nothing", "everything", "morning", "during", "red"})
               for t in ts)
    if not verb:
        return "no verb"
    if ts[0] in {"rage", "raging"}:
        return "incomplete sentence"
    return None


def display_name(clip):
    return clip.get("display") or clip.get("login") or "The streamer"


def mood_of(clip, segments):
    title = clip.get("title") or ""
    for name in {display_name(clip), clip.get("login") or ""}:
        if name:
            title = re.sub(re.escape(name), " ", title, flags=re.I)
    # YourRAGE is often called "Rage" in clip titles.
    if "rage" in display_name(clip).lower():
        title = re.sub(r"^\s*rage\b", " ", title, flags=re.I)
    words = tokens(" ".join(w["word"] for w in transcript_words(segments)) + " " + title)
    scores = {m: sum(2 if w in vocab else 0 for w in words) for m, vocab in MOOD_WORDS.items()}
    best = max(scores, key=lambda m: scores[m])
    return best if scores[best] > 0 else "curious"


def _index(clip, salt, n):
    key = str(clip.get("slug") or clip.get("url") or clip.get("title") or "") + "|" + salt
    return zlib.crc32(key.encode("utf-8")) % n


def fallback_hook(clip, segments, hook_type="curiosity"):
    mood = mood_of(clip, segments)
    bank = TEMPLATES[mood]
    name = display_name(clip).upper()
    if hook_type == "question":
        choices = [i for i, t in enumerate(bank) if t.endswith("?")]
        i = choices[_index(clip, hook_type, len(choices))]
    elif hook_type == "wait_for_it":
        choices = [i for i, t in enumerate(bank) if t.startswith("{name} SAID SOMETHING|")]
        i = choices[0] if choices else 0
        from .metadata import specific_quote
        from .variants import two_lines
        quote = specific_quote(segments)
        if quote:
            return two_lines(quote)
    elif hook_type == "quote":
        i = 0
    elif hook_type == "stakes":
        i = 1 if mood != "curious" else 3
    else:
        i = _index(clip, hook_type, len(bank))
    hook = bank[i].format(name=name)
    # Long streamer names should not overflow the frame.
    if max(len(x) for x in hook.split("|")) > 27:
        hook = bank[0].format(name=name)
        if max(len(x) for x in hook.split("|")) > 27:
            hook = "NOBODY SAW|THIS COMING" if mood == "shock" else "HERE IS WHAT|HAPPENED ON STREAM"
    return hook


def is_vetted(hook, clip=None):
    h = (hook or "").strip()
    names = {display_name(clip).upper()} if clip else set()
    for bank in TEMPLATES.values():
        for t in bank:
            if "{name}" not in t and h == t:
                return True
            for n in names:
                if h == t.format(name=n):
                    return True
    return h in {"HERE IS WHAT|HAPPENED ON STREAM"}


def fallback_title(clip, segments, template="streamer_prefix"):
    mood = mood_of(clip, segments)
    idx = {"streamer_prefix": 0, "streamer_suffix": 1, "streamer_question": 2, "streamer_reaction": 3}.get(template, 0)
    return TITLES[mood][idx].format(name=display_name(clip))


NAME_BASE_VERBS = set("want go do say have get try need make take think know see come play lose win like love hate start stop keep give tell find feel".split())


def name_agreement_problem(text, display):
    if not display:
        return None
    ts = tokens(text)
    ns = tokens(display)
    if len(ns) != 1:
        return None
    for i in range(len(ts)-1):
        if ts[i] == ns[0]:
            before = ts[i-1] if i > 0 else ""
            if before in {"did", "didn't", "does", "doesn't", "can", "could", "will", "would", "should",
                          "to", "let", "lets", "make", "makes", "made", "watch", "help", "helps", "and",
                          "must", "may", "might", "why", "what", "how", "when", "if", "before", "until"}:
                continue
            if ts[i+1] in NAME_BASE_VERBS or ts[i+1] in {"are", "am", "don't", "were", "be"}:
                return "subject and verb do not agree"
    return None


def title_problem(title, display=""):
    t = clean_text(title or "")
    if display:
        t2 = re.sub(r"^" + re.escape(display) + r"\s*[:,|—-]\s*", "", t, flags=re.I).strip()
        if t2:
            t = t2
    if title_is_weak(t):
        return "weak title"
    return name_agreement_problem(t, display) or grammar_problem(t)


def hook_problem(hook, segments, clip):
    if is_vetted(hook, clip):
        return None
    if not enough_transcript(segments):
        return "too little reliable transcript"
    core = (hook or "").replace('"', "")
    parts = [p.strip() for p in core.split("|") if p.strip()]
    display = display_name(clip).upper()
    additions = {"HERE'S WHAT HAPPENED", "WHAT HAPPENS NEXT?", f"{display}'S MOMENT", f"{display} CONTINUES", f"{display} SAID"}
    rest = []
    for p in parts:
        if p in additions or p == "WAIT FOR IT...":
            continue
        rest.append(p)
    core = " ".join(rest).strip(" .")
    return name_agreement_problem(core, display_name(clip)) or grammar_problem(core)
