#!/usr/bin/env python3
"""Build the primary manifest plus focused runtime inventory for a jj refresh."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


TEXT_SUFFIXES = {
    ".json",
    ".md",
    ".py",
    ".sh",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}

STABLE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def append_block(
    blocks: list[tuple[int, int, str, str]],
    lines: list[str],
    start: int,
    end: int,
    kind: str,
) -> None:
    if end < start:
        return
    value = "\n".join(lines[start : end + 1]).strip()
    if value:
        blocks.append((start + 1, end + 1, kind, value))


def markdown_blocks(text: str) -> list[tuple[int, int, str, str]]:
    lines = text.splitlines()
    blocks: list[tuple[int, int, str, str]] = []
    start = 0
    in_fence = False

    for index, line in enumerate(lines):
        if line.startswith("```"):
            if not in_fence and index > start:
                append_block(blocks, lines, start, index - 1, "prose")
                start = index
            in_fence = not in_fence
            if not in_fence:
                append_block(blocks, lines, start, index, "code-fence")
                start = index + 1
        elif not in_fence and not line.strip():
            append_block(blocks, lines, start, index - 1, "prose")
            start = index + 1

    append_block(
        blocks,
        lines,
        start,
        len(lines) - 1,
        "code-fence" if in_fence else "prose",
    )
    return blocks


def line_blocks(text: str) -> list[tuple[int, int, str, str]]:
    return [
        (number, number, "line", line)
        for number, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]


def flags_for(value: str) -> list[str]:
    flags: list[str] = []
    if re.search(r"\bjj\b", value, re.IGNORECASE):
        flags.append("mentions-jj")
    if re.search(r"(?<![A-Za-z0-9_])--[a-z][a-z0-9-]*", value):
        flags.append("mentions-option")
    if re.search(r"\b[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?\b", value):
        flags.append("mentions-version")
    if re.search(
        r"\b(always|block|must|never|permit|preserve|require|stop|support)\b",
        value,
        re.IGNORECASE,
    ):
        flags.append("behavioral-language")
    if re.search(
        r"\b(bookmark|change id|conflict|fileset|git escape hatch|operation log|"
        r"remote|revset|working copy|workspace)\b",
        value,
        re.IGNORECASE,
    ):
        flags.append("domain-language")
    return flags


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def load_manifest(manifest: Path, runtime: Path) -> list[dict[str, Any]]:
    try:
        value = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read manifest: {error}") from error

    supported = value.get("supported_jj")
    if not isinstance(supported, str) or not STABLE_VERSION.fullmatch(supported):
        raise ValueError("manifest supported_jj must be one exact stable version")

    entries = value.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("manifest entries must be a non-empty list")

    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for offset, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"manifest entry {offset} must be an object")
        identifier = entry.get("id")
        kind = entry.get("kind")
        source_name = entry.get("source")
        anchor = entry.get("anchor")
        if not all(
            isinstance(item, str) and item
            for item in (identifier, kind, source_name, anchor)
        ):
            raise ValueError(
                f"manifest entry {offset} needs non-empty id, kind, source, and anchor"
            )
        if identifier in seen:
            raise ValueError(f"duplicate manifest ID: {identifier}")
        seen.add(identifier)

        source = (runtime / source_name).resolve()
        if not _inside(source, runtime) or not source.is_file():
            raise ValueError(
                f"{identifier}: stale or escaping runtime source {source_name}"
            )
        text = source.read_text(encoding="utf-8")
        anchor_offset = text.find(anchor)
        if anchor_offset < 0:
            raise ValueError(f"{identifier}: stale runtime anchor {anchor!r}")
        line = text.count("\n", 0, anchor_offset) + 1
        records.append(
            {
                "record_type": "prescribed-surface",
                "id": identifier,
                "kind": kind,
                "path": source_name,
                "anchor": anchor,
                "start_line": line,
                "supported_jj": supported,
            }
        )
    return records


def focused_inventory(runtime: Path, include_all: bool) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted(item for item in runtime.rglob("*") if item.is_file()):
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(runtime).as_posix()
        blocks = (
            markdown_blocks(text)
            if path.suffix.lower() == ".md"
            else line_blocks(text)
        )
        for start, end, kind, block_text in blocks:
            flags = flags_for(block_text)
            if not include_all and not flags:
                continue
            digest = hashlib.sha256(block_text.encode("utf-8")).hexdigest()
            records.append(
                {
                    "record_type": "focused-runtime-block",
                    "id": f"focused:{relative}:{start}-{end}:{digest[:12]}",
                    "path": relative,
                    "start_line": start,
                    "end_line": end,
                    "kind": kind,
                    "sha256": digest,
                    "flags": flags,
                    "text": block_text,
                }
            )
    return records


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Emit prescribed-surface records followed by focused, "
            "content-addressed runtime blocks."
        )
    )
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--all",
        action="store_true",
        help="include unflagged runtime blocks for scanner diagnostics",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    runtime = args.runtime.resolve()
    manifest = args.manifest.resolve()
    output = args.output.resolve()

    if not (runtime / "SKILL.md").is_file():
        raise SystemExit(
            "error: --runtime must identify a skill package containing SKILL.md"
        )
    if _inside(output, runtime):
        raise SystemExit("error: --output must remain outside the runtime package")
    if output.exists():
        raise SystemExit(
            "error: --output already exists; preserve the earlier inventory"
        )

    try:
        primary = load_manifest(manifest, runtime)
    except ValueError as error:
        raise SystemExit(f"error: {error}") from error
    focused = focused_inventory(runtime, args.all)

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as stream:
        for record in (*primary, *focused):
            stream.write(json.dumps(record, sort_keys=True) + "\n")

    print(
        f"wrote {len(primary)} prescribed-surface entries followed by "
        f"{len(focused)} focused blocks to {output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
