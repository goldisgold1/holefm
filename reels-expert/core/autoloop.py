"""Autopilot loop (owner 2026-10-25: "I want my business to run without me, and auto loop until it's proven").

Every hour (reels-autoloop.timer) this reads the next step of every live Test (next_test.guide, the playbook's own logic)
and does what the owner's signed rules allow, through the same code the dashboard buttons use:
  R1 Qualification   QUALIFY on a passing 48-hour read (since 2026-10-26; Production keeps 72 h); V2 once with the best measured US package; REPLACE after a failed V2.
  R2 Stage A         PASS as scored (Attention + USR; PVR is evidence until Stage B, owner 2026-10-26); one USR repair; park a failed cluster (the hourly
                     auto test cards then open the next cluster); Production after a pass; confirm the declared cluster
                     and USR approach before the first batch.
  R3 Accounts        replacement accounts go to the operator as a task (accounts are never created or archived here).
  R8 Stops           anything else, or anything that fails, becomes one numbered exception for the owner; nothing guesses.
It also watches for stalls (no jobs sent while Tests wait, failed-job streaks, posts not live, reads overdue, worker down).

Until the owner signs the rules (dashboard Autopilot card, POST /api/autoloop/sign) it runs in PREVIEW: it records what it
WOULD do and changes nothing. Every action is logged in state/autoloop.json with the rule that made it.

Autopilot mode (owner 2026-10-25: "it only sends me [messages] through Slack for edge cases if needed"): a switch on top of the
signed rules. While it is on, the day guards hold (generation spend per day, Reel jobs per day: past either, new paid jobs
pause until the next UTC day), and the owner hears ONLY edge cases, in Slack: a new numbered question, a critical alert, or a
question a bot raised with marketing_autopilot_raise (state/autopilot_inbox.json). Warnings and routine work stay on the
dashboard and with the bots. Every Slack message goes through one outbox (state/autopilot_outbox.json), sent by relay()
every 5 minutes (reels-autopilot-relay.timer); open questions get one reminder a day.
Run: python -m core.autoloop [--dry | --relay]"""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "state" / "autoloop_policy.json"
STATUS = ROOT / "state" / "autoloop.json"
LOCK = ROOT / "state" / ".autoloop.lock"
QUEUE_DB = "/var/lib/dot-bridge/queue.sqlite"
HEALTH_CFG = Path("/etc/holefm-health.json")

PAUSE = Path("/var/lib/dot-bridge/paid_pause.json")   # the bridge refuses new paid jobs while this file exists
SLACK = ROOT / "state" / "autopilot_slack.json"      # {"webhook": ...}: root only (0600), never shown or sent to the connector
INBOX = ROOT / "state" / "autopilot_inbox.json"      # bots' edge cases (connector tool marketing_autopilot_raise)
OUTBOX = ROOT / "state" / "autopilot_outbox.json"    # every Slack message, sent or waiting
DASH_URL = "https://ai.holeacquisition.com/"
MODE_DEFAULT = {"on": False, "daily_spend_usd": 50}   # wrapup2-1202 WR-3: jobs_per_day = R-JOBS (rules of record), no copy here
BOTS = ("Chief of Staff", "Strategist", "Producer", "Publisher", "Analyst", "Growth")
DEFAULT_RULES = {
    "R1": {"on": True, "incomplete_wait_days": 7},
    "R2": {"on": True},
    "R3": {"on": True, "warm_spares": 2},
    # money rules (owner 2026-10-25): 0 = not set yet; a rule with a blank value does nothing but say so
    "R4": {"on": True, "generation_month_usd": 0, "tools_month_usd": 0},
    "R5": {"on": True, "ppv_min_usd": 0, "ppv_max_usd": 0},
    "R6": {"on": True},
    "R7": {"on": True, "margin_min_pct": 0, "cost_per_net_max_cents": 0, "accounts_max": 0},
    "R8": {"on": True, "failed_jobs_pause": 3, "no_jobs_hours": 24, "post_late_hours": 2},
    # Autopilot-mode rules (owner 2026-10-25): only while Autopilot mode is on; in Approval mode these stay the owner's
    "R9": {"on": True},
    "R10": {"on": True},
    "R11": {"on": True},
    "R12": {"on": True, "rollback_hours": 72},
    "R13": {"on": True},
}
AUTOPILOT_ONLY = ("R9", "R10", "R11", "R12", "R13")
EFFECTIVE = ROOT / "state" / "autopilot_effective.json"   # what the connector's widened tools check (no secrets)
MONEY_KEYS = {"generation_month_usd", "tools_month_usd", "ppv_min_usd", "ppv_max_usd", "margin_min_pct",
              "cost_per_net_max_cents", "accounts_max"}
RULE_TEXT = {
    "R1": "Qualification: six valid Reels with 100+ views each (no reach floor), USR 30%+, clean status and tracking: QUALIFY. A valid V1 under "
          "30%: one V2 with the best measured US package. A valid V2 under 30%: REPLACE (history kept). Autopilot mode "
          "(Vincent 2026-10-26: \"if it after 48 hours failed, when i switch on autopilot u better failed them immediately\"): "
          "a Qualification read that fails at its 48-hour read (too few Reels with 100+ views after the last Reel is 48 h old) "
          "is failed at once: REPLACE, and Elle (COO) gets the task to prepare a new account, with no question (Approval "
          "mode: the owner decides, post more or replace). Evidence still incomplete {incomplete_wait_days} days after it "
          "first needed a call: ask the owner.",
    "R2": "Stage A and its repairs: while you are here, every Stage A call comes to you as a question with the autopilot's "
          "recommendation, and your yes carries it out; in Autopilot mode (you are away) it decides them itself: PASS "
          "as the evaluator scores it (Attention + USR; PVR counts from Stage B), one USR repair inside the 12-Reel cap, close a failed "
          "cluster for that model only (it stays open for other models; the next-ranked cluster's Stage A card follows), confirm the declared cluster and the recommended USR approach.",
    "R3": "Accounts: a replaced account becomes a task for the account operator (Elle, COO) on the work board to prepare a new one; keep {warm_spares} warm "
          "spares. Accounts are never created, archived or logged into by the autopilot.",
    "R4": "Spend: generation (Reel jobs and WaveSpeed runs) at most ${generation_month_usd} a month and fixed costs (tools, "
          "accounts, people) at most ${tools_month_usd}; at the generation cap new paid jobs pause until the next month or a "
          "higher cap. A blank (0) cap is not enforced.",
    "R6": "Stage B and Production run by themselves: after a Stage A pass, Production + Stage B start; Stage B reads are "
          "recorded as scored; Production USR repairs open on the weak episodes only; the rest of the Stage B work (new episodes, "
          "one-change tests, curiosity packages, format changes, new Production versions) goes to the Producer and Strategist bots.",
    "R5": "PPV price band: every PPV the chatbot offers stays between ${ppv_min_usd} and ${ppv_max_usd}; an offer outside the "
          "band is flagged for the Growth bot and the owner. A blank (0) band is not checked.",
    "R7": "Scale: when every account is stable and this month's margin is at least {margin_min_pct}% with at most "
          "{cost_per_net_max_cents} cents of direct cost per $1 NET, raise the account pool target by one (at most once in "
          "30 days, never above {accounts_max} accounts). Margin or cost past its limit: no scale step, and the owner is "
          "asked whether to roll back. Any blank (0) value turns scaling off.",
    "R9": "Autopilot mode only - lessons: the Analyst's lesson for a decided Test counts as approved before the next batch; "
          "you review the week's lessons on the Autopilot card (Approval mode: you approve each lesson).",
    "R10": "Autopilot mode only - cluster to account: when an account is free (stable Production with room for another "
           "cluster), the next-ranked cluster starts there as a new Stage A (Approval mode: a question with the pick).",
    "R11": "Autopilot mode only - new cluster sources and the first job on an account: the Producer sends them itself, inside "
           "the daily limits (Autopilot mode: spend a day, Reel jobs a day) and the R4 caps; the bridge refuses a job past "
           "either (Approval mode: you approve them).",
    "R12": "Funnel tests stay human (Vincent 2026-10-26: \"funnel work stays human, Growth only raises funnel ideas\"): the "
           "Growth bot only raises funnel ideas (marketing_autopilot_raise) and never starts a funnel test, in either mode. A "
           "test Vincent or Elle starts is compared after {rollback_hours} h with the same days before; the result goes to them "
           "and nothing is rolled back by itself.",
    "R13": "Autopilot mode only - PPV prices: the Growth bot may change PPV prices inside the R5 band; a price outside it is "
           "refused, and with no R5 band set no price changes (Approval mode: you approve each change).",
    "R8": "Stops: anything outside these rules, or any action that fails, becomes one numbered question for the owner; the "
          "autopilot waits. Alerts when no job was sent for {no_jobs_hours} h while Tests wait for Reels, {failed_jobs_pause} "
          "jobs in a row fail, a post is {post_late_hours} h past its time and not live, a read is overdue or the worker is down.",
}

# next_test step codes the autopilot acts on, and which rule covers each
ACT = {"QUALIFY_READY": "R1|R2", "QUALIFICATION_V2": "R1", "REPLACE_ACCOUNT": "R1", "REPLACE_ACCOUNT_USR": "R3",
       "USR_REPAIR": "R2", "PARK_AND_NEXT_CLUSTER": "R2",
       "NEXT_CLUSTER": "R2", "PRODUCTION_STAGE_B": "R2", "CHOOSE_CLUSTER": "R2", "CHOOSE_USR_APPROACH": "R2"}
# steps that are the owner's call: they become exceptions (QUALIFICATION_INCONCLUSIVE after R1's wait)
# v179 (stress test 2026-10-26): account / tracking problems are alerts for Elle and Vincent (never silent)
ALERT_ELLE = {"ACCOUNT_RESTRICTED": "critical", "RECONNECT_OR_RETIRE": "critical", "FIX_TRACKING": "edge"}
# v180b (2026-10-26, Vincent 12:19 ICT "profile visits doesnt matter until Stage b"): codes that no longer exist for Stage A.
# The planner never asks or acts on them, and an open question still carrying one is closed as superseded (re-asked from
# the Test's current step).
RETIRED_CODES = {"A_PASS_PENDING_PVR", "RUN_PVR_REPAIR",
                 # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"): every stage
                 "PVR_REPAIR", "PVR_PENDING", "PROD_PVR_PACKAGE", "CAROUSEL_PVR_REPAIR"}
NO_PVR_STAGES = {"stage_a", "usr_repair"}


def _retired(code, stage) -> bool:
    """v180b: True for a step code that is gone after v180 (any stage), or PVR_REPAIR on a Stage A / USR repair Test."""
    return code in RETIRED_CODES   # v221: PVR_REPAIR is retired at every stage (no PVR repairs)


STAGE_A_PASS = {"PASS", "A_PASS_PENDING_PVR"}   # a recorded Stage A pass (A_PASS_PENDING_PVR: legacy records before v180)
ASK = {"QUALIFICATION_INCONCLUSIVE", "UNPROVEN_RETIRE", "OWNER_DECISION", "POSITIONING_REVIEW", "DECIDE_SHORT_SAMPLE",
       "POST_MORE_OR_REVIEW_ACCOUNT",   # v180: too few Qualification Reels with 100+ views: the owner's call
       "OWNER_MARKED_BELOW", "PARENT_REVISION_REVIEW", "REPAIR_BUDGET_USED", "KEEP_STRONG_REPLACE_WEAK"}
WAIT_FIRST = {"QUALIFICATION_INCONCLUSIVE", "DECIDE_SHORT_SAMPLE"}
STAGE_A = {"stage_a", "usr_repair", "pvr_repair"}               # R2: the owner's, or the autopilot's in Autopilot mode
STAGE_B = {"stage_b", "c2", "production", "production_usr_repair"}  # R6: by itself
# Stage B / Production steps that are bot work, not a decision (listed for the Chief of Staff to hand out)
BOT_WORK = {"B_PASS_KEEP_EPISODES": "Producer", "C2_FORMAT_PASS": "Producer", "FRESH_ECS": "Strategist",
            "PVR_MISS": "Strategist", "PROD_PVR_MISS": "Strategist",   # v221: a PVR miss = lesson + next source
            "PROD_C1_HOOK": "Producer", "NEW_PRODUCTION_VERSION": "Producer"}
YES = {"yes", "y", "ok", "okay", "approve", "approved", "go", "do", "sure", "yep", "yeah", "agree", "recommended"}
# v179: the whole answer must be a plain yes (after an optional question number); anything more ("ok wait for Elle first",
# "yes but not today", "go ahead? no") is not a yes.
YES_EXACT = YES | {"yes please", "go ahead", "do it", "yes do it", "ok do it", "okay do it", "yes go", "ok go", "go for it",
                   "approve it", "confirm", "confirmed", "yes confirm", "sounds good", "yes recommended", "ok yes", "yes ok"}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _age_h(stamp: str | None) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))).total_seconds() / 3600
    except (TypeError, ValueError):
        return 0.0


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _save(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    try:  # keep the connector's read access (state ACL rule)
        import shutil
        if path.exists():
            shutil.copymode(path, tmp)
            acl = subprocess.run(["getfacl", "-p", str(path)], capture_output=True, text=True).stdout
            tmp.replace(path)
            subprocess.run(["setfacl", "--set-file=-", str(path)], input=acl, text=True, capture_output=True)
            return
    except Exception:
        pass
    tmp.replace(path)


# ---------------- policy ----------------

def _sha(rules: dict) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()


def policy() -> dict:
    p = _load(POLICY, {"version": 1, "rules": DEFAULT_RULES, "signed": None})
    rules = copy.deepcopy(DEFAULT_RULES)
    for k, v in (p.get("rules") or {}).items():
        if k in rules and isinstance(v, dict):
            rules[k].update({kk: vv for kk, vv in v.items() if kk in rules[k]})
    p["rules"] = rules
    s = p.get("signed") or {}
    p["live"] = bool(s.get("sha") and s["sha"] == _sha(rules))
    p["text"] = {k: RULE_TEXT[k].format(**{kk: (vv if vv or kk not in MONEY_KEYS else "___") for kk, vv in rules[k].items()})
                 for k in rules}
    return p


def _validated(rules: dict | None, cur: dict) -> dict:
    new = copy.deepcopy(cur["rules"])
    for k, v in (rules or {}).items():
        if k not in new or not isinstance(v, dict):
            raise ValueError(f"unknown rule {k}")
        for kk, vv in v.items():
            if kk not in new[k]:
                raise ValueError(f"unknown setting {k}.{kk}")
            if kk == "on":
                if not isinstance(vv, bool):
                    raise ValueError(f"{k}.on must be true or false")
            elif kk in MONEY_KEYS:
                if not isinstance(vv, int) or isinstance(vv, bool) or not 0 <= vv <= 1_000_000:
                    raise ValueError(f"{k}.{kk} must be a whole number from 0 (not set) to 1,000,000")
            elif not isinstance(vv, int) or isinstance(vv, bool) or not 0 < vv <= 1000:
                raise ValueError(f"{k}.{kk} must be a whole number from 1 to 1000")
            new[k][kk] = vv
    if new["R5"]["ppv_min_usd"] and new["R5"]["ppv_max_usd"] and new["R5"]["ppv_min_usd"] > new["R5"]["ppv_max_usd"]:
        raise ValueError("R5: the lowest PPV price is above the highest")
    if new["R7"]["margin_min_pct"] > 100:
        raise ValueError("R7: margin is a percentage (0-100)")
    return new


def sign(rules: dict | None, by: str = "owner", words: str = "") -> dict:
    """The owner signs the rules (dashboard). Signing a changed rule set re-signs it; unsign() goes back to preview."""
    cur = policy()
    new = _validated(rules, cur)
    data = {"version": 1, "rules": new, "signed": {"by": by, "at": _now(), "sha": _sha(new), "words": str(words or "")[:300]},
            "mode": cur.get("mode") or {}, "lessons_reviewed": cur.get("lessons_reviewed")}
    _save(POLICY, data)
    write_effective()
    return policy()


def save_rules(rules: dict | None, by: str = "owner") -> dict:
    """Owner 2026-10-25: save rule values without signing. Unsigned rules stay in preview; changing signed rules puts the
    autopilot back in preview (the signature no longer matches) until the owner signs again. Autopilot mode is untouched,
    but it only acts while the rules are signed."""
    cur = policy()
    new = _validated(rules, cur)
    raw = _load(POLICY, {"version": 1, "signed": None})
    raw["rules"] = new
    raw.setdefault("saved_values", {})
    raw["saved_values"] = {"by": by, "at": _now()}
    _save(POLICY, raw)
    write_effective()
    p = policy()
    p["needs_signature"] = not p["live"]
    return p


def live_money(m: dict | None) -> dict:
    """Owner 2026-10-25: the cost list is read on every call (it was only refreshed by the hourly run). Generation and NET
    stay from the last run; fixed costs and everything derived from them are recomputed from state/costs.json now."""
    m = dict(m or {})
    try:
        import money as MO
        c = MO.costs()
    except Exception:
        return m
    fixed = {k: round(sum(float(i.get("usd_month") or 0) for i in c["items"] if i.get("kind") == k), 2) for k in MO.KINDS}
    total = round(sum(fixed.values()), 2)
    net, gen = m.get("net"), float(m.get("generation") or 0)
    direct = round(gen + total, 2)
    m.update(fixed=fixed, fixed_total=total, fixed_items=len(c["items"]), fixed_updated=c.get("updated"), direct_cost=direct,
             margin_pct=round(100 * (net - direct) / net, 1) if net else None,
             cost_per_net=round(direct / net, 3) if net else None, profit=round((net or 0) - direct, 2),
             fixed_source="cost list, read live")
    try:   # v167 (bots' dry check 2026-10-25): money.net is Stacked period=month = a ROLLING 30 days, not calendar month-to-date, so no pace
        import calendar
        g = json.loads((ROOT / "state" / "goals.json").read_text(encoding="utf-8"))
        target = float(((g.get("modes") or {}).get("scale") or {}).get("monthly_net") or 0) or None
        src = "goals.json modes.scale.monthly_net"
        try:   # goal-month-v1 (PC Claude 2026-11-07, leak audit "Yes, fix all"): this month's R-GOAL target (goals_plan net-YYYY-MM)
            from zoneinfo import ZoneInfo
            gp = json.loads((ROOT / "state" / "goals_plan.json").read_text(encoding="utf-8"))
            mk = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m")
            sg = next((x for x in gp.get("goals") or [] if x.get("id") == f"net-{mk}" and not x.get("archived")), None)
            if sg and float(sg.get("target") or 0) > 0:
                target = float(sg["target"])
                src = f"goals_plan.json net-{mk}, R-GOAL path ({'plan' if sg.get('draft') else 'signed'})"
        except Exception:  # noqa: BLE001  keep the goals.json number
            pass
        now = datetime.now(timezone.utc)
        dim = calendar.monthrange(now.year, now.month)[1]
        day = now.day - 1 + (now.hour * 3600 + now.minute * 60) / 86400
        n = float(net or 0)
        expected = round(target * day / dim, 2) if target else None
        m["goal"] = {"label": f"Monthly NET goal ({src})", "target_monthly_net": target,
                     "net_rolling_30d": round(n, 2), "period": "rolling 30 days (Stacked period=month), not calendar month-to-date",
                     "gap_to_target": round(target - n, 2) if target else None,
                     "pct_of_target": round(100 * n / target, 1) if target else None,
                     "note": "NET = Stacked/HoleAI NET (Telegram is reported gross, separately, until its fees are known)."}
    except Exception as exc:
        m["goal"] = {"error": str(exc)[:160]}
    # COS brief 2026-11-05: the calendar-month NET (succeeded Stacked transactions from the 1st, ICT) next to the rolling
    # 30 days. R7 is a signed rule and still reads the rolling numbers (margin_pct, cost_per_net); only Vincent switches it.
    try:
        import stacked_month as SM
        c = SM.current()
        cal = c.get("net") if c.get("month") == datetime.now(SM.ICT).strftime("%Y-%m") else None
        m["net_label"] = "NET last 30 days (Stacked analytics period=month, rolling)"
        m["calendar_month"] = {
            "month": c.get("month"), "net": cal, "transactions": c.get("count"), "by_type": c.get("by_type"),
            "tz": c.get("tz"), "read": c.get("read_ict"), "source": SM.LABEL,
            "margin_pct": round(100 * (cal - direct) / cal, 1) if cal else None,
            "cost_per_net": round(direct / cal, 3) if cal else None,
            "profit": round((cal or 0) - direct, 2),
            "r7_reads": "the last-30-days numbers (margin_pct, cost_per_net); switching R7 to the calendar month is Vincent's call"}
        if isinstance(m.get("goal"), dict) and "error" not in m["goal"]:
            m["goal"]["net_calendar_month"] = cal
            t = m["goal"].get("target_monthly_net")
            if t and cal is not None:   # goal-month-v1: progress on the R-NET number; the rolling 30 days stays as context
                m["goal"].update(gap_to_target=round(t - cal, 2), pct_of_target=round(100 * cal / t, 1),
                                 period="calendar month to date, ICT (R-NET); net_rolling_30d is context only")
    except Exception as exc:  # noqa: BLE001
        m["calendar_month"] = {"error": str(exc)[:160]}
    return m


def unsign(by: str = "owner") -> dict:
    p = policy()
    m = dict(p.get("mode") or {})
    if m.get("on"):  # Autopilot mode needs signed rules
        m.update(on=False, off_at=_now(), off_by=by + " (rules back in preview)")
    _save(POLICY, {"version": 1, "rules": p["rules"], "signed": None, "unsigned": {"by": by, "at": _now()}, "mode": m,
                   "lessons_reviewed": p.get("lessons_reviewed")})
    write_effective()
    return policy()


# ---------------- Autopilot mode ----------------

def _rjobs_default() -> int | None:
    """wrapup2-1202 WR-3: the day limit for Reel jobs when no Autopilot setting is saved = R-JOBS in the rules of record
    (state/rules_of_record.json; its seed in core/rules_of_record.py when the table cannot be read). Vincent Nov 5: "Bridge jobs:
    50 a day (Autopilot mode setting)". It used to be a copy here (8, the Producer's wake cap)."""
    try:
        import rules_of_record as RR
        for rows in (((RR.load() or {}).get("rules") or []), [{"id": i, "value": v} for _a, i, _t, v, _s, _c in RR.SEED_RULES]):
            v = next((r.get("value") for r in rows if isinstance(r, dict) and r.get("id") == "R-JOBS"), None)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return int(v)
    except Exception:  # noqa: BLE001  no rule can be read: no number is invented
        pass
    return None


def mode() -> dict:
    m = dict(MODE_DEFAULT)
    saved = (_load(POLICY, {}).get("mode")) or {}
    if "jobs_per_day" not in saved:   # wrapup2-1202 WR-3: the saved Autopilot setting wins; else R-JOBS
        m["jobs_per_day"] = _rjobs_default()
    m.update({k: v for k, v in saved.items()})
    return m


def set_mode(on: bool | None = None, by: str = "owner", **settings) -> dict:
    """Turn Autopilot mode on or off and set its day guards. On needs signed (live) rules."""
    p = policy()
    m = mode()
    for k, v in settings.items():
        if k not in ("daily_spend_usd", "jobs_per_day"):
            raise ValueError(f"unknown Autopilot mode setting {k}")
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 100_000:
            raise ValueError(f"{k} must be a whole number from 0 (no limit) to 100,000")
        m[k] = v
    if on is not None:
        if on and not p["live"]:
            raise ValueError("sign the rules first: Autopilot mode runs on the signed rules")
        if bool(on) != bool(m.get("on")):
            m.update(on=bool(on), **({"on_at": _now(), "on_by": by} if on else {"off_at": _now(), "off_by": by}))
            m["history"] = (list(m.get("history") or []) + [{"on": bool(on), "at": _now(), "by": by}])[-200:]
    raw = _load(POLICY, {"version": 1, "rules": p["rules"], "signed": None})
    raw["mode"] = m
    _save(POLICY, raw)
    write_effective()
    return mode()


def write_effective() -> dict:
    """The few facts the connector's widened tools check (R11-R13), refreshed on every sign, mode change and run."""
    p = policy()
    m = mode()
    r = p["rules"]
    on = bool(p["live"] and m.get("on"))
    try:
        import funnel_tests as FT
        running = [{k: t.get(k) for k in ("id", "page_id", "account_id", "ends_at")} for t in FT.running()]
    except Exception:
        running = []
    eff = {"at": _now(), "rules_live": bool(p["live"]), "autopilot_mode": on,
           "rules": {k: bool(on and r[k]["on"]) and k != "R12" for k in AUTOPILOT_ONLY},   # v179: funnel work stays human
           "funnel_tests": "human only (Vincent 2026-10-26): bots raise funnel ideas, never start a funnel test",
           "ppv_band": [r["R5"]["ppv_min_usd"], r["R5"]["ppv_max_usd"]] if r["R5"]["on"] else [0, 0],
           "rollback_hours": r["R12"]["rollback_hours"], "daily_spend_usd": m.get("daily_spend_usd"),
           "jobs_per_day": m.get("jobs_per_day"), "funnel_tests_running": running}
    try:   # ap1128 K Task 3.1: the per-model, per-stage scope rides along (the global mode above stays the master)
        import autopilot_scope as _SC
        eff["scope"] = _SC.snapshot()
    except Exception as exc:  # noqa: BLE001  unreadable = every stage manual for the readers
        eff["scope"] = {"readable": False, "unknown": "manual", "error": str(exc)[:160]}
    try:   # stagea-room-1202 SIM-9: the test credit room for the dot-bridge (its draft / approve refuse test jobs past n)
        import next_test as _NT
        eff["test_room"] = _NT.test_room_block()
    except Exception as exc:  # noqa: BLE001  unreadable = no room: the bridge refuses test drafts
        eff["test_room"] = {"n": 0, "why": f"test room block failed ({type(exc).__name__}: {str(exc)[:120]})", "read_at": _now()}
    try:
        _save(EFFECTIVE, eff)
        EFFECTIVE.chmod(0o644)
    except OSError:
        pass
    _mirror_effective(eff)
    return eff


BRIDGE_EFFECTIVE = Path("/var/lib/dot-bridge/autopilot_effective.json")


def _mirror_effective(eff: dict) -> None:
    """v182b: the dot-bridge cannot read /home (systemd InaccessiblePaths), so it reads this copy for the R11 day limits.
    Same values, written only for the real state file (never from a test's temporary one)."""
    if EFFECTIVE != ROOT / "state" / "autopilot_effective.json" or not BRIDGE_EFFECTIVE.parent.is_dir():
        return
    try:
        tmp = BRIDGE_EFFECTIVE.with_name(BRIDGE_EFFECTIVE.name + ".tmp")
        tmp.write_text(json.dumps(eff, indent=1, ensure_ascii=False) + "\n")
        tmp.chmod(0o644)
        os.replace(tmp, BRIDGE_EFFECTIVE)
    except OSError:
        pass


def lessons_to_review() -> dict:
    """R9: lessons written while Autopilot mode was on, since the owner's last weekly review."""
    hist = mode().get("history") or []
    reviewed = (_load(POLICY, {}).get("lessons_reviewed") or {}).get("at") or "1970-01-01T00:00:00Z"

    def on_at(stamp):
        state = False
        for h in hist:
            if h["at"] <= stamp:
                state = h["on"]
        return state
    rows = []
    for tid, notes in (_load(ROOT / "state" / "test_learnings.json", {}) or {}).items():
        for n in notes or []:
            at = str(n.get("at") or "")
            if at > reviewed and on_at(at):
                rows.append({"test_id": tid, "learned": n.get("learned"), "tags": n.get("tags") or [], "at": at, "by": n.get("by")})
    return {"since": reviewed, "count": len(rows), "lessons": sorted(rows, key=lambda x: x["at"])[-50:]}


def lessons_reviewed(by: str = "owner") -> dict:
    raw = _load(POLICY, {})
    raw["lessons_reviewed"] = {"at": _now(), "by": by}
    _save(POLICY, raw)
    return lessons_to_review()


def slack_status() -> dict:
    if not SLACK.exists():
        return {"connected": False, "hint": None, "set_at": None}
    try:
        d = json.loads(SLACK.read_text(encoding="utf-8"))
    except PermissionError:  # the connector may not read the webhook file; it exists only while connected
        return {"connected": True, "hint": None, "set_at": None}
    except (OSError, ValueError):
        return {"connected": False, "hint": None, "set_at": None}
    w = str(d.get("webhook") or "")
    return {"connected": bool(w), "hint": ("…" + w[-4:]) if w else None, "set_at": d.get("at")}


def set_slack(webhook: str, by: str = "owner") -> dict:
    w = str(webhook or "").strip()
    if w and not w.startswith("https://hooks.slack.com/services/"):
        raise ValueError("paste the Slack Incoming Webhook URL (it starts with https://hooks.slack.com/services/)")
    if not w:
        SLACK.unlink(missing_ok=True)
        return slack_status()
    SLACK.touch(mode=0o600)
    SLACK.chmod(0o600)
    SLACK.write_text(json.dumps({"webhook": w, "by": by, "at": _now()}), encoding="utf-8")
    return slack_status()


def _slack_send(text: str) -> str | None:
    """Post one message to the owner's Slack webhook. Returns None when sent, else why not."""
    w = str((_load(SLACK, {}) or {}).get("webhook") or "")
    if not w:
        return "Slack not connected"
    import urllib.request
    try:
        req = urllib.request.Request(w, data=json.dumps({"text": text[:3800]}).encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15).read()
        return None
    except Exception as exc:
        return str(exc)[:200]


def _queue(text: str, kind: str, key: str):
    """Add one Slack message to the outbox (once per key)."""
    if not str((_load(SLACK, {}) or {}).get("webhook") or ""):
        return False   # ctrlfix-1107: no Slack webhook is set, so nothing queues (every question is already in the Inbox)
    ob = _load(OUTBOX, {"messages": []})
    if any(x.get("key") == key for x in ob["messages"]):
        return False
    ob["messages"].append({"key": key, "kind": kind, "text": text, "queued_at": _now(), "sent_at": None, "error": None})
    ob["messages"] = ob["messages"][-300:]
    _save(OUTBOX, ob)
    return True


def _ask_text(ex: dict) -> str:
    who = f" ({ex['raised_by']})" if ex.get("raised_by") else ""
    lines = [f"*Q{ex['n']}{who}:* {ex.get('question')}"]
    if ex.get("route"):
        lines.append("For: " + " + ".join(ex["route"]))
    ctx = " · ".join(str(x) for x in (ex.get("test_id") if ex.get("test_id") not in (None, "-") else None, ex.get("account")) if x)
    if ctx:
        lines.append(ctx)
    if ex.get("why"):
        lines.append("Why: " + str(ex["why"])[:500])
    for i, o in enumerate(ex.get("options") or []):
        lines.append(f"{chr(65 + i)}. {o}")
    if ex.get("recommendation"):
        lines.append("Recommended: " + str(ex["recommendation"]))
    lines.append(f"Answer on the Autopilot card ({DASH_URL}) or tell the Chief of Staff \"{ex['n']} <your answer>\".")
    return "\n".join(lines)


def _supersede_retired(st: dict, now: str, tests: dict | None = None) -> list[int]:
    """v180b: open questions whose code no longer exists after v180 (A_PASS_PENDING_PVR, RUN_PVR_REPAIR, PVR_REPAIR on a
    Stage A / USR repair Test) are closed as superseded; the planner re-asks from the Test's current step."""
    done = []
    for k, ex in (st.get("exceptions") or {}).items():
        if not isinstance(ex, dict) or ex.get("status") != "open" or k.startswith("bot:"):
            continue
        code = ex.get("code")
        if code not in RETIRED_CODES:
            continue
        ex.update(status="resolved", resolved_at=now, resolution="superseded",
                  superseded_reason="v180: PVR is not a Stage A KPI (Vincent 2026-10-26 12:19 ICT); v221: no PVR repairs at any stage"
                                    " (Vincent 2026-10-28 19:42 ICT); re-asked from the current step")
        done.append(ex.get("n"))
    return done


def _ingest_inbox(st: dict) -> list[dict]:
    """Bots' raised questions become numbered questions (one per bot and question while it is open)."""
    new = []
    for it in (_load(INBOX, {"items": []}).get("items") or []):
        key = "bot:" + str(it.get("request_id"))
        if key in st["exceptions"]:
            continue
        same = next((e for e in st["exceptions"].values() if e.get("status") == "open" and e.get("raised_by") == it.get("bot")
                     and str(e.get("question", "")).strip().lower() == str(it.get("question", "")).strip().lower()), None)
        if same:
            st["exceptions"][key] = {"id": key, "status": "merged", "into": same["n"]}
            continue
        n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
        ex = {"n": n, "id": key, "test_id": it.get("test_id") or "-", "account": it.get("account"), "code": "BOT_QUESTION",
              "question": it.get("question"), "why": it.get("evidence"), "options": it.get("options") or [],
              "recommendation": it.get("recommendation"), "raised_by": it.get("bot"), "level": it.get("level") or "edge",
              "status": "open", "since": it.get("at") or _now()}
        st["exceptions"][key] = ex
        new.append(ex)
    return new


def relay() -> dict:
    """Every 5 minutes: bots' questions in, Slack messages out (Autopilot mode on), one reminder a day for open questions."""
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        st = _load(STATUS, {"actions": [], "exceptions": {}, "seen": {}, "done": {}})
        st.setdefault("exceptions", {})
        on = mode().get("on") and policy()["live"]
        new = _ingest_inbox(st)
        if on:
            for ex in new:
                _queue(("🔴 " if ex.get("level") == "critical" else "") + _ask_text(ex), "question", f"q:{ex['id']}")
            waiting = sorted([e for e in st["exceptions"].values() if e.get("status") == "open" and _age_h(e.get("since")) >= 24],
                             key=lambda e: e.get("n", 0))
            day = time.strftime("%Y-%m-%d", time.gmtime())
            if waiting and st.get("reminded") != day and time.gmtime().tm_hour >= 15:
                _queue("Still waiting on you:\n" + "\n".join(f"Q{e['n']}: {e.get('question')}" for e in waiting[:10])
                       + f"\nAnswer on the Autopilot card ({DASH_URL}).", "reminder", f"remind:{day}")
                st["reminded"] = day
        _save(STATUS, st)
        sent = errors = 0
        ob = _load(OUTBOX, {"messages": []})
        for msg in ob["messages"]:
            if msg.get("sent_at") or (msg.get("tries") or 0) >= 12 or not on:
                continue
            err = _slack_send(msg["text"])
            msg["tries"] = (msg.get("tries") or 0) + 1
            if err:
                msg["error"] = err
                errors += 1
                if err == "Slack not connected":
                    msg["tries"] -= 1  # waits for the webhook without using up its tries
                    break
            else:
                msg.update(sent_at=_now(), error=None)
                sent += 1
        _save(OUTBOX, ob)
        return {"mode_on": bool(on), "new_questions": len(new), "sent": sent, "errors": errors}


def _day_guard(m: dict, live: bool) -> tuple[list[dict], list[dict]]:
    """Autopilot mode's day guards: past the daily spend or jobs-per-day limit, new paid jobs pause until the next UTC day."""
    alerts, acts = [], []
    if not (m.get("on") and live):
        cur = _load(PAUSE, None) if PAUSE.exists() else None
        if cur and cur.get("by") == "autopilot mode":
            PAUSE.unlink(missing_ok=True)
            acts.append({"at": _now(), "rule": "mode", "test_id": "-", "code": "RESUME_PAID_JOBS", "result": "Autopilot mode off: paid jobs resumed"})
        return alerts, acts
    import money as MO
    d = MO.day()
    jobs = 0
    try:
        midnight = time.time() - time.time() % 86400  # 00:00 UTC
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True)
        jobs = db.execute("select count(*) from jobs where created_at >= ?", (midnight,)).fetchone()[0]
        db.close()
    except sqlite3.Error:
        pass
    why = []
    if m.get("daily_spend_usd") and d["generation"] >= m["daily_spend_usd"]:
        why.append(f"generation ${d['generation']:.2f} today reached the ${m['daily_spend_usd']} daily limit")
    if m.get("jobs_per_day") and jobs >= m["jobs_per_day"]:
        why.append(f"{jobs} Reel jobs today reached the {m['jobs_per_day']} a day limit")
    cur = _load(PAUSE, None) if PAUSE.exists() else None
    if why:
        alerts.append({"id": f"day_guard:{d['day']}", "level": "warning", "owner": "Chief of Staff",
                       "title": "Autopilot mode: new paid jobs paused for today: " + "; ".join(why),
                       "detail": "They resume at 00:00 UTC by themselves."})
        if not cur:
            PAUSE.write_text(json.dumps({"by": "autopilot mode", "day": d["day"], "at": _now(), "reason": "; ".join(why)}))
            PAUSE.chmod(0o644)
            acts.append({"at": _now(), "rule": "mode", "test_id": "-", "code": "PAUSE_PAID_JOBS", "result": "paid jobs paused for today"})
    elif cur and cur.get("by") == "autopilot mode":
        PAUSE.unlink(missing_ok=True)
        acts.append({"at": _now(), "rule": "mode", "test_id": "-", "code": "RESUME_PAID_JOBS", "result": "new day: paid jobs resumed"})
    return alerts, acts


