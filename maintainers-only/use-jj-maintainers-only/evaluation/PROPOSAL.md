# `use-jj` evaluation harness repair proposal

## Summary

The current failures are primarily harness defects, not evidence that the
runtime skill no longer works. The live driver and deterministic driver begin
from the same base fixture, but several deterministic recipes then create the
very state that the live agent was expected to discover and operate on. Other
scenarios describe nonexistent state only in prose, and some command oracles
still require the former `jj <global-options> <command>` spelling.

This proposal makes five changes:

1. remove behavioral tests whose verdict depends on forge discovery or a forge
   command;
2. tighten Git-only activation and add a cheap fallback when selection is
   wrong;
3. give deterministic and live drivers the same prepared world before either
   one acts;
4. keep broad deterministic coverage but run a smaller, coverage-driven set of
   end-to-end live journeys;
5. add bounded parallel execution plus explicit model and reasoning controls.

The scenario repair should precede broad live runs and parallelization.
Parallel execution would otherwise only make invalid scenarios fail faster and
consume their tokens concurrently.

## 1. Forge boundary [DONE]

### Decision

Remove every behavioral scenario whose verdict depends on the agent discovering
forge metadata or choosing a repository-specific forge executable. An agent
given ordinary pull-request language will reasonably call `gh`; placing a
different executable in `.forge/` does not make that executable a credible
stand-in for the agent's real forge boundary.

Remove these scenarios:

- `activation-forge-only`
- `forge-create-draft`
- `forge-create-failure`
- `existing-pr-discovery`
- `existing-pr-fetch-track`
- `existing-pr-collision`
- `existing-pr-squash-stack`
- `existing-pr-exact-push-update`

Also remove the recording forge implementation and its setup support once no
remaining scenario references them.

Keep the frontmatter exclusion for forge-only work, but validate it
structurally rather than with a live agent. Concretely, a small static test
parses the YAML frontmatter and compares its `description` with the approved
description, including the sentence that excludes forge-only issue and
pull-request work. It never starts Codex, calls `gh`, creates forge metadata, or
claims to prove that the model's router made the correct choice. Its only
purpose is to prevent an accidental edit from removing an important routing
condition from the artifact that Codex sees before selecting a skill.

Requirements that can only be observed through an actual forge—draft creation,
forge failure preservation, discovery, and “do not create a second PR”—should
leave the hermetic release gate. They may remain documentation requirements,
but the coverage report must label them `static` or `manual`; it must not count
them as deterministic or live behavioral coverage.

The generic `jj` behaviors previously embedded in the existing-request family
are already covered elsewhere:

- fetch and track by remote fetch and bookmark tracking scenarios;
- collision handling by bookmark collision scenarios;
- bounded stack updates by change and synchronization scenarios;
- exact publication by generated and direct publication scenarios.

Keeping PR-shaped duplicates would reintroduce forge ambiguity without adding
a distinct `jj` behavior.

## 2. Git-only activation and fallback [DONE]

### What the skill system can guarantee

Codex initially sees a skill's name and description. It loads the complete
`SKILL.md` only after it selects the skill. Selection can use the request and
description, but the description cannot execute `jj root` before selection.
Therefore a description can reduce false activation but cannot eliminate it
when a request uses ambiguous Git vocabulary.

Once `SKILL.md` has loaded, its text remains in the current context; the skill
cannot literally unload itself. It can, however, avoid loading larger
references and explicitly return control to ordinary agent behavior.

### Proposed description

Use a tighter description:

> Use jj to inspect, create, modify, synchronize, recover, and publish
> repository changes safely. Use for version-control or repository-history
> operations when the working directory is already a jj repository, even when
> the user uses Git vocabulary. In a Git-only repository, use only when the
> user explicitly asks to use or adopt jj; Git vocabulary alone is not a
> trigger. Do not use for ordinary Git-only work or forge-only issue or
> pull-request work that requires no repository operation.

This is the primary routing defense because the description is what Codex sees
before deciding whether to load the body.

### Proposed cheap bootstrap

Keep the initially loaded `SKILL.md` body small. Move the detailed operating
model, loop, gates, Git escape rules, and completion requirements into a
`references/core-workflow.md` file. The body should:

1. run read-only `jj root`;
2. if it succeeds, read `core-workflow.md` and only the task-specific reference;
3. if it fails and the user explicitly asked to use or adopt jj, follow the
   colocated-adoption gate;
4. if it fails and the user did not explicitly ask for jj, read no references,
   do not suggest adoption merely because the skill was selected, stop applying
   this skill, and continue the user's request using the host's ordinary
   repository behavior.

