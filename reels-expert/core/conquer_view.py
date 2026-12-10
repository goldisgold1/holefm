"""v234 Conquer views CEO / COO / ALL (task_v234; Vincent 2026-10-29 08:28 ICT "theres so many widget on the conquer but i feel like
we need to merge or cut, cause u added the decisiom card is good but is so ugly im tellijg u i need a bird eye view so lets audit what
meeded"; 08:35 ICT "Ok rebuild it build a coo vers for elle as wrll"; 07:16 ICT "i'm a bird of view type of guy i like to see whats
going on like a general and execute on what needed"). Design = the approved v232 draft (C:\\Users\\Administrator\\.holefm\\grok-claude\\v232).

READ-ONLY aggregator for GET /api/conquer/v1/<ceo|coo|all>. Every section is built from real hole.fm state, carries its own data age
("as_of") and refresh period, and its own error (one broken source never blanks the page). Builds run in ONE background thread per
view (single flight); a request gets the last good payload at once (< 1.5 s) and a rebuild starts when the sources' fingerprint
(file mtimes) changed or the payload is older than its TTL. Heavy sources (work planning, market model, test labels) have their own
longer caches. No Test IDs (camp_XXXX) in any visible text: tests are named "account · cluster · date"; ids stay in "ref" fields
the page puts in data-attributes only. Money only per account and cluster, never per Reel. All times ICT."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(1, str(ROOT / "dashboard"))
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
GOAL_NET = 20000.0          # v225/v227 monthly NET goal (system_map f4)
MARGIN_RULE = 50.0          # the 50% margin rule (dash_v2 margin_target)
QUAL_TARGET_DEFAULT = 5
TTL = {"ceo": 20, "coo": 20, "all": 30}
SLOW_TTL = {"wp": 120, "model": 300, "labels": 300, "summary": 30, "agents": 25}
FILES = ("problems.json", "ops_summary.json", "dash_cache.json", "system_map.json", "accounts.json", "autoloop.json", "campaigns.json",
         "warmup.json", "pixel_reader_ingest.json", "work_planning.json", "stacked_net.json", "auto_tests.json", "test_design.json",
         "stories_hold.json", "bonus_channels.json", "fb_feed.json", "production_owner_overrides.json")
SCHEDULE = ROOT / "dashboard" / "assets" / "hole" / "run_schedule.json"
_CAMP = re.compile(r"\bcamp_\d{3,8}\b")
_SHORT = re.compile(r"\(\s*((?:IG|FB) ?\d+)\s*\)", re.I)
_lock = threading.Lock()
_cache: dict = {}            # view -> {"payload", "fp", "at"}
_building: dict = {}         # view -> Thread
_slow: dict = {}             # name -> (at, value)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def _ict(v, fmt="%a %b %-d %H:%M ICT"):
    d = _ts(v) if not isinstance(v, datetime) else v
    return d.astimezone(ICT).strftime(fmt) if d else None


def _load(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {} if default is None else default


def _mtime(name: str):
    try:
        return datetime.fromtimestamp((STATE / name).stat().st_mtime, UTC)
    except OSError:
        return None


def fingerprint() -> str:
    h = hashlib.sha1()
    for f in FILES:
        try:
            h.update(f"{f}:{(STATE / f).stat().st_mtime_ns};".encode())
        except OSError:
            h.update(f"{f}:-;".encode())
    for f in sorted((STATE / "my_reels").glob("*.json")):
        try:
            h.update(f"{f.name}:{f.stat().st_mtime_ns};".encode())
        except OSError:
            pass
    return h.hexdigest()[:16]


def _slowget(name: str, fn):
    hit = _slow.get(name)
    if hit and time.time() - hit[0] < SLOW_TTL.get(name, 60):
        return hit[1]
    v = fn()
    _slow[name] = (time.time(), v)
    return v


def _week(now: datetime):
    d = now.astimezone(ICT)
    start = (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=7)


def plain(text, names: dict | None = None) -> str:
    return _CAMP.sub(lambda m: (names or {}).get(m.group(0)) or "the test", str(text or ""))


def _sec(name: str, refresh_s: int, fn, as_of=None) -> dict:
    """One widget's data: {data, as_of, as_of_ict, refresh_s, error}. A failing source keeps the others."""
    t0 = time.time()
    try:
        data, src_at = fn()
        err = None
    except Exception as exc:  # noqa: BLE001
        data, src_at, err = None, None, f"{type(exc).__name__}: {str(exc)[:200]}"
    at = as_of or _now()   # when this widget was read (stale = this is older than 2x refresh_s)
    src = src_at if isinstance(src_at, datetime) else _ts(src_at)
    return {"name": name, "data": data, "as_of": _iso(at), "as_of_ict": _ict(at, "%H:%M ICT"), "refresh_s": refresh_s,
            "src_as_of": _iso(src), "src_ict": (_ict(src, "%H:%M ICT") if src and (_now() - src) < timedelta(hours=20) else _ict(src, "%b %-d %H:%M")) if src else None,
            "error": err, "ms": int((time.time() - t0) * 1000)}


# ------------------------------------------------------------------------------------------------ shared sources
def _labels() -> dict:
    def get():
        import reel_factory as RF
        j = RF.labels() or {}
        return {k: _CAMP.sub("test", str(v)) for k, v in (j.get("labels") or {}).items()}
    try:
        return _slowget("labels", get)
    except Exception:  # noqa: BLE001
        return {}


def _handle_of(pid: str, reg: dict) -> str:
    p = next((x for x in reg.get("profiles") or [] if isinstance(x, dict) and x.get("id") == pid), None) or {}
    m = _SHORT.search(str(p.get("label") or ""))
    if p.get("platform") == "facebook" and m:
        return m.group(1).replace(" ", "").upper()
    if p.get("ig_handle"):
        return "@" + str(p["ig_handle"]).lstrip("@")
    lab = str(p.get("label") or pid)
    h = re.search(r"@[\w.]+", lab)
    return h.group(0) if h else (m.group(1).replace(" ", "") if m else lab)


def _short(pid: str, reg: dict) -> str:
    p = next((x for x in reg.get("profiles") or [] if isinstance(x, dict) and x.get("id") == pid), None) or {}
    m = _SHORT.search(str(p.get("label") or ""))
    return m.group(1).replace(" ", "").upper() if m else _handle_of(pid, reg)


def _problems() -> list:
    return (_load("problems.json", {}) or {}).get("problems") or []


def _prod_rows() -> list:
    import ops_view as OV
    return OV.production_rows()


def _test_name(t: dict) -> str:
    acct = t.get("account") or ""
    cl = t.get("cluster_id") or t.get("cluster") or ""
    day = _ict(t.get("post_at") or t.get("first_post") or t.get("start"), "%b %-d") or ""
    return " · ".join(x for x in (acct, cl, day) if x)


# ------------------------------------------------------------------------------------------------ CEO widgets
def _posts_rows() -> list:
    return [p for p in (_load("reel_posts.json", {}) or {}).get("posts") or [] if isinstance(p, dict) and p.get("kind") != "bonus"]


def scheduled_posts(now: datetime, hours: int = 48) -> list:
    """Posts Zernio has accepted (or autopost queued) for the next N hours, soonest first: [(time, post)]."""
    out = []
    for p in _posts_rows():
        if p.get("status") in ("scheduled", "queued"):
            t = _ts(p.get("scheduled_for"))
            if t and now <= t <= now + timedelta(hours=hours):
                out.append((t, p))
    return sorted(out, key=lambda x: x[0])


