"""birdseye-1111 (PC Claude 2026-11-11; Vincent: "upgrade conquer page and morning report to be so visual when i look at it i
immedeitely have a birdseye view"). ONE picture for both pages, read-only, no new numbers: every value comes from the Morning
Report's KPIs (core/morning_report._all_kpis) and the Reel factory funnel (core/job_failures.funnel).

The picture (the mentor's frame, fitted to Reels by PC Claude: a judgment call):
  the goal (NET, the top number)  <-  the machine: 8 steps a Reel and then a person goes through, each with its own number,
  the share that passes to the next step where both counts exist, and ONE "tightest step" mark.

The mark (rule, in order):
  1. Walk the machine upstream to downstream by block: Reels posted -> views -> profile visits -> buyers. The first block that is
     behind (red / yellow) or not measured is where to look: a downstream number is not judged while the block before it starves.
  2. Inside the Reels block: fewer Reels started than the week needs = "start more"; else the step with the lowest pass share
     (job_failures: a step with fewer than 5 Reels going in is not judged); no share readable = the posted step itself.
A step that is not measured is grey, never green, and says so. Nothing here writes anything.
"""
from __future__ import annotations

import threading
import time

TTL = 300
_LOCK = threading.Lock()
_MEMO: dict = {}
_BUSY: set = set()
BEHIND = ("red", "yellow")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _n(v) -> str:
    f = _num(v)
    if f is None:
        return "?"
    return f"{f:,.0f}" if abs(f) >= 100 or f == int(f) else f"{f:,.1f}"


def _kpi(k: dict, key: str) -> dict:
    x = (k or {}).get(key)
    return x if isinstance(x, dict) else {}


def _step(key, name, big, sub, status="none", word="", **more) -> dict:
    return {"key": key, "name": name, "big": str(big), "sub": str(sub or ""), "status": status, "word": word, **more}


def _rate(f: dict, a: str, b: str):
    """The share that passes a -> b, only when job_failures judged that step (5+ Reels going in)."""
    for label, pct in (f.get("rates") or {}).items():
        if label.startswith(f"{a} -> {b}"):
            return pct
    return None


