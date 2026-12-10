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
  python3 core/carousel_plan.py cmd <bot> "<line>" --by "..."   COS route for the same commands (Rosie lines need Elle's words)
  python3 core/carousel_plan.py sync-old-list [--dry]   [cclist-1108] rewrite the OLD list (state/carousel_intelligence.json
                                                      clusters) from this registry now: confirmed clusters only (every tick does it)"""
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
REEL_ID = re.compile(r"^(?:V-?\d+|N?C\d+)$", re.I)        # Reel cluster ids (C1 ... C11, NC1 ...): never a carousel cluster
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
       "Analyst: AUDIT job= identity= brand= realism= cluster= us=0-100 slides= overlay=none|found verdict=. Carousel Maker: SUBMIT item= job=. "
       "Rosie (Elle's link) / Strategist: SOURCE link=https://www.instagram.com/p/<code>/ | words (v246: a carousel / photo post for "
       "carousels.sources). Analyst, carousel queue (carsrc-20261108, R-CAROUSEL-SOURCING): SCORE code=<shortcode> verdict=pass|fail "
       "score=0-100 us=0-100 brand=pass|fail copy=yes|no text=none|drop|needed slides=<n> cluster=CCn|none [format=<snake_case>] | why. "
       "No text on slides, ever. Applied within 1 minute; others are refused and logged.")
BC_SECTIONS = ["voice", "wardrobe", "world", "expressions", "always_never"]               # BC card fields a carousel must follow
POS_SECTIONS = ["persona", "viewer_value", "she_is_not", "control_format", "proof_signals"]  # POS card fields a carousel must follow
AUDIT_CHECKS = ("identity", "brand", "realism", "cluster")
US_FIT_MIN = 70     # R-CAROUSEL-POST-GATE; core/carousel_post.check refuses a post without it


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


# ------------------------------------------------------------------ poscards-1122 T13: carousel clusters work like Reel clusters
# Vincent Nov 22: "carousel also get their own Carousels cluster, same system like reels but for carousels". New CC clusters come from
# the automatic carousel labels (core/carousel_labels.run_clusters) after a duplicate check, a Gemini check and a second blind reader,
# only once R-NEW-CLUSTERS-ONLY is promoted; they are confirmed + provisional for 30 days, then live; Undo / rollback = retired.
# The pinned core/carousel_intelligence.create_cluster (marketing_carousel_cluster_save) still has no duplicate check: Needs Vincent.
CC_DUP_WORDS = 0.5          # word overlap (Jaccard) of name + format + description with a cluster that is not retired
CC_STOP = {"and", "the", "a", "an", "of", "to", "her", "his", "with", "in", "on", "or", "at", "for", "she", "is", "one"}
AUTO_BY = "carousel_labels (auto, poscards-1122 T13)"


def _cc_words(*texts) -> set:
    out = set()
    for w in re.split(r"[^a-z0-9]+", " ".join(str(t or "") for t in texts).lower()):
        if not w or w in CC_STOP:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def cc_dup_check_pure(cand: dict, registry: dict, scored: list[dict]) -> dict:
    """cand = {name, format, description, codes}; registry = carousel_clusters.json "clusters"; scored = [{code, cluster}] (carousels
    already in a CC cluster: the Analyst's score or a label fit). -> {"dup_of": "CCn" | None, "why"}. (a) word overlap 0.5+ of name +
    format + description with any CC cluster that is not retired; (b) more than half of its carousels already in one CC cluster.
    "A Format is never a cluster" is NOT applied: carousel clusters are format families by design."""
    cw = _cc_words(cand.get("name"), str(cand.get("format") or "").replace("_", " "), cand.get("description"))
    best = None
    for key, c in (registry or {}).items():
        if not isinstance(c, dict) or c.get("status") == "retired":
            continue
        cid = str(c.get("cluster_id") or key).upper()
        bw = _cc_words(c.get("name"), str(c.get("format") or "").replace("_", " "), c.get("description"))
        if not cw or not bw:
            continue
        j = len(cw & bw) / len(cw | bw)
        if j >= CC_DUP_WORDS and (best is None or j > best[1]):
            best = (cid, j)
    if best:
        return {"dup_of": best[0], "why": f"same as {best[0]} (name + format + description word overlap {best[1]:.2f})"}
    codes = [str(x) for x in cand.get("codes") or []]
    live = {str(c.get("cluster_id") or k).upper() for k, c in (registry or {}).items() if isinstance(c, dict) and c.get("status") != "retired"}
    of = {str(s.get("code")): str(s.get("cluster") or "").upper() for s in scored or [] if s.get("code")}
    count: dict = {}
    for code in codes:
        cid = of.get(code)
        if cid and CC_ID.match(cid) and (not live or cid in live):
            count[cid] = count.get(cid, 0) + 1
    hits = sorted(((n, cid) for cid, n in count.items() if n * 2 > len(codes)), reverse=True)
    if hits:
        return {"dup_of": hits[0][1], "why": f"{hits[0][0]} of {len(codes)} carousels are already in {hits[0][1]}"}
    return {"dup_of": None, "why": "no carousel cluster shares its words, and none holds most of its carousels"}


def auto_create_cluster(cand: dict, *, second: dict | None, now: datetime, provisional_days: int = 30,
                        self_approved: bool = False) -> str:
    """A new CC cluster from the automatic carousel labels: confirmed (no Elle confirm, R-NEW-CLUSTERS-ONLY) and provisional for
    provisional_days. cand = {name, format, description, codes, handles, sources: [{link, account, code}]}. Root only."""
    try:   # BIRTHGATE (Vincent Nov 30 "this applies to carousels as well"): the write point refuses with the verticals switch on
        import label_clusters as _LC
        if _LC._vt_mode() == "verticals" and not self_approved:   # C-SL17: only a pile past the birth gate (carousel_labels)
            raise Refused("carousel verticals are a closed list (R-CLUSTER-BIRTH): no new carousel cluster")
    except ImportError:
        pass
    fmt = re.sub(r"[^a-z0-9_]+", "_", str(cand.get("format") or cand.get("key") or "").lower()).strip("_")[:40]
    if not FORMAT.match(fmt):
        raise Refused(f"format {cand.get('format')!r}: a short snake_case name")
    with _locked() as (_d, reg):
        dup = cc_dup_check_pure(cand, reg["clusters"], [])
        if dup["dup_of"]:
            raise Refused(f"not created: {dup['why']}")
        cid = f"CC{reg['next']}"
        reg["next"] += 1
        until = now + timedelta(days=int(provisional_days))
        reg["clusters"][cid] = {
            "cluster_id": cid, "name": str(cand.get("name") or fmt)[:80], "format": fmt, "description": str(cand.get("description") or "")[:400],
            "desire": None, "status": "confirmed", "example": False, "note": None,
            "source_carousels": [dict(s, added_by=AUTO_BY, added_at=_iso(now)) for s in (cand.get("sources") or [])[:12]],
            "market_score": None, "market_score_how": None, "proposed_by": AUTO_BY, "proposed_at": _iso(now),
            "confirmed_by": ("server (R-CLUSTER-BIRTH: passed the birth gate, approved itself; Vincent can Undo)" if self_approved else
                             "auto (R-NEW-CLUSTERS-ONLY: duplicate check + second blind reader)"), "confirmed_at": _iso(now),
            "brand_note": None, "owner_words": None, "updated_at": _iso(now), "rev": 1,
            "state": "provisional", "provisional_until": _iso(until), "second_read": dict(second or {}),
            "evidence": f"{len(cand.get('codes') or [])} carousels from {len(cand.get('handles') or [])} creators",
            "history": [{"at": _iso(now), "by": AUTO_BY, "what": f"created provisional until {until.date().isoformat()} (Undo in Vincent's weekly digest)"}]}
        reg["history"].append({"at": _iso(now), "by": AUTO_BY, "what": f"{cid} created (provisional)"})
    return cid


def cc_set_state(cid: str, *, promote: bool, now: datetime, who: str) -> None:
    """positioning_values: promote a provisional CC cluster to live, or roll it back / Undo it (status retired)."""
    cid = str(cid or "").upper()
    with _locked() as (_d, reg):
        c = reg["clusters"].get(cid)
        if not isinstance(c, dict):
            raise Refused(f"{cid} is not in the carousel cluster registry")
        if promote:
            c.update(state="live", promoted_at=_iso(now))
        else:
            c.update(status="retired", state="rolled_back", retired_at=_iso(now), rolled_back_at=_iso(now))
        c["updated_at"] = _iso(now)
        _hist(c, now, who, "promoted to live (30 days, no rollback)" if promote else "rolled back / undone: retired")
        reg["history"].append({"at": _iso(now), "by": who, "what": f"{cid} {'promoted' if promote else 'retired (rollback)'}"})


def cc_due_promotions(reg: dict, now: datetime) -> list[str]:
    """Provisional CC clusters whose 30 days ran out without a rollback."""
    out = []
    for key, c in (reg.get("clusters") or {}).items():
        if isinstance(c, dict) and c.get("state") == "provisional" and c.get("status") == "confirmed":
            until = _ts(c.get("provisional_until"))
            if until and now >= until:
                out.append(str(c.get("cluster_id") or key))
    return sorted(out)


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





def resolve_active_model_desire(model_id: str | None = None, state_dir: Path | None = None) -> dict:
    """Resolve active/winning desire for a model via story_image_feed.resolve_active_model_desire (zero raw USD)."""
    sdir = Path(state_dir) if state_dir is not None else STATE
    try:
        import story_image_feed as _SIF
        return _SIF.resolve_active_model_desire(model_id=model_id, state_dir=sdir)
    except Exception:  # noqa: BLE001
        return {"desire_key": "", "desire_name": "", "sells": "", "truth_tier": "unverified"}


def _model_id_for_profile(profile_id: str | None, state_dir: Path | None = None) -> str:
    sdir = Path(state_dir) if state_dir is not None else STATE
    mdoc = _load(sdir / "models.json", {}) or {}
    if profile_id and isinstance(mdoc.get("accounts"), dict):
        rec = mdoc["accounts"].get(str(profile_id))
        if isinstance(rec, dict) and rec.get("model"):
            return str(rec["model"]).strip().upper()
    return str(mdoc.get("default") or "M1").strip().upper()


def _stamp_carousel_desire_and_dna(
    it: dict,
    bk: dict | None = None,
    *,
    model_id: str | None = None,
    state_dir: Path | None = None,
    heuristics: list[str] | None = None,
) -> dict:
    """Default desire from active model desire when None/empty, and attach deterministic stimulus_dna."""
    if not isinstance(it, dict):
        return it
    sdir = Path(state_dir) if state_dir is not None else STATE
    desire_obj = it.get("desire")
    dk = ""
    if isinstance(desire_obj, dict):
        dk = str(desire_obj.get("key") or "").strip()
    elif isinstance(desire_obj, str):
        dk = desire_obj.strip()
        if dk:
            it["desire"] = {"key": dk, "label": ((bk or {}).get("desires") or {}).get(dk, dk)}

    if not dk:
        mid = model_id or _model_id_for_profile(it.get("profile_id"), state_dir=sdir)
        active = resolve_active_model_desire(mid, state_dir=sdir)
        dk = str(active.get("desire_key") or "").strip()
        if dk:
            label = ((bk or {}).get("desires") or {}).get(dk) or active.get("desire_name") or dk
            it["desire"] = {"key": dk, "label": label}

    try:
        import stimulus_dna as _SDNA
        _ = heuristics  # legacy compatibility
        geno = _SDNA.encode_genotype(
            str(it.get("format") or "carousel"),
            dk,
        )
        genes = geno.get("genes") or {}
        it["stimulus_dna"] = {
            "dna_id": geno.get("dna_id"),
            "format": genes.get("format") or "carousel",
            "desire": genes.get("desire") or "",
            "us_scene": genes.get("us_scene") or "",
            "outfit": genes.get("outfit") or "",
            "valid_genotype": bool(geno.get("valid_genotype")),
        }
    except Exception:  # noqa: BLE001
        pass
    return it


def pick(now: datetime, week: str, reg: dict, inp: dict) -> dict:
    """The rule (pure): 3 items per active account over the confirmed carousel clusters (2+ when 2+ exist). None confirmed: no items."""
    ranked = rank_clusters(reg, inp["met"])
    items = []
    if ranked:
        top = ranked[:2]
        refs = inp.get("refs") or {}
        flow = _flow_orders(ranked, inp, now)   # [cartest-1108] R-CAROUSEL-*: a running carousel Test / Production lane decides the clusters
        for a in list(inp["acc"]["active"]) + flow["extra"]:
            order = flow["orders"].get(a["profile_id"]) or [top[n % len(top)] for n in range(TARGET)]   # 2+ clusters: best, second, best
            days = _due_days(week, now, len(order))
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
                _stamp_carousel_desire_and_dna(items[-1], inp.get("bank") or {})
    for it in items:   # [cartest-1108] the carousel Test / lane each item feeds (core/carousel_flow.py; the Publisher posts into it)
        f = (flow["tests"] if ranked else {}).get((it["profile_id"], it["cluster_id"]))
        if f:
            it["flow"] = f
    return {"items": items, "ranked": [{k: r[k] for k in ("cluster_id", "name", "rank", "data", "score")} for r in ranked],
            "skipped_accounts": inp["acc"]["skipped"]}


def _flow_orders(ranked: list[dict], inp: dict, now: datetime | None = None) -> dict:
    """[cartest-1108] Vincent 2026-11-08 "incorporate carousels testing and production same as our current productions and stage reels":
    core/carousel_flow.py lanes (R-CAROUSEL-*). An account's open carousel Tests (Stage A / USR repair) make one post each
    in that Test's cluster (Vincent Nov 8: 1 post decides); each carousel Production lane adds one carousel per Mon / Thu release batch,
    so 2 a week (Vincent 2026-11-22, R-CAROUSEL-PACE; carousel_flow.prod_week_count); a Reel-qualified tester with
    a carousel lane joins the plan. No lanes (or the flow cannot load) = the v245 pick unchanged."""
    out = {"orders": {}, "extra": [], "tests": {}}
    try:
        import carousel_flow as CF
        lanes = CF.plan_lanes() or {}
        per_week = CF.prod_week_count(now)
    except Exception:  # noqa: BLE001
        return out
    by = {r["cluster_id"]: r for r in ranked}
    active = {a["profile_id"] for a in inp["acc"]["active"]}
    for pid, row in lanes.items():
        order = []
        for ln in row.get("lanes") or []:
            r = by.get(ln.get("cluster_id"))
            if not r:
                continue
            order += [r] * (per_week if ln.get("stage") == "production" else max(1, int(ln.get("count") or 1)))
            out["tests"][(pid, r["cluster_id"])] = {"stage": ln.get("stage"), "test_id": ln.get("test_id")}
        if order:
            out["orders"][pid] = order
            if pid not in active:
                out["extra"].append({"profile_id": pid, "account": row.get("account") or pid})
    return out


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


def link_off_plan(plan: dict, jobs: dict, reg: dict, now: datetime) -> list[str]:
    """Elle picks the cluster when she sends a source (R-CAROUSEL-SOURCING), so a job can land on a cluster x account with no open slot this week. It still needs its audit wake, redo and
    hand-off to the Publisher, and those run per plan item: give it one (Audit Nov 8). Only a confirmed CC cluster on a job with an account; link_jobs has already had its turn."""
    taken = {j for it in plan["items"] for j in it.get("carousel_ids") or []}
    added = []
    for j in sorted(jobs.values(), key=lambda x: x.get("created_at") or 0):
        m = re.match(r"CC\d+\b", str(j.get("cluster") or "").upper())
        if j["job_id"] in taken or j.get("state") == "cancelled" or not m or not j.get("account"):
            continue
        try:
            cl = _cluster(reg, m.group(0))
        except Refused:
            continue
        pid = j["account"]
        base = next((x for x in plan["items"] if x.get("profile_id") == pid), plan["items"][0] if plan["items"] else {})
        handle = base.get("account") if base.get("profile_id") == pid else None
        if not handle:
            try:
                import carousel_flow as CF
                handle = next((a["account"] for a in CF.eligible_accounts() if a["profile_id"] == pid), None)
            except Exception:  # noqa: BLE001
                handle = None
        it = {"item_id": "", "account": handle or pid, "profile_id": pid, "rank": None, "why": "a passed source Elle sent to this cluster", "numbers": {}, "okr": base.get("okr") or [],
              "brand_refs": base.get("brand_refs") or {}, "target_count": 1, "due_day": now.astimezone(ICT).date().isoformat(), "carousel_ids": [j["job_id"]], "status": "made", "source": "sourcing",
              "added_at": _iso(now), "cluster_id": cl["cluster_id"], "cluster": f"{cl['cluster_id']} {cl['name']}", "format": cl.get("format"),
              "desire": ({"key": cl["desire"], "label": cl["desire"]} if cl.get("desire") else None)}
        _stamp_carousel_desire_and_dna(it, None)
        plan["items"].append(it)
        taken.add(j["job_id"])
        added.append(j["job_id"])
    if added:
        _number(plan)
    return added


# ------------------------------------------------------------------ commands (wake_ack notes / COS CLI)
VERB_BOT = {"CONFIRM": "rosie", "EDIT": "rosie", "DROP": "rosie", "ADD": "rosie", "TRAIN": "rosie",
            "CLUSTER_CONFIRM": "rosie", "CLUSTER_EDIT": "rosie", "CLUSTER_RETIRE": "rosie",
            "PROPOSE": "strategist", "CLUSTER_PROPOSE": "strategist", "AUDIT": "analyst", "SUBMIT": "carousel_maker",
            "RERUN": ("rosie", "strategist", "chief"),
            "SOURCE": ("rosie", "strategist", "chief"),      # v246: a carousel source post link (core/carousel_sources.py)
            "SCORE": "analyst"}                              # carsrc-20261108: the Analyst's read of a queued market carousel
VERB = re.compile(r"^\s*(CLUSTER_PROPOSE|CLUSTER_CONFIRM|CLUSTER_EDIT|CLUSTER_RETIRE|CONFIRM|EDIT|DROP|ADD|TRAIN|PROPOSE|AUDIT|SUBMIT|RERUN|SOURCE|SCORE)\b", re.I)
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
            need = ("job",) + AUDIT_CHECKS + ("us", "slides", "verdict")
            miss = [k for k in need if k not in a]
            if miss:
                raise Refused("AUDIT needs " + ", ".join(f"{k}=" for k in miss))
            if a["verdict"] not in ("approve", "redo") or any(a[k] not in ("pass", "fail") for k in AUDIT_CHECKS) \
                    or a.get("overlay", "none") not in ("none", "found"):
                raise Refused("AUDIT values: identity/brand/realism/cluster pass|fail, overlay none|found, verdict approve|redo")
            if not re.fullmatch(r"\d{1,3}", a["us"]) or int(a["us"]) > 100:
                raise Refused("AUDIT us= is the finished carousel's US fit, 0-100")
        if c["verb"] == "SUBMIT" and not (a.get("job") and re.fullmatch(r"\d{1,2}", a.get("item", ""))):
            raise Refused("SUBMIT needs item=<n> job=<bridge job id>")
        if c["verb"] == "SOURCE":                 # v246: one Instagram post link per line (Reels / Stories refused)
            import carousel_sources as CS
            try:
                CS.parse_link(a.get("link"))
            except CS.Refused as exc:
                raise Refused(str(exc))
        if c["verb"] == "SCORE":                  # carsrc-20261108: core/carousel_sourcing.py checks the fields (R-CAROUSEL-SOURCING)
            import carousel_sourcing as CSG
            err = CSG.check_score(a, c["text"])
            if err:
                raise Refused(err)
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
        if v == "SCORE":                           # carsrc-20261108: the Analyst's verdict on a queued market carousel
            import carousel_sourcing as CSG
            try:
                res.append(CSG.apply_score(a, c["text"], who, now))
            except CSG.Refused as exc:
                raise Refused(str(exc))
            continue
        if v == "CLUSTER_PROPOSE":
            src = _sources({"sources": c["sources"]})
            if a.get("id"):
                cl = _cluster(reg, a["id"], need_confirmed=False)
                if cl.get("status") not in ("proposed",):
                    raise Refused(f"{cl['cluster_id']} is {cl['status']}: the Strategist adds sources / a score only to a proposal")
            else:
                dup = cc_dup_check_pure({"name": a["name"], "format": a["format"], "description": c["text"]}, reg["clusters"], [])
                if dup["dup_of"]:   # poscards-1122 T13: the duplicate check at this write point too
                    raise Refused(f"{dup['why']}: add your sources to it with CLUSTER_PROPOSE id={dup['dup_of']} (or name a different format)")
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
            us_fit = int(a["us"]) if str(a.get("us") or "").isdigit() else None
            if us_fit is None or us_fit < US_FIT_MIN:
                fails.append(f"US fit {us_fit if us_fit is not None else 'missing'} under {US_FIT_MIN}")
            verdict = "redo" if (fails or a["verdict"] == "redo") else "approve"
            d.setdefault("audits", {})[j] = {"job_id": j, "identity": a["identity"], "brand_pos_fit": a["brand"], "realism": a["realism"],
                                            "cluster_match": a["cluster"], "us_fit": us_fit, "slides": slides, "overlay_text": "found" if overlay else "none",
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
    _stamp_carousel_desire_and_dna(it, bk)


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


# ------------------------------------------------------------------ [cclist-1108] the OLD carousel cluster list = a derived copy
# ONE source of truth = this registry. state/carousel_intelligence.json "clusters" (the 2026-09-23 CC1-CC5 'context x tension'
# list) is still what core/carousel_intelligence.clusters() returns (pinned module), and that is what the connector's
# marketing_carousel_test_create / marketing_carousel_post_save and the dashboard check a cluster id against. So every tick
# (the 30-minute timer, and the 1-minute wake tick right after a cluster command) rewrites that list from the registry:
# CONFIRMED clusters only (a Test is only made on a cluster Elle confirmed), Elle's ids and names. The old CC1-CC5 meant other
# clusters (themes, not formats): archived once to state/carousel_clusters_legacy.json with the name / format mapping below,
# never renamed. A saved carousel that carried an old id keeps it under legacy_strategy_cluster (with the suggested registry
# id); one that carries a registry id that is not confirmed keeps it under parked_strategy_cluster (it comes back when the id
# is confirmed). Either way analysis.strategy_cluster goes unknown, so clusters() cannot surface an unconfirmed id as
# "evidence derived". Anything else written into the list (marketing_carousel_cluster_save create / update) is dropped on the
# next tick and kept in the archive's "dropped" list.
OLD_LIST = STATE / "carousel_intelligence.json"
OLD_ARCHIVE = STATE / "carousel_clusters_legacy.json"
OLD_SRC = "state/carousel_clusters.json"
OLD_NOTE = ("DERIVED COPY, do not edit: written by core/carousel_plan.py (tick) from state/carousel_clusters.json, Elle's carousel "
            "cluster registry, CONFIRMED clusters only. The Strategist proposes (CLUSTER_PROPOSE); Elle confirms / edits / retires "
            "(CLUSTER_CONFIRM / CLUSTER_EDIT / CLUSTER_RETIRE via Rosie). Anything else written here is dropped on the next tick "
            "(kept in state/carousel_clusters_legacy.json).")
OLD_DNA = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
LEGACY_MAP = {   # old id -> (registry id, how): by the old cluster's name + the format of its saved carousels; a suggestion only
    "CC1": ("CC2", "At-home outfit x personal attention: apartment / bedroom outfit shots, 3 of its 4 saved carousels are mirror "
                   "poses -> Mirror selfies"),
    "CC2": ("CC1", "Team jersey x shared-interest attraction: jersey selfies with body framing -> Selfie dumps"),
    "CC3": ("CC3", "Personal day diary x girlfriend proximity: selfies mixed with food / outdoor moments -> Photo dumps"),
    "CC4": ("CC5", "Neighborhood outfit x public desirability: a two-pose outdoor outfit set -> Short sets (2-3 slides)"),
    "CC5": ("CC4", "Beach sunset x aspirational desirability: a 4-slide scenic outfit / pose set -> Multi-photo dumps (4-7 slides), "
                   "weak match"),
}


def _cc_key(cid: str):
    cid = str(cid)
    return (int(cid[2:]) if cid[2:].isdigit() else 10 ** 6, cid)


def _old_entry(c: dict) -> dict:
    ms, n = c.get("market_score"), len(c.get("source_carousels") or [])
    return {"id": c["cluster_id"], "label": c.get("name") or c["cluster_id"], "format": c.get("format"),
            "fit_grade": "CONFIRMED by Elle (carousel cluster registry)",
            "evidence_level": (f"market score {ms}/100, " if ms is not None else "UNSCORED, ") + f"{n} source carousel(s)",
            "original_pattern": c.get("description") or "", "dna": {k: "" for k in OLD_DNA}, "position_translation": "",
            "guardrail": "", "desire": c.get("desire"), "created_at": c.get("confirmed_at") or c.get("proposed_at"),
            "evidence_domain": "carousel", "registry_status": c.get("status"), "registry_rev": c.get("rev"),
            "derived_from": OLD_SRC, "note": OLD_NOTE}


def sync_old_list(reg: dict | None = None, now: datetime | None = None, dry: bool = False,
                  path: Path | None = None, archive: Path | None = None) -> dict:
    """Rewrite the old list from the registry (see the block above). Idempotent: the file is written only when it changes."""
    reg = reg if reg is not None else load_registry()
    now, path, archive = now or _now(), path or OLD_LIST, archive or OLD_ARCHIVE
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except FileNotFoundError:
        raw, data = None, {"schema_version": "carousel-intelligence.v1", "records": [], "clusters": []}
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"old list unreadable ({type(exc).__name__}), left as is"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "old list is not an object, left as is"}
    conf = sorted(confirmed_clusters(reg), key=lambda c: _cc_key(c["cluster_id"]))
    ids = {c["cluster_id"] for c in conf}
    arc = _load(archive, None)
    first = not isinstance(arc, dict)
    if first:
        arc = {"v": 1, "note": "The OLD carousel cluster list (state/carousel_intelligence.json, 2026-09-23, 'context x tension' "
                               "themes). Retired by [cclist-1108]: Elle's registry (state/carousel_clusters.json) is the only "
                               "carousel cluster list; these ids meant OTHER clusters than the registry's CC1-CC5. maps_to is a "
                               "suggestion by name / format, never applied.",
               "archived_at": _iso(now), "map": {k: {"maps_to": v[0], "how": v[1]} for k, v in LEGACY_MAP.items()},
               "clusters": [], "legacy_records": [], "dropped": []}
    stray = [x for x in data.get("clusters") or [] if isinstance(x, dict) and x.get("derived_from") != OLD_SRC]
    rep = {"ok": True, "first_run": first, "confirmed": [c["cluster_id"] for c in conf], "dropped": [], "parked": [],
           "restored": [], "written": False}
    if first:
        arc["clusters"] = [{**x, "maps_to": LEGACY_MAP.get(str(x.get("id")), (None, ""))[0],
                            "maps_how": LEGACY_MAP.get(str(x.get("id")), (None, "no match"))[1]} for x in stray]
    elif stray:
        arc["dropped"] = (arc.get("dropped") or [])[-199:] + [{"at": _iso(now), "cluster": x} for x in stray]
        rep["dropped"] = [str(x.get("id")) for x in stray]
    old_labels = {str(x.get("id")): x.get("label") for x in arc.get("clusters") or []}
    for r in data.get("records") or []:
        a = r.get("analysis") if isinstance(r, dict) else None
        if not isinstance(a, dict):
            continue
        sc = a.get("strategy_cluster") if isinstance(a.get("strategy_cluster"), dict) else {}
        val, cid = str(sc.get("value") or "").strip(), str(r.get("content_id") or "")
        if val and sc.get("status") != "unknown":
            if not first and val in ids:
                continue
            if first:
                to, how = LEGACY_MAP.get(val, (None, "no match"))
                r["legacy_strategy_cluster"] = {**sc, "old_label": old_labels.get(val), "maps_to": to, "maps_how": how,
                                                "parked_at": _iso(now)}
                arc["legacy_records"].append({"content_id": cid, "old_id": val, "old_label": old_labels.get(val), "maps_to": to})
                why = f"old CC1-CC5 id {val} ({old_labels.get(val) or '?'}), suggested registry id {to or 'none'}"
            else:
                r["parked_strategy_cluster"] = {**sc, "parked_at": _iso(now)}
                why = f"{val} is not a confirmed carousel cluster ({(reg['clusters'].get(val) or {}).get('status') or 'unknown id'})"
            a["strategy_cluster"] = {"value": "", "status": "unknown", "confidence": "unknown", "evidence_ref_ids": [],
                                     "note": f"[cclist-1108] parked: {why}. Assign a confirmed carousel cluster to use it again."}
            rep["parked"].append({"content_id": cid, "id": val})
        else:
            pk = r.get("parked_strategy_cluster")
            if isinstance(pk, dict) and str(pk.get("value") or "") in ids:
                a["strategy_cluster"] = {k: pk.get(k) for k in ("value", "status", "confidence", "evidence_ref_ids", "note")}
                r.pop("parked_strategy_cluster", None)
                rep["restored"].append({"content_id": cid, "id": pk.get("value")})
    meta = {"note": OLD_NOTE, "source": OLD_SRC, "rule": "confirmed carousel clusters only",
            "registry": {k: v.get("status") for k, v in sorted(reg["clusters"].items(), key=lambda kv: _cc_key(kv[0]))},
            "old_cc1_cc5": "archived in state/carousel_clusters_legacy.json (other clusters than the registry's; mapping there)"}
    out = {"_derived": meta, **{k: v for k, v in data.items() if k not in ("_derived", "clusters")},
           "clusters": [_old_entry(c) for c in conf]}
    out.setdefault("schema_version", "carousel-intelligence.v1")
    out.setdefault("records", [])
    text = json.dumps(out, indent=2, ensure_ascii=False)
    rep["clusters"] = len(out["clusters"])
    if dry:
        rep["would_write"] = text != raw
        return rep
    if text != raw or first or rep["dropped"]:
        try:
            again = path.read_text(encoding="utf-8") if raw is not None else None
        except OSError:
            again = None
        if again != raw:
            return {**rep, "ok": False, "error": "old list changed while syncing; the next tick retries"}
        if first or rep["dropped"]:
            _dump(archive, arc)
        if text != raw:
            mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
            tmp = path.with_name(path.name + ".cclist.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.chmod(tmp, mode)                  # keep the old file's mode (the dashboard + the hole-mcp write worker write it too)
            os.replace(tmp, path)
            rep["written"] = True
    return rep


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
        for _j in link_off_plan(plan, js, reg, now):
            _log(d, now, "auto:sourcing", f"job {_j}: added to the plan, its cluster had no open slot this week")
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
        try:   # [cclist-1108] the old carousel cluster list (carousel_intelligence.json) = a derived copy of this registry
            rep["old_list"] = sync_old_list(reg, now)
        except Exception as exc:  # noqa: BLE001 - never stops the tick
            rep["old_list"] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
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
                   pos=((it.get("brand_refs") or {}).get("pos") or {}).get("id"), carousel_ids=(it.get("carousel_ids") or [])[:6],
                   stimulus_dna=it.get("stimulus_dna"))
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


AUDIT_EC = "EC-1"   # core/carousel_post.AUDIT_EC: a carousel copy job is one carousel (ap1129 C2)


def _lane_test(it: dict) -> str | None:
    """The carousel Test the flow's lanes name for this item's account + cluster (core/carousel_flow.plan_lanes); None if none."""
    try:
        import carousel_flow as CF
        row = (CF.plan_lanes() or {}).get(it.get("profile_id")) or {}
        return next((ln.get("test_id") for ln in row.get("lanes") or [] if ln.get("cluster_id") == it.get("cluster_id")
                     and ln.get("test_id")), None)
    except Exception:  # noqa: BLE001
        return None


def _late_publish(d: dict, week: str, today: str) -> list[dict]:
    """ap1129 C2: the Publisher's wake below looks at THIS week's plan only, so a carousel finished in an earlier week lost its
    wake when the week rolled over (the Nov 11 / Nov 16 CC4 copies). A job of an earlier week that Elle approved in HoleBot
    Review (R-COO-CONTENT-OK) and that is not queued or posted wakes the Publisher once more, with the lane's carousel Test.
    carousel_post.check() stays the gate; nothing is queued here."""
    jobs, out = d.get("jobs") or {}, []
    cur = {it.get("item_id") for it in ((d.get("plans") or {}).get(week) or {}).get("items") or []}
    items, plan_of = {}, {}
    for wk, p in sorted((d.get("plans") or {}).items()):
        if wk >= week or not isinstance(p, dict) or not p.get("plan_id"):
            continue
        for it in p.get("items") or []:
            if it.get("item_id") and it.get("status") != "dropped":
                items[it["item_id"]], plan_of[it["item_id"]] = it, p
    if not any((j.get("item_id") in items and j.get("item_id") not in cur) for j in jobs.values()):
        return out
    try:
        import content_ok as CO
        ok = CO.load().get("items") or {}
    except Exception:  # noqa: BLE001  unreadable = nothing approved (never a wake on a guess)
        return out
    posted = _posted()
    for j, job in jobs.items():
        it = items.get(job.get("item_id"))
        if not it or job.get("item_id") in cur or job.get("state") != "completed" or posted.get(j) not in (None, "failed", "cancelled"):
            continue
        ecs = sorted(k.split("|", 1)[1] for k, r in ok.items()
                     if k.startswith(f"carousel:{j}|") and isinstance(r, dict) and r.get("state") == "approved")
        if not ecs:
            continue
        row = _cand("publisher", "carousel_ready_to_publish", f"cpub:{j}:ok", j, it.get("account"), it.get("cluster"), today,
                    f"Carousel approved by Elle: post it (job {j}, {ecs[0]})",
                    carousel=_ref(plan_of[job["item_id"]], it, job_id=j, ec_id=ecs[0], test_id=job.get("test_id") or _lane_test(it),
                                  profile_id=it.get("profile_id")))
        if not post_switch_on():
            row["held"] = "carousel post switch is OFF: hold, nothing is queued or sent (Vincent turns it on)"
        out.append(row)
    return out


# carousel2-1202 (R-LAUNCH-HOLD; Vincent Dec 2 ~05:30 ICT: "i dont top up on purpose so we can finish upgrading so i dont waste money
# on unfinished and half ass thing"): the carousel MAKING hold. While state/carousels_hold.json says on=true, every wake that asks the
# Carousel Maker to make or redo a carousel (a paid job: Higgsfield first, WaveSpeed fallback) is born and kept "held" by the wake
# dispatcher, never sent. The Analyst's scoring and audits, the Publisher's wake, the Strategist / Rosie plan wakes and Elle's own
# Review buttons are not touched. Missing file = no hold; unreadable or an odd value = held (no paid carousel on a doubt).
MAKING_EVENTS = ("carousel_plan_confirmed", "carousel_weekly_under_target", "carousel_redo", "carousel_copy_due")
HOLD_FILE = "carousels_hold.json"


def making_hold(path: Path | None = None) -> str | None:
    """The hold words (str) while carousel making is held, else None. Read at call time (tests point STATE elsewhere)."""
    p = path or STATE / HOLD_FILE
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "carousel making held: state/carousels_hold.json is unreadable (no paid carousel job on a doubt)"
    if not isinstance(d, dict) or d.get("on") not in (True, False):
        return "carousel making held: state/carousels_hold.json has no clear on true / false (no paid carousel job on a doubt)"
    if d["on"] is False:
        return None
    return clean(f"carousel making held ({d.get('rule') or 'hold'}, {d.get('by') or 'Vincent'} since {d.get('since') or '?'}): "
                 f"{d.get('words') or ''}; lifting it sends this wake")[:200]


def hold_making(rows: list[dict], why: str | None) -> list[dict]:
    """Marks the Carousel Maker's making wakes held (the dispatcher keeps a held item from ever waking). Other rows untouched."""
    if why:
        for r in rows:
            if r.get("event") in MAKING_EVENTS:
                r["held"] = why
    return rows


def candidates(now: datetime, d: dict | None = None, reg: dict | None = None) -> list[dict]:
    return hold_making(_candidates(now, d, reg), making_hold())


def _candidates(now: datetime, d: dict | None = None, reg: dict | None = None) -> list[dict]:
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
    out += _late_publish(d, week, today)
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
                        f"Carousel {it['n']} approved by the Analyst: prepare the post (job {j})",
                        carousel=_ref(plan, it, job_id=j, ec_id=AUDIT_EC, test_id=_lane_test(it)))   # ap1129 C2: the Test to post to
            if not post_switch_on():
                row["held"] = "carousel post switch is OFF: hold, nothing is queued or sent (Vincent turns it on)"
            if it.get("status") == "posted":
                row["state_hint"] = "done"
            out.append(row)
    tr = d.get("training") or {}
    if int(tr.get("rev") or 0) > 0:
        last = _training_item_view((tr.get("items") or [{}])[-1], tr)
        out.append(_cand("carousel_maker", "carousel_training_added", f"ctrain:{tr['rev']}", f"training:{tr['rev']}", "Elle", "", today,
                         f"Elle's carousel training changed (rev {tr['rev']}): {clean(last.get('text') or last.get('link') or '')[:120]}",
                         carousel={"training_rev": tr["rev"], "item_ids": [x.get("id") for x in (tr.get("items") or [])[-5:]]}))
    return out


def _training_item_view(x: dict, tr: dict | None = None) -> dict:
    """Normalize a training entry so legacy/structured {title, rules} records never return text=None."""
    if not isinstance(x, dict):
        return {"id": None, "kind": "text", "text": None, "link": None, "by": None, "at": None}
    tr = tr if isinstance(tr, dict) else {}
    txt = x.get("text")
    if not (isinstance(txt, str) and txt.strip()):
        parts = []
        if x.get("title"):
            parts.append(str(x["title"]).strip())
        rules = x.get("rules")
        if isinstance(rules, list):
            parts.extend(str(r).strip() for r in rules if str(r or "").strip())
        elif isinstance(rules, str) and rules.strip():
            parts.append(rules.strip())
        txt = " | ".join(parts) if parts else None
    link = x.get("link")
    kind = x.get("kind") or ("link" if link else "text")
    return {
        "id": x.get("id"),
        "kind": kind,
        "text": txt,
        "link": link,
        "by": x.get("by") or tr.get("updated_by"),
        "at": x.get("at") or tr.get("updated_at"),
    }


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
                        "items": [_training_item_view(x, tr) for x in (tr.get("items") or [])[-(3 if compact else 20):]]}}
    try:   # [cartest-1108] the carousel Test flow (R-CAROUSEL-*): stages, cards, decisions, batches - same view for every bot
        import carousel_flow as CF
        out["flow"] = CF.summary(compact=compact)
    except Exception as exc:  # noqa: BLE001
        out["flow"] = {"error": f"{type(exc).__name__}"}
    if not plan:
        out["plan"] = None
        return out
    audits = d.get("audits") or {}
    items = []
    for it in plan["items"]:
        au = [audits[j] for j in it.get("carousel_ids") or [] if j in audits]
        items.append({"n": it["n"], "item_id": it["item_id"], "account": it["account"], "cluster": clean(it["cluster"]), "cluster_id": it["cluster_id"],
                      "format": it.get("format"), "desire": (it.get("desire") or {}).get("label"),
                      "desire_key": (it.get("desire") or {}).get("key"), "stimulus_dna": it.get("stimulus_dna"),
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
    elif cmd == "sync-old-list":
        if "--dry" in argv:
            r = sync_old_list(dry=True)
        else:
            with _locked() as (_d, reg):
                r = sync_old_list(reg)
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
