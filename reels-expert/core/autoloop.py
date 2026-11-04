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
MODE_DEFAULT = {"on": False, "daily_spend_usd": 50, "jobs_per_day": 8}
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
          "as the evaluator scores it (Attention + USR; PVR counts from Stage B), one USR repair inside the 12-Reel cap, park a failed "
          "cluster (the next-ranked cluster's Stage A card follows), confirm the declared cluster and the recommended USR approach.",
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
        now = datetime.now(timezone.utc)
        dim = calendar.monthrange(now.year, now.month)[1]
        day = now.day - 1 + (now.hour * 3600 + now.minute * 60) / 86400
        n = float(net or 0)
        expected = round(target * day / dim, 2) if target else None
        m["goal"] = {"label": "Monthly NET goal (goals.json modes.scale.monthly_net)", "target_monthly_net": target,
                     "net_rolling_30d": round(n, 2), "period": "rolling 30 days (Stacked period=month), not calendar month-to-date",
                     "gap_to_target": round(target - n, 2) if target else None,
                     "pct_of_target": round(100 * n / target, 1) if target else None,
                     "note": "NET = Stacked/HoleAI NET (Telegram is reported gross, separately, until its fees are known)."}
    except Exception as exc:
        m["goal"] = {"error": str(exc)[:160]}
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

def mode() -> dict:
    m = dict(MODE_DEFAULT)
    m.update({k: v for k, v in ((_load(POLICY, {}).get("mode")) or {}).items()})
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

def _decide(test_id: str, value: str, rule: str, basis: str, by: str | None = None):
    import reel_schedule as RS
    import state as S
    with S.campaigns_lock():
        camp = S.get_campaign(test_id)
        rows = copy.deepcopy((camp.get("qualification_read") or {}).get("rows") or [])
        payload = RS._read_payload(camp, rows, f"autopilot rule {rule}")
        payload["decision"] = {"value": value, "by": by or f"rule {rule}", "basis": basis[:500]}
        RS.save_read(test_id, payload, expected_campaign=camp)
    return f"{test_id}: decision {value}"


def _operator_card(a: dict) -> str:
    """v182 (R3): a replaced account becomes a work-board task for Elle (COO) to prepare a new one (warm spares needed).
    One card per Test (its request id), so a re-run never makes a second one. Never creates or logs into an account."""
    import work_planning as WP
    import state as S
    tid = a.get("test_id")
    camp = S.get_campaign(tid) or {}
    pid = camp.get("profile_id")
    handle = a.get("account") or pid or tid
    request_id = f"autoloop-replace-{a.get('account') if a.get('code') == 'REPLACE_ACCOUNT_USR' else tid}"[:200]
    rid = "".join(ch if ch.isalnum() or ch in "_.:-" else "-" for ch in request_id)
    links = {"test_id": tid} if tid and str(tid).startswith("camp_") else {}
    patch = {"kind": "account_setup", "owner": "coo",
             "title": f"Replace account {handle}: prepare a new account (Qualification {tid} recorded REPLACE)"[:200],
             "details": (f"{a.get('summary') or 'replace this account'}. Rule {a.get('rule')}, by {a.get('by') or 'autopilot'}. "
                         "Prepare a fresh replacement account (warm spares needed: keep the R3 warm spares ready). "
                         "Keep the old account's history; the autopilot never creates, archives or logs into accounts. "
                         f"Basis: {(a.get('basis') or a.get('why') or '')[:400]}")[:2000],
             "links": links}
    for attempt in range(2):
        try:
            rev = WP.view(include_all=True)["revision"]
            r = WP.apply("create", patch=patch, expected_revision=rev, request_id=rid,
                         reason=f"autopilot {a.get('rule')}: account replaced")
            return f"Elle (COO) task {r['task']['id']}: prepare a replacement account"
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


def _v2(test_id: str, cluster):
    import funnels as F
    import next_test as NT
    import state as S
    if any(t.get("supersedes_test_id") == test_id and not t.get("archived") for t in S.get_campaigns()):
        return f"{test_id}: V2 already exists"
    c = F.create_campaign_version(test_id, {})
    S.upsert_campaign({"id": c["id"], "auto_us_package": NT.us_package_suggestion(cluster), "auto_by": "rule R1"})
    return f"{test_id}: V2 {c['id']} created"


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
    payload = {"name": f"{src.get('name') or test_id} - {kind.replace('_', ' ').upper()}", "profile_id": rt["profile_id"],
               "ofm_stage": stage, "supersedes_test_id": test_id, "strategy_cluster": rt.get("strategy_cluster"),
               "test_design": rt.get("test_design"), "test_timezone": src.get("test_timezone") or "America/New_York",
               "format": src.get("format")}
    c = F.create_campaign({k: v for k, v in payload.items() if v is not None})
    S.upsert_campaign({"id": c["id"], "auto_repair_draft": {k: draft.get(k) for k in ("rvs", "declaration", "job")},
                       "auto_by": "rule R6" if rt.get("source_stage") == "production" else "rule R2",
                       "repair_of_stage": rt.get("source_stage")})
    return f"{test_id}: {kind} {c['id']} created"


