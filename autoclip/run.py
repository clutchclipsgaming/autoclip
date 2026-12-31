#!/usr/bin/env python3
"""Clutch Clips Gaming autopilot: find popular Twitch clips, render Shorts, upload, record state.

Usage:
  python -m autoclip.run                 # normal run (uploads)
  python -m autoclip.run --dry-run       # fetch + render + metadata only, no upload, state untouched
  python -m autoclip.run --dry-run --limit 1
  python -m autoclip.run --uploads 2
"""
import argparse, json, os, shutil, sys, time, traceback

from .common import (ROOT, Blocklist, append_log, load_config, load_state, log, save_state, utcnow)
from .source import download_clip, gather_candidates
from .edit import render, transcribe
from .metadata import make_metadata, transcript_text
from .notify import notify
from .campaigns import campaign_hint, campaign_label
from .uploadlog import append_upload_record
from .dedupe import find_duplicate


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="no uploads, no state changes")
    ap.add_argument("--limit", type=int, default=None, help="clips to produce this run (overrides config)")
    ap.add_argument("--uploads", type=int, default=None, help="alias for --limit")
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default=None, help="output directory (default out/<timestamp>)")
    ap.add_argument("--ignore-state", action="store_true", help="allow clips already in state (testing)")
    return ap.parse_args()


