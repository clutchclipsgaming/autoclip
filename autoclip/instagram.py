"""Optional Instagram Reels publishing through the Instagram Graph API.

Instagram must download the video from a public HTTPS URL. We host it temporarily as an asset of a
GitHub Release (only works when the repository is PUBLIC) using the workflow's GITHUB_TOKEN, then delete it.
"""
import os, subprocess, time, urllib.parse
import requests
from .common import log


def _gh(args, check=True):
    return subprocess.run(["gh"] + args, capture_output=True, text=True, check=check)


def host_on_release(path, tag, repo):
    name = os.path.basename(path)
    if _gh(["release", "view", tag, "-R", repo], check=False).returncode != 0:
        _gh(["release", "create", tag, "-R", repo, "--title", "Temporary media for Instagram",
             "--notes", "Temporary public copies of rendered clips so Instagram can fetch them. Safe to delete.",
             "--latest=false"])
    _gh(["release", "upload", tag, path, "-R", repo, "--clobber"])
    return f"https://github.com/{repo}/releases/download/{urllib.parse.quote(tag)}/{urllib.parse.quote(name)}", name


def unhost(tag, name, repo):
    _gh(["release", "delete-asset", tag, name, "-R", repo, "-y"], check=False)


def publish_reel(path, caption, ig_user, token, version="v21.0", timeout=600):
    base = f"https://graph.instagram.com/{version}"
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    tag = os.environ.get("IG_RELEASE_TAG", "ig-media")
    if not repo:
        raise RuntimeError("GITHUB_REPOSITORY not set; cannot host the video for Instagram")
    url, name = host_on_release(path, tag, repo)
    try:
        r = requests.post(f"{base}/{ig_user}/media", data={
            "media_type": "REELS", "video_url": url, "caption": caption[:2200],
            "share_to_feed": "true", "access_token": token}, timeout=60)
        r.raise_for_status()
        cid = r.json()["id"]
        deadline = time.time() + timeout
        while True:
            s = requests.get(f"{base}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30).json()
            code = s.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED") or time.time() > deadline:
                raise RuntimeError(f"Instagram container failed: {s}")
            time.sleep(10)
        p = requests.post(f"{base}/{ig_user}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60)
        p.raise_for_status()
        mid = p.json()["id"]
        link = requests.get(f"{base}/{mid}", params={"fields": "permalink", "access_token": token}, timeout=30).json()
        return mid, link.get("permalink", "")
    finally:
        unhost(tag, name, repo)
