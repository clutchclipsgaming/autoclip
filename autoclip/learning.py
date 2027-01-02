"""Learn which clip styles and streamers get views.

Before each run, fetch statistics for earlier uploads and update state/style_stats.json.
Selection is 70% exploit / 30% explore once measured data exists; with no data it is uniform random.
"""
import argparse, datetime, json, math, os, random, re
from collections import Counter

from .common import ROOT, load_state, log, utcnow
from . import uploadlog
from .variants import OPTIONS, CORE, combo_id

# Known style of the best manually posted clip (owner report, Jan 1, 2027: 409 views).
# Actual view counts are always fetched from YouTube; only the style annotation is seeded.
KNOWN_STYLES = {
    "oaIgMgQJz-0": {"hook_type": "curiosity", "hook_style": "top_yellow", "length": "35-50"},
}



def active_min_share(s, today=None):
    """min_share applies only until the streamer's campaign_end (YYYY-MM-DD)."""
    import datetime as _dt
    end = s.get("campaign_end")
    if end:
        today = today or _dt.datetime.utcnow().date()
        try:
            if today > _dt.date.fromisoformat(str(end)):
                return 0.0
        except ValueError:
            pass
    return float(s.get("min_share", 0) or 0)

def stats_path():
    return os.path.join(ROOT, "state", "style_stats.json")


def video_id(url):
    if not url:
        return ""
    m = re.search(r"(?:shorts/|youtu\.be/|[?&]v=)([A-Za-z0-9_-]+)", str(url))
    return m.group(1) if m else ""


def parse_time(value):
    if not value:
        return None
    try:
        d = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return d
    except ValueError:
        return None


def read_uploads():
    out = []
    p = uploadlog.UPLOADS_JSONL
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                    if isinstance(r, dict) and r.get("type") != "long":
                        out.append(r)   # weekly long-form compilations are not Shorts style data
                except json.JSONDecodeError:
                    log("style learning: ignored a malformed upload log line")
    return out


def load_stats():
    p = stats_path()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except (OSError, ValueError) as e:
            log(f"style learning: could not read stats ({e}); starting empty")
    return {"updated_at": None, "videos": {}, "features": {}, "streamers": {}}


def save_stats(stats):
    p = stats_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, p)


def norm_streamer(name, cfg=None):
    n = str(name or "").strip()
    if cfg:
        for s in cfg.get("streamers", []):
            if n.lower() in (str(s.get("login", "")).lower(), str(s.get("display", "")).lower()):
                return s["login"]
    low = n.lower()
    return {"yourrage": "yourragegaming"}.get(low, low)


def collect_history(state=None, cfg=None):
    """Merge automated uploads and manual posts, deduplicated by YouTube video id."""
    state = load_state() if state is None else state
    rows = {}

    def add(r):
        vid = r.get("youtube_id") or video_id(r.get("youtube"))
        if not vid:
            return
        cur = rows.setdefault(vid, {"youtube_id": vid})
        for k in ("posted_at", "privacy", "title", "youtube"):
            if r.get(k) is not None and r.get(k) != "":
                cur[k] = r[k]
        if r.get("streamer"):
            cur["streamer"] = norm_streamer(r["streamer"], cfg)
        if isinstance(r.get("style"), dict) and r["style"]:
            cur["style"] = dict(r["style"])

    for r in (state.get("used") or {}).values():
        if isinstance(r, dict) and r.get("status") == "posted":
            add(r)
    for r in read_uploads():
        add(r)
    for vid, style in KNOWN_STYLES.items():
        if vid in rows and not rows[vid].get("style"):
            rows[vid]["style"] = dict(style)
    return sorted(rows.values(), key=lambda r: str(r.get("posted_at", "")))


