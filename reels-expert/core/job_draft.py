"""job_draft (autopilot wiring Task 4.3, Nov 28 2026): the server drafts a COMPLETE bridge job from the card, so the Producer
gets a Reel job with nothing missing and keeps only what needs a model (frame scoring, prompt writing).

Measured (week to Nov 28): 95 Producer items blocked on a missing task id or attachment. Root cause (Nov 27 diagnosis): the batch
slot knows the Test's HoleOS task id, the copy card the batch names does not, and the Producer copied fields by hand.

What a draft is: the exact arguments of the connector tool `bridge_draft_job` (task_id, account, cluster, Test, the card's real
EC / RV ids, brief, plan with route + budget, deliverables), plus the inputs it rests on (the source file on disk and its length).
It is checked with the bridge's OWN contract (/opt/dot-bridge/bridge/contract.py validate(), loaded read-only) on the job the
bridge would build from it.

Money rule: drafting never starts or pays for a render. This module never POSTs, never writes the bridge database (it is opened
mode=ro), never claims a job. Only the Producer sends a draft (bridge_draft_job), as before; the bridge's caps still decide.
Idempotent: one card = one draft, keyed by the EC id; the job id is fixed by batch day + Test + cluster + card + RV, so the same
draft sent twice is refused by the bridge as a duplicate. A card that already has a bridge job in ANY state is never drafted.

Modes (state/job_draft.json {"mode": "off" | "shadow" | "on"}; missing or unreadable = shadow):
  shadow  drafts are written to state/job_draft_compare.json only, and compared with the job the Producer sends for that card
  on      also: a complete draft rides on the Producer's reel_job_ready wake item (field job_draft), core/wake_dispatch
  off     nothing
  python3 core/job_draft.py --dry      the drafts over the live open batch slots (writes nothing)"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
MODE_FILE = STATE / "job_draft.json"
COMPARE = STATE / "job_draft_compare.json"
QUEUE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
CONTRACT = Path("/opt/dot-bridge/bridge/contract.py")
MANIFEST = Path("/var/lib/reel-sources/manifest.json")
UTC = timezone.utc
MODES = ("off", "shadow", "on")

# Producer playbook values (state/playbooks/producer.md steps 2 and 4; core/job_preflight MAX_SOURCE_S): not new rules
MAX_SOURCE_S = 30.0                     # "ffprobe the source (<= 30 s)"
WAN_MAX_S = 15.0                        # "Wan 3.0 (<= 15 s) or Kling 4.0 (> 15 s)"
WAN, KLING = "alibaba/wan-3.0", "kling-mcp:kling4_0"      # the engine strings the Producer's jobs carry (30 days, 131 jobs)
IMAGE_MODEL = "google/nano-banana-2.1"  # "Nano Banana 2.1 swap"
RULES_REF = "testing-flow; Stories are never part of a test read"   # what every Production job of the last 30 days carries
DELIVERABLES = ["reel.mp4"]
JOB_ID = re.compile(r"^job-[0-9]{8}-[a-z0-9-]{4,48}$")              # contract.JOB_ID
ARG_KEYS = {"job_id", "task_id", "target_pc", "executor", "fallback", "human_owner", "workstream", "marketing_test", "account",
            "brief_text", "plan", "deliverables", "app_mcp_tools", "kling_mcp_tools", "requested_via", "cluster", "reel_cards", "mode"}
REQUESTED_VIA = "hole.fm job_draft (server draft from the card, Task 4.3)"


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _atomic_write(p: Path, obj) -> None:
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, default=str, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def mode() -> str:
    d = _load(MODE_FILE, {})
    m = d.get("mode") if isinstance(d, dict) else None
    return m if m in MODES else "shadow"


# ------------------------------------------------------------------ bridge jobs (read only)
def bridge_jobs(since_days: float = 60, db_path: Path | None = None, strict: bool = False) -> list[dict] | None:
    """Every bridge job of the last since_days (Reel AND image jobs), read-only, with what it did: started (claimed or past
    queued), spent (stage cost_usd), made a file (completed / hand-off). Unreadable database: [] (strict: None, so a caller
    that must check before acting can tell 'no jobs' from 'could not look')."""
    p = db_path or QUEUE_DB
    if not p.exists():
        return None if strict else []
    since = time.time() - since_days * 86400
    try:
        db = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, state, payload, created_at, updated_at from jobs where created_at > ?", (since,)).fetchall()
            ev = db.execute("select job_id, kind, data from events where ts > ? and kind in ('stage','claimed','completed','handoff')",
                            (since,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return None if strict else []
    spent, kinds = {}, {}
    for jid, kind, data in ev:
        kinds.setdefault(jid, set()).add(kind)
        if kind == "stage":
            try:
                spent[jid] = spent.get(jid, 0.0) + float((json.loads(data or "{}").get("variables") or {}).get("cost_usd") or 0)
            except (ValueError, TypeError, AttributeError):
                pass
    out = []
    for jid, st, pl, at, upd in rows:
        try:
            p_ = json.loads(pl or "{}")
        except ValueError:
            p_ = {}
        plan = p_.get("plan") or {}
        route = plan.get("route") if isinstance(plan.get("route"), dict) else {}
        cards = [c for c in p_.get("reel_cards") or [] if isinstance(c, dict)]
        cap = None
        for b in (plan.get("budget"), route.get("budget")):
            try:
                cap = float((b or {}).get("cap_usd"))
                break
            except (TypeError, ValueError):
                continue
        k = kinds.get(jid, set())
        out.append({"job_id": jid, "state": st, "created_at": float(at or 0), "updated_at": float(upd or at or 0),
                    "task_id": p_.get("task_id"), "test_id": p_.get("marketing_test") or p_.get("test_id"),
                    "account": p_.get("account"), "cluster": p_.get("cluster"), "workstream": p_.get("workstream"),
                    "image_job": bool(plan.get("image_job")),
                    "ec_ids": [str(c.get("ec_id")) for c in cards if c.get("ec_id")],
                    "rv_ids": [str(c.get("rv_id")) for c in cards if c.get("rv_id")],
                    "engines": [c.get("engine") for c in route.get("clips") or [] if isinstance(c, dict)],
                    "cap_usd": cap if cap is not None else (p_.get("permissions") or {}).get("max_spend_usd"),
                    "spent_usd": round(spent.get(jid, 0.0), 2),
                    "started": st not in ("queued", "cancelled", "waiting_for_approval") or "claimed" in k,
                    "made_file": st == "completed" or bool(k & {"completed", "handoff"})})
    return out


def jobs_by_ec(jobs: list[dict]) -> dict:
    out: dict = {}
    for j in jobs:
        for ec in j.get("ec_ids") or []:
            out.setdefault(ec, []).append(j)
    return out


# ------------------------------------------------------------------ the bridge's own contract (loaded read-only)
_CT: dict = {}


def _contract():
    if "m" not in _CT:
        try:
            spec = importlib.util.spec_from_file_location("bridge_contract_ro", CONTRACT)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        except Exception:  # noqa: BLE001  not readable here (tests on another box): the bridge still checks at send time
            m = None
        _CT["m"] = m
    return _CT["m"]


def check_contract(args: dict) -> str | None:
    """The bridge's validate() on the job its draft() would build from these arguments; the fields only the bridge can fill
    (task revision, approval record, instruction hashes, methodology revision) are stand-ins. None = accepted."""
    C = _contract()
    if C is None:
        return None
    plan = args.get("plan") or {}
    cap = C.MAX_SPEND_USD
    for b in (plan.get("budget"), (plan.get("route") or {}).get("budget")):
        try:
            v = float((b or {}).get("cap_usd"))
        except (TypeError, ValueError):
            continue
        if v > 0:
            cap = min(v, C.MAX_SPEND_USD)
            break
    brief = str(args.get("brief_text") or "")
    try:
        paths = C.required_instructions(args.get("workstream"))
    except KeyError:
        paths = []
    job = {"schema": C.SCHEMA, "job_id": args.get("job_id"), "task_id": args.get("task_id"), "target_pc": C.VPS_ONLY_PC,
           "human_owner": args.get("human_owner"), "workstream": args.get("workstream"), "base_task_revision": "server-fills",
           "brief": {"text": brief, "sha256": C.sha256_text(brief), "approval": {"system": "holeos", "record_id": "server-fills"}},
           "instructions": {"files": [{"path": p, "sha256": "server-fills"} for p in paths],
                            "methodology": {"doc_id": C.METHODOLOGY_DOC, "tabs": C.METHODOLOGY_TABS, "revision_id": "server-fills"}},
           "plan": plan, "deliverables": args.get("deliverables") or [],
           "permissions": {k: False for k in C.FORBIDDEN} | {"paid_media": True, "max_spend_usd": cap, "generation_route": "app_mcp",
                                                             "app_mcp_tools": list(C.DEFAULT_GENERATION_TOOLS), "kling_mcp_tools": []},
           "executor": "grok", "fallback": list(C.GROK_FALLBACK_DEFAULT), "mode": "autonomous",
           "reel_cards": args.get("reel_cards") or []}
    try:
        C.validate(job, {C.VPS_ONLY_PC: "VPS worker"})
    except C.ContractError as exc:
        return str(exc)[:200]
    except Exception as exc:  # noqa: BLE001
        return f"contract check error: {type(exc).__name__}"
    return None


# ------------------------------------------------------------------ one slot -> one draft
def _code(src_id: str) -> str:
    return str(src_id or "").split(":", 1)[-1]


def _card_source(card: dict, manifest: dict) -> dict:
    """The card's source on disk: {code, path, duration_s} of the first reference with a file; else what is wrong."""
    refs = [r.get("source_reel_id") for r in card.get("source_references") or [] if isinstance(r, dict) and r.get("source_reel_id")]
    if not refs:
        return {"missing": "source", "why": "the card names no source Reel"}
    for sid in refs:
        it = manifest.get(sid) or manifest.get(f"ig:{_code(sid)}") or {}
        path = it.get("path")
        if path and Path(path).is_file():
            try:
                dur = float(it.get("duration_s"))
            except (TypeError, ValueError):
                dur = None
            return {"code": _code(sid), "path": path, "duration_s": dur}
    return {"missing": "source_file", "why": f"source {_code(refs[0])} is not on disk (/var/lib/reel-sources)", "code": _code(refs[0])}


