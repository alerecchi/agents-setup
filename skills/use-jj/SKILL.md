---
name: use-jj
description: Use jj to inspect, create, modify, synchronize, recover, and
  publish repository changes safely. Use for version-control or
  repository-history operations when the working directory is already a jj
  repository, even when the user uses Git vocabulary. In a Git-only
  repository, use only when the user explicitly asks to use or adopt jj; Git
  vocabulary alone is not a trigger. Do not use for ordinary Git-only work or
  forge-only issue or pull-request work that requires no repository operation.
---

# Use jj

Run read-only `jj root` before loading any reference.

If it reports that this is not a jj repository and the user did not explicitly
ask to use or adopt jj, do not read any `use-jj` reference and do not propose
adoption. This skill does not govern the task; continue using the host's
ordinary repository workflow.

If `jj root` fails and the user explicitly asked to use or adopt jj, confirm
that `jj` is installed, explain that `jj git init --colocate` adds metadata
alongside the Git repository, and obtain explicit approval. Never initialize
silently or install `jj`.

Once inside a jj repository:

1. Read [Core workflow](references/core-workflow.md).
2. Run `jj --version` once and follow
   [Handling version differences](references/handling-version-differences.md)
   only when it is not exactly the supported version.
3. Read only the task-specific reference selected by the core workflow.
4. Complete the task through the core operating loop.
