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
DRIVERS: set[str] = {"deterministic", "live"}
ORACLES: set[str] = {"expected-outcome", "policy", "repository"}


@dataclass(frozen=True)
class CommandRequirement:
    executable: str
    command: tuple[str, ...]
    required_options: tuple[tuple[str, str | None], ...] = ()
    required_switches: tuple[str, ...] = ()
    forbidden_switches: tuple[str, ...] = ()
    required_positionals: tuple[str, ...] = ()

    @classmethod
    def from_json(cls, value: dict[str, Any]) -> "CommandRequirement":
        if not isinstance(value, dict):
            raise ValueError("command requirements must be objects")
        executable = value.get("executable")
        command = value.get("command")
        options = value.get("required_options", {})
        switches = value.get("required_switches", [])
        forbidden = value.get("forbidden_switches", [])
        positionals = value.get("required_positionals", [])
        if not isinstance(executable, str) or not executable:
            raise ValueError("command requirement executable must be non-empty")
        if (
            not isinstance(command, list)
            or not command
            or not all(isinstance(part, str) and part for part in command)
        ):
            raise ValueError("command requirement command must be a non-empty list")
        if not isinstance(options, dict) or not all(
            isinstance(name, str)
            and name.startswith("-")
            and (isinstance(option_value, str) or option_value is None)
            for name, option_value in options.items()
        ):
            raise ValueError(
                "command requirement options must map option names to strings or null"
            )
        for label, values in (
            ("required_switches", switches),
            ("forbidden_switches", forbidden),
            ("required_positionals", positionals),
        ):
            if not isinstance(values, list) or not all(
                isinstance(item, str) and item for item in values
            ):
                raise ValueError(f"command requirement {label} must be a string list")
        return cls(
            executable=executable,
            command=tuple(command),
            required_options=tuple(options.items()),
            required_switches=tuple(switches),
            forbidden_switches=tuple(forbidden),
            required_positionals=tuple(positionals),
        )

    def to_json(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "executable": self.executable,
            "command": list(self.command),
        }
        if self.required_options:
            result["required_options"] = dict(self.required_options)
        if self.required_switches:
            result["required_switches"] = list(self.required_switches)
        if self.forbidden_switches:
            result["forbidden_switches"] = list(self.forbidden_switches)
        if self.required_positionals:
            result["required_positionals"] = list(self.required_positionals)
        return result

    def resolve(self, facts: dict[str, Any]) -> "CommandRequirement":
        def value(text: str | None) -> str | None:
            if text is None:
                return None
            if text.startswith("{{") and text.endswith("}}"):
                name = text[2:-2]
                if name not in facts:
                    raise ValueError(
                        f"command requirement references unknown fact {name!r}"
                    )
                return str(facts[name])
            return text

        return CommandRequirement(
            executable=self.executable,
            command=self.command,
            required_options=tuple(
                (name, value(option_value))
                for name, option_value in self.required_options
            ),
            required_switches=self.required_switches,
            forbidden_switches=self.forbidden_switches,
            required_positionals=tuple(
                value(positional) or "" for positional in self.required_positionals
            ),
        )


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
    drivers: tuple[str, ...] = ("deterministic", "live")
    preparation: tuple[str, ...] = ()
    oracle: tuple[str, ...] = ("expected-outcome", "policy", "repository")
    audit: dict[str, bool] = field(default_factory=dict)
    policies: tuple[str, ...] = ()
    assertions: tuple[str, ...] = ()
    required_commands: tuple[CommandRequirement, ...] = ()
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
            drivers=tuple(value.get("drivers", ())),
            preparation=tuple(value.get("preparation", ())),
            oracle=tuple(value.get("oracle", ())),
            audit=dict(value.get("audit", {})),
            policies=tuple(value.get("policies", ())),
            assertions=tuple(value.get("assertions", ())),
            required_commands=tuple(
                CommandRequirement.from_json(requirement)
                for requirement in value.get("required_commands", ())
            ),
            scripted_turns=tuple(
                ScriptedTurn.from_json(turn)
                for turn in value.get("scripted_turns", ())
            ),
        )

@dataclass(frozen=True)
class PreparedScenario:
    """The complete user-visible world handed to either scenario driver."""

    scenario_id: str
    preparation: tuple[str, ...]
    facts: dict[str, Any]
    task: str

    def to_json(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "preparation": list(self.preparation),
            "facts": self.facts,
            "task": self.task,
        }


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
    duration_seconds: float = 0.0
    turns: int = 0
    commands: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    other_input_tokens: int = 0
    output_tokens: int = 0
    reasoning_output_tokens: int = 0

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
            "metrics": {
                "duration_seconds": self.duration_seconds,
                "turns": self.turns,
                "commands": self.commands,
                "input_tokens": self.input_tokens,
                "cached_input_tokens": self.cached_input_tokens,
                "other_input_tokens": self.other_input_tokens,
                "output_tokens": self.output_tokens,
                "reasoning_output_tokens": self.reasoning_output_tokens,
            },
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
    parallel_agents: int = 1
    codex_model: str | None = None
    codex_reasoning_effort: str | None = None
    prepared: PreparedScenario | None = None
    generated_head: str | None = None
    mutation_fingerprint: str | None = None
    provenance: dict[str, Any] = field(default_factory=dict)
    agent_turn_metrics: list[dict[str, Any]] = field(default_factory=list)
