#!/usr/bin/env bash
# Inspect selected source refs and build their synthetic baseline graph.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage:
  build-baseline.sh inspect --git-dir DIR --branches-file MAPPINGS.json
  build-baseline.sh build --git-dir DIR --branches-file MAPPINGS.json --approved-plan PLAN.json \
    --approval REF --operator NAME --manifest FILE [--sign | --signing-key KEY] [--ref-prefix refs/migration]

MAPPINGS.json selects an explicit default and one or more {target,source_ref}
mappings. Inspection prints a JSON plan: one node per distinct tip or recursively
retained best merge base. Unrelated snapshots remain unrelated. Review the
whole plan; only nodes[<source commit>].tree may be changed for approved cleanup.
Build rechecks it against the frozen refs and writes a v2 manifest.

Legacy two-branch interface (recorded runs, v1 manifest):
  build-baseline.sh inspect --git-dir DIR --base-branch NAME --development-branch NAME [source ref options]
  build-baseline.sh build --git-dir DIR --base-branch NAME --development-branch NAME \
    --main-commit OID --maint-commit OID --approval REF --operator NAME --manifest FILE [source ref options] \
    [--main-tree TREE] [--maint-tree TREE] [--base-tree TREE] \
    [--sign | --signing-key KEY] [--ref-prefix refs/migration]

Branch options (both target names required for inspect and build):
  --base-branch NAME         target's intended default branch (alias: --main-branch)
  --development-branch NAME  target's other retained line (alias: --maint-branch)
  --main-ref REF             base source ref (default refs/heads/<base-branch>)
  --maint-ref REF            development source ref (default refs/heads/<development-branch>)

Both subcommands refuse shallow repositories and info/grafts, and ignore
replacement refs (GIT_NO_REPLACE_OBJECTS=1).

inspect is read-only. It prints KEY=VALUE lines: source commits and trees, merge
bases, the tip relation, object format and blob-size statistics for the selected
trees. It exits 1 when the tips have no merge base or more than one.

build re-resolves the source refs and fails if they differ from the approved full
commit IDs (drift). It requires exactly one best merge base, validates trees, merge
base and ancestry before creating refs, creates the three construction refs
atomically (never overwriting) and writes a JSON manifest. --main-tree (base
branch), --maint-tree (development branch) and --base-tree (synthetic merge base)
substitute owner-approved cleaned trees; the source trees are still recorded.
Identity comes from the GIT_AUTHOR_* and GIT_COMMITTER_* variables or Git config.
--sign uses the configured signing key; --signing-key passes -S<KEY>.

Exit codes: 0 success; 1 stop condition or validation failure; 2 usage error.
USAGE
}

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s\n' "$*" >&2; usage >&2; exit 2; }

SUBCOMMAND=${1:-}
case "$SUBCOMMAND" in
  inspect|build) shift ;;
  -h|--help) usage; exit 0 ;;
  *) usage_error "first argument must be inspect or build" ;;
esac

GIT_DIR_ARG=""
MAIN_BRANCH=""
MAINT_BRANCH=""
MAIN_REF=""
MAINT_REF=""
MAIN_COMMIT_ARG=""
MAINT_COMMIT_ARG=""
MAIN_TREE_ARG=""
MAINT_TREE_ARG=""
BASE_TREE_ARG=""
APPROVAL=""
OPERATOR=""
MANIFEST=""
SIGN=0
SIGNING_KEY=""
REF_PREFIX=refs/migration
ORIGINAL_ARGS=("$@")
GRAPH_MODE=0
while (($#)); do
  case "$1" in
    --branches-file|--approved-plan)
      (($# >= 2)) || usage_error "$1 requires a value"
      GRAPH_MODE=1; shift 2 ;;
    --git-dir|--base-branch|--main-branch|--development-branch|--maint-branch|--main-ref|--maint-ref|--main-commit|\
    --maint-commit|--main-tree|--maint-tree|--base-tree|--approval|--operator|\
    --manifest|--signing-key|--ref-prefix)
      (($# >= 2)) || usage_error "$1 requires a value"
      case "$1" in
        --git-dir) GIT_DIR_ARG=$2 ;;
        --base-branch|--main-branch)
          [[ -n "$2" && ( -z "$MAIN_BRANCH" || "$MAIN_BRANCH" == "$2" ) ]] ||
            usage_error "empty or conflicting base branch"
          MAIN_BRANCH=$2 ;;
        --development-branch|--maint-branch)
          [[ -n "$2" && ( -z "$MAINT_BRANCH" || "$MAINT_BRANCH" == "$2" ) ]] ||
            usage_error "empty or conflicting development branch"
          MAINT_BRANCH=$2 ;;
        --main-ref) MAIN_REF=$2 ;;
        --maint-ref) MAINT_REF=$2 ;;
        --main-commit) MAIN_COMMIT_ARG=$2 ;;
        --maint-commit) MAINT_COMMIT_ARG=$2 ;;
        --main-tree) MAIN_TREE_ARG=$2 ;;
        --maint-tree) MAINT_TREE_ARG=$2 ;;
        --base-tree) BASE_TREE_ARG=$2 ;;
        --approval) APPROVAL=$2 ;;
        --operator) OPERATOR=$2 ;;
        --manifest) MANIFEST=$2 ;;
        --signing-key) SIGNING_KEY=$2 ;;
        --ref-prefix) REF_PREFIX=$2 ;;
      esac
      shift 2 ;;
    --sign) SIGN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done

