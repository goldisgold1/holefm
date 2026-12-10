"""Proof frames that do not expire (poscards-1122 Task 3, plan docs/superpowers/plans/2026-11-22-positioning-cards.md).

A positioning card cites what it saw by an evidence id; the id must point at a file on OUR server, never at an Instagram link (the
CDN links die in about 35 h and the label step deletes the video). So the label step keeps KEEP small JPEGs per Reel right after
ffmpeg reads it (core/reel_labels.label_one -> store), and backfill() fetches the pack Reels that have none yet.

Store: competitors/<handle>/frames/<code>_<n>.jpg (n = 0..KEEP-1, frame 0 = the first frame, the rest spread evenly), served by the
dashboard route /frames/<handle>/<file>. An existing file is never overwritten (a card that cited it keeps its proof).
Evidence ids: reel:<code>#<n> (that stored frame), grid:<code> and pin:<code> (frame 0 of that post), bio (text, no frame).
Backfill state: state/proof_frames.json {"tries": {code: {"handle", "n", "at", "why"}}, "runs": [...]}; a Reel that fails MAX_TRIES
times is lost and never tried again. Fetching by the Instagram link counts into the labels' daily link limit (LINK_FETCH_PER_DAY).

    python3 -m core.proof_frames backfill [--max 30]     # second ExecStartPost of reels-reel-labels.service
    python3 -m core.proof_frames show
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
ROOT_DIR = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")
STATE = Path(os.environ.get("MT_STATE_DIR") or ROOT / "state")
STORE = STATE / "proof_frames.json"
KEEP = 6
MAX_TRIES = 3
HANDLE_RE = re.compile(r"^[A-Za-z0-9_.]{1,60}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
EVID_RE = re.compile(r"^(?:(reel):([A-Za-z0-9_-]{5,40})#(\d{1,3})|(grid|pin):([A-Za-z0-9_-]{5,40})|(bio))$")
# poscards-1122 T13: a carousel slide, car:<code>#<slide> (surface grid). The carousel label step keeps every slide it read as
# competitors/<handle>/frames/<code>_s<slide>.jpg (never overwritten, never pruned with the scraper's slide cache).
CAR_RE = re.compile(r"^car:([A-Za-z0-9_-]{5,40})#(\d{1,2})$")


def _handle(handle) -> str:
    h = str(handle or "").strip().lstrip("@").lower()
    if not HANDLE_RE.match(h) or set(h) <= {"."}:
        raise ValueError(f"bad handle {str(handle)[:60]!r}")
    return h


def _code(code) -> str:
    c = str(code or "").strip()
    if not CODE_RE.match(c):
        raise ValueError(f"bad Reel code {str(code)[:60]!r}")
    return c


def _dir(handle: str) -> Path:
    return ROOT_DIR / _handle(handle) / "frames"


def store(handle: str, code: str, shots: list[tuple[float, bytes]]) -> list[int]:
    """Keep up to KEEP frames of one Reel: frame 0 = the first shot, the rest evenly spread. Existing files are kept as they are.
    Returns the frame numbers stored for this Reel (0..k-1)."""
    d, c = _dir(handle), _code(code)
    shots = [s for s in shots or [] if s and s[1]]
    if not shots:
        return have(handle, c)
    idx = list(range(len(shots))) if len(shots) <= KEEP else sorted({round(k * (len(shots) - 1) / (KEEP - 1)) for k in range(KEEP)})
    d.mkdir(parents=True, exist_ok=True)
    for n, i in enumerate(idx):
        f = d / f"{c}_{n}.jpg"
        if f.exists():
            continue
        fd, tmp = tempfile.mkstemp(prefix=".pf-", dir=str(d))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(shots[i][1])
            os.chmod(tmp, 0o644)
            try:
                os.link(tmp, f)          # never overwrites: a file that appeared meanwhile wins
            except FileExistsError:
                pass
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return [n for n in have(handle, c) if n < len(idx)]


def have(handle: str, code: str) -> list[int]:
    try:
        d, c = _dir(handle), _code(code)
    except ValueError:
        return []
    if not d.is_dir():
        return []
    pat = re.compile("^" + re.escape(c) + r"_(\d{1,3})\.jpg$")
    return sorted(int(m.group(1)) for m in (pat.match(p) for p in os.listdir(d)) if m)


def url(handle: str, code: str, n: int) -> str:
    return f"/frames/{_handle(handle)}/{_code(code)}_{int(n)}.jpg"


def store_slides(handle: str, code: str, slides: list[tuple[int, bytes]]) -> list[int]:
    """poscards-1122 T13: keep a carousel's slides (n = the slide number, 1-based) as proof. Existing files are kept as they are."""
    d, c = _dir(handle), _code(code)
    rows = [(int(n), b) for n, b in slides or [] if b and 1 <= int(n) <= 99]
    if rows:
        d.mkdir(parents=True, exist_ok=True)
    for n, body in rows:
        f = d / f"{c}_s{n}.jpg"
        if f.exists():
            continue
        fd, tmp = tempfile.mkstemp(prefix=".pf-", dir=str(d))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(body)
            os.chmod(tmp, 0o644)
            try:
                os.link(tmp, f)
            except FileExistsError:
                pass
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return have_slides(handle, c)


