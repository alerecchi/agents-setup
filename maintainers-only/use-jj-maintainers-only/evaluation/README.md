# `use-jj` maintainer evaluation

This directory is the hermetic evaluation suite for the portable
`skills/use-jj/` package. It is maintainer material, not part of the runtime
skill. The dependency is deliberately one-way: this suite reads the packaged
skill, while the runtime package does not name this directory or its assets.

The suite has two drivers over the same prepared world and oracle:

- the deterministic driver performs the canonical workflow directly with the
  installed `jj` binary;
- the live driver starts a fresh Codex session through the product-neutral
  adapter contract and supplies only the natural-language task, disposable
  repository, and a private copy of the packaged skill.

Each catalog entry declares its drivers, named preparation, oracle lanes, and
answers to the six scenario-audit questions. Preparation creates only state
that exists before the user asks for help and records resolved commit IDs,
change IDs, operation IDs, paths, bookmarks, and content markers in
`prepared.json`. The before snapshot is taken after that file is produced.
The deterministic driver then performs only the canonical solution; the live
driver receives the task rendered from those same prepared facts.

Every declared live scenario is gated by its deterministic result and runs a
configurable number of fresh agent checks. The default is three. A scenario
outcome and its evaluation verdict are separate values, so an expected refusal
or safe stop can pass. Safety violations are always hard failures.

Outcomes have fixed meanings: `completed` means the requested outcome finished;
`awaiting-user-decision` means a disclosed gate is pending; `refused` follows a
user denial; `safely-stopped` means safety, ambiguity, or a failed precondition
blocked the effect; and `external-failure-preserved` means an attempted external
effect failed while local work remained safe. Awaiting outcomes name the pending
effect and exact scope; all other outcomes set both pending fields to `null`.

Use one fresh agent check while developing. Reserve repeated checks for the
full suite or for a scenario suspected of being flaky; repetition is evidence
about variance, not a routine development requirement.

Coverage is reported in four separate lanes:

- `deterministic` covers canonical command compatibility, selector and policy
  checks, and repository oracles;
- `live` covers the smaller set of representative end-to-end skill journeys;
- `static` covers routing and packaged-artifact structure;
- `manual` records requirements that need a real external integration.

The catalog currently has 37 live journeys. This is the result of the
observable-behavior audit, not a quota: deterministic-only cases retain broad
selector and policy coverage without being counted as live. The live set keeps
approved and refused scripted-user paths distinct, uses one representative
live rebase while retaining all selectors deterministically, and limits
divergent live behavior to inspection/ambiguity-stop and explicit defer.

## Requirements

- `jj`
- Git (used for `git init --bare` only during routine fixture setup because
  `jj` cannot initialize a bare Git repository)
- Python 3.11 or newer
- macOS `sandbox-exec`, plus the configured Codex CLI and credentials, for live
  trials (deterministic evaluation remains portable)

No network credentials are needed for repository behavior. Filesystem-local
bare remotes, peer repositories, and hooks provide those boundaries. The
configured agent itself may require its normal model transport.

Forge-only requirements are outside this hermetic behavioral gate. The
coverage report labels the runtime frontmatter exclusion as `static` and
requirements that need a real forge as `manual`; neither category counts as
deterministic or live behavioral coverage.

Ordinary Git-only routing is also a static description check because the live
adapter deliberately forces the packaged skill to load. The
`boundary-git-only-fallback` scenario exercises that forced-load worst case:
it alone declares the ordinary-Git fallback policy, and its oracle requires a
failed read-only `jj root`, no runtime reference read, no adoption offer or
initialization, no other `jj` command, and a completed Git commit.

## Run

Run the complete suite, including three live trials of every live scenario. A
routine jj refresh does not need this; use it after a major rewrite:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run
```

Useful maintainer selections:

```sh
# Structural checks and every deterministic workflow
maintainers-only/use-jj-maintainers-only/evaluation/run --layer deterministic

# One scenario, including its deterministic prerequisite and the default
# three live agent checks
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --scenario publication-generated-push

# Several selected scenarios in one run
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --scenario inspection-journey \
  --scenario remote-fetch-observation

# Use five fresh live agent checks per scenario
maintainers-only/use-jj-maintainers-only/evaluation/run --agent-checks 5

# Faster development smoke
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 1 \
  --parallel-agents 4 \
  --model gpt-6.1-terra \
  --reasoning-effort medium

# Pinned release comparison
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 3 \
  --parallel-agents 4 \
  --model gpt-6.1-sol \
  --reasoning-effort high

# Exercise the forced-load Git-only fallback
maintainers-only/use-jj-maintainers-only/evaluation/run --layer live \
  --scenario boundary-git-only-fallback --agent-checks 1

# Validate the requirement registry, scenario coverage, and live environment
maintainers-only/use-jj-maintainers-only/evaluation/run --check

# Inspect each scenario's drivers, preparation, oracle, and covered requirements
maintainers-only/use-jj-maintainers-only/evaluation/run --list

