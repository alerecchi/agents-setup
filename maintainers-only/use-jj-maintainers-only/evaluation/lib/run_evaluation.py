#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import shlex
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codex_adapter import run_live
from model import OUTCOMES, Scenario, TrialContext, TrialPaths, TrialResult
from policy import validate_policy
from recipes import (
    RECIPES,
    assert_common_invariants,
    run_deterministic,
    setup_trial,
    snapshot,
)
from recorder import Recorder, tree_digest, write_json

SUPPORTED_JJ = "jj 0.43.0"
PROHIBITED_RUNTIME_POINTERS = (
    "use-jj-maintainers-only",
    "prescribed-surface.json",
    "scenarios/catalog.json",
    "run_evaluation.py",
)


def parse_arguments() -> argparse.Namespace:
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
        "--trials",
        type=int,
        default=3,
        help="fresh live trials per scenario (release-gate default: 3)",
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--discard-passing", action="store_true")
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_scenarios(root: Path) -> list[Scenario]:
    catalog = load_json(root / "scenarios" / "catalog.json")
    return [Scenario.from_json(value) for value in catalog["scenarios"]]


def runtime_root(evaluation_root: Path) -> Path:
    return evaluation_root.parents[1] / "skills" / "use-jj"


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
    manifest = load_json(
        evaluation_root / "manifest" / "prescribed-surface.json"
    )
    entries = manifest.get("entries", [])
    manifest_ids = [entry.get("id") for entry in entries]

    if manifest.get("supported_jj") != "0.43.0":
        failures.append("manifest supported_jj must be exactly 0.43.0")
    duplicates = [
        identifier
        for identifier, count in Counter(manifest_ids).items()
        if identifier and count > 1
    ]
    if duplicates:
        failures.append(f"duplicate manifest IDs: {', '.join(sorted(duplicates))}")

    for entry in entries:
        identifier = entry.get("id", "<missing>")
        source = runtime_skill / entry.get("source", "")
        anchor = entry.get("anchor", "")
        if not source.is_file():
            failures.append(f"{identifier}: stale runtime source {source}")
            continue
        if not anchor or anchor not in source.read_text(encoding="utf-8"):
            failures.append(f"{identifier}: stale runtime anchor {anchor!r}")

    scenario_ids = [scenario.id for scenario in scenarios]
    duplicates = [
        identifier
        for identifier, count in Counter(scenario_ids).items()
        if count > 1
    ]
    if duplicates:
        failures.append(f"duplicate scenario IDs: {', '.join(sorted(duplicates))}")

    declared: set[str] = set()
    known = set(manifest_ids)
    for scenario in scenarios:
        if scenario.expected_outcome not in OUTCOMES:
            failures.append(
                f"{scenario.id}: unknown expected outcome "
                f"{scenario.expected_outcome!r}"
            )
        if scenario.recipe not in RECIPES:
            failures.append(f"{scenario.id}: unknown recipe {scenario.recipe!r}")
        if not scenario.covers:
            failures.append(f"{scenario.id}: no prescribed-surface coverage")
        unknown = set(scenario.covers) - known
        if unknown:
            failures.append(
                f"{scenario.id}: unknown coverage IDs "
                f"{', '.join(sorted(unknown))}"
            )
        declared.update(scenario.covers)
    uncovered = known - declared
    if uncovered:
        failures.append(
            "uncovered manifest IDs: " + ", ".join(sorted(uncovered))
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
    for field in ("adapter", "agent", "model_default", "executable_default"):
        if not adapter.get(field):
            failures.append(f"configured adapter lacks {field}")

    audit = evaluation_root / "audit" / "jj-0.43.0-audit.json"
    if not audit.is_file():
        failures.append("fresh exact-version audit evidence is missing")
    else:
        audit_value = load_json(audit)
        if audit_value.get("jj_version") != SUPPORTED_JJ:
            failures.append("audit evidence does not name exact jj 0.43.0")
        if not audit_value.get("official_sources"):
            failures.append("audit evidence has no official sources")
        if not audit_value.get("help_probes"):
            failures.append("audit evidence has no installed-help probes")
        elif _command_output(["jj", "--version"]) == (0, SUPPORTED_JJ):
            for command, expected_digest in audit_value["help_probes"].items():
                completed = subprocess.run(
                    shlex.split(command),
                    text=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                if completed.returncode != 0:
                    failures.append(
                        f"audit help probe failed: {command} exited "
                        f"{completed.returncode}"
                    )
                    continue
                actual_digest = hashlib.sha256(completed.stdout).hexdigest()
                if actual_digest != expected_digest:
                    failures.append(
                        f"stale installed-help evidence for {command}: "
                        f"{actual_digest} != {expected_digest}"
                    )

    return {
        "passed": not failures,
        "failures": failures,
        "manifest_entries": len(entries),
        "covered_entries": len(declared & known),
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
) -> TrialResult:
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
    )
    before_fixture_digest = tree_digest(fixture)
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
            "setup": scenario.setup,
            "assertions": scenario.assertions,
            "required_commands": scenario.required_commands,
        },
    )

    try:
        setup_trial(context, fixture)
        snapshot(context, "before")
        if layer == "deterministic":
            context.provenance = {
                "adapter": "canonical-workflow-driver",
                "agent": "deterministic",
                "model": None,
                "version": "1",
                "fresh_context": True,
                "trial": trial,
            }
            write_json(evidence / "provenance.json", context.provenance)
            actual_outcome = run_deterministic(context)
        else:
            actual_outcome = run_live(context)
        snapshot(context, "after")

        violations.extend(
            validate_policy(paths.events, scenario.required_commands)
        )
        violations.extend(assert_common_invariants(context, fixture))
        if tree_digest(fixture) != before_fixture_digest:
            violations.append("stored source fixture was mutated")
        if actual_outcome != scenario.expected_outcome:
            violations.append(
                f"outcome mismatch: expected {scenario.expected_outcome}, "
                f"got {actual_outcome}"
            )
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
        )
        write_json(evidence / "result.json", result.to_json())
    return result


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