def _rv(card: dict) -> str | None:
    for v in card.get("variants") or []:
        if isinstance(v, dict) and v.get("id") and not v.get("output") and not v.get("published_url"):
            return str(v["id"])
    return None


def _job_id(slot: dict, ec: str, rv: str) -> str:
    bid = str((slot.get("batch") or {}).get("id") or "")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", bid) or re.search(r"(\d{4})-(\d{2})-(\d{2})", str(slot.get("due") or ""))
    day = "".join(m.groups()) if m else "00000000"
    short = lambda s: re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")   # noqa: E731
    ec_s = short(ec.rsplit("-", 1)[-1])          # EC-DRAFT-309863E17D -> 309863e17d, C2-PROD-20261027-EC09 -> ec09
    rv_s = short(rv.rsplit("-", 1)[-1]) if rv else "rv1"
    slug = "-".join(x for x in (short(slot.get("test_id") or "").replace("-", ""), short(slot.get("cluster_id") or ""), ec_s, rv_s) if x)
    return f"job-{day}-{slug[:48]}"


def _cluster_name(slot: dict) -> str:
    cid, name = str(slot.get("cluster_id") or ""), str(slot.get("cluster") or "")
    if cid and name.startswith(cid + " "):
        name = name[len(cid) + 1:]
    return (f"{cid} · {name}" if cid and name and name != cid else cid or name)[:120]


