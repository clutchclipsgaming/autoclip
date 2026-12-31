"""Detect different Twitch clips of a moment that was already posted."""
import re


def _grams(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def find_duplicate(text, streamer, state):
    current = _grams(text)
    if not current:
        return None
    for key, previous in state.get("used", {}).items():
        if previous.get("status") != "posted" or previous.get("streamer") != streamer:
            continue
        old = _grams(previous.get("transcript", ""))
        if not old:
            continue
        shared = len(current & old)
        if shared >= 6 and shared / min(len(current), len(old)) >= 0.35:
            return key
    return None
