"""Plan project registration, rule integration, restoration, and diagnostics."""

from dataclasses import dataclass
from datetime import datetime
import difflib
import os
from pathlib import Path, PurePosixPath
import platform
import re
import uuid

from . import bundle, commands, config, files, project_files, project_transaction as journal, transaction


TEMPLATE = "templates/PROJECT_AGENTS.md"
PROJECT_CONFIG = ".ai-team/project.json"
BEGIN = b"<!-- ai-team:begin "
END = b"<!-- ai-team:end -->"


def read_projects(paths):
    raw = files.read(paths.personal / "projects.json")
    return raw, config.projects(raw)


def installation_id(paths):
    raw = commands.identity(paths)
    if raw is None:
        raise files.Blocked("Install AI Software Team before registering a project.")
    return config.decode(raw, "identity.json")["installationId"]


def portable_relative(value):
    if not isinstance(value, str):
        return False
    return all(
        part not in ("", ".", "..") and not part.endswith((" ", "."))
        and all(ord(char) >= 32 and char not in '\\<>:"|?*' for char in part)
        and not re.fullmatch(r"(?i:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
                             part.split(".", 1)[0].rstrip(" "))
        for part in value.split("/")
    )


def project_config(raw):
    if raw is None:
        return None
    value = config.decode(raw, "project.json")
    config.fields(value, ("schemaVersion", "projectId", "displayName", "initializedAt",
                          "teamVersion", "ruleMode", "stack"))
    config.version_one(value)
    if not config.is_uuid(value["projectId"]) or not config.nonblank(value["displayName"]):
        raise config.Invalid("Invalid project identity.")
    config.require_pattern(bundle.SEMVER, value["teamVersion"])
    if value["ruleMode"] not in ("existing", "generated", "integrated"):
        raise config.Invalid("Invalid project rule mode.")
    when = value["initializedAt"]
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", when):
            raise ValueError()
        datetime.fromisoformat(when)
    except (TypeError, ValueError) as error:
        raise config.Invalid("Invalid project initialization time.") from error
    config.validate_list(value["stack"], lambda entry: isinstance(entry, dict))
    for entry in value["stack"]:
        config.fields(entry, ("kind", "root", "evidence"))
        config.require_pattern(config.LABEL, entry["kind"])
        root = entry["root"]
        config.validate_list(entry["evidence"], portable_relative)
        evidence = entry["evidence"]
        if (root != "." and not portable_relative(root)) or not evidence or len(set(evidence)) != len(evidence):
            raise config.Invalid("Invalid project stack evidence.")
        if any(PurePosixPath(path).parent.as_posix() != root for path in evidence):
            raise config.Invalid("Project stack evidence must belong to its component.")
    return value


def rule_state(raw, project_id):
    if raw is None:
        return None
    value = config.decode(raw, "project state")
    config.fields(value, ("schemaVersion", "projectId", "transactionId", "rule"))
    config.version_one(value)
    if value["projectId"] != project_id or not config.is_uuid(value["transactionId"]):
        raise config.Invalid("The local rule state belongs to a different project.")
    rule = value["rule"]
    config.fields(rule, ("owner", "path", "originalSha256", "appliedSha256", "backupId"))
    owner, path = rule["owner"], rule["path"]
    prior, applied, backup = rule["originalSha256"], rule["appliedSha256"], rule["backupId"]
    if owner not in ("external", "created", "integrated") or path not in (project_files.RULE, project_files.OVERRIDE):
        raise config.Invalid("Invalid rule ownership record.")
    if owner != "external":
        config.require_pattern(config.SHA, applied)
        if path != project_files.RULE:
            raise config.Invalid("An override file cannot be managed.")
    if owner == "integrated":
        config.require_pattern(config.SHA, prior)
        if not config.is_uuid(backup):
            raise config.Invalid("A rule integration must have a valid backup.")
    elif backup is not None or (owner == "external" and applied is not None) or (owner == "created" and prior is not None):
        raise config.Invalid("Rule ownership and backup records are inconsistent.")
    elif prior is not None:
        config.require_pattern(config.SHA, prior)
    return rule


