"""Push (R-PUSH): a Push button on the Morning Report wakes the owner of anything behind, now. PC Claude 2026-11-08, tag push-1108.

Vincent 2026-11-08 ~15:35 ICT: "lets add a push button to the morning report that wakes agent up to solves anything that is behind
lets brainstomr and what sort of push do we need and design a button into this lets take a look at our business systesm and all
scenario that need pushing to move the business forwad", then "yeah add those"; ~15:40 ICT: "Me and Elle , Elle only get a push to
works that related to her agents while i can push eveyrone".

What is behind (items()) comes from live reads only, no model call:
  state/system_tracker.json         red / yellow checks + causes (a symptom pushes its cause)          core/system_tracker.py
  state/system_tracker_config.json  actions.owner_bots: check owner -> bot (+ core/tracker_actions DEFAULTS)
  core/morning_report.cached()      the viewed person's behind KPIs, bottleneck stages and their open Decisions, source alert
  state/carousel_clusters.json      carousel clusters confirmed or not
  state/wake_items.json             Story image jobs open > 24 h; each bot's wakes today vs cap and push allowance
  core/day_planner.machine_check()  the Machine check tiles (Production Reels, Analyst source queue, Pixel read, Factory jobs 24 h)
  core/tests_report (cached build)  overdue Test reads ("read due ... (passed; N posted Reels not read yet)")
  state/carousel_sourcing.json      market carousels queued for the Analyst's score
  systemctl --failed 'reels-*'      failed services (retry push for the allow-list, else the Coder)

Five kinds of push:
  bot         one-off wake to the owner bot (state/wake_oneoff.json -> wake_events.det_oneoff), key push-<item>-<yyyymmdd>-<n>
  coordinate  the same one-off to the COS when several bots are involved (Production: the COS re-plans, the Producer makes)
  human       Elle via Rosie (a one-off to Rosie) / Vincent: a top item on his own Daily Planner (day_planner.add_item)
  retry       systemctl start of a failed allow-listed unit (push_config.json retry_units; never one that posts or spends)
  decision    the blocker is an open Decision: the button opens that card on HoleBot (nothing is sent)

Guardrails: one push per item per 4 h; wakes use the bots' normal caps, plus a reserved push allowance of 2 push wakes per bot per
day once a cap is used (core/wake_dispatch.py PUSH_ALLOWANCE, Vincent approved 2026-11-08); a push adds no budget (paid steps go
through Review / cap cards as always); holds win (Elle's IG17-21 setup hold, Stories hold); Vincent pushes everything, Elle only
items owned by her agents (push_config.json elle_agents). Record: state/pushes.json. Status: Pushed -> Sent -> Working (ack) ->
Fixed (every check behind the item turned green) / Still red (24 h, or the bot said done and it is still red).
CLI: python -m core.push items [--person Vincent|Elle] [--viewer ...] | view | refresh | push KEY --viewer Vincent [--dry]
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("PUSH_STATE_DIR") or ROOT / "state")     # tests: point at a temp copy
STORE = STATE / "pushes.json"
LOCK = STATE / ".pushes.lock"
CONFIG = STATE / "push_config.json"
ONEOFF = STATE / "wake_oneoff.json"
ONEOFF_LOCK = STATE / ".wake_oneoff.lock"        # the same lock core/sensors_watch.py and the other one-off writers take
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
RULE = "R-PUSH"
TAG = "push-1108"
WORDS = ('Vincent 2026-11-08 ~15:35 ICT: "lets add a push button to the morning report that wakes agent up to solves anything that '
         'is behind ... all scenario that need pushing to move the business forwad", "yeah add those"; ~15:40 ICT: "Me and Elle , Elle '
         'only get a push to works that related to her agents while i can push eveyrone"')
PEOPLE = ("Vincent", "Elle")
BOT = "https://bot.holeacquisition.com/"
LABEL = {"producer": "Producer", "publisher": "Publisher", "analyst": "Analyst", "strategist": "Strategist", "story_maker": "Story Maker",
         "rosie": "Rosie", "chief": "COS", "carousel_maker": "Carousel Maker", "image_producer": "Image Producer", "growth": "Growth",
         "coder": "Coder"}
OWNER_BOTS = {"Publisher": "publisher", "Analyst": "analyst", "Producer": "producer", "Strategist": "strategist", "Rosie": "rosie",
              "COS": "chief", "Chief of Staff": "chief", "Story Maker": "story_maker", "Carousel Maker": "carousel_maker",
              "Coder": "coder", "Growth": "growth", "Image Producer": "image_producer",
              "Labeller": "labeller", "Market bot": "market"}   # org-1203: the business map's new station owners
CAP_DEFAULT = {"producer": 8, "publisher": 8, "analyst": 6, "strategist": 6, "story_maker": 3, "rosie": 6, "chief": 6,
               "carousel_maker": 6, "image_producer": 4, "growth": 3, "coder": 4}
STAGE_ORDER = ["S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S1"]   # upstream first (core/morning_report.ORDER)
BEHIND = ("red", "yellow")
NO_SPEND = "This push adds no budget: paid steps only inside the caps / Review."
DEFAULT_CFG = {
    "v": 1,
    "about": ("Push (R-PUSH, core/push.py). Vincent edits elle_agents (the bots whose items Elle may push) and retry_units (failed "
              "services a push may re-run; never one that posts, publishes, spends or wakes). Push allowance: 2 push wakes per bot per "
              "day after its normal cap (core/wake_dispatch.py PUSH_ALLOWANCE; caps in wake_config.json unchanged)."),
    "dedupe_h": 4,
    "expire_h": 24,
    "push_allowance_per_bot_day": 2,
    "elle_agents": ["rosie", "image_producer", "growth"],
    "elle_agents_source": ("Vincent 2026-11-08 ~15:40 ICT: \"Elle only get a push to works that related to her agents\". HoleBot "
                           "stores no owner per agent (agents DB projection_agents: no owner / assignee field), so the list is the "
                           "playbook README 'Who does what' rows whose 'Hands to' names Elle: Rosie (Elle, COS), Image Producer "
                           "(Elle (Review)), Growth (Elle via Rosie). Items owned by Elle herself go to Rosie."),
    "retry_units": ["reels-system-tracker", "reels-system-map", "reels-morning-report", "reels-day-refresh", "reels-plan-rows",
                    "reels-plan-times", "reels-stacked-month", "reels-stacked-net", "reels-zernio-reads", "reels-read-sync",
                    "reels-story-taps", "reels-source-supply", "reels-health-check", "reels-ops-watch", "reels-dash-history",
                    "reels-week", "reels-goals-board", "reels-capacity", "reels-rules", "reels-how", "reels-reel-labels",
                    "reels-failure-log", "reels-sensors-watch"],
    "never_units_re": r"post|publish|upscale|wake|autoloop|grok|mcp-jobs|fetch|stacked-link|adspower|bank|prepub|stitch|spend|pay|higgs|wavespeed",
    "claude_usage": {"file": "claude_plan_usage.json", "pct_key": "pct", "warn_pct": 80,
                     "note": "No server-side Claude plan number on hole.fm yet: the sheet skips this check until this file exists."},
}
_MEMO: dict = {}
_MLOCK = threading.Lock()


# ------------------------------------------------------------------ helpers
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _hm(v) -> str:
    d = _ts(v)
    return d.astimezone(ICT).strftime("%H:%M") if d else ""


def _day(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


def _load(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _Lock:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.fh = open(self.path, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def _cut(s, n: int) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rstrip(" ,;:·-") + "…"


def config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    d = _load(CONFIG, {}) or {}
    for k, v in d.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def _store() -> dict:
    d = _load(STORE, None)
    if not isinstance(d, dict) or not isinstance(d.get("pushes"), list):
        d = {"v": 1, "rule": RULE, "pushes": []}
    return d


# ------------------------------------------------------------------ live reads (tests replace these)
def _mr(person: str) -> dict:
    """The viewed person's Morning Report (core/morning_report.cached, 60 s). {} when it cannot be built."""
    try:
        import morning_report as MR
        return MR.cached(person) or {}
    except Exception:  # noqa: BLE001  the tracker items still show
        return {}


