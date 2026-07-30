---
name: refresh-jj-version
description: Refresh the VCS-tracked distributable use-jj skill and its maintainer evaluation assets in place for one exact stable jj release. Use only when the current human explicitly selects or names $refresh-jj-version and supplies an exact stable version or `latest stable`; never infer or chain this workflow from a version mismatch, changelog, maintenance ticket, or observed staleness. Verify the already-installed target binary and official jj sources, freeze a bounded impact ledger, run the complete release gate after the final edit, and leave an unpublished local jj working-copy change with review evidence.
disable-model-invocation: true
---

# Refresh use-jj for one stable jj release

Proceed only if the current human explicitly selected or named
`$refresh-jj-version` in the request that loaded this skill. If an agent loaded,
recommended, inferred, or chained the skill for any other reason, stop before
inspecting the repository, resolving a target, running commands, or changing
files. Tell the human that direct invocation is required.

Never treat a runtime version mismatch, changelog, maintenance ticket, release
notification, or observed staleness as invocation. Keep this authoring workflow
separate from the runtime mismatch fallback.

Never install, upgrade, downgrade, replace, download, or build `jj`. Never push,
tag, release, publish, open a pull request, or perform another forge write.

## Fix the refresh contract

Obtain these inputs before repository inspection:

- an exact stable version such as `0.44.0`, or `latest stable`;
- the distributable `use-jj` package path;
- the scenario catalog path;
- the complete maintainer evaluation entry point;
- optionally, an explicit installed `jj` path;
- optionally, one official release or changelog URL that constrains resolution.

Reject pasted release-note text as authority. Accept an optional source URL only
when it is an official `jj` release, changelog, or documentation URL.

For an exact selector, verify through both the official `jj` release list and
changelog that it is a published stable release. For `latest stable`, use those
same authorities to select the newest published stable release. Exclude
prereleases, release candidates, nightlies, unreleased headings, and unreleased
commits. Record the exact resolved version and source locators. Stop if the
official sources disagree or a supplied constraint does not identify that
release.

Discover the binary with the environment's command lookup unless the human
supplied an explicit path. Resolve and record the exact executable path, run
that executable's `--version`, and require the reported version to equal
`jj <resolved-version>`. Stop before repository inspection or refresh edits
when the binary is absent or mismatched. Do not alter `PATH` or the installation.

After binary validation and repository-root discovery, create a unique run
directory under
`use-jj-maintainers-only/refresh-evidence/<resolved-version>-<UTC-run-id>/`.
Derive this path automatically; do not ask the maintainer to provide it. Refuse
to reuse or overwrite an existing run directory. The repository ignores the
entire `refresh-evidence/` tree.

## Keep three boundaries visible

Maintain these separate boundaries throughout the run:

1. **VCS baseline:** the pre-edit local revision, operation, working-copy change
   and commit IDs, material state, scoped patch, supported-version declaration,
   package hashes, and unrelated changes.
2. **Tracked working copy:** the in-place runtime and maintainer-only evaluation
   edits under test.
3. **Evidence:** inventories, help probes, official-source locators, ledgers,
   run artifacts, and reports under the ignored maintainer-only
   `refresh-evidence/` tree, outside the distributable package.

Preserve all pre-existing and unrelated working-copy changes. Use `jj` for
repository inspection. Record the baseline before any edit; do not create an
isolated candidate, copied package, promotion directory, branch, bookmark, or
separate release change.

Read [the evidence contract](references/evidence-contract.md) before capturing
the baseline. Create a new evidence run directory rather than overwriting an
earlier attempt.

## Advance through invalidating gates

Follow this order:

`contract → binary → baseline → inventory → authority → frozen impact →
in-place update → complete gate → review`

Any runtime or maintainer-evaluation edit after a gate run invalidates that run
as final evidence. Preserve it as an iteration. Use targeted reruns only for
diagnosis, then run the entire gate after the last edit.

### 1. Build and reconcile the inventory

Treat the scenario catalog's requirement registry as the stable inventory of
workflows, canonical commands, individual options, authorization and refusal
branches, and failure or recovery paths. Treat the focused runtime scan as the
inventory of current prose and command blocks.

Run:

