#!/usr/bin/env python3
"""Fetch skill directories and apply reviewed proposals. Python 3.10+, Git."""

import argparse
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlparse
import uuid


class Error(Exception):
    pass


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def safe_path(path):
    for part in (path, *path.parents):
        if part.is_symlink():
            raise Error(f"Symlink not supported: {part}")
    return path


def files(path):
    safe_path(path)
    if not path.exists():
        return {}
    if path.is_file():
        return {"": path}
    result = {}
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise Error(f"Symlink not supported: {item}")
        if item.is_file():
            result[item.relative_to(path).as_posix()] = item
        elif not item.is_dir():
            raise Error(f"Unsupported file: {item}")
    return result


def fingerprint(path):
    if not path.exists():
        return None
    entries = [(name, hashlib.sha256(p.read_bytes()).hexdigest(),
                bool(p.stat().st_mode & 0o111)) for name, p in files(path).items()]
    return hashlib.sha256(json.dumps([path.is_dir(), entries]).encode()).hexdigest()


def copy(source, target):
    files(source)
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def remove(path):
    safe_path(path)
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def diff(before, after):
    old, new = files(before), files(after)
    output = []
    for name in sorted(old.keys() | new.keys()):
        a = old[name].read_bytes() if name in old else b""
        b = new[name].read_bytes() if name in new else b""
        am = bool(old[name].stat().st_mode & 0o111) if name in old else None
        bm = bool(new[name].stat().st_mode & 0o111) if name in new else None
        if a == b and am == bm:
            continue
        output.append(f"\nFile: {name or '(file)'}; executable: {am} -> {bm}\n")
        try:
            if b"\0" in a or b"\0" in b:
                raise UnicodeError()
            output.extend(difflib.unified_diff(
                a.decode().splitlines(keepends=True), b.decode().splitlines(keepends=True),
                fromfile=f"before/{name}", tofile=f"after/{name}"))
        except UnicodeError:
            output.append(f"Binary contents changed ({len(a)} -> {len(b)} bytes)\n")
    return "".join(output) or "No changes.\n"


def git(repo, *arguments):
    environment = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="ssh -oBatchMode=yes")
    command = ["git", "-C", str(repo), *arguments] if repo else ["git", *arguments]
    process = subprocess.run(command, env=environment, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
    if process.returncode:
        raise Error(process.stderr.decode(errors="replace").strip())
    return process.stdout


def source_from_url(url, ref, path):
    parsed = urlparse(url)
    parts = unquote(parsed.path).strip("/").split("/")
    if parsed.scheme != "https" or parsed.netloc != "github.com" or len(parts) < 2:
        raise Error("Use an https://github.com/owner/repo[/tree/ref/path] URL")
    owner, repository = parts[:2]
    repository = repository.removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner + repository):
        raise Error("Invalid GitHub repository")
    tail = parts[2:]
    if tail and tail[0] not in ("tree", "blob"):
        raise Error("Expected a repository, tree, or blob URL")
    return {"repository_url": f"https://github.com/{owner}/{repository}",
            "requested_url": url, "ref": ref, "path": path,
            "url_tail": tail[1:] if tail else [], "blob": bool(tail and tail[0] == "blob")}


def validate_source_path(value):
    if value == ".":
        return value
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts or value.startswith("-"):
        raise Error("Skill path must be relative and stay inside the repository")
    return path.as_posix()


