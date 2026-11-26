import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest

from scripts.build_bundle_manifest import build_manifest, validate_release_path


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts" / "build_bundle_manifest.py"


class SharedSourcesTest(unittest.TestCase):
    def test_role_sources_match_defaults(self):
        defaults = json.loads((ROOT / "config/defaults.json").read_bytes())
        roles = defaults["roles"]
        self.assertEqual(
            {"product_manager", "architect", "developer", "qa_engineer"}, set(roles)
        )
        self.assertEqual(
            set(roles.values()),
            {path.relative_to(ROOT).as_posix() for path in ROOT.glob(".codex/agents/*.toml")},
        )
        for role, source in roles.items():
            with self.subTest(role=role), (ROOT / source).open("rb") as stream:
                config = tomllib.load(stream)
                self.assertEqual(role, config["name"])
                self.assertTrue(config["description"].strip())
                self.assertTrue(config["developer_instructions"].strip())

    def test_skill_sources_and_template_references(self):
        defaults = json.loads((ROOT / "config/defaults.json").read_bytes())
        skills = {
            "requirement-analysis", "architecture-design", "code-development",
            "code-review", "test-acceptance",
        }
        self.assertCountEqual(skills, defaults["skills"])
        self.assertEqual(
            skills, {path.parent.name for path in ROOT.glob(".agents/skills/*/SKILL.md")}
        )
        for skill in skills:
            with self.subTest(skill=skill):
                path = ROOT / ".agents/skills" / skill / "SKILL.md"
                source = path.read_text(encoding="utf-8")
                self.assertEqual(skill, re.search(r"(?m)^name: (.+)$", source)[1])
                for template in re.findall(r"`(templates/[^\n`]+)`", source):
                    self.assertTrue((ROOT / template).is_file(), template)

    def test_bundle_selects_shared_inputs(self):
        manifest = build_manifest(ROOT)
        allowed = json.loads((ROOT / "config/bundle-files.json").read_bytes())
        paths = [entry["path"] for entry in manifest["files"]]
        self.assertEqual(sorted(allowed), paths)
        self.assertEqual(
            (ROOT / "VERSION").read_text(encoding="utf-8").strip(), manifest["teamVersion"]
        )
        paths_that_must_ship = [
            *ROOT.glob(".codex/agents/*.toml"),
            *ROOT.glob(".agents/skills/*/SKILL.md"),
            *ROOT.glob("config/schemas/*.schema.json"),
        ]
        self.assertLessEqual(
            {path.relative_to(ROOT).as_posix() for path in paths_that_must_ship}, set(paths)
        )
        for entry in manifest["files"]:
            content = (ROOT / entry["path"]).read_bytes()
            self.assertEqual(len(content), entry["size"])
            self.assertEqual(hashlib.sha256(content).hexdigest(), entry["sha256"])


class BundleSafetyTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="ai-team-structure-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "config").mkdir()
        (self.root / "VERSION").write_text("1.0.0-alpha.1\n", encoding="utf-8")

    def set_release_files(self, *paths):
        (self.root / "config/bundle-files.json").write_text(
            json.dumps(["VERSION", *paths]), encoding="utf-8"
        )

    def test_refuses_private_and_legacy_paths(self):
        for path in (
            ".codex/auth.json",
            ".codex/config.toml",
            ".codex/sessions/example.jsonl",
            ".ai-team/personal/profile.json",
            "knowledge/personal/profile.md",
            "knowledge/projects/sample-project/README.md",
            "templates/PROJECT_AGENTS_SNIPPET.md",
            "config/bundle.lock.json",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_release_path(path)

    def test_refuses_paths_with_aliases_or_traversal(self):
        for path in (
            "/VERSION",
            "config/schemas/../project.schema.json",
            "workflows/./guide.md",
            "workflows/notes//guide.md",
            r"templates\guide.md",
            "templates/AGENTS.md:stream",
            "templates/NUL.md",
            "templates/lpt2.backup.md",
            "workflows/notes./guide.md",
            "templates/guide.md ",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_release_path(path)

    def test_refuses_duplicate_paths_and_case_collisions(self):
        for paths in (
            ("templates/guide.md", "templates/guide.md"),
            ("templates/guide.md", "templates/Guide.md"),
            ("workflows/review/a.md", "workflows/Review/b.md"),
        ):
            with (
                self.subTest(paths=paths),
                self.assertRaisesRegex(ValueError, "duplicate|collision"),
            ):
                self.set_release_files(*paths)
                build_manifest(self.root)

    def test_refuses_hardlinked_release_file(self):
        self.set_release_files("templates/guide.md")
        (self.root / "templates").mkdir()
        target = self.root / "linked-target.txt"
        target.write_text("synthetic hard link", encoding="utf-8")
        try:
            os.link(target, self.root / "templates/guide.md")
        except OSError as error:
            self.skipTest(f"hard links are unavailable (OS error {error.errno})")
        with self.assertRaisesRegex(ValueError, "unlinked regular file"):
            build_manifest(self.root)

    def test_refuses_linked_parent_directory(self):
        target = self.root / "linked-target"
        target.mkdir()
        self.set_release_files("templates/guide.md")
        try:
            (self.root / "templates").symlink_to(target, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"symbolic links are unavailable (OS error {error.errno})")
        with self.assertRaisesRegex(ValueError, "linked release input"):
            build_manifest(self.root)

    def test_manifest_output_is_deterministic_and_check_detects_drift(self):
        command = [sys.executable, "-B", str(BUILDER)]
        manifest = subprocess.check_output(command, cwd=self.root)
        self.assertEqual(manifest, subprocess.check_output(command, cwd=ROOT))
        self.assertNotIn(b"\r", manifest)

        lockfile = self.root / "bundle.lock.json"
        lockfile.write_bytes(manifest)
        check = [*command, "--check", str(lockfile)]
        subprocess.run(check, check=True, capture_output=True)
        lockfile.write_bytes(b"{}\n")
        result = subprocess.run(check, capture_output=True)
        self.assertEqual(1, result.returncode)
        self.assertIn(b"manifest differs", result.stderr)


if __name__ == "__main__":
    unittest.main()
