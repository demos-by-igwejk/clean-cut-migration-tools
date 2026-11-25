#!/usr/bin/env python3
"""Forward to real Git, with local-only publication transports and fault injection."""
import json
import os
import subprocess
import sys
from pathlib import Path


args = sys.argv[1:]
state_path = Path(os.environ["MOCK_GIT_STATE"])
log_path = Path(os.environ["MOCK_GIT_LOG"])
state = json.loads(state_path.read_text())
with log_path.open("a") as log:
    log.write(json.dumps(args) + "\n")

target_operation = any(arg == state["target_url"] or arg in state.get("transports", {})
                       for arg in args)
if target_operation and "ls-remote" in args:
    state["list_count"] = state.get("list_count", 0) + 1
    state_path.write_text(json.dumps(state))
    if state["list_count"] == state.get("fail_listing"):
        print("fatal: injected target listing failure", file=sys.stderr)
        sys.exit(128)
if target_operation and "push" in args and "lfs" not in args and state.get("before_push"):
    race = state["before_push"]
    subprocess.run([os.environ["REAL_GIT"], f"--git-dir={race['source']}", "push",
                    race["target"], f"{race['oid']}:refs/heads/main"], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

# Only transport operations substitute a fixture path.
if any(op in args for op in ("ls-remote", "push", "lfs")):
    mapping = state.get("transports", {})
    args = [mapping.get(arg, arg) for arg in args]
    # No test may accidentally reach a hosted repository.
    if any("https://" in arg or "@tgt.example:" in arg or "ssh://" in arg for arg in args):
        print("fatal: unmocked network transport", file=sys.stderr)
        sys.exit(128)
sys.exit(subprocess.run([os.environ["REAL_GIT"], *args]).returncode)