def _failed_units() -> list[str]:
    try:
        r = subprocess.run(["systemctl", "list-units", "--failed", "--plain", "--no-legend", "reels-*"], capture_output=True,
                           text=True, timeout=10)
        return sorted({ln.split()[0].removesuffix(".service") for ln in r.stdout.splitlines()
                       if ln.strip() and ln.split()[0].endswith(".service")})
    except (OSError, subprocess.SubprocessError):
        return []


def _unit_state(unit: str) -> dict:
    try:
        r = subprocess.run(["systemctl", "show", unit + ".service", "-p", "ActiveState", "-p", "Result",
                            "-p", "ExecMainExitTimestamp"], capture_output=True, text=True, timeout=10)
        return dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)
    except (OSError, subprocess.SubprocessError):
        return {}


def _systemctl_start(unit: str) -> tuple[bool, str]:
    try:
        subprocess.run(["systemctl", "reset-failed", unit + ".service"], capture_output=True, text=True, timeout=15)
        r = subprocess.run(["systemctl", "start", "--no-block", unit + ".service"], capture_output=True, text=True, timeout=15)
        return r.returncode == 0, _cut(r.stderr or "started", 160)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, type(exc).__name__


def _machine() -> dict:
    """The Daily Planner's Machine check (core/day_planner.machine_check: Production Reels this week, Analyst source queue, Pixel
    phone read, Factory jobs 24 h), the same four tiles the Morning Report shows. {} when it cannot be read."""
    try:
        import day_planner as DP
        return DP.machine_check() or {}
    except Exception:  # noqa: BLE001
        return {}


def _tests_report() -> dict:
    """The Morning Report's Tests section (core/tests_report, built by reels-dash from the shared operating state). The route passes
    its builder (ctx tests_fn); without it the last cached build is used; {} when there is none yet."""
    try:
        import tests_report as TR
        hit = TR._MEMO.get("r")
        return hit[1] if hit else {}
    except Exception:  # noqa: BLE001
        return {}


def _planner_add(person: str, title: str, done_means: str, link: str, note: str) -> dict:
    import day_planner as DP
    return DP.add_item(person, _now().astimezone(ICT).date(), title, minutes=10, done_means=done_means, link=link, rank="top",
                       note=note, by=f"core/push {RULE}")


# ------------------------------------------------------------------ context
def _ctx(person: str, viewer: str | None, now: datetime, tests_fn=None) -> dict:
    tr = _load(STATE / "system_tracker.json", {}) or {}
    try:
        tests = (tests_fn() if tests_fn else _tests_report()) or {}
    except Exception:  # noqa: BLE001  the other items still show
        tests = {}
    mc = {t.get("id"): t for t in ((_machine() or {}).get("tiles") or []) if isinstance(t, dict)}
    csq = (_load(STATE / "carousel_sourcing.json", {}) or {}).get("items")
    cq = [x for x in (csq.values() if isinstance(csq, dict) else csq or []) if isinstance(x, dict) and x.get("status") == "queued"]
    causes = tr.get("causes") or {}
    rep = _mr(person) or {}
    kpis = {}
    for k in (rep.get("all_kpis") or []) + (rep.get("kpis") or []):
        if isinstance(k, dict) and k.get("key"):
            kpis[k["key"]] = k
    holds = {}
    qual_pids = [str(a.get("id")) for a in (rep.get("setup") or []) if isinstance(a, dict) and a.get("id")]
    for pid, h in ((_load(STATE / "setup_holds.json", {}) or {}).get("accounts") or {}).items():
        if isinstance(h, dict) and not h.get("lifted_at"):
            holds[pid] = h.get("text") or "setup hold"
    for pid, h in ((_load(STATE / "qual_flow.json", {}) or {}).get("holds") or {}).items():
        if isinstance(h, dict) and h.get("on"):
            holds.setdefault(pid, "setup hold")
    tcfg = _load(STATE / "system_tracker_config.json", {}) or {}
    owner_bots = {**OWNER_BOTS, **(((tcfg.get("actions") or {}).get("owner_bots")) or {})}
    cc = (_load(STATE / "carousel_clusters.json", {}) or {}).get("clusters") or {}
    ccv = list(cc.values()) if isinstance(cc, dict) else list(cc)
    wake = _load(STATE / "wake_items.json", {}) or {}
    wcfg = _load(STATE / "wake_config.json", {}) or {}
    return {"now": now, "person": person, "viewer": viewer, "boxes": tr.get("boxes") or {}, "tr_at": tr.get("generated_at"),
            "symptom_of": causes.get("symptom_of") or {}, "cause_rank": {c.get("check"): c.get("rank") for c in
                                                                        (causes.get("top") or []) + (causes.get("more") or [])},
            "rep": rep, "kpis": kpis, "src": rep.get("source_alert") or {}, "holds": holds,
            "stories_hold": _load(STATE / "stories_hold.json", {}) or {}, "owner_bots": owner_bots,
            "cc_total": len(ccv), "cc_confirmed": sum(1 for c in ccv if isinstance(c, dict) and c.get("status") in
                                                      ("confirmed", "auto_confirmed", "elle_edited")),
            "wake": wake, "caps": {**CAP_DEFAULT, **(wcfg.get("caps") or {})}, "kill": bool(wcfg.get("kill")),
            "cfg": config(), "failed": _failed_units(), "mc": mc, "tests": tests, "carousel_q": cq,
            "qual_free": [x for x in qual_pids if x not in holds]}


def _tr(c: dict, cid: str) -> tuple[str, str]:
    b = c["boxes"].get(cid) or {}
    return str(b.get("status") or "grey"), str(b.get("face") or "")


def _kp(c: dict, key: str) -> tuple[str, str]:
    k = c["kpis"].get(key) or {}
    if not k:
        return "grey", ""
    lab = str(k.get("label") or key).split(" (")[0]
    return str(k.get("status") or "grey"), f"{lab}: {k.get('value_label')}"


def _sig_state(c: dict, sig: list) -> tuple[str, str]:
    src, sid = sig[0], sig[1]
    if src == "tracker":
        return _tr(c, sid)
    if src == "kpi":
        return _kp(c, sid)
    if src == "src":
        s = c["src"]
        if not s or s.get("measured") is False:
            return "grey", ""
        return ("red" if s.get("short") else "green"), str(s.get("headline") or "")
    if src == "unit":
        return ("red" if sid in c["failed"] else "green"), f"{sid} failed"
    if src == "acct":                                # an account row on Elle's report
        for x in ((c["rep"].get("accounts") or {}).get("accounts") or []):
            if isinstance(x, dict) and x.get("id") == sid:
                return (x.get("color") if x.get("color") in ("red", "yellow", "green") else "grey"), ""
        return "grey", ""
    if src == "test":                                # an ongoing Test row: failing = red; off the list or not failing = green
        if not c["tests"]:
            return "grey", ""
        for t in c["tests"].get("ongoing") or []:
            if isinstance(t, dict) and t.get("id") == sid:
                return ("red" if t.get("verdict") == "failing" else "green"), ""
        return "green", ""
    if src == "mc":                                  # a Machine check tile: bad = red, ok = green, stale = not measured
        t = c["mc"].get(sid) or {}
        st = {"bad": "red", "ok": "green"}.get(t.get("state"), "grey")
        return st, (f"{t.get('label')}: {t.get('value')}" + (f" ({t.get('sub')})" if t.get("sub") else "")) if t else ""
    if src == "mcjobs":                              # Factory jobs tile split: blocked (Producer) / failed (Coder)
        n = _jobs(c).get(sid)
        if n is None:
            return "grey", ""
        return ("red" if n else "green"), f"{n} factory job{'s' if n != 1 else ''} {sid} in 24 h"
    if src == "reads_late":
        late = _late_reads(c)
        if late is None:
            return "grey", ""
        return ("red" if late else "green"), (late[0]["line"] + (f" (+{len(late) - 1} more)" if len(late) > 1 else "")) if late else ""
    if src == "carousel_q":
        q = c["carousel_q"]
        old = [x for x in q if (c["now"] - (_ts(x.get("sent_at")) or c["now"])).total_seconds() > 12 * 3600]
        return ("red" if old else "yellow" if q else "green"), (f"{len(q)} market carousel{'s' if len(q) != 1 else ''} wait for the "
                                                                f"Analyst's score" + (f", {len(old)} over 12 h" if old else "")) if q else ""
    if src == "imgjobs":
        n = _image_jobs_open(c)
        return ("red" if n else "green"), f"{n} Story image job(s) open over 24 h"
    if src == "carousel_cc":
        return ("red" if c["cc_total"] and not c["cc_confirmed"] else "green"), \
            f"{c['cc_confirmed']} of {c['cc_total']} carousel clusters confirmed"
    return "grey", ""


