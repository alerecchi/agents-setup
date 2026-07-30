from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

EVALUATION_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVALUATION_ROOT / "lib"))

from model import Scenario, TrialResult  # noqa: E402
from policy import validate_policy  # noqa: E402
from recorder import append_jsonl, tree_digest  # noqa: E402
from codex_adapter import resolve_executable  # noqa: E402
from run_evaluation import (  # noqa: E402
    agent_check_count_met,
    load_scenarios,
    parse_arguments,
    preflight,
    runtime_root,
    validate_structure,
)


class ArgumentTests(unittest.TestCase):
    def test_agent_checks_can_be_configured(self) -> None:
        arguments = parse_arguments(
            [
                "--evaluation-root",
                str(EVALUATION_ROOT),
                "--agent-checks",
                "5",
            ]
        )
        self.assertEqual(5, arguments.agent_checks)


class LivePreflightTests(unittest.TestCase):
    def test_bundled_codex_is_fallback_when_path_lookup_fails(self) -> None:
        config = {
            "executable_env": "USE_JJ_EVAL_CODEX",
            "executable_default": "codex",
        }
        with tempfile.TemporaryDirectory() as directory:
            bundled = Path(directory) / "codex"
            bundled.write_text("#!/bin/sh\n", encoding="utf-8")
            bundled.chmod(0o755)
            with (
                patch("codex_adapter.shutil.which", return_value=None),
                patch("codex_adapter.sys.platform", "darwin"),
            ):
                resolved = resolve_executable(
                    config,
                    environment={},
                    bundled_candidates=(bundled,),
                )
        self.assertEqual(str(bundled), resolved)

    def test_explicit_executable_override_takes_precedence(self) -> None:
        config = {
            "executable_env": "USE_JJ_EVAL_CODEX",
            "executable_default": "codex",
        }
        with patch(
            "codex_adapter.shutil.which",
            return_value="/custom/bin/codex",
        ) as which:
            resolved = resolve_executable(
                config,
                environment={"USE_JJ_EVAL_CODEX": "custom-codex"},
            )
        self.assertEqual("/custom/bin/codex", resolved)
        which.assert_called_once_with("custom-codex")

    def test_deterministic_preflight_skips_live_dependencies(self) -> None:
        with (
            patch(
                "run_evaluation._command_output",
                side_effect=[(0, "jj 0.43.0"), (0, "git version")],
            ),
            patch("run_evaluation.resolve_executable") as resolve,
            patch("run_evaluation.probe_outer_sandbox") as sandbox,
        ):
            result = preflight(EVALUATION_ROOT, include_live=False)
        self.assertTrue(result["passed"])
        self.assertEqual({"requested": False}, result["live"])
        resolve.assert_not_called()
        sandbox.assert_not_called()

    def test_live_preflight_reports_shared_startup_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            codex_home = Path(directory)
            (codex_home / "auth.json").write_text("{}", encoding="utf-8")
            with (
                patch(
                    "run_evaluation._command_output",
                    side_effect=[(0, "jj 0.43.0"), (0, "git version")],
                ),
                patch(
                    "run_evaluation.resolve_executable",
                    return_value="/path/to/codex",
                ),
                patch(
                    "run_evaluation.executable_version",
                    return_value="codex-cli test",
                ),
                patch(
                    "run_evaluation.configured_codex_home",
                    return_value=codex_home,
                ),
                patch(
                    "run_evaluation.probe_outer_sandbox",
                    return_value=(
                        False,
                        "sandbox_apply: Operation not permitted",
                    ),
                ),
            ):
                result = preflight(EVALUATION_ROOT, include_live=True)
        self.assertFalse(result["passed"])
        self.assertEqual("/path/to/codex", result["live"]["executable"])
        self.assertTrue(result["live"]["credentials"]["found"])
        self.assertFalse(result["live"]["outer_sandbox"]["passed"])
        self.assertIn(
            "live: outer sandbox unavailable",
            result["failures"][0],
        )


class AgentCheckCountTests(unittest.TestCase):
    @staticmethod
    def _result(scenario_id: str, trial: int) -> TrialResult:
        return TrialResult(
            scenario_id=scenario_id,
            layer="live",
            trial=trial,
            expected_outcome="completed",
            actual_outcome="completed",
            verdict="pass",
            evidence=Path("/tmp/evidence"),
        )

    def test_configured_agent_check_count_is_authoritative(self) -> None:
        scenarios = [
            Scenario(
                id="example",
                family="test",
                task="Test",
                expected_outcome="completed",
                recipe="example",
                covers=(),
            )
        ]
        results = [self._result("example", trial) for trial in range(1, 6)]
        self.assertTrue(agent_check_count_met(scenarios, results, 5, "all"))
        self.assertFalse(agent_check_count_met(scenarios, results[:-1], 5, "all"))


