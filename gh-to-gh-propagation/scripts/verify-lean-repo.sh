#!/usr/bin/env bash
# Verify a fresh mirror of the published target against the baseline manifest.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage: verify-lean-repo.sh --manifest FILE --repo MIRROR.git [--lfs-url URL] \
  [--source-commits FILE] [--archive-reference TEXT]... [--submodules-reviewed] \
  [--report FILE]

--repo must be a fresh `git clone --mirror` of the target, taken after publication.
--lfs-url is the target LFS endpoint (for example https://HOST/OWNER/REPO.git/info/lfs);
  it is required when the baseline uses Git LFS and is forced in a temporary clone so a
  committed .lfsconfig cannot redirect the check to the archive.
--source-commits is a file of every source commit's full ID, one per line, generated
  in the source mirror without the construction refs:
  git rev-list --exclude='refs/migration/*' --all (adjust the pattern if build used
  another --ref-prefix).
  Without it, overlap is checked only for the manifest's source commits.
--archive-reference is literal text to search for in the branch tips (for example the
  archive repository's OWNER/REPO or URL); repeat it for several values.
--submodules-reviewed records that owners reviewed the submodules and turns those
  review items into passes.
--report writes a JSON report and refuses to overwrite an existing file.

Hard failures (exit 1): object format or ref set differs from the manifest; shallow
mirror; a manifest commit is missing; tree, merge base, root, ancestry or commit-count
mismatch; source commits present; a blob above 100 MiB; LFS in use without git-lfs or
--lfs-url; LFS objects that fail to download from the target endpoint, or a commit
that fails `git lfs fsck`; a failed temporary clone or git grep.
Review items (exit 3 when no hard failure): .lfsconfig endpoint or fetch-filter keys,
gitlinks or .gitmodules URLs (relative URLs resolve against the new repository),
archive-reference hits, and a skipped full source-overlap check.
Exit codes: 0 pass; 1 hard failure; 2 usage or unreadable input; 3 review needed.
USAGE
}

usage_error() { printf 'ERROR: %s\n' "$*" >&2; usage >&2; exit 2; }

MANIFEST=""
REPO=""
LFS_URL=""
SOURCE_COMMITS=""
SUBMODULES_REVIEWED=0
REPORT=""
ARCHIVE_REFS=()
while (($#)); do
  case "$1" in
    --manifest|--repo|--lfs-url|--source-commits|--archive-reference|--report)
      (($# >= 2)) || usage_error "$1 requires a value"
      case "$1" in
        --manifest) MANIFEST=$2 ;;
        --repo) REPO=$2 ;;
        --lfs-url) LFS_URL=$2 ;;
        --source-commits) SOURCE_COMMITS=$2 ;;
        --archive-reference) [[ -n "$2" ]] || usage_error "--archive-reference must not be empty"
          ARCHIVE_REFS+=("$2") ;;
        --report) REPORT=$2 ;;
      esac
      shift 2 ;;
    --submodules-reviewed) SUBMODULES_REVIEWED=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done
[[ -n "$MANIFEST" && -n "$REPO" ]] || usage_error "--manifest and --repo are required"
[[ -r "$MANIFEST" ]] || usage_error "cannot read manifest: $MANIFEST"
[[ -z "$SOURCE_COMMITS" || -r "$SOURCE_COMMITS" ]] || usage_error "cannot read $SOURCE_COMMITS"
[[ -z "$REPORT" || ! -e "$REPORT" ]] || usage_error "report exists; refusing to overwrite: $REPORT"
command -v jq >/dev/null || usage_error "jq is required"
jq -e '.schema == "lean-baseline-manifest/v1"' "$MANIFEST" >/dev/null ||
  usage_error "not a lean-baseline-manifest/v1 file: $MANIFEST"

export GIT_NO_REPLACE_OBJECTS=1
g() { git --git-dir="$REPO" "$@"; }
g rev-parse --git-dir >/dev/null 2>&1 || usage_error "not a Git repository: $REPO"

TMP=$(migration_mktemp)
trap 'rm -rf "$TMP"' EXIT
RESULTS="$TMP/results.tsv"
: >"$RESULTS"
record() {
  local detail
  detail=$(printf '%s' "$3" | tr '\t\n' '  ')
  printf '%s\t%s\t%s\n' "$1" "$2" "$detail" >>"$RESULTS"
  printf '%-6s %s: %s\n' "$1" "$2" "$detail"
}
pass() { record PASS "$1" "$2"; }
hard() { record FAIL "$1" "$2"; }
review() { record REVIEW "$1" "$2"; }
m() { jq -r "$1" "$MANIFEST"; }

