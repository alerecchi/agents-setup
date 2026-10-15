Adapt the Cursor-specific workflow for agent skills installed under `.agents/skills/`:

- Locate the target verification skill under `.agents/skills/verify-*/`; retain `/maintain-verification-skill` and `/create-verification-skill` as skill invocation names.
- Replace the mandatory concurrent subagent-per-feature source wave with one read-only source review per feature, run concurrently when the agent environment supports subagents and sequentially otherwise. Preserve the requirement that source readers do not drive the app or edit files.
- Generalize the delivery step to one reviewed change set, using a pull request when the repository's normal workflow supports it.
- Remove Cursor-only frontmatter and references to Cursor skill directories. Keep the feature coverage, live verification, safety invariants, evidence retention, cleanup, and edit-scope requirements intact.
