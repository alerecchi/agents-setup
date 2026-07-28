# Refresh `use-jj` for a new jj release

This maintainer-only skill updates the tracked `skills/use-jj` package and its
evaluation assets for one exact stable jj release. It validates the result
locally and leaves a reviewable jj working-copy change. It never installs jj or
publishes repository or forge state.

## Before invoking

Ensure:

- the target jj binary is already installed;
- the binary reports exactly the requested stable version;
- official jj releases, changelog, and documentation are accessible;
- the evaluation adapter is configured for the required fresh-agent trials.

The workflow stops rather than installing, replacing, upgrading, downgrading,
or building jj when the target binary is missing or mismatched.

The workflow automatically creates a unique evidence directory under
`use-jj-maintainers-only/refresh-evidence/`. The repository ignores that entire
directory; the maintainer does not provide an evidence path.

## What the maintainer provides

Required:

- **Target selector:** an exact stable version such as `0.43.0`, or
  `latest stable`.
- **Runtime package:** normally `skills/use-jj`.
- **Prescribed-surface manifest:** normally
  `use-jj-maintainers-only/evaluation/manifest/prescribed-surface.json`.
- **Evaluation entry point:** normally
  `use-jj-maintainers-only/evaluation/run`.

Optional:

- **Binary path:** an explicit path to an already-installed jj binary. Without
  it, the workflow uses the environment's command lookup.
- **Official source constraint:** an official jj release or changelog URL for
  the requested version.

Do not provide pasted release-note text as authority.

## Invoke the workflow

The current human must explicitly name `$refresh-jj-version`; an agent may not
infer or chain this workflow. If the skill is not registered in the current
environment, include its repository path in the request.

From the repository root, give the agent a prompt like:

```text
Use $refresh-jj-version at
use-jj-maintainers-only/refresh-jj-version/SKILL.md.

Target selector: latest stable
Runtime package: skills/use-jj
Prescribed-surface manifest:
  use-jj-maintainers-only/evaluation/manifest/prescribed-surface.json
Evaluation entry point: use-jj-maintainers-only/evaluation/run
Optional binary path: /absolute/path/to/jj
Optional official source: https://github.com/jj-vcs/jj/releases/tag/vX.Y.Z
```

Omit either optional line when it is not needed and replace placeholders with
real values. The workflow derives a unique evidence path such as
`use-jj-maintainers-only/refresh-evidence/0.44.0-20260730T120000Z/`.

## What the workflow runs

The skill directs the agent through these gates:

1. Verify explicit human invocation and resolve the target through official
   sources.
2. Verify the exact already-installed target binary.
3. Record the jj baseline, existing working-copy material, and package hashes.
4. Generate `inventory.before.jsonl` from the manifest and focused runtime scan.
5. Verify syntax with installed help, verify semantics with official sources,
   and freeze the impact ledger.
6. Update only impact-listed runtime and maintainer-evaluation files in place.
7. Generate `inventory.after.jsonl` and reconcile every changed block.
8. Run the complete unfiltered release gate after the final edit.
9. Leave the local jj change and evidence report for human review.

The inventory commands used by the workflow are equivalent to:

```sh
python3 use-jj-maintainers-only/refresh-jj-version/scripts/inventory_runtime.py \
  --runtime skills/use-jj \
  --manifest \
    use-jj-maintainers-only/evaluation/manifest/prescribed-surface.json \
  --output \
    use-jj-maintainers-only/refresh-evidence/<run-id>/inventory.before.jsonl
```

Run the same command with `inventory.after.jsonl` after the final edit. The
output path must not already exist.

The final release gate is:

```sh
use-jj-maintainers-only/evaluation/run
```

Do not add `--layer`, `--scenario`, or a reduced `--trials` value to the final
gate. Targeted runs are diagnostic only.

## Expected handoff

The completed run leaves:

- the updated runtime and evaluation files in the current local jj change;
- before/after inventories, authority and impact ledgers, retained iterations,
  and complete final-gate evidence;
- a baseline-relative patch and final report with the local change ID and
  material state;
- no push, tag, release, publication, pull request, or other forge write.

Read [the workflow](SKILL.md) for the controlling instructions and
[the evidence contract](references/evidence-contract.md) for the required
artifact details.
