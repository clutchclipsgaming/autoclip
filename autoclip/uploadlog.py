"""Structured upload log: state/uploads.jsonl (one JSON object per upload) + state/log.md (table).

Both live in state/, which CI commits back to the repository after every run, so the history survives
even if run artifacts expire. Never write secrets here.
"""
import json, os
from .common import ROOT

UPLOADS_JSONL = os.path.join(ROOT, "state", "uploads.jsonl")


def append_upload_record(rec):
    os.makedirs(os.path.dirname(UPLOADS_JSONL), exist_ok=True)
    with open(UPLOADS_JSONL, "a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
