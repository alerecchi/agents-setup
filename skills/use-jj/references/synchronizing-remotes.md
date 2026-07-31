# Synchronizing remotes

Read this file for fetch, pull, sync, update, or upstream integration. Fetch
has repository-wide visibility; integration has workspace-local ownership
scope.

## Resolve the remote, trunk, and owner

Inspect:

```sh
jj status --no-pager
jj workspace list --no-pager
jj git remote list --no-pager --color=never
jj bookmark list --no-pager --color=never --all-remotes
jj log --no-pager --color=never -r '<bounded-local-and-remote-trunk/task-set>'
```

Infer the remote and tracked trunk only when each is unique. Never assume
`origin/main`. Ask when the remote, trunk, workspace ownership, or task-stack
lower boundary is ambiguous.

## Fetch and re-inspect shared state

Fetch updates remembered remote state and tracked local bookmarks and tags.
Since jj 0.44, it fetches tags selected by the remote's fetch-tags setting,
represents them as `<name>@<remote>`, and tracks fetched tags under matching
local tag names. In existing repositories, fetching again initializes this tag
tracking state. Inspect remote tags with `jj tag list --all-remotes` when tag
state matters. Since jj 0.43, fetch may also reconstruct change evolution,
abandon commits no longer reachable from fetched remote branches, and rebase
mutable descendants:

```sh
jj git fetch --remote <remote>
jj bookmark list --no-pager --color=never --all-remotes
jj tag list --no-pager --color=never --remote <remote>
jj log --no-pager --color=never -r '<relevant-local-and-remote-bookmarks>'
```

Fetch does not authorize an additional integration rebase. Re-inspect the shared
graph and every affected workspace before selecting further mutations.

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