is_ancestor() {
  local rc=0
  g merge-base --is-ancestor "$1" "$2" 2>/dev/null || rc=$?
  return "$rc"
}

OBJECT_FORMAT=$(g rev-parse --show-object-format 2>/dev/null || printf 'sha1')
if [[ "$(m '.object_format')" == "$OBJECT_FORMAT" ]]; then
  pass object-format "$OBJECT_FORMAT"
else
  hard object-format "repository uses $OBJECT_FORMAT; manifest says $(m '.object_format')"
fi

if [[ "$(g rev-parse --is-shallow-repository)" == "false" ]]; then
  pass not-shallow "complete history present"
else
  hard not-shallow "mirror is shallow; take a full git clone --mirror"
fi

EXPECTED_REFS=$(jq -r '.target_refs | to_entries[] | "\(.value)\t\(.key)"' "$MANIFEST" | sort)
ACTUAL_REFS=$(g for-each-ref --format='%(objectname)%09%(refname)' | sort)
if [[ "$ACTUAL_REFS" == "$EXPECTED_REFS" ]]; then
  pass ref-set "$(printf '%s\n' "$EXPECTED_REFS" | awk -F '\t' '{ printf "%s%s", sep, $2; sep=" " }')"
else
  UNEXPECTED=$(comm -13 <(printf '%s\n' "$EXPECTED_REFS") <(printf '%s\n' "$ACTUAL_REFS") |
    awk -F '\t' 'NF { printf "%s%s=%s", sep, $2, $1; sep=" " }')
  MISSING=$(comm -23 <(printf '%s\n' "$EXPECTED_REFS") <(printf '%s\n' "$ACTUAL_REFS") |
    awk -F '\t' 'NF { printf "%s%s=%s", sep, $2, $1; sep=" " }')
  hard ref-set "unexpected or changed: ${UNEXPECTED:-none}; missing or changed: ${MISSING:-none}"
fi

RELATION=$(m '.relation')
MAIN_BRANCH=$(m '.source.main.branch')
MAINT_BRANCH=$(m '.source.maintenance.branch')
MAIN_NEW=$(m '.target_refs["refs/heads/" + .source.main.branch]')
MAINT_NEW=$(m '.target_refs["refs/heads/" + .source.maintenance.branch]')
BASE_NEW=$(m '.baseline.base.commit')
GRAPH_OK=1
for oid in "$MAIN_NEW" "$MAINT_NEW" "$BASE_NEW"; do
  [[ "$(g cat-file -t "$oid" 2>/dev/null || true)" == "commit" ]] || {
    hard commit-present "manifest commit $oid is missing from the mirror"
    GRAPH_OK=0
  }
done

if ((GRAPH_OK)); then
  for side in main maintenance base; do
    case "$side" in
      main) commit=$MAIN_NEW; label=$MAIN_BRANCH ;;
      maintenance) commit=$MAINT_NEW; label=$MAINT_BRANCH ;;
      base) commit=$BASE_NEW; label=base ;;
    esac
    expected=$(jq -r --arg s "$side" '.baseline[$s].tree' "$MANIFEST")
    actual=$(g rev-parse "$commit^{tree}")
    if [[ "$actual" == "$expected" ]]; then pass "tree.$label" "$actual"
    else hard "tree.$label" "expected $expected, found $actual"; fi
  done

  BASES=$(g merge-base --all "$MAIN_NEW" "$MAINT_NEW" || true)
  if [[ "$BASES" == "$BASE_NEW" ]]; then pass merge-base "$BASE_NEW"
  else hard merge-base "expected exactly $BASE_NEW, found $(printf '%s' "$BASES" | tr '\n' ' ')"; fi

  ROOTS=$(g rev-list --max-parents=0 --all)
  if [[ "$ROOTS" == "$BASE_NEW" ]]; then pass single-root "$BASE_NEW"
  else hard single-root "expected only $BASE_NEW, found $(printf '%s' "$ROOTS" | tr '\n' ' ')"; fi

  COUNT=$(g rev-list --count --all)
  if [[ "$COUNT" == "$(m '.baseline.commit_count')" ]]; then pass commit-count "$COUNT"
  else hard commit-count "expected $(m '.baseline.commit_count'), found $COUNT"; fi

  A=0; B=0
  is_ancestor "$MAIN_NEW" "$MAINT_NEW" && A=1
  is_ancestor "$MAINT_NEW" "$MAIN_NEW" && B=1
  case "$RELATION" in
    equal) want="1 1" ;;
    main-ancestor) want="1 0" ;;
    maint-ancestor) want="0 1" ;;
    diverged) want="0 0" ;;
    *) want="invalid" ;;
  esac
  if [[ "$A $B" == "$want" ]]; then pass ancestry "$RELATION"
  else hard ancestry "relation $RELATION expects '$want' ($MAIN_BRANCH->$MAINT_BRANCH, reverse); found '$A $B'"; fi