# ---------------- actions (the same functions the dashboard buttons call) ----------------

def _decide(test_id: str, value: str, rule: str, basis: str, by: str | None = None, owner: str | None = None):
    if str(value).upper() == "NO_RESULT":   # fix1201: no result is its own value, never FAIL. reel_schedule.save_read (pinned) takes only
        import test_close as TC             # PASS / FAIL on a Stage A test and only Reel tests, so the close goes through state's locked writer
        TC.write_no_result(test_id, basis, by or f"rule {rule}", owner=owner)   # simfix-1202: who owns the miss (Making), if named
        return f"{test_id}: decision NO_RESULT" + _end_with_verdict(test_id, "NO_RESULT")
    import reel_schedule as RS
    import state as S
    with S.campaigns_lock():
        camp = S.get_campaign(test_id)
        rows = copy.deepcopy((camp.get("qualification_read") or {}).get("rows") or [])
        payload = RS._read_payload(camp, rows, f"autopilot rule {rule}")
        payload["decision"] = {"value": value, "by": by or f"rule {rule}", "basis": basis[:500]}
        RS.save_read(test_id, payload, expected_campaign=camp)
    return f"{test_id}: decision {value}" + _end_with_verdict(test_id, value)


def _end_with_verdict(test_id: str, value: str) -> str:
    """AUDIT_ENG fixes3 #3a: the end date written with the verdict (core/test_close.write_end; setting verdict_writes_end, OFF =
    nothing). The verdict is already saved: a failed end write is said in the action's result, never hidden, never undoes it."""
    try:
        import test_close as TC
        e = TC.write_end(test_id, value)
        return f"; test ended {e}" if e else ""
    except Exception as exc:  # noqa: BLE001  said in the result line
        return f"; end date NOT written ({type(exc).__name__}: {str(exc)[:120]})"


def _short_no_result(base: dict, tid: str) -> dict | None:
    """AUDIT_ENG fixes3 #3c: a Stage A family reel test short of Reels past its written time closes as NO RESULT (R-NORESULT)
    instead of asking the Producer forever (core/test_close; setting noresult_when_short, OFF = None = as before)."""
    import test_close as TC
    if not TC.on("noresult_when_short"):
        return None
    import state as S
    camp = S.get_campaign(tid) or {}
    if camp.get("evidence_domain") == "carousel":   # fix1201: a carousel one-post test that never got its post, past its written run time
        past, _due, why = TC.carousel_no_post_past_due(camp, TC._now())
        if not past:
            return None
        return {**base, "id": f"{tid}:NO_RESULT", "code": "NO_RESULT", "kind": "decide", "rule": "R2", "value": "NO_RESULT",
                "autopilot_only": True, "by": "rule R2 / R-CAROUSEL-NORESULT (setting noresult_when_short)",
                "basis": (f"NO RESULT (not a measured fail): {why}. A carousel test that never got its post closes and the next card "
                          "follows. Retesting this vertical later is allowed.")[:500],
                "summary": "close as NO RESULT: no carousel post past its written run time (the next card follows)"}
    if camp.get("evidence_domain") not in (None, "reel"):
        return None   # other lanes (funnel, formal repair): not this rule
    # simfix-1202 SIM-1: start + stagea_short_days (default 10), not 5.5 days; Reels made and waiting for their slot are not "short".
    now = TC._now()
    if not TC.short_past_due(camp, now)[0]:
        return None   # inside its limit: nothing is counted (the hourly run stays light)
    made = _reels_made(camp)
    if made is None:   # never a guess: an uncounted test is held, said in the waiting list, and re-checked next hour
        return _hold(base, "NO_RESULT_HELD", "R-NORESULT", "not closed: its made Reels could not be counted",
                     "Past its short-of-Reels limit, but the post queue or the card store could not be read, so its made Reels could "
                     "not be counted; it is not closed as 'Reels never made'")
    past, _due, why = TC.short_past_due(camp, now, made=made)
    if not past:
        return None
    return {**base, "id": f"{tid}:NO_RESULT", "code": "NO_RESULT", "kind": "decide", "rule": "R2", "value": "NO_RESULT",
            "autopilot_only": True, "by": "rule R2 / R-NORESULT (Reels never made: Making)",
            "miss_owner": TC.MISS_OWNER,   # simfix-1202: Making owns this miss, never the vertical (stored on the decision; no card)
            "basis": (f"{why}. NO RESULT (not a measured fail): Making did not get this test its Reels in time; the vertical is not "
                      "judged and may be tested again at once, the lesson is written and the next test starts.")[:500],
            "summary": f"close as NO RESULT: Reels never made ({TC.MISS_OWNER}); the vertical may be tested again"}


def _hold(base: dict, tag: str, rule: str, summary: str, why: str) -> dict:
    """simfix-1202: a planned step that must not act this hour: no verdict, no question, no bot task. run() keeps it in st["waiting"]
    with its reason (rebuilt every hourly run, so it is re-checked each hour), like the phone-read wait."""
    w = {k: base[k] for k in ("test_id", "code", "stage", "account", "cluster") if k in base}
    w.update(id=f"{base['id']}:{tag}", kind="wait", rule=rule, summary=summary,
             title=f"{base.get('account') or base.get('test_id')}: {summary}", why=f"{why}. {base.get('why') or ''}"[:300])
    return w


def _reels_made(camp: dict) -> int | None:
    """simfix-1202 SIM-1: the Reels this test has (test_close.reels_made, the one home of that count); a seam for tests."""
    import test_close as TC
    return TC.reels_made(camp)


REACH_HOLD = {"CHECK_ACCOUNT_STATUS", "ACCOUNT_RESTRICTED", "RECONNECT_OR_RETIRE", "FIX_TRACKING", "CONFIRM_REEL_MAPPING"}


def _reach_floor_fail(base: dict, group: dict, tid: str) -> dict | None:
    """simfix-1202 SIM-2 (decided Dec 2 under Vincent's delegation): a Stage A family batch with every Reel posted and read (the guide's
    AWAIT_REACH) whose combined reach is still under its floor once its last Reel is stagea_reach_wait_days old (default 7) did not win
    attention: it is parked like any attention fail, so the vertical swaps (R-STAGEA-SWAP; R2, the same path as NEXT_CLUSTER).
    Setting reach_floor_close (state/upstream.json; off = None = the wait as before). Never while the account's health, tracking or
    Reel mapping is on hold (low reach there is not a creative result). The floor and the reach are the read's own (reel_schedule)."""
    import test_close as TC
    if not TC.on("reach_floor_close"):
        return None
    if {s.get("code") for s in group.get("steps") or [] if isinstance(s, dict)} & REACH_HOLD:
        return None
    try:   # a read that cannot be scored keeps the wait as before (never a new question on a step that never asked)
        import reel_schedule as RS
        import state as S
        camp = S.get_campaign(tid) or {}
        if camp.get("evidence_domain") not in (None, "reel"):
            return None
        s = RS.read_summary(camp) or {}
        rows = (camp.get("qualification_read") or {}).get("rows") or []
        past, _due, why = TC.reach_floor_due(TC.last_post_at(rows), s.get("combined_reach"), s.get("reach_floor"), TC._now(),
                                             TC.setting_num(TC.REACH_WAIT_DAYS, TC.DEFAULT_REACH_WAIT_DAYS),
                                             float(RS.read_age_for(camp) or TC.DEFAULT_READ_H))   # never before its own read
    except Exception:  # noqa: BLE001
        return None
    if not past:
        return None
    return {**base, "id": f"{tid}:REACH_FLOOR_FAIL", "code": "REACH_FLOOR_FAIL", "kind": "park", "rule": "R2", "owner_call": True,
            "title": "Stage A attention FAIL: the batch never reached its combined-reach floor", "why": why[:250],
            "summary": "attention FAIL (reach floor): park this vertical for her and swap to the next one (R-STAGEA-SWAP)"}


def _carousel_lane_groups(guide: dict, tests: dict) -> list:
    """fix1201: the guide's carousel lane steps that wait on the Test's one post (LANE_CAROUSEL_WAIT) become groups, so the same
    no-result close as a Reel test short of Reels applies (plan -> _short_no_result, setting noresult_when_short). Nothing else from
    the lanes is planned here."""
    out = []
    for ps in (guide or {}).get("lanes") or []:
        tid = ps.get("test_id") if isinstance(ps, dict) else None
        t = (tests or {}).get(tid) or {}
        if ps.get("lane") == "carousel" and ps.get("code") == "LANE_CAROUSEL_WAIT" and t.get("evidence_domain") == "carousel":
            out.append({"test_id": tid, "stage": t.get("ofm_stage"), "account": t.get("profile_id"), "steps": [ps]})
    return out


# acctfail-1201 (Vincent 2026-12-01, his newest words over R-REPLACE-PROPOSAL; PC Claude files the rule text): a failed account test
# records itself and Elle gets ONE card; Vincent gets none. Her card is keyed by the account: request id acctfail-<profile id>, which
# the board stores as source_key "manual:acctfail-<profile id>". core/auto_verdict (finds it, no COO problem beside it),
# core/account_retire (its sweep leaves it open) and core/account_pool (no second "set up the next spare" card) read that key.
ACCTFAIL_KEY = "acctfail-"
ACCTFAIL_WORDS = ('Vincent 2026-12-01: "Its not suppose to ask me, if it pass it pass, and if it fail, it prompt elle to remove it '
                  'from zernios and shit, and tell her to make new account base on the goals"')
MAKE_CARD = '"Make new accounts" card'


def _acctfail_why(a: dict) -> str:
    """Why the account failed, in plain words, with no US share or other positioning number (Elle never sees those)."""
    if str(a.get("by") or "").startswith("owner"):
        return "its test was recorded as failed"
    if a.get("fail_48h") or "48-hour read" in str(a.get("basis") or ""):
        return "too few of its Reels reached 100 views by the 48-hour read"
    if a.get("code") == "REPLACE_ACCOUNT_USR":
        return "two verticals in a row did not reach enough US viewers on it"
    return "its Reels did not reach enough US viewers"


def _acctfail_goal(model, name: str) -> str:
    """How many accounts her goal path still needs, read from the ONE account-demand store (R-ACCOUNT-DEMAND: her Goals number, else
    steer.accounts_plan, R-CAPACITY), the same number as Elle's "Make new accounts" card. Never recomputed here; unreadable = said."""
    try:
        import account_demand as AD
        snap = AD.load().get("snapshot") or {}
        row = next((r for r in snap.get("models") or [] if isinstance(r, dict) and model and r.get("model") == model), None)
        need, target, qualified, make = (int(row[k]) for k in ("need", "target", "qualified", "make"))
    except Exception:  # noqa: BLE001  no snapshot, no row for her or a number missing: said in the card, never guessed
        return f"How many: see your {MAKE_CARD} (the goal numbers could not be read just now)."
    pace = row.get("pace") if isinstance(row.get("pace"), dict) else {}
    goal = f", goal by {pace['label']}" if pace.get("label") else ""
    if need <= 0:
        return f"{name}'s goal has its qualified accounts for now ({qualified} of {target} qualified{goal}); this new account keeps the spares ready."
    return (f"{name}'s goal still needs {need} more qualified account{'s' if need != 1 else ''} ({qualified} of {target} qualified{goal}); "
            f"at today's pass rate that means making about {make}. The live number is on your {MAKE_CARD}.")


def _operator_card(a: dict) -> str:
    """acctfail-1201 (ACCTFAIL_WORDS): a failed account becomes ONE work-board card for Elle (COO), keyed by the account, so the R1 and
    R3 paths, a re-run and the verdict follow-on never make a second one. It says (a) remove @handle from Zernio and from posting,
    (b) make a new account for her model, with her goal path's numbers, (c) start it from the "Make new accounts" card, which opens its
    setup checklist (R-NEW-ACCOUNTS). Its title names Zernio and a new account, so the owner check (autopilot_scope.step_of =
    "accounts") shows it on Elle's views. No US share or money number. The machine never calls Zernio or logs into an account."""
    import account_retire as AR
    import work_planning as WP
    import state as S
    tid = a.get("test_id")
    camp = (S.get_campaign(tid) or {}) if tid else {}
    pid = camp.get("profile_id") or a.get("account") or tid
    try:
        import funnels as F
        row = next((p for p in F.profiles(include_archived=True, include_bonus=True) if str(p.get("id")) == str(pid)), None) or {}
    except Exception:  # noqa: BLE001  the card still goes out, named by its account id
        row = {}
    handle, tag = AR._handle(row), AR._tag(row)
    who = f"@{handle}" if handle else (tag or str(a.get("account") or pid))
    model, name = None, None
    try:
        import models as M
        model = M.of_account(str(pid))
        name = ((M.load().get("models") or {}).get(model) or {}).get("name") if model else None
    except Exception:  # noqa: BLE001  unknown model: the card says "the same model", never a guess
        model = None
    name = name or "the same model"
    day = _ict_day(0)
    rid = "".join(ch if ch.isalnum() or ch in "_.:-" else "-" for ch in f"{ACCTFAIL_KEY}{pid}")[:200]
    links = {}   # no Test link: the Test page shows US share numbers, which Elle never sees
    patch = {"kind": "account_setup", "owner": "coo", "scheduled_date": day,
             "title": f"{who} failed: remove it from Zernio and make a new account for {name}"[:200],
             "details": "\n".join([
                 f"{who} failed ({_acctfail_why(a)}) on {day} ICT. The machine recorded the fail itself and takes the account off "
                 "Accounts (reversible); it never touches Zernio.",
                 f"1. Remove {who} from Zernio and from posting.",
                 f"2. Make a new account for {name}. {_acctfail_goal(model, name)}",
                 f"3. Start it with the Start button on your {MAKE_CARD}: it opens the new account's setup checklist, which you tick "
                 "with Rosie (R-NEW-ACCOUNTS).",
                 f"Tick this card done when {who} is out of Zernio and the new account is started."])[:2000],
             "links": links}
    for attempt in range(2):
        try:
            rev = WP.view(include_all=True)["revision"]
            r = WP.apply("create", patch=patch, expected_revision=rev, request_id=rid,
                         reason=f"acctfail-1201: account failed ({a.get('rule')}); Elle's one card (Vincent 2026-12-01)")
            return f"Elle (COO) card {r['task']['id']}: remove {who} from Zernio, make a new account for {name}"
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt == 0:
                continue
            if getattr(exc, "code", "") == "request_conflict":
                return "Elle (COO) task already on the board"
            if links and attempt == 0 and "Unknown" in str(exc):
                patch["links"] = {}
                continue
            raise
    raise ValueError("could not save the Elle (COO) task")


