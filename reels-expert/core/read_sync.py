"""Poll Zernio for every test's assigned Reels until each turns RS.READ_AGE_HOURS (48 h since 2026-10-26; was 72) old (owner 2026-10-14: "Codex assigns the Reel
ids to the test in advance; when it's time it polls the stats, flags what needs manual filling and sends it to the
dashboard"). Run hourly by reels-read-sync.timer on the VPS:

    python -m core.read_sync            # poll, freeze at RS.READ_AGE_HOURS (48 h), notify
    python -m core.read_sync --dry-run  # show what is pending; change nothing

Each run refreshes the Reels still collecting (under RS.READ_AGE_HOURS, or pre-assigned and not published yet), freezes the
ones that reached RS.READ_AGE_HOURS (the equal-age read; reel_schedule.sync_from_zernio), and notifies the owner when a
Reel's manual stats (organic US, profile visits, 3-second watch) become due, plus one reminder a day while they wait.
The Today page shows the same items as "Fill N stats" tasks (core/operating_state.py)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "core", ROOT / "clients"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import notify as N
import reel_schedule as RS
import state as S

MEMO = ROOT / "state" / "read_sync.json"   # which due Reels were already announced, and the last daily reminder per test
LABEL = {"us_pct": "organic US", "profile_visits": "profile visits", "three_second_watch_pct": "3-second watch"}


def _memo() -> dict:
    try:
        return json.loads(MEMO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"announced": {}, "reminded": {}}


def _pending(camp: dict) -> bool:
    rows = (camp.get("qualification_read") or {}).get("rows") or []
    return any(r.get("post_id") and not r.get("locked_at") and r.get("status") != "removed" for r in rows)


def _discarded(camp: dict) -> bool:
    import funnels
    prof = funnels.profile(camp.get("profile_id")) or {}
    return bool(prof.get("discarded") or prof.get("archived") or
                (funnels.OW.enabled() and funnels.OW.qualification_failed(prof)))


def _handle(camp: dict) -> str:
    import funnels
    prof = funnels.profile(camp.get("profile_id")) or {}
    return "@" + prof["ig_handle"] if prof.get("ig_handle") else camp.get("id", "")


FEED_EVERY_S = 6 * 3600


def refresh_feeds(log=print, force: bool = False) -> list[dict]:
    """v166 (owner 2026-10-25): refresh the Zernio Reels feed of every active Instagram account (not archived or
    discarded, 24-char Zernio id, and a feed file already saved, so no account becomes active by this), at most every
    6 hours per account. Test reach (combined_reach) and the scoreboards read these feeds. No auto-enrollment."""
    import re as _re
    import zernio_insights as Z
    feeds = ROOT / "state" / "my_reels"
    out = []
    import stories as _ST   # the one active-account set (Instagram, 24-char Zernio id, saved feed)
    for p in _ST.active_profiles():
        zid = str(p.get("zernio_account_id") or "")
        if (p.get("archived") or p.get("discarded") or p.get("bonus_of") or p.get("platform", "instagram") != "instagram"
                or not _re.fullmatch(r"[0-9a-f]{24}", zid)):
            continue
        f = feeds / f"{p['id']}.json"
        if not f.exists():
            continue
        if not force and time.time() - f.stat().st_mtime < FEED_EVERY_S:
            continue
        try:
            r = Z.sync_profile(p, log=lambda *_a, **_k: None, enroll=False)
            out.append({"profile_id": p["id"], "reels": r.get("reels"), "new": r.get("new")})
        except Exception as exc:  # one account's Zernio trouble never stops the others
            out.append({"profile_id": p["id"], "error": str(exc)[:160]})
            log(f"feed refresh {p['id']}: {str(exc)[:160]}")
    return out


def run(dry_run: bool = False, log=print) -> list[dict]:
    memo = _memo()
    out = []
    now = time.time()
    for camp in S.get_campaigns():
        if camp.get("archived") or camp.get("active") is False or not camp.get("qualification_read"):
            continue
        # A test the owner marked failed, or a discarded account: no polls and no reminders (owner 2026-10-14).
        if camp.get("failed") or _discarded(camp):
            continue
        tid = camp["id"]
        row = {"test": tid, "polled": False}
        if _pending(camp):
            if dry_run:
                row["polled"] = "would poll"
            else:
                try:
                    res = RS.sync_from_zernio(tid)
                    row.update(polled=True, changed=res.get("changed"), frozen=res.get("frozen"))
                except Exception as exc:  # one account's Zernio trouble never stops the others
                    row["error"] = str(exc)[:160]
        # A provider request can finish after the owner archives/fails the Test or
        # discards its account. Do not send reminders from the pre-poll snapshot.
        camp = S.get_campaign(tid)
        if not camp or camp.get("archived") or camp.get("active") is False or camp.get("failed") or _discarded(camp):
            continue
        summary = RS.read_summary(camp) or {}
        # Once the owner has made the call on a test, its missing stats are optional: no reminders.
        due = [] if summary.get("decision") else [d for d in summary.get("due_manual") or [] if d.get("fields")]
        row["due"] = due
        if due and not dry_run:
            announced = set(memo["announced"].get(tid) or [])
            fresh = [d for d in due if str(d["n"]) not in announced]
            stats = sum(len(d["fields"]) for d in due)
            what = "; ".join(f"#{d['n']} {', '.join(LABEL.get(f, f) for f in d['fields'])}" for d in (fresh or due)[:4])
            # Recorded only when the push went out, so nothing is lost while notifications are not set up.
            if fresh:
                if N.push(f"Fill {stats} stat{'s' if stats != 1 else ''} for {_handle(camp)}",
                          f"Read at {RS.READ_AGE_HOURS} hours. From Insights: {what}", tag=f"fill-{tid}", log=log):
                    memo["announced"][tid] = sorted(announced | {str(d["n"]) for d in due})
                    memo["reminded"][tid] = now
            elif now - float(memo["reminded"].get(tid) or 0) > 24 * 3600:
                if N.push(f"Still to fill: {stats} stat{'s' if stats != 1 else ''} for {_handle(camp)}", what,
                          tag=f"fill-{tid}", log=log):
                    memo["reminded"][tid] = now
        out.append(row)
    if not dry_run:
        MEMO.parent.mkdir(parents=True, exist_ok=True)
        MEMO.write_text(json.dumps(memo, indent=1), encoding="utf-8")
        try:  # v166: the saved Zernio Reels feeds (state/my_reels) had no schedule (only the dashboard button)
            refresh_feeds(log=log)
        except Exception as exc:
            log(f"feed refresh failed: {str(exc)[:160]}")
        try:  # Polaris (subscribers / first buyers / NET per 1M views) for 14 days, 30 days and all time
            import polaris as PL
            PL.refresh_all()
        except Exception as exc:
            log(f"polaris refresh failed: {str(exc)[:160]}")
        try:  # Funnel widgets: 7 / 30 days and all time (core/funnel_period.py; ~20 s each live, so never on a page load)
            import funnel_period as FP
            FP.refresh_all()
        except Exception as exc:
            log(f"funnel refresh failed: {str(exc)[:160]}")
        try:  # Real revenue per finished day, for Self Transcendence's Business book (core/business_revenue.py)
            import business_revenue as BR
            BR.refresh()
        except Exception as exc:
            log(f"revenue refresh failed: {str(exc)[:160]}")
        try:  # Weekly KPIs / OKRs: refresh this week's numbers (Today's tasks read them) and send Monday's targets
            import goals as G
            G.view(max_age=0)
            G.weekly_push(log=log)
        except Exception as exc:
            log(f"goals refresh failed: {str(exc)[:160]}")
    return out


if __name__ == "__main__":
    for r in run(dry_run="--dry-run" in sys.argv):
        print(json.dumps(r, default=str))
