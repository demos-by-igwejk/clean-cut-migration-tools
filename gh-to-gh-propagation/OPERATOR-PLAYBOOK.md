# Manual operator playbook

Use this playbook from the tooling checkout, with or without an agent. The [technical guide](README.md) explains the graph, checks, and acceptance criteria. These are staged Bash commands, **not one script to run from top to bottom**. Record approvals from the accountable owners. Stop on failure or uncertainty; do not execute placeholders literally.

## Open or resume a run

For a new run, agree on rehearsal (disposable target) or production, an operator, a change reference, and a unique run ID. Set `RUN_ID` to a new single directory name and `ACTOR` to the operator. Initialize before discovery or any remote operation:

```bash
set -Eeuo pipefail
umask 077
ROOT=$(git rev-parse --show-toplevel)
SCRIPTS="$ROOT/gh-to-gh-propagation/scripts"
RUNS="$ROOT/gh-to-gh-propagation/.migration-runs"
[[ ${RUN_ID:?set a unique run ID} =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ ]]
: "${ACTOR:?set the operator}"
mkdir -p "$RUNS"
RUN_DIR="$RUNS/$RUN_ID"
mkdir "$RUN_DIR"  # Must be new. For an existing run, use resume below.
mkdir "$RUN_DIR/logs" "$RUN_DIR/reports"
PHASE=intake; ATTEMPT=1
journal() { python3 "$SCRIPTS/journal.py" --run-dir "$RUN_DIR" --actor "$ACTOR" --phase "$PHASE" --attempt "$ATTEMPT" "$@"; }
journal --event intent --action "Open migration run"
TEMPLATES="$ROOT/.github/skills/clean-cut-migration/templates"
cp "$TEMPLATES/inputs.json" "$TEMPLATES/config-exceptions.json" "$RUN_DIR/"
jq -n --arg id "$RUN_ID" '{schema:"clean-cut-migration-state/v1",run_id:$id,phase:"intake",status:"in_progress"}' > "$RUN_DIR/state.json"
journal --event pass --action "Opened run and initialized checkpoint" --reference state.json
```

Fill `inputs.json` with the intended mode, explicit hosts and repositories, intended target visibility, **both** target branch names, optional full source refs, identities, API versions, signing requirements, size threshold, and rehearsal reference. The base branch is the target's intended GitHub default; development is the other retained line. `main` and `26A` are examples, not defaults. Record freeze/backup/rollback owners and acceptance checks in `state.json`. Inputs express intent, not approval. Keep evidence private; the ignored directory is neither encrypted nor a durable backup.

For **resume, rollback, or switching interfaces**, use the original `RUN_DIR`; do not run the creation block, copy templates again, or reinitialize files. Set `ROOT`, `SCRIPTS`, `ACTOR`, `PHASE` and a new positive `ATTEMPT`; define `journal` as above. Read the checkpoint, journal, inputs, manifest and last numbered reports. Verify repository IDs, live refs/settings, script hashes and outstanding decisions. A missing result after an intent means the outcome is unknown. Use the recovery table below. Append a `resume` or `handoff` event referencing the checkpoint; for a v1 run without a journal, start it now and reference existing evidence without inventing earlier entries. Obtain fresh approval for the next remote mutation.

## Command and evidence discipline

Run commands from the tooling checkout, not from a source or target working tree. Resolve absolute paths once and retain them in the run state. Shell-tool calls may start fresh processes: repeat the validated setup in every call rather than assuming variables, functions, working directories, or exports persist.

Use Bash with `set -Eeuo pipefail`, `umask 077`, `GIT_NO_REPLACE_OBJECTS=1`, and no tracing. Pass secrets only through the existing credential mechanisms, not command arguments. Do not set global Git identity or rewrite credentials.

Before each command, record its stage, non-secret arguments, and intended destination. Capture its exit code and non-secret result afterward. Use new numbered logs and reports per attempt. For expected nonzero results, capture the status explicitly, inspect it, and stop the phase if needed; never append `|| true` to make a failed step look successful. If piping through `tee`, retain `pipefail` and the script's actual exit status. Never call publication/configuration scripts in a loop that automatically retries failures.

**Every phase below uses the journal.** Set `PHASE` and `ATTEMPT` for that phase, append `intent` before acting, and `pass`, `fail`, or `blocked` afterward with the exit code when known and a numbered evidence reference. Use a short action description, not a pasted command or transcript. Record each owner's `decision` or `approval` with its exact scope and reference before the action, including actions outside the CLI. Keep `state.json` current with mode, phase/status (`pending`, `in_progress`, `blocked`, `done`), identities/IDs, script revision/hashes, approvals, outstanding blockers, and artifact paths. The journal preserves chronology; the checkpoint supports handoff. Do not edit past events; append a correction. Stop if evidence cannot be written; if the action already ran, reconcile before trying it again.

