"""pipe-1121: the pipeline card on the Board (Vincent Nov 21: "name the bottleneck simpler", "see where the bottleneck is, its owner
and progress", "a yellow one show that it fix, and tmr it show green and say the fix work", "Ok build").

One read-only picture built from records that already exist:
  state/doctor.json        the Doctor's causes (core/doctor.py, every 10 min)
  state/stuck_watch.json   the 7-day factory funnel + the bots' notes on what they hold
  state/pipeline_history.json   NEW, written only here: per cause the highest count seen, one count per day, the fix, when it cleared

Five steps (Sourcing, Making, Review, Posting, Views), each cause in plain words with its owner, and one state per cause:
  you / person   a person owns it (yours = "your call")
  working        a bot holds it and the count is dropping, or it is still on time
  quiet          a bot holds it, it is overdue and the count has not dropped since yesterday
  fix            a fix was applied (a bot note that starts "Fix:", or log_fix); under a day old, or the count is dropping
  worked         a fix was applied and the cause cleared (shown for a day, then gone)
  failed         a fix was applied a day or more ago and the count has not dropped
The plain wording, the five station words and the one-day check are Claude's guesses (labelled so in the reply to Vincent).
UNPINNED. build() and track() are pure; record() is the only writer (called by the Doctor's run)."""
from __future__ import annotations

import fcntl
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"
HIST = STATE / "pipeline_history.json"
ICT = timezone(timedelta(hours=7))
PEOPLE = ("Vincent", "Elle")
NA = "not on record"
CHECK_H = 24      # a fix is judged a day after it was applied (Claude's guess: Reels take hours to move through)
KEEP_H = 24       # a fix that worked stays on the card this long

STATIONS = [("sourcing", "Sourcing"), ("making", "Making"), ("review", "Review"), ("posting", "Posting"), ("views", "Views")]
_ST = {"sources": "sourcing", "made": "making", "review": "review", "posted": "posting", "views": "views", "pvr": "views", "plan": "planning"}
_WORD = dict(STATIONS, planning="Planning")
_OWNER = {"chief": "Chief of Staff", "code": "code fix", "cos": "Chief of Staff"}
_ORDER = {"you": 0, "failed": 1, "quiet": 2, "person": 3, "fix": 4, "working": 5, "worked": 6}


def _n(c) -> int:
    try:
        return int(c.get("n") or 0)
    except (TypeError, ValueError):
        return 0


def _h(c) -> int:
    try:
        return int(round(float(c.get("oldest_h") or 0)))
    except (TypeError, ValueError):
        return 0


# cause id -> its plain line. A cause with no line here keeps the Doctor's own label.
_PLAIN = {
    "loop_content": lambda c: f"no Reel posted in {_h(c)} hours",
    "test_starved": lambda c: "a test is short of Reels",
    "review_reject": lambda c: f"{_n(c)} Reels sent back to be redone",
    "source_video_record": lambda c: f"{_n(c)} old Reels have no proof the source video was used",
    "post_gate_read": lambda c: f"{_n(c)} Reels held: spoken lines differ from the source",
    "account_setup_elle": lambda c: "an account is not connected to Zernio",
    "wake_cap": lambda c: f"{_n(c)} bot wakes wait for midnight (daily cap)",
    "wake_unsent": lambda c: f"{_n(c)} bot wakes were never sent",
    "sources_short": lambda c: "clusters are short of fresh sources",
    "render_cap": lambda c: f"{_n(c)} Reels stopped at the paid-render limit",
    "credits_floor": lambda c: "render credits are under the floor",
    "caption_gate": lambda c: f"{_n(c)} Reels held on their captions",
    "source_pack": lambda c: f"{_n(c)} Reels wait for their source video pack",
    "grok_unclaimed": lambda c: f"{_n(c)} jobs were offered to a retired worker",
}


def plain(c: dict) -> str:
    cid = str(c.get("id") or "")
    if cid in _PLAIN:
        return _PLAIN[cid](c)
    if cid.startswith("parked:"):
        if re.search(r"\bworkers?\b|\bslot", str(c.get("sample") or ""), re.I):
            return f"{_n(c)} Reels wait for a free worker"
        return f"{_n(c)} items wait with the {owner_name(cid[7:])}"
    label = re.sub(r"\s+", " ", str(c.get("label") or cid)).strip()
    return label[:1].upper() + label[1:]


