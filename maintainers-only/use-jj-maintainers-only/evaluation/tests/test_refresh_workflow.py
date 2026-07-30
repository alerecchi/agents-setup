from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
MAINTAINERS_ROOT = REPOSITORY_ROOT / "maintainers-only"
RUNTIME_ROOT = REPOSITORY_ROOT / "skills" / "use-jj"
EVALUATION_ROOT = MAINTAINERS_ROOT / "use-jj-maintainers-only" / "evaluation"
REFRESH_ROOT = (
    MAINTAINERS_ROOT / "use-jj-maintainers-only" / "refresh-jj-version"
)


class RefreshWorkflowStructureTests(unittest.TestCase):
    def test_refresh_skill_is_human_only_and_outside_runtime(self) -> None:
        self.assertTrue((REFRESH_ROOT / "SKILL.md").is_file())
        self.assertFalse(REFRESH_ROOT.is_relative_to(RUNTIME_ROOT))

        metadata = (REFRESH_ROOT / "agents" / "openai.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("allow_implicit_invocation: false", metadata)
        self.assertIn("$refresh-jj-version", metadata)

        skill = (REFRESH_ROOT / "SKILL.md").read_text(encoding="utf-8")
        guard = skill.index("Proceed only if the current human explicitly")
        first_command = skill.index("Discover the binary")
        self.assertLess(guard, first_command)
        self.assertIn("stop before\ninspecting the repository", skill)
        self.assertIn("Never install, upgrade, downgrade", skill)
        self.assertIn("Never push,\ntag, release, publish, open a pull request", skill)

    def test_skill_frontmatter_meets_skill_contract(self) -> None:
        skill = (REFRESH_ROOT / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---", skill, re.DOTALL)
        self.assertIsNotNone(match)
        fields = {}
        for line in match.group(1).splitlines():
            key, separator, value = line.partition(":")
            self.assertEqual(":", separator)
            fields[key] = value.strip()
        self.assertEqual(
            {"name", "description", "disable-model-invocation"}, set(fields)
        )
        self.assertRegex(fields["name"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        self.assertLessEqual(len(fields["name"]), 64)
        self.assertTrue(fields["description"])
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertNotRegex(fields["description"], r"[<>]")
        self.assertEqual("true", fields["disable-model-invocation"])

    def test_readme_documents_complete_invocation_contract(self) -> None:
        readme = (REFRESH_ROOT / "README.md").read_text(encoding="utf-8")
        required = (
            "$refresh-jj-version",
            "Target selector:",
            "Runtime package:",
            "Scenario catalog:",
            "Evaluation entry point:",
            "Optional binary path:",
            "Optional official source:",
            "use-jj-maintainers-only/refresh-evidence/",
            "inventory.before.jsonl",
            "inventory.after.jsonl",
            "use-jj-maintainers-only/evaluation/run",
        )
        for value in required:
            self.assertIn(value, readme)
        self.assertNotIn("Evidence directory:", readme)
        self.assertIn("maintainer does not provide an evidence path", readme)
        self.assertIn("Do not add `--layer`, `--scenario`", readme)
        self.assertIn("no push, tag, release, publication", readme)
        self.assertIn(
            "/refresh-evidence/",
            (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8"),
        )

    def test_runtime_has_no_maintainer_or_evaluation_pointer(self) -> None:
        prohibited = (
            "refresh-jj-version",
            "$refresh-jj-version",
            "use-jj-maintainers-only",
            "prescribed-surface.json",
            "scenarios/catalog.json",
            "evaluation suite",
        )
        for path in RUNTIME_ROOT.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for pointer in prohibited:
                self.assertNotIn(pointer, text, f"{path}: leaked {pointer!r}")


class InventoryTests(unittest.TestCase):
    def run_inventory(self, output: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "python3",
                str(REFRESH_ROOT / "scripts" / "inventory_runtime.py"),
                "--runtime",
                str(RUNTIME_ROOT),
                "--catalog",
                str(
                    EVALUATION_ROOT
                    / "scenarios"
                    / "catalog.json"
                ),
                "--output",
                str(output),
            ],
            cwd=REPOSITORY_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )

    def test_inventory_emits_requirements_before_focused_scan(self) -> None:
        catalog = json.loads(
            (
                EVALUATION_ROOT
                / "scenarios"
                / "catalog.json"
            ).read_text(encoding="utf-8")
        )
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "inventory.jsonl"
            completed = self.run_inventory(output)
            self.assertEqual(0, completed.returncode, completed.stdout)
            records = [
                json.loads(line)
                for line in output.read_text(encoding="utf-8").splitlines()
            ]

        primary_count = len(catalog["requirements"])
        primary = records[:primary_count]
        focused = records[primary_count:]
        self.assertEqual(
            [entry["id"] for entry in catalog["requirements"]],
            [entry["id"] for entry in primary],
        )
        self.assertTrue(
            all(item["record_type"] == "requirement" for item in primary)
        )
        self.assertTrue(
            all(
                set(item)
                == {
                    "record_type",
                    "id",
                    "kind",
                    "description",
                }
                for item in primary
            )
        )
        self.assertTrue(focused)
        self.assertTrue(
            all(item["record_type"] == "focused-runtime-block" for item in focused)
        )
        self.assertTrue(all(item["flags"] for item in focused))

    def test_inventory_refuses_runtime_output(self) -> None:
        output = RUNTIME_ROOT / "refresh-inventory.jsonl"
        completed = self.run_inventory(output)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("outside the runtime package", completed.stdout)
        self.assertFalse(output.exists())

    def test_inventory_preserves_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "inventory.jsonl"
            output.write_text("existing evidence\n", encoding="utf-8")
            completed = self.run_inventory(output)
            self.assertNotEqual(0, completed.returncode)
            self.assertIn("already exists", completed.stdout)
            self.assertEqual(
                "existing evidence\n", output.read_text(encoding="utf-8")
            )


if __name__ == "__main__":
    unittest.main()