def have_slides(handle: str, code: str) -> list[int]:
    try:
        d, c = _dir(handle), _code(code)
    except ValueError:
        return []
    if not d.is_dir():
        return []
    pat = re.compile("^" + re.escape(c) + r"_s(\d{1,2})\.jpg$")
    return sorted(int(m.group(1)) for m in (pat.match(p) for p in os.listdir(d)) if m)


def slide_url(handle: str, code: str, n: int) -> str:
    return f"/frames/{_handle(handle)}/{_code(code)}_s{int(n)}.jpg"


def evidence_url(handle: str, evidence_id: str) -> str | None:
    """The stored picture behind an evidence id (None for bio)."""
    e = parse(evidence_id)
    if e["surface"] == "bio":
        return None
    return slide_url(handle, e["code"], e["n"]) if e.get("kind") == "car" else url(handle, e["code"], e["n"])


def _scraper_slide(code: str, n: int) -> bool:
    """The slide file the carousel scraper stored (state/carousel_sourcing.json media[code].slides[].file) is on disk."""
    try:
        import carousel_sourcing as CSG
        m = ((CSG.load().get("media") or {}).get(code) or {})
        return any(int(s.get("n") or 0) == n and s.get("file") and Path(s["file"]).is_file() for s in m.get("slides") or [])
    except Exception:  # noqa: BLE001
        return False


def parse(evidence_id: str) -> dict:
    mc = CAR_RE.match(str(evidence_id or "").strip())
    if mc:
        return {"surface": "grid", "code": mc.group(1), "n": int(mc.group(2)), "kind": "car"}
    m = EVID_RE.match(str(evidence_id or "").strip())
    if not m:
        raise ValueError(f"bad evidence id {str(evidence_id)[:80]!r}: use reel:<code>#<n>, grid:<code>, pin:<code>, car:<code>#<slide> or bio")
    if m.group(1):
        return {"surface": "reel", "code": m.group(2), "n": int(m.group(3))}
    if m.group(4):
        return {"surface": m.group(4), "code": m.group(5), "n": 0}
    return {"surface": "bio"}


def resolves(handle: str, evidence_id: str) -> bool:
    """True when the evidence id points at a stored frame of hers (bio is text: always True)."""
    try:
        e = parse(evidence_id)
    except ValueError:
        return False
    if e["surface"] == "bio":
        return True
    if e.get("kind") == "car":
        return e["n"] in have_slides(handle, e["code"]) or _scraper_slide(e["code"], e["n"])
    return e["n"] in have(handle, e["code"])


def missing(packs: list) -> list[tuple[str, str]]:
    """Pack Reels (recent + outliers) with no stored frame: [(handle, code)]."""
    out = []
    for p in packs or []:
        try:
            h = _handle(p.get("handle"))
        except ValueError:
            continue
        for r in list(p.get("recent") or []) + list(p.get("outliers") or []):
            c = str((r or {}).get("code") or "")
            if CODE_RE.match(c) and not have(h, c) and (h, c) not in out:
                out.append((h, c))
    return out


# ------------------------------------------------------------------ backfill
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, {}) or {}
    d.setdefault("schema", "proof-frames.v1")
    d.setdefault("tries", {})
    d.setdefault("runs", [])
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def lost(d: dict, code: str) -> bool:
    return int(((d.get("tries") or {}).get(code) or {}).get("n") or 0) >= MAX_TRIES


