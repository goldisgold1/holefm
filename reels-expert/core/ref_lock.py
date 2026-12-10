"""ref_lock (facelock-1201): the live model's locked reference pictures never change unseen.

Owner rule: a live model's face and body never change (audit pG, Dec 1 2026: the lock was a habit, not a guard; nothing read the
hashes, a bot could repoint the face picture, a missing picture of the first model was silently dropped and the render still ran).
The lock is LOCK_DIR (/var/lib/story-images/refs, "identity-lock-v1", Oct 26): her pictures + refs.json with each file's sha256.

  config_refusal(key, value)  face_ref / identity_ref may only name the locked file itself (core/usr_frame.set_config refuses).
  problems(used)              plain lines, [] = intact: every picture listed in refs.json is a plain file in LOCK_DIR with its
                              recorded sha256, and every path in `used` (the pictures a render is about to send) is one of them.
                              A record that cannot be read is a problem, never "fine".
  hold(found, where)          ONE owner card per fault, through the card helper core/stop_alarms uses (stop_alarms.run:
                              card = auto_verdict._card, owner "ceo", once per key on the board) + this module's memory of the
                              keys it raised in the open outage, so a run never asks the board twice. Never raises: the render
                              stays held either way.
  ok()                        the lock is intact: the open outage ends, so a fault that comes back later gets a new card.
Callers hold the render on any problem: core/usr_frame.run (first-frame edits) and core/higgsfield_step (video and first-frame rows).
Reads and hashes only: never writes the pictures or refs.json. Memory: state/ref_lock.json (this module is its only writer).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
LOCK_DIR = Path(os.environ.get("REF_LOCK_DIR") or "/var/lib/story-images/refs")
RECORD = "refs.json"
CONFIG_FILES = {"face_ref": "face_close.jpg", "identity_ref": "identity.jpg"}   # usr_frame config key -> its locked picture
MEMORY = Path(os.environ.get("REF_LOCK_STATE") or ROOT / "state" / "ref_lock.json")
CARD = None            # None = the card helper core/stop_alarms uses; tests put a stub here
OWNER = "ceo"          # stop_alarms.OWNER (Vincent)
_SHA: dict = {}        # (path, inode, size, mtime_ns, ctime_ns) -> sha256: any write changes ctime, so a rewrite is re-hashed


def locked_path(key: str) -> str:
    return str(LOCK_DIR / CONFIG_FILES[key])


def config_refusal(key: str, value) -> str | None:
    """None = allowed. face_ref / identity_ref must be exactly the locked file (no copy, no other folder, no link)."""
    if key not in CONFIG_FILES:
        return None
    want = locked_path(key)
    if str(value or "") == want:
        return None
    return (f"{key} is locked to {want} (owner rule: a live model's face and body never change); {str(value)[:200]!r} is refused."
            " Her locked pictures change only by Vincent's decision")


def _sha(p: Path) -> str:
    st = p.stat()
    k = (str(p), st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    if k not in _SHA:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        if len(_SHA) > 64:
            _SHA.clear()
        _SHA[k] = h.hexdigest()
    return _SHA[k]


def problems(used=()) -> list[str]:
    """Plain lines naming each fault; [] = every locked picture is intact and every used path is one of them."""
    rec = LOCK_DIR / RECORD
    try:
        names = [(str(f["file"]), str(f["sha256"])) for f in json.loads(rec.read_text(encoding="utf-8"))["files"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"the lock record {rec} cannot be read ({type(exc).__name__})"]
    if not names:
        return [f"the lock record {rec} lists no pictures"]
    out, locked = [], set()
    for name, want in names:
        if not name or "/" in name or name in (".", ".."):
            out.append(f"the lock record has a bad file name {name[:60]!r}")
            continue
        p = LOCK_DIR / name
        locked.add(str(p))
        if p.is_symlink() or not p.is_file():
            out.append(f"{name}: " + ("missing" if not p.is_symlink() and not p.exists() else "not a plain file"))
            continue
        try:
            got = _sha(p)
        except OSError as exc:
            out.append(f"{name}: cannot be read ({type(exc).__name__})")
            continue
        if got != want:
            out.append(f"{name}: changed (now {got[:12]}, locked {want[:12]})")
    for u in used:
        if not u:
            out.append("a locked picture the render needs is not set (empty path)")
        elif str(u) not in locked:
            out.append(f"{str(u)[:160]} is not one of her locked pictures")
    return out


@contextmanager
def _locked():
    MEMORY.parent.mkdir(parents=True, exist_ok=True)
    with open(MEMORY.with_name(".ref_lock.lock"), "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def _card_helper():
    """The card helper core/stop_alarms uses (its run(): card = auto_verdict._card) and its owner."""
    owner = OWNER
    try:
        import stop_alarms as SA
        owner = getattr(SA, "OWNER", owner)
    except Exception:  # noqa: BLE001 - its owner constant only; the card itself comes from auto_verdict either way
        pass
    import auto_verdict as AV
    return AV._card, owner


def _read_mem() -> dict:
    try:
        mem = json.loads(MEMORY.read_text(encoding="utf-8"))
        return mem if isinstance(mem, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_mem(mem: dict) -> None:
    tmp = MEMORY.with_name(".ref_lock.tmp")
    tmp.write_text(json.dumps(mem, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, MEMORY)


def ok() -> None:
    """The lock is intact: an open outage ends, so the next fault (even the same one again) gets its own card. Writes only when an
    outage was open. Never raises."""
    try:
        if not MEMORY.is_file():
            return
        with _locked():
            mem = _read_mem()
            if mem.get("outage"):
                mem.update(outage=None, last_ok=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                _write_mem(mem)
    except Exception:  # noqa: BLE001
        pass


def hold(found: list, where: str, card=None, log=print) -> dict:
    """ONE owner card per fault per outage (key = the fault lines + when the outage began; ok() ends the outage). Never raises; a
    card that failed is tried again on the next run."""
    if not found:
        return {}
    key = None
    try:
        with _locked():
            mem = _read_mem()
            out = mem.get("outage") if isinstance(mem.get("outage"), dict) else {}
            if not out.get("since"):
                out = {"since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "raised": {}}
            key = "facelock-" + hashlib.sha256(("\n".join(sorted(str(f) for f in found)) + "|" + out["since"]).encode()).hexdigest()[:12]
            raised = out.get("raised") or {}
            if key in raised:
                return {"key": key, "raised": False}
            mem["outage"] = out
            _write_mem(mem)   # the outage start is kept before the card, so a retry after a failed card uses the same key
            fn, owner = (card or CARD, OWNER) if (card or CARD) else _card_helper()
            when = time.strftime("%Y-%m-%d %H:%M %Z")
            title = "Renders held: a locked picture of the live model changed"
            body = ("Her locked reference pictures (" + str(LOCK_DIR) + ") no longer match their lock record (" + RECORD + "):\n- "
                    + "\n- ".join(str(f)[:220] for f in found[:8])
                    + "\n\nEvery new first frame and video render is held until they match again; nothing was made with the changed"
                    " picture. To clear it: put the original picture back (the lock record keeps its fingerprint), or, if you changed"
                    " her pictures on purpose, decide which pictures are her new lock. Seen by " + str(where) + " at " + when + ".")
            r = fn("custom", owner, title[:200], body[:2000], "", key, True, links_ok=False)
            raised[key] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            out["raised"] = raised
            mem.update(outage=out, last={"at": raised[key], "key": key, "where": str(where), "found": [str(f)[:220] for f in found[:10]],
                                         "card": (r or {}).get("id")})
            _write_mem(mem)
        log(f"face lock: card raised for {key} ({(r or {}).get('id')})")
        return {"key": key, "raised": True, "card": (r or {}).get("id")}
    except Exception as exc:  # noqa: BLE001 - the render stays held; the next run raises the card
        log(f"face lock: card not raised ({type(exc).__name__}: {str(exc)[:160]}); renders stay held, the next run tries again")
        return {"key": key, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