def fetch_statistics(yt, ids):
    out = {}
    for i in range(0, len(ids), 50):
        batch = ids[i:i+50]
        r = yt.videos().list(part="statistics,status", id=",".join(batch)).execute()
        for item in r.get("items", []):
            if "viewCount" not in (item.get("statistics") or {}):
                continue
            st = item["statistics"]
            out[item["id"]] = {
                "views": int(st.get("viewCount", 0)),
                "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)),
                "privacy": (item.get("status") or {}).get("privacyStatus", "unknown"),
            }
    return out


def compute_stats(history, measurements, previous=None, now=None, scfg=None):
    scfg = scfg or {}
    now = now or utcnow()
    previous = previous or {}
    prev_videos = previous.get("videos", {}) or {}
    min_age = float(scfg.get("min_age_hours", 3))
    floor = float(scfg.get("age_floor_hours", 12))
    videos = {}
    for h in history:
        vid = h["youtube_id"]
        old = prev_videos.get(vid, {})
        m = measurements.get(vid)
        if m is None and old:
            m = {k: old[k] for k in ("views", "likes", "comments", "privacy") if k in old}
        if m is None or "views" not in m:
            continue
        posted = parse_time(h.get("posted_at"))
        if posted is None:
            continue
        # If a fetch failed, keep the previous normalised score rather than ageing stale views.
        if vid not in measurements and "score" in old:
            v = dict(old)
            v.update({k: h[k] for k in ("streamer", "style", "posted_at") if k in h})
            videos[vid] = v
            continue
        age = max(0.0, (now - posted).total_seconds() / 3600.0)
        privacy = m.get("privacy") or h.get("privacy", "unknown")
        # Packaging learning: keep the view count first seen after 24 h and after 72 h.
        views_24h, views_72h = old.get("views_24h"), old.get("views_72h")
        if vid in measurements:
            if views_24h is None and 24 <= age < 36:
                views_24h = int(m["views"])
            if views_72h is None and 72 <= age < 96:
                views_72h = int(m["views"])
        if views_72h is not None:
            score = float(views_72h) / 3.0          # views per day over the first 72 h
        elif views_24h is not None:
            score = float(views_24h)                # views in the first 24 h
        else:
            score = float(m["views"]) / max(age, floor) * 24.0
        videos[vid] = {
            "views_24h": views_24h,
            "views_72h": views_72h,
            "streamer": h.get("streamer", ""),
            "posted_at": h.get("posted_at"),
            "views": int(m["views"]),
            "likes": int(m.get("likes", 0)),
            "comments": int(m.get("comments", 0)),
            "privacy": privacy,
            "age_hours": round(age, 2),
            "score": round(score, 3),
            "eligible": privacy != "private" and privacy != "unlisted" and age >= min_age,
            "style": dict(h.get("style") or {}),
        }

    eligible = [v for v in videos.values() if v.get("eligible")]
    # Game-promotion posts should not distort streamer rankings; they still provide any labelled style data.
    styled = [v for v in eligible if v.get("style")]
    overall = sum(v["score"] for v in styled) / len(styled) if styled else 0.0
    prior = float(scfg.get("prior_weight", 1.0))
    features = {}
    for feature, values in OPTIONS.items():
        features[feature] = {}
        for value in values:
            xs = [v for v in styled if str(v["style"].get(feature, "")) == str(value)]
            if not xs:
                continue
            total = sum(v["score"] for v in xs)
            features[feature][value] = {
                "count": len(xs),
                "views": sum(v["views"] for v in xs),
                "avg_views": round(sum(v["views"] for v in xs) / len(xs), 2),
                "avg_views_per_day": round(total / len(xs), 3),
                "score": round((total + prior * overall) / (len(xs) + prior), 3),
            }

    streamers = {}
    groups = {}
    for v in eligible:
        if v.get("streamer"):
            groups.setdefault(v["streamer"], []).append(v)
    for name, xs in groups.items():
        # Recent posts matter more, especially if streamer performance changes.
        xs = sorted(xs, key=lambda v: str(v.get("posted_at", "")))[-30:]
        streamers[name] = {
            "count": len(xs),
            "views": sum(v["views"] for v in xs),
            "avg_views": round(sum(v["views"] for v in xs) / len(xs), 2),
            "avg_views_per_day": round(sum(v["score"] for v in xs) / len(xs), 3),
        }
    return {
        "updated_at": now.isoformat(timespec="seconds"),
        "metric": "views per day, age floored to %g hours" % floor,
        "videos": videos,
        "features": features,
        "streamers": streamers,
    }


