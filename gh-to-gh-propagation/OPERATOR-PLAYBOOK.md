# Manual operator playbook

This is the step-by-step procedure for a clean-cut migration. Follow it by hand or alongside the [agent skill](../.github/skills/clean-cut-migration/SKILL.md); both use the same run directory, journal and checkpoint. The [technical guide](README.md) explains the design and what each check proves.

> [!CAUTION]
> The agent skill runs the steps in this playbook and links to their headings. When you change a step, command, gate, heading or run file here, make the matching change in [SKILL.md](../.github/skills/clean-cut-migration/SKILL.md) in the same commit, and bring any change to the skill's procedure back here. [Playbook and skill](#playbook-and-skill) lists what the two share.

## Contents

- [How to use this playbook](#how-to-use-this-playbook)
- [Rules for every step](#rules-for-every-step)
- [Start a run](#start-a-run)
  - [S1. Agree on the run basics](#s1-agree-on-the-run-basics)
  - [S2. Open the run](#s2-open-the-run)
  - [S3. Fill in the inputs](#s3-fill-in-the-inputs)
  - [S4. Load the inputs in every shell](#s4-load-the-inputs-in-every-shell)
- [Resume a run or switch interfaces](#resume-a-run-or-switch-interfaces)
  - [R1. Load the run](#r1-load-the-run)
  - [R2. Read the record](#r2-read-the-record)
  - [R3. Compare the record with the live state](#r3-compare-the-record-with-the-live-state)
  - [R4. Journal the resume](#r4-journal-the-resume)
  - [R5. Get fresh approval](#r5-get-fresh-approval)
- [Stage A. Prepare tooling and the target](#stage-a-prepare-tooling-and-the-target)
  - [A1. Review the publication blockers](#a1-review-the-publication-blockers)
  - [A2. Check the tools and authentication](#a2-check-the-tools-and-authentication)
  - [A3. Record the tooling report](#a3-record-the-tooling-report)
  - [A4. Read the repository identities](#a4-read-the-repository-identities)
  - [A5. Gate: target preparation](#a5-gate-target-preparation)
  - [A6. Create the target (only if missing and approved)](#a6-create-the-target-only-if-missing-and-approved)
  - [A7. Confirm the target and load the clone URLs](#a7-confirm-the-target-and-load-the-clone-urls)
  - [A8. Save and disable the target's Actions](#a8-save-and-disable-the-targets-actions)
  - [A9. Read the target rules](#a9-read-the-target-rules)
  - [A10. Review the rules and integrations](#a10-review-the-rules-and-integrations)
- [Stage B. Capture the frozen source](#stage-b-capture-the-frozen-source)
  - [B1. Confirm the freeze or record a test-rehearsal waiver](#b1-confirm-the-freeze-or-record-a-test-rehearsal-waiver)
  - [B2. Mirror the source](#b2-mirror-the-source)
  - [B3. Inventory the source refs](#b3-inventory-the-source-refs)
  - [B4. List the Git LFS files](#b4-list-the-git-lfs-files)
  - [B5. Fetch the LFS payloads (only if B4 lists files)](#b5-fetch-the-lfs-payloads-only-if-b4-lists-files)
  - [B6. Record the backup](#b6-record-the-backup)
  - [B7. Measure the archive](#b7-measure-the-archive)
  - [B8. Inspect the source tips](#b8-inspect-the-source-tips)
  - [B9. Read the inspection values](#b9-read-the-inspection-values)
  - [B10. Review the selected trees](#b10-review-the-selected-trees)
  - [B11. Decide on large files and archive references](#b11-decide-on-large-files-and-archive-references)
- [Stage C. Construct the approved baseline](#stage-c-construct-the-approved-baseline)
  - [C1. Gate: construction](#c1-gate-construction)
  - [C2. Build the baseline](#c2-build-the-baseline)
  - [C3. Check the manifest and the new graph](#c3-check-the-manifest-and-the-new-graph)
  - [C4. Rebuild (only if the owners approve a new baseline)](#c4-rebuild-only-if-the-owners-approve-a-new-baseline)
- [Stage D. Publish and verify](#stage-d-publish-and-verify)
  - [D1. Run the publication dry run](#d1-run-the-publication-dry-run)
  - [D2. Gate: publication](#d2-gate-publication)
  - [D3. Publish](#d3-publish)
  - [D4. Verify a fresh mirror](#d4-verify-a-fresh-mirror)
- [Stage E. Configure, accept and cut over](#stage-e-configure-accept-and-cut-over)
  - [E1. Run the configuration dry run](#e1-run-the-configuration-dry-run)
  - [E2. Gate: configuration apply](#e2-gate-configuration-apply)
  - [E3. Apply the configuration and set the default branch](#e3-apply-the-configuration-and-set-the-default-branch)
  - [E4. Fill in the manual evidence](#e4-fill-in-the-manual-evidence)
  - [E5. Validate configuration parity](#e5-validate-configuration-parity)
  - [E6. Gate: controlled automation](#e6-gate-controlled-automation)
  - [E7. Enable Actions and run the acceptance checks](#e7-enable-actions-and-run-the-acceptance-checks)
  - [E8. Complete final acceptance](#e8-complete-final-acceptance)
  - [E9. Gate: cutover](#e9-gate-cutover)
  - [E10. Gate: archival (only if in scope)](#e10-gate-archival-only-if-in-scope)
  - [E11. Archive the source (only if E10 approved it)](#e11-archive-the-source-only-if-e10-approved-it)
  - [E12. Rehearse the rollback (only in rehearsal mode)](#e12-rehearse-the-rollback-only-in-rehearsal-mode)
  - [E13. Hand off and close the run](#e13-hand-off-and-close-the-run)
- [Roll back a migration](#roll-back-a-migration)
  - [X1. Identify the rollback case](#x1-identify-the-rollback-case)
  - [X2. Gate: rollback](#x2-gate-rollback)
  - [X3. Stop writes to the target](#x3-stop-writes-to-the-target)
  - [X4. Preserve the target](#x4-preserve-the-target)
  - [X5. Unarchive the source (only after archival)](#x5-unarchive-the-source-only-after-archival)
  - [X6. Restore the routing (only after cutover)](#x6-restore-the-routing-only-after-cutover)
  - [X7. Port the target-only changes (only after cutover)](#x7-port-the-target-only-changes-only-after-cutover)
  - [X8. Verify the source branches (only after cutover)](#x8-verify-the-source-branches-only-after-cutover)
  - [X9. Gate: delete and recreate the target (only if requested)](#x9-gate-delete-and-recreate-the-target-only-if-requested)
  - [X10. Delete and recreate the target (only if X9 approved it)](#x10-delete-and-recreate-the-target-only-if-x9-approved-it)
  - [X11. Record the rollback and continue](#x11-record-the-rollback-and-continue)
- [Recover from a failure or blocker](#recover-from-a-failure-or-blocker)
  - [F1. Stop and record the blocker](#f1-stop-and-record-the-blocker)
  - [F2. Present the options](#f2-present-the-options)
  - [F3. Journal the decision](#f3-journal-the-decision)
  - [F4. Get approval or hand off](#f4-get-approval-or-hand-off)
  - [F5. Rerun the failed check](#f5-rerun-the-failed-check)
  - [F6. Resume the run](#f6-resume-the-run)
  - [Recovery by observed state](#recovery-by-observed-state)
- [Playbook and skill](#playbook-and-skill)
- [Run directory reference](#run-directory-reference)
  - [Run directory files](#run-directory-files)
  - [`inputs.json` fields](#inputsjson-fields)
  - [`state.json` keys](#statejson-keys)
  - [Journal events](#journal-events)

## How to use this playbook

- Numbered headings, such as **A4**, are the steps. Run them in order, one at a time, from the tooling checkout.
- Each step shows the command block to run, the manual action to take, or both, and what to check before the next step.
- A **Gate** step is an approval. Journal the accountable owner's approval and its exact scope before you start the next step.
- A step marked "(only if …)" runs only under that condition. When you skip one, journal why.
- The first line under each stage heading names the stage's journal phase. Set `PHASE` to match before each step.
- Replace every placeholder with an approved value. At any failure or doubt, stop and go to [F1](#f1-stop-and-record-the-blocker).
- Unnumbered sections hold the rules and reference material. They explain how to run the steps and what the run files contain, and add no steps of their own.

## Rules for every step

- Run commands from the tooling checkout, never from a source or target working tree. Resolve absolute paths once and record them in `state.json`.
- Use Bash with `set -Eeuo pipefail`, `umask 077` and `GIT_NO_REPLACE_OBJECTS=1`, and leave tracing off. On Windows, use Git for Windows' Git Bash, not the Windows `bash.exe` WSL launcher. Follow the [Windows setup](README.md#windows-git-bash) before opening a run.
- Pass credentials only through `gh` and Git credential helpers, never as command arguments. Leave the global Git identity and credential settings unchanged.
- Set `PHASE` and `ATTEMPT` as the [journal events](#journal-events) reference describes. Before each command, journal an `intent` with its step, non-secret arguments and destination. Afterwards, journal `pass`, `fail` or `blocked` with the exit code and a numbered evidence reference. [B8](#b8-inspect-the-source-tips) shows the full pattern.
- Write each attempt's reports to new numbered files.
- Save the output of A2, C2, D1, D3, E1 and E3 to `logs/`, as their blocks show: `log=$(logfile STEP)` names a new file, and `2>&1 | tee "$RUN_DIR/$log"` saves the output while you read it. `pipefail` keeps the script's own exit status through `tee`. Use the same pattern for any other command whose output you need as evidence, and reference the log in the step's journal event. Never log credentials or `gh auth` output.
- When a nonzero exit is possible, capture the status, inspect it and stop the phase if needed. Never append `|| true`.
- Never run the publication or configuration scripts in a loop that retries failures.
- Journal each owner's `decision` or `approval`, with its exact scope and reference, before the action it covers, including actions taken outside the CLI.
- Keep journal actions short. Do not paste commands or transcripts.
- Keep `state.json` current with the [checkpoint keys](#statejson-keys). The journal keeps the chronology, and `state.json` is the checkpoint for handoff.
- Never edit past journal events; append a correction instead.
- If evidence cannot be written, stop. If the action already ran, reconcile its result before trying again.

## Start a run

Phase: `intake`. To continue or roll back an existing run, use [R1](#r1-load-the-run) instead.

### S1. Agree on the run basics

Agree on the mode (a rehearsal against a disposable target, or production), the operator, the approval reference (the change record that authorizes the migration, such as `CHG-1234`) and a unique run ID. Do no discovery or remote operation until S2 has opened the run.

### S2. Open the run

Set `RUN_ID` to a new single directory name and `ACTOR` to the operator, then run:

```bash
set -Eeuo pipefail
umask 077
ROOT=$(git rev-parse --show-toplevel)
SCRIPTS="$ROOT/gh-to-gh-propagation/scripts"
source "$SCRIPTS/runtime.sh"
RUNS="$ROOT/gh-to-gh-propagation/.migration-runs"
[[ ${RUN_ID:?set a unique run ID} =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ ]]
: "${ACTOR:?set the operator}"
mkdir -p "$RUNS"
RUN_DIR="$RUNS/$RUN_ID"
migration_private_dir "$RUN_DIR"  # Must be new. For an existing run, use resume below.
mkdir "$RUN_DIR/logs" "$RUN_DIR/reports"
PHASE=intake; ATTEMPT=1
journal() { migration_python "$SCRIPTS/journal.py" --run-dir "$RUN_DIR" --actor "$ACTOR" --phase "$PHASE" --attempt "$ATTEMPT" "$@"; }
journal --event intent --action "Open migration run"
TEMPLATES="$ROOT/.github/skills/clean-cut-migration/templates"
cp "$TEMPLATES/inputs.json" "$TEMPLATES/config-exceptions.json" "$RUN_DIR/"
jq -n --arg id "$RUN_ID" '{schema:"clean-cut-migration-state/v1",run_id:$id,phase:"intake",status:"in_progress"}' > "$RUN_DIR/state.json"
journal --event pass --action "Opened run and initialized checkpoint" --reference state.json
```

The block refuses an existing directory. On success, the run directory holds `inputs.json`, `config-exceptions.json`, `state.json`, `journal.jsonl`, `logs/` and `reports/`, and the journal records the opening.

Keep the run directory private. `migration_private_dir` uses mode 0700 on Unix and a protected Windows DACL granting the current user and SYSTEM full control. It does not change machine policy or require administrator access. A permission failure blocks the run. Git ignores the directory, but it is not encrypted and is not a durable backup.

### S3. Fill in the inputs

Fill in `inputs.json` in the run directory using the [field reference](#inputsjson-fields). This step follows S2 because S2 creates the file, and any lookups the values need, such as source refs, are then journaled with the run. `main` and `26A` are example names; the scripts have no default branch names. The operator, approval reference and commit identity are written into every baseline commit, so anyone who can read the target sees them, and changing them means rebuilding the baseline.

Ask which accounts and credential types `gh` will use for each host and which credential Git will use for the target push. Ask whether the baseline may contain workflow files; if unknown, plan for workflow-write access now. Request the required authorization at [A2](#a2-check-the-tools-and-authentication), without asking for tokens or secret values.

Record the freeze, backup and rollback owners and the acceptance checks in `state.json`. Inputs record intent; every action, including `create_if_missing` and `archive_source_after_acceptance`, still needs approval at its gate.

### S4. Load the inputs in every shell

Each shell-tool call can start a fresh process, so variables, functions and the working directory do not carry over. Run this block now and at the start of every later shell, using approved path overrides where supplied. In a new shell, also repeat the assignments that earlier steps made: A7's two URLs from A7 on, D1's `PUBLISH_ARGS`, with any review flags, from D1 on, and E1's `CONFIG_ARGS` from E1 on.

```bash
set -Eeuo pipefail
umask 077
export GIT_NO_REPLACE_OBJECTS=1
ROOT=$(git rev-parse --show-toplevel)
SCRIPTS="$ROOT/gh-to-gh-propagation/scripts"
source "$SCRIPTS/runtime.sh"
: "${RUN_DIR:?use the approved run directory}" "${ACTOR:?set the operator}"
RUN_DIR=$(migration_path "$RUN_DIR")
migration_check_private_dir "$RUN_DIR"
journal() { migration_python "$SCRIPTS/journal.py" --run-dir "$RUN_DIR" --actor "$ACTOR" --phase "$PHASE" --attempt "$ATTEMPT" "$@"; }
logfile() { printf 'logs/%s-%s-%s.log\n' "$1" "$ATTEMPT" "$(date -u +%Y%m%dT%H%M%SZ)"; }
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
migration_check_refs "refs/heads/$BASE_BRANCH" "refs/heads/$DEV_BRANCH"
SOURCE_GH_API_VERSION=$(jq -er '.api_versions.source' "$INPUTS")
TARGET_GH_API_VERSION=$(jq -er '.api_versions.target' "$INPUTS")
export SOURCE_GH_API_VERSION TARGET_GH_API_VERSION
EXCEPTIONS=$(jq -er '.exceptions_file' "$INPUTS")
EXCEPTIONS=$(migration_path "$EXCEPTIONS" "$RUN_DIR")
BACKUP="$RUN_DIR/source-archive-backup.git"
CONSTRUCTION="$RUN_DIR/source-construction.git"
MANIFEST="$RUN_DIR/lean-baseline-manifest.json"
BRANCH_ARGS=(--base-branch "$BASE_BRANCH" --development-branch "$DEV_BRANCH"
  --main-ref "$BASE_REF" --maint-ref "$DEV_REF")
```

The block stops while `inputs.json` is incomplete. [`check-inputs.jq`](scripts/check-inputs.jq) prints one line for each missing or invalid field, such as `approval_reference: required`, and `git check-ref-format` then checks the branch and ref names. The size metric and threshold may remain blank during intake; agree them after source and selected-tree measurements, then run `check-size-acceptance.jq` before C1. Correct other missing values and run the block again. Use real names and references: the check confirms a value's form, not that it is true.

The block also defines `journal`, which appends to the run's journal, and `logfile`, which names a new log file such as `logs/D3-2-20260414T140512Z.log` from the step ID, the attempt and the UTC time. The shared runtime selects LF output from native Windows jq, honors `MIGRATION_PYTHON`, resolves relative and absolute exception paths, checks Windows ref-name collisions, and verifies run-directory access. On Windows, an existing run may grant access only to the current user, SYSTEM and Administrators; on Unix it must be operator-owned with no group/other access. An operator handoff may need the owner to provision access before resuming.

## Resume a run or switch interfaces

Use these steps instead of S1 to S3 to continue an existing run or roll it back, whether it was started by hand or by the agent. Use the original `RUN_DIR`, and never run S2 again, copy the templates or reinitialize any file.

### R1. Load the run

Set `RUN_DIR`, `ACTOR`, `PHASE` and a new `ATTEMPT` number, then run the [S4](#s4-load-the-inputs-in-every-shell) block.

### R2. Read the record

Read `state.json`, the journal, the inputs, the manifest and the latest numbered reports.

### R3. Compare the record with the live state

Compare repository IDs, live refs and settings, the tooling report and open decisions with the record. To compare the tooling, write a new report with the [A3](#a3-record-the-tooling-report) block and diff it with the last one. An `intent` without a recorded result means the outcome is unknown; reconcile it with the [recovery table](#recovery-by-observed-state).

### R4. Journal the resume

Append a `resume` or `handoff` event that references `state.json`. A v1 run that has no journal starts one now and references the existing evidence, without back-filling earlier events.

### R5. Get fresh approval

Get fresh approval before the next remote change, then continue with the first step that the record does not show as verified. For a rollback, continue at [X1](#x1-identify-the-rollback-case).

## Stage A. Prepare tooling and the target

Phase: `preparation`. A denied, unreadable or inconclusive check in this stage is a blocker, never a pass.

### A1. Review the publication blockers

Work through the [publication blocker checklist](README.md#publication-blockers-check-before-construction), and keep it open until publication. For a target that does not exist yet, review the intended organization and enterprise controls and integrations before asking for it to be created.

This review does not require changing organization settings or granting the migration operator organization-admin access. Use existing owner-approved policy and integration evidence when administrative APIs are unavailable. Some read-only organization APIs require broad classic OAuth scopes such as `admin:org`; do not treat that API requirement as a blanket migration prerequisite. Record the evidence source and unresolved items, and keep the affected phase blocked when neither direct reads nor owner-provided evidence establish the required facts.

### A2. Check the tools and authentication

Before construction, have the operator confirm access for both hosts and request the needed scopes or permissions. `gh`'s standard browser and classic-token login uses `repo`, `read:org` and `gist`; `gist` is a CLI minimum, not a migration feature. When Git will push with a target OAuth or classic token and the baseline contains or may contain workflows, request `workflow` on that target credential upfront. For a new `gh` browser login use `gh auth login --hostname "$TARGET_HOST" --web --scopes workflow`; for an existing stored OAuth login the operator can authorize `gh auth refresh --hostname "$TARGET_HOST" --scopes workflow`. Do not defer this request to D1.

For fine-grained tokens, GitHub Apps, environment-provided tokens or a separate Git credential, verify the equivalent access through its owner instead; refreshing a stored `gh` login does not change those credentials. Check the actual Git push credential again at D1. Scopes do not grant repository roles, organization approval or SSO access. `admin:org` is not a blanket prerequisite, and `delete_repo` is needed only for a separately approved token-based X9/X10 deletion. See [GitHub CLI and Git authorization](README.md#github-cli-and-git-authorization) for the scope and permission details.

Check `git`, Bash, `gh`, `jq` and Python 3, plus Git LFS when the source uses it and signing tools when signatures are required:

```bash
bash "$SCRIPTS/check-runtime.sh"
gh auth status --hostname "$SOURCE_HOST"
gh auth status --hostname "$TARGET_HOST"
log=$(logfile A2)
migration_python -m unittest discover -s "$ROOT/gh-to-gh-propagation/tests" -v 2>&1 | tee "$RUN_DIR/$log"
```

Inspect the active accounts and granted scopes in the operator's terminal; when a required scope or fine-grained permission is not visible, have its owner confirm it rather than treating it as granted. The log keeps the test results, including any skipped test, which counts as not covered. If a tool is missing, report it and ask for approval to install it; do not skip the checks that need it. If authentication or a required permission check fails, have the operator resolve it securely and repeat the check. Keep credential, `gh auth` and debug output out of the evidence.

### A3. Record the tooling report

Record the tooling revision, any uncommitted script changes and the hash of each script:

```bash
{
  git -C "$ROOT" rev-parse HEAD
  git -C "$ROOT" status --porcelain --untracked-files=all -- gh-to-gh-propagation/scripts
  for script in "$SCRIPTS"/*; do
    [[ -f "$script" ]] || continue
    hash=$(git -C "$ROOT" hash-object "$script")
    printf '%s %s\n' "$hash" "${script##*/}"
  done
} > "$RUN_DIR/reports/tooling-$ATTEMPT.txt"
```

Reference the report in `state.json`. For a committed script, the hash equals its blob ID in that revision.

### A4. Read the repository identities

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

Confirm each API version with a successful read-only call and the host's documentation. Never fall back to another API version or read a missing field as a default. If the target lookup fails, find out whether the target is missing or out of reach: A6 can create a missing target under approval, and an access problem must be resolved first.

### A5. Gate: target preparation

Record the operator mode, the canonical source identity, the target host and name, the intended visibility, and permission to create or use the empty target and to disable its Actions. Journal the approval. A6 to A10 then verify the actual target state, including the rules for both branches, before capture.

### A6. Create the target (only if missing and approved)

Create the target only when `target.create_if_missing` is `true` and the A5 approval covers it. Check `gh repo create --help` for the installed version, then create the approved `OWNER/REPO` with the approved visibility and no initial content: leave out README, license and `.gitignore` options, `--source`, `--push` and `--clone`.

```bash
VISIBILITY=$(jq -er '.target.visibility' "$INPUTS")
GH_HOST="$TARGET_HOST" gh repo create "$TARGET_REPO" "--$VISIBILITY"
```

Then run the target half of the A4 block again to write `target-identity.json`.

### A7. Confirm the target and load the clone URLs

Confirm the target identity's host and path, repository ID and active state. For a new or existing target, its `visibility` must match `target.visibility`. Then load the canonical HTTPS clone URLs and list the target's refs. Repeat the two assignments in every later shell.

```bash
SOURCE_URL=$(jq -er '.clone_url' "$RUN_DIR/source-identity.json")
TARGET_URL=$(jq -er '.clone_url' "$RUN_DIR/target-identity.json")
git ls-remote "$TARGET_URL"
```

Only a successful listing with no output shows that the target has no refs. Any output or error blocks publication.

### A8. Save and disable the target's Actions

With the A5 approval, save the Actions permissions, disable Actions and confirm that the last command prints `false`:

```bash
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" > "$RUN_DIR/target-actions-before.json"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PUT "repos/$TARGET_REPO/actions/permissions" -F enabled=false
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" --jq '.enabled'
```

### A9. Read the target rules

Read the active rules for both branch names. The endpoint answers for branches that do not exist yet:

```bash
for branch in "$BASE_BRANCH" "$DEV_BRANCH"; do
  encoded=$(jq -rn --arg name "$branch" '$name | @uri')
  gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
    --paginate "repos/$TARGET_REPO/rules/branches/$encoded?per_page=100" \
    --jq '.[] | {type,ruleset_id,ruleset_source_type,ruleset_source}'
done > "$RUN_DIR/reports/target-rules-$ATTEMPT.txt"
```

### A10. Review the rules and integrations

Empty output from A9 does not rule out push rules, required checks or integrations. Review the rule parameters and inherited policy with the responsible administrator, and record a disposition for every rule. Resolve any signing requirement before building, and update `signing` in `inputs.json` to match. Organization apps and webhooks keep working while Actions is disabled, so their owners review them as well.

## Stage B. Capture the frozen source

Phase: `capture`.

### B1. Confirm the freeze or record a test-rehearsal waiver

For production, archival, and rehearsals that do not use an explicitly designated test repository, confirm with the source owner that the freeze is in effect and journal the confirmation. For a rehearsal on a test repository, the accountable owner may waive the freeze; record `status: waived-test-rehearsal`, the owner, reason, and known window/control gaps in `state.json.acceptance.source_freeze`, and journal a `decision`. Do not describe a waiver as an active or verified freeze. A waiver does not authorize source writes, cutover, or archival. With or without a waiver, capture and compare source refs at B2 and require D1/D3 drift checks to pass; any mismatch blocks publication. A durable, off-host source backup is strongly recommended for a non-archival migration, but its absence does not block the baseline migration. Record its status and any known gaps at B6. If `archive_source_after_acceptance` is `true`, a verified full backup remains mandatory before archival.

### B2. Mirror the source

Clone only into new paths. If a path already exists, treat the run as a resume ([R1](#r1-load-the-run)); never delete the path.

```bash
git ls-remote --refs "$SOURCE_URL" | migration_check_refs
git clone --mirror "$SOURCE_URL" "$BACKUP"
git --git-dir="$BACKUP" fsck --full
git --git-dir="$BACKUP" rev-list --all | sort -u > "$RUN_DIR/source-original-commit-oids.txt"
git clone --mirror "$SOURCE_URL" "$CONSTRUCTION"
git --git-dir="$CONSTRUCTION" fsck --full
diff -u \
  <(git --git-dir="$BACKUP" for-each-ref --format='%(refname) %(objectname)' | sort) \
  <(git --git-dir="$CONSTRUCTION" for-each-ref --format='%(refname) %(objectname)' | sort)
```

Both `fsck` runs must pass, and `diff` must print nothing. The commit list comes from the backup, which never receives construction refs, so it holds only source commits.

### B3. Inventory the source refs

Record the source's refs and pull-request refs, and the backup's refs:

```bash
git ls-remote --refs "$SOURCE_URL" > "$RUN_DIR/reports/source-refs-$ATTEMPT.txt"
git ls-remote "$SOURCE_URL" 'refs/pull/*' > "$RUN_DIR/reports/source-pull-refs-$ATTEMPT.txt"
git --git-dir="$BACKUP" for-each-ref \
  --format='%(refname) %(objectname) %(objecttype) %(subject)' \
  > "$RUN_DIR/reports/source-backup-refs-$ATTEMPT.txt"
```

### B4. List the Git LFS files

List the Git LFS files across the archive's whole history, not only the tips:

```bash
git --git-dir="$BACKUP" lfs ls-files --all --size > "$RUN_DIR/reports/source-lfs-files-$ATTEMPT.txt"
```

### B5. Fetch the LFS payloads (only if B4 lists files)

Confirm the approved source LFS endpoint, account for `.lfsconfig` and Git config overrides, and set `SOURCE_LFS_URL` to that reviewed, credential-free endpoint. Fetch payloads into the construction mirror so the selected baseline can be published and verified. Fetch them into the backup mirror as well when retaining a full source backup; that backup copy is recommended for a non-archival migration and mandatory if the source will be archived.

```bash
# Required when B4 lists LFS files; this makes source payloads available to the
# construction mirror for the selected baseline.
git --git-dir="$CONSTRUCTION" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
# Optional for a non-archival migration; required if the source will be archived.
git --git-dir="$BACKUP" -c lfs.url="$SOURCE_LFS_URL" -c remote.origin.lfsurl="$SOURCE_LFS_URL" \
  lfs fetch --all origin
```

The construction-mirror fetch is required when B4 lists LFS files so target payloads can be published and verified. The backup-mirror fetch is recommended for a non-archival migration and required if the source will be archived.

### B6. Record the backup

For a non-archival migration, strongly recommend storing the backup, with its LFS payloads when available, in approved immutable or retention-locked storage (technical guide §6.1) and verifying that it is readable there. If the owner declines or the evidence is unavailable, record `status: recommended-not-provided`, the accountable owner, the reason, the known Git/LFS/metadata gaps and the evidence reference in `state.json.acceptance.backup`; journal a `decision` referencing that checkpoint. Do not record a backup pass or treat the local mirror as durable or complete. This recommendation does not block the baseline migration while the source remains unarchived. If archival is in scope, stop until the full Git and required LFS backup is stored in approved retained storage and its recovery is verified.

### B7. Measure the archive

Measure the archive. Add `(cd "$BACKUP" && git-sizer --verbose)` if `git-sizer` is installed. To list objects that no ref reaches, run `git --git-dir="$BACKUP" fsck --full --no-reflogs --unreachable`; the result is diagnostic, so delete nothing.

```bash
{
  git --git-dir="$BACKUP" count-objects -vH
  git --git-dir="$BACKUP" rev-list --objects --all --disk-usage
} > "$RUN_DIR/reports/source-size-$ATTEMPT.txt"
bash "$SCRIPTS/rank-blobs.sh" --git-dir "$BACKUP" --limit 50 > "$RUN_DIR/reports/source-blobs-$ATTEMPT.txt"
```

### B8. Inspect the source tips

This block shows the full journal pattern that every command step follows. Read the inspection's `KEY=VALUE` output as data; never `source` it, and never use the output of a failed inspection.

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

### B9. Read the inspection values

Load the values B10 uses. In a new shell, run this block again before B10. If `ATTEMPT` has changed since B8, first set `INSPECT` to the B8 report that C1 will approve.

```bash
INSPECT=${INSPECT:-"$RUN_DIR/reports/inspect-$ATTEMPT.txt"}
kv() { sed -n "s/^$1=//p" "$INSPECT"; }
MAIN_SOURCE=$(kv MAIN_SOURCE); MAIN_TREE=$(kv MAIN_TREE)
MAINT_SOURCE=$(kv MAINT_SOURCE); MAINT_TREE=$(kv MAINT_TREE)
MERGE_BASE=$(kv MERGE_BASE)
```

### B10. Review the selected trees

Review the trees that will be published, their largest files and any content that still points at the archive:

```bash
bash "$SCRIPTS/rank-blobs.sh" --git-dir "$CONSTRUCTION" --limit 50 -- \
  --no-walk "$MAIN_SOURCE" "$MAINT_SOURCE" "$MERGE_BASE" > "$RUN_DIR/reports/selected-blobs-$ATTEMPT.txt"
for tree in "$MERGE_BASE^{tree}" "$MAIN_TREE" "$MAINT_TREE"; do
  git --git-dir="$CONSTRUCTION" ls-tree -r --long "$tree"
done > "$RUN_DIR/reports/selected-trees-$ATTEMPT.txt"
git --git-dir="$CONSTRUCTION" rev-list --objects --disk-usage --no-walk \
 "$MAIN_SOURCE" "$MAINT_SOURCE" "$MERGE_BASE" \
 > "$RUN_DIR/reports/selected-object-size-$ATTEMPT.txt"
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

### B11. Decide on large files and archive references

For future clean-cut migrations, recommend Git LFS for retained non-text assets by default while keeping text files in Git; flag unusually large text files in the post-migration note. For this run, the owners decide whether to change each large file and archive reference in an approved cleaned tree or keep it. Journal each decision. The [technical guide](README.md) explains what to look for in §6.4 and the size limits in §6.2.

## Stage C. Construct the approved baseline

Phase: `construction`.

### C1. Gate: construction

After B7 and B10, set `size_acceptance.metric` and `size_acceptance.threshold` using the source-size and selected-object-size reports, then run:

```bash
jq -er -f "$SCRIPTS/check-size-acceptance.jq" "$INPUTS" >/dev/null
```

The owners approve the two frozen commit IDs, the selected trees, the ancestry and merge base, the measured size and agreed threshold, any content overrides, the commit identity and the signing choice. Journal the approval. If size acceptance is incomplete, stop before C1 and complete it with the owner.

### C2. Build the baseline

Set `MAIN_SOURCE` and `MAINT_SOURCE` to the approved base and development commit IDs; the scripts keep the older `main` and `maint` labels. The block sets the commit identity in this shell only, adds the signing option when `signing.required` is `true`, and builds:

```bash
log=$(logfile C2)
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
bash "$SCRIPTS/build-baseline.sh" build --git-dir "$CONSTRUCTION" "${BRANCH_ARGS[@]}" "${BUILD_ARGS[@]}" 2>&1 |
  tee "$RUN_DIR/$log"
```

A blank `signing.key_reference` signs with the configured key. For approved cleaned trees that exist in the construction mirror and whose differences were reviewed, add `--main-tree`, `--maint-tree` or `--base-tree` to `BUILD_ARGS` before the build command. Journal every extra argument and run the command exactly as approved.

`build` creates the construction refs before it writes the manifest. If it fails after that point, inspect both before retrying.

### C3. Check the manifest and the new graph

Check the manifest's source commit IDs, trees, topology, signing state and `target_refs` against the approval, and look at the new graph:

```bash
git --git-dir="$CONSTRUCTION" log --graph --format='%h %s%n%(trailers)' \
  "refs/migration/heads/$BASE_BRANCH" "refs/migration/heads/$DEV_BRANCH"
jq . "$MANIFEST"
```

### C4. Rebuild (only if the owners approve a new baseline)

Before publication, for example after the owners approve a newer source tip, rename the old manifest (`build` will not overwrite it) and delete the construction refs:

```bash
git --git-dir="$CONSTRUCTION" for-each-ref --format='delete %(refname)' refs/migration/ |
  git --git-dir="$CONSTRUCTION" update-ref --stdin
```

This deletes every ref under `refs/migration/`, so first check that the source has none of its own there. Then repeat the affected steps in a new attempt, with a new C1 approval.

## Stage D. Publish and verify

Phase: `publication`.

### D1. Run the publication dry run

If the approved baseline contains files under `.github/workflows/`, check the credential **Git will use for the target push** before uploading LFS. When Git uses the target host's `gh` OAuth login over HTTPS, confirm the active account and `workflow` scope with `gh auth status --hostname "$TARGET_HOST"` in the operator's terminal. If the scope is missing, the operator can authorize `gh auth refresh --hostname "$TARGET_HOST" --scopes workflow` there and recheck. For other Git credentials, confirm workflow-write access for that credential instead. Record the finding, not the credential output. Disabled Actions and a passing dry run do not grant workflow-write access. If D3 already failed, inspect the target refs before following the [recovery table](#recovery-by-observed-state); a credential refresh is not retry approval.

Build the publication arguments once and reuse them. The dry run changes nothing:

```bash
PUBLISH_ARGS=(--manifest "$MANIFEST" --git-dir "$CONSTRUCTION"
  --source-url "$SOURCE_URL" --target-url "$TARGET_URL"
  --target-host "$TARGET_HOST" --target-repo "$TARGET_REPO"
  --max-push-bytes "$(jq -er '.max_push_bytes' "$INPUTS")")
log=$(logfile D1)
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}" 2>&1 | tee "$RUN_DIR/$log"
```

If the dry run stops on active rules or a root `.lfsconfig`, complete the owner review first, then add `--rules-reviewed` or `--lfsconfig-reviewed` to `PUBLISH_ARGS` and run the dry run again.

### D2. Gate: publication

Review the confirmed freeze or permitted B1 test-rehearsal waiver, and verify D1's source-drift check passed. A B1 waiver is not valid for production, archival, cutover or source writes. Journal the passing dry run and the approval, tied to the exact manifest, target ID, refs and commit IDs, Actions state and LFS plan.

### D3. Publish

Repeat the dry run's arguments with `--apply`:

```bash
log=$(logfile D3)
bash "$SCRIPTS/publish-baseline.sh" "${PUBLISH_ARGS[@]}" --apply 2>&1 | tee "$RUN_DIR/$log"
```

Never raise the size limit to get past a platform limit, remove a failing rule check, or switch to another target URL. A changed manifest or destination needs a new publication approval. Keep the source frozen throughout. If the command fails or the connection drops, go to [F1](#f1-stop-and-record-the-blocker) and read the target refs before anything else.

### D4. Verify a fresh mirror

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
| `0` | Journal the pass and continue with E1. |
| `1` | Hard failure. Stop acceptance, keep the evidence and resolve the cause. |
| `2` | Fix the inputs or prerequisites, then rerun with a new report name. |
| `3` | Get an owner disposition for every review item, remediate where required and rerun. Exit `3` is not a pass. |
| Other | An unexpected command error stopped the script before it wrote a report, for example a malformed `.lfsconfig`. Fix the cause and rerun. |

Review flags never waive a hard failure. Pass `--submodules-reviewed` only after checking the pinned commits and nested modules without archive credentials. A report can keep review items that have documented, approved dispositions (technical guide §10).

## Stage E. Configure, accept and cut over

Phases: `configuration` for E1 to E5, `acceptance` for E6 to E8, `cutover` for E9, `archival` for E10 and E11, and `rollback` for E12. E13 keeps the phase of the step before it.

### E1. Run the configuration dry run

S4 sets `EXCEPTIONS` from `exceptions_file`; keep that file out of version control. Run the dry run:

```bash
CONFIG_ARGS=(--source "$SOURCE_REPO" --target "$TARGET_REPO"
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST")
log=$(logfile E1)
bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}" 2>&1 | tee "$RUN_DIR/$log"
```

Read the environment plan as well as the exit code, because a dry run can exit `0` with blocked environments. Resolve those with their owners before E2. The script copies a limited set of settings (technical guide §8), and its inventory omits variable and secret values.

### E2. Gate: configuration apply

Present the dry run's settings and topics replacement, variable updates, environment plan and any blocked environments, together with the default-branch change. Journal the target owner's approval of that scope.

### E3. Apply the configuration and set the default branch

Ask the operator for the exact confirmation line the script asks for, `SOURCE -> TARGET` with the Source and Target identities E1 printed, and set `CONFIRM` to their response. Then apply and set the default branch:

```bash
log=$(logfile E3)
printf '%s\n' "$CONFIRM" | bash "$SCRIPTS/recreate-config.sh" "${CONFIG_ARGS[@]}" --apply 2>&1 |
  tee "$RUN_DIR/$log"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PATCH "repos/$TARGET_REPO" -f default_branch="$BASE_BRANCH" --silent
actual_default=$(gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" --jq .default_branch)
[[ "$actual_default" == "$BASE_BRANCH" ]]
```

Both writes must fall within the E2 approval. If the source and target default branches are meant to differ, record the parity finding as an owner-approved difference; never hide a wrong target default. Keep Actions disabled and settle unsupported configuration with the accountable owners.

### E4. Fill in the manual evidence

Fill in every manual-evidence field in the exceptions file truthfully, with dates as `YYYY-MM-DD`; technical guide [§9](README.md#9-configuration-parity-validation) describes the file. The untouched template is incomplete on purpose, and the validator rejects it.

### E5. Validate configuration parity

Compare the target's configuration with the source's, writing a new report:

```bash
bash "$SCRIPTS/validate-config-parity.sh" "${CONFIG_ARGS[@]}" \
  --exceptions "$EXCEPTIONS" --report "$RUN_DIR/reports/parity-$ATTEMPT.json"
```

Parity exits `0` only when every compared item is resolved and the manual evidence is complete. Exit `1` means unresolved differences or unknowns, or pending or missing manual evidence. Exit `2` means invalid inputs, a missing tool or failed authentication, the same repository on both sides, or a core API or runtime error. Either stops acceptance. The validator overwrites an existing report, so keep a new name for each attempt.

### E6. Gate: controlled automation

Once parity passes, get approval to enable the intended Actions policy and run the named CI and deployment checks, stating their environments and side effects. Journal the approval.

### E7. Enable Actions and run the acceptance checks

Apply the approved Actions policy rather than a new repository's defaults, then run the named CI and deployment checks. `PUT repos/$TARGET_REPO/actions/permissions` with `-F enabled=true` turns on only the switch, so review allowed actions, workflow permissions, runners and environment policy first. Record run IDs, outcomes and environment evidence without secret values, and keep this live evidence separate from the static configuration comparison.

### E8. Complete final acceptance

Complete technical guide §10 and §15: measured size, merges, fresh clones, nested submodules, builds and live automation on both branches. A production run also needs the rollback rehearsal ([E12](#e12-rehearse-the-rollback-only-in-rehearsal-mode)) from the run that `rehearsal_evidence_reference` names. In a rehearsal run, E12 completes §15's rollback item after cutover, so E9 can approve the rehearsal cutover with only that item open. Run E5 again for the final parity pass; cutover approval needs it and no other open mandatory gate.

### E9. Gate: cutover

Before routing developers or integrations to the target, journal the owners' go or no-go, the manifest, the verification and parity reports, the live acceptance evidence, the source freeze and rollback readiness. If archival is out of scope, record the source's actual unarchived state, its owner and the freeze controls, and go to E12.

### E10. Gate: archival (only if in scope)

Verify the full source and required LFS backup is stored in approved retained storage and that its recovery has been checked. B6's non-archival recommendation cannot be used to waive this requirement. Get the separate final archival approval, naming the source host and repository and the accepted target, and journal it. Then recheck the source identity and drift.

### E11. Archive the source (only if E10 approved it)

Archive the source and confirm that the last command prints `true`:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  --method PATCH "repos/$SOURCE_REPO" -F archived=true
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" --jq '.archived'
```

Confirm the target is still active. Treat a failed API call as "not archived" until a read returns `true`.

### E12. Rehearse the rollback (only in rehearsal mode)

A production run skips this step. In a rehearsal run, prove on the rehearsal repositories that target-only work survives a rollback and that publication can restart:

1. Push a distinct target-only commit to each target branch through the target's normal workflow, as developers would after cutover.
2. Run [X1](#x1-identify-the-rollback-case) to X11 for the case the rehearsal reached, including X9 and X10, which delete and recreate the rehearsal target. A test clone and a test CI job stand in for the routing in X6. Note when each step starts and ends.
3. The ported commits moved the rehearsal source, and `publish-baseline.sh` stops on drift, so open a new rehearsal run at S1 for the current source tips. Take it through D4 against the recreated target, hand it off with E13, and journal its run ID in this run.
4. Record each step's duration in the rollback artifact set. The journal holds each step's arguments and the logs its output.

### E13. Hand off and close the run

Whether or not the source was archived, journal a `handoff` that references the final checkpoint, the archival state and any open owner actions, and mark the run done only for its accepted scope. After a rollback, record its outcome instead. Keep the run evidence and backups; never clean up repositories or run directories automatically.

## Roll back a migration

Phase: `rollback`. Use these steps when the owners ask to undo a published migration, or when E12 rehearses the rollback. To roll back from a new session, load the run with R1 to R5 first. Before D3 there is nothing to roll back, because the source is unchanged and the target holds no refs, so stop at [F1](#f1-stop-and-record-the-blocker) instead. Technical guide [§14](README.md#14-rollback-and-cutover) explains the three cases.

### X1. Identify the rollback case

Read the journal and `state.json`, then read the source's archive state and the target's refs:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" --jq '.archived'
git ls-remote --refs "$TARGET_URL"
```

Match the record and the live state to one case, and record it under `rollback` in `state.json`. If they disagree, for example the API prints `true` but the journal shows no archival, stop at F1.

| Case | When | Steps |
|---|---|---|
| Before cutover | D3 published, and E9 has no go approval. | X2 to X4. Then X9 and X10 if the owners want a clean restart, and X11. |
| After cutover | E9 approved the cutover, and the source is not archived. | X2 to X4, X6 to X8 and X11. X9 and X10 only on a further explicit request. |
| After archival | E11 archived the source. | X2 to X8 and X11. X9 and X10 only on a further explicit request. |

### X2. Gate: rollback

Present the case, the reason, the write freeze on both repositories, disabling the target's Actions, the routing changes, the porting plan for target-only changes and, after archival, unarchiving the source. Journal the rollback owner's approval of that scope. Deleting or recreating a repository is not part of it; X9 asks for that separately.

### X3. Stop writes to the target

The target owner blocks pushes to both target branches through the approved mechanism, such as a ruleset that restricts updates, and announces the rollback to developers and integration owners. Journal the freeze and when it took effect. If E7 enabled Actions, disable it again and confirm that the last command prints `false`:

```bash
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method PUT "repos/$TARGET_REPO/actions/permissions" -F enabled=false
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO/actions/permissions" --jq '.enabled'
```

### X4. Preserve the target

Before anything else changes, mirror the target and record its refs and identity in new files:

```bash
ROLLBACK_MIRROR="$RUN_DIR/target-rollback-$ATTEMPT.git"
git clone --mirror "$TARGET_URL" "$ROLLBACK_MIRROR"
git --git-dir="$ROLLBACK_MIRROR" fsck --full
git --git-dir="$ROLLBACK_MIRROR" for-each-ref --format='%(refname) %(objectname)' \
  > "$RUN_DIR/reports/rollback-target-refs-$ATTEMPT.txt"
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" \
  --jq '{id,full_name,html_url,clone_url,ssh_url,archived,visibility,default_branch}' \
  > "$RUN_DIR/reports/rollback-target-identity-$ATTEMPT.json"
```

List the Git LFS files across the target's whole history, including any added after cutover. This needs Git LFS installed even when the source had none:

```bash
git --git-dir="$ROLLBACK_MIRROR" lfs ls-files --all --size \
  > "$RUN_DIR/reports/rollback-target-lfs-files-$ATTEMPT.txt"
```

If the list has files, fetch them into the mirror:

```bash
TARGET_LFS_URL="${TARGET_URL%/}/info/lfs"
git --git-dir="$ROLLBACK_MIRROR" -c lfs.url="$TARGET_LFS_URL" -c remote.origin.lfsurl="$TARGET_LFS_URL" \
  lfs fetch --all origin
```

If E3 applied the configuration, write a parity report that shows how the target's configuration now differs from the source's. Exit `1` is expected here, because the report also lists what changed since E5. Exit `2` means a side could not be read; fix the cause and run the block again.

```bash
status=0
bash "$SCRIPTS/validate-config-parity.sh" "${CONFIG_ARGS[@]}" --exceptions "$EXCEPTIONS" \
  --report "$RUN_DIR/reports/rollback-parity-$ATTEMPT.json" || status=$?
[[ $status -le 1 ]]
```

The report is a comparison, not a copy of the configuration: it covers only the items in technical guide §9, names a target-only environment without its details, and leaves out rulesets, webhooks and apps. The configuration owner records any configuration the target gained after cutover, such as environments, rulesets, variables, webhooks and apps, in the integration change list, without secret values.

Store the target mirror with its LFS objects in a location recoverable for rollback and check that it is readable. This X4 preservation is mandatory because the target may contain post-cutover work; it is separate from the advisory B6 source-backup recommendation. In a new shell or attempt, set `ROLLBACK_MIRROR` to this mirror's path before X7.

### X5. Unarchive the source (only after archival)

Under the X2 approval, the source owner, or the operator on their behalf, unarchives the source. Confirm that the last command prints `false`:

```bash
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  --method PATCH "repos/$SOURCE_REPO" -F archived=false
gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_GH_API_VERSION" \
  "repos/$SOURCE_REPO" --jq '.archived'
```

Treat a failed call as "still archived" until a read returns `false`. The source owner then restores the branch controls and integrations that were changed for the freeze or the archival.

### X6. Restore the routing (only after cutover)

Following the integration change list, point developer remotes, CI, deployment credentials, OIDC trust, webhooks and other integrations back to the source, and lift the source write freeze for the agreed branches. Journal each change and who made it.

### X7. Port the target-only changes (only after cutover)

List the commits that the target branches gained after publication. The list leaves out everything reachable from either published baseline commit, so a merge between the two branches does not list a baseline as target work:

```bash
: "${ROLLBACK_MIRROR:?set to the X4 mirror}"
TARGET_ONLY="$RUN_DIR/reports/rollback-target-only-$ATTEMPT.txt"
target_only() {
  printf '# %s -> %s\n' "$1" "$2"
  jq -er '.target_refs[] | "^" + .' "$MANIFEST" |
    git --git-dir="$ROLLBACK_MIRROR" log --stdin --reverse --format='%H %s' "refs/heads/$1"
}
{ target_only "$BASE_BRANCH" "$BASE_REF"; target_only "$DEV_BRANCH" "$DEV_REF"; } > "$TARGET_ONLY"
touch "$RUN_DIR/rollback-commit-map.txt"
```

Each section of the list starts with the target branch and the source ref its changes go back to. A commit listed under both branches reached the second one through a merge between them; port it once, to the ref its owner chooses, and record how the merge is handled. Branches and tags created on the target after cutover also hold target-only work; the X4 ref list shows them, and their owners decide where each one goes.

The change owners port each listed commit to its source ref with reviewed patches or cherry-picks, in their own clones and through the source's normal review. If the source ref is not a writable branch, such as a tag, the source owner names the destination branch. If C2 used cleaned trees, a commit's diff can touch content that the source holds differently, so review each one. Never force-push target work to the source, and never merge the synthetic baseline into it.

Record each ported commit as one line in `rollback-commit-map.txt` in the run directory, which the block creates empty: the target commit ID, the new source commit ID and the source ref it landed on, separated by spaces.

### X8. Verify the source branches (only after cutover)

Mirror the source again and check that every mapped commit is on its source ref, then list each target-only commit the map does not cover. In a new shell or attempt, set `TARGET_ONLY` to the X7 list first.

```bash
: "${TARGET_ONLY:?set to the X7 list}"
SOURCE_CHECK="$RUN_DIR/source-rollback-$ATTEMPT.git"
UNMAPPED="$RUN_DIR/reports/rollback-unmapped-$ATTEMPT.txt"
git clone --mirror "$SOURCE_URL" "$SOURCE_CHECK"
while read -r _ new ref || [[ -n $new ]]; do
  git --git-dir="$SOURCE_CHECK" merge-base --is-ancestor "$new" "$ref"
done < "$RUN_DIR/rollback-commit-map.txt"
awk '!/^#/ {print $1}' "$TARGET_ONLY" | sort -u > "$UNMAPPED.listed"
awk '{print $1}' "$RUN_DIR/rollback-commit-map.txt" | sort -u > "$UNMAPPED.mapped"
comm -23 "$UNMAPPED.listed" "$UNMAPPED.mapped" > "$UNMAPPED"
rm "$UNMAPPED.listed" "$UNMAPPED.mapped"
cat "$UNMAPPED"
```

The block stops at the first mapped commit that is missing from its ref, or if the X7 list or the commit map cannot be read. Each commit in `rollback-unmapped-<attempt>.txt` needs a recorded owner disposition, such as a merge whose changes were ported with its parents. Then build and deploy each source branch with the original configuration and credentials, and journal the results.

### X9. Gate: delete and recreate the target (only if requested)

Before cutover, the owners can approve deleting the target and recreating it empty to restart publication. Force-pushing cannot remove objects that were already published, so this is the only clean restart. After cutover, ask only on a further explicit request, once X8 has passed, the X4 mirror is stored with the backup and the configuration owner confirms that the integration change list holds the target-only configuration. Present the target host, repository and numeric ID from X4, and journal the approval.

### X10. Delete and recreate the target (only if X9 approved it)

Set `APPROVED_TARGET_ID` to the ID that X9 approved, then check it and delete the target:

```bash
: "${APPROVED_TARGET_ID:?set to the target ID X9 approved}"
actual_id=$(gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  "repos/$TARGET_REPO" --jq '.id')
[[ "$actual_id" == "$APPROVED_TARGET_ID" ]]
gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
  --method DELETE "repos/$TARGET_REPO"
```

If the deletion is denied, the token may lack the `delete_repo` scope, which the operator adds with `gh auth refresh --hostname "$TARGET_HOST" --scopes delete_repo`, or the organization may let only its owners delete repositories.

Then, in a new attempt and under the X9 approval, recreate the target with the A6 block, run the target half of the A4 block, and run A7 to A10. A8 disables Actions before anything is pushed.

### X11. Record the rollback and continue

Record the rollback artifact set under `rollback` in `state.json`: the B2 local source mirror and any B6 retained backup, the B3 and X4 ref lists, the manifest, the X4 mirror and its LFS objects, the LFS list and parity report, the X7 list and commit map, the X8 unmapped list with its dispositions, the approvals, the integration change list and the logs of the rollback commands. Keep both repositories until the owners approve the reconciliation. Then continue:

| Situation | Next step |
|---|---|
| A rehearsal, sent here by E12 | Return to E12, item 3. |
| Before cutover, with a recreated target | D1 with the existing manifest, or C4 if the baseline must change. The new target needs a new D2 approval. |
| Any other case | E13. |

## Recover from a failure or blocker

Use these steps when a check fails or a blocker appears at any step. Keep that step's phase, and return to it at F6.

### F1. Stop and record the blocker

Stop the phase. Journal `blocked` with the observation and its evidence, such as the failing step's log or report, and mark the checkpoint blocked.

### F2. Present the options

Find the observed state in the [recovery table](#recovery-by-observed-state). Present the compliant options, their effects and who can carry out each one, including deferring or stopping. Examples: arrange a trusted signing identity and rebuild; ask the policy owner how the initial branches may be created; choose a newly approved target.

### F3. Journal the decision

Journal the operator's `decision`.

### F4. Get approval or hand off

Get scoped approval for each in-scope change, or hand off to the authorized owner and wait for their evidence. Enterprise policy changes belong to its administrators, and `--rules-reviewed` records a completed review; it never bypasses a rule.

### F5. Rerun the failed check

Rerun the failed check and every gate it affects in a new attempt, compare the live refs and settings, and journal the result.

### F6. Resume the run

Resume at the failed step only when the blocker is cleared. A changed target or manifest needs a new publication approval.

### Recovery by observed state

| Observed state | What to do |
|---|---|
| Clone or capture interrupted | Check which directories are complete, validate their refs and objects, and confirm the source is still frozen. Keep the failed attempt and use a new path; never delete or change the backup. |
| Construction refs exist without a valid manifest | Stop and record the refs. Remove them with [C4](#c4-rebuild-only-if-the-owners-approve-a-new-baseline) and rebuild in a new attempt; never overwrite the refs or reconstruct a manifest or approval from partial output. |
| Source tips changed after approval | Stop. Capture and approve a new baseline in a new attempt; the old manifest cannot be reused. If publication already happened, reconcile the published state first. |
| Publication error or lost connection | Read the target refs and compare them with the manifest, then follow the matching row below. Until a read succeeds, the outcome is unknown. |
| After a publication error, the target has no refs | LFS objects may already be uploaded. Run the preflight again and get retry approval. |
| After a publication error, the target has exactly the manifest refs | Publication succeeded. Verify with a fresh mirror and never publish again. |
| After a publication error, the target has other refs | Stop and keep the evidence. Never force-push or reset the target. |
| Configuration apply failed | Inventory the target before another apply. Existing environments may be partly configured and the copier never changes them, so reconcile them under a new approval. Keep Actions disabled. |
| Verification reports `REVIEW` | Record an owner and disposition for each item, and resolve archive dependencies and incomplete checks. The phase passes only when every item is remediated or has an approved disposition. |
| Developer commits exist after cutover | The exact-baseline checks no longer apply. Keep the original mirror and report, and verify approved ancestry and target-only changes. If the owners ask for a rollback, start at [X1](#x1-identify-the-rollback-case). |
| Approval, credentials or tools unavailable | Mark the phase blocked and ask for the specific missing item. Never skip the check or change permissions without approval. |
| Rollback requested | Start at [X1](#x1-identify-the-rollback-case). Every rollback action needs the X2 approval, and deleting or recreating a repository needs its own (X9). |

## Playbook and skill

The [agent skill](../.github/skills/clean-cut-migration/SKILL.md) is the agent's interface to this playbook, not a separate procedure.

- The skill has no commands of its own. It tells the agent to run this playbook's blocks as shown, and its sections follow the same start, resume, stage, rollback and failure steps, naming the step IDs each one covers.
- The skill adds the agent's conduct: how it asks for inputs and approvals, what it must never do, and how it pauses at a blocker until the operator chooses a resolution.
- Both interfaces use the same run directory files, input fields, `check-inputs.jq`, checkpoint keys, and journal events and phases, so a run can switch interfaces at any step through R1.
- The skill links to the start, resume, stage, rollback and failure headings, to S2 and the recovery table, and to each run directory reference section. Renaming one of those headings breaks its links.

Keep these in step whenever either file changes: step IDs and headings, commands and flags, gates and what each one approves, run directory files, input fields, checkpoint keys, and journal events and phases.

## Run directory reference

Both interfaces read and write the files below. Technical guide [§6.5](README.md#65-build-the-baseline-commits-locally) lists the manifest fields, and [§9](README.md#9-configuration-parity-validation) describes `config-exceptions.json`.

### Run directory files

Paths are relative to the run directory, and `<attempt>` is the `ATTEMPT` number.

| Path | Written in | Contents | Used in |
|---|---|---|---|
| `inputs.json` | S2 (template), S3 | The migration inputs; see the [field reference](#inputsjson-fields). | S4 and every later step |
| `config-exceptions.json` | S2 (template), E4 | Manual configuration evidence. | E5 |
| `state.json` | S2, then every stage | The checkpoint; see the [keys](#statejson-keys). | R2, every handoff |
| `journal.jsonl` | Every step, through `journal.py` | One event per line; see the [events](#journal-events). | R2, audit |
| `logs/<step>-<attempt>-<UTC time>.log` | A2, C2, D1, D3, E1, E3 and any other logged command | The command's output, named by `logfile`. | F1, audit |
| `reports/tooling-<attempt>.txt` | A3 | The tooling revision, uncommitted script changes and each script's blob hash. | R3 |
| `source-identity.json` | A4 | The source's `id`, `full_name`, `html_url`, `clone_url`, `ssh_url`, `archived`, `visibility` and `default_branch`, from the API. | A5, A7 (`SOURCE_URL`) |
| `target-identity.json` | A4, again after A6 | The same fields for the target. | A5, A7 (`TARGET_URL`) |
| `target-actions-before.json` | A8 | The target's Actions permissions before A8 disabled them. | E7 |
| `reports/target-rules-<attempt>.txt` | A9 | The active rules for both branch names. | A10 |
| `source-archive-backup.git/` | B2 | The local source mirror, never modified; it is not by itself a durable off-host backup. | B3 to B7; optional retained backup |
| `source-construction.git/` | B2 | The construction mirror, where `build` adds `refs/migration/*`. | B8 to D3 |
| `source-original-commit-oids.txt` | B2 | Every source commit ID, taken from the backup. | D4 (`--source-commits`) |
| `reports/source-refs-<attempt>.txt`, `reports/source-pull-refs-<attempt>.txt`, `reports/source-backup-refs-<attempt>.txt` | B3 | The source's refs and pull-request refs, and the backup's refs. | Owner review (technical guide §5) |
| `reports/source-lfs-files-<attempt>.txt` | B4 | LFS files across the archive's history. | B5 |
| `reports/source-size-<attempt>.txt`, `reports/source-blobs-<attempt>.txt` | B7 | The archive's size and largest blobs. | B11, E8 |
| `reports/inspect-<attempt>.txt` | B8 | The `KEY=VALUE` tip inspection (technical guide §6.3). | B9, C1 |
| `reports/selected-blobs-<attempt>.txt`, `reports/selected-trees-<attempt>.txt`, `reports/selected-object-size-<attempt>.txt` | B10 | The largest blobs, full listings of the selected trees, and their reachable Git object bytes without old commit ancestry. | B11, C1 |
| `lean-baseline-manifest.json` | C2 | The baseline manifest. | C3, D1 to D4 |
| `target-verification-<attempt>.git/` | D4 | A fresh mirror of the published target. | D4 |
| `reports/verify-<attempt>.json` | D4 | The verification report (technical guide §10.1). | E9 |
| `reports/parity-<attempt>.json` | E5 | The parity report (technical guide §9). | E8, E9 |
| `target-rollback-<attempt>.git/` | X4 | A mirror of the target before the rollback changed anything. | X7, rollback artifact set |
| `reports/rollback-target-refs-<attempt>.txt`, `reports/rollback-target-identity-<attempt>.json` | X4 | The target's refs and identity at the start of the rollback. | X7, X9, X10 |
| `reports/rollback-target-lfs-files-<attempt>.txt` | X4 | LFS files across the target's history, including any added after cutover. | X4, rollback artifact set |
| `reports/rollback-parity-<attempt>.json` | X4 (only if E3 ran) | How the target's configuration differed from the source's at the start of the rollback. | Rollback artifact set |
| `reports/rollback-target-only-<attempt>.txt` | X7 | The commits the target branches gained after publication. | X7, X8 |
| `rollback-commit-map.txt` | X7 | One line per ported commit: target commit, new source commit and source ref. | X8, X11 |
| `source-rollback-<attempt>.git/` | X8 | A fresh mirror of the source after porting. | X8 |
| `reports/rollback-unmapped-<attempt>.txt` | X8 | Target-only commits the commit map does not cover. | X8, X11 |

### `inputs.json` fields

Start from the [template](../.github/skills/clean-cut-migration/templates/inputs.json); its defaults suit a rehearsal. S4 runs [`check-inputs.jq`](scripts/check-inputs.jq), which lists every field that still needs a value. Runs opened with the v1 template keep it, with `main` and `maintenance` in place of `base` and `development`.

| Field | Value | Used in |
|---|---|---|
| `schema` | `clean-cut-migration-inputs/v2`, as copied. | S4 |
| `mode` | `rehearsal` (default) or `production`. | Every gate |
| `source.host`, `target.host` | Host name only, such as `github.com` or `example.ghe.com`, with no scheme, path, port or credentials. | Every stage |
| `source.repository`, `target.repository` | `OWNER/REPO`. The same name on two hosts is valid; the same repository on both sides is not. | Every stage |
| `target.create_if_missing` | `true` to create a missing target. Default `false`. | A5, A6 |
| `target.visibility` | `private` (default), `internal` or `public`: the visibility of a new target, and the expected visibility of an existing one. | A6, A7 |
| `branches.base`, `branches.development` | Target branch names, which have no defaults. `base` becomes the default branch. The names must differ, and neither may be a directory prefix of the other, such as `dev` and `dev/next`. | S4, then stages A to E |
| `branches.source_base_ref`, `branches.source_development_ref` | Full source refs, such as `refs/heads/release/26A`, when they differ from `refs/heads/<branch>`; otherwise blank. Use branches or lightweight tags. `publish-baseline.sh` compares the advertised ref value, which for an annotated tag is the tag object, so an annotated tag always reports source drift. | S4, then stages B to D |
| `api_versions.source`, `api_versions.target` | GitHub REST API version for each host, default `2026-03-10`. Confirm that each host supports it. | S4, then stages A, D and E |
| `operator` | The person running the migration. Becomes the `Migration-Operator` trailer and the manifest's `operator`. | C2 |
| `approval_reference` | ID of the change record that authorizes the migration, such as `CHG-1234`. Becomes the `Migration-Approval` trailer and the manifest's `approval`. | C2 |
| `commit_identity.name`, `commit_identity.email` | Author and committer of the baseline commits. They must satisfy the target's commit-metadata rules. | C2 |
| `signing.required`, `signing.key_reference` | `true` when the target requires signed commits. Leave the key reference blank to sign with the configured key, or give a GPG key ID or SSH key path; never private-key contents. | A10, C2 |
| `max_push_bytes` | Largest estimated pack to push, default `2000000000`, which is below GitHub's 2 GB push limit. Never raise it to get past a platform limit. | D1, D3 |
| `size_acceptance.metric`, `size_acceptance.threshold` | How the size reduction is measured and the result it must reach. They may remain blank through S4; use the [size metric and threshold guide](README.md#choose-the-size-metric-and-threshold), fill both after B7/B10 measurements, and run `check-size-acceptance.jq` before C1. | C1, E8 (technical guide §15) |
| `exceptions_file` | Configuration evidence file, default `config-exceptions.json`. A relative path resolves against the run directory. | S4, E4, E5 |
| `archive_source_after_acceptance` | `true` when archiving the source is in scope. Default `false`. | E9, E10 |
| `rehearsal_evidence_reference` | The accepted rehearsal's run ID or report. Required for `production`. | S4, every production gate |

### `state.json` keys

S2 writes `schema`, `run_id`, `phase` and `status`; add the other keys as the run proceeds. No script reads the file, so these names are a convention that keeps handoffs readable.

| Key | Content |
|---|---|
| `schema`, `run_id` | `clean-cut-migration-state/v1` and the run ID. |
| `mode`, `phase`, `status` | The run mode, the current phase and its status: `pending`, `in_progress`, `blocked` or `done`. |
| `paths` | Absolute paths of the tooling checkout and the run directory, and of `inputs.json` or the exceptions file when an override puts them elsewhere. The other run files sit at the fixed paths in the [files table](#run-directory-files). |
| `tooling` | The tooling commit and the latest `reports/tooling-<attempt>.txt` from A3. |
| `repositories` | Host, `OWNER/REPO`, numeric ID and canonical clone URL of the source and the target. |
| `owners` | The freeze, backup, rollback and configuration owners. |
| `acceptance` | The size metric and threshold, `source_freeze` status/owner/reason/evidence, backup status/destination/owner/scope/reason/evidence, and named CI, build and deployment checks. Use `acceptance.source_freeze.status` values `confirmed` or `waived-test-rehearsal`. Use `acceptance.backup.status` values `verified`, `recommended-not-provided` or `not-applicable`; never describe a waiver or omitted backup as passed. |
| `approvals` | One entry per approval: gate, approver, exact scope (resource, manifest or action), reference and UTC time. |
| `blockers` | Each blocker's step, cause, owner, chosen resolution and status: `open` or `resolved`. |
| `evidence` | Report paths and exit codes, with static parity kept apart from live acceptance evidence. |
| `rollback` | The case from X1, the X9 decision, and the X4 mirror and commit map paths, then the artifact set from X11. |

Update the file through a temporary file so that a failed write never leaves it half written, for example after R3 writes a new tooling report:

```bash
jq --arg report "reports/tooling-$ATTEMPT.txt" '.tooling.report = $report' "$RUN_DIR/state.json" \
  > "$RUN_DIR/state.json.new"
mv "$RUN_DIR/state.json.new" "$RUN_DIR/state.json"
```

This is the checkpoint of a rehearsal run after D4, in which a second session resumed the run and published:

```json
{
  "schema": "clean-cut-migration-state/v1",
  "run_id": "20260414T0930Z-rehearsal",
  "mode": "rehearsal",
  "phase": "publication",
  "status": "done",
  "paths": {
    "tooling": "/srv/migration/clean-cut-migration-tools",
    "run_dir": "/srv/migration/clean-cut-migration-tools/gh-to-gh-propagation/.migration-runs/20260414T0930Z-rehearsal"
  },
  "tooling": {
    "commit": "4f2a9c1e7b3d5f6a8c0e2b4d6f8a1c3e5b7d9f0a",
    "report": "reports/tooling-2.txt"
  },
  "repositories": {
    "source": {"host": "github.com", "repository": "octo-org/legacy-app", "id": 123456789, "clone_url": "https://github.com/octo-org/legacy-app.git"},
    "target": {"host": "example.ghe.com", "repository": "octo-org/legacy-app-rehearsal", "id": 4821, "clone_url": "https://example.ghe.com/octo-org/legacy-app-rehearsal.git"}
  },
  "owners": {"freeze": "@source-owner", "backup": "@backup-owner", "rollback": "@rollback-owner", "configuration": "@config-owner"},
  "acceptance": {
    "size_metric": "rev-list --disk-usage",
    "size_threshold": "<= 500 MiB",
    "source_freeze": {
      "status": "confirmed",
      "owner": "@source-owner",
      "window": "2026-04-14T10:00:00Z/2026-04-14T18:00:00Z",
      "reason": null,
      "evidence": "reports/freeze-1.txt"
    },
    "backup": {
      "status": "recommended-not-provided",
      "destination": null,
      "owner": "@backup-owner",
      "scope": "off-host source Git and LFS backup",
      "reason": "Source remains unarchived; owner declined the recommendation.",
      "evidence": "journal.jsonl B6 decision"
    },
    "checks": ["CI build-and-test on both branches", "Staging deployment from the base branch"]
  },
  "approvals": [
    {"gate": "A5", "approver": "@target-owner", "scope": "Create example.ghe.com/octo-org/legacy-app-rehearsal as private and disable its Actions", "reference": "CHG-1234", "utc": "2026-04-14T10:05:00Z"},
    {"gate": "C1", "approver": "@source-owner", "scope": "Build from reports/inspect-1.txt", "reference": "CHG-1234", "utc": "2026-04-14T11:40:00Z"},
    {"gate": "D2", "approver": "@target-owner", "scope": "Publish lean-baseline-manifest.json to target ID 4821", "reference": "CHG-1234", "utc": "2026-04-14T13:55:00Z"}
  ],
  "blockers": [
    {"step": "A10", "cause": "An enterprise ruleset requires signed commits on all branches", "owner": "@migration-operator", "resolution": "Set signing.required to true and configured an SSH signing key before C2", "status": "resolved"}
  ],
  "evidence": {
    "static": [
      {"step": "B8", "report": "reports/inspect-1.txt", "exit_code": 0},
      {"step": "D3", "report": "logs/D3-2-20260414T140512Z.log", "exit_code": 0},
      {"step": "D4", "report": "reports/verify-2.json", "exit_code": 0}
    ],
    "live": []
  }
}
```

### Journal events

`journal.py` appends one JSON object per line to `journal.jsonl`, with `phase`, `actor`, `action`, `attempt`, `event`, `run` and `utc`, plus `reference` and `exit_code` when given. It never rewrites a line, so correct a mistake with a new event.

Name the phases `intake` (S1 to S4), `preparation` (stage A), `capture` (B), `construction` (C), `publication` (D), `configuration` (E1 to E5), `acceptance` (E6 to E8), `cutover` (E9), `archival` (E10 and E11) and `rollback` (E12 and X1 to X11). Resume and failure steps keep the phase of the step they continue. Raise `ATTEMPT` for each retry and each resumed session, and never reuse a number within a run, because report names include it.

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
