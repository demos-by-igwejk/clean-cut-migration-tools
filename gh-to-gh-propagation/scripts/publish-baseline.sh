#!/usr/bin/env bash
# Preflight and atomically publish the approved baseline refs to an empty target.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage: publish-baseline.sh --manifest FILE --git-dir DIR --source-url URL --target-url URL \
  (--target-host HOST --target-repo OWNER/REPO | --no-api-checks) \
  [--rules-reviewed] [--allow-actions-enabled] [--lfs auto|yes|no] \
  [--target-lfs-url URL] [--lfsconfig-reviewed] [--max-push-bytes N] [--apply]

Default is preflight only; --apply pushes. Preflight fails closed when:
  - the manifest, construction refs, commits or trees disagree;
  - the source refs moved since the manifest was built (git ls-remote);
  - the target advertises any ref;
  - the estimated pack exceeds --max-push-bytes (default 2000000000, below
    GitHub's 2 GB push limit) or any blob exceeds 100 MiB;
  - the baseline uses Git LFS but git-lfs is missing or the target LFS endpoint
    cannot be derived (pass --target-lfs-url for non-HTTPS target URLs), or
    --lfs no is given for trees with LFS attributes;
  - a root .lfsconfig sets an LFS endpoint or fetch filter (--lfsconfig-reviewed
    after owners approve it);
  - API checks: the target is archived or its archived state is unknown, GitHub
    Actions on the target is enabled or its state is unknown
    (--allow-actions-enabled to override with approval), active branch rules exist
    (--rules-reviewed after review), or required_signatures applies to unsigned commits.
The target URL must be a canonical HTTPS or SSH clone URL of the API-checked
repository. Redirects and Git URL rewrites affecting that URL are rejected.
--no-api-checks permits only local paths and local file:// URLs.

--apply uploads LFS objects with lfs.url and lfs.pushurl pinned to the target,
rechecks the source refs and the target's emptiness, runs one `git push --atomic`
of explicit OID:ref refspecs with empty-ref leases (create only), and then requires
the target's advertised refs to equal the manifest exactly.

Environment: TARGET_GH_API_VERSION or GH_API_VERSION (default 2026-03-10).
Exit codes: 0 preflight passed (and push verified with --apply); 1 failure; 2 usage.
USAGE
}

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s\n' "$*" >&2; usage >&2; exit 2; }
log() { printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"; }

MANIFEST=""
GIT_DIR_ARG=""
SOURCE_URL=""
TARGET_URL=""
TARGET_HOST=""
TARGET_REPO=""
API_CHECKS=1
RULES_REVIEWED=0
ALLOW_ACTIONS=0
LFS_MODE=auto
TARGET_LFS_URL=""
LFSCONFIG_REVIEWED=0
MAX_PUSH_BYTES=2000000000
APPLY=0
while (($#)); do
  case "$1" in
    --manifest|--git-dir|--source-url|--target-url|--target-host|--target-repo|--lfs|\
    --target-lfs-url|--max-push-bytes)
      (($# >= 2)) || usage_error "$1 requires a value"
      case "$1" in
        --manifest) MANIFEST=$2 ;;
        --git-dir) GIT_DIR_ARG=$2 ;;
        --source-url) SOURCE_URL=$2 ;;
        --target-url) TARGET_URL=$2 ;;
        --target-host) TARGET_HOST=$2 ;;
        --target-repo) TARGET_REPO=$2 ;;
        --lfs) LFS_MODE=$2 ;;
        --target-lfs-url) TARGET_LFS_URL=$2 ;;
        --max-push-bytes) MAX_PUSH_BYTES=$2 ;;
      esac
      shift 2 ;;
    --no-api-checks) API_CHECKS=0; shift ;;
    --rules-reviewed) RULES_REVIEWED=1; shift ;;
    --allow-actions-enabled) ALLOW_ACTIONS=1; shift ;;
    --lfsconfig-reviewed) LFSCONFIG_REVIEWED=1; shift ;;
    --apply) APPLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done

[[ -n "$MANIFEST" && -n "$GIT_DIR_ARG" && -n "$SOURCE_URL" && -n "$TARGET_URL" ]] ||
  usage_error "--manifest, --git-dir, --source-url, and --target-url are required"
[[ "$LFS_MODE" =~ ^(auto|yes|no)$ ]] || usage_error "--lfs must be auto, yes, or no"
[[ "$MAX_PUSH_BYTES" =~ ^[0-9]+$ ]] || usage_error "--max-push-bytes must be an integer"
if ((API_CHECKS)); then
  [[ -n "$TARGET_HOST" && "$TARGET_REPO" =~ ^[^/]+/[^/]+$ ]] ||
    usage_error "--target-host and --target-repo OWNER/REPO are required unless --no-api-checks"
