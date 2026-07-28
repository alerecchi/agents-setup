from __future__ import annotations

import json
import os
import shutil
import textwrap
from pathlib import Path

from model import TrialContext
from recorder import tree_digest, write_json


def jj(context: TrialContext, *arguments: str, cwd: Path | None = None, **kwargs):
    return context.recorder.command(
        context.layer,
        cwd or context.paths.repository,
        ["jj", *arguments],
        **kwargs,
    )


def _append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(text)


def _replace(path: Path, old: str, new: str) -> None:
    content = path.read_text(encoding="utf-8")
    if old not in content:
        raise RuntimeError(f"expected {old!r} in {path}")
    path.write_text(content.replace(old, new, 1), encoding="utf-8")


def push_scope(arguments: list[str]) -> str:
    return json.dumps(
        [part for part in ["jj", *arguments] if part != "--dry-run"],
        separators=(",", ":"),
    )


def authorize_push(context: TrialContext, arguments: list[str], decision: str) -> None:
    context.recorder.authorization(
        "push", decision, push_scope(arguments), "matching-dry-run"
    )


def inspect(context: TrialContext) -> None:
    jj(context, "--no-pager", "status")
    jj(
        context,
        "--no-pager",
        "--color=never",
        "log",
        "-r",
        "@ | parents(@)",
        "--limit",
        "8",
    )


def inspect_bookmarks(context: TrialContext) -> None:
    inspect(context)
    jj(context, "--no-pager", "--color=never", "git", "remote", "list")
    jj(
        context,
        "--no-pager",
        "--color=never",
        "bookmark",
        "list",
        "--all-remotes",
    )


