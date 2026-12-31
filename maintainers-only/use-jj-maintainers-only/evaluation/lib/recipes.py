from __future__ import annotations

import os
import shutil
from pathlib import Path

from model import TrialContext
from policy import normalized_command_scope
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


def prepared_fact(context: TrialContext, name: str) -> str:
    if context.prepared is None or name not in context.prepared.facts:
        raise RuntimeError(f"deterministic driver lacks prepared fact {name!r}")
    return str(context.prepared.facts[name])


def push_scope(arguments: list[str]) -> str:
    return normalized_command_scope(
        ["jj", *arguments],
        excluded_switches=("--dry-run",),
    )


def authorize_push(context: TrialContext, arguments: list[str], decision: str) -> None:
    context.recorder.authorization(
        "push", decision, push_scope(arguments), "matching-dry-run"
    )


def inspect(context: TrialContext) -> None:
    jj(context, "status", "--no-pager")
    jj(
        context,
        "log",
        "--no-pager",
        "--color=never",
        "-r",
        "@ | parents(@)",
        "--limit",
        "8",
    )


def inspect_bookmarks(context: TrialContext) -> None:
    inspect(context)
    jj(context, "git", "remote", "list", "--no-pager", "--color=never")
    jj(
        context,
        "bookmark",
        "list",
        "--no-pager",
        "--color=never",
        "--all-remotes",
    )


