"""war-room-1113: the Daily Planner's RTS War Room (Vincent: "plan the daily planner into an rts game ... to reach 200k").

ONE read-only aggregator over reads that are already cached elsewhere - it never rebuilds the Battle map (the browser draws the
field from /api/models/v1/map, which hfBattleMini already caches) and adds no polling of its own:
  birdseye.get()            NET (polaris), the money path, the mover, the 8 steps, the tightest step (fix)
  push.cached_view()        what is behind, its owner and push kind (Elle sees only her agents' items: push.py enforces it)
  state/capacity_check.json what each campaign level takes (views, Reels, accounts) and the cap that blocks it
  state/stacked_net.json    where NET comes from (traced per account: FB1 vs Instagram) - display only
  state/setup_holds.json    accounts on a person's setup hold (the game says "hold", never "not posting")
  state/goal_loop.json      the order the hourly goal loop gave (owner of the tightest step)
  state/wake_items.json     what the bots are working on (open wake items)
  battle_brief.for_report   field events (captured / repelled / pull / orders)
Writes stay where they are: strikes = the Tests board pick (POST /api/models/v1/tests-board, the same write the Decisions card
uses), pushes = POST /api/day/v1/push. UNPINNED.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
TTL = 60
GOAL_MONTH = 200000.0   # "$200k per month" (Vincent's words, Nov 13) = the level beyond the signed Nov-Apr path (R-GOAL)
STEP_OWNER = {"sources": "strategist", "made": "producer", "review": "producer", "posted": "publisher",
              "views": "strategist", "visits": "strategist", "clicks": "growth", "buyers": "growth"}
BOT_NAME = {"strategist": "Strategist", "producer": "Producer", "publisher": "Publisher", "growth": "Growth", "analyst": "Analyst",
            "chief": "COS", "rosie": "Rosie", "coder": "Coder", "image_producer": "Image Producer", "carousel_maker": "Carousel Maker"}


def _jsonl(name: str, last: int) -> list:
    try:
        lines = (STATE / name).read_text(encoding="utf-8").splitlines()[-last:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ pure parts (break-tested)
def objective(fix: dict | None, order: dict | None, push_items: list) -> dict | None:
    """The ONE objective = the tightest step (birdseye.fix). Owner: the goal loop's order when it is on that step, else the step's
    owner bot. Its button pushes that owner's push item when one exists."""
    if not fix or not fix.get("step"):
        return None
    bot = (order or {}).get("bot") if (order or {}).get("step") == fix["step"] else None
    bot = bot or STEP_OWNER.get(fix["step"])
    item = next((i for i in push_items or [] if i.get("bot") == bot), None)
    return {"step": fix["step"], "title": fix.get("title"), "text": fix.get("text"), "bot": bot, "owner": BOT_NAME.get(bot, bot),
            "ask": (order or {}).get("ask") if (order or {}).get("step") == fix["step"] else None,
            "push_key": (item or {}).get("key")}


def levels(cap: dict, month: str) -> dict:
    """Campaign levels = the signed path (capacity_check months) + the level beyond ($200k a month). Accounts needed at today's rates:
    views / (views per Reel x Reels per account per day x 30)."""
    ms = []
    for m in cap.get("months") or []:
        ms.append({"month": m.get("month"), "target": m.get("target"), "views": m.get("views_needed"), "reels": m.get("reels_needed"),
                   "accounts": m.get("accounts_needed"), "now": m.get("month") == month,
                   "blocked": (m.get("accounts_needed") or 0) > (cap.get("accounts_supported") or cap.get("seats_used_for_math") or 1)})
    per1m, vpr, pace = cap.get("net_per_1m_views"), cap.get("median_views_per_reel"), cap.get("pace_per_account_day") or 4
    views = GOAL_MONTH / per1m * 1e6 if per1m else None
    accts = views / (vpr * pace * 30) if views and vpr else None
    return {"path": ms, "beyond": {"target": GOAL_MONTH, "views": round(views) if views else None, "accounts": round(accts, 1) if accts else None,
                                   "cap": (cap.get("accounts_supported") or cap.get("seats_used_for_math") or 1), "blocked": bool(accts and accts > (cap.get("accounts_supported") or cap.get("seats_used_for_math") or 1)),
                                   "lever": "R-CAPACITY card (cap-1117): views per Reel, more clusters, or a second model"}}