if ((GRAPH_MODE)); then
  migration_python "$MIGRATION_SCRIPTS/baseline_graph.py" "$SUBCOMMAND" "${ORIGINAL_ARGS[@]}"
  exit
fi

[[ -n "$GIT_DIR_ARG" ]] || usage_error "--git-dir is required"
[[ -n "$MAIN_BRANCH" && -n "$MAINT_BRANCH" ]] ||
  usage_error "both --base-branch and --development-branch are required"
MAIN_REF=${MAIN_REF:-refs/heads/$MAIN_BRANCH}
MAINT_REF=${MAINT_REF:-refs/heads/$MAINT_BRANCH}
[[ "$MAIN_BRANCH" != "$MAINT_BRANCH" ]] || usage_error "branch names must differ"
for branch in "$MAIN_BRANCH" "$MAINT_BRANCH"; do
  git check-ref-format "refs/heads/$branch" && git check-ref-format --branch "$branch" >/dev/null ||
    usage_error "invalid branch name: $branch"
done
[[ "$MAIN_BRANCH" != "$MAINT_BRANCH/"* && "$MAINT_BRANCH" != "$MAIN_BRANCH/"* ]] ||
  usage_error "a branch cannot be a directory prefix of the other branch"
git check-ref-format "$REF_PREFIX/BASE" || usage_error "invalid --ref-prefix"
migration_check_refs "refs/heads/$MAIN_BRANCH" "refs/heads/$MAINT_BRANCH" \
  "$REF_PREFIX/BASE" "$REF_PREFIX/heads/$MAIN_BRANCH" "$REF_PREFIX/heads/$MAINT_BRANCH"

g() { git --git-dir="$GIT_DIR_ARG" "$@"; }
export GIT_NO_REPLACE_OBJECTS=1

g rev-parse --git-dir >/dev/null 2>&1 || fail "not a Git repository: $GIT_DIR_ARG"
[[ "$(g rev-parse --is-shallow-repository)" == "false" ]] ||
  fail "shallow repository: shallow boundaries are not real roots; use a full mirror"
[[ ! -e "$(g rev-parse --git-path info/grafts)" ]] ||
  fail "info/grafts exists: it rewrites apparent parentage; remove it in a disposable copy"
REPLACE_COUNT=$(g for-each-ref --format='%(refname)' refs/replace/ | awk 'END { print NR }')
((REPLACE_COUNT == 0)) ||
  printf 'WARN: %s replacement ref(s) present; ignored because GIT_NO_REPLACE_OBJECTS=1.\n' \
    "$REPLACE_COUNT" >&2

resolve_commit() {
  g rev-parse --verify --quiet "$1^{commit}" || fail "cannot resolve $1 to a commit"
}
is_ancestor() {
  local rc=0
  g merge-base --is-ancestor "$1" "$2" || rc=$?
  case "$rc" in
    0) return 0 ;;
    1) return 1 ;;
    *) fail "git merge-base --is-ancestor failed with exit $rc" ;;
  esac
}

