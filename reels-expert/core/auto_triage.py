"""v230 auto-triage for "Needs you" (task_v230; Vincent 2026-10-29 07:05 ICT "4) only edge case for us like blocker and physical
thing make it all autopilot at this poimt i dont wanma chase you ... only edge csse stop makinf me approve everything make
custom rules if needed").

Runs hourly after the autopilot tick (reels-auto-triage.timer, :40, root). Cheap: no model calls, file reads only.
Policy (the custom rule set): state/auto_approve_policy.json (versioned, with Vincent's words). Audit: one line per step in
state/auto_triage_audit.jsonl (problems.audit). State: state/auto_triage.json (run log, recheck cards, decision cards).
Steps:
  1 DEDUPE    open bot questions: same bot + same ask (fingerprint, sibling accounts FB1/FB2/FB3, similar text) -> the first
              stays, the others are 'merged' into it (shown as "also"), never a new number.            rule A1
  2 CLOSE     an open question hole.fm already answered: a Test decision recorded after it was asked (retest/decide asks), an
              answered/done question with the same ask, or a live setting that already decides it (free Analyst reads run
              automatically: reel_observation.backend = grok, v186). Closed with the record cited.     rules A2 / A4
  3 ROUTE     bot work on a CEO card (routine check-ins, Pixel read cards, research, FYI notices, covered reads) -> the owning
              bot; account / phone / warm-up / login work -> COO (Elle). Owner field only, with a note. rule A3
  4 PROBLEMS  every remaining owner decision (open questions, CEO decision cards) and every account / phone alert (COO, ALERT
              FOR ELLE on locks) is one problem on the Problems list (problems.log, never twice; an existing card is reused).
              A problem whose source closed is solved with the source cited.
  5 EXPIRE    72 h with no owner action -> a re-check card for the bot that asked (close it or bump once with fresh evidence);
              another 72 h -> parked (visible, not counted) and listed on the daily decision card.      rule A5
  6 BATCH     one daily decision card per owner listing the open + parked decisions (the existing Thu 10:00 ICT decision
              block is the first CEO instance); each decision keeps its own dated card = its Calendar event.  rule A6
Never: answers an owner decision, changes rule values / caps / switches / mappings / logins / Brand Core / Stories hold /
carousel switch, spends, posts, or messages fans. Ambiguous asks stay with the owner.
CLI: python3 core/auto_triage.py run [--dry] | status"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import problems as PB  # noqa: E402

STATE = ROOT / "state"
TRIAGE = STATE / "auto_triage.json"
AL_STATUS = STATE / "autoloop.json"
AL_LOCK = STATE / ".autoloop.lock"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
ACTOR = "auto_triage"
RID = "v230-tri-"
BOT_OWNER = {"chief of staff": "chief", "chief": "chief", "strategist": "strategist", "producer": "producer",
             "publisher": "publisher", "analyst": "analyst", "growth": "growth", "image producer": "producer",
             "story maker": "producer", "warmup": "coo", "warm-up": "coo"}
ADOPTED_DECISION_CARDS = {"2026-10-29": "wp_dc775cb4798e2f3c71241174"}   # the Thu 10:00 ICT decision block (first instance)
RITUAL = re.compile(r"^(decision block|sign off|weekly sign-off|decisions today)", re.I)
# A3 routes: title pattern -> owner, why
ROUTES = [
    (re.compile(r"^routine check-in:.*story", re.I), "producer", "routine check-in (Story Maker runs on the Producer seat)"),
    (re.compile(r"^routine check-in:", re.I), None, "routine check-in belongs to the bot that runs it"),
    (re.compile(r"pixel screenshots?|pixel read|phone read", re.I), "analyst", "Pixel read card = reader / Analyst work"),
    (re.compile(r"\[owner:\s*elle\]|set ?up (new )?accounts?|set up account|warm-?up|adspower trial|replace account", re.I), "coo",
     "physical account work = COO (Elle)"),
    (re.compile(r"^find creators|^research", re.I), "strategist", "research = Strategist routine"),
    (re.compile(r"upgrade live|\(v\d+\):|now live", re.I), "chief", "FYI notice: the Chief of Staff tells Vincent in the brief"),
    (re.compile(r"free variables read", re.I), "analyst", "free Analyst read at US$0 runs automatically (rule A4)"),
]


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now(ICT).date().isoformat()


def _ts(v):
    return PB._ts(v)


def _age_h(v) -> float:
    d = _ts(v)
    return (datetime.now(UTC) - d).total_seconds() / 3600 if d else 0.0


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _save_al(st: dict) -> None:
    import autoloop as AL
    AL._save(AL_STATUS, st)


def _save_state(s: dict) -> None:
    tmp = TRIAGE.with_name("auto_triage.json.tmp")
    tmp.write_text(json.dumps(s, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.chmod(tmp, 0o640)
    os.replace(tmp, TRIAGE)


def _apply(WP, action, **kw):
    for attempt in range(4):
        try:
            return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 3:
                continue
            raise


def _bot(raised_by) -> str | None:
    return BOT_OWNER.get(str(raised_by or "").strip().lower())


def _decision(test_id):
    import state as S
    try:
        c = S.get_campaign(test_id) or {}
    except Exception:  # noqa: BLE001
        return None
    d = (c.get("qualification_read") or {}).get("decision")
    return d if isinstance(d, dict) and d.get("value") else None


_RETEST = re.compile(r"\b(retest|re-test|decide|decision|scale|kill|retire|replace|pass|fail)\b", re.I)


def covered_rule(q: str):
    """A4: a live setting already decides this ask. Returns (rule text, evidence) or None."""
    if re.search(r"free variables read|variables read|observe|observation read|analyst read", q, re.I) and re.search(r"\bfree\b|us\$ ?0|\$0", q, re.I):
        try:
            import reel_observation as RO
            if RO.auto_reads():
                return ("A4 free Analyst reads run automatically (Vincent rule 2, v186)",
                        "config reel_observation.backend = grok (reel_observation.auto_reads() true): marketing_reel_observe_request needs no owner words")
        except Exception:  # noqa: BLE001
            return None
    return None


# ---------------------------------------------------------------- steps
def step_exceptions(st: dict, dry: bool, rep: dict) -> None:
    """1 DEDUPE + 2 CLOSE on the open numbered questions (state/autoloop.json, under the autoloop lock)."""
    ex = st.get("exceptions") or {}
    open_ = sorted([e for e in ex.values() if isinstance(e, dict) and e.get("status") == "open"], key=lambda e: int(e.get("n") or 0))
    keep: list = []
    for e in open_:
        if e.get("code") != "BOT_QUESTION":
            keep.append(e)
            continue
        q = str(e.get("question") or "")
        twin = next((k for k in keep if k.get("code") == "BOT_QUESTION" and k.get("raised_by") == e.get("raised_by")
                     and (PB.sibling_key(k.get("raised_by"), k.get("question"), k.get("options")) == PB.sibling_key(e.get("raised_by"), q, e.get("options"))
                          or PB.similar(k.get("question"), q))), None)
        if twin:
            rep["dedupe"].append((e["n"], twin["n"]))
            if not dry:
                before = {"status": e["status"]}
                e.update(status="merged", into=twin["n"], merged_at=_now(), merged_by=f"{ACTOR} (policy {PB.policy().get('version')}, rule A1)")
                twin.setdefault("also", []).append({"n": e["n"], "account": e.get("account"), "question": q[:200]})
                PB.audit("dedupe", f"Q{e['n']}", "A1", f"same ask as Q{twin['n']} from {e.get('raised_by')} (sibling/similar)", ACTOR,
                         before, {"status": "merged", "into": twin["n"]})
            continue
        keep.append(e)
    answered = [e for e in ex.values() if isinstance(e, dict) and e.get("status") in ("answered", "done") and e.get("answered_by", "").startswith("owner")]
    for e in keep:
        if e.get("status") != "open":
            continue
        q, since = str(e.get("question") or ""), e.get("since")
        cite = None
        tids = [t for t in re.split(r"[,\s]+", str(e.get("test_id") or "")) if t.startswith("camp_")]
        if tids and _RETEST.search(q):
            for t in tids:
                d = _decision(t)
                if d and str(d.get("at") or "") > str(since or ""):
                    cite = ("A2", f"{t} decision {d['value']} by {d.get('by')} at {d.get('at')} (qualification_read.decision)")
        if not cite:
            twin = next((a for a in answered if a is not e and a.get("raised_by") == e.get("raised_by") and PB.similar(a.get("question"), q)
                         and str(a.get("answered_at") or "") >= str(since or "")), None)
            if twin:
                cite = ("A2", f"answered as Q{twin['n']} by {twin.get('answered_by')} at {twin.get('answered_at')}: {str(twin.get('answer'))[:160]}")
        if not cite:
            cov = covered_rule(q)
            if cov:
                cite = ("A4", f"{cov[0]}; {cov[1]}")
        if not cite:
            continue
        rep["closed"].append((e["n"], cite[0]))
        if dry:
            continue
        before = {"status": "open"}
        e.update(status="resolved", resolved_at=_now(), resolution="auto_triage",
                 resolved_by=f"{ACTOR} (policy {PB.policy().get('version')}, rule {cite[0]})", resolution_evidence=cite[1][:500])
        PB.audit("auto_close", f"Q{e['n']}", cite[0], cite[1], ACTOR, before, {"status": "resolved"},
                 note="closed from a hole.fm record, not an owner answer")
        b = _bot(e.get("raised_by"))
        if cite[0] == "A4" and b:
            rep["route_tasks"].append({"owner": b, "title": f"Do it (covered by rule): {q[:150]}",
                                       "details": f"Q{e['n']} closed by auto-triage: {cite[1]}. Run it inside the current rules and caps "
                                                  f"(US$0), owner_instruction = 'policy {PB.policy().get('version')} rule A4: {PB.OWNER_V230}'.",
                                       "key": f"do-q{e['n']}", "test_id": tids[0] if len(tids) == 1 else None})


def step_cards(dry: bool, rep: dict, WP) -> list:
    """3 ROUTE bot work off CEO cards. Returns the open CEO/COO decision cards left (for step 4)."""
    tasks = WP.view(include_all=True).get("all_tasks") or []
    left = []
    for t in tasks:
        if t.get("status") in ("done", "cancelled") or t.get("owner") not in ("ceo", "you"):
            continue
        title = str(t.get("title") or "")
        if title.upper().startswith("NO ACTION") or RITUAL.match(title):
            continue
        if str(t.get("source_key") or "").startswith("manual:dayplan-"):
            continue   # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): day-plan blocks are the plan, not Problems (they came back as COS rewrites)
        if not str(t.get("source_key") or "").startswith("manual:") and t.get("kind") not in ("account_setup", "custom"):
            continue   # Test / goal work cards: the Test pages carry them, not an owner decision
        route = next(((o, why) for rx, o, why in ROUTES if rx.search(title)), None)
        if route and route[0] != "coo" and PB.classify(title)["rule"] in ("E3", "E4", "E6", "E7", "E8"):
            route = None   # off-limits asks (mapping, rule value, money, Brand Core, fans) stay with the owner
        if route:
            owner, why = route
            if owner is None:   # routine check-in: the bot named in its request id
                m = re.search(r"grok-([a-z_]+)-", " ".join(str(h.get("request_id") or "") for h in t.get("history") or []))
                owner = m.group(1) if m and m.group(1) in BOT_OWNER.values() else "chief"
            rep["routed"].append((t["id"], t.get("owner"), owner))
            if not dry:
                n_prev = sum(1 for h in t.get("history") or [] if str(h.get("request_id") or "").startswith(f"{RID}route-{t['id']}"))
                try:   # v240: the problem follows a COO route (else problem_links moves the card back); fresh id per re-route
                    if owner == "coo":
                        for p in PB.find_by(weekly_task_id=t["id"]):
                            if p.get("status") in ("open", "parked") and p.get("owner") != "coo":
                                PB.update(p["id"], action="reassign", owner="coo", by=ACTOR, note=f"v240: card routed to COO ({why})")
                    _apply(WP, "update", task_id=t["id"], patch={"owner": owner},
                           request_id=f"{RID}route-{t['id']}" + (f"-{owner}-{n_prev}" if n_prev else ""),
                           reason=f"v230 auto-triage A3 ({why}); policy {PB.policy().get('version')}; {PB.OWNER_V230}")
                    PB.audit("route", t["id"], "A3", why, ACTOR, {"owner": t.get("owner")}, {"owner": owner}, note=title[:160])
                except Exception as exc:  # noqa: BLE001   one bad card never stops the rest
                    rep["errors"].append(f"route {t['id']}: {type(exc).__name__}: {str(exc)[:160]}")
            continue
        left.append(t)
    return left


def _similar_card(q: str, cards: list):
    import dash_v2 as D2
    return next((c for c in cards if D2._similar(q, c.get("title"))), None)


def step_problems(st: dict, cards: list, dry: bool, rep: dict) -> None:
    """4 one problem per owner decision / account alert; solve problems whose source closed."""
    ex = st.get("exceptions") or {}
    used_cards = set()
    for e in sorted([e for e in ex.values() if isinstance(e, dict) and e.get("status") == "open"], key=lambda e: int(e.get("n") or 0)):
        q = re.sub(r"\s+", " ", str(e.get("question") or e.get("code") or ""))
        cls = PB.classify(q, e.get("code") or "")
        owner = "coo" if cls["kind"] == "lock" else "ceo"   # a question to Vincent stays his unless it is a lock
        card = _similar_card(q, [c for c in cards if c["id"] not in used_cards])
        if card:
            used_cards.add(card["id"])
        lines = [f"{a.get('account') or 'Q' + str(a.get('n'))}: Q{a.get('n')}" for a in e.get("also") or []]
        rep["problems"].append(("ex", e["n"], owner, cls["rule"]))
        if dry:
            continue
        r = PB.log(title=q[:240], owner=owner, raised_by=e.get("raised_by") or "Autopilot planner", kind=cls["kind"],
                   details=f"Q{e['n']} ({e.get('code')}). {str(e.get('why') or '')[:1500]}", asks_for=e.get("options") or [],
                   recommendation=str(e.get("recommendation") or ""), key=f"ex:{e['n']}", actor=ACTOR,
                   links={"exception_n": e["n"], "exception_id": e.get("id"), "test_id": e.get("test_id") if e.get("test_id") not in ("-", None) else None,
                          "profile_id": e.get("account"), "weekly_task_id": card["id"] if card else None},
                   account_line=(f"{e.get('account')}: Q{e['n']}" if lines else None))
        p = r["problem"]
        if not r.get("existing") and lines:
            with PB._Locked():
                d = PB._read()
                x = PB._find(d, p["id"])
                x["lines"] = (x.get("lines") or []) + lines
                x["count"] = 1 + len(lines)
                PB._write(d)
        _backdate(p["id"], e.get("since"))
    own_cards = {(p.get("links") or {}).get("weekly_task_id") for p in PB._read()["problems"]} - {None}   # v240
    for c in cards:
        if c["id"] in used_cards or c["id"] in own_cards:
            continue
        cls = PB.classify(c.get("title") or "")
        rep["problems"].append(("card", c["id"], "ceo", cls["rule"]))
        if dry:
            continue
        r = PB.log(title=re.sub(r"^(needs vincent|decide)\s*:\s*", "", str(c.get("title")), flags=re.I)[:240], owner="ceo",
                   raised_by=_card_asker(c), kind=cls["kind"], details=str(c.get("details") or "")[:2000], key=f"card:{c['id']}",
                   actor=ACTOR, links={"weekly_task_id": c["id"], "test_id": (c.get("links") or {}).get("test_id")}, due=c.get("scheduled_date"))
        _backdate(r["problem"]["id"], c.get("created_at"))
    # account / phone alerts -> COO
    for a in account_alerts():
        rep["problems"].append(("acct", a["key"], "coo", a["rule"]))
        if dry:
            continue
        r = PB.log(title=a["title"], owner="coo", raised_by=a["by"], kind=a["kind"], details=a["details"], key=a["key"], actor=ACTOR,
                   links={"profile_id": a.get("profile_id")}, severity="high" if a["kind"] == "lock" else "normal")
        if a["kind"] == "lock" and not r["problem"].get("alert"):
            with PB._Locked():
                d = PB._read()
                PB._find(d, r["problem"]["id"])["alert"] = "ALERT FOR ELLE"
                PB._write(d)
    # solve problems whose source closed
    live_alert_keys = {a["key"] for a in account_alerts()}
    for p in PB._read()["problems"]:
        if p["status"] == "solved":
            continue
        k = str(p.get("key") or "")
        note = None
        if k.startswith("ex:"):
            e = next((x for x in ex.values() if isinstance(x, dict) and str(x.get("n")) == k[3:]), None)
            if e and e.get("status") != "open":
                note = (f"Q{e['n']} {e.get('status')}" + (f" by {e.get('answered_by') or e.get('resolved_by') or e.get('merged_by')}" ) +
                        (f": {str(e.get('answer'))[:300]}" if e.get("answer") else "") +
                        (f" ({e.get('resolution_evidence')})" if e.get("resolution_evidence") else "") +
                        (f" (merged into Q{e.get('into')})" if e.get("into") else ""))
        elif k.startswith("acct:") and k not in live_alert_keys:
            note = "the account / phone alert cleared in hole.fm (flag gone from the latest read)"
        if note:
            rep["solved"].append((p["id"], k))
            if not dry:
                PB.update(p["id"], action="solve", by=ACTOR, note=note)
                PB.audit("auto_close", p["id"], "A2", note, ACTOR, {"status": p["status"]}, {"status": "solved"})


def _card_asker(c) -> str:
    """Who made the card, in words (from its first request id)."""
    rid = str(((c.get("history") or [{}])[0]).get("request_id") or "")
    m = re.match(r"grok-([a-z_]+)-", rid)
    if m:
        return {"chief": "Chief of Staff"}.get(m.group(1), m.group(1).replace("_", " ").title())
    for pre, who in (("cos-", "Chief of Staff"), ("wk-plan", "Chief of Staff"), ("chief-", "Chief of Staff"), ("v226-loop", "Open-loops check"),
                     ("v227-sysmap", "System map"), ("v225", "Desire check"), ("autoloop", "Autopilot planner")):
        if rid.startswith(pre):
            return who
    return "Board card"


def _backdate(pid, at):
    """A migrated problem keeps the age of its source (the 72 h clock counts from when it was first asked)."""
    if not at:
        return
    with PB._Locked():
        d = PB._read()
        p = PB._find(d, pid)
        t = PB._ts(at) if at else None
        if t and (t.year < 2000 or (p and PB._ts(p.get("created_at")) and t < PB._ts(p["created_at"]))):
            t = None   # coder 2026-11-06: epoch / missing / older-than-problem source time -> fall back to the problem own created_at
        if p and not p.get("source_at") and t:
            p["source_at"] = PB._ts(at).strftime("%Y-%m-%dT%H:%M:%SZ") if PB._ts(at) else None
            PB._write(d)


def phone_alert_accounts() -> dict:
    """v241: account id -> '@handle' for accounts a phone alert may name: in accounts.json, not retired / archived / discarded.
    The handle comes from the registry, never from the alert row (a test fixture once posted account 'acct', handle 'h')."""
    d = _load(STATE / "accounts.json", {})
    out = {}
    for p in d.get("profiles") or []:
        if not isinstance(p, dict) or not p.get("id") or p.get("retired") or p.get("archived") or p.get("discarded"):
            continue
        h = p.get("ig_handle") or p.get("handle")
        out[p["id"]] = ("@" + str(h).lstrip("@")) if h else str(p.get("label") or p["id"])
    return out


def account_alerts() -> list:
    """Account flags (disabled / action blocked / checkpoint) and phone-reader alerts -> COO items (from the dash cache)."""
    out = []
    C = _load(STATE / "dash_cache.json", {})
    H = C.get("handles") or {}
    for a in C.get("accounts") or []:
        v = str(a.get("value") or "")
        flags = [f for f in a.get("flags") or [] if f in ("restricted", "action_blocked", "disabled", "suspended", "checkpoint")]
        if v in ("restricted", "action_blocked", "disabled", "suspended", "checkpoint", "locked", "login") or flags:
            word = v if v not in ("", "None") else flags[0]
            h = H.get(a.get("profile_id")) or "an account"
            lock = word in ("checkpoint", "locked", "disabled", "suspended", "restricted", "action_blocked")
            out.append({"key": f"acct:{a.get('profile_id')}:{word}", "title": f"{h} shows “{word}”: check it on the phone / app",
                        "kind": "lock" if lock else "physical", "rule": "E5" if lock else "E2", "by": "Account tracking",
                        "profile_id": a.get("profile_id"), "details": "Only Elle has the logins. Nothing on the account changes until she checks it."})
    ing = _load(STATE / "pixel_reader_ingest.json", {})
    known = phone_alert_accounts()
    for a in ing.get("alerts_today") or []:
        h = known.get(str(a.get("account")))
        if not h:                                   # v241: unknown / retired account (e.g. the test fixture "acct" / "@h"): never an alert
            continue
        out.append({"key": f"acct:{a.get('account')}:phone:{str(a.get('phrase'))[:30]}", "title": f"{h}: the phone saw “{a.get('phrase')}”",
                    "kind": "lock", "rule": "E5", "by": "Phone reader", "profile_id": a.get("account"),
                    "details": "The reader never taps a checkpoint; Elle checks it on the phone."})
    return out


def step_expiry(s: dict, dry: bool, rep: dict, WP) -> None:
    """5 72 h re-check by the asking bot (once), then park after another 72 h."""
    for p in PB._read()["problems"]:
        if p["status"] != "open" or (p["owner"] == "coo" and p["kind"] == "lock"):   # locks wait for Elle, no bot re-check
            continue
        owner_act = any(h.get("action") in ("answer", "reassign", "snooze") and h.get("by") not in (ACTOR, "problem_links") for h in p.get("history") or [])
        if owner_act or (p.get("due") and p["due"] > _today()):
            continue
        start = p.get("source_at") or p["created_at"]
        _s, _c = _ts(start), _ts(p["created_at"])
        if not _s or _s.year < 2000 or (_c and _s < _c):   # coder 2026-11-06: bad source_at (epoch / before the problem) -> use created_at
            start = p["created_at"]
        rc = (s.setdefault("rechecks", {})).get(p["id"])
        if not rc and _age_h(start) >= 72:
            bot = _bot(p.get("raised_by")) or "chief"
            rep["recheck"].append((p["id"], bot))
            if dry:
                continue
            title = f"Re-check (72 h, no answer): {p['title'][:150]}"
            det = (f"Problem {p['id']} has waited {int(_age_h(start))} h for {PB.OWNER_LABEL.get(p['owner'])}. Policy A5: check whether it still "
                   f"applies. If hole.fm already answers it or it no longer applies: problems_update solve with the record id. If it still applies: "
                   f"problems_update bump ONCE with fresh evidence (it stays in the owner's Inbox). With no answer 72 h later it parks and goes "
                   f"on the daily decision card. ({PB.OWNER_V230})")
            try:
                r = _apply(WP, "create", patch={"kind": "custom", "owner": bot, "title": title, "details": det, "scheduled_date": _today(), "links": {}},
                           request_id=f"{RID}recheck-{p['id']}", reason="v230 auto-triage A5 72 h re-check")
                cid = r["task"]["id"]
            except WP.WorkPlanningError as exc:
                cid = WP._source_id("manual:" + f"{RID}recheck-{p['id']}") if getattr(exc, "code", "") == "request_conflict" else None
            s["rechecks"][p["id"]] = {"at": _now(), "card": cid, "bot": bot}
            PB.audit("expire_recheck", p["id"], "A5", f"{int(_age_h(start))} h with no owner action", ACTOR, None, {"recheck_card": cid, "bot": bot})
        elif rc and _age_h(p.get("bumped_at") or rc["at"]) >= 72:
            rep["parked"].append(p["id"])
            if not dry:
                PB.update(p["id"], action="park", by=ACTOR, note="A5: 72 h after the re-check with no owner answer")
                PB.audit("park", p["id"], "A5", "second 72 h with no owner answer", ACTOR, {"status": "open"}, {"status": "parked"})


def step_decision_cards(s: dict, dry: bool, rep: dict, WP) -> None:
    """6 one daily decision card per owner (open + parked decisions); yesterday's auto card rolls into today's."""
    # R-ONE-SCHEDULER (Vincent 2026-11-07 ~23:50 ICT "Yes please remove any legacy shit"): OFF. Decisions live only in HoleBot
    # Decisions and the Morning Report; the Day Planner is the only automatic writer to Vincent's and Elle's calendar / Self list.
    return
    today = _today()
    dc = s.setdefault("decision_cards", {})
    ps = PB._read()["problems"]
    board = {t["id"]: t for t in WP.view(include_all=True).get("all_tasks") or []}
    for owner in ("ceo", "coo"):
        import needs_you as NY   # v234: vague asks are not shown to Vincent / Elle (they went back to their raiser)
        items = [p for p in ps if p["owner"] == owner and p["status"] in ("open", "parked") and not NY.missing(p)]
        k = f"{owner}:{today}"
        if k in dc or not items:
            continue
        adopted = ADOPTED_DECISION_CARDS.get(today) if owner == "ceo" else None
        lines = [f"{i}) {p['title'][:140]} [{p['id']}{', parked' if p['status'] == 'parked' else ''}; asked by {p.get('raised_by')}]"
                 + (f" options: {' | '.join(p.get('asks_for') or [])}"[:220] if p.get("asks_for") else "") for i, p in enumerate(items, 1)]
        rep["decision_cards"].append((owner, adopted or "new", len(items)))
        if dry:
            continue
        if adopted and adopted in board:
            dc[k] = {"card": adopted, "adopted": True, "problems": [p["id"] for p in items], "at": _now()}
            PB.audit("decision_card", adopted, "A6", f"adopted the Thu 10:00 ICT decision block as the {owner.upper()} card for {today}", ACTOR,
                     None, {"problems": len(items)})
            continue
        who = "Vincent" if owner == "ceo" else "Elle"
        det = (f"One list of the decisions only {who} can make today (policy {PB.policy().get('version')}, A6). Each has its own dated card"
               f" = its Calendar event; answer each in the dashboard Inbox (Conquer) or tell the Chief of Staff.\n" + "\n".join(lines))[:7800]
        r = _apply(WP, "create", patch={"kind": "custom", "owner": owner, "scheduled_date": today, "links": {},
                                        "title": f"Decisions today ({'CEO' if owner == 'ceo' else 'COO'}, {today}): {len(items)}", "details": det},
                   request_id=f"{RID}dc-{owner}-{today}", reason="v230 auto-triage A6 daily decision card")
        dc[k] = {"card": r["task"]["id"], "problems": [p["id"] for p in items], "at": _now()}
        PB.audit("decision_card", r["task"]["id"], "A6", f"{len(items)} decisions for {owner.upper()} on {today}", ACTOR, None, {"card": r["task"]["id"]})
        for ok, v in list(dc.items()):   # yesterday's auto card rolls into today's
            if ok.startswith(owner + ":") and ok != k and not v.get("adopted") and not v.get("rolled"):
                t = board.get(v["card"])
                if t and t.get("status") not in ("done", "cancelled"):
                    _apply(WP, "status", task_id=v["card"], patch={"status": "done", "done_evidence": f"Rolled into today's card {r['task']['id']}"},
                           request_id=f"{RID}dc-roll-{v['card']}", reason="v230 A6 roll")
                v["rolled"] = r["task"]["id"]


def step_route_tasks(s: dict, rep: dict, dry: bool, WP) -> None:
    import dash_v2 as D2
    board = [x for x in WP.view(include_all=True).get("all_tasks") or [] if x.get("status") not in ("done", "cancelled")]
    for t in rep["route_tasks"]:
        if dry or t["key"] in s.setdefault("route_cards", {}):
            continue
        same = next((x for x in board if x.get("owner") == t["owner"] and D2._similar(t["title"], x.get("title"))), None)
        if same:   # the bot already has this card (e.g. the CEO card just routed to it): no second card
            s["route_cards"][t["key"]] = same["id"]
            continue
        r = _apply(WP, "create", patch={"kind": "custom", "owner": t["owner"], "title": t["title"][:200], "details": t["details"][:7800],
                                        "scheduled_date": _today(), "links": {"test_id": t["test_id"]} if t.get("test_id") else {}},
                   request_id=f"{RID}{t['key']}", reason="v230 auto-triage A4: routed to the owning bot")
        s["route_cards"][t["key"]] = r["task"]["id"]
        PB.audit("route", r["task"]["id"], "A4", t["details"][:300], ACTOR, None, {"owner": t["owner"]})


def run(dry: bool = False) -> dict:
    import work_planning as WP
    rep = {"at": _now(), "dry": dry, "policy": PB.policy().get("version"), "dedupe": [], "closed": [], "routed": [], "problems": [],
           "solved": [], "recheck": [], "parked": [], "decision_cards": [], "route_tasks": [], "errors": []}
    if not PB.policy().get("version"):
        rep["errors"].append("policy file missing: state/auto_approve_policy.json")
        return rep
    s = _load(TRIAGE, {"runs": []})
    AL_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with AL_LOCK.open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        st = _load(AL_STATUS, {"exceptions": {}})
        try:
            step_exceptions(st, dry, rep)
        except Exception as exc:  # noqa: BLE001
            rep["errors"].append(f"exceptions: {type(exc).__name__}: {str(exc)[:200]}")
        if not dry and (rep["dedupe"] or rep["closed"]):
            _save_al(st)
    try:
        left = step_cards(dry, rep, WP)
    except Exception as exc:  # noqa: BLE001
        left = []
        rep["errors"].append(f"cards: {type(exc).__name__}: {str(exc)[:200]}")
    try:   # v240 S6: auto-close problems whose condition is resolved (records only: wake ok after a refused key, endpoint set)
        import inbox_hygiene as IH
        rep["auto_closed"] = IH.resolve(dry)
    except Exception as exc:  # noqa: BLE001
        rep["errors"].append(f"hygiene: {type(exc).__name__}: {str(exc)[:200]}")
    try:   # v234 Needs you box: a decision missing what happened / options / recommendation / what changes goes back to its raiser
        import needs_you as NY
        import inbox_hygiene as IH   # v240: system / COS raisers -> the bot that owns that loop (default COS), never the owner
        rep["route_tasks"] += NY.rewrite_route_tasks(PB._read()["problems"], IH.bot_of(_bot))
        import inbox as IB   # v235 Inbox: a board card that reaches Vincent / Elle without "what happened" goes back to its raiser too
        rep["route_tasks"] += IB.rewrite_route_tasks_board(IH.bot_of(_bot))
        try:   # elle-1125 (Vincent Nov 25): an Elle ask older than 7 days -> the bot that raised it (route card, step_route_tasks);
            #     a funnel-test ask is never Elle's -> Vincent (the A3 owner path). Logged once each in elle_old.
            import elle_decide as ED

            def _to_vincent(x):
                if x.get("via") == "problem":
                    PB.update(x["key"], action="reassign", owner="ceo", by=ACTOR, note="elle-1125: a funnel-test ask is Vincent's")
                else:
                    for p in PB.find_by(weekly_task_id=x["key"]):
                        if p.get("status") in ("open", "parked") and p.get("owner") != "ceo":
                            PB.update(p["id"], action="reassign", owner="ceo", by=ACTOR, note="elle-1125: a funnel-test ask is Vincent's")
                    _apply(WP, "update", task_id=x["key"], patch={"owner": "ceo"}, request_id=f"{RID}route-{x['key']}-ceo-elle",
                           reason="elle-1125: a funnel-test ask is Vincent's, not Elle's (Vincent 2026-11-25)")
                PB.audit("route", x["key"], "ELLE-FUNNEL", "a funnel-test ask is Vincent's", ACTOR, {"owner": "coo"}, {"owner": "ceo"},
                         note=str(x.get("title") or "")[:160])
            _eo = ED.route_old(s, IB.collect("coo", names={})["items"], IH.bot_of(_bot), _to_vincent, dry, errors=rep["errors"])
            rep["route_tasks"] += _eo
            rep["elle_old"] = [x["key"] for x in _eo]
        except Exception as exc:  # noqa: BLE001
            rep["errors"].append(f"elle_old: {type(exc).__name__}: {str(exc)[:200]}")
        rep["route_tasks"] += IH.stale_route_tasks(IH.bot_of(_bot), dry)   # v250 R-DECISION-TYPE: facts changed -> its raiser
        _dr = IH.run_defaults(dry, bot_of=IH.bot_of(_bot))   # ask-quality-1113 R-DEFAULT-RUNS: a default past its date runs (first)
        rep["defaults_closed"] = [x for x in _dr if x.get("closed")]
        rep["route_tasks"] += [x for x in _dr if x.get("key")]
        _done = {x.get("closed") for x in _dr} | {x["key"].split("-", 2)[-1] for x in _dr if x.get("key")}
        rep["route_tasks"] += [c for c in IH.small_route_tasks(dry) if not any(i and c["key"].endswith("-" + i) for i in _done)]   # small-self-1113 R-SMALL-SELF
    except Exception as exc:  # noqa: BLE001
        rep["errors"].append(f"rewrite: {type(exc).__name__}: {str(exc)[:200]}")
    try:
        step_route_tasks(s, rep, dry, WP)
    except Exception as exc:  # noqa: BLE001
        rep["errors"].append(f"route_tasks: {type(exc).__name__}: {str(exc)[:200]}")
    for name, fn in (("problems", lambda: step_problems(st, left, dry, rep)), ("expiry", lambda: step_expiry(s, dry, rep, WP)),
                     ("decision_cards", lambda: step_decision_cards(s, dry, rep, WP))):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            rep["errors"].append(f"{name}: {type(exc).__name__}: {str(exc)[:200]}")
    if not dry:
        s["runs"] = (s.get("runs") or [])[-47:] + [{k: (v if not isinstance(v, list) else len(v)) for k, v in rep.items()} | {"errors": rep["errors"]}]
        s["last_run"] = rep["at"]
        _save_state(s)
    return rep


def counts() -> dict:
    """Auto-handled today (ICT day) / 7 days, by kind, from the audit log."""
    rows = PB.audit_rows(24 * 7)
    today = _today()
    kinds = ("dedupe", "auto_close", "route", "auto_approve", "expire_recheck", "park")
    t = [r for r in rows if r.get("action") in kinds and str(r.get("at_ict") or "")[:10] == today]
    w = [r for r in rows if r.get("action") in kinds]
    by = lambda rs: {k: sum(1 for r in rs if r.get("action") == k) for k in kinds}
    return {"today": len(t), "week": len(w), "today_by": by(t), "week_by": by(w),
            "last": [{"at_ict": r.get("at_ict"), "action": r.get("action"), "item": r.get("item"), "rule": r.get("rule"),
                      "evidence": r.get("evidence")} for r in w[-12:]][::-1]}


def status() -> dict:
    s = _load(TRIAGE, {})
    return {"last_run": s.get("last_run"), "runs": (s.get("runs") or [])[-3:], "counts": counts(), "policy": PB.policy().get("version")}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    print(json.dumps(run(dry="--dry" in sys.argv) if cmd == "run" else status(), indent=1, ensure_ascii=False, default=str))
