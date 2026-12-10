"""PLAN_ROW: the planner bots write their stage plans onto the Test timeline + Calendar (PC Claude 2026-11-08, [plans-1108]).

Owner words, Vincent 2026-11-08 ~13:15 ICT: "i want an agent to plan qualifcations ( Rosie ) , and whoever plan Stage a ( strategiet?) ,
and Stage B productions as well"; ~13:20 "it need to show up onto calendar and timeline sync the timeline and calendar".
Rule R-STAGE-PLANNERS: Qualification = Rosie, Stage A = Strategist, Production / Stage B = the COS (bot id chief).

WRITE (no model call, no re-pin): one line per row anywhere in a wake_ack note (ops_update wake_ack), read every 5 min
(reels-plan-rows.timer, like PLAN_TIMES / SOP_TICK):

  PLAN_ROW <stage> <account|-> <YYYY-MM-DD|none|cancel> [end=YYYY-MM-DD] [cluster=Cx] [ref=<your key>] [notes=<text>]

  stage    qualification | stage_a | production | stage_b
  account  ig_18 | IG18 | @scarlett_1_rosie | - (no account; production rows by cluster / batch, then give ref=)
  date     the planned start (Qualification / Stage A: the Test's start; production: the half-week window start)
           none   = "I looked, nothing to plan yet" (shows on that account's estimate and counts as your refresh)
           cancel = remove your row for that account + stage (+ ref)
  end=     optional decision date / window end (else the default clock: prep 2 d, posting 1 d, read 48 h)
  notes=   free text to the end of the line (what it waits on, who does what)
  One row per planner + stage + account (+ ref): sending the line again MOVES the row (never a duplicate). Lines from a bot that
  does not plan that stage are refused (logged with the reason). A plan row is pencil: it never creates a Test, schedules a Reel,
  wakes or messages anyone; once the real Test is open its clock replaces the row.

READ BACK: state/plan_rows.json (synced to HoleBot Shared/holefm-sync/state/plan_rows.json): every saved / refused line with the
reason, and per planner its rows + the system estimates still waiting for its plan ("todo").
REMINDERS (no wake_* edits, caps unchanged): a planner with nothing written in its cycle gets ONE one-off wake per slot
(core/sensors_watch.oneoff, key plan-rows-<bot>-<date>): Rosie daily 21:00 ICT, Strategist Mon + Thu 23:30 ICT, COS Mon + Thu 06:15 ICT (plan due 05:00, before the 07:00 batch);
a saved line closes it.
PYTHON (other server flows, e.g. Rosie's daily qualification flow): upsert(bot, stage, account, start, ...), checked(...), cancel(...).
CLI: python -m core.plan_rows apply | show | parse "<line>" | log "<line>" --bot rosie [--dry] | remind [--dry]
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
import plan_feed as PF  # noqa: E402

STATE = ROOT / "state"
WAKE = STATE / "wake_items.json"
LOG = PF.ROWS_LOG
LOCK = STATE / ".plan_rows.lock"
ONEOFF = STATE / "wake_oneoff.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
FORMAT = "PLAN_ROW <qualification|stage_a|production|stage_b> <account|-> <YYYY-MM-DD|none|cancel> [end=YYYY-MM-DD] [cluster=Cx] [ref=key] [notes=text]"
STAGE = {"qualification": "account_qualification", "qual": "account_qualification", "account_qualification": "account_qualification",
         "stage_a": "stage_a", "stagea": "stage_a", "stage-a": "stage_a", "production": "production", "prod": "production",
         "stage_b": "stage_b", "stageb": "stage_b", "stage-b": "stage_b"}
# judge-1203 part 6 (Vincent Dec 2 "COS plan the batch thats dumb"): the COS is out of Production planning; code plans the batch
# (core/prod_planner) and the Strategist sets each lane's volume (LANE_VOLUME lines, read below)
WHO = {"account_qualification": {"rosie"}, "stage_a": {"strategist"}, "production": {"strategist"}, "stage_b": {"strategist"}}
KEYS = ("end", "cluster", "ref", "notes", "title")
RX = re.compile(r"PLAN_ROW[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\S+)([^\n]*)", re.I)
KV = re.compile(r"\b(" + "|".join(KEYS) + r")[ \t]*=[ \t]*(.*?)(?=[ \t]+(?:" + "|".join(KEYS) + r")[ \t]*=|$)", re.I)
LIVE_FROM = datetime(2026, 11, 8, 5, 0, tzinfo=UTC)       # 12:00 ICT Nov 8: acks before the rule went live are not read
REMIND_FROM = datetime(2026, 11, 8, 6, 0, tzinfo=UTC)     # 13:00 ICT Nov 8: no reminder for a slot before the rule went live
GRACE_MIN = {"rosie": 60, "strategist": 90, "chief": 75}
NOTE = {"rosie": ("Plan Qualification: one PLAN_ROW qualification line per account in setup (date, or none + why) in this ack. "
                  "Format: playbook rosie.md 'Plan rows'. Check: holefm-sync/state/plan_rows.json"),
        "strategist": ("Plan Stage A: PLAN_ROW stage_a <account> YYYY-MM-DD cluster=Cx per upcoming Stage A (or none + why) in this ack. "
                       "Format: strategist.md 'Plan rows'."),
        "chief": ("Plan this half-week's production: PLAN_ROW production <account|-> YYYY-MM-DD end=YYYY-MM-DD cluster=Cx ref=<batch id> "
                  "in this ack. Format: chief_of_staff.md 'Plan rows'.")}


class RowError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _log_read() -> dict:
    d = PF._load(LOG, {}) or {}
    d.setdefault("seen", [])
    d.setdefault("log", [])
    d.setdefault("checked", {})
    d.setdefault("reminders", {})
    return d


# ------------------------------------------------------------------------------------------------ parse
def account(tok: str) -> tuple[str | None, str | None]:
    """'ig_18' | 'IG18' | '@scarlett_1_rosie' | '-' -> (profile_id, handle). Archived accounts are refused."""
    t = (tok or "").strip().strip(",;")
    if t in ("-", "none", "no-account"):
        return None, None
    profs = {k: v for k, v in PF._profiles().items() if not v.get("archived")}
    low = t.lower()
    if low in {k.lower() for k in profs}:
        pid = next(k for k in profs if k.lower() == low)
        return pid, PF._handle(profs[pid], pid)
    m = re.fullmatch(r"ig[\s_\-]?(\d+)", low)
    if m and f"ig_{m.group(1)}" in profs:
        pid = f"ig_{m.group(1)}"
        return pid, PF._handle(profs[pid], pid)
    h = low if low.startswith("@") else "@" + low
    for pid, p in profs.items():
        if h in PF.handles_of(p):
            return pid, PF._handle(p, pid)
    if m:   # IG18 written as a label word ("IG18 scarlett_1_rosie")
        for pid, p in profs.items():
            if re.search(rf"\bIG\s?{m.group(1)}\b", str(p.get("label") or ""), re.I):
                return pid, PF._handle(p, pid)
    raise RowError(f"account {tok!r} not found (use ig_18, IG18, @handle or -)")


def _day(tok: str) -> str:
    try:
        return date.fromisoformat(tok.strip()[:10]).isoformat()
    except ValueError:
        raise RowError(f"{tok!r} is not a date (YYYY-MM-DD)") from None


def parse(note: str) -> list[dict]:
    out = []
    for m in RX.finditer(note or ""):
        rec = {"line": m.group(0).strip()[:400]}
        try:
            st = STAGE.get(m.group(1).lower())
            if not st:
                raise RowError(f"stage {m.group(1)!r}: use qualification, stage_a, production or stage_b")
            rec["stage"] = st
            rec["profile_id"], rec["handle"] = account(m.group(2))
            what = m.group(3).lower()
            rec["action"] = what if what in ("none", "cancel") else "set"
            if rec["action"] == "set":
                rec["start"] = _day(m.group(3))
            kv = {k.lower(): v.strip().rstrip(".;|").strip() for k, v in KV.findall(m.group(4))}
            if kv.get("end"):
                rec["end"] = _day(kv["end"])
                if rec.get("start") and rec["end"] < rec["start"]:
                    raise RowError("end is before the start date")
            if kv.get("cluster"):
                if not re.fullmatch(r"[A-Za-z0-9][\w.\-]{0,39}", kv["cluster"]):
                    raise RowError("cluster= is a cluster id like C3")
                rec["cluster"] = kv["cluster"]
            if kv.get("ref"):
                rec["ref"] = kv["ref"][:80]
            rec["notes"] = kv.get("notes", "")[:500] or None
            rec["title"] = kv.get("title", "")[:160] or None
            if rec["action"] == "set" and not rec["profile_id"] and not (rec.get("cluster") or rec.get("ref")):
                raise RowError("a row with no account (-) needs cluster= or ref=")
        except RowError as exc:
            rec["error"] = str(exc)
        out.append(rec)
    return out


# ------------------------------------------------------------------------------------------------ write (through test_timeline.apply)
def _match(plans: list[dict], bot: str, rec: dict) -> dict | None:
    for p in plans:
        if p.get("status") == "cancelled" or p.get("owner") != bot or p.get("stage") != rec["stage"]:
            continue
        if (p.get("profile_id") or None) != rec.get("profile_id"):
            continue
        if rec.get("ref"):   # one row per ref (+ cluster: a batch has one row per cluster)
            if p.get("ref") == rec["ref"] and (not rec.get("cluster") or (p.get("cluster") or None) == rec.get("cluster")):
                return p
            continue
        if rec["stage"] in ("account_qualification", "stage_a"):
            if not p.get("ref"):
                return p
        elif not p.get("ref") and (p.get("cluster") or None) == rec.get("cluster") and (rec.get("action") != "set" or p.get("start") == rec.get("start")):
            return p
    return None


def _title(rec: dict) -> str:
    if rec.get("title"):
        return rec["title"]
    if rec.get("handle"):
        return rec["handle"]
    return " · ".join(x for x in (rec.get("cluster"), rec.get("ref")) if x) or "Production"


def _ck_key(bot: str, rec: dict) -> str:
    return f"{bot}:{rec['stage']}:{rec.get('profile_id') or '-'}"


def write(rec: dict, bot: str, key: str, at: datetime | None = None) -> dict:
    """One parsed line -> the timeline (or a refusal). key makes it idempotent (a replayed ack changes nothing)."""
    import test_timeline as TL
    at = at or _now()
    if rec.get("error"):
        raise RowError(rec["error"])
    if bot not in WHO[rec["stage"]]:
        raise RowError(f"{bot} does not plan {rec['stage']} (R-STAGE-PLANNERS: qualification = Rosie, stage_a = Strategist, "
                       "production / stage_b = code + the Strategist's lane volume)")
    if rec["action"] == "none":
        with open(LOCK, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = _log_read()
            d["checked"][_ck_key(bot, rec)] = {"at": _iso(at), "notes": rec.get("notes"), "line": rec["line"]}
            _save(LOG, d)
        return {"result": "checked", "stage": rec["stage"], "profile_id": rec.get("profile_id")}
    rid = "planrow:" + hashlib.sha1((bot + "|" + key + "|" + rec["line"]).encode()).hexdigest()[:24]
    why = f"{bot} plan row (PLAN_ROW, R-STAGE-PLANNERS)"
    for attempt in range(3):
        d = TL._read()
        row = _match(d.get("plans") or [], bot, rec)
        try:
            if rec["action"] == "cancel":
                if not row:
                    raise RowError("no row of yours to cancel for that account + stage" + (" + ref" if rec.get("ref") else ""))
                r = TL.apply("cancel", plan_id=row["id"], expected_revision=d["revision"], request_id=rid, by=bot, reason=why)
            else:
                patch = {"start": rec["start"], "end": rec.get("end"), "notes": rec.get("notes"), "title": _title(rec)}
                if rec.get("cluster"):
                    patch["cluster"] = rec["cluster"]
                if row:
                    r = TL.apply("update", plan_id=row["id"], patch=patch, expected_revision=d["revision"], request_id=rid, by=bot, reason=why)
                else:
                    patch.update(stage=rec["stage"], owner=bot, ref=rec.get("ref"), profile_id=rec.get("profile_id"), account=rec.get("handle"))
                    r = TL.apply("add", patch=patch, expected_revision=d["revision"], request_id=rid, by=bot, reason=why)
            with open(LOCK, "a") as lk:     # a dated row replaces an earlier "none" check for that account
                fcntl.flock(lk, fcntl.LOCK_EX)
                lg = _log_read()
                if lg["checked"].pop(_ck_key(bot, rec), None) is not None:
                    _save(LOG, lg)
            return {"result": "cancelled" if rec["action"] == "cancel" else ("moved" if row else "added"), "plan_id": r["plan"]["id"],
                    "revision": r["revision"], "replayed": r.get("replayed", False), "stage": rec["stage"],
                    "profile_id": rec.get("profile_id"), "start": rec.get("start"), "end": rec.get("end")}
        except TL.TimelineError as exc:
            if exc.code == "revision_conflict" and attempt < 2:
                continue
            raise RowError(str(exc)) from None
    raise RowError("timeline busy, try again")


def _line(bot: str, stage: str, acct: str | None, what: str, **kv) -> str:
    extra = " ".join(f"{k}={v}" for k, v in kv.items() if v not in (None, "") and k != "notes")
    notes = f" notes={kv['notes']}" if kv.get("notes") else ""
    return f"PLAN_ROW {stage} {acct or '-'} {what} {extra}{notes}".replace("  ", " ").strip()


def upsert(bot: str, stage: str, account_: str | None, start: str, *, end=None, cluster=None, ref=None, notes=None, title=None,
           source: str = "python") -> dict:
    """Python path for server flows (same checks as a PLAN_ROW line). Returns the result dict or raises RowError."""
    line = _line(bot, stage, account_, start, end=end, cluster=cluster, ref=ref, title=None, notes=notes)
    rec = parse(line)[0]
    if title:
        rec["title"] = title[:160]
    res = write(rec, bot, f"{source}:{_iso(_now())}")
    _record({"at": _iso(_now()), "bot": bot, "via": source, "line": line, "result": res["result"], **res})
    return res


def checked(bot: str, stage: str, account_: str | None, notes: str | None = None, source: str = "python") -> dict:
    rec = parse(_line(bot, stage, account_, "none", notes=notes))[0]
    res = write(rec, bot, f"{source}:{_iso(_now())}")
    _record({"at": _iso(_now()), "bot": bot, "via": source, "line": rec["line"], **res})
    return res


def cancel(bot: str, stage: str, account_: str | None, ref: str | None = None, source: str = "python") -> dict:
    rec = parse(_line(bot, stage, account_, "cancel", ref=ref))[0]
    res = write(rec, bot, f"{source}:{_iso(_now())}")
    _record({"at": _iso(_now()), "bot": bot, "via": source, "line": rec["line"], **res})
    return res


def _record(line: dict) -> None:
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _log_read()
        d["log"] = (d["log"] + [line])[-300:]
        _save(LOG, d)


# ------------------------------------------------------------------------------------------------ the timer: acks -> rows
def _acks() -> list[tuple[dict, dict]]:
    w = PF._load(WAKE, {}) or {}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    out = []
    for it in items:
        la = it.get("last_ack") if isinstance(it, dict) else None
        if la and "PLAN_ROW" in str(la.get("note") or "").upper():
            out.append((it, la))
    return out


def apply(dry: bool = False) -> dict:
    saved, refused = [], []
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        seen = set(_log_read()["seen"])
    todo = []
    for it, la in _acks():
        at = PF._dt(la.get("at"))
        if not at or at < LIVE_FROM:
            continue
        bot = str(it.get("bot") or "")
        key = f"{bot}|{la.get('at')}"            # one ack note = one key (a note acked on several items is read once)
        if key in seen:
            continue
        seen.add(key)
        todo.append((bot, key, at, it, la))
    for bot, key, at, it, la in todo:
        _volumes(bot, la, saved, refused, dry)   # judge-1203 part 6: the Strategist's LANE_VOLUME lines
        for rec in parse(la.get("note") or ""):
            base = {"at": _iso(_now()), "ack_at": la.get("at"), "bot": bot, "item": it.get("id"), "line": rec["line"]}
            if dry:
                saved.append({**base, "result": "dry", **{k: rec.get(k) for k in ("stage", "profile_id", "start", "end", "error")}})
                continue
            try:
                res = write(rec, bot, key, at)
                saved.append({**base, **res})
            except RowError as exc:
                refused.append({**base, "result": "refused", "why": str(exc)})
    if not dry:
        with open(LOCK, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = _log_read()
            d["log"] = (d["log"] + saved + refused)[-300:]
            d["seen"] = sorted(seen)[-800:]
            _save(LOG, d)
    rem = remind(dry=dry)
    build()
    return {"saved": saved, "refused": refused, "reminders": rem}


def _volumes(bot: str, la: dict, saved: list, refused: list, dry: bool) -> None:
    """judge-1203 part 6: LANE_VOLUME <account> <lane> <Reels per week> [notes=] lines -> core/prod_planner (the Strategist only)."""
    try:
        import prod_planner as PP
        recs = PP.parse_volume(la.get("note") or "")
    except Exception:  # noqa: BLE001
        return
    for rec in recs:
        base = {"at": _iso(_now()), "ack_at": la.get("at"), "bot": bot, "line": rec["line"]}
        try:
            if rec.get("error"):
                raise ValueError(rec["error"])
            if dry:
                saved.append({**base, "result": "dry", "volume": rec["weekly"]})
                continue
            r = PP.set_volume(rec["account"], rec["lane"], rec["weekly"], by=bot, notes=rec.get("notes"))
            saved.append({**base, "result": "volume set", "profile_id": r["profile_id"], "lane": r["lane"], "weekly": r["weekly"]})
        except ValueError as exc:
            refused.append({**base, "result": "refused", "why": str(exc)})


# ------------------------------------------------------------------------------------------------ reminders (one-off wakes)
def _oneoff_done(key: str, why: str) -> bool:
    """Close a plan-rows one-off wake (same lock as sensors_watch.oneoff), so it never repeats."""
    with open(STATE / ".wake_oneoff.lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = PF._load(ONEOFF, None)
        if not isinstance(d, dict):
            return False
        hit = False
        for t in d.get("tasks") or []:
            if isinstance(t, dict) and t.get("key") == key and not t.get("done"):
                t.update(done=True, done_at=_iso(_now()), done_why=why)
                hit = True
        if hit:
            _save(ONEOFF, d)
        return hit


def _needs(bot: str, now: datetime) -> bool:
    setup = PF.setup_accounts(now)
    if bot == "rosie":
        return bool(setup)
    if bot == "strategist":
        return bool(setup) or bool(PF._qualified_without_stage_a())
    return True                                  # the COS plans every half-week (Mon + Thu batches)


def remind(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or _now()
    import test_timeline as TL
    plans = TL._read().get("plans") or []
    pl = PF.planners(plans, now)
    out = {}
    for bot in PF.CADENCE:
        if bot == "chief":   # judge-1203 part 6: the COS no longer plans Production (code does; the Strategist sets volume)
            out[bot] = "COS out of Production planning (judge-1203): no reminder"
            continue
        slot = PF._slot_before(bot, now)
        key = f"plan-rows-{bot}-{slot.astimezone(ICT).date().isoformat()}"
        if pl[bot]["current"]:
            if not dry and _oneoff_done(key, f"{PF.label(bot)} wrote its plan {pl[bot]['last_write']}"):
                out[bot] = "plan written: reminder closed"
            else:
                out[bot] = "plan current"
            continue
        if slot < REMIND_FROM:
            out[bot] = f"no reminder before the rule went live (next slot {pl[bot]['next_slot']})"
            continue
        due = slot + timedelta(minutes=GRACE_MIN[bot])
        if now < due:
            out[bot] = f"reminder at {due.astimezone(ICT):%a %H:%M} ICT if still no plan"
            continue
        if now > slot + timedelta(hours=8):
            out[bot] = "slot passed without a plan (flag shows on the timeline + Calendar)"
            continue
        if not _needs(bot, now):
            out[bot] = "nothing to plan"
            continue
        if dry:
            out[bot] = f"would wake {bot} once ({key})"
            continue
        import sensors_watch as SW
        sent = SW.oneoff(key, bot, f"plan_rows {bot} {slot.astimezone(ICT).date()}", "", NOTE[bot][:200], False)
        out[bot] = f"{bot} woken once ({key})" if sent else f"{bot} already woken ({key})"
        if sent:
            with open(LOCK, "a") as lk:
                fcntl.flock(lk, fcntl.LOCK_EX)
                d = _log_read()
                d["reminders"][key] = _iso(now)
                _save(LOG, d)
    return out


# ------------------------------------------------------------------------------------------------ read-back file
def build() -> dict:
    """state/plan_rows.json: format + the log + per planner its rows and the estimates still waiting for its plan (todo)."""
    import test_timeline as TL
    now = _now()
    plans = TL._read().get("plans") or []
    pl = PF.planners(plans, now)
    snap = PF._load(PF.SNAPSHOT, {}) or {}
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _log_read()
        per = {}
        for bot, info in pl.items():
            rows = [{k: p.get(k) for k in ("id", "stage", "account", "profile_id", "start", "end", "cluster", "ref", "notes", "updated_at")}
                    for p in plans if p.get("owner") == bot and p.get("status") != "cancelled"]
            todo = [{k: i.get(k) for k in ("id", "account", "profile_id", "stage", "test_start", "decide_at", "flags", "setup", "hold")}
                    for i in snap.get("items") or [] if i.get("source") == "estimate" and i.get("planner") == bot]
            batches = [{k: i.get(k) for k in ("id", "title", "start", "window_end", "flags")} for i in snap.get("items") or []
                       if bot == "chief" and i.get("source") == "batch" and i.get("flags")]
            per[bot] = {**info, "rows_now": rows, "todo": todo + batches}
        d.update({"format": FORMAT, "rule": "R-STAGE-PLANNERS", "updated_at": _iso(now), "planners": per,
                  "how": ("Put PLAN_ROW lines in any wake_ack note; hole.fm reads them every 5 min. One row per planner + stage + account "
                          "(+ ref): send the line again to move it, `none` = looked and nothing to plan yet, `cancel` = remove. "
                          "todo = the grey system estimates waiting for your plan (feed snapshot "
                          f"{snap.get('built_at') or 'not built yet'}).")})
        _save(LOG, d)
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description="PLAN_ROW lines -> the Test timeline + Calendar (R-STAGE-PLANNERS)")
    ap.add_argument("cmd", choices=["apply", "show", "parse", "log", "remind"])
    ap.add_argument("line", nargs="?")
    ap.add_argument("--bot", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.cmd == "apply":
        r = apply(dry=a.dry)
    elif a.cmd == "show":
        r = build()
    elif a.cmd == "parse":
        r = parse(a.line or "")
    elif a.cmd == "remind":
        r = remind(dry=a.dry)
    else:
        if not a.bot:
            sys.exit("--bot rosie|strategist|chief")
        r = []
        for rec in parse(a.line or ""):
            if a.dry:
                r.append({"dry": True, **rec})
                continue
            try:
                res = write(rec, a.bot, f"cli:{_iso(_now())}")
                _record({"at": _iso(_now()), "bot": a.bot, "via": "cli", "line": rec["line"], **res})
                r.append(res)
            except RowError as exc:
                r.append({"result": "refused", "why": str(exc), "line": rec["line"]})
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str)[:20000])


if __name__ == "__main__":
    main()