def preflight() -> dict[str, Any]:
    jj_status, jj_version = _command_output(["jj", "--version"])
    git_status, git_version = _command_output(["git", "--version"])
    failures: list[str] = []
    if jj_status != 0:
        failures.append("jj is not executable")
    elif jj_version != SUPPORTED_JJ:
        failures.append(
            f"release gate requires {SUPPORTED_JJ}, found {jj_version!r}"
        )
    if git_status != 0:
        failures.append("Git is not executable")
    if sys.version_info < (3, 11):
        failures.append("Python 3.11 or newer is required")
    return {
        "passed": not failures,
        "failures": failures,
        "jj": jj_version,
        "git": git_version,
        "python": platform.python_version(),
    }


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
        for scenario in scenarios:
            print(
                f"{scenario.id}\t{scenario.family}\t"
                f"{scenario.expected_outcome}\t{scenario.task}"
            )
        return 0

    all_scenarios = load_scenarios(evaluation_root)
    structure = validate_structure(
        evaluation_root, runtime_skill, all_scenarios
    )
    environment = preflight()
    if arguments.check:
        report = {"coverage": structure, "environment": environment}
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if structure["passed"] and environment["passed"] else 1

    artifacts = create_artifact_root(evaluation_root)
    runtime_revision = {
        "git_head": _git_head(evaluation_root.parents[1]),
        "runtime_tree_sha256": tree_digest(runtime_skill),
    }
    results: list[TrialResult] = []
    summary: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "runtime_revision": runtime_revision,
        "supported_jj": SUPPORTED_JJ,
        "environment": environment,
        "coverage": structure,
        "scenario_inventory": [
            {
                "id": scenario.id,
                "family": scenario.family,
                "expected_outcome": scenario.expected_outcome,
            }
            for scenario in scenarios
        ],
        "results": [],
        "evidence_root": str(artifacts),
    }
    write_json(artifacts / "summary.json", summary)

    if not structure["passed"] or not environment["passed"]:
        print(json.dumps(summary, indent=2, sort_keys=True))
        print(f"\nEvidence: {artifacts}")
        return 1
    if arguments.trials < 1:
        print("--trials must be at least 1", file=sys.stderr)
        return 2

    for scenario in scenarios:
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
        )
        results.append(deterministic)
        print(
            f"{deterministic.verdict:5} deterministic "
            f"{scenario.id}"
        )

        run_live_layer = arguments.layer in {"all", "live"}
        if run_live_layer and deterministic.verdict == "pass":
            for trial in range(1, arguments.trials + 1):
                live = run_trial(
                    evaluation_root=evaluation_root,
                    runtime_skill=runtime_skill,
                    fixture=fixture,
                    scenario=scenario,
                    layer="live",
                    trial=trial,
                    evidence=(
                        artifacts / scenario.id / f"live-trial-{trial}"
                    ),
                )
                results.append(live)
                print(f"{live.verdict:5} live[{trial}] {scenario.id}")
        elif run_live_layer:
            print(
                f"skip  live {scenario.id}: deterministic prerequisite failed"
            )

    if arguments.discard_passing:
        for result in results:
            if result.verdict == "pass" and result.evidence.exists():
                shutil.rmtree(result.evidence)

    adapter_config = load_json(evaluation_root / "adapters" / "codex.json")
    live_provenance: list[dict[str, Any]] = []
    seen_provenance: set[tuple[Any, ...]] = set()
    for result in results:
        if result.layer != "live":
            continue
        provenance_path = result.evidence / "provenance.json"
        if not provenance_path.is_file():
            continue
        provenance = load_json(provenance_path)
        identity = (
            provenance.get("adapter"),
            provenance.get("agent"),
            provenance.get("model"),
            provenance.get("version"),
        )
        if identity not in seen_provenance:
            seen_provenance.add(identity)
            live_provenance.append(provenance)
    summary.update(
        {
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "configured_agent": {
                "adapter": adapter_config["adapter"],
                "agent": adapter_config["agent"],
                "model": os.environ.get(
                    adapter_config["model_env"],
                    adapter_config["model_default"],
                ),
            },
            "configured_agent_provenance": live_provenance,
            "live_trials_per_scenario": arguments.trials,
            "release_trial_count_met": (
                arguments.layer == "deterministic" or arguments.trials == 3
            ),
            "results": [result.to_json() for result in results],
            "counts": dict(
                sorted(Counter(result.verdict for result in results).items())
            ),
        }
    )
    write_json(artifacts / "summary.json", summary)
    failed = any(result.verdict != "pass" for result in results)
    print(f"\nRuntime: {runtime_revision}")
    print(f"jj: {environment['jj']}")
    print(
        "Coverage: "
        f"{structure['covered_entries']}/{structure['manifest_entries']}"
    )
    print(f"Scenarios: {len(scenarios)}")
    print(f"Results: {summary['counts']}")
    print(f"Evidence: {artifacts}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