def _decided_this_month(now: datetime) -> tuple:
    mk = now.astimezone(ICT).strftime("%Y-%m")
    n = 0
    for c in (_load("campaigns.json", {}) or {}).get("campaigns") or []:
        d = ((c.get("qualification_read") or {}).get("decision") or {}) if isinstance(c, dict) else {}
        t = _ts(d.get("at")) if isinstance(d, dict) else None
        if t and t.astimezone(ICT).strftime("%Y-%m") == mk:
            n += 1
    mon = now.astimezone(ICT).strftime("%b")
    target = next((g.get("target") for g in (_load("goals_plan.json", {}) or {}).get("goals") or []
                   if g.get("state") == "active" and str(g.get("title") or "").lower().startswith("tests decided")
                   and str(g.get("title") or "").endswith(mon) and g.get("target")), None)
    return n, target


def _decided_by(now: datetime, total):
    """goal-models-1111 part 2: the same decisions as the tile, by the account of each Test."""
    mk = now.astimezone(ICT).strftime("%Y-%m")
    ids = []
    for c in (_load("campaigns.json", {}) or {}).get("campaigns") or []:
        d = ((c.get("qualification_read") or {}).get("decision") or {}) if isinstance(c, dict) else {}
        t = _ts(d.get("at")) if isinstance(d, dict) else None
        if t and t.astimezone(ICT).strftime("%Y-%m") == mk:
            ids.append(c.get("profile_id") or (c.get("profile_ids") or [None])[0] or "?")
    return _by(_count(ids), total)


def _batch_by(total):
    """goal-models-1111 part 2: Production Reels posted, by the account of each Production run."""
    try:
        import goal_models as GM
        pid = {str(a.get("handle") or "").lstrip("@").lower(): a["id"] for m in GM.models() for a in m["accounts"]}
        counts: dict = {}
        for r in _prod_rows():
            k = pid.get(str(r.get("account") or "").lstrip("@").lower()) or "?"
            counts[k] = counts.get(k, 0) + int(r.get("reels_posted") or 0)
        return _by({k: v for k, v in counts.items() if v}, total)
    except Exception:  # noqa: BLE001
        return None


def red_now(now: datetime) -> tuple:
    """The System Tracker's root causes (a red with a red upstream is a symptom and is not listed): what to fix, who fixes it."""
    t = _load("system_tracker.json", {}) or {}
    cz = t.get("causes") or {}
    rows = [{"rank": c.get("rank"), "title": c.get("title"), "face": plain(c.get("face") or ""), "owner": c.get("owner"),
             "explains": c.get("explains"), "clears": plain(c.get("clears") or "")[:220]}
            for c in (cz.get("top") or []) + (cz.get("more") or [])]
    return {"rows": rows, "counts": t.get("counts") or {}, "headline": cz.get("headline"), "built_ict": t.get("generated_ict")}, _mtime("system_tracker.json")


def scoreboard(now: datetime) -> tuple:
    """2026-11-06 (Vincent: "upgrade and arrange and merge thing and delete thing"): NET, margin and cost per $1 NET left this row;
    the Goals banner above shows them from the signed goal, so the page has ONE NET, ONE goal and ONE margin. This row = throughput."""
    st = _stage_build()
    wk = week_plan(now)[0]
    sched = scheduled_posts(now)
    dec_n, dec_t = _decided_this_month(now)
    rn = red_now(now)[0]
    top = (rn["rows"] or [{}])[0]
    tiles = [
        {"key": "posted", "label": "Reels posted this week", "value": wk["posted"], "fmt": "int", "target": wk["planned"],
         "bad": wk["planned"] > 0 and wk["posted"] < wk["expected"], "note": f"of {wk['planned']} planned",
         "flag": (f"Behind plan: {wk['posted']} of {wk['expected']} due by now" if wk["planned"] and wk["posted"] < wk["expected"] else None),
         "source": wk["planned_source"], "by": wk.get("posted_by")},
        {"key": "scheduled", "label": "Posts scheduled, next 48 h", "value": len(sched), "fmt": "int", "target": None, "bad": not sched,
         "note": ("next " + _ict(sched[0][0])) if sched else "nothing queued: check autopost", "source": "Zernio queue (autopost)", "by": _by(_count(p.get("profile_id") for _, p in sched), len(sched))},
        {"key": "qualified", "label": "Accounts qualified", "value": st["summary"].get("qualified_ever"), "fmt": "int",
         "target": st["summary"].get("target") or QUAL_TARGET_DEFAULT, "bad": False, "note": f"of {st['summary'].get('target') or QUAL_TARGET_DEFAULT}, all-time",
         "sub": _stage_sub(st["summary"]), "source": "Account stage (one record)", "by": _qual_by(st)},
        {"key": "decided", "label": "Tests decided this month", "value": dec_n, "fmt": "int", "target": dec_t, "bad": False,
         "note": (f"of {int(dec_t)} planned" if dec_t else "no monthly plan"), "source": "Decisions recorded on Tests", "by": _decided_by(now, dec_n)},
        {"key": "red", "label": "Root causes red", "value": len(rn["rows"]), "fmt": "int", "target": None, "bad": bool(rn["rows"]),
         "note": (f"biggest: {top.get('title')} ({top.get('owner')})" if rn["rows"] else "all clear"), "source": "System Tracker"},
    ]
    return {"tiles": tiles}, _mtime("autoloop.json")


def _count(ids) -> dict:
    out: dict = {}
    for i in ids:
        if i:
            out[str(i)] = out.get(str(i), 0) + 1
    return out


def _qual_by(st: dict):
    """goal-models-1111: the accounts behind 'Accounts qualified', by model. Shown only when they add up to the tile."""
    ids = [a.get("profile_id") for a in st.get("accounts") or [] if a.get("stage") in ("qualified", "stage_a", "stage_b", "production")]
    return _by(_count(ids), (st.get("summary") or {}).get("qualified_ever"))


def _stage_sub(s: dict) -> str:
    b = s.get("by_stage") or {}
    parts = [f"{b.get('production', 0)} Production", f"{b.get('stage_a', 0)} Stage A", f"{b.get('qualifying', 0)} qualifying",
             f"{b.get('not_started', 0)} getting ready"]
    return " · ".join(p for p in parts if not p.startswith("0 "))


_stage_memo: dict = {}


def _stage_build() -> dict:
    hit = _stage_memo.get("v")
    if hit and time.time() - hit[0] < 15:
        return hit[1]
    import account_stage as AS
    v = AS.build(fresh=False) if "fresh" in AS.build.__code__.co_varnames else AS.build()
    _stage_memo["v"] = (time.time(), v)
    return v


# Vincent 2026-11-08: "Stage B is production" -> one Production column (an account still marked stage_b sits in it).
COLS = [("qualifying", "Qualifying"), ("qualified", "Qualified"), ("stage_a", "Stage A"),
        ("production", "Production"), ("failed", "Failed / Replaced")]


def _board_models(cols: dict):
    """goal-models-1111: one line over the stage board: each model and how many of the accounts on it are hers."""
    try:
        import goal_models as GM
        ms = GM.models()
        if not GM.many(ms):
            return None
        import models as M
        d = M.load()
        owner = [M.of_account(i.get("ref"), d) for items in cols.values() for i in items]   # part 2: archived accounts keep their model
        return [{"id": m["id"], "name": m["name"], "launched": m["launched"], "n": sum(1 for o in owner if o == m["id"])} for m in ms]
    except Exception:  # noqa: BLE001
        return None


