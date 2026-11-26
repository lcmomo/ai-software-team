"""Verify local bundle bytes and render Codex-facing assets."""

import json
from pathlib import Path
import re
import tomllib

from scripts.build_bundle_manifest import SEMVER, build_manifest, read_release_file

from . import config, files


ROOT = Path(__file__).resolve().parents[2]
LOCK = "config/bundle.lock.json"


def compare_version(version):
    match = SEMVER.fullmatch(version)
    if match is None:
        raise config.Invalid("Invalid team version.")
    major, minor, patch, prerelease = match.groups()
    rank = tuple((0, int(part)) if part.isdigit() else (1, part)
                 for part in prerelease.split(".")) if prerelease else ()
    return int(major), int(minor), int(patch), prerelease is None, rank


def load_bundle(source):
    root = source.absolute() if source else ROOT
    try:
        files.inspect(root, directory=True)
        manifest = build_manifest(root)
        lock_path = root / LOCK
        if source or files.inspect(lock_path) is not None:
            data = config.decode(read_release_file(root, LOCK), LOCK)
            if (data != manifest or type(data.get("schemaVersion")) is not int
                    or any(type(entry["size"]) is not int for entry in data["files"])):
                raise config.Invalid("Bundle lock does not match the selected release bytes.")
        assets = {}
        for entry in manifest["files"]:
            content = read_release_file(root, entry["path"])
            if files.digest(content) != entry["sha256"]:
                raise config.Invalid("Bundle file changed during verification.")
            assets[entry["path"]] = content
        return manifest["teamVersion"], files.digest(config.encode(manifest)), assets
    except (OSError, ValueError, KeyError, files.Blocked) as error:
        raise config.Invalid("Bundle is missing, altered or contains invalid paths.") from error


def skill_name(content):
    header = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)",
                      content.decode("utf-8"), re.DOTALL)
    if header is None:
        return None
    names = re.findall(r"^name:\s*([^\r\n]+)", header[1], re.MULTILINE)
    return names[0].strip().strip('"\'') if len(names) == 1 else None


def toml_string(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007F")


def render(assets, profile):
    try:
        defaults = config.decode(assets["config/defaults.json"], "defaults.json")
        config.fields(defaults, ("schemaVersion", "engine", "roles", "skills"))
        config.version_one(defaults)
        config.fields(defaults["roles"], config.ROLE_NAMES)
        config.validate_list(defaults["skills"], lambda name: isinstance(name, str))
        if defaults["engine"] != "codex" or sorted(defaults["skills"]) != list(config.SKILL_NAMES):
            raise config.Invalid("Invalid engine or shared Skills in defaults.json.")
        result, baseline = {}, {}
        expected_sources = set()
        applied = []
        for name, source in defaults["roles"].items():
            if not isinstance(source, str) or not source.startswith(".codex/agents/"):
                raise config.Invalid("Role source must be an Agent TOML path.")
            filename = source.removeprefix(".codex/agents/")
            config.require_pattern(config.ROLE_PATH, filename)
            expected_sources.add(source)
            original = assets[source]
            role = tomllib.loads(original.decode("utf-8"))
            config.fields(role, ("name", "description", "developer_instructions"))
            if role["name"] != name or not all(config.nonblank(item) for item in role.values()):
                raise config.Invalid("Agent TOML has an unexpected name or missing instructions.")
            overridden = profile.get("agentOverrides", {}).get(name, {})
            model = overridden.get("model", profile.get("defaultModel"))
            addition = overridden.get("instructionsAppend")
            key = ("codexAgents", filename)
            baseline[key] = original
            if model is not None:
                role["model"] = model
            if addition:
                role["developer_instructions"] += "\n\n" + addition
            if model is not None or addition:
                text = "".join(f"{field} = {toml_string(value)}\n" for field, value in role.items())
                if tomllib.loads(text) != role:
                    raise config.Invalid("Rendered Agent TOML did not round-trip.")
                result[key] = text.encode("utf-8")
                applied.append(name)
            else:
                result[key] = original
        if expected_sources != {path for path in assets if path.startswith(".codex/agents/")}:
            raise config.Invalid("Bundle Agent sources do not match defaults.json.")

        skill_sources = {f".agents/skills/{name}/SKILL.md" for name in config.SKILL_NAMES}
        if skill_sources != {path for path in assets if path.startswith(".agents/skills/")}:
            raise config.Invalid("Bundle Skill sources do not match defaults.json.")
        for name in config.SKILL_NAMES:
            content = assets[f".agents/skills/{name}/SKILL.md"]
            if skill_name(content) != name:
                raise config.Invalid("Skill frontmatter does not match its bundle path.")
            text = content.decode("utf-8")
            for source in set(re.findall(r"`(templates/[^\n`]+)`", text)):
                reference = "references/" + source.removeprefix("templates/")
                if "/" in reference.removeprefix("references/"):
                    raise config.Invalid("Skill template reference is not portable.")
                result["userSkills", f"{name}/{reference}"] = assets[source]
                text = text.replace(f"`{source}`", f"`{reference}`")
            result["userSkills", f"{name}/SKILL.md"] = text.encode("utf-8")
        for path, content in assets.items():
            if config.RUNTIME_PATH.fullmatch(path):
                result["runtime", path] = content
        return result, baseline, sorted(applied)
    except (KeyError, ValueError) as error:
        raise config.Invalid("Invalid shared Agent, Skill or template input.") from error
