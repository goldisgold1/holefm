"""v230 linked items for every problem (Vincent 2026-10-29 07:05 ICT "2)immeditealy add that to calendar and our self to do
list and war maps 3) when we solve it u check it off").

One problem -> ONE Weekly card (owner ceo / coo, scheduled on its due day or today ICT). The existing Marketing <-> Self sync
(dashboard/task_sync.py, ~13 s) turns that card into the owner's Self to-do (id holefm-plan-..., ref plan:<card id>), which is
what the War Map shows, and a card with a date gets Self's native Calendar event (calendarSyncStatus pending -> pushed to
Google by the Self desktop calendar bridge). So: problem -> card -> Self task -> War Map + Calendar, nothing created twice.
An existing card that already asks the same thing is reused (links.weekly_task_id), never copied.
Solve -> card done (done_evidence = the resolution note) -> the Self copy closes. Reopen -> card planned again. Reassign ->
card owner. A card ticked done on the board or in Self solves its problem ("checked off by a person").
Ids stored on the problem: weekly card id (links.weekly_task_id), self_task_id, war_map_id (= the Self task on the War Map),
cal_event_id (Self's calendar event id once pushed, else "pending:<self task id>").
Runs as root: reels-problem-links.path (state/problems.json changed) + reels-problem-links.timer (2 min).
CLI: python3 core/problem_links.py sync [--dry] | status"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import problems as PB  # noqa: E402

SELF_DB = {"ceo": Path("/opt/transcendence/data/workspaces/620d8cd2-359f-413b-8de2-de7be90f492d/transcendence-os.sqlite"),
           "coo": Path("/opt/transcendence/data/workspaces/d17972e0-422d-4bf9-ab6b-c429a5749143/transcendence-os.sqlite")}
# Elle's own Self has no calendar linked (her calendar cache is empty); her address shows only inside Vincent's Self. Not guessed.
CALENDAR = {"ceo": "you@example.com", "coo": None}
RID = "v230-pb-"
# R-ONE-SCHEDULER (Vincent 2026-11-07 ~23:50 ICT "Yes please remove any legacy shit"): problems owned by Vincent (ceo) or Elle
# (coo) live ONLY in HoleBot Decisions and the Morning Report. No Weekly card / Self to-do / Calendar event is made for them
# any more. A problem already linked to a board card (auto_triage intake of an existing card) keeps its solve <-> card sync.
DECISIONS_ONLY = ("ceo", "coo")


def _today() -> str:
    return datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _apply(WP, action, **kw):
    for attempt in range(4):
        try:
            return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 3:
                continue
            raise


def self_copy(owner: str, card_id: str) -> dict | None:
    """The Self task made from a Weekly card (read-only)."""
    f = SELF_DB.get(owner)
    if not f or not f.exists():
        return None
    try:
        db = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=3)
        row = db.execute("select id, data_json from tasks where data_json like ?", (f'%"plan:{card_id}"%',)).fetchone()
        db.close()
    except sqlite3.Error:
        return None
    if not row:
        return None
    d = json.loads(row[1])
    return {"id": row[0], "status": d.get("status"), "scheduled": d.get("scheduledStart"), "calendar": d.get("calendarSyncStatus"),
            "event_id": d.get("calendarEventId") or d.get("calendarExternalId") or d.get("googleEventId")}


def _title(p) -> str:
    pre = "ALERT FOR ELLE: " if p.get("alert") == "ALERT FOR ELLE" else ("Needs Elle: " if p["owner"] == "coo" else "Needs Vincent: ")
    t = re.sub(r"^(needs (vincent|elle)|alert for elle)\s*:\s*", "", p["title"], flags=re.I)
    return (pre + t)[:200]


def _details(p) -> str:
    lines = [f"Problem {p['id']} (Problems list, {PB.OWNER_LABEL.get(p['owner'])}). Asked by {p.get('raised_by') or '?'}.",
             p.get("details") or ""]
    if p.get("asks_for"):
        lines.append("Options: " + " | ".join(p["asks_for"]))
    if p.get("recommendation"):
        lines.append("Recommendation: " + p["recommendation"])
    lines.append("Answer it in the Inbox on the dashboard (Conquer) or tell the Chief of Staff; ticking this card solves the problem.")
    if p["owner"] == "coo" and not CALENDAR["coo"]:
        lines.append("Calendar: Elle's own Self has no calendar linked, so this to-do carries the date instead (Elle calendar not linked).")
    lines.append(f"(v230 problems; {PB.OWNER_V230})")
    return "\n".join(x for x in lines if x)[:7800]


def sync(dry: bool = False) -> dict:
    import work_planning as WP
    out = {"created": [], "reused": [], "checked": [], "reopened": [], "owner": [], "solved_from_board": [], "errors": []}
    d = PB._read()
    board = {t["id"]: t for t in WP.view(include_all=True).get("all_tasks") or []}
    for p in d["problems"]:
        want = (p.get("sync") or {}).get("want") or ("checked" if p["status"] == "solved" else "open")
        done_rev = (p.get("sync") or {}).get("done_rev")
        cid = (p.get("links") or {}).get("weekly_task_id")
        card = board.get(cid) if cid else None
        try:
            # a person ticked the card (board or Self) while the problem is open -> solve it (checked off everywhere)
            reopen = (p.get("sync") or {}).get("reopen_rev") == (p.get("sync") or {}).get("want_rev") and done_rev != (p.get("sync") or {}).get("want_rev")
            # a card closed on the board / in Self / by its own source while the problem is open -> the problem is solved (never
            # reopen a card someone else closed; only an explicit problems_update reopen unchecks it)
            if card and want == "open" and card.get("status") in ("done", "cancelled") and not reopen:
                who = (card.get("history") or [{}])[-1].get("request_id") or "board"
                out["solved_from_board"].append(p["id"])
                if not dry:
                    PB.update(p["id"], action="solve", by="problem_links",
                              note=f"Checked off on the board / Self ({card.get('status')}, {who}): {card.get('done_evidence') or ''}"[:900])
                    PB.audit("auto_close", p["id"], "A2", f"card {cid} {card.get('status')} ({who})", "problem_links")
                continue
            if want == "open" and not card:
                if p["status"] == "solved":
                    continue
                if p.get("owner") in DECISIONS_ONLY:   # R-ONE-SCHEDULER: Decisions only, no card
                    out.setdefault("decisions_only", []).append(p["id"])
                    continue
                out["created"].append(p["id"])
                if dry:
                    continue
                patch = {"kind": "custom", "owner": p["owner"], "scheduled_date": p.get("due") or _today(), "links": {},
                         "title": _title(p), "details": _details(p)}
                if (p.get("links") or {}).get("test_id") and str(p["links"]["test_id"]).startswith("camp_") and "," not in str(p["links"]["test_id"]):
                    patch["links"] = {"test_id": p["links"]["test_id"]}
                try:
                    r = _apply(WP, "create", patch=patch, request_id=RID + p["id"], reason=f"v230: problem {p['id']} -> owner's card")
                except WP.WorkPlanningError as exc:
                    if getattr(exc, "code", "") == "request_conflict":
                        r = {"task": {"id": WP._source_id("manual:" + RID + p["id"])}}
                    elif "link" in str(exc).lower() and patch["links"]:
                        patch["links"] = {}
                        r = _apply(WP, "create", patch=patch, request_id=RID + p["id"] + "-nl", reason=f"v230: problem {p['id']} -> owner's card")
                    else:
                        raise
                cid = r["task"]["id"]
                with PB._Locked():
                    dd = PB._read()
                    q = PB._find(dd, p["id"])
                    q.setdefault("links", {})["weekly_task_id"] = cid
                    q.setdefault("sync", {}).update(card_created_at=_now(), card_owner=p["owner"])
                    PB._write(dd)
                continue
            if not card:
                continue
            if want == "checked" and card.get("status") not in ("done", "cancelled"):
                out["checked"].append(p["id"])
                if not dry:
                    _apply(WP, "status", task_id=cid, patch={"status": "done", "done_evidence": f"Problem {p['id']} solved: {p.get('resolution_note') or ''}"[:1900]},
                           request_id=f"{RID}done-{p['id']}-{(p.get('sync') or {}).get('want_rev')}", reason="v230: problem solved -> checked off")
            elif want == "open" and card.get("status") in ("done", "cancelled") and reopen:
                out["reopened"].append(p["id"])
                if not dry:
                    _apply(WP, "status", task_id=cid, patch={"status": "planned"},
                           request_id=f"{RID}reopen-{p['id']}-{(p.get('sync') or {}).get('want_rev')}", reason="v230: problem reopened -> unchecked")
            card_owner = "ceo" if card.get("owner") == "you" else card.get("owner")
            if card_owner != p["owner"] and card_owner in ("ceo", "coo") and want == "open":
                out["owner"].append(p["id"])
                if not dry:
                    _apply(WP, "update", task_id=cid, patch={"owner": p["owner"]},
                           request_id=f"{RID}owner-{p['id']}-{(p.get('sync') or {}).get('want_rev')}", reason="v230: problem reassigned")
            if not dry:
                sc = self_copy(p["owner"] if card.get("owner") != "you" else "ceo", cid) or self_copy("coo" if p["owner"] == "ceo" else "ceo", cid)
                sync_state = {"done_rev": (p.get("sync") or {}).get("want_rev"),
                              "self_status": (sc or {}).get("status"), "calendar_state": (sc or {}).get("calendar"),
                              "calendar_account": CALENDAR.get(p["owner"]) or "Elle calendar not linked",
                              "state": ("linked" if sc else "card made, waiting for Self sync (~15 s)")}
                PB.set_link_ids(p["id"], self_task_id=(sc or {}).get("id"), war_map_id=("war-map:" + sc["id"]) if sc else None,
                                cal_event_id=((sc or {}).get("event_id") or (f"pending:{sc['id']}" if sc and sc.get("calendar") not in (None, "local_only") else None)),
                                sync=sync_state)
        except Exception as exc:  # noqa: BLE001
            out["errors"].append((p["id"], f"{type(exc).__name__}: {str(exc)[:200]}"))
    return out


def status() -> dict:
    d = PB._read()
    return {"problems": len(d["problems"]),
            "linked": sum(1 for p in d["problems"] if p.get("self_task_id")),
            "waiting": [p["id"] for p in d["problems"] if p["status"] != "solved" and not p.get("self_task_id")]}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    print(json.dumps(sync(dry="--dry" in sys.argv) if cmd == "sync" else status(), indent=1, default=str))