fi

TARGET_COMMITS=$(g rev-list --all 2>/dev/null || true)
PRESENT=""
for oid in $(jq -r '[.source.main.commit, .source.maintenance.commit, .source.merge_base.commit]
  | map(select(. != "")) | unique[]' "$MANIFEST"); do
  if g cat-file -e "$oid" 2>/dev/null; then PRESENT="$PRESENT $oid"; fi
done
if [[ -n "$PRESENT" ]]; then hard source-commits "source objects present in target:$PRESENT"
else pass source-commits "manifest source commits are absent"; fi
if [[ -n "$SOURCE_COMMITS" ]]; then
  printf '%s\n' "$TARGET_COMMITS" | awk 'NF' >"$TMP/target-commits"
  OVERLAP=$(grep -Fx -f "$TMP/target-commits" "$SOURCE_COMMITS" | tr '\n' ' ' || true)
  if [[ -n "$OVERLAP" ]]; then hard source-overlap "target commits found in source history: $OVERLAP"
  else pass source-overlap "no target commit appears in $(awk 'NF { n++ } END { print n + 0 }' "$SOURCE_COMMITS") source commits"; fi
else
  review source-overlap "full source history not supplied (--source-commits); only manifest commits checked"
fi

SIZES=$(g rev-list --objects --all | awk '{ print $1 }' |
  g cat-file --batch-check='%(objecttype) %(objectname) %(objectsize)' |
  awk '$1 == "blob" { if ($3 + 0 > 104857600) over = over " " $2 ":" $3
    if ($3 + 0 > 52428800) warn++; if ($3 + 0 > max) max = $3 + 0 }
    END { printf "%s|%d|%.0f", over, warn, max }')
IFS='|' read -r OVER WARN50 MAXBLOB <<<"$SIZES"
if [[ -n "$OVER" ]]; then hard blob-size "blobs above 100 MiB:$OVER"
else pass blob-size "largest blob $MAXBLOB bytes; $WARN50 blob(s) above 50 MiB"; fi

TIPS=$(printf '%s\n%s\n' "$MAIN_NEW" "$MAINT_NEW" | awk '!seen[$0]++')
LFS_USED=0
for c in $TARGET_COMMITS; do
  rc=0
  g grep -q -I -e 'filter=lfs' "$c" -- ':(glob)**/.gitattributes' || rc=$?
  case "$rc" in 0) LFS_USED=1 ;; 1) ;; *) hard lfs-detect "git grep failed on $c" ;; esac
done
if ((LFS_USED == 0)); then
  pass lfs "no filter=lfs attributes in any commit"
elif ! git lfs version >/dev/null 2>&1; then
  hard lfs "baseline uses LFS but git-lfs is not installed; pointers and objects are unverified"
elif [[ -z "$LFS_URL" ]]; then
  hard lfs "baseline uses LFS; pass --lfs-url with the target LFS endpoint"
else
  CLONE="$TMP/lfs-clone"
  if GIT_LFS_SKIP_SMUDGE=1 git clone --quiet --no-checkout "$REPO" "$CLONE" >"$TMP/clone.log" 2>&1; then
    git -C "$CLONE" config lfs.url "$LFS_URL"
    git -C "$CLONE" config remote.origin.lfsurl "$LFS_URL"
    git -C "$CLONE" config lfs.storage "$TMP/target-lfs"
    git -C "$CLONE" config lfs.fetchinclude ""
    git -C "$CLONE" config lfs.fetchexclude ""
    if git -C "$CLONE" lfs fetch --all origin >"$TMP/lfs-fetch.log" 2>&1; then
      pass lfs-fetch "downloaded all referenced objects from $LFS_URL"
    else
      hard lfs-fetch "git lfs fetch --all from $LFS_URL failed: $(tail -n 3 "$TMP/lfs-fetch.log")"
    fi
    for c in $(git -C "$CLONE" rev-list --all); do
      if git -C "$CLONE" lfs fsck --objects --pointers "$c" >"$TMP/fsck.log" 2>&1; then
        pass "lfs-fsck.$c" "pointers canonical and objects present"
      else
        hard "lfs-fsck.$c" "$(tail -n 5 "$TMP/fsck.log")"
      fi
    done
  else
    hard lfs "temporary clone failed: $(tail -n 3 "$TMP/clone.log")"
  fi
