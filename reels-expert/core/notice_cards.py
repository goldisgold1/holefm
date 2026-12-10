"""Dated NOTICE cards that close themselves (Coder 2026-11-12, COS GO; board_hygiene was red with 116 notices past their date).

A notice card is a card the planner writes fresh every day while something is still true (Volume check <date>, Rules changed
during running Tests <date>, the Inbox N waiting card, Add a default to N questions, Reels refused by QA this week <date>).
Nobody closes them, so each one stays open after its date. Source flag: auto_verdict._card(..., notice=True) records the card
here (state/notice_cards.json). sweep() cancels a flagged card once its scheduled date is before today (ICT), status
"cancelled" through work_planning.apply (history kept, nothing deleted). It never touches an unflagged task, a task a person
or any other writer changed after creation (history is more than the one create row), or a card dated today or later.
No rule values or caps are read or changed here.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "notice_cards.json"
ICT = timezone(timedelta(hours=7))
REASON = "notice date passed; a fresh card is written if still true"
OPEN = ("planned", "in_progress", "blocked", "waiting")
# One-time backfill for cards written before the flag existed: the exact source_key families that now pass notice=True.
LEGACY_KEY_PREFIXES = ("manual:v231-volume-cos-", "manual:v231-volume-refusals-", "manual:v231-rules-midtest-",
                       "manual:v231-inbox-rolled-", "manual:v231-qaskdefault-",
                       # [coder-1112 notice2] COS 2026-11-12: dayplan-rolled yes; acctcheck only after a newer Account Status read
                       "manual:v231-dayplan-rolled-", "manual:v231-acctcheck-")


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text())
        return d if isinstance(d, dict) and isinstance(d.get("cards"), dict) else {"cards": {}}
    except (OSError, ValueError):
        return {"cards": {}}


def _save(d: dict) -> None:
    tmp = STORE.with_name(STORE.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True))
    os.replace(tmp, STORE)


def flag(task_id: str, key: str, date: str | None) -> None:
    """Called by auto_verdict._card(notice=True). Safe to call again for the same card."""
    d = _load()
    if task_id in d["cards"]:
        return
    d["cards"][task_id] = {"key": key, "date": date, "flagged_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    _save(d)


def _is_notice(t: dict, reg: dict) -> str | None:
    if t["id"] in reg["cards"]:
        return "flag"
    if str(t.get("source_key") or "").startswith(LEGACY_KEY_PREFIXES):
        return "legacy-key"
    return None


def _untouched(t: dict) -> bool:
    h = t.get("history") or []
    return len(h) == 1 and h[0].get("action") == "create"


def _kind(t: dict) -> str:
    k = str(t.get("source_key") or "").split("v231-", 1)[-1]
    for p in ("volume-cos", "volume-refusals", "rules-midtest", "inbox-rolled-ceo", "inbox-rolled-coo", "qaskdefault",
              "dayplan-rolled", "acctcheck"):
        if k.startswith(p):
            return p
    return k[:24]


def acct_checker():
    """[coder-1112 notice2] acctcheck cards (COS 2026-11-12): close only when EVERY account of the card's Test has a recorded Account
    Status dated after the card's date. A Test that is no longer running (no account mapping) or any read error = keep the card open."""
    try:
        import account_checks as ACK
        tests = {t["id"]: t.get("profile_ids") or [] for t in ACK.running_tests()}
        accts = ACK.account_rows()
    except Exception:  # noqa: BLE001
        return lambda t, d: False
    def ok(t, d):
        tid = (t.get("links") or {}).get("test_id") or t.get("test_id")
        pids = tests.get(tid) or []
        if not pids:
            return False
        return all(str(((accts.get(p) or {}).get("phone") or {}).get("at") or "")[:10] > d for p in pids)
    return ok


def candidates(tasks, today: str, acct_ok=None) -> list[dict]:
    reg = _load()
    out = []
    for t in tasks:
        via = _is_notice(t, reg)
        if not via or t.get("status") not in OPEN:
            continue
        d = str(t.get("scheduled_date") or "")[:10]
        if not d or d >= today or not _untouched(t):
            continue
        if _kind(t) == "acctcheck" and not (acct_ok and acct_ok(t, d)):
            continue
        out.append({"id": t["id"], "owner": t.get("owner"), "date": d, "via": via, "kind": _kind(t)})
    return out


def sweep(dry: bool = True, max_seconds: float = 120.0, today: str | None = None, tasks=None, wp=None, av=None) -> dict:
    """dry=True lists what it would cancel and writes nothing. Live: cancels until max_seconds is used; the rest waits for the next run."""
    if av is None:
        import auto_verdict as av
    if wp is None:
        import work_planning as wp
    today = today or datetime.now(ICT).date().isoformat()
    if tasks is None:
        tasks = list(av._board()[2].values())
    cand = candidates(tasks, today, acct_ok=acct_checker())
    by_kind, by_owner = {}, {}
    for c in cand:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        by_owner[c["owner"]] = by_owner.get(c["owner"], 0) + 1
    out = {"dry": dry, "today": today, "would_cancel": len(cand), "by_kind": by_kind, "by_owner": by_owner, "cancelled": [], "errors": []}
    if dry:
        out["ids"] = [c["id"] for c in cand]
        return out
    t0 = time.time()
    for c in cand:
        if time.time() - t0 > max_seconds:
            out["left"] = len(cand) - len(out["cancelled"]) - len(out["errors"])
            break
        try:
            av._apply(wp, "status", task_id=c["id"], patch={"status": "cancelled"}, request_id=f"notice-close-{c['id']}", reason=REASON)
            out["cancelled"].append(c["id"])
        except Exception as exc:  # noqa: BLE001 - one bad card must not stop the rest
            out["errors"].append(f"{c['id']}: {type(exc).__name__}: {str(exc)[:120]}")
    return out


if __name__ == "__main__":
    import sys
    secs = float(next((a.split("=")[1] for a in sys.argv if a.startswith("--secs=")), 120))
    print(json.dumps(sweep(dry="--live" not in sys.argv, max_seconds=secs), indent=1))