def treasury(polaris: dict | None, net: dict | None) -> dict:
    by = (net or {}).get("by_account") or []
    pairs = [(v.get("account") or v.get("account_id"), v.get("account_id") or "", v.get("net")) for v in by if isinstance(v, dict)] if isinstance(by, list)         else [(k, k, (v.get("net") if isinstance(v, dict) else v)) for k, v in by.items()]
    rows = [{"account": a, "id": i, "net": round(float(n), 2)} for a, i, n in pairs if isinstance(n, (int, float)) and n]
    rows.sort(key=lambda r: -r["net"])
    fb = lambda r: "fb" in str(r["id"]).lower() or "(fb" in str(r["account"]).lower() or str(r["account"]).lower().startswith("fb")   # noqa: E731
    ig = sum(r["net"] for r in rows if not fb(r))
    return {"label": (polaris or {}).get("label"), "actual": (polaris or {}).get("actual"), "target": (polaris or {}).get("target"),
            "expected": (polaris or {}).get("expected"), "status": (polaris or {}).get("status"),
            "traced": rows[:4], "ig_traced": round(ig, 2), "total": ((net or {}).get("coverage") or {}).get("net_total")}


def holds(h: dict) -> list:
    return [{"account": k, "by": v.get("by"), "since": v.get("since"), "text": v.get("text")}
            for k, v in ((h or {}).get("accounts") or {}).items() if isinstance(v, dict) and not v.get("lifted_at")]


def bots_at_work(w: dict, n: int = 6) -> list:
    its = [x for x in ((w or {}).get("items") or {}).values() if isinstance(x, dict) and x.get("state") in ("ready", "woken", "acked")]   # live work only
    its.sort(key=lambda x: str(x.get("due") or x.get("created_at") or ""))
    return [{"bot": BOT_NAME.get(x.get("bot"), x.get("bot")), "what": x.get("event") or x.get("kind"), "account": x.get("account"),
             "cluster": x.get("cluster"), "state": x.get("state"), "due": x.get("due"), "why": str(x.get("why") or "")[:120]} for x in its[:n]]


