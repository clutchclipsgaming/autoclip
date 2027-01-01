"""Find candidate Twitch clips with yt-dlp."""
import json, subprocess, sys
from .common import log


def list_clips(login, rng, limit):
    url = f"https://www.twitch.tv/{login}/clips?filter=clips&range={rng}"
    cmd = [sys.executable, "-m", "yt_dlp", "--flat-playlist", "-j", "--playlist-end", str(limit),
           "--no-warnings", "--socket-timeout", "30", url]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        log(f"listing timed out: {login} {rng}")
        return []
    if out.returncode != 0:
        log(f"listing failed: {login} {rng}: {out.stderr.strip()[-300:]}")
    items = []
    for line in out.stdout.splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        slug = d.get("webpage_url_basename") or (d.get("url") or "").rstrip("/").split("/")[-1]
        if not slug:
            continue
        items.append({
            "slug": slug,
            "id": str(d.get("id") or slug),
            "title": d.get("title") or "",
            "duration": float(d.get("duration") or 0),
            "views": int(d.get("view_count") or 0),
            "timestamp": d.get("timestamp"),
            "url": f"https://www.twitch.tv/{login}/clip/{slug}",
            "login": login,
        })
    return items


def download_clip(url, dest_base):
    cmd = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--socket-timeout", "30", "--retries", "5",
           "-f", "best[height<=1080]/best", "-o", dest_base + ".%(ext)s", url]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    import glob, os
    files = [f for f in glob.glob(dest_base + ".*") if not f.endswith((".part", ".ytdl"))]
    if out.returncode != 0 or not files:
        raise RuntimeError(f"download failed for {url}: {out.stderr.strip()[-300:]}")
    return files[0]


def gather_candidates(cfg, state):
    src = cfg["source"]
    used = state.get("used", {})
    per_streamer = []
    for s in cfg["streamers"]:
        if not s.get("enabled", True):
            continue
        seen, clips = set(), []
        for rng in src.get("ranges", ["7d"]):
            for c in list_clips(s["login"], rng, int(src.get("playlist_limit", 40))):
                if c["slug"] in seen:
                    continue
                seen.add(c["slug"])
                clips.append(c)
        log(f"{s['login']}: {len(clips)} clips listed")
        kept = []
        for c in clips:
            if c["slug"] in used:
                continue
            d = c["duration"]
            if src["hard_min_duration"] <= d <= src["hard_max_duration"] + 0.5:
                c["preferred"] = src["min_duration"] <= d <= src["max_duration"]
                c["display"] = s.get("display") or s["login"]
                c["streamer_tags"] = s.get("tags", [])
                kept.append(c)
        from .common import title_is_weak
        for c in kept:
            c["weak_title"] = title_is_weak(c["title"])
        # prefer clips whose own title is descriptive (better hooks/titles), then the preferred duration, then views
        kept.sort(key=lambda c: (c["weak_title"], not c["preferred"], -c["views"]))
        per_streamer.append(kept)
    # round-robin across streamers so one channel doesn't take every slot
    merged = []
    i = 0
    while any(i < len(k) for k in per_streamer):
        for k in per_streamer:
            if i < len(k):
                merged.append(k[i])
        i += 1
    return merged
