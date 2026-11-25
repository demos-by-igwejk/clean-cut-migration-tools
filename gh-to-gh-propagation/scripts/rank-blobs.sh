#!/usr/bin/env bash
# Rank reachable blobs by size without truncating paths that contain spaces.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage: rank-blobs.sh --git-dir DIR [--limit N] [--] [REV...]

Prints "<size-bytes><TAB><blob-oid><TAB><path>" for reachable blobs, largest first.
REV defaults to --all. --limit 0 prints every blob (default 50).

The path is the first path at which `git rev-list --objects` encountered the blob.
Git truncates that name at the first newline; resolve exact paths for flagged blobs
with `git log --all --find-object=<oid> --name-status`. Sizes are Git blob sizes:
Git LFS pointer files are small and their external payloads are not counted.
USAGE
}

GIT_DIR_ARG=""
LIMIT=50
REVS=()
while (($#)); do
  case "$1" in
    --git-dir) (($# >= 2)) || { usage >&2; exit 2; }; GIT_DIR_ARG=$2; shift 2 ;;
    --limit) (($# >= 2)) || { usage >&2; exit 2; }; LIMIT=$2; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    --) shift; while (($#)); do REVS+=("$1"); shift; done ;;
    -*) printf 'Unknown argument: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    *) REVS+=("$1"); shift ;;
  esac
done
[[ -n "$GIT_DIR_ARG" && "$LIMIT" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }
((${#REVS[@]})) || REVS=(--all)

export GIT_NO_REPLACE_OBJECTS=1
TMP_DIR=$(migration_mktemp)
trap 'rm -rf "$TMP_DIR"' EXIT

git --git-dir="$GIT_DIR_ARG" rev-list --objects "${REVS[@]}" >"$TMP_DIR/objects"
awk '{ print $1 }' "$TMP_DIR/objects" |
  git --git-dir="$GIT_DIR_ARG" cat-file \
    --batch-check='%(objecttype) %(objectname) %(objectsize)' >"$TMP_DIR/types"

# Pair each rev-list line with its cat-file result by line number; take the path as
# everything after the first space so embedded and leading spaces are preserved.
awk 'NR == FNR { type[FNR] = $1; size[FNR] = $3; next }
  type[FNR] == "blob" {
    sep = index($0, " ")
    path = sep ? substr($0, sep + 1) : ""
    printf "%s\t%s\t%s\n", size[FNR], $1, path
  }' "$TMP_DIR/types" "$TMP_DIR/objects" |
  sort -t "$(printf '\t')" -k1,1nr -k2,2 |
  awk -v limit="$LIMIT" 'limit == 0 || NR <= limit'