def _jobs(c: dict) -> dict:
    t = c["mc"].get("jobs") or {}
    if t.get("state") not in ("bad", "ok"):
        return {}
    m = re.search(r"(\d+)\s*blocked\D+(\d+)\s*failed", str(t.get("sub") or ""))
    return {"blocked": int(m.group(1)), "failed": int(m.group(2))} if m else {}


def _late_reads(c: dict) -> list | None:
    """Ongoing Tests whose read is past due (the Tests section's own words, e.g. "read due Thu Nov 5 06:16 (passed; 2 posted Reels
    not read yet)"). None = the Tests section is not built yet (not measured)."""
    if not c["tests"]:
        return None
    out = []
    for t in c["tests"].get("ongoing") or []:
        w = str(t.get("window") or "")
        m = re.search(r"read due ([^(·]+)\(passed([^)]*)\)", w)
        if m:
            parts = str(t.get("label") or "").split(" · ")
            code = parts[1].split()[0] if len(parts) > 1 and parts[1].split() else ""
            what = " ".join(x for x in (code, str(t.get("stage_label") or ""), "read") if x)
            gap = m.group(2).strip(" ;")
            out.append({"id": t.get("id"), "what": f"{what}, {t.get('account') or parts[0]}",
                         "line": _cut(f"{what}, {t.get('account') or parts[0]}: due {m.group(1).strip()}" + (f" ({gap})" if gap else " (passed)"), 140)})
    return out


def _image_jobs_open(c: dict) -> int:
    cut = c["now"] - timedelta(hours=24)
    n = 0
    for it in ((c["wake"].get("items") or {}).values()):
        if (isinstance(it, dict) and it.get("event") == "image_job_waiting" and it.get("state") in ("ready", "queued", "woken", "acked")
                and (_ts(it.get("created_at")) or c["now"]) < cut):
            n += 1
    return n


# ------------------------------------------------------------------ scenarios (item -> owner -> push kind)
def _num_handles(c: dict) -> tuple[int, str]:
    rows = [r for r in (c["src"].get("rows") or []) if isinstance(r, dict)]
    for r in rows:
        if r.get("handles_needed"):
            return int(r["handles_needed"]), str(r.get("cluster") or "")
    m = re.search(r"(C\w+)\s+[\d.]+\s*wk\s*\(need ~(\d+) handles\)", _tr(c, "handles")[1])
    return (int(m.group(2)), m.group(1)) if m else (5, "")


def _held_tags(c: dict) -> str:
    tags = sorted(int(p.split("_")[1]) for p in c["holds"] if re.fullmatch(r"ig_\d+", p))
    if not tags:
        return ""
    return f"IG{tags[0]}-IG{tags[-1]}" if len(tags) > 1 and tags[-1] - tags[0] == len(tags) - 1 else ",".join(f"IG{t}" for t in tags)


