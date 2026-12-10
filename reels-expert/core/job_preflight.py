"""job_preflight (loop-1110 Phase 1.2): do not start a Reel job that cannot finish.

Vincent 2026-11-10: "if we set okrs i want the team of bots and hole.fm deterministic about reaching the goals". Measured that
day: 28 of 85 Reel jobs finished in 7 days; many of the dead ones were started on a Reel the server already knew it would
refuse (at its render limit, a remake waiting for a person, a source longer than the model takes). Each cost a Producer wake
and a worker slot and ended as "blocked".

check(ec_id, rv_id) answers BEFORE a job exists whether the paid steps will be allowed, with the reason and who clears it.
Read-only: it never registers a remake, never writes, never spends. It repeats the server's own gates (remake_ok, the render
cap) without their side effects, so it can only say "no" where the gate itself would say "no" later. Unknown or unreadable
= allowed (the real gate still decides at the paid step).
Used by: production_batches.copy_ready (ready copy cards named on a batch) and the MAKE_REELS to-do label (wake_events).
Off switch: state/job_preflight.json {"on": false}."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "job_preflight.json"
MANIFEST = Path("/var/lib/reel-sources/manifest.json")
MAX_SOURCE_S = 30.0   # the Producer playbook: "ffprobe the source (<= 30 s)"; jobs on longer sources ended blocked (MEASURED Nov 9)


def _on() -> bool:
    try:
        return json.loads(STORE.read_text(encoding="utf-8")).get("on") is not False
    except (OSError, ValueError):
        return True


def _source_s(card: dict) -> float | None:
    try:
        man = (json.loads(MANIFEST.read_text(encoding="utf-8")) or {}).get("items") or {}
    except (OSError, ValueError):
        return None
    best = None
    for r in card.get("source_references") or []:
        it = man.get((r or {}).get("source_reel_id")) if isinstance(r, dict) else None
        try:
            d = float((it or {}).get("duration_s"))
        except (TypeError, ValueError):
            continue
        best = d if best is None else min(best, d)
    return best


def _model_gate(card: dict) -> str:
    """models-1111: '' when at least one open Test of this card may run on its account's model (core/models.check_test);
    else the reason. A card with no Test, or a Test that cannot be read, is never blocked here."""
    import json
    import models as MD
    ids = [t.get("test_id") for t in ((card.get("workspace") or {}).get("test_assignments") or []) if isinstance(t, dict) and t.get("test_id")]
    if not ids:
        return ""
    try:
        c = json.loads((Path(__file__).resolve().parent.parent / "state" / "campaigns.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    camps = {t.get("id"): t for t in ((c.get("campaigns") if isinstance(c, dict) else c) or [])}
    why = ""
    for tid in ids:
        t = camps.get(tid)
        if not t:
            return ""
        ok, w = MD.check_test(t)
        if ok:
            return ""
        why = w
    return why


def check(ec_id: str, rv_id: str = "", card: dict | None = None, source: bool = True) -> tuple[bool, str, str]:
    """(ok, why, who clears it). ok=True also when nothing can be told. ap1128 C2: with core/slot_ready switched on, the card's
    source is checked too (downloaded, pack built, <= 30 s, no burned-in captions, used <= 4 times); source=False skips that part."""
    if not _on():
        return True, "preflight off", ""
    try:
        import higgsfield_step as HF
        import remake_ok as RO
        e = RO.entry(ec_id) or {}
        st = e.get("state")
        if st == "skipped":
            return False, "a person rejected this remake in Review", "nobody: use the next source"
        if st == "published_as_is":
            return False, "its old version was approved to post as it is", "nobody: nothing more is made"
        if not HF.ledger_ok():
            return True, "paid-render list not readable: the gate decides at the paid step", ""
        paid = HF.paid_renders(ec_id)
        n = len(paid)
        if n >= HF.render_cap(ec_id):
            return False, f"at the render limit ({n} paid renders)", "Vincent: render-limit card in Decisions"
        approved = st in ("approved", "fix") and int(e.get("paid_at_ok") or 0) == n
        if n and not approved:
            mine = RO._version_paid(ec_id, rv_id, paid) if rv_id else n
            if mine is None or mine > 0:
                if e.get("default_skipped_at"):
                    return False, "remake had no Review answer in 24 h: skipped by default", "nobody: use the next source (a later Approve re-opens it)"
                return False, "a remake: its version already had a paid render", "Elle: Approve in Review -> Remakes"
        if card is not None:
            s = _source_s(card)
            if s is not None and s > MAX_SOURCE_S:
                return False, f"its source is {s:.0f} s, over the {MAX_SOURCE_S:.0f} s the video model takes", "Strategist: pick a shorter source"
            why = _model_gate(card)
            if why:
                return False, why, "Vincent or Elle: Models page"
            if source and str(card.get("stage") or "") == "production":
                try:   # ap1128 C2 (Production direct copies, the batch slots) (Nov 28): 9 of 26 dead jobs died on the source (not downloaded, no pack, captions burned in)
                    import slot_ready as SR
                    if SR.on():
                        v = SR.check_card(card)
                        if v and not v.get("ok"):
                            return False, str(v.get("reason") or "source check failed"), (
                                "nobody: the server finishes it (download / source pack)" if v.get("wait")
                                else "nobody: the server picks the next source")
                except Exception:  # noqa: BLE001  unreadable = the paid gate decides later
                    pass
            elif source:
                try:   # blocks-1202: every other Reel card (Stage A, tests) is drafted only when its inputs exist: source file, source
                    # pack with words, caption-clean clip. MEASURED Nov 22-Dec 1: ~10 of 23 blocked Reel jobs died halfway on one of them.
                    import slot_ready as SR
                    if SR.on():
                        v = SR.check_inputs_card(card)
                        if v and not v.get("ok"):
                            return False, str(v.get("reason") or "inputs not ready"), (
                                "nobody: the server finishes it (download / source pack / caption clean)" if v.get("wait")
                                else "nobody: the server picks the next source")
                except Exception:  # noqa: BLE001  unreadable = the paid gate decides later
                    pass
    except Exception:  # noqa: BLE001  (never the reason a Reel is not made)
        return True, "preflight could not check", ""
    return True, "can start", ""


def card_ok(card: dict, source: bool = True) -> tuple[bool, str, str]:
    """A card with no video yet: startable when at least one of its versions is."""
    last = (True, "can start", "")
    rvs = [v for v in card.get("variants") or [] if not v.get("output") and not v.get("published_url")] or [{}]
    for v in rvs:
        last = check(str(card.get("id") or ""), str(v.get("id") or ""), card, source=source)
        if last[0]:
            return last
    return last


def _job_rvs() -> set | None:
    """stagea-room-1202 SIM-10: card versions a bridge job is making or has made (any state but failed / blocked / cancelled). The
    label never names them "Start now" again, so the Producer never starts a Reel the server's job starter (or the Producer itself)
    already started. None = the bridge jobs could not be read: the label names them as before."""
    try:
        import job_draft as JD
        jobs = JD.bridge_jobs(since_days=3650, strict=True)
    except Exception:  # noqa: BLE001
        return None
    if jobs is None:
        return None
    return {rv for j in jobs if j.get("state") not in ("failed", "blocked", "cancelled") for rv in j.get("rv_ids") or []}


def test_lines(test_id: str, limit: int = 12) -> dict:
    """For one Test: which missing Reels can start now, and which cannot and why. For the MAKE_REELS label. A version a bridge
    job already makes is named in neither list (stagea-room-1202)."""
    out = {"startable": [], "blocked": []}
    try:
        import reel_workspace as RW
        live = _job_rvs()
        for card in RW._read()["cards"]:
            w = card.get("workspace") or {}
            if w.get("deleted_at") or w.get("archived_at"):
                continue
            if not any(isinstance(t, dict) and t.get("test_id") == test_id for t in w.get("test_assignments") or []):
                continue
            for v in card.get("variants") or []:
                if v.get("output") or v.get("published_url"):
                    continue
                if live and str(v.get("id") or "") in live:
                    continue
                ok, why, who = check(card["id"], str(v.get("id") or ""), card)
                (out["startable"] if ok else out["blocked"]).append({"rv": str(v.get("id") or card["id"]), "why": why, "who": who})
    except Exception:  # noqa: BLE001
        pass
    out["startable"], out["blocked"] = out["startable"][:limit], out["blocked"][:limit]
    return out


PRODUCTION_STAGES = ("production", "stage_b", "production_usr_repair")   # Production may use the whole credit cap (job_starter)


def _test_room(test_id: str) -> dict | None:
    """simfix2-1202 SIM-7: the test credit room for this Test's Reels, asked of next_test.test_credit_room (the one home of that
    question; autoloop's hourly MAKE_REELS hand-out asks the same). None = it does not apply: a Production Test or a Production US
    repair may use the whole cap. A Test that cannot be read or is not found counts as a test (the stricter line). A room that
    cannot be asked = no room (fail closed, as test_credit_room itself)."""
    try:
        import state as S
        camp = S.get_campaign(test_id) or {}
        if camp.get("ofm_stage") in PRODUCTION_STAGES or camp.get("repair_of_stage") == "production":
            return None
    except Exception:  # noqa: BLE001  unknown stage: the stricter line
        pass
    try:
        import next_test as NT
        return NT.test_credit_room()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "n": 0, "why": f"test credit room could not be read ({type(exc).__name__})"}


def label(test_id: str) -> str:
    """One line, under 200 characters, for the Producer's MAKE_REELS item. simfix2-1202 SIM-7: a test's line starts with today's
    test credit room and names at most that many Reels to start; the rest wait for the next day's room (the wake shows the first
    140 characters, so the room comes first)."""
    t = test_lines(test_id)
    if not t["startable"] and not t["blocked"]:
        return ""
    short = lambda x: str(x).rsplit("-", 2)[-2] + "-" + str(x).rsplit("-", 1)[-1] if str(x).count("-") >= 2 else str(x)   # noqa: E731
    room = _test_room(test_id)
    n = None if room is None else (room.get("n") if room.get("ok") else 0)
    head, k = "", 6
    if n is not None and n <= 0:
        head, k = "No test credit room today (R-CREDIT-FLOOR): they wait for the next day's room. ", 0
    elif n is not None:
        head, k = f"Today at most {n} (test credit room, R-CREDIT-FLOOR; the rest wait for the next day's room). ", min(6, int(n))
    s = head + "Start now: " + (", ".join(short(x["rv"]) for x in t["startable"][:k]) or "none")
    if t["blocked"]:
        b = t["blocked"][0]
        s += f". Do NOT start {len(t['blocked'])}: " + ", ".join(short(x["rv"]) for x in t["blocked"][:4]) + f" ({b['why']}; {b['who']})"
    return s[:200]