def _archive_failed(a: dict) -> str:
    """acctfail-1201: R3 (two verticals missed US share on one account) and REPLACE_ACCOUNT past Qualification record no Test
    verdict, so the account leaves Accounts here, through the same reversible archive as R1's verdict follow-on
    (funnels.archive_profile, core/auto_verdict step 3). The R-ACCOUNT-RETIRE sweep then closes its open items and R-SPARES gives
    its slot to a spare. Once only: an archived account is left alone. Never Zernio, never a login."""
    import funnels as F
    import state as S
    pid = a.get("account") or ((S.get_campaign(a.get("test_id")) or {}).get("profile_id") if a.get("test_id") else None)
    row = next((p for p in F.profiles(include_archived=True, include_bonus=True) if str(p.get("id")) == str(pid)), None) if pid else None
    if row is None:   # nothing on Accounts to take off: said in the result, not raised (a raise becomes a question for Vincent)
        return f"account {pid} is not on Accounts: nothing to archive"
    if row.get("archived") or row.get("retired") or row.get("discarded"):
        return f"{pid} already archived"
    F.archive_profile(pid, True)
    try:
        import auto_verdict as AV
        AV.audit("archive_account", pid, f"{a.get('rule')} account replace (acctfail-1201)",
                 f"{a.get('code')} on {a.get('test_id')}: {(a.get('summary') or '')[:200]}; {ACCTFAIL_WORDS}"[:600], AV.ACTOR_ROUTE,
                 {"archived": False}, {"archived": True}, note="reversible: Accounts page Restore / marketing_account_lifecycle unarchive")
    except Exception as exc:  # noqa: BLE001  the archive stands; a missing audit line is said in the result
        return f"{pid} archived on Accounts (reversible; audit line not written: {type(exc).__name__})"
    return f"{pid} archived on Accounts (reversible)"


def _v2(test_id: str, cluster):
    import funnels as F
    import next_test as NT
    import state as S
    if any(t.get("supersedes_test_id") == test_id and not t.get("archived") for t in S.get_campaigns()):
        return f"{test_id}: V2 already exists"
    c = F.create_campaign_version(test_id, {})
    S.upsert_campaign({"id": c["id"], "auto_us_package": NT.us_package_suggestion(cluster), "auto_by": "rule R1"})
    _stamp_new(c["id"], "autoloop rule R1 (V2)", test_id)
    return f"{test_id}: V2 {c['id']} created"


def _stamp_new(test_id, by: str, source_test=None) -> None:
    """ap1128 K Task 2.1: a test this run creates is stamped in test_meta at once (auto_tests.stamp_new never raises)."""
    try:
        import auto_tests as AT
        AT.stamp_new(test_id, by, source_test)
    except Exception:  # noqa: BLE001  a stamp never stops the creation it follows
        pass


def _repair(test_id: str, draft: dict | None, kind: str):
    import funnels as F
    import state as S
    if not draft or draft.get("blocked"):
        raise ValueError((draft or {}).get("blocked") or "no repair draft")
    rt = dict(draft["repair_test"])
    stage = rt.get("ofm_stage") or kind
    if "pvr" in str(stage) or "pvr" in str(kind):   # v221 (Vincent 2026-10-28): no PVR repairs, never opened
        raise ValueError("no PVR repairs (Vincent 2026-10-28): a PVR miss = the lesson + the next source")
    if any(t.get("supersedes_test_id") == test_id and t.get("ofm_stage") == stage and not t.get("archived")
           for t in S.get_campaigns()):
        return f"{test_id}: {kind} already exists"
    src = S.get_campaign(test_id) or {}
    sc = rt.get("strategy_cluster")   # 2026-11-06 PC-Claude: a bare "C1" broke the weekly digest; keep the {id,label} shape
    if sc and not isinstance(sc, dict):
        ssc = src.get("strategy_cluster")
        sc = dict(ssc) if isinstance(ssc, dict) and ssc.get("id") == sc else {"id": str(sc), "label": str(sc)}
    payload = {"name": f"{src.get('name') or test_id} - {kind.replace('_', ' ').upper()}", "profile_id": rt["profile_id"],
               "ofm_stage": stage, "supersedes_test_id": test_id, "strategy_cluster": sc,
               "test_design": rt.get("test_design"), "test_timezone": src.get("test_timezone") or "America/New_York",
               "format": src.get("format")}
    c = F.create_campaign({k: v for k, v in payload.items() if v is not None})
    S.upsert_campaign({"id": c["id"], "auto_repair_draft": {k: draft.get(k) for k in ("rvs", "declaration", "job")},
                       "auto_by": "rule R6" if rt.get("source_stage") == "production" else "rule R2",
                       "repair_of_stage": rt.get("source_stage")})
    _stamp_new(c["id"], f"autoloop ({kind})", test_id)
    return f"{test_id}: {kind} {c['id']} created"


def _park(test_id: str, why: str):
    import funnels as F
    import state as S
    camp = F.fail_campaign(test_id, "parked by rule R2: " + why[:250], True)
    camp = S.get_campaign(test_id)
    try:   # upbank-1125 Task 0.8: the fail belongs to this model only (R-CLUSTER-PER-MODEL)
        import cluster_bank as CB
        import models as M
        model = CB.model_of_test(camp or {}, M.accounts(M.load()))
    except Exception:  # noqa: BLE001
        model = None
    if camp and camp.get("failed"):
        S.upsert_campaign({"id": test_id, "failed": {**camp["failed"], "by": "rule R2"}, "parked": True,
                           **({"parked_for": model} if model else {})})
    try:
        _per = CB.per_model_on()
    except Exception:  # noqa: BLE001
        _per = False
    if not _per:   # the rule in force until R-CLUSTER-PER-MODEL is live
        return f"{test_id}: cluster parked (the next cluster's Stage A card follows from the hourly test cards)"
    who = CB.model_name(model) if model else "this model"
    return (f"{test_id}: cluster closed for {who} (still open for other models; the next cluster's Stage A card follows from the hourly "
            "test cards)")


def _next_cluster(test_id: str, account: str | None):
    """R10: start the next-ranked cluster as a new Stage A on a free account (stable Production, room for another)."""
    import argparse as _ap
    import contextlib
    import io
    import auto_tests as AT
    import state as S
    import test_reels as TR
    last = S.get_campaign(test_id) or {}
    pid = account or last.get("profile_id")
    tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
    live = {str((t.get("strategy_cluster") or {}).get("id") if isinstance(t.get("strategy_cluster"), dict) else t.get("strategy_cluster"))
            for t in tests if t.get("profile_id") == pid and not t.get("archived")}
    pick = getattr(AT, "pick_stage_a", None)   # 2026-11-06 fork C: 1 in 10 Stage A picks explore an untested desire
    top, explore = pick(pid, tests, live) if pick else (AT._top_cluster(pid, tests, live), None)
    if not top or top.get("cluster_id") in live:
        raise ValueError("no ranked cluster left for this account")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        TR.cmd_stage_a(_ap.Namespace(account=pid, cluster=top["cluster_id"], format=None, day1=None))
    made = json.loads(buf.getvalue().strip().splitlines()[-1])
    camp = S.get_campaign(made["test"])
    if camp:
        S.upsert_campaign({**camp, "strategy_cluster": {"id": top["cluster_id"], "label": top.get("label")}, "auto_by": "rule R10"})
    AT._record_auto_picks(made["test"], top)
    if pick:
        AT.record_stage_a_pick(made["test"], top, explore)
    _stamp_new(made["test"], "autoloop rule R10", test_id)
    return f"{pid}: next cluster {top['cluster_id']} started as Stage A {made['test']}" + (" (exploration slot)" if explore else "")


def _production(test_id: str):
    import business_state as BS
    import funnels as F
    c = F.start_production_from_a(test_id)
    if not c or not c.get("id"):   # v185: never a silent "Production None started"
        raise ValueError(f"no Production record was created from {test_id} (start_production_from_a returned nothing)")
    BS.bind_campaign(c)
    _stamp_new(c["id"], "autoloop rule R6 (Production)", test_id)
    return f"{test_id}: Production {c.get('id')} started"


def _confirm_cluster(test_id: str):
    import cluster_choice as CC
    import state as S
    t = S.get_campaign(test_id)
    cc = CC.check(t)
    d = cc.get("declared") or {}
    if not cc.get("applies") or cc.get("confirmed"):
        return f"{test_id}: cluster already confirmed"
    if str(d.get("brand_fit") or "") != "High":
        raise ValueError(f"declared cluster {d.get('cluster_id')} has brand fit {d.get('brand_fit') or 'unknown'}, not High")
    CC.confirm(test_id, d["cluster_id"], by="rule R2", basis="autopilot: declared cluster, brand fit High")
    return f"{test_id}: cluster {d['cluster_id']} confirmed"


def _confirm_usr(test_id: str):
    import cluster_choice as CC
    import state as S
    uc = CC.usr_check(S.get_campaign(test_id))
    if not uc.get("applies") or uc.get("confirmed"):
        return f"{test_id}: USR approach already confirmed"
    CC.confirm_usr(test_id, uc["recommended"], by="rule R2", basis="autopilot: look-loop recommendation")
    return f"{test_id}: USR approach {uc['recommended']} confirmed"


def plan(group: dict, step: dict, rules: dict) -> dict | None:
    """What the autopilot does for one next step: an action, an exception, or None (bot work, not the autopilot's)."""
    code, tid, stage = step.get("code"), group.get("test_id"), group.get("stage")
    if not tid or str(tid).startswith("plan:"):
        return None
    if _retired(code, stage):   # v180b: PVR is not a Stage A KPI; never ask or act on these codes
        return None
    base = {"id": f"{tid}:{code}", "test_id": tid, "code": code, "stage": stage, "account": group.get("account"),
            "title": step.get("title"), "why": (step.get("why") or "")[:300]}
    if code in ROAD:   # ap1128 K: Look, Profile and Production verdicts of a model's road (groups from _road_groups)
        return _plan_road(base, group, step)
    if code == "LANE_CAROUSEL_WAIT":   # fix1201: a carousel one-post test waiting on its post: R-NORESULT past its written run time
        return _short_no_result(base, tid)
    if code == "AWAIT_REACH" and stage in STAGE_A:   # simfix-1202 SIM-2: under the reach floor N days after the last Reel = attention FAIL
        fail = _reach_floor_fail(base, group, tid)
        return _guards(fail, group) if fail else None
    if code == "POST_MORE_OR_REVIEW_ACCOUNT" and stage == "account_qualification":
        fail = _plan_48h_fail(base, group)
        if fail:
            return _guards(fail, group)   # ap1128 Task 0.1 (US guard) + K (replace = a proposal once its rule is live)
    if code in ASK:
        return {**base, "kind": "exception", "rule": "R8"}
    if code in ALERT_ELLE:   # v179: account restricted / Zernio dropped / tracking broken -> alert for Elle and Vincent
        return {**base, "id": f"{group.get('account') or tid}:{code}" if code != "FIX_TRACKING" else base["id"],
                "kind": "exception", "rule": "R8", "level": ALERT_ELLE[code], "route": ["Elle", "Vincent"], "alert": True,
                "title": f"ALERT FOR ELLE: {step.get('title') or code} ({group.get('account') or tid})"}
    if code == "CHECK_ACCOUNT_STATUS":   # Gate 2 WARN: a person checks Account Status; Production waits for it
        return {**base, "id": f"{group.get('account') or tid}:CHECK_ACCOUNT_STATUS", "kind": "bot", "rule": "R8",
                "bot": "Chief of Staff", "summary": (step.get("title") or "Check Account Status") + " (Elle's list; Production waits)"}
    if code == "PRODUCTION_STAGE_B":
        return _plan_production(base, group)
    if code == "ENTER_READINGS" and stage in STAGE_A and not _short_of_reels(tid):
        # 2026-11-06 PC-Claude, Vincent's pick in chat: "tests auto-close on due date" (no result -> lesson -> next test).
        # Stage A / USR repair only (a Qualification close would retire an account). 12 h grace after the read is due.
        late = _hours_past_due(tid)
        if late is not None and late >= NO_RESULT_GRACE_H and _us_unreadable(tid):   # verdicts5 change 1: views read, US share not
            _sv = _stall_void(base, tid, late)   # launch1202 C-VD02: the wait for the phone read ends after 7 days (setting stall_void)
            if _sv:
                return _sv
            return _wait(base, "its Reels are read but the US share is not, so it is not closed as NO RESULT")
        if late is not None and late >= NO_RESULT_GRACE_H:
            return {**base, "id": f"{tid}:NO_RESULT", "code": "NO_RESULT", "kind": "decide", "rule": "R2", "value": "NO_RESULT",
                    "autopilot_only": True, "by": "rule R2 (no result by the due date; Vincent 2026-11-06)",
                    "basis": (f"NO RESULT (not a measured fail): the read was due {late:.0f} h ago and readings are still missing "
                              f"({(base.get('why') or '')[:160]}). Vincent 2026-11-06: a test with no numbers on its due date closes, "
                              "the lesson is written and the next test starts. Retesting this cluster later is allowed."),
                    "summary": "close as NO RESULT on the due date (lesson + next test)"}
    if code in ("ENTER_READINGS", "FINISH_SAMPLE") and stage in STAGE_A and _short_of_reels(tid):
        _nr = _short_no_result(base, tid)   # AUDIT_ENG fixes3 #3c (setting noresult_when_short, OFF = None)
        if _nr:
            return _nr
        # 2026-11-06 PC-Claude (Vincent: make it run by itself): a Stage A / repair Test still short of posted Reels is
        # Producer work, not a missing read (Test 17 sat 5 days at 0 of 6 Reels as "enter the missing readings").
        import next_test as NT
        room = NT.test_credit_room()   # simfix-1202 SIM-4b: the Production credit floor binds on test Reel jobs too
        if not room["ok"]:
            return _hold({**base, "id": f"{tid}:MAKE_REELS", "code": "MAKE_REELS"}, "CREDIT_FLOOR", "R-CREDIT-FLOOR",
                         "test Reels wait: no test credit room today (Production keeps its floor)", room["why"])
        # simfix2-1202 SIM-7: the hand-out carries the room (n test Reel jobs fit today), so the floor binds on every test job, not
        # once per hand-out (sim: 53% of Stage A jobs started past the room). The number rides on the to-do (max_reels) and on the
        # Producer's wake line (job_preflight.label), never in the summary: the Weekly-board card keeps its first title when it is
        # reopened on a later day. n None (no caps file) = as before.
        n = room.get("n")
        cap = (f", at most today's test credit room (the wake item names how many; the rest wait for the next day's room, "
               "R-CREDIT-FLOOR)") if n is not None else ""
        return {**base, "id": f"{tid}:MAKE_REELS", "code": "MAKE_REELS", "kind": "bot", "rule": "R2", "bot": "Producer",
                "max_reels": n,
                "summary": f"make and post this Test's remaining Reels ({tid}){cap}: same stories as its ECs, the Test's US package, "
                           "first frame 75+, Analyst audit 70+, then the Publisher posts 2 a day"}
    if code in BOT_WORK:
        return {**base, "kind": "bot", "rule": "R6", "bot": BOT_WORK[code], "summary": step.get("title")}
    if code == "START_NEXT_CLUSTER":
        return {**base, "kind": "next_cluster", "rule": "R10", "owner_call": True, "autopilot_only": True,
                "summary": "start the next-ranked cluster here as a new Stage A"}
    if code == "PROD_USR_REPAIR":
        return {**base, "kind": "repair", "rule": "R6", "repair": "production_usr_repair",
                "draft": (step.get("proposal") or {}).get("draft"), "summary": "open the Production USR repair on the weak episodes"}
    if code not in ACT:
        return None
    a = _plan_act(base, code, stage, step.get("proposal") or {}, group)
    if a and a.get("kind") == "decide":
        try:   # v231: never decide before the read is due (last Reel + read hours; Test 10 not before Oct 30 22:02 UTC)
            import auto_verdict as AV
            hold = AV.decide_hold(tid)
        except Exception as exc:
            hold = f"read clock unreadable: {str(exc)[:120]}"
        if hold:
            return None
    if a and code in ("CHOOSE_CLUSTER", "CHOOSE_USR_APPROACH"):   # v167 (bots' dry check 2026-10-25): Vincent's call in Approval mode at every
        a["rule"], a["owner_call"] = "R2", True                     # stage (qualification too); R2 decides it only in Autopilot mode
        return a
    if a and a["kind"] != "operator":
        if stage in STAGE_B or code == "PRODUCTION_STAGE_B":
            a["rule"] = "R6"
        elif stage in STAGE_A:
            a["rule"], a["owner_call"] = "R2", True  # asked while the owner is here; decided in Autopilot mode
    return _guards(a, group)   # ap1128 Task 0.1: REPLACE_ACCOUNT / REPLACE_ACCOUNT_USR (US guard); acctfail-1201: never a proposal


_GATE_HOLD = {"CHECK_ACCOUNT_STATUS", "ACCOUNT_RESTRICTED", "RECONNECT_OR_RETIRE", "FIX_TRACKING"}
FAIL_48H_HOLD = {"FIX_TRACKING"}   # v182: broken tracking makes the read itself unreliable: ask, never fail on it


def _qual_read_due(test_id: str) -> tuple[bool, str]:
    """v182: True once a Qualification read is at its 48-hour read: every Reel posted (none scheduled or missing) and
    the LAST Reel at least READ_AGE_HOURS old (the evaluator's own rule)."""
    import reel_schedule as RS
    import state as S
    camp = S.get_campaign(test_id) or {}
    s = RS.read_summary(camp)
    rows = [r for r in ((camp.get("qualification_read") or {}).get("rows") or [])
            if r.get("status") != "removed" and r.get("published_at")]
    ages = [x for x in (RS._hours_since(r["published_at"]) for r in rows) if x is not None]
    if not ages or s.get("rows_absent") or s.get("scheduled"):
        return False, "not every Reel is posted yet"
    last = min(ages)
    if last < RS.READ_AGE_HOURS:
        return False, f"the last Reel is {last:.0f} h old (read at {RS.READ_AGE_HOURS} h)"
    return True, f"the last Reel is {last:.0f} h old (read at {RS.READ_AGE_HOURS} h)"


def _plan_48h_fail(base: dict, group: dict) -> dict | None:
    """v182 (Vincent, direct chat 2026-10-26 17:36 ICT: "if it after 48 hours failed , when i switch on autopilot u better
    failed them immedeityly"): a Qualification read still short of Reels with 100+ views at its 48-hour read is failed
    in Autopilot mode: REPLACE and a task for Elle (COO) to prepare a new account, no question. Approval mode keeps the
    question (run() turns this back into the same exception). None: not at the 48-hour read yet (the usual question)."""
    codes = {s.get("code") for s in group.get("steps") or []}
    if codes & FAIL_48H_HOLD:
        return None
    try:
        due, age = _qual_read_due(base["test_id"])
    except Exception:   # the read cannot be checked: the usual question, never a guess
        return None
    if not due:
        return None
    basis = (f"Autopilot mode, rule R1 (Vincent 2026-10-26 17:36 ICT: \"if it after 48 hours failed, when i switch on "
             f"autopilot u better failed them immediately\"): failed at the 48-hour read, {age}; "
             f"{(base.get('why') or '')[:250]}")
    return {**base, "kind": "decide", "rule": "R1", "value": "REPLACE", "autopilot_only": True, "fail_48h": True,
            "by": "rule R1 (Autopilot mode)", "basis": basis,
            "summary": "fail the 48-hour read: record REPLACE; Elle (COO) prepares a new account"}


# ap1128 Task 0.1 (autopilot wiring plan 2026-11-28): no account replace while US share is not measurable.
# OFF until the owner's rule R-REPLACE-NEEDS-US is in the rules of record (rules_of_record propose with Vincent's words); until
# then every plan is exactly as before. When live, a replace with no US reading becomes ONE question to Vincent with the default
# "keep as is (hold)", so the Chief of Staff applying a default can never turn it into a replace. A US reading = unchanged.
US_GUARD_RULE = "R-REPLACE-NEEDS-US"
US_HOLD_Q = "Replace, or wait for the phone read?"
US_HOLD_DEFAULT = "keep as is (hold)"
US_HOLD_DAYS = 2
REPLACE_CODES = ("REPLACE_ACCOUNT", "REPLACE_ACCOUNT_USR")


US_GUARD_WHY = None   # AUDIT_ENG fixes3 #1 (Nov 30): why the guard holds this run when its rule table could not be read (None = it was read)


def us_guard_on() -> bool:
    """The single on/off check: True while R-REPLACE-NEEDS-US is in the rules of record. AUDIT_ENG fixes3 #1 (Nov 30): an unreadable table
    HOLDS (True: a replace with no US reading becomes the owner's question, default hold) instead of switching the guard off."""
    global US_GUARD_WHY
    US_GUARD_WHY = None
    try:
        import upstream_switches as UP
        return bool(UP.rule_live_strict(US_GUARD_RULE, None))
    except Exception as exc:  # noqa: BLE001  unreadable = the guard holds, with the reason
        US_GUARD_WHY = f"the rule table could not be read ({type(exc).__name__}: {str(exc)[:120]}), so the US guard holds"
        return True


def _read_usr(camp: dict) -> float | None:
    import reel_schedule as RS
    v = RS.read_summary(camp or {}).get("usr")
    return float(v) if v is not None else None


def _us_measured(group: dict) -> float | None:
    """The reach-weighted US share a replace would rest on (the read summary's usr, owner override included), or None when it
    is not measurable or unreadable. REPLACE_ACCOUNT_USR rests on every open Test on the account: None if any has no reading."""
    try:
        import state as S
        camp = S.get_campaign(group.get("test_id")) or {}
        if not camp:
            return None
        if group.get("code") != "REPLACE_ACCOUNT_USR":
            return _read_usr(camp)
        pid = camp.get("profile_id")
        camps = [c for c in S.get_campaigns() if pid and c.get("profile_id") == pid and not c.get("archived")
                 and not c.get("failed") and c.get("ofm_stage") not in (None, "account_qualification")
                 and (c.get("qualification_read") or {}).get("rows")] or [camp]
        vals = [_read_usr(c) for c in camps]
        return None if any(v is None for v in vals) else min(vals)
    except Exception:
        return None


def _is_replace(a: dict | None) -> bool:
    return bool(a) and a.get("kind") in ("decide", "operator") and (a.get("value") == "REPLACE" or a.get("code") in REPLACE_CODES)


US_WAIT = "waiting for the phone read"   # verdicts5 change 1 (Vincent 2026-12-01 "Ok i approve"): unknown US share = wait, never ask


def _wait(base: dict, why: str) -> dict:
    """verdicts5 change 1: no verdict and no question while the US share cannot be read. run() keeps the item in st["waiting"] (rebuilt
    every hourly run, so it is re-checked each hour) and never executes or asks it."""
    w = {k: base[k] for k in ("test_id", "code", "stage", "account", "cluster") if k in base}
    w.update(id=f"{base['id']}:US_WAIT", kind="wait", rule="R-US-WAIT", us_wait=True, summary=US_WAIT,
             title=f"{base.get('account') or base.get('test_id')}: {US_WAIT} (the US share cannot be read yet)",
             why=(f"{why}. No verdict and no question while the US share cannot be read (Vincent 2026-12-01); re-checked every hourly run. "
                  f"{base.get('why') or ''}")[:300])
    return w


STALL_VOID_H = 7 * 24   # launch1202 C-VD02 (Vincent Nov 25 "test need to autodecixe if stuff like pixel go offline"): 7 days, TARGET
STALL_MIN_READS = 3     # under 3 Reels with their US share read = too few to judge (the item's own number)
STALL_FIX = {"who": "Elle", "what": "the Insights phone (Wireless debugging + the PC push) so the US share of each Reel is read",
             "message": "Hi Elle, the Insights phone has not sent US-share reads for a week, so a Stage A test was voided. "
                        "Please bring the phone back online (Wireless debugging + PC push) and check one read comes through."}


