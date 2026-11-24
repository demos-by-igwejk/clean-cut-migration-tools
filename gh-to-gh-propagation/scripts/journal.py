#!/usr/bin/env python3
"""Append one non-secret operator event to the journal.jsonl of a migration run."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def label(value):
    if not value.strip() or not value.isprintable():
        raise argparse.ArgumentTypeError("expected nonempty single-line text")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    for field in ("phase", "actor", "action"):
        parser.add_argument("--" + field, required=True, type=label)
    parser.add_argument("--attempt", required=True, type=int)
    parser.add_argument("--event", required=True, choices=(
        "intent", "pass", "fail", "blocked", "decision", "approval", "resume", "handoff"))
    parser.add_argument("--reference", type=label, help="non-secret approval, blocker or evidence reference; required for decision, "
                        "approval, blocked, resume and handoff events")
    parser.add_argument("--exit-code", type=int)
    args = parser.parse_args()
    if args.attempt < 1:
        parser.error("--attempt must be positive")
    if args.event in ("decision", "approval", "blocked", "resume", "handoff") and not args.reference:
        parser.error("this event requires --reference")

    run_dir = args.run_dir.resolve()
    record = {key: value for key, value in vars(args).items() if key != "run_dir" and value is not None}
    record.update(run=run_dir.name, utc=datetime.now(timezone.utc).isoformat())
    path = run_dir / "journal.jsonl"
    try:
        fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as journal:
            journal.write(json.dumps(record) + "\n")
            journal.flush()
            os.fsync(journal.fileno())
    except OSError as exc:
        parser.exit(1, f"Cannot append journal event: {exc}\n")


if __name__ == "__main__":
    main()