MAIN_SOURCE=$(resolve_commit "$MAIN_REF")
MAINT_SOURCE=$(resolve_commit "$MAINT_REF")
MAIN_TREE=$(g rev-parse "$MAIN_SOURCE^{tree}")
MAINT_TREE=$(g rev-parse "$MAINT_SOURCE^{tree}")
rc=0
BASES=$(g merge-base --all "$MAIN_SOURCE" "$MAINT_SOURCE") || rc=$?
((rc == 0 || rc == 1)) || fail "git merge-base --all failed with exit $rc"
BASE_COUNT=$(printf '%s\n' "$BASES" | awk 'NF { n++ } END { print n + 0 }')
if [[ "$MAIN_SOURCE" == "$MAINT_SOURCE" ]]; then RELATION=equal
elif ((BASE_COUNT == 0)); then RELATION=no-merge-base
elif ((BASE_COUNT > 1)); then RELATION=multiple-merge-bases
elif [[ "$BASES" == "$MAIN_SOURCE" ]]; then RELATION=main-ancestor
elif [[ "$BASES" == "$MAINT_SOURCE" ]]; then RELATION=maint-ancestor
else RELATION=diverged
fi
BASE_SOURCE=""
BASE_SOURCE_TREE=""
if ((BASE_COUNT == 1)); then
  BASE_SOURCE=$BASES
  BASE_SOURCE_TREE=$(g rev-parse "$BASE_SOURCE^{tree}")
fi
OBJECT_FORMAT=$(g rev-parse --show-object-format 2>/dev/null || printf 'sha1')

tree_stats() {
  local tree
  for tree in "$@"; do g ls-tree -r -l "$tree"; done |
    awk -F '\t' '{
      split($1, meta, " ")
      if (meta[2] == "blob" && !seen[meta[3]]++) {
        n++; total += meta[4]
        if (meta[4] + 0 > max) { max = meta[4] + 0; path = $2 }
        if (meta[4] + 0 > 104857600) over++
      }
      if (meta[2] == "commit") gitlinks++
    }
    END {
      printf "UNIQUE_BLOBS=%d\nUNIQUE_BLOB_BYTES=%.0f\nMAX_BLOB_BYTES=%.0f\n", n, total, max
      printf "MAX_BLOB_PATH=%s\nBLOBS_OVER_100MIB=%d\nGITLINKS=%d\n", path, over, gitlinks
    }'
}

if [[ "$SUBCOMMAND" == "inspect" ]]; then
  printf 'OBJECT_FORMAT=%s\n' "$OBJECT_FORMAT"
  printf 'MAIN_REF=%s\nMAIN_SOURCE=%s\nMAIN_TREE=%s\n' "$MAIN_REF" "$MAIN_SOURCE" "$MAIN_TREE"
  printf 'MAINT_REF=%s\nMAINT_SOURCE=%s\nMAINT_TREE=%s\n' "$MAINT_REF" "$MAINT_SOURCE" "$MAINT_TREE"
  printf 'BASE_COUNT=%s\n' "$BASE_COUNT"
  printf '%s\n' "$BASES" | awk 'NF { print "MERGE_BASE=" $0 }'
  printf 'BASE_SOURCE_TREE=%s\nRELATION=%s\n' "$BASE_SOURCE_TREE" "$RELATION"
  printf 'REPLACE_REFS_IGNORED=%s\n' "$REPLACE_COUNT"
  if [[ -n "$BASE_SOURCE_TREE" ]]; then
    tree_stats "$MAIN_TREE" "$MAINT_TREE" "$BASE_SOURCE_TREE"
  else
    tree_stats "$MAIN_TREE" "$MAINT_TREE"
  fi
  case "$RELATION" in
    no-merge-base|multiple-merge-bases)
      printf 'STOP: %s is not representable in a v1 manifest; inspect with --branches-file and approve the graph plan instead.\n' "$RELATION" >&2
      exit 1 ;;
  esac
  exit 0
fi

command -v jq >/dev/null || fail "jq is required"
hex_oid() { [[ "$1" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]]; }
[[ -n "$MAIN_COMMIT_ARG" && -n "$MAINT_COMMIT_ARG" ]] ||
  usage_error "--main-commit and --maint-commit (approved full commit IDs) are required"
hex_oid "$MAIN_COMMIT_ARG" && hex_oid "$MAINT_COMMIT_ARG" ||
  usage_error "approved commit IDs must be full lowercase hexadecimal object IDs"
[[ -n "$APPROVAL" && -n "$OPERATOR" && -n "$MANIFEST" ]] ||
  usage_error "--approval, --operator, and --manifest are required"
case "$APPROVAL$OPERATOR" in *$'\n'*) usage_error "approval/operator must be single-line" ;; esac
[[ ! -e "$MANIFEST" ]] || fail "manifest already exists; refusing to overwrite evidence: $MANIFEST"
((SIGN == 0)) || [[ -z "$SIGNING_KEY" ]] || usage_error "use --sign or --signing-key, not both"