def chain(k: dict, goal: dict | None = None, path: dict | None = None, funnel: dict | None = None, totals: dict | None = None) -> dict:
    """Pure. k = the report's KPIs by key, goal = report["goal"], path = report["path"], funnel = job_failures.funnel(),
    totals = {"views_30d", "link_visits_30d"} (by-model totals, optional)."""
    f, t = funnel or {}, totals or {}
    pp, vw, us, pv, by, sup = (_kpi(k, x) for x in ("prod_posted", "views_per_reel", "us_share", "profile_visits", "ig_buyers", "supply"))
    has_f = bool(f.get("started"))
    days = f.get("days") or 7
    # ---- block 1: make Reels (counts of the last `days`)
    make = [_step("sources", "Sources", sup.get("value_label") or "Not read", f"need {sup.get('target_label')}" if sup else "",
                  sup.get("status") or "grey", sup.get("word") or "Not read", fb=bool(sup))]
    if has_f:
        s0 = f["started"]
        r1, r2, r3 = _rate(f, "started", "finished"), _rate(f, "decided", "approved"), _rate(f, "approved", "posted")   # labels, see job_failures.STEPS
        early = f.get("early") or {}   # funnel-split-1118: thin reads say so
        made_sub = f"of {s0} started" + (f" · rate on the last {f['made_n']} Reels ({f['made_days']} days)" if f.get("made_n") and f.get("made_days") != days
                                         else "" if f.get("made_n") else " · under 30 Reels, not judged yet")
        make += [_step("made", "Made", f["finished"], made_sub, rate=r1, flow=round(100 * f["finished"] / s0), fb=True),
                 _step("review", "Review", f["approved"], (f"of {f.get('decided', f['finished'])} reviewed, {f.get('waiting_review', 0)} waiting" if 'decided' in f else f"of {f['finished']} finished") + (f" · early read ({early['review']} Reels)" if early.get("review") else ""), rate=r2, flow=round(100 * f["approved"] / s0), fb=True),
                 _step("posted", "Posted", f["posted"], f"of {f.get('postable', f['approved'])} approved" + (f" · early read ({early['posted']} Reels)" if early.get("posted") else ""), pp.get("status") or "none", pp.get("word") or "",
                       rate=r3, flow=round(100 * f["posted"] / s0), fb=True)]
    else:
        make += [_step("made", "Made", "Not read", "", "grey", "Not read", fb=False), _step("review", "Review", "Not read", "", "grey", "Not read", fb=False),
                 _step("posted", "Posted", pp.get("value") if pp else "Not read", "this week" if pp else "", pp.get("status") or "grey", pp.get("word") or "Not read", fb=bool(pp))]
    # ---- block 2: sell (people)
    lv, v30 = _num(t.get("link_visits_30d")), _num(t.get("views_30d"))
    sell = [_step("views", "Views per Reel", vw.get("value_label") or "Not read", f"need {str(vw.get('target_label') or '').split(' needed')[0]}" if vw else "",
                  vw.get("status") or "grey", vw.get("word") or "Not read", fb=bool(vw),
                  extra=(f"US audience {us.get('value_label')}, need {us.get('target_label')}" if us else "")),
            _step("visits", "Profile visits", pv.get("value_label") or "Not measured", f"need {pv.get('target_label')}" if pv else "",
                  pv.get("status") or "grey", pv.get("word") or "Not measured", fb=bool(pv) and pv.get("status") != "grey"),
            _step("clicks", "Link visits", _n(lv) if lv is not None else "Not read", "30 days" + (f" · {100 * lv / v30:.1f}% of views" if lv is not None and v30 else ""),
                  "none" if lv is not None else "grey", "No target set" if lv is not None else "Not read", fb=lv is not None),
            _step("buyers", "Buyers", by.get("value_label") or "Not read", f"from Instagram · need {str(by.get('target_label') or '').split(' (')[0]}" if by else "",
                  by.get("status") or "grey", by.get("word") or "Not read", fb=bool(by))]
    # ---- the one mark
    need = _num(pp.get("target"))
    fix = None
    if pp.get("status") in BEHIND or not pp:
        if not pp:
            fix = ("posted", "Reels posted is not read", "The top of the machine cannot be judged without it.")
        elif has_f and need and f["started"] < need:
            fix = ("sources", "Too few Reels started", f"{f['started']} started in {days} days, {_n(need)} must post each week.")
        else:
            judged = [(s["rate"], i, s) for i, s in enumerate(make) if s.get("rate") is not None]
            if judged:
                _, _, s = min(judged, key=lambda x: (x[0], x[1]))
                fix = (s["key"], {"made": "Making", "review": "Review", "posted": "Posting"}[s["key"]],
                       f"{s['big']} {s['sub']}: {s['rate']}% pass.")
            else:
                fix = ("posted", "Reels posted", f"{pp.get('value_label')} this week. Too few Reels to name the step inside the factory.")
    else:
        for s in (sell[0], sell[1], sell[3]):
            if s["status"] in BEHIND:
                fix = (s["key"], s["name"], f"{s['big']}, {s['sub']}.")
                break
            if s["status"] == "grey":
                fix = (s["key"], s["name"], "Not measured: the machine cannot be judged past this step.")
                break
    for s in make + sell:
        s["fix"] = bool(fix and s["key"] == fix[0])
    gm = (goal or {}).get("month") or {}
    months = [{"label": m.get("label"), "target": m.get("target"), "actual": m.get("actual"), "now": bool(m.get("partial"))}
              for m in ((path or {}).get("months") or [])]
    lost = next(iter(f.get("lost") or {}), None)
    return {"v": 1,
            "polaris": {"label": gm.get("label") or "NET this month", "actual": gm.get("actual"), "target": gm.get("target"), "expected": gm.get("expected"),
                        "status": gm.get("status") or "grey", "unit": gm.get("unit") or "", "word": gm.get("word") or ""} if gm else None,
            "path": {"months": months, "total_target": (path or {}).get("total_target"), "total_actual": (path or {}).get("total_actual")} if months else None,
            "mover": {"label": "Reels posted this week", "value": _num(pp.get("value")), "target": need, "expected": _num(pp.get("expected")),
                      "status": pp.get("status") or "grey", "word": pp.get("word") or ""} if pp else None,
            "blocks": [{"key": "make", "title": "Make Reels", "window": f"last {days} days" if has_f else "", "steps": make},
                       {"key": "sell", "title": "Turn views into buyers", "window": "last 30 days", "steps": sell}],
            "fix": {"step": fix[0], "title": fix[1], "text": fix[2]} if fix else None,
            "yield": ({"started": f["started"], "posted": f["posted"], "pct": round(100 * f["posted"] / f["started"]), "days": days,
                       "lost": f"{lost} ({f['lost'][lost]})" if lost else ""} if has_f else None)}


