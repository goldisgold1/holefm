"""rv1128: placeholder Reel ids ("NEW-RV1") -> the card's own {EC}-RV{n}, so every finished Reel has one name.

Why (MEASURED Nov 28): 30 cards had a variant whose id was the template placeholder NEW-RV1 (the Producer's copy cards and
/root/mk1127/c5cards.py copy it; the pinned reel_workspace.save_card keeps it). 8 finished Reels then shared one name: the
Analyst's post-gate asks said only "NEW-RV1" and 13 failed ("no EC id"), autopost's request_id autopost-NEW-RV1 collided, and
Vincent's Money card could not name them.

What runs (every 30 min from core/handoff_rescue.run, capped MAX_PER_RUN cards a run):
- each ^NEW-RV\\d+$ variant gets the next free {EC}-RV{n} on its card, with every other field kept;
- through reel_workspace (pinned: called, never edited): save_card when it allows it; for a produced RV (output / QA) save_card
  refuses any rename, so the same module's own locked read/write is used, with save_card's creative bookkeeping (creative revision,
  digest, snapshot, Test pins) and a history event "rv_renamed";
- the records keyed by the old id FOR THAT CARD follow it: its reel_posts rows (a cancelled row must keep blocking a re-send),
  its Review item, autopost's per-RV record and post-gate holds, rv_upscale's once-keys (a paid upscale never runs twice) and
  media_autoclean's record. Moved records are put back if the card write fails. Records of other cards are never touched.
- left alone and logged: approved cards (content locked), published RVs, cards with a USR package (outputs frozen by RV id).
- not changed: the bridge database (the bridge owns it; its NEW-RV1 rows are finished "attached" hand-offs), Analyst reads and
  transcript / stitch checks (kept by file, not by RV id), old wake items (autopost closes them and asks again by the new id).
Holds autopost's run lock for the whole sweep (autopost is the one that queues posts), so a post is never queued mid-rename.
Idempotent: a renamed card has no placeholder left. Log: state/rv_rename.json.
CLI: python rv_rename.py [--dry] [--cap N]
"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
ST = ROOT / "state"
PLACEHOLDER = re.compile(r"NEW-RV\d+")
MAX_PER_RUN = 10   # TARGET: cards a run (30 found Nov 28; the run once by hand used a larger cap)
LOG_KEEP = 300
PATHS = {"posts": str(ST / "reel_posts.json"), "review": str(ST / "review_queue.json"), "review_lock": str(ST / ".review_queue.lock"),
         "autopost": str(ST / "autopost.json"), "autopost_lock": str(ST / ".autopost.lock"),
         "upscale": str(ST / "rv_upscale.json"), "upscale_lock": str(ST / ".rv_upscale.lock"),
         "autoclean": str(ST / "media_autoclean.json"), "log": str(ST / "rv_rename.json")}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load(key: str, default):
    try:
        return json.loads(Path(PATHS[key]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(key: str, data) -> None:
    """Atomic write that keeps the store's owner, mode and ACL."""
    p = Path(PATHS[key])
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False)
        try:
            s = os.stat(p)
            os.chmod(tmp, s.st_mode & 0o7777)
            os.chown(tmp, s.st_uid, s.st_gid)
            try:
                os.setxattr(tmp, "system.posix_acl_access", os.getxattr(p, "system.posix_acl_access"))
            except (OSError, AttributeError):
                pass
        except FileNotFoundError:
            os.chmod(tmp, 0o644)
        except PermissionError:
            pass
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------------------------------------------------------------- pure
def plan(cards: list) -> list[dict]:
    """Pure. [{ec_id, map: {old: new}, why_not (None = can rename)}] for every live card with a placeholder variant."""
    out = []
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        vs = c.get("variants") or []
        olds = [str(v.get("id")) for v in vs if PLACEHOLDER.fullmatch(str(v.get("id") or ""))]
        if not olds:
            continue
        w = c.get("workspace") or {}
        taken = {str(v.get("id")) for v in vs if v.get("id") and not PLACEHOLDER.fullmatch(str(v.get("id")))}
        m, n = {}, 1
        for old in olds:
            while f"{c['id']}-RV{n}" in taken:
                n += 1
            m[old] = f"{c['id']}-RV{n}"
            taken.add(m[old])
        why = None
        if w.get("archived_at") or w.get("deleted_at"):
            why = "archived or deleted card"
        elif str(w.get("status") or "").lower() == "approved":
            why = "approved card: its content is locked (a person makes a new version)"
        elif any(v.get("published_url") for v in vs if v.get("id") in m):
            why = "published Reel: its record is locked"
        elif c.get("usr_package"):
            why = "card has a look package (outputs frozen by RV id)"
        elif len(set(olds)) != len(olds):
            why = "the same placeholder twice on one card"
        out.append({"ec_id": c["id"], "map": m, "why_not": why,
                    "produced": any(any(v.get(k) for k in _runtime()) for v in vs if v.get("id") in m)})
    return out


