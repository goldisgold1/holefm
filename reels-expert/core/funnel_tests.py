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
MIN_VISITS = 20   # legacy floor, replaced by the per-test sample (funnelsample-1112)
DEFAULT_SAMPLE = 300   # TARGET (Vincent 2026-11-12): link visits per side, set before launch; floor 100
MAX_COLLECT_DAYS = 30  # after this the test closes as inconclusive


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
          by: str, hours: int = 72, visits_per_side: int | None = None) -> dict:
    """Record a funnel test right after its one change was saved (called by the connector tool).
    funnelsample-1112: only on a Production account; the sample (link visits per side) is fixed here, before any result."""
    # funnelsample-1112b: the connector saves the page change BEFORE calling this, so refusing here would leave an untracked live
    # change: a test on a non-Production account is recorded (tracked, rollback possible) and judged inconclusive.
    off_prod = account_id not in production_accounts()
    sample = max(100, int(visits_per_side or DEFAULT_SAMPLE))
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
           "ends_at": (now + timedelta(hours=int(hours))).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "running", "by": by,
           "visits_per_side": sample, "judged_on": "buyers per link visit (click rate shown beside it)", "not_production": off_prod}
    why = _fit_lock(account_id, hypothesis)   # fitladder-1123 (R-FIT-LADDER)
    if why:
        rec.update(status="locked", fit_locked=why, finished_at=rec["started_at"])
        try:
            rec["action"] = rollback(rec)
        except Exception as exc:  # noqa: BLE001
            rec["action"] = "rollback failed: " + str(exc)[:200]
    d["tests"] = (d["tests"] + [rec])[-200:]
    _save(d)
    return rec


def _fit_lock(account_id: str | None, hypothesis: str) -> str | None:
    """fitladder-1123: why this funnel test may not run now (R-FIT-LADDER), or None. Bridge-page changes are the plumbing gate:
    open only once the account's model passed Profile fit. A broken-link restore is always allowed (R-CHANGE-GATE a).
    Unreadable ladder = allowed with no lock (a broken instrument never freezes the business)."""
    if str(hypothesis or "").strip().lower().startswith("restore"):
        return None
    try:
        import fit_ladder as FL
        import pmf_ladder as PL
        reg = json.loads((ROOT / "state" / "models.json").read_text(encoding="utf-8"))
        models = reg.get("models") or {}
        first = next((k for k, m in models.items() if m.get("offer_source") == "business_state"), None)
        mid = ((reg.get("accounts") or {}).get(account_id) or {}).get("model") or first
        data, _code = PL.api_get("Vincent")
        fit = next((m.get("fit") for m in data.get("models") or [] if m.get("id") == mid), None)
        if not fit:
            return None
        ok, why = FL.allowed(fit, "plumbing")
        return None if ok else why
    except Exception:  # noqa: BLE001
        return None


def _days(start: datetime, n: int, before: bool) -> tuple[str, str]:
    day0 = start.date()
    if before:
        return (day0 - timedelta(days=n)).isoformat(), (day0 - timedelta(days=1)).isoformat()
    return (day0 + timedelta(days=1)).isoformat(), (day0 + timedelta(days=n)).isoformat()


