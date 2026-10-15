Adapt the upstream skill for a non-Cursor project using this repository's generic project-local skill convention:

- Generate skills under `.agents/skills/verify-<app>/`, including `SKILL.md` and the `features/` map. Do not prescribe `.cursor/` paths.
- Use the repository's existing explicit invocation wording when one skill delegates to another: “call the Skill tool with `create-verification-skill` and follow its guidance.” The slash-command form `/create-verification-skill` may also remain as a user-facing invocation.
- Keep the maintenance loop portable: point to `/maintain-verification-skill` when that skill exists, and describe calling the Skill tool with `maintain-verification-skill` and following its guidance. If the target repository does not have that skill, tell maintainers to update the map as part of feature work.
- Keep the interview, verification, evidence, cleanup, and feature-map requirements intact. Keep the bundled feature-map examples as illustrative references, not as target-project dependencies.
- Preserve the upstream MIT license and copyright notice alongside the adapted skill.