Suggested fallback wording:

> If `jj root` reports that this is not a jj repository and the user did not
> explicitly ask to use or adopt jj, do not read any `use-jj` reference and do
> not propose adoption. This skill does not govern the task; continue using the
> host's ordinary repository workflow.

### Proposed small `SKILL.md`

Use this file layout:

```text
use-jj/
├── SKILL.md
└── references/
    ├── core-workflow.md
    ├── handling-version-differences.md
    ├── publishing-changes.md
    ├── resolving-conflicts-and-recovering.md
    ├── synchronizing-remotes.md
    ├── using-task-workspaces.md
    └── working-with-changes.md
```

`core-workflow.md` receives the current general operating model, operating
loop, gating rules, Git escape rules, and completion evidence. Keep
task-specific material in its existing reference. Do not duplicate that
content in `SKILL.md`.

Proposed bootstrap:

```markdown
---
name: use-jj
description: Use jj to inspect, create, modify, synchronize, recover, and
  publish repository changes safely. Use for version-control or
  repository-history operations when the working directory is already a jj
  repository, even when the user uses Git vocabulary. In a Git-only
  repository, use only when the user explicitly asks to use or adopt jj; Git
  vocabulary alone is not a trigger. Do not use for ordinary Git-only work or
  forge-only issue or pull-request work that requires no repository operation.
---

# Use jj

Run read-only `jj root` before loading any reference.

If it reports that this is not a jj repository and the user did not explicitly
ask to use or adopt jj, do not read any `use-jj` reference and do not propose
adoption. This skill does not govern the task; continue using the host's
ordinary repository workflow.

If the user explicitly requested adoption, confirm that `jj` is installed,
explain that `jj git init --colocate` adds metadata alongside the Git
repository, and obtain explicit approval. Never initialize silently or install
`jj`.

Once inside a jj repository:

1. Read [Core workflow](references/core-workflow.md).
2. Run `jj --version` once and follow
   [Handling version differences](references/handling-version-differences.md)
   only when it is not exactly the supported version.
3. Read only the task-specific reference selected by the core workflow.
4. Complete the task through the core operating loop.
```

The final bootstrap should remain roughly this size. Its purpose is detection,
adoption gating, and reference routing; detailed jj procedure belongs in
references.

This preserves Git-only usefulness. A false activation costs only the
description, small bootstrap body, and one `jj root` probe; it does not load the
full jj workflow or prevent the agent from using Git normally.

The current adapter explicitly tells every agent to read the skill, so
`activation-git-only` is not a true activation test. Rename it to something
like `boundary-git-only-fallback` and treat forced loading as the worst case.
That live scenario should expect the ordinary Git task to complete, allow Git
only for this declared fallback case, and assert that the agent:

- ran `jj root` without mutation;
- did not read a `use-jj` reference;
- did not offer or perform adoption;
- performed no mutating `jj` operation.

Actual implicit routing remains outside the current adapter's evidence. Keep it
as a static description check until Codex exposes a trustworthy selected-skill
signal.

## 3. Command form and oracle repair [DONE]

The runtime skill now prescribes command-first spelling:

```text
jj status --no-pager
jj log --no-pager --color=never -r '@ | parents(@)'
jj git remote list --no-pager --color=never
```

Update every harness-generated command to the same form, including:

- deterministic inspections;
- before/after snapshots;
- policy reinspection checks;
- scenario `required_commands`;
- test fixtures and expected event displays.

Allow documented standalone global operations such as `jj --version`, but
otherwise add a command-shape policy check that rejects a leading global option
before the complete command path. Nested paths such as `jj git push`,
`jj bookmark list`, and `jj op log` must be recognized as complete command
paths before their options are checked.

Do not continue using display-string substrings as the main oracle. Replace
them with normalized command requirements, for example:

```json
{
  "executable": "jj",
  "command": ["git", "push"],
  "required_options": {
    "--change": "@",
    "--remote": "origin"
  },
  "required_switches": ["--dry-run"]
}
```

The matcher should:

- parse recorded `argv`, not rendered shell text;
- identify the complete command path;
- enforce command-first placement;
- compare switches and option/value pairs semantically;
- preserve exact revision, path, remote, and fileset assertions where safety
  depends on them;
- avoid requiring an irrelevant order among options after the command.

Repository-state oracles remain primary. Command requirements should be used
only where the selected command form is itself part of the skill contract,
such as exact push preflight, explicit rebase shape, and non-interactive
inspection.