def ownership(owner, path=project_files.RULE, before=None, after=None, backup=None):
    return {"owner": owner, "path": path, "originalSha256": files.digest(before),
            "appliedSha256": files.digest(after), "backupId": backup}


def format_state(project_id, rule, nonce):
    return config.encode({"schemaVersion": 1, "projectId": project_id,
                          "transactionId": nonce, "rule": rule})


def render_rule(paths, display_name):
    raw, manifest = commands.active(paths)
    if manifest is None:
        raise files.Blocked("Install AI Software Team before initializing a project.")
    transaction.active_history(paths, manifest, raw)
    template_path = paths.target("runtime", TEMPLATE, manifest["teamVersion"])
    entry = next((item for item in manifest["files"]
                  if item["rootId"] == "runtime" and item["path"] == TEMPLATE), None)
    template = files.read(template_path)
    if entry is None or template is None or files.digest(template) != entry["sha256"]:
        raise files.Blocked("The active project template is missing or changed.")
    heading = re.sub(r"[\r\n\x00-\x1f\x7f]", " ", display_name)
    rule = template.replace(b"{{PROJECT_NAME}}", heading.encode("utf-8"))
    if rule.count(BEGIN) != 1 or rule.count(END) != 1 or rule.index(BEGIN) > rule.index(END):
        raise config.Invalid("The project template has invalid integration markers.")
    return manifest["teamVersion"], rule, files.digest(raw)


def append_rule(before, generated):
    if BEGIN in before or END in before:
        raise files.Blocked("The existing root rule already has integration markers. Review and merge it manually.")
    try:
        before.decode("utf-8")
    except UnicodeDecodeError as error:
        raise files.Blocked("Existing root rules must be UTF-8 for automated integration.") from error
    block = generated[generated.index(BEGIN):generated.index(END) + len(END)]
    newline = b"\r\n" if b"\r\n" in before and b"\n" not in before.replace(b"\r\n", b"") else b"\n"
    normalized = block.replace(b"\r\n", b"\n").replace(b"\n", newline)
    after = before + (newline if before.endswith(newline) else newline * 2) + normalized + newline
    diff = difflib.unified_diff(before.decode("utf-8").splitlines(),
                               after.decode("utf-8").splitlines(),
                               fromfile=project_files.RULE, tofile=project_files.RULE, n=0, lineterm="")
    return after, list(diff)


def find_registration(entries, root):
    return next((entry for entry in entries if files.folded(entry["root"]) == files.folded(str(root))), None)


def fail_pending(paths, project=None):
    if journal.descriptor(paths)[0] is not None:
        raise transaction.RecoveryRequired("A project transaction needs recovery. Use init --project PATH --recover.")
    if project is not None and files.read(journal.shared_marker(project)) is not None:
        raise transaction.RecoveryRequired("The project has a pending transaction from another installation.")


@dataclass
class Plan:
    root: Path
    project: project_files.Project | None
    installation_id: str
    operation: str
    steps: list
    approval: bool
    details: dict
    preimages: dict
    nonce: str

    def identifier(self):
        stable_steps = self.details.get("stableSteps", [step.record() for step in self.steps])
        data = {"root": str(self.root), "installation": self.installation_id, "operation": self.operation,
                "steps": stable_steps, "preimages": self.preimages}
        return files.digest(config.encode(data))

    def change(self, path, before, after):
        if before != after:
            self.steps.append(journal.Step(path, before, after))

    def verify(self, paths):
        for relative, expected in self.preimages.get("observed", {}).items():
            path = journal.target(paths, self.project, self.installation_id, relative)
            if files.digest(files.read(path)) != expected:
                raise files.Blocked(f"Project input changed before commit: {relative}")
        if self.project is not None:
            self.project.verify_private_boundary(self.installation_id)
            if files.digest(files.read(self.project.root / project_files.OVERRIDE)) != self.preimages.get("override"):
                raise files.Blocked("The project override changed before commit.")
        for step in self.steps[:-1]:
            target = journal.target(paths, self.project, self.installation_id, step.path)
            if files.read(target) != step.after:
                raise files.Blocked(f"Project output changed before commit: {step.path}")