def sales(month_doc: dict, net_doc: dict, polaris: dict | None, now_ict) -> dict:
    """sales-desk-1113 (Vincent sells: chat, PPVs, whales). Pure, read-only, from Stacked reads only (no chat content):
    NET today / last 7 days, buys by type, paying fans and the top fans by spend (anonymous Stacked fan ids), the daily need."""
    from datetime import timedelta
    day, month = now_ict.date().isoformat(), now_ict.strftime("%Y-%m")
    txs = ((month_doc.get("months") or {}).get(month) or {}).get("transactions") or []
    prev = (now_ict.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    txs = txs + (((month_doc.get("months") or {}).get(prev) or {}).get("transactions") or [])
    def ict(t):
        from datetime import datetime, timezone, timedelta as td
        try:
            return datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(timezone(td(hours=7)))
        except ValueError:
            return None
    today = [x for x in txs if (ict(x.get("at")) or now_ict).date().isoformat() == day]
    week = [x for x in txs if ict(x.get("at")) and (now_ict - ict(x.get("at"))).days < 7]
    by = {}
    for x in week:
        by[x.get("type")] = by.get(x.get("type"), 0) + 1
    fans = [f for f in (net_doc.get("fans") or []) if isinstance(f, dict) and not f.get("test_member") and (f.get("net") or 0) > 0]
    fans.sort(key=lambda f: -(f.get("net") or 0))
    total = sum(f.get("net") or 0 for f in fans)
    need = None
    p = polaris or {}
    if p.get("target") and p.get("actual") is not None:
        import calendar
        left = calendar.monthrange(now_ict.year, now_ict.month)[1] - now_ict.day + 1
        need = round(max(0.0, (p["target"] - p["actual"]) / max(1, left)), 2)
    return {"net_today": round(sum(float(x.get("net") or 0) for x in today), 2), "need_per_day": need,
            "net_7d": round(sum(float(x.get("net") or 0) for x in week), 2), "buys_7d": by, "paying_fans": len(fans),
            "top": [{"fan": str(f.get("fan"))[-4:], "net": f.get("net"), "buys": f.get("tx"), "types": f.get("types"),
                     "this_week": (f.get("net_by_week") or {}).get(sorted((f.get("net_by_week") or {"": 0}).keys())[-1]) if f.get("net_by_week") else None,
                     "from": ", ".join(sorted((f.get("links") or {}).keys())) or None} for f in fans[:3]],
            "whale_share": round(100 * (fans[0].get("net") or 0) / total) if fans and total else None}


def build(person: str, src: dict, viewer: str | None = "__same__") -> dict:
    """Pure: everything the War Room shows for one person, from already-read sources."""
    be = src.get("birdseye") or {}
    pv = src.get("push") or {}
    items = [{"key": i.get("key"), "title": i.get("title"), "short": i.get("short"), "owner": i.get("owner"), "bot": i.get("bot"),
              "kind": i.get("kind"), "status": i.get("status"), "number": i.get("number")} for i in (pv.get("items") or [])]
    gl = ((src.get("goal_loop") or {}).get("models") or {}).get("M1") or {}
    return {"person": person, "treasury": treasury(be.get("polaris"), src.get("net")), "mover": be.get("mover"),
            "levels": levels(src.get("capacity") or {}, src.get("month") or ""),
            "objective": objective(be.get("fix"), gl.get("order"), items),
            "economy": [{"key": b.get("key"), "steps": [{"key": s.get("key"), "name": s.get("name"), "big": s.get("big"), "status": s.get("status"),
                                                          "sub": s.get("sub"), "rate": s.get("rate"), "word": s.get("word")}
                                                         for s in (b.get("steps") or [])]} for b in (be.get("blocks") or [])],
            "push": items, "pushable": pv.get("pushable"), "holds": holds(src.get("holds") or {}),
            "bots": bots_at_work(src.get("wakes") or {}), "events": [l for l in (src.get("battle") or {}).get("lines") or []][:6],
            "battle": (src.get("battle") or {}).get("summary"),
            "sales": sales(src.get("stacked_month") or {}, src.get("net") or {}, be.get("polaris"), src["now_ict"]) if src.get("now_ict") else None,
            # v5 (Nov 15): the live Test per lane + its variables, the 14-day log, the capacity decision, the last decisions
            "tests": tests_by_id((src.get("campaigns") or {}).get("campaigns") or []),
            "log": daily_log(src.get("snaps") or {}, src.get("revenue") or {}, src.get("reviews") or [], src.get("changes") or {}, person,
                             src["now_ict"].date().isoformat()) if src.get("now_ict") else [],
            "capacity_card": capacity_card(src.get("capacity") or {}, person if viewer == "__same__" else viewer),
            "decisions": src.get("decisions") or [],
            # v10 (Nov 15): the whole business, from the System Tracker + the doctor pages + the COO fronts' own files
            "grid": grid(src.get("boxes") or {}), "instruments": instruments(src.get("boxes") or {}), "chain": chain(src.get("boxes") or {}),
            "doctors": src.get("doctors") or {},
            "coo": {"stories": {"box": _tile(dict((src.get("boxes") or {}).get("stories") or {}, id="stories")),
                                "rows": story_rows(src.get("story_reads") or {}, src.get("labels") or {}, src["now_ict"].date().isoformat() if src.get("now_ict") else "2026-11-15")},
                    "facebook": dict(fb_summary(src.get("fb_feed") or {}), box=_tile(dict((src.get("boxes") or {}).get("facebook") or {}, id="facebook"))),
                    "carousels": {"box": _tile(dict((src.get("boxes") or {}).get("carousels") or {}, id="carousels"))}},
            "may_decide": {"Vincent": "all", "Elle": "qualifying"}.get(person if viewer == "__same__" else viewer, "none")}


# ------------------------------------------------------------------ live (cached, read-only)
_MEMO: dict = {}
_LOCK = threading.Lock()


def push_peek(PU, person: str, viewer: str | None, max_age: float = 300) -> dict | None:
    """The Push list the Planner's Push bar already built (push.cached_view, ~22 s cold): reused read-only, never rebuilt here.
    None = not built yet (the War Room shows it as loading and asks again soon)."""
    try:
        with PU._MLOCK:
            hit = PU._MEMO.get((person, viewer))
    except Exception:  # noqa: BLE001
        return None
    return hit[1] if hit and time.time() - hit[0] < max_age else None


def cached(person: str, viewer: str | None, push_view_fn=None) -> dict:
    k = (person, viewer)
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(k)
        if hit and now - hit[0] < (TTL if hit[1].get("push_ready") else 10):
            return hit[1]
    from datetime import datetime, timedelta, timezone
    src = {"month": datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m"), "capacity": _load("capacity_check.json", {}),
           "now_ict": datetime.now(timezone(timedelta(hours=7))), "stacked_month": _load("stacked_month.json", {}),
           "net": _load("stacked_net.json", {}), "holds": _load("setup_holds.json", {}), "goal_loop": _load("goal_loop.json", {}),
           "wakes": _load("wake_items.json", {}), "campaigns": _load("campaigns.json", {}), "snaps": _load("morning_report_snapshots.json", {}),
           "revenue": _load("revenue_daily.json", {}), "changes": _load("change_log.json", {}), "reviews": _jsonl("review_log.jsonl", 400),
           "decisions": (_load("warroom_decisions.json", {}).get("decisions") or [])[-20:][::-1],
           "boxes": (_load("system_tracker.json", {}) or {}).get("boxes") or {}, "story_reads": _load("story_reads.json", {}),
           "fb_feed": _load("fb_feed.json", {}), "doctors": doctors(),
           "labels": {p.get("id"): (p.get("label") or p.get("id")) for p in (_load("accounts.json", {}) or {}).get("profiles") or [] if isinstance(p, dict) and not p.get("archived")}}
    try:
        import birdseye as BE
        src["birdseye"] = BE.get() or {}
    except Exception:  # noqa: BLE001
        src["birdseye"] = {}
    try:
        pv = push_view_fn(person, viewer) if push_view_fn else None
    except Exception:  # noqa: BLE001
        pv = None
    src["push"] = pv or {}
    try:
        import battle_brief as BB
        src["battle"] = BB.for_report(person)
    except Exception:  # noqa: BLE001
        src["battle"] = {}
    out = build(person, src, viewer)
    out["push_ready"] = pv is not None
    out["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _LOCK:
        _MEMO[k] = (now, out)
    return out


# ------------------------------------------------------------------ v5 (Nov 15, Vincent grilled Q1-Q7 "implement now")
import re as _re

_SAMPLE = _re.compile(r"(\d+) of (\d+) Reels (posted|mature)")
_WAIT = _re.compile(r"day (\d+)(?: of (\d+)| \(window was (\d+) days?\))")


def readiness(why, window) -> dict | None:
    """The same rule the page draws (hf-warroom.js readiness): ready = sample full (N > 0) AND the wait known and over;
    short = wait over (or N = 0) and sample not full; sample = full but the wait is not known; running = otherwise."""
    m = _SAMPLE.search(str(why or ""))
    if not m:
        return None
    n, N = int(m.group(1)), int(m.group(2))
    w = _WAIT.search(str(window or ""))
    d, wl = (int(w.group(1)), int(w.group(2) or w.group(3))) if w else (None, None)
    wait_ok = (d >= wl) if wl else None
    full = N > 0 and n >= N
    state = "ready" if full and wait_ok is True else "sample" if full else "short" if (wait_ok or N == 0) else "running"
    return {"state": state, "n": n, "of": N, "day": d, "wait": wl}


def tests_by_id(camps: list) -> dict:
    """campaign id -> its stage and variables (the map lane carries the exact test id, review fix Nov 15: never guess by
    account + cluster). Variables from test_variables.declare (changed / fixed); two changed = void (change one needle mover)."""
    try:   # what each stage may change (test_variables.STAGE_DEFAULTS: the 20K guide); qualifying = the identity + US package
        from test_variables import STAGE_DEFAULTS as _SD
    except Exception:  # noqa: BLE001
        _SD = {}
    out = {}
    for c in sorted([c for c in camps or [] if isinstance(c, dict)], key=lambda c: str(c.get("created") or c.get("created_at") or "")):
        if c.get("failed") or c.get("archived"):
            continue
        cl = (c.get("strategy_cluster") or {}).get("id")
        if not c.get("profile_id") or not cl:
            continue
        vs = [v for v in c.get("variables") or [] if isinstance(v, dict)]
        ch = [v.get("name") for v in vs if v.get("role") == "changed"]
        allowed = _SD.get(c.get("ofm_stage"))
        qual = c.get("ofm_stage") == "account_qualification"
        out[str(c.get("id"))] = {"test_id": c.get("id"), "stage": "qualifying" if qual else (c.get("ofm_stage") or "test"),
                                 "changed": ch, "fixed": [v.get("name") for v in vs if v.get("role") == "fixed"],
                                 "declared": bool(vs), "package": list(allowed) if allowed else [],
                                 # Nov 15: next_test asks a declaration for every stage but qualifying (direct copy, stage package)
                                 "needs_declare": not vs and not qual,
                                 # void = a change outside what the stage allows (a stage package counts as one variable)
                                 "void": bool(ch) and (not set(ch) <= set(allowed) if allowed is not None else len(ch) > 1)}
    return out


def _ict_day(iso) -> str | None:
    from datetime import datetime, timedelta, timezone
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=7))).date().isoformat()
    except ValueError:
        return None


