#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

for tool in git gh jq awk sed grep sort comm diff head tail tr wc xargs cat cp mkdir mktemp mv rm touch tee date; do
  command -v "$tool" >/dev/null || { printf 'ERROR: missing tool: %s\n' "$tool" >&2; exit 1; }
done
git --version
gh --version
jq --version
migration_python --version
# This also detects CRLF from an incorrectly selected native jq executable.
jq -nr '"runtime-ok"' | {
  IFS= read -r value
  [[ "$value" == runtime-ok ]] || { printf 'ERROR: jq must emit LF-delimited output\n' >&2; exit 1; }
}
TMP=$(migration_mktemp)
trap 'rm -rf "$TMP"' EXIT
migration_check_private_dir "$TMP"
printf 'Runtime checks passed.\n'
