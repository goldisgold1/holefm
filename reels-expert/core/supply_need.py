"""L16 per-cluster source need (PC Claude 2026-11-06; Vincent: "the rest fix all").

From state/source_supply.json (usable = source uses left, in_use = uses on open EC cards):
  fresh       usable - in_use
  need / week a Production cluster 14 (2 Reels a day, rules of record); a cluster in a running Stage A, Qualification or repair
              Test 6; any other cluster 6 once (enough for its next Stage A, shown but never carded)
  weeks_left  fresh / need
Under 2 weeks for a Production or in-test cluster -> ONE card for Elle + Rosie (owner coo) per cluster per ISO week: how many
sources are short for 4 weeks and roughly how many new creator handles that takes (~3 usable sources per creator scrape).
Writes state/supply_need.json (read by the System Tracker 'handles' box). Run: python core/supply_need.py [--dry]
sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"): assigned_handles counts only handles NOT flagged by R-HANDLE-HEALTH
(state/handle_health.json; assigned_all + flagged_handles show the rest), and a supply card for Elle + Rosie still open 24 h after
it was made escalates to ONE card for the COS (owner chief) with a default (R-DEFAULTS), through the same card path.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "supply_need.json"
UTC = timezone.utc
NEED_PRODUCTION = 14
NEED_TEST = 6
NEED_NEXT = 6
CARD_WEEKS = 2.0
TARGET_WEEKS = 4
SOURCES_PER_HANDLE = 3
ESCALATE_H = 24   # sourcing-fix-1107
RULE = (f"Need per week: Production cluster {NEED_PRODUCTION} (2 Reels a day), cluster in a running Test {NEED_TEST}, other clusters "
        f"{NEED_NEXT} once for their next Stage A. fresh = source uses left - uses on open EC cards. Under {CARD_WEEKS:g} weeks for a "
        f"Production or in-test cluster -> one Elle + Rosie card per cluster per week for new creator handles (target {TARGET_WEEKS} weeks).")


def _bank_gate() -> bool:
    """upbank-1125 Task 2.3: with R-BANK-GATE live the "6 once for the next Stage A" need is retired; a cluster outside Production and
    running tests needs 18 usable sources once, to ENTER the bank (core/cluster_bank.GATE); 14 / 6 a week are consumption (unchanged)."""
    try:
        import upstream_switches as US
        return US.on("bank_gate")
    except Exception:  # noqa: BLE001
        return False


def _rule() -> str:
    if not _bank_gate():
        return RULE
    return (f"Need per week: Production cluster {NEED_PRODUCTION} (2 Reels a day), cluster in a running Test {NEED_TEST}. Any other cluster "
            f"needs no weekly supply: it enters the bank at 18 usable sources (R-BANK-GATE). fresh = source uses left - uses on open EC "
            f"cards. Under {CARD_WEEKS:g} weeks for a Production or in-test cluster -> one Elle + Rosie card per cluster per week for new "
            f"creator handles (target {TARGET_WEEKS} weeks).")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".supply_need.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _names() -> dict:
    cfg = _load(STATE / "system_tracker_config.json", {}) or {}
    return {k: (v or {}).get("name", "") for k, v in ((cfg.get("business") or {}).get("clusters") or {}).items()}


def _in_test() -> dict:
    """cluster code -> Test ids of running (in_progress, undecided) Tests, from the tracker's operating-state cache."""
    os_ = _load(STATE / "system_tracker_os.json", {}) or {}
    camps = {c.get("id"): c for c in ((_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []) if isinstance(c, dict)}
    out: dict = {}
    for t in os_.get("tests") or []:
        if not isinstance(t, dict) or t.get("phase") not in ("in_progress", "planned") or t.get("stage") == "production":
            continue
        c = camps.get(t.get("id")) or {}
        if ((c.get("qualification_read") or {}).get("decision") or {}).get("value"):
            continue
        cl = c.get("strategy_cluster")
        cl = cl.get("id") if isinstance(cl, dict) else cl
        if cl:
            out.setdefault(str(cl).upper(), []).append(t.get("id"))
    return out


def _production() -> set:
    """supplyprod-1123: clusters with a live Production Test (campaigns ofm_stage production, not archived or failed). The
    scrape config's "production" flag only means the cluster is scraped, not that it is in Production."""
    out = set()
    for c in ((_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []):
        if not isinstance(c, dict) or c.get("ofm_stage") != "production" or c.get("archived") or c.get("failed"):
            continue
        cl = c.get("strategy_cluster")
        cl = cl.get("id") if isinstance(cl, dict) else cl
        if cl:
            out.add(str(cl).upper())
    return out


def _not_vertical(k: str) -> bool:
    """BIRTHGATE: with the verticals switch on, a cluster that is not on the closed vertical list (outside Production and running
    tests) needs no supply and gets no handle card. Off / unreadable = False (as before)."""
    try:
        import verticals as VT
        return VT.mode() == "verticals" and str(k).upper() not in VT.verticals()
    except Exception:  # noqa: BLE001
        return False


def compute(now: datetime) -> dict:
    ss = _load(STATE / "source_supply.json", {}) or {}
    names, tests, prods = _names(), _in_test(), _production()
    hh = {str(x.get("handle") or "").lower(): x for x in ((_load(STATE / "handle_health.json", {}) or {}).get("flagged") or [])
          if isinstance(x, dict)}   # sourcing-fix-1107: R-HANDLE-HEALTH flags
    rows = {}
    bank = _bank_gate()
    for k, v in sorted((ss.get("clusters") or {}).items()):
        fresh = max(0, int(v.get("usable") or 0) - int(v.get("in_use") or 0))
        kind = "production" if str(k).upper() in prods else "in_test" if k in tests else "candidate"
        if kind == "candidate" and _not_vertical(k):   # BIRTHGATE: a variation / watching pattern asks nobody for handles
            kind = "not_a_vertical"
        need = (NEED_PRODUCTION if kind == "production" else NEED_TEST if kind == "in_test"
                else 0 if (bank or kind == "not_a_vertical") else NEED_NEXT)
        weeks = round(fresh / need, 1) if need else None
        short4 = (max(0, TARGET_WEEKS * need - fresh) if kind != "candidate" else 0 if bank else max(0, NEED_NEXT - fresh))
        hands = [str(x).lower() for x in (v.get("assigned_handles") or [])]
        bad = [x for x in hands if x in hh and k in [str(c).upper() for c in (hh[x].get("clusters") or [k])]]
        rows[k] = {"name": names.get(k, ""), "kind": kind, "fresh": fresh, "need_week": need, "weeks_left": weeks,
                   "low": (weeks is not None and weeks < CARD_WEEKS) if kind != "candidate" else (False if bank else fresh < NEED_NEXT),
                   **({"to_enter_bank": max(0, 18 - fresh)} if bank and kind == "candidate" else {}),
                   "short_for_target": short4, "handles_needed": math.ceil(short4 / SOURCES_PER_HANDLE) if short4 else 0,
                   "assigned_handles": len(hands) - len(bad), "assigned_all": len(hands), "flagged_handles": bad,
                   "similar_handles": len(v.get("similar_handles") or []),
                   "tests": tests.get(k, [])}
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rule": _rule(), "clusters": rows, "source": "state/source_supply.json " + str(ss.get("generated_at") or "")}


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    out = compute(now)
    prev = _load(OUT, {}) or {}
    cards = dict(prev.get("cards") or {})
    wk = now.strftime("%G-W%V")
    for k, r in out["clusters"].items():
        if r["kind"] == "candidate" or not r["low"]:
            continue
        key = f"supply-{k}-{wk}"
        if key in cards or dry:
            continue
        try:
            import auto_verdict as AV
            import re as _re
            # read the board file directly (WP.view rebuilds the operating state, minutes under load); cards themselves still go
            # through the board's own create path below
            wp = _load(STATE / "work_planning.json", {}) or {}
            tasks = wp.get("tasks") or {}
            tasks = tasks if isinstance(tasks, dict) else {t.get("id"): t for t in tasks if isinstance(t, dict)}
            open_same = next((t for t in tasks.values() if isinstance(t, dict) and t.get("status") not in ("done", "cancelled")
                              and "handle" in str(t.get("title") or "").lower()
                              and _re.search(rf"\b{_re.escape(k)}\b", str(t.get("title") or "") + " " + str(t.get("details") or "")[:400])), None)
            if open_same:   # an open handle card for this cluster already exists (e.g. asked by the COS): no second card
                cards[key] = open_same["id"]
                continue
            body = (f"{RULE}\n{k} {r['name']} ({'Production' if r['kind'] == 'production' else 'running Test ' + ', '.join(r['tests'])}): "
                    f"{r['fresh']} fresh source uses left against {r['need_week']} a week = {r['weeks_left']} weeks. Short {r['short_for_target']} "
                    f"for {TARGET_WEEKS} weeks: about {r['handles_needed']} new creator handles in this cluster's style (US, same format), "
                    f"{r['assigned_handles']} healthy handles assigned ({len(r['flagged_handles'])} more flagged by R-HANDLE-HEALTH"
                    f"{': ' + ', '.join(r['flagged_handles']) if r['flagged_handles'] else ''}), {r['similar_handles']} similar found. Rosie: ask Elle for the handles; Elle adds "
                    "them on the Sourcing page (#sourcing -> Creators -> Add, 'Also add as a source' = this cluster; they scrape by "
                    "themselves, fresh sources only), and tick this card when added.")
            res = AV._card("custom", "coo", f"New creator handles for {k}: {r['weeks_left']} weeks of sources left (need ~{r['handles_needed']})",
                           body, "", key, True, links_ok=False)
            cards[key] = (res or {}).get("id")
        except Exception as e:  # noqa: BLE001
            cards[key] = f"error: {type(e).__name__}: {str(e)[:120]}"
    if not dry:   # sourcing-fix-1107: an Elle + Rosie supply card open 24 h+ -> ONE COS card with a default
        try:
            esc = _escalate(out, cards, now)
            if esc:
                out["escalation"] = esc
        except Exception as e:  # noqa: BLE001
            out["escalation"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    out["cards"] = dict(list(cards.items())[-60:])   # card ids per cluster-week (dedupe), last 60 kept
    if not dry:
        _write(out)
    return out


def _escalate(out: dict, cards: dict, now: datetime) -> dict | None:
    """sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-DEFAULTS): Elle + Rosie supply cards still open ESCALATE_H hours
    after they were made go to the COS on ONE card with a default (one card per set of late cards)."""
    import hashlib
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    wp = _load(STATE / "work_planning.json", {}) or {}
    tasks = wp.get("tasks") or {}
    tasks = tasks if isinstance(tasks, dict) else {t.get("id"): t for t in tasks if isinstance(t, dict)}
    late = []
    for key, tid in cards.items():
        if not str(key).startswith("supply-C") or not str(tid or "").startswith("wp_"):
            continue
        t = tasks.get(tid) or {}
        if not t or t.get("status") in ("done", "cancelled"):
            continue
        try:
            made = datetime.fromisoformat(str(t.get("created_at")).replace("Z", "+00:00"))
        except ValueError:
            continue
        age_h = (now - made).total_seconds() / 3600
        if age_h >= ESCALATE_H:
            late.append((str(key).split("-")[1], tid, t, age_h))
    if not late:
        return None
    key = "supply-cos-" + hashlib.sha1("+".join(sorted(x[1] for x in late)).encode()).hexdigest()[:10]
    if key in cards:
        return {"card": cards[key], "late": [x[1] for x in late], "existing": True}
    by = (now.astimezone(ZoneInfo("Asia/Bangkok")).date() + timedelta(days=2)).isoformat()
    lines = []
    for cl, tid, t, age_h in sorted(late):
        r = (out.get("clusters") or {}).get(cl) or {}
        lines.append(f"- {cl}: Elle + Rosie card {tid} ('{str(t.get('title') or '')[:90]}') open {age_h:.0f} h. Now {r.get('fresh')} fresh"
                     f" source uses = {r.get('weeks_left')} weeks; {r.get('assigned_handles')} healthy handles of {r.get('assigned_all')}"
                     f" (flagged: {', '.join(r.get('flagged_handles') or []) or 'none'}); about {r.get('handles_needed')} new handles needed.")
    body = (f"{RULE}\nThese source-handle cards for Elle + Rosie are {ESCALATE_H} h+ overdue:\n" + "\n".join(lines)
            + "\nCOS: get the handles from Elle through Rosie today (Rosie's coo card), or put the clusters on Vincent's Friday handle"
              " cleanup (R-HANDLE-HEALTH). Only Vincent or Elle add creators (R-ADD-SOURCES); the machine never adds them."
            + f"\nDefault: nothing is added; Production keeps using the sources it has (the shortest cluster's Production Reels wait"
              f" once its fresh sources run out) and the flagged handles go to Vincent's Friday handle cleanup by {by}.")
    import auto_verdict as AV
    res = AV._card("custom", "chief", f"Source handles overdue {ESCALATE_H} h+: " + ", ".join(sorted({x[0] for x in late}))
                   + " (Elle + Rosie cards open)", body, "", key, True, links_ok=False)
    cards[key] = (res or {}).get("id")
    return {"card": cards[key], "late": [x[1] for x in late], "by": by}


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False)[:5000])
