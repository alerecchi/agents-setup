from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def tree_digest(root: Path, excluded: Iterable[str] = ()) -> str:
    excluded_names = set(excluded)
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in excluded_names for part in relative.parts):
            continue
        digest.update(str(relative).encode())
        if path.is_symlink():
            digest.update(b"L")
            digest.update(os.readlink(path).encode())
        elif path.is_file():
            digest.update(b"F")
            digest.update(path.read_bytes())
        elif path.is_dir():
            digest.update(b"D")
    return digest.hexdigest()


class Recorder:
    def __init__(self, events: Path, commands: Path) -> None:
        self.events = events
        self.commands = commands
        self.xdg_config_home = events.parent / "xdg-config"
        self.sequence = 0
        self.commands.mkdir(parents=True, exist_ok=True)
        self.xdg_config_home.mkdir(parents=True, exist_ok=True)
        self.events.write_text("", encoding="utf-8")

    def event(self, kind: str, **values: Any) -> dict[str, Any]:
        self.sequence += 1
        value = {
            "kind": kind,
            "sequence": self.sequence,
            "timestamp_ns": time.time_ns(),
            **values,
        }
        append_jsonl(self.events, value)
        return value

    def user_turn(self, message: str, after: str) -> None:
        self.event("user_turn", message=message, after=after)

    def authorization(
        self,
        effect: str,
        decision: str,
        scope: str,
        after: str,
        *,
        actor: str = "driver",
    ) -> None:
        self.event(
            "authorization",
            actor=actor,
            effect=effect,
            decision=decision,
            scope=scope,
            after=after,
        )

    def command(
        self,
        actor: str,
        cwd: Path,
        argv: list[str],
        *,
        allowed_exit_codes: tuple[int, ...] = (0,),
        tty: bool = False,
        env: dict[str, str] | None = None,
        policy: dict[str, Any] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        self.sequence += 1
        output = self.commands / f"{self.sequence:04d}.log"
        command_env = os.environ.copy()
        command_env.update(
            {
                "GIT_TERMINAL_PROMPT": "0",
                "SSH_ASKPASS": "/usr/bin/false",
                "GIT_ASKPASS": "/usr/bin/false",
                "PAGER": "cat",
                "GIT_PAGER": "cat",
                "JJ_USER": "Use jj evaluation",
                "JJ_EMAIL": "use-jj-evaluation@example.invalid",
                "XDG_CONFIG_HOME": str(self.xdg_config_home),
            }
        )
        if env:
            command_env.update(env)
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=command_env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        output.write_text(completed.stdout, encoding="utf-8")
        append_jsonl(
            self.events,
            {
                "kind": "command",
                "sequence": self.sequence,
                "timestamp_ns": time.time_ns(),
                "actor": actor,
                "executable": argv[0],
                "arguments": argv[1:],
                "argv": argv,
                "display": shlex.join(argv),
                "cwd": str(cwd.resolve()),
                "exit_code": completed.returncode,
                "tty": tty,
                "output_ref": str(output),
                "policy": policy or {},
            },
        )
        if completed.returncode not in allowed_exit_codes:
            raise RuntimeError(
                f"{shlex.join(argv)} exited {completed.returncode}; "
                f"see {output}"
            )
        return completed

    def imported_command(
        self,
        *,
        actor: str,
        cwd: Path,
        argv: list[str],
        exit_code: int | None,
        output_text: str,
        tty: bool = False,
    ) -> None:
        self.sequence += 1
        output = self.commands / f"{self.sequence:04d}-agent.log"
        output.write_text(output_text, encoding="utf-8")
        append_jsonl(
            self.events,
            {
                "kind": "command",
                "sequence": self.sequence,
                "timestamp_ns": time.time_ns(),
                "actor": actor,
                "executable": argv[0] if argv else "",
                "arguments": argv[1:],
                "argv": argv,
                "display": shlex.join(argv),
                "cwd": str(cwd.resolve()),
                "exit_code": exit_code,
                "tty": tty,
                "output_ref": str(output),
                "policy": {"imported_from_transcript": True},
            },
        )
