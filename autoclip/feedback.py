"""Owner feedback (Doing good / Not good / Stuck) steering for the supervisor.

Feedback can never loosen safety: volume caps, quota budget, blocklists, claim rules and the low-view
throttle are never changed here. At most one strategy change per 72 h; repeated "bad" taps rotate
through strategies one at a time and keep what already worked.
"""
import datetime, json, os
import requests

from .common import log, utcnow
from .uploadlog import UPLOADS_JSONL

CHANGE_GAP_H = 72
TRIAL_H = 72
STRATEGIES = ["top_velocity", "stronger_hooks", "scout_share", "all_slots"]
STRATEGY_TEXT = {
    "top_velocity": "being pickier: only the fastest-rising top clips, to raise views per video",
    "stronger_hooks": "testing new packaging with a stronger hook in the first second",
    "scout_share": "giving more room to streamers whose clips are blowing up (Lacy stays the majority)",
    "all_slots": "posting across all 4 daily time slots (still at most 4 Shorts a day)",
    "exploit_good": "doing more of the styles that already work",
}
ICON = {"good": "\U0001F44D", "bad": "\U0001F44E", "stuck": "\U0001F198"}


def state_dir():
    return os.path.dirname(UPLOADS_JSONL)


def path(name):
    return os.path.join(state_dir(), name)


def load(name, default):
    try:
        with open(path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(name, data):
    tmp = path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path(name))


def append_log(rec):
    with open(path("feedback_log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def parse_time(v):
    try:
        t = datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def fetch_feedback():
    """Return list of {fb, ts} from the Apps Script web app, or [] if not configured/unavailable."""
    url = os.environ.get("FEEDBACK_URL", "").strip()
    token = os.environ.get("FEEDBACK_TOKEN", "").strip()
    if not url or not token:
        log("feedback: FEEDBACK_URL/FEEDBACK_TOKEN not set; skipping feedback")
        return []
    try:
        r = requests.get(url, params={"action": "feedback", "t": token}, timeout=30, allow_redirects=True)
        if r.status_code != 200:
            log(f"feedback: web app returned HTTP {r.status_code}")
            return []
        data = r.json()
        items = data.get("items", []) if isinstance(data, dict) else []
        return [i for i in items if isinstance(i, dict) and i.get("fb") in ICON and i.get("ts")]
    except Exception as e:
        log(f"feedback: could not read feedback ({str(e)[:120]})")
        return []


def jst_day(t):
    return (t + datetime.timedelta(hours=9)).strftime("%b %-d")


def active_strategy(fbstate, now):
    a = fbstate.get("active")
    if a and (parse_time(a.get("until")) or now) > now:
        return a
    return None


def apply_feedback(items, fbstate, now=None, stuck_handler=None, dry=False):
    """Apply new feedback items in time order. Returns list of log records."""
    now = now or utcnow()
    seen = set(fbstate.get("seen", []))
    records = []
    for it in sorted(items, key=lambda i: str(i.get("ts"))):
        key = f"{it['fb']}|{it['ts']}"
        if key in seen:
            continue
        seen.add(key)
        fb = it["fb"]
        tapped = parse_time(it["ts"]) or now
        rec = {"fb": fb, "ts": it["ts"], "applied_at": now.isoformat(timespec="seconds")}
        last_change = parse_time(fbstate.get("last_change_at"))
        in_window = last_change is not None and (now - last_change).total_seconds() < CHANGE_GAP_H * 3600
        if fb == "stuck":
            rec["result"] = "diagnosis"
            rec["diagnosis"] = stuck_handler() if stuck_handler else {}
        elif in_window:
            left = CHANGE_GAP_H - (now - last_change).total_seconds() / 3600
            rec["result"] = "logged_only"
            rec["note"] = f"already adjusting, results in about {max(1, round(left / 24))} day(s)"
        elif fb == "good":
            fbstate["active"] = {"strategy": "exploit_good", "since": now.isoformat(timespec="seconds"),
                                 "until": (now + datetime.timedelta(hours=TRIAL_H)).isoformat(timespec="seconds")}
            fbstate["last_change_at"] = now.isoformat(timespec="seconds")
            rec["result"] = "exploit_good"
        else:  # bad: rotate to the next strategy
            idx = int(fbstate.get("rotation_index", 0)) % len(STRATEGIES)
            strat = STRATEGIES[idx]
            fbstate["rotation_index"] = (idx + 1) % len(STRATEGIES)
            fbstate["active"] = {"strategy": strat, "since": now.isoformat(timespec="seconds"),
                                 "until": (now + datetime.timedelta(hours=TRIAL_H)).isoformat(timespec="seconds")}
            fbstate["last_change_at"] = now.isoformat(timespec="seconds")
            fbstate.setdefault("tried", []).append(strat)
            rec["result"] = strat
        fbstate["last_feedback"] = {"fb": fb, "ts": tapped.isoformat(timespec="seconds"), "result": rec["result"],
                                    "note": rec.get("note")}
        records.append(rec)
    fbstate["seen"] = sorted(seen)[-200:]
    return records


def summary_lines(fbstate, now=None):
    """Lines for health.json / the daily email."""
    now = now or utcnow()
    out = {}
    lf = fbstate.get("last_feedback")
    if lf:
        t = parse_time(lf.get("ts")) or now
        what = {
            "exploit_good": "bot is doing more of what works",
            "logged_only": lf.get("note") or "already adjusting",
            "diagnosis": "bot ran a full self-check",
        }.get(lf.get("result"), "bot is now " + STRATEGY_TEXT.get(lf.get("result"), "adjusting"))
        out["last_feedback"] = f"Your last feedback: {ICON.get(lf['fb'], '')} on {jst_day(t)} - {what}"
    a = active_strategy(fbstate, now)
    if a:
        until = parse_time(a.get("until"))
        out["trying_now"] = (f"Trying now: {STRATEGY_TEXT.get(a['strategy'], a['strategy'])}. "
                             f"Results checked around {jst_day(until)} {(until + datetime.timedelta(hours=9)).strftime('%H:%M')} JST.")
    elif lf:
        out["trying_now"] = "Trying now: the normal mix; no trial running."
    return out
