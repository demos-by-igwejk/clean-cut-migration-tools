# Large GitHub repository migration guide

This guide describes a controlled migration from a large GitHub repository to a new, lean repository, keeping the original repository as the complete historical archive. It is an engineering runbook, not permission to change any production repository. Perform the rehearsal against disposable repositories first; obtain the source/target owners' approval, a maintenance window, and a tested recovery path before any production cutover.

For execution, start with the [manual playbook](OPERATOR-PLAYBOOK.md) or the [agent interface](../.github/skills/clean-cut-migration/SKILL.md). Both journal the run and require two explicit target branch names. In the example diagrams and captured output only, `main` is the base (intended default) branch and `26A` is the development branch. Neither is the synthetic merge base. Source and target may be on different hosts; use approved full source refs when names change. The scripts in [`scripts/`](scripts/) implement the procedure and have a local regression suite (§17).

## 1. Executive Summary

**Recommended architecture:** preserve the existing repository untouched as the historical archive, and push only the minimum deliberately constructed baseline graph into a newly created, empty repository. For genuinely diverged tips with one best source merge base, that is three commits: a shared synthetic base and one child for each branch. Identical tips use one shared baseline commit; an ancestor-tip pair uses two commits to preserve its ancestor relation. These new histories keep merge-base and ancestry semantics meaningful within the lean repository without claiming old commit identity.

This is a deliberate history rewrite. The new baseline commits have new object IDs and do not preserve the old commit-by-commit history, signed commits, old tags, pull requests, or release metadata. Keep the original repository and its refs as the source of historical evidence. If retaining original commit IDs or detailed ancestry in the active repository is mandatory, stop and choose a different, explicitly measured scope: retaining all ancestors of the required old tips also retains the old graph and the objects reachable from it. A shallow clone or a local replacement ref is not a substitute for a complete repository-wide ancestry.

Do not delete history from the archive to make the new repository smaller. Do not push mirror refs, `refs/replace/*`, all source tags, or old branches to the target. GitHub repository settings and metadata must be recreated and independently validated. Archive the source only after the acceptance checklist passes.

The first push publishes objects: deleting its refs afterward is not proof those objects were removed. Publish only after the gates in §6.6 pass, with GitHub Actions disabled on the target until its configuration has been recreated and validated.

## 2. Architecture and Commit-Graph Analysis

### Topology

The first diagram is an ordinary shared history. `B` is the actual merge base; all history leading to the tips is reachable from at least one branch.

```text
Before migration (example)

      o---o---o---M  main
     /
...-B
     \
      o---o---A      26A
```

For genuinely diverged source tips with one best merge base, the recommended lean topology keeps the approved current trees and a single explicit shared baseline. `S` is a new root commit whose tree is the approved historical merge-base tree (or another explicitly agreed common baseline tree). `M'` and `A'` are new commits containing the approved current `main` and `26A` trees, respectively, and each is a direct child of `S`. Their ancestry is genuine in the new repository, although it is not the old commit ancestry.

```text
After migration

       M'  main
      /
     S
      \
       A'  26A

git merge-base main 26A  => S
```

The graph must preserve the relationship that actually exists between the selected source tips; always creating sibling commits is not valid for every input:

| Source-tip relation | Lean topology | Required result |
|---|---|---|
| Same commit | One baseline `S`; both `main` and `26A` point to `S`. | Tips are identical and merge-base is `S`. |
| `main` is the sole merge-base/ancestor of `26A` | `S` (main tree, root) -> `A'` (26A tree); `main` points to `S`, `26A` to `A'`. | `main` remains an ancestor of `26A`; merge-base is `S`. |
| `26A` is the sole merge-base/ancestor of `main` | `S` (26A tree, root) -> `M'` (main tree); `26A` points to `S`, `main` to `M'`. | `26A` remains an ancestor of `main`; merge-base is `S`. |
| Distinct, diverged tips with exactly one best merge-base | `S` (approved base tree) with direct children `M'` and `A'`. | Neither tip is an ancestor of the other; merge-base is `S`. |
| Multiple best merge-bases or inconsistent ancestry evidence | No construction. | Stop for an approved consolidation decision. |

The optional investigation flow is local to a disposable developer clone. It fetches archive objects into local-only refs and can add local replacement mappings for inspection. It does not publish those refs, and the archive remote is never used as a push destination.

```text
Investigation clone only (not the published repository)

lean/main --- M'                 archive/main --- ... --- M
                 \                                  /
                  local refs/replace/* mapping ----

lean/26A  --- A'                 archive/26A  --- ... --- A
```

The dotted conceptual mapping is not a Git parent edge in the lean repository. A `git replace` ref changes local object lookup for commands that honor replacement refs; it does not merge the archive graph into the remote repository.

### Technique assessment