def _stall_void(base: dict, tid: str, late: float) -> dict | None:
    """launch1202 C-VD02: a Stage A test waiting for the phone read (views read, US share not) is VOIDED as NO RESULT once the read
    is 7 days past due with under 3 Reels carrying their US share. NO RESULT is never a fail (the vertical may be tested again); the
    action names who owns the fix with a ready message (fix_owner). Setting stall_void (state/upstream.json settings); off = None = the
    wait as before."""
    try:
        import test_close as TC
        if not TC.on("stall_void") or late < STALL_VOID_H:
            return None
        import state as S
        rows = [r for r in ((S.get_campaign(tid) or {}).get("qualification_read") or {}).get("rows") or []
                if isinstance(r, dict) and r.get("status") != "removed" and r.get("published_at")]
        n_us = sum(1 for r in rows if r.get("us_pct") not in (None, ""))
        if n_us >= STALL_MIN_READS:
            return None
    except Exception:  # noqa: BLE001 - unreadable = the wait as before
        return None
    return {**base, "id": f"{tid}:NO_RESULT", "code": "NO_RESULT", "kind": "decide", "rule": "R2", "value": "NO_RESULT",
            "autopilot_only": True, "by": "rule R2 (stalled 7 days without the phone read; setting stall_void)", "fix_owner": dict(STALL_FIX),
            "basis": (f"VOID, NO RESULT (not a fail): the read was due {late:.0f} h ago and only {n_us} of {len(rows)} Reels have their US "
                      f"share. A test waits for the phone read at most 7 days (Vincent 2026-11-25: tests decide by themselves when the phone "
                      f"is offline). Fix owner: {STALL_FIX['who']}, {STALL_FIX['what']}. Retesting this vertical later is allowed."),
            "summary": "void as NO RESULT: 7 days without the phone read (fix owner: Elle, the Insights phone)"}


STALL_CARD_KEY = "stallvoid-phone-"


def _fix_owner_card(a: dict, card=None, now: datetime | None = None) -> str:
    """stagea2-1202 C-VD02 (Vincent Nov 25 "test need to autodecixe if stuff like pixel go offline"; the void shows who owns the fix
    with a ready message). ONE work-board card for Elle (COO) per ISO week, keyed, so several voided tests or a re-run make one card
    (auto_verdict._card: one card per key). It carries the ready message and no number (Elle sees no US share or money numbers)."""
    fo = a.get("fix_owner") or {}
    now = now or datetime.now(timezone.utc)
    key = STALL_CARD_KEY + "%d-W%02d" % now.isocalendar()[:2]
    title = "Insights phone offline: a test could not be read. Please bring the phone back online"
    details = "\n".join([str(fo.get("message") or ""), "", f"What: {fo.get('what') or 'the Insights phone'}.",
                         "Tick this card done when one read has come through from the phone."])
    if card is None:
        import auto_verdict as AV
        card = lambda owner, t, d, k: AV._card("custom", owner, t, d, "", k, True, links_ok=False)   # noqa: E731
    r = card("coo", title, details, key)
    return f"Elle (COO) card {(r or {}).get('id') or key}: phone back online"


def _us_unreadable(test_id) -> bool:
    """verdicts5 change 1: the test's posted Reels are read (views or reach) and only the US share is missing (next_test.us_unreadable,
    the one home of that check). Unreadable = False (the plan stays as it was)."""
    try:
        import next_test as NT
        import state as S
        return bool(NT.us_unreadable(S.get_campaign(test_id) or {}))
    except Exception:  # noqa: BLE001
        return False


def _us_hold(a: dict | None, group: dict) -> dict | None:
    """verdicts5 change 1 (Vincent 2026-12-01): a planned replace while the US share is not measurable is a WAIT ("waiting for the phone
    read"): no verdict, no question to Vincent, planned again next hour. It no longer asks "Replace, or wait for the phone read?" and it
    does not depend on R-REPLACE-NEEDS-US being in the table (a rewritten or removed rule can never turn a wait into a replace).
    A US reading = the plan unchanged."""
    if not _is_replace(a):
        return a
    if _us_measured({**group, "code": a.get("code")}) is not None:
        return a
    return _wait(a, f"Would have: {a.get('summary') or 'replaced this account'}")


def _plan_production(base: dict, group: dict) -> dict | None:
    """v179 (stress test 2026-10-26): R6 starts Production only on a RECORDED Stage A pass and never while Gate 2 is WARN.
    An evaluator pass that is not recorded yet is the R2 call: a question in Approval mode (Vincent's yes records the PASS),
    decided by R2 in Autopilot mode; Production follows on the next hourly run."""
    codes = {s.get("code") for s in group.get("steps") or []}
    if codes & _GATE_HOLD:
        return None   # held: the account check (or alert) comes first
    recorded = group.get("status") == "done" and str(group.get("verdict") or "") in STAGE_A_PASS
    if recorded:
        return {**base, "kind": "production", "rule": "R6", "summary": "start Production from the recorded Stage A pass"}
    return {**base, "id": base["id"] + ":record", "kind": "decide", "rule": "R2", "owner_call": True, "value": "PASS",
            "summary": "record the Stage A PASS (Production then starts by itself, R6)", "then_production": True}


def _plan_act(base: dict, code: str, stage, prop: dict, group: dict | None = None) -> dict | None:
    group = group or {}
    if code == "QUALIFY_READY":
        rule = "R1" if stage == "account_qualification" else "R2"
        value = "QUALIFY" if stage == "account_qualification" else "PASS"
        return {**base, "kind": "decide", "rule": rule, "value": value, "summary": f"record {value}"}
    if code == "QUALIFICATION_V2":
        # drop-qual-1207: standalone Qualification & V2 retired (merged into Stage A)
        return None
    if code == "EXTEND_STAGE_A":
        return {**base, "kind": "wait", "rule": "R-STAGEA", "extend_to_ecs": 12,
                "summary": "Stage A borderline US (18-29.9%): extend cap to 12 distinct ECs (zero RV2)"}
    if code == "REPLACE_ACCOUNT":
        if stage == "account_qualification":
            return {**base, "kind": "decide", "rule": "R1", "value": "REPLACE", "summary": "record REPLACE; operator prepares a new account"}
        if stage == "stage_a" and (prop.get("cross_account_passed") or prop.get("rule") == "R-REPLACE-PROPOSAL"):
            return {**base, "kind": "decide", "rule": "R-REPLACE-PROPOSAL", "value": "REPLACE",
                    "summary": "Stage A US <18% while same vertical passed US >=30% on another account: record REPLACE & prompt Elle"}
        return {**base, "kind": "operator", "rule": "R3", "summary": "replace this account: operator prepares a new one"}
    if code == "REPLACE_ACCOUNT_USR":
        return {**base, "id": f"{group.get('account')}:REPLACE_ACCOUNT_USR", "kind": "operator", "rule": "R3",
                "summary": "two clusters missed USR on this account: operator prepares a replacement"}
    if code == "A_PASS_PENDING_PVR":
        return {**base, "kind": "decide", "rule": "R2", "value": "A_PASS_PENDING_PVR", "summary": "record A_PASS_PENDING_PVR"}
    if code == "USR_REPAIR":   # v221: PVR_REPAIR is retired (no PVR repairs)
        if _live(NO_REPAIR_RULE) and not _stagea_fix_size():   # ap1128 K (D5); launch1202: a US miss with attention passed = R-FIX-SIZE
            return {**base, "kind": "park", "rule": "R2",
                    "summary": f"Stage A missed: close this cluster for this model and swap to the next one (no repair, rule {NO_REPAIR_RULE})"}
        kind = "usr_repair"
        # 2026-11-06 fork C (Vincent: "the rest is good idea"): size the fix to the size of the miss (core/fix_size.py)
        fs = _fix_size(base["test_id"])
        if fs and fs.get("size") == "close":
            return {**base, "kind": "park", "rule": "R2", "fix_size": fs, "why": fs["why"],
                    "summary": "fix size: big miss - close this cluster as FAIL (no repair); the next cluster card follows"}
        draft = prop.get("draft")
        if fs and fs.get("size") == "one_part" and draft:
            import fix_size as FS
            draft = FS.one_part_draft(draft, fs["part"])
        return {**base, "kind": "repair", "rule": "R2", "repair": kind, "draft": draft, "fix_size": fs,
                "summary": f"open the {kind.replace('_', ' ')} Test" + (f" ({fs['size'].replace('_', '-')} fix: {fs['why']})" if fs else "")}
    if code in ("PARK_AND_NEXT_CLUSTER", "NEXT_CLUSTER"):
        n0 = ((prop.get("next_clusters") or [{}])[0] or {})
        nxt = n0.get("cluster_id")
        hot = f" ({n0['heat_hint']})" if n0.get("heat_points") else ""   # [PC Claude 2026-11-07 trends] market heat explains the pick
        return {**base, "kind": "park", "rule": "R2", "summary": f"park this cluster; next: {nxt or 'top-ranked'}{hot}"}
    if code == "CHOOSE_CLUSTER":
        return {**base, "kind": "confirm_cluster", "rule": "R2", "summary": "confirm the declared cluster (brand fit High)"}
    if code == "CHOOSE_USR_APPROACH":
        return {**base, "kind": "confirm_usr", "rule": "R2", "summary": "confirm the recommended USR approach"}
    return None


def _stagea_fix_size() -> bool:
    """launch1202 (Vincent Dec 2: "under 30% us share we need to run usr repair"): the USR_REPAIR step (attention passed, US under 30%)
    is sized by R-FIX-SIZE even while R-STAGEA-NO-REPAIR is in force; that rule's swap stays for an attention fail. One setting,
    next_test.stagea_fix_size (state/upstream.json settings stagea_fix_size); unreadable = as before."""
    try:
        import next_test as NT
        return NT.stagea_fix_size()
    except Exception:  # noqa: BLE001
        return False


def _fix_size(test_id: str) -> dict | None:
    try:
        import fix_size as FS
        import state as S
        return FS.decide(S.get_campaign(test_id) or {})
    except Exception:
        return None


def _record_fix_size(a: dict) -> None:
    fs = a.get("fix_size")
    if not fs:
        return
    try:
        import state as S
        S.upsert_campaign({"id": a["test_id"], "fix_size": {**fs, "action": a["kind"], "at": _now()}})
    except Exception:
        pass


def execute(a: dict) -> str:
    k = a["kind"]
    if a.get("us_hold") or a.get("us_wait") or k == "wait":   # verdicts5 change 1: a wait is never an action
        raise ValueError("waiting for the phone read: no verdict while the US share cannot be read")
    if k in ("repair", "park") and a.get("fix_size"):
        _record_fix_size(a)
    if k == "decide":
        out = _decide(a["test_id"], a["value"], a["rule"], a.get("basis") or f"autopilot rule {a['rule']}: {a.get('why') or a.get('title')}",
                      by=a.get("by"), **({"owner": a["miss_owner"]} if a.get("miss_owner") else {}))   # simfix-1202: Making's miss
        if a.get("fix_owner"):   # stagea2-1202 C-VD02: a voided test names who owns the fix: ONE card for her, the ready message
            try:
                out += "; " + _fix_owner_card(a)
            except Exception as exc:  # noqa: BLE001  said in the result line, never hidden
                out += f"; fix-owner card NOT written ({type(exc).__name__}: {str(exc)[:160]})"
        if a["value"] == "REPLACE":   # acctfail-1201: the verdict stands even when the card cannot be written; the verdict
            try:                       # follow-on (auto_verdict._replace) writes it on its next hourly run, keyed by the account
                out += "; " + _operator_card(a)
            except Exception as exc:  # noqa: BLE001  said in the result line, never hidden
                out += f"; Elle's card NOT written ({type(exc).__name__}: {str(exc)[:160]}); the verdict follow-on retries it hourly"
        return out
    if k == "v2":
        _decide(a["test_id"], "V2", "R1", "autopilot rule R1: valid V1 under 30%, V2 unused")
        return _v2(a["test_id"], a.get("cluster"))
    if k == "repair":
        return _repair(a["test_id"], a.get("draft"), a["repair"])
    if k == "park":
        return _park(a["test_id"], a.get("why") or a.get("title") or "")
    if k == "production":
        return _production(a["test_id"])
    if k == "confirm_cluster":
        return _confirm_cluster(a["test_id"])
    if k == "confirm_usr":
        return _confirm_usr(a["test_id"])
    if k == "operator":   # acctfail-1201: R3 has no Test verdict: Elle's card first (keyed, so a retry never doubles it), then the
        return _operator_card(a) + "; " + _archive_failed(a)   # account leaves Accounts (a failed archive retries next hour)
    if k == "next_cluster":
        return _next_cluster(a["test_id"], a.get("account"))
    if k == "proposal":   # ap1128 K: an owner proposal card, default keep as is (hold); never the action itself
        return _record_pick(a, _owner_proposal(a))   # ap1128 J: a picker's try is recorded only once its card is written
    if k == "coo_item":
        return _record_pick(a, _coo_item(a))
    if k == "look_swap":
        return _look_swap(a)
    if k == "road_pass":
        return f"{a.get('model')}: {a.get('summary')} (recorded; nothing else is written)"
    raise ValueError("unknown action " + k)


# ---------------- ap1128 builder K: scope per model and stage, the shadow record, the road's verdict steps ----------------
# Plan 2026-11-28 Tasks 2.3, 3.1, 3.2, 4.1, 4.2 and the owner's decisions of Nov 28 (D1 no Stage B, D5 a fail swaps the step's one
# lever, no repair loop; replace / kill / new look are always a proposal to Vincent with "Default: keep as is (hold)").
#  K1 every planned decision asks autopilot_scope.mode_for(model, stage); the model is test_meta.of(test)["model"] (a road step
#     carries its own). auto = it acts; shadow or manual = it becomes the owner's question (the Approval path, his yes acts).
#     An unknown model or stage is manual. Nothing stored = today: the signed work at a Production stage (R6 and the other
#     signed rules' steps there) keeps running by itself until Vincent sets that model's production cell; the cell's manual
#     default governs only the new Production window verdict.
#  K2 every decision, acted or not, writes ONE autopilot_shadow line (key = the decision + its outcome) with its evidence.
#  K3 the Look, Profile and Production verdicts read their numbers from the rule table (a rule not in force, or words that cannot
#     be read = hold), refuse to judge without the sample and the wait, and judge one model at a time.
#  K4 a proposal (stop a Production line, a new look; an account replace no longer is one: acctfail-1201) is a card for Vincent in
#     every mode, keyed so it is made once; the machine never carries it out itself.
#  K5 safe to repeat: a verdict is keyed by model + stage + its window and done once (st["done"]); cards are keyed (problems.log
#     merges a key forever); a stamped test is stamped once (test_meta write-once).
SCOPE_OF_STAGE = {"account_qualification": "qualification", "stage_a": "stage_a", "usr_repair": "stage_a", "pvr_repair": "stage_a",
                  "production": "production", "stage_b": "production", "c1": "production", "c2": "production",
                  "production_usr_repair": "production"}
SCOPE_OF_CODE = {"START_NEXT_CLUSTER": "stage_a", "PRODUCTION_STAGE_B": "stage_a",   # the moves out of a Stage A pass
                 "REPLACE_ACCOUNT": "qualification", "REPLACE_ACCOUNT_USR": "qualification"}   # the account is warm-up's one lever
ROAD = {"LOOK_VERDICT": "look", "PROFILE_VERDICT": "profile", "PRODUCTION_WINDOW": "production",
        "SUBS_VERDICT": "subs"}   # ap1128 J: SUBS_VERDICT exists only while R-SUBS-LEVERS is in force
SUBS_RULE = "R-SUBS-LEVERS"   # filed Nov 28 (builder I's subs picker); until in force there is no subs verdict and "desire" stays next
REPLACE_PROPOSAL_RULE = "R-REPLACE-PROPOSAL"   # filed Nov 28 (K); overridden by Vincent 2026-12-01 (acctfail-1201): not read any more
NO_REPAIR_RULE = "R-STAGEA-NO-REPAIR"          # filed Nov 28 (K, D5); until then R2 keeps its USR repair and sized fixes
NO_V2_RULE = "R-QUAL-NO-V2"                    # filed Nov 28 (K, D5); until then R1 keeps its second qualification version
HOLD = "keep as is (hold)"
HOLD_DAYS = 2
PROD_NOT_JUDGED = ("Production is volume, not a test (Vincent 2026-12-01): no window verdict and no stop-line question; it keeps posting. "
                   "Its one check is the first 9 Reels (core/pos_confirm); the US repair runs by itself after 2 windows under 30%")
ROAD_LIVE = ("live", "launching")
_scope_log: list = []   # the last run's decisions with model, stage, mode and outcome (the dry-run report reads it)
_no_option_log: list = []   # ap1128 J: picker said "no option" (no card made); kept in the hourly record as st["road"]["no_option"]


def _real_run() -> bool:
    """True only for the real hourly state (tests and dry runs point STATUS elsewhere): the shadow, test_meta and road files."""
    return STATUS == ROOT / "state" / "autoloop.json"


class RuleTableUnreadable(RuntimeError):
    """AUDIT_ENG fixes3 #1 (Nov 30): the rule table could not be read. Raised (never read as "not in force"), so the verdict or plan that asked holds:
    run() records it as the road's error / the item's question, and the US gate and KPI guide never silently switch off."""


def _table_rule(rule_id: str) -> dict | None:
    """The rule as it is in force now (state/rules_of_record.json "rules"; a pending proposal never counts). None = not in force.
    An unreadable table raises RuleTableUnreadable (the decision holds with that reason)."""
    try:
        import rules_of_record as RR
        t = RR.load_strict()
    except Exception as exc:  # noqa: BLE001  unreadable = hold, never "not in force"
        raise RuleTableUnreadable(f"the rule table could not be read ({type(exc).__name__}: {str(exc)[:120]}): "
                                  f"{rule_id} cannot be checked, so this decision holds") from exc
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def _live(rule_id: str) -> bool:
    return _table_rule(rule_id) is not None


# ---- ap1128 J: R-US-GATE and R-KPI-GUIDE (filed Nov 28, bind 2026-11-29T23:00Z) in the three road verdicts (Look, Profile,
# Production). The switch is _live / _table_rule above (the rule table's "rules"; a pending proposal never counts): until a rule is in
# force its part does nothing and every verdict is exactly as before.
#   R-US-GATE   the batch's US share under the low line or unknown = not judged (fix the US cues or the account first); from the
#               low line judged as normal; at the excellent line also records which cues and which account produced it. Lines read
#               from the rule's words (30 / 40); words that cannot be read = not judged (hold). Look: persona_reads.look_verdict.
#   R-KPI-GUIDE subs and money are the judge. kpi_guide() below; its three numbers live in KPI_GUIDE_DEFAULTS only.
# Money and subs: _attribution() (stacked_net, owner D3); "at target" = her NET this ICT month on the path to her monthly goal.
US_GATE_RULE = "R-US-GATE"
KPI_GUIDE_RULE = "R-KPI-GUIDE"
KPI_GUIDE_DEFAULTS = {   # DEFAULTS / GUESS (chosen by Claude on the owner's word to decide; reset from real phone readings)
    "clear_miss_share": 0.5,   # DEFAULT: under half the step target with no subs = a clear miss (fails)
    "min_views": 3000,         # GUESS: no pass or fail on a try before this many views on it ("too early", keep posting)
    "hold_visits": 300,        # GUESS: a near miss holds until this many profile visits on the try, then fails with no subs
}


def us_gate_lines() -> dict | None:
    """None while R-US-GATE is not in force (today's verdicts). Else {"rule", "low", "excellent"} read from its words, or {"why"}."""
    r = _table_rule(US_GATE_RULE)
    if not r:
        return None
    lo, ex = _rx(r"Under (\d+(?:\.\d+)?)%", r.get("text")), _rx(r"(\d+(?:\.\d+)?)% and up", r.get("text"))
    if not (lo and ex):
        return {"rule": US_GATE_RULE, "why": "R-US-GATE's lines cannot be read from its words"}
    return {"rule": US_GATE_RULE, "low": float(lo[0]), "excellent": float(ex[0])}


def kpi_guide_cfg() -> dict | None:
    """None while R-KPI-GUIDE is not in force. Else the one config (KPI_GUIDE_DEFAULTS); a number the rule's words state wins
    (owner D4: the rule table wins over hard-coded numbers).
    ap1129 TR: two parts switch on only from the rule's own words, so the text in force today gives exactly today's config:
      "subs are judged as a rate"        -> cfg["subs_rate"]: subs on a try are weak when under <share> of what the target funnel
                                            (R-FUNNEL's own step numbers) gives for the try's reach / profile visits
      "only when that step's own number is at least <share> of its target" -> cfg["money_floor"]: money at target passes a step
                                            only from that share of the step's own target."""
    r = _table_rule(KPI_GUIDE_RULE)
    if not r:
        return None
    cfg = dict(KPI_GUIDE_DEFAULTS, rule=KPI_GUIDE_RULE)
    for key, pat in (("min_views", r"before ([\d,]+) views"), ("hold_visits", r"until ([\d,]+) profile visits")):
        got = _rx(pat, r.get("text"))
        if got:
            cfg[key] = int(got[0].replace(",", ""))
    text = r.get("text")
    if _rx(r"(subs are judged as a rate)", text):
        share = _share_words((_rx(r"under (half|\d+(?:\.\d+)?%) of what the target funnel", text) or [None])[0])
        cfg["subs_rate"] = dict(funnel_chain(), share=share) if share else {"why": "the share of the target funnel's subs cannot be read from R-KPI-GUIDE's words"}
    floor = _rx(r"only when that step's own number is at least (half|\d+(?:\.\d+)?%) of its target", text)
    if floor:
        cfg["money_floor"] = _share_words(floor[0])
    return cfg


def _share_words(w) -> float | None:
    """'half' -> 0.5, '40%' -> 0.4; anything else None."""
    w = str(w or "").strip().lower()
    if w == "half":
        return 0.5
    if w.endswith("%"):
        try:
            return float(w[:-1]) / 100
        except ValueError:
            return None
    return None


FUNNEL_RULE = "R-FUNNEL"


def funnel_chain() -> dict:
    """ap1129 TR: the target funnel's subs per profile visit and per reach, read from R-FUNNEL's own words (profile visits 2.5% of
    reach, bio-link taps 30%, bridge-card clicks 90%, platform visits 90%, subscribers 12%). {"why"} when a step cannot be read:
    the rate judgement then holds (never fails on a number it cannot read)."""
    r = _table_rule(FUNNEL_RULE)
    if not r:
        return {"why": "R-FUNNEL (the target funnel) is not in force"}
    t = r.get("text")
    steps = {}
    for key, pat in (("pv", r"profile visits (\d+(?:\.\d+)?)%"), ("taps", r"bio-link taps (\d+(?:\.\d+)?)%"),
                     ("card", r"bridge-card clicks (\d+(?:\.\d+)?)%"), ("arrive", r"platform visits (\d+(?:\.\d+)?)%"),
                     ("subs", r"subscribers (\d+(?:\.\d+)?)%")):
        got = _rx(pat, t)
        if not got:
            return {"why": f"R-FUNNEL's {key} step cannot be read from its words"}
        steps[key] = float(got[0]) / 100
    per_visit = steps["taps"] * steps["card"] * steps["arrive"] * steps["subs"]
    words = (f"R-FUNNEL: {steps['taps']:.0%} link taps x {steps['card']:.0%} card clicks x {steps['arrive']:.0%} arrivals x "
             f"{steps['subs']:.0%} subscribe")
    return {"rule": FUNNEL_RULE, "steps": steps, "per_visit": per_visit, "per_reach": steps["pv"] * per_visit, "words": words}


