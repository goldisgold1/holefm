"""v241 NET attribution through the Stacked API (task_v241 section 1). Owner words, Vincent 2026-10-29 ICT: 15:19 "we sell ppv so
how t f we can tracking link ... only the stacked link have stars like purchase and rev", 15:27 "Yes use the stacked api".

PPV is sold in chat, so a sale never carries a link: Stacked credits a purchase to a link only when the buyer clicked that link in
the 3 hours before paying, so every link shows 0 purchases / $0. Attribution is therefore per FAN: the Stacked link a fan came in
through owns ALL that fan's spend (subscriptions, PPV, tips). The Stacked API does not name a fan's entry link, so per fan:
  exact           one of the fan's transactions carries a tracking-link code
  stacked_signup  Stacked's own signups per link per UTC day (a signup is credited once per user, to the link they arrived through)
                  on the fan's join day or the day before: one link with enough signups for that day's joins = medium, else low
  stacked_click   no signup: the links with Stacked unique visitors that day or the day before (split by visitors) = low
  none            no signal (paid before any link existed, not a current member, or no Stacked activity around the join)
Link -> account: the EXISTING mappings only, read only (accounts.json stacked_link_match names / URLs + the link-page bridge's bio
links). A link with no account or several live accounts keeps its NET at link level and goes on ONE CEO decision card.
Account -> cluster: the account's Reel Test live at the fan's join (net_attribution._test_at), else "no cluster".
Writes state/stacked_net.json and state/revenue_daily.json (Stacked ledger NET per UTC day from Oct 1). reels-stacked-net.timer, hourly.
Owner-facing text names accounts and clusters only, never Test ids."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
OUT = STATE / "stacked_net.json"
DAILY = STATE / "revenue_daily.json"
HELPER = "http://127.0.0.1:8798/net_ledger"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
ICT = ZoneInfo("Asia/Bangkok")
DAILY_FROM = "2026-10-01"
TRACED_FLAG = 0.80                 # Monday NET read flags a week whose NET traced to one account is under this share
CODE = re.compile(r"(?:/l/|[?&]tl=)([A-Za-z0-9]+)")
TEST_TIERS = {"test"}              # a membership tier named "Test" (100-year period): an internal test member, not a real fan


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _write(p: Path, d: dict) -> None:
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def fetch() -> dict:
    req = urllib.request.Request(HELPER, headers={"x-stacked-read-token": TOKEN.read_text().strip()})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


# ------------------------------------------------------------------ link -> account (existing mappings, read only)
def link_owners(links: list[dict], profiles: list[dict], bridge_codes: dict) -> dict:
    """code -> {"name", "accounts" (live), "archived" (archived owners), "status": one | shared | unmapped, "how"}."""
    out = {}
    for ln in links:
        code, name = ln.get("code"), str(ln.get("name") or "").strip()
        live, arch, how = set(), set(), {}
        for p in profiles:
            for m in p.get("stacked_link_match") or []:
                m = str(m or "").strip()
                hit = (m.lower() == name.lower() and name) or (code and code in CODE.findall(m))
                if hit:
                    (arch if p.get("archived") or p.get("discarded") else live).add(p["id"])
                    how.setdefault(p["id"], "stacked_link_match " + ("name" if m.lower() == name.lower() else "url"))
        b = bridge_codes.get(code)
        if b:
            pb = next((p for p in profiles if p.get("id") == b), {})
            (arch if pb.get("archived") or pb.get("discarded") else live).add(b)
            how.setdefault(b, "link-page bio link")
        if len(live) == 1:
            st = "one"
        elif len(live) > 1:
            st = "shared"
        elif len(arch) == 1:
            st, live = "one", set(arch)                 # history: the only owner is archived / retired
        else:
            st = "shared" if arch else "unmapped"
        out[code] = {"name": name, "accounts": sorted(live), "archived": sorted(arch - live), "status": st, "how": how}
    return out


# ------------------------------------------------------------------ per fan
def _day(d: datetime, back: int = 0) -> str:
    return (d - timedelta(days=back)).date().isoformat()


def attribute(data: dict, owners: dict) -> dict:
    """data = helper /net_ledger. Returns fans (hashed ids), per-link and per-account NET, coverage and the ledger."""
    links, members, txs = [], {}, []
    for c in data.get("creators") or []:
        links += c.get("links") or []
        for m in c.get("members") or []:
            if m.get("fan"):
                members[m["fan"]] = m
        txs += c.get("transactions") or []
    series = {ln["code"]: {x["day"]: x for x in ln.get("series") or []} for ln in links}
    fans = defaultdict(lambda: {"net": 0.0, "tx": 0, "codes": [], "first_tx": None, "types": set(), "weeks": defaultdict(float)})
    no_buyer = {"net": 0.0, "tx": 0, "first": None, "last": None}
    for t in txs:
        if not t.get("fan"):
            no_buyer["net"] += float(t.get("net") or 0)
            no_buyer["tx"] += 1
            no_buyer["first"] = min(filter(None, [no_buyer["first"], t.get("at")]))
            no_buyer["last"] = max(filter(None, [no_buyer["last"], t.get("at")]))
            continue
        f = fans[t["fan"]]
        f["net"] += float(t.get("net") or 0)
        f["tx"] += 1
        f["types"].add(t.get("type"))
        at = _ts(t.get("at"))
        if at:
            d = at.astimezone(ICT).date()
            f["weeks"][(d - timedelta(days=d.weekday())).isoformat()] += float(t.get("net") or 0)
        if t.get("code"):
            f["codes"].append((t.get("at"), t["code"]))
        if not f["first_tx"] or str(t.get("at")) < f["first_tx"]:
            f["first_tx"] = t.get("at")
    for fid in members:
        fans[fid]
    # joins per UTC day of real (non-test) members, to judge whether a day's signups cover its joins
    joins = defaultdict(int)
    for fid, m in members.items():
        j = _ts(m.get("joinedAt"))
        if j and str(m.get("tier") or "").lower() not in TEST_TIERS:
            joins[_day(j)] += 1
    rows = []
    first_link = min((str(ln.get("createdAt") or "9999") for ln in links), default="9999")
    for fid, f in fans.items():
        m = members.get(fid) or {}
        test = str(m.get("tier") or "").lower() in TEST_TIERS
        join = _ts(m.get("joinedAt"))
        anchor, anchor_kind = (join, "joined") if join else (_ts(f["first_tx"]), "first purchase")
        split, method, conf, why = {}, "none", None, ""
        if f["codes"]:
            split, method, conf = {sorted(f["codes"])[0][1]: 1.0}, "exact", "high"
        elif anchor:
            days = [_day(anchor), _day(anchor, 1)]
            sg = {c: sum(int((s.get(d) or {}).get("signups") or 0) for d in days) for c, s in series.items()}
            sg = {c: n for c, n in sg.items() if n > 0}
            if sg and join:
                tot = sum(sg.values())
                split, method = {c: n / tot for c, n in sg.items()}, "stacked_signup"
                enough = sum(int((series[c].get(_day(anchor)) or {}).get("signups") or 0) for c in sg) >= max(1, joins[_day(anchor)])
                conf = "medium" if len(sg) == 1 and (enough or test) else "low"
            else:
                vis = {c: sum(int((s.get(d) or {}).get("unique") or (s.get(d) or {}).get("clicks") or 0) for d in days)
                       for c, s in series.items()}
                vis = {c: n for c, n in vis.items() if n > 0}
                if vis:
                    tot = sum(vis.values())
                    split, method, conf = {c: n / tot for c, n in vis.items()}, "stacked_click", "low"
            if method == "none":
                if anchor.isoformat() < first_link:
                    why = f"{anchor_kind} {anchor.date().isoformat()} is before the first Stacked tracking link existed"
                elif not join:
                    why = (f"not a current member (Stacked gives no join date); first purchase {anchor.date().isoformat()}; "
                           "no Stacked link had signups or clicks that day or the day before")
                else:
                    why = f"joined {anchor.date().isoformat()}; no Stacked link had signups or clicks that day or the day before"
        else:
            why = "no join date and no purchase"
        rows.append({"fan": fid, "member": bool(m), "test_member": test, "joined": m.get("joinedAt"), "first_tx": f["first_tx"],
                     "net": round(f["net"], 2), "tx": f["tx"], "types": sorted(x for x in f["types"] if x),
                     "method": method, "confidence": conf, "split": {c: round(s, 3) for c, s in split.items()}, "why_no_signal": why or None,
                     "net_by_week": {w: round(v, 2) for w, v in sorted(f["weeks"].items())}})
    rows.sort(key=lambda r: -r["net"])
    return {"fans": rows, "no_buyer": {**no_buyer, "net": round(no_buyer["net"], 2)}, "links": links, "ledger": txs, "members": members}


def build(data: dict, profiles: list[dict], bridge_codes: dict, tests: list[dict], handles: dict, before: dict | None,
          now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    import net_attribution as NA
    links = [ln for c in data.get("creators") or [] for ln in c.get("links") or []]
    owners = link_owners(links, profiles, bridge_codes)
    a = attribute(data, owners)
    fan_by_id = {r["fan"]: r for r in a["fans"]}
    by_link = defaultdict(lambda: {"net": 0.0, "fans": 0.0})
    by_acct = defaultdict(lambda: {"net": 0.0, "fans": 0.0, "methods": defaultdict(float)})
    by_cluster = defaultdict(lambda: {"net": 0.0, "fans": 0.0, "accounts": set()})
    fan_cluster = defaultdict(dict)               # fan -> {cluster: share} (resolved accounts only)
    fan_account = defaultdict(dict)
    total = sum(r["net"] for r in a["fans"]) + a["no_buyer"]["net"]
    t_link = t_acct = 0.0
    conf_net = defaultdict(float)
    for r in a["fans"]:
        join = _ts(r["joined"]) or _ts(r["first_tx"])
        for code, share in r["split"].items():
            net = r["net"] * share
            by_link[code]["net"] += net
            by_link[code]["fans"] += share
            t_link += net
            conf_net[r["confidence"] or "none"] += net
            o = owners.get(code) or {"status": "unmapped", "accounts": []}
            if o["status"] != "one":
                continue
            acct = o["accounts"][0]
            t_acct += net
            by_acct[acct]["net"] += net
            by_acct[acct]["fans"] += share
            by_acct[acct]["methods"][r["method"]] += net
            fan_account[r["fan"]][acct] = fan_account[r["fan"]].get(acct, 0) + share
            t = NA._test_at(tests, acct, join)
            cl = _cluster_label(t)
            by_cluster[cl]["net"] += net
            by_cluster[cl]["fans"] += share
            by_cluster[cl]["accounts"].add(acct)
            fan_cluster[r["fan"]][cl] = fan_cluster[r["fan"]].get(cl, 0) + share
    H = handles or {}
    link_rows = []
    for ln in links:
        c = ln["code"]
        o = owners.get(c) or {}
        link_rows.append({"link": ln.get("name"), "code": c, "owner": o.get("status"),
                          "accounts": [H.get(x) or x for x in o.get("accounts") or []], "account_ids": o.get("accounts") or [],
                          "archived_owners": [H.get(x) or x for x in o.get("archived") or []],
                          "stacked": {k: ln.get(k) for k in ("clicks", "uniqueVisitors", "signups", "subscriptions", "purchases", "net")},
                          "net_attributed": round(by_link[c]["net"], 2), "fans_attributed": round(by_link[c]["fans"], 2)})
    link_rows.sort(key=lambda r: (-r["net_attributed"], -(r["stacked"].get("signups") or 0), -(r["stacked"].get("clicks") or 0)))
    acct_rows = sorted(({"account": H.get(k) or k, "account_id": k, "net": round(v["net"], 2), "fans": round(v["fans"], 2),
                         "by_method": {m: round(x, 2) for m, x in v["methods"].items()}} for k, v in by_acct.items()), key=lambda r: -r["net"])
    cl_rows = sorted(({"cluster": k, "net": round(v["net"], 2), "fans": round(v["fans"], 2),
                       "accounts": sorted(H.get(x) or x for x in v["accounts"])} for k, v in by_cluster.items()), key=lambda r: -r["net"])
    problems = [r for r in link_rows if r["owner"] in ("shared", "unmapped") and (r["net_attributed"] or (r["stacked"].get("clicks") or 0)
                                                                                  or (r["stacked"].get("signups") or 0))]
    methods = defaultdict(int)
    for r in a["fans"]:
        methods[r["method"]] += 1
    nos = [r for r in a["fans"] if r["method"] == "none"]
    weeks = weekly(a, owners, now)
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %d %b %H:%M ICT"),
           "source": "Stacked API (official) via the read helper /net_ledger: members, succeeded transactions, tracking-link analytics",
           "rule": "per fan: the Stacked link a fan came in through owns all that fan's spend (subs, PPV, tips)",
           "coverage": {"net_total": round(total, 2), "net_fans": round(total - a["no_buyer"]["net"], 2),
                        "net_traced_link": round(t_link, 2), "net_traced_account": round(t_acct, 2),
                        "traced_link_pct": _pct(t_link, total), "traced_account_pct": _pct(t_acct, total),
                        "by_confidence": {k: round(v, 2) for k, v in conf_net.items()},
                        "fans": len(a["fans"]), "fans_real": sum(1 for r in a["fans"] if not r["test_member"]),
                        "by_method": dict(methods), "no_buyer_id": a["no_buyer"]},
           "before": before,
           "by_link": link_rows, "by_account": acct_rows, "by_cluster": cl_rows,
           "fans": [{k: r[k] for k in ("fan", "member", "test_member", "joined", "first_tx", "net", "tx", "types", "method", "confidence",
                                       "why_no_signal", "net_by_week")} | {"links": {(owners.get(c) or {}).get("name") or c: s for c, s in r["split"].items()},
                                                            "accounts": {H.get(x) or x: round(s, 3) for x, s in fan_account[r["fan"]].items()},
                                                            "clusters": {k: round(s, 3) for k, s in fan_cluster[r["fan"]].items()}}
                    for r in a["fans"]],
           "no_signal": [{"fan": r["fan"], "net": r["net"], "why": r["why_no_signal"]} for r in nos],
           "mapping_problems": [{"link": r["link"], "code": r["code"], "owner": r["owner"], "accounts": r["accounts"],
                                 "archived_owners": r["archived_owners"], "net_attributed": r["net_attributed"],
                                 "clicks": r["stacked"].get("clicks"), "signups": r["stacked"].get("signups")} for r in problems],
           "weeks": weeks,
           "note": "Stacked credits a purchase to a link only within 3 h of a click, so chat PPV shows $0 on every link; this file credits "
                   "each fan's whole spend to the link the fan came in through. medium = Stacked's own signup on the join day (one link); "
                   "low = several links or clicks only. NET of shared / unmapped links stays at link level until Vincent maps them."}
    return out


def _pct(x: float, tot: float) -> float | None:
    return round(100 * x / tot, 1) if tot else None


def _cluster_label(t: dict | None) -> str:
    if not t:
        return "no cluster"
    cl = t.get("strategy_cluster")
    if isinstance(cl, dict):
        return (str(cl.get("id") or "") + (" " + str(cl.get("label")) if cl.get("label") else "")).strip() or "no cluster"
    return str(cl or "no cluster")


def weekly(a: dict, owners: dict, now: datetime) -> list[dict]:
    """NET per ICT week (Mon-Sun) from the ledger, and the share traced to one account (fan rule). Flag < 80%."""
    fan = {r["fan"]: r for r in a["fans"]}
    wk = defaultdict(lambda: {"net": 0.0, "acct": 0.0, "link": 0.0})
    for t in a["ledger"]:
        at = _ts(t.get("at"))
        if not at:
            continue
        d = at.astimezone(ICT).date()
        k = (d - timedelta(days=d.weekday())).isoformat()
        net = float(t.get("net") or 0)
        wk[k]["net"] += net
        r = fan.get(t.get("fan")) or {"split": {}}
        for code, share in r["split"].items():
            wk[k]["link"] += net * share
            if (owners.get(code) or {}).get("status") == "one":
                wk[k]["acct"] += net * share
    rows = []
    for k in sorted(wk):
        v = wk[k]
        share = v["acct"] / v["net"] if v["net"] else None
        rows.append({"week_of": k, "net": round(v["net"], 2), "traced_account": round(v["acct"], 2), "traced_link": round(v["link"], 2),
                     "traced_pct": None if share is None else round(100 * share, 1),
                     "flag": bool(v["net"] and share is not None and share < TRACED_FLAG)})
    return rows


def daily(data: dict, now: datetime | None = None) -> dict:
    """Stacked ledger NET per UTC day from DAILY_FROM (succeeded transactions, all buyers). Finished days + today so far."""
    now = now or datetime.now(timezone.utc)
    by = defaultdict(lambda: [0.0, 0])
    for c in data.get("creators") or []:
        for t in c.get("transactions") or []:
            at = _ts(t.get("at"))
            if at:
                by[at.date().isoformat()][0] += float(t.get("net") or 0)
                by[at.date().isoformat()][1] += 1
    today = now.date()
    d, days = datetime.fromisoformat(DAILY_FROM).date(), []
    while d < today:
        v = by.get(d.isoformat(), [0.0, 0])
        days.append({"date": d.isoformat(), "usd": round(v[0], 2), "tx": v[1]})
        d += timedelta(days=1)
    t = by.get(today.isoformat(), [0.0, 0])
    return {"source": "Stacked ledger (NET after fees, succeeded transactions, UTC days)", "from": DAILY_FROM,
            "through": days[-1]["date"] if days else None, "days": days, "today_so_far": {"date": today.isoformat(), "usd": round(t[0], 2), "tx": t[1]},
            "computed_at": now.isoformat(timespec="seconds"),
            "note": "v241: replaces the per-link series for NET per day (links show $0 because chat PPV never carries a link click)"}


# ------------------------------------------------------------------ CEO card (mapping problems), once per distinct set
def card(out: dict, dry: bool = False) -> str | None:
    probs = out.get("mapping_problems") or []
    if not probs:
        return None
    sig = hashlib.sha256(json.dumps([(p["code"], p["owner"], p["accounts"]) for p in probs], sort_keys=True).encode()).hexdigest()[:12]
    prev = _load(OUT, {})
    if prev.get("card", {}).get("sig") == sig and prev.get("card", {}).get("id"):
        return prev["card"]["id"]
    if dry:
        return "dry"
    import problems as PB
    lines = []
    for p in probs:
        who = (" + ".join(p["accounts"]) if p["accounts"] else "no account") + (f" (archived: {', '.join(p['archived_owners'])})" if p["archived_owners"] else "")
        lines.append(f"- Stacked link '{p['link']}': {p['owner']} -> {who}; NET traced ${p['net_attributed']:,.2f}, "
                     f"{p['clicks'] or 0} clicks, {p['signups'] or 0} signups")
    c = out["coverage"]
    r = PB.log(title="Stacked links: map each link to ONE account so NET can be traced (shared / unmapped links)",
               owner="ceo", raised_by="Stacked NET (v241)", kind="decision",
               details=("What happened: NET is now traced per fan through the Stacked API (the link a fan came in through owns all "
                        f"their spend). {c['traced_link_pct']}% of ${c['net_total']:,.2f} NET reaches a link, but only "
                        f"{c['traced_account_pct']}% reaches ONE account, because these links have no account or more than one:\n"
                        + "\n".join(lines) + "\nNothing was changed: the account / link mappings are yours. "
                        "What changes: your pick decides which account (and cluster) gets this NET in the Monday read.")[:2000],
               asks_for=["Newer rows Scarlett Rose (FB1/FB2/FB3) own the FB links; archive old Facebook 1/2/3 duplicates; Bonus FB3 -> Scarlett Rose (FB3)",
                         "Old Facebook 1/2/3 rows own the FB1/FB2/FB3 links (newer rows keep only their bonus links)",
                         "Leave mappings as they are: shared / unmapped links stay unassigned in the NET read"],
               recommendation="Option 1: one row per Facebook page; the other two keep NET at link level and keep hiding money.",
               key="stacked-net:link-map", actor="stacked_net")
    cid = ((r.get("problem") or {}).get("id") or r.get("id")) if isinstance(r, dict) else None   # problems.log returns {"problem": {...}}
    out["card"] = {"id": cid, "sig": sig, "at": out["at"]}
    return cid


def _profiles() -> list[dict]:
    d = _load(STATE / "accounts.json", {})
    return [p for p in d.get("profiles") or [] if isinstance(p, dict) and p.get("id")]


def run(dry: bool = False, with_card: bool = False) -> dict:
    import bridge_admin as BA
    import net_attribution as NA
    import state as S
    data = fetch()
    try:
        code, cfg = BA.get_config()
        bridge = NA.code_accounts(cfg) if code == 200 else {}
    except Exception:  # noqa: BLE001  the bio-link map is a second source only; accounts.json mappings still apply
        bridge = {}
    try:
        import ops_view as OV
        H = OV._handles()
    except Exception:  # noqa: BLE001
        H = {}
    prev = _load(OUT, {})
    before = prev.get("before")
    if not before:
        na = _load(STATE / "net_attribution.json", {})
        cov = na.get("coverage") or {}
        before = {"at": na.get("at"), "model": "bio-page click window (v2026-10-25)", "net_total": cov.get("net_total"),
                  "net_attributed": cov.get("net_attributed"), "fans": cov.get("fans"), "by_method": cov.get("by_method"),
                  "traced_pct": _pct(float(cov.get("net_attributed") or 0), float(cov.get("net_total") or 0))}
    tests = [t for t in S.get_campaigns() if isinstance(t, dict)]
    out = build(data, _profiles(), bridge, tests, H, before)
    out["card"] = prev.get("card") or {}
    if with_card:
        card(out, dry)
    dd = daily(data)
    if not dry:
        _write(OUT, out)
        _write(DAILY, dd)
    return out


def compact() -> dict:
    d = _load(OUT, {})
    if not d:
        return {}
    return {"built_ict": d.get("built_ict"), "coverage": d.get("coverage"), "by_account": d.get("by_account"),
            "by_cluster": d.get("by_cluster"), "weeks": (d.get("weeks") or [])[-6:], "card": (d.get("card") or {}).get("id")}


def daily_cached() -> dict:
    return _load(DAILY, {})


if __name__ == "__main__":
    o = run(dry="--dry" in sys.argv, with_card="--card" in sys.argv)
    print(json.dumps({k: o.get(k) for k in ("built_ict", "coverage", "before", "by_account", "by_cluster", "no_signal", "mapping_problems",
                                             "weeks", "card")}, indent=1, ensure_ascii=False)[:8000])
