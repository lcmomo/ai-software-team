"""Targeted Windows ACL checks for the native installer, plus the POSIX lock boundary."""

from contextlib import nullcontext
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

from installer.ai_team import files


ROOT = Path(__file__).resolve().parents[1]
ACE_FULL = 0x001F01FF
ACE_READ_EXECUTE = 0x001200A9
SYSTEM = "S-1-5-18"
ADMINISTRATORS = "S-1-5-32-544"
BROAD = ("S-1-1-0", "S-1-5-11", "S-1-5-32-545")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="requires native Windows ACLs")


class SecurityAttributes(ct.Structure):
    _fields_ = [("length", wt.DWORD), ("descriptor", ct.c_void_p), ("inherit", wt.BOOL)]


class Luid(ct.Structure):
    _fields_ = [("low", wt.DWORD), ("high", wt.LONG)]


class AccessRequest(ct.Structure):
    _fields_ = [
        ("desired", wt.DWORD), ("principal", ct.c_void_p), ("objects", ct.c_void_p),
        ("object_count", wt.DWORD), ("optional", ct.c_void_p),
    ]


class AccessReply(ct.Structure):
    _fields_ = [
        ("length", wt.DWORD), ("granted", ct.POINTER(wt.DWORD)),
        ("sacl", ct.POINTER(wt.DWORD)), ("error", ct.POINTER(wt.DWORD)),
    ]


def native(dll, name, restype, *argtypes):
    function = getattr(ct.WinDLL(dll, use_last_error=True), name)
    function.restype = restype
    function.argtypes = argtypes
    return function


def need(success):
    if not success:
        raise ct.WinError(ct.get_last_error())


def current_sid():
    """Read the test process's actual token SID."""
    pointer = ct.c_void_p
    handle = wt.HANDLE()
    size = wt.DWORD()
    value = wt.LPWSTR()
    current = native("kernel32", "GetCurrentProcess", wt.HANDLE)
    open_token = native("advapi32", "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD, ct.POINTER(wt.HANDLE))
    token_info = native("advapi32", "GetTokenInformation", wt.BOOL, wt.HANDLE, wt.DWORD, pointer,
                        wt.DWORD, ct.POINTER(wt.DWORD))
    stringify = native("advapi32", "ConvertSidToStringSidW", wt.BOOL, pointer, ct.POINTER(wt.LPWSTR))
    close = native("kernel32", "CloseHandle", wt.BOOL, wt.HANDLE)
    free = native("kernel32", "LocalFree", pointer, pointer)
    need(open_token(current(), 8, ct.byref(handle)))
    try:
        token_info(handle, 1, None, 0, ct.byref(size))
        buffer = ct.create_string_buffer(size.value)
        need(token_info(handle, 1, buffer, size, ct.byref(size)))
        sid = ct.cast(buffer, ct.POINTER(pointer))[0]
        need(stringify(sid, ct.byref(value)))
        return value.value
    finally:
        if value:
            free(ct.cast(value, pointer))
        close(handle)


def new_fixture_directory(path, user, *, broad=False, inherit_broad=True):
    """Create only a new synthetic parent, never an installer-owned directory."""
    pointer = ct.c_void_p
    convert = native("advapi32", "ConvertStringSecurityDescriptorToSecurityDescriptorW", wt.BOOL,
                     wt.LPCWSTR, wt.DWORD, ct.POINTER(pointer), ct.POINTER(wt.DWORD))
    create = native("kernel32", "CreateDirectoryW", wt.BOOL, wt.LPCWSTR, ct.POINTER(SecurityAttributes))
    free = native("kernel32", "LocalFree", pointer, pointer)
    descriptor = pointer()
    sddl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{user})"
    if broad:
        flags = "OICI" if inherit_broad else ""
        sddl += f"(A;{flags};0x{ACE_READ_EXECUTE:x};;;AU)"
    need(convert(sddl, 1, ct.byref(descriptor), None))
    try:
        attributes = SecurityAttributes(ct.sizeof(SecurityAttributes), descriptor, False)
        need(create(str(path), ct.byref(attributes)))
    finally:
        free(descriptor)


