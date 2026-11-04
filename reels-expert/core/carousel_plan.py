"""v245 weekly carousel plan + AUTOMATIC pick over the CAROUSEL cluster registry (task_v245 + AMENDMENT 21:15 ICT, COS 2026-10-29).
Owner words, Vincent (CEO), 2026-10-29 ICT (verbatim in OWNER_WORDS below):
  21:04 "...elle need to handle carousels every week , base on kpis and okr but u need to make 3 of them maybe build a new bot name
        carousesl maker , tell her to train the bot how to make carousesl through rosie and it only"
  21:05 "...have claude build the webhook , so events call it to make carousels as well , strategist also choose carousels cluster
        for the week workout with elles to finish it"      21:06 "No like how do i make it auto pick?"
  21:07 "Elles also in charge of the branding accoridng to our brand core and positioning ..."
  21:15 "cluster arent the same on reels and carousels , carousesl and reel cluster r different and we dont make Hook Text on
        carousesl we are making girls caorusels so its either selife or someshti idk gotta see from the market"
COS decision: the pick is AUTOMATIC; Elle (COO) reviews / edits with a brand check; it auto-confirms if she does not.

Two state files, written only here as root (the reels-carousel-plan timer and the 1-minute wake tick), 0644 so the hole-mcp read worker
reads them; never the Reel cluster files (cluster_intelligence / market_desire / campaigns stay untouched):
  state/carousel_clusters.json  the CAROUSEL cluster registry (own ids CC1, CC2 ...; a Reel cluster id like C2 / NC1 is refused):
                                format-based clusters found from the market (the Strategist proposes with source carousels + a market
                                score; ONLY Elle via Rosie confirms / edits / retires, with a brand check against Brand Core + POS).
                                A desire tag from the shared bank is optional. Seeded with 3 examples (status proposed, no sources).
  state/carousel_plan.json      one plan per ISO week (Mon-Sun ICT), Elle's training store, the Analyst's audits, linked jobs.

  pick     eligible = CONFIRMED carousel clusters only. Ranked by carousel NET (none attributable to carousel posts yet), then KPIs from
           carousel posts (reach, saves, sends, views), then the Strategist's market score (said so in "why" while a cluster has no
           data). 3 carousels per active account (Production, not archived / retired / held), over 2+ clusters when 2+ exist. No
           confirmed cluster = the plan says "no confirmed carousel clusters" with NO items (nothing invented); the Strategist is woken
           for market research and Elle (one Rosie item) for confirmation; the first tick after a confirmation fills the plan.
  confirm  proposed -> Strategist proposals (never over Elle's edits) -> Elle confirms with a brand check or edits (elle_edited wins)
           -> or auto_confirmed at the deadline (Mon 23:59 ICT; a plan made mid-week: end of that day), "auto, not reviewed by Elle".
  re-run   a desire bank change touches only clusters WITH a desire tag: a flag + diff for the Strategist / Elle, never applied.
  slides   girl photo carousels (selfies / photo dumps, style from the market) with NO text on any slide, ever: no hook text anywhere,
           overlay text found = redo. Captions go in the post caption only.
  roles    commands arrive as wake_ack notes (core/wake_dispatch.ack, the existing ops_update tool): only the bot the wake went to can
           ack it. Rosie (Elle's words): CONFIRM / EDIT / DROP / ADD / TRAIN / CLUSTER_CONFIRM / CLUSTER_EDIT / CLUSTER_RETIRE;
           Strategist: PROPOSE / CLUSTER_PROPOSE; Analyst: AUDIT (the only scorer); Carousel Maker: SUBMIT. Others refused + logged.

  python3 core/carousel_plan.py tick [--dry]       timer: seed, create / catch up / fill, link jobs, auto-confirm, re-run
  python3 core/carousel_plan.py show               plan + registry (no secrets, no Test ids)
  python3 core/carousel_plan.py cmd <bot> "<line>" --by "..."   COS route for the same commands (Rosie lines need Elle's words)"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("CP_STATE_DIR") or ROOT / "state")
STORE = STATE / "carousel_plan.json"
CLUSTERS = STATE / "carousel_clusters.json"
LOCK = STATE / ".carousel_plan.lock"
BRIDGE_DB = Path(os.environ.get("CP_BRIDGE_DB") or "/var/lib/dot-bridge/queue.sqlite")
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
TARGET = 3                          # Vincent 21:04 "u need to make 3 of them": 3 carousels per active account per week
PICK_HOUR = 8                       # Monday 08:00 ICT, after the Monday 07:45 ICT NET read
CONFIRMED = ("confirmed", "auto_confirmed", "elle_edited")
CAMP = re.compile(r"\bcamp_\d+\b")
REEL_ID = re.compile(r"^N?C\d+$", re.I)        # Reel cluster ids (C1 ... C11, NC1 ...): never a carousel cluster
CC_ID = re.compile(r"^CC\d{1,3}$")
FORMAT = re.compile(r"^[a-z0-9_]{3,40}$")
RESEARCH_DAYS = 30                  # Strategist research due when < 2 confirmed clusters or none refreshed in 30 days
MIN_CONFIRMED = 2
OWNER_WORDS = [
    {"at_ict": "2026-10-29 21:04", "by": "Vincent", "text": "Oh btw we forgot about Carousesl , elle need to handle carousels every week , base on kpis and okr but u need to make 3 of them maybe build a new bot name carousesl maker , tell her to train the bot how to make carousesl through rosie and it only"},
    {"at_ict": "2026-10-29 21:05", "by": "Vincent", "text": "In the mean timee have claude build the webhook , so events call it to make carousels as well , strategist also choose carousels cluster for the week workout with elles to finish it"},
    {"at_ict": "2026-10-29 21:06", "by": "Vincent", "text": "No like how do i make it auto pick?"},
    {"at_ict": "2026-10-29 21:07", "by": "Vincent", "text": "Elles also in charge of the branding accoridng to our brand core and positioning , so it pick any carousels cluster that communicates a desires same as reels how do we make this"},
    {"at_ict": "2026-10-29 21:15", "by": "Vincent", "text": "cluster arent the same on reels and carousels , carousesl and reel cluster r different and we dont make Hook Text on carousesl we are making girls caorusels so its either selife or someshti idk gotta see from the market"},
]
EXAMPLES = [("selfie_dumps", "Selfie dumps", "Several casual phone selfies of her in one post, everyday settings."),
            ("mirror_selfies", "Mirror selfies", "Mirror shots on her phone: outfit, room, gym or lift mirror."),
            ("photo_dumps", "Photo dumps", "A mixed 'week in photos' set: her, places, small moments.")]
HOW = ("Commands go in the ops_update wake_ack note of a wake sent to you, one per line 'VERB key=value | text' (quote values with "
       "spaces: name='Mirror selfies'). Rosie (Elle's words only): CONFIRM brand=pass, EDIT item= cluster=CCn desire=, DROP item=, "
       "ADD cluster=CCn count=, TRAIN | material (or link=), CLUSTER_CONFIRM id=CCn brand=pass, CLUSTER_EDIT id=CCn name= format= "
       "desire=, CLUSTER_RETIRE id=CCn. Strategist: PROPOSE add|remove|swap, CLUSTER_PROPOSE name= format= score=0-100 [desire=] "
       "source=<url>;@account;views:N,likes:N;YYYY-MM-DD (repeat source=; id=CCn adds to a proposal) | how the score was computed. "
       "Analyst: AUDIT job= identity= brand= realism= cluster= slides= overlay=none|found verdict=. Carousel Maker: SUBMIT item= job=. "
       "Rosie (Elle's link) / Strategist: SOURCE link=https://www.instagram.com/p/<code>/ | words (v246: a carousel / photo post for "
       "carousels.sources). "
       "No text on slides, ever. Applied within 1 minute; others are refused and logged.")
BC_SECTIONS = ["voice", "wardrobe", "world", "expressions", "always_never"]               # BC card fields a carousel must follow
POS_SECTIONS = ["persona", "viewer_value", "she_is_not", "control_format", "proof_signals"]  # POS card fields a carousel must follow
AUDIT_CHECKS = ("identity", "brand", "realism", "cluster")


class Refused(ValueError):
    """A command the caller may not run (role) or that breaks a rule. Logged."""


# ------------------------------------------------------------------ time
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def week_of(now: datetime) -> str:
    """ISO week key = the Monday (ICT) date."""
    x = now.astimezone(ICT).date()
    return (x - timedelta(days=x.weekday())).isoformat()


def week_start(week: str) -> datetime:
    return datetime.fromisoformat(week).replace(tzinfo=ICT)


def ict(d: datetime | None, fmt: str = "%a %d %b %H:%M ICT") -> str:
    return d.astimezone(ICT).strftime(fmt) if d else "—"


def clean(s) -> str:
    return CAMP.sub("a test", str(s or ""))


# ------------------------------------------------------------------ stores
def _empty() -> dict:
    return {"v": 1, "plans": {}, "training": {"rev": 0, "items": []}, "audits": {}, "jobs": {}, "log": [], "updated_at": None}


def _empty_reg() -> dict:
    return {"v": 1, "next": 1, "clusters": {}, "history": [], "seeded": None, "updated_at": None}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _load(STORE, None)
    base = _empty()
    if isinstance(d, dict) and d.get("v") == 1:
        base.update(d)
    return base


def load_registry() -> dict:
    d = _load(CLUSTERS, None)
    base = _empty_reg()
    if isinstance(d, dict) and d.get("v") == 1:
        base.update(d)
    return base


def _dump(path: Path, d: dict) -> None:
    d["updated_at"] = _iso(_now())
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, default=str)
    os.chmod(tmp, 0o644)                     # the hole-mcp read worker reads it (v242 lesson: never 0600)
    os.replace(tmp, path)


@contextmanager
def _locked():
    """Both stores under one lock; each file is rewritten only when it changed."""
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            d, reg = load(), load_registry()
            d0, r0 = json.dumps(d, sort_keys=True, default=str), json.dumps(reg, sort_keys=True, default=str)
            yield d, reg
            if json.dumps(reg, sort_keys=True, default=str) != r0 or not CLUSTERS.exists():
                _dump(CLUSTERS, reg)
            if json.dumps(d, sort_keys=True, default=str) != d0 or not STORE.exists():
                _dump(STORE, d)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _log(d: dict, now: datetime, who: str, what: str, **kw) -> None:
    d["log"] = (d.get("log") or [])[-199:] + [{"at": _iso(now), "by": str(who)[:60], "what": clean(what)[:300], **kw}]


# ------------------------------------------------------------------ the carousel cluster registry
def seed(reg: dict, now: datetime) -> bool:
    """First run only: the 3 example proposals (no sources, no confirmation) so Elle and the Strategist see where to start."""
    if reg.get("seeded"):
        return False
    for fmt, name, desc in EXAMPLES:
        cid = f"CC{reg['next']}"
        reg["next"] += 1
        reg["clusters"][cid] = {"cluster_id": cid, "name": name, "format": fmt, "description": desc, "desire": None,
                                "status": "proposed", "example": True, "note": "example, needs market sources",
                                "source_carousels": [], "market_score": None, "market_score_how": None,
                                "proposed_by": "seed (v245, example)", "proposed_at": _iso(now), "confirmed_by": None,
                                "confirmed_at": None, "brand_note": None, "owner_words": None, "updated_at": _iso(now), "rev": 1,
                                "history": [{"at": _iso(now), "by": "seed (v245)", "what": "example proposal, needs market sources"}]}
    reg["seeded"] = _iso(now)
    reg["history"].append({"at": _iso(now), "by": "seed (v245)", "what": "registry created with 3 example proposals"})
    return True


def confirmed_clusters(reg: dict) -> list[dict]:
    return [c for c in reg["clusters"].values() if c.get("status") == "confirmed"]


def research_due(reg: dict, now: datetime) -> str | None:
    conf = confirmed_clusters(reg)
    if len(conf) < MIN_CONFIRMED:
        return f"{len(conf)} confirmed carousel cluster(s) (fewer than {MIN_CONFIRMED})"
    last = max((_ts(c.get("updated_at")) or datetime(2000, 1, 1, tzinfo=UTC)) for c in conf)
    if now - last > timedelta(days=RESEARCH_DAYS):
        return f"no carousel cluster refreshed in {RESEARCH_DAYS} days (last {ict(last, '%d %b')})"
    return None


def _sources(c: dict) -> list[dict]:
    out = []
    for raw in c.get("sources") or []:
        parts = [p for p in str(raw).split(";") if p]
        if not parts or not parts[0].startswith("https://"):
            raise Refused("source=<https url>;@account;views:N,likes:N;YYYY-MM-DD (the link first)")
        row = {"link": parts[0][:300], "account": None, "metrics": {}, "date": None}
        for p in parts[1:]:
            if p.startswith("@"):
                row["account"] = p[:41]
            elif re.fullmatch(r"\d{4}-\d\d-\d\d", p):
                row["date"] = p
            else:
                for kv in p.split(","):
                    k, _, v = kv.partition(":")
                    if k and re.fullmatch(r"[0-9.]+[kKmM]?", v or ""):
                        row["metrics"][k[:20]] = v
        out.append(row)
    return out


# ------------------------------------------------------------------ inputs (read only)
def bank() -> dict:
    """{key: label} of the APPROVED shared desire bank (core/market_desire; no second bank)."""
    try:
        import market_desire as MD
        appr = ((MD.load().get("bank_list") or {}).get("approved") or {})
        return {"version": appr.get("version"), "desires": {x["key"]: x.get("label") or x["key"] for x in appr.get("desires") or [] if x.get("key")}}
    except Exception:  # noqa: BLE001
        return {"version": None, "desires": {}}


def _campaigns() -> list[dict]:
    try:
        import state as S
        return [c for c in S.get_campaigns() if isinstance(c, dict)]
    except Exception:  # noqa: BLE001
        d = _load(ROOT / "state" / "campaigns.json", {})
        c = d.get("campaigns") if isinstance(d, dict) else d
        return list(c.values()) if isinstance(c, dict) else (c or [])


def accounts_inputs() -> dict:
    """Active accounts (Production per the registry, not archived / retired, not held on every Production row). Holds are read like
    wake_events / ops_view and never changed."""
    import account_stage as AS
    import job_exclusions as JX
    try:
        import account_retire as AR
        gone = AR.retired_ids()
    except Exception:  # noqa: BLE001
        gone = set()
    held_tests = JX.held_tests()
    prod: dict = {}
    for c in _campaigns():
        if c.get("ofm_stage") != "production" or c.get("archived") or c.get("status") == "discarded":
            continue
        h = c.get("production_hold_lifted") if isinstance(c.get("production_hold_lifted"), dict) else None
        prod.setdefault(c.get("profile_id"), []).append(bool(held_tests.get(str(c.get("id")).lower()) or (h and h.get("on") is False)))
    out, skipped = [], []
    for a in AS.build().get("accounts") or []:
        pid = a.get("profile_id")
        if a.get("stage") != "production":
            continue
        if a.get("archived") or pid in gone:
            skipped.append({"account": a.get("handle"), "why": "retired / archived"})
            continue
        rows = prod.get(pid) or []
        if rows and all(rows):
            skipped.append({"account": a.get("handle"), "why": "held (every Production row on hold)"})
            continue
        out.append({"profile_id": pid, "account": a.get("handle") or pid})
    return {"active": out, "skipped": skipped}


def metrics_inputs(d: dict | None = None) -> dict:
    """{carousel cluster id: {net, reach, views, saves, sends, posts}} from carousel posts only (state/carousel_posts.json rows of jobs on
    the plan, matched by post URL to carousel Test post rows). Never Reel numbers. NET: none is attributable to carousel posts yet."""
    d = d if d is not None else load()
    job_cc = {j: (v.get("cluster_id") or "") for j, v in (d.get("jobs") or {}).items()}
    url_cc = {}
    for p in (_load(ROOT / "state" / "carousel_posts.json", {}) or {}).get("posts") or []:
        cc = job_cc.get(str(p.get("job_id")))
        if cc and p.get("post_url"):
            url_cc[str(p["post_url"]).rstrip("/")] = cc
    out: dict = {}
    if not url_cc:
        return out
    for c in _campaigns():
        if (c.get("evidence_domain") or "") != "carousel":
            continue
        for row in ((c.get("ofm_metrics") or {}).get("posts") or []):
            cc = url_cc.get(str(row.get("post_url") or "").rstrip("/"))
            if not cc:
                continue
            m = out.setdefault(cc, {"net": 0.0, "reach": 0.0, "views": 0.0, "saves": 0.0, "sends": 0.0, "posts": 0})
            m["posts"] += 1
            for k in ("reach", "views", "saves", "sends"):
                m[k] += float(row.get(k) or 0)
    return out


def okr_links(now: datetime) -> list[dict]:
    """The active month's OKR KRs a carousel feeds (read only from state/goals.json; goals.py is pinned and not imported)."""
    g = _load(ROOT / "state" / "goals.json", {}) or {}
    month = now.astimezone(ICT).strftime("%Y-%m")
    out = []
    for o in ((g.get("okrs") or {}).get(month) or {}).get("objectives") or []:
        for k in o.get("krs") or []:
            if k.get("metric") in ("net", "ecs_made", "accounts_producing", "clusters_tested"):
                out.append({"objective_id": o.get("id"), "objective": str(o.get("title") or "")[:90], "kr_id": k.get("id"),
                            "metric": k.get("metric"), "target": k.get("target")})
    return out


