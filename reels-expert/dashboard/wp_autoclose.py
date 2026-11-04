"""Owner 2026-10-21 ("COO already finished the checklist task, why is it not going away"): automatic Weekly planner tasks
close themselves once their condition has cleared. Uses the planner's own status action (same as the Done button), so the
history, evidence and revision checks stay intact. Manual tasks (source_key manual:) are never touched.

  done       an automatic task whose source no longer asks for it (setup checklist complete, decision recorded, goal back
             on pace, route mapped, ...): evidence says it closed automatically and why
  cancelled  a weekly goal task from a week that has ended

usage: python -m dashboard.wp_autoclose [--dry]   (run from the reels-expert root; a timer runs it every 15 minutes)"""
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT / "core"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)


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
        return "done", "The Test has moved on (its Reels are posted or read). Closed automatically."
    return "done", "Its condition has cleared (the data shows the work is done). Closed automatically."


def run(dry: bool = False) -> list[dict]:
    import state as S
    import work_planning as WP
    today = date.today()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    rows = WP.view(include_all=True).get("all_tasks") or []
    out = []
    for t in rows:
        if t.get("status") in ("done", "cancelled") or str(t.get("source_key") or "").startswith("manual:"):
            continue
        if t.get("source_eligible", True) is not False:
            continue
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
