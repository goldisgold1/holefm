"""today-1124 (Vincent Nov 24 "Build both", mockups vincent_today_v2 / elle_today_v3): the Board's "Today, in order" steps.

The HUD keeps its own Decide card (Vincent) and Calendar intact; this part draws the WORK STEPS next to them, in the person's order:
  Vincent: Reel sourcing (Stage A pipeline + one bar per cluster being made) -> Positioning work (her persona picks + profile text)
           -> his day steps (planner) count.
  Elle:    Alerts + stuck (Doctor items that are hers) -> Decide now with pictures (her Do now rows; Review / Bonus posters from the
           warm Review cache) -> Rounds (each publishing route's state today + FB1-3 "Reel published?" ticks) -> Stories + carousel
           supply -> Accounts + profile -> Reel supply watch (she flags Vincent; Reels are his to pick).
Read-only except the Rounds ticks (state/rounds.json, owned here). Never invents: a number not on record is None ("not read").
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
ROUNDS = STATE / "rounds.json"
PEOPLE = ("Vincent", "Elle")
ICT = timezone(timedelta(hours=7))
TTL = 60
_LOCK = threading.Lock()
_MEMO: dict = {}
_BUILDING: dict = {}   # speed1127: one build lock per person (single flight)
_GEN = [0]             # speed1127: forget() bumps it; a build that started before a save is not kept
PROFILE_KEYS = ("bio", "bio_cta", "avatar", "highlights", "grid", "pinned", "stories")


def _j(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def today_ict(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(ICT).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- shared: Reel supply (Stage A pipeline + clusters being made)
def reel_supply(tracker_box: dict | None, supply_need: dict | None, discovered: dict | None, merged: dict | None) -> dict:
    """Pure. Stage A ready (the tracker's stagea_ready box) + one row per cluster in Production / in a Test (weeks of fresh sources)
    + the discovery pipeline (new clusters this week, last merge)."""
    b = tracker_box or {}
    rows = []
    for k, v in sorted(((supply_need or {}).get("clusters") or {}).items()):
        if isinstance(v, dict) and v.get("kind") in ("production", "in_test"):
            rows.append({"cluster": k, "kind": v.get("kind"), "weeks": v.get("weeks_left"), "low": bool(v.get("low"))})
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    disc = [v for v in (discovered or {}).values() if isinstance(v, dict) and v.get("live")]
    new7 = sum(1 for v in disc if str(v.get("created_at") or v.get("discovered_at") or "")[:10] >= week_ago)
    last_merge = max((str((m or {}).get("at") or "")[:10] for m in (merged or {}).values() if isinstance(m, dict)), default=None) or None
    return {"ready": b.get("value"), "ready_need": 2, "ready_face": b.get("face"), "clusters": rows, "new_7d": new7,
            "live_new": len(disc), "last_merge": last_merge}


# ---------------------------------------------------------------- Vincent
def vincent_steps(supply: dict, persona: dict | None, planner: dict | None) -> list:
    pe = persona or {}
    picks = [{"label": "Pick her wardrobe + hairstyle", "done": bool(pe.get("wardrobe")) and bool(pe.get("hair_ref") or pe.get("hairstyle")),
              "open": "persona"},
             {"label": f"Write her profile ({sum(1 for k in PROFILE_KEYS if str(pe.get(k) or '').strip())} of {len(PROFILE_KEYS)}) · Elle puts it up",
              "done": all(str(pe.get(k) or "").strip() for k in PROFILE_KEYS), "open": "persona"}]
    st = (planner or {}).get("steps") or []
    done = sum(1 for s in st if s.get("done"))
    return [
        {"key": "sourcing", "title": "Reel sourcing", "why": "yours: Stage A and Production sources",
         "pr": f"{supply.get('ready') if supply.get('ready') is not None else '?'} of {supply['ready_need']} ready", "supply": supply,
         "open": "sourcing", "red": (supply.get("ready") or 0) < supply["ready_need"]},
        {"key": "positioning", "title": "Positioning work", "why": "Scarlett: her persona picks and profile text",
         "pr": f"{sum(1 for p in picks if not p['done'])} to do", "items": picks, "red": any(not p["done"] for p in picks)},
    ]


# ---------------------------------------------------------------- Elle
def _fb_rows(accounts: list) -> list:
    """FB1-FB3 by number (two records of the same page count once)."""
    seen = {}
    for a in accounts or []:
        if a.get("platform") != "facebook":
            continue
        m = re.search(r"(\d)\s*\)?\s*$", str(a.get("handle") or "")) or re.search(r"(\d)$", str(a.get("profile_id") or ""))
        if m and m.group(1) not in seen:
            seen[m.group(1)] = {"id": f"FB{m.group(1)}", "label": f"FB{m.group(1)} · {re.sub(r'[(—-].*$', '', str(a.get('handle') or '')).strip()}"}
    return [seen[k] for k in sorted(seen)]


def rounds_view(publishing: dict | None, fb: list, ticks: dict) -> dict:
    """Pure. Each publishing route's state today (automation's own read) + the FB 'Reel published?' rows with today's ticks."""
    routes = [{"content": r.get("content"), "route": r.get("route"), "state": r.get("state"), "color": r.get("color") or "",
               "late": [f"{x.get('label')}: {x.get('text')}" for x in (r.get("late") or [])][:4]}
              for r in (publishing or {}).get("routes") or [] if isinstance(r, dict)]
    rows = [{**f, "tick": ticks.get(f["id"])} for f in fb]
    red = sum(1 for r in routes if r["color"] == "red")
    left = sum(1 for r in rows if not r["tick"])
    return {"routes": routes, "fb": rows, "red": red, "to_tick": left}


def _pics(items: list, n: int = 3) -> list:
    return [{"img": x.get("poster") or x.get("thumb"), "label": (x.get("account") or x.get("title") or "")[:24]}
            for x in items if (x.get("poster") or x.get("thumb"))][:n]


def elle_decide(do_now: list, review: dict) -> list:
    """Pure. Her Do now rows as picture cards. review = {tab: items} from the warm Review cache."""
    flow = {"phone": ["Review", "Posting", "Reads"], "review": ["Making", "Review", "Posting"], "stories": ["Supply", "Stories", "Posting"],
            "accounts": ["Accounts", "Setup", "Stage A Ready"], "bonus": ["Review", "Bonus", "Facebook"]}
    held = {"phone": "Posting", "review": "Review", "stories": "Stories", "accounts": "Accounts", "bonus": "Bonus"}
    out = []
    for r in do_now or []:
        k = str(r.get("key") or "")
        base = k.split(":")[0]
        pics = []
        if base == "review":
            pics = _pics((review.get("stage_a") or []) + (review.get("production") or []))
        elif base == "bonus":
            pics = _pics(review.get("bonus") or [])
        elif base == "stories":
            pics = _pics(review.get("stories") or [])
        steps = flow.get(base) or flow.get("accounts" if base == "setup" else "", [])
        out.append({"key": k, "title": r.get("title") or r.get("label"), "sub": r.get("sub") or "", "btn": r.get("btn"), "open": r.get("open"),
                    "tone": r.get("tone") or "", "n": r.get("n"), "pics": pics, "tile": "phone" if base == "phone" else None,
                    "flow": [{"name": s, "held": s == held.get(base, held.get("accounts") if base == "setup" else None)} for s in steps]})
    return out


