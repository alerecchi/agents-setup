# Agent setup

## Skills

- `implement-ticket`: Implements a specification or ticket using the project's coding standards, test-driven development, code review, and the final done gate
- `staff-code-review`: Performs a skeptical, staff-level audit of code changes for correctness, security, reliability, architecture, unnecessary complexity, and test quality
- `task-done`: Selects and runs a quick or full completion gate, verifies relevant checks and reviews, and reports whether implementation work is ready to be considered done
- `tickets-review`: Audits implementation tickets against a PRD for missing, partial, contradictory, vague, or out-of-scope work
- `use-jj`: Guides safe, intent-first repository workflows through Jujutsu, including changes, synchronization, publishing, conflict recovery, and task workspaces

## Sub Agents

- `Ticket Closer` (`ticket-closer.toml`): A GPT-6 Luna sub-agent with high reasoning effort that follows the global `close-ticket` skill
- `staff-code-reviewer`: A read-only Codex sub-agent that follows the global `staff-code-review` skill
- `matt-pocock-reviewer`: A read-only GPT-6.1 Sol sub-agent that follows the globally installed `code-review` skill to check changes against project standards and the requested specification
- `ticket-reviewer`: A read-only Codex sub-agent that follows the global `tickets-review` skill to validate that implementation tickets accurately represent a PRD

The global `staff-code-review`, `close-ticket`, and `tickets-review` entries currently symlink to their corresponding project skills.

Project-scoped copies of these profiles live in `.codex/agents/` and are loaded for this repository when it is trusted. Keep `subagents/` as the source of truth and copy its files into `.codex/agents/` after updating them. To install profiles for all projects, copy them as regular files into `${CODEX_HOME:-$HOME/.codex}/agents/`. On the local Codex build, symlinked profile files failed to load.

## Maintainer only section

- `skill-fetcher/`: Imports GitHub skill directories, records one LLM adaptation
  per skill, and prepares upstream updates for review. Its [maintainer skill](maintainers-only/skill-fetcher/SKILL.md)
  guides adaptation, licensing, attribution, and explicit acceptance.
  Requires Python 3.10+ and Git; uses existing Git authentication.
  The repository skill link is `.agents/skills/skill-fetcher`.

  ```sh
  python3 maintainers-only/skill-fetcher/scripts/skill_fetcher.py import https://github.com/OWNER/REPO/tree/main/skills/NAME
  python3 maintainers-only/skill-fetcher/scripts/skill_fetcher.py update NAME
  python3 maintainers-only/skill-fetcher/scripts/skill_fetcher.py adapt NAME --capture-local
  ```

  Each command prints a proposal ID and directory. Review the source, edit the
  proposed result and adaptation instruction, and complete `review.json` with
  an agent. Use `choose ID reapply|change|upstream|skip` before editing an import
  or update, then `show ID`, `seal ID`, and explicitly `apply ID` to accept.
  Accepted originals, results, instructions, and provenance are versioned under
  `maintainers-only/skill-fetcher/records/`; pending proposals and recovery
  journals live in ignored `.scratch/`. Run `recover` after an interrupted apply.
- `use-jj-maintainers-only/evaluation/run`: Runs the hermetic deterministic and
  fresh-agent release gate for the `use-jj` skill. Evaluation
  assets remain structurally outside the distributable skill.
- `use-jj-maintainers-only/refresh-jj-version/`: Provides the separately
  selected, human-only workflow for refreshing `use-jj` to one exact stable
  jj release. It leaves a fully evaluated local working-copy change and never
  publishes it.

## License

This project is open-source and available under the [MIT License](LICENSE).
