"""Command-line entry point for AI Software Team."""

import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from installer.ai_team import commands, config, files, knowledge, project_transaction, projects, transaction


class CliArgumentsError(Exception):
    """Invalid CLI arguments."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CliArgumentsError(message)


def arguments(argv):
    parser = Parser(prog="ai-team", description=__doc__)
    parser.add_argument("--json", action="store_true", help="output a structured report")
    commands_parser = parser.add_subparsers(dest="command", required=True)
    knowledge_parser = commands_parser.add_parser("knowledge", help="prepare and review local knowledge")
    knowledge_parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    knowledge.add_commands(knowledge_parser)
    for name in ("install", "update", "doctor", "list", "uninstall", "init", "remove"):
        command = commands_parser.add_parser(name)
        command.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name in ("install", "update", "uninstall", "init", "remove"):
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--dry-run", action="store_true")
            mode.add_argument("--apply", metavar="PLAN_ID")
            mode.add_argument("--recover", action="store_true", help="recover a pending transaction only")
        if name == "install":
            command.add_argument("--from", dest="source", type=Path)
            command.add_argument("--adopt-legacy", action="store_true")
        if name == "update":
            source = command.add_mutually_exclusive_group()
            source.add_argument("--from", dest="source", type=Path)
            source.add_argument("--rollback", action="store_true")
        if name == "doctor":
            command.add_argument("--project", type=Path)
            command.add_argument("--runtime", action="store_true")
        if name == "list":
            command.add_argument("--verbose", action="store_true")
        if name in ("init", "remove"):
            command.add_argument("--project", type=Path, required=True)
        if name == "init":
            operation = command.add_mutually_exclusive_group()
            operation.add_argument("--integrate-rules", action="store_true")
            operation.add_argument("--relocate", action="store_true")
            operation.add_argument("--new-id", action="store_true")
        if name == "remove":
            command.add_argument("--restore-rules", action="store_true")
    args = parser.parse_args(argv)
    if getattr(args, "recover", False) and (getattr(args, "source", None)
            or getattr(args, "adopt_legacy", False) or getattr(args, "rollback", False)):
        parser.error("--recover cannot be used with a package, adoption or rollback.")
    if getattr(args, "recover", False) and any(getattr(args, option, False) for option in
            ("integrate_rules", "relocate", "new_id", "restore_rules")):
        parser.error("--recover only accepts the project path.")
    return args


def describe_plan(plan, args, paths, report):
    if plan is None:
        if args.apply:
            raise files.Blocked("The supplied plan is no longer applicable.")
        report["status"] = "unchanged"
        return False
    plan_id = plan.identifier(paths)
    report["planId"] = plan_id
    report["changes"] = plan.changes()
    report["roleOverrides"] = plan.overrides
    if args.apply and args.apply != plan_id:
        raise files.Blocked("Plan identifier does not match the current inputs. Preview again.")
    if args.dry_run or (plan.needs_approval() and not args.apply):
        report["status"] = "preview"
        return False
    return True


def mutate(args, paths, report):
    pending = files.read(transaction.pending_path(paths)) is not None
    if args.recover:
        if not pending:
            report["status"] = "unchanged"
            return 0
        with files.lock(paths.state):
            status = transaction.recover(paths)
        if status == "restored":
            raise transaction.Restored("Recovered a previous interrupted operation. Re-run your command.")
        report["status"] = "success" if status == "committed" else "unchanged"
        if status == "committed":
            report["checks"].append(commands.check("recovery", "PASS", "Finished recording the committed transaction."))
        return 0
    if pending:
        raise transaction.RecoveryRequired("A transaction needs recovery. Run ai-team install --recover.")
    if project_transaction.descriptor(paths)[0] is not None:
        raise transaction.RecoveryRequired("Recover the pending project transaction before changing installation state.")

    plan = commands.build_plan(args, paths)
    if not describe_plan(plan, args, paths, report):
        return 0
    expected_id = report["planId"]
    with files.lock(paths.state):
        if files.read(transaction.pending_path(paths)) is not None:
            raise transaction.RecoveryRequired("A pending transaction needs recovery.")
        if project_transaction.descriptor(paths)[0] is not None:
            raise transaction.RecoveryRequired("Recover the pending project transaction before changing installation state.")
        plan = commands.build_plan(args, paths)
        if plan is None or plan.identifier(paths) != expected_id:
            raise files.Blocked("Inputs changed while acquiring the lock. Preview again.")
        report["transactionId"] = commands.apply_plan(paths, plan, expected_id)
    report["status"] = "success"
    return 0


def show(report, as_json):
    if as_json:
        sys.stdout.buffer.write(config.encode(report))
        return
    print(f"{report['command']}: {report['status']}")
    if "activeVersion" in report:
        print(f"Active version: {report['activeVersion'] or '(none)'}")
    for item in report["checks"]:
        print(f"[{item['status']}] {item['id']}: {item['detail']}")
    for item in report.get("assets", []):
        print(f"[{item['status']}] {item['root']}/{item['path']} ({item['owner']})")
    for project in report.get("projects", []):
        status = "online" if project["online"] else "offline"
        root = f" {project['root']}" if "root" in project else ""
        print(f"[{status}] {project['displayName']} ({project['projectId']}){root}")
    for item in report["changes"]:
        version = f"/{item['version']}" if item["version"] else ""
        print(f"{item['action']} {item['root']}{version}/{item['path']}")
    for key, label in (("effectiveRules", "Effective root rules"), ("ruleProposal", "Suggested rules"),
                       ("projectId", "Project ID")):
        if report.get(key):
            print(f"{label}: {report[key]}")
    for path in report.get("nestedRules", []):
        print(f"Nested rules: {path}")
    for component in report.get("stack", []):
        print(f"[{component['kind']}] {component['root']}: {', '.join(component['evidence'])}")
    for line in report.get("ruleDiff", []):
        print(line)
    if report.get("findings"):
        print("Screening categories: " + ", ".join(report["findings"]))
    for key, label in (("candidateId", "Candidate"), ("entryId", "Entry"), ("artifact", "Local artifact")):
        if report.get(key):
            print(f"{label}: {report[key]}")
    if report.get("reviewedMarkdown"):
        print(report["reviewedMarkdown"], end="")
    if report.get("planId") and report["status"] == "preview":
        print(f"Plan: {report['planId']}")
    if report["transactionId"]:
        print(f"Transaction: {report['transactionId']}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = arguments(argv)
    except CliArgumentsError as error:
        candidates = ("install", "update", "doctor", "list", "uninstall", "init", "remove", "knowledge")
        report = {"command": next((arg for arg in argv if arg in candidates), "ai-team"),
                  "status": "invalid", "changes": [], "transactionId": None,
                  "checks": [commands.check("arguments", "FAIL", "Invalid arguments. See --help.")]}
        if "--json" in argv:
            show(report, True)
        elif "knowledge" in argv:
            print("ai-team knowledge: invalid arguments. See --help.", file=sys.stderr)
        else:
            print(f"ai-team: {error}", file=sys.stderr)
        return 2
    report = {"command": args.command, "status": "success", "checks": [], "changes": [],
              "transactionId": None}
    try:
        paths = config.Paths.current()
        if args.command == "knowledge":
            result = knowledge.run(args, paths, report)
        elif args.command in ("init", "remove"):
            result = projects.mutate(args, paths, report)
        elif args.command == "doctor":
            result = projects.doctor(args, paths, report)
            if result is None:
                result = commands.inspect_install(args, paths, report)
        elif args.command == "list":
            result = commands.inspect_install(args, paths, report)
        else:
            result = mutate(args, paths, report)
    except config.Invalid as error:
        result = 2
        report["checks"].append(commands.check("configuration", "FAIL", str(error)))
    except files.Blocked as error:
        result = 3
        report["checks"].append(commands.check("preflight", "BLOCKED", str(error)))
    except OSError:
        result = 3
        report["checks"].append(commands.check("filesystem", "BLOCKED", "A file operation was unavailable."))
    except transaction.Restored as error:
        result = 4
        report["checks"].append(commands.check("recovery", "FAIL", str(error)))
    except transaction.RecoveryRequired as error:
        result = 5
        report["checks"].append(commands.check("recovery", "BLOCKED", str(error)))
    if result:
        report["status"] = {2: "invalid", 3: "blocked", 4: "restored", 5: "recovery_required"}[result]
    show(report, args.json)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