def brand_refs() -> dict:
    """Brand Core + POS references (ids, sections, a fingerprint), READ ONLY (business_state + parent_cards, both pinned: read only)."""
    try:
        import business_state as BS
        import parent_cards as PC
        s = BS.snapshot()
        cards = (PC._load() or {}).get("cards") or {}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}"}
    out = {}
    for key, act, secs in (("brand_core", "active_brand_core", BC_SECTIONS), ("pos", "active_position", POS_SECTIONS)):
        cid = (s.get(act) or {}).get("id")
        c = cards.get(cid) or {}
        vals = c.get("fields") or c.get("values") or {}
        fp = hashlib.sha256(json.dumps({k: vals.get(k) for k in secs}, sort_keys=True, default=str).encode()).hexdigest()[:12]
        out[key] = {"id": cid, "name": c.get("name"), "status": c.get("status"), "sections": [k for k in secs if k in vals] or secs,
                    "fingerprint": fp}
    return out


INPUTS_HOOK = None                  # tests: a function returning gather()'s dict (no live reads)


def gather(d: dict | None = None) -> dict:
    if INPUTS_HOOK:
        return INPUTS_HOOK()
    now = _now()
    return {"acc": accounts_inputs(), "bank": bank(), "met": metrics_inputs(d), "okr": okr_links(now), "refs": brand_refs()}


