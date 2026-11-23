# Agent execution reference

Use the [manual operator playbook](../../../../gh-to-gh-propagation/OPERATOR-PLAYBOOK.md) for the actual commands, exit-code interpretation, journal, and approval sequence. It works without Copilot and is the shared source of command examples. Use the same `RUN_DIR` when handing off between interfaces.

## Recovery and resume

Apply the [recovery table](../../../../gh-to-gh-propagation/OPERATOR-PLAYBOOK.md#recovery-and-resume) to live state before retrying. Present the operator with the observation, affected gate, viable remedies, owners, and impact. Wait for a choice; record it in the journal. Execute only approved in-scope actions. Have the responsible administrator implement policy changes through their own process. Recheck the failed prerequisite and invalidated approvals before resuming; if no path is approved, leave the run blocked.
