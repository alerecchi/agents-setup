---
name: use-jj
description: Use jj to inspect, create, modify, synchronize, recover, and publish repository changes safely. Trigger for any version-control or repository-history operation when the working directory is already a jj repository, even if the user uses Git vocabulary or does not mention jj; in a Git-only repository, trigger only when the user explicitly asks to use or adopt jj. Do not trigger for forge-only issue or pull-request work that requires no repository operation.
---

# Use jj

Use `jj` for repository operations. Treat Git-flavoured words such as “commit,”
“amend,” “branch,” “pull,” and “rebase” as outcome language, not instructions
to run Git or mechanically translate a Git command.

**Command-verified against jj 0.43.0.**

## Establish the operating boundary

At the start of the task:

1. Run read-only `jj root` to detect a `jj` repository; do not look for a
   nested metadata directory. In a Git-only repository, stop unless the user
   explicitly asked to use or adopt `jj`.
2. Before colocated adoption, explain that `jj git init --colocate` adds
   metadata alongside the Git repository, confirm that `jj` is already
   installed, and obtain explicit approval. Never initialize silently or
   install `jj`.
3. Run `jj --version` once. An exact match needs no notice. Read
   [Handling version differences](references/handling-version-differences.md)
   when the installed version is not exactly `jj 0.43.0`.
4. Identify the requested outcome, the content or history target, invariants
   that must remain untouched, and the effects the user has authorized.

## Keep the essential model in mind

- The working copy is a commit, normally `@`; most commands snapshot filesystem
  changes into it. New files are auto-tracked unless ignored, excluded by
  `snapshot.auto-track`, or rejected by snapshot limits. There is no staging area.
- A change ID follows an evolving logical change. Rewriting it creates a new
  commit ID.
- Bookmarks are repository-wide pointers, not active branches or workspace
  ownership markers. Creating a child does not advance them; rewriting or
  abandoning their target may move or delete them.
- Conflicts are first-class commit state. Conflicted changes can move through
  the graph, but unresolved conflicts are never permission to guess or to
  continue into testing or publication.
- The operation log can recover many local repository mutations. It cannot
  retract a push or guarantee recovery of ignored or untracked filesystem data.

## Use the operating loop

Apply `interpret → inspect → select → gate → execute → verify` to every
repository operation.

### Interpret

Translate the request into a repository outcome. Preserve unrelated content,
other task stacks and workspaces, and shared pointers unless the request and
its authorization gate explicitly include them.

### Inspect

Inspect only the evidence needed to select the operation and expose effects
beyond its target. Use `jj status` when working-copy content matters and a
bounded `jj log` when selecting revisions or checking propagated graph effects.
Inspect diffs, bookmarks and remotes, conflicts, or workspaces only when the
selected operation can affect them.

Resolve every revision, selector, workspace, and path explicitly and narrowly.
Infer only when one candidate fits; ask when alternatives would materially
change the result.

If one change ID resolves to multiple visible commits, it is divergent. Do not
mutate through that ambiguous ID. Read
[Resolving conflicts and recovering](references/resolving-conflicts-and-recovering.md),
inspect every version, and select by commit ID or displayed change offset.

### Select

Load only the reference whose “read when” condition matches:

- Read [Working with changes](references/working-with-changes.md) when
  creating, amending, splitting, rebasing, restoring, reverting, or abandoning
  changes.
- Read [Synchronizing remotes](references/synchronizing-remotes.md) when
  fetching, pulling, syncing, updating, or integrating upstream.
- Read [Publishing changes](references/publishing-changes.md) when creating,
  moving, deleting, tracking, or publishing bookmarks, or delivering or
  updating a PR.
- Read
  [Resolving conflicts and recovering](references/resolving-conflicts-and-recovering.md)
  when handling conflicts, divergent changes, undo, redo, operation recovery,
  or an unexpected mutation.
- Read [Using task workspaces](references/using-task-workspaces.md) when
  creating, synchronizing, repairing, handing off, forgetting, or cleaning up
  a workspace.

When updating a change other than the current task's `@`, prefer a fresh child
and squash only intended filesets into the target. If `@` is already the exact
task change and contains no unrelated work, edit it directly. Use `jj edit` only
when the user explicitly selects that workflow.

### Gate

Routine, narrow, reversible local operations need no separate approval. For a
gated local effect, an unambiguous request naming the exact target and effect
counts as authorization; otherwise disclose the inspected effect and ask.

Obtain authorization before:

- colocated initialization;
- a push whose exact remote update was not already authorized, after its
  selector-matched dry-run;
- moving, deleting, or forgetting an existing bookmark, except a disclosed
  forward pointer rewrite already authorized by an unambiguous PR update;
- a backward or sideways bookmark consequence of synchronization;
- discarding content, rewriting beyond the selected target, restoring the
  whole repository to an earlier operation, or deleting a workspace directory;
- any mutating Git escape.

Creating a new local bookmark needs no approval. A request to open or update a
PR authorizes publishing only its exact resolved head after a matching dry-run.
Apply the full push gate in
[Publishing changes](references/publishing-changes.md).

Before a destructive effect, inspect the exact revisions, files, bookmarks,
workspaces, and paths at risk. Explain what may be lost or moved and what the
operation log cannot recover. Recoverability is evidence, never authorization.

### Execute

Use terminal-non-interactive commands with explicit selectors and complete
messages. Write subcommands as `jj <complete-command> <options> <arguments>`:
place global and command options after the complete, possibly nested command
name and before positional arguments. Use literal `--` only with the meaning
defined by the selected command. Never open an editor, merge-tool UI, pager, or
input prompt. Pass `--no-pager` to inspection commands that may page; use
`--color=never` when output will be parsed or quoted, and prefer `--git` when a
conventional diff reduces ambiguity. For remote commands, disable Git and SSH
credential prompts or stop if the execution environment cannot guarantee
non-interactivity. Never prescribe a bare or implicitly scoped rebase. Stop
when safe deterministic selection cannot be expressed.

### Verify

After each mutation, verify the requested outcome and any state the command can
move implicitly. Stop on unexpected results; correct without asking only when
the correction is narrow, non-destructive, and already authorized. Never
restore whole-repository state reflexively.

## Keep Git behind the escape hatch

Use Git only when `jj` lacks a capability required by the authorized task or
external tooling specifically requires Git. Familiarity is not a reason.
Explain a necessary read-only exception. Obtain fresh approval for any mutating
Git command, keep it narrow and non-interactive, then immediately re-inspect
with `jj status` and a bounded `jj log`. Forge tooling is separate and may
handle issues and PRs, but it must not push.

## Finish with evidence

Report the outcome, affected changes or bookmarks, unresolved conflicts or
ambiguity, deferred work or gates, and verification. Never imply that local
recovery reversed a remote effect.
