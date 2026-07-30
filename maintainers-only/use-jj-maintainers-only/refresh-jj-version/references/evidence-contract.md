# Version-refresh evidence contract

Create the evidence directory automatically under
`use-jj-maintainers-only/refresh-evidence/<resolved-version>-<UTC-run-id>/`.
Use a new directory for every attempt; never ask the maintainer to choose the
path. The repository ignores this tree. Keep it outside the distributable
`use-jj` package and do not overwrite or erase failed iterations.

## Required layout

The harness may add files, but preserve this logical structure:

```text
<evidence-run>/
├── inputs.json
├── baseline/
│   ├── vcs.json
│   ├── status.txt
│   ├── working-copy.patch
│   └── package-hashes.json
├── inventory.before.jsonl
├── inventory.after.jsonl
├── inventory-review.tsv
├── authority.tsv
├── impact/
│   ├── 001-frozen.tsv
│   └── <later-revisions>.tsv
├── help/
├── sources/
├── evaluation-runs/
├── final-gate/
├── final-working-copy.patch
└── REPORT.md
```

Store command lines as argument arrays where practical. Record timestamps in
UTC. Do not record credentials, tokens, unrelated environment variables, or
unredacted secrets.

## Inputs and target

In `inputs.json`, record:

- the original selector and resolved exact stable version;
- the official release-list and changelog locators used for resolution;
- any supplied official source constraint;
- runtime, scenario-catalog, evaluation-entry-point, and evidence paths;
- how the binary was selected;
- its resolved path, `--version` output, and file hash.

Record a stopped run when target resolution or binary validation fails. Do not
inspect the repository merely to make a failed precondition report richer.

## VCS baseline

Capture before edits:

- repository root and current operation ID;
- current working-copy change ID and commit ID;
- current material state and repository status;
- the scoped baseline patch and package file hashes;
- the original supported-version declaration;
- pre-existing and unrelated working-copy changes;
- evaluation configuration and clean-room adapter provenance.

Use this baseline for comparison and recovery. Do not silently discard or
absorb pre-existing material into the refresh scope.

## Inventory review

Record one row per version-sensitive item:

```text
inventory-id | source locator | classification | requirement ids | review reason
```

Use `command`, `option`, `behavioral-claim`, `version-declaration`, or
`not-version-sensitive`. Split each command form and individual option into its
own row. Account for every focused scanner record, including records classified
as not version-sensitive. Keep the requirement registry as the stable
behavioral inventory and the focused scan as the runtime-text drift detector.

## Authority ledger

Record:

```text
inventory-id | authority kind | exact locator | checked-at | result | evidence path | conclusion
```

Use the exact installed target binary's focused help for commands and options.
Use official release notes or documentation for semantics. Store hashes and
precise locators; avoid copying long passages.

## Impact ledger

Record:

```text
inventory-id | disposition | runtime paths and focused-block ids | requirement ids | scenario ids | maintainer-only effects | rationale
```

Use `unchanged`, `update`, `remove`, or `blocked`. A blocked row prevents edits.
Every update or removal must name exact runtime and evaluation effects. Every
unchanged row must explain why no edit is needed. Never modify a path or hunk
outside the latest frozen ledger.

If new impact appears, preserve the earlier frozen ledger, add a numbered
revision describing the discovery, and return to authority and impact review.

## Evaluation iterations

Give every run its own directory. Record:

- working-copy revision identity and package hashes;
- command, start and finish timestamps, exit code, and stdout/stderr pointers;
- installed target-binary identity;
- adapter, agent, model, and version provenance;
- selected scenarios, layers, and trial count;
- structural, boundary, inventory, help, deterministic, and live results;
- retained artifacts, failures, diagnoses, and resulting fix revision.

Mark filtered or targeted runs as diagnostic. Mark exactly one unfiltered,
three-trial, post-final-edit run as `final-gate`; otherwise leave the refresh
blocked.

## Final report

In `REPORT.md`, state:

- old version, target selector, and resolved target version;
- exact binary path, reported version, and hash;
- official sources and access dates;
- changed, removed, unchanged, and unresolved inventory counts;
- runtime and maintainer-only files changed;
- requirement-registry and scenario effects;
- every evaluation/fix iteration and its working-copy revision;
- final-gate results and artifact links;
- retained failures or ambiguities;
- final local working-copy change ID, commit ID, and material state;
- baseline-relative patch path;
- that a passing local refresh is review state and does not yet change the
  officially supported release;
- that no push, tag, release, publication, pull request, or forge write occurred.
