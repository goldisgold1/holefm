"""Goals and page numbers per model (goal-models-1111, PC Claude 2026-11-11).

Vincent: "upgrade the goal so COS can set goals for different model ... the reel posted and shit show which account as well,
these unified is confusing, month OKRs need to show model as well".

ONE rule: a model's number is the number of HER accounts. A goal for a model is stored as an account goal whose account is
"model:<id>" (plus "model": "<id>"), so every reader that already skips account goals when it looks for the business goal
skips a model's goal too: a model's goal can never be taken for the business goal.

What can be split today (MEASURED per account by goals.py): Reels, Stories, carousels, views, profile visits, link clicks.
Levels (accounts qualified / with a role / in Production) are counted from her accounts. NET of the current month is the NET
traced to her accounts (core/model_kpis, stored hourly); a past whole ICT month is the NET credited to her accounts that month
(state/stacked_net.json by_month, the same rule unit_money uses; money2-1202 C-MN06). Anything else has no per-account record: with ONE launched model the
business number is hers; with two or more it says "not split by model yet", never a guess.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PREFIX = "model:"
SN_PATH = Path(__file__).resolve().parent.parent / "state" / "stacked_net.json"   # money2-1202 C-MN06: past months per model
ICT = ZoneInfo("Asia/Bangkok")
SUMS = ("normal_reels", "trial_reels", "stories", "carousels", "views", "profile_visits", "link_clicks")
LEVELS = {"accounts_qualified": 3, "accounts_roles": 4, "accounts_producing": 5}
_MEMO: dict = {}
STUB = None
TTL = 60.0


def models(fresh: bool = False, _load=None) -> list:
    """Every model with her accounts. launched = the first model, or status live / launching."""
    if STUB is not None:   # a test's stand-in models
        return STUB
    hit = _MEMO.get("m")
    if hit and not fresh and _load is None and time.time() - hit[0] < TTL:
        return hit[1]
    if _load is not None:
        out = _load()
    else:
        import models as M
        try:
            from model_kpis import LAUNCHED
        except Exception:  # noqa: BLE001
            LAUNCHED = ("live", "launching")
        d = M.load()
        accs: dict = {}
        for a in M.accounts(d):
            accs.setdefault(a.get("model"), []).append({"id": str(a.get("profile_id") or a.get("id")), "handle": a.get("handle")})
        out = [{"id": mid, "name": m.get("name") or mid, "launched": bool(M._is_first(m) or m.get("status") in LAUNCHED),
                "accounts": accs.get(mid, [])} for mid, m in d["models"].items()]
        _MEMO["m"] = (time.time(), out)
    return out


def many(ms: list | None = None) -> bool:
    return len(ms if ms is not None else models()) >= 2


def parse(account) -> str | None:
    """'model:M2' -> 'M2'; anything else -> None."""
    a = str(account or "")
    return a[len(PREFIX):] if a.startswith(PREFIX) and len(a) > len(PREFIX) else None


def check(arg, ms: list | None = None) -> str:
    """A model id or name as typed -> her id. Unknown = refused (never a goal for nobody)."""
    ms = ms if ms is not None else models(fresh=True)
    t = str(arg or "").strip()
    t = t[len(PREFIX):] if t.startswith(PREFIX) else t
    for m in ms:
        if t and (t == m["id"] or t.lower() == str(m["name"]).lower()):
            return m["id"]
    raise ValueError(f"unknown model '{t}': use one of " + ", ".join(f"{m['id']} ({m['name']})" for m in ms))


def options(ms: list | None = None) -> list:
    """Rows for the goal form's account picker."""
    ms = ms if ms is not None else models()
    if not many(ms):
        return []
    return [{"id": PREFIX + m["id"], "label": f"Model: {m['name']} (all her accounts)", "model": m["id"]} for m in ms]


def name_of(model_id, ms: list | None = None) -> str | None:
    return next((m["name"] for m in (ms if ms is not None else models()) if m["id"] == model_id), None)