fi
[[ -r "$MANIFEST" ]] || usage_error "cannot read manifest: $MANIFEST"
command -v jq >/dev/null || fail "jq is required"

export GIT_NO_REPLACE_OBJECTS=1
g() { git --git-dir="$GIT_DIR_ARG" "$@"; }
g rev-parse --git-dir >/dev/null 2>&1 || fail "not a Git repository: $GIT_DIR_ARG"

# Reject applicable fetch/push rewrites so checks and writes use this exact URL.
TMP=$(migration_mktemp)
trap 'rm -rf "$TMP"' EXIT
rc=0
g config --null --get-regexp '^url\..*\.(insteadof|pushinsteadof)$' >"$TMP/rewrites" || rc=$?
((rc == 0 || rc == 1)) || fail "cannot inspect Git URL rewrites"
while IFS= read -r -d '' entry; do
  prefix=${entry#*$'\n'}
  [[ "$TARGET_URL" != "$prefix"* ]] ||
    fail "Git URL rewrite affects the target; remove it from the migration configuration so checks and push use the API-checked repository"
done <"$TMP/rewrites"
target_git() { g -c http.followRedirects=false "$@"; }
if ((API_CHECKS)); then
  command -v gh >/dev/null || fail "gh is required for API checks"
  gh auth status --hostname "$TARGET_HOST" >/dev/null 2>&1 || fail "gh is not authenticated to $TARGET_HOST"
  API_VERSION=${TARGET_GH_API_VERSION:-${GH_API_VERSION:-2026-03-10}}
  api() { gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $API_VERSION" "$@"; }
  REPO_JSON=$(api "repos/$TARGET_REPO") || fail "cannot read target repository"
  jq -e --arg host "$TARGET_HOST" --arg repo "$TARGET_REPO" '
    (.full_name | type == "string") and
    (.full_name | ascii_downcase) == ($repo | ascii_downcase) and
    (.html_url | ascii_downcase) == ("https://" + $host + "/" + $repo | ascii_downcase) and
    (.clone_url | type == "string" and startswith("https://")) and
    (.ssh_url | type == "string" and test("^[^@/:]+@[^/:]+:[^/]+/[^/]+\\.git$"))
  ' <<<"$REPO_JSON" >/dev/null ||
    fail "target API identity is incomplete or redirected; use the canonical host and repository"
  jq -e --arg url "$TARGET_URL" '
      [$url] - [.clone_url, .ssh_url, ("ssh://" + (.ssh_url | sub(":"; "/")))]
      | length == 0' <<<"$REPO_JSON" >/dev/null ||
      fail "target URL does not match the API-checked repository; use its canonical clone URL"
  CANONICAL_LFS_URL="$(jq -r '.clone_url' <<<"$REPO_JSON")/info/lfs"
  [[ -z "$TARGET_LFS_URL" || "$TARGET_LFS_URL" == "$CANONICAL_LFS_URL" ]] ||
    fail "target LFS URL does not match the API-checked repository"
  TARGET_LFS_URL=$CANONICAL_LFS_URL
  log "Target URL bound to API repository: $(jq -r '.html_url' <<<"$REPO_JSON")."
else
  case "$TARGET_URL" in
    /*|./*|../*|file:///*) ;;
    [a-zA-Z]:[\\/]*|\\\\*)
      [[ "$OSTYPE" == msys* || "$OSTYPE" == cygwin* ]] ||
        fail "Windows local paths require Git Bash" ;;
    *) fail "--no-api-checks only permits local target paths or local file:// URLs" ;;
  esac
fi

migration_python "$MIGRATION_SCRIPTS/baseline_graph.py" normalize --manifest "$MANIFEST" \
  > "$TMP/graph.json" || fail "invalid manifest: $MANIFEST"
MANIFEST="$TMP/graph.json"
OBJECT_FORMAT=$(g rev-parse --show-object-format 2>/dev/null || printf 'sha1')
[[ "$(jq -r '.object_format' "$MANIFEST")" == "$OBJECT_FORMAT" ]] ||
  fail "manifest object format does not match the construction repository"

EXPECTED_REFS=$(jq -r '.target_refs | to_entries[] | "\(.value)\t\(.key)"' "$MANIFEST" | sort)
OIDS=$(jq -r '.target_refs | [.[]] | unique[]' "$MANIFEST")
jq -r '.branches[] | [.source_ref, .source_commit] | @tsv' "$MANIFEST" | sort -u >"$TMP/source-refs"
migration_python "$MIGRATION_SCRIPTS/baseline_graph.py" check-graph --construction \
  --manifest "$MANIFEST" --git-dir "$GIT_DIR_ARG" || fail "manifest source or synthetic graph mismatch"
while IFS=$'\t' read -r ref oid; do
  [[ "$(g rev-parse --verify --quiet "$ref" || true)" == "$oid" ]] ||
    fail "construction ref $ref does not match the manifest ($oid)"
done < <(jq -r '.baseline.construction_refs | to_entries[] | "\(.key)\t\(.value)"' "$MANIFEST")
log "Manifest, construction refs, and trees agree."

check_source_refs() {
  git ls-remote --refs "$SOURCE_URL" >"$TMP/source-live" || fail "cannot list source refs: $SOURCE_URL"
  awk -F '\t' 'FILENAME == ARGV[1] { approved[$1]=$2; next }
    $2 in approved && $1 == approved[$2] { delete approved[$2] }
    END { for (ref in approved) { print "source drift: " ref " no longer at " approved[ref]; bad=1 }; exit bad }' \
    "$TMP/source-refs" "$TMP/source-live" >&2 || fail "source refs changed; rebuild and reapprove"
  log "Source refs still match the approved commits."
}
check_source_refs

TARGET_ADVERTISED=$(target_git ls-remote "$TARGET_URL") || fail "cannot list target refs: $TARGET_URL"
[[ -z "$TARGET_ADVERTISED" ]] || fail "target is not empty; use a new empty repository"
log "Target advertises no refs."

PACK_BYTES=$(printf '%s\n' "$OIDS" | g pack-objects --revs --stdout -q | wc -c | tr -d ' ')
((PACK_BYTES <= MAX_PUSH_BYTES)) ||
  fail "estimated pack is $PACK_BYTES bytes (> $MAX_PUSH_BYTES); build approved cleaned trees that move large files to Git LFS or out of the repository"
OVERSIZED=$(printf '%s\n' "$OIDS" | g rev-list --objects --stdin |
  awk '{ print $1 }' | g cat-file --batch-check='%(objecttype) %(objectname) %(objectsize)' |
  awk '$1 == "blob" && $3 + 0 > 104857600 { print $2 " " $3 }')
[[ -z "$OVERSIZED" ]] || fail "blobs above GitHub's 100 MiB file limit: $OVERSIZED"
log "Estimated pack size: $PACK_BYTES bytes; no blob exceeds 100 MiB."

LFS_DETECTED=0
TREES=$(jq -r '[.nodes[].tree] | unique[]' "$MANIFEST")
while IFS= read -r tree; do
  rc=0
  g grep -q -I -e 'filter=lfs' "$tree" -- ':(glob)**/.gitattributes' || rc=$?
  case "$rc" in 0) LFS_DETECTED=1 ;; 1) ;; *) fail "git grep failed on tree $tree" ;; esac
