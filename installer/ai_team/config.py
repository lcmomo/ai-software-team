"""Local v1 configuration and managed path boundaries."""

from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import uuid

from . import files


ROLE_NAMES = ("product_manager", "architect", "developer", "qa_engineer")
SKILL_NAMES = ("architecture-design", "code-development", "code-review",
               "requirement-analysis", "test-acceptance")
SHA = re.compile(r"[0-9a-f]{64}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
PART = r"[A-Za-z0-9_-][A-Za-z0-9_.-]*"
RUNTIME_PATH = re.compile(
    rf"(?:workflows|knowledge/shared)/(?:{PART}/)*{PART}\.md|templates/{PART}\.(?:md|yaml)"
)
ROLE_PATH = re.compile(rf"{PART}\.toml")
SKILL_PATH = re.compile(rf"(?:{'|'.join(SKILL_NAMES)})/(?:SKILL\.md|references/{PART}\.md)")
PRIVATE_TARGETS = {"personal/profile.json", "personal/projects.json", "state/identity.json"}


class Invalid(Exception):
    """A malformed input or configuration."""


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def decode(content, label):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError()
        return result

    def reject(_value):
        raise ValueError()

    try:
        result = json.loads(content.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)
        encode(result)  # Reject isolated Unicode surrogates in JSON escapes.
        return result
    except (TypeError, ValueError) as error:
        raise Invalid(f"Invalid UTF-8 JSON in {label}.") from error


def fields(value, required, allowed=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(allowed):
        raise Invalid("Missing or unexpected configuration fields.")


def version_one(value):
    if type(value.get("schemaVersion")) is not int or value["schemaVersion"] != 1:
        raise Invalid("Only schemaVersion 1 is supported.")


def is_uuid(value):
    try:
        return str(uuid.UUID(value, version=4)) == value
    except (TypeError, ValueError, AttributeError):
        return False


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def require_pattern(pattern, value):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Invalid("Configuration value has an invalid format.")


def profile(content):
    value = decode(content, "profile.json") if content is not None else {"schemaVersion": 1}
    fields(value, ("schemaVersion",), ("defaultModel", "agentOverrides", "enginePreferences",
                                      "technicalPreferences"))
    version_one(value)
    if "defaultModel" in value and not nonblank(value["defaultModel"]):
        raise Invalid("Profile defaultModel must be a nonempty string.")
    overrides = value.get("agentOverrides", {})
    fields(overrides, (), ROLE_NAMES)
    for override in overrides.values():
        fields(override, (), ("model", "instructionsAppend"))
        model = override.get("model")
        if model is not None and not nonblank(model):
            raise Invalid("A role model must be a nonempty string or null.")
        if not isinstance(override.get("instructionsAppend", ""), str):
            raise Invalid("instructionsAppend must be a string.")
    engine = value.get("enginePreferences", {})
    fields(engine, (), ("providerLabel", "mcpServiceLabels"))
    if "providerLabel" in engine:
        require_pattern(LABEL, engine["providerLabel"])
    validate_list(engine.get("mcpServiceLabels", []),
                  lambda item: isinstance(item, str) and LABEL.fullmatch(item))
    if len(set(engine.get("mcpServiceLabels", []))) != len(engine.get("mcpServiceLabels", [])):
        raise Invalid("MCP service labels must be unique.")
    tech = value.get("technicalPreferences", {})
    fields(tech, (), ("stack", "coding"))
    for values in tech.values():
        validate_list(values, nonblank)
    return value


def validate_list(value, predicate):
    if not isinstance(value, list) or not all(predicate(item) for item in value):
        raise Invalid("Invalid configuration list.")


def projects(content):
    if content is None:
        return []
    value = decode(content, "projects.json")
    fields(value, ("schemaVersion", "projects"))
    version_one(value)
    validate_list(value["projects"], lambda item: isinstance(item, dict))
    ids, paths = set(), set()
    for item in value["projects"]:
        fields(item, ("projectId", "root", "displayName", "registeredAt"))
        if not is_uuid(item["projectId"]) or not nonblank(item["displayName"]):
            raise Invalid("Invalid project registry entry.")
        root = item["root"]
        if not isinstance(root, str) or not Path(root).is_absolute() or any(ord(c) < 32 for c in root):
            raise Invalid("Project registry paths must be absolute.")
        when = item["registeredAt"]
        if not isinstance(when, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", when
        ):
            raise Invalid("Invalid project registration time.")
        try:
            datetime.fromisoformat(when)
        except ValueError as error:
            raise Invalid("Invalid project registration time.") from error
        key = files.folded(os.path.normpath(root))
        if key in paths or item["projectId"] in ids:
            raise Invalid("Project registry IDs and roots must be unique.")
        ids.add(item["projectId"])
        paths.add(key)
    return value["projects"]


@dataclass(frozen=True)
class Paths:
    home: Path
    codex: Path

    @classmethod
    def current(cls):
        home = Path.home().resolve(strict=True)
        configured = os.environ.get("CODEX_HOME")
        codex = Path(configured) if configured else home / ".codex"
        if not codex.is_absolute() or ".." in codex.parts:
            raise Invalid("CODEX_HOME must be an absolute path without parent traversal.")
        if os.name == "nt" and (home.drive.startswith("\\") or codex.drive.startswith("\\")):
            raise files.Blocked("Network and device paths cannot be used for installer state.")
        if any(
            any(ord(char) < 32 or char in '<>:"|?*' for char in part) or part.endswith((".", " "))
            or re.fullmatch(r"(?i:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                            part.split(".", 1)[0].rstrip(" "))
            for part in codex.parts[1:]
        ):
            raise Invalid("CODEX_HOME contains an invalid path component.")
        paths = cls(home, files.canonical_directory(codex))
        for target in (paths.team, paths.state, paths.personal, paths.runtime):
            files.ensure_private(target)
        roots = (paths.agents, paths.skills, paths.team)
        for index, root in enumerate(roots):
            for other in roots[index + 1:]:
                if root.is_relative_to(other) or other.is_relative_to(root):
                    raise files.Blocked("Installer storage roots must not overlap.")
        files.inspect(paths.agents, directory=True)
        files.inspect(paths.skills, directory=True)
        return paths

    @property
    def team(self):
        return self.home / ".ai-team"

    @property
    def state(self):
        return self.team / "state"

    @property
    def personal(self):
        return self.team / "personal"

    @property
    def runtime(self):
        return self.team / "runtime"

    @property
    def agents(self):
        return self.codex / "agents"

    @property
    def skills(self):
        return self.home / ".agents" / "skills"

    def roots(self, version):
        return {"codexAgents": str(self.agents), "userSkills": str(self.skills),
                "runtime": str(self.runtime / version)}

    def target(self, root_id, relative, version):
        patterns = {"codexAgents": ROLE_PATH, "userSkills": SKILL_PATH, "runtime": RUNTIME_PATH}
        if root_id == "private" and relative in PRIVATE_TARGETS:
            return self.team / relative
        if root_id == "private" and relative == "state/install.json":
            return self.state / "install.json"
        if root_id not in patterns or not isinstance(relative, str) or not patterns[root_id].fullmatch(relative):
            raise Invalid("Path outside the managed file scope.")
        for part in relative.split("/"):
            if part.endswith(".") or re.fullmatch(
                r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".", 1)[0]
            ):
                raise Invalid("Invalid managed file path.")
        if root_id == "runtime":
            from .bundle import SEMVER

            require_pattern(SEMVER, version)
        return Path(self.roots(version)[root_id]) / relative


def installation(content, paths):
    if content is None:
        return None
    from .bundle import SEMVER

    value = decode(content, "install.json")
    fields(value, ("schemaVersion", "teamVersion", "transactionId", "roots", "files"))
    version_one(value)
    require_pattern(SEMVER, value["teamVersion"])
    if not is_uuid(value["transactionId"]):
        raise Invalid("Invalid installation transaction ID.")
    if value["roots"] != paths.roots(value["teamVersion"]):
        raise files.Blocked("Active installation belongs to different storage roots. Restore its CODEX_HOME before writing.")
    validate_list(value["files"], lambda item: isinstance(item, dict))
    if not value["files"]:
        raise Invalid("Installation manifest must contain managed entries.")
    seen = set()
    for entry in value["files"]:
        required = ("rootId", "path", "sha256", "owner")
        fields(entry, required, ("originalBackupId", "originalSha256"))
        if entry["owner"] == "adopted":
            fields(entry, (*required, "originalBackupId", "originalSha256"))
            if entry["rootId"] != "codexAgents" or not is_uuid(entry["originalBackupId"]):
                raise Invalid("Invalid adoption record.")
            require_pattern(SHA, entry["originalSha256"])
        elif entry["owner"] in ("external", "owned"):
            fields(entry, required)
        else:
            raise Invalid("Unknown installation file ownership.")
        if not isinstance(entry["rootId"], str) or entry["rootId"] not in value["roots"]:
            raise Invalid("Unknown managed file root.")
        require_pattern(SHA, entry["sha256"])
        path = paths.target(entry["rootId"], entry["path"], value["teamVersion"])
        key = files.folded(str(path))
        if key in seen:
            raise Invalid("Duplicate managed file.")
        seen.add(key)
    return value
