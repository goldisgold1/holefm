"""R-REMAKE-OK: a remake waits for Vincent's Approve in Review before it spends anything.

SINCE DEC 2 2026 (remake-machine-1202, decision A03 under Vincent's delegation; his Dec 1 rule "the reviewer decide on its own and
elle can see rejects reels and approve re to correct it"): a remake NO LONGER WAITS for a person. check() OKs ONE paid render by
itself when the Reel is inside R-RENDER-CAP and FIX_CAP, recorded here as approved by "Machine (R-REMAKE-OK)" (paid_at_ok, so one
OK = one render). It stops when a person decided: her Approve or Reject of the Reel in Review, or Reject / "Approve for publish"
here (her flip wins). The machine reviewer's send-back counts as the OK for one render, like a person's (sendback_ok). Elle still
sees every remake in Review -> Remakes and can Reject or Approve for publish at any time. The text below is the history.

Vincent 2026-11-07 ~23:50 ICT, asked "Should I let the Producer go ahead with them?" about the source-video remakes:
"No i will approve them in review".

* A remake = a Reel (EC) that already had at least one paid Higgsfield video render (higgsfield_step.paid_renders), or one
  seeded here by hand. Before ANY new paid step on it (a new first-frame image in usr_frame, or the video row in
  higgsfield_step.prepare) a person approves it in Review -> Remakes (HoleBot /review/, core/review_queue.py).
* One Approve = one remake: a new first frame (when it needs one) + ONE video render. Once a new paid render lands, the
  approval is used up; another remake needs another Approve. R-RENDER-CAP (2 per Reel) still applies on top.
* Skip = nothing more is made for this Reel (its old version stays held).
* Only Vincent approves (the credits are his); Elle sees the list.
State: state/remake_ok.json. UNPINNED. Fails closed for a Reel that already had a paid render.

2026-11-08 (PC Claude). Vincent ~14:00 ICT: "Umm these shit belong to Elle why vincent?" -> remakes are Elle's (COO) to decide;
Vincent may still act as owner, nothing waits on him. ~13:50: "No those need a Fix button that send back to its agent to remake if
needed"; ~14:05: "sometimes remake get flag positive so add a "Approve for publish: so it send to the queue cause sometimes the
reels is fire but it flag anyway". The choices in Review -> Remakes:
* Approve remake = as above (one new first frame if needed + ONE video render).
* Approve for publish = the OLD version is good as it is: no remake, no spend. A per-RV owner override for THAT file only
  (publish_as_is {by, at, words, note, output, both_sha}): core/reel_post lifts the R-SOURCE-VIDEO post-time blocker and the
  flagged first-frame audit for it, core/review_queue.autopost_view hands it to autopost (resend-approved). Everything else still
  applies at post time (QA, BOTH only, R-POST-GATE, account, caption, slot gap). The generation guard is untouched.
* Fix = the Producer remakes it ONCE applying the reasons + note (the same one render an Approve allows; at most FIX_CAP fixes);
  the new version comes back to Review once its media tool BOTH file is back.
* Reject = not made (old Skip, stored as "skipped"); the reasons + note are kept for the Producer's lessons.
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
STORE = STATE / "remake_ok.json"
LOCKF = STATE / ".remake_ok.lock"
ONEOFF = STATE / "wake_oneoff.json"
ICT = ZoneInfo("Asia/Bangkok")
WORDS = 'Vincent 2026-11-07: "No i will approve them in review"'
PAGE = "https://bot.holeacquisition.com/review/"
BRIEF = "/data/OpenBot/Shared/producer/source-video-remakes-20261107.md"
APPROVERS = ("Elle", "Vincent")   # 2026-11-08 Vincent ~14:00 ICT: remakes are Elle's (COO); Vincent may act as owner
DECIDER = "Elle"
OWNER = "Vincent"
FIX_CAP = 2
WORDS_ELLE = 'Vincent 2026-11-08 ~14:00 ICT: "Umm these shit belong to Elle why vincent?"'
MACHINE = "Machine reviewer"      # core/machine_review.BY: its send-back is the OK for one render, like a person's (A03)
MACHINE_OK = "Machine (R-REMAKE-OK)"
WORDS_MACHINE = ('Dec 2 2026, decided under Vincent\'s delegation ("decide the rest yourself"), from his Dec 1 rule "the reviewer '
                 'decide on its own and elle can see rejects reels and approve re to correct it"')
WORDS_PUBLISH = ('Vincent 2026-11-08 ~14:05 ICT: "sometimes remake get flag positive so add a "Approve for publish: so it send to the '
                 'queue cause sometimes the reels is fire but it flag anyway"')


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ict(ts: str | None = None) -> str:
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00")) if ts else datetime.now(timezone.utc)
        return d.astimezone(ICT).strftime("%a %b %-d, %H:%M ICT")
    except (TypeError, ValueError):
        return str(ts or "")


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("ecs"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"note": "R-REMAKE-OK (" + WORDS + "): remakes wait for Vincent's Approve in Review. core/remake_ok.py", "ecs": {}}


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".remake_ok.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    try:
        st = STATE.stat()
        os.chown(tmp, st.st_uid, st.st_gid)
    except OSError:
        pass
    os.replace(tmp, STORE)


@contextmanager
def _locked():
    with open(LOCKF, "a") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            d = _load()
            yield d
            _save(d)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def _paid(ec_id: str) -> list[dict]:
    import higgsfield_step as HF
    return HF.paid_renders(ec_id)


def entry(ec_id: str) -> dict | None:
    return _load()["ecs"].get(ec_id)


def entries() -> dict:
    return _load()["ecs"]


def _hist(e: dict, action: str, by: str, note: str = "") -> None:
    e.setdefault("history", []).append({"at": _now(), "action": action, "by": by, **({"note": note[:300]} if note else {})})
    e["history"] = e["history"][-30:]


def register(ec_id: str, *, rv_id: str = "", source_url: str = "", needs: str = "", by: str = "server", step: str = "") -> dict:
    """Put a remake on the Review list (waiting) unless it is already there and still open."""
    with _locked() as d:
        e = d["ecs"].get(ec_id) or {"ec_id": ec_id, "created_at": _now()}
        if e.get("state") not in ("waiting",):
            e["state"] = "waiting"
            e["asked_at"] = _now()
            _hist(e, "waiting", by, step)
        for k, v in (("rv_id", rv_id), ("source_url", source_url), ("needs", needs), ("step", step)):
            if v:
                e[k] = v
        d["ecs"][ec_id] = e
        return dict(e)


RECS = STATE / "higgsfield_step.json"   # newversion-1110: which version (RV) each bridge job makes


def _recs() -> dict | None:
    try:
        return json.loads(RECS.read_text(encoding="utf-8")).get("records") or {}
    except (OSError, ValueError):
        return None


def _rv_of_job(ec_id: str, job_id: str) -> str:
    r = _recs() or {}
    return str((r.get(f"{job_id}|{ec_id}") or {}).get("rv_id") or "")


def _version_paid(ec_id: str, rv_id: str, paid: list) -> int | None:
    """How many of this EC's paid renders made THIS version. A paid render whose version is not on record counts as this one
    (stay closed). None when the record cannot be read."""
    r = _recs()
    if r is None:
        return None
    n = 0
    for p in paid:
        made = str((r.get(f"{p.get('job_id')}|{ec_id}") or {}).get("rv_id") or "")
        if not made or made == rv_id:
            n += 1
    return n


def _drop_waiting(ec_id: str, rv_id: str) -> None:
    try:
        with _locked() as d:
            y = d["ecs"].get(ec_id)
            if y and y.get("state") == "waiting" and y.get("rv_id") == rv_id:
                d["ecs"].pop(ec_id, None)
    except Exception:  # noqa: BLE001
        pass


def check(ec_id: str, step: str, *, rv_id: str = "", source_url: str = "", paid: list | None = None, job_id: str = "") -> tuple[bool, str]:
    """(True, why) when this paid step may go ahead; (False, the message for the Producer) otherwise. step: first_frame | video."""
    if paid is None:
        try:   # ledgerfix-1110: never count "0 renders" from a list this process cannot read
            import higgsfield_step as _HF
            if not _HF.ledger_ok():
                return False, (f"R-REMAKE-OK: the server cannot read its list of paid renders right now, so it cannot tell whether"
                               f" {ec_id} is a remake. Nothing is generated (0 credits). This is a server fault, NOT a Review"
                               " decision: do not ask Elle or Vincent. Block the job with these exact words so the Coder fixes it.")
        except AttributeError:
            pass
        paid = _paid(ec_id)
    n = len(paid)
    e = entry(ec_id)
    if not e and n == 0:
        return True, "not a remake (no paid render yet)"
    if e and e.get("state") in ("approved", "fix") and int(e.get("paid_at_ok") or 0) == n:
        if e.get("state") == "fix":   # the ONE render applies the reviewer's changes (Vincent 2026-11-08 ~13:50 ICT)
            f = (e.get("fixes") or [{}])[-1]
            ch = "; ".join(x for x in (", ".join(f.get("labels") or f.get("reasons") or []), f.get("note") or "") if x)
            return True, (f"remake approved WITH CHANGES in Review by {e.get('by')} ({_ict(e.get('at'))}), Fix {f.get('n') or 1} of"
                          f" {FIX_CAP}: apply {ch or 'the note'} (one render, with the source video)")
        return True, f"remake approved in Review by {e.get('by')} ({_ict(e.get('at'))})"
    if e and e.get("state") == "published_as_is":
        return False, (f"R-REMAKE-OK: {e.get('by')} approved the old version for publish as it is in Review ({_ict(e.get('at'))}):"
                       f" no remake, nothing more is generated for {ec_id} (0 credits).")
    try:   # at R-RENDER-CAP the Reel waits on Vincent's cap card (remake / skip / park), not on Review
        import higgsfield_step as HF
        cap = HF.render_cap(ec_id)
    except Exception:  # noqa: BLE001
        cap = 2
    if n >= cap:
        return False, (f"R-RENDER-CAP: {ec_id} already has {n} paid renders (cap {cap}). It waits on Vincent's cap card in"
                       " Decisions (remake once more / skip / park; default park). Nothing is generated (0 credits).")
    if e and e.get("state") == "skipped":
        return False, (f"R-REMAKE-OK: {e.get('by')} rejected this remake in Review ({_ict(e.get('at'))}). Nothing more is made for"
                       f" {ec_id}: drop it and move on (0 credits).")
    # newversion-1110 (Vincent 2026-11-10, on the COS's ask "R-REMAKE-OK should not count a published RV as a remake": "Wtf fix it").
    # Measured: Stage A Test 17 makes 2 versions per source; RV1 of EC01 was rendered, passed and POSTED, and the first render of
    # RV2 was refused as "a remake" because paid renders were counted per EC. A remake is a SECOND paid render of the SAME version.
    # The first paid render of a version nobody rendered yet goes ahead. Unknown version or unreadable record = the old rule.
    # R-RENDER-CAP (above), a person's Reject and "publish as is" (above) still win.
    if not rv_id and job_id:
        rv_id = _rv_of_job(ec_id, job_id)
    if rv_id and n and _version_paid(ec_id, rv_id, paid) == 0:
        _drop_waiting(ec_id, rv_id)
        return True, (f"not a remake: the first paid render of this version ({rv_id}); the {n} earlier paid render{'s' if n != 1 else ''}"
                      f" of {ec_id} made another version (Vincent 2026-11-10)")
    # remake-machine-1202 (decision A03): nothing waits for a person. Inside R-RENDER-CAP (checked above) the machine OKs ONE render,
    # like every other Reel; a person's Approve or Reject of this Reel in Review, or Reject / "publish as is" here, stops it.
    pw = _person_word(ec_id, rv_id)
    if pw and pw.get("state") in ("approved", "rejected"):
        return False, (f"R-REMAKE-OK: {pw.get('by')} {pw['state']} this Reel in Review ({_ict(pw.get('at'))}): the person's decision wins,"
                       f" no remake for {ec_id} (0 credits). Move on to the next source.")
    try:
        with _locked() as d:
            x = d["ecs"].get(ec_id) or {"ec_id": ec_id, "created_at": _now()}
            x.update(state="approved", by=MACHINE_OK, at=_now(), paid_at_ok=n, machine=True, frame_audit=None)
            x.pop("default_skipped_at", None)
            for k2, v2 in (("rv_id", rv_id), ("source_url", source_url), ("step", step)):
                if v2:
                    x[k2] = v2
            _hist(x, "approve", MACHINE_OK, f"one render inside the cap ({n} of {cap} paid); Elle can Reject it in Review -> Remakes")
            d["ecs"][ec_id] = x
    except Exception as exc:  # noqa: BLE001  the OK cannot be recorded: no render (the one-render count would be lost)
        return False, f"R-REMAKE-OK: the remake OK could not be recorded ({type(exc).__name__}): nothing is generated (0 credits)."
    return True, (f"remake OK by the machine (R-REMAKE-OK, {WORDS_MACHINE}): ONE render, {n} of {cap} paid so far."
                  " Elle sees it in Review -> Remakes and can Reject it.")


def _person_word(ec_id: str, rv_id: str = "") -> dict | None:
    """remake-machine-1202: the newest PERSON decision (Elle / Vincent) on this Reel in Review (core/review_queue items, matched by
    card id, and by version when known): {"state", "by", "at"} or None. Approved / rejected stop a remake; sent back wants one."""
    try:
        import review_queue as RQ
        items = RQ._store().get("items") or {}
    except Exception:  # noqa: BLE001  unreadable = nobody's word on record (the caps above still hold)
        return None
    full = rv_id if (not rv_id or str(rv_id).startswith(str(ec_id))) else f"{ec_id}-{rv_id}"   # a short "RV1" names <card>-RV1
    rows = [v for k, v in items.items() if isinstance(v, dict) and str(v.get("ec_id") or "") == str(ec_id)
            and (not rv_id or k in (rv_id, full)) and v.get("by") in APPROVERS]
    if not rows:
        return None
    v = max(rows, key=lambda x: str(x.get("at") or ""))
    return {"state": v.get("state"), "by": v.get("by"), "at": v.get("at")}


def frame_ok(ec_id: str, audit_id: str | None) -> bool:
    """Vincent's Review Approve counts as the person's OK on the first frame he saw (skill_flow owner_ok gate)."""
    e = entry(ec_id) or {}
    return bool(audit_id and e.get("state") in ("approved", "fix") and e.get("frame_audit") == audit_id)


def publish_override(rv_id: str, output: str) -> dict | None:
    """R-REMAKE-OK "Approve for publish" (WORDS_PUBLISH): the per-RV owner override core/reel_post reads (R-SOURCE-VIDEO post-time
    blocker, the flagged first-frame audit, the remake hold) -> {by, at, words, note, output, both_sha, ec_id} for THIS file only;
    None for any other RV or file (a new render needs a new look). Never a global switch."""
    if not rv_id or not output:
        return None
    for e in entries().values():
        p = e.get("publish_as_is") or {}
        if e.get("state") == "published_as_is" and p.get("rv_id") == rv_id and p.get("output") == output:
            return {**p, "ec_id": e.get("ec_id")}
    return None


def _requeue_frames(ec_id: str) -> list[str]:
    """Audits of this EC that waited for the Approve go to image generation now (usr_frame provider_order)."""
    import usr_frame as UF
    done = []
    with UF._flock(UF.LOCK):
        d = UF.load()
        for au in d["audits"].values():
            if au.get("ec_id") == ec_id and au.get("status") == "awaiting_review_ok":
                UF._queue_edit(au, d)
                d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "remake_ok_requeued", "ec_id": ec_id})
                done.append(au["audit_id"])
        if done:
            UF._save(d)
    if done:
        try:
            UF.kick("remake approved " + ec_id)
        except Exception:  # noqa: BLE001
            pass
    return done


def _wake_producer(e: dict, person: str, again: int = 0) -> None:
    """One wake item for the Producer (state/wake_oneoff.json, the same path review send-backs use)."""
    try:
        with open(STATE / ".review_queue.lock", "a") as lf:   # review_queue writes wake_oneoff under its lock too
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                o = json.loads(ONEOFF.read_text(encoding="utf-8")) if ONEOFF.exists() else {"tasks": []}
            except ValueError:
                o = {"tasks": []}
            fx = (e.get("fixes") or [{}])[-1] if e.get("state") == "fix" else None
            key = (f"remake-fix-{e['ec_id']}-{fx.get('n') or 1}" if fx else f"remake-ok-{e['ec_id']}-{e.get('approved_n', 1)}")
            pre = f"REMINDER {again}/{REWAKE_MAX}: " if again else ""   # remakestall-1110
            if again:
                key += f"-r{again}"
            if fx:   # Fix (Vincent 2026-11-08 ~13:50 ICT): the one render applies the reviewer's changes; details in review_redos.md
                ch = ", ".join(fx.get("labels") or fx.get("reasons") or []) or "see note"
                tail = " Details: holefm-sync/state/review_redos.md"
                head = (pre + f"{person} sent Fix {fx.get('n') or 1}/{FIX_CAP} on remake {e.get('rv_id') or e['ec_id']}: make it once (1 render,"
                        f" source video) fixing {ch}." + (f" Note: {fx.get('note')}" if fx.get("note") else ""))
                note = (head if len(head) + len(tail) <= 200 else head[: 197 - len(tail)].rstrip() + "...") + tail
            else:
                note = (pre + f"{person} approved remake {e.get('rv_id') or e['ec_id']} in Review: make it now, 1 render, with source"
                        f" video. Brief: {BRIEF}")[:200]
            if not any(t.get("key") == key for t in o.get("tasks") or []):
                o.setdefault("tasks", []).append({
                    "key": key, "bot": "producer", "ref": e.get("rv_id") or e["ec_id"], "account": "R-REMAKE-OK (Review)",
                    "rv_id": e.get("rv_id"), "ec_id": e["ec_id"], "note": note,
                    "added_at": _now(), "by": f"core/remake_ok ({person} in Review)", "done": False})
                st = ONEOFF.stat() if ONEOFF.exists() else None
                fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".wake_oneoff.")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(o, fh, indent=1, ensure_ascii=False)
                if st:
                    os.chmod(tmp, st.st_mode & 0o777)
                    try:
                        os.chown(tmp, st.st_uid, st.st_gid)
                    except OSError:
                        pass
                os.replace(tmp, ONEOFF)
            fcntl.flock(lf, fcntl.LOCK_UN)
    except Exception as exc:  # noqa: BLE001
        e["wake_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"


def decide(person: str, ec_id: str, action: str, *, note: str = "", frame_audit: str | None = None, by_label: str = "",
           reasons: list | None = None, labels: list | None = None, output: str = "", both_sha: str | None = None,
           words: str = "") -> dict:
    """action approve | publish | fix | reject (old name skip), from the person's own Review click (Elle; Vincent as owner)."""
    if person not in APPROVERS:
        return {"ok": False, "error": "Elle (COO) decides remakes; Vincent can act as owner."}
    if action == "skip":
        action = "reject"
    if action not in ("approve", "publish", "fix", "reject"):
        return {"ok": False, "error": "unknown action"}
    note = str(note or "").strip()
    reasons = [str(r) for r in reasons or []][:15]
    if action in ("fix", "reject") and not reasons and not note:
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    if action == "publish" and not (output and both_sha):
        return {"ok": False, "error": "Its media tool BOTH version is not back yet: it cannot be approved for publish."}
    paid = _paid(ec_id)
    now = _now()
    with _locked() as d:
        e = d["ecs"].get(ec_id)
        if not e:
            return {"ok": False, "error": "This remake is not on the list any more."}
        if action == "fix" and len(e.get("fixes") or []) >= FIX_CAP:
            return {"ok": False, "error": f"{FIX_CAP} of {FIX_CAP} fixes used: Approve for publish or Reject it."}
        if action in ("approve", "fix"):   # R-RENDER-CAP: an Approve or Fix in Review never buys a render past the cap
            try:
                import higgsfield_step as _HF
                _cap = _HF.render_cap(ec_id)
            except Exception:  # noqa: BLE001
                _cap = 2
            if len(paid) >= _cap:
                return {"ok": False, "error": f"At the render cap ({len(paid)} of {_cap} paid renders): another render needs"
                        " Vincent's cap card in Decisions. Approve for publish if a version is good, or Reject it."}
        if action == "approve":
            e.update(state="approved", by=person, at=now, paid_at_ok=len(paid), frame_audit=frame_audit or None,
                     approved_n=int(e.get("approved_n") or 0) + 1, output_at_ok=output or None)
        elif action == "fix":
            fx = {"n": len(e.get("fixes") or []) + 1, "by": person, "at": now, "reasons": reasons,
                  "labels": [str(x) for x in labels or reasons][:15], "note": note[:1000], "paid_at_fix": len(paid)}
            e.setdefault("fixes", []).append(fx)
            e.update(state="fix", by=person, at=now, paid_at_ok=len(paid), output_at_ok=output or None,
                     frame_audit=None if "first_frame" in reasons else (frame_audit or None))
        elif action == "publish":
            e.update(state="published_as_is", by=person, at=now,
                     publish_as_is={"by": person, "at": now, "words": words or WORDS_PUBLISH, "note": note[:1000],
                                    "rv_id": e.get("rv_id"), "output": output, "both_sha": both_sha})
        else:
            e.update(state="skipped", by=person, at=now,
                     rejected={"by": person, "at": now, "reasons": reasons, "labels": [str(x) for x in labels or reasons][:15],
                               "note": note[:1000]})
        if note:
            e["note"] = note[:500]
        _hist(e, action, by_label or person, note)
        d["ecs"][ec_id] = e
        out = dict(e)
    if action in ("approve", "fix"):
        out["requeued"] = _requeue_frames(ec_id)
        _wake_producer(out, person)
        if out.get("wake_error"):
            with _locked() as d:
                d["ecs"][ec_id]["wake_error"] = out["wake_error"]
    msg = {"approve": "Approved: the Producer makes this remake now (one render). The new version comes back here.",
           "fix": "Fix sent: the Producer remakes it once with your changes (one render). The new version comes back here.",
           "publish": "Approved for publish: the old version goes to the posting queue as it is (no remake, no spend).",
           "reject": "Rejected: not made. Your reasons are saved for the Producer's lessons."}[action]
    return {"ok": True, "ec_id": ec_id, "state": out["state"], "message": msg}


