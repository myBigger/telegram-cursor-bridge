"""CLI: bridge-admin approve|reject <job_id> — reads same env as daemon."""

from __future__ import annotations

import argparse
import sys

from bridge.config import Settings
from bridge.db import JobStore


def main() -> None:
    p = argparse.ArgumentParser(prog="bridge-admin")
    sub = p.add_subparsers(dest="cmd", required=True)

    ap = sub.add_parser("approve", help="Move job from needs_local_approval to queued")
    ap.add_argument("job_id", type=int)

    rp = sub.add_parser("reject", help="Reject a pending-approval job")
    rp.add_argument("job_id", type=int)

    args = p.parse_args()
    try:
        settings = Settings.load()
    except Exception as e:
        print(e, file=sys.stderr)
        sys.exit(2)

    store = JobStore(settings.database_path)
    if args.cmd == "approve":
        ok = store.approve_job(args.job_id)
        print("approved" if ok else "no change")
        sys.exit(0 if ok else 1)
    if args.cmd == "reject":
        ok = store.reject_job(args.job_id)
        print("rejected" if ok else "no change")
        sys.exit(0 if ok else 1)
    sys.exit(1)
