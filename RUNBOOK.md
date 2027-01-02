# Clutch Clips Gaming - RUNBOOK (single source of truth)

This file explains the whole faceless gaming-clipping business: what it is, the rules, every account,
branding, content, campaigns, daily and weekly work, automation, monetization, payouts, troubleshooting
and what not to do. If the assistant that built it is gone, a person or an automation can run the
business from this repository alone.

Last updated: Dec 31, 2026 (JST). Keep the **Status** section (section 16) current whenever something changes.

**Privacy rule for this file:** it contains public identifiers only. No passwords, tokens, API keys,
phone numbers or the owner's personal name. Credentials live in the owner's vault or in CI secrets.

---

## Contents
1. Purpose and money model
2. Hard rules (never break these)
3. Account inventory
4. Branding
5. Content strategy
6. Campaign rules (Content Rewards)
7. Daily operating checklist
8. Weekly checklist
9. Automation setup, step by step
10. Repository map and how the code works
11. Monetization milestones and payouts
12. Troubleshooting
13. What NOT to do
14. Owner interaction model (approvals only)
15. Handover checklist for a new operator
16. Status: done vs pending (as of Dec 31, 2026)

---

## 1. Purpose and money model

**Goal:** a faceless gaming-clips brand, **Clutch Clips Gaming**, that earns money from short vertical
clips (YouTube Shorts, Instagram Reels, later TikTok and others) with as little owner effort as
possible. The owner only taps approvals on his phone.

**Money sources, in order of realism:**

| Stream | How it pays | Requirement | Status |
|---|---|---|---|
| Content Rewards campaigns (per view) | e.g. Tyr, TrollHeim: $2 per 1,000 valid views | Follow each campaign's rules exactly; submit each post link | Joined; drafts waiting on footage |
| Content Rewards pools (Reach) | e.g. Lacy $30K pool, YourRAGE $10K pool: split by share of approved views | High thresholds (see section 6); strict rules | Lacy: 2 clips submitted. YourRAGE: joined, nothing submitted |
| YouTube Partner Program (Shorts ad revenue share) | Share of Shorts ad revenue | 1,000 subscribers + 10M valid Shorts views in the last 90 days (or 1,000 subs + 4,000 watch hours of long videos) | Not eligible yet (new channel) |
| YouTube fan funding (lower tier) | Memberships, Super Thanks, Super Chat | 500 subscribers + 3 public uploads in 90 days + 3M Shorts views in 90 days (or 3,000 watch hours) | Not eligible yet |
| Instagram | Bonuses/subscriptions are invite-only or region-limited; mainly used to feed campaigns and grow reach | - | Posting manually, 1-2 reels/day max in week 1 |
| TikTok (Creator Rewards etc.) | - | Account | **On hold** (see section 3) |
| Other clipping platforms (Whop clipping communities, etc.) | Per-view or pool campaigns | Varies; check rules and that no card is needed | To explore weekly |

Honest expectation: campaign payouts are the near-term income; YouTube ad revenue is the long-term
income and needs a large audience. Views on a brand-new channel start slowly (YouTube tests new Shorts
on small audiences first, and counts can lag a few hours; first real numbers usually appear within
24-48 h). Consistency (about 3 Shorts a day) matters more than any single clip.

---

## 2. Hard rules (never break these)

1. **The owner's real name must NEVER appear anywhere public**: channel names, handles, bios,
   descriptions, captions, comments, profile pictures, banners, file metadata, Git commit authors,
   Google Cloud project names, notification topics. Use the brand "Clutch Clips Gaming" only.