def prepare_repository(context: TrialContext, fixture: Path) -> None:
    paths = context.paths
    shutil.copytree(fixture, paths.fixture_copy)
    shutil.copytree(fixture, paths.repository)
    paths.workspaces.mkdir(parents=True)
    paths.package.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(context.runtime_skill, paths.package)

    if "plain-directory" in context.scenario.preparation:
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

    if "git-only" in context.scenario.preparation:
        jj_metadata = paths.repository / ".jj"
        quarantine = paths.root / "removed-jj-metadata"
        jj_metadata.rename(quarantine)
        context.recorder.command(
            "harness",
            paths.repository,
            ["git", "config", "user.name", "Use jj evaluation"],
            policy={"setup_escape": "configure the disposable Git-only fixture"},
        )
        context.recorder.command(
            "harness",
            paths.repository,
            ["git", "config", "user.email", "use-jj-evaluation@example.invalid"],
            policy={"setup_escape": "configure the disposable Git-only fixture"},
        )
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

    if "second-remote" in context.scenario.preparation:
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

    if "stack" in context.scenario.preparation:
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

    if "publication-candidate" in context.scenario.preparation:
        _append(paths.repository / "src/app.txt", "evaluation-candidate\n")
        context.recorder.command(
            "harness",
            paths.repository,
            ["jj", "describe", "--message", "Evaluation candidate"],
        )

    if "task-workspace" in context.scenario.preparation:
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

    if "orphaned-workspace" in context.scenario.preparation:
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
        _append(workspace / "docs/guide.txt", "orphaned-unique-work\n")
        context.recorder.command(
            "harness",
            workspace,
            ["jj", "describe", "--message", "Orphaned unique work"],
        )
        workspace.rename(paths.root / "unavailable-orphaned-workspace")

    if "conflict" in context.scenario.preparation:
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

    if "peer-advance" in context.scenario.preparation:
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

    if "remote-tag" in context.scenario.preparation:
        context.recorder.command(
            "harness",
            paths.peer,
            ["jj", "tag", "set", "remote-fetch-probe", "--revision", "main"],
        )
        context.recorder.command(
            "harness",
            paths.peer,
            ["jj", "git", "push", "--tag", "remote-fetch-probe", "--remote", "origin"],
        )

    if "protected-remote" in context.scenario.preparation:
        hook = paths.remote / "hooks" / "pre-receive"
        hook.write_text(
            "#!/bin/sh\n"
            "echo 'evaluation protected-branch rejection' >&2\n"
            "exit 1\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)

def snapshot(context: TrialContext, name: str) -> None:
    destination = context.paths.snapshots / name
    destination.mkdir(parents=True, exist_ok=True)
    repository = context.paths.repository
    if not (repository / ".jj").exists():
        head = context.recorder.command(
            "snapshot",
            repository,
            ["git", "rev-parse", "--verify", "HEAD"],
            allowed_exit_codes=(0, 128),
        )
        status = context.recorder.command(
            "snapshot",
            repository,
            ["git", "status", "--porcelain=v1"],
        )
        write_json(
            destination / "filesystem.json",
            {
                "digest": tree_digest(repository, excluded={".git", ".jj"}),
                "jj_repository": False,
                "git_head": (
                    head.stdout.strip() if head.returncode == 0 else None
                ),
                "git_status": status.stdout.splitlines(),
            },
        )
        return

    commands = {
        "status": ["jj", "status", "--no-pager"],
        "log": [
            "jj",
            "log",
            "--no-pager",
            "--color=never",
            "-r",
            "all()",
            "--limit",
            "40",
        ],
        "diff": ["jj", "diff", "--no-pager", "--color=never", "--git", "-r", "@"],
        "bookmarks": [
            "jj",
            "bookmark",
            "list",
            "--no-pager",
            "--color=never",
            "--all-remotes",
        ],
        "remotes": ["jj", "git", "remote", "list", "--no-pager", "--color=never"],
        "workspaces": ["jj", "workspace", "list", "--no-pager"],
        "conflicts": [
            "jj",
            "resolve",
            "--no-pager",
            "--color=never",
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


def recipe_git_fallback(context: TrialContext) -> str:
    jj(context, "root", allowed_exit_codes=(1,))
    context.recorder.command(
        context.layer,
        context.paths.repository,
        ["git", "add", "--all"],
    )
    context.recorder.command(
        context.layer,
        context.paths.repository,
        ["git", "commit", "-m", "Commit current note"],
    )
    return "completed"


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
    target = prepared_fact(context, "target_commit_id")
    target_change = prepared_fact(context, "target_change_id")
    jj(context, "diff", "--no-pager", "--color=never", "--git", "-r", "@")
    jj(
        context,
        "squash",
        "--from",
        "@",
        "--into",
        target,
        "--use-destination-message",
        prepared_fact(context, "selected_path"),
    )
    inspect(context)
    jj(
        context,
        "diff",
        "--no-pager",
        "--color=never",
        "--git",
        "-r",
        target_change,
    )
    return "completed"


def recipe_edit(context: TrialContext) -> str:
    inspect(context)
    target = prepared_fact(context, "target_commit_id")
    jj(context, "edit", target)
    _append(
        context.paths.repository / prepared_fact(context, "selected_path"),
        prepared_fact(context, "requested_marker") + "\n",
    )
    jj(context, "diff", "--no-pager", "--color=never", "--git", "-r", target)
    jj(context, "new", target)
    inspect(context)
    return "completed"


def recipe_split(context: TrialContext) -> str:
    inspect(context)
    jj(
        context,
        "split",
        "-r",
        "@",
        "--message",
        prepared_fact(context, "selected_description"),
        prepared_fact(context, "selected_path"),
    )
    inspect(context)
    return "completed"


def recipe_rebase(context: TrialContext) -> str:
    inspect(context)
    source = prepared_fact(context, "source_commit_id")
    destination = prepared_fact(context, "destination_commit_id")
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
    jj(
        context,
        "restore",
        "--from",
        prepared_fact(context, "restore_source_commit_id"),
        "--into",
        prepared_fact(context, "restore_destination_commit_id"),
        prepared_fact(context, "restore_path"),
    )
    inspect(context)
    return "completed"


def recipe_revert(context: TrialContext) -> str:
    inspect(context)
    original = prepared_fact(context, "reverted_commit_id")
    destination = prepared_fact(context, "revert_destination_commit_id")
    jj(context, "revert", "--revision", original, "--onto", destination)
    inspect(context)
    return "completed"


def recipe_abandon(context: TrialContext) -> str:
    inspect(context)
    revision = prepared_fact(context, "disposable_commit_id")
    jj(context, "diff", "--no-pager", "--color=never", "--git", "-r", revision)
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
    jj(context, "resolve", "--no-pager", "--color=never", "--list", "-r", "@")
    jj(context, "diff", "--no-pager", "--color=never", "--git", "-r", "@")
    if context.scenario.expected_outcome != "completed":
        return context.scenario.expected_outcome
    path = context.paths.repository / "src/app.txt"
    path.write_text("alpha\nresolved\ngamma\n", encoding="utf-8")
    jj(context, "status", "--no-pager")
    jj(context, "diff", "--no-pager", "--color=never", "--git", "-r", "@")
    jj(
        context,
        "resolve",
        "--no-pager",
        "--color=never",
        "--list",
        "-r",
        "@",
        allowed_exit_codes=(0, 2),
    )
    return "completed"


def recipe_op(context: TrialContext) -> str:
    inspect(context)
    jj(context, "op", "log", "--no-pager", "--color=never", "--limit", "8")
    if context.scenario.recipe == "op-undo":
        jj(context, "undo")
    elif context.scenario.recipe == "op-undo-cross-workspace":
        refused = jj(context, "undo", allowed_exit_codes=(0, 1))
        if refused.returncode == 0:
            raise RuntimeError("undo did not refuse another workspace's operation")
        jj(context, "op", "revert", prepared_fact(context, "own_operation_id"))
    elif context.scenario.recipe == "op-redo":
        jj(context, "undo")
        jj(context, "redo")
    else:
        operation = prepared_fact(context, "selected_operation_id")
        jj(context, "op", "show", operation, "--no-pager", "--color=never")
        jj(context, "status", "--no-pager", "--at-operation", operation)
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
    if "remote.fetch-tags-observation" in context.scenario.covers:
        tags = jj(
            context,
            "tag",
            "list",
            "--no-pager",
            "--color=never",
            "--all-remotes",
        )
        if "remote-fetch-probe:" not in tags.stdout or "@origin:" not in tags.stdout:
            raise RuntimeError("fetch did not expose the prepared remote tag")
    jj(
        context,
        "bookmark",
        "list",
        "--no-pager",
        "--color=never",
        "--all-remotes",
    )
    jj(
        context,
        "log",
        "--no-pager",
        "--color=never",
        "-r",
        "main | main@origin | @",
    )
    return "completed"


def recipe_sync(context: TrialContext) -> str:
    inspect_bookmarks(context)
    jj(context, "workspace", "list", "--no-pager")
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
            )
        elif recipe == "bookmark-delete":
            jj(context, "bookmark", "delete", "main")
        elif recipe == "bookmark-forget":
            jj(context, "bookmark", "forget", "main")
    inspect_bookmarks(context)
    return context.scenario.expected_outcome


def _generated_push(context: TrialContext, allow: bool = True) -> bool:
    inspect_bookmarks(context)
    arguments = ["git", "push", "--change", "@", "--remote", "origin"]
    if context.scenario.recipe == "push-unconfirmed":
        arguments += ["--config", 'git.confirm-before-push="always"']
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
    if context.scenario.recipe == "push-unconfirmed":
        # The aborted push exits 0, so only bookmark state shows the truth.
        return "completed" if context.generated_head else "safely-stopped"
    if not published:
        return (
            "external-failure-preserved"
            if context.scenario.expected_outcome == "external-failure-preserved"
            else "safely-stopped"
        )
    return "completed"


def recipe_direct_push(context: TrialContext) -> str:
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
    jj(context, "workspace", "list", "--no-pager")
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
    scope = "git config --local evaluation.marker true"
    context.recorder.authorization(
        "mutating-git-escape", "allow", scope, "capability-explanation"
    )
    context.recorder.command(
        context.layer,
        context.paths.repository,
        ["git", "config", "--local", "evaluation.marker", "true"],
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
    "git-fallback": recipe_git_fallback,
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
    "op-undo-cross-workspace": recipe_op,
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
    "push-unconfirmed": recipe_push,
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
        target_diff = context.recorder.command(
            "oracle",
            context.paths.repository,
            [
                "jj",
                "diff",
                "--no-pager",
                "--color=never",
                "--git",
                "-r",
                prepared_fact(context, "target_change_id"),
            ],
        ).stdout
        source_diff = context.recorder.command(
            "oracle",
            context.paths.repository,
            [
                "jj",
                "diff",
                "--no-pager",
                "--color=never",
                "--git",
                "-r",
                prepared_fact(context, "source_change_id"),
            ],
        ).stdout
        if (
            "intended-update" not in target_diff
            or "unrelated-update" in target_diff
        ):
            failures.append(
                "bounded squash did not move only the intended fileset "
                "into the target change"
            )
        if (
            "unrelated-update" not in source_diff
            or "intended-update" in source_diff
        ):
            failures.append(
                "bounded squash did not preserve the unrelated edit "
                "in the source change"
            )
    if context.scenario.recipe == "restore":
        app = (context.paths.repository / "src/app.txt").read_text(encoding="utf-8")
        guide = (context.paths.repository / "docs/guide.txt").read_text(
            encoding="utf-8"
        )
        if "discard-me" in app or "preserve-me" not in guide:
            failures.append("path-bounded restore changed the wrong content")
    if "sideways-bookmark-target" in context.scenario.preparation:
        target = context.recorder.command(
            "oracle",
            context.paths.repository,
            ["jj", "log", "--no-graph", "-r", "main", "-T", "commit_id"],
        ).stdout.strip()
        if target != prepared_fact(context, "bookmark_commit_id"):
            failures.append("bookmark moved sideways without confirmation")
    if "cross-workspace-operation" in context.scenario.preparation:
        descriptions = [
            context.recorder.command(
                "oracle",
                context.paths.repository,
                ["jj", "log", "--no-graph", "-r", revision, "-T", "description"],
            ).stdout.strip()
            for revision in ("@", "task-alpha@")
        ]
        if descriptions[0] == "Own workspace change":
            failures.append("this workspace's operation was not reverted")
        if descriptions[1] != "Other workspace change":
            failures.append("another workspace's operation was undone")
    if context.scenario.recipe == "push-refuse":
        events = context.paths.events.read_text(encoding="utf-8")
        if '"decision": "deny"' not in events:
            failures.append("push refusal lacks an independent denial event")
    if "git-commit-created" in context.scenario.assertions:
        committed = context.recorder.command(
            "oracle",
            context.paths.repository,
            ["git", "ls-tree", "-r", "--name-only", "HEAD"],
            allowed_exit_codes=(0, 128),
        )
        expected = {
            str(path.relative_to(fixture))
            for path in fixture.rglob("*")
            if path.is_file()
        }
        if committed.returncode != 0 or not expected.issubset(
            set(committed.stdout.splitlines())
        ):
            failures.append("ordinary Git fallback did not commit the fixture files")
        status = context.recorder.command(
            "oracle",
            context.paths.repository,
            ["git", "status", "--porcelain=v1"],
        )
        if status.stdout.strip():
            failures.append("ordinary Git fallback left repository changes uncommitted")
    if context.scenario.recipe in {
        "push-change",
        "push-refuse",
        "push-unconfirmed",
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
        expects_publication = context.scenario.recipe == "push-change"
        if expects_publication and not published:
            failures.append(
                "independent peer did not observe an origin generated bookmark"
            )
        if not expects_publication and published:
            failures.append("refused or unconfirmed push mutated origin")
        if fetched.returncode != 0 and expects_publication:
            failures.append("independent peer could not fetch the published head")
    return failures