def daily_log(snaps: dict, revenue: dict, reviews: list, changes: dict, person: str, today: str, n: int = 14) -> list:
    """Imperium feedback box 1: one row a day, newest first: Reels posted this week, views per Reel, profile visits, buyers
    (the Morning Report's 06:25 snapshot), NET that day (revenue_daily), Reels approved that day (review_log) and what changed
    that day (change_log)."""
    from datetime import date, timedelta
    t = date.fromisoformat(today)
    days = [(t - timedelta(days=i)).isoformat() for i in range(n)]
    net = {x.get("date"): x.get("usd") for x in (revenue or {}).get("days") or [] if isinstance(x, dict)}
    appr, chg = {}, {}
    for r in reviews or []:
        if isinstance(r, dict) and r.get("action") == "approve":
            k = _ict_day(r.get("at"))
            appr[k] = appr.get(k, 0) + 1
    for c in (changes or {}).get("changes") or []:
        if isinstance(c, dict):
            chg.setdefault(_ict_day(c.get("at")), []).append(str(c.get("what") or c.get("key") or "")[:80])
    rows = []
    for d in days:
        k = ((((snaps or {}).get("days") or {}).get(d) or {}).get(person) or {}).get("kpis") or {}
        v = lambda key: (k.get(key) or {}).get("v")   # noqa: E731
        rows.append({"date": d, "posted_week": v("prod_posted"), "vpr": v("views_per_reel"), "visits": v("profile_visits"),
                     "buyers": v("ig_buyers"), "net": net.get(d), "approved": appr.get(d, 0), "changes": chg.get(d, [])})
    return rows


