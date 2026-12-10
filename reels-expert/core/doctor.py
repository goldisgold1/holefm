"""Station doctor (doctor-1118; Vincent 2026-11-18 grill, 2 rounds: "Yes ok go implement all").

Charlie's Loom Doctor in code: every parked item (> STUCK_H) gets ONE cause, an owner and a re-check; items with the same cause are ONE
line; a cleared cause releases its parked work by itself (one wake to the bot that holds it); humans see only their own causes, once
(the text id changes only when the cause grows, so "Got it" mutes it); code causes open one Fix-with-Claude dev card; R-NORESULT is
enforced through the COS (a test short of Reels gets its production cause instead of a close).
Reads (only): state/stuck_watch.json (bot asks + notes), the bridge queue (blocked jobs + their details), state/autopost.json (posting
waits), state/tests_board_cache.json (test lanes), state/higgsfield_ledger_mirror.jsonl + core/higgsfield_step.py (re-check probes).
Writes: state/doctor.json, state/doctor_sent.json (once-a-day keys), one-off wakes (sensors_watch.oneoff), cards.
Spec: hole-fm-handover/docs/superpowers/specs/2026-11-18-station-doctor-design.md · Run: python -m core.doctor [--dry]"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("DOCTOR_STATE_DIR") or ROOT / "state")
LIVE = ROOT / "state"
OUT = STATE / "doctor.json"
SENT = STATE / "doctor_sent.json"
SEEN = STATE / "doctor_seen.json"   # ladder-1119: first time each cause was seen (key = id|model)
QUEUE_URI = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
ICT = timezone(timedelta(hours=7))
STUCK_H = 2           # Vincent: stuck = parked for more than 2 h
NORESULT_H = 12       # R-NORESULT

# Ordered per station (upstream first, Loom Doctor). owner: a bot id, "Vincent", "Elle", "code" or "chief". recheck: a probe name.
CAUSES = [
    # lights2-1201: "top-up" left this regex: a note naming the Zernio payment pause and a Gemini top-up was filed here (Higgsfield)
    # and cleared by a Higgsfield render. Payments of other services go to paid_service below, which clears only on a good read.
    # lights2-1202 C-LH18: the re-check reads a render attached in 24 h (renamed from the misleading credits_ok); never a balance
    {"id": "credits_floor", "station": "made", "owner": "producer", "recheck": "render_attached_24h",
     "rx": r"balance\s+[\d.]+\s+credits|below the \d+ video-render floor|credit_floor|insufficient (credit|balance)|credit .{0,40}under floor",
     "label": "Higgsfield credits read below the render floor", "fix": "check the balance; if renders attach, run the parked work"},
    {"id": "paid_service", "station": "plan", "owner": "Vincent", "recheck": "paid_ok",
     "rx": r"\b402\b|payment required|account paused|paused for payment|prepa(?:id|yment) credits?|out of credit|top.?up|"
           r"\bZernio pay\b|\bpay (?:Zernio|Gemini|Apify|WaveSpeed|OpenRouter)\b",
     "label": "a paid outside service is paused or out of credit", "fix": "pay or top up the service; this clears after its next good read"},
    # (paid_ok: cleared only when the outside-services check, every 15 min, reads no paid service down for payment: paid_ok() below)
    {"id": "grok_unclaimed", "station": "made", "owner": "code", "recheck": None,
     "rx": r"Not claimed by the Grok Producer|grok producer after",
     "label": "jobs still offered to the retired Grok Producer (R-NO-GROK)", "fix": "route these jobs to the HoleBot Producer / Claude worker"},
    {"id": "render_cap", "station": "made", "owner": "Vincent", "recheck": None,
     "rx": r"render cap",
     "label": "Reels held at the render cap", "fix": "answer the render-cap card (raise or keep)"},
    {"id": "review_sendback", "station": "made", "owner": "producer", "recheck": None,
     "rx": r"held: COO review sent it back to the Producer",
     "label": "Reels sent back to Producer for redo",
     "fix": "remake the Reel per state/review_redos.md"},
    {"id": "inspector_unsure", "station": "review", "owner": "Elle", "recheck": None,
     "rx": r"Reel Inspector UNSURE",
     "label": "Reel Inspector unsure — awaits Elle/Vincent in Review",
     "fix": "review the Reel in HoleBot Review (Approve, Fix, or Reject)"},
    {"id": "inspector_awaiting", "station": "review", "owner": "reviewer", "recheck": None,
     "rx": r"Awaiting Reel Inspector verdict|Reel Inspector could not be read",
     "label": "Reels waiting on Reel Inspector verdict",
     "fix": "run or wait for the Reviewer wake to inspect the Reel"},
    {"id": "inspector_fail", "station": "review", "owner": "producer", "recheck": None,
     "rx": r"Reel Inspector (?:FAIL|FIX)\b",
     "label": "Reel Inspector failed — awaits redo or Review decision",
     "fix": "remake per the Inspector lines or decide in HoleBot Review"},
    {"id": "worker_slots", "station": "made", "owner": "producer", "recheck": None,
     "rx": r"Reel Worker slots are busy|Reel Workers .* running \(max",
     "label": "both Reel Worker slots busy", "fix": "keep going; if this lasts, add a worker"},
    {"id": "caption_gate", "station": "made", "owner": "code", "recheck": "caption_gate_off",
     # launch1202 C-MK01: a caption-clean step that timed out sets the row to awaiting_source; it was filed as a missing pack
     "rx": r"burned-in captions|still readable after inpaint|caption recheck|caption-mask|no caption-clean source clip"
           r"|caption-inpaint\b.{0,400}?timed out",
     "label": "caption gate parks the Reel", "fix": "gate fixed (capqa-1118): redo the Reel with a fresh id, reuse the paid first frame",
     "recheck_note": "source check: the re-check reads the code file, not a real Reel"},
    {"id": "source_pack", "station": "made", "owner": "code", "recheck": "source_pack_ok",
     "rx": r"source pack .*not built|pack for \S+ not built|awaiting_source|waiting for the server source pack",
     "label": "source pack not built for the source Reel", "fix": "check reels-source-pack timer and the source video"},
    # watchtower-1127: the two causes behind most "parked by the producer" notes (64 parked Nov 27)
    {"id": "no_task_id", "station": "made", "owner": "strategist", "recheck": None,
     "rx": r"HoleOS task[ _]?id|\b(no|needs?|lack\w*|without|missing|carry none)\b[^.;]{0,40}\btask[ _]?ids?\b|\btask[ _]?ids?\b[^.;]{0,20}\b(missing|none)\b",
     "label": "cards have no task to file the job under, so no job can start",
     "fix": "Strategist gives each card its task, then the Producer starts the job"},
    {"id": "rv_attach", "station": "made", "owner": "code", "recheck": None,
     "rx": r"\bRV\s?ids?\b|does not belong to (this|the) EC|\b(need\w*|without|missing|no)\b[^.;]{0,30}\b(RV|variant)\b|unattached|nothing attached|\bneed\w*\b[^.;]{0,30}\battach\b",
     "label": "finished Reels can't be attached to their card (version number missing or the wrong card)",
     "fix": "fix the attach step so each finished video lands on its own card"},
    {"id": "source_video_record", "station": "posted", "owner": "chief", "recheck": None, "display": True,
     "rx": r"R-SOURCE-VIDEO: no record",
     "label": "old Reel has no record that its job sent the source video", "fix": "close the old Stage A rows or confirm the source video"},
    {"id": "source_caption", "station": "posted", "owner": "code", "recheck": None,
     "rx": r"source caption not readable",
     "label": "the source Reel's caption could not be read for the post text", "fix": "re-fetch the caption"},
    {"id": "garbled_captions", "station": "review", "owner": "Elle", "recheck": None,
     "rx": r"^garbled|copied captions that do not match",
     "label": "render copied captions that don't match her words", "fix": "Review: Fix or Reject"},
    {"id": "review_reject", "station": "review", "owner": "producer", "recheck": None,
     "rx": r"rejected in Review",
     "label": "Reel rejected in Review", "fix": "remake from the reject reason"},
    {"id": "post_gate_read", "station": "posted", "owner": "analyst", "recheck": None,
     "rx": r"no approved final QA|readable link to the final|transcript-ok|No read saved",
     "label": "Analyst post-gate read missing", "fix": "read the final file and save the pre-publish read"},
    {"id": "account_setup_elle", "station": "posted", "owner": "Elle", "recheck": None,
     "rx": r"connect IG\d+.{0,40}Zernio|Waiting on Elle",
     "label": "account setup waiting on Elle (connect to Zernio)", "fix": "connect the account to Zernio"},
    {"id": "sources_short", "station": "sources", "owner": "strategist", "recheck": None,
     "rx": r"fresh sources|not yet added to the cluster",
     "label": "clusters short of fresh sources", "fix": "review and add the scraped sources"},
    # lights2-1202 E22 (decision A61): a wake cap spends nothing, so it is the COS's (money caps stay Vincent's)
    {"id": "wake_cap", "station": "plan", "owner": "chief", "recheck": None,
     "rx": r"^wake cap hit:",
     "label": "bots hit their daily wake cap (wakes wait for midnight ICT)",
     "fix": "the COS raises the wake cap or keeps it (caps that spend nothing are the COS's)"},
    {"id": "wake_unsent", "station": "plan", "owner": "code", "recheck": None,
     "rx": r"^waiting to be sent$",
     "label": "bot wakes never sent (route or cap)", "fix": "check the wake route and caps for these bots"},
    {"id": "pixel_read", "station": "pvr", "owner": "Elle", "recheck": None,
     "rx": r"pixel|wireless debugging|Who viewed your reel|US-share read|profile visits not (read|measured)",
     "label": "Pixel reads not back (US share / profile visits)", "fix": "phone online, or send Rosie the screenshots"},
]
BOT_STATION = {"producer": "made", "publisher": "posted", "strategist": "sources", "analyst": "review", "chief": "plan", "rosie": "pvr"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


def classify(text: str) -> dict | None:
    for c in CAUSES:
        if re.search(c["rx"], str(text or ""), re.I):
            return {k: v for k, v in c.items() if k != "rx"}
    return None


def group(items: list[dict], now: datetime | None = None) -> list[dict]:
    """Stuck items (> STUCK_H) -> one cause per (cause, model), ordered by station then size."""
    out: dict[tuple, dict] = {}
    for it in items or []:
        age = float(it.get("age_h") or 0)
        if age < STUCK_H:
            continue
        model = it.get("model") or "M1"
        if it.get("source") == "test_overdue":
            short = int(it.get("posted") or 0) < int(it.get("needed") or 0)
            if not short and age < NORESULT_H:
                continue
            c = ({"id": "test_starved", "station": "made", "owner": "producer", "recheck": None,
                  "label": "test is short of Reels past its read", "fix": "make the missing Reels first (R-NORESULT exception)"} if short else
                 {"id": "no_result", "station": "tests", "owner": "chief", "recheck": None,
                  "label": "no numbers 12 h after the read was due (R-NORESULT)", "fix": "close as NO RESULT; the next cluster card follows"})
        else:
            c = classify(it.get("text"))
            if not c:
                bot = str(it.get("bot") or "unknown")
                c = {"id": f"parked:{bot}", "station": BOT_STATION.get(bot, "plan"), "owner": bot, "recheck": None,
                     "label": f"parked by the {bot}", "fix": "read its note and continue"}
        k = (c["id"], model)
        cur = out.setdefault(k, {**c, "model": model, "n": 0, "oldest_h": 0, "refs": [], "sample": str(it.get("text") or "")[:300],
                                 "holders": []})
        cur["n"] += 1
        cur["oldest_h"] = max(cur["oldest_h"], int(round(age)))
        if it.get("ref") and len(cur["refs"]) < 20:
            cur["refs"].append(str(it["ref"]))
        if it.get("bot") and it["bot"] not in cur["holders"]:
            cur["holders"].append(it["bot"])
    order = {s: i for i, s in enumerate(("sources", "made", "review", "posted", "views", "pvr", "tests", "plan"))}
    return sorted(out.values(), key=lambda c: (order.get(c["station"], 9), -c["n"]))


# ---------------------------------------------------------------- ladder-1119 (Vincent Nov 19 "yes")
LAMP = {"pixel_reads": ("pvr", "Elle", "turn the Pixel read routine back on (phone Wireless debugging + the PC push)"),
        "provider_blocks": ("made", "producer", "check the generator credits / block and resume"),
        "labels_health": ("sources", "code", "the Reel descriptions are failing"),
        "views": ("views", "strategist", "views are below the bar: next cluster / first frames")}


def lamp_causes(lamps) -> list[dict]:
    """Every RED cockpit lamp is a cause with an owner (no red light without an owner)."""
    out = []
    for l in lamps or []:
        if not isinstance(l, dict) or l.get("status") != "red":
            continue
        st, owner, fix = LAMP.get(l.get("key"), ("plan", "chief", "look at the lamp and hand it on"))
        out.append({"id": f"lamp_{l.get('key')}", "station": st, "owner": owner, "recheck": None, "model": "M1", "n": 1, "oldest_h": 0,
                    "label": f"{l.get('name') or l.get('key')}: {str(l.get('face') or '')[:120]}", "fix": fix, "refs": [], "sample": "", "holders": []})
    return out


# A loop with no fresh data cannot learn (Antifragile step 4: the daily data log). name -> (max age h, owner, station, label, fix)
LOOPS = {"positioning": (30, "Elle", "pvr", "positioning loop has no fresh profile-visit read", "read Pixel today"),
         "content": (30, "publisher", "posted", "content loop: no Reel posted in 30 h", "post today's Reels"),
         "money": (12, "code", "plan", "money loop: the Stacked NET read is stale", "check the sale feed"),
         "sources": (48, "analyst", "sources", "sources loop: no new source judged in 48 h", "judge the waiting sources")}


def loop_causes(ages: dict) -> list[dict]:
    out = []
    for name, (max_h, owner, st, label, fix) in LOOPS.items():
        if name not in (ages or {}):
            continue
        age = ages[name]
        if age is not None and age <= max_h:
            continue
        out.append({"id": f"loop_{name}", "station": st, "owner": owner if age is not None else "code", "recheck": None, "model": "M1", "n": 1,
                    "oldest_h": int(round(age)) if age is not None else 0, "label": label if age is not None else f"{name} loop: its data cannot be read",
                    "fix": fix if age is not None else "the loop's data source is unreadable", "refs": [], "sample": "", "holders": []})
    return out


DUE_H = {"human": 24, "bot": 12, "code": 48, "chief": 24}


def stamp_due(causes: list[dict], seen: dict, now: datetime) -> None:
    """first_seen (kept across runs), due_at by owner kind, overdue, level: 1 on time, 2 overdue, 3 more than a day past due."""
    for c in causes:
        key = f"{c['id']}|{c.get('model') or 'M1'}"
        first = seen.get(key) or (now - timedelta(hours=float(c.get("oldest_h") or 0))).isoformat()
        seen[key] = first
        kind = "human" if _human(c["owner"]) else ("code" if c["owner"] == "code" else "chief" if c["owner"] == "chief" else "bot")
        due = datetime.fromisoformat(first) + timedelta(hours=DUE_H[kind])
        past = (now - due).total_seconds() / 3600
        c.update(first_seen=first, due_at=due.isoformat(), overdue=past > 0, level=1 if past <= 0 else 2 if past <= 24 else 3)


def _human(owner) -> bool:
    return owner in ("Vincent", "Elle")


def to_owners(causes: list[dict], bm: dict | None = None) -> list[dict]:
    """org-1203 (Vincent Dec 3, approved: "a stuck item goes to the bot that owns it"): a cause the Doctor would hand to the COS goes
    to the bot that owns its station in state/business_map.json. The COS keeps only its own station (plan) and the red numbers."""
    try:
        import business_map as _BMO
        bm = bm if bm is not None else _BMO.load()
        st = _BMO.all_stations(bm)
    except Exception:  # noqa: BLE001  an unreadable map leaves the owners as they were
        return causes
    for c in causes:
        if c.get("owner") != "chief" or c.get("cos_digest"):
            continue
        bot = ((st.get(c.get("station")) or {}).get("owners") or {}).get("bot")
        named = str(c.get("id") or "").split("_")[0]
        if named in _BMO.BOT_LABEL and named not in ("chief", "chatbot"):   # a cause named after the bot it waits on (analyst_*)
            bot = named
        if bot and bot not in ("chief", "chatbot"):
            c["routed_from"] = "chief"
            c["owner"] = bot
    return causes


def _numbers() -> dict:
    """org-1203: today's owner numbers (state/owner_numbers.json); {} when not written yet."""
    try:
        import owner_numbers as _ON
        return _ON.latest()
    except Exception:  # noqa: BLE001
        return {}


