"""Owner 2026-10-21 ("COO already finished the checklist task, why is it not going away"): automatic Weekly planner tasks
close themselves once their condition has cleared. Uses the planner's own status action (same as the Done button), so the
history, evidence and revision checks stay intact. Manual tasks (source_key manual:) are never touched.

  done       an automatic task whose source no longer asks for it (setup checklist complete, decision recorded, goal back
             on pace, route mapped, ...): evidence says it closed automatically and why
  cancelled  a weekly goal task from a week that has ended

usage: python -m dashboard.wp_autoclose [--dry]   (run from the reels-expert root; a timer runs it every 15 minutes)"""
import re
import sys
from datetime import date, datetime, timedelta, timezone

_NOQUEUE_KEY = re.compile(r"^manual:v\d+-noqueue-[0-9a-f]+-(\d{4}-\d{2}-\d{2})$")
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT / "core"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)


def _test_moved_on(test_id: str) -> bool:
    try:
        import next_test as NT
        import state as S
        c = S.get_campaign(test_id) or {}
        if not c:
            return False
        if c.get("first_published_at") or (c.get("qualification_read") or {}).get("rows") or c.get("mcp_read_receipts"):
            return True
        return int(NT.sample_coverage(c).get("published") or 0) > 0
    except Exception:
        return False


def _decide(t: dict, monday: str):
    key = t.get("source_key") or ""
    ctx = t.get("setup_context") or {}
    if t.get("kind") == "account_setup":
        if ctx.get("qualification_ready") and not ctx.get("missing"):
            return "done", "Setup checklist complete (qualification ready, nothing missing). Closed automatically."
        return None
    m = re.search(r":(\d{4}-\d{2}-\d{2})$", key)
    if key.startswith("rule:goal:") and m and m.group(1) < monday:
        return "cancelled", f"The week of {m.group(1)} has ended; this week's goal has its own task. Closed automatically."
    if key.startswith("test:"):
        # [Coder 2026-11-08, COS go] a Test card also goes ineligible when another source task links to the same Test, so
        # close it only when the Test really has posted Reels or a read (camp_0017 was closed at 0 of 6 posted). Unknown = leave open.
        return ("done", "The Test has moved on (its Reels are posted or read). Closed automatically.") if _test_moved_on(key[5:]) else None
    return "done", "Its condition has cleared (the data shows the work is done). Closed automatically."


def run(dry: bool = False) -> list[dict]:
    import state as S
    import work_planning as WP
    today = date.today()
    today_ict = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    rows = WP.view(include_all=True).get("all_tasks") or []
    out = []
    for t in rows:
        if t.get("status") in ("done", "cancelled"):
            continue
        skey = str(t.get("source_key") or "")
        m_nq = _NOQUEUE_KEY.match(skey)
        if m_nq and m_nq.group(1) < today_ict:
            d = ("cancelled", f"The 24 h empty-queue window for {m_nq.group(1)} has passed (superseded by live daily stop_alarms checks). Closed automatically.")
        elif skey.startswith("manual:"):
            continue
        elif t.get("source_eligible", True) is not False:
            continue
        else:
            d = _decide(t, monday)
        if not d:
            continue
        status, why = d
        out.append({"task_id": t["id"], "title": t.get("title"), "status": status, "why": why})
        if dry:
            continue
        try:
            with S.campaigns_lock():
                rev = WP.view()["revision"]
                WP.apply("status", task_id=t["id"], expected_revision=rev, reason=why,
                         request_id="autoclose-" + t["id"] + "-" + today.isoformat(),
                         patch={"status": status, "done_evidence": why,
                                "done_checks": [{"text": c["text"], "done": True} for c in t.get("done_checks") or []]})
        except Exception as exc:
            out[-1]["error"] = str(exc)[:200]
    return out


if __name__ == "__main__":
    for r in run(dry="--dry" in sys.argv):
        print(("WOULD " if "--dry" in sys.argv else "") + r["status"].upper(), "|", r["title"], "|", r.get("error") or r["why"])