def project_context(project, report):
    root_rules, override = project.rules()
    stack, nested = project_files.scan(project.root)
    stack = [entry for entry in stack if (entry["root"] == "." or portable_relative(entry["root"]))
             and all(portable_relative(name) for name in entry["evidence"])]
    report["nestedRules"] = nested
    report["stack"] = stack
    effective = project_files.OVERRIDE if override is not None else project_files.RULE
    report["effectiveRules"] = effective if root_rules is not None or override is not None else None
    if override is not None:
        report["checks"].append(commands.check("rulesOverride", "PASS", "The existing root override takes priority."))
    legacy = project_files.legacy_rules(override if override is not None else root_rules)
    if legacy is not None:
        report["checks"].append(commands.check("legacyRules", "NOT RUN" if legacy else "BLOCKED",
            "Legacy absolute rules still reference the local team checkout. Review the portable proposal."
            if legacy else "A legacy absolute reference could not be verified. Review the portable proposal."))
    return root_rules, override, effective


def base_plan(args, paths, root, report):
    raw_registry, registry = read_projects(paths)
    selected = find_registration(registry, root)
    if args.command == "remove" and selected is None:
        return None
    if args.command == "remove" and not args.restore_rules:
        fail_pending(paths)
        installation = installation_id(paths)
        plan = Plan(root, None, installation, args.command, [], True, {},
                    {"registry": files.digest(raw_registry)}, str(uuid.uuid4()))
        return unregister(plan, selected, raw_registry, registry)
    present = files.inspect(root, directory=True) is not None
    if args.command == "remove" and args.restore_rules and not present:
        raise files.Blocked("An offline project can only be unregistered.")
    project = project_files.Project.open(root, paths) if present else None
    if project is None and args.command == "init":
        raise files.Blocked("The project path does not exist.")
    fail_pending(paths, project)
    installation = installation_id(paths)
    plan = Plan(root, project, installation, args.command, [], args.command == "remove",
                {}, {"registry": files.digest(raw_registry)}, str(uuid.uuid4()))
    root_rules, override, effective = project_context(project, report)
    plan.preimages.update(rule=files.digest(root_rules), override=files.digest(override))
    raw_config = files.read(root / PROJECT_CONFIG)
    value = project_config(raw_config)
    ignore = project.verify_private_boundary(installation, prospective=args.command == "init")
    private_root = f".ai-team/local/{installation}"
    state_path = f"{private_root}/state.json"
    raw_state = files.read(project.private(installation) / "state.json")
    plan.preimages.update(config=files.digest(raw_config), state=files.digest(raw_state), ignore=files.digest(ignore))
    if args.command == "remove":
        return plan_restore(plan, root_rules, override, value, selected, raw_config,
                            raw_state, raw_registry, registry, state_path)
    return plan_init(args, paths, plan, report, registry, selected, value, raw_config, raw_registry,
                     raw_state, root_rules, override, effective, ignore, private_root)


def plan_restore(plan, root_rules, override, value, selected, raw_config,
                 raw_state, raw_registry, registry, state_path):
    if not value or value["projectId"] != selected["projectId"]:
        raise files.Blocked("Project identity does not match the local registry.")
    if override is not None:
        raise files.Blocked("Rule restoration is unavailable while AGENTS.override.md exists.")
    rule = rule_state(raw_state, value["projectId"])
    if rule is None or rule["owner"] == "external":
        raise files.Blocked("The project root rule is not managed by this installation.")
    journal.verify_rule_ownership(plan.project, plan.installation_id, raw_state)
    if files.digest(root_rules) != rule["appliedSha256"]:
        raise files.Blocked("The managed project rule was edited. Unregister without restoring it.")
    original = None
    if rule["owner"] == "integrated":
        original = files.read(plan.project.private(plan.installation_id) / "backups" / f"{rule['backupId']}.md")
        if original is None or files.digest(original) != rule["originalSha256"]:
            raise files.Blocked("The original project rule backup is missing or has changed.")
    plan.change(project_files.RULE, root_rules, original)
    plan.change(PROJECT_CONFIG, raw_config, config.encode({**value, "ruleMode": "existing"}))
    plan.change(state_path, raw_state, format_state(value["projectId"], ownership("external", before=original), plan.nonce))
    unregister(plan, selected, raw_registry, registry)
    stabilize(plan, state_path)
    return plan


