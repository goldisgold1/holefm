"""chain-1121: the bird's-eye (Vincent Nov 21: "figure out what to be on the birdseye view", then "ok make them").

The chain sheet (state/playbooks/chain.md) drawn as one pipeline for one person: the main line's 12 steps, each with its own
number from its own record, the supply lines, the tests as Reels going out, one move, and what is down or quiet.

Read-only. build() is pure: every record is handed in (sources() loads them from state; the dashboard adds the tests report).
A record that is missing shows "not on record"; nothing here is guessed. Elle's view carries no money and no positioning, and
the server refuses her Vincent's view (api_get), not only the page.
"""
from __future__ import annotations

import calendar
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
ICT = timezone(timedelta(hours=7))
ROLE = {"Vincent": "ceo", "Elle": "coo"}
ORDER = ["creators", "scoring", "clusters", "sources", "accounts", "stage_a", "production", "making", "review", "posting", "stories", "carousels", "reads", "decisions"]
LABEL = {"creators": "Creators", "scoring": "Scoring", "clusters": "Verticals", "sources": "Sources", "accounts": "Accounts", "stage_a": "Stage A",
         "production": "Production", "making": "Making", "review": "Review", "posting": "Posting", "stories": "Stories", "carousels": "Carousels",
         "reads": "Reads", "decisions": "Decisions", "chat": "Chat & sales"}
# chain.md, Owner column (rows 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13) + Stories / Carousels lanes
OWNER = {"creators": "Vincent, Elle", "scoring": "Labeller", "clusters": "Strategist", "sources": "Vincent, Elle", "accounts": "Elle, Rosie",
         "stage_a": "Vincent decides", "production": "Vincent decides", "making": "Producer", "review": "Elle", "posting": "Publisher",
         "stories": "Image Producer, Elle", "carousels": "Producer, Elle", "reads": "Rosie, Elle", "decisions": "Vincent", "chat": "Vincent"}
MINE = {"Vincent": {"creators", "sources", "stage_a", "production", "decisions"}, "Elle": {"creators", "sources", "accounts", "review", "stories", "carousels", "reads"}}
# the planner's block -> the step it works on (day_planner block ids)
BLOCK_STEP = {"source": "sources", "src-urgent": "sources", "w-creators": "creators", "decide": "decisions", "review": "review", "approvals": "review",
              "ops": "accounts", "qc": "posting"}
LAMPS = ["carousels", "stories", "market", "facebook", "funnel_steps"]
COO_LAMPS = ["carousels", "stories"]
STATUS = {"red": "red", "yellow": "warn", "green": "ok"}
NA = "not on record"


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _l(x) -> list:
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _day(t: datetime) -> str:
    return f"{t.strftime('%b')} {t.day}"


def _clean(title: str) -> str:
    return re.sub(r"\s*\((?:carried|late)[^)]*\)\s*$", "", str(title or "")).strip()


def _short(title: str) -> str:
    """The move in one short line: no leading one-word label ("Source: "), nothing after the first bracket, colon or semicolon."""
    t = _clean(title)
    m = re.match(r"^[A-Z][A-Za-z-]*:\s+(.+)$", t)
    t = re.split(r"\s\(|:\s|;", m.group(1) if m else t)[0].strip()
    return t[:1].upper() + t[1:]


def _station(key, n="?", unit="", sub=NA, state="na") -> dict:
    return {"key": key, "label": LABEL[key], "n": str(n), "unit": unit, "sub": sub, "state": state, "owner": OWNER[key], "mine": False, "tight": False}


def _row(sc: dict, key: str) -> dict:
    return next((r for r in _l(sc.get("scorecard")) if r.get("key") == key), {})


def _box(tracker: dict, bid: str) -> dict:
    b = tracker.get("boxes")
    if isinstance(b, dict):
        return _d(b.get(bid))
    return next((r for r in _l(b) if r.get("id") == bid), {})


def _of(text) -> tuple | None:
    m = re.search(r"(\d+)\s*(?:of|/)\s*(?:the last\s*)?(\d+)", str(text or ""))
    return (m.group(1), m.group(2)) if m else None


def _code(label: str) -> str:
    m = re.search(r"·\s*((?:NC|CC|C)\d+)\b", str(label or ""))
    return m.group(1) if m else ""


def _review_count(src: dict, person_blocks: list) -> str | None:
    """The planner's own count (finished Reels + remakes), so the move and the station agree; else the HUD line."""
    for b in person_blocks:
        if b.get("id") in ("review", "approvals"):
            m = re.search(r"(\d+)\s+finished Reels?(?:\s*\+\s*(\d+)\s+remakes?)?", str(b.get("title") or ""))
            if m:
                return str(int(m.group(1)) + int(m.group(2) or 0))
    line = _line(src, "review")
    m = re.match(r"\s*(\d+)", str(line.get("value") or ""))
    return m.group(1) if m else None