def stage_board(now: datetime) -> tuple:
    v = _stage_build()
    reg = _load("accounts.json", {})
    names = _labels()
    cols = {k: [] for k, _ in COLS}
    try:
        prod = _prod_rows()
    except Exception:  # noqa: BLE001
        prod = []
    for a in v.get("accounts") or []:
        st = a.get("stage")
        item = {"handle": a.get("handle") or a.get("profile_id"), "ref": a.get("profile_id"), "via": a.get("via"),
                "note": ""}
        if st in ("not_started", "qualifying"):
            item["note"] = "Qualification running" if st == "qualifying" else "getting ready (launch checklist, warm-up)"
            item["handle"] = _short(a.get("profile_id"), reg) if st == "not_started" else item["handle"]
            cols["qualifying"].append(item)
        elif st == "qualified":
            cols["qualified"].append(item)
        elif st == "stage_a":
            tn = names.get(a.get("stage_a_test") or "") or ""
            item["note"] = plain(tn or (a.get("stage_a_cluster") or ""), names)
            cols["stage_a"].append(item)
        elif st in ("stage_b", "production"):
            rows = [r for r in prod if r.get("account") == a.get("handle")]
            ov = [r.get("cluster_id") for r in rows if "override" in str(r.get("via") or "")]
            item["note"] = " · ".join(f"{r.get('cluster_id')} via {'owner override' if 'override' in str(r.get('via') or '') else 'Stage A pass'}"
                                      for r in rows) or (", ".join(a.get("override_cluster_ids") or []) + " via owner override")
            item["override"] = bool(ov or a.get("override_cluster_ids"))
            cols["production"].append(item)
        elif st == "failed_qualification" or (st == "archived" and a.get("replaced")):
            item["note"] = "failed Qualification" + (" · replaced" if a.get("replaced") else "")
            sm = _SHORT.search(str(a.get("handle") or ""))
            item["handle"] = sm.group(1).replace(" ", "").upper() if sm else _short(a.get("profile_id"), reg)
            cols["failed"].append(item)
    try:   # cq-accounts-1111: Reels + views per account, read hourly by the back-plan run (never computed here)
        _acc = {x.get("profile_id"): x for m in (((_load("back_plan.json", {}) or {}).get("offers") or {}).get("models") or [])
                for x in m.get("accounts") or [] if isinstance(x, dict)}
        for _items in cols.values():
            for _it in _items:
                _x = _acc.get(_it.get("ref")) or {}
                _it["reels"], _it["views"] = _x.get("reels"), _x.get("views")
    except Exception:  # noqa: BLE001  the board never fails over two numbers
        pass
    s = v.get("summary") or {}
    return {"columns": [{"key": k, "label": lab, "items": cols[k], "n": len(cols[k])} for k, lab in COLS],
            "qualified_ever": s.get("qualified_ever"), "target": s.get("target"),
            "override_clusters": s.get("override_cluster_ids") or [], "models": _board_models(cols)}, _ts(v.get("as_of")) or now


def _check_models() -> dict:
    """goal-models-1111: the ICP x POS check reads the first model's accounts; another model's check starts at her launch."""
    try:
        import goal_models as GM
        ms = GM.models()
        if not GM.many(ms):
            return {}
        return {"model_name": ms[0]["name"],
                "others": [f"{m['name']}: " + ("her own check is not built yet" if m["launched"] else "starts when she is launched") for m in ms[1:]]}
    except Exception:  # noqa: BLE001
        return {}


def _positioning():
    """pos-widget-1111: positioning so far, per model, from the hourly offer read (state/back_plan.json "offers")."""
    try:
        import positioning_view as PV
        return PV.build((_load("back_plan.json", {}) or {}).get("offers"))
    except Exception:  # noqa: BLE001  the widget never takes the page down
        return None


def model_strip(now: datetime) -> tuple:
    def get():
        import market_desire as MD
        return MD.overview()
    o = _slowget("model", get) or {}
    m = o.get("model") or {}
    conds = [{"label": c.get("label"), "met": bool(c.get("met")), "detail": c.get("detail")} for c in m.get("conditions") or []]
    clusters = [{"cluster": c.get("cluster"), "reach": c.get("reach"), "counted": bool(c.get("counted"))} for c in m.get("clusters") or []]
    return {"status": m.get("status"), "suspected": bool(m.get("suspected")), "days": m.get("days"), "days_needed": 30,
            "clusters_counted": m.get("clusters_counted"), "clusters_needed": 3, "conditions": conds, "clusters": clusters,
            "conditions_met": m.get("conditions_met"), **_check_models(), "positioning": _positioning()}, now


def _wp_tasks() -> list:
    def get():
        import work_planning as WP
        return WP.view(include_all=True).get("all_tasks") or []
    return _slowget("wp", get) or []


def next_strip(now: datetime) -> tuple:
    items = []
    names = _labels()
    for r in _prod_rows():
        if r.get("status") in ("planned", "preparing", "posted"):
            when = r.get("post_at") if r.get("status") != "posted" else r.get("read_at")
            items.append({"at": when, "at_ict": _ict(when), "what": ("Post " if r.get("status") != "posted" else "Read ") + _test_name(r),
                          "est": bool(r.get("post_est") if r.get("status") != "posted" else r.get("read_est"))})
    reg = _load("accounts.json", {})
    real = scheduled_posts(now, hours=72)
    for t, p in real[:4]:   # 2026-11-06: the posts Zernio really has, soonest first
        items.append({"at": _iso(t), "at_ict": _ict(t), "what": f"Post {_handle_of(p.get('profile_id'), reg)} · {str(p.get('ec_id') or '').split('-')[0]}"})
    if real:   # with real posts queued, drop the estimated "Post ..." guesses
        items = [i for i in items if not (i.get("est") and str(i.get("what", "")).startswith("Post "))]
    ops = _load("ops_summary.json", {})
    for t in ops.get("tests") or []:
        if t.get("decide_at") and t.get("id") not in _decided_ids():
            items.append({"at": t["decide_at"], "at_ict": _ict(t["decide_at"]), "what": "Read " + plain(names.get(t.get("id")) or _test_name(t), names)})
    today = now.astimezone(ICT).date().isoformat()
    for t in _wp_tasks():
        if t.get("status") in ("done", "cancelled") or t.get("owner") not in ("ceo", "you"):
            continue
        if re.match(r"^(decision block|sign off|weekly sign-off|decisions today|friday plan|monday report)", str(t.get("title") or ""), re.I) \
                and str(t.get("scheduled_date") or "") >= today:
            items.append({"at": f"{t['scheduled_date']}T03:00:00Z", "at_ict": datetime.fromisoformat(t["scheduled_date"]).strftime("%a %b %-d"),
                          "what": plain(t["title"], names)[:90]})
    items = [i for i in items if i.get("at") and (_ts(i["at"]) or now) >= now - timedelta(hours=12)]
    items.sort(key=lambda i: str(i["at"]))
    return {"items": items[:5]}, now


def _decided_ids() -> set:
    return {c.get("id") for c in (_load("campaigns.json", {}) or {}).get("campaigns") or []
            if isinstance(c, dict) and ((c.get("qualification_read") or {}).get("decision") or {}).get("value")}


def needs_you_box(owner: str, now: datetime) -> tuple:
    import needs_you as NY
    names = _labels()
    box = NY.build(_problems(), owner, names)
    if owner == "coo":
        import checklist_auto as CA
        cl = CA.cached_all()
        box["checklists"] = [{"profile_id": a["profile_id"], "title": a["elle_card"]["title"], "items": a["elle_card"]["items"],
                              "handle": a.get("handle")} for a in cl["accounts"] if a.get("elle_card")]
        box["count"] += len(box["checklists"])
    else:
        coo = NY.build(_problems(), "coo", names)
        box["elle"] = {"count": coo["count"], "blockers": len(coo["blockers"])}
    if not box["count"]:
        box["empty_text"] = "Nothing needs you"
    return box, _mtime("problems.json")