def _count_link_fetch(RL, now: datetime) -> None:
    with open(RL.LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        ld = RL.load()
        day = RL._day(now)
        ld.setdefault("link_fetch", {})[day] = int((ld.get("link_fetch") or {}).get(day) or 0) + 1
        RL._save(ld)


def _shots_of(RL, path: Path) -> list[tuple[float, bytes]]:
    return [(float(i), b) for i, b in enumerate(RL.frames(path, KEEP))]


def backfill(max_n: int = 30, log=print, now: datetime | None = None, packs: list | None = None) -> dict:
    """Keep frames for pack Reels that have none: the local video first, else the Reel's link (preview link while it lives, else the
    Instagram link inside the labels' daily link limit). Runs under the labels' run lock (never next to a labels run)."""
    import reel_labels as RL
    now = now or datetime.now(timezone.utc)
    out = {"kept": 0, "lost": 0, "left": 0, "skipped": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(RL.RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {**out, "skipped": "a labels run is busy: backfill waits for the next run"}
        if packs is None:
            import market_pack as MP
            packs = MP.watched()
        d = load()
        todo = [(h, c) for h, c in missing(packs) if not lost(d, c)]
        out["missing"] = len(todo)
        src = _read(RL.STATE / "sourcing.json", {}) or {}
        by_code = {str(r.get("code")): r for r in (src.get("reels") or {}).values() if r.get("code")}
        try:
            import market_trends as MT
            s = MT.settings()
        except Exception:  # noqa: BLE001
            s = {}
        links = RL.link_left(RL.load(), s, now)
        link_stop = None
        done = 0
        for h, c in todo:
            if done >= max_n:
                break
            r = by_code.get(c) or {}
            local = None
            try:
                import reel_observation as RO
                local = RO.find_media("ig:" + c)
            except Exception:  # noqa: BLE001
                local = None
            by_link = not (local and Path(local).exists()) and RL.needs_link(r, now)
            if by_link and (link_stop or links <= 0):
                continue                       # waits for tomorrow's link limit; not the Reel's failure
            done += 1
            tmp = tempfile.mkdtemp(prefix="pf-", dir=os.environ.get("TMPDIR") or None)
            try:
                if local and Path(local).exists():
                    shots = _shots_of(RL, Path(local))
                else:
                    if by_link:
                        links -= 1
                        _count_link_fetch(RL, now)
                    path = Path(tmp) / "v.mp4"
                    RL.fetch_video(r, path, now)
                    shots = _shots_of(RL, path)
                if not shots:
                    raise RuntimeError("ffmpeg read no frames")
                kept = store(h, c, shots)
                if not kept:
                    raise RuntimeError("no frame stored")
                d["tries"].pop(c, None)
                out["kept"] += 1
                log(f"kept {len(kept)} frames of @{h} {c}")
            except RL.LinkRefused as exc:       # Instagram refused the burner: stop link fetches for this run
                link_stop = str(exc)[:160]
                out["skipped"] = "Instagram refused the burner: link fetches wait for the next run"
            except Exception as exc:  # noqa: BLE001 - one Reel failing never stops the run
                t = d["tries"].setdefault(c, {"handle": h, "n": 0})
                t.update(n=int(t.get("n") or 0) + 1, at=now.strftime("%Y-%m-%dT%H:%M:%SZ"), why=f"{type(exc).__name__}: {str(exc)[:160]}")
                out["lost"] += 1
                log(f"no frames for @{h} {c} (try {t['n']} of {MAX_TRIES}): {t['why']}")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        out["left"] = sum(1 for h, c in missing(packs) if not lost(d, c))
        out["lost_for_good"] = sum(1 for c in d["tries"] if lost(d, c))
        d["runs"] = d["runs"][-19:] + [{"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), **{k: v for k, v in out.items() if k != "skipped"},
                                        "skipped": out["skipped"]}]
        _save(d)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Proof frames that do not expire")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill")
    b.add_argument("--max", type=int, default=30)
    sub.add_parser("show")
    ns = ap.parse_args(argv)
    if ns.cmd == "backfill":
        print(json.dumps(backfill(ns.max), indent=1), flush=True)
        try:   # fix1201 frames: Reels whose video is on disk (the pinned scan's downloads too) get frames cut from the video
            import video_frames as VF
            print(json.dumps({"video_frames": VF.sweep()}), flush=True)
        except Exception as exc:  # noqa: BLE001  never fails the labels unit
            print(json.dumps({"video_frames_error": f"{type(exc).__name__}: {str(exc)[:160]}"}), flush=True)
    else:
        d = load()
        print(json.dumps({"tries": len(d["tries"]), "lost": sum(1 for c in d["tries"] if lost(d, c)), "runs": d["runs"][-5:]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
