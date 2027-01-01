# Clutch Clips Gaming - free clip autopilot

> **Start with [RUNBOOK.md](RUNBOOK.md).** It is the single source of truth for the whole business:
> rules, accounts, branding, content strategy, campaign rules, daily/weekly checklists, automation setup,
> monetization, payouts, troubleshooting and current status. This README only covers the autopilot code.

Finds the most-viewed recent Twitch clips of streamers who allow clipping, turns them into vertical
1080x1920 Shorts (face-tracked crop or blurred-background fit, burned word-level captions, a hook line
for the first ~2 s, "@Streamer" credit), writes title/description/tags, uploads to YouTube, records what
was used, and sends a phone notification. Runs on a timer in GitHub Actions or GitLab CI with no human
or AI involvement. Everything used is free.

## How a run works
1. Lists top Twitch clips of the last 7 days (and 24 h) for each streamer in `config.yaml` with yt-dlp.
2. Skips clips already posted or rejected (kept in `state/posted.json`), clips outside 10-60 s
   (15-58 s preferred), and clips whose title contains a blocklisted word (`assets/blocklist.txt`:
   slurs, sexual terms, gambling words). Clips with descriptive titles are preferred over clips titled
   "a", "lmao", "wwwww", etc.
3. Downloads each candidate, transcribes it with faster-whisper (small.en, float32, CPU), and skips it if the
   transcript hits the blocklist or has almost no speech.
   It also skips a clip if its transcript substantially matches a previously posted clip of the same streamer.
4. Renders the Short with one caption track, hiding captions already burned into the source. A face must
   appear in at least 70% of sampled frames and occupy about 12% of the cropped frame; otherwise the
   renderer zooms into the facecam or drops the clip and tries the next candidate. Before uploading,
   automated QA rejects black frames, missing or silent audio, overlapping text and insufficient faces.
   Results are saved in each output JSON record. See RUNBOOK.md for the quality settings.
5. Uploads to YouTube (public, not made for kids, category Gaming), optionally publishes the same file as
   an Instagram Reel, marks the clip used, appends to `state/log.md`.
6. Sends one ntfy.sh notification per upload (title, video link, privacy warning if YouTube kept it
   private, and which Content Rewards campaign it may qualify for, with the 30-minute submission
   reminder), then a run summary, if `NTFY_TOPIC` is set. Every upload is also recorded in
   `state/log.md` and `state/uploads.jsonl`, which CI commits back.

State is saved after every upload, so a crash cannot cause the same clip to be posted twice.

### Recording clips posted outside the autopilot
After every manual post, add an entry to `state/posted.json` under `used` and push the change before
the next scheduled run. Use the Twitch clip slug as the key, or a unique key such as `manual-<YouTube ID>`
when the post came from a full stream recording. Set `status` to `posted`, `streamer` to the channel login,
`posted_at` to the UTC date or timestamp, and `transcript` to the spoken words, so other clips of the same
moment are also skipped. Include the YouTube and Instagram links and add the post to `state/log.md` too.
The three manually posted clips from December 31, 2026 are already recorded.
`uploads.max_per_day` (default 6) caps uploads per UTC day across all runs.

## Files
```
config.yaml                 streamers, durations, uploads per run, render and metadata settings
assets/blocklist.txt        content filter
fonts/Anton-Regular.ttf     caption font (SIL Open Font License)
autoclip/run.py             main entry point: python -m autoclip.run [--dry-run] [--limit N]
autoclip/source.py          Twitch clip listing + download
autoclip/edit.py            transcription, face tracking, rendering
autoclip/metadata.py        titles, hooks, descriptions, tags
autoclip/youtube.py         YouTube Data API upload
autoclip/instagram.py       optional Instagram Reels publishing
autoclip/notify.py          ntfy.sh notifications
get_refresh_token.py        one-time helper to mint the YouTube refresh token
RUNBOOK.md                  full operating manual for the business
branding/                   logo, banner, generator script, description/keywords/bio text
scripts/set_branding.py     apply channel description, keywords and banner via the YouTube API
autoclip/campaigns.py       campaign registry used for notification hints
state/uploads.jsonl         one JSON record per upload (created on first upload)
state/posted.json           used/skipped clips (committed back by CI)
state/log.md                log of posted URLs
.github/workflows/autoclip.yml   GitHub Actions workflow
.gitlab-ci.yml                   GitLab CI pipeline
```

