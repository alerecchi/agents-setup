# Using task workspaces

Read this file for parallel or independent tasks and for workspace creation,
synchronization, stale recovery, handoff, forgetting, or directory cleanup.

## Respect exclusive task ownership

Use the workspace supplied for this task and treat every other task workspace
as someone else's. Mutate only this task's working copy and graph-selected
stack. Solitary work may remain in the current workspace.

When concurrent or independent work needs isolation and the host has not
already provided it, create one workspace for the task and become its sole
owner. Do not create multiple workspaces for one task or mutate another
workspace because it appears inactive. Continue there only after an
acknowledged handoff, reusing the same workspace.

Two workspaces editing the same change can make a working copy stale and create
divergent visible versions. Exclusive ownership prevents that failure.

Use a host-provided workspace when available. Never nest workspaces or keep
durable work in a disposable temporary directory.

## Inspect, create, and verify

Place agent-created workspaces at
`<repository-parent>/<repository-name>-workspaces/<task-key>`. If that root is
not writable, request narrowly scoped permission before creation.

Before creation:

```sh
jj workspace list --no-pager
jj status --no-pager
jj log --no-pager --color=never -r '@ | parents(@) | <explicit-base>'
```

Confirm the exact name is unused, the path is under the dedicated root and
outside all registered workspaces, and the destination contains no files;
otherwise stop without proposing cleanup or replacement.
Resolve the base explicitly. Use the target change when continuing it;
otherwise use an inspected integration base such as unique `trunk()` or a
user-named bookmark. A local base does not imply fetch. Never base on another
active workspace's working-copy change except during its handoff.

When `.jj/repo/store/type` is `git`, resolve `.jj/repo/store/git_target`. If the
host sandbox protects that Git metadata, request escalation for the first
`jj workspace add`; do not probe by failure.

Create a fresh, fully materialized workspace:

```sh
jj workspace add \
  --name <task-workspace-name> \
  --revision <explicit-base> \
  --sparse-patterns full \
  <exact-path>
```

In a colocated repository this also creates a Git worktree for the workspace.

Use sparse materialization only when the repository or host deliberately
manages it and the complete dependency closure is known. From inside the new
workspace, verify its identity and exact path, clean status, full
materialization, and a bounded graph showing `@` as a fresh empty child of the
base. Stop on mismatch; never repurpose an existing directory.

## Synchronize, recover, and hand off

Deliberately rewrite only this workspace's graph-selected owned stack. Fetch may
rewrite shared descendants, so every affected owner must re-inspect status and a
bounded graph before continuing; only that owner repairs stale workspace state.

Only the owner repairs stale state, from the affected workspace:

```sh
jj workspace update-stale
```

Inspect any recovery change, diff, graph, bookmarks, and conflicts before
resuming. A missing directory is orphaned metadata, not stale state; do not run
`update-stale` or forget it automatically.

For handoff, the outgoing owner stops mutation and reports the name/path, `@`,
owned-stack boundary and base, status and conflicts, pending processes or
approvals, shared-state changes, and material non-repository files. The recipient
inspects and acknowledges ownership before mutating; the former owner then stops.

## Retire safely

Clean up only after task resolution, explicit abandonment, or handoff. Inspect:

```sh
jj workspace list --no-pager
jj workspace root --name <exact-name>
jj status --no-pager
jj log --no-pager --color=never -r '<working-copy-change-and-relevant-stack>'
```

From the resolved workspace root, establish the disposition of unique and
non-recoverable work, bookmarks, conflicts, and ignored or untracked files;
identify the latter by comparing a bounded filesystem listing with
`jj file list -r @`, not Git. If any remains, retain or hand off the workspace.

For a confirmed workspace that should be retained on disk, unregister only its
exact metadata:

```sh
jj workspace forget <exact-name>
```

The files stay on disk, but any Git worktree for the workspace is removed, so Git
and Git-based tools stop working in that directory.

For orphaned metadata, first confirm the directory is permanently unavailable,
there is no owner, and unique work from its recorded working-copy change has
been recovered or handed off. Only then forget its exact name.

Metadata forgetting and filesystem deletion are separate effects. Obtain
explicit user approval naming every exact directory before deleting files.
`jj workspace remove` deletes the directory without asking, so it needs the same
approval.
Explain that deletion removes ignored and untracked files, which the operation
log cannot recover. A workspace being host-provided is not by itself a reason
to retain it: first confirm that its owning task is complete and no host or
other agent is still using it. Never delete another active task's workspace.

After approval, run `jj workspace forget <exact-name>` from a different
workspace in the same repository, then delete only the approved workspace root
using its exact inspected path. Recheck that the path has not changed and is
neither the repository root nor an ancestor of it. Remove an approved parent
directory only with `rmdir` after confirming it is empty. Verify the workspace
is absent from `jj workspace list` and the approved path is absent from disk.
If the workspace is the current working directory, switch to a different
workspace before forgetting or deleting it. If the path is managed by a host
that provides its own cleanup mechanism, use that mechanism after approval.