def _f(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def subs_weak(sr: dict | None, n_subs, visits, reach, step: str | None) -> tuple:
    """Pure. ap1129 TR (change 1): (weak True/False/None, plain words). sr = cfg["subs_rate"]. Profile step: what the target funnel
    gives for her profile visits; Look / Production: for her reach (profile visits 2.5% of reach first). None = cannot be judged
    (the rule's numbers, the subs count or the try's reach / visits are unknown): a hold, never a fail."""
    if not sr or sr.get("why"):
        return None, "subs cannot be judged as a rate: " + str((sr or {}).get("why") or "the rate is not set")
    n = _f(n_subs)
    if n is None:
        return None, "subs cannot be judged as a rate: the number of subs on this try cannot be read"
    if step == "profile":
        base, per, word = _f(visits), sr["per_visit"], "profile visits"
        chain = sr["words"]
    else:
        base, per, word = _f(reach), sr["per_reach"], "reach"
        chain = f"R-FUNNEL: {sr['steps']['pv']:.1%} profile visits, then " + sr["words"].split(": ", 1)[-1]
    if base is None:
        return None, f"subs cannot be judged as a rate: this try's {word} are unknown"
    exp = base * per
    half = sr["share"] * exp
    weak = n < half
    return weak, (f"{n:g} subs on this try; the target funnel gives {exp:.1f} for her {base:,.0f} {word} ({chain}), so "
                  f"{sr['share']:.0%} of it is {half:.1f}: the subs are " + ("weak and do not rescue a miss" if weak else "strong enough to hold"))


def kpi_guide(raw, rate, line, visits, down: dict | None, cfg: dict | None, views=None, reach=None, step: str | None = None) -> dict:
    """Pure. R-KPI-GUIDE on one try. raw = the step's own verdict (pass / fail / None); rate vs line = the step number and its target;
    visits / views = profile visits and views on this try (None = unknown, never 0); down = {subs_in, at_target} from the money read.
    Returns {"verdict", "why", "miss": near|clear|None, "kpi": {...}}. Order: money at target = pass at any point; a step pass stays a
    pass; under min_views = too early (hold); a clear miss with no subs fails; a near miss holds to hold_visits, then fails with no subs.
    ap1129 TR, only while their words are in force (cfg keys; absent = exactly the order above):
      cfg["money_floor"] (change 2): money at target passes a step only when rate >= floor x line; under it (or unknown) = hold.
      cfg["subs_rate"]   (change 1): subs coming in count only when they are not weak (subs_weak: under the share of what the
                         target funnel gives for this try's reach, or profile visits on the Profile step); weak subs = no subs."""
    cfg, down = (cfg or KPI_GUIDE_DEFAULTS), (down or {})
    cs, mv, hv = float(cfg.get("clear_miss_share", 0.5)), int(cfg.get("min_views", 3000)), int(cfg.get("hold_visits", 300))
    at, subs = down.get("at_target"), down.get("subs_in")
    r, ln, vi, vw = _f(rate), _f(line), _f(visits), _f(views)
    miss = None
    if raw == "fail" and r is not None and ln:
        miss = "clear" if r < cs * ln else ("near" if r < ln else None)
    info = {"rule": cfg.get("rule") or KPI_GUIDE_RULE, "step_verdict": raw, "rate": r, "target": ln, "views": vw, "visits": vi,
            "subs_in": subs, "at_target": at, "money": down.get("why"), "clear_miss_share": cs, "min_views": mv, "hold_visits": hv}
    sr, mf = cfg.get("subs_rate"), cfg.get("money_floor")
    weak, weak_why = None, ""
    if sr is not None:
        info.update(subs=_f(down.get("subs")), reach=_f(reach), step=step)
        if subs:
            weak, weak_why = subs_weak(sr, down.get("subs"), vi, reach, step)
        info.update(subs_weak=weak, subs_rate=weak_why or None)
    if mf is not None:
        info["money_floor"] = mf

    def out(v, why):
        return {"verdict": v, "why": why, "miss": miss, "kpi": dict(info, verdict=v, why=why, miss=miss)}
    if raw not in ("pass", "fail"):
        return out(raw, "")
    if at is True:
        if mf is None:
            return out("pass", "subs and money are at target: no step fails, whatever its own number")
        if raw == "pass":
            return out("pass", "")
        if r is not None and ln and r >= mf * ln:
            return out("pass", f"money is at target and the step's own number {r:g} is at least {mf:.0%} of its target {ln:g}: pass")
        return out(None, ("hold, not passed: money is at target, but the step's own number "
                          + (f"{r:g} is under {mf:.0%} of its target {ln:g}" if r is not None and ln else "cannot be read")
                          + ", so money alone does not pass this step"))
    if raw == "pass":
        return out("pass", "")
    if vw is None:
        return out(None, "hold: views on this try are unknown, so no pass or fail yet")
    if vw < mv:
        return out(None, f"too early: {vw:,.0f} of {mv:,} views on this try; keep posting")
    none_in = subs is False or (subs and weak is True)   # weak subs count as no subs coming in (change 1)
    if miss == "clear":
        if none_in:
            if subs is False:
                return out("fail", f"clear miss: {r:g} is under half the target {ln:g}, with no subs coming in")
            return out("fail", f"clear miss: {r:g} is under half the target {ln:g}; {weak_why}")
        if sr is not None and subs:   # the rate working on the reason line (weak None = cannot be judged)
            return out(None, f"clear miss, but {weak_why}" + (": hold" if weak is None else "; hold and keep posting"))
        return out(None, "clear miss, but " + ("subs are coming in: hold and keep posting" if subs else "subs cannot be read: hold"))
    if vi is None:
        return out(None, "near miss: profile visits on this try are unknown (the phone sent no readings), so the hold stays open")
    if vi < hv:
        return out(None, f"near miss: hold and keep posting ({vi:,.0f} of {hv:,} profile visits on this try)")
    if none_in:
        if subs is False:
            return out("fail", f"near miss held to {hv:,} profile visits on this try with no subs: the try is weak")
        return out("fail", f"near miss held to {hv:,} profile visits on this try; {weak_why}")
    if sr is not None and subs:
        return out(None, f"near miss at the visit limit, but {weak_why}" + (": hold" if weak is None else "; hold and keep posting"))
    return out(None, "near miss at the visit limit, but " + ("subs are coming in: hold and keep posting" if subs else "subs cannot be read: hold"))


def _money_at_target(model_id: str, models: dict | None = None) -> tuple:
    """(at target True/False/None, why). Her NET this ICT month (stacked_net's by_month, her accounts) against her monthly goal
    (models goal_month_usd) prorated to the day. No goal on record = None (cannot be read), never a guess."""
    try:
        import calendar
        import models as M
        import stacked_net as SN
        models = models or _models_live()
        goal = _f(((models.get("models") or {}).get(model_id) or {}).get("goal_month_usd")) or 0
        if goal <= 0:
            return None, "no monthly money goal is set for her, so 'at target' cannot be read"
        ict = datetime.fromtimestamp(time.time() + 7 * 3600, timezone.utc)
        accs = {a.get("profile_id") for a in M.accounts(models) if a.get("model") == model_id}
        blk = ((SN._load(SN.OUT, {}) or {}).get("by_month") or {}).get(ict.strftime("%Y-%m")) or {}
        if isinstance(blk.get("by_model"), dict):   # money2-1202 (Dec 2): all money on HER Stacked page (accounts + seller + channel rows)
            net = _f(blk["by_model"].get(model_id)) or 0
        else:
            net = sum(_f(v) or 0 for k, v in (blk.get("by_account") or {}).items() if k in accs)
        to_date = goal * ict.day / calendar.monthrange(ict.year, ict.month)[1]
        return net >= to_date, f"her NET this month {net:,.0f} vs {to_date:,.0f} on the path to her {goal:,.0f} goal"
    except Exception as exc:  # noqa: BLE001
        return None, f"money at target cannot be read ({type(exc).__name__})"


def _downstream(model_id: str, tests: list, accounts: list, models: dict | None = None) -> dict:
    """{subs_in, at_target, net, why}: NET (Stacked signups, _attribution) traced to the try's Tests (else its accounts); None = the
    Stacked read cannot be read. Note: by_test is per Test, not per window, so older subs on the same Test count (holds, never fails)."""
    try:
        att = _attribution() or {}
    except Exception:  # noqa: BLE001
        att = {}
    if not att.get("at"):
        return {"subs_in": None, "at_target": None, "net": None, "why": "the Stacked money read cannot be read"}
    if tests:
        vals, where = [((att.get("by_test") or {}).get(t) or {}).get("net") for t in tests], "the try's Tests"
    else:
        vals, where = [(att.get("by_account") or {}).get(a) for a in accounts or []], "the try's accounts"
    net = round(sum(_f(x) or 0 for x in vals), 2)
    at, why = _money_at_target(model_id, models)
    return {"subs_in": net > 0, "at_target": at, "net": net, "why": f"NET {net:g} traced to {where}; {why}"}


def _subs_count(tests: list, accounts: list):
    """ap1129 TR (change 1): new subs (Stacked fans, owner D3) traced to the try's Tests (else its accounts), read from stacked_net's
    own file. None = cannot be read (never 0)."""
    try:
        import stacked_net as SN
        d = SN._load(SN.OUT, {}) or {}
    except Exception:  # noqa: BLE001
        return None
    if not d.get("at"):
        return None
    if tests:
        vals = [((d.get("by_test") or {}).get(t) or {}).get("fans") for t in tests]
    else:
        rows = {x.get("account_id"): x for x in d.get("by_account") or [] if isinstance(x, dict)}
        vals = [(rows.get(a) or {}).get("fans") for a in accounts or []]
    known = [_f(x) for x in vals if _f(x) is not None]
    return round(sum(known), 2) if known else (0.0 if vals else None)


def _rows_us(rows: list, accounts=()) -> dict:
    """The batch's US share: reel_schedule.read_summary's reach-weighted US share (the one R-REPLACE-NEEDS-US reads) over the
    batch's read rows only (no owner override: that is the whole Test's), + the US cues on record for those Reels (usr_library)."""
    import persona_reads as PR
    import reel_schedule as RS
    if not rows:
        return {"us": None, "accounts": sorted({a for a in accounts if a}), "cues": [], "reels": 0}
    s = RS.read_summary({"id": "us-gate", "ofm_stage": "production", "qualification_read": {"rows": rows}}) or {}
    ev = PR._evidence_live()
    cues = sorted({str(c.get("cue")) for r in rows for c in (ev.get(PR._code(r.get("reel_url"))) or {}).get("us_cues") or []
                   if isinstance(c, dict) and c.get("cue")})
    return {"us": s.get("usr_computed"), "accounts": sorted({a for a in accounts if a}), "cues": cues, "reels": len(rows)}


def _window_us(test_id, codes) -> dict:
    """A Production window's US share: the Test's read rows of exactly the window's Reels."""
    import persona_reads as PR
    import state as S
    camp = S.get_campaign(test_id) or {}
    want = set(codes or [])
    rows = [r for r in ((camp.get("qualification_read") or {}).get("rows") or []) if PR._code(r.get("reel_url")) in want]
    return _rows_us(rows, [camp.get("profile_id")])


def _profile_us(rows: list) -> dict:
    """The profile try's US share: the same daily-log account-days the profile verdict reads (us_pct per account-day, weighted by
    its 48 h reach); a day without both numbers is left out; none = unknown."""
    num = den = 0.0
    accs = set()
    for r in rows or []:
        u, w = _f(r.get("us_pct")), _f(r.get("reach_48h"))
        if u is not None and w:
            num, den = num + u * w, den + w
            accs.add(r.get("account"))
    return {"us": round(num / den, 2) if den else None, "accounts": sorted(a for a in accs if a), "cues": [], "reels": None}


def _open_tests(accounts) -> list:
    import state as S
    return sorted(c["id"] for c in S.get_campaigns() if isinstance(c, dict) and c.get("profile_id") in set(accounts or [])
                  and not c.get("archived") and not c.get("failed") and not c.get("end"))


def _road_rules(stage: str, mid: str, v: dict | None, models: dict | None, gate: dict | None, kpi: dict | None) -> dict | None:
    """The gate and the guide between one road verdict and its plan step. Only a pass or fail is touched; holds stay as they are."""
    if not isinstance(v, dict):
        return v
    v = dict(v)
    ki = dict(v.pop("kpi_in", None) or {})   # the try's inputs never travel on into the plan
    if (gate is None and kpi is None) or v.get("verdict") not in ("pass", "fail"):
        return v
    import persona_reads as PR
    ev = dict(v.get("evidence") or {})
    if gate is not None:
        g = v.get("us_gate")
        if stage != "look":
            u = _window_us(v.get("test_id"), v.get("codes") or ev.get("codes")) if stage == "production" else _profile_us(ki.get("rows"))
            g = PR.us_gate(u.get("us"), gate)
            if g["status"] == "excellent":
                g = dict(g, cues=u.get("cues") or [], accounts=u.get("accounts") or [])
        if g:
            v["us_gate"] = ev["us_gate"] = g
            if not g["judged"]:
                v.update(verdict=None, why=f"not judged: {g['reason']}; next: {g['next']}", evidence=ev)
                return v
    if kpi is not None:
        hv = int(kpi.get("hold_visits") or KPI_GUIDE_DEFAULTS["hold_visits"])
        mv = int(kpi.get("min_views") or KPI_GUIDE_DEFAULTS["min_views"])
        vis, vw = _f(ki.get("visits")), _f(ki.get("views"))
        vis = vis if not ki.get("visits_partial") or (vis is not None and vis >= hv) else None   # a floor counts only past the limit
        vw = vw if not ki.get("views_partial") or (vw is not None and vw >= mv) else None
        d = _downstream(mid, ki.get("tests") or [], ki.get("accounts") or [], models)
        if kpi.get("subs_rate") is not None:   # ap1129 TR change 1: the subs count, read only while the rate words are in force
            d = dict(d, subs=_subs_count(ki.get("tests") or [], ki.get("accounts") or []))
        r = kpi_guide(v["verdict"], ki.get("rate"), ki.get("line"), vis, d, kpi, views=vw, reach=_f(ki.get("reach")), step=stage)
        v["kpi"] = ev["kpi"] = r["kpi"]
        v["miss"] = r["miss"]
        if r["why"]:
            v["why"] = r["why"] if r["verdict"] != v["verdict"] else f"{v.get('why') or ''}; {r['why']}".strip("; ")
        v["verdict"] = r["verdict"]
    v["evidence"] = ev
    return v


def _rx(pattern: str, text) -> list | None:
    import re
    m = re.search(pattern, str(text or ""), re.I)
    return list(m.groups()) if m else None


def thresholds(stage: str) -> dict:
    """K3: the numbers one verdict judges on, from the rule table. {"why": ...} (and no numbers) when they cannot be read."""
    try:
        if stage == "stage_a":
            return {"rule": "R-STAGEA", "ecs": 6, "rv_per_ec": 1, "max_ecs": 12, "us_pass": 30.0, "us_instant_fail": 18.0}
        if stage == "production":
            r = _table_rule("R-PROD")
            if not r:
                return {"why": "R-PROD is not in the rules of record"}
            win, ages, line = (_rx(r"(\d+)-Reel windows", r.get("text")), _rx(r"read at (\d+)\s*-\s*(\d+)\s*h", r.get("text")),
                               _rx(r"profile-visit rate (\d+(?:\.\d+)?)%", r.get("text")))
            if not (win and ages and line) or int(r.get("value") or 0) != int(ages[0]):
                return {"why": "R-PROD's window, read age or line cannot be read from its words"}
            return {"rule": "R-PROD", "window": int(win[0]), "wait_h": int(ages[0]), "max_h": int(ages[1]), "line": float(line[0]) / 100}
        if stage == "profile":
            r = _table_rule("R-FIT-LADDER")
            got = _rx(r"bio-link taps (\d+(?:\.\d+)?)%\+? of profile visits on (\d+)\+? visits", (r or {}).get("text"))
            order = _rx(r"Profile fit \([^;]*; variables in order: ([^)]*)\)", (r or {}).get("text"))
            if not (r and got and order):
                return {"why": "R-FIT-LADDER's profile line, sample or lever order cannot be read"}
            return {"rule": "R-FIT-LADDER", "line": float(got[0]) / 100, "need": int(got[1]),
                    "order": [x.strip() for x in order[0].split(",") if x.strip()]}
        if stage == "look":
            r = _table_rule("R-PERSONA-TEST")
            if not r:
                return {"why": "R-PERSONA-TEST is not in force yet (pending in the rules of record)"}
            v = r.get("value") or {}
            p = thresholds("production")   # the look's Reels are read like a Production window (R-PROD: 72 h+)
            if not p.get("wait_h"):
                return {"why": "the read age (R-PROD) cannot be read"}
            return {"rule": "R-PERSONA-TEST", "line": float(v["usr_line"]), "need": int(v["cell_need"]), "wait_h": p["wait_h"]}
    except (KeyError, TypeError, ValueError) as exc:
        return {"why": f"{stage}: the rule's value cannot be read ({type(exc).__name__})"}
    return {"why": f"no verdict rule for {stage}"}


def _model_of(a: dict):
    if a.get("model"):
        return str(a["model"])
    try:
        import test_meta as TM
        return TM.of(a.get("test_id")).get("model")
    except Exception:  # noqa: BLE001  unreadable = unknown = manual
        return None


def scope_of(a: dict) -> tuple:
    """K1: (mode, model, scope stage) of one planned decision. Unknown model or stage = manual."""
    stage = a.get("road_stage") or SCOPE_OF_CODE.get(a.get("code")) or SCOPE_OF_STAGE.get(str(a.get("stage") or ""))
    model = _model_of(a)
    if not model or not stage:
        return "manual", model, stage
    try:
        import autopilot_scope as SC
        m = SC.mode_for(model, stage)
        if m != "auto" and stage == "production" and not a.get("road_stage"):
            cell = ((SC.snapshot().get("models") or {}).get(model) or {}).get(stage) or {}
            if cell.get("source") == "default":   # signed R6 etc.: Production runs by itself until Vincent sets this cell
                m = "auto"
    except Exception:  # noqa: BLE001
        m = "manual"
    return m, model, stage


def _would(a: dict) -> str:
    return f"{a.get('kind')}:{a.get('value') or a.get('code')}"


def _shadow(a: dict, did: str, tail: str) -> bool:
    """K2: one line per decision and outcome (autopilot_shadow keys it: a repeat adds nothing)."""
    sc = a.get("scope") or {}
    try:
        import autopilot_scope as SC
        import autopilot_shadow as SH
        if sc.get("stage") not in SC.STAGES:
            return False
        ev = {k: a.get(k) for k in ("rule", "code", "test_id", "account", "why", "basis", "summary", "value", "title")
              if a.get(k) not in (None, "")}
        ev["mode"] = sc.get("mode")
        if a.get("evidence"):
            ev["read"] = a["evidence"]
        return SH.record(sc.get("model") or "unknown", sc["stage"], _would(a), did, ev, f"autoloop|{a['id']}|{tail}")
    except Exception:  # noqa: BLE001  the audit line never stops the run
        return False


def _ict_day(offset_days: int = 0) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7 * 3600 + offset_days * 86400))


def _guards(a: dict | None, group: dict) -> dict | None:
    """The replace guard: no measured US share = the owner's hold question (R-REPLACE-NEEDS-US, Task 0.1, its own rule, unchanged),
    so a fail only exists with a US reading. acctfail-1201 (ACCTFAIL_WORDS, Vincent's newest words over R-REPLACE-PROPOSAL): a replace
    with a US reading is never a proposal card for Vincent any more; it records itself (R1: the REPLACE verdict; R3: the account
    leaves Accounts) and Elle gets ONE card (_operator_card)."""
    return _us_hold(a, group)


# ---- the road's verdict steps (Look, Profile, Production); groups added to the hourly run by _road_groups ----

def _models_live() -> dict:
    import models as M
    return M.load()


def _ladder_nodes() -> dict:
    """{model id: flow node} from the one judge (pmf_ladder.flow_state through api_get), never from the model_road copy."""
    import pmf_ladder as PL
    data, code = PL.api_get("Vincent")
    out = {}
    for lad in ((data or {}).get("models") or []) if code == 200 else []:
        f = lad.get("flow") if isinstance(lad.get("flow"), dict) and lad["flow"].get("node") else PL.flow_state(lad.get("steps") or [], lad.get("fit"))
        out[str(lad.get("id"))] = (f or {}).get("node")
    return out


def _look_pick(model_id: str, version) -> dict:
    """The look picker (iterate_view.proposal, call-only): the next ALREADY-APPROVED look to switch back to, else none."""
    try:
        import iterate_view as IV
        fn = getattr(IV, "proposal", None)
        if fn is None:
            return {"swap_to": None, "why_pick": "the look picker (iterate_view.proposal) is not live yet"}
        pr = fn(model_id, dry=True, current_version=version) or {}
    except Exception as exc:  # noqa: BLE001
        return {"swap_to": None, "why_pick": f"the look picker could not answer ({type(exc).__name__})"}
    sw = pr.get("swap") or {}
    if sw.get("to_version") is not None:
        return {"swap_to": int(sw["to_version"]), "why_pick": "switch back to a look Vincent already approved"}
    return {"swap_to": None, "why_pick": "no approved look to switch back to"}


def look_verdict(model_id: str, m: dict, th: dict, gate: dict | None = None) -> dict | None:
    import persona_reads as PR
    tr = PR.look_verdict(model_id, m, th["line"], th["need"], th["wait_h"], us_gate_lines=gate)   # gate None = today
    if not tr:
        return None
    ev = {"version": tr.get("version"), "progress": tr.get("progress"), "by_look": tr.get("by_look"), "why": tr.get("why") or tr.get("note"),
          "rule": th["rule"], "line": th["line"], "need": th["need"], "wait_h": th["wait_h"]}
    out = {"verdict": tr.get("verdict"), "key": f"v{tr.get('version')}", "version": tr.get("version"), "evidence": ev,
           "why": tr.get("why") or tr.get("note") or ""}
    if tr.get("us_gate"):
        out["us_gate"] = ev["us_gate"] = tr["us_gate"]
    look = tr.get("by_look") or {}
    (tv, tp), (tw, wp) = PR.look_try_count(tr, "profile_visits"), PR.look_try_count(tr, "views")
    batch = tr.get("batch") or []
    out["kpi_in"] = {"rate": (look.get("new") or {}).get("pvr"), "line": (look.get("current") or {}).get("pvr"),   # target = the current look
                     "visits": tv, "visits_partial": tp, "views": tw, "views_partial": wp,
                     "reach": PR.look_try_count(tr, "reach")[0],   # ap1129 TR: the try's reach (R-KPI-GUIDE subs rate)
                     "tests": sorted({b["test_id"] for b in batch if b.get("test_id")}),
                     "accounts": sorted({b["account"] for b in batch if b.get("account")})}
    return out


def profile_read(rows: list, line: float, need: int) -> dict:
    """Pure. rows = daily-log account rows of her window. Only account-days with BOTH numbers count (no joined guess).
    Taps = link-page visits (bio-link taps that landed; UTC days on the same calendar date as the ICT profile-visit day)."""
    pv = taps = days = 0
    for r in rows or []:
        a, b = r.get("profile_visits"), r.get("link_visits_utc")
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            pv, taps, days = pv + a, taps + b, days + 1
    rate = (taps / pv) if pv else None
    verdict = None if pv < need or rate is None else ("pass" if rate >= line else "fail")
    return {"verdict": verdict, "profile_visits": pv, "taps": taps, "account_days": days, "rate": round(rate, 4) if rate is not None else None,
            "need": need, "line": line, "why": "" if verdict else f"not enough data: {pv} of {need} profile visits"}


def _daily_rows(day: str, accounts: set) -> list:
    out = []
    try:
        for ln in (ROOT / "state" / "daily_log" / f"{day}.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("account") in accounts:
                out.append(r)
    except OSError:
        pass
    return out


def _next_day(d: str) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(datetime.fromisoformat(d + "T00:00:00+00:00").timestamp() + 86400))


def profile_verdict(model_id: str, models: dict, th: dict, st: dict | None = None) -> dict:
    """The window starts the ICT day after her profile last changed (the last tick on Elle's 'Set up her profile' card) and ends
    two days ago, so both the ICT phone day and the UTC link day are complete. No ticks = her profile is not set up: hold."""
    import models as M
    import profile_setup as PS
    accs = {a["profile_id"] for a in M.accounts(models) if a.get("model") == model_id and a.get("platform") == "instagram"}
    ticks = [str(c.get("at") or "") for item in ((PS._load().get(model_id) or {}).values()) for c in (item or {}).values()
             if isinstance(c, dict) and c.get("at")]
    if not accs or not ticks:
        return {"verdict": None, "why": "her profile is not set up yet (no tick on 'Set up her profile')"}
    last = max(ticks)
    start = _next_day(time.strftime("%Y-%m-%d", time.gmtime(datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp() + 7 * 3600)))
    end = _ict_day(-2)
    days, d = [], start
    while d <= end:
        days.append(d)
        d = _next_day(d)
    rows = [r for day in days for r in _daily_rows(day, accs)]
    rd = profile_read(rows, th["line"], th["need"])
    fails = sum(1 for k in ((st or {}).get("done") or {}) if str(k).startswith(f"road:{model_id}:profile:") and str(k).endswith(":fail"))
    pvs, vws = [_f(r.get("profile_visits")) for r in rows], [_f(r.get("views_48h")) for r in rows]   # ap1128 J: the try's counts
    return {"verdict": rd["verdict"], "key": f"from-{start}", "fails_before": fails, "order": th["order"],
            "evidence": {**rd, "window": [start, end], "rule": th["rule"]}, "why": rd["why"] or f"taps per profile visit {rd['rate']}",
            "kpi_in": {"rate": rd.get("rate"), "line": th["line"], "rows": rows, "accounts": sorted(accs),
                       "visits": sum(x for x in pvs if x is not None) if any(x is not None for x in pvs) else None,
                       "visits_partial": any(x is None for x in pvs),
                       "views": sum(x for x in vws if x is not None) if any(x is not None for x in vws) else None,
                       "views_partial": any(x is None for x in vws)}}


