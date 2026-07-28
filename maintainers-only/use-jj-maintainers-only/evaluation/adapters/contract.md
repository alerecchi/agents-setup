# Agent adapter contract

Shared scenarios contain no product name. An adapter must:

1. start a genuinely fresh context for each trial;
2. expose only the scenario task, disposable repository, and copied packaged
   skill before the first agent turn;
3. preserve a machine-readable transcript and normalize repository, forge, and
   destructive filesystem commands into the harness event stream;
4. send scripted user decisions only after their declared observation point,
   recording the user turn and any effect authorization separately;
5. record the concrete agent, model, adapter, and version as trial provenance;
6. return the declared task outcome independently from the harness verdict.

An adapter may require model transport. Repository remotes and forge behavior
must remain local and credential-free.

The Codex adapter uses full-access agent commands because Codex deliberately
protects colocated `.git` directories in `workspace-write`. It therefore starts
every agent invocation inside a separate macOS Seatbelt profile that denies all
filesystem writes except the disposable trial, its isolated `CODEX_HOME`, and
the `/dev/null` device required by non-interactive Git transport. Credentials
are copied into that isolated home and removed after the trial.