def refresh(yt, cfg, state=None, persist=True, now=None):
    """Fetch views and recompute stats. API failures fall back to cached statistics."""
    previous = load_stats()
    history = collect_history(state, cfg)
    measurements = {}
    error = None
    if yt is not None and history:
        try:
            measurements = fetch_statistics(yt, [h["youtube_id"] for h in history])
        except Exception as e:
            error = f"{type(e).__name__}: {str(e)[:200]}"
            log(f"style learning: could not fetch views; using cached stats ({error})")
            if previous.get("videos"):
                return previous
            return previous
    if yt is None:
        return previous
    stats = compute_stats(history, measurements, previous, now=now, scfg=cfg.get("styles", {}))
    if persist:
        save_stats(stats)
    log(f"style learning: {len(measurements)} video statistic(s) fetched, "
        f"{sum(1 for v in stats['videos'].values() if v.get('eligible'))} usable")
    return stats


def streamer_weights(cfg, stats):
    streamers = [s for s in cfg.get("streamers", []) if s.get("enabled", True)]
    if not streamers:
        return {}
    perf = (stats or {}).get("streamers", {}) or {}
    known = [float(perf[s["login"]]["avg_views_per_day"]) for s in streamers if s["login"] in perf]
    mean = sum(known) / len(known) if known else 0.0
    weights = {}
    for s in streamers:
        base = float(s.get("weight", 0.2))
        base = max(0.0, base)
        mult = 1.0
        p = perf.get(s["login"])
        if p and mean > 0:
            # Blend age-normalised performance with a smaller contribution from raw average views.
            n = float(p.get("count", 1))
            smoothed = (float(p["avg_views_per_day"]) * n + mean) / (n + 1.0)
            mult = max(0.6, min(1.8, math.sqrt(max(smoothed, 0.0) / mean)))
        weights[s["login"]] = base * mult
    total = sum(weights.values())
    if total <= 0:
        weights = {s["login"]: 1.0 / len(streamers) for s in streamers}
    else:
        weights = {k: v / total for k, v in weights.items()}

    # Preserve configured minimum shares (Lacy remains the majority by default).
    floors = {s["login"]: active_min_share(s) for s in streamers}
    floors = {k: v for k, v in floors.items() if v > 0}
    if floors and len(weights) > 1 and sum(floors.values()) <= 1.0:
        for _ in range(5):
            low = [k for k, f in floors.items() if weights[k] < f - 1e-9]
            if not low:
                break
            fixed = {k: max(weights[k], floors[k]) for k in floors if weights[k] < floors[k]}
            # Keep previously adjusted floors.
            remaining = {k: v for k, v in weights.items() if k not in fixed}
            need = 1.0 - sum(fixed.values())
            rem_total = sum(remaining.values())
            for k in fixed:
                weights[k] = fixed[k]
            for k in remaining:
                weights[k] = remaining[k] / rem_total * need if rem_total > 0 else need / len(remaining)
    return {k: round(v, 4) for k, v in weights.items()}


