"""storycar-1203 carousels part 2 + 3: the reach lane (Vincent Dec 3 2026).

"Reach comes second: 2-3 extra carousels a week, in their own pipeline that tests carousel verticals (selfie dump etc.)". Grid carousels
are judged by link taps (persona gate 3: link taps per profile visit, 30% on 200+ visits; core/persona_reads profile half, the grid
record's judged_by). Reach-lane carousels are judged by REACH only, read at 7 days:

  win       7-day reach >= WIN_X x the median 7-day reach of the account's earlier carousels (the carousel method's attention bar, 1.5x;
            core/carousel_flow RULES attention_x); the account's first carousels have nothing to compare with = "no baseline"
  not yet   younger than 7 days, or no reach read = "not measured" (missing stays missing, never 0)

weekly_plan(): per account PER_WEEK slots (2; 3 once any vertical has a win). Winners first: a vertical with wins gets a slot each week
(the more wins the earlier); the rest rotate through the untested / least-tested verticals so each vertical gets read. Never more than
MAX_PER_WEEK. A vertical tested LOSE_AFTER times with no win drops out (no more slots).
State: state/carousel_reach_lane.json {"weeks": {week: {account: [slots]}}, "config": {...}} (this module only). Built, not switched
on: making from this plan waits for R-LAUNCH-HOLD and config.on (default false). Nothing here posts, makes a job or wakes a bot.

    python -m core.carousel_reach_lane plan [--write]      this week's reach-lane plan per account (dry unless --write)
    python -m core.carousel_reach_lane results              per account x vertical: tests, wins, verdicts
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CRL_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_reach_lane.json"
PER_WEEK = 2            # Vincent: "2-3 extra carousels a week"
MAX_PER_WEEK = 3
READ_DAYS = 7
WIN_X = 1.5             # the carousel method's attention bar (core/carousel_flow RULES attention_x)
LOSE_AFTER = 3          # GUESS: a vertical read 3 times with no win drops out of the reach lane
LANE = "reach"


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def week_of(now: datetime) -> str:
    y, w, _ = now.astimezone(timezone.utc).isocalendar()
    return f"{y}-W{w:02d}"


def verdict(post: dict, baseline: list, now: datetime) -> dict:
    """One reach-lane carousel's 7-day read -> {verdict: win | lose | no baseline | not measured, reach, x}."""
    at = _ts(post.get("posted_at"))
    reach = post.get("reach_7d")
    if at is None or (now - at) < timedelta(days=READ_DAYS) or reach is None:
        return {"verdict": "not measured", "reach": reach, "x": None, "why": "under 7 days or no 7-day reach read"}
    base = [float(b) for b in baseline if b is not None]
    if not base:
        return {"verdict": "no baseline", "reach": reach, "x": None, "why": "the account's first carousels: nothing to compare with"}
    med = statistics.median(base)
    x = round(float(reach) / med, 2) if med else None
    return {"verdict": "win" if x is not None and x >= WIN_X else "lose", "reach": reach, "x": x, "baseline_median": med}


def results(posts: list, now: datetime | None = None) -> dict:
    """{account: {vertical: {tests, wins, losses, open, verdicts: [...]}}}. posts = [{code, account, lane, vertical, posted_at,
    reach_7d}]; the baseline of a post = the 7-day reach of the account's carousels posted before it (any lane)."""
    now = now or datetime.now(timezone.utc)
    out = {}
    by_acc = {}
    for p in posts:
        by_acc.setdefault(p.get("account"), []).append(p)
    for acc, ps in by_acc.items():
        ps = sorted(ps, key=lambda p: str(p.get("posted_at") or ""))
        for i, p in enumerate(ps):
            if p.get("lane") != LANE:
                continue
            base = [q.get("reach_7d") for q in ps[:i] if q.get("reach_7d") is not None]
            v = verdict(p, base, now)
            row = out.setdefault(acc, {}).setdefault(p.get("vertical"), {"tests": 0, "wins": 0, "losses": 0, "open": 0, "verdicts": []})
            row["tests"] += 1
            row["wins"] += v["verdict"] == "win"
            row["losses"] += v["verdict"] == "lose"
            row["open"] += v["verdict"] in ("not measured", "no baseline")
            row["verdicts"].append({"code": p.get("code"), **v})
    return out


