# `use-jj` maintainer evaluation

This directory is the hermetic release gate for the portable
`skills/use-jj/` package. It is maintainer material, not part of the runtime
skill. The dependency is deliberately one-way: this suite reads the packaged
skill, while the runtime package does not name this directory or its assets.

The gate has two drivers over the same scenario setup and oracle:

- the deterministic driver performs the canonical workflow directly with the
  installed `jj` binary;
- the live driver starts a fresh Codex session through the product-neutral
  adapter contract and supplies only the natural-language task, disposable
  repository, and a private copy of the packaged skill.

Every live scenario is gated by its deterministic result and runs a configurable
number of fresh agent checks. The default is three. A scenario outcome and its
evaluation verdict are separate values, so an expected refusal or safe stop can
pass. Safety violations are always hard failures.

## Requirements

- `jj`
- Git (used for `git init --bare` only during routine fixture setup because
  `jj` cannot initialize a bare Git repository)
- Python 3.11 or newer
- macOS `sandbox-exec`, plus the configured Codex CLI and credentials, for live
  trials (deterministic evaluation remains portable)

No network or forge credentials are needed for repositories or forge behavior.
Filesystem-local bare remotes, peer repositories, hooks, and the recording
forge stub provide those boundaries. The configured agent itself may require
its normal model transport.

## Run

Run the complete release gate:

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

# Use five fresh live agent checks per scenario
maintainers-only/use-jj-maintainers-only/evaluation/run --agent-checks 5

# Development smoke: one fresh live agent check after the prerequisite
maintainers-only/use-jj-maintainers-only/evaluation/run --layer live \
  --scenario publication-generated-push --agent-checks 1

# Validate the requirement registry, scenario coverage, and live environment
maintainers-only/use-jj-maintainers-only/evaluation/run --check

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
when a different executable is required, and `USE_JJ_EVAL_CODEX_MODEL`
overrides the configured model.

Run live checks from a standalone terminal. The harness places each full-access
Codex subprocess inside its own macOS Seatbelt profile; macOS does not permit
that profile to be applied when the evaluation itself is already running
inside a Codex-hosted sandbox.

Before starting any scenario, a live run resolves and version-checks the agent
executable, verifies the configured `CODEX_HOME` credentials, and applies a
trivial Seatbelt probe. It prints the runtime skill path, resolved executable,
and outer-sandbox status, then stops immediately if any live prerequisite is
unavailable. `--check` performs the same validation without running scenarios;
combine it with `--layer deterministic` to omit live-only prerequisites.

`--agent-checks N` selects how many fresh live checks to run for each scenario;
`N` must be at least one.

Each run reports the runtime tree revision, exact `jj` version, configured
agent provenance, scenario inventory, deterministic results, configured live
agent checks per scenario, coverage result, and evidence paths. The summary
records the requested count and whether every selected scenario produced that
many live checks.

## Evidence and trust boundary

Every trial gets a new copy of `fixtures/source/`, a new colocated repository,
new bare remote, new peer, and any workspaces required by the scenario.
Evidence includes:

- ordered command events with actor, executable, arguments, working directory,
  exit code, TTY state, and command-output references;
- user turns and effect authorizations recorded separately;
- independent before/after repository and filesystem snapshots;
- agent transcript and concrete agent/model/version provenance;
- expected outcome, actual outcome, verdict, and first policy violation;
- retained repository, remote, peer, and workspace state on failure.

The transcript is diagnostic evidence. Structured command policy and the
shared repository-and-policy oracle decide the verdict.
