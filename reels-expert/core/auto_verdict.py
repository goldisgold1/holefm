"""Tests decide themselves: verdict follow-ons + audit (v231, 2026-10-29).

Vincent, 2026-10-29 07:09 ICT: "Why isnt these automatically resolve on ? But stuck here ? Clearly u didnt put loops in to
resolve shit 1) resolve it 2) owner agent updare it or you whatever is efficinet"; 07:05 ICT (v230 policy): "only edge case
for us like blocker and physical thing make it all autopilot at this poimt i dont wanma chase you".

The hourly autopilot run (core/autoloop.py, signed rules R1/R2/R6) already records the verdicts through the dashboard's own
decision path (reel_schedule.save_read with the expected campaign = marketing_qualification_decision's native write). What
was missing is what has to happen AFTER a verdict, so a recorded decision sat on the board as "Decision due". run() is
called at the end of every hourly autopilot run, no model calls, idempotent:
  REPLACE (qualification)  ONE COO card "Replace account X" (reuse manual:autoloop-replace-<camp> or an open COO card that
                           already names the account; never a second), dated today ICT, linked as a COO problem (v230
                           Problems list -> card -> Self to-do -> War Map + Calendar), then the account is archived
                           (funnels.archive_profile = the Accounts page / marketing_account_lifecycle "archive", reversible),
                           so it leaves Qualifying / Failed and frees its pool slot (the next Ready account gets the card).
                           Only after an owner- or rule-recorded REPLACE; never creates accounts, logs in or touches AdsPower.
  V2 (qualification)       the autopilot opens it (R1, marketing_test_new_version's native path); linked here.
  QUALIFY                  owner-only (prohibited_actions AUTO_CANONICAL_QUALIFY); linked when Vincent records it.
  Stage A FAIL / parked    a Strategist card "Top 3 next clusters for <account>" (the COS picks inside the rules).
  Stage A PASS             Production starts (R6, marketing_test_start_production's checks); a Producer card "First Reels
                           batch" for the new Production record.
  Stage B PASS / FAIL      a lesson note on the Test (state/test_learnings.json, marketing_test_learning_note's store).
Ambiguous calls (incomplete evidence, unread Reels, a case no rule covers, evaluator vs recommendation, protected
Production, QUALIFY) stay the autopilot's numbered questions; the v230 triage turns each into ONE CEO problem (key ex:<n>),
which this run re-asserts with the same key (never twice). Every step writes one line to state/auto_triage_audit.jsonl.
Decisions recorded before v231 get their follow-ons only for the backfill set (camp_0012 / 0013 / 0014); older ones are
linked as text, nothing is created for them."""
from __future__ import annotations

import builtins
import fcntl
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "auto_verdict.json"
AUDIT = STATE / "auto_triage_audit.jsonl"
POLICY = STATE / "auto_approve_policy.json"
LEARN = STATE / "test_learnings.json"
ICT = timezone(timedelta(hours=7))
ACTOR_VERDICT = "Analyst (auto-verdict, rule-recorded)"
ACTOR_ROUTE = "Chief of Staff (auto-verdict routing)"
ACCTFAIL = "acctfail-"   # acctfail-1201: request id prefix of Elle's one card per failed account (core/autoloop.ACCTFAIL_KEY)
RELEASE = "v231"
WORDS = ('Vincent 2026-10-29 07:09 ICT "Clearly u didnt put loops in to resolve shit 1) resolve it 2) owner agent updare it or '
         'you whatever is efficinet"')
WORDS_POLICY = 'Vincent 2026-10-29 07:05 ICT "only edge case for us like blocker and physical thing make it all autopilot"'
V231_START = "2026-10-29T00:00:00+00:00"   # decisions from here on get every follow-on; older ones only the backfill set
BACKFILL = ("camp_0012", "camp_0013", "camp_0014")
KNOWN_CARDS = {"camp_0012": "wp_690677e2c0e28195839c273a", "camp_0014": "wp_956de96dea992ae96cdd9dd2"}
NOT_BEFORE = {"camp_0010": "2026-10-30T22:02:00+00:00"}   # task_v231: Test 10 is not decidable before this (UTC)
STAGE_A = ("stage_a", "usr_repair")
STAGE_B = ("stage_b", "c1", "c2", "production_usr_repair")
FAIL_VALUES = ("REPLACE", "FAIL", "PARK", "V2")
PASS_VALUES = ("QUALIFY", "PASS", "A_PASS_PENDING_PVR")
_MEM: dict = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).isoformat(timespec="seconds")


