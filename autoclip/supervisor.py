"""Self-supervisor: checks run health, uploads, quota, auth, performance and quality, and self-corrects.

Usage:
  python -m autoclip.supervisor              # check, self-correct, write state/health.json
  python -m autoclip.supervisor --dry-run    # check and report only; no retries, no privacy changes, no state writes
  python -m autoclip.supervisor --after-run  # final step of an upload run (same as default)

Free: GitHub API (GITHUB_TOKEN) and YouTube Data API only. Never buys views, never comments on other channels.
"""
import argparse, datetime, io, json, os, re, sys, zipfile
import requests

from .common import ROOT, load_config, load_state, log, utcnow
from .uploadlog import UPLOADS_JSONL

STATE = os.path.join(ROOT, "state")
HEALTH = os.path.join(STATE, "health.json")
SUP = os.path.join(STATE, "supervisor.json")
BLOCKED = os.path.join(STATE, "blocked.json")
def qa_log_path():
    from .uploadlog import UPLOADS_JSONL
    return os.path.join(os.path.dirname(UPLOADS_JSONL), "qa_log.jsonl")
INSIGHTS = os.path.join(STATE, "insights.json")
ACTIONS_URL = "https://github.com/clutchclipsgaming/autoclip/actions"
STUDIO_URL = "https://studio.youtube.com"
CLOUD_URL = "https://console.cloud.google.com/apis/credentials"

TRANSIENT = re.compile(r"(timed? ?out|timeout|connection (reset|aborted|refused)|temporary failure|network is unreachable|"
                       r"502 bad gateway|503 service|max retries exceeded|remote end closed|yt[-_ ]?dlp.*(error|failed)|"
                       r"download failed|unable to download|twitch.*(error|failed|unavailable)|HTTP Error 5\d\d)", re.I)
AUTH_FAIL = re.compile(r"(invalid_grant|token has been expired or revoked|unauthorized_client|invalid_client)", re.I)
QUOTA_FAIL = re.compile(r"(quotaExceeded|dailyLimitExceeded|quota exceeded)", re.I)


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
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _iso(t):
    return t.isoformat(timespec="seconds")


def parse_time(v):
    try:
        t = datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def read_jsonl(path):
    out = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                r = json.loads(line)
                if isinstance(r, dict):
                    out.append(r)
            except ValueError:
                pass
    return out


class Report:
    def __init__(self):
        self.lines, self.actions, self.fixes, self.level = [], [], [], "ok"

    def warn(self, line):
        self.lines.append(line)
        if self.level == "ok":
            self.level = "warning"

    def action(self, title, link, steps, line=None):
        self.actions.append({"title": title, "link": link, "steps": steps})
        self.lines.append(line or title)
        self.level = "action"

    def fixed(self, line):
        self.fixes.append(line)
        self.lines.append("Auto-fixed: " + line)


# ---------------------------------------------------------------- GitHub runs

def gh_headers():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    h = {"Accept": "application/vnd.github+json"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def recent_runs(repo, hours=24, now=None):
    now = now or utcnow()
    since = (now - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = requests.get(f"https://api.github.com/repos/{repo}/actions/workflows/autoclip.yml/runs",
                     headers=gh_headers(), params={"created": f">={since}", "per_page": 50}, timeout=30)
    r.raise_for_status()
    return r.json().get("workflow_runs", [])


def run_log_text(repo, run_id):
    r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/logs",
                     headers=gh_headers(), timeout=60)
    if r.status_code != 200:
        return ""
    try:
        z = zipfile.ZipFile(io.BytesIO(r.content))
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".txt"))
    except zipfile.BadZipFile:
        return ""


def classify(text, conclusion):
    if AUTH_FAIL.search(text):
        return "auth"
    if QUOTA_FAIL.search(text):
        return "quota"
    if conclusion == "timed_out" or TRANSIENT.search(text):
        return "transient"
    if conclusion == "cancelled":
        return "cancelled"
    return "other"


def dispatch(repo, task="clips"):
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/autoclip.yml/dispatches",
                      headers=gh_headers(), json={"ref": "main", "inputs": {"task": task}}, timeout=30)
    return r.status_code in (200, 204)


