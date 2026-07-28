# Synchronizing remotes

Read this file for fetch, pull, sync, update, or upstream integration. Fetch
has repository-wide visibility; integration has workspace-local ownership
scope.

## Resolve the remote, trunk, and owner

Inspect:

```sh
jj --no-pager status
jj --no-pager workspace list
jj --no-pager --color=never git remote list
jj --no-pager --color=never bookmark list --all-remotes
jj --no-pager --color=never log -r '<bounded-local-and-remote-trunk/task-set>'
```

Infer the remote and tracked trunk only when each is unique. Never assume
`origin/main`. Ask when the remote, trunk, workspace ownership, or task-stack
lower boundary is ambiguous.

## Treat fetch as observation

An explicit fetch imports and reports remote state only:

```sh
jj git fetch --remote <remote>
jj --no-pager --color=never bookmark list --all-remotes
jj --no-pager --color=never log -r '<relevant-local-and-remote-bookmarks>'
```

Do not rebase or otherwise rewrite local work merely because fetch occurred.
Fetch changes shared repository state, so every other active workspace owner
must re-inspect status and a bounded graph before the next mutation.

## Integrate only the requesting workspace's stack

Treat pull, sync, and update as synonyms for this owner-scoped sequence:

1. Fetch the selected remote.
2. Inspect old and updated trunk, bookmark conflicts, all workspaces, and the
   requesting workspace's graph-selected owned task stack.
3. Stop if the trunk bookmark is conflicted; there is no unique destination.
4. Select the mutable branch from the first task-owned root through this
   workspace's working-copy change. Use the established prior integration base
   as the lower boundary, not bookmarks.
5. Enumerate eligible roots and local bookmarks expected to move.
6. Rebase all eligible roots in one explicit terminal command:

   ```sh
   jj rebase \
     --branch <owned-root-1> \
     --branch <owned-root-2> \
     --onto <updated-trunk>
   ```

7. Re-inspect status, bounded graph, bookmarks, workspaces, and conflicts.

Include an existing target change used to start the workspace when it belongs
to this task's established stack. Exclude immutable history, unrelated
siblings, detached or owner-unknown stacks, and every part of another
workspace's stack. Report each exclusion as deferred instead of rewriting it.

The synchronization request authorizes only disclosed forward local-bookmark
movement caused by the selected rebase. A backward or sideways movement
requires exact confirmation. Synchronization never authorizes a push.

An owned stack may be rebased while content-conflicted because conflicts are
first-class commit state. Report resulting conflicts accurately and block
testing and publication until they are resolved.