def _dt(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _ict(v=None) -> str:
    d = _dt(v) if v else _now()
    return d.astimezone(ICT).strftime("%b %-d %H:%M ICT") if d else "?"


def _day_ict(v=None) -> str:
    d = _dt(v) if v else _now()
    return d.astimezone(ICT).strftime("%b %-d") if d else "?"


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(data: dict) -> None:
    tmp = STORE.with_name("auto_verdict.json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, STORE)


def policy() -> dict:
    return _load(POLICY, {})


def policy_version() -> str:
    return policy().get("version") or "none (v230 policy file missing)"


def policy_line() -> str:
    """The Next steps line, from state/auto_approve_policy.json (v230): what still reaches a person."""
    p = policy()
    short = {"blocker": "blockers", "physical": "hands-on work (phones, logins, accounts)", "signing": "signing",
             "spend": "spend over caps", "lock": "account locks"}
    seen, parts = set(), []
    for e in p.get("edge_cases") or []:
        k = e.get("kind")
        label = short.get(k)
        if k == "decision":
            t = str(e.get("text") or "").lower()
            label = ("Brand Core" if "brand core" in t else "fan messages" if "fan" in t else
                     "rule values and switches" if "rule value" in t or "switch" in t else
                     "Test calls the rules do not cover" if "test decision" in t else None)
        if label and label not in seen:
            seen.add(label)
            parts.append(label)
    if not parts:
        return "Runs automatically; you only get blockers, hands-on work, signing, spend over caps and locks."
    return f"Runs automatically (policy {p.get('version')}); you only get: " + ", ".join(parts) + "."


def audit(action: str, item: str, rule: str, evidence: str, actor: str, before=None, after=None, note: str = "") -> dict:
    """One line in state/auto_triage_audit.jsonl (v230's format; v230's writer when it is there)."""
    try:
        import problems as PB
        return PB.audit(action, item, rule, evidence, actor, before, after, note)
    except ImportError:
        pass
    row = {"at": _iso(), "at_ict": _ict(), "action": action, "item": item, "rule": rule, "evidence": str(evidence)[:400],
           "actor": actor, "before": before, "after": after, "note": str(note)[:400], "policy": policy_version()}
    with builtins.open(AUDIT, "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    return row


def _decision(c: dict) -> dict:
    d = (c.get("qualification_read") or {}).get("decision")
    return d if isinstance(d, dict) and d.get("value") else {}


def _rows_published(c: dict) -> list:
    return [r for r in ((c.get("qualification_read") or {}).get("rows") or [])
            if r.get("status") != "removed" and r.get("published_at")]


def decide_hold(test_id: str, now: datetime | None = None) -> str | None:
    """Why a decision must wait (None = the read is due). The read is due 48 h after the LAST Reel (Production 72 h,
    reel_schedule.read_age_for); Test 10 additionally not before Oct 30 22:02 UTC (task_v231)."""
    import reel_schedule as RS
    import state as S
    now = now or _now()
    nb = _dt(NOT_BEFORE.get(test_id))
    if nb and now < nb:
        return f"not before {_ict(nb)} (the last Reel + 48 h)"
    c = S.get_campaign(test_id) or {}
    pubs = [d for d in (_dt(r.get("published_at")) for r in _rows_published(c)) if d]
    if not pubs:
        return None   # no rows to time (the evaluator's own checks decide whether anything is due)
    due = max(pubs) + timedelta(hours=float(RS.read_age_for(c) or 48))
    return f"read due {_ict(due)} (last Reel + {RS.read_age_for(c)} h)" if now < due else None


# ---------------- follow-ons ----------------

def _board():
    import work_planning as WP
    v = WP.view(include_all=True)
    return WP, v["revision"], {t["id"]: t for t in v.get("all_tasks") or v.get("tasks") or []}


def _apply(WP, action, **kw):
    for attempt in range(2):
        try:
            rev = WP.view(include_all=True)["revision"]
            return WP.apply(action, expected_revision=rev, **kw)
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt == 0:
                continue
            raise


def _short(handle: str | None, *labels: str | None) -> list[str]:
    """Names a card may use for an account: its handle and an 'IGn' short name from its label or its Test's name."""
    out = [h for h in (handle,) if h]
    for label in labels:
        m = re.search(r"\bIG\s?(\d+)\b", str(label or ""), re.I)
        if m and f"IG{m.group(1)}" not in out:
            out.append(f"IG{m.group(1)}")
    return out


def _find_card(tasks: dict, tid: str, names: list[str], pid: str | None = None) -> dict | None:
    if KNOWN_CARDS.get(tid) in tasks:
        return tasks[KNOWN_CARDS[tid]]
    for t in tasks.values():
        if t.get("source_key") in (f"manual:autoloop-replace-{tid}", f"manual:autoverdict-replace-{tid}"):
            return t
        if pid and t.get("source_key") == f"manual:{ACCTFAIL}{pid}":   # acctfail-1201: Elle's one card, keyed by the account
            return t
    for t in tasks.values():   # an open COO card that already asks for this account's replacement (e.g. IG9)
        title = str(t.get("title") or "")
        if t.get("owner") == "coo" and t.get("status") not in ("done", "cancelled") and re.search(r"replac", title, re.I) \
                and any(re.search(r"(?<![\w.])" + re.escape(n) + r"(?![\w])", title, re.I) for n in names):
            return t
    return None


def _replace(c: dict, d: dict, live: bool, rec: dict, report: dict) -> None:
    import funnels as F
    import account_stage as AST
    tid, pid = c["id"], c.get("profile_id")
    by = str(d.get("by") or "")
    if not (by.startswith("owner") or by.startswith("rule")):
        rec["held"] = f"REPLACE by '{by}' is neither an owner's nor a rule's record: nothing done"
        return
    prof = next((p for p in F.profiles(include_archived=True, include_bonus=True) if p.get("id") == pid), {}) if pid else {}
    names = _short(AST._handle(prof.get("label"), pid), prof.get("label"), c.get("name"))
    WP, _rev, tasks = _board()
    card = _find_card(tasks, tid, names, pid)
    today = _now().astimezone(ICT).date().isoformat()
    # 1) ONE COO card
    if not card and live:
        import autoloop as AL
        msg = AL._operator_card({"test_id": tid, "account": names[-1] if names else pid, "rule": "R1" if by.startswith("rule") else "owner",
                                 "by": by, "basis": d.get("basis"), "summary": f"replace {names[-1] if names else pid}"})
        _WP, _r, tasks = _board()
        card = _find_card(tasks, tid, names, pid)
        audit("follow_on_card", tid, "R3", f"{tid} decision REPLACE by {by} at {d.get('at')}", ACTOR_ROUTE, None,
              {"card": (card or {}).get("id"), "result": msg})
    if card:
        rec["card"] = {"id": card["id"], "owner": card.get("owner"), "title": card.get("title"), "date": card.get("scheduled_date")}
        if live and not card.get("scheduled_date") and card.get("status") not in ("done", "cancelled"):
            r = _apply(WP, "update", task_id=card["id"], patch={"scheduled_date": today},
                       request_id=f"v231-replace-date-{tid}", reason=f"v231: replacement card dated for the COO ({WORDS})")
            rec["card"]["date"] = today
            audit("follow_on_card_date", card["id"], "R3", f"{tid} REPLACE; card had no date", ACTOR_ROUTE,
                  {"scheduled_date": None}, {"scheduled_date": today})
    else:
        rec["card"] = None
    # 2) the COO problem (v230: card -> Self to-do -> War Map + Calendar), one per Test forever (key). acctfail-1201: none beside
    #    Elle's account card, her ONE item (a solved problem would also close its linked card)
    one = bool(card) and str(card.get("source_key") or "").startswith(f"manual:{ACCTFAIL}")
    if one:
        rec["problem"] = "none beside Elle's account card (her one item, acctfail-1201)"
    try:
        import problems as PB
        if live and not one:
            r = PB.log(title=f"Replace account {names[-1] if names else pid}: prepare a new account", owner="coo",
                       raised_by="Autopilot (auto-verdict)", kind="physical",
                       details=(f"Qualification {tid} recorded REPLACE ({by}, {_ict(d.get('at'))}). Hands-on: prepare the replacement "
                                f"account (warm spares per R3). The old account is archived by the autopilot (reversible on Accounts). "
                                f"{WORDS}"), key=f"replace:{tid}", actor=ACTOR_ROUTE, due=rec.get("card", {}) and rec["card"].get("date") or today,
                       links={"test_id": tid, "profile_id": pid, "weekly_task_id": (card or {}).get("id")},
                       request_id=f"v231-replace-{tid}")
            p = r["problem"]
            rec["problem"] = {"id": p["id"], "status": p.get("status"), "self_task_id": p.get("self_task_id"),
                              "war_map_id": p.get("war_map_id"), "cal_event_id": p.get("cal_event_id"),
                              "calendar": ((p.get("sync") or {}).get("calendar_account") or "Elle calendar not linked")}
            if not r.get("existing") and not r.get("merged"):
                audit("follow_on_problem", p["id"], "R3", f"{tid} REPLACE -> COO problem linked to card {(card or {}).get('id')}",
                      ACTOR_ROUTE, None, {"problem": p["id"]})
    except ImportError:
        rec["problem"] = "pending: the v230 Problems list is not live"
    # 3) archive (reversible) so the account leaves Qualifying / Failed and frees its slot
    st = next((a for a in AST.accounts(include_archived=True) if a["profile_id"] == pid), None) if pid else None
    if not st:
        rec["archive"] = "account not found"
    elif st["archived"]:
        rec["archive"] = rec.get("archive") or {"state": "archived", "by": "already archived"}
        if isinstance(rec["archive"], dict) and not rec["archive"].get("at"):
            rec["archive"]["at"] = prof.get("updated")
    elif st["qualified_ever"] or st["stage"] in ("stage_a", "production"):
        rec["archive"] = f"held: the account is {st['stage']} (moved past Qualification); not archived"
        report["held"].append((tid, rec["archive"]))
    elif live:
        before = {"archived": bool(prof.get("archived"))}
        F.archive_profile(pid, True)
        rec["archive"] = {"state": "archived", "by": ACTOR_ROUTE, "at": _iso(),
                          "basis": f"{tid} REPLACE recorded by {by}; {WORDS}"}
        audit("archive_account", pid, "R1 REPLACE follow-on", f"{tid} qualification_read.decision REPLACE by {by} at {d.get('at')}",
              ACTOR_ROUTE, before, {"archived": True}, note="reversible: Accounts page Restore / marketing_account_lifecycle unarchive")
        report["archived"].append(pid)
    else:
        rec["archive"] = "would archive (preview)"


def _flag_notice(card: dict, key: str) -> dict:
    """notice=True (Coder 2026-11-12): a dated notice card; notice_cards.sweep() cancels it once its date has passed."""
    try:
        import notice_cards as NC
        NC.flag(card["id"], key, card.get("date"))
    except Exception:  # noqa: BLE001 - flagging must never stop the card
        pass
    return card


def _card(kind: str, owner: str, title: str, details: str, tid: str, key: str, live: bool, links_ok: bool = True, notice: bool = False) -> dict | None:
    """One card per key (request id v231-<key>); returns {id, ...} or None in preview. notice=True flags it as an auto-closing dated notice."""
    import work_planning as WP
    _wp, _rev, tasks = _board()
    hit = next((t for t in tasks.values() if t.get("source_key") == f"manual:v231-{key}"), None)
    if hit:
        res = {"id": hit["id"], "owner": hit.get("owner"), "title": hit.get("title"), "date": hit.get("scheduled_date")}
        return _flag_notice(res, key) if notice else res
    if not live:
        return None
    patch = {"kind": kind, "owner": owner, "title": title[:200], "details": details[:2000],
             "scheduled_date": _now().astimezone(ICT).date().isoformat(),
             "links": {"test_id": tid} if links_ok and str(tid).startswith("camp_") else {}}
    try:
        r = _apply(WP, "create", patch=patch, request_id=f"v231-{key}", reason=f"v231 auto-verdict follow-on ({WORDS})")
    except WP.WorkPlanningError as exc:
        if patch["links"] and "Unknown" in str(exc):
            patch["links"] = {}
            r = _apply(WP, "create", patch=patch, request_id=f"v231-{key}-nl", reason=f"v231 auto-verdict follow-on ({WORDS})")
        else:
            raise
    t = r["task"]
    audit("follow_on_card", t["id"], "R2/R6 follow-on", f"{tid}: {title[:160]}", ACTOR_ROUTE, None, {"card": t["id"], "owner": owner})
    res = {"id": t["id"], "owner": owner, "title": t.get("title"), "date": t.get("scheduled_date")}
    return _flag_notice(res, key) if notice else res


def _next_clusters(c: dict) -> list:
    """The Strategist's top 3 ranked clusters for the account (auto_tests ranking), names only."""
    try:
        import auto_tests as AT
        import state as S
        tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
        pid = c.get("profile_id")
        taken = set()
        out = []
        for _ in range(3):
            top = AT._top_cluster(pid, tests, set(taken))
            if not top or top.get("cluster_id") in taken:
                break
            taken.add(top.get("cluster_id"))
            out.append(f"{top.get('cluster_id')} {top.get('label') or ''}".strip())
        return out
    except Exception:
        return []


def _note(tid: str, text: str, key: str, live: bool) -> str:
    data = _load(LEARN, {})
    if any(key in (r.get("tags") or []) for r in data.get(tid) or []):
        return "lesson note on the Test"
    if not live:
        return "would add a lesson note"
    data.setdefault(tid, []).append({"learned": text[:1500], "tags": ["auto-verdict", key], "by": ACTOR_VERDICT,
                                     "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    tmp = LEARN.with_name("test_learnings.json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, LEARN)
    audit("lesson_note", tid, "R6 follow-on", text[:300], ACTOR_VERDICT, None, {"note": key})
    return "lesson note on the Test"


def follow_ons(live: bool, report: dict, store: dict) -> None:
    import state as S
    camps = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
    by_sup = {}
    for t in camps:
        if t.get("supersedes_test_id"):
            by_sup.setdefault(t["supersedes_test_id"], []).append(t)
    recs = store.setdefault("tests", {})
    for c in camps:
        tid, stage = c.get("id"), c.get("ofm_stage")
        d = _decision(c)
        val = str(d.get("value") or "").upper()
        parked = bool(c.get("parked") or (c.get("failed") or {}).get("by") == "rule R2")
        if not val and not (parked and stage in STAGE_A):
            continue
        rec = recs.setdefault(tid, {})
        new = str(d.get("at") or (c.get("failed") or {}).get("at") or "") >= V231_START or tid in BACKFILL
        rec.update(decision=val or "PARK", by=d.get("by") or (c.get("failed") or {}).get("by"), at=d.get("at") or (c.get("failed") or {}).get("at"),
                   stage=stage, checked_at=_iso())
        try:
            if stage == "account_qualification" and val == "REPLACE" and new:
                _replace(c, d, live, rec, report)
            elif stage == "account_qualification" and val == "V2":
                v2 = [t for t in by_sup.get(tid, []) if t.get("ofm_stage") == "account_qualification"]
                rec["v2"] = v2[0]["id"] if v2 else ("the autopilot opens it on its next run (R1)" if new else None)
            elif stage == "account_qualification" and val == "QUALIFY" and new:
                rec["next"] = "Qualified: its Stage A card follows from the hourly test cards"
            elif stage in STAGE_A and (val in ("FAIL", "PARK") or parked) and new:
                acct = c.get("profile_id")
                top = _next_clusters(c)
                rec["card"] = _card("cluster_format_selection", "strategist", f"Top 3 next clusters for {acct} (Stage A {tid} failed)",
                                    f"Stage A {tid} was parked/failed ({rec['by']}). Rank the top 3 next clusters for this account; the "
                                    f"Chief of Staff picks one inside the rules (R2/R10). Ranked now: {', '.join(top) or 'none ranked'}. {WORDS}",
                                    tid, f"nextcluster-{tid}", live)
            elif stage in STAGE_A and val in PASS_VALUES:
                prod = [t for t in camps if t.get("ofm_stage") in ("production",) and t.get("profile_id") == c.get("profile_id")
                        and (t.get("supersedes_test_id") == tid or t.get("source_test_id") == tid
                             or t.get("production_source_evidence_result") == "A_PASS" and _same_cluster(t, c))]
                rec["production"] = prod[0]["id"] if prod else "Production starts on the next autopilot run (R6)"
                if prod and new:
                    rec["card"] = _card("reel_batch", "producer", f"First Reels batch for Production {prod[0]['id']}",
                                        f"Stage A {tid} PASS ({rec['by']}); Production {prod[0]['id']} started. Prepare the first Reels "
                                        f"batch inside the daily limits. {WORDS}", prod[0]["id"], f"firstbatch-{prod[0]['id']}", live)
            elif stage in STAGE_B and val in PASS_VALUES + FAIL_VALUES and new:
                gate = "PASS" if val in PASS_VALUES else "FAIL"
                rec["note"] = _note(tid, f"Stage B {gate} by the PVR 2.5% gate ({rec['by']}, {_ict(rec['at'])}).", f"stageb-{val.lower()}", live)
        except Exception as exc:   # one Test never stops the others; the error is on the record and in the report
            rec["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            report["errors"].append((tid, rec["error"]))
        rec["text"] = _text(tid, rec)
    try:   # judge-1203 part 2: one verdict card per decided Test (state/verdict_cards.json), read by the pick, the map and the Scraper
        import judge as _J
        try:
            import autoloop as _AL
            recs = (_AL._load(_AL.STATUS, {}) or {}).get("verdict_window") or {}
        except Exception:  # noqa: BLE001  no window record = the card carries the decision time only
            recs = {}
        report["cards"] = _J.write_cards(camps, recs) if live else "preview: no cards written"
    except Exception as exc:  # noqa: BLE001  said in the report, never stops the follow-ons
        report["errors"].append(("verdict_cards", f"{type(exc).__name__}: {str(exc)[:200]}"))


def _same_cluster(a: dict, b: dict) -> bool:
    import account_stage as AST
    return AST._cid(a) == AST._cid(b)


def _text(tid: str, rec: dict) -> str:
    v = rec.get("decision")
    who = str(rec.get("by") or "")
    who = "owner" if who.startswith("owner") else ("rule " + who.split("rule", 1)[1].strip().split(" ")[0]) if "rule" in who else who
    parts = [f"{v.capitalize() if v else 'Decided'} recorded ({who}, {_day_ict(rec.get('at'))})"]
    a = rec.get("archive")
    if isinstance(a, dict):
        parts.append(f"account archived {_day_ict(a.get('at'))}" if a.get("at") else "account archived")
    elif isinstance(a, str) and a.startswith("held"):
        parts.append(a)
    card = rec.get("card")
    if isinstance(card, dict):
        owner = {"coo": "Elle", "ceo": "Vincent", "strategist": "Strategist", "producer": "Producer"}.get(card.get("owner"), card.get("owner"))
        what = "replacement card" if v == "REPLACE" else "card"
        parts.append(f"{what} {_day_ict(card['date']) if card.get('date') else 'undated'} ({owner})")
    if rec.get("v2"):
        parts.append(f"V2 {rec['v2']}")
    if rec.get("production"):
        parts.append(f"Production {rec['production']}")
    if rec.get("note"):
        parts.append(rec["note"])
    if rec.get("next"):
        parts.append(rec["next"])
    return "; ".join(parts)


def follow_on_text(test_id: str | None) -> dict | None:
    """The dashboard's line for a decided Test (cached by the store's mtime)."""
    if not test_id:
        return None
    try:
        m = STORE.stat().st_mtime
    except OSError:
        return None
    if _MEM.get("m") != m:
        _MEM.update(m=m, d=_load(STORE, {}))
    rec = ((_MEM.get("d") or {}).get("tests") or {}).get(test_id)
    return {"text": rec["text"], "decision": rec.get("decision")} if rec and rec.get("text") else None


def ambiguous(exceptions: dict, live: bool, report: dict) -> None:
    """Open decision questions = the ambiguous verdicts. One CEO problem each (v230 key ex:<n>: never twice)."""
    import autoloop as AL
    try:
        import problems as PB
    except ImportError:
        PB = None
    for e in sorted((x for x in (exceptions or {}).values() if isinstance(x, dict) and x.get("status") == "open"),
                    key=lambda x: int(x.get("n") or 0)):
        tid = str(e.get("test_id") or "")
        if not tid.startswith("camp_") or e.get("code") == "BOT_QUESTION":
            continue
        why = ("owner-only (QUALIFY)" if "QUALIFY" in str(e.get("code")) else
               "rule does not cover it" if e.get("code") in AL.ASK else
               "action failed: needs a look" if str(e.get("question") or "").startswith("The autopilot could not") else
               "owner's call in Approval mode" if e.get("recommendation") else "ambiguous")
        report["ambiguous"].append({"n": e.get("n"), "test": tid, "code": e.get("code"), "why": why})
        if PB and live:
            r = PB.log(title=str(e.get("question") or e.get("code"))[:240], owner="ceo", raised_by="Autopilot planner", kind="decision",
                       details=f"Q{e.get('n')} ({e.get('code')}): {why}. {str(e.get('why') or '')[:1200]}",
                       recommendation=str(e.get("recommendation") or ""), key=f"ex:{e.get('n')}", actor=ACTOR_VERDICT,
                       links={"exception_n": e.get("n"), "exception_id": e.get("id"), "test_id": tid})
            if not r.get("existing") and not r.get("merged"):
                audit("ambiguous_to_owner", r["problem"]["id"], "R8", f"Q{e.get('n')} {e.get('code')} on {tid}: {why}",
                      ACTOR_VERDICT, None, {"problem": r["problem"]["id"]})


def run(live: bool = True, did: list | None = None, exceptions: dict | None = None, now: str | None = None) -> dict:
    """Called by the hourly autopilot run (core/autoloop.run). live=False: preview, nothing written but the store."""
    report = {"at": now or _iso(), "live": live, "policy": policy_version(), "audited": 0, "archived": [], "held": [],
              "ambiguous": [], "errors": []}
    store = _load(STORE, {"tests": {}})
    for a in did or []:   # each autopilot verdict this run: one audit line citing rule + policy + Vincent's words
        res = str(a.get("result") or a.get("error") or "")
        if live and (": decision " in res or a.get("code") in ("QUALIFICATION_V2", "PARK_AND_NEXT_CLUSTER", "NEXT_CLUSTER", "PRODUCTION_STAGE_B")):
            audit("auto_verdict" if not a.get("error") else "auto_verdict_failed", a.get("test_id") or "-", a.get("rule") or "-",
                  f"next_test step {a.get('code')}; evaluator gate (signed rules); qualification_read.decision", ACTOR_VERDICT,
                  None, {"result": res[:300]}, note=f"{WORDS}; {WORDS_POLICY}")
            report["audited"] += 1
    try:
        follow_ons(live, report, store)
    except Exception as exc:
        report["errors"].append(("follow_ons", f"{type(exc).__name__}: {str(exc)[:200]}"))
    try:
        ambiguous(exceptions or {}, live, report)
    except Exception as exc:
        report["errors"].append(("ambiguous", f"{type(exc).__name__}: {str(exc)[:200]}"))
    try:   # ap1129 STG: Stage A lift records + bench cards (R-STAGEA-LIFT) and the weekly views guide (R-VIEWS-TARGET); both do
        import stagea_lift as _SL   # nothing until their rule is in force
        import views_target as _VT
        report["stagea_lift"] = _SL.sweep(live)
        report["views_target"] = _VT.weekly(live)
    except Exception as exc:
        report["errors"].append(("stagea_lift", f"{type(exc).__name__}: {str(exc)[:200]}"))
    try:   # the connector's roadmap snapshot follows the stage at once
        import account_stage as AST
        fp = list(AST._fingerprint())
        if live and store.get("snapshot_fp") != fp:
            AST.write_snapshot()
            store["snapshot_fp"] = fp
    except Exception as exc:
        report["errors"].append(("snapshot", str(exc)[:200]))
    store["last_run"] = report
    store["runs"] = (store.get("runs") or [])[-47:] + [{k: (len(v) if isinstance(v, list) else v) for k, v in report.items()}]
    _save(store)
    return {k: (v if k != "errors" else v[:10]) for k, v in report.items()}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    live = "--live" in sys.argv
    lock = (STATE / ".autoloop.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)   # never beside the hourly autopilot run (it calls run() itself)
    print(json.dumps(run(live=live, exceptions=_load(STATE / "autoloop.json", {}).get("exceptions")), indent=1, default=str))