def check_runs(rep, sup, repo, dry, now):
    if not repo:
        rep.lines.append("Run health: GitHub repository unknown (not running in GitHub Actions); skipped.")
        return None
    try:
        runs = recent_runs(repo, 24, now)
    except Exception as e:
        rep.warn(f"Run health: could not read GitHub runs ({str(e)[:120]}).")
        return None
    failed = [r for r in runs if r.get("conclusion") in ("failure", "timed_out")]
    ok = [r for r in runs if r.get("conclusion") == "success"]
    causes = {}
    auth = quota = False
    retried = sup.setdefault("retried", {})
    for r in failed:
        text = run_log_text(repo, r["id"])
        cause = classify(text, r.get("conclusion"))
        causes[cause] = causes.get(cause, 0) + 1
        auth |= cause == "auth"
        quota |= cause == "quota"
        if cause == "transient":
            created = parse_time(r.get("created_at")) or now
            slot_key = created.strftime("%Y-%m-%dT%H")
            later_success = any((parse_time(s.get("created_at")) or now) > created for s in ok)
            if slot_key not in retried and not later_success:
                if dry:
                    rep.lines.append(f"Run health: would retry transient failure {r.get('html_url')}")
                elif dispatch(repo, "compilation" if created.weekday() == 6 and created.hour == 3 else "clips"):
                    retried[slot_key] = _iso(now)
                    rep.fixed(f"retried a transient failure ({r.get('html_url')}).")
                else:
                    rep.warn(f"Run health: retry could not be started for {r.get('html_url')}.")
    # forget retry marks older than 3 days
    for k in list(retried):
        t = parse_time(retried[k])
        if t and (now - t).days >= 3:
            del retried[k]
    summary = ", ".join(f"{v} {k}" for k, v in sorted(causes.items())) or "none"
    line = f"Run health: {len(runs)} runs in 24 h, {len(failed)} failed ({summary})."
    if failed and not causes.get("transient"):
        rep.warn(line)
    else:
        rep.lines.append(line)
    return {"auth": auth, "quota": quota, "failed": len(failed)}


# ---------------------------------------------------------------- uploads

def check_uploads(yt, rep, sup, dry, now):
    uploads = [r for r in read_jsonl(UPLOADS_JSONL) if r.get("video_id")]
    recent = [r for r in uploads if (parse_time(r.get("uploaded_at") or r.get("posted_at")) or now) > now - datetime.timedelta(hours=72)]
    if yt is None or not recent:
        rep.lines.append(f"Upload health: {len(recent)} uploads in the last 72 h" + ("" if yt else "; YouTube API unavailable") + ".")
        return
    ids = [r["video_id"] for r in recent]
    items = {}
    try:
        for i in range(0, len(ids), 50):
            res = yt.videos().list(part="status,processingDetails,contentDetails", id=",".join(ids[i:i+50])).execute()
            for it in res.get("items", []):
                items[it["id"]] = it
    except Exception as e:
        msg = str(e)
        if AUTH_FAIL.search(msg):
            auth_action(rep)
        else:
            rep.warn(f"Upload health: could not read video status ({msg[:120]}).")
        return
    blocked = _load(BLOCKED, {"slugs": [], "streamers": []})
    problems, claims = [], []
    for r in recent:
        vid = r["video_id"]
        it = items.get(vid)
        if it is None:
            problems.append((r, "missing on YouTube (deleted or removed)"))
            continue
        st = it.get("status", {})
        proc = it.get("processingDetails", {})
        cd = it.get("contentDetails", {})
        if st.get("uploadStatus") in ("rejected", "failed") or proc.get("processingStatus") in ("failed", "terminated"):
            problems.append((r, st.get("rejectionReason") or st.get("failureReason") or proc.get("processingFailureReason") or "failed"))
            continue
        if st.get("privacyStatus") not in ("public", None) and r.get("privacy") == "public":
            rep.warn(f"Upload health: {vid} is {st.get('privacyStatus')}, not public.")
        rr = cd.get("regionRestriction") or {}
        if rr.get("blocked") or cd.get("contentRating"):
            claims.append(r)
    for r, why in problems:
        vid = r["video_id"]
        if vid in sup.setdefault("privatized", []):
            continue
        if dry:
            rep.lines.append(f"Upload health: would set broken video {vid} private ({why}) and queue a replacement.")
            continue
        try:
            yt.videos().update(part="status", body={"id": vid, "status": {"privacyStatus": "private",
                                                                        "selfDeclaredMadeForKids": False}}).execute()
            sup["privatized"].append(vid)
            sup["replacements_due"] = int(sup.get("replacements_due", 0)) + 1
            rep.fixed(f"set broken video {vid} private ({why}) and queued a replacement.")
        except Exception as e:
            rep.warn(f"Upload health: could not set {vid} private ({str(e)[:100]}).")
    for r in claims:
        slug = (re.search(r"/clip/([^/?#]+)", str(r.get("source") or "")) or [None, None])[1]
        if slug and slug not in blocked["slugs"]:
            blocked["slugs"].append(slug)
        streamer = r.get("streamer")
        same = [c for c in claims if c.get("streamer") == streamer]
        if streamer and len(same) >= 2 and streamer not in blocked["streamers"] and streamer not in ("lacy",):
            blocked["streamers"].append(streamer)
        rep.warn(f"Upload health: {r['video_id']} shows a restriction or claim; source blocked for future clips.")
    if not dry:
        _save(BLOCKED, blocked)
    if not problems and not claims:
        rep.lines.append(f"Upload health: {len(recent)} uploads in the last 72 h are public and processed, no claims seen.")


