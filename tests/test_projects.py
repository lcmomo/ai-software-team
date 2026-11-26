from contextlib import contextmanager, redirect_stdout
from functools import partial
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "installer/ai_team"


class ProjectIntegrationTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix="ai-team-projects-")
        self.addCleanup(workspace.cleanup)
        self.fixture = Path(workspace.name).resolve()
        self.home = self.fixture / "local profile"
        self.home.mkdir()
        self.registry = self.home / ".ai-team/personal/projects.json"
        bin_dir = self.fixture / "bin"
        bin_dir.mkdir()
        if os.name == "nt":
            codex = bin_dir / "codex.cmd"
            codex.write_bytes(b"@echo codex-cli 0.172.0\r\n")
        else:
            codex = bin_dir / "codex"
            codex.write_bytes(b"#!/bin/sh\nprintf 'codex-cli 0.172.0\\n'\n")
            codex.chmod(0o700)
        self.env = os.environ | {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "CODEX_HOME": str(self.home / ".codex"),
            "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        }
        self.env.pop("AI_TEAM_CODEX", None)
        self.invoke("install")

    def invoke(self, *arguments, cwd=None, expected=0):
        result = subprocess.run(
            [sys.executable, "-B", str(ENTRY), *map(str, arguments), "--json"],
            env=self.env,
            cwd=cwd or self.fixture,
            capture_output=True,
        )
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def project(self, relative):
        project = self.fixture / relative
        project.mkdir(parents=True)
        return project

    def registrations(self):
        return json.loads(self.registry.read_bytes())["projects"]

    def settings(self, root):
        return json.loads((root / ".ai-team/project.json").read_bytes())

    def test_register_same_name_projects_and_keep_knowledge_local(self):
        first = self.project("group a/Same name")
        second = self.project("group b/Same name")
        (first / "package.json").write_bytes(b'{"name":"synthetic-first"}\n')
        (second / "go.mod").write_bytes(b"module example.invalid/synthetic-second\n\ngo 1.22\n")
        before = self.registry.read_bytes()
        preview = self.invoke("init", "--project", first, "--dry-run")
        self.assertEqual("preview", preview["status"])
        self.assertFalse((first / ".ai-team").exists())
        self.assertEqual(before, self.registry.read_bytes())

        self.invoke("init", "--project", first)
        self.invoke("init", "--project", second)
        self.assertEqual("unchanged", self.invoke("init", "--project", first)["status"])
        one, two = self.registrations()
        self.assertNotEqual(one["projectId"], two["projectId"])
        self.assertEqual(one["displayName"], two["displayName"])
        self.assertIn("package.json", json.dumps(self.settings(first)["stack"]))
        self.assertIn("go.mod", json.dumps(self.settings(second)["stack"]))

        note = first / ".ai-team/knowledge/fixture.md"
        note.write_bytes(b"project-one-only-synthetic-note\n")
        self.assertTrue((second / ".ai-team/knowledge").is_dir())
        self.assertFalse((second / ".ai-team/knowledge/fixture.md").exists())
        for report in (self.invoke("list"), self.invoke("doctor", "--project", second)):
            self.assertNotIn("project-one-only-synthetic-note", json.dumps(report))
        self.assertEqual(b"project-one-only-synthetic-note\n", note.read_bytes())

    def test_existing_git_rules_can_be_integrated_and_restored(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("Git is unavailable")
        root = self.project("with Git")
        subprocess.run([git, "init", "-q", str(root)], check=True, capture_output=True)
        original = b"# Existing fixture rules\r\n\r\nRetain exact bytes.\r\n"
        root_rules = root / "AGENTS.md"
        root_rules.write_bytes(original)
        nested = root / "component"
        nested.mkdir()
        nested_rules = nested / "AGENTS.md"
        nested_rules.write_bytes(b"# Existing child rules\n")
        self.invoke("init", "--project", root)
        self.assertEqual(original, root_rules.read_bytes())
        self.assertEqual("existing", self.settings(root)["ruleMode"])
        self.invoke("doctor", cwd=nested)

        preview = self.invoke("init", "--project", root, "--integrate-rules")
        self.assertEqual("preview", preview["status"])
        self.assertEqual(original, root_rules.read_bytes())
        self.invoke("init", "--project", root, "--integrate-rules", "--apply", preview["planId"])
        merged = root_rules.read_bytes()
        self.assertTrue(merged.startswith(original))
        self.assertIn(b"ai-team:begin", merged)
        self.assertEqual("integrated", self.settings(root)["ruleMode"])

        removal = self.invoke("remove", "--project", root, "--restore-rules")
        extra = merged + b"\n# Third-party edit.\n"
        root_rules.write_bytes(extra)
        self.invoke("remove", "--project", root, "--restore-rules", "--apply", removal["planId"], expected=3)
        self.assertEqual(extra, root_rules.read_bytes())
        self.assertEqual(1, len(self.registrations()))
        root_rules.write_bytes(merged)
        self.invoke("remove", "--project", root, "--restore-rules", "--apply", removal["planId"])
        self.assertEqual(original, root_rules.read_bytes())
        self.assertEqual(b"# Existing child rules\n", nested_rules.read_bytes())
        self.assertEqual([], self.registrations())
        self.assertTrue((root / ".ai-team/knowledge").is_dir())

    def test_move_an_existing_project_and_unregister_when_offline(self):
        initial = self.project("original")
        self.invoke("init", "--project", initial)
        project_id = self.settings(initial)["projectId"]
        moved = initial.with_name("new location")
        initial.rename(moved)
        self.invoke("init", "--project", moved, expected=3)
        move = self.invoke("init", "--project", moved, "--relocate")
        self.invoke("init", "--project", moved, "--relocate", "--apply", move["planId"])
        self.assertEqual(project_id, self.registrations()[0]["projectId"])
        archived = initial.with_name("offline without deleting")
        moved.rename(archived)
        remove = self.invoke("remove", "--project", moved)
        self.invoke("remove", "--project", moved, "--apply", remove["planId"])
        self.assertEqual([], self.registrations())
        self.assertEqual(project_id, self.settings(archived)["projectId"])

    def test_utf8_stack_paths_round_trip(self):
        root = self.project("Unicode paths")
        evidence = {"plain/vite.config.js", "中文/vite.config.中文", "with spaces/vite.config.with spaces"}
        for relative in evidence:
            marker = root / relative
            marker.parent.mkdir()
            marker.touch()

        self.assertEqual("preview", self.invoke("init", "--project", root, "--dry-run")["status"])
        self.assertFalse((root / ".ai-team").exists())
        self.invoke("init", "--project", root)
        config_file = root / ".ai-team/project.json"
        initial = config_file.read_bytes()
        settings = self.settings(root)
        doctor = self.invoke("doctor", "--project", root)
        self.assertEqual(settings["stack"], doctor["stack"])
        self.assertEqual(evidence, {path for entry in settings["stack"] for path in entry["evidence"]})
        self.assertEqual("unchanged", self.invoke("init", "--project", root)["status"])
        self.assertEqual(initial, config_file.read_bytes())
        self.assertEqual([settings["projectId"]], [entry["projectId"] for entry in self.registrations()])

    @unittest.skipUnless(os.name == "nt", "requires Windows filesystem simulation")
    def test_non_utf8_stack_paths_windows_simulation(self):
        root = self.project("Windows simulated surrogateescape")
        valid = root / "vite.config.js"
        valid.touch()
        invalid = root / "vite.config.\udcff"
        self.assert_non_utf8_stack_path_lifecycle(
            root, invalid.name, partial(self.simulate_non_utf8_name, valid, invalid), self.invoke_in_process,
        )

    @unittest.skipUnless(os.name == "posix" and sys.getfilesystemencoding() == "utf-8",
                         "requires a POSIX filesystem with UTF-8 Python filesystem encoding")
    def test_non_utf8_stack_paths_posix(self):
        root = self.project("POSIX byte path")
        valid = os.fsencode(root / "vite.config.js")
        invalid = os.fsencode(root) + b"/vite.config.\xff"
        with open(valid, "xb"):
            pass

        @contextmanager
        def expose_invalid_name():
            os.rename(valid, invalid)
            try:
                self.assertIn(b"vite.config.\xff", os.listdir(os.fsencode(root)))
                yield
            finally:
                os.rename(invalid, valid)

        self.assert_non_utf8_stack_path_lifecycle(
            root, os.fsdecode(b"vite.config.\xff"), expose_invalid_name, self.invoke,
        )

    @contextmanager
    def simulate_non_utf8_name(self, valid, invalid):
        from installer.ai_team import project_files

        original_iterdir = Path.iterdir
        original_stat = project_files.files.checked_stat

        def iterdir(path):
            for entry in original_iterdir(path):
                yield invalid if entry == valid else entry

        def checked_stat(path):
            return original_stat(valid if path == invalid else path)

        with patch.object(Path, "iterdir", iterdir), patch.object(project_files.files, "checked_stat", checked_stat):
            yield

    def invoke_in_process(self, *arguments, expected=0):
        from installer.ai_team import __main__ as cli

        with io.BytesIO() as buffer, io.TextIOWrapper(buffer, encoding="utf-8", write_through=True) as output:
            with patch.dict(os.environ, self.env, clear=True), redirect_stdout(output):
                result = cli.main([*map(str, arguments), "--json"])
            self.assertEqual(expected, result, buffer.getvalue())
            return json.loads(buffer.getvalue())

    def assert_non_utf8_stack_path_lifecycle(self, root, bad_name, expose_invalid_name, invoke):
        def snapshot(directory):
            return {path.relative_to(directory): path.read_bytes() if path.is_file() else None
                    for path in directory.rglob("*")}

        def assert_blocked():
            for command in (("init", "--dry-run"), ("init",), ("doctor",), ("init",)):
                with self.subTest(command=command):
                    report = invoke(*command, "--project", root, expected=3)
                    self.assertEqual("blocked", report["status"])
                    self.assertEqual([], report["changes"])
                    self.assertIsNone(report["transactionId"])
                    check = next(item for item in report["checks"] if item["id"] == "preflight")
                    self.assertEqual("BLOCKED", check["status"])
                    self.assertIn(ascii(bad_name), check["detail"])
                    self.assertIn("UTF-8", check["detail"])
                    self.assertIn("Rename", check["detail"])
            self.assertEqual("unchanged", invoke("init", "--project", root, "--recover")["status"])

        for initialized in (False, True):
            with self.subTest(initialized=initialized):
                if initialized:
                    self.assertEqual("success", self.invoke("init", "--project", root)["status"])
                before = snapshot(root), snapshot(self.home)
                with expose_invalid_name():
                    assert_blocked()
                self.assertEqual(before, (snapshot(root), snapshot(self.home)))
                if not initialized:
                    self.assertFalse((root / ".ai-team").exists())
                    self.assertFalse((root / "AGENTS.md").exists())

        self.assertEqual("success", self.invoke("doctor", "--project", root)["status"])
        self.assertEqual("unchanged", self.invoke("init", "--project", root)["status"])
        self.assertEqual(before, (snapshot(root), snapshot(self.home)))
        self.assertEqual(1, len(self.registrations()))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    unittest.main()
