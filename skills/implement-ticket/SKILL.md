---
name: implement-ticket
description: Implement work from a user-provided specification or ticket.
disable-model-invocation: true
---

1. Read `CODING_STANDARDS.md` completely before planning or editing. If it is unavailable, report the missing prerequisite and stop.
2. Use the `/tdd` skill to implement every requirement in the user's specification or tickets, following the loaded coding standards. Continue until the `/tdd` workflow is complete and every requirement is accounted for.
3. Run `/code-review` to review the work
4. Run the `/task-done` skill. Finish only when its gate passes; otherwise report the remaining failures or blocker.