"""[models-1111 part 5] The numbers and the open work per model, and the total of all models.

Read-only. Owner of ONE question: "per model, where does she stand and what is the next work for whom". It reads what other
modules already measured: core/models (who she is, her accounts and roles, her setup), state/back_plan.json "offers"
(per-account views, link visits, taps and money: core/offer_read + core/account_funnel), state/supply_need.json (sources per
cluster), core/model_team (tasks waiting for her Grok team). No second home for any number.

Money: NET is tied to the account (its bridge link and paid page), so a model's NET = the NET of her accounts. The month's
NET is read per paid page; until a second page is read it is one number for the whole business ("month_net").

Used by: core/back_plan.run (per-model rows + bot tasks when there are 2+ models), core/day_planner (a person's per-model
blocks), the Conquer strip and the System Tracker table (/api/models/v1/board).
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MB_STATE_DIR") or ROOT / "state")
SUPPLY_WEEKS = 2.0        # R-SUPPLY (same number as core/back_plan)


def _j(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _sum(rows: list, key: str):
    vals = [r.get(key) for r in rows if isinstance(r.get(key), (int, float))]
    return round(sum(vals), 2) if vals else None


def build(now: datetime | None = None, back: dict | None = None) -> dict:
    import models as M
    now = now or datetime.now(timezone.utc)
    d = M.load()
    many = len(d["models"]) > 1
    back = back if back is not None else (_j("back_plan.json", {}) or {})
    offers = {m.get("id"): m for m in ((back.get("offers") or {}).get("models") or [])}
    supply = (_j("supply_need.json", {}) or {}).get("clusters") or {}
    camps = M._campaigns()
    net_row = next((r for r in back.get("rows") or [] if r.get("stage") == "net"), {})
    try:
        import model_team as MT
        held = MT.held()
    except Exception:  # noqa: BLE001
        held = []
    cm = (_j("stacked_net.json", {}) or {}).get("coverage_month") or {}
    month_by = cm.get("by_account") if isinstance(cm.get("by_account"), dict) else None   # None = not read yet (next money run)
    out = []
    for mid, m in d["models"].items():
        first = M._is_first(m)
        accs = [a for a in M.accounts(d) if a.get("model") == mid]
        off = offers.get(mid) or {}
        arows = off.get("accounts") or []
        tests = [c for c in camps if M.of_test(str(c.get("id")), d) == mid and not c.get("end")]
        tids = {str(c.get("id")) for c in camps if M.of_test(str(c.get("id")), d) == mid}
        clusters = []
        for cid, v in sorted(supply.items()):
            if v.get("kind") not in ("production", "in_test") or not (set(map(str, v.get("tests") or [])) & tids):
                continue
            wk = float(v.get("weeks_left") or 0)
            miss = math.ceil((SUPPLY_WEEKS - wk) * float(v.get("need_week") or 0)) if wk < SUPPLY_WEEKS else 0
            clusters.append({"id": cid, "name": v.get("name"), "kind": v.get("kind"), "weeks_left": round(wk, 1), "need_week": v.get("need_week"),
                             "fresh": v.get("fresh"), "short": wk < SUPPLY_WEEKS, "missing": miss})
        su = M.setup(mid, d) if not first else {"ready": True, "can_start": True, "steps": [], "why": ""}
        tasks = []
        name = m.get("name") or mid
        if many and not first:
            todo = [s["label"] for s in su.get("steps") or [] if not s.get("ok")]
            if todo:
                tasks.append({"owner": "Vincent", "bot": None, "stage": f"setup:{mid}", "title": f"{name}: finish her setup",
                              "text": f"{name} is not set up yet. Still open: {', '.join(todo)}. Do it on the Models page.", "done_means": "every setup step on her Models page is ticked"})
            elif m.get("status") not in ("launching", "live"):
                tasks.append({"owner": "Vincent", "bot": None, "stage": f"launch:{mid}", "title": f"{name}: launch her",
                              "text": f"{name} is set up and still a draft. Press Launch on the Models page when you want her work to start.", "done_means": "she is launched (or you decided to wait)"})
            elif not tests:
                win = (offers.get(M.default(d)) or {}).get("winning") or ""
                tasks.append({"owner": "Strategist", "bot": "strategist", "stage": f"tests:{mid}", "today": 1, "title": f"{name}: start her first cluster Tests",
                              "text": f"{name} has no Test yet. Plan her first cluster Tests on her tester account, starting with what already works. {win}".strip(),
                              "done_means": "her first Test exists"})
        if many:
            for c in clusters:
                if c["short"]:
                    tasks.append({"owner": "Strategist", "bot": "strategist", "stage": f"sources:{mid}:{c['id']}", "today": c["missing"] or 1, "have": c["weeks_left"], "need": SUPPLY_WEEKS,
                                  "title": f"{name}: sources for {c['id']}",
                                  "text": f"{name} · {c['id']} has {c['weeks_left']} weeks of sources, {SUPPLY_WEEKS:g} needed. Today: get {c['missing']} more usable sources for {c['id']} to the Analyst.",
                                  "done_means": f"{c['id']} is back to {SUPPLY_WEEKS:g} weeks of sources"})
                    tasks.append({"owner": "Vincent", "bot": None, "stage": f"approve:{mid}:{c['id']}", "title": f"{name}: approve sources for {c['id']}",
                                  "text": f"{name} · {c['id']} is short of sources ({c['weeks_left']} of {SUPPLY_WEEKS:g} weeks). Sourcing page: send good Reels for {c['id']} to the Analyst.",
                                  "done_means": f"you sent Reels for {c['id']} today"})
        out.append({
            "id": mid, "name": name, "status": m.get("status"), "first": first, "team": (m.get("team") or {}).get("executor") or "claude",
            "paid_page": m.get("destination"), "goal_month_usd": m.get("goal_month_usd"),
            "accounts": {"total": len(accs), "tester": sum(1 for a in accs if a.get("role") == "tester"), "money": sum(1 for a in accs if a.get("role") == "money"),
                         "bonus": sum(1 for a in accs if a.get("role") == "bonus")},
            "tests_open": len(tests), "clusters": clusters,
            "numbers": {"reels_30d": _sum(arows, "reels"), "views_30d": _sum(arows, "views"), "link_visits_30d": _sum(arows, "link_visits"),
                        "link_taps_30d": _sum(arows, "link_taps"), "net_all_time": _sum(arows, "net_all_time")},
            "numbers_read": bool(arows), "verdict": ((off.get("verdict") or {}).get("text")), "setup_ready": bool(su.get("ready")), "can_start": bool(su.get("can_start")),
            "team_on": bool((m.get("team") or {}).get("on")),
            "month_net": _model_month_net(cm, mid, lambda k: M.of_account(k, d)),
            "cluster_results": [{k: c.get(k) for k in ("id", "label", "reach", "usr", "pvr", "attention_pass", "passed_stage_a", "production")} for c in off.get("clusters") or []],
            "why_not": su.get("why") or "", "team_waiting": sum(1 for h in held if h.get("model") == mid), "tasks": tasks})
    tot = {k: _sum([m["numbers"] for m in out], k) for k in ("reels_30d", "views_30d", "link_visits_30d", "link_taps_30d", "net_all_time")}
    ids = sorted({c["id"] for m in out for c in m["cluster_results"]}, key=lambda x: (len(x), x))
    compare = [{"cluster": cid, "label": next((c.get("label") for m in out for c in m["cluster_results"] if c["id"] == cid), ""),
                "by_model": {m["id"]: next((c for c in m["cluster_results"] if c["id"] == cid), None) for m in out}} for cid in ids] if many else []
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "many": many, "models": out, "compare": compare,
            "all": {"numbers": tot, "accounts": sum(m["accounts"]["total"] for m in out), "tests_open": sum(m["tests_open"] for m in out),
                    "month_net": net_row.get("have"), "month_net_need": net_row.get("need"),
                    "month_net_unassigned": None if month_by is None else (
                        round(sum(month_by.values()) - sum((cm.get("by_model") or {}).values()), 2) if isinstance(cm.get("by_model"), dict)
                        else round(sum(v for k, v in month_by.items() if not M.of_account(k, d)), 2)),
                    "month_net_note": ("Each model's NET this month = all money on her Stacked page: her accounts + the Telegram seller and channel rows. "
                                       "Money with no buyer id is in the total only."
                                       if month_by is not None else "NET per model shows after the next money read.") if many else ""},
            "numbers_at": (back.get("offers") or {}).get("at")}


def _model_month_net(cm: dict, mid: str, of_account) -> float | None:
    """Dec 2 (PC Claude under Vincent's delegation): her NET this month = all money on HER Stacked page (stacked_net coverage_month
    by_model: her accounts + the Telegram seller and channel rows of her page). An older read without by_model: her accounts only.
    None = not read yet."""
    cm = cm if isinstance(cm, dict) else {}
    if isinstance(cm.get("by_model"), dict):
        return round(float(cm["by_model"].get(mid) or 0), 2)
    by = cm.get("by_account") if isinstance(cm.get("by_account"), dict) else None
    if by is None:
        return None
    return round(sum(v for k, v in by.items() if of_account(k) == mid), 2)


def rows(board: dict) -> list[dict]:
    """Back-plan rows for the per-model work (2+ models only): same shape as core/back_plan.rows."""
    out = []
    for m in board.get("models") or []:
        for t in m.get("tasks") or []:
            have, need = t.get("have"), t.get("need")
            out.append({"stage": t["stage"], "label": t["title"], "have": have, "need": need, "gap": (need - have) if have is not None and need is not None else None,
                        "today": t.get("today"), "unit": "weeks" if t["stage"].startswith("sources:") else "", "owner": t["owner"], "bot": t.get("bot"),
                        "status": "behind", "text": t["text"], "model": m["id"]})
    return out


def summary(board: dict | None = None, money: bool = True) -> dict | None:
    """[part 11] One short row per model plus the total, for the pages that stay one business view (the Week page and the
    Morning Report). None with one model, so those pages are unchanged. money=False leaves every money number out (the
    COO report has no money). A number that was not read stays None: never 0, never another model's."""
    b = board if board is not None else build()
    if not b.get("many"):
        return None
    rows = []
    for m in b.get("models") or []:
        n = m.get("numbers") or {}
        net, goal = m.get("month_net"), m.get("goal_month_usd")
        t = (m.get("tasks") or [None])[0]
        r = {"id": m["id"], "name": m["name"], "status": m.get("status"), "team": m.get("team"), "accounts": (m.get("accounts") or {}).get("total"),
             "tests_open": m.get("tests_open"), "views_30d": n.get("views_30d"), "link_visits_30d": n.get("link_visits_30d"),
             "short_clusters": [c["id"] for c in m.get("clusters") or [] if c.get("short")], "tasks": len(m.get("tasks") or []),
             "next": {"owner": t.get("owner"), "text": t.get("text")} if t else None,
             "note": (m.get("verdict") or "") if m.get("can_start") else (m.get("why_not") or "Not started.")}
        if money:
            r.update({"month_net": net, "goal_month_usd": goal,
                      "goal_pct": round(100.0 * net / goal) if isinstance(net, (int, float)) and goal else None})
        rows.append(r)
    al = b.get("all") or {}
    tot = {"accounts": al.get("accounts"), "tests_open": al.get("tests_open"), "views_30d": (al.get("numbers") or {}).get("views_30d"),
           "link_visits_30d": (al.get("numbers") or {}).get("link_visits_30d")}
    if money:
        tot.update({"month_net": al.get("month_net"), "month_net_need": al.get("month_net_need")})
    return {"at": b.get("at"), "money": bool(money), "models": rows, "all": tot, "note": (al.get("month_net_note") or "") if money else ""}


def tasks_for(person: str) -> list[dict]:
    """A person's per-model blocks for today (2+ models only; one model = [] so today's plan is unchanged)."""
    try:
        b = build()
    except Exception:  # noqa: BLE001
        return []
    if not b.get("many"):
        return []
    return [dict(t, model=m["id"]) for m in b["models"] for t in m["tasks"] if t.get("owner") == person]


if __name__ == "__main__":
    import sys
    sys.path[:0] = [str(ROOT / "core")]
    print(json.dumps(build(), indent=1)[:4000])
