"""Production runway (owner 2026-10-21: "I don't know how many runways I have for production"). How many days of Reels are
ready to post, against what the accounts and the open tests need.

  ready         finished RVs (output attached, QA passed) not posted yet: on a test, or prepared inventory (no test)
  in_production Reels inside active Reels Factory jobs (queued / running / waiting for a gate)
  daily_need    each posting account's Normal Reels a day (its cadence: healthy 3, repair 2; Today -> account cadence)
  test_need     posts the open Qualification / Stage A tests still need (6 each, minus what is posted)
  runway_days   ready / daily_need
Read only; cached two minutes."""
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT / "core"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
ACTIVE_JOBS = ("queued", "claimed", "running", "waiting", "paused")
_CACHE = {"at": 0.0, "data": None}


def _cards() -> list[dict]:
    try:
        return json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except (OSError, ValueError):
        return []


def _cluster(card: dict) -> str:
    sc = card.get("strategy_cluster")
    return str((sc.get("id") or sc.get("label")) if isinstance(sc, dict) else (sc or "no cluster"))


def _jobs() -> dict:
    out = {"reels": 0, "jobs": 0, "by_state": {}, "error": None}
    try:
        con = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=3)
        for state, payload, lease in con.execute("select state, payload, lease_until from jobs where archived_at is null"):
            if state not in ACTIVE_JOBS:
                continue
            if state in ("running", "claimed") and lease and float(lease) < time.time() - 3600:
                continue                      # a stale lease from a paused worker is not real work
            cards = (json.loads(payload or "{}") or {}).get("reel_cards") or []
            out["jobs"] += 1
            out["reels"] += len(cards) or 1
            out["by_state"][state] = out["by_state"].get(state, 0) + 1
        con.close()
    except Exception as exc:
        out["error"] = str(exc)[:160]
    return out


def _cadence() -> tuple[int, list[dict]]:
    try:
        import goals as G
        rows = G._accounts()
    except Exception:
        return 0, []
    total, per = 0, []
    for a in rows or []:
        if not a.get("enabled"):
            continue
        n = int(((a.get("values") or {}).get("normal_reels")) if (a.get("values") or {}).get("normal_reels") is not None
                else (2 if a.get("mode") == "repair" else 3))
        total += n
        per.append({"id": a.get("id"), "label": a.get("label") or a.get("handle") or a.get("id"), "per_day": n})
    return total, per


def _tests() -> tuple[int, list[dict]]:
    try:
        import state as S
        import funnels as F
        camps = S.get_campaigns()
        live = {p.get("id") for p in F.profiles()}          # active, non-bonus accounts
    except Exception:
        return 0, []
    need, rows = 0, []
    for c in camps:
        if c.get("archived") or c.get("failed") or c.get("active") is False or c.get("ofm_stage") not in ("account_qualification", "stage_a")                 or c.get("profile_id") not in live:
            continue
        posted = sum(1 for r in ((c.get("qualification_read") or {}).get("rows") or []) if r.get("published_at"))
        left = max(0, 6 - posted)
        if left:
            need += left
            rows.append({"test_id": c.get("id"), "stage": c.get("ofm_stage"), "posted": posted, "left": left})
    return need, rows


def view(max_age: float = 120) -> dict:
    if _CACHE["data"] and time.time() - _CACHE["at"] < max_age:
        return _CACHE["data"]
    ready, by_cluster = [], {}
    for c in _cards():
        tests = [a.get("test_id") for a in (c.get("workspace") or {}).get("test_assignments") or [] if isinstance(a, dict)]
        for v in c.get("variants") or []:
            if v.get("output") and v.get("qa_status") == "passed" and not v.get("published_url"):
                row = {"ec_id": c.get("id"), "rv_id": v.get("id"), "cluster": _cluster(c), "tests": tests}
                ready.append(row)
                b = by_cluster.setdefault(row["cluster"], {"cluster": row["cluster"], "on_tests": 0, "prepared": 0})
                b["on_tests" if tests else "prepared"] += 1
    daily_need, accounts = _cadence()
    test_need, tests = _tests()
    jobs = _jobs()
    n = len(ready)
    data = {"ready": n, "ready_on_tests": sum(1 for r in ready if r["tests"]), "ready_prepared": sum(1 for r in ready if not r["tests"]),
            "by_cluster": sorted(by_cluster.values(), key=lambda b: -(b["on_tests"] + b["prepared"])),
            "in_production": jobs, "daily_need": daily_need, "posting_accounts": accounts,
            "test_need": test_need, "tests": tests,
            "runway_days": round(n / daily_need, 1) if daily_need else None,
            "runway_with_production_days": round((n + jobs["reels"]) / daily_need, 1) if daily_need else None,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _CACHE.update(at=time.time(), data=data)
    return data


if __name__ == "__main__":
    print(json.dumps(view(0), indent=1)[:3000])