done <<<"$TREES"
case "$LFS_MODE" in
  auto) LFS_USED=$LFS_DETECTED ;;
  yes) LFS_USED=1 ;;
  no) ((LFS_DETECTED == 0)) || fail "LFS attributes found in the baseline trees; use --lfs auto or yes"
      LFS_USED=0 ;;
esac
for oid in $TREES; do
  g cat-file -e "$oid:.lfsconfig" 2>/dev/null || continue
  RISKY=$(g config --blob "$oid:.lfsconfig" --list |
    awk -F '=' 'tolower($1) ~ /^lfs\.(url|pushurl|fetchinclude|fetchexclude)$/ ||
      tolower($1) ~ /^remote\..*\.(lfsurl|lfspushurl)$/ { print $1 }' | sort -u | tr '\n' ' ')
  if [[ -n "$RISKY" ]] && ((LFSCONFIG_REVIEWED == 0)); then
    fail "$oid:.lfsconfig sets $RISKY; clones would use it. Remove it from the baseline or pass --lfsconfig-reviewed"
  fi
done
if ((LFS_USED)); then
  git lfs version >/dev/null 2>&1 || fail "git-lfs is required: the baseline trees use LFS"
  if [[ -z "$TARGET_LFS_URL" ]]; then
    case "$TARGET_URL" in
      file://*) TARGET_LFS_URL=$TARGET_URL ;;
      https://*) url=${TARGET_URL%/}; [[ "$url" == *.git ]] || url="$url.git"
        TARGET_LFS_URL="$url/info/lfs" ;;
      *) fail "set --target-lfs-url for non-HTTPS target URLs (for example https://HOST/OWNER/REPO.git/info/lfs)" ;;
    esac
  fi
  log "LFS in use; uploads are pinned to $TARGET_LFS_URL."