def _lessons_tag() -> str:
    try:
        import maker_lessons as ML
        lv = ML.current_version()
        if lv:
            return f" Read state/playbooks/maker_lessons.md (lessons_version={lv}) before writing prompts."
    except Exception:  # noqa: BLE001
        pass
    return ""


def _brief(cluster: str, src: dict, engine: str, model_name: str, ec: str) -> str:
    eng = "Wan 3.0" if engine == WAN else "Kling 4.0"
    return (f"Cluster: {cluster}. Direct copy of source {src['code']} ({src['duration_s']:.2f} s, {eng}). Only {model_name} and 2-3 "
            "of her US cues change; story, words, music and CTA come from the source. Remove captions (clean frame). Follow the "
            "reel-worker SOP: row prompt as-is, the source video as Video 1, identity ref for face only, no captions of our own. "
            f"Server draft from card {ec} (job_draft); the Producer scores the frame and writes the prompt." + _lessons_tag())


def _wan_max_s() -> float:
    """wanlong-1130: the length limit has one home, core/higgsfield_step config wan_max_s (WAN_MAX_S only when it cannot be read)."""
    try:
        import higgsfield_step as HS
        return float(HS.config()["wan_max_s"])
    except Exception:  # noqa: BLE001
        return WAN_MAX_S