def unregister(plan, selected, raw_registry, registry):
    plan.change(journal.REGISTRY, raw_registry, config.encode({
        "schemaVersion": 1, "projects": [entry for entry in registry if entry != selected]
    }))
    plan.details["projectId"] = selected["projectId"]
    return plan


def stabilize(plan, state_path):
    stable = []
    for step in plan.steps:
        record = step.record()
        if step.path == state_path:
            data = config.decode(step.after, "project state")
            data["transactionId"] = None
            record["after"] = files.digest(config.encode(data))
        stable.append(record)
    plan.details["stableSteps"] = stable


def plan_init(args, paths, plan, report, registry, selected, value, raw_config, raw_registry,
              raw_state, root_rules, override, effective, ignore, private_root):
    previous = next((item for item in registry if value and item["projectId"] == value["projectId"]), None)
    if selected is not None and (not value or value["projectId"] != selected["projectId"]):
        raise files.Blocked("Project identity does not match the local registry.")
    new_id = args.new_id
    if args.relocate or new_id:
        if not previous or previous == selected:
            raise files.Blocked("No differently registered project shares this project ID.")
        old_root = Path(previous["root"])
        if files.inspect(old_root, directory=True) is not None and args.relocate:
            raise files.Blocked("The previous project root is online. Use --new-id for a separate copy.")
        if files.inspect(old_root, directory=True) is None and new_id:
            raise files.Blocked("The previous project root is offline. Use --relocate for a move.")
        plan.approval = True
    elif previous and previous != selected:
        raise files.Blocked("The project ID is already registered elsewhere. Review --relocate or --new-id.")

    display_name = value["displayName"] if value else plan.root.name
    version, generated, manifest_hash = render_rule(paths, display_name)
    plan.preimages["installationManifest"] = manifest_hash
    plan.preimages["detectedStack"] = report["stack"]
    state_path = f"{private_root}/state.json"
    original_rule = root_rules if override is None else override
    prior_rule = rule_state(raw_state, value["projectId"]) if value and not new_id else None
    # A directory reattached after a confirmed removal may deliberately have no rule.
    if args.integrate_rules and (root_rules is None or override is not None):
        raise files.Blocked("Integration requires an existing AGENTS.md and no root override.")
    if prior_rule and prior_rule["owner"] != "external":
        if files.digest(root_rules) != prior_rule["appliedSha256"] or override is not None:
            report["checks"].append(commands.check("projectRuleDrift", "NOT RUN", "The managed root rule has changed or is shadowed."))
        rule = prior_rule
        mode = "generated" if rule["owner"] == "created" else "integrated"
        if args.integrate_rules and files.digest(root_rules) != prior_rule["appliedSha256"]:
            raise files.Blocked("The managed root rule has changed. Review it manually.")
    elif args.integrate_rules:
        after, diff = append_rule(root_rules, generated)
        identity = uuid.uuid5(uuid.NAMESPACE_URL, plan.installation_id + files.digest(root_rules))
        backup_id = str(uuid.UUID(bytes=identity.bytes, version=4))
        backup_path = f"{private_root}/backups/{backup_id}.md"
        backup = files.read(journal.target(paths, plan.project, plan.installation_id, backup_path))
        if backup not in (None, root_rules):
            raise files.Blocked("Existing project backup differs from the expected original.")
        plan.change(backup_path, backup, root_rules)
        plan.change(project_files.RULE, root_rules, after)
        plan.details["ruleDiff"] = diff
        rule = ownership("integrated", before=root_rules, after=after, backup=backup_id)
        mode = "integrated"
        plan.approval = True
    elif original_rule is None:
        plan.change(project_files.RULE, None, generated)
        rule, mode = ownership("created", after=generated), "generated"
    else:
        rule, mode = ownership("external", effective, before=original_rule), "existing"
        proposed = f"{private_root}/AGENTS.suggested.md"
        proposed_file = journal.target(paths, plan.project, plan.installation_id, proposed)
        proposal = files.read(proposed_file)
        if proposal is None:
            plan.change(proposed, None, generated)
        plan.details["ruleProposal"] = proposed

    if ignore is None:
        plan.steps.insert(0, journal.Step(".ai-team/.gitignore", None, project_files.IGNORE))
    for name in project_files.CONTEXT_DIRS:
        relative = f".ai-team/{name}/.gitkeep"
        directory = plan.root / f".ai-team/{name}"
        if files.inspect(directory, directory=True) is None:
            plan.change(relative, None, b"")

    project_id = str(uuid.uuid4()) if value is None else value["projectId"]
    if new_id:
        candidate = uuid.uuid5(uuid.NAMESPACE_URL, f"{project_id}:{plan.installation_id}:{plan.root}")
        project_id = str(uuid.UUID(str(candidate), version=4))
    expected = dict(value) if value else {
        "schemaVersion": 1, "projectId": project_id, "displayName": display_name,
        "initializedAt": journal.now(), "teamVersion": version, "stack": report["stack"],
    }
    expected.update(projectId=project_id, ruleMode=mode)
    if value != expected:
        if value is not None:
            plan.approval = True
        plan.change(PROJECT_CONFIG, raw_config, config.encode(expected))
    pending_state = prior_rule != rule or raw_state is None or new_id
    identity_changed = selected is None
    if pending_state or plan.steps or identity_changed:
        plan.change(state_path, raw_state, format_state(project_id, rule, plan.nonce))
    if identity_changed:
        added = {"root": str(plan.root), "projectId": project_id, "displayName": display_name,
                 "registeredAt": previous["registeredAt"] if args.relocate else journal.now()}
        result = [item for item in registry if not args.relocate or item != previous] + [added]
        plan.change(journal.REGISTRY, raw_registry, config.encode({"schemaVersion": 1, "projects": result}))
    plan.details["projectId"] = project_id
    if not plan.steps:
        return None
    observed = {
        project_files.RULE: files.digest(root_rules),
        PROJECT_CONFIG: files.digest(raw_config),
        journal.REGISTRY: files.digest(raw_registry),
    }
    plan.preimages["observed"] = {path: value for path, value in observed.items()
                                 if not any(step.path == path for step in plan.steps)}
    stabilize(plan, state_path)
    for item in plan.details["stableSteps"]:
        if value is None and item["path"] in (PROJECT_CONFIG, state_path, journal.REGISTRY):
            item["after"] = None  # The UUID and timestamps are created at commit.
        if identity_changed and not args.relocate and item["path"] == journal.REGISTRY:
            item["after"] = None
    return plan