def _scenarios(c: dict) -> list[dict]:
    """The approved scenario list (Vincent 2026-11-08 "yeah add those"). Each: key, title, stage, kind, bot / person, signals
    ([source, id, yellow counts]), anchors (report hooks; the first one on the card gets the button), ask (<= ~120 chars, what the
    push asks for; ask_elle when Elle pushes)."""
    n, cl = _num_handles(c)
    held = _held_tags(c)
    ro = f" ({held}: Elle's hold, read-only)" if held else ""
    ec = c["cc_total"] and not c["cc_confirmed"]
    jobs_alert = "job" in _tr(c, "autopilot_alerts")[1].lower()
    q = c["mc"].get("queue") or {}
    pend = int((re.match(r"\d+", str(q.get("value") or "")) or [0])[0] or 0) if q else 0
    short_cl = next((str(r.get("cluster")) for r in (c["src"].get("rows") or []) if isinstance(r, dict) and r.get("level") == "short"), "")
    jb = _jobs(c)
    late = _late_reads(c) or []
    cq = len(c["carousel_q"])
    elle = c["person"] == "Elle"
    S = [
        # Only Vincent or Elle add creators (R-ADD-SOURCES; Vincent Nov 7 "I will source for u"): no bot can find them, so this goes to a person.
        {"key": "src-handles", "title": "Source Reels short: new creators", "short": "New creators", "stage": "S2", "kind": "human",
         **({"bot": "rosie", "ask": f"remind Elle to add ~{n} new {cl + ' ' if cl else ''}creators on Sourcing",
             "ask_elle": f"remind me to add ~{n} new {cl + ' ' if cl else ''}creators on Sourcing"} if elle else
            {"person": "Vincent", "bot": None, "only_for": "Vincent", "ask": f"add ~{n} new {cl + ' ' if cl else ''}creators on Sourcing (only you or Elle add them)"}),
         "signals": [["src", "short", 1], ["tracker", "handles", 1], ["tracker", "source_supply", 1], ["kpi", "handles", 1],
                     ["kpi", "supply", 1], ["kpi", "new_creators", 1]],
         "anchors": ["source_supply", "kpi:handles", "kpi:supply", "kpi:new_creators", "check:handles"]},
        {"key": "src-judge", "title": "Analyst source queue backed up", "short": "Source queue", "stage": "S2", "kind": "bot", "bot": "analyst",
         "signals": [["mc", "queue", 1], ["tracker", "source_judging", 1]],
         "anchors": ["machine:queue", "source_supply", "check:source_judging"],
         "ask": (f"judge the oldest {min(25, pend)} of the {pend} waiting sources now" if pend else "clear the source judge queue now")
                + (f", {short_cl} first while {short_cl} is short" if short_cl else ", short Production clusters first")
                + "; say how many passed"},
        {"key": "production", "title": "Production Reels behind plan", "short": "Production plan", "stage": "S5", "kind": "coordinate",
         "bot": "chief",
         "signals": [["mc", "production", 1], ["kpi", "prod_posted", 1], ["tracker", "weekly_volume", 1], ["tracker", "production_posts", 1]],
         "anchors": ["machine:production", "kpi:prod_posted", "check:weekly_volume"] + (["goal:week"] if elle else []),
         "ask": "re-plan this half-week (PLAN_ROW production) and get the Producer on the open batch now; say what blocks it"},
        {"key": "jobs-blocked", "title": "Factory jobs blocked", "short": "Blocked jobs", "stage": "S5", "kind": "bot", "bot": "producer",
         "signals": [["mcjobs", "blocked", 0]],
         "anchors": ["machine:jobs", "check:gen_tools"],
         "ask": f"unblock or retry the {jb.get('blocked') or ''} blocked factory jobs now (paid steps via Review); say why each was blocked".replace("the  ", "the ")},
        {"key": "jobs-failed", "title": "Factory jobs failing", "short": "Failed jobs", "stage": "S5", "kind": "bot", "bot": "coder",
         "signals": [["mcjobs", "failed", 0], ["tracker", "gen_tools", 1]] + ([["tracker", "autopilot_alerts", 0]] if jobs_alert else []),
         "anchors": ["machine:jobs", "check:gen_tools", "check:autopilot_alerts"],
         "ask": f"find why the {jb.get('failed') or ''} factory jobs failed and fix the cause (tool failures only); the Producer re-queues, you never re-run a paid render; say what broke".replace("the  ", "the ")},
        {"key": "held-reels", "title": "Reels held before posting", "stage": "S6", "kind": "bot", "bot": "producer",
         "signals": [["kpi", "held", 1]],
         "anchors": ["kpi:held"],
         "ask": "clear the held Reels: fix or redo each by the reason on its card; say what is left"},
        {"key": "read-due", "title": "Test read overdue", "short": "Overdue read", "stage": "S7", "kind": "bot", "bot": "analyst",
         "signals": [["reads_late", "ongoing", 0]],
         "anchors": ["stage:S9"] + [f"test:{x['id']}" for x in late if x.get("id")],
         "ask": (f"do the overdue read now ({late[0]['what']}{' +' + str(len(late) - 1) + ' more' if len(late) > 1 else ''}); "
                 "if the Pixel blocks it, say exactly what you need") if late else "do the overdue reads now"},
        {"key": "carousel-scores", "title": "Carousel scores waiting", "short": "Carousel scores", "stage": "S6", "kind": "bot",
         "bot": "analyst", "signals": [["carousel_q", "queued", 1]],
         "anchors": ["check:carousels"],
         "ask": f"score the {cq} queued market carousel{'s' if cq != 1 else ''} now (one SCORE line each, R-CAROUSEL-SOURCING)"},
        {"key": "reads", "title": "Reads overdue", "stage": "S7", "kind": "bot", "bot": "analyst",
         "signals": [["tracker", "readings_missing", 0]],
         "anchors": ["check:readings_missing"],
         "ask": "do the overdue reads now; if the Pixel blocks one, say exactly what you need"},
        {"key": "test-decision", "title": "Stage A decision due", "stage": "S8", "kind": "bot", "bot": "strategist",
         "signals": [["kpi", "tests", 1]],
         "anchors": ["kpi:tests"],
         "ask": "record the overdue Stage A decision per your rules, or log it to Decisions with a default"},
        {"key": "accounts", "title": "Accounts and qualification stuck", "stage": "S3", "kind": "human", "bot": "rosie",
         "signals": [["tracker", "lad_3", 0], ["tracker", "spare_accounts", 0], ["kpi", "setup", 1], ["kpi", "spares", 1]],
         "anchors": ["setup", "kpi:setup", "kpi:spares", "check:lad_3", "check:spare_accounts"] + (["goal:month"] if elle else []) + [f"qual:{x}" for x in c["qual_free"]],
         "ask": f"remind Elle of her next setup step and do yours on accounts not on hold{ro}",
         "ask_elle": f"do your setup steps now on accounts not on hold{ro}; plan the next spare with me"},
        {"key": "stories", "title": "Story runway short", "stage": "S6", "kind": "bot", "bot": "story_maker",
         "signals": [["tracker", "stories", 1]], "hold": "stories",
         "anchors": ["check:stories"],
         "ask": "fill the Story runway: new library items -> Image Producer jobs; Elle approves them in Review"},
        {"key": "image-jobs", "title": "Story image jobs waiting", "stage": "S6", "kind": "bot", "bot": "image_producer",
         "signals": [["imgjobs", "open", 0]], "hold": "stories",
         "anchors": ["check:stories"],
         "ask": "work the open Story image jobs now (Higgsfield first, WaveSpeed fallback); say what blocks any"},
        ({"key": "carousels", "title": "Carousel clusters not confirmed", "stage": "S6", "kind": "human", "bot": "rosie",
          "signals": [["carousel_cc", "cc", 0], ["tracker", "carousels", 1]],
          "anchors": ["check:carousels"],
          "ask": f"ask Elle to confirm the carousel clusters ({c['cc_total']} proposed, none confirmed) so carousels can start",
          "ask_elle": f"send me the {c['cc_total']} proposed carousel clusters to confirm now, in one message"}
         if ec else
         {"key": "carousels", "title": "Carousels behind", "stage": "S6", "kind": "bot", "bot": "carousel_maker",
          "signals": [["tracker", "carousels", 1]],
          "anchors": ["check:carousels"],
          "ask": "make this week's carousels for the confirmed clusters now; Elle approves them in Review"}),
        # Vincent 2026-11-08: "the growth bot isnt responisble for views thats the strategist". The Strategist decides what the team makes next; the Analyst only measures.
        {"key": "views-reel", "title": "Views, US share or profile visits behind", "short": "Views", "stage": "S9", "kind": "bot", "bot": "strategist",
         "signals": [["tracker", "views", 1], ["kpi", "views_per_reel", 1], ["kpi", "us_share", 1], ["kpi", "profile_visits", 1]],
         "anchors": ["kpi:views_per_reel", "kpi:us_share", "kpi:profile_visits", "check:views"],
         "ask": "say which clusters and sources to push or drop next to fix it, the number it moves and by when; log a Decision if Vincent must choose"},
        # README "Month goal, OKRs, the week": the COS. NET has no single maker, so the COS names the first red stage upstream and its one owner.
        {"key": "net", "title": "NET behind plan", "short": "NET", "stage": "S10", "kind": "coordinate", "bot": "chief",
         "signals": [["tracker", "net_plan", 1], ["kpi", "net_week", 1], ["kpi", "net_month", 1]],
         "anchors": ["kpi:net_week", "kpi:net_month", "check:net_plan"] + ([] if elle else ["goal:month", "goal:week", "goal:profit"]),
         "ask": "NET is behind: name the first red stage upstream, the one bot fixing it and by when; card Vincent only if he must decide"},
        # README: Growth = the link path only. No button while it is stopped (push_config stopped_bots).
        {"key": "funnel", "title": "Funnel behind (subscribers, buyers)", "short": "Funnel", "stage": None, "kind": "bot", "bot": "growth",
         "signals": [["tracker", "subscribers", 1], ["tracker", "instagram_buyers", 1], ["kpi", "ig_buyers", 1]],
         "anchors": ["kpi:ig_buyers", "check:subscribers", "check:instagram_buyers"],
         "ask": "send ONE fix proposal for the weakest funnel step: the number it moves and by when"},
        {"key": "pixel", "title": "Pixel reads stale", "short": "Pixel", "stage": "S7", "kind": "human", "bot": "rosie",
         "signals": [["mc", "pixel", 0], ["tracker", "pixel_reads", 0], ["tracker", "pixel_fallback", 1]],
         "anchors": ["machine:pixel", "check:pixel_reads"],
         "ask": "ask Elle to reconnect the Pixel (Wireless debugging) or send screenshots; never switch the Pixel routine on",
         "ask_elle": "help me reconnect the Pixel now (Wireless debugging) or list the screenshots you need; routine stays off"},
        {"key": "wait-elle", "title": "Cards waiting on Elle", "stage": "S11", "kind": "human", "bot": "rosie", "not_for": "Elle",
         "signals": [["tracker", "wait_elle", 1], ["kpi", "approvals", 1], ["kpi", "reviewed", 1]],
         "anchors": ["kpi:approvals", "kpi:reviewed", "check:wait_elle"],
         "ask": "remind Elle of what waits on her, oldest first, in one message (no repeats)"},
        {"key": "wait-vincent", "title": "Cards waiting on Vincent", "stage": "S11", "kind": "human", "person": "Vincent",
         "only_for": "Vincent",
         "signals": [["tracker", "wait_vincent", 1], ["tracker", "autopilot_questions", 0]],
         "anchors": ["check:wait_vincent", "check:autopilot_questions"],
         "ask": "answer the cards waiting on you (Decisions + the Autopilot card)"},
    ]
    for u in c["failed"]:
        ok = _retry_ok(u, c["cfg"])
        S.append({"key": f"svc-{u}", "title": f"Service {u} failed", "stage": "S11", "kind": "retry" if ok else "bot",
                  "bot": None if ok else "coder", "unit": u, "signals": [["unit", u, 0]], "anchors": [f"unit:{u}"],
                  "ask": f"{u} failed: read journalctl -u {u}, fix the cause, restart it; say why it failed"})
    return S


