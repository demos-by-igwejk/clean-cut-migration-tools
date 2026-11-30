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

# The publisher's push-only remote carries its refspecs in a temporary config.
if "push" in args and "lfs" not in args and args[-1].startswith("clean-cut-"):
    remote = args[-1]
    url = subprocess.check_output([os.environ["REAL_GIT"], *args[:args.index("push")],
                                   "config", "--get", f"remote.{remote}.url"], text=True).strip()
    local = state.get("transports", {}).get(url, url)
    if local != state["target_url"]:
        sys.exit("fatal: unmocked push-only remote")
    args[:0] = ["-c", f"remote.{remote}.pushurl={local}"]
else:
    url = None
target_operation = any(arg == state["target_url"] or arg in state.get("transports", {})
                       for arg in args) or url is not None
if target_operation and "ls-remote" in args:
    state["list_count"] = state.get("list_count", 0) + 1
    state_path.write_text(json.dumps(state))
    if state["list_count"] == state.get("fail_listing"):
        print("fatal: injected target listing failure", file=sys.stderr)
        sys.exit(128)
if target_operation and "push" in args and "lfs" not in args and state.get("before_push"):
    race = state["before_push"]
    subprocess.run([os.environ["REAL_GIT"], f"--git-dir={race['source']}", "push",
                    race["target"], f"{race['oid']}:refs/heads/stable"], check=True,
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