def mutate(args, paths, report):
    root = project_files.canonical_path(args.project)
    if files.read(transaction.pending_path(paths)) is not None:
        raise transaction.RecoveryRequired("Recover the pending installation before changing project state.")
    if args.recover:
        return recover(root, paths, report)
    plan = base_plan(args, paths, root, report)
    if plan is None:
        if args.apply:
            raise files.Blocked("The supplied plan is no longer applicable.")
        report["status"] = "unchanged"
        return 0
    identifier = plan.identifier()
    report_plan(report, plan, identifier)
    if args.apply and args.apply != identifier:
        raise files.Blocked("Plan identifier does not match the current inputs. Preview again.")
    if args.dry_run or (plan.approval and not args.apply):
        report["status"] = "preview"
        return 0
    with journal.locks(paths, plan.project):
        if files.read(transaction.pending_path(paths)) is not None:
            raise transaction.RecoveryRequired("Recover the pending installation before changing project state.")
        locked_report = {"checks": []}
        confirmed = base_plan(args, paths, root, locked_report)
        if confirmed is None or confirmed.identifier() != identifier:
            raise files.Blocked("Project inputs changed while acquiring the lock. Preview again.")
        report_plan(report, confirmed, identifier)
        report["transactionId"] = journal.execute(
            paths, confirmed.project, confirmed.root, confirmed.installation_id,
            confirmed.operation, identifier, confirmed.nonce, confirmed.steps,
            lambda: confirmed.verify(paths),
        )
    report["status"] = "success"
    return 0


