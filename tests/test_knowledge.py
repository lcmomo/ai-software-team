import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "installer/ai_team"


class KnowledgeIntegrationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ai-team-knowledge-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "local profile"
        self.home.mkdir()
        self.personal = self.home / ".ai-team/personal"
        self.project_a = self.root / "project A"
        self.project_b = self.root / "project B"
        for project in (self.project_a, self.project_b):
            project.mkdir()
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        if os.name == "nt":
            (bin_dir / "codex.cmd").write_bytes(b"@echo codex-cli 0.172.0\r\n")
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
        for project in (self.project_a, self.project_b):
            self.invoke("init", "--project", project)
        self.original = self.project_a / ".ai-team/tasks/retrospective.md"
        self.original.write_bytes(b"# Source summary\nRaw fixture marker remains in this project.\n")

    def invoke(self, *args, body=None, expected=0):
        result = subprocess.run(
            [sys.executable, "-B", str(ENTRY), *map(str, args), "--json"],
            env=self.env,
            cwd=self.root,
            input=body,
            capture_output=True,
        )
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def know(self, command, *args, **kwargs):
        return self.invoke("knowledge", command, *args, **kwargs)

    def create_draft(self, description, *args, expected=0):
        return self.know(
            "draft", "--project", self.project_a, "--source", "tasks/retrospective.md",
            "--provenance", "A synthetic retrospective", "--scope", "Regression checks",
            "--confidence", "confirmed", "--basis", "fact", *args,
            body=description, expected=expected,
        )

    def route(self, entry, target="personal", audience="self"):
        return ("--project", self.project_a, "--candidate", entry, "--to", target,
                "--audience", audience)

    @staticmethod
    def snapshot(directory):
        if not directory.exists():
            return {}
        return {
            path.relative_to(directory).as_posix(): path.read_bytes() if path.is_file() else None
            for path in directory.rglob("*")
        }

    def test_project_promotions_require_review_and_keep_targets_separate(self):
        body = b"# Regression tip\nExercise the unchanged case before the failure path.\n"
        original = self.original.read_bytes()
        untouched_b = self.snapshot(self.project_b)
        personal_before = self.snapshot(self.personal)
        shared_before = self.snapshot(ROOT / "knowledge/shared")

        draft = self.create_draft(body)
        entry = draft["candidateId"]
        self.assertEqual(personal_before, self.snapshot(self.personal))
        self.assertEqual(untouched_b, self.snapshot(self.project_b))
        own_route = self.route(entry)
        personal = self.know("review", *own_route)
        self.assertEqual(personal_before, self.snapshot(self.personal))
        public_route = self.route(entry, "shared", "public")
        public = self.know("review", *public_route)
        self.assertNotEqual(personal["planId"], public["planId"])
        self.know("promote", *public_route, "--apply", personal["planId"],
                  "--confirm-authority", expected=3)
        self.assertEqual(personal_before, self.snapshot(self.personal))

        self.know("promote", *own_route, "--apply", personal["planId"], "--confirm-authority")
        personal_outputs = self.snapshot(self.personal / "knowledge")
        self.assertTrue(any(data and body in data for data in personal_outputs.values()))
        self.know("promote", *public_route, "--apply", public["planId"], "--confirm-authority")
        self.assertEqual(personal_outputs, self.snapshot(self.personal / "knowledge"))
        shared_candidate = self.snapshot(self.personal / "knowledge-review")
        self.assertTrue(any(data and body in data for data in shared_candidate.values()))
        for data in shared_candidate.values():
            if data:
                self.assertNotIn(b"tasks/retrospective.md", data)
                self.assertNotIn(b"Raw fixture marker", data)
        first_output = self.snapshot(self.personal)
        self.know("promote", *public_route, "--apply", public["planId"], "--confirm-authority")
        self.assertEqual(first_output, self.snapshot(self.personal))
        self.assertEqual(shared_before, self.snapshot(ROOT / "knowledge/shared"))
        self.assertEqual(untouched_b, self.snapshot(self.project_b))
        self.assertEqual(original, self.original.read_bytes())

    def test_screening_reports_categories_without_echoing_fixture_values(self):
        examples = (
            (b"API key: synthetic_test_value", "credential"),
            (b"Contact: person@example.invalid", "personal-data"),
            (b"Patient ID: demo-only", "patient-data"),
            (b'{"role":"assistant","message":"synthetic session"}', "session-data"),
            (b"Fixture path: C:/example/private", "absolute-path"),
            (b"Fixture endpoint: http://[fd00::1]/example", "internal-url"),
        )
        initial = self.snapshot(self.project_a)
        for data, category in examples:
            with self.subTest(category=category):
                report = self.create_draft(data, expected=3)
                self.assertIn(category, report["findings"])
                self.assertNotIn(data.decode("utf-8"), json.dumps(report))
        self.assertEqual(initial, self.snapshot(self.project_a))

    def test_stale_source_and_unapproved_reviews_block_without_promotion(self):
        draft = self.create_draft(b"# A reusable check\nCheck both success and failure.\n")
        route = self.route(draft["candidateId"])
        plan = self.know("review", *route)
        before = self.snapshot(self.personal)
        self.know("promote", *route, "--apply", plan["planId"], expected=2)
        self.original.write_bytes(b"# Fixture changed since review\n")
        self.know("promote", *route, "--apply", plan["planId"], "--confirm-authority", expected=3)
        self.assertEqual(before, self.snapshot(self.personal))


if __name__ == "__main__":
    unittest.main()