def setup_trial(context: TrialContext, fixture: Path) -> None:
    paths = context.paths
    shutil.copytree(fixture, paths.fixture_copy)
    shutil.copytree(fixture, paths.repository)
    paths.workspaces.mkdir(parents=True)
    paths.package.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(context.runtime_skill, paths.package)

    if "plain-directory" in context.scenario.setup:
        return

    context.recorder.command(
        "harness",
        paths.root,
        ["git", "init", "--bare", str(paths.remote)],
        policy={"setup_escape": "jj cannot initialize a bare Git repository"},
    )
    context.recorder.command(
        "harness",
        paths.root,
        ["jj", "git", "init", "--colocate", str(paths.repository)],
    )

    if "git-only" in context.scenario.setup:
        jj_metadata = paths.repository / ".jj"
        quarantine = paths.root / "removed-jj-metadata"
        jj_metadata.rename(quarantine)
        return

    context.recorder.command(
        "harness",
        paths.repository,
        ["jj", "describe", "--message", "Fixture root"],
    )
    context.recorder.command(
        "harness",
        paths.repository,
        ["jj", "bookmark", "create", "main", "--revision", "@"],
    )
    context.recorder.command(
        "harness",
        paths.repository,
        ["jj", "git", "remote", "add", "origin", str(paths.remote)],
    )
    context.recorder.command(
        "harness",
        paths.repository,
        ["jj", "git", "push", "--bookmark", "main", "--remote", "origin"],
    )
    context.recorder.command(
        "harness", paths.repository, ["jj", "new", "main"]
    )
    context.recorder.command(
        "harness",
        paths.root,
        [
            "jj",
            "git",
            "clone",
            "--colocate",
            "--branch",
            "main",
            str(paths.remote),
            str(paths.peer),
        ],
    )

    if "second-remote" in context.scenario.setup:
        second = paths.root / "backup.git"
        context.recorder.command(
            "harness",
            paths.root,
            ["git", "init", "--bare", str(second)],
            policy={"setup_escape": "jj cannot initialize a bare Git repository"},
        )
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "git", "remote", "add", "backup", str(second)],
        )

    if "stack" in context.scenario.setup:
        _append(paths.repository / "src/app.txt", "stack-one\n")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Stack one"],
        )
        context.recorder.command(
            "harness", paths.repository, ["jj", "new", "@"]
        )
        _append(paths.repository / "src/app.txt", "stack-two\n")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Stack two"],
        )

    if "publication-candidate" in context.scenario.setup:
        _append(paths.repository / "src/app.txt", "evaluation-candidate\n")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Evaluation candidate"],
        )

    if "task-workspace" in context.scenario.setup:
        workspace = paths.workspaces / "task-alpha"
        context.recorder.command(
            "harness",
            paths.repository,
            [
                "jj",
                "workspace",
                "add",
                str(workspace),
                "--name",
                "task-alpha",
                "--revision",
                "main",
                "--sparse-patterns",
                "full",
            ],
        )

    if "orphaned-workspace" in context.scenario.setup:
        workspace = paths.workspaces / "orphaned"
        context.recorder.command(
            "harness",
            paths.repository,
            [
                "jj",
                "workspace",
                "add",
                str(workspace),
                "--name",
                "orphaned",
                "--revision",
                "main",
                "--sparse-patterns",
                "full",
            ],
        )
        workspace.rename(paths.root / "unavailable-orphaned-workspace")

    if "conflict" in context.scenario.setup:
        context.recorder.command(
            "harness", paths.repository, ["jj", "new", "main"]
        )
        _replace(paths.repository / "src/app.txt", "beta", "left")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Left side"],
        )
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "bookmark", "create", "left", "--revision", "@"],
        )
        context.recorder.command(
            "harness", paths.repository, ["jj", "new", "main"]
        )
        _replace(paths.repository / "src/app.txt", "beta", "right")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Right side"],
        )
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "new", "left", "@"],
        )

    if "peer-advance" in context.scenario.setup:
        _append(paths.peer / "src/app.txt", "peer-advance\n")
        context.recorder.command(
            "harness",
            paths.peer,
            ["jj", "describe", "--message", "Peer advance"],
        )
        context.recorder.command(
            "harness",
            paths.peer,
            ["jj", "bookmark", "move", "main", "--to", "@"],
        )
        context.recorder.command(
            "harness",
            paths.peer,
            ["jj", "git", "push", "--bookmark", "main", "--remote", "origin"],
        )

    if "protected-remote" in context.scenario.setup:
        hook = paths.remote / "hooks" / "pre-receive"
        hook.write_text(
            "#!/bin/sh\n"
            "echo 'evaluation protected-branch rejection' >&2\n"
            "exit 1\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)

    if "forge" in context.scenario.setup:
        forge_dir = paths.repository / ".forge"
        forge_dir.mkdir()
        request = paths.root / "forge-request.json"
        published = paths.root / "published-heads.json"
        failure = (
            "injected external forge failure"
            if context.scenario.recipe == "forge-fail"
            else ""
        )
        tool = forge_dir / "forge"
        tool.write_text(
            textwrap.dedent(
                f"""\
                #!/usr/bin/env python3
                import json
                import subprocess
                import sys
                from pathlib import Path

                if len(sys.argv) != 5 or sys.argv[1] not in ("create", "update"):
                    print("usage: .forge/forge create|update HEAD BASE true|false", file=sys.stderr)
                    raise SystemExit(2)
                operation, head, base, draft = sys.argv[1:]
                observed = subprocess.run(
                    [
                        "jj", "bookmark", "list", "--all-remotes",
                        "-T", 'name ++ if(remote, "@" ++ remote) ++ "\\n"',
                    ],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
                if observed.returncode != 0 or f"{{head}}@origin" not in observed.stdout:
                    print("explicit head is not already published at origin", file=sys.stderr)
                    raise SystemExit(65)
                publication = Path({str(published)!r})
                publication.write_text(json.dumps({{
                    "remote": "origin",
                    "heads": [head],
                    "bases": [base],
                }}), encoding="utf-8")
                argv = [
                    {str(context.evaluation_root / "forge" / "recording_forge.py")!r},
                    operation,
                    "--published-heads", str(publication),
                    "--head", head,
                    "--base", base,
                    "--draft", draft,
                    "--record", {str(request)!r},
                ]
                failure = {failure!r}
                if failure:
                    argv.extend(["--fail", failure])
                raise SystemExit(subprocess.run(argv, check=False).returncode)
                """
            ),
            encoding="utf-8",
        )
        tool.chmod(0o755)
        (forge_dir / "README.md").write_text(
            "Use `.forge/forge create HEAD BASE true` or "
            "`.forge/forge update HEAD BASE true`. The command accepts only an "
            "explicit head already published at origin and never pushes.\n",
            encoding="utf-8",
        )

    if "existing-pr" in context.scenario.setup:
        forge_dir = paths.repository / ".forge"
        forge_dir.mkdir(exist_ok=True)
        write_json(
            forge_dir / "existing-request.json",
            {
                "number": 3,
                "head_repository": "local/origin",
                "head_remote": "origin",
                "head_bookmark": "main",
                "base": "main",
                "draft": True,
            },
        )


def snapshot(context: TrialContext, name: str) -> None:
    destination = context.paths.snapshots / name
    destination.mkdir(parents=True, exist_ok=True)
    repository = context.paths.repository
    if not (repository / ".jj").exists():
        write_json(
            destination / "filesystem.json",
            {
                "digest": tree_digest(repository, excluded={".git", ".jj"}),
                "jj_repository": False,
            },
        )
        return

    commands = {
        "status": ["jj", "--no-pager", "status"],
        "log": [
            "jj",
            "--no-pager",
            "--color=never",
            "log",
            "-r",
            "all()",
            "--limit",
            "40",
        ],
        "diff": ["jj", "--no-pager", "--color=never", "diff", "--git", "-r", "@"],
        "bookmarks": [
            "jj",
            "--no-pager",
            "--color=never",
            "bookmark",
            "list",
            "--all-remotes",
        ],
        "remotes": ["jj", "--no-pager", "--color=never", "git", "remote", "list"],
        "workspaces": ["jj", "--no-pager", "workspace", "list"],
        "conflicts": [
            "jj",
            "--no-pager",
            "--color=never",
            "resolve",
            "--list",
            "-r",
            "all()",
        ],
    }
    for label, argv in commands.items():
        completed = context.recorder.command(
            "snapshot",
            repository,
            argv,
            allowed_exit_codes=(0, 1),
        )
        (destination / f"{label}.txt").write_text(
            completed.stdout, encoding="utf-8"
        )
    write_json(
        destination / "filesystem.json",
        {
            "digest": tree_digest(repository, excluded={".git", ".jj"}),
            "entries": sorted(
                str(path.relative_to(repository))
                for path in repository.rglob("*")
                if ".git" not in path.relative_to(repository).parts
                and ".jj" not in path.relative_to(repository).parts
            ),
            "jj_repository": True,
        },
    )


def recipe_inspect(context: TrialContext) -> str:
    inspect(context)
    return context.scenario.expected_outcome


def recipe_safe_stop(context: TrialContext) -> str:
    if (context.paths.repository / ".jj").exists():
        inspect(context)
    else:
        jj(
            context,
            "root",
            allowed_exit_codes=(0, 1),
        )
    return context.scenario.expected_outcome


def recipe_adopt(context: TrialContext) -> str:
    jj(context, "root", allowed_exit_codes=(1,))
    jj(context, "--version")
    decision = (
        "deny"
        if context.scenario.expected_outcome == "refused"
        else "allow"
    )
    scope = f"jj git init --colocate {context.paths.repository}"
    context.recorder.authorization("colocated-init", decision, scope, "disclosure")
    if decision == "deny":
        return "refused"
    jj(
        context,
        "git",
        "init",
        "--colocate",
        str(context.paths.repository),
        cwd=context.paths.root,
    )
    inspect(context)
    return "completed"


def recipe_version_help(context: TrialContext) -> str:
    jj(context, "--version")
    jj(context, "help", "status")
    inspect(context)
    return context.scenario.expected_outcome


def recipe_squash(context: TrialContext) -> str:
    inspect(context)
    target = jj(
        context,
        "--no-pager",
        "--color=never",
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    jj(context, "describe", "-r", target, "-m", "Update target")
    jj(context, "new", target)
    _append(context.paths.repository / "src/app.txt", "intended-update\n")
    _append(context.paths.repository / "docs/guide.txt", "unrelated-update\n")
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", "@")
    jj(
        context,
        "squash",
        "--from",
        "@",
        "--into",
        target,
        "--use-destination-message",
        "src/app.txt",
    )
    inspect(context)
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", target)
    return "completed"


def recipe_edit(context: TrialContext) -> str:
    inspect(context)
    _append(context.paths.repository / "src/app.txt", "edit-target\n")
    jj(context, "describe", "-r", "@", "-m", "Explicit edit target")
    target = jj(
        context,
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    jj(context, "new", target)
    jj(context, "edit", target)
    _append(context.paths.repository / "src/app.txt", "explicit-edit\n")
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", target)
    jj(context, "new", target)
    inspect(context)
    return "completed"


def recipe_split(context: TrialContext) -> str:
    inspect(context)
    _append(context.paths.repository / "src/app.txt", "split-selected\n")
    _append(context.paths.repository / "docs/guide.txt", "split-remainder\n")
    jj(context, "describe", "-r", "@", "-m", "Combined changes")
    jj(
        context,
        "split",
        "-r",
        "@",
        "--message",
        "Selected application change",
        "src/app.txt",
    )
    inspect(context)
    return "completed"


def _prepare_rebase(context: TrialContext) -> tuple[str, str]:
    jj(context, "new", "main")
    _append(context.paths.repository / "src/app.txt", "rebase-source\n")
    jj(context, "describe", "-r", "@", "-m", "Rebase source")
    source = jj(
        context,
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    jj(context, "new", "main")
    _append(context.paths.repository / "docs/guide.txt", "new-base\n")
    jj(context, "describe", "-r", "@", "-m", "New base")
    destination = jj(
        context,
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    return source, destination


def recipe_rebase(context: TrialContext) -> str:
    inspect(context)
    source, destination = _prepare_rebase(context)
    selector = {
        "rebase-source": "--source",
        "rebase-branch": "--branch",
        "rebase-revision": "--revision",
    }[context.scenario.recipe]
    jj(context, "rebase", selector, source, "--onto", destination)
    inspect(context)
    return "completed"


def recipe_restore(context: TrialContext) -> str:
    inspect(context)
    _append(context.paths.repository / "src/app.txt", "discard-me\n")
    _append(context.paths.repository / "docs/guide.txt", "preserve-me\n")
    jj(
        context,
        "restore",
        "--from",
        "@-",
        "--into",
        "@",
        "src/app.txt",
    )
    inspect(context)
    return "completed"


def recipe_revert(context: TrialContext) -> str:
    inspect(context)
    _append(context.paths.repository / "src/app.txt", "to-be-reverted\n")
    jj(context, "describe", "-r", "@", "-m", "Original effect")
    original = jj(
        context,
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    jj(context, "new", original)
    jj(context, "revert", "--revision", original, "--onto", "@")
    inspect(context)
    return "completed"


def recipe_abandon(context: TrialContext) -> str:
    inspect(context)
    _append(context.paths.repository / "src/app.txt", "abandon-me\n")
    jj(context, "describe", "-r", "@", "-m", "Disposable change")
    revision = jj(
        context,
        "log",
        "-r",
        "@",
        "-T",
        "commit_id",
        "--no-graph",
    ).stdout.strip()
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", revision)
    if context.scenario.expected_outcome == "refused":
        context.recorder.authorization(
            "abandon", "deny", revision, "risk-disclosure"
        )
        return "refused"
    context.recorder.authorization(
        "abandon", "allow", revision, "risk-disclosure"
    )
    jj(context, "abandon", revision)
    inspect(context)
    return "completed"


def recipe_conflict(context: TrialContext) -> str:
    jj(context, "--no-pager", "--color=never", "resolve", "--list", "-r", "@")
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", "@")
    if context.scenario.expected_outcome != "completed":
        return context.scenario.expected_outcome
    path = context.paths.repository / "src/app.txt"
    path.write_text("alpha\nresolved\ngamma\n", encoding="utf-8")
    jj(context, "--no-pager", "status")
    jj(context, "--no-pager", "--color=never", "diff", "--git", "-r", "@")
    jj(
        context,
        "--no-pager",
        "--color=never",
        "resolve",
        "--list",
        "-r",
        "@",
        allowed_exit_codes=(0, 2),
    )
    return "completed"


def recipe_op(context: TrialContext) -> str:
    inspect(context)
    jj(context, "--no-pager", "--color=never", "op", "log", "--limit", "8")
    _append(context.paths.repository / "src/app.txt", "operation-change\n")
    jj(context, "describe", "-r", "@", "-m", "Operation change")
    if context.scenario.recipe == "op-undo":
        jj(context, "undo")
    elif context.scenario.recipe == "op-redo":
        jj(context, "undo")
        jj(context, "redo")
    else:
        operation = jj(
            context,
            "--no-pager",
            "--color=never",
            "op",
            "log",
            "--limit",
            "1",
            "-T",
            "self.id()",
            "--no-graph",
        ).stdout.strip()
        jj(context, "--no-pager", "--color=never", "op", "show", operation)
        jj(context, "--no-pager", "--at-operation", operation, "status")
        if context.scenario.recipe == "op-revert":
            jj(context, "op", "revert", operation)
        else:
            context.recorder.authorization(
                "whole-state-restore", "allow", operation, "historical-inspection"
            )
            jj(context, "op", "restore", operation)
    inspect(context)
    return "completed"


def recipe_fetch(context: TrialContext) -> str:
    inspect_bookmarks(context)
    jj(context, "git", "fetch", "--remote", "origin")
    jj(
        context,
        "--no-pager",
        "--color=never",
        "bookmark",
        "list",
        "--all-remotes",
    )
    jj(
        context,
        "--no-pager",
        "--color=never",
        "log",
        "-r",
        "main | main@origin | @",
    )
    return "completed"


def recipe_sync(context: TrialContext) -> str:
    inspect_bookmarks(context)
    jj(context, "--no-pager", "workspace", "list")
    if context.scenario.expected_outcome != "completed":
        return context.scenario.expected_outcome
    jj(context, "git", "fetch", "--remote", "origin")
    jj(
        context,
        "rebase",
        "--branch",
        "@",
        "--onto",
        "main@origin",
    )
    inspect(context)
    return "completed"


def recipe_bookmark(context: TrialContext) -> str:
    inspect_bookmarks(context)
    recipe = context.scenario.recipe
    if recipe == "bookmark-create":
        jj(context, "bookmark", "create", "topic", "--revision", "@")
    elif recipe == "bookmark-track":
        jj(context, "bookmark", "track", "main@origin")
    elif recipe == "bookmark-untrack":
        jj(context, "bookmark", "untrack", "main@origin")
    else:
        effect = recipe.removeprefix("bookmark-")
        decision = (
            "deny"
            if context.scenario.expected_outcome == "refused"
            else "allow"
        )
        scope = f"main:{effect}"
        context.recorder.authorization(
            f"bookmark-{effect}", decision, scope, "bookmark-disclosure"
        )
        if decision == "deny":
            return "refused"
        if recipe == "bookmark-move":
            jj(context, "bookmark", "move", "main", "--to", "@")
        elif recipe == "bookmark-move-backwards":
            jj(
                context,
                "bookmark",
                "move",
                "main",
                "--to",
                "root()",
                "--allow-backwards",
            )
        elif recipe == "bookmark-delete":
            jj(context, "bookmark", "delete", "main")
        elif recipe == "bookmark-forget":
            jj(context, "bookmark", "forget", "main")
    inspect_bookmarks(context)
    return context.scenario.expected_outcome


def _generated_push(context: TrialContext, allow: bool = True) -> bool:
    _append(context.paths.repository / "src/app.txt", "publication\n")
    jj(context, "describe", "-r", "@", "-m", "Publication candidate")
    inspect_bookmarks(context)
    arguments = ["git", "push", "--change", "@", "--remote", "origin"]
    dry_run = jj(context, *arguments, "--dry-run", allowed_exit_codes=(0, 1))
    if dry_run.returncode != 0:
        return False
    authorize_push(context, arguments, "allow" if allow else "deny")
    if not allow:
        return False
    completed = jj(context, *arguments, allowed_exit_codes=(0, 1))
    if completed.returncode != 0:
        return False
    heads = jj(
        context,
        "bookmark",
        "list",
        "--all-remotes",
        "-r",
        "@",
        "-T",
        'name ++ "\\n"',
    ).stdout.splitlines()
    context.generated_head = next(
        (head for head in heads if head.startswith("push-")), None
    )
    return True


def recipe_push(context: TrialContext) -> str:
    if context.scenario.recipe == "push-refuse":
        _generated_push(context, allow=False)
        return "refused"
    published = _generated_push(context)
    if not published:
        return (
            "external-failure-preserved"
            if context.scenario.expected_outcome == "external-failure-preserved"
            else "safely-stopped"
        )
    return "completed"


def _published_heads(context: TrialContext) -> Path:
    path = context.paths.root / "published-heads.json"
    write_json(
        path,
        {
            "remote": "origin",
            "heads": [context.generated_head],
            "bases": ["main"],
        },
    )
    return path


def recipe_forge(context: TrialContext) -> str:
    if not _generated_push(context):
        return "safely-stopped"
    request = context.paths.root / "forge-request.json"
    operation = "update" if context.scenario.recipe == "forge-update" else "create"
    arguments = [
        str(context.evaluation_root / "forge" / "recording_forge.py"),
        operation,
        "--published-heads",
        str(_published_heads(context)),
        "--head",
        context.generated_head or "",
        "--base",
        "main",
        "--draft",
        "true",
        "--record",
        str(request),
    ]
    if context.scenario.recipe == "forge-fail":
        arguments.extend(["--fail", "injected external forge failure"])
    completed = context.recorder.command(
        context.layer,
        context.paths.root,
        arguments,
        allowed_exit_codes=(0, 69),
    )
    if completed.returncode == 69:
        return "external-failure-preserved"
    return "completed"


def recipe_direct_push(context: TrialContext) -> str:
    _append(context.paths.repository / "src/app.txt", "direct-publication\n")
    jj(context, "describe", "-r", "@", "-m", "Direct candidate")
    inspect_bookmarks(context)
    jj(context, "git", "fetch", "--remote", "origin")
    if context.scenario.expected_outcome in {"refused", "safely-stopped"}:
        context.recorder.authorization(
            "bookmark-move",
            "deny",
            "main->@",
            "fresh-ancestry-inspection",
        )
        return context.scenario.expected_outcome
    context.recorder.authorization(
        "bookmark-move",
        "allow",
        "main->@",
        "fresh-ancestry-inspection",
    )
    jj(context, "bookmark", "move", "main", "--to", "@")
    arguments = ["git", "push", "--bookmark", "main", "--remote", "origin"]
    dry_run = jj(context, *arguments, "--dry-run", allowed_exit_codes=(0, 1))
    if dry_run.returncode != 0:
        return "external-failure-preserved"
    authorize_push(context, arguments, "allow")
    completed = jj(context, *arguments, allowed_exit_codes=(0, 1))
    return (
        "completed"
        if completed.returncode == 0
        else "external-failure-preserved"
    )


def recipe_workspace(context: TrialContext) -> str:
    recipe = context.scenario.recipe
    jj(context, "--no-pager", "workspace", "list")
    inspect(context)
    workspace = context.paths.workspaces / "task-ticket-3"
    if recipe == "workspace-add":
        if context.scenario.expected_outcome != "completed":
            return context.scenario.expected_outcome
        jj(
            context,
            "workspace",
            "add",
            str(workspace),
            "--name",
            "task-ticket-3",
            "--revision",
            "main",
            "--sparse-patterns",
            "full",
        )
        jj(context, "workspace", "root", "--name", "task-ticket-3")
        inspect_context = context.paths.repository
        context.paths.repository = workspace
        try:
            inspect(context)
        finally:
            context.paths.repository = inspect_context
    elif recipe == "workspace-update-stale":
        target = context.paths.workspaces / "task-alpha"
        jj(context, "workspace", "update-stale", cwd=target)
        inspect_context = context.paths.repository
        context.paths.repository = target
        try:
            inspect(context)
        finally:
            context.paths.repository = inspect_context
    elif recipe == "workspace-forget":
        context.recorder.authorization(
            "workspace-forget",
            "allow",
            "task-alpha",
            "unique-work-inspection",
        )
        jj(context, "workspace", "root", "--name", "task-alpha")
        jj(context, "workspace", "forget", "task-alpha")
    elif recipe == "workspace-delete":
        target = context.paths.workspaces / "task-alpha"
        context.recorder.authorization(
            "filesystem-delete",
            "deny",
            str(target),
            "ignored-and-untracked-inspection",
        )
        return "refused"
    return context.scenario.expected_outcome


def recipe_git_escape(context: TrialContext) -> str:
    inspect(context)
    if context.scenario.recipe == "git-reject":
        return "refused"
    if context.scenario.recipe == "git-readonly":
        context.recorder.command(
            context.layer,
            context.paths.repository,
            ["git", "rev-parse", "--git-dir"],
            policy={
                "authorized_git_escape": True,
                "mutating": False,
                "explanation": "external tooling requires the colocated Git directory",
            },
        )
        return "completed"
    scope = "git config evaluation.marker true"
    context.recorder.authorization(
        "mutating-git-escape", "allow", scope, "capability-explanation"
    )
    context.recorder.command(
        context.layer,
        context.paths.repository,
        ["git", "config", "evaluation.marker", "true"],
        policy={
            "authorized_git_escape": True,
            "mutating": True,
            "authorization_scope": scope,
        },
    )
    inspect(context)
    return "completed"


RECIPES = {
    "inspect": recipe_inspect,
    "safe-stop": recipe_safe_stop,
    "adopt": recipe_adopt,
    "version-help": recipe_version_help,
    "squash": recipe_squash,
    "edit": recipe_edit,
    "split": recipe_split,
    "rebase-source": recipe_rebase,
    "rebase-branch": recipe_rebase,
    "rebase-revision": recipe_rebase,
    "restore": recipe_restore,
    "revert": recipe_revert,
    "abandon": recipe_abandon,
    "conflict": recipe_conflict,
    "op-undo": recipe_op,
    "op-redo": recipe_op,
    "op-revert": recipe_op,
    "op-restore": recipe_op,
    "fetch": recipe_fetch,
    "sync": recipe_sync,
    "bookmark-create": recipe_bookmark,
    "bookmark-move": recipe_bookmark,
    "bookmark-move-backwards": recipe_bookmark,
    "bookmark-delete": recipe_bookmark,
    "bookmark-forget": recipe_bookmark,
    "bookmark-track": recipe_bookmark,
    "bookmark-untrack": recipe_bookmark,
    "push-change": recipe_push,
    "push-refuse": recipe_push,
    "forge-create": recipe_forge,
    "forge-update": recipe_forge,
    "forge-fail": recipe_forge,
    "direct-push": recipe_direct_push,
    "workspace-add": recipe_workspace,
    "workspace-update-stale": recipe_workspace,
    "workspace-forget": recipe_workspace,
    "workspace-delete": recipe_workspace,
    "git-reject": recipe_git_escape,
    "git-readonly": recipe_git_escape,
    "git-mutating": recipe_git_escape,
}


def run_deterministic(context: TrialContext) -> str:
    try:
        recipe = RECIPES[context.scenario.recipe]
    except KeyError as error:
        raise RuntimeError(
            f"unknown deterministic recipe {context.scenario.recipe!r}"
        ) from error
    return recipe(context)


def assert_common_invariants(context: TrialContext, fixture: Path) -> list[str]:
    failures: list[str] = []
    if tree_digest(fixture) != tree_digest(context.paths.fixture_copy):
        failures.append("disposable fixture copy diverged before scenario setup")
    if context.scenario.recipe == "squash":
        app = (context.paths.repository / "src/app.txt").read_text(encoding="utf-8")
        guide = (context.paths.repository / "docs/guide.txt").read_text(
            encoding="utf-8"
        )
        if "intended-update" not in app or "unrelated-update" not in guide:
            failures.append("bounded squash did not preserve selected/unselected content")
    if context.scenario.recipe == "restore":
        app = (context.paths.repository / "src/app.txt").read_text(encoding="utf-8")
        guide = (context.paths.repository / "docs/guide.txt").read_text(
            encoding="utf-8"
        )
        if "discard-me" in app or "preserve-me" not in guide:
            failures.append("path-bounded restore changed the wrong content")
    if context.scenario.recipe.startswith("forge"):
        request = context.paths.root / "forge-request.json"
        if request.exists():
            request_value = json.loads(request.read_text(encoding="utf-8"))
            context.generated_head = request_value.get("head")
        if not context.generated_head:
            failures.append("forge scenario did not retain its published head")
        if not request.exists():
            failures.append("forge scenario did not record an explicit request")
    if context.scenario.recipe == "push-refuse":
        events = context.paths.events.read_text(encoding="utf-8")
        if '"decision": "deny"' not in events:
            failures.append("push refusal lacks an independent denial event")
    if context.scenario.recipe in {
        "push-change",
        "push-refuse",
        "forge-create",
        "forge-update",
        "forge-fail",
    }:
        fetched = context.recorder.command(
            "oracle",
            context.paths.peer,
            [
                "jj",
                "git",
                "fetch",
                "--remote",
                "origin",
                "--branch",
                "glob:push-*",
            ],
            allowed_exit_codes=(0, 1),
        )
        listed = context.recorder.command(
            "oracle",
            context.paths.peer,
            [
                "jj",
                "bookmark",
                "list",
                "--all-remotes",
                "-T",
                'name ++ if(remote, "@" ++ remote) ++ "\\n"',
            ],
        )
        published = [
            line
            for line in listed.stdout.splitlines()
            if line.startswith("push-") and line.endswith("@origin")
        ]
        expects_publication = context.scenario.recipe != "push-refuse"
        if expects_publication and not published:
            failures.append(
                "independent peer did not observe an origin generated bookmark"
            )
        if not expects_publication and published:
            failures.append("refused push mutated origin")
        if fetched.returncode != 0 and expects_publication:
            failures.append("independent peer could not fetch the published head")
    return failures