def sendback_ok(person: str, ec_id: str, *, rv_id: str = "", reasons: list | None = None, labels: list | None = None,
                note: str = "", source_url: str = "") -> dict:
    """sendback-ok-1111 (Vincent 2026-11-11 "yes fix that"): a person who sends a finished Reel back in Review has already said
    "remake this". Before, the Producer's remake was then refused by R-REMAKE-OK and the same person was asked again under
    Review -> Remakes (3 Reels sat there). Now the send-back IS the OK for ONE render, recorded as a Fix with its reasons.
    Unchanged: R-RENDER-CAP (at the cap nothing is granted; Vincent's cap card decides), FIX_CAP, a person's earlier Reject or
    "publish as it is" (never overridden here), and bots (only Elle / Vincent can send back). {ok, why}.
    remake-machine-1202 (A03): the machine reviewer's send-back (core/machine_review.route, only with machine_qa on) is the same
    OK for one render, with the same caps."""
    if person not in APPROVERS and person != MACHINE:
        return {"ok": False, "why": "only Elle, Vincent or the machine reviewer can OK a remake"}
    try:
        import higgsfield_step as _HF
        if hasattr(_HF, "ledger_ok") and not _HF.ledger_ok():
            return {"ok": False, "why": "the list of paid renders cannot be read: the remake waits in Review -> Remakes"}
        paid = _paid(ec_id)
        cap = _HF.render_cap(ec_id)
    except Exception as exc:  # noqa: BLE001  unknown spend = no OK
        return {"ok": False, "why": f"the paid renders could not be read ({type(exc).__name__}): the remake waits in Review -> Remakes"}
    if not paid:
        return {"ok": True, "why": "no paid render yet: no remake OK is needed"}
    if len(paid) >= cap:
        return {"ok": False, "why": f"at the render cap ({len(paid)} of {cap}): the remake waits on Vincent's cap card"}
    now = _now()
    reasons = [str(r) for r in reasons or []][:15]
    with _locked() as d:
        e = d["ecs"].get(ec_id) or {"ec_id": ec_id, "created_at": now}
        if e.get("state") in ("published_as_is", "skipped"):
            return {"ok": False, "why": f"{e.get('by')} already decided this Reel in Review -> Remakes ({e.get('state')}): no remake"}
        if len(e.get("fixes") or []) >= FIX_CAP:
            return {"ok": False, "why": f"{FIX_CAP} of {FIX_CAP} fixes used: Approve for publish or Reject it in Review -> Remakes"}
        fx = {"n": len(e.get("fixes") or []) + 1, "by": person, "at": now, "reasons": reasons,
              "labels": [str(x) for x in labels or reasons][:15], "note": str(note or "")[:1000], "paid_at_fix": len(paid),
              "via": "review send-back"}
        e.setdefault("fixes", []).append(fx)
        e.update(state="fix", by=person, at=now, paid_at_ok=len(paid), frame_audit=None)
        e.pop("default_skipped_at", None)
        for k, v in (("rv_id", rv_id), ("source_url", source_url)):
            if v:
                e[k] = v
        _hist(e, "fix", f"{person} (Review send-back)", str(note or ""))
        d["ecs"][ec_id] = e
    try:
        _requeue_frames(ec_id)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "why": f"send-back by {person} = the OK for one render (Fix {fx['n']} of {FIX_CAP})"}