Example pattern, after setting up the branch arguments and acquiring the construction mirror:

```bash
PHASE=capture
report="reports/inspect-$ATTEMPT.txt"
[[ ! -e "$RUN_DIR/$report" ]]
journal --event intent --action "Inspect frozen source refs" --reference "$report"
if bash "$SCRIPTS/build-baseline.sh" inspect --git-dir "$CONSTRUCTION" "${BRANCH_ARGS[@]}" > "$RUN_DIR/$report"; then
  journal --event pass --action "Inspected frozen refs" --exit-code 0 --reference "$report"
else
  rc=$?
  journal --event blocked --action "Source inspection failed" --exit-code "$rc" --reference "$report"
  exit "$rc"
fi
```

Example setup after the operator has selected paths and filled the input file:

```bash
set -Eeuo pipefail
umask 077
export GIT_NO_REPLACE_OBJECTS=1
ROOT=$(git rev-parse --show-toplevel)
SCRIPTS="$ROOT/gh-to-gh-propagation/scripts"
: "${RUN_DIR:?use the approved run directory}"
INPUTS=${INPUTS:-"$RUN_DIR/inputs.json"}
SOURCE_HOST=$(jq -er '.source.host' "$INPUTS")
SOURCE_REPO=$(jq -er '.source.repository' "$INPUTS")
TARGET_HOST=$(jq -er '.target.host' "$INPUTS")
TARGET_REPO=$(jq -er '.target.repository' "$INPUTS")
BRANCHES=$(jq -ec -f "$SCRIPTS/branch-inputs.jq" "$INPUTS")
BASE_BRANCH=$(jq -r '.base' <<<"$BRANCHES")
DEV_BRANCH=$(jq -r '.development' <<<"$BRANCHES")
BASE_REF=$(jq -r '.source_base_ref' <<<"$BRANCHES")
DEV_REF=$(jq -r '.source_development_ref' <<<"$BRANCHES")
git check-ref-format "$BASE_REF"
git check-ref-format "$DEV_REF"
SOURCE_GH_API_VERSION=$(jq -er '.api_versions.source' "$INPUTS")
TARGET_GH_API_VERSION=$(jq -er '.api_versions.target' "$INPUTS")
export SOURCE_GH_API_VERSION TARGET_GH_API_VERSION
BACKUP="$RUN_DIR/source-archive-backup.git"
CONSTRUCTION="$RUN_DIR/source-construction.git"
MANIFEST="$RUN_DIR/lean-baseline-manifest.json"
BRANCH_ARGS=(--base-branch "$BASE_BRANCH" --development-branch "$DEV_BRANCH"
  --main-ref "$BASE_REF" --maint-ref "$DEV_REF")
```

Replace the example paths with approved overrides when supplied. Validate the JSON types and required nonempty fields **before** this setup; `jq -e` alone does not reject an empty string. Validate branch/ref names with `git check-ref-format`, disallow URL credentials and query strings, and reject input fields intended as arbitrary command fragments. A JSON boolean such as `create_if_missing` or `archive_source_after_acceptance` expresses intent, not authorization.

The templates intentionally contain blanks. Fill real operator/owner/reference/date values; do not substitute dummy approval evidence. Use `YYYY-MM-DD` dates in configuration evidence. Resolve relative exception paths against `RUN_DIR`, not the caller's working directory.

## A. Tooling, authentication, and target preparation

