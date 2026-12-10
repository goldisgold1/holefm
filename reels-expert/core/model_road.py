"""ap1128 Task 4.1: a stored road per model, so "nothing moved for N days" can be measured.

  build() -> dict   one row per model: current step, since when, what it waits on (data | accounts | Vincent | nothing), gate
  write()           build + atomic write to state/model_road.json; a failed build keeps the last good file

This is a recorded COPY. pmf_ladder.flow_state stays the one judge (called through pmf_ladder.api_get, which is what the Board,
pmf.html and the model sheet read). Nothing may read this file to decide anything: it is for measuring time on a step.
No timer: written only when someone runs it (wired into the hourly run later).

Rules (tests/test_model_road_1128.py breaks each once):
 R1 the step is the one flow_state gives (the ladder's own flow, else flow_state on its steps + fit), never computed here
 R2 `since` stays the same across runs while the step is unchanged and moves to now when the step changes;
    the first record of a model says its `since` is the first time it was seen, not when she entered the step
 R3 the gate date stays None with a reason unless the current test's sample and wait are on record; never invented
 R4 waits_on is one of data, accounts, Vincent, nothing
 R5 a failed or empty read never overwrites the last good file; writes are atomic; a half-written file reads as no history
 R6 measured numbers (rates, money, counts like "3 of 5") never land in the copy: plain step names and reasons only
    (Elle-safe; positioning and money stay in the ladder)
State: state/model_road.json = {"v": 1, "at", "source", "models": {id: row}}. Path follows MODEL_ROAD_STATE_DIR."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("MODEL_ROAD_STATE_DIR") or ROOT / "state")
WAITS = ("data", "accounts", "Vincent", "nothing")
NODE_NAMES = {"built": "Built", "accounts": "Accounts", "stage_a": "Stage A", "main_posting": "Main posting",
              "reel_persona": "Reel persona", "profile_persona": "Profile persona", "desire": "Desire", "pays": "Pays", "fit": "Fit"}
_NUM = re.compile(r"[%$]|\d+(?:[.,]\d+)?\s*(?:%|views|visits|fans|taps|of\b)")   # a measured number, not a rule word like "9-Reel window"


def _file() -> Path:
    return STATE / "model_road.json"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _ladders() -> list:
    """Live: the same ladders the Board reads (pmf_ladder.api_get as Vincent: Elle's flow is taken from these inputs too)."""
    import pmf_ladder as PL
    data, code = PL.api_get("Vincent")
    if code != 200 or not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError(f"pmf_ladder.api_get answered {code}")
    return list(data.get("models") or [])


def _flow(lad: dict) -> dict:
    """The one judge: the ladder's own flow, else flow_state on its steps + fit (same as model_sheet.flow_of)."""
    f = lad.get("flow")
    if isinstance(f, dict) and f.get("node"):
        return f
    import pmf_ladder as PL
    return PL.flow_state(lad.get("steps") or [], lad.get("fit"))


def _plain(s) -> str:
    """A reason with no numbers in it (R6). A reason that needs a number is replaced by its step's plain words."""
    s = str(s or "").strip()
    return "" if _NUM.search(s) else s


def waits_on(lad: dict, flow: dict) -> tuple:
    """(one of WAITS, plain reason). Read off the ladder's own step states; decides nothing."""
    if str(lad.get("status") or "") == "retired":
        return "nothing", "retired"
    if flow.get("node") == "fit":
        return "nothing", "at the end of the road"
    key = flow.get("ladder")
    st = next((s for s in lad.get("steps") or [] if isinstance(s, dict) and s.get("key") == key), {}) or {}
    state, sub = st.get("state"), str(st.get("sub") or "")
    nxt = _plain(lad.get("next"))
    if state == "ask":
        ask = st.get("ask") or lad.get("ask") or {}
        if (ask or {}).get("kind") == "qual":
            return "Vincent", "pick her qualification cluster (Vincent or Elle)"
        return "Vincent", _plain((ask or {}).get("label")) or nxt or "a decision is waiting"
    if key == "craft":
        return "Vincent", nxt or "finish her studio card"
    if key in ("accounts", "qualify"):
        return "accounts", nxt or "her accounts"
    if key == "money" and "money line not set" in sub:
        return "Vincent", "set her money line"
    if key == "keep":
        return "Vincent", "decide keep or drop"
    why = nxt or "the next read"
    if state == "warn":
        why = (why + "; something is stuck in the way").strip("; ")
    return "data", why


PROD_NODES = ("main_posting", "reel_persona")   # verdicts5 change 7: the steps her Production Reels move


def _records() -> dict:
    """verdicts5 change 7: the records the copy reads from its own STATE dir (campaigns, the real post log, the account -> model map).
    A missing or unreadable file = no records (the copy then says first seen and leaves the gate unlinked, as before)."""
    def rd(name):
        try:
            return json.loads((STATE / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    c, rp, md = rd("campaigns.json"), rd("reel_posts.json"), rd("models.json")
    camps = (c.get("campaigns") if isinstance(c, dict) else c) or []
    posts = (rp.get("posts") if isinstance(rp.get("posts"), list) else list(rp.values())) if isinstance(rp, dict) else []
    acc = (md.get("accounts") if isinstance(md, dict) else None) or {}
    return {"tests": [x for x in camps if isinstance(x, dict)], "posts": [x for x in posts if isinstance(x, dict)],
            "model_of": {k: (v or {}).get("model") for k, v in acc.items() if isinstance(v, dict)} if isinstance(acc, dict) else {}}


def _stamp(s) -> str | None:
    """ISO UTC. A stamp with no offset is host-local time (campaign creation writes time.strftime, host-local; see funnel_period)."""
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return _iso(d if d.tzinfo else d.astimezone())


def _override(t: dict) -> bool:
    return bool(t.get("production_provenance") == "owner_override" or t.get("production_source_evidence_result") == "OWNER_OVERRIDE"
                or isinstance(t.get("owner_override"), dict))


def _prod_tests(mid: str, rec: dict) -> list:
    """Her live Production tests of a vertical that passed Stage A (an owner override is not her road)."""
    return [t for t in rec.get("tests") or [] if (rec.get("model_of") or {}).get(t.get("profile_id")) == mid
            and t.get("ofm_stage") in ("production", "stage_b") and not t.get("archived") and not t.get("failed") and not t.get("end")
            and t.get("evidence_domain") in (None, "reel") and not _override(t)]


def _reels(rec: dict, tid) -> list:
    """Published Reels of one test in the real post log (bonus Stories left out), oldest first."""
    return sorted(str(p.get("published_at")) for p in rec.get("posts") or [] if p.get("test_id") == tid and p.get("status") == "published"
                  and p.get("kind") != "bonus" and p.get("published_at"))


def _entered(mid: str, node, rec: dict) -> str | None:
    """verdicts5 change 7: the day she reached this step, from her records. Main posting / Reel persona = the start of her first live
    Production test of a vertical that passed Stage A. Any other step: None (the copy keeps its own clock)."""
    if node not in PROD_NODES:
        return None
    ts = sorted(x for x in (_stamp(t.get("created") or t.get("start")) for t in _prod_tests(mid, rec)) if x)   # created: full time
    return ts[0] if ts else None


def _prod_gate(mid: str, rec: dict) -> dict | None:
    """verdicts5 change 7: the gate of a Production step = the one-time check (core/pos_confirm: its first 9 Reels, each read 72 h+) on
    her Production test that is posting. date = when that check reads; why says whether it held. None = no Production test."""
    tests = _prod_tests(mid, rec)
    if not tests:
        return None
    t = max(tests, key=lambda x: ((_reels(rec, x.get("id")) or [""])[-1], str(x.get("start") or x.get("created") or "")))
    import pos_confirm as PC
    pubs = _reels(rec, t.get("id"))
    out = {"test": t.get("id"), "date": None}
    if len(pubs) < PC.WINDOW:
        out["why"] = f"her Production test {t.get('id')} has not posted the Reels its check needs yet (R-POS-CONFIRM)"
        return out
    at = _parse(_stamp(pubs[PC.WINDOW - 1]))
    out["date"] = _iso(at + timedelta(hours=PC.MIN_AGE_H)) if at else None
    try:
        cid = str(((t.get("strategy_cluster") or {}).get("id") if isinstance(t.get("strategy_cluster"), dict) else t.get("strategy_cluster")) or "")
        st = (PC.for_model(mid).get(cid) or {}).get("status")
    except Exception:  # noqa: BLE001
        st = None
    out["why"] = {"confirmed": f"the Production check on {t.get('id')} held (R-POS-CONFIRM)",
                  "not_held": f"the Production check on {t.get('id')} did not hold (R-POS-CONFIRM): the vertical stays not proven and her next "
                              "Stage A goes to the next approved vertical"}.get(st, f"the Production check on {t.get('id')} reads on this date (R-POS-CONFIRM)")
    return out


def _gate(model_id: str, node=None, rec: dict | None = None) -> dict:
    """R3: the gate date only from the current test's own sample and wait. verdicts5 change 7: on a Production step the gate is linked to
    her posting Production test and its one-time check (core/pos_confirm); otherwise neither is linked to the road yet: None + why."""
    if node in PROD_NODES and rec:
        try:
            g = _prod_gate(model_id, rec)
        except Exception:  # noqa: BLE001  a gate that cannot be read stays unlinked, never guessed
            g = None
        if g:
            return g
    try:
        import test_meta as TM
        d, _ = TM._read()
        rows = [r for r in (d.get("tests") or {}).values() if isinstance(r, dict) and r.get("model") == model_id]
    except Exception:  # noqa: BLE001
        rows = []
    if not any(r.get("sample") is not None and r.get("wait_h") is not None for r in rows):
        return {"date": None, "why": "sample and wait of her current test are not on record (test_meta)"}
    return {"date": None, "why": "her current test is not linked to the road yet; the date is not guessed"}


def _previous() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    m = d.get("models") if isinstance(d, dict) else None
    return m if isinstance(m, dict) else {}


def build() -> dict:
    now = _now()
    try:
        lads = _ladders()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "at": _iso(now), "error": f"the PMF ladder could not be read: {type(e).__name__}"}
    prev = _previous()
    rec = _records()   # verdicts5 change 7
    rows = {}
    for lad in lads:
        if not isinstance(lad, dict) or not lad.get("id"):
            continue
        mid = str(lad["id"])
        fl = _flow(lad)
        node = fl.get("node")
        p = prev.get(mid) if isinstance(prev.get(mid), dict) else {}
        same = p.get("step") == node and _parse(p.get("since"))
        since = p["since"] if same else _iso(now)
        first = (p.get("since_is") == "first seen") if same else not p
        ent = _entered(mid, node, rec) if first else None   # verdicts5 change 7: the records say when she reached this step
        if ent:
            since, first = ent, False
        who, why = waits_on(lad, fl)
        days = (now - _parse(since)).total_seconds() / 86400
        rows[mid] = {"model": mid, "name": lad.get("name") or mid, "status": lad.get("status"),
                     "step": node, "step_name": NODE_NAMES.get(node, str(node)), "ladder_step": fl.get("ladder"), "strip": fl.get("strip"),
                     "since": since, "since_is": "first seen" if first else "entered", "days_on_step": round(days, 1),
                     "waits_on": who, "why": why, "gate": _gate(mid, node, rec)}
    if not rows:
        return {"ok": False, "at": _iso(now), "error": "the PMF ladder returned no models"}
    return {"ok": True, "v": 1, "at": _iso(now), "source": "pmf_ladder.api_get(Vincent) -> flow_state (a copy; never decide from it)",
            "models": rows}


def write() -> dict:
    """Build and store. A failed build leaves the last good file as it is. Safe to run twice."""
    d = build()
    if not d.get("ok"):
        return d
    out = {k: v for k, v in d.items() if k != "ok"}
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)
    return d


if __name__ == "__main__":
    r = write() if sys.argv[1:2] == ["write"] else build()
    print(json.dumps(r, indent=1))