def elle_steps(doctor: list, decide: list, rounds: dict, inputs: dict | None, accounts: dict | None, profile: dict | None,
               supply: dict) -> list:
    mine = [d for d in doctor or [] if isinstance(d, dict) and d.get("owner") == "Elle" and not d.get("cleared")]
    inp, acc = inputs or {}, accounts or {}
    return [
        {"key": "alerts", "title": "Alerts", "why": "account status is read daily by automation; what is stuck on you", "pr": str(len(mine)),
         "items": [{"label": f"{d.get('label')} · {d.get('fix')}", "done": False} for d in mine][:5], "red": bool(mine)},
        {"key": "decide", "title": "Decide now", "why": "picture first · gold = do now", "pr": f"{len(decide)} cards", "cards": decide,
         "red": any(c["tone"] == "red" for c in decide)},
        {"key": "rounds", "title": "Rounds · did everything go out?", "why": "automation fills each route; you tick Facebook and fix any red",
         "pr": f"{rounds['red']} red · {rounds['to_tick']} to tick", "rounds": rounds, "red": bool(rounds["red"] or rounds["to_tick"])},
        {"key": "supply", "title": "Supply · Stories + carousels", "why": "you source and pick these",
         "pr": f"{(inp.get('stories_needed') or 0) + (inp.get('carousels_needed') or 0)} short",
         "bars": [{"label": "Stories (14 days)", "value": f"{inp.get('stories_needed')} short" if inp.get("stories_needed") is not None else "not read",
                   "pct": 0 if inp.get("stories_needed") else 100},
                  {"label": "Carousel sources", "value": f"{inp.get('carousels_needed')} short" if inp.get("carousels_needed") is not None else "not read",
                   "pct": 0 if inp.get("carousels_needed") else 100}],
         "open": "sourcing", "red": bool(inp.get("stories_needed") or inp.get("carousels_needed"))},
        {"key": "accounts", "title": "Accounts · profile", "why": "made → setup → profile → Stage A (6 distinct ECs, zero RV2)",
         "pr": f"{acc.get('qualified')} / {acc.get('target')}",
         "bars": [{"label": "Stage A Ready", "value": f"{acc.get('qualified')} / {acc.get('target')}",
                   "pct": round(100 * (acc.get("qualified") or 0) / acc["target"]) if acc.get("target") else 0},
                  {"label": "Profiles put up", "value": f"{(profile or {}).get('done', 0)} / {(profile or {}).get('total', 0)}" if (profile or {}).get("total") else "waits on Vincent's text",
                   "pct": round(100 * profile["done"] / profile["total"]) if (profile or {}).get("total") else 0}],
         "items": [{"label": f"{s.get('label')} setup: {s.get('left')} steps left", "done": False} for s in acc.get("setups") or []]
                  + ([{"label": f"{acc.get('make')} accounts to make ({acc.get('rate_pct')}% pass)", "done": False}] if acc.get("make") else []),
         "open": "accounts", "red": (acc.get("qualified") or 0) < (acc.get("target") or 0)},
        {"key": "reelwatch", "title": "Reel supply watch", "why": "Vincent picks Reels; you keep the pipeline filled and flag him",
         "pr": f"{supply.get('ready') if supply.get('ready') is not None else '?'} of {supply['ready_need']} ready", "supply": supply,
         "open": "sourcing", "red": (supply.get("ready") or 0) < supply["ready_need"]},
    ]



# ---------------------------------------------------------------- workflow v4 (Vincent Nov 24 "IMPLEMENT ALL TASK";
# mockups workflow_v4 / elle_workflow_v4): Today = sections by kind; the Decide box is split into them.
# plain-1124 (Vincent: "I hate IDS an jargon"): the strip's words, no codes
ROAD = [("craft", "Build her"), ("accounts", "Accounts")]
GATES = [("cluster", "Gets views"), ("pos", "Profile visits"), ("profile", "Bio taps"), ("desire", "Wants her"),
         ("first_ppv", "First buy"), ("repeat", "Buys again"), ("money", "Makes money")]
_MONEY = re.compile(r"\$|\bspend|\bbudget|top.?up|render (?:cap|limit)|paid render", re.I)
_TEST = re.compile(r"^\s*Test\b|\bStage A pick|\bqualification test|\bwindow read", re.I)
_POS = re.compile(r"persona|wardrobe|hair|face\b|\bPOS\b|position|profile text", re.I)


def split_cards(cards: list) -> dict:
    """Pure. Decide cards by kind: money (render cap, spend), tests, pos, rules (loop orders, owners, everything else)."""
    out = {"money": [], "tests": [], "pos": [], "rules": []}
    for c in cards or []:
        t = str(c.get("title") or "")
        if c.get("key") == "doctor:render_cap" or _MONEY.search(t):
            k = "money"
        elif _TEST.search(t):
            k = "tests"
        elif _POS.search(t) and not c.get("problem"):
            k = "pos"
        else:
            k = "rules"
        out[k].append(c)
    return out


def model_strip(ladders: list, coo: bool) -> list:
    """Pure. One row per model: setup road + the 7 fit gates, one cell HERE. Elle (coo) sees states only, never a number."""
    out = []
    for m in ladders or []:
        steps = {s.get("key"): s for s in m.get("steps") or []}
        gates = {g.get("key"): g for g in ((m.get("fit") or {}).get("gates") or [])}
        cells = []
        road_cells = list(ROAD) + ([("qualify", "Warm up")] if "qualify" in steps else [])
        for k, n in road_cells:
            s = steps.get(k) or {}
            st = "done" if s.get("state") == "done" else "open" if s.get("state") in ("active", "warn") else "todo"
            cells.append({"key": k, "name": n, "state": st, "value": None if coo else s.get("value")})
        for k, n in GATES:
            g = gates.get(k) or {}
            st = "done" if g.get("state") == "done" else "here" if g.get("state") == "here" else "todo"
            cells.append({"key": k, "name": n, "state": st, "value": None if coo else g.get("value")})
        try:   # upbank-1125 6b: one PMF truth: HERE is pmf_ladder.flow_state's cell, never computed here
            import model_sheet as _MS
            hk = _MS.flow_of(m)["strip"]
        except Exception:  # noqa: BLE001  no flow = no HERE rather than a second guess
            hk = None
        for c in cells:
            if c["state"] == "here" and c["key"] != hk:
                c["state"] = "todo"
            if c["key"] == hk:
                c["state"] = "here"
        here = next((c for c in cells if c["state"] == "here"), None)
        nxt = re.sub(r"^Open the studio:\s*", "", str(m.get("next") or "")).strip()
        if coo:
            note = "your part: accounts, profile, posting" if m.get("status") == "live" else "nothing for you yet · accounts after craft"
        elif m.get("pos") and here and here["key"] in dict(GATES):
            note = f"{m['pos'].get('name') or 'her position'} · {here.get('value')}"
        else:
            note = f"next: {nxt}" if nxt else ""
        out.append({"id": m.get("id"), "name": m.get("name"), "status": m.get("status"), "cells": cells, "note": note})
    return out


# ---------------------------------------------------------------- battle-v8 (Vincent Nov 24 "build it", mockup battlefield_v8)
STAGE_WORDS = {"stage_a": "first test", "usr_repair": "repair test", "production": "main posting", "qualifying": "warm-up test",
               "pvr_gate": "profile-visit test"}


def test_steps(stage: str, ready: dict | None, making: dict | None, reels: list | None, verdict) -> list:
    """Pure. A test as steps [{name, state: done|now|late|todo}] from its own record: ready = war_decide's sample/wait read,
    making = Reels per making step, reels = its Reels being made (state), verdict = the test's verdict text."""
    r = ready or {}
    n, of = int(r.get("n") or 0), int(r.get("of") or 0)
    v = str(verdict or "").strip()
    closed = bool(v) and v.lower() not in ("not yet", "none", "-")
    if stage == "production":
        names = [f"Make {of}" if of else "Make", f"Post {of}" if of else "Post", f"Maturing {n} of {of}" if of else "Maturing", "Read", "Verdict"]
        cur = 3 if r.get("state") == "ready" else 2
    else:
        work = sum(int(c or 0) for k, c in (making or {}).items() if k not in ("Posted", "Source"))
        stuck = sum(1 for x in reels or [] if str(x.get("state")) in ("blocked", "failed"))
        mk = "Make" + (f" · {work} in work" if work else "") + (f" · {stuck} stuck" if stuck else "")
        names = ["Sources", mk, f"Post {n} of {of}" if of else "Post", "Read", "Verdict"]
        cur = 3 if r.get("state") == "ready" else 1 if work else 2
    out = []
    for i, nm in enumerate(names):
        st = "done" if closed or i < cur else "now" if i == cur else "todo"
        out.append({"name": nm, "state": st})
    if not closed and r.get("state") == "short" and out[2]["state"] == "todo":
        out[2]["state"] = "late"
    if closed:
        out[-1]["name"] = f"✓ {v}"
    return out


_NUMS = re.compile(r"\b(reach|US viewers|US|profile visits|PVR)\s+([\d,.]+%?)\s+\(target\s+([\d,.]+%?)\)", re.I)
_LBL = {"reach": "Reach", "us": "US viewers", "us viewers": "US viewers", "pvr": "Profile visits", "profile visits": "Profile visits"}


def _num(s) -> float:
    try:
        return float(str(s).replace(",", "").rstrip("%"))
    except ValueError:
        return 0.0