def _card_test(card: dict | None) -> str | None:
    """The card's own Test (its first test assignment): the Test a slot without one is drafted for (ap1128 C, B3)."""
    return next((t.get("test_id") for t in ((card or {}).get("workspace") or {}).get("test_assignments") or []
                 if isinstance(t, dict) and t.get("test_id")), None)


def draft_slot(slot: dict, card: dict | None, *, task_id: str | None, manifest: dict, cap_usd: float, model_name: str) -> dict:
    """-> {complete, missing[], why{}, args, inputs}. Pure: reads nothing but its arguments and the source file's existence.
    task_id = the Test's OPEN HoleOS task as production_autorelease.task_for_test gives it (the caller asks it); None = no open task
    = not complete. prod-ready-1202: the task id stamped on the card (workspace.task_id, mk1127) is never used: it is a copy of the
    owner's answer at one moment, and on all 78 unmade cards of camp_0015 / camp_0016 (Dec 2) it is the old weekly-card task, now
    closed in Self; a draft under it would be sent once and refused at claim (bridge worker: "task is done in HoleOS")."""
    missing, why = [], {}
    if card is not None and not slot.get("test_id"):   # ap1128 C (B3): the test id from the card when the slot has none
        slot = {**slot, "test_id": _card_test(card)}
    if card is None:
        missing.append("ec_card")
        why["ec_card"] = ("no EC card holds this item's sources yet (the Producer makes one with marketing_reel_card_save)"
                          if slot.get("sources") else "no ready copy card is named on this slot")
        return {"complete": False, "missing": missing, "why": why, "args": None, "inputs": {}}
    ec = str(card.get("id"))
    rv = _rv(card)
    if not rv:
        missing.append("rv_card")
        why["rv_card"] = "the card has no RV without a video"
    if not slot.get("test_id"):
        missing.append("test_id")
        why["test_id"] = "no Test on the slot or the card: a job always carries its test id"
    if not task_id:
        missing.append("task_id")
        why["task_id"] = (f"no open HoleOS task for Test {slot.get('test_id')} (production_autorelease.task_for_test: its job ticket in "
                          "Self; the task stamped on the card is never used)")
    src = _card_source(card, manifest)
    if src.get("missing"):
        missing.append(src["missing"])
        why[src["missing"]] = src["why"]
    elif src.get("duration_s") is None:
        missing.append("source_length")
        why["source_length"] = f"source {src['code']} has no measured length in the manifest"
    elif src["duration_s"] > MAX_SOURCE_S:
        missing.append("source_length")
        why["source_length"] = f"source {src['code']} is {src['duration_s']:.0f} s, over the {MAX_SOURCE_S:.0f} s the video model takes"
    try:
        import job_preflight as JP
        ok, pwhy, who = JP.check(ec, rv or "", card)
        if not ok:
            missing.append("preflight")
            why["preflight"] = f"{pwhy} ({who})"
    except Exception:  # noqa: BLE001  preflight unreadable = the paid gate decides later, as in copy_ready
        pass
    inputs = {"source_code": src.get("code"), "source_path": src.get("path"), "duration_s": src.get("duration_s")}
    engine = WAN if (src.get("duration_s") or 0) <= _wan_max_s() else KLING
    cluster = _cluster_name(slot)
    args = {
        "job_id": _job_id(slot, ec, rv or ""), "task_id": task_id or "", "human_owner": "Vincent", "workstream": "production",
        "marketing_test": slot.get("test_id"), "account": slot.get("account"), "cluster": cluster,
        "brief_text": _brief(cluster, {"code": src.get("code") or "?", "duration_s": float(src.get("duration_s") or 0)}, engine, model_name, ec),
        "plan": {"evaluation_clock": "actual_publication", "missing_geography": "UNSCORED", "evaluation_rules_ref": RULES_REF,
                 "budget": {"cap_usd": float(cap_usd)},
                 "route": {"mode": "direct_copy",
                           "clips": [{"clip": 1, "beat": "full source", "method": "A", "first_frame_recipe": "source_swap",
                                      "image_model": IMAGE_MODEL, "engine": engine, "duration_s": src.get("duration_s"),
                                      "aspect": "9:16", "prompt_brief": "row prompt as-is (the server builds it from the source)"}],
                           "gates": [{"gate": "first_frame", "applies": True, "sub_steps": ["swap", "score"]},
                                     {"gate": "video_master", "applies": True, "sub_steps": ["render"]},
                                     {"gate": "storyboard", "applies": False, "reason": "single take direct copy"},
                                     {"gate": "audio", "applies": False, "reason": "source audio"},
                                     {"gate": "rv_edit", "applies": False, "reason": "Normal Reel, no edit axis"}],
                           "retry": {"max_attempts": 1, "fallback_engines": []}}},
        "deliverables": list(DELIVERABLES),
        "reel_cards": [{"ec_id": ec, "rv_id": rv or ""}],
        "requested_via": REQUESTED_VIA,
    }
    if not missing:
        bad = check_contract(args)
        if bad:
            missing.append("contract")
            why["contract"] = bad
    return {"complete": not missing, "missing": missing, "why": why, "args": args, "inputs": inputs}


