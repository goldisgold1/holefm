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
Owner-facing text names accounts and clusters only, never Test ids.
money2-1202 (PC Claude helper, Dec 2, Parts 15 + N):
  C-MN01  a sale made through a Stacked PAID LINK (paid_link, from paidLinkId: the Telegram seller's "For cutie" links, sent by the
          chatbot or by hand on Telegram) goes to the "Telegram seller" row (account id telegram_seller, a channel: no Test, no Reel),
          never to the account the fan came in through. The fan's other spend keeps the fan rule.
  C-MN02  a real fan whose join day (or the day before) also had a TEST member join is "low", not "medium": the signup Stacked
          counted may be the test member's.
  A46     (Vincent Dec 1: "the guess are enough, we just need rough estimates") money split by link visitors (stacked_click) is labelled
          "estimate (visitor share), low": it stays at account level (by_account, by_month by_account = model NET) but is never shown
          as traced (traced_* fields and traced_account_pct leave it out; estimate_* fields carry it) and never reaches a Test
          (by_test estimate_net only), a cluster or a Reel.
  MODEL   (PC Claude under Vincent's delegation, Dec 2): all money on a model's own Stacked page counts toward her NET. by_month[m]
          by_model / coverage_* by_model = her accounts' NET + the Telegram seller and channel rows (owner kind "channel") of the
          sales made on HER page (the ledger's creator -> her model page, chat_loop_view.creator_models). The per-account split
          is unchanged and a Test never gets seller or channel money. channel_models names a channel row's model when all its
          money that month came from one model's page."""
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
HEALTH = STATE / "stacked_net_health.json"   # money2-1202: the last read's link-analytics health (unread links keep the last good file)
HELPER = "http://127.0.0.1:8798/net_ledger"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
ICT = ZoneInfo("Asia/Bangkok")
DAILY_FROM = "2026-10-01"
TRACED_FLAG = 0.80                 # Monday NET read flags a week whose NET traced to one account is under this share
CODE = re.compile(r"(?:/l/|[?&]tl=)([A-Za-z0-9]+)")
TEST_TIERS = {"test"}              # a membership tier named "Test" (100-year period): an internal test member, not a real fan
LINK_MAP = STATE / "stacked_link_map.json"   # L04 2026-11-06: owners for links no account row names (a channel, a retired account)
PAID_LINK = "__paid_link__"        # money2-1202 C-MN01: pseudo link code for Stacked paid-link sales
SELLER_ID = "telegram_seller"      # the Telegram seller row (a channel, not an account: no Test, no Reels)
SELLER_LABEL = "Telegram seller (Stacked paid links)"
ESTIMATE_METHODS = {"stacked_click"}   # A46: split by visitor share = estimate, low; account level only, never traced
BASIS_OF = {"exact": "exact", "stacked_signup": "signup_guess", "stacked_click": "visitor_estimate"}
TRACED_BASES = ("exact", "paid_link", "signup_guess")
BASIS_LABEL = {"exact": "exact (a sale carried the link code)",
               "paid_link": "exact (a Stacked paid link: the Telegram seller)",
               "signup_guess": "guess (Stacked signup on the join day)",
               "visitor_estimate": "estimate (visitor share), low",
               "not_traced": "not traced"}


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
        mp = _link_map().get(code)
        if mp and st == "unmapped" and mp.get("owner"):   # L04 2026-11-06 (Vincent: "let handle 2345")
            out[code].update(accounts=[mp["owner"]], status="one", kind=mp.get("kind") or "account",
                             how={mp["owner"]: "link map (" + str(mp.get("decided") or "data") + "): " + str(mp.get("how") or "")})
    return out


def _link_map() -> dict:
    """state/stacked_link_map.json: code -> {owner, label, kind (channel | history | account), how, decided (data | inferred | owner)}."""
    return (_load(LINK_MAP, {}) or {}).get("links") or {}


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
        txs += [{**t, "creator": c.get("creator")} for t in c.get("transactions") or []]   # MODEL: which page sold it
    series = {ln["code"]: {x["day"]: x for x in ln.get("series") or []} for ln in links}
    fans = defaultdict(lambda: {"net": 0.0, "tx": 0, "codes": [], "first_tx": None, "types": set(), "weeks": defaultdict(float),
                                "paid": 0.0})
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
        if t.get("paid_link"):           # C-MN01: this sale belongs to the Telegram seller, not to the fan's entry link
            f["paid"] += float(t.get("net") or 0)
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
    joins, test_joins = defaultdict(int), defaultdict(int)
    for fid, m in members.items():
        j = _ts(m.get("joinedAt"))
        if j and str(m.get("tier") or "").lower() not in TEST_TIERS:
            joins[_day(j)] += 1
        elif j:
            test_joins[_day(j)] += 1     # C-MN02: a test member's signup can be the one Stacked counted
    rows = []
    first_link = min((str(ln.get("createdAt") or "9999") for ln in links), default="9999")
    for fid, f in fans.items():
        m = members.get(fid) or {}
        test = str(m.get("tier") or "").lower() in TEST_TIERS
        join = _ts(m.get("joinedAt"))
        anchor, anchor_kind = (join, "joined") if join else (_ts(f["first_tx"]), "first purchase")
        split, method, conf, why, conf_why = {}, "none", None, "", None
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
                tj = sum(test_joins[d] for d in days) - (1 if test else 0)
                if conf == "medium" and not test and tj > 0:      # C-MN02 (audit part J: the top fan's day had a test join)
                    conf = "low"
                    conf_why = f"a test member joined the same day ({tj}): the signup Stacked counted may be the test member's"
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
                     "method": method, "confidence": conf, "confidence_why": conf_why,
                     "basis": BASIS_OF.get(method, "not_traced"), "paid_link_net": round(f["paid"], 2),
                     "split": {c: round(s, 3) for c, s in split.items()}, "why_no_signal": why or None,
                     "net_by_week": {w: round(v, 2) for w, v in sorted(f["weeks"].items())}})
    rows.sort(key=lambda r: -r["net"])
    return {"fans": rows, "no_buyer": {**no_buyer, "net": round(no_buyer["net"], 2)}, "links": links, "ledger": txs, "members": members}


