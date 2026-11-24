# Manual operator playbook

This is the step-by-step procedure for a clean-cut migration. Follow it by hand or alongside the [agent skill](../.github/skills/clean-cut-migration/SKILL.md); both use the same run directory, journal and checkpoint. The [technical guide](README.md) explains the design and what each check proves.

Run the commands one stage at a time from the tooling checkout. Each **Gate** needs the accountable owner's approval before you continue. Replace every placeholder with an approved value, and stop at any failure or doubt; [recovery and resume](#recovery-and-resume) covers what to do next.

## Open or resume a run

### Open a new run

Agree on the mode (a rehearsal against a disposable target, or production), the operator, the approval reference (the change record that authorizes the migration, such as `CHG-1234`) and a unique run ID. Set `RUN_ID` to a new single directory name and `ACTOR` to the operator, then open the run before any discovery or remote operation:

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

Keep the run directory private. Git ignores it, but it is not encrypted and is not a durable backup.

### Fill in the inputs

Fill in `inputs.json` in the run directory using the [field reference](#inputsjson-fields). This step follows the opening block because that block creates the file, and any lookups the values need, such as source refs, are then journaled with the run. `main` and `26A` are example names; the scripts have no default branch names. The operator, approval reference and commit identity are written into every baseline commit, so anyone who can read the target sees them, and changing them means rebuilding the baseline.

Record the freeze, backup and rollback owners and the acceptance checks in `state.json`. Inputs record intent; every action, including `create_if_missing` and `archive_source_after_acceptance`, still needs approval at its gate.

### Load the inputs in every shell

Each shell-tool call can start a fresh process, so variables, functions and the working directory do not carry over. Start every call with this block, using approved path overrides where supplied:

```bash
set -Eeuo pipefail
umask 077
export GIT_NO_REPLACE_OBJECTS=1
ROOT=$(git rev-parse --show-toplevel)
SCRIPTS="$ROOT/gh-to-gh-propagation/scripts"
: "${RUN_DIR:?use the approved run directory}" "${ACTOR:?set the operator}"
journal() { python3 "$SCRIPTS/journal.py" --run-dir "$RUN_DIR" --actor "$ACTOR" --phase "$PHASE" --attempt "$ATTEMPT" "$@"; }
INPUTS=${INPUTS:-"$RUN_DIR/inputs.json"}
jq -er -f "$SCRIPTS/check-inputs.jq" "$INPUTS" >/dev/null
SOURCE_HOST=$(jq -er '.source.host' "$INPUTS")
SOURCE_REPO=$(jq -er '.source.repository' "$INPUTS")
TARGET_HOST=$(jq -er '.target.host' "$INPUTS")
TARGET_REPO=$(jq -er '.target.repository' "$INPUTS")
BRANCHES=$(jq -ec -f "$SCRIPTS/branch-inputs.jq" "$INPUTS")
BASE_BRANCH=$(jq -r '.base' <<<"$BRANCHES")
DEV_BRANCH=$(jq -r '.development' <<<"$BRANCHES")
BASE_REF=$(jq -r '.source_base_ref' <<<"$BRANCHES")
DEV_REF=$(jq -r '.source_development_ref' <<<"$BRANCHES")
for ref in "$BASE_REF" "$DEV_REF" "refs/heads/$BASE_BRANCH" "refs/heads/$DEV_BRANCH"; do
  git check-ref-format "$ref"
done
git check-ref-format --branch "$BASE_BRANCH" >/dev/null
git check-ref-format --branch "$DEV_BRANCH" >/dev/null
SOURCE_GH_API_VERSION=$(jq -er '.api_versions.source' "$INPUTS")
TARGET_GH_API_VERSION=$(jq -er '.api_versions.target' "$INPUTS")
export SOURCE_GH_API_VERSION TARGET_GH_API_VERSION
EXCEPTIONS=$(jq -er '.exceptions_file' "$INPUTS")
[[ $EXCEPTIONS == /* ]] || EXCEPTIONS="$RUN_DIR/$EXCEPTIONS"
BACKUP="$RUN_DIR/source-archive-backup.git"
CONSTRUCTION="$RUN_DIR/source-construction.git"
MANIFEST="$RUN_DIR/lean-baseline-manifest.json"
BRANCH_ARGS=(--base-branch "$BASE_BRANCH" --development-branch "$DEV_BRANCH"
  --main-ref "$BASE_REF" --maint-ref "$DEV_REF")
```

The block stops while `inputs.json` is incomplete. [`check-inputs.jq`](scripts/check-inputs.jq) prints one line for each missing or invalid field, such as `approval_reference: required`, and `git check-ref-format` then checks the branch and ref names. Correct the file and run the block again. Use real names and references: the check confirms a value's form, not that it is true.

### Resume a run or switch interfaces

Use the original `RUN_DIR`. Skip the opening block: do not copy the templates again or reinitialize any file.

1. Set `RUN_DIR`, `ACTOR`, `PHASE` and a new `ATTEMPT` number, then run the block above.
2. Read `state.json`, the journal, the inputs, the manifest and the latest numbered reports.
3. Compare repository IDs, live refs and settings, the tooling report and open decisions with the record. To compare the tooling, write a new report with the stage A command and diff it with the last one. An `intent` without a recorded result means the outcome is unknown; reconcile it with the [recovery table](#recovery-and-resume).
4. Append a `resume` or `handoff` event that references `state.json`. A v1 run that has no journal starts one now and references the existing evidence, without back-filling earlier events.
5. Get fresh approval before the next remote change.

## Command and evidence discipline

These rules apply to every stage.

- Run commands from the tooling checkout, never from a source or target working tree. Resolve absolute paths once and record them in `state.json`.
- Use Bash with `set -Eeuo pipefail`, `umask 077` and `GIT_NO_REPLACE_OBJECTS=1`, and leave tracing off.
- Pass credentials only through `gh` and Git credential helpers, never as command arguments. Leave the global Git identity and credential settings unchanged.
- Set `PHASE` and `ATTEMPT` as the [journal events](#journal-events) reference describes. Before each command, journal an `intent` with its stage, non-secret arguments and destination. Afterwards, journal `pass`, `fail` or `blocked` with the exit code and a numbered evidence reference.
- Write each attempt's logs and reports to new numbered files.
- When a nonzero exit is possible, capture the status, inspect it and stop the phase if needed. Never append `|| true`. If you pipe through `tee`, keep `pipefail` and the script's own exit status.
- Never run the publication or configuration scripts in a loop that retries failures.
- Journal each owner's `decision` or `approval`, with its exact scope and reference, before the action it covers, including actions taken outside the CLI.
- Keep journal actions short. Do not paste commands or transcripts.
- Keep `state.json` current with the [checkpoint keys](#statejson-keys).
- Never edit past journal events; append a correction instead.
- If evidence cannot be written, stop. If the action already ran, reconcile its result before trying again.

The journal keeps the chronology, and `state.json` is the checkpoint for handoff. The pattern for one step, here inspecting the frozen source:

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

## A. Tooling, authentication and target preparation

Work through the [publication blocker checklist](README.md#publication-blockers-check-before-construction) from this stage on. For a target that does not exist yet, review the intended organization and enterprise controls and integrations before asking for it to be created.

**Gate: target preparation.** Record the operator mode, the canonical source identity, the target host and name, the intended visibility, and permission to create or use the empty target and to disable its Actions. Verify the actual target state below, including the rules for both branches, before capture. A denied, unreadable or inconclusive check is a blocker, never a pass.

Check `git`, Bash, `gh`, `jq` and Python 3, plus Git LFS when the source uses it and signing tools when signatures are required. If a tool is missing, report it and ask for approval to install it; do not skip the checks that need it.

```bash
git --version
gh --version
jq --version
gh auth status --hostname "$SOURCE_HOST"
gh auth status --hostname "$TARGET_HOST"
python3 -m unittest discover -s "$ROOT/gh-to-gh-propagation/tests" -v
```

Record the tooling revision, any uncommitted script changes and the hash of each script, and reference the report in `state.json`. For a committed script, the hash equals its blob ID in that revision.

```bash
{
  git -C "$ROOT" rev-parse HEAD
  git -C "$ROOT" status --porcelain --untracked-files=all -- gh-to-gh-propagation/scripts
  for script in "$SCRIPTS"/*; do
    hash=$(git -C "$ROOT" hash-object "$script")
    printf '%s %s\n' "$hash" "${script##*/}"
  done
} > "$RUN_DIR/reports/tooling-$ATTEMPT.txt"
```

Keep credential and debug output out of the evidence. If authentication fails, have the operator sign in to that host securely and repeat the check. Confirm each API version with a successful read-only call and the host's documentation. Never fall back to another API version or read a missing field as a default.

Read the source identity, then the target identity if the target exists:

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

If the target lookup fails, stop and resolve access or existence first. Create a missing target only when `target.create_if_missing` is `true` and the gate approval covers it. Check `gh repo create --help` for the installed version, then create the approved `OWNER/REPO` with the approved visibility and no initial content: leave out README, license and `.gitignore` options, `--source`, `--push` and `--clone`.

```bash
VISIBILITY=$(jq -er '.target.visibility' "$INPUTS")
GH_HOST="$TARGET_HOST" gh repo create "$TARGET_REPO" "--$VISIBILITY"
```

Read the target identity again and confirm its host and path, repository ID, active state and emptiness. For a new or existing target, its `visibility` must match `target.visibility`.

Once both identities are confirmed, load the canonical HTTPS clone URLs. Repeat these two assignments in every later shell.

```bash
SOURCE_URL=$(jq -er '.clone_url' "$RUN_DIR/source-identity.json")
TARGET_URL=$(jq -er '.clone_url' "$RUN_DIR/target-identity.json")
git ls-remote "$TARGET_URL"
```

Only a successful listing with no output shows that the target has no refs. Any output or error blocks publication. Save the Actions permissions, then, with target-preparation approval, disable Actions and confirm that the last command prints `false`:

```bash
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" > "$RUN_DIR/target-actions-before.json"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PUT "repos/$TARGET_REPO/actions/permissions" -F enabled=false
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" --jq '.enabled'
```

Read the active rules for both branch names. The endpoint answers for branches that do not exist yet:

```bash
for branch in "$BASE_BRANCH" "$DEV_BRANCH"; do
  encoded=$(jq -rn --arg name "$branch" '$name | @uri')
  gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
    --paginate "repos/$TARGET_REPO/rules/branches/$encoded?per_page=100" \
    --jq '.[] | {type,ruleset_id,ruleset_source_type,ruleset_source}'
done > "$RUN_DIR/reports/target-rules-$ATTEMPT.txt"
```

Empty output does not rule out push rules, required checks or integrations. Review the rule parameters and inherited policy with the responsible administrator, record a disposition for every rule, and resolve any signing requirement before building. Organization apps and webhooks keep working while Actions is disabled, so their owners review them as well.

## B. Capture the frozen source

Confirm with the source owner that the freeze is in effect and the backup arrangements are verified, and journal both. Clone only into new paths. If a path already exists, treat the run as a resume; never delete the path.

```bash
git clone --mirror "$SOURCE_URL" "$BACKUP"
git --git-dir="$BACKUP" fsck --full
git --git-dir="$BACKUP" rev-list --all | sort -u > "$RUN_DIR/source-original-commit-oids.txt"
git clone --mirror "$SOURCE_URL" "$CONSTRUCTION"
git --git-dir="$CONSTRUCTION" fsck --full
diff -u \
  <(git --git-dir="$BACKUP" for-each-ref --format='%(refname) %(objectname)' | sort) \
  <(git --git-dir="$CONSTRUCTION" for-each-ref --format='%(refname) %(objectname)' | sort)
```

The commit list comes from the backup, which never receives construction refs, so it holds only source commits.

Inventory the source refs:

```bash
git ls-remote --refs "$SOURCE_URL" > "$RUN_DIR/reports/source-refs-$ATTEMPT.txt"
git ls-remote "$SOURCE_URL" 'refs/pull/*' > "$RUN_DIR/reports/source-pull-refs-$ATTEMPT.txt"
git --git-dir="$BACKUP" for-each-ref \
  --format='%(refname) %(objectname) %(objecttype) %(subject)' \
  > "$RUN_DIR/reports/source-backup-refs-$ATTEMPT.txt"
```

List the Git LFS files across the archive's whole history, not only the tips:

```bash
git --git-dir="$BACKUP" lfs ls-files --all --size > "$RUN_DIR/reports/source-lfs-files-$ATTEMPT.txt"
```

If there are any, confirm the approved source LFS endpoint, account for `.lfsconfig` and Git config overrides, set `SOURCE_LFS_URL` to that reviewed, credential-free endpoint, and fetch the payloads:

```bash
git --git-dir="$BACKUP" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
git --git-dir="$CONSTRUCTION" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
```

Journal the successful payload backup, the recovery check and the location of the durable backup. A local mirror is neither an immutable off-host backup nor a backup of GitHub metadata.

Measure the archive. Add `(cd "$BACKUP" && git-sizer --verbose)` if `git-sizer` is installed. To list objects that no ref reaches, run `git --git-dir="$BACKUP" fsck --full --no-reflogs --unreachable`; the result is diagnostic, so delete nothing.

```bash
{
  git --git-dir="$BACKUP" count-objects -vH
  git --git-dir="$BACKUP" rev-list --objects --all --disk-usage
} > "$RUN_DIR/reports/source-size-$ATTEMPT.txt"
bash "$SCRIPTS/rank-blobs.sh" --git-dir "$BACKUP" --limit 50 > "$RUN_DIR/reports/source-blobs-$ATTEMPT.txt"
```

Inspect the source tips with the journal pattern in [command and evidence discipline](#command-and-evidence-discipline). Read its `KEY=VALUE` output as data; never `source` it, and never use the output of a failed inspection.

```bash
INSPECT="$RUN_DIR/reports/inspect-$ATTEMPT.txt"
kv() { sed -n "s/^$1=//p" "$INSPECT"; }
MAIN_SOURCE=$(kv MAIN_SOURCE); MAIN_TREE=$(kv MAIN_TREE)
MAINT_SOURCE=$(kv MAINT_SOURCE); MAINT_TREE=$(kv MAINT_TREE)
MERGE_BASE=$(kv MERGE_BASE)
```

Review the trees that will be published, their largest files and any content that still points at the archive:

```bash
bash "$SCRIPTS/rank-blobs.sh" --git-dir "$CONSTRUCTION" --limit 50 -- \
  --no-walk "$MAIN_SOURCE" "$MAINT_SOURCE" "$MERGE_BASE" > "$RUN_DIR/reports/selected-blobs-$ATTEMPT.txt"
for tree in "$MERGE_BASE^{tree}" "$MAIN_TREE" "$MAINT_TREE"; do
  git --git-dir="$CONSTRUCTION" ls-tree -r --long "$tree"
done > "$RUN_DIR/reports/selected-trees-$ATTEMPT.txt"
for tree in "$MAIN_TREE" "$MAINT_TREE"; do
  for path in .lfsconfig .gitmodules; do
    if git --git-dir="$CONSTRUCTION" cat-file -e "$tree:$path" 2>/dev/null; then
      git --git-dir="$CONSTRUCTION" show "$tree:$path"
    fi
  done
done
git --git-dir="$CONSTRUCTION" grep -n -F -e "$SOURCE_REPO" "$MAIN_TREE" "$MAINT_TREE" ||
  { status=$?; test "$status" -eq 1; }
```

For each large file and each archive reference, the owners decide whether to change it in an approved cleaned tree or keep it. The [technical guide](README.md) explains what to look for in §6.4 and the size limits in §6.2.

## C. Construct the approved baseline

**Gate: construction.** The owners approve the two frozen commit IDs, the selected trees, the ancestry and merge base, the measured size, any content overrides, the commit identity and the signing choice. Journal the approval.

Set `MAIN_SOURCE` and `MAINT_SOURCE` to the approved base and development commit IDs; the scripts keep the older `main` and `maint` labels. Set the commit identity in this shell only, add the signing option when `signing.required` is `true`, then build:

```bash
GIT_AUTHOR_NAME=$(jq -er '.commit_identity.name' "$INPUTS")
GIT_AUTHOR_EMAIL=$(jq -er '.commit_identity.email' "$INPUTS")
export GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME"
export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
OPERATOR=$(jq -er '.operator' "$INPUTS")
APPROVAL=$(jq -er '.approval_reference' "$INPUTS")
BUILD_ARGS=(--main-commit "$MAIN_SOURCE" --maint-commit "$MAINT_SOURCE"
  --approval "$APPROVAL" --operator "$OPERATOR" --manifest "$MANIFEST")
SIGNING=$(jq -r '.signing.required' "$INPUTS")
if [[ $SIGNING == true ]]; then
  KEY_REFERENCE=$(jq -r '.signing.key_reference // ""' "$INPUTS")
  if [[ -n $KEY_REFERENCE ]]; then BUILD_ARGS+=(--signing-key "$KEY_REFERENCE"); else BUILD_ARGS+=(--sign); fi
fi
bash "$SCRIPTS/build-baseline.sh" build --git-dir "$CONSTRUCTION" "${BRANCH_ARGS[@]}" "${BUILD_ARGS[@]}"
```

A blank `signing.key_reference` signs with the configured key. Append `--main-tree`, `--maint-tree` or `--base-tree` to `BUILD_ARGS` only for approved cleaned trees that exist in the construction mirror and whose differences were reviewed. Journal every extra argument and run the command exactly as approved.

Check the manifest's source commit IDs, trees, topology, signing state and `target_refs` against the approval, and look at the new graph:

```bash
git --git-dir="$CONSTRUCTION" log --graph --format='%h %s%n%(trailers)' \
  "refs/migration/heads/$BASE_BRANCH" "refs/migration/heads/$DEV_BRANCH"
jq . "$MANIFEST"
```

`build` creates the construction refs before it writes the manifest. If it fails after that point, inspect both before retrying.

To rebuild before publication, for example after the owners approve a newer source tip, rename the old manifest (`build` will not overwrite it) and delete the construction refs:

```bash
git --git-dir="$CONSTRUCTION" for-each-ref --format='delete %(refname)' refs/migration/ |
  git --git-dir="$CONSTRUCTION" update-ref --stdin
```

This deletes every ref under `refs/migration/`, so first check that the source has none of its own there.

## D. Preflight, publish and verify

Build the publication arguments once and reuse them. The first run is a dry run and changes nothing:

```bash
PUBLISH_ARGS=(--manifest "$MANIFEST" --git-dir "$CONSTRUCTION"
  --source-url "$SOURCE_URL" --target-url "$TARGET_URL"
  --target-host "$TARGET_HOST" --target-repo "$TARGET_REPO"
  --max-push-bytes "$(jq -er '.max_push_bytes' "$INPUTS")")
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}"
```

If the dry run stops on active rules or a root `.lfsconfig`, complete the owner review first, then add `--rules-reviewed` or `--lfsconfig-reviewed` to `PUBLISH_ARGS` and run the dry run again.

**Gate: publication.** Journal the passing dry run and the approval, tied to the exact manifest, target ID, refs and commit IDs, Actions state and LFS plan. Then repeat the same arguments with `--apply`:

```bash
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}" --apply
```

Never raise the size limit to get past a platform limit, remove a failing rule check, or switch to another target URL. A changed manifest or destination needs a new publication approval. Keep the source frozen throughout.

After a successful publication, or after an interruption where the target shows exactly the approved refs, verify a fresh mirror. Use a new mirror path and report name for each attempt:

```bash
VERIFY_MIRROR="$RUN_DIR/target-verification-$ATTEMPT.git"
VERIFY_REPORT="$RUN_DIR/reports/verify-$ATTEMPT.json"
git clone --mirror "$TARGET_URL" "$VERIFY_MIRROR"
bash "$SCRIPTS/verify-lean-repo.sh" --manifest "$MANIFEST" --repo "$VERIFY_MIRROR" \
  --source-commits "$RUN_DIR/source-original-commit-oids.txt" \
  --lfs-url "${TARGET_URL%/}/info/lfs" \
  --archive-reference "$SOURCE_URL" --report "$VERIFY_REPORT"
```

GitHub's canonical HTTPS clone URLs end in `.git`; confirm this before deriving the LFS URL. When the source and target repository names differ, also pass `--archive-reference "$SOURCE_REPO"`. The same `OWNER/REPO` can be valid on two hosts, so review each hit in context. Always pass `--source-commits`, and `--lfs-url` when the baseline uses LFS.

| Exit | Action |
|---|---|
| `0` | Journal the pass and continue to the remaining gates. |
| `1` | Hard failure. Stop acceptance, keep the evidence and resolve the cause. |
| `2` | Fix the inputs or prerequisites, then rerun with a new report name. |
| `3` | Get an owner disposition for every review item, remediate where required and rerun. Exit `3` is not a pass. |
| Other | An unexpected command error stopped the script before it wrote a report, for example a malformed `.lfsconfig`. Fix the cause and rerun. |

Review flags never waive a hard failure. Pass `--submodules-reviewed` only after checking the pinned commits and nested modules without archive credentials. A report can keep review items that have documented, approved dispositions (technical guide §10).

## E. Configuration and final acceptance

The loading block sets `EXCEPTIONS` from `exceptions_file`; keep that file out of version control. Run the configuration dry run:

```bash
CONFIG_ARGS=(--source "$SOURCE_REPO" --target "$TARGET_REPO"
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST")
bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}"
```

Read the environment plan as well as the exit code, because a dry run can exit `0` with blocked environments. Resolve those with their owners before asking for apply approval. The script copies a limited set of settings (technical guide §8).

For the apply, ask the operator for the exact confirmation line the script prints and set `CONFIRM` to their response. Then apply and set the default branch:

```bash
printf '%s\n' "$CONFIRM" | bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}" --apply
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PATCH "repos/$TARGET_REPO" -f default_branch="$BASE_BRANCH" --silent
actual_default=$(gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" --jq .default_branch)
[[ "$actual_default" == "$BASE_BRANCH" ]]
```

Both writes must fall within the approved configuration scope. If the source and target default branches are meant to differ, record the parity finding as an owner-approved difference; never hide a wrong target default. Keep Actions disabled and settle unsupported configuration with the accountable owners.

Fill in every manual-evidence field truthfully, with dates as `YYYY-MM-DD`; technical guide [§9](README.md#9-configuration-parity-validation) describes the file. The untouched template is incomplete on purpose, and the validator rejects it.

```bash
bash "$SCRIPTS/validate-config-parity.sh" "${CONFIG_ARGS[@]}" \
  --exceptions "$EXCEPTIONS" --report "$RUN_DIR/reports/parity-$ATTEMPT.json"
```

Parity exits `0` only when every compared item is resolved and the manual evidence is complete. Exit `1` means unresolved differences or unknowns, or pending or missing manual evidence. Exit `2` means invalid inputs, a missing tool or failed authentication, the same repository on both sides, or a core API or runtime error. Either stops acceptance. The validator overwrites an existing report, so keep a new name for each attempt.

Once the configuration is ready and controlled automation is approved, apply the approved Actions policy rather than a new repository's defaults, then run the named CI and deployment checks. `PUT repos/$TARGET_REPO/actions/permissions` with `-F enabled=true` turns on only the switch, so review allowed actions, workflow permissions, runners and environment policy first. Record run IDs, outcomes and environment evidence without secret values, and keep this live evidence separate from the static configuration comparison.

Complete technical guide §10, §14 and §15: measured size, merges, fresh clones, nested submodules, builds, live automation and the rollback rehearsal on both branches. Cutover approval needs a final parity pass and no open mandatory gate.

**Gate: cutover.** Before routing developers or integrations to the target, journal the owners' go or no-go, the manifest, the verification and parity reports, the live acceptance evidence, the source freeze and rollback readiness. If archival is out of scope, record the source's actual unarchived state, its owner and the freeze controls.

If the agreed scope includes archival, get the separate final archival approval and recheck the source identity and drift. Then archive the source and confirm that the last command prints `true`:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  --method PATCH "repos/$SOURCE_REPO" -F archived=true
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" --jq '.archived'
```

Confirm the target is still active. Treat a failed API call as "not archived" until a read returns `true`.

End either path with a `handoff` that references the final checkpoint, the archival state and any open owner actions, and mark the run done only for its accepted scope. Keep the run evidence and backups; never clean up repositories or run directories automatically.

## Recovery and resume

When a check fails or a blocker appears:

1. Stop the phase. Journal `blocked` with the observation and evidence, and mark the checkpoint blocked.
2. Present the compliant options, their effects and who can carry out each one, including deferring or stopping. Examples: arrange a trusted signing identity and rebuild; ask the policy owner how the initial branches may be created; choose a newly approved target.
3. Journal the operator's `decision`.
4. Get scoped approval for each in-scope change, or hand off to the authorized owner and wait for their evidence. Enterprise policy changes belong to its administrators, and `--rules-reviewed` records a completed review; it never bypasses a rule.
5. Rerun the failed check and every gate it affects in a new attempt, compare the live refs and settings, and journal the result.
6. Resume only when the blocker is cleared. A changed target or manifest needs a new publication approval.

| Observed state | What to do |
|---|---|
| Clone or capture interrupted | Check which directories are complete, validate their refs and objects, and confirm the source is still frozen. Keep the failed attempt and use a new path; never delete or change the backup. |
| Construction refs exist without a valid manifest | Stop and record the refs. Remove them with the stage C cleanup and rebuild in a new attempt; never overwrite the refs or reconstruct a manifest or approval from partial output. |
| Source tips changed after approval | Stop. Capture and approve a new baseline in a new attempt; the old manifest cannot be reused. If publication already happened, reconcile the published state first. |
| Publication error or lost connection | Read the target refs and compare them with the manifest, then follow the matching row below. Until a read succeeds, the outcome is unknown. |
| After a publication error, the target has no refs | LFS objects may already be uploaded. Run the preflight again and get retry approval. |
| After a publication error, the target has exactly the manifest refs | Publication succeeded. Verify with a fresh mirror and never publish again. |
| After a publication error, the target has other refs | Stop and keep the evidence. Never force-push or reset the target. |
| Configuration apply failed | Inventory the target before another apply. Existing environments may be partly configured and the copier never changes them, so reconcile them under a new approval. Keep Actions disabled. |
| Verification reports `REVIEW` | Record an owner and disposition for each item, and resolve archive dependencies and incomplete checks. The phase passes only when every item is remediated or has an approved disposition. |
| Developer commits exist after cutover | The exact-baseline checks no longer apply. Keep the original mirror and report, verify approved ancestry and target-only changes, and follow the rollback procedure if requested. |
| Approval, credentials or tools unavailable | Mark the phase blocked and ask for the specific missing item. Never skip the check or change permissions without approval. |
| Rollback requested | Preserve both repositories, coordinate the write freeze and get approval for each rollback action. Restore the approved routing and port target-only changes to each branch separately. Unarchive only with approval, and delete or recreate a repository only on a further explicit request after all work is preserved. |

## Run directory reference

Both interfaces read and write the three files below. The scripts write the rest of the run directory: the mirrors, the reports and the manifest, whose fields are listed in technical guide [§6.5](README.md#65-build-the-baseline-commits-locally). Technical guide [§9](README.md#9-configuration-parity-validation) describes `config-exceptions.json`.

### `inputs.json` fields

Start from the [template](../.github/skills/clean-cut-migration/templates/inputs.json); its defaults suit a rehearsal. The loading block runs [`check-inputs.jq`](scripts/check-inputs.jq), which lists every field that still needs a value. Runs opened with the v1 template keep it, with `main` and `maintenance` in place of `base` and `development`.

| Field | Value | Used in |
|---|---|---|
| `schema` | `clean-cut-migration-inputs/v2`, as copied. | Every input check |
| `mode` | `rehearsal` (default) or `production`. | Every approval |
| `source.host`, `target.host` | Host name only, such as `github.com` or `example.ghe.com`, with no scheme, path, port or credentials. | Every stage |
| `source.repository`, `target.repository` | `OWNER/REPO`. The same name on two hosts is valid; the same repository on both sides is not. | Every stage |
| `target.create_if_missing` | `true` to create a missing target. Default `false`. | Stage A |
| `target.visibility` | `private` (default), `internal` or `public`: the visibility of a new target, and the expected visibility of an existing one. | Stage A |
| `branches.base`, `branches.development` | Target branch names, which have no defaults. `base` becomes the default branch. The names must differ, and neither may be a directory prefix of the other, such as `dev` and `dev/next`. | Stages A to E |
| `branches.source_base_ref`, `branches.source_development_ref` | Full source refs, such as `refs/heads/release/26A`, when they differ from `refs/heads/<branch>`; otherwise blank. Use branches or lightweight tags. `publish-baseline.sh` compares the advertised ref value, which for an annotated tag is the tag object, so an annotated tag always reports source drift. | Stages B to D |
| `api_versions.source`, `api_versions.target` | GitHub REST API version for each host, default `2026-03-10`. Confirm that each host supports it. | Stages A, D and E |
| `operator` | The person running the migration. Becomes the `Migration-Operator` trailer and the manifest's `operator`. | Stage C |
| `approval_reference` | ID of the change record that authorizes the migration, such as `CHG-1234`. Becomes the `Migration-Approval` trailer and the manifest's `approval`. | Stage C |
| `commit_identity.name`, `commit_identity.email` | Author and committer of the baseline commits. They must satisfy the target's commit-metadata rules. | Stage C |
| `signing.required`, `signing.key_reference` | `true` when the target requires signed commits. Leave the key reference blank to sign with the configured key, or give a GPG key ID or SSH key path; never private-key contents. | Stage C |
| `max_push_bytes` | Largest estimated pack to push, default `2000000000`, which is below GitHub's 2 GB push limit. Never raise it to get past a platform limit. | Stage D |
| `size_acceptance.metric`, `size_acceptance.threshold` | How the size reduction is measured and the result it must reach, such as a fresh clone's `size-pack` and at most 20% of the source's. Agree both before construction. | Final acceptance (guide §15) |
| `exceptions_file` | Configuration evidence file, default `config-exceptions.json`. A relative path resolves against the run directory. | Stage E |
| `archive_source_after_acceptance` | `true` when archiving the source is in scope. Default `false`. | Cutover |
| `rehearsal_evidence_reference` | The accepted rehearsal's run ID or report. Required for `production`. | Production intake |

### `state.json` keys

The opening block writes `schema`, `run_id`, `phase` and `status`; add the other keys as the run proceeds. No script reads the file, so these names are a convention that keeps handoffs readable.

| Key | Content |
|---|---|
| `schema`, `run_id` | `clean-cut-migration-state/v1` and the run ID. |
| `mode`, `phase`, `status` | The run mode, the current phase and its status: `pending`, `in_progress`, `blocked` or `done`. |
| `paths` | Absolute paths of the tooling checkout, run directory, mirrors and manifest. |
| `tooling` | The tooling commit and the latest `reports/tooling-<attempt>.txt`. |
| `repositories` | Host, `OWNER/REPO`, numeric ID and canonical clone URL of the source and the target. |
| `owners` | The freeze, backup, rollback and configuration owners. |
| `acceptance` | The size metric and threshold, backup destination, and named CI, build and deployment checks. |
| `approvals` | One entry per approval: gate, approver, exact scope (resource, manifest or action), reference and UTC time. |
| `blockers` | Each open blocker's gate, cause, owner and chosen resolution. |
| `evidence` | Report paths and exit codes, with static parity kept apart from live acceptance evidence. |

### Journal events

`journal.py` appends one JSON object per line to `journal.jsonl`, with `phase`, `actor`, `action`, `attempt`, `event`, `run` and `utc`, plus `reference` and `exit_code` when given. It never rewrites a line, so correct a mistake with a new event.

Name the phases `intake`, `preparation` (stage A), `capture` (B), `construction` (C), `publication` (D), `configuration` and `acceptance` (E), `cutover`, `archival` and `rollback`. Raise `ATTEMPT` for each retry and each resumed session, and never reuse a number within a run, because report names include it.

| Event | When | `--reference` |
|---|---|---|
| `intent` | Before a command or manual action. | The report it will write, if any |
| `pass` | The action succeeded. | Its evidence |
| `fail` | The action failed. | Its evidence |
| `blocked` | The phase cannot continue until an owner acts. | Required: the evidence |
| `decision` | The operator chose a path, such as a blocker resolution. | Required: where the decision is recorded |
| `approval` | An owner approved a gate, with its exact scope. | Required: the approval reference |
| `resume` | A session continues an existing run. | Required: `state.json` |
| `handoff` | Control passes to another operator or interface, or the run ends. | Required: `state.json` |