def _bm_bot(key: str, bot):
    """org-1203: a scenario's bot comes from state/business_map.json (the one owner list). "*" there = the scenario picks the person
    by viewer (its own bot / person fields stand)."""
    try:
        import business_map as _BMO
        o = _BMO.owner_of("push", key)
    except Exception:  # noqa: BLE001
        o = None
    return bot if not o or not o.get("bot") or o["bot"] == "*" else o["bot"]


def _retry_ok(unit: str, cfg: dict) -> bool:
    return unit in set(cfg.get("retry_units") or []) and not re.search(cfg.get("never_units_re") or "$^", unit)


def _target_label(it: dict) -> str:
    if it["kind"] == "retry":
        return f"re-run {it.get('unit')}"
    if it["kind"] == "decision":
        return "open the decision"
    if it.get("person") and not it.get("bot"):
        return f"{it['person']}'s planner"
    if it["kind"] == "human":
        return f"{LABEL.get(it['bot'], it['bot'])} → Elle"
    return LABEL.get(it.get("bot"), str(it.get("bot")))


def items(person: str, viewer: str | None = None, now: datetime | None = None, ctx: dict | None = None) -> list[dict]:
    """Everything behind for this report (the viewed person) with owner, push kind, the live number and who may push it."""
    now = now or _now()
    c = ctx or _ctx(person, viewer, now)
    out, covered = [], set()
    for s in _scenarios(c):
        st, faces, behind_tr = "green", [], []
        for src, sid, yel in s["signals"]:
            if src == "tracker":
                covered.add(sid)
            v, face = _sig_state(c, [src, sid])
            if v == "red" or (v == "yellow" and yel):
                st = "red" if v == "red" or st == "red" else "yellow"
                if face:
                    faces.append(face)
                if src == "tracker":
                    behind_tr.append(sid)
        if st == "green":
            continue
        it = {k: s.get(k) for k in ("key", "title", "short", "stage", "kind", "bot", "person", "unit", "ask", "ask_elle", "anchors",
                                    "not_for", "only_for")}
        if it.get("kind") in ("bot", "coordinate") and it.get("bot"):   # org-1203: the owner bot from the business map
            it["bot"] = _bm_bot(str(it.get("key")), it["bot"])
        it.update(status=st, number=_cut(faces[0] if faces else "", 140), signals=[[a, b] for a, b, _ in s["signals"]],
                  behind_checks=behind_tr)
        if s.get("hold") == "stories" and c["stories_hold"].get("on"):
            it["hold"] = f"Stories are on hold ({c['stories_hold'].get('by') or 'Vincent'}: {_cut(c['stories_hold'].get('words'), 80)})"
        out.append(it)
    # every other red System Tracker cause: its owner bot (a check owned by Vincent -> his planner, by Elle -> Rosie)
    for cid, b in c["boxes"].items():
        if cid in covered or not isinstance(b, dict) or b.get("status") != "red" or cid == "security":
            continue
        owner = str(b.get("owner") or "").split(",")[0].split("/")[0].split("+")[0].strip()
        it = {"key": f"chk-{cid}", "title": str(b.get("label") or cid), "stage": None, "status": "red",
              "number": _cut(b.get("face"), 140), "signals": [["tracker", cid]], "behind_checks": [cid],
              "anchors": [f"check:{cid}"], "ask": _cut(b.get("runbook") or b.get("measure") or "fix it now", 110)}
        if owner == "Vincent":
            it.update(kind="human", person="Vincent", bot=None, only_for="Vincent")
        elif owner == "Elle":
            it.update(kind="human", bot="rosie", ask="tell Elle what this needs from her: " + it["ask"])
        else:
            bot = c["owner_bots"].get(owner) or "chief"
            it.update(kind="bot", bot=bot)
        out.append(it)
    covered_kpis = {sg[1] for it in out for sg in it["signals"] if sg[0] == "kpi"} | {
        a[4:] for it in out for a in it.get("anchors") or [] if a.startswith("kpi:")}      # a row already answered by a scenario
    for x in ((c["rep"].get("accounts") or {}).get("accounts") or []):
        if not isinstance(x, dict) or x.get("setup") or x.get("color") not in BEHIND or not x.get("id"):
            continue
        it = {"key": f"acct-{x['id']}", "title": f"Account {x.get('handle') or x['id']}: {x.get('word') or 'check'}", "short": "Account",
              "stage": "S3", "kind": "human", "bot": "rosie", "status": "red" if x.get("color") == "red" else "yellow",
              "number": _cut(f"{x.get('handle')}: {x.get('word')} · {x.get('detail') or ''}", 140), "signals": [["acct", x["id"]]], "behind_checks": [],
              "anchors": [f"account:{x['id']}"],
              "ask": _cut(f"ask Elle to check {x.get('handle') or x['id']} on the phone ({x.get('word')}) and say what she found", 120),
              "ask_elle": _cut(f"check {x.get('handle') or x['id']} with me now ({x.get('word')}): what to look at on the phone", 120)}
        if x["id"] in c["holds"]:
            it["hold"] = "On Elle's setup hold (she sets it up herself)"
        out.append(it)
    late_ids = {x.get("id") for x in (_late_reads(c) or [])}
    for t in (c["tests"].get("ongoing") or []):
        if not isinstance(t, dict) or t.get("verdict") != "failing" or not t.get("id") or t["id"] in late_ids:
            continue
        lab = str(t.get("label") or t["id"]).split(" · ")
        out.append({"key": f"test-{t['id']}", "title": f"Test failing: {' · '.join(lab[:2])[:70]}", "short": "Test", "stage": "S8",
                    "kind": "bot", "bot": "strategist", "status": "red", "number": _cut(t.get("why") or t.get("verdict_word") or "failing", 140),
                    "signals": [["test", t["id"]]], "behind_checks": [], "anchors": [f"test:{t['id']}"],
                    "ask": _cut(f"decide or repair the failing Test {t['id']} now per your rules (stop / repair / next source); log a "
                                "Decision only if Vincent / Elle must choose", 120)})
    for k in (c["rep"].get("kpis") or []):
        if not isinstance(k, dict) or k.get("key") in covered_kpis or k.get("status") not in BEHIND:
            continue
        owner = str(k.get("owner") or "").replace("+", ",").replace("/", ",").split(",")[0].strip()
        it = {"key": f"kpi-{k['key']}", "title": str(k.get("label") or k["key"]).split(" (")[0], "stage": k.get("stage"),
              "status": "red" if k.get("status") == "red" else "yellow", "number": _cut(f"{k.get('label')}: {k.get('value_label')}", 140),
              "signals": [["kpi", k["key"]]], "behind_checks": [], "anchors": [f"kpi:{k['key']}"],
              "ask": _cut(f"{str(k.get('label') or k['key']).split(' (')[0]} is behind ({k.get('value_label')}, target "
                          f"{k.get('target_label') or k.get('target')}): fix what holds it up now", 120)}
        if owner == "Vincent":
            it.update(kind="human", person="Vincent", bot=None, only_for="Vincent")
        elif owner == "Elle":
            it.update(kind="human", bot="rosie", ask="tell Elle what this needs from her: " + it["ask"])
        else:
            it.update(kind="bot", bot=c["owner_bots"].get(owner) or {"Funnel": "growth"}.get(owner) or "chief")
        out.append(it)
    for it in out:                                   # a bot Vincent stopped gets no push (state/push_config.json stopped_bots)
        h = (c["cfg"].get("stopped_bots") or {}).get(it.get("bot"))
        if h:
            it["hold"] = f"{LABEL.get(it['bot'], it['bot'])} is stopped ({h.get('by') or 'Vincent'}: {_cut(h.get('words'), 70)})"
    for it in out:                                   # every item also answers its stage row (stage:S<n>)
        if it.get("stage"):
            it["anchors"] = list(dict.fromkeys(list(it.get("anchors") or []) + [f"stage:{it['stage']}"]))
    # a symptom pushes its cause (the tracker's causes model): the row says what it waits on
    by_check = {}
    for it in out:
        for cid in it["behind_checks"]:
            by_check.setdefault(cid, it["key"])
    for it in out:
        tr_only = it["behind_checks"] and all(
            _sig_state(c, sg)[0] not in BEHIND for sg in it["signals"] if sg[0] != "tracker")
        causes = {c["symptom_of"].get(cid) for cid in it["behind_checks"]}
        if tr_only and None not in causes:
            ck = next((by_check.get(x) for x in causes if by_check.get(x) and by_check.get(x) != it["key"]), None)
            if ck:
                it["waits_on"] = ck
    # open Decisions on this report's behind stages: the button opens the card instead of waking a bot
    for bnr in c["rep"].get("bottlenecks") or []:
        for d in bnr.get("decisions") or []:
            if not d.get("key"):
                continue
            out.append({"key": f"dec-{d['key']}", "title": f"Decision: {_cut(d.get('title'), 90)}", "stage": bnr.get("section"),
                        "kind": "decision", "bot": None, "person": person, "status": bnr.get("status") or "red",
                        "number": _cut(d.get("title"), 140), "signals": [], "behind_checks": [], "only_for": person,
                        "anchors": [f"stage:{bnr.get('section')}"], "href": f"{BOT}decisions/#q-{d['key']}", "ask": "answer it"})
    if c["person"] == "Vincent" and any(d for b in c["rep"].get("bottlenecks") or [] for d in b.get("decisions") or []):
        for it in out:
            if it["key"] == "wait-vincent":    # his waiting cards are Decisions: open them, nothing to wake
                it.update(kind="decision", href=f"{BOT}decisions/", ask="answer the open Decisions")
    # rank: the report's #1 bottleneck stage first, then the tracker's cause rank, red before yellow, upstream first
    top = ((c["rep"].get("bottlenecks") or [{}])[0] or {}).get("section")
    for it in out:
        cr = min([c["cause_rank"].get(x) or 99 for x in it["behind_checks"]] or [99])
        it["rank"] = (0 if it.get("stage") and it["stage"] == top else 1, 0 if it["status"] == "red" else 1, cr,
                      STAGE_ORDER.index(it["stage"]) if it.get("stage") in STAGE_ORDER else 99)
        it["target"] = _target_label(it)
        it["owner"] = (LABEL.get(it.get("bot")) if it.get("bot") else it.get("person")) or "Vincent"
    out.sort(key=lambda x: x["rank"])
    for i, it in enumerate(out):
        it["rank"] = i + 1
    return out