def _pieces(t: dict, r: dict | None) -> list[tuple]:
    """money2-1202: where one ledger sale's NET goes: [(link code, share, basis)]. A paid-link sale -> the Telegram seller (exact);
    otherwise the fan's own split, with the fan's basis (exact | signup_guess | visitor_estimate)."""
    if t.get("paid_link"):
        return [(PAID_LINK, 1.0, "paid_link")]
    r = r or {}
    b = BASIS_OF.get(r.get("method"), "not_traced")
    return [(c, s, b) for c, s in (r.get("split") or {}).items()]


def _with_seller(owners: dict) -> dict:
    o = dict(owners)
    o[PAID_LINK] = {"name": SELLER_LABEL, "accounts": [SELLER_ID], "archived": [], "status": "one", "kind": "channel",
                    "how": {SELLER_ID: "Stacked marks the sale as made through a paid link (paidLinkId); the Telegram seller sends them"}}
    return o


def _look(m, k):
    if m is None:
        return None
    return m(k) if callable(m) else m.get(k)


def _model_of(o: dict, acct, t: dict, maps) -> str | None:
    """MODEL: a channel row (Telegram seller, Telegram channel) belongs to the model whose Stacked page made the sale; an account to
    the model it is filed under. None = cannot be known (never guessed)."""
    moa, moc = maps
    if o.get("kind") == "channel":
        return _look(moc, str(t.get("creator") or ""))
    return _look(moa, acct)


def _basis_row(d: dict) -> dict:
    return {k: round(d.get(k, 0.0), 2) for k in (*TRACED_BASES, "visitor_estimate", "not_traced")}


