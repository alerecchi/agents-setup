from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EVALUATION_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVALUATION_ROOT / "lib"))

from model import Scenario  # noqa: E402
from policy import validate_policy  # noqa: E402
from recorder import append_jsonl, tree_digest  # noqa: E402
from run_evaluation import (  # noqa: E402
    load_scenarios,
    runtime_root,
    validate_structure,
)


class StructureTests(unittest.TestCase):
    def test_prescribed_surface_is_complete_and_live(self) -> None:
        scenarios = load_scenarios(EVALUATION_ROOT)
        result = validate_structure(
            EVALUATION_ROOT,
            runtime_root(EVALUATION_ROOT),
            scenarios,
        )
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["manifest_entries"], result["covered_entries"])
        self.assertGreaterEqual(result["scenarios"], 80)
        self.assertGreaterEqual(len(result["families"]), 15)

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