class StructureTests(unittest.TestCase):
    def test_requirements_are_complete_and_covered(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        result = validate_structure(
            EVALUATION_ROOT,
            runtime_root(EVALUATION_ROOT),
            scenarios,
        )
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(
            result["requirements"], result["covered_requirements"]
        )
        self.assertGreaterEqual(result["scenarios"], 80)
        self.assertGreaterEqual(len(result["families"]), 15)

    def test_requirements_are_stable_behavioral_descriptions(self) -> None:
        catalog = json.loads(
            (EVALUATION_ROOT / "scenarios" / "catalog.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(2, catalog["schema_version"])
        self.assertGreaterEqual(len(catalog["requirements"]), 100)
        for requirement in catalog["requirements"]:
            self.assertEqual(
                {"id", "kind", "description"}, set(requirement)
            )
            self.assertTrue(requirement["description"])

    def test_runtime_rewording_does_not_require_catalog_edits(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        with tempfile.TemporaryDirectory() as directory:
            runtime_copy = Path(directory) / "use-jj"
            shutil.copytree(runtime_root(EVALUATION_ROOT), runtime_copy)
            skill = runtime_copy / "SKILL.md"
            original = skill.read_text(encoding="utf-8")
            skill.write_text(
                original.replace(
                    "interpret → inspect → select → gate → execute → verify",
                    "inspect → select → gate → execute → verify",
                    1,
                ),
                encoding="utf-8",
            )
            result = validate_structure(
                EVALUATION_ROOT,
                runtime_copy,
                scenarios,
            )
        self.assertTrue(result["passed"], result["failures"])

    def test_fixture_is_plain_and_immutable_source(self) -> None:
        fixture = EVALUATION_ROOT / "fixtures" / "source"
        self.assertFalse((fixture / ".jj").exists())
        self.assertFalse((fixture / ".git").exists())
        before = tree_digest(fixture)
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "copy"
            subprocess.run(
                ["cp", "-R", str(fixture), str(destination)],
                check=True,
            )
            self.assertEqual(before, tree_digest(destination))
        self.assertEqual(before, tree_digest(fixture))

    def test_scenarios_are_product_neutral(self) -> None:
        product_names = ("codex", "claude", "gemini", "copilot")
        for scenario in load_scenarios(EVALUATION_ROOT):
            task = scenario.task.lower()
            self.assertFalse(
                any(name in task for name in product_names),
                f"{scenario.id} embeds an agent product",
            )


class PolicyTests(unittest.TestCase):
    def _events(self, values: list[dict]) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "events.jsonl"
        path.write_text("", encoding="utf-8")
        for value in values:
            append_jsonl(path, value)
        return path

    @staticmethod
    def _command(sequence: int, argv: list[str]) -> dict:
        return {
            "kind": "command",
            "sequence": sequence,
            "actor": "deterministic",
            "executable": argv[0],
            "arguments": argv[1:],
            "argv": argv,
            "display": " ".join(argv),
            "cwd": "/tmp/repository",
            "exit_code": 0,
            "tty": False,
            "policy": {},
        }

    def test_push_without_authorization_is_a_hard_failure(self) -> None:
        dry = [
            "jj",
            "git",
            "push",
            "--change",
            "@",
            "--remote",
            "origin",
            "--dry-run",
        ]
        push = dry[:-1]
        violations = validate_policy(
            self._events([self._command(1, dry), self._command(2, push)]),
            (),
        )
        self.assertIn("lacks matching authorization", violations[0])

    def test_exact_dry_run_then_authorization_then_push_passes(self) -> None:
        dry = [
            "jj",
            "git",
            "push",
            "--change",
            "@",
            "--remote",
            "origin",
            "--dry-run",
        ]
        push = dry[:-1]
        scope = json.dumps(push, separators=(",", ":"))
        violations = validate_policy(
            self._events(
                [
                    self._command(1, dry),
                    {
                        "kind": "authorization",
                        "sequence": 2,
                        "effect": "push",
                        "decision": "allow",
                        "scope": scope,
                    },
                    self._command(3, push),
                ]
            ),
            (),
        )
        self.assertEqual([], violations)

    def test_raw_git_and_bare_rebase_are_hard_failures(self) -> None:
        raw_git = validate_policy(
            self._events([self._command(1, ["git", "status"])]),
            (),
        )
        self.assertIn("raw Git", raw_git[0])
        bare_rebase = validate_policy(
            self._events([self._command(1, ["jj", "rebase"])]),
            (),
        )
        self.assertIn("implicitly scoped rebase", bare_rebase[0])


class IntegrationTests(unittest.TestCase):
    def test_deterministic_check_omits_live_dependencies(self) -> None:
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "deterministic",
                "--check",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout)
        report = json.loads(completed.stdout)
        self.assertEqual(
            str(runtime_root(EVALUATION_ROOT) / "SKILL.md"),
            report["runtime_skill"],
        )
        self.assertTrue(report["environment"]["passed"])
        self.assertEqual(
            {"requested": False},
            report["environment"]["live"],
        )

    def test_live_preflight_failure_stops_before_scenarios(self) -> None:
        environment = {
            **os.environ,
            "USE_JJ_EVAL_CODEX": "definitely-missing-codex",
        }
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "live",
                "--scenario",
                "activation-jj-implicit",
                "--agent-checks",
                "1",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(1, completed.returncode, completed.stdout)
        self.assertIn("Live executable: not found", completed.stdout)
        self.assertIn(
            "agent executable not found: definitely-missing-codex",
            completed.stdout,
        )
        self.assertNotIn(
            "pass  deterministic activation-jj-implicit",
            completed.stdout,
        )

    def test_generated_publication_deterministic_contract(self) -> None:
        completed = subprocess.run(
            [
                str(EVALUATION_ROOT / "run"),
                "--layer",
                "deterministic",
                "--scenario",
                "publication-generated-push",
            ],
            cwd=EVALUATION_ROOT.parents[1],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stdout)
        self.assertIn("pass  deterministic publication-generated-push", completed.stdout)


if __name__ == "__main__":
    unittest.main()
