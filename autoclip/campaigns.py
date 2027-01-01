#!/usr/bin/env python3
"""Content Rewards campaign registry: which campaign a posted clip may be eligible for.

Used by the autopilot to add a "campaign" hint to every upload notification and to the upload log,
and usable on its own:

  python -m autoclip.campaigns --streamer lacy
  python -m autoclip.campaigns --list

Eligibility is only a hint. Content Rewards submissions are manual (there is no public API), and the
full rules for each campaign are in RUNBOOK.md section "Campaign rules".
"""
import argparse, datetime, re

CAMPAIGNS = {
    "lacy": {
        "name": "Lacy $30,000 Pool (Reach)",
        "url": "https://contentrewards.com/c/campaigns/9994e5a7-0b76-4ff9-92ee-3d86a9640abf",
        "ends": "2027-01-21",
        "submit_within_min": 30,
        "rules": "#Lacy + Lacy's name in caption, Lacy is the main focus, no logos, English captions only, "
                 "clip needs 500+ views",
    },
    "yourragegaming": {
        "name": "YourRAGE $10,000 Pool",
        "url": "https://contentrewards.com/c/campaigns/0649d617-c731-43ea-a825-5860c7e2b59f",
        "ends": "2027-01-22",
        "submit_within_min": 30,
        "rules": "#YourRAGE in caption, YourRAGE must fill the frame (no gameplay-only / split screen), no logos",
    },
}

OTHER_CAMPAIGNS = [
    {"name": "Tyr ($2/1K views)", "url": "https://contentrewards.com/c/campaigns/206c3009-e2eb-4e9f-bfc8-9270efdd382c",
     "note": "needs Tyr asset-kit footage, Tyr logo throughout, end card 'Check out Tyr on Steam'"},
    {"name": "TrollHeim: Gnomes ($2/1K Tier-1 views)",
     "url": "https://contentrewards.com/c/campaigns/8d3ea365-38c8-4aec-aa03-cd1f97a3fad3",
     "note": "needs campaign footage, 8-29 s, Classic 2 font, campaign sound"},
]


def _today(today=None):
    return today or datetime.datetime.now(datetime.timezone.utc).date()


def campaign_for(login, today=None):
    """Return the campaign dict for a streamer login, or None if none / ended."""
    c = CAMPAIGNS.get((login or "").lower())
    if not c:
        return None
    if c.get("ends") and _today(today) > datetime.date.fromisoformat(c["ends"]):
        return None
    return c


CAPTION_NAMES = {'lacy': 'Lacy', 'yourragegaming': 'YourRAGE'}


def ensure_campaign_caption(login, meta, today=None):
    """Guarantee the visible description contains the required name and hashtag."""
    c = campaign_for(login, today)
    name = CAPTION_NAMES.get((login or '').lower())
    if not c or not name:
        return meta
    desc = meta.get('description', '')
    missing = []
    if not re.search(r'(?<![\w#])' + re.escape(name) + r'(?!\w)', desc):
        missing.append(name + ' clip.')
    tag = '#' + name
    if not re.search(re.escape(tag) + r'(?!\w)', desc):
        missing.append(tag)
    if missing:
        meta['description'] = desc.rstrip() + '\n\n' + ' '.join(missing) + '\n'
    if tag not in meta.get('hashtags', []):
        meta['hashtags'] = list(meta.get('hashtags', [])) + [tag]
    if name not in meta.get('tags', []):
        meta['tags'] = [name] + list(meta.get('tags', []))
    return meta


def campaign_label(login, today=None):
    c = campaign_for(login, today)
    return c["name"] if c else "-"


def campaign_hint(login, today=None):
    """One or two lines for a phone notification."""
    c = campaign_for(login, today)
    if not c:
        old = CAMPAIGNS.get((login or "").lower())
        if old:
            return f"Campaign: {old['name']} ended {old['ends']} - no submission needed."
        return "Campaign: none matched."
    return (f"Campaign: {c['name']} - submit within {c['submit_within_min']} min of posting: {c['url']}\n"
            f"  Check: {c['rules']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--streamer")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list or not a.streamer:
        for k, c in CAMPAIGNS.items():
            print(f"{k}: {c['name']} (ends {c['ends']}) {c['url']}")
        for c in OTHER_CAMPAIGNS:
            print(f"(manual footage) {c['name']}: {c['note']} {c['url']}")
    else:
        print(campaign_hint(a.streamer))


if __name__ == "__main__":
    main()
