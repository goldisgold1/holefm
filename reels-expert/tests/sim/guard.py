"""Safety guard for the whole-machine simulator (builder SIM, Nov 29).

Installed inside each scenario's child process BEFORE any machine module is imported:
  - a Python audit hook that refuses (raises) and records:
      * any file write / rename / delete / mkdir / chmod outside the sandbox root,
      * any network use (socket connect / bind / getaddrinfo / sendto),
      * any subprocess or exec, except getfacl / setfacl on a path inside the sandbox (autoloop._save keeps ACLs that way),
      * any sqlite3.connect outside the sandbox (the bridge queue DB at /var/lib/dot-bridge/queue.sqlite),
      * os.kill / os.system / os.fork-style process control;
  - reads of live state, secrets, the bridge, Self and other private places are refused too (recorded as "blocked reads": a read is
    not a real call, but the copy must never quietly pick up live data);
  - socket.socket / socket.create_connection are replaced with functions that raise (belt and braces).
Every refusal goes into VIOLATIONS (writes, network, subprocess, sqlite outside) or BLOCKED_READS, so a scenario whose code swallowed
the exception still fails loudly with the name of the call.
"""
from __future__ import annotations

import os
import socket
import sys
import traceback

VIOLATIONS: list = []
BLOCKED_READS: list = []
_STATE = {"root": None, "on": False, "allow_write": []}

LIVE_REPO = "/home/admin/reels-expert"
NO_READ = (
    LIVE_REPO + "/state", LIVE_REPO + "/secrets", LIVE_REPO + "/local.config", LIVE_REPO + "/.env", LIVE_REPO + "/core/state",
    "/var/lib/dot-bridge", "/opt/dot-bridge", "/etc/hole-mcp", "/opt/hole-mcp", "/home/reels", "/root", "/var/lib/holefm-drive",
    "/etc/holefm-health.json", "/opt/media-features", "/home/hole", "/var/lib/self", "/opt/self", "/home/admin/self",
    "/home/admin/.ssh", "/etc/shadow",
    "/opt/holeai",   # lights2-1202 C-LH38: HoleAI's data (chats) is never read by a test
)
SECRET_WORDS = (".env", "wake-hooks", "token", "secret", "cookie", "credential", "password", "apikey", "api_key", "slack")


class SimBlocked(PermissionError):
    pass


def _inside(path) -> bool:
    try:
        p = os.path.realpath(os.fsdecode(path))
    except Exception:  # noqa: BLE001
        return False
    roots = [_STATE["root"]] + list(_STATE["allow_write"])
    return any(r and (p == r or p.startswith(r.rstrip("/") + "/")) for r in roots)


def _caller() -> str:
    st = traceback.extract_stack(limit=12)[:-3]
    for fr in reversed(st):
        if "/tests/sim/" not in fr.filename and "importlib" not in fr.filename:
            return f"{os.path.basename(fr.filename)}:{fr.lineno} {fr.name}"
    return "?"


def _refuse(kind: str, what: str, read: bool = False):
    row = {"kind": kind, "what": str(what)[:300], "at": _caller()}
    (BLOCKED_READS if read else VIOLATIONS).append(row)
    raise SimBlocked(f"SIM BLOCKED {kind}: {str(what)[:200]}")


def _no_read(path: str) -> bool:
    p = os.path.realpath(path)
    if _inside(p):
        return False
    if any(p == x or p.startswith(x.rstrip("/") + "/") for x in NO_READ):
        return True
    low = os.path.basename(p).lower()
    return low.startswith("local.config") or low == ".env"


_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _hook(event: str, args):
    if not _STATE["on"]:
        return
    if event == "open":
        path, mode, flags = (list(args) + [None, None, None])[:3]
        if path is None or isinstance(path, int):
            return
        path = os.fsdecode(path)
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (isinstance(flags, int) and flags & _WRITE_FLAGS)
        if writing and not _inside(path) and not path.startswith("/dev/null"):
            _refuse("write", path)
        if not writing and _no_read(path):
            _refuse("read", path, read=True)
        return
    if event in ("os.rename", "os.replace", "os.link", "os.symlink", "shutil.copyfile", "shutil.copytree", "shutil.move"):
        for p in args[:2]:
            if isinstance(p, (str, bytes, os.PathLike)) and not _inside(p):
                _refuse(event, p)
        return
    if event in ("os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.truncate", "os.utime", "shutil.rmtree",
                 "os.removexattr", "os.setxattr"):
        p = args[0] if args else None
        if isinstance(p, (str, bytes, os.PathLike)) and not _inside(p):
            _refuse(event, p)
        return
    if event == "sqlite3.connect":
        p = os.fsdecode(args[0]) if args and isinstance(args[0], (str, bytes, os.PathLike)) else ""
        if p.startswith("file:"):
            p = p[5:].split("?", 1)[0]
        if p not in (":memory:", "") and not _inside(p):
            _refuse("sqlite3.connect", p)
        return
    if event in ("socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg"):
        _refuse(event, args[1] if len(args) > 1 else args)
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"):
        _refuse(event, args[0] if args else args)
    if event == "subprocess.Popen":
        exe, argv = args[0], list(args[1] or [])
        name = os.path.basename(os.fsdecode(exe or (argv[0] if argv else "")))
        if name in ("getfacl", "setfacl") and all(_inside(a) for a in argv[1:] if str(a).startswith("/")):
            return
        _refuse("subprocess", " ".join(str(a) for a in argv)[:200] or name)
    if event in ("os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.kill", "os.killpg", "os.fork", "os.forkpty", "pty.spawn"):
        _refuse(event, args)
    if event in ("urllib.Request",):
        _refuse("urllib.Request", args[0] if args else args)
    if event in ("http.client.connect", "ftplib.connect", "smtplib.connect", "poplib.connect", "imaplib.open", "nntplib.connect",
                 "telnetlib.Telnet.open", "webbrowser.open"):
        _refuse(event, args)


def _no_socket(*a, **k):
    _refuse("socket", f"create_connection{a[:1]}")


class _NoSocket(socket.socket):
    def __init__(self, *a, **k):   # noqa: D401  the simulator never opens a socket
        _refuse("socket", f"socket.socket{a[:2]}")


_INSTALLED = {"v": False}


def install(root: str, allow_write=()) -> None:
    """Point the guard at the sandbox root and switch it on (once per process; audit hooks cannot be removed)."""
    _STATE["root"] = os.path.realpath(root)
    _STATE["allow_write"] = [os.path.realpath(a) for a in allow_write]
    if not _INSTALLED["v"]:
        sys.addaudithook(_hook)
        import ssl, http.client, urllib.request  # noqa: F401  loaded before the swap (they subclass socket.socket)
        socket.socket = _NoSocket
        socket.create_connection = _no_socket
        socket.socketpair = _no_socket
        _INSTALLED["v"] = True
    _STATE["on"] = True


def off() -> None:
    _STATE["on"] = False


def on() -> None:
    _STATE["on"] = True


def assert_inside(paths) -> list:
    """Every path the code will write must resolve inside the sandbox. Returns the offenders (empty = fine)."""
    return [str(p) for p in paths if not _inside(p)]