# ------------------------------------------------------------------ the automatic pick (pure)
def _kpi(m: dict) -> float:
    return float(m.get("reach") or 0) / 1000.0 + float(m.get("views") or 0) / 1000.0 + float(m.get("saves") or 0) / 10.0 + float(m.get("sends") or 0) / 10.0


def rank_clusters(reg: dict, met: dict) -> list[dict]:
    rows = []
    for c in confirmed_clusters(reg):
        m = met.get(c["cluster_id"]) or {}
        data = any(float(m.get(k) or 0) > 0 for k in ("net", "reach", "views", "saves", "sends"))
        rows.append({"cluster_id": c["cluster_id"], "name": c["name"], "format": c.get("format"), "desire": c.get("desire"),
                     "net": round(float(m.get("net") or 0), 2), "kpi": round(_kpi(m), 2), "data": data, "posts": int(m.get("posts") or 0),
                     "reach": int(m.get("reach") or 0), "saves": int(m.get("saves") or 0), "sends": int(m.get("sends") or 0),
                     "score": c.get("market_score"), "score_how": c.get("market_score_how")})
    rows.sort(key=lambda r: (-r["net"], -r["kpi"], -(float(r["score"]) if r["score"] is not None else -1), r["cluster_id"]))
    for n, r in enumerate(rows, 1):
        r["rank"] = n
    return rows


def _why(r: dict) -> str:
    if not r["data"]:
        s = f"market score {r['score']}" if r["score"] is not None else "no market score"
        return f"rank {r['rank']}: no carousel data yet, ranked by the Strategist's {s}" + (f" ({clean(r['score_how'])[:80]})" if r.get("score_how") else "")
    return (f"rank {r['rank']}: carousel NET ${r['net']:,.2f} (none attributable to carousels yet), {r['posts']} posts, reach {r['reach']:,}, "
            f"saves {r['saves']}, sends {r['sends']}" + (f", market score {r['score']}" if r["score"] is not None else ""))


def _due_days(week: str, created: datetime, k: int) -> list[str]:
    """k due days spread over what is left of the week (Mon plan: Wed, Fri, Sun for 3)."""
    ws = week_start(week).date()
    start = max(0, (created.astimezone(ICT).date() - ws).days + (1 if created.astimezone(ICT).hour >= 12 else 0))
    left = list(range(min(start, 6), 7))
    if k <= 0:
        return []
    if len(left) <= k:                     # a plan made late in the week: one per day left, the rest on Sunday
        idx = [left[min(n, len(left) - 1)] for n in range(k)]
    else:
        idx = [left[min(len(left) - 1, round((len(left) - 1) * (n + 1) / k))] for n in range(k)]
    return [(ws + timedelta(days=i)).isoformat() for i in idx]


def pick(now: datetime, week: str, reg: dict, inp: dict) -> dict:
    """The rule (pure): 3 items per active account over the confirmed carousel clusters (2+ when 2+ exist). None confirmed: no items."""
    ranked = rank_clusters(reg, inp["met"])
    items = []
    if ranked:
        top = ranked[:2]
        refs = inp.get("refs") or {}
        for a in inp["acc"]["active"]:
            order = [top[n % len(top)] for n in range(TARGET)]   # 2+ clusters: best, second, best
            days = _due_days(week, now, TARGET)
            for n, r in enumerate(order):
                items.append({"item_id": "", "account": a["account"], "profile_id": a["profile_id"], "cluster_id": r["cluster_id"],
                              "cluster": f"{r['cluster_id']} {r['name']}", "format": r["format"],
                              "desire": ({"key": r["desire"], "label": (inp.get("bank") or {}).get("desires", {}).get(r["desire"], r["desire"])}
                                         if r.get("desire") else None),
                              "rank": r["rank"], "why": _why(r),
                              "numbers": {k: r.get(k) for k in ("net", "kpi", "posts", "reach", "saves", "sends", "score")},
                              "okr": inp.get("okr") or [], "brand_refs": {k: {kk: (refs.get(k) or {}).get(kk) for kk in ("id", "sections", "fingerprint")}
                                                                         for k in ("brand_core", "pos")},
                              "target_count": 1, "due_day": days[n], "carousel_ids": [], "status": "planned", "source": "rule"})
    return {"items": items, "ranked": [{k: r[k] for k in ("cluster_id", "name", "rank", "data", "score")} for r in ranked],
            "skipped_accounts": inp["acc"]["skipped"]}


def _number(plan: dict) -> None:
    for n, it in enumerate(plan["items"], 1):
        it["n"] = n
        if not it.get("item_id"):
            it["item_id"] = f"ci-{plan['week']}-{hashlib.sha1((plan['plan_id'] + it['account'] + it['cluster_id'] + str(n) + str(it.get('added_at') or '') + str(plan.get('filled_at') or '')).encode()).hexdigest()[:8]}"


def _deadline(week: str, now: datetime) -> datetime:
    mon_end = week_start(week).replace(hour=23, minute=59)
    if now.astimezone(ICT) <= mon_end:
        return mon_end
    return now.astimezone(ICT).replace(hour=23, minute=59, second=0, microsecond=0)


def _basis(reg: dict, bk: dict) -> dict:
    tags = sorted((c["cluster_id"], c.get("desire")) for c in confirmed_clusters(reg) if c.get("desire"))
    return {"bank_version": bk.get("version"), "tags_fp": hashlib.sha1(json.dumps(tags).encode()).hexdigest()[:12]}


def new_plan(now: datetime, reg: dict, inp: dict, by: str = "auto:v245", prev: dict | None = None) -> dict:
    week = week_of(now)
    p = pick(now, week, reg, inp)
    empty = not p["items"]
    plan = {"plan_id": f"cp-{week}", "week": week,
            "week_ict": f"{week_start(week).strftime('%a %d %b')} - {(week_start(week) + timedelta(days=6)).strftime('%a %d %b')} ICT",
            "status": "no_confirmed_clusters" if empty else "proposed", "items": p["items"], "ranked": p["ranked"],
            "created_at": (prev or {}).get("created_at") or _iso(now), "created_by": by, "filled_at": None if empty else _iso(now),
            "confirm_deadline": _iso(_deadline(week, now)), "confirmed_by": None, "confirmed_at": None,
            "brand_check": {"by": None, "at": None, "result": None, "notes": ""}, "proposals": [], "rerun_diffs": [],
            "skipped_accounts": p["skipped_accounts"], "basis": _basis(reg, inp.get("bank") or {}), "review_round": 0, "rev": 1,
            "target_per_account": TARGET,
            "notes": (["no confirmed carousel clusters: the Strategist researches top girl carousels and proposes clusters; Elle confirms"]
                      if empty else []),
            "rule": "auto pick v245 (amended 21:15): confirmed CAROUSEL clusters only; carousel NET, then carousel KPIs, then the "
                    "Strategist's market score; 3 per active account over 2+ clusters",
            "history": ((prev or {}).get("history") or []) + [{"at": _iso(now), "by": by, "what": (
                "plan written with NO items: no confirmed carousel clusters yet" if empty else f"plan proposed by the rule ({len(p['items'])} carousels)"),
                "owner_words": OWNER_WORDS}]}
    _number(plan)
    return plan


# ------------------------------------------------------------------ bridge jobs (root only) + posts
def bridge_jobs(since: float) -> dict:
    """Carousel bridge jobs (workstream carousels) since the week start: account, cluster, plan item ref, state, slides, overlay files."""
    if not BRIDGE_DB.exists():
        return {}
    out = {}
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return {}
    try:
        rows = db.execute("select job_id, state, payload, created_at, updated_at, result from jobs where created_at > ? and payload like '%carousels%'",
                          (since,)).fetchall()
        for jid, st, pl, at, upd, res in rows:
            try:
                p = json.loads(pl or "{}")
            except ValueError:
                continue
            plan = p.get("plan") if isinstance(p.get("plan"), dict) else {}
            if (p.get("workstream") or plan.get("workstream")) != "carousels":
                continue
            ref = re.search(r"\bci-\d{4}-\d\d-\d\d-[0-9a-f]{8}\b", json.dumps(p)[:20000])
            slides, overlays = 0, []
            for name, path in db.execute("select name, path from artifacts where job_id=?", (jid,)):
                nm = Path(str(name)).name
                if re.match(r"^slide_\d{1,2}\.(jpe?g|png)$", nm, re.I):
                    slides += 1
                if nm.endswith(".overlay.txt"):
                    overlays.append(nm)
                try:                                            # grok slide_export writes work/<slide>.overlay.txt when text was drawn
                    jd = Path(str(path)).resolve().parent.parent
                    if jd.is_dir() and not overlays:
                        overlays += [x.name for x in (jd / "work").glob("*.overlay.txt")][:10]
                except OSError:
                    pass
            try:
                outcome = (json.loads(res) or {}).get("outcome") if res else None
            except (ValueError, AttributeError):
                outcome = None
            out[jid] = {"job_id": jid, "state": st, "account": p.get("account"), "cluster": str(p.get("cluster") or plan.get("cluster") or ""),
                        "item_ref": ref.group(0) if ref else None, "created_at": float(at or 0), "updated_at": float(upd or at or 0),
                        "outcome": outcome, "slides": slides, "overlay_files": sorted(set(overlays))[:10]}
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def _posted() -> dict:
    d = _load(ROOT / "state" / "carousel_posts.json", {}) or {}
    return {str(p.get("job_id")): p.get("status") for p in d.get("posts") or [] if p.get("job_id")}


