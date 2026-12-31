---
name: simplify
description: Trigger this when the user explicitly asks to simplify code or a diff.
---

# Simplify

Run a simplification pass over the target diff or files. If no revision, branch, range, or path is named, inspect the current working-copy diff (or the latest change if the working copy is empty).

Aim for **simpler code and less indirection**. Bias toward deleting, inlining, and reusing over introducing new abstractions, without trading readability for fewer lines. If nothing clearly improves the code, say so and make no edits.

## Workflow

1. **Inspect the full diff** and read surrounding call sites, types, and tests needed to verify invariants. Record the **starting size**: lines the diff adds, including new untracked files, or total lines when the target is whole files.
2. **Audit every added or modified block** against the simplification targets below, respecting the safety boundary.
3. **Edit directly** to apply clear wins.
4. **Verify**: run relevant checks and tests for touched code.
5. **Report** each change in one line (`path:line`: what was simplified and why), then end with the total, measuring the final size the same way as the starting size: `Total: 200 → 150 lines (50 removed, 25% smaller)`. If the size grew, say so. If nothing changed, state only `No simplification opportunities found.`

## Simplification targets

- **Reuse before custom code:** replace new logic with an existing codebase helper, standard library call, native platform API, or already-installed dependency.
- **Inline and specialize:** inline small one-time-use helpers and collapse speculative abstractions, config knobs, or generalizations to the concrete case in use.
- **Drop redundant guards:** remove internal validations already guaranteed by types, asserted upstream, or handled acceptably downstream.
- **Trim tests:** delete duplicate tests and low-signal assertions; keep only tests that catch a distinct regression.

## Safety boundary

Preserve:

- Validation at **trust boundaries** (user input, CLI args, config files, external APIs, network).
- Auth, permissions, and data-loss / corruption guards.
- Accessibility behavior.
- Tests covering high-risk or tricky behavior.
