"""One-variable funnel tests with automatic rollback (owner 2026-10-25, Autopilot-mode rule R12).

In Autopilot mode the Growth bot may run ONE funnel test at a time: one change on one link page (a link's title or
destination, e.g. a new Stacked link, the bio, the name or the handle) through marketing_funnel_test_start. The page is
snapshotted before the change. After the test window (72 h by default) the hourly autopilot compares the page's click rate
(clicks / visits, bridge stats, UTC days) over the same number of full days before and after the change:
  better or equal        -> kept
  worse                  -> the snapshot is put back (only the fields the test changed, and only if nobody edited them since)
  too little traffic     -> kept, marked inconclusive, and handed to the Growth bot
Nothing here posts, messages a fan or touches an account login. State: state/funnel_tests.json."""
from __future__ import annotations

import copy
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "funnel_tests.json"
FIELDS = ("name", "handle", "bio", "links")
MIN_VISITS = 20   # per side; fewer and the read is inconclusive


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"tests": []}


def _save(d: dict) -> None:
    tmp = FILE.with_name("funnel_tests.json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def running() -> list[dict]:
    return [t for t in _load()["tests"] if t.get("status") == "running"]


def recent(n: int = 10) -> list[dict]:
    return [{k: t.get(k) for k in ("id", "page_id", "account_id", "change", "hypothesis", "status", "started_at", "ends_at",
                                    "result", "by")} for t in _load()["tests"][-n:]][::-1]


def start(*, test_id: str, page_id: str, account_id: str | None, before: dict, after: dict, hypothesis: str,
          by: str, hours: int = 72) -> dict:
    """Record a funnel test right after its one change was saved (called by the connector tool)."""
    d = _load()
    if any(t.get("status") == "running" for t in d["tests"]):
        raise ValueError("one funnel test at a time: wait for the running one to finish")
    changed = [k for k in FIELDS if before.get(k) != after.get(k)]
    if not changed:
        raise ValueError("the change is empty")
    now = datetime.now(timezone.utc)
    rec = {"id": test_id, "page_id": page_id, "account_id": account_id, "change": changed, "hypothesis": hypothesis[:300],
           "before": {k: copy.deepcopy(before.get(k)) for k in changed}, "after": {k: copy.deepcopy(after.get(k)) for k in changed},
           "hours": int(hours), "started_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "ends_at": (now + timedelta(hours=int(hours))).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "running", "by": by}
    d["tests"] = (d["tests"] + [rec])[-200:]
    _save(d)
    return rec


def _days(start: datetime, n: int, before: bool) -> tuple[str, str]:
    day0 = start.date()
    if before:
        return (day0 - timedelta(days=n)).isoformat(), (day0 - timedelta(days=1)).isoformat()
    return (day0 + timedelta(days=1)).isoformat(), (day0 + timedelta(days=n)).isoformat()


def compare(t: dict, stats=None) -> dict:
    """Click rate over full UTC days before vs after the change (the change day itself is left out)."""
    import bridge_admin as BA
    stats = stats or BA.account_stats
    st = datetime.fromisoformat(t["started_at"].replace("Z", "+00:00"))
    n = max(1, round(t.get("hours", 72) / 24))
    b, a = stats(t["account_id"], *_days(st, n, True)), stats(t["account_id"], *_days(st, n, False))
    if not b or not a:
        return {"verdict": "unknown", "why": "no bridge stats for this account"}
    rate = lambda s: (s["clicks"] / s["visits"]) if s.get("visits") else None
    out = {"before": {k: b.get(k) for k in ("visits", "clicks")}, "after": {k: a.get(k) for k in ("visits", "clicks")}}
    if (b.get("visits") or 0) < MIN_VISITS or (a.get("visits") or 0) < MIN_VISITS:
        return {**out, "verdict": "inconclusive", "why": f"fewer than {MIN_VISITS} visits on one side"}
    rb, ra = rate(b), rate(a)
    out.update(before_rate=round(rb * 100, 1), after_rate=round(ra * 100, 1))
    return {**out, "verdict": "worse" if ra < rb else "kept", "why": f"click rate {out['before_rate']}% -> {out['after_rate']}%"}


def rollback(t: dict) -> str:
    """Put the snapshot back on the live page (only the changed fields, only if they still hold the test's values)."""
    import bridge_admin as BA
    code, cfg = BA.get_config()
    if code != 200:
        raise RuntimeError("the link-page bridge did not return its configuration")
    page = next((p for p in cfg.get("pages") or [] if p.get("id") == t["page_id"]), None)
    if not page:
        raise RuntimeError(f"link page {t['page_id']} no longer exists")
    moved = [k for k in t["change"] if page.get(k) != t["after"].get(k)]
    if moved:
        raise RuntimeError("someone edited " + ", ".join(moved) + " after the test started; not rolled back")
    for k in t["change"]:
        page[k] = copy.deepcopy(t["before"][k])
    code, out = BA.save_config(cfg)
    if code != 200:
        raise RuntimeError("the bridge refused the rollback: " + json.dumps(out)[:200])
    return "rolled back " + ", ".join(t["change"])


def evaluate(live: bool, now: datetime | None = None, stats=None) -> list[dict]:
    """Hourly (autopilot): finish every test past its window. Returns what happened (or, not live, what would)."""
    now = now or datetime.now(timezone.utc)
    d = _load()
    out = []
    for t in d["tests"]:
        if t.get("status") != "running" or datetime.fromisoformat(t["ends_at"].replace("Z", "+00:00")) > now:
            continue
        r = compare(t, stats)
        if r["verdict"] == "unknown":
            continue
        if r["verdict"] == "worse":
            if not live:
                out.append({**t, "result": r, "would": "roll back"}); continue
            try:
                r["action"] = rollback(t)
                t["status"] = "rolled_back"
            except Exception as exc:
                r["action"] = "rollback failed: " + str(exc)[:200]
                t["status"] = "rollback_failed"
        else:
            if not live:
                out.append({**t, "result": r, "would": "keep"}); continue
            t["status"] = "kept" if r["verdict"] == "kept" else "inconclusive"
        t.update(result=r, finished_at=_now())
        out.append(t)
    if live and out:
        _save(d)
    return out