def route(causes: list[dict], probes: dict, sent: dict, fns: dict, numbers: dict | None = None) -> list[dict]:
    """Actions, each at most once per ICT day (keys in `sent`). Cleared -> one release wake to the bot holding the work."""
    now = fns.get("now") or _now()
    day = now.astimezone(ICT).date().isoformat()
    acts = []

    def once(key: str, fn) -> None:
        if sent.get(key):
            return
        r = fn()
        if r is not False:
            sent[key] = now.isoformat()
            acts.append({"key": key})

    for c in causes:
        if c.get("display"):   # ap1128: shown only (Doctor fold, pipeline card): no wake, no card
            c["cleared"] = False
            continue
        if c.get("cos_digest"):   # failroute-1203: a red number for the COS rides its one card a day below, never a card of its own
            c["cleared"] = False
            continue
        tag = f"{c['id']}-{c['model']}-{day}"
        holder = (c.get("holders") or [None])[0] or (c["owner"] if not _human(c["owner"]) and c["owner"] not in ("code", "chief") else None)
        cleared = bool(c.get("recheck") and probes.get(c["recheck"]))
        c["cleared"] = cleared
        if cleared:
            if holder and not c.get("answer"):
                once(f"doctor-release-{tag}", lambda: fns["wake"](f"doctor-release-{tag}", holder, (c["refs"] or [""])[0],
                     f"Block cleared: {c['label']} is fixed{' (checked in the code, not on a real Reel)' if c.get('recheck_note') else ''}. "
                 f"Run your {c['n']} parked item(s) now; close the old notes."[:200]))
            continue
        if c["owner"] == "code":   # codefaults-1203: a row on Claude's list (run -> claude_rows -> claude_list.sync); no card, no wake
            continue
        if c["owner"] == "chief":
            once(f"doctor-chief-{tag}", lambda: fns["card"]("chief", f"Doctor: {c['label']} ({c['n']})",
                 f"{c['fix']}.\n{c['sample']}\nRefs: {', '.join(c['refs'][:12])}", f"doctor-chief-{tag}"))
        elif not _human(c["owner"]):
            _svc = PAID_HOLD.get((c.get("station"), c.get("owner")))
            if _svc and _svc in (probes.get("paid_paused") or []):
                c["held_for_payment"] = _svc   # H05-fix: bots cannot pay; the paid-service cause is Vincent's
                continue
            _body = f"Doctor: {c['n']} parked · cause: {c['label']}. {c['fix']}."
            if c.get("sample"):
                _body += f" Note: {str(c['sample']).strip()[:160]}"
            if c.get("refs"):
                _body += f" Refs: {', '.join(str(r) for r in c['refs'][:5])}"
            once(f"doctor-{tag}", lambda: fns["wake"](f"doctor-{tag}", c["owner"], (c["refs"] or [""])[0], _body[:400]))
    # ladder-1119: ONE COS card a day for everything overdue (never one card per cause: the COS queue overloads)
    late = [c for c in causes if not c.get("cleared") and not c.get("display")
            and c["owner"] != "code"   # codefaults-1203: code faults are Claude's list, not the COS's to chase
            and ((c.get("overdue") and c["owner"] != "chief") or c.get("cos_digest"))]   # failroute-1203: + the bots' failed answers
    # org-1203: the COS manages owners, not items: one line per owner whose number is below its band (+ that owner's stuck items)
    rep = numbers or {}   # run() passes today's owner numbers; a bare call (tests, tools) has none
    try:
        import business_map as _BMO
        import owner_numbers as _ON
        _bm = _BMO.load()
        od: dict = {}
        for c in late:
            k = _BMO.label(_bm, c["owner"]) or str(c["owner"])
            od[k] = od.get(k, 0) + 1
        lines = _ON.cos_lines(rep or {}, od)
    except Exception as exc:  # noqa: BLE001  the card still goes out with the items
        lines = [f"- owner lines unavailable ({type(exc).__name__})"]
    below = [x for x in lines if not x.startswith("- not measured")]
    if late or below:
        n_own = len(below)
        body = "\n".join(lines)
        if late:
            body += "\n\nStuck past due:\n" + "\n".join(
                f"- L{c.get('level')} {c['label']} · owner {c['owner']} · due {str(c.get('due_at'))[:16]} UTC · fix: {c['fix']}" for c in late[:25])
        once(f"doctor-overdue-{day}", lambda: fns["card"]("chief", f"Overdue: {len(late)} stuck past due (owners: {', '.join(sorted({str(c['owner']) for c in late}))}) · {n_own} owner line(s)"[:150],
             body + "\nChase each owner (one line each), never the items. Level 3 = pinned on Vincent's HUD.", f"doctor-overdue-{day}"))
    return acts


def texts_for(person: str, causes: list[dict], now: datetime | None = None) -> list[dict]:
    """HUD texts from 'Doctor' for this person: their own causes. The id holds a size signature, so a seen cause stays quiet until it
    grows. codefaults-1203: code causes are Claude's list; Vincent sees one quiet count line ("N code faults with Claude"), never a card."""
    now = now or _now()
    out = []
    for c in causes:
        if c.get("cleared") or c.get("display"):   # ap1128: display-only causes push no text
            continue
        mine = c["owner"] == person
        if not mine:
            continue
        sig = int(c["n"]).bit_length()
        body = f"<b>{c['label']}</b> · {c['n']} stuck, oldest {c['oldest_h']} h · {c['fix']}."
        out.append({"id": f"doctor:{c['id']}:{c['model']}:{c['station']}:{sig}", "type": "text", "at": now.isoformat(), "from": "Doctor",
                    "body": body[:500], "thread": "doctor", "reply_to": None, "seen": False, "new": True, "level": "high"})
    if person == "Vincent":
        n = claude_open(causes)
        if n:
            out.append({"id": f"doctor:claude_list:{int(n).bit_length()}", "type": "text", "at": now.isoformat(), "from": "Doctor",
                        "body": f"{n} code faults with Claude", "thread": "doctor", "reply_to": None, "seen": True, "new": False,
                        "level": "low"})
    return out


# ---------------------------------------------------------------- codefaults-1203 (Vincent Dec 3: "code faults go to u not the coder bot")
# One owner for code faults: Claude. Every open "code" cause, and every Coder wake the dispatcher held (core/wake_dispatch.CODE_TO_CLAUDE),
# is a row on Claude's list (core/claude_list.py, state/claude_list.json). No card on Vincent's list, no wake to the Coder bot.
def code_to_claude(causes: list[dict]) -> list[dict]:
    """A cause the Doctor would hand to the Coder bot is a code cause (the Coder gets no code faults)."""
    for c in causes:
        if c.get("owner") == "coder":
            c["owner"] = "code"
    return causes


_KEY_DATE = re.compile(r"[:-]\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?(?::r\d+)?|-\d{9,}$")


def claude_rows(causes: list[dict], wi) -> list[dict]:
    """The rows for Claude's list: open code causes (key code:id|model) + the Coder's unsent wake items (key wake:<key without its date>,
    one row per fault, the item ids as refs)."""
    rows = [{"key": f"code:{c['id']}|{c.get('model') or 'M1'}", "label": c.get("label"), "fix": c.get("fix"), "station": c.get("station"),
             "n": c.get("n"), "level": c.get("level") or 1, "refs": list(c.get("refs") or [])[:20], "source": "doctor"}
            for c in causes if c.get("owner") == "code" and not c.get("cleared")]
    items = (wi or {}).get("items") if isinstance(wi, dict) else None
    grp: dict = {}
    for iid, it in (items.items() if isinstance(items, dict) else []):
        if not isinstance(it, dict) or it.get("bot") != "coder" or it.get("state") not in ("held", "ready", "queued"):
            continue
        k = "wake:" + _KEY_DATE.sub("", str(it.get("key") or iid))
        g = grp.setdefault(k, {"key": k, "label": it.get("label") or it.get("ref") or it.get("event"), "station": "plan", "n": 0,
                               "level": 1, "refs": [], "source": f"wake {it.get('event') or ''}".strip(),
                               "fix": f"read the wake item ({it.get('event') or '?'}, {str(it.get('ref') or '')[:80]}) and fix what it names"})
        g["n"] += 1
        g["refs"].append(str(it.get("id") or iid))
    return rows + list(grp.values())


