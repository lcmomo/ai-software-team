"""Read-only diagnostics and deterministic planning for local mutations."""

from dataclasses import dataclass
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import tomllib
import uuid

from . import bundle, config, files, transaction


@dataclass
class Plan:
    operation: str
    raw: bytes | None
    desired: dict | None
    steps: list
    before_bundle: str | None
    after_bundle: str | None
    adoptions: dict
    profile_hash: str | None
    overrides: list

    def changes(self):
        changes = [{
            **step.record(),
            "action": "create" if step.before is None else "remove" if step.after is None else "replace",
        } for step in self.steps]
        changes.extend({"root": root, "path": path, "version": "", "action": "adopt"}
                       for root, path in sorted(self.adoptions))
        return changes

    def identifier(self, paths):
        return files.digest(config.encode({
            "operation": self.operation,
            "before": files.digest(self.raw),
            "after": self.desired,
            "bundle": self.after_bundle,
            "paths": paths.roots("bound"),
            "profile": self.profile_hash,
            "changes": self.changes(),
        }))

    def needs_approval(self):
        return (self.operation in ("uninstall", "rollback") or bool(self.adoptions)
                or any(step.after is None or self.restores_adoption(step) for step in self.steps))

    def restores_adoption(self, step):
        # A disappearing adopted Agent is a restore even when it replaces rather than removes.
        return step.root == "codexAgents" and step.before is not None and not any(
            entry["rootId"] == step.root and entry["path"] == step.relative
            for entry in (self.desired or {}).get("files", [])
        )


def identity(paths):
    content = files.read(paths.state / "identity.json")
    if content is not None:
        value = config.decode(content, "identity.json")
        config.fields(value, ("schemaVersion", "installationId"))
        config.version_one(value)
        if not config.is_uuid(value["installationId"]):
            raise config.Invalid("Invalid local installation identity.")
    return content


def active(paths):
    content = files.read(paths.state / "install.json")
    manifest = config.installation(content, paths)
    return content, manifest


def asset_entries(manifest):
    if manifest is None:
        return {}
    return {
        step_key(entry, manifest["teamVersion"]): entry
        for entry in manifest["files"]
    }


def step_key(entry, version):
    root = entry["rootId"]
    return root, entry["path"], version if root == "runtime" else ""


def observed(paths, key):
    return files.read(paths.target(*key))


def check_managed(paths, entries):
    current = {}
    for key, entry in entries.items():
        current[key] = observed(paths, key)
        if files.digest(current[key]) != entry["sha256"]:
            raise files.Blocked(f"Managed file is missing or has changed: {paths.target(*key)}")
        if entry["owner"] == "adopted":
            transaction.blob(paths, entry["originalSha256"])
    return current


def check_duplicate_names(paths, baseline):
    if files.inspect(paths.agents, directory=True):
        expected = {name for _, name in baseline}
        for item in paths.agents.iterdir():
            if item.suffix.lower() != ".toml" or item.name in expected:
                continue
            content = files.read(item)
            try:
                if tomllib.loads(content.decode("utf-8")).get("name") in config.ROLE_NAMES:
                    raise files.Blocked(f"Agent role also appears in {item}")
            except (tomllib.TOMLDecodeError, UnicodeDecodeError):
                continue
    for root in (paths.skills, paths.codex / "skills"):
        if files.inspect(root, directory=True) is None:
            continue
        for item in root.iterdir():
            if item.name.startswith(".") or root == paths.skills and item.name in config.SKILL_NAMES:
                continue
            info = files.checked_stat(item)
            if info is None or not item.is_dir():
                continue
            content = files.read(item / "SKILL.md")
            if content is not None:
                try:
                    name = bundle.skill_name(content)
                except UnicodeDecodeError:
                    continue
                if name in config.SKILL_NAMES:
                    raise files.Blocked(f"Skill name also appears in {item}")


SUPPORTED_LINUX_CODEX = "0.172.0"


