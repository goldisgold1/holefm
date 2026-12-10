"""plan-1124 (Vincent Nov 24 "Yes, build it", mockup plan_v1): plan an account's next first test from the Board's Next box.

Read:  the pool of new clusters, the same have / need the Board shows (supply_refill: usable - in_use of 14 per live cluster;
       held, archived and Production clusters left out), plus "tested before" from every Reel test on record.
Write: the existing Tests board person pick (tests_board.pick), so there is one writer. Undo puts the previous pick back.
Rules the server checks (a page or a bot that forgets gets refused): a test account (first test / qualified / warm-up),
a new cluster (never tested), 14 sources. Vincent plans any test account; Elle plans warm-up accounts only.
The warm-up test itself posts from the bank by itself; the box plans the first test that follows it.
ap1129 L1: a cluster that failed Stage A for her model "with a pop" may be planned ONCE more, exactly when the machine's picker
(core/next_test.rank_clusters) would allow it: both ask core/stagea_retry.retry_for_account, which answers nothing until the rule
R-STAGEA-POP-RETRY is in force. test_plan never decides a retry on its own.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
PEOPLE = ("Vincent", "Elle")
TESTER = ("stage_a", "qualified", "qualifying")
STATE_WORDS = {"production": "main posting", "stage_a": "first tests", "qualified": "qualified", "qualifying": "warm-up",
               "not set up": "setup", "failed": "stopped"}


def _words(slug: str) -> str:
    s = re.sub(r"[_\-]+", " ", str(slug or "")).strip()
    return s[:1].upper() + s[1:] if s else ""


def pool(src: dict, tested: set, names: dict | None = None, model: str | None = None, retry: dict | None = None) -> list:
    """Pure. Every live new cluster: {cluster, name, have, need, ready, why}. Ready = 14 sources and never tested. Ready first.
    upbank-1125 Task 0.8: `model` = the account's model; its own hold and its own tests (pass tested_live(model)). None = a view
    for no model (held for every live model).
    ap1129 L1: `retry` = {cluster: stagea_retry status} the picker's own retry check allowed for this account (retry_live); such a
    cluster is not "tested before" (it carries retry_why); the source and bank checks still apply. None / {} = today."""
    import cluster_bank as CB
    names = names or {}
    sc, sup, hold = src.get("source_clusters") or {}, src.get("source_supply") or {}, src.get("stage_a_hold") or {}
    skip = (CB.held(model, hold) if model else CB.held_all(hold)) | CB.kept(hold)
    skip |= {str(k).upper() for k in (sc.get("archived") or {})}
    tested = {str(c).upper() for c in tested or ()}
    retry = {str(k).upper(): v for k, v in (retry or {}).items()}
    out = []
    for cid, row in (sc.get("discovered") or {}).items():
        if not isinstance(row, dict) or not row.get("live") or str(cid).upper() in skip:
            continue
        v = sup.get(cid) or {}
        if v.get("production"):
            continue
        have, need = int(v.get("usable") or 0) - int(v.get("in_use") or 0), int(v.get("threshold") or 14)
        new = str(cid).upper() not in tested or str(cid).upper() in retry   # ap1129 L1: the picker's one pop retry
        bank_why = None
        if CB.bank_on() and CB.state_of(cid, sc) != "bank":   # upbank-1125 Task 2.3 (R-BANK-GATE): a first test needs a bank cluster
            bank_why = "; ".join(CB.gate({"bank": CB.bank_of(sc, cid)})["miss"]) or "the server has not measured it yet"
        why = (None if new and have >= need and not bank_why else "tested before" if not new
               else f"needs {need - have} more sources" if have < need else f"not in the bank yet: {bank_why}")
        out.append({"cluster": str(cid).upper(), "name": names.get(str(cid).upper()) or _words(row.get("name")) or str(cid),
                    "have": have, "need": need, "ready": why is None, "why": why, "bank_why": bank_why,
                    "retry_why": (retry.get(str(cid).upper()) or {}).get("why") if str(cid).upper() in retry else None,
                    "examples": [e.get("handle") for e in row.get("examples") or [] if isinstance(e, dict) and e.get("handle")][:3]})
    return sorted(out, key=lambda o: (not o["ready"], o["why"] == "tested before", -o["have"], o["cluster"]))


def plannable(state: str, person: str | None) -> bool:
    return person in PEOPLE and state in TESTER and (person == "Vincent" or state == "qualifying")


def refuse(state: str, person: str | None, opt: dict | None) -> str | None:
    """Pure. None = the pick may be saved; else the plain reason it is refused."""
    if person not in PEOPLE:
        return "Only Vincent or Elle plan tests."
    if state not in TESTER:
        return f"Only test accounts get a first test (this one is in {STATE_WORDS.get(state, state or 'setup')})."
    if person == "Elle" and state != "qualifying":
        return "Elle plans warm-up accounts only."
    if not opt:
        return "Pick a cluster from the list."
    if opt.get("why") == "tested before":
        return f"{opt['name']} was tested before. Pick a new cluster."
    if opt.get("bank_why"):
        return f"{opt['name']} is not in the bank yet: {opt['bank_why']}."
    if opt.get("have", 0) < opt.get("need", 14):
        return f"{opt['name']} has {opt['have']} of {opt['need']} sources. Add creators first."
    return None


def plan(person: str | None, acct: dict, cluster: str, options: list, write) -> dict:
    """Check, then the one write: write(model, profile_id, cluster, person) = tests_board.pick. Nothing is written on a refusal."""
    cid = str(cluster or "").strip().upper()
    opt = next((o for o in options or [] if o["cluster"] == cid), None)
    why = refuse(str(acct.get("state") or ""), person, opt)
    if why:
        return {"ok": False, "error": why}
    r = write(acct["model"], acct["profile_id"], cid, person) or {}
    return {"ok": True, "planned": {"cluster": cid, "name": opt["name"], "handle": acct["handle"]}, "switched_test": r.get("switched_test")}


def overlay(feed: list, choices: dict, pid_of: dict, names: dict | None = None) -> list:
    """Pure. The Board's feed with each test lane's Next = a person's pick not used yet (shown at once, not at the next rebuild)."""
    names = names or {}
    out = copy.deepcopy(feed or [])
    for m in out:
        for ln in m.get("lanes") or []:
            pk = (choices or {}).get("pick:" + str(pid_of.get(ln.get("handle")) or "")) or {}
            if ln.get("state") in TESTER and pk.get("cluster_id") and not pk.get("used_at"):
                c = str(pk["cluster_id"]).upper()
                ln["next"] = {"cluster": c, "label": names.get(c) or pk.get("label") or c, "by": pk.get("by"), "date": None}
    return out