## One-time setup: YouTube API credentials
1. Go to https://console.cloud.google.com/ and create a project (any neutral name).
2. APIs & Services > Library > enable **YouTube Data API v3**.
3. APIs & Services > OAuth consent screen (Google Auth Platform > Branding/Audience):
   - User type **External**. App name e.g. "Clutch Clips Uploader" (no personal name needed).
   - Add the channel's Google account as a test user if asked.
   - **Publish the app to Production** (Audience > Publish app). While it is in "Testing", refresh
     tokens expire after 7 days. Publishing without verification is fine for your own account; Google
     shows an "unverified app" warning when you approve, click Advanced > continue.
4. APIs & Services > Credentials > Create credentials > OAuth client ID > Application type
   **Desktop app**. Note the **Client ID** and **Client secret** (or download the JSON).
5. Mint the refresh token on a computer with a browser:
   ```
   pip install -r requirements.txt
   python get_refresh_token.py --client-secrets client_secret.json
   # or: python get_refresh_token.py --client-id XXX --client-secret YYY
   # add --manual if the browser runs on a different machine: paste back the redirect URL
   ```
   Open the printed URL, sign in with the Google account that owns the channel, and if the account has
   several channels (brand channels), **pick the Clutch Clips Gaming channel**. Approve. The script prints
   `YT_REFRESH_TOKEN=...` and the channel the token uploads to. Check that it says Clutch Clips Gaming.
6. Optional: set a CI variable `YT_EXPECTED_CHANNEL_ID` (e.g. the channel id) and the run refuses to
   upload if the token belongs to a different channel.