def test_calls(models: list) -> list:
    """Pure. The calls on top: a test ready to judge (Pass / Change it / Stop) or past its end and short (Stop; it keeps going
    otherwise). Running tests are not calls. Answers map 1:1 to the test-decide write (war_decide: pass / iterate / fail)."""
    out = []
    for m in models or []:
        for row in m.get("rows") or []:
            t, rd = row.get("test") or {}, row.get("ready") or {}
            st = rd.get("state")
            if not t or st not in ("ready", "short"):
                continue
            words = STAGE_WORDS.get(t.get("stage"), str(t.get("stage") or "").replace("_", " "))
            n, of = rd.get("n"), rd.get("of")
            nums = [{"label": _LBL.get(a.lower(), a), "have": h, "target": g, "ok": _num(h) >= _num(g)} for a, h, g in _NUMS.findall(str(t.get("why") or ""))]
            if st == "short":
                over = int(rd.get("day") or 0) - int(rd.get("wait") or 0)
                q = f"{t.get('cluster')} · {words}: ran {over} days past its end with {n} of {of} Reels posted. Stop it, or let it finish?"
                ans = [{"outcome": "fail", "label": "Stop it", "does": "ends the test · say why", "needs_reason": True}]
                if_nothing = f"it keeps going; Pass opens once {of} of {of} are posted"
            else:
                q = f"{t.get('cluster')} · {words}: ready to judge ({n} of {of} Reels). Pass it, change it, or stop?"
                ans = [{"outcome": "pass", "label": "Pass it", "does": "moves it to its next step"},
                       {"outcome": "iterate", "label": "Change it", "does": "a new version · say how big", "needs_size": True},
                       {"outcome": "fail", "label": "Stop it", "does": "ends the test · say why", "needs_reason": True}]
                if_nothing = "it waits for your call"
            out.append({"test_id": t.get("id"), "model": m.get("name"), "account": row.get("handle"), "question": q,
                        "numbers": nums, "posted": {"n": n, "of": of}, "answers": ans, "if_nothing": if_nothing})
    return out


def draft_lanes(ladders: list, feed: list) -> list:
    """Pure. A model with no account lanes yet (draft) still gets its lane: her build steps (done of all, the next one)."""
    have = {m.get("model") for m in feed or [] if m.get("lanes")}
    out = []
    for m in ladders or []:
        if m.get("status") == "live" or m.get("id") in have:
            continue
        craft = next((s for s in m.get("steps") or [] if s.get("key") == "craft"), {}) or {}
        mm = re.match(r"(\d+)\s+of\s+(\d+)", str(craft.get("value") or ""))
        nxt = re.sub(r"^Open the studio:\s*", "", str(m.get("next") or "")).strip()
        out.append({"model": m.get("id"), "name": m.get("name"),
                    "build": {"done": int(mm.group(1)) if mm else 0, "of": int(mm.group(2)) if mm else 0, "next": nxt}})
    return out


def battlefield(feed: list, test_of, short: list | None, ready_of=None) -> dict:
    """Pure. Per model, one row per account lane: its test (+ start from the test view), the Reel-making counts, NEXT.
    test_of(test id) -> the test popup view or None. Reserves = clusters short of sources (game_stats business.supply_short)."""
    models = []
    for m in feed or []:
        rows = []
        for ln in m.get("lanes") or []:
            t = ln.get("test")
            tv = (test_of(t.get("id")) if t else None) or {}
            rows.append({"handle": ln.get("handle"), "state": ln.get("state"),
                         "test": dict(t, start=tv.get("start")) if t else None,
                         "making": tv.get("count") if t else None, "next": ln.get("next"),
                         "reels": [r for r in tv.get("reels") or [] if r.get("step") != "Posted"] if t else []})
            if t:   # battle-v8: the test as steps, from its own record
                rd = (ready_of(t.get("id")) if ready_of else None) or {}
                rows[-1]["ready"] = rd
                rows[-1]["steps"] = test_steps("production" if ln.get("state") == "production" else str(t.get("stage") or ""), rd, rows[-1]["making"], rows[-1]["reels"], t.get("verdict"))
        models.append({"model": m.get("model"), "name": m.get("name"), "rows": rows})
    return {"models": models, "reserves": [{"cluster": r.get("cluster"), "have": r.get("have"), "need": r.get("need")}
                                           for r in short or [] if isinstance(r, dict)]}


# ---------------------------------------------------------------- ap1129 PLANBARS (owner Nov 29 "Yes, draw them")
# The autopilot's planned next first test as a dashed bar on the battlefield, and the "Approve next first test" cards it owns off
# Vincent's list. Records only: the model's stage_a mode (autopilot_scope), the lane's running test and Next pick (Tests board feed).
# auto_tests opens a Stage A on a tester lane at its hourly run when none runs; it has no cluster planned ahead (auto_tests.json
# "planned" is empty), so the bar names the one blocker instead of a cluster. tests/test_plan_bars_1129.py breaks each rule once.
PLAN_LANES = ("stage_a", "qualified")   # tester lanes whose next step is a first test (warm-up lanes draw their warm-up box)
PLAN_WAIT, PLAN_SOON = "waits on this test", "starts within the hour"


def _stage_a_auto(modes: dict | None, model) -> bool:
    return bool(modes) and ((modes or {}).get(str(model or "")) or {}).get("stage_a") == "auto"


def plan_bars(models: list, modes: dict | None) -> list:
    """Pure. In place on battlefield()["models"]: (1) a Next pick that is the cluster already running on the lane (a spent pick) is
    dropped, so the lane does not draw the running test twice; (2) on a tester lane of a model whose first-test step is on autopilot,
    with no person's pick left, row["planned"] = {label, blocker}: the test the autopilot opens next and what it waits on."""
    for m in models or []:
        auto = _stage_a_auto(modes, m.get("model"))
        for r in m.get("rows") or []:
            t, nx = r.get("test") or {}, r.get("next") or {}
            v = str(t.get("verdict") or "").strip().lower()
            running = bool(t.get("cluster")) and v in ("", "not yet", "none", "-")
            if nx.get("cluster") and running and str(nx["cluster"]).upper() == str(t["cluster"]).upper():
                r["next"] = None
            if not auto or r.get("state") not in PLAN_LANES or (r.get("next") or {}).get("cluster"):
                continue
            r["planned"] = {"label": "Next first test", "blocker": PLAN_WAIT if running else PLAN_SOON}
    return models


def owner_split(person: str, sp: dict) -> dict:
    """ap1129 OWNER1: the split Decide cards this person owns now (core/autopilot_scope.keep). Any failure keeps every card."""
    try:
        import autopilot_scope as _AS
        return {k: _AS.keep(person, v, text_fn=lambda c: str(c.get("title") or "")) for k, v in (sp or {}).items()}
    except Exception:  # noqa: BLE001
        return sp


def autopilot_cards(cards: list, acct_model: dict, modes: dict | None) -> list:
    """Pure. Vincent's Decide cards minus each "Approve next first test" card (key sa-<account>-<cluster>, core/tests_board) whose
    account's model runs the first-test step on autopilot: the autopilot starts that pick by itself, so it no longer waits on him.
    The cards are not answered or changed (their default stays as it is); every other card is returned as it came."""
    out = []
    for c in cards or []:
        k = str(c.get("key") or "")
        pid = k[3:].rsplit("-", 1)[0] if k.startswith("sa-") and "-" in k[3:] else None
        if pid and _stage_a_auto(modes, (acct_model or {}).get(pid)):
            continue
        out.append(c)
    return out


def _acct_models() -> dict:
    try:
        import models as M
        return {str(a.get("profile_id")): a.get("model") for a in M.accounts(M.load())}
    except Exception:  # noqa: BLE001  no map = every card stays
        return {}


def production_lines(clusters: list, feed: list) -> dict:
    """Pure. One line per Production cluster: weeks of sources + its live read; off plan = supply low or read under target."""
    reads = {}
    for m in feed or []:
        for ln in m.get("lanes") or []:
            t = ln.get("test") or {}
            if ln.get("state") == "production" and t.get("cluster"):
                reads[t["cluster"]] = {"account": ln.get("handle"), "model": m.get("name"), "window": t.get("window"),
                                       "why": t.get("why"), "test": t.get("id")}
    rows = []
    for c in clusters or []:
        if c.get("kind") != "production":
            continue
        r = reads.get(c.get("cluster")) or {}
        off = bool(c.get("low")) or "under target" in str(r.get("why") or "")
        rows.append({"cluster": c.get("cluster"), "weeks": c.get("weeks"), "low": bool(c.get("low")), "off": off, **r})
    return {"rows": rows, "off": sum(1 for r in rows if r["off"])}


