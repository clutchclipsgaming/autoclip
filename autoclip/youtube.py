"""YouTube Data API v3 upload using an OAuth refresh token from environment secrets."""
import os, time
from .common import log

# Scopes requested when the refresh token is minted (get_refresh_token.py):
#   youtube.upload     - upload videos
#   youtube.readonly   - check which channel the token belongs to
#   youtube.force-ssl  - manage the channel (description, keywords, banner) and read video status
# The refresh call below deliberately passes scopes=None so tokens minted with either the old set
# (upload + readonly) or the new set keep working.
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube.force-ssl"]


class QuotaExceeded(Exception):
    pass


def credentials_from_env():
    from google.oauth2.credentials import Credentials
    cid, secret, refresh = (os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    missing = [k for k, v in zip(("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"), (cid, secret, refresh)) if not v]
    if missing:
        raise RuntimeError("missing YouTube secrets: " + ", ".join(missing))
    return Credentials(None, refresh_token=refresh, client_id=cid, client_secret=secret,
                       token_uri="https://oauth2.googleapis.com/token", scopes=None)


def youtube_client():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=credentials_from_env(), cache_discovery=False)


def check_channel(yt):
    """Return (channel id, title) of the channel this token uploads to."""
    r = yt.channels().list(part="snippet", mine=True).execute()
    items = r.get("items", [])
    if not items:
        return None, None
    return items[0]["id"], items[0]["snippet"]["title"]


def upload(yt, path, meta, ucfg):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    body = {
        "snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                    "categoryId": str(ucfg.get("category_id", "20"))},
        "status": {"privacyStatus": ucfg.get("privacy_status", "public"),
                   "selfDeclaredMadeForKids": bool(ucfg.get("made_for_kids", False))},
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response, errors = None, 0
    while response is None:
        try:
            status, response = req.next_chunk()
            if status:
                log(f"upload {int(status.progress() * 100)}%")
        except HttpError as e:
            reason = ""
            try:
                import json
                reason = json.loads(e.content.decode()).get("error", {}).get("errors", [{}])[0].get("reason", "")
            except Exception:
                pass
            if reason in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded"):
                raise QuotaExceeded(reason)
            if e.resp.status in (500, 502, 503, 504) and errors < 5:
                errors += 1
                time.sleep(2 ** errors)
                continue
            raise
    vid = response["id"]
    return vid, f"https://youtube.com/shorts/{vid}"


def video_privacy(yt, vid):
    """Return the privacy status YouTube actually stored ("public", "private", ...), or "unknown".

    Uploads from a Google Cloud project that has not passed YouTube's API audit are locked to private
    even when public was requested, so the caller can warn about it.
    """
    try:
        r = yt.videos().list(part="status", id=vid).execute()
        items = r.get("items", [])
        if items:
            return items[0].get("status", {}).get("privacyStatus", "unknown")
    except Exception as e:
        log(f"could not read privacy status of {vid}: {str(e)[:150]}")
    return "unknown"
