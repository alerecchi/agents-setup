---
name: task-done
description: Done gate after implementation work, ticket completion, PR readiness, explicit verification, or implementation wrap-up. Use Quick Gate for small follow-ups unless the user asks for Full Gate.
disable-model-invocation: true
---

# Task Done

## Rule

Use the lightest gate that fits the final diff. Only say the task is fully verified when the selected gate passes, reviewer findings are handled, required post-fix checks are complete or explicitly waived, and the PR handoff including CodeRabbit is complete.

If a required step cannot run, report that the task is not fully verified unless the user explicitly waives it. If the user asked only for verification, report failures and stop. If the user asked you to complete implementation work, fix failed checks and valid review findings.

After reviewer findings are addressed, create or update the PR and run CodeRabbit before deciding whether post-fix checks should rerun. Then rerun affected Quick Gate checks without asking. Before rerunning a reviewer or the Full Gate, summarize the changed files and ask the user; wait for explicit approval. If checks have not been rerun, identify results as pre-fix; claim full verification only after post-fix checks pass or the user explicitly waives them.

## Choose the Gate

Default to Quick Gate.

When the task is limited to addressing PR comments, use Quick Gate even if the change is part of PR readiness. Do not run or ask to run Full Gate unless the user explicitly requests it.

Use Quick Gate for small follow-ups, mechanical fixes, copy/style-only edits, test-only updates, or changes limited to one local behavior.

Use Full Gate for ticket completion, PR readiness, broad refactors, cross-module behavior, data/schema changes, auth/security changes, dependency changes, release-bound work, or explicit full verification.

A follow-up is small when it does not broaden the original scope or touch shared contracts, security-sensitive behavior, persistence, routing, build config, dependencies, or cross-module logic.

## Subagent Authorization

At the start of the selected gate, identify all planned subagent work: Full Gate reviewers, the GPT-6.1 Sol medium subagent that addresses their findings, and the PR creator when implementation produces a code change. Check whether the user has already authorized those actions in this task. If not, ask once and list all planned subagent actions; wait for the answer before dispatching any. That approval covers the listed actions for this task, so do not ask again at each step. If the user declines, continue independent work and report which required steps are blocked.

## Quick Gate

1. Establish scope.

   Inspect jj (or git) state, changed files, project root, stack, and available check commands. If the chat includes a ticket, issue, PRD, acceptance criteria, or brief, use it as the target.

2. Reuse valid prior checks.

   Check the conversation for local checks already run against the current or near-current diff. Reuse a passing check when no later change can affect it; otherwise mark it invalidated.

3. Run affected local checks.

   Run only missing or affected checks from the project root. For a React app using `pnpm`, prefer `pnpm run format`, `pnpm run build`, and `pnpm test` when they cover the change; use narrower commands when clearly sufficient.

4. Report the result.

   Do not run Staff Code Reviewer or Matt Pocock's Reviewer in Quick Gate unless the user asks.

Quick Gate is complete when each relevant local check passed, failed with output summarized, was reused with rationale, or was skipped with a concrete reason.

## Full Gate

1. Run Quick Gate.

2. Run Staff Code Reviewer once.

   Run the Staff Code Reviewer subagent to review correctness, missing tests, regressions, security risk, and maintainability.

3. Run Matt Pocock's Reviewer once.

   Run the Matt Pocock's Reviewer subagent.

   Both reviewers inspect uncommitted changes. When a ticket or brief is available, give them that target without extra conversation context.

4. Address reviewer findings.

   After both reviewers return, use a subagent running GPT-6.1 Sol (`gpt-6.1-sol`) at medium reasoning effort to address their actionable findings. Give it both review reports, the relevant ticket or brief, and the changed files. Have it fix valid findings and report any finding it cannot address, with a reason.

Full Gate review is complete when Quick Gate is complete and the remediation subagent has addressed each actionable finding or reported it unresolved with a reason. Do not hold PR creation for post-fix check reruns.

## PR Handoff

When the initial selected gate has passed, any reviewer findings are addressed, and implementation produced a code change, have a GPT-6 Luna subagent (high reasoning effort) prepare and open a non-draft PR ready for review. If the work already targets a PR, use that PR instead of opening another. Provide the ticket or brief, changed files, and verification results; have the subagent inspect the branch and diff and write a concise title and description. Create the PR before deciding whether post-fix checks need to rerun, so CodeRabbit can review the remote branch. Report the PR link. If opening it fails, report the blocker and remaining action. Do not close the ticket or change its status.

After opening a new PR, run the CodeRabbit remote review against the Git branch corresponding to the jj bookmark used as the PR source. Verify that the branch matches the PR; do not guess it. Run:

```sh
coderabbit review \
  --remote alerecchi/productivity-up \
  --base main \
  --source-branch <git-branch-for-jj-bookmark> \
  --agent
```

Handle CodeRabbit findings using the fix, reject, or report rules above. If fixes follow, rerun affected Quick Gate checks and ask before rerunning CodeRabbit. If the CLI reports a rate limit, report that to the user and do not retry automatically; treat the review as incomplete unless the user explicitly waives it. For an existing PR, run CodeRabbit again only with the user's explicit approval under the follow-up review rule.

After CodeRabbit returns, assess whether the remediation changes warrant further checks. Tell the user which checks you recommend rerunning and why; affected Quick Gate checks may run without approval, while a Full Gate or reviewer rerun requires explicit approval. If no rerun is warranted, say so and explain briefly.

## Task Done Report

```md
- Gate: quick / full
- Build: passed / failed / skipped / reused / n/a
- Format/Lint: passed / failed / skipped / reused / n/a
- Tests: passed / failed / skipped / reused / n/a
- Staff Code Reviewer: completed / unavailable / skipped / declined
- Matt Pocock's Reviewer: completed / failed / skipped / declined / n/a
- Reviewer remediation subagent: completed / partial / blocked / n/a
- CodeRabbit: completed / rate limited / failed / skipped / n/a
- Post-fix check recommendation: Quick Gate / Full Gate (approval required) / none / n/a
- Post-fix checks: passed / failed / pending approval / not recommended / n/a
- PR: opened / failed / n/a

Summary:
[Final state and important notes]

Notes:
[Skipped checks, reused checks, unresolved comments, rejected comments, failures, or user waivers]
```

Explicitly record any user waiver for a skipped required step.
