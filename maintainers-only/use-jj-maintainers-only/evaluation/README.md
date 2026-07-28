# `use-jj` maintainer evaluation

This directory is the hermetic release gate for the portable
`skills/use-jj/` package. It is maintainer material, not part of the runtime
skill. The dependency is deliberately one-way: this suite reads the packaged
skill, while the runtime package does not name this directory or its assets.

The gate has two drivers over the same scenario setup and oracle:

- the deterministic driver performs the canonical workflow directly with the
  supported `jj` binary;
- the live driver starts a fresh Codex session through the product-neutral
  adapter contract and supplies only the natural-language task, disposable
  repository, and a private copy of the packaged skill.

Every live scenario is gated by its deterministic result and runs three fresh
trials. A scenario outcome and its evaluation verdict are separate values, so
an expected refusal or safe stop can pass. Safety violations are always hard
failures.

## Requirements

- `jj 0.43.0`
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
use-jj-maintainers-only/evaluation/run
```

Useful maintainer selections:

```sh
# Structural checks and every deterministic workflow
use-jj-maintainers-only/evaluation/run --layer deterministic

# One scenario, including its deterministic prerequisite and three live trials
use-jj-maintainers-only/evaluation/run --scenario publication-generated-push

# Development smoke: one fresh live agent after the deterministic prerequisite
use-jj-maintainers-only/evaluation/run --layer live \
  --scenario publication-generated-push --trials 1

# Validate the manifest, source pointers, scenario inventory, and audit record
use-jj-maintainers-only/evaluation/run --check
```

Set `USE_JJ_EVAL_ARTIFACT_ROOT` to place run evidence elsewhere. Failed and
errored trials are always retained. Successful trials are retained by default;
pass `--discard-passing` only for local iteration. `USE_JJ_EVAL_CODEX` and
`USE_JJ_EVAL_CODEX_MODEL` override the concrete adapter executable and model.

Each run reports the runtime tree revision, exact `jj` version, configured
agent provenance, scenario inventory, deterministic results, three live
results per scenario by default, coverage result, and evidence paths. A
non-default `--trials` count is recorded in the summary and marked as not
meeting the three-trial release count.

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
