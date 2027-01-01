#!/usr/bin/env python3
"""Store the feedback web app URL and token as GitHub Actions secrets FEEDBACK_URL and FEEDBACK_TOKEN.

Usage:
  python scripts/set_feedback_secrets.py --url https://script.google.com/macros/s/.../exec --token TOKEN

Uses the GitHub PAT in secrets/gh_token (never printed) and libsodium sealed-box encryption (PyNaCl).
"""
import argparse, base64, os, sys
import requests
from nacl import encoding, public

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "clutchclipsgaming/autoclip"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", required=True)
    a = ap.parse_args()
    if not a.url.startswith("https://script.google.com/"):
        sys.exit("--url must be the Apps Script web app URL (https://script.google.com/macros/s/.../exec)")
    pat = open(os.path.join(ROOT, "secrets", "gh_token")).read().strip()
    h = {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"}
    pk = requests.get(f"https://api.github.com/repos/{REPO}/actions/secrets/public-key", headers=h, timeout=30)
    pk.raise_for_status()
    pk = pk.json()
    box = public.SealedBox(public.PublicKey(pk["key"].encode(), encoding.Base64Encoder()))
    for name, value in (("FEEDBACK_URL", a.url.strip()), ("FEEDBACK_TOKEN", a.token.strip())):
        enc = base64.b64encode(box.encrypt(value.encode())).decode()
        r = requests.put(f"https://api.github.com/repos/{REPO}/actions/secrets/{name}", headers=h,
                         json={"encrypted_value": enc, "key_id": pk["key_id"]}, timeout=30)
        print(f"{name}: {'set' if r.status_code in (201, 204) else 'FAILED HTTP ' + str(r.status_code)}")


if __name__ == "__main__":
    main()