# ------------------------------------------------------------------ permissions, holds, room
def can_push(viewer: str | None, it: dict, cfg: dict | None = None) -> tuple[bool, str]:
    cfg = cfg or config()
    if viewer not in PEOPLE:
        return False, "Sign in as Vincent or Elle to push."
    if it.get("only_for") and it["only_for"] != viewer:
        return False, f"Only {it['only_for']} can push this."
    if it.get("not_for") == viewer:
        return False, "This one is yours to do."
    if it["kind"] == "decision":
        return True, ""                                      # a link to the person's own Decision card (only_for above)
    if viewer == "Vincent":
        return True, ""
    if it["kind"] in ("retry", "coordinate") or not it.get("bot"):
        return False, "Vincent pushes this one."
    if it["bot"] not in set(cfg.get("elle_agents") or []):
        return False, f"{LABEL.get(it['bot'], it['bot'])} is not one of Elle's agents (Vincent pushes it)."
    return True, ""


def _room(c: dict, bot: str) -> tuple[bool, str, dict]:
    """Can bot be woken today? Normal cap first, then the push allowance (2 push wakes / bot / day, core/wake_dispatch)."""
    bs = (c["wake"].get("bots") or {}).get(bot) or {}
    today = _day(c["now"])
    cap = int(c["caps"].get(bot, 6))
    used = int(bs.get("wakes_today") or 0) if bs.get("wakes_day") == today else 0
    pu = int(bs.get("push_wakes") or 0) if bs.get("push_day") == today else 0
    allow = int(c["cfg"].get("push_allowance_per_bot_day") or 2)
    info = {"cap": cap, "used": used, "push_used": pu, "push_allowance": allow}
    L = LABEL.get(bot, bot)
    if c["kill"]:
        return False, "Wakes are switched off (kill switch in wake_config.json).", info
    if bs and (not bs.get("configured") or not bs.get("enabled")):
        return False, f"{L} has no wake set up.", info
    if bs.get("key_invalid"):
        return False, f"{L}'s wake key is invalid (Vincent sets a new one).", info
    if used < cap:
        return True, f"{L}: {used} of {cap} wakes used today", info
    if pu < allow:
        return True, f"{L} used all {cap} wakes today: this uses push {pu + 1} of {allow}", info
    return False, f"{L} has no wakes left today ({cap} of {cap} + {allow} of {allow} pushes). It wakes again after 00:00 ICT.", info


def _dedupe(d: dict, key: str, now: datetime, cfg: dict) -> dict | None:
    cut = now - timedelta(hours=float(cfg.get("dedupe_h") or 4))
    for p in reversed(d["pushes"]):
        if p.get("item") == key and p.get("status") not in ("failed",) and (_ts(p.get("at")) or now) > cut:
            return p
    return None


# ------------------------------------------------------------------ status of a push
def _wake_item_id(key: str) -> str:
    import hashlib
    return "wi_" + hashlib.sha1(f"oneoff:{key}".encode()).hexdigest()[:14]      # = wake_events.item_id("oneoff:" + key)


WORD = {"pushed": "Pushed", "sent": "Sent", "working": "Working", "done": "Done · still red", "fixed": "Fixed",
        "still_red": "Still red", "refused": "Refused", "cancelled": "Cancelled", "failed": "Failed", "on_planner": "On the planner",
        "ran": "Re-ran", "waiting": "Waiting"}
FINAL = ("fixed", "still_red", "refused", "cancelled", "failed")


def _live(rec: dict, c: dict, now: datetime, cfg: dict) -> dict:
    """Fresh status for one record (pure: the caller saves it)."""
    if rec.get("status") in FINAL:
        return rec
    age_h = (now - (_ts(rec.get("at")) or now)).total_seconds() / 3600
    sigs = rec.get("signals") or []
    states = [_sig_state(c, s)[0] for s in sigs]
    fixed = bool(states) and all(s not in BEHIND for s in states) and any(s == "green" for s in states)
    st, res = rec.get("status") or "pushed", rec.get("result")
    if rec.get("kind") == "retry":
        u = _unit_state(rec.get("unit") or "")
        a, r = u.get("ActiveState"), u.get("Result")
        if a in ("active", "activating", "reloading"):
            st, res = "ran", "running now"
        elif a == "failed" and age_h > 0.02:
            st, res = "still_red", f"failed again ({r or 'error'}): the Coder gets it"
        elif a == "inactive" and r == "success":
            st, res, fixed = "fixed", "ran OK", True
    elif rec.get("wake_item"):
        it = ((c["wake"].get("items") or {}).get(rec["wake_item"])) or {}
        ws = it.get("state")
        la = it.get("last_ack") or {}
        if ws in ("ready", "queued", "held"):
            why = (((c["wake"].get("bots") or {}).get(rec.get("bot") or "") or {}).get("would") or {}).get("why")
            st, res = "pushed", (f"waiting to wake: {why}" if why and why not in ("coalescing",) else "wakes within a minute")
        elif ws == "woken":
            st, res = "sent", f"woken {_hm(it.get('woken_at'))}, no answer yet"
        elif ws == "acked":
            st, res = "working", _cut(la.get("note") or "acked: working on it", 200)
        elif ws == "done":
            st, res = "done", _cut(la.get("note") or it.get("why") or "done", 200)
        elif ws in ("skipped", "failed"):
            st, res = "refused", _cut(la.get("note") or it.get("why") or ws, 200)
        elif ws == "cancelled" and not fixed:
            st, res = "cancelled", _cut(it.get("why") or "cancelled", 160)
    elif rec.get("kind") == "human" and rec.get("person"):
        st = "on_planner"
    if fixed:
        st = "fixed"
        rec.setdefault("fixed_at", _iso(now))
    elif age_h >= float(cfg.get("expire_h") or 24) and st not in FINAL:
        st, res = "still_red", (res or "") + (" · " if res else "") + f"still behind {int(age_h)} h after the push"
    rec.update(status=st, result=res, word=WORD.get(st, st), updated_at=_iso(now))
    return rec


