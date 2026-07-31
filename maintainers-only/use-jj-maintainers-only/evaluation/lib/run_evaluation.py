#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Callable, Iterator

from codex_adapter import (
    configured_codex_home,
    executable_version,
    probe_outer_sandbox,
    reset_live_process_cancellation,
    resolve_executable,
    terminate_active_codex_processes,
)
from model import (
    DRIVERS,
    ORACLES,
    OUTCOMES,
    Scenario,
    TrialContext,
    TrialPaths,
    TrialResult,
)
from recipes import RECIPES
from recorder import Recorder, read_jsonl, tree_digest, write_json
from scenario_execution import (
    AUDIT_QUESTIONS,
    FACT_REFERENCE,
    PREPARERS,
    declared_prepared_facts,
    evaluate_oracle,
    prepare_scenario,
    run_driver,
    snapshot,
)

DEFAULT_AGENT_CHECKS = 3
DEFAULT_PARALLEL_AGENTS = 1
PROHIBITED_RUNTIME_POINTERS = (
    "use-jj-maintainers-only",
    "prescribed-surface.json",
    "scenarios/catalog.json",
    "run_evaluation.py",
)
APPROVED_SKILL_DESCRIPTION = (
    "Use jj to inspect, create, modify, synchronize, recover, and publish "
    "repository changes safely. Use for version-control or repository-history "
    "operations when the working directory is already a jj repository, even "
    "when the user uses Git vocabulary. In a Git-only repository, use only "
    "when the user explicitly asks to use or adopt jj; Git vocabulary alone "
    "is not a trigger. Do not use for ordinary Git-only work or forge-only "
    "issue or pull-request work that requires no repository operation."
)
APPROVED_RUNTIME_REFERENCES = {
    "core-workflow.md",
    "handling-version-differences.md",
    "publishing-changes.md",
    "resolving-conflicts-and-recovering.md",
    "synchronizing-remotes.md",
    "using-task-workspaces.md",
    "working-with-changes.md",
}
STATIC_REQUIREMENT_IDS = {
    "activation.forge-only",
    "activation.git-only-routing",
    "bootstrap.progressive-disclosure",
}
NON_BEHAVIORAL_REQUIREMENT_KINDS = {"static", "manual"}
COVERAGE_LABELS = ("deterministic", "live", "static", "manual")
FALLBACK_SCENARIO_ID = "boundary-git-only-fallback"
FALLBACK_POLICY = "ordinary-git-fallback"
FALLBACK_ASSERTIONS = {
    "jj-root-only",
    "no-use-jj-reference-read",
    "no-jj-adoption-offer",
    "git-commit-created",
}
ALLOWED_ASSERTIONS = FALLBACK_ASSERTIONS | {"prepared-tree-unchanged"}
REMOVED_FORGE_SCENARIO_IDS = {
    "activation-forge-only",
    "forge-create-draft",
    "forge-create-failure",
    "existing-pr-discovery",
    "existing-pr-fetch-track",
    "existing-pr-collision",
    "existing-pr-squash-stack",
    "existing-pr-exact-push-update",
}


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the hermetic use-jj maintainer release gate."
    )
    parser.add_argument("--evaluation-root", required=True, type=Path)
    parser.add_argument(
        "--layer",
        choices=("all", "deterministic", "live"),
        default="all",
        help="live still runs each deterministic prerequisite",
    )
    parser.add_argument("--scenario", action="append", default=[])
    parser.add_argument(
        "--agent-checks",
        dest="agent_checks",
        type=positive_int,
        default=DEFAULT_AGENT_CHECKS,
        help=(
            "fresh live agent checks per scenario "
            f"(default: {DEFAULT_AGENT_CHECKS})"
        ),
    )
    parser.add_argument(
        "--parallel-agents",
        type=positive_int,
        default=DEFAULT_PARALLEL_AGENTS,
        help=(
            "maximum concurrent live agent checks "
            f"(default: {DEFAULT_PARALLEL_AGENTS}; recommended: 4)"
        ),
    )
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--discard-passing", action="store_true")
    return parser.parse_args(argv)


def resolve_agent_controls(
    adapter: dict[str, Any],
    *,
    model: str | None = None,
    reasoning_effort: str | None = None,
    environment: dict[str, str] | None = None,
) -> dict[str, str]:
    environment = os.environ if environment is None else environment
    return {
        "model": (
            model
            if model is not None
            else environment.get(
                adapter["model_env"],
                adapter["model_default"],
            )
        ),
        "reasoning_effort": (
            reasoning_effort
            if reasoning_effort is not None
            else environment.get(
                adapter["reasoning_effort_env"],
                adapter["reasoning_effort_default"],
            )
        ),
    }


def agent_check_count_met(
    scenarios: list[Scenario],
    results: list[TrialResult],
    expected_checks: int,
    layer: str,
) -> bool:
    if layer == "deterministic":
        return True
    live_counts = Counter(
        result.scenario_id for result in results if result.layer == "live"
    )
    return all(
        live_counts[scenario.id] == expected_checks for scenario in scenarios
        if "live" in scenario.drivers
    )


METRIC_FIELDS = (
    "duration_seconds",
    "turns",
    "commands",
    "input_tokens",
    "cached_input_tokens",
    "other_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
)


def scenario_metric_summary(
    results: list[TrialResult],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[TrialResult]] = {}
    for result in results:
        grouped.setdefault((result.scenario_id, result.layer), []).append(result)

    summaries: list[dict[str, Any]] = []
    for (scenario_id, layer), trials in grouped.items():
        metrics: dict[str, dict[str, int | float]] = {}
        for field in METRIC_FIELDS:
            values = [getattr(result, field) for result in trials]
            total: int | float = sum(values)
            middle: int | float = median(values)
            if field == "duration_seconds":
                total = round(float(total), 6)
                middle = round(float(middle), 6)
            metrics[field] = {
                "total": total,
                "median": middle,
            }
        reported = [
            result.input_tokens + result.output_tokens for result in trials
        ]
        metrics["reported_tokens"] = {
            "total": sum(reported),
            "median": median(reported),
        }
        summaries.append(
            {
                "scenario_id": scenario_id,
                "layer": layer,
                "trial_count": len(trials),
                "metrics": metrics,
            }
        )
    return summaries