def _chips(vers: list, half: str, prefix: str, here: bool) -> list:
    """V / P chips of one half: her first version is V1 / P1; passed / failed from the read; the newest unread one = testing
    (when that node is HERE, else measured); an older unread one = tried."""
    rows = [e for e in vers or [] if isinstance(e, dict) and e.get("half") in ("first", half)]
    out = []
    for i, e in enumerate(rows):
        v = ((e.get("read") or {}) or {}).get("verdict")
        st = "passed" if v == "pass" else "failed" if v == "fail" else ("testing" if here else "measured") if i == len(rows) - 1 else "tried"
        out.append({"label": f"{prefix}{i + 1}", "state": st})
    return out


def journey(ladders: list, versions: dict | None, coo: bool) -> list:
    """Pure. pos-journey-v1 + Owner answer 9 (final): one compact road per model, the SAME road as her sheet in Bird's-eye
    (model_sheet.index_pure -> pmf_ladder.flow_state), live models first, persona versions as chips (Vincent only)."""
    import model_sheet as MS
    idx = MS.index_pure(ladders or [], "Elle" if coo else "Vincent")["models"]
    idx.sort(key=lambda m: m.get("status") != "live")
    for m in idx:
        vs = (versions or {}).get(m["id"]) or []
        for n in m["road"]:
            if coo or m.get("status") != "live" or not vs:
                continue
            if n["key"] == "reel_persona":
                n["chips"] = _chips(vs, "reel", "V", n.get("here"))
            elif n["key"] == "profile_persona":
                n["chips"] = _chips(vs, "profile", "P", n.get("here"))
        m["nodes"] = m.pop("road")
        lad = next((x for x in ladders or [] if x.get("id") == m["id"]), {})
        m["line"] = "" if coo else (lad.get("desire") or "")
        m["next"] = "" if m.get("status") == "live" else re.sub(r"^Open the studio:\s*", "", str(lad.get("next") or ""))
    return idx


# ---------------------------------------------------------------- ap1129 TESTSOWNER (Vincent Nov 29 "isn't it auto decided now")
# The tests section follows who owns the test steps (autopilot_scope, every launched model): all on autopilot = "Tests" and the
# machine's state; any test step manual (or modes unreadable) = today's words. A card counts as "need you" only when its step is
# manual or it is Vincent's own hold that is still on (its work_planning record); nothing is pressed, released or hidden.
# tests/test_tests_section_owner_1129.py breaks each rule once.
TEST_STAGES = ("qualification", "stage_a", "look", "profile", "production")   # scope stages whose tests sit on the battlefield
TESTS_WORDS = {False: ("Test decisions · the battlefield", "every test in flight, its Reels, and what's next"),
               True: ("Tests · the battlefield", "autopilot runs every test in flight · what's next")}
LANE_STAGE = {"stage_a": "stage_a", "usr_repair": "stage_a", "qualifying": "qualification", "qualification": "qualification",
              "pvr_gate": "look", "production": "production"}
_CARD_STAGE = ((re.compile(r"\bProduction\b", re.I), "production"), (re.compile(r"\bStage A\b|\bfirst test\b", re.I), "stage_a"),
               (re.compile(r"\bqualification\b|\bwarm-up\b", re.I), "qualification"))
_HELD = re.compile(r"HELD BY VINCENT \((\d{4})-(\d{2})-(\d{2})")
_UNHELD = re.compile(r"\b(?:LIFTED|RELEASED)\b", re.I)
_CALL_TAG = re.compile(r"\((?:owner override|your call)\)")
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_HOLDS_MEMO: dict = {}


def hold_of(details) -> dict | None:
    """Pure. A hold Vincent placed himself, from a task's details: {"on": "Oct 29", "active": not lifted/released after it}."""
    m = _HELD.search(str(details or ""))
    if not m:
        return None
    return {"on": f"{_MON[int(m.group(2)) - 1]} {int(m.group(3))}", "active": not _UNHELD.search(str(details)[m.end():])}


def _card_stage(title) -> str | None:
    return next((st for rx, st in _CARD_STAGE if rx.search(str(title or ""))), None)


def tests_section(cards: list, battle: dict, tauto, holds: dict | None = None) -> dict:
    """Pure. The tests section's title, line, count and cards. tauto = stages on autopilot for every launched model (None = unread
    = today's words). Unknown step = counted. Cards are copied, never changed; his hold keeps its card, labelled as his."""
    auto = set(tauto or ())
    on = set(TEST_STAGES) <= auto
    need, out = 0, []
    for c in cards or []:
        h = hold_of((holds or {}).get(c.get("key")))
        mine = bool(h and h["active"])
        if mine or _card_stage(c.get("title")) not in auto:
            need += 1
        t = str(c.get("title") or "")
        if mine:
            lab = f"(your hold, {h['on']})"
            c = dict(c, title=_CALL_TAG.sub(lab, t) if _CALL_TAG.search(t) else f"{t} {lab}")
        elif _card_stage(t) in auto and _CALL_TAG.search(t):
            c = dict(c, title=_CALL_TAG.sub("(your override)", t))   # plain_names: "(owner override)" -> "(your call)"
        out.append(c)
    lane = {}
    running = 0
    for m in (battle or {}).get("models") or []:
        for r in m.get("rows") or []:
            t = r.get("test") or {}
            if not t:
                continue
            lane[t.get("id")] = LANE_STAGE.get("production" if r.get("state") == "production" else str(t.get("stage") or ""))
            if str(t.get("verdict") or "").strip().lower() in ("", "not yet", "none", "-"):
                running += 1
    for k in (battle or {}).get("calls") or []:
        if (LANE_STAGE.get(str(k.get("stage") or "")) or lane.get(k.get("test_id"))) not in auto:
            need += 1
    if on and not need:
        pr = f"autopilot · {running} running" if running else "autopilot · nothing running"
    else:
        pr = f"{need} need you" if need else "on track"
    return {"title": TESTS_WORDS[on][0], "why": TESTS_WORDS[on][1], "pr": pr, "dcards": out, "red": bool(need)}


def _holds(keys, path=None) -> dict:
    """{task id: details} for these work_planning tasks that carry a hold of Vincent's. The store is 12 MB (0.95 s to read,
    measured): parsed once per (mtime, size), only held tasks kept. Unreadable = {} (no hold label; the card still counts)."""
    keys = [k for k in keys or [] if k]
    if not keys:
        return {}
    p = Path(path) if path else STATE / "work_planning.json"
    try:
        stt = p.stat()
        sig = (stt.st_mtime_ns, stt.st_size)
        hit = _HOLDS_MEMO.get(str(p))
        if not hit or hit[0] != sig:
            rows = (json.loads(p.read_text(encoding="utf-8")) or {}).get("tasks") or []
            hit = (sig, {str(r.get("id")): str(r.get("details") or "") for r in rows
                         if isinstance(r, dict) and "HELD BY" in str(r.get("details") or "")})
            _HOLDS_MEMO.clear()
            _HOLDS_MEMO[str(p)] = hit
        return {k: hit[1][k] for k in keys if k in hit[1]}
    except (OSError, ValueError, AttributeError):
        return {}


