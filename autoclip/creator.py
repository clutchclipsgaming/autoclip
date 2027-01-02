"""Creator-level extras: channel comments, playlists, trend scout, posting-time learning, quota budget.

All YouTube calls here are best-effort: a failure is logged and never fails the upload run.
Only our own channel's videos get comments, and the bot never replies to other people's comments.
"""
import datetime, json, os, random, time
from .common import ROOT, log, utcnow

def state_dir():
    # Follow the upload log location so tests that redirect state/ stay isolated.
    from . import uploadlog
    return os.path.dirname(uploadlog.UPLOADS_JSONL)


def state_file(name):
    return os.path.join(state_dir(), name)

COST = {"upload": 1600, "comment": 50, "playlist_add": 50, "playlist_create": 50, "list": 1}
DAILY_QUOTA = 10000
BUDGET = 9000            # keep a margin under the 10,000 unit daily quota
COMPILATION_RESERVE = 1750

COMMENT_CTAS = [
    "Which moment was the best? Tell us below and subscribe for daily clips!",
    "Subscribe for a new clip every day. What should we clip next?",
    "Did you see that coming? Comment your reaction and subscribe for more!",
    "Rate this moment 1-10 in the comments. Subscribe so you don't miss the next one!",
    "Who should we clip next? Drop a name below and subscribe for daily highlights!",
    "Follow for daily streamer moments. What was your favourite part?",
    "Subscribe for more clips like this. Would you have made that play?",
    "Comment W or L and subscribe for daily gaming clips!",
]
LONG_CTAS = [
    "Which moment deserved #1? Tell us in the comments and subscribe for the next weekly countdown!",
    "Subscribe for weekly countdowns and daily clips. Which clip was your favourite?",
    "Did we rank them right? Share your own top 3 below and subscribe for more!",
]

PLAYLIST_TITLES = {"lacy": "Lacy Best Moments", "yourragegaming": "YourRAGE Best Moments"}
WEEKLY_PLAYLIST = "Weekly Top Moments"


# ---------------------------------------------------------------- quota ledger

def quota_day(now=None):
    """YouTube quota resets at midnight Pacific time."""
    now = now or utcnow()
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo("America/Los_Angeles"))
    except Exception:
        return now - datetime.timedelta(hours=8)


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


class Quota:
    def __init__(self, persist=True, now=None):
        self.persist = persist
        self.day = quota_day(now).date().isoformat()
        self.weekday = quota_day(now).weekday()   # 5 = Saturday Pacific = Sunday UTC before 08:00
        data = _load(state_file("quota.json"), {})
        self.used = int(data.get("used", 0)) if data.get("day") == self.day else 0
        self.log = list(data.get("log", [])) if data.get("day") == self.day else []

    def charge(self, kind, n=1, note=""):
        units = COST.get(kind, 0) * n
        self.used += units
        self.log.append(f"{kind}{' ' + note if note else ''}: {units}")
        self.log = self.log[-60:]
        if self.persist:
            _save(state_file("quota.json"), {"day": self.day, "used": self.used, "log": self.log})
        return units

    def compilation_pending(self, now=None):
        """Reserve quota for the weekly compilation on the quota day that contains Sunday 03:00 UTC."""
        now = now or utcnow()
        p = quota_day(now)
        # quota day Saturday Pacific covers Sat 08:00 UTC .. Sun 08:00 UTC, which includes Sunday 03:00 UTC
        if p.weekday() != 5:
            return False
        from .uploadlog import UPLOADS_JSONL
        if os.path.exists(UPLOADS_JSONL):
            for line in open(UPLOADS_JSONL, encoding="utf-8"):
                try:
                    r = json.loads(line)
                    t = datetime.datetime.fromisoformat(r.get("uploaded_at"))
                except Exception:
                    continue
                if r.get("type") == "long" and quota_day(t).date().isoformat() == self.day:
                    return False
        return True

    def extras_allowed(self, units, uploads_still_planned=0, now=None):
        reserve = COST["upload"] * uploads_still_planned
        if self.compilation_pending(now):
            reserve += COMPILATION_RESERVE
        return self.used + units + reserve <= BUDGET

    def upload_allowed(self, now=None):
        reserve = COMPILATION_RESERVE if self.compilation_pending(now) else 0
        return self.used + COST["upload"] + reserve <= BUDGET


