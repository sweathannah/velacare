"""Push queued visits to the MamaShield cloud when signal returns.

Usage (from the kit/ folder):
    python sync/push_to_cloud.py            # one attempt
    python sync/push_to_cloud.py --watch    # keep retrying with backoff (leave running on the kit)

Env: MAMASHIELD_CLOUD_URL (default http://127.0.0.1:8000), MAMASHIELD_KIT_KEY, MAMASHIELD_KIT_ID
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rules import storage  # noqa: E402

CLOUD_URL = os.environ.get("MAMASHIELD_CLOUD_URL", "http://127.0.0.1:8000").rstrip("/")
KIT_KEY = os.environ.get("MAMASHIELD_KIT_KEY", "dev-kit-key")
KIT_ID = os.environ.get("MAMASHIELD_KIT_ID", "kit-dev-001")
BATCH = 50


def push_once() -> bool:
    """Returns True if the cloud was reachable."""
    queue = storage.queued()
    if not queue:
        print_status()
        return True
    for i in range(0, len(queue), BATCH):
        batch = queue[i:i + BATCH]
        body = json.dumps({
            "kit_id": KIT_ID,
            "submitted_at": datetime.now().isoformat(timespec="seconds"),
            "visits": [{k: v for k, v in r.items() if k not in ("sync_status", "sync_error", "created_at")}
                       for r in batch],
        }).encode()
        req = urllib.request.Request(f"{CLOUD_URL}/api/sync", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Kit-Key": KIT_KEY})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                acks = json.loads(resp.read())["results"]
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"Cloud unreachable ({exc}). {len(storage.queued())} visits remain queued.")
            return False
        for ack in acks:
            if ack["status"] in ("created", "already_registered"):
                storage.mark(ack["visit_id"], "synced")
            else:
                storage.mark(ack["visit_id"], "rejected", ack.get("reason"))
                print(f"1 record rejected: {ack.get('reason')}. Please review visit {ack['visit_id'][:8]}.")
    print_status()
    return True


def print_status() -> None:
    c = storage.counts()
    print(f"{c.get('synced', 0)} synced, {c.get('queued', 0)} queued, {c.get('rejected', 0)} rejected")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true", help="retry forever with backoff")
    args = ap.parse_args()
    storage.init()
    if not args.watch:
        sys.exit(0 if push_once() else 1)
    delay = 30
    while True:
        delay = 30 if push_once() else min(delay * 2, 600)
        time.sleep(delay)


if __name__ == "__main__":
    main()