def codex_check():
    explicit = os.environ.get("AI_TEAM_CODEX")
    source = "AI_TEAM_CODEX" if explicit is not None else "PATH"
    diagnostic = {"id": "codex", "status": "BLOCKED", "source": source}

    def blocked(reason, detail):
        return {**diagnostic, "reason": reason, "detail": detail}

    if explicit is not None and not Path(explicit).is_absolute():
        return blocked("invalid_path", "AI_TEAM_CODEX must be an absolute executable path.")
    executable = explicit if explicit is not None else shutil.which("codex")
    if not executable:
        return blocked("missing", "Codex executable was not found on PATH.")
    try:
        path = Path(executable).resolve(strict=True)
        if not path.is_file() or not os.access(path, os.X_OK):
            return blocked("not_executable", "The selected Codex path is not an executable file.")
    except (OSError, RuntimeError, ValueError):
        return blocked("unavailable", "The selected Codex executable could not be resolved.")

    diagnostic["executable"] = str(path)
    try:
        # Codex can create startup cache directories even for --version.
        with tempfile.TemporaryDirectory(prefix="ai-team-codex-version-") as temporary:
            probe_env = {
                key: os.environ[key]
                for key in ("PATH", "PATHEXT", "SystemRoot", "SYSTEMROOT", "WINDIR", "COMSPEC", "LANG", "LC_ALL")
                if key in os.environ
            }
            probe_env.update(dict.fromkeys(
                ("HOME", "USERPROFILE", "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                 "XDG_CACHE_HOME", "TMPDIR", "TMP", "TEMP"), temporary,
            ))
            result = subprocess.run(
                [str(path), "--version"], cwd=temporary, env=probe_env,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False,
            )
    except subprocess.TimeoutExpired:
        return blocked("timeout", "Codex CLI --version timed out after 10 seconds.")
    except FileNotFoundError:
        return blocked("unavailable", "Codex CLI or a required interpreter was unavailable at launch.")
    except OSError:
        return blocked("launch_failed", "Codex CLI could not be executed.")
    if result.returncode != 0:
        return blocked("nonzero_exit", f"Codex CLI --version exited with code {result.returncode}.")
    match = re.fullmatch(rb"codex(?:-cli)? ([0-9A-Za-z.+-]{1,80})\s*", result.stdout)
    if not match:
        return blocked("invalid_output", "Codex CLI returned an unrecognized version response.")
    version = match[1].decode("ascii")
    if not bundle.SEMVER.fullmatch(version):
        return blocked("invalid_output", "Codex CLI returned an unrecognized version response.")
    diagnostic["version"] = version
    if platform.system() == "Linux" and version != SUPPORTED_LINUX_CODEX:
        return blocked("version_mismatch", f"Expected Codex CLI {SUPPORTED_LINUX_CODEX} on Linux. Found {version}.")
    return {**diagnostic, "status": "PASS", "detail": f"Codex CLI {version}."}


def build_plan(args, paths):
    raw, manifest = active(paths)
    if args.command != "install" and manifest is None:
        if args.command == "uninstall":
            return None
        raise files.Blocked("No active installation. Run install first.")
    old_entries = asset_entries(manifest)
    current = check_managed(paths, old_entries)
    old_record = transaction.active_history(paths, manifest, raw)
    before_bundle = old_record["afterBundle"] if old_record else None

    if args.command == "uninstall":
        steps = []
        for key, entry in old_entries.items():
            if entry["owner"] == "external":
                continue
            restore = transaction.blob(paths, entry.get("originalSha256"))
            if current[key] != restore:
                steps.append(transaction.Step(*key, current[key], restore))
        return Plan("uninstall", raw, None, steps, before_bundle, None, {}, None, [])

    if getattr(args, "rollback", False):
        return rollback_plan(paths, raw, old_record, old_entries, current, before_bundle)

    if manifest is None:
        codex = codex_check()
        if codex["status"] != "PASS":
            raise files.Blocked(codex["detail"] + " Run doctor for details.")
    version, after_bundle, assets = bundle.load_bundle(args.source)
    if manifest:
        old_version = manifest["teamVersion"]
        if args.command == "install" and old_version != version:
            raise files.Blocked("A different version is active. Run update.")
        if bundle.compare_version(version) < bundle.compare_version(old_version):
            raise files.Blocked("Update cannot downgrade an active installation. Use update --rollback.")
        if version == old_version and before_bundle != after_bundle:
            raise files.Blocked("The active version has different public bytes. Use a new version.")

    personal_raw = files.read(paths.personal / "profile.json")
    personal = config.profile(personal_raw)
    projects_raw = files.read(paths.personal / "projects.json")
    config.projects(projects_raw)
    identity_raw = identity(paths)
    if manifest is not None and identity_raw is None:
        raise files.Blocked("The active installation is missing its local identity.")
    files.inspect(paths.personal / "knowledge", directory=True)
    expected, baseline, overrides = bundle.render(assets, personal)
    check_duplicate_names(paths, baseline)

    steps, entries, adoptions = [], [], {}
    for (root, path), after in sorted(expected.items()):
        key = root, path, version if root == "runtime" else ""
        before = current.get(key) if key in current else observed(paths, key)
        previous = old_entries.get(key)
        original = baseline.get((root, path))
        may_adopt = (getattr(args, "adopt_legacy", False) and original is not None
                     and original == before and (previous is None or previous["owner"] == "external"))
        entry = {
            "rootId": root, "path": path, "sha256": files.digest(after),
            "owner": previous["owner"] if previous else "owned" if before is None else "external",
        }
        if may_adopt:
            entry["owner"] = "adopted"
            entry["originalSha256"] = files.digest(original)
            adoptions[root, path] = original
        elif previous and previous["owner"] == "adopted":
            entry.update(originalSha256=previous["originalSha256"],
                         originalBackupId=previous["originalBackupId"])
        elif entry["owner"] == "external" and before != after:
            raise files.Blocked(f"Existing external file would be overwritten: {paths.target(*key)}")
        entries.append(entry)
        if before != after:
            steps.append(transaction.Step(*key, before, after))

    target_keys = {step_key(entry, version) for entry in entries}
    for key in sorted(old_entries.keys() - target_keys):
        entry = old_entries[key]
        if entry["owner"] == "external":
            continue
        restore = transaction.blob(paths, entry.get("originalSha256"))
        if restore != current[key]:
            steps.append(transaction.Step(*key, current[key], restore))

    for relative, before, initial in (
        ("personal/profile.json", personal_raw, {"schemaVersion": 1}),
        ("personal/projects.json", projects_raw, {"schemaVersion": 1, "projects": []}),
        ("state/identity.json", identity_raw, {"schemaVersion": 1, "installationId": None}),
    ):
        if before is None:
            steps.append(transaction.Step("private", relative, "", None, config.encode(initial)))

    desired = {"schemaVersion": 1, "teamVersion": version, "roots": paths.roots(version), "files": entries}
    if not steps and manifest and desired == without_transaction(manifest):
        return None

    return Plan(args.command, raw, desired, steps, before_bundle, after_bundle,
                adoptions, files.digest(personal_raw), overrides)


def without_transaction(manifest):
    return {key: value for key, value in manifest.items() if key != "transactionId"}


def rollback_plan(paths, raw, record, current_entries, current, before_bundle):
    old_steps = transaction.read_steps(paths, record)
    previous = config.installation(old_steps[-1].before, paths)
    if previous is None:
        raise files.Blocked("There is no previous successful deployment to restore.")
    transaction.active_history(paths, previous, old_steps[-1].before)
    previous_entries = asset_entries(previous)
    previous_changes = {(step.root, step.relative, step.version): step for step in old_steps}
    steps = []
    for key in sorted(current_entries.keys() | previous_entries.keys()):
        entry = previous_entries.get(key)
        before = current.get(key) if key in current else observed(paths, key)
        original_step = previous_changes.get(key)
        after = original_step.before if original_step else before
        if entry and files.digest(after) != entry["sha256"]:
            raise transaction.RecoveryRequired("Previous deployment backup is inconsistent.")
        if key not in current and original_step and before != original_step.after:
            raise files.Blocked(f"Rollback would overwrite an external file: {paths.target(*key)}")
        if current_entries.get(key, {}).get("owner") == "external" and before != after:
            raise files.Blocked(f"Rollback would overwrite an external file: {paths.target(*key)}")
        if before != after:
            steps.append(transaction.Step(*key, before, after))
    return Plan("rollback", raw, without_transaction(previous), steps, before_bundle,
                record["beforeBundle"], {}, None, [])


def apply_plan(paths, plan, plan_id):
    adoption_id = str(uuid.uuid4()) if plan.adoptions else None
    if plan.adoptions:
        files.ensure_private(paths.state / "backups")
        for entry in plan.desired["files"]:
            key = entry["rootId"], entry["path"]
            if key in plan.adoptions:
                entry["originalBackupId"] = adoption_id
                transaction.save_blob(paths, plan.adoptions[key])
    steps = []
    for step in plan.steps:
        if step.relative == "state/identity.json":
            value = {"schemaVersion": 1, "installationId": str(uuid.uuid4())}
            step = transaction.Step(step.root, step.relative, step.version, None, config.encode(value))
        steps.append(step)
    if plan.desired:
        files.mkdirs(paths.personal / "knowledge")
        files.ensure_private(paths.personal / "knowledge")
    return transaction.execute(paths, plan.operation, plan_id, plan.raw, plan.desired, steps,
                               plan.before_bundle, plan.after_bundle, adoption_id)


def check(check_id, status, detail):
    return {"id": check_id, "status": status, "detail": detail}


def inspect_install(args, paths, report):
    report["platform"] = platform.system()
    report["architecture"] = platform.machine()
    raw, manifest = active(paths)
    entries = asset_entries(manifest)
    pending = files.read(transaction.pending_path(paths)) is not None
    report["activeVersion"] = manifest["teamVersion"] if manifest else None
    report["assets"] = [{
        "root": key[0], "path": key[1], "owner": entry["owner"],
        "status": "PASS" if files.digest(observed(paths, key)) == entry["sha256"] else "FAIL",
    } for key, entry in sorted(entries.items())]
    report["projects"] = [
        {"projectId": project["projectId"], "displayName": project["displayName"],
         "online": Path(project["root"]).is_dir(),
         **({"root": project["root"]} if getattr(args, "verbose", False) else {})}
        for project in config.projects(files.read(paths.personal / "projects.json"))
    ]
    report["checks"].extend([
        check("paths", "PASS", "Personal, Agent, and Skill paths passed static checks."),
        check("installation", "PASS" if manifest else "NOT RUN",
              "Installation manifest is valid." if manifest else "No active installation."),
    ])
    if pending:
        report["checks"].append(check("recovery", "BLOCKED",
                                      "A transaction needs recovery. Run ai-team install --recover."))
    elif manifest and args.command == "list":
        transaction.active_history(paths, manifest, raw)
    if args.command == "doctor":
        diagnose(args, paths, report, raw, manifest)
    if pending:
        return 5
    blocked = any(item["status"] in ("FAIL", "BLOCKED") for item in report["checks"])
    drift = any(item["status"] == "FAIL" for item in report["assets"])
    return 3 if blocked or drift else 0


def diagnose(args, paths, report, raw, manifest):
    report["checks"].append(check("python", "PASS", f"Python {platform.python_version()}."))
    report["checks"].append(codex_check())
    profile = config.profile(files.read(paths.personal / "profile.json"))
    local_identity = identity(paths)
    report["checks"].append(check("profile", "PASS", "Personal configuration structure is valid."))
    if manifest:
        if local_identity is None:
            report["checks"].append(check("identity", "FAIL", "The local installation identity is missing."))
        record = transaction.active_history(paths, manifest, raw)
        verify_profile_drift(paths, report, profile, manifest, record)
    if args.runtime:
        report["checks"].append(check("runtime", "NOT RUN", "Live discovery requires a separately authorized Codex session."))


def verify_profile_drift(paths, report, profile, manifest, record):
    version, checksum, assets = bundle.load_bundle(None)
    if version != manifest["teamVersion"] or checksum != record["afterBundle"]:
        report["checks"].append(check("profileDeployment", "NOT RUN", "The active release bundle is unavailable here."))
        return
    expected, baseline, _ = bundle.render(assets, profile)
    check_duplicate_names(paths, baseline)
    applied = {entry["path"]: entry["sha256"] for entry in manifest["files"]
               if entry["rootId"] == "codexAgents"}
    pending = any(applied.get(path) != files.digest(content) for (root, path), content in expected.items()
                  if root == "codexAgents")
    report["checks"].append(check("profileDeployment", "PASS", "Personal overrides are pending update."
                                  if pending else "The active Agent files match the profile."))
