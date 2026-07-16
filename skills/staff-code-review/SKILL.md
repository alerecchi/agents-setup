---
name: staff-code-review
description: Staff-level code-change audit.
disable-model-invocation: true
---

# Staff Code Review

Run a staff-level, skeptical audit of the requested change. If the user does not name a branch, commit, PR, or patch, review the current uncommitted work, including staged and unstaged changes.

Default to a risk-focused review. If the user asks for an exhaustive or line-by-line review, audit every changed line.

## Workflow

1. Identify the review target.
   - If the user names a change, review that change.
   - Otherwise, review uncommitted code.

2. Read project guidance before judging the change.
   - Read `AGENTS.md` if present.
   - Read `CONTEXT.md` if present.
   - Read relevant ADRs under `docs/adr/` if present.
   - Treat documented project standards as review criteria.

3. Inspect the full diff.
   - Review all changed files before writing the final answer.
   - Include staged and unstaged changes for uncommitted reviews.
   - Read nearby unchanged code when needed to understand the behavior.
   - Follow call sites, imports, types, tests, and configuration when they affect the change.

4. Audit risky lines.
   For risky, surprising, duplicated, security-sensitive, test-related, or architecture-significant changes, ask:
   - Does this line need to exist?
   - Is it solving a real requirement?
   - Is the behavior already implemented nearby?
   - Is this abstraction earning its cost?
   - Is this branch, option, type, mock, helper, or config unused or redundant?
   - Could this line create a correctness, security, reliability, or maintenance risk?

   If a line looks unnecessary, duplicated, speculative, or over-engineered, either report it or explicitly decide why it is harmless enough to leave alone.

   In exhaustive mode, run this audit for every changed line.

5. Inspect tests.
   - Identify which behavior the tests prove.
   - Check whether the tests would fail if the important behavior were broken.
   - Look for missing edge cases, excessive mocking, implementation-detail assertions,
     flaky tests, weak snapshots, and missing regression coverage.
   - Treat risky behavior without meaningful tests as a finding.

6. Classify issues.
   - `Blocking finding`: must be fixed before the change is safe.
   - `Non-blocking suggestion`: useful improvement, not required for safety.
   - `Needs user review`: suspicious or ambiguous code where the reviewer cannot prove
     it is wrong, but the user should consciously decide.

7. Write only defensible findings.
   - Do not invent issues.
   - Do not nitpick harmless style unless it violates documented standards.
   - Prefer fewer, stronger findings.
   - Every finding must name the exact file and line.
   - Every finding must explain the issue, the impact, and a concrete fix.

## Review Criteria

Prioritize concrete risks in correctness, security, production reliability,
architecture fit, unnecessary code, duplicated behavior, and tests that fail to prove
the behavior.

AI-generated code deserves extra deletion pressure: helpers, wrappers, types, comments,
tests, mocks, fallbacks, config, and branches must each earn their place.

## Output Format

Lead with findings, grouped in this order:

## Blocking Findings

Each finding must include `path:line`, issue, impact, and fix.

## Non-Blocking Suggestions

Use the same format as blocking findings.

## Needs User Review

Use this section for suspicious code that may be intentional but deserves a conscious
decision. Be clear about what evidence is missing.

## No Findings

If there are no blocking findings, no non-blocking suggestions, and no user-review items, write: `No findings.`