def warmup_rows(feed: list) -> list:
    """Pure. Elle's Accounts rows: each warm-up account and the first test planned after it (None = not planned yet)."""
    return [{"handle": ln.get("handle"), "next": (ln.get("next") or {}).get("label") or (ln.get("next") or {}).get("cluster") or None}
            for m in feed or [] for ln in m.get("lanes") or [] if ln.get("state") == "qualifying"]


def undo_choice(ch: dict, pid: str, person: str | None) -> tuple:
    """Pure. (new choices, cluster put back or None). Only the person who planned it, or Vincent."""
    key = "pick:" + str(pid)
    cur = (ch or {}).get(key)
    if not cur:
        raise ValueError("Nothing planned on this account to undo.")
    if person not in PEOPLE or (person != "Vincent" and cur.get("by") != person):
        raise PermissionError("Only the person who planned it, or Vincent, can undo it.")
    new = dict(ch)
    prev = cur.get("previous") or {}
    if prev.get("cluster_id"):
        new[key] = {k: prev.get(k) for k in ("cluster_id", "by", "at")}
        new[key]["basis"] = "Tests board (undo)"
        return new, prev["cluster_id"]
    new.pop(key)
    return new, None


# ------------------------------------------------------------------ live (files only; the write is tests_board.pick)
def _j(name, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def tested_live(model: str | None = None) -> set:
    """Clusters with a Reel test on record. upbank-1125 Task 0.8: with `model`, only tests run for that model (R-CLUSTER-PER-MODEL);
    None = every model (display only)."""
    import next_test as NT
    import state as S
    import tests_board as TB
    tests = [t for t in S.get_campaigns() or [] if isinstance(t, dict) and TB._is_reel_test(t)]
    import cluster_bank as CB
    if model and CB.per_model_on():
        import models as M
        accs = M.accounts(M.load())
        tests = [t for t in tests if CB.model_of_test(t, accs) == model]
    return {c for c in (NT._cluster_id(t) for t in tests) if c}


def retry_live(account_id: str | None, tested: set) -> dict:
    """ap1129 L1: {cluster: status} of the tested clusters the machine's picker may pick once more for this account's model (a Stage
    A failed with a pop). The picker's own call, core/stagea_retry.retry_for_account (gated inside on R-STAGEA-POP-RETRY being in
    force); no account, the rule off or any error = {} = "tested before", as today."""
    if not account_id or not tested:
        return {}
    try:
        import stagea_retry as SRT
        return SRT.retry_for_account(str(account_id), {c for c in tested if c}) or {}
    except Exception:  # noqa: BLE001  never blocks the box; no retry is today's answer
        return {}


def options_live(model: str | None = None, account_id: str | None = None) -> list:
    import plain_names as PN
    import supply_refill as SR
    tested = tested_live(model)
    return pool(SR._sources(), tested, PN.names(), model=model, retry=retry_live(account_id, tested) if model else {})


def account_live(handle: str) -> dict | None:
    import models as M
    h = "@" + str(handle or "").strip().lstrip("@").lower()
    a = next((x for x in M.accounts(M.load()) if "@" + str(x.get("handle") or "").lstrip("@").lower() == h), None)
    if not a:
        return None
    state = None
    for ln in ((_j("tests_board_cache.json", {}) or {}).get(a.get("model")) or {}).get("board", {}).get("lanes") or []:
        if str(ln.get("profile_id")) == str(a.get("profile_id")):
            state = ln.get("state")
    return {"handle": h, "profile_id": str(a.get("profile_id")), "model": a.get("model"), "state": state or ""}


def pid_map() -> dict:
    import models as M
    return {"@" + str(x.get("handle") or "").lstrip("@").lower(): str(x.get("profile_id")) for x in M.accounts(M.load())}


def api_get(q: dict, person: str | None) -> tuple:
    h = q.get("handle")
    h = h[0] if isinstance(h, list) else h
    if not h:
        return {"ok": True, "options": options_live()}, 200
    a = account_live(h)
    if not a:
        return {"ok": False, "error": "No such account."}, 404
    opts = options_live(a.get("model"), a.get("profile_id"))   # upbank-1125: her model decides "tested before" and the hold (L1: and the pop retry)
    return {"ok": True, "account": dict(a, state_words=STATE_WORDS.get(a["state"], a["state"]), can_plan=plannable(a["state"], person),
                                        why_not=None if plannable(a["state"], person) else refuse(a["state"], person, {"name": "", "have": 14, "need": 14})),
            "options": opts}, 200


def api_post(body: dict, person: str | None) -> tuple:
    import cluster_choice as CC
    import tests_board as TB
    if person not in PEOPLE:
        return {"ok": False, "error": "Only Vincent or Elle plan tests."}, 403
    a = account_live(str(body.get("handle") or ""))
    if not a:
        return {"ok": False, "error": "No such account."}, 404
    if body.get("undo"):
        try:
            with TB._LOCK:
                ch = CC._read()
                cur = ch.get("pick:" + a["profile_id"]) or {}
                new, back = undo_choice(ch, a["profile_id"], person)
                CC._write(new)
                TB._MEMO.pop(a["model"], None)
            if cur.get("switched_test") and back:   # the pick had switched an opened test with nothing posted: switch it back
                try:
                    CC.choose(cur["switched_test"], back, by=person + " (Board undo)", basis="Tests board")
                except ValueError:
                    pass
            _fresh()
            return {"ok": True, "undone": True, "back": back}, 200
        except PermissionError as e:
            return {"ok": False, "error": str(e)}, 403
        except ValueError as e:
            return {"ok": False, "error": str(e)}, 400

    def write(model, pid, cid, who):
        r = TB.pick(model, pid, cid, who)
        if r.get("switched_test"):   # remembered on the pick, so Undo can switch it back
            ch = CC._read()
            if (ch.get("pick:" + pid) or {}).get("cluster_id") == cid:
                ch["pick:" + pid]["switched_test"] = r["switched_test"]
                CC._write(ch)
        return r
    try:
        r = plan(person, a, str(body.get("cluster") or ""), options_live(a.get("model"), a.get("profile_id")), write)   # upbank-1125: per model
    except PermissionError as e:
        return {"ok": False, "error": str(e)}, 403
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400
    if r.get("ok"):
        _fresh()
    return r, (200 if r.get("ok") else 400)


def _fresh() -> None:
    """The Board's Today is memoized 60 s: after a plan or an undo it is rebuilt, so the Next box shows it at once."""
    try:
        import today_view as TV
        TV.forget()
    except Exception:  # noqa: BLE001
        pass