def from_report(rep: dict, funnel: dict | None = None, k: dict | None = None, mk: dict | None = None, funnels: dict | None = None,
                buyers: dict | None = None) -> dict:
    kk = k if k is not None else {x.get("key"): x for x in (rep.get("all_kpis") or []) if isinstance(x, dict)}
    d = chain(kk, rep.get("goal"), rep.get("path"), funnel, ((rep.get("by_model") or {}).get("all") or {}))
    ms = models_block(mk, funnels or {}, buyers)
    if ms:
        d["models"] = ms
    d["since"] = _since_live(rep)   # map-1112: real deltas since yesterday's snapshot
    if rep.get("role") == "coo":   # coo-map-1112: Elle's own picture
        d["coo"], d["since"] = _coo_live(rep)
    d["loops"] = _loops_live(d)   # loops-1112: Market -> Positioning -> Money under the goal
    d["market_pos"] = _market_pos_live()   # mappos-1112: one line per model in the More fold
    try:   # battle-1112: one Battle map line in the More fold (first screen unchanged)
        import battle_brief as _BB
        d["battle"] = _BB.for_report("Vincent")
    except Exception:  # noqa: BLE001
        d["battle"] = None
    for m in d.get("models") or []:
        if m.get("pic"):
            m["pic"]["loops"] = _loops_live(m["pic"], m.get("id"))
    try:   # goal-loop-1111: who is on the Tightest step, since when, which rung (core/goal_loop.py, read-only here)
        import goal_loop as GL
        d["loop"] = GL.status("all")
        for m in d.get("models") or []:
            if m.get("pic"):
                m["pic"]["loop"] = GL.status(m.get("id"))
    except Exception:  # noqa: BLE001
        pass
    return d


def buyers_by_model(fans: list, ig_ids, of_account, ids: list, first: str | None) -> dict:
    """buyers-split-1111 (Vincent 2026-11-11: "Why isnt buyer split ... Those need to be split"). Pure. The SAME rule as the
    unified number (core/sensors_watch.funnel): a buyer = a paying fan credited 50%+ to Instagram links; under 50% = partly traced.
    Each fan lands in exactly ONE model (the model holding the largest part of the fan's Instagram credit; a tie or an unknown
    account = the first model), so the models add up to the total. -> {model id: {"buyers": n, "partial": n}}"""
    ig = set(ig_ids or [])
    first = first if first in ids else (ids[0] if ids else None)
    out = {i: {"buyers": 0, "partial": 0} for i in ids}
    if not first:
        return out
    for f in fans or []:
        if not isinstance(f, dict):
            continue
        aid = f.get("account_ids") or {}
        shares = aid if isinstance(aid, dict) else {a: 1.0 / len(aid) for a in aid}
        igs = {a: (_num(v) or 0.0) for a, v in shares.items() if a in ig}
        tot = sum(igs.values())
        if tot <= 0 or (_num(f.get("net")) or 0) <= 0 or not f.get("first_tx"):
            continue
        per: dict = {}
        for a, v in igs.items():
            try:
                m = of_account(str(a))
            except Exception:  # noqa: BLE001
                m = None
            m = m if m in ids else first
            per[m] = per.get(m, 0.0) + v
        top = max(ids, key=lambda i: (per.get(i, 0.0), i == first))
        out[top]["buyers" if tot >= 0.5 else "partial"] += 1
    return out