[[ "$MAIN_SOURCE" == "$MAIN_COMMIT_ARG" ]] ||
  fail "drift: $MAIN_REF is $MAIN_SOURCE, approved $MAIN_COMMIT_ARG; recapture and reapprove"
[[ "$MAINT_SOURCE" == "$MAINT_COMMIT_ARG" ]] ||
  fail "drift: $MAINT_REF is $MAINT_SOURCE, approved $MAINT_COMMIT_ARG; recapture and reapprove"
case "$RELATION" in
  no-merge-base|multiple-merge-bases)
    fail "$RELATION between $MAIN_REF and $MAINT_REF; inspect with --branches-file and approve the graph plan instead" ;;
esac

approved_tree() {
  local override=$1 source_tree=$2
  if [[ -z "$override" ]]; then printf '%s\n' "$source_tree"; return; fi
  hex_oid "$override" || fail "tree override must be a full object ID: $override"
  [[ "$(g cat-file -t "$override" 2>/dev/null || true)" == "tree" ]] ||
    fail "tree override is not a tree object in this repository: $override"
  printf '%s\n' "$override"
}
APPROVED_MAIN_TREE=$(approved_tree "$MAIN_TREE_ARG" "$MAIN_TREE")
APPROVED_MAINT_TREE=$(approved_tree "$MAINT_TREE_ARG" "$MAINT_TREE")
case "$RELATION" in
  equal)
    [[ -z "$BASE_TREE_ARG" ]] || usage_error "--base-tree is not used when the tips are equal"
    [[ "$APPROVED_MAIN_TREE" == "$APPROVED_MAINT_TREE" ]] ||
      fail "equal source tips require equal approved trees; obtain a divergence decision"
    APPROVED_BASE_TREE=$APPROVED_MAIN_TREE ;;
  main-ancestor)
    [[ -z "$BASE_TREE_ARG" ]] || usage_error "--base-tree is not used when $MAIN_BRANCH is the ancestor"
    APPROVED_BASE_TREE=$APPROVED_MAIN_TREE ;;
  maint-ancestor)
    [[ -z "$BASE_TREE_ARG" ]] || usage_error "--base-tree is not used when $MAINT_BRANCH is the ancestor"
    APPROVED_BASE_TREE=$APPROVED_MAINT_TREE ;;
  diverged)
    APPROVED_BASE_TREE=$(approved_tree "$BASE_TREE_ARG" "$BASE_SOURCE_TREE") ;;
esac

AUTHOR_IDENT=$(g var GIT_AUTHOR_IDENT) || fail "author identity is not configured"
COMMITTER_IDENT=$(g var GIT_COMMITTER_IDENT) || fail "committer identity is not configured"
SIGN_ARGS=()
((SIGN == 0)) || SIGN_ARGS=(-S)
[[ -z "$SIGNING_KEY" ]] || SIGN_ARGS=("-S$SIGNING_KEY")

message() {
  local title=$1 ref=$2 commit=$3 source_tree=$4 tree=$5
  printf '%s\n\nSource-Ref: %s\nSource-Commit: %s\nSource-Tree: %s\nBaseline-Tree: %s\n' \
    "$title" "$ref" "$commit" "$source_tree" "$tree"
  printf 'Migration-Approval: %s\nMigration-Operator: %s\n' "$APPROVAL" "$OPERATOR"
}
commit_tree() {
  local tree=$1 msg=$2 parent=${3:-}
  if [[ -n "$parent" ]]; then
    printf '%s' "$msg" | g commit-tree ${SIGN_ARGS[@]+"${SIGN_ARGS[@]}"} "$tree" -p "$parent"
  else
    printf '%s' "$msg" | g commit-tree ${SIGN_ARGS[@]+"${SIGN_ARGS[@]}"} "$tree"
  fi
}