def _park(test_id: str, why: str):
    import funnels as F
    import state as S
    camp = F.fail_campaign(test_id, "parked by rule R2: " + why[:250], True)
    camp = S.get_campaign(test_id)
    if camp and camp.get("failed"):
        S.upsert_campaign({"id": test_id, "failed": {**camp["failed"], "by": "rule R2"}, "parked": True})
    return f"{test_id}: cluster parked (the next cluster's Stage A card follows from the hourly test cards)"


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
    top = AT._top_cluster(pid, tests, live)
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
    return f"{pid}: next cluster {top['cluster_id']} started as Stage A {made['test']}"


def _production(test_id: str):
    import business_state as BS
    import funnels as F
    c = F.start_production_from_a(test_id)
    if not c or not c.get("id"):   # v185: never a silent "Production None started"
        raise ValueError(f"no Production record was created from {test_id} (start_production_from_a returned nothing)")
    BS.bind_campaign(c)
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
    if code == "POST_MORE_OR_REVIEW_ACCOUNT" and stage == "account_qualification":
        fail = _plan_48h_fail(base, group)
        if fail:
            return fail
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
    return a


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
        return {**base, "kind": "v2", "rule": "R1", "summary": "record V2 and open the V2 Test with the best US package"}
    if code == "REPLACE_ACCOUNT":
        if stage == "account_qualification":
            return {**base, "kind": "decide", "rule": "R1", "value": "REPLACE", "summary": "record REPLACE; operator prepares a new account"}
        return {**base, "kind": "operator", "rule": "R3", "summary": "replace this account: operator prepares a new one"}
    if code == "REPLACE_ACCOUNT_USR":
        return {**base, "id": f"{group.get('account')}:REPLACE_ACCOUNT_USR", "kind": "operator", "rule": "R3",
                "summary": "two clusters missed USR on this account: operator prepares a replacement"}
    if code == "A_PASS_PENDING_PVR":
        return {**base, "kind": "decide", "rule": "R2", "value": "A_PASS_PENDING_PVR", "summary": "record A_PASS_PENDING_PVR"}
    if code == "USR_REPAIR":   # v221: PVR_REPAIR is retired (no PVR repairs)
        kind = "usr_repair"
        return {**base, "kind": "repair", "rule": "R2", "repair": kind, "draft": prop.get("draft"), "summary": f"open the {kind.replace('_', ' ')} Test"}
    if code in ("PARK_AND_NEXT_CLUSTER", "NEXT_CLUSTER"):
        nxt = ((prop.get("next_clusters") or [{}])[0] or {}).get("cluster_id")
        return {**base, "kind": "park", "rule": "R2", "summary": f"park this cluster; next: {nxt or 'top-ranked'}"}
    if code == "CHOOSE_CLUSTER":
        return {**base, "kind": "confirm_cluster", "rule": "R2", "summary": "confirm the declared cluster (brand fit High)"}
    if code == "CHOOSE_USR_APPROACH":
        return {**base, "kind": "confirm_usr", "rule": "R2", "summary": "confirm the recommended USR approach"}
    return None


def execute(a: dict) -> str:
    k = a["kind"]
    if k == "decide":
        out = _decide(a["test_id"], a["value"], a["rule"], a.get("basis") or f"autopilot rule {a['rule']}: {a.get('why') or a.get('title')}",
                      by=a.get("by"))
        if a["value"] == "REPLACE":
            out += "; " + _operator_card(a)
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
    if k == "operator":
        return _operator_card(a)
    if k == "next_cluster":
        return _next_cluster(a["test_id"], a.get("account"))
    raise ValueError("unknown action " + k)


# ---------------- watchdog ----------------

def _short_of_reels(test_id: str) -> bool:
    """FINISH_SAMPLE covers both 'make the Reels' and 'wait for the read'; only a Test with fewer posted Reels than its
    design is waiting for production (owner 2026-10-25: camp_0011 had all its Reels live and was only waiting 72 h)."""
    try:  # owner 2026-10-25: the same count next steps uses (published + scheduled RVs against the design)
        import next_test as NT
        import state as S
        return not NT.sample_coverage(S.get_campaign(test_id) or {})["covered"]
    except Exception:
        return True