def fetch(source, destination, repository_override=None):
    source = dict(source)
    with tempfile.TemporaryDirectory(prefix="skill-fetch-") as temporary:
        repository = Path(temporary) / "upstream.git"
        remote = repository_override or source["repository_url"] + ".git"
        git(None, "clone", "--bare", "--filter=blob:none", "--", remote, str(repository))
        refs = git(repository, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/tags").decode().splitlines()
        tail = source.pop("url_tail", [])
        blob = source.pop("blob", False)
        if not source["ref"]:
            if tail:
                candidates = [r.removeprefix("refs/heads/").removeprefix("refs/tags/") for r in refs]
                candidates += [tail[0]] if re.fullmatch(r"[0-9a-fA-F]{7,40}", tail[0]) else []
                matching = [r for r in candidates if tail[:len(r.split("/"))] == r.split("/")]
                if not matching:
                    raise Error("Cannot resolve URL ref; specify --ref and --path")
                source["ref"] = max(matching, key=lambda r: len(r.split("/")))
            else:
                source["ref"] = git(repository, "symbolic-ref", "HEAD").decode().strip().removeprefix("refs/heads/")
        if not source["path"]:
            rest = tail[len(source["ref"].split("/")):] if tail else []
            if blob:
                if not rest or rest[-1] != "SKILL.md":
                    raise Error("Blob URLs must point to SKILL.md")
                rest = rest[:-1]
            source["path"] = "/".join(rest) or "."
        source["path"] = validate_source_path(source["path"])
        ref = source["ref"]
        if ref.startswith("-") or not ref:
            raise Error("Invalid source ref")
        matching_refs = [r for r in refs if r in (f"refs/heads/{ref}", f"refs/tags/{ref}")]
        if len(matching_refs) > 1:
            raise Error("Branch/tag name is ambiguous; use a full refs/heads/... or refs/tags/... ref")
        revision = matching_refs[0] if matching_refs else ref
        commit = git(repository, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
        source["fetched_commit"] = commit
        source["skill_commit"] = git(repository, "log", "-1", "--format=%H", commit,
                                     "--", source["path"]).decode().strip()
        listing = git(repository, "ls-tree", "-rz", "--full-tree", commit).split(b"\0")
        destination.mkdir()
        licenses = destination.parent / "license-source"
        licenses.mkdir()
        prefix = "" if source["path"] == "." else source["path"] + "/"
        ancestors = {"."}
        if prefix:
            ancestors.update(p.as_posix() for p in PurePosixPath(source["path"]).parents)
        for entry in listing:
            if not entry:
                continue
            header, raw_name = entry.split(b"\t", 1)
            mode, kind, object_id = header.decode().split()
            name = raw_name.decode()
            selected = name.startswith(prefix)
            parent = PurePosixPath(name).parent.as_posix()
            legal = parent in ancestors and re.match(r"^(LICENSE|LICENCE|COPYING|NOTICE|COPYRIGHT)([._-].*)?$", PurePosixPath(name).name, re.I)
            if not selected and not legal:
                continue
            if kind != "blob" or mode not in ("100644", "100755"):
                raise Error(f"Unsupported symlink or submodule: {name}")
            content = git(repository, "cat-file", "blob", object_id)
            for target in ([destination / name[len(prefix):]] if selected else []) + ([licenses / name] if legal else []):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                target.chmod(0o755 if mode == "100755" else 0o644)
        if not (destination / "SKILL.md").is_file():
            raise Error("Selected directory has no SKILL.md")
        source["original_hash"] = fingerprint(destination)
        source["license_hash"] = fingerprint(licenses)
        return source


def skill_name(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value):
        raise Error("Local name must be 1–63 lowercase letters, digits, or hyphens")
    return value


class Workspace:
    def __init__(self, root):
        self.root = root.resolve()
        self.home = safe_path(self.root / "maintainers-only" / "skill-fetcher")
        self.scratch = safe_path(self.home / ".scratch")
        self.records = safe_path(self.home / "records")
        self.scratch.mkdir(parents=True, exist_ok=True)

    def installed(self, name):
        return safe_path(self.root / "skills" / skill_name(name))

    def record(self, name):
        return safe_path(self.records / skill_name(name))

    def proposal(self, identifier):
        if not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise Error("Expected the proposal ID printed by the command")
        path = safe_path(self.scratch / "proposals" / identifier)
        if not path.is_dir():
            raise Error(f"Unknown proposal: {identifier}")
        return path

    def base(self, name):
        return {"installed": fingerprint(self.installed(name)),
                "record": fingerprint(self.record(name)),
                "readme": fingerprint(safe_path(self.root / "README.md")),
                "license": fingerprint(safe_path(self.root / "LICENSE"))}

    def check_drift(self, name):
        record = self.record(name)
        if not record.is_dir():
            raise Error(f"No tracked import: {name}")
        if fingerprint(self.installed(name)) != fingerprint(record / "accepted"):
            drift = self.scratch / f"{name}-manual.diff"
            drift.write_text(diff(record / "accepted", self.installed(name)))
            raise Error(f"Manual edits detected: {drift}. Use adapt {name} --capture-local, or explicitly restore the accepted copy.")

    def prepare(self, args):
        name = getattr(args, "name", None)
        capture = getattr(args, "capture_local", False)
        if args.command != "import":
            name = skill_name(name)
            if not capture:
                self.check_drift(name)
            if not self.installed(name).is_dir():
                raise Error("Installed skill is missing; restore it before adapting")
            record = self.record(name)
            metadata = read_json(record / "metadata.json")
            source = metadata["source"]
        else:
            source = source_from_url(args.url, args.ref, args.path)
        identifier = uuid.uuid4().hex
        proposal = self.scratch / "proposals" / identifier
        proposal.mkdir(parents=True)
        try:
            if args.command == "adapt":
                copy(record / "original", proposal / "original")
                copy(record / "license-source", proposal / "license-source")
            else:
                source = fetch(source, proposal / "original", args.repository)
            if args.command == "import":
                name = skill_name(name or (PurePosixPath(source["path"]).name if source["path"] != "." else source["repository_url"].rsplit("/", 1)[-1]))
                if self.installed(name).exists() or self.record(name).exists():
                    raise Error("Name already exists; choose --name explicitly")
                instruction = ""
                entry = f"- `{name}`: adapted from [{source['repository_url'].split('github.com/')[1]}]({source['requested_url']})\n"
            else:
                instruction = (record / "adaptation.md").read_text()
                entry = metadata["readme_entry"]
            base = self.base(name)
            changed = args.command == "import" or fingerprint(proposal / "original") != fingerprint(record / "original")
            legal_changed = args.command == "import" or fingerprint(proposal / "license-source") != fingerprint(record / "license-source")
            copy(self.installed(name) if capture else proposal / "original", proposal / "result")
            (proposal / "adaptation.md").write_text(instruction)
            (proposal / "README-entry.md").write_text(entry)
            root_license = safe_path(self.root / "LICENSE")
            (proposal / "ROOT-LICENSE").write_text(root_license.read_text() if root_license.exists() else "")
            review = {"summary": "", "recommendation": "", "license": {"status": "pending", "rationale": ""},
                      "dependencies": {"status": "pending", "rationale": ""}}
            write_json(proposal / "review.json", review)
            data = {"schema": 2, "id": identifier, "name": name, "operation": args.command,
                    "source": source, "base": base, "upstream_changed": changed,
                    "license_changed": legal_changed, "capture_local": capture,
                    "previous_readme_entry": None if args.command == "import" else entry,
                    "choice": "change" if args.command == "adapt" else "pending"}
            write_json(proposal / "proposal.json", data)
            self.report(proposal)
            return {"id": identifier, "directory": str(proposal), "upstream_changed": changed,
                    "license_changed": legal_changed, "next": "Review source licensing/dependencies and choose an adaptation; see SKILL.md"}
        except BaseException:
            remove(proposal)
            raise

    def report(self, proposal):
        data = read_json(proposal / "proposal.json")
        record = self.record(data["name"])
        before = record / "original"
        (proposal / "UPSTREAM.diff").write_text(diff(before, proposal / "original"))
        (proposal / "LICENSE.diff").write_text(diff(record / "license-source", proposal / "license-source"))
        if (proposal / "ROOT-LICENSE").exists():
            (proposal / "ROOT-LICENSE.diff").write_text(diff(self.root / "LICENSE", proposal / "ROOT-LICENSE"))
        (proposal / "ADAPTATION.diff").write_text(diff(proposal / "original", proposal / "result"))
        (proposal / "INSTALLED.diff").write_text(diff(self.installed(data["name"]), proposal / "result"))
        (proposal / "PREVIOUS-ADAPTATION.diff").write_text(diff(before, record / "accepted"))
        review = read_json(proposal / "review.json")
        (proposal / "report.md").write_text(
            f"# {data['operation']}: {data['name']}\n\n"
            f"Source: {data['source']['requested_url']}\n\n"
            f"Fetched commit: `{data['source']['fetched_commit']}`\n\n"
            f"Last skill commit: `{data['source']['skill_commit']}`\n\n"
            f"Upstream changed: {data['upstream_changed']}; ancestor license changed: {data['license_changed']}\n\n"
            f"Choice: {data['choice']}; captured manual edits: {data['capture_local']}\n\n"
            f"## Summary\n\n{review['summary']}\n\n"
            f"## Agent recommendation\n\n{review['recommendation']}\n\n"
            f"## License review\n\n{review['license']['status']}: {review['license']['rationale']}\n\n"
            f"## Dependency review\n\n{review['dependencies']['status']}: {review['dependencies']['rationale']}\n\n"
            "See UPSTREAM.diff, LICENSE.diff (source evidence), ROOT-LICENSE.diff (project notices), "
            "PREVIOUS-ADAPTATION.diff, ADAPTATION.diff, and INSTALLED.diff. "
            "Review README-entry.md, ROOT-LICENSE, and adaptation.md before sealing.\n")

    def choose(self, identifier, choice):
        proposal = self.proposal(identifier)
        data = read_json(proposal / "proposal.json")
        if choice == "reapply" and not (proposal / "adaptation.md").read_text().strip():
            raise Error("No adaptation instruction to reapply; choose change or upstream")
        if choice == "skip":
            data["choice"] = choice
        else:
            remove(proposal / "result")
            copy(proposal / "original", proposal / "result")
            if choice == "upstream":
                (proposal / "adaptation.md").write_text("")
            data["choice"] = choice
        write_json(proposal / "proposal.json", data)
        remove(proposal / "seal.json")
        self.report(proposal)
        return {"id": identifier, "choice": choice, "next": "Edit result and review.json, then seal"}

    def check_base(self, data):
        if data.get("schema") != 2:
            raise Error("Proposal predates root LICENSE tracking. Prepare a fresh proposal; recover still supports old journals.")
        if self.base(data["name"]) != data["base"]:
            raise Error("Stale proposal: installed files, tracking records, README, or root LICENSE changed. Prepare a new proposal.")

    def validate(self, proposal, data):
        self.check_base(data)
        if data["choice"] not in ("upstream", "reapply", "change"):
            raise Error("Select upstream, reapply, or change before sealing")
        source = data["source"]
        if fingerprint(proposal / "original") != source["original_hash"] or fingerprint(proposal / "license-source") != source["license_hash"]:
            raise Error("Original or source license evidence was modified; fetch a fresh proposal")
        files(proposal / "result")
        skill = (proposal / "result" / "SKILL.md").read_text()
        frontmatter = re.match(r"\A---\s*\n(.*?)\n---(?:\n|$)", skill, re.S)
        if not frontmatter or not all(re.search(rf"^{field}:\s*\S", frontmatter[1], re.M) for field in ("name", "description")):
            raise Error("result/SKILL.md needs YAML frontmatter with name and description")
        instruction = (proposal / "adaptation.md").read_text().strip()
        if data["choice"] == "upstream" and instruction:
            raise Error("Accepting upstream must clear adaptation.md")
        if data["choice"] != "upstream" and not instruction:
            raise Error("Record the complete adaptation instruction in adaptation.md")
        review = read_json(proposal / "review.json")
        for section in ("license", "dependencies"):
            if review[section]["status"] != "approved" or not review[section]["rationale"].strip():
                raise Error(f"Agent must approve {section} with a rationale in review.json")
        if not review["summary"].strip() or not review["recommendation"].strip():
            raise Error("Agent summary and recommendation are required")
        root_license = safe_path(proposal / "ROOT-LICENSE")
        if not root_license.is_file() or not root_license.read_text().strip():
            raise Error("ROOT-LICENSE must contain the proposed project license and required upstream notices")
        entry = (proposal / "README-entry.md").read_text().strip()
        if not entry.startswith("- ") or source["repository_url"] not in entry:
            raise Error("README-entry.md must be a bullet crediting the source GitHub URL")
        if "<!-- skill-fetcher:" in entry:
            raise Error("README entry contains reserved markers")
        return review, entry

    def seal_hash(self, proposal):
        return {name: fingerprint(proposal / name) for name in (
            "proposal.json", "original", "license-source", "result", "adaptation.md", "README-entry.md", "ROOT-LICENSE", "review.json")}

    def seal(self, identifier):
        proposal = self.proposal(identifier)
        data = read_json(proposal / "proposal.json")
        self.validate(proposal, data)
        self.report(proposal)
        write_json(proposal / "seal.json", self.seal_hash(proposal))
        return {"id": identifier, "report": str(proposal / "report.md"), "next": "Review sealed files; explicitly run apply ID to accept"}

    def readme(self, name, entry):
        path = safe_path(self.root / "README.md")
        content = path.read_text() if path.exists() else "# Skills\n"
        start, end = f"<!-- skill-fetcher:{name}:start -->", f"<!-- skill-fetcher:{name}:end -->"
        block = f"{start}\n{entry}\n{end}"
        if start in content or end in content:
            if content.count(start) != 1 or content.count(end) != 1 or content.index(start) > content.index(end):
                raise Error("Malformed skill-fetcher README markers")
            content = content[:content.index(start)] + block + content[content.index(end) + len(end):]
        else:
            heading = "## Imported skills"
            if heading in content:
                location = content.index("\n", content.index(heading)) + 1 if "\n" in content[content.index(heading):] else len(content)
                content = content[:location] + "\n" + block + "\n" + content[location:]
            else:
                content = content.rstrip() + f"\n\n{heading}\n\n{block}\n"
        return content

    def pending(self):
        return sorted(self.scratch.glob("transaction-*/journal.json"))

    def apply(self, identifier):
        if self.pending():
            raise Error("An unfinished transaction exists. Run recover before applying anything else.")
        proposal = self.proposal(identifier)
        data = read_json(proposal / "proposal.json")
        review, entry = self.validate(proposal, data)
        if not (proposal / "seal.json").exists() or read_json(proposal / "seal.json") != self.seal_hash(proposal):
            raise Error("Proposal is unsealed or changed after sealing. Review it and seal again.")
        transaction = self.scratch / ("transaction-" + uuid.uuid4().hex)
        transaction.mkdir()
        staged_record = transaction / "new-record"
        staged_record.mkdir()
        for src, dest in (("original", "original"), ("result", "accepted"), ("adaptation.md", "adaptation.md"), ("license-source", "license-source")):
            copy(proposal / src, staged_record / dest)
        write_json(staged_record / "metadata.json", {"schema": 1, "source": data["source"], "readme_entry": entry,
                                                    "review": review, "accepted_proposal": identifier})
        copy(proposal / "result", transaction / "new-skill")
        (transaction / "new-readme").write_text(self.readme(data["name"], entry))
        copy(proposal / "ROOT-LICENSE", transaction / "new-license")
        targets = [(self.installed(data["name"]), "new-skill"), (self.record(data["name"]), "new-record"),
                   (self.root / "README.md", "new-readme"), (self.root / "LICENSE", "new-license")]
        changes = []
        for index, (target, staged) in enumerate(targets):
            backup = f"backup-{index}"
            if target.exists():
                copy(target, transaction / backup)
            changes.append({"target": target.relative_to(self.root).as_posix(), "staged": staged,
                            "backup": backup, "before": fingerprint(target), "after": fingerprint(transaction / staged)})
        journal = {"name": data["name"], "changes": changes, "status": "pending"}
        try:
            self.check_base(data)
        except BaseException:
            remove(transaction)
            raise
        write_json(transaction / "journal.json", journal)
        try:
            for index, change in enumerate(changes):
                target = safe_path(self.root / change["target"])
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    os.replace(target, transaction / f"displaced-{index}")
                os.replace(transaction / change["staged"], target)
            journal["status"] = "committed"
            write_json(transaction / "journal.json", journal)
        except BaseException:
            self.rollback(transaction)
            raise
        remove(transaction)
        return {"id": identifier, "applied": data["name"]}

    def rollback(self, transaction):
        journal = read_json(transaction / "journal.json")
        name = skill_name(journal["name"])
        expected = [f"skills/{name}", f"maintainers-only/skill-fetcher/records/{name}", "README.md"]
        if [c["target"] for c in journal["changes"]] not in (expected, expected + ["LICENSE"]):
            raise Error("Unexpected recovery targets; inspect the journal manually")
        if journal["status"] == "committed":
            remove(transaction)
            return
        # Validate every target before restoring any, preserving edits made after interruption.
        for index, change in enumerate(journal["changes"]):
            target = safe_path(self.root / change["target"])
            current = fingerprint(target)
            if current not in (None, change["before"], change["after"]):
                raise Error(f"Recovery stopped: {target} was edited after interruption. Journal: {transaction}")
            backup = transaction / f"backup-{index}"
            if change["before"] is not None and fingerprint(backup) != change["before"]:
                raise Error(f"Recovery backup is missing or modified: {backup}")
        for index, change in enumerate(journal["changes"]):
            target = self.root / change["target"]
            if fingerprint(target) == change["before"]:
                continue
            remove(target)
            if change["before"] is not None:
                copy(transaction / f"backup-{index}", target)
        remove(transaction)

    def recover(self):
        pending = self.pending()
        for journal in pending:
            self.rollback(journal.parent)
        return {"recovered": len(pending)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3], help="Target repository root")
    commands = parser.add_subparsers(dest="command", required=True)
    imported = commands.add_parser("import", help="Prepare one GitHub skill for review")
    imported.add_argument("url")
    imported.add_argument("--name")
    imported.add_argument("--ref", help="Explicit branch, tag, or commit")
    imported.add_argument("--path", help="Explicit skill directory within the source repo")
    imported.add_argument("--repository", help="Fetch from an existing local mirror instead of GitHub")
    updated = commands.add_parser("update", help="Fetch upstream and prepare an update proposal")
    updated.add_argument("name")
    updated.add_argument("--repository", help="Fetch from an existing local mirror instead of GitHub")
    adapted = commands.add_parser("adapt", help="Prepare a revised adaptation without fetching")
    adapted.add_argument("name")
    adapted.add_argument("--capture-local", action="store_true", help="Propose capturing current manual edits")
    selected = commands.add_parser("choose", help="Choose how to adapt; resets result to upstream except skip")
    selected.add_argument("id")
    selected.add_argument("choice", choices=("reapply", "change", "upstream", "skip"))
    for command, help_text in (("show", "Refresh diffs and display proposal report"),
                               ("seal", "Validate and seal a reviewed proposal"),
                               ("apply", "Explicitly accept a sealed proposal")):
        item = commands.add_parser(command, help=help_text)
        item.add_argument("id")
    commands.add_parser("recover", help="Roll back interrupted application, preserving subsequent edits")
    args = parser.parse_args()
    try:
        workspace = Workspace(args.root)
        with (workspace.scratch / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.command in ("import", "update", "adapt"):
                if workspace.pending():
                    raise Error("Run recover before preparing another proposal")
                result = workspace.prepare(args)
            elif args.command == "choose":
                result = workspace.choose(args.id, args.choice)
            elif args.command == "show":
                proposal = workspace.proposal(args.id)
                workspace.report(proposal)
                print((proposal / "report.md").read_text())
                return
            else:
                method = getattr(workspace, args.command)
                result = method() if args.command == "recover" else method(args.id)
            print(json.dumps(result, indent=2))
    except (Error, OSError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