def money_block(now: datetime) -> tuple:
    import stacked_net as SN   # ap1128 (owner D3): the money truth is Stacked signups, not the old click model
    na = SN.as_attribution()
    reg = _load("accounts.json", {})
    camps = (_load("campaigns.json", {}) or {}).get("campaigns") or []
    by_test = na.get("by_test") or {}
    clusters = {}
    for t in camps:
        if not isinstance(t, dict) or t.get("id") not in by_test:
            continue
        sc = t.get("strategy_cluster")
        raw = (sc.get("id") or sc.get("label")) if isinstance(sc, dict) else sc
        import vertical_id as _VID
        cid = _VID.norm_id(raw)
        pid = t.get("profile_id") or (t.get("profile_ids") or [None])[0]
        clusters.setdefault(pid, []).append((cid or "?", float(by_test[t["id"]].get("net") or 0)))
    rows = []
    for pid, net in sorted((na.get("by_account") or {}).items(), key=lambda kv: -float(kv[1] or 0)):
        cl = clusters.get(pid) or []
        rows.append({"account": _handle_of(pid, reg), "ref": pid, "net": round(float(net or 0), 2),
                     "clusters": [{"cluster": c, "net": round(n, 2)} for c, n in cl]})
    cov = na.get("coverage") or {}
    fp = _load("funnel_period_cache.json", {})
    totals = None
    try:
        latest = max(fp.values(), key=lambda v: v[0])[1]
        tt = latest.get("total") or {}
        vals = {x.get("key"): x.get("value") for x in tt.get("steps") or []}
        totals = {"period": (latest.get("period") or {}).get("label"), "views": vals.get("views"), "subs": vals.get("subscribers"),
                  "buyers": vals.get("first_buyers"), "net": tt.get("net"), "posts": tt.get("posts"),
                  "scope": "Production Reels only (pre-Production activity is not counted)"}
    except Exception:  # noqa: BLE001
        totals = None
    al = (_load("autoloop.json", {}) or {}).get("money") or {}
    return {"rows": rows, "net_total": cov.get("net_total"), "net_traced": cov.get("net_attributed"),
            "net_untraced": cov.get("net_unattributed"), "month_net": al.get("net"), "funnel": totals,
            "note": "NET is traced to account and cluster only, never to a single Reel."}, _ts(na.get("at")) or _mtime("stacked_net.json")


_POSTED_BY: dict = {}   # goal-models-1111: the same count as below, kept per account for the split under the tile


def _by(counts: dict, total=None):
    """goal-models-1111: {account id: n} -> one row per model with her accounts (core/goal_models.group). None with one model,
    None when the rows do not add up to the tile's number. Never fails the tile."""
    try:
        import goal_models as GM
        reg = _load("accounts.json", {})
        return GM.group(counts, total, handles={k: _handle_of(k, reg) for k in counts})
    except Exception:  # noqa: BLE001
        return None


def _feeds_posted(start: datetime, end: datetime) -> tuple:
    n, newest = 0, None
    by: dict = {}
    _POSTED_BY.clear()
    _POSTED_BY[(start, end)] = by
    reg = {p.get("id"): p for p in (_load("accounts.json", {}) or {}).get("profiles") or [] if isinstance(p, dict)}
    for f in (STATE / "my_reels").glob("*.json"):
        p = reg.get(f.stem) or {}
        if p.get("archived") or p.get("discarded"):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        u = _ts(d.get("updated_at"))
        newest = max(newest, u) if (newest and u) else (u or newest)
        for r in d.get("reels") or []:
            t = _ts(r.get("published_at")) if isinstance(r, dict) else None
            if t and start <= t < end:
                n += 1
                by[f.stem] = by.get(f.stem, 0) + 1
    return n, newest


def week_plan(now: datetime) -> tuple:
    """Reels posted vs the REAL plan this week (Production plan + Tests posting this week), never account count x pace."""
    start, end = _week(now)
    posted, feed_at = _feeds_posted(start, end)
    planned, src = 0, []
    names = _labels()
    for r in _prod_rows():
        pa = _ts(r.get("post_at"))
        if pa and start <= pa < end + timedelta(days=0) or r.get("status") in ("preparing", "posted"):
            planned += int(r.get("reels_planned") or 0)
            src.append(f"{r.get('cluster_id') or 'Production'} {int(r.get('reels_planned') or 0)}")
    for t in (_load("ops_summary.json", {}) or {}).get("tests") or []:
        fp, lp = _ts(t.get("first_post")), _ts(t.get("last_post"))
        if t.get("status") == "posting" or (fp and fp < end and (not lp or lp >= start)):
            left = max(0, int(t.get("total") or 0) - int(t.get("published") or 0))
            if left:
                planned += left
                src.append(f"{plain(names.get(t.get('id')) or 'Test', names)} {left} left")
    frac = min(1.0, max(0.0, (now - start).total_seconds() / (end - start).total_seconds()))
    expected = int(round(planned * frac))
    batch = [{"name": _test_name(r), "planned": int(r.get("reels_planned") or 0), "posted": int(r.get("reels_posted") or 0),
              "status": r.get("status"), "why": r.get("why")} for r in _prod_rows()]
    return {"posted": posted, "planned": planned, "expected": expected, "week": f"{start:%b %-d} – {(end - timedelta(days=1)):%b %-d}",
            "posted_by": _by(dict(_POSTED_BY.get((start, end)) or {}), posted),
            "planned_source": "Plan: " + (", ".join(src) if src else "no Production or Test Reels planned this week"),
            "posted_source": "Zernio Reels feeds", "batch": batch}, feed_at or now


def week_card(now: datetime) -> tuple:
    wk, at = week_plan(now)
    st = _stage_build()
    s = st.get("summary") or {}
    al = (_load("autoloop.json", {}) or {}).get("money") or {}
    dc = _load("dash_cache.json", {})
    due = dc.get("reads_due") or []
    late = [r for r in due if float(r.get("age_h") or 0) > float(r.get("read_age_h") or 48) + 6]
    bp = sum(b["planned"] for b in wk["batch"])
    bd = sum(b["posted"] for b in wk["batch"])
    krs = [
        {"label": "Reels posted", "actual": wk["posted"], "target": wk["planned"], "expected": wk["expected"], "source": wk["planned_source"],
         "by": wk.get("posted_by")},
        {"label": "Production batch", "actual": bd, "target": bp, "source": "; ".join(f"{b['name']}: {b['posted']}/{b['planned']}" for b in wk["batch"]) or "no batch", "by": _batch_by(bd)},
        {"label": "Reads due, not late", "actual": len(due) - len(late), "target": len(due), "source": "Analyst reads queue (dash cache)"},
        {"label": "Accounts qualified (all-time)", "actual": s.get("qualified_ever"), "target": s.get("target") or QUAL_TARGET_DEFAULT,
         "source": "Account stage (one record)", "by": _qual_by(st)},
    ]
    return {"week": wk["week"], "krs": krs}, at


# ------------------------------------------------------------------------------------------------ COO widgets
def _live_accounts(reg: dict) -> list:
    st = {a.get("profile_id"): a for a in (_stage_build().get("accounts") or [])}
    out = []
    for p in reg.get("profiles") or []:
        if not isinstance(p, dict) or p.get("archived") or p.get("discarded") or p.get("platform") != "instagram":
            continue
        a = st.get(p.get("id")) or {}
        if a.get("stage") == "archived":
            continue
        out.append((p, a))
    return out


