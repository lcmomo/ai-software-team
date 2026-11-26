"""Journaled publication and byte-level recovery across managed roots."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re
import uuid

from . import config, files


class RecoveryRequired(Exception):
    """Pending state must be recovered before further writes."""


class Restored(Exception):
    """An interrupted transaction was restored."""


INSTALL = ("private", "state/install.json", "")


@dataclass(frozen=True)
class Step:
    root: str
    relative: str
    version: str
    before: bytes | None
    after: bytes | None

    def record(self):
        return {
            "root": self.root,
            "path": self.relative,
            "version": self.version,
            "before": files.digest(self.before),
            "after": files.digest(self.after),
        }

    def target(self, paths):
        return paths.target(self.root, self.relative, self.version)


def pending_path(paths):
    return paths.state / "transactions" / "pending.json"


def history_path(paths, transaction_id):
    if not config.is_uuid(transaction_id):
        raise config.Invalid("Invalid transaction identifier.")
    return paths.state / "history" / f"{transaction_id}.json"


def blob_path(paths, checksum):
    config.require_pattern(config.SHA, checksum)
    return paths.state / "backups" / checksum


def blob(paths, checksum):
    if checksum is None:
        return None
    content = files.read(blob_path(paths, checksum))
    if content is None or files.digest(content) != checksum:
        raise RecoveryRequired("A required transaction backup is missing or altered.")
    return content


def save_blob(paths, content):
    if content is not None:
        path = blob_path(paths, files.digest(content))
        prior = files.read(path)
        if prior is None:
            files.publish(path, None, content)
        elif prior != content:
            raise RecoveryRequired("A transaction backup already exists with different content.")


def history(paths, transaction_id):
    content = files.read(history_path(paths, transaction_id))
    if content is None:
        raise RecoveryRequired("An installation history record is missing.")
    data = config.decode(content, "installation history")
    read_steps(paths, data)
    if data["transactionId"] != transaction_id or data["status"] != "committed":
        raise RecoveryRequired("Installation history is inconsistent.")
    return data


def active_history(paths, manifest, content):
    if manifest is None:
        return None
    data = history(paths, manifest["transactionId"])
    if files.digest(content) != data["steps"][-1]["after"]:
        raise RecoveryRequired("Active installation manifest has changed since it was committed.")
    return data


def read_steps(paths, data):
    config.fields(data, ("schemaVersion", "transactionId", "operation", "planId", "roots",
                         "status", "startedAt", "beforeBundle", "afterBundle", "steps"))
    config.version_one(data)
    if not config.is_uuid(data["transactionId"]):
        raise config.Invalid("Invalid transaction journal identifier.")
    if data["roots"] != paths.roots("bound"):
        raise RecoveryRequired("Pending transaction belongs to different storage roots.")
    for name in ("planId", "beforeBundle", "afterBundle"):
        if name == "planId" or data[name] is not None:
            config.require_pattern(config.SHA, data[name])
    if data["operation"] not in ("install", "update", "rollback", "uninstall"):
        raise config.Invalid("Unknown journal operation.")
    if data["status"] not in ("pending", "committed", "restored"):
        raise config.Invalid("Unknown journal state.")
    config.validate_list(data["steps"], lambda item: isinstance(item, dict))
    steps, seen = [], set()
    for item in data["steps"]:
        config.fields(item, ("root", "path", "version", "before", "after"))
        if not all(isinstance(item[name], str) for name in ("root", "path", "version")):
            raise config.Invalid("Invalid transaction target.")
        step = Step(item["root"], item["path"], item["version"],
                    blob(paths, item["before"]), blob(paths, item["after"]))
        path = step.target(paths)
        key = files.folded(str(path))
        if key in seen or step.before == step.after:
            raise config.Invalid("Duplicate or empty journal step.")
        seen.add(key)
        steps.append(step)
    if not steps or (steps[-1].root, steps[-1].relative, steps[-1].version) != INSTALL:
        raise config.Invalid("Missing journal commit step.")
    for content in (steps[-1].before, steps[-1].after):
        config.installation(content, paths)
    return steps


def finish(paths, data, content, status):
    audit = config.encode({**data, "status": status})
    audit_path = history_path(paths, data["transactionId"])
    prior = files.read(audit_path)
    if prior is not None and prior != audit:
        raise RecoveryRequired("The transaction audit record is inconsistent.")
    files.publish(audit_path, prior, audit)
    files.publish(pending_path(paths), content, None)


def verify_deployment(paths, manifest):
    if manifest is None:
        return
    for entry in manifest["files"]:
        path = paths.target(entry["rootId"], entry["path"], manifest["teamVersion"])
        if files.digest(files.read(path)) != entry["sha256"]:
            raise files.Blocked(f"Managed file changed before commit: {path}")


def recover(paths):
    content = files.read(pending_path(paths))
    if content is None:
        return None
    try:
        data = config.decode(content, "transaction journal")
        steps = read_steps(paths, data)
        targets = []
        for step in steps:
            path = step.target(paths)
            files.recover_staging(path, data["transactionId"], step.after, step.before)
            targets.append(path)
        current = [files.read(path) for path in targets]
        if current[-1] == steps[-1].after:
            if any(value != step.after for value, step in zip(current, steps)):
                raise RecoveryRequired("Commit was recorded but managed files diverged.")
            verify_deployment(paths, config.installation(steps[-1].after, paths))
            status = "committed"
        else:
            if any(value not in (step.before, step.after) for value, step in zip(current, steps)):
                raise RecoveryRequired("A transaction target was changed outside the installer.")
            with files.staging(data["transactionId"]):
                for path, value, step in reversed(list(zip(targets, current, steps))):
                    files.publish(path, value, step.before)
            status = "restored"
        finish(paths, data, content, status)
        return status
    except (OSError, config.Invalid, files.Blocked, TypeError, KeyError) as error:
        raise RecoveryRequired("Pending transaction could not be safely recovered.") from error


def execute(paths, operation, plan_id, raw_before, desired, steps, before_bundle, after_bundle,
            adoption_id=None):
    transaction_id = adoption_id or str(uuid.uuid4())
    after = {**desired, "transactionId": transaction_id} if desired is not None else None
    steps = [*steps, Step(*INSTALL, raw_before, config.encode(after) if after is not None else None)]
    journal = {
        "schemaVersion": 1,
        "transactionId": transaction_id,
        "startedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "operation": operation,
        "planId": plan_id,
        "roots": paths.roots("bound"),
        "status": "pending",
        "beforeBundle": before_bundle,
        "afterBundle": after_bundle,
        "steps": [step.record() for step in steps],
    }
    for directory in ("backups", "transactions", "history"):
        files.ensure_private(paths.state / directory)
    for step in steps:
        save_blob(paths, step.before)
        save_blob(paths, step.after)
    content = config.encode(journal)
    files.publish(pending_path(paths), None, content)
    try:
        with files.staging(transaction_id):
            for step in steps[:-1]:
                files.publish(step.target(paths), step.before, step.after)
            verify_deployment(paths, after)
            files.publish(steps[-1].target(paths), steps[-1].before, steps[-1].after)
        finish(paths, journal, content, "committed")
    except (OSError, files.Blocked) as error:
        status = recover(paths)
        if status != "committed":
            raise Restored("Installation changes were rolled back after a file operation failed.") from error
    return transaction_id