def station_key(c: dict) -> str:
    return _ST.get(str(c.get("station") or ""), "planning")


def station(c: dict) -> str:
    return _WORD[station_key(c)]


def owner_name(owner) -> str:
    o = str(owner or "").strip()
    if o in PEOPLE:
        return o
    return _OWNER.get(o.lower(), o.replace("_", " ").capitalize() if o else NA)


def _ts(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _day(t: datetime) -> str:
    return t.astimezone(ICT).strftime("%Y-%m-%d")


def _key(c: dict) -> str:
    return f"{c.get('id')}|{c.get('model') or 'M1'}"


_FIX = re.compile(r"(?:^|[\n.;>]|->)\s*fix(?:ed)?\s*:\s*(.{3,200})", re.I | re.S)   # fixnote-1121 (R-FIX-NOTE): first in the note, or after the DOCTOR line


def track(history: dict, causes: list, now: datetime, notes: list | None = None) -> dict:
    """The history after one look at the Doctor's causes. Pure: returns a new dict."""
    hist = json.loads(json.dumps(history or {}))
    rows = hist.setdefault("causes", {})
    by_key = {}
    for r in notes or []:
        m = _FIX.search(str(r.get("note") or ""))
        if m:
            by_key[str(r.get("key"))] = (re.sub(r"\s+", " ", m.group(1)).strip(), owner_name(r.get("bot")))
    today = _day(now)
    for c in causes or []:
        n = 0 if c.get("cleared") else _n(c)
        h = rows.setdefault(_key(c), {"first_at": now.isoformat(), "peak": n, "days": {}})
        if c.get("cleared"):
            h.setdefault("cleared_at", now.isoformat())
        else:
            if h.pop("cleared_at", None) and not h.get("fix"):   # it came back: count again from here
                h.update(peak=n, first_at=now.isoformat(), days={})
            h["peak"] = max(int(h.get("peak") or 0), n)
        h["days"][today] = n
        for k in sorted(h["days"])[:-14]:
            del h["days"][k]
        if not h.get("fix"):
            for ref in c.get("refs") or []:
                if str(ref) in by_key:
                    text, who = by_key[str(ref)]
                    h["fix"] = {"text": text, "by": who, "at": now.isoformat(), "n_at": max(n, int(h.get("peak") or 0)) if c.get("cleared") else n}
                    break
    hist["at"] = now.isoformat()
    return hist


def log_fix(history: dict, cause_id: str, model: str, text: str, by: str, now: datetime) -> dict:
    """A person or a bot says what the fix was. Pure: returns a new dict."""
    hist = json.loads(json.dumps(history or {}))
    h = (hist.get("causes") or {}).get(f"{cause_id}|{model or 'M1'}")
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not h:
        raise ValueError("that cause is not on the pipeline")
    if len(text) < 3:
        raise ValueError("say what the fix was")
    days = h.get("days") or {}
    h["fix"] = {"text": text[:200], "by": owner_name(by), "at": now.isoformat(), "n_at": int(days[max(days)]) if days else int(h.get("peak") or 0)}
    return hist


def _state(c: dict, h: dict, viewer: str, now: datetime) -> str | None:
    n = 0 if c.get("cleared") else _n(c)
    fix = h.get("fix")
    if fix:
        if c.get("cleared") or n == 0:
            done = _ts(h.get("cleared_at")) or now
            return "worked" if (now - done).total_seconds() < KEEP_H * 3600 else None
        at = _ts(fix.get("at")) or now
        if (now - at).total_seconds() < CHECK_H * 3600 or n < int(fix.get("n_at") or 0):
            return "fix"
        return "failed"
    if c.get("cleared"):
        return None
    owner = str(c.get("owner") or "")
    if owner in PEOPLE:
        return "you" if owner == viewer else "person"
    yday = (h.get("days") or {}).get(_day(now - timedelta(days=1)))
    if yday is not None and n < int(yday):
        return "working"
    return "quiet" if int(c.get("level") or 1) >= 2 else "working"


def _tight(funnel: dict) -> str | None:
    t = str((funnel or {}).get("tightest") or "").lower()
    if not t:
        return None
    if "source" in t:
        return "sourcing"
    if t.startswith("started"):
        return "making"
    if t.startswith("finished") or "review" in t or t.startswith("decided"):
        return "review"
    if "post" in t:
        return "posting"
    return None


def _num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _supply():   # supply-1123: the supply line (core/supply_need writes it every run)
    return _load(STATE / "supply_need.json", {})


def _supply_box():
    """Lowest weeks of fresh sources among clusters being made (Production or a running Test), or None."""
    try:
        rows = {k: v for k, v in ((_supply() or {}).get("clusters") or {}).items()
                if isinstance(v, dict) and v.get("kind") in ("production", "in_test") and isinstance(v.get("weeks_left"), (int, float))}
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    k = min(rows, key=lambda c: rows[c]["weeks_left"])
    short = sum(1 for v in rows.values() if v.get("low"))
    return f"{rows[k]['weeks_left']:g} wk", f"{k} lowest" + (f" · {short} short" if short else " · all fine")


_ASKS = re.compile(r"needs? (Vincent|Elle)(?:'s)? (?:decision|call|yes|go|ok)", re.I)


def _asks_person(c: dict) -> dict:
    """yourcall-1123: a bot's parked note that says it needs Vincent's (or Elle's) decision makes the cause that person's call,
    with the note as what to do (never shown as "bot is working")."""
    m = _ASKS.search(str(c.get("sample") or ""))
    if not m or c.get("cleared"):
        return c
    who = m.group(1).capitalize()
    return {**c, "owner": who, "fix": "Decide: " + re.sub(r"\s+", " ", str(c.get("sample") or ""))[:150]}


def _strip(causes: list, funnel: dict, tight: str | None) -> list:
    f = funnel or {}
    by = {str(c.get("id")): c for c in causes if not c.get("cleared")}
    days = _num(f.get("days")) or 7
    vals = {k: (NA, "") for k, _ in STATIONS}
    m = re.search(r"(\d[\d,]*) source Reels", str((by.get("lamp_labels_health") or {}).get("label") or ""))
    if m:
        vals["sourcing"] = (m.group(1), "to sort")
    else:
        sb = _supply_box()
        if sb:
            vals["sourcing"] = sb
    if _num(f.get("started")) is not None and _num(f.get("finished")) is not None:
        vals["making"] = (f"{f['finished']}/{f['started']}", "finished")
    if _num(f.get("waiting_review")) is not None:
        vals["review"] = (str(f["waiting_review"]), "waiting")
    if _num(f.get("posted")) is not None:
        dry = by.get("loop_content")
        vals["posting"] = (str(f["posted"]), f"posted · {_h(dry)} h dry" if dry else "posted")
    m = re.search(r"\((\d+)%\)", str((by.get("lamp_views") or {}).get("label") or ""))
    if m:
        vals["views"] = (m.group(1) + "%", "of month so far")
    return [{"key": k, "name": name, "value": vals[k][0], "sub": vals[k][1], "stuck": k == tight, "days": days} for k, name in STATIONS]


# pipe-1121c (Vincent Nov 21, mockup pipeline-decide-inline-v5, "Yess"): decide inside the card, per model.
# Which step a decision sits on: the S-code its "Bottleneck:" line names (core/morning_report.FLOW_SHORT). The mapping onto the
# five steps is Claude's guess; a decision that names no step is counted as "other".
_SCODE = {"S2": "sourcing", "S4": "sourcing", "S5": "making", "S3": "posting", "S6": "posting", "S7": "views", "S8": "views", "S9": "views"}
_BN = re.compile(r"Bottleneck:\s*(S\d+)?\s*([^\n]{0,80})", re.I)
_BNW = [("sourcing", r"sourc|cluster"), ("making", r"factory|render|produc|making"), ("review", r"review"),
        ("posting", r"publish|post|account"), ("views", r"view|reach|read")]


def _text_station(text) -> str:
    m = _BN.search(str(text or ""))
    if not m:
        return "planning"
    if m.group(1):
        return _SCODE.get(m.group(1).upper(), "planning")
    return next((k for k, pat in _BNW if re.search(pat, m.group(2), re.I)), "planning")


def decision_station(item: dict) -> str:
    return _text_station(item.get("what_happened"))


def decisions(items: list | None) -> list:
    """The open decisions a person can answer with one click, shaped for the card. Option order is the Inbox's own (the answer path
    takes the option's index)."""
    out = []
    for it in items or []:
        if not isinstance(it, dict) or it.get("kind") != "decision" or str(it.get("status") or "open") != "open":
            continue
        opts = [str(o.get("label") or "") for o in (it.get("options") or []) if isinstance(o, dict)]
        if not opts or not it.get("key"):
            continue
        k = decision_station(it)
        out.append({"key": str(it["key"]), "title": str(it.get("title") or ""), "step": k, "station": _WORD[k], "model": str(it.get("model") or "all"),
                    "by": str(it.get("bot") or NA), "asked": str(it.get("asked_ict") or NA), "due": str((it.get("deadline") or {}).get("label") or ""),
                    "says": re.sub(r"\s+", " ", str(it.get("recommendation") or ""))[:240], "options": opts,
                    "acts": [o.get("action") for o in (it.get("options") or []) if isinstance(o, dict)]})
    return out


_decisions = decisions


def decided(problems: list | None, person: str, now: datetime) -> list:
    """What this person answered in the last day (state/problems.json), newest first: the card's yellow "Decided" lines."""
    out = []
    for p in problems or []:
        a = p.get("answer") if isinstance(p, dict) else None
        at = _ts((a or {}).get("at_utc")) if isinstance(a, dict) else None
        if not at or a.get("by") != person or not 0 <= (now - at).total_seconds() < KEEP_H * 3600:
            continue
        out.append({"title": str(p.get("title") or ""), "said": re.sub(r"\s+", " ", str(a.get("text") or ""))[:200],
                    "at_ict": at.astimezone(ICT).strftime("%b %-d %H:%M"), "station": _WORD[_text_station(p.get("details"))], "_at": at})
    out.sort(key=lambda g: g["_at"], reverse=True)
    return [{k: v for k, v in g.items() if k != "_at"} for g in out[:5]]


def build(person: str, doctor: list, funnel: dict, history: dict, now: datetime | None = None, decisions: list | None = None,
          model: str | None = None, models: list | None = None, problems: list | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    mods = [m for m in (models or []) if isinstance(m, dict) and m.get("id")]
    sel = model if model in {m["id"] for m in mods} else "all"
    live = [m["id"] for m in mods if m.get("status") == "live"]
    if sel != "all" and live != [sel]:   # the factory's numbers are not split by model on record: only the one live model owns them
        funnel = {}
    asks = _decisions(decisions)
    mine = [d for d in asks if sel == "all" or d["model"] in ("all", sel)]
    causes = [c for c in (doctor or []) if isinstance(c, dict) and (sel == "all" or str(c.get("model") or "M1") == sel)]
    hist = (history or {}).get("causes") or {}
    rows = []
    for c in causes:
        h = hist.get(_key(c)) or {}
        c = _asks_person(c)
        st = _state(c, h, person, now)
        if not st:
            continue
        n = 0 if c.get("cleared") else _n(c)
        peak = max(int(h.get("peak") or 0), n)
        fix = h.get("fix")
        at = _ts((fix or {}).get("at"))
        rows.append({
            "id": str(c.get("id")), "model": str(c.get("model") or "M1"), "key": station_key(c), "station": station(c), "text": plain(c),
            "owner": owner_name(c.get("owner")), "yours": str(c.get("owner") or "") == person, "state": st, "n": n,
            "cleared": peak - n, "of": peak, "yesterday": (h.get("days") or {}).get(_day(now - timedelta(days=1))),
            "age_h": _h(c), "level": int(c.get("level") or 1),
            "fix": {"text": fix.get("text"), "by": fix.get("by"), "at_ict": at.astimezone(ICT).strftime("%b %-d %H:%M") if at else NA} if fix else None,
            "note": re.sub(r"\s+", " ", str(c.get("sample") or ""))[:160] if st in ("working", "quiet") else "",
            "do": re.sub(r"\s+", " ", str(c.get("fix") or ""))[:160] if st in ("you", "person") else "",
        })
    rows.sort(key=lambda r: (_ORDER.get(r["state"], 9), -r["level"], -r["age_h"]))
    tight = _tight(funnel)
    at_tight = sorted((r for r in rows if r["key"] == tight and r["state"] != "worked"), key=lambda r: (-r["level"], -r["n"], -r["age_h"]))
    strip = _strip(causes, funnel, tight)
    for st in strip:
        st["ask"] = sum(1 for d in mine if d["step"] == st["key"])
    tabs = [{"id": "all", "name": "All", "ask": len(asks)}] + [
        {"id": m["id"], "name": str(m.get("name") or m["id"]), "status": str(m.get("status") or ""),
         "ask": sum(1 for d in asks if d["model"] in ("all", m["id"]))} for m in mods]
    return {"ok": True, "person": person, "read_ict": now.astimezone(ICT).strftime("%b %-d %H:%M"), "model": sel, "models": tabs,
            "strip": strip, "stuck": at_tight[0] if at_tight else None, "rows": rows,
            "decisions": mine, "other_ask": sum(1 for d in mine if d["step"] == "planning"), "decided": decided(problems, person, now)}


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  a missing or broken record reads as empty
        return default


def sources(viewer: str | None = None) -> tuple:
    """(doctor causes, funnel, history, the viewer's Inbox items, models, problems) straight from state and the Inbox's own cache."""
    sw = _load(STATE / "stuck_watch.json", {}) or {}
    items = []
    try:
        import inbox as _IB
        role = _IB.PERSON.get(viewer)
        if role:
            items = ((_IB.get(role) or {}).get("payload") or {}).get("items") or []
    except Exception:  # noqa: BLE001  the pipeline still shows without the decisions
        items = []
    mods = [{"id": k, "name": v.get("name"), "status": v.get("status")}
            for k, v in ((_load(STATE / "models.json", {}) or {}).get("models") or {}).items() if isinstance(v, dict)]
    pr = _load(STATE / "problems.json", []) or []
    pr = pr.get("problems", pr) if isinstance(pr, dict) else pr
    pr = list(pr.values()) if isinstance(pr, dict) else pr
    return ((_load(STATE / "doctor.json", {}) or {}).get("causes") or [], sw.get("funnel") or {}, _load(HIST, {}) or {}, items, mods, pr)


def api_get(viewer: str | None, load=None, now: datetime | None = None, model: str | None = None) -> tuple:
    """GET /api/pipeline/v1: each signed-in person gets the same pipeline with their own causes marked."""
    if viewer not in PEOPLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 401
    try:
        got = tuple(load() if load else sources(viewer))
    except Exception:  # noqa: BLE001  a broken record still answers
        got = ()
    doctor, funnel, history, items, mods, probs = (got + ([], {}, {}, [], [], [])[len(got):])[:6]
    return build(viewer, doctor, funnel, history, now, decisions=items, model=model, models=mods, problems=probs), 200


def _write(fn) -> dict:
    HIST.touch(exist_ok=True)
    with open(HIST, "r+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            cur = json.loads(f.read() or "{}")
        except ValueError:
            cur = {}
        new = fn(cur)
        f.seek(0)
        f.truncate()
        f.write(json.dumps(new, indent=1))
    return new


def record(causes: list | None = None, now: datetime | None = None) -> dict:
    """One look at the Doctor's causes, kept in the history. The only writer; called at the end of the Doctor's run."""
    now = now or datetime.now(timezone.utc)
    if causes is None:
        causes = (_load(STATE / "doctor.json", {}) or {}).get("causes") or []
    notes = (_load(STATE / "stuck_watch.json", {}) or {}).get("asks") or []
    return _write(lambda cur: track(cur, causes, now, notes))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["record"]:
        print(len(record().get("causes") or {}), "causes tracked")
    elif a[:1] == ["fix"] and len(a) >= 5:   # fix <cause_id> <model> <who> <what the fix was>
        _write(lambda cur: log_fix(cur, a[1], a[2], " ".join(a[4:]), a[3], datetime.now(timezone.utc)))
        print("fix logged")
    elif a[:1] == ["show"]:
        print(json.dumps(api_get(a[1] if len(a) > 1 else "Vincent")[0], indent=1)[:6000])
    else:
        print("usage: pipeline_view.py record | show [Vincent|Elle] | fix <cause_id> <model> <who> <what the fix was>")
