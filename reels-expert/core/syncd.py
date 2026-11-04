"""
syncd — the autonomous sync daemon. Makes the two machines + the VPS behave like ONE shared server:
whatever either Codex operator does (scan, diagnose, queue a reel, generate, log a stat) appears on the other
side within seconds, with nobody ever running /sync by hand.

Runs continuously on BOTH machines (NOT the VPS — the VPS is the shared store/hub). It stays cheap AND
near-real-time with two change-tokens:

  • REMOTE token — a one-line file `<remote_dir>/.synctoken` on the VPS, bumped on every push. Each tick
    the daemon does a tiny SSH `cat` of it; only if it MOVED (someone else pushed) does it pull+merge.
  • LOCAL token — a fast hash of this machine's state/ mtimes+sizes (+ frame count). If it moved, WE
    changed something → push.

So an idle loop is just one small SSH per tick; a real change on either side triggers the full
fetch→merge→push (core/sync.py's union merge, which never clobbers newer work). Latency ≈ poll interval.

Single-instance per machine (lockfile). Resilient: the VPS being briefly unreachable just skips a tick.

CLI:
  python -m core.syncd            # run forever (what autostart + the dashboard launch)
  python -m core.syncd --once     # one reconcile tick, then exit (good for testing)
  python -m core.syncd --status   # print whether a daemon is already running here
"""
from __future__ import annotations
import hashlib, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
LOCK = ROOT / "state" / ".syncd.lock"
sys.path.insert(0, str(ROOT / "core"))


def state_token() -> str:
    """A CONTENT fingerprint of this machine's shared state — identical on both machines for identical
    data (canonical JSON with sorted keys + sorted jsonl lines, so internal dict/set ordering can't make
    two equal datasets look different). It moves ONLY when the data actually changes. This is what makes
    the daemon converge instead of ping-ponging: after a sync both sides hash to the same token."""
    import json
    h = hashlib.md5()
    if STATE.exists():
        for p in sorted(STATE.rglob("*")):
            if not p.is_file() or p.name in (".syncd.lock", ".episode_cards.lock", ".dirty", ".synctoken"):
                continue
            rel = p.relative_to(ROOT).as_posix()
            try:
                if p.suffix == ".json":
                    canon = json.dumps(json.loads(p.read_text(encoding="utf-8")), sort_keys=True, ensure_ascii=False)
                elif p.suffix == ".jsonl":
                    canon = "\n".join(sorted(p.read_text(encoding="utf-8", errors="replace").splitlines()))
                else:
                    canon = str(p.stat().st_size)
                h.update((rel + "\x00" + canon + "\x00").encode("utf-8", "replace"))
            except Exception:
                pass
    return h.hexdigest()[:16]


def frames_token() -> str:
    """Content fingerprint of the competitor FRAMES (by filename — frames are write-once per reel, so
    the set of names is a faithful, cheap proxy). Kept separate from state so frames only transfer when
    they genuinely change, not on every state edit."""
    frames = ROOT / "competitors"
    if not frames.exists():
        return "0"
    names = sorted(p.relative_to(frames).as_posix() for p in frames.glob("*/frames/*.jpg"))
    return hashlib.md5(("|".join(names)).encode()).hexdigest()[:16]


def local_token() -> str:
    """Combined content token 'STATE|FRAMES' — the value published to the VPS .synctoken."""
    return f"{state_token()}|{frames_token()}"