def blocked_now(now: datetime) -> tuple:
    import needs_you as NY
    box = NY.build(_problems(), "coo", _labels())
    items = [{"kind": "problem", "title": b["title"], "text": b["what_happened"], "ref": b["id"], "severity": b["severity"],
              "raised_by": b["raised_by"], "asked_ict": b["asked_ict"], "count": b["count"],
              "action": {"kind": "answer", "label": "Mark fixed", "alt": "Still blocked"}} for b in box["blockers"]]
    pix = _pixel()
    if pix.get("level") in ("warn", "bad"):
        items.append({"kind": "pixel", "title": "Pixel reader: " + pix["word"], "text": pix["text"], "action": {"kind": "open", "label": "Open System", "go": "sysmap"}})
    return {"items": items, "count": len(items)}, _mtime("problems.json")


def _pixel() -> dict:
    pr = _load("pixel_reader_ingest.json", {})
    now = _now()
    got = _ts(pr.get("received_at"))
    runs = pr.get("runs") or []
    last = runs[-1] if runs else {}
    age_h = round((now - got).total_seconds() / 3600, 1) if got else None
    stop = last.get("stop_reason")
    level = "ok" if age_h is not None and age_h < 26 and not stop else "warn" if age_h is not None and age_h < 50 else "bad"
    word = "on" if level == "ok" else ("stopped: " + str(stop).replace("_", " ")) if stop else ("no upload in %s h" % age_h if age_h else "no data")
    reads = [r for r in (_ts(u.get("last_read")) for u in pr.get("users") or [] if u.get("last_read")) if r]
    newest = max(reads, default=None)
    if newest and (now - newest).total_seconds() > 48 * 3600:   # 2026-11-06: the phone itself is what matters
        level, word = "bad", f"no phone read for {int((now - newest).total_seconds() // 86400)} days"
    return {"level": level, "word": word, "received_ict": _ict(got), "age_h": age_h,
            "text": f"Newest phone read {_ict(newest) or 'never'}; PC upload {_ict(got) or 'never'}; last run {_ict(last.get('at')) or '-'} read {last.get('reels', 0)} Reels"
                    + (f", stopped ({str(stop).replace('_', ' ')})" if stop else ""),
            "users": [{"account": u.get("account"), "vpn": u.get("vpn"), "exit": u.get("exit_country"), "last_read_ict": _ict(u.get("last_read"))}
                      for u in pr.get("users") or []]}


def account_health(now: datetime) -> tuple:
    reg = _load("accounts.json", {})
    dc = {a.get("profile_id"): a for a in (_load("dash_cache.json", {}) or {}).get("accounts") or []}
    w = _load("warmup.json", {})
    pix = {u.get("profile_id"): u for u in (_load("pixel_reader_ingest.json", {}) or {}).get("users") or []}
    rows = []
    for p, a in _live_accounts(reg):
        pid = p["id"]
        d = dc.get(pid) or {}
        u = pix.get(pid) or {}
        ph = ((w.get("phones") or {}).get(pid) or {}).get("device_user") or u.get("device_user")
        sess = ((w.get("accounts") or {}).get(pid) or {}).get("sessions") or []
        live = [s for s in sess if not s.get("dry_run") and s.get("started_at")]
        wu_on = ((w.get("live") or {}).get(pid) or {}).get("on")
        flags = list(d.get("flags") or [])
        needs = list(d.get("needs_person") or [])
        login = "needed" if any("login" in str(x).lower() for x in needs + flags) else ("ok" if d.get("value") == "ok" else "unknown")
        proxy = ("US" if u.get("exit_country") == "US" else u.get("exit_country")) or (d.get("proxy") or None) or \
            ("VPN on" if any("vpn active" in str((s.get("proxy") or {}).get("summary", "")).lower() for s in live if isinstance(s.get("proxy"), dict)) else None)
        stop = next((s.get("stop_reason") or s.get("status") for s in reversed(live)), None)
        warm = (f"day {max(int(s.get('day') or 0) for s in live)}" + (" (stopped)" if stop == "stopped" else "")) if live else ("on, no session yet" if wu_on else "done" if a.get("stage") in ("production", "stage_a", "qualified") else "off")
        issue = ", ".join(flags + needs) or ("status read due" if d.get("due") else "none")
        rows.append({"account": _short(pid, reg) if a.get("stage") == "not_started" else (a.get("handle") or _handle_of(pid, reg)),
                     "ref": pid, "stage": a.get("stage_label") or a.get("stage"), "phone": f"user {ph}" if ph else "unknown",
                     "login": login, "proxy": proxy or "unknown", "warmup": warm, "issue": issue,
                     "status_ict": _ict(d.get("at")), "bad": bool(flags) or login == "needed"})
    return {"rows": rows, "note": "Replaced or archived accounts are hidden (see Accounts)."}, _mtime("dash_cache.json")


def tasks_by_day(now: datetime) -> tuple:
    today = now.astimezone(ICT).date()
    tom = today + timedelta(days=1)
    names = _labels()
    OWN = {"coo": "Elle", "ceo": "Vincent", "you": "Vincent", "chief": "COS bot", "producer": "Producer", "publisher": "Publisher",
           "analyst": "Analyst", "strategist": "Strategist", "growth": "Growth"}
    days = {today.isoformat(): [], tom.isoformat(): []}
    late = []
    for t in _wp_tasks():
        if t.get("status") in ("done", "cancelled"):
            continue
        sd = str(t.get("scheduled_date") or "")
        o = t.get("owner") or ""
        if o not in ("coo",) and not (o in ("ceo", "you") and re.search(r"\belle\b", str(t.get("title")), re.I)):
            continue
        if re.match(r"^\s*needs vincent", str(t.get("title") or ""), re.I):   # 2026-11-06: Vincent's decision, not Elle's task
            continue
        row = {"title": plain(t.get("title"), names)[:120], "owner": OWN.get(o, o), "ref": t.get("id"), "late": bool(sd and sd < today.isoformat())}
        if sd in days:
            days[sd].append(row)
        elif row["late"]:
            late.append({**row, "day": sd})
    return {"days": [{"date": d, "label": ("Today, " if d == today.isoformat() else "Tomorrow, ") + datetime.fromisoformat(d).strftime("%a %b %-d"),
                      "items": v} for d, v in days.items()], "late": late[:8]}, _mtime("work_planning.json")


def stories(now: datetime) -> tuple:
    import stories as ST
    d = ST.daily_ops() or {}
    hold = d.get("hold") or {}
    held = bool(hold.get("on"))
    rows = []
    for a in d.get("accounts") or []:
        wk = a.get("week") or {}
        rows.append({"account": a.get("handle") or a.get("label"), "today": a.get("today"), "target": a.get("today_target"),
                     "days": [{"date": k, "n": v} for k, v in sorted(wk.items())],
                     "hold": held, "late": (not held) and int(a.get("today_target") or 0) > int(a.get("today") or 0) and now.astimezone(ICT).hour >= 21})
    return {"per_day": d.get("per_day"), "rows": rows, "date": d.get("date"), "held": held,
            "hold_line": (f"On hold since {_ict(hold.get('since'), '%b %-d') or '?'} ({hold.get('by') or 'Vincent'})" if held else None),
            "note": "Grey = held on purpose, not late. Red only if a live plan is missed."}, _mtime("stories_hold.json") or now


