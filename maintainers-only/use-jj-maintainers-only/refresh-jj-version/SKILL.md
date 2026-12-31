---
name: refresh-jj-version
description: Update the use-jj skill to one exact stable jj release that is already installed, using the official changelog and the evaluation suite.
disable-model-invocation: true
---

# Refresh use-jj for one stable jj release

Run this only when the human names `$refresh-jj-version`. The target is the
version they give, or the latest stable release if they give none. Paths are
relative to the repository root:

- skill: `skills/use-jj`
- evaluation: `maintainers-only/use-jj-maintainers-only/evaluation`

The human installs `jj` and publishes the result. This workflow ends with a
local, unpublished change.

## 1. Fix the target and read the changelog

Confirm the target is a published stable release in the
[official releases](https://github.com/jj-vcs/jj/releases), and that
`jj --version` reports it. If either check fails, stop and tell the human.

Read every [changelog](https://docs.jj-vcs.dev/latest/changelog/) section after
the version in `skills/use-jj/references/handling-version-differences.md`, up to
and including the target. List each entry that touches a command, option,
default, or behavior the skill or its scenarios rely on. This step is done when
every section in the range has been read, including breaking changes,
deprecations, new features, and fixes.

## 2. Run the scripted suite on the new binary

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run --layer deterministic
```

Do this before editing, so failures show what the new release broke. Scripted
scenarios run their own commands and never read the skill's wording: a pass
does not prove the skill text is correct.

## 3. Edit

For each listed entry and each failure, check syntax and options with the
installed `jj <command> --help`, and take behavior from the official changelog
or docs. Try each changed behavior on the installed binary in a disposable
repository, checking exit codes and resulting state: help does not show effects
such as an aborted push that exits 0. Then update the skill text and the
affected scenarios together. Add a scenario when a changed behavior the skill
relies on has none.

Write only the target version's behavior into the skill; leave out release
history and maintainer details. If a behavior cannot be established from those
sources, ask the human.

Update the version in both `references/handling-version-differences.md` and
`references/core-workflow.md`, even when nothing else changes.

## 4. Verify the final text

Rerun the scripted suite. Then, if any guidance beyond the version strings
changed, run one live trial of each scenario that exercises it, repeating
`--scenario` as needed:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --scenario <id> --agent-checks 1
```

`--list` shows which scenarios have a live driver. If the changed guidance has
no live scenario, say so in the handoff. If the live environment is unavailable,
give the human the exact command to run.

Diagnose each failure as a skill fault or a harness fault before fixing it, and
rerun what the fix affects. Run every live scenario only when the human asks or
approves it, such as after a major rewrite.

## 5. Hand off

Describe the local `jj` change with the old and new versions, the changelog
entries that mattered, the edits they caused, and the test results. Keep
unrelated working-copy changes out of it. Report the same summary to the human,
including anything that failed or was not run.
