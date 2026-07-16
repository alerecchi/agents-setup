---
name: task-done
description: Done gate after /tdd or other implementation work, ticket completion, PR readiness, explicit verification, or implementation wrap-up. Use Quick Gate for small follow-ups unless the user asks for Full Gate.
disable-model-invocation: true
---

# Task Done

## Rule

Use the lightest gate that fits the final diff. Only say the task is complete when the selected gate passes, required review findings are handled, and applicable ticket/status updates are done.

If a required step cannot run, report that the task is not fully verified unless the user explicitly waives it. If the user asked only for verification, report failures and stop. If the user asked you to complete implementation work, fix failed checks and valid review findings.

Do not rerun Staff Code Reviewer or CodeRabbit in the same task unless the user explicitly approves the second run. If follow-up edits happen after either reviewer ran, summarize the changed files and ask whether to rerun heavyweight review.

## Choose the Gate

Default to Quick Gate.

Use Quick Gate for small follow-ups, mechanical fixes, copy/style-only edits, test-only updates, or changes limited to one local behavior.

Use Full Gate for ticket completion, PR readiness, broad refactors, cross-module behavior, data/schema changes, auth/security changes, dependency changes, release-bound work, or explicit full verification.

A follow-up is small when it does not broaden the original scope or touch shared contracts, security-sensitive behavior, persistence, routing, build config, dependencies, or cross-module logic.

## Quick Gate

1. Establish scope.

   Inspect git state, changed files, project root, stack, and available check commands. If the chat includes a ticket, issue, PRD, acceptance criteria, or brief, use it as the target.

2. Reuse valid prior checks.

   Check the conversation for local checks already run against the current or near-current diff. Reuse a passing check when no later change can affect it; otherwise mark it invalidated.

3. Run affected local checks.

   Run only missing or affected checks from the project root. For a React app using `pnpm`, prefer `pnpm run format`, `pnpm run build`, and `pnpm test` when they cover the change; use narrower commands when clearly sufficient.

4. Report the result.

   Do not run Staff Code Reviewer or CodeRabbit in Quick Gate unless the user asks.

Quick Gate is complete when each relevant local check passed, failed with output summarized, was reused with rationale, or was skipped with a concrete reason.

## Full Gate

1. Run Quick Gate.

2. Run Staff Code Reviewer once.

   Ask for permission unless the user already authorized subagents. Review uncommitted changes. When a ticket or brief is available, give the subagent only that target, not extra conversation context. Ask it to review correctness, missing tests, regressions, security risk, and maintainability.

3. Run CodeRabbit once.

   Use the CodeRabbit skill on uncommitted code. Run required CodeRabbit commands outside the sandbox because CodeRabbit needs that access to work.

4. Handle findings and re-check.

   Fix valid findings when completing implementation work. Reject non-actionable findings with rationale. If you changed files, rerun affected local checks; rerun Staff Code Reviewer or CodeRabbit only with user approval.

Full Gate is complete when Quick Gate is complete and every Staff Code Reviewer and CodeRabbit comment is fixed, rejected with rationale, or reported as unresolved.

## Ticket/Status Updates

If the work came from a ticket, issue, PR checklist, or tracked brief, set its status to `done` after the selected gate is green. If no writable tracker is available, or the gate is not green, report why status was not updated.

## Task Done Report

```md
- Gate: quick / full
- Build: passed / failed / skipped / reused / n/a
- Format/Lint: passed / failed / skipped / reused / n/a
- Tests: passed / failed / skipped / reused / n/a
- Staff Code Reviewer: completed / unavailable / skipped / needs permission
- CodeRabbit: completed / failed / skipped / needs permission / n/a
- Re-check after fixes: passed / failed / skipped / reused / n/a
- Ticket/status update: yes / no / n/a

Summary:
[Final state and important notes]

Notes:
[Skipped checks, reused checks, unresolved comments, rejected comments, failures, or user waivers]
```

Only say the task is complete if the selected gate passed and skipped required steps were explicitly waived by the user.
