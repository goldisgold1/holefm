"""slot_ready (ap1128 flow fixes, Wave C1 + C2, Nov 28 2026): the server makes every open Reel slot READY before it is offered.

Measured Nov 28 (/root/ap1128/R): 17 open slots, 16 with no card; 39 of 98 offered slots had a card for their first source; 9 of 26
dead jobs died on the source (not downloaded, source pack never built, captions burned in). The Producer made cards by hand
(playbook step 2: marketing_reel_card_save -> Reel Workspace save_card + assign_test), the stand-in did the same from a template card
(/root/mk1127/c5cards.py). This module does exactly that, with the same two calls of the pinned Reel Workspace (call-only):

  1. the slot's source, by the existing rules: a ready copy card of the slot's Test first (production_batches.copy_ready, "Ready copy
     cards first"), else the cluster's usable sources newest first with person picks first (production_autorelease.newest_sources,
     fresh-only clusters stay fresh-only), one source per slot, never one handed to another slot;
  2. the card: reel_workspace.save_card (DRAFT, fields copied from the newest card of the same Test, as the stand-in did) then
     reel_workspace.assign_test (the test id), with workspace.task_id = the Test's HoleOS task (production_autorelease.task_for_test)
     and RV <EC>-RV1; the card id is fixed by Test + source, so a second run finds it and never makes a second card;
  3. the source pack: the existing builder (python -m core.source_pack pack CODE), at most one a run inside the run's time budget;
  4. the source check: downloaded, pack built, <= 30 s, no burned-in captions, used <= max_uses (4) times.

A slot that cannot be made ready gets ONE plain reason and is held (production_batches reads view()), unless the Producer was already
woken for it (an offered slot is never taken back; it gets the ready card or the reason as a note).

Left with the Producer (a model's judgement, never filled here): the card's story / hook / DNA (placeholder "pending the worker's watch",
as on every hand-made card), the Reel brief after watching, the first-frame score, outfit / hairstyle / US cue picks, the video prompt's
spoken words check, the body step, and QA.

stagea-ready-1202 (Dec 2): open Stage A Tests on a bank vertical get their own cards the same way (stagea_run: the Test's 3 x 2
design, one distinct usable source per EC), inside the same card limit; design_cards() is "the Test's ECs" for the job starter too.

Switch: state/slot_ready.json {"on": false}; missing or unreadable = off (view() is {} and nothing is held or written).
  "stage_a": false = Production slots only (absent = on, with the switch).
  python3 core/slot_ready.py --dry     per open slot: ready or the one reason (writes nothing, builds nothing)
  python3 core/slot_ready.py --run     one real pass (only when the switch is on)"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
SWITCH = STATE / "slot_ready.json"
STORE = STATE / "slot_ready_state.json"
WAKE_ITEMS = STATE / "wake_items.json"
MANIFEST = Path("/var/lib/reel-sources/manifest.json")
UTC = timezone.utc
ACTOR = "hole.fm slot_ready (server, ap1128 C1)"

MAX_SOURCE_S = 30.0          # Producer playbook step 2 / job_preflight.MAX_SOURCE_S: not a new rule
FETCH_TRIES = 3             # source_fetch.MAX_ATTEMPTS: after 3 failed downloads the URL is left for a person
UNAVAILABLE = "unavailable to the burner"
DEFAULTS = {"on": False,
            "captions": "any",          # "any": a source with burned-in captions is not ready; "kling": only when it is over the
                                        # Wan limit (it would render on Kling, which has no caption clean); the limit = _wan_max_s()
            "pack_build": True,         # build a missing pack with the existing builder (one a run)
            "require_pack": True,       # False = a missing pack does not hold the slot (it is built after the job starts, as before)
            "pack_min_s": 150,          # start a build only with this much of the run budget left
            "candidates_per_slot": 6,   # sources looked at per slot in one run before the slot gets its reason
            "max_cards_per_run": 3,     # new cards a wake tick (each is two writes of the 10 MB card store); the rest next tick
            "stage_a": True}            # stagea-ready-1202: open Stage A Tests get their own cards too (false = Production slots only)
TEMPLATE_KEYS = ("schema_version", "stage", "target_stage", "strategy_cluster", "format", "context", "core_tension", "story",
                 "material_origin", "constraints", "source_fidelity")
STORY_PLACEHOLDER = ("Placeholder: the Reel Worker watches the source pack and fills the story. Direct copy, only {name} and US cues "
                     "change.")
TREATMENT = "Normal Reel: source meaning, story, outfit, setting, music fixed."
OFFERED = ("woken", "acked", "sending")          # the Producer already has it: never held from here


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        v = json.loads(Path(p).read_text(encoding="utf-8"))
        return v if v is not None else default
    except (OSError, ValueError):
        return default


def _atomic_write(p: Path, obj) -> None:
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, default=str, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def settings() -> dict:
    d = _load(SWITCH, {})
    d = d if isinstance(d, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS}, "on": d.get("on") is True}


def on() -> bool:
    return settings()["on"]


def _store() -> dict:
    d = _load(STORE, {})
    return d if isinstance(d, dict) and d.get("v") == 1 and isinstance(d.get("slots"), dict) else {"v": 1, "slots": {}, "runs": []}


def view() -> dict:
    """{slot key: {ready, ec_id, reason, hold, source}} for production_batches; {} when the switch is off (nothing changes)."""
    if not on():
        return {}
    return {k: {x: r.get(x) for x in ("ready", "ec_id", "reason", "hold", "source", "pack_pending")} for k, r in _store()["slots"].items()
            if isinstance(r, dict)}


PENDING = "being made ready by the server (card, source pack, source check); offered once ready"


def apply(it: dict, v: dict | None, wake_state: str | None) -> bool:
    """production_batches._slots, switch on: put the verdict on one slot item. True = the slot is handled here (no other card is
    suggested). Ready -> ec_suggested = the server's card. Not ready -> held with the one reason (held_by slot_ready), unless the
    Producer was already woken for it (then only a note). No verdict yet -> held as pending, same exception."""
    if not it.get("open"):
        return False
    offered = wake_state in OFFERED
    if v is None:
        if offered:
            return False
        it.update(held=PENDING, held_by="slot_ready", open=False)
        return True
    if v.get("ready") and v.get("ec_id"):
        it["ec_suggested"] = v["ec_id"]
        it["note"] = (f"make server-ready card {v['ec_id']} (source {v.get('source')}: downloaded, "
                      + ("checked; source pack still to build)" if v.get("pack_pending") else "pack built, checked)")
                      + (f"; {it['note']}" if it.get("note") else ""))[:200]
        return True
    reason = str(v.get("reason") or "not ready")[:180]
    if v.get("hold") and not offered:
        it.update(held=f"not ready: {reason}", held_by="slot_ready", open=False)
        return True
    it["note"] = (f"server check: {reason}" + (f"; {it['note']}" if it.get("note") else ""))[:200]
    return False


def wanted() -> list[str]:
    """Sources picked for open slots that have no pack yet (for source_pack's want list; read-only)."""
    return [r["source"] for r in _store()["slots"].values() if isinstance(r, dict) and r.get("source")
            and ("pack" in str(r.get("reason") or "") or r.get("pack_pending"))]


def item_id(key: str) -> str:
    return "wi_" + hashlib.sha1(key.encode()).hexdigest()[:14]     # = wake_events.item_id


def card_id(test_id: str, code: str) -> str:
    return "EC-DRAFT-" + hashlib.sha1(f"{test_id}|{code}".encode()).hexdigest()[:10].upper()


def _code(s) -> str:
    return str(s or "").split(":", 1)[-1].strip()


# ------------------------------------------------------------------ the source check (C2)
def _wan_max_s() -> float | None:
    """prod-ready-1202: the Wan length limit from its one home (core/higgsfield_step config wan_max_s: 30 since Vincent Nov 30, "wan 3.0
    can make video mroe than 15 second now so we dont have to route to kling4.0 anymore"); job_draft routes by the same number. The
    old copy here (15.0) is gone. Unreadable = None: a captioned source is then held (the strict reading, never a guess)."""
    try:
        import higgsfield_step as HS
        v = float(HS.config()["wan_max_s"])
        return v if v > 0 else None
    except Exception:  # noqa: BLE001
        return None


def uses_of(code: str, cards: list, except_ec: str | None = None) -> int:
    """Cards that use this source (the source_use rule: any card naming it), not counting except_ec."""
    n = 0
    for c in cards or []:
        if not isinstance(c, dict) or c.get("id") == except_ec:
            continue
        if any(_code((r or {}).get("source_reel_id")) == code for r in c.get("source_references") or [] if isinstance(r, dict)):
            n += 1
    return n


def source_check(code: str, *, manifest: dict, packs: dict, cards: list, cfg: dict | None = None, own_ec: str | None = None,
                 max_uses: int = 4, clean=None, record: bool = False) -> dict:
    """{ok, wait, reason, step}. ok = every check passed. wait = this source may still pass (download or pack on the way): keep it.
    Neither = the source is out for this slot (take the next one). reason is one plain sentence."""
    cfg = cfg or DEFAULTS
    it = manifest.get(f"ig:{code}") or manifest.get(code) or {}
    path = it.get("path")
    if not (path and Path(path).is_file()):
        if int(it.get("attempts") or 0) >= FETCH_TRIES or UNAVAILABLE in str(it.get("last_error") or ""):
            return {"ok": False, "wait": False, "step": "download", "reason": f"source {code} could not be downloaded (deleted, private or restricted)"}
        return {"ok": False, "wait": True, "step": "download", "reason": f"source {code} is not downloaded yet (source-fetch, every 10 min)"}
    try:
        dur = float(it.get("duration_s"))
    except (TypeError, ValueError):
        dur = None
    if dur is None:
        return {"ok": False, "wait": True, "step": "length", "reason": f"source {code} has no measured length yet"}
    if dur > MAX_SOURCE_S:
        return {"ok": False, "wait": False, "step": "length", "reason": f"source {code} is {dur:.0f} s, over the {MAX_SOURCE_S:.0f} s the video model takes"}
    used = uses_of(code, cards, own_ec)
    if used >= max_uses:
        return {"ok": False, "wait": False, "step": "uses", "reason": f"source {code} is already used {used} times (at most {max_uses})"}
    p = packs.get(code) or {}
    if not (p and p.get("sheet") and Path(p["sheet"]).is_file()):
        if cfg.get("require_pack", True) is False:   # the pack timer builds it once the job's first frame starts (source_pack)
            return {"ok": True, "wait": False, "step": "ok", "reason": "ready (source pack still to build; captions checked once it exists)",
                    "duration_s": dur, "pack_pending": True}
    if cfg.get("require_pack", True) is not False:   # blocks-1202: the same inputs gate the job draft uses (pack, words, clean clip)
        v = inputs_check(code, manifest=manifest, packs=packs, clean=clean, record=record)
        if not v["ok"] and v["step"] != "clean":
            return v
        held_clean = v if not v["ok"] else None
    else:
        held_clean = None
    caps = [c for c in p.get("captions") or [] if isinstance(c, dict)]
    lim = _wan_max_s() if caps and cfg.get("captions") == "kling" else None
    if caps and (cfg.get("captions") != "kling" or lim is None or dur > lim):
        return {"ok": False, "wait": False, "step": "captions",
                "reason": f"source {code} has burned-in captions ({len(caps)} caption windows): the video model copies them"}
    if held_clean:   # captions allowed on this engine: the caption-clean clip must exist before the slot is offered
        return held_clean
    return {"ok": True, "wait": False, "step": "ok", "reason": "ready", "duration_s": dur}


# ---- blocks-1202 (Vincent Dec 2, "implement and go pull why"): the inputs-ready gate -----------------------------------------------
# MEASURED Nov 22-Dec 1 (bridge jobs, /root/ap1129/AUDIT_ENG/blocks-1202/blocked_10d.txt): about 10 of 23 blocked Reel jobs died
# halfway on an input the server could have checked before the job: the source pack came after the paid first frame (it was built only
# once a job's audit existed), or the caption-clean clip was made only when the video row asked for it (and timed out). A Reel card's
# job is drafted only when all three inputs exist: the source file, a source pack with its words, and (when the pack shows captions)
# the caption-clean clip. A missing one is asked for here (wanted file -> source_pack / clean step) and the card WAITS; a source whose
# pack failed PACK_MAX_FAILS times is out (the slot takes the next source).
WANT_FILE = None   # None = next to STORE (inputs_wanted.json: {code: unix ts}); tests that move STORE move it too
WANT_NAME = "inputs_wanted.json"
WANT_TTL_S = 24 * 3600
WANT_MAX = 40


def _want_file() -> Path:
    return Path(WANT_FILE) if WANT_FILE else Path(STORE).with_name(WANT_NAME)


def note_wanted(code: str, now: float | None = None) -> None:
    """Record that a card or slot waits on this source's inputs (best effort, never raises)."""
    try:
        now = time.time() if now is None else now
        d = _load(_want_file(), {})
        d = {k: v for k, v in (d if isinstance(d, dict) else {}).items() if isinstance(v, (int, float)) and now - v < WANT_TTL_S}
        d[code] = now
        if len(d) > WANT_MAX:
            d = dict(sorted(d.items(), key=lambda kv: kv[1])[-WANT_MAX:])
        _atomic_write(_want_file(), d)
    except Exception:  # noqa: BLE001
        pass


def wanted_inputs(now: float | None = None) -> list[str]:
    """Sources waiting on their inputs, newest ask first (read by source_pack._wanted_codes)."""
    now = time.time() if now is None else now
    d = _load(_want_file(), {})
    d = d if isinstance(d, dict) else {}
    return [k for k, v in sorted(d.items(), key=lambda kv: -float(kv[1] or 0)) if isinstance(v, (int, float)) and now - v < WANT_TTL_S]


def _default_clean(path: str, caps: list, queue: bool):
    """The caption-clean clip for this source file: Path when ready, None while the clean step makes it (queued when queue=True)."""
    import higgsfield_step as HS
    fn = getattr(HS, "source_clean", None)
    if fn is None:   # older higgsfield_step: no ahead-of-job clean; the row cleans as before
        return Path(path)
    return fn(Path(path), caps, queue=queue)


def inputs_check(code: str, *, manifest: dict, packs: dict, failures: dict | None = None, clean=None, record: bool = False) -> dict:
    """{ok, wait, step, reason}: the source file, its pack (with words) and, when the pack shows captions, the caption-clean clip.
    wait=True = the server is making it; wait=False and not ok = this source is out. record=True (live drafting / a real slot pass)
    also asks for the missing part (wanted file, clean queue); False writes nothing (dry runs, readers, tests)."""
    it = manifest.get(f"ig:{code}") or manifest.get(code) or {}
    path = it.get("path")
    if not (path and Path(path).is_file()):
        if int(it.get("attempts") or 0) >= FETCH_TRIES or UNAVAILABLE in str(it.get("last_error") or ""):
            return {"ok": False, "wait": False, "step": "download", "reason": f"source {code} could not be downloaded (deleted, private or restricted)"}
        return {"ok": False, "wait": True, "step": "download", "reason": f"source {code} is not downloaded yet (source-fetch, every 10 min)"}
    p = packs.get(code) or {}
    if failures is None:
        try:
            failures = (_load(STATE / "source_packs.json", {}) or {}).get("failures") or {}
        except Exception:  # noqa: BLE001
            failures = {}
    fl = failures.get(code) or {}
    if not (p and p.get("sheet") and Path(p["sheet"]).is_file()):
        try:
            import source_pack as _SP
            out = _SP.gave_up(fl, int(Path(path).stat().st_mtime))
        except Exception:  # noqa: BLE001
            out = int(fl.get("count") or 0) >= 5
        if out:
            return {"ok": False, "wait": False, "step": "pack",
                    "reason": f"the source pack for {code} failed {fl.get('count')} times ({str(fl.get('error') or '')[:80]}): take the next source"}
        if record:
            note_wanted(code)
        return {"ok": False, "wait": True, "step": "pack", "reason": f"the source pack for {code} is not built yet (source-pack timer, every 5 min)"}
    if (p.get("version") is not None and int(p.get("version") or 0) < 2) or p.get("words_from") == "none":
        if record:
            note_wanted(code)
        return {"ok": False, "wait": True, "step": "pack", "reason": f"the source pack for {code} has no spoken words yet (rebuilt by the source-pack timer)"}
    caps = [c for c in p.get("captions") or [] if isinstance(c, dict)]
    if caps:
        try:
            got = (clean or _default_clean)(path, caps, record)
        except Exception as exc:  # noqa: BLE001
            got = None
            why = f"{type(exc).__name__}: {str(exc)[:100]}"
        else:
            why = ""
        if not got:
            if record:
                note_wanted(code)
            return {"ok": False, "wait": True, "step": "clean", "reason": f"the caption-clean clip for {code} is being made (clean step, every 2 min)"
                    + (f": {why}" if why else "")}
    return {"ok": True, "wait": False, "step": "ok", "reason": "inputs ready"}


_CTX: dict = {}


def _ctx(ttl: float = 60.0) -> dict:
    """manifest, packs, cards for check_card, read once a minute (job_preflight calls it per card)."""
    if _CTX.get("at") and time.monotonic() - _CTX["at"] < ttl:
        return _CTX
    import reel_workspace as RW          # pinned: read only
    _CTX.update(at=time.monotonic(), manifest=(_load(MANIFEST, {}) or {}).get("items") or {},
                packs=(_load(STATE / "source_packs.json", {}) or {}).get("packs") or {}, cards=RW._read().get("cards") or [])
    return _CTX


def check_card(card: dict, record: bool = True) -> dict | None:
    """C2, for job_preflight: the source check on a card's own source before its job starts. None = nothing to check."""
    code = _primary(card or {})
    if not code:
        return None
    c = _ctx()
    return source_check(code, manifest=c["manifest"], packs=c["packs"], cards=c["cards"], cfg=settings(), own_ec=card.get("id"),
                        record=record)


def check_inputs_card(card: dict, record: bool = True) -> dict | None:
    """blocks-1202, for job_preflight on every Reel card (any stage): the inputs-ready gate only (file, pack with words, clean clip).
    None = nothing to check (no source on the card, or require_pack is off)."""
    code = _primary(card or {})
    if not code or settings().get("require_pack", True) is False:
        return None
    c = _ctx()
    return inputs_check(code, manifest=c["manifest"], packs=c["packs"], record=record)


# ------------------------------------------------------------------ the card (same fields as the Producer's)
def _template(cards: list, test_id: str) -> dict | None:
    """The newest production card of the same Test (the stand-in copied EC-DRAFT-67D4177385 the same way)."""
    best = None
    for c in cards or []:
        w = (c or {}).get("workspace") or {}
        if w.get("archived_at") or w.get("deleted_at") or c.get("stage") != "production":
            continue
        if not any(isinstance(t, dict) and t.get("test_id") == test_id for t in w.get("test_assignments") or []):
            continue
        if not all(c.get(k) for k in ("strategy_cluster", "format", "context", "core_tension", "constraints", "source_fidelity")):
            continue
        if best is None or str(w.get("created_at") or "") > str((best.get("workspace") or {}).get("created_at") or ""):
            best = c
    return best


def new_card(slot: dict, code: str, *, cards: list, task_id: str | None, model_name: str = "the model") -> tuple[dict | None, str | None]:
    """(payload for reel_workspace.save_card, why not). Pure."""
    test_id = slot.get("test_id")
    tpl = _template(cards, test_id)
    if tpl is None:
        return None, f"no earlier card of Test {test_id} to copy the card fields from (the Producer makes the first one)"
    ec = card_id(test_id, code)
    url = f"https://www.instagram.com/reel/{code}"
    card = {k: json.loads(json.dumps(tpl[k])) for k in TEMPLATE_KEYS if k in tpl}
    card["story"] = tpl.get("story") if "Placeholder" in str(tpl.get("story") or "") else STORY_PLACEHOLDER.format(name=model_name)
    bid = (slot.get("batch") or {}).get("id") or slot.get("week") or ""
    card.update(id=ec, title=f"{test_id} {slot.get('cluster_id') or card.get('strategy_cluster')} source {code} (story pending the worker's watch)",
                premise=f"Direct copy of source {code}; story and hook to be read from the source video.",
                source_references=[{"source_reel_id": f"ig:{code}", "url": url, "role": "primary"}], source_url=url,
                variants=[{"id": f"{ec}-RV1", "treatment": ((tpl.get("variants") or [{}])[0] or {}).get("treatment") or TREATMENT,
                           "changed_fields": []}],
                brief_ref=f"{bid} {test_id} item {item_id(slot['key'])}; remove captions (clean frame); made ready by the server (slot_ready)",
                status="DRAFT",
                workspace={"status": "draft", **({"task_id": task_id} if task_id else {}),
                           **({"profile_id": (tpl.get("workspace") or {}).get("profile_id")} if (tpl.get("workspace") or {}).get("profile_id") else {}),
                           **({"format_label": (tpl.get("workspace") or {}).get("format_label")} if (tpl.get("workspace") or {}).get("format_label") else {})})
    return card, None


def _save(card: dict, test_id: str, RW) -> dict:
    """The two Reel Workspace calls the Producer's marketing_reel_card_save + assign make (call-only)."""
    saved = RW.save_card(card, expected_revision=None, actor=ACTOR)
    rev = int((saved.get("workspace") or {}).get("revision") or 0)
    return RW.assign_test(saved["id"], test_id, expected_revision=rev, actor=ACTOR)


def _card_usable(c: dict | None, test_id: str, jobs_ec: set) -> bool:
    if not isinstance(c, dict):
        return False
    w = c.get("workspace") or {}
    if w.get("archived_at") or w.get("deleted_at") or c.get("id") in jobs_ec:
        return False
    if any(v.get("output") or v.get("published_url") for v in c.get("variants") or [] if isinstance(v, dict)):
        return False
    return any(isinstance(t, dict) and t.get("test_id") == test_id for t in w.get("test_assignments") or [])


def _primary(c: dict) -> str | None:
    for r in c.get("source_references") or []:
        if isinstance(r, dict) and r.get("source_reel_id"):
            return _code(r["source_reel_id"])
    return None


# ------------------------------------------------------------------ the pass
def _call_sources(sources_for, cid: str, exclude, model: str | None = None):
    if sources_for is None:
        return []
    if model:
        try:
            return sources_for(cid, exclude=exclude, model=model)
        except TypeError:
            pass
    return sources_for(cid, exclude=exclude)


def _model_id_of(profile_id: str | None, fallback: str | None = None) -> str | None:
    if fallback:
        return str(fallback).strip().upper()
    if not profile_id:
        return None
    try:
        import cluster_bank as _CB
        return _CB.model_of_account(profile_id)
    except Exception:  # noqa: BLE001
        return None


def _plain_out(tried: list) -> str:
    """ONE plain reason for a slot whose every looked-at source is out."""
    if not tried:
        return "no usable source left in this cluster (the Strategist refills, R-SUPPLY)"
    steps = {}
    for t in tried:
        steps[t["step"]] = steps.get(t["step"], 0) + 1
    words = {"captions": "burned-in captions", "length": "over 30 s", "uses": "used 4 times", "download": "not downloadable"}
    parts = ", ".join(f"{n} {words.get(s, s)}" for s, n in sorted(steps.items(), key=lambda x: -x[1]))
    return f"no usable source: {len(tried)} checked ({parts}); the Strategist refills the cluster"


def run(slots: list[dict], *, now: datetime | None = None, cards: list | None = None, manifest: dict | None = None,
        packs: dict | None = None, jobs_ec: set | None = None, ready_cards: dict | None = None, sources_for=None, task_for=None,
        wake_states: dict | None = None, RW=None, build_pack=None, dry: bool = True, deadline: float | None = None,
        model_name: str = "the model", cfg: dict | None = None, store: dict | None = None, avoid_for=None) -> dict:
    """One pass over the open Reel slots. dry=True: the verdicts only (no card, no pack, no state write).
    sources_for(cluster_id, exclude) -> [codes] (production_autorelease.newest_sources); ready_cards: {cluster_id: [ec, ...]}
    (production_batches.copy_ready); build_pack(code, seconds_left) -> bool."""
    now = now or _now()
    cfg = {**DEFAULTS, **(cfg or settings())}
    st = store if store is not None else _store()
    recs = st["slots"]
    by_id = {c["id"]: c for c in cards or [] if isinstance(c, dict) and c.get("id")}
    jobs_ec = jobs_ec or set()
    ready_cards = ready_cards or {}
    wake_states = wake_states or {}
    out, made, packs_built = {}, 0, 0
    live_keys = {s["key"] for s in slots}
    claimed_ec = {r.get("ec_id") for k, r in recs.items() if k in live_keys and r.get("ec_id")}
    claimed_src = {r.get("source") for k, r in recs.items() if k in live_keys and r.get("source")}
    out_all: set = set()            # a source out for one slot (captions, length, uses, download) is out for every slot this pass
    out_list: list = []
    for s in sorted(slots, key=lambda x: (str(x.get("cluster_id")), int(x.get("n") or 0))):
        key, test_id, cid = s["key"], s.get("test_id"), s.get("cluster_id")
        rec = dict(recs.get(key) or {})
        tried = [t for t in rec.get("tried") or [] if isinstance(t, dict)]
        out_codes = {t["code"] for t in tried} | out_all
        if avoid_for is not None and test_id:   # ap1129 TR change 4: a retry Test never reuses a source of the failed batch
            out_codes |= set(avoid_for(test_id) or ())
        task = s.get("task_id") or (task_for(test_id) if task_for and test_id else None)
        verdict = None

        def judge(code, ec=None):
            return source_check(code, manifest=manifest or {}, packs=packs or {}, cards=list(by_id.values()), cfg=cfg, own_ec=ec,
                                record=not dry)

        # 1) the slot's own card from an earlier pass
        ec = rec.get("ec_id")
        if ec and (_card_usable(by_id.get(ec), test_id, jobs_ec) or (dry and ec not in by_id and rec.get("planned"))):
            code = rec.get("source") or _primary(by_id.get(ec) or {})
            v = judge(code, ec)
            if v["ok"] or v["wait"]:
                verdict = (ec, code, v)
            else:
                tried.append({"code": code, "step": v["step"], "why": v["reason"]})
                out_codes.add(code)
                claimed_ec.discard(ec)
                claimed_src.discard(code)
        elif ec:
            claimed_ec.discard(ec)
            claimed_src.discard(rec.get("source"))
        # 2) a ready copy card of this Test (production_batches.copy_ready), then 3) the cluster's next usable source
        looked = 0
        if verdict is None:
            for ec2 in ready_cards.get(cid) or []:
                c = by_id.get(ec2)
                if ec2 in claimed_ec or not _card_usable(c, test_id, jobs_ec):
                    continue
                code = _primary(c)
                if not code or code in out_codes or code in claimed_src:
                    continue
                v = judge(code, ec2)
                if v["ok"] or v["wait"]:
                    verdict = (ec2, code, v)
                    break
                tried.append({"code": code, "step": v["step"], "why": v["reason"]})
                out_codes.add(code)
        if verdict is None and sources_for is not None:
            for code in _call_sources(sources_for, cid, claimed_src | out_codes, _model_id_of(s.get('profile_id'), s.get('model'))):
                if looked >= int(cfg["candidates_per_slot"]):
                    break
                looked += 1
                ec2 = card_id(test_id, code)
                existing = by_id.get(ec2)
                if existing is not None and not _card_usable(existing, test_id, jobs_ec):
                    tried.append({"code": code, "step": "card", "why": f"card {ec2} for source {code} already has a job or a video"})
                    out_codes.add(code)
                    continue
                v = judge(code, ec2 if existing else None)
                if v["ok"] or v["wait"]:
                    verdict = (ec2, code, v)
                    break
                tried.append({"code": code, "step": v["step"], "why": v["reason"]})
                out_codes.add(code)
        for t in tried:
            if t.get("step") in ("captions", "length", "uses", "download") and t["code"] not in out_all:
                out_all.add(t["code"])
                out_list.append(t)
        rec["tried"] = tried[-12:]
        rec["checked_at"] = _iso(now)
        rec["item_id"] = item_id(key)
        offered = wake_states.get(item_id(key)) in OFFERED
        if verdict is None:
            seen = {t["code"] for t in tried}
            rec.update(ready=False, ec_id=None, source=None, reason=_plain_out(tried + [t for t in out_list if t["code"] not in seen]),
                       step="source", hold=not offered)
        else:
            ec, code, v = verdict
            claimed_ec.add(ec)
            claimed_src.add(code)
            rec.update(ec_id=ec, source=code)
            if ec not in by_id:                                     # make the card (same calls as the Producer)
                payload, why = new_card(s, code, cards=list(by_id.values()), task_id=task, model_name=model_name)
                if payload is None:
                    rec.update(ready=False, ec_id=None, reason=why, step="card", hold=not offered)
                    out[key] = rec
                    recs[key] = rec
                    continue
                if dry:
                    rec["planned"] = True
                    by_id[ec] = payload                             # later slots in this dry pass see it as taken
                elif made >= int(cfg["max_cards_per_run"]):
                    rec.update(ready=False, reason="waits for the next pass (card limit for one run reached)", step="card", hold=not offered)
                    out[key] = rec
                    recs[key] = rec
                    continue
                else:
                    try:
                        saved = _save(payload, test_id, RW)
                        by_id[saved["id"]] = saved
                        made += 1
                        rec.pop("planned", None)
                        rec["made_at"] = _iso(now)
                    except Exception as exc:  # noqa: BLE001
                        rec.update(ready=False, ec_id=None, reason=f"the card could not be saved: {str(exc)[:120]}", step="card",
                                   hold=not offered)
                        out[key] = rec
                        recs[key] = rec
                        continue
            elif not dry and task and not ((by_id[ec].get("workspace") or {}).get("task_id")):
                rec["task_id_missing_on_card"] = True               # a hand-made card without the task id: job_draft takes it from the slot
            if v["wait"] and v["step"] == "pack" and not dry and build_pack is not None and cfg.get("pack_build") and packs_built < 1:
                left = (deadline - time.monotonic()) if deadline else 600.0
                if left >= float(cfg["pack_min_s"]):
                    packs_built += 1
                    if build_pack(code, left - 20):
                        packs = dict(packs or {})
                        packs.update(_load(ROOT / "state" / "source_packs.json", {}).get("packs") or {})
                        v = source_check(code, manifest=manifest or {}, packs=packs, cards=list(by_id.values()), cfg=cfg, own_ec=ec,
                                         record=not dry)
                        if not (v["ok"] or v["wait"]):          # built, and the pack shows captions: the next pass takes the next source
                            rec["tried"] = (rec["tried"] + [{"code": code, "step": v["step"], "why": v["reason"]}])[-12:]
            if v["ok"]:
                rec.update(ready=True, reason=v.get("reason") or "ready", step="ok", hold=False, duration_s=v.get("duration_s"),
                           pack_pending=bool(v.get("pack_pending")), ready_at=rec.get("ready_at") or _iso(now))
            elif v["wait"]:
                rec.update(ready=False, reason=v["reason"], step=v["step"], hold=not offered)
            else:
                rec.update(ready=False, reason=v["reason"], step=v["step"], hold=not offered)
        out[key] = rec
        recs[key] = rec
    rep = {"at": _iso(now), "dry": dry, "slots": len(slots), "ready": sum(1 for r in out.values() if r.get("ready")),
           "not_ready": sum(1 for r in out.values() if not r.get("ready")), "cards_made": made, "packs_built": packs_built,
           "verdicts": {k: {x: r.get(x) for x in ("ready", "ec_id", "source", "reason", "step", "hold", "planned")} for k, r in out.items()},
           "_cards": list(by_id.values())}
    if not dry:
        cut = _iso(datetime.fromtimestamp(now.timestamp() - 86400, UTC))
        for k in [k for k, r in recs.items() if k not in live_keys and str((r or {}).get("checked_at") or "") < cut]:
            recs.pop(k, None)                                     # done / gone slots leave the store a day later
        st["runs"] = (st.get("runs") or [])[-49:] + [{k: rep[k] for k in ("at", "slots", "ready", "not_ready", "cards_made", "packs_built")}]
        st["updated_at"] = _iso(now)
        if store is None:
            _atomic_write(STORE, st)
    return rep


# ------------------------------------------------------------------ stagea-ready-1202: a Stage A Test's own cards (ST-2) + its ECs (ST-1)
# MEASURED Dec 2 (read only): camp_0029 (Stage A NC9, Nov 29 - Dec 1, closed NO RESULT) never got a card. This module only saw
# Production batch slots (production_batches.plan reads snap["production"]) and copied card fields only from an earlier Production
# card of the same Test, which a new Stage A Test never has; its MAKE_REELS hand-out names no sources, so the Producer answered
# "0 cards linked" four times (wake items Nov 29-30). R-SLOT-READY: the server makes the next Reel cards itself when a slot is open,
# at most 3 a run, through the normal card path, without waiting for a source pack. A Stage A Test's slots are its design: 3 ECs
# from 3 distinct usable sources of its vertical, each with RV1 (the straight copy master) and RV2 (the same master, alternate plain
# subtitle typography only: the Stage A RV axis of camp_0010 and C1-REPAIR-20261112-EC04), = the bridge's 3 EC x 2 RV contract.
# camp_0017 (USR repair, parked by Vincent Nov 25) had 4 cards: a person rejected EC02 in Review (remake_ok "skipped"; job_preflight:
# "use the next source"), EC04 took its place, EC02 stayed on the Test, and the job starter listed all 4 in plan.ecs, which the
# bridge refuses. design_cards() is the one owner of "the Test's ECs": this module counts with it, the job starter lists it.
STAGEA_STAGES = ("stage_a",)   # USR / PVR repairs remake their parent's ECs (next_test.repair_draft): never new sources here
DESIGN_DEFAULT = (6, 1)        # drop-qual-1207 (Dec 7 2026): 6 distinct ECs x 1 (zero RV2); extends to 12 on 18-29.9% US
RV_PLAN = (("RV1: 100% original footage/audio (prompt_only + native wan3_0 voice) with proven market copy script (zero RV2).", []),)
SOURCE_FIDELITY = {"adaptation_mode": "direct_copy", "replace_only": ["identity"],
                   "story_dialogue_lock": "source story, language, music and CTA kept from the source (outfit and setting kept from source)"}


def design(test: dict) -> tuple[int, int]:
    """(ECs, RVs per EC) for Stage A (Dec 7 2026): 6 distinct ECs x 1 (zero RV2), up to 12 ECs when borderline-extended."""
    d = test.get("test_design") if isinstance(test.get("test_design"), dict) else {}
    try:
        e = int(d.get("ecs") or DESIGN_DEFAULT[0])
    except (TypeError, ValueError):
        e = DESIGN_DEFAULT[0]
    if not (1 <= e <= 12):
        e = DESIGN_DEFAULT[0]
    # drop-qual-1207: zero RV2 variants on Stage A (always rv_count = 1)
    return (e, 1)


def _posted(c: dict) -> bool:
    return any(isinstance(v, dict) and (v.get("published_url") or (v.get("publication_sync") or {}).get("url"))
               for v in c.get("variants") or [])


def _tests_of(c: dict) -> set:
    return {t.get("test_id") for t in (c.get("workspace") or {}).get("test_assignments") or [] if isinstance(t, dict)}


def design_cards(cards: list, test_id: str, rejected=()) -> list:
    """ST-1: the Test's EC cards that count toward its design and go into a bridge job's plan.ecs: assigned to the Test, not archived
    or deleted, and not a card a person rejected in Review (remake_ok "skipped") with no posted version. Sorted by id. Pure."""
    rej = set(rejected or ())
    out = []
    for c in cards or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        w = c.get("workspace") or {}
        if w.get("archived_at") or w.get("deleted_at") or test_id not in _tests_of(c):
            continue
        if c["id"] in rej and not _posted(c):
            continue
        out.append(c)
    return sorted(out, key=lambda c: str(c["id"]))


def rejected_ecs() -> set:
    """Cards rejected in Review (remake_ok state "skipped") or skipped by default after 24 h (waiting + default_skipped_at):
    job_preflight says "use the next source" for both. Unreadable = none (every assigned card counts, as before)."""
    try:
        import remake_ok as RO
        return {k for k, e in (RO.entries() or {}).items()
                if isinstance(e, dict) and (e.get("state") == "skipped" or (e.get("state") == "waiting" and e.get("default_skipped_at")))}
    except Exception:  # noqa: BLE001
        return set()


def _vid(test: dict) -> str | None:
    sc = test.get("strategy_cluster")
    return str(sc.get("id") or "") or None if isinstance(sc, dict) else (str(sc) if sc else None)


def _ref(test: dict, key: str):
    v = test.get(key)
    return (v.get("id") or v.get("label")) if isinstance(v, dict) else v


def stagea_tests(camps: list, *, vertical_ok, held=None) -> list:
    """Open Stage A Reel Tests on a bank vertical: stage_a, mode reels, no end, not failed / archived, no verdict, not held. Pure."""
    out = []
    for t in camps or []:
        if not isinstance(t, dict) or not t.get("id") or t.get("ofm_stage") not in STAGEA_STAGES or t.get("mode") != "reels":
            continue
        if t.get("evidence_domain", "reel") not in (None, "reel") or t.get("end") or t.get("failed") or t.get("archived"):
            continue
        if (((t.get("qualification_read") or {}).get("decision") or {}).get("value")):
            continue
        vid = _vid(t)
        if not vid or (held is not None and held(t["id"])) or not vertical_ok(vid):
            continue
        out.append(t)
    return out


def stagea_card(test: dict, code: str, *, task_id: str | None, model_name: str = "the model") -> dict:
    """The payload for reel_workspace.save_card of one Stage A EC (DRAFT; fields from the Test record itself). Pure."""
    tid, vid = test["id"], _vid(test)
    fmt = _ref(test, "format")
    ec = card_id(tid, code)
    url = f"https://www.instagram.com/reel/{code}"
    _, n_rvs = design(test)
    rvs = []
    for i in range(1, n_rvs + 1):
        treat, ch = RV_PLAN[i - 1] if i <= len(RV_PLAN) else (f"RV{i}: same master, caption style {i} only.", ["caption_presentation"])
        rvs.append({"id": f"{ec}-RV{i}", "treatment": treat, "changed_fields": list(ch)})
    cons = {k: v for k, v in (("icp_id", _ref(test, "icp")), ("position_id", _ref(test, "position")),
                              ("brand_core_id", _ref(test, "brand_core"))) if v}
    label = (test.get("strategy_cluster") or {}).get("label") if isinstance(test.get("strategy_cluster"), dict) else None
    card = {"id": ec, "schema_version": "execution-concept.v2", "stage": test.get("ofm_stage"), "target_stage": test.get("ofm_stage"),
            "strategy_cluster": vid, **({"format": fmt} if fmt else {}), **({"context": label} if label else {}),
            "story": STORY_PLACEHOLDER.format(name=model_name), "material_origin": "adapted",
            "constraints": {**cons, "delivery": "Normal"}, "source_fidelity": json.loads(json.dumps(SOURCE_FIDELITY)),
            "title": f"{tid} {vid} source {code} (story pending the worker's watch)",
            "premise": f"Direct copy of source {code}; story and hook to be read from the source video.",
            "source_references": [{"source_reel_id": f"ig:{code}", "url": url, "role": "primary"}], "source_url": url,
            "variants": rvs, "status": "DRAFT",
            "brief_ref": f"{tid} Stage A EC from source {code}; remove captions (clean frame); made ready by the server (slot_ready, R-SLOT-READY)",
            "workspace": {"status": "draft", **({"task_id": task_id} if task_id else {}),
                          **({"profile_id": test["profile_id"]} if test.get("profile_id") else {}),
                          **({"format_label": fmt} if fmt else {})}}
    return card


def stagea_run(tests: list, *, cards: list, manifest: dict, packs: dict, rejected=(), sources_for=None, task_for=None,
               model_for=None, RW=None, dry: bool = True, cfg: dict | None = None, limit: int | None = None,
               now: datetime | None = None, exclude=()) -> dict:
    """One pass over the open Stage A Tests: each gets the cards its design is short of (design_cards), one distinct source each
    (the vertical's usable sources in sources_for order, the same source check as a Production slot), at most `limit` new cards
    (default max_cards_per_run). dry=True: the plan only (nothing saved). Never a second card on a source a card of the Test already
    named (a rejected one too), never a card past the design."""
    now = now or _now()
    cfg = {**DEFAULTS, **(cfg or {})}
    budget = int(cfg["max_cards_per_run"]) if limit is None else max(0, int(limit))
    by_id = {c["id"]: c for c in cards or [] if isinstance(c, dict) and c.get("id")}
    claimed = set(exclude or ())
    made, out = 0, {}
    for t in sorted(tests or [], key=lambda x: str(x.get("id"))):
        tid, vid = t["id"], _vid(t)
        n_ecs, _ = design(t)
        have = design_cards(list(by_id.values()), tid, rejected)
        rec = {"test_id": tid, "vertical": vid, "design": n_ecs, "made": [], "checked_at": _iso(now)}
        if len(have) > n_ecs:
            rec.update(have=[c["id"] for c in have], ready=False, reason=(
                f"{len(have)} cards count toward a {n_ecs}-card design: the bridge refuses this Test's jobs until the replaced card "
                "leaves the Test (Review reject, or archive it)"))
            out[tid] = rec
            continue
        need = n_ecs - len(have)
        mine = {_primary(c) for c in by_id.values() if tid in _tests_of(c)} - {None}
        task = task_for(tid) if (task_for and need) else None
        name = model_for(t) if (model_for and need) else "the model"
        tried, looked = [], 0
        for code in (sources_for(vid, exclude=claimed | mine) if (need and sources_for) else []):
            if need <= 0 or looked >= int(cfg["candidates_per_slot"]) * n_ecs:
                break
            looked += 1
            if code in claimed or code in mine:
                continue
            ec = card_id(tid, code)
            ex = by_id.get(ec)
            if ex is not None and ((ex.get("workspace") or {}).get("archived_at") or (ex.get("workspace") or {}).get("deleted_at")):
                tried.append({"code": code, "step": "card", "why": f"card {ec} for source {code} was archived"})
                continue
            v = source_check(code, manifest=manifest or {}, packs=packs or {}, cards=list(by_id.values()), cfg=cfg,
                             own_ec=ec if ex is not None else None, record=not dry)
            if not v["ok"]:
                tried.append({"code": code, "step": v["step"], "why": v["reason"]})
                continue
            if made >= budget:
                rec["waits"] = "the card limit for one run is reached: the next pass makes the rest"
                break
            if dry:
                plan = stagea_card(t, code, task_id=task, model_name=name)
                plan["workspace"]["test_assignments"] = [{"test_id": tid, "planned": True}]
                by_id[ec] = plan
            else:
                try:
                    if ex is None:
                        saved = _save(stagea_card(t, code, task_id=task, model_name=name), tid, RW)
                    else:   # an earlier pass saved it but its assign did not land: assign only, never a second card
                        saved = RW.assign_test(ec, tid, expected_revision=int((ex.get("workspace") or {}).get("revision") or 0),
                                               actor=ACTOR)
                    by_id[saved["id"]] = saved
                except Exception as exc:  # noqa: BLE001  the next pass tries again (the card id is fixed by Test + source)
                    rec["error"] = f"card {ec} could not be saved: {str(exc)[:120]}"
                    break
            rec["made"].append(ec)
            claimed.add(code)
            made += 1
            need -= 1
        have = design_cards(list(by_id.values()), tid, rejected)
        rec["have"] = [c["id"] for c in have]
        rec["ready"] = len(have) == n_ecs
        if rec["ready"]:
            rec["reason"] = "every card of the design exists" + (f" (task {task} on the new cards)" if rec["made"] and task else "")
        elif rec.get("error") or rec.get("waits"):
            rec["reason"] = rec.get("error") or rec["waits"]
        else:
            steps: dict = {}
            for x in tried:
                steps[x["step"]] = steps.get(x["step"], 0) + 1
            words = {"captions": "burned-in captions", "length": "over 30 s", "uses": "used 4 times", "download": "not downloaded",
                     "card": "card archived", "pack": "pack missing"}
            parts = ", ".join(f"{n} {words.get(k, k)}" for k, n in sorted(steps.items(), key=lambda x: -x[1]))
            rec["reason"] = (f"{len(have)} of {n_ecs} cards: no more usable sources in vertical {vid}"
                             + (f" ({len(tried)} checked: {parts})" if tried else "") + "; the Strategist refills it (R-SUPPLY)")
        rec["tried"] = tried[-12:]
        out[tid] = rec
    return {"at": _iso(now), "dry": dry, "tests": len(out), "cards_made": made, "ready": sum(1 for r in out.values() if r.get("ready")),
            "verdicts": out, "_cards": list(by_id.values())}


STAGEA_INPUTS_HOOK = None   # tests: fn() -> the dict _stagea_inputs() returns


def _model_name(test: dict) -> str:
    try:
        import model_guard as MG
        m = MG.model_of(str(test.get("profile_id") or ""))
        return (MG.name_of(m) if m else None) or "the model"
    except Exception:  # noqa: BLE001
        return "the model"


def _stagea_inputs() -> dict:
    """Live inputs of the Stage A part, read only. No open Stage A Test = nothing else is read."""
    if STAGEA_INPUTS_HOOK is not None:
        return STAGEA_INPUTS_HOOK()
    d = _load(STATE / "campaigns.json", {})
    camps = d.get("campaigns") if isinstance(d, dict) else d
    camps = list(camps.values()) if isinstance(camps, dict) else (camps or [])
    import verticals as V
    try:
        import job_exclusions as JX
        held = JX.test_held
    except Exception:  # noqa: BLE001
        held = None
    tests = stagea_tests(camps, vertical_ok=V.is_vertical, held=held)
    if not tests:
        return {"tests": []}
    import production_autorelease as AR
    ar = AR.rule()
    fresh = {str(x).upper() for x in ar.get("fresh_only_clusters") or []}
    supply = AR._supply()
    cache: dict = {}
    return {"tests": tests, "rejected": rejected_ecs(), "packs": (_load(STATE / "source_packs.json", {}) or {}).get("packs") or {},
            "sources_for": lambda cid, exclude=(), model=None: AR.newest_sources(
                cid, exclude=exclude, k=60, supply=supply,
                fresh_only=str(cid or "").upper() in fresh, model=model),
            "task_for": lambda t: AR.task_for_test(t, cache), "model_for": _model_name}


def stagea_live(*, dry: bool = True, limit: int | None = None, exclude=(), cards: list | None = None, manifest: dict | None = None,
                now: datetime | None = None, cfg: dict | None = None, RW=None) -> dict:
    """The Stage A part on live inputs. Not dry: new cards through the pinned Reel Workspace (call-only) and one record per Test in
    slot_ready_state.json ("stagea": ready, the Test's cards, the one reason)."""
    cfg = cfg or settings()
    inp = _stagea_inputs()
    if not inp.get("tests"):
        if not dry:
            st = _store()
            if (st.get("stagea") or {}).get("tests"):
                st["stagea"] = {"at": _iso(now or _now()), "tests": {}}
                _atomic_write(STORE, st)
        return {"tests": 0, "cards_made": 0, "ready": 0, "verdicts": {}}
    if RW is None:
        import reel_workspace as RW      # pinned: call-only (save_card, assign_test, _read)
    if cards is None:
        cards = RW._read().get("cards") or []
    if manifest is None:
        manifest = (_load(MANIFEST, {}) or {}).get("items") or {}
    rep = stagea_run(inp["tests"], cards=cards, manifest=manifest, packs=inp.get("packs") or {}, rejected=inp.get("rejected") or (),
                     sources_for=inp.get("sources_for"), task_for=inp.get("task_for"), model_for=inp.get("model_for"), RW=RW, dry=dry,
                     cfg=cfg, limit=limit, now=now, exclude=exclude)
    if not dry:
        st = _store()
        st["stagea"] = {"at": rep["at"], "tests": {k: {x: r.get(x) for x in ("ready", "have", "made", "reason", "vertical", "checked_at")}
                                                  for k, r in rep["verdicts"].items()}}
        _atomic_write(STORE, st)
    return rep


def with_stagea(rep: dict, *, now: datetime | None, manifest: dict | None, dry: bool, cfg: dict | None = None) -> dict:
    """After the Production slots of one pass: the Stage A part inside the same card limit, never a source a slot of this pass took.
    A failure here is reported and never undoes the Production result."""
    cfg = cfg or settings()
    if cfg.get("stage_a") is False:
        rep["stagea"] = {"on": False}
        return rep
    try:
        made = int(rep.get("cards_made") or 0)
        claimed = {v.get("source") for v in (rep.get("verdicts") or {}).values() if isinstance(v, dict) and v.get("source")}
        sa = stagea_live(dry=dry, limit=max(0, int(cfg["max_cards_per_run"]) - made), exclude=claimed, cards=rep.get("_cards"),
                         manifest=manifest, now=now, cfg=cfg)
        if sa.get("_cards") is not None:
            rep["_cards"] = sa.pop("_cards")
        rep["stagea"] = {k: sa.get(k) for k in ("tests", "cards_made", "ready", "verdicts") if k in sa}
    except Exception as exc:  # noqa: BLE001
        rep["stagea"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    return rep


# ------------------------------------------------------------------ live inputs (read only)
def open_slots(snap: dict | None = None) -> tuple[list[dict], dict]:
    """The current batch's Reel slots that still need a card: open, or held by this module. (slots, snap)."""
    import production_batches as PBT
    if snap is None:   # the wake tick's own snapshot (its Reel QA reads re-open a slot whose Reel failed; PBT._snap has none)
        import wake_dispatch as WD
        import wake_events as WE
        d = WD._read()
        now = _now()
        snap = WE.snapshot(d.get("inputs") or {}, d.get("cache") or {}, now)
        snap["now"] = now
    sn = snap
    cur = PBT.plan(sn)["current"]
    out = [s for s in cur.get("slots") or [] if not s.get("done") and not s.get("in_progress") and not s.get("job_id")
           and (s.get("open") or s.get("held_by") == "slot_ready")]
    return out, sn


def reusable_cards(cards: list, slots: list, jobs_ec: set, preflight=None) -> dict:
    """{cluster_id: [ec, ...]} hand-made or earlier direct-copy cards of the slots' Tests with no job and no video, whose paid steps
    the server would allow (job_preflight without its source part: the source is judged here). The copy_ready rule, read here so a
    card whose pack is still missing is reused instead of orphaned."""
    tests = {s.get("test_id"): s.get("cluster_id") for s in slots if s.get("test_id")}
    out: dict = {}
    for c in cards or []:
        if not isinstance(c, dict) or str(c.get("material_origin") or "").lower() in ("remix", "original"):
            continue
        w = c.get("workspace") or {}
        tids = [t.get("test_id") for t in w.get("test_assignments") or [] if isinstance(t, dict)]
        cid = next((tests[t] for t in sorted(tids, key=str) if t in tests), None)
        if not cid or (c.get("strategy_cluster") and c["strategy_cluster"] != cid):
            continue
        if not any(_card_usable(c, t, jobs_ec) for t in tids if t in tests) or not _primary(c):
            continue
        if preflight is not None:
            try:
                if not preflight(c)[0]:
                    continue
            except Exception:  # noqa: BLE001
                pass
        out.setdefault(cid, []).append(c["id"])
    for v in out.values():
        v.sort()
    return out


def _wake_states() -> dict:
    items = (_load(WAKE_ITEMS, {}) or {}).get("items") or {}
    return {k: v.get("state") for k, v in items.items() if isinstance(v, dict)}


def _build_pack(code: str, seconds: float) -> bool:
    """The existing builder as its own process (python -m core.source_pack pack CODE), killed at the time left. True = built."""
    try:
        r = subprocess.run([sys.executable, "-m", "core.source_pack", "pack", code], cwd=str(ROOT), capture_output=True, text=True,
                           timeout=max(30, int(seconds)))
        return r.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def live(dry: bool = True, deadline: float | None = None) -> dict:
    import production_autorelease as AR
    import production_batches as PBT
    import reel_workspace as RW          # pinned: call-only (save_card, assign_test, _read)
    slots, sn = open_slots()
    ar = AR.rule()
    fresh = {str(x).upper() for x in ar.get("fresh_only_clusters") or []}
    supply = sn.get("supply") or {}

    def sources_for(cid, exclude=(), model=None):
        return AR.newest_sources(cid, exclude=exclude, k=60, supply=supply, fresh_only=str(cid or "").upper() in fresh, model=model)
    cache: dict = {}
    try:
        import job_draft as JD
        jobs = JD.bridge_jobs(since_days=3650, strict=True)
    except Exception:  # noqa: BLE001
        jobs = None
    if jobs is None:
        return {"error": "bridge job list not readable: nothing made this pass"}
    jobs_ec = {e for j in jobs if j.get("state") not in ("cancelled",) for e in j.get("ec_ids") or []}
    model = "the model"
    try:
        import job_draft as JD
        model = JD._model(slots[0]) if slots else model
    except Exception:  # noqa: BLE001
        pass
    cards = RW._read().get("cards") or []
    try:
        import job_preflight as JP
        pf = lambda c: JP.card_ok(c, source=False)   # noqa: E731
    except Exception:  # noqa: BLE001
        pf = None
    man = (_load(MANIFEST, {}) or {}).get("items") or {}
    rep = run(slots, cards=cards, manifest=man,
              packs=(_load(STATE / "source_packs.json", {}) or {}).get("packs") or {}, jobs_ec=jobs_ec,
              ready_cards=reusable_cards(cards, slots, jobs_ec, pf), sources_for=sources_for, task_for=lambda t: AR.task_for_test(t, cache),
              wake_states=_wake_states(), RW=RW, build_pack=_build_pack, dry=dry, deadline=deadline, model_name=model,
              avoid_for=_avoid_for())
    return with_stagea(rep, now=None, manifest=man, dry=dry)   # stagea-ready-1202: --dry shows the Stage A plan too


def _avoid_for():
    """ap1129 TR change 4: stagea_retry.avoid_sources while R-STAGEA-POP-RETRY is in force, else None (today: nothing avoided)."""
    try:
        import stagea_retry as SRT
        return SRT.avoid_sources if SRT.on() else None
    except Exception:  # noqa: BLE001
        return None


def tick_slots(cands: list) -> list:
    """The wake tick's Reel slots (wake_events.det_reel_job_ready output) that still need a card: open, or held by this module."""
    return [c for c in cands or [] if isinstance(c, dict) and c.get("event") == "reel_job_ready" and c.get("bot") == "producer"
            and c.get("key") and not c.get("done") and not c.get("in_progress") and not c.get("job_id")
            and c.get("state_hint") not in ("done", "acked") and (c.get("open", True) and not c.get("held") or c.get("held_by") == "slot_ready")]


def tick(cands: list, *, now: datetime | None = None, cards: list | None = None, manifest: dict | None = None) -> dict:
    """The wake tick (core/job_draft.run, inside the tick): cards + verdicts for this tick's slots, at most max_cards_per_run new
    cards, never a pack build (that takes minutes). Switch off = nothing. Never raises."""
    if not on():
        return {"on": False}
    try:
        import job_draft as JD
        import production_autorelease as AR
        import reel_workspace as RW      # pinned: call-only
        jobs = JD.bridge_jobs(since_days=3650, strict=True)
        if jobs is None:
            return {"error": "bridge job list not readable: nothing made this tick"}
        jobs_ec = {e for j in jobs if j.get("state") not in ("cancelled",) for e in j.get("ec_ids") or []}
        slots = tick_slots(cands)
        if cards is None:
            cards = RW._read().get("cards") or []
        if manifest is None:
            manifest = (_load(MANIFEST, {}) or {}).get("items") or {}
        ar = AR.rule()
        fresh = {str(x).upper() for x in ar.get("fresh_only_clusters") or []}
        supply = AR._supply()
        cache: dict = {}
        try:
            import job_preflight as JP
            pf = lambda c: JP.card_ok(c, source=False)   # noqa: E731
        except Exception:  # noqa: BLE001
            pf = None
        rep = run(slots, now=now, cards=cards, manifest=manifest,
                  packs=(_load(STATE / "source_packs.json", {}) or {}).get("packs") or {}, jobs_ec=jobs_ec,
                  ready_cards=reusable_cards(cards, slots, jobs_ec, pf),
                  sources_for=lambda cid, exclude=(): AR.newest_sources(cid, exclude=exclude, k=60, supply=supply,
                                                                        fresh_only=str(cid or "").upper() in fresh),
                  task_for=lambda t: AR.task_for_test(t, cache), wake_states=_wake_states(), RW=RW, build_pack=None, dry=False,
                  avoid_for=_avoid_for(),
                  model_name=JD._model(slots[0]) if slots else "the model")
        return with_stagea(rep, now=now, manifest=manifest, dry=False)   # stagea-ready-1202 ST-2: open Stage A Tests' own cards
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def step(deadline: float | None = None) -> dict:
    """For the reels-source-supply run (every 15 min, 300 s limit): build ONE missing source pack of a slot's source with the
    existing builder, only when pack_min_s of the run's budget is left. Cards are made in the wake tick (tick). Never raises."""
    try:
        cfg = settings()
        if not cfg["on"] or not cfg.get("pack_build"):
            return {"on": cfg["on"]}
        want = wanted()
        left = (deadline - time.monotonic()) if deadline else 0.0
        if not want:
            return {"on": True, "packs_wanted": 0}
        if left < float(cfg["pack_min_s"]):
            return {"on": True, "packs_wanted": len(want), "built": None, "why": f"only {left:.0f} s of the run left"}
        return {"on": True, "packs_wanted": len(want), "built": want[0] if _build_pack(want[0], left - 20) else None}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--run" in argv:
        if not on():
            print(json.dumps({"on": False, "note": "switch off (state/slot_ready.json)"}))
            return 0
        print(json.dumps(live(dry=False, deadline=time.monotonic() + 600), indent=1, default=str))
        return 0
    print(json.dumps(live(dry=True), indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