def watchdog(guide: dict, rules: dict) -> list[dict]:
    r8 = rules["R8"]
    alerts = []
    waiting = sorted({g["test_id"] for g in guide.get("tests") or [] for s in g.get("steps") or [] if s.get("code") == "FINISH_SAMPLE"
                      and not str(g.get("test_id")).startswith("plan:") and _short_of_reels(g["test_id"])})
    reads = sorted({g["test_id"] for g in guide.get("tests") or [] for s in g.get("steps") or [] if s.get("code") == "ENTER_READINGS"})
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True)
        last = db.execute("select max(created_at) from jobs").fetchone()[0] or 0
        recent = [r[0] for r in db.execute("select state from jobs where archived_at is null or archived_at>0 order by created_at desc limit ?",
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
        bot_tasks, alert_items = [], []
        groups = list(guide.get("tests") or [])
        for ps in guide.get("portfolio") or []:
            if ps.get("code") == "START_NEXT_CLUSTER" and ps.get("test_id"):
                groups.append({"test_id": ps["test_id"], "stage": "production", "account": None, "steps": [ps]})
        for ps in guide.get("production") or []:  # Production Health reviews (no test_id of their own: the pair's key)
            tid = (((ps.get("proposal") or {}).get("draft") or {}).get("repair_test") or {}).get("supersedes_test_id") or ps.get("group")
            groups.append({"test_id": tid, "stage": "production", "account": None, "steps": [ps]})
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
                if a["kind"] == "bot":
                    bot_tasks.append({k: a.get(k) for k in ("id", "test_id", "code", "bot", "summary", "why")})
                    continue
                if a.get("fail_48h") and (not away or not rules.get(a["rule"], {}).get("on", True)):
                    # v182: Approval mode (or R1 off): the owner's question, exactly as before (post more or replace)
                    a = {k: v for k, v in a.items() if k not in ("by", "basis", "value", "summary", "autopilot_only", "fail_48h")}
                    a.update(kind="exception", rule="R8")
                elif a.get("autopilot_only") and away and not rules.get(a["rule"], {}).get("on", True):
                    a = {**a, "kind": "exception"}   # the owner switched this Autopilot-mode rule off
                elif a.get("owner_call") and not away:
                    ex = st["exceptions"].get(a["id"])
                    if (ex and ex.get("status") == "answered" and str(ex.get("answered_by") or "").startswith("owner")
                            and _approved(ex.get("answer"), a)):   # v179: Vincent's own answer only, never a relayed one
                        a = {**a, "by": f"owner (answer to Q{ex['n']})",
                             "basis": f"owner answered Q{ex['n']}: {str(ex.get('answer'))[:200]}"}
                        # falls through to execute below as the owner's own call
                    else:
                        a = {**a, "kind": "exception", "recommend": a.get("summary"),
                             "title": f"{a.get('title') or a['code']}: recommended, {a.get('summary')}"}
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
                    continue
                if a["id"] in st["done"]:
                    continue
                if not live:
                    would.append({k: a.get(k) for k in ("id", "rule", "test_id", "account", "code", "summary", "why")})
                    continue
                try:
                    msg = execute(a)   # failures are caught below and become a question
                    st["done"][a["id"]] = now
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
                    ex = st["exceptions"].get(a["id"])
                    if not ex or ex.get("status") == "resolved":
                        n = max([e.get("n", 0) for e in st["exceptions"].values()] + [0]) + 1
                        st["exceptions"][a["id"]] = {"n": n, "id": a["id"], "test_id": a["test_id"], "account": a.get("account"),
                                                     "code": a["code"], "question": f"The autopilot could not {a.get('summary')}: {err}",
                                                     "why": a.get("why"), "status": "open", "since": now}
                        new_lines.append(f"Q{n}: could not {a.get('summary')} ({a['test_id']}): {err[:120]}")
                        new_qs.append(st["exceptions"][a["id"]])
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
            try:  # owner 2026-10-25: NET traced to account / Test / Reel (core/net_attribution.py), hourly
                import net_attribution as NA
                st["attribution"] = {"at": now, "coverage": NA.run()["coverage"]}
            except Exception as exc:
                st["attribution"] = {"at": now, "error": str(exc)[:200]}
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
    import net_attribution as NA
    return NA.summary()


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
