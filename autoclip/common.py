"""Shared helpers for the Clutch Clips Gaming autopilot."""
import json, os, re, sys, time, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.path.join(ROOT, "state", "posted.json")
LOG_PATH = os.path.join(ROOT, "state", "log.md")
FONT_DIR = os.path.join(ROOT, "fonts")
BLOCKLIST_PATH = os.path.join(ROOT, "assets", "blocklist.txt")


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def load_config(path=None):
    import yaml
    with open(path or os.path.join(ROOT, "config.yaml")) as f:
        return yaml.safe_load(f)


def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            st = json.load(f)
    else:
        st = {}
    st.setdefault("used", {})
    st.setdefault("runs", [])
    return st


def save_state(st):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    # keep the run history bounded so the file stays small
    st["runs"] = st.get("runs", [])[-200:]
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, STATE_PATH)


def append_log(lines):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    new = not os.path.exists(LOG_PATH)
    with open(LOG_PATH, "a") as f:
        if new:
            f.write("# Posted clips log\n\n| Time (UTC) | Streamer | Title | YouTube | Instagram | Source clip | Campaign | Privacy |\n|---|---|---|---|---|---|---|---|\n")
        for ln in lines:
            f.write(ln + "\n")


class Blocklist:
    def __init__(self, path=BLOCKLIST_PATH):
        self.patterns = []
        if not os.path.exists(path):
            return
        for raw in open(path, encoding="utf-8"):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("re:"):
                self.patterns.append((line, re.compile(line[3:], re.I)))
            else:
                self.patterns.append((line, re.compile(r"(?<![\w])" + re.escape(line) + r"(?![\w])", re.I)))

    def hits(self, text):
        if not text:
            return []
        return [name for name, p in self.patterns if p.search(text)]


EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200d\u2190-\u21FF\u2300-\u23FF]+")


def clean_text(s):
    s = EMOJI_RE.sub(" ", s or "")
    s = s.replace("<", "").replace(">", "")
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -|:_.,")
    return s


GENERIC_TITLES = {"w", "ww", "lmao", "lmfao", "lolol", "lmaooo", "lmaoooo", "?", "??", "???", ".", "clip", "a", "clip", "lol", "lmao", "omg", "w", "l", "gg", "wtf", "bruh", "yo", "huh", "what", "xd",
                  "haha", "lmfao", "moment", "funny", "untitled", "test", "idk", "bro", "nah", "yes", "no"}


def title_is_weak(title):
    t = clean_text(title).lower()
    words = re.findall(r"[a-z0-9']+", t)
    if len(t) < 8 or len(words) < 3:
        return True
    if all(w in GENERIC_TITLES for w in words):
        return True
    letters = re.sub(r"[^a-z]", "", t)
    if letters and len(set(letters)) <= 2:          # "wwwwwww", "aaa", "iii"
        return True
    if re.fullmatch(r"[\d\W]+", t):
        return True
    return False
