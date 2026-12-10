"""New subscribers, trials and first buyers per day from Stacked (L04, PC Claude 2026-11-06; Vincent: "let handle 2345").

The goals chain's "New subscribers" and "First buyers" read HoleAI's chatting stats, which count a subscription or a buyer only
when the sale came within 3 h of a tracking-link click, so they showed 0 while money arrived. This reads the same Stacked API
data as core/stacked_net.py (read helper /net_ledger; built inside stacked_net.run, no extra call):
  new_members   real members (tier is not the internal "Test" tier) by the ICT day they joined
  trials        of those, the ones whose status is trialing
  first_buyers  fans by the ICT day of their first succeeded purchase (sales with no buyer id cannot be counted)
  signups_utc   Stacked's own signups per tracking link per UTC day, summed
Per account: each fan's join / first purchase is split over accounts the way stacked_net credits that fan's NET.
Limits (said, not hidden): Stacked lists current members only, so a fan who joined and left has no join day; their first
purchase still counts as a first buyer. Writes state/stacked_fans.json; between(...) answers the goals banner."""
from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "stacked_fans.json"
ICT = ZoneInfo("Asia/Bangkok")
TEST_TIERS = {"test"}
KEYS = {"subs": "new_members", "first_buyers": "first_buyers", "trials": "trials"}


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _ict_day(d: datetime) -> str:
    return d.astimezone(ICT).date().isoformat()


def build(data: dict, sn: dict | None = None, now: datetime | None = None) -> dict:
    """data = helper /net_ledger payload; sn = stacked_net.build output (fan -> account shares)."""
    now = now or datetime.now(timezone.utc)
    acct_share = {f["fan"]: (f.get("account_ids") or {}) for f in (sn or {}).get("fans") or []}
    days = defaultdict(lambda: {"new_members": 0, "trials": 0, "first_buyers": 0, "signups_utc": 0})
    by_acct = defaultdict(lambda: defaultdict(lambda: {"new_members": 0.0, "trials": 0.0, "first_buyers": 0.0}))
    first = {}
    members = {}
    for c in data.get("creators") or []:
        for m in c.get("members") or []:
            if m.get("fan"):
                members[m["fan"]] = m
        for t in c.get("transactions") or []:
            at = _ts(t.get("at"))
            if t.get("fan") and at and (t["fan"] not in first or at < first[t["fan"]]):
                first[t["fan"]] = at
        for ln in c.get("links") or []:
            for s in ln.get("series") or []:
                if s.get("signups"):
                    days[str(s.get("day"))]["signups_utc"] += int(s.get("signups") or 0)
    for fid, m in members.items():
        j = _ts(m.get("joinedAt"))
        if not j or str(m.get("tier") or "").lower() in TEST_TIERS:
            continue
        d = _ict_day(j)
        days[d]["new_members"] += 1
        trial = str(m.get("status") or "").lower() == "trialing"
        days[d]["trials"] += int(trial)
        for acct, share in (acct_share.get(fid) or {}).items():
            by_acct[acct][d]["new_members"] += share
            by_acct[acct][d]["trials"] += share * trial
    for fid, at in first.items():
        if str((members.get(fid) or {}).get("tier") or "").lower() in TEST_TIERS:
            continue
        d = _ict_day(at)
        days[d]["first_buyers"] += 1
        for acct, share in (acct_share.get(fid) or {}).items():
            by_acct[acct][d]["first_buyers"] += share
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %d %b %H:%M ICT"),
            "source": "Stacked API (official) via the read helper /net_ledger: current members + succeeded transactions + link signups",
            "rule": "new_members = real members by ICT join day; first_buyers = fans by ICT day of their first succeeded purchase; "
                    "trials = new members still trialing; signups_utc = Stacked link signups (UTC days)",
            "limits": "Stacked lists current members only (a fan who left has no join day); sales without a buyer id are not counted",
            "days": {k: days[k] for k in sorted(days)},
            "by_account_days": {a: {d: {k: round(v, 3) for k, v in row.items()} for d, row in sorted(rows.items())}
                                for a, rows in by_acct.items()}}


def write(d: dict) -> None:
    tmp = OUT.with_name(OUT.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)


def load() -> dict:
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def between(metric: str, s: datetime, e: datetime, account: str | None = None):
    """(value, note) for the goals banner: metric subs | first_buyers | trials over [s, e) by ICT day. None = not read yet."""
    d = load()
    if not d:
        return None, "Stacked fan read not ready yet"
    key = KEYS.get(metric)
    if not key:
        return None, f"unknown metric {metric}"
    s_d, e_d = s.astimezone(ICT).date(), e.astimezone(ICT).date()
    rows = ((d.get("by_account_days") or {}).get(account) or {}) if account else (d.get("days") or {})
    tot = sum(float(r.get(key) or 0) for day, r in rows.items() if s_d <= date.fromisoformat(day) < e_d)
    return (round(tot, 2) if account else int(tot)), f"Stacked, read {d.get('built_ict')}"


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import stacked_net as SN
    print(json.dumps(load() if "--show" in sys.argv else {"note": "built inside stacked_net.run; use --show"}, indent=1)[:4000])