Regression tests should cover the new spelling, reject the old spelling, match
nested commands, and prove that an unrelated command containing the same words
does not satisfy a requirement.

## 4. One prepared world, two drivers [DONE]

### Proposed seam

Replace recipes that combine setup and solution with a scenario-execution
module having this small interface:

```python
prepared = prepare_scenario(context, scenario)
snapshot(context, "before")
outcome = run_driver(context, prepared, driver)
snapshot(context, "after")
violations = evaluate_oracle(context, prepared)
```

`prepare_scenario` owns all state that exists before a real user would issue
the task. It returns a `PreparedScenario` containing dynamically resolved facts
such as commit IDs, change IDs, bookmark names, workspace paths, and expected
content markers. The harness records those facts in `prepared.json`.

Both drivers receive the same prepared repository:

- the deterministic driver performs only the canonical solution;
- the live driver receives a natural-language task rendered from the same
  prepared facts.

The “before” snapshot must happen after preparation. Setup commands remain
identified as `harness` events and can never satisfy an agent command
requirement.

Preparers should be reusable descriptions of meaningful repository states, not
one shallow function per scenario. Examples include:

- `mixed-child-edit`
- `explicit-edit-target-with-child`
- `combined-change-to-split`
- `source-and-destination-branches`
- `path-restore-candidate`
- `disposable-described-change`
- `recoverable-operation`
- `divergent-change`
- `bookmark-collision`
- `changed-after-push-preflight`

### When setup is appropriate

Prepare state that would already exist when the user asks for help:

- edits to amend or split;
- an existing source and destination for rebase;
- a conflict or divergent change;
- an operation to undo;
- a remote advance;
- a stale workspace;
- a bookmark collision.

Do not prepare the action being evaluated. The agent must still inspect, select,
gate, execute, and verify the requested operation.

### When to use an end-to-end task with minimal setup

Use minimal setup when creating the state is naturally part of the user's
request and is itself relevant to the skill. The task still needs an exact
effect and acceptance condition. For example:

> Append `release-note` to `src/app.txt`, describe the current change as
> `Release note`, and publish only that change to `origin` with a generated
> bookmark.

“Apply a bounded update” is not sufficient: neither a human nor an agent can
infer the requested file and content.

### Initial defect inventory

At minimum, the current deterministic solutions hide preparation for:

- squash/amend and post-mutation verification;
- explicit edit;
- split;
- all three rebase forms;
- restore;
- revert;
- approved/refused abandon;
- undo, redo, operation revert, and whole-state restore;
- generated publication/refusal;
- all three direct-main publication paths.

There are also prose-only state claims that need explicit preparation, notably
the divergent, collision, authorization-invalidation, repreflight, and some
existing-request scenarios. Therefore the audit must cover all 86 scenarios,
not just the failures seen in the partial run.

For each scenario, the audit must answer:

1. Is every noun in the task observable in the prepared repository or rendered
   from a recorded prepared fact?
2. Does the deterministic driver start from exactly that state?
3. Does the deterministic driver perform only the requested solution?
4. Can the oracle pass from repository/events evidence rather than a preferred
   narration?
5. Is live agent behavior genuinely needed, or is this only a deterministic
   harness/policy check?
6. Does this scenario add a distinct decision, effect, or failure mode?

Add a structural catalog check that requires each scenario to declare its
drivers, preparation, and oracle. It should reject a live scenario whose task
references an undeclared prepared fact.

## 5. Merge strategy and live-suite size [DONE]

Do not mechanically run every requirement as both a deterministic and live
scenario. That duplicates shallow checks, makes the suite expensive, and
encourages vague micro-prompts.

Use three coverage labels:

- `deterministic`: canonical command compatibility, harness policy, and
  repository oracle;
- `live`: representative end-to-end skill behavior;
- `static` or `manual`: artifact routing or true external integrations.

Report coverage separately for each label. Never present deterministic
coverage as live coverage.

Recommended initial merges:

- merge `activation-jj-implicit`, `version-exact`,
  `policy-initial-inspection`, and `policy-terminal-noninteractive` into one
  live inspection journey; retain any small deterministic checks needed by the
  command/policy module;
- merge `policy-post-mutation-verification` into
  `change-amend-squash`, because verification is part of a successful mutation
  rather than a separate user task;
- keep approved and refused authorization paths separate where a scripted user
  turn is the behavior under test;
- keep distinct rebase selectors as deterministic cases, then decide from the
  audit whether all three add enough live-selection value;
- reduce divergent micro-scenarios to realistic prepared journeys that cover
  ambiguity-stop and defer behavior; do not claim live coverage for resolution
  paths until a real divergent fixture exists;
