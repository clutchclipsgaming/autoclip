# NEXT BUILD SPEC (subscriber conversion) — saved Jan 2, 2027
Status: NOT built. Run only with a coding agent that can run tests. NEW uploads only; delete nothing; never touch oaIgMgQJz-0 or the two live Tyr Shorts.
Goal: turn views into subscribers + returning viewers for YPP (0 subs / ~682 monthly viewers). Keep raw streamer energy; ¥0/month.
Already shipped (e2f867e): collapse_repeats, active_min_share + Lacy campaign_end 2027-01-21, max_per_day 4, RUNBOOK fallback.

Strategy: ~70% winner mechanics (full-frame face close-up, story/tension title from the real moment, 35-50s payoff arc, top_yellow curiosity hook from real speech); ~30% genuine alternatives incl. length tests; rotate caption style + title template inside the 70% (max_combo_share 0.30).

1. Hook QA: assert hook pixels at t=0-0.5s; fix render/metadata mismatch (Jan 2 clips had hook in metadata but plain opening).
2. Scouts: source_caption_bands for Jynxzi etc., or reject dense baked text in hook zone.
3. Framing: single full-frame face-tracked crop on Lacy/YourRAGE; reject top-of-head/downward angles.
4. Pacing: cut true silence/no-action after 3s only (keep comedic pauses). Clips <35s count toward the 30%.
5. Subscribe CTA: 1s text pop right after the payoff, clear of face/captions/UI. Skip TrollHeim; keep Tyr logo visible.
6. Brand line: small corner "Daily Twitch moments" on Twitch clips only; never on Tyr/TrollHeim.
7. COMMENT_CTAS (creator.py): playful pick-a-side prompts + "Daily Twitch moments" (Twitch only). One top-level comment per upload; no replies/pinning/second accounts.
8. Collision guard: no text-over-text among hook/captions/brand/CTA/baked bands (scoped to those zones, not full-frame HUD).
9. Verify 70/30 split and rotation in bandit/config.
10. supervisor.py: 3-5 day warning before campaign_end via health.json action_items -> daily Apps Script email (no new secrets); after expiry shift weight by clip velocity.

Hard rules: no secrets in repo; owner name never public; English only; no slurs/sexual/gambling; max 4 Shorts/UTC day + 1 Sunday compilation; quota 9,000/day; never automate Content Rewards; free tools only. Commit only if all tests pass.
Success: subs gained per video > 0; likes+comments >= 0.8% of views; less drop at 0:04-0:12; winner untouched.