def vincent_v4(split: dict, battle: dict, prod: dict, ladders: list, persona: dict | None, versions: dict | None = None,
               auto: set | None = None, tauto: set | None = None, holds: dict | None = None) -> list:
    """Pure. Vincent's Today: Money, Tests (battlefield), Production lines, POS, Rules & owners. MITs stay in the HUD.
    auto = the live model's stages the autopilot runs (ap1129 DAILY): those POS lines stay, lose their order, carry auto=True.
    tauto / holds (ap1129 TESTSOWNER): the tests section's owner words, see tests_section()."""
    held = sum(len(c.get("reels") or []) for c in split["money"])
    live = next((m for m in ladders or [] if m.get("status") == "live"), None)
    picks = with_auto(vincent_steps({"ready": None, "ready_need": 2}, persona, None)[1]["items"], auto)
    items = [dict(p, label=f"{live.get('name')} · {p['label']}") for p in picks] if live else []
    for m in ladders or []:
        if m.get("status") != "live" and m.get("next"):
            items.append({"label": f"{m.get('name')} · {m.get('next')}", "done": False, "open": "positioning"})
    todo = [i for i in items if not i["done"]]
    return [
        {"key": "money", "title": "Money decisions", "why": "spend, caps, render limits",
         "pr": f"{held} Reel{'s' if held != 1 else ''}" if held else str(len(split["money"])), "dcards": split["money"],
         "open": "funnel", "red": bool(split["money"])},
        dict({"key": "tests", "battle": battle}, **tests_section(split["tests"], battle, tauto, holds)),   # ap1129 TESTSOWNER
        {"key": "production", "title": "Production · supply lines",
         "why": "quiet when on pace; a line opens when it's behind, stuck, reads low or runs out",
         "pr": f"{prod['off']} off plan", "prod": prod, "red": bool(prod["off"])},
        {"key": "pos", "title": "POS decisions", "why": "her journey · only the step that's HERE may change · tap her name for her sheet",
         "pr": f"{len(todo)} to do", "journey": journey(ladders, versions, False), "items": items, "dcards": split["pos"],
         "red": bool(todo or split["pos"])},
        {"key": "rules", "title": "Rules & owners", "why": "a rule change, who owns a job, a funnel-test go",
         "pr": str(len(split["rules"])), "dcards": split["rules"], "red": bool(split["rules"])},
    ]


def elle_v4(doctor: list, decide: list, rounds: dict, inputs: dict | None, accounts: dict | None, profile: dict | None,
            supply: dict, flow: dict | None = None) -> list:
    """Pure. Elle's Today: Alerts, Rounds, Review, Supply, Accounts, Reel supply watch. Her old Decide cards sit in their sections.
    flow (ap1129 DAILY) = {"qa": machine reviewer on, "sourcing_auto": her model's sourcing scope auto, "feed": creator feed on};
    missing = off = today's words."""
    fl = flow or {}
    supply = dict(supply, feed=bool(fl.get("feed")))
    base = {s["key"]: s for s in elle_steps(doctor, decide, rounds, inputs, accounts, profile, supply)}
    if fl.get("sourcing_auto"):
        base["reelwatch"] = dict(base["reelwatch"], why=REELWATCH_AUTO)
    kind = lambda c: str(c.get("key") or "").split(":")[0]   # noqa: E731
    rv = [c for c in decide or [] if kind(c) in ("review", "bonus", "stories")]
    ph = [c for c in decide or [] if kind(c) == "phone"]
    su = [c for c in decide or [] if kind(c) in ("setup", "accounts")]
    other = [c for c in decide or [] if c not in rv + ph + su]
    n = sum(int(c.get("n") or 0) for c in rv)
    alerts = dict(base["alerts"], cards=other, red=bool(base["alerts"]["red"] or other))
    rnd = dict(base["rounds"], cards=ph, red=bool(base["rounds"]["red"] or any(c.get("tone") == "red" for c in ph)))
    review = {"key": "review", "title": REVIEW_WORDS[bool(fl.get("qa"))][0], "why": REVIEW_WORDS[bool(fl.get("qa"))][1],
              "pr": f"{n} waiting" if n else f"{len(rv)} cards", "cards": rv, "open": "review", "red": bool(rv)}
    acc = dict(base["accounts"], cards=su, psetup=profile if (profile or {}).get("ok") else None)   # Phase 6: Elle's tick rows
    return [alerts, rnd, review, base["supply"], acc, base["reelwatch"]]


# ---------------------------------------------------------------- ap1129 DAILY (owner Nov 29: the daily workflow shows the new flow)
# Each line follows its own switch: today's words while it is off, the new flow's words once it flips. Never more words.
REVIEW_WORDS = {False: ("Review · nothing older than 24 h", "Posting waits on this · oldest first · tap a Reel to play"),
                True: ("Outputs · look when you like, comment", "machine posts and rejects on its own · thumbs teach it")}
REELWATCH_AUTO = "the machine picks Reels; you add passed ones and flag gaps"
AUTO_LABEL = {"Pick her wardrobe + hairstyle": ("look", "Wardrobe + hairstyle")}


def with_auto(picks: list, auto: set | None) -> list:
    """Pure. POS lines of a stage the autopilot runs keep their place and count, without the order word; auto=True draws the tag."""
    out = []
    for p in picks or []:
        lab = str(p.get("label") or "")
        if lab in AUTO_LABEL and AUTO_LABEL[lab][0] in (auto or ()):
            p = dict(p, label=AUTO_LABEL[lab][1], auto=True)
        elif lab.startswith("Write her profile") and "profile" in (auto or ()):
            p = dict(p, label="Her profile" + lab[len("Write her profile"):], auto=True)
        out.append(p)
    return out


def _us_switches() -> dict:
    import upstream_switches as US
    return US.switches()


def _rule_live(rule_id: str) -> bool:
    import upstream_switches as US
    return US.rule_live(rule_id, None)


def machine_qa_on() -> bool:
    """The machine reviewer is wired in: switch "machine_qa" in state/upstream.json (wins either way), else rule R-MACHINE-QA live
    (flow-fixes A2 files it). Unreadable = off: Elle keeps today's routine Review words."""
    try:
        sw = _us_switches()
        if "machine_qa" in sw:
            return bool(sw["machine_qa"])
        return bool(_rule_live("R-MACHINE-QA"))
    except Exception:  # noqa: BLE001
        return False


def _feed_on() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("creator_feed"))
    except Exception:  # noqa: BLE001
        return False


def _auto_stages(modes: dict | None, ids) -> set:
    """Stages that run on autopilot for EVERY one of these models (one manual model = the person still does it)."""
    ids = [i for i in ids or [] if i]
    if not modes or not ids:
        return set()
    common = None
    for i in ids:
        mine = {st for st, md in ((modes or {}).get(i) or {}).items() if md == "auto"}
        common = mine if common is None else common & mine
    return common or set()


# ---------------------------------------------------------------- ap1128 Tasks 3.3 + 3.4 (owner-approved mockup /root/hudv2/ap1128/mock.py)
# Who runs each step of the strip, the You / Shadow / Autopilot switch (Vincent only), "Autopilot today" (Vincent only), next gate.
# Reads autopilot_scope / autopilot_shadow / model_road / autoloop's action log / the spend snapshot / problems; writes nothing but
# the switch, and the switch only through autopilot_scope.set_mode. tests/test_autopilot_board_1128.py (+ .js) break each rule once.
SWITCH = {"qualify": "qualification", "cluster": "stage_a", "pos": "look", "profile": "profile"}   # strip cell -> scope stage
FIXED_WHO = {"craft": "You", "accounts": "Elle", "desire": "You"}
WHO_WORD = {"auto": "Autopilot", "shadow": "Shadow", "manual": "You"}
MODE_OF = {"you": "manual", "manual": "manual", "shadow": "shadow", "autopilot": "auto", "auto": "auto"}
AP_OVERRIDE = "Owner chose Autopilot on the Board"
AP_EMPTY = "Nothing decided, spent or left for you today."
STAGE_NAME = {"qualification": "Warm up", "stage_a": "Gets views", "look": "Profile visits", "profile": "Bio taps",
              "production": "Production", "review": "Review", "sourcing": "Sourcing", "scale": "Scale"}
RULE_WORD = {"R1": "warm-up rule", "R2": "first-test rule", "R3": "accounts rule", "R6": "production rule", "R8": "stop rule",
             "R10": "next-cluster rule", "mode": "day guard"}
_CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[a-z]+_[0-9a-f]{4,}\b|\bR\d{1,2}\b")


def gate_word(d) -> str | None:
    """'2026-12-02' -> 'Dec 2'; anything that is not a date -> None (never a guess)."""
    try:
        dt = datetime.strptime(str(d or "")[:10], "%Y-%m-%d")
    except ValueError:
        return None
    return f"{dt.strftime('%b')} {dt.day}"


def with_who(strip: list, modes: dict | None, agree: dict | None, gates: dict | None, coo: bool) -> list:
    """Pure. One word under each step (who runs it); Vincent's rows also carry the switch state + shadow agreement per stage.
    modes None = the scope could not be read: the four switchable steps get no word. Elle: her side of the words, no switch."""
    for m in strip or []:
        mm = (modes or {}).get(m.get("id")) or {}
        for c in m.get("cells") or []:
            st = SWITCH.get(c.get("key"))
            w = (WHO_WORD.get(mm.get(st) or "manual") if modes is not None else None) if st else FIXED_WHO.get(c.get("key"))
            if not w:
                continue
            c["who"] = {"You": "Vincent", "Elle": "You"}.get(w, w) if coo else w
            if st and not coo:
                c["stage"] = st
        if not coo and modes is not None:
            ag = (agree or {}).get(m.get("id")) or {}
            m["switch"] = {st: {"mode": mm.get(st) or "manual", "n": int((ag.get(st) or {}).get("n") or 0),
                                "agree": int((ag.get(st) or {}).get("agree") or 0)} for st in SWITCH.values()}
        g = gate_word((gates or {}).get(m.get("id")))
        if g:
            m["note"] = (f"{m['note']} · " if m.get("note") else "") + f"next gate {g}"
    return strip


