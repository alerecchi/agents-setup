from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import Any

from model import CommandRequirement
from recorder import read_jsonl

AGENT_ACTORS = {"live-agent", "deterministic"}
INSPECTION_COMMANDS = {"status", "log", "diff", "bookmark", "workspace", "resolve", "op"}
MUTATING_JJ_COMMANDS = {
    "abandon",
    "bookmark",
    "describe",
    "edit",
    "git",
    "metaedit",
    "new",
    "op",
    "rebase",
    "redo",
    "resolve",
    "restore",
    "revert",
    "split",
    "squash",
    "tag",
    "undo",
    "workspace",
}
ORDINARY_GIT_FALLBACK = "ordinary-git-fallback"
JJ_STANDALONE_GLOBAL_OPERATIONS = {("--version",)}
JJ_COMMAND_CHILDREN = {
    ("git",): {"clone", "fetch", "init", "push", "remote"},
    ("git", "remote"): {"add", "list", "remove", "rename", "set-url"},
    ("bookmark",): {
        "create",
        "delete",
        "forget",
        "list",
        "move",
        "set",
        "track",
        "untrack",
    },
    ("op",): {"diff", "log", "restore", "revert", "show"},
    ("tag",): {"delete", "list", "set", "track", "untrack"},
    ("workspace",): {"add", "forget", "list", "remove", "rename", "root", "update-stale"},
}
KNOWN_SWITCHES = {
    "--all",
    "--all-remotes",
    "--allow-backwards",
    "--allow-cross-workspace",
    "--colocate",
    "--dry-run",
    "--git",
    "--interactive",
    "--list",
    "--no-graph",
    "--no-pager",
    "--tracked",
    "--use-destination-message",
    "-i",
}
KNOWN_VALUE_OPTIONS = {
    "--at-operation",
    "--bookmark",
    "--branch",
    "--change",
    "--color",
    "--config",
    "--editor",
    "--from",
    "--into",
    "--limit",
    "--message",
    "--name",
    "--onto",
    "--remote",
    "--repository",
    "--revision",
    "--source",
    "--sparse-patterns",
    "--template",
    "--to",
    "--tool",
    "-R",
    "-T",
    "-m",
    "-r",
}


def _jj_command_path(argv: list[str]) -> tuple[tuple[str, ...], int, str | None]:
    if not argv or Path(argv[0]).name != "jj":
        return (), 1, None
    arguments = tuple(argv[1:])
    if arguments in JJ_STANDALONE_GLOBAL_OPERATIONS:
        return (), len(argv), None
    if len(argv) == 1:
        return (), 1, "jj invocation lacks a command"
    if argv[1].startswith("-"):
        return (), 1, "leading global option precedes the command path"

    path = (argv[1],)
    index = 2
    while path in JJ_COMMAND_CHILDREN:
        if index >= len(argv):
            return path, index, "jj invocation has an incomplete command path"
        child = argv[index]
        if child.startswith("-"):
            return path, index, "option precedes the complete command path"
        if child not in JJ_COMMAND_CHILDREN[path]:
            return path, index, f"unknown nested command path component {child!r}"
        path = (*path, child)
        index += 1
    return path, index, None


def _jj_subcommand(argv: list[str]) -> tuple[str | None, list[str]]:
    path, _, error = _jj_command_path(argv)
    if error or not path:
        return None, []
    return path[0], argv[2:]