def post_switch_on() -> bool:
    d = _load(ROOT / "state" / "carousel_posts.json", {}) or {}
    return bool((d.get("config") or {}).get("enabled"))


def active_ids(it: dict, jobs: dict, audits: dict) -> list[str]:
    """The item's carousels that still count: not failed / cancelled, not sent back for a redo by the Analyst."""
    return [j for j in it.get("carousel_ids") or [] if (jobs.get(j) or {}).get("state") not in ("failed", "cancelled")
            and ((jobs.get(j) or {}).get("outcome") in (None, "", "complete"))
            and (audits.get(j) or {}).get("verdict") != "redo"]


def link_jobs(plan: dict, jobs: dict, posted: dict, audits: dict) -> None:
    """Attach carousel jobs to plan items: an explicit item ref (SUBMIT or the item id in the job) first, then account + cluster in due
    order. Item status planned -> made -> approved -> posted (audit approve = approved; carousel post sent/published = posted)."""
    by_id = {it["item_id"]: it for it in plan["items"]}
    taken = {j for it in plan["items"] for j in it.get("carousel_ids") or []}
    for j in sorted(jobs.values(), key=lambda j: j["created_at"]):
        if j["job_id"] in taken or j["state"] == "cancelled":
            continue
        it = by_id.get(j.get("item_ref") or "")
        if not it:
            cands = [x for x in plan["items"] if x.get("profile_id") == j.get("account") and j.get("cluster")
                     and (j["cluster"].upper() == x["cluster_id"] or j["cluster"].upper().startswith(x["cluster_id"] + " "))
                     and len(active_ids(x, jobs, audits)) < int(x.get("target_count") or 1) and x.get("status") != "dropped"]
            it = sorted(cands, key=lambda x: (x.get("due_day") or "", x["n"]))[0] if cands else None
        if it:
            it.setdefault("carousel_ids", []).append(j["job_id"])
            taken.add(j["job_id"])
    for it in plan["items"]:
        if it.get("status") == "dropped":
            continue
        good = active_ids(it, jobs, audits)
        appr = [j for j in good if (audits.get(j) or {}).get("verdict") == "approve"]
        post = [j for j in appr if posted.get(j) in ("published", "sent", "scheduled")]
        it["status"] = "posted" if post else "approved" if appr else "made" if good else "planned"


# ------------------------------------------------------------------ commands (wake_ack notes / COS CLI)
VERB_BOT = {"CONFIRM": "rosie", "EDIT": "rosie", "DROP": "rosie", "ADD": "rosie", "TRAIN": "rosie",
            "CLUSTER_CONFIRM": "rosie", "CLUSTER_EDIT": "rosie", "CLUSTER_RETIRE": "rosie",
            "PROPOSE": "strategist", "CLUSTER_PROPOSE": "strategist", "AUDIT": "analyst", "SUBMIT": "carousel_maker",
            "RERUN": ("rosie", "strategist", "chief"),
            "SOURCE": ("rosie", "strategist", "chief")}      # v246: a carousel source post link (core/carousel_sources.py)
VERB = re.compile(r"^\s*(CLUSTER_PROPOSE|CLUSTER_CONFIRM|CLUSTER_EDIT|CLUSTER_RETIRE|CONFIRM|EDIT|DROP|ADD|TRAIN|PROPOSE|AUDIT|SUBMIT|RERUN|SOURCE)\b", re.I)
KV = re.compile(r"([A-Za-z_]+)=(\"[^\"]*\"|'[^']*'|\S+)")
NO_TEXT = re.compile(r"\b(hook|overlay_text|text_overlay|hook_text|caption_on_slide)\s*=", re.I)


def is_command(note: str) -> bool:
    return bool(VERB.match(str(note or "")))


def parse(note: str) -> list[dict]:
    """One command per line: VERB key=value ... | free text ("quoted values" may hold spaces; source= repeats)."""
    out = []
    for line in str(note or "").splitlines():
        m = VERB.match(line)
        if not m:
            continue
        head, _, text = line.partition("|")
        verb = m.group(1).upper()
        rest = head[m.end():].strip()
        pairs = [(k.lower(), v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v) for k, v in KV.findall(rest)]
        kv = {k: v for k, v in pairs if k != "source"}
        words = KV.sub("", rest).split()
        out.append({"verb": verb, "args": kv, "sources": [v for k, v in pairs if k == "source"], "words": words,
                    "text": text.strip()[:600], "line": line.strip()[:800], "raw_head": rest})
    return out


def check(bot: str, note: str) -> list[dict]:
    """Validate at ack time (write worker: read only). Raises Refused for a role break or a malformed line."""
    cmds = parse(note)
    if not cmds:
        raise Refused("no command line found (see ops_summary view=wakes carousels.how)")
    for c in cmds:
        allowed = VERB_BOT[c["verb"]]
        allowed = allowed if isinstance(allowed, tuple) else (allowed,)
        if bot not in allowed:
            raise Refused(f"{c['verb']} is not allowed for {bot}: only {', '.join(allowed)} may run it")
        a = c["args"]
        if NO_TEXT.search(c["raw_head"]):
            raise Refused("carousels carry no hook text and no text on slides (Vincent 21:15): captions go in the post caption only")
        if c["verb"] in ("EDIT", "DROP") and not re.fullmatch(r"\d{1,2}", a.get("item", "")):
            raise Refused(f"{c['verb']} needs item=<n> (the plan item number)")
        if c["verb"] == "EDIT" and not (a.get("cluster") or a.get("desire")):
            raise Refused("EDIT needs cluster=<CCn> and/or desire=<bank key|none>")
        if c["verb"] == "ADD" and not a.get("cluster"):
            raise Refused("ADD needs cluster=<CCn> (account=@handle when there is more than one active account, count=1-3)")
        for k in ("cluster", "id"):
            v = a.get(k)
            if v and c["verb"] in ("EDIT", "ADD", "PROPOSE", "CLUSTER_CONFIRM", "CLUSTER_EDIT", "CLUSTER_RETIRE", "CLUSTER_PROPOSE"):
                if REEL_ID.match(v):
                    raise Refused(f"{v} is a Reel cluster: carousel clusters are their own set (CC1, CC2 ...)")
                if not CC_ID.match(v.upper()):
                    raise Refused(f"{k}={v}: a carousel cluster id looks like CC1")
        if c["verb"] in ("CONFIRM", "CLUSTER_CONFIRM") and a.get("brand") != "pass":
            raise Refused(f"{c['verb']} needs brand=pass (the brand check against Brand Core + POS); use EDIT / DROP / CLUSTER_EDIT otherwise")
        if c["verb"] in ("CLUSTER_CONFIRM", "CLUSTER_EDIT", "CLUSTER_RETIRE") and not a.get("id"):
            raise Refused(f"{c['verb']} needs id=<CCn>")
        if c["verb"] == "CLUSTER_PROPOSE":
            if not a.get("id") and not (a.get("name") and a.get("format")):
                raise Refused("CLUSTER_PROPOSE needs name= and format= (or id=<CCn> to add sources / a score to a proposal)")
            if a.get("format") and not FORMAT.match(a["format"]):
                raise Refused("format= is a short snake_case name from the market (e.g. mirror_selfies)")
            if a.get("score") and not re.fullmatch(r"\d{1,3}", a["score"]):
                raise Refused("score= is 0-100 (say how it was computed after '|')")
            _sources({"sources": c["sources"]})
        if c["verb"] == "PROPOSE" and (not c["words"] or c["words"][0].lower() not in ("add", "remove", "swap")):
            raise Refused("PROPOSE add|remove|swap ... | reason")
        if c["verb"] == "AUDIT":
            need = ("job",) + AUDIT_CHECKS + ("slides", "verdict")
            miss = [k for k in need if k not in a]
            if miss:
                raise Refused("AUDIT needs " + ", ".join(f"{k}=" for k in miss))
            if a["verdict"] not in ("approve", "redo") or any(a[k] not in ("pass", "fail") for k in AUDIT_CHECKS) \
                    or a.get("overlay", "none") not in ("none", "found"):
                raise Refused("AUDIT values: identity/brand/realism/cluster pass|fail, overlay none|found, verdict approve|redo")
        if c["verb"] == "SUBMIT" and not (a.get("job") and re.fullmatch(r"\d{1,2}", a.get("item", ""))):
            raise Refused("SUBMIT needs item=<n> job=<bridge job id>")
        if c["verb"] == "SOURCE":                 # v246: one Instagram post link per line (Reels / Stories refused)
            import carousel_sources as CS
            try:
                CS.parse_link(a.get("link"))
            except CS.Refused as exc:
                raise Refused(str(exc))
        if c["verb"] == "TRAIN" and not (c["text"] or a.get("link")):
            raise Refused("TRAIN needs the material after '|' (or link=https://...)")
    return cmds


def _plan_now(d: dict, now: datetime) -> dict | None:
    return (d.get("plans") or {}).get(week_of(now))


