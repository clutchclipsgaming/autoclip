"""Free push notifications through ntfy.sh. Topic comes from env NTFY_TOPIC; skipped if unset."""
import os
import sys
import requests
from .common import ROOT, log

MARKER = os.path.join(ROOT, "out", ".notified")


def notify(message, title="Clutch Clips autopilot", priority=None, tags=None, click=None, actions=None):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return False
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    headers = {"Title": title}
    if priority:
        headers["Priority"] = priority
    if tags:
        headers["Tags"] = tags
    if click:
        headers["Click"] = click      # tapping the notification opens this URL
    if actions:
        headers["Actions"] = actions  # e.g. "view, Open video, https://..."
    try:
        r = requests.post(f"{server}/{topic}", data=message.encode("utf-8"), headers=headers, timeout=20)
        r.raise_for_status()
        os.makedirs(os.path.dirname(MARKER), exist_ok=True)
        open(MARKER, "w").close()
        log("notification sent")
        return True
    except Exception as e:  # never fail the run because of a notification
        log(f"notification failed: {e}")
        return False


if __name__ == "__main__":
    # Used by CI failure hooks: only sends if this run has not already notified.
    if os.path.exists(MARKER) and "--force" not in sys.argv:
        sys.exit(0)
    args = [a for a in sys.argv[1:] if a != "--force"]
    notify(" ".join(args[1:]) or "Autopilot run failed. Check the CI job log.",
           title=args[0] if args else "Clutch Clips autopilot", priority="high", tags="warning")