def auth_action(rep):
    rep.action("Reconnect the YouTube upload permission", ACTIONS_URL, [
        "The YouTube login used by the autopilot has expired or was revoked, so uploads are paused.",
        "Ask the assistant (or follow RUNBOOK.md section 9.2) to mint a new refresh token with get_refresh_token.py while signed in as the channel account.",
        "In the GitHub repo open Settings > Secrets and variables > Actions and update YT_REFRESH_TOKEN.",
        "Open the Actions tab, choose autoclip, and run the workflow once with dry_run ticked to confirm it works.",
    ], "Auth: YouTube token invalid or revoked; uploads paused.")


# ---------------------------------------------------------------- quota, performance, quality

def check_quota(rep, sup, run_info, now):
    until = parse_time(sup.get("quota_reduced_until"))
    if run_info and run_info.get("quota"):
        sup["quota_reduced_until"] = _iso(now + datetime.timedelta(days=3))
        until = parse_time(sup["quota_reduced_until"])
        rep.fixed("YouTube quota was exceeded; uploads limited to 2 Shorts/day for 3 days.")
    if until and until > now:
        sup["max_shorts_per_day"] = 2
        rep.warn(f"Quota: reduced to 2 Shorts/day until {until.strftime('%b %d %H:%M')} UTC.")
    else:
        sup.pop("quota_reduced_until", None)
        sup["max_shorts_per_day"] = None


def check_performance(rep, sup, now):
    stats = _load(os.path.join(STATE, "style_stats.json"), {})
    vids = stats.get("videos", {}) or {}
    uploads = {r.get("video_id"): r for r in read_jsonl(UPLOADS_JSONL) if r.get("video_id")}
    mature = [v for v in vids.values() if v.get("eligible") and float(v.get("age_hours") or 0) >= 72]
    down = {"styles": {}, "slots": []}
    for feature in ("title_template", "hook_style", "hook_type", "caption_style", "length"):
        groups = {}
        for v in mature:
            val = (v.get("style") or {}).get(feature)
            if val:
                groups.setdefault(val, []).append(int(v.get("views", 0)))
        bad = [val for val, xs in groups.items() if len(xs) >= 3 and sum(xs) / len(xs) <= 1]
        if bad:
            down["styles"][feature] = sorted(bad)
    slots = {}
    for vid, v in vids.items():
        u = uploads.get(vid)
        if u and u.get("slot") is not None and v in mature:
            slots.setdefault(int(u["slot"]), []).append(int(v.get("views", 0)))
    down["slots"] = sorted(s for s, xs in slots.items() if len(xs) >= 3 and sum(xs) / len(xs) <= 1)
    sup["downweight"] = down
    if down["styles"] or down["slots"]:
        rep.lines.append("Performance: down-weighted " + json.dumps(down) + " (about 0 views after 72 h).")

    # channel-wide suppression check: Shorts posted 3-7 days ago with near-zero views
    old = []
    for vid, v in vids.items():
        age = float(v.get("age_hours") or 0)
        if 72 <= age <= 168 and v.get("privacy") != "private":
            old.append(int(v.get("views", 0)))
    days = {(parse_time(v.get("posted_at")) or now).date() for v in vids.values()
            if 72 <= float(v.get("age_hours") or 0) <= 168}
    if len(old) >= 6 and len(days) >= 3 and sum(old) / len(old) < 3:
        sup["suppression_mode"] = True
        rep.warn(f"Performance: {len(old)} Shorts from the last 3-7 days average {sum(old)/len(old):.1f} views; "
                 "volume reduced to 2/day and the best historical style is favoured.")
    else:
        sup["suppression_mode"] = False
        if old:
            rep.lines.append(f"Performance: {len(old)} Shorts aged 3-7 days average {sum(old)/len(old):.0f} views.")