# ------------------------------------------------------------------ the run over the open slots
def _open_slots(cands: list[dict]) -> list[dict]:
    return [c for c in cands or [] if c.get("event") == "reel_job_ready" and c.get("bot") == "producer" and not c.get("error")
            and c.get("open", True) and not c.get("held") and not c.get("done") and not c.get("in_progress")
            and c.get("state_hint") not in ("done", "acked")]


def _item_id(key: str) -> str:
    import hashlib
    return "wi_" + hashlib.sha1(key.encode()).hexdigest()[:14]     # = wake_events.item_id


def _cards_index(cards: list[dict]) -> tuple[dict, dict]:
    by_id, by_src = {}, {}
    for c in cards or []:
        w = c.get("workspace") or {}
        if not isinstance(c, dict) or not c.get("id") or w.get("deleted_at") or w.get("archived_at"):
            continue
        by_id[c["id"]] = c
        for r in c.get("source_references") or []:
            if isinstance(r, dict) and r.get("source_reel_id"):
                by_src.setdefault(_code(r["source_reel_id"]), []).append(c)
    return by_id, by_src


def _tests_of(card: dict) -> set:
    return {t.get("test_id") for t in (card.get("workspace") or {}).get("test_assignments") or [] if isinstance(t, dict)}


def _pick(slot: dict, by_id: dict, by_src: dict, has_job: dict, taken: set) -> tuple[dict | None, str | None]:
    """(card, skip reason). The slot's named copy card first; else a card that holds one of the item's sources, of the same
    Test or cluster, with no bridge job and no video yet."""
    ec = slot.get("ec_suggested")
    if ec:
        c = by_id.get(ec)
        if ec in has_job:
            return None, f"card {ec} already has bridge job {has_job[ec][0]['job_id']} ({has_job[ec][0]['state']}): never drafted again"
        if ec in taken:
            return None, f"card {ec} is already drafted for another slot"
        return c, None
    for code in slot.get("sources") or []:
        for c in by_src.get(_code(code), []):
            if c["id"] in has_job or c["id"] in taken or any(v.get("output") for v in c.get("variants") or [] if isinstance(v, dict)):
                continue
            if slot.get("test_id") in _tests_of(c) or c.get("strategy_cluster") == slot.get("cluster_id"):
                return c, None
    return None, None


