# Agent setup

## Skills

- `implement-ticket`: Implements a specification or ticket using the project's coding standards, test-driven development, code review, and the final done gate
- `staff-code-review`: Performs a skeptical, staff-level audit of code changes for correctness, security, reliability, architecture, unnecessary complexity, and test quality
- `task-done`: Selects and runs a quick or full completion gate, verifies relevant checks and reviews, and reports whether implementation work is ready to be considered done
- `tickets-review`: Audits implementation tickets against a PRD for missing, partial, contradictory, vague, or out-of-scope work
- `use-jj`: Guides safe, intent-first repository workflows through Jujutsu, including changes, synchronization, publishing, conflict recovery, and task workspaces

## Sub Agents

- `staff-code-reviewer`: A read-only Codex sub-agent that uses `staff-code-review` to review code changes for correctness, security, production risk, architecture fit, and test quality
- `ticket-reviewer`: A read-only Codex sub-agent that uses `tickets-review` to validate that implementation tickets accurately represent a PRD

## Maintainer only section

- `use-jj-maintainers-only/evaluation/run`: Runs the hermetic deterministic and
  fresh-agent release gate for the `use-jj` skill. Evaluation
  assets remain structurally outside the distributable skill.
- `use-jj-maintainers-only/refresh-jj-version/`: Provides the separately
  selected, human-only workflow for refreshing `use-jj` to one exact stable
  jj release. It leaves a fully evaluated local working-copy change and never
  publishes it.

## License

This project is open-source and available under the [MIT License](LICENSE).