def _line(src: dict, key: str) -> dict:
    lines = _d(_d(src.get("stats")).get("lines"))
    for rows in lines.values():
        for r in _l(rows):
            if key in (r.get("key"), r.get("id")):
                return r
    return {}


def arrivals(items: list, now: datetime) -> dict:
    """arrivals-1123: source Reels FOUND (queued_at) and ACCEPTED (accepted_at) per New York day, the last 7 days, oldest first."""
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    days = [(now.astimezone(ny).date() - timedelta(days=k)).isoformat() for k in range(6, -1, -1)]
    found, acc = [0] * 7, [0] * 7
    idx = {d: i for i, d in enumerate(days)}

    def day(v):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(ny).date().isoformat()
        except (TypeError, ValueError):
            return None
    for it in items or []:
        if not isinstance(it, dict):
            continue
        i = idx.get(day(it.get("queued_at")))
        if i is not None:
            found[i] += 1
        j = idx.get(day(it.get("accepted_at")))
        if j is not None:
            acc[j] += 1
    return {"days": days, "found": found, "accepted": acc}


def _arrivals_live(now: datetime) -> dict | None:
    try:
        q = json.loads((STATE / "source_filter_queue.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    items = q.get("items") if isinstance(q, dict) else q
    items = list(items.values()) if isinstance(items, dict) else items
    return arrivals(items or [], now)


def _tests(src: dict) -> list:
    tr = _d(src.get("tests"))
    ongoing = _l(tr.get("ongoing"))
    by_id = {t.get("id"): t for t in ongoing}
    out = []
    for t in ongoing:
        if t.get("stage") == "production":
            continue
        pair = _of(re.search(r"\d+ of \d+ Reels posted", str(t.get("why") or "")) and t.get("why"))
        posted, of = (int(pair[0]), int(pair[1])) if pair else (0, 0)
        out.append({"title": f"{t.get('stage_label') or 'Test'} · {_code(t.get('label')) or '?'}", "account": str(t.get("account") or ""), "of": of, "posted": posted,
                    "read": 0, "late": "window was" in str(t.get("window") or ""), "text": " ".join(x for x in (str(t.get("why") or ""), str(t.get("window") or "")) if x),
                    "stage": "stage_a"})
    for g in _l(tr.get("production")):
        code = next((_code(by_id[i].get("label")) for i in g.get("test_ids") or [] if i in by_id and _code(by_id[i].get("label"))), "")
        of = int(g.get("of") or 0)
        posted, read = min(int(g.get("posted") or 0), of), min(int(g.get("mature") or 0), of)
        out.append({"title": f"Production · {code or str(g.get('cluster') or '?').split(' × ')[0].strip()}", "account": str(g.get("handle") or ""), "of": of, "posted": posted, "read": read,
                    "late": int(g.get("posted") or 0) == 0, "text": " · ".join(x for x in (str(g.get("line") or ""), str(g.get("why") or "")) if x), "stage": "production"})
    for t in out:   # chain-1121e: one verdict a test, for the cut
        t["verdict"] = "Not going out" if t["posted"] == 0 else "Late" if t["late"] else "Going out"
    return out


def _stations(person: str, src: dict, blocks: list) -> list:
    stats, sc, tracker = _d(src.get("stats")), _d(src.get("scorecard")), _d(src.get("tracker"))
    tests = _tests(src)
    st = {}

    c14 = _d(src.get("creators_14d"))
    if "added_14d" in c14:
        n14 = int(c14.get("added_14d") or 0)
        tot = int(c14.get("total") or 0)
        c_state = "ok" if n14 >= 5 else ("warn" if (n14 > 0 or tot >= 20) else "red")
        c_sub = f"in 14d · biweekly ({tot} watched)" if tot else "in 14d · biweekly"
        st["creators"] = _station("creators", n14, "new", c_sub, c_state)
    else:
        r = _row(sc, "new_creators")
        if r:
            n_val = int(r.get("value") or 0) if str(r.get("value") or "").isdigit() else 0
            c_state = "ok" if n_val >= 5 else "warn"
            st["creators"] = _station("creators", r.get("value"), "new", "biweekly (14d cadence)", c_state)
        else:
            st["creators"] = _station("creators")

    lb = _d(src.get("labeller"))
    b = _box(tracker, "labels_health")
    face_l = str(b.get("face") or "")
    gemini_stale = "gemini_paused" in face_l.lower() or "gemini paused" in face_l.lower()
    if lb or gemini_stale:
        agent_on = bool(lb.get("agent_on"))
        live_on = bool(lb.get("live_on"))
        labels_n = lb.get("labels_count")
        queue_n = lb.get("queue_batches")
        if agent_on and live_on:
            sub_l = f"HoleBot Labeller live · {queue_n} batches queued" if queue_n is not None else "HoleBot Labeller live"
            st["scoring"] = _station("scoring", labels_n if labels_n is not None else "Live", "labelled" if labels_n is not None else "", sub_l, "ok")
        elif agent_on:
            st["scoring"] = _station("scoring", labels_n if labels_n is not None else "Shadow", "labelled" if labels_n is not None else "", "HoleBot Labeller shadow (labeller_live off)", "warn")
        else:
            st["scoring"] = _station("scoring", "off", "", "HoleBot Labeller off (labeller_agent off)", "warn")
    else:
        pair = _of(b.get("face"))
        st["scoring"] = (_station("scoring", pair[0], f"of {pair[1]}", "Reel descriptions worked", STATUS.get(b.get("status"), "na")) if pair
                         else _station("scoring", "–", "", face_l[:60] or NA, STATUS.get(b.get("status"), "na")) if b else _station("scoring"))

    b = _box(tracker, "stagea_ready")
    st["clusters"] = _station("clusters", b.get("value") if b.get("value") is not None else "?", "of 2", "ready for Stage A", STATUS.get(b.get("status"), "na")) if b else _station("clusters")

    ln = _line(src, "sources")
    pair = _of(ln.get("value"))
    if pair:
        st["sources"] = _station("sources", pair[0], f"of {pair[1]}", "for the next tests", STATUS.get(ln.get("state"), "red" if ln.get("state") == "red" else "na"))
    else:
        b_sup = _box(tracker, "source_supply")
        m_sup = re.search(r"(\d+)\s+fresh.*?(\d+)\s+needed", str(b_sup.get("face") or ""))
        b_jud = _box(tracker, "source_judging")
        r_sup = _row(sc, "supply")
        if m_sup:
            st["sources"] = _station("sources", m_sup.group(1), f"of {m_sup.group(2)}", "fresh sources this week", STATUS.get(b_sup.get("status"), "ok"))
        elif b_jud and b_jud.get("value") is not None:
            st["sources"] = _station("sources", int(b_jud["value"]), "waiting", "in source queue", STATUS.get(b_jud.get("status"), "warn"))
        elif r_sup and r_sup.get("value") is not None:
            st["sources"] = _station("sources", r_sup.get("value"), "wk", str(r_sup.get("value_label") or "supply runway"), STATUS.get(r_sup.get("status"), "na"))
        else:
            st["sources"] = _station("sources")

    r = _row(sc, "accounts")
    st["accounts"] = _station("accounts", r.get("value"), "of 2", str(r.get("value_label") or "spares ready"), STATUS.get(r.get("status"), "na")) if r else _station("accounts")

    t = next((x for x in tests if x["stage"] == "stage_a"), None)
    st["stage_a"] = (_station("stage_a", t["posted"], f"of {t['of']}", "out · past its window" if t["late"] else "out", "red" if t["late"] else "na") if t
                     else _station("stage_a", "–", "", "no test running", "na"))

    prod = [x for x in tests if x["stage"] == "production"]
    t = next((x for x in prod if x["posted"]), prod[0] if prod else None)
    if t:
        early = t["read"] < t["of"]
        st["production"] = _station("production", t["read"], f"of {t['of']}", "read · too early" if early else "read", "na" if early else "ok")
    else:
        st["production"] = _station("production", "–", "", "no window running", "na")

    r = _row(sc, "reels")
    pair = _of(r.get("value_label"))
    st["making"] = _station("making", pair[0], f"of {pair[1]}", "made this week", STATUS.get(r.get("status"), "na")) if pair else _station("making")

    _rl = _d(src.get("reviewer_live"))
    n = _review_count(src, [b for bl in _d(_d(src.get("plan")).get("blocks")).values() for b in _l(bl)])   # Elle's block, on both screens
    if _rl.get("inspector_live") and _rl.get("waiting") is not None:
        n = str(int(_rl["waiting"]))
    _rev_sub = "HoleBot Reviewer live" if (_rl.get("inspector_live") and n is not None and int(n) == 0) else "decision inside 24 h"
    st["review"] = _station("review", n, "waiting", _rev_sub, "red" if int(n) > 0 else "ok") if n is not None else _station("review")

    g = _d(stats.get("gold"))
    if isinstance(g.get("done"), (int, float)) and g.get("target"):
        st["posting"] = _station("posting", int(g["done"]), f"of {int(g['target'])}", "today" + (f" · {_row(sc, 'posts').get('value_label')}" if _row(sc, "posts") else ""),
                                 "ok" if g["done"] >= g["target"] else "red")
    else:
        st["posting"] = _station("posting")

    sd = _d(src.get("stories_data"))
    b_st = _box(tracker, "stories")
    if sd:
        ready_s = int(sd.get("approved") or 0)
        wait_s = int(sd.get("waiting_review") or 0)
        days_s = sd.get("min_days_left")
        tgt_s = int(sd.get("target_days") or 14)
        st_state = "ok" if (days_s is not None and float(days_s) >= tgt_s) else ("red" if (days_s is not None and float(days_s) < 3) else "warn")
        picker_s = f"{float(days_s):.1f}d of {tgt_s}d picker" if days_s is not None else f"{tgt_s}d picker"
        if wait_s:
            picker_s += f" · {wait_s} in review"
        st["stories"] = _station("stories", ready_s, "ready", picker_s, st_state)
    elif b_st:
        st["stories"] = _station("stories", b_st.get("value") if b_st.get("value") is not None else "?", "days", str(b_st.get("face") or NA).split(" · result")[0][:60], STATUS.get(b_st.get("status"), "na"))
    else:
        st["stories"] = _station("stories")

    cd = _d(src.get("carousels_data"))
    b_ca = _box(tracker, "carousels")
    if cd:
        q_c = int(cd.get("queued") or 0)
        w_c = int(cd.get("waiting_review") or 0)
        p7 = b_ca.get("value")
        c_parts = []
        if w_c:
            c_parts.append(f"{w_c} in review")
        if p7 is not None:
            c_parts.append(f"{int(p7)}/6 posted 7d")
        c_sub = " · ".join(c_parts) if c_parts else "ready in queue"
        c_state = "ok" if (q_c >= 6 or (p7 is not None and int(p7) >= 6)) else ("warn" if (q_c > 0 or w_c > 0) else "red")
        st["carousels"] = _station("carousels", q_c, "queued", c_sub, c_state)
    elif b_ca:
        st["carousels"] = _station("carousels", b_ca.get("value") if b_ca.get("value") is not None else "?", "in 7d", str(b_ca.get("face") or NA).split(" · result")[0][:60], STATUS.get(b_ca.get("status"), "na"))
    else:
        st["carousels"] = _station("carousels")

    pv = _line(src, "pvr")
    out_pv = next((o for o in _l(sc.get("outputs")) if "rofile visits" in str(o.get("label") or "")), {})
    if pv and pv.get("value") is None:
        st["reads"] = _station("reads", "down", "", str(out_pv.get("detail") or "profile visits not read"), "na")
    elif pv:
        st["reads"] = _station("reads", str(pv.get("value")), "", "profile visits read", "ok")
    else:
        st["reads"] = _station("reads")

    r = _row(sc, "tests")
    pair = _of(r.get("value_label"))
    if pair:
        st["decisions"] = _station("decisions", pair[0], f"of {pair[1]}", "tests decided on time", STATUS.get(r.get("status"), "na"))
    else:
        b_q = _box(tracker, "autopilot_questions")
        r_q = _row(sc, "questions")
        q_pair = _of(r_q.get("value_label"))
        if b_q and b_q.get("value") is not None:
            q_n = int(b_q["value"])
            q_sub = f"{q_pair[0]} of {q_pair[1]} on time" if q_pair else ("waiting on you" if q_n > 0 else "none waiting")
            st["decisions"] = _station("decisions", q_n, "waiting", q_sub, STATUS.get(b_q.get("status"), "red" if q_n > 0 else "ok"))
        elif q_pair:
            st["decisions"] = _station("decisions", q_pair[0], f"of {q_pair[1]}", "questions on time", STATUS.get(r_q.get("status"), "na"))
        else:
            st["decisions"] = _station("decisions")

    mine = set(MINE.get(person, set()))
    if person == "Vincent" and int(src.get("proposals") or 0) > 0:
        mine.add("clusters")
    for k in ORDER:
        st[k]["mine"] = k in mine
    out = [st[k] for k in ORDER]
    if person == "Vincent":   # chatloop-1122 + tg-funnel-1209: row 15 Sales is his (TG Joins -> TG DMs -> PPV Sold); Elle stops at Decisions
        tgf = _d(src.get("telegram_funnel"))
        tgt = _d(tgf.get("totals"))
        if tgt and (tgf.get("chain_4step") or tgt.get("dm_fans") is not None or tgt.get("current_subscribers") is not None):
            dm_7d = int(tgt.get("dm_fans") or 0)
            tg_subs = int(tgt.get("current_subscribers") or 0)
            tg_joins = int(tgt.get("joins") or 0)
            ppv_7d_usd = float(tgt.get("ppv_revenue_usd") or 0.0)
            ppv_7d_b = int(tgt.get("ppv_buyers") or 0)
            ppv_30d_usd = float(tgt.get("ppv_revenue_30d_usd") or 0.0)
            ppv_30d_b = int(tgt.get("ppv_buyers_30d") or 0)
            if dm_7d > 0 and ppv_7d_b > 0 and (ppv_7d_b / dm_7d) >= 0.12:
                st_state = "ok"
            elif dm_7d > 0 and ppv_7d_b == 0:
                st_state = "warn"
            else:
                st_state = "na"
            sub_txt = (
                f"{tg_subs} TG subs (+{tg_joins}) · "
                f"PPV ${ppv_7d_usd:,.0f} 7d ({ppv_7d_b}b) · "
                f"${ppv_30d_usd:,.0f} 30d ({ppv_30d_b}b)"
            )
            s = _station("chat", str(dm_7d), "TG DMs 7d", sub_txt, st_state)
        else:
            c = _d(src.get("chat"))
            s = _station("chat", c.get("n", "?"), str(c.get("unit") or ""), str(c.get("sub") or NA), str(c.get("state") or "na"))
        s["mine"] = True
        out.append(s)
    return out


def _move(person: str, blocks: list) -> dict | None:
    """The person's top planned block that sits on a step of the chain (the planner ranks; nothing is ranked here)."""
    on_chain = [b for b in blocks if b.get("id") in BLOCK_STEP]
    if not on_chain:
        return None
    b = min(on_chain, key=lambda x: (float(x.get("prio") if x.get("prio") is not None else 9), blocks.index(x)))
    step = BLOCK_STEP[b["id"]]
    return {"title": _clean(b.get("title")), "text": str(b.get("done_means") or ""), "link": str(b.get("link") or ""), "step": LABEL[step], "key": step, "short": _short(b.get("title"))}


def _quiet(name: str, last, now: datetime, what: str) -> dict | None:
    t = _ts(last)
    if not t:
        return {"name": name, "state": "red", "text": f"{what}: {NA}"}
    days = (now.astimezone(ICT).date() - t.astimezone(ICT).date()).days
    return None if days < 1 else {"name": name, "state": "red", "text": f"{what} {_day(t.astimezone(ICT))} · {days} day{'s' if days != 1 else ''} ago"}


def build(person: str, src: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    src = _d(src)
    stats, sc, tracker, plan = _d(src.get("stats")), _d(src.get("scorecard")), _d(src.get("tracker")), _d(src.get("plan"))
    role = ROLE.get(person, "coo")
    blocks = _l(_d(plan.get("blocks")).get(person))
    stations = _stations(person, src, blocks)
    move = _move(person, blocks)
    if move:
        for s in stations:
            s["tight"] = s["key"] == move["key"]
    tests = _tests(src)
    out = {"ok": True, "person": person, "role": role, "read_ict": now.astimezone(ICT).strftime("%b %-d %H:%M"), "stations": stations, "move": move, "tests": tests}
    if person == "Vincent":
        _tgf = _d(src.get("telegram_funnel"))
        if _tgf.get("chain_4step"):
            out["telegram_funnel"] = _tgf

    cap = _l(_d(sc.get("capacity")).get("sources"))
    prod = [{"cluster": str(r.get("cluster")), "weeks": round(float(r.get("fresh") or 0) / float(r["need"]), 1)} for r in cap if r.get("kind") == "production" and r.get("need")]
    for r in prod:
        r["short"] = r["weeks"] < 2
    try:   # BIRTHGATE round 2: each supply row carries its plain name (the Bird's-eye shows r.name; no code on screen)
        import plain_names as _PNC
        _nmc = _PNC.names_for(person)
    except Exception:  # noqa: BLE001
        _nmc = {}
    for r in prod:
        r["name"] = _nmc.get(r["cluster"].upper()) or "a vertical"
    out["supply"] = {"arrived": _arrivals_live(now),   # arrivals-1123
                     "production": sorted(prod, key=lambda r: r["weeks"]),
                     "stage_a": [{"cluster": str(r.get("cluster")), "name": _nmc.get(str(r.get("cluster")).upper()) or "a vertical",
                                  "have": int(r.get("have") or 0), "need": int(r.get("need") or 14)} for r in _l(_d(stats.get("business")).get("supply_short"))]}

    down = []
    pv = _line(src, "pvr")
    if pv and pv.get("value") is None:
        o = next((x for x in _l(sc.get("outputs")) if "rofile visits" in str(x.get("label") or "")), {})
        down.append({"name": "Phone", "state": "red", "text": str(o.get("detail") or "profile visits not read")})
    if role == "ceo":
        _rl_b = _d(src.get("reviewer_live"))
        if not (_rl_b.get("inspector_live") and int(_rl_b.get("waiting") or 0) == 0):
            q = _quiet("Elle", _d(src.get("review_last")).get("Elle"), now, "Review last opened")
            if q:
                down.insert(0, q)
        for c in _l(stats.get("doctor")):
            if c.get("overdue") and not c.get("cleared"):
                down.append({"name": str(c.get("owner") or "?").capitalize(), "state": "red", "text": f"{c.get('n') or ''} {c.get('label') or ''}".strip()})
        bank = _d(stats.get("bank"))
        if isinstance(bank.get("net"), (int, float)) and bank.get("target"):
            d = now.astimezone(ICT)
            line = float(bank["target"]) * d.day / calendar.monthrange(d.year, d.month)[1]
            out["net"] = {"net": round(bank["net"]), "target": round(bank["target"]), "behind": max(0, round(line - bank["net"])), "day": d.day, "line_pct": round(100 * line / float(bank["target"]), 1)}
        else:
            out["net"] = None
        pos = _d(stats.get("positioning"))
        biz = _d(stats.get("business"))
        out["fit"] = {"model": str(pos.get("model") or ""), "pos": str(pos.get("pos") or ""), "value": biz.get("pv_rate"), "need": _d(pos.get("rule")).get("pvr") or biz.get("pv_target"),
                      "plain": str(pos.get("plain") or NA), "clusters": _d(pos.get("rule")).get("clusters")}
    else:
        rolled = _d(_d(plan.get("rolled")).get(person))
        for key, name, what in (("w-review", "Weekly", "Weekly review not held. You run it."), ("w-pulse", "Pulse", "Pulse not held. You lead.")):
            if int(rolled.get(key) or 0) > 0:
                down.append({"name": name, "state": "red", "text": f"{what} Carried {rolled[key]} day{'s' if rolled[key] != 1 else ''}."})
        g = _d(stats.get("gold"))
        out["posted"] = {"done": g.get("done"), "target": g.get("target"), "label": str(g.get("label") or "Reels posted today")}
        made = [int(m.group(1)) for t in tests for m in [re.search(r"(\d+) made, not posted", t["text"])] if m]
        out["waiting_out"] = {"n": sum(made), "parts": [f"{m} for {t['title'].split(' · ')[-1]}" for t in tests for m in re.findall(r"(\d+) made, not posted", t["text"])]}
        out["accounts"] = [{"handle": str(a.get("handle") or ""), "stage": str(a.get("stage") or ""), "next": str(a.get("next") or ""), "owner": str(a.get("owner") or ""),
                            "state": str(a.get("state") or "")} for a in _l(_d(stats.get("coo")).get("barracks"))][:8]
    if role == "ceo":   # lights2-1201: the stop alarms (core/stop_alarms, Vincent's own work-board cards) lead his down list
        stops = [{"name": "Alarm", "state": "red", "text": str(s.get("title") or "")[:140]} for s in _l(src.get("stop_alarms"))
                 if isinstance(s, dict) and s.get("title")]
        if stops:
            if any(s.get("check") == "phone" for s in _l(src.get("stop_alarms")) if isinstance(s, dict)):
                down = [x for x in down if x.get("name") != "Phone"]   # the same fact once: the phone's stop card says it
            down = stops + down
    if len(down) > 5:   # lights2-1201: nothing drops off the list unseen: the 5th line counts the rest
        rest = down[4:]
        down = down[:4] + [{"name": "More", "state": "red",
                            "text": f"{len(rest)} more down: " + "; ".join(str(x.get("text") or "")[:60] for x in rest[:3])
                                    + (" …" if len(rest) > 3 else "")}]
    out["down"] = down[:5]
    # a lamp's face ends in "· result: ..." (often money): only the first part is shown, and Elle gets her own lanes only
    out["lamps"] = [{"label": str(b.get("label") or i), "state": STATUS.get(b.get("status"), "na"), "text": str(b.get("face") or "").split(" · result")[0][:70]}
                    for i in (LAMPS if role == "ceo" else COO_LAMPS) for b in [_box(tracker, i)] if b]
    return out


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# lights2-1201: the stop-alarm cards on the work board (core/stop_alarms raises them, owner "ceo", key prefixes as in its docstring:
# postfail- / noqueue- / reads- / biolink-; auto_verdict._card stores them as "manual:v<N>-<key>"). Open = planned or in progress.
STOP_KEY = re.compile(r"^manual:v\d+-(postfail|noqueue|reads|biolink)-")
STOP_CHECK = {"postfail": "failed_post", "noqueue": "empty_queue", "reads": "readings", "biolink": "bio_link"}
STOP_ORDER = ("failed_post", "empty_queue", "readings", "phone", "bio_link")   # posting stops first, then the numbers, then the profile
_STOP_MEMO: dict = {}


def stop_alarm_rows(doc) -> list:
    """Pure. The open stop-alarm cards in a work_planning.json document: {title, check, at}, in STOP_ORDER, newest first within a
    check. The phone's readings card is check "phone" (it replaces the Phone line, the same fact)."""
    out = []
    for t in _l(_d(doc).get("tasks")):
        m = STOP_KEY.match(str(_d(t).get("source_key") or ""))
        if not m or t.get("owner") != "ceo" or t.get("status") not in ("planned", "in_progress"):
            continue
        chk = "phone" if str(t.get("source_key")).split(m.group(0), 1)[-1].startswith("phone-") else STOP_CHECK[m.group(1)]
        out.append({"title": str(t.get("title") or ""), "check": chk, "at": str(t.get("created_at") or "")})
    out.sort(key=lambda r: r["at"], reverse=True)
    return sorted(out, key=lambda r: STOP_ORDER.index(r["check"]))


def _stop_alarms() -> list:
    """stop_alarm_rows of the live work board, parsed once per (mtime, size): the store is about 13 MB (0.5-1 s to read)."""
    p = STATE / "work_planning.json"
    try:
        st = p.stat()
        sig = (st.st_mtime_ns, st.st_size)
        hit = _STOP_MEMO.get("wp")
        if not hit or hit[0] != sig:
            hit = (sig, stop_alarm_rows(json.loads(p.read_text(encoding="utf-8"))))
            _STOP_MEMO["wp"] = hit
        return list(hit[1])
    except (OSError, ValueError):
        return []


def sources(now: datetime | None = None, tests=None) -> dict:
    """The records build() reads, straight from state (no rebuilds). `tests` = the dashboard's cached tests report."""
    now = now or datetime.now(timezone.utc)
    plans = _load("day_plans.json", {})
    days = _d(plans.get("days"))
    today = now.astimezone(ICT).strftime("%Y-%m-%d")
    day = today if today in days else (max(days) if days else None)
    last = {}
    try:
        for ln in (STATE / "review_log.jsonl").read_text(encoding="utf-8").splitlines()[-400:]:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("person") and r.get("at"):
                last[r["person"]] = r["at"]
    except OSError:
        pass
    probs = _load("problems.json", {})
    rows = probs.get("problems") if isinstance(probs, dict) else probs
    rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
    proposals = sum(1 for p in rows if isinstance(p, dict) and p.get("status") == "open" and p.get("owner") == "ceo" and str(p.get("title") or "").startswith("New cluster:"))
    try:   # chatloop-1122: the chat app's counts-only summary (read-only sqlite, 300 s memo)
        import chat_loop_view as CLV
        chat = CLV.station(CLV.summaries())
    except Exception:  # noqa: BLE001
        chat = {}
    labeller_info = {}
    try:
        import labeller as LB
        lq = _load("label_queue.json", {})
        rl = _load("reel_labels.json", {})
        labels_obj = rl.get("labels") if isinstance(rl, dict) else rl
        labeller_info = {
            "agent_on": bool(LB._switch(LB.SWITCH_WAKE)),
            "live_on": bool(LB._switch(LB.SWITCH_LIVE)),
            "queue_batches": len(_d(lq.get("batches"))),
            "labels_count": len(labels_obj) if isinstance(labels_obj, (dict, list)) else None,
        }
    except Exception:  # noqa: BLE001
        labeller_info = {}

    creators_14d = {}
    try:
        rw_cr = _d(_load("research_workspace.json", {})).get("creators") or {}
        cr_rows = list(rw_cr.values()) if isinstance(rw_cr, dict) else (rw_cr if isinstance(rw_cr, list) else [])
        cutoff_14 = now - timedelta(days=14)
        added_14 = 0
        for row in cr_rows:
            if not isinstance(row, dict):
                continue
            dt_c = _ts(row.get("added_at"))
            if dt_c and dt_c >= cutoff_14:
                added_14 += 1
        creators_14d = {"added_14d": added_14, "total": len(cr_rows)}
    except Exception:  # noqa: BLE001
        creators_14d = {}

    stories_data = {}
    try:
        si_doc = _load("story_images.json", {})
        rw_si = _d(si_doc.get("runway"))
        rev_si = _d(rw_si.get("review"))
        wait_rc = None
        try:
            import review_cache as RC
            rc_st = RC.peek("stories") or {}
            wait_rc = rc_st.get("waiting") if rc_st.get("waiting") is not None else len(rc_st.get("items") or [])
        except Exception:  # noqa: BLE001
            wait_rc = None
        if rw_si or wait_rc is not None:
            stories_data = {
                "approved": int(rev_si.get("approved") or 0),
                "waiting_review": int(wait_rc if wait_rc is not None else (rev_si.get("waiting_review") or 0)),
                "min_days_left": rw_si.get("min_days_left"),
                "target_days": int(rw_si.get("target_days") or 14),
            }
    except Exception:  # noqa: BLE001
        stories_data = {}

    carousels_data = {}
    try:
        cp_doc = _load("carousel_posts.json", {})
        cp_items = cp_doc.get("posts") if isinstance(cp_doc, dict) else (cp_doc if isinstance(cp_doc, list) else [])
        queued_c = sum(1 for x in (cp_items or []) if isinstance(x, dict) and str(x.get("status") or "").lower() in ("queued", "ready", "scheduled", "approved"))
        wait_c = 0
        try:
            import review_cache as RC
            rc_ca = RC.peek("carousels") or {}
            wait_c = int(rc_ca.get("waiting") if rc_ca.get("waiting") is not None else len(rc_ca.get("items") or []))
        except Exception:  # noqa: BLE001
            wait_c = 0
        carousels_data = {"queued": queued_c, "waiting_review": wait_c}
    except Exception:  # noqa: BLE001
        carousels_data = {}

    tg_funnel_data = {}
    try:   # tg-funnel-1209: live read-only Bio/Bridge -> TG Group Joins -> TG DMs -> PPV Sold (60s memo)
        import telegram_funnel as TGF
        tg_funnel_data = TGF.get_compact_chain(days=7) or {}
    except Exception:  # noqa: BLE001
        tg_funnel_data = {}

    reviewer_live = {}
    try:
        import reel_inspector as _RI, review_cache as _RC
        if _RI.inspector_live():
            _rc_c = _RC.counts()
            _rc_w = sum(int(t.get("waiting") or 0) for t in (_rc_c.get("tabs") or []) if t.get("key") in ("stage_a", "production", "stories", "carousels") and t.get("read"))
            reviewer_live = {"inspector_live": True, "waiting": _rc_w}
    except Exception:  # noqa: BLE001
        reviewer_live = {}

    return {"stats": _load("game_stats.json", {}), "scorecard": _load("week_scorecard.json", {}), "tracker": _load("system_tracker.json", {}), "tests": tests,
            "plan": {"blocks": _d(days.get(day)) if day else {}, "rolled": _d(plans.get("rolled"))}, "review_last": last, "proposals": proposals, "chat": chat,
            "telegram_funnel": tg_funnel_data, "reviewer_live": reviewer_live,
            "stop_alarms": _stop_alarms(), "labeller": labeller_info, "creators_14d": creators_14d, "stories_data": stories_data, "carousels_data": carousels_data}


def api_get(q: dict, viewer: str | None, load, now: datetime | None = None) -> tuple:
    """GET /api/chain/v1[?who=Elle]. Each person gets their own; only Vincent may open the other one."""
    if viewer not in ROLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 401
    who = q.get("who")
    who = str((who[0] if isinstance(who, list) and who else who) or viewer)
    if who not in ROLE:
        return {"ok": False, "error": "who must be Vincent or Elle"}, 400
    if who != viewer and viewer != "Vincent":
        return {"ok": False, "error": "that view is Vincent's"}, 403
    try:
        src = load()
    except Exception:  # noqa: BLE001  a broken record still answers, with "not on record"
        src = {}
    out = dict(build(who, src, now), viewer=viewer)
    if now is None:   # line-1128 (Wave V, mockup "the line, live" A): the live read carries the line block; a fixed `now` (tests) stays pure
        ln = _line_live(who)
        if ln is not None:
            out["line"] = ln
    return out, 200


def _line_live(who: str) -> dict | None:
    """core/line_live.py, built for the person whose view this is (Elle's copy has no money or positioning numbers).
    Any failure = no block, and the page renders exactly as before."""
    try:
        import line_live as LL
        return LL.build(who)
    except Exception:  # noqa: BLE001
        return None