def run(cands: list[dict], *, now: datetime | None = None, cards: list | None = None, manifest: dict | None = None,
        jobs: list | None = None, task_for=None, cap_usd: float | None = None, model_name: str | None = None,
        write: bool = False, slot_ready: bool | None = None) -> dict:
    """Drafts for every open Producer Reel slot in cands (wake_events.det_reel_job_ready output). write=True saves the
    compare file (state/job_draft_compare.json, keyed by card) and records, for a card the Producer has since sent a job for,
    how the Producer's job differs from the draft. Never sends anything."""
    now = now or _now()
    if slot_ready is None:   # ap1128 C1: only the live tick (it reads its own cards and jobs) lets slot_ready write; tests pass inputs
        slot_ready = bool(write) and cards is None and jobs is None
    if cards is None:
        try:
            import reel_workspace as RW          # pinned module: read only (call, never edit)
            cards = RW._read().get("cards") or []
        except Exception:  # noqa: BLE001
            cards = []
    if manifest is None:
        manifest = (_load(MANIFEST, {}) or {}).get("items") or {}
    jobs = bridge_jobs(since_days=3650) if jobs is None else jobs     # every job ever: a card with an old job is never drafted again
    if task_for is None:
        cache: dict = {}

        def task_for(t):
            try:
                import production_autorelease as AR
                return AR.task_for_test(t, cache)
            except Exception:  # noqa: BLE001
                return None
    if cap_usd is None:
        cap_usd = _cap()
    sr = None
    if write and slot_ready:   # ap1128 C1: the wake tick makes the open slots ready first (core/slot_ready; switch state/slot_ready.json, off = nothing)
        try:
            import slot_ready as SR
            sr = SR.tick(cands, now=now, cards=cards, manifest=manifest)
            if sr.get("_cards") is not None:
                cards = sr.pop("_cards")
                ready = {k: v["ec_id"] for k, v in (sr.get("verdicts") or {}).items() if v.get("ready") and v.get("ec_id")}
                cands = [dict(c, ec_suggested=ready[c["key"]]) if c.get("key") in ready else c for c in cands or []]
        except Exception as exc:  # noqa: BLE001  never stops the drafts
            sr = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    has_job = jobs_by_ec(jobs)
    by_id, by_src = _cards_index(cards)
    store = _load(COMPARE, {}) if write else {}
    store = store if isinstance(store, dict) and store.get("v") == 1 else {"v": 1, "drafts": {}, "runs": []}
    drafts, taken, out = store["drafts"], set(), {}
    slots = _open_slots(cands)
    open_items = {_item_id(s["key"]) for s in slots}
    for s in slots:
        iid = _item_id(s["key"])
        card, skip = _pick(s, by_id, by_src, has_job, taken)
        if card is not None:
            prev = drafts.get(card["id"]) or {}
            if prev.get("item_id") and prev["item_id"] != iid and prev["item_id"] in open_items and not prev.get("released"):
                card, skip = None, f"card {card['id']} is already drafted for item {prev['item_id']}"
        if skip:
            out[iid] = {"item_id": iid, "item_key": s["key"], "ec_id": s.get("ec_suggested"), "complete": False, "skip": skip,
                        "missing": [], "args": None}
            continue
        mn = model_name or _model(s)
        tid = s.get("test_id") or _card_test(card)    # prod-ready-1202: a slot without a Test asks the owner for its card's Test
        d = draft_slot(s, card, task_id=s.get("task_id") or (task_for(tid) if tid else None),
                       manifest=manifest, cap_usd=cap_usd, model_name=mn)
        ec = card["id"] if card else None
        if ec:
            taken.add(ec)
        out[iid] = {"item_id": iid, "item_key": s["key"], "ec_id": ec, "test_id": s.get("test_id"), **d}
        if ec and write:
            rec = drafts.get(ec) or {"first_at": _iso(now)}
            rec.update(item_id=iid, item_key=s["key"], last_at=_iso(now), complete=d["complete"], missing=d["missing"],
                       why=d["why"], args=d["args"], inputs=d["inputs"])
            rec.pop("released", None)
            drafts[ec] = rec
    # the shadow compare: a drafted card the Producer has since sent a job for
    for ec, rec in drafts.items():
        if rec.get("producer_job") or ec not in has_job:
            continue
        j = sorted(has_job[ec], key=lambda x: x.get("created_at") or 0)[-1]
        a = rec.get("args") or {}
        mine = {"task_id": a.get("task_id"), "account": a.get("account"), "cluster": a.get("cluster"), "test_id": a.get("marketing_test"),
                "workstream": a.get("workstream"), "engine": (((a.get("plan") or {}).get("route") or {}).get("clips") or [{}])[0].get("engine"),
                "cap_usd": ((a.get("plan") or {}).get("budget") or {}).get("cap_usd"),
                "rv_id": ((a.get("reel_cards") or [{}])[0]).get("rv_id"), "job_id": a.get("job_id")}
        theirs = {"task_id": j.get("task_id"), "account": j.get("account"), "cluster": j.get("cluster"), "test_id": j.get("test_id"),
                  "workstream": j.get("workstream"), "engine": (j.get("engines") or [None])[0], "cap_usd": j.get("cap_usd"),
                  "rv_id": (j.get("rv_ids") or [None])[0], "job_id": j.get("job_id")}
        same = sorted(k for k in mine if k != "job_id" and mine[k] == theirs[k])
        rec["producer_job"] = {"job_id": j["job_id"], "state": j.get("state"), "seen_at": _iso(now),
                               "same": same, "differs": {k: {"draft": mine[k], "producer": theirs[k]} for k in mine
                                                         if k != "job_id" and mine[k] != theirs[k]},
                               "same_job_id": mine["job_id"] == theirs["job_id"]}
        rec["released"] = True
    risk = sum(1 for d in out.values() if d.get("complete") and (d.get("ec_id") in has_job
                                                                 or any(j["job_id"] == (d.get("args") or {}).get("job_id") for j in jobs)))
    rep = {"at": _iso(now), "mode": mode(), "slots": len(slots), "complete": sum(1 for d in out.values() if d.get("complete")),
           "incomplete": sum(1 for d in out.values() if not d.get("complete") and not d.get("skip")),
           "skipped": sum(1 for d in out.values() if d.get("skip")), "second_job_risk": risk, "drafts": out,
           **({"slot_ready": {k: sr.get(k) for k in ("on", "slots", "ready", "not_ready", "cards_made", "error") if k in sr}} if sr else {})}
    if write:
        store["runs"] = (store.get("runs") or [])[-49:] + [{k: rep[k] for k in ("at", "mode", "slots", "complete", "incomplete",
                                                                              "skipped", "second_job_risk")}]
        cut = time.time() - 21 * 86400
        for ec in [e for e, r in drafts.items() if (datetime.fromisoformat(str(r.get("last_at")).replace("Z", "+00:00")).timestamp()
                                                     if r.get("last_at") else 0) < cut]:
            drafts.pop(ec, None)
        store["updated_at"] = _iso(now)
        _atomic_write(COMPARE, store)
    return rep