def _item(plan: dict, n) -> dict:
    it = next((x for x in plan["items"] if str(x.get("n")) == str(n)), None)
    if not it:
        raise Refused(f"no item {n} in {plan['plan_id']}")
    return it


def _hist(rec: dict, now: datetime, by: str, what: str, words: str | None = None) -> None:
    rec.setdefault("history", []).append({"at": _iso(now), "by": by, "what": clean(what)[:300], **({"owner_words": words[:1000]} if words else {})})
    rec["rev"] = int(rec.get("rev") or 1) + 1


def _cluster(reg: dict, cid, need_confirmed: bool = True) -> dict:
    cid = str(cid or "").upper()
    if REEL_ID.match(cid):
        raise Refused(f"{cid} is a Reel cluster: carousel clusters are their own set")
    c = reg["clusters"].get(cid)
    if not c:
        raise Refused(f"{cid} is not in the carousel cluster registry")
    if need_confirmed and c.get("status") != "confirmed":
        raise Refused(f"{cid} is {c.get('status')}: only a carousel cluster Elle confirmed can be planned")
    return c


def _desire(v, bk: dict):
    if v in (None, ""):
        return "keep"
    if str(v).lower() == "none":
        return None
    if v not in (bk.get("desires") or {}):
        raise Refused(f"desire {v} is not in the approved desire bank")
    return v


def apply(d: dict, reg: dict, bot: str, cmds: list[dict], now: datetime, words: str, inp: dict | None = None, by: str = "") -> list[str]:
    """Apply validated commands (root only). Returns one result line per command; Refused raises."""
    res = []
    plan = _plan_now(d, now)
    bk = (inp or {}).get("bank") or {}
    who = by or {"rosie": "Elle (via Rosie)", "strategist": "Strategist", "analyst": "Analyst", "carousel_maker": "Carousel Maker",
                 "chief": "Chief of Staff"}.get(bot, bot)
    for c in cmds:
        v, a = c["verb"], c["args"]
        if v == "TRAIN":
            tr = d.setdefault("training", {"rev": 0, "items": []})
            rid = a.get("replace")
            row = {"id": rid or "tr_" + hashlib.sha1((c["line"] + _iso(now)).encode()).hexdigest()[:8], "kind": "link" if a.get("link") else "text",
                   "text": c["text"][:600], "link": a.get("link") if str(a.get("link") or "").startswith("https://") else None,
                   "by": who, "at": _iso(now), "elle_words": words[:1000]}
            tr["items"] = [x for x in tr.get("items") or [] if x.get("id") != rid][-49:] + [row]
            tr["rev"] = int(tr.get("rev") or 0) + 1
            res.append(f"training {'replaced' if rid else 'added'}: {row['id']}")
            continue
        if v == "SOURCE":                          # v246: queued for the carousel source scraper (state/carousel_sources.json)
            import carousel_sources as CS
            try:
                res.append(CS.add_manual(a.get("link"), who, (c["text"] or words)[:600], now=now))
            except CS.Refused as exc:
                raise Refused(str(exc))
            continue
        if v == "CLUSTER_PROPOSE":
            src = _sources({"sources": c["sources"]})
            if a.get("id"):
                cl = _cluster(reg, a["id"], need_confirmed=False)
                if cl.get("status") not in ("proposed",):
                    raise Refused(f"{cl['cluster_id']} is {cl['status']}: the Strategist adds sources / a score only to a proposal")
            else:
                cid = f"CC{reg['next']}"
                reg["next"] += 1
                cl = reg["clusters"][cid] = {"cluster_id": cid, "name": a["name"][:80], "format": a["format"], "description": c["text"][:400],
                                             "desire": None, "status": "proposed", "example": False, "note": None, "source_carousels": [],
                                             "market_score": None, "market_score_how": None, "proposed_by": who, "proposed_at": _iso(now),
                                             "confirmed_by": None, "confirmed_at": None, "brand_note": None, "owner_words": None, "rev": 1, "history": []}
            if a.get("desire"):
                dv = _desire(a["desire"], bk)
                cl["desire"] = None if dv == "keep" else dv
            if a.get("score"):
                cl.update(market_score=min(100, int(a["score"])), market_score_how=c["text"][:400] or "not given")
            cl["source_carousels"] = (cl.get("source_carousels") or []) + [{**s, "added_by": who, "added_at": _iso(now)} for s in src]
            if cl["source_carousels"]:
                cl.update(example=False, note=None)
            cl["updated_at"] = _iso(now)
            _hist(cl, now, who, f"Strategist proposal: {c['line'][:200]}")
            res.append(f"{cl['cluster_id']} proposed ({len(cl['source_carousels'])} source carousels, score {cl.get('market_score')})")
            continue
        if v in ("CLUSTER_CONFIRM", "CLUSTER_EDIT", "CLUSTER_RETIRE"):
            cl = _cluster(reg, a["id"], need_confirmed=False)
            if v == "CLUSTER_CONFIRM":
                if cl.get("status") == "retired":
                    raise Refused(f"{cl['cluster_id']} is retired")
                cl.update(status="confirmed", confirmed_by="elle", confirmed_at=_iso(now), brand_note=c["text"][:400], owner_words=words[:1000])
            elif v == "CLUSTER_EDIT":
                for k in ("name", "format"):
                    if a.get(k):
                        if k == "format" and not FORMAT.match(a[k]):
                            raise Refused("format= is a short snake_case name")
                        cl[k] = a[k][:80]
                if "desire" in a:
                    dv = _desire(a["desire"], bk)
                    if dv != "keep":
                        cl["desire"] = dv
                if c["text"]:
                    cl["brand_note"] = c["text"][:400]
                cl["owner_words"] = words[:1000]
            else:
                cl.update(status="retired", retired_at=_iso(now), brand_note=c["text"][:400] or cl.get("brand_note"), owner_words=words[:1000])
            cl["updated_at"] = _iso(now)
            _hist(cl, now, who, f"Elle {v.lower().replace('cluster_', '')}: {c['line'][:200]}", words)
            reg["history"].append({"at": _iso(now), "by": who, "what": f"{cl['cluster_id']} {cl['status']}"})
            res.append(f"{cl['cluster_id']} {cl['status']}")
            continue
        if v == "AUDIT":
            j = a["job"]
            known = d.get("jobs") or {}
            if j not in known:
                raise Refused(f"job {j} is not a carousel job on this week's plan")
            slides = int(re.sub(r"\D", "", a.get("slides") or "0") or 0)
            overlay = a.get("overlay") == "found" or bool(known[j].get("overlay_files"))
            fails = [k for k in AUDIT_CHECKS if a[k] == "fail"]
            if not 2 <= slides <= 10:
                fails.append(f"slide count {slides} (2-10)")
            if overlay:
                fails.append("text on a slide (carousels carry no text)")
            verdict = "redo" if (fails or a["verdict"] == "redo") else "approve"
            d.setdefault("audits", {})[j] = {"job_id": j, "identity": a["identity"], "brand_pos_fit": a["brand"], "realism": a["realism"],
                                            "cluster_match": a["cluster"], "slides": slides, "overlay_text": "found" if overlay else "none",
                                            "verdict": verdict, "asked_verdict": a["verdict"], "fails": fails, "note": c["text"][:600],
                                            "by": "Analyst", "at": _iso(now), "item_id": known[j].get("item_id")}
            res.append(f"audit {j}: {verdict}" + (f" ({'; '.join(fails)})" if fails else ""))
            continue
        if not plan:
            raise Refused("no carousel plan for this week yet")
        if v == "SUBMIT":
            it = _item(plan, a["item"])
            if a["job"] not in it.setdefault("carousel_ids", []):
                for x in plan["items"]:
                    if a["job"] in (x.get("carousel_ids") or []):
                        x["carousel_ids"].remove(a["job"])
                it["carousel_ids"].append(a["job"])
            _hist(plan, now, who, f"carousel {a['job']} submitted for item {it['n']} (the Analyst scores it)")
            res.append(f"item {it['n']}: job {a['job']} linked")
            continue
        if v == "RERUN":
            plan["rerun_asked"] = {"by": who, "at": _iso(now)}
            res.append("re-run asked: the next plan tick writes a diff")
            continue
        if v == "PROPOSE":
            if plan["status"] != "proposed" or now > (_ts(plan["confirm_deadline"]) or now):
                raise Refused(f"the plan is {plan['status']} (deadline {ict(_ts(plan['confirm_deadline']))}): Strategist changes are closed")
            kind = c["words"][0].lower()
            prop = {"at": _iso(now), "by": who, "kind": kind, "args": a, "reason": c["text"][:400], "applied": False}
            if kind in ("remove", "swap"):
                it = _item(plan, a.get("item"))
                if it.get("locked"):
                    prop["skipped"] = "Elle edited this item: her edit wins"
                elif kind == "remove":
                    it["status"] = "dropped"
                    prop["applied"] = True
                else:
                    _set_cluster(it, reg, a.get("cluster"), bk)
                    it["source"] = "strategist"
                    prop["applied"] = True
            else:
                _new_item(plan, reg, a, inp, "strategist", now)
                prop["applied"] = True
            plan["proposals"].append(prop)
            _hist(plan, now, who, f"Strategist {kind}: {c['line'][:160]}" + (f" ({prop.get('skipped')})" if prop.get("skipped") else ""))
            res.append(f"proposal {kind}: {'applied' if prop['applied'] else prop.get('skipped')}")
            continue
        if plan["status"] == "no_confirmed_clusters" and v != "TRAIN":
            raise Refused("the plan has no items yet: confirm a carousel cluster first (CLUSTER_CONFIRM id=CCn brand=pass)")
        if v == "CONFIRM":
            plan["brand_check"] = {"by": who, "at": _iso(now), "result": "pass", "notes": c["text"][:600]}
            if plan["status"] not in ("confirmed", "auto_confirmed"):
                plan.update(status="confirmed", confirmed_by="elle", confirmed_at=_iso(now))
            _hist(plan, now, who, "Elle confirmed the plan with the brand check", words)
            res.append("plan confirmed by Elle (brand check pass)")
            continue
        if v == "EDIT":
            it = _item(plan, a["item"])
            if a.get("cluster"):
                _set_cluster(it, reg, a["cluster"], bk)
            if "desire" in a:
                dv = _desire(a["desire"], bk)
                if dv != "keep":
                    it["desire"] = {"key": dv, "label": (bk.get("desires") or {}).get(dv, dv)} if dv else None
            it.update(locked=True, source="elle", brand_note=c["text"][:400])
        elif v == "DROP":
            it = _item(plan, a["item"])
            it.update(status="dropped", locked=True, source="elle", brand_note=c["text"][:400])
        elif v == "ADD":
            for _ in range(max(1, min(3, int(a.get("count") or 1)))):
                it = _new_item(plan, reg, a, inp, "elle", now)
                it.update(locked=True, brand_note=c["text"][:400])
        plan["brand_check"] = {"by": who, "at": _iso(now), "result": "edited by Elle", "notes": c["text"][:600]}
        if plan["status"] == "proposed":
            plan.update(status="elle_edited", confirmed_by="elle", confirmed_at=_iso(now))
        _hist(plan, now, who, f"Elle {v.lower()}: {c['line'][:160]}", words)
        res.append(f"{v.lower()} applied")
    if plan:
        _number(plan)
    return res