def buyers_cached(ttl: int = TTL) -> dict | None:
    """Per model, from the same records as the unified number. None (= "Not measured") when the buyer watch is older than 6 h,
    exactly when the unified number goes grey."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("bm")
    if hit and now - hit[0] < ttl:
        return hit[1]
    out = None
    try:
        import json
        from datetime import datetime, timezone
        import model_kpis as MK
        import sensors_watch as SW
        sw = json.loads((SW.STATE / "sensors_watch.json").read_text(encoding="utf-8"))
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(str(sw.get("at")).replace("Z", "+00:00"))).total_seconds() / 3600
        if age <= 6 and (sw.get("funnel") or {}).get("instagram_buyers") is not None:
            w = MK.who()
            fans = (json.loads((SW.STATE / "stacked_net.json").read_text(encoding="utf-8")) or {}).get("fans") or []
            ig = {k for k, p in SW._profiles().items() if p.get("platform") == "instagram"}
            out = buyers_by_model(fans, ig, w["of_account"], [m["id"] for m in w.get("models") or []], w.get("first"))
    except Exception:  # noqa: BLE001  unreadable -> not measured, never a made-up 0
        out = None
    with _LOCK:
        _MEMO["bm"] = (time.time(), out)
    return out


def models_block(mk: dict | None, funnels: dict, buyers: dict | None = None) -> list | None:
    """birdseye-models-1111 (Vincent 2026-11-11: one picture per model as well as the unified one). Pure. mk = core/model_kpis
    (the hourly per-model numbers), funnels = job_failures.funnel_by_model, buyers = buyers_by_model. None with fewer than 2 models
    (the page then has no switch). A model that is not launched gets one line, never a grey machine."""
    if not mk or not mk.get("many"):
        return None
    out = []
    for m in mk.get("models") or []:
        name = m.get("name") or m.get("id")
        if not m.get("launched"):
            out.append({"id": m.get("id"), "name": name, "launched": False, "note": f"{name} is not launched yet. Her picture starts when she is live."})
            continue
        k = dict(m.get("kpis") or {})
        nm, lr = _kpi(k, "net_model"), _kpi(k, "link_rate")
        goal = {"month": {"label": f"{name}: NET this month", "actual": nm.get("value"), "target": nm.get("target"), "expected": nm.get("expected"),
                          "status": nm.get("status") or "grey", "unit": "$", "word": nm.get("word") or ""}} if nm else None
        b = (buyers or {}).get(m.get("id")) if isinstance(buyers, dict) else None   # buyers-split-1111: her own buyers, judged like the total
        if b is not None:
            n, part = int(b.get("buyers") or 0), int(b.get("partial") or 0)
            k["ig_buyers"] = {"key": "ig_buyers", "value": n, "value_label": str(n), "target": 1, "target_label": "1+",
                              "status": "green" if n >= 1 else "red", "word": "Started" if n >= 1 else "None yet", "partial": part}
        else:
            k.pop("ig_buyers", None)
        pic = chain(k, goal, None, funnels.get(m.get("id")) or {}, None)
        if pic.get("mover"):
            pic["mover"]["expected"] = None   # model_kpis paces her week by another rule than the report: one should-be tick only, on All
        for s in pic["blocks"][1]["steps"]:
            if s["key"] == "clicks":
                has = _num(lr.get("value")) is not None
                s.update(big=lr.get("value_label") or "Not read", sub="per 1,000 views · 30 days" if has else "", status="none" if has else "grey",
                         word="No target set" if has else "Not read", fb=has)
            elif s["key"] == "buyers":
                if b is None:
                    s.update(big="Not measured", sub="", status="grey", word="Not measured", fb=False)
                elif b.get("partial"):
                    s["sub"] += f" · {int(b['partial'])} partly traced"
        out.append({"id": m.get("id"), "name": name, "launched": True, "pic": pic})
    return out


def funnels_cached(ttl: int = TTL) -> dict:
    """Per model: the same factory count, each Reel in exactly one model (job_failures.funnel_by_model). {} when unreadable."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("fm")
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        import job_failures as JF
        import model_kpis as MK
        f = JF.funnel_by_model(MK.who()) or {}
    except Exception:  # noqa: BLE001
        f = {}
    if f or not hit:
        with _LOCK:
            _MEMO["fm"] = (time.time(), f)
        return f
    return hit[1]


def model_kpis_cached() -> dict | None:
    try:
        import model_kpis as MK
        return MK.cached()
    except Exception:  # noqa: BLE001
        return None


def funnel_cached(ttl: int = TTL) -> dict:
    """The factory funnel, read at most every 5 min (it opens the job queue read-only and reads the Review list)."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("f")
    if hit and now - hit[0] < ttl:
        return hit[1]
    import job_failures as JF
    f = JF.funnel() or {}
    if f or not hit:   # a failed read keeps the last good funnel
        with _LOCK:
            _MEMO["f"] = (time.time(), f)
        return f
    return hit[1]


def _build() -> dict:
    import morning_report as MR
    return (MR.cached("Vincent") or {}).get("birdseye") or {}


def get(wait: bool = False) -> dict | None:
    """Conquer's entry. Never makes the page wait: the last picture at once, a fresh one built in the background every 5 min.
    None until the first one is ready."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("v")
        fresh = hit and now - hit[0] < TTL
        start = not fresh and "v" not in _BUSY
        if start:
            _BUSY.add("v")

    def run():
        try:
            d = _build()
            if d:
                with _LOCK:
                    _MEMO["v"] = (time.time(), d)
        except Exception:  # noqa: BLE001  the old picture stays
            pass
        finally:
            with _LOCK:
                _BUSY.discard("v")
    if start:
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="birdseye").start()
    with _LOCK:
        hit = _MEMO.get("v")
    return dict(hit[1], read_at=hit[0]) if hit else None