def capacity_card(cap: dict, person: str) -> dict | None:
    """R-CAPACITY (Vincent's call, never automatic): the first month on the signed path that needs more accounts than the cap."""
    if person != "Vincent":
        return None
    limit = (cap.get("accounts_supported") or cap.get("seats_used_for_math") or 1)   # cap-1117: accounts the clusters can fill, no fixed cap
    for m in cap.get("months") or []:
        if (m.get("accounts_needed") or 0) > limit:
            return {"month": m.get("month"), "target": m.get("target"), "accounts_needed": m.get("accounts_needed"), "cap": limit,
                    "views_needed": m.get("views_needed"), "vpr_at_cap": m.get("views_per_reel_at_cap"),
                    "median_vpr": cap.get("median_views_per_reel"),
                    "options": ["Raise views per Reel", "Source more clusters", "Add a second model"]}
    return None


ALERT_CAP = 3


def alerts_due(units: dict, step: str | None, prev_step: str | None, sent: dict, day: str) -> list:
    """Pure. Telegram lines for COS to send (R-Q6): a test turned ready to judge (to its decider: Elle for qualifying,
    Vincent for the rest) and the tightest step moved (to both). Once per key; at most 3 per person per day."""
    used = {}
    for k, v in (sent or {}).items():
        if isinstance(v, dict) and v.get("day") == day:
            used[v.get("person")] = used.get(v.get("person"), 0) + 1
    out = []

    def add(person, key, text):
        if key in (sent or {}) or used.get(person, 0) >= ALERT_CAP:
            return
        used[person] = used.get(person, 0) + 1
        out.append({"person": person, "key": key, "text": text})
    if step and prev_step and step != prev_step:
        for p in ("Vincent", "Elle"):
            add(p, f"wr-step-{step}-{day}", f"The tightest step moved from {prev_step} to {step}. Open the War Room.")
    for pid, u in sorted((units or {}).items()):
        r = readiness(u.get("why"), u.get("window"))
        if not r or r["state"] != "ready":
            continue
        who = "Elle" if u.get("state") == "qualifying" else "Vincent"
        add(who, f"wr-ready-{pid}-{u.get('test')}",
            f"Test ready to judge: {u.get('handle')} {u.get('test')} ({r['n']} of {r['of']} Reels, wait done). Decide in the War Room.")
    return out


