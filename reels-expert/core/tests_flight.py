"""tests-flight-1121 (Vincent Nov 21: "i still wanna see Stage A that is going out and what status in term of progress bar and if
it stuck or needed reels ... stage B ... any positioning test running", then "i need to see if accounts are being qualified and
what steps are the account as well, show it in tests"; mockup zz-final-v1, "Approve, build it").

ONE page: every account on its track, every Stage A test, every Production test and every positioning version, as progress.

Read-only assembler; ONE home per fact, nothing new is measured here:
  tests, positioning, Doctor causes, account rows  <- state/game_stats.json (the HUD feed, core/game_events.py)
  qualification count + setup checklist            <- state/qual_flow_status.json (R-QUAL-FLOW)
A number is taken from the test's own sentence on record; a sentence that does not say it gives None (the page then shows the
sentence, never a guess). Elle's answer carries no positioning. Never builds anything slow in a request: two files, re-read on change.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
PEOPLE = ("Vincent", "Elle")
TRACK = ("Setup", "Ready for Stage A", "Stage A", "Production")
_STEP = {"setup": 0, "qualifying": 1, "failed qualification": 1, "qualified": 1, "ready for stage a": 1, "stage a": 2, "production": 3}
_LOCK = threading.Lock()
_FILES: dict = {}


def _int(s):
    return int(str(s).replace(",", ""))


_PATS = (
    ("posted", "total", re.compile(r"(\d+) of (\d+) Reels posted"), _int),
    ("mature", "mature_total", re.compile(r"(\d+) of (\d+) Reels mature"), _int),
    ("reach", "reach_target", re.compile(r"reach ([\d,]+) \(target ([\d,]+)\)"), _int),
    ("us", "us_target", re.compile(r"US ([\d.]+)% \(target ([\d.]+)%\)"), float),
    ("pvr", "pvr_target", re.compile(r"PVR ([\d.]+)% \(target ([\d.]+)%\)"), float),
    ("day", "window_days", re.compile(r"day (\d+) \(window was (\d+) days?\)"), _int),
)
_DAY = re.compile(r"day (\d+) of posting")


def numbers(test: dict | None) -> dict:
    """The numbers a test's own sentences state. Missing in the text = None."""
    text = f"{(test or {}).get('why') or ''} · {(test or {}).get('window') or ''}"
    out = {}
    for a, b, pat, conv in _PATS:
        m = pat.search(text)
        out[a], out[b] = (conv(m.group(1)), conv(m.group(2))) if m else (None, None)
    if out["day"] is None:
        m = _DAY.search(text)
        out["day"] = int(m.group(1)) if m else None
    return out


def _row(model: dict, lane: dict, starved: str | None) -> dict:
    t = lane.get("test") or {}
    n = numbers(t)
    stuck, why = False, ""
    if lane.get("state") != "production" and None not in (n["posted"], n["total"], n["day"], n["window_days"]) \
            and n["posted"] < n["total"] and n["day"] > n["window_days"]:
        left = n["total"] - n["posted"]
        stuck = True
        why = f"{left} Reel{'s' if left != 1 else ''} still to post, past its window." + (f" Doctor: {starved}." if starved else "")
    nx = lane.get("next") if isinstance(lane.get("next"), dict) else None
    return {"model": model.get("model"), "name": model.get("name"), "handle": lane.get("handle"), "test_id": t.get("id"),
            "cluster": t.get("cluster"), "why": t.get("why") or "", "window": t.get("window") or "", "verdict": t.get("verdict") or "",
            **n, "stuck": stuck, "stuck_why": why,
            "next": {"cluster": nx.get("cluster"), "label": nx.get("label"), "by": nx.get("by"), "date": nx.get("date"),
                     "waits": nx.get("by") not in PEOPLE} if nx and nx.get("cluster") else None}


def _positionings(game: dict) -> list:
    ps = game.get("positionings")
    ps = list(ps.values()) if isinstance(ps, dict) else ps if isinstance(ps, list) else []
    ps = [p for p in ps if isinstance(p, dict)]
    if not ps and isinstance(game.get("positioning"), dict):
        ps = [game["positioning"]]
    out = []
    for p in ps:
        if not p.get("pos"):
            continue
        px = p.get("pixel") if isinstance(p.get("pixel"), dict) else {}
        out.append({"model": p.get("model"), "pos": p.get("pos"), "pos_name": p.get("pos_name"), "status": p.get("status"),
                    "plain": p.get("plain") or "", "live_at": p.get("live_at"), "rule": p.get("rule") or {},
                    "clusters": [{"id": c.get("id"), "reach": c.get("reach"), "pvr": c.get("pvr"), "attention": bool(c.get("attention"))}
                                 for c in p.get("clusters") or [] if isinstance(c, dict)],
                    "read": {"status": px.get("status"), "face": px.get("face") or ""}, "stuck": px.get("status") == "red"})
    return out


