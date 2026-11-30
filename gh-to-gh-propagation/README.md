# Clean-cut migration technical guide

This guide explains how to move the active work of a large GitHub repository into a new, lean repository while the original stays untouched as the complete historical archive. It covers the graph design, prerequisite checks, what each script does and why, configuration recreation, validation, governance, risks, rollback and acceptance. Rehearse against disposable repositories first. Before a production cutover, obtain approval from the source and target owners, a maintenance window and a tested recovery path.

To run a migration, follow the [manual operator playbook](OPERATOR-PLAYBOOK.md) or use the [agent interface](../.github/skills/clean-cut-migration/SKILL.md). Both journal every step. Supply a nonempty mapping of target branch names to full source branch or lightweight tag refs, and name one mapped target as the GitHub default. Source and target can be on different hosts. The default does not establish a parent, merge base or shared root. The [`scripts/`](scripts/) directory implements the procedure and has a local regression suite (§17).

## Contents

- [1. Executive summary](#1-executive-summary)
- [2. Architecture and commit-graph analysis](#2-architecture-and-commit-graph-analysis)
- [3. Recommended approach and trade-offs](#3-recommended-approach-and-trade-offs)
- [4. Prerequisites](#4-prerequisites)
- [5. Repository cleanup and reference sanitization](#5-repository-cleanup-and-reference-sanitization)
- [6. Migration procedure](#6-migration-procedure)
- [7. GitHub configuration and metadata](#7-github-configuration-and-metadata)
- [8. Configuration recreation automation](#8-configuration-recreation-automation)
- [9. Configuration parity validation](#9-configuration-parity-validation)
- [10. Migration validation](#10-migration-validation)
- [11. Historical investigation workflow](#11-historical-investigation-workflow)
- [12. Governance and anti-bloat controls](#12-governance-and-anti-bloat-controls)
- [13. Risks and limitations](#13-risks-and-limitations)
- [14. Rollback and cutover](#14-rollback-and-cutover)
- [15. Acceptance checklist](#15-acceptance-checklist)
- [16. References](#16-references)
- [17. Scripts and tests](#17-scripts-and-tests)
- [18. Copilot-guided execution](#18-copilot-guided-execution)

## 1. Executive summary

Keep the existing repository untouched as the historical archive. Create a new, empty repository and publish only the mapped heads. For each distinct selected source commit and each recursively retained best merge base, build one **new** commit with an approved tree. Alias branches share a commit; different commits with identical trees are not aliases. Ancestor relationships stay intact, but unrelated branches do not acquire a common root. No historical commit, including a source snapshot root or merge-base commit, goes to the target.

This rewrites history. The baseline commits get new object IDs, and the old commit sequence, signed commits, tags, pull requests and release metadata stay in the archive with its refs. If the active repository must keep original commit IDs or detailed ancestry, choose a different, measured scope: keeping every ancestor of the required old tips also keeps the old graph and every object it reaches. Neither a shallow clone nor a local replacement ref gives the repository complete ancestry.

- Leave the archive's history intact. All size reduction happens in the new repository.
- Push only the approved branches. Never push mirror refs, `refs/replace/*`, all source tags or old branches to the target.
- Recreate GitHub settings and metadata in the target and validate them separately (§7–§9).
- Publish only after the §6.6 gates pass, with GitHub Actions disabled on the target until its configuration is recreated and validated. The first push publishes objects, and deleting refs afterward does not remove them from clones, forks or GitHub's cached views.
- Archive the source only after the acceptance checklist (§15) passes.

## 2. Architecture and commit-graph analysis

### Topology

The first diagram shows one observed pair of source tips. The owners chose `stable` as the target default and also mapped `integration`. The names describe the team's workflow; they tell us nothing about ancestry. Here Git finds one best merge base, `B`.

```text
Before migration (example)

      o---o---o---T  stable
     /
...-B
     \
      o---o---I      integration
```

For this two-tip example, `S` is a new root with the approved tree of `B` (by default its source tree). `T'` and `I'` are new commits holding the approved tip trees. Each is a direct child of `S`. Their ancestry is real in the new repository; none has a historical parent.

```text
After migration

       T'  stable (default)
      /
     S
      \
       I'  integration

git merge-base --all stable integration  => S
```

Start with all **distinct source tip commits**. For every pair of retained commits, add **all** best common ancestors (`git merge-base --all`); repeat with newly retained nodes until no node is added. No common ancestor contributes nothing. For each retained node, keep only its **immediate retained ancestors** as parents: omit a proposed parent when another retained ancestor lies between it and the child. Build synthetic commits in parent-before-child order. Map each target to the new commit for its source tip. For example:

| Source-tip relation | Lean topology | Result |
|---|---|---|
| Same commit | One commit `S`; both `stable` and `integration` point to it. | Identical tips; merge base `S`. |
| `stable` is an ancestor of `integration` | `S` (`stable` tree) -> `I'` (`integration` tree). | `stable` stays an ancestor of `integration`; merge base `S`. |
| `integration` is an ancestor of `stable` | `S` (`integration` tree) -> `T'` (`stable` tree). | `integration` stays an ancestor of `stable`; merge base `S`, even though `stable` is the default. |
| Diverged, with exactly one best merge base | `S` (approved base tree) with direct children `T'` and `I'`. | Neither tip is an ancestor of the other; merge base `S`. |
| Inspection finds no common ancestor for `stable` and `docs/handbook` | Each line keeps its own ancestry; neither acquires a parent from the other. | No common ancestor; do not force a merge. |
| Criss-cross with best bases `P` and `Q` | Retain synthetic counterparts of **both**, and recursively retain their best base(s) too. | The target can report multiple best bases; choosing just one would change later merges. |
| A selected merge bridges two otherwise unrelated selected tips | The bridge descends from both synthetic lines; the lines can still have separate roots. | `merge-base --all` of the original pair remains empty, even though a selected descendant reaches both. |

These are examples, not disjoint modes. One migration can contain aliases, chains, disconnected histories, criss-crosses and a bridging merge. A single mapped branch produces a single synthetic tip. Parents are sorted by source OID for deterministic order; **reachability, not historical first-parent semantics**, is preserved. Test release tooling that follows `--first-parent`. Original root snapshots and merge bases contribute **trees**, never historical commit objects, archive parent edges or extra public refs.

The optional investigation flow (§11) runs in a disposable developer clone. It fetches archive objects into local-only refs and can add local replacement mappings for inspection. Those refs stay local, and the archive remote is never a push destination.

```text
Investigation clone only (not the published repository)

lean/stable --- T'               archive/stable --- ... --- T
                 \                                        /
                  local refs/replace/* mapping -----------

lean/integration --- I'          archive/integration --- ... --- I
```

The mapping line is conceptual and adds no parent edge to the lean repository. A `git replace` ref changes object lookup only for local commands that honor replacement refs; the remote repository's graph stays as published.

### Technique assessment

| Technique | Object IDs and graph | History tools | Assessment |
|---|---|---|---|
| Keep old tips and all their ancestors | Unchanged when nothing is rewritten. | Log, blame, bisect and merges work on the original history. | Use only when keeping history outweighs size reduction. |
| New baseline commits over retained synthetic ancestors | All commit IDs are new; the manifest records their source IDs. | Best bases and ancestry among selected tips remain meaningful; old history stays in the archive. | **Recommended** when approved snapshots and their merge relationships matter more than old commit identity. |
| Rewrite with a tool such as `git filter-repo` | Rewrites affected commits, trees and tags; signatures on rewritten objects no longer verify. | Keeps a selected graph while removing paths or blobs; every retained descendant can get a new ID. | Use when selected history is required. Rehearse on a copy, inspect every ref and measure the result. |
| Shallow clone or deepen | Commits at the shallow boundary act as roots; history is incomplete. | Some ancestry and merge operations are limited and can change as the clone deepens. | Suits bandwidth-limited working clones. It cannot prove a real common ancestor. |
| `.git/info/grafts` | Changes apparent parentage locally without rewriting stored commits. | Local and fragile. | Deprecated by Git in favor of replacement refs ([`git replace`](https://git-scm.com/docs/git-replace)). Unsuitable for the target graph. |
| `git replace` | Adds `refs/replace/*` mappings; original IDs remain. | `git log`, `git blame` and `git rev-list` can show the substituted history. | Investigation aid only (§11). |
| Graft or reparent a commit, then keep replacement refs | Shows an ancestry that the stored parent links lack. | Behavior differs across tools, clones and servers. | Build real commits with explicit parents instead. |

- **Keeping old tips:** the exact old tip commits need all their ancestors, so the historical blobs those ancestors reach stay in the active repository. Dropping the ancestors means losing the original complete ancestry.
- **Rewriting:** path selection and ref policy decide the result. A rewrite leaves old objects in place while old refs or other reachable commits still hold them.
- **Replacement refs:** every Git command uses them by default except reachability traversal such as prune, pack transfer and `fsck`, and they disable commit-graph use ([`git replace`](https://git-scm.com/docs/git-replace)). They change neither server-side ancestry nor repository size, and ordinary history views can traverse the replaced-in archive graph.

[`git merge-base`](https://git-scm.com/docs/git-merge-base) without `--all` can return an unspecified member of a set of best bases. The graph plan preserves the set. A changed mapping, unexpected edge, missing object or moved frozen ref needs investigation and fresh approval; several best bases or no base at all are not errors.

## 3. Recommended approach and trade-offs

Use the **new snapshot graph** when all of these hold:

1. The source stays available as the unchanged historical archive.
2. The active content is the approved set of branch snapshots and the approved trees of all retained merge bases.
3. New commit IDs and a shorter active history are acceptable.
4. Merges and comparisons happen inside the new repository; nobody needs to merge against old source commits across repositories.

[`git commit-tree`](https://git-scm.com/docs/git-commit-tree) creates a commit from a tree and explicitly supplied synthetic parents. Each tree initially matches the source; owners can approve a cleaned tree for a particular retained node, not an arbitrary new edge. The manifest records the source-to-synthetic graph, per-node source and approved trees, operator, date and approval reference. Old authorship and signatures do not carry over.

If developers need an older commit sequence in the active repository, run a measured `git filter-repo` project instead, with a full ref inventory and explicit rules for which paths and commits to keep. A rewrite does not automatically keep every merge semantic, tag signature, release reference or platform object, so compare the rewritten graph and representative merge results with the requirements before choosing it.

## 4. Prerequisites

### Decisions and approvals

- Name the accountable source and target repository owners, the migration operator, the security reviewer and the go/no-go approver.
- Record every source-ref-to-target mapping, the target default, approved plan (all source commits, source/approved trees and parents), content exclusions, target visibility and access model, and the cutover window.
- Decide which issues, pull requests, discussions, projects, releases, packages, wikis and audit records stay only in the archive and which are recreated or linked.
- Decide whether branch protection, rulesets, workflow permissions, environments, deployment approvals and required status checks stay equivalent or change on purpose.
- Freeze or coordinate writes during the final baseline capture. If a source branch advances, recapture, reapprove and rebuild; publish no stale snapshot.

### Tooling and access

- Git, Git LFS when used, GitHub CLI (`gh`), `jq` 1.6 or later, Bash 3.2 or later, Python 3.8 or later for runtime helpers, journaling and tests (§17), and optionally `git-sizer`. Native Windows jq must support `--binary`; jq 1.8.2 is exercised by the Windows setup.
- Authenticated Git transport and `gh auth status --hostname HOST` for both the source host and the target host, each with its own credentials. On GHE.com the host is `SUBDOMAIN.ghe.com`, every account is a managed user account (Enterprise Managed Users is the only identity model), and Git over SSH uses `SUBDOMAIN@SUBDOMAIN.ghe.com:OWNER/REPO.git` ([network details for GHE.com](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom)).
- Read access to the source and administration and write access to the target. Teams, organization secrets, organization rulesets, runners and policies can need organization-level access.
- Organization-policy review does not require changing organization settings or giving the migration operator a broad `admin:org` token. Owner-provided policy and integration evidence can cover administrative reads the operator cannot perform; see [playbook A1](OPERATOR-PLAYBOOK.md#a1-review-the-publication-blockers). Repository-level configuration and publication checks still need the corresponding source and target access.
- An encrypted, access-controlled backup location with room for a full mirror and all LFS objects.
- A disposable target repository and a test workspace separate from production. Create targets without a README, license or `.gitignore`, and confirm they are empty before the first push (§6.6).
- GitHub.com, GHE.com and GitHub Enterprise Server (GHES) release on different schedules and can expose different API versions and features. GHE.com has no public repositories and no GitHub Marketplace ([GHE.com feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency)). Validate every REST endpoint, API version, policy and plan-gated feature against both hosts.

### GitHub CLI and Git authorization

At intake, identify the account and credential type for `gh` on each host and the separate credential Git will use to push. Request the access needed for the planned operations before construction, rather than discovering a missing permission during publication. Never collect tokens or secret values in chat, input files, logs or issue comments.

| OAuth or classic-token scope | Purpose |
|---|---|
| `repo` | Read private source repositories and perform authorized target repository operations. It grants broad repository access; the account also needs the appropriate repository role. |
| `read:org` | Read organization and team membership where needed. It is part of `gh`'s standard minimum for browser and classic-token login. |
| `gist` | Part of `gh`'s standard minimum for browser and classic-token login; the migration itself does not use gists. |
| `workflow` | Add or update files under `.github/workflows/` with an OAuth or classic token. Request it on the target credential **upfront** when Git will use that credential and workflows are retained or their presence is not yet known. Source-only reads do not need it. |
| `delete_repo` | Needed for token-based repository deletion only if the owners separately approve the optional delete-and-recreate rollback at X9/X10; do not request it for a normal migration. |

The standard `gh` browser login requests `repo`, `read:org` and `gist`; a classic token supplied to `gh auth login --with-token` needs those scopes too. For a new target-host browser login that needs workflow-write access, the operator can run `gh auth login --hostname "$TARGET_HOST" --web --scopes workflow`. For an existing stored OAuth login, after authorizing the change, use `gh auth refresh --hostname "$TARGET_HOST" --scopes workflow`. A source-only host can use `gh auth login --hostname "$SOURCE_HOST" --web`; when both repositories use the same host and account, one appropriately scoped login serves both. See the [`gh` login](https://cli.github.com/manual/gh_auth_login), [`gh` refresh](https://cli.github.com/manual/gh_auth_refresh) and [OAuth scope](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps) references.

Check the active account and granted scopes with `gh auth status --hostname HOST` in the operator's terminal, without recording its output. If a scope is not visible, have the credential owner verify the applicable permissions; an unknown required permission is not a pass. Environment-provided tokens take precedence over stored logins, and `gh auth refresh` cannot change such a token: arrange a correctly permitted credential through the approved channel instead. For fine-grained tokens or GitHub Apps, OAuth scope names do not apply; select the appropriate repository permissions for each endpoint, including source contents read, target contents write and, when needed, target workflows write, plus the required repository administration, Actions, variable, secret-metadata and environment permissions.

Git may use an SSH key or a credential helper unrelated to the active `gh` login. Check the actual push credential's access to the target and its ability to publish workflow files; a `workflow` scope on some other token proves neither. Scopes also do not grant repository roles, organization approval or SSO authorization. Do not request broad `admin:org` access as a blanket prerequisite: use owner-provided evidence for organization policy checks where appropriate. Recheck the actual push credential at [D1](OPERATOR-PLAYBOOK.md#d1-run-the-publication-dry-run), before any LFS upload.

### Safety boundaries

- Never run history rewrites, ref deletion, `reflog expire` or object pruning against the only source copy.
- Never use `git push --mirror` toward the lean target.
- Never copy secret values into a manifest, terminal output, shell history, issue or log.
- Preserve the archive. The lean repository does not back it up.

### Windows (Git Bash)

Use Git for Windows' **Git Bash**, with GitHub CLI, native jq and a real Python installation available in that shell. Git LFS and signing tools are required for the corresponding features. Running `bash` from PowerShell can select the Windows WSL launcher, so open Git Bash explicitly. These tools do not require WSL.

From the tooling checkout in Git Bash:

```bash
# Optional: select an installed Python when python3 is absent or a Windows Store alias.
export MIGRATION_PYTHON='C:\path\to\Python\python.exe'
ROOT=$(git rev-parse --show-toplevel)
source "$ROOT/gh-to-gh-propagation/scripts/runtime.sh"
bash "$ROOT/gh-to-gh-propagation/scripts/check-runtime.sh"
migration_python -m unittest discover -s "$ROOT/gh-to-gh-propagation/tests" -v
```

Omit the `MIGRATION_PYTHON` assignment when `python3 --version` already resolves to the intended interpreter. Keep it exported in every operator shell when an override is needed. The test suite also accepts `MIGRATION_BASH` as an explicit executable override; normally, running the suite from Git Bash selects the correct shell without it. Install missing dependencies through your approved package source; the runtime checks do not install packages or change global configuration.

GitHub CLI authentication and Git Credential Manager authentication are separate. If `gh` can read the repository but Git asks for credentials, a read-only transport check can use the existing CLI login without changing global configuration: `git -c credential.helper= -c 'credential.helper=!gh auth git-credential' ls-remote --refs "$SOURCE_URL"`, with `SOURCE_URL` taken from the API. Apply any selected helper consistently to the operator's Git commands; do not log its credential exchange or put tokens in URLs. A working credential helper does not grant organization policy access.

Every shell script sources `scripts/runtime.sh`. The playbook loads it in S2 and S4 so native Windows jq always emits LF (`--binary`), including process-substitution readers. `migration_path` resolves relative inputs against the run directory and accepts Windows absolute paths. Configuration documents are streamed through stdin, not placed in native command-line arguments, avoiding Windows' command-line length limit. Do not globally disable MSYS argument conversion: actual file arguments need it.

Run and temporary directories use a protected Windows DACL for the current user and SYSTEM. Existing run directories are checked for unexpected allow entries before resuming; Administrators are also permitted. `umask` alone is not a Windows access-control guarantee. The helper changes only the directory it creates or is explicitly asked to protect, never machine-wide policy. A failure to establish or verify access stops execution.

Use a local filesystem and sufficient space for two complete source mirrors, LFS objects and verification clones. Source and target ref names must be representable on that filesystem: Windows rejects reserved names such as `aux`, case-only collisions, and case-insensitive directory-prefix collisions. B2 checks all advertised source refs before cloning; baseline construction checks the selected target and construction refs before writing. Bare repositories preserve trees without checking out Windows-incompatible filenames, but ordinary developer checkouts still have platform constraints. UNC workspaces and arbitrary long paths require a separate representative rehearsal; a short local workspace is preferable.

The same publication, configuration, rollback and owner-approval gates apply on Windows. Passing local tests does not establish access to a hosted repository, a source freeze, configuration parity, or live build/deployment acceptance.

### Publication blockers: check before construction

Start this checklist at intake and keep it open until publication. Record each result, its owner and its evidence in the [run journal](OPERATOR-PLAYBOOK.md#rules-for-every-step). For a repository that does not exist yet, review the intended organization and enterprise policy before it is created, and mark target-only checks pending until it exists. An unknown, denied or inconclusive result blocks a required check; the source-backup recommendation is advisory only while the source remains unarchived.

| Earliest check | Required evidence |
|---|---|
| Intake: tooling, access and host | The operator checks Bash, Git, `gh`, `jq`, Python, LFS and signing tools where needed, host and API versions, and the canonical source identity. The target owner confirms the destination, access and the right to create the initial branches. |
| Before creation: destination policies and integrations | Organization and enterprise owners identify branch and push rulesets, creation restrictions, signature, metadata and file policies, Actions policies, and installed apps and webhooks, including integrations triggered by creation itself. |
| After preparation, before build: the actual target | The API identity and visibility match the approved target, it is active, `git ls-remote` succeeds with no output, and Actions are disabled and verified under approval. Read the rules for **each** mapped target, including aliases, in [playbook step A9](OPERATOR-PLAYBOOK.md#a9-read-the-target-rules) and review them with the owner. |
| Before freeze and build: source, content and LFS | Production, archival, and non-test rehearsals require a source-owner-confirmed freeze window. A rehearsal on an explicitly designated test repository may record an owner-approved freeze waiver; B2 ref capture and D1/D3 drift checks remain mandatory, and any mismatch blocks publication. A durable full Git/LFS backup is strongly recommended and any omission is recorded, but is not a gate while the source remains unarchived. Archival still requires a verified retained backup. Review retained trees, Git file and pack limits, the LFS endpoint and quota, submodules and archive dependencies; payloads referenced by the target trees must still be available for publication and verification. |
| Immediately before publication: manifest and drift | A successful publisher dry run against the exact manifest and destination: approved refs and OIDs, a still-frozen source, a still-empty target, Actions and rules, pack size, files and the LFS plan (§6.6). |

If a check is blocked:

- **Tooling, access and host:** fix the tooling or host credentials with the owner. GitHub also answers 404 when access is missing, so a failed lookup leaves existence unknown; create no replacement repository on the strength of it.
- **Destination policies and integrations:** choose a compliant initial publication path or a separately approved eligible target, and defer if neither is available. Administrators make the policy decisions.
- **Actual target:** never reset a populated target. For required signatures, arrange a trusted signing identity and sign the synthetic commits. For restricted pushes, have the owner confirm the permitted actor or process.
- **Backup recommendation:** record an unavailable or declined durable source backup as non-compliance in the checkpoint and journal; it does not block a non-archival baseline migration. Obtain and verify the full backup before archival.
- **Test-rehearsal freeze waiver:** record an owner-approved waiver as non-compliance, not as a verified freeze. Keep the B2 source-ref snapshot and D1/D3 drift checks; stop on any mismatch. Do not use this waiver for production, archival, cutover, or source writes.
- **Content and target LFS:** resolve missing target content or unavailable LFS payloads before publication, or have a cleaned tree approved separately and then remeasure and rebuild. Keep `--max-push-bytes` within the host's push limit.
- **Manifest and drift:** stop and reconcile. Any change to the target or manifest needs a new dry run and a new publication approval. Keep the failed attempt's evidence.

Review the rule parameters and inherited policy with the responsible administrator, including any push rules, required checks or integrations that the branch rules query does not show. Journal the chosen resolution, its approval and evidence, repeat the check, then continue. The §6.6 gates run again before publication even when every early check passed.

## 5. Repository cleanup and reference sanitization

The supplied [GitHub Enterprise Migrations repository cleanup guidance](https://github.github.com/enterprise-migrations/#/./clean-up-repositories/index?id=repository-cleanup) is an input to this design; its Markdown source is at [clean-up-repositories/index.md](https://github.github.com/enterprise-migrations/clean-up-repositories/index.md). It covers archived-source and new-baseline designs, optional local `git replace`, `git-sizer`, `git-filter-repo`, Git LFS and ignore controls. Its `git reflog expire --all --expire=now` and `git gc --prune=now --aggressive` snippet destroys unreachable objects. Run it only in a disposable clone, never against the archive, the source of record or the only backup.

### Reference policy

The target starts empty and receives only approved refs. Inventory the source refs and classify each one. Some server-side refs are neither visible nor writable through ordinary Git transport.

| Ref or metadata | Target treatment | Reason |
|---|---|---|
| All mapped target heads | Create at their synthetic tip commits. | The exact set of names and OIDs must match `target_refs`; an internal node needs no published ref. |
| Other branches | Leave out by default. Recreate only branches with an owner, a purpose and an approved new baseline. | Stale or abandoned branches can keep old commits and blobs reachable. |
| Tags (`refs/tags/*`) | Leave out. Recreate approved current release tags once the owners decide what each tag means in the new graph. | Pushing an old annotated tag can bring the historical graph with it. Recreated tags have new targets and IDs, so their signatures cannot carry over unchanged. |
| Notes, replace refs, custom namespaces | Leave out unless required and reviewed. | They can retain objects or alter views. `refs/replace/*` stays in local investigation clones. |
| Pull-request refs (`refs/pull/*`) | Inventory them and account for platform behavior; they cannot be edited or deleted like branch refs. Publish to a new repository, never to the source. | GitHub documents them as read-only, and old clones or merges can reintroduce sensitive history ([removing sensitive data](https://docs.github.com/en/enterprise-cloud@latest/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)). The host controls their visibility and removal. |
| Reflogs | Git push does not transfer them. Inspect local clones when diagnosing retained objects. | A local reflog keeps objects reachable for local garbage collection. It gives no grounds to prune the source. |
| GitHub platform objects | Decide separately for pull requests, issues, releases, discussions, wiki, Actions runs and artifacts, packages, webhooks, deployments and audit records. | They are not Git refs, so pushing commits does not move them. |
| Git LFS objects | Inventory them and migrate only objects referenced by the approved target trees and history. | LFS content is stored apart from Git objects, so a Git mirror alone does not show that every LFS object was backed up or removed. |

### Source inventory

[Playbook steps B3 to B7](OPERATOR-PLAYBOOK.md#stage-b-capture-the-frozen-source) record the source refs, pull-request refs, backup refs, LFS files, archive size and largest blobs in the run directory. Read the results with these limits in mind:

- `git ls-remote --refs` lists advertised refs. The `refs/pull/*` query is diagnostic and can miss server-managed refs.
- An API inventory shows platform refs but neither their object reachability nor whether they can be changed.
- `git fsck --full --no-reflogs --unreachable` reports objects that no ref reaches. Use it for diagnosis and delete nothing automatically.

The migration proof is the reachable object set of the new repository (§10). A Git client cannot prove that a hosted platform has physically erased objects, so report that platform limit rather than claim erasure.

The target must list no refs before the first push (playbook step A7). After publication, compare its refs exactly with the approved set. A fresh repository matters because GitHub can retain or expose platform-managed refs and objects that ordinary Git refs cannot control.

## 6. Migration procedure

This section explains the [operator playbook](OPERATOR-PLAYBOOK.md) commands. Use its numbered steps, journal and gates in order; examples below use its variables (`$SCRIPTS`, `$BACKUP`, `$CONSTRUCTION`, `$BRANCHES_FILE`, `$APPROVED_PLAN`, `$MANIFEST`). The automation is in [`scripts/`](scripts/) (§17).

Source and target can be on different hosts, for example two GitHub Enterprise Cloud enterprises with data residency (GHE.com). The API scripts take explicit hosts, Git operations use the supplied URLs, and each host needs its own credentials. For GHE.com, pass `SUBDOMAIN.ghe.com` as the `gh` host and `gh` resolves the API endpoint.

`git clone --mirror` copies every advertised ref, including `refs/replace/*`. Git applies replacements by default, so `rev-parse`, `rev-list` and `log` could otherwise see a replaced commit or tree. The playbook exports `GIT_NO_REPLACE_OBJECTS=1` for the whole session; the construction, publication, ranking and verification scripts also disable replacements.

### 6.1 Back up and create a separate construction mirror

[Playbook step B2](OPERATOR-PLAYBOOK.md#b2-mirror-the-source) clones two mirrors from the source: an archive backup that is never modified, and a separate construction mirror where `build` writes its commits and refs. Both are checked with `git fsck --full`, and their refs are compared to confirm they start identical.

- The backup never receives construction refs, so the commit list taken from it (`source-original-commit-oids.txt`) holds only source commits. §10 passes it to `verify-lean-repo.sh --source-commits`.
- When the source uses LFS, fetch payloads into the construction mirror from the reviewed source endpoint so selected baseline content can be published and verified. Fetch them into the backup mirror as well when retaining a full source backup; that copy is recommended for a non-archival migration and mandatory if the source will be archived.
- Strongly recommend storing the source backup, including its LFS payloads when available, in approved immutable or retention-locked storage and checking that it is readable. If it is declined or unavailable while the source remains unarchived, record the owner, reason, scope and evidence gap in `state.json.acceptance.backup` and the journal; do not mark it passed or treat the local mirror as durable. A full retained backup with verified recovery remains mandatory before source archival.
- Never prune or rewrite either mirror.

A mirror clone covers advertised Git refs only. It does not back up GitHub settings, issues, pull requests, hidden platform refs, Actions secrets, packages or external systems. [`git bundle --all`](https://git-scm.com/docs/git-bundle) can serve as an extra portable Git backup, but a bundle holds only the Git objects reachable from its refs, without LFS payloads or GitHub metadata.

### 6.2 Measure size, refs and large objects

Playbook steps B4 and B7 list the archive's LFS files and record `count-objects`, `rev-list --disk-usage`, optional `git-sizer` output and a `rank-blobs.sh` ranking for it.

`rank-blobs.sh` prints `size<TAB>blob-oid<TAB>path`, largest first, for blobs reachable from all refs or from the revisions given after `--`. It keeps paths that contain spaces intact; a pipeline that splits on whitespace, such as `awk '{ print $4 }'` over `cat-file --batch-check` output, reports `docs dir/big file.bin` as `docs`. The path is the first one at which Git met the blob, and `git log --all --find-object=<oid> --name-status` lists every path for a flagged blob. Git LFS pointer files are small, so LFS payloads are absent from this ranking; `git lfs ls-files --all --size` lists them.

The ranking is a review list, not a deletion list: check each path and whether it is in an approved baseline. GitHub blocks files larger than 100 MiB, warns above 50 MiB and rejects a push larger than 2 GB ([repository limits](https://docs.github.com/en/enterprise-cloud@latest/repositories/creating-and-managing-repositories/repository-limits), [large files](https://docs.github.com/en/enterprise-cloud@latest/repositories/working-with-files/managing-large-files/about-large-files-on-github)). `publish-baseline.sh` checks the file and push limits before pushing (§6.6).

### 6.3 Identify and freeze the baselines

New runs use `clean-cut-migration-inputs/v3`. A `branches` example is `{"default":"stable","mappings":[{"target":"integration"},{"target":"stable","source_ref":"refs/heads/stable"},{"target":"release/long-term","source_ref":"refs/tags/lts-cut"}]}`. The default must be a mapped target. `integration` defaults to `refs/heads/integration`; omission, null and blank have the same meaning. A tag must point directly to a commit, not an annotated tag object. Multiple names may select the same tip. Normalize once per attempt using [S4](OPERATOR-PLAYBOOK.md#s4-load-the-inputs-in-every-shell); do not change the recorded inputs:

```bash
# Creation forms; S4 and B8 guard against overwriting existing evidence.
(set -C; jq -ec --arg layout graph -f "$SCRIPTS/branch-inputs.jq" "$INPUTS" > "$BRANCHES_FILE")
(set -C; bash "$SCRIPTS/build-baseline.sh" inspect --git-dir "$CONSTRUCTION" \
  --branches-file "$BRANCHES_FILE" > "$INSPECT")
```

The branch reader returns `{default,mappings:[{target,source_ref}]}` for v1, v2 and v3 with `--arg layout graph`. Inspection resolves the frozen refs in a full mirror and prints **only** a JSON `lean-baseline-plan/v1` on stdout. Its `default_branch`, `branches:[{target,source_ref,source_commit}]` and `nodes` describe §2's graph. Each `nodes[<source commit>]` contains `source_tree`, `parents` (retained **source** commit IDs) and `tree` (initially `source_tree`). Keep this inspection intact even when owners reject it. Shallow repositories and `info/grafts` cannot establish the required ancestry.

**Recorded runs:** the legacy no-layout branch reader still returns the pair fields for old v1/v2 inputs. The old builder interface (`--base-branch`/`--development-branch` or `--main-branch`/`--maint-branch`, `--main-ref`/`--maint-ref`, approved commit and optional tree flags) remains available for pair runs with their original approvals. Its `KEY=VALUE` output and v1 manifest are not graph-plan JSON. Do not mix the interfaces; keep old manifests and use the same publisher/verifier flags without conversion.

### 6.4 Decide the minimum new graph

Review every node, not only branch tips. [B9–B11](OPERATOR-PLAYBOOK.md#b9-read-the-inspection-values) make a draft, feed distinct `.nodes[].tree` IDs to `rank-blobs.sh -- --stdin` and `git rev-list --objects --disk-usage --stdin`, and list the trees for review. A file retained only at an internal merge base still counts towards size, policy and LFS quotas.

For future clean-cut migrations, recommend Git LFS for retained non-text assets by default, while keeping text files in Git. Identify unusually large text files in the post-migration note. This is a recommendation, not automatic authorization to rewrite content: owners approve any cleaned trees and the exact overrides.

If cleanup is required, create a reviewed tree object in the construction mirror, diff it against `source_tree` and change only that node's `tree` in the draft. There is one approved tree per node, shared by any aliases. Filtering content requires explicit product-owner approval; it is not permission to change parents, delete a mapping or choose a more convenient merge base. Remeasure the final draft.

Also look for content that still depends on the archive:

- A root `.lfsconfig` can send Git LFS traffic to the archive's endpoint.
- `.gitmodules` URLs can point at the archive's organization, and relative URLs such as `../shared-lib.git` resolve against the new repository's URL.
- Workflows, build files and documentation can name the archive repository.

Playbook step B10 inspects `.lfsconfig`, `.gitmodules` and archive references across all proposed trees. Review workflows and all large blobs there too. Decide each hit before construction; §10 checks the published result. The backup and construction mirror retain source history by design. Only the mapped target heads and their reachable synthetic graph go to the fresh target.

### 6.5 Build the baseline commits locally

At C1, save the final draft to a new `reports/approved-plan-<attempt>.json`, compare it to the original inspection allowing only `tree` edits, and obtain approval by file path and hash. Record the identity, signing decision, content overrides, measurements and size goal. C2 checks that hash and builds in the construction mirror only. With the approved identity exported, the unsigned invocation is:

```bash
bash "$SCRIPTS/build-baseline.sh" build --git-dir "$CONSTRUCTION" \
  --branches-file "$BRANCHES_FILE" --approved-plan "$APPROVED_PLAN" \
  --approval "$APPROVAL" --operator "$OPERATOR" --manifest "$MANIFEST"
```

`build` ignores replacement refs, re-resolves each source ref and recomputes the whole plan. Any unapproved mapping, moved tip, changed source tree or parent, missing node or invalid approved tree stops the build. New commits use the node's approved tree and only the synthetic commits of its listed parents; source IDs in trailers are provenance, not parent links.

The resulting `lean-baseline-manifest/v2` contains:

| Field | Meaning |
|---|---|
| `default_branch`, `branches`, `nodes` | As approved; each source-keyed node additionally has `commit`, its synthetic commit ID. `parents` still names **source keys**, so use `nodes[parent].commit` to compare actual Git parents. |
| `baseline.commit_count`, `baseline.ref_prefix`, `baseline.construction_refs` | Number of retained nodes, the construction namespace, and the map of local ref names to synthetic tip IDs. Only `<ref_prefix>/heads/<target>` is created for each target; an internal node is reachable from a tip. There is no extra `BASE` or root ref in v2. |
| `target_refs` | Map of `refs/heads/<target>` to synthetic tip commit, unchanged in form from v1. Aliases have distinct keys but the same OID. This map, not the entire construction mirror, defines publication. |
| Metadata | Approval reference, operator, author/committer identities, creation time, object format, Git version and signing state. |

[C3](OPERATOR-PLAYBOOK.md#c3-check-the-manifest-and-the-new-graph) checks the manifest against the approval and compares the entire reachable graph, including every direct parent and root. After a partial build inspect both refs and manifest before retrying; neither alone proves a completed build. C4 preserves old evidence and uses fresh paths and approvals for a pre-publication rebuild.

Author and committer identity come from `GIT_AUTHOR_*` and `GIT_COMMITTER_*` or Git config. Set approved values, and also set `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE` if the build must be reproducible. The new commits carry neither source authorship nor signatures.

- If a `required_signatures` rule will apply to the target branches, including one inherited from an organization or enterprise ruleset, sign with `--sign` (configured key) or `--signing-key KEY`. `publish-baseline.sh` refuses to push unsigned commits into such a rule.
- Commit-metadata rules, such as committer-email or message patterns, also apply to these commits.
- Confirm that the target host supports the object format before building.

A new graph does not remove large blobs present in any approved tree.

### 6.6 Pre-publication gates

Before cutover, a new empty target is the recovery boundary if publication must restart; keep the evidence before deleting or recreating a rehearsal target (§14). Clear these gates before publishing and record the evidence. `publish-baseline.sh` enforces the gates marked *(script)* in its preflight. The preflight is a dry run, so it cannot show whether the server will accept the push.

Publishing files under `.github/workflows/` needs workflow-write access even when Actions is disabled. A Git push using the `gh` OAuth credential over HTTPS needs the target host's `workflow` scope, not `admin:org`. Check it before the LFS upload as described in [D1](OPERATOR-PLAYBOOK.md#d1-run-the-publication-dry-run); a successful `ls-remote` checks read access only.

| Gate | Why it matters |
|---|---|
| Target identity *(script)* | Checking one repository's Actions permissions or rules does not protect a push to a different repository. |
| Target is new and empty *(script)* | A repository created with a README, license or `.gitignore` already has a commit, and an existing branch cannot take a new root commit without a force push. |
| Target is not archived *(script)* | Archived repositories are read-only. |
| GitHub Actions disabled on the target *(script)* | The first push can run workflows before secrets, environments, runners and protections exist. A workflow that references a missing environment can create it without protection rules ([managing environments](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)). |
| Inherited rules reviewed *(script)* | Active organization and enterprise rulesets that target the new repository apply to its first push and can reject it. |
| Push and file limits *(script)* | GitHub rejects a push above 2 GB and any file above 100 MiB. |
| Git LFS endpoint *(script)* | `git lfs push` uploads to whatever endpoint Git LFS resolves, and a committed `.lfsconfig` can point it at the archive or elsewhere. |
| Organization apps and webhooks reviewed | GitHub Apps installed on all repositories of the target organization, and organization webhooks, cover the new repository and receive its push events. |

How each gate is checked:

- **Target identity:** `--target-url` must match, exactly and case-sensitively, the `clone_url` or `ssh_url` the API returns for `--target-host` and `--target-repo`, or the `ssh://` form of that `ssh_url`. The script rejects redirected API identities, HTTP Git redirects, and `url.*.insteadOf` or `pushInsteadOf` settings that affect the target. Git and LFS publication use that checked repository, and a different `--target-lfs-url` is rejected. Keep URLs canonical and Git configuration stable for the whole publication window. `--no-api-checks` accepts only a target path starting with `/`, `./` or `../`, a `file:///` URL, or a Windows drive-letter or UNC path when running in Git Bash.
- **Empty target:** create the repository without initial files. A successful `git ls-remote "$TARGET_URL"` prints nothing. The script checks again immediately before pushing and aborts on a lookup failure; an error never counts as an empty target. Empty-ref leases stop the push from updating a branch created concurrently.
- **Not archived and Actions disabled:** the API must report `archived` and Actions `enabled` as `false`; an unknown value fails. Neither operator path uses `--allow-actions-enabled`. Enable Actions only under approval after §6.8 and parity (§9).
- **Rules:** the script reads the active rules for every mapped branch name from `rules/branches/<encoded-name>`, including rules inherited from organization and enterprise rulesets. Any active rule requires `--rules-reviewed`, passed only after the owner review in [A10](OPERATOR-PLAYBOOK.md#a10-review-the-rules-and-integrations). The flag lifts no rule. A `required_signatures` rule on even one name stops an unsigned build. Recheck effective policies after E3 sets the default branch.
- **Limits:** the script measures a `git pack-objects` pack reachable from the manifest tip OIDs against `--max-push-bytes` (default 2,000,000,000 bytes), and detects blobs above 100 MiB anywhere reachable. This includes every internal node without packing source history. If a check fails, obtain approval for cleaned trees that move the files to Git LFS or out of the repository, remeasure and rebuild (§6.4).
- **LFS:** the script detects `filter=lfs` in `.gitattributes` at any depth across all approved trees, and then requires `git-lfs` and a target endpoint. Even without LFS attributes it checks root `.lfsconfig` files, including at internal nodes; an endpoint or fetch filter blocks publication until reviewed (`--lfsconfig-reviewed`). Confirm that Git LFS is enabled for the target and has enough storage.
- **Apps and webhooks:** review `gh api --hostname "$TARGET_HOST" orgs/ORG/installations` and `orgs/ORG/hooks`, and record which ones will act on the new repository. They keep working while Actions is disabled.

### 6.7 Publish only approved refs

[Playbook steps D1 to D3](OPERATOR-PLAYBOOK.md#stage-d-publish-and-verify) run the preflight, which changes nothing on the target, and after publication approval repeat the same arguments with `--apply`. The publisher accepts both manifest schemas. For a hosted dry run:

```bash
bash "$SCRIPTS/publish-baseline.sh" --manifest "$MANIFEST" --git-dir "$CONSTRUCTION" \
  --source-url "$SOURCE_URL" --target-url "$TARGET_URL" \
  --target-host "$TARGET_HOST" --target-repo "$TARGET_REPO" \
  --max-push-bytes "$(jq -er '.max_push_bytes' "$INPUTS")"
```

The preflight checks the source and synthetic graph, construction refs and every mapped source ref against the manifest, then the script-enforced gates in §6.6. With API checks, the LFS endpoint is the API's HTTPS `clone_url` plus `/info/lfs`, also for an SSH Git target, and an explicit `--target-lfs-url` must match it. Only isolated local fixtures use `--no-api-checks`; with LFS a `file://` fixture target also serves as its LFS endpoint, while a plain path needs `--target-lfs-url`.

With `--apply` the script:

1. If LFS is used, streams the manifest's construction refs to `git lfs push --all … --stdin`. These refs reach the entire approved graph, including internal-node-only payloads. Both `lfs.url` and `lfs.pushurl` are pinned to the checked endpoint.
2. Rechecks every mapped source ref against its approved commit and checks again that the target advertises no refs. Any lookup failure stops publication.
3. Writes explicit `<oid>:refs/heads/<target>` refspecs into a private, temporary push-only remote configuration, not a giant command line. One `git push --atomic --no-follow-tags --force-with-lease` uses that remote; it has no fetch mapping or remote-tracking state, so the leases expect absent refs and permit creation only. There is no wildcard, mirror push, tag push or unconditional force.
4. Requires a successful `git ls-remote --refs` on the target to equal the manifest's `target_refs` exactly. A failed listing after the push reports unverified publication; inspect the target before retrying.

What publication guarantees, and where it stops:

- `--atomic` makes the Git ref update all-or-nothing: if the server rejects any branch, none of the mapped heads is created ([`git push`](https://git-scm.com/docs/git-push)). It does not cover the earlier LFS upload or any later API change. After a failed Git push the target can hold uploaded LFS objects but no refs; if the owners require a clean repository, preserve it and obtain the separate X9 deletion/recreation approval.
- A transport failure can leave the outcome unknown even when the server accepted the atomic update, so inspect the target after a nonzero exit. The script's checks lock neither host: keep source writes frozen, Actions disabled, and target access and configuration stable throughout.
- Exit status `0` from `git lfs push` does not show that every object reached the target. The proof is §10, which downloads every object from the target endpoint and runs `git lfs fsck` on every published commit.
- Neither push copies tags, other branches, `refs/replace/*`, notes or platform objects.

[Playbook step E3](OPERATOR-PLAYBOOK.md#e3-apply-the-configuration-and-set-the-default-branch) sets and verifies the explicit approved target default with owner approval. The source stays unarchived until the final gate.

### 6.8 Recreate GitHub configuration and cut over

Run `recreate-config.sh` (§8) without `--apply`, review its inventory and environment plan, then apply it with target-owner approval. Create every environment the plan marks as blocked by hand, with its protections, and rerun. Run `validate-config-parity.sh` (§9) and finish the manual checks in §7. Keep GitHub Actions disabled on the target until parity passes and environment protections are verified, then enable it. Developer remotes, CI, deployment credentials, OIDC trust, branch policies, status checks and integrations move together in one coordinated cutover. Playbook stage E has the commands.

### 6.9 Rehearse and measure

Run the local test suite (§17) on the operator machine first. Then repeat the exact steps in an isolated test organization or repository on the real source and target hosts, including a rollback rehearsal (§14 and playbook step [E12](OPERATOR-PLAYBOOK.md#e12-rehearse-the-rollback-only-in-rehearsal-mode)). Only that hosted rehearsal tests real permissions, rulesets, API versions and LFS endpoints. Save before and after clone sizes, object counts, ref inventories, script output and reports, parity output, CI results, merge tests, owner sign-offs, and command and API errors. Screenshots and a successful push do not count as acceptance evidence.

## 7. GitHub configuration and metadata

A Git push carries refs and objects only. GitHub settings and product data each need their own treatment. When source and target are in different enterprises or on different hosts (for example two GHE.com subdomains), user accounts, teams, apps, runners and cloud trust are separate, and none of them carries over.

| Area | Treatment |
|---|---|
| Identity, visibility, description, homepage, topics | The target owner decides name and visibility; `recreate-config.sh` copies the rest (§8). |
| Default branch | Set it to `branches.default` after publication; read it back before treating any source/target difference as intentional. |
| Branch protection and rulesets | Recreate them from reviewed policy; check the target refs and bypass actors. |
| Permissions, teams, outside collaborators | Grant least privilege on the target. |
| `CODEOWNERS`, `.github/`, workflows | Include only approved files in the baseline trees; review owners and workflow references. |
| Actions settings and workflow permissions | Keep Actions disabled until §6.8 finishes, then recreate and review them. |
| Environments and protection rules | Recreate missing environments with `recreate-config.sh`; create blocked ones by hand. |
| Secrets and variables | Recreate approved variables; re-enter secrets through a secure, owner-approved channel. |
| OIDC and cloud trust | Update every cloud trust policy that names the source. |
| Webhooks, GitHub Apps, OAuth apps, deploy keys | Re-register and reauthorize them. |
| Git LFS | Publish only approved LFS objects; check storage, quota and transfer. |
| Dependabot, secret scanning, code scanning, push protection | Configure them for the target's eligibility and policy; scan after cutover. |
| Issues, PRs, discussions, projects, releases, milestones | Keep them in the archive, cross-link them, or recreate them by product decision. |
| Wiki, Pages, packages, artifacts, deployments | Inventory each one and decide separately. |
| Audit logs and integrations | Keep audit data under the source's retention process; reauthorize integrations. |
| Archival state | Keep the source active until acceptance, then archive it if intended. |

Notes by area:

- **Identity:** GHE.com has no public repositories. `recreate-config.sh` copies the description, homepage, topics and a fixed list of merge and feature settings. It never copies name, visibility, default branch or archived state.
- **Default branch:** [playbook step E3](OPERATOR-PLAYBOOK.md#e3-apply-the-configuration-and-set-the-default-branch) sets it and reads it back, and §9 compares it with the source.
- **Rulesets:** rulesets and classic branch protection can layer ([rulesets](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)). Active organization and enterprise rulesets that target the new repository apply to its first push, the baseline publication (§6.6). IDs, actor IDs and enterprise or organization scope can differ. `recreate-config.sh` reports repository and inherited ruleset counts; nothing compares rulesets automatically.
- **Permissions:** Git history carries no team membership or organization policy. Recheck team grants and inherited organization access. GHE.com supports only Enterprise Managed Users, whose usernames carry a hidden enterprise-specific shortcode suffix ([username considerations](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/iam-configuration-reference/username-considerations-for-external-authentication)), so across enterprises, map each user and team.
- **`CODEOWNERS` and workflows:** the file migrates as Git content, but its users and teams must exist in the target enterprise, and its enforcement needs a separate check. Review action pinning, permissions, reusable-workflow references and environment names. Reusable workflows and actions referenced as `OWNER/REPO` must be reachable from the target enterprise. GHE.com has no GitHub Marketplace, and actions that hard-code `api.github.com` or need GitHub.com resources may not work ([GHE.com feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency)).
- **Actions:** check allowed actions, fork PR policy, workflow permissions, runner groups and self-hosted runners, required workflows, retention and concurrency. Some of these are set above the repository, and they do not share one endpoint.
- **Environments:** environment names are case-insensitive ([managing environments](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)). `recreate-config.sh` never writes an existing target environment. For a new one it copies the wait timer, typed branch and tag deployment policies and environment variables, and it blocks the cases listed in §8, such as required reviewers and custom deployment protection rules. Reviewers, custom protection rule apps and environment secrets are manual.
- **Secrets and variables:** the [Actions secrets API](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/secrets) returns secret metadata and never values, so matching names say nothing about matching values. Organization variables and secrets reach a repository only through the organization's repository-access policy, which must include the new repository. Dependabot and Codespaces secrets use separate APIs that the scripts do not cover.
- **OIDC:** cloud providers trust an issuer and a subject (`sub`) claim. The default subject names the repository, and repositories created after July 15, 2026 use an immutable default format with owner and repository IDs (`repo:OWNER@OWNER-ID/REPO@REPO-ID:ref:refs/heads/BRANCH`), so the new repository's subject differs from the source's even with the same name. On GHE.com the issuer is `https://token.actions.SUBDOMAIN.ghe.com`, so a policy for one subdomain does not trust another ([OIDC reference](https://docs.github.com/en/enterprise-cloud@latest/actions/reference/security/oidc)). Test a token from the target before cutover.
- **Webhooks and apps:** this guide does not migrate their secrets or private keys. Reissue credentials and verify event scope, permissions, callback URLs and key ownership. Organization-wide app installations and organization webhooks cover the new repository and receive its push events (§6.6). Apps are registered per enterprise or host; reinstall them on the target.
- **Git LFS:** Git stores only the pointer files; the payloads move through the LFS endpoint. `publish-baseline.sh` uploads only the objects the baseline commits reference, and `verify-lean-repo.sh` checks that every one downloads from the target (§10). Check `.gitattributes`, `.lfsconfig`, archival policy and the new repository's quota.
- **Security products:** availability and default behavior depend on visibility, organization policy, plan and host. Compare the settings themselves; matching scan results do not show matching settings.
- **Issues and pull requests:** branch pushes do not reproduce GitHub platform records. PR refs can be service-managed and read-only. If you recreate records, keep a list of old-to-new links.
- **Wiki, Pages, packages:** separate repositories, domains, package registries, secrets and retention policies may apply. Git history does not show whether they transferred.
- **Audit logs:** availability and retention depend on plan and enterprise policy.
- **Archival:** archived repositories are read-only. Confirm that the target is active and correct before archiving the source.

**Manual configuration checklist.** Before go or no-go, give each applicable row an owner, evidence and a disposition. Compare ruleset JSON and policy semantics, bypass actors, branch patterns, required checks, signed-commit requirements, deployment gates, team grants, organization Actions policies, runner access, webhooks, deploy keys, apps, OIDC trust, Dependabot and security settings, LFS, Pages, packages, issue and PR links, and secrets. Record the results under the ten manual categories that `validate-config-parity.sh` requires (§9), each with one status: `verified`, `approved-difference`, `not-applicable` or `remediation-pending`. An unchecked row stays open, and a missing category or a `remediation-pending` status fails the validator.

## 8. Configuration recreation automation

[`scripts/recreate-config.sh`](scripts/recreate-config.sh) inventories the source configuration and recreates a bounded subset on the target: repository settings, topics, repository Actions variables, and missing environments with their wait timers, deployment branch and tag policies, and environment variables. For manual handling it reports secret names, the organization variable and secret names visible to the source, the webhook count, and repository and inherited ruleset counts. It never reads secret values, and it does not copy webhooks, deploy keys, rulesets, reviewers, team grants, OIDC trust or organization settings. [Playbook steps E1 to E3](OPERATOR-PLAYBOOK.md#stage-e-configure-accept-and-cut-over) have the commands.

### Prerequisites and permissions

- Bash 3.2 or later (the macOS system Bash works), GitHub CLI, and `jq` 1.6 or later.
- `gh auth status --hostname HOST` must succeed for both hosts; the script checks each one. Hosts default to `$GH_HOST`, then `github.com`; for GHE.com pass `SUBDOMAIN.ghe.com`.
- Source: read access to repository metadata, topics, Actions variables, secret metadata, environments (with their variables, secret metadata, deployment branch policies and custom deployment protection rules), webhooks and rulesets. The organization variable and secret lists come from repository endpoints that need collaborator access to the source ([variables API](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/variables), [secrets API](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/secrets)).
- Target: repository administration for settings, topics, variables and environments.
- API version: `SOURCE_GH_API_VERSION` and `TARGET_GH_API_VERSION`, else `GH_API_VERSION`, else `2026-03-10`. Set a version each host supports; GHES releases support older versions ([API versions](https://docs.github.com/en/enterprise-cloud@latest/rest/about-the-rest-api/api-versions)).

### What it changes

| Item | Behavior with `--apply` |
|---|---|
| Repository settings | One PATCH with the source values of 17 fields (listed below). |
| Topics | One PUT that replaces the target list with the source list. |
| Repository Actions variables | Creates each source variable, or updates the target variable with the same name, ignoring case. Keeps extra target variables. |
| Environments | Follows the environment plan below. |

- **Settings:** `description`, `homepage`, `has_issues`, `has_projects`, `has_wiki`, `has_discussions`, `allow_merge_commit`, `allow_squash_merge`, `allow_rebase_merge`, `allow_auto_merge`, `delete_branch_on_merge`, `allow_update_branch`, `web_commit_signoff_required`, `squash_merge_commit_title`, `squash_merge_commit_message`, `merge_commit_title` and `merge_commit_message`. A `null` description or homepage is sent as `""`, which clears a stale target value. Any other field that is `null`, and any field missing from the source response, is listed under `unknown_settings` and not sent. With nothing left to send, the PATCH is skipped.
- **Environments:** a `create` environment gets one PUT with its wait timer and deployment branch policy, one POST per typed branch or tag pattern (the script checks that each response echoes the name and type), and one POST per environment variable.

The script deletes no repository, variable or environment; only the topics list is replaced. The inventory shows a plan action for every source environment, and the first matching row applies:

| Action | When | Effect |
|---|---|---|
| `preserve-existing-no-write` | A target environment has the same name, ignoring ASCII case. | No request is sent for it, so target reviewers and protections stay as they are. |
| `blocked-non-ascii-name` | No match, and the name contains non-ASCII characters. | Blocks `--apply`. The script lowercases ASCII only, so it cannot rule out a case variant on GitHub. |
| `blocked-unsupported-protection` | The source has a protection rule other than `wait_timer` or `branch_policy`, for example `required_reviewers`. | Blocks `--apply`. |
| `blocked-custom-rules-unknown` | The custom deployment protection rules endpoint is unreadable, or its `total_count` does not match the returned list. | Blocks `--apply`. |
| `blocked-custom-protection-rules` | The source has custom deployment protection rules (GitHub App gates). | Blocks `--apply`. |
| `create` | None of the above. | Created as described. |

### Behavior

- **Dry run:** the default. It prints the inventory JSON with values omitted, warns unless the target reports Actions as disabled, lists blocked environments and exits `0` without writing. Read the plan as well as the exit code, because blocked environments still exit `0`.
- **Unreadable data:** organization variable and secret names, environment secret names, the webhook count and the ruleset counts show `"unavailable"` when their read fails, and an unreadable target Actions setting shows `unknown`. An unreadable custom-rules response blocks its environment (table above). Any other failed read exits `1`.
- **Refusals:** before the inventory, the script exits `1` when the target is archived, its archived state is unknown, or it resolves to the same repository as the source. It identifies repositories by host and path from `html_url`, so the check works across hosts.
- **Apply:** `--apply` prints the same inventory, then asks for the exact confirmation `SOURCE_HOST/OWNER/REPO -> TARGET_HOST/OWNER/REPO`, lowercase, as printed. It reads one line; a mismatch exits `1` with no changes. It then re-reads the target environments and exits `1` with `blocked environments; no changes made` if any environment is blocked. Create blocked environments in the target by hand, with their protections, and rerun; the script then preserves them.
- **Partial runs:** requests are not transactional, and earlier settings or variable writes may already have succeeded when a later step fails. Before each environment PUT the script re-reads the target environments and skips any that appeared meanwhile. A failed lookup or malformed response aborts before that PUT and never counts as "environment absent". The PUT is an upsert, so prevent concurrent environment changes during the apply window. If a run stops after an environment PUT, the next run preserves that partly configured environment; reconcile it by hand and keep deployments disabled until §9 passes.
- **Pagination:** repository, environment and organization variable lists use `per_page=30`, the API maximum; other lists use `per_page=100`.
- **Values:** variable values are read only to copy them and are never printed or logged.

Exit codes: `0` dry run or successful apply; `1` API or runtime failure, refused target, confirmation mismatch or blocked plan; `2` invalid arguments, missing `gh` or `jq`, or failed authentication. A successful run covers only the subset above; the rest of §7 stays manual.

## 9. Configuration parity validation

[`scripts/validate-config-parity.sh`](scripts/validate-config-parity.sh) compares a declared set of configuration items between source and target, requires written evidence for every item it cannot read and for ten manual categories, and writes a JSON report. It writes nothing else. Prerequisites, hosts and API versions are as in §8, with read access only.

| Compared item | Notes |
|---|---|
| `repository.<setting>` | The 17 settings copied in §8, plus `visibility`, `default_branch` and `archived`. |
| `topics` | Sorted lists. |
| `actions.variables.names`, `actions.variables.value.<NAME>` | Values are compared in memory and never written to the output or report. |
| `actions.secrets.names-only` | Names only; the API never returns values. |
| `actions.organization_variables.names`, `actions.organization_secrets.names` | Organization variables and secrets the repository can use. |
| `actions.environments.<name>.*` | One set per environment, keyed by the name in ASCII lowercase. |

- **Environment fields:** `presence`, `name`, `wait_timer`, `deployment_branch_policy`, `deployment_branch_patterns`, `protection_rule_types`, `prevent_self_review`, `custom_protection_rules`, `variables.names`, `variables.value.<NAME>` and `secrets.names`. An environment that exists on one side only is compared for `presence` alone.
- **Values:** variable values are compared only for names present on both sides; a name on one side only shows up as a `variables.names` difference.
- **Unknown items:** an item is `unknown` when either side lacks it, because a field is missing or malformed in an API response or an optional read failed. The optional reads are organization variables and secrets, deployment branch policies, custom protection rules, environment variables and environment secrets. An unknown never counts as a match and affects only its own item.
- **Core reads:** a failed read of the repository, topics, variables, secrets, the environment list or an environment's details stops the script with exit `2`.

Create a UTF-8 JSON exceptions file, reviewed by the accountable owners, from the [manual-evidence template](../.github/skills/clean-cut-migration/templates/config-exceptions.json). Keep secret and variable values out of it. Example with placeholder values:

```json
{
  "intentional_differences": {
    "actions.variables.value.DEPLOY_URL": {"reason": "Target deploys to the new regional endpoint.", "approver": "app-owner", "reference": "CHG-1234", "date": "2026-11-12"}
  },
  "unknown_evidence": {
    "actions.organization_secrets.names": {"status": "verified", "owner": "org-admin", "evidence": "Compared selected-repository access for every required organization secret.", "reference": "CHG-1235", "date": "2026-11-12"}
  },
  "manual_checks": {
    "secret_values": {"status": "verified", "owner": "security-owner", "evidence": "Re-entered and tested each required secret.", "reference": "CHG-1236", "date": "2026-11-12"},
    "environment_protection_and_tag_policies": {"status": "verified", "owner": "release-owner", "evidence": "Reviewers, custom protection rules, and tag policies compared.", "reference": "CHG-1237", "date": "2026-11-12"},
    "branch_protection_and_rulesets": {"status": "verified", "owner": "platform-owner", "evidence": "Exported rulesets compared, including inherited ones and bypass actors.", "reference": "CHG-1238", "date": "2026-11-12"},
    "permissions_and_teams": {"status": "verified", "owner": "repo-owner", "evidence": "Team and user grants mapped to target accounts.", "reference": "CHG-1239", "date": "2026-11-12"},
    "webhooks_apps_and_deploy_keys": {"status": "verified", "owner": "integration-owner", "evidence": "Credentials reissued; delivery tests passed.", "reference": "CHG-1240", "date": "2026-11-12"},
    "workflows_and_runners": {"status": "verified", "owner": "ci-owner", "evidence": "Actions policy, runner access, and required workflows checked.", "reference": "CHG-1241", "date": "2026-11-12"},
    "lfs_security_and_metadata": {"status": "verified", "owner": "repo-owner", "evidence": "LFS quota, security products, and issue/PR disposition checked.", "reference": "CHG-1242", "date": "2026-11-12"},
    "oidc_and_cloud_trust": {"status": "verified", "owner": "cloud-owner", "evidence": "Trust policies updated to the target issuer and subject; test token accepted.", "reference": "CHG-1243", "date": "2026-11-12"},
    "dependabot_and_codespaces_secrets": {"status": "not-applicable", "owner": "security-owner", "evidence": "Source has no Dependabot or Codespaces secrets.", "reference": "CHG-1244", "date": "2026-11-12"},
    "organization_secret_and_variable_access": {"status": "verified", "owner": "org-admin", "evidence": "Target organization grants the new repository access to required secrets and variables.", "reference": "CHG-1245", "date": "2026-11-12"}
  }
}
```

Rules:

- `intentional_differences` entries need `reason`, `approver`, `reference` and `date`. Each key covers exactly one item; for a differing variable value use `actions.variables.value.<NAME>`. An entry applies only to an item that both sides report and that differs.
- `unknown_evidence` and `manual_checks` entries need `status`, `owner`, `evidence`, `reference` and `date`. `status` is `verified`, `approved-difference`, `not-applicable` or `remediation-pending`.
- Every text field must be a non-empty string, and `date` must have the form `YYYY-MM-DD`. Only the form is checked.
- `manual_checks` must be an object, or the file is invalid. Each of the ten categories missing from it is listed under `missing_manual_categories` and fails the run with exit `1`. A `remediation-pending` status in `unknown_evidence` or `manual_checks` also fails the run; any other status resolves the item.
- The script validates the file before any API call. An invalid file exits `2`; this includes the older string-only format and the untouched template, whose fields are blank.

| Manual category | Covers |
|---|---|
| `secret_values` | Repository and environment secret values re-entered and tested. |
| `environment_protection_and_tag_policies` | Environment reviewers, custom protection rules and tag rules. |
| `branch_protection_and_rulesets` | Branch protection and repository, organization and enterprise rulesets, including bypass actors. |
| `permissions_and_teams` | Team and user grants, outside collaborators and cross-enterprise identity mapping. |
| `webhooks_apps_and_deploy_keys` | Webhooks and their secrets, GitHub Apps, OAuth apps and deploy keys. |
| `workflows_and_runners` | Actions policies, workflow permissions, runner groups and required workflows. |
| `lfs_security_and_metadata` | LFS quota and policy, security products, and the disposition of issues, PRs, releases, packages and Pages. |
| `oidc_and_cloud_trust` | Cloud trust policies for the target issuer and subject claims. |
| `dependabot_and_codespaces_secrets` | Secrets stored outside Actions. |
| `organization_secret_and_variable_access` | Organization secret and variable repository-access policies that include the target. |

Run:

```bash
"$SCRIPTS/validate-config-parity.sh" --source "$SOURCE_REPO" --target "$TARGET_REPO" \
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST" \
  --exceptions approved-differences.json --report parity-report.json
```

Output with the example file above, from a run against the mock `gh` used by the tests (§17), where only the `DEPLOY_URL` value differs and organization secrets are unreadable:

```text
Configuration parity: source-sub.ghe.com/old-org/large-repo -> target-sub.ghe.com/new-org/lean-repo
Matches: 24
Differences:
Intentional differences: actions.variables.value.DEPLOY_URL
Unknown without evidence:
Missing manual categories:
Remediation pending:
Unused exceptions:
Report: parity-report.json
```

The report, `parity-report.json` by default, is replaced on every run, so give each attempt its own name. It has `source`, `target`, `generated_at_utc`, `matches`, `differences`, `intentional_differences`, `unknown_unresolved`, `unknown_with_evidence`, `manual_checks`, `missing_manual_categories`, `remediation_pending`, `unused_exceptions`, `not_compared` and `exit_code`.

- `differences` shows the source and target values, except for variable values.
- `unused_exceptions` lists, under `intentional_differences` and `unknown_evidence`, exception keys that matched nothing, usually a typo or an outdated entry.
- `not_compared` names what the script cannot check.

Exit codes: `0` when every compared item matches or is approved, every unknown has evidence, and every manual category is recorded with no pending remediation; `1` otherwise; `2` for a usage error, an invalid exceptions file, source and target resolving to the same repository, or a failed core read. Exit `0` covers only the compared items and the recorded evidence. Attach the report and the owner approval to the migration evidence.

## 10. Migration validation

For each check, journal the command and output, the expected result, the operator, the time and any corrective action. Archive the source only after every check passes.

### 10.1 Automated graph, object and LFS verification

Take a fresh mirror **before developer writes** and run [`scripts/verify-lean-repo.sh`](scripts/verify-lean-repo.sh). It reads the mirror and the original v1 or v2 manifest and writes to no remote. For the API-confirmed HTTPS clone URL ending in `.git`, [D4](OPERATOR-PLAYBOOK.md#d4-verify-a-fresh-mirror) uses:

```bash
git clone --mirror "$TARGET_URL" "$VERIFY_MIRROR"
bash "$SCRIPTS/verify-lean-repo.sh" --manifest "$MANIFEST" --repo "$VERIFY_MIRROR" \
  --source-commits "$RUN_DIR/source-original-commit-oids.txt" \
  --lfs-url "${TARGET_URL%/}/info/lfs" --archive-reference "$SOURCE_URL" --report "$VERIFY_REPORT"
```

Exit codes and report:

- `0` pass; `1` at least one `FAIL`; `3` no failure but at least one `REVIEW` item, each of which needs an owner disposition.
- `2` usage error or unreadable input: for example a missing required argument, unreadable or unsupported manifest, unreadable `--source-commits` file, existing report, missing `jq`, invalid repository, or empty `--archive-reference`.
- Any other code comes from an unexpected command failure, for example a malformed root `.lfsconfig`. The script then prints no `RESULT` line and writes no report.
- `--report FILE` writes the results as JSON (schema `lean-verify-report/v1`).

| Check | Class | Expected result |
|---|---|---|
| `object-format`, `not-shallow` | Fail | The mirror uses the manifest's object format and has complete history. |
| `ref-set` | Fail | The mirror's refs equal the manifest's `target_refs` exactly. |
| `graph` | Fail | Every reachable synthetic commit matches the manifest, including tree and complete list of direct parents. Count, roots, aliases and graph shape follow from the exact graph and ref set. |
| `source-commits`, `source-overlap` | Fail | No source commit is in the target. |
| `blob-size` | Fail | No blob is larger than 100 MiB. |
| `lfs-detect`, `lfs` | Fail | The script can tell whether the baseline uses LFS and has what it needs to check it. |
| `lfs-fetch`, `lfs-fsck.<commit>` | Fail | Every LFS object downloads from `--lfs-url`, and `git lfs fsck` passes for every commit. |
| `lfsconfig.<commit>` | Review | A root `.lfsconfig` in any reachable commit sets no risky endpoint or fetch filter. |
| `submodules.<commit>` | Review | The retained snapshot has neither gitlinks nor submodule URLs, or the owner has reviewed its pinned modules. |
| `archive-reference.<text>` | Review | The text appears in no retained snapshot, including non-tip merge bases. |

- **Refs:** `ref-set` fails on any extra or missing branch, tag, note or `refs/replace/*` ref, and lists them.
- **Graph:** compare the commits reachable from the manifest tips with the source-keyed nodes projected to synthetic `commit`, `tree` and synthetic parent IDs. A missing, extra or wrongly parented node fails. Check the actual parent lists, including empty ones, not a global single-root or single-merge-base condition.
- **Source commits:** `source-commits` checks that every retained source node (tips and recursively retained bases) is absent from the mirror's object store. `source-overlap` compares every target commit with the `--source-commits` file; without that file it is a `REVIEW` item.
- **Blob size:** the limit is 104,857,600 bytes, GitHub's 100 MiB file limit. The detail also counts blobs above 50 MiB, GitHub's warning size; rank them as in §6.2.
- **LFS:** the script looks for `filter=lfs` in every `.gitattributes` file of every target commit, and `lfs-detect` fails if that search errors. With no match, `lfs` passes. With a match, `lfs` fails when `git-lfs` is missing, `--lfs-url` is missing or the temporary clone fails; otherwise `lfs-fetch` and one `lfs-fsck.<commit>` per commit report the result.
- **`.lfsconfig`:** checked at all reachable commits when a root `.lfsconfig` exists. These keys, matched case-insensitively, need review: `lfs.url`, `lfs.pushurl`, `lfs.fetchinclude`, `lfs.fetchexclude`, and a remote's `lfsurl` or `lfspushurl`. Other keys pass.
- **Submodules:** each retained snapshot is checked for gitlinks and `submodule.*.url` entries in `.gitmodules`, even if none of the mapped tips contains them. Relative URLs resolve against the new repository's URL. Pass `--submodules-reviewed` only after verifying the pinned commits and nested modules without archive credentials for every affected snapshot.
- **Archive reference:** a literal, case-sensitive `git grep` of text files at every retained snapshot, listing up to 20 files per snapshot. Typical values are the canonical archive URL and, when the names differ, its `OWNER/REPO`. A `git grep` error is a `FAIL` named `archive-reference`. An internal-node-only hit still requires an owner disposition.

Why the LFS checks are built this way:

- `git lfs fsck` checks `HEAD` unless it is given a commit or range, so a `HEAD`-only check can miss objects found only on another branch or internal node. The script runs it for every published commit.
- A committed `.lfsconfig` overrides the endpoint derived from the remote, so a fetch could succeed against the archive. The script sets `lfs.url` and `remote.origin.lfsurl` to `--lfs-url` in Git config, which takes precedence ([git-lfs-config](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc)). It also clears the LFS fetch filters and uses an empty, isolated `lfs.storage` directory, so a shared cache cannot hide missing target objects.
- All of this happens in a temporary clone that is removed on exit, and the mirror is left unchanged.

Pass the backup's `source-original-commit-oids.txt` (§6.1) to `--source-commits`, because the backup never has construction refs. A list generated in the construction mirror must exclude them (`git rev-list --exclude='refs/migration/*' --all` for the default `--ref-prefix`); otherwise it contains the new commits and the overlap check fails. The check matches whole lines, so the file needs full commit IDs, one per line, as `git rev-list` writes them. With abbreviated IDs or an empty file nothing matches and the check passes, so compare the count in the `source-overlap` line with the backup's commit count. Shared tree and blob IDs are expected when they are in the approved baseline snapshots.

### 10.2 Functional and manual checks

| Check | Pass when | If it fails |
|---|---|---|
| Approved content changes | Only approved content changes, none hidden as cleanup. | Rebuild from the approved source tree, or get approval for the change. |
| Merge and diff behavior | Diffs and representative merges use the expected base set and give the expected changes and conflicts; unrelated lines remain unrelated. | Compare the approved parent lists and trees with the source, then review workflow assumptions. |
| Largest blobs and size | Size drops materially under the same measurement method, and every remaining large blob is approved and current. | Find the source path or current baseline blob; revise the scope or content, or accept and document the size. |
| Normal clone | Only the lean target remote and a compact history; no archive remote, archive configuration or old commit graph. | Remove the accidental configuration or refs and find how historical objects got in. |
| Clone, fetch, pull and push | Every intended developer operation works under the target's access and rules. | Correct authentication, default branch, rules, permissions and remote configuration, then rerun. |
| Build, tests and CI | Required checks pass with the target's secrets, environments, runners, permissions and OIDC trust. | Fix the target configuration or workflow references. Waive a required check only with owner approval. |
| Configuration parity | `validate-config-parity.sh` exits `0`. | Recreate the item, approve an intentional difference, or record owner, action and evidence before go or no-go. |
| Historical investigation isolation | Archive history is investigable locally, and no archive remote can push. | Remove the unsafe push remote or configuration, refetch a clean clone and review the developer procedure. |
| Detach archive | The lean repository and every nested submodule's pinned commit work without archive access. | Fix inaccessible pinned commits, relative or absolute URLs, or other hidden dependencies before release. |
| Repository size | The reduction meets the owners' pre-approved numeric target. | Reassess retained trees, refs, LFS or the size target. Do not claim physical deletion on the remote. |

How to run each check:

- **Approved content changes:** for each tree override in the manifest, review `git diff --stat <source-tree> <baseline-tree>` together with the owner approval.
- **Merge and diff behavior:** exercise representative integration pairs as below, against the frozen plan. For one mapped target, test normal feature-branch development instead.
- **Largest blobs and size:** run the §6.2 ranking, `git count-objects -vH` and `git-sizer` on the source backup and on the fresh target mirror.
- **Normal clone:** clone the target into a clean directory with no source remote, then inspect `git remote -v`, `git count-objects -vH`, refs and logs.
- **Clone, fetch, pull and push:** on a disposable target clone, test a fresh clone, fetch, pull, branch, and a push to a temporary permitted branch; delete that branch through the approved process.
- **Build, tests and CI:** run a representative local build and tests. After enabling Actions, run the target's required workflows and deployment validation.
- **Configuration parity:** run §9 and complete the §7 manual checklist.
- **Historical investigation isolation:** follow §11 in a disposable clone, and check that `refs/replace/*` stay local and the target refs are unchanged.
- **Detach archive:** resolve every `REVIEW` item from §10.1. Without archive credentials, clone, build, fetch LFS and run the tests for every mapped branch. [E8](OPERATOR-PLAYBOOK.md#e8-complete-final-acceptance) checks each checkout and recursively initializes and lists its pinned submodules. Check the resulting commits against the approved gitlinks.
- **Repository size:** measure before and after with the same tool and method, and keep the report with its caveats about server-side storage the client cannot see.

For a selected pair, set `CLONE` to a clean disposable E8 clone and `LEFT`/`RIGHT` to the approved target names. Inspect the base **set** before attempting any merge:

```bash
left="refs/remotes/origin/${LEFT:?set left target}"
right="refs/remotes/origin/${RIGHT:?set right target}"
git -C "$CLONE" show-ref --verify "$left"
git -C "$CLONE" show-ref --verify "$right"
if bases=$(git -C "$CLONE" merge-base --all "$left" "$right"); then
  while IFS= read -r base; do
    printf 'best base: %s\n' "$base"
    git -C "$CLONE" diff --stat "$base" "$left" --
    git -C "$CLONE" diff --stat "$base" "$right" --
  done <<< "$bases"
else
  rc=$?; [[ $rc == 1 && -z $bases ]] || exit "$rc"
  printf 'No common ancestor; compare with the approved plan. Do not merge.\n'
fi
```

Compare these IDs with the synthetic counterparts of the source pair's best bases. For aliases expect equal tips; for an ancestor pair expect that ancestor; for unrelated roots expect exit `1` with empty output. A bridge does not change the result for its unrelated parents. For one best base, test both directions of three-dot diff. For multiple best bases, inspect each explicit base-to-tip diff rather than relying on a three-dot diff to choose one. For related lines that owners actually merge, test the normal merge strategy locally on a throwaway branch and inspect its changes and conflicts. Never push this test or add `--allow-unrelated-histories` to satisfy it.

For example, after checking the base set above, in a clean disposable E8 clone with a configured test identity, simulate a related pair locally. A detached checkout makes accidental changes to named branches less likely. Capture conflicts rather than treating a failed merge as a pass:

```bash
[[ -n "$bases" && -z $(git -C "$CLONE" status --porcelain) ]]
git -C "$CLONE" checkout --detach "$left"
if git -C "$CLONE" merge --no-ff --no-commit "$right"; then
  git -C "$CLONE" diff --cached --stat
else
  rc=$?
  conflicts=$(git -C "$CLONE" diff --name-only --diff-filter=U)
  [[ $rc == 1 && -n "$conflicts" ]] || exit "$rc"
  printf 'Resolve against the expected conflict set:\n%s\n' "$conflicts"
fi
# Inspect/journal the changes or conflicts before discarding this local simulation.
if git -C "$CLONE" rev-parse --verify -q MERGE_HEAD >/dev/null; then git -C "$CLONE" merge --abort; fi
```

These checks see only published, ref-reachable content. GitHub can keep service-managed refs or unreachable storage outside that view, so they cannot show that every internal object has been purged.

## 11. Historical investigation workflow

Historical investigation is optional and happens only in a disposable local clone. Give the investigator dedicated read-only credentials for both repositories, and never add the archive remote to a production runner or deployment clone. The push URLs and pre-push hook below catch mistakes, but anyone who can edit local configuration or skip hooks can get around them; read-only credentials are the real permission boundary.

In the commands, `LEAN_URL` is the target, `ARCHIVE_URL` the archived source, and `BRANCHES_FILE` and `MANIFEST` are absolute paths to the run's approved evidence. Choose a mapped name (the example uses the default):

```bash
TARGET_BRANCH=$(jq -er '.default' "$BRANCHES_FILE")
SOURCE_REF=$(jq -er --arg b "$TARGET_BRANCH" '.mappings[] | select(.target==$b) | .source_ref' "$BRANCHES_FILE")
git clone "$LEAN_URL" lean-investigation
cd lean-investigation
git config --local push.default nothing
git config --local remote.origin.pushurl disabled://push-disabled
HOOKS="$(git rev-parse --absolute-git-dir)/hooks"
git config --local core.hooksPath "$HOOKS"
LEAN_REFS_BEFORE=$(git ls-remote --refs "$LEAN_URL" | sort)
test -z "$(git for-each-ref --format='%(refname)' refs/archive/ refs/replace/)" || {
  printf 'Disposable clone unexpectedly already has archive/replace refs; stop.\n' >&2
  exit 1
}
cat >"$HOOKS/pre-push" <<'HOOK'
#!/bin/sh
printf 'Push disabled in historical investigation clone.\n' >&2
exit 1
HOOK
chmod 700 "$HOOKS/pre-push"
git remote add archive "$ARCHIVE_URL"
git config --local remote.archive.pushurl disabled://push-disabled
git fetch --no-tags archive \
  '+refs/heads/*:refs/archive/heads/*' \
  '+refs/tags/*:refs/archive/tags/*'
```

- **Credentials:** configure Git's credential helper to return only read-only credentials for these repositories. An archive on another host needs its own read-only credential.
- **Push guards:** the `disabled://` push URLs make pushes to either remote fail, and the hook stops a push to any URL. The hooks path is set to the clone's own `.git/hooks`, which overrides a global `core.hooksPath` for this clone without writing into the shared directory.
- **Archive objects:** fetching into `refs/archive/*` copies archive objects into this clone. To inspect a commit that no branch or tag reaches, fetch only that approved ref, if the host serves it.
- **Git LFS:** the lean remote holds only baseline LFS objects ([`remote.lfsdefault`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc)). Before checking out older content that uses LFS, fetch its objects from the reviewed archive endpoint, for example `git lfs fetch archive "refs/archive/${SOURCE_REF#refs/}"`.

To read old history from the lean graph, map a new baseline commit to its documented source commit. Do this only when the two trees are known to match:

```bash
NEW_BASELINE=$(jq -er --arg b "$TARGET_BRANCH" '.target_refs["refs/heads/" + $b]' "$MANIFEST")
OLD_SOURCE=$(jq -er --arg b "$TARGET_BRANCH" '
  if .schema == "lean-baseline-manifest/v2" then .branches[] | select(.target==$b) | .source_commit
  else (.source.main,.source.maintenance) | select(.branch==$b) | .commit end' "$MANIFEST")
[[ $(git rev-parse "$NEW_BASELINE^{tree}") == "$(git rev-parse "$OLD_SOURCE^{tree}")" ]]
git replace "$NEW_BASELINE" "$OLD_SOURCE"
(unset GIT_NO_REPLACE_OBJECTS; git log --graph --oneline "refs/remotes/origin/$TARGET_BRANCH")
(unset GIT_NO_REPLACE_OBJECTS; git blame "$NEW_BASELINE" -- "${FILE_TO_BLAME:?set path in snapshot}")
```

The mapping is a local viewing aid for one commit; it does not map every rewritten commit, archive anything or merge histories. Git uses replacements in every command except those that traverse reachability (prune, pack transfer and fsck) ([`git replace`](https://git-scm.com/docs/git-replace)), so `git log`, `git blame` and `git rev-list` show the archive history. Set `GIT_NO_REPLACE_OBJECTS=1` to see the lean graph.

When you finish, delete only the replacement ref this procedure created and the `refs/archive/*` namespace, and confirm the lean refs did not change:

```bash
git update-ref -d "refs/replace/$NEW_BASELINE"
test -z "$(git for-each-ref --format='%(refname)' refs/replace/)"
git for-each-ref --format='%(refname)' refs/archive/ |
  while IFS= read -r ref; do git update-ref -d "$ref"; done
test -z "$(git for-each-ref --format='%(refname)' refs/archive/)"
git remote remove archive
LEAN_REFS_AFTER=$(git ls-remote --refs "$LEAN_URL" | sort)
test "$LEAN_REFS_BEFORE" = "$LEAN_REFS_AFTER"
git for-each-ref --format='%(refname)' refs/archive/ refs/replace/
```

The last command prints nothing, and every `test` succeeds. Removing the `archive` remote also removes its remote-tracking refs and push URL; `origin` stays push-disabled. Discard the clone rather than reusing it for development, and reclone instead of running aggressive cleanup if the historical objects must go. Check that a separate clean clone builds and tests without archive access.

To bring an old fix forward, port it with a reviewed patch or cherry-pick and check the resulting history. Merging an old source branch into the target reintroduces the old graph.

## 12. Governance and anti-bloat controls

No single control keeps a repository lean, so layer them.

| Control | Addresses | Type | Enforced in |
|---|---|---|---|
| Keep generated outputs, dependencies, logs, datasets, archives, caches and build artifacts out of Git; store them in artifact or object storage with retention. | Large, high-churn blobs and credentials in history. | Preventive | Development standards, CI artifact store, package or data platform. |
| Use Git LFS only for large binaries that must be versioned, with an owner, quota, retention, backup and cleanup plan. | Large binary revisions duplicated in Git packs. | Preventive | `.gitattributes`, Git LFS client, billing and monitoring. |
| Maintain `.gitignore` files for each language and tool, and review exceptions. | Accidental commits of local or build output. | Preventive | Repository root and developer tooling. |
| Require pull requests and reviews, plus signed commits and status checks where appropriate, and restrict bypass. | Unreviewed policy changes and large-file additions. | Preventive | Rulesets or branch protection, team policy. |
| Use push rulesets to restrict paths, path lengths, extensions and file sizes where supported; scope and test them. | Large or prohibited files in any push. | Preventive | GitHub push rulesets. |
| Add pre-commit and pre-push checks for generated files and size thresholds. | Bloat introduced before review. | Preventive | Local hooks and developer tooling. |
| Scan proposed commits and pull requests in CI for disallowed paths, blob sizes and LFS pointers. | Oversized or unsuitable files missed locally. | Detective; blocks when required | Required CI workflow and status check. |
| Measure repository size, reachable objects, largest blobs, refs, LFS storage and bandwidth, and growth on a schedule. | Slow growth and hidden reachable refs. | Detective | Scheduled workflow or owner report. |
| Assign owners, expiry and retention to branches, tags and releases, with an exception approval. | Stale refs that keep unwanted history. | Preventive and detective | Repository policy, rulesets and scheduled audits. |
| Fix bloat with a separately approved rewrite or new-baseline migration, and keep backups. | History that a deleting commit cannot shrink. | Corrective | Migration procedure and change control. |

- **Source of each control:** `.gitignore`, `.gitattributes` and local hooks are Git features. Rulesets, push rulesets and branch protection are GitHub features. CI scans, size reports, ref expiry and approvals are custom process or automation, although some ref restrictions are native. A corrective rewrite is a Git operation that needs platform coordination; GitHub does not clean up history on its own.
- **Supporting tools:** GitHub Actions artifacts and packages can serve as artifact storage, depending on plan, once their retention and visibility are configured. `git-sizer`, `git count-objects`, the API and billing dashboards can feed the size report.
- **Limits:** `.gitignore` does not affect files that are already tracked or stop a deliberate `git add --force`. Users can bypass local hooks. A CI scan protects a branch only when its check is required and bypass is restricted. LFS keeps pointers in history and suits only some binaries; its quotas, bandwidth and workflows depend on the plan.

Push rulesets block pushes to a private or internal repository and its whole fork network based on file paths, path lengths, extensions and file sizes, and they apply to every push. Rulesets layer with each other and with branch protection; all applicable rules apply, and where the same rule differs, the most restrictive version wins. Push rules act at push time, while a CI scan acts after the push unless a required check gates the merge. GitHub does not enforce `.gitignore`, local hooks or optional CI workflows. Availability depends on plan, visibility and host; check the [ruleset documentation](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) for the target.

## 13. Risks and limitations

- **Rewritten identity:** target commit IDs, signatures, tags and ancestry differ from the source. References to old commit IDs point to the archive.
- **Synthetic ancestry:** every parent is synthetic, and there is no invented common ancestor. Validate intended merges and release tooling, especially assumptions about commit age, first-parent history or a single best base.
- **Retained trees:** blobs in any tip or internal baseline tree stay unless that snapshot changes. Removing old refs cannot remove an object that a required tree uses.
- **Platform refs:** ordinary Git cannot fully control GitHub's service-managed refs or server-side object collection. Use a fresh target and report only what you can verify.
- **Secrets:** the API lists secret names but cannot read or check their values. Owners re-enter and test them; never export values.
- **Configuration API gaps:** some settings depend on plan, host, organization or enterprise, and some are hidden from the API identity. Treat missing API data as unknown.
- **Git LFS:** pointer files and LFS content need their own inventory, transfer and verification. Git object-size reports exclude LFS storage.
- **Host differences:** GitHub.com, GHE.com and GHES differ. Confirm the API endpoint and version, permission model, ruleset support, security features and object format with the target platform owner.
- **Cross-host migration:** across enterprises or GHE.com subdomains, user accounts, teams, GitHub Apps, runners and the OIDC issuer all differ. Map each one; nothing carries over by name.
- **History-dependent tooling:** tools that read tags or long history, such as `git describe` versioning, changelog generators, blame-based ownership reports and release automation, see only the new baseline. Seed the tags they need or change the tooling before cutover.
- **Non-transactional publication:** `git push --atomic` makes the mapped head creations all-or-nothing, but the LFS upload before it and the API configuration after it are separate steps. A failure between them can leave partial state; reconcile live refs and follow the approved recovery path, never delete automatically.
- **Auto-created environments:** if Actions runs on the target before §8 completes, a workflow that references a missing environment can create it without protection rules, and `recreate-config.sh` then preserves that unprotected environment. Keep Actions disabled until parity passes (§6.6).
- **Developer clones:** old clones can reintroduce history by pushing old refs or merging archived branches. Announce a fresh-clone cutover, protect target refs and watch the first pushes.
- **Cutover drift:** commits made between baseline approval and cutover make the snapshots stale. Freeze or recapture the exact refs, then rebuild and retest.
- **Source archival:** archiving makes the source read-only and can affect its settings and operations. Archive only after every gate passes and the source owner approves.

## 14. Rollback and cutover

### Go or no-go sequence

1. Rehearse the full construction and configuration process on test repositories with representative refs, settings, LFS, Actions and branch policies.
2. Agree the exact baseline commits and trees, and freeze or coordinate source writes.
3. Build and validate the baseline locally, prepare the empty target with Actions disabled, and review the configuration plan. The source stays active and unchanged.
4. Get publication approval based on the rehearsal, baseline and preflight evidence.
5. In the announced cutover window, verify the frozen source tips, publish only the approved refs, recreate and validate the configuration, then enable approved automation and run smoke tests. Complete the acceptance checks and the owner, security, CI and deployment approvals before directing developer writes to the target.
6. Watch real clone, fetch, push, build and deploy workflows. After acceptance, keep the old source available read-only, and archive it only after owners sign off.

### Rollback

**Before cutover**, freeze and preserve the target (X2–X4). If the owners request a clean restart and separately approve deletion/recreation of that exact target (X9–X10), recreate it empty with Actions disabled and start again from §6.6, or from C4 if the baseline must change. The new target needs a new publication approval. Force-pushing cannot remove objects already published.

**After cutover and before source archival**, obtain rollback approval, stop target writes, then capture and verify a target mirror with its LFS payloads and configuration evidence. Announce the decision, restore developer and automation routing to the source, and reconcile target-only commits with their owners. Never force-push target work into the old source.

**After source archival**, an authorized owner unarchives the source if policy allows, restores integrations and branch controls, and reconciles post-cutover changes. Target commit IDs differ from source IDs because the baseline was rewritten, so port changes with reviewed patches or cherry-picks and record the mapping. Keep both repositories until reconciliation and final approval are complete.

The rollback artifact set retains the B2 local source mirror and any source LFS backup that was created, source and target ref inventories, the baseline manifest, a target mirror, the configuration inventory and parity report, approvals, the integration change list and tested rollback commands. X4's target mirror and LFS objects must be preserved and readable before rollback changes because they may contain post-cutover work. If the optional B6 source backup was not retained, record that gap; this does not waive target preservation. Secrets stay in the approved secret manager, and the rollback record contains no secret values.

Playbook steps [X1 to X11](OPERATOR-PLAYBOOK.md#roll-back-a-migration) carry out each case and build the artifact set.

### Rollback rehearsal

Rehearse the rollback during §6.9, on the rehearsal repositories, with [E12](OPERATOR-PLAYBOOK.md#e12-rehearse-the-rollback-only-in-rehearsal-mode). Push distinct target-only work to each mapped name, including aliases. Run the approved rollback for that case: block writes, preserve the target, route a test clone and CI job back to the source, then port changes by reviewed patch or cherry-pick. [X7](OPERATOR-PLAYBOOK.md#x7-port-the-target-only-changes-only-after-cutover) uses the recorded normalized `{target,source_ref}` mapping and excludes all baseline tip IDs from `target_refs` via stdin, for v1 or v2 manifests. A commit reachable under several names may need only one port; trace each required destination. For a tag source, obtain a writable destination branch from its owner. Account separately for new refs and changed configuration. Never merge synthetic history into the source.

The rehearsal passes when all approved source destinations contain the ported changes and build and deploy with the original configuration and credentials, and when the rehearsal target can be deleted under X9 approval, recreated and published again. After porting, open a fresh rehearsal run for the current source refs, build a newly approved manifest and verify the result in a fresh mirror. Record each step's duration for production rollback planning.

## 15. Acceptance checklist

### Choose the size metric and threshold

Agree the size metric and threshold after source inventory and selected-tree review, but before baseline construction. A target-size gate must measure the retained baseline, not just repeat GitHub's source `size` metadata or count repository files.

For the primary comparison, use **unique reachable Git object bytes on disk**, measured by `git rev-list --objects --all --disk-usage` on a full mirror. Use the same command on the B7 backup and the fresh D4 target mirror at E8; it excludes LFS payloads and depends on object packing. Before construction, B10 streams distinct `.nodes[].tree` IDs from the final draft into `git rev-list --objects --disk-usage --stdin`. This estimates the combined retained content (including overrides and internal nodes) without source commits or their ancestors. It is not the final mirror measurement or the empty-target push-pack estimate. `rank-blobs.sh` and `git ls-tree -r --long` identify retained files. Record `git count-objects -vH` `size-pack` separately if clone/storage performance also matters.

Record LFS separately. Compare the unique LFS payloads required by the approved target trees with the source inventory, verify every referenced payload is fetchable from the target, and apply the destination's storage/quota policy. Do not count Git LFS payload bytes as Git object bytes. If checkout size or build storage is operationally important, set a separate checkout/workspace limit using a clean clone and include the approved LFS downloads; do not combine it with the Git-object metric.

Choose the threshold from the inspected content and a real operating constraint:

1. Measure the complete source mirror and inspect all retained trees, largest blobs and LFS payloads, including those absent from every tip (B7–B10). Identify the exact content needed for builds, merges and releases.
2. Select either an absolute maximum in bytes or an explicit percentage of the source's measured unique reachable object bytes. For an absolute limit, include only owner-approved growth headroom and the capacity available to clones and runners. For a percentage, compare source and target using that same object-byte metric; do not use GitHub's rounded `size` field as the denominator.
3. Keep the publisher's hard push-pack check separate: `max_push_bytes` defaults to 2,000,000,000 bytes and must not be raised above the host limit. A passing push limit does not prove a size-reduction goal. GitHub also rejects individual Git blobs above 100 MiB and warns above 50 MiB; review those independently and handle LFS outside the Git-pack threshold.
4. Approve both the metric and its numeric or percentage threshold before C2. At D1, compare the pack estimate and retained-object inventory with that approval. At E8, measure the fresh target mirror and judge the exact agreed metric. If it misses, stop: do not delete data or change the threshold after seeing the result without the responsible owner's documented approval and a new construction/publication review.

There is no universal safe percentage. For example, “target unique reachable object bytes ≤ 20% of source unique reachable object bytes” is meaningful only if the owner agrees that the selected trees preserve the necessary product content and the resulting absolute target size fits storage and push constraints. If the measured selected trees exceed the proposed limit, revise the content with an approved tree override or approve a justified new threshold before construction; never silently relax it. GitHub's repository `size` metadata is in KiB and is only an intake estimate, not the acceptance measurement.

For an approved reachable-byte ceiling, the final line of each B7/E8 size report is the bare `rev-list --disk-usage` number. Set `SOURCE_SIZE_REPORT` and `TARGET_SIZE_REPORT` to those exact report paths. Set `LIMIT_KIND` to `bytes` or `percent` and `LIMIT` to the corresponding **C1-approved numeric value**, not a new threshold. This comparison fails closed and leaves the measured values and verdict as evidence. For a different approved metric, use that metric's agreed measuring procedure instead; never execute free-form threshold text as shell code.

```bash
size_report="$RUN_DIR/reports/size-acceptance-$ATTEMPT.json"
[[ ! -e "$size_report" ]]
src_bytes=$(tail -n 1 "${SOURCE_SIZE_REPORT:?set to B7 report}")
dst_bytes=$(tail -n 1 "${TARGET_SIZE_REPORT:?set to E8 report}")
jq -n --argjson src "$src_bytes" --argjson dst "$dst_bytes" \
  --arg kind "${LIMIT_KIND:?use approved units}" --argjson limit "${LIMIT:?use approved number}" '
  if all([$src,$dst,$limit][]; type == "number") and $src > 0 and $dst > 0 and $limit > 0 then
    {source_bytes:$src,target_bytes:$dst,unit:$kind,limit:$limit,
     pass:(if $kind=="bytes" then $dst <= $limit
           elif $kind=="percent" then 100*$dst <= $limit*$src
           else error("unknown units") end)}
  else error("expected positive measurements and limit") end' > "$size_report"
jq -e '.pass == true' "$size_report" >/dev/null
```

Archive the source only when every applicable item is checked and its evidence attached. The advisory backup treatment for an unarchived source does not apply to archival:

- [ ] The full source mirror and every LFS object needed for archival recovery are backed up, stored separately and verified readable. Limits on backing up GitHub metadata and configuration are documented.
- [ ] Owners approved every source ref and target name, the explicit default, frozen commit IDs, parent lists and source/approved tree IDs, including each override and the consequences of rewritten history. The immutable plan and C1 approval identify the exact build.
- [ ] The local test suite (§17) passed on the operator machine with no skipped tests, and the full procedure, including rollback, was rehearsed on the real source and target hosts (§6.9, §14).
- [ ] The pre-publication gates (§6.6) are recorded: target created empty, not archived, Actions disabled, inherited rules reviewed, push and file limits, LFS endpoint, and organization apps and webhooks.
- [ ] Every target head matches its manifest OID. All reachable synthetic nodes have their approved trees and direct parents, including all roots; internal nodes are not published as separate refs.
- [ ] A fresh target mirror's `verify-lean-repo.sh` JSON report is attached: no hard failures and each `REVIEW` item resolved with evidence. Checks cover exact refs, graph, source-commit absence, blob sizes and Git LFS objects for every published commit; a review exit alone is not a pass.
- [ ] The actual default matches the approved mapping. Each name has the intended effective policies; clean checkouts, release tools and branch workflows work for every mapped name. Expected best-base sets, representative diffs and merges were exercised as appropriate (§10.2), without imposing ancestry between unrelated lines.
- [ ] Only approved branches, tags and refs exist; no source mirror refs, stray pull request refs or `refs/replace/*` were pushed.
- [ ] Reachable-object and largest-blob analysis shows no unapproved historical objects, and the size reduction meets the threshold approved in advance.
- [ ] Clone, fetch, pull, push and branch workflows work without archive access, and build, test, required CI and deployment smoke tests pass.
- [ ] GitHub settings are recreated, and `validate-config-parity.sh` exits `0` with all ten manual categories recorded and none `remediation-pending`. Actions on the target was enabled only after that.
- [ ] OIDC trust policies accept the target's issuer and subject claims, and a test token from the target was accepted.
- [ ] Owners recreated and tested the secrets securely, and organization secret access includes the new repository where intended. No secret value was copied into migration artifacts.
- [ ] Governance controls (§12: storage policy, LFS policy, ignore rules, reviews and rulesets, checks, monitoring, ref lifecycle) are active and tested, or have approved exceptions.
- [ ] Historical investigation (§11) was tested in a disposable clone. Ordinary clones have no archive access or replacement refs, and the lean repository works without the archive, including `.lfsconfig`, submodule URLs, workflows and build files.
- [ ] Rollback artifacts and contacts are confirmed, the source stays available until acceptance, and the source owner approved the final read-only or archive transition.

An approved configuration difference or a documented manual remediation resolves an item but does not waive its gate. Any unresolved action that a gate needs means **no-go**.

## 16. References

### Supplied cleanup guidance

- [GitHub Enterprise Migrations: Repository cleanup](https://github.github.com/enterprise-migrations/#/./clean-up-repositories/index?id=repository-cleanup)
- [Repository cleanup page Markdown source](https://github.github.com/enterprise-migrations/clean-up-repositories/index.md)

### Official Git documentation

- [`git commit-tree`](https://git-scm.com/docs/git-commit-tree): creating commits from trees and chosen parents.
- [`git merge-base`](https://git-scm.com/docs/git-merge-base): best common ancestors and `--all`.
- [`git replace`](https://git-scm.com/docs/git-replace): replacement refs, graft deprecation, and the commands that ignore replacements.
- [`git clone`](https://git-scm.com/docs/git-clone) and [`git push`](https://git-scm.com/docs/git-push): clone, fetch and publication behavior.
- [`git bundle`](https://git-scm.com/docs/git-bundle): portable bundles of Git objects and refs, without GitHub metadata or LFS content.
- [`gitmodules`](https://git-scm.com/docs/gitmodules): submodule URLs, including relative URLs resolved against the superproject's remote.
- [`git fsck`](https://git-scm.com/docs/git-fsck), [`git rev-list`](https://git-scm.com/docs/git-rev-list) and [`git count-objects`](https://git-scm.com/docs/git-count-objects): object and ref diagnostics and size measurement.
- [`git filter-branch`](https://git-scm.com/docs/git-filter-branch) and [`git-filter-repo`](https://github.com/newren/git-filter-repo): Git's warning about `filter-branch`, and the separately maintained history-rewrite tool. Read the tool's current safety guidance before use.

### Official Git LFS documentation

- [`git lfs push`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-push.adoc), [`git lfs fetch`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-fetch.adoc) and [`git lfs fsck`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-fsck.adoc): upload, download and integrity checks.
- [`git lfs config`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc): endpoint selection, `.lfsconfig` precedence and `remote.lfsdefault`.

### Official GitHub documentation

- [REST API: repositories](https://docs.github.com/en/rest/repos/repos), [rules](https://docs.github.com/en/rest/repos/rules), [branch protection](https://docs.github.com/en/rest/branches/branch-protection), [Actions variables](https://docs.github.com/en/rest/actions/variables), [Actions secrets](https://docs.github.com/en/rest/actions/secrets), [environments](https://docs.github.com/en/rest/deployments/environments), [deployment branch policies](https://docs.github.com/en/rest/deployments/branch-policies), [repository webhooks](https://docs.github.com/en/rest/webhooks/repos) and [deploy keys](https://docs.github.com/en/rest/deploy-keys/deploy-keys).
- [REST API pagination](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api) and [REST API versioning](https://docs.github.com/en/rest/about-the-rest-api/api-versions).
- [Removing sensitive data from a repository](https://docs.github.com/en/enterprise-cloud@latest/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository): includes cautions about pull request refs and clones. Support paths and API behavior vary by product and host.
- [About repository rulesets](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets): supported rules, scoping, layering with branch protection, and availability by plan and visibility.
- [GitHub Actions secrets](https://docs.github.com/en/actions/security-guides/encrypted-secrets) and [using secrets in workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets): secret handling and repository access policies.
- [Archiving repositories](https://docs.github.com/en/repositories/archiving-a-github-repository/archiving-repositories) and [backing up a repository](https://docs.github.com/en/repositories/archiving-a-github-repository/backing-up-a-repository).
- [About Git Large File Storage](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage) and [managing LFS objects in repository archives](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/managing-git-lfs-objects-in-archives-of-your-repository).
- [Repository limits](https://docs.github.com/en/enterprise-cloud@latest/repositories/creating-and-managing-repositories/repository-limits) and [about large files on GitHub](https://docs.github.com/en/enterprise-cloud@latest/repositories/working-with-files/managing-large-files/about-large-files-on-github): the 2 GB push limit, and the 50 MiB warning and 100 MiB block for files. Limits can differ on the target host.
- [REST API: Actions permissions](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/permissions), [custom deployment protection rules](https://docs.github.com/en/enterprise-cloud@latest/rest/deployments/protection-rules), [organizations](https://docs.github.com/en/enterprise-cloud@latest/rest/orgs/orgs) and [organization webhooks](https://docs.github.com/en/enterprise-cloud@latest/rest/orgs/webhooks).
- [Managing environments for deployment](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments): case-insensitive names and environments created by workflows.
- [OpenID Connect reference](https://docs.github.com/en/enterprise-cloud@latest/actions/reference/security/oidc): subject claims, the immutable subject format and the GHE.com issuer.
- [About GitHub Enterprise Cloud with data residency](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-github-enterprise-cloud-with-data-residency), [feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency), [network details for GHE.com](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom) and [username considerations for external authentication](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/iam-configuration-reference/username-considerations-for-external-authentication).

Git and GitHub documentation define tool and platform behavior. The branch topology, approvals, thresholds, dry-run workflow and governance controls in this guide are engineering recommendations, which the §17 scripts implement.

## 17. Scripts and tests

The automation is in [`scripts/`](scripts/) and its regression tests are in [`tests/`](tests/). The six migration shell scripts accept `--help`, run on Bash 3.2 or later, and need Git, Python 3.8 or later, `jq` 1.6 or later, `git-lfs` when LFS is used, and `gh` for GitHub API calls. They share [`runtime.sh`](scripts/runtime.sh) and [`runtime.py`](scripts/runtime.py); [`check-runtime.sh`](scripts/check-runtime.sh) checks the selected tools and private temporary-directory support. The [playbook](OPERATOR-PLAYBOOK.md) uses [`check-inputs.jq`](scripts/check-inputs.jq) for intake, [`branch-inputs.jq`](scripts/branch-inputs.jq) to normalize v1/v2/v3 mapping inputs and [`journal.py`](scripts/journal.py) to append non-secret run events.

| Script | Stage | Writes | Exit codes |
|---|---|---|---|
| [`rank-blobs.sh`](scripts/rank-blobs.sh) | §6.2, §6.4 | Temporary files under `${TMPDIR:-/tmp}`, removed on exit. | `0` success; `2` usage. |
| [`build-baseline.sh`](scripts/build-baseline.sh) | §6.3 `inspect`, §6.5 `build` | `build` only: new commits and construction refs (default `refs/migration/*`) in the construction mirror, and the manifest. | `0` success; `1` stop condition or validation failure; `2` usage. |
| [`publish-baseline.sh`](scripts/publish-baseline.sh) | §6.6, §6.7 | Temporary files, removed on exit. With `--apply` only: reachable LFS objects and the mapped heads on the target. | `0` preflight passed, and with `--apply` the push was verified; `1` failure; `2` usage. |
| [`verify-lean-repo.sh`](scripts/verify-lean-repo.sh) | §10.1 | Optional report file; a temporary directory and at most one temporary clone, removed on exit. | `0` pass; `1` failure; `2` usage or unreadable input; `3` review needed. |
| [`recreate-config.sh`](scripts/recreate-config.sh) | §6.8, §8 | With `--apply` only: target settings, topics, variables and new environments. | `0` dry run or successful apply; `1` API or runtime failure, refused target, confirmation mismatch or blocked plan; `2` usage or prerequisites. |
| [`validate-config-parity.sh`](scripts/validate-config-parity.sh) | §9 | The report file, overwritten on each run. | `0` parity with evidence; `1` difference, unresolved unknown, or missing or pending manual category; `2` usage, invalid exceptions, same repository, or core API or runtime failure. |

- **Uncaught failures:** the scripts run with `set -Eeuo pipefail`. In `rank-blobs.sh`, `build-baseline.sh`, `publish-baseline.sh` and `verify-lean-repo.sh`, a command failure the script does not handle exits with that command's code (§10.1 describes the verifier's output in that case). The two configuration scripts map such failures to `1` (`recreate-config.sh`) and `2` (`validate-config-parity.sh`).
- **Partial build:** a failure after the first `git commit-tree` can leave unreferenced objects. Check both manifest and refs; preserve the evidence and use [C4](OPERATOR-PLAYBOOK.md#c4-rebuild-only-if-the-owners-approve-a-new-baseline) rather than deleting refs or overwriting a manifest.

Run the tests from the repository root with Python 3 (standard library only), Git and `jq`:

```bash
source gh-to-gh-propagation/scripts/runtime.sh
bash gh-to-gh-propagation/scripts/check-runtime.sh
migration_python -m unittest discover -s gh-to-gh-propagation/tests -v
```

The tests build disposable Git and Git LFS repositories in temporary directories and run the scripts with `/bin/bash` on Unix or Git Bash on Windows, with an optional `MIGRATION_BASH` override. On Windows the harness resolves the selected launcher's underlying Bash executable, preventing the launcher from placing real Git ahead of the fixture shims. They replace `gh` with [`tests/mock_gh.py`](tests/mock_gh.py), which serves repository state from a JSON file and logs every call. Publication fault tests use [`tests/mock_git.py`](tests/mock_git.py) to inject ref-listing failures and concurrent branch creation and to route hosted URLs to local repositories, so nothing contacts a GitHub host. The tests isolate global and system Git configuration and use fixed identities and dates; one cache-isolation test supplies its own global LFS storage setting. LFS tests are skipped when `git-lfs` is not installed, and the SSH signing test when `ssh-keygen` is missing. A run with skips has not covered those cases.

The [CI workflow](../.github/workflows/migration-tests.yml) runs the same suite on Ubuntu, macOS and Windows. Windows coverage includes native jq output, filesystem-safe refs, drive-letter paths, private directory access and configuration documents larger than a native command line. CI is local-fixture coverage, not hosted migration acceptance.

What each test class covers:

- **`RankBlobsTests`:** paths with spaces, including a leading space, print intact, and `--limit` is honored.
- **`BranchGraphTests`:** graph-mode inspection, approved tree cleanup and drift, aliases, recursive criss-cross bases, separate roots and a bridging merge. Exercises publish and verify, including a non-default rule, atomic rejection, parent tampering and LFS content retained only at an internal base.
- **`BuildBaselineTests`:** the legacy two-tip flags retain their v1 contract, including equal, ancestor and diverged relations and refusal of criss-cross/unrelated tips. Covers name errors, drift, existing refs/manifest, shallow sources, replacements, tree overrides and signing.
- **`PublishTests`:** a dry run pushes nothing; `--apply` publishes exactly the manifest refs, and a second apply fails because the target is no longer empty. When a server hook rejects a branch, no other branch is published. Failed target listings never count as empty or verified, and create-only leases preserve a branch created concurrently. The pack limit and source drift stop the push, and a committed `.lfsconfig` endpoint needs `--lfsconfig-reviewed`.
- **`PublishApiTests`:** enabled Actions, `required_signatures` with unsigned commits, and unreviewed branch rules each stop the push, and every API call goes to the target host. Mismatched hosts or repositories and Git URL rewrites stop publication. Canonical HTTPS and GHE.com SSH URLs work, and `--no-api-checks` cannot publish to a hosted target. With mapped branch names (`BASE` and `dev/next`), a branch rule blocks publication until it is reviewed, and then publish and verify succeed.
- **`VerifyTests`:** a correct target passes and writes a JSON report; without `--source-commits` the result is review (exit `3`); an extra tag and a leaked source commit fail. A relative submodule URL and an archive reference are review items, and `--submodules-reviewed` clears the submodule item.
- **`LfsTests`:** publication uploads LFS objects to the target endpoint, including objects found only in a common base or a nested branch name. A missing target object fails, even with a populated shared cache. A non-pointer file fails that commit's `lfs-fsck` check, and a committed `.lfsconfig` cannot redirect verification.
- **`RecreateConfigTests`:** a case-variant or newly appeared target environment is never written; failed or malformed environment lookups abort; a `null` description clears the target value. Required reviewers, custom protection rules, an unreadable or inconsistent custom-rules response, and a non-ASCII name each block `--apply` with no writes. Cross-host creation copies typed patterns and environment variables, never logs values, and pages variables with `per_page=30`. Dry runs write nothing, and an archived target and the same repository are refused.
- **`ParityTests`:** matching configuration passes; an unreadable field does not hide an environment difference; variable values never appear in output or report. The exceptions schema is enforced: a string-only format exits `2`, and missing or pending categories fail. Unknown evidence and unused exceptions are reported.
- **`RunContractTests`** ([`test_run_contract.py`](tests/test_run_contract.py)): intake and branch normalization, including v3 mappings and recorded pair inputs. The input checker reports incomplete fields and rejects invalid inputs such as a host with a scheme, the source repository as target, or production without rehearsal evidence. `journal.py` preserves earlier entries across handoff and reports invalid events and append failures.

The mock implements only the endpoints and fields the scripts use, in GitHub's documented shapes. It cannot show real permission errors, ruleset enforcement, API version differences, rate limits or LFS server behavior, so rehearse on the real source and target hosts (§6.9) before production.

## 18. Copilot-guided execution

The [clean-cut-migration agent skill](../.github/skills/clean-cut-migration/SKILL.md) runs this procedure through GitHub Copilot, following the same steps, scripts, gates and journal as the [playbook](OPERATOR-PLAYBOOK.md). Open this repository in Copilot and ask `Use the clean-cut-migration skill to guide me through a rehearsal.`, or `Use the clean-cut-migration skill to resume the run at <run-directory>.` for an interrupted run. In Copilot CLI you can also type `/clean-cut-migration`, and `/skills` lists the available skills.

The agent collects the source and target identities, branch names, API versions, owners and acceptance criteria, and asks for approval before target preparation, construction, publication, configuration changes, automation, cutover and archival. It keeps resumable evidence in the run directory, `gh-to-gh-propagation/.migration-runs/<run-id>/` by default, and pauses at a blocker until you choose a resolution. The playbook's [run directory reference](OPERATOR-PLAYBOOK.md#run-directory-reference) describes every file in the run directory, including the inputs, checkpoint and journal, and the [root README](../README.md) helps you choose between the two interfaces. A run is complete only for its agreed scope, once the §15 criteria are met.
