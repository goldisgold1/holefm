"""Every outside service, faked at the function boundary (the machine's own code is never edited).

  FakeSubprocess   subprocess.run / Popen / check_output / call: a short table of read-only commands gets a canned answer and is
                   logged as a fake call; anything else is a VIOLATION (recorded, raised) so a scenario that shells out fails loudly.
  FakeZernio       reel_post._call / _upload: Instagram posting through Zernio. Records every post it accepted (the ledger the
                   "never posted twice" invariant reads). Modes: ok, http_error, no_reply.
  media_gate stub  core/media_gate.py is root-only (mode 600) and the simulator runs as admin, so a stub module stands in.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import types

import guard

FAKE_CALLS: list = []
NOT_MEDIA_TOOL: set = set()


class _CP(subprocess.CompletedProcess):
    pass


_REAL_SP = {"run": subprocess.run, "Popen": subprocess.Popen, "check_output": subprocess.check_output, "call": subprocess.call,
            "check_call": subprocess.check_call}


def _argv(a, k):
    args = a[0] if a else k.get("args")
    if isinstance(args, (str, bytes)):
        return str(args).split()
    return [str(x) for x in (args or [])]


def _answer(argv: list):
    """(stdout, returncode) for a command the simulator fakes, or None = not allowed."""
    if not argv:
        return None
    name = argv[0].rsplit("/", 1)[-1]
    if name in ("getfacl", "setfacl"):
        return ("", 0) if all(guard._inside(x) for x in argv[1:] if x.startswith("/")) else None
    if name == "systemctl" and len(argv) > 1 and argv[1] == "list-units":
        return ("", 0)
    if name == "systemctl" and len(argv) > 1 and argv[1] in ("is-active", "show", "status", "is-enabled"):
        return ("active\n" if argv[1] == "is-active" else "ActiveState=active\n", 0)
    if name == "zernio" and len(argv) > 1 and argv[1].startswith("analytics:"):
        return ('{"data": [], "posts": [], "pagination": {"pages": 1}}', 0)
    if name in ("ffprobe",):
        return ("1080x1920\n", 0)
    if "yt_dlp" in argv:
        return ('"a fake source caption #sim"\n', 0)
    return None


def _fake_run(*a, **k):
    argv = _argv(a, k)
    ans = _answer(argv)
    if ans is None:
        guard._refuse("subprocess", " ".join(argv)[:200])
    FAKE_CALLS.append({"call": " ".join(argv)[:160]})
    out, rc = ans
    text = k.get("text") or k.get("universal_newlines") or k.get("encoding")
    return _CP(argv, rc, out if text else out.encode(), "" if text else b"")


def _fake_check_output(*a, **k):
    r = _fake_run(*a, **k)
    return r.stdout


def _fake_call(*a, **k):
    return _fake_run(*a, **k).returncode


def _fake_popen(*a, **k):
    argv = _argv(a, k)
    guard._refuse("subprocess.Popen", " ".join(argv)[:200])


def install_subprocess() -> None:
    subprocess.run = _fake_run
    subprocess.check_output = _fake_check_output
    subprocess.call = _fake_call
    subprocess.check_call = _fake_call
    subprocess.Popen = _fake_popen


class FakeZernio:
    """Zernio / Instagram. One ledger row per post it accepted."""

    def __init__(self, now=None):
        self.now = now or (lambda: None)
        self.ledger: list = []
        self.mode = "ok"          # ok | http_error | no_reply
        self.uploads = 0
        self.n = 0

    def call(self, method, path, body=None, idem=""):
        if path.startswith("/posts") and method == "POST":
            if self.mode == "no_reply":
                raise TimeoutError("fake Zernio: no reply")
            if self.mode == "http_error":
                return 500, {"error": "fake Zernio 500"}
            self.n += 1
            meta = (body or {}).get("metadata") or {}
            code = "SIM" + hashlib.md5(f"{meta.get('rv_id')}{meta.get('ec_id')}{self.n}".encode()).hexdigest()[:8]
            pid = hashlib.md5(code.encode()).hexdigest()[:24]
            row = {"post_id": pid, "code": code, "ec_id": meta.get("ec_id"), "rv_id": meta.get("rv_id"), "test_id": meta.get("test_id"),
                   "account": ((body or {}).get("platforms") or [{}])[0].get("accountId"), "idem": idem,
                   "media": ((body or {}).get("mediaItems") or [{}])[0].get("url"), "at": self.now()}
            self.ledger.append(row)
            return 201, {"post": {"_id": pid, "platforms": [{"platform": "instagram", "status": "published",
                                                              "platformPostUrl": f"https://www.instagram.com/reel/{code}/"}]}}
        if method == "GET" and path.startswith("/posts/"):
            pid = path.rsplit("/", 1)[-1]
            row = next((r for r in self.ledger if r["post_id"] == pid), None)
            if not row:
                return 404, {"error": "fake Zernio: no such post"}
            return 200, {"post": {"_id": pid, "publishedAt": row.get("at"), "platforms": [{"platform": "instagram", "status": "published",
                                                                                      "platformPostUrl": f"https://www.instagram.com/reel/{row['code']}/"}]}}
        if method == "GET":
            return 200, {"posts": []}
        return 200, {}

    def upload(self, path):
        self.uploads += 1
        return f"https://fake-zernio.invalid/media/{hashlib.md5(str(path).encode()).hexdigest()[:12]}.mp4"


def media_gate_stub(state_dir) -> types.ModuleType:
    """Stand-in for the root-only core/media_gate.py: a file passes when the world says the media tool made it (default yes)."""
    m = types.ModuleType("media_gate")
    m.__file__ = "<sim stub media_gate>"
    m.MSG = "not from the media tool (sha not in media-folders/output)"
    m.MSG_SWITCH = "media gate: switch file missing"
    m.MSG_BOTH = "not the media tool's BOTH version"
    m.SW = state_dir / "media_gate.json"
    m._output_sha = lambda out, rw=None, rp=None: hashlib.sha256(str(out).encode()).hexdigest()

    def check_output(out, rw=None, rp=None, _seen=()):
        return m.MSG if str(out) in NOT_MEDIA_TOOL else None

    m.check_output = check_output
    m.switch_unset = lambda: False
    m.on = lambda: True
    m._own_path = lambda out: (str(out)[len("https://ai.holeacquisition.com"):] if str(out).startswith("https://ai.holeacquisition.com/api/") else str(out))
    m.check_file = lambda p: None
    m.registry = lambda: {}
    m.sha_of = lambda p: None
    m.is_both = lambda sha, reg=None: False
    m.both_image = lambda *a, **k: None
    m.both_state = lambda *a, **k: {}
    m.record_copy = lambda *a, **k: None
    m.lineage = lambda sha: None
    return m


def install_stub_modules(state_dir) -> None:
    sys.modules["media_gate"] = media_gate_stub(state_dir)
    for name in ("health_check", "notice_cards"):   # root-only too; importing them raises ImportError as it would for admin
        pass


def jdump(p, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