def claude_open(causes: list[dict]) -> int:
    """The one count Vincent sees: open rows on Claude's list; before the list exists, the open code causes."""
    try:
        import claude_list as _CL
        p = STATE / "claude_list.json"
        if p.exists():
            return len(_CL.open_rows(p))
    except Exception:  # noqa: BLE001  an unreadable list falls back to the causes, never hides the count
        pass
    return sum(1 for c in causes or [] if c.get("owner") == "code" and not c.get("cleared"))


# ---------------------------------------------------------------- live inputs + probes
def _age_h(iso, now) -> float:
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return max(0.0, (now - t).total_seconds() / 3600)
    except (TypeError, ValueError):
        return 0.0


BLOCKED_KEEP_H = 168   # a blocked job is final in the bridge (redo = a new job); after 7 days it is history, not stuck


def blocked_live(jobs: list[dict], now: datetime) -> list[dict]:
    """Blocked jobs that still matter: younger than BLOCKED_KEEP_H and not redone by a newer job for the same Reel (EC)."""
    out = []
    for j in jobs:
        if j.get("state") != "blocked":
            continue
        if (now.timestamp() - float(j.get("updated_at") or 0)) / 3600 > BLOCKED_KEEP_H:
            continue
        ecs = set(j.get("ecs") or ())
        redone = ecs and any(o is not j and o.get("state") != "blocked" and float(o.get("created_at") or 0) > float(j.get("created_at") or 0)
                             and ecs & set(o.get("ecs") or ()) for o in jobs)
        if not redone:
            out.append(j)
    return out


def _job_ecs(payload: dict) -> set:
    out = set()
    for c in payload.get("reel_cards") or []:
        if isinstance(c, dict):
            for k in ("ec_id", "id"):
                if c.get(k):
                    out.add(str(c[k]))
    return out


def collect(now: datetime | None = None) -> list[dict]:
    now = now or _now()
    items = []
    sw = _load(LIVE / "stuck_watch.json", {}) or {}
    _wi = _load(LIVE / "wake_items.json", {}) or {}
    wk = _wi.get("bots") or {}
    _its = _wi.get("items") or {}
    _its = list(_its.values()) if isinstance(_its, dict) else _its if isinstance(_its, list) else []
    by_key = {str(i.get("key") or "")[-60:]: i for i in _its if isinstance(i, dict)}   # stuck_watch keeps the last 60 characters
    caps = ((_load(LIVE / "wake_config.json", {}) or {}).get("caps") or {})
    capped = {b: s for b, s in wk.items() if isinstance(s, dict) and (s.get("would") or {}).get("why") == "cap"}
    for a in sw.get("asks") or []:
        if isinstance(a, dict) and not str(a.get("key") or "").startswith(("oneoff:doctor", "oneoff:stuck-")):
            if a.get("kind") in ("held by a rule", "bot answered failed"):
                continue   # lights3-1202 / failroute-1203: held on purpose, or failed answer already routed by answer_causes()
            text = a.get("note") or a.get("kind")
            b = a.get("bot")
            if a.get("kind") == "waiting to be sent" and not unsent_fault(a, by_key.get(str(a.get("key") or "")), wk.get(b)):
                continue   # lights2-1202 C-LH07: held on purpose by a rule, already closed, or waiting for the COS digest by design
            if a.get("kind") == "waiting to be sent" and b in capped:   # the wake waits on the bot's daily cap (Vincent's setting)
                text = f"wake cap hit: {b} {caps.get(b, '?')}/day, {(capped[b].get('would') or {}).get('items', '?')} waiting"
            items.append({"source": "ask", "ref": a.get("key"), "bot": b, "age_h": a.get("age_h") or 0, "text": text, "model": "M1"})
    failed_handoffs = set()
    try:
        con = sqlite3.connect(QUEUE_URI, uri=True, timeout=5)
        cut = now.timestamp() - (BLOCKED_KEEP_H + 72) * 3600
        jobs = []
        for jid, st, res, upd, cr, pay in con.execute("select job_id, state, result, updated_at, created_at, payload from jobs "
                                                      "where archived_at is null and created_at > ?", (cut,)):
            try:
                r = json.loads(res or "{}") if st == "blocked" else {}
                p = json.loads(pay or "{}")
            except ValueError:
                r, p = {}, {}
            jobs.append({"job_id": jid, "state": st, "updated_at": upd, "created_at": cr, "ecs": _job_ecs(p),
                         "details": f"{r.get('reason') or ''} {r.get('details') or ''}"})
        try:
            _hst = {}
            for _rv, _st in con.execute("select rv_id, status from handoffs where rv_id is not null order by updated_at asc, rowid asc"):
                _hst[str(_rv)] = str(_st or "")
            failed_handoffs = {_rv for _rv, _st in _hst.items() if _st == "failed"}
        except sqlite3.Error:
            pass
        con.close()
        for j in blocked_live(jobs, now):
            items.append({"source": "job", "ref": j["job_id"], "bot": "producer", "age_h": (now.timestamp() - float(j["updated_at"] or 0)) / 3600,
                          "text": j["details"], "model": "M1"})
    except sqlite3.Error:
        pass
    _rp = _load(LIVE / "reel_posts.json", {}) or {}
    _prows = _rp.get("posts") if isinstance(_rp, dict) and isinstance(_rp.get("posts"), list) else _rp if isinstance(_rp, list) else []
    _latest_post = {}
    for _p in _prows:
        if isinstance(_p, dict) and _p.get("rv_id") and _p.get("kind") != "bonus":
            _latest_post[str(_p["rv_id"])] = str(_p.get("status") or "")
    cancelled_posts = {_rv for _rv, _st in _latest_post.items() if _st == "cancelled"}
    ap = _load(LIVE / "autopost.json", {}) or {}
    last = ap.get("last") if isinstance(ap.get("last"), dict) else ap
    for w in (last or {}).get("waiting") or []:
        _rv = str(w.get("rv_id") or "")
        _why = str(w.get("why") or "")
        if ("R-SOURCE-VIDEO" in _why or w.get("reason") == "source video rule") and (_rv in cancelled_posts or _rv in failed_handoffs):
            continue
        rec = ((ap.get("rvs") or {}).get(w.get("rv_id")) or {})
        items.append({"source": "post", "ref": w.get("rv_id"), "bot": "publisher", "age_h": _age_h(rec.get("waiting_at") or ap.get("at"), now) or 24,
                      "text": w.get("why"), "model": "M1"})
    tb = _load(LIVE / "tests_board_cache.json", {}) or {}
    for m, v in tb.items():
        for lane in ((v or {}).get("board") or {}).get("lanes") or []:
            t = lane.get("test") or {}
            mm = re.search(r"decide \w{3} (\w{3} \d{1,2}) (\d\d:\d\d)", str(t.get("window") or ""))
            if not mm:
                continue
            try:
                due = datetime.strptime(f"{mm.group(1)} {now.year} {mm.group(2)}", "%b %d %Y %H:%M").replace(tzinfo=ICT)
            except ValueError:
                continue
            pp = re.search(r"(\d+) of (\d+) Reels posted", str(t.get("why") or ""))
            items.append({"source": "test_overdue", "ref": t.get("id"), "bot": None, "age_h": (now - due).total_seconds() / 3600, "model": m,
                          "text": f"{t.get('stage')} overdue · {t.get('why') or ''}", "posted": int(pp.group(1)) if pp else 0, "needed": int(pp.group(2)) if pp else 0})
    return items


DIGEST_WAIT_H = 12   # R-COS-WAKES: monitoring items wait for the next digest wake (11:00, 16:00, 22:00 ICT): at most ~13 h apart


def unsent_fault(ask: dict, item: dict | None, bot_state: dict | None) -> bool:
    """lights2-1202 C-LH07, pure: is a "waiting to be sent" ask a route or cap fault? Not when its wake item is held on purpose (a
    held_reason: the gold check, a launch hold), already closed (done / cancelled), or the bot's own wait is the COS digest and the
    ask is younger than DIGEST_WAIT_H. An ask with no item on record stays a fault (missing is not fine)."""
    if isinstance(item, dict):
        if item.get("state") in ("done", "cancelled"):
            return False
        if item.get("state") == "held" and item.get("held_reason"):
            return False
    why = ((bot_state or {}).get("would") or {}).get("why") if isinstance(bot_state, dict) else None
    if why == "digest" and float(ask.get("age_h") or 0) < DIGEST_WAIT_H:
        return False
    return True


def pack_codes(items: list[dict]) -> set:
    """Source Reel codes named in 'source pack not built' notes."""
    out = set()
    for it in items or []:
        for m in re.finditer(r"pack (?:for|of) ([A-Za-z0-9_-]{8,14})", str(it.get("text") or "")):
            out.add(m.group(1))
    return out


PAID_FRESH_H = 1.0   # lights2-1201: the outside-services register is rewritten every 15 min; older = not a good read