# ---------------------------------------------------------------- comments

def pick_cta(rng=None, long=False, previous=None, segments=None, display=None):
    from .metadata import is_generic, specific_quote
    rng = rng or random.Random()
    bank = LONG_CTAS if long else COMMENT_CTAS
    pool = [c for c in bank if c != previous] or bank
    text = rng.choice(pool)
    if not is_generic(text):
        return text
    quote = specific_quote(segments)
    if quote:
        name = display or "The streamer"
        specific = f'{name} said "{quote}". Do you agree?'
        if not is_generic(specific):
            return specific
    start = bank.index(text) + 1
    for c in list(bank[start:]) + list(bank[:start]):
        if not is_generic(c) and c != previous:
            return c
    return next((c for c in bank if not is_generic(c)), "Would you have played this the same way?")


def post_channel_comment(yt, video_id, channel_id, text):
    """Post one top-level comment by the channel on its own video. Returns the comment thread id."""
    body = {"snippet": {"channelId": channel_id, "videoId": video_id,
                        "topLevelComment": {"snippet": {"textOriginal": text}}}}
    r = yt.commentThreads().insert(part="snippet", body=body).execute()
    return r.get("id")


# ---------------------------------------------------------------- playlists

def playlist_title_for(login, display=None):
    if login in PLAYLIST_TITLES:
        return PLAYLIST_TITLES[login]
    return f"{display or login} Best Moments"


def ensure_playlists(yt, wanted, quota=None):
    """Return {title: playlist_id}; create missing playlists once. wanted: list of titles."""
    saved = _load(state_file("playlists.json"), {})
    existing = {}
    token = None
    for _ in range(5):
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=token).execute()
        if quota:
            quota.charge("list")
        for it in r.get("items", []):
            existing[it["snippet"]["title"].strip().lower()] = it["id"]
        token = r.get("nextPageToken")
        if not token:
            break
    out = {}
    for title in wanted:
        pid = existing.get(title.lower()) or saved.get(title)
        if not pid:
            r = yt.playlists().insert(part="snippet,status", body={
                "snippet": {"title": title, "description": f"{title} - Clutch Clips Gaming"},
                "status": {"privacyStatus": "public"}}).execute()
            pid = r["id"]
            if quota:
                quota.charge("playlist_create", note=title)
            log(f"playlists: created '{title}'")
        out[title] = pid
    saved.update(out)
    _save(state_file("playlists.json"), saved)
    return out


def in_playlist(yt, playlist_id, video_id, quota=None):
    r = yt.playlistItems().list(part="contentDetails", playlistId=playlist_id,
                                videoId=video_id, maxResults=50).execute()
    if quota:
        quota.charge("list")
    for it in r.get("items", []):
        cd = it.get("contentDetails") or {}
        sn = it.get("snippet") or {}
        if video_id in (cd.get("videoId"), (sn.get("resourceId") or {}).get("videoId")):
            return True
    return False


def add_to_playlist(yt, playlist_id, video_id, quota=None):
    """Add once. A 409 right after playlist creation can be transient, so verify membership."""
    for attempt in range(3):
        try:
            yt.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}).execute()
            if quota:
                quota.charge("playlist_add")
            return
        except Exception as e:
            status = getattr(getattr(e, "resp", None), "status", None)
            msg = str(e).lower()
            retryable = status in (409, 500, 502, 503, 504) or "already exists" in msg or \
                any(x in msg for x in ("timed out", "timeout", "connection reset"))
            if not retryable:
                raise
            # The write may actually have succeeded. Never insert again without checking.
            if in_playlist(yt, playlist_id, video_id, quota):
                return
            if attempt == 2:
                raise
            time.sleep((2, 5)[attempt])
            if in_playlist(yt, playlist_id, video_id, quota):
                return
            if quota and not quota.extras_allowed(COST["playlist_add"], 0):
                raise