# ------------------------------------------------------------------ loops-1112: the three loops under the goal
def loops(market: dict | None, boards: dict | None, polaris: dict | None, fix: dict | None, visits: dict | None = None) -> list:
    """Pure. Market (feeds) -> Positioning (tests) -> Money (sells). One status, one big number, two short lines each."""
    mk = market or {}
    appr, prop = int(mk.get("approved") or 0), bool(mk.get("proposed"))
    if appr:
        stale = int(mk.get("processable") or 0) and int(mk.get("current") or 0) * 2 < int(mk.get("processable") or 0)
        m_st, m_big, m_word = ("amber", f"{appr} desires", "Reads out of date") if stale else ("green", f"{appr} desires", "Bank approved")
    elif prop:
        m_st, m_big, m_word = "amber", "Waiting", "Bank waits for your OK"
    else:
        m_st, m_big, m_word = "red", "Empty", "No desire bank yet"
    m_lines = [f"{int(mk.get('current') or 0)} of {int(mk.get('processable') or 0)} competitors read recently",
               "Market bot: on" if mk.get("bot_live") else "Market bot: starts Mon 06:15"]
    wait = run = qual = 0
    for b in (boards or {}).values():
        for l in (b or {}).get("lanes") or []:
            if (l.get("pick") or {}).get("source") in ("system", "strategist"):
                wait += 1
            run += l.get("state") == "stage_a"
            qual += l.get("state") == "qualifying"
    p_st = "amber" if wait else ("grey" if not boards else "green")
    p_lines = [f"{run} Stage A running",
               "Profile visits: " + (str((visits or {}).get("big")) if (visits or {}).get("big") else "not measured")]
    pol = polaris or {}
    a, t = pol.get("actual"), pol.get("target")
    money_big = f"${a:,.0f} of ${t:,.0f}" if isinstance(a, (int, float)) and isinstance(t, (int, float)) else "–"
    f_title = (fix or {}).get("title")
    return [
        {"key": "market", "title": "Market", "what": "feeds the desires", "status": m_st, "big": m_big, "word": m_word, "lines": m_lines, "go": "workshop"},
        {"key": "positioning", "title": "Positioning", "what": "tests her looks", "status": p_st,
         "big": f"{wait} to approve" if wait else "Nothing waiting", "word": "Stage A picks", "lines": p_lines, "go": "workshop/board"},
        {"key": "money", "title": "Money", "what": "turns views into NET", "status": pol.get("status") or "grey", "big": money_big,
         "word": str(pol.get("label") or "NET"), "lines": [f"Tightest step: {f_title}" if f_title else "No step behind"], "go": ""},
    ]


def _loops_live(d: dict, model_id: str | None = None) -> list | None:
    try:
        import market_desire as MD
        import models as M
        import tests_board as TB
        md = MD.load()
        bl = md.get("bank_list") or {}
        cards = ((md.get("market") or {}).get("cards") or {})
        market = {"approved": len((bl.get("approved") or {}).get("desires") or []), "proposed": bool(bl.get("proposal")),
                  "bot_live": MD.market_owns()}
        cn = MD.competitors()["counts"]   # the competitor list the bank is built from (read within its fresh window)
        market.update(current=int(cn.get("read_current") or 0) + len(cards), processable=int(cn.get("processable") or 0))
        boards = {}
        for mid, m in (M.load().get("models") or {}).items():
            if m.get("status") in ("live", "launching") and (model_id is None or mid == model_id):
                b = TB.peek(mid)
                if b:
                    boards[m.get("name") or mid] = b
        vis = next((s for bk in d.get("blocks") or [] for s in bk.get("steps") or [] if s.get("key") == "visits"), None)
        return loops(market, boards, d.get("polaris"), d.get("fix"), vis if vis and vis.get("status") != "grey" else None)
    except Exception:  # noqa: BLE001  the picture shows without the row
        return None