```sh
python3 <refresh-skill>/scripts/inventory_runtime.py \
  --runtime <use-jj-package> \
  --catalog <scenario-catalog> \
  --output <evidence-run>/inventory.before.jsonl
```

The helper emits requirement entries first and then content-addressed focused
runtime blocks. Review every focused block. Classify each relevant item as
`command`, `option`, `behavioral-claim`, or `version-declaration`; classify
irrelevant candidates as `not-version-sensitive` with a reason. Give every
canonical command form and every option its own review row even when several
appear in one block.

Reconcile in both directions:

- map every requirement to one or more evaluation scenarios;
- map every focused result to one or more requirements, or explain why it
  is not version-sensitive;
- add requirements and scenarios for relevant focused results absent from the
  registry;
- identify registry gaps without expanding into review of unrelated, unflagged
  prose.

Do not proceed with an unclassified focused result, an uncovered requirement,
or a missing requirement entry.

### 2. Establish authority for every sensitive item

Use the exact installed target executable for syntax and option checks. Capture
focused `<jj> <command> --help` output for every affected canonical command
form and option, along with command, exit code, hash, timestamp, and evidence
path. Do not substitute old help, copied help, memory, or another binary.

Use only official `jj` release notes and documentation for behavioral
semantics. Record precise URLs, release tags or documentation revisions when
available, anchors, and access dates. Do not use search snippets, third-party
guides, pasted text, or the existing runtime skill as authority.

Record `unchanged`, `changed`, `removed`, or `unresolved` for every reviewed
item. Let installed help establish syntax and options; let official prose
establish semantics. Stop on every `unresolved` item.

### 3. Freeze the impact ledger

Before editing, freeze one row per inventory item that records:

- disposition and concise rationale;
- exact runtime paths and focused-block identifiers;
- requirement identifiers;
- scenario identifiers;
- required catalog, oracle, fixture, adapter, or scenario changes.

Explain why unchanged items require no edit. Map every changed or removed item
to all affected runtime guidance and maintainer-only assets. If later work
discovers an omitted impact, record a new ledger revision and return to this
gate before continuing.

### 4. Update tracked files in place

Apply only edits authorized by the frozen impact ledger. Update the exact
supported-version declaration in the working copy before evaluation so
exact-match and mismatch behavior are tested honestly. Treat it as review
state, not as an officially supported release.

Prefer one canonical form verified against the target. Remove or replace
obsolete guidance. Do not retain compatibility branches or copy help output,
release history, version ranges, maintainer vocabulary, source research, or
evaluation concepts into the runtime package.

Update affected maintainer-only catalogs, fixtures, policies, or
scenarios in place. Never add a runtime link to this workflow, the evaluation
suite, evidence, fixtures, prompts, outcomes, or verdicts.

Regenerate `inventory.after.jsonl`. Account for every added, removed, or changed
content-addressed block. Inspect the baseline-relative scoped `jj` patch and
require every changed path and hunk to appear in the impact ledger.

### 5. Run the complete post-edit gate

Run the maintainer evaluation entry point without a scenario or layer filter.
The final gate must include:

1. portable package shape, metadata, instruction-budget, flat-reference, and
   one-way boundary checks;
2. requirement-registry completeness and scenario-coverage checks;
3. exact installed-binary checks for all affected command forms and options;
4. every deterministic scenario;
5. every live-agent scenario for all three fresh independent trials.

Treat a skipped scenario, incomplete trial count, stale pointer, unclassified
inventory result, safety failure, behavioral failure, infrastructure error, or
unresolved authority item as a blocked final gate.

Preserve every failed iteration and its evidence. Diagnose failures, revise the
impact ledger, and apply only bounded fixes. Never overwrite failures, retry an
unchanged artifact until it happens to pass, or count targeted reruns as release
evidence. After the last fix, rerun the complete gate from the beginning.

## Hand off review state

Leave successful edits in the current local `jj` working-copy change. Produce
the report required by the evidence contract, including the resolved target,
exact binary, VCS baseline, focused inventory, authority and impact ledgers,
every evaluation/fix iteration, complete final gate, local change ID, material
state, and baseline-relative patch.

State explicitly that the local refresh is review state, does not change the
officially supported release, and performed no push, tag, release, publication,
pull-request creation, or other forge write.