def after_upload(yt, video_id, channel_id, login, display, quota, uploads_still_planned=0, long=False,
                 previous_cta=None, rng=None, segments=None):
    """Comment + playlist for one of our uploads, skipped if the quota budget is tight. Never raises."""
    result = {}
    if yt is None:
        return result
    if quota.extras_allowed(COST["comment"], uploads_still_planned):
        text = pick_cta(rng, long=long, previous=previous_cta, segments=segments, display=display)
        try:
            post_channel_comment(yt, video_id, channel_id, text)
            quota.charge("comment")
            result["comment"] = text
            log(f"comment posted on {video_id}: {text}")
        except Exception as e:
            log(f"comment skipped for {video_id}: {str(e)[:160]}")
    else:
        log(f"comment skipped for {video_id}: quota budget")
    title = WEEKLY_PLAYLIST if long else playlist_title_for(login, display)
    result["playlist_target"] = title
    if quota.extras_allowed(COST["playlist_add"] + COST["playlist_create"], uploads_still_planned):
        try:
            pid = ensure_playlists(yt, [title], quota)[title]
            add_to_playlist(yt, pid, video_id, quota)
            result["playlist"] = title
            log(f"added {video_id} to playlist '{title}'")
        except Exception as e:
            log(f"playlist add skipped for {video_id}: {str(e)[:160]}")
    else:
        log(f"playlist add skipped for {video_id}: quota budget")
    return result


# ---------------------------------------------------------------- trend scout

DEFAULT_SCOUT = [
    {"login": "jynxzi", "display": "Jynxzi"},
    {"login": "kaicenat", "display": "Kai Cenat"},
    {"login": "caseoh_", "display": "CaseOh"},
    {"login": "stableronaldo", "display": "Stable Ronaldo"},
    {"login": "adapt", "display": "Adapt"},
    {"login": "fanum", "display": "Fanum"},
]


def clip_velocity(clips, now=None):
    """Views per hour for clips created in the last 48 h (age floored at 1 h)."""
    now = now or utcnow()
    vals = []
    for c in clips:
        ts = c.get("timestamp")
        if not ts:
            continue
        age_h = (now.timestamp() - float(ts)) / 3600.0
        if 0 <= age_h <= 48:
            vals.append(c["views"] / max(age_h, 1.0))
    vals.sort(reverse=True)
    top = vals[:5]
    return round(sum(top) / len(top), 1) if top else 0.0


def scout(cfg, now=None):
    """Rank scout streamers by Twitch clip velocity. Returns list of dicts, best first."""
    from .source import list_clips
    scfg = cfg.get("scout") or {}
    pool = scfg.get("streamers") or DEFAULT_SCOUT
    campaign = {s["login"] for s in cfg.get("streamers", [])}
    rows = []
    for s in pool:
        if s["login"] in campaign or not s.get("enabled", True):
            continue
        clips = list_clips(s["login"], "24hr", 30) or list_clips(s["login"], "7d", 30)
        rows.append({"login": s["login"], "display": s.get("display") or s["login"],
                     "velocity": clip_velocity(clips, now), "clips_24h": len(clips)})
    rows.sort(key=lambda r: -r["velocity"])
    return rows


def add_velocity(candidates, now=None):
    """Prefer rising clips: within each streamer, sort by views per hour (keeps the existing priority tiers)."""
    now = now or utcnow()
    for c in candidates:
        ts = c.get("timestamp")
        age_h = (now.timestamp() - float(ts)) / 3600.0 if ts else None
        c["velocity"] = round(c["views"] / max(age_h, 1.0), 1) if age_h is not None and age_h >= 0 else float(c["views"])
    order = {id(c): i for i, c in enumerate(candidates)}
    by_login = {}
    for c in candidates:
        by_login.setdefault(c["login"], []).append(c)
    for group in by_login.values():
        positions = sorted(order[id(c)] for c in group)
        group.sort(key=lambda c: (c.get("weak_title", False), not c.get("preferred", True), -c["velocity"]))
        for pos, c in zip(positions, group):
            candidates[pos] = c
    return candidates


# ---------------------------------------------------------------- posting-time learning

SLOTS = [0, 2, 6, 10]          # UTC hours of the scheduled Shorts runs
DEFAULT_SLOTS = [0, 2]
MAX_SHORTS_PER_DAY = 4
PER_SLOT = 2


def slot_of(now=None, schedule=None):
    """Scheduled slot hour for this run, from the cron string GitHub passes, else from the clock."""
    if schedule:
        try:
            return int(schedule.split()[1])
        except (IndexError, ValueError):
            pass
    h = (now or utcnow()).hour
    return min(SLOTS, key=lambda s: min(abs(h - s), 24 - abs(h - s)))


