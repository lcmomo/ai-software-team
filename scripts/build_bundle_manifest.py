"""Build or check the release manifest without staging or publishing files."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys


ALLOWLIST = "config/bundle-files.json"
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
PORTABLE_NAME = re.compile(r"[A-Za-z0-9._-]+")
DEVICE_NAME = re.compile(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])")
RELEASE_PATH = re.compile(
    r"(?:VERSION|LICENSE|config/(?:defaults|bundle-files)\.json"
    r"|installer/ai-team(?:\.ps1)?"
    r"|installer/ai_team/(?:__init__|__main__|bundle|commands|config|files|knowledge|knowledge_screen|project_files|project_transaction|projects|transaction)\.py"
    r"|scripts/build_bundle_manifest\.py"
    r"|config/schemas/[^/]+\.schema\.json"
    r"|\.codex/agents/[^/]+\.toml"
    r"|\.agents/skills/[^/]+/SKILL\.md"
    r"|(?:workflows|knowledge/shared)/(?:[^/]+/)*[^/]+\.md"
    r"|templates/[^/]+\.(?:md|yaml))"
)
LEGACY_TEMPLATE = "templates/project_agents_snippet.md"


def validate_release_path(relative_path):
    if not isinstance(relative_path, str):
        raise ValueError("release paths must be strings")
    components = relative_path.split("/")
    for component in components:
        if (
            not PORTABLE_NAME.fullmatch(component)
            or component.endswith(".")
            or DEVICE_NAME.fullmatch(component.split(".", 1)[0])
        ):
            raise ValueError(f"invalid release path: {relative_path!r}")
    if relative_path.casefold() == LEGACY_TEMPLATE or not RELEASE_PATH.fullmatch(
        relative_path
    ):
        raise ValueError(f"path outside the release scope: {relative_path!r}")


def checked_stat(path):
    info = path.lstat()
    windows_attributes = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or windows_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"linked release input: {path}")
    return info


def read_release_file(root, relative_path):
    path = root
    components = relative_path.split("/")
    for component in components[:-1]:
        path = path / component
        if not stat.S_ISDIR(checked_stat(path).st_mode):
            raise ValueError(f"release input parent is not a directory: {path}")
    path = path / components[-1]
    info = checked_stat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"release input is not an unlinked regular file: {path}")
    return path.read_bytes()


def build_manifest(root):
    if not stat.S_ISDIR(checked_stat(root).st_mode):
        raise ValueError("release root is not a directory")
    paths = json.loads(read_release_file(root, ALLOWLIST))
    if not isinstance(paths, list) or not paths:
        raise ValueError(f"{ALLOWLIST} must be a nonempty list")

    seen_paths = set()
    spellings = {}
    for relative_path in paths:
        validate_release_path(relative_path)
        if relative_path in seen_paths:
            raise ValueError(f"duplicate release path: {relative_path!r}")
        source = PurePosixPath(relative_path)
        for segment in (source, *source.parents):
            spelling = segment.as_posix()
            if spellings.setdefault(spelling.casefold(), spelling) != spelling:
                raise ValueError(f"case-insensitive release path collision: {relative_path!r}")
        seen_paths.add(relative_path)
    if "VERSION" not in seen_paths:
        raise ValueError("release files must include VERSION")

    version_bytes = read_release_file(root, "VERSION")
    version_lines = version_bytes.decode("utf-8").splitlines()
    if len(version_lines) != 1 or not SEMVER.fullmatch(version_lines[0]):
        raise ValueError("VERSION must contain one SemVer version")

    files = []
    for relative_path in sorted(paths):
        content = version_bytes if relative_path == "VERSION" else read_release_file(
            root, relative_path
        )
        files.append(
            {
                "path": relative_path,
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    return {"schemaVersion": 1, "teamVersion": version_lines[0], "files": files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, metavar="LOCK", help="check a saved manifest")
    args = parser.parse_args()
    root = Path(__file__).absolute().parents[1]
    try:
        manifest = build_manifest(root)
        encoded = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        if args.check is None:
            sys.stdout.buffer.write(encoded)
        elif args.check.read_bytes() != encoded:
            raise ValueError("manifest differs from the current release inputs")
    except (OSError, ValueError) as error:
        print(f"bundle manifest: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