def weekly_plan(accounts: list, verticals: list, res: dict, now: datetime | None = None) -> dict:
    """{account: [{n, vertical, why}]} for this week. verticals = [{id, name}] in the market's order."""
    now = now or datetime.now(timezone.utc)
    out = {}
    for acc in accounts:
        r = res.get(acc) or {}
        winners = sorted((v for v in verticals if (r.get(v["id"]) or {}).get("wins")),
                         key=lambda v: -int(r[v["id"]]["wins"]))
        dead = {v["id"] for v in verticals if (r.get(v["id"]) or {}).get("losses", 0) >= LOSE_AFTER and not (r.get(v["id"]) or {}).get("wins")}
        n = min(MAX_PER_WEEK, PER_WEEK + (1 if winners else 0))
        slots, used = [], set()
        for v in winners:
            if len(slots) >= n:
                break
            slots.append({"vertical": v["id"], "name": v.get("name"), "why": f"winner: {r[v['id']]['wins']} reach win(s) at {WIN_X}x+"})
            used.add(v["id"])
        rest = [v for v in verticals if v["id"] not in used and v["id"] not in dead]
        rest.sort(key=lambda v: ((r.get(v["id"]) or {}).get("tests", 0), verticals.index(v)))
        for v in rest:
            if len(slots) >= n:
                break
            t = (r.get(v["id"]) or {}).get("tests", 0)
            slots.append({"vertical": v["id"], "name": v.get("name"), "why": "test: never read yet" if not t else f"test: read {t} time(s), no win yet"})
        out[acc] = [{"n": i + 1, **s} for i, s in enumerate(slots)]
    return {"week": week_of(now), "per_week": PER_WEEK, "max": MAX_PER_WEEK, "judged_by": f"7-day reach vs the account median, win at {WIN_X}x",
            "accounts": out, "dropped": sorted({v for a in accounts for v in [x["id"] for x in verticals]
                                                if (res.get(a, {}).get(v) or {}).get("losses", 0) >= LOSE_AFTER and not (res.get(a, {}).get(v) or {}).get("wins")})}


# ------------------------------------------------------------------ live reads (read only)
def gather() -> dict:
    import carousel_flow as CF
    accounts = [a.get("profile_id") or a.get("id") for a in CF.eligible_accounts()] if hasattr(CF, "eligible_accounts") else []
    try:
        cl = json.loads((ROOT / "state" / "carousel_clusters.json").read_text(encoding="utf-8"))
        cl = cl.get("clusters") or cl
    except (OSError, ValueError):
        cl = {}
    verticals = [{"id": k, "name": v.get("name")} for k, v in cl.items() if isinstance(v, dict) and v.get("status") in ("confirmed", "proposed")]
    posts = []
    try:
        d = json.loads((ROOT / "state" / "carousel_posts.json").read_text(encoding="utf-8"))
        rows = d.get("posts") or {}
        for p in (rows.values() if isinstance(rows, dict) else rows):
            posts.append({"code": p.get("code") or p.get("id"), "account": p.get("account"), "lane": p.get("lane"),
                          "vertical": p.get("cluster") or p.get("vertical"), "posted_at": p.get("posted_at"),
                          "reach_7d": (p.get("read_7d") or {}).get("reach") if isinstance(p.get("read_7d"), dict) else None})
    except (OSError, ValueError):
        pass
    return {"accounts": [a for a in accounts if a], "verticals": verticals, "posts": posts}


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".carousel_reach_lane.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="carousel_reach_lane")
    ap.add_argument("cmd", choices=["plan", "results"])
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    g = gather()
    res = results(g["posts"])
    if a.cmd == "results":
        print(json.dumps(res, indent=1))
        return 0
    p = weekly_plan(g["accounts"], g["verticals"], res)
    if a.write:
        try:
            d = json.loads(STORE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {"config": {"on": False}, "weeks": {}}
        d.setdefault("weeks", {})[p["week"]] = p
        _save(d)
    print(json.dumps(p, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