def bonus(now: datetime) -> tuple:
    import fb_feed as FF
    import bonus_channels as BC
    b = BC.view(window="month") or {}
    f = FF.queue_view() or {}
    fb = [a for a in b.get("accounts") or [] if a.get("platform") == "facebook" and not a.get("archived")]
    snap = [a for a in b.get("accounts") or [] if a.get("platform") == "snapchat" and not a.get("archived")]
    held = sum(1 for a in fb if a.get("on_hold"))
    flags = f.get("flags") or {}
    return {"fb": {"n": len(fb), "held": held, "net": sum(float(a.get("net") or 0) for a in fb),
                   "line": f"{len(fb)} FB accounts · {held} held" + (f" · NET ${sum(float(a.get('net') or 0) for a in fb):,.0f} this month" if fb else "")},
            "fb_feed": {"on": bool(flags.get("fb_go")), "line": "FB Reels feed: " + ("on" if flags.get("fb_go") else "held (no FB go-ahead yet)"),
                        "blockers": [plain(x)[:140] for x in (f.get("blockers") or [])[:2]]},
            "snap": {"n": len(snap), "line": f"Snapchat: {len(snap)} connected" if snap else "Snapchat: not connected"},
            "note": "Revenue counts inside the account row (Funnel)."}, _ts(b.get("at")) or now


def reads_queue(now: datetime) -> tuple:
    names = _labels()
    dc = _load("dash_cache.json", {})
    rows = []
    for r in dc.get("reads_due") or []:
        rows.append({"what": f"{plain(names.get(r.get('test')) or 'Test', names)} · {r.get('n')} Reels · {int(r.get('read_age_h') or 48)} h read",
                     "due": "now", "late": float(r.get("age_h") or 0) > float(r.get("read_age_h") or 48) + 6})
    done = _decided_ids()
    rows = [r for r, src in zip(rows, [x for x in dc.get("reads_due") or []]) if src.get("test") not in done]
    for t in (_load("ops_summary.json", {}) or {}).get("tests") or []:
        if t.get("decide_at") and t.get("id") not in done:
            rows.append({"what": f"{plain(names.get(t.get('id')) or _test_name(t), names)} · decision read", "due": _ict(t["decide_at"]),
                         "late": (_ts(t["decide_at"]) or now) < now - timedelta(hours=6)})
    for r in _prod_rows():
        if r.get("read_at"):
            rows.append({"what": f"{_test_name(r)} · Production read", "due": _ict(r["read_at"]) + (" (est.)" if r.get("read_est") else ""), "late": False})
    return {"rows": rows[:8], "pixel": _pixel()}, _mtime("dash_cache.json")


# ------------------------------------------------------------------------------------------------ ALL view
SPINE = [("S1", "Productivity: OKR to plan", "goals"), ("S2", "Market intel to model", "market"), ("S3", "Accounts", "accounts"),
         ("S4", "Vertical pick", "market"), ("S5", "Reel factory", "create"), ("S6", "Publish", "myreels"), ("S7", "Analyst reads", "campaigns"),
         ("S8", "Stage A", "campaigns"), ("S9", "Production read (POS; Stage B = Production)", "campaigns"), ("S10", "Production to funnel to money", "funnel"),
         ("S11", "People + system", "sysmap"), ("S12", "Run schedule (ICT)", "sysmap")]
WORD = {"working": "Working", "broken": "Broken", "hold": "On hold", "vincent": "Needs Vincent"}


def spine(now: datetime) -> tuple:
    import system_map as SM
    s = SM.snapshot() or {}
    secs = {x.get("id"): x for x in s.get("sections") or []}
    names = _labels()
    rows = []
    for i, (sid, title, go) in enumerate(SPINE, 1):
        if sid == "S12":
            sched = json.loads(SCHEDULE.read_text(encoding="utf-8")) if SCHEDULE.exists() else {"lanes": []}
            held = [l["title"] for l in sched.get("lanes") or [] if l.get("held")]
            rows.append({"n": i, "id": sid, "title": title, "status": "working", "word": "Static copy", "go": go,
                         "summary": f"{sum(len(l.get('items') or []) for l in sched.get('lanes') or [])} runs in {len(sched.get('lanes') or [])} lanes; held: {len(held)}",
                         "schedule": sched})
            continue
        sec = secs.get(sid) or {}
        nodes = sec.get("nodes") or []
        bad = [n for n in nodes if n.get("status") in ("broken", "vincent")]
        st = sec.get("status") or ("broken" if bad else "working")
        if bad:
            summ = "; ".join(plain(str(n.get('text') or n.get('waiting') or n.get('label') or ''), names).replace("\n", " ")[:120] for n in bad[:2])
        else:
            summ = f"All {len(nodes)} checks working" if nodes else "No checks"
        rows.append({"n": i, "id": sid, "title": title, "status": st, "word": WORD.get(st, st), "go": go, "summary": summ[:240],
                     "nodes": [{"label": plain(n.get("label"), names)[:80], "status": n.get("status"), "owner": n.get("owner"),
                                "text": plain(n.get("text"), names)[:160]} for n in nodes][:14],
                     "counts": {k: sum(1 for n in nodes if n.get("status") == k) for k in ("working", "broken", "hold", "vincent")}})
    return {"rows": rows, "counts": s.get("counts"), "stale": s.get("stale")}, _ts(s.get("built_at")) or now


def problems_lists(now: datetime) -> tuple:
    import needs_you as NY
    names = _labels()
    ps = _problems()
    out = {}
    for o in ("ceo", "coo"):
        b = NY.build(ps, o, names)
        out[o] = {"blockers": b["blockers"], "decisions": b["decisions"], "count": b["count"], "rewrite_n": b["rewrite_n"]}
    rw = NY.build(ps, "ceo", names)["needs_rewrite"] + NY.build(ps, "coo", names)["needs_rewrite"]
    return {"lists": out, "needs_rewrite": rw, "needs_rewrite_n": len(rw)}, _mtime("problems.json")


# ------------------------------------------------------------------------------------------------ top bar
def topbar(now: datetime) -> dict:
    """Overall freshness + ONE health line (only exceptions listed)."""
    def get():
        import dash_v2 as D2
        return D2.summary() if hasattr(D2, "summary") else {}
    try:
        s = _slowget("summary", get) or {}
    except Exception:  # noqa: BLE001
        s = {}
    agents = s.get("agents") or []
    bots = [a for a in agents if a.get("key") not in ("reader",)]
    try:   # 2026-11-07: count from the Agents now rows (summary + wake-up answers), so the chip and the strip agree
        rows = [{"label": r["label"], "status": r["status"]} for r in (_slowget("agents", lambda: agents_now(now))[0] or {}).get("rows") or []
                if r.get("key") != "reader"]
        bots = rows or bots
    except Exception:  # noqa: BLE001
        pass
    ok = [a for a in bots if a.get("status") in ("working", "idle", "paused")]
    bad = [a for a in bots if a not in ok]
    pix = _pixel()
    # 2026-11-06c: short chip labels so the one-row top bar never cuts them ("Server O"); the full words go in the hover title
    pshort = re.sub(r"no phone read for (\d+) days?", r"no read \1 d", str(pix["word"]))
    chips = [{"label": f"Bots {len(ok)}/{len(bots)} on time" if bots else "Bots: no data", "level": "ok" if not bad else "warn",
              "title": f"Bots on time: {len(ok)} of {len(bots)}", "exceptions": [f"{a.get('label')}: {a.get('status')}" for a in bad][:4]},
             {"label": "Pixel " + pshort, "level": pix["level"], "title": "Pixel reader: " + str(pix["word"])}]
    dc = _load("dash_cache.json", {})
    failed = [u for u in (dc.get("systemd") or []) if isinstance(u, dict) and u.get("active") in ("failed",)]
    chips.append({"label": "Server OK" if not failed else f"Server: {len(failed)} unit(s) failed", "level": "ok" if not failed else "bad",
                  "exceptions": [u.get("unit") or u.get("name") for u in failed][:3]})
    ap = (_load("autopost.json", {}) or {}).get("last") or {}
    apt = _ts(ap.get("at"))
    if apt:   # 2026-11-06: autopost captions + queues finished Reels every 15 min
        late = (now - apt).total_seconds() > 40 * 60
        nsch = len(scheduled_posts(now))
        chips.append({"label": f"Autopost {'late' if late else 'on'} · {nsch} in 48 h",
                      "title": f"Autopost {'is late' if late else 'is on'}: it captions and queues finished Reels every 15 min; {nsch} posts scheduled in the next 48 h",
                      "level": "warn" if late or ap.get("errors") else "ok", "exceptions": [str(e.get("error"))[:60] for e in ap.get("errors") or []][:2]})
    if s.get("mode") and s["mode"].get("autopilot_on") is False:
        chips.append({"label": "Autopilot off", "level": "warn"})
    return {"chips": chips, "health_text": (s.get("health") or {}).get("text")}