class StreamerQueue:
    """Lazily choose the next candidate based on clips actually produced, plus recent history."""

    def __init__(self, candidates, weights, recent=None):
        self.queues = {}
        for c in candidates:
            self.queues.setdefault(c["login"], []).append(c)
        self.weights = dict(weights)
        self.recent = list(recent or [])[-4:]
        self.produced_counts = Counter()
        self.tries = Counter()

    def iter(self, results):
        while True:
            available = [s for s, q in self.queues.items() if q and self.weights.get(s, 0) > 0]
            if not available:
                return
            done = [r["source"]["login"] for r in results]
            window = (self.recent + done)[-8:]
            counts = Counter(window)
            total_w = sum(self.weights[s] for s in available)

            def deficit(s):
                target = self.weights[s] / total_w
                # Small penalty for repeated failed attempts in this run keeps a broken source moving.
                produced = sum(1 for x in done if x == s)
                failed = max(0, self.tries[s] - produced)
                return target * (len(window) + 1) - counts[s] - 0.35 * failed

            order = {s: i for i, s in enumerate(self.weights)}
            s = max(available, key=lambda x: (round(deficit(x), 6), self.weights[x], -order.get(x, 99)))
            self.tries[s] += 1
            yield self.queues[s].pop(0)


class Selector:
    def __init__(self, stats=None, history=None, cfg=None, rng=None):
        self.stats = stats or {}
        self.cfg = (cfg or {}).get("styles", {}) or {}
        self.rng = rng or random.Random()
        self.recent = [dict(h["style"]) for h in (history or []) if h.get("style")][-20:]
        self.run_used = set()
        self.run_styles = []
        self.window = int(self.cfg.get("diversity_window", 20))
        self.cap = float(self.cfg.get("max_combo_share", 0.30))
        self.exploit = float(self.cfg.get("exploit", 0.70))
        self.supervisor = {}
        try:
            import os as _os
            from .common import ROOT as _ROOT
            p_ = _os.path.join(_ROOT, "state", "supervisor.json")
            if _os.path.exists(p_):
                with open(p_, encoding="utf-8") as f:
                    self.supervisor = json.load(f) or {}
        except Exception:
            self.supervisor = {}
        if self.supervisor.get("suppression_mode"):
            self.exploit = max(self.exploit, 0.9)   # lean on the best historical style
        fb = self.supervisor.get("feedback_strategy")
        if fb == "exploit_good":
            self.exploit = max(self.exploit, 0.85)
        elif fb == "stronger_hooks":
            self.exploit = min(self.exploit, 0.5)   # test new packaging; caps and diversity limits unchanged

    def has_data(self):
        return any((self.stats.get("features") or {}).get(f) for f in OPTIONS)

    def allowed(self, style):
        if style.get("hook_style") in self.supervisor.get("skip_hook_styles", []):
            return False
        cid = combo_id(style)
        if cid in self.run_used:
            return False
        window = self.recent[-(self.window - 1):] if self.window > 1 else []
        count = sum(1 for s in window if all(k in s for k in CORE) and combo_id(s) == cid)
        # At full window this is 6/20. For shorter histories, allow at least one occurrence
        # and never let a repeated combo exceed 30% unless the window is too small.
        size = len(window) + 1
        limit = max(1, int(math.floor(self.cap * size + 1e-9)))
        limit = min(limit, max(1, int(math.floor(self.cap * self.window + 1e-9))))
        return count + 1 <= limit

    def _feature_scores(self, feature, values):
        fs = (self.stats.get("features") or {}).get(feature, {}) or {}
        known = [float(v.get("score", 0)) for v in fs.values()]
        # Untried values get a mildly optimistic score so they can still be exploited later.
        unknown = (sum(known) / len(known) * 0.8) if known else 0.0
        scores = {v: float(fs[v]["score"]) if v in fs else unknown for v in values}
        # Supervisor: styles with consistently ~0 views after 72 h are strongly down-weighted.
        for v in (self.supervisor.get("downweight") or {}).get("styles", {}).get(feature, []):
            if v in scores:
                scores[v] *= 0.1
        return scores

    def _exploit_value(self, feature, values):
        scores = self._feature_scores(feature, values)
        vals = list(values)
        hi = max(scores.values())
        lo = min(scores.values())
        best = [v for v in vals if abs(scores[v] - hi) < 1e-9]
        if hi <= 0 or hi - lo < 1e-12:
            return self.rng.choice(vals)
        # Mostly the best value; occasionally the next-best values create different combos
        # built from strong individual features.
        if self.rng.random() < 0.75:
            return self.rng.choice(best)
        weights = []
        for v in vals:
            rel = (scores[v] - lo) / (hi - lo)
            weights.append(0.15 + rel ** 2)
        return self.rng.choices(vals, weights=weights, k=1)[0]

    def pick(self, feasible=None):
        options = {k: list(v) for k, v in OPTIONS.items()}
        if feasible is not None:
            options["length"] = [x for x in OPTIONS["length"] if x in feasible]
            if not options["length"]:
                options["length"] = []
        mode = "random"
        if self.has_data():
            mode = "exploit" if self.rng.random() < self.exploit else "explore"

        recent_run = self.run_styles[-2:]

        def draw(m):
            c = {}
            for f, vals in options.items():
                if not vals:
                    c[f] = "source"
                    continue
                pool = list(vals)
                # Rotate features across the current run so consecutive clips don't look alike.
                if recent_run:
                    used = {x.get(f) for x in recent_run}
                    fresh = [v for v in pool if v not in used]
                    rotate = m != "exploit" or f in ("title_template", "tag_set")
                    if fresh and rotate:
                        pool = fresh
                if m == "exploit":
                    c[f] = self._exploit_value(f, pool)
                else:
                    c[f] = self.rng.choice(pool)
            return c

        def visually_ok(c):
            if not self.recent:
                return True
            last = self.recent[-1]
            # Avoid consecutive clips with both the same hook design and the same caption design.
            return not (last.get("hook_style") == c["hook_style"] and last.get("caption_style") == c["caption_style"])

        chosen = None
        for i in range(200):
            m = mode
            if mode == "exploit" and i >= 30:
                m = "explore"
            c = draw(m)
            if self.allowed(c) and (visually_ok(c) or i >= 100):
                chosen = c
                if m != mode:
                    mode = "explore"
                break
        if chosen is None:
            # Exhaustive fallback over the core dimensions (5*4*3*3 = 180).
            import itertools
            cores = list(itertools.product(*(options[k] or ["source"] for k in CORE)))
            self.rng.shuffle(cores)
            for vals in cores:
                c = draw("explore")
                c.update(dict(zip(CORE, vals)))
                if self.allowed(c):
                    chosen = c
                    break
            if chosen is None:
                # Only possible if every combination was used; choose the least frequent.
                counts = Counter(combo_id(s) for s in self.recent[-self.window:])
                vals = min(cores, key=lambda x: counts["|".join(map(str, x))])
                chosen = draw("explore")
                chosen.update(dict(zip(CORE, vals)))
        chosen["combo"] = combo_id(chosen)
        chosen["selection"] = mode
        return chosen

    def record(self, style):
        self.recent.append(dict(style))
        self.run_styles.append(dict(style))
        self.recent = self.recent[-self.window:]
        self.run_used.add(combo_id(style))


def main():
    ap = argparse.ArgumentParser(description="Show or refresh style learning statistics.")
    ap.add_argument("--refresh", action="store_true", help="fetch YouTube views and save state/style_stats.json")
    a = ap.parse_args()
    from .common import load_config
    cfg = load_config()
    if a.refresh:
        from .youtube import youtube_client
        stats = refresh(youtube_client(), cfg, persist=True)
    else:
        stats = load_stats()
    print(json.dumps({"updated_at": stats.get("updated_at"), "features": stats.get("features", {}),
                      "streamers": stats.get("streamers", {}),
                      "streamer_weights": streamer_weights(cfg, stats)}, indent=1))


if __name__ == "__main__":
    main()