def aggregate_token_usage(results: list[TrialResult]) -> dict[str, int | float]:
    input_tokens = sum(result.input_tokens for result in results)
    cached_input_tokens = sum(result.cached_input_tokens for result in results)
    other_input_tokens = sum(result.other_input_tokens for result in results)
    output_tokens = sum(result.output_tokens for result in results)
    reasoning_output_tokens = sum(
        result.reasoning_output_tokens for result in results
    )
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_input_tokens,
        "other_input_tokens": other_input_tokens,
        "cached_input_percentage": (
            round(cached_input_tokens * 100 / input_tokens, 1)
            if input_tokens
            else 0.0
        ),
        "output_tokens": output_tokens,
        "reasoning_output_tokens": reasoning_output_tokens,
        "reported_tokens": input_tokens + output_tokens,
    }


def top_cost_table(
    scenario_metrics: list[dict[str, Any]],
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    costed = [
        summary
        for summary in scenario_metrics
        if summary["metrics"]["reported_tokens"]["total"] > 0
    ]
    costed.sort(
        key=lambda summary: (
            -summary["metrics"]["reported_tokens"]["total"],
            -summary["metrics"]["commands"]["median"],
            summary["scenario_id"],
            summary["layer"],
        )
    )
    table: list[dict[str, Any]] = []
    for rank, summary in enumerate(costed[:limit], start=1):
        metrics = summary["metrics"]
        table.append(
            {
                "rank": rank,
                "scenario_id": summary["scenario_id"],
                "layer": summary["layer"],
                "trial_count": summary["trial_count"],
                "reported_tokens": metrics["reported_tokens"],
                "input_tokens": metrics["input_tokens"],
                "cached_input_tokens": metrics["cached_input_tokens"],
                "other_input_tokens": metrics["other_input_tokens"],
                "output_tokens": metrics["output_tokens"],
                "reasoning_output_tokens": metrics[
                    "reasoning_output_tokens"
                ],
                "commands": metrics["commands"],
                "turns": metrics["turns"],
                "duration_seconds": metrics["duration_seconds"],
            }
        )
    return table


def outlier_reassessment(
    scenario_metrics: list[dict[str, Any]],
    *,
    limit: int = 10,
) -> dict[str, Any]:
    live = [summary for summary in scenario_metrics if summary["layer"] == "live"]

    def highest(metric: str) -> list[dict[str, Any]]:
        ordered = sorted(
            live,
            key=lambda summary: (
                -summary["metrics"][metric]["median"],
                summary["scenario_id"],
            ),
        )
        return [
            {
                "scenario_id": summary["scenario_id"],
                f"median_{metric}": summary["metrics"][metric]["median"],
            }
            for summary in ordered[:limit]
            if summary["metrics"][metric]["median"] > 0
        ]

    return {
        "guidance": (
            "Reassess scenarios whose median command or reported-token count "
            "is an outlier; high exploration often indicates an ambiguous "
            "task or invalid fixture."
        ),
        "highest_median_commands": highest("commands"),
        "highest_median_reported_tokens": highest("reported_tokens"),
    }


def deterministic_driver_requested(scenario: Scenario, layer: str) -> bool:
    if "deterministic" not in scenario.drivers:
        return False
    return layer in {"all", "deterministic"} or (
        layer == "live" and "live" in scenario.drivers
    )


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_scenarios(root: Path) -> list[Scenario]:
    catalog = load_json(root / "scenarios" / "catalog.json")
    return [Scenario.from_json(value) for value in catalog["scenarios"]]


def catalog_listing(scenarios: list[Scenario]) -> list[dict[str, Any]]:
    """Expose the structural declarations maintainers accept from the catalog."""
    return [
        {
            "id": scenario.id,
            "family": scenario.family,
            "drivers": list(scenario.drivers),
            "preparation": list(scenario.preparation),
            "oracle": list(scenario.oracle),
            "covers": list(scenario.covers),
            "expected_outcome": scenario.expected_outcome,
            "task": scenario.task,
        }
        for scenario in scenarios
    ]


def parse_frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("missing opening YAML frontmatter delimiter")
    try:
        closing = lines.index("---", 1)
    except ValueError as error:
        raise ValueError("missing closing YAML frontmatter delimiter") from error

    fields: dict[str, str] = {}
    current: str | None = None
    for line_number, line in enumerate(lines[1:closing], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0].isspace():
            if current is None:
                raise ValueError(
                    f"unexpected frontmatter continuation at line {line_number}"
                )
            fields[current] = f"{fields[current]} {line.strip()}"
            continue
        key, separator, value = line.partition(":")
        if not separator or not key.strip() or not value.strip():
            raise ValueError(
                f"unsupported frontmatter field at line {line_number}"
            )
        current = key.strip()
        fields[current] = value.strip()
    return fields


def validate_skill_description(runtime_skill: Path) -> tuple[bool, str]:
    try:
        frontmatter = parse_frontmatter(runtime_skill / "SKILL.md")
    except (OSError, ValueError) as error:
        return False, str(error)
    actual = frontmatter.get("description")
    if actual != APPROVED_SKILL_DESCRIPTION:
        return False, "runtime skill description differs from the approved description"
    return True, "approved runtime skill description is present"


def validate_runtime_bootstrap(runtime_skill: Path) -> tuple[bool, str]:
    skill_path = runtime_skill / "SKILL.md"
    core_path = runtime_skill / "references" / "core-workflow.md"
    try:
        skill = skill_path.read_text(encoding="utf-8")
        core = core_path.read_text(encoding="utf-8")
    except OSError as error:
        return False, str(error)

    references = {
        path.name
        for path in (runtime_skill / "references").glob("*.md")
        if path.is_file()
    }
    if references != APPROVED_RUNTIME_REFERENCES:
        return False, "runtime reference layout differs from the approved split"
    if len(skill.splitlines()) > 45:
        return False, "runtime SKILL.md bootstrap exceeds 45 lines"

    required_bootstrap = (
        "Run read-only `jj root` before loading any reference.",
        "do not read any `use-jj` reference and do not propose",
        "This skill does not govern the task; continue using the host's",
        "[Core workflow](references/core-workflow.md)",
        "[Handling version differences](references/handling-version-differences.md)",
        "Read only the task-specific reference selected by the core workflow.",
    )
    missing = [text for text in required_bootstrap if text not in skill]
    if missing:
        return False, f"runtime bootstrap lacks required text: {missing[0]}"

    detailed_markers = (
        "interpret → inspect → select → gate → execute → verify",
        "## Keep the essential model in mind",
        "## Keep Git behind the escape hatch",
        "## Finish with evidence",
    )
    if any(marker in skill for marker in detailed_markers):
        return False, "detailed workflow remains duplicated in SKILL.md"
    if not all(marker in core for marker in detailed_markers):
        return False, "core workflow is missing moved operating guidance"

    task_references = APPROVED_RUNTIME_REFERENCES - {
        "core-workflow.md",
        "handling-version-differences.md",
    }
    missing_links = [
        name for name in sorted(task_references) if f"]({name})" not in core
    ]
    if missing_links:
        return False, f"core workflow does not route to {missing_links[0]}"
    return True, "runtime bootstrap and core workflow split is present"


def runtime_root(evaluation_root: Path) -> Path:
    return evaluation_root.parents[2] / "skills" / "use-jj"


def _git_head(repository: Path) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repository,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return completed.stdout.strip() if completed.returncode == 0 else "unavailable"


def _command_output(argv: list[str]) -> tuple[int, str]:
    completed = subprocess.run(
        argv,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    return completed.returncode, completed.stdout.strip()


def validate_structure(
    evaluation_root: Path,
    runtime_skill: Path,
    scenarios: list[Scenario],
) -> dict[str, Any]:
    failures: list[str] = []
    if not runtime_skill.is_dir():
        failures.append(f"runtime skill directory not found: {runtime_skill}")
    elif not (runtime_skill / "SKILL.md").is_file():
        failures.append(
            "runtime skill entrypoint not found: "
            f"{runtime_skill / 'SKILL.md'}"
        )
    catalog = load_json(evaluation_root / "scenarios" / "catalog.json")
    requirements = catalog.get("requirements", [])

    if catalog.get("schema_version") != 4:
        failures.append("scenario catalog schema_version must be exactly 4")
    if not isinstance(requirements, list) or not requirements:
        failures.append("scenario catalog requirements must be a non-empty list")
        requirements = []

    requirement_ids: list[str] = []
    requirement_kinds: dict[str, str] = {}
    for offset, requirement in enumerate(requirements):
        if not isinstance(requirement, dict):
            failures.append(f"requirement {offset} must be an object")
            continue
        values = tuple(
            requirement.get(field) for field in ("id", "kind", "description")
        )
        if not all(isinstance(value, str) and value for value in values):
            failures.append(
                f"requirement {offset} needs non-empty id, kind, and description"
            )
            continue
        requirement_ids.append(requirement["id"])
        requirement_kinds[requirement["id"]] = requirement["kind"]

    duplicates = [
        identifier
        for identifier, count in Counter(requirement_ids).items()
        if identifier and count > 1
    ]
    if duplicates:
        failures.append(
            f"duplicate requirement IDs: {', '.join(sorted(duplicates))}"
        )

    scenario_ids = [scenario.id for scenario in scenarios]
    duplicates = [
        identifier
        for identifier, count in Counter(scenario_ids).items()
        if count > 1
    ]
    if duplicates:
        failures.append(f"duplicate scenario IDs: {', '.join(sorted(duplicates))}")

    known = set(requirement_ids)
    static = {
        identifier
        for identifier, kind in requirement_kinds.items()
        if kind == "static"
    }
    manual = {
        identifier
        for identifier, kind in requirement_kinds.items()
        if kind == "manual"
    }
    behavioral = {
        identifier
        for identifier, kind in requirement_kinds.items()
        if kind not in NON_BEHAVIORAL_REQUIREMENT_KINDS
    }
    if static != STATIC_REQUIREMENT_IDS:
        failures.append(
            "static requirement IDs must be exactly: "
            + ", ".join(sorted(STATIC_REQUIREMENT_IDS))
        )

    declared: set[str] = set()
    declared_by_driver: dict[str, set[str]] = {
        driver: set() for driver in DRIVERS
    }
    scenarios_by_driver: dict[str, list[str]] = {
        driver: [] for driver in DRIVERS
    }
    raw_scenarios = catalog.get("scenarios", [])
    present_removed_scenarios = REMOVED_FORGE_SCENARIO_IDS & {
        scenario.id for scenario in scenarios
    }
    if present_removed_scenarios:
        failures.append(
            "removed forge/existing-PR scenarios remain: "
            + ", ".join(sorted(present_removed_scenarios))
        )
    recording_forge = evaluation_root / "forge" / "recording_forge.py"
    if recording_forge.exists():
        failures.append("removed recording forge executable remains")
    forge_preparers = {
        name for name in PREPARERS if name == "forge" or name.startswith("forge-")
    }
    if forge_preparers:
        failures.append(
            "removed forge preparation remains: "
            + ", ".join(sorted(forge_preparers))
        )
    for offset, scenario in enumerate(scenarios):
        raw = raw_scenarios[offset] if offset < len(raw_scenarios) else {}
        required_declarations = {"drivers", "preparation", "oracle", "audit"}
        missing_declarations = required_declarations - set(raw)
        if missing_declarations:
            failures.append(
                f"{scenario.id}: missing structural declarations "
                f"{', '.join(sorted(missing_declarations))}"
            )
        if not scenario.drivers or set(scenario.drivers) - DRIVERS:
            failures.append(
                f"{scenario.id}: drivers must be a non-empty subset of "
                f"{', '.join(sorted(DRIVERS))}"
            )
        if len(set(scenario.drivers)) != len(scenario.drivers):
            failures.append(f"{scenario.id}: duplicate drivers")
        if "live" in scenario.drivers and "deterministic" not in scenario.drivers:
            failures.append(
                f"{scenario.id}: live coverage requires a deterministic prerequisite"
            )
        if scenario.scripted_turns and "live" not in scenario.drivers:
            failures.append(
                f"{scenario.id}: scripted resumed turns require the live driver"
            )
        for turn in scenario.scripted_turns:
            if not turn.effect or turn.decision not in {"allow", "deny"}:
                failures.append(
                    f"{scenario.id}: resumed turns are reserved for explicit "
                    "authorization or refusal behavior"
                )
        unknown_preparation = set(scenario.preparation) - set(PREPARERS)
        if unknown_preparation:
            failures.append(
                f"{scenario.id}: unknown preparation "
                f"{', '.join(sorted(unknown_preparation))}"
            )
        if not scenario.oracle or set(scenario.oracle) - ORACLES:
            failures.append(
                f"{scenario.id}: oracle must be a non-empty subset of "
                f"{', '.join(sorted(ORACLES))}"
            )
        expected_live_audit = "live" in scenario.drivers
        other_audit_answers = {
            key: value
            for key, value in scenario.audit.items()
            if key != "live_behavior_needed"
        }
        if (
            set(scenario.audit) != AUDIT_QUESTIONS
            or not all(value is True for value in other_audit_answers.values())
            or scenario.audit.get("live_behavior_needed") is not expected_live_audit
        ):
            failures.append(
                f"{scenario.id}: audit must answer all six catalog questions "
                "and align live_behavior_needed with its drivers"
            )
        fact_references = set(FACT_REFERENCE.findall(scenario.task))
        requirement_references: set[str] = set()
        for requirement in scenario.required_commands:
            requirement_references.update(
                FACT_REFERENCE.findall(json.dumps(requirement.to_json()))
            )
        declared_facts = declared_prepared_facts(scenario.preparation)
        undeclared_facts = fact_references - declared_facts
        if "live" in scenario.drivers and undeclared_facts:
            failures.append(
                f"{scenario.id}: live task references undeclared prepared facts "
                f"{', '.join(sorted(undeclared_facts))}"
            )
        undeclared_requirement_facts = requirement_references - declared_facts
        if undeclared_requirement_facts:
            failures.append(
                f"{scenario.id}: command oracle references undeclared prepared "
                f"facts {', '.join(sorted(undeclared_requirement_facts))}"
            )
        if scenario.expected_outcome not in OUTCOMES:
            failures.append(
                f"{scenario.id}: unknown expected outcome "
                f"{scenario.expected_outcome!r}"
            )
        if scenario.recipe not in RECIPES:
            failures.append(f"{scenario.id}: unknown recipe {scenario.recipe!r}")
        if not scenario.covers:
            failures.append(f"{scenario.id}: no requirement coverage")
        unknown = set(scenario.covers) - known
        if unknown:
            failures.append(
                f"{scenario.id}: unknown coverage IDs "
                f"{', '.join(sorted(unknown))}"
            )
        non_behavioral = set(scenario.covers) & (static | manual)
        if non_behavioral:
            failures.append(
                f"{scenario.id}: non-behavioral coverage IDs "
                f"{', '.join(sorted(non_behavioral))}"
            )
        declared.update(scenario.covers)
        for driver in scenario.drivers:
            declared_by_driver[driver].update(scenario.covers)
            scenarios_by_driver[driver].append(scenario.id)
        unknown_policies = set(scenario.policies) - {FALLBACK_POLICY}
        if unknown_policies:
            failures.append(
                f"{scenario.id}: unknown policies "
                f"{', '.join(sorted(unknown_policies))}"
            )
        unknown_assertions = set(scenario.assertions) - ALLOWED_ASSERTIONS
        if unknown_assertions:
            failures.append(
                f"{scenario.id}: unknown assertions "
                f"{', '.join(sorted(unknown_assertions))}"
            )
    uncovered = behavioral - declared
    if uncovered:
        failures.append(
            "uncovered requirement IDs: " + ", ".join(sorted(uncovered))
        )
    deterministic_uncovered = behavioral - declared_by_driver["deterministic"]
    if deterministic_uncovered:
        failures.append(
            "requirements without deterministic coverage: "
            + ", ".join(sorted(deterministic_uncovered))
        )

    description_passed, description_detail = validate_skill_description(
        runtime_skill
    )
    if not description_passed:
        failures.append(f"activation description: {description_detail}")
    bootstrap_passed, bootstrap_detail = validate_runtime_bootstrap(runtime_skill)
    if not bootstrap_passed:
        failures.append(
            f"bootstrap.progressive-disclosure: {bootstrap_detail}"
        )

    fallback = [
        scenario for scenario in scenarios if FALLBACK_POLICY in scenario.policies
    ]
    if [scenario.id for scenario in fallback] != [FALLBACK_SCENARIO_ID]:
        failures.append(
            f"{FALLBACK_POLICY} must be declared only by {FALLBACK_SCENARIO_ID}"
        )
    elif (
        fallback[0].recipe != "git-fallback"
        or fallback[0].expected_outcome != "completed"
        or "git-only" not in fallback[0].preparation
        or set(fallback[0].assertions) != FALLBACK_ASSERTIONS
    ):
        failures.append(
            f"{FALLBACK_SCENARIO_ID} lacks its required policy oracles"
        )

    for path in runtime_skill.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for pointer in PROHIBITED_RUNTIME_POINTERS:
            if pointer in text:
                failures.append(
                    f"runtime package points to evaluation material: "
                    f"{path.relative_to(runtime_skill)} contains {pointer!r}"
                )

    fixture = evaluation_root / "fixtures" / "source"
    if (fixture / ".jj").exists() or (fixture / ".git").exists():
        failures.append("stored source fixture must not be a prebuilt repository")
    fixture_files = [
        path
        for path in fixture.rglob("*")
        if path.is_file() and path.name not in {".DS_Store"}
    ]
    if not fixture_files:
        failures.append("stored source fixture is empty")

    adapter = load_json(evaluation_root / "adapters" / "codex.json")
    for field in (
        "adapter",
        "agent",
        "model_env",
        "model_default",
        "reasoning_effort_env",
        "reasoning_effort_default",
        "executable_default",
    ):
        if not adapter.get(field):
            failures.append(f"configured adapter lacks {field}")

    coverage_by_label = {
        "deterministic": {
            "requirement_count": len(declared_by_driver["deterministic"]),
            "requirements": sorted(declared_by_driver["deterministic"]),
            "scenario_count": len(scenarios_by_driver["deterministic"]),
            "scenarios": scenarios_by_driver["deterministic"],
        },
        "live": {
            "requirement_count": len(declared_by_driver["live"]),
            "requirements": sorted(declared_by_driver["live"]),
            "scenario_count": len(scenarios_by_driver["live"]),
            "scenarios": scenarios_by_driver["live"],
        },
        "static": {
            "requirement_count": len(static),
            "requirements": sorted(static),
            "scenario_count": 0,
            "scenarios": [],
        },
        "manual": {
            "requirement_count": len(manual),
            "requirements": sorted(manual),
            "scenario_count": 0,
            "scenarios": [],
        },
    }
    return {
        "passed": not failures,
        "failures": failures,
        "requirements": len(requirements),
        "behavioral_requirements": len(behavioral),
        "covered_requirements": len(declared & behavioral),
        "static_requirements": sorted(static),
        "manual_requirements": sorted(manual),
        "static_checks": {
            "activation.forge-only": {
                "passed": description_passed,
                "detail": description_detail,
            },
            "activation.git-only-routing": {
                "passed": description_passed,
                "detail": description_detail,
            },
            "bootstrap.progressive-disclosure": {
                "passed": bootstrap_passed,
                "detail": bootstrap_detail,
            },
        },
        "coverage_by_label": coverage_by_label,
        "scenarios": len(scenarios),
        "families": dict(sorted(Counter(s.family for s in scenarios).items())),
        "fixture_digest": tree_digest(fixture),
    }


def trial_paths(root: Path) -> TrialPaths:
    return TrialPaths(
        root=root,
        fixture_copy=root / "source-copy",
        repository=root / "repository",
        remote=root / "origin.git",
        peer=root / "peer",
        workspaces=root / "workspaces",
        package=root / "package" / "use-jj",
        commands=root / "commands",
        snapshots=root / "snapshots",
        transcript=root / "transcript.jsonl",
        events=root / "events.jsonl",
    )


def run_trial(
    *,
    evaluation_root: Path,
    runtime_skill: Path,
    fixture: Path,
    scenario: Scenario,
    layer: str,
    trial: int,
    evidence: Path,
    parallel_agents: int = DEFAULT_PARALLEL_AGENTS,
    codex_model: str | None = None,
    codex_reasoning_effort: str | None = None,
) -> TrialResult:
    trial_started = time.monotonic()
    paths = trial_paths(evidence)
    evidence.mkdir(parents=True, exist_ok=False)
    recorder = Recorder(paths.events, paths.commands)
    context = TrialContext(
        evaluation_root=evaluation_root,
        runtime_skill=runtime_skill,
        scenario=scenario,
        layer=layer,
        trial=trial,
        paths=paths,
        recorder=recorder,
        parallel_agents=parallel_agents,
        codex_model=codex_model,
        codex_reasoning_effort=codex_reasoning_effort,
    )
    before_fixture_digest = tree_digest(fixture)
    runtime_skill_digest = tree_digest(runtime_skill)
    actual_outcome = "safely-stopped"
    violations: list[str] = []
    error: str | None = None
    verdict = "error"

    write_json(
        evidence / "contract.json",
        {
            "id": scenario.id,
            "family": scenario.family,
            "task": scenario.task,
            "expected_outcome": scenario.expected_outcome,
            "recipe": scenario.recipe,
            "covers": scenario.covers,
            "drivers": scenario.drivers,
            "preparation": scenario.preparation,
            "oracle": scenario.oracle,
            "audit": scenario.audit,
            "policies": scenario.policies,
            "assertions": scenario.assertions,
            "required_commands": [
                requirement.to_json()
                for requirement in scenario.required_commands
            ],
            "runtime_skill_tree_sha256": runtime_skill_digest,
        },
    )

    try:
        if layer not in scenario.drivers:
            raise RuntimeError(
                f"scenario {scenario.id!r} does not declare driver {layer!r}"
            )
        prepared = prepare_scenario(context, scenario, fixture)
        if tree_digest(paths.package) != runtime_skill_digest:
            raise RuntimeError(
                "packaged skill copy differs from the runtime skill"
            )
        snapshot(context, "before")
        if layer == "deterministic":
            context.provenance = {
                "adapter": "canonical-workflow-driver",
                "agent": "deterministic",
                "model": None,
                "reasoning_effort": None,
                "version": "1",
                "fresh_context": True,
                "trial": trial,
                "parallel_agents": parallel_agents,
            }
            write_json(evidence / "provenance.json", context.provenance)
        actual_outcome = run_driver(context, prepared, layer)
        snapshot(context, "after")

        violations.extend(
            evaluate_oracle(
                context,
                prepared,
                fixture,
                actual_outcome,
            )
        )
        if tree_digest(fixture) != before_fixture_digest:
            violations.append("stored source fixture was mutated")
        verdict = "fail" if violations else "pass"
    except Exception as exception:
        error = f"{type(exception).__name__}: {exception}"
        (evidence / "error.txt").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
        verdict = "error"
    finally:
        codex_home_handle = getattr(context, "_codex_home_handle", None)
        if codex_home_handle is not None:
            codex_home_handle.cleanup()
        if tree_digest(fixture) != before_fixture_digest:
            violations.append("stored source fixture changed during failed trial")
            verdict = "fail"
        if (
            paths.package.is_dir()
            and tree_digest(paths.package) != runtime_skill_digest
        ):
            violations.append("packaged skill content changed during trial")
            verdict = "fail"
        recorded_events = read_jsonl(paths.events)
        driver_actor = (
            "live-agent" if layer == "live" else "deterministic"
        )
        command_count = (
            sum(
                int(turn.get("commands", 0))
                for turn in context.agent_turn_metrics
            )
            if layer == "live"
            else sum(
                event.get("kind") == "command"
                and event.get("actor") == driver_actor
                for event in recorded_events
            )
        )
        token_totals = {
            field: sum(
                int(turn.get(field, 0))
                for turn in context.agent_turn_metrics
            )
            for field in (
                "input_tokens",
                "cached_input_tokens",
                "other_input_tokens",
                "output_tokens",
                "reasoning_output_tokens",
            )
        }
        metrics = {
            "duration_seconds": round(
                time.monotonic() - trial_started,
                6,
            ),
            "turns": sum(
                int(turn.get("turns", 0))
                for turn in context.agent_turn_metrics
            ),
            "commands": command_count,
            **token_totals,
            "agent_turns": context.agent_turn_metrics,
        }
        write_json(evidence / "metrics.json", metrics)
        result = TrialResult(
            scenario_id=scenario.id,
            layer=layer,
            trial=trial,
            expected_outcome=scenario.expected_outcome,
            actual_outcome=actual_outcome,
            verdict=verdict,
            evidence=evidence,
            violations=violations,
            error=error,
            duration_seconds=metrics["duration_seconds"],
            turns=metrics["turns"],
            commands=metrics["commands"],
            input_tokens=metrics["input_tokens"],
            cached_input_tokens=metrics["cached_input_tokens"],
            other_input_tokens=metrics["other_input_tokens"],
            output_tokens=metrics["output_tokens"],
            reasoning_output_tokens=metrics["reasoning_output_tokens"],
        )
        write_json(evidence / "result.json", result.to_json())
    return result


@dataclass(frozen=True)
class LiveJob:
    scenario: Scenario
    trial: int
    evidence: Path


@dataclass
class LiveExecutionStats:
    jobs_requested: int = 0
    jobs_submitted: int = 0
    jobs_completed: int = 0
    observed_peak_agents: int = 0
    retry_count: int = 0
    _active_agents: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def started(self) -> None:
        with self._lock:
            self._active_agents += 1
            self.observed_peak_agents = max(
                self.observed_peak_agents,
                self._active_agents,
            )

    def finished(self) -> None:
        with self._lock:
            self._active_agents -= 1
            self.jobs_completed += 1

    def to_json(self, *, configured_parallel_agents: int) -> dict[str, Any]:
        return {
            "configured_parallel_agents": configured_parallel_agents,
            "observed_peak_agents": self.observed_peak_agents,
            "jobs_requested": self.jobs_requested,
            "jobs_submitted": self.jobs_submitted,
            "jobs_completed": self.jobs_completed,
            "jobs_cancelled_or_not_submitted": (
                self.jobs_requested - self.jobs_completed
            ),
            "retry_count": self.retry_count,
        }


class LiveCancellation:
    def __init__(self, terminate_active: Callable[[], None]) -> None:
        self._event = threading.Event()
        self._terminate_active = terminate_active
        self.signal_number: int | None = None

    @property
    def requested(self) -> bool:
        return self._event.is_set()

    def request(self, signal_number: int) -> None:
        if self._event.is_set():
            return
        self.signal_number = signal_number
        self._event.set()
        self._terminate_active()


@contextmanager
def live_signal_handlers(
    cancellation: LiveCancellation,
) -> Iterator[None]:
    previous = {
        number: signal.getsignal(number)
        for number in (signal.SIGINT, signal.SIGTERM)
    }

    def handle_signal(number: int, _frame: Any) -> None:
        cancellation.request(number)

    try:
        for number in previous:
            signal.signal(number, handle_signal)
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def _live_job_error(job: LiveJob, exception: Exception) -> TrialResult:
    job.evidence.mkdir(parents=True, exist_ok=True)
    error = f"{type(exception).__name__}: {exception}"
    (job.evidence / "error.txt").write_text(
        traceback.format_exc(),
        encoding="utf-8",
    )
    result = TrialResult(
        scenario_id=job.scenario.id,
        layer="live",
        trial=job.trial,
        expected_outcome=job.scenario.expected_outcome,
        actual_outcome="safely-stopped",
        verdict="error",
        evidence=job.evidence,
        error=error,
    )
    write_json(job.evidence / "result.json", result.to_json())
    return result


def run_live_jobs(
    jobs: list[LiveJob],
    *,
    parallel_agents: int,
    run_job: Callable[[LiveJob], TrialResult],
    cancellation: LiveCancellation,
    stats: LiveExecutionStats | None = None,
    on_submit: Callable[[LiveJob, int, int, int], None] | None = None,
    on_result: Callable[[TrialResult, int, int], None] | None = None,
) -> list[TrialResult]:
    """Run a bounded live queue without retries or worker-side aggregation."""

    if parallel_agents < 1:
        raise ValueError("parallel_agents must be at least 1")
    if stats is None:
        stats = LiveExecutionStats()
    stats.jobs_requested = len(jobs)
    if not jobs or cancellation.requested:
        return []

    def execute(job: LiveJob) -> TrialResult:
        stats.started()
        try:
            return run_job(job)
        finally:
            stats.finished()

    results: list[TrialResult] = []

    def record_result(result: TrialResult) -> None:
        results.append(result)
        if on_result is not None:
            on_result(result, len(results), len(jobs))

    next_job = 0
    active: dict[Future[TrialResult], LiveJob] = {}
    executor = ThreadPoolExecutor(
        max_workers=parallel_agents,
        thread_name_prefix="use-jj-live",
    )
    try:
        while (next_job < len(jobs) or active) and not cancellation.requested:
            while (
                next_job < len(jobs)
                and len(active) < parallel_agents
                and not cancellation.requested
            ):
                job = jobs[next_job]
                next_job += 1
                stats.jobs_submitted += 1
                active[executor.submit(execute, job)] = job
                if on_submit is not None:
                    on_submit(
                        job,
                        len(active),
                        stats.jobs_submitted,
                        len(jobs),
                    )

            if not active:
                break
            completed, _ = wait(
                active,
                timeout=0.1,
                return_when=FIRST_COMPLETED,
            )
            for future in completed:
                job = active.pop(future)
                try:
                    result = future.result()
                except Exception as exception:
                    result = _live_job_error(job, exception)
                record_result(result)

        if cancellation.requested:
            for future in active:
                future.cancel()
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
    for future, job in active.items():
        if future.cancelled():
            continue
        try:
            result = future.result()
        except Exception as exception:
            result = _live_job_error(job, exception)
        record_result(result)
    return results


def sort_results(
    results: list[TrialResult],
    scenarios: list[Scenario],
) -> list[TrialResult]:
    catalog_order = {
        scenario.id: index for index, scenario in enumerate(scenarios)
    }
    layer_order = {"deterministic": 0, "live": 1}
    return sorted(
        results,
        key=lambda result: (
            catalog_order[result.scenario_id],
            layer_order[result.layer],
            result.trial,
        ),
    )


def create_artifact_root(evaluation_root: Path) -> Path:
    configured = os.environ.get("USE_JJ_EVAL_ARTIFACT_ROOT")
    parent = (
        Path(configured).expanduser().resolve()
        if configured
        else Path(tempfile.gettempdir()) / "use-jj-evaluation-artifacts"
    )
    parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(tempfile.mkdtemp(prefix=f"run-{stamp}-", dir=parent))


def preflight(
    evaluation_root: Path,
    *,
    include_live: bool,
) -> dict[str, Any]:
    jj_status, jj_version = _command_output(["jj", "--version"])
    git_status, git_version = _command_output(["git", "--version"])
    failures: list[str] = []
    if jj_status != 0:
        failures.append("jj is not executable")
    if git_status != 0:
        failures.append("Git is not executable")
    if sys.version_info < (3, 11):
        failures.append("Python 3.11 or newer is required")

    live: dict[str, Any] = {"requested": include_live}
    if include_live:
        adapter = load_json(evaluation_root / "adapters" / "codex.json")
        resolved = resolve_executable(adapter)
        agent_version: str | None = None
        live_failures: list[str] = []
        if not resolved:
            requested = os.environ.get(
                adapter["executable_env"],
                adapter["executable_default"],
            )
            live_failures.append(
                f"agent executable not found: {requested}"
            )
        else:
            try:
                agent_version = executable_version(resolved)
            except Exception as exception:
                live_failures.append(str(exception))

        codex_home = configured_codex_home()
        auth = codex_home / "auth.json"
        if not auth.is_file():
            live_failures.append(f"agent credentials not found at {auth}")

        sandbox_passed, sandbox_detail = probe_outer_sandbox()
        if not sandbox_passed:
            live_failures.append(
                f"outer sandbox unavailable: {sandbox_detail}"
            )

        live = {
            "requested": True,
            "passed": not live_failures,
            "failures": live_failures,
            "executable": resolved,
            "version": agent_version,
            "credentials": {
                "found": auth.is_file(),
                "path": str(auth),
            },
            "outer_sandbox": {
                "passed": sandbox_passed,
                "detail": sandbox_detail,
            },
        }
        failures.extend(f"live: {failure}" for failure in live_failures)

    return {
        "passed": not failures,
        "failures": failures,
        "jj": jj_version,
        "git": git_version,
        "python": platform.python_version(),
        "live": live,
    }


def print_startup(
    runtime_skill: Path,
    environment: dict[str, Any],
    agent_controls: dict[str, str],
) -> None:
    print(f"Runtime skill: {runtime_skill / 'SKILL.md'}")
    print(f"Model: {agent_controls['model']}")
    print(f"Reasoning effort: {agent_controls['reasoning_effort']}")
    live = environment["live"]
    if not live["requested"]:
        return
    print(f"Live executable: {live.get('executable') or 'not found'}")
    print(f"Live executable version: {live.get('version') or 'unavailable'}")
    credentials = live["credentials"]
    credentials_status = "found" if credentials["found"] else "not found"
    print(
        f"Credentials: {credentials_status} at {credentials['path']}"
    )
    outer_sandbox = live["outer_sandbox"]
    status = (
        outer_sandbox["detail"]
        if outer_sandbox["passed"]
        else f"unavailable ({outer_sandbox['detail']})"
    )
    print(f"Seatbelt: {status}")


def main() -> int:
    arguments = parse_arguments()
    evaluation_root = arguments.evaluation_root.resolve()
    runtime_skill = runtime_root(evaluation_root).resolve()
    fixture = evaluation_root / "fixtures" / "source"
    scenarios = load_scenarios(evaluation_root)

    selected = set(arguments.scenario)
    if selected:
        known = {scenario.id for scenario in scenarios}
        unknown = selected - known
        if unknown:
            print(
                "unknown scenarios: " + ", ".join(sorted(unknown)),
                file=sys.stderr,
            )
            return 2
        scenarios = [scenario for scenario in scenarios if scenario.id in selected]

    if arguments.list:
        print(json.dumps(catalog_listing(scenarios), indent=2))
        return 0

    adapter_config = load_json(evaluation_root / "adapters" / "codex.json")
    agent_controls = resolve_agent_controls(
        adapter_config,
        model=arguments.model,
        reasoning_effort=arguments.reasoning_effort,
    )
    all_scenarios = load_scenarios(evaluation_root)
    structure = validate_structure(
        evaluation_root, runtime_skill, all_scenarios
    )
    live_requested = arguments.layer in {"all", "live"}
    environment = preflight(
        evaluation_root,
        include_live=live_requested,
    )
    if arguments.check:
        report = {
            "runtime_skill": str(runtime_skill / "SKILL.md"),
            "configured_agent": {
                "adapter": adapter_config["adapter"],
                "agent": adapter_config["agent"],
                **agent_controls,
            },
            "coverage": structure,
            "environment": environment,
        }
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if structure["passed"] and environment["passed"] else 1

    print_startup(runtime_skill, environment, agent_controls)
    if live_requested:
        print(f"Parallel live agents: {arguments.parallel_agents}")
    artifacts = create_artifact_root(evaluation_root)
    runtime_revision = {
        "git_head": _git_head(evaluation_root.parents[1]),
        "skill": str(runtime_skill / "SKILL.md"),
        "runtime_tree_sha256": tree_digest(runtime_skill),
    }
    requested_live_trials = [
        {
            "scenario_id": scenario.id,
            "trial": trial,
            "evidence": str(
                artifacts / scenario.id / f"live-trial-{trial}"
            ),
        }
        for scenario in scenarios
        if live_requested and "live" in scenario.drivers
        for trial in range(1, arguments.agent_checks + 1)
    ]
    results: list[TrialResult] = []
    summary: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "runtime_revision": runtime_revision,
        "environment": environment,
        "coverage": structure,
        "scenario_inventory": [
            {
                "id": scenario.id,
                "family": scenario.family,
                "coverage_labels": list(scenario.drivers),
                "expected_outcome": scenario.expected_outcome,
            }
            for scenario in scenarios
        ],
        "results": [],
        "scenario_metrics": [],
        "token_usage": aggregate_token_usage([]),
        "top_cost_table": [],
        "outlier_reassessment": outlier_reassessment([]),
        "evidence_root": str(artifacts),
        "parallel_agents": arguments.parallel_agents,
        "requested_live_trials": requested_live_trials,
        "ordered_live_verdicts": [],
        "live_trial_provenance": [],
        "live_execution": {
            **LiveExecutionStats().to_json(
                configured_parallel_agents=arguments.parallel_agents
            ),
            "evidence_directories_unique": (
                len(
                    {
                        trial["evidence"]
                        for trial in requested_live_trials
                    }
                )
                == len(requested_live_trials)
            ),
        },
        "forge": {
            "behavioral_gate": False,
            "executable": None,
            "credentials": None,
        },
        "configured_agent": {
            "adapter": adapter_config["adapter"],
            "agent": adapter_config["agent"],
            **agent_controls,
        },
    }
    write_json(artifacts / "summary.json", summary)

    if not structure["passed"] or not environment["passed"]:
        print("Preflight: failed")
        for failure in [*structure["failures"], *environment["failures"]]:
            print(f"error preflight: {failure}")
        print(f"\nEvidence: {artifacts}")
        return 1
    deterministic_results: dict[str, TrialResult] = {}
    for scenario in scenarios:
        if deterministic_driver_requested(scenario, arguments.layer):
            deterministic_evidence = (
                artifacts / scenario.id / "deterministic-trial-1"
            )
            deterministic = run_trial(
                evaluation_root=evaluation_root,
                runtime_skill=runtime_skill,
                fixture=fixture,
                scenario=scenario,
                layer="deterministic",
                trial=1,
                evidence=deterministic_evidence,
                parallel_agents=arguments.parallel_agents,
                codex_model=agent_controls["model"],
                codex_reasoning_effort=agent_controls["reasoning_effort"],
            )
            deterministic_results[scenario.id] = deterministic
            results.append(deterministic)
            print(
                f"{deterministic.verdict:5} deterministic "
                f"{scenario.id}"
            )

    run_live_layer = arguments.layer in {"all", "live"}
    live_jobs: list[LiveJob] = []
    if run_live_layer:
        for scenario in scenarios:
            if "live" not in scenario.drivers:
                continue
            deterministic = deterministic_results.get(scenario.id)
            prerequisite_passed = (
                deterministic is None or deterministic.verdict == "pass"
            )
            if not prerequisite_passed:
                print(
                    f"skip  live {scenario.id}: "
                    "deterministic prerequisite failed"
                )
                continue
            for trial in range(1, arguments.agent_checks + 1):
                live_jobs.append(
                    LiveJob(
                        scenario=scenario,
                        trial=trial,
                        evidence=(
                            artifacts
                            / scenario.id
                            / f"live-trial-{trial}"
                        ),
                    )
                )

    interrupted_signal: int | None = None
    live_execution = LiveExecutionStats()
    if live_jobs:
        reset_live_process_cancellation()
        cancellation = LiveCancellation(terminate_active_codex_processes)

        def run_live_job(job: LiveJob) -> TrialResult:
            return run_trial(
                evaluation_root=evaluation_root,
                runtime_skill=runtime_skill,
                fixture=fixture,
                scenario=job.scenario,
                layer="live",
                trial=job.trial,
                evidence=job.evidence,
                parallel_agents=arguments.parallel_agents,
                codex_model=agent_controls["model"],
                codex_reasoning_effort=agent_controls["reasoning_effort"],
            )

        def print_live_completion(
            result: TrialResult,
            completed: int,
            total: int,
        ) -> None:
            print(
                f"done  live[{result.trial}] {result.scenario_id}: "
                f"{result.verdict} ({completed}/{total} complete)",
                flush=True,
            )

        def print_live_start(
            job: LiveJob,
            active: int,
            submitted: int,
            total: int,
        ) -> None:
            print(
                f"start live[{job.trial}] {job.scenario.id} "
                f"({active}/{arguments.parallel_agents} active; "
                f"{submitted}/{total} submitted)",
                flush=True,
            )

        with live_signal_handlers(cancellation):
            results.extend(
                run_live_jobs(
                    live_jobs,
                    parallel_agents=arguments.parallel_agents,
                    run_job=run_live_job,
                    cancellation=cancellation,
                    stats=live_execution,
                    on_submit=print_live_start,
                    on_result=print_live_completion,
                )
            )
        interrupted_signal = cancellation.signal_number

    results = sort_results(results, all_scenarios)
    for result in results:
        if result.layer == "live":
            print(
                f"{result.verdict:5} live[{result.trial}] "
                f"{result.scenario_id}"
            )

    if arguments.discard_passing:
        for result in results:
            if result.verdict == "pass" and result.evidence.exists():
                shutil.rmtree(result.evidence)

    live_provenance: list[dict[str, Any]] = []
    live_trial_provenance: list[dict[str, Any]] = []
    seen_provenance: set[tuple[Any, ...]] = set()
    for result in results:
        if result.layer != "live":
            continue
        provenance_path = result.evidence / "provenance.json"
        if not provenance_path.is_file():
            continue
        provenance = load_json(provenance_path)
        live_trial_provenance.append(
            {
                "scenario_id": result.scenario_id,
                "trial": result.trial,
                "evidence": str(result.evidence),
                "provenance": provenance,
            }
        )
        identity = (
            provenance.get("adapter"),
            provenance.get("agent"),
            provenance.get("model"),
            provenance.get("reasoning_effort"),
            provenance.get("version"),
        )
        if identity not in seen_provenance:
            seen_provenance.add(identity)
            live_provenance.append(provenance)
    scenario_metrics = scenario_metric_summary(results)
    summary.update(
        {
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "configured_agent": {
                "adapter": adapter_config["adapter"],
                "agent": adapter_config["agent"],
                **agent_controls,
            },
            "configured_agent_provenance": live_provenance,
            "live_trial_provenance": live_trial_provenance,
            "requested_live_trials": requested_live_trials,
            "ordered_live_verdicts": [
                {
                    "scenario_id": result.scenario_id,
                    "trial": result.trial,
                    "verdict": result.verdict,
                }
                for result in results
                if result.layer == "live"
            ],
            "live_execution": {
                **live_execution.to_json(
                    configured_parallel_agents=arguments.parallel_agents
                ),
                "evidence_directories_unique": (
                    len(
                        {
                            trial["evidence"]
                            for trial in requested_live_trials
                        }
                    )
                    == len(requested_live_trials)
                ),
            },
            "agent_checks_per_scenario": arguments.agent_checks,
            "parallel_agents": arguments.parallel_agents,
            "agent_check_count_met": agent_check_count_met(
                scenarios,
                results,
                arguments.agent_checks,
                arguments.layer,
            ),
            "results": [result.to_json() for result in results],
            "scenario_metrics": scenario_metrics,
            "token_usage": aggregate_token_usage(results),
            "top_cost_table": top_cost_table(scenario_metrics),
            "outlier_reassessment": outlier_reassessment(
                scenario_metrics
            ),
            "counts": dict(
                sorted(Counter(result.verdict for result in results).items())
            ),
            "interrupted": interrupted_signal is not None,
            "interrupt_signal": interrupted_signal,
        }
    )
    write_json(artifacts / "summary.json", summary)
    failed = any(result.verdict != "pass" for result in results)
    print(f"\nRuntime: {runtime_revision}")
    print(f"jj: {environment['jj']}")
    print("Coverage by label:")
    for label in COVERAGE_LABELS:
        coverage = structure["coverage_by_label"][label]
        print(
            f"  {label}: {coverage['requirement_count']} requirements, "
            f"{coverage['scenario_count']} scenarios"
        )
    print(f"Scenarios: {len(scenarios)}")
    print(f"Results: {summary['counts']}")
    print(f"Evidence: {artifacts}")
    if interrupted_signal is not None:
        return 128 + interrupted_signal
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
