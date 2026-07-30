# Working with changes

Read this file for change construction, squash or edit workflows, descriptions,
fileset splits, graph rewrites, restores, reverts, and abandonment.

## Inspect and select

Start from explicit state:

```sh
jj status --no-pager
jj log --no-pager --color=never -r '@ | parents(@) | <target>'
jj diff --no-pager --color=never --git -r <source>
jj diff --no-pager --color=never --git --from <target> --to <source>
```

Use `jj interdiff --from <old-version> --to <new-version> <filesets...>` to
compare how two changes' patches differ. Use `jj diff --from <a> --to <b>` when
the intended comparison is their file content instead.

Use bounded revsets and filesets. Inspect source and destination before moving
content. Ask if multiple changes plausibly match. Preserve unrelated
working-copy content rather than sweeping it into the selected change.

## Update another change through a fresh child

For an update to a target other than the current task's `@`:

```sh
jj new <target>
# make only the bounded file changes
jj diff --no-pager --color=never --git -r @
jj squash \
  --from @ \
  --into <target> \
  --use-destination-message \
  <filesets...>
jj log --no-pager --color=never -r '@ | <target> | parents(<target>)'
jj diff --no-pager --color=never --git -r <target>
```

If the intended edits already occupy a suitable child change, use that
explicit source instead of replaying them. Pass bounded filesets whenever the
source also contains unrelated edits; unselected content must remain there.
Keep a temporary adjustment child undescribed and use
`--use-destination-message` so the target retains its complete description
without opening an editor.

If the requested outcome deliberately changes the description, inspect the
full existing title, body, and structured metadata first. Preserve everything
not explicitly replaced, then supply an intentional complete `--message`.
Likewise, use `jj describe -r <revision> -m <complete-message>` with an explicit
revision. Keep or create a fresh child after squash; do not leave the working
copy attached to the target.

## Describe the current change

After creating and editing a fresh change, choose the resulting working-copy
position explicitly:

- Use `jj describe -r @ -m <complete-message>` to describe the change and keep
  `@` on it.
- Use `jj commit -m <complete-message>` to describe the change and move `@` to
  a new empty child.

Verify the resulting description with a bounded log. Inspect status only when
the requested outcome also changes working-copy content or position.

## Use edit only on explicit opt-in

Only unmistakable “edit workflow” or “`jj edit` workflow” language selects:

```sh
jj edit <target>
# make and inspect the bounded update
jj diff --no-pager --color=never --git -r <target>
jj new <target>
```

Verify that the target kept its change ID and `@` is a fresh child. Ordinary
amend, fix, or update language selects squash.

## Split, merge, and rebase explicitly

Split non-interactively with bounded filesets and a complete message:

```sh
jj split -r <revision> --message <selected-description> <filesets...>
```

Never omit filesets or use `--interactive`. The selected result receives the
explicit message; the other result retains the original description, if any.
Inspect both results, descriptions, and descendants.

Create a merge change only when the outcome preserves multiple independent
parents. Inspect each parent first, then create and verify the merge:

```sh
jj new <parent-1> <parent-2> <additional-parents...>
jj log --no-pager --color=never -r '@ | parents(@)'
jj resolve --no-pager --color=never --list -r @
```

Verify the exact parent set and conflicts. Do not substitute a merge change for
rebasing onto or selecting one base.

State every rebase's source shape and destination:

```sh
jj rebase --source <root> --onto <destination>
jj rebase --branch <tip> --onto <destination>
jj rebase --revision <bounded-set> --onto <destination>
```

- `--source` moves selected roots and their descendants.
- `--branch` moves the selected branch relative to the destination.
- `--revision` moves only selected revisions and reconnects the graph.

Never run bare `jj rebase`. Inspect roots, descendants, other workspace stacks,
bookmarks, and conflicts before and after the rewrite. Conflicts may propagate;
report them and block testing or publication until resolved.

## Correct or remove work narrowly

Copy selected paths without resetting unrelated state:

```sh
jj restore --from <source> --into <destination> <paths...>
```

Create a new inverse change at an explicit location instead of rewriting the
original:

```sh
jj revert --revision <revision> --onto <destination>
```

Inspect the revision and destination before selecting where the inverse belongs.

Use `jj abandon <revision>` only when the outcome explicitly abandons it.
Before mutation, inspect its complete diff, descendants, bookmarks, conflicts,
and unique work. Abandonment rebases descendants onto its parents and may
delete or move bookmarks, so disclose and gate every content-risk or existing
bookmark effect.

Do not prescribe `jj absorb`; its heuristic distribution of edits across
mutable ancestors is outside this playbook.