# ------------------------------------------------------------------ map-1112: since yesterday (real deltas, pure)
SINCE_KPIS = (("prod_posted", "Reels posted this week"), ("views_per_reel", "Views per Reel"), ("ig_buyers", "Instagram buyers"))


def since_lines(rep: dict, snaps: dict, person: str = "Vincent", days_left: float | None = None) -> list:
    """Pure. What changed since yesterday's 06:25 ICT snapshot: NET (and what each day now needs), the 3 KPIs that moved,
    then solved / slipped items. At most 5 lines; [] when there is no earlier snapshot."""
    today = str(rep.get("date") or "")
    prev = max((d for d in ((snaps or {}).get("days") or {}) if d < today), default=None)
    if not prev:
        return []
    y = ((snaps["days"][prev] or {}).get(person) or {})
    out = []
    g = ((rep.get("goal") or {}).get("month") or {})
    a, t, ya = g.get("actual"), g.get("target"), (y.get("goal") or {}).get("month")
    if isinstance(a, (int, float)) and isinstance(ya, (int, float)):
        need = ""
        if isinstance(t, (int, float)) and days_left and days_left > 0 and t > a:
            need = f" (each day now needs ${(t - a) / days_left:,.0f})"
        out.append({"text": f"NET {'+' if a >= ya else '-'}${abs(a - ya):,.0f} since yesterday{need}", "tone": "good" if a > ya else "bad"})
    now = {k.get("key"): k for k in rep.get("all_kpis") or [] if isinstance(k, dict)}
    for key, label in SINCE_KPIS:
        v, yv = (now.get(key) or {}).get("value"), ((y.get("kpis") or {}).get(key) or {}).get("v")
        if isinstance(v, (int, float)) and isinstance(yv, (int, float)) and v != yv:
            out.append({"text": f"{label}: {yv:,.0f} → {v:,.0f}", "tone": "good" if v > yv else "bad"})
    sv = rep.get("solved") or {}
    for it in (sv.get("items") or [])[:2]:
        out.append({"text": "Fixed: " + str(it.get("text") or it)[:120], "tone": "good"})
    for it in (sv.get("slipped") or [])[:2]:
        out.append({"text": "Slipped: " + str(it.get("text") or it)[:120], "tone": "bad"})
    return out[:5]


def _since_live(rep: dict) -> list:
    try:
        import calendar
        import json as _json
        from datetime import datetime, timedelta, timezone
        from pathlib import Path as _P
        snaps = _json.loads((_P(__file__).resolve().parent.parent / "state" / "morning_report_snapshots.json").read_text(encoding="utf-8"))
        now = datetime.now(timezone(timedelta(hours=7)))
        left = calendar.monthrange(now.year, now.month)[1] - (now.day - 1) - (now.hour * 60 + now.minute) / 1440
        return since_lines(rep, snaps, str(rep.get("person") or "Vincent"), left)
    except Exception:  # noqa: BLE001  the screen says "no change read yet"
        return []


# ------------------------------------------------------------------ coo-map-1112: Elle's own bird's-eye (pure)
COO_LANES = [("Accounts", "keeps the testers live", [("setup", "Set up"), ("spares", "Spares ready")]),
             ("Content flow", "gets Reels out", [("reviewed", "Reviewed"), ("held", "Held"), ("posts", "Posted on time")]),
             ("Approvals and sourcing", "keeps the machine fed", [("approvals", "Approvals in 24 h"), ("new_creators", "New creators")])]
COO_SINCE = (("posts", "Posts on time"), ("reviewed", "Reels reviewed"), ("held", "Reels held"), ("spares", "Spare accounts"),
             ("approvals", "Approvals in 24 h"), ("new_creators", "New creators"))
_ST = {"yellow": "amber", "red": "red", "green": "green", "grey": "grey"}