def _close_oneoffs(keys: list[str]) -> None:
    """A push that is fixed / final / done closes its one-off (the wake item then closes as done or cancelled)."""
    if not keys:
        return
    with _Lock(ONEOFF_LOCK):
        d = _load(ONEOFF, {}) or {}
        ch = False
        for t in d.get("tasks") or []:
            if isinstance(t, dict) and t.get("key") in keys and not t.get("done"):
                t["done"] = True
                t["closed_by"] = f"core/push {RULE}"
                ch = True
        cut = _iso(_now() - timedelta(days=7))
        kept = [t for t in d.get("tasks") or [] if not (isinstance(t, dict) and t.get("push") and t.get("done") and str(t.get("created_at")) < cut)]
        if len(kept) != len(d.get("tasks") or []):                 # closed push one-offs older than a week leave the list
            d["tasks"], ch = kept, True
        if ch:
            _save(ONEOFF, d)


def refresh(now: datetime | None = None, ctx: dict | None = None, person: str = "Vincent") -> dict:
    """Update every open push from the wake store / the unit / the checks behind it. Writes pushes.json only when a status moved."""
    now = now or _now()
    cfg = config()
    with _Lock(LOCK):
        d = _store()
        open_ = [p for p in d["pushes"] if p.get("status") not in FINAL]
        if not open_:
            return d
        c = ctx or _ctx(person, None, now)
        before = json.dumps(open_, sort_keys=True, default=str)
        close = []
        for p in open_:
            _live(p, c, now, cfg)
            if p.get("wake_key") and (p["status"] in FINAL or p["status"] == "done") and not p.get("oneoff_closed"):
                close.append(p["wake_key"])
                p["oneoff_closed"] = True
        if json.dumps(open_, sort_keys=True, default=str) != before:
            _save(STORE, d)
    _close_oneoffs(close)
    return d


# ------------------------------------------------------------------ the push itself
def _note(it: dict, viewer: str) -> str:
    """<= 200 chars (the wake payload limit). The number rides in ref; the ask + the guard words here."""
    ask = it.get("ask_elle") if viewer == "Elle" and it.get("ask_elle") else it["ask"]
    lead = f"PUSH from {viewer}, act now" + (" (you coordinate)" if it["kind"] == "coordinate" else "")
    tail = " One message to Elle, no CC." if it["kind"] == "human" and it.get("bot") == "rosie" and viewer != "Elle" else ""
    return _cut(f"{lead}: {ask}.{tail} No new budget.", 200)


def push(viewer: str | None, person: str, keys: list, now: datetime | None = None, dry: bool = False,
         ctx: dict | None = None, tests_fn=None) -> dict:
    """Push the given items as viewer (the signed-in person). Raises PermissionError when any key is not theirs to push."""
    now = now or _now()
    cfg = config()
    if viewer not in PEOPLE:
        raise PermissionError("Sign in as Vincent or Elle to push.")
    keys = [str(k) for k in (keys or []) if k][:30]
    if not keys:
        raise ValueError("nothing to push")
    c = ctx or _ctx(person if person in PEOPLE else viewer, viewer, now, tests_fn)
    allits = {i["key"]: i for i in items(c["person"], viewer, now, c)}
    resolved = []
    for k in keys:
        it = allits.get(k)
        if it and it.get("waits_on") and allits.get(it["waits_on"]):
            it = allits[it["waits_on"]]                       # a symptom pushes its cause
        if not it:
            resolved.append((k, None, "Not behind any more (nothing to push)."))
            continue
        ok, why = can_push(viewer, it, cfg)
        if not ok:
            raise PermissionError(why)
        resolved.append((k, it, None))
    results = []
    with _Lock(LOCK):
        d = _store()
        seen = set()
        for k, it, err in resolved:
            if err:
                results.append({"key": k, "ok": False, "error": err})
                continue
            if it["key"] in seen:
                results.append({"key": k, "ok": True, "status": "merged", "pushed": it["key"]})
                continue
            seen.add(it["key"])
            r = _one(d, it, viewer, c, now, cfg, dry)
            r["key"] = k
            if k != it["key"]:
                r["pushed"] = it["key"]
            results.append(r)
        if not dry and any(r.get("ok") and r.get("record") for r in results):
            d["pushes"] = d["pushes"][-400:]
            _save(STORE, d)
    return {"ok": any(r.get("ok") for r in results), "dry": dry, "results": results}


def _one(d: dict, it: dict, viewer: str, c: dict, now: datetime, cfg: dict, dry: bool) -> dict:
    if it["kind"] == "decision":
        return {"ok": True, "status": "open", "href": it.get("href"), "note": "Open the decision: nothing is sent."}
    if it.get("hold"):
        return {"ok": False, "error": it["hold"]}
    last = _dedupe(d, it["key"], now, cfg)
    if last:
        nxt = (_ts(last.get("at")) or now) + timedelta(hours=float(cfg.get("dedupe_h") or 4))
        return {"ok": False, "error": f"Pushed at {_hm(last.get('at'))} by {last.get('by')}; next push from {nxt.astimezone(ICT):%H:%M} ICT.",
                "status": "deduped", "record": None}
    day = _day(now)
    n = 1 + sum(1 for p in d["pushes"] if p.get("item") == it["key"] and p.get("day") == day)
    rec = {"id": "p_" + uuid.uuid4().hex[:10], "item": it["key"], "title": it["title"], "kind": it["kind"], "target": it["target"],
           "bot": it.get("bot"), "person": it.get("person") if not it.get("bot") else None, "unit": it.get("unit"),
           "by": viewer, "viewing": c["person"], "at": _iso(now), "day": day, "number": it.get("number"),
           "status_at_push": it["status"], "signals": it.get("signals") or [], "ask": it.get("ask"), "rule": RULE,
           "status": "pushed", "result": None}
    if it["kind"] == "retry":
        if not _retry_ok(it.get("unit") or "", cfg):
            return {"ok": False, "error": "This service is not on the retry allow-list (push_config.json retry_units)."}
        if dry:
            return {"ok": True, "status": "dry", "would": f"systemctl start {it['unit']}"}
        ok, msg = _systemctl_start(it["unit"])
        rec.update(status="ran" if ok else "failed", result=msg)
    elif it.get("bot"):
        ok, why, info = _room(c, it["bot"])
        if not ok:
            return {"ok": False, "error": why}
        key = f"push-{it['key']}-{day.replace('-', '')}-{n}"
        task = {"key": key, "bot": it["bot"], "ref": _cut(f"PUSH {it['title']}: {it.get('number') or ''}", 120),
                "account": _cut(f"PUSH by {viewer} ({RULE})", 80), "note": _note(it, viewer), "due": day,
                "created_at": _iso(now), "by": f"core/push {RULE} ({viewer})", "push": True}
        if dry:
            return {"ok": True, "status": "dry", "would": task, "room": why}
        with _Lock(ONEOFF_LOCK):
            od = _load(ONEOFF, {}) or {}
            tasks = od.setdefault("tasks", [])
            if not any(isinstance(t, dict) and t.get("key") == key for t in tasks):
                tasks.append(task)
                _save(ONEOFF, od)
        rec.update(wake_key=key, wake_item=_wake_item_id(key), room=why)
    elif it.get("person"):
        title = _cut(f"PUSH: {it['title']} · {it.get('number') or ''}", 120)
        if dry:
            return {"ok": True, "status": "dry", "would": {"planner": it["person"], "title": title}}
        try:
            pi = _planner_add(it["person"], title, done_means="answered or handed off", link=it.get("href") or "#day",
                              note=f"{RULE}: pushed by {viewer} from the Morning Report")
            rec.update(status="on_planner", planner_id=(pi or {}).get("id"), result="top of the Daily Planner within 10 min")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Could not add it to the planner ({type(exc).__name__})."}
    else:
        return {"ok": False, "error": "No owner to push."}
    rec["word"] = WORD.get(rec["status"], rec["status"])
    d["pushes"].append(rec)
    return {"ok": True, "status": rec["status"], "record": rec}


