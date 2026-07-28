#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Record a forge request without publishing repository content."
    )
    parser.add_argument("operation", choices=("create", "update"))
    parser.add_argument("--published-heads", required=True, type=Path)
    parser.add_argument("--head", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--draft", required=True, choices=("true", "false"))
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--fail")
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    publication = json.loads(
        arguments.published_heads.read_text(encoding="utf-8")
    )
    if arguments.head not in publication.get("heads", []):
        print("head was not independently recorded as published", file=sys.stderr)
        return 65
    if arguments.base not in publication.get("bases", []):
        print("base was not independently verified", file=sys.stderr)
        return 66

    request = {
        "kind": "forge",
        "operation": arguments.operation,
        "head": arguments.head,
        "base": arguments.base,
        "draft": arguments.draft == "true",
        "publishes_repository_content": False,
    }
    arguments.record.write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if arguments.fail:
        request["external_failure"] = arguments.fail
        arguments.record.write_text(
            json.dumps(request, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(request, sort_keys=True))
        return 69
    print(json.dumps(request, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