def paid_ok(reg, now: datetime, max_h: float = PAID_FRESH_H) -> bool:
    """lights2-1201, pure: the paid-service cause clears only on a good read: the outside-services register (state/outside_services.json,
    core/sensors_watch) is fresh and every service in it says payment False. Missing, unreadable, old, or a row with no payment
    field (a register from before lights2-1201: Dec 1 13:34 it was read as "no payment" and cleared the cause) = not cleared."""
    if not isinstance(reg, dict) or not isinstance(reg.get("services"), list) or not reg["services"]:
        return False
    try:
        at = datetime.fromisoformat(str(reg.get("at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if (now - at).total_seconds() / 3600 > max_h:
        return False
    return all(isinstance(s, dict) and s.get("payment") is False for s in reg["services"])


def paid_paused(reg, now: datetime, max_h: float = PAID_FRESH_H) -> list:
    """H05-fix, pure: the services a fresh outside-services register reads as down for payment ([] when none, or when the register
    is missing, unreadable or old: then the old wake rule stands)."""
    if not isinstance(reg, dict) or not isinstance(reg.get("services"), list):
        return []
    try:
        at = datetime.fromisoformat(str(reg.get("at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return []
    if (now - at).total_seconds() / 3600 > max_h:
        return []
    return [str(s.get("id")) for s in reg["services"] if isinstance(s, dict) and s.get("payment") is True]


# H05-fix: the (station, bot) whose work needs a paid service; while that service is paused for payment its causes wake no bot.
# lights2-1202: keyed on the bot too: the Analyst's pre-publish read sits at the posted station but needs no Zernio (it stays woken)
PAID_HOLD = {("posted", "publisher"): "zernio"}


def probes(now: datetime | None = None, items: list | None = None) -> dict:
    now = now or _now()
    codes = pack_codes(items or [])
    try:
        import source_pack as SP
        packs = SP.load().get("packs") or {}
        pack_ok = bool(codes) and all(packs.get(c) for c in codes)
    except Exception:  # noqa: BLE001
        pack_ok = False
    ok = False
    try:
        for line in (LIVE / "higgsfield_ledger_mirror.jsonl").read_text(encoding="utf-8").splitlines()[-200:]:
            r = json.loads(line)
            if r.get("kind") == "attached" and _age_h(r.get("at"), now) <= 24:
                ok = True
    except (OSError, ValueError):
        pass
    # watchtower-1127: SOURCE check, not behaviour (a render test costs credits): the old park text is gone AND the leftovers are
    # recorded for QA instead (captions_left). Labelled as a source check on the cause (recheck_note).
    _hs = (ROOT / "core" / "higgsfield_step.py").read_text(encoding="utf-8")
    gate_off = "still readable after inpaint" not in _hs and "captions_left" in _hs
    return {"render_attached_24h": ok, "caption_gate_off": gate_off, "source_pack_ok": pack_ok,
            "paid_ok": paid_ok(_load(LIVE / "outside_services.json", None), now),
            "paid_paused": paid_paused(_load(LIVE / "outside_services.json", None), now)}


def _live_fns(dry: bool) -> dict:
    import sensors_watch as SW

    def wake(key, bot, ref, note):
        return SW.oneoff(key, bot, str(ref or ""), "", note, dry)

    def card(owner, title, body, key):
        if dry:
            return None
        import auto_verdict as AV
        try:   # the dev list = Fix-with-Claude cards on Vincent's (ceo) list; a card that fails is retried next run, never a crash
            return AV._card("custom", "ceo" if owner == "dev" else owner, title[:150], body[:7500], "", key, True, links_ok=False)
        except Exception as exc:  # noqa: BLE001
            print("card failed:", owner, key, type(exc).__name__, str(exc)[:160])
            return False
    return {"wake": wake, "card": card, "now": _now()}


def _check_err(name: str, exc: Exception) -> dict:
    """safetyfix-1203: a crashing doctor check never shows green; record a red cause."""
    msg = f"{type(exc).__name__}: {str(exc)[:200]}"
    print(f"doctor check failed ({name}):", msg)
    return _display(f"doctor_check_error:{name}", "doctor", "code", 1, 0,
                    f"doctor check '{name}' could not run",
                    f"read the doctor journal line 'doctor check failed ({name})'",
                    [], msg)


def run(dry: bool = False) -> dict:
    now = _now()
    items = collect(now)
    causes = group(items, now)
    lc = []
    try:   # ladder-1119: red lamps + stale loops are causes too (a loop already flagged by its red lamp is not listed twice)
        import steer as _ST
        lc = lamp_causes(_ST.view().get("lamps"))
        causes += lc
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("lamp_causes", exc))
    try:
        causes += [x for x in loop_causes(loop_ages(now)) if x["station"] not in {c["station"] for c in lc}]
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("loop_causes", exc))
    try:   # loop-gaps-1119: where the goal loop itself is stuck (stale picture, full ladder, Review waiting on people)
        causes += goal_causes(now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("goal_causes", exc))
    try:   # daycaps-1122: the day planner's own check (planner_doctor self-test + every build): a break = a red cause
        import day_shape as _DS
        causes += _DS.doctor_causes(now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("day_shape", exc))
    rc, judged = [], set()
    try:   # fixes2-1130 item 1: finished renders not on their card (read on the card; display-only)
        rc, judged = render_check(now)
    except Exception as exc:  # noqa: BLE001  a broken check is said, never silent: a cause the ready line reads as red
        print("render check failed:", type(exc).__name__, str(exc)[:160])
        rc = [_display("render_check_error", "made", "code", 1, 0, "the check that finished Reels reach their card could not run",
                       "read the doctor journal line 'render check failed'", [], f"{type(exc).__name__}: {str(exc)[:200]}")]
    causes += rc
    try:   # ap1128 Task 0.4: old holds, old hand-offs, wake items acked with no result (display-only)
        ap, wi, ho = stale_inputs()
        causes += hold_causes(ap, now) + handoff_causes(ho, now, judged) + wake_causes(wi, now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("stale_holds", exc))
    try:   # fixes2-1130 items 2 + 3: done without a yes, repeat failures held, pre-render "unverified" let through (display-only)
        causes += factory_light_causes(now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("factory_light", exc))
    try:   # ap1128 Task 0.5: the nightly market run's own failures (display-only)
        causes += nightly_causes(nightly_record(), now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("nightly", exc))
    try:   # ap1128 builder O: Analyst service time, ack-timeout failures, Analyst asks that need a person (display-only)
        ap, wi, _ho = stale_inputs()
        causes += analyst_wait_causes(ap, now) + wake_miss_causes(wi, now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("analyst_wait", exc))
    try:   # ap1128 Q: the two money records disagree (builder J's stacked_net.compare; display-only)
        import stacked_net as _SN
        causes += money_compare_causes(_SN.compare(), now)
    except Exception as exc:  # noqa: BLE001  a broken compare never stops the doctor
        causes.append(_check_err("money_compare", exc))
    try:   # imperium-1207: deterministic Stimulus DNA V(x) < V(x-1) regression backtracking + 3-tier mutation matrix
        causes += stimulus_regression_causes(now=now)
    except Exception as exc:  # noqa: BLE001  stimulus DNA check never stops the doctor
        causes.append(_check_err("stimulus_dna", exc))
    # ap1129 W: the watchdog (core/watchdog.py): silent stations, integrity checks, the daily trace. Owner "code" causes on the
    # existing path (one Fix-with-Claude card a day + the owner's HUD text); more than 5 at once arrive as ONE summary cause.
    causes += watch_causes(now, dry)
    causes += tracker_watch_causes(now)   # lights2-1202 C-LH10: the doctor watches the tracker; the tracker's doctor box watches back
    causes += silent_causes(now)          # lights2-1202 SIM-5: the six faults the stress test found silent (display lights)
    try:   # lights3-1202 C-LH06: one owner line for the bot asks closed after a 3-day skip (display)
        causes += expired_causes(stale_inputs()[1], now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("expired", exc))
    ans_summ = None
    try:   # failroute-1203: each bot's failed / skipped answer reaches an owner (one cause per cause and owner)
        _ac, ans_summ = answer_causes(_load(LIVE / "wake_items.json", {}) or {}, now, _stopped())
        causes = merge_answers(causes, _ac, ans_summ)
    except Exception as exc:  # noqa: BLE001  a broken router is said, never silent, and never stops the doctor
        causes.append(_check_err("answer", exc))
        ans_summ = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:   # lights3-1202 C-LH26: people-only SOP slots missed twice climb the ladder (R-SOP-HUB)
        causes += sop_causes(now, dry)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("sop", exc))
    try:   # lights3-1202 C-LH25: a fix that did not work is routed to the cause's owner (before stamp_due and route)
        import pipeline_view as _PVH
        causes += failed_fix_causes(causes, _load(_PVH.HIST, {}) or {}, now)
    except Exception as exc:  # noqa: BLE001
        causes.append(_check_err("failed_fix", exc))
    causes = code_to_claude(causes)   # codefaults-1203
    causes = to_owners(causes)        # org-1203: a stuck item goes to the bot that owns its station
    seen = _load(SEEN, {}) or {}
    stamp_due(causes, seen, now)
    pr = probes(now, items)
    sent = _load(SENT, {}) or {}
    acts = route(causes, pr, sent, _live_fns(dry), numbers=_numbers())   # org-1203: the COS card's owner lines
    try:   # codefaults-1203: Claude's list (a dry run computes it and writes nothing)
        import claude_list as _CL
        cl = _CL.sync(claude_rows(causes, _load(LIVE / "wake_items.json", {}) or {}), now, STATE / "claude_list.json", dry)
    except Exception as exc:  # noqa: BLE001  a broken list is said, never silent, and never stops the doctor
        print("claude list failed:", type(exc).__name__, str(exc)[:160])
        cl = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    eng_sync(causes, now, dry)   # ap1129 ENG: the engineering loop sorts these causes, opens / closes its tickets (never stops the doctor)
    if not dry:
        live = {f"{c['id']}|{c.get('model') or 'M1'}" for c in causes}
        _save(SEEN, {k: v for k, v in seen.items() if k in live})
        cut = (now - timedelta(days=8)).isoformat()
        _save(SENT, {k: v for k, v in sent.items() if str(v) >= cut})
    out = {"at": now.isoformat(), "probes": pr, "causes": causes, "actions": acts, "dry": dry, "answers": ans_summ, "claude_list": cl}
    try:   # lights2-1202 C-LH05 (A35): the one bottleneck every screen reads (the goal loop's tightest-step mark, never a second one)
        import goal_loop as _GLB
        out["bottleneck"] = bottleneck_from(_load(_GLB.STORE, {}) or {}, now)
    except Exception as exc:  # noqa: BLE001  unreadable = said, never guessed
        out["bottleneck"] = {"step": None, "why": f"the goal loop record could not be read ({type(exc).__name__})"}
    out["red_list"] = red_list(causes, now)   # lights2-1202 C-LH31 (A36): old reds fold into one "known since" row on the lists
    if not dry:
        _save(OUT, out)
        try:   # pipe-1121: one count per cause per day + any "Fix:" note, for the pipeline card (core/pipeline_view.py)
            import pipeline_view as _PV
            _PV.record(causes, now)
        except Exception:  # noqa: BLE001  the card's history never stops the Doctor
            pass
        try:   # drain-1121: a Reel Worker slot is free and the Producer's items wait for one -> wake the Producer (core/queue_drain.py)
            import queue_drain as _QD
            _QD.run(now)
        except Exception:  # noqa: BLE001  the drain never stops the Doctor
            pass
        try:   # lights3-1202 C-VD10: build-later gates raise one card each, once, when their condition holds (hourly)
            import trigger_cards as _TCD
            _TCD.run(now)
        except Exception as exc:  # noqa: BLE001  the trigger cards never stop the Doctor
            print("trigger cards failed:", type(exc).__name__, str(exc)[:160])
        try:   # wrapup-1202 C-MN10 (A45): the owner-only Sales section, state/doctor_sales.json (0600), never in doctor.json
            import doctor_sales as _DSL
            _DSL.maybe_write(now)
        except Exception as exc:  # noqa: BLE001  the Sales rows never stop the Doctor
            print("doctor sales failed:", type(exc).__name__, str(exc)[:160])
    return out


# ---------------------------------------------------------------- failroute-1203 (Vincent Dec 3, the company shape: a stuck item goes
# to the bot that owns it; only a red number goes on to the COS; only a decision goes on to Vincent. The Supervisor is code that routes
# and chases; it decides nothing.) MEASURED Dec 3, 7 days: 68 "failed" + 67 "skipped" bot answers reached no owner (the doctor read only
# ack_timeout failures). Each such answer now joins ONE cause per (cause, owner), on the existing route() / ladder:
#   the phone first: joins the existing Pixel cause as a count (answer_skips), never a new phone alarm (Vincent: leave the phone);
#   R-LAUNCH-HOLD: Vincent's own hold, shown only;
#   a code fault the bot names (write guard, missing pack / list, ambiguous id, tool or link error) -> "code": Fix-with-Claude card;
#   a job sent malformed (no id, file or ask) -> the station that made it; every maker measured is code (Doctor, post gate, stuck
#   watch, queue drain, back plan, detectors), so "code", with the makers named on the cause;
#   a note that says it waits on Vincent's decision -> Vincent;
#   then the existing CAUSES (a known cause merges into its own line), else "answer_unread".
# Never back to the bot that just said it cannot: that step goes up the ladder to the COS, on its one card a day (cos_digest). The COS's
# own skip is its call: shown, never sent back to it. A stopped bot's answers are not routed (core/wake_dispatch.stopped_bots).
ANSWER_DAYS = 7
ANSWER_SKIP = ("ack_timeout", "analyst_second_miss")   # their own causes already (wake_miss_causes)
PHONE_RX = r"\bpixel\b|wireless debugging|device null|\bphone\b.{0,30}\b(?:offline|not connected|unreachable)"
ANSWER_CAUSES = [
    {"id": "answer_launch_hold", "station": "made", "owner": "Vincent", "display": True, "rx": r"R-LAUNCH-HOLD|launch hold",
     "label": "bot jobs refused under R-LAUNCH-HOLD (production is held on purpose)", "fix": "nothing: they go when production is back on"},
    {"id": "answer_write_guard", "station": "plan", "owner": "code",
     "rx": r"write guard|operation not permitted|refuses? (?:\w+ )?(?:saves?|writes?)\b|saved[- ](?:domain )?data (?:store )?(?:is )?"
           r"(?:unavailable|refus)|_save\b.{0,60}(?:refus|denied|guard)",
     "label": "bots' saves refused by the server (write guard)", "fix": "open the write path the bot's tool needs"},
    {"id": "answer_missing_list", "station": "sources", "owner": "code",
     "rx": r"codebook:\S+|\bno (?:source )?pack\b|\bpack\b.{0,30}\b(?:missing|not found)|no cluster list|(?:has|with) no (?:pack|cluster list)\b",
     "label": "bot jobs name an item with no pack or cluster list", "fix": "give the item its pack and list, or stop sending it"},
    {"id": "answer_ambiguous_id", "station": "plan", "owner": "code", "rx": r"\bambiguous\b|\bnot unique\b|\bshared by (?:many|\d+)|\bis on (?:two|\d+) ECs\b",
     "label": "bot jobs carry an id that matches more than one record", "fix": "send the full id the tool needs"},
    {"id": "answer_tool_error", "station": "plan", "owner": "code",
     "rx": r"tool error|traceback|\berrno\b|\breturns? 40[134]\b|\b40[134]\b[^.;]{0,20}\b(?:expired|not found|sign-in)"
           r"|\blinks?\b[^.;]{0,30}\bexpired|\bHTTP 5\d\d\b",
     "label": "a tool or file link failed for the bot", "fix": "fix the tool or the link the job carries"},
    {"id": "answer_bad_job", "station": "plan", "owner": "code",
     "rx": r"wake names no|names no (?:task|file|ask|ec)\b|note (?:only )?says|no note (?:found|to read)|note unreadable|points to no file"
           r"|\bno (?:ec|card) id\b|\bno ask\b|not parked by me|re-?send with (?:the )?ec id|\bneed the ec id\b",
     "label": "bot jobs sent with no id, file or ask to act on", "fix": "the station that makes the job puts the id, file and ask in it"},
    {"id": "answer_needs_vincent", "station": "plan", "owner": "Vincent",
     "rx": r"\bneeds? Vincent\b|Vincent's (?:yes|resend|words|ok)\b|waiting on (?:his|Vincent)\b",
     "label": "bot jobs waiting on a decision of Vincent's", "fix": "decide each one (the bot's note names what it needs)"},
]
MAKERS = (("oneoff:doctor-", "Doctor"), ("oneoff:postgate-", "post gate"), ("chief:stuck:", "stuck watch"), ("oneoff:stuck-", "stuck watch"),
          ("oneoff:drain-", "queue drain"), ("oneoff:backplan-", "back plan"), ("oneoff:goalloop-", "goal loop"),
          ("oneoff:volume-", "volume regulator"))


def _maker(it: dict) -> str:
    k = str(it.get("key") or "")
    return next((name for pre, name in MAKERS if k.startswith(pre)), f"detector {it.get('event') or 'unknown'}")


def _stopped() -> tuple:
    try:
        import wake_dispatch as _WK
        return tuple(_WK.stopped_bots())
    except Exception:  # noqa: BLE001  unreadable stop list: no bot is left out
        return ()


def answer_causes(wi, now: datetime, stopped=(), days: int = ANSWER_DAYS) -> tuple[list[dict], dict]:
    """-> (one cause per (cause, owner), summary). Reads only the bots' own notes on their answers (never chat text)."""
    items = (wi or {}).get("items") if isinstance(wi, dict) else None
    summ = {"n": 0, "phone": 0, "phone_refs": [], "stopped": 0, "by_owner": {}}
    out: dict = {}
    for iid, it in (items.items() if isinstance(items, dict) else []):
        if not isinstance(it, dict) or it.get("state") not in ("failed", "skipped") or it.get("cause") in ANSWER_SKIP:
            continue
        la = it.get("last_ack") if isinstance(it.get("last_ack"), dict) else {}
        if la.get("state") not in ("failed", "skipped") or not la.get("at") or _age_h(la["at"], now) > days * 24:
            continue
        bot = str(it.get("bot") or "unknown")
        if bot in stopped:
            summ["stopped"] += 1
            continue
        text = str(la.get("note") or "")
        summ["n"] += 1
        if re.search(PHONE_RX, text, re.I):
            summ["phone"] += 1
            if len(summ["phone_refs"]) < 20:
                summ["phone_refs"].append(iid)
            continue
        c = next(({k: v for k, v in a.items() if k != "rx"} for a in ANSWER_CAUSES if re.search(a["rx"], text, re.I)), None) \
            or classify(text)
        c = dict(c) if c else {"id": "answer_unread", "station": "plan", "owner": "chief", "recheck": None,
                               "label": "bots answered failed or skipped with a reason the Doctor cannot name",
                               "fix": "read each note, then hand it to its owner or close it"}
        c.setdefault("recheck", None)
        if c["owner"] == bot or c["owner"] == "chief":
            if c["owner"] == bot and c["id"] != "answer_unread":
                c.update(id=f"answer_{c['id']}", label=f"{c['label']} (the bot that owns it said it cannot)")
            c["owner"] = "chief"
            c["display" if bot == "chief" else "cos_digest"] = True
            c["id"] += "_cos" if bot == "chief" and not c["id"].endswith("_cos") else ""
        if c["owner"] in stopped:
            c["display"] = True
        k = (c["id"], c["owner"])
        cur = out.setdefault(k, {**c, "model": "M1", "n": 0, "oldest_h": 0, "refs": [], "holders": [], "display": bool(c.get("display")),
                                 "answer": True, "_bots": {}, "_makers": {}, "_first": text[:150]})
        cur["n"] += 1
        cur["oldest_h"] = max(cur["oldest_h"], int(round(_age_h(la["at"], now))))
        if len(cur["refs"]) < 20:
            cur["refs"].append(iid)
        if bot not in cur["holders"]:
            cur["holders"].append(bot)
        cur["_bots"][bot] = cur["_bots"].get(bot, 0) + 1
        m = _maker(it)
        cur["_makers"][m] = cur["_makers"].get(m, 0) + 1
        summ["by_owner"][c["owner"]] = summ["by_owner"].get(c["owner"], 0) + 1
    res = []
    for c in out.values():
        bots, makers, first = c.pop("_bots"), c.pop("_makers"), c.pop("_first")
        c["sample"] = ("answered by: " + ", ".join(f"{b} {n}" for b, n in sorted(bots.items(), key=lambda t: -t[1]))
                       + " · jobs made by: " + ", ".join(f"{m} {n}" for m, n in sorted(makers.items(), key=lambda t: -t[1]))
                       + " · e.g. " + first)[:300]
        res.append(c)
    return res, summ


def merge_answers(causes: list[dict], ans: list[dict], summ: dict | None) -> list[dict]:
    """A known cause the bots named joins its existing line (n grows); a new one is added. The phone answers join the existing Pixel
    cause as answer_skips without changing its size (no new phone alarm); with no Pixel cause today, none is made."""
    idx = {(c.get("id"), c.get("model") or "M1"): c for c in causes}
    for a in ans:
        cur = idx.get((a["id"], a["model"]))
        if cur is not None and not a["id"].startswith("answer_") and cur.get("owner") == a["owner"]:
            cur["n"] = int(cur.get("n") or 0) + a["n"]
            cur["oldest_h"] = max(int(cur.get("oldest_h") or 0), a["oldest_h"])
            cur["refs"] = list(dict.fromkeys(list(cur.get("refs") or []) + list(a.get("refs") or [])))[:20]
            if cur.get("holders"):
                cur["holders"] = list(dict.fromkeys(list(cur.get("holders") or []) + list(a.get("holders") or [])))
            cur["answers"] = a["n"]
        else:
            causes.append(a)
            idx[(a["id"], a["model"])] = a
    if summ and summ.get("phone"):
        ph = next((c for c in causes if c.get("id") in ("pixel_read", "lamp_pixel_reads")), None)
        if ph is not None:
            ph["answer_skips"], ph["answer_refs"] = summ["phone"], list(summ.get("phone_refs") or [])
    return causes


# ---------------------------------------------------------------- lights3-1202 (finish list C-LH06, C-LH25, C-LH26)
SOP_STORE = STATE / "sop_slots.json"


def expired_causes(wi, now: datetime) -> list[dict]:
    """C-LH06: ONE line per owner for the bot asks closed after a skip of 3+ days (core/wake_dispatch.expired_lines, kept on the
    wake store by the tick). Display only: it tells, it does not chase (the asks are closed)."""
    out = []
    for ln in ((wi or {}).get("expired_lines") or []) if isinstance(wi, dict) else []:
        if not isinstance(ln, dict) or not ln.get("n"):
            continue
        oh = _age_h(ln.get("oldest"), now) if ln.get("oldest") else 0
        out.append(_display("wake_skipped_expired" + ("_elle" if ln.get("owner") == "Elle" else ""), "plan", ln.get("owner") or "Vincent",
                            ln["n"], oh, str(ln.get("text") or "")[:200], "redo by hand what still matters, or leave it closed",
                            ln.get("ids") or [], "by bot: " + ", ".join(f"{b} {n}" for b, n in (ln.get("bots") or {}).items())))
    return out


def failed_fix_causes(causes: list[dict], hist: dict, now: datetime) -> list[dict]:
    """C-LH25: a cause whose logged fix did not work (core/pipeline_view state "failed": a fix a day or more old, the count not
    down) gets its own routed cause with the SAME owner, so the red reaches someone (it used to show only on the pipeline card)."""
    import pipeline_view as _PVF
    out = []
    for c in causes:
        if str(c.get("id") or "").startswith("fix_failed:"):
            continue
        h = ((hist or {}).get("causes") or {}).get(f"{c['id']}|{c.get('model') or 'M1'}")
        if not isinstance(h, dict) or not h.get("fix"):
            continue
        try:
            if _PVF._state(c, h, "Vincent", now) != "failed":
                continue
        except Exception:  # noqa: BLE001
            continue
        fx = h["fix"]
        out.append({"id": f"fix_failed:{c['id']}", "station": c.get("station") or "plan", "owner": c.get("owner") or "code",
                    "recheck": None, "model": c.get("model") or "M1", "n": int(c.get("n") or 0), "oldest_h": c.get("oldest_h") or 0,
                    "label": f"fix did not work: {c.get('label')}",
                    "fix": (f"the fix \"{str(fx.get('text') or '')[:90]}\" ({fx.get('by')}, {str(fx.get('at'))[:10]}) did not lower the "
                            "count in a day: try another fix or hand it on"),
                    "refs": list(c.get("refs") or [])[:20], "sample": str(c.get("sample") or "")[:300], "holders": list(c.get("holders") or [])})
    return out


def sop_causes(now: datetime, dry: bool) -> list[dict]:
    """C-LH26 (R-SOP-HUB): people-only SOP slots missed twice in a row climb the ladder (core/sop_slots)."""
    import sop_slots as _SS
    try:
        import wake_dispatch as _WDH
        hold = _WDH.launch_hold()
    except Exception:  # noqa: BLE001
        hold = "unreadable"
    boxes = (_load(LIVE / "system_tracker.json", {}) or {}).get("boxes") or {}
    rr = _load(LIVE / "rules_of_record.json", None)
    pending = (rr.get("pending") if isinstance(rr, dict) else None)
    store, causes = _SS.evaluate(now, boxes, pending, _load(LIVE / "outside_services.json", None), _load(SOP_STORE, {}) or {}, hold)
    if not dry:
        _save(SOP_STORE, store)
    return causes


def loop_ages(now: datetime) -> dict:
    """Hours since each loop last got fresh data (None = unreadable)."""
    def hours(iso):
        try:
            t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
            return round((now - t).total_seconds() / 3600, 1)
        except (TypeError, ValueError):
            return None
    out = {}
    try:   # positioning: the newest day with a profile-visit read (steer gauge)
        import steer as _ST
        days = [g["day"] for g in (_ST.view().get("gauge") or []) if g.get("profile_visits") is not None]
        out["positioning"] = hours(max(days) + "T23:59:00+07:00") if days else 999.0
    except Exception:  # noqa: BLE001
        out["positioning"] = None
    try:   # content: the newest Reel posted on any account
        import conquer_view as CV
        n24, _ = CV._feeds_posted(now - timedelta(hours=30), now)
        out["content"] = 0.0 if n24 else 31.0
    except Exception:  # noqa: BLE001
        out["content"] = None
    sh = _load(LIVE / "sale_health.json", None) or _load(LIVE / "stacked_net.json", None) or {}
    out["money"] = hours(sh.get("read_at") or sh.get("at")) if isinstance(sh, dict) else None
    try:   # sources: the newest judged source read
        fit = (_load(LIVE / "source_video_fit.json", {}) or {}).get("records") or {}
        newest = max((str(r.get("judged_at") or "") for r in fit.values() if isinstance(r, dict)), default="")
        out["sources"] = hours(newest) if newest else None
    except Exception:  # noqa: BLE001
        out["sources"] = None
    return out


# ---------------------------------------------------------------- ap1128 (Tasks 0.4 + 0.5): stale work and the nightly run
# Read-only over existing records. Each is ONE cause with a count (never one row per item). DISPLAY_ONLY: shown on the Doctor fold and
# the pipeline card, but route() never wakes a bot, opens a card or adds them to the overdue COS card, and no HUD text is pushed.
# Switching them to act = set DISPLAY_ONLY False (a change in what the machine does: Vincent's word first).
DISPLAY_ONLY = True
HOLD_H, HANDOFF_H, ACKED_H, NIGHTLY_STALE_H = 48, 24, 6, 36
NIGHTLY_STEP = {"candidates": "creator candidate scores", "map": "market map", "scores": "market scores", "desires": "desire map",
                "bot_names": "group names", "our_proof": "our proof", "conquest": "conquest grid", "traits": "look trait weights",
                "radar": "trend radar", "preflight": "pre-flight check", "reels": "Reel fingerprints"}


def _many(n: int, one: str, more: str) -> str:
    return f"{n} {one if n == 1 else more}"


def _display(cid: str, station: str, owner: str, n: int, oldest_h: float, label: str, fix: str, refs=(), sample: str = "") -> dict:
    return {"id": cid, "station": station, "owner": owner, "recheck": None, "model": "M1", "n": int(n), "oldest_h": int(round(oldest_h)),
            "label": label, "fix": fix, "refs": [str(r) for r in list(refs)[:20]], "sample": str(sample)[:300], "holders": [],
            "display": DISPLAY_ONLY}


def hold_causes(ap, now: datetime) -> list[dict]:
    """Reels waiting to post for more than HOLD_H, aged from the first waiting_at autopost keeps (its record, its fact). A Reel rejected in
    Review is not a hold (it never posts). A hold with no recorded start is counted aside (no_age), never given a guessed age."""
    if not isinstance(ap, dict):
        return []
    last = ap.get("last") if isinstance(ap.get("last"), dict) else ap
    rvs = ap.get("rvs") if isinstance(ap.get("rvs"), dict) else {}
    old, no_age = [], 0
    for w in (last or {}).get("waiting") or []:
        if not isinstance(w, dict) or re.search(r"rejected in Review", str(w.get("why") or ""), re.I):
            continue
        at = (rvs.get(w.get("rv_id")) or {}).get("waiting_at") if isinstance(rvs.get(w.get("rv_id")), dict) else None
        if not at:
            no_age += 1
            continue
        h = _age_h(at, now)
        if h > HOLD_H:
            old.append((h, w.get("rv_id"), str(w.get("reason") or "other")))   # ap1128 O: its one reason (autopost's)
    if not old:
        return []
    old.sort(key=lambda t: -t[0])
    reasons: dict = {}
    for _h, _r, why in old:
        reasons[why] = reasons.get(why, 0) + 1
    c = _display("hold_48h", "posted", "chief", len(old), old[0][0], _many(len(old), "Reel", "Reels") + " waiting to post for more than 2 days",
                 "clear each hold or take the Reel off the list", [r for _, r, _w in old],
                 "by reason: " + ", ".join(f"{k} {n}" for k, n in sorted(reasons.items(), key=lambda t: (-t[1], t[0]))))
    c["no_age"] = no_age
    c["reasons"] = reasons
    c["per_reel"] = [{"rv_id": r, "reason": why, "age_h": int(round(h))} for h, r, why in old[:20]]
    return [c]


# ap1128 builder O: the Analyst's service time, the ack timeout's failures and the Analyst asks that need a person (display-only)
def analyst_wait_causes(ap, now: datetime) -> list[dict]:
    """Reels the Analyst was asked about longer ago than autopost's service time (analyst_waits[].over_service_time, its flag)."""
    last = (ap.get("last") if isinstance(ap.get("last"), dict) else ap) if isinstance(ap, dict) else None
    rows = [w for w in (last or {}).get("analyst_waits") or [] if isinstance(w, dict) and w.get("over_service_time") is True]
    if not rows:
        return []
    def _h(w):
        try:
            return float(w.get("age_h")) if w.get("age_h") is not None else _age_h(w.get("asked_at"), now)
        except (TypeError, ValueError):
            return 0.0
    rows.sort(key=lambda w: -_h(w))
    svc = next((w.get("service_h") for w in rows if w.get("service_h")), 12)
    sample = "; ".join(f"{w.get('rv_id')}: {w.get('reason') or 'Analyst'}, asked {int(round(_h(w)))} h ago, last answer "
                       f"{w.get('wake_state') or 'none'}" + (f" ({str(w.get('bot_answer'))[:60]})" if w.get("bot_answer") else "")
                       for w in rows[:6])
    return [_display("analyst_over_service", "posted", "chief", len(rows), _h(rows[0]),
                     _many(len(rows), "Reel", "Reels") + f" waiting on the Analyst for more than {int(svc)} hours",
                     "check the Analyst's answers; a second ask goes out once, then a person decides", [w.get("rv_id") for w in rows], sample)]


def money_compare_causes(cmp, now: datetime) -> list[dict]:
    """ap1128 Q: ONE display-only cause when stacked_net.compare() (builder J) says the old click model (net_attribution) and
    stacked_net (the money truth, owner D3) differ by more than 10% on the traced NET. Nothing to compare (a record missing) = no
    cause. Label and fix carry no numbers (Elle reads the same Doctor picture); the amounts are in sample only, which the shared
    picture (game_events.doctor_view) leaves out."""
    if not isinstance(cmp, dict) or not cmp.get("over_10pct") or cmp.get("missing"):
        return []
    t = cmp.get("traced") if isinstance(cmp.get("traced"), dict) else {}
    if t.get("stacked_net") is None or t.get("net_attribution") is None:
        return []
    rows = [r for r in cmp.get("by_account") or [] if isinstance(r, dict) and r.get("account_id")][:3]
    def _usd(v):
        try:
            return f"${float(v):,.2f}"
        except (TypeError, ValueError):
            return "not read"
    sample = (f"traced NET: Stacked signups {_usd(t.get('stacked_net'))} vs old click model {_usd(t.get('net_attribution'))} "
              f"({t.get('diff_pct')}% apart); the truth is Stacked signups (owner D3)"
              + ("; biggest gaps: " + ", ".join(f"{r['account_id']} {_usd(r.get('diff'))}" for r in rows) if rows else ""))
    return [_display("money_disagree", "plan", "chief", 1, 0,
                     "the two money records disagree: the old click model and Stacked signups",
                     "trust Stacked signups; check which accounts differ before the old click model is turned off",
                     [r["account_id"] for r in rows], sample)]


def wake_miss_causes(wi, now: datetime) -> list[dict]:
    """Two causes from core/wake_dispatch's own records (read only): items the ack timeout failed or listed for a person
    (state failed + cause ack_timeout, ack_timeout.person_list), and Analyst post-gate asks that need a person
    (analyst_reask.person_list: asked twice with no read, read under the bar, a job running)."""
    if not isinstance(wi, dict):
        return []
    items = wi.get("items") if isinstance(wi.get("items"), dict) else {}
    out = []
    failed = [(i, it) for i, it in items.items() if isinstance(it, dict) and it.get("cause") == "ack_timeout" and it.get("state") == "failed"]
    at = wi.get("ack_timeout") if isinstance(wi.get("ack_timeout"), dict) else {}
    person = [r for r in at.get("person_list") or [] if isinstance(r, dict) and isinstance(items.get(r.get("id")), dict)
              and items[r["id"]].get("state") not in ("done", "cancelled")]
    ages = [_age_h(it.get("blocked_at"), now) for _i, it in failed if it.get("blocked_at")]
    ages += [float(r.get("acked_h") or 0) for r in person]
    if failed or person:
        bots: dict = {}
        for _i, it in failed:
            bots[str(it.get("bot") or "unknown")] = bots.get(str(it.get("bot") or "unknown"), 0) + 1
        out.append(_display("wake_ack_timeout", "plan", "chief", len(failed) + len(person), max(ages or [0]),
                            _many(len(failed) + len(person), "bot job", "bot jobs") + " the wake timer stopped asking about",
                            "a person closes or redoes each one", [i for i, _ in failed] + [r.get("id") for r in person],
                            f"failed {len(failed)} (asked twice, no result); job running {len(person)} (never asked again)"
                            + (" · by bot: " + ", ".join(f"{b} {n}" for b, n in sorted(bots.items(), key=lambda t: -t[1])) if bots else "")))
    ar = wi.get("analyst_reask") if isinstance(wi.get("analyst_reask"), dict) else {}
    rows = [r for r in ar.get("person_list") or [] if isinstance(r, dict) and r.get("rv_id")]
    if rows:
        rows.sort(key=lambda r: -_age_h(r.get("at"), now))
        kinds = {"analyst_second_miss": "asked twice", "analyst_under_bar": "under the bar", "analyst_job_running": "job running"}
        cnt = {v: sum(1 for r in rows if r.get("cause") == k) for k, v in kinds.items()}
        out.append(_display("analyst_second_miss", "posted", "chief", len(rows), _age_h(rows[0].get("at"), now),
                            _many(len(rows), "Reel", "Reels") + " waiting on the Analyst " + ("needs" if len(rows) == 1 else "need") + " a person",
                            "decide each one: remake, drop, or read it yourself", [r["rv_id"] for r in rows],
                            ", ".join(f"{k} {n}" for k, n in cnt.items()) + " · " + "; ".join(f"{r['rv_id']}: {r.get('why')}" for r in rows[:4])))
    return out


def handoff_rows(uri: str = QUEUE_URI) -> list:
    """Pending bridge hand-offs (job, reel, status, created_at), read-only; [] when the queue or table can't be read."""
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            return con.execute("select job_id, reel, status, created_at from handoffs where status = 'pending'").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def handoff_causes(rows, now: datetime, skip_jobs=()) -> list[dict]:
    """Bridge hand-off rows still "pending" after HANDOFF_H. fixes2-1130: rows of a finished Reel render (`skip_jobs`) are judged by
    their CARD in render_causes instead: the hand-off rescue attaches straight to the card and never changes the bridge row, so 4 of
    the 12 rows counted on Nov 30 were Reels already on their card, and 6 were carousel slides, not Reels."""
    old = []
    skip = set(skip_jobs or ())
    for r in rows or []:
        try:
            job, reel, status, created = r[0], r[1], r[2], float(r[3] or 0)
        except (TypeError, ValueError, IndexError):
            continue
        if job in skip:
            continue
        h = (now.timestamp() - created) / 3600
        if status == "pending" and created and h > HANDOFF_H:
            old.append((h, f"{job}:{reel}"))
    if not old:
        return []
    old.sort(key=lambda t: -t[0])
    return [_display("handoff_24h", "review", "code", len(old), old[0][0],
                     _many(len(old), "hand-off", "hand-offs") + " (Reels or carousel slides) waiting more than a day, with no finished video",
                     "find why the hand-off rescue skips them", [r for _, r in old])]


# ---- fixes2-1130 item 1: a finished render whose video never reached its card -------------------------------------------------
# MEASURED Nov 30 (/root/ap1129/AUDIT_ENG/fixes2/1_handoff/trace2.json): of 96 Reel jobs with a final video in 30 days, 90 reached
# their card and 5 were replaced by a later render; the audit's "85 -> 43" counted bridge rows marked attached, but the rescue
# attaches to the card itself (41 of 83, median 2.5 h after the job). So the truth is on the card: this check reads the card.
RENDER_DAYS = 21   # the hand-off rescue's own look-back (handoff_rescue.DAYS / STUCK_DAYS)


def render_rows(uri: str = QUEUE_URI, days: int = RENDER_DAYS, now: datetime | None = None) -> list[dict]:
    """Reel jobs with a final video in the last `days`, completed or BLOCKED after the render: [{job, ec, rv, url, done, blocked}];
    read only, [] when the queue can't be read. MEASURED Nov 30: 3 paid renders (EC41, C1 EC03, EC-DRAFT-4F7B2C38F4) finished and
    then their job was blocked because the attach was refused (a rule-note check, a stale first-frame audit, a host fault); the
    hand-off rescue reads only completed (and caption-blocked) jobs, so nothing showed them."""
    import time as _t
    import handoff_rescue as _HR
    cut = (now.timestamp() if now else _t.time()) - days * 86400
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            hand = {r[0]: r[1] for r in con.execute("select job_id, ec_card from handoffs")}
            out = []
            for job, upd, st, res in con.execute("select job_id, updated_at, state, result from jobs where state in ('completed', 'blocked') "
                                                 "and created_at > ? and job_id not like '%-img-%'", (cut,)).fetchall():
                last = _HR._video_master(con, job)
                if not last:
                    continue
                why = ""
                if st == "blocked":
                    try:
                        why = str((json.loads(res or "{}") or {}).get("details") or "")
                    except (ValueError, AttributeError):
                        why = str(res or "")
                ec = str(hand.get(job) or last.get("ec_card") or last.get("ec_id") or "").split("·")[0]
                out.append({"job": job, "ec": ec, "rv": str(last.get("rv_id") or ""), "url": str(last["url"]), "done": float(upd or 0),
                            "blocked": why[:70] if st == "blocked" else None})
            return out
        finally:
            con.close()
    except sqlite3.Error:
        return []


def _card_links(card: dict) -> list[tuple]:
    """(version id, link, put-on time) for every output a card's versions carry now or carried before (output_history)."""
    out = []
    for v in (card or {}).get("variants") or []:
        if not isinstance(v, dict):
            continue
        hist = [h for h in v.get("output_history") or [] if isinstance(h, dict)]
        seq = [h.get("output") for h in hist] + [v.get("output")]
        # a history entry was put on before it was replaced: its time is the replaced_at of the entry before it, else unknown
        times = ([None] + [h.get("replaced_at") for h in hist[:-1]] if hist else []) + [v.get("completed_at")]
        for link, at in zip(seq, times):
            if link:
                try:
                    t = datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp() if at else None
                except ValueError:
                    t = None
                out.append((v.get("id"), str(link), t))
    return out


def _worker_shas(job: str, work: Path | None = None) -> set:
    """sha256[:32] of the worker's output files for this job (reel_workspace.store_local_media names a stored copy this way)."""
    import hashlib
    base = (work or Path("/home/reels/.dot-bridge/work")) / job / "output"
    out = set()
    try:
        files = [f for f in base.glob("*.mp4") if f.is_file()]
    except OSError:
        return out
    for f in files:
        h = hashlib.sha256()
        try:
            with f.open("rb") as s:
                for ch in iter(lambda: s.read(1 << 20), b""):
                    h.update(ch)
        except OSError:
            continue
        out.add(h.hexdigest()[:32])
    return out


def render_on_card(r: dict, card: dict | None, shas=None) -> str:
    """'reached' (this job's video is or was on the card), 'replaced' (the card got a later output from another render), else why not.
    `shas` = a callable job -> set of worker file sha prefixes, asked only when the names do not match (stored copies are renamed)."""
    if not card:
        return "no card"
    name = r["url"].split("?")[0].rsplit("/", 1)[-1]
    links = _card_links(card)
    has_job = re.compile(re.escape(r["job"]) + r"(?![A-Za-z0-9-])")   # job-...-a3 is not job-...-a3r
    if any(has_job.search(link) or link.split("?")[0].rsplit("/", 1)[-1] == name for _, link, _ in links):
        return "reached"
    stored = [link for _, link, _ in links if "/api/reel-workspace/media/" in link]
    if stored and shas is not None:
        got = shas(r["job"])
        if any(link.rsplit("/", 1)[-1].split(".")[0] in got for link in stored):
            return "reached"
    rv = str(r.get("rv") or "")
    own = {rv, str(card.get("id")) + "-" + rv} & {str(v.get("id")) for v in card.get("variants") or [] if isinstance(v, dict)}
    later = [x for x in links if (not own or x[0] in own)]   # the job's own version when it is known, else any version
    if any(t and r.get("done") and t > r["done"] for _, _, t in later):
        return "replaced"
    vs = [v for v in card.get("variants") or [] if isinstance(v, dict)]
    if any(v.get("published_url") for v in vs):
        return "the card's version is already published: a new version id is needed for this render"
    if any(v.get("output") for v in vs):
        return "the card already carries another video"
    return "not on the card"


def render_causes(renders, cards: dict, now: datetime, hours: float, rescue_done: dict | None = None, shas=None) -> list[dict]:
    """ONE red cause with the job ids: finished renders whose video is not on their card `hours` after the job finished."""
    late, why = [], {}
    for r in renders or []:
        try:
            h = (now.timestamp() - float(r["done"])) / 3600
        except (TypeError, ValueError, KeyError):
            continue
        if h <= hours:
            continue
        st = render_on_card(r, (cards or {}).get(r.get("ec")), shas)
        if st in ("reached", "replaced"):
            continue
        if r.get("blocked") is not None:
            st = "job blocked after the render (" + (r["blocked"] or "no reason") + ")"
        prev = (rescue_done or {}).get(r["job"])
        if isinstance(prev, str) and not re.match(r"\d{4}-\d\d-\d\dT", prev):
            st = f"{st} (hand-off rescue: {prev})"
        late.append((h, r["job"]))
        why[st] = why.get(st, 0) + 1
    if not late:
        return []
    late.sort(key=lambda t: -t[0])
    return [_display("render_no_card", "made", "code", len(late), late[0][0],
                     _many(len(late), "finished Reel", "finished Reels") + f" not on their card {hours:g} h after the render finished",
                     "attach each job's video to its card (or a new version), then this clears", [j for _, j in late],
                     "; ".join(f"{k}: {n}" for k, n in sorted(why.items(), key=lambda t: -t[1])))]


LIGHT_DAYS = 7   # fixes2-1130: the window of the done-without-a-yes and would-hold counts


def no_yes_causes(wi, now: datetime, days: int = LIGHT_DAYS) -> list[dict]:
    """fixes2-1130 item 2: wake items closed "done" in the last `days` although the bot never said yes to its latest wake.
    failroute-1203: only the closes made while wake_done_needs_yes is OFF count. With it ON (since Nov 30 09:26 CET) such a close
    cannot happen (the item stays open, failed + blocked_at); the ones in the window were made before the switch: history, not
    current work, so the cause clears (measured Dec 3: 363 of 364 closed before the switch; the other one is a Market record close,
    which counts as its answer by design, C-LH06)."""
    import wake_dispatch as _WK
    if _WK._needs_yes():
        return []
    items = (wi or {}).get("items") if isinstance(wi, dict) else None
    rows = items.values() if isinstance(items, dict) else items if isinstance(items, list) else []
    hit, bots, kinds = [], {}, {}
    for it in rows:
        if not isinstance(it, dict) or it.get("state") != "done" or _age_h(it.get("done_at"), now) > days * 24:
            continue
        why = _WK.no_yes(it)
        if not why:
            continue
        hit.append((_age_h(it.get("done_at"), now), it.get("id") or it.get("key")))
        b = str(it.get("bot") or "unknown")
        bots[b] = bots.get(b, 0) + 1
        k = "negative answer" if why.startswith("answered ") else why
        kinds[k] = kinds.get(k, 0) + 1
    if not hit:
        return []
    hit.sort(key=lambda t: -t[0])
    return [_display("wake_done_no_yes", "plan", "chief", len(hit), hit[0][0],
                     _many(len(hit), "bot job", "bot jobs") + f" marked done in {days} days without the bot saying it was done",
                     "read each one: done, or open again (the switch wake_done_needs_yes keeps them open)", [r for _, r in hit if r],
                     "by bot: " + ", ".join(f"{b} {n}" for b, n in sorted(bots.items(), key=lambda t: -t[1]))
                     + " · " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda t: -t[1])))]


def repeat_fail_causes(sp) -> list[dict]:
    """fixes2-1130 item 3: render compares held after the same failure repeat_fail_n times (state/source_packs.json compare_fails)."""
    rows = [(k, r) for k, r in ((sp or {}).get("compare_fails") or {}).items() if isinstance(r, dict) and r.get("held")]
    if not rows:
        return []
    causes = {}
    for _, r in rows:
        c = str(r.get("cause") or "")[:80]
        causes[c] = causes.get(c, 0) + 1
    return [_display("repeat_fail", "made", "code", len(rows), 0,
                     _many(len(rows), "Reel check", "Reel checks") + " stopped after failing the same way again and again",
                     "fix the cause on each card (often the card carries a page, not the video); a new output is tried again",
                     [k.split("|")[0] for k, _ in rows], "; ".join(f"{c}: {n}" for c, n in causes.items()))]


def would_hold_causes(hf, now: datetime, days: int = LIGHT_DAYS) -> list[dict]:
    """fixes2-1130 item 3: video rows that went on with an "unverified" pre-render check (switch off) in the last `days`."""
    recs = (hf or {}).get("records") or {}
    rows = [(k, r) for k, r in recs.items() if isinstance(r, dict) and isinstance(r.get("prerender_would_hold"), dict)
            and _age_h(r["prerender_would_hold"].get("at"), now) <= days * 24]
    if not rows:
        return []
    ages = [_age_h(r["prerender_would_hold"].get("at"), now) for _, r in rows]
    return [_display("prerender_would_hold", "made", "code", len(rows), max(ages),
                     _many(len(rows), "video went", "videos went") + f" to a paid render in {days} days with the free pre-render check"
                     " unable to verify the first frame",
                     "Vincent decides: switch prerender_unverified_holds on (holds them for a person) or keep counting",
                     [k for k, _ in rows], "")]


def factory_light_causes(now: datetime) -> list[dict]:
    """The three fixes2-1130 counts on the live records (none in a stub run)."""
    if Path(OUT).parent.resolve() != LIVE.resolve():
        return []
    out = []
    for fn, src in ((lambda x: no_yes_causes(x, now), "wake_items.json"), (repeat_fail_causes, "source_packs.json"),
                    (lambda x: would_hold_causes(x, now), "higgsfield_step.json")):
        try:
            out += fn(_load(LIVE / src, {}) or {})
        except Exception as exc:  # noqa: BLE001  one broken count never hides the others
            print("factory light", src, "failed:", type(exc).__name__, str(exc)[:160])
    return out


def render_check(now: datetime) -> tuple[list[dict], set]:
    """(causes, the job ids judged here) on the live records; the setting render_handoff_h (core/factory_settings)."""
    import factory_settings as _FS
    if Path(OUT).parent.resolve() != LIVE.resolve():   # a stub run (test / temp copy) gets no live facts, as watch_causes
        return [], set()
    renders = render_rows(now=now)
    cards = {c.get("id"): c for c in (_load(LIVE / "episode_cards.json", {}) or {}).get("cards") or [] if isinstance(c, dict)}
    done = (_load(LIVE / "handoff_rescue.json", {}) or {}).get("done") or {}
    return (render_causes(renders, cards, now, float(_FS.get("render_handoff_h")), done, _worker_shas),
            {r["job"] for r in renders})


def wake_causes(wi, now: datetime) -> list[dict]:
    """Wake items a bot acked more than ACKED_H ago that have no result yet (state still acked, no done_at)."""
    items = (wi or {}).get("items") if isinstance(wi, dict) else None
    rows = items.values() if isinstance(items, dict) else items if isinstance(items, list) else []
    old, bots = [], {}
    for it in rows:
        if not isinstance(it, dict) or it.get("state") != "acked" or it.get("done_at") or not it.get("acked_at"):
            continue
        h = _age_h(it["acked_at"], now)
        if h > ACKED_H:
            old.append((h, it.get("id") or it.get("key")))
            b = str(it.get("bot") or "unknown")
            bots[b] = bots.get(b, 0) + 1
    if not old:
        return []
    old.sort(key=lambda t: -t[0])
    return [_display("wake_acked_6h", "plan", "chief", len(old), old[0][0],
                     _many(len(old), "bot job", "bot jobs") + " started more than 6 hours ago with no result",
                     "close or redo each one", [r for _, r in old if r],
                     "by bot: " + ", ".join(f"{b} {n}" for b, n in sorted(bots.items(), key=lambda t: -t[1])))]


def nightly_causes(rec, now: datetime) -> list[dict]:
    """Any `<step>_error` in the nightly market run's record = ONE cause naming the steps; no finished run in NIGHTLY_STALE_H = another.
    No record yet = no cause (the first nightly after this change writes it)."""
    if not isinstance(rec, dict) or not rec.get("at"):
        return []
    res = rec.get("result") if isinstance(rec.get("result"), dict) else {}
    errs = dict(rec.get("errors")) if isinstance(rec.get("errors"), dict) else {}
    for k, v in res.items():
        if str(k).endswith("_error"):
            errs.setdefault(str(k)[:-len("_error")], v)
    age = _age_h(rec["at"], now)
    out = []
    if errs:
        steps = sorted(errs)
        names = [NIGHTLY_STEP.get(s) or s.replace("_", " ") for s in steps]
        out.append(_display("nightly_failed", "sources", "code", len(steps), age, "the nightly market run failed at: " + ", ".join(names),
                            "fix the failed step; its output stays old until a clean run", [],
                            "; ".join(f"{s}: {errs[s]}" for s in steps)))
    if age > NIGHTLY_STALE_H:
        out.append(_display("nightly_stale", "sources", "code", 1, age, f"the nightly market run has not finished in {int(round(age))} hours",
                            "check the nightly market job"))
    return out


def stale_inputs() -> tuple:
    return _load(LIVE / "autopost.json", {}) or {}, _load(LIVE / "wake_items.json", {}) or {}, handoff_rows()


def nightly_record():
    return _load(LIVE / "fingerprints" / "nightly_last.json", None)


def goal_causes(now: datetime) -> list[dict]:
    """The goal loop's own stuck points (core/goal_loop.doctor_causes on its store)."""
    import goal_loop as GL
    return GL.doctor_causes(_load(GL.STORE, {}) or {}, now)


def watch_causes(now: datetime, dry: bool = False) -> list[dict]:
    """ap1129 W: the watchdog's causes (core/watchdog.doctor_causes); a broken watchdog never stops the doctor. The watchdog reads
    the LIVE records, so a doctor run whose output is sent elsewhere (a test, a temp copy) gets none (no live facts in a stub run)."""
    if Path(OUT).parent.resolve() != LIVE.resolve():
        return []
    try:
        import watchdog as _WD
        return list(_WD.doctor_causes(now=now, dry=dry) or [])
    except Exception as exc:  # noqa: BLE001
        print("watchdog failed:", type(exc).__name__, str(exc)[:160])
        return []


def eng_sync(causes: list[dict], now: datetime, dry: bool = False):
    """ap1129 ENG: hand the run's causes to core/eng_loop.sync (sort retry / recipe / engineer, one ticket per engineering fault,
    owner cards once through this doctor's card path). A broken eng_loop never stops the doctor; a doctor run whose output is sent
    elsewhere (a test, a temp copy) never touches the live loop (same guard as watch_causes)."""
    if Path(OUT).parent.resolve() != LIVE.resolve():
        return None
    try:
        import eng_loop as _EL
        return _EL.sync(list(causes or []), now=now, dry=dry, card=_live_fns(dry)["card"])
    except Exception as exc:  # noqa: BLE001
        print("eng_loop failed:", type(exc).__name__, str(exc)[:160])
        return None


# ---------------------------------------------------------------- lights2-1202
BOTTLENECK_STALE_H = 3   # the goal loop's own STALE_H: an older picture gives no order, so it names no bottleneck either


def bottleneck_from(gl: dict, now: datetime) -> dict:
    """C-LH05 (decision A35: "One bottleneck for every screen: the doctor names the first step under plan, upstream first; screens read
    that one field"). Pure. The mark is the bird's-eye picture's ONE tightest step (core/birdseye.chain: walk upstream to downstream,
    the first block behind plan; inside the Reels block the lowest pass share), which the goal loop already orders on and keeps per model
    in state/goal_loop.json models[mid].tight. Launch is Scarlett's line: the first model with a mark is the one named; every model's
    mark is listed. No mark, or one older than BOTTLENECK_STALE_H = step None with the reason (never a guessed step)."""
    rows = {}
    for mid, m in sorted(((gl or {}).get("models") or {}).items()):
        t = (m or {}).get("tight") if isinstance(m, dict) else None
        if not isinstance(t, dict) or not t.get("step"):
            continue
        h = _age_h(t.get("at"), now) if t.get("at") else None
        rows[mid] = {"model": mid, "name": t.get("name") or mid, "step": t.get("step"), "title": t.get("title"), "text": t.get("text"),
                     "at": t.get("at"), "fresh": h is not None and h <= BOTTLENECK_STALE_H}
    first = next(iter(rows.values()), None)
    if not first:
        return {"step": None, "why": "the goal loop has not recorded a tightest step yet", "models": {}}
    if not first["fresh"]:
        return {**first, "step": None, "stale_step": first["step"],
                "why": f"the tightest-step mark is older than {BOTTLENECK_STALE_H} h (the bird's-eye picture stopped)", "models": rows}
    return {**first, "models": rows}


FOLD_DAYS = 14   # decision A36


def red_list(causes: list, now: datetime, days: int = FOLD_DAYS) -> list:
    """C-LH31 (decision A36: "Reds older than 14 days fold into one 'known since' row on the red lists (never on the map); still red,
    owners kept"). Pure. Open (not cleared) causes first seen within `days` stay their own row; older ones become ONE row that keeps
    their ids and owners. doctor.json causes (what the map reads) are unchanged."""
    new, old = [], []
    for c in causes or []:
        if not isinstance(c, dict) or c.get("cleared"):
            continue
        fs = c.get("first_seen")
        (old if fs and _age_h(fs, now) > days * 24 else new).append(c)
    rows = [{"id": c.get("id"), "model": c.get("model"), "label": c.get("label"), "owner": c.get("owner"), "n": c.get("n"),
             "first_seen": c.get("first_seen"), "level": c.get("level")} for c in new]
    if old:
        since = min(str(c.get("first_seen")) for c in old)
        rows.append({"id": "known_since", "fold": True, "label": f"{_many(len(old), 'known red', 'known reds')} since {since[:10]}",
                     "owners": sorted({str(c.get("owner")) for c in old}), "ids": [c.get("id") for c in old], "first_seen": since,
                     "n": sum(int(c.get("n") or 0) for c in old)})
    return rows


TRACKER_STALE_H = 0.5   # the tracker runs every 5 min (reels-system-tracker.timer); 30 min without a snapshot = stopped


def tracker_watch(snap, now: datetime) -> list[dict]:
    """C-LH10 (Vincent Nov 28 "how do we make it anti fraggile and bulletproof"): pure. The System Tracker's snapshot missing or older
    than TRACKER_STALE_H = one code cause (one Fix-with-Claude card a day on the doctor's path). The tracker's "doctor" box reads
    doctor.json "at" the same way, so either one stopping is seen by the other."""
    at = (snap or {}).get("generated_at") if isinstance(snap, dict) else None
    h = _age_h(at, now) if at else None
    if h is not None and h <= TRACKER_STALE_H:
        return []
    label = ("the System Tracker has written no snapshot" if h is None else
             f"the System Tracker stopped: last snapshot {int(round(h * 60))} min ago")
    return [{"id": "tracker_stale", "station": "plan", "owner": "code", "recheck": None, "model": "M1", "n": 1, "oldest_h": int(round(h or 0)),
             "label": label, "fix": "check reels-system-tracker.timer and its journal", "refs": [], "sample": "", "holders": []}]


def silent_causes(now: datetime) -> list[dict]:
    """lights2-1202 SIM-5: core/silent_faults.doctor_causes on the live records (display causes); a stub run gets none; a broken
    check is said as one cause, never silent."""
    if Path(OUT).parent.resolve() != LIVE.resolve():
        return []
    try:
        import silent_faults as SF
        return SF.doctor_causes(SF.live_inputs(now), now)
    except Exception as exc:  # noqa: BLE001
        print("silent faults failed:", type(exc).__name__, str(exc)[:160])
        return [_display("sim5_error", "plan", "code", 1, 0, "the silent-fault checks could not run",
                         "read the doctor journal line 'silent faults failed'", [], f"{type(exc).__name__}: {str(exc)[:200]}")]


def tracker_watch_causes(now: datetime) -> list[dict]:
    if Path(OUT).parent.resolve() != LIVE.resolve():   # a stub run gets no live facts (same guard as watch_causes)
        return []
    return tracker_watch(_load(LIVE / "system_tracker.json", None), now)


def current() -> list[dict]:
    """The stored causes (for the game feed / bird's-eye); [] when the doctor has not run."""
    return list((_load(OUT, {}) or {}).get("causes") or [])


# ------------------------------------------------------------------ imperium-1207: Stimulus DNA regression & mutation diagnosis
def diagnose_stimulus_versions(
    versions: list[dict],
    *,
    fmt: str = "",
    desire: str = "",
    heuristics: list[str] | str | None = None,
    us_scene: str = "",
    outfit: str = "",
    target: float = 30.0,
    metric_key: str = "us_pct",
    min_reach: int = 0,
) -> dict:
    """Deterministic Darwinian diagnosis: encode_genotype + modification_level + V(x) < V(x-1) check_regression."""
    import sys as _sys
    _cdir = str(Path(__file__).resolve().parent)
    if _cdir not in _sys.path:
        _sys.path.insert(0, _cdir)
    import stimulus_dna as _SD

    genotype = _SD.encode_genotype(fmt, desire, us_scene=us_scene, outfit=outfit)
    reg = _SD.check_regression(versions or [], metric_key=metric_key, min_reach=min_reach)
    latest_val = None
    for v in reversed(versions or []):
        if isinstance(v, dict) and v.get(metric_key) is not None:
            try:
                latest_val = float(v[metric_key])
                break
            except (TypeError, ValueError):
                pass
    mod = _SD.modification_level(latest_val, target)
    if reg.get("backtrack"):
        action = (
            f"BACKTRACK to {reg.get('revert_to')} and forbid axis '{reg.get('forbid_axis')}' "
            f"({mod['level']} modification: {mod['action_rule']})"
        )
    else:
        action = mod["action_rule"]
    return {
        "genotype": genotype,
        "modification": mod,
        "regression": reg,
        "action": action,
    }


def stimulus_regression_causes(
    cards_doc: dict | None = None,
    now: str | None = None,
    *,
    target_us: float = 30.0,
    min_reach: int = 0,
) -> list[dict]:
    """Scan verdict cards per (account, lane) for V(x) < V(x-1) regressions using core/stimulus_dna.py."""
    if cards_doc is None:
        try:
            import judge as _J
            cards_doc = _J.load_cards()
        except Exception:  # noqa: BLE001
            cards_doc = {"cards": {}}
    cards = (cards_doc or {}).get("cards") or {}
    grouped: dict[tuple[str, str], list[dict]] = {}
    for tid, c in cards.items():
        if not isinstance(c, dict):
            continue
        lane = str(c.get("lane") or "").strip()
        acct = str(c.get("account") or c.get("profile_id") or "").strip()
        if not lane or not acct:
            continue
        grouped.setdefault((acct, lane), []).append({**c, "_tid": tid})

    out: list[dict] = []
    for (acct, lane), items in sorted(grouped.items()):
        items.sort(key=lambda x: str(x.get("decided_at") or x.get("_tid") or ""))
        if len(items) < 2:
            continue
        versions = []
        for idx, it in enumerate(items, 1):
            nums = it.get("numbers") or {}
            versions.append({
                "version": str(it.get("test_id") or it.get("_tid") or f"V{idx}"),
                "us_pct": nums.get("us_pct"),
                "reach": nums.get("reach") or 0,
                "changed_axis": it.get("changed_axis") or it.get("look") or it.get("stage") or f"step_{idx}",
            })
        last = items[-1]
        diag = diagnose_stimulus_versions(
            versions,
            fmt=str(last.get("format") or lane),
            desire=str(last.get("desire") or lane),
            heuristics=last.get("heuristics") or [],
            us_scene=str(last.get("us_scene") or ""),
            outfit=str(last.get("outfit") or ""),
            target=target_us,
            metric_key="us_pct",
            min_reach=min_reach,
        )
        reg = diag["regression"]
        if reg.get("backtrack"):
            mod = diag["modification"]
            cid = f"stimulus_regression_{acct}_{lane}".lower().replace(" ", "_")
            row = _display(
                cid,
                "tests",
                "Strategist",
                len(versions),
                0.0,
                f"stimulus regression on {acct}/{lane}: V(x) < V(x-1) ({f"delta={reg.get('delta')}, revert_to={reg.get('revert_to')}, forbid={reg.get('forbid_axis')}"})",
                diag["action"],
                [v["version"] for v in versions[-2:]],
                f"dna={diag['genotype']['dna_id']} mod={mod['level']} revert_to={reg.get('revert_to')} forbid={reg.get('forbid_axis')}",
            )
            row["stimulus_dna"] = diag
            out.append(row)
    return out


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv)
    for c in r["causes"]:
        print(f"{c['station']:7} {c['model']} {c['id']:22} n={c['n']:3} oldest={c['oldest_h']}h owner={c['owner']} cleared={c.get('cleared')}")
    print("actions:", r["actions"])