def compare(t: dict, stats=None, fans=None, now: datetime | None = None) -> dict:
    """funnelsample-1112: buyers per link visit, full UTC days before vs after the change (change day left out). The after side runs
    from the day after the change to yesterday; the before side reaches back until it has the same sample (max 30 days)."""
    import bridge_admin as BA
    stats = stats or BA.account_stats
    fans = _fans() if fans is None else fans
    now = now or datetime.now(timezone.utc)
    st = datetime.fromisoformat(t["started_at"].replace("Z", "+00:00"))
    sample = int(t.get("visits_per_side") or DEFAULT_SAMPLE)
    if t.get("not_production"):
        return {"verdict": "inconclusive", "why": "not a Production account: funnel tests are judged only on Production (Vincent's rule)"}
    a_from, a_to = (st.date() + timedelta(days=1)).isoformat(), (now.date() - timedelta(days=1)).isoformat()
    if a_to < a_from:
        return {"verdict": "collecting", "why": "the first full day after the change is not over yet"}
    a = stats(t["account_id"], a_from, a_to)
    if not a:
        return {"verdict": "unknown", "why": "no bridge stats for this account"}
    a = {"visits": a.get("visits") or 0, "clicks": a.get("clicks") or 0, "buyers": buyers_in(fans, t["account_id"], a_from, a_to)}
    b, n = None, max(1, (now.date() - st.date()).days - 1)
    while True:   # the before side grows until it has the sample or hits 30 days
        b_from, b_to = _days(st, n, True)
        b = stats(t["account_id"], b_from, b_to) or {}
        if (b.get("visits") or 0) >= sample or n >= MAX_COLLECT_DAYS:
            break
        n = min(MAX_COLLECT_DAYS, n * 2)
    b = {"visits": b.get("visits") or 0, "clicks": b.get("clicks") or 0, "buyers": buyers_in(fans, t["account_id"], b_from, b_to)}
    r = {"before": b, "after": a, "sample": sample, **judge(b, a, sample)}
    if r["verdict"] == "collecting" and (now - st).days >= MAX_COLLECT_DAYS:
        r.update(verdict="inconclusive", why=f"the sample of {sample} visits was not reached in {MAX_COLLECT_DAYS} days ({a['visits']} visits)")
    return r


def _compare_clicks_legacy(t: dict, stats=None) -> dict:   # funnelsample-1112: the old click-only judge, kept for reference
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
        if r["verdict"] in ("unknown", "collecting"):   # funnelsample-1112: keep collecting until the sample is reached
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


# ------------------------------------------------------------------ funnelsample-1112: sample set before launch, judged on buyers
def production_accounts() -> dict:
    """{profile id: handle} of tester accounts in Production (tests board cache). Empty when unreadable."""
    try:
        tb = json.loads((ROOT / "state" / "tests_board_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {l.get("profile_id"): l.get("handle") or l.get("profile_id") for m in tb.values() for l in ((m.get("board") or {}).get("lanes") or [])
            if l.get("state") == "production" and l.get("profile_id")}


def _fans() -> list:
    try:
        return (json.loads((ROOT / "state" / "stacked_net.json").read_text(encoding="utf-8")) or {}).get("fans") or []
    except (OSError, ValueError):
        return []


def buyers_in(fans: list, account_id: str, d_from: str, d_to: str) -> int:
    """Pure. Paying fans credited 50%+ to this account whose join (or first purchase) falls in [d_from, d_to] (UTC dates)."""
    n = 0
    for f in fans or []:
        if float((f.get("account_ids") or {}).get(account_id) or 0) < 0.5 or not (f.get("net") or 0) > 0:
            continue
        day = str(f.get("joined") or f.get("first_tx") or "")[:10]
        if day and d_from <= day <= d_to:
            n += 1
    return n


def judge(before: dict, after: dict, sample: int) -> dict:
    """Pure. before / after = {visits, clicks, buyers}. -> {verdict: collecting|inconclusive|worse|kept, why}."""
    vb, va = int(before.get("visits") or 0), int(after.get("visits") or 0)
    if va < sample:
        return {"verdict": "collecting", "why": f"{va} of {sample} link visits after the change"}
    if vb < sample:
        return {"verdict": "inconclusive", "why": f"only {vb} link visits before the change (needs {sample})"}
    bb, ba = int(before.get("buyers") or 0), int(after.get("buyers") or 0)
    cr = lambda s: round(100 * (s.get("clicks") or 0) / s["visits"], 1) if s.get("visits") else None
    clicks = f"click rate {cr(before)}% -> {cr(after)}%"
    if bb == 0 and ba == 0:
        return {"verdict": "inconclusive", "why": f"0 buyers on both sides ({vb} and {va} visits): the change did not sell; {clicks}"}
    rb, ra = bb / vb, ba / va
    return {"verdict": "worse" if ra < rb else "kept",
            "why": f"buyers {bb} in {vb} visits -> {ba} in {va} visits; {clicks}"}