def _tests(model_id: str, s, e) -> dict:
    """Her Tests: the same count as goals._test_actuals (clusters whose Stage A Test started, calls and Failed marks),
    for the Tests that are hers (core/models.of_test). A Test of nobody counts for nobody."""
    import goals as G
    import models as M
    import state as S
    d = M.load()
    clusters, decided = set(), 0
    for c in S.get_campaigns():
        if c.get("evidence_domain") not in (None, "reel") or M.of_test(str(c.get("id")), d) != model_id:
            continue
        if c.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair") and G._in(c.get("created"), s, e):
            sc = c.get("strategy_cluster") or {}
            clusters.add(str(sc.get("label") or sc.get("id") or c.get("id")) if isinstance(sc, dict) else str(sc))
        dec = ((c.get("qualification_read") or {}).get("decision") or {}).get("at")
        failed = (c.get("failed") or {}).get("at")
        decided += int(G._in(dec, s, e)) + int(G._in(failed, s, e) and not G._in(dec, s, e))
    return {"clusters_tested": len(clusters), "tests_decided": decided}


def _created(model_id: str, s, e) -> int:
    """Her accounts created in the period (archived ones too, as the business count does)."""
    import funnels as F
    import goals as G
    import models as M
    d = M.load()
    return sum(1 for p in F.profiles(include_archived=True) if G._in(p.get("created"), s, e) and M.of_account(p.get("id"), d) == model_id)


def _fans(ctx, mid: str, s, e, ids: list):
    """New subscribers / first buyers of her accounts, when the Stacked fan read is the source (it keeps days per account).
    None = this source has no per-account record."""
    if (ctx.plan.get("metric_source") or {}).get(mid) != "stacked":
        return None
    import stacked_fans as SF
    tot, note, seen = 0.0, None, False
    for i in ids:
        v, note = SF.between(mid, s, e, i)
        if v is None:
            return None, note
        tot, seen = tot + float(v), True
    return (int(tot) if seen else None), note


