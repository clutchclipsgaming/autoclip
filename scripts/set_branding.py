#!/usr/bin/env python3
"""Apply channel branding (description, keywords, banner) to the YouTube channel via the Data API.

Uses the same OAuth credentials as the uploader (env YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN).
The refresh token must carry the full "youtube" or "youtube.force-ssl" scope; get_refresh_token.py
requests it. Tokens minted before Dec 31 2026 only had upload + readonly and must be re-minted.

  python scripts/set_branding.py --dry-run     # show what would change, change nothing
  python scripts/set_branding.py               # apply (idempotent: skips anything already correct)
  python scripts/set_branding.py --force-banner  # re-upload the banner even if it was applied before

What it sets (from branding/branding.yaml unless overridden):
  * channel description and keywords  (channels.update, part=brandingSettings)
  * channel banner                    (channelBanners.insert, then brandingSettings.image.bannerExternalUrl)
The channel avatar (profile picture) CANNOT be set through the YouTube Data API; set branding/logo.png
in YouTube Studio > Customisation > Profile (or the YouTube app). Same for the Instagram profile picture.

Idempotency: description/keywords are only written when they differ. The banner is uploaded only if
state/branding.json does not already record this exact banner file (sha256) as applied, or with
--force-banner. Other branding fields (country, default language, unsubscribed trailer, ...) are kept.
"""
import argparse, copy, hashlib, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from autoclip.common import log, utcnow  # noqa: E402

STATE = os.path.join(ROOT, "state", "branding.json")
DEFAULTS = os.path.join(ROOT, "branding", "branding.yaml")
BANNER = os.path.join(ROOT, "branding", "banner.png")
MANAGE_SCOPES = {"https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.force-ssl"}
EXPECTED_CHANNEL = "UCtjwzaBO1A0p4OHulGyU9-A"  # Clutch Clips Gaming (public id, not a secret)


def load_defaults():
    import yaml
    with open(DEFAULTS) as f:
        d = yaml.safe_load(f) or {}
    return (d.get("description") or "").strip(), (d.get("keywords") or "").strip()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)
        f.write("\n")


def granted_scopes(creds):
    """Ask Google which scopes the refresh token actually has (None if it cannot be checked)."""
    try:
        from google.auth.transport.requests import Request
        creds.refresh(Request())
        if creds.granted_scopes:
            return set(creds.granted_scopes)
        if creds.scopes:
            return set(creds.scopes)
    except Exception as e:
        log("could not check token scopes:", str(e)[:200])
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="show planned changes only")
    ap.add_argument("--description", default=None)
    ap.add_argument("--keywords", default=None)
    ap.add_argument("--banner", default=BANNER)
    ap.add_argument("--no-banner", action="store_true")
    ap.add_argument("--force-banner", action="store_true")
    ap.add_argument("--channel-id", default=os.environ.get("YT_EXPECTED_CHANNEL_ID") or EXPECTED_CHANNEL,
                    help="refuse to change any other channel (default: Clutch Clips Gaming)")
    a = ap.parse_args()

    desc, kw = load_defaults()
    if a.description is not None:
        desc = a.description.strip()
    if a.keywords is not None:
        kw = a.keywords.strip()
    if len(desc) > 1000:
        sys.exit(f"description is {len(desc)} chars; YouTube allows 1000")
    if len(kw) > 500:
        sys.exit(f"keywords are {len(kw)} chars; YouTube allows 500")

    from autoclip import youtube
    from googleapiclient.http import MediaFileUpload

    creds = youtube.credentials_from_env()
    scopes = granted_scopes(creds)
    if scopes is not None and not (scopes & MANAGE_SCOPES):
        sys.exit("The refresh token lacks the youtube / youtube.force-ssl scope needed to change channel "
                 "branding. Re-run get_refresh_token.py (it now requests youtube.force-ssl) and update "
                 "the YT_REFRESH_TOKEN secret.")
    yt = youtube.youtube_client()

    r = yt.channels().list(part="snippet,brandingSettings", mine=True).execute()
    items = r.get("items", [])
    if not items:
        sys.exit("token is not linked to a channel")
    ch = items[0]
    cid, title = ch["id"], ch["snippet"]["title"]
    log(f"channel: {title} ({cid})")
    if a.channel_id and cid != a.channel_id:
        sys.exit(f"token belongs to channel {cid}, expected {a.channel_id}; refusing to change branding")

    bs = ch.get("brandingSettings", {}) or {}
    cur_ch = bs.get("channel", {}) or {}
    cur_img = bs.get("image", {}) or {}
    changes = []
    if (cur_ch.get("description") or "").strip() != desc:
        changes.append("description")
    if (cur_ch.get("keywords") or "").strip() != kw:
        changes.append("keywords")

    st = load_state()
    banner_hash = None
    do_banner = False
    if not a.no_banner:
        if not os.path.exists(a.banner):
            sys.exit(f"banner not found: {a.banner}")
        banner_hash = sha256(a.banner)
        applied = st.get("banner", {})
        if a.force_banner or applied.get("sha256") != banner_hash or applied.get("channel_id") != cid \
                or not cur_img.get("bannerExternalUrl"):
            do_banner = True
            changes.append("banner")

    if not changes:
        log("branding already up to date; nothing to do")
        return 0
    log("changes needed:", ", ".join(changes))
    if a.dry_run:
        log("dry run: nothing changed")
        return 0

    new_bs = copy.deepcopy(bs)
    new_bs.setdefault("channel", {})
    new_bs["channel"]["description"] = desc
    new_bs["channel"]["keywords"] = kw
    # 'channel.title' is read-only in brandingSettings and rejected on update
    new_bs["channel"].pop("title", None)

    if do_banner:
        media = MediaFileUpload(a.banner, mimetype="image/png", resumable=False)
        up = yt.channelBanners().insert(media_body=media).execute()
        url = up["url"]
        new_bs.setdefault("image", {})["bannerExternalUrl"] = url
        log("banner uploaded")

    if do_banner or "description" in changes or "keywords" in changes:
        yt.channels().update(part="brandingSettings", body={"id": cid, "brandingSettings": new_bs}).execute()
        log("channel brandingSettings updated")

    # verify
    v = yt.channels().list(part="brandingSettings", mine=True).execute()["items"][0].get("brandingSettings", {})
    ok_desc = (v.get("channel", {}).get("description") or "").strip() == desc
    ok_kw = (v.get("channel", {}).get("keywords") or "").strip() == kw
    ok_banner = bool(v.get("image", {}).get("bannerExternalUrl"))
    log(f"verify: description={'ok' if ok_desc else 'MISMATCH'} keywords={'ok' if ok_kw else 'MISMATCH'} "
        f"banner={'set' if ok_banner else 'not set'}")

    st["channel_id"] = cid
    st["description_applied"] = ok_desc
    st["keywords_applied"] = ok_kw
    if do_banner and ok_banner:
        st["banner"] = {"sha256": banner_hash, "channel_id": cid, "applied_at": utcnow().isoformat(timespec="seconds")}
    st["updated_at"] = utcnow().isoformat(timespec="seconds")
    save_state(st)

    try:
        from autoclip.notify import notify
        notify(f"Channel branding updated on {title}: {', '.join(changes)}.\n"
               "Reminder: the avatar (logo) cannot be set via the API - set branding/logo.png in YouTube Studio.",
               title="Clutch Clips branding")
    except Exception:
        pass
    return 0 if (ok_desc and ok_kw) else 1


if __name__ == "__main__":
    sys.exit(main())