def check_playlists(yt, rep, sup, dry, now):
    """Verify recent uploads are in their playlists and repair missing entries within quota."""
    if yt is None:
        return
    from . import creator
    uploads = read_jsonl(UPLOADS_JSONL)
    recent = []
    for r in uploads:
        t = parse_time(r.get("uploaded_at") or r.get("posted_at"))
        # Playlists started on Jan 2. Older manual uploads were never assigned to one.
        if r.get("video_id") and t and t >= parse_time("2027-01-02T00:00:00+00:00") \
                and now - datetime.timedelta(days=14) < t:
            recent.append(r)
    if not recent:
        return
    saved = _load(creator.state_file("playlists.json"), {})
    verified = sup.setdefault("playlist_verified", {})
    active_ids = {r["video_id"] for r in recent}
    for vid in list(verified):
        if vid not in active_ids:
            verified.pop(vid)
    quota = creator.Quota(persist=not dry, now=now)
    qday = creator.quota_day(now).date()
    uploaded = sum(1 for r in uploads if r.get("type") != "long" and
                   (parse_time(r.get("uploaded_at") or r.get("posted_at")) is not None) and
                   creator.quota_day(parse_time(r.get("uploaded_at") or r.get("posted_at"))).date() == qday)
    reserved = max(0, creator.MAX_SHORTS_PER_DAY - uploaded)
    repaired = 0
    checked = 0
    problems = []
    excluded = set(sup.get("privatized", []))
    excluded.update(r["video_id"] for r in uploads if r.get("video_id") and r.get("privacy") not in ("public", None))
    for r in recent:
        vid = r["video_id"]
        if vid in excluded:
            continue
        if r.get("type") == "long":
            title = r.get("playlist_target") or r.get("playlist") or creator.WEEKLY_PLAYLIST
        else:
            login = r.get("streamer")
            if not login:
                continue
            title = r.get("playlist_target") or r.get("playlist") or creator.playlist_title_for(login)
            if not r.get("playlist_target") and not r.get("playlist"):
                match = next((x for x in saved if x.lower() == f"{login} best moments".lower()), None)
                if match:
                    title = match
                else:
                    try:
                        cfg = load_config()
                        pool = list(cfg.get("streamers", [])) + list((cfg.get("scout") or {}).get("streamers") or creator.DEFAULT_SCOUT)
                        display = next((x.get("display") for x in pool if x.get("login") == login), login)
                        title = creator.playlist_title_for(login, display)
                    except Exception:
                        pass
        if verified.get(vid) == title:
            continue
        try:
            pid = saved.get(title)
            checked += 1
            if pid and creator.in_playlist(yt, pid, vid, quota):
                verified[vid] = title
                continue
            if dry:
                rep.warn(f"Playlists: {vid} is missing from '{title}'; would add it.")
                continue
            if repaired >= 2 or not quota.extras_allowed(creator.COST["playlist_add"] +
                                                         (0 if pid else creator.COST["playlist_create"]), reserved, now):
                problems.append(f"{vid} missing from '{title}' (will retry within quota)")
                continue
            # YouTube can take a few seconds to show a newly added playlist item.
            if pid:
                import time
                time.sleep(5)
                if creator.in_playlist(yt, pid, vid, quota):
                    verified[vid] = title
                    continue
            status = yt.videos().list(part="status", id=vid).execute().get("items", [])
            quota.charge("list")
            if not status or status[0].get("status", {}).get("privacyStatus") != "public":
                continue
            repaired += 1
            if not pid:
                pid = creator.ensure_playlists(yt, [title], quota)[title]
                saved[title] = pid
            creator.add_to_playlist(yt, pid, vid, quota)
            if creator.in_playlist(yt, pid, vid, quota):
                verified[vid] = title
                rep.fixed(f"added {vid} to playlist '{title}'.")
            else:
                problems.append(f"{vid} not yet confirmed in '{title}'")
        except Exception as e:
            problems.append(f"{vid}: {str(e)[:120]}")
    if problems:
        rep.warn("Playlists: " + "; ".join(problems))
    elif checked:
        rep.lines.append(f"Playlists: checked {checked} recent upload(s).")