def _set_cluster(it: dict, reg: dict, cid, bk: dict) -> None:
    cl = _cluster(reg, cid)
    it.update(cluster_id=cl["cluster_id"], cluster=f"{cl['cluster_id']} {cl['name']}", format=cl.get("format"),
              desire=({"key": cl["desire"], "label": (bk.get("desires") or {}).get(cl["desire"], cl["desire"])} if cl.get("desire") else None))


def _new_item(plan: dict, reg: dict, a: dict, inp: dict | None, source: str, now: datetime) -> dict:
    acc = ((inp or {}).get("acc") or {}).get("active") or []
    h = str(a.get("account") or "").lower()
    who = [x for x in acc if not h or x["account"].lower() in (h, "@" + h.lstrip("@"))]
    if len(who) != 1:
        raise Refused("account=@handle must name one active (Production) account")
    base = next((x for x in plan["items"] if x.get("profile_id") == who[0]["profile_id"]), plan["items"][0] if plan["items"] else {})
    refs = (inp or {}).get("refs") or {}
    it = {"item_id": "", "account": who[0]["account"], "profile_id": who[0]["profile_id"], "rank": None, "why": f"added by {source}",
          "numbers": {}, "okr": base.get("okr") or (inp or {}).get("okr") or [],
          "brand_refs": base.get("brand_refs") or {k: {kk: (refs.get(k) or {}).get(kk) for kk in ("id", "sections", "fingerprint")} for k in ("brand_core", "pos")},
          "target_count": 1, "due_day": max(now.astimezone(ICT).date().isoformat(), max([x.get("due_day") or "" for x in plan["items"]] or [""])),
          "carousel_ids": [], "status": "planned", "source": source, "added_at": _iso(now)}
    _set_cluster(it, reg, a.get("cluster"), (inp or {}).get("bank") or {})
    plan["items"].append(it)
    _number(plan)
    return it


# ------------------------------------------------------------------ re-run (desire-tagged clusters only, diff only)
def rerun_diff(plan: dict, fresh: dict, bk: dict) -> dict:
    def bag(items):
        out = {}
        for it in items:
            if it.get("status") != "dropped":
                out[(it["account"], it["cluster_id"])] = out.get((it["account"], it["cluster_id"]), 0) + 1
        return out
    old, new = bag(plan["items"]), bag(fresh["items"])
    flag = [{"n": it["n"], "cluster": it["cluster"], "desire": (it.get("desire") or {}).get("key"),
             "why": "desire no longer in the approved bank" if (it.get("desire") or {}).get("key") not in (bk.get("desires") or {})
             else "desire bank changed: re-check this cluster's desire"}
            for it in plan["items"] if it.get("desire") and it.get("status") != "dropped"]
    return {"add": [{"account": k[0], "cluster": k[1], "n": n - old.get(k, 0)} for k, n in sorted(new.items()) if n > old.get(k, 0)],
            "remove": [{"account": k[0], "cluster": k[1], "n": n - new.get(k, 0)} for k, n in sorted(old.items()) if n > new.get(k, 0)],
            "flag": flag}


def bank_changed(plan: dict, reg: dict, bk: dict, store_items: dict | None = None) -> str | None:
    """Only clusters WITH a desire tag are touched by a desire bank change."""
    if not any(it.get("desire") for it in plan["items"]) and not any(c.get("desire") for c in confirmed_clusters(reg)):
        return None
    b = _basis(reg, bk)
    if b["bank_version"] != (plan.get("basis") or {}).get("bank_version"):
        return f"approved desire bank v{(plan.get('basis') or {}).get('bank_version')} -> v{b['bank_version']}"
    since = plan.get("last_rerun_at") or plan.get("created_at") or ""
    for it in (store_items or {}).values():
        if it.get("event") == "desire_bank_change" and str(it.get("created_at") or "") > since:
            return "Analyst desire_bank_change: " + clean(it.get("label") or it.get("ref"))[:120]
    return None


# ------------------------------------------------------------------ the tick (root)
def tick(now: datetime | None = None, dry: bool = False, inputs: dict | None = None, jobs: dict | None = None,
         wake_items: dict | None = None, cmds: list | None = None) -> dict:
    """Idempotent: seed the registry (once), create the current week's plan (Mon 08:00 ICT or the first tick after it), fill a plan that
    had no confirmed cluster once one is confirmed, apply queued commands, link jobs, auto-confirm at the deadline, re-run (diff only)."""
    now = now or _now()
    week = week_of(now)
    rep = {"week": week, "created": False, "filled": False, "auto_confirmed": False, "rerun": None, "cmds": []}

    def body(d, reg):
        nonlocal inputs
        if seed(reg, now):
            rep["seeded"] = True
        plan = (d.get("plans") or {}).get(week)
        for c in cmds or []:
            try:
                inputs = inputs or gather(d)
                r = apply(d, reg, c["bot"], parse(c["note"]), now, c.get("note") or "", inputs, by=c.get("by") or "")
                rep["cmds"].append({"id": c.get("id"), "ok": True, "result": r})
                _log(d, now, c.get("by") or c["bot"], "; ".join(r))
            except Refused as exc:
                rep["cmds"].append({"id": c.get("id"), "ok": False, "error": str(exc)[:200]})
                _log(d, now, c.get("by") or c["bot"], f"refused: {exc}")
        plan = (d.get("plans") or {}).get(week)
        if plan is None and now >= week_start(week).replace(hour=PICK_HOUR):
            inputs = inputs or gather(d)
            plan = d.setdefault("plans", {})[week] = new_plan(now, reg, inputs)
            _log(d, now, "auto:v245", f"plan {plan['plan_id']}: {plan['status']} ({len(plan['items'])} carousels)")
            rep["created"] = True
        elif plan is not None and plan["status"] == "no_confirmed_clusters" and confirmed_clusters(reg):
            inputs = inputs or gather(d)
            plan = d["plans"][week] = new_plan(now, reg, inputs, prev=plan)
            _log(d, now, "auto:v245", f"plan {plan['plan_id']} filled after a cluster was confirmed ({len(plan['items'])} carousels)")
            rep["filled"] = True
        if plan is None:
            return
        js = jobs if jobs is not None else bridge_jobs(week_start(week).timestamp())
        link_jobs(plan, js, _posted(), d.get("audits") or {})
        for it in plan["items"]:
            for j in it.get("carousel_ids") or []:
                if j in js:
                    d.setdefault("jobs", {})[j] = {**js[j], "item_id": it["item_id"], "account": it["account"], "cluster": it["cluster"],
                                                   "cluster_id": it["cluster_id"]}
        if plan["status"] == "proposed" and now >= (_ts(plan["confirm_deadline"]) or now):
            plan.update(status="auto_confirmed", confirmed_by="auto", confirmed_at=_iso(now))
            plan["brand_check"] = {"by": "auto", "at": _iso(now), "result": "auto, not reviewed by Elle", "notes": "no edits by end of day"}
            _hist(plan, now, "auto:v245", "auto-confirmed: no edits by end of day")
            rep["auto_confirmed"] = True
        if not plan["items"]:
            return
        inputs = inputs or gather(d)
        wi = wake_items if wake_items is not None else ((_load(STATE / "wake_items.json", {}) or {}).get("items") or {})
        why = bank_changed(plan, reg, inputs.get("bank") or {}, wi) or (("asked by " + plan["rerun_asked"]["by"]) if plan.get("rerun_asked") else None)
        if why:
            fresh = pick(now, week, reg, inputs)
            diff = rerun_diff(plan, fresh, inputs.get("bank") or {})
            plan["rerun_diffs"] = (plan.get("rerun_diffs") or [])[-9:] + [{"at": _iso(now), "why": why, **diff}]
            plan.update(basis=_basis(reg, inputs.get("bank") or {}), last_rerun_at=_iso(now), rerun_asked=None)
            if diff["add"] or diff["remove"] or diff["flag"]:
                plan["review_round"] = int(plan.get("review_round") or 0) + 1
            _hist(plan, now, "auto:v245", f"re-run ({why}): +{len(diff['add'])} / -{len(diff['remove'])}, {len(diff['flag'])} desire flags; nothing changed")
            rep["rerun"] = {"why": why, **diff}

    if dry:
        d, reg = load(), load_registry()
        body(d, reg)
        rep["plan"], rep["registry"] = (d.get("plans") or {}).get(week), reg
        return rep
    with _locked() as (d, reg):
        body(d, reg)
        for w in [k for k in (d.get("plans") or {}) if k < (week_start(week) - timedelta(days=56)).date().isoformat()]:
            d["plans"].pop(w, None)
        rep["status"] = ((d.get("plans") or {}).get(week) or {}).get("status")
    return rep