# ------------------------------------------------------------------ view (GET /api/day/v1/push)
def _usage(cfg: dict) -> dict:
    u = cfg.get("claude_usage") or {}
    d = _load(STATE / str(u.get("file") or "claude_plan_usage.json"), None)
    if not isinstance(d, dict) or not isinstance(d.get(u.get("pct_key") or "pct"), (int, float)):
        return {"available": False, "note": u.get("note") or "Claude plan usage is not read on hole.fm: check skipped."}
    pct = float(d[u.get("pct_key") or "pct"])
    return {"available": True, "pct": pct, "high": pct >= float(u.get("warn_pct") or 80), "at": d.get("at"),
            "note": f"Shared Claude plan at {pct:.0f}%" + (" — pushes add bot runs" if pct >= float(u.get("warn_pct") or 80) else "")}


def view(person: str, viewer: str | None, now: datetime | None = None, tests_fn=None) -> dict:
    now = now or _now()
    person = person if person in PEOPLE else (viewer if viewer in PEOPLE else "Vincent")
    c = _ctx(person, viewer, now, tests_fn)
    cfg = c["cfg"]
    d = refresh(now, c, person)
    its = items(person, viewer, now, c)
    by_key = {i["key"]: i for i in its}
    latest = {}
    cut = now - timedelta(hours=float(cfg.get("expire_h") or 24))
    for p in d["pushes"]:
        if (_ts(p.get("at")) or now) > cut or p.get("status") not in FINAL:
            latest[p["item"]] = p
    vis = []
    for it in its:
        ok, why = can_push(viewer, it, cfg)
        tgt = by_key.get(it.get("waits_on")) if it.get("waits_on") else it
        if it.get("waits_on") and tgt:
            ok, why = can_push(viewer, tgt, cfg)
        if viewer == "Elle" and not ok:
            continue                                         # Elle sees Push only on her agents' rows (no disabled button)
        row = {k: it.get(k) for k in ("key", "title", "short", "stage", "status", "number", "kind", "bot", "person", "unit", "owner",
                                      "target", "anchors", "rank", "href", "hold", "waits_on", "ask")}
        row["can_push"] = ok
        row["why_not"] = why or None
        if it.get("waits_on") and tgt:
            row["waits_on_title"] = tgt["title"]
            row["target"] = tgt["target"]
            row["owner"] = tgt["owner"]
        p = latest.get(it["key"]) or (latest.get(it.get("waits_on")) if it.get("waits_on") else None)
        if p:
            row["push"] = _pub(p)
            nxt = (_ts(p.get("at")) or now) + timedelta(hours=float(cfg.get("dedupe_h") or 4))
            if nxt > now and p.get("status") not in ("failed",):
                row["next_push_at"] = _iso(nxt)
                row["next_push_ict"] = nxt.astimezone(ICT).strftime("%H:%M")
        rb = (tgt or it).get("bot")
        if ok and rb and (tgt or it)["kind"] not in ("decision", "retry") and not it.get("hold"):
            r_ok, r_why, info = _room(c, rb)
            row["room"] = {"ok": r_ok, "text": r_why, **info}
        vis.append(row)
    pushable = [r for r in vis if r["can_push"] and r["kind"] != "decision" and not r.get("hold") and not r.get("next_push_at")
                and not r.get("waits_on")
                and (r.get("room") or {}).get("ok", True)]
    yday = (now.astimezone(ICT).date() - timedelta(days=1)).isoformat()
    yd = [_pub(p) for p in d["pushes"] if p.get("day") == yday and (viewer == "Vincent" or p.get("by") == viewer
                                                                    or p.get("bot") in set(cfg.get("elle_agents") or []))]
    today = [_pub(p) for p in d["pushes"] if p.get("day") == _day(now)]
    return {"v": 1, "rule": RULE, "viewer": viewer, "viewing": person, "at": _iso(now), "at_ict": now.astimezone(ICT).strftime("%H:%M"),
            "tracker_ict": _hm(c["tr_at"]), "items": vis, "pushable": len(pushable),
            "today": today[-30:], "yesterday": {"day": yday, "pushes": yd[-30:],
                                                "fixed": sum(1 for p in yd if p["status"] == "fixed"),
                                                "still_red": sum(1 for p in yd if p["status"] in ("still_red", "done", "refused"))},
            "usage": _usage(cfg), "allowance": int(cfg.get("push_allowance_per_bot_day") or 2), "dedupe_h": cfg.get("dedupe_h"),
            "who_can": ("Vincent pushes every item; Elle pushes items owned by her agents: "
                        + ", ".join(LABEL.get(b, b) for b in cfg.get("elle_agents") or []) + ".")}


def _pub(p: dict) -> dict:
    return {k: p.get(k) for k in ("id", "item", "title", "kind", "target", "bot", "person", "unit", "by", "at", "day", "number",
                                  "status", "word", "result", "fixed_at", "updated_at")} | {"at_ict": _hm(p.get("at")),
                                                                                         "word": WORD.get(p.get("status"), p.get("status"))}


def cached_view(person: str, viewer: str | None, ttl: float = 20, tests_fn=None) -> dict:
    k = (person, viewer)
    t = time.time()
    with _MLOCK:
        hit = _MEMO.get(k)
        if hit and t - hit[0] < ttl:
            return hit[1]
    v = view(person, viewer, tests_fn=tests_fn)
    with _MLOCK:
        _MEMO[k] = (time.time(), v)
    return v


def forget() -> None:
    with _MLOCK:
        _MEMO.clear()


# ------------------------------------------------------------------ CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="core.push")
    ap.add_argument("cmd", choices=["items", "view", "refresh", "push"])
    ap.add_argument("key", nargs="*")
    ap.add_argument("--person", default="Vincent")
    ap.add_argument("--viewer", default=None)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "items":
        for it in items(a.person, a.viewer):
            ok, why = can_push(a.viewer or a.person, it)
            print(f"{it['rank']:>2} {it['status']:<6} {it['key']:<22} {it['kind']:<10} -> {it['target']:<22} "
                  f"{'push' if ok else 'no: ' + why}  | {it['number'][:70]}" + (f"  [waits on {it['waits_on']}]" if it.get('waits_on') else ""))
        return 0
    if a.cmd == "view":
        print(json.dumps(view(a.person, a.viewer or a.person), ensure_ascii=False, indent=1, default=str)[:20000])
        return 0
    if a.cmd == "refresh":
        d = refresh()
        print(json.dumps({"open": [p for p in d["pushes"] if p.get("status") not in FINAL]}, indent=1, default=str)[:4000])
        return 0
    print(json.dumps(push(a.viewer, a.person, a.key, dry=a.dry), ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