def check_quality(rep, sup, state, now):
    entries = [e for e in read_jsonl(qa_log_path()) if (parse_time(e.get("at")) or now) > now - datetime.timedelta(days=3)]
    rejected = [e for e in entries if not e.get("passed")]
    skip_styles = []
    if len(entries) >= 6 and len(rejected) / len(entries) >= 0.4:
        by_style = {}
        for e in rejected:
            key = (e.get("style") or {}).get("hook_style")
            if key:
                by_style[key] = by_style.get(key, 0) + 1
        if by_style:
            worst = max(by_style, key=by_style.get)
            if by_style[worst] >= 2:
                skip_styles.append(worst)
        sup["quality_tighten"] = True
        rep.warn(f"Quality: {len(rejected)}/{len(entries)} renders failed QA in 3 days; thresholds tightened"
                 + (f", hook style {skip_styles[0]} skipped" if skip_styles else "") + ".")
    else:
        sup["quality_tighten"] = False
        if entries:
            rep.lines.append(f"Quality: {len(rejected)}/{len(entries)} renders failed QA in 3 days.")
    sup["skip_hook_styles"] = skip_styles


# ---------------------------------------------------------------- main

def check_campaign_ends(rep, cfg, now):
    from .campaigns import CAMPAIGNS
    today = now.date()
    seen = set()

    def visit(node, key="", parent=""):
        if isinstance(node, list):
            for item in node:
                visit(item, key, parent)
        elif isinstance(node, dict):
            if node.get("campaign_end"):
                ident = str(node.get("login") or key or node.get("name") or "Campaign")
                name = str(node.get("display") or node.get("name") or ident)
                try:
                    end = datetime.date.fromisoformat(str(node["campaign_end"]))
                except ValueError:
                    rep.warn(f"Invalid campaign_end for {name}.")
                    end = None
                if end is not None and 3 <= (end - today).days <= 5 and (ident, end) not in seen:
                    seen.add((ident, end))
                    message = (f"{name} campaign ends {end.strftime('%b')} {end.day}. "
                               f"Submit any last {name} clips; after that the channel keeps posting for growth automatically.")
                    campaign = CAMPAIGNS.get(ident.lower()) or {}
                    link = node.get("url") or campaign.get("url") or "https://contentrewards.com/c/earnings"
                    rep.action(message, link, [
                        f"Tap the link to open the {name} campaign.",
                        f"If you have any new {name} clip that has not been submitted, submit it from its notification.",
                        "You do not need to do anything else. The channel will keep posting automatically."
                    ])
            for k, v in node.items():
                if isinstance(v, (dict, list)):
                    visit(v, str(k), key if isinstance(key, str) else "")
    visit(cfg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--after-run", action="store_true")
    ap.add_argument("--out", default=None, help="write health report here instead of state/health.json (dry runs)")
    a = ap.parse_args()
    now = utcnow()
    rep = Report()
    sup = _load(SUP, {})
    state = load_state()
    repo = os.environ.get("GITHUB_REPOSITORY", "")

    run_info = check_runs(rep, sup, repo, a.dry_run, now)

    yt = None
    try:
        from . import youtube
        yt = youtube.youtube_client()
        youtube.check_channel(yt)
        sup["auth_failed"] = False
    except Exception as e:
        yt = None
        if AUTH_FAIL.search(str(e)):
            sup["auth_failed"] = True
            auth_action(rep)
        elif all(os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")):
            rep.warn(f"Auth: could not connect to YouTube ({str(e)[:120]}).")
    if run_info and run_info.get("auth") and not sup.get("auth_failed"):
        sup["auth_failed"] = True
        auth_action(rep)
    sup["uploads_paused"] = bool(sup.get("auth_failed"))

    check_uploads(yt, rep, sup, a.dry_run, now)
    check_quota(rep, sup, run_info, now)
    try:
        check_playlists(yt, rep, sup, a.dry_run, now)
    except Exception as e:
        rep.warn(f"Playlist check failed: {str(e)[:120]}")
    try:
        check_performance(rep, sup, now)
    except Exception as e:
        rep.warn(f"Performance check failed: {str(e)[:120]}")
    try:
        check_quality(rep, sup, state, now)
    except Exception as e:
        rep.warn(f"Quality check failed: {str(e)[:120]}")

    try:
        check_campaign_ends(rep, load_config(), now)
    except Exception as e:
        rep.warn(f"Campaign end check failed: {str(e)[:120]}")

    if sup.get("replacements_due"):
        rep.lines.append(f"Replacements queued: {sup['replacements_due']}.")

    fb_lines = {}
    try:
        from . import feedback
        fbstate = feedback.load("feedback_state.json", {})

        def diagnose():
            cleared = []
            # clear temporary, non-claim throttles older than 3 days
            until = parse_time(sup.get("quota_reduced_until"))
            if until and until <= now:
                sup.pop("quota_reduced_until", None); sup["max_shorts_per_day"] = None
                cleared.append("expired quota throttle")
            if sup.get("quality_tighten") and not any(
                    not e.get("passed") for e in read_jsonl(qa_log_path())
                    if (parse_time(e.get("at")) or now) > now - datetime.timedelta(days=3)):
                sup["quality_tighten"] = False; sup["skip_hook_styles"] = []
                cleared.append("quality tightening")
            stats = _load(os.path.join(STATE, "style_stats.json"), None)
            if stats is not None and not isinstance(stats.get("videos", {}), dict):
                if not a.dry_run:
                    _save(os.path.join(STATE, "style_stats.json"),
                          {"updated_at": None, "videos": {}, "features": {}, "streamers": {}})
                cleared.append("corrupt learning data reset to defaults")
            retried = False
            if repo and not a.dry_run:
                try:
                    failed = [r for r in recent_runs(repo, 24, now) if r.get("conclusion") in ("failure", "timed_out")]
                    key = "stuck-" + now.strftime("%Y-%m-%d")
                    if failed and key not in sup.setdefault("retried", {}):
                        retried = dispatch(repo, "clips")
                        if retried:
                            sup["retried"][key] = _iso(now)
                except Exception as e:
                    log(f"stuck diagnosis: retry check failed: {e}")
            return {"cleared": cleared, "retried_failed_run": retried,
                    "health_status": rep.level, "uploads_paused": bool(sup.get("uploads_paused"))}

        items = [] if os.environ.get("FEEDBACK_DISABLED") else feedback.fetch_feedback()
        records = feedback.apply_feedback(items, fbstate, now, stuck_handler=diagnose, dry=a.dry_run)
        for rec in records:
            if rec["result"] == "diagnosis":
                d = rec.get("diagnosis") or {}
                rep.lines.append("Stuck feedback: self-check done" +
                                 (f"; cleared {', '.join(d['cleared'])}" if d.get("cleared") else "") +
                                 ("; retried a failed run" if d.get("retried_failed_run") else "") + ".")
                if rep.level == "ok" and not sup.get("uploads_paused"):
                    rep.lines.append("Stuck feedback: the autopilot looks healthy; views usually take days to build.")
            else:
                rep.lines.append(f"Feedback {rec['fb']}: {rec['result']}" + (f" ({rec['note']})" if rec.get("note") else ""))
        if not a.dry_run:
            for rec in records:
                feedback.append_log(rec)
            feedback.save("feedback_state.json", fbstate)
        fb_lines = feedback.summary_lines(fbstate, now)
        for k in ("last_feedback", "trying_now"):
            if k in fb_lines:
                rep.lines.append(fb_lines[k])
        act = feedback.active_strategy(fbstate, now)
        fb_lines["active_strategy"] = act["strategy"] if act else None
        sup["feedback_strategy"] = act["strategy"] if act else None
    except Exception as e:
        rep.warn(f"Feedback handling failed: {str(e)[:120]}")
    if not rep.lines:
        rep.lines.append("Everything looks normal.")
    health = {"updated_at": _iso(now), "status": rep.level, "summary": f"Autopilot health: {rep.level}",
              "lines": rep.lines, "auto_fixes": rep.fixes, "action_items": rep.actions,
              "uploads_paused": sup["uploads_paused"], **fb_lines}
    if a.dry_run:
        out = a.out or os.path.join(ROOT, "out", "health.dry.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        _save(out, health)
    else:
        sup["updated_at"] = _iso(now)
        _save(SUP, sup)
        _save(HEALTH, health)
    log("supervisor: " + json.dumps(health, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