def coo_view(rep: dict) -> dict:
    """Pure. Elle's goal + 3 lanes from her own KPIs (value label, target label, status). A missing KPI shows as not measured."""
    k = {x.get("key"): x for x in rep.get("all_kpis") or [] if isinstance(x, dict)}
    lanes = []
    for name, what, items in COO_LANES:
        boxes = []
        for key, title in items:
            x = k.get(key) or {}
            boxes.append({"title": title, "big": str(x.get("value_label") or "Not measured"),
                          "sub": ("target: " + str(x.get("target_label"))) if x.get("target_label") else "", "status": _ST.get(str(x.get("status") or "grey"), "grey")})
        lanes.append({"name": name, "what": what, "boxes": boxes})
    g = (rep.get("goal") or {}).get("week") or {}
    return {"goal": {"label": g.get("label") or "Production Reels posted this week", "actual": g.get("actual"), "target": g.get("target"),
                     "expected": g.get("expected"), "status": _ST.get(str(g.get("status") or "grey"), "grey")}, "lanes": lanes}


def since_coo(rep: dict, snaps: dict, person: str = "Elle") -> list:
    """Pure. Elle's deltas vs yesterday's snapshot: Reels posted this week, then her KPIs that moved, then fixed / slipped. Max 5."""
    today = str(rep.get("date") or "")
    prev = max((d for d in ((snaps or {}).get("days") or {}) if d < today), default=None)
    if not prev:
        return []
    y = ((snaps["days"][prev] or {}).get(person) or {})
    out = []
    a, ya = ((rep.get("goal") or {}).get("week") or {}).get("actual"), (y.get("goal") or {}).get("week")
    if isinstance(a, (int, float)) and isinstance(ya, (int, float)) and a != ya:
        out.append({"text": f"Reels posted this week: {ya:,.0f} → {a:,.0f}", "tone": "good" if a > ya else "bad"})
    now = {x.get("key"): x for x in rep.get("all_kpis") or [] if isinstance(x, dict)}
    for key, label in COO_SINCE:
        v, yv = (now.get(key) or {}).get("value"), ((y.get("kpis") or {}).get(key) or {}).get("v")
        if isinstance(v, (int, float)) and isinstance(yv, (int, float)) and v != yv:
            better = v < yv if key == "held" else v > yv   # fewer held Reels is better
            u = "%" if str((now.get(key) or {}).get("unit") or "") == "%" or (key == "posts" and max(v, yv) <= 100 and "of" not in str((now.get(key) or {}).get("value_label") or "x of")) else ""
            if not u and key == "posts":
                u = "%"
            out.append({"text": f"{label}: {yv:,.0f}{u} → {v:,.0f}{u}", "tone": "good" if better else "bad", "key": label})
    sv = rep.get("solved") or {}
    out += [{"text": "Fixed: " + str(i.get("text") or i)[:120], "tone": "good"} for i in (sv.get("items") or [])[:2]]
    seen = {x.get("key") for x in out if x.get("key")}   # one fact, one line: a KPI already listed is not repeated as slipped
    out += [{"text": "Slipped: " + str(i.get("text") or i)[:120], "tone": "bad"} for i in (sv.get("slipped") or [])[:2]
            if not any(str(i.get("text") or "").startswith(k) for k in seen)]
    return [{k: v for k, v in x.items() if k != "key"} for x in out[:5]]


def _coo_live(rep: dict) -> tuple:
    try:
        import json as _json
        from pathlib import Path as _P
        snaps = _json.loads((_P(__file__).resolve().parent.parent / "state" / "morning_report_snapshots.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        snaps = {}
    return coo_view(rep), since_coo(rep, snaps, str(rep.get("person") or "Elle"))


# ------------------------------------------------------------------ mappos-1112: one market-position line per model (More fold)
def market_pos(pos: dict, today: str) -> list:
    """Pure. [{name, combo, verdict, lane_score, desires: [(trait, verdict)], moves}] from the latest day of market_positions.json."""
    days = sorted((pos or {}).get("days", {}))
    if not days:
        return []
    import market_supply as _MS
    out = []
    for mid, r in sorted((pos["days"][days[-1]] or {}).items()):
        out.append({"id": mid, "name": r.get("name") or mid, "placed": r.get("placed"), "combo": r.get("combo"), "verdict": r.get("verdict"),
                    "lane_score": r.get("lane_score"), "desires": [[d.get("trait"), d.get("verdict")] for d in r.get("desires") or []],
                    "moves": _MS.moves(pos, mid, today)})
    return out


def _market_pos_live() -> list:
    try:
        import datetime as _dt
        import json as _json
        from pathlib import Path as _P
        p = _P(__file__).resolve().parent.parent / "state" / "market_positions.json"
        pos = _json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        return market_pos(pos, _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=7))).date().isoformat())
    except Exception:  # noqa: BLE001
        return []
