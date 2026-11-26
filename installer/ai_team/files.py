"""Filesystem primitives shared by planning, publication and recovery."""

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata


class Blocked(Exception):
    """A local conflict prevented safe execution."""


class _BroadWindowsAcl(Blocked):
    """A Windows directory grants access to a broad account group."""


_staging_context = ContextVar("staging_context", default=(None, None, False))


@contextmanager
def staging(transaction_id, directory=None, *, project_public=False):
    token = _staging_context.set((transaction_id, directory, project_public))
    try:
        yield
    finally:
        _staging_context.reset(token)


def staged_path(path, transaction_id, directory=None):
    return (directory or path.parent) / f".ai-team-{transaction_id}-{digest(os.fsencode(str(path)))[:20]}"


def recover_staging(path, transaction_id, *expected, directory=None):
    """Settle an interrupted hard-link publication using journal evidence."""
    temp = staged_path(path, transaction_id, directory)
    if inspect(temp.parent, directory=True) is None:
        return
    temp_info = checked_stat(temp)
    if temp_info is None:
        return
    target_info = checked_stat(path)
    if not stat.S_ISREG(temp_info.st_mode) or temp_info.st_nlink > 2:
        raise Blocked(f"Unexpected staging file: {temp}")
    if temp_info.st_nlink == 2:
        if (target_info is None or
                (target_info.st_dev, target_info.st_ino) != (temp_info.st_dev, temp_info.st_ino)
                or not any(content is not None and temp.read_bytes() == content for content in expected)):
            raise Blocked(f"Unexpected linked staging file: {temp}")
    # A singly linked temp file belongs only to the journal's unpublished staging area.
    temp.unlink()
    sync_dir(temp.parent)


def digest(content):
    return sha256(content).hexdigest() if content is not None else None


def folded(name):
    return unicodedata.normalize("NFC", name).casefold()


def checked_stat(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise Blocked(f"Linked path: {path}")
    return info


def inspect(path, *, directory=False):
    """Check each component without following symlinks or Windows reparse points."""
    current = Path(path.anchor)
    for index, part in enumerate(path.parts[1:], 1):
        matches = [
            entry.name for entry in current.iterdir() if folded(entry.name) == folded(part)
        ]
        if matches and matches != [part]:
            raise Blocked(f"Case or Unicode path collision: {current / part}")
        current /= part
        info = checked_stat(current)
        if info is None:
            return None
        if directory or index < len(path.parts) - 1:
            if not stat.S_ISDIR(info.st_mode):
                raise Blocked(f"Expected a directory: {current}")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Blocked(f"Expected an unlinked regular file: {current}")
    return info if len(path.parts) > 1 else checked_stat(current)


def canonical_directory(path):
    if os.name != "nt":
        inspect(path, directory=True)
        return path
    current = Path(path.anchor.upper())
    for index, part in enumerate(path.parts[1:], 1):
        matches = [entry.name for entry in current.iterdir() if folded(entry.name) == folded(part)]
        if len(matches) > 1:
            raise Blocked(f"Case or Unicode path collision: {current / part}")
        current /= matches[0] if matches else part
        info = checked_stat(current)
        if info is None:
            return current.joinpath(*path.parts[index + 1:])
        if not stat.S_ISDIR(info.st_mode):
            raise Blocked(f"Expected a directory: {current}")
    return current


def read(path, *, limit=None):
    info = inspect(path)
    if info is None:
        return None
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_nlink) != (info.st_dev, info.st_ino, 1):
            raise Blocked(f"File changed while opening: {path}")
        if limit is None:
            return stream.read()
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise Blocked("File exceeds the size limit.")
        return data


def missing_dirs(path):
    pending = []
    while inspect(path, directory=True) is None:
        pending.append(path)
        path = path.parent
    return pending


def sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def mkdirs(path, mode=0o700):
    for directory in reversed(missing_dirs(path)):
        try:
            directory.mkdir(mode=mode)
        except FileExistsError:
            if inspect(directory, directory=True) is None:
                raise
        sync_dir(directory.parent)


def ensure_private(path):
    info = inspect(path, directory=True)
    if info is None:
        return
    if os.name == "nt":
        check_windows_acl(path)
    elif info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Blocked(f"Private directory must belong to the account and use mode 0700: {path}")


def mkdir_private(path):
    if inspect(path, directory=True) is None:
        mkdirs(path.parent)
        if os.name == "nt":
            mkdir_windows_private(path)
        else:
            path.mkdir(mode=0o700)
        sync_dir(path.parent)
    ensure_private(path)