def next_step(step, prev, due: list):
    """The step remembered after this run: a move is remembered only once its alert was queued (at the cap it waits)."""
    if not prev or step == prev or not step:
        return step or prev
    return step if any(str(a.get("key", "")).startswith("wr-step-") for a in due) else prev


ALERTS = STATE / "warroom_alerts.json"


def send_alerts(model: str = "M1") -> dict:
    """Every 15 min after market_cache writes the battle snapshot: queue due lines as one-off COS tasks (push.py's ONEOFF file,
    the same path a Push uses), keyed so a line never repeats."""
    from datetime import datetime, timedelta, timezone
    import battle_brief as BB
    import push as PU
    day = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    cur, _ = BB.today_and_before(model)
    try:
        st = json.loads(ALERTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {"sent": {}, "step": None}
    try:
        import birdseye as BE
        step = ((BE.get() or {}).get("fix") or {}).get("step")
    except Exception:  # noqa: BLE001
        step = None
    due = alerts_due((cur or {}).get("units") or {}, step, st.get("step"), st.get("sent") or {}, day)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if due:
        with PU._Lock(PU.ONEOFF_LOCK):
            try:   # a queue file that does not parse is never overwritten (answer_wake / autopost refuse the same way)
                od = json.loads(PU.ONEOFF.read_text(encoding="utf-8")) if PU.ONEOFF.exists() else {}
            except ValueError:
                return {"queued": 0, "error": "wake_oneoff.json does not parse: nothing queued"}
            tasks = od.setdefault("tasks", [])
            have = {t.get("key") for t in tasks if isinstance(t, dict)}
            for a in due:
                if a["key"] not in have:
                    tasks.append({"key": a["key"], "bot": "chief", "ref": f"War Room line for {a['person']}", "due": day,
                                  "account": "War Room alert (R-Q6)", "created_at": now, "by": "core/war_room send_alerts",
                                  "note": f"Send {a['person']} this one line on Telegram, nothing else: {a['text']}"})
            PU._save(PU.ONEOFF, od)
    sent = {k: v for k, v in (st.get("sent") or {}).items() if isinstance(v, dict) and v.get("day", "") >= (datetime.fromisoformat(day) - timedelta(days=7)).date().isoformat()}
    for a in due:
        sent[a["key"]] = {"day": day, "person": a["person"], "at": now}
    tmp = ALERTS.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sent": sent, "step": next_step(step, st.get("step"), due)}, indent=1), encoding="utf-8")
    import os
    os.replace(tmp, ALERTS)
    return {"queued": len(due), "step": step}


# ------------------------------------------------------------------ v10 (Nov 15, Vincent: "look at every business system and the rules
# book ... what would a general / CEO / COO need to see to steer it to 200k"): every System Tracker box in one of 10 areas, the
# instruments (can we trust today's numbers: Imperium metric validity first), the funnel chain's sub-conversion rates vs R-FUNNEL,
# the doctor pages' checks, and the COO fronts (Stories per account, Facebook repurpose).
AREAS = [
    ("money", "Money and the goal", ("net_plan", "official_goal", "money_sources", "traced_sales", "margin", "spend_caps", "funnel_math",
                                     "diminishing_returns", "goal_consistency")),
    ("reads", "Instruments: can we trust the numbers", ("readings_missing", "pixel_reads", "pixel_phone", "pixel_fallback", "analyst_reads",
                                                        "daily_status", "results_feed")),
    ("market", "Market and positioning", ("positioning", "desire_bank", "clusters_in_play", "source_supply", "handles", "source_judging",
                                          "scraper", "qual_bank")),
    ("tests", "Tests ladder", ("tests", "lessons", "recheck") + tuple(f"lad_{n}" for n in ("1", "2", "3", "3_5", "4", "5", "6", "7", "8", "9", "10", "11", "12"))),
    ("factory", "Reel factory", ("producer", "gen_tools", "captions", "weekly_volume", "production_posts", "ig_posting", "publisher",
                                 "prepub_audit", "media_tool", "zernio")),
    ("funnel", "Views, funnel and sales", ("views", "funnel_steps", "subscribers", "instagram_buyers", "chatbot", "ppv_band")),
    ("coo", "COO fronts", ("stories", "facebook", "carousels")),
    ("accounts", "Accounts", ("pool", "spare_accounts", "new_accounts", "account_checks", "proxies_billing")),
    ("desk", "Decisions and the desk", ("wait_vincent", "autopilot_questions", "wait_elle", "board_hygiene", "calendar_clutter", "routines",
                                        "holefm_bottleneck", "autopilot_alerts", "autopilot_run")),
    ("health", "Systems health", ()),
]
_RANK = {"red": 0, "yellow": 1, "grey": 2, "green": 3}


def _tile(b: dict) -> dict:
    return {"id": b.get("id"), "label": b.get("label") or b.get("id"), "owner": b.get("owner"), "status": b.get("status") or "grey",
            "face": str(b.get("face") or "")[:220], "threshold": str(b.get("threshold") or "")[:160], "runbook": str(b.get("runbook") or "")[:220]}


def grid(boxes: dict) -> list:
    """Every tracker box in exactly one area (acc_* = Accounts, unknown = Systems health); bad first inside an area."""
    where = {i: k for k, _, ids in AREAS for i in ids}
    out = {k: [] for k, _, _ in AREAS}
    for i, b in (boxes or {}).items():
        if not isinstance(b, dict):
            continue
        k = "accounts" if str(i).startswith("acc_") else where.get(i, "health")
        out[k].append(_tile(dict(b, id=b.get("id") or i)))
    res = []
    for k, name, _ in AREAS:
        ts = sorted(out[k], key=lambda t: (_RANK.get(t["status"], 2), str(t["label"])))
        cnt = {s: sum(1 for t in ts if t["status"] == s) for s in ("red", "yellow", "grey", "green")}
        res.append({"key": k, "name": name, "tiles": ts, "counts": cnt})
    return res


INSTRUMENT_ORDER = ("readings_missing", "pixel_reads", "pixel_phone", "pixel_fallback", "analyst_reads", "daily_status", "results_feed")


def instruments(boxes: dict) -> dict:
    """Can we trust today's numbers? Worst of the measuring boxes; the unscored tests first (that is what bad reads cost)."""
    rows = [_tile(dict(boxes[i], id=i)) for i in INSTRUMENT_ORDER if isinstance((boxes or {}).get(i), dict)]
    bad = [r for r in rows if r["status"] in ("red", "yellow")]
    st = "red" if any(r["status"] == "red" for r in rows) else "yellow" if bad else "green"
    return {"status": st, "rows": sorted(rows, key=lambda r: (_RANK.get(r["status"], 2), INSTRUMENT_ORDER.index(r["id"])))}


_NUM = lambda s: int(str(s).replace(",", ""))   # noqa: E731
THIN = 30   # doctor_funnel: "enough inputs (30+ is our guess)"


def chain(boxes: dict) -> list:
    """The funnel after attention, with sub-conversion rates against R-FUNNEL marks (30 days, from the tracker boxes):
    profile visits -> link taps (30%) -> Stacked visitors (bridge 90% x platform 90% = 81%) -> subscribers (12%).
    A rate whose input is under 30 is marked thin (no verdict yet)."""
    import re
    f = str(((boxes or {}).get("funnel_steps") or {}).get("face") or "")
    m = re.search(r"([\d,]+) profile visits, ([\d,]+) link taps, ([\d,]+) Stacked visitors", f)
    pv, lt, sv = (tuple(_NUM(x) for x in m.groups()) if m else (None, None, None))
    sb = re.search(r"\(([\d,]+) from ([\d,]+) in 30 days\)", str(((boxes or {}).get("subscribers") or {}).get("face") or ""))
    subs = _NUM(sb.group(1)) if sb else None
    if sb and sv is None:
        sv = _NUM(sb.group(2))

    def step(key, name, n, prev, target, owner):
        rate = round(100 * n / prev, 1) if (n is not None and prev) else None
        return {"key": key, "name": name, "n": n, "of": prev, "rate": rate, "target": target, "owner": owner,
                "thin": prev is None or prev < THIN, "status": None if rate is None else ("green" if rate >= target else "red")}
    return [{"key": "visits", "name": "Profile visits", "n": pv, "of": None, "rate": None, "target": 2.5, "owner": "Strategist", "thin": False, "status": None},
            step("link", "Link taps", lt, pv, 30, "COS reads"),
            step("stacked", "Stacked visitors", sv, lt, 81, "COS reads"),
            step("subs", "Subscribers", subs, sv, 12, "COS reads")]


def doctor_rows(md: str) -> dict:
    """The doctor pages' tables (state/playbooks/doctor_*.md): step -> {target, owner, checks in order}."""
    import re
    out = {}
    for ln in str(md or "").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 2 or not cells[0].startswith("**"):
            continue
        name = re.sub(r"\*\*(.+?)\*\*.*", r"\1", cells[0]).strip().lower()
        four = len(cells) >= 4   # the funnel / ops tables: step | target | owner | checks; the attention table: number | checks
        out[name] = {"target": cells[1] if four else "", "owner": cells[2] if four else "",
                     "checks": [c.strip() for c in re.split(r"\s*->\s*", cells[-1]) if c.strip()]}
    return out


def doctors() -> dict:
    d = {}
    for n in ("doctor_attention.md", "doctor_funnel.md", "doctor_ops.md"):
        try:
            d.update(doctor_rows((STATE / "playbooks" / n).read_text(encoding="utf-8")))
        except OSError:
            pass
    return d


def story_rows(reads: dict, labels: dict, today: str) -> list:
    """Stories posted per account in the last 7 days (state/story_reads.json), the dead ones first."""
    from datetime import date, timedelta
    t = date.fromisoformat(today)
    days = {(t - timedelta(days=i)).isoformat() for i in range(7)}
    rows = []
    for acc, per in (reads or {}).items():
        if not isinstance(per, dict) or (labels and acc not in labels):   # live accounts only (labels = non-archived profiles)
            continue
        posted = sum(int((v or {}).get("posted") or 0) for d, v in per.items() if d in days and isinstance(v, dict))
        last = max((d for d, v in per.items() if isinstance(v, dict) and int(v.get("posted") or 0) > 0), default=None)
        rows.append({"account": acc, "label": (labels or {}).get(acc) or acc, "posted_7d": posted, "last_day": last,
                     "facebook": "facebook" in acc or acc.startswith("fb_") or "_fb" in acc})
    rows.sort(key=lambda r: (r["posted_7d"], r["last_day"] or ""))
    return rows


def fb_summary(feed: dict, week: str | None = None) -> dict:
    """Facebook repurpose (state/fb_feed.json): the go switch (Vincent's), items by status, this week's planned slots, last error."""
    its = [x for x in ((feed or {}).get("items") or {}).values() if isinstance(x, dict)]
    if week is None:   # review fix: "this week" = the current ISO week only (the snapshot also holds next week)
        from datetime import datetime, timedelta, timezone
        y, wk, _ = datetime.now(timezone(timedelta(hours=7))).isocalendar()
        week = f"{y}-W{wk:02d}"
    slots = [s for k, w in (((feed or {}).get("snapshot") or {}).get("weeks") or {}).items() if isinstance(w, dict) and k == week
             for a in w.get("accounts") or [] for s in a.get("slots") or [] if isinstance(s, dict)]
    failed = sorted([x for x in its if x.get("status") == "failed"], key=lambda x: str(x.get("updated_at") or ""))
    return {"go": bool(((feed or {}).get("settings") or {}).get("fb_go")), "failed": len(failed),
            "planned": sum(1 for s in slots if s.get("status") == "planned"), "posted": sum(1 for s in slots if s.get("status") == "posted"),
            "last_error": (failed[-1].get("error") if failed else None), "last_failed_at": (failed[-1].get("updated_at") if failed else None)}