def _clean(s) -> str:
    s = _CODE.sub("", str(s or ""))
    s = re.sub(r"\b[A-Z]{5,}\b", lambda x: x.group(0).lower(), s)
    s = re.sub(r"\s+([;:,·])", r"\1", re.sub(r"\s{2,}", " ", s)).strip(" ;:,·-")
    return re.sub(r"^[;:,]\s*", "", s)


def _what(v) -> str:
    if isinstance(v, dict) and not any(v.get(k) for k in ("label", "say", "value", "action")) and ("birth" in v or "rank" in v):
        b, r = len(v.get("birth") or []), len(v.get("rank") or [])   # ap1129 DAILY: a sourcing pick in words, never its ids
        return " · ".join(x for x in ((f"{b} new cluster{'s' if b != 1 else ''}" if b else ""), (f"{r} re-ranked" if r else ""))
                          if x) or "nothing to pick"
    if isinstance(v, dict):
        v = v.get("label") or v.get("say") or v.get("value") or v.get("action") or json.dumps(v, sort_keys=True)
    return _clean(v)[:90]


def _hm(at) -> str:
    try:
        return datetime.strptime(str(at), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(ICT).strftime("%H:%M")
    except ValueError:
        return ""


def autopilot_rows(actions, shadow, snap, cards, names, since: str, now: datetime) -> dict:
    """Pure. What the autopilot decided since `since` (its action log + the shadow record), what was spent today (the spend
    snapshot of this UTC day only), what it left for Vincent (open CEO cards it raised). Nothing on record = no row."""
    rows = []
    for a in actions or []:
        if not isinstance(a, dict) or str(a.get("at") or "") < since:
            continue
        t = _clean(a.get("result")) or _clean(a.get("code")) or "a step"
        rows.append({"mark": "ok", "at": a.get("at"), "title": t[:140],
                     "sub": " · ".join(x for x in (RULE_WORD.get(str(a.get("rule"))), _hm(a.get("at"))) if x)})
    for r in shadow or []:
        if not isinstance(r, dict) or str(r.get("at") or "") < since:
            continue
        who = (names or {}).get(r.get("model")) or "her"
        same = r.get("would_do") == r.get("did")
        rows.append({"mark": "ok", "at": r.get("at"), "title": f"{who} · {STAGE_NAME.get(r.get('stage'), 'a step')}: {_what(r.get('would_do'))}",
                     "sub": ("you did the same" if same else f"you did: {_what(r.get('did'))}") + (f" · {_hm(r.get('at'))}" if _hm(r.get("at")) else "")})
    rows.sort(key=lambda x: str(x.get("at")))
    s = snap if isinstance(snap, dict) else {}
    td = s.get("today") or {}
    if td.get("day") == now.astimezone(timezone.utc).strftime("%Y-%m-%d"):
        usd = round(float(td.get("factory_reports") or 0) + float(td.get("wavespeed_ledger") or 0), 2)
        cr = float((s.get("higgsfield") or {}).get("today_credits") or 0)
        if usd > 0 or cr > 0:
            cap, jobs, jcap = s.get("caps") or {}, s.get("jobs_today"), (s.get("caps") or {}).get("jobs_per_day")
            over = (cap.get("daily_usd") and usd > float(cap["daily_usd"])) or (jobs is not None and jcap and jobs > jcap)
            rows.append({"mark": "ok", "title": f"Spent ${usd:.2f} and {cr:g} credits",
                         "sub": ("past today's caps" if over else "inside today's caps") + (f" · {jobs} jobs" if jobs is not None else "")})
    done = len(rows)
    left = [c for c in cards or [] if isinstance(c, dict) and c.get("status") == "open" and c.get("owner") == "ceo"
            and str(c.get("raised_by") or "").lower().startswith("autopilot")]
    for c in left:
        since_d = gate_word(str(c.get("created_at") or "")[:10])
        rows.append({"mark": "me", "title": f"Left for you: {_clean(c.get('title'))[:120]}",
                     "sub": " · ".join(x for x in ((f"open since {since_d}" if since_d else ""),
                                                   (f"suggested: {_clean(c.get('recommendation'))[:80]}" if c.get("recommendation") else "")) if x)})
    for r in rows:
        r.pop("at", None)
    return {"rows": rows, "done": done, "you": len(left)}


def autopilot_step(ap: dict) -> dict:
    """Pure. The fold on top of Vincent's Today (pattern: Elle's 'Cleared today'): closed, never red, never numbered."""
    return {"key": "autopilot", "title": "Autopilot today", "why": "what it decided, what it spent, what it left for you",
            "pr": f"{ap['done']} done · {ap['you']} for you", "ap": ap["rows"], "empty": "" if ap["rows"] else AP_EMPTY,
            "fold": True, "red": False}


def with_autopilot(steps: list, step: dict | None) -> list:
    return ([step] if step else []) + list(steps or [])


def _modes() -> dict | None:
    try:
        import autopilot_scope as SC
        snap = SC.snapshot()
        return {m: {s: c.get("mode") for s, c in row.items()} for m, row in (snap.get("models") or {}).items()}
    except Exception:  # noqa: BLE001  no words rather than a guess
        return None


def _agree(ids) -> dict:
    try:
        import autopilot_shadow as SH
        return {m: {s: SH.agreement(m, s) for s in SWITCH.values()} for m in ids if m}
    except Exception:  # noqa: BLE001
        return {}


def _gates() -> dict:
    """{model id: gate date or None} from state/model_road.json (core/model_road.py owns it). Unreadable = no dates."""
    d = _j("model_road.json", {})
    ms = d.get("models") if isinstance(d, dict) else None
    return {k: ((v or {}).get("gate") or {}).get("date") for k, v in ms.items() if isinstance(v, dict)} if isinstance(ms, dict) else {}


def _shadow_lines() -> list:
    try:
        import autopilot_shadow as SH
        return SH._lines()
    except Exception:  # noqa: BLE001
        return []


SPEND_SNAP = Path("/var/lib/hfm-spend/caps.json")   # core/spend_caps.write() every minute (hfm-spend-caps.timer); read only


def _spend_snap():
    try:
        return json.loads(SPEND_SNAP.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def autopilot_today(now: datetime | None = None, since: str | None = None) -> dict:
    """The fold's rows from the records. since defaults to today's ICT midnight."""
    now = now or datetime.now(timezone.utc)
    if since is None:
        mid = now.astimezone(ICT).replace(hour=0, minute=0, second=0, microsecond=0)
        since = mid.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        import models as M
        names = {k: v.get("name") for k, v in (M.load().get("models") or {}).items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        names = {}
    acts = (_j("autoloop.json", {}) or {}).get("actions") or []
    cards = (_j("problems.json", {}) or {}).get("problems") or []
    return autopilot_rows(acts, _shadow_lines(), _spend_snap(), cards, names, since, now)


def scope_post(person: str | None, body: dict) -> tuple[dict, int]:
    """The Board switch: Vincent sets one model's stage to You / Shadow / Autopilot. His Autopilot pick on a stage the shadow
    record does not yet call ready goes with his reason (he chose Autopilot without a shadow week); nobody else may set it."""
    if person != "Vincent":
        return {"ok": False, "error": "Only Vincent sets who runs a step."}, 403
    b = body if isinstance(body, dict) else {}
    model, stage = str(b.get("model") or ""), str(b.get("stage") or "")
    mode = MODE_OF.get(str(b.get("mode") or "").strip().lower())
    if stage not in SWITCH.values():
        return {"ok": False, "error": "That step has no switch."}, 400
    if not mode:
        return {"ok": False, "error": "Pick You, Shadow or Autopilot."}, 400
    try:
        import autopilot_scope as SC
        import autopilot_shadow as SH
        why = AP_OVERRIDE if mode == "auto" and not SH.ready(model, stage) else None
        cell = SC.set_mode(model, stage, mode, by=person, override=why)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)[:300]}, 403
    except ValueError as exc:
        return {"ok": False, "error": str(exc)[:300]}, 400
    forget()
    return {"ok": True, "model": model, "stage": stage, "mode": cell.get("mode"), "who": WHO_WORD.get(cell.get("mode"), "You"),
            "override": cell.get("override")}, 200



# ---------------------------------------------------------------- SWITCHON2 (Nov 29): Archive by hand (R-ARCHIVE-BY-HAND)
# core/archive_flags lists posted posts Elle archives BY HAND on Instagram (its daily cap, never a post in a running Test). One row
# in her Rounds section: thumbnails first, one line "Archive these N posts", one tick. Shown only while the switch is on and today's
# list (or today's done part) is not empty; it passes the owner check (step "archive" = Elle). The tick marks exactly the listed posts
# through archive_flags.mark_archived (the only writer). No number but N reaches her (no US share, no bar).
_ARCH = {"at": 0.0, "val": None}
ARCH_TTL = 600   # the list reads the USR evidence + daily series: built at most every 10 min (a tick rebuilds it)


def archive_row(fl) -> dict | None:
    """Pure. archive_flags.flags() -> Elle's Rounds row, or None (switch off / nothing today)."""
    if not isinstance(fl, dict) or fl.get("on") is not True:
        return None
    posts = [r for a in fl.get("accounts") or [] if isinstance(a, dict) for r in a.get("posts") or [] if isinstance(r, dict) and r.get("code")]
    done = [d for d in fl.get("done_today") or [] if isinstance(d, dict)]
    if not posts and not done:
        return None
    n = len(posts)
    if n:
        title = "Archive this post" if n == 1 else f"Archive these {n} posts"
    else:
        title = f"Archived {len(done)} post{'s' if len(done) != 1 else ''} today"
    last = done[-1] if done and not posts else {}
    return {"key": "archive", "title": title, "n": n, "done": not posts, "codes": [r["code"] for r in posts],
            "pics": [{"img": r.get("thumbnail") or None, "link": r.get("link"), "label": str(r.get("account") or "")[:24]} for r in posts],
            "by": last.get("by"), "at": _hm(last.get("at")) if last else None}


def with_archive(steps: list, row: dict | None) -> list:
    """Pure. The row goes into the Rounds step (her by-hand ticks); open = Rounds red."""
    out = []
    for s in steps or []:
        if isinstance(s, dict) and s.get("key") == "rounds" and row:
            rd = dict(s.get("rounds") or {}, archive=row)
            s = dict(s, rounds=rd, red=bool(s.get("red") or not row.get("done")))
        out.append(s)
    return out


def _archive_list() -> dict:
    import archive_flags as AF
    if not AF.switch_on():
        return {"on": False}
    now = time.time()
    if _ARCH["val"] is None or now - _ARCH["at"] > ARCH_TTL:
        _ARCH["val"], _ARCH["at"] = AF.flags(), now
    return _ARCH["val"]


def archive_post(person, codes, flags_fn=None, now: datetime | None = None) -> tuple[dict, int]:
    """Elle ticks "Archive these N posts": each listed post is marked archived by her (once only). Only codes on today's list."""
    if person != "Elle":
        return {"ok": False, "error": "Elle ticks this one (archiving by hand is her job)."}, 403
    import archive_flags as AF
    codes = [str(c).strip() for c in (codes or []) if str(c or "").strip()]
    if not codes:
        return {"ok": False, "error": "Nothing to tick."}, 400
    if not AF.switch_on():
        return {"ok": False, "error": "The archive list is switched off."}, 400
    fl = (flags_fn or AF.flags)()
    listed = {r["code"]: r for a in fl.get("accounts") or [] for r in a.get("posts") or [] if r.get("code")}
    extra = [c for c in codes if c not in listed]
    if extra:
        return {"ok": False, "error": "Some of these are not on today's list any more: reload the Board."}, 400
    marked = 0
    try:
        for c in codes:
            r = listed[c]
            m = AF.mark_archived({"url": r.get("link"), "account_id": r.get("account_id"), "kind": r.get("kind")}, by=person, now=now)
            marked += 0 if m.get("already") else 1
    except AF.Refused as exc:
        return {"ok": False, "error": str(exc), "marked": marked}, 400
    finally:
        _ARCH["val"] = None
        forget()
    return {"ok": True, "marked": marked}, 200


# ---------------------------------------------------------------- I/O
def _ticks(day: str) -> dict:
    return ((_j("rounds.json", {}) or {}).get(day) or {})


def tick(person: str | None, fb_id: str, on: bool, fb_ids: set, now: datetime | None = None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Only Elle or Vincent can tick Rounds."}, 403
    if fb_id not in fb_ids:
        return {"ok": False, "error": "Not one of the Facebook accounts."}, 400
    now = now or datetime.now(timezone.utc)
    day = today_ict(now)
    os.makedirs(STATE, exist_ok=True)
    with open(str(ROUNDS) + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _j("rounds.json", {}) or {}
        cell = d.setdefault(day, {})
        if on:
            cell[fb_id] = {"by": person, "at": now.strftime("%H:%M")}
        else:
            cell.pop(fb_id, None)
        for k in sorted(d)[:-30]:   # keep 30 days
            d.pop(k, None)
        tmp = ROUNDS.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        os.replace(tmp, ROUNDS)
    forget()
    return {"ok": True, "day": day}, 200


def with_asks(supply: dict, asks: list | None, cards: list | None = None) -> dict:
    """Pure. The Reel supply plus this person's source requests and Sources-step decision cards (sourcing-1124)."""
    return dict(supply, asks=list(asks or []), cards=list(cards or []))


def _asks(person: str) -> dict:
    try:
        import decide_view as DV
        return DV.api_get(person)[0] or {}
    except Exception:  # noqa: BLE001  the bars still show
        return {}


def _supply() -> dict:
    tr = (_j("system_tracker.json", {}) or {}).get("boxes") or {}
    sc = _j("source_clusters.json", {}) or {}
    return reel_supply(tr.get("stagea_ready"), _j("supply_need.json", {}), sc.get("discovered"), sc.get("merged"))


def _plain(d: dict) -> dict:
    """plain-1124: the words people read lose their codes; ids stay (popups open by them). Adds the cluster name map."""
    import plain_names as PN
    nm = PN.names()
    text = ("title", "say", "default", "why", "window", "label", "sub", "value", "pr", "question", "if_nothing", "ready_face", "name")

    def walk(o):
        if isinstance(o, dict):
            for k, v in list(o.items()):
                if k in text and isinstance(v, str):
                    o[k] = PN.plain(v, nm)
                elif k == "reels" and isinstance(v, list):
                    for r in v:
                        if isinstance(r, dict) and r.get("ec") and "label" in r:
                            r["label"] = PN.reel_name(r["ec"], nm)
                    walk(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d)
    d["names"] = nm
    return d


def _versions() -> dict:
    """{model id: persona versions with their reads} for the journey chips (Vincent only)."""
    try:
        import models as M
        import persona_reads as PRD
        out = {}
        for mid, m in (M.load().get("models") or {}).items():
            out[mid] = ((PRD.with_reads(mid, m).get("workshop") or {}).get("persona_versions") or [])
        return out
    except Exception:  # noqa: BLE001  no chips rather than made-up ones
        return {}


def _ladders(person: str) -> list:
    try:
        import pmf_ladder as PL
        return (PL.api_get(person)[0] or {}).get("models") or []
    except Exception:  # noqa: BLE001  no strip rather than a made-up one
        return []


def build(person: str) -> dict:
    dv = _asks(person)
    sup = with_asks(_supply(), dv.get("sourcing"), dv.get("sourcing_cards"))
    if person == "Vincent":
        import models as M
        import game_events as GE
        m = (M.load().get("models") or {}).get("M1") or {}
        try:
            planner = GE._planner("Vincent")
        except Exception:  # noqa: BLE001
            planner = None
        del planner   # workflow-v4: the day steps count lives on the HUD head
        import pop_views as PV
        gs = _j("game_stats.json", {}) or {}
        feed = gs.get("tests") or []
        try:   # plan-1124: a person's pick shows on the Next box at once (the feed is rebuilt every 20 min)
            import cluster_choice as _CC
            import plain_names as _PN
            import test_plan as TPL
            feed = TPL.overlay(feed, _CC._read(), TPL.pid_map(), _PN.names())
        except Exception:  # noqa: BLE001
            pass

        def tv(tid):
            try:
                return PV.test(tid, person)
            except Exception:  # noqa: BLE001  the lane still shows, without its Reel-making counts
                return None
        _mdp = _modes()   # ap1129 PLANBARS
        sp = split_cards(autopilot_cards((dv.get("cards") or []) + (dv.get("sourcing_cards") or []), _acct_models(), _mdp))
        try:   # elle-1125b: Reels held by the posting check need a paid remake: Vincent's Money card
            import elle_decide as _ED
            _rc = _ED.vincent_remake()
            if _rc:
                sp["money"].append(_rc)
        except Exception:  # noqa: BLE001  his other cards still show
            pass
        sp = owner_split(person, sp)   # ap1129 OWNER1: e.g. the remake card is Elle's (R-REMAKE-OK)
        def rdy(tid):
            try:
                import war_decide as WD
                c = WD._default_campaign(tid)
                return WD._default_ready(c) if c else None
            except Exception:  # noqa: BLE001  no read = no call (never a made-up one)
                return None
        bf = battlefield(feed, tv, (gs.get("business") or {}).get("supply_short"), rdy)
        prod = production_lines(sup["clusters"], feed)
        lad = _ladders(person)
        strip = model_strip(lad, False)
        _md = _modes()
        strip = with_who(strip, _md, _agree([x.get("id") for x in strip]), _gates(), False)   # ap1128 3.3/3.4
        _auto = _auto_stages(_md, [x.get("id") for x in lad or [] if x.get("status") == "live"][:1])   # ap1129 DAILY
        _tauto = _auto_stages(_md, [x.get("id") for x in lad or [] if x.get("status") == "live"]) if _md else None   # TESTSOWNER
        _hd = _holds([c.get("key") for c in sp["tests"] if str(c.get("key") or "").startswith("wp_")])
        stats = [{"label": f"{s['name']} · gate {h['name']}", "value": h.get("value") or "not read", "red": True}
                 for s in strip if s["status"] == "live" for h in [next((c for c in s["cells"] if c["state"] == "here"), None)] if h]
        stats.append({"label": "Reserves · Stage A ready", "value": f"{sup['ready'] if sup.get('ready') is not None else '?'} / {sup['ready_need']}",
                      "red": (sup.get("ready") or 0) < sup["ready_need"]})
        wk = [r["weeks"] for r in prod["rows"] if r.get("weeks") is not None]
        if wk:
            stats.append({"label": "Supply · Production", "value": f"{min(wk)} wk", "red": min(wk) < 2})
        bf["stats"] = stats
        bf["calls"] = test_calls(bf["models"])
        bf["drafts"] = draft_lanes(lad, feed)
        plan_bars(bf["models"], _mdp)   # ap1129 PLANBARS: the autopilot's next first test, dashed
        try:   # plan-1124: which Next boxes this person may plan
            import test_plan as TPL
            for _m in bf["models"]:
                for _r in _m["rows"]:
                    _r["plan"] = TPL.plannable(str(_r.get("state") or ""), person)
        except Exception:  # noqa: BLE001
            pass
        try:   # ap1128 3.3: "Autopilot today", first and closed (owner only: it carries money)
            _aps = autopilot_step(autopilot_today())
        except Exception:  # noqa: BLE001  his other steps still show
            _aps = None
        out = _plain({"ok": True, "person": person, "strip": strip,
                      "steps": with_autopilot(vincent_v4(sp, bf, prod, lad, (m.get("workshop") or {}).get("persona"), versions=_versions(),
                                                         auto=_auto, tauto=_tauto, holds=_hd), _aps)})
        try:   # REVIEWER Nov 29: "Outputs this week: N passed, M rejected" in his Production section, only while a kind is switched on
            import machine_review as _MRV
            out["steps"] = _MRV.board_into(out.get("steps") or [])
        except Exception:  # noqa: BLE001
            pass
        try:   # Owner answer 4: the journey is the sheet's road: his word "Stage A" stays (plain_names says "first test")
            import model_sheet as _MS
            for _s in out.get("steps") or []:
                if _s.get("key") == "pos" and _s.get("journey"):
                    _s["journey"] = _MS.keep_stage_a(_s["journey"])
        except Exception:  # noqa: BLE001
            pass
        return out
    import coo_hud as C
    import models as M
    import review_cache as RC
    import profile_setup as PS
    b, _ = C.board_get("Elle")
    v, _ = C.api_get("Elle")
    review = {}
    for t in ("stage_a", "production", "stories", "bonus"):
        try:
            review[t] = (RC.get(t, "Elle") or {}).get("items") or []
        except Exception:  # noqa: BLE001
            review[t] = []
    fb = _fb_rows(M.accounts())
    rounds = rounds_view((v or {}).get("publishing"), fb, _ticks(today_ict()))
    doctor = (_j("game_stats.json", {}) or {}).get("doctor") or []
    try:
        pv = PS.view("M1", M.load(), M.accounts())
    except Exception:  # noqa: BLE001
        pv = {}
    _lad = _ladders(person)
    _live = [x.get("id") for x in _lad or [] if x.get("status") == "live"]
    _flow = {"qa": machine_qa_on(), "feed": _feed_on(), "sourcing_auto": "sourcing" in _auto_stages(_modes(), _live)}   # ap1129 DAILY
    steps = elle_v4(doctor, owner_split("Elle", {"d": elle_decide((b or {}).get("do_now") or [], review)})["d"], rounds,
                    (v or {}).get("inputs"), (b or {}).get("accounts"), pv, sup, flow=_flow)
    try:   # SWITCHON2: Archive by hand, one row in Rounds, through the owner check (step "archive" = Elle)
        import autopilot_scope as _AS
        _ar = archive_row(_archive_list())
        steps = with_archive(steps, (_AS.keep("Elle", [_ar]) or [None])[0] if _ar else None)
    except Exception:  # noqa: BLE001  her sections still show
        pass
    try:   # elle-1125 (mockup elle_decide_v1): her decisions first, same card schema as Vincent's; her sections below unchanged
        import elle_decide as ED
        steps = ED.build(v) + steps
    except Exception:  # noqa: BLE001  her sections still show
        pass
    try:   # plan-1124: Elle plans the first test after warm-up on her warm-up accounts (same box, same write)
        import cluster_choice as _CC
        import plain_names as _PN
        import test_plan as TPL
        _feed = TPL.overlay((_j("game_stats.json", {}) or {}).get("tests") or [], _CC._read(), TPL.pid_map(), _PN.names())
        for _s in steps:
            if _s.get("key") == "accounts":
                _s["plan"] = TPL.warmup_rows(_feed)
    except Exception:  # noqa: BLE001
        pass
    strip = with_who(model_strip(_lad, True), _modes(), None, _gates(), True)   # ap1128 3.3/3.4: words + date, no switch
    return _plain({"ok": True, "person": person, "strip": strip, "steps": steps})


def api_get(person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(person)
        lk = _BUILDING.setdefault(person, threading.Lock())
    if hit and now - hit[0] < TTL:
        return hit[1], 200
    # speed1127: the Today part, the model sheet and node_calls asked together and each built it; the first builds, the rest share it
    with lk:
        with _LOCK:
            hit, gen = _MEMO.get(person), _GEN[0]
        if hit and time.time() - hit[0] < TTL:
            return hit[1], 200
        now = time.time()
        out = build(person)
        if person != "Vincent":   # ap1128 Q: Elle's answer never carries the shadow record or "Autopilot today" (server side)
            import coo_hud as _CH
            out = _CH.elle_strip(out)
        with _LOCK:
            if gen == _GEN[0]:   # a tick (forget) during the build: this answer may predate it, so it is not kept
                _MEMO[person] = (now, out)
        return out, 200


def api_post(person: str | None, body: dict) -> tuple[dict, int]:
    if isinstance(body.get("archive"), list):   # SWITCHON2: Elle ticks "Archive these N posts"
        d, c = archive_post(person, body["archive"])
        if c == 200:
            d.update(api_get("Elle")[0])
        return d, c
    import models as M
    fb = {f["id"] for f in _fb_rows(M.accounts())}
    d, c = tick(person, str(body.get("fb") or ""), bool(body.get("on")), fb)
    if c == 200:
        d.update(api_get("Elle")[0])
    return d, c


def forget() -> None:
    with _LOCK:
        _GEN[0] += 1
        _MEMO.clear()
