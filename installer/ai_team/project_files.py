"""Resolve project roots and inspect Git, rules, and technology evidence."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

from . import bundle, config, files


RULE = "AGENTS.md"
OVERRIDE = "AGENTS.override.md"
IGNORE = b"/local/\n/project.lock\n"
CONTEXT_DIRS = ("architecture", "requirements", "tasks", "decisions", "test-reports", "knowledge")
SKIP_DIRS = {"node_modules", "vendor", "target", "dist", "build", "out", "__pycache__", "bin", "obj", "venv"}
STACK = {
    "javascript-typescript": (
        "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
        "bun.lock", "bun.lockb", "tsconfig.json", "vite.config.*", "next.config.*",
    ),
    "python": ("pyproject.toml", "requirements.txt", "Pipfile", "poetry.lock", "uv.lock", "setup.py"),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"),
    "go": ("go.mod", "go.sum"),
    "rust": ("Cargo.toml", "Cargo.lock"),
    "dotnet": ("*.csproj", "*.fsproj", "*.vbproj", "*.sln", "*.slnx", "global.json"),
}


def git(root, *args, input_bytes=None):
    executable = shutil.which("git")
    if not executable:
        return None
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        return subprocess.run([executable, "-C", str(root), *args], input=input_bytes,
                              env=env, capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise files.Blocked("Git did not complete the read-only project inspection.") from error


def git_root(root):
    result = git(root, "rev-parse", "--show-toplevel")
    if result is None or result.returncode:
        if any(os.path.lexists(directory / ".git") for directory in (root, *root.parents)):
            raise files.Blocked("Git worktree could not be safely inspected.")
        return None
    return files.canonical_directory(Path(os.fsdecode(result.stdout.rstrip(b"\r\n"))))


def git_common(root):
    result = git(root, "rev-parse", "--git-common-dir")
    if result is None or result.returncode or not result.stdout.strip():
        raise files.Blocked("Git common directory could not be determined.")
    return (root / Path(os.fsdecode(result.stdout.rstrip(b"\r\n")))).resolve(strict=True)


def canonical_path(value):
    path = Path(os.path.abspath(value))
    if os.name == "nt" and path.drive.startswith("\\"):
        raise files.Blocked("Project management requires a local filesystem path.")
    if any(
        any(ord(char) < 32 for char in part)
        or os.name == "nt" and (part.endswith((".", " ")) or any(char in '<>:"|?*' for char in part))
        for part in path.parts[1:]
    ):
        raise config.Invalid("Project path contains an invalid component.")
    return files.canonical_directory(path)


@dataclass(frozen=True)
class Project:
    root: Path
    git_root: Path | None

    @classmethod
    def open(cls, root, paths):
        if files.inspect(root, directory=True) is None:
            raise files.Blocked("The project path does not exist.")
        for reserved in (bundle.ROOT, paths.team, paths.codex, paths.skills):
            if root == reserved or root.is_relative_to(reserved) or reserved.is_relative_to(root):
                raise files.Blocked("This project overlaps the team source or personal installation.")
        repository = git_root(root)
        if repository is not None:
            if repository != root:
                raise files.Blocked("Select the Git worktree root as the project path.")
            team_repository = git_root(bundle.ROOT)
            if team_repository is not None and git_common(root) == git_common(team_repository):
                raise files.Blocked("The team repository and its worktrees cannot be registered.")
        return cls(root, repository)

    @property
    def team(self):
        return self.root / ".ai-team"

    @property
    def local(self):
        return self.team / "local"

    def private(self, installation_id):
        if not config.is_uuid(installation_id):
            raise config.Invalid("Invalid project installation identity.")
        return self.local / installation_id

    def verify_private_boundary(self, installation_id, *, prospective=False):
        for path in (self.team, self.local):
            files.inspect(path, directory=True)
        private = self.private(installation_id)
        files.ensure_private(private)
        for name in ("journal", "backups"):
            files.ensure_private(private / name)
        ignore = files.read(self.team / ".gitignore")
        if ignore is not None:
            patterns = set(ignore.splitlines())
            if not (patterns & {b"/local/", b"local/"} and patterns & {b"/project.lock", b"project.lock"}):
                raise files.Blocked("Project .ai-team/.gitignore is missing private path coverage.")
        if self.git_root is None:
            return ignore
        index = git(self.root, "ls-files", "-z", "--", ":(icase).ai-team")
        if index is None or index.returncode:
            raise files.Blocked("Git index privacy checks are unavailable.")
        for entry in index.stdout.split(b"\0"):
            path = files.folded(os.fsdecode(entry))
            if path in (".ai-team/local", ".ai-team/project.lock") or path.startswith(".ai-team/local/"):
                raise files.Blocked("Git already tracks a project private path.")
        if ignore is None and prospective:
            return None
        if ignore is None:
            raise files.Blocked("Project .ai-team/.gitignore is missing.")
        probes = (".ai-team/project.lock", ".ai-team/local/", ".ai-team/local/pending.json",
                  f".ai-team/local/{installation_id}/state.json")
        result = git(self.root, "check-ignore", "--no-index", "-v", "-z", "--stdin",
                     input_bytes=b"".join(value.encode("ascii") + b"\0" for value in probes))
        if result is None or result.returncode not in (0, 1):
            raise files.Blocked("Git could not verify project private path coverage.")
        fields = result.stdout.rstrip(b"\0").split(b"\0")
        covered = {
            fields[index + 3].decode("ascii")
            for index in range(0, len(fields) - 3, 4)
            if fields[index + 2] and not fields[index + 2].startswith(b"!")
        }
        if not set(probes) <= covered:
            raise files.Blocked("Project .ai-team/.gitignore does not protect private paths.")
        return ignore

    def rules(self):
        return files.read(self.root / RULE), files.read(self.root / OVERRIDE)


def components(root, depth=2):
    yield root, tuple(root.iterdir())

    def walk(entries, remaining):
        for path in sorted(entries):
            if path.name.startswith(".") or path.name.casefold() in SKIP_DIRS:
                continue
            try:
                info = files.checked_stat(path)
            except files.Blocked:
                continue
            if info is None or not stat.S_ISDIR(info.st_mode):
                continue
            if os.path.lexists(path / ".git") or os.path.lexists(path / ".ai-team/project.json"):
                continue
            children = tuple(path.iterdir())
            yield path, children
            if remaining > 1:
                yield from walk(children, remaining - 1)

    if depth:
        yield from walk(root.iterdir(), depth)


def scan(root):
    stack, nested = [], []
    for component, entries in components(root):
        eligible = {}
        for path in entries:
            is_rule = path.name in (RULE, OVERRIDE)
            kinds = [kind for kind, patterns in STACK.items()
                     if any(path.match(pattern) for pattern in patterns)]
            if not is_rule and not kinds:
                continue
            try:
                info = files.checked_stat(path)
            except files.Blocked:
                continue
            if info is None or not stat.S_ISREG(info.st_mode):
                continue
            relative = path.relative_to(root).as_posix()
            try:
                relative.encode("utf-8")
            except UnicodeEncodeError as error:
                raise files.Blocked(
                    f"Project path contains a name that cannot be encoded as UTF-8: {ascii(relative)}. "
                    "Rename the file or directory and retry."
                ) from error
            if is_rule and component != root:
                nested.append(relative)
            for kind in kinds:
                eligible.setdefault(kind, []).append(relative)
        for kind, evidence in sorted(eligible.items()):
            stack.append({"kind": kind, "root": component.relative_to(root).as_posix(),
                          "evidence": sorted(evidence)})
    return stack, sorted(nested)


def legacy_rules(content):
    if not content:
        return None
    title = b"# AI Team Project Guidance"
    if not content.startswith(title) or b"knowledge" not in content:
        return None
    match = re.search(rb"`((?:[A-Za-z]:[\\/]|/)[^`\r\n]*[\\/]AGENTS\.md)`", content)
    if not match:
        return None
    try:
        reference = Path(os.fsdecode(match[1]))
        if reference == bundle.ROOT / RULE:
            return files.inspect(bundle.ROOT / RULE) is not None
    except (OSError, ValueError, files.Blocked):
        pass
    return False
