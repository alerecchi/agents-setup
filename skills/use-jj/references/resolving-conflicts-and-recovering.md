# Resolving conflicts and recovering

Read this file for conflicts, divergent changes, undo, redo, operation-log
recovery, or unexpected repository mutations.

## Resolve textual conflicts in a fresh child

Inspect the conflicted change, parents, complete diff, and conflict shape:

```sh
jj log --no-pager --color=never -r '<conflicted-change> | parents(<conflicted-change>)'
jj resolve --no-pager --color=never --list -r <conflicted-change>
jj diff --no-pager --color=never --git -r <conflicted-change>
```

For a clear textual conflict, default to:

```sh
jj new <conflicted-change>
# edit only the conflict files without opening an editor through jj
jj status --no-pager
jj diff --no-pager --color=never --git -r @
jj squash \
  --from @ \
  --into <conflicted-change> \
  --use-destination-message \
  <resolved-filesets...>
```

Verify that `jj resolve --list -r <conflicted-change>` is empty, conflict
markers are gone, and unrelated content remains unchanged. Use the edit
workflow only on explicit opt-in.

When several changes in one dependent stack are conflicted, resolve the oldest
conflicted ancestor first, then re-inspect its descendants before continuing;
rewriting the ancestor may change or eliminate their conflicts.

Do not invoke a merge-tool UI or mechanically choose “ours” or “theirs.” Stop
on unsupported directory/file/symlink conflict shapes or when the intended
semantic resolution is unclear. Unresolved or unsupported conflicts in the
affected stack block testing and publication.

## Handle divergent changes deliberately

Divergence can result from concurrent or cross-workspace mutation, or when a
hidden version becomes visible through a descendant, fetch, edit, or bookmark.

When multiple visible commits share a change ID, inspect every version and
refer to it by commit ID or displayed offset such as `<change-id>/0`:

```sh
jj log --no-pager --color=never -r '<change-id>'
jj diff --no-pager --color=never --git -r <commit-id-or-change-offset>
jj evolog --no-pager --color=never \
  -r <commit-id-or-change-offset> \
  --limit <bounded-count> \
  --patch
```

Select only after the intended content outcome is clear:

- Keep one: inspect descendants and bookmarks, then abandon only the explicitly
  unwanted commit or offset under normal abandonment gates.
- Keep both: assign one exact version a new change ID with
  `jj metaedit --update-change-id <commit-id-or-change-offset>`.
- Combine: inspect both complete descriptions, then squash one exact version
  into the other with bounded filesets and an intentional complete `--message`.
- Defer: make no mutation and continue with explicit commit IDs or offsets.

After resolution, inspect graph, content, descriptions, descendants, bookmarks,
and conflicts.

## Recover from operation evidence

Inspect a bounded operation log, the chosen operation, and historical state
before mutation:

```sh
jj op log --no-pager --color=never --limit <bounded-count>
jj op show --no-pager --color=never <operation-id>
jj op diff --no-pager --color=never \
  --operation <operation-id> \
  --patch
jj status --no-pager --at-operation <operation-id>
jj log --no-pager --color=never \
  --at-operation <operation-id> \
  -r '<bounded-set>'
```

Choose the narrowest matching recovery:

```sh
jj undo
jj redo
jj op revert <operation-id>
jj op restore <operation-id>
```

- `undo` inverses the latest operation.
- `redo` reapplies the most recently undone operation.
- `undo` and `redo` refuse an operation performed in another workspace. Do not
  pass `--allow-cross-workspace`; use `op revert` on the exact operation this
  workspace performed.
- `op revert` inverses one selected operation while retaining later unrelated
  operations.
- `op restore` replaces whole repository state with the selected historical
  state. Disclose the exact difference and obtain separate destructive-effect
  authorization.

Re-inspect status, bounded graph, diffs, bookmarks, workspaces, and conflicts
after recovery. If remembered remote state changed, fetch and reevaluate before
publication. Recovery never retracts a push and does not guarantee restoration
of ignored or untracked filesystem data.
