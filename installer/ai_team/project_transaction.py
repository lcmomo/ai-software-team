"""Project-local preimages, account-local registry, and journaled publication."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from . import config, files, project_files, transaction


REGISTRY = "personal/projects.json"
PROJECT_PATHS = {
    project_files.RULE, ".ai-team/.gitignore", ".ai-team/project.json",
    *(f".ai-team/{name}/.gitkeep" for name in project_files.CONTEXT_DIRS),
}


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def pending_path(paths):
    return paths.state / "project-pending.json"


def shared_marker(project):
    return project.local / "pending.json"


def marker_bytes(pointer):
    return (files.digest(pointer) + "\n").encode("ascii")


@dataclass(frozen=True)
class Step:
    path: str
    before: bytes | None
    after: bytes | None

    def record(self):
        return {"path": self.path, "before": files.digest(self.before), "after": files.digest(self.after)}

    def change(self):
        action = "create" if self.before is None else "remove" if self.after is None else "replace"
        return {**self.record(), "root": "profile" if self.path == REGISTRY else "project",
                "version": "", "action": action}


def target(paths, project, installation_id, relative):
    if relative == REGISTRY:
        return paths.personal / "projects.json"
    if project is not None:
        if relative in PROJECT_PATHS:
            return project.root / relative
        prefix = f".ai-team/local/{installation_id}/"
        if relative.startswith(prefix):
            name = relative.removeprefix(prefix)
            if name in ("state.json", "AGENTS.suggested.md"):
                return project.private(installation_id) / name
            if name.startswith("backups/") and name.endswith(".md") and config.is_uuid(name[8:-3]):
                return project.private(installation_id) / name
    raise config.Invalid("Invalid project transaction target.")


@contextmanager
def locks(paths, project):
    with files.lock(paths.state):
        if project is None:
            yield
        else:
            files.mkdirs(project.team, mode=0o755)
            with files.lock_file(project.team / "project.lock"):
                yield


def descriptor(paths):
    raw = files.read(pending_path(paths))
    if raw is None:
        return None, None
    try:
        value = config.decode(raw, "project transaction")
        config.fields(value, ("schemaVersion", "transactionId", "root", "installationId", "offline"))
        config.version_one(value)
        if not config.is_uuid(value["transactionId"]) or not config.is_uuid(value["installationId"]):
            raise config.Invalid("Invalid project transaction identity.")
        if type(value["offline"]) is not bool or not isinstance(value["root"], str):
            raise config.Invalid("Invalid project transaction path.")
        return raw, value
    except config.Invalid as error:
        raise transaction.RecoveryRequired("The project recovery pointer is invalid.") from error


def journal_dir(paths, project, installation_id, tx_id):
    if project is None:
        return paths.state / "project-transactions" / tx_id
    return project.private(installation_id) / "journal" / tx_id


def saved(paths, directory, relative, checksum):
    if checksum is None:
        return None
    if relative == REGISTRY:
        return transaction.blob(paths, checksum)
    config.require_pattern(config.SHA, checksum)
    contents = files.read(directory / checksum)
    if contents is None or files.digest(contents) != checksum:
        raise transaction.RecoveryRequired("A project transaction preimage is missing or altered.")
    return contents


def save(paths, directory, step):
    for contents in (step.before, step.after):
        if contents is None:
            continue
        if step.path == REGISTRY:
            files.ensure_private(paths.state / "backups")
            transaction.save_blob(paths, contents)
            continue
        path = directory / files.digest(contents)
        existing = files.read(path)
        if existing is None:
            files.publish(path, None, contents)
        elif existing != contents:
            raise transaction.RecoveryRequired("An existing project snapshot has different bytes.")


def verify_rule_ownership(project, installation_id, raw_state):
    state = config.decode(raw_state, "project state")
    tx_id = state["transactionId"]
    if not config.is_uuid(tx_id):
        raise config.Invalid("Invalid project state transaction.")
    directory = project.private(installation_id) / "journal" / tx_id
    files.ensure_private(directory)
    raw_result = files.read(directory / "result.json")
    raw_record = files.read(directory / "steps.json")
    if raw_result is None or raw_record is None:
        raise files.Blocked("The project rule ownership transaction is missing.")
    result = config.decode(raw_result, "project transaction result")
    record = config.decode(raw_record, "project transaction journal")
    expected_path = f".ai-team/local/{installation_id}/state.json"
    if (not isinstance(result, dict) or result.get("status") != "committed"
            or not isinstance(record, dict) or not isinstance(record.get("steps"), list)
            or not any(isinstance(step, dict) and step.get("path") == expected_path
                       and step.get("after") == files.digest(raw_state) for step in record["steps"])):
        raise files.Blocked("The project rule ownership transaction does not match the local rule state.")


def read_steps(paths, project, installation_id, directory, journal):
    config.fields(journal, ("schemaVersion", "startedAt", "operation", "planId", "steps"))
    config.version_one(journal)
    config.require_pattern(config.SHA, journal["planId"])
    if journal["operation"] not in ("init", "remove"):
        raise config.Invalid("Invalid project transaction operation.")
    config.validate_list(journal["steps"], lambda item: isinstance(item, dict))
    steps, seen = [], set()
    for record in journal["steps"]:
        config.fields(record, ("path", "before", "after"))
        relative = record["path"]
        if not isinstance(relative, str) or relative in seen or record["before"] == record["after"]:
            raise config.Invalid("Duplicate or invalid project transaction step.")
        target(paths, project, installation_id, relative)
        before = saved(paths, directory, relative, record["before"])
        after = saved(paths, directory, relative, record["after"])
        if relative == REGISTRY:
            config.projects(before)
            config.projects(after)
        seen.add(relative)
        steps.append(Step(relative, before, after))
    if not steps:
        raise config.Invalid("Empty project transaction.")
    state_path = f".ai-team/local/{installation_id}/state.json"
    if steps[-1].path not in (REGISTRY, state_path):
        raise config.Invalid("Project transaction is missing its commit record.")
    return steps


def finish(paths, project, directory, pointer, status):
    audit = config.encode({"status": status, "finishedAt": now()})
    audit_path = directory / "result.json"
    existing = files.read(audit_path)
    if existing is None:
        files.publish(audit_path, None, audit)
    elif config.decode(existing, "project transaction result").get("status") != status:
        raise transaction.RecoveryRequired("The project transaction result is inconsistent.")
    if project is not None:
        marker = files.read(shared_marker(project))
        expected = marker_bytes(pointer)
        if marker not in (None, expected):
            raise transaction.RecoveryRequired("The project recovery marker has changed.")
        if marker is not None:
            files.publish(shared_marker(project), expected, None)
    files.publish(pending_path(paths), pointer, None)


def step_publish(paths, project, installation_id, tx_id, step, before, after):
    path = target(paths, project, installation_id, step.path)
    private = stage_directory(project, installation_id, step)
    with files.staging(tx_id, private, project_public=project is not None and step.path in PROJECT_PATHS):
        files.publish(path, before, after)


def stage_directory(project, installation_id, step):
    if project and step.path == project_files.RULE and step.before is not None and step.after is not None:
        return project.private(installation_id)
    return None


def recover(paths, project, pointer, value):
    installation_id, tx_id = value["installationId"], value["transactionId"]
    try:
        if project is not None:
            project.verify_private_boundary(installation_id, prospective=True)
        directory = journal_dir(paths, project, installation_id, tx_id)
        files.ensure_private(directory)
        contents = files.read(directory / "steps.json")
        if contents is None:
            raise transaction.RecoveryRequired("The project transaction journal is missing.")
        steps = read_steps(paths, project, installation_id, directory,
                           config.decode(contents, "project transaction journal"))
        marker = files.read(shared_marker(project)) if project else None
        audit = files.read(directory / "result.json")
        if audit is not None:
            status = config.decode(audit, "project transaction result").get("status")
            if status not in ("committed", "restored"):
                raise config.Invalid("Invalid project transaction result.")
            finish(paths, project, directory, pointer, status)
            return status
        if marker not in (None, marker_bytes(pointer)):
            raise transaction.RecoveryRequired("A different account has a pending project transaction.")
        current = []
        for step in steps:
            path = target(paths, project, installation_id, step.path)
            private = stage_directory(project, installation_id, step)
            files.recover_staging(path, tx_id, step.before, step.after, directory=private)
            current.append(files.read(path))
        if current[-1] == steps[-1].after:
            if any(value != step.after for value, step in zip(current, steps)):
                raise transaction.RecoveryRequired("Committed project files have changed.")
            status = "committed"
        else:
            if any(value not in (step.before, step.after) for value, step in zip(current, steps)):
                raise transaction.RecoveryRequired("A project file changed outside the transaction.")
            for step, value in reversed(list(zip(steps, current))):
                step_publish(paths, project, installation_id, tx_id, step, value, step.before)
            status = "restored"
        finish(paths, project, directory, pointer, status)
        return status
    except (OSError, config.Invalid, files.Blocked, TypeError, KeyError) as error:
        raise transaction.RecoveryRequired("The project transaction could not be safely recovered.") from error


def execute(paths, project, root, installation_id, operation, plan_id, tx_id, steps, verify):
    value = {"schemaVersion": 1, "transactionId": tx_id, "root": str(root),
             "installationId": installation_id, "offline": project is None}
    pointer = config.encode(value)
    if project is not None:
        # The ignore file and parent directories contain no private data.
        if files.read(shared_marker(project)) is not None:
            raise transaction.RecoveryRequired("A project transaction is waiting for recovery.")
        if steps[0].path == ".ai-team/.gitignore":
            ignore = steps.pop(0)
            with files.staging(None, project_public=True):
                files.publish(project.team / ".gitignore", ignore.before, ignore.after)
        project.verify_private_boundary(installation_id)
        files.mkdirs(project.local, mode=0o755)
        files.mkdir_private(project.private(installation_id))
    directory = journal_dir(paths, project, installation_id, tx_id)
    files.mkdirs(directory)
    files.ensure_private(directory)
    for step in steps:
        save(paths, directory, step)
    journal = config.encode({"schemaVersion": 1, "startedAt": now(), "operation": operation,
                             "planId": plan_id, "steps": [step.record() for step in steps]})
    files.publish(directory / "steps.json", None, journal)
    files.publish(pending_path(paths), None, pointer)
    try:
        if project is not None:
            files.publish(shared_marker(project), None, marker_bytes(pointer))
        for step in steps[:-1]:
            step_publish(paths, project, installation_id, tx_id, step, step.before, step.after)
        verify()
        commit = steps[-1]
        step_publish(paths, project, installation_id, tx_id, commit, commit.before, commit.after)
        finish(paths, project, directory, pointer, "committed")
    except (OSError, files.Blocked) as error:
        status = recover(paths, project, pointer, value)
        if status != "committed":
            raise transaction.Restored("Project changes were rolled back after a file operation failed.") from error
    return tx_id
