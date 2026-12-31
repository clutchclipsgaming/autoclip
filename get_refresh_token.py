#!/usr/bin/env python3
"""Mint a YouTube OAuth refresh token once, on your own computer or this box.

Usage:
  python get_refresh_token.py --client-secrets client_secret.json
  python get_refresh_token.py --client-id XXX --client-secret YYY [--manual]

Default: starts a loopback server on http://localhost:8765/ and prints the Google consent URL.
Open the URL in a browser ON THE SAME MACHINE, approve, and the token is captured automatically.

--manual (or if the browser is on another machine): open the URL anywhere; after approving, the
browser lands on a http://localhost:8765/?code=... page that fails to load. Copy that full URL
from the address bar and paste it here.
"""
import argparse, json, os, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

from google_auth_oauthlib.flow import Flow

# youtube.force-ssl lets scripts/set_branding.py change the channel description, keywords and banner.
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube.force-ssl"]
PORT = 8765
REDIRECT = f"http://localhost:{PORT}/"


def client_config(a):
    if a.client_secrets:
        with open(a.client_secrets) as f:
            cfg = json.load(f)
        if "installed" not in cfg:
            sys.exit("Use a 'Desktop app' OAuth client (the JSON must contain an 'installed' key).")
        return cfg
    cid = a.client_id or os.environ.get("YT_CLIENT_ID")
    sec = a.client_secret or os.environ.get("YT_CLIENT_SECRET")
    if not cid or not sec:
        sys.exit("Provide --client-secrets or --client-id and --client-secret")
    return {"installed": {"client_id": cid, "client_secret": sec, "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                          "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": [REDIRECT]}}


def wait_for_redirect():
    got = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Done. You can close this tab and return to the terminal.</h2>")

        def log_message(self, *args):
            pass

    srv = HTTPServer(("localhost", PORT), H)
    while "code" not in got and "error" not in got:
        srv.handle_request()
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-secrets")
    ap.add_argument("--client-id")
    ap.add_argument("--client-secret")
    ap.add_argument("--manual", action="store_true")
    ap.add_argument("--out", default="", help="optional file to write the refresh token to (keep private)")
    a = ap.parse_args()

    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    flow = Flow.from_client_config(client_config(a), scopes=SCOPES, redirect_uri=REDIRECT)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    print("\nOpen this URL in a browser and approve access with the Google account that owns the channel:\n")
    print(url + "\n")

    if a.manual:
        pasted = input("Paste the full redirect URL (or just the code): ").strip()
        if pasted.startswith("http"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            code = q.get("code", [""])[0]
        else:
            code = pasted
    else:
        print(f"Waiting for the redirect on {REDIRECT} ...")
        got = wait_for_redirect()
        if "error" in got:
            sys.exit("Authorization failed: " + got["error"])
        code = got["code"]
    if not code:
        sys.exit("No code found.")
    flow.fetch_token(code=code)
    creds = flow.credentials
    if not creds.refresh_token:
        sys.exit("Google did not return a refresh token. Remove the app's access at "
                 "https://myaccount.google.com/permissions and run again.")
    print("\nYT_REFRESH_TOKEN=" + creds.refresh_token)
    if a.out:
        with open(a.out, "w") as f:
            f.write(creds.refresh_token + "\n")
        os.chmod(a.out, 0o600)
        print("Saved to", a.out)
    try:
        from googleapiclient.discovery import build
        r = build("youtube", "v3", credentials=creds, cache_discovery=False).channels().list(part="snippet", mine=True).execute()
        for it in r.get("items", []):
            print(f"Token uploads to channel: {it['snippet']['title']} ({it['id']})")
    except Exception as e:
        print("(could not verify channel:", e, ")")


if __name__ == "__main__":
    main()