def _runtime() -> set:
    import reel_workspace as RW
    return set(RW.RV_RUNTIME)


def _files(card: dict, old: str) -> set:
    v = next((x for x in card.get("variants") or [] if x.get("id") == old), {}) or {}
    return {str(f) for f in [v.get("output")] + [h.get("output") for h in v.get("output_history") or [] if isinstance(h, dict)] if f}


def _mine(rec, ec: str, files: set) -> bool:
    """A record keyed by a shared placeholder belongs to this card when it names the card or one of its files."""
    if not isinstance(rec, dict):
        return False
    if rec.get("ec_id"):
        return rec["ec_id"] == ec
    vals = json.dumps(rec, ensure_ascii=False)
    return ec in vals or any(str(v) in files for v in rec.values() if isinstance(v, str)) or \
        any(str(x) in files for v in rec.values() if isinstance(v, list) for x in v)


# ---------------------------------------------------------------- the card write
def _rename_card(ec: str, m: dict, rev: int, produced: bool, actor: str) -> None:
    import reel_workspace as RW
    card = RW.get_card(ec)
    if not produced:
        vs = copy.deepcopy(card.get("variants") or [])
        for v in vs:
            if v.get("id") in m:
                v["id"] = m[v["id"]]
        RW.save_card({"id": ec, "variants": vs}, expected_revision=rev,
                     actor=f"{actor}: " + ", ".join(f"{a} -> {b}" for a, b in m.items()))
        return
    # a produced RV: save_card refuses every rename of it ("produced or published RVs cannot be removed or renamed")
    with RW._locked():
        data = RW._read()
        rows = data["cards"]
        cur = next((r for r in rows if r.get("id") == ec), None)
        if not cur:
            raise ValueError("EC not found")
        work = dict(cur.get("workspace") or {})
        if int(work.get("revision") or 0) != int(rev):
            raise RW.RevisionConflict("EC changed since the sweep read it")
        cand = copy.deepcopy(cur)
        for v in cand.get("variants") or []:
            if v.get("id") in m:
                v["id"] = m[v["id"]]
        work = dict(cand.get("workspace") or {})
        versions = list(work.get("creative_versions") or [])
        if not versions:
            versions.append(RW._creative_snapshot(cur, 1, migrated=True))
        prior = int(work.get("creative_revision") or 1)
        work["creative_revision"] = prior + 1
        work["creative_digest"] = RW.creative_digest(cand)
        versions.append(RW._creative_snapshot(cand, prior + 1))
        work["creative_versions"] = versions
        work["revision"] = int(rev) + 1
        if not any(r.get("execution_concept_id") == ec for r in RW.S.get_gen_queue()):   # as save_card does for a draft
            for a in work.get("test_assignments") or []:
                if int(a.get("creative_revision") or 0) == prior:
                    a.update({"ec_revision": work["revision"], "creative_revision": prior + 1, "creative_digest": work["creative_digest"]})
        work["updated_at"] = RW._now()
        work["last_actor"] = actor
        work.setdefault("history", []).append({"revision": work["revision"], "at": work["updated_at"], "actor": actor,
                                               "event": "rv_renamed", **_hist(m)})
        cand["workspace"] = work
        cand["updated_at"] = work["updated_at"]
        rows[rows.index(cur)] = cand
        RW._write(data)


def _hist(m: dict) -> dict:
    if len(m) == 1:
        (a, b), = m.items()
        return {"from": a, "to": b}
    return {"renamed": dict(m)}


