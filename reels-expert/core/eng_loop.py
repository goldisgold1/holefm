"""eng_loop (ap1129 ENG, Nov 29, 2026): the engineering loop. The machine needs an engineer less over time because every failure
leaves the SYSTEM a memory, not just a patch.

Why (owner, Nov 29): one-off fixes cannot be afforded; a fixer that sees one alarm at a time loses sight and patches forever.
So: every alarm is sorted by evidence; an engineering fault opens ONE ticket; every fix must leave a test that reproduces it and an
updated map (docs/MODULES.md); fixes are counted per part; the same kind of fault coming back after a loop fix is the loop failing;
three fixes in one part in 30 days is a question to the owner: rebuild it or keep patching (default: keep as is).

    CONFIG                 every threshold, labelled TARGET (owner brief or an existing rule) or GUESS (Claude's pick)
    sort_cause()           retry | recipe | engineer, from evidence (integrity, never once succeeded, persisted, recipe tried N days)
    RECIPES / recipes()    a named cause -> an EXISTING repair (data plus a thin call), with a cap a day and a cleared check;
                           only the ones proven on a real run are on; none may post, spend, approve or reject, change a rule, silence
    sync(causes, ...)      the doctor's hook (core/doctor.py eng_sync): sort, open / update / close tickets, run due call recipes,
                           send owner cards once through the doctor's card path. Dry = nothing written, nothing called, nothing sent
    set_status()           the fixer moves a ticket (picked up, fix proposed, installed on trial, rolled back, needs owner);
                           closing is automatic only (alarm away a full window after an install)
    record_fix()           the fix ledger; refuses a fix with no reproducing scenario or no map update. A change that is an owner
                           decision or a rule change is recorded with the class owner_change (CHANGE_CLASSES): kept and counted
                           per part for the map, never a loop-failure card, never in the weekly cap or the rebuild count (ap1129 L1)
    stats() / can_install()  fixes per part (30 days), per week, repeats; the weekly cap
    selfattack_run / selfattack_file   the nightly self-attack (simulator fault scenarios, fresh seed) -> a ticket per failing one

One writer: state/eng_tickets.json and state/eng_ledger.json are written only here (atomic, under a lock; a broken file is set
aside, never lost). It reads the watchdog's stored result (state/watchdog.json) and the causes the doctor hands it; it never writes
another module's fact. What people read (owner cards) is plain: no internal codes, no money numbers.
CLI: python -m core.eng_loop list | show ID | status ID STATUS --by WHO [--note T] | record ... | stats | can-install | sort [--live]
     | seed | selfattack-run --out DIR | selfattack-file DIR       (run as root on the server: the doctor writes these files as root)
UNPINNED. Spec: brief ap1129 ENG; contract for the fixer: docs/FIXER.md."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import json
import os
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("ENG_STATE_DIR") or ROOT / "state")
TICKETS = STATE / "eng_tickets.json"
LEDGER = STATE / "eng_ledger.json"
LOCK = STATE / ".eng_loop.lock"
MODULES_MD = ROOT / "docs" / "MODULES.md"
WD_OUT = Path(os.environ.get("WATCHDOG_STATE_DIR") or ROOT / "state") / "watchdog.json"
SIM = ROOT / "tests" / "sim" / "run_all.py"

# ------------------------------------------------------------------------------------------------------------- the config
CONFIG = {
    "persist_h": {"value": 48, "label": "GUESS", "why": "a cause still there after 48 hours of the machine's own retries will not clear "
                                                       "by retrying"},
    "max_attempts": {"value": 3, "label": "GUESS", "why": "a recipe that ran on 3 days without clearing its cause is not the fix"},
    "clear_window_h": {"value": 24, "label": "GUESS", "why": "after an install the alarm must stay away a full day before the ticket "
                                                            "closes"},
    "recipe_check_h": {"value": 1, "label": "GUESS", "why": "a call recipe's cause must be gone within an hour, else it did not clear"},
    "ledger_days": {"value": 30, "label": "TARGET", "why": "owner brief: fixes per part are counted over 30 days"},
    "rebuild_after": {"value": 3, "label": "TARGET", "why": "owner brief: three fixes in one part = rebuild it or keep patching"},
    "week_cap": {"value": 5, "label": "GUESS", "why": "owner brief default: at most 5 engineer fixes installed a week"},
    "recipe_cap_day": {"value": 1, "label": "GUESS", "why": "a call recipe runs at most once a day per recipe"},
    "summary_fresh_h": {"value": 1, "label": "GUESS", "why": "the stored watchdog result is used to open the summary alarm only when "
                                                           "it is under an hour old"},
}


def cfg(k: str):
    return CONFIG[k]["value"]


def week_cap_on() -> bool:
    """Owner switch (2026-11-29, "Switch it off we are doing upgrade"): state/eng_loop_switches.json {"week_cap_on": false}
    turns the weekly engineer-fix limit off. No file, an unreadable file or a missing key = on (the default)."""
    try:
        return bool(json.loads((LEDGER.parent / "eng_loop_switches.json").read_text()).get("week_cap_on", True))
    except Exception:
        return True


# ------------------------------------------------------------------------------------------------------------- fixed lists
# Fault classes: grouped from the real fixes of Nov 27-29 (SEED below). The fixer must pick one; a new class is a change to this list.
FAULT_CLASSES = {
    "gate_disagree": "two parts disagree about a gate, a rule or a state name",
    "shared_key": "a shared name or key is overwritten (two things under one name)",
    "wrong_link": "the wrong link or file is attached",
    "outside_changed": "an outside screen, service or price changed",
    "wait_no_clock": "a wait with no clock, no reason or no way out",
    "unknown_as_zero": "a number read as zero or fine when it is unknown",
    "switch_not_enforced": "a switch, cap or guard is not enforced on every path",
    "missing_input": "a step's needed input is never filled in by the step before",
    "silent_stop": "a part stops and nothing raises an alarm",
}
# ap1129 L1 (the lead for Vincent, Nov 29): a change that is an owner decision or a rule change is NOT a fault. Recording one under a
# real fault class made the loop queue 8 false "the same kind of fault came back" cards on Nov 29. owner_change rows are kept in the
# ledger and counted per part for the map, but they never raise a loop-failure card, never count toward the weekly engineer-fix cap
# (can_install) and never count toward the "3 fixes in one part -> rebuild?" card. Real fault classes behave exactly as before.
CHANGE_CLASSES = {
    "owner_change": "an owner decision or a rule change built on his word, not a fault",
}


def is_fault(f: dict) -> bool:
    """A ledger row that is an engineering fault fix (every class except the CHANGE_CLASSES)."""
    return (f or {}).get("fault_class") not in CHANGE_CLASSES

# The parts of the machine (docs/MODULES.md has one entry each). area: what a fix there touches (owner areas need the owner).
PARTS = {
    "creator feed": "money", "source supply": "none", "slot cards": "none", "job draft and render": "money",
    "hand-off and rescue": "none", "review queue": "posting", "pre-post checks": "posting", "autopost and posting": "posting",
    "carousel plan, flow and post": "posting", "Stories": "posting", "phone readings ingest": "accounts", "Stacked money": "money",
    "autoloop judges": "rules", "pickers": "rules", "autopilot scope": "rules", "rules of record": "rules", "doctor": "none",
    "watchdog": "none", "engineering loop": "none", "pages people see": "visible",
}
OWNER_AREAS = {"money", "posting", "rules", "accounts", "visible"}
PEOPLE = {"Vincent", "Elle"}
STATUSES = ("open", "picked up", "fix proposed", "installed on trial", "closed", "rolled back", "needs owner")
INTEGRITY = {"watch_shared_video", "watch_handoff_not_video", "watch_hold_no_reason"}
FORBIDDEN = {"post", "spend", "approve", "reject", "rule", "silence"}

WATCH_PART = {"creator_feed": "creator feed", "sources_added": "source supply", "cards_made": "slot cards",
              "reels_started": "job draft and render", "reels_finished": "job draft and render",
              "reels_attached_real": "hand-off and rescue", "review_decisions": "review queue", "checks_cleared": "pre-post checks",
              "reels_posted": "autopost and posting", "carousels_posted": "carousel plan, flow and post", "stories_posted": "Stories",
              "phone_readings": "phone readings ingest", "stacked_money_read": "Stacked money", "hourly_judge": "autoloop judges",
              "shared_video": "hand-off and rescue", "handoff_not_video": "hand-off and rescue", "hold_no_reason": "autopost and posting",
              "unknown": "watchdog", "summary": "watchdog"}
TIMER_PART = {"reels-autoloop": "autoloop judges", "reels-autopost": "autopost and posting", "reels-reel-post": "autopost and posting",
              "reels-carousel-post": "carousel plan, flow and post", "reels-carousel-flow": "carousel plan, flow and post",
              "story-zernio-run": "Stories", "reels-wakes": "pre-post checks", "reels-handoff-rescue": "hand-off and rescue",
              "reels-source-pack": "source supply", "reels-sourcing": "source supply", "reels-source-video-fit": "source supply",
              "reels-tests-board": "autoloop judges", "reels-zernio-reads": "phone readings ingest",
              "reels-stacked-net": "Stacked money", "reels-stacked-month": "Stacked money", "reels-sale-feed": "Stacked money",
              "reels-sensors-watch": "doctor", "reels-stuck-watch": "doctor", "reels-auto-tests": "autoloop judges",
              "reels-auto-triage": "autoloop judges", "reels-fingerprints": "pickers", "holefm-backup-nightly": "doctor"}
CAUSE_PART = {"rv_attach": "hand-off and rescue", "handoff_24h": "hand-off and rescue", "no_task_id": "slot cards",
              "caption_gate": "job draft and render", "source_pack": "job draft and render", "credits_floor": "job draft and render",
              "render_cap": "job draft and render", "worker_slots": "job draft and render", "grok_unclaimed": "job draft and render",
              "test_starved": "job draft and render", "lamp_provider_blocks": "job draft and render",
              "post_gate_read": "pre-post checks", "analyst_over_service": "pre-post checks", "analyst_second_miss": "pre-post checks",
              "wake_cap": "pre-post checks", "wake_unsent": "pre-post checks", "wake_acked_6h": "pre-post checks",
              "wake_ack_timeout": "pre-post checks", "source_video_record": "autopost and posting", "source_caption": "autopost and posting",
              "hold_48h": "autopost and posting", "account_setup_elle": "autopost and posting", "loop_content": "autopost and posting",
              "sources_short": "source supply", "loop_sources": "source supply", "lamp_labels_health": "source supply",
              "pixel_read": "phone readings ingest", "lamp_pixel_reads": "phone readings ingest", "loop_positioning": "phone readings ingest",
              "money_disagree": "Stacked money", "loop_money": "Stacked money", "garbled_captions": "review queue",
              "review_reject": "review queue", "no_result": "autoloop judges", "lamp_views": "autoloop judges",
              "nightly_failed": "pickers", "nightly_stale": "pickers"}
BOT_PART = {"producer": "job draft and render", "analyst": "pre-post checks", "publisher": "autopost and posting",
            "strategist": "source supply", "rosie": "phone readings ingest", "carousel_maker": "carousel plan, flow and post",
            "story_maker": "Stories", "chief": "doctor", "market": "pickers", "growth": "autoloop judges"}
STATION_PART = {"sources": "source supply", "made": "job draft and render", "review": "review queue", "posted": "pre-post checks",
                "views": "autoloop judges", "pvr": "phone readings ingest", "tests": "autoloop judges", "plan": "doctor",
                "watch": "watchdog", "sim": "engineering loop"}
SIM_PART = {"I01": "pre-post checks", "I02": "pre-post checks", "I03": "pre-post checks", "I04": "phone readings ingest",
            "I05": "hand-off and rescue", "I06": "autopost and posting", "I07": "job draft and render", "I08": "job draft and render",
            "I09": "autopost and posting", "I10": "rules of record", "I11": "rules of record", "I12": "autopilot scope",
            "I13": "autoloop judges", "I14": "autoloop judges", "I15": "autopost and posting", "I16": "pre-post checks",
            "A": "autopost and posting", "B": "autoloop judges", "C": "autoloop judges", "D": "pickers", "E": "pickers",
            "F": "pickers", "G": "autoloop judges", "H": "job draft and render", "Z": "engineering loop"}

# ------------------------------------------------------------------------------------------------------------- recipes (level 2)
# Data plus thin calls. Each points at a repair that ALREADY exists. mode "own_timer": the repair runs on its own timer; the loop
# counts the days it ran while the cause stayed. mode "call": the loop calls it (cap a day), then checks the cause cleared.
# proven: "real" (seen working on a real run; proof names the record) or "tests" (only tests). Only real ones may be on.
RECIPES = [
    {"name": "put back each Reel's own video", "kind": "function", "fn": "media_autoclean:repair_swapped", "mode": "call",
     "args": {"dry": False}, "causes": ["watch_shared_video"], "proven": "real",
     "proof": "/root/ap1128/H/repair_swapped_live.json (live run Nov 28, dry false); tests/test_upscale_name_clash_1128H.py",
     "does": ["restore a Reel's own file", "mark it needs_review"], "on": True},
    {"name": "hand-off rescue", "kind": "function", "fn": "handoff_rescue:run", "mode": "own_timer", "timer": "reels-handoff-rescue",
     "causes": ["watch_handoff_not_video", "handoff_24h", "rv_attach", "watch_reels_attached_real"], "proven": "real",
     "proof": "state/handoff_rescue.json done 2026-11-28T16:35:02Z (job page replaced by the video); tests/test_handoff_jobpage_repair_1128H.py",
     "does": ["attach a finished video as needs_review"], "on": True},
    {"name": "second Analyst ask", "kind": "function", "fn": "wake_dispatch:analyst_reask", "mode": "own_timer", "timer": "reels-wakes",
     "causes": ["post_gate_read", "analyst_over_service"], "proven": "real",
     "proof": "state/wake_items.json: 10 ':ask2' items 2026-11-28T11:03Z; tests/test_wake_analyst_reask_1128.py",
     "does": ["wake the Analyst once more"], "on": True},
    {"name": "re-wake once, then a person", "kind": "function", "fn": "wake_dispatch:ack_timeout", "mode": "own_timer",
     "timer": "reels-wakes", "causes": ["wake_acked_6h", "wake_ack_timeout"], "proven": "real",
     "proof": "state/wake_items.json: 25 items with cause ack_timeout (newest 2026-11-28T14:01Z); tests/test_wake_ack_timeout_1128.py",
     "does": ["wake a bot once more", "list an item for a person"], "on": True},
    {"name": "placeholder Reel names renamed", "kind": "function", "fn": "rv_rename:sweep", "mode": "own_timer",
     "timer": "reels-handoff-rescue", "causes": ["rv_placeholder_name"], "proven": "real",
     "proof": "state/rv_rename.json log (30 renames); tests/test_rv_rename_1128.py", "does": ["rename a placeholder Reel id"], "on": True},
    {"name": "nightly job-folder clean", "kind": "script", "fn": "/usr/local/sbin/holefm-jobclean", "mode": "own_timer",
     "timer": "holefm-jobclean", "causes": ["disk_full"], "proven": "real",
     "proof": "/var/lib/holefm-jobclean/log.jsonl run 2026-11-28T18:47Z (dry false, 16 folders cleaned)",
     "does": ["delete work folders of ended jobs (output kept)"], "on": True},
    {"name": "add passed sources from approved creators", "kind": "function", "fn": "source_supply:auto_accept_step",
     "mode": "own_timer", "timer": "reels-source-supply", "causes": ["sources_short", "watch_sources_added", "loop_sources"],
     "proven": "real", "proof": "state/auto_accept_log.json: 20 adds 2026-11-28; tests/test_auto_accept_d2_ap1128.py",
     "does": ["approve sources into a cluster library"], "on": False},
    {"name": "re-check the words of a Reel not checked", "kind": "function", "fn": "prepub_transcript:retry_due", "mode": "own_timer",
     "timer": "reels-autopost", "causes": ["transcript_not_checked"], "proven": "tests",
     "proof": "tests/test_checks_choke_1128.py (no real retry seen: no prepub_transcript row with tries above 1 on Nov 29)",
     "does": ["read a Reel's words again"], "on": True},
]


def recipes() -> list[dict]:
    out = []
    for r in RECIPES:
        r = dict(r)
        bad = sorted({w for d in r.get("does") or [] for w in FORBIDDEN if re.search(rf"\b{w}\w*\b", str(d), re.I)})
        if bad:
            r["enabled"], r["off_why"] = False, "off: a recipe may never " + " or ".join(bad)
        elif r.get("proven") != "real":
            r["enabled"], r["off_why"] = False, "off: not proven on a real run"
        elif not r.get("on"):
            r["enabled"], r["off_why"] = False, "off by the registry"
        else:
            r["enabled"], r["off_why"] = True, ""
        out.append(r)
    return out


def recipe_for(cause_id: str) -> dict | None:
    rs = [r for r in recipes() if cause_id in r.get("causes") or ()]
    return next((r for r in rs if r["enabled"]), rs[0] if rs else None)


def _call_recipe(r: dict):
    mod, fn = r["fn"].split(":")
    return getattr(importlib.import_module(mod), fn)(**(r.get("args") or {}))


# ------------------------------------------------------------------------------------------------------------- helpers
class Refused(ValueError):
    """The loop refuses: the reason is the message (plain words)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def P(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def _week(d: datetime) -> str:
    y, w, _ = d.astimezone(timezone.utc).isocalendar()
    return f"{y}-W{w:02d}"


def _load(p: Path, default: dict, aside: bool = True) -> dict:
    """The file, or the default when it is missing. A broken file is set aside (kept, never lost; not in a dry run) and the default
    is used."""
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return {**json.loads(json.dumps(default)), **d}
        raise ValueError("not an object")
    except FileNotFoundError:
        return json.loads(json.dumps(default))
    except (OSError, ValueError):
        with contextlib.suppress(OSError):
            if aside:
                Path(p).rename(Path(p).with_name(Path(p).name + ".bad-" + _now().strftime("%Y%m%d%H%M%S")))
        return json.loads(json.dumps(default))


def _save(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


@contextlib.contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK, "a+")
    try:
        import fcntl
        fcntl.flock(fh, fcntl.LOCK_EX)
    except (ImportError, OSError):
        pass
    try:
        yield
    finally:
        fh.close()


T0 = {"v": 1, "seq": 0, "tickets": {}, "by_key": {}, "seen": {}, "recipe_log": [], "last_sort": [], "at": None}
L0 = {"v": 1, "seq": 0, "fixes": [], "notices": []}


def _hours(a: datetime, b: datetime | None) -> float:
    return (a - b).total_seconds() / 3600 if b else 0.0


# ------------------------------------------------------------------------------------------------------------- parts
def part_of(c: dict) -> str:
    cid = str(c.get("id") or "")
    if cid.startswith("sim_"):
        sid = cid[4:]
        return SIM_PART.get(sid[:3]) or SIM_PART.get(sid[:1]) or "engineering loop"
    if cid.startswith("watch_timer_"):
        return TIMER_PART.get(cid[len("watch_timer_"):], "doctor")
    if cid == "watch_trace":
        stage = str((c.get("trace_stage") or ""))
        return {"source": "source supply", "card": "slot cards", "made": "job draft and render", "reviewed": "review queue",
                "checked": "pre-post checks"}.get(stage, "autopost and posting")
    if cid.startswith("watch_"):
        return WATCH_PART.get(cid[6:], "watchdog")
    if cid in CAUSE_PART:
        return CAUSE_PART[cid]
    if cid.startswith("parked:"):
        return BOT_PART.get(cid.split(":", 1)[1], "doctor")
    if cid.startswith("goal_"):
        return "doctor"
    return STATION_PART.get(str(c.get("station") or ""), "doctor")


def needs_owner(part: str, c: dict) -> bool:
    return PARTS.get(part, "none") in OWNER_AREAS or c.get("owner") in PEOPLE


def _row_for(c: dict, wd: dict | None) -> dict | None:
    cid = str(c.get("id") or "")
    if not cid.startswith("watch_") or not isinstance(wd, dict):
        return None
    return next((r for r in wd.get("stations") or [] if isinstance(r, dict) and f"watch_{r.get('key')}" == cid), None)


def _expand(causes: list[dict], wd: dict | None, now: datetime) -> list[dict]:
    """The watchdog sends ONE summary cause when more than 5 alarms fire; the loop needs each alarm (its own ticket)."""
    out = []
    for c in causes or []:
        if not isinstance(c, dict) or not c.get("id") or c.get("cleared") is True:   # a cleared cause (its re-check passed) is gone
            continue
        if c["id"] == "watch_summary" and isinstance(wd, dict) and wd.get("alarm_causes") \
                and _hours(now, P(wd.get("at"))) <= cfg("summary_fresh_h"):
            out += [a for a in wd["alarm_causes"] if isinstance(a, dict)]
        else:
            out.append(c)
    seen, uniq = set(), []
    for c in out:
        if c["id"] not in seen:
            seen.add(c["id"])
            uniq.append(c)
    return uniq


# ------------------------------------------------------------------------------------------------------------- the sort
def sort_cause(c: dict, row: dict | None, mem: dict, now: datetime, attempts: int = 0) -> dict:
    """retry | recipe | engineer, from evidence only. A person's wait is never an engineering fault (the doctor's ladder chases it)."""
    cid = str(c.get("id") or "")
    first = P((mem or {}).get("first_seen"))
    age = max(float(c.get("oldest_h") or 0), _hours(now, first))
    r = recipe_for(cid)
    if cid in INTEGRITY:
        return {"kind": "engineer", "why": "integrity: the machine's own records contradict each other", "age_h": round(age, 1)}
    if cid.startswith("sim_"):
        return {"kind": "engineer", "why": "a simulator fault scenario fails on the machine's real code", "age_h": round(age, 1)}
    if row and row.get("kind") == "station" and row.get("status") == "silent" and not row.get("last_at"):
        return {"kind": "engineer", "why": "never once succeeded: no output on record since the station exists", "age_h": round(age, 1)}
    if c.get("owner") in PEOPLE:
        return {"kind": "retry", "why": "waits on a person: the doctor's ladder chases them (not an engineering fault)",
                "waits_on_person": True, "age_h": round(age, 1)}
    if age >= cfg("persist_h"):
        return {"kind": "engineer", "why": f"still there after {round(age)} hours of the machine's own retries (limit {cfg('persist_h')} h, "
                                           f"{CONFIG['persist_h']['label']})", "age_h": round(age, 1)}
    if r and r["enabled"] and attempts >= cfg("max_attempts"):
        return {"kind": "engineer", "why": f"its recipe ({r['name']}) ran on {attempts} days and the cause did not clear",
                "age_h": round(age, 1)}
    if r and r["enabled"]:
        return {"kind": "recipe", "why": f"known cause with a safe automatic fix: {r['name']}", "recipe": r["name"], "age_h": round(age, 1)}
    return {"kind": "retry", "why": "the existing retry code handles it (timer re-run, the doctor's wake or card); recorded",
            "age_h": round(age, 1)}


def _evidence(c: dict, row: dict | None, extra: dict | None = None) -> dict:
    cid = str(c.get("id") or "")
    src = (row or {}).get("source") or (f"state/watchdog.json (its integrity check or trace: {cid})" if cid.startswith("watch_")
                                         else f"state/doctor.json cause {cid}")
    paths = sorted(set(re.findall(r"state/[\w./-]+\.(?:json|jsonl)", str(src))) | ({"state/watchdog.json"} if cid.startswith("watch_") else set()))
    return {"sentence": str(c.get("label") or "")[:400], "n": int(c.get("n") or 1), "oldest_h": c.get("oldest_h"),
            "refs": [str(x) for x in (c.get("refs") or [])][:12], "records": str(src)[:300], "paths": paths or ["state/doctor.json"],
            "sample": str(c.get("sample") or "")[:400], **(extra or {})}


def _title(c: dict, part: str) -> str:
    lab = re.split(r";", str(c.get("label") or c.get("id")))[0].strip()
    return f"{part}: {lab}"[:160]


# ------------------------------------------------------------------------------------------------------------- tickets
def _open_or_update(T: dict, c: dict, part: str, s: dict, row: dict | None, now: datetime, tried: list, extra=None) -> tuple:
    key = f"{c['id']}|{part}"
    tid = T["by_key"].get(key)
    t = T["tickets"].get(tid) if tid else None
    opened = False
    if not t:
        T["seq"] = int(T.get("seq") or 0) + 1
        tid = f"ENG-{T['seq']:03d}"
        since = now - timedelta(hours=float(c.get("oldest_h") or 0))
        t = {"id": tid, "key": key, "cause": c["id"], "title": _title(c, part), "part": part, "since": _iso(since),
             "opened_at": _iso(now), "status": "open", "needs_owner": needs_owner(part, c), "why_engineer": s["why"],
             "evidence": {}, "tried": [], "fixes": [], "history": [{"at": _iso(now), "status": "open", "by": "eng_loop"}]}
        T["tickets"][tid] = t
        T["by_key"][key] = tid
        opened = True
    elif t["status"] in ("closed", "rolled back"):
        t["history"].append({"at": _iso(now), "status": "open", "by": "eng_loop", "note": "the alarm came back"})
        t["status"], t["reopened"] = "open", int(t.get("reopened") or 0) + 1
    t["evidence"] = _evidence(c, row, extra)
    t["tried"] = tried
    t["last_seen"] = _iso(now)
    t.pop("quiet_since", None)
    t["needs_owner"] = t["needs_owner"] or needs_owner(part, c)
    return t, opened


def _close_quiet(T: dict, present: set, now: datetime, judged) -> list:
    closed = []
    for t in T["tickets"].values():
        if t["key"] in present or not judged(t):
            continue
        t.setdefault("quiet_since", _iso(now))
        if t["status"] != "installed on trial":
            continue
        inst = P(t.get("installed_at"))
        last = max([d for d in (inst, P(t.get("last_seen"))) if d], default=None)
        if inst and last and _hours(now, last) >= cfg("clear_window_h") and (not t["key"].startswith("sim_") or t.get("passed_after_install")):
            t["status"] = "closed"
            t["closed_at"] = _iso(now)
            t["history"].append({"at": _iso(now), "status": "closed", "by": "eng_loop",
                                 "note": f"the alarm stayed away {cfg('clear_window_h')} hours after the install"})
            closed.append(t["id"])
    return closed


def sync(causes: list, now: datetime | None = None, dry: bool = False, wd: dict | None = None, card=None) -> dict:
    """The doctor's hook. Sort every current cause; open / update / close tickets; run due call recipes; send owner cards once."""
    now = now or _now()
    if wd is None:
        wd = _load(WD_OUT, {}) if WD_OUT.exists() else {}
    with (contextlib.nullcontext() if dry else _locked()):
        T = _load(TICKETS, T0, aside=not dry)
        L = _load(LEDGER, L0, aside=not dry)
        res = {"at": _iso(now), "dry": dry, "sorted": [], "opened": [], "would_open": [], "closed": [], "calls": [], "sent": []}
        day = now.date().isoformat()
        present = set()
        for c in _expand(causes, wd, now):
            part = part_of(c)
            key = f"{c['id']}|{part}"
            present.add(key)
            mem = T["seen"].setdefault(key, {"first_seen": _iso(now - timedelta(hours=float(c.get("oldest_h") or 0))), "days": []})
            mem["last_seen"] = _iso(now)
            r = recipe_for(c["id"])
            if r and r["enabled"] and day not in mem["days"]:
                mem["days"] = (mem["days"] + [day])[-30:]
            attempts = len(mem["days"]) if r and r["enabled"] else 0
            row = _row_for(c, wd)
            s = sort_cause(c, row, mem, now, attempts)
            # a call recipe is tried whatever the kind (the ticket shows what was tried); never dry, at most its cap a day
            if r and r["enabled"] and r["mode"] == "call":
                runs_today = [x for x in T["recipe_log"] if x["recipe"] == r["name"] and str(x["at"])[:10] == day]
                if not dry and len(runs_today) < cfg("recipe_cap_day"):
                    try:
                        out = _call_recipe(r)
                        summ = {k: (len(v) if isinstance(v, list) else v) for k, v in (out or {}).items()} if isinstance(out, dict) else str(out)[:200]
                        ok = True
                    except Exception as exc:  # noqa: BLE001  a failing recipe is recorded, never a crash
                        summ, ok = f"{type(exc).__name__}: {str(exc)[:160]}", False
                    T["recipe_log"].append({"at": _iso(now), "recipe": r["name"], "key": key, "ran": ok, "result": summ, "cleared": None})
                    T["recipe_log"] = T["recipe_log"][-300:]
                    res["calls"].append(r["name"])
            tried = []
            if r:
                logs = [x for x in T["recipe_log"] if x.get("key") == key]
                tried.append({"recipe": r["name"], "on": r["enabled"], "mode": r["mode"], "days_with_cause": attempts,
                              "calls": len(logs), "last_call": logs[-1]["at"] if logs else None,
                              "cleared": logs[-1]["cleared"] if logs else None, "off_why": r["off_why"]})
            if c.get("level"):
                tried.append({"retry": f"the doctor's ladder, level {c.get('level')}"})
            entry = {"cause": c["id"], "part": part, "kind": s["kind"], "why": s["why"], "age_h": s.get("age_h"),
                     "needs_owner": needs_owner(part, c), "label": str(c.get("label") or "")[:160]}
            res["sorted"].append(entry)
            if s["kind"] == "engineer":
                t, opened = _open_or_update(T, c, part, s, row, now, tried)
                if opened:
                    res["opened"].append(t["id"])
                    res["would_open"].append({"id": t["id"], "title": t["title"], "part": part, "needs_owner": t["needs_owner"],
                                              "why": s["why"]})
        # call recipes: did the cause clear?
        for x in T["recipe_log"]:
            if x.get("cleared") is None:
                if x["key"] not in present and not x["key"].startswith("sim_"):
                    x["cleared"], x["checked_at"] = True, _iso(now)
                elif _hours(now, P(x["at"])) >= cfg("recipe_check_h"):
                    x["cleared"], x["checked_at"] = False, _iso(now)
        has_wd = bool(wd) and _hours(now, P(wd.get("at"))) <= cfg("summary_fresh_h")   # a stale watchdog result judges nothing
        res["closed"] = _close_quiet(T, present, now, lambda t: not t["key"].startswith("sim_")
                                     and (has_wd or not t["key"].startswith("watch_")))
        T["last_sort"] = res["sorted"]
        T["at"] = _iso(now)
        if card and not dry:
            for n in L["notices"]:
                if n.get("sent_at") or n.get("withdrawn"):   # ap1129 L1: a withdrawn notice is never sent
                    continue
                try:
                    rr = card("dev", n["title"], n["body"], n["key"])
                except Exception:  # noqa: BLE001  tried again next run
                    rr = False
                if rr is not False:
                    n["sent_at"] = _iso(now)
                    res["sent"].append(n["key"])
        if not dry:
            _save(TICKETS, T)
            if res["sent"]:
                _save(LEDGER, L)
    return res


def set_status(ticket_id: str, status: str, by: str, note: str = "", now: datetime | None = None) -> dict:
    """The fixer's moves. Closing is automatic only (the alarm away a full window after an install)."""
    now = now or _now()
    if status not in STATUSES:
        raise Refused(f"unknown status; use one of: {', '.join(s for s in STATUSES if s != 'closed')}")
    if status == "closed":
        raise Refused("a ticket closes by itself once the alarm stayed away a full window after an install")
    if not str(by or "").strip():
        raise Refused("say who moves the ticket (--by)")
    with _locked():
        T = _load(TICKETS, T0)
        t = T["tickets"].get(ticket_id)
        if not t:
            raise Refused(f"no ticket {ticket_id}")
        if status == "installed on trial":
            ok, why = can_install(now)
            if not ok:
                raise Refused(why)
            if t.get("needs_owner") and "owner" not in str(note).lower():
                raise Refused("this ticket needs the owner: an install needs his yes, written in --note (e.g. 'owner yes: ...')")
            t["installed_at"] = _iso(now)
            t.pop("passed_after_install", None)
        t["status"] = status
        t["history"].append({"at": _iso(now), "status": status, "by": by, "note": str(note)[:500]})
        _save(TICKETS, T)
    return t


def open_tickets(all_: bool = False) -> list[dict]:
    T = _load(TICKETS, T0) if TICKETS.exists() else json.loads(json.dumps(T0))
    ts = list(T["tickets"].values())
    return ts if all_ else [t for t in ts if t["status"] not in ("closed",)]


# ------------------------------------------------------------------------------------------------------------- the ledger
def _modules_has(part: str) -> bool:
    try:
        txt = MODULES_MD.read_text(encoding="utf-8")
    except OSError:
        return False
    return bool(re.search(r"^###\s+" + re.escape(part) + r"\b", txt, re.I | re.M))


def _exists(p: str) -> bool:
    q = Path(str(p).split(" ", 1)[0].split("::", 1)[0])
    return (q if q.is_absolute() else ROOT / q).exists()


def _notice(L: dict, kind: str, key: str, title: str, body: str, now: datetime, **extra) -> None:
    if any(n["key"] == key for n in L["notices"]):
        return
    L["notices"].append({"kind": kind, "key": key, "title": title[:150], "body": body[:3000], "at": _iso(now), "sent_at": None, **extra})


def _this_week(L: dict, now: datetime) -> list:
    """This week's engineer fixes (the weekly cap): seeded history and owner changes left out."""
    return [f for f in L["fixes"] if not f.get("seeded") and is_fault(f) and _week(P(f["at"]) or now) == _week(now)]


def record_fix(ticket_id, part, fault_class, what_changed, scenario_added, recipe_added, map_updated, proof_path, by,
               seeded: bool = False, now: datetime | None = None, at: str | None = None, sid: str | None = None) -> dict:
    """Append one fix to the ledger. Refused without a reproducing scenario (a simulator scenario or test that exists) and a map
    update (docs/MODULES.md, the part's entry): those two are mandatory; a recipe is optional."""
    now = now or _now()
    if fault_class not in FAULT_CLASSES and fault_class not in CHANGE_CLASSES:
        raise Refused("choose a fault class from the fixed list: " + ", ".join(FAULT_CLASSES)
                      + " (an owner decision or a rule change, not a fault: " + ", ".join(CHANGE_CLASSES) + ")")
    fault = fault_class not in CHANGE_CLASSES
    if part not in PARTS:
        raise Refused("unknown part; use a part named in docs/MODULES.md: " + ", ".join(PARTS))
    if not str(scenario_added or "").strip():
        raise Refused("refused: no scenario added (the simulator scenario or test that reproduces the fault is mandatory)")
    if not str(map_updated or "").strip() or "MODULES.md" not in str(map_updated):
        raise Refused("refused: no map update (name the docs/MODULES.md entry you updated; it is mandatory)")
    if not str(what_changed or "").strip() or not str(proof_path or "").strip() or not str(by or "").strip():
        raise Refused("refused: say what changed, where the proof is and who fixed it")
    if not seeded:
        if not _exists(scenario_added):
            raise Refused(f"refused: the scenario {scenario_added} does not exist")
        if not _modules_has(part):
            raise Refused(f"refused: docs/MODULES.md has no entry for '{part}'")
        if not _exists(proof_path):
            raise Refused(f"refused: the proof {proof_path} does not exist")
    with _locked():
        L = _load(LEDGER, L0)
        if sid and any(f.get("id") == sid for f in L["fixes"]):
            return next(f for f in L["fixes"] if f.get("id") == sid)
        when = P(at) if at else now
        L["seq"] = int(L.get("seq") or 0) + 1
        week_before = len(_this_week(L, when))
        e = {"id": sid or f"F-{L['seq']:03d}", "at": _iso(when), "ticket_id": ticket_id, "part": part, "fault_class": fault_class,
             "what_changed": str(what_changed)[:600], "scenario_added": str(scenario_added), "recipe_added": str(recipe_added or ""),
             "map_updated": str(map_updated), "proof_path": str(proof_path), "by": str(by), "seeded": bool(seeded)}
        if not fault:   # ap1129 L1: an owner decision / rule change: kept and counted per part, nothing else
            e["not_a_fault"] = True
            L["fixes"].append(e)
            _save(LEDGER, L)
            _change_row(e)
            if ticket_id and TICKETS.exists():
                T = _load(TICKETS, T0)
                t = T["tickets"].get(ticket_id)
                if t is not None:
                    t.setdefault("fixes", []).append(e["id"])
                    _save(TICKETS, T)
            return e
        prior_loop = [f for f in L["fixes"] if f["fault_class"] == fault_class and not f.get("seeded")]
        prior_any = [f for f in L["fixes"] if f["fault_class"] == fault_class]
        if prior_any:
            e["repeat_of"] = prior_any[-1]["id"]
        plain = FAULT_CLASSES[fault_class]
        if not seeded and prior_loop:
            e["loop"] = "loop failure: same class twice"
            _notice(L, "loop_failure", f"eng-loop-{fault_class}-{e['id']}",
                    f"The fix loop failed: the same kind of fault came back ({plain})",
                    f"A fault of the kind '{plain}' was fixed before by the loop and has come back, now in the part '{part}'. "
                    f"The earlier fix was meant to close this kind everywhere. The fixer has to search the whole machine for this kind "
                    f"again. Nothing changes unless you say so.", when)
        if not seeded:
            cut = when - timedelta(days=cfg("ledger_days"))
            n_part = 1 + sum(1 for f in L["fixes"] if f["part"] == part and is_fault(f) and (P(f["at"]) or when) >= cut)
            raised = any(n["kind"] == "rebuild" and n.get("part") == part and (P(n["at"]) or when) >= cut for n in L["notices"])
            if n_part >= cfg("rebuild_after") and not raised:
                _notice(L, "rebuild", f"eng-rebuild-{hashlib.sha1(part.encode()).hexdigest()[:8]}-{_week(when)}",
                        f"The {part} part has needed {n_part} fixes in {cfg('ledger_days')} days: rebuild it or keep patching?",
                        f"The {part} part needed {n_part} fixes in the last {cfg('ledger_days')} days. Patching it again may keep "
                        f"breaking. Choose: rebuild this part, or keep patching it. Default: keep as is (keep patching).", when, part=part)
            if week_cap_on() and week_before >= cfg("week_cap"):
                e["over_cap"] = True
            if week_cap_on() and week_before + 1 >= cfg("week_cap"):
                _notice(L, "week_cap", f"eng-weekcap-{_week(when)}",
                        f"This week's fix limit is reached ({cfg('week_cap')} fixes)",
                        f"The machine has had {week_before + 1} engineering fixes this week. Until Monday no new fix is installed; "
                        f"open tickets wait. Default: keep as is (wait for Monday). Say so if one must go in now.", when)
        L["fixes"].append(e)
        _save(LEDGER, L)
        _change_row(e)
        if ticket_id and TICKETS.exists():
            T = _load(TICKETS, T0)
            t = T["tickets"].get(ticket_id)
            if t is not None:
                t.setdefault("fixes", []).append(e["id"])
                _save(TICKETS, T)
    return e


def _change_row(e: dict) -> None:
    """AUDIT_ENG fixes3 #4 (Nov 30): every recorded fix also lands in the change log (change_log.add, the one writer; the change log next to this ledger).
    A failure is kept on the fix itself (change_log_error), never silent; the fix stays recorded."""
    try:
        import change_log as CL
        r = CL.fix_row(e, LEDGER.parent / "change_log.json")
        if not r.get("ok"):
            raise ValueError(r.get("error"))
    except Exception as exc:  # noqa: BLE001  said on the ledger entry
        e["change_log_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        L = _load(LEDGER, L0)
        for f in L.get("fixes") or []:
            if f.get("id") == e.get("id"):
                f["change_log_error"] = e["change_log_error"]
        _save(LEDGER, L)


def stats(now: datetime | None = None) -> dict:
    now = now or _now()
    L = _load(LEDGER, L0) if LEDGER.exists() else json.loads(json.dumps(L0))
    cut = now - timedelta(days=cfg("ledger_days"))
    fx = L["fixes"]
    per_part = Counter(f["part"] for f in fx if (P(f["at"]) or now) >= cut)   # the map: every change per part, owner changes too
    fault_part = Counter(f["part"] for f in fx if is_fault(f) and (P(f["at"]) or now) >= cut)
    owner_part = Counter(f["part"] for f in fx if not is_fault(f) and (P(f["at"]) or now) >= cut)
    per_week = Counter(_week(P(f["at"]) or now) for f in fx if is_fault(f))
    by_class = defaultdict(list)
    for f in fx:
        if is_fault(f):
            by_class[f["fault_class"]].append(f["id"])
    return {"per_part_30d": dict(per_part.most_common()), "fault_fixes_per_part_30d": dict(fault_part.most_common()),
            "owner_changes_per_part_30d": dict(owner_part.most_common()), "per_week": dict(sorted(per_week.items())),
            "repeats": {k: v for k, v in by_class.items() if len(v) > 1},
            "loop_failures": [f["id"] for f in fx if f.get("loop") and is_fault(f)], "this_week": len(_this_week(L, now)),
            "week_cap": cfg("week_cap"), "parts_at_rebuild": sorted(p for p, n in fault_part.items() if n >= cfg("rebuild_after")),
            "fixes": len(fx), "seeded": sum(1 for f in fx if f.get("seeded")), "owner_changes": sum(1 for f in fx if not is_fault(f))}


def can_install(now: datetime | None = None) -> tuple[bool, str]:
    now = now or _now()
    L = _load(LEDGER, L0) if LEDGER.exists() else json.loads(json.dumps(L0))
    n = len(_this_week(L, now))
    if not week_cap_on():
        return True, f"the weekly limit is switched off by the owner ({n} engineer fixes this week)"
    if n >= cfg("week_cap"):
        return False, f"the weekly cap of {cfg('week_cap')} engineer fixes is reached ({n} this week): no new install until Monday"
    return True, f"{n} of {cfg('week_cap')} engineer fixes this week"


# ------------------------------------------------------------------------------------------------------------- seeded history
# The real fixes of Nov 27-29 (tests named are in the repo; proof folders on the server). at = the day of the fix (hour approximate).
_S = [
    ("S-H1", "2026-11-28T15:00:00Z", "hand-off and rescue", "shared_key", "one shared 1080p upscale file name gave seven Reels another "
     "Reel's video; names now unique, swapped Reels put back", "tests/test_upscale_name_clash_1128H.py", "/root/ap1128/H/swap_green.txt"),
    ("S-H2", "2026-11-28T15:00:00Z", "hand-off and rescue", "wrong_link", "the hand-off attached the bridge job page, not the video; "
     "the rescue now attaches the job's real video", "tests/test_handoff_jobpage_repair_1128H.py", "/root/ap1128/H/jobpage_green.txt"),
    ("S-H3", "2026-11-28T15:00:00Z", "phone readings ingest", "missing_input", "the Insights reader takes US share and profile visits "
     "from the phone where Zernio gives none", "tests/test_insights_phone_1128.py", "/root/ap1128/H/insights_phone_green.txt"),
    ("S-H4", "2026-11-28T15:00:00Z", "phone readings ingest", "missing_input", "per-account per-day profile visits and US share stored "
     "from the phone reader", "tests/test_phone_metrics_1128.py", "/root/ap1128/H/phone_metrics_green.txt"),
    ("S-O1", "2026-11-28T14:00:00Z", "hand-off and rescue", "wrong_link", "the factory attach refuses a job page or any non-video link",
     "tests/test_factory_attach_media_1128.py", "/root/ap1128/O/attach_green.txt"),
    ("S-O2", "2026-11-28T14:00:00Z", "hand-off and rescue", "wrong_link", "the bridge's auto-attach put the old 720p file back over "
     "the upscaled one; the media cleaner now catches the revert", "tests/test_media_autoclean_revert_1128.py",
     "/root/ap1128/O/autoclean_green.txt"),
    ("S-O3", "2026-11-28T14:00:00Z", "pre-post checks", "wait_no_clock", "an Analyst post-gate ask closed with the check unmet is asked "
     "once more, then goes to a person", "tests/test_wake_analyst_reask_1128.py", "/root/ap1128/O/reask_green.txt"),
    ("S-Q1", "2026-11-28T16:00:00Z", "hand-off and rescue", "wrong_link", "the hand-off rescue attaches only a video file (one check "
     "shared with the factory attach)", "tests/test_handoff_video_link_1128.py", "/root/ap1128/Q/"),
    ("S-Q2", "2026-11-28T16:00:00Z", "autopost and posting", "wait_no_clock", "a waiting Reel's clock starts from the real evidence, "
     "not the first run that saw it", "tests/test_hold_since_1128.py", "/root/ap1128/Q/t1_green.txt"),
    ("S-Q3", "2026-11-28T16:00:00Z", "autopilot scope", "gate_disagree", "the shadow 'ready' check counted asks and previews as "
     "decisions", "tests/test_shadow_ready_decided_1128.py", "/root/ap1128/Q/"),
    ("S-B1", "2026-11-28T13:00:00Z", "hand-off and rescue", "gate_disagree", "the factory attach route kept its own copy of the video "
     "rule; it now asks the one shared check", "tests/test_factory_attach_one_rule_1128.py",
     "/root/ap1128/B1/attach_green_test_factory_attach_one_rule_1128.txt"),
    ("S-RV", "2026-11-28T09:00:00Z", "slot cards", "shared_key", "30 cards kept the placeholder Reel id NEW-RV1, so 8 Reels shared one "
     "name; renamed and new cards get their own", "tests/test_rv_rename_1128.py", "state/rv_rename.json (log; no proof folder kept)"),
    ("S-M1", "2026-11-28T12:00:00Z", "pre-post checks", "wait_no_clock", "every waiting Reel carries one named reason and an age; a "
     "'not checked' transcript is re-tried hourly then daily", "tests/test_checks_choke_1128.py",
     "/root/ap1128/M/test_checks_choke_1128_green.txt"),
    ("S-A4", "2026-11-28T12:00:00Z", "pre-post checks", "missing_input", "the Analyst's wake carried a generic Reel id; it now carries "
     "the real card, Reel and file", "tests/test_checks_a4_1128.py", "/root/ap1128/A4/all_green.txt"),
    ("S-D1", "2026-11-28T11:00:00Z", "autopost and posting", "wait_no_clock", "post-check holds and 'no free slot' carried no age",
     "tests/test_hold_age_1128.py", "/root/ap1128/D/task04_doctor_green.txt"),
    ("S-D2", "2026-11-28T11:00:00Z", "job draft and render", "switch_not_enforced", "Higgsfield credits now sit inside a daily and "
     "monthly budget next to the dollar caps", "tests/test_spend_credits_1128.py", "/root/ap1128/D/task04_credits_green.txt"),
    ("S-D3", "2026-11-28T11:00:00Z", "pickers", "silent_stop", "the nightly market run's failed steps raised nothing",
     "tests/test_nightly_alarm_1128.py", "/root/ap1128/D/task05_nightly_green.txt"),
    ("S-T3", "2026-11-28T10:00:00Z", "pre-post checks", "switch_not_enforced", "three bypasses in the post gate closed (approval words "
     "must name a person)", "tests/test_post_gate_1128.py", "tests/test_post_gate_1128.py (suite runs in /root/ap1128/K/suites_live.txt)"),
    ("S-T1", "2026-11-28T10:00:00Z", "autoloop judges", "switch_not_enforced", "no account replace while the US share cannot be measured",
     "tests/test_autoloop_usguard_1128.py", "tests/test_autoloop_usguard_1128.py (no proof folder found)"),
    ("S-I4", "2026-11-28T13:00:00Z", "pre-post checks", "wait_no_clock", "a wake item stuck acked for 6 hours goes back once, then "
     "fails with its cause", "tests/test_wake_ack_timeout_1128.py", "/root/ap1128/I/4.4_green.txt"),
    ("S-I3", "2026-11-28T13:00:00Z", "job draft and render", "missing_input", "the server drafts the complete bridge job (task id, "
     "source, attachments, budget); the Producer no longer copies fields", "tests/test_job_draft_1128.py", "/root/ap1128/I/4.3_green.txt"),
    ("S-J5", "2026-11-28T13:00:00Z", "Stacked money", "gate_disagree", "two money records (old click model and Stacked signups) were "
     "both read as the truth; one truth now", "tests/test_money_one_truth_1128.py", "/root/ap1128/J/task15_green.txt"),
    ("S-C1", "2026-11-28T13:30:00Z", "slot cards", "missing_input", "16 of 17 open Reel slots had no card or source pack before they "
     "were offered", "tests/test_slot_ready_ap1128.py", "/root/ap1128/C2/c1_green.txt"),
    ("S-P1", "2026-11-28T14:00:00Z", "creator feed", "outside_changed", "Apify charges per event; the tracker counted results times one "
     "price", "tests/test_apify_charge_ap1128.py", "/root/ap1128/P/t1_charge_green.txt"),
    ("S-N1", "2026-11-28T14:00:00Z", "creator feed", "outside_changed", "the profile reader returns no related-profiles field; the finder "
     "now says so instead of looking like it works", "tests/test_apify_related_ap1128.py", "/root/ap1128/N/related_green.txt"),
    ("S-C2", "2026-11-28T18:00:00Z", "carousel plan, flow and post", "gate_disagree", "carousel jobs never get the Reel-only final check, "
     "so no carousel was ever shown to Elle or posted", "tests/test_carousel_path_1129.py", "/root/ap1129/C2/c2_green.txt"),
    ("S-W1", "2026-11-28T18:00:00Z", "watchdog", "silent_stop", "carousels, phone readings and Reels with another Reel's video went "
     "silent with nobody told; the watchdog now alarms", "tests/test_watchdog_1129.py", "/root/ap1129/W/watchdog_green.txt"),
    ("S-K1", "2026-11-27T16:00:00Z", "slot cards", "missing_input", "copy cards lacked the task id the batch item had, so the Producer "
     "parked every job", "tests/test_mk1127_task_id.py", "/root/mk1127/"),
    ("S-K2", "2026-11-27T16:00:00Z", "pre-post checks", "wait_no_clock", "batch items acked but never made held the day's room",
     "tests/test_mk1127_never_made.py", "/root/mk1127/"),
    ("S-K3", "2026-11-27T16:00:00Z", "job draft and render", "wait_no_clock", "bridge jobs blocked with no expiry (oldest 3 weeks)",
     "tests/test_mk1127_blocked_archive.py", "/root/mk1127/"),
    ("S-R1", "2026-11-27T17:00:00Z", "hand-off and rescue", "missing_input", "hand-offs stuck pending: cards saved with variants that "
     "have no id", "tests/test_handoff_rescue_pending_1127.py", "tests/test_handoff_rescue_pending_1127.py (no proof folder kept)"),
    ("S-R2", "2026-11-27T17:00:00Z", "autopost and posting", "outside_changed", "Instagram answers the caption fetch with an error; the "
     "post text falls back to the source's spoken words", "tests/test_autopost_caption_fallback_1127.py",
     "tests/test_autopost_caption_fallback_1127.py (no proof folder kept)"),
    ("S-R3", "2026-11-27T17:00:00Z", "pre-post checks", "gate_disagree", "a bot's 'blocked' answer was recorded as done (the ack judged "
     "instead of the record)", "tests/test_watchtower_1127.py", "tests/test_watchtower_1127.py (no proof folder kept)"),
]
SEED = [{"id": a, "at": b, "part": c, "fault_class": d, "what_changed": e, "scenario_added": f, "proof_path": g} for a, b, c, d, e, f, g in _S]


def seed_history(now: datetime | None = None) -> int:
    """Tonight's and Nov 27's real fixes as history (seeded=True), so the counts start from real data. Safe to run twice."""
    L = _load(LEDGER, L0) if LEDGER.exists() else json.loads(json.dumps(L0))
    have = {f.get("id") for f in L["fixes"]}
    n = 0
    for s in sorted(SEED, key=lambda s: s["at"]):
        if s["id"] in have:
            continue
        record_fix(None, s["part"], s["fault_class"], s["what_changed"], s["scenario_added"], "", "docs/MODULES.md (seeded history)",
                   s["proof_path"], "seeded from the builders' proof folders (ap1129 ENG)", seeded=True, now=now, at=s["at"], sid=s["id"])
        n += 1
    return n


# ------------------------------------------------------------------------------------------------------------- the self-attack
def selfattack_run(out, group: str = "I", seed: int | None = None, runner=subprocess.run, timeout_s: int = 5000) -> int:
    """Run the simulator's fault scenarios with a fresh random seed (niced). Writes <out>/seed.txt; the simulator writes
    <out>/results.json. Exit code = the simulator's (non-zero = a scenario failed or it did not run)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ("results.json", "results.txt", "exit.txt"):
        with contextlib.suppress(OSError):
            (out / f).unlink()
    seed = seed if seed is not None else random.SystemRandom().randrange(1, 10 ** 9)
    (out / "seed.txt").write_text(f"{seed}\n", encoding="utf-8")
    cmd = ["nice", "-n", "19", sys.executable, str(SIM), "--group", group, "--seed", str(seed), "--out", str(out)]
    try:
        rc = runner(cmd, cwd=str(ROOT), timeout=timeout_s, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        (out / "error.txt").write_text(f"{type(exc).__name__}: {str(exc)[:300]}\n", encoding="utf-8")
        rc = 99
    (out / "exit.txt").write_text(f"{rc}\n", encoding="utf-8")
    return rc


def selfattack_file(path, seed=None, now: datetime | None = None, exit_code=None, dry: bool = False) -> dict:
    """Open a ticket for every failing scenario in a simulator result (a dir holding results.json, or the file). A missing result
    with a failed exit is one ticket on the loop itself. A passing scenario after an install counts toward closing its ticket."""
    now = now or _now()
    p = Path(path)
    d = p if p.is_dir() or not p.suffix else p.parent
    f = p if p.suffix == ".json" else p / "results.json"
    if seed is None:
        with contextlib.suppress(OSError, ValueError):
            seed = int((d / "seed.txt").read_text().strip())
    if exit_code is None:
        with contextlib.suppress(OSError, ValueError):
            exit_code = int((d / "exit.txt").read_text().strip())
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        results = [r for r in data.get("results") or [] if isinstance(r, dict) and r.get("id")]
    except (OSError, ValueError):
        results = None
    with (contextlib.nullcontext() if dry else _locked()):
        T = _load(TICKETS, T0)
        res = {"at": _iso(now), "seed": seed, "opened": [], "failing": [], "passing": 0}
        if results is None:
            c = {"id": "sim_run", "owner": "code", "station": "sim", "n": 1, "oldest_h": 0,
                 "label": "the nightly self-attack did not produce a result (the simulator did not run or died)",
                 "refs": [str(f)], "sample": f"exit code {exit_code}"}
            s = {"kind": "engineer", "why": "the self-attack could not run the simulator"}
            t, opened = _open_or_update(T, c, "engineering loop", s, None, now, [], {"seed": seed, "result_file": str(f)})
            res["opened"] += [t["id"]] if opened else []
        else:
            for r in results:
                c = {"id": f"sim_{r['id']}", "owner": "code", "station": "sim", "n": 1, "oldest_h": 0,
                     "label": f"simulator scenario fails: {r['id']}", "refs": [r["id"]], "sample": str(r.get("reason") or "")[:400]}
                part = part_of(c)
                key = f"{c['id']}|{part}"
                if r.get("status") == "PASS":
                    res["passing"] += 1
                    tid = T["by_key"].get(key)
                    t = T["tickets"].get(tid) if tid else None
                    if t and t.get("installed_at"):
                        t["passed_after_install"] = _iso(now)
                    continue
                res["failing"].append(r["id"])
                s = {"kind": "engineer", "why": "a simulator fault scenario fails on the machine's real code"}
                t, opened = _open_or_update(T, c, part, s, None, now, [], {"seed": seed, "result_file": str(f),
                                                                           "rerun": f".venv/bin/python tests/sim/run_all.py --scenario {r['id']} --seed {seed}"})
                res["opened"] += [t["id"]] if opened else []
            ran = {f"sim_{r['id']}|{part_of({'id': 'sim_' + r['id']})}" for r in results}
            present = {f"sim_{r['id']}|{part_of({'id': 'sim_' + r['id']})}" for r in results if r.get("status") != "PASS"}
            res["closed"] = _close_quiet(T, present, now, lambda t: t["key"] in ran)
        if not dry:
            _save(TICKETS, T)
    return res


# ------------------------------------------------------------------------------------------------------------- read-only live sort
def live_sort() -> dict:
    """What would open today, from live data, writing nothing: a fresh dry watchdog compute (its ungrouped alarms) plus the doctor's
    stored causes that are not the watchdog's."""
    import watchdog as WD
    now = _now()
    w = WD.run(now, dry=True)
    try:
        doc = json.loads((ROOT / "state" / "doctor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    causes = [c for c in doc.get("causes") or [] if isinstance(c, dict) and not str(c.get("id", "")).startswith("watch_")]
    causes += list(w.get("alarm_causes") or w.get("causes") or [])
    return sync(causes, now=now, dry=True, wd=w)


def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eng_loop")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("list")
    a.add_argument("--all", action="store_true")
    a = sub.add_parser("show")
    a.add_argument("id")
    a = sub.add_parser("status")
    a.add_argument("id")
    a.add_argument("status")
    a.add_argument("--by", required=True)
    a.add_argument("--note", default="")
    a = sub.add_parser("record")
    for k in ("ticket", "part", "fault_class", "what_changed", "scenario", "map", "proof", "by"):
        a.add_argument("--" + k.replace("_", "-"), required=True)
    a.add_argument("--recipe", default="")
    sub.add_parser("stats")
    sub.add_parser("can-install")
    sub.add_parser("classes")
    sub.add_parser("recipes")
    sub.add_parser("sort")
    sub.add_parser("seed")
    a = sub.add_parser("selfattack-run")
    a.add_argument("--out", required=True)
    a.add_argument("--group", default="I")
    a = sub.add_parser("selfattack-file")
    a.add_argument("path")
    a.add_argument("--dry", action="store_true")
    x = ap.parse_args(argv)
    pr = lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str))  # noqa: E731
    try:
        if x.cmd == "list":
            for t in sorted(open_tickets(x.all), key=lambda t: t["id"]):
                print(f"{t['id']}  {t['status']:<18} {'OWNER ' if t['needs_owner'] else '      '}{t['part']:<28} {t['title'][:90]}")
        elif x.cmd == "show":
            pr(next((t for t in open_tickets(True) if t["id"] == x.id), {"error": f"no ticket {x.id}"}))
        elif x.cmd == "status":
            pr(set_status(x.id, x.status, x.by, x.note))
        elif x.cmd == "record":
            pr(record_fix(x.ticket, x.part, x.fault_class, x.what_changed, x.scenario, x.recipe, x.map, x.proof, x.by))
        elif x.cmd == "stats":
            pr(stats())
        elif x.cmd == "can-install":
            ok, why = can_install()
            print(("yes: " if ok else "no: ") + why)
            return 0 if ok else 3
        elif x.cmd == "classes":
            pr({**FAULT_CLASSES, **CHANGE_CLASSES})
        elif x.cmd == "recipes":
            pr([{k: r[k] for k in ("name", "fn", "mode", "causes", "proven", "enabled", "off_why", "proof")} for r in recipes()])
        elif x.cmd == "sort":
            r = live_sort()
            for s in r["sorted"]:
                print(f"{s['kind']:<9} {'OWNER ' if s['needs_owner'] else '      '}{s['part']:<28} {s['cause']:<26} {s['why'][:80]}")
            print("\nwould open:")
            for t in r["would_open"]:
                print(f"  {t['id']} {'(needs owner) ' if t['needs_owner'] else ''}{t['title']}")
        elif x.cmd == "seed":
            print("seeded:", seed_history())
            pr(stats())
        elif x.cmd == "selfattack-run":
            return selfattack_run(x.out, x.group)
        elif x.cmd == "selfattack-file":
            pr(selfattack_file(x.path, dry=x.dry))
        else:
            ap.print_help()
    except Refused as exc:
        print("refused:", exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