def build(data: dict, profiles: list[dict], bridge_codes: dict, tests: list[dict], handles: dict, before: dict | None,
          now: datetime | None = None, posts: list[dict] | None = None, model_of_account=None, model_of_creator=None) -> dict:
    now = now or datetime.now(timezone.utc)
    import net_attribution as NA
    links = [ln for c in data.get("creators") or [] for ln in c.get("links") or []]
    owners = _with_seller(link_owners(links, profiles, bridge_codes))
    a = attribute(data, owners)
    fan_by_id = {r["fan"]: r for r in a["fans"]}
    by_link = defaultdict(lambda: {"net": 0.0, "fans": 0.0})
    by_acct = defaultdict(lambda: {"net": 0.0, "fans": 0.0, "methods": defaultdict(float), "est": 0.0, "basis": defaultdict(float)})
    by_cluster = defaultdict(lambda: {"net": 0.0, "fans": 0.0, "accounts": set()})
    fan_cluster = defaultdict(dict)               # fan -> {cluster: share} (resolved accounts only)
    fan_account = defaultdict(dict)
    by_reel = defaultdict(float)                  # L04 2026-11-06: Reel credit (Test live at the join -> its Reels in the 72 h before)
    # ap1128 (owner D3: Stacked signups are the money truth): NET per Test = NET traced to ONE account while that account's Test was live
    # at the fan's join. Same join as by_cluster (account + time); no finer: shared / unmapped / no-signal NET never reaches a Test.
    by_test = defaultdict(lambda: {"net": 0.0, "fans": 0.0, "account_id": None, "cluster": None, "conf": defaultdict(float),
                                   "est": 0.0})
    tests_by_id = {t.get("id"): t for t in tests or [] if isinstance(t, dict)}
    total = sum(r["net"] for r in a["fans"]) + a["no_buyer"]["net"]
    t_link = t_acct = t_est = 0.0
    conf_net = defaultdict(float)
    basis_net = defaultdict(float)
    for r in a["fans"]:
        join = _ts(r["joined"]) or _ts(r["first_tx"])
        base = r["net"] - r.get("paid_link_net", 0.0)
        pieces = [(c, s, base * s, r["method"], r["confidence"], BASIS_OF.get(r["method"], "not_traced"), s)
                  for c, s in r["split"].items()]
        if r.get("paid_link_net"):       # C-MN01: the Telegram seller's sales; the fan is counted at his entry link, not here
            pieces.append((PAID_LINK, 1.0, r["paid_link_net"], "paid_link", "high", "paid_link", 0.0))
        for code, share, net, method, conf, basis, fan_share in pieces:
            by_link[code]["net"] += net
            by_link[code]["fans"] += fan_share
            t_link += net
            conf_net[conf or "none"] += net
            o = owners.get(code) or {"status": "unmapped", "accounts": []}
            if o["status"] != "one":
                continue
            acct = o["accounts"][0]
            basis_net[basis] += net
            by_acct[acct]["net"] += net
            by_acct[acct]["fans"] += fan_share
            by_acct[acct]["methods"][method] += net
            by_acct[acct]["basis"][basis] += net
            if code != PAID_LINK:
                fan_account[r["fan"]][acct] = fan_account[r["fan"]].get(acct, 0) + share
            t = NA._test_at(tests, acct, join) if code != PAID_LINK else None
            if basis == "visitor_estimate":     # A46: an estimate stays at account level (a Test only sees it as estimate_net)
                t_est += net
                by_acct[acct]["est"] += net
                if t and net:
                    by_test[t["id"]]["est"] += net
                continue
            t_acct += net
            cl = _cluster_label(t)
            by_cluster[cl]["net"] += net
            by_cluster[cl]["fans"] += fan_share
            by_cluster[cl]["accounts"].add(acct)
            fan_cluster[r["fan"]][cl] = fan_cluster[r["fan"]].get(cl, 0) + share
            if t:
                bt = by_test[t["id"]]
                bt["net"] += net
                bt["fans"] += fan_share
                bt["account_id"], bt["cluster"] = acct, cl
                bt["conf"][conf or "none"] += net
            if t and posts:
                for rid, w in NA._reels_at(posts, t, join).items():
                    by_reel[rid] += net * w
    H = dict(handles or {})
    H.setdefault(SELLER_ID, SELLER_LABEL)
    basis_net["not_traced"] = total - t_acct - t_est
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
                         "by_method": {m: round(x, 2) for m, x in v["methods"].items()},
                         "estimate_net": round(v["est"], 2), "traced_net": round(v["net"] - v["est"], 2),
                         "by_basis": {b: round(x, 2) for b, x in v["basis"].items()}} for k, v in by_acct.items()),
                       key=lambda r: -r["net"])
    cl_rows = sorted(({"cluster": k, "net": round(v["net"], 2), "fans": round(v["fans"], 2),
                       "accounts": sorted(H.get(x) or x for x in v["accounts"])} for k, v in by_cluster.items()), key=lambda r: -r["net"])
    problems = [r for r in link_rows if r["owner"] in ("shared", "unmapped") and (r["net_attributed"] or (r["stacked"].get("clicks") or 0)
                                                                                  or (r["stacked"].get("signups") or 0))]
    methods = defaultdict(int)
    for r in a["fans"]:
        methods[r["method"]] += 1
        if r.get("paid_link_net"):
            methods["paid_link"] += 1
    nos = [r for r in a["fans"] if r["method"] == "none"]
    weeks = weekly(a, owners, now)
    maps = (model_of_account, model_of_creator) if (model_of_account is not None or model_of_creator is not None) else None
    windows = coverage_windows(a, owners, links, {p["id"] for p in profiles}, now, maps)
    test_rows = {}
    for tid, v in sorted(by_test.items(), key=lambda x: -x[1]["net"]):
        views = NA._views(tests_by_id.get(tid) or {})
        if not v["account_id"]:
            t0 = tests_by_id.get(tid) or {}
            v["account_id"], v["cluster"] = t0.get("profile_id"), _cluster_label(t0)
        test_rows[tid] = {"net": round(v["net"], 2), "estimate_net": round(v["est"], 2), "fans": round(v["fans"], 2),
                          "account_id": v["account_id"],
                          "account": H.get(v["account_id"]) or v["account_id"],
                          "cluster": v["cluster"], "views": views,
                          "net_per_1m_views": round(v["net"] / views * 1e6, 2) if views else None,
                          "by_confidence": {k: round(x, 2) for k, x in v["conf"].items()}}
    out = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %d %b %H:%M ICT"),
           "source": "Stacked API (official) via the read helper /net_ledger: members, succeeded transactions, tracking-link analytics",
           "rule": "per fan: the Stacked link a fan came in through owns all that fan's spend (subs, PPV, tips)",
           "coverage": {"net_total": round(total, 2), "net_fans": round(total - a["no_buyer"]["net"], 2),
                        "net_traced_link": round(t_link, 2), "net_traced_account": round(t_acct, 2),
                        "net_estimate_account": round(t_est, 2), "net_credited_account": round(t_acct + t_est, 2),
                        "traced_link_pct": _pct(t_link, total), "traced_account_pct": _pct(t_acct, total),
                        "estimate_account_pct": _pct(t_est, total), "by_basis": _basis_row(basis_net),
                        "basis_labels": BASIS_LABEL,
                        "traced_rule": "traced = exact link code, Stacked paid link (Telegram seller) or Stacked signup on the join day "
                                       "(a guess; low when several links or a test member share the day); split by visitor share is an "
                                       "estimate, low: kept at account level, never counted as traced (A46)",
                        "by_confidence": {k: round(v, 2) for k, v in conf_net.items()},
                        "fans": len(a["fans"]), "fans_real": sum(1 for r in a["fans"] if not r["test_member"]),
                        "by_method": dict(methods), "no_buyer_id": a["no_buyer"]},
           "before": before,
           "coverage_label": "coverage = all time (the Stacked ledger since the first sale, Sep 3, before any tracking link existed); "
                             "coverage_since_links = since the first per-account link; coverage_month = this ICT calendar month",
           "coverage_month": windows["month"], "coverage_since_links": windows["since_links"],
           "by_link": link_rows, "by_account": acct_rows, "by_cluster": cl_rows,
           "by_reel": {k: round(v, 2) for k, v in sorted(by_reel.items(), key=lambda x: -x[1]) if k},
           "reel_rule": "a traced fan's NET goes to the Reels their account's live Test posted in the 72 h before the join, by views "
                        "(a model, not a fact); Facebook and channel fans have no Test, so no Reel credit yet",
           "by_test": test_rows,
           "test_rule": "ap1128: NET traced to ONE account while that account's Reel Test was live at the fan's join (account + time, "
                        "the same join as by_cluster); shared, unmapped and no-signal NET never reaches a Test",
           "by_month": monthly(a, owners, maps),
           "month_rule": "ap1128: ICT calendar months from the ledger; credited = the fan's link maps to ONE account (by_account, "
                         "a model's NET); traced = credited minus the visitor-share estimate (A46); a paid-link sale is the Telegram "
                         "seller's (C-MN01); not_traced stays as it is (never spread to an account)",
           "fans": [{k: r[k] for k in ("fan", "member", "test_member", "joined", "first_tx", "net", "tx", "types", "method", "confidence",
                                       "why_no_signal", "net_by_week", "confidence_why", "basis", "paid_link_net")}
                   | {"basis_label": BASIS_LABEL.get(r["basis"], r["basis"]),
                      "links": {(owners.get(c) or {}).get("name") or c: s for c, s in r["split"].items()},
                                                            "accounts": {H.get(x) or x: round(s, 3) for x, s in fan_account[r["fan"]].items()},
                                                            "account_ids": {x: round(s, 3) for x, s in fan_account[r["fan"]].items()},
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
    wk = defaultdict(lambda: {"net": 0.0, "acct": 0.0, "link": 0.0, "est": 0.0})
    for t in a["ledger"]:
        at = _ts(t.get("at"))
        if not at:
            continue
        d = at.astimezone(ICT).date()
        k = (d - timedelta(days=d.weekday())).isoformat()
        net = float(t.get("net") or 0)
        wk[k]["net"] += net
        for code, share, basis in _pieces(t, fan.get(t.get("fan"))):
            wk[k]["link"] += net * share
            if (owners.get(code) or {}).get("status") == "one":
                wk[k]["est" if basis == "visitor_estimate" else "acct"] += net * share
    rows = []
    for k in sorted(wk):
        v = wk[k]
        share = v["acct"] / v["net"] if v["net"] else None
        rows.append({"week_of": k, "net": round(v["net"], 2), "traced_account": round(v["acct"], 2), "traced_link": round(v["link"], 2),
                     "estimate_account": round(v["est"], 2),
                     "traced_pct": None if share is None else round(100 * share, 1),
                     "flag": bool(v["net"] and share is not None and share < TRACED_FLAG)})
    return rows


def coverage_windows(a: dict, owners: dict, links: list[dict], profile_ids: set, now: datetime, maps=None) -> dict:
    """L04 2026-11-06: NET traced to one owner (fan rule) for this ICT month and since the first per-account link. The all-time
    share stays low for good: September sales came before any tracking link existed and can never be traced."""
    fan = {r["fan"]: r for r in a["fans"]}
    loc = now.astimezone(ICT)
    m0 = loc.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    acct_links = [ln for ln in links if (owners.get(ln.get("code")) or {}).get("status") == "one"
                  and any(x in profile_ids for x in (owners.get(ln.get("code")) or {}).get("accounts") or [])]
    s0 = min((t for t in (_ts(ln.get("createdAt")) for ln in acct_links) if t), default=None)

    def cov(start, label):
        net = acct = link = est = 0.0
        by = {}   # models-1111: the NET credited per account in this window (a model's NET = her accounts' NET; A46 estimates kept)
        basis = defaultdict(float)
        bym = defaultdict(float)  # MODEL: her accounts + the seller / channel rows of her Stacked page
        for t in a["ledger"]:
            at = _ts(t.get("at"))
            if not at or (start and at < start):
                continue
            v = float(t.get("net") or 0)
            net += v
            for code, share, b in _pieces(t, fan.get(t.get("fan"))):
                link += v * share
                if (owners.get(code) or {}).get("status") == "one":
                    if b == "visitor_estimate":
                        est += v * share
                    else:
                        acct += v * share
                    basis[b] += v * share
                    _o = ((owners.get(code) or {}).get("accounts") or [None])[0]
                    by[_o] = by.get(_o, 0.0) + v * share
                    if maps:
                        mdl = _model_of(owners.get(code) or {}, _o, t, maps)
                        if mdl:
                            bym[mdl] += v * share
        basis["not_traced"] = net - acct - est
        return {"from_ict": start.astimezone(ICT).strftime("%a %d %b %Y %H:%M ICT") if start else None, "label": label,
                "net": round(net, 2), "traced_account": round(acct, 2), "traced_link": round(link, 2),
                "estimate_account": round(est, 2), "credited_account": round(acct + est, 2), "estimate_account_pct": _pct(est, net),
                "by_basis": _basis_row(basis),
                "traced_account_pct": _pct(acct, net), "traced_link_pct": _pct(link, net),
                "by_account": {str(k): round(x, 2) for k, x in by.items()},
                **({"by_model": {k: round(x, 2) for k, x in bym.items()}} if maps else {})}
    return {"month": cov(m0, "this ICT calendar month"), "since_links": cov(s0, "since the first per-account Stacked link")}


def monthly(a: dict, owners: dict, maps=None) -> dict:
    """ap1128: NET per ICT calendar month from the ledger (all buyers) and the part traced to ONE account, per account. A fan on a
    shared / unmapped link, a fan with no signal and a sale with no buyer id stay in not_traced: never spread to an account."""
    fan = {r["fan"]: r for r in a["fans"]}
    mo = defaultdict(lambda: {"net": 0.0, "acct": 0.0, "est": 0.0, "by": defaultdict(float), "by_est": defaultdict(float),
                              "basis": defaultdict(float), "bym": defaultdict(float), "unassigned": 0.0, "chan": defaultdict(set)})
    for t in a["ledger"]:
        at = _ts(t.get("at"))
        if not at:
            continue
        k = at.astimezone(ICT).strftime("%Y-%m")
        v = float(t.get("net") or 0)
        mo[k]["net"] += v
        for code, share, b in _pieces(t, fan.get(t.get("fan"))):
            o = owners.get(code) or {}
            if o.get("status") == "one" and o.get("accounts"):
                mo[k]["est" if b == "visitor_estimate" else "acct"] += v * share
                mo[k]["by"][o["accounts"][0]] += v * share
                mo[k]["basis"][b] += v * share
                if b == "visitor_estimate":
                    mo[k]["by_est"][o["accounts"][0]] += v * share
                if maps:
                    mdl = _model_of(o, o["accounts"][0], t, maps)
                    if mdl:
                        mo[k]["bym"][mdl] += v * share
                    else:
                        mo[k]["unassigned"] += v * share
                    if o.get("kind") == "channel":
                        mo[k]["chan"][o["accounts"][0]].add(mdl)
    return {k: {"net": round(x["net"], 2), "traced_account": round(x["acct"], 2), "estimate_account": round(x["est"], 2),
                "credited_account": round(x["acct"] + x["est"], 2),
                "not_traced": round(x["net"] - x["acct"] - x["est"], 2),
                "traced_account_pct": _pct(x["acct"], x["net"]), "estimate_account_pct": _pct(x["est"], x["net"]),
                "by_basis": _basis_row({**x["basis"], "not_traced": x["net"] - x["acct"] - x["est"]}),
                "by_account": {acc: round(n, 2) for acc, n in sorted(x["by"].items(), key=lambda y: -y[1])},
                "by_account_estimate": {acc: round(n, 2) for acc, n in sorted(x["by_est"].items(), key=lambda y: -y[1])},
                **({"by_model": {m: round(n, 2) for m, n in sorted(x["bym"].items())},
                    "model_unassigned": round(x["unassigned"], 2),
                    "channel_models": {acc: next(iter(ms)) for acc, ms in sorted(x["chan"].items()) if len(ms) == 1 and None not in ms}}
                   if maps else {})}
            for k, x in sorted(mo.items())}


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


def links_unread(data: dict) -> list[str]:
    """money2-1202: links whose Stacked analytics answered with an error (the helper's read=False). Without their signups and
    visitors every fan would fall to "none" or a visitor estimate, so such a read never replaces the last good file."""
    return [str(ln.get("name") or ln.get("code")) for c in data.get("creators") or [] for ln in c.get("links") or []
            if ln.get("read") is False]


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
    for _code, mp in _link_map().items():   # L04: names for owners that are not account rows (a channel, a retired account)
        if mp.get("owner") and mp.get("label"):
            H.setdefault(mp["owner"], mp["label"])
    prev = _load(OUT, {})
    before = prev.get("before")
    if not before:
        na = _load(STATE / "net_attribution.json", {})
        cov = na.get("coverage") or {}
        before = {"at": na.get("at"), "model": "bio-page click window (v2026-10-25)", "net_total": cov.get("net_total"),
                  "net_attributed": cov.get("net_attributed"), "fans": cov.get("fans"), "by_method": cov.get("by_method"),
                  "traced_pct": _pct(float(cov.get("net_attributed") or 0), float(cov.get("net_total") or 0))}
    tests = [t for t in S.get_campaigns() if isinstance(t, dict)]
    try:
        posts = (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    except Exception:  # noqa: BLE001
        posts = []
    moa = moc = None
    try:   # MODEL (Dec 2): account -> model (models.of_account) and Stacked page -> model (chat_loop_view.creator_models)
        import models as M
        md = M.load()
        memo: dict = {}
        moa = lambda k: memo[k] if k in memo else memo.setdefault(k, M.of_account(k, md))  # noqa: E731
        import chat_loop_view as CLV
        moc = {str(cid): v.get("model") for cid, v in (CLV.creator_models() or {}).items() if isinstance(v, dict)}
    except Exception as exc:  # noqa: BLE001  no model total this read; the account split is unaffected
        moa = moc = None
        print(f"stacked_net: model map not read ({type(exc).__name__}): no by_model this read")
    out = build(data, _profiles(), bridge, tests, H, before, posts=posts, model_of_account=moa, model_of_creator=moc)
    out["card"] = prev.get("card") or {}
    if with_card:
        card(out, dry)
    dd = daily(data)
    fans_d = None
    try:   # L04 2026-11-06: new subscribers / trials / first buyers per ICT day from the same read (core/stacked_fans.py)
        import stacked_fans as SF
        fans_d = SF.build(data, out)
    except Exception as exc:  # noqa: BLE001  the NET read must not fail because of the fan counts
        out["fans_read_error"] = str(exc)[:200]
    unread = links_unread(data)
    if not dry:
        _write(DAILY, dd)                      # the ledger day totals need no link analytics
        if unread:                             # keep the last good per-fan read; say so (readers see its age grow)
            _write(HEALTH, {"at": out["at"], "ok": False, "unread_links": len(unread), "links": unread[:40],
                            "kept_read_at": prev.get("at"),
                            "note": "Stacked tracking-link analytics did not answer for these links: the per-fan read was not "
                                    "written (it would credit fans by missing data); the last good read is kept"})
            out["not_written"] = f"{len(unread)} link analytics not read"
            return out
        _write(OUT, out)
        _write(HEALTH, {"at": out["at"], "ok": True, "unread_links": 0, "links": []})
        if fans_d:
            SF.write(fans_d)
    return out


def compact() -> dict:
    d = _load(OUT, {})
    if not d:
        return {}
    return {"built_ict": d.get("built_ict"), "coverage": d.get("coverage"), "by_account": d.get("by_account"),
            "by_cluster": d.get("by_cluster"), "weeks": (d.get("weeks") or [])[-6:], "card": (d.get("card") or {}).get("id"),
            "coverage_month": d.get("coverage_month"), "coverage_since_links": d.get("coverage_since_links")}


def daily_cached() -> dict:
    return _load(DAILY, {})


AS_NOTE = ("Stacked signups (owner decision D3, Nov 28): each fan's whole spend goes to the account whose Stacked link the fan joined "
           "through; NET per Test = that NET while the Test ran on the account. Shared, unmapped and no-signal NET stays not traced.")


def as_attribution(sn: dict | None = None) -> dict:
    """ap1128: stacked_net in the shape the old net_attribution.json readers expect (coverage.net_total / net_attributed /
    net_unattributed, by_account {id: net}, by_test {id: {net, views, net_per_1m_views}}, by_reel). Read only; a missing or
    half-written file gives empty fields (None), never zeros."""
    d = sn if sn is not None else _load(OUT, {})
    d = d if isinstance(d, dict) else {}
    cov = d.get("coverage") or {}
    tot, tr = cov.get("net_total"), cov.get("net_traced_account")
    return {"at": d.get("at"), "built_ict": d.get("built_ict"), "source": "stacked_net",
            "coverage": {"net_total": tot, "net_attributed": tr,
                         "net_unattributed": round(float(tot) - float(tr), 2) if tot is not None and tr is not None else None,
                         "fans": cov.get("fans"), "by_method": cov.get("by_method") or {}},
            "by_account": {r["account_id"]: r.get("net") for r in d.get("by_account") or [] if isinstance(r, dict) and r.get("account_id")},
            "by_test": {k: {x: v.get(x) for x in ("net", "views", "net_per_1m_views", "account_id", "cluster")}
                        for k, v in (d.get("by_test") or {}).items() if isinstance(v, dict)},
            "by_reel": d.get("by_reel") or {}, "note": AS_NOTE if d else None}


OLD_TRACER_STALE_H = 2.0   # Dec 1 2026: the old tracer wrote hourly; its file 2 h behind stacked_net's read = stopped (retired)
TRACER_RETIRED = "old per-Reel tracer retired Dec 1; one money truth = stacked_net / unit_money / owner_pnl"


def _lag_h(old_at, new_at) -> float | None:
    """Hours the old record's read time is behind the new one's; None = a time missing or unreadable."""
    try:
        a = datetime.fromisoformat(str(old_at).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(new_at).replace("Z", "+00:00"))
        return round((b - a).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return None


def compare(na: dict | None = None, sn: dict | None = None, rd: dict | None = None) -> dict:
    """ap1128: how far the old click model (net_attribution.json) and stacked_net differ, plus the ledger total (revenue_daily.json).
    For the doctor to read (overlap week). Read only. over_10pct: the traced NET differs by more than 10% of stacked_net's.
    Dec 1 2026 (owner): the old per-Reel tracer is retired. An old file that is gone, empty, without a read time or more than
    OLD_TRACER_STALE_H behind stacked_net is not compared: it counts as missing (the doctor then raises nothing) and "skipped" says why."""
    na = na if na is not None else _load(STATE / "net_attribution.json", {})
    sn = sn if sn is not None else _load(OUT, {})
    rd = rd if rd is not None else _load(DAILY, {})
    na, sn, rd = (x if isinstance(x, dict) else {} for x in (na, sn, rd))
    old_at, skipped = na.get("at"), None
    lag = _lag_h(na.get("at"), sn.get("at"))
    if not na.get("coverage"):
        skipped = "the old click model's file is gone or empty"
    elif lag is None or lag > OLD_TRACER_STALE_H:
        skipped = ("the old click model's file has no read time" if lag is None else
                   f"the old click model's file is {lag} h behind stacked_net (over {OLD_TRACER_STALE_H:g} h)")
    if skipped:
        na, skipped = {}, f"{skipped}: {TRACER_RETIRED}"
    nc, sc = na.get("coverage") or {}, sn.get("coverage") or {}
    missing = [k for k, ok in (("net_attribution", bool(nc)), ("stacked_net", bool(sc)), ("revenue_daily", bool(rd.get("days"))))
               if not ok]

    def _f(v):
        try:
            return None if v is None else round(float(v), 2)
        except (TypeError, ValueError):
            return None
    s_tr, n_tr = _f(sc.get("net_traced_account")), _f(nc.get("net_attributed"))
    diff = round(s_tr - n_tr, 2) if s_tr is not None and n_tr is not None else None
    pct = round(100 * abs(diff) / s_tr, 1) if diff is not None and s_tr else None
    s_acc = {r["account_id"]: _f(r.get("net")) for r in sn.get("by_account") or [] if isinstance(r, dict) and r.get("account_id")}
    n_acc = {k: _f(v) for k, v in (na.get("by_account") or {}).items()}
    rows = [{"account_id": k, "stacked_net": s_acc.get(k), "net_attribution": n_acc.get(k),
             "diff": round((s_acc.get(k) or 0) - (n_acc.get(k) or 0), 2)} for k in sorted(set(s_acc) | set(n_acc))]
    rows.sort(key=lambda r: -abs(r["diff"]))
    rd_total = (round(sum(float(x.get("usd") or 0) for x in rd.get("days") or []) + float((rd.get("today_so_far") or {}).get("usd") or 0), 2)
                if rd.get("days") or rd.get("today_so_far") else None)
    return {"stacked_net_at": sn.get("at"), "net_attribution_at": old_at, "missing": missing, "skipped": skipped,
            "traced": {"stacked_net": s_tr, "net_attribution": n_tr, "diff": diff, "diff_pct": pct},
            "total": {"stacked_net_all": _f(sc.get("net_total")), "stacked_net_fans": _f(sc.get("net_fans")),
                      "net_attribution": _f(nc.get("net_total"))},
            "revenue_daily": {"total": rd_total, "from": rd.get("from"), "through": rd.get("through")},
            "by_account": rows, "over_10pct": bool(pct is not None and pct > 10),
            "scopes": "stacked_net_all = every Stacked sale since Sep 3 incl. sales with no buyer id; stacked_net_fans and net_attribution "
                      "= sales with a buyer id; revenue_daily = Stacked ledger from Oct 1 (UTC days). The truth is stacked_net (owner D3)."}


if __name__ == "__main__":
    o = run(dry="--dry" in sys.argv, with_card="--card" in sys.argv)
    print(json.dumps({k: o.get(k) for k in ("built_ict", "coverage", "before", "by_account", "by_cluster", "no_signal", "mapping_problems",
                                             "weeks", "card")}, indent=1, ensure_ascii=False)[:8000])