# ---------------------------------------------------------------- records keyed by the old id
def _move_records(ec: str, m: dict, card: dict, now: str) -> list:
    """Move this card's records to the new ids. Returns undo steps [(key, data before)]."""
    undo = []
    d = _load("posts", None)
    if isinstance(d, dict):
        before, hit = copy.deepcopy(d), False
        for p in d.get("posts") or []:
            if p.get("ec_id") == ec and p.get("rv_id") in m:
                p["rv_id_was"], p["rv_id"], hit = p["rv_id"], m[p["rv_id"]], True
        if hit:
            _save("posts", d)
            undo.append(("posts", before))
    with open(PATHS["review_lock"], "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load("review", None)
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            before, hit = copy.deepcopy(d), False
            for old, new in m.items():
                it = d["items"].get(old)
                if isinstance(it, dict) and it.get("ec_id") == ec and new not in d["items"]:
                    d["items"][new] = dict(d["items"].pop(old), rv_id_was=old)
                    hit = True
            if hit:
                _save("review", d)
                undo.append(("review", before))
    d = _load("autopost", None)   # autopost's run lock is held by sweep()
    if isinstance(d, dict):
        before, hit = copy.deepcopy(d), False
        for old, new in m.items():
            rec = (d.get("rvs") or {}).get(old)
            if new not in (d.get("rvs") or {}) and _mine(rec, ec, _files(card, old)):
                d["rvs"][new] = dict(d["rvs"].pop(old), rv_id_was=old)
                hit = True
        for h in d.get("post_gate_holds") or []:
            if h.get("ec_id") == ec and h.get("rv_id") in m:
                h["rv_id_was"], h["rv_id"], hit = h["rv_id"], m[h["rv_id"]], True
        if hit:
            _save("autopost", d)
            undo.append(("autopost", before))
    return undo


def _add_once_keys(ec: str, m: dict, card: dict, dry: bool) -> bool:
    """Add-only (old keys stay): rv_upscale's once-keys and records, media_autoclean's record. False = upscale busy."""
    with open(PATHS["upscale_lock"], "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        d = _load("upscale", None)
        if isinstance(d, dict):
            hit = False
            once = list(d.get("upscaled_once") or [])
            rvs = d.setdefault("rvs", {})
            for old, new in m.items():
                ck, files = f"{ec}:{old}", _files(card, old)
                bare = _mine(rvs.get(old), ec, files)
                if new not in once and (ck in once or (old in once and bare)):
                    once.append(new)
                    hit = True
                src = rvs.get(ck) if ck in rvs else (rvs.get(old) if bare else None)
                if isinstance(src, dict) and new not in rvs:
                    rvs[new] = dict(src, rv_id_was=old)
                    hit = True
            if hit and not dry:
                d["upscaled_once"] = sorted(set(once))
                _save("upscale", d)
    d = _load("autoclean", None)
    if isinstance(d, dict) and isinstance(d.get("rvs"), dict):
        hit = False
        for old, new in m.items():
            if new not in d["rvs"] and _mine(d["rvs"].get(old), ec, _files(card, old)):
                d["rvs"][new] = dict(d["rvs"][old], rv_id_was=old)
                hit = True
        if hit and not dry:
            _save("autoclean", d)
    return True


# ---------------------------------------------------------------- the sweep
def sweep(dry: bool = False, cap: int = MAX_PER_RUN, log=print) -> dict:
    import reel_workspace as RW
    res = {"at": _now(), "dry": dry, "renamed": [], "skipped": [], "left": 0}
    with open(PATHS["autopost_lock"], "a+") as al:
        try:
            fcntl.flock(al, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {**res, "busy": "autopost is running; next run"}
        todo = plan(RW._read()["cards"])
        done = 0
        for p in todo:
            ec, m = p["ec_id"], p["map"]
            if p["why_not"]:
                res["skipped"].append({"ec_id": ec, "ids": sorted(m), "why": p["why_not"]})
                continue
            if done >= cap:
                res["left"] += 1
                continue
            done += 1
            card = RW.get_card(ec)
            if dry:
                res["renamed"] += [{"ec_id": ec, "from": a, "to": b, "dry": True} for a, b in m.items()]
                continue
            if not _add_once_keys(ec, m, card, dry):
                res["skipped"].append({"ec_id": ec, "ids": sorted(m), "why": "rv_upscale busy; next run"})
                continue
            undo = []
            try:
                undo = _move_records(ec, m, card, res["at"])
                _rename_card(ec, m, int((card.get("workspace") or {}).get("revision") or 0), p["produced"],
                             actor="rv1128 placeholder id sweep (core/rv_rename)")
                res["renamed"] += [{"ec_id": ec, "from": a, "to": b, "moved": [k for k, _ in undo]} for a, b in m.items()]
            except Exception as exc:  # noqa: BLE001  put the moved records back; tried again next run
                for key, before in reversed(undo):
                    try:
                        _save(key, before)
                    except Exception:  # noqa: BLE001
                        pass
                res["skipped"].append({"ec_id": ec, "ids": sorted(m), "why": f"{type(exc).__name__}: {str(exc)[:160]}"})
    if not dry and (res["renamed"] or res["skipped"]):
        lg = _load("log", {}) or {}
        new_skips = [s for s in res["skipped"] if s not in (lg.get("skipped_now") or [])]
        lg["log"] = ((lg.get("log") or []) + [dict(r, at=res["at"]) for r in res["renamed"]]
                     + [dict(s, at=res["at"], skipped=True) for s in new_skips])[-LOG_KEEP:]
        lg["skipped_now"] = res["skipped"]
        lg["last"] = {k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}
        _save("log", lg)
    for r in res["renamed"]:
        log(f"rv1128: {r['ec_id']} {r['from']} -> {r['to']}" + (" (dry)" if dry else ""))
    return res


if __name__ == "__main__":
    a = sys.argv[1:]
    cap = int(a[a.index("--cap") + 1]) if "--cap" in a else MAX_PER_RUN
    print(json.dumps(sweep(dry="--dry" in a, cap=cap, log=lambda *x: None), indent=1))
