#!/usr/bin/env python3
"""Clutch Clips Gaming autopilot: find popular Twitch clips, render Shorts, upload, record state.

Usage:
  python -m autoclip.run                 # normal run (uploads)
  python -m autoclip.run --dry-run       # fetch + render + metadata only, no upload, state untouched
  python -m autoclip.run --dry-run --limit 1
  python -m autoclip.run --uploads 2
"""
import argparse, datetime, json, os, random, shutil, sys, time, traceback

from .common import (ROOT, Blocklist, append_log, load_config, load_state, log, save_state, utcnow)
from .source import download_clip, gather_candidates
from .edit import render, transcribe
from .metadata import make_metadata, transcript_text
from .notify import notify
from .campaigns import campaign_hint, campaign_label, campaign_for, ensure_campaign_caption
from .uploadlog import append_upload_record
from .dedupe import find_duplicate
from .faces import FaceQualityError
from .qa import check_video


def learning_stats_cache():
    from .learning import load_stats
    return load_stats()


def creator_uploads():
    from .learning import read_uploads
    return read_uploads()


def sup_blocked():
    try:
        with open(os.path.join(ROOT, "state", "blocked.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def qa_log(passed, reasons, style, dry):
    if dry:
        return
    try:
        from .uploadlog import UPLOADS_JSONL
        with open(os.path.join(os.path.dirname(UPLOADS_JSONL), "qa_log.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": utcnow().isoformat(timespec="seconds"), "passed": bool(passed),
                                "reasons": list(reasons or [])[:5],
                                "style": {k: style.get(k) for k in ("hook_style", "caption_style")} if style else {}}) + "\n")
    except OSError:
        pass


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="no uploads, no state changes")
    ap.add_argument("--limit", type=int, default=None, help="clips to produce this run (overrides config)")
    ap.add_argument("--uploads", type=int, default=None, help="alias for --limit")
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default=None, help="output directory (default out/<timestamp>)")
    ap.add_argument("--ignore-state", action="store_true", help="allow clips already in state (testing)")
    ap.add_argument("--seed", type=int, default=None, help="optional seed for reproducible style selection")
    ap.add_argument("--legacy-style", action="store_true", help="use the original single style for this run")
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
    from . import creator
    quota = creator.Quota(persist=not a.dry_run, now=now)
    schedule = os.environ.get("SCHEDULE_CRON", "").strip()
    slot = creator.slot_of(now, schedule)
    done_today = sum(1 for v in state["used"].values()
                     if v.get("status") == "posted" and str(v.get("posted_at", "")).startswith(today))
    try:
        slot_scores = creator.slot_scores(learning_stats_cache(), creator_uploads())
    except Exception as e:
        log(f"posting-time learning unavailable: {e}")
        slot_scores = {}
    slot_want, slot_reason = creator.slot_decision(slot, slot_scores, done_today, manual=not schedule)
    log(f"posting slot decision: {slot_reason} -> up to {slot_want} Shorts")
    if slot_want == 0 and not a.dry_run:
        return 0
    sup = {}
    try:
        with open(os.path.join(ROOT, "state", "supervisor.json"), encoding="utf-8") as f:
            sup = json.load(f)
    except (OSError, ValueError):
        sup = {}
    if sup.get("uploads_paused") and not a.dry_run:
        log("supervisor: uploads paused (YouTube auth problem); see state/health.json")
        return 0
    if not a.dry_run:
        cap = min(int(ucfg.get("max_per_day", 6)), creator.MAX_SHORTS_PER_DAY)
        if sup.get("max_shorts_per_day"):
            cap = min(cap, int(sup["max_shorts_per_day"]))
            log(f"supervisor: daily Shorts limit lowered to {cap}")
        if sup.get("suppression_mode"):
            cap = min(cap, 2)
            log("supervisor: low-views mode, daily Shorts limit 2")
        if done_today >= cap:
            log(f"daily cap reached ({done_today}/{cap}); nothing to do")
            return 0
        want = min(want, cap - done_today)
    if not a.dry_run:
        want = min(want, slot_want)
        if not quota.upload_allowed(now):
            log(f"quota budget reached ({quota.used} units used this quota day); no uploads this run")
            return 0
    log(f"target clips this run: {want}{' (dry run)' if a.dry_run else ''}")

    out_dir = a.out or os.path.join(ROOT, "out", now.strftime("%Y%m%d-%H%M%S") + ("-dry" if a.dry_run else ""))
    work = os.path.join(out_dir, "work")
    os.makedirs(work, exist_ok=True)

    varied = bool((cfg.get("styles") or {}).get("enabled", True)) and not a.legacy_style
    yt = None
    if not a.dry_run:
        from . import youtube
        try:
            yt = youtube.youtube_client()
            cid, ctitle = youtube.check_channel(yt)
        except Exception as e:
            import re as _re
            if _re.search(r"invalid_grant|expired or revoked|unauthorized_client|invalid_client", str(e), _re.I):
                from .supervisor import auth_action, Report, _load, _save, SUP, HEALTH, _iso
                rep_ = Report(); auth_action(rep_)
                sd = _load(SUP, {}); sd["auth_failed"] = True; sd["uploads_paused"] = True; _save(SUP, sd)
                _save(HEALTH, {"updated_at": _iso(utcnow()), "status": "action", "summary": "Autopilot health: action",
                               "lines": rep_.lines, "auto_fixes": [], "action_items": rep_.actions, "uploads_paused": True})
                log("YouTube token invalid or revoked; uploads paused and action item written")
                return 3
            raise
        log(f"uploading to channel: {ctitle} ({cid})")
        expected = os.environ.get("YT_EXPECTED_CHANNEL_ID", "").strip()
        if expected and cid != expected:
            log(f"token belongs to channel {cid}, expected {expected}; refusing to upload")
            return 2

    selector = None
    stats = {}
    if varied:
        from . import learning
        stats_client = yt
        if a.dry_run and all(os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")):
            try:
                from . import youtube
                stats_client = youtube.youtube_client()
            except Exception as e:
                log(f"style learning: dry run could not create YouTube client: {e}")
        try:
            history = learning.collect_history(state, cfg)
            stats = learning.refresh(stats_client, cfg, state=state, persist=not a.dry_run)
        except Exception as e:
            log(f"style learning unavailable, continuing: {e}")
            history, stats = [], {}
        selector = learning.Selector(stats, history, cfg, random.Random(a.seed))
        weights = learning.streamer_weights(cfg, stats)
        log("streamer weights", json.dumps(weights))
        recent_streamers = [h.get("streamer") for h in history if h.get("streamer") in weights]

    # Trend scout: ~15% exploration of other hot gaming streamers, ranked by Twitch clip velocity.
    trends, scout_logins = [], set()
    scout_cfg = cfg.get("scout") or {}
    if scout_cfg.get("enabled", True):
        try:
            trends = creator.scout(cfg, now)
            chosen_scouts = [t for t in trends if t["velocity"] > 0][:int(scout_cfg.get("top_n", 2))]
            share = float(scout_cfg.get("share", 0.15))
            if sup.get("feedback_strategy") == "scout_share":
                share = max(share, 0.30)   # still limited so Lacy keeps at least 55%
            if chosen_scouts and selector is not None:
                # Exploration comes out of the non-Lacy share so Lacy keeps at least its min_share (55%).
                lacy_floor = max([__import__("autoclip.learning", fromlist=["x"]).active_min_share(x) for x in cfg["streamers"]
                                  if x.get("login") == "lacy"] or [0.0])
                others = sum(v for k, v in weights.items() if k != "lacy")
                share = max(0.0, min(share, others - max(0.0, lacy_floor - weights.get("lacy", 0.0))))
                if others > 0:
                    weights = {k: (v if k == "lacy" else v * (others - share) / others) for k, v in weights.items()}
                else:
                    share = 0.0
                for t in chosen_scouts:
                    weights[t["login"]] = share / len(chosen_scouts)
                    scout_logins.add(t["login"])
                    cfg["streamers"].append({"login": t["login"], "display": t["display"], "tags": [],
                                             "scout": True})
                recent_streamers = [h.get("streamer") for h in history if h.get("streamer") in weights]
                log("streamer weights incl. scout", json.dumps(weights))
            log("trend scout: " + json.dumps([(t["login"], t["velocity"]) for t in trends]))
            if not a.dry_run:
                creator._save(creator.state_file("trends.json"), {"updated_at": now.isoformat(timespec="seconds"),
                                                    "streamers": trends})
        except Exception as e:
            log(f"trend scout unavailable, continuing: {e}")

    blocklist = Blocklist()
    candidates = gather_candidates(cfg, state_for_pick)
    try:
        creator.add_velocity(candidates, now)
        if sup.get("feedback_strategy") == "top_velocity":
            keep = []
            for login in {c["login"] for c in candidates}:
                group = sorted([c for c in candidates if c["login"] == login],
                               key=lambda c: -float(c.get("velocity", c["views"])))
                keep += group[:max(3, len(group) // 2)]
            order = {id(c): i for i, c in enumerate(candidates)}
            candidates = sorted(keep, key=lambda c: order[id(c)])
            log(f"feedback strategy top_velocity: kept {len(candidates)} fastest-rising candidates")
    except Exception as e:
        log(f"velocity ranking unavailable: {e}")
    log(f"{len(candidates)} unused candidates in duration range")

    ig_enabled = bool(cfg.get("instagram", {}).get("enabled")) and os.environ.get("IG_USER_ID") and os.environ.get("IG_ACCESS_TOKEN")

    produced, checked, results, log_lines, failures = 0, 0, [], [], []
    state_changed = False
    max_check = int(cfg["source"].get("max_candidates_to_check", 15))
    quota_hit = False

    candidate_iter = candidates
    if selector is not None:
        candidate_iter = learning.StreamerQueue(candidates, weights, recent_streamers).iter(results)

    for clip in candidate_iter:
        if produced >= want or checked >= max_check or quota_hit:
            break
        checked += 1
        slug = clip["slug"]
        blocked = sup_blocked()
        if slug in blocked.get("slugs", []) or clip["login"] in blocked.get("streamers", []):
            log(f"skip {clip['login']}/{slug}: blocked by supervisor (claim/restriction)")
            continue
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
        quality = dict(cfg.get("quality") or {})
        quality.setdefault("enabled", True)
        if sup.get("quality_tighten"):
            quality["min_face_presence"] = min(0.9, float(quality.get("min_face_presence", 0.70)) + 0.1)
        if quality["enabled"] and quality.get("face_gate", True) and quality.get("precheck", True):
            try:
                from .faces import analyse
                pre = analyse(src, count=6)
                visible = sum(1 for f in pre["frames"] if f["faces"])
                # Only reject clearly face-poor sources here; rendering performs the full check.
                if not pre["frames"] or visible <= 2:
                    raise FaceQualityError(f"face detected in {visible}/{len(pre['frames'])} precheck frames")
            except FaceQualityError as e:
                log(f"skip {label}: {e}; trying next candidate")
                if not a.dry_run:
                    state["used"][slug] = {"status": "skipped", "reason": "face quality", "at": now.isoformat(timespec="seconds")}
                    state_changed = True
                continue
            except Exception as e:
                log(f"face precheck unavailable for {label}: {e}")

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

        style = None
        render_segments = segments
        render_start, render_end = 0.0, float(cfg["source"].get("max_duration", 58))
        if selector is not None:
            try:
                from .edit import duration_of
                from .variants import LENGTHS, feasible_lengths, choose_cut, slice_segments, apply_variants, combo_id
                src_dur = duration_of(src)
                limit_len = float(cfg["source"].get("max_duration", 58))
                style = selector.pick(feasible_lengths(src_dur, limit_len))
                if style["length"] != "source":
                    render_start, render_end = choose_cut(src_dur, segments, style["length"], limit_len)
                    trimmed = slice_segments(segments, render_start, render_end)
                    if sum(len(x.get("words", [])) for x in trimmed) < 3:
                        render_start = 0.0
                        render_end = min(src_dur, limit_len, 50.0)
                        trimmed = slice_segments(segments, 0.0, render_end)
                        d = render_end - render_start
                        style["length"] = next((k for k, (lo, hi) in LENGTHS.items() if lo <= d <= hi), "source")
                        style["combo"] = combo_id(style)
                    render_segments = trimmed
                meta = apply_variants(clip, render_segments, cfg, style)
            except Exception as e:
                log(f"style selection failed for {label}, using original style: {e}")
                traceback.print_exc()
                style = None
                render_segments = segments
                meta = make_metadata(clip, segments, cfg)
        else:
            meta = make_metadata(clip, segments, cfg)
        if quality["enabled"] and not style:
            from .metadata import vet_legacy_metadata
            meta = vet_legacy_metadata(meta, clip, segments)
        from .metadata import remove_generic
        meta = remove_generic(meta, clip, render_segments if style else segments, style)
        meta = ensure_campaign_caption(clip["login"], meta)
        rcfg = dict(cfg["render"], quality=quality)
        rcfg["peak_cta"] = bool((cfg.get("creator") or {}).get("peak_cta", False))
        rcfg["login"] = clip["login"]
        if streamer_for_cta := next((s for s in cfg.get("streamers", []) if s.get("login") == clip.get("login")), None):
            if streamer_for_cta.get("campaign"):
                rcfg["campaign"] = str(streamer_for_cta["campaign"])
            if streamer_for_cta.get("logo_box"):
                rcfg["logo_box"] = streamer_for_cta["logo_box"]
        for key in ("payoff", "payoff_time", "payoff_at", "peak", "peak_time", "peak_at"):
            value = clip.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                rcfg[key] = value - (render_start if style else 0.0)
                break
        if sup.get("feedback_strategy") == "stronger_hooks":
            rcfg["hook_seconds"] = max(float(rcfg.get("hook_seconds", 2.2)), 3.0)
        streamer_cfg = next((s for s in cfg.get("streamers", []) if s.get("login") == clip.get("login")), {})
        if streamer_cfg.get("source_caption_bands"):
            rcfg["source_caption_bands"] = streamer_cfg["source_caption_bands"]
        produced += 1
        base = os.path.join(out_dir, f"{produced:02d}_{clip['login']}_{slug[:40]}")
        try:
            if style:
                info = render(src, base + ".mp4", render_segments, meta["hook"], meta["credit"], rcfg,
                              max_len=render_end - render_start, style=style, start=render_start)
            else:
                info = render(src, base + ".mp4", segments, meta["hook"], meta["credit"], rcfg,
                              max_len=float(cfg["source"].get("max_duration", 58)))
        except FaceQualityError as e:
            log(f"skip {label}: {e}; trying next candidate")
            produced -= 1
            if os.path.exists(base + ".mp4"):
                os.remove(base + ".mp4")
            if not a.dry_run:
                state["used"][slug] = {"status": "skipped", "reason": "face quality", "at": now.isoformat(timespec="seconds")}
                state_changed = True
            continue
        except Exception as e:
            failures.append(f"render failed: {label}")
            log(f"render failed {label}: {e}")
            traceback.print_exc()
            produced -= 1
            continue

        qa_report = None
        if quality["enabled"]:
            try:
                qa_report = check_video(base + ".mp4", info, quality)
            except Exception as e:
                qa_report = {"passed": False, "reasons": [f"QA could not complete: {e}"]}
            qa_log(qa_report.get("passed"), qa_report.get("reasons"), style, a.dry_run)
            if not qa_report.get("passed"):
                reason = "; ".join(qa_report.get("reasons") or ["unknown QA failure"])
                log(f"skip {label}: pre-upload QA rejected clip: {reason}; trying next candidate")
                produced -= 1
                if os.path.exists(base + ".mp4"):
                    os.remove(base + ".mp4")
                if not a.dry_run:
                    state["used"][slug] = {"status": "skipped", "reason": "pre-upload QA", "at": now.isoformat(timespec="seconds")}
                    state_changed = True
                continue
            log(f"QA passed {label}")
        info["whisper_model"] = model_name
        info["transcribe_seconds"] = round(t_transcribe, 1)
        info["clip_total_seconds"] = round(time.time() - tc, 1)
        record = {"source": clip, "metadata": meta, "render": info, "transcript": text, "file": base + ".mp4"}
        if qa_report is not None:
            record["qa"] = qa_report
        if style:
            record["style"] = dict(style)
            meta["style"] = dict(style)
            if a.dry_run:
                record["render_words"] = [w for seg_ in render_segments for w in seg_.get("words", [])]

        if not a.dry_run:
            from . import youtube
            try:
                vid, url = youtube.upload(yt, base + ".mp4", meta, ucfg)
            except youtube.QuotaExceeded as e:
                failures.append(f"YouTube quota exceeded ({e})")
                log(f"YouTube quota exceeded ({e}); stopping uploads for this run")
                quota_hit = True
                try:
                    sp = os.path.join(ROOT, "state", "supervisor.json")
                    sd = sup_blocked.__globals__  # noqa
                    data = json.load(open(sp)) if os.path.exists(sp) else {}
                    data["quota_reduced_until"] = (utcnow() + datetime.timedelta(days=3)).isoformat(timespec="seconds")
                    data["max_shorts_per_day"] = 2
                    json.dump(data, open(sp, "w"), indent=1, sort_keys=True)
                except Exception as e2:
                    log(f"could not record quota reduction: {e2}")
                produced -= 1
                os.remove(base + ".mp4")
                continue
            except Exception as e:
                failures.append(f"upload failed: {label}: {str(e)[:150]}")
                log(f"upload failed {label}: {e}")
                produced -= 1
                continue
            record["youtube_id"], record["youtube_url"] = vid, url
            uploaded_at = utcnow().isoformat(timespec="seconds")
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
            if style:
                state["used"][slug]["style"] = dict(style)
            state_changed = True
            camp = campaign_label(clip["login"])
            record["campaign"] = camp
            log_lines.append(f"| {posted_at[:16].replace('T', ' ')} | {clip['display']} | {meta['title'].replace('|', '/')} | {url} | {ig_url or '-'} | {clip['url']} | {camp} | {privacy} |")
            upload_rec = {"posted_at": posted_at, "streamer": clip["login"], "title": meta["title"],
                          "youtube": url, "instagram": ig_url or None, "source": clip["url"],
                          "campaign": camp, "privacy": privacy, "submitted_to_campaign": False}
            if style:
                upload_rec.update({"style": dict(style), "hook": meta["hook"], "tags": list(meta["tags"]),
                                   "hashtags": list(meta.get("hashtags", [])), "duration": info.get("duration")})
            matched = campaign_for(clip['login'], datetime.datetime.fromisoformat(uploaded_at).date())
            upload_rec.update({
                'video_id': vid,
                'url': f'https://youtube.com/shorts/{vid}',
                'uploaded_at': uploaded_at,
                'campaign': ({'name': matched['name'], 'url': matched['url'], 'ends': matched['ends']}
                             if matched else None),
                'run_id': os.environ.get('GITHUB_RUN_ID') or now.isoformat(timespec='seconds'),
            })
            save_state(state)
            quota.charge("upload")
            upload_rec["slot"] = slot
            upload_rec["type"] = "short"
            if clip["login"] in scout_logins:
                upload_rec["scout"] = True
            try:
                extra = creator.after_upload(yt, vid, cid, clip["login"], clip["display"], quota,
                                             uploads_still_planned=max(0, want - len(log_lines)),
                                             segments=render_segments if style else segments)
                upload_rec.update(extra)
            except Exception as e:
                log(f"creator extras failed (upload kept): {e}")
            append_upload_record(upload_rec)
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
        if selector is not None and style:
            selector.record(style)
        with open(base + ".json", "w") as f:
            json.dump(record, f, indent=1)
        with open(base + ".metadata.txt", "w") as f:
            f.write(f"TITLE:\n{meta['title']}\n\nHOOK (on screen):\n{meta['hook']}\n\nDESCRIPTION:\n{meta['description']}\n"
                    f"TAGS:\n{', '.join(meta['tags'])}\n\nSOURCE:\n{clip['url']} ({clip['views']} views, {clip['duration']} s)\n")
            if style:
                f.write("\nSTYLE:\n" + json.dumps(style) + "\n")
        results.append(record)

    if a.dry_run and selector is not None and (cfg.get("styles") or {}).get("contact_sheets", True):
        from .contact import write_contact_sheets
        write_contact_sheets(results, out_dir)

    if not a.dry_run:
        state["runs"].append({"at": now.isoformat(timespec="seconds"), "posted": len(log_lines), "checked": checked})
        save_state(state)
    try:
        line = creator.write_insights(stats, slot_scores, trends, now, persist=not a.dry_run)
        log(line)
    except Exception as e:
        log(f"insights not written: {e}")
    shutil.rmtree(work, ignore_errors=True)
    summary = {"dry_run": a.dry_run, "produced": len(results), "checked": checked,
               "seconds": round(time.time() - t0, 1),
               "outputs": [dict({"file": r["file"], "title": r["metadata"]["title"], "youtube": r.get("youtube_url")},
                                **({"style": r["style"]} if r.get("style") else {}),
                                **({"contact_sheet": r["contact_sheet"]} if r.get("contact_sheet") else {}))
                           for r in results]}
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
