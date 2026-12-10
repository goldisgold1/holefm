"""Every question has a default (PC Claude 2026-11-06; Vincent approved build b02: "each card to you carries a default answer
and a date; no answer -> the default runs").

Hourly, over the open board cards for Vincent (owner ceo / you, or titled "Needs Vincent"):
  - a card whose details say "Default: <answer> by YYYY-MM-DD" and whose date has passed (ICT) gets ONE Chief of Staff card:
    "Apply the default: <answer>" (the COS applies it inside the signed rules, notes it on the original card and closes it);
  - a card older than 24 h with no "Default: ... by <date>" line gets ONE COS card: add a default and a date to it.
It decides nothing itself and never touches holds, caps, money or signed rules (those defaults are "keep as is").
Run: python -m core.question_defaults [--dry]
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
REG = STATE / "question_defaults.json"
ICT = ZoneInfo("Asia/Bangkok")
OPEN = ("planned", "in_progress", "waiting", "blocked")
DEFAULT_RE = re.compile(r"default\s*:\s*(.+?)\s*(?:·|-|,)?\s*by\s*(\d{4}-\d\d-\d\d)", re.I | re.S)
WORDS = 'Vincent approved build b02 (PC Claude chat, 2026-11-06): every question to him carries a default and a date'


_SENT_RE = re.compile(r"\bdefault\s*(?::|if no answer|is\b)[^.\n]{3,300}", re.I)   # a stated default, never the word in passing
_DATE_RE = re.compile(r"^\d{4}-\d\d-\d\d$")
REASK_DAYS = 3   # a question still without a default this long after the COS was asked is asked for again (TARGET)


def default_of(obj) -> tuple[str, str] | None:
    """loop-1110 Phase 2.2 (Vincent 2026-11-10: every person step gets a deadline and a default). (default text, YYYY-MM-DD) of a
    card or problem, or None. Measured Nov 10: 0 of 4 questions were "answered or defaulted on time" although two carried a
    default, because only the exact form 'Default: X by YYYY-MM-DD' was read and the COS writes it freely ("Default if no
    answer by Tue Nov 10 09:00 ICT: keep 8"). Now: the exact form first; else any sentence that starts with "default" taken
    together with the item's own `due` date. No default sentence, or no date = None (a default is never guessed)."""
    text = json.dumps(obj, ensure_ascii=False) if isinstance(obj, dict) else str(obj or "")
    m = DEFAULT_RE.search(text)
    if m:
        return m.group(1).strip()[:300], m.group(2)
    if not isinstance(obj, dict):
        return None
    due = str(obj.get("due") or "")[:10]
    if not _DATE_RE.match(due):
        return None
    src = " \n ".join(str(v) for v in obj.values() if isinstance(v, str)) + " \n " + " \n ".join(str(x) for x in (obj.get("lines") or []))
    m = _SENT_RE.search(src)
    if not m:
        return None
    sent = m.group(0).strip()
    if re.match(r"default\s*if no answer", sent, re.I) and ": " in sent:
        text = sent.rsplit(": ", 1)[-1]          # "Default if no answer by Tue Nov 10 09:00 ICT: keep 8" -> "keep 8"
    else:
        text = re.sub(r"^default\s*(?:is\b)?\s*[:,]?\s*", "", sent, flags=re.I)
    return (text.strip()[:300] or sent[:300]), due


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, data) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def for_vincent(t: dict) -> bool:
    """A question waiting on Vincent: a 'Needs Vincent' card, or a custom card he owns (not a Test or review card)."""
    title = str(t.get("title") or "").lower()
    if t.get("status") not in OPEN or title.startswith("test:") or t.get("kind") in ("test", "weekly_review", "reel_batch"):
        return False
    return title.startswith("needs vincent") or (t.get("owner") in ("ceo", "you") and t.get("kind") == "custom")


def _problems_for_vincent() -> list:
    """Open CEO problems (Problems list / 'Needs you'), read only."""
    try:
        import problems as PB
        d = PB._read()
    except Exception:
        return []
    rows = d.get("problems") if isinstance(d, dict) else d
    rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
    return [p for p in rows if isinstance(p, dict) and p.get("id") and p.get("status") in ("open", "waiting", "new", None)
            and (p.get("owner") in ("ceo", "vincent", "Vincent") or p.get("for") == "ceo")]