def main():
    a = parse_args()
    t0 = time.time()
    cfg = load_config(a.config)
    state = load_state()
    if a.ignore_state:
        state_for_pick = {"used": {}}
    else:
        state_for_pick = state
    ucfg = cfg.get("uploads", {})
    want = a.limit or a.uploads or int(os.environ.get("UPLOADS_PER_RUN") or ucfg.get("per_run", 3))
    model_name = os.environ.get("WHISPER_MODEL") or cfg["render"].get("whisper_model", "small.en")

    now = utcnow()
    today = now.strftime("%Y-%m-%d")
    if not a.dry_run:
        done_today = sum(1 for v in state["used"].values()
                         if v.get("status") == "posted" and str(v.get("posted_at", "")).startswith(today))
        cap = int(ucfg.get("max_per_day", 6))
        if done_today >= cap:
            log(f"daily cap reached ({done_today}/{cap}); nothing to do")
            return 0
        want = min(want, cap - done_today)
    log(f"target clips this run: {want}{' (dry run)' if a.dry_run else ''}")

    out_dir = a.out or os.path.join(ROOT, "out", now.strftime("%Y%m%d-%H%M%S") + ("-dry" if a.dry_run else ""))
    work = os.path.join(out_dir, "work")
    os.makedirs(work, exist_ok=True)

    blocklist = Blocklist()
    candidates = gather_candidates(cfg, state_for_pick)
    log(f"{len(candidates)} unused candidates in duration range")

    yt = None
    if not a.dry_run:
        from . import youtube
        yt = youtube.youtube_client()
        cid, ctitle = youtube.check_channel(yt)
        log(f"uploading to channel: {ctitle} ({cid})")
        expected = os.environ.get("YT_EXPECTED_CHANNEL_ID", "").strip()
        if expected and cid != expected:
            log(f"token belongs to channel {cid}, expected {expected}; refusing to upload")
            return 2

    ig_enabled = bool(cfg.get("instagram", {}).get("enabled")) and os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN")

    produced, checked, results, log_lines, failures = 0, 0, [], [], []
    state_changed = False
    max_check = int(cfg["source"].get("max_candidates_to_check", 15))
    quota_hit = False

    for clip in candidates:
        if produced >= want or checked >= max_check or quota_hit:
            break
        checked += 1
        slug = clip["slug"]
        label = f"{clip['login']}/{slug}"
        hits = blocklist.hits(clip["title"])
        if hits:
            log(f"skip {label}: title blocked ({hits})")
            if not a.dry_run:
                state["used"][slug] = {"status": "skipped", "reason": "title blocklist", "at": now.isoformat(timespec="seconds")}
                state_changed = True
            continue
        tc = time.time()
        try:
            src = download_clip(clip["url"], os.path.join(work, slug))
        except Exception as e:
            log(f"skip {label}: {e}")
            failures.append(f"download failed: {label}")
            continue
        tt = time.time()
        try:
            segments = transcribe(src, model_name)
        except Exception as e:
            log(f"skip {label}: transcription failed: {e}")
            continue
        text = transcript_text(segments)
        hits = blocklist.hits(text)
        if hits:
            log(f"skip {label}: transcript blocked ({hits})")
            if not a.dry_run:
                state["used"][slug] = {"status": "skipped", "reason": "transcript blocklist", "at": now.isoformat(timespec="seconds")}
                state_changed = True
            continue
        duplicate = None if a.ignore_state else find_duplicate(text, clip["login"], state)
        if duplicate:
            log(f"skip {label}: transcript duplicates posted clip {duplicate}")
            if not a.dry_run:
                state["used"][slug] = {"status": "skipped", "reason": f"duplicate of {duplicate}", "at": now.isoformat(timespec="seconds")}
                state_changed = True
                save_state(state)
            continue
        t_transcribe = time.time() - tt
        n_words = sum(len(s.get("words", [])) for s in segments)
        if n_words < 3:
            log(f"skip {label}: almost no speech ({n_words} words)")
            if not a.dry_run:
                state["used"][slug] = {"status": "skipped", "reason": "no speech", "at": now.isoformat(timespec="seconds")}
                state_changed = True
            continue

        meta = make_metadata(clip, segments, cfg)
        produced += 1
        base = os.path.join(out_dir, f"{produced:02d}_{clip['login']}_{slug[:40]}")
        try:
            info = render(src, base + ".mp4", segments, meta["hook"], meta["credit"], cfg["render"],
                          max_len=float(cfg["source"].get("max_duration", 58)))
        except Exception as e:
            failures.append(f"render failed: {label}")
            log(f"render failed {label}: {e}")
            traceback.print_exc()
            produced -= 1
            continue
        info["whisper_model"] = model_name
        info["transcribe_seconds"] = round(t_transcribe, 1)
        info["clip_total_seconds"] = round(time.time() - tc, 1)
        record = {"source": clip, "metadata": meta, "render": info, "transcript": text, "file": base + ".mp4"}

        if not a.dry_run:
            from . import youtube
            try:
                vid, url = youtube.upload(yt, base + ".mp4", meta, ucfg)
            except youtube.QuotaExceeded as e:
                failures.append(f"YouTube quota exceeded ({e})")
                log(f"YouTube quota exceeded ({e}); stopping uploads for this run")
                quota_hit = True
                produced -= 1
                os.remove(base + ".mp4")
                continue
            except Exception as e:
                failures.append(f"upload failed: {label}: {str(e)[:150]}")
                log(f"upload failed {label}: {e}")
                produced -= 1
                continue
            record["youtube_id"], record["youtube_url"] = vid, url
            privacy = youtube.video_privacy(yt, vid)
            record["privacy"] = privacy
            if privacy not in ("public", "unknown"):
                failures.append(f"{url} is {privacy}, not public (API audit pending? see RUNBOOK troubleshooting)")
            ig_url = ""
            if ig_enabled:
                try:
                    from .instagram import publish_reel
                    caption = meta["description"]
                    _, ig_url = publish_reel(base + ".mp4", caption, os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"],
                                             cfg["instagram"].get("api_version", "v21.0"))
                    record["instagram_url"] = ig_url
                except Exception as e:
                    failures.append(f"Instagram publish failed for {label}")
                    log(f"Instagram publish failed (YouTube upload kept): {e}")
            posted_at = utcnow().isoformat(timespec="seconds")
            state["used"][slug] = {"status": "posted", "posted_at": posted_at, "streamer": clip["login"],
                                   "title": meta["title"], "youtube": url, "instagram": ig_url, "source": clip["url"], "transcript": text}
            state_changed = True
            camp = campaign_label(clip["login"])
            record["campaign"] = camp
            log_lines.append(f"| {posted_at[:16].replace('T', ' ')} | {clip['display']} | {meta['title'].replace('|', '/')} | {url} | {ig_url or '-'} | {clip['url']} | {camp} | {privacy} |")
            append_upload_record({"posted_at": posted_at, "streamer": clip["login"], "title": meta["title"],
                                  "youtube": url, "instagram": ig_url or None, "source": clip["url"],
                                  "campaign": camp, "privacy": privacy, "submitted_to_campaign": False})
            # one phone notification per upload, with the link and the campaign it may qualify for
            msg = f"{meta['title']}\n{url}" + (f"\nIG: {ig_url}" if ig_url else "")
            if privacy not in ("public", "unknown"):
                msg += f"\nWARNING: YouTube stored it as {privacy}, not public."
            msg += "\n" + campaign_hint(clip["login"])
            notify(msg, title=f"Posted: {clip['display']} clip", tags="clapper", click=url,
                   actions=f"view, Open video, {url}", priority="high" if privacy not in ("public", "unknown") else None)
            # persist after every upload so a later crash cannot cause a duplicate post
            save_state(state)
            if log_lines:
                append_log(log_lines[-1:])
            log(f"posted {label} -> {url}")
        with open(base + ".json", "w") as f:
            json.dump(record, f, indent=1)
        with open(base + ".metadata.txt", "w") as f:
            f.write(f"TITLE:\n{meta['title']}\n\nHOOK (on screen):\n{meta['hook']}\n\nDESCRIPTION:\n{meta['description']}\n"
                    f"TAGS:\n{', '.join(meta['tags'])}\n\nSOURCE:\n{clip['url']} ({clip['views']} views, {clip['duration']} s)\n")
        results.append(record)

    if not a.dry_run:
        state["runs"].append({"at": now.isoformat(timespec="seconds"), "posted": len(log_lines), "checked": checked})
        save_state(state)
    shutil.rmtree(work, ignore_errors=True)
    summary = {"dry_run": a.dry_run, "produced": len(results), "checked": checked,
               "seconds": round(time.time() - t0, 1),
               "outputs": [{"file": r["file"], "title": r["metadata"]["title"], "youtube": r.get("youtube_url")} for r in results]}
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    summary["failures"] = failures
    with open(os.path.join(out_dir, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)
    log("done", json.dumps(summary))
    if not results and not a.dry_run:
        log("no clips posted this run")
    if not a.dry_run:
        lines = [f"Posted {len(log_lines)} clip(s) in {summary['seconds'] / 60:.1f} min."]
        for r in results:
            if r.get("youtube_url"):
                lines.append(f"- {r['metadata']['title']}\n  {r['youtube_url']}" +
                             (f"\n  IG: {r['instagram_url']}" if r.get("instagram_url") else ""))
        if failures:
            lines.append("Problems:")
            lines += [f"- {x}" for x in failures[:8]]
        notify("\n".join(lines), priority="high" if (failures or not log_lines) else None,
               tags="warning" if (failures or not log_lines) else "clapper")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        traceback.print_exc()
        if "--dry-run" not in sys.argv:
            notify(f"Autopilot run crashed: {type(e).__name__}: {str(e)[:300]}", priority="high", tags="warning")
        sys.exit(1)
