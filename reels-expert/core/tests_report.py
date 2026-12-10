"""Tests in the Morning Report (Daily Planner #day): Ongoing / Planned / Results (PC Claude 2026-11-08, tests-report-v1).

Vincent 2026-11-08 ~12:00 ICT: "in daily planner reports i need to see ongoing test , planned and results of the test if it
working yk what i mean".

One read model, no new store, no writes. Every number comes from where the dashboard already shows it:
  - the Tests board rows = operating-state "tests" (the SAME object GET /api/operating-state serves the Tests tab; the dashboard
    route passes it in), with its production_health groups and test_summary phases;
  - core/test_timeline.view() (the Test timeline + the Calendar's "Tests & reads": projected start / decide for planned Tests,
    pencil plans that have no Test yet);
  - core/production_timeline.view() (Production runs: posted / total, 72 h read day; the Mon + Thu batch plan);
  - state/auto_verdict.json via auto_verdict.follow_on_text (what happened after a verdict: archive, cards, the next Test);
  - state/auto_tests.json "planned" (Qualification cards waiting for the launch checklist) + state/setup_watch.json (its progress);
  - state/stacked_net.json by_test via stacked_net.as_attribution (ap1128, owner D3: NET traced to the account while the Test ran).
Verdict words: working / not yet / failing. A recorded decision wins (read.decision, else the auto-verdict log); Production uses
its health check (within / below / waiting); an undecided Test is "not yet" until its read is due, then its numbers vs target.
UNPINNED. CLI: python -m core.tests_report   (builds the operating state itself; prints JSON)
"""
from __future__ import annotations

import json
import math
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ICT = ZoneInfo("Asia/Bangkok")
WINDOW_DAYS = 7
TTL = 60
WORDS = ('Vincent 2026-11-08 ~12:00 ICT: "in daily planner reports i need to see ongoing test , planned and results of the test '
         'if it working"')
STAGES = {"account_qualification": "Qualification", "stage_a": "Stage A", "usr_repair": "USR repair", "pvr_repair": "PVR repair",
          "production": "Production", "stage_b": "Stage B", "c1": "C1", "c2": "C2", "funnel_path": "Funnel", "other": "Other"}
PHASE = {"planned": "Preparing", "ready": "Ready for launch", "in_progress": "In progress", "failed": "Failed", "archived": "Archived"}
# what each stage measures, in plain words (from the Tests board's lane rules, operating_state LANES)
MEASURES = {
    "account_qualification": "Can this account reach Americans? 6 Reels with 100+ views each; qualify at organic US 30%+, "
                             "read 48 h after the last Reel.",
    "stage_a": "Does this cluster work on this account? 6 copies of 3 market Reels; pass = 2 of 3 ECs qualify, organic US 30%+, "
               "3,000+ reach.",
    "usr_repair": "Same source Reels with a new US package (outfit, background, presentation): does organic US reach 30%? 6 Reels.",
    "pvr_repair": "Profile visits: do 2.5%+ of the people reached open the profile?",
    "production": "Does the winner hold up in daily posting? Each 9-Reel window: views at the account's baseline, organic US 30%+, "
                  "profile visits 2.5%+ of reach (72 h read).",
    "stage_b": "One declared change at a time on the winning sources; profile visits 2.5%+ and the funnel steps count from here.",
    "c1": "One Hook or treatment change: 3+ matched pairs, 20%+ uplift.",
    "c2": "The same ECs in a new Format: median views at or above the control.",
    "funnel_path": "One funnel step at a time (bio link, card, subscribers, buyers).",
}
# decision value -> (verdict, outcome words); the Tests panel's own labels, in the past tense
DEC = {"QUALIFY": ("working", "Qualified"), "PASS": ("working", "Passed"),
       "A_PASS_PENDING_PVR": ("working", "Passed, PVR fixed in Stage B"), "FAIL": ("failing", "Failed: below target"),
       "REPLACE": ("failing", "Failed: replace the account"), "PARK": ("failing", "Parked"), "V2": ("not_yet", "One US-signal V2 retest"),
       "ARCHIVE": ("failing", "Archived on this account"), "REJECT_PACKAGE": ("failing", "USR package rejected"), "LOW_REACH": ("failing", "Under 100 reach: your call, default archive"),
       "NO_RESULT": ("not_yet", "Closed: no numbers in time"), "USR_REPAIR_ONE_PART": ("not_yet", "One USR repair: one part"), "USR_REPAIR_FULL": ("not_yet", "One USR repair: full package")}