def _fast_card(WP, AV, board: dict, title: str, details: str, key: str, notice: bool = False) -> dict:
    """Coder 2026-11-29 (wake 085b4003): AV._card reads the whole board twice per card (~15 s CPU each, minutes under load)
    and retries a revision conflict once, so 3 cards at the ICT day change hit the 600 s limit / a 409. Same card, same
    request id (v231-<key>, so AV._card and this dedupe each other), but: dedupe from the run's one board read, chain the
    revision each save returns, and re-read the board only on a conflict (up to 4 tries)."""
    sk = f"manual:v231-{key}"
    hit = board["by_key"].get(sk)
    if not hit:
        patch = {"kind": "custom", "owner": "chief", "title": title[:200], "details": details[:2000],
                 "scheduled_date": _now().astimezone(ICT).date().isoformat(), "links": {}}
        for attempt in range(4):
            try:
                r = WP.apply("create", patch=patch, expected_revision=board["rev"], request_id=f"v231-{key}",
                             reason=f"v231 auto-verdict follow-on ({AV.WORDS})")
                break
            except WP.WorkPlanningError as exc:
                code = getattr(exc, "code", "")
                if code not in ("revision_conflict", "request_conflict") or attempt == 3:
                    raise
                v = WP.view(include_all=True)
                board["rev"] = v["revision"]
                board["by_key"] = {t.get("source_key"): t for t in (v.get("all_tasks") or v.get("tasks") or [])}
                if sk in board["by_key"]:   # saved by an earlier try or another writer
                    r = None
                    break
        if r is not None:
            board["rev"] = r.get("revision") or board["rev"]
            hit = r["task"]
            board["by_key"][sk] = hit
            AV.audit("follow_on_card", hit["id"], "R2/R6 follow-on", f"{key}: {title[:160]}", AV.ACTOR_ROUTE, None,
                     {"card": hit["id"], "owner": "chief"})
        else:
            hit = board["by_key"][sk]
    res = {"id": hit["id"], "owner": hit.get("owner"), "title": hit.get("title"), "date": hit.get("scheduled_date")}
    return AV._flag_notice(res, key) if notice else res


def run(dry: bool = False) -> dict:
    import work_planning as WP
    import auto_verdict as AV
    now = _now()
    today = now.astimezone(ICT).date().isoformat()
    reg = _load(REG, {"cards": {}})
    v = WP.view(include_all=True)
    tasks = v.get("all_tasks") or v.get("tasks") or []
    board = {"rev": v["revision"], "by_key": {t.get("source_key"): t for t in tasks}}
    out = {"checked": 0, "apply": [], "add_default": [], "dry": dry}
    for t in tasks:
        if not for_vincent(t):
            continue
        out["checked"] += 1
        tid, title = t["id"], str(t.get("title") or "")[:140]
        m = DEFAULT_RE.search(str(t.get("details") or ""))
        rec = reg["cards"].setdefault(tid, {})
        if m:
            answer, by = m.group(1).strip()[:300], m.group(2)
            if by < today and not rec.get("apply_card"):
                out["apply"].append({"card": tid, "default": answer, "by": by})
                if not dry:
                    r = _fast_card(WP, AV, board, f"Apply the default (no answer by {by}): {title}"[:200],
                                   f"{WORDS}. Vincent did not answer '{title}' by {by}. Its default: {answer}. Apply it inside the signed "
                                   f"rules (holds, caps, money and signed rules stay as they are), write what you did on card {tid} and close it.",
                                   f"qdefault-{tid}")
                    rec["apply_card"] = (r or {}).get("id")
                    _save(REG, reg)   # progress kept if a later card times out
        else:
            try:
                age_h = (now - datetime.fromisoformat(str(t.get("created_at")).replace("Z", "+00:00"))).total_seconds() / 3600
            except ValueError:
                age_h = 0
            if age_h >= 24 and not rec.get("ask_card"):
                out["add_default"].append({"card": tid, "title": title})
    for p in _problems_for_vincent():   # L29 (2026-11-06): the CEO Problems list too ("Needs you")
        out["checked"] += 1
        pid, title = p["id"], str(p.get("title") or "")[:140]
        m = default_of(p)   # loop-1110 Phase 2.2: free-form defaults count when the problem has its own due date
        rec = reg["cards"].setdefault(pid, {})
        if m:
            answer, by = m
            if by < today and not rec.get("apply_card"):
                out["apply"].append({"card": pid, "default": answer, "by": by})
                if not dry:
                    r = _fast_card(WP, AV, board, f"Apply the default (no answer by {by}): {title}"[:200],
                                   f"{WORDS}. Vincent did not answer problem {pid} '{title}' by {by}. Its default: {answer}. Apply it inside "
                                   "the signed rules (holds, caps, money and signed rules stay as they are), note what you did on the problem "
                                   "and solve it.", f"qdefault-{pid}")
                    rec["apply_card"] = (r or {}).get("id")
                    _save(REG, reg)
        elif not rec.get("ask_card") or str(rec.get("asked_day") or "2026-11-07") <= (now.astimezone(ICT).date() - timedelta(days=REASK_DAYS)).isoformat():
            out["add_default"].append({"card": pid, "title": title})   # asked once, still no default after REASK_DAYS: asked again
    if out["add_default"] and not dry:   # one combined card a day, never one per question
        lst = "; ".join(f"{x['card']} '{x['title'][:90]}'" for x in out["add_default"][:25])
        r = _fast_card(WP, AV, board, f"Add a default + date to {len(out['add_default'])} question(s) for Vincent",
                       f"{WORDS}. These cards ask Vincent something with no default: {lst}. Add one line to each card's details: "
                       "'Default: <what happens if he does not answer> by YYYY-MM-DD' (holds, caps, money and signed rules default to "
                       "'keep as is'). Then close this card.", f"qaskdefault-{today}", notice=True)
        for x in out["add_default"]:
            reg["cards"][x["card"]]["ask_card"] = (r or {}).get("id")
            reg["cards"][x["card"]]["asked_day"] = today
    if not dry:
        reg["updated_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        _save(REG, reg)
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