def mkdir_windows_private(path):
    """Create a protected directory even when its project parent is shared."""
    with _windows_private_descriptor() as descriptor:
        _create_windows_private(path, descriptor)


@contextmanager
def _windows_private_descriptor():
    import ctypes
    from ctypes import wintypes

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.LocalFree.argtypes = (pointer,)
    kernel.LocalFree.restype = pointer
    security.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    security.GetTokenInformation.argtypes = (wintypes.HANDLE, wintypes.DWORD, pointer,
                                             wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    security.ConvertSidToStringSidW.argtypes = (pointer, ctypes.POINTER(wintypes.LPWSTR))
    security.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(pointer), pointer
    )
    token, sid, descriptor = wintypes.HANDLE(), wintypes.LPWSTR(), pointer()
    try:
        if not security.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        length = wintypes.DWORD()
        security.GetTokenInformation(token, 1, None, 0, ctypes.byref(length))
        buffer = ctypes.create_string_buffer(length.value)
        if not security.GetTokenInformation(token, 1, buffer, length, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        user_sid = ctypes.cast(buffer, ctypes.POINTER(pointer))[0]
        if not security.ConvertSidToStringSidW(user_sid, ctypes.byref(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        acl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{sid.value})"
        if not security.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            acl, 1, ctypes.byref(descriptor), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        yield descriptor
    finally:
        if descriptor:
            kernel.LocalFree(descriptor)
        if sid:
            kernel.LocalFree(ctypes.cast(sid, pointer))
        if token:
            kernel.CloseHandle(token)


def _create_windows_private(path, descriptor):
    import ctypes
    from ctypes import wintypes

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("descriptor", ctypes.c_void_p),
                    ("inherit_handle", wintypes.BOOL)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateDirectoryW
    create.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(SecurityAttributes))
    create.restype = wintypes.BOOL
    attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
    if not create(str(path), ctypes.byref(attributes)):
        raise ctypes.WinError(ctypes.get_last_error())


def check_windows_acl(path, *, expected_descriptor=None, inheritance_depth=0):
    """Reject missing DACLs and access granted to broad machine groups."""
    import ctypes
    from ctypes import wintypes

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    local = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    security.GetNamedSecurityInfoW.argtypes = (
        wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
        pointer, pointer, ctypes.POINTER(pointer), pointer, ctypes.POINTER(pointer),
    )
    security.GetNamedSecurityInfoW.restype = wintypes.DWORD
    security.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
        pointer, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), pointer,
    )
    security.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    security.GetSecurityDescriptorControl.argtypes = (
        pointer, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.DWORD),
    )
    security.GetSecurityDescriptorControl.restype = wintypes.BOOL
    local.LocalFree.argtypes = (pointer,)
    local.LocalFree.restype = pointer
    dacl, descriptor = pointer(), pointer()
    acl_string = wintypes.LPWSTR()
    expected_string = wintypes.LPWSTR()
    status = security.GetNamedSecurityInfoW(str(path), 1, 4, None, None, ctypes.byref(dacl),
                                            None, ctypes.byref(descriptor))
    if status:
        raise Blocked(f"Unable to verify the private directory permissions: {path}")
    try:
        if not dacl or not security.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, 4, ctypes.byref(acl_string), None
        ):
            raise Blocked(f"Private directory has no verifiable access controls: {path}")
        aces = re.findall(r"\(([^()]*)\)", acl_string.value)
        broad = {"WD", "AU", "BU", "AN", "BG", "DU", "S-1-1-0",
                 "S-1-5-11", "S-1-5-32-545", "S-1-5-7", "S-1-5-32-546"}
        for ace in aces:
            fields = ace.split(";")
            if len(fields) < 6 or fields[0] not in ("A", "OA", "XA", "ZA"):
                continue
            flags, right, trustee = fields[1], fields[2], fields[5]
            if inheritance_depth:
                # OI can reach a directory as inherit-only. NP stops propagation
                # beyond the first child and prevents OI-only inheritance there.
                if "NP" in flags:
                    if inheritance_depth != 1 or "CI" not in flags:
                        continue
                elif "CI" not in flags and "OI" not in flags:
                    continue
            mask = int(right, 16) if right.startswith("0x") else None
            # Directory traverse and synchronization alone do not expose contents.
            if trustee in broad and (mask is None or mask & 0xF00F019F):
                raise _BroadWindowsAcl(f"Broad account group can access the private directory: {path}")
        if expected_descriptor is not None:
            control, revision = wintypes.WORD(), wintypes.DWORD()
            if not security.GetSecurityDescriptorControl(
                descriptor, ctypes.byref(control), ctypes.byref(revision)
            ) or not control.value & 0x1000:  # SE_DACL_PROTECTED
                raise Blocked(f"Private installation directory has no verifiable protected DACL: {path}")
            if not security.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                expected_descriptor, 1, 4, ctypes.byref(expected_string), None
            ) or sorted(aces) != sorted(re.findall(r"\(([^()]*)\)", expected_string.value)):
                raise Blocked(f"Private installation directory permissions differ from the requested DACL: {path}")
    finally:
        if expected_string:
            local.LocalFree(ctypes.cast(expected_string, pointer))
        if acl_string:
            local.LocalFree(ctypes.cast(acl_string, pointer))
        local.LocalFree(descriptor)