case "$RELATION" in
  equal)
    BASE_NEW=$(commit_tree "$APPROVED_BASE_TREE" "$(message \
      "Migration baseline shared by $MAIN_BRANCH and $MAINT_BRANCH (identical source tips)" \
      "$MAIN_REF" "$MAIN_SOURCE" "$MAIN_TREE" "$APPROVED_BASE_TREE")")
    MAIN_NEW=$BASE_NEW
    MAINT_NEW=$BASE_NEW
    EXPECTED_COUNT=1 ;;
  main-ancestor)
    BASE_NEW=$(commit_tree "$APPROVED_BASE_TREE" "$(message \
      "Migration baseline for $MAIN_BRANCH (ancestor of $MAINT_BRANCH)" \
      "$MAIN_REF" "$MAIN_SOURCE" "$MAIN_TREE" "$APPROVED_BASE_TREE")")
    MAIN_NEW=$BASE_NEW
    MAINT_NEW=$(commit_tree "$APPROVED_MAINT_TREE" "$(message \
      "Migration baseline for $MAINT_BRANCH" \
      "$MAINT_REF" "$MAINT_SOURCE" "$MAINT_TREE" "$APPROVED_MAINT_TREE")" "$BASE_NEW")
    EXPECTED_COUNT=2 ;;
  maint-ancestor)
    BASE_NEW=$(commit_tree "$APPROVED_BASE_TREE" "$(message \
      "Migration baseline for $MAINT_BRANCH (ancestor of $MAIN_BRANCH)" \
      "$MAINT_REF" "$MAINT_SOURCE" "$MAINT_TREE" "$APPROVED_BASE_TREE")")
    MAINT_NEW=$BASE_NEW
    MAIN_NEW=$(commit_tree "$APPROVED_MAIN_TREE" "$(message \
      "Migration baseline for $MAIN_BRANCH" \
      "$MAIN_REF" "$MAIN_SOURCE" "$MAIN_TREE" "$APPROVED_MAIN_TREE")" "$BASE_NEW")
    EXPECTED_COUNT=2 ;;
  diverged)
    BASE_NEW=$(commit_tree "$APPROVED_BASE_TREE" "$(message \
      "Migration common baseline for $MAIN_BRANCH and $MAINT_BRANCH" \
      "merge-base" "$BASE_SOURCE" "$BASE_SOURCE_TREE" "$APPROVED_BASE_TREE")")
    MAIN_NEW=$(commit_tree "$APPROVED_MAIN_TREE" "$(message \
      "Migration baseline for $MAIN_BRANCH" \
      "$MAIN_REF" "$MAIN_SOURCE" "$MAIN_TREE" "$APPROVED_MAIN_TREE")" "$BASE_NEW")
    MAINT_NEW=$(commit_tree "$APPROVED_MAINT_TREE" "$(message \
      "Migration baseline for $MAINT_BRANCH" \
      "$MAINT_REF" "$MAINT_SOURCE" "$MAINT_TREE" "$APPROVED_MAINT_TREE")" "$BASE_NEW")
    EXPECTED_COUNT=3 ;;
esac

# Validate the new graph by object ID before any ref is created.
[[ "$(g rev-parse "$MAIN_NEW^{tree}")" == "$APPROVED_MAIN_TREE" ]] || fail "new $MAIN_BRANCH tree mismatch"
[[ "$(g rev-parse "$MAINT_NEW^{tree}")" == "$APPROVED_MAINT_TREE" ]] || fail "new $MAINT_BRANCH tree mismatch"
[[ "$(g rev-parse "$BASE_NEW^{tree}")" == "$APPROVED_BASE_TREE" ]] || fail "new base tree mismatch"
[[ -z "$(g show -s --format=%P "$BASE_NEW")" ]] || fail "new base commit is not a root commit"
[[ "$(g merge-base --all "$MAIN_NEW" "$MAINT_NEW")" == "$BASE_NEW" ]] ||
  fail "new merge base is not exactly the synthetic base"
[[ "$(g rev-list --count "$MAIN_NEW" "$MAINT_NEW")" == "$EXPECTED_COUNT" ]] ||
  fail "new graph does not contain exactly $EXPECTED_COUNT commit(s)"
case "$RELATION" in
  equal) [[ "$MAIN_NEW" == "$MAINT_NEW" ]] || fail "equal tips were not preserved" ;;
  main-ancestor)
    is_ancestor "$MAIN_NEW" "$MAINT_NEW" || fail "$MAIN_BRANCH is not an ancestor of $MAINT_BRANCH"
    ! is_ancestor "$MAINT_NEW" "$MAIN_NEW" || fail "unexpected reverse ancestry" ;;
  maint-ancestor)
    is_ancestor "$MAINT_NEW" "$MAIN_NEW" || fail "$MAINT_BRANCH is not an ancestor of $MAIN_BRANCH"
    ! is_ancestor "$MAIN_NEW" "$MAINT_NEW" || fail "unexpected reverse ancestry" ;;
  diverged)
    ! is_ancestor "$MAIN_NEW" "$MAINT_NEW" || fail "unexpected ancestry $MAIN_BRANCH -> $MAINT_BRANCH"
    ! is_ancestor "$MAINT_NEW" "$MAIN_NEW" || fail "unexpected ancestry $MAINT_BRANCH -> $MAIN_BRANCH" ;;