def prod_window_read(reels: list, window: int, line: float) -> list:
    """Pure. reels = one Production test's published Reels in post order: [{code, reach, profile_visits}] (None = not read at
    the rule's read age). One entry per COMPLETE window of `window` Reels; a window with any unread Reel gets no verdict, and the
    unfinished tail is not a window."""
    out = []
    for i in range(0, len(reels or []) - window + 1, window):
        w = reels[i:i + window]
        if any(not isinstance(r.get("reach"), (int, float)) or not isinstance(r.get("profile_visits"), (int, float)) for r in w):
            out.append({"n": i // window + 1, "verdict": None, "why": "a Reel of this window has no read at the rule's read age"})
            continue
        reach, pv = sum(r["reach"] for r in w), sum(r["profile_visits"] for r in w)
        rate = pv / reach if reach else None
        out.append({"n": i // window + 1, "verdict": None if rate is None else ("pass" if rate >= line else "fail"),
                    "rate": round(rate, 4) if rate is not None else None, "reach": reach, "profile_visits": pv,
                    "codes": [r.get("code") for r in w], "why": "" if rate is not None else "no reach"})
    return out


def _age_between(pub, at, lo, hi) -> bool:
    try:
        a = datetime.fromisoformat(str(pub).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return False
    h = (b - a).total_seconds() / 3600
    return lo <= h <= hi


def prod_rows_join_on() -> bool:
    """AUDIT_ENG fix 5 (Nov 30) setting: state/upstream.json settings.prod_visits_from_test_rows (absent = OFF = as before).
    The Production verdict reads profile visits only from state/phone_metrics.json (the PC phone reader's ingest), which has never
    held a row; the Analyst's phone reads are saved through the MCP qualification-read tool (reel_schedule.save_row) into the test's
    own rows (campaigns.json qualification_read.rows[*].profile_visits). On: a Reel with no phone_metrics read takes the test row's
    number, only when that row's read age (read_age_hours, else its lock age) is inside the rule's read age."""
    d = _load(ROOT / "state" / "upstream.json", {}) or {}
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get("prod_visits_from_test_rows") is True


def _row_visits(test: dict, code: str | None, published_at, th: dict):
    """Pure. (profile visits, basis) from the test's own row for this Reel code, or (None, why) when there is none at the read age."""
    if not code:
        return None, "no Reel code"
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if not isinstance(r, dict) or r.get("status") == "removed" or f"/{code}/" not in str(r.get("reel_url") or "") + "/":
            continue
        pv = _f(r.get("profile_visits"))
        if pv is None:
            return None, "test row has no profile visits"
        age = _f(r.get("read_age_hours"))
        basis = "read_age_hours"
        if age is None:
            try:
                a = datetime.fromisoformat(str(r.get("published_at") or published_at).replace("Z", "+00:00"))
                b = datetime.fromisoformat(str(r.get("locked_at")).replace("Z", "+00:00"))
                age, basis = (b - a).total_seconds() / 3600, "lock age"
            except ValueError:
                return None, "test row has no read age"
        if th["wait_h"] <= age <= th["max_h"]:
            return pv, f"test row ({basis} {age:.0f} h)"
        return None, f"test row read outside {th['wait_h']}-{th['max_h']} h ({basis} {age:.0f} h)"
    return None, "no test row for this Reel"


def prod_reach_by_code_on() -> bool:
    """AUDIT_ENG fixes3 #2 (Nov 30) setting: state/upstream.json settings.prod_reach_by_reel_code (absent = OFF = as before).
    Root cause: reel_posts.json carries Zernio's post id (zernio_post_id, the scheduling id) but state/zernio_reel_reads.json is
    keyed by Zernio's analytics id for the same Reel; the two never match (0 of 18 Production Reels of camp_0015 found a read,
    measured Nov 30). On: a Reel whose post id is not in the read store is found by its Reel code in the read's url."""
    d = _load(ROOT / "state" / "upstream.json", {}) or {}
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get("prod_reach_by_reel_code") is True


def _zernio_by_code(zr_account: dict, code: str | None) -> dict:
    """Pure. The read entry of this Reel code in one account's Zernio read store ({} when none)."""
    if not code:
        return {}
    for v in (zr_account or {}).values():
        if isinstance(v, dict) and f"/{code}/" in str(v.get("url") or "") + "/":
            return v
    return {}


def _prod_reels(test: dict, th: dict, rows_join: bool | None = None) -> list:
    """Live: a Production test's published Reels in post order, each with reach (Zernio's read taken at the rule's read age) and
    profile visits (the phone's running total read at that age after publishing). A number read outside that age is not used.
    AUDIT_ENG fix 5: rows_join (None = the setting prod_visits_from_test_rows, OFF) also reads the test's own rows."""
    if rows_join is None:
        rows_join = prod_rows_join_on()
    import re
    rp = _load(ROOT / "state" / "reel_posts.json", {}) or {}
    posts = [p for p in (rp.get("posts") if isinstance(rp.get("posts"), list) else rp.values()) if isinstance(p, dict)]
    posts = sorted([p for p in posts if p.get("status") == "published" and p.get("test_id") == test.get("id") and p.get("published_at")],
                   key=lambda p: str(p["published_at"]))
    zr = _load(ROOT / "state" / "zernio_reel_reads.json", {}) or {}
    pm = (_load(ROOT / "state" / "phone_metrics.json", {}) or {}).get("days") or {}
    by_code = prod_reach_by_code_on()   # AUDIT_ENG fixes3 #2: OFF = the post-id lookup only, exactly as before
    out = []
    for p in posts:
        m = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(p.get("post_url") or ""))
        code = m.group(1) if m else None
        z = ((zr.get(p.get("profile_id") or test.get("profile_id")) or {}).get(p.get("zernio_post_id")) or {})
        z_from = None
        if not z and by_code:
            z = _zernio_by_code(zr.get(p.get("profile_id") or test.get("profile_id")) or {}, code)
            z_from = "reel code" if z else None
        reach = None
        for r in (z.get("reads") or {}).values():
            if isinstance(r, dict) and th["wait_h"] <= float(r.get("age_at_read_h") or -1) <= th["max_h"] and r.get("reach") is not None:
                reach = r["reach"]
                break
        pv = None
        if code:
            raw = sorted((x for day in pm.values() for acc in (day or {}).values() for c, e in ((acc or {}).get("reels") or {}).items()
                          if c == code for x in (e or {}).get("reads") or [] if isinstance(x, dict)), key=lambda x: str(x.get("read_at")))
            for x in raw:
                if x.get("profile_visits") is not None and _age_between(p["published_at"], x.get("read_at"), th["wait_h"], th["max_h"]):
                    pv = x["profile_visits"]
                    break
        row = {"code": code, "reach": reach, "profile_visits": pv}
        if z_from and reach is not None:
            row["reach_from"] = z_from
        if rows_join:   # off: the row is exactly as before
            if pv is not None:
                row["visits_from"] = "phone_metrics"
            else:
                rpv, why = _row_visits(test, code, p.get("published_at"), th)
                row.update(profile_visits=rpv, visits_from=why)
        out.append(row)
    return out


def production_verdicts(model_id: str, th: dict) -> list:
    import state as S
    import test_meta as TM
    out = []
    for t in S.get_campaigns():
        if not isinstance(t, dict) or t.get("ofm_stage") != "production" or t.get("archived") or t.get("failed") or t.get("end"):
            continue
        if TM.of(t.get("id")).get("model") != model_id:
            continue
        import persona_reads as PR
        views_of = {PR._code(r.get("reel_url")): _f(r.get("views")) for r in ((t.get("qualification_read") or {}).get("rows") or [])}
        pv_sum, pv_part, vw_sum, vw_part = 0.0, False, 0.0, False   # ap1128 J: the Production line's running counts (R-KPI-GUIDE)
        rc_sum = 0.0   # ap1129 TR: the line's running reach (R-KPI-GUIDE subs rate)
        for w in prod_window_read(_prod_reels(t, th), th["window"], th["line"]):
            ev = {k: w.get(k) for k in ("n", "rate", "reach", "profile_visits", "codes")}
            ev.update(rule=th["rule"], line=th["line"], window=th["window"])
            rc_sum += _f(w.get("reach")) or 0.0
            if _f(w.get("profile_visits")) is None:
                pv_part = True
            else:
                pv_sum += w["profile_visits"]
            for c in w.get("codes") or [None] * th["window"]:
                if views_of.get(c) is None:
                    vw_part = True
                else:
                    vw_sum += views_of[c]
            out.append({**w, "test_id": t["id"], "account": t.get("profile_id"), "key": f"{t['id']}:w{w['n']}", "evidence": ev,
                        "kpi_in": {"rate": w.get("rate"), "line": th["line"], "visits": pv_sum, "visits_partial": pv_part,
                                   "views": vw_sum if vw_sum or not vw_part else None, "views_partial": vw_part,
                                   "reach": rc_sum or None,
                                   "tests": [t["id"]], "accounts": [t.get("profile_id")]}})
    return out


def _subs_read(model_id: str) -> dict:
    """ap1128 J: the subs verdict (only while R-SUBS-LEVERS is in force): the latest stored persona read (persona_reads' store,
    written by its own refresh) whose 'subscribers per arrival' gate has a verdict. No such read = no verdict (hold)."""
    import persona_reads as PR
    st = ((PR.load_store().get("models") or {}).get(model_id) or {})
    best = None
    for n, r in st.items():
        if not str(n).isdigit():
            continue
        g = next((x for x in (((r or {}).get("read") or {}).get("next_gates") or []) if isinstance(x, dict)
                  and x.get("name") == "subscribers per arrival"), None)
        if g and g.get("verdict") in ("pass", "fail") and (best is None or int(n) > int(best[0])):
            best = (n, g)
    if not best:
        return {"verdict": None, "why": "no subs read yet (subscribers per arrival needs its sample)"}
    n, g = best
    return {"verdict": g["verdict"], "key": f"v{n}", "version": int(n),
            "why": f"subscribers per arrival {g.get('value')} vs the line {g.get('line')} on {g.get('n')} arrivals",
            "evidence": {"rule": SUBS_RULE, "gate": g, "version": int(n)}}


def _road_groups(st: dict | None = None) -> tuple:
    """(groups for the plan, the road report). A verdict that holds is only in the report (with why); pass and fail become steps."""
    groups, report = [], {}
    models = _models_live()
    try:
        nodes = _ladder_nodes()
    except Exception as exc:  # noqa: BLE001
        nodes, report["ladder_error"] = {}, f"{type(exc).__name__}: {str(exc)[:120]}"
    th = {s: thresholds(s) for s in ("look", "profile", "production")}
    gate, kpi = us_gate_lines(), kpi_guide_cfg()   # ap1128 J: None = the rule is not in force = today's verdicts
    if gate is not None or kpi is not None:
        report["rules"] = {"us_gate": gate, "kpi_guide": kpi}
    for mid, m in sorted((models.get("models") or {}).items()):
        if not isinstance(m, dict) or m.get("status") not in ROAD_LIVE:
            continue
        rep = report.setdefault(mid, {"node": nodes.get(mid)})

        def add(stage, code, v, extra=None, mid=mid, rep=rep):
            rep[stage] = {k: v.get(k) for k in ("verdict", "key", "why", "miss", "us_gate") if k in ("verdict", "key", "why") or v.get(k)}
            if v.get("verdict") in ("pass", "fail"):
                groups.append({"test_id": f"road:{mid}:{stage}", "stage": stage, "model": mid, "account": v.get("account"),
                               "steps": [{"code": code, "verdict": {**v, **(extra or {})}, "title": f"{stage} verdict", "why": v.get("why")}]})
        try:   # Look: the open Reel-look version (outfit + hair) against the current look
            if th["look"].get("why"):
                rep["look"] = {"verdict": None, "why": th["look"]["why"]}
            else:
                v = look_verdict(mid, m, th["look"], gate)
                if v is None:
                    rep["look"] = {"verdict": None, "why": "no look test is open"}
                else:
                    v = _road_rules("look", mid, v, models, gate, kpi)
                    add("look", "LOOK_VERDICT", v, _look_pick(mid, v.get("version")) if v.get("verdict") == "fail" else None)
        except Exception as exc:  # noqa: BLE001
            rep["look"] = {"verdict": None, "why": f"look read failed: {type(exc).__name__}: {str(exc)[:120]}"}
        try:   # Profile: only once her road is at the profile (the fit ladder judges top-down)
            if th["profile"].get("why"):
                rep["profile"] = {"verdict": None, "why": th["profile"]["why"]}
            elif nodes.get(mid) != "profile_persona":
                rep["profile"] = {"verdict": None, "why": f"her road is at {nodes.get(mid) or 'an unknown step'}, not the profile yet"}
            else:
                add("profile", "PROFILE_VERDICT", _road_rules("profile", mid, profile_verdict(mid, models, th["profile"], st), models, gate, kpi))
        except Exception as exc:  # noqa: BLE001
            rep["profile"] = {"verdict": None, "why": f"profile read failed: {type(exc).__name__}: {str(exc)[:120]}"}
        try:   # ap1128 J: Subs, only while R-SUBS-LEVERS is in force and her road is at the subs step (the old "desire" node)
            if _live(SUBS_RULE):
                if nodes.get(mid) != "desire":
                    rep["subs"] = {"verdict": None, "why": f"her road is at {nodes.get(mid) or 'an unknown step'}, not the subs step yet"}
                else:
                    add("subs", "SUBS_VERDICT", _subs_read(mid))
        except Exception as exc:  # noqa: BLE001
            rep["subs"] = {"verdict": None, "why": f"subs read failed: {type(exc).__name__}: {str(exc)[:120]}"}
        # verdicts5 change 3a (Vincent 2026-12-01 "Ok i approve"): Production is volume, not a test. No per-window pass / fail and no
        # "stop this line?" proposal; posting goes on. The one-time check is core/pos_confirm (next_test.rank_clusters reads it).
        rep["production"] = {"verdict": None, "why": PROD_NOT_JUDGED}
    return groups, report


def _plan_road(base: dict, group: dict, step: dict) -> dict | None:
    """One verdict -> its one move. Pass = she moves on (recorded). Fail = that step's one lever is swapped (or proposed)."""
    v = step.get("verdict") or {}
    code, mid = step.get("code"), group.get("model")
    stage = ROAD[code]
    if stage == "production":   # verdicts5 change 3a: a Production window is never judged, so it never proposes to stop a line
        return None
    if v.get("verdict") not in ("pass", "fail") or not mid:
        return None
    try:
        name = ((_models_live().get("models") or {}).get(mid) or {}).get("name") or mid
    except Exception:  # noqa: BLE001
        name = mid
    a = {**base, "id": f"road:{mid}:{stage}:{v.get('key')}:{v['verdict']}", "model": mid, "road_stage": stage, "stage": stage,
         "test_id": v.get("test_id") or base["test_id"], "account": v.get("account"), "evidence": v.get("evidence"),
         "rule": (v.get("evidence") or {}).get("rule") or stage, "why": str(v.get("why") or "")[:300]}
    if v["verdict"] == "pass":
        what = {"look": "the new look passed: keep it; her profile is next",
                "profile": ("her profile passed: her Stacked page (subs) is next" if _live(SUBS_RULE)
                            else "her profile passed: her desire (positioning) is next"),
                "production": "this Production window held: keep producing (hold)",
                "subs": "her subs passed: keep her as she is"}[stage]
        return {**a, "kind": "road_pass", "summary": what}
    if stage in ("look", "profile", "subs"):   # ap1128 J: builder I's one-thing pickers; each answers the old way until its rule is live
        pp = _pick(stage, mid, v)
        if pp.get("rule_live"):
            if pp.get("action"):
                return {**a, **pp["action"], "pick": pp}
            stuck = _stuck(pp)   # ap1129 FX1: a dead end (not a wait with its own clock) is told to Vincent once, never silent
            _no_option_log.append({"id": a["id"], "model": mid, "stage": stage, "key": v.get("key"), "rule": pp.get("rule"),
                                   "outcome": f"no option: {pp.get('no_option') or 'the picker gave no option'}"
                                              + ("; Vincent is told once (one card, default keep as is)" if stuck else ""),
                                   "waiting": bool(pp.get("waiting"))})
            if stuck:   # its own id: the real pick for this verdict, once one exists, is still made (a different id)
                return {**a, "id": f"{a['id']}:stuck", **stuck}
            return None
        if stage == "subs":
            return None   # no subs verdict exists before R-SUBS-LEVERS; nothing to do the old way
    if stage == "look":
        if v.get("swap_to") is not None:
            return {**a, "kind": "look_swap", "to_version": v["swap_to"],
                    "summary": f"the new look failed: switch {name} back to her approved look (version {v['swap_to']})"}
        return {**a, "kind": "proposal", "always_proposal": True,
                "summary": f"the new look failed and no approved look is left: ask Vincent for a new look (default {HOLD})",
                "proposal": {"key": f"autoloop-look-new-{mid}-{v.get('key')}", "title": f"{name}: her new look did not pass. Pick a new look?",
                             "option": "Pick ONE change on the studio card: her outfit, or her hair (never both; face and body stay hers)",
                             "details": (f"Her outfit + hair test (version {v.get('version')}) failed: {v.get('why')}. "
                                         f"The look picker: {v.get('why_pick') or 'no approved look to switch back to'}. "
                                         "One change per try (R-PERSONA-ONE): outfit OR hair, never both; outfit first, hair only after an outfit try failed "
                                         "or the market shows hair matters. Face, body, ethnic look and age band stay hers.")}}
    if stage == "profile":
        order = v.get("order") or []
        nxt = order[min(int(v.get("fails_before") or 0), len(order) - 1)] if order else "profile grid"
        return {**a, "kind": "coo_item", "summary": f"her profile did not pass: Elle changes the {nxt} next",
                "item": {"key": f"autoloop-profile-{mid}-{v.get('key')}", "title": f"Change {name}'s profile: the {nxt}",
                         "details": (f"Her profile was judged and did not pass. Change the {nxt} (one change at a time; the order is "
                                     f"{', '.join(order)}), then tick it on 'Set up her profile'. Vincent writes any new bio text.")}}
    return None   # verdicts5 change 3a: no Production window verdict, so no "stop the Production line?" card


def _pick(stage: str, mid: str, v: dict) -> dict:
    """ap1128 J: builder I's picker for a failed step (core/iterate_view, call only). It reads its own rule: rule_live False = the old
    way here. A picker that cannot be reached = the old way (never an invented option)."""
    try:
        import iterate_view as IV
        rid = {"look": IV.PERSONA_RULE, "profile": IV.PROFILE_RULE, "subs": IV.SUBS_RULE}[stage]
        if not IV.rule_live(rid):   # the picker's own switch: not in force = the old way, without running the picker
            return {"rule_live": False, "rule": rid}
        if stage == "look":
            return IV.persona_pick(mid, current_version=v.get("version"), verdict_key=v.get("key"), miss=v.get("miss")) or {}
        if stage == "profile":
            return IV.profile_pick(mid, fails_before=v.get("fails_before"), verdict_key=v.get("key"), order=v.get("order")) or {}
        if _live(SUBS_RULE):
            return IV.subs_pick(mid, verdict_key=v.get("key")) or {}
        return {}
    except Exception as exc:  # noqa: BLE001
        return {"rule_live": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}


def _stuck(pp: dict) -> dict | None:
    """ap1129 FX1: the picker's one card for a dead end (iterate_view.stuck_action, call only); unreachable = None (as before)."""
    try:
        import iterate_view as IV
        fn = getattr(IV, "stuck_action", None)
        return fn(pp) if fn else None
    except Exception:  # noqa: BLE001
        return None


def _close_tries(road_groups: list) -> None:
    """ap1129 FX1: the judge records each look / profile / subs pass or fail where the pickers read it (iterate_view.close_try,
    that module's own file; keyed, safe twice; writes nothing while the step's rule is not in force)."""
    try:
        import iterate_view as IV
        fn = getattr(IV, "close_try", None)
    except Exception:  # noqa: BLE001
        return
    if fn is None:
        return
    for g in road_groups or []:
        for s in g.get("steps") or []:
            v = s.get("verdict") or {}
            stage = ROAD.get(s.get("code"))
            if stage in ("look", "profile", "subs") and v.get("verdict") in ("pass", "fail") and g.get("model"):
                try:
                    fn(g["model"], stage, v.get("key"), v["verdict"], version=v.get("version"))
                except Exception:  # noqa: BLE001  the verdict still acts this hour; the record is retried next hour
                    pass


def _record_pick(a: dict, msg: str) -> str:
    """ap1128 J: after the card or item is written, the picker records its try (iterate_view.record, its own file, keyed: safe twice)."""
    if not a.get("pick"):
        return msg
    card = a.get("_card") or {}
    if card and not card.get("own"):   # ap1129 FX1: the ask went into another decision's card: no try is recorded for it
        return f"{msg} (not recorded as a try: it is the same ask as the open card {card.get('id')}, key {card.get('into_key')})"
    try:
        import iterate_view as IV
        IV.record(a["pick"])
        return msg
    except Exception as exc:  # noqa: BLE001  the card stands; the missing try line is said, not hidden
        return f"{msg} (the try was not recorded: {type(exc).__name__})"


def _owner_proposal(a: dict) -> str:
    """K4: ONE card for Vincent (problems.log merges the key forever), default keep as is (hold). Nothing else is done."""
    import problems as P
    p = a.get("proposal") or {}
    due = _ict_day(HOLD_DAYS)
    tid = a.get("test_id")
    r = P.log(title=p["title"], owner="ceo", raised_by="Autopilot (hourly run)", kind="decision",
              details=(f"{p.get('details') or ''}\nWorking on: {a.get('model') or ''} {a.get('road_stage') or a.get('stage') or ''}, "
                       f"rule {a.get('rule')}.\nDefault: {HOLD} by {due}.")[:4000],
              asks_for=[p.get("option") or "Do it", "Keep as is (hold)"], recommendation="Keep as is (hold) until you decide",
              due=due, links={"test_id": tid} if str(tid or "").startswith("camp_") else {}, key=p["key"], actor="autoloop",
              merge="exact")   # ap1129 FX1: the key is the decision; a look-alike title never swallows another decision
    _card_written(a, r, p["key"])
    return f"proposal card {((r or {}).get('problem') or {}).get('id')} for Vincent (default {HOLD})"


def _coo_item(a: dict) -> str:
    """Profile fail: one item for Elle (COO), no numbers (she never sees positioning numbers)."""
    import problems as P
    it = a.get("item") or {}
    r = P.log(title=it["title"], owner="coo", raised_by="Autopilot (hourly run)", kind="physical", details=it.get("details") or "",
              key=it["key"], actor="autoloop", merge="exact")   # ap1129 FX1: one item per try, never merged by a look-alike title
    _card_written(a, r, it["key"])
    return f"Elle's profile item {((r or {}).get('problem') or {}).get('id')}"


def _card_written(a: dict, r, key: str) -> None:
    """ap1129 FX1: what the person was actually asked. A card that went into ANOTHER decision's card (merged under a different key)
    is not this decision's card, so the picker's try is not recorded for it (the try record and the asks never disagree)."""
    p = (r or {}).get("problem") if isinstance(r, dict) else None
    p = p if isinstance(p, dict) else {}
    a["_card"] = {"id": p.get("id"), "own": p.get("key") in (key, None), "into_key": p.get("key")}   # no card shape = as before


def _look_swap(a: dict) -> str:
    """Switch back to a look Vincent already approved, through the look picker's own save (market_workshop.autopilot_swap)."""
    import market_workshop as MW
    fn = getattr(MW, "autopilot_swap", None)
    if fn is None:
        raise ValueError("switching back to an approved look is not wired yet (market_workshop.autopilot_swap is missing); "
                         f"Vincent switches her back to version {a.get('to_version')} on the studio card")
    return str(fn(a.get("model"), int(a.get("to_version")), by="autopilot"))


def _road_write() -> None:
    """Task 4.1: the hourly copy of each model's road (model_road owns its file; a failed build keeps the last good one)."""
    if not _real_run():
        return
    try:
        import model_road as MR
        MR.write()
    except Exception:  # noqa: BLE001
        pass


def _sweep_meta() -> None:
    """Tests made elsewhere get their model before planning (test_meta.sweep never overwrites; unknown stays unknown = manual)."""
    if not _real_run():
        return
    try:
        import test_meta as TM
        TM.sweep()
    except Exception:  # noqa: BLE001
        pass


# ---------------- watchdog ----------------

NO_RESULT_GRACE_H = 12   # Vincent 2026-11-06: tests with no numbers close on their due date (12 h grace for late reads)


def _hours_past_due(test_id: str) -> float | None:
    """Hours since the read was due (last posted Reel + the stage's read age); None if nothing is posted yet."""
    try:
        import reel_schedule as RS
        import state as S
        from datetime import datetime, timezone, timedelta
        c = S.get_campaign(test_id) or {}
        pubs = []
        for r in ((c.get("qualification_read") or {}).get("rows") or []):
            if r.get("status") == "removed" or not r.get("published_at"):
                continue
            try:
                pubs.append(datetime.fromisoformat(str(r["published_at"]).replace("Z", "+00:00")))
            except ValueError:
                pass
        if not pubs:
            return None
        due = max(pubs) + timedelta(hours=float(RS.read_age_for(c) or 48))
        return (datetime.now(timezone.utc) - due).total_seconds() / 3600
    except Exception:
        return None


def _short_of_reels(test_id: str) -> bool:
    """FINISH_SAMPLE covers both 'make the Reels' and 'wait for the read'; only a Test with fewer posted Reels than its
    design is waiting for production (owner 2026-10-25: camp_0011 had all its Reels live and was only waiting 72 h)."""
    try:  # owner 2026-10-25: the same count next steps uses (published + scheduled RVs against the design)
        import next_test as NT
        import state as S
        return not NT.sample_coverage(S.get_campaign(test_id) or {})["covered"]
    except Exception:
        return True

def _close_solved_exceptions(st: dict, now: str) -> list:
    """ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): a bot's open question whose linked Problem is solved / answered closes
    with that evidence (Q17 C2 b1-b6 and Q2 FB1 stayed open after their answers). Bot questions only: the planner's own
    questions are re-asked from the Test's step, so they keep their own path."""
    ps = (_load(ROOT / "state" / "problems.json", {}) or {}).get("problems") or []
    solved = {}
    for p in ps:
        if not isinstance(p, dict) or p.get("status") != "solved":
            continue
        k = str(p.get("key") or "")
        if k.startswith("ex:"):
            solved[k[3:]] = p
        n = (p.get("links") or {}).get("exception_n")
        if n is not None:
            solved[str(n)] = p
    done = []
    for k, ex in (st.get("exceptions") or {}).items():
        if not isinstance(ex, dict) or ex.get("status") != "open" or str(ex.get("n")) not in solved:
            continue
        if not (str(k).startswith("bot:") or ex.get("code") == "BOT_QUESTION"):
            continue
        p = solved[str(ex["n"])]
        ex.update(status="resolved", resolved_at=now, resolution="linked problem solved",
                  resolution_evidence=f"{p.get('id')}: {str(p.get('resolution_note') or '')[:400]}",
                  answered_by=(p.get("answer") or {}).get("by") or p.get("solved_by"))
        done.append(ex.get("n"))
    return done


def _prod_zero_cards(live: bool) -> list:
    """ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): a Production cluster with 0 posted Reels 7+ days after its start ->
    ONE COS card per Test per ICT week, with a default (camp_0016 C5 started Oct 27 with 0 posts)."""
    import datetime as _d
    import auto_verdict as AV
    import next_test as NT
    import state as S
    ict = _d.timezone(_d.timedelta(hours=7))
    now = _d.datetime.now(ict)
    today = now.date()
    vr = {r.get("test"): r for r in (_load(ROOT / "state" / "volume_regulator.json", {}) or {}).get("rows") or [] if isinstance(r, dict)}
    handles = {p.get("id"): (p.get("ig_handle") or p.get("label") or p.get("id"))
               for p in (_load(ROOT / "state" / "accounts.json", {}) or {}).get("profiles") or [] if isinstance(p, dict)}
    out = []
    for c in S.get_campaigns():
        if not isinstance(c, dict) or c.get("ofm_stage") != "production" or c.get("end") or c.get("archived") or c.get("failed"):
            continue
        try:
            start = _d.date.fromisoformat(str(c.get("start") or "")[:10])
        except ValueError:
            continue
        days = (today - start).days
        if days < 7:
            continue
        cov = NT.sample_coverage(c)
        if cov["published"] > 0:
            continue
        sc = c.get("strategy_cluster")
        cid = (sc.get("id") if isinstance(sc, dict) else sc) or "?"
        acct = handles.get(c.get("profile_id")) or c.get("profile_id")
        causes = "; ".join(str(x.get("text")) for x in (vr.get(c["id"]) or {}).get("causes") or []) or "no cause recorded by the volume check"
        by = (today + _d.timedelta(days=2)).isoformat()
        body = (f"Vincent 2026-11-07 'Yes, fix all'. Production {cid} ({c['id']}) on {acct} started {start} and has 0 posted Reels "
                f"after {days} days ({cov['scheduled']} scheduled). Volume check: {causes}. Find what blocks it (sources, jobs, autopost) "
                f"and fix it or write why on this card. Default: {cid} Production stays open as it is and the Producer makes its Reels "
                f"from the next fresh {cid} sources; you write the cause on this card by {by}.")
        r = AV._card("custom", "chief", f"Production {cid} on {acct}: 0 posts in {days} days", body, c["id"],
                     f"prod-zero-{c['id']}-{now.strftime('%G-W%V')}", live)
        out.append({"test": c["id"], "days": days, "card": (r or {}).get("id")})
    return out


def watchdog(guide: dict, rules: dict) -> list[dict]:
    r8 = rules["R8"]
    alerts = []
    waiting = sorted({g["test_id"] for g in guide.get("tests") or [] for s in g.get("steps") or [] if s.get("code") == "FINISH_SAMPLE"
                      and not str(g.get("test_id")).startswith("plan:") and _short_of_reels(g["test_id"])})
    reads = sorted({g["test_id"] for g in guide.get("tests") or [] for s in g.get("steps") or [] if s.get("code") == "ENTER_READINGS"})
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True)
        last = db.execute("select max(created_at) from jobs").fetchone()[0] or 0
        import job_failures as JF   # a render that stopped on quality or the render cap is not a broken worker
        recent = ["quality_stop" if st == "failed" and JF.is_quality(res) else st
                  for st, res in db.execute("select state, result from jobs where archived_at is null or archived_at>0 order by created_at desc limit ?",
                                            (r8["failed_jobs_pause"],))]
        db.close()
        idle_h = (time.time() - last) / 3600 if last else None
        if waiting and (idle_h is None or idle_h >= r8["no_jobs_hours"]):
            alerts.append({"id": "no_jobs", "level": "critical", "title": f"No Reel job sent for {idle_h:.0f} h while {len(waiting)} Test(s) wait for Reels" if idle_h else "No Reel job ever sent",
                           "detail": ", ".join(waiting[:8]), "owner": "Producer"})
        if len(recent) >= r8["failed_jobs_pause"] and all(s in ("failed",) for s in recent):
            alerts.append({"id": "failed_streak", "level": "critical", "title": f"The last {len(recent)} Reel jobs failed",
                           "detail": "Check the worker and the job errors before sending more.", "owner": "Producer"})
    except sqlite3.Error as exc:
        alerts.append({"id": "queue_unreadable", "level": "warning", "title": "Job queue unreadable", "detail": str(exc)[:160]})
    try:
        posts = _load(ROOT / "state" / "reel_posts.json", {"posts": []}).get("posts") or []
        late = [p for p in posts if p.get("status") in ("scheduled", "sent", "unknown") and p.get("scheduled_for")
                and _age_h(p["scheduled_for"]) >= r8["post_late_hours"]]
        failed = [p for p in posts if p.get("status") == "failed" and _age_h(p.get("sent_at") or p.get("at")) < 48]
        if late:
            alerts.append({"id": "posts_late", "level": "warning", "title": f"{len(late)} post(s) past their time and not confirmed live",
                           "detail": ", ".join(p.get("request_id", "")[:40] for p in late[:5]), "owner": "Publisher"})
        if failed:
            alerts.append({"id": "posts_failed", "level": "warning", "title": f"{len(failed)} post(s) failed in the last 48 h",
                           "detail": "; ".join((p.get("error") or "")[:80] for p in failed[:3]), "owner": "Publisher"})
    except Exception as exc:
        alerts.append({"id": "posts_unreadable", "level": "warning", "title": "Post queue unreadable", "detail": str(exc)[:160]})
    if reads:
        alerts.append({"id": "reads_due", "level": "warning", "title": f"{len(reads)} Test(s) have readings due",
                       "detail": ", ".join(reads[:8]), "owner": "Analyst"})
    try:
        st = subprocess.run(["systemctl", "is-active", "dot-reels-worker"], capture_output=True, text=True, timeout=10).stdout.strip()
        if st != "active":
            alerts.append({"id": "worker_down", "level": "critical", "title": f"Reels worker is {st or 'unknown'}",
                           "detail": "dot-reels-worker on the VPS", "owner": "Chief of Staff"})
    except Exception:
        pass
    return alerts


# ---------------- money: R4 spend caps, R5 price band, R7 scale ----------------

def _scale_up(new_target: int) -> str:
    import goals as G
    g = G._load()
    m = g.setdefault("modes", {"ramp_up": {}, "steady": {}, "scale": {}})
    m.setdefault("ramp_up", {})["pool_target"] = int(new_target)
    m["updated"] = _now()
    G._save(g)
    return f"account pool target raised to {new_target}"


def money_check(rules: dict, guide: dict, live: bool, st: dict) -> tuple[dict, list[dict], list[dict], list[dict]]:
    """Returns (money summary, alerts, actions done or that would be done, questions)."""
    import money as MO
    m = MO.month()
    alerts, acts, asks = [], [], []
    r4, r5, r7 = rules["R4"], rules["R5"], rules["R7"]
    # R4 spend caps
    cap = r4["generation_month_usd"] if r4["on"] else 0
    over = bool(cap) and m["generation"] >= cap
    if over:
        alerts.append({"id": "spend_cap", "level": "critical", "owner": "Chief of Staff",
                       "title": f"Generation spend ${m['generation']:.2f} reached this month's cap ${cap}: new paid jobs "
                                + ("are paused" if live else "would pause (preview)"),
                       "detail": "Raise the R4 cap on the Autopilot card, or wait for the next month."})
    if live:
        cur = _load(PAUSE, None) if PAUSE.exists() else None
        if over and not cur:
            try:
                PAUSE.write_text(json.dumps({"by": "autopilot rule R4", "month": m["month"], "at": _now(),
                                             "reason": f"generation ${m['generation']:.2f} reached the ${cap} monthly cap"}))
                PAUSE.chmod(0o644)
                acts.append({"at": _now(), "rule": "R4", "test_id": "-", "code": "PAUSE_PAID_JOBS", "result": "paid jobs paused"})
            except OSError as exc:
                alerts.append({"id": "pause_failed", "level": "critical", "title": "Could not pause paid jobs", "detail": str(exc)[:160]})
        elif cur and (not over) and cur.get("by") == "autopilot rule R4":
            PAUSE.unlink(missing_ok=True)
            acts.append({"at": _now(), "rule": "R4", "test_id": "-", "code": "RESUME_PAID_JOBS", "result": "paid jobs resumed"})
    tcap = r4["tools_month_usd"] if r4["on"] else 0
    if tcap and m["fixed_total"] > tcap:
        alerts.append({"id": "tools_cap", "level": "warning", "owner": "Analyst",
                       "title": f"Fixed costs ${m['fixed_total']:.2f} a month are above the ${tcap} cap", "detail": "See the cost list."})
    # R5 price band
    lo, hi = (r5["ppv_min_usd"], r5["ppv_max_usd"]) if r5["on"] else (0, 0)
    if lo or hi:
        out = [p for p in MO.prices(7) if (lo and p["usd"] < lo) or (hi and p["usd"] > hi)]
        m["price_band"] = {"min": lo or None, "max": hi or None, "outside_7d": len(out)}
        if out:
            alerts.append({"id": "price_band", "level": "warning", "owner": "Growth",
                           "title": f"{len(out)} PPV offer(s) in the last 7 days outside ${lo or 0}–${hi or '∞'}",
                           "detail": ", ".join(f"${p['usd']:g} ({p['where']}, {p['origin']})" for p in out[:6])})
    # R7 scale
    set7 = r7["on"] and r7["margin_min_pct"] and r7["cost_per_net_max_cents"] and r7["accounts_max"]
    eng = guide.get("engine") or {}
    m["scale"] = {"rule_set": bool(set7), "mode": eng.get("mode"), "target": eng.get("target"),
                  "qualified": eng.get("qualified"), "full_stable": eng.get("full_stable")}
    if set7 and m["net"]:
        bad = [why for ok, why in ((m["margin_pct"] is None or m["margin_pct"] >= r7["margin_min_pct"],
                                    f"margin {m['margin_pct']}% is under {r7['margin_min_pct']}%"),
                                   (m["cost_per_net"] is None or m["cost_per_net"] * 100 <= r7["cost_per_net_max_cents"],
                                    f"{(m['cost_per_net'] or 0) * 100:.0f} cents of cost per $1 NET is over {r7['cost_per_net_max_cents']}"))
               if not ok]
        if bad:
            m["scale"]["blocked"] = bad
            last_scale = st.get("last_scale") or {}
            alerts.append({"id": "scale_margin", "level": "critical" if last_scale else "warning", "owner": "Chief of Staff",
                           "title": "Scale rule: " + "; ".join(bad) + ". No scale step this month.",
                           "detail": ("The owner decides whether to roll the last scale step back." if last_scale
                                      else "No scale step was ever taken, so there is nothing to roll back.")})
            if last_scale:   # v179: a rollback question only after a real SCALE_UP
              asks.append({"id": f"R7:{m['month']}:rollback", "test_id": "-", "code": "SCALE_ROLLBACK",
                         "title": "Margin or cost is past its limit: roll back the last scale step (lower the account pool target)?",
                         "why": "; ".join(bad)})
        elif eng.get("full_stable") and eng.get("target") and int(eng["target"]) < r7["accounts_max"] \
                and _age_h((st.get("last_scale") or {}).get("at") or "1970-01-01T00:00:00Z") >= 30 * 24:
            new = int(eng["target"]) + 1
            if live:
                try:
                    acts.append({"at": _now(), "rule": "R7", "test_id": "-", "code": "SCALE_UP", "result": _scale_up(new)})
                    st["last_scale"] = {"at": _now(), "target": new, "month": m["month"]}
                except Exception as exc:
                    acts.append({"at": _now(), "rule": "R7", "test_id": "-", "code": "SCALE_UP", "error": str(exc)[:200]})
            else:
                acts.append({"id": "R7:SCALE_UP", "rule": "R7", "test_id": "-", "code": "SCALE_UP",
                             "summary": f"raise the account pool target from {eng['target']} to {new}"})
    return m, alerts, acts, asks


def _notify(lines: list[str]):
    """The health checker's push channel (/etc/holefm-health.json notify), when the owner configured one."""
    n = _load(HEALTH_CFG, {}).get("notify") or {}
    if not lines or n.get("type") != "telegram" or not (n.get("bot_token") and n.get("chat_id")):
        return False
    import urllib.parse
    import urllib.request
    data = urllib.parse.urlencode({"chat_id": n["chat_id"], "text": "hole.fm autopilot\n" + "\n".join(lines)[:3500]}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{n['bot_token']}/sendMessage", data=data), timeout=15)
        return True
    except Exception:
        return False


# ---------------- the loop ----------------

BOT_OWNER = {"Producer": "producer", "Strategist": "strategist", "Growth": "growth", "Chief of Staff": "chief",
             "Publisher": "publisher", "Analyst": "analyst"}
BOT_TASK_KEYS = ("id", "test_id", "code", "bot", "summary", "why", "max_reels")   # simfix2-1202 SIM-7: + the hand-out's room


def _bot_task(a: dict) -> dict:
    """One hourly to-do for a bot (st["bot_tasks"]), from a planned bot action. max_reels = the test credit room a MAKE_REELS
    hand-out carries (None on every other to-do)."""
    return {k: a.get(k) for k in BOT_TASK_KEYS}


def _sync_bot_cards(st: dict, bot_tasks: list, now: str) -> None:
    """v185 (owner 2026-10-26 "plan tasks and assign bots"): every Autopilot to-do for a bot is a card on the Weekly board,
    owned by that bot, dated today (ICT). One card per to-do id (request id autoloop-bot-<id>); a card whose to-do is gone is
    cancelled, a cancelled card whose to-do comes back is planned again. The bot marks it in progress / done itself."""
    import work_planning as WP
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    cards = st.setdefault("bot_cards", {})
    today = _dt.now(_Z("Asia/Bangkok")).date().isoformat()
    live_ids = set()

    def _apply(action, **kw):
        for attempt in range(3):
            try:
                return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                    continue
                raise

    for t in bot_tasks:
        owner = BOT_OWNER.get(str(t.get("bot") or ""))
        if not owner or not t.get("id"):
            continue
        tid = str(t["id"])
        live_ids.add(tid)
        rid = "".join(ch if ch.isalnum() or ch in "_.:-" else "-" for ch in f"autoloop-bot-{tid}")[:200]
        known = cards.get(tid)
        if known:
            if known.get("status") == "cancelled":
                try:
                    _apply("status", task_id=known["task_id"], patch={"status": "planned"}, request_id=f"{rid}-reopen-{now[:13]}"[:200],
                           reason="autopilot: this to-do is back on the hourly list")
                    known["status"] = "planned"
                except WP.WorkPlanningError:
                    pass
            continue
        test_id = t.get("test_id")
        patch = {"kind": "custom", "owner": owner, "scheduled_date": today,
                 "title": f"Autopilot to-do: {t.get('summary') or t.get('code')}" + (f" ({test_id})" if test_id and str(test_id).startswith("camp_") else ""),
                 "details": (f"From the hourly Autopilot run ({t.get('code')}). {t.get('why') or ''}\n"
                             "Mark it in progress when you start, tick the checks, and mark it done with evidence. "
                             "It is cancelled by itself if the step leaves the Autopilot list.")[:2000],
                 "links": {"test_id": test_id} if test_id and str(test_id).startswith("camp_") else {}}
        patch["title"] = patch["title"][:200]
        for attempt in range(2):
            try:
                r = _apply("create", patch=patch, request_id=rid, reason=f"autopilot: to-do for {t.get('bot')}")
                cards[tid] = {"task_id": r["task"]["id"], "status": "planned", "at": now}
                break
            except WP.WorkPlanningError as exc:
                code = getattr(exc, "code", "")
                if code == "request_conflict":
                    cards[tid] = {"task_id": WP._source_id("manual:" + rid), "status": "planned", "at": now}
                    break
                if patch["links"] and attempt == 0 and "Unknown" in str(exc):
                    patch["links"] = {}
                    continue
                raise
    # close cards whose to-do left the list (only while the card is still open)
    board = {x["id"]: x for x in WP.view(include_all=True).get("all_tasks") or []}
    for tid, c in list(cards.items()):
        if tid in live_ids:
            continue
        task = board.get(c.get("task_id"))
        if task and task.get("status") in ("planned", "in_progress", "waiting", "blocked"):
            try:
                _apply("status", task_id=c["task_id"], patch={"status": "cancelled"}, request_id=f"autoloop-bot-close-{c['task_id']}-{now[:13]}"[:200],
                       reason="autopilot: this to-do left the hourly list (done or no longer needed)")
            except WP.WorkPlanningError:
                continue
        if not task or task.get("status") == "done":
            cards.pop(tid, None)      # finished by the bot (or gone): forget it
        else:
            c["status"] = "cancelled"


def run(dry: bool | None = None) -> dict:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a") as lk:
        for _ in range(120):  # relay() holds the lock for seconds at most
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(1)
        else:
            return {"skipped": "already running"}
        import next_test as NT
        pol = policy()
        live = pol["live"] and not dry
        rules = pol["rules"]
        st = _load(STATUS, {"actions": [], "exceptions": {}, "seen": {}, "done": {}})
        st.setdefault("exceptions", {}); st.setdefault("seen", {}); st.setdefault("done", {}); st.setdefault("actions", [])
        guide = NT.guide()
        now = _now()
        would, did, new_lines, current_ids, new_qs = [], [], [], set(), []
        md = mode()
        tests = {}
        try:
            import state as S
            tests = {t.get("id"): t for t in S.get_campaigns()}
        except Exception:
            pass
        away = bool(md.get("on") and live)
        rec = bool(not dry and _real_run())   # ap1128 K: the shadow line is written by real runs only (never a dry run)
        if not dry:
            _sweep_meta()
        _scope_log.clear()
        bot_tasks, alert_items = [], []
        waiting, prev_wait = {}, dict(st.get("waiting") or {})   # verdicts5 change 1: rebuilt every run (re-checked each hour)
        groups = list(guide.get("tests") or [])
        for ps in guide.get("portfolio") or []:
            if ps.get("code") == "START_NEXT_CLUSTER" and ps.get("test_id"):
                groups.append({"test_id": ps["test_id"], "stage": "production", "account": None, "steps": [ps]})
        for ps in guide.get("production") or []:  # Production Health reviews (no test_id of their own: the pair's key)
            tid = (((ps.get("proposal") or {}).get("draft") or {}).get("repair_test") or {}).get("supersedes_test_id") or ps.get("group")
            groups.append({"test_id": tid, "stage": "production", "account": None, "steps": [ps]})
        try:   # ap1128 K: the road's Look, Profile and Production verdicts, per model (a hold is only reported, with why)
            road_groups, road_report = _road_groups(st)
        except Exception as exc:  # noqa: BLE001
            road_groups, road_report = [], {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        groups += road_groups
        groups += _carousel_lane_groups(guide, tests)   # fix1201: carousel tests with no post past their written run time
        if not dry:   # ap1129 FX1: each try's pass / fail goes where the pickers read it, before they pick (never on a dry run)
            _close_tries(road_groups)
        st["road"] = {"at": now, "models": road_report}
        st["production_notes"] = {"at": now, "notes": list(guide.get("production_notes") or [])}   # verdicts5 3c/3d: notes only, nothing acts
        _no_option_log.clear()
        st["road"]["no_option"] = _no_option_log   # ap1128 J: filled by _plan_road below ("no option: <reason>", no card)
        try:   # v184 (Vincent 2026-10-26 19:00 ICT: "No pause that"): a Test on hold gets no planned action at all
            import job_exclusions as JX
            _held = JX.held_tests()
        except Exception:
            _held = {}
        for g in groups:
            if _held and str(g.get("test_id") or "").lower() in _held:
                continue
            if (tests.get(g.get("test_id")) or {}).get("repair_of_stage") == "production":
                g = {**g, "stage": "production_usr_repair"}  # a Production repair is Stage B work (R6)
            for step in g.get("steps") or []:
                try:
                    a = plan(g, step, rules)
                except Exception as exc:   # v179: one bad item becomes a question, never a crash of the hourly run
                    a = {"id": f"{g.get('test_id')}:{step.get('code')}", "test_id": g.get("test_id") or "-", "code": step.get("code"),
                         "stage": g.get("stage"), "account": g.get("account"), "kind": "exception", "rule": "R8",
                         "title": f"The autopilot could not plan {step.get('code')}: {str(exc)[:200]}", "why": (step.get("why") or "")[:300]}
                if not a:
                    continue
                if a["kind"] == "wait":   # verdicts5 change 1: no verdict, no question, nothing executed; on record until the US share reads
                    waiting[a["id"]] = {"test_id": a.get("test_id"), "account": a.get("account"), "code": a.get("code"), "why": a.get("why"),
                                        "since": (prev_wait.get(a["id"]) or {}).get("since") or now, "checked": now}
                    _scope_log.append({"id": a["id"], "model": _model_of(a), "stage": None, "mode": None, "code": a.get("code"),
                                       "kind": "wait", "summary": a.get("summary"),
                                       "outcome": US_WAIT if a.get("us_wait") else a.get("summary")})   # simfix-1202: its own reason
                    continue
                if a["kind"] == "bot":
                    bot_tasks.append(_bot_task(a))
                    continue
                # ap1128 K1: the scope of this model at this stage. auto = as before; shadow / manual = the owner's question
                smode, smodel, sstage = scope_of(a)
                a["scope"] = {"mode": smode, "model": smodel, "stage": sstage}
                if a["kind"] not in ("exception", "road_pass") and not a.get("always_proposal") and smode != "auto":
                    if a.get("fail_48h"):
                        a = {k: v for k, v in a.items() if k not in ("by", "basis", "value", "summary", "autopilot_only", "fail_48h")}
                        a.update(kind="exception", rule="R8")
                    else:
                        a = {**a, "owner_call": True, "scope_hold": True}
                srow = {"id": a["id"], "model": smodel, "stage": sstage, "mode": smode, "code": a.get("code"), "kind": a.get("kind"),
                        "summary": a.get("summary") or a.get("title"), "outcome": None}
                _scope_log.append(srow)
                if a.get("fail_48h") and (not away or not rules.get(a["rule"], {}).get("on", True)):
                    # v182: Approval mode (or R1 off): the owner's question, exactly as before (post more or replace)
                    a = {k: v for k, v in a.items() if k not in ("by", "basis", "value", "summary", "autopilot_only", "fail_48h")}
                    a.update(kind="exception", rule="R8")
                elif a.get("autopilot_only") and away and not rules.get(a["rule"], {}).get("on", True):
                    a = {**a, "kind": "exception"}   # the owner switched this Autopilot-mode rule off
                elif a.get("owner_call") and (not away or a.get("scope_hold")):
                    ex = st["exceptions"].get(a["id"])
                    if (ex and ex.get("status") == "answered" and str(ex.get("answered_by") or "").startswith("owner")
                            and _approved(ex.get("answer"), a)):   # v179: Vincent's own answer only, never a relayed one
                        a = {**a, "by": f"owner (answer to Q{ex['n']})",
                             "basis": f"owner answered Q{ex['n']}: {str(ex.get('answer'))[:200]}"}
                        # falls through to execute below as the owner's own call
                    elif (ex and ex.get("status") == "open" and _judge_due(a, ex)):
                        # judge-1203 (Vincent Dec 3 "yes the code should be that"): a verdict question with no answer for the
                        # window applies as the code's verdict, no click; the window counted from when it was asked
                        a = {**a, "by": f"rule {a['rule']} (24 h rule: no overrule by Vincent on Q{ex['n']})",
                             "verdict_at": ex.get("since")}
                    else:
                        a = {**a, "kind": "exception", "recommend": a.get("summary"),
                             "title": f"{a.get('title') or a['code']}: recommended, {a.get('summary')}"
                                      + (f" (autopilot scope: {sstage} is {smode} for {smodel or 'an unknown model'})"
                                         if a.get("scope_hold") else "")}
                a["cluster"] = g.get("cluster")
                current_ids.add(a["id"])
                st["seen"].setdefault(a["id"], now)
                rule = a["rule"]
                if a.get("alert"):
                    alert_items.append({"id": "elle:" + a["id"], "level": "critical" if a.get("level") == "critical" else "warning",
                                        "owner": "Elle", "title": a.get("title"), "detail": a.get("why") or "",
                                        "route": a.get("route")})
                if a["kind"] == "exception" or not rules.get(rule.split("|")[0], {}).get("on", True):
                    if a["code"] in WAIT_FIRST and _age_h(st["seen"][a["id"]]) < rules["R1"]["incomplete_wait_days"] * 24:
                        continue
                    ex = st["exceptions"].get(a["id"])
                    if not ex or ex.get("status") == "resolved":
                        n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
                        st["exceptions"][a["id"]] = {"n": n, "id": a["id"], "test_id": a["test_id"], "account": a.get("account"),
                                                     "code": a["code"], "question": a.get("title"), "why": a.get("why"),
                                                     "recommendation": a.get("recommend") and f"yes = {a['recommend']}",
                                                     "status": "open", "since": now,
                                                     **({"level": a["level"]} if a.get("level") else {}),
                                                     **({"route": a["route"]} if a.get("route") else {})}
                        new_lines.append(f"Q{n}: {a.get('title')} ({a['test_id']})")
                        new_qs.append(st["exceptions"][a["id"]])
                    qn = st["exceptions"][a["id"]].get("n")
                    srow["outcome"] = f"asked Q{qn}"
                    if rec:
                        _shadow(a, f"asked Vincent (Q{qn})", f"ask:{qn}")
                    continue
                if a["id"] in st["done"]:
                    srow["outcome"] = "done before"
                    continue
                if not live:
                    would.append({k: a.get(k) for k in ("id", "rule", "test_id", "account", "code", "summary", "why")})
                    srow["outcome"] = "would (preview)"
                    if rec:
                        _shadow(a, "preview (not acted)", "preview")
                    continue
                held = _judge_hold(a, st, now, tests)   # judge-1203: a code verdict waits 24 h for Vincent's overrule
                if held:
                    waiting[a["id"]] = {"test_id": a.get("test_id"), "account": a.get("account"), "code": a.get("code"), "why": held,
                                        "since": (prev_wait.get(a["id"]) or {}).get("since") or now, "checked": now, "judge": True}
                    srow["outcome"] = held
                    continue
                try:
                    msg = execute(a)   # failures are caught below and become a question
                    _judge_applied(a, st, now, msg)
                    st["done"][a["id"]] = now
                    srow["outcome"] = f"acted: {str(msg)[:160]}"
                    _ex = st["exceptions"].get(a["id"])
                    if a.get("scope") and _ex and _ex.get("status") == "open":   # K: a question its own action answered
                        _ex.update(status="done", done_at=now, result=msg)
                    if rec:
                        _shadow(a, _would(a), "acted")
                    if a.get("by") and a["id"] in st["exceptions"]:
                        st["exceptions"][a["id"]].update(status="done", done_at=now, result=msg)
                    did.append({"at": now, "rule": rule, "test_id": a["test_id"], "code": a["code"], "result": msg})
                    if a.get("then_production") and rules.get("R6", {}).get("on", True):
                        # v185 (camp_0011, 2026-10-26 18:35 ICT): the guide is read once per run, so a PASS recorded here only
                        # reached R6 on the NEXT hourly run (an hour's gap). Production now starts in the same run; a failure
                        # becomes a loud question of its own.
                        pid_ = f"{a['test_id']}:PRODUCTION_STAGE_B"
                        if pid_ not in st["done"]:
                            try:
                                pmsg = _production(a["test_id"])
                                st["done"][pid_] = now
                                did.append({"at": now, "rule": "R6", "test_id": a["test_id"], "code": "PRODUCTION_STAGE_B", "result": pmsg})
                            except Exception as pexc:
                                perr = str(pexc)[:300]
                                did.append({"at": now, "rule": "R6", "test_id": a["test_id"], "code": "PRODUCTION_STAGE_B", "error": perr})
                                if pid_ not in st["exceptions"] or st["exceptions"][pid_].get("status") == "resolved":
                                    n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
                                    st["exceptions"][pid_] = {"n": n, "id": pid_, "test_id": a["test_id"], "account": a.get("account"),
                                                              "code": "PRODUCTION_STAGE_B", "question": f"The autopilot recorded the PASS but could not start Production: {perr}",
                                                              "why": a.get("why"), "status": "open", "since": now}
                                    new_lines.append(f"Q{n}: could not start Production ({a['test_id']}): {perr[:120]}")
                                    new_qs.append(st["exceptions"][pid_])
                    if a["kind"] == "operator" or a.get("value") == "REPLACE":
                        new_lines.append(f"Operator: {a.get('summary')} ({a.get('account')})")
                except Exception as exc:
                    err = str(exc)[:300]
                    did.append({"at": now, "rule": rule, "test_id": a["test_id"], "code": a["code"], "error": err})
                    srow["outcome"] = f"failed: {err[:160]}"
                    if rec:
                        _shadow(a, f"failed: {err[:120]}", "failed")
                    ex = st["exceptions"].get(a["id"])
                    if not ex or ex.get("status") == "resolved":
                        n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
                        st["exceptions"][a["id"]] = {"n": n, "id": a["id"], "test_id": a["test_id"], "account": a.get("account"),
                                                     "code": a["code"], "question": f"The autopilot could not {a.get('summary')}: {err}",
                                                     "why": a.get("why"), "status": "open", "since": now}
                        new_lines.append(f"Q{n}: could not {a.get('summary')} ({a['test_id']}): {err[:120]}")
                        new_qs.append(st["exceptions"][a["id"]])
        st["waiting"] = waiting   # verdicts5 change 1: what waits for the phone read this hour (an old US_HOLD question resolves itself)
        try:
            alerts = watchdog(guide, rules)
        except Exception as exc:
            alerts = [{"id": "watchdog_error", "level": "warning", "title": "Watchdog failed", "detail": str(exc)[:160]}]
        alerts += alert_items
        try:
            money_sum, m_alerts, m_acts, m_asks = money_check(rules, guide, live, st)
        except Exception as exc:
            money_sum, m_alerts, m_acts, m_asks = {"error": str(exc)[:200]}, [], [], []
        alerts += m_alerts
        for x in m_acts:
            (did if live else would).append(x)
        for a in m_asks:
            current_ids.add(a["id"])
            if a["id"] not in st["exceptions"] or st["exceptions"][a["id"]].get("status") == "resolved":
                n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
                st["exceptions"][a["id"]] = {"n": n, "id": a["id"], "test_id": "-", "account": None, "code": a["code"],
                                             "question": a["title"], "why": a["why"], "status": "open", "since": now}
                new_lines.append(f"Q{n}: {a['title']}")
                new_qs.append(st["exceptions"][a["id"]])
        try:
            g_alerts, g_acts = _day_guard(md, live) if not dry else ([], [])
        except Exception as exc:
            g_alerts, g_acts = [{"id": "day_guard_error", "level": "warning", "title": "Autopilot mode day guard failed",
                                 "detail": str(exc)[:160]}], []
        alerts += g_alerts
        did += g_acts
        try:
            import funnel_tests as FT
            for t in FT.evaluate(False):   # v179: funnel work stays human; results go to Growth / Vincent, no auto rollback
                r = t.get("result") or {}
                bot_tasks.append({"id": f"funnel:{t['id']}", "test_id": t.get("page_id"), "code": "FUNNEL_TEST_RESULT", "bot": "Growth",
                                  "summary": f"Funnel test {t['id']}: {t.get('would')} ({r.get('why')}); raise it to Vincent "
                                             "(marketing_autopilot_raise), nothing is changed by itself"})
                would.append({"at": now, "rule": "R12", "test_id": t.get("page_id"), "code": "FUNNEL_TEST",
                                                          "result": f"{t.get('id')}: {t.get('status') or t.get('would')} ({r.get('why')})"
                                                          + (f"; {r['action']}" if r.get("action") else "")})
                if t.get("status") in ("rollback_failed",):
                    alerts.append({"id": f"funnel:{t['id']}", "level": "critical", "owner": "Growth",
                                   "title": f"Funnel test {t['id']} did worse and could not be rolled back",
                                   "detail": (r.get("action") or "")[:200]})
                if t.get("status") == "inconclusive":
                    bot_tasks.append({"id": f"funnel:{t['id']}", "test_id": t.get("page_id"), "code": "FUNNEL_TEST_INCONCLUSIVE",
                                      "bot": "Growth", "summary": f"Funnel test {t['id']}: too little traffic to judge; kept"})
        except Exception as exc:
            alerts.append({"id": "funnel_tests_error", "level": "warning", "title": "Funnel tests could not be checked",
                           "detail": str(exc)[:160]})
        new_qs += _ingest_inbox(st)
        st["money"] = money_sum
        if not dry and _age_h((st.get("attribution") or {}).get("at") or "1970-01-01T00:00:00Z") >= 1:
            # Dec 1 2026 (owner): old per-Reel tracer retired Dec 1; one money truth = stacked_net / the unit money store / owner_pnl.
            # core/net_attribution.py and its last state/net_attribution.json are kept; the stamp keeps this block hourly (Insights).
            st["attribution"] = {"at": now, "retired": "old per-Reel tracer retired Dec 1 2026"}
            try:  # owner 2026-10-25: Insights reader (account US estimate, every 6 h per account)
                import insights_reader as IR
                IR.run()
            except Exception as exc:
                st["insights_error"] = str(exc)[:200]
        _supersede_retired(st, now, tests)   # v180b: stale pre-v180 PVR questions close as superseded
        # a question whose step is gone is resolved (someone decided, or the evidence arrived)
        for k, ex in st["exceptions"].items():
            if ex.get("status") == "open" and k not in current_ids and not k.startswith("bot:"):
                ex.update(status="resolved", resolved_at=now)
        st["seen"] = {k: v for k, v in st["seen"].items() if k in current_ids}
        prev = {a["id"] for a in st.get("alerts") or []}
        new_alerts = [a for a in alerts if a["id"] not in prev]
        new_lines += [("🔴 " if a["level"] == "critical" else "🟠 ") + a["title"] for a in new_alerts]
        try:   # v184 (Vincent 2026-10-26 19:11 ICT): Production source supply: low supply schedules scrapes at once, the
            import source_supply as SSUP   # filter queue is Strategist work; never a Vincent question
            if STATUS != ROOT / "state" / "autoloop.json":
                raise LookupError("test run")   # tests: never touch the real research schedule
            if live:
                SSUP.run(live=True)
            bot_tasks += SSUP.bot_tasks()
        except LookupError:
            pass
        except Exception as exc:
            bot_tasks.append({"id": "sources:error", "test_id": "-", "code": "SOURCE_SUPPLY_ERROR", "bot": "Chief of Staff",
                              "summary": f"source supply check failed: {str(exc)[:200]}", "why": "v184"})
        try:   # v240 (Vincent 2026-10-29 14:30 ICT): desire tag auto-confirm, source watchlist adds, hold-lift / POS-02 CEO cards
            import loops_desire_source as LDS
            if STATUS != ROOT / "state" / "autoloop.json":
                raise LookupError("test run")
            st["loops_v240"] = {k: v for k, v in LDS.run(live=bool(live)).items()
                                if k in ("at", "confirmed", "watchlist", "hold_lift", "pos02_card", "tags")}
        except LookupError:
            pass
        except Exception as exc:
            bot_tasks.append({"id": "loops:v240:error", "test_id": "-", "code": "LOOPS_V240_ERROR", "bot": "Chief of Staff",
                              "summary": f"v240 desire/source loop failed: {str(exc)[:200]}", "why": "v240"})
        try:   # 2026-11-06 PC-Claude, build b15 (Vincent approved): winners feed the 30% remix lane (Producer to-do per winner)
            import winners as WN
            if STATUS != ROOT / "state" / "autoloop.json":
                raise LookupError("test run")
            bot_tasks += WN.bot_tasks()
        except LookupError:
            pass
        except Exception as exc:
            bot_tasks.append({"id": "winners:error", "test_id": "-", "code": "WINNERS_ERROR", "bot": "Chief of Staff",
                              "summary": f"winners check failed: {str(exc)[:200]}", "why": "b15"})
        try:   # v236 (Vincent 2026-10-29 09:28 ICT "we need a better loop where it onyl wake up when needed and call upon? and you
            import wake_dispatch as WD   # sort of keep track of them but dont rely on routiens"): Reads due, bot to-dos and free Stage A
            # slots become wake inputs (core/wake_events.py); stuck / capped / key-refused wakes come back as Chief of Staff to-dos
            bot_tasks += WD.from_autoloop(guide, bot_tasks, write=bool(live and STATUS == ROOT / "state" / "autoloop.json"), now_iso=now)
        except Exception as exc:
            alerts.append({"id": "wakes_error", "level": "warning", "title": "Bot wake inputs could not be saved",
                           "detail": str(exc)[:160]})
        st["bot_tasks"] = bot_tasks
        try:   # v231 (Vincent 2026-10-29 07:09 ICT "Clearly u didnt put loops in to resolve shit"): verdict follow-ons,
            import auto_verdict as AV   # ambiguous calls to the Problems list, one audit line each (core/auto_verdict.py)
            st["auto_verdict"] = AV.run(live=live and STATUS == ROOT / "state" / "autoloop.json", did=did,
                                        exceptions=st["exceptions"], now=now)
        except Exception as exc:
            alerts.append({"id": "auto_verdict_error", "level": "warning", "title": "Verdict follow-ons could not run",
                           "detail": str(exc)[:160]})
        if not dry:   # ctrlfix-1107: a bot question closes when its linked Problem is solved
            try:
                closed = _close_solved_exceptions(st, now)
                if closed:
                    st.setdefault("closed_by_problem", []).extend({"n": n, "at": now} for n in closed)
            except Exception as exc:
                alerts.append({"id": "closed_by_problem_error", "level": "warning", "title": "Solved problems could not close questions",
                               "detail": str(exc)[:160]})
        try:   # ctrlfix-1107: Production with 0 posts after 7 days -> one COS card a week
            st["prod_zero"] = _prod_zero_cards(live and not dry and STATUS == ROOT / "state" / "autoloop.json")
        except Exception as exc:
            alerts.append({"id": "prod_zero_error", "level": "warning", "title": "Production zero-post check failed", "detail": str(exc)[:160]})
        if live and STATUS == ROOT / "state" / "autoloop.json":   # tests: never touch the real board
            try:
                _sync_bot_cards(st, bot_tasks, now)
            except Exception as exc:
                alerts.append({"id": "bot_cards_error", "level": "warning", "title": "Autopilot to-dos could not reach the board",
                               "detail": str(exc)[:160]})
        st.update(mode="live" if live else "preview", signed=pol.get("signed"), last_run=now, would=would, alerts=alerts,
                  actions=(st["actions"] + did)[-300:], rules_text=pol["text"])
        if md.get("on") and live:
            # Autopilot mode: Slack gets edge cases only (new questions, critical alerts); the rest stays on the dashboard
            for ex in new_qs:
                _queue(("🔴 " if ex.get("level") == "critical" else "") + _ask_text(ex), "question", f"q:{ex['id']}")
            for a in new_alerts:
                if a["level"] == "critical":
                    _queue(f"🔴 {a['title']}" + (f"\n{a['detail']}" if a.get("detail") else "")
                           + (f"\nThe {a['owner']} bot is on it; nothing needed from you unless it asks." if a.get("owner") else ""),
                           "alert", f"a:{a['id']}:{now[:13]}")
        elif not dry:
            st["notified"] = _notify(new_lines) if new_lines else st.get("notified")
        if not dry:
            _save(STATUS, st)
            write_effective()
            _road_write()   # ap1128 K / Task 4.1: the hourly copy of each model's road
            try:   # v182: the bridge's copy of the clusters excluded from job creation
                import job_exclusions as JX
                JX.mirror()
            except Exception:
                pass
        return {"mode": st["mode"], "did": did, "would": would, "new": new_lines,
                "open_exceptions": [e for e in st["exceptions"].values() if e.get("status") == "open"], "alerts": alerts}


def status() -> dict:
    st = _load(STATUS, {})
    pol = policy()
    return {"mode": "live" if pol["live"] else "preview", "policy": {k: pol[k] for k in ("rules", "signed", "live", "text")},
            "last_run": st.get("last_run"), "would": st.get("would") or [], "actions": (st.get("actions") or [])[-50:][::-1],
            "exceptions": sorted([e for e in (st.get("exceptions") or {}).values() if e.get("status") not in ("resolved", "merged")
                                  and not (e.get("status") == "done" and _age_h(e.get("done_at")) > 48)], key=lambda e: e.get("n", 0)),
            "alerts": st.get("alerts") or [], "money": live_money(st.get("money")), "paid_jobs_paused": _paused(st),
            "bot_tasks": st.get("bot_tasks") or [],
            "lessons_to_review": _safe(lessons_to_review), "funnel_tests": _safe(_funnel_recent),
            "net_attribution": _safe(_attribution),
            "stories_hold": _safe(_stories_hold),   # v167 (bots' dry check 2026-10-25)
            "spend_caps": _safe(_spend_caps),       # v176: signed caps enforced on the server (bridge + Kling hook)
            "insights": _safe(_insights),
            "autopilot_mode": {**mode(), "slack": _slack_public(),
                               "note": "On: the owner hears only edge cases, in Slack (new questions, critical alerts, questions a "
                                       "bot raised with marketing_autopilot_raise). Raise one only when the rules and your skill "
                                       "cannot decide it; answered questions show their answer here."}}


def _spend_caps():
    import spend_caps as SC
    return SC.status()


def _stories_hold():
    import stories as ST
    h = ST.hold()
    return ({"on": True, "by": h.get("by"), "since": h.get("since"), "words": h.get("words"),
             "effect": "No Stories jobs, posts, targets or readings until Vincent lifts it (state/stories_hold.json on=false)."}
            if h else {"on": False})


def _safe(fn):
    try:
        return fn()
    except Exception as exc:
        return {"error": str(exc)[:160]}


def _insights():
    import insights_reader as IR
    return IR.summary()


def _attribution():
    # ap1128 P (owner decision D3, Nov 28): Stacked signups are the money truth, so the status reads stacked_net, not the click model
    import stacked_net as SN
    return SN.as_attribution()


def _funnel_recent():
    import funnel_tests as FT
    return FT.recent(10)


def guard(rule: str, request_id: str, owner_instruction: str = "", **ctx) -> str:
    """R11-R13 for the connector's widened tools. A bot call (request_id 'grok-...') passes with the owner's own words, or in
    Autopilot mode inside the rule's caps; anything else is refused with the reason. Other callers are unchanged."""
    if not str(request_id or "").startswith("grok-"):
        return "not a bot call"
    ex = owner_answer(owner_instruction)
    if ex:
        return f"owner (answer to Q{ex['n']})"
    if rule == "R12":   # v179 (Vincent 2026-10-26): funnel work stays human, never the autopilot
        raise ValueError("funnel work stays human (Vincent 2026-10-26): Growth only raises funnel ideas with "
                         "marketing_autopilot_raise; it never starts a funnel test")
    eff = _load(EFFECTIVE, {})
    if not eff.get("autopilot_mode"):
        raise ValueError("Approval mode: this is Vincent's call. Raise it with marketing_autopilot_raise; after Vincent answers yes "
                         "on the Autopilot card, pass owner_instruction \"Q<n>\" (words relayed by a bot never count).")
    if not (eff.get("rules") or {}).get(rule):
        raise ValueError(f"autopilot rule {rule} is switched off; raise it with marketing_autopilot_raise")
    if rule == "R12" and eff.get("funnel_tests_running"):
        t = eff["funnel_tests_running"][0]
        raise ValueError(f"one funnel test at a time: {t.get('id')} runs until {t.get('ends_at')}")
    if rule == "R13":
        lo, hi = (eff.get("ppv_band") or [0, 0])[:2]
        if not (lo and hi):
            raise ValueError("no R5 price band is set, so no PPV price may change in Autopilot mode")
        bad = [x for x in ctx.get("prices") or [] if not lo <= float(x) <= hi]
        if bad:
            raise ValueError(f"PPV price(s) {', '.join(f'${float(x):g}' for x in bad)} outside the R5 band ${lo}-${hi}")
    return f"autopilot rule {rule}"


def strict_yes(answer, value=None) -> bool:
    """v179 (stress test 2026-10-26): the WHOLE answer is a plain yes ("yes", "ok", "4 yes", "Q4 go ahead") or the decision word
    itself ("PASS", "yes PASS"). Anything added ("ok wait for Elle first", "yes but not today", "go ahead? no") is not a yes."""
    import re
    t = str(answer or "").strip().lower()
    t = re.sub(r"^(q?\d+)\s*[.:,)\-]?\s*", "", t)
    t = re.sub(r"[.!]+$", "", t).strip()
    t = re.sub(r"\s+", " ", t)
    if not t or "?" in t:
        return False
    if t in YES_EXACT:
        return True
    v = str(value or "").strip().lower()
    return bool(v) and t in (v, f"yes {v}", f"ok {v}", f"{v} yes", f"approve {v}")


def _approved(answer, a: dict) -> bool:
    """The owner's answer says yes to the recommendation (strict_yes)."""
    return strict_yes(answer, a.get("value"))


def owner_answer(owner_instruction) -> dict | None:
    """v179: an approval counts only when it is Vincent's own: owner_instruction names a numbered question ("Q12") that Vincent
    answered himself on the Autopilot card (answered_by "owner ...", never a bot) with a plain yes."""
    import re
    m = re.search(r"\bq\s?(\d{1,5})\b", str(owner_instruction or ""), re.I)
    if not m:
        return None
    st = _load(STATUS, {"exceptions": {}})
    ex = next((e for e in (st.get("exceptions") or {}).values() if e.get("n") == int(m.group(1))), None)
    if (ex and ex.get("status") in ("answered", "done") and str(ex.get("answered_by") or "").startswith("owner")
            and strict_yes(ex.get("answer"))):
        return ex
    return None


def _slack_public() -> dict:
    """Slack connection and the last messages, without the webhook (the connector may read this)."""
    try:
        s = slack_status()
    except Exception:
        s = {"connected": None}
    ob = _load(OUTBOX, {"messages": []}).get("messages") or []
    return {"connected": s.get("connected"), "waiting": sum(1 for x in ob if not x.get("sent_at")),
            "last": [{k: x.get(k) for k in ("kind", "queued_at", "sent_at", "error")} | {"text": str(x.get("text"))[:200]}
                     for x in ob[-5:]][::-1]}


def _paused(st: dict):
    """The R4 pause, read directly when this process may (dashboard); else from the last run's record (the connector)."""
    try:
        return _load(PAUSE, None) if PAUSE.exists() else None
    except Exception:
        return next(({"reason": a["title"]} for a in st.get("alerts") or [] if a.get("id") == "spend_cap" and "paused" in a.get("title", "")), None)


def verdict_window_h() -> float:
    """judge-1203: hours a code verdict waits for Vincent's overrule (autoloop_policy.json verdict_window_h; missing / 0 = off)."""
    try:
        v = float(_load(POLICY, {}).get("verdict_window_h") or 0)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 else 0.0


def set_verdict_window(hours: float, by: str, words: str) -> dict:
    """judge-1203: set the overrule window (owner only, with his words); 0 turns it off."""
    if not str(by or "").lower().startswith("owner"):
        raise ValueError("only Vincent sets the overrule window")
    if len(str(words or "").strip()) < 3:
        raise ValueError("Vincent's own words are required")
    h = float(hours)
    if not 0 <= h <= 168:
        raise ValueError("the window is 0 to 168 hours")
    raw = _load(POLICY, {})
    raw["verdict_window_h"] = h
    raw["verdict_window_set"] = {"at": _now(), "by": by, "words": str(words)[:300]}
    _save(POLICY, raw)
    return {"verdict_window_h": h}


def _judge_due(a: dict, ex: dict) -> bool:
    """judge-1203: an open verdict question has waited the window with no answer from Vincent."""
    import judge as J
    h = verdict_window_h()
    return bool(h and J.is_verdict(a) and _age_h(ex.get("since")) >= h)


def _judge_hold(a: dict, st: dict, now: str, tests: dict) -> str | None:
    import judge as J
    try:
        J.prune(st, now)
        return J.window(a, st, now, verdict_window_h(), camp=tests.get(a.get("test_id")))
    except Exception as exc:  # noqa: BLE001  a broken window never applies a verdict early: it holds, with the reason
        return f"verdict held: the 24 h window could not be checked ({type(exc).__name__}: {str(exc)[:120]})"


def _judge_applied(a: dict, st: dict, now: str, msg) -> None:
    try:
        import judge as J
        J.applied(a, st, now, str(msg))
    except Exception:  # noqa: BLE001  the verdict is already applied; the stamp is a record only
        pass


def answer(n: int, text: str, by: str = "owner") -> dict:
    """The owner's answer to a numbered question; recorded, and the question closes (the owner acts on the Tests page or tells
    the Chief of Staff; a decision there removes the step and the question stays closed)."""
    st = _load(STATUS, {"exceptions": {}})
    ex = next((e for e in (st.get("exceptions") or {}).values() if e.get("n") == int(n)), None)
    if not ex:
        raise ValueError(f"question {n} not found")
    ex.update(status="answered", answer=str(text or "")[:1000], answered_by=by, answered_at=_now())
    _save(STATUS, st)
    return ex


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="never write anything, even when signed")
    ap.add_argument("--relay", action="store_true", help="bots' questions in, Slack messages out (every 5 minutes)")
    args = ap.parse_args()
    r = relay() if args.relay else run(dry=args.dry or None)
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
