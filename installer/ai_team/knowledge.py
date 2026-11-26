"""Explicit local review and promotion of human-authored Markdown."""

from argparse import SUPPRESS
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import uuid

from . import bundle, commands, config, files, knowledge_screen, project_files
from . import project_transaction, projects, transaction


SOURCE_DIRS = ("tasks", "decisions", "test-reports", "knowledge")
BASIS = ("fact", "user-statement", "assumption")
CONFIDENCE = ("confirmed", "provisional")
ARTIFACT_LIMIT = knowledge_screen.MAX_BYTES + 4096
RECORD_LIMIT = knowledge_screen.MAX_BYTES * 4
SENSITIVE_NAME = re.compile(
    r"(?:^|[._ -])(?:auth|cookies?|credentials?|history|logs?|passwords?|patients?|"
    r"secrets?|sessions?|tokens?|transcripts?)(?:$|[._ -])", re.IGNORECASE,
)


def add_commands(parser):
    actions = parser.add_subparsers(dest="knowledge_action", required=True)
    for action in ("draft", "review", "promote", "withdraw"):
        command = actions.add_parser(action)
        command.add_argument("--json", action="store_true", default=SUPPRESS)
        command.add_argument("--project", type=Path, help="select a registered project; omit for personal")
        if action == "draft":
            command.add_argument("--source", required=True, help="source Markdown path relative to its layer")
            command.add_argument("--provenance", required=True, help="description suitable for the reviewed audience")
            command.add_argument("--scope", required=True, help="applicable scope or conditions")
            command.add_argument("--confidence", choices=CONFIDENCE, required=True)
            command.add_argument("--basis", choices=BASIS, required=True)
            command.add_argument("--supersedes", metavar="CANDIDATE_ID")
        else:
            command.add_argument("--candidate", required=True, metavar="CANDIDATE_ID")
            command.add_argument("--to", choices=("personal", "shared"), required=True)
            command.add_argument("--audience", choices=("self", "team", "public"), required=True)
            if action == "review":
                command.add_argument("--withdraw", action="store_true")
            else:
                command.add_argument("--apply", required=True, metavar="PLAN_ID")
                command.add_argument("--confirm-authority", required=True, action="store_true",
                                     help="confirm you are authorized to share or withdraw this item")


def selects_source(relative, project):
    if not projects.portable_relative(relative) or not relative.endswith(".md"):
        raise config.Invalid("Select a portable relative Markdown file in the source layer.")
    parts = relative.split("/")
    if project and (len(parts) < 2 or parts[0] not in SOURCE_DIRS):
        raise config.Invalid("Select a project knowledge, task, decision, or test-report Markdown file.")
    if any(part.startswith(".") or SENSITIVE_NAME.search(part) for part in parts):
        raise config.Invalid("The source path contains a private or sensitive component.")
    return parts