# ------------------------------------------------------------------ wake candidates (pure reads; wake_events shape)
def _cand(bot, event, key, ref, account, cluster, due, label, **extra) -> dict:
    return {"key": key, "bot": bot, "event": event, "kind": event, "ref": str(ref)[:120], "account": clean(account)[:80],
            "cluster": clean(cluster)[:80], "due": due, "label": clean(label)[:200], "gone_means": "done", **extra}


def _ref(plan: dict, it: dict | None = None, **kw) -> dict:
    out = {"plan_id": plan["plan_id"], "week": plan["week"]}
    if it:
        out.update(item_id=it["item_id"], n=it["n"], cluster_id=it["cluster_id"], format=it.get("format"),
                   desire=(it.get("desire") or {}).get("key"), brand_core=((it.get("brand_refs") or {}).get("brand_core") or {}).get("id"),
                   pos=((it.get("brand_refs") or {}).get("pos") or {}).get("id"), carousel_ids=(it.get("carousel_ids") or [])[:6])
    out.update(kw)
    return out


SOURCES_HOOK = None                 # tests: a function returning carousel_sources.summary()'s dict


def _source_brief(now: datetime, top: int = 12) -> dict:
    """v246: the carousel source data (core/carousel_sources.py); {} when the module or store is missing (old sandboxes)."""
    if SOURCES_HOOK:
        return SOURCES_HOOK() or {}
    try:
        import carousel_sources as CS
        if not CS.STORE.exists():
            return {}
        return CS.summary(now, top=top)
    except Exception as exc:  # noqa: BLE001  a read must never break the plan / wakes
        return {"error": type(exc).__name__}


def candidates(now: datetime, d: dict | None = None, reg: dict | None = None) -> list[dict]:
    d = d if d is not None else load()
    reg = reg if reg is not None else load_registry()
    out, today, week = [], now.astimezone(ICT).date().isoformat(), week_of(now)
    if not reg.get("seeded") and not reg["clusters"]:
        return out                         # nothing until the first plan tick seeded the registry (never in old sandboxes)
    conf = confirmed_clusters(reg)
    props = [c for c in reg["clusters"].values() if c.get("status") == "proposed"]
    sourced = [c for c in props if c.get("source_carousels")]
    why = research_due(reg, now)
    if why:
        src = _source_brief(now)               # v246: scraped watchlist carousels / photo posts (core/carousel_sources.py)
        key = f"cres:{week}:data:{src['first_data_at'][:10]}" if src.get("first_data_at") and src.get("posts") else f"cres:{week}"
        out.append(_cand("strategist", "carousel_cluster_research_due", key, "carousel_clusters", "all accounts", "", today,
                         f"Carousel cluster research: {why}. " + (
                             f"Carousel data is in: {src['carousels']} carousels + {src['photos']} photo posts from {src['creators']} "
                             "creators (ops_summary view=wakes -> carousels.sources). Propose clusters with source carousels"
                             if src.get("posts") else "Find top girl carousels on IG and propose clusters with source carousels"),
                         carousel={"confirmed": len(conf), "proposed": len(props), "with_sources": len(sourced),
                                   "sources": {k: src.get(k) for k in ("posts", "carousels", "photos", "creators", "first_data_at")}
                                   | {"top": (src.get("top") or [])[:5]}}))
    if not conf:
        out.append(_cand("rosie", "carousel_cluster_proposed", f"cclu:wait:{week}:{len(sourced)}", "carousel_clusters", "Elle", "", today,
                         f"No carousel cluster confirmed yet: {len(sourced)} proposal(s) with market sources ready for Elle's brand check, "
                         f"{len(props) - len(sourced)} example(s) still need sources", carousel={"proposed_ids": [c["cluster_id"] for c in props][:10]}))
    else:
        for c in sourced:
            out.append(_cand("rosie", "carousel_cluster_proposed", f"cclu:{c['cluster_id']}:{c.get('rev', 1)}", c["cluster_id"], "Elle",
                             f"{c['cluster_id']} {c['name']}", today,
                             f"Carousel cluster {c['cluster_id']} {c['name']} proposed ({len(c['source_carousels'])} sources, market score "
                             f"{c.get('market_score')}): confirm / edit / retire with the brand check", carousel={"cluster_id": c["cluster_id"]}))
    plan = (d.get("plans") or {}).get(week)
    if not plan or not plan["items"]:
        return out
    live = [it for it in plan["items"] if it.get("status") != "dropped"]
    dl = _ts(plan["confirm_deadline"])
    rnd = int(plan.get("review_round") or 0)
    if plan["status"] == "proposed" or rnd:      # round 0 closes itself on confirm; a re-run round stays until acked
        diff = (plan.get("rerun_diffs") or [{}])[-1] if rnd else {}
        dtext = (f"re-run: +{len(diff.get('add') or [])} / -{len(diff.get('remove') or [])}, {len(diff.get('flag') or [])} desire flags "
                 f"({clean(diff.get('why'))[:60]}); " if rnd else "")
        out.append(_cand("strategist", "carousel_plan_review", f"cprev:{plan['plan_id']}:{rnd}", plan["plan_id"], "all accounts", "",
                         today, f"Carousel plan {plan['week_ict']}: {dtext}{len(live)} carousels proposed; propose changes before {ict(dl)}",
                         carousel=_ref(plan, deadline_ict=ict(dl))))
        out.append(_cand("rosie", "carousel_plan_elle", f"cpelle:{plan['plan_id']}:{rnd}", plan["plan_id"], "Elle", "", today,
                         f"Carousel plan for Elle's brand check: {dtext}{len(live)} carousels; auto-confirms {ict(dl)}",
                         carousel=_ref(plan, deadline_ict=ict(dl))))
    jobs, audits = d.get("jobs") or {}, d.get("audits") or {}
    if plan["status"] in CONFIRMED:
        for it in live:
            if len(active_ids(it, jobs, audits)) >= int(it.get("target_count") or 1):
                continue
            out.append(_cand("carousel_maker", "carousel_plan_confirmed", f"cpok:{plan['plan_id']}:{it['item_id']}", it["item_id"],
                             it["account"], it["cluster"], it.get("due_day") or today,
                             f"Make carousel {it['n']}: {it['cluster']} (format {it.get('format')}) · due {it.get('due_day')} · no text on slides",
                             carousel=_ref(plan, it, confirmed_by=plan.get("confirmed_by"), plan_rev=int(plan.get("rev") or 1))))
        t = now.astimezone(ICT)
        if t.weekday() > 2 or (t.weekday() == 2 and t.hour >= 12):     # checks from Wed 12:00 ICT (and Fri 12:00), once a day after
            by_acct = {}
            for it in live:
                by_acct.setdefault(it["account"], []).append(it)
            for acct, its in by_acct.items():
                pace = sum(1 for it in its if (it.get("due_day") or "9") < today or ((it.get("due_day") or "9") == today and t.hour >= 12))
                made = sum(len(active_ids(it, jobs, audits)) for it in its)
                if pace and made < min(pace, TARGET):
                    out.append(_cand("carousel_maker", "carousel_weekly_under_target", f"cunder:{plan['week']}:{acct}:{today}", acct, acct, "",
                                     today, f"{acct}: {made} of {TARGET} carousels made, behind pace ({pace} due by now)",
                                     carousel=_ref(plan, made=made, pace=pace, target=TARGET)))
    items = {it["item_id"]: it for it in plan["items"]}
    for j, job in jobs.items():
        it = items.get(job.get("item_id"))
        if not it or it.get("status") == "dropped":
            continue
        a = audits.get(j)
        failed = job.get("state") == "failed" or (job.get("state") == "completed" and job.get("outcome") not in (None, "", "complete"))
        if failed and not active_ids(it, jobs, audits):
            out.append(_cand("carousel_maker", "carousel_redo", f"credo:job:{j}", j, it["account"], it["cluster"], today,
                             f"Redo carousel {it['n']}: the job failed ({job.get('outcome') or job.get('state')})",
                             carousel=_ref(plan, it, failed="job " + str(job.get("outcome") or job.get("state")))))
        elif a and a.get("verdict") == "redo" and not active_ids(it, jobs, audits):
            out.append(_cand("carousel_maker", "carousel_redo", f"credo:audit:{j}:{a.get('at')}", j, it["account"], it["cluster"], today,
                             f"Redo carousel {it['n']}: " + "; ".join(a.get("fails") or ["the Analyst asked for a redo"])[:150],
                             carousel=_ref(plan, it, failed=(a.get("fails") or ["Analyst redo"])[:6])))
        elif job.get("state") == "completed" and not failed and not a:
            out.append(_cand("analyst", "carousel_audit_due", f"caudit:{j}", j, it["account"], it["cluster"], today,
                             f"Audit carousel {it['n']} (job {j}): format {it.get('format')}, brand refs "
                             f"{((it.get('brand_refs') or {}).get('brand_core') or {}).get('id')}/{((it.get('brand_refs') or {}).get('pos') or {}).get('id')}"
                             + (f", {len(job.get('overlay_files') or [])} overlay text file(s) found" if job.get("overlay_files") else ""),
                             carousel=_ref(plan, it, job_id=j, slides=job.get("slides"), overlay_files=len(job.get("overlay_files") or []))))
        elif a and a.get("verdict") == "approve":
            row = _cand("publisher", "carousel_ready_to_publish", f"cpub:{j}", j, it["account"], it["cluster"], today,
                        f"Carousel {it['n']} approved by the Analyst: prepare the post (job {j})", carousel=_ref(plan, it, job_id=j))
            if not post_switch_on():
                row["held"] = "carousel post switch is OFF: hold, nothing is queued or sent (Vincent turns it on)"
            if it.get("status") == "posted":
                row["state_hint"] = "done"
            out.append(row)
    tr = d.get("training") or {}
    if int(tr.get("rev") or 0) > 0:
        last = (tr.get("items") or [{}])[-1]
        out.append(_cand("carousel_maker", "carousel_training_added", f"ctrain:{tr['rev']}", f"training:{tr['rev']}", "Elle", "", today,
                         f"Elle's carousel training changed (rev {tr['rev']}): {clean(last.get('text') or last.get('link') or '')[:120]}",
                         carousel={"training_rev": tr["rev"], "item_ids": [x.get("id") for x in (tr.get("items") or [])[-5:]]}))
    return out