esac

BASE_REF="$REF_PREFIX/BASE"
MAIN_CONSTRUCTION_REF="$REF_PREFIX/heads/$MAIN_BRANCH"
MAINT_CONSTRUCTION_REF="$REF_PREFIX/heads/$MAINT_BRANCH"
printf 'create %s %s\ncreate %s %s\ncreate %s %s\n' \
  "$BASE_REF" "$BASE_NEW" "$MAIN_CONSTRUCTION_REF" "$MAIN_NEW" \
  "$MAINT_CONSTRUCTION_REF" "$MAINT_NEW" | g update-ref --stdin ||
  fail "could not create construction refs (they must not already exist); no refs were changed"

TMP_MANIFEST="$MANIFEST.tmp.$$"
jq -n \
  --arg created "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" \
  --arg operator "$OPERATOR" --arg approval "$APPROVAL" \
  --arg git_version "$(git --version)" --arg object_format "$OBJECT_FORMAT" \
  --arg relation "$RELATION" --argjson signed "$([[ ${#SIGN_ARGS[@]} -gt 0 ]] && echo true || echo false)" \
  --arg author "$AUTHOR_IDENT" --arg committer "$COMMITTER_IDENT" \
  --arg main_branch "$MAIN_BRANCH" --arg main_ref "$MAIN_REF" \
  --arg main_source "$MAIN_SOURCE" --arg main_tree "$MAIN_TREE" \
  --arg maint_branch "$MAINT_BRANCH" --arg maint_ref "$MAINT_REF" \
  --arg maint_source "$MAINT_SOURCE" --arg maint_tree "$MAINT_TREE" \
  --arg base_source "$BASE_SOURCE" --arg base_source_tree "$BASE_SOURCE_TREE" \
  --arg base_new "$BASE_NEW" --arg base_tree "$APPROVED_BASE_TREE" \
  --arg main_new "$MAIN_NEW" --arg approved_main_tree "$APPROVED_MAIN_TREE" \
  --arg maint_new "$MAINT_NEW" --arg approved_maint_tree "$APPROVED_MAINT_TREE" \
  --argjson count "$EXPECTED_COUNT" \
  --arg base_ref "$BASE_REF" --arg main_cref "$MAIN_CONSTRUCTION_REF" \
  --arg maint_cref "$MAINT_CONSTRUCTION_REF" \
  --arg main_override "$MAIN_TREE_ARG" --arg maint_override "$MAINT_TREE_ARG" \
  --arg base_override "$BASE_TREE_ARG" '
  {
    schema: "lean-baseline-manifest/v1",
    created_at_utc: $created,
    operator: $operator,
    approval: $approval,
    git_version: $git_version,
    object_format: $object_format,
    relation: $relation,
    signed: $signed,
    identities: {author: $author, committer: $committer},
    source: {
      main: {branch: $main_branch, ref: $main_ref, commit: $main_source, tree: $main_tree},
      maintenance: {branch: $maint_branch, ref: $maint_ref, commit: $maint_source, tree: $maint_tree},
      merge_base: {commit: $base_source, tree: $base_source_tree}
    },
    baseline: {
      base: {commit: $base_new, tree: $base_tree, tree_override: ($base_override != "")},
      main: {commit: $main_new, tree: $approved_main_tree, tree_override: ($main_override != "")},
      maintenance: {commit: $maint_new, tree: $approved_maint_tree,
        tree_override: ($maint_override != "")},
      commit_count: $count,
      construction_refs: {($base_ref): $base_new, ($main_cref): $main_new, ($maint_cref): $maint_new}
    },
    target_refs: {("refs/heads/" + $main_branch): $main_new,
      ("refs/heads/" + $maint_branch): $maint_new}
  }' >"$TMP_MANIFEST"
mv "$TMP_MANIFEST" "$MANIFEST"

printf 'RELATION=%s\nBASE_NEW=%s\nMAIN_NEW=%s\nMAINT_NEW=%s\nMANIFEST=%s\n' \
  "$RELATION" "$BASE_NEW" "$MAIN_NEW" "$MAINT_NEW" "$MANIFEST"