# ------------------------------------------------------------------------------------------------ ALL: Agents now
# [PC Claude 2026-11-07] Vincent: "are the all conquer dashboard show me whats happening in the dashboard and what the agent is
# doin? How do we have a birdeye view" -> "Yes, build it". One row per agent on ALL: status word, what it did last, what's next,
# open items, and the reason when it is down / late / stuck. Data = dash_v2.summary() (the same 20 s answer the top bar uses)
# merged with state/wake_items.json: the summary only sees card / heartbeat writes, so a bot that answered a wake-up today could
# still read "no write yet"; and Rosie + Story Maker are woken by hole.fm but are not in the summary at all. Read-only.
AG_WORD = {"working": "Working", "idle": "Idle", "late": "Late", "stuck": "Stuck", "down": "Down", "paused": "Paused", "unknown": "No data"}
AG_RANK = {"down": 0, "stuck": 1, "late": 2, "working": 3, "idle": 4, "paused": 5, "unknown": 6}
AG_BOTS = ("chief", "strategist", "producer", "publisher", "analyst", "growth")
AG_WAKE_ONLY = (("rosie", "Rosie"), ("story_maker", "Story Maker"), ("carousel_maker", "Carousel Maker"), ("image_producer", "Image Producer"))
AG_MACHINES = ("planner", "worker", "reader")
AG_OPEN = ("ready", "woken", "acked", "held")


def _summary() -> dict:
    def get():
        import dash_v2 as D2
        return D2.summary() if hasattr(D2, "summary") else {}
    return _slowget("summary", get) or {}


_PID = re.compile(r"\b(?:ig|fb|tt|sc)_zernio_[0-9a-f]{6,}\b")
_PIDN: dict = {}


def _cutw(s, n: int = 120) -> str:
    s = re.sub(r"\s+", " ", plain(s)).strip()
    if _PID.search(s):   # profile ids -> @handle / IG12 (Vincent never reads ids)
        if time.time() - _PIDN.get("t", 0) > 300:
            _PIDN.update(t=time.time(), reg=_load("accounts.json", {}))
        s = _PID.sub(lambda m: _handle_of(m.group(0), _PIDN.get("reg") or {}), s)
    if len(s) <= n:
        return s
    c = s[:n - 1]
    sp = c.rfind(" ")
    return (c[:sp] if sp > n * 0.6 else c).rstrip(" ,;:-(/") + "…"


def _wlabel(i: dict) -> str:
    return str(i.get("label") or str(i.get("event") or "a wake-up").replace("_", " "))


def _wake_by_bot() -> tuple:
    """{bot: {last_at, last_text, open: [items, newest-first in-progress then oldest ready], wake}} from wake_items.json.
    "Last" counts only the bot's own answers (last_ack / acked_at), never an item hole.fm closed by itself."""
    d = _load("wake_items.json", {}) or {}
    items = d.get("items") or []
    items = list(items.values()) if isinstance(items, dict) else items
    out = {}
    for i in items:
        if not isinstance(i, dict) or not i.get("bot"):
            continue
        b = out.setdefault(i["bot"], {"last_at": None, "last_text": None, "open": []})
        la = i.get("last_ack") if isinstance(i.get("last_ack"), dict) else {}
        at = _ts(la.get("at") or i.get("acked_at"))
        if at and (b["last_at"] is None or at > b["last_at"]):
            st = la.get("state") or i.get("state")
            verb = "Finished" if st == "done" else ("Skipped" if st == "skipped" else "Picked up")
            note = str(la.get("note") or "").strip()
            b["last_at"], b["last_text"] = at, f"{verb}: {_wlabel(i)}" + (f" ({note})" if note else "")
        if i.get("state") in AG_OPEN:
            b["open"].append(i)
    for b in out.values():   # in progress (woken / acked) first, then the oldest waiting
        b["open"].sort(key=lambda i: (0 if i.get("state") in ("woken", "acked") else 1, str(i.get("ready_since") or i.get("created_at") or "")))
    return out, d.get("bots") or {}


def _wake_fail(cfg: dict) -> str | None:
    if not cfg:
        return None
    if cfg.get("enabled") is False:
        return "wake-ups are turned off for this bot"
    if cfg.get("key_invalid"):
        return "hole.fm can't wake it: its wake key is not valid"
    if cfg.get("failing"):
        return f"hole.fm can't wake it: the last {cfg.get('fail_streak') or 'few'} wake-ups failed" + (f" (error {cfg['last_error_code']})" if cfg.get("last_error_code") else "")
    return None


