"""One preprovisioned native-root writer fence. No state or lock provisioning.

This module is copied byte-for-byte to ``core/production_admission.py`` by the
prepared overlay. All import aliases join the same process registry and Linux
flock. Its paths are trusted deployment constants, never MCP arguments.
"""
from __future__ import annotations

import contextlib
import functools
import os
from pathlib import Path
import stat
import sys
import threading
import time
import types

REGISTRY = "_hole_native_production_admission_v1"
LOCK_NAME = ".production-admission.lock"
DEFAULT_TIMEOUT = 30.0


class AdmissionError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _fresh_registry():
    return types.SimpleNamespace(pid=os.getpid(), mutex=threading.RLock(),
                                 local=threading.local(), fds=set())


_shared = sys.modules.setdefault(REGISTRY, _fresh_registry())


def _after_fork():
    # Never LOCK_UN an inherited OFD: that would unlock the parent's lock.
    for fd in tuple(_shared.fds):
        try: os.close(fd)
        except OSError: pass
    _shared.pid = os.getpid()
    _shared.mutex = threading.RLock()
    _shared.local = threading.local()
    _shared.fds = set()


if hasattr(os, "register_at_fork") and not getattr(_shared, "fork_registered", False):
    os.register_at_fork(after_in_child=_after_fork)
    _shared.fork_registered = True


def _root(native_root):
    path = Path(native_root).absolute()
    if path != path.resolve() or not path.is_dir():
        raise AdmissionError("admission_root_not_canonical")
    state = path / "state"
    if state.is_symlink() or not state.is_dir() or state.stat().st_mode & stat.S_IWOTH:
        raise AdmissionError("admission_state_directory_unsafe")
    return path


def _identity(path):
    try: st = path.lstat()
    except OSError: raise AdmissionError("admission_lock_not_provisioned") from None
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
            st.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
        raise AdmissionError("admission_lock_file_unsafe")
    return st.st_dev, st.st_ino


def _timeout(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.01 <= value <= 60:
        raise AdmissionError("admission_timeout_invalid")
    return float(value)


@contextlib.contextmanager
def hold(native_root, *, timeout=DEFAULT_TIMEOUT):
    """Hold before any native local mutex or store transaction, reentrant.

    Locks the existing fixed inode without creating/truncating/writing a file.
    An inode replacement while waiting fails closed. A nested different root
    fails instead of acquiring another store lock in an unknown order.
    """
    if sys.platform != "linux": raise AdmissionError("admission_requires_linux_flock")
    import fcntl
    timeout = _timeout(timeout)
    root = _root(native_root)
    deadline = time.monotonic() + timeout
    if not _shared.mutex.acquire(timeout=timeout): raise AdmissionError("admission_busy")
    fd = None
    locked = False
    try:
        held = getattr(_shared.local, "held", None)
        if held is not None:
            if held[0] != root: raise AdmissionError("admission_cross_root_nesting")
            if _identity(root / "state" / LOCK_NAME) != held[2]:
                raise AdmissionError("admission_lock_inode_changed")
            yield
            return
        path = root / "state" / LOCK_NAME
        identity = _identity(path)
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
        try: fd = os.open(path, flags)
        except OSError: raise AdmissionError("admission_lock_unavailable") from None
        _shared.fds.add(fd)
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != identity or not stat.S_ISREG(opened.st_mode):
            raise AdmissionError("admission_lock_inode_changed")
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0: raise AdmissionError("admission_busy") from None
                time.sleep(min(0.02, remaining))
        if _identity(path) != identity: raise AdmissionError("admission_lock_inode_changed")
        _shared.local.held = (root, fd, identity)
        try: yield
        finally: del _shared.local.held
    finally:
        if fd is not None:
            try:
                if locked: fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                _shared.fds.discard(fd)
                os.close(fd)
        _shared.mutex.release()


def writer_admission(native_root, *, timeout=DEFAULT_TIMEOUT):
    """Factory for ApprovalStore/authoring transactions; validation on entry."""
    fixed_root = Path(native_root).absolute()
    fixed_timeout = _timeout(timeout)
    return lambda: hold(fixed_root, timeout=fixed_timeout)


def source_root(source_file):
    source = Path(source_file).absolute()
    if source != source.resolve() or source.parent.name not in {"core", "dashboard"}:
        raise AdmissionError("admission_source_location_invalid")
    return source.parent.parent


def hold_for(source_file):
    return hold(source_root(source_file))


def serialized(source_file):
    """For ordinary short native writes; never decorate generator contexts."""
    root = source_root(source_file)
    def decorate(function):
        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            with hold(root): return function(*args, **kwargs)
        return wrapped
    return decorate


def context_locked(source_file):
    """Outermost decorator on an existing native @contextmanager."""
    root = source_root(source_file)
    def decorate(function):
        @functools.wraps(function)
        @contextlib.contextmanager
        def wrapped(*args, **kwargs):
            with hold(root):
                with function(*args, **kwargs) as value: yield value
        return wrapped
    return decorate


def held_for(native_root):
    """Boolean for a trusted cooperating writer; never returns a lock handle."""
    current = getattr(_shared.local, "held", None)
    return current is not None and current[0] == Path(native_root).absolute()