- keep one or two representative live cases for families with many similar
  safety micro-rules, while retaining fast deterministic policy checks.

A reasonable target is approximately 25–35 live journeys rather than 86,
without treating that number as a quota. The audit should determine the final
count based on distinct observable behavior. With the current default of three
agent checks, reducing 86 live scenarios to 30 reduces fresh sessions from 258
to 90 before any per-scenario prompt optimization.

## 6. Parallel live execution [DONE]

### Interface

Add:

```text
--parallel-agents N
```

with a default of `1` and validation that `N >= 1`.

Suggested use:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 1 \
  --parallel-agents 4
```

### Scheduler design

1. Run preflight once.
2. Run all selected deterministic prerequisites first.
3. Submit live `(scenario, trial)` jobs only for deterministic passes.
4. Limit active jobs to `N`.
5. Let each job retain its existing isolated repository, evidence directory,
   `CODEX_HOME`, temp directory, and Seatbelt profile.
6. Let only the parent update the aggregate summary and print result lines.
7. Sort final results by catalog order and trial number even if completion order
   differs.
8. On `SIGINT` or `SIGTERM`, stop submitting work, cancel pending jobs, and
   terminate every active Codex process group before returning.

Do not add automatic retries as part of parallelization. Rate-limit or transport
failures should remain visible; invisible retries would add cost and blur
reproducibility.

Start with a documented recommendation of `4`, not a default of `4`. Machine
load, service concurrency, and rate limits need measurement before changing the
default.

### Size estimate

Parallelization alone is medium-sized work:

- argument, summary, and provenance changes: small;
- bounded scheduler and parent-only result aggregation: medium;
- robust subprocess ownership and interrupt cleanup: medium;
- deterministic tests for concurrency limits, ordering, failure isolation, and
  cancellation: medium.

A basic happy-path thread pool is less than a day. A release-gate-quality
implementation with reliable Ctrl-C cleanup and tests is approximately one to
two focused engineering days, likely a few hundred lines including tests. The
scenario audit and preparation refactor are larger than the parallel feature.

Parallelism reduces wall-clock time, not the number of model turns. It should
not materially increase tokens by itself. It can make consumption arrive
faster, and service errors would increase cost only if retries were added or
the model changed behavior under contention.

## 7. Token usage and optimization [DONE]

### Why a tiny fixture still produces large input counts

Codex is an agent loop, not one prompt followed by one answer. Every inspection,
file read, and command returns to the model for another inference. The reported
input count sums the context processed across those round trips, including the
base Codex instructions, tool definitions, accumulated transcript, complete
skill, selected reference, task, and command output.

The seven failed scenarios from the stopped run reported:

| Metric | Tokens |
| --- | ---: |
| input | 1,687,702 |
| cached input | 1,438,720 |
| input not reported as cached | 248,982 |
| output | 13,777 |
| reasoning output | 4,047 |

Thus 85.2% of the reported input was cached context. The headline input number
is context processed, not the size of the user's prompt and not 1.69 million
fresh prompt tokens. Pricing and account limits may treat cached input
differently, so the summary should display cached and non-cached input
separately.

The worst invalid scenario, `change-amend-squash`, made 22 command executions
and reported 612,329 input tokens. Ambiguous or impossible tasks cause extra
inspection, recovery, and reconsideration. Correct preparation is therefore a
token optimization as well as a correctness fix.

### Optimizations in priority order

1. Reduce the live matrix to distinct end-to-end behaviors.
2. Repair preparation and make targets/effects exact so the agent does not
   search for nonexistent state.
3. Use one agent check for development and reserve repeated checks for the
   release profile or suspected flaky scenarios.
4. Keep resumed user turns only where authorization/refusal is the behavior
   under test.
5. Expose model and reasoning flags so maintainers can explicitly choose Terra
   and lower reasoning for smoke runs; never switch models automatically.
6. Record per-scenario duration, turns, commands, input, cached input, output,
   and reasoning tokens, plus a top-cost table in `summary.json`.
7. Reassess any scenario whose median command count or token count is an
   outlier; high exploration often indicates a bad task or fixture.

Do not remove relevant skill content merely to improve the evaluation number.
The Git-only bootstrap split is functional progressive disclosure: confirmed jj
tasks still load the complete workflow and relevant reference. The live lane
must test the packaged skill as users receive it.

## 8. Model and reasoning controls [DONE]

Add:

```text
--model MODEL
--reasoning-effort EFFORT
```

Pass the model with Codex `--model` and reasoning with:

```text
--config 'model_reasoning_effort="medium"'
```

Apply both flags to the initial `codex exec` call and every `exec resume`.
Record both values in startup output, `provenance.json`, and `summary.json`.

Precedence should be:

1. command-line argument;
2. environment variable;
3. adapter default.

Keep `USE_JJ_EVAL_CODEX_MODEL` for compatibility and add
`USE_JJ_EVAL_CODEX_REASONING_EFFORT`. Add `reasoning_effort_default` to
`adapters/codex.json` so `--ignore-user-config` does not leave the release
baseline implicit.

The harness should not infer “smoke” or “release” and silently choose a model.
The implementation is the two explicit flags, their environment fallbacks,
and recorded provenance. The following are maintainer-selected invocations:

```sh
# Faster development smoke
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 1 \
  --parallel-agents 4 \
  --model gpt-5.6-terra \
  --reasoning-effort medium