# ------------------------------------------------------------------ views (no secrets, no Test ids)
def registry_view(reg: dict | None = None, compact: bool = False) -> list[dict]:
    reg = reg if reg is not None else load_registry()
    order = {"confirmed": 0, "proposed": 1, "retired": 2}
    rows = []
    for c in sorted(reg["clusters"].values(), key=lambda c: (order.get(c.get("status"), 3), c["cluster_id"])):
        if compact and c.get("status") == "retired":
            continue
        rows.append({"cluster_id": c["cluster_id"], "name": c["name"], "format": c.get("format"), "status": c.get("status"),
                     "example": bool(c.get("example")), "sources": len(c.get("source_carousels") or []), "market_score": c.get("market_score"),
                     "desire": c.get("desire"), "confirmed_by": c.get("confirmed_by"),
                     **({} if compact else {"description": c.get("description"), "brand_note": c.get("brand_note"),
                                            "source_carousels": (c.get("source_carousels") or [])[:10], "market_score_how": c.get("market_score_how")})})
    return rows


def summary(now: datetime | None = None, compact: bool = False) -> dict:
    now = now or _now()
    d, reg = load(), load_registry()
    plan = (d.get("plans") or {}).get(week_of(now))
    tr = d.get("training") or {}
    ws = _load(Path(os.environ.get("CP_WAKE_STORE") or STATE / "wake_items.json"), {}) or {}
    cm = ((ws.get("bots") or {}).get("carousel_maker")) or {}   # the root tick records configured / enabled (secrets stay root 0600)
    if compact and not plan and not reg["clusters"]:
        return {"week": week_of(now), "plan": None, "clusters": [], "note": "no carousel plan or cluster yet",
                "sources": _source_brief(now)}
    met = metrics_inputs(d)
    clusters = registry_view(reg, compact)
    for r in clusters:
        m = met.get(r["cluster_id"])
        r["kpi"] = {k: int(m[k]) for k in ("posts", "reach", "saves", "sends")} if m else None
    out = {"week": week_of(now), "carousel_maker": {"configured": bool(cm.get("configured")), "enabled": bool(cm.get("enabled"))},
           "post_switch": "on" if post_switch_on() else "off (carousels are prepared, never posted)",
           "clusters": clusters, "clusters_confirmed": sum(1 for r in clusters if r["status"] == "confirmed"),
           "research_due": research_due(reg, now),
           "sources": _source_brief(now, top=12 if compact else 40),   # v246: watchlist carousels / photo posts (+ manual links)
           "training": {"rev": tr.get("rev", 0),
                        "items": [{k: x.get(k) for k in ("id", "kind", "text", "link", "by", "at")} for x in (tr.get("items") or [])[-(3 if compact else 20):]]}}
    if not plan:
        out["plan"] = None
        return out
    audits = d.get("audits") or {}
    items = []
    for it in plan["items"]:
        au = [audits[j] for j in it.get("carousel_ids") or [] if j in audits]
        items.append({"n": it["n"], "item_id": it["item_id"], "account": it["account"], "cluster": clean(it["cluster"]), "cluster_id": it["cluster_id"],
                      "format": it.get("format"), "desire": (it.get("desire") or {}).get("label"),
                      "brand_core": ((it.get("brand_refs") or {}).get("brand_core") or {}).get("id"),
                      "pos": ((it.get("brand_refs") or {}).get("pos") or {}).get("id"),
                      "brand_sections": [] if compact else (((it.get("brand_refs") or {}).get("brand_core") or {}).get("sections") or [])
                      + (((it.get("brand_refs") or {}).get("pos") or {}).get("sections") or []),
                      "due_day": it.get("due_day"), "status": it.get("status"), "source": it.get("source"), "locked": bool(it.get("locked")),
                      "carousel_ids": it.get("carousel_ids") or [], "why": clean(it.get("why"))[:160 if compact else 400],
                      "audit": ({k: au[-1].get(k) for k in ("verdict", "identity", "brand_pos_fit", "realism", "cluster_match", "slides", "overlay_text")}
                                if au else None)})
    per = {}
    for it in plan["items"]:
        if it.get("status") == "dropped":
            continue
        r = per.setdefault(it["account"], {"account": it["account"], "target": TARGET, "planned": 0, "made": 0, "approved": 0, "posted": 0})
        r["planned"] += 1
        r["made"] += 1 if it["status"] in ("made", "approved", "posted") else 0
        r["approved"] += 1 if it["status"] in ("approved", "posted") else 0
        r["posted"] += 1 if it["status"] == "posted" else 0
    dl = _ts(plan["confirm_deadline"])
    if compact:                            # ops_summary view=wakes stays small: the dashboard / CLI show the full plan
        items = [{k: i[k] for k in ("n", "item_id", "account", "cluster", "format", "due_day", "status")} | {
                  "brand": f"{i['brand_core']}/{i['pos']}", "audit": (i["audit"] or {}).get("verdict")} for i in items]
        for r in clusters:
            r.pop("confirmed_by", None)
            r.pop("desire", None) if not r.get("desire") else None
    out["plan"] = {"plan_id": plan["plan_id"], "week_ict": plan["week_ict"], "status": plan["status"],
                   "status_word": {"proposed": "Elle review", "elle_edited": "Elle edited", "confirmed": "confirmed by Elle",
                                   "auto_confirmed": "auto-confirmed", "superseded": "superseded",
                                   "no_confirmed_clusters": "waiting for Elle to confirm a carousel cluster"}.get(plan["status"], plan["status"]),
                   "confirm_deadline_ict": ict(dl), "confirmed_by": plan.get("confirmed_by"), "brand_check": plan.get("brand_check"),
                   "accounts": list(per.values()), "items": items, "skipped_accounts": plan.get("skipped_accounts") or [],
                   "rerun": (plan.get("rerun_diffs") or [None])[-1], "proposals": len(plan.get("proposals") or []), "rule": plan.get("rule"),
                   "notes": plan.get("notes") or []}
    if not compact:
        out["plan"]["history"] = [{k: h.get(k) for k in ("at", "by", "what")} for h in (plan.get("history") or [])[-12:]]
        out["log"] = (d.get("log") or [])[-8:]
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "show"
    if cmd == "tick":
        r = tick(dry="--dry" in argv)
        if "--dry" in argv:
            r["registry"] = registry_view(r.get("registry"), compact=True)
    elif cmd == "show":
        r = summary()
    elif cmd == "cmd" and len(argv) >= 3:
        bot, note = argv[1], argv[2]
        by = argv[argv.index("--by") + 1] if "--by" in argv else "Chief of Staff (server CLI)"
        if bot == "rosie" and "--by" not in argv:
            print("error: Rosie lines carry Elle's words; pass --by 'Elle (relayed by ...)'", file=sys.stderr)
            return 2
        try:
            check(bot, note)
        except Refused as exc:
            print("refused:", exc, file=sys.stderr)
            return 2
        r = tick(cmds=[{"id": "cli", "bot": bot, "note": note, "by": by, "at": _iso(_now())}])
    else:
        print(__doc__)
        return 2
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str)[:20000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