def acl_record(path, user):
    """Read the native descriptor and ask Authz for the scoped effective access masks."""
    pointer = ct.c_void_p
    get_sd = native("advapi32", "GetNamedSecurityInfoW", wt.DWORD, wt.LPWSTR, wt.DWORD, wt.DWORD,
                    pointer, pointer, pointer, pointer, ct.POINTER(pointer))
    control = native("advapi32", "GetSecurityDescriptorControl", wt.BOOL, pointer,
                     ct.POINTER(wt.WORD), ct.POINTER(wt.DWORD))
    stringify = native("advapi32", "ConvertSecurityDescriptorToStringSecurityDescriptorW", wt.BOOL,
                       pointer, wt.DWORD, wt.DWORD, ct.POINTER(wt.LPWSTR), ct.POINTER(wt.DWORD))
    sid_string = native("advapi32", "ConvertStringSidToSidW", wt.BOOL, wt.LPCWSTR, ct.POINTER(pointer))
    resource = native("authz", "AuthzInitializeResourceManager", wt.BOOL, wt.DWORD, pointer, pointer,
                      pointer, wt.LPCWSTR, ct.POINTER(pointer))
    context = native("authz", "AuthzInitializeContextFromSid", wt.BOOL, wt.DWORD, pointer, pointer,
                     pointer, Luid, pointer, ct.POINTER(pointer))
    actual_token = native("authz", "AuthzInitializeContextFromToken", wt.BOOL, wt.DWORD, wt.HANDLE,
                          pointer, pointer, Luid, pointer, ct.POINTER(pointer))
    current = native("kernel32", "GetCurrentProcess", wt.HANDLE)
    open_token = native("advapi32", "OpenProcessToken", wt.BOOL, wt.HANDLE, wt.DWORD, ct.POINTER(wt.HANDLE))
    close = native("kernel32", "CloseHandle", wt.BOOL, wt.HANDLE)
    access = native("authz", "AuthzAccessCheck", wt.BOOL, wt.DWORD, pointer, ct.POINTER(AccessRequest),
                    pointer, pointer, ct.POINTER(pointer), wt.DWORD, ct.POINTER(AccessReply),
                    ct.POINTER(pointer))
    free = native("kernel32", "LocalFree", pointer, pointer)
    free_context = native("authz", "AuthzFreeContext", wt.BOOL, pointer)
    free_manager = native("authz", "AuthzFreeResourceManager", wt.BOOL, pointer)

    def rights(client):
        mask, error = wt.DWORD(), wt.DWORD()
        request = AccessRequest(0x02000000, None, None, 0, None)  # MAXIMUM_ALLOWED
        reply = AccessReply(1, ct.pointer(mask), None, ct.pointer(error))
        need(access(0, client, ct.byref(request), None, descriptor, None, 0, ct.byref(reply), None))
        return {"mask": mask.value, "hex": f"0x{mask.value:08X}", "error": error.value}

    descriptor, manager = pointer(), pointer()
    output = wt.LPWSTR()
    flags, revision = wt.WORD(), wt.DWORD()
    token = wt.HANDLE()
    result = get_sd(str(path), 1, 5, None, None, None, None, ct.byref(descriptor))  # owner and DACL
    if result:
        raise ct.WinError(result)
    try:
        need(control(descriptor, ct.byref(flags), ct.byref(revision)))
        need(stringify(descriptor, 1, 5, ct.byref(output), None))
        need(resource(1, None, None, None, "ACL product test", ct.byref(manager)))  # no audit
        grants = {}
        for sid in (user, SYSTEM, ADMINISTRATORS, *BROAD):
            binary, client = pointer(), pointer()
            need(sid_string(sid, ct.byref(binary)))
            try:
                need(context(2, binary, manager, None, Luid(), None, ct.byref(client)))  # SID-only
                grants[sid] = rights(client)
            finally:
                if client:
                    free_context(client)
                free(binary)
        need(open_token(current(), 8, ct.byref(token)))
        client = pointer()
        need(actual_token(0, token, manager, None, Luid(), None, ct.byref(client)))
        try:
            grants["actual-token"] = rights(client)
        finally:
            free_context(client)
        info = path.stat()
        return {"path": str(path), "sddl": output.value, "daclProtected": bool(flags.value & 0x1000),
                "controlFlags": flags.value, "grants": grants,
                "creationNs": info.st_ctime_ns, "lastWriteNs": info.st_mtime_ns}
    finally:
        if output:
            free(ct.cast(output, pointer))
        if token:
            close(token)
        if manager:
            free_manager(manager)
        free(descriptor)