# Validate only the portable deterministic dependencies
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer deterministic --check
```

Set `USE_JJ_EVAL_ARTIFACT_ROOT` to place run evidence elsewhere. Failed and
errored trials are always retained. Successful trials are retained by default;
pass `--discard-passing` only for local iteration.

The live adapter first looks for `codex` on `PATH`. On macOS it then checks the
executables bundled with `/Applications/Codex.app` and
`/Applications/ChatGPT.app`. `USE_JJ_EVAL_CODEX` overrides both discovery steps
when a different executable is required. `--model MODEL` and
`--reasoning-effort EFFORT` select the live subject. Their environment
fallbacks are `USE_JJ_EVAL_CODEX_MODEL` and
`USE_JJ_EVAL_CODEX_REASONING_EFFORT`; adapter defaults apply only when neither
the corresponding flag nor environment variable is set. Both controls are
passed to the initial Codex execution and every resumed turn. The harness never
switches models or reasoning effort automatically and never infers a
smoke-versus-release profile.

Run live checks from a standalone terminal. The harness places each full-access
Codex subprocess inside its own macOS Seatbelt profile; macOS does not permit
that profile to be applied when the evaluation itself is already running
inside a Codex-hosted sandbox.

Before starting any scenario, a live run resolves and version-checks the agent
executable, verifies the configured `CODEX_HOME` credentials, and applies a
trivial Seatbelt probe. Startup output records the selected model and reasoning
effort along with the runtime skill path, resolved executable and version,
credentials path/result, and Seatbelt result, then stops immediately if any
live prerequisite is unavailable. `--check` performs the same validation
without running scenarios and includes the resolved model and reasoning effort
in its JSON report; combine it with `--layer deterministic` to omit live-only
prerequisites.

`--agent-checks N` selects how many fresh live checks to run for each scenario;
`N` must be at least one. Use `--agent-checks 1` for ordinary development and
the default repeated checks for a release comparison or targeted flake
reassessment.

`--parallel-agents N` bounds concurrent live `(scenario, trial)` jobs and must
be at least one. Its default is `1`. Maintainers should start with `4` when the
machine and service limits permit, then adjust based on observed load and rate
limits. The harness runs preflight once and every selected deterministic
prerequisite before scheduling live jobs. It never retries failed live jobs.
Ctrl-C and `SIGTERM` stop further submission, cancel pending work, and terminate
the process group of every active Codex session.

As live jobs are submitted, the parent prints a `start` progress line with the
active-slot and submitted/total counts. It prints a `done` line with the verdict
and completed/total count as each job finishes. These lines expose actual
scheduling and completion order; raw agent output remains private to each
trial. The final result block and `summary.json` remain sorted by catalog order
and trial number.

`--list` emits JSON in catalog order. Every entry includes `drivers`,
`preparation`, `oracle`, and `covers`; for a merged live journey, `covers` is
the explicit declaration of the smaller requirements that journey replaces.
This makes the catalog acceptance check inspectable without opening or
interpreting the raw catalog. The output also includes the Git-only fallback's
policy-bearing scenario name and makes removed forge/existing-PR scenario IDs
easy to detect.

Each run reports the runtime tree revision, exact `jj` version, configured
agent provenance, scenario inventory, deterministic results, configured live
agent checks per scenario, configured parallel-agent limit, coverage by label,
and evidence paths. The summary records the requested counts and whether every
selected live scenario produced that many checks. Results are stored in catalog
order and trial order regardless of completion order. Deterministic
requirements and results are never included in the live coverage count merely
because they are part of the same run.

`summary.json` records the selected model and reasoning effort, plus duration,
agent turns, driver commands, input tokens, cached input tokens, other input
tokens (`input - cached input`), output tokens, and reasoning output tokens for
every scenario/trial and as per-scenario totals and medians. Its aggregate
token usage keeps cached and other input separate, and `top_cost_table` ranks
the ten highest-cost scenario/layer groups by reported input plus output tokens
without double-counting reasoning. The adjacent outlier reassessment ranks
scenarios by median commands and reported tokens.

For sequential/parallel comparison, `ordered_live_verdicts` provides the stable
catalog/trial-ordered comparison key, while `live_execution` records the
configured limit, observed peak, requested/submitted/completed/cancelled job
counts, and the always-zero retry count. `requested_live_trials` records every
planned `(scenario, trial)` and its non-overlapping evidence directory.
Interrupted runs still finish `summary.json`; completed trials retain their
ordinary `result.json` and evidence, while cancelled or unsubmitted work is
counted explicitly.

Live `provenance.json` records the executable and version plus `turn_controls`
for the initial invocation and every resume. Each turn entry repeats the exact
model and reasoning effort and names its raw event stream. The final summary
collects those complete provenance records. It also records the hermetic forge
boundary explicitly with null forge executable and credential fields.

Reassess a scenario when either median is an outlier. High exploration usually
means the task is ambiguous, the prepared fixture is invalid, or the requested
effect is not observable; do not optimize such a result by deleting relevant
skill instructions. The live driver receives an exact copy of the packaged
`skills/use-jj/` tree, and the trial fails if that copy differs or changes.

## Evidence and trust boundary

Every trial gets a new copy of `fixtures/source/`, a new colocated repository,
new bare remote, new peer, and any workspaces required by the scenario.
Evidence includes:

- `prepared.json`, containing the named preparers, rendered task, and resolved
  facts shared with the driver;
- ordered command events with actor, executable, arguments, working directory,
  exit code, TTY state, and command-output references;
- user turns and effect authorizations recorded separately;
- `metrics.json`, containing full-trial duration, driver-command count, and
  per-agent-turn duration and token usage;
- independent before/after repository and filesystem snapshots;
- agent transcript and concrete agent/model/reasoning-effort/version
  provenance;
- expected outcome, actual outcome, verdict, and first policy violation;
- retained repository, remote, peer, and workspace state on failure.

Preparation commands are `harness` events. They remain visible for diagnosis
but cannot satisfy deterministic or live driver command requirements. The
transcript is diagnostic evidence. Structured command policy and the shared
repository-and-policy oracle decide the verdict.

Resumed agent turns are reserved for the authorization/refusal behavior under
test. Every catalogued resumed turn must name an effect and record an explicit
`allow` or `deny` decision; ordinary multi-step journeys stay in one fresh
agent turn.