Start with the [prerequisite blocker checklist](README.md#publication-blockers-check-before-construction). For a planned target, review intended organization/enterprise controls and integrations before requesting creation. **Gate: target preparation.** Record operator mode, canonical source identity, target host/name, intended visibility, permission to create or use the empty target, and permission to disable Actions. Verify actual target state below, including effective rules for both branches, before capture/construction. A denied or unreadable check is not a pass.

Check `git`, Bash, `gh`, `jq`, Python 3, and Git LFS when used. Check signing tooling if signatures are required. If a tool is absent, report the prerequisite and request installation approval rather than silently skipping its checks.

```bash
git --version
gh --version
jq --version
gh auth status --hostname "$SOURCE_HOST"
gh auth status --hostname "$TARGET_HOST"
python3 -m unittest discover -s "$ROOT/gh-to-gh-propagation/tests" -v
```

Do not capture credential/debug output. If authentication fails, ask the operator to authenticate securely for that host and repeat the check. Confirm API versions through successful read-only calls and host documentation; do not silently downgrade an unsupported API or reinterpret missing fields as defaults.

Read source identity, then read target identity if it exists:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" \
  --jq '{id,full_name,html_url,clone_url,ssh_url,archived,visibility,default_branch}' \
  > "$RUN_DIR/source-identity.json"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" \
  --jq '{id,full_name,html_url,clone_url,ssh_url,archived,visibility,default_branch}' \
  > "$RUN_DIR/target-identity.json"
```

If target lookup fails, stop and resolve access/existence before proceeding. After explicit creation approval, use the installed `gh repo create --help` and create the approved `OWNER/REPO` with `GH_HOST="$TARGET_HOST"`, the approved visibility, and no README, license, `.gitignore`, `--source`, `--push`, or `--clone`. For a private target the command is `GH_HOST="$TARGET_HOST" gh repo create "$TARGET_REPO" --private`. Reread its identity and validate the resolved host/path, repository ID, visibility, active state, and emptiness.

After both identities are validated, load canonical HTTPS clone URLs for subsequent steps:

```bash
SOURCE_URL=$(jq -er '.clone_url' "$RUN_DIR/source-identity.json")
TARGET_URL=$(jq -er '.clone_url' "$RUN_DIR/target-identity.json")
git ls-remote "$TARGET_URL"
```

Only a **successful** empty ref listing proves that no refs are advertised. Any output or error blocks new publication. Save target Actions permissions read-only, then after target-preparation approval disable Actions and confirm:

```bash
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" > "$RUN_DIR/target-actions-before.json"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PUT "repos/$TARGET_REPO/actions/permissions" -F enabled=false
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" --jq '.enabled'
```

Require `false`. Run the two-branch read-only rules query in the prerequisite checklist, record rule/push-policy dispositions and resolve any signing requirement before building. Organization integrations need owner review separately; Actions being disabled does not disable them.

## B. Capture the frozen source

Record freeze confirmation and verified backup arrangements. Clone only into fresh paths. A pre-existing path triggers resume handling, not deletion:

```bash
git clone --mirror "$SOURCE_URL" "$BACKUP"
git --git-dir="$BACKUP" fsck --full
git --git-dir="$BACKUP" rev-list --all | sort -u > "$RUN_DIR/source-original-commit-oids.txt"
git clone --mirror "$SOURCE_URL" "$CONSTRUCTION"
git --git-dir="$CONSTRUCTION" fsck --full
diff -u \
  <(git --git-dir="$BACKUP" for-each-ref --format='%(refname) %(objectname)' | sort) \
  <(git --git-dir="$CONSTRUCTION" for-each-ref --format='%(refname) %(objectname)' | sort)
bash "$SCRIPTS/build-baseline.sh" inspect --git-dir "$CONSTRUCTION" "${BRANCH_ARGS[@]}" \
  > "$RUN_DIR/baseline-inspect.txt"
bash "$SCRIPTS/rank-blobs.sh" --git-dir "$BACKUP" --limit 50
```

Do not parse a failed inspection. Read `KEY=VALUE` output as data, never `source` it. The source commit list must come from the backup before any construction refs exist.

Determine LFS usage across archived history, not just the tips. If LFS is used, confirm the approved source endpoint and account for `.lfsconfig`/Git-config overrides. With `SOURCE_LFS_URL` set to that reviewed, credential-free endpoint:

```bash
git --git-dir="$BACKUP" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
git --git-dir="$CONSTRUCTION" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
```

Record successful payload backup and recovery verification, and the controlled durable backup location. Do not claim a local mirror is an immutable off-host backup or a backup of all platform metadata. Inspect selected trees, gitlinks, archive references, and retained sizes as described in runbook sections 6.2-6.4.

## C. Construct the approved baseline

**Gate: construction.** Record owner approval of the two frozen OIDs, selected trees, ancestry/merge base, size, content overrides, identity and signing choice. Set `MAIN_SOURCE` and `MAINT_SOURCE` to the approved base-line and development-line source commit IDs respectively (legacy script labels). Set the author/committer identity in this shell only:

```bash
GIT_AUTHOR_NAME=$(jq -er '.commit_identity.name' "$INPUTS")
GIT_AUTHOR_EMAIL=$(jq -er '.commit_identity.email' "$INPUTS")
export GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME"
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
OPERATOR=$(jq -er '.operator' "$INPUTS")
APPROVAL=$(jq -er '.approval_reference' "$INPUTS")
bash "$SCRIPTS/build-baseline.sh" build --git-dir "$CONSTRUCTION" "${BRANCH_ARGS[@]}" \
  --main-commit "$MAIN_SOURCE" --maint-commit "$MAINT_SOURCE" \
  --approval "$APPROVAL" --operator "$OPERATOR" --manifest "$MANIFEST"
```

If required, add `--sign` or `--signing-key KEY_REFERENCE`, never private-key contents. Supply approved `--main-tree`, `--maint-tree`, or `--base-tree` overrides only when those tree objects exist in the construction mirror and their differences were reviewed. Record every extra argument; use the actual approved command, not the unsigned/unmodified example above when overrides are required.

Read the manifest and verify its source OIDs, trees, topology, signing state, and `target_refs` against approval. A build may create construction refs before a manifest write fails; inspect both before retrying.

## D. Preflight, publish, and verify

Build a reviewed argument array; add documented review flags only after the respective approvals:

```bash
PUBLISH_ARGS=(--manifest "$MANIFEST" --git-dir "$CONSTRUCTION"
  --source-url "$SOURCE_URL" --target-url "$TARGET_URL"
  --target-host "$TARGET_HOST" --target-repo "$TARGET_REPO"
  --max-push-bytes "$(jq -er '.max_push_bytes' "$INPUTS")")
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}"
```

**Gate: publication.** Journal the successful dry-run result and approval tied to the exact manifest, target ID, ref/OID set, Actions state and LFS plan. Use the same reviewed array, including any justified `--rules-reviewed` or `--lfsconfig-reviewed` flag:

```bash
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}" --apply
```

Do not increase a size limit to evade a platform constraint, remove a failing rule check, or substitute another target URL. A changed manifest or destination invalidates publication approval. Keep source writes frozen for the whole operation.

After success (or observed exact publication following an interruption), choose an unused mirror path and report name for this attempt:

```bash
VERIFY_MIRROR="$RUN_DIR/target-verification-$ATTEMPT.git"
VERIFY_REPORT="$RUN_DIR/reports/verify-$ATTEMPT.json"
git clone --mirror "$TARGET_URL" "$VERIFY_MIRROR"
bash "$SCRIPTS/verify-lean-repo.sh" --manifest "$MANIFEST" --repo "$VERIFY_MIRROR" \
  --source-commits "$RUN_DIR/source-original-commit-oids.txt" \
  --lfs-url "${TARGET_URL%/}/info/lfs" \
  --archive-reference "$SOURCE_URL" --report "$VERIFY_REPORT"
