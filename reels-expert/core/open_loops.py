"""v226 open-loop closer (Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops").

One timer (reels-open-loops, 15 min, root) runs two registries:
  ACTIONS  name -> fn(dry: bool) -> dict      safe, idempotent data steps (baseline auto-capture, renewal snapshot)
  CHECKS   name -> fn() -> None | dict | list[dict]
           each dict = {"key": stable id, "title": str, "details": str (< 7900 chars), "owner": "you"|"coo"|"chief"|...,
                        optional "sticky": True  (never auto-closed: a person closes it on the board),
                        optional "existing": "wp_..." (an open board card already asks this: track it, create nothing)}
           None / [] = condition clear -> a card this module opened closes itself (done, with evidence).
Cards go through work_planning.apply like core/market_desire.sync_cards (v225). State: state/open_loop_cards.json
(written by this root timer only; no connector tool writes it, so no write-guard grant is needed).
To add a check from another module: OL.CHECKS["my_check"] = fn  (or append to EXTRA_CHECKS below).
CLI: python3 core/open_loops.py cards [--dry] | status
Never: lifts the Stories hold, changes caps / rule values / Autopilot / logins / AdsPower / mappings / Brand Core, fills
warm-up handles, posts anything, or spends credits."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
CARDS = STATE / "open_loop_cards.json"
OWNER_V226 = 'Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops"'
RID = "v226-loop-"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> str:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()


# ---------------------------------------------------------------- actions
def act_baseline(dry: bool) -> dict:
    import attention_baseline as AB
    return {"baselines": AB.autocapture(dry=dry)}


def act_retention(dry: bool) -> dict:
    import retention as R
    if dry:
        b = R.build(use_snapshot=False)
        return {"retention": {"status": b.get("status"), "accounts": len(b.get("accounts") or []), "would_snapshot": b.get("status") != "not_connected"}}
    b = R.snapshot()
    return {"retention": {"status": b.get("status"), "accounts": len(b.get("accounts") or [])}}


ACTIONS = {"baseline_autocapture": act_baseline, "retention_snapshot": act_retention}


# ---------------------------------------------------------------- checks
def chk_baseline_waiting():
    """Item 4: a Stage A+ Test with no comparable read to capture from -> the Analyst knows what read is missing."""
    import attention_baseline as AB
    rows = [b for b in AB.review_all() if b.get("current_status") == "waiting_for_reads"]
    return [{"key": f"baseline-wait:{b['test_id']}", "owner": "analyst",
             "title": f"Gate 1: {b['test_id']} has no attention baseline yet (waiting for a 48 h read)",
             "details": (f"{b['test_id']} ({b.get('stage')}) has no frozen attention baseline and no comparable Reel locked at the"
                         " 48-hour read in the 30 days before it, so nothing can be frozen (numbers are never invented). The"
                         " open-loops timer freezes it automatically on the first pass after such a read lands"
                         " (core/attention_baseline.autocapture). Check the account's read sync (marketing_tracking_check)."
                         " This card closes itself.")} for b in rows]


def chk_retention():
    """Item 6: the month-1 renewal loop needs the HoleAI stats link + creator ID; ask only when the server lacks them."""
    import retention as R
    c = R.connection()
    if c["connected"]:
        return None
    miss = [k for k, v in c["have"].items() if not v]
    return {"key": "retention-connect", "owner": "you",
            "title": "Decide: give the HoleAI stats link + creator ID for the month-1 renewal loop",
            "details": ("The month-1 renewal loop (paid again 25-45 days after subscribing) reads HoleAI's chat stats per Stacked"
                        f" link. The server is missing: {', '.join(miss)}. Vincent or Elle: send the creator ID (st_user_...)"
                        " and the stats link; F.M saves them in the slot state/retention_config.json (stats_url, creator_id;"
                        " the token stays in the server .env). Nobody logs in anywhere for this. The card closes itself"
                        " once the server can read the stats.")}


def chk_warmup_day2():
    """Item 12: a live warm-up account will need the Day 2 handle list and it is empty -> card before the session."""
    import warmup as W
    st = W.status()
    if W.handles_list().get("n"):
        return None
    need = [a for a in st["accounts"] if a.get("live") and a.get("enrolled") and not a.get("done")]
    if not need:
        return None
    names = ", ".join("@" + str(a.get("handle") or a["account"]) + f" (day {a.get('day') or '?'})" for a in need)
    return {"key": "warmup-day2-empty", "owner": W.settings().get("alert_owner") or "coo",
            "title": "Warm-up: the Day 2 handle list is empty - add handles before the next Day 2 session",
            "details": (f"Live warm-up accounts that reach Day 2: {names}. Day 2 opens the pre-written handle list in random"
                        " order; with an empty list the session is blocked (warmup plan blocker). Elle / the Strategist: add"
                        " the handles with warmup_day2_handles_set (or warmup_handles_set). The bots never pick handles"
                        " themselves. This card closes itself when the list has handles.")}


def _existing(words):
    """An open board card whose title contains every word -> its id (reuse, never duplicate)."""
    import work_planning as WP
    for t in WP.view(include_all=True).get("all_tasks") or []:
        if t.get("status") in ("done", "cancelled"):
            continue
        title = (t.get("title") or "").lower()
        if all(w in title for w in words):
            return t["id"]
    return None


def chk_needs_vincent():
    """NEEDS VINCENT (values / logins only he can give): one clear decision card each. Nothing is changed by the bots."""
    out = []
    q = _existing(["q2-q4"]) or _existing(["fb1", "fb3"])
    out.append({"key": "vincent-fb-q2q4", "owner": "you", "sticky": True, **({"existing": q} if q else {}),
                "title": "Decide: Q2-Q4 - run the one-account AdsPower trial and turn on FB1 / FB2 / FB3 posting?",
                "details": ("Q2 FB1, Q3 FB2, Q4 FB3: marketing_bonus_post refuses with 'AdsPower posting for this account is waiting"
                            " for its one-account trial and the owner's go'. Your answer per account (yes / no / later) in your own"
                            " words; the Publisher records it. Nothing posts until you answer.")})
    out.append({"key": "vincent-gate9-values", "owner": "you", "sticky": True,
                "title": "Decide: Gate 9 values - NET per 1M views target and the minimum margin",
                "details": ("Gate 9 (Macro 9-10 economics) has no target: 'NET per 1M views (mature 30-day cohort)' target is empty,"
                            " and there is no minimum margin for scaling. Give two numbers in your own words: (1) NET per 1M"
                            " views to aim for, (2) the minimum margin % before scaling. The Chief of Staff records them;"
                            " no bot sets them.")})
    try:
        import autoloop as A
        slack = A.slack_status().get("connected")
    except Exception:
        slack = False
    if not slack:
        out.append({"key": "vincent-slack", "owner": "you",
                    "title": "Decide: connect Slack for Autopilot edge-case alerts (needs your login)",
                    "details": ("Autopilot sends you only edge cases (new numbered question, critical alert) through Slack; the"
                                " Slack queue is not connected, so they wait on the dashboard. Needs your Slack login: create an"
                                " Incoming Webhook (https://hooks.slack.com/services/...) for the channel you want and paste it"
                                " in the dashboard Autopilot panel (or give it to F.M). Or reply 'no Slack'. Closes itself"
                                " when connected.")})
    try:
        import funnels as F
        snap = [p for p in F.profiles(include_archived=False, include_bonus=True)
                if p.get("platform") == "snapchat" and p.get("zernio_account_id")]
    except Exception:
        snap = [1]
    if not snap:
        out.append({"key": "vincent-snapchat", "owner": "you",
                    "title": "Decide: connect Snapchat (bonus channel) or drop it",
                    "details": ("The Snapchat bonus channel (Spotlight reposts + the shared Stories through Zernio, beta) has no"
                                " connected account, so it is skipped. Needs your login: connect the Snapchat account in Zernio,"
                                " then say which IG account it is a bonus of. Or reply 'no Snapchat'. Never tested; closes"
                                " itself when a Snapchat channel is connected.")})
    return out


CHECKS = {"baseline_waiting": chk_baseline_waiting, "retention": chk_retention, "warmup_day2": chk_warmup_day2,
          "needs_vincent": chk_needs_vincent}
EXTRA_CHECKS: dict = {}   # other v226 parts register here (same signature)


# ---------------------------------------------------------------- sync
def _state() -> dict:
    try:
        return json.loads(CARDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cards": {}, "runs": []}


def wanted() -> tuple[dict, list]:
    out, errors = {}, []
    for name, fn in {**CHECKS, **EXTRA_CHECKS}.items():
        try:
            r = fn()
        except Exception as exc:  # noqa: BLE001  one broken check never stops the others
            errors.append((name, f"{type(exc).__name__}: {str(exc)[:160]}"))
            continue
        for c in ([r] if isinstance(r, dict) else r or []):
            c = dict(c)
            c["title"], c["details"] = str(c["title"])[:200], str(c["details"])[:7900]
            out[c["key"]] = c
    return out, errors


def sync(dry: bool = False) -> dict:
    import work_planning as WP
    acts = {"actions": {}, "cards": [], "errors": []}
    for name, fn in ACTIONS.items():
        try:
            acts["actions"][name] = fn(dry)
        except Exception as exc:  # noqa: BLE001
            acts["errors"].append((name, f"{type(exc).__name__}: {str(exc)[:160]}"))
    want, errs = wanted()
    acts["errors"] += errs
    state = _state()
    cards = state.setdefault("cards", {})

    def apply(action, **kw):
        for attempt in range(3):
            try:
                return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                    continue
                raise
    for key, c in want.items():
        if key in cards and cards[key].get("status") == "open":
            continue
        if c.get("existing"):
            acts["cards"].append(("reuse", key, c["existing"]))
            if not dry:
                cards[key] = {"task_id": c["existing"], "status": "open", "title": c["title"], "at": _now(), "reused": True,
                              "sticky": True}
            continue
        rid = RID + re.sub(r"[^A-Za-z0-9_.:-]", "-", key) + ("-" + re.sub(r"\D", "", _now())[:12] if key in cards else "")
        acts["cards"].append(("create", key, c["title"]))
        if dry:
            continue
        patch = {"kind": "custom", "owner": c.get("owner") or "you", "scheduled_date": _today(), "links": {},
                 "title": c["title"], "details": c["details"] + f"\n\n(open-loops v226; {OWNER_V226})"}
        try:
            r = apply("create", patch=patch, request_id=rid, reason="v226: close an open loop (" + key + ")")
            cards[key] = {"task_id": r["task"]["id"], "status": "open", "title": c["title"], "at": _now(), "sticky": bool(c.get("sticky"))}
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "request_conflict":
                cards[key] = {"task_id": WP._source_id("manual:" + rid), "status": "open", "title": c["title"], "at": _now(),
                              "sticky": bool(c.get("sticky"))}
            else:
                acts["errors"].append((key, str(exc)[:200]))
    board = None
    failed = {name for name, _ in acts["errors"]}
    for key, c in cards.items():
        if c.get("status") != "open" or key in want or c.get("sticky") or c.get("reused"):
            continue
        if any(key.startswith(p) for p in _keys_of(failed)):   # a check that errored this pass proves nothing
            continue
        acts["cards"].append(("close", key, c["task_id"]))
        if dry:
            continue
        if board is None:
            board = {x["id"]: x for x in WP.view(include_all=True).get("all_tasks") or []}
        t = board.get(c["task_id"])
        if t and t.get("status") not in ("done", "cancelled"):
            try:
                apply("status", task_id=c["task_id"], patch={"status": "done",
                      "done_evidence": f"Condition cleared (open-loops check, {_now()}): {key}."},
                      request_id=RID + "done-" + re.sub(r"[^A-Za-z0-9_.:-]", "-", key) + "-" + c["at"][:16].replace(":", ""),
                      reason="v226: open loop closed")
            except WP.WorkPlanningError as exc:
                acts["errors"].append((key, str(exc)[:200]))
                continue
        c.update(status="closed", closed_at=_now())
    if not dry:
        state["runs"] = (state.get("runs") or [])[-49:] + [{"at": _now(), "cards": acts["cards"], "errors": acts["errors"]}]
        tmp = CARDS.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
        os.chmod(tmp, 0o640)
        tmp.replace(CARDS)
    return acts


_PREFIX = {"baseline_waiting": "baseline-wait:", "retention": "retention-", "warmup_day2": "warmup-day2", "needs_vincent": "vincent-"}


def _keys_of(failed):
    return [_PREFIX.get(n, n) for n in failed]


def status() -> dict:
    s = _state()
    return {"open": {k: v for k, v in s.get("cards", {}).items() if v.get("status") == "open"}, "last_run": (s.get("runs") or [None])[-1]}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    print(json.dumps(sync(dry="--dry" in sys.argv) if cmd == "cards" else status(), indent=1, default=str))