fi

for c in $TIPS; do
  g cat-file -e "$c:.lfsconfig" 2>/dev/null || continue
  KEYS=$(g config --blob "$c:.lfsconfig" --name-only --list | sort -u | tr '\n' ' ')
  RISKY=$(printf '%s\n' $KEYS | awk 'tolower($0) ~ /^lfs\.(url|pushurl|fetchinclude|fetchexclude)$/ ||
    tolower($0) ~ /^remote\..*\.(lfsurl|lfspushurl)$/' | tr '\n' ' ')
  if [[ -n "$RISKY" ]]; then
    review "lfsconfig.$c" "committed .lfsconfig sets $RISKY; clones may fetch from or exclude another endpoint"
  else
    pass "lfsconfig.$c" "keys: $KEYS"
  fi
done

redact() { sed -E 's#(://)[^/@]+@#\1[REDACTED]@#'; }
for c in $TIPS; do
  GITLINKS=$(g ls-tree -r "$c" | awk '$1 == "160000" { n++ } END { print n + 0 }')
  URLS=""
  RELATIVE=""
  if g cat-file -e "$c:.gitmodules" 2>/dev/null; then
    URLS=$(g config --blob "$c:.gitmodules" --get-regexp '^submodule\..*\.url$' 2>/dev/null |
      awk '{ print $2 }' | redact | tr '\n' ' ' || true)
    RELATIVE=$(printf '%s\n' $URLS | awk '/^\.\.?\//' | tr '\n' ' ')
  fi
  if ((GITLINKS == 0)) && [[ -z "$URLS" ]]; then
    pass "submodules.$c" "no gitlinks or .gitmodules"
  elif ((SUBMODULES_REVIEWED)); then
    pass "submodules.$c" "reviewed: $GITLINKS gitlink(s); urls: ${URLS:-none}"
  else
    review "submodules.$c" "$GITLINKS gitlink(s); urls: ${URLS:-none}; relative (resolve against the new repo): ${RELATIVE:-none}"
  fi
done

for text in ${ARCHIVE_REFS[@]+"${ARCHIVE_REFS[@]}"}; do
  HITS=""
  for c in $TIPS; do
    rc=0
    found=$(g grep -F -I -l -e "$text" "$c" --) || rc=$?
    case "$rc" in
      0) HITS="$HITS $(printf '%s\n' "$found" | head -n 20 | tr '\n' ' ')" ;;
      1) ;;
      *) hard "archive-reference" "git grep failed on $c" ;;
    esac
  done
  if [[ -n "$HITS" ]]; then review "archive-reference.$text" "found in:$HITS"
  else pass "archive-reference.$text" "not found in branch tips"; fi
done

FAILS=$(awk -F '\t' '$1 == "FAIL"' "$RESULTS" | awk 'END { print NR }')
REVIEWS=$(awk -F '\t' '$1 == "REVIEW"' "$RESULTS" | awk 'END { print NR }')
if ((FAILS > 0)); then RESULT=fail; CODE=1
elif ((REVIEWS > 0)); then RESULT=review; CODE=3
else RESULT=pass; CODE=0
fi
if [[ -n "$REPORT" ]]; then
  jq -R -s --arg result "$RESULT" --arg checked "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" \
    --arg manifest "$MANIFEST" --slurpfile m "$MANIFEST" '
    {schema: "lean-verify-report/v1", checked_at_utc: $checked, result: $result,
     manifest: $manifest, target_refs: $m[0].target_refs,
     checks: (split("\n") | map(select(length > 0) | split("\t")
       | {status: .[0], check: .[1], detail: .[2]}))}' "$RESULTS" >"$REPORT.tmp.$$"
  mv "$REPORT.tmp.$$" "$REPORT"
fi
printf 'RESULT=%s FAIL=%s REVIEW=%s\n' "$RESULT" "$FAILS" "$REVIEWS"
exit "$CODE"