def fixture_tree(path):
    return {item.relative_to(path).as_posix(): {
        "sha256": None if item.is_dir() else sha256(item.read_bytes()).hexdigest(),
        "creationNs": item.stat().st_ctime_ns, "lastWriteNs": item.stat().st_mtime_ns,
    } for item in sorted(path.rglob("*"))}


def run_native_install(tmp_path, *, broad=False, inherit_broad=True, unprotected_residue=False):
    sid = current_sid()
    sandbox = tmp_path / "sandbox"
    new_fixture_directory(sandbox, sid)
    home = sandbox / "synthetic user"
    new_fixture_directory(home, sid, broad=broad, inherit_broad=inherit_broad)
    for name in ("engine", "bin", "temp", "appdata/roaming", "appdata/local", "appdata/program"):
        (home / name).mkdir(parents=True)
    (home / "bin/codex.cmd").write_bytes(b"@echo codex-cli 0.169.1\r\n")
    marker = home / "engine/config.toml"
    marker.write_bytes(b"# synthetic existing configuration\n")
    configuration = marker.read_bytes()
    team, state = home / ".ai-team", home / ".ai-team/state"
    assert not team.exists()
    if unprotected_residue:
        state.mkdir(parents=True)
    initial_state = acl_record(state, sid) if unprotected_residue else None
    environment = {key: os.environ[key] for key in ("SystemRoot", "WINDIR")}
    system = Path(environment["SystemRoot"]) / "System32"
    environment.update(
        HOME=str(home), USERPROFILE=str(home), HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):],
        CODEX_HOME=str(home / "engine"), APPDATA=str(home / "appdata/roaming"),
        LOCALAPPDATA=str(home / "appdata/local"), PROGRAMDATA=str(home / "appdata/program"),
        TEMP=str(home / "temp"), TMP=str(home / "temp"), TMPDIR=str(home / "temp"),
        COMSPEC=str(system / "cmd.exe"), PATH=os.pathsep.join((str(home / "bin"), str(system))),
        PATHEXT=".COM;.EXE;.BAT;.CMD", AI_TEAM_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1", PYTHONUTF8="1", POWERSHELL_TELEMETRY_OPTOUT="1", POWERSHELL_UPDATECHECK="Off",
    )
    shell = os.environ.get("AI_TEAM_ACL_TEST_POWERSHELL") or shutil.which("pwsh.exe") or shutil.which("powershell.exe")
    if not shell:
        pytest.skip("PowerShell is unavailable for the native Windows installer")
    assert Path(shell).is_absolute()
    argv = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
            str(ROOT / "installer/ai-team.ps1"), "install", "--json"]
    before = fixture_tree(home)
    before_acl = acl_record(home, sid)
    start = datetime.now().astimezone().isoformat()
    result = subprocess.run(argv, cwd=sandbox, env=environment, capture_output=True, encoding="utf-8", timeout=60)
    end = datetime.now().astimezone().isoformat()
    evidence = {
        "argv": argv, "cwd": str(sandbox), "processEnvironment": environment, "start": start, "end": end,
        "exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr, "userSid": sid,
        "before": before, "after": fixture_tree(home), "beforeHome": before_acl,
        "afterHome": acl_record(home, sid), "beforeState": initial_state,
    }
    for key, directory in (("team", team), ("state", state)):
        if directory.is_dir():
            evidence[key] = acl_record(directory, sid)
    (tmp_path / "acl-native-result.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return result, evidence, team, state, marker, configuration


def assert_private(record, user):
    assert record["daclProtected"], record
    assert "(A;OICI;FA;;;SY)" in record["sddl"]
    assert "(A;OICI;FA;;;BA)" in record["sddl"]
    assert f"(A;OICI;FA;;;{user})" in record["sddl"]
    assert record["sddl"].count("(A;") == 3
    for sid in (user, SYSTEM, ADMINISTRATORS, "actual-token"):
        assert record["grants"][sid]["mask"] == ACE_FULL
    for sid in BROAD:
        assert record["grants"][sid]["mask"] == 0
        assert record["grants"][sid]["error"] == 5


@WINDOWS
def test_native_creates_protected_team_and_state(tmp_path):
    result, proof, team, state, _, _ = run_native_install(tmp_path, broad=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["status"] == "success"
    assert team.is_dir() and state.is_dir()
    for record in (proof["team"], proof["state"]):
        assert_private(record, proof["userSid"])
    assert (state / "lock").is_file()
    assert (state / "install.json").is_file()
    assert not (state / "transactions/pending.json").exists()


@WINDOWS
def test_native_rejects_broad_acl_with_original_residue(tmp_path):
    result, proof, team, state, marker, original = run_native_install(tmp_path, broad=True)
    assert result.returncode == 3, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "blocked" and report["transactionId"] is None
    assert any(check["id"] == "preflight" and
               check["detail"] == f"Broad account group can access the private directory: {state}"
               for check in report["checks"])
    assert team.is_dir() and state.is_dir()
    assert list(team.iterdir()) == [state]
    assert not list(state.iterdir())
    assert proof["state"]["grants"]["S-1-5-11"]["mask"] == ACE_READ_EXECUTE
    assert marker.read_bytes() == original
    for name, prior in proof["before"].items():
        if prior["sha256"] is not None:
            assert proof["after"][name]["sha256"] == prior["sha256"]


@WINDOWS
def test_native_allows_parent_only_read_ace(tmp_path):
    result, proof, _, _, _, _ = run_native_install(tmp_path, broad=True, inherit_broad=False)
    assert proof["beforeHome"]["grants"]["S-1-5-11"]["mask"] == ACE_READ_EXECUTE
    assert result.returncode == 0, result.stdout + result.stderr
    for record in (proof["team"], proof["state"]):
        assert_private(record, proof["userSid"])


@WINDOWS
def test_native_retry_refuses_unprotected_uninitialized_residue(tmp_path):
    result, proof, team, state, marker, original = run_native_install(tmp_path, unprotected_residue=True)
    assert not proof["beforeState"]["daclProtected"]
    assert result.returncode == 3, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "blocked" and report["transactionId"] is None
    assert any("protected DACL" in check["detail"] and str(team) in check["detail"] for check in report["checks"])
    assert proof["state"]["sddl"] == proof["beforeState"]["sddl"]
    assert list(team.iterdir()) == [state]
    assert not list(state.iterdir())
    assert marker.read_bytes() == original


def test_posix_lock_keeps_existing_permission_flow(tmp_path):
    state = tmp_path / ".ai-team/state"
    order = Mock()
    order.lock_file.return_value = nullcontext()
    with patch.multiple(files, os=SimpleNamespace(name="posix"), mkdirs=order.mkdirs,
                        ensure_private=order.ensure_private, lock_file=order.lock_file,
                        mkdir_windows_private=order.mkdir_windows_private):
        with files.lock(state):
            order.entered()
    assert order.mock_calls == [
        call.mkdirs(state), call.ensure_private(state), call.lock_file(state / "lock"), call.entered(),
    ]