2. **Never use the owner's personal phone number.** If a service needs phone verification, use the
   vault entry labelled **"India number"** (stored in the owner's vault).
3. **Never use any credit card**, not even "for verification only" or "no charge". If a service
   demands a card, **skip that service** and use a free alternative.
4. **All earnings go to one place the owner can withdraw from:**
   - Content Rewards balance -> one payout method (added later by the owner through an approval).
   - YouTube -> AdSense -> the owner's one bank account.
   - Any new platform must pay into the same payout route; do not spread money across accounts.
5. **Avoid anything that risks bans or demonetization:**
   - No reuploading full videos or unedited clips. Always transform: vertical crop, burned captions,
     hook text, and credit the original creator in the title/description.
   - No fake engagement: no bought views/likes, no bots, no engagement pods, no sub4sub.
   - No second-account comment tricks (some campaigns suggest them; skip).
   - No misleading titles/claims, no hate-farming, no content that puts a streamer in a false negative light.
   - Respect platform rate limits and posting cadence (YouTube API quota ~6 uploads/day; Instagram
     **max 1-2 reels/day for the first week**, until Jan 7, 2027).
   - Only clip streamers/campaigns that allow clipping (the campaigns in section 6 do).
6. **No paid services or trials that need payment details.** Everything in this repo is free.
7. Keep posts public while campaigns review them, and keep campaign posts up for the required time
   (Tyr: 30 days).
8. Content filter: skip clips with slurs, sexual content or gambling promotion (`assets/blocklist.txt`).

---

## 3. Account inventory (public identifiers only)

All accounts use the Google account **clipitup2655@gmail.com**. Passwords and recovery details are
**stored in the owner's vault**. API credentials are **CI secrets** (section 9).

| Service | Identifier | Notes |
|---|---|---|
| Google account | clipitup2655@gmail.com | Owns the YouTube brand channel. Login in the owner's vault. |
| YouTube | **Clutch Clips Gaming**, handle **@ClutchClipsGaming1**, channel id **UCtjwzaBO1A0p4OHulGyU9-A**, https://www.youtube.com/channel/UCtjwzaBO1A0p4OHulGyU9-A | Brand channel under the Google account. |
| Instagram | **@clutchclipsgaming1**, https://www.instagram.com/clutchclipsgaming1/ | Creator account, category "Gaming video creator" (hidden). No phone, no Facebook linked. Login in the owner's vault. An "ad account restricted from advertising" email affects ads only, not posting. |
| Content Rewards | user **clipit-ujxg**, display name Clutch Clips Gaming, https://contentrewards.com/c/earnings | YouTube and Instagram connected. Earnings $0 so far; no payout method added yet. |
| TikTok | - | **On hold.** Sign-up said "Sorry, looks like you're not eligible for TikTok" (likely tied to an older account). **Do not retry with a different birthday** or other details; that risks a ban. Revisit only via TikTok's official feedback route if ever needed. |
| GitHub | account creation being retried (Dec 31, 2026) | Preferred automation host (free, no card). Earlier sign-up was blocked by DataDome. Once the account exists, the repo will be pushed as a **public** repo: https://github.com/clutchclipsgaming/autoclip . |
| GitLab | account exists, not usable | Identity verification demanded a credit card -> **skipped** (rule 3). |
| ntfy.sh | topic not created yet | Free phone notifications; topic name goes in CI secret `NTFY_TOPIC`. |
| Phone verification | vault entry "India number" | Never the owner's personal phone. |

---

## 4. Branding

Files in `branding/`:

| File | What |
|---|---|
| `branding/logo.png` | 800x800 avatar: "CC" in a neon crosshair on dark background. Use for YouTube profile picture and Instagram profile picture. |
| `branding/banner.png` | 2560x1440 YouTube banner; text sits in the central 1546x423 safe area visible on all devices. |
| `branding/make.py` | Regenerates both images (needs Pillow and the Russo One + Anton fonts). |
| `branding/branding.yaml` | Channel description, channel keywords and the Instagram bio text. |

**Apply on YouTube**
- Description, keywords and banner: `python scripts/set_branding.py` (same OAuth credentials as the
  uploader; add `--dry-run` to preview). Idempotent: it only changes what differs, and uploads the banner
  only if this exact banner file has not been applied before (`state/branding.json`). It refuses to touch
  any channel other than UCtjwzaBO1A0p4OHulGyU9-A. On GitHub: Actions > autoclip > Run workflow > task =
  **branding**.
- Requires a refresh token with the `youtube.force-ssl` scope (`get_refresh_token.py` requests it).
- **The avatar cannot be set through the YouTube Data API.** Set `branding/logo.png` in YouTube Studio >
  Customisation > Profile > Picture (or in the YouTube mobile app).

**Apply on Instagram** (no API for profile edits): Edit profile > change photo to `branding/logo.png`,
paste the bio from `branding/branding.yaml`, name "Clutch Clips Gaming".

**Checklist for a finished brand look**
- [ ] YouTube avatar = logo
- [ ] YouTube banner = banner
- [ ] YouTube description + keywords set
- [ ] Instagram profile picture = logo, bio set
- [ ] Channel handle, name and links contain only the brand name

---

## 5. Content strategy

**Sources**
- Twitch clips and VODs of streamers who allow clipping: currently **Lacy** (twitch.tv/lacy) and
  **YourRAGE** (twitch.tv/yourragegaming). Both have active Content Rewards campaigns.
- Campaign asset kits (Tyr, TrollHeim) from the Google Drive folders in section 6.
- Fallback when Drive refuses downloads: official Steam trailers / press kit material of the game.
- Do not download from YouTube with account cookies to get around bot checks.

**What makes a clip work**
- Start on the moment: the first 1-2 seconds must show the reaction, fail or punchline. No intros.
- A clear hook text on screen for the first ~2 s (max ~8 words, uppercase).
- Big burned-in captions (2-3 words at a time) so it works with sound off.
- The streamer's face visible and large (face-tracked 9:16 crop). For YourRAGE the face must fill the frame.
- Length **12-50 s**, split into the 12-20, 20-35 and 35-50 s buckets below. TrollHeim: 8-29 s.
- One idea per clip; end right after the payoff so it loops.

**Titles**
- Format: `<Streamer>: <what happens> #shorts`, max ~70 characters, e.g.
  "Lacy Begged Jynxzi for Help and Got Declined #shorts".
- Name the streamer (campaigns require the name), describe the moment, no clickbait lies, no ALL CAPS spam.
- The autopilot rotates four title templates built from Twitch clip titles and the transcript; weak
  Twitch titles ("lmao", "wwwww") fall back to a transcript phrase. Review and improve titles when possible.

**Description template (streamer clips)**
```
<One-line summary of the moment>.

Credit: @<Streamer> on Twitch
Source clip: <source URL>

Follow Clutch Clips Gaming for daily gaming clips.

#shorts #<Streamer> #gaming #twitchclips
```
Add campaign hashtags when submitting (e.g. #Lacy, #YourRAGE). Campaign clips that are ads use #ad.

**Hashtags:** 3-5 relevant ones. Always the streamer tag; add the game if clear (#gta6 etc.).

**Posting times (target US/UK evenings)**
| UTC | JST | US Eastern | UK |
|---|---|---|---|
| 00:00 | 09:00 | 7 PM (previous day) | midnight |
| 02:00 | 11:00 | 9 PM (previous day) | 2 AM |
The autopilot schedule posts at these times. The manual daily run posts around 08:30 JST.

**Volume:** about **3 YouTube Shorts per day** (autopilot default 3 per run, hard cap 6 per UTC day;
YouTube API quota allows ~6 uploads/day). Instagram: **max 1-2 reels/day until Jan 7, 2027**, then up to
the same pace as YouTube if the account is healthy.

### Style variety, streamer mix and learning (required since Jan 1, 2027)
Clips must **not** all share one style. The goal is to raise performance over time by repeating what earns
views while continuing to test alternatives. Early data reported by the owner on Jan 1, 2027: the best clip
(409 views) was a Lacy face-cam clip with his face filling the frame, a two-line yellow all-caps curiosity
hook at the top ("HE BEGGED FOR HELP... / NOBODY ANSWERED") and small white word captions lower down.
Game-trailer clips had 0 views. Prefer streamer face-cam moments; treat game-trailer clips as secondary.
These early numbers are a starting signal, not proof.

Each autopilot upload combines one value from each group:
| Feature | Variants |
|---|---|
| `hook_type` | curiosity/story (`curiosity`), `question`, funniest-line `quote`, `wait_for_it`, stakes/numbers (`stakes`) |
| `hook_style` | `top_yellow`, `white_box`, `red_accent`, `mid_frame_pop` |
| `caption_style` | `word_pop`, `two_line_subtitle`, `keyword_highlight` |
| `length` | `12-20`, `20-35`, `35-50` seconds, chosen only from buckets the source can fill |
| `title_template` | `streamer_prefix`, `streamer_suffix`, `streamer_question`, `streamer_reaction` |
| `tag_set` | `streamer_focus`, `gaming_general`, `funny_moments`, `shorts_discovery` |

Hooks are generated locally from the transcript with simple rules; no paid API is used. Every title and
description still includes the streamer's name, and every title includes `#shorts`; descriptions retain
`#shorts` and the streamer's required hashtag. Always keep the creator credit. Campaign-specific rules
override style choices: Lacy and YourRAGE clips have no logos, YourRAGE must fill the frame, Tyr keeps its
logo and end card, and TrollHeim keeps 8-29 s, Classic 2 font and a campaign sound.

A combo is the combination of hook type, hook style, caption style and length. Within a run, combos are
not repeated and exploration also rotates individual features. No combo may take more than about 30% of
the last 20 styled uploads (6 of 20), and the same limit is applied proportionally to shorter histories.

**Streamer mix:** Lacy is the majority (base weight 70%), followed by yourragegaming (30%). The mix adjusts
toward streamers with higher average views per day; Lacy keeps a minimum configured share of 55%. Add a
streamer by adding an entry under `streamers:` in `config.yaml`:
```yaml
  - login: twitch_login
    display: "Display Name"
    tags: ["display name"]
    weight: 0.20
```
Only add streamers who allow clipping. Set `enabled: false` to pause a streamer. Set `min_share: 0` to
remove a minimum share.

**Quality checks:** Configured under `quality:` in `config.yaml`; they also apply to dry runs and
`--legacy-style`.
- Captions: the renderer hides any caption band already burned into the original stream, then burns one
  styled caption track. Lacy and YourRAGE have known bottom-center bands in `source_caption_bands`
  (normalized x, y, width, height). Other streamers' bands are detected automatically.
- Faces: at least 70% of sampled frames must show a face, and the face box should cover at least 12% of
  the rendered frame. If the normal crop fails, the renderer zooms into a consistent facecam region.
  If that also fails, the clip is dropped and the next candidate is tried.
  Faces are detected with the bundled YuNet model (`assets/face_detection_yunet_2023mar.onnx`, MIT license),
  with OpenCV Haar cascades as a fallback. The opening of each clip must also show a face.
- Transcription: ffmpeg extracts 16 kHz audio, and faster-whisper runs in float32 because int8 missed
  speech in mixed game audio. The first pass uses a relaxed VAD threshold. If too little speech is
  returned, a second pass retries normalized audio without VAD.
- Hooks and titles: ungrammatical text, fragments and text based on fewer than 20 reliable words are
  replaced with vetted templates for the clip's mood (`autoclip/hooks.py`).
- Before upload: QA samples the rendered video and rejects black frames, missing, silent or short audio,
  overlapping text, and inadequate face framing. Failed clips are not uploaded. The QA report is stored
  in the output JSON.

**Language:** English titles, captions and descriptions only (campaigns reject Japanese captions).

---

## 6. Campaign rules (Content Rewards)

General submission flow: post the clip -> open the campaign page -> **Submit clip** -> paste the post
link. There is no API, so submission is done by whoever operates the account (the assistant/operator),
**within 30 minutes of posting** where the campaign requires it. Keep a note of each submission in
`state/uploads.jsonl` (`submitted_to_campaign`) or the daily log.

### Lacy $30,000 Pool (Reach)
- Page: https://contentrewards.com/c/campaigns/9994e5a7-0b76-4ff9-92ee-3d86a9640abf
- Pool split by views; closes **Jan 21, 2027**. Top 15 share a $5K bonus.
- Each clip needs **500 views** to count; **1.5M total approved views** across participants are needed
  before the pool is shared.
- Caption must include **#Lacy and Lacy's name**. **Lacy must be the primary focus** of the whole clip.
- **No logos** (watermarks of other pages). **No Japanese captions.**
- At least **50% of the audience in native-English countries** (US, CA, UK, AU, NZ).
- **Submit within 30 minutes of posting.**
- No clips putting Lacy in a negative light, no botted views, reposts or collab posts.

### YourRAGE $10,000 Pool
- Page: https://contentrewards.com/c/campaigns/0649d617-c731-43ea-a825-5860c7e2b59f
- Pool split by views; a creator needs **250,000 views** across approved clips to share; paid after **Jan 22, 2027**.
- **YourRAGE must fill the frame**: no gameplay-only clips, no split screen with gameplay, satisfying
  clips or other footage beside him.
- Caption must use **#YourRAGE**. No logos. No Japanese captions. 50%+ native-English audience.
- Submit within 30 minutes of posting. Keep the account public for the whole campaign.
- Source only from YourRAGE's streams, social posts or official platforms.

### Tyr ($2 per 1K views)
- Page: https://contentrewards.com/c/campaigns/206c3009-e2eb-4e9f-bfc8-9270efdd382c
- Assets: https://drive.google.com/drive/folders/1I5aSSK5P-iV-Cy4rwFTk2WkqGyUg5sVU
- **Tyr logo visible throughout** the clip. End with **"Check out Tyr on Steam"**.
- Steam link in the description: https://store.steampowered.com/app/2445260/Tyr/
- Engagement rate at least 0.8%; at least 40% Tier-1 audience. YouTube: minimum payout $4, max $250.
- **Keep posts up for 30 days.**
- The campaign's suggested second-account comment tactic is **skipped** (fake engagement).
- Draft clips exist (built from screenshots because Drive refused the B-roll download); rebuild from
  B-roll when the download works.

### TrollHeim: Gnomes ($2 per 1K Tier-1 views)
- Page: https://contentrewards.com/c/campaigns/8d3ea365-38c8-4aec-aa03-cd1f97a3fad3
- Footage: https://drive.google.com/drive/folders/1EwkbPmq9FpW3jbVP50vZKib30IC819uD (round 2);
  round 1: https://drive.google.com/drive/folders/17YlwXtf2fh4P62wA5okzqIcFVAoqmN1I
- Rules doc: https://docs.google.com/document/d/1uJEZdE07wd1QKXJalEcpOFXinlUYnm08EU-wWxI6_AA
- Clips **8-29 s**, vertical 9:16, real gameplay, new edits (no reposts of round 1 clips).
- **Never show the developer menu, pause menu or loading screens**, not even one frame.
- **Game audio off**, use one of the **campaign sounds**. No AI voice.
- All on-screen text in **TikTok's Classic 2 font**, white with black outline, near the top, English.
- First 3 seconds show something big; use one of the 5 templates in the rules doc.
- Minimum 2,000 valid views to be paid; engagement >= 0.8%; 40%+ views from US/CA/AU/UK (Instagram).
- **Instagram reels need an insights screen recording** (username, views, likes, comments, country
  breakdown) uploaded to https://docs.google.com/forms/d/e/1FAIpQLSdDqPEjMMxlu9IsIIelU6Y0TTfpAg73gknzIdjCcoRi8dEDNw/viewform
  - one form per reel. No form, no payout.

### FC Sim 27 - SKIPPED
Needs iPhone gameplay plus the creator's own voice/face and US/UK creators. Does not fit a faceless channel.

### Finding more campaigns
Weekly: browse Content Rewards (https://contentrewards.com), Whop clipping communities and similar
clipping platforms. Join only campaigns that: allow faceless clips, pay per view or have reachable
thresholds, need no card or payment, and do not require fake engagement. Add each joined campaign here
with its rules and link, and add streamer-based ones to `autoclip/campaigns.py` so notifications mention them.

---

### Automatic submission reminder emails
The autopilot saves each upload to `state/uploads.jsonl` with `video_id`, `url`, `uploaded_at` (UTC),
`streamer`, `run_id` and `campaign` (name, URL and end date, or `null` if no campaign is active).
It guarantees the required Lacy and YourRAGE hashtags and names in descriptions. After the whole run
finishes uploading, GitHub Actions immediately pushes the combined state, before failure notifications
and artifact uploads.

The Apps Script `submitAlerts` runs every 5 minutes and checks that public file. It sends **one email per
upload run** to clipitup2655@gmail.com for qualifying clips less than 30 minutes old, remembering sent
clips in the Script Property `SUBMIT_ALERTED`. The email starts with the video links, followed by a big
button. That button opens `docs/submit.html` on GitHub Pages (`main`, `/docs`); its button copies the
video links and opens Content Rewards. Clips for the same campaign share one button, because Content
Rewards accepts multiple links together. Different campaigns have separate buttons in the same email.
The owner then taps **Submit clip**, long-presses **Paste**, ticks the requirements checkbox and taps
**Submit clip**. Never automate the Content Rewards website.

To enable alerts, replace the Apps Script with `apps-script/Code.gs`, save it, and run
**installSubmitTrigger** once (not `setup`). Rerunning it does not create duplicate triggers.
`stopReporting` removes this trigger along with the reporting triggers. The daily email lists qualifying
clips as not marked submitted only while their 30-minute window is still open. It cannot see submissions
made on Content Rewards; ignore the reminder if you already submitted.

## 7. Daily operating checklist

1. Check notifications (ntfy) and the CI run history: did the scheduled runs post? Any failures?
2. Check `state/log.md` / `state/uploads.jsonl` for clips posted since yesterday.
3. For each new Lacy / YourRAGE post: check it meets the campaign rules (section 6) and **submit it on
   Content Rewards within 30 minutes** of posting. Mark it submitted in the log.
4. Make sure about 3 Shorts went out today on YouTube. If automation is not live yet, post manually
   (the manual pipeline is described in section 10).
5. Instagram: at most 1-2 reels/day in the first week. If a web upload hangs on "Sharing", do not
   re-upload; check the profile ~40 minutes later.
6. Campaign footage: if Tyr/TrollHeim drafts are waiting, retry the Drive downloads; otherwise use
   Steam trailers/press kit where the rules allow.
7. Check for copyright claims, community-guideline warnings or removed videos in YouTube Studio and
   Instagram. If a strike appears, stop posting that source and review.
8. Check the Content Rewards earnings page for approvals, rejections and balance.
9. Update the daily log and section 16 if anything changed.

## 8. Weekly checklist

1. **Analytics review** (YouTube Studio > Analytics, Instagram insights): views, average view duration /
   viewed vs swiped away, subscribers gained, audience countries (campaigns need 40-50%+ Tier-1 /
   native-English audience).
   Check `state/style_stats.json` too (or run `python -m autoclip.learning`).
2. **Drop formats that underperform** (e.g. a streamer, layout, hook style or length) and make more of
   what works. Record the decision in the log.
3. Review titles: replace weak autopilot titles on posted videos if needed.
4. **Find new campaigns** (Content Rewards, Whop, other clipping platforms) and add them to section 6.
5. Check campaign deadlines (Lacy closes Jan 21, 2027; YourRAGE paid after Jan 22, 2027) and keep
   campaign posts up for the required time (Tyr: 30 days).
6. Check progress toward monetization milestones (section 11).
7. Check automation health: CI minutes used, scheduled runs still enabled, token still valid.
8. Refresh the Instagram long-lived token before 60 days if Instagram automation is enabled.

---

## 9. Automation setup, step by step

The autopilot runs on a free CI host on a timer, with no computer of the owner involved. **Nothing here
needs a credit card.** The owner only approves sign-ins/authorizations on his phone.

### 9.1 Host: GitHub Actions (preferred)
1. Create a free GitHub account signed in with the Google account clipitup2655@gmail.com (brand name
   only). If sign-up shows "Access is temporarily restricted" (DataDome), retry later.
2. Create a repository named **autoclip**. Public repos get unlimited free Actions minutes; private repos
   get 2,000 min/month (a run takes ~3-5 min). Instagram automation needs a **public** repo.
3. Push this folder to the repository (`git remote add origin ...; git push -u origin main`).
4. Settings > Actions > General > Workflow permissions: **Read and write permissions**.
5. After adding secrets (9.3), the workflow runs at **00:00 and 02:00 UTC** (09:00 and 11:00 JST).
   Start it by hand from the Actions tab: "Run workflow" (uploads count, dry run, task = clips/branding).

GitLab CI is an alternative (`.gitlab-ci.yml`), but GitLab's verification demanded a credit card, so it
is skipped unless that changes without a card.

### 9.2 Google Cloud + YouTube API credentials
1. https://console.cloud.google.com/ -> create a project with a neutral name (e.g. "clutch-clips").
2. APIs & Services > Library > enable **YouTube Data API v3**.
3. OAuth consent screen (Google Auth Platform): User type **External**; app name e.g. "Clutch Clips
   Uploader"; add the channel's Google account as a test user if asked; **Publish to Production**
   (in "Testing", refresh tokens expire after 7 days). An "unverified app" warning is expected: Advanced > continue.
4. Credentials > Create credentials > OAuth client ID > **Desktop app**. Save the client ID and secret
   as CI secrets (never commit them).
5. Mint the refresh token where a browser can approve:
   ```
   pip install -r requirements.txt
   python get_refresh_token.py --client-secrets client_secret.json      # or --client-id ... --client-secret ...
   python get_refresh_token.py --client-secrets client_secret.json --manual   # if the browser is on another machine
   ```
   Sign in with the Google account and **choose the Clutch Clips Gaming brand channel** when asked.
   The script prints `YT_REFRESH_TOKEN=...` and the channel it belongs to; confirm it says Clutch Clips
   Gaming (UCtjwzaBO1A0p4OHulGyU9-A). The token includes the `youtube.force-ssl` scope needed by
   `scripts/set_branding.py`.
6. **YouTube API audit:** videos uploaded through the API by a Google Cloud project that has not passed
   YouTube's API compliance audit are **locked to private**, even if public was requested. Submit the free
   audit form: https://support.google.com/youtube/contact/yt_api_form . Until it passes, the autopilot
   detects private uploads, logs the privacy and sends a high-priority notification; such videos can be
   switched to public in YouTube Studio. Meanwhile, manual/browser posting publishes publicly.

### 9.3 CI secrets (GitHub: Settings > Secrets and variables > Actions)
| Name | Required | What |
|---|---|---|
| `YT_CLIENT_ID` | yes | OAuth desktop client ID |
| `YT_CLIENT_SECRET` | yes | OAuth desktop client secret |
| `YT_REFRESH_TOKEN` | yes | from get_refresh_token.py |
| `NTFY_TOPIC` | recommended | ntfy.sh topic for phone notifications |
| `YT_EXPECTED_CHANNEL_ID` (variable) | recommended | UCtjwzaBO1A0p4OHulGyU9-A; refuses to upload to another channel |
| `IG_USER_ID`, `IG_ACCESS_TOKEN` | no | Instagram Reels via Graph API (also `instagram.enabled: true`) |
| `GL_PUSH_TOKEN` | GitLab only | project access token to commit state back |

### 9.4 Phone notifications and approvals (ntfy)
1. Pick a long random topic name (topics are readable by anyone who knows the name).
2. Owner: install the free **ntfy** app (Android/iOS) and subscribe to that topic, or open
   https://ntfy.sh/<topic> in the phone browser.
3. Store the topic as `NTFY_TOPIC`.
4. What arrives: one notification **per upload** with the title, the video link (tap to open) and which
   campaign it may qualify for, plus the 30-minute submission reminder; a run summary; warnings when an
   upload stayed private; failure/crash messages; branding changes.
5. Approvals that need the owner (e.g. a Google sign-in prompt) are sent to the owner to tap. Email
   verification codes can be read from the connected Gmail by the assistant/operator.

### 9.5 First test
- Run the workflow manually with **dry_run = true**: it renders clips without uploading.
- Then run normally and check the uploaded videos are **public** (see audit note above).
- Apply branding: Run workflow > task = **branding** (optionally with dry_run to preview).

### 9.6 Keeping it running without the assistant
- Scheduled runs continue on GitHub even when no assistant is active.
- GitHub disables scheduled workflows in public repos after 60 days without repository activity; the
  state commits count as activity.
- Content Rewards submission cannot be automated (no API). If nobody submits, clips still grow the
  channel toward YouTube monetization, but campaign payouts for those clips are missed.

### 9.7 Learning from views
1. At the start of every run, the autopilot reads automated uploads (`state/uploads.jsonl`) and manual
   posts (`state/posted.json`) and fetches view counts with YouTube Data API `videos.list`
   (`part=statistics,status`, up to 50 videos per request).
2. It normalises views by age: `views / max(age in hours, 12) * 24`, i.e. approximate views per day.
   Private/unlisted videos and videos younger than 3 hours are excluded. Each feature value gets a
   smoothed average score. Manual posts without style annotations still count toward streamer performance.
   The best early Lacy clip (`oaIgMgQJz-0`) has its known curiosity hook, yellow top hook and length
   annotated in `autoclip/learning.py`; its current views are fetched like every other video.
3. With no measured history, combos are chosen uniformly at random. Otherwise about **70%** of clips
   exploit the better-performing features and about **30%** explore other combinations, respecting the
   30% combo cap.
4. Results are saved to `state/style_stats.json`. Each new upload records its `style` (including title
   template, tag set and selection mode), hook, tags and duration in `state/uploads.jsonl`. GitHub Actions
   and GitLab CI already commit the whole `state/` directory back, so no extra commit step is needed.
5. If the statistics request fails, the run uses the last saved statistics and continues. Dry runs never
   write to `state/`; they save statistics nowhere persistent and create per-clip and combined contact
   sheets in the output directory.

Manual commands:
```
python -m autoclip.learning                 # show saved feature scores, streamer scores and weights
python -m autoclip.learning --refresh       # fetch views now and save state/style_stats.json (needs credentials)
python -m autoclip.run --dry-run --limit 3 --out out/style-dryrun
python -m unittest tests.test_styles        # offline tests with a mocked API
```
For manually posted clips, record the style to let the learning loop use it: add a `style` object to that
clip's entry in `state/posted.json` or append a line to `state/uploads.jsonl` with `posted_at`, `streamer`,
`youtube` and `style`. Only include style fields that are known.
Settings are under `styles:` in `config.yaml`. `styles.enabled: false`, or running with `--legacy-style`,
restores the original single style. Existing CLI arguments and direct renderer calls remain compatible.
Do not reset `state/style_stats.json` unless you intentionally want to restart learning.

---

## 10. Repository map and how the code works

```
RUNBOOK.md                  this file (source of truth)
README.md                   autopilot quick start, points here
config.yaml                 streamers, durations, uploads per run/day, render and metadata settings
assets/blocklist.txt        content filter (slurs, sexual terms, gambling)
fonts/Anton-Regular.ttf     caption font
branding/                   logo.png, banner.png, make.py, branding.yaml
scripts/set_branding.py     sets channel description, keywords, banner via YouTube API (idempotent)
autoclip/run.py             main entry: python -m autoclip.run [--dry-run] [--limit N]
autoclip/source.py          Twitch clip listing + download (yt-dlp)
autoclip/edit.py            transcription (faster-whisper), face tracking, rendering
autoclip/metadata.py        titles, hooks, descriptions, tags
autoclip/youtube.py         YouTube upload, channel check, privacy check
autoclip/instagram.py       optional Instagram Reels publishing (public GitHub repo only)
autoclip/campaigns.py       campaign registry + eligibility hints (python -m autoclip.campaigns --list)
autoclip/notify.py          ntfy.sh notifications
autoclip/uploadlog.py       state/uploads.jsonl writer
get_refresh_token.py        one-time helper to mint the YouTube refresh token
state/posted.json           used/skipped clips (committed back by CI)
                            add manual posts here too; see README.md, Recording clips posted outside the autopilot
state/log.md                table of posted clips (time UTC, streamer, title, links, campaign, privacy)
state/uploads.jsonl         one JSON record per upload, incl. campaign and submission flag
state/branding.json         record of applied branding (created by set_branding.py)
.github/workflows/autoclip.yml  GitHub Actions: scheduled clipping + manual branding job
.gitlab-ci.yml              GitLab CI equivalent (skipped: card requirement)
```

A run: list top Twitch clips (last 7 days and 24 h) -> skip used/rejected, out-of-range duration and
blocklisted titles -> download -> transcribe -> skip blocklisted or speechless clips -> render 1080x1920
with face-tracked crop, one caption track, hook and "@Streamer" credit -> automated QA -> upload to
YouTube -> check privacy -> log -> notify per upload -> end-of-run summary. State is saved after every
upload so a crash cannot double-post.

Local commands:
```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # needs ffmpeg installed
python -m autoclip.run --dry-run --limit 1 --out out/dryrun
python scripts/set_branding.py --dry-run
```

Manual pipeline used before the autopilot (kept outside this repo on the assistant's computer, in
`/workspace/clipping/pipeline`): `fetch_twitch_range.py` (download a VOD time range),
`loudness_peaks.py` (find loud moments), `transcribe.py`, `make_short.py` (render with hook, credit,
captions; layouts crop/fit/stack), `make_tyr.py` and `make_troll.py` (campaign clips). If that folder is
not available, the autopilot code covers the same steps.

---

## 11. Monetization milestones and payouts

**YouTube Partner Program**
- Fan-funding tier: 500 subscribers + 3 public uploads in the last 90 days + 3 million valid public
  Shorts views in the last 90 days (or 3,000 public watch hours on long videos in 12 months).
- Ad revenue tier: **1,000 subscribers + 10 million valid public Shorts views in the last 90 days**
  (or 1,000 subs + 4,000 watch hours in 12 months). Shorts ad revenue is shared from the Creator Pool.
- Apply in YouTube Studio > Earn. Reused-content policy: clips must be transformed (captions, edits,
  commentary/hook); unedited reuploads get rejected.
- Channel must follow monetization policies and have 2-step verification on the Google account.

**AdSense (YouTube payouts)**
- Created during YPP signup. Needs the owner's legal details and payout address; the owner resides in
  **Japan**, so the AdSense account country is Japan. Use the brand where a public name is shown; legal
  details are private to AdSense.
- Google sends a PIN by post to verify the address; payouts go to the owner's one bank account once the
  payment threshold is reached. The owner completes identity/bank steps through approvals; never put
  these details in the repo.

**Content Rewards payouts**
- Approved campaign earnings collect on https://contentrewards.com/c/earnings.
- Withdraw is disabled until there is a balance; a payout method must be added (bank, PayPal or wallet;
  payouts are processed by Whop). Choose the one method that leads to the owner's one withdrawal place.
- Adding a payout method is an owner approval step; never use a credit card.

**Tax:** the owner resides in Japan; income may need to be declared in Japan. Keep records of payouts
(Content Rewards earnings history, AdSense payments). YouTube may ask for US tax info (W-8BEN) in AdSense.

---

## 12. Troubleshooting

| Problem | What to do |
|---|---|
| Google Drive download says "Quota exceeded" / "Too many users have downloaded" (Tyr B-roll, TrollHeim round 2) | Wait ~24 h and retry. Fallback: official Steam trailers / press kit material if the campaign rules allow. Don't post drafts that break footage rules. |
| Instagram web upload hangs on "Sharing" | It usually appears up to ~40 min later. Do **not** upload again (duplicates). Check the profile later. Mind the 30-min campaign submission window. |
| GitHub sign-up: "Access is temporarily restricted" (403, DataDome) | Temporary block. Retry later; don't try to evade it. |
| GitLab asks for credit card verification | Skip GitLab (rule: no credit card). Use GitHub. |
| API uploads come out **private** | Google Cloud project not audited. Submit the YouTube API audit form; until then switch to public in YouTube Studio. The autopilot warns in ntfy and logs privacy. |
| Refresh token stops working after 7 days | OAuth consent screen still in "Testing". Publish to Production and mint a new token. |
| "insufficient authentication scopes" / 403 from set_branding.py | Token lacks youtube.force-ssl. Re-run get_refresh_token.py and update the secret. |
| Upload refused: token belongs to another channel | The wrong channel was chosen during authorization. Mint the token again and pick Clutch Clips Gaming. |
| quotaExceeded from YouTube | Daily quota (10,000 units, 1,600 per upload) used up; it resets at midnight Pacific (17:00 JST). |
| Scheduled workflow stopped | Check Actions tab; re-enable. Public repos disable schedules after 60 days of inactivity. |
| yt-dlp fails to list/download Twitch clips | Update yt-dlp (`pip install -U yt-dlp`); retry next run. |
| Weak/garbled titles from autopilot | Twitch clip titles are viewer-made. Edit the title in YouTube Studio, or improve `autoclip/metadata.py`. |
| TikTok says not eligible | Leave TikTok on hold. Do not retry with different details. |
| Low views on a new channel | Normal at first. Keep posting consistently; review weekly. |

---

## 13. What NOT to do

- Do NOT put the owner's real name anywhere public or in this repo.
- Do NOT use the owner's personal phone number; use the vault entry "India number" if verification is needed.
- Do NOT enter a credit card anywhere, even for "verification only". Skip such services.
- Do NOT reupload full streams/videos or unedited clips; always transform and credit the creator.
- Do NOT buy views, likes, followers or comments; no bots, no engagement pods.
- Do NOT use second accounts to comment, like or boost posts.
- Do NOT mislead viewers with false titles or claims, and do NOT post clips that push false negative
  stories about a streamer.
- Do NOT retry TikTok sign-up with a different birthday or identity details.
- Do NOT use account cookies to bypass YouTube download bot checks.
- Do NOT post more than 1-2 Instagram reels/day in the first week, and do NOT re-upload when Instagram hangs.
- Do NOT delete or privatize campaign posts before the required period (Tyr: 30 days) or during review.
- Do NOT submit a campaign clip that breaks its rules (logos on Lacy/YourRAGE clips, gameplay-only
  YourRAGE clips, Japanese captions, missing Tyr logo/end card, TrollHeim dev/pause/loading screens).
- Do NOT commit secrets, tokens or client secret JSON files to the repository.
- Do NOT sign up for paid tools or trials that ask for payment details.
- Do NOT spread earnings across different payout accounts.

---

## 14. Owner interaction model (approvals only)

- The owner wants everything done for him and only taps approvals on his phone.
- When a sign-in, consent screen or approval is needed, send it to the owner to approve; read email
  verification codes from the connected Gmail where possible.
- Notifications go to the owner's phone through ntfy, which works independently of any assistant.
- Never ask the owner to do manual setup work that an operator or automation can do.

---

## 15. Handover checklist for a new operator

1. Read this file fully, especially sections 2 and 13.
2. Check section 16 for the current state.
3. Confirm access: Google account (vault), Instagram (vault), Content Rewards.
4. Confirm branding is applied (section 4 checklist).
5. If automation is not live: do section 9 (GitHub host, Google Cloud, secrets, audit form, ntfy).
6. Run the daily checklist (section 7) and weekly checklist (section 8).
7. Keep section 16 and the logs updated.

---

## 16. Status: done vs pending (as of Dec 31, 2026)

**Done**
- YouTube channel Clutch Clips Gaming (@ClutchClipsGaming1) created.
- Instagram @clutchclipsgaming1 created and converted to a Creator account.
- Content Rewards profile created (clipit-ujxg); YouTube and Instagram connected; campaigns joined:
  Lacy pool, YourRAGE pool, Tyr, TrollHeim: Gnomes. FC Sim 27 skipped.
- Posted on YouTube:
  - Lacy/Jynxzi clip: https://youtube.com/shorts/oaIgMgQJz-0 (submitted to Lacy pool, pending)
  - GTA 6 dog / YourRAGE clip: https://youtube.com/shorts/HZbjDCu-IOo (not campaign-eligible: gameplay-only)
  - Lacy "Evil Plan for Ron's 72-Hour Challenge": https://youtube.com/shorts/n-2Nb8e57FU (submitted to Lacy pool)
- Posted on Instagram:
  - https://www.instagram.com/reel/DhmQvqUhtS0/ (submitted to Lacy pool, pending)
  - https://www.instagram.com/clutchclipsgaming1/reel/DhmR0GCP5eA/ (GTA 6 dog clip; not campaign-eligible)
  - Lacy "Evil Plan" reel: share hung on "Sharing" at posting time; check whether it appeared. Not submitted from IG.
- Autopilot code written and dry-run tested (3 clips rendered locally).
- **Branding applied on Dec 31, 2026 at about 14:00 JST.** YouTube Studio shows the logo, banner and channel description; the Instagram profile photo is the logo. Before running `scripts/set_branding.py`, run it with `--dry-run`, because it would replace the live description and banner with the versions in this repo.
- Runbook written; branding script, per-upload notifications and upload log added.
- `QWEN_HANDOFF.md` prepared: a standalone prompt for using Qwen Chat as editor and backup operator.

**Pending**
- **GitHub:** signup from the assistant's computer was blocked by DataDome; the owner was asked on Dec 31, 2026 to create the account on his phone. Once a GitHub account exists, the repo will be pushed as a **public** repo, for free unlimited Actions minutes and so other agents can read it. Then replace `<pending>` in https://github.com/clutchclipsgaming/autoclip here and in `QWEN_HANDOFF.md`, and add CI secrets. Never commit secrets: the repo will be public.
- YouTube API: Google Cloud project `clutch-clips-autoclip` exists, YouTube Data API v3 is enabled, and the OAuth Desktop client JSON is saved in the ignored `secrets/` folder. On Dec 31, 2026 at about 14:24 JST, publishing the OAuth app to Production was unavailable until the branding has a homepage, privacy policy and authorized domain. Still needed: publish to Production (testing-mode refresh tokens expire after 7 days) and mint the refresh token.
- YouTube API audit form (otherwise API uploads stay private).
- ntfy topic + owner subscribes on phone.
- Tyr clips: two unposted Tyr clips made from the official Steam trailer are ready in `/workspace/clipping/batch-03/` (caption and titles in `metadata.md`). Use these instead of the older screenshot drafts. Check live campaign status before posting and submit each post to the Tyr campaign right away.
- TrollHeim clips: waiting for Drive footage downloads (quota exceeded); drafts exist but are not fully compliant.
- YourRAGE pool: nothing submitted yet; needs clips where YourRAGE fills the frame.
- Content Rewards payout method: add when there is a balance (owner approval; no card).
- Instagram automation (optional): needs public GitHub repo + Graph API token.
- TikTok: on hold.
- Daily manual posting run scheduled from Jan 1, 2027 ~08:30 JST; results review on Jan 5, 2027.
- Monetization: grow to YPP thresholds (section 11).

---

## 17. Weekly long-form compilation (added Jan 1, 2027)

Long videos earn much more per view than Shorts, and videos of 8+ minutes can carry mid-roll ads.

- **When:** GitHub Actions, Sundays 03:00 UTC (12:00 JST), in its own `compilation` job. The daily Shorts runs
  (00:00 and 02:00 UTC, 2 Shorts each) are unchanged. Manual run: Actions > autoclip > Run workflow > task = compilation
  (tick `dry_run` to render without uploading). Local: `python -m autoclip.compilation --dry-run --out out/compilation`.
- **Clips:** the last 7 days of Twitch clips from Lacy (about 70%) and YourRAGE. Clips we posted as Shorts are ranked by
  our own Shorts views first (Shorts under 24 h old are ignored), the rest by Twitch views; clips used in an earlier compilation go last. Blocklisted,
  speechless, face-poor and duplicate clips (same transcript as a posted Short or another chosen clip) are skipped.
  About 15 clips are chosen, and up to 18 if needed to fill 8-12 minutes.
- **Video:** 1920x1080, branded intro card with the logo, a countdown from #N to #1 with a rank card and a short
  context caption per clip, burned-in speech captions (source captions masked), fades between parts, and a subscribe
  outro. Audio is loudness-normalised to -14 LUFS (two-pass).
- **Upload:** title rotates weekly, description has chapters, streamer credits with Twitch links and #Lacy / #YourRAGE,
  Gaming category, public, not made for kids. A 1280x720 thumbnail is generated; setting it needs a phone-verified
  channel, so if YouTube refuses, the run logs it and continues.
- **Checks:** the finished video must be 1920x1080, 8-12 minutes, have audible audio and not be black, or it is not uploaded.
- **Log:** one line in `state/uploads.jsonl` with `"type": "long"`, the watch URL and the clip slugs. `campaign` is a plain
  label, so the submission-alert email ignores it, and the style learning loop skips `type: long` records.
  A second compilation in the same ISO week is skipped automatically.
- **Quota:** one upload is about 1,600 units plus 50 for the thumbnail. Sunday uses about 6,400 (Shorts) + 1,650 = 8,050
  of the 10,000 daily units.

---

## 18. Creator-level automation (added Jan 1, 2027)

Code: `autoclip/creator.py`. Everything here is free and best-effort: a failure is logged and never fails an upload.

- **Channel comment:** after each upload (Shorts and the weekly compilation) the channel posts one top-level comment
  with a varied call to action (subscribe or a question). The API cannot pin comments. The bot only comments on its own
  uploads and never replies to viewers. 50 quota units each.
- **Playlists:** "Lacy Best Moments", "YourRAGE Best Moments", "Weekly Top Moments" (compilations) and
  "<Streamer> Best Moments" for any new streamer. Created once if missing (ids cached in `state/playlists.json`),
  then each upload is added to its playlist. 50 units per add, 50 per new playlist.
- **Trend scout:** each Shorts run ranks other gaming streamers (Stable Ronaldo, Jynxzi, CaseOh, Kai Cenat, Adapt, Fanum)
  by Twitch clip views per hour over the last 24-48 h, and gives the top 2 about 15% of uploads as exploration.
  The share is taken from the non-Lacy part, so Lacy stays at or above 55%. Scout clips get no campaign tag.
  Within each streamer, rising clips (views per hour) are tried first. Results: `state/trends.json`.
- **Packaging learning:** the existing bandit already covers title templates and hook styles. Scores now use views at
  24 h (first measurement 24-36 h after posting) or at 72 h (first measurement 72-96 h), falling back to views per day.
- **Posting-time learning:** Shorts runs are scheduled at 00:00, 02:00, 06:00 and 10:00 UTC (09:00, 11:00, 15:00 and
  19:00 JST). Each upload records its `slot`. Once at least 3 of the 4 slots have 3+ measured Shorts, the 2 best slots
  are used; until then 00:00 and 02:00 UTC. A later slot catches up if fewer than 4 Shorts were posted that UTC day.
  Hard limit: 4 Shorts per UTC day. Manual runs ignore slot choice but keep the daily limit.
- **Quota budget:** `state/quota.json` tracks units used in the current quota day (midnight Pacific = 17:00 JST).
  Budget 9,000. Comments and playlist adds are skipped first; uploads stop only if an upload would pass the budget.
  On the quota day of the weekly compilation, 1,750 units are reserved for it.
- **Insights:** `state/insights.json` has a "What the bot learned this week" line, slot scores and promising scout
  streamers (future campaign ideas). The daily email does not read it yet.

---

## 19. Self-supervisor (added Jan 1, 2027)

Code: `autoclip/supervisor.py`. Runs daily at 12:30 UTC (21:30 JST) and as the last step of every Shorts and
compilation run. Manual: Actions > autoclip > Run workflow > task = supervisor (tick dry_run to only report).
Local: `python -m autoclip.supervisor --dry-run` writes `out/health.dry.json`.

It writes `state/health.json` (status ok / warning / action, plain-language lines, auto-fixes, action items with steps
and links) and `state/supervisor.json` (its decisions), committed with the state.

What it fixes by itself:
- Retries a failed run once when the cause looks temporary (network, timeout, Twitch/yt-dlp hiccup), at most once per slot.
- Sets a broken upload (rejected, failed or removed processing) to private and notes a replacement, which the normal
  daily schedule covers within the 4/day limit.
- Blocks a source clip that shows a claim or restriction; blocks a non-Lacy streamer after 2 such videos (`state/blocked.json`).
- After a quota error, limits Shorts to 2/day for 3 days, then returns to normal.
- Down-weights styles and posting slots that average about 0 views after 72 h.
- If Shorts from the last 3-7 days average under 3 views, limits volume to 2/day and favours the best historical style.
- If 40%+ of renders fail QA over 3 days, tightens the face threshold and skips the hook style that fails most.

What it asks the owner (shown in the daily email under Action required):
- YouTube token expired or revoked: uploads pause until a new refresh token is saved as YT_REFRESH_TOKEN.

Quota: about 1-3 YouTube units per check (video status reads), plus 50 units only if a broken video is set private.
The daily email shows "Autopilot health: ..." and the "What the bot learned this week" line from `state/insights.json`.

---

## 20. Email dashboard and feedback buttons (added Jan 1, 2027)

The daily email shows a dashboard (views today, views last 7 days with trend, subscribers, uploads this week, best video,
campaign money, autopilot health, progress to 500 subs / 3M Shorts views) and three buttons: Doing good, Not good, Stuck.
Each button opens the Apps Script web app with a secret token, which records the tap. The supervisor reads new taps on its
next run (GitHub secrets `FEEDBACK_URL`, `FEEDBACK_TOKEN`) and logs them in `state/feedback_log.jsonl`.

Feedback rules (owner feedback never loosens safety: volume caps, quota budget, blocklists, claim rules and the low-view
throttle stay fixed):
- At most one strategy change per 72 h. Extra taps inside that window are only logged ("already adjusting, results in X days").
- Doing good: exploit more (about 85/15) for 3 days.
- Not good ("work harder"): rotate one strategy at a time, each for 3 days: (1) only the fastest-rising top clips,
  (2) new packaging with a stronger hook, (3) bigger trend-scout share (up to 30%, Lacy stays at least 55%),
  (4) post across all 4 daily slots, 1 Short each (still max 4/day).
- Stuck: full self-check, clears expired temporary throttles, resets corrupt learning data, retries a failed run once,
  and reports in the email.
- The email shows "Your last feedback" and "Trying now ... Results checked around ...".

Setup: deploy Code.gs as a web app (execute as Me, access Anyone), run `feedbackSetup` once and read FEEDBACK_URL and
FEEDBACK_TOKEN from the execution log, then run `python scripts/set_feedback_secrets.py --url URL --token TOKEN`.
If the web app code changes later, use Deploy > Manage deployments > edit > New version so the URL stays the same.

## When campaigns end or stop paying (fallback)
- Never pause uploads; views and subs still build toward YPP.
- Lacy $30K pool closes 2027-01-21 (config `campaign_end`). After it, Lacy's 55% floor switches off automatically and learned weights decide; check https://contentrewards.com/c/campaigns and move creators to the best open per-view gaming campaigns.
- Creator controversy or campaign rule change (e.g. YouTube excluded): remove that creator from config.yaml immediately.
- No paying campaign: keep posting top-viewed creators; income is $0 until YPP.

## Playlist and render checks added Jan 2, 2027
- Playlist additions verify membership after a conflict and retry a limited number of times. The supervisor repairs missing playlist entries for recent public uploads while reserving quota for new uploads.
- Before uploading, QA rejects Shorts whose final 4+ seconds have no visible face, and Shorts showing source Settings menus or Twitch Suggested interface text (Tesseract OCR). Rejected clips are replaced by the next candidate.