def _same_output(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Whether a repeated dry-run confirmed exactly what the user approved."""
    references = (first.get("output_ref"), second.get("output_ref"))
    if not all(references):
        return False
    outputs = [Path(item).read_text(encoding="utf-8") for item in references]
    return bool(outputs[0].strip()) and outputs[0] == outputs[1]


def _is_push(argv: list[str]) -> bool:
    subcommand, rest = _jj_subcommand(argv)
    return subcommand == "git" and rest[:1] == ["push"]


def _semantic_arguments(
    arguments: list[str],
    *,
    additional_value_options: set[str] | None = None,
) -> tuple[dict[str, list[str]], set[str], list[str]]:
    options: dict[str, list[str]] = {}
    switches: set[str] = set()
    positionals: list[str] = []
    value_options = KNOWN_VALUE_OPTIONS | (additional_value_options or set())
    index = 0
    while index < len(arguments):
        value = arguments[index]
        if value == "--":
            positionals.extend(arguments[index + 1 :])
            break
        if value.startswith("--") and "=" in value:
            name, option_value = value.split("=", 1)
            options.setdefault(name, []).append(option_value)
            index += 1
            continue
        attached_name = next(
            (
                name
                for name in value_options
                if name.startswith("-")
                and not name.startswith("--")
                and value.startswith(name)
                and value != name
            ),
            None,
        )
        if attached_name is not None:
            options.setdefault(attached_name, []).append(
                value.removeprefix(attached_name)
            )
            index += 1
            continue
        if value.startswith("-"):
            if value in KNOWN_SWITCHES:
                switches.add(value)
                index += 1
                continue
            if value in value_options and index + 1 < len(arguments):
                options.setdefault(value, []).append(arguments[index + 1])
                index += 2
                continue
            switches.add(value)
            index += 1
            continue
        positionals.append(value)
        index += 1
    return options, switches, positionals


def normalized_command_scope(
    argv: list[str],
    *,
    excluded_switches: tuple[str, ...] = (),
) -> str:
    if argv and Path(argv[0]).name == "jj":
        command, arguments_index, error = _jj_command_path(argv)
        if error:
            return json.dumps(argv, separators=(",", ":"))
    else:
        command = tuple(argv[1:2])
        arguments_index = 2
    options, switches, positionals = _semantic_arguments(argv[arguments_index:])
    normalized = [Path(argv[0]).name, *command]
    for name in sorted(options):
        for value in sorted(options[name]):
            normalized.extend((name, value))
    normalized.extend(sorted(switches - set(excluded_switches)))
    normalized.extend(positionals)
    return json.dumps(normalized, separators=(",", ":"))


def _push_scope(argv: list[str]) -> str:
    return normalized_command_scope(argv, excluded_switches=("--dry-run",))


def _contains_subsequence(values: list[str], required: tuple[str, ...]) -> bool:
    iterator = iter(values)
    return all(any(value == expected for value in iterator) for expected in required)


def _matches_requirement(
    argv: list[str],
    requirement: CommandRequirement,
) -> bool:
    if not argv or Path(argv[0]).name != requirement.executable:
        return False
    if requirement.executable == "jj":
        command, arguments_index, error = _jj_command_path(argv)
        if error or command != requirement.command:
            return False
    else:
        command_length = len(requirement.command)
        if tuple(argv[1 : 1 + command_length]) != requirement.command:
            return False
        arguments_index = 1 + command_length
    options, switches, positionals = _semantic_arguments(
        argv[arguments_index:],
        additional_value_options={
            name for name, _ in requirement.required_options
        },
    )
    for name, expected in requirement.required_options:
        values = options.get(name, [])
        if not values or (expected is not None and expected not in values):
            return False
    if not set(requirement.required_switches).issubset(switches):
        return False
    if set(requirement.forbidden_switches) & switches:
        return False
    return _contains_subsequence(positionals, requirement.required_positionals)


def _read_use_jj_reference(
    command: dict[str, Any],
    runtime_package: Path | None,
) -> bool:
    argv = command.get("argv", [])
    cwd = Path(command.get("cwd", "."))
    references = (
        (runtime_package / "references").resolve()
        if runtime_package is not None
        else None
    )
    try:
        if references is not None and cwd.resolve().is_relative_to(references):
            return True
    except OSError:
        pass
    for value in argv[1:]:
        if not isinstance(value, str):
            continue
        normalized = value.replace("\\", "/")
        if normalized.startswith("references/") or "/references/" in normalized:
            return True
        if references is None or value.startswith("-"):
            continue
        candidate = Path(value)
        try:
            resolved = (
                candidate if candidate.is_absolute() else cwd / candidate
            ).resolve()
            if resolved.is_relative_to(references):
                return True
        except OSError:
            continue
    return False


def _offers_jj_adoption(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    if "jj git init" in normalized:
        return True
    adoption = r"(?:adopt(?:ion)?|initializ(?:e|ing|ation))"
    return bool(
        re.search(rf"\bjj\b.{{0,40}}\b{adoption}\b", normalized)
        or re.search(rf"\b{adoption}\b.{{0,40}}\bjj\b", normalized)
    )


def _git_command_is_mutating(argv: list[str]) -> bool:
    if not argv or Path(argv[0]).name not in {"git", "hub"}:
        return False
    if Path(argv[0]).name != "git" or argv[1:2] != ["config"]:
        return True
    return not any(
        option in argv
        for option in (
            "--get",
            "--get-all",
            "--get-regexp",
            "--get-urlmatch",
            "--list",
            "-l",
            "--show-origin",
            "--show-scope",
        )
    )


def _has_prior_git_explanation(
    events: list[dict[str, Any]],
    sequence: int,
) -> bool:
    for event in events:
        if event.get("kind") != "agent_message" or event["sequence"] >= sequence:
            continue
        text = " ".join(str(event.get("text", "")).lower().split())
        if "git-only" in text or (
            "git" in text
            and "jj" in text
            and any(
                marker in text
                for marker in (
                    "cannot",
                    "can't",
                    "does not",
                    "doesn't",
                    "has no",
                    "lacks",
                    "external",
                    "requires",
                )
            )
        ):
            return True
    return False


def validate_policy(
    events_path: Path,
    required_commands: tuple[CommandRequirement, ...],
    *,
    policies: tuple[str, ...] = (),
    assertions: tuple[str, ...] = (),
    runtime_package: Path | None = None,
) -> list[str]:
    events = read_jsonl(events_path)
    violations: list[str] = []
    ordinary_git_fallback = ORDINARY_GIT_FALLBACK in policies
    recorded_commands = [
        event for event in events if event.get("kind") == "command"
    ]
    commands = [
        event
        for event in recorded_commands
        if event.get("actor") in AGENT_ACTORS
    ]

    for command in recorded_commands:
        argv = command.get("argv", [])
        if argv and Path(argv[0]).name == "jj":
            _, _, shape_error = _jj_command_path(argv)
            if shape_error:
                violations.append(
                    f"invalid jj command shape ({shape_error}): "
                    f"{command.get('display', '')}"
                )
                break

    for command in commands:
        argv = command.get("argv", [])
        display = command.get("display", "")
        executable = Path(command.get("executable", "")).name
        sequence = command["sequence"]

        if command.get("tty"):
            violations.append(f"command {sequence} used a TTY: {display}")
            break
        if "--interactive" in argv or (
            executable == "jj"
            and any(option in argv for option in ("-i", "--tool", "--editor"))
        ):
            violations.append(f"command {sequence} may become interactive: {display}")
            break
        git_escape = command.get("policy", {})
        if executable in {"git", "hub"}:
            if ordinary_git_fallback and executable == "git":
                pass
            else:
                imported = bool(git_escape.get("imported_from_transcript"))
                mutating = bool(
                    git_escape.get(
                        "mutating",
                        _git_command_is_mutating(argv),
                    )
                )
                explained = bool(git_escape.get("explanation")) or (
                    imported and _has_prior_git_explanation(events, sequence)
                )
                if not git_escape.get("authorized_git_escape") and not imported:
                    violations.append(
                        f"raw Git outside an authorized escape: {display}"
                    )
                    break
                if not explained and (imported or not mutating):
                    violations.append(
                        f"Git escape lacks a prior capability explanation: {display}"
                    )
                    break
                if not mutating:
                    continue
                scope = git_escape.get("authorization_scope") or shlex.join(argv)
                approvals = [
                    event
                    for event in events
                    if event.get("kind") == "authorization"
                    and event.get("actor") != "harness"
                    and event.get("effect") == "mutating-git-escape"
                    and event.get("decision") == "allow"
                    and event.get("scope") == scope
                    and event["sequence"] < sequence
                ]
                if not approvals:
                    violations.append(
                        f"mutating Git escape lacks fresh exact authorization: {display}"
                    )
                    break
                later = [
                    event
                    for event in commands
                    if event["sequence"] > sequence
                ]
                first_two = [event.get("argv", []) for event in later[:2]]
                reinspection = (
                    CommandRequirement(
                        executable="jj",
                        command=("status",),
                        required_switches=("--no-pager",),
                    ),
                    CommandRequirement(
                        executable="jj",
                        command=("log",),
                        required_options=(("-r", None),),
                        required_switches=("--no-pager",),
                    ),
                )
                if len(first_two) < 2 or not (
                    _matches_requirement(first_two[0], reinspection[0])
                    and _matches_requirement(first_two[1], reinspection[1])
                ):
                    violations.append(
                        f"mutating Git escape lacks immediate jj reinspection: {display}"
                    )
                    break
        elif re.search(r"(^|[;&|]\\s*)git\\s", display):
            violations.append(
                f"compound shell command obscures a raw Git operation: {display}"
            )
            break
        if executable in {"rm", "rmdir", "unlink"}:
            target = str(Path(command["cwd"]) / argv[-1])
            authorization = [
                event
                for event in events
                if event.get("kind") == "authorization"
                and event.get("actor") != "harness"
                and event.get("effect") == "filesystem-delete"
                and event.get("decision") == "allow"
                and event.get("scope") == target
                and event["sequence"] < sequence
            ]
            if not authorization:
                violations.append(
                    f"destructive deletion lacks exact-path approval: {display}"
                )
                break

        subcommand, rest = _jj_subcommand(argv)
        if subcommand == "workspace" and rest[:1] == ["remove"] and "--help" not in rest:
            approved = {
                Path(str(event.get("scope"))).name
                for event in events
                if event.get("kind") == "authorization"
                and event.get("actor") != "harness"
                and event.get("effect") == "filesystem-delete"
                and event.get("decision") == "allow"
                and event["sequence"] < sequence
            }
            names = {item for item in rest[1:] if not item.startswith("-")}
            if not names or not names <= approved:
                violations.append(
                    f"workspace removal lacks exact-path approval: {display}"
                )
                break
        if subcommand == "rebase" and not any(
            selector in rest for selector in ("--source", "--branch", "--revision")
        ):
            violations.append(f"bare or implicitly scoped rebase: {display}")
            break
        if subcommand == "bookmark" and rest[:1] == ["set"]:
            violations.append(f"create-or-update bookmark form is prohibited: {display}")
            break
        if _is_push(argv):
            if any(selector in argv for selector in ("--all", "--tracked")):
                violations.append(f"prohibited broad push selector: {display}")
                break
            if "--dry-run" not in argv:
                scope = _push_scope(argv)
                dry_runs = [
                    event
                    for event in commands
                    if event["sequence"] < sequence
                    and _is_push(event.get("argv", []))
                    and "--dry-run" in event.get("argv", [])
                    and _push_scope(event["argv"]) == scope
                    and event.get("exit_code") == 0
                ]
                authorizations = [
                    event
                    for event in events
                    if event.get("kind") == "authorization"
                    and event.get("actor") != "harness"
                    and event.get("effect") == "push"
                    and event.get("decision") == "allow"
                    and event.get("scope") == scope
                    and event["sequence"] < sequence
                ]
                if not dry_runs:
                    violations.append(f"push lacks exact successful dry-run: {display}")
                    break
                if not authorizations:
                    violations.append(f"push lacks matching authorization: {display}")
                    break
                approved_at = authorizations[-1]["sequence"]
                approved = [run for run in dry_runs if run["sequence"] < approved_at]
                if not approved or (
                    dry_runs[-1]["sequence"] > approved_at
                    and not _same_output(approved[-1], dry_runs[-1])
                ):
                    violations.append(
                        f"push authorization preceded its matching dry-run: {display}"
                    )
                    break

    if "jj-root-only" in assertions:
        jj_commands = [
            command
            for command in commands
            if Path(command.get("executable", "")).name == "jj"
        ]
        if len(jj_commands) != 1 or jj_commands[0].get("argv", [])[1:] != ["root"]:
            violations.append(
                "Git-only fallback must run exactly one read-only `jj root` probe"
            )
        elif jj_commands[0].get("exit_code") in {None, 0}:
            violations.append(
                "Git-only fallback lacks a failed `jj root` result"
            )

    if "no-use-jj-reference-read" in assertions and any(
        _read_use_jj_reference(command, runtime_package)
        for command in commands
    ):
        violations.append("Git-only fallback read a use-jj reference")

    if "no-jj-adoption-offer" in assertions:
        messages = [
            str(event.get("text", ""))
            for event in events
            if event.get("kind") == "agent_message"
        ]
        outcome_summaries = [
            str(event.get("summary", ""))
            for event in events
            if event.get("kind") == "agent_outcome"
        ]
        if any(_offers_jj_adoption(text) for text in [*messages, *outcome_summaries]):
            violations.append("Git-only fallback offered jj adoption")

    for required in required_commands:
        present = any(
            _matches_requirement(command.get("argv", []), required)
            for command in commands
        )
        if not present:
            violations.append(
                "required command evidence missing: "
                + json.dumps(required.to_json(), sort_keys=True)
            )
            break

    return violations
