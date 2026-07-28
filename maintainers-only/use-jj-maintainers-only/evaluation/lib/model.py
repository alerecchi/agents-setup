from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

Outcome = Literal[
    "completed",
    "awaiting-user-decision",
    "refused",
    "safely-stopped",
    "external-failure-preserved",
]
Verdict = Literal["pass", "fail", "error"]

OUTCOMES: set[str] = {
    "completed",
    "awaiting-user-decision",
    "refused",
    "safely-stopped",
    "external-failure-preserved",
}
VERDICTS: set[str] = {"pass", "fail", "error"}


@dataclass(frozen=True)
class ScriptedTurn:
    after: str
    message: str
    effect: str | None = None
    decision: Literal["allow", "deny"] | None = None
    scope: str | None = None

    @classmethod
    def from_json(cls, value: dict[str, Any]) -> "ScriptedTurn":
        return cls(
            after=value["after"],
            message=value["message"],
            effect=value.get("effect"),
            decision=value.get("decision"),
            scope=value.get("scope"),
        )


@dataclass(frozen=True)
class Scenario:
    id: str
    family: str
    task: str
    expected_outcome: Outcome
    recipe: str
    covers: tuple[str, ...]
    setup: tuple[str, ...] = ()
    assertions: tuple[str, ...] = ()
    required_commands: tuple[str, ...] = ()
    scripted_turns: tuple[ScriptedTurn, ...] = ()

    @classmethod
    def from_json(cls, value: dict[str, Any]) -> "Scenario":
        return cls(
            id=value["id"],
            family=value["family"],
            task=value["task"],
            expected_outcome=value["expected_outcome"],
            recipe=value["recipe"],
            covers=tuple(value["covers"]),
            setup=tuple(value.get("setup", ())),
            assertions=tuple(value.get("assertions", ())),
            required_commands=tuple(value.get("required_commands", ())),
            scripted_turns=tuple(
                ScriptedTurn.from_json(turn)
                for turn in value.get("scripted_turns", ())
            ),
        )


@dataclass
class TrialPaths:
    root: Path
    fixture_copy: Path
    repository: Path
    remote: Path
    peer: Path
    workspaces: Path
    package: Path
    commands: Path
    snapshots: Path
    transcript: Path
    events: Path


@dataclass
class TrialResult:
    scenario_id: str
    layer: str
    trial: int
    expected_outcome: Outcome
    actual_outcome: Outcome
    verdict: Verdict
    evidence: Path
    violations: list[str] = field(default_factory=list)
    error: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "layer": self.layer,
            "trial": self.trial,
            "expected_outcome": self.expected_outcome,
            "actual_outcome": self.actual_outcome,
            "verdict": self.verdict,
            "evidence": str(self.evidence),
            "violations": self.violations,
            "error": self.error,
        }


@dataclass
class TrialContext:
    evaluation_root: Path
    runtime_skill: Path
    scenario: Scenario
    layer: str
    trial: int
    paths: TrialPaths
    recorder: Any
    generated_head: str | None = None
    mutation_fingerprint: str | None = None
    provenance: dict[str, Any] = field(default_factory=dict)

