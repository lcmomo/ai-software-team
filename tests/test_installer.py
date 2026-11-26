import hashlib
from io import BytesIO
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from zipfile import ZipFile

from scripts.build_bundle_manifest import build_manifest
from scripts.package_release import archive_bytes


ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "installer"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class InstallerIntegrationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ai-team-phase3-")
        self.addCleanup(temporary.cleanup)
        sandbox = Path(temporary.name).resolve()
        self.root = sandbox / "fixture"
        self.root.mkdir()
        self.home = self.root / "profile with space \u5bb6"
        self.home.mkdir()
        self.engine = self.root / "separate Codex"
        self.engine.mkdir()
        self.state = self.home / ".ai-team/state"
        self.profile = self.home / ".ai-team/personal/profile.json"
        self.manifest = self.state / "install.json"
        self.env = os.environ | {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "CODEX_HOME": str(self.engine),
            # Keep host shell startup caches outside the installer snapshot.
            "APPDATA": str(sandbox / "appdata"),
            "LOCALAPPDATA": str(sandbox / "local appdata"),
            "PYTHONUTF8": "1",
        }
        bin_dir = self.root / "synthetic bin"
        bin_dir.mkdir()
        codex = bin_dir / ("codex.cmd" if os.name == "nt" else "codex")
        launcher = b"@echo codex-cli 0.172.0\r\n" if os.name == "nt" else b"#!/bin/sh\necho codex-cli 0.172.0\n"
        codex.write_bytes(launcher)
        codex.chmod(0o700)
        self.env.pop("AI_TEAM_CODEX", None)
        self.env["PATH"] = str(bin_dir) + os.pathsep + self.env.get("PATH", "")
        self.markers = {
            self.engine / "config.toml": "# synthetic provider and MCP settings\n",
            self.engine / "auth.json": '{"test":"synthetic auth marker"}\n',
            self.engine / "sessions/example.jsonl": '{"test":"synthetic session marker"}\n',
        }
        for path, contents in self.markers.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

    def invoke(self, *args, expected=0, entry=None, env=None):
        command = entry or [sys.executable, "-B", str(CORE / "ai_team")]
        result = subprocess.run(
            [*command, *map(str, args), "--json"], env=self.env if env is None else env,
            cwd=self.root, capture_output=True,
        )
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def snapshot(self):
        return {
            path.relative_to(self.root).as_posix(): digest(path.read_bytes()) if path.is_file() else None
            for path in self.root.rglob("*")
        }

    def fake_bundle(self, version, directory, *, replacements=None):
        bundle = self.root / directory
        replacements = replacements or {}
        paths = json.loads((ROOT / "config/bundle-files.json").read_bytes())
        for rel in {*paths, "config/bundle-files.json"}:
            target = bundle / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if rel in replacements:
                target.write_bytes(replacements[rel])
            else:
                shutil.copyfile(ROOT / rel, target)
        (bundle / "VERSION").write_bytes((version + "\n").encode("utf-8"))
        (bundle / "config/bundle.lock.json").write_text(
            json.dumps(build_manifest(bundle), indent=2) + "\n", encoding="utf-8"
        )
        return bundle

    def assert_engine_markers(self):
        for path, contents in self.markers.items():
            self.assertEqual(contents, path.read_text(encoding="utf-8"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux Codex CLI diagnostics")
    def test_codex_diagnostics_enforce_version_and_executable_selection(self):
        chosen = self.root / "explicit codex"
        chosen.write_bytes(
            b"#!/bin/sh\nprintf marker > \"$CODEX_HOME/version-probe-marker\"\n"
            b"echo codex-cli 0.172.0\n"
        )
        chosen.chmod(0o700)
        alias = self.root / "explicit alias"
        alias.symlink_to(chosen)
        env = self.env | {"AI_TEAM_CODEX": str(alias)}
        before = self.snapshot()
        doctor = self.invoke("doctor", env=env)
        diagnostic = next(check for check in doctor["checks"] if check["id"] == "codex")
        self.assertEqual(("PASS", "0.172.0", "AI_TEAM_CODEX", str(chosen)),
                         tuple(diagnostic[key] for key in ("status", "version", "source", "executable")))
        self.assertEqual(("Linux", platform.machine()), (doctor["platform"], doctor["architecture"]))
        self.assertEqual("preview", self.invoke("install", "--dry-run", env=env)["status"])
        self.assertEqual(before, self.snapshot())

        cases = (
            ("missing", None, "", 0o700, {"PATH": ""}),
            ("invalid_path", "relative", "", 0o700, {}),
            ("unavailable", str(self.root / "missing codex"), "", 0o700, {}),
            ("not_executable", str(chosen), "#!/bin/sh\nexit 0\n", 0o600, {}),
            ("version_mismatch", str(chosen), "#!/bin/sh\necho codex-cli 0.171.0\n", 0o700, {}),
            ("invalid_output", str(chosen), "#!/bin/sh\necho bad-version\n", 0o700, {}),
            ("invalid_output", str(chosen), "#!/bin/sh\necho codex-cli synthetic-marker\n", 0o700, {}),
            ("nonzero_exit", str(chosen), "#!/bin/sh\nexit 42\n", 0o700, {}),
            ("launch_failed", str(chosen), "not an executable format\n", 0o700, {}),
            ("unavailable", str(chosen), "#!/no-such-test-interpreter\n", 0o700, {}),
        )
        for reason, selected, script, permissions, overrides in cases:
            with self.subTest(reason=reason, selected=selected):
                chosen.chmod(0o700)
                chosen.write_text(script, encoding="utf-8")
                chosen.chmod(permissions)
                env = self.env | overrides
                if selected is not None:
                    env["AI_TEAM_CODEX"] = selected
                before = self.snapshot()
                doctor = self.invoke("doctor", expected=3, env=env)
                diagnostic = next(check for check in doctor["checks"] if check["id"] == "codex")
                self.assertEqual(("BLOCKED", reason), (diagnostic["status"], diagnostic["reason"]))
                self.invoke("install", "--dry-run", expected=3, env=env)
                self.assertEqual(before, self.snapshot())

    def test_install_and_uninstall_are_idempotent(self):
        before = self.snapshot()
        self.invoke("install", "--dry-run")
        self.assertEqual(before, self.snapshot())
        self.invoke("install")
        installed = json.loads(self.manifest.read_bytes())
        self.assertEqual(4, len(list((self.engine / "agents").glob("*.toml"))))
        self.assertEqual(5, len(list((self.home / ".agents/skills").glob("*/SKILL.md"))))
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), installed["teamVersion"])
        self.assertTrue(self.profile.is_file())
        self.assert_engine_markers()

        steady = self.snapshot()
        self.invoke("install")
        self.invoke("list")
        self.assertEqual(steady, self.snapshot())
        plan = self.invoke("uninstall")["planId"]
        self.assertEqual(steady, self.snapshot())
        self.invoke("uninstall", "--apply", plan)
        self.assertFalse(self.manifest.exists())
        self.assertTrue(self.profile.is_file())
        self.assertFalse(any((self.engine / "agents").glob("*.toml")))
        self.assert_engine_markers()

    def test_existing_matching_file_is_external_and_is_preserved(self):
        existing = self.engine / "agents/architect.toml"
        existing.parent.mkdir()
        original = (ROOT / ".codex/agents/architect.toml").read_bytes()
        existing.write_bytes(original)
        self.invoke("install")
        item = next(
            entry for entry in json.loads(self.manifest.read_bytes())["files"]
            if entry["rootId"] == "codexAgents" and entry["path"] == existing.name
        )
        self.assertEqual("external", item["owner"])
        plan = self.invoke("uninstall")["planId"]
        self.invoke("uninstall", "--apply", plan)
        self.assertEqual(original, existing.read_bytes())

    def test_conflict_and_stale_uninstall_plan_preserve_files(self):
        existing = self.engine / "agents/architect.toml"
        existing.parent.mkdir()
        existing.write_bytes(b'name = "external-test"\n')
        before = self.snapshot()
        self.invoke("install", expected=3)
        self.assertEqual(before, self.snapshot())
        existing.write_bytes((ROOT / ".codex/agents/architect.toml").read_bytes())

        self.invoke("install")
        plan = self.invoke("uninstall")["planId"]
        user_edited = self.engine / "agents/developer.toml"
        user_edited.write_bytes(b"# synthetic user edit\n")
        changed = self.snapshot()
        self.invoke("uninstall", "--apply", plan, expected=3)
        self.assertEqual(changed, self.snapshot())

    def interrupt_after_publish(self, target_name, *args):
        crash_script = """
import os
import sys
from installer.ai_team import files
from installer.ai_team.__main__ import main

publish = files.publish
def interrupted(path, before, after):
    publish(path, before, after)
    if path.name == sys.argv[1]:
        os._exit(88)
files.publish = interrupted
main(sys.argv[2:])
"""
        crash = subprocess.run(
            [sys.executable, "-B", "-c", crash_script, target_name, *map(str, args)],
            env=self.env,
            cwd=ROOT,
            capture_output=True,
        )
        self.assertEqual(88, crash.returncode, crash.stdout + crash.stderr)

    def test_recovery_requires_explicit_write_and_preserves_unrelated_files(self):
        self.interrupt_after_publish("architect.toml", "install")
        self.assertTrue((self.engine / "agents/architect.toml").is_file())
        pending = self.snapshot()
        self.invoke("doctor", expected=5)
        self.invoke("install", "--dry-run", expected=5)
        self.invoke("uninstall", expected=5)
        self.assertEqual(pending, self.snapshot())
        self.invoke("install", "--recover", expected=4)
        self.assertFalse((self.engine / "agents/architect.toml").exists())
        self.assertFalse(self.manifest.exists())
        self.assert_engine_markers()
        self.invoke("install")

    def test_recovery_after_commit_finishes_audit_without_reverting(self):
        self.interrupt_after_publish("install.json", "install")
        committed = self.manifest.read_bytes()
        transaction_id = json.loads(committed)["transactionId"]
        history = self.state / "history" / f"{transaction_id}.json"
        pending = self.state / "transactions/pending.json"
        self.assertFalse(history.exists())
        self.assertTrue(pending.is_file())
        before = self.snapshot()
        self.assertEqual("recovery_required", self.invoke("list", expected=5)["status"])
        self.assertEqual(before, self.snapshot())

        self.assertEqual("success", self.invoke("install", "--recover")["status"])
        self.assertEqual(committed, self.manifest.read_bytes())
        self.assertEqual("committed", json.loads(history.read_bytes())["status"])
        self.assertFalse(pending.exists())
        self.assertEqual("unchanged", self.invoke("install", "--recover")["status"])
        self.assertEqual("success", self.invoke("doctor")["status"])
        self.assert_engine_markers()

    def test_broad_access_to_private_profile_blocks_operations(self):
        self.invoke("install")
        personal = self.profile.parent
        if os.name == "nt":
            icacls = shutil.which("icacls.exe")
            if not icacls:
                self.skipTest("icacls.exe is unavailable")
            grant = subprocess.run(
                [icacls, str(personal), "/grant", "*S-1-1-0:(RX)"], capture_output=True,
            )
            self.assertEqual(0, grant.returncode, grant.stdout + grant.stderr)
        else:
            personal.chmod(0o755)

        before = self.snapshot()
        for args in (("doctor",), ("install", "--dry-run")):
            with self.subTest(args=args):
                report = self.invoke(*args, expected=3)
                self.assertEqual("blocked", report["status"])
                self.assertTrue(any(check["id"] == "preflight" for check in report["checks"]))
        self.assertEqual(before, self.snapshot())

    def test_linked_codex_path_is_blocked_before_writing(self):
        alias = self.root / "linked Codex home"
        if os.name == "nt":
            powershell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
            if not powershell:
                self.skipTest("PowerShell is unavailable to create a Windows junction")
            junction = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command",
                 "$ErrorActionPreference = 'Stop'; "
                 "New-Item -ItemType Junction -Path $env:AI_TEAM_TEST_LINK "
                 "-Target $env:AI_TEAM_TEST_TARGET | Out-Null"],
                env=self.env | {"AI_TEAM_TEST_LINK": str(alias), "AI_TEAM_TEST_TARGET": str(self.engine)},
                capture_output=True,
            )
            if junction.returncode != 0:
                self.skipTest(f"Temporary filesystem could not create a junction: {junction.stderr!r}")
            self.addCleanup(alias.rmdir)
        else:
            alias.symlink_to(self.engine, target_is_directory=True)
            self.addCleanup(alias.unlink)

        self.env["CODEX_HOME"] = str(alias)
        report = self.invoke("install", expected=3)
        self.assertTrue(any("Linked path" in check["detail"] for check in report["checks"]))
        self.assertFalse((self.engine / "agents").exists())
        self.assertFalse((self.home / ".ai-team").exists())
        self.assert_engine_markers()

    def test_legacy_agents_are_restored_on_uninstall_after_explicit_adoption(self):
        legacy = self.engine / "agents/architect.toml"
        legacy.parent.mkdir()
        original = (ROOT / ".codex/agents/architect.toml").read_bytes()
        legacy.write_bytes(original)
        self.invoke("install")
        personal = b'{"schemaVersion":1,"agentOverrides":{"architect":{"model":"fixture-override"}}}\n'
        self.profile.write_bytes(personal)
        self.invoke("update", expected=3)
        before = self.snapshot()
        plan = self.invoke("install", "--adopt-legacy")
        self.assertEqual("preview", plan["status"])
        self.assertEqual(before, self.snapshot())

        self.invoke("install", "--adopt-legacy", "--apply", plan["planId"])
        role = tomllib.loads(legacy.read_text(encoding="utf-8"))
        self.assertEqual("architect", role["name"])
        self.assertEqual("fixture-override", role["model"])
        uninstall = self.invoke("uninstall")
        self.invoke("uninstall", "--apply", uninstall["planId"])
        self.assertEqual(original, legacy.read_bytes())
        self.assertEqual(personal, self.profile.read_bytes())
        self.assert_engine_markers()

    def test_shell_entrypoint_preserves_legacy_sample_project_on_migration(self):
        self.env["AI_TEAM_PYTHON"] = sys.executable
        entry_env = self.env
        if os.name == "nt":
            shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
            if not shell:
                self.skipTest("PowerShell is unavailable")
            # PowerShell's startup profiler uses USERPROFILE before running any script.
            shell_home = self.root.parent / "shell-profile"
            shell_home.mkdir()
            launcher = self.root.parent / "fixture-entry.ps1"
            launcher.write_text(
                '$env:USERPROFILE = $env:AI_TEAM_FIXTURE_PROFILE\n'
                '& $env:AI_TEAM_FIXTURE_ENTRY @args\n'
                'exit $LASTEXITCODE\n',
                encoding="utf-8",
            )
            entry_env = self.env | {
                "USERPROFILE": str(shell_home),
                "AI_TEAM_FIXTURE_PROFILE": str(self.home),
                "AI_TEAM_FIXTURE_ENTRY": str(CORE / "ai-team.ps1"),
                "POWERSHELL_TELEMETRY_OPTOUT": "1",
            }
            entry = [shell, "-NoProfile", "-NonInteractive", "-File", str(launcher)]
        else:
            shell = shutil.which("sh")
            if not shell:
                self.skipTest("POSIX Shell is unavailable")
            entry = [shell, str(CORE / "ai-team")]

        project = self.root / "sample-project"
        root_rules = project / "AGENTS.md"
        legacy_reference = self.root / "retired team checkout" / "AGENTS.md"
        old_rules = (
            f"# AI Team Project Guidance\r\n\r\nTeam rules: `{legacy_reference}`.\r\n"
            "Use the synthetic project knowledge.\r\n"
        ).encode("utf-8")
        nested_rules = b"# Synthetic nested rules\r\n"
        personal_note = self.profile.parent / "knowledge/personal-note.md"
        project_note = project / ".ai-team/knowledge/project-note.md"
        unrelated = self.root / "other-project/AGENTS.md"
        originals = {
            root_rules: old_rules,
            project / "frontend/AGENTS.md": nested_rules,
            project / "frontend/package.json": b'{"name":"synthetic-frontend"}\n',
            project / "backend/pyproject.toml": b'[project]\nname = "synthetic-backend"\n',
            project_note: b"Project-only synthetic note\n",
            unrelated: b"# Unrelated synthetic project\n",
        }
        for path, content in originals.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        # Existing Agents are preserved when they match the selected bundle byte for byte.
        defaults = json.loads((ROOT / "config/defaults.json").read_bytes())
        role_sources = {
            source: (f'name = "{role}"\ndescription = "Synthetic role"\n'
                     'developer_instructions = "Synthetic instructions"\n').encode("utf-8")
            for role, source in defaults["roles"].items()
        }
        agents = self.engine / "agents"
        agents.mkdir()
        old_agents = {agents / Path(source).name: content for source, content in role_sources.items()}
        for path, content in old_agents.items():
            path.write_bytes(content)
        self.assertEqual(4, len(old_agents))
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        bundle = self.fake_bundle(version, "synthetic bundle", replacements=role_sources)

        def invoke(*args, **kwargs):
            return self.invoke(*args, entry=entry, env=entry_env, **kwargs)

        invoke("install", "--from", bundle)
        originals[personal_note] = b"Personal-only synthetic note\n"
        personal_note.write_bytes(originals[personal_note])
        manifest = json.loads(self.manifest.read_bytes())
        self.assertEqual(
            {path.name: "external" for path in old_agents},
            {file["path"]: file["owner"] for file in manifest["files"] if file["rootId"] == "codexAgents"},
        )
        registry = self.profile.parent / "projects.json"
        before_registry = registry.read_bytes()
        project_config = project / ".ai-team/project.json"
        init = ("init", "--project", project)
        before_preview = self.snapshot()
        self.assertEqual("preview", invoke(*init, "--dry-run")["status"])
        self.assertEqual(before_preview, self.snapshot())

        self.interrupt_after_publish(project_config.name, *init)
        self.assertTrue(project_config.is_file())
        pending = self.snapshot()
        invoke(*init, expected=5)
        self.assertEqual(pending, self.snapshot())
        self.assertEqual("restored", invoke(*init, "--recover", expected=4)["status"])
        self.assertFalse(project_config.exists())
        self.assertEqual(before_registry, registry.read_bytes())
        self.assertEqual(originals, {path: path.read_bytes() for path in originals})

        migrated = invoke(*init)
        self.assertEqual("sample-project", json.loads(project_config.read_bytes())["displayName"])
        proposal = (project / migrated["ruleProposal"]).read_bytes()
        self.assertIn(b"ai-team:begin", proposal)
        self.assertIn(b".ai-team/knowledge", proposal)
        report = invoke("doctor", "--project", project, expected=3)
        self.assertEqual("existing", report["ruleMode"])
        checks = {check["id"]: check["status"] for check in report["checks"]}
        self.assertEqual("BLOCKED", checks["legacyRules"])
        self.assertEqual("PASS", checks["projectRules"])
        self.assertIn("frontend/AGENTS.md", report["nestedRules"])
        self.assertIn("package.json", json.dumps(report["stack"]))
        self.assertIn("pyproject.toml", json.dumps(report["stack"]))
        self.assertEqual(originals, {path: path.read_bytes() for path in originals})
        self.assertEqual(old_agents, {path: path.read_bytes() for path in agents.glob("*.toml")})
        self.assertTrue((project / ".ai-team/knowledge").is_dir())
        self.assertFalse((project_note.parent / personal_note.name).exists())
        self.assertFalse((personal_note.parent / project_note.name).exists())
        self.assertEqual([unrelated], list(unrelated.parent.iterdir()))
        self.assert_engine_markers()

        steady = self.snapshot()
        self.assertEqual("unchanged", invoke(*init)["status"])
        self.assertEqual(steady, self.snapshot())

    def test_explicit_package_integrity_and_version_rollback(self):
        self.invoke("install")
        original_version = json.loads(self.manifest.read_bytes())["teamVersion"]
        next_version = f"{int(original_version.split('.', 1)[0]) + 1}.0.0"
        bundle = self.fake_bundle(next_version, "update package")
        update = self.invoke("update", "--from", str(bundle))
        if update.get("planId") and update.get("transactionId") is None:
            self.invoke("update", "--from", str(bundle), "--apply", update["planId"])
        self.assertEqual(next_version, json.loads(self.manifest.read_bytes())["teamVersion"])
        personal = b'{"schemaVersion":1,"defaultModel":"synthetic-preference"}\n'
        self.profile.write_bytes(personal)
        self.invoke("update", "--from", str(bundle / "config"), expected=2)
        restored_by_user = self.home / f".ai-team/runtime/{original_version}/workflows/README.md"
        restored_by_user.write_bytes((ROOT / "workflows/README.md").read_bytes())
        with_external_file = self.snapshot()
        self.invoke("update", "--rollback", expected=3)
        self.assertEqual(with_external_file, self.snapshot())
        restored_by_user.unlink()

        plan = self.invoke("update", "--rollback")["planId"]
        self.invoke("update", "--rollback", "--apply", plan)
        self.assertEqual(original_version, json.loads(self.manifest.read_bytes())["teamVersion"])
        self.assertEqual(personal, self.profile.read_bytes())
        self.assert_engine_markers()

        (bundle / "workflows/README.md").write_bytes(b"tampered fixture\n")
        before = self.snapshot()
        self.invoke("update", "--from", str(bundle), expected=2)
        self.assertEqual(before, self.snapshot())

    def test_public_install_initializes_an_isolated_sample_project(self):
        self.invoke("install")
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        runtime = self.home / ".ai-team/runtime" / version
        self.assertTrue((runtime / "knowledge/shared/README.md").is_file())
        self.assertTrue((runtime / "templates/PROJECT_AGENTS.md").is_file())
        self.assertTrue((self.home / ".agents/skills/code-development/SKILL.md").is_file())
        self.assertTrue((self.engine / "agents/architect.toml").is_file())

        project = self.root / "sample-project"
        project.mkdir()
        personal_before = self.profile.read_bytes()
        result = self.invoke("init", "--project", project)
        state = project / ".ai-team"
        identity = json.loads((state / "project.json").read_bytes())
        self.assertEqual("sample-project", identity["displayName"])
        self.assertEqual("generated", identity["ruleMode"])
        self.assertEqual(result["projectId"], identity["projectId"])
        self.assertEqual(version, identity["teamVersion"])
        for directory in ("architecture", "requirements", "tasks", "decisions", "test-reports", "knowledge"):
            with self.subTest(directory=directory):
                self.assertTrue((state / directory).is_dir())
        rules = (project / "AGENTS.md").read_bytes()
        self.assertIn(b"sample-project", rules.splitlines()[0])
        self.assertIn(b"ai-team:begin", rules)
        self.assertIn(b".ai-team/knowledge", rules)
        self.assertFalse((state / "personal").exists())
        self.assertEqual(personal_before, self.profile.read_bytes())
        self.assert_engine_markers()
        report = self.invoke("doctor", "--project", project)
        checks = {check["id"]: check["status"] for check in report["checks"]}
        self.assertEqual("PASS", checks["projectRules"])
        self.assertEqual("PASS", checks["projectPrivacy"])

    def test_public_package_omits_private_files_and_diagnoses_missing_license(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        bundle = self.fake_bundle(version, "sample release source")
        excluded = (
            ".local/synthetic-log.md",
            ".ai-team/personal/profile.json",
            ".codex/config.toml",
            "knowledge/personal/synthetic-note.md",
            "knowledge/projects/sample-project/synthetic-note.md",
            "templates/unlisted-sample.md",
        )
        for path in excluded:
            extra = bundle / path
            extra.parent.mkdir(parents=True, exist_ok=True)
            extra.write_bytes(b"Synthetic content outside the public bundle\n")

        manifest = build_manifest(bundle)
        public = {file["path"] for file in manifest["files"]}
        self.assertTrue(public.isdisjoint(excluded))
        self.assertIn("LICENSE", public)
        with ZipFile(BytesIO(archive_bytes(bundle, manifest))) as archive:
            self.assertCountEqual(public | {"config/bundle.lock.json"}, archive.namelist())
            self.assertEqual((ROOT / "LICENSE").read_bytes(), archive.read("LICENSE"))

        (bundle / "LICENSE").rename(self.root / "original-license-copy")
        before = self.snapshot()
        builder = subprocess.run(
            [sys.executable, "-B", str(bundle / "scripts/build_bundle_manifest.py")],
            cwd=bundle,
            env=self.env,
            capture_output=True,
        )
        self.assertEqual(1, builder.returncode, builder.stdout + builder.stderr)
        self.assertIn(b"bundle manifest:", builder.stderr)
        self.assertIn(b"LICENSE", builder.stderr)
        report = self.invoke("install", "--from", bundle, "--dry-run", expected=2)
        self.assertEqual("invalid", report["status"])
        self.assertEqual([{
            "id": "configuration", "status": "FAIL",
            "detail": "Bundle is missing, altered or contains invalid paths.",
        }], report["checks"])
        self.assertEqual(before, self.snapshot())


def test_public_manifest_rejects_project_local_knowledge(tmp_path):
    project = tmp_path / "sample-project"
    private_note = "knowledge/projects/sample-project/synthetic-note.md"
    note = project / private_note
    note.parent.mkdir(parents=True)
    note.write_text("Synthetic project knowledge\n", encoding="utf-8")
    (project / "VERSION").write_text("1.0.0\n", encoding="utf-8")
    (project / "config").mkdir()
    (project / "config/bundle-files.json").write_text(
        json.dumps(["VERSION", private_note]), encoding="utf-8"
    )

    with unittest.TestCase().assertRaisesRegex(ValueError, "outside the release scope"):
        build_manifest(project)


if __name__ == "__main__":
    unittest.main()
