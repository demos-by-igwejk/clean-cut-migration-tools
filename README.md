# Clean-cut migration tools

Move active development of a large GitHub repository to a new, lean repository, and keep the source unchanged as the historical archive. Select the branches to publish and their default. The tools build a new graph from approved trees that preserves the relationships among those tips, then check the target's refs, content, ancestry, Git LFS objects and configuration.

## What moves and what stays

- **Moves:** one new commit per distinct selected tip or retained merge base, its approved tree and the Git LFS objects those trees reference. Only mapped target heads are published. `recreate-config.sh` copies repository settings, topics, Actions variables and missing environments.
- **Stays in the archive:** the old commits and their IDs, tags and other branches, plus issues, pull requests, releases and similar records unless the owners decide to recreate them.
- **Set up by owners on the target:** secrets, rulesets, team access, webhooks, apps, OIDC trust, environment reviewers and the rest of the [configuration checklist](gh-to-gh-propagation/README.md#7-github-configuration-and-metadata).

## Choose an interface

| Interface | Start a rehearsal | Resume or hand off | Roll back |
|---|---|---|---|
| [Operator playbook](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md) | Start at [step S1](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#start-a-run) and run each numbered step's Bash commands against an approved disposable target. No agent is needed. | Open the existing run directory and follow [steps R1 to R5](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#resume-a-run-or-switch-interfaces). | Load the run with steps R1 to R5, then follow [steps X1 to X11](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#roll-back-a-migration). |
| [Agent skill](.github/skills/clean-cut-migration/SKILL.md) | In this checkout, ask Copilot to rehearse a clean-cut migration, then supply the inputs and approve each gate. | Ask Copilot to resume the migration and give it the run directory. | Ask Copilot to roll back the migration and give it the run directory. |

Both interfaces keep the inputs, checkpoint, journal and reports in the same run directory, `gh-to-gh-propagation/.migration-runs/<run-id>/`, so a run can switch between them. To hand over, share the run directory's location; never share credentials or secret values. The skill follows the playbook's steps, so the two are [maintained together](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#playbook-and-skill).

## Before you start

- Agree on one or more target names, for example `stable` (explicit default), `integration` and `release/long-term`. For each, select a full source branch or lightweight tag ref; if omitted, null or blank, it defaults to `refs/heads/<target>`. Multiple names can point to the same commit, and unrelated branches need not acquire a common root. The default names the branch GitHub will open, not an ancestor.
- Gather the values the playbook's [input reference](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#inputsjson-fields) lists. The operator name, approval reference and commit identity appear in every published baseline commit.
- Plan source and target `gh` and Git authorization upfront, including workflow-write access when the baseline may contain workflows; see [GitHub CLI and Git authorization](gh-to-gh-propagation/README.md#github-cli-and-git-authorization).
- Work through the [prerequisite and publication-blocker checks](gh-to-gh-propagation/README.md#publication-blockers-check-before-construction), including rules inherited from the destination organization or enterprise.
- Install Git, Bash, the GitHub CLI, `jq` and Python 3, plus Git LFS when the source uses it and signing tools when signatures are required.
- On Windows, use [Git Bash setup](gh-to-gh-propagation/README.md#windows-git-bash). No WSL installation is required; the shared runtime handles native jq output, Python selection, paths and private-directory ACLs.
- Rehearse on the real source and target hosts before a production cutover.

## Repository layout

| Path | Contents |
|---|---|
| [`gh-to-gh-propagation/OPERATOR-PLAYBOOK.md`](gh-to-gh-propagation/OPERATOR-PLAYBOOK.md) | The step-by-step procedure. |
| [`gh-to-gh-propagation/README.md`](gh-to-gh-propagation/README.md) | The technical guide: graph design, checks, configuration, validation, rollback and acceptance. |
| [`gh-to-gh-propagation/scripts/`](gh-to-gh-propagation/scripts/) | The migration scripts, `journal.py` and the input helpers `check-inputs.jq` and `branch-inputs.jq`. |
| [`gh-to-gh-propagation/tests/`](gh-to-gh-propagation/tests/) | The local regression suite. |
| [`.github/skills/clean-cut-migration/`](.github/skills/clean-cut-migration/) | The agent skill and its input and evidence templates. |
| `gh-to-gh-propagation/.migration-runs/` | Run directories, ignored by Git. |