def report_plan(report, plan, identifier):
    report["planId"] = identifier
    report["changes"] = [step.change() for step in plan.steps]
    report.update({name: value for name, value in plan.details.items() if name != "stableSteps"})


def recover(root, paths, report):
    pointer, value = journal.descriptor(paths)
    if pointer is None:
        if files.inspect(root, directory=True) is not None:
            fail_pending(paths, project_files.Project.open(root, paths))
        report["status"] = "unchanged"
        return 0
    if str(root) != value["root"] or installation_id(paths) != value["installationId"]:
        raise transaction.RecoveryRequired("Select the original project path to recover its transaction.")
    project = None if value["offline"] else project_files.Project.open(root, paths)
    with journal.locks(paths, project):
        confirmed, _ = journal.descriptor(paths)
        if confirmed != pointer:
            raise transaction.RecoveryRequired("The pending project recovery changed.")
        status = journal.recover(paths, project, pointer, value)
    if status == "restored":
        raise transaction.Restored("Recovered the previous project state. Re-run your command.")
    report["transactionId"] = value["transactionId"]
    report["checks"].append(commands.check("projectRecovery", "PASS", "Finished recording the committed project transaction."))
    return 0


def doctor(args, paths, report):
    _, registry = read_projects(paths)
    if args.project is not None:
        root = project_files.canonical_path(args.project)
    else:
        current = project_files.canonical_path(Path.cwd())
        matches = [Path(entry["root"]) for entry in registry if current.is_relative_to(Path(entry["root"]))]
        if not matches:
            return None
        root = max(matches, key=lambda path: len(path.parts))
        repository = project_files.git_root(current)
        if repository and repository != root:
            if find_registration(registry, repository) is None:
                raise files.Blocked("The current directory is in a different Git project. Specify --project PATH.")
            root = repository

    report["platform"] = platform.system()
    report["checks"].append(commands.check("projectPath", "PASS", "Selected one project context."))
    selected = find_registration(registry, root)
    pointer, pending = journal.descriptor(paths)
    if pointer is not None and pending["root"] == str(root):
        raise transaction.RecoveryRequired("The project needs recovery. Use init --project PATH --recover.")
    if files.inspect(root, directory=True) is None and selected:
        report["projectId"] = selected["projectId"]
        report["checks"].append(commands.check("project", "BLOCKED", "The registered project path is offline."))
        return 3
    project = project_files.Project.open(root, paths)
    if files.read(journal.shared_marker(project)) is not None:
        raise transaction.RecoveryRequired("The project has a pending transaction.")
    root_rules, override, effective = project_context(project, report)
    value = project_config(files.read(root / PROJECT_CONFIG))
    if selected is None or value is None:
        report["checks"].append(commands.check("project", "BLOCKED", "The project is not registered or lacks project.json."))
        return 3
    if selected["projectId"] != value["projectId"]:
        raise files.Blocked("Project identity does not match the local registry.")
    identity = installation_id(paths)
    project.verify_private_boundary(identity)
    rule = rule_state(files.read(project.private(identity) / "state.json"), value["projectId"])
    report.update(projectId=value["projectId"], teamVersion=value["teamVersion"], ruleMode=value["ruleMode"])
    files.inspect(project.team / "knowledge", directory=True)
    report["checks"].extend([
        commands.check("project", "PASS", "Project configuration and registration match."),
        commands.check("projectPrivacy", "PASS", "Project-local state is separate and private."),
    ])
    if report["effectiveRules"] is None:
        report["checks"].append(commands.check("projectRules", "BLOCKED", "No root project rule is available."))
    elif rule and rule["owner"] != "external" and (
        override is not None or files.digest(root_rules) != rule["appliedSha256"]
    ):
        report["checks"].append(commands.check("projectRules", "BLOCKED", "The managed rule is changed or shadowed."))
    else:
        report["checks"].append(commands.check("projectRules", "PASS", f"Effective root rule: {effective}."))
    if args.runtime:
        report["checks"].append(commands.check("runtime", "NOT RUN", "Live discovery requires a separately authorized Codex session."))
    return 3 if any(check["status"] == "BLOCKED" for check in report["checks"]) else 0