```

The canonical HTTPS URLs returned by GitHub end in `.git`; confirm this before deriving the LFS endpoint. Add `--archive-reference "$SOURCE_REPO"` when source and target names differ. Across hosts, the same `OWNER/REPO` can be valid in both; review hits in context rather than declaring every unqualified occurrence an archive dependency. Never omit source-overlap or LFS verification to get a pass.

| Verification exit | Required action                                                                                                                            |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `0`               | Record the pass and proceed to remaining gates.                                                                                            |
| `1`               | Hard failure; stop publication acceptance. Preserve evidence and resolve the cause.                                                        |
| `2`               | Fix inputs/prerequisites, then rerun to a new report.                                                                                      |
| `3`               | Read every review item, obtain owner disposition, remediate where required, and rerun as appropriate. Do not relabel it an automatic pass. |

Review exemptions do not waive hard failures. `--submodules-reviewed` requires actual verification of pinned commits and nested modules without archive credentials. Review items may remain in a report with documented, approved dispositions as permitted by the runbook.

## E. Configuration and final acceptance

Set `EXCEPTIONS` to the resolved input-file override or `$RUN_DIR/config-exceptions.json`. Keep it outside version control.

```bash
CONFIG_ARGS=(--source "$SOURCE_REPO" --target "$TARGET_REPO"
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST")
bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}"
```

Read the environment plan as well as the exit code: a dry run can exit `0` with blocked environments. Resolve blockers manually with owners before requesting apply approval. The script's supported settings are a subset, not a complete migration.

For apply, ask the operator for the exact canonical confirmation printed by that script. Set `CONFIRM` to the operator's accepted non-secret response; only then:

```bash
printf '%s\n' "$CONFIRM" | bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}" --apply
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PATCH "repos/$TARGET_REPO" -f default_branch="$BASE_BRANCH" --silent
actual_default=$(gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" --jq .default_branch)
[[ "$actual_default" == "$BASE_BRANCH" ]]
```

Both writes must be within the approved configuration scope. If source and target defaults intentionally differ, record the exact parity finding and owner-approved difference; do not mask an incorrect target default. Keep Actions disabled, and resolve unsupported configuration with the accountable owners. Fill all manual-evidence fields truthfully. The untouched exceptions template is deliberately incomplete and the validator must reject it.

```bash
bash "$SCRIPTS/validate-config-parity.sh" "${CONFIG_ARGS[@]}" \
  --exceptions "$EXCEPTIONS" --report "$RUN_DIR/reports/parity-$ATTEMPT.json"
```

Parity exits `0` only when compared items are resolved and manual evidence is complete. Exit `1` means unresolved differences, unknowns, or pending/missing manual evidence; exit `2` means invalid inputs or a core API/runtime error. Both stop acceptance.

After configuration readiness and explicit controlled-automation approval, enable the approved Actions policy (do not blindly restore a new repository's default permissions), then execute the named CI/deployment checks. Enabling only the switch uses `PUT repos/$TARGET_REPO/actions/permissions` with `-F enabled=true`; allowed-actions, workflow permissions, runners, and environment policy must already have been reviewed. Capture run IDs, outcomes, and environment evidence without secret values. Keep live acceptance evidence distinct from static configuration comparison.

Complete runbook sections 10, 14, and 15, including measured size, merges, fresh clones, nested submodules, builds, live automation, and the two-branch rollback rehearsal. Require a final parity pass and no unresolved mandatory gate before cutover approval.

**Gate: cutover.** Before routing developers or integrations, journal the owners' go/no-go, manifest, verification and parity reports, live acceptance evidence, source freeze and rollback readiness. If archival is out of scope, record the actual unarchived state, owner and freeze controls.

If the agreed scope includes archival, obtain the separate final source-archival approval, recheck source identity and drift, and then:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  --method PATCH "repos/$SOURCE_REPO" -F archived=true
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" --jq '.archived'
```

If archiving, require `true` and verify the target remains active. Never interpret a failed API call as successful archival. End either path with a `handoff` referencing the final checkpoint, archival state and outstanding owner actions; mark the run done only for its accepted scope. Preserve run evidence and backups; do not perform automatic cleanup of repositories or run directories.

## Recovery and resume

At any blocker, stop the phase and journal `blocked` with the observation and evidence; mark the checkpoint blocked. Present compliant options and their effects (including defer/stop), identify who can implement each, and journal the operator's selected `decision`. For example, arrange a trusted signing identity and rebuild, obtain policy-owner guidance on permitted initial branch creation, or choose a newly approved target. Do not change enterprise policy or treat `--rules-reviewed` as a bypass. Obtain scoped approval for each in-scope change, or hand off to the authorized owner and wait for evidence. Re-run the failed check and affected downstream gates in a numbered attempt, compare live refs/settings, journal the result, and resume only when cleared. A changed target or manifest requires fresh publication approval.

| Observed state                                             | Required behavior                                                                                                                                                                                                                                                                                          |
| ---------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Clone/capture interrupted                                  | Check which directories are complete, validate refs/objects, and confirm the source freeze. Preserve failed attempts; request a fresh attempt path rather than deleting or mutating the backup.                                                                                                            |
| Construction refs exist without a valid manifest           | Stop for reconciliation using the runbook. Do not overwrite refs or reconstruct approval from partial output.                                                                                                                                                                                              |
| Source tips changed after approval                         | Stop. Capture and approve a new baseline in a new attempt; the old manifest is not reusable. If publication occurred, reconcile the published state before any new attempt.                                                                                                                                |
| Publication returned an error or the connection was lost   | Read target refs successfully and compare with the manifest. No refs: LFS uploads may remain; request retry approval after preflight. Exactly the approved refs/OIDs: verify with a fresh mirror and do not republish. Partial/different refs: stop and preserve evidence; do not force-push or reset.     |
| Configuration apply failed                                 | Inventory current target state before another apply. Existing environments may be only partly configured and are deliberately preserved by the copier; reconcile them under new approval. Keep Actions disabled.                                                                                           |
| Verification reports `REVIEW`                              | Record each item's owner and disposition; resolve archive dependencies and incomplete checks. Do not mark the whole phase passed solely because it was not a hard failure.                                                                                                                                 |
| Developer commits exist after cutover                      | Do not run initial exact-ref/count expectations as if the target were still at its baseline. Preserve the initial mirror/report, verify approved ancestry and target-only changes, and use the rollback procedure if requested.                                                                            |
| Approval, credentials, or necessary tooling is unavailable | Mark the phase blocked and ask for the specific missing input. Never skip the check or change permissions without approval.                                                                                                                                                                                |
| Rollback is requested                                      | Preserve both repositories, coordinate the write freeze, and obtain an action-specific approval. Restore approved routing and port target-only changes separately on both branches. Unarchive only on explicit approval; delete/recreate only on an additional explicit request after preserving all work. |