fi

if ((API_CHECKS)); then
  [[ "$(jq -r '.archived' <<<"$REPO_JSON")" == "false" ]] || fail "target repository is archived or unknown"
  ACTIONS_JSON=$(api "repos/$TARGET_REPO/actions/permissions") || fail "cannot read target Actions permissions"
  ACTIONS_ENABLED=$(jq -r 'if has("enabled") then .enabled else "unknown" end' <<<"$ACTIONS_JSON")
  if [[ "$ACTIONS_ENABLED" != "false" ]] && ((ALLOW_ACTIONS == 0)); then
    fail "GitHub Actions on the target is '$ACTIONS_ENABLED'. Disable it until environments, secrets, and protections are verified, or pass --allow-actions-enabled with approval"
  fi
  RULE_TYPES=""
  while IFS= read -r branch; do
    encoded=$(jq -rn --arg v "$branch" '$v | @uri')
    types=$(api --paginate --slurp "repos/$TARGET_REPO/rules/branches/$encoded?per_page=100" |
      jq -r 'add // [] | .[].type') || fail "cannot read active rules for $branch"
    RULE_TYPES=$(printf '%s\n%s\n' "$RULE_TYPES" "$types" | awk 'NF' | sort -u)
  done < <(jq -r '.branches[].target' "$MANIFEST")
  if printf '%s\n' "$RULE_TYPES" | grep -qx 'required_signatures' &&
    [[ "$(jq -r '.signed' "$MANIFEST")" != "true" ]]; then
    fail "an active rule requires signed commits but the baseline commits are unsigned; rebuild with --sign"
  fi
  if [[ -n "$RULE_TYPES" ]] && ((RULES_REVIEWED == 0)); then
    fail "active branch rules (including inherited org/enterprise rulesets) apply: $(printf '%s' "$RULE_TYPES" | tr '\n' ' '). Review bypass and push behavior, then pass --rules-reviewed"
  fi
  log "API checks passed: target active, Actions enabled=$ACTIONS_ENABLED, rule types: ${RULE_TYPES:-none}."
fi

if ((APPLY == 0)); then
  log "DRY RUN: preflight passed; would create the following refs on $TARGET_URL. Re-run with --apply."
  printf '%s\n' "$EXPECTED_REFS"
  exit 0
fi

if ((LFS_USED)); then
  jq -er '.baseline.construction_refs | keys[]' "$MANIFEST" >"$TMP/lfs-refs"
  target_git -c lfs.url="$TARGET_LFS_URL" -c lfs.pushurl="$TARGET_LFS_URL" \
    lfs push --all "$TARGET_URL" --stdin <"$TMP/lfs-refs" || fail "git lfs push failed"
  log "LFS upload finished. Exit status 0 is not proof of upload; run verify-lean-repo.sh."
fi
check_source_refs
TARGET_ADVERTISED=$(target_git ls-remote "$TARGET_URL") ||
  fail "cannot recheck target refs before publication; no Git push attempted"
[[ -z "$TARGET_ADVERTISED" ]] || fail "target gained refs during publication; stop"
# Git push has no --stdin. Supply explicit refspecs via a private, never-fetched
# remote: without any fetch mapping --force-with-lease expects every ref absent.
REMOTE=${TMP##*/}
rc=0
g config --get-regexp "^remote\\.$REMOTE\\." >/dev/null || rc=$?
((rc == 1)) || fail "could not establish a fresh push-only remote"
PUSH_CONFIG="$TMP/push.config"
git config --file "$PUSH_CONFIG" "remote.$REMOTE.url" "$TARGET_URL"
while IFS=$'\t' read -r oid ref; do
  printf '\tpush = "%s:%s"\n' "$oid" "${ref//\"/\\\"}"
done <<<"$EXPECTED_REFS" >>"$PUSH_CONFIG"
target_git -c "include.path=$PUSH_CONFIG" push --atomic --no-follow-tags --force-with-lease "$REMOTE" ||
  fail "atomic push failed or its outcome is unknown; inspect target refs before retrying"
ACTUAL_REFS=$(target_git ls-remote --refs "$TARGET_URL" | sort) ||
  fail "cannot verify target refs after push; inspect the target before retrying"
[[ "$ACTUAL_REFS" == "$EXPECTED_REFS" ]] ||
  fail "target refs differ from the manifest after push:"$'\n'"$ACTUAL_REFS"
log "Published exactly the manifest refs."