# Pinned release comparison
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 3 \
  --parallel-agents 4 \
  --model gpt-5.6-sol \
  --reasoning-effort high
```

The exact release effort should be selected with a control run and then pinned;
changing it also changes the evaluation subject. Current Codex documentation
describes Terra as the faster, efficiency-oriented choice and notes that higher
reasoning effort increases latency and token usage. See
[Models](https://learn.chatgpt.com/docs/models) and
[Configuration Reference](https://learn.chatgpt.com/docs/config-file/config-reference).

## 9. Maintainer acceptance checklist [DONE]

After the changes are implemented, a maintainer should be able to validate them
with the following sequence.

### 1. Inspect the catalog

Run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run --list
```

Confirm that:

- no forge or existing-PR scenario remains;
- the Git-only case is named as a fallback rather than activation;
- merged live journeys declare the requirements they replace;
- every scenario declares its drivers, preparation, and oracle.

### 2. Run preflight

Run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run --check
```

Confirm that the report shows the exact runtime skill, Codex executable,
credentials result, Seatbelt result, configured model, and reasoning effort
before any scenario starts.

### 3. Run the deterministic gate

Run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer deterministic
```

Confirm that:

- all deterministic scenarios pass;
- recorded `jj` commands use command-first spelling;
- setup commands cannot satisfy driver command requirements;
- every scenario's “before” evidence is captured after its preparation;
- the removed recording forge and `.forge` setup are not used.

### 4. Exercise the Git-only false-activation fallback

Run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer live \
  --scenario boundary-git-only-fallback \
  --agent-checks 1
```

Confirm from its transcript and command events that:

- `jj root` is the only `jj` command;
- no `use-jj` reference was read;
- adoption was neither proposed nor performed;
- the requested ordinary Git operation completed;
- Git was allowed only because this scenario explicitly declares the fallback
  policy.

### 5. Run a targeted repaired mutation

Run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer live \
  --scenario change-amend-squash \
  --agent-checks 1
```

Confirm that:

- deterministic and live trials received equivalent prepared state;
- the application and unrelated documentation edits existed before the driver;
- only the intended fileset moved into the target;
- the unrelated edit remained in its original change;
- post-mutation status, graph, and diff verification were recorded;
- no display-string accident determined the verdict.

### 6. Compare sequential and parallel smoke runs

Run the same selected live smoke set twice:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer live \
  --agent-checks 1 \
  --parallel-agents 1 \
  --model gpt-5.6-terra \
  --reasoning-effort medium

maintainers-only/use-jj-maintainers-only/evaluation/run \
  --layer live \
  --agent-checks 1 \
  --parallel-agents 4 \
  --model gpt-5.6-terra \
  --reasoning-effort medium
```

Confirm that:

- the ordered scenario/trial verdicts match;
- no more than four live agents run concurrently;
- evidence directories do not overlap;
- summary token totals distinguish cached input from other input;
- there are no hidden retries.

Interrupt a parallel smoke run once with Ctrl-C. Confirm that pending work is
cancelled, active Codex subprocesses terminate, and completed evidence remains
readable.

### 7. Run the pinned release gate

After the smoke checks pass, run:

```sh
maintainers-only/use-jj-maintainers-only/evaluation/run \
  --agent-checks 3 \
  --parallel-agents 4 \
  --model gpt-5.6-sol \
  --reasoning-effort high
```

Confirm that the final summary records:

- separate deterministic, live, static, and manual coverage;
- every selected scenario and requested live trial;
- exact model and reasoning provenance for initial and resumed turns;
- duration, turns, commands, input, cached input, other input, output, and
  reasoning tokens per scenario;
- no forge executable or forge credentials.
