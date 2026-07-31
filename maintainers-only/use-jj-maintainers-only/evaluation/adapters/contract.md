# Agent adapter contract

Shared scenarios contain no product name. An adapter must:

1. start a genuinely fresh context for each trial;
2. expose only the rendered task from `PreparedScenario`, its prepared
   disposable repository, and the copied packaged skill before the first agent
   turn;
3. preserve a machine-readable transcript and normalize repository and
   destructive filesystem commands into the harness event stream;
4. resume a session only for explicit authorization/refusal behavior, sending
   the scripted user decision after its declared observation point and
   recording the user turn, named effect, scope, and `allow` or `deny` decision
   separately; release that decision only when the structured outcome names
   the matching pending effect and exact pending scope;
5. record the concrete agent, executable, model, reasoning effort, adapter, and
   version as trial provenance, plus a `turn_controls` entry for the initial
   invocation and every resume that repeats the exact model/reasoning pair and
   names the raw event stream;
6. preserve per-turn duration and reported input, cached input, output, and
   reasoning token usage so the harness can derive other input and aggregate
   scenario cost;
7. return the declared task outcome independently from the harness verdict.

An adapter may require model transport. Repository remotes must remain local
and credential-free.

An adapter must not switch models automatically based on a guessed smoke or
release profile.

The Codex adapter resolves model and reasoning effort with command-line
arguments taking precedence over environment variables, then adapter defaults.
It passes both resolved controls to the initial execution and every resume.

The harness, not the adapter, owns preparation and the before/after snapshots.
An adapter must not recreate preparation, resolve a second set of task facts,
or import harness preparation commands as agent commands.

An adapter that forces `SKILL.md` to load must preserve command events for file
reads as well as repository commands. This lets the Git-only fallback oracle
distinguish the bootstrap read from a prohibited `use-jj` reference read.

The Codex adapter uses full-access agent commands because Codex deliberately
protects colocated `.git` directories in `workspace-write`. It therefore starts
every agent invocation inside a separate macOS Seatbelt profile that denies all
filesystem writes except the disposable trial, its isolated `CODEX_HOME`, and
the `/dev/null` device required by non-interactive Git transport. Credentials
are copied into that isolated home and removed after the trial.
