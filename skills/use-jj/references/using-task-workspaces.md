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

Name an agent-created workspace with a repository-unique task key and short
slug, adding a short suffix only for a verified collision. Do not encode the
agent. Use a host-provided task workspace when available; otherwise use a
dedicated repository-specific sibling root outside every workspace. Never nest
workspaces or put durable work in a disposable temporary directory.

## Inspect, create, and verify

Before creation:

```sh
jj --no-pager workspace list
jj --no-pager status
jj --no-pager --color=never log -r '@ | parents(@) | <explicit-base>'
```

Confirm the exact name is unused, the path is under the dedicated root and
outside all registered workspaces, and the destination contains no files.
Resolve the base explicitly. Use the target change when continuing it;
otherwise use an inspected integration base such as unique `trunk()` or a
user-named bookmark. A local base does not imply fetch. Never base on another
active workspace's working-copy change except during its handoff.

Create a fresh, fully materialized workspace:

```sh
jj workspace add <exact-path> \
  --name <task-workspace-name> \
  --revision <explicit-base> \
  --sparse-patterns full
```

Use sparse materialization only when the repository or host deliberately
manages it and the complete dependency closure is known. From inside the new
workspace, verify its identity and exact path, clean status, full
materialization, and a bounded graph showing `@` as a fresh empty child of the
base. Stop on mismatch; never repurpose an existing directory.

## Synchronize, recover, and hand off

Synchronize only this workspace's graph-selected owned stack. Fetch state is
shared, but never rewrite another workspace's stack. After a shared fetch or
repository mutation, each affected owner must re-inspect status and a bounded
graph before continuing.

Only the owner repairs stale state, from the affected workspace:

```sh
jj workspace update-stale
```

Inspect any recovery change, diff, graph, bookmarks, and conflicts before
resuming. A missing directory is orphaned metadata, not stale state; do not run
`update-stale` or forget it automatically.

For handoff, the outgoing owner stops mutation and reports the exact
name/path, current change ID, owned-stack boundary, base, status, bookmarks,
conflicts, relevant processes, pending approvals, shared-state changes, and
material ignored or generated files. The recipient independently inspects and
acknowledges ownership before mutating. After acknowledgement, the former owner
must not mutate the workspace.

## Retire safely

Clean up only after task resolution, explicit abandonment, or handoff. Inspect:

```sh
jj --no-pager workspace list
jj workspace root --name <exact-name>
jj --no-pager status
jj --no-pager --color=never log -r '<working-copy-change-and-relevant-stack>'
```

Establish the disposition of unique and non-recoverable work, bookmarks,
conflicts, ignored files, and untracked files. If any remains, retain or hand
off the workspace.

For a confirmed agent-created workspace, unregister only the exact metadata:

```sh
jj workspace forget <exact-name>
```

For orphaned metadata, first confirm the directory is permanently unavailable,
there is no owner, and unique work from its recorded working-copy change has
been recovered or handed off. Only then forget its exact name.

Metadata forgetting and filesystem deletion are separate effects. Obtain
approval naming the exact directory before deletion and explain that the
operation log cannot recover ignored or untracked files. Never delete a
host-provided workspace directory; return cleanup to the host.