def _past_month_net(s, e, now, ids: list, model_id: str | None = None):
    """money2-1202 C-MN06: (NET, note) for one WHOLE past ICT calendar month = NET credited to her accounts that month
    (stacked_net by_month by_account; R-NET calendar month). A month the read covers with no sale = 0; never read = None."""
    try:
        sl, el = s.astimezone(ICT), e.astimezone(ICT)
    except (AttributeError, ValueError):
        return None, "NET per model is read for whole ICT months only"
    nxt = (sl.replace(day=28) + timedelta(days=4)).replace(day=1)
    if not (sl.day == 1 and sl.hour == 0 and sl.minute == 0 and el.replace(tzinfo=None) == nxt.replace(tzinfo=None) and e <= now):
        return None, "NET per model is read for whole ICT months only"
    month = sl.strftime("%Y-%m")
    try:
        sn = json.loads(SN_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "money read (stacked_net.json) not read"
    bm = (sn or {}).get("by_month") if isinstance(sn, dict) else None
    blk = (bm or {}).get(month) if isinstance(bm, dict) else None
    if not isinstance(blk, dict):
        at = str((sn or {}).get("at") or "")[:7] if isinstance(sn, dict) else ""
        if at and at >= month and isinstance(bm, dict) and any(k <= month for k in bm):
            return 0.0, f"no sale credited to her accounts in {month}"
        return None, f"money read has not reached {month} (not read)"
    if model_id and isinstance(blk.get("by_model"), dict):   # Dec 2: all money on her Stacked page (accounts + seller + channel rows)
        return (round(float(blk["by_model"].get(model_id) or 0), 2),
                f"NET on her Stacked page in {month}: her accounts + the Telegram seller and channel rows")
    by = blk.get("by_account") or {}
    have = {str(i) for i in ids}
    return round(sum(float(v or 0) for k, v in by.items() if str(k) in have), 2), f"NET credited to her accounts in {month} (Stacked)"


def value(ctx, mid: str, s, e, model_id: str, ms: list | None = None):
    """(value, note) of one metric for one model. None = not measured, with the reason."""
    ms = ms if ms is not None else models()
    m = next((x for x in ms if x["id"] == model_id), None)
    if m is None:
        return None, f"unknown model {model_id}"
    if not m["launched"]:
        return None, "not launched"
    ids = [a["id"] for a in m["accounts"]]
    if not ids:
        return None, "no accounts yet"
    now = ctx.now
    if s > now:
        return None, "not started"
    if mid in LEVELS:
        if not (s <= now < e):
            return None, "a level is only measured now"
        prog = ctx.progress() if hasattr(ctx, "progress") else []
        if prog is None:
            return None, "not measured"
        have = set(ids)
        return sum(1 for r in prog if str(r.get("id")) in have and (r.get("macro") or 0) >= LEVELS[mid]), None
    if mid in SUMS:
        r = ctx.period(s, e)
        if r is None:
            return None, "measuring"
        vals = [(r.get("by_account") or {}).get(i, {}).get(mid) for i in ids]
        vals = [v for v in vals if v is not None]
        return (sum(vals), None) if vals else (None, "not measured")
    if mid == "net":
        whole_now = s.day == 1 and s.hour == 0 and s <= now < e and (e - s).days <= 31
        if not whole_now:
            return _past_month_net(s, e, now, ids, model_id)
        v = ctx.model_net(model_id) if hasattr(ctx, "model_net") else None
        return (v, "NET traced to her accounts") if v is not None else (None, "not read yet")
    # goal-models-1111 part 2: the numbers that live on a Test or an account record, counted for her Tests / her accounts
    try:
        if mid in ("tests_decided", "clusters_tested"):
            return _tests(model_id, s, e)[mid], None
        if mid == "accounts_created":
            return _created(model_id, s, e), None
        if mid in ("subs", "first_buyers"):
            got = _fans(ctx, mid, s, e, ids)
            if got is not None:
                return got
    except Exception as exc:  # noqa: BLE001  a failed read is "not measured", never a number
        return None, f"not measured ({type(exc).__name__})"
    if sum(1 for x in ms if x["launched"]) == 1:   # everything the business did, she did
        return ctx.value(mid, s, e)
    return None, "not split by model yet"


def split(ctx, metric: str, s, e, plan: dict | None = None, period: dict | None = None, ms: list | None = None) -> list | None:
    """One row per model for a business number. None with one model (the page stays as it is)."""
    ms = ms if ms is not None else models()
    if not many(ms) or not metric:
        return None
    goals = [g for g in (plan or {}).get("goals") or [] if g.get("state") == "active" and g.get("metric") == metric and g.get("model")]
    out = []
    for m in ms:
        row = {"id": m["id"], "name": m["name"], "launched": m["launched"], "actual": None, "why": None}
        if not m["launched"]:
            row["why"] = "not launched"
        else:
            try:
                row["actual"], row["why"] = ctx.value(metric, s, e, PREFIX + m["id"])
            except Exception as exc:  # noqa: BLE001  one model's read failing never hides the box
                row["why"] = str(exc)[:80]
        g = next((x for x in goals if x["model"] == m["id"] and period is not None and x.get("period") == period), None)
        if g is not None:
            row["target"], row["goal"] = g.get("target"), g["id"]
        out.append(row)
    return out


def group(counts: dict, total=None, ms: list | None = None, handles: dict | None = None) -> list | None:
    """Conquer tiles: {account id: n} -> one row per model with her accounts. None with one model, and None when the rows
    do not add up to the number on the tile (a split that disagrees with its total is worse than no split)."""
    ms = ms if ms is not None else models()
    if not many(ms):
        return None
    out, seen = [], 0
    for m in ms:
        accs = []
        for a in m["accounts"]:
            n = counts.get(a["id"])
            if n:
                h = (handles or {}).get(a["id"]) or a.get("handle") or a["id"]
                accs.append({"account": h if str(h).startswith("@") or " " in str(h) else "@" + str(h), "ref": a["id"], "value": n})
                seen += n
        accs.sort(key=lambda r: -r["value"])
        out.append({"id": m["id"], "name": m["name"], "launched": m["launched"], "value": sum(r["value"] for r in accs) if m["launched"] else None,
                    "accounts": accs})
    if total is not None and seen != total:
        return None
    return out