### Important YouTube limitation
Videos uploaded through the API by a Google Cloud project that has not passed YouTube's API compliance
audit are **locked to private**, even if public is requested. If uploads come out private, fill in the
YouTube API Services audit form (free, https://support.google.com/youtube/contact/yt_api_form) for the
project. Until then, the clips can be switched to public by hand in YouTube Studio.

## Secrets / CI variables
| Name | Required | What |
|---|---|---|
| `YT_CLIENT_ID` | yes | OAuth desktop client ID |
| `YT_CLIENT_SECRET` | yes | OAuth desktop client secret |
| `YT_REFRESH_TOKEN` | yes | from get_refresh_token.py |
| `NTFY_TOPIC` | no | ntfy.sh topic for phone notifications |
| `YT_EXPECTED_CHANNEL_ID` | no | safety check on the target channel |
| `IG_USER_ID`, `IG_ACCESS_TOKEN` | no | Instagram Reels (also set `instagram.enabled: true`) |
| `GL_PUSH_TOKEN` | GitLab only | project access token to commit state back |
| `WHISPER_MODEL` | no | override model (default small.en) |
| `UPLOADS_PER_RUN` | no | override clips per run |

## GitHub setup
1. Create a repository and push this folder (public repos get unlimited free Actions minutes; private
   repos get 2,000 min/month, and a run takes about 3-5 min).
2. Settings > Secrets and variables > Actions: add the secrets above.
3. Settings > Actions > General > Workflow permissions: **Read and write permissions** (needed to commit
   state back).
4. The workflow runs at 00:00 and 02:00 UTC (09:00 and 11:00 JST, US evening) and can be started by hand
   from the Actions tab (workflow_dispatch, with optional clip count and dry-run).
5. Rendered clips and metadata are kept as workflow artifacts for 3 days.

## GitLab.com setup
1. Create a project and push this folder. GitLab Free includes **400 CI minutes/month**.
2. Settings > CI/CD > Variables: add `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (masked),
   optionally `NTFY_TOPIC`.
3. Settings > Access tokens > add a **project access token** with role **Developer** and scope
   **write_repository**. Save it as CI variable `GL_PUSH_TOKEN` (masked). If the default branch is
   protected, allow Developers to push to it (Settings > Repository > Protected branches) or use a
   separate unprotected branch.
4. Build > Pipeline schedules > New schedule: cron `0 0 * * *`, timezone UTC, target branch = default.
   Use **one** scheduled run per day: about 4-6 minutes per run x 30 days is roughly 120-180 minutes a
   month, well inside 400. Two runs a day would still fit, but leaves less margin.
5. To test without uploading, add CI variable `DRY_RUN=true`, run the pipeline (Build > Pipelines > Run
   pipeline), then remove the variable.
6. Rendered clips are job artifacts for 3 days.

## Phone notifications (free)
Install the **ntfy** app (Android/iOS) or open https://ntfy.sh in a browser, subscribe to a topic with a
long random name (topics are public to anyone who knows the name, so don't use a guessable one), and
store that name as `NTFY_TOPIC`. After each run you get a message listing what was posted with URLs and
any problems; failed runs send a failure message. If `NTFY_TOPIC` is unset, notifications are skipped.

## Instagram (optional, off by default)
Set `instagram.enabled: true` in config.yaml and add `IG_USER_ID` + `IG_ACCESS_TOKEN` (Instagram Graph
API, Instagram professional account, permission `instagram_business_content_publish`; long-lived tokens
expire after 60 days and must be refreshed). Instagram downloads the video from a public URL, so the
pipeline uploads the file temporarily as an asset of a GitHub Release (`ig-media`) and deletes it after
publishing. That only works on **GitHub with a public repository**. Other options: host the file on any
public storage (Cloudflare R2 public bucket, etc.) and pass its URL. On GitLab this step is not wired up.

## Local use
```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # needs ffmpeg installed
python -m autoclip.run --dry-run --limit 1 --out out/dryrun   # no upload, state untouched
python -m autoclip.run                   # real upload (needs the YT_* env vars)
```
Each clip writes `NN_*.mp4`, `NN_*.json` (full record) and `NN_*.metadata.txt`.

## Costs and limits
- All free: GitHub Actions / GitLab CI free tiers, yt-dlp, ffmpeg, faster-whisper, OpenCV, ntfy.sh.
- YouTube API quota: 10,000 units/day, an upload costs 1,600, so about 6 uploads/day.
- Twitch clips are viewer-made; titles are often useless, and quality varies. The blocklist is a simple
  word filter, not a guarantee.
- GitHub disables scheduled workflows in public repos after 60 days without repository activity; the
  state commits count as activity, so this only matters if runs stop posting.
- Scheduled runs can start several minutes late; that does not matter here.
- Source is Twitch only, because YouTube downloads are blocked from cloud IPs.

## Channel branding
`python scripts/set_branding.py [--dry-run] [--force-banner]` sets the channel description and keywords
from `branding/branding.yaml` and uploads `branding/banner.png` (channelBanners.insert, then
channels.update brandingSettings). It is idempotent and refuses to touch any channel other than
Clutch Clips Gaming. The refresh token needs the `youtube.force-ssl` scope, which `get_refresh_token.py`
requests. The avatar cannot be set via the API: upload `branding/logo.png` in YouTube Studio.
On GitHub, run it manually: Actions > autoclip > Run workflow > task = branding.

## Style variety and learning
The pipeline varies hooks, hook designs, captions, lengths, title templates and tag sets, and learns from
YouTube views before each run. See the content strategy and section 9.7 in [RUNBOOK.md](RUNBOOK.md).
Settings: `styles:` in `config.yaml`. Use `--legacy-style` or `styles.enabled: false` for the original style.

```
python -W ignore::ResourceWarning -m unittest tests.test_styles
python -m autoclip.learning
```