| Technique | Object IDs / graph | `merge-base`, merges, history tools | Assessment |
|---|---|---|---|
| Keep old branch tips and all their ancestors | IDs and graph can remain unchanged if no objects or commits are rewritten. | Original ancestry, log, blame, bisect, and merges remain available. Historical blobs still reachable from those ancestors are part of the active repository's history. | Use only if history retention outweighs size reduction. There is no way to keep the exact old tip commits while dropping their required ancestors and still claim the original complete ancestry. |
| New baseline commits over a shared synthetic base | All new commits have new IDs; source commit IDs can be recorded in an external migration manifest. | New merge-base is explicit and stable; normal merges work within the new topology. Old log/blame/bisect history is not present and must use the archive. | Recommended for a clean, small active repository when the current baseline contents and a common integration point matter more than old commit identity. |
| Rewrite/filter existing history (for example, `git filter-repo`) | Rewrites affected commits, trees, and tags; signed commit/tag verification is invalidated for rewritten objects. | Can retain selected commit graph while removing paths/blobs, but every retained descendant can need a new ID. Correct path selection and ref policy are critical. | Good when selected history is a requirement. Rehearse on a copy, inspect every ref, and measure results. It does not make old objects disappear if old refs or other reachable commits still retain them. |
| Shallow clone/deepen | Commits at a shallow boundary are treated as graph roots in the shallow repository; fetched history is incomplete. | Some ancestry and merge operations are constrained or may change as the clone is deepened. | Useful for bandwidth-limited working clones, not as the canonical migration architecture or proof of a real common ancestor. |
| `.git/info/grafts` | Locally changes apparent parentage without rewriting stored commits. | Local-only and fragile; not a publishable repository design. | Deprecated by Git in favor of replacement refs; do not use for the target graph ([`git replace`](https://git-scm.com/docs/git-replace)). |
| `git replace` | Creates `refs/replace/*` mappings; original object IDs remain. | Replacement refs are used by default by Git commands except reachability-traversal operations such as prune, pack transfer, and `fsck`; `git log`, `git blame`, and `git rev-list` can show substituted history. Replacement refs disable commit-graph use ([`git replace`](https://git-scm.com/docs/git-replace)). | Optional investigation aid only. Never rely on it for server-side ancestry or repository size reduction; ordinary history views may traverse the replaced-in archive graph. |
| Graft/reparent a commit then keep replacement refs | Makes a view of ancestry that is not represented in ordinary stored parent links. | Behavior differs across tools, clones, and servers. | Do not use as the new repository's history. Construct real commits with explicit parents instead. |

[`git merge-base`](https://git-scm.com/docs/git-merge-base) can produce more than one best common ancestor in criss-cross histories; without `--all`, which one is returned is unspecified. Before constructing commits, compare the tips, require exactly one best merge base, and check whether either tip equals that base. Preserve the equal/ancestor cases in the table above. If the source has multiple best merge bases, or the branch tips are not the approved baselines, the runbook must stop until the owners choose and document a consolidation tree. Do not silently select one.

## 3. Recommended Approach and Trade-offs

Use the **new shared-root baseline** approach when all of the following are true:

1. The source remains available as the immutable historical archive.
2. The required active content is exactly the two approved branch snapshots, with a documented common baseline tree.
3. New commit IDs and a deliberately shortened active history are acceptable.
4. Required merges and comparisons are within the new repository; cross-repository merges against old source commits are not required.

The synthetic base tree should normally come from the single approved source merge-base commit. That is a recommendation, not a fact about the source's intended branch policy. The owners must approve whether the base's full tree, a cleaned tree, or another common integration snapshot is appropriate.

The active baseline commits can be built with [`git commit-tree`](https://git-scm.com/docs/git-commit-tree), which creates commits from trees and explicitly supplied parent commits. This avoids importing source parents just to publish a current tree. Because the commits contain complete snapshots, the migration manifest should record each source ref, source commit ID, source tree ID, target commit ID, selected common-base source commit/tree, operator, date, and approval reference. Do not claim that the new baseline commit is the old commit or that old authorship/signatures carry over.

If developers require an older commit sequence in the active repo, use a measured `git filter-repo` project instead, with a full ref inventory and explicit path/commit retention rules. Rewriting does not automatically preserve every merge semantic, tag signature, release reference, or platform object. Compare the rewritten branch graph and representative merge results against the requirements before choosing it.

## 4. Prerequisites

### Decisions and approvals

- Name accountable source and target repository owners, migration operator, security reviewer, and go/no-go approver.
- Record both source refs and target names, then the approved source commit/tree IDs, common-base decision, content exclusions, target visibility/access model, and cutover window.
- Decide which GitHub issues, pull requests, discussions, projects, releases, packages, wikis, and audit records stay only in the archive and which are recreated or linked.
- Decide whether branch protection, rulesets, workflow permissions, environments, deployment approvals, and required status checks are equivalent or intentionally changed.
- Freeze or coordinate writes during the final baseline capture. If source branches advance, recapture/reapprove the baselines and rebuild; do not silently publish stale snapshots.

### Tooling and access

- Git, Git LFS if used, GitHub CLI (`gh`), `jq` 1.6+, Bash 3.2+, Python 3 for the test suite (§17), and optionally `git-sizer`.
- Authenticated Git transport and `gh auth status --hostname HOST` for both the source and the target host; each host needs its own credentials. On GHE.com the host is `SUBDOMAIN.ghe.com`, all accounts are managed user accounts (Enterprise Managed Users is the only identity model), and Git over SSH uses `SUBDOMAIN@SUBDOMAIN.ghe.com:OWNER/REPO.git` ([network details for GHE.com](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom)).
- Source read access and target repository administration/write access; organization-level access may be required for teams, organization secrets, organization rulesets, runners, or policies.
- An encrypted, access-controlled backup location with enough space for a full mirror and all LFS objects.
- A disposable target repository and a test migration workspace separate from production. Create targets without a README, license, or `.gitignore`, and confirm they are empty before the first push (§6.6).
- Platform/version verification: GitHub.com, GHE.com, and GitHub Enterprise Server (GHES) have different release schedules and may expose different API versions or features. GHE.com has no public repositories and no GitHub Marketplace ([GHE.com feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency)). Validate every REST endpoint, API version, policy, and plan-gated feature against both hosts.

### Safety boundaries

- Never run history-rewrite, ref-deletion, `reflog expire`, or object-pruning commands against the only source copy.
- Do not use `git push --mirror` toward the lean target.
- Never copy secret values into a manifest, terminal output, shell history, issue, or log.
- Preserve the archive. A new small repository is not a backup of the old one.

### Publication blockers: check before construction

Start this checklist at intake, not at the first push. Record each result, owner and evidence in the [run journal](OPERATOR-PLAYBOOK.md#command-and-evidence-discipline). For a planned repository, review intended organization/enterprise policy **before creation**. Mark target-only checks pending until it exists. An unknown, denied or inconclusive result blocks the dependent phase. A dry run is not proof that the server will accept a push.

| Earliest check                                         | Required evidence                                                                                                                                                                                                                                                                                             | If blocked                                                                                                                                                                                                                   |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Intake: tooling, access and host                       | Operator checks Bash, Git, `gh`, `jq`, Python, applicable LFS/signing tooling, host/API versions and canonical source identity. Target owner confirms intended destination, access and initial branch creation rights.                                                                                        | Fix tooling or host credentials with the owner. A 404 is not proof of absence. Do not create a replacement based on a failed lookup.                                                                                         |
| Before creation: destination policies and integrations | Organization/enterprise owners identify applicable branch and push rulesets, creation restrictions, signature/metadata and file policies, Actions policies, installed apps and webhooks, including integrations triggered by creation itself.                                                                 | Choose a compliant initial publication path or a separately approved eligible target; defer if neither is available. Administrators handle policy decisions.                                                                 |
| After preparation, before build: actual target         | API identity/visibility matches the approved target, it is active, `git ls-remote` succeeds with no output, and Actions are verified disabled under approval. Check both intended names with the query below; inspect policy details with the owner, including push rules not covered by the branch endpoint. | Never reset a populated target. For required signatures arrange a trusted signing identity and sign the synthetic commits. For restricted pushes have the owner confirm the permitted actor/process; review is not a bypass. |
| Before freeze/build: recovery, content and LFS         | Source owner confirms window, full backup including LFS, readable recovery location and representative hosted rehearsal for production. Review retained trees, Git file/pack limits, endpoint, quota, submodules and archive dependencies.                                                                    | Secure backup/capacity or separately approve a cleaned tree; remeasure and rebuild if content changes. Do not raise a limit to evade a host restriction.                                                                     |
| Immediately before publication: manifest and drift     | Successful publisher dry run against the exact manifest/destination: approved refs/OIDs, source still frozen, target still empty, Actions/rules, pack size, files and LFS plan (§6.6).                                                                                                                        | Stop and reconcile; any changed target or manifest requires a new dry run and publication approval. Preserve failed attempts.                                                                                                |

With the playbook's approved `BASE_BRANCH`, `DEV_BRANCH`, `TARGET_HOST`, `TARGET_REPO` and API version, inspect effective rules for **each** branch even before it exists:

```bash
for branch in "$BASE_BRANCH" "$DEV_BRANCH"; do
  encoded=$(jq -rn --arg name "$branch" '$name | @uri')
  gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_GH_API_VERSION" \
    --paginate "repos/$TARGET_REPO/rules/branches/$encoded?per_page=100" \
    --jq '.[] | {type,ruleset_id,ruleset_source_type,ruleset_source}'
done
```

Inspect the referenced rule parameters and inherited policy with the responsible admin; empty branch-rule output is not proof that no push rule, required check, or integration applies. Journal the selected resolution, approval and evidence, repeat the check, then continue. Repeat §6.6 even if every early check passed.

## 5. Repository Cleanup and Reference Sanitization

Use the supplied [GitHub Enterprise Migrations Repository cleanup guidance](https://github.github.com/enterprise-migrations/#/./clean-up-repositories/index?id=repository-cleanup) as an explicit input. Its published cleanup page also has a directly readable Markdown source at [clean-up-repositories/index.md](https://github.github.com/enterprise-migrations/clean-up-repositories/index.md). It discusses archived-source/new-baseline designs, optional local `git replace`, `git-sizer`, `git-filter-repo`, Git LFS, and ignore controls. The page's `git reflog expire --expire=now --all` / `git gc --prune=now --aggressive` snippet is destructive, disposable-clone-only advice: never run it against the immutable archive, the source of record, or the only backup.

### Reference policy

The target starts empty; create only approved refs. Inventory refs on the source, classify them, and do not assume every server-side ref is visible or writable through ordinary Git transport.

| Ref / metadata                         | Target treatment                                                                                                                                 | Reason and check                                                                                                                                                                                                                                                                                                                         |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Two approved target branch refs        | Recreate at the new baseline commits.                                                                                                            | Verify exact names and OIDs against the manifest.                                                                                                                                                                                                                                                                                        |
| Other branches                         | Do not push by default. Recreate only branches with an owner, purpose, and approved new baseline.                                                | Stale or abandoned branches can keep old commits and blobs reachable.                                                                                                                                                                                                                                                                    |
| Tags (`refs/tags/*`)                   | Do not mirror. Recreate only approved current release tags after owners decide what the tag should mean in the new graph.                        | Tags are refs; pushing an old annotated tag can retain the historical graph. Recreated tags have different targets/IDs and signatures cannot be represented as if unchanged.                                                                                                                                                             |
| Notes, replace refs, custom namespaces | Exclude unless specifically required and reviewed.                                                                                               | These refs can retain objects or alter views; `refs/replace/*` must remain local investigation-only.                                                                                                                                                                                                                                     |
| Pull-request refs (`refs/pull/*`)      | Do not attempt to edit/delete them as ordinary branch refs. Inventory and account for platform behavior; do not use a source repo as the target. | GitHub documents pull-request refs as read-only and warns that old clones/merges can reintroduce sensitive history ([removing sensitive data](https://docs.github.com/en/enterprise-cloud@latest/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)). Visibility/removal is host controlled. |
| Reflogs                                | Not normally published by Git push; still inspect local clones when diagnosing retained objects.                                                 | A local reflog can keep objects reachable for local garbage collection. It does not authorize destructive pruning of the source.                                                                                                                                                                                                         |
| GitHub platform objects                | Decide separately: PRs, issues, releases, discussions, wiki, Actions runs/artifacts, packages, webhooks, deployments, and audit records.         | These are not Git refs and are not moved by pushing commits.                                                                                                                                                                                                                                                                             |
| Git LFS objects                        | Inventory and explicitly migrate only objects referenced by approved target trees/history.                                                       | LFS content is stored separately from Git objects; Git mirror operations alone do not prove all LFS data is backed up or removed.                                                                                                                                                                                                        |

### Source inventory (read-only)

Run against the source, recording the output in the controlled migration record:

```bash
git ls-remote --refs "$SOURCE_URL"
git ls-remote "$SOURCE_URL" 'refs/pull/*'
git --git-dir=source-archive-backup.git show-ref --head
git --git-dir=source-archive-backup.git for-each-ref \
  --format='%(refname) %(objectname) %(objecttype) %(subject)'
```

`git ls-remote --refs` lists advertised refs; the pull-ref query is diagnostic and may not list every server-managed ref. An API inventory is not a substitute for Git object reachability analysis, nor does it mean those platform refs can be changed.

On the immutable source archive backup, record:

```bash
git --git-dir=source-archive-backup.git count-objects -vH
git --git-dir=source-archive-backup.git rev-list --objects --all --disk-usage
git --git-dir=source-archive-backup.git fsck --full --no-reflogs --unreachable
(cd source-archive-backup.git && git-sizer --verbose)
```

`--unreachable` reports objects not reachable from refs; it is diagnostic. Do not automatically delete them. The primary migration proof is the reachable object set of the new repository, not an attempt to prove that a hosted source platform has physically erased every object.

For the target, require a clean allowlist:

```bash
git ls-remote --refs "$TARGET_URL"
# Expected before push: no output.
```

After publication, compare returned refs exactly to the approved set. A fresh target repository matters: GitHub may retain or expose platform-managed refs or objects that cannot be controlled like ordinary Git refs. A Git client cannot prove remote physical garbage collection; report this platform limit rather than claiming physical erasure.

## 6. Migration Procedure

Commands below assume a disposable working directory, a full backup already verified, and that no source/target production repository is being modified during rehearsal. The automation is in [`scripts/`](scripts/) next to this guide (§17). Source and target can be on different hosts, for example two GitHub Enterprise Cloud enterprises with data residency (GHE.com); API scripts accept explicit hosts, Git operations use the supplied URLs, and each host needs its own credentials. Run these steps in a dedicated Bash session with failure propagation enabled; stop on a failed command rather than continuing with partial output.

```bash
set -Eeuo pipefail
SCRIPTS=/path/to/gh-to-gh-propagation/scripts
: "${BASE_BRANCH:?set the target default branch}" "${DEV_BRANCH:?set the target development branch}"
BASE_REF=${BASE_REF:-refs/heads/$BASE_BRANCH}
DEV_REF=${DEV_REF:-refs/heads/$DEV_BRANCH}
BRANCH_ARGS=(--base-branch "$BASE_BRANCH" --development-branch "$DEV_BRANCH"
  --main-ref "$BASE_REF" --maint-ref "$DEV_REF")
SOURCE_HOST=source-sub.ghe.com; SOURCE_REPO=old-org/large-repo
TARGET_HOST=target-sub.ghe.com; TARGET_REPO=new-org/lean-repo
SOURCE_URL="https://$SOURCE_HOST/$SOURCE_REPO.git"
TARGET_URL="https://$TARGET_HOST/$TARGET_REPO.git"
export GIT_NO_REPLACE_OBJECTS=1
gh auth status --hostname "$SOURCE_HOST"
gh auth status --hostname "$TARGET_HOST"
```

For GHE.com, pass `SUBDOMAIN.ghe.com` as the `gh` host; `gh` resolves the API endpoint. Git over SSH uses the subdomain as the user name instead of `git` (`SUBDOMAIN@SUBDOMAIN.ghe.com:OWNER/REPO.git`). With an SSH target URL, give `publish-baseline.sh` the HTTPS LFS endpoint explicitly (§6.7).

`git clone --mirror` copies every advertised ref, including any `refs/replace/*` the source publishes. Git applies replacement refs by default, so `rev-parse`, `rev-list`, and `log` in a mirror can return a replaced commit or tree; a baseline built from those answers would not contain the approved source tree. Export `GIT_NO_REPLACE_OBJECTS=1` for the whole session. The scripts set it themselves, and `build-baseline.sh` reports how many replacement refs it ignored.

### 6.1 Back up and create a separate construction mirror

```bash
git clone --mirror "$SOURCE_URL" source-archive-backup.git
git --git-dir=source-archive-backup.git fsck --full
git --git-dir=source-archive-backup.git rev-list --all | sort -u > source-original-commit-oids.txt
```

The backup never receives construction refs, so `source-original-commit-oids.txt` lists only source commits. §10 passes it to `verify-lean-repo.sh --source-commits`.

If the source uses LFS, also fetch LFS payloads into the backup:

```bash
git --git-dir=source-archive-backup.git lfs fetch --all origin
git --git-dir=source-archive-backup.git lfs ls-files --all --size
```

Verify backup readability, save it in approved immutable/retention-locked storage, and do not use it as the construction workspace. Create a distinct working mirror and verify that it starts with the same advertised refs:

```bash
git clone --mirror "$SOURCE_URL" source-construction.git
diff -u \
  <(git --git-dir=source-archive-backup.git for-each-ref --format='%(refname) %(objectname)' | sort) \
  <(git --git-dir=source-construction.git for-each-ref --format='%(refname) %(objectname)' | sort)
git --git-dir=source-construction.git fsck --full
```

If LFS is used, fetch it into the construction mirror too, or copy the backup's LFS object cache into the construction mirror and verify its integrity before use:

```bash
git --git-dir=source-construction.git lfs fetch --all origin
```

All commands that create temporary refs/commits operate only on `source-construction.git`. Never prune or rewrite either mirror. A mirror clone covers advertised Git refs; it is not a backup of GitHub settings, issues/PRs, hidden platform refs, Actions secrets, packages, or all external systems. [`git bundle --all`](https://git-scm.com/docs/git-bundle) may be an additional portable Git backup, but bundles contain Git objects reachable from included refs and do not include LFS payloads or GitHub metadata.

### 6.2 Measure size, refs, and large objects

Capture before measurements for both the mirror and, if relevant, LFS:

```bash
git --git-dir=source-archive-backup.git count-objects -vH
git --git-dir=source-archive-backup.git rev-list --objects --all --disk-usage
(cd source-archive-backup.git && git-sizer --verbose)
"$SCRIPTS/rank-blobs.sh" --git-dir source-archive-backup.git --limit 50
```

`rank-blobs.sh` prints `size<TAB>blob-oid<TAB>path`, largest first, for blobs reachable from all refs (or from the revisions given after `--`). It keeps paths that contain spaces intact; a pipeline that splits on whitespace, such as `awk '{ print $4 }'` over `cat-file --batch-check` output, reports `docs dir/big file.bin` as `docs`. The path is the first path at which Git met the blob; list every path for a flagged blob with `git log --all --find-object=<oid> --name-status`. Git LFS pointer files are small, so LFS payloads do not appear in this ranking; `git lfs ls-files --all --size` lists them.

The ranking is not an instruction to delete files. Review each path and whether it is in an approved baseline. GitHub blocks files larger than 100 MiB, warns above 50 MiB, and rejects a push larger than 2 GB ([repository limits](https://docs.github.com/en/enterprise-cloud@latest/repositories/creating-and-managing-repositories/repository-limits), [large files](https://docs.github.com/en/enterprise-cloud@latest/repositories/working-with-files/managing-large-files/about-large-files-on-github)). `publish-baseline.sh` checks both limits before pushing (§6.6).

### 6.3 Identify and freeze the baselines

Resolve the source refs to commit and tree IDs and find the best merge bases:

```bash
"$SCRIPTS/build-baseline.sh" inspect --git-dir source-construction.git "${BRANCH_ARGS[@]}" | tee baseline-inspect.txt
kv() { sed -n "s/^$1=//p" baseline-inspect.txt; }
MAIN_SOURCE=$(kv MAIN_SOURCE); MAIN_TREE=$(kv MAIN_TREE)
MAINT_SOURCE=$(kv MAINT_SOURCE); MAINT_TREE=$(kv MAINT_TREE)
MERGE_BASE=$(kv MERGE_BASE)
```

`inspect` is read-only and prints `KEY=VALUE` lines. Output from a local rehearsal with diverged tips and one Git LFS file (`asset.bin` is its 126-byte pointer):

```text
OBJECT_FORMAT=sha1
MAIN_REF=refs/heads/main
MAIN_SOURCE=da4b1520feb44552955e0c0ae6ab2a93d86c9367
MAIN_TREE=d78e67e8519c86f268d8b308e102f0b1a61bc993
MAINT_REF=refs/heads/26A
MAINT_SOURCE=e95e8cca3577b268a4f9944c311b86e6f15e9065
MAINT_TREE=36212a9441f8922155a9a2ee7be012c15865ece4
BASE_COUNT=1
MERGE_BASE=3fa3541a5191faa31404ad4ac4f62ed2ef457153
BASE_SOURCE_TREE=44f34abe3512aa747ec9ff24c1637cd9ae898a9d
RELATION=diverged
REPLACE_REFS_IGNORED=0
UNIQUE_BLOBS=6
UNIQUE_BLOB_BYTES=184
MAX_BLOB_BYTES=126
MAX_BLOB_PATH=asset.bin
BLOBS_OVER_100MIB=0
GITLINKS=0
```

`RELATION` is `equal`, `main-ancestor`, `maint-ancestor`, or `diverged`, and selects the topology in §2. `no-merge-base` and `multiple-merge-bases` exit `1`: stop rather than choosing an arbitrary base. The legacy `main`/`maint` output labels correspond to the base and development roles. Both subcommands now require explicit names; existing callers can pass `--main-branch` and `--maint-branch` instead of the new aliases. Both stop on a shallow repository or `info/grafts`. Blob statistics cover the selected trees.

Record the output and have the owners approve `MAIN_SOURCE`, `MAINT_SOURCE`, and the merge-base decision. The build re-resolves the refs and stops if they moved. `git merge-base --fork-point` is not a substitute for a durable common ancestor; it may depend on reflog information.

### 6.4 Decide the minimum new graph

Document the selected base commit/tree and both baseline tree IDs. Review the trees that will be published for required content and large files:

```bash
"$SCRIPTS/rank-blobs.sh" --git-dir source-construction.git --limit 50 -- \
  --no-walk "$BASE_REF" "$DEV_REF" "$MERGE_BASE"
git --git-dir=source-construction.git ls-tree -r --long "$MERGE_BASE^{tree}"
git --git-dir=source-construction.git ls-tree -r --long "$MAIN_TREE"
git --git-dir=source-construction.git ls-tree -r --long "$MAINT_TREE"
```

The new graph contains only the selected baseline tree(s) and the minimum commit nodes required by the source-tip relationship (plus any objects those trees need). It will not retain intermediate historical commits. If a disallowed large object is present in any selected tree, first create an approved cleaned tree by removing or replacing that content in a controlled working tree; verify the new current state with product owners. Pass a cleaned tree to the build with `--main-tree`, `--maint-tree`, or `--base-tree`; the manifest records both the source tree and the override. Filtering a current tree changes its contents and must not be hidden as a cleanup detail.

Also look for content that still depends on the archive. A root `.lfsconfig` can send Git LFS traffic to the archive's endpoint. `.gitmodules` URLs can point at the archive's organization, and relative URLs such as `../shared-lib.git` resolve against the new repository's URL. Workflows, build files, and documentation can name the archive repository. Decide for each hit whether to change it in a cleaned tree or approve it; §10 rechecks the published repository.

```bash
for t in "$MAIN_TREE" "$MAINT_TREE"; do
  for path in .lfsconfig .gitmodules; do
    if git --git-dir=source-construction.git cat-file -e "$t:$path" 2>/dev/null; then
      git --git-dir=source-construction.git show "$t:$path"
    fi
  done
done
git --git-dir=source-construction.git grep -n -F -e "$SOURCE_REPO" "$MAIN_TREE" "$MAINT_TREE" ||
  { status=$?; test "$status" -eq 1; }
```

The archive backup and construction mirror intentionally retain the original source refs/objects. Do not prune or rewrite either mirror. Publish only the two explicit migration refs to a fresh target; validate object reachability and size by taking a fresh mirror of the target after publication.

### 6.5 Build the baseline commits locally

Build only after the owners approve the inspected commits. `build` writes only to the construction mirror; it never modifies the archive backup or the source remote.

```bash
"$SCRIPTS/build-baseline.sh" build --git-dir source-construction.git "${BRANCH_ARGS[@]}" \
  --main-commit "$MAIN_SOURCE" --maint-commit "$MAINT_SOURCE" \
  --approval CHG-1234 --operator "Migration Operator" \
  --manifest lean-baseline-manifest.json
```

Output from the same rehearsal:

```text
RELATION=diverged
BASE_NEW=e08b4db82a0fd742bb30a3c020b6c0b2a236d8d4
MAIN_NEW=b8006e9cf24fe36d612e5034631cb57f54b73820
MAINT_NEW=257c5be3043f4c6f92aa75b0e61c41f5aab17f62
MANIFEST=lean-baseline-manifest.json
```

`build` performs these steps. Validation failures before the ref transaction create no refs; an I/O failure writing the manifest after that transaction can leave construction refs, which must be reconciled before rebuilding:

1. Re-resolves the source refs and stops if either differs from the approved full commit ID (drift).
2. Refuses shallow repositories and `info/grafts`, and ignores replacement refs.
3. Requires exactly one best merge base and builds the topology for the tip relation (§2): one commit for equal tips, two for an ancestor pair, three for diverged tips.
4. Writes each commit with `git commit-tree` and records provenance as trailers: `Source-Ref`, `Source-Commit`, `Source-Tree`, `Baseline-Tree`, `Migration-Approval`, and `Migration-Operator`.
5. Checks the new trees, merge base, and ancestry, then creates construction refs for the shared `BASE` and both named branches in one atomic, create-only ref transaction.
6. Writes the manifest (schema `lean-baseline-manifest/v1`): object format, relation, source commits and trees, the source merge base, new commits and trees, tree overrides, signing state, construction refs, and the exact `target_refs` to publish. It refuses to overwrite an existing manifest.

Author and committer identity come from `GIT_AUTHOR_*`/`GIT_COMMITTER_*` or Git config; set approved values, and set `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE` too if the build must be reproducible. The new commits do not carry source authorship or signatures. If a `required_signatures` rule will apply to the target branches, including one inherited from an organization or enterprise ruleset, sign with `--sign` (configured key) or `--signing-key KEY`; `publish-baseline.sh` refuses to push unsigned commits into such a rule. Commit-metadata rules, such as committer-email or message patterns, also apply to these commits. Confirm the target host supports the object format before building.

Inspect the result:

```bash
git --git-dir=source-construction.git log --graph --format='%h %s%n%(trailers)' \
  "refs/migration/heads/$BASE_BRANCH" "refs/migration/heads/$DEV_BRANCH"
jq . lean-baseline-manifest.json
```

To rebuild, for example after the owners approve a newer source tip, remove the construction refs and archive the old manifest first:

```bash
git --git-dir=source-construction.git for-each-ref --format='delete %(refname)' refs/migration/ |
  git --git-dir=source-construction.git update-ref --stdin
```

A new root commit does not automatically eliminate large blobs that are present in the approved current trees.

### 6.6 Pre-publication gates

Deleting refs after a push does not prove that the hosted objects have been removed. Before cutover, a new empty target is the recovery boundary if publication must be restarted; retain evidence before deleting/recreating a rehearsal target (§14). Clear these gates before publishing and record the evidence. `publish-baseline.sh` enforces the gates marked *(script)* in its preflight.

| Gate                                             | Why it matters                                                                                                                                                                                                                                                                                                                                | Check                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Target identity *(script)*                       | Checking one repository's Actions permissions or rules does not protect a push to a different repository.                                                                                                                                                                                                                                     | `--target-url` must exactly match a canonical HTTPS/SSH clone URL returned for `--target-host` and `--target-repo` (also accepting the `ssh://` form). The script rejects redirected API identities, HTTP Git redirects, and `url.*.insteadOf`/`pushInsteadOf` settings affecting the target. Git and LFS publication use that checked repository; a different `--target-lfs-url` is rejected. Use canonical URLs and stable Git configuration throughout the publication window. |
| Target is new and empty *(script)*               | A repository created with a README, license, or `.gitignore` already has a commit, and an existing branch cannot take a new root commit without a force push.                                                                                                                                                                                 | Create the repository without initial files. A successful `git ls-remote "$TARGET_URL"` prints nothing. The script checks again immediately before pushing and aborts on lookup failure; it never treats an error as an empty target. Empty-ref leases prevent updates to branches created concurrently.                                                                                                                                                                          |
| Target is not archived *(script)*                | Archived repositories are read-only.                                                                                                                                                                                                                                                                                                          | `gh api --hostname "$TARGET_HOST" "repos/$TARGET_REPO" --jq .archived` prints `false`.                                                                                                                                                                                                                                                                                                                                                                                            |
| GitHub Actions disabled on the target *(script)* | The first push can run workflows before secrets, environments, runners, and protections exist. A workflow referencing a missing environment can create it without protection rules ([managing environments](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)). | Verify that `gh api --hostname "$TARGET_HOST" "repos/$TARGET_REPO/actions/permissions" --jq .enabled` prints `false`. Neither operator path uses `--allow-actions-enabled`. Re-enable only under approval after §6.8 and parity (§9).                                                                                                                                                                                                                                             |
| Inherited rules reviewed *(script)*              | Organization and enterprise rulesets can apply immediately and reject publication.                                                                                                                                                                                                                                                            | Repeat the [two-branch rules check](#publication-blockers-check-before-construction) and owner review. The script requires `--rules-reviewed` when any active branch rule applies and always rejects an unsigned build under `required_signatures`.                                                                                                                                                                                                                               |
| Push and file limits *(script)*                  | GitHub rejects a push above 2 GB and any file above 100 MiB.                                                                                                                                                                                                                                                                                  | The script measures the pack with `git pack-objects` (ceiling `--max-push-bytes`, default 2,000,000,000 bytes) and lists blobs above 100 MiB. If either check fails, build cleaned trees that move the files to Git LFS or out of the repository (§6.4).                                                                                                                                                                                                                          |
| Git LFS endpoint *(script)*                      | `git lfs push` uploads to whatever endpoint Git LFS resolves, and a committed `.lfsconfig` can point that at the archive or elsewhere.                                                                                                                                                                                                        | The script detects LFS from `filter=lfs` in any `.gitattributes`, requires `git-lfs`, pins `lfs.url` to the target, and stops on a root `.lfsconfig` that sets an endpoint or fetch filter until owners approve it (`--lfsconfig-reviewed`). Confirm Git LFS is enabled for the target and its LFS storage is sufficient.                                                                                                                                                         |
| Organization apps and webhooks reviewed          | GitHub Apps installed on all repositories of the target organization, and organization webhooks, receive the new repository and its push events from creation.                                                                                                                                                                                | Review `gh api --hostname "$TARGET_HOST" orgs/ORG/installations` and `orgs/ORG/hooks`; record which ones will act on the new repository.                                                                                                                                                                                                                                                                                                                                          |

### 6.7 Publish only approved refs

Run the preflight first; it changes nothing:

```bash
"$SCRIPTS/publish-baseline.sh" --manifest lean-baseline-manifest.json \
  --git-dir source-construction.git \
  --source-url "$SOURCE_URL" --target-url "$TARGET_URL" \
  --target-host "$TARGET_HOST" --target-repo "$TARGET_REPO"
```

Preflight output from the same rehearsal (run against local bare repositories with `--no-api-checks`, which accepts only local filesystem paths and local `file:///` URLs, not hosted repositories):

```text
[2026-11-19T13:27:45Z] Manifest, construction refs, and trees agree.
[2026-11-19T13:27:45Z] Source refs still match the approved commits.
[2026-11-19T13:27:45Z] Target advertises no refs.
[2026-11-19T13:27:45Z] Estimated pack size: 1341 bytes; no blob exceeds 100 MiB.
[2026-11-19T13:27:45Z] LFS in use; uploads are pinned to file:///tmp/lean-rehearsal/target.git.
[2026-11-19T13:27:45Z] DRY RUN: preflight passed; would push 257c5be3043f4c6f92aa75b0e61c41f5aab17f62:refs/heads/26A b8006e9cf24fe36d612e5034631cb57f54b73820:refs/heads/main to file:///tmp/lean-rehearsal/target.git. Re-run with --apply.
```

If rules apply, document the owner review first, then include `--rules-reviewed` in the dry run. After a successful dry run and publication approval, repeat the same arguments with `--apply`. With API checks enabled, the LFS endpoint is the API-returned HTTPS clone URL plus `/info/lfs`, including for an SSH Git target; an explicit `--target-lfs-url` must match it. With `--apply` the script:

1. If the baseline uses LFS, uploads objects reachable from the manifest's construction refs to the pinned target endpoint, including both branch tips and their common baseline. A committed `.lfsconfig` cannot redirect the upload.
2. Rechecks both source tips against the approved commits and checks again that the target advertises no refs. Any lookup failure stops publication.
3. Runs one `git push --atomic --no-follow-tags` with explicit `<oid>:refs/heads/<branch>` refspecs and `--force-with-lease=<ref>:` for each branch. An empty expected value means the ref must not exist; these leases permit creation only, not replacement of existing branches. There is no `--mirror`, wildcard, tag push, or unconditional force.
4. Requires a successful `git ls-remote --refs` on the target to equal the manifest's `target_refs` exactly. A failed post-push listing reports unverified publication, not success; inspect the target before retrying.

What publication does and does not guarantee:

- `--atomic` makes the Git ref update all-or-nothing: if the server rejects either branch, for example because of a ruleset, neither branch is created ([`git push`](https://git-scm.com/docs/git-push)). It does not cover the earlier LFS upload or any later API change. After a failed Git push the target can hold uploaded LFS objects but no refs; delete and recreate the target before retrying if the owners require a clean repository.
- A transport failure can leave the outcome unknown even when the server accepted the atomic update. Inspect the target rather than assuming that a nonzero client exit means nothing was published. Keep source writes frozen, Actions disabled, and target access/configuration stable throughout the operation; these checks are not a lock on either host.
- Exit status `0` from `git lfs push` does not prove that every object reached the target. For example, it exits `0` without uploading anything when the remote is a plain filesystem path. The proof is §10, which downloads every object from the target endpoint and runs `git lfs fsck` on every published commit.
- Neither push copies tags, other branches, `refs/replace/*`, notes, or platform objects.

After publication, set the default branch when the owner approves, and keep the source unarchived until the final gate:

```bash
gh api --hostname "$TARGET_HOST" -X PATCH "repos/$TARGET_REPO" -f default_branch="$BASE_BRANCH" --silent
```

### 6.8 Recreate GitHub configuration and cut over

Run `recreate-config.sh` (§8) without `--apply`, review its inventory and environment plan, and then apply it with target-owner approval. Create every environment the plan marks as blocked manually, with its protections, and rerun. Run `validate-config-parity.sh` (§9) and finish the manual checks in §7. Keep GitHub Actions disabled on the target until parity passes and environment protections are verified, then enable it. Coordinate developer remotes, CI, deployment credentials, OIDC trust, branch policies, status checks, and integrations as one cutover.

### 6.9 Rehearse and measure

Run the local test suite (§17) on the operator machine first. Then repeat the exact steps in an isolated test organization/repository on the real source and target hosts, including a rollback rehearsal (§14); this is the only test of real permissions, rulesets, API versions, and LFS endpoints. Save before/after clone sizes, object counts, ref inventories, script output and reports, parity output, CI results, merge tests, owner sign-offs, and command/API errors. Do not substitute screenshots or a successful push for the acceptance evidence.

## 7. GitHub Configuration and Metadata

Git objects/refs are not the same as GitHub repository settings or product data. A Git push cannot migrate these items. When source and target are in different enterprises or on different hosts (for example two GHE.com subdomains), user accounts, teams, apps, runners, and cloud trust are separate per enterprise: nothing in this table transfers implicitly.

| Area                                                           | Treatment                                                                                                                                           | Notes / evidence required                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Repository identity, visibility, description, homepage, topics | Recreate deliberately.                                                                                                                              | Visibility and name are target-owner decisions; never copy blindly. GHE.com has no public repositories. `recreate-config.sh` (§8) copies description, homepage, topics, and a fixed list of merge/feature settings; it never copies name, visibility, default branch, or archived state.                                                                                                                                                                                                                                                                                                                                                       |
| Default branch                                                 | Set to the approved base branch after it exists (§6.7).                                                                                             | Read the setting back from the target; §9 compares it with the source.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Branch protection and rulesets                                 | Recreate from reviewed policy; validate exact target refs and bypass actors.                                                                        | Rulesets and classic branch protection can layer ([rulesets](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)). Organization and enterprise rulesets apply to the target from creation, including during the baseline push (§6.6). IDs, actor IDs, and enterprise/org scope can differ. `recreate-config.sh` reports repository and inherited ruleset counts; nothing compares them automatically.                                                                                                                                         |
| Permissions, teams, outside collaborators                      | Apply least privilege on the target.                                                                                                                | Team membership and organization policy are not implied by Git history. Recheck team-to-repository grants and inherited org access. GHE.com supports only Enterprise Managed Users, whose usernames carry a hidden enterprise-specific shortcode suffix ([username considerations](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/iam-configuration-reference/username-considerations-for-external-authentication)); across enterprises, map each user and team explicitly.                                                                                                                                             |
| `CODEOWNERS`, `.github/`, workflows                            | Include only approved files in the baseline trees; review owners, action pinning, permissions, reusable-workflow references, and environment names. | The text file migrates as Git content, but its users/teams must exist in the target enterprise, and its enforcement must be validated separately. Reusable workflows and actions referenced as `OWNER/REPO` must be reachable from the target enterprise. On GHE.com, GitHub Marketplace is unavailable, and actions that hard-code `api.github.com` or need GitHub.com resources may not work ([GHE.com feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency)).                                                                         |
| Actions settings and workflow permissions                      | Keep Actions disabled on the target until §6.8 finishes (§6.6); then recreate and review.                                                           | Check allowed actions, fork PR policy, workflow permissions, runner groups and self-hosted runners, required workflows, retention, and concurrency. Not all are repo-level settings or exposed through the same endpoint.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| Environments and protection rules                              | Recreate missing environments with `recreate-config.sh`; create blocked ones manually; reassign reviewers and custom protection rules.              | Environment names are case-insensitive ([managing environments](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)). The script never writes an existing target environment, copies wait timers, typed branch/tag deployment policies, and environment variables to new ones, and blocks environments with required reviewers, other unhandled rules, or custom deployment protection rules (§8). Reviewers, custom protection rule apps, and environment secrets are manual.                                                                                     |
| Secrets and variables                                          | Recreate repository and environment variables as approved; re-enter secrets through a secure owner-approved channel.                                | The [Actions secrets API](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/secrets) exposes secret metadata, not secret values, so equal names do not prove equal values. Organization variables and secrets reach a repository only through the organization's repository-access policy, which must include the new repository. Dependabot and Codespaces secrets use separate APIs that the scripts do not cover.                                                                                                                                                                                                             |
| OIDC and cloud trust                                           | Update every cloud trust policy that names the source.                                                                                              | Cloud providers trust an issuer and a subject (`sub`) claim. The default subject names the repository, and repositories created after July 15, 2026 use an immutable default format with owner and repository IDs (`repo:OWNER@OWNER-ID/REPO@REPO-ID:ref:refs/heads/BRANCH`), so the new repository's subject differs from the source's even with the same name. On GHE.com the issuer is `https://token.actions.SUBDOMAIN.ghe.com`, so a policy for one subdomain does not trust another ([OIDC reference](https://docs.github.com/en/enterprise-cloud@latest/actions/reference/security/oidc)). Test a token from the target before cutover. |
| Webhooks, GitHub Apps, OAuth apps, deploy keys                 | Re-register/re-authorize deliberately.                                                                                                              | Secrets/private keys cannot be safely migrated by this guide; reissue credentials and verify event scope, permissions, callback URLs, and key ownership. Organization-wide app installations and organization webhooks apply to the new repository from creation (§6.6). Apps are registered per enterprise or host; reinstall them on the target.                                                                                                                                                                                                                                                                                             |
| Git LFS                                                        | Migrate only approved LFS objects and verify storage/quota/transfer behavior separately.                                                            | Git LFS payloads are not ordinary Git blobs. `publish-baseline.sh` uploads only objects referenced by the baseline commits, and `verify-lean-repo.sh` proves every one is downloadable from the target (§10). Check `.gitattributes`, `.lfsconfig`, archival policy, and new-repo quota.                                                                                                                                                                                                                                                                                                                                                       |
| Dependabot, secret scanning, code scanning, push protection    | Re-enable/configure per target eligibility and policy; run scans after cutover.                                                                     | Feature availability and default behavior can depend on visibility, organization policy, plan, and host. A scan result is not proof every setting matches.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Issues, PRs, discussions, projects, releases, milestones       | Retain in archive, cross-link, or recreate by explicit product decision.                                                                            | GitHub platform records are not reproduced by branch pushes. PR refs can be service-managed/read-only. Record old-to-new links if recreated.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Wiki, Pages, packages, artifacts, deployments                  | Inventory and decide individually.                                                                                                                  | Separate repos, domains, package registries, secrets, and retention policies may apply. Do not infer transfer from Git history.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Audit logs and integrations                                    | Retain under the source host/org's retention process; reauthorize integrations.                                                                     | Availability and retention depend on plan and enterprise policy.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| Archival state                                                 | Keep source active until acceptance; archive afterward if intended.                                                                                 | Archived repositories become read-only. Verify the target is active and correct before archiving the source.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |

**Manual configuration checklist:** attach an owner, evidence, and disposition to each applicable row before go/no-go. Compare ruleset JSON/policy semantics, bypass actors, branch patterns, required checks, signed-commit requirements, deploy gates, team grants, organization Actions policies, runner access, webhooks, deploy keys, Apps, OIDC trust, Dependabot/security settings, LFS, Pages, packages, issue/PR links, and secrets. Record the results under the ten manual categories that `validate-config-parity.sh` requires (§9), each with one status: `verified`, `approved-difference`, `not-applicable`, or `remediation-pending`. "Not checked" is not parity, and `remediation-pending` fails the validator.

## 8. Configuration Recreation Automation

[`scripts/recreate-config.sh`](scripts/recreate-config.sh) inventories the source configuration and recreates a bounded subset on the target: repository settings, topics, repository Actions variables, and missing environments with their wait timers, deployment branch/tag policies, and environment variables. It reports secret names, organization variable and secret names visible to the source, the webhook count, and repository/inherited ruleset counts for manual handling. It never reads secret values, and it does not copy webhooks, deploy keys, rulesets, reviewers, team grants, OIDC trust, or organization settings.

### Prerequisites and permissions

- Bash 3.2+ (macOS system Bash is sufficient), GitHub CLI, and `jq` 1.6+.
- `gh auth status --hostname HOST` must succeed for the source and target hosts; the script checks both. Hosts default to `$GH_HOST`, then `github.com`; for GHE.com pass `SUBDOMAIN.ghe.com`.
- Source: read access to repository metadata, topics, Actions variables, secret metadata, environments (including their variables, secrets metadata, deployment branch policies, and custom deployment protection rules), webhooks, and rulesets. Organization-level lists need organization access; when they are not readable the inventory shows `"unavailable"`.
- Target: repository administration for settings, topics, variables, and environments.
- API version: `SOURCE_GH_API_VERSION` and `TARGET_GH_API_VERSION`, else `GH_API_VERSION`, else `2026-03-10`. Set a version each host supports; GHES releases support older versions ([API versions](https://docs.github.com/en/enterprise-cloud@latest/rest/about-the-rest-api/api-versions)).

### What it changes

| Item                         | Behavior with `--apply`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Repository settings          | One PATCH with the source values of `description`, `homepage`, `has_issues`, `has_projects`, `has_wiki`, `has_discussions`, `allow_merge_commit`, `allow_squash_merge`, `allow_rebase_merge`, `allow_auto_merge`, `delete_branch_on_merge`, `allow_update_branch`, `web_commit_signoff_required`, `squash_merge_commit_title`, `squash_merge_commit_message`, `merge_commit_title`, and `merge_commit_message`. A `null` description or homepage is sent as `""`, so a stale target value is cleared. A field missing from the source response is listed under `unknown_settings` and not sent. |
| Topics                       | PUT replaces the target list with the source list.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Repository Actions variables | Each source variable is created, or updated when the target has a variable with the same name (compared case-insensitively). Extra target variables are kept.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Environments                 | Handled according to the plan below. A `create` environment gets one PUT with its wait timer and deployment branch policy, one POST per typed branch/tag pattern (the script checks that each response echoes the name and type), and one POST per environment variable.                                                                                                                                                                                                                                                                                                                        |

No repository, variable, or environment is deleted; the topics list is replaced. Environment plan actions, shown for every source environment in the inventory:

| Action                            | When                                                                                                                  | Effect                                                                                               |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `preserve-existing-no-write`      | A target environment has the same name, compared case-insensitively.                                                  | No request is sent for it, so target reviewers and protections stay as they are.                     |
| `blocked-non-ascii-name`          | No match, and the name contains non-ASCII characters.                                                                 | Blocks `--apply`. The script lowercases ASCII only and cannot prove that GitHub has no case variant. |
| `blocked-unsupported-protection`  | The source has a protection rule other than `wait_timer` or `branch_policy`, for example `required_reviewers`.        | Blocks `--apply`.                                                                                    |
| `blocked-custom-rules-unknown`    | The custom deployment protection rules endpoint is unreadable, or its `total_count` does not match the returned list. | Blocks `--apply`.                                                                                    |
| `blocked-custom-protection-rules` | The source has custom deployment protection rules (GitHub App gates).                                                 | Blocks `--apply`.                                                                                    |
| `create`                          | None of the above.                                                                                                    | Created as described.                                                                                |

### Behavior

- The default is a dry run: it prints the inventory JSON (values omitted), warns when Actions is enabled on the target, lists blocked environments, and exits `0` without writing.
- `--apply` asks for the exact confirmation `SOURCE_HOST/OWNER/REPO -> TARGET_HOST/OWNER/REPO`, lowercase, as printed. It then re-reads the target environments and exits `1` with `blocked environments; no changes made` if any environment is blocked. Create blocked environments manually in the target, with their protections, and rerun; the script then preserves them.
- It refuses an archived target and a target that resolves to the same repository as the source. Repositories are identified by host and path from `html_url`, so the check works across hosts.
- Requests are not transactional. Before each environment PUT the script re-reads the target environments and skips any that appeared meanwhile. A failed lookup or malformed response aborts before that PUT; it is never interpreted as "environment absent." Earlier settings or variable writes may already have succeeded. The environment PUT is an upsert, so prevent concurrent environment changes during the apply window. If a run stops after an environment PUT, the next run preserves that partly configured environment; reconcile it manually and keep deployments disabled until §9 passes.
- Pagination uses `per_page=30` for Actions variables (the API maximum) and `per_page=100` elsewhere.
- Variable values are read only to copy them and are never printed or logged.

Run examples:

```bash
"$SCRIPTS/recreate-config.sh" --source "$SOURCE_REPO" --target "$TARGET_REPO" \
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST" | tee recreate-config-dry-run.txt
"$SCRIPTS/recreate-config.sh" --source "$SOURCE_REPO" --target "$TARGET_REPO" \
  --source-host "$SOURCE_HOST" --target-host "$TARGET_HOST" --apply
```

Exit codes: `0` dry run or successful apply; `1` API/runtime failure or blocked plan; `2` invalid arguments or missing prerequisites. A successful run is not proof that all GitHub configuration migrated.

## 9. Configuration Parity Validation

[`scripts/validate-config-parity.sh`](scripts/validate-config-parity.sh) compares a declared set of configuration items between source and target, requires written evidence for every item it cannot read and for ten manual categories, and writes a JSON report. It is read-only apart from the report. Prerequisites, hosts, and API versions are as in §8; it needs read access only.

| Compared item                                                                | Notes                                                                                                                                                                                                                                                             |
| ---------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `repository.<setting>`                                                       | The 17 settings copied in §8, plus `visibility`, `default_branch`, and `archived`.                                                                                                                                                                                |
| `topics`                                                                     | Sorted lists.                                                                                                                                                                                                                                                     |
| `actions.variables.names`, `actions.variables.value.<NAME>`                  | Values are compared in memory and never written to the output or report.                                                                                                                                                                                          |
| `actions.secrets.names-only`                                                 | Names only; values cannot be read.                                                                                                                                                                                                                                |
| `actions.organization_variables.names`, `actions.organization_secrets.names` | Organization variables/secrets the repository can use.                                                                                                                                                                                                            |
| `actions.environments.<name>.*`                                              | Keyed by lowercase name: `presence`, `name`, `wait_timer`, `deployment_branch_policy`, `deployment_branch_patterns`, `protection_rule_types`, `prevent_self_review`, `custom_protection_rules`, `variables.names`, `variables.value.<NAME>`, and `secrets.names`. |

An item that cannot be read on either side is `unknown` for that item only; it never counts as a match and never hides other items. Create a UTF-8 JSON exceptions file reviewed by the accountable owners. It must not contain secret values or variable values. Example with placeholder values:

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

- `intentional_differences` entries need `reason`, `approver`, `reference`, and `date`. Each key covers exactly one item; for a differing variable value use `actions.variables.value.<NAME>`.
- `unknown_evidence` and `manual_checks` entries need `status`, `owner`, `evidence`, `reference`, and `date`. `status` is `verified`, `approved-difference`, `not-applicable`, or `remediation-pending`; `date` is `YYYY-MM-DD`.
- All ten manual categories must be present. Any `remediation-pending` status fails the run.
- A file in the older string-only format exits `2`.

| Manual category                           | Covers                                                                                                  |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `secret_values`                           | Repository and environment secret values re-entered and tested.                                         |
| `environment_protection_and_tag_policies` | Environment reviewers, custom protection rules, and tag rules.                                          |
| `branch_protection_and_rulesets`          | Branch protection and repository, organization, and enterprise rulesets, including bypass actors.       |
| `permissions_and_teams`                   | Team and user grants, outside collaborators, and cross-enterprise identity mapping.                     |
| `webhooks_apps_and_deploy_keys`           | Webhooks and their secrets, GitHub Apps, OAuth apps, and deploy keys.                                   |
| `workflows_and_runners`                   | Actions policies, workflow permissions, runner groups, and required workflows.                          |
| `lfs_security_and_metadata`               | LFS quota and policy, security products, and disposition of issues, PRs, releases, packages, and Pages. |
| `oidc_and_cloud_trust`                    | Cloud trust policies for the target issuer and subject claims.                                          |
| `dependabot_and_codespaces_secrets`       | Secrets stored outside Actions.                                                                         |
| `organization_secret_and_variable_access` | Organization secret and variable repository-access policies that include the target.                    |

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

The report has `matches`, `differences`, `intentional_differences`, `unknown_unresolved`, `unknown_with_evidence`, `manual_checks`, `missing_manual_categories`, `remediation_pending`, `unused_exceptions`, `not_compared`, and `exit_code`. `differences` shows source and target values except for variable values. `unused_exceptions` lists exception keys that matched nothing, which usually means a typo or an outdated entry. `not_compared` names what the script cannot check.

Exit codes: `0` every compared item matches or is approved, every unknown has evidence, and every manual category is recorded without pending remediation; `1` otherwise; `2` usage error, invalid exceptions file, or an API failure on a core endpoint. `0` does **not** mean all settings are equivalent. Attach the report and owner approval to the migration evidence.

## 10. Migration Validation

For each check, record command/output, expected result, operator, timestamp, and corrective action. Do not archive the source on a partial pass.

### 10.1 Automated graph, object, and LFS verification

Take a fresh mirror of the target after publication and run [`scripts/verify-lean-repo.sh`](scripts/verify-lean-repo.sh). It reads the mirror and the manifest and does not write to any remote.

```bash
git clone --mirror "$TARGET_URL" target.mirror.git
"$SCRIPTS/verify-lean-repo.sh" --manifest lean-baseline-manifest.json \
  --repo target.mirror.git --source-commits source-original-commit-oids.txt \
  --lfs-url "https://$TARGET_HOST/$TARGET_REPO.git/info/lfs" \
  --archive-reference "$SOURCE_REPO" --report verify-report.json
```

Output from the local rehearsal used in §6:

```text
PASS   object-format: sha1
PASS   not-shallow: complete history present
PASS   ref-set: refs/heads/26A refs/heads/main
PASS   tree.main: d78e67e8519c86f268d8b308e102f0b1a61bc993
PASS   tree.26A: 36212a9441f8922155a9a2ee7be012c15865ece4
PASS   tree.base: 44f34abe3512aa747ec9ff24c1637cd9ae898a9d
PASS   merge-base: e08b4db82a0fd742bb30a3c020b6c0b2a236d8d4
PASS   single-root: e08b4db82a0fd742bb30a3c020b6c0b2a236d8d4
PASS   commit-count: 3
PASS   ancestry: diverged
PASS   source-commits: manifest source commits are absent
PASS   source-overlap: no target commit appears in 3 source commits
PASS   blob-size: largest blob 126 bytes; 0 blob(s) above 50 MiB
PASS   lfs-fetch: downloaded all referenced objects from file:///tmp/lean-rehearsal/target.git
PASS   lfs-fsck.257c5be3043f4c6f92aa75b0e61c41f5aab17f62: pointers canonical and objects present
PASS   lfs-fsck.b8006e9cf24fe36d612e5034631cb57f54b73820: pointers canonical and objects present
PASS   lfs-fsck.e08b4db82a0fd742bb30a3c020b6c0b2a236d8d4: pointers canonical and objects present
PASS   submodules.b8006e9cf24fe36d612e5034631cb57f54b73820: no gitlinks or .gitmodules
PASS   submodules.257c5be3043f4c6f92aa75b0e61c41f5aab17f62: no gitlinks or .gitmodules
PASS   archive-reference.old-org/large-repo: not found in branch tips
RESULT=pass FAIL=0 REVIEW=0
```

Exit codes: `0` pass; `1` at least one `FAIL`; `2` usage error or unreadable input; `3` no failure but at least one `REVIEW` item. `--report FILE` writes the same results as JSON (schema `lean-verify-report/v1`) and refuses to overwrite an existing file.

| Check                                                     | Class              | Expected result                                                                                                                                                    |
| --------------------------------------------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `object-format`, `not-shallow`                            | Fail               | The mirror uses the manifest's object format and is complete.                                                                                                      |
| `ref-set`                                                 | Fail               | The mirror's refs equal the manifest's `target_refs` exactly: no extra branches, tags, notes, or `refs/replace/*`.                                                 |
| Tree checks for both branch names and the common baseline | Fail               | Each tree equals its approved tree in the manifest.                                                                                                                |
| `merge-base`, `single-root`, `commit-count`, `ancestry`   | Fail               | One best merge base equal to the new base commit, one root, the commit count for the relation (1, 2, or 3), and the approved equal/ancestor/diverged relation.     |
| `source-commits`, `source-overlap`                        | Fail               | No source commit is reachable from the target. Without `--source-commits`, only the manifest's source commits are checked and the result is `REVIEW`.              |
| `blob-size`                                               | Fail above 100 MiB | No blob above GitHub's 100 MiB limit. The detail counts blobs above 50 MiB, GitHub's warning size; rank them with §6.2.                                            |
| `lfs-fetch`, `lfs-fsck.<commit>`                          | Fail               | Every LFS object referenced by any published commit downloads from `--lfs-url`, and `git lfs fsck` passes for every commit.                                        |
| `lfsconfig.<tip>`                                         | Review             | A committed `.lfsconfig` sets an endpoint or fetch filter (`lfs.url`, `lfs.pushurl`, `lfs.fetchinclude`, `lfs.fetchexclude`, or a remote's `lfsurl`/`lfspushurl`). |
| `submodules.<tip>`                                        | Review             | Gitlinks or `.gitmodules` exist. Relative URLs resolve against the new repository's URL. `--submodules-reviewed` records an approved review.                       |
| `archive-reference.<text>`                                | Review             | The literal text (for example the archive's `OWNER/REPO`, or its host when hosts differ) appears in a branch tip.                                                  |

Why the LFS checks are built this way:

- `git lfs fsck` accepts an explicit revision (`HEAD` by default) or a revision range and does not work in a bare repository. A missing object referenced only from the development branch or common baseline would pass a `HEAD`-only check. The script runs it in a temporary non-bare clone for every published commit.
- A committed `.lfsconfig` overrides the remote-derived endpoint, so a fetch or fsck could succeed against the archive. The script sets `lfs.url` to `--lfs-url` in Git config, which takes precedence ([git-lfs-config](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc)), clears LFS fetch filters, and uses an isolated empty `lfs.storage` directory. A shared cache therefore cannot hide missing target payloads.

`source-original-commit-oids.txt` from §6.1 is the right input for `--source-commits` because the backup never has construction refs. A list generated in the construction mirror must exclude them (`git rev-list --exclude='refs/migration/*' --all`); otherwise it contains the new commits and the overlap check fails. Shared tree/blob IDs are expected when they are in the approved baseline snapshots. These checks cover only ref-reachable objects visible to Git; they do not prove GitHub has physically removed every internal or unreachable object.

### 10.2 Functional and manual checks

| Check                              | Command / evidence                                                                                                                                                                                                                                                                                                            | Expected result                                                                                         | If it fails                                                                                              |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Approved content changes           | For each tree override in the manifest, review `git diff --stat <source-tree> <baseline-tree>` and the owner approval.                                                                                                                                                                                                        | Only approved content changes; none hidden as cleanup.                                                  | Rebuild from the approved source tree or obtain approval for the content change.                         |
| Merge and diff behavior            | In a fresh disposable clone, run `git diff "origin/$BASE_BRANCH...origin/$DEV_BRANCH"` and the reverse, then representative merges on throwaway branches.                                                                                                                                                                     | Diffs use the expected base; merges produce expected changes/conflicts.                                 | Revisit the common tree, content and workflow assumptions.                                               |
| Largest blobs / size               | Run §6.2 ranking, `git count-objects -vH`, and `git-sizer` on the source backup and the fresh target mirror.                                                                                                                                                                                                                  | Material reduction against the same measurement method; all remaining large blobs are approved/current. | Identify the source path or current baseline blob; revise scope/content or accept/document the size.     |
| Normal clone                       | Clone the target from a clean directory with no source remote; inspect `git remote -v`, `git count-objects -vH`, refs, and logs.                                                                                                                                                                                              | Only the lean target remote and compact history; no archive remote/config or old commit graph.          | Remove accidental config/ref setup and investigate how historical objects were introduced.               |
| Clone/fetch/pull/push              | On a disposable target clone, test fresh clone, fetch, pull, branch, and push to a temporary permitted branch; delete that branch through the approved process.                                                                                                                                                               | All intended developer operations succeed under target access/rules.                                    | Correct auth, default branch, rules, permissions, and remote configuration; rerun.                       |
| Build, tests, and CI               | Run a representative local build/test; after enabling Actions, run the target's required workflows and deployment validation.                                                                                                                                                                                                 | Required checks pass using target secrets, environments, runners, permissions, and OIDC trust.          | Fix target config or workflow references; do not waive required checks without owner approval.           |
| Configuration parity               | Run §9 and complete the §7 manual matrix.                                                                                                                                                                                                                                                                                     | `validate-config-parity.sh` exits `0`.                                                                  | Recreate, explicitly approve an intentional difference, or record owner/action/evidence before go/no-go. |
| Historical investigation isolation | Follow §11 in a disposable clone; verify `refs/replace/*` are local and target refs unchanged.                                                                                                                                                                                                                                | Archive history is investigable locally; no archive remote can be used to push.                         | Remove the unsafe push remote/config and refetch a clean clone; review the developer procedure.          |
| Detach archive                     | Resolve every `REVIEW` item from §10.1; with no archive credentials, clone, build, fetch LFS, and run tests on both branches. For each branch run `git submodule sync --recursive` and `git submodule update --init --recursive` in a fresh clone, then check `git submodule status --recursive` against the pinned gitlinks. | The lean repository and every nested submodule's pinned commit work without archive access.             | Fix inaccessible pinned commits, relative/absolute URLs, or other hidden dependencies before release.    |
| Repository size                    | Compare the same tool/measurement before and after; retain the report and caveats for server-side inaccessible storage.                                                                                                                                                                                                       | Reduction meets the owners' pre-approved numeric target.                                                | Reassess retained trees, refs, LFS, or the size target; do not claim remote physical deletion.           |

The scripts' regression tests (§17) cover the failure modes these checks are designed to catch. GitHub can retain service-managed refs or unreachable storage outside the Git client's view. These checks establish published/ref-reachable content visible to the client; they cannot prove the platform has physically purged every internal object.

## 11. Historical Investigation Workflow

Historical investigation is opt-in and local-only. Use a disposable clone and dedicated read-only credentials for both repositories. Never add the archive remote to a production automation runner or deployment clone. The remote push URLs and a local pre-push hook below are defense-in-depth only: local configuration/hooks can be changed or bypassed, so read-only credentials are the enforceable permission boundary.

Example workflow for an approved investigator:

```bash
git clone "$LEAN_URL" lean-investigation
cd lean-investigation
git config --local push.default nothing
git config --local remote.origin.pushurl disabled://push-disabled
git config --local core.hooksPath "$(git rev-parse --git-path hooks)"
LEAN_REFS_BEFORE=$(git ls-remote --refs "$LEAN_URL" | sort)
test -z "$(git for-each-ref --format='%(refname)' refs/archive/ refs/replace/)" || {
  printf 'Disposable clone unexpectedly already has archive/replace refs; stop.\n' >&2
  exit 1
}
cat >"$(git rev-parse --git-path hooks)/pre-push" <<'HOOK'
#!/bin/sh
printf 'Push disabled in historical investigation clone.\n' >&2
exit 1
HOOK
chmod 700 "$(git rev-parse --git-path hooks)/pre-push"
git remote add archive "$ARCHIVE_URL"
git config --local remote.archive.pushurl disabled://push-disabled
git fetch --no-tags archive \
  '+refs/heads/*:refs/archive/heads/*' \
  '+refs/tags/*:refs/archive/tags/*'
```

Configure Git's credential helper to return only credentials with read access to these repositories; do not use an account/token that can write. When the archive is on another host, the investigator needs a read-only credential for each host. Push URLs use an invalid local-only helper scheme and the hook blocks normal pushes. These safeguards are not tamper-proof; users who can change local configuration or bypass hooks can remove them. Fetching into `refs/archive/*` intentionally brings archive objects into this local clone. For a required commit that is not on an advertised branch/tag, fetch only a specific approved ref if the host allows it; do not assume GitHub permits fetching service-managed PR refs. Git LFS downloads from `origin` (the lean repository) by default in this two-remote clone ([git-lfs-config](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc) `remote.lfsdefault`), and the lean repository does not hold historical LFS objects. Before checking out archive content that uses LFS, explicitly fetch objects for the corresponding source ref, e.g. `git lfs fetch archive "refs/archive/${BASE_REF#refs/}"` for the fetched base source branch.

Map a new baseline commit to its documented source commit only if the two trees are known to correspond:

```bash
NEW_BASELINE=<new-baseline-commit>
OLD_SOURCE=<old-source-commit>
git replace "$NEW_BASELINE" "$OLD_SOURCE"
git log --graph --oneline "refs/remotes/origin/$BASE_BRANCH"
git blame <path>
```

This is a local view aid, not a portable mapping of every rewritten commit. `git replace` affects object lookup, so commands such as `git log`, `git blame`, and `git rev-list` can show the replaced-in archive history. Inspect results carefully and use `GIT_NO_REPLACE_OBJECTS=1` to view the un-replaced lean graph. Git documents separate exceptions for reachability traversal, transfer, and `fsck`; do not infer from those exceptions that normal history-inspection commands cannot traverse the replacement graph. This is not an archival or merge mechanism.

Capture the replacement ref created by this procedure and clean up only that ref and this procedure's custom archive namespace:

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

The final command should produce no refs, and the lean remote-ref comparison must be unchanged. The archive remote's `pushurl` is removed with that remote; the lean remote remains push-disabled. Discard this disposable investigation clone rather than converting it into a normal development clone. If local historical objects should be removed, reclone the lean repository rather than running aggressive cleanup in a shared developer repository. Verify that a separate clean clone builds and tests without archive access. Avoid merging old source branches into the new repo: that can reintroduce the old graph; port approved fixes with reviewed patches or cherry-picks and confirm the resulting target history.

## 12. Governance and Anti-Bloat Controls

Controls should be layered; no single `.gitignore`, push rule, or periodic report guarantees a lean repository.

| Control                                                                                                                                               | Risk addressed                                                                | Type                                    | Enforcement location                                             | GitHub native or process/automation                                                                                                                                       |
| ----------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | --------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Store generated outputs, dependencies, logs, datasets, archives, caches, and build artifacts outside Git; use artifact/object storage with retention. | High-churn/large blobs and credentials entering history.                      | Preventive                              | Development standards, CI artifact store, package/data platform. | Primarily process/platform architecture; GitHub Actions artifacts/packages may help but retention, plan, and visibility must be configured.                               |
| Use Git LFS only for intentionally versioned large binary assets; document ownership, quota, retention, backup, and clean-up.                         | Large binary revisions duplicated in Git packs.                               | Preventive                              | `.gitattributes`, Git LFS client, repository billing/monitoring. | Git LFS is supported; quotas/bandwidth and workflows are plan-specific. LFS does not make the pointer/history disappear or make every binary suitable for source control. |
| Maintain language/tool-specific `.gitignore` and review exceptions.                                                                                   | Accidental local/build output commits.                                        | Preventive                              | Repository root and developer tooling.                           | Git feature; ignore rules do not remove files already tracked or prevent deliberate force-adds.                                                                           |
| Require pull requests, reviews, signed commits/status checks where appropriate, and restrict bypass.                                                  | Unreviewed policy changes and unapproved large-file additions.                | Preventive                              | Branch protection/rulesets and team policy.                      | Native rulesets/protection where available; availability and enforcement depend on plan/repo visibility.                                                                  |
| Use ruleset push rules for restricted paths/extensions/file sizes when supported, scoped, and tested.                                                 | Large or prohibited files pushed to protected refs.                           | Preventive                              | GitHub rulesets at push/branch policy layer.                     | Native capabilities exist for eligible plans/scopes; do not assume they apply to every private/internal repo or all refs. Validate exact target host/plan docs.           |
| Add pre-commit/pre-push checks for generated files and configured size thresholds.                                                                    | Developer accidentally introducing bloat before review.                       | Preventive                              | Local hooks/dev tooling.                                         | Process/automation, not a security boundary: users can bypass local hooks.                                                                                                |
| CI scans proposed commits/PR diffs for disallowed paths, blob sizes, and LFS pointers.                                                                | Oversized/inappropriate files missed locally.                                 | Detective (may block if required check) | Required CI workflow and ruleset/status check.                   | Custom automation; CI only protects refs if enforcement is required and bypass is constrained.                                                                            |
| Periodically measure repo size, reachable object counts, largest blobs, refs/branches/tags, LFS storage/bandwidth, and growth rate.                   | Slow cumulative growth or hidden reachable refs.                              | Detective                               | Scheduled workflow or owner-operated report.                     | Custom process/automation; `git-sizer`, `count-objects`, API/billing dashboards can inform it.                                                                            |
| Define branch/tag lifecycle owners, expirations, release retention, and exception approval.                                                           | Stale refs retaining unwanted history.                                        | Preventive/detective                    | Repository policy, rulesets, scheduled audits.                   | Some ref restrictions are native; expiration and approvals often require process/automation.                                                                              |
| If bloat is found, make a separately approved rewrite/new-baseline migration and keep backups.                                                        | Existing history cannot be reduced by merely deleting a file in a new commit. | Corrective                              | Dedicated migration runbook and change control.                  | Git operation plus platform coordination; not an automatic GitHub cleanup.                                                                                                |

GitHub documents native push-ruleset restrictions for file paths, path lengths, extensions, and file sizes; they apply to every push in supported private/internal repository and fork-network scopes, subject to plan and host availability. Rulesets layer with branch protection, with the most restrictive applicable rule enforced. These push rules are preventive controls at push time; CI scanning is detective after a push unless a required check gates merge. Check the [current ruleset documentation](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) for the target host. Do not claim that `.gitignore`, local hooks, or an optional CI workflow is enforced by GitHub against all pushes.

## 13. Risks and Limitations

- **Rewritten identity:** the new branch tip IDs, commit signatures, tags, and ancestry differ from source. External references to old SHAs remain references to the archive.
- **Synthetic ancestry semantics:** the new common ancestor is a deliberately constructed integration baseline, not a claim that `M'` or `A'` descend from old source commits. Teams must validate merge behavior, release tooling, and any automation that interprets commit age or ancestry.
- **Current tree retention:** blobs in either selected tip or the common baseline remain necessary unless those snapshots are changed. Removing old refs alone cannot remove an object still used by a required tree.
- **GitHub hidden/platform refs:** service-managed refs and server object collection are not fully controllable through ordinary Git. Use a fresh target and report only what is verifiable.
- **Secrets:** API listing cannot validate secret values. Re-enter and test with owners; never export values.
- **Configuration API gaps:** some settings are plan-, host-, organization-, or enterprise-scoped, or not exposed to the authenticated API identity. Treat absent API data as unknown, not as false/equivalent.
- **Git LFS:** pointer files and LFS content require separate inventory/transfer/verification. A normal Git object-size report excludes external LFS payload usage.
- **Repository host/version:** GitHub.com, GHE.com, and GHES differ. Confirm endpoint/API version, permission model, ruleset support, security feature availability, and object format with the target platform owner.
- **Cross-host migration:** when source and target are in different enterprises or on different GHE.com subdomains, user accounts, teams, GitHub Apps, runners, and the OIDC issuer all differ. Map each one explicitly; nothing carries over by name.
- **History-dependent tooling:** tools that read tags or long history, such as `git describe` versioning, changelog generators, blame-based ownership reports, and release automation, see only the new baseline. Seed the required tags deliberately or change the tooling before cutover.
- **Non-transactional publication:** `git push --atomic` makes the two branch updates all-or-nothing, but the earlier LFS upload and the later API configuration are separate steps. A failure between them leaves partial state; the clean recovery before cutover is deleting and recreating the target.
- **Auto-created environments:** if Actions runs on the target before §8 completes, a workflow that references a missing environment creates it without protection rules, and `recreate-config.sh` then preserves that unprotected environment. Keep Actions disabled until parity passes (§6.6).
- **Developer clones:** old clones can reintroduce history by pushing old refs or merging archived branches. Communicate a fresh-clone cutover; protect target refs and monitor initial pushes.
- **Cutover drift:** commits between baseline approval and cutover make snapshots stale. Freeze or recapture exact refs, then rebuild and retest.
- **Source archival:** archive mode is read-only and may affect settings/operations. Do not archive until all gate checks pass and source owner approves.

## 14. Rollback and Cutover

### Go/no-go sequence

1. Rehearse the full construction and config process using test repositories with representative refs, settings, LFS, Actions, and branch policies.
2. Agree on exact baseline commits/trees and freeze or coordinate source writes.
3. Build and validate the baseline locally, prepare the empty target with Actions disabled, and review the configuration plan; keep the source active and unchanged.
4. Obtain approval to publish from the rehearsal, baseline, and preflight evidence.
5. In the announced cutover window, verify the frozen source tips, publish only approved refs, recreate and validate configuration, then enable approved automation and run smoke tests. Complete the acceptance checks and owner/security/CI/deployment approvals before directing developer writes to the target.
6. Observe real clone/fetch/push/build/deploy workflows. Keep the old source available as read-only only after acceptance; archive only after owners sign off.

### Rollback

Before cutover, while no one works in the target, roll back by deleting the target repository, recreating it empty, and starting again from §6.5 or §6.7. Force-pushing does not remove objects that were already published; the clean way to remove them is deleting and recreating the repository.

After cutover and before source archival, rollback is to stop target writes, announce the decision, restore developer/automation remotes to the still-active source, and reconcile any target-only commits with owners. Do not force-push target work back into the old source. Capture a target mirror and its platform config evidence before resetting direction.

After source archival, rollback requires an authorized owner to unarchive the source (if allowed by policy), restore integrations/branch controls, and reconcile post-cutover changes. Because baseline history was rewritten, do not pretend target SHAs are source SHAs; use reviewed patches/cherry-picks and record the mapping. Preserve both repositories until reconciliation and final approval are complete.

The rollback artifact set must include the verified source mirror and LFS backup, source/target ref inventories, baseline manifest, target mirror, configuration inventory/parity report, approvals, integration change list, and tested rollback commands. Store secrets separately in the approved secret manager; the rollback record must not contain secret values.

### Rollback rehearsal

Rehearse rollback as part of §6.9, on the rehearsal repositories:

1. Publish the rehearsal target, apply its configuration, and push a distinct target-only commit on each approved target branch as developers would after cutover.
2. Block target writes, capture both target branch tips, switch a test clone and a test CI job back to the source, and port each target-only change using the manifest's mapping (`source.main.branch` to `source.main.ref`, `source.maintenance.branch` to `source.maintenance.ref`). If a frozen ref is not a writable branch, obtain owner confirmation of the correct destination. Use reviewed patches/cherry-picks, record old/new SHAs, and do not merge synthetic history into the source.
3. Confirm that both source branches contain their reconciled changes and build and deploy again with the original configuration and credentials.
4. Delete and recreate the rehearsal target. Step 2 moved the rehearsal source, so build a new manifest from its current tips (`publish-baseline.sh` stops on drift), publish again, and run `verify-lean-repo.sh`.
5. Record the duration of each step and the exact commands in the rollback artifact set.

## 15. Acceptance Checklist

Archive the historical repository only when all applicable items are checked and evidence is attached:

- [ ] Full source mirror and all LFS payloads needed for archival recovery are backed up, separately stored, and verified readable; GitHub metadata/configuration limitations are documented.
- [ ] Owners approved both source refs and their mapped target names, exact baseline OIDs/trees, single common-base decision, target content, and rewritten-history consequences.
- [ ] The local test suite (§17) passed on the operator machine with no skipped tests, and the full procedure, including rollback, was rehearsed on the real source and target hosts (§6.9, §14).
- [ ] Pre-publication gates (§6.6) are recorded: target created empty, not archived, Actions disabled, inherited rules reviewed, push and file limits, LFS endpoint, and organization apps and webhooks.
- [ ] Both target trees match approved baselines; target commits and synthetic common ancestor match the migration manifest.
- [ ] `verify-lean-repo.sh` on a fresh target mirror reports `RESULT=pass`, or every `REVIEW` item has an owner-approved disposition; its JSON report is attached. This covers ref set, trees, merge base, ancestry, source-commit absence, blob sizes, and Git LFS objects for every published commit.
- [ ] In a fresh clone, three-dot diffs and representative merges between the two approved branches behave as expected.
- [ ] Only approved branches/tags/refs exist; no source mirror refs, accidental PR refs, or `refs/replace/*` were pushed.
- [ ] Reachable object and largest-blob analysis shows no unapproved historical objects; repository-size reduction meets the pre-approved measured threshold.
- [ ] Normal clone/fetch/pull/push/branch workflows work without archive access; build, test, required CI, and deployment smoke tests pass.
- [ ] GitHub settings are recreated; `validate-config-parity.sh` exits `0` with all ten manual categories recorded and none `remediation-pending`. GitHub Actions on the target was enabled only after that.
- [ ] OIDC trust policies accept the target's issuer and subject claims, and a test token from the target was accepted.
- [ ] Secrets have been securely recreated and tested by their owners; organization secret access rules include the new repository where intended. No secret value was copied into migration artifacts.
- [ ] Governance controls (storage policy, LFS policy, ignore rules, reviews/rulesets, checks, monitoring, ref lifecycle) are active and tested, or explicit exceptions are approved.
- [ ] Optional historical investigation is tested in a disposable clone; archive access and replacement refs are absent from ordinary clones; removing the archive connection leaves the lean repository operational, including `.lfsconfig`, submodule URLs, workflows, and build files.
- [ ] Rollback artifacts and contacts are confirmed; source remains available until acceptance; source owner has approved the final read-only/archive transition.

The source must remain unarchived until every mandatory integrity and cutover gate above passes, including baseline and ancestry correctness, refs/objects, the measured size target, required workflows, parity dispositions, governance, tested investigation, and rollback readiness. Approved intentional configuration differences and documented manual remediation/validation are dispositions, not waivers of these gates; unresolved actions required to satisfy a gate are **no-go**. "The push succeeded" or "the target looks smaller" is not acceptance.

## 16. References

### Supplied cleanup guidance

- [GitHub Enterprise Migrations: Repository cleanup](https://github.github.com/enterprise-migrations/#/./clean-up-repositories/index?id=repository-cleanup)
- [Repository cleanup page Markdown source](https://github.github.com/enterprise-migrations/clean-up-repositories/index.md)

### Official Git documentation

- [`git commit-tree`](https://git-scm.com/docs/git-commit-tree) — creating commits from trees and explicitly chosen parents.
- [`git merge-base`](https://git-scm.com/docs/git-merge-base) — best common ancestors and `--all`.
- [`git replace`](https://git-scm.com/docs/git-replace) — replacement refs, graft deprecation, reachability/transfer caveats.
- [`git clone`](https://git-scm.com/docs/git-clone) and [`git push`](https://git-scm.com/docs/git-push) — clone/fetch and publication behavior.
- [`git bundle`](https://git-scm.com/docs/git-bundle) — portable Git object/ref bundles; not GitHub metadata or LFS backup.
- [`gitmodules`](https://git-scm.com/docs/gitmodules) — submodule URLs, including relative URLs resolved against the superproject's remote.
- [`git fsck`](https://git-scm.com/docs/git-fsck), [`git rev-list`](https://git-scm.com/docs/git-rev-list), and [`git count-objects`](https://git-scm.com/docs/git-count-objects) — object/ref diagnostics and size measurement.
- [`git filter-branch`](https://git-scm.com/docs/git-filter-branch) and [`git-filter-repo`](https://github.com/newren/git-filter-repo) — legacy history filtering warning and the separately maintained history-rewrite tool. Review the tool's current safety guidance before use.

### Official Git LFS documentation

- [`git lfs push`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-push.adoc), [`git lfs fetch`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-fetch.adoc), and [`git lfs fsck`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-fsck.adoc) — upload, download, and integrity checks.
- [`git lfs config`](https://github.com/git-lfs/git-lfs/blob/main/docs/man/git-lfs-config.adoc) — endpoint selection, `.lfsconfig` precedence, and `remote.lfsdefault`.

### Official GitHub documentation

- [REST API: repositories](https://docs.github.com/en/rest/repos/repos), [rules](https://docs.github.com/en/rest/repos/rules), [branch protection](https://docs.github.com/en/rest/branches/branch-protection), [Actions variables](https://docs.github.com/en/rest/actions/variables), [Actions secrets](https://docs.github.com/en/rest/actions/secrets), [environments](https://docs.github.com/en/rest/deployments/environments), [deployment branch policies](https://docs.github.com/en/rest/deployments/branch-policies), [repository webhooks](https://docs.github.com/en/rest/webhooks/repos), and [deploy keys](https://docs.github.com/en/rest/deploy-keys/deploy-keys).
- [REST API pagination](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api) and [REST API versioning](https://docs.github.com/en/rest/about-the-rest-api/api-versions).
- [Removing sensitive data from a repository](https://docs.github.com/en/enterprise-cloud@latest/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) — includes pull-request ref/clone cautions. The exact support path and API behavior depend on GitHub product/host.
- [About repository rulesets](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) — supported rules, scoping, and interaction with branch protection; verify plan/visibility availability for the target.
- [GitHub Actions secrets](https://docs.github.com/en/actions/security-guides/encrypted-secrets) and [using secrets in workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets) — secret handling and repository access policies.
- [Archiving repositories](https://docs.github.com/en/repositories/archiving-a-github-repository/archiving-repositories) and [backing up a repository](https://docs.github.com/en/repositories/archiving-a-github-repository/backing-up-a-repository).
- [About Git Large File Storage](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage) and [managing LFS objects in repository archives](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/managing-git-lfs-objects-in-archives-of-your-repository).
- [Repository limits](https://docs.github.com/en/enterprise-cloud@latest/repositories/creating-and-managing-repositories/repository-limits) and [about large files on GitHub](https://docs.github.com/en/enterprise-cloud@latest/repositories/working-with-files/managing-large-files/about-large-files-on-github) — the 2 GB push limit and the 50 MiB warning and 100 MiB block for files; consult current limits for the target host.
- [REST API: Actions permissions](https://docs.github.com/en/enterprise-cloud@latest/rest/actions/permissions), [custom deployment protection rules](https://docs.github.com/en/enterprise-cloud@latest/rest/deployments/protection-rules), [organizations](https://docs.github.com/en/enterprise-cloud@latest/rest/orgs/orgs), and [organization webhooks](https://docs.github.com/en/enterprise-cloud@latest/rest/orgs/webhooks).
- [Managing environments for deployment](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) — case-insensitive names and environments created by workflows.
- [OpenID Connect reference](https://docs.github.com/en/enterprise-cloud@latest/actions/reference/security/oidc) — subject claims, the immutable subject format, and the GHE.com issuer.
- [About GitHub Enterprise Cloud with data residency](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/about-github-enterprise-cloud-with-data-residency), [feature overview](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/feature-overview-for-github-enterprise-cloud-with-data-residency), [network details for GHE.com](https://docs.github.com/en/enterprise-cloud@latest/admin/data-residency/network-details-for-ghecom), and [username considerations for external authentication](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/iam-configuration-reference/username-considerations-for-external-authentication).

**Evidence boundaries:** Git documentation defines local Git object/ref behavior; GitHub documentation defines documented platform APIs and product features. The recommended synthetic-root topology, owner approvals, validation thresholds, dry-run/apply workflow, and governance controls are engineering recommendations. The scripts in §17 implement those recommendations; their tests run against local Git repositories and a mock `gh`, so they show the script logic is correct but not that a live host behaves the same way. API non-response, a passing partial validator, or a small client clone does not prove a platform setting is equal or a server-side object has been physically erased.

## 17. Scripts and Tests

The automation lives in [`scripts/`](scripts/) and its regression tests in [`tests/`](tests/). The migration shell scripts accept `--help`, run on Bash 3.2+, and require Git, `jq` 1.6+, `git-lfs` when applicable, and `gh` for GitHub API calls. They pass `--git-dir` explicitly. The [playbook](OPERATOR-PLAYBOOK.md) also uses [`branch-inputs.jq`](scripts/branch-inputs.jq) to read v1 or v2 inputs and [`journal.py`](scripts/journal.py) (Python 3) to append non-secret run events.

| Script                                                           | Stage                        | Writes                                                                                              | Exit codes                                                                                                                                            |
| ---------------------------------------------------------------- | ---------------------------- | --------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`rank-blobs.sh`](scripts/rank-blobs.sh)                         | §6.2, §6.4                   | Nothing.                                                                                            | `0` success; `2` usage.                                                                                                                               |
| [`build-baseline.sh`](scripts/build-baseline.sh)                 | §6.3 `inspect`, §6.5 `build` | `build` only: new commits and `refs/migration/*` in the construction mirror, and the manifest file. | `0` success; `1` stop condition or validation failure; `2` usage.                                                                                     |
| [`publish-baseline.sh`](scripts/publish-baseline.sh)             | §6.6, §6.7                   | With `--apply` only: LFS objects and the two branches on the target.                                | `0` preflight passed (and push verified with `--apply`); `1` failure; `2` usage.                                                                      |
| [`verify-lean-repo.sh`](scripts/verify-lean-repo.sh)             | §10.1                        | Optional report file; temporary clones that it deletes.                                             | `0` pass; `1` failure; `2` usage or unreadable input; `3` review needed.                                                                              |
| [`recreate-config.sh`](scripts/recreate-config.sh)               | §6.8, §8                     | With `--apply` only: target settings, topics, variables, and new environments.                      | `0` dry run or successful apply; `1` API/runtime failure or blocked plan; `2` usage or prerequisites.                                                 |
| [`validate-config-parity.sh`](scripts/validate-config-parity.sh) | §9                           | The report file.                                                                                    | `0` parity with evidence; `1` difference, unresolved unknown, or missing/pending manual category; `2` usage, invalid exceptions, or core API failure. |

Run the tests from the repository root with Python 3 (standard library only):

```bash
python3 -m unittest discover -s gh-to-gh-propagation/tests -v
```

The tests build disposable Git and Git LFS repositories in temporary directories, run the scripts under `/bin/bash`, and replace `gh` with [`tests/mock_gh.py`](tests/mock_gh.py), which serves repository state from a JSON file and logs every call. Publication fault tests use [`tests/mock_git.py`](tests/mock_git.py) to inject ref-listing failures and concurrent branch creation, and to route hosted-URL fixtures to local repositories. Nothing contacts a GitHub host. Tests isolate global and system Git config and use fixed identities and dates; a cache-isolation test deliberately supplies its own global LFS storage setting. LFS tests are skipped when `git-lfs` is not installed, and the SSH signing test when `ssh-keygen` is not available; a run that reports skips has not covered those cases.

| Test class            | What it proves                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `RankBlobsTests`      | Paths with spaces, including a leading space, are printed intact; `--limit` is honored.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `BuildBaselineTests`  | Equal, ancestor, and diverged tips produce 1, 2, and 3 commits; criss-cross histories and unrelated tips stop without creating refs; drift, existing construction refs, an existing manifest, and a shallow repository stop the build; a replacement ref does not change the built tree; tree overrides are recorded; SSH-signed commits verify.                                                                                                                                                                                                      |
| `PublishTests`        | A dry run pushes nothing; `--apply` publishes exactly the manifest refs; a second apply fails because the target is not empty; when a server hook rejects `26A`, `main` is not published either; failed target listings never count as empty or verified; create-only leases preserve a concurrently created branch; the pack limit and source drift stop the push; a committed `.lfsconfig` endpoint needs `--lfsconfig-reviewed`.                                                                                                                   |
| `PublishApiTests`     | Enabled Actions, `required_signatures` with unsigned commits, and unreviewed branch rules each stop the push; every API call goes to the target host; mismatched hosts/repos and target URL rewrites stop publication; canonical HTTPS and GHE.com SSH URLs work; hosted targets cannot bypass API checks.                                                                                                                                                                                                                                            |
| `VerifyTests`         | A correct target passes and writes a JSON report; without `--source-commits` the result is review (exit `3`); an extra tag and a leaked source commit fail; a relative submodule URL and an archive reference are review items, and `--submodules-reviewed` clears the submodule item.                                                                                                                                                                                                                                                                |
| `LfsTests`            | Publication uploads LFS objects to the target endpoint, including base-only objects; a missing target object fails even with a populated shared cache; a non-pointer file on `26A` only fails `lfs-fsck`; a committed `.lfsconfig` cannot redirect verification.                                                                                                                                                                                                                                                                                      |
| `RecreateConfigTests` | A case-variant or newly appeared target environment is never written; failed or malformed target environment lookups abort; a `null` description clears the target value; required reviewers, custom protection rules, an unreadable or inconsistent custom-rules response, and a non-ASCII name each block `--apply` with no writes; cross-host creation copies typed patterns and environment variables, never logs values, and pages variables with `per_page=30`; dry runs write nothing; an archived target and the same repository are refused. |
| `ParityTests`         | Matching configuration passes; an unreadable field does not hide an environment difference; variable values never appear in output or report; the exceptions schema is enforced (string-only format exits `2`, missing or pending categories fail); unknown evidence and unused exceptions are reported.                                                                                                                                                                                                                                              |

Limits: the mock implements only the endpoints and fields the scripts use, with GitHub's documented shapes; it is not GitHub. It cannot show real permission errors, ruleset enforcement, API version differences, rate limits, or LFS server behavior. Rehearse on the real source and target hosts (§6.9) before production.

## 18. Copilot-guided execution

The repository includes a [clean-cut-migration agent skill](../.github/skills/clean-cut-migration/SKILL.md) that uses these scripts as its execution backend. Open this tooling repository in GitHub Copilot and request: `Use the clean-cut-migration skill to guide me through a rehearsal.` For an interrupted operation, request `Use the clean-cut-migration skill to resume the run at <run-directory>.` In Copilot CLI, the skill can also be selected by its `/clean-cut-migration` name; use `/skills` to inspect available skills.

The skill collects source/target identities, branch names, API versions, ownership, and acceptance criteria; proposes non-secret file-based inputs; and requests approval before target preparation, publication, configuration changes, automation, cutover, or archival. It executes the existing scripts, interprets their results, and preserves resumable evidence under `gh-to-gh-propagation/.migration-runs/<run-id>/` by default, with optional path overrides. That directory is Git-ignored, not encrypted; use the approved storage and retention controls. Credentials and secret values never belong in the input or evidence files.

The skill is an operator interface, not a new migration implementation or an unattended approval mechanism. It does not grant tool permissions, replace owner sign-off, or turn a local mock rehearsal into proof of hosted behavior. The [input template](../.github/skills/clean-cut-migration/templates/inputs.json), [manual-evidence template](../.github/skills/clean-cut-migration/templates/config-exceptions.json), and [execution reference](../.github/skills/clean-cut-migration/references/execution.md) describe its contract. Only the agreed scope is complete when the acceptance criteria in §15 are satisfied.
