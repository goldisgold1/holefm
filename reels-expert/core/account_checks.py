"""L18 account checks + Test validity (PC Claude 2026-11-06; Vincent: "the rest fix all").

Every hour (core/ops_watch.py), for every live Instagram account:
  phone read   profile.account_status (the Pixel reader or a person reading the Account Status screen) and its time
  server read  the account's Zernio Reels feed (state/my_reels/<id>.json) is fresh (< 26 h) and tracking_check.account_health
               finds no recorded restriction (restriction = FAIL; reach collapse or a status flag = WARN)
  check age    hours since the newer clean read (a FAIL never counts as a clean check)
Every running Test (phase in_progress, no decision yet) on that account is then:
  INVALID  the account's last clean check is over 72 h old, or the account reads FAIL: its numbers are not scored until checked
  WARN     a reach-collapse / status-flag signal, or only the server read is fresh (the phone's Account Status read is old)
  OK
Writes state/account_checks.json; one Analyst card per newly INVALID Test (dedupe per Test + the day it turned invalid).
Pinned gate code is not touched: the tracker box 'account_checks', the Analyst and the dashboard read this file.
Run: python core/account_checks.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "account_checks.json"
MAX_CHECK_H = 72
UTC = timezone.utc
RULE = ("A running Test is INVALID while its account has no clean check in 72 h (phone Account Status read, or the server read: "
        "Zernio feed fresh + no restriction) or the account reads restricted; its read is not scored until the account is checked. "
        "WARN = a reach-collapse or status-flag signal, or only the server read is fresh.")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".account_checks.", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def _ig(p: dict) -> bool:
    pid = str(p.get("id") or "")
    return not p.get("archived") and (p.get("platform") == "instagram" or pid.startswith(("ig_", "instagram_")))


def running_tests() -> list[dict]:
    """Running Tests: phase in_progress in the tracker's operating-state cache, minus Tests with a recorded decision."""
    os_ = _load(STATE / "system_tracker_os.json", {}) or {}
    camps = {c.get("id"): c for c in ((_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []) if isinstance(c, dict)}
    out = []
    for t in os_.get("tests") or []:
        if not isinstance(t, dict) or t.get("phase") != "in_progress":
            continue
        c = camps.get(t.get("id")) or {}
        if ((c.get("qualification_read") or {}).get("decision") or {}).get("value"):
            continue
        pids = t.get("profile_ids") or ([t["profile_id"]] if t.get("profile_id") else [])
        out.append({"id": t.get("id"), "name": c.get("name") or t.get("id"), "stage": t.get("stage"), "account": t.get("account"),
                    "profile_ids": pids})
    return out


def account_rows(now: datetime) -> dict:
    import fresh_accounts as FA
    import tracking_check as TC
    rows = {}
    for p in FA.read_profiles():
        if not _ig(p):
            continue
        pid = p["id"]
        feed = _load(STATE / "my_reels" / f"{pid}.json", None)
        st = p.get("account_status")
        st = st if isinstance(st, dict) else ({"value": st} if st else {})
        phone_h = TC._hours(st.get("at"), now) if st.get("at") else None
        phone_clean = str(st.get("value") or "").lower() == "ok"
        feed_h = TC._feed_hours((feed or {}).get("updated_at"), now) if feed else None
        health = TC.account_health(p, feed, now)
        hs = health.get("status")
        server_ok = feed_h is not None and feed_h <= TC.FEED_MAX_HOURS and hs != "FAIL"
        clean = [h for h in ((phone_h if phone_clean else None), (feed_h if server_ok else None)) if h is not None]
        check_h = min(clean) if clean else None
        if hs == "FAIL":
            state = "bad"
        elif check_h is None:
            state = "never"
        elif check_h > MAX_CHECK_H:
            state = "stale"
        elif hs == "WARN":
            state = "warn"
        elif not (phone_clean and phone_h is not None and phone_h <= MAX_CHECK_H):
            state = "server_only"
        else:
            state = "ok"
        rows[pid] = {"handle": "@" + str(p.get("ig_handle") or "").lstrip("@") if p.get("ig_handle") else p.get("label"),
                     "state": state, "check_h": round(check_h, 1) if check_h is not None else None,
                     "phone": {"value": st.get("value"), "at": st.get("at"), "hours": round(phone_h, 1) if phone_h is not None else None,
                               "source": st.get("source")},
                     "server": {"feed_hours": round(feed_h, 1) if feed_h is not None else None, "health": hs,
                                "signal": health.get("signal"), "detail": health.get("detail"), "counts": server_ok},
                     "zernio_connected": bool(p.get("zernio_account_id"))}
    return rows


def run(dry: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    prev = _load(OUT, {}) or {}
    accts = account_rows(now)
    tests = {}
    for t in running_tests():
        worst, why = "OK", []
        for pid in t["profile_ids"]:
            a = accts.get(pid)
            if not a:
                worst, why = "INVALID", why + [f"{pid} is not a live account"]
                continue
            if a["state"] in ("bad", "stale", "never"):
                worst = "INVALID"
                why.append(f"{a['handle']}: " + ({"bad": "account reads restricted (" + str(a['server'].get('detail') or a['phone'].get('value')) + ")",
                                                  "stale": f"last clean check {(a['check_h'] or 0):.0f} h ago (max {MAX_CHECK_H} h)",
                                                  "never": "never checked"}[a["state"]]))
            elif a["state"] in ("warn", "server_only") and worst != "INVALID":
                worst = "WARN"
                why.append(f"{a['handle']}: " + (str(a["server"].get("detail") or "signal") if a["state"] == "warn" else
                                                 f"only the server read is fresh; phone Account Status read {a['phone'].get('hours') or 'never'} h old"))
        was = ((prev.get("tests") or {}).get(t["id"]) or {})
        since = was.get("since") if was.get("validity") == worst else now.strftime("%Y-%m-%dT%H:%M:%SZ")
        tests[t["id"]] = {"name": t["name"], "stage": t["stage"], "account": t["account"], "validity": worst, "why": why, "since": since}
    cards = dict(prev.get("cards") or {})
    if not dry:
        for tid, v in tests.items():
            if v["validity"] != "INVALID":
                continue
            key = f"acctcheck-{tid}-{v['since'][:10]}"
            if key in cards:
                continue
            try:
                import auto_verdict as AV
                body = (f"{RULE}\nTest {v['name']} ({tid}, {v['stage']}) on {v['account']}: " + "; ".join(v["why"]) +
                        ". Until the account is checked again, do not score this Test's read (it counts as not measured). "
                        "Next step: get a fresh Account Status read (Elle / Rosie on the phone, or the Pixel reader), or confirm "
                        "the Zernio feed is syncing again. This card closes itself in your next read once the account is checked.")
                r = AV._card("custom", "analyst", f"Test {v['name']}: read not valid, account check {('restricted' if 'restricted' in ' '.join(v['why']) else 'stale')}",
                             body, tid, key, True, notice=True)
                cards[key] = (r or {}).get("id")
            except Exception as e:  # noqa: BLE001  (a card failure never stops the check)
                cards[key] = f"error: {type(e).__name__}: {str(e)[:120]}"
    cnt = {k: sum(1 for v in tests.values() if v["validity"] == k) for k in ("OK", "WARN", "INVALID")}
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rule": RULE, "max_check_h": MAX_CHECK_H, "accounts": accts, "tests": tests,
           "counts": cnt, "cards": cards}
    if not dry:
        _write(out)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False, default=str)[:6000])
