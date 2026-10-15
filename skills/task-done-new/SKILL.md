---
name: task-done-new
description: Done gate with Playwright coverage, coding-standards review, project verification, and findings handling.
disable-model-invocation: true
---

# Task Done New

## Rule

Use the lightest gate that fits the final diff. Only say the task is fully verified when the selected gate passes, reviewer findings are handled, required post-fix checks are complete or explicitly waived, and the PR handoff including CodeRabbit is complete.

If a required step cannot run, report that the task is not fully verified unless the user explicitly waives it. If the user asked only for verification, report failures and stop. If the user asked you to complete implementation work, fix failed checks and valid review findings.

After Full Gate findings are addressed, create or update the PR and run CodeRabbit before deciding whether post-fix checks should rerun. Pass CodeRabbit findings to the Findings Reviewer. Then rerun affected Quick Gate checks and affected-feature verification without asking. Before rerunning a reviewer or the Full Gate, summarize the changed files and ask the user; wait for explicit approval. If checks have not been rerun, identify results as pre-fix; claim full verification only after post-fix checks pass or the user explicitly waives them.

## Choose the Gate

Default to Quick Gate.

When the task is limited to addressing PR comments, use Quick Gate even if the change is part of PR readiness. Do not run or ask to run Full Gate unless the user explicitly requests it.

Use Quick Gate for small follow-ups, mechanical fixes, copy/style-only edits, test-only updates, or changes limited to one local behavior.

Use Full Gate for ticket completion, PR readiness, broad refactors, cross-module behavior, data/schema changes, auth/security changes, dependency changes, release-bound work, or explicit full verification.

A follow-up is small when it does not broaden the original scope or touch shared contracts, security-sensitive behavior, persistence, routing, build config, dependencies, or cross-module logic.

## Subagent Authorization

At the start of the selected gate, identify all planned subagent work: the Standards Reviewer, Staff Code Reviewer, and Matt Pocock's Reviewer for Full Gate; the Findings Reviewer for Full Gate findings and any CodeRabbit findings; and the PR creator when implementation produces a code change. Check whether the user has already authorized those actions in this task. If not, ask once and list all planned subagent actions; wait for the answer before dispatching any. That approval covers the listed actions for this task, so do not ask again at each step. If the user declines, continue independent work and report which required steps are blocked.

## Quick Gate

1. Establish scope.

   Inspect jj (or git) state, changed files, project root, stack, and available check commands. If the chat includes a ticket, issue, PRD, acceptance criteria, or brief, use it as the target.

2. Reuse valid prior checks.

   Check the conversation for local checks already run against the current or near-current diff. Reuse a passing check when no later change can affect it; otherwise mark it invalidated.

3. Run affected local checks.

   Run only missing or affected checks from the project root, including formatting, lint, typecheck, build, and unit or integration tests when the project provides them. For browser-facing behavior, run the relevant Playwright tests as part of this gate; if the regular test command already ran them, record that rather than running them twice. For a React app using `pnpm`, prefer `pnpm run format`, `pnpm run build`, and `pnpm test` when they cover the change; use narrower commands when clearly sufficient.

4. Report the result.

Quick Gate is complete when each relevant local check, including applicable Playwright coverage, passed, failed with output summarized, was reused with rationale, or was skipped with a concrete reason.

## Full Gate

1. Run Quick Gate.

2. Set the review target, then run the Standards Reviewer once and Staff Code Reviewer once.

   Before dispatching reviewers, record the exact review target. In a jj repo, capture the current change ID with `jj log -r @ --no-graph -T 'change_id.normal_hex()'`; in a Git repo, identify the relevant commit or branch and diff. Include that target ID and the full diff in each reviewer's context so all reviewers inspect the same change. Do not edit the change while these reviews are in progress.

   The Standards Reviewer reads the target project's `CODING_STANDARDS` document and, for TypeScript changes, the installed Poteto TypeScript best-practices skill. It checks the diff against those standards and returns only concrete, actionable findings. If a required standard or skill is unavailable, it reports that limitation instead of claiming the check passed.

   The Staff Code Reviewer audits correctness, missing tests, regressions, security risk, and maintainability.

3. Run Matt Pocock's Reviewer once.

   The Standards Reviewer, Staff Code Reviewer, and Matt Pocock's Reviewer inspect the identified target. When a ticket or brief is available, give each reviewer that target without extra conversation context.

4. Verify the changed feature, then run the Findings Reviewer once.

   Invoke the target project's local verification skill for the affected feature and capture its required evidence. If the project has no local verification skill, report that limitation instead of claiming this check passed.

   Give the Findings Reviewer the reports from the Standards Reviewer, Staff Code Reviewer, and Matt Pocock's Reviewer, the verification result, and the ticket or brief. It independently checks each finding against the code, task target, and applicable standards; fixes valid actionable findings; rejects findings only with concrete evidence; and reports unresolved or ambiguous findings with a reason. It reports the files changed and the checks run after its fixes.

   Include the same review target ID and full diff in the Findings Reviewer's context. If an earlier step or the Findings Reviewer has changed the code since that ID was recorded, refresh the ID and diff first.

Full Gate is complete when Quick Gate and affected-feature verification are complete and the Findings Reviewer has dispositioned every finding. If the local verification skill is unavailable or cannot complete, report Full Gate as incomplete unless the user explicitly waives that check. Do not hold PR creation for post-fix check reruns.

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

Pass CodeRabbit findings to the Findings Reviewer to verify and fix valid actionable findings, reject findings only with concrete evidence, and report unresolved or ambiguous findings. If fixes follow, rerun affected Quick Gate checks and affected-feature verification, then ask before rerunning CodeRabbit. If the CLI reports a rate limit, report that to the user and do not retry automatically; treat the review as incomplete unless the user explicitly waives it. For an existing PR, run CodeRabbit again only with the user's explicit approval under the follow-up review rule.

After CodeRabbit returns, assess whether the remediation changes warrant further checks. Tell the user which checks you recommend rerunning and why; affected Quick Gate checks and affected-feature verification may run without approval, while a Full Gate or reviewer rerun requires explicit approval. If no rerun is warranted, say so and explain briefly.

## Task Done Report

```md
- Gate: quick / full
- Build: passed / failed / skipped / reused / n/a
- Format/Lint: passed / failed / skipped / reused / n/a
- Typecheck: passed / failed / skipped / reused / n/a
- Tests: passed / failed / skipped / reused / n/a
- Playwright: passed / failed / skipped / reused / n/a
- Project verification skill: passed / failed / skipped / reused / n/a
- Standards Reviewer: completed / unavailable / skipped / declined / n/a
- Staff Code Reviewer: completed / unavailable / skipped / declined
- Matt Pocock's Reviewer: completed / failed / skipped / declined / n/a
- Findings Reviewer: completed / partial / blocked / skipped / declined / n/a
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