def publish(path, expected_bytes, new_bytes):
    """Publish one file after checking its preimage."""
    if read(path) != expected_bytes:
        raise Blocked(f"File changed before write: {path}")
    if expected_bytes == new_bytes:
        return
    if new_bytes is None:
        path.unlink()
        sync_dir(path.parent)
        return

    mkdirs(path.parent)
    transaction_id, staging_directory, project_public = _staging_context.get()
    mode = 0o600
    if project_public and os.name != "nt":
        mode = stat.S_IMODE(path.stat().st_mode) & 0o777 if expected_bytes is not None else 0o666
    if transaction_id is None:
        fd, temp_name = tempfile.mkstemp(prefix=".ai-team-publish-", dir=path.parent)
        temp = Path(temp_name)
    else:
        temp = staged_path(path, transaction_id, staging_directory)
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode)
    try:
        with os.fdopen(fd, "wb") as stream:
            if transaction_id is None and project_public and os.name != "nt":
                os.fchmod(stream.fileno(), mode & stat.S_IMODE(path.parent.stat().st_mode))
            stream.write(new_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        if read(path) != expected_bytes:
            raise Blocked(f"File changed before publish: {path}")
        if project_public and os.name == "nt" and expected_bytes is not None:
            replace_windows_file(path, temp)
        elif expected_bytes is not None:
            if project_public:
                temp.chmod(mode)
            temp.replace(path)
        elif os.name == "nt":
            temp.rename(path)  # Windows rename fails if the target already exists.
        elif transaction_id is None:
            # Private metadata is published under the per-user lock, with a rechecked preimage.
            temp.replace(path)
        else:
            os.link(temp, path)
            temp.unlink()
        sync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def replace_windows_file(path, source):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    replace = kernel.ReplaceFileW
    replace.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                        ctypes.c_void_p, ctypes.c_void_p)
    if not replace(str(path), str(source), None, 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


def _mkdir_windows_state(state):
    missing = missing_dirs(state)
    team = state.parent
    if len(missing) > 2:
        raise Blocked(f"Account directory is unavailable: {team.parent}")
    if not missing and any(inspect(state / marker) is not None for marker in (
        "identity.json", "install.json", "transactions/pending.json", "project-pending.json",
    )):
        # Existing deployments use their original ACLs and normal state validation.
        # A completed uninstall can leave the identity without a manifest.
        check_windows_acl(team)
        return
    if len(missing) == 2:
        try:
            check_windows_acl(team.parent, inheritance_depth=len(missing))
        except _BroadWindowsAcl:
            # Preserve the refusal and empty-directory residue for an unsafe parent.
            mkdirs(state)
            ensure_private(state)
            raise
    with _windows_private_descriptor() as descriptor:
        for directory in (team, state):
            if directory in missing:
                _create_windows_private(directory, descriptor)
            if inspect(directory, directory=True) is None:
                raise Blocked(f"Private installation directory could not be verified: {directory}")
            check_windows_acl(directory, expected_descriptor=descriptor)


@contextmanager
def lock(state):
    if os.name == "nt":
        _mkdir_windows_state(state)
    else:
        mkdirs(state)
    ensure_private(state)
    with lock_file(state / "lock"):
        yield


@contextmanager
def lock_file(path):
    info = inspect(path)
    with path.open("a+b") as stream:
        opened = os.fstat(stream.fileno())
        current = inspect(path)
        if (
            current is None
            or (opened.st_dev, opened.st_ino, opened.st_nlink) !=
            (current.st_dev, current.st_ino, 1)
            or info is not None and (info.st_dev, info.st_ino) != (opened.st_dev, opened.st_ino)
        ):
            raise Blocked(f"Lock file changed while opening: {path}")
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise Blocked("Another AI Software Team operation holds the lock.") from error
        else:
            import fcntl

            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise Blocked("Another AI Software Team operation holds the lock.") from error
        yield
