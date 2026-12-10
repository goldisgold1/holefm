"""Read access of the state folder: one policy, one check (wrapup-1202 C-LH15; memory rows 97 + 185: bots read defaults on 0600 state
files, and the connector's ACL watch list is kept by hand).

state/read_access_policy.json says which state files the bots may read and by which path (the MCP read connector, uid hole-mcp, through
the ACL that hole-mcp-state-acl.path keeps; the bot-server sync allowlist in /usr/local/sbin/holefm-sync-stage.sh), and which files are
owner-only or server-only. check() compares it with what is really there and reports every mismatch:
  gateway  a listed file the connector cannot read (tested by reading as uid hole-mcp), or a listed file the ACL unit does not watch
           (it loses its grant at the next atomic rewrite), or a watched file not in the policy
  sync     the staging script's file list differs from the policy's
  owner / server   a file that is not 0600 root, carries an ACL entry, or sits on a bot list or the sync list
  unclassified (report only, not a mismatch): state files the connector cannot read that no list names: a bot asking for them gets
           defaults; each needs a decision (owner-only, or a bot read path with its test)
It NEVER changes a permission (Decided Dec 2: no permission change on a bot-read file without a test of the bot's read path).
Run as root (the staging script is root-only): python -m core.read_access [--write]   exit 1 = a mismatch.
--write keeps the report at state/read_access_check.json (file names and modes only, no contents)."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
POLICY = STATE / "read_access_policy.json"
REPORT = STATE / "read_access_check.json"
ACL_UNIT = Path("/etc/systemd/system/hole-mcp-state-acl.path")
SYNC_SCRIPT = Path("/usr/local/sbin/holefm-sync-stage.sh")
GATEWAY_USER = "hole-mcp"
SCAN = ("*.json", "*.jsonl", "*.md", ".*.sha256")


def load_policy(path: Path = POLICY) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get("bot_read"), dict):
        raise ValueError("read access policy has the wrong shape")
    return d


def watched(unit_text: str) -> set:
    """State file names the ACL path unit (and its drop-ins, concatenated) watches."""
    return {m.rsplit("/", 1)[-1] for m in re.findall(r"^PathChanged=(\S+)", unit_text or "", re.M) if "/state/" in m}


def sync_files(script: str) -> set:
    """The plain file list of holefm-sync-stage.sh ("for f in a b c; do")."""
    m = re.search(r"for f in ([^;]+); do", script or "")
    return set(m.group(1).split()) if m else set()


def _lists(pol: dict) -> tuple[set, set, set, set]:
    br = pol.get("bot_read") or {}
    gw = set(((br.get("gateway") or {}).get("files")) or [])
    sy = set(((br.get("sync") or {}).get("files")) or [])
    own = set(((pol.get("owner_only") or {}).get("files")) or [])
    srv = set(((pol.get("server_only") or {}).get("files")) or [])
    return gw, sy, own, srv


def check(pol: dict, state: Path, unit_text: str, sync_text: str, can_read, has_acl, now: datetime | None = None,
          owner_uid: int = 0) -> dict:
    """Pure over its inputs. can_read(paths) -> set of names readable by the connector's uid; has_acl(path) -> bool (extended ACL)."""
    now = now or datetime.now(timezone.utc)
    gw, sy, own, srv = _lists(pol)
    bad = []
    names = sorted({p.name for pat in SCAN for p in Path(state).glob(pat) if p.is_file()})
    readable = set(can_read([Path(state) / n for n in sorted(set(names) | gw)]))
    w = watched(unit_text)
    for f in sorted(gw):
        if not (Path(state) / f).exists():
            bad.append({"file": f, "rule": "gateway", "found": "missing", "want": "exists (or leaves the policy)"})
            continue
        if f not in readable:
            bad.append({"file": f, "rule": "gateway", "found": "not readable by " + GATEWAY_USER, "want": "readable (ACL or world-read)"})
        if f not in w:
            bad.append({"file": f, "rule": "gateway", "found": "not watched by hole-mcp-state-acl.path",
                        "want": "watched, so an atomic rewrite keeps the grant"})
    for f in sorted(w - gw):
        bad.append({"file": f, "rule": "gateway", "found": "watched but not in the policy", "want": "in bot_read.gateway or unwatched"})
    st = sync_files(sync_text)
    for f in sorted(st - sy):
        bad.append({"file": f, "rule": "sync", "found": "synced to the bot server but not in the policy", "want": "in bot_read.sync"})
    for f in sorted(sy - st):
        bad.append({"file": f, "rule": "sync", "found": "in the policy but not synced", "want": "the same list as the staging script"})
    for kind, files in (("owner_only", own), ("server_only", srv)):
        for f in sorted(files):
            p = Path(state) / f
            if f in gw or f in sy or f in st or f in w:
                bad.append({"file": f, "rule": kind, "found": "on a bot list", "want": "never on a bot list or the sync list"})
            if not p.exists():
                continue   # not written yet: nothing to protect
            s = p.stat()
            mode = stat.S_IMODE(s.st_mode)
            if mode & 0o077 or s.st_uid != owner_uid:
                bad.append({"file": f, "rule": kind, "found": f"mode {oct(mode)} uid {s.st_uid}", "want": "0600 root"})
            if has_acl(p):
                bad.append({"file": f, "rule": kind, "found": "an ACL entry", "want": "no ACL entry"})
            if f in readable:
                bad.append({"file": f, "rule": kind, "found": "readable by " + GATEWAY_USER, "want": "unreadable by every bot"})
    listed = gw | own | srv
    uncl = [f for f in names if f not in readable and f not in listed]
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "ok": not bad, "mismatches": bad, "unclassified_unreadable": uncl,
            "counts": {"gateway": len(gw), "sync": len(sy), "owner_only": len(own), "server_only": len(srv),
                       "state_files": len(names), "unclassified_unreadable": len(uncl), "mismatches": len(bad)},
            "policy": "state/read_access_policy.json", "changes_permissions": False}


# ------------------------------------------------------------------ live inputs (root)
def _unit_text() -> str:
    parts = [ACL_UNIT] + sorted(Path(str(ACL_UNIT) + ".d").glob("*.conf"))
    return "\n".join(p.read_text(encoding="utf-8") for p in parts if p.exists())


def _gateway_can_read(paths) -> set:
    """Really reads as uid hole-mcp (os.access honours ACLs and the folder's own bits): the bot's read path, not a guess."""
    code = ("import json,os,sys; ps=json.load(sys.stdin); "
            "print(json.dumps([os.path.basename(p) for p in ps if os.access(p, os.R_OK)]))")
    r = subprocess.run(["runuser", "-u", GATEWAY_USER, "--", "/usr/bin/python3", "-c", code], input=json.dumps([str(p) for p in paths]),
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"could not read as {GATEWAY_USER}: {r.stderr.strip()[:200]}")
    return set(json.loads(r.stdout or "[]"))


def _has_acl(p: Path) -> bool:
    try:
        return "system.posix_acl_access" in os.listxattr(p)
    except OSError:
        return False


def live() -> dict:
    return check(load_policy(), STATE, _unit_text(), SYNC_SCRIPT.read_text(encoding="utf-8"), _gateway_can_read, _has_acl)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    rep = live()
    if "--write" in argv:
        tmp = REPORT.with_name(f".{REPORT.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rep, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, REPORT)
    print(json.dumps(rep, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