DEFAULT_SKIP_H = 24   # loop-1110 Phase 1.6 (TARGET): hours a remake may wait for a person before the default applies


def default_skip(now: datetime | None = None, add=None) -> list[str]:
    """loop-1110 Phase 1.6. Vincent 2026-11-10 (plan answer): a remake approval nobody answers in 24 h = "Skip it, use next source".
    Measured that day: 7 remakes waited up to 2.7 days and their Tests stayed short of Reels meanwhile. After DEFAULT_SKIP_H an
    entry still waiting is marked default_skipped_at (once). It STAYS on Review -> Remakes as waiting, so Approve / Fix / Reject /
    Approve for publish work exactly as before; nothing is rendered and nothing is spent. What changes: the Producer is told once
    (one one-off for the whole batch) to stop waiting for these and take the next source, and check() says the same."""
    out: list[str] = []
    try:
        now = now or datetime.now(timezone.utc)
        with _locked() as d:
            for ec_id, e in (d.get("ecs") or {}).items():
                if e.get("state") != "waiting" or e.get("default_skipped_at"):
                    continue
                t = _t(e.get("asked_at")) or _t(e.get("created_at"))
                if not t or (now - t).total_seconds() < DEFAULT_SKIP_H * 3600:
                    continue
                e["default_skipped_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
                _hist(e, "default_skip", "server", f"no answer in {DEFAULT_SKIP_H} h: the Producer takes the next source (Vincent 2026-11-10); still approvable here")
                out.append(ec_id)
        if out:
            day = now.astimezone(ICT).date().isoformat()
            task = {"key": f"remake-default-skip-{day}-{len(out)}-{out[0][-10:]}", "bot": "producer", "ref": f"{len(out)} remakes", "account": "Remakes with no answer (R-REMAKE-OK)",
                    "note": (f"{len(out)} remake{chr(115) if len(out) != 1 else str()} had no Review answer in {DEFAULT_SKIP_H} h: skipped by default (Vincent). Do not wait for them: "
                             f"fill their slots from the next sources. {', '.join(x[-12:] for x in out[:4])}")[:200],
                    "added_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": "remake_ok (loop-1110: default skip)", "done": False}
            if add is None:
                import review_queue as RQ
                add = RQ._oneoff_add
            add(task)
    except Exception:  # noqa: BLE001
        pass
    return out


def failed_back() -> list[str]:
    """An approved (or Fix) remake whose render was made but whose bridge job then failed comes back to Review -> Remakes
    as waiting, with the reason, so Elle decides again (readiness audit 2026-11-08: EC11 and C5 EC02 failed silently).
    Idempotent; reads the bridge queue read-only."""
    import sqlite3
    back = []
    try:
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
    except Exception:  # noqa: BLE001
        return back
    try:
        for ec_id, e in entries().items():
            if e.get("state") not in ("approved", "fix"):
                continue
            paid = _paid(ec_id)
            if len(paid) <= int(e.get("paid_at_ok") or 0):
                continue
            job = str(paid[-1].get("job_id") or "")
            row = db.execute("select state from jobs where job_id=?", (job,)).fetchone() if job else None
            if not row or row[0] not in ("failed", "cancelled", "blocked"):
                continue
            try:
                import higgsfield_step as _HF
                cap = _HF.render_cap(ec_id)
            except Exception:  # noqa: BLE001
                cap = 2
            at_cap = len(paid) >= cap
            why = (f"The approved remake was rendered ({paid[-1].get('credits', 0):g} credits) but its job {job} {row[0]}"
                   + (f" and it is at the render cap ({len(paid)} of {cap}): Approve for publish if a version is good, or Reject."
                      " Another render needs Vincent's cap card in Decisions." if at_cap else ": decide again."))
            with _locked() as d:
                x = d["ecs"].get(ec_id)
                if not x or x.get("state") not in ("approved", "fix"):
                    continue
                x.update(state="waiting", needs=why[:300], failed_job=job, asked_at=_now())
                _hist(x, "failed_back", "server", why[:200])
                d["ecs"][ec_id] = x
            back.append(ec_id)
    finally:
        db.close()
    return back


STALL_H = 6          # remakestall-1110: hours an approved remake may sit with no job and no render before a reminder (TARGET)
REWAKE_MAX = 2       # reminders per approval (TARGET)
WAKE_ITEMS = STATE / "wake_items.json"
QUEUE_URI = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
_JOB_OVER = ("completed", "failed", "cancelled", "blocked")


def _t(s) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def rewake_stalled(now: datetime | None = None) -> list[str]:
    """remakestall-1110 (Vincent 2026-11-10 "Implement the fixes"): an approved (or Fix) remake that nobody made gets its Producer
    wake again. Measured: EC05 + EC32 were approved Nov 8, their wake was cancelled while the task was parked, and a woken-then-
    cancelled wake never comes back, so no job was ever made while Review said "Remake in progress". Judged by the record, not
    the ack: state approved/fix + no new paid render + no live job for the Reel + no open wake for it + older than STALL_H.
    Max REWAKE_MAX per approval, new key each time (<key>-r1, -r2). Spends nothing itself; the approval already exists."""
    import sqlite3
    out: list[str] = []
    try:
        now = now or datetime.now(timezone.utc)
        cand = {k: e for k, e in entries().items()
                if e.get("state") in ("approved", "fix") and int(e.get("rewakes") or 0) < REWAKE_MAX}
        if not cand:
            return out
        items = (json.loads(WAKE_ITEMS.read_text(encoding="utf-8")).get("items") or {}).values()   # unreadable = do nothing
        open_keys = [str(i.get("key") or "") for i in items if i.get("state") not in ("done", "cancelled")]
        db = sqlite3.connect(QUEUE_URI, uri=True, timeout=5)
    except Exception:  # noqa: BLE001
        return out
    try:
        for ec_id, e in cand.items():
            last = max([t for t in (_t(e.get("at")), _t(e.get("rewake_at"))) if t] or [now])
            if (now - last).total_seconds() < STALL_H * 3600:
                continue
            if len(_paid(ec_id)) > int(e.get("paid_at_ok") or 0):
                continue   # a render exists: Review shows it, or failed_back() returns it
            if any(k.startswith((f"oneoff:remake-ok-{ec_id}-", f"oneoff:remake-fix-{ec_id}-")) for k in open_keys):
                continue   # the Producer still holds a wake for it
            rows = db.execute("select state from jobs where payload like ?", (f"%{ec_id}%",)).fetchall()
            if any(s[0] not in _JOB_OVER for s in rows):
                continue   # a job for this Reel is live
            n = int(e.get("rewakes") or 0) + 1
            x = dict(e)
            _wake_producer(x, str(e.get("by") or DECIDER), again=n)
            if x.get("wake_error"):
                continue
            with _locked() as d:
                y = d["ecs"].get(ec_id)
                if not y or y.get("state") not in ("approved", "fix"):
                    continue
                y.update(rewakes=n, rewake_at=_now())
                _hist(y, "rewake", "server", f"approved, never made (no job, no render): Producer reminded {n}/{REWAKE_MAX}")
                d["ecs"][ec_id] = y
            out.append(ec_id)
    except Exception:  # noqa: BLE001
        pass
    finally:
        db.close()
    return out


def waiting_count() -> int:
    return sum(1 for e in entries().values() if e.get("state") == "waiting")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "check", "seed"])
    ap.add_argument("--ec", default="")
    a = ap.parse_args()
    if a.cmd == "list":
        print(json.dumps(entries(), indent=1, ensure_ascii=False))
    elif a.cmd == "check":
        print(check(a.ec, "video"))