def agents_now(now: datetime) -> tuple:
    s = _summary()
    by = {a.get("key"): a for a in s.get("agents") or [] if isinstance(a, dict)}
    wk, cfg = _wake_by_bot()
    try:
        import dash_v2 as D2
        silent = D2._wake_silence(now) if hasattr(D2, "_wake_silence") else {}
    except Exception:  # noqa: BLE001
        silent = {}
    rows, never = [], []

    def row(key, label, group, status, why, last_at, last_text, nxt, open_n, open_title, detail):
        la = _ts(last_at)
        return {"key": key, "label": label, "group": group, "status": status if status in AG_WORD else "unknown",
                "word": AG_WORD.get(status, "No data"), "why": _cutw(why, 200) if why else None,
                "last_text": _cutw(last_text) if last_text else None, "last_at": _iso(la), "last_ict": _ict(la),
                "next_text": _cutw(re.sub(r"^\s*next:\s*", "", str(nxt), flags=re.I)) if nxt else None, "open_n": open_n, "open_title": open_title, "detail": detail}

    for k in AG_BOTS:
        a = by.get(k)
        w = wk.get(k) or {"last_at": None, "last_text": None, "open": []}
        if not a:
            continue
        st, why = a.get("status") or "unknown", a.get("why")
        last = a.get("last") or {}
        l_at, l_txt = _ts(last.get("at")), last.get("text")
        if w["last_at"] and (l_at is None or w["last_at"] > l_at):   # a wake-up answer is newer than the last card write
            l_at, l_txt = w["last_at"], w["last_text"]
        if l_at and st in ("unknown", "idle"):
            age = (now - l_at).total_seconds()
            if age <= 900:
                st, why = "working", None
            elif st == "unknown" and age <= 48 * 3600:
                st, why = "idle", None
        fail = _wake_fail(cfg.get(k) or {})
        if fail and st not in ("down", "stuck"):
            st, why = "down", fail
        plan = a.get("plan") or {}
        nx = a.get("next") or {}
        wo = w["open"]
        cand = [("Working on: " + str((plan.get("now") or {}).get("title"))) if isinstance(plan.get("now"), dict) and plan["now"].get("title") else None,
                (_wlabel(wo[0]) if wo and wo[0].get("state") in ("woken", "acked") else None),
                (nx.get("what") if nx.get("at") else None),
                (_wlabel(wo[0]) if wo else None),
                ((plan.get("next") or [{}])[0] or {}).get("title")]
        nxt = next((c for c in cand if c), None) or "Nothing queued: waits for a wake-up"
        cards, wakes = int(a.get("open_n") or 0), len(wo)
        rows.append(row(k, a.get("label") or k, "bot", st, why, l_at, l_txt, nxt, cards + wakes,
                        f"{cards} open card{'s' if cards != 1 else ''} · {wakes} wake-up{'s' if wakes != 1 else ''} waiting", "team"))
    for k, label in AG_WAKE_ONLY:
        w, c = wk.get(k), cfg.get(k) or {}
        if not w and not c.get("last_wake_at"):
            never.append(label)   # configured, but hole.fm has never sent it a wake-up: no row, one line under the list
            continue
        w = w or {"last_at": None, "last_text": None, "open": []}
        wo = w["open"]
        if _wake_fail(c):
            st, why = "down", _wake_fail(c)
        elif silent.get(k):
            st, why = "down", silent[k]
        elif w["last_at"] and (now - w["last_at"]).total_seconds() <= 900:
            st, why = "working", None
        elif w["last_at"]:
            st, why = "idle", None
        else:
            st, why = "unknown", "woken by hole.fm but has never answered"
        wa = _ts((c.get("would") or {}).get("at"))
        nxt = (_wlabel(wo[0]) if wo else None) or (f"Next wake-up {_ict(wa, '%H:%M ICT')}" if wa and wa > now else "Nothing queued: waits for a wake-up")
        rows.append(row(k, label, "bot", st, why, w["last_at"], w["last_text"], nxt, len(wo),
                        f"{len(wo)} wake-up{'s' if len(wo) != 1 else ''} waiting", "wakes"))
    for k in AG_MACHINES:
        a = by.get(k)
        if not a:
            continue
        last = a.get("last") or {}
        rows.append(row(k, a.get("label") or k, "machine", a.get("status") or "unknown", a.get("why"), last.get("at"), last.get("text"),
                        (a.get("next") or {}).get("what"), None, None, "team"))
    order = {k: i for i, k in enumerate(AG_BOTS + tuple(k for k, _ in AG_WAKE_ONLY) + AG_MACHINES)}
    rows.sort(key=lambda r: (r["group"] != "bot", r["status"] not in ("down", "stuck", "late"), AG_RANK.get(r["status"], 9), order.get(r["key"], 99)))
    bots = [r for r in rows if r["group"] == "bot"]
    bad = [r for r in rows if r["status"] in ("down", "stuck", "late")]
    return {"rows": rows, "never_woken": never,
            "counts": {"bots": len(bots), "working": sum(1 for r in rows if r["status"] == "working"), "bad": len(bad),
                       "down": sum(1 for r in rows if r["status"] == "down")},
            "source": "Live summary (cards, heartbeats, jobs) + hole.fm wake-ups"}, _ts(s.get("as_of")) or now


# ------------------------------------------------------------------------------------------------ build + cache
def build(view: str) -> dict:
    now = _now()
    t0 = time.time()
    if view == "ceo":
        w = {"scoreboard": _sec("scoreboard", 60, lambda: scoreboard(now)),
             "stages": _sec("stages", 30, lambda: stage_board(now)),
             "model": _sec("model", 300, lambda: model_strip(now)),
             "next": _sec("next", 120, lambda: next_strip(now)),
             "needs": _sec("needs", 10, lambda: needs_you_box("ceo", now)),
             "red": _sec("red", 60, lambda: red_now(now)),
             "money": _sec("money", 300, lambda: money_block(now)),
             "week": _sec("week", 120, lambda: week_card(now)),
             "birdseye": _sec("birdseye", 300, lambda: (__import__("birdseye").get(), None)),
             "ceo6": _sec("ceo6", 300, lambda: (__import__("ceo_cards").get(), None))}   # ceo-cards-1111: six CEO questions, never waits   # birdseye-1111: never waits, None until the first build
    elif view == "coo":
        w = {"blocked": _sec("blocked", 10, lambda: blocked_now(now)),
             "inbox": _sec("inbox", 10, lambda: needs_you_box("coo", now)),
             "health": _sec("health", 60, lambda: account_health(now)),
             "tasks": _sec("tasks", 120, lambda: tasks_by_day(now)),
             "stories": _sec("stories", 300, lambda: stories(now)),
             "bonus": _sec("bonus", 300, lambda: bonus(now)),
             "reads": _sec("reads", 60, lambda: reads_queue(now))}
    else:
        w = {"problems": _sec("problems", 10, lambda: problems_lists(now)),
             "red": _sec("red", 60, lambda: red_now(now)),   # 2026-11-06b: ALL shows the root causes too
             "agents": _sec("agents", 30, lambda: _slowget("agents", lambda: agents_now(now))),   # 2026-11-07: Agents now strip
             "spine": _sec("spine", 300, lambda: spine(now))}
    try:   # lanes-1111: with 2+ launched models every account row says whose it is (core/model_kpis.tag_rows)
        import model_kpis as _MK
        _MK.tag_rows(w)
    except Exception:  # noqa: BLE001  a card never blanks because of the tag
        pass
    return {"view": view, "built_at": _iso(now), "built_ict": _ict(now, "%H:%M ICT"), "date_ict": _ict(now, "%a %b %-d"),
            "widgets": w, "top": topbar(now), "build_ms": int((time.time() - t0) * 1000), "schema": "conquer.v1"}


def _run(view: str, fp: str):
    try:
        p = build(view)
        with _lock:
            _cache[view] = {"payload": p, "fp": fp, "at": time.time(), "etag": f'W/"cq-{view}-{fp}-{int(time.time())}"'}
    finally:
        with _lock:
            _building.pop(view, None)


def get(view: str, wait_s: float = 1.2) -> dict:
    """Last good payload at once; rebuild in the background (single flight) when sources changed or TTL passed."""
    if view not in TTL:
        view = "ceo"
    fp = fingerprint()
    with _lock:
        c = _cache.get(view)
        need = not c or c["fp"] != fp or time.time() - c["at"] > TTL[view]
        th = _building.get(view)
        if need and not th:
            th = threading.Thread(target=_run, args=(view, fp), daemon=True, name=f"conquer-{view}")
            _building[view] = th
            th.start()
    if not c:   # cold process: warm the other two views too, so a view switch is instant
        for o in TTL:
            with _lock:
                if o != view and o not in _cache and o not in _building:
                    t2 = threading.Thread(target=_run, args=(o, fp), daemon=True, name=f"conquer-{o}")
                    _building[o] = t2
                    t2.start()
    if not c and th:
        th.join(wait_s)
        with _lock:
            c = _cache.get(view)
    if not c:
        return {"view": view, "building": True, "etag": None, "payload": None}
    return {"view": view, "building": bool(_building.get(view)), "etag": c["etag"], "payload": c["payload"]}


def checklists() -> dict:
    import checklist_auto as CA
    return CA.all_accounts()


if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else "ceo"
    print(json.dumps(build(v), indent=1, ensure_ascii=False, default=str))
