"""NET attribution (owner 2026-10-25): trace Stacked NET to account, Test and Reel, so the money gates and NET per 1M views
can be read. Read only; written to state/net_attribution.json (hourly, from the autopilot run).

Per fan (Stacked member or buyer; ids arrive hashed from the read helper's /attribution):
  exact         a succeeded transaction carries a tracking-link code -> that link's bio page -> its account
  click_window  no code: the account(s) whose bio page sent clicks on the fan's join day or the day before; one account =
                confidence medium, several = split by clicks, confidence low
  none          no signal (e.g. the fan joined before any link existed) -> unattributed
Account -> Test: the account's Reel Test that was live when the fan joined (created before, newest).
Test -> Reel: that Test's posts published in the 72 h before the join, weighted by views when the read has them, else equal.
NET per 1M views per Test = attributed NET / the Test's summed Reel views x 1,000,000 (only when views are known).
Every figure carries its method and confidence; a model is never presented as exact."""
from __future__ import annotations

import json
import re
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "net_attribution.json"
HELPER = "http://127.0.0.1:8798/attribution"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
CODE = re.compile(r"/l/([A-Za-z0-9]+)")


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def fetch() -> dict:
    req = urllib.request.Request(HELPER, headers={"x-stacked-read-token": TOKEN.read_text().strip()})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def code_accounts(cfg: dict) -> dict:
    """Stacked link code -> the account whose bio page points at it."""
    out = {}
    for pg in cfg.get("pages") or []:
        for ln in pg.get("links") or []:
            m = CODE.search(str(ln.get("destination_url") or ""))
            if m and pg.get("account_id"):
                out.setdefault(m.group(1), pg["account_id"])
    return out


def build(data: dict, codes: dict, tests: list[dict], posts: list[dict], clicks) -> dict:
    """clicks(account_id, day_from, day_to) -> clicks on that account's bio page (None if unknown)."""
    accounts = sorted(set(codes.values()))
    fans = {}
    for c in data.get("creators") or []:
        for m in c.get("members") or []:
            if m.get("fan"):
                fans.setdefault(m["fan"], {"joined": m.get("joinedAt"), "net": 0.0, "codes": [], "first_tx": None})
        for t in c.get("transactions") or []:
            if not t.get("fan"):
                continue
            f = fans.setdefault(t["fan"], {"joined": None, "net": 0.0, "codes": [], "first_tx": None})
            f["net"] += float(t.get("net") or 0)
            if t.get("code"):
                f["codes"].append(t["code"])
            if not f["first_tx"] or str(t["at"]) < f["first_tx"]:
                f["first_tx"] = t["at"]
    by_acct, by_test, by_reel = defaultdict(float), defaultdict(float), defaultdict(float)
    rows, total, attributed = [], 0.0, 0.0
    for fid, f in fans.items():
        total += f["net"]
        join = _ts(f["joined"]) or _ts(f["first_tx"])
        split, method, conf = {}, "none", None
        coded = [codes[c] for c in f["codes"] if c in codes]
        if coded:
            split, method, conf = {coded[0]: 1.0}, "exact", "high"
        elif join:
            d0, d1 = (join - timedelta(days=1)).date().isoformat(), join.date().isoformat()
            cl = {a: (clicks(a, d0, d1) or 0) for a in accounts}
            cl = {a: n for a, n in cl.items() if n > 0}
            if cl:
                tot = sum(cl.values())
                split = {a: n / tot for a, n in cl.items()}
                method, conf = "click_window", "medium" if len(cl) == 1 else "low"
        row = {"fan": fid, "joined": f["joined"], "net": round(f["net"], 2), "method": method, "confidence": conf, "credit": []}
        for acct, share in split.items():
            net = f["net"] * share
            by_acct[acct] += net
            attributed += net
            test = _test_at(tests, acct, join)
            credit = {"account": acct, "share": round(share, 3), "net": round(net, 2), "test_id": test and test["id"]}
            if test:
                by_test[test["id"]] += net
                for rid, w in _reels_at(posts, test, join).items():
                    by_reel[rid] += net * w
            row["credit"].append(credit)
        rows.append(row)
    views = {t["id"]: _views(t) for t in tests}
    per_test = {tid: {"net": round(v, 2), "views": views.get(tid),
                      "net_per_1m_views": round(v / views[tid] * 1e6, 2) if views.get(tid) else None}
                for tid, v in by_test.items()}
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "coverage": {"net_total": round(total, 2), "net_attributed": round(attributed, 2),
                         "net_unattributed": round(total - attributed, 2), "fans": len(fans),
                         "by_method": {m: sum(1 for r in rows if r["method"] == m) for m in ("exact", "click_window", "none")}},
            "by_account": {k: round(v, 2) for k, v in by_acct.items()}, "by_test": per_test,
            "by_reel": {k: round(v, 2) for k, v in by_reel.items()}, "fans": rows,
            "unmapped_codes": sorted({c for f in fans.values() for c in f["codes"] if c not in codes}),
            "note": "exact = link code on a sale; click_window = bio-page clicks on the join day (a model, not a fact); "
                    "none = no signal. NET per 1M views only where the Test's Reel views are read."}


def _test_at(tests, acct, join):
    mine = [t for t in tests if t.get("profile_id") == acct and t.get("evidence_domain") in (None, "reel") and not t.get("archived")]
    if join:
        mine = [t for t in mine if (_ts(t.get("created")) or join) <= join]
    return sorted(mine, key=lambda t: str(t.get("created") or ""))[-1] if mine else None


def _reels_at(posts, test, join):
    if not join:
        return {}
    win = [p for p in posts if (p.get("test_id") or p.get("requested_test_id")) == test["id"] and _ts(p.get("published_at"))
           and join - timedelta(hours=72) <= _ts(p["published_at"]) <= join]
    if not win:
        return {}
    v = {r.get("post_id"): float(r.get("views") or 0) for r in ((test.get("qualification_read") or {}).get("rows") or [])}
    w = {(p.get("rv_id") or p.get("zernio_post_id")): v.get(p.get("zernio_post_id"), 0.0) for p in win}
    tot = sum(w.values())
    return {k: (x / tot if tot else 1 / len(w)) for k, x in w.items()}


def _views(t):
    rows = (t.get("qualification_read") or {}).get("rows") or []
    s = sum(float(r.get("views") or 0) for r in rows if r.get("status") != "removed")
    return s or None


def run() -> dict:
    import bridge_admin as BA
    import state as S
    code, cfg = BA.get_config()
    if code != 200:
        raise RuntimeError("link-page bridge unavailable")
    tests = [t for t in S.get_campaigns() if isinstance(t, dict)]
    posts = json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or []
    clicks = lambda a, d0, d1: (BA.account_stats(a, d0, d1) or {}).get("clicks")
    out = build(fetch(), code_accounts(cfg), tests, posts, clicks)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    return out


def summary() -> dict:
    try:
        d = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"at": None}
    return {k: d.get(k) for k in ("at", "coverage", "by_account", "by_test", "by_reel", "unmapped_codes", "note")}


if __name__ == "__main__":
    print(json.dumps(run(), indent=1)[:4000])