CAROUSEL_MEASURES = {"stage_a": "One post read at 7 days: reach 1.5x the account's earlier carousels + US 30%+", "usr_repair": "One new post with a new USR package: US 30%+ without losing reach",
                     "production": "9-post windows: reach 1.0x, US 30%+, PVR 2.5%+; every post made with our USR package"}
VWORD = {"working": "Working", "not_yet": "Not yet", "failing": "Failing"}
SHORT = {"usr": "US", "pvr": "PVR", "reach": "reach", "views": "views"}
_MEMO: dict = {}
_NAMES: dict = {"labels": {}, "status": {}}   # the dashboard's readable Test names (v224/v234: no Test IDs in visible text)
_LOCK = threading.Lock()
_BUILD = threading.Lock()


# ------------------------------------------------------------------------------------------------ helpers
def _nets() -> dict:
    """ap1128 (owner D3): NET per Test from stacked_net (Stacked signups), not the old click model in net_attribution.json."""
    try:
        import stacked_net as SN
        return SN.as_attribution().get("by_test") or {}
    except Exception:  # noqa: BLE001  no NET row is shown, never a guessed one
        return {}


def _load(name, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _day(v) -> str:
    d = _ts(v)
    if not d:
        return ""
    d = d.astimezone(ICT)
    return f"{d:%a %b} {d.day}"


def _when(v) -> str:
    d = _ts(v)
    if not d:
        return ""
    d = d.astimezone(ICT)
    return f"{d:%a %b} {d.day} {d:%H:%M}"


def _n(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def _fmt(v) -> str:
    """Same as the Tests board (hf-views fmt): en-US grouping, at most 1 decimal."""
    x = _n(v)
    if x is None:
        return "Not read"
    s = f"{round(x, 1):,.1f}"
    return s[:-2] if s.endswith(".0") else s


def _money(v) -> str:
    x = _n(v)
    return "-" if x is None else (f"${x:,.0f}" if abs(x) >= 100 else f"${x:,.2f}")


def _metric(key, label, value, target=None, unit="", note=None, text=None) -> dict:
    v, t = _n(value), _n(target)
    if text is None:
        text = "Not read" if v is None else (_money(v) if unit == "$" else _fmt(v) + ("%" if unit == "%" else ""))
    tt = None if t is None else (_money(t) if unit == "$" else _fmt(t) + ("%" if unit == "%" else ""))
    return {"key": key, "label": label, "value": v, "target": t, "unit": unit, "text": text, "target_text": tt,
            "ok": None if (v is None or t is None) else v >= t, "note": note}


def _read(t: dict) -> dict:
    r = t.get("read")
    return r if isinstance(r, dict) else {}


def _nums(t: dict, run: dict | None = None, net: dict | None = None) -> list[dict]:
    """A Test's numbers, as the Tests board card shows them (reach, organic US, PVR, profile visits, link clicks) plus the read's
    own totals the Test panel shows (views, follows) and NET traced to its Reels."""
    rd, out = _read(t), []
    tot = rd.get("totals") or {}
    if run:
        out.append(_metric("posted", "Reels posted", run.get("published"), text=f"{run.get('published') or 0} of {run.get('total') or '?'}",
                            note=f"{run['scheduled']} scheduled" if run.get("scheduled") else None))
    rows, sample = rd.get("rows"), rd.get("sample_size") or t.get("total")
    if t.get("evidence_domain") == "carousel":
        out.append(_metric("posts", "Posts", t.get("published") or 0, text=f"{t.get('published') or 0} of {t.get('total') or '?'}"))
    else:
        out.append(_metric("reels", "Reels read", rows or 0, text=f"{rows or 0} of {sample or '?'}"))
    if _n(tot.get("views")) is not None:
        out.append(_metric("views", "Views", tot.get("views")))
    reach = t.get("combined_reach")
    if _n(reach) is None:
        reach = rd.get("combined_reach")
    rt = t.get("reach_target") if t.get("stage") != "account_qualification" else None   # Qualification has no reach floor
    if _n(reach) is not None or rt:
        out.append(_metric("reach", "Reach", reach, rt))
    out.append(_metric("usr", "Organic US", t.get("usr"), t.get("usr_target"), "%"))
    pvr, pvt = t.get("pvr"), t.get("pvr_target")
    if _n(pvr) is not None or pvt:
        out.append(_metric("pvr", "PVR", pvr, pvt, "%", note=None if pvt else "evidence only at this stage"))
    for key, label, val in (("profile_visits", "Profile visits", t.get("profile_visits")),
                            ("link_clicks", "Link clicks", t.get("link_clicks")), ("follows", "Follows", tot.get("follows"))):
        if _n(val) is not None:
            out.append(_metric(key, label, val))
    if net and _n(net.get("net")) is not None:
        out.append(_metric("net", "NET traced", net.get("net"), unit="$", note="Stacked signups, traced to the account while this Test ran"))
    return out


def _so_far(nums: list[dict]) -> str:
    under = [x for x in nums if x["ok"] is False]
    over = [x for x in nums if x["ok"] is True]
    bit = lambda x: f"{SHORT.get(x['key'], x['label'])} {x['text']} (target {x['target_text']})"
    if under:
        return "so far under target: " + ", ".join(bit(x) for x in under)
    if over:
        return "so far on target: " + ", ".join(bit(x) for x in over)
    return "no numbers read yet"


def _decision(t: dict, av: dict | None) -> dict | None:
    if t.get("flow_decision"):   # a one-post carousel Test: core/carousel_flow decided it
        return dict(t["flow_decision"])
    rd = _read(t)
    d = rd.get("decision")
    if isinstance(d, dict):
        val, at, basis, by = d.get("value"), d.get("at"), d.get("basis") or d.get("note"), d.get("by")
    else:
        val, at, basis, by = d, rd.get("decision_at"), rd.get("decision_basis"), None
    if not val and av and av.get("decision"):
        val, at, by = av.get("decision"), av.get("at"), av.get("by")
    if not val:
        return None
    if not by and av:
        by = av.get("by")
    basis = str(basis or "")
    if not by:
        by = "rule" if basis.lower().startswith("autopilot rule") else ("Vincent" if "Vincent" in basis[:60] else "")
    by = str(by or "")
    if by.startswith("owner"):
        by = "Vincent"
    return {"value": str(val).upper(), "at": at, "basis": basis[:420], "by": by}


def _label(tid: str | None, fallback: str = "") -> str:
    return (_NAMES["labels"].get(tid) or fallback or "Test") if tid else (fallback or "Test")


def _link(tid: str | None) -> dict | None:
    return {"href": "#tests", "test": tid, "label": "Open in Tests"} if tid else None


def _next_test(t: dict, tests: list[dict]) -> dict | None:
    """The Test that came after this one on the same account and cluster (USR repair, Stage A, Production ...)."""
    pid, cl, tid = t.get("profile_id"), t.get("cluster"), str(t.get("id") or "")
    if not pid or not cl:
        return None
    later = sorted((x for x in tests if x.get("profile_id") == pid and x.get("cluster") == cl and str(x.get("id") or "") > tid),
                   key=lambda x: str(x.get("id")))
    if not later:
        return None
    x = later[0]
    return {"id": x.get("id"), "label": _label(x.get("id"), x.get("handle") or ""), "stage_label": STAGES.get(x.get("stage"), x.get("stage") or ""),
            "phase": PHASE.get(x.get("phase"), x.get("phase") or ""), "next": x.get("next_action_label") or ""}


# ------------------------------------------------------------------------------------------------ rows
def _base(t: dict) -> dict:
    stage = t.get("stage") or "other"
    acct = t.get("handle") or t.get("account")
    car = t.get("evidence_domain") == "carousel"
    sl = ("Carousel " if car else "") + STAGES.get(stage, stage)
    return {"id": t.get("id"), "label": _label(t.get("id"), f"{acct} · {sl}"),
            "label_status": _NAMES["status"].get(t.get("id")) or "", "name": t.get("name"), "account": acct, "profile_id": t.get("profile_id"),
            "cluster": t.get("cluster") or "", "format": t.get("format") or "", "stage": stage, "stage_label": sl,
            "phase": t.get("phase"), "phase_label": PHASE.get(t.get("phase"), t.get("phase") or ""), "gate": t.get("gate_status"),
            "measures": (CAROUSEL_MEASURES.get(stage, "") if car else MEASURES.get(stage, "")), "link": _link(t.get("id"))}


def _ongoing(t: dict, ph: dict | None, run: dict | None, net: dict | None, now: datetime) -> dict:
    row = _base(t)
    prod = row["stage"] == "production"
    nums = _nums(t, run if prod else None, net)
    window, first, decide = [], _ts(t.get("first_published_at")), _ts(t.get("decide_at"))
    if prod:
        st = (ph or {}).get("status")
        verdict = "working" if st == "within" else ("failing" if st == "below" else "not_yet")
        lab = (ph or {}).get("status_label") or "Production health not built yet"
        why = lab + (f": {ph['why']}" if (ph or {}).get("why") else "")
        if t.get("day"):
            window.append(f"day {t['day']} of posting")
        nw = (ph or {}).get("next_window") or {}
        if nw.get("of"):
            window.append(f"health window {nw.get('mature') or 0} of {nw['of']} Reels mature")
        if decide:   # the Test's own read (as the Tests tab shows it), then the run's next one (Production timeline)
            rows = int(_n(_read(t).get("rows")) or 0)
            gap = int(_n((run or {}).get("published")) or 0) - rows
            late = now > decide
            owed = int(_n(((ph or {}).get("counts") or {}).get("awaiting_readings")) or 0) if ph else gap
            if not late:
                window.append(f"read due {_when(decide)}")
            elif owed > 0:
                window.append(f"read due {_when(decide)} (passed; {owed} posted Reel{'s' if owed != 1 else ''} not read yet)")
        if run and run.get("read_day"):
            window.append(f"run's next 72 h read {run['read_day']}{' (est.)' if run.get('read_est') else ''}")
        if run and run.get("status_label"):
            row["run"] = {"status": run.get("status"), "label": run.get("status_label"), "progress": run.get("progress"),
                          "pace": run.get("pace"), "title": run.get("title")}
    else:
        pub, total = int(_n(t.get("published")) or 0), int(_n(t.get("total")) or 0)
        under = any(x["ok"] is False for x in nums)
        over = any(x["ok"] is True for x in nums)
        if not first:
            verdict, why = "not_yet", "No Reel posted yet"
        elif pub < total:
            verdict, why = "not_yet", f"{pub} of {total} Reels posted"
        elif decide and now < decide:
            verdict, why = "not_yet", f"All {total} Reels posted; read due {_when(decide)}"
        else:
            verdict = "failing" if under else ("working" if over else "not_yet")
            why = f"Read was due {_when(decide)}; decision not recorded yet"
        if first and decide:
            span = max(1, math.ceil((decide - first).total_seconds() / 86400))
            d = int(t.get("day") or 1)
            window.append(f"day {d} of {span}" if d <= span else f"day {d} (window was {span} days)")
            window.append(f"decide {_when(decide)}")
    why = why.rstrip(".") + "; " + _so_far(nums) + "."
    return {**row, "verdict": verdict, "verdict_word": VWORD[verdict], "why": why, "window": " · ".join(window), "nums": nums,
            "next": t.get("next_action_label") or "", "day": t.get("day")}


def _planned_test(t: dict, tl: dict | None, run: dict | None) -> dict:
    row = _base(t)
    when, now = [], datetime.now(timezone.utc)
    if run:
        if run.get("post_day"):
            when.append(f"first post {run['post_day']}{' (est.)' if run.get('post_est') else ''}")
        if run.get("read_day"):
            when.append(f"72 h read {run['read_day']}{' (est.)' if run.get('read_est') else ''}")
        state = f"{run.get('status_label') or ''} · {run.get('progress') or ''}".strip(" ·")
    else:
        state = ""
    if not when and tl:
        st = _ts(tl.get("start"))
        if st and st < now - timedelta(hours=24):
            when.append(f"planned start {_day(st)} (passed, not started)")
        elif st:
            when.append(f"starts {_day(st)}")
        if tl.get("decide_at"):
            when.append(f"decide {_day(tl['decide_at'])} (projected)")
    miss = [str(m) for m in (t.get("gate_missing") or []) if m]
    wait = t.get("next_action_label") or ""
    if miss:
        wait = f"{wait} ({'; '.join(miss)[:160]})" if wait else "; ".join(miss)[:160]
    return {**row, "kind": "test", "title": row["label"], "what": " · ".join(x for x in (row["cluster"], row["format"]) if x),
            "when": " · ".join(when) or "no date yet", "state": state, "waiting": wait}


def _planned_cards(now: datetime) -> list[dict]:
    at = _load("auto_tests.json", {}) or {}
    sw = {a.get("profile_id"): a for a in ((_load("setup_watch.json", {}) or {}).get("accounts") or []) if isinstance(a, dict)}
    out = []
    for pid, p in (at.get("planned") or {}).items():
        if not isinstance(p, dict):
            continue
        stage = p.get("stage") or "account_qualification"
        s = sw.get(pid) or {}
        if s.get("total"):
            prog = f"setup {int(s.get('done') or 0)} of {int(s['total'])} steps, day {int(s.get('day') or 0)} of 7"
        else:
            prog = f"{len(p.get('missing') or [])} launch-checklist items left"
        label = " ".join(x for x in (p.get("cluster_id"), p.get("cluster_label")) if x)
        out.append({"kind": "card", "id": f"plan:{pid}", "account": p.get("account") or pid, "profile_id": pid, "stage": stage,
                    "stage_label": STAGES.get(stage, stage), "title": p.get("account") or pid,
                    "what": label, "measures": MEASURES.get(stage, ""), "when": "starts when the launch checklist is done",
                    "state": prog, "waiting": "Elle + Rosie: finish the account setup", "since": p.get("since"), "link": None,
                    "usr": (p.get("usr") or {}).get("label")})
    out.sort(key=lambda r: str(r.get("since") or ""))
    return out


def _planned_plans(tl_view: dict, live_ids: set) -> list[dict]:
    out = []
    for i in (tl_view or {}).get("items") or []:
        if i.get("source") != "plan" or i.get("test_id") in live_ids:
            continue
        out.append({"kind": "plan", "id": i.get("id"), "account": i.get("account"), "stage": i.get("stage"),
                    "stage_label": i.get("stage_label"), "title": i.get("account") or i.get("title") or "Planned Test",
                    "what": i.get("title") or "", "measures": MEASURES.get(i.get("stage"), ""),
                    "when": " · ".join(x for x in (f"starts {_day(i.get('start'))}" if i.get("start") else "",
                                                   f"decide {_day(i.get('end'))}" if i.get("end") else "") if x) or "no date yet",
                    "state": "pencil plan (Test timeline)", "waiting": i.get("notes") or "", "link": {"href": "#tests", "label": "Test timeline"}})
    return out


def _next_batch(pt: dict) -> dict | None:
    rows = [i for i in (pt or {}).get("items") or [] if i.get("source") == "batch" and i.get("status") == "planned"]
    rows.sort(key=lambda i: str(i.get("start") or ""))
    if not rows:
        return None
    i = rows[0]
    b = i.get("batch") or {}
    flags = b.get("flags") or []
    return {"kind": "batch", "id": i.get("id"), "account": i.get("account"), "stage": "production", "stage_label": "Production batch",
            "title": f"{b.get('label') or i.get('title')} on {i.get('account') or 'the Production account'}",
            "what": f"{i.get('total') or '?'} Reels: {b.get('counts_text') or i.get('cluster') or ''}",
            "measures": "", "when": f"release {b.get('release_ict') or _when(i.get('start'))}", "state": i.get("progress") or "",
            "waiting": flags[0] if flags else "", "total": i.get("total"), "link": None}


def _by_label(by) -> str:
    """Who made the call, in plain words (Vincent 2026-11-08: "i wanna see test results and what decided")."""
    b = str(by or "").strip()
    low = b.lower()
    if not b:
        return "the system"
    if low.startswith(("owner", "vincent", "ceo")):
        return "You"
    if low.startswith(("coo", "elle")):
        return "Elle"
    if "auto" in low or "rule" in low:
        return "Autopilot rule"
    return b.split("(")[0].strip().replace("_", " ").title()[:40]


def _needs_you() -> dict:
    """Open Decisions (problems.json, owner ceo/coo) tied to a Test: test id -> {title, who, key}."""
    out = {}
    d = _load("problems.json", {}) or {}
    for p in (d.get("problems") if isinstance(d, dict) else d) or []:
        if p.get("status") in ("solved", "closed", "parked") or p.get("owner") not in ("ceo", "coo"):
            continue
        tid = (p.get("links") or {}).get("test_id")
        if tid:
            out[str(tid)] = {"title": str(p.get("title") or "")[:160], "who": "Vincent" if p.get("owner") == "ceo" else "Elle",
                             "key": p.get("id")}
    return out


def _result(t: dict, dec: dict | None, tests: list[dict], av_text: dict | None, net: dict | None) -> dict:
    row = _base(t)
    if dec:
        verdict, outcome = DEC.get(dec["value"], ("not_yet", dec["value"].replace("_", " ").capitalize()))
        at, by, basis = dec.get("at"), dec.get("by"), dec.get("basis")
    else:   # closed without a recorded decision (failed phase)
        verdict, outcome = "failing", "Closed" + (f": {t['phase_reason']}" if t.get("phase_reason") else "")
        at, by, basis = t.get("phase_at"), "", ""
    nxt = _next_test(t, tests)
    return {**row, "verdict": verdict, "verdict_word": VWORD[verdict], "outcome": outcome[:200], "at": at, "at_label": _day(at),
            "by": by, "basis": basis, "nums": _nums(t, None, net), "follow_on": (av_text or {}).get("text") or "",
            "next_test": nxt, "by_label": _by_label(by)}


def _decisions(ongoing: list, planned: list, results: list, tests: list, groups: dict, now: datetime) -> dict:
    """Results & decisions: what needs Vincent/Elle (an open Decision tied to a Test) and what is still undecided
    (read overdue / decision due), with who owes it. Vincent 2026-11-08: "and if it need me im confused"."""
    ny = _needs_you()
    rows = {str(r.get("id")): r for r in list(ongoing) + list(planned) + list(results) if r.get("id")}
    need = [{**v, "test_id": k, "label": (rows.get(k) or {}).get("label") or k,
             "stage_label": (rows.get(k) or {}).get("stage_label") or ""} for k, v in ny.items()]
    for r in list(ongoing) + list(planned) + list(results):
        if str(r.get("id")) in ny:
            r["needs_you"] = ny[str(r.get("id"))]
    pending, by_id = [], {str(t.get("id")): t for t in tests}
    for r in ongoing:   # only what is really late: a Reel under 72 h or a Test still inside its window is not "owed" by anyone
        t = by_id.get(str(r.get("id"))) or {}
        if r.get("stage") == "production":
            late = int(_n(((groups.get(r.get("id")) or {}).get("counts") or {}).get("awaiting_readings")) or 0)
            if late:
                pending.append({"id": r.get("id"), "label": r.get("label"), "stage_label": r.get("stage_label"), "owner": "Analyst", "what": "read",
                                "why": f"{late} Reel{'s' if late != 1 else ''} past 72 h with no read yet."})
            continue
        decide = _ts(t.get("decide_at"))
        if not decide or now <= decide:
            continue
        rows, size = int(_n(_read(t).get("rows")) or 0), int(_n(_read(t).get("sample_size") or t.get("total")) or 0)
        owner = "Analyst" if size and rows < size else "Strategist"
        pending.append({"id": r.get("id"), "label": r.get("label"), "stage_label": r.get("stage_label"), "owner": owner,
                        "what": "read" if owner == "Analyst" else "decision",
                        "why": f"Was due {_when(decide)}; {rows} of {size or '?'} Reels read."})
    return {"need_you": need, "pending": pending}


def _production(state: dict, tests: list, now: datetime) -> list:
    """Production Reel stats per cluster (core/prod_stats.py), named like every other Test row."""
    try:
        import prod_stats as PS
        rows = PS.build(state, now)
    except Exception as exc:  # noqa: BLE001  the stats never take the Tests section down
        print("tests_report: prod_stats failed:", exc, file=sys.stderr)
        rows = []
    try:   # carousel Production lanes, in the same shape (core/carousel_flow.production_stats)
        import carousel_flow as CF
        rows = rows + CF.production_stats(now)
    except Exception as exc:  # noqa: BLE001
        print("tests_report: carousel stats failed:", exc, file=sys.stderr)
    by_id = {str(t.get("id")): t for t in tests}
    for p in rows:
        t = next((by_id[str(i)] for i in p.get("test_ids") or [] if str(i) in by_id), None)
        if t:
            b = _base(t)
            p.update(id=t["id"], label=b.get("label"), stage_label=b.get("stage_label"), link=b.get("link"))
    return rows


# ------------------------------------------------------------------------------------------------ build
def build(state: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    tests = [t for t in (state or {}).get("tests") or [] if isinstance(t, dict) and t.get("id")]
    try:   # the readable Test names the whole dashboard shows (core/reel_factory.labels, = GET /api/test-labels)
        import reel_factory as RF
        lab = RF.labels()
        _NAMES.update(labels=lab.get("labels") or {}, status=lab.get("status") or {})
    except Exception:  # noqa: BLE001  names fall back to "account · stage"
        pass
    groups = {}
    for g in ((state or {}).get("production_health") or {}).get("groups") or []:
        for tid in g.get("production_test_ids") or []:
            groups[tid] = g
    try:
        import test_timeline as TL
        tl_view = TL.view()
    except Exception:  # noqa: BLE001  planned dates fall back to "no date yet"
        tl_view = {}
    tl_by = {i.get("test_id"): i for i in tl_view.get("items") or [] if i.get("source") == "test"}
    try:
        import production_timeline as PT
        pt = PT.view()
    except Exception:  # noqa: BLE001
        pt = {}
    runs = {i.get("run_id"): i for i in (pt or {}).get("items") or [] if i.get("source") == "production"}
    av = (_load("auto_verdict.json", {}) or {}).get("tests") or {}
    nets = _nets()
    try:
        import auto_verdict as AV
        fo = AV.follow_on_text
    except Exception:  # noqa: BLE001
        fo = lambda tid: ({"text": (av.get(tid) or {}).get("text")} if (av.get(tid) or {}).get("text") else None)

    ongoing, planned, results, older = [], [], [], []
    decided_open = 0   # Tests the board still lists as In progress although decided (their account's stage record)
    cut = now - timedelta(days=WINDOW_DAYS)
    for t in tests:
        tid, stage, phase = t["id"], t.get("stage") or "", t.get("phase") or ""
        if phase == "archived":
            continue
        dec = _decision(t, av.get(tid))
        if stage == "production":
            if phase == "in_progress":
                ongoing.append(_ongoing(t, groups.get(tid), runs.get(tid), nets.get(tid), now))
            elif phase in ("planned", "ready"):
                planned.append(_planned_test(t, tl_by.get(tid), runs.get(tid)))
            elif phase == "failed":
                r = _result(t, None, tests, fo(tid), nets.get(tid))
                (results if (_ts(r["at"]) or now) >= cut else older).append(r)
            continue
        if dec or phase == "failed":
            decided_open += phase == "in_progress"
            r = _result(t, dec, tests, fo(tid), nets.get(tid))
            (results if (_ts(r["at"]) or now) >= cut else older).append(r)
        elif phase == "in_progress":
            ongoing.append(_ongoing(t, None, None, nets.get(tid), now))
        elif phase in ("planned", "ready"):
            planned.append(_planned_test(t, tl_by.get(tid), None))
    planned += _planned_plans(tl_view, {t["id"] for t in tests})
    planned += _planned_cards(now)
    nb = _next_batch(pt)
    if nb:
        planned.append(nb)
    rank = {"failing": 0, "not_yet": 1, "working": 2}
    ongoing.sort(key=lambda r: (rank.get(r["verdict"], 1), str(r.get("id"))))
    order = {"test": 0, "plan": 1, "card": 2, "batch": 3}
    planned.sort(key=lambda r: order.get(r.get("kind"), 9))
    results.sort(key=lambda r: str(_ts(r.get("at")) or ""), reverse=True)
    older.sort(key=lambda r: str(_ts(r.get("at")) or ""), reverse=True)
    phases = ((state or {}).get("test_summary") or {}).get("phases") or {}
    counts = {"ongoing": len(ongoing), "planned": len(planned), "results": len(results), "older": len(older),
              "working": sum(1 for r in ongoing if r["verdict"] == "working"),
              "not_yet": sum(1 for r in ongoing if r["verdict"] == "not_yet"),
              "failing": sum(1 for r in ongoing if r["verdict"] == "failing")}
    return {"v": 1, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": _when(now) + " ICT", "window_days": WINDOW_DAYS,
            "state_at": (state or {}).get("generated_at"), "counts": counts,
            "tests_tab": {"in_progress": phases.get("in_progress", 0), "in_progress_decided": decided_open,
                          "preparing": phases.get("planned", 0),
                          "ready": phases.get("ready", 0), "failed": phases.get("failed", 0),
                          "declared": ((state or {}).get("test_summary") or {}).get("declared")},
            "ongoing": ongoing, "planned": planned, "results": results, "decisions": _decisions(ongoing, planned, results, tests, groups, now), "production": _production(state, tests, now),
            "older": [{k: r.get(k) for k in ("id", "label", "account", "stage_label", "outcome", "verdict", "verdict_word", "at", "at_label", "link")}
                      for r in older[:14]],
            "links": {"tests": "#tests", "calendar": "#calendar"},
            "rule": ("Ongoing = Tests posting or reading, and Production runs; Planned = Tests not posting yet, Qualification cards "
                     "waiting for an account's checklist, the next Production batch; Results = decided or closed in the last "
                     f"{WINDOW_DAYS} days. Numbers are the Tests tab's own."),
            "words": WORDS}


def cached(get_state, ttl: int = TTL, stale: int = 900) -> dict:
    """The route's entry: one build a minute for everyone (single-flight). An answer older than ttl but younger than `stale` is
    returned at once while ONE background thread rebuilds it (the request never waits on the operating state again);
    get_state() returns the dashboard's shared operating state (cached itself)."""
    hit = _MEMO.get("r")
    age = time.time() - hit[0] if hit else None
    if hit and age < ttl:
        return hit[1]
    if hit and age < stale:
        if _BUILD.acquire(blocking=False):
            def _bg():
                try:
                    rep = build(get_state())
                    with _LOCK:
                        _MEMO["r"] = (time.time(), rep)
                except Exception as exc:  # noqa: BLE001  the last answer stays; the next caller tries again
                    print(f"tests_report refresh failed: {type(exc).__name__}: {str(exc)[:160]}", file=sys.stderr)
                finally:
                    _BUILD.release()
            threading.Thread(target=_bg, daemon=True, name="tests-report-refresh").start()
        return hit[1]
    with _BUILD:
        hit = _MEMO.get("r")
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        rep = build(get_state())
        with _LOCK:
            _MEMO["r"] = (time.time(), rep)
        return rep


def main(argv=None) -> int:
    try:
        import os_cache as OC
        state = OC.build()
    except ImportError:
        import operating_state as O
        state = O.build()
    print(json.dumps(build(state), indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