def _model_of(handle: str | None, game: dict) -> str | None:
    """The model whose Tests board carries this account (the account list itself names no model)."""
    h = str(handle or "").lstrip("@").lower()
    if not h:
        return None
    for m in game.get("tests") or []:
        for l in (m.get("lanes") or []) if isinstance(m, dict) else []:
            lh = str((l or {}).get("handle") or "").lstrip("@").lower()
            if lh and (lh == h or h.endswith(" " + lh)):
                return m.get("name") or m.get("model")
    return None


def _accounts(game: dict, qual: dict) -> dict:
    v = qual.get("view") if isinstance(qual.get("view"), dict) else {}
    by = {}
    for a in v.get("accounts") or []:
        if isinstance(a, dict):
            for k in (a.get("label"), a.get("handle")):
                if k:
                    by[k] = a
    rows = []
    for r in ((game.get("coo") or {}).get("barracks") or []):
        if not isinstance(r, dict):
            continue
        q = by.get(r.get("handle")) or {}
        ck = q.get("checklist") if isinstance(q.get("checklist"), dict) else None
        st = q.get("account_status") if isinstance(q.get("account_status"), dict) else {}
        rows.append({"handle": r.get("handle"), "model": _model_of(r.get("handle"), game), "stage": r.get("stage"), "step": _STEP.get(str(r.get("stage") or "").lower()),
                     "failed": str(r.get("stage") or "").lower() == "failed qualification",
                     "day": r.get("day"), "next": r.get("next") or "", "owner": r.get("owner") or "", "stuck": r.get("state") == "red",
                     "setup_day": q.get("setup_day"), "connected": st.get("zernio_connected") if "zernio_connected" in st else None,
                     "checklist": {"done": ck.get("done"), "total": ck.get("total"),
                                   "left": [{"label": i.get("label"), "who": i.get("who")} for i in ck.get("items") or []
                                            if isinstance(i, dict) and not i.get("done")]} if ck else None})
    return {"summary": v.get("summary"), "qualified": v.get("qualified"), "target": v.get("target"), "gap": v.get("gap"),
            "track": list(TRACK), "rows": rows}


def view(game: dict, qual: dict, person: str | None) -> dict:
    game, qual = game or {}, qual or {}
    starved = {d.get("model"): d.get("label") for d in game.get("doctor") or []
               if isinstance(d, dict) and d.get("id") == "test_starved" and not d.get("cleared")}
    stage_a, production, idle = [], [], []
    for m in game.get("tests") or []:
        if not isinstance(m, dict):
            continue
        live = [l for l in m.get("lanes") or [] if isinstance(l, dict) and l.get("test")]
        if not live and m.get("name"):
            idle.append(m["name"])
        for l in live:
            (production if l.get("state") == "production" else stage_a).append(_row(m, l, starved.get(m.get("model"))))
    acc = _accounts(game, qual)
    pos = _positionings(game) if person != "Elle" else None
    stuck = sum(1 for t in stage_a + production if t["stuck"]) + sum(1 for r in acc["rows"] if r["stuck"]) \
        + sum(1 for p in pos or [] if p["stuck"])
    out = {"ok": True, "person": person, "read_at": game.get("read_at"), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "counts": {"stage_a": len(stage_a), "production": len(production), "positioning": len(pos) if pos is not None else None,
                      "stuck": stuck},
           "models": [m.get("name") or m.get("model") for m in game.get("tests") or [] if isinstance(m, dict) and (m.get("name") or m.get("model"))],
           "accounts": acc, "stage_a": stage_a, "production": production, "idle": idle}
    if pos is not None:
        out["positioning"] = pos
    return out


def _file(name: str, default):
    p = STATE / name
    try:
        m = p.stat().st_mtime
    except OSError:
        return default
    with _LOCK:
        hit = _FILES.get(name)
        if hit and hit[0] == m:
            return hit[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    with _LOCK:
        _FILES[name] = (m, v)
    return v


def api_get(person: str | None) -> tuple:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    try:
        return view(_file("game_stats.json", {}), _file("qual_flow_status.json", {}), person), 200
    except Exception as exc:  # noqa: BLE001  a read page answers plainly, never a stack trace
        return {"ok": False, "error": f"The Tests page could not be read ({type(exc).__name__})."}, 503
