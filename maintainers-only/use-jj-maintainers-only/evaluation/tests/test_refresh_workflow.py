from __future__ import annotations

import re
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
MAINTAINERS_ROOT = REPOSITORY_ROOT / "maintainers-only"
RUNTIME_ROOT = REPOSITORY_ROOT / "skills" / "use-jj"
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


if __name__ == "__main__":
    unittest.main()