# ------------------------------ single-instance lock ------------------------------
def _create_time(pid: int) -> str:
    """Process start time, so a RECYCLED pid can't be mistaken for our (dead) daemon. Windows:
    GetProcessTimes; Linux: /proc/<pid>/stat starttime; '' if undeterminable."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                return ""
            try:
                c, e, k, u = (wintypes.FILETIME() for _ in range(4))
                if ctypes.windll.kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e),
                                                          ctypes.byref(k), ctypes.byref(u)):
                    return str((c.dwHighDateTime << 32) | c.dwLowDateTime)
                return ""
            finally:
                ctypes.windll.kernel32.CloseHandle(h)
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[21]                # field 22 (index 21) = starttime
    except Exception:
        return ""


def _alive(pid: int) -> bool:
    try:
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if h:
                ctypes.windll.kernel32.CloseHandle(h)
                return True
            return False
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def already_running() -> int | None:
    """The pid of a LIVE syncd on this machine, else None. Guards against a recycled pid masquerading as
    our dead daemon by matching the recorded process start time."""
    if not LOCK.exists():
        return None
    try:
        parts = LOCK.read_text().strip().split()
        pid = int(parts[0] or "0")
        saved_ct = parts[1] if len(parts) > 1 else ""
    except Exception:
        return None
    if not (pid and _alive(pid)):
        return None
    if saved_ct and _create_time(pid) and _create_time(pid) != saved_ct:
        return None                                   # pid was recycled to a different process — not us
    return pid


def _take_lock() -> bool:
    if already_running():
        return False
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(f"{os.getpid()} {_create_time(os.getpid())}")
    return True


def _release_lock():
    try:
        if LOCK.exists() and LOCK.read_text().strip().split()[0] == str(os.getpid()):
            LOCK.unlink()
    except Exception:
        pass


# ------------------------------ the reconcile tick ------------------------------
def _cfg(path, default):
    import config_loader as C
    return C.get(path, default)


def reconcile(state: dict, log=lambda m: None) -> dict:
    """One tick. Compare THIS machine's content fingerprint to the VPS's (state + frames, separately).
    If they match, we're in sync — do nothing (the cheap idle path). If they differ, run the union sync
    (frames only when the FRAMES component differs, so 17MB doesn't move on a text-only edit), then
    publish our new fingerprint. Because the token is a content hash, both sides converge to the SAME
    token after merging — no endless ping-pong."""
    import vps, sync as SY
    cst, cft = state_token(), frames_token()
    try:
        remote = vps.read_synctoken()
    except Exception:
        return state                                  # VPS unreachable this tick — retry next
    rst, _, rft = remote.partition("|")
    state_diff = cst != rst
    frames_diff = cft != rft
    if not (state_diff or frames_diff):
        return state                                  # converged — idle (one tiny SSH, nothing else)
    res = SY.sync(frames=frames_diff, log=log)        # pull+merge+push; carry frames only if they differ
    if not res.get("ok"):
        return state                                  # fetch/merge failed — retry next tick
    if not res.get("pushed", True):
        # fetch+merge succeeded but the PUSH leg failed (SSH/tar blip). Do NOT bump the token: the VPS
        # state is stale, so leave it advertising the OLD fingerprint. cst != rst persists -> we retry
        # next tick, and the partner is never fooled into pulling a version that lacks our push.
        return state
    try:
        vps.write_synctoken(f"{state_token()}|{frames_token()}")   # publish our now-merged fingerprint
    except Exception:
        pass
    log(f"⇄ reconciled ({'state' if state_diff else ''}{'+frames' if frames_diff else ''}): {res.get('counts')}")
    return state


def run_forever(log=print):
    """The daemon loop. Cheap token check every sync.poll_seconds; full sync only on a real change."""
    import vps
    if not _take_lock():
        log(f"syncd already running here (pid {already_running()}) — not starting a second one.")
        return
    log(f"syncd up (pid {os.getpid()}) — watching the shared brain. poll={_cfg('sync.poll_seconds',20)}s")
    state = {}                                         # reconcile() is stateless now (content-token based)
    try:
        while True:
            if _cfg("sync.daemon_enabled", True) and _cfg("sync.auto_enabled", True):
                try:
                    state = reconcile(state, log=log)
                except Exception as e:
                    log(f"  (tick error: {str(e)[:100]})")
            time.sleep(max(5, int(_cfg("sync.poll_seconds", 20))))
    finally:
        _release_lock()


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--status" in a:
        r = already_running()
        print(f"syncd running (pid {r})" if r else "syncd not running here")
        sys.exit(0)
    if "--once" in a:
        reconcile({}, log=print)
        sys.exit(0)
    run_forever()