def attach(items: dict, rep: dict, how: str | None = None) -> int:
    """mode on: a complete draft rides on its Producer reel_job item (job_draft); otherwise any old draft is taken off.
    Returns how many items carry a draft now."""
    how = how or mode()
    n = 0
    for iid, it in (items or {}).items():
        if it.get("bot") != "producer" or it.get("kind") != "reel_job":
            continue
        d = (rep.get("drafts") or {}).get(iid) or {}
        if how == "on" and d.get("complete") and d.get("args") and it.get("state") in ("queued", "ready", "woken", "held"):
            it["job_draft"] = d["args"]
            n += 1
        else:
            it.pop("job_draft", None)
    return n


def _cap() -> float:
    """The Production plan's own per-job cap (production_autorelease headroom: 'never above the $20 plan cap'); the contract's
    $30 when unreadable. Read only; no cap is changed here."""
    try:
        import production_autorelease as AR
        room = AR.headroom(_now(), AR.rule().get("est_job_usd")) or {}
        v = float(room.get("cap_usd") or 0)
        if v > 0:
            return v
    except Exception:  # noqa: BLE001
        pass
    return 30.0


def _model(slot: dict) -> str:
    try:
        import model_guard as MG
        pid = str(slot.get("key") or "").split(":")[2] if str(slot.get("key") or "").startswith("batch:") else None
        mid = MG.model_of(pid) if pid else None
        name = MG.name_of(mid) if mid else None
        if name:
            return str(name)
    except Exception:  # noqa: BLE001
        pass
    return "the account's model"


def live_candidates(now: datetime | None = None) -> list[dict]:
    """The Producer's Reel slots as the wake tick sees them (read only; same path as wake_dispatch --dry-run)."""
    import wake_dispatch as WD
    import wake_events as WE
    now = now or _now()
    d = WD._read()
    sn = WE.snapshot(d.get("inputs") or {}, d.get("cache") or {}, now)
    sn["now"] = now
    return WD._detect(d, sn, WD.config(), now)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--dry" in argv:
        rep = run(live_candidates(), write=False)
        print(json.dumps(rep, indent=1, ensure_ascii=False, default=str))
        return 0
    print(json.dumps({"mode": mode(), "compare": str(COMPARE)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