@dataclass(frozen=True)
class Context:
    paths: config.Paths
    project: project_files.Project | None
    project_id: str | None
    installation_id: str
    store: Path
    private_names: tuple

    @classmethod
    def current(cls, paths, project_path):
        if paths.home.is_relative_to(bundle.ROOT) or project_files.git_root(paths.home) is not None:
            raise files.Blocked("The personal profile must be stored outside project and team worktrees.")
        installation_id = projects.installation_id(paths)
        if project_path is None:
            files.ensure_private(paths.personal)
            return cls(paths, None, None, installation_id,
                       paths.personal / "knowledge-local", cls.registered_names(paths))
        root = project_files.canonical_path(project_path)
        project = project_files.Project.open(root, paths)
        _, registry = projects.read_projects(paths)
        registered = projects.find_registration(registry, root)
        value = projects.project_config(files.read(project.team / "project.json", limit=RECORD_LIMIT))
        if registered is None or value is None or registered["projectId"] != value["projectId"]:
            raise files.Blocked("Select a project with matching local registration and configuration.")
        project.verify_private_boundary(installation_id)
        return cls(paths, project, value["projectId"], installation_id,
                   project.private(installation_id) / "knowledge",
                   (root.name, value["displayName"], *cls.registered_names(paths)))

    @staticmethod
    def registered_names(paths):
        _, registry = projects.read_projects(paths)
        return (paths.home.name, *(name for item in registry for name in
                                  (item["displayName"], item["projectId"], Path(item["root"]).name)))

    def source_sha(self, relative):
        parts = selects_source(relative, self.project is not None)
        base = self.project.team if self.project is not None else self.paths.personal / "knowledge"
        if self.project is None:
            files.ensure_private(base)
            check_nested_git(base, self.paths.home)
        path = base.joinpath(*parts)
        info = files.inspect(path)
        if info is None:
            raise files.Blocked("The selected Markdown source does not exist.")
        for parent in path.parents:
            if parent == base:
                break
            if os.path.lexists(parent / ".git") or os.path.lexists(parent / ".ai-team/project.json"):
                raise files.Blocked("Source paths cannot cross another project boundary.")
        content = files.read(path, limit=ARTIFACT_LIMIT)
        if content is None:
            raise files.Blocked("The selected Markdown source changed during inspection.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise config.Invalid("The selected Markdown source must be UTF-8.") from error
        return files.digest(content)

    def item(self, candidate_id, suffix):
        config.require_pattern(config.SHA, candidate_id)
        files.ensure_private(self.store)
        check_nested_git(self.store, self.project.root if self.project else self.paths.home)
        return self.store / f"{candidate_id}{suffix}.json"

    def destination(self, target, entry, withdrawal):
        directory = "knowledge" if target == "personal" else "knowledge-review"
        root = self.paths.personal / directory
        files.ensure_private(root)
        check_nested_git(root, self.paths.home)
        name = f"{entry}.{'withdrawal' if withdrawal else 'approved'}.md"
        return root / name, f"personal/{directory}/{name}"

    def check_pending(self):
        if files.read(transaction.pending_path(self.paths)) is not None:
            raise transaction.RecoveryRequired("Recover the pending installation before changing knowledge state.")
        projects.fail_pending(self.paths, self.project)


def check_nested_git(path, root):
    while path != root:
        if os.path.lexists(path / ".git"):
            raise files.Blocked("Private knowledge storage cannot be its own Git worktree.")
        path = path.parent


def review_text(content):
    try:
        text = content.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as error:
        raise config.Invalid("Draft Markdown must be UTF-8.") from error
    text = text if text.endswith("\n") else text + "\n"
    if not text.strip() or len(text.encode("utf-8")) > knowledge_screen.MAX_BYTES:
        raise config.Invalid("Provide a nonempty Markdown draft within the size limit.")
    return text


def review_metadata(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or "\n" in value or "\t" in value:
        raise config.Invalid("Provenance and scope must be nonempty single lines of at most 160 characters.")
    return value


def screen(report, value, private_names=()):
    findings = set(knowledge_screen.findings(value["markdown"], private_names))
    for field in ("provenance", "scope"):
        findings.update(knowledge_screen.findings(value[field], private_names))
    if findings:
        report["findings"] = sorted(findings)
        raise files.Blocked("The draft contains sensitive or unsafe patterns. Review locally and create a revised draft.")
    report["checks"].append(commands.check("screening", "PASS", "No configured patterns matched. Human review is required."))


def load_candidate(context, candidate_id):
    raw = files.read(context.item(candidate_id, ""), limit=RECORD_LIMIT)
    if raw is None:
        raise files.Blocked("The candidate is unavailable in the selected source layer.")
    if files.digest(raw) != candidate_id:
        raise files.Blocked("The saved candidate changed. Create a new revision.")
    value = config.decode(raw, "knowledge candidate")
    config.fields(value, ("schemaVersion", "source", "sourceSha256", "projectId", "installationId", "draftedOn",
                          "draftId", "provenance", "scope", "confidence", "basis", "markdown", "supersedes"))
    config.version_one(value)
    selects_source(value["source"], context.project is not None)
    config.require_pattern(config.SHA, value["sourceSha256"])
    if (value["projectId"] != context.project_id or value["installationId"] != context.installation_id
            or not config.is_uuid(value["draftId"])):
        raise files.Blocked("The candidate belongs to a different source layer.")
    if value["supersedes"] is not None:
        config.require_pattern(config.SHA, value["supersedes"])
    try:
        if date.fromisoformat(value["draftedOn"]).isoformat() != value["draftedOn"]:
            raise ValueError()
    except (ValueError, TypeError) as error:
        raise config.Invalid("Invalid candidate date.") from error
    review_metadata(value["provenance"])
    review_metadata(value["scope"])
    if (value["basis"] not in BASIS or value["confidence"] not in CONFIDENCE
            or not isinstance(value["markdown"], str)
            or review_text(value["markdown"].encode("utf-8")) != value["markdown"]):
        raise config.Invalid("Invalid candidate metadata.")
    return value


def draft(args, context, report, body):
    context.check_pending()
    value = {
        "schemaVersion": 1,
        "source": args.source,
        "sourceSha256": context.source_sha(args.source),
        "projectId": context.project_id,
        "installationId": context.installation_id,
        "draftedOn": datetime.now(timezone.utc).date().isoformat(),
        "draftId": str(uuid.uuid4()),
        "provenance": review_metadata(args.provenance),
        "scope": review_metadata(args.scope),
        "confidence": args.confidence,
        "basis": args.basis,
        "markdown": body,
        "supersedes": args.supersedes,
    }
    if args.supersedes and load_candidate(context, args.supersedes)["source"] != args.source:
        raise files.Blocked("A revision must select the same source file as the prior candidate.")
    screen(report, value)
    payload = config.encode(value)
    candidate_id = files.digest(payload)
    path = context.item(candidate_id, "")
    files.mkdir_private(context.store)
    files.publish(path, None, payload)
    report.update(candidateId=candidate_id, contentSha256=files.digest(body.encode("utf-8")))
    return 0


def route(args, context):
    if args.to == "personal" and args.audience == "self" and context.project is not None:
        return
    if args.to == "shared" and args.audience in ("team", "public"):
        return
    raise config.Invalid("Select project to personal/self or project or personal to shared/team or shared/public.")


def render(entry_id, candidate, destination, audience, withdrawal):
    text = candidate["markdown"]
    values = {
        "entryId": entry_id,
        "date": candidate["draftedOn"],
        "destination": destination,
        "audience": audience,
        "confirmation": "withdrawn-locally" if withdrawal else "approved-for-personal"
                        if destination == "personal" else "approved-for-maintainer-review",
    }
    if withdrawal:
        values["withdrawnContentSha256"] = files.digest(text.encode("utf-8"))
        text = "# Local withdrawal\n\nThe approval for this entry and audience has been withdrawn.\n"
    else:
        for key in ("basis", "confidence", "scope", "provenance"):
            values[key] = candidate[key]
    values["contentSha256"] = files.digest(text.encode("utf-8"))
    metadata = "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in values.items())
    return f"---\n{metadata}\n---\n\n{text}".encode("utf-8")


def retained_receipt(path, record, operation):
    saved = files.read(path, limit=RECORD_LIMIT)
    if saved is None:
        return False
    if saved != config.encode(record):
        raise files.Blocked(f"The saved {operation} receipt differs from the reviewed plan.")
    return True


def verify_output(path, expected, authorized):
    actual = files.read(path, limit=ARTIFACT_LIMIT)
    if actual is not None and (not authorized or actual != expected):
        raise files.Blocked("An existing destination artifact does not match a recorded authorization.")
    return actual


def decision(args, context, report):
    route(args, context)
    context.check_pending()
    candidate = load_candidate(context, args.candidate)
    withdraw = args.knowledge_action == "withdraw" or getattr(args, "withdraw", False)
    entry = str(uuid.uuid5(uuid.UUID(candidate["draftId"]), f"{args.to}:{args.audience}"))
    if not withdraw:
        screen(report, candidate, context.private_names if args.to == "shared" else ())
    approved = render(entry, candidate, args.to, args.audience, False)
    approval = {
        "schemaVersion": 1,
        "action": "promote",
        "candidateId": args.candidate,
        "sourceSha256": candidate["sourceSha256"],
        "projectId": context.project_id,
        "destination": args.to,
        "audience": args.audience,
        "entryId": entry,
        "artifactSha256": files.digest(approved),
    }
    approval["planId"] = files.digest(config.encode(approval))
    suffix = f".{args.to}.{args.audience}"
    approval_path = context.item(args.candidate, suffix + ".approved")
    authorized = retained_receipt(approval_path, approval, "approval")
    artifact, artifact_display = context.destination(args.to, entry, False)
    withdrawal = render(entry, candidate, args.to, args.audience, True)
    revocation = {**approval, "action": "withdraw", "approvalPlanId": approval["planId"],
                  "artifactSha256": files.digest(withdrawal)}
    revocation.pop("planId")
    revocation["planId"] = files.digest(config.encode(revocation))
    notice_path = context.item(args.candidate, suffix + ".withdrawn")
    revoked = retained_receipt(notice_path, revocation, "withdrawal")
    notice, notice_display = context.destination(args.to, entry, True)
    previous_notice = verify_output(notice, withdrawal, revoked)
    if withdraw:
        if not authorized:
            raise files.Blocked("There is no recorded approval to withdraw for this candidate and audience.")
        record, receipt, output, output_path, shown_path, exists, confirmed = (
            revocation, notice_path, withdrawal, notice, notice_display, previous_notice, revoked,
        )
    else:
        if revoked:
            raise files.Blocked("This candidate's authorization was withdrawn. Review a new candidate to promote it.")
        if context.source_sha(candidate["source"]) != candidate["sourceSha256"]:
            raise files.Blocked("The selected source changed. Review a new candidate before promotion.")
        prior = verify_output(artifact, approved, authorized)
        record, receipt, output, output_path, shown_path, exists, confirmed = (
            approval, approval_path, approved, artifact, artifact_display, prior, authorized,
        )
    report.update(candidateId=args.candidate, entryId=entry, destination=args.to, audience=args.audience,
                  contentSha256=files.digest(candidate["markdown"].encode("utf-8")),
                  artifactSha256=record["artifactSha256"], artifact=shown_path)
    if args.knowledge_action == "review":
        report.update(status="preview", planId=record["planId"], reviewedMarkdown=output.decode("utf-8"))
        return 0
    if args.apply != record["planId"]:
        raise files.Blocked("The supplied confirmation does not match this candidate, artifact, destination and audience.")
    if not confirmed:
        files.publish(receipt, None, config.encode(record))
    if exists is not None:
        report["status"] = "unchanged"
    else:
        files.mkdir_private(output_path.parent)
        files.publish(output_path, None, output)
    report["planId"] = record["planId"]
    return 0


def run(args, paths, report):
    report["knowledgeAction"] = args.knowledge_action
    try:
        context = Context.current(paths, args.project)
        if args.knowledge_action == "review":
            return decision(args, context, report)
        body = None
        if args.knowledge_action == "draft":
            body = review_text(sys.stdin.buffer.read(knowledge_screen.MAX_BYTES + 1))
        context.check_pending()
        with project_transaction.locks(paths, context.project):
            context = Context.current(paths, args.project)
            if args.knowledge_action == "draft":
                return draft(args, context, report, body)
            return decision(args, context, report)
    except files.Blocked as error:
        # Filesystem primitives may describe a full user-owned path. Keep diagnostics local and generic.
        if str(error).startswith(("Linked path:", "Case or Unicode path collision:", "Expected ",
                                  "File changed while opening:", "File changed before ",
                                  "Lock file changed", "Private directory", "Broad account group",
                                  "Unable to verify the private directory")):
            raise files.Blocked("A source or destination path is linked, unsafe, or changed.") from None
        raise