def slot_scores(stats, uploads):
    """slot -> average views/day of Shorts posted in that slot (videos with stats only)."""
    vids = (stats or {}).get("videos", {}) or {}
    groups = {}
    for r in uploads:
        if r.get("type") == "long" or r.get("slot") is None:
            continue
        v = vids.get(r.get("video_id"))
        if not v or not v.get("eligible"):
            continue
        groups.setdefault(int(r["slot"]), []).append(float(v.get("score", 0)))
    return {s: {"count": len(xs), "avg_views_per_day": round(sum(xs) / len(xs), 2)} for s, xs in groups.items()}


def best_slots(scores, min_samples=3):
    ready = [s for s in SLOTS if scores.get(s, {}).get("count", 0) >= min_samples]
    if len(ready) < 3:
        return list(DEFAULT_SLOTS)
    down = set()
    try:
        import os as _os
        from .uploadlog import UPLOADS_JSONL
        p_ = _os.path.join(_os.path.dirname(UPLOADS_JSONL), "supervisor.json")
        if _os.path.exists(p_):
            down = set(json.load(open(p_, encoding="utf-8")).get("downweight", {}).get("slots", []))
    except Exception:
        down = set()
    # Slots the supervisor found to get ~0 views after 72 h go last.
    ranked = sorted(SLOTS, key=lambda s: (s in down, -scores.get(s, {}).get("avg_views_per_day", 0), SLOTS.index(s)))
    return sorted(ranked[:2])


def slot_decision(slot, scores, posted_today, manual=False):
    """How many Shorts this run may upload (0 = skip)."""
    remaining = max(0, MAX_SHORTS_PER_DAY - posted_today)
    if remaining == 0:
        return 0, "daily limit of 4 Shorts reached"
    if manual:
        return remaining, "manual run"
    try:
        import os as _os
        from .uploadlog import UPLOADS_JSONL
        p_ = _os.path.join(_os.path.dirname(UPLOADS_JSONL), "supervisor.json")
        if _os.path.exists(p_) and json.load(open(p_, encoding="utf-8")).get("feedback_strategy") == "all_slots":
            # Feedback asked for more effort: post 1 Short in each of the 4 slots, still max 4/day.
            return min(1, remaining), f"feedback strategy all_slots: 1 Short in slot {slot:02d}:00 UTC"
    except Exception:
        pass
    best = best_slots(scores)
    if slot in best:
        return min(PER_SLOT, remaining), f"slot {slot:02d}:00 UTC is a chosen slot {best}"
    later_best = [s for s in best if s > slot]
    if slot == SLOTS[-1] or not later_best:
        return min(PER_SLOT, remaining), f"catch-up: {remaining} Shorts still due today"
    return 0, f"slot {slot:02d}:00 UTC is not a chosen slot {best}; waiting for a better slot"


# ---------------------------------------------------------------- weekly insights

def write_insights(stats, scores, trends, now=None, persist=True):
    now = now or utcnow()
    feats = (stats or {}).get("features", {}) or {}
    bits = []
    for f, label in (("title_template", "title style"), ("hook_style", "hook design"), ("hook_type", "hook type"),
                     ("caption_style", "captions"), ("length", "length")):
        vals = feats.get(f) or {}
        if len(vals) >= 2:
            best = max(vals, key=lambda k: vals[k].get("score", 0))
            bits.append(f"best {label}: {best.replace('_', ' ')}")
    best = best_slots(scores)
    bits.append("posting slots: " + " and ".join(f"{s:02d}:00 UTC" for s in best))
    promising = [t for t in (trends or []) if t.get("velocity", 0) > 0][:2]
    if promising:
        bits.append("future campaign ideas: " + ", ".join(f"{t['display']} ({t['velocity']:.0f} clip views/hour)"
                                                         for t in promising))
    line = "What the bot learned this week: " + "; ".join(bits) + "."
    if persist:
        _save(state_file("insights.json"), {"updated_at": now.isoformat(timespec="seconds"), "learned_this_week": line,
                          "slot_scores": {str(k): v for k, v in scores.items()},
                          "chosen_slots_utc": best,
                          "promising_streamers": promising})
    return line
