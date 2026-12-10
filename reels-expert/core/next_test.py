"""Test next steps: one plain instruction per live Test so Dot always knows what to do and what to ask the owner.

Owner 2026-10-19: "code a test next steps to guide dot". The rules are docs/testing-flow.md (published as skill
testing-flow). The scoring itself is NOT redone here: each Test's verdict comes from the existing evaluator
(funnels.evaluate_campaign → iterative_ofm / reel_schedule), which already knows WAIT, USR repair (no PVR repair since v221), repair budgets,
PARK, A PASS. This module adds what the evaluator does not decide:
  - Gate 1 first (tracking FAIL → INVALID, never a creative verdict);
  - USR "not measurable" when reach is under Instagram's geography threshold (owner setting next_test.geo_reach_threshold);
  - the owner's model: Stage A finds the working source ECs, variables are iterated in Stage B, and a USR repair keeps
    the source ECs and swaps the US package (package suggested from the positive USR library);
  - "keep the strong sources, replace the weak ones" when fewer than 2 ECs qualify;
  - the next cluster to try (ranked) when a cluster fails or is parked;
  - account rule: 2+ completed batches on one account pass attention but miss USR → replace the account;
  - follow-ups: write the lesson for decided Tests, offer the variables run, replace failed qualification accounts.
Nothing here writes anything; Dot shows the guide and acts only on the owner's yes.

    python -m core.next_test            # every live Test
    python -m core.next_test camp_0010  # one Test
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

LEVEL_RANK = {"CORE": 6, "TESTING": 5, "MARKET VALIDATED": 4, "PROMISING": 3, "UNPROVEN": 1, "ARCHIVED": -99}
GRADE = {"High": 2, "Medium": 1, "Low": 0, "Unknown": 0}
# Owner rule (usr-controls): a US package changes ONLY Outfit, Background and Presentation. Language/voice, music and
# CTA come from the source Reel and stay locked.
US_PACKAGE_FIELDS = ["outfit", "setting_background", "presentation"]
SOURCE_LOCKED = ["hook", "situation", "trigger", "central_action", "viewer_question", "payoff", "language_voice", "music", "cta"]
CURIOSITY_FIELDS = ["central_action", "language_voice", "hook", "viewer_question", "payoff", "outfit", "cta"]
# wrapup-1202 C-VD11: R-FIX-SIZE (Vincent Nov 25, owner answer 8: "I don't think we should do background changes at all, just add new
# outfits (rated) and add US cues to the background and make it obvious"; rule value repair_recipe = outfit_cues_no_background): a full
# USR repair changes the outfit and adds obvious US cues in the EXISTING background; the background itself is never swapped. Live when
# the switch repair_recipe_v2 is on (core/upstream_switches, the same switch core/usr_frame.repair_route reads); off = the old package.
USR_REPAIR_FIELDS = ["outfit", "us_cues"]
USR_REPAIR_TEXT = {"outfit": "a rated outfit from her look store (R-FIX-SIZE)",
                   "us_cues": "obvious US cues placed in the existing background (R-FIX-SIZE)"}
REPAIR_RECIPE_HOOK = None   # tests: fn() -> bool


def repair_recipe_v2() -> bool:
    """True while R-FIX-SIZE's repair recipe is live (switch repair_recipe_v2). Unreadable = off (the old package), as usr_frame."""
    if REPAIR_RECIPE_HOOK is not None:
        return bool(REPAIR_RECIPE_HOOK())
    try:
        import upstream_switches as _USW
        return bool(_USW.on("repair_recipe_v2"))
    except Exception:  # noqa: BLE001
        return False


def usr_repair_fields() -> list:
    """What a USR repair changes: R-FIX-SIZE's outfit + US cues (background kept) while the recipe is live, else the old package."""
    return list(USR_REPAIR_FIELDS) if repair_recipe_v2() else list(US_PACKAGE_FIELDS)


# cleanup-1202 WR-8: R-QUAL-NO-V2 (rule table; Vincent Dec 1 2026: "Its not suppose to ask me, if it pass it pass, and if it fail, it
# prompt elle to remove it from zernios and shit, and tell her to make new account base on the goals"): a qualification US miss replaces
# the account (core/autoloop records REPLACE once the US share is read; Elle gets the card); no second qualification version, so no
# Outfit / Background / Presentation package with it (Vincent Nov 25: "I don't think we should do background changes at all").

# drop-qual-1207 (Vincent Dec 7 2026): Stage A absorbs Qualification (6 distinct ECs x 1, zero RV2)
STAGE_A_ECS = 6
STAGE_A_RV_PER_EC = 1
STAGE_A_MAX_ECS = 12
STAGE_A_US_PASS = 30.0
STAGE_A_US_INSTANT_FAIL = 18.0
STAGE_A_STRONG_EC_MIN_VIEWS = 3000
STAGE_A_NO_BASELINE_BATCH_VIEWS = 10000
STAGE_A_US_CATASTROPHIC_FAIL = 10.0       # Dec 9 CEO rule: <10% US on 6 US-cued copies = 1-strike geo-lock -> REPLACE_ACCOUNT
STAGE_A_US_CONSECUTIVE_REPLACE = 2        # Dec 9 CEO rule: 2 consecutive Stage A tests <18% US on same account -> REPLACE_ACCOUNT
STAGE_A_DEAD_REACH_TOTAL_VIEWS = 2000     # Dec 9 CEO rule: <2,000 combined views across 6 market copies
STAGE_A_DEAD_REACH_MAX_REEL_VIEWS = 1000  # AND no single Reel >=1,000 views


def _test_us_pct(t: dict) -> float | None:
    qr = t.get("qualification_read") or {}
    for k in ("us_pct", "usr_pct", "us_share_pct", "weighted_us_pct"):
        v = _num(qr.get(k))
        if v is not None:
            return float(v)
    rows = [r for r in (qr.get("rows") or []) if isinstance(r, dict)]
    vals = [_num(r.get("us_pct")) for r in rows if _num(r.get("us_pct")) is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def cross_account_us_passed(cluster: str | None, profile_id: str | None, tests: list | None,
                            *, model_id: str | None = None, acct_model: dict | None = None,
                            any_model: bool = True) -> list[str]:
    """Return other account profile_ids where the same vertical/pillar passed US >= 30% (cross-model by default per Dec 9 CEO rule)."""
    want = str(cluster or "").strip().upper()
    if not want or not tests:
        return []
    am = acct_model or {}
    my_model = model_id or am.get(profile_id)
    passed: list[str] = []
    for t in tests:
        if not isinstance(t, dict) or t.get("archived"):
            continue
        pid = t.get("profile_id")
        if not pid or pid == profile_id:
            continue
        if (not any_model) and my_model and am and am.get(pid) and am.get(pid) != my_model:
            continue
        cid = str(_cluster_id(t) or "").strip().upper()
        if cid != want:
            continue
        us = _test_us_pct(t)
        dec = str((((t.get("qualification_read") or {}).get("decision") or {}).get("value")) or "").upper()
        if (us is not None and us >= STAGE_A_US_PASS) or dec in ("PASS", "A_PASS", "A_PASS_PENDING_PVR"):
            if pid not in passed:
                passed.append(pid)
    return passed


def consecutive_us_fails_on_account(profile_id: str | None, tests: list | None, *,
                                    current_test_id: str | None = None,
                                    threshold: float = STAGE_A_US_INSTANT_FAIL) -> list[str]:
    """Return consecutive prior Stage A test IDs on profile_id (most recent first) with measured US% < threshold."""
    if not profile_id or not tests:
        return []
    cand = []
    for t in tests:
        if not isinstance(t, dict) or t.get("archived"):
            continue
        if t.get("profile_id") != profile_id:
            continue
        if current_test_id and t.get("id") == current_test_id:
            continue
        if t.get("ofm_stage") not in ("stage_a", "usr_repair"):
            continue
        us = _test_us_pct(t)
        if us is None:
            continue
        ts = str(t.get("created_at") or t.get("started_at") or t.get("updated_at") or t.get("id") or "")
        cand.append((ts, str(t.get("id") or ""), float(us)))
    cand.sort(key=lambda x: x[0], reverse=True)
    fails: list[str] = []
    for _, tid, us in cand:
        if us < float(threshold):
            fails.append(tid)
        else:
            break
    return fails


def _row_views(r: dict) -> float | None:
    if not isinstance(r, dict):
        return None
    for k in ("views", "plays", "reach"):
        v = _num(r.get(k))
        if v is not None:
            return float(v)
    return None


def _test_row_views(t: dict) -> list[float]:
    rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if isinstance(r, dict)]
    vals = []
    for r in rows:
        v = _row_views(r)
        if v is not None:
            vals.append(v)
    return vals


def stage_a_dead_reach_verdict(test: dict | None, tests: list | None = None, *,
                               cluster: str | None = None, profile_id: str | None = None,
                               acct_model: dict | None = None) -> dict:
    """Dec 9 CEO rule: Detect dead/shadowbanned accounts (<2,000 combined views AND max single Reel <1,000 across >=6 read Reels).
    1-strike REPLACE_ACCOUNT if vertical is proven on any other account; 2 consecutive dead-reach Stage A tests on an untested vertical."""
    if not isinstance(test, dict):
        return {"dead_reach": False, "replace_account": False, "reason": "no test payload"}
    pid = profile_id or test.get("profile_id")
    cid = str(cluster or _cluster_id(test) or "").strip().upper()
    vals = _test_row_views(test)
    if len(vals) < STAGE_A_ECS:
        return {"dead_reach": False, "replace_account": False, "sample_size": len(vals),
                "reason": f"fewer than {STAGE_A_ECS} read Reels ({len(vals)})"}
    total_v = int(sum(vals))
    max_v = int(max(vals))
    if not (total_v < STAGE_A_DEAD_REACH_TOTAL_VIEWS and max_v < STAGE_A_DEAD_REACH_MAX_REEL_VIEWS):
        return {"dead_reach": False, "replace_account": False, "total_views": total_v, "max_views": max_v}
    proven_elsewhere = bool(cross_account_us_passed(cid, pid, tests, any_model=True))
    if not proven_elsewhere and cid and tests:
        for t in tests:
            if not isinstance(t, dict) or t.get("archived"):
                continue
            if t.get("profile_id") == pid:
                continue
            if str(_cluster_id(t) or "").strip().upper() != cid:
                continue
            dec = str((((t.get("qualification_read") or {}).get("decision") or {}).get("value")) or "").upper()
            if (t.get("ofm_stage") == "production" and not t.get("failed")) or dec in ("PASS", "A_PASS", "A_PASS_PENDING_PVR"):
                proven_elsewhere = True
                break
    if proven_elsewhere:
        return {"dead_reach": True, "replace_account": True, "trigger": "dead_reach_proven_vertical",
                "total_views": total_v, "max_views": max_v,
                "reason": (f"Dead/shadowbanned reach ({total_v:,} combined views, max {max_v:,} across {len(vals)} Reels) "
                           f"on vertical {cid} proven on another account -> flag account replacement (R-REPLACE-PROPOSAL)")}
    # Check most recent prior completed Stage A test on this account
    prior = []
    cur_id = test.get("id")
    for t in tests or []:
        if not isinstance(t, dict) or t.get("archived"):
            continue
        if t.get("profile_id") != pid or (cur_id and t.get("id") == cur_id):
            continue
        if t.get("ofm_stage") not in ("stage_a", "usr_repair"):
            continue
        pv = _test_row_views(t)
        if len(pv) < STAGE_A_ECS:
            continue
        ts = str(t.get("created_at") or t.get("started_at") or t.get("updated_at") or t.get("id") or "")
        prior.append((ts, str(t.get("id") or ""), int(sum(pv)), int(max(pv))))
    prior.sort(key=lambda x: x[0], reverse=True)
    if prior and prior[0][2] < STAGE_A_DEAD_REACH_TOTAL_VIEWS and prior[0][3] < STAGE_A_DEAD_REACH_MAX_REEL_VIEWS:
        return {"dead_reach": True, "replace_account": True, "trigger": "dead_reach_two_consecutive",
                "total_views": total_v, "max_views": max_v, "prior_test": prior[0][1],
                "reason": (f"2 consecutive dead-reach Stage A tests on this account ({total_v:,} combined views, max {max_v:,}; "
                           f"prior {prior[0][1]}: {prior[0][2]:,} views) -> flag account replacement (R-REPLACE-PROPOSAL)")}
    return {"dead_reach": True, "replace_account": False, "strike": 1, "total_views": total_v, "max_views": max_v,
            "reason": (f"Dead-reach warning strike 1/2 ({total_v:,} combined views, max {max_v:,} across {len(vals)} Reels "
                       f"on untested vertical {cid}): swap vertical once; a 2nd dead-reach test replaces the account")}


def stage_a_us_verdict(us_pct: float | None, *, ecs_count: int = STAGE_A_ECS, cluster: str | None = None,
                       profile_id: str | None = None, model_id: str | None = None,
                       tests: list | None = None, acct_model: dict | None = None,
                       test_id: str | None = None) -> dict:
    """Stage A US verdict bands (updated Dec 9 2026 CEO Drop-Account triggers):
      >= 30%   : PASS
      < 10%    : 1-strike catastrophic geo-lock (on >=6 ECs) -> REPLACE_ACCOUNT
      < 18%    : instant FAIL -> REPLACE_ACCOUNT if same vertical passed US >=30% on ANY other account (cross-model),
                 OR 2 consecutive Stage A tests <18% US on this account; else swap vertical (Strike 1/2)
      18-29.9% : borderline -> extend Stage A cap to 12 distinct ECs before closing.
    """
    if us_pct is None:
        return {"band": "unknown", "verdict": "WAIT", "replace_account": False,
                "extend_to_ecs": None, "cross_account_passed": [], "reason": "US share not measured yet (R-US-GATE)"}
    val = float(us_pct)
    if val >= STAGE_A_US_PASS:
        return {"band": "pass", "verdict": "PASS", "replace_account": False,
                "extend_to_ecs": None, "cross_account_passed": [], "reason": f"Organic US {val:.1f}% >= 30% PASS"}
    if val < STAGE_A_US_INSTANT_FAIL:
        if val < STAGE_A_US_CATASTROPHIC_FAIL and int(ecs_count or 0) >= STAGE_A_ECS:
            return {"band": "instant_fail", "verdict": "REPLACE_ACCOUNT", "replace_account": True,
                    "trigger": "catastrophic_us_lt_10", "extend_to_ecs": None, "cross_account_passed": [],
                    "reason": (f"Organic US {val:.1f}% < 10% catastrophic geo-lock across {int(ecs_count)} US-cued copies -> "
                               f"1-strike account replacement (R-REPLACE-PROPOSAL)")}
        others = cross_account_us_passed(cluster, profile_id, tests, model_id=model_id, acct_model=acct_model, any_model=True)
        if others:
            return {"band": "instant_fail", "verdict": "REPLACE_ACCOUNT", "replace_account": True,
                    "trigger": "cross_account_us_passed", "extend_to_ecs": None, "cross_account_passed": others,
                    "reason": (f"Organic US {val:.1f}% < 18% instant FAIL; same vertical {cluster} passed US >=30% on "
                               f"another account ({', '.join(others)}) -> flag account replacement (R-REPLACE-PROPOSAL)")}
        prior_fails = consecutive_us_fails_on_account(profile_id, tests, current_test_id=test_id, threshold=STAGE_A_US_INSTANT_FAIL)
        if len(prior_fails) >= (STAGE_A_US_CONSECUTIVE_REPLACE - 1):
            return {"band": "instant_fail", "verdict": "REPLACE_ACCOUNT", "replace_account": True,
                    "trigger": "two_consecutive_us_fails", "extend_to_ecs": None, "cross_account_passed": [],
                    "prior_us_fails": prior_fails,
                    "reason": (f"Organic US {val:.1f}% < 18% (2 consecutive Stage A US fails on this account; prior: {', '.join(prior_fails[:3])}) -> "
                               f"flag account replacement (R-REPLACE-PROPOSAL)")}
        return {"band": "instant_fail", "verdict": "FAIL", "replace_account": False,
                "trigger": "us_fail_strike_1", "extend_to_ecs": None, "cross_account_passed": [],
                "reason": (f"Organic US {val:.1f}% < 18% instant FAIL (strike 1/2; no cross-account US >=30% pass on {cluster}) -> "
                           f"swap vertical (a 2nd consecutive <18% US test replaces the account)")}
    if int(ecs_count or 0) < STAGE_A_MAX_ECS:
        return {"band": "borderline", "verdict": "EXTEND_STAGE_A", "replace_account": False,
                "extend_to_ecs": STAGE_A_MAX_ECS, "cross_account_passed": [],
                "reason": f"Organic US {val:.1f}% borderline (18-29.9%): extend Stage A cap from {ecs_count} to {STAGE_A_MAX_ECS} distinct ECs (zero RV2)"}
    return {"band": "borderline_exhausted", "verdict": "FAIL", "replace_account": False,
            "extend_to_ecs": STAGE_A_MAX_ECS, "cross_account_passed": [],
            "reason": f"Organic US {val:.1f}% still under 30% at {STAGE_A_MAX_ECS}-EC Stage A cap -> close as FAIL"}

NO_V2_RULE = "R-QUAL-NO-V2"
NO_V2_HOOK = None   # tests: fn() -> bool


def qual_no_v2() -> bool:
    """True while R-QUAL-NO-V2 is in the rule table (core/autoloop reads the same rule). A readable table without it = the old V2
    path; an unreadable table = True (a reader never offers what the current rule forbids)."""
    if NO_V2_HOOK is not None:
        return bool(NO_V2_HOOK())
    try:
        import rules_of_record as _RR
        t = _RR.load()
    except Exception:  # noqa: BLE001
        return True
    if not isinstance(t, dict) or not t.get("rules"):
        return True
    return any(isinstance(r, dict) and r.get("id") == NO_V2_RULE for r in t["rules"])


def _no_v2_replace_step(reason: str) -> dict:
    """WR-8: the step a qualification US miss gets while R-QUAL-NO-V2 is in force: no question for anyone. A reason that still
    talks about a V2 (an evaluator from before its release) is left out."""
    reason = str(reason or "").strip()
    if "V2" in reason.replace(NO_V2_RULE, ""):
        reason = ""
    return _step("REPLACE_ACCOUNT", "Qualification under 30% US: replace the account",
                 (reason + " " if reason else "") + "No second qualification version (R-QUAL-NO-V2): the account is the "
                 "one lever. The machine records REPLACE once the US share is read, and Elle gets one card to remove it and make a "
                 "new account.", priority=2)
DONE_STATES = {"failed", "archived"}


def _per_account_month() -> float:
    """Reels per account a month: the throttle record first (steer-1116, Vincent sets it), then config, then 30."""
    try:
        try:
            import steer as _ST
        except ImportError:
            from core import steer as _ST
        v = _ST.throttle().get("reels_per_account_month")
        if v:
            return float(v)
    except Exception:  # noqa: BLE001
        pass
    return _num(_cfg("reels_per_account_month", 30)) or 30


def _cfg(key, default):
    try:
        import config_loader as C
        return C.get("next_test." + key, default)
    except Exception:
        return default


def _cluster_id(test: dict) -> str | None:
    sc = test.get("strategy_cluster") or {}
    raw = str((sc.get("id") if isinstance(sc, dict) else sc) or "")
    m = re.match(r"^(c\d+)(?!\d)", raw.lower())
    return m.group(1).upper() if m else (raw or None)


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _sources_unread(test: dict) -> list[str]:
    """EC cards assigned to this Test whose competitor source Reel is not read yet and has no queued read
    (v162: free Stage A reads stay ask-first; the Analyst raises the estimate to Vincent)."""
    try:
        import json as _j
        from pathlib import Path as _P
        import reel_observation as RO
        root = _P(__file__).resolve().parent.parent
        cards = (_j.loads((root / "state" / "episode_cards.json").read_text(encoding="utf-8")) or {}).get("cards") or []
        ecs = [c["id"] for c in cards if any(a.get("test_id") == test.get("id")
                                             for a in ((c.get("workspace") or {}).get("test_assignments") or []))]
        queued = {r.get("ec_id") for r in (RO._requests().get("requests") or []) if r.get("status") in ("queued", "running")}
        out = []
        for ec in sorted(ecs):
            if ec in queued:
                continue
            try:
                if "source" in (RO.estimate_ec(ec, test["id"]).get("reels") or []):
                    out.append(ec)
            except ValueError:
                continue
        return out
    except Exception:
        return []


def sample_coverage(test: dict) -> dict:
    """Owner 2026-10-25: how much of a Test's declared sample exists: distinct RVs published or scheduled in the post queue
    (state/reel_posts.json and the read rows). covered = published + scheduled reach the design."""
    import json as _json
    tid = test.get("id")
    try:
        want = int(((test.get("test_design") or {}).get("reels")) or test.get("target_reel_count") or 6)
    except (TypeError, ValueError):
        want = 6
    pub, sch, last, first, last_pub = set(), set(), None, None, None
    try:
        posts = _json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or []
    except (OSError, ValueError):
        posts = []
    try:   # v164: the same actual publication times linked on the EC cards (readable on the connector's read path)
        cards = (_json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")) or {}).get("cards") or []
    except (OSError, ValueError, AttributeError):
        cards = []
    for c in cards:
        for v in ((c.get("variants") or []) if isinstance(c, dict) else []):
            ps = v.get("publication_sync") if isinstance(v, dict) else None
            if (isinstance(ps, dict) and ps.get("test_id") == tid and ps.get("published_at")
                    and ps.get("status") in ("linked", "published") and v.get("id")):
                posts.append({"test_id": tid, "rv_id": v["id"], "status": "published", "published_at": ps["published_at"]})
    for p in posts:
        if (p.get("test_id") or p.get("requested_test_id")) != tid or not p.get("rv_id"):
            continue
        if p.get("status") == "published":
            pub.add(p["rv_id"])
            at = p.get("published_at") or p.get("scheduled_for")   # v163: the queue's actual publication time
            if at:
                first = min(filter(None, (first, at)), default=None)
                last_pub = max(filter(None, (last_pub, at)), default=None)
        elif p.get("status") in ("scheduled", "sent", "queued", "sending"):
            sch.add(p["rv_id"])
            last = max(filter(None, (last, p.get("scheduled_for"))), default=None)
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if r.get("published_at") and r.get("status") != "removed" and r.get("rv_id"):
            pub.add(r["rv_id"])
    sch -= pub
    return {"want": want, "published": len(pub), "scheduled": len(sch), "assigned_only": 0,
            "covered": len(pub) + len(sch) >= want, "last_at": last or last_pub,
            "first_published_at": first, "last_published_at": last_pub,
            "published_rvs": sorted(pub), "scheduled_rvs": sorted(sch)}   # simfix-1202: which RVs, so a count elsewhere never doubles


def test_credit_room(now=None) -> dict:
    """simfix-1202 SIM-4b: may a test (Stage A, its repairs) start Reel jobs now? The one home of that question for every starter of
    test Reels (today: the hourly MAKE_REELS hand-out to the Producer). It asks job_starter.credit_room(kind="test"), which keeps
    production_credit_share of the daily credit cap for Production while a proven vertical has open posting slots (making2-1202).
    -> {ok, n, why}. n None (no caps file) = ok: the caller keeps its own caps. A room that cannot be asked = not ok (fail closed,
    as credit_room itself: nothing is released)."""
    try:
        import job_starter as JS
        r = JS.credit_room(now, kind="test") or {}
    except Exception as exc:  # noqa: BLE001  fail closed, with the reason
        return {"ok": False, "n": 0, "why": f"test credit room could not be read ({type(exc).__name__}): no test Reel jobs this hour"}
    n = r.get("n")
    if n is None:
        return {"ok": True, "n": None, "why": None}
    if n <= 0:
        return {"ok": False, "n": n, "why": r.get("why") or "no test credit room today"}
    return {"ok": True, "n": n, "why": None}


TEST_ROOM_FRESH_H = 2   # stagea-room-1202 SIM-9: the bridge reads an older block as stale (the hourly autopilot writes it; TARGET)
_ROOM_STAGES = ("stage_a", "usr_repair", "pvr_repair")   # = autoloop.STAGE_A: the Tests whose Reel jobs the room bounds


def test_room_block(now=None, *, room=None, tests=None, cards=None, tests_reader=None, cards_reader=None) -> dict:
    """stagea-room-1202 SIM-9: the test credit room as the dot-bridge reads it. autoloop.write_effective mirrors it into
    /var/lib/dot-bridge/autopilot_effective.json ("test_room"); the bridge's draft() and approve() refuse a job for one of these
    Tests (or carrying one of their EC cards) once the test Reel jobs created since read_at reach n. A block of another UTC day,
    older than fresh_h, or missing = the bridge refuses test drafts. n None = no credit cap file (the bridge keeps its own caps).
    Read only. Anything that cannot be read = n 0 (fail closed, as test_credit_room)."""
    from datetime import datetime as _dt, timezone as _tz
    now = now or _dt.now(_tz.utc)
    u = now.astimezone(_tz.utc)
    out = {"day": u.strftime("%Y-%m-%d"), "read_at": u.strftime("%Y-%m-%dT%H:%M:%SZ"), "fresh_h": TEST_ROOM_FRESH_H, "n": 0,
           "why": None, "daily_limit": None, "tests": [], "ec_ids": [],
           "owner": "core/job_starter.credit_room(kind=test), mirrored by next_test.test_room_block (SIM-9)"}
    try:
        if room is None:
            import job_starter as JS
            room = JS.credit_room(now, kind="test") or {}
        if tests is None:
            if tests_reader is None:
                import state as S
                tests_reader = S.get_campaigns
            tests = tests_reader() or []
        if cards is None:
            if cards_reader is None:
                import reel_workspace as RW
                cards_reader = lambda: RW._read().get("cards") or []   # noqa: E731
            cards = cards_reader() or []
    except Exception as exc:  # noqa: BLE001
        out["why"] = f"test room unreadable ({type(exc).__name__}: {str(exc)[:120]}): no test Reel jobs"
        return out
    ids = sorted({str(t.get("id")) for t in tests if isinstance(t, dict) and t.get("id") and t.get("ofm_stage") in _ROOM_STAGES
                  and not t.get("archived") and not t.get("failed")})
    ecs = sorted({str(c.get("id")) for c in cards if isinstance(c, dict) and c.get("id")
                  and not (c.get("workspace") or {}).get("deleted_at") and not (c.get("workspace") or {}).get("archived_at")
                  and any(isinstance(a, dict) and a.get("test_id") in ids for a in (c.get("workspace") or {}).get("test_assignments") or [])})
    n = room.get("n")
    out.update(tests=ids, ec_ids=ecs, daily_limit=room.get("daily_limit"), why=room.get("why"),
               n=(n if (n is None or (isinstance(n, int) and not isinstance(n, bool))) else 0))
    return out


def _step(code, title, why, *, owner=None, dot=None, proposal=None, priority=5):
    return {"code": code, "title": title, "why": why, "needs_owner": owner, "dot_tools": dot or [], "proposal": proposal,
            "priority": priority}


_ZID = re.compile(r"[0-9a-f]{24}")
_PROFILES: dict = {"at": 0.0, "rows": {}}


def _zernio_missing(acct, feed) -> list[str]:
    """Owner 2026-10-22: say exactly what is missing for Zernio instead of "finish the checklist"."""
    import time as _t
    if _t.time() - _PROFILES["at"] > 10:
        try:
            import funnels as _F
            _PROFILES.update(at=_t.time(), rows={p.get("id"): p for p in _F.profiles(include_archived=True)})
        except Exception:
            _PROFILES.update(at=_t.time(), rows={})
    zid = str((_PROFILES["rows"].get(acct) or {}).get("zernio_account_id") or "").strip()
    if not zid:
        return ["Zernio account id: empty on the Accounts page. Connect the account in Zernio, then paste its"
                " 24-character id (like 6ac0704905b4c2dc2d964e85) under Edit"]
    if not _ZID.fullmatch(zid):
        return [f'Zernio account id: "{zid}" is not a Zernio id (it looks like the Instagram handle). Replace it with the'
                " 24-character id from Zernio"]
    if feed and feed.get("error"):
        return [f"Zernio Reels feed: error for id {zid}: {str(feed['error'])[:120]}"]
    if not feed or not feed.get("updated_at"):
        return [f"Zernio Reels feed: none yet for id {zid}. Check the account shows as connected in Zernio; the feed fills in"
                " by itself after that"]
    return []


def _connect_step(acct, feed):
    miss = _zernio_missing(acct, feed)
    st = _step("CONNECT_ZERNIO", "Connect the account to Zernio before posting",
               ("Missing: " + "; ".join(miss) + ". " if miss else "") +
               "Its Reels can only be posted and read once it is connected. The rest of the launch checklist is done.",
               owner="connect the account in Zernio", priority=1)
    st.update(missing=miss, action={"kind": "open_accounts", "label": "Open checklist", "profile_id": acct})
    return st


# ------------------------------------------------------------------ helpers the guide uses
# hold-1113 (Vincent, Nov 13: "We only keep our current production cluster then proceed to get new sources in then let it produce new
# desires and cluster" + "Cancel them, wait for new"): every cluster that existed on Nov 13 except the Production ones (C2, C5) is held from
# Stage A ranking; new clusters made from new sources are not on the list, so they rank. Lift = set lifted_at in the file (owner's words).
HOLD_FILE = Path(__file__).resolve().parent.parent / "state" / "stage_a_hold.json"


def _hold_old(model: str | None = None) -> set:
    """upbank-1125 Task 0.8: the hold is per model (R-CLUSTER-PER-MODEL). model = that model's held clusters; None = held for every
    live model (one live model = the Nov 13 list, unchanged)."""
    try:
        d = json.loads(HOLD_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(d, dict) or d.get("lifted_at"):
        return set()
    import cluster_bank as CB
    return CB.held(model, d) if model else CB.held_all(d)


RANK_HOLD = None   # AUDIT_ENG fixes3 #1 (Nov 30): why the last rank_clusters() call offered nothing on purpose (a gate could not be read); None = no hold
_LIVE_DATA: list = []   # stagea2-1202: the cluster dataset the live guide read (rank_clusters treats exactly that object as live)


def _is_live_data(data) -> bool:
    """stagea2-1202 (Part 5): no data, or the live guide's own dataset = a live ranking (holds, bank gate, usable-first order). The
    guide passed its dataset on, so its park proposals ranked the old way ("next: C2", which already passed for her)."""
    return data is None or (bool(_LIVE_DATA) and data is _LIVE_DATA[-1])


def _slots_free(mine: list) -> int:
    """stagea2-1202 (Part 5). Pure. Free Stage A slots on one account: 0 while a Stage A challenger runs, else 3 minus the verticals
    that are running (a test with a verdict on record no longer holds a slot: camp_0029, closed NO RESULT Dec 1, still did)."""
    dec = lambda t: (((t.get("qualification_read") or {}).get("decision") or {}).get("value"))   # noqa: E731
    if any(t.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair", "c2") and not t.get("failed") and not dec(t) for t in mine):
        return 0
    running = {_cluster_id(t) for t in mine if t.get("ofm_stage") not in (None, "account_qualification") and not t.get("failed")
               and not dec(t)}
    return max(0, 3 - len(running))


def _final_key(x: dict) -> tuple:
    """The last sort of the ranking. rank_close (sheet_picks, setting stage_a_rank_closeness: how close the vertical's creators are to
    her on the market map) leads when it is set; without it this is the order as before (score, then score without heat, then id)."""
    return (-(x.get("rank_close") or 0), -x["score"], -(x["score"] - x.get("heat_points", 0)), x["cluster_id"])


# launch1202 C-VD01 (Vincent Dec 1 "Ok True"; AUDIT-vincent part 5): the Stage A order = most usable source Reels first (R-BANK-GATE's
# 18 usable is the floor), verticals that failed for her model skipped, ties to the fastest growth in the last four complete weeks;
# looks (closeness) and desire are notes only, never the order. Setting stage_a_rank_usable (state/upstream.json settings, verticals
# mode only): absent / not exactly true = the order as before (_final_key).
USABLE_SETTING = "stage_a_rank_usable"
USABLE_HOOK = None   # tests: fn() -> bool
RANK_SKIPPED: list = []   # the last usable_order() call: [{"vertical", "why"}] (the dry run reads it)


def _usable_order_on() -> bool:
    if USABLE_HOOK is not None:
        return bool(USABLE_HOOK())
    try:
        import test_close as _TC
        import verticals as _VTU
        return _TC.on(USABLE_SETTING) and _VTU.mode() == "verticals"
    except Exception:  # noqa: BLE001 - unreadable = as before
        return False


def _resolve_desire_key_safe(key: str) -> str:
    k = str(key or "").strip()
    if not k:
        return ""
    try:
        import desire_map as _DM
        return str(_DM.resolve_desire_key(k) or k).strip()
    except Exception:  # noqa: BLE001
        return k


def _test_us_pct_any(t: dict) -> float | None:
    v = _test_us_pct(t)
    if v is not None:
        return v
    qr = t.get("qualification_read") or {}
    sm = qr.get("summary") if isinstance(qr.get("summary"), dict) else {}
    for cand in (sm.get("usr"), sm.get("us_pct"), t.get("us_pct"), t.get("usr_pct")):
        n = _num(cand)
        if n is not None:
            return float(n)
    return None


def _test_pvr_pct(t: dict) -> float | None:
    qr = t.get("qualification_read") or {}
    for k in ("pvr", "pvr_pct", "profile_visit_rate", "weighted_pvr"):
        v = _num(qr.get(k))
        if v is not None:
            return float(v)
    sm = qr.get("summary") if isinstance(qr.get("summary"), dict) else {}
    for k in ("pvr", "pvr_pct"):
        v = _num(sm.get(k))
        if v is not None:
            return float(v)
    for k in ("pvr", "pvr_pct"):
        v = _num(t.get(k))
        if v is not None:
            return float(v)
    rows = [r for r in (qr.get("rows") or []) if isinstance(r, dict)]
    vals = [_num(r.get("pvr") if r.get("pvr") is not None else r.get("pvr_pct")) for r in rows]
    vals = [float(v) for v in vals if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def _desire_info_map(desire_map: dict | None) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not isinstance(desire_map, dict):
        return out
    for bucket in ("desires", "emerging"):
        raw = desire_map.get(bucket)
        if isinstance(raw, dict):
            items = [dict(v, key=k) if isinstance(v, dict) else {"key": k} for k, v in raw.items()]
        elif isinstance(raw, list):
            items = [x for x in raw if isinstance(x, dict)]
        else:
            items = []
        for d in items:
            rk = _resolve_desire_key_safe(d.get("key") or "")
            if rk and rk not in out:
                out[rk] = d
    return out


def desire_round_state(model: str | None, tests: list | None = None, st: dict | None = None,
                       accounts: list | None = None, desire_map: dict | None = None,
                       vmeta: dict | None = None, failed: set | None = None, now=None,
                       account: str | None = None) -> dict:
    """2-Round Stage A Desire -> Format state for a model (Wire #2)."""
    empty = {
        "has_starting_desires": False,
        "current_round": 1,
        "starting_desires": [],
        "winning_desires": [],
        "passing_verticals_count": 0,
        "compatible_next_desires": [],
        "per_desire": {},
    }
    if not model:
        return empty
    try:
        import models as M
        starting = M.starting_desires(model)
    except Exception:  # noqa: BLE001
        M = None
        starting = []
    if not starting:
        return empty

    from datetime import datetime as _dt, timezone as _tz
    import cluster_bank as CB
    import verticals as VT

    st = st if st is not None else CB.load()
    now = now or _dt.now(_tz.utc)
    floor = int(CB.gate_cfg()["usable"])
    card_pass: set = set()
    if failed is None:
        try:
            import sheet_picks as SP
            failed = set(SP._failed(model) or ())
        except Exception:  # noqa: BLE001
            failed = set()
        try:
            import judge as _J
            failed = set(failed) | set(_J.dropped_lanes(model) or ())
            card_pass = set(_J.passed_lanes(model) or ())
        except Exception:  # noqa: BLE001
            pass
    else:
        failed = set(failed)
    if tests is None:
        try:
            tests = M._campaigns() if M is not None else []
        except Exception:  # noqa: BLE001
            tests = []
    if accounts is None:
        try:
            accounts = M.accounts(M.load()) if M is not None else []
        except Exception:  # noqa: BLE001
            accounts = []
    if vmeta is None:
        try:
            vmeta = VT.verticals() or {}
        except Exception:  # noqa: BLE001
            vmeta = {}
    if desire_map is None:
        try:
            desire_map = json.loads((Path(__file__).resolve().parent.parent / "state" / "desire_map.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            desire_map = {}

    res = CB._resolver(st)
    weeks = CB._weeks_back(now, 4)
    desire_info = _desire_info_map(desire_map)
    failed_res = {res(str(c).upper()) for c in failed if c}
    card_pass_res = {res(str(c).upper()) for c in card_pass if c}

    def _dkey_of_cid(cid_key: str) -> str:
        raw = ((vmeta.get(cid_key) or {}).get("desire") if isinstance(vmeta, dict) else None) or ""
        return _resolve_desire_key_safe(raw)

    def _fmt_of_cid(cid_key: str) -> str:
        raw = ((vmeta.get(cid_key) or {}).get("format") if isinstance(vmeta, dict) else None) or ""
        return str(raw).strip().lower()

    # Map approved usable verticals to their resolved desire key and rank within each desire
    by_desire_formats: dict[str, list[dict]] = {}
    cand_cids: set[str] = set()
    if isinstance(vmeta, dict):
        for k in vmeta.keys():
            cand_cids.add(res(str(k).upper()))
    for cid in sorted(cand_cids):
        if not VT.is_vertical(cid, st):
            continue
        b = CB.bank_of(st, cid)
        usable = int((b.get("have") or {}).get("usable") or 0)
        if usable < floor:
            continue
        creators = int((b.get("have") or {}).get("creators") or 0)
        growth = sum(int((b.get("weeks") or {}).get(w) or 0) for w in weeks)
        dk = _dkey_of_cid(cid)
        if not dk:
            continue
        by_desire_formats.setdefault(dk, []).append({
            "cluster_id": cid,
            "usable": usable,
            "creators": creators,
            "format": _fmt_of_cid(cid),
            "growth_4w": growth,
        })

    peer_v: dict = {}
    if model:
        try:   # peerpos-1210: prioritize verticals/formats where similar-positioning creators do best
            import peer_positioning as _PP
            # acctpersona-1210: honor per-account Persona split-test override when account is known
            peer_v = _PP.vertical_peer_scores(model, st=st, vmeta=vmeta, account=account) or {}
        except Exception:  # noqa: BLE001
            peer_v = {}

    format_ranks: dict[str, int] = {}
    for dk, flist in by_desire_formats.items():
        for frow in flist:
            pv = peer_v.get(frow["cluster_id"]) or {}
            frow["peer_score"] = float(pv.get("peer_score") or 0.0)
        flist.sort(key=lambda r: (-round(float(r.get("peer_score") or 0.0), 2), -r["usable"], -r["growth_4w"], r["cluster_id"]))
        for idx, frow in enumerate(flist, 1):
            frow["format_rank_in_desire"] = idx
            format_ranks[frow["cluster_id"]] = idx

    hers = [t for t in (tests or []) if model and CB.model_of_test(t, accounts) == model and not t.get("archived")]

    per_desire: dict[str, dict] = {}
    for dkey in starting:
        d_formats = by_desire_formats.get(dkey) or []
        d_tests = [t for t in hers if _cluster_id(t) and _dkey_of_cid(res(_cluster_id(t))) == dkey]

        tested_cids: set[str] = set()
        passed_cids: set[str] = set()
        failed_cids_in_d: set[str] = set()
        active_non_failed = False
        read_passed = False

        for c in card_pass_res:
            if _dkey_of_cid(c) == dkey:
                tested_cids.add(c)
                passed_cids.add(c)
        for c in failed_res:
            if _dkey_of_cid(c) == dkey:
                tested_cids.add(c)
                failed_cids_in_d.add(c)

        for t in d_tests:
            tc = res(_cluster_id(t))
            tested_cids.add(tc)
            tres = CB.test_result(t)
            t_failed = bool(t.get("failed") or tres == "fail")
            t_passed = bool(tres == "pass" or (t.get("ofm_stage") == "production" and not t.get("failed")))
            us = _test_us_pct_any(t)
            pvr = _test_pvr_pct(t)
            if not t_failed and us is not None and pvr is not None and us >= 30.0 and pvr >= 2.5:
                read_passed = True
                t_passed = True
            if t_passed:
                passed_cids.add(tc)
            elif t_failed:
                failed_cids_in_d.add(tc)
            elif tc not in failed_res:
                active_non_failed = True

        di = desire_info.get(dkey) or {}
        own_v = (di.get("verification") or {}).get("own") if isinstance(di.get("verification"), dict) else {}
        own_v = own_v if isinstance(own_v, dict) else {}
        has_buyers = bool(di.get("has_verified_buyers") or own_v.get("has_verified_buyers"))

        round1_passed = bool(passed_cids) or read_passed or (model == "M1" and has_buyers)
        round1_running = (not round1_passed) and active_non_failed
        all_tried_failed = bool(tested_cids) and tested_cids.issubset(failed_cids_in_d | failed_res)
        round1_failed = (not round1_passed) and (not round1_running) and (
            all_tried_failed or di.get("truth_tier") == "empty_reach_or_weak"
        )
        if round1_passed:
            status = "round1_passed"
        elif round1_running:
            status = "round1_running"
        elif round1_failed:
            status = "round1_failed"
        else:
            status = "round1_pending"

        passed_formats = {_fmt_of_cid(c) for c in passed_cids if _fmt_of_cid(c)}
        # Round 2 strict guardrail: ONLY approved market verticals with usable>=floor, creators>=5,
        # and a strictly DIFFERENT format from format(s) already passed in Round 1 for this desire.
        round2_eligible: list[str] = []
        if round1_passed:
            seen_r2_fmts: set[str] = set(passed_formats)
            for frow in d_formats:
                fcid = frow["cluster_id"]
                ffmt = str(frow.get("format") or "").strip().lower()
                fcreators = int(frow.get("creators") or 0)
                if fcid in passed_cids:
                    continue
                if fcreators < 5:
                    continue
                if not ffmt or ffmt in seen_r2_fmts:
                    continue
                round2_eligible.append(fcid)
                seen_r2_fmts.add(ffmt)

        per_desire[dkey] = {
            "status": status,
            "round1_passed": round1_passed,
            "round1_running": round1_running,
            "round1_failed": round1_failed,
            "formats_total": len(d_formats),
            "formats_tested": len(tested_cids),
            "formats_passed": len(passed_cids),
            "passed_formats": sorted(passed_formats),
            "round2_eligible": round2_eligible[:2],
            "top_formats": [f["cluster_id"] for f in d_formats[:3]],
            "truth_tier": di.get("truth_tier"),
        }

    winning_desires = [dk for dk in starting if (per_desire.get(dk) or {}).get("round1_passed")]

    all_passed_cids: set[str] = set(card_pass_res)
    all_tested_cids: set[str] = set(card_pass_res) | set(failed_res)
    for t in hers:
        raw_tc = _cluster_id(t)
        if not raw_tc:
            continue
        tc = res(raw_tc)
        all_tested_cids.add(tc)
        tres = CB.test_result(t)
        t_failed = bool(t.get("failed") or tres == "fail")
        t_passed = bool(tres == "pass" or (t.get("ofm_stage") == "production" and not t.get("failed")))
        us = _test_us_pct_any(t)
        pvr = _test_pvr_pct(t)
        if not t_failed and us is not None and pvr is not None and us >= 30.0 and pvr >= 2.5:
            t_passed = True
        if t_passed:
            all_passed_cids.add(tc)

    passing_verticals_count = len(all_passed_cids)
    has_any_round2 = any(bool(v.get("round2_eligible")) for v in per_desire.values())

    compatible_next_desires: list[dict] = []
    if passing_verticals_count < 2 and not has_any_round2:
        compat = (desire_map.get("compatibility") if isinstance(desire_map, dict) else None) or {}
        anchors = list(winning_desires) if winning_desires else [
            dk for dk in starting if not (per_desire.get(dk) or {}).get("round1_failed")
        ]
        tested_desires = set(starting)
        for tc in all_tested_cids:
            dk_t = _dkey_of_cid(tc)
            if dk_t:
                tested_desires.add(dk_t)
        if isinstance(compat, dict) and anchors:
            for cand in compat.keys():
                if cand in tested_desires:
                    continue
                di_c = desire_info.get(cand) or {}
                if di_c.get("truth_tier") == "empty_reach_or_weak":
                    continue
                matched_anchors: list[str] = []
                overlaps: list[float] = []
                shared_counts: list[int] = []
                has_clash = False
                for anc in anchors:
                    edge = (compat.get(anc) or {}).get(cand) or (compat.get(cand) or {}).get(anc)
                    if not isinstance(edge, dict):
                        has_clash = True
                        break
                    etier = str(edge.get("tier") or "")
                    if etier == "proven_stack":
                        matched_anchors.append(anc)
                        overlaps.append(float(edge.get("overlap_pct") or 0.0))
                        shared_counts.append(int(edge.get("shared_creators") or 0))
                    elif etier == "clash_or_unproven":
                        has_clash = True
                if has_clash:
                    continue
                if winning_desires and len(matched_anchors) < len(winning_desires):
                    continue
                if not matched_anchors:
                    continue
                compatible_next_desires.append({
                    "key": cand,
                    "name": di_c.get("name") or cand.replace("_", " "),
                    "truth_tier": di_c.get("truth_tier"),
                    "with_desires": matched_anchors,
                    "min_overlap_pct": min(overlaps) if overlaps else 0.0,
                    "min_shared_creators": min(shared_counts) if shared_counts else 0,
                    "tier": "proven_stack",
                    "has_usable_verticals": bool(by_desire_formats.get(cand)),
                })
            compatible_next_desires.sort(
                key=lambda r: (
                    -int(r["has_usable_verticals"]),
                    -float(r["min_overlap_pct"]),
                    -int(r["min_shared_creators"]),
                    r["key"],
                )
            )
            compatible_next_desires = compatible_next_desires[:5]

    current_round = (
        2
        if (
            any(v["round1_passed"] for v in per_desire.values())
            and all(v["status"] != "round1_pending" for v in per_desire.values())
        )
        else 1
    )
    return {
        "has_starting_desires": True,
        "current_round": current_round,
        "starting_desires": list(starting),
        "winning_desires": winning_desires,
        "passing_verticals_count": passing_verticals_count,
        "compatible_next_desires": compatible_next_desires,
        "per_desire": per_desire,
        "format_ranks": format_ranks,
        "peer_verticals": peer_v,
    }


def usable_order(rows: list, model: str | None, tests: list, st: dict | None = None, now=None, failed: set | None = None,
                 accounts: list | None = None, desire_map: dict | None = None, vmeta: dict | None = None,
                 account: str | None = None) -> list:
    """Pure over its inputs once read. Keeps verticals only (R-VERTICAL closed list; open ground and old cluster ids are never a Stage A
    pick), skips a vertical failed for her model (one R-STAGEA-POP-RETRY row kept), passed for her or in Production for her (R-EXPLORE:
    a vertical that passed is never tested again), and one under R-BANK-GATE's usable floor; sorts by usable stock, then new usable sources
    in the last 4 complete weeks, then id. Each kept row says why it stands where it does."""
    from datetime import datetime as _dt, timezone as _tz
    import cluster_bank as CB
    import verticals as VT
    st = st if st is not None else CB.load()
    now = now or _dt.now(_tz.utc)
    floor = int(CB.gate_cfg()["usable"])
    card_pass = set()
    if failed is None:
        import sheet_picks as SP
        failed = SP._failed(model) if model else set()
        if model:
            try:   # judge-1203 part 2: the verdict cards (a fail drops the lane for her look; a pass is never tested again)
                import judge as _J
                failed = set(failed) | _J.dropped_lanes(model)
                card_pass = _J.passed_lanes(model)
            except Exception:  # noqa: BLE001  unreadable cards = the tests' own record, as before
                pass
    if accounts is None:
        try:
            import models as M
            accounts = M.accounts(M.load())
        except Exception:  # noqa: BLE001
            accounts = []
    _raw_res = CB._resolver(st)
    def _canon_vert_v7v8(x):
        c = _raw_res(x)
        return VT.canonical_id(c) if hasattr(VT, "canonical_id") else c
    res = _canon_vert_v7v8
    hers = [t for t in tests or [] if model and CB.model_of_test(t, accounts) == model and not t.get("archived")]
    done = {res(_cluster_id(t)) for t in hers if _cluster_id(t) and (CB.test_result(t) == "pass" or (
        t.get("ofm_stage") == "production" and not t.get("failed")))}
    done |= {res(c) for c in card_pass}
    weeks = CB._weeks_back(now, 4)
    if vmeta is None:
        try:
            vmeta = VT.verticals() or {}
        except Exception:
            vmeta = {}
    if desire_map is None:
        try:
            desire_map = json.loads((Path(__file__).resolve().parent.parent / "state" / "desire_map.json").read_text(encoding="utf-8"))
        except Exception:
            desire_map = {}
    desire_info = _desire_info_map(desire_map)

    def _desire_of(cid_key: str, row: dict | None = None) -> str:
        dk = ((vmeta.get(cid_key) or {}).get("desire") if isinstance(vmeta, dict) else None) or ""
        if not dk and isinstance(row, dict) and isinstance(row.get("desire_tag"), dict):
            dk = row["desire_tag"].get("key") or ""
        return _resolve_desire_key_safe(str(dk or "").strip())

    model_desires = set()
    for t in hers:
        if t.get("failed"):
            continue
        tc = res(_cluster_id(t)) if _cluster_id(t) else ""
        dk = _desire_of(tc)
        if dk:
            model_desires.add(dk)
    for dc in done:
        dk = _desire_of(dc)
        if dk:
            model_desires.add(dk)

    rstate = desire_round_state(
        model, tests=tests, st=st, accounts=accounts, desire_map=desire_map, vmeta=vmeta, failed=failed, now=now, account=account
    ) if model else {"has_starting_desires": False, "current_round": 1, "starting_desires": [], "per_desire": {}}
    has_starting = bool(rstate.get("has_starting_desires"))
    starting = list(rstate.get("starting_desires") or [])
    winning_desires = set(rstate.get("winning_desires") or [])
    compat_next_keys = [
        str(c.get("key") or "")
        for c in (rstate.get("compatible_next_desires") or [])
        if isinstance(c, dict) and c.get("key")
    ]
    compat_next_set = set(compat_next_keys)
    per_desire = rstate.get("per_desire") or {}
    format_ranks = dict(rstate.get("format_ranks") or {})
    peer_verticals = dict(rstate.get("peer_verticals") or {})
    if model and not peer_verticals:
        try:
            import peer_positioning as _PP
            peer_verticals = _PP.vertical_peer_scores(model, st=st, vmeta=vmeta, account=account) or {}
        except Exception:  # noqa: BLE001
            peer_verticals = {}

    keep, skipped = [], []
    for x in rows:
        cid = res(str(x.get("cluster_id") or "").upper())
        if not VT.is_vertical(cid, st):
            skipped.append({"vertical": cid, "why": "not a vertical (open ground or an old cluster id)"})
            continue
        if cid in failed and not x.get("pop_retry"):
            skipped.append({"vertical": cid, "why": "failed for her"})
            continue
        if cid in done:
            skipped.append({"vertical": cid, "why": "passed or in Production for her"})
            continue
        b = CB.bank_of(st, cid)
        usable = int((b.get("have") or {}).get("usable") or 0)
        growth = sum(int((b.get("weeks") or {}).get(w) or 0) for w in weeks)
        if usable < floor:
            skipped.append({"vertical": cid, "why": f"{usable} usable source Reels, under the {floor} floor (R-BANK-GATE)"})
            continue
        dkey = _desire_of(cid, x)
        untested = bool(dkey) and (dkey not in model_desires)
        di = desire_info.get(dkey) or {}
        cpick = bool(di.get("contrarian_pick"))
        cscore = round(float(di.get("contrarian_score") or 0.0), 2)
        notes = [n for n in (x.get("closeness_why"), dkey or None) if n]
        why_parts = []
        if untested and cpick:
            why_parts.append(f"untested contrarian desire {dkey} (cscore {cscore:g})")
        elif untested:
            why_parts.append(f"untested desire {dkey} (cscore {cscore:g})")
        elif cpick:
            why_parts.append(f"contrarian desire {dkey} (cscore {cscore:g})")
        elif dkey:
            why_parts.append(f"active/tested desire {dkey} (cscore {cscore:g})")
        why_parts.append(f"{usable} usable source Reels; {growth} new in the last 4 weeks")
        keep.append({**x, "usable": usable, "growth_4w": growth,
                     "desire_key": dkey or None, "untested_desire": untested,
                     "contrarian_pick": cpick, "contrarian_score": cscore,
                     "order_why": "; ".join(why_parts) + (f" (notes: {'; '.join(map(str, notes))})" if notes else "")})

    if has_starting:
        # Fill any missing format_rank_in_desire for kept rows not present in vmeta
        by_dk_fallback: dict[str, list[dict]] = {}
        for row in keep:
            dk = row.get("desire_key") or ""
            if dk:
                by_dk_fallback.setdefault(dk, []).append(row)
        for dk, rlist in by_dk_fallback.items():
            rlist.sort(key=lambda r: (-r["usable"], -r["growth_4w"], str(r["cluster_id"])))
            for idx, r in enumerate(rlist, 1):
                cid_k = res(str(r.get("cluster_id") or "").upper())
                if cid_k not in format_ranks:
                    format_ranks[cid_k] = idx

        # Dec 9 CEO fix: also detect non-starting desires where this model ALREADY has a passed/Production vertical
        # (so distinct-format Round 2 expansions like C5 -> V-3 promote to Tier 2) AND desires with an active unpassed Stage A.
        passed_fmts_by_desire: dict[str, set[str]] = {}
        running_unpassed_desires: set[str] = set()
        for dc in done:
            dk_d = _desire_of(dc)
            fmt_d = str(((vmeta.get(dc) or {}).get("format")) or "").strip().lower()
            if dk_d:
                passed_fmts_by_desire.setdefault(dk_d, set())
                if fmt_d:
                    passed_fmts_by_desire[dk_d].add(fmt_d)
        for t in hers:
            if t.get("failed") or t.get("end"):
                continue
            tc = res(_cluster_id(t)) if _cluster_id(t) else ""
            if not tc:
                continue
            dk_t = _desire_of(tc)
            if not dk_t:
                continue
            if t.get("ofm_stage") == "stage_a" and CB.test_result(t) != "pass":
                if dk_t not in passed_fmts_by_desire:
                    running_unpassed_desires.add(dk_t)

        filtered_keep = []
        for row in keep:
            cid_k = res(str(row.get("cluster_id") or "").upper())
            dkey = row.get("desire_key") or ""
            is_starting = dkey in starting
            pinfo = per_desire.get(dkey) or {}
            status = str(pinfo.get("status") or "")
            truth_tier = (desire_info.get(dkey) or {}).get("truth_tier")
            frank = int(format_ranks.get(cid_k) or 99)
            row_fmt = str(((vmeta.get(cid_k) or {}).get("format")) or "").strip().lower()
            row_creators = int((CB.bank_of(st, cid_k).get("have") or {}).get("creators") or 0)

            # HARD 2-ROUND GUARDRAIL: Never open Format #2+ of an unpassed desire (round1_pending / round1_running)
            if frank > 1 and (
                (is_starting and status in ("round1_pending", "round1_running"))
                or (dkey in running_unpassed_desires)
                or (dkey in compat_next_set and dkey not in passed_fmts_by_desire)
            ):
                skipped.append({
                    "vertical": cid_k,
                    "why": f"waiting on Round 1 verdict for {dkey} (format #{frank} only opens in Round 2 after Format #1 passes)",
                })
                continue

            is_compat_next = bool(dkey in compat_next_set and frank == 1)
            is_proven_distinct_r2 = bool(
                dkey in passed_fmts_by_desire
                and row_fmt
                and row_fmt not in passed_fmts_by_desire[dkey]
                and row_creators >= 5
            )
            if pinfo.get("round1_failed") or truth_tier == "empty_reach_or_weak":
                round_tier = 4
                round_label = "Deprioritized (Weak / Failed Round 1)"
            elif is_starting and status in ("round1_pending", "round1_running") and frank == 1:
                round_tier = 1
                round_label = "Round 1 · Format #1"
            elif (is_starting and pinfo.get("round1_passed") and cid_k in (pinfo.get("round2_eligible") or [])) or is_proven_distinct_r2:
                round_tier = 2
                round_label = "Round 2 · Distinct Market Format"
            elif is_compat_next:
                round_tier = 2
                round_label = "Round 2 · Compatible Next Desire"
            else:
                round_tier = 3
                round_label = "Open Exploration"

            row["round_tier"] = round_tier
            row["round_label"] = round_label
            row["format_rank_in_desire"] = frank
            row["is_starting_desire"] = is_starting
            row["is_winning_desire"] = bool(dkey in winning_desires or dkey in passed_fmts_by_desire)
            row["is_compatible_next_desire"] = is_compat_next
            pv = peer_verticals.get(cid_k) or {}
            row["peer_score"] = round(float(pv.get("peer_score") or 0.0), 2)
            row["peer_creators"] = int(pv.get("peer_creators") or 0)
            row["peer_top"] = list(pv.get("top_peers") or [])[:3]
            row["truth_tier"] = truth_tier
            _pwhy = f"; {pv['why']}" if pv.get("why") else ""
            row["order_why"] = f"{round_label} (format #{frank}){_pwhy}; {row['order_why']}"
            filtered_keep.append(row)
        keep[:] = filtered_keep

        keep.sort(key=lambda x: (
            x["round_tier"],
            -round(float(x.get("peer_score") or 0.0), 2),
            starting.index(x["desire_key"]) if x.get("desire_key") in starting else 999,
            x["format_rank_in_desire"],
            -int(x["untested_desire"]),
            -int(x["contrarian_pick"]),
            -float(x["contrarian_score"]),
            -x["usable"],
            -x["growth_4w"],
            str(x["cluster_id"]),
        ))
    else:
        for row in keep:
            pv = peer_verticals.get(row["cluster_id"]) or {}
            row["peer_score"] = round(float(pv.get("peer_score") or 0.0), 2)
            row["peer_creators"] = int(pv.get("peer_creators") or 0)
            row["peer_top"] = list(pv.get("top_peers") or [])[:3]
            if pv.get("why"):
                row["order_why"] = f"{pv['why']}; {row['order_why']}"
        keep.sort(key=lambda x: (-round(float(x.get("peer_score") or 0.0), 2), -int(x["untested_desire"]), -int(x["contrarian_pick"]), -float(x["contrarian_score"]), -x["usable"], -x["growth_4w"], str(x["cluster_id"])))
    RANK_SKIPPED[:] = skipped
    return keep


def rank_clusters(account_id: str | None, tests: list[dict], data: dict | None = None, exclude: set | None = None,
                  limit: int = 3, live: bool | None = None) -> list[dict]:
    """Next clusters to try on an account (testing-flow section 1). live=True: `data` is the live dataset a caller read once for many
    accounts (speed2-1203, slot_plan): ranked exactly as with data=None; live=None: the rule below."""
    _live_rank = True if live else _is_live_data(data)   # hold-1113: live ranking = no fixture data passed in (stagea2-1202: or the live guide's own)
    if data is None:
        import cluster_intelligence as CI
        data = CI.dataset()
    exclude = set(exclude or ())
    try:   # v182 (Vincent 2026-10-26 17:36 ICT "we are not making any C10 jobs"): clusters excluded from job creation
        import job_exclusions as JX
        exclude |= set(JX.clusters())
    except Exception:
        pass
    if _live_rank:   # hold-1113: live ranking only (callers pass no fixture data); Stage A only on clusters made from new sources
        try:   # upbank-1125: the account's own model's hold only
            import cluster_bank as _CB
            _model = _CB.model_of_account(account_id)
        except Exception:  # noqa: BLE001
            _model = None
        exclude |= _hold_old(_model)
    global RANK_HOLD
    _bank_ok = RANK_HOLD = None
    try:   # upbank-1125 Task 2.3 (R-BANK-GATE): first tests only on bank clusters, so autopilot + the Strategist's card obey it (audit 15)
        import cluster_bank as _CBG
        if _CBG.bank_on():
            _stg, _maing = _CBG.load(), _CBG.main_posting()
            _bank_ok = lambda c: str(c or "").upper() in _maing or _CBG.in_bank(c, _stg)   # noqa: E731
        else:   # bank_on() also says False when its switch cannot be read: the same switch, read strictly, raises then (held below)
            import upstream_switches as _USG
            _USG.on_strict("bank_gate")
    except Exception as exc:  # noqa: BLE001  AUDIT_ENG fixes3 #1 (Nov 30): an error HOLDS the pick (no cluster passes), never removes the gate
        RANK_HOLD = f"the bank gate could not be read ({type(exc).__name__}: {str(exc)[:120]}): no cluster is offered until it reads"
        _bank_ok = lambda c: False   # noqa: E731
    if _live_rank:   # verdicts5 change 3b (Vincent 2026-12-01): a vertical whose first 9 Production Reels did not hold for her model
        try:         # (core/pos_confirm not_held) stays not proven and is never her Stage A pick again: her next Stage A goes to the next
            import pos_confirm as _PCF   # approved vertical (R-PULL-IN-PRODUCTION "one vertical low -> swap the vertical"); other models keep it
            exclude |= set(_PCF.not_held_for(_model))
        except Exception as exc:  # noqa: BLE001  unreadable = no pick (hold), never a re-test of a vertical that did not hold
            RANK_HOLD = f"the Production check (pos_confirm) could not be read ({type(exc).__name__}: {str(exc)[:120]}): no vertical is offered until it reads"
            _bank_ok = lambda c: False   # noqa: E731
    mine = [t for t in tests if t.get("profile_id") == account_id and not t.get("archived")]
    active = {_cluster_id(t) for t in mine if t.get("ofm_stage") not in (None, "account_qualification") and not t.get("failed")}
    parked = {_cluster_id(t) for t in mine if t.get("failed") or t.get("next_test_status") == "parked"
              or ((t.get("qualification_read") or {}).get("decision") or {}).get("value") in ("FAIL", "PARK")
              or t.get("parked")}
    _retry = {}
    if parked:   # ap1129 TR change 4 (R-STAGEA-POP-RETRY, only while in force): a cluster failed with a pop may come back ONCE for her
        try:     # model, ranked by the normal score below (no bonus, no penalty of its own); rule off = {} = today
            import stagea_retry as _SR
            _retry = _SR.retry_for_account(account_id, {c for c in parked if c})
        except Exception:  # noqa: BLE001 - never blocks a pick
            _retry = {}
        parked = parked - set(_retry)
    _alias = None
    try:   # vert_finish fold (Nov 30, setting vert_rank_alias, verticals mode only): a variation merged into a vertical (NC8 -> C5)
        import verticals as _VTA   # passes the bank gate through the alias; it is never offered as its own pick (its vertical is)
        if _live_rank and _VTA.finish_on("vert_rank_alias"):   # live ranking only: fixture data (tests) is not read through live merges
            try:
                import cluster_bank as _CBA
                _alias = _CBA._resolver(_CBA.load())
            except Exception:  # noqa: BLE001 - cluster file unreadable: the bank gate above already holds every pick
                _alias = None
    except Exception:  # noqa: BLE001
        _alias = None
    out = []
    _usable_on = _live_rank and _usable_order_on()
    _rows = list(data.get("clusters") or [])
    if _usable_on:   # launch1202 (H01): an approved vertical (V-1 and up) has no cluster_intelligence row: it is offered too
        _have = {str(c.get("id") or "").upper() for c in _rows}
        try:
            import verticals as _VTN
            for _vid in _VTN.verticals():
                if _vid not in _have:
                    _rows.append({"id": _vid, "label": _VTN.display_name(_vid, desire=False), "evidence_level": "", "primary_role": ""})
        except Exception:  # noqa: BLE001 - the list unreadable: the old rows only
            pass
    for c in _rows:
        cid = c.get("id")
        if _alias is not None and _alias(cid) != str(cid or "").upper():
            continue
        level = str(c.get("evidence_level") or "").upper()
        base = next((v for k, v in LEVEL_RANK.items() if level.startswith(k)), 0)
        if cid in exclude or cid in parked or cid in active or base < 0:
            continue
        if _bank_ok is not None and not _bank_ok(cid):
            continue
        crit = ((c.get("assessment") or {}).get("criteria")) or {}
        score = base * 10 + GRADE.get((crit.get("brand_fit") or {}).get("grade"), 0) * 3 \
            + GRADE.get((crit.get("icp_fit") or {}).get("grade"), 0) * 2 \
            + (5 if (c.get("operator_selection") or {}).get("status") else 0)
        out.append({"cluster_id": cid, "label": c.get("label"), "evidence_level": c.get("evidence_level"),
                    "primary_role": c.get("primary_role"), "score": score,
                    "owner_selected": bool((c.get("operator_selection") or {}).get("status"))})
        if cid in _retry:   # ap1129 TR change 4: the one retry, with why and the failed batch it follows
            out[-1]["pop_retry"] = {k: _retry[cid].get(k) for k in ("failed_test", "why", "winners", "fresh")}
    # Portfolio balance (testing-flow section 1): 2-3 Character/Conversation + 1-2 Reach clusters per account.
    roles = {}
    for c in data.get("clusters") or []:
        roles[c.get("id")] = str(c.get("primary_role") or "")
    active_roles = [roles.get(c, "") for c in active]
    char = sum(r in ("Character", "Conversation") for r in active_roles)
    reach = sum(r == "Reach" for r in active_roles)
    for x in out:
        r = str(x.get("primary_role") or "")
        if (r in ("Character", "Conversation") and char < 2) or (r == "Reach" and reach < 1 and char >= 2):
            x["score"] += 4
            x["balance"] = "fills the portfolio mix"
        elif not r:
            x["balance"] = ("role not set: Vincent chooses; Strategist records. The Strategist proposes it (Reach / Character / Conversation / Conversion Support)"
                            " and records Vincent's call with marketing_cluster_evidence_review (primary_role, his words in"
                            " owner_instruction) before choosing")
    out.sort(key=lambda x: (-x["score"], x["cluster_id"]))
    try:   # v224: the market desire of each cluster + its bank strength (shown on the pick; never reorders it)
        import market_desire as MD
        MD.annotate(out)
    except Exception:
        pass
    # 2026-11-06 PC-Claude, build b16 (Vincent approved: "desire and positioning verdicts choose the next cluster; untested desires
    # first"): an untested desire +6, a validated one +4, one still testing 0, a failed one -10; then re-rank.
    DESIRE_BONUS = {"untested": 6, "validated": 4, "testing": 0, "failed": -10}
    for x in out:
        st = str(((x.get("desire_tag") or {}).get("status")) or "").lower()
        if st in DESIRE_BONUS:
            x["score"] += DESIRE_BONUS[st]
            x["desire_steer"] = f"{st} desire {DESIRE_BONUS[st]:+d}"
    # [PC Claude 2026-11-07 trends] Vincent 2026-11-07 ~19:45 ICT "yes" (to: "With Autopilot on, should heat change which cluster the bots start next?"):
    # market heat from the Sourcing trends = min(10, round((lift-1)*5)) x trend_rank_weight (state/trend_settings.json), only with
    # 20+ Reels in 14 days and lift > 1; stale (> 3 days) or failing data = 0, never blocks a pick. A tie made by heat goes to the
    # cluster with the higher score without heat (evidence first).
    try:
        import market_trends as MT
        MT.annotate_heat(out)
    except Exception:  # noqa: BLE001
        pass
    if _live_rank:   # ap1128 G1 Task 6.2: the sourcing machine's hook (switch picks_stage_a + her sourcing scope auto; else nothing):
        try:         # a cluster failed for her model is never offered again; a machine-born cluster says where it came from
            import sheet_picks as _SP
            _SP.annotate_rank(out, _model, tests)
        except Exception:  # noqa: BLE001 - never blocks a pick
            pass
    if _usable_on:   # launch1202 C-VD01: most usable Reels first (gate 18), her failed / Production verticals skipped, ties on growth
        try:
            out[:] = usable_order(out, _model, tests, account=account_id)
        except Exception as exc:  # noqa: BLE001 - unreadable bank = no pick (hold), never the old look-first order by accident
            RANK_HOLD = f"the usable-Reels order could not be read ({type(exc).__name__}: {str(exc)[:120]}): no vertical is offered until it reads"
            out[:] = []
    else:
        out.sort(key=_final_key)
    slots = _slots_free(mine)   # stagea2-1202: a decided test frees its slot
    return [{**x, "account_slots_free": slots} for x in out[:limit]]   # limit: 2026-11-06 fork C (exploration slot scans all)


def us_package_suggestion(cluster: str | None) -> dict:
    """A US package from the positive USR library for this cluster, else the fields to choose."""
    try:
        import usr_evidence as UE
        lib = UE.positive_library(cluster=cluster) if cluster else {"combinations": []}
        combos = lib.get("combinations") or []
    except Exception:
        combos = []
    change = usr_repair_fields()   # wrapup-1202 C-VD11: R-FIX-SIZE never swaps the background
    if combos:
        best = combos[0]
        return {"source": "positive USR library", "combination": {k: best.get(k) for k in ("key", "usr", "reach", "elements") if k in best},
                "change": change}
    if change != US_PACKAGE_FIELDS:
        return {"source": "no positive combination yet for this cluster: a rated outfit from her look store + obvious US cues in the "
                          "existing background (the background itself is never swapped, R-FIX-SIZE); language, music and CTA stay as "
                          "in the source Reel", "change": change}
    return {"source": "no positive combination yet for this cluster: choose a US package (US outfit, US setting/background, "
                      "presentation); language, music and CTA stay as in the source Reel", "change": US_PACKAGE_FIELDS}


def repair_draft(test: dict, kind: str, *, ecs=None, cluster=None, package=None) -> dict:
    """Concrete, unsent repair plan (owner 2026-10-19): keep the source ECs, new RVs of the SAME ECs with only the
    package changed, a variables declaration and a Reels Factory job draft. Nothing is created or sent here: dot shows
    it, the owner approves the package, then dot creates the repair Test, declares and drafts the job."""
    usr = kind in ("usr_repair", "production_usr_repair")
    change = usr_repair_fields() if usr else CURIOSITY_FIELDS   # wrapup-1202 C-VD11 (R-FIX-SIZE: background never swapped)
    keep = [f for f in SOURCE_LOCKED if f not in change] + [f for f in US_PACKAGE_FIELDS if f not in change] if usr else \
        [f for f in ("situation", "trigger", "setting_background", "music") if f not in change]
    v2 = usr and change == USR_REPAIR_FIELDS
    ecs = sorted(ecs or [])
    design = test.get("test_design") or {}
    stage = test.get("ofm_stage") or "stage_a"
    # Owner 2026-10-19: repairs use the same EC x RV design as Stage A (core/test_design FOLLOWS_STAGE_A: 3 x 2 = 6 Reels),
    # with the OFM repair reach floor (3,000 combined).
    stage_key = "usr_repair" if usr else "pvr_repair"
    try:
        import test_design as TD
        snap = TD.snapshot(stage_key) or {}
    except Exception:
        snap = {}
    rvs_per_ec = int(snap.get("rvs_per_ec") or design.get("rvs_per_ec") or 2)
    need = int(snap.get("reels") or (len(ecs) * rvs_per_ec if ecs else 6))
    rule = {"combined_reach": 3000}
    axis = "us_package" if usr else "curiosity_package"
    rvs = [{"ec_id": ec, "rv": "new RV {} of {}".format(i + 1, ec), "keep": keep,
            "change": {f: (package or {}).get(f, USR_REPAIR_TEXT[f] if v2 else "owner to choose") for f in change}}
           for ec in ecs for i in range(rvs_per_ec)]
    brief = ("{} for {} ({}): keep source ECs {} exactly; make {} new RVs per EC changing only {}. {} stay as in the source "
             "Reel. {} Reels for the repair sample.").format(
                 "USR repair" if usr else "PVR repair", test.get("id"), cluster or test.get("strategy_cluster") or "cluster",
                 ", ".join(ecs) or "(map the ECs first)", rvs_per_ec, ", ".join(change), ", ".join(keep), len(rvs) or design.get("reels"))
    if v2:
        brief += " The background itself is never swapped: the US cues go into the existing background, obvious at a glance (R-FIX-SIZE)."
    return {"kind": kind, "status": "draft - owner approval required, nothing sent",
            "blocked": None if ecs else "map the source EC ids on the original Test's Reels first (lineage is never guessed)",
            "repair_test": {"supersedes_test_id": test.get("id"), "ofm_stage": "usr_repair" if usr else "pvr_repair",
                            "source_stage": stage, "repair": kind, "profile_id": test.get("profile_id"),
                            "strategy_cluster": cluster or test.get("strategy_cluster"),
                            "sample": {"reels": len(rvs) or need, "combined_reach": rule.get("combined_reach")},
                            "test_design": {**design, "rvs_per_ec": rvs_per_ec, "reels": len(rvs) or need}},
            "rvs": rvs,
            "declaration": {"tool": "marketing_test_variables_declare", "test_id": "<the new repair Test>",
                            "changed": change, "hypothesis": "Same ECs; changing only {} lifts {}.".format(", ".join(change), "organic US share" if usr else "profile visits")},
            "job": {"tool": "bridge_draft_job", "args": {
                "workstream": "production" if kind == "production_usr_repair" else stage if stage in ("stage_a", "stage_b") else "stage_a",
                "human_owner": "Vincent", "marketing_test": "<the new repair Test>", "account": test.get("profile_id"),
                "brief_text": brief, "plan": {"ecs": ecs, "rvs": len(rvs), "rv_edit_axis": axis,
                                               "evaluation_clock": "actual_publication", "missing_geography": "UNSCORED"}}},
            "rules": ["New RVs bind to the SAME EC ids; never invent EC/RV bindings.",
                      "Approving the package and the generation stays with the owner.", "One repair per KPI per Test."]}


def ec_strength(test: dict, verdict: dict | None = None) -> dict:
    """Per EC: Reels read, attention passes, strong / qualified. The evaluator's own EC results win when it has them
    (they include reached/views <= the frozen baseline reached/views, signed by Vincent 2026-10-25, and validity); otherwise a local estimate (Views >= 1.5x baseline, skip <= 40%)."""
    att = (((verdict or {}).get("measurements") or {}).get("attention") or {})
    rows = att.get("execution_concepts") if isinstance(att, dict) else None
    if rows:
        return {r["id"]: {"reels": r.get("variant_count"), "attention_pass": r.get("attention_passing_variants"),
                          "strong": r.get("strong") is True, "qualified": r.get("qualified") is True,
                          "usr": r.get("usr"), "usr_ok": r.get("usr") is not None and r["usr"] >= 30}
                for r in rows if isinstance(r, dict) and r.get("id")}
    base = ((test.get("ofm_metrics") or {}).get("attention_baseline") or {})
    bv = _num(base.get("views_median"))
    active_rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or [])
                   if r.get("status") != "removed" and r.get("ec_id")]
    batch_views = sum((_num(r.get("views")) or 0.0) for r in active_rows)
    if bv:
        ec_bar = max(float(STAGE_A_STRONG_EC_MIN_VIEWS), 1.5 * float(bv))
        batch_ok = True
    else:
        ec_bar = float(STAGE_A_STRONG_EC_MIN_VIEWS)
        batch_ok = batch_views >= float(STAGE_A_NO_BASELINE_BATCH_VIEWS)
    per = {}
    for r in active_rows:
        e = per.setdefault(r["ec_id"], {"reels": 0, "attention_pass": 0, "us_num": 0.0, "us_den": 0.0})
        e["reels"] += 1
        views, skip = _num(r.get("views")), _num(r.get("skip_pct"))
        if views is not None and views >= ec_bar and (skip is None or skip <= 40):
            e["attention_pass"] += 1
        reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
        if reach is not None and us is not None:
            e["us_num"] += reach * us / 100
            e["us_den"] += reach
    need = int(((test.get("test_design") or {}).get("passing_rvs_per_strong_ec")) or 1)
    out = {}
    for ec, e in per.items():
        usr = round(e["us_num"] / e["us_den"] * 100, 2) if e["us_den"] else None
        out[ec] = {"reels": e["reels"], "attention_pass": e["attention_pass"],
                   "strong": (e["attention_pass"] >= need) and batch_ok,
                   "qualified": None, "usr": usr, "usr_ok": usr is not None and usr >= 30,
                   "batch_views": int(round(batch_views)), "ec_bar": int(round(ec_bar)),
                   "no_baseline_rule": bv is None}
    return out


def one_change_test(test: dict) -> dict:
    """Stage B: the one variable to test next = the weakest signal (testing-flow section 8)."""
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    skips = sorted(_num(r.get("skip_pct")) for r in rows if _num(r.get("skip_pct")) is not None)
    med_skip = skips[len(skips) // 2] if skips else None
    try:
        import reel_schedule as RS
        s = RS.read_summary(test) or {}
    except Exception:
        s = {}
    sig = s.get("signals") or {}
    usr, pvr = _num(s.get("usr")), _num(s.get("pvr"))
    sends = _num((sig.get("sends_per_1000") or {}).get("value"))
    saves = _num((sig.get("saves_per_1000") or {}).get("value"))
    replays = _num((sig.get("replays_per_1000") or {}).get("value"))
    watch = sorted(_num(r.get("watch_pct") or r.get("three_second_watch_pct")) for r in rows
                   if _num(r.get("watch_pct") or r.get("three_second_watch_pct")) is not None)
    avg_watch = sorted(_num(r.get("avg_watch_pct")) for r in rows if _num(r.get("avg_watch_pct")) is not None)
    if med_skip is not None and med_skip > 40:
        return {"change": "hook", "test": "C1: one Hook / first-frame axis, >= 3 matched pairs", "why": f"median skip {med_skip:g}% > 40%"}
    if usr is not None and usr < 30:
        return {"change": "us_package", "test": "USR package on the winning sources", "why": f"USR {usr:g}% < 30%"}
    # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"): no PVR package / repair;
    # a PVR miss is the PVR_MISS step (lesson + next source), never the one change to test.
    if avg_watch and med_skip is not None and med_skip <= 40 and avg_watch[len(avg_watch) // 2] < 40:
        return {"change": "story_beats", "test": "Stage B: one S/T/A/Q change (situation, trigger, action or question)",
                "why": f"good first seconds (skip {med_skip:g}%) but median average watch {avg_watch[len(avg_watch) // 2]:g}% < 40%: mid-video drop"}
    low = [n for n, v in (("sends", sends), ("saves", saves), ("replays", replays)) if v is not None and v <= 5]
    if low and (not watch or watch[len(watch) // 2] >= 60):
        return {"change": "payoff_value_drop", "test": "Payoff / one hidden value drop on the next declared test",
                "why": "good watch but low " + ", ".join(low) + " (<= 5 per 1,000 reached)"}
    return {"change": None, "test": "Keep producing fresh ECs (R-MIX: 70% direct copy + USR package, 30% remix of winners); no weak signal yet", "why": "all signals within target"}


def reconcile_steps(period: dict | None) -> list[dict]:
    """Gate 1 reconciliation (20K guide): link taps, bridge visits and platform visitors must agree. A hop that keeps
    under half of the previous one with 50+ events means the route leaks or a counter is broken: fix it before scoring."""
    out = []
    for a in (period or {}).get("accounts") or []:
        if not a.get("applicable"):
            continue
        v = a.get("values") or {}
        for frm, to, label in (("link_taps", "bridge_visits", "bio link taps -> bridge visits"),
                               ("bridge_clicks", "stacked_visitors", "bridge clicks -> platform visitors")):
            x, y = _num(v.get(frm)), _num(v.get(to))
            if x is not None and y is not None and x >= 50 and y < 0.5 * x:
                out.append(_step("RECONCILE_TRACKING", "Tracking does not reconcile on {}: {}".format(a.get("handle"), label),
                                 "{} {} but only {} {}: check the link, redirect and counters before reading the funnel.".format(
                                     round(x), frm.replace("_", " "), round(y), to.replace("_", " ")),
                                 dot=["marketing_tracking_check"], priority=2))
                break
    return out


PROD_US_RUN = 2   # verdicts5 change 3c (Vincent 2026-12-01): US share under 30% in 2 Production blocks of 9 in a row


def _kpi_run(g: dict, kpi: str) -> int:
    """How many of the group's last pm-001 windows in a row are below target on this KPI."""
    n = 0
    for w in reversed((g or {}).get("windows") or []):
        if kpi not in (w.get("below_on") or []):
            break
        n += 1
    return n


def _prod_label(g: dict) -> str:
    return "{} - {} x {}".format(g.get("handle"), g.get("cluster"), g.get("format") or g.get("fmt") or "")


def production_steps(ph: dict | None) -> list[dict]:
    """verdicts5 change 3 (Vincent 2026-12-01 "Ok i approve"): Production is volume, not a test. Production Health (pm-001) keeps ONE
    automatic repair: US share under 30% in 2 windows of 9 in a row -> the Production USR repair, which R6 opens by itself. Every other
    pm-001 outcome (hook test, PVR lesson, positioning review, move off the desire, account or cluster diagnosis, formal repair) is no
    longer a step: production_notes() keeps what it saw as notes, never an action or a question."""
    out = []
    for g in (ph or {}).get("groups") or []:
        run = _kpi_run(g, "usr")
        if not g.get("review") or run < PROD_US_RUN:
            continue
        acct = g.get("profile_id") or g.get("key")
        weak = _weak_usr_ecs(g, run)
        pseudo = {"id": (g.get("production_test_ids") or [None])[-1], "profile_id": acct, "ofm_stage": "production",
                  "strategy_cluster": g.get("cluster")}
        step = _step("PROD_USR_REPAIR", "Production USR repair: " + _prod_label(g),
                     "US share under 30% in {} Production windows of 9 in a row (runs by itself, R6). Repair only the ECs under 30%: {}.".format(
                         run, ", ".join(weak) or "EC ids not mapped on these Reels"),
                     proposal={"keep": "the producing source ECs", "repair_ecs": weak, "change": usr_repair_fields(),
                               "us_package": us_package_suggestion(g.get("cluster")),
                               "draft": repair_draft(pseudo, "production_usr_repair", ecs=weak, cluster=g.get("cluster"))},
                     priority=2)
        out.append({**step, "group": g.get("key")})
    return out


def production_notes(ph: dict | None) -> list[dict]:
    """verdicts5 change 3c/3d: what pm-001 still sees, as notes only (no code, owner or bot, so no reader acts on them or asks).
    views_falling = the window's views under the frozen baseline (pm-001 attention) in 2 windows in a row: the recorded signal for the
    later fresh-source trigger (scrape trigger D, not built yet). pvr_low = profile visits under 2.5% in 2 windows in a row."""
    out = []
    for g in (ph or {}).get("groups") or []:
        ws = g.get("windows") or []
        for kpi, kind, what in (("attention", "views_falling", "views under the frozen baseline"),
                                ("pvr", "pvr_low", "profile visits under 2.5% of reach")):
            run = _kpi_run(g, kpi)
            if run >= 2:
                out.append({"kind": kind, "group": g.get("key"), "account": g.get("profile_id"), "handle": g.get("handle"),
                            "cluster": g.get("cluster"), "windows": [w.get("id") for w in ws[-run:]], "run": run,
                            "note": f"{_prod_label(g)}: {what} in {run} Production windows in a row (note only; nothing acts on it"
                                    + ("; the fresh-source trigger is built later)" if kind == "views_falling" else ")"),
                            "acts": "nothing"})
    return out


def _weak_usr_ecs(group: dict, run: int) -> list[str]:
    """ECs whose reach-weighted USR is under 30% across the Reels of the last `run` review windows."""
    ids = set()
    for w in (group.get("windows") or [])[-run:]:
        ids |= set(w.get("reels") or [])
    per = {}
    for r in group.get("reels") or []:
        if "{}#{}".format(r.get("test_id"), r.get("n")) not in ids or not r.get("ec_id"):
            continue
        reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
        if reach is None or us is None:
            continue
        e = per.setdefault(r["ec_id"], [0.0, 0.0])
        e[0] += reach * us / 100
        e[1] += reach
    return sorted(ec for ec, (num, den) in per.items() if den and 100 * num / den < 30)


def archive_steps(tests: list[dict], verdicts: dict) -> list[dict]:
    """A cluster parked on 2 or more accounts OF ONE MODEL -> ask to close it for that model (testing-flow section 6).
    upbank-1125 Task 0.8 (R-CLUSTER-PER-MODEL): a fail belongs to its model; the cluster stays open for every other model, so the
    step never proposes archiving it. The code stays PROPOSE_ARCHIVE for the readers that key on it."""
    import cluster_bank as CB
    if not CB.per_model_on():   # the rule in force until R-CLUSTER-PER-MODEL is live
        parked = {}
        for t in tests:
            if (verdicts.get(t.get("id")) or {}).get("next_action") == "PARK_CANDIDATE":
                parked.setdefault(_cluster_id(t), set()).add(t.get("profile_id"))
        return [_step("PROPOSE_ARCHIVE", "Archive cluster {}?".format(c), "Parked on {} accounts after its repairs.".format(len(a)),
                      owner="archive or keep", dot=["marketing_cluster_evidence_review"], priority=3)
                for c, a in parked.items() if c and len(a) >= 2]
    try:
        import models as M
        accs = M.accounts(M.load())
    except Exception:  # noqa: BLE001
        accs = []
    parked = {}
    for t in tests:
        if (verdicts.get(t.get("id")) or {}).get("next_action") == "PARK_CANDIDATE":
            parked.setdefault((_cluster_id(t), CB.model_of_test(t, accs)), set()).add(t.get("profile_id"))
    out = []
    for (c, m), a in parked.items():
        if not c or len(a) < 2:
            continue
        name = CB.model_name(m)
        out.append(_step("PROPOSE_ARCHIVE", f"{c} failed with {name} on {len(a)} accounts: close it for her?",
                         f"Parked on {len(a)} of {name}'s accounts after its repairs. It stays open for other models.",
                         owner="close for her or keep", dot=["marketing_cluster_evidence_review"], priority=3))
    return out


def _stagea_swap() -> bool:
    """ap1128 G1, D5: True only while R-STAGEA-SWAP is live (or its explicit switch says so); anything unreadable = the repair path."""
    try:
        import upstream_switches as US
        return bool(US.on("stagea_swap"))
    except Exception:  # noqa: BLE001
        return False


FIX_SIZE_SETTING = "stagea_fix_size"   # launch1202 (Vincent Dec 2 ~04:20 ICT "didnt we under 30% us share we need to run usr repair ??")
FIX_SIZE_HOOK = None   # tests: fn() -> bool


def stagea_fix_size() -> bool:
    """True = a Stage A US-share miss WITH attention passed (the evaluator's RUN_USR_REPAIR) follows R-FIX-SIZE (cue repair 24-29.9%,
    full USR repair 12-24%, close under 12% or after a USR repair): R-STAGEA-SWAP's swap is for an attention fail only. Setting
    stagea_fix_size in state/upstream.json settings; absent / not exactly true = as before (the swap)."""
    if FIX_SIZE_HOOK is not None:
        return bool(FIX_SIZE_HOOK())
    try:
        import test_close as _TC
        return _TC.on(FIX_SIZE_SETTING)
    except Exception:  # noqa: BLE001
        return False


REPAIR_CAP_REELS = 12  # v195 (Vincent 2026-10-27 01:00 ICT "yes 12 now"): Stage A 6 + USR repair 6; no PVR repair in Stage A since 2026-10-26
CANDIDATE_STAGES = ("stage_a", "usr_repair", "pvr_repair")


def _stagea_bar(test: dict, tests: list[dict]) -> dict:
    """ap1129 STG: R-STAGEA-LIFT's verdict for an evaluator A_PASS; {"state": "off"} (= today) while the rule is not in force or on any
    error (a broken bar never blocks today's path)."""
    try:
        import stagea_lift as _SL
        return _SL.verdict(test, tests) or {"state": "off"}
    except Exception:  # noqa: BLE001
        return {"state": "off"}


def _bar_brief(b: dict) -> dict:
    return {k: b.get(k) for k in ("state", "lift", "bar", "factor", "model") if k in b} | (
        {"best": (b.get("best") or {}).get("cluster")} if b.get("best") else {})


def candidate_reels(tests: list[dict], acct, cluster) -> int:
    """Reels already spent on one candidate (account x cluster): Stage A plus its repairs, each at its own design size."""
    n = 0
    first_a = min((str(t.get("created") or t.get("id") or "") for t in tests if t.get("profile_id") == acct
                   and _cluster_id(t) == cluster and t.get("ofm_stage") == "stage_a"), default=None)
    for t in tests:
        if t.get("profile_id") != acct or _cluster_id(t) != cluster or t.get("ofm_stage") not in CANDIDATE_STAGES:
            continue
        if t.get("ofm_stage") == "stage_a" and str(t.get("created") or t.get("id") or "") != first_a:
            continue  # owner 2026-10-20: keep-strong retries do not count toward the repair cap
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        n += max(len(rows), int(((t.get("test_design") or {}).get("reels")) or 0))
    return n


KEEP_STRONG_MAX_RETRIES = 2  # owner 2026-10-20: at most 2 keep-strong retries per account x cluster


def _carry_ecs(ecs: dict) -> dict:
    """A PASS is decided on the batch (owner 2026-10-20); Production carries only the strong ECs whose own US is 30%+.
    Strong ECs under 30% (or not yet measured) stay as evidence."""
    strong = {e: x for e, x in (ecs or {}).items() if x.get("qualified") or x.get("strong")}
    carry = sorted(e for e, x in strong.items() if x.get("qualified") or x.get("usr_ok"))
    return {"winning_ecs": carry, "hold_as_evidence": sorted(set(strong) - set(carry)),
            "rule": "batch decides A PASS; only ECs with their own US 30%+ go into Production"}


def keep_strong_retries(tests: list[dict], acct, cluster) -> int:
    """Keep-strong retries used on one candidate = its Stage A tests after the first."""
    return max(0, sum(1 for t in tests if t.get("profile_id") == acct and _cluster_id(t) == cluster
                      and t.get("ofm_stage") == "stage_a") - 1)


def _usr_unrecorded(test: dict) -> bool:
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"
            and _num(r.get("us_pct")) is not None]
    if not rows:
        return False
    try:
        import usr_evidence as UE
        return UE.history(test_id=test.get("id"), limit=1)["total"] == 0
    except Exception:
        return False


def unconfirmed_rows(test: dict) -> list[int]:
    """v179b: 1-based read rows posted outside the hole.fm queue whose EC/RV mapping is not confirmed (no rv_id, or an
    explicit mapping_confirmed False). Confirming = saving the row's rv_id / ec_id (or mapping_confirmed True)."""
    out = []
    for i, r in enumerate(((test.get("qualification_read") or {}).get("rows") or []), 1):
        if not isinstance(r, dict) or r.get("status") == "removed" or r.get("mapping_confirmed") is True:
            continue
        note = str(r.get("note") or "").lower()
        if r.get("mapping_confirmed") is False or (not r.get("rv_id") and "mapping unconfirmed" in note):
            out.append(i)
    return out


def _read_h(test: dict) -> int:
    """v179: the equal-age read, 48 h (Production 72 h), from reel_schedule."""
    try:
        import reel_schedule as RS
        return int(RS.read_age_for(test))
    except Exception:
        return 48


def _geo_owner_call_ready(test: dict) -> bool:
    """Every planned Reel is posted and read at 48 h+, and every Reel without US% is under the geography threshold."""
    thr = _num(_cfg("geo_reach_threshold", None))
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    if thr is None or not rows:
        return False
    from datetime import datetime as _d, timezone as _tz
    now = _d.now(_tz.utc)

    def aged(r):
        try:
            t = _d.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            return (now - (t if t.tzinfo else t.replace(tzinfo=_tz.utc))).total_seconds() >= _read_h(test) * 3600
        except ValueError:
            return False
    if not all(r.get("post_id") and aged(r) and _num(r.get("reach")) is not None for r in rows):
        return False
    missing = [r for r in rows if _num(r.get("us_pct")) is None]
    return bool(missing) and all(_num(r.get("reach")) < thr for r in missing)


def _day5_due(test: dict) -> bool:
    """Owner 2026-10-19: the Qualification decision is due 48 h after the LAST Reel is posted (6 Reels ~ 2 days of
    posting); while Reels are still missing, the last post is expected on Day 2."""
    from datetime import datetime as _d, timedelta as _td, timezone as _tz
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    pubs = []
    for r in rows:
        try:
            t = _d.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            pubs.append(t if t.tzinfo else t.replace(tzinfo=_tz.utc))
        except ValueError:
            continue
    if not pubs:
        return False
    want = int(((test.get("test_design") or {}).get("reels")) or len(rows) or 0)
    if len(pubs) < want:  # owner 2026-10-25 (guide): the clock runs from the actual last Reel, not an expected one
        return False
    return _d.now(_tz.utc) >= max(pubs) + _td(hours=_read_h(test))


def _geo_not_measurable(test: dict) -> bool:
    thr = _num(_cfg("geo_reach_threshold", None))
    if thr is None:
        return False
    rows = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    missing = [r for r in rows if _num(r.get("us_pct")) is None]
    return bool(missing) and all((_num(r.get("reach")) or 0) < thr for r in missing)


WAIT_PHONE_READ = "WAIT_PHONE_READ"


def us_unreadable(test: dict) -> bool:
    """verdicts5 change 1: True when the test has posted Reels, every one of them is read (views or reach) and the US share still cannot
    be read (reel_schedule.read_summary usr is None). Unreadable records = False (nothing changes)."""
    try:
        rows = [r for r in ((test or {}).get("qualification_read") or {}).get("rows") or []
                if isinstance(r, dict) and r.get("status") != "removed" and r.get("published_at")]
        if not rows or any(_num(r.get("views")) is None and _num(r.get("reach")) is None for r in rows):
            return False
        import reel_schedule as RS
        return RS.read_summary(test).get("usr") is None
    except Exception:  # noqa: BLE001
        return False


def _wait_phone_read(why: str) -> dict:
    """verdicts5 change 1 (Vincent 2026-12-01 "Ok i approve"): unknown US share = no verdict and no question. A waiting step with no owner;
    the guide is rebuilt every run, so it is re-checked every run."""
    return _step(WAIT_PHONE_READ, "Waiting for the phone read: the US share cannot be read yet (no verdict, no question)",
                 f"{why} Unknown US share: wait for the phone read; never a replace, a fail or a question (Vincent 2026-12-01). "
                 "Re-checked every run.", priority=5)


# ------------------------------------------------------------------ the guide
def guide_test(test: dict, tests: list[dict], *, verdict: dict | None = None, gate1: dict | None = None,
               lessons: set | None = None, observed_ecs: set | None = None, clusters: dict | None = None,
               feeds: dict | None = None, account_usr_misses: dict | None = None, flags: dict | None = None,
               discarded: set | None = None) -> dict:
    tid, stage, acct = test.get("id"), test.get("ofm_stage"), test.get("profile_id")
    cluster = _cluster_id(test)
    head = {"test_id": tid, "account": acct, "stage": stage, "cluster": cluster}
    steps = []
    decision = ((test.get("qualification_read") or {}).get("decision") or {}).get("value")

    # 0. finished Tests: only follow-ups (an account the owner discarded is out of the program)
    if acct in (discarded or set()) and not test.get("failed"):
        test = {**test, "failed": {"reason": "account discarded"}}
    if test.get("failed") or test.get("archived") or decision in ("QUALIFY", "PASS", "A_PASS_PENDING_PVR", "FAIL", "REPLACE", "NO_RESULT"):
        if tid not in (lessons or set()) and (test.get("failed") or decision):
            steps.append(_step("WRITE_LESSON", "Write the takeaway for this decided Test",
                               "Every decided Test gets a lesson (skill test-lesson-analysis), then the cluster evidence is checked.",
                               owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6))
        if stage in ("stage_a", "usr_repair", "pvr_repair") and decision in ("PASS", "A_PASS_PENDING_PVR") and not test.get("failed") and not any(
                t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") in ("production", "stage_b")
                and not t.get("archived") for t in tests):
            steps.append(_step("PRODUCTION_STAGE_B", "A PASS: start Production + Stage B with the winning sources",
                               "You passed this cluster on this account. Start Production (marketing_test_start_production) and plan "
                               "Stage B on the winning sources; PVR 2.5%+ is the Stage B gate (a miss = the lesson + the next source, no PVR repair).",
                               owner="confirm Production", dot=["marketing_test_start_production", "marketing_cluster_evidence_review"],
                               proposal={**_carry_ecs(ec_strength(test)), "first_one_change_test": one_change_test(test)}, priority=2))
        # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"): PVR_PENDING (a Stage B PVR fix for a
        # legacy A_PASS_PENDING_PVR) is gone; PVR is read in Stage B and a miss is a lesson + the next source.
        if stage == "account_qualification" and decision == "QUALIFY":
            has_a = any(t.get("profile_id") == acct and t.get("ofm_stage") not in (None, "account_qualification") for t in tests)
            if not has_a:
                steps.append(_step("START_STAGE_A", "Start Stage A on this qualified account",
                                   "QUALIFY → Tester role → freeze the baseline → Stage A on a chosen cluster.",
                                   owner="choose the cluster", proposal={"next_clusters": rank_clusters(acct, tests, clusters)}, priority=3))
        return {**head, "status": "done", "verdict": decision or ("FAILED" if test.get("failed") else "ARCHIVED"), "steps": steps}

    # Owner 2026-10-20: an account that has posted nothing yet is being set up - connecting Zernio is a checklist step (COO),
    # not an INVALID test. "Reconnect or retire" is only for an account that posted and then dropped out of Zernio.
    _posted = [r for r in ((test.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
    _not_connected = stage == "account_qualification" and not _posted

    # 1. Gate 1 first
    g_acct = next((a for a in (gate1 or {}).get("accounts", []) if a.get("profile_id") == acct), None)
    g_test = next((t for t in (gate1 or {}).get("tests", []) if t.get("test_id") == tid), None)
    if (g_acct and g_acct.get("status") == "FAIL") or (g_test and g_test.get("status") == "FAIL"):
        why = "; ".join(c["detail"] for c in (g_acct or {}).get("checks", []) if c.get("status") == "FAIL") or \
              f"published Reels without reach: {(g_test or {}).get('published_without_reach')}"
        if g_acct and _not_connected and any(c.get("check") == "zernio" and c.get("status") == "FAIL" for c in g_acct.get("checks", [])):
            steps.append(_connect_step(acct, (feeds or {}).get(acct)))
            return {**head, "status": "setup", "verdict": None, "steps": steps}
        if g_acct and any(c.get("check") == "zernio" and c.get("status") == "FAIL" for c in g_acct.get("checks", [])):
            steps.append(_step("RECONNECT_OR_RETIRE", "Reconnect the account in Zernio or retire it",
                               "Gate 1 FAIL: " + why + ". Numbers from this account cannot be trusted.",
                               owner="reconnect in Zernio, or retire the account", priority=1))
        else:
            steps.append(_step("FIX_TRACKING", "Fix tracking before reading this Test", "Gate 1 FAIL: " + why,
                               owner=None, dot=["marketing_tracking_check"], priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    # 1b. Gate 2 - account health (tracking_check.account_health)
    g2 = next((a for a in ((gate1 or {}).get("gate2") or {}).get("accounts", []) if a.get("profile_id") == acct), None)
    if g2 and g2.get("status") == "FAIL":
        if stage == "account_qualification":  # owner 2026-10-20: no Formal Repair for a new (not yet qualified) account
            steps.append(_step("ACCOUNT_RESTRICTED", "New account restricted: this Test is INVALID - keep or replace it",
                               g2.get("detail", "") + ". A new account gets no Formal Repair; keep the ECs and decide keep or replace.",
                               owner="decide keep / replace the account", priority=1))
        else:
            steps.append(_step("ACCOUNT_RESTRICTED", "Account restricted: this Test is INVALID - run Formal Repair",
                               g2.get("detail", "") + ". Restriction results are not creative results; keep the ECs.",
                               owner="decide keep / replace the account (Formal Repair, 7-day mode)", priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}
    if g2 and g2.get("status") == "WARN":
        steps.append(_step("CHECK_ACCOUNT_STATUS", "Check Account Status in Instagram on {}".format(g2.get("handle") or acct),
                           g2.get("detail", "") + ". Record what Instagram shows; if restricted, this Test is INVALID.",
                           owner="check Instagram Settings > Account Status and record it", priority=1))

    feed = (feeds or {}).get(acct) if feeds is not None else None
    if feeds is not None and stage == "account_qualification" and (not feed or not feed.get("updated_at")) and _not_connected:
        steps.append(_connect_step(acct, feed))
        return {**head, "status": "setup", "verdict": None, "steps": steps}
    if feeds is not None and stage == "account_qualification" and (not feed or not feed.get("updated_at")):
        steps.append(_step("RECONNECT_OR_RETIRE", "Reconnect the account in Zernio or retire it",
                           "This account has no current Zernio feed (dropped or never connected): its Reels cannot be read.",
                           owner="reconnect in Zernio, or retire the account", priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    flagged = (flags or {}).get(tid) or []
    if flagged:
        steps.append(_step("INVALID_UNDECLARED_CHANGE", "Undeclared change found: fix and rerun (not a creative fail)",
                           "Reel variables analysis: " + "; ".join(f"{f.get('code')} on {f.get('field')}" for f in flagged[:4])
                           + ". The playbook treats the window as invalid.", owner="confirm the flag or correct the analysis",
                           dot=["marketing_reel_observations", "marketing_reel_observation_confirm"], priority=1))
        return {**head, "status": "invalid", "verdict": "INVALID", "steps": steps}

    v = verdict or {}
    action, gate = v.get("next_action"), v.get("gate_status")
    head["evaluator"] = {"gate_status": gate, "next_action": action, "first_failed_kpi": v.get("first_failed_kpi"),
                         "reason": v.get("reason")}

    # v179b (Right Reel, right Test): Reels posted straight in Zernio whose EC/RV mapping is unconfirmed may belong to
    # another Test. No decision until the Analyst (with the Publisher) confirms or removes each one.
    unmapped = unconfirmed_rows(test)
    if unmapped:
        steps.append(_step("CONFIRM_REEL_MAPPING", f"Confirm which Test and EC/RV {len(unmapped)} Reel(s) belong to before any decision",
                           "Reels #{} were posted directly in Zernio and their EC/RV mapping is unconfirmed. Match each to its EC card "
                           "and RV (or remove it from this read) with marketing_qualification_read_save; the decision waits.".format(
                               ", #".join(str(n) for n in unmapped)),
                           dot=["marketing_qualification_read_save", "marketing_reel_assign_test"], priority=1))
        # v179c: the Analyst's step (lane dot), the Publisher helps; unmatched posts go to the Chief of Staff for Vincent.
        steps[-1].update(lane="dot", owner_bot="analyst", assigned_bot="analyst", help_bot="publisher",
                         why=steps[-1]["why"] + " If hole.fm data cannot match a post (posted outside the hole.fm queue), ask the"
                         " Publisher; if still unmatched, raise it to the Chief of Staff for Vincent.")
        if action == "POST_MORE_OR_REVIEW_ACCOUNT":   # v180: too few Reels with 100+ views (Qualification)
            steps.append(_step("POST_MORE_OR_REVIEW_ACCOUNT", "Too few Reels with 100+ views: post more Reels or review the account",
                               (v.get("reason") or "") + " Owner rule 2026-10-26: a Qualification Reel needs 100+ views to count (LOW_VIEWS under 100);"
                               " there is no reach floor to wait for.",
                               owner="post more Reels on this account (Producer + Publisher) or review the account (status, reach) with Elle",
                               dot=["marketing_qualification_read_context", "marketing_qualification_decision"], priority=2))
        if action == "AWAIT_REACH":
            steps.append(_step("AWAIT_REACH", "Wait: combined reach is under 3,000", v.get("reason") or "Keep the Reels up; no new batch.",
                               priority=5))
        return {**head, "status": "blocked", "verdict": "MAPPING_UNCONFIRMED", "steps": steps}

    # 2. not measurable US geography
    if action not in ("AWAIT_REACH", "POST_MORE_OR_REVIEW_ACCOUNT") and (action in ("RESTORE_US_GEOGRAPHY_METRIC",) or (v.get("first_failed_kpi") == "USR" and _geo_not_measurable(test))
            or (gate in ("WAIT", "PENDING", "UNSCORED") and _geo_owner_call_ready(test))):
        if _geo_not_measurable(test):   # verdicts5 change 1 (Vincent 2026-12-01): unknown US share = wait, never an owner call
            steps.append(_wait_phone_read("Instagram hides audience geography under the reach threshold; this is not 0%."))
            return {**head, "status": "unscored", "verdict": "UNSCORED", "steps": steps}

    # verdicts5 change 1 (Vincent 2026-12-01): a Qualification read whose only missing number is the US share waits for the phone read:
    # no owner call, no verdict; the readings step stays so the read gets entered (DECISION_DUE below stays for other missing numbers)
    if stage == "account_qualification" and gate in ("WAIT", "PENDING", "UNSCORED") and action not in ("AWAIT_REACH", "POST_MORE_OR_REVIEW_ACCOUNT") \
            and _day5_due(test) and us_unreadable(test):
        steps.append(_wait_phone_read(v.get("reason") or "Every Reel is read except the US share."))
        steps.append(_step("ENTER_READINGS", "Enter the missing readings (US% from Insights; profile visits are recorded as evidence)",
                           v.get("reason") or "Posted Reels at 48 h+ are missing the US share.", dot=["marketing_qualification_read_save"], priority=3))
        return {**head, "status": "unscored", "verdict": "UNSCORED", "steps": steps}

    # 2b. Qualification still without a verdict on Day 5: the owner decides (never an automatic retire)
    if stage == "account_qualification" and gate in ("WAIT", "PENDING", "UNSCORED") and action not in ("AWAIT_REACH", "POST_MORE_OR_REVIEW_ACCOUNT") and _day5_due(test):
        steps.append(_step("DECISION_DUE", "Decision due: 48 h after the last Reel (QUALIFY / V2 / REPLACE / owner call)",
                           (v.get("reason") or "The read is not complete.") + " The decision is due 48 h after the last Reel is posted; "
                           "incomplete evidence is inconclusive, never an automatic replacement.",
                           owner="QUALIFY, V2, REPLACE or wait for the missing readings", dot=["marketing_qualification_decision"], priority=2))
        return {**head, "status": "owner_call", "verdict": "OWNER_CALL", "steps": steps}

    # 3. evaluator verdicts → instructions
    ecs = ec_strength(test, v)
    strong = sorted(e for e, x in ecs.items() if x["strong"])
    weak = sorted(e for e, x in ecs.items() if not x["strong"])
    qualified = sorted(e for e, x in ecs.items() if x.get("qualified"))
    evr = v.get("evidence_result")
    # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): a Stage A / repair Test with no Reels of its own is short of Reels
    # (R-NORESULT: the Producer's job, MAKE_REELS), not 'enter readings' for tracking it does not have yet (camp_0017).
    _no_own_reels = (stage in ("stage_a", "usr_repair", "pvr_repair", "stage_b") and str(action or "").startswith("RESTORE_")
                     and (lambda _c: _c["published"] + _c["scheduled"] == 0)(sample_coverage(test)))
    if action in ("START_DECLARED_SAMPLE", "FINISH_DECLARED_SAMPLE", "RUN_STAGE_A") or gate in ("WAIT", "PENDING") or _no_own_reels:
        if action == "ENTER_MISSING_READINGS":
            steps.append(_step("ENTER_READINGS", "Enter the missing readings (US% from Insights; profile visits are recorded as evidence)",
                               v.get("reason") or "Posted Reels at 48 h+ are missing readings.", dot=["marketing_qualification_read_save"], priority=3))
        elif action == "AWAIT_READ_AGE":
            steps.append(_step("AWAIT_READ_AGE", "Wait: the read is due 48 h after the last Reel",
                               v.get("reason") or "Every Reel is posted; decide once the last one is 48 h old.", priority=5))
        elif action == "AWAIT_REACH":
            steps.append(_step("AWAIT_REACH", "Wait: combined reach is under 3,000", v.get("reason") or "Keep the Reels up; no new batch.",
                               priority=5))
        elif action == "POST_MORE_OR_REVIEW_ACCOUNT":   # v180: too few Reels with 100+ views (Qualification)
            steps.append(_step("POST_MORE_OR_REVIEW_ACCOUNT", "Too few Reels with 100+ views: post more Reels or review the account",
                               (v.get("reason") or "") + " Owner rule 2026-10-26: a Qualification Reel needs 100+ views to count (LOW_VIEWS under 100);"
                               " there is no reach floor to wait for.",
                               owner="post more Reels on this account (Producer + Publisher) or review the account (status, reach) with Elle",
                               dot=["marketing_qualification_read_context", "marketing_qualification_decision"], priority=2))
        elif action == "DECIDE_SHORT_SAMPLE":
            steps.append(_step("DECIDE_SHORT_SAMPLE", "Short sample: decide whether to score it or post the missing Reels",
                               v.get("reason") or "", owner="score the short sample or complete it", priority=2))
        else:
            posted = any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or []))
            cc = None
            import cluster_choice as CC
            if stage == "stage_a" and not posted:
                try:
                    cc = CC.check(test, tests)
                except Exception:
                    cc = None
            if cc and cc.get("applies") and not cc.get("confirmed"):
                d = cc.get("declared") or {}
                why = ("Declared: {} ({}; brand fit {}, ICP fit {}). ".format(d.get("cluster_id") or "none", d.get("evidence_level") or "level unknown",
                                                                            d.get("brand_fit") or "?", d.get("icp_fit") or "?")
                       + " ".join(cc.get("notes") or []) + " Pick the cluster that fits " + str(cc.get("position") or "the Positioning")
                       + " before the first batch; to switch, change it in the Test setup, then confirm.")
                steps.append(_step("CHOOSE_CLUSTER", "Choose the Stage A cluster for this account (fits the Positioning)", why,
                                   owner="confirm the declared cluster or pick another",
                                   dot=["marketing_cluster_choice", "marketing_cluster_choice_confirm", "marketing_cluster_evidence"],
                                   proposal={"cluster_check": cc}, priority=2))
                steps.append(_step("FINISH_SAMPLE", "Then make and post the declared batch, read at 48 h",
                                   "Waits on the cluster choice above.", dot=["bridge_draft_job", "marketing_reel_db"], priority=4))
            elif (uc := (CC.usr_check(test) if stage in ("stage_a", "account_qualification") and not posted else None))                     and uc.get("applies") and not uc.get("confirmed"):
                ap = uc["approaches"][uc["recommended"]]
                lib = uc.get("library") or {}
                have = "; ".join(f"{k}: {', '.join(v.get('outfit', []) + v.get('background', []))[:140]}" for k, v in lib.items()
                                 if v.get("outfit") or v.get("background")) or "no measured looks yet"
                steps.append(_step("CHOOSE_USR_APPROACH", "Choose how this Test finds its USR: " + ap["label"],
                                   ap["what"] + " Recommended from the look loop: " + str(uc.get("why") or "") + " Library now - " + have + ".",
                                   owner="Vincent decides: discovery / mixed / our package (the Strategist recommends; nobody else confirms it)",
                                   dot=["marketing_cluster_choice", "marketing_cluster_choice_confirm", "marketing_looks"],
                                   proposal={"usr_check": uc}, priority=2))
                steps.append(_step("FINISH_SAMPLE", "Then make and post the declared batch, read at 48 h",
                                   "Waits on the USR approach above.", dot=["bridge_draft_job", "marketing_reel_db"], priority=4))
            elif (cov := sample_coverage(test))["covered"]:
                steps.append(_step("AWAIT_POSTS", ("Wait: all {} Reels are made and scheduled; read each RV at its own 48 h mark (marketing_test_detail rv_reads), decide 48 h after the last" if cov["scheduled"]
                                                   else "Wait: all {} Reels are live; read each RV at its own 48 h mark (marketing_test_detail rv_reads), decide 48 h after the last").format(cov["want"]),
                                   "{} published, {} scheduled (last {}). No new job: the sample is covered.".format(
                                       cov["published"], cov["scheduled"], cov["last_at"] or "?"), priority=6))
            else:
                cov = sample_coverage(test)
                steps.append(_step("FINISH_SAMPLE", "Make and post the declared batch, read at 48 h",
                                   "Sample or read age incomplete: no verdict yet (WAIT). {} of {} Reels published or scheduled{}.".format(
                                       cov["published"] + cov["scheduled"], cov["want"],
                                       "; {} more assigned but not scheduled".format(cov["assigned_only"]) if cov["assigned_only"] else ""),
                                   dot=["bridge_draft_job", "marketing_reel_db"], priority=3, proposal={"coverage": cov}))
        _pub = any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or []))
        if stage in ("stage_a", "stage_b") and not _pub and not test.get("source_variables_offered") \
                and not any(x["code"] in ("CHOOSE_CLUSTER", "CHOOSE_USR_APPROACH") for x in steps):
            if stage == "stage_a":
                # Vincent 2026-10-21: "Auto-run the free Stage A variables analysis without asking; only ask for paid Stage B runs."
                left = _sources_unread(test)
                if left:
                    steps.append({**_step("AUTO_VARIABLES_RUN", "The Analyst asks Vincent to read the source Reels' variables (free, ask first)",
                                       "Stage A reads cost $0 but stay ask-first: the Analyst runs marketing_ec_read_estimate and raises it to Vincent "
                                       "(marketing_autopilot_raise); Vincent runs it, or answers yes and the Analyst queues marketing_ec_read_request per EC "
                                       "with approved_usd 0 and owner_instruction = his answer. " + str(len(left)) + " EC(s) left: "
                                       + ", ".join(left[:6]) + ". Clears when each EC's source Reel is read or queued.",
                                       dot=["marketing_ec_read_estimate", "marketing_ec_read_request"],
                                       proposal={"target": "sources", "ec_ids": left}, priority=6), "owner_bot": "analyst"})
            else:
                steps.append(_step("OFFER_VARIABLES_RUN", "Offer the variables run on the source Reels before producing",
                                   "Owner 2026-10-20: break down the competitor sources' hook, outfit and background once the cluster is chosen; "
                                   "one Reel per EC, Stage B Gemini (paid). Ask once with the estimate.",
                                   owner="yes/no at the quoted price", dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"],
                                   proposal={"target": "sources"}, priority=6))
        if stage in ("stage_a", "stage_b") and not (set(ecs) & (observed_ecs or set())) and _pub:
            if stage == "stage_a":
                steps.append({**_step("AUTO_VARIABLES_RUN", "The Analyst asks Vincent to read our posted Reels' variables (free, ask first)",
                                   "Stage A reads cost $0 but stay ask-first: the Analyst runs marketing_reel_observe_estimate and raises it to Vincent "
                                   "(marketing_autopilot_raise); on his yes, marketing_reel_observe_request with approved_usd 0 and owner_instruction = "
                                   "his answer. Clears once the Reels are read.",
                                   dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"], priority=7), "owner_bot": "analyst"})
            else:
                steps.append(_step("OFFER_VARIABLES_RUN", "Offer the variables run on our posted Reels",
                                   "One Reel per EC; Stage B Gemini (paid). Ask once with the estimate.",
                                   owner="yes/no at the quoted price", dot=["marketing_reel_observe_estimate", "marketing_reel_observe_request"], priority=7))
        if stage != "account_qualification" and not test.get("variables"):
            steps.append(_step("DECLARE_VARIABLES", "Declare what this Test keeps and changes",
                               "Without a declaration an undeclared change cannot be caught.", owner="approve the declaration",
                               dot=["marketing_test_variables", "marketing_test_variables_declare"], priority=2))
    elif action == "RUN_USR_REPAIR" and stage == "pvr_repair":
        steps.append(_step("REJECT_PACKAGE", "Reject the curiosity package: it broke USR; keep the original as control",
                           "A PVR repair must keep USR; this package lowered it. That repair is used.", priority=2))
    elif action == "RUN_PVR_REPAIR":
        # v221 (Vincent 2026-10-28 19:42 ICT "Nah we dont do PVR repairs actually"; 20:22 ICT "we dont do pvr repair anymore"):
        # the engine still names PVR as the first failed KPI; it is never repaired: lesson + the next source (existing flow).
        steps.append(_step("PVR_MISS", "PVR under 2.5%: write the lesson, then the next source (no PVR repair)",
                           "Attention and USR passed; PVR < 2.5% misses the Stage B gate. No PVR repair (Vincent 2026-10-28): the"
                           " lesson says what to try with the next fresh sources.", owner="approve the lesson text",
                           dot=["marketing_test_learning", "marketing_test_learning_note", "marketing_cluster_evidence"],
                           proposal={"keep_as_evidence": sorted(ecs) or None, "next": "fresh sources (FRESH_ECS)"}, priority=2))
    elif action == "RUN_USR_REPAIR" and stage == "stage_a":
        # drop-qual-1207 (Vincent Dec 7 2026): Stage A US verdict bands (>=30% pass, <18% instant fail + cross-account diagnosis, 18-29.9% extend to 12 ECs)
        _us_val = _test_us_pct(test)
        _ec_cnt = max(len(ecs or ()), int(((test.get("test_design") or {}).get("ecs")) or STAGE_A_ECS))
        _uv = stage_a_us_verdict(_us_val, ecs_count=_ec_cnt, cluster=cluster, profile_id=acct, tests=tests, test_id=tid)
        if _uv["verdict"] == "REPLACE_ACCOUNT":
            _trig = _uv.get("trigger") or "us_replace"
            _title = {
                "catastrophic_us_lt_10": f"Stage A US <10% ({_us_val:.1f}%): geo-locked account — replace account",
                "cross_account_us_passed": f"Stage A US <18% ({_us_val:.1f}%): replace account (vertical passed US >=30% elsewhere)",
                "two_consecutive_us_fails": f"Stage A US <18% ({_us_val:.1f}%): 2 consecutive US fails — replace account",
            }.get(_trig, f"Stage A US <18% ({_us_val:.1f}%): replace account")
            steps.append(_step("REPLACE_ACCOUNT", _title,
                               _uv["reason"], owner="replace the account",
                               dot=["marketing_account_retire"],
                               proposal={"rule": "R-REPLACE-PROPOSAL", "trigger": _trig, "us_pct": _us_val,
                                         "cross_account_passed": _uv.get("cross_account_passed") or [],
                                         "prior_us_fails": _uv.get("prior_us_fails") or []}, priority=1))
        elif _uv["verdict"] == "EXTEND_STAGE_A":
            steps.append(_step("EXTEND_STAGE_A", f"Stage A borderline US ({_us_val:.1f}%): extend cap to 12 distinct ECs (zero RV2)",
                               _uv["reason"], owner="extend Stage A to 12 ECs",
                               dot=["marketing_cluster_evidence"],
                               proposal={"target_ecs": STAGE_A_MAX_ECS, "rv_per_ec": STAGE_A_RV_PER_EC, "us_pct": _us_val}, priority=2))
        else:
            steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Stage A US fail: swap {cluster} for the next vertical",
                               _uv["reason"], owner="choose the next vertical",
                               dot=["marketing_cluster_evidence"],
                               proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster}), "us_pct": _us_val}, priority=2))
    elif action == "RUN_USR_REPAIR" and candidate_reels(tests, acct, cluster) + 6 > REPAIR_CAP_REELS:
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Repair budget used: park {cluster} on this account and try the next cluster",
                           "{} Reels already spent on this candidate; the cap is {} (Stage A 6 + USR repair 6; keep-strong retries do not count).".format(
                               candidate_reels(tests, acct, cluster), REPAIR_CAP_REELS),
                           owner="choose the next cluster", dot=["marketing_cluster_evidence"],
                           proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "RUN_USR_REPAIR" and (stage == "usr_repair" or any(
            t.get("id") != tid and t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") == "usr_repair"
            for t in tests)):
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"USR repair already used: park {cluster} on this account and try the next cluster",
                           "Guide: no second USR repair. This pair already had its one USR repair.", owner="choose the next cluster",
                           dot=["marketing_cluster_evidence"], proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "RUN_USR_REPAIR":
        steps.append(_step("USR_REPAIR", "USR repair: keep the source ECs, change the US package, regenerate, repost",
                           "Attention passed, USR < 30% and the USR repair is unused. Same stories, new US cues = new RVs of the same ECs.",
                           owner="approve the US package", dot=["marketing_test_variables_declare", "bridge_draft_job"],
                           proposal={"keep_ecs": sorted(ecs) or None, "us_package": us_package_suggestion(cluster),
                                     "new_test_stage": "usr_repair", "size": "6 distinct ECs x 1 (zero RV2), 3,000 combined reach",
                                     "draft": repair_draft(test, "usr_repair", ecs=ecs, cluster=cluster)}, priority=2))
    elif action == "PARK_CANDIDATE":
        steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Park {cluster} on this account and try the next cluster",
                           f"{v.get('first_failed_kpi')} stayed below target after its repair.", owner="choose the next cluster",
                           dot=["marketing_cluster_evidence"], proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action == "OWNER_REVIEW_REQUIRED":
        reason = v.get("reason") or ""
        if evr == "QUALIFY_READY":
            steps.append(_step("QUALIFY_READY", "The read passes: your decision",
                               reason or "Every Reel is 48 h old and the KPIs pass. Only you qualify.",
                               owner=(("QUALIFY, hold or REPLACE" if qual_no_v2() else "QUALIFY, V2, hold or REPLACE")   # WR-8
                                      if stage == "account_qualification" else "PASS or FAIL"),
                               dot=["marketing_qualification_decision"], priority=1))
        elif evr == "INCONCLUSIVE":
            steps.append(_step("QUALIFICATION_INCONCLUSIVE", "Inconclusive Qualification: owner call",
                               reason + " Never an automatic retire.",
                               owner="QUALIFY, REPLACE or extend" if qual_no_v2() else "QUALIFY, V2, REPLACE or extend", priority=2))   # WR-8
        elif "parent revision" in reason:
            steps.append(_step("PARENT_REVISION_REVIEW", "Parent change requested: owner review", reason,
                               owner="approve or refuse the parent revision", priority=2))
        elif stage == "account_qualification" and v.get("first_failed_kpi") == "USR" and qual_no_v2():   # WR-8
            steps.append(_no_v2_replace_step(reason))
        elif stage == "account_qualification" and v.get("first_failed_kpi") == "USR":
            v2_used = any(t.get("supersedes_test_id") == tid or (t.get("id") == test.get("supersedes_test_id"))
                          for t in tests if t.get("profile_id") == acct)
            steps.append(_step("QUALIFICATION_V2" if not v2_used else "REPLACE_ACCOUNT",
                               "V1 under 30%: one matched V2 inside the clock" if not v2_used else "V2 also under 30%: replace the account",
                               reason, owner="approve the V2 US package" if not v2_used else "confirm the replacement",
                               proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"} if not v2_used else None,
                               priority=2))
        elif v.get("first_failed_kpi") == "PVR":
            steps.append(_step("POSITIONING_REVIEW", "Positioning review (POS-02 check)",
                               "Two distinct clusters stay under PVR 2.5%: check every Positioning Review condition.",
                               owner="decide whether to test POS-02", priority=1))
        elif str(evr or "").endswith("_BELOW_BY_OWNER"):
            steps.append(_step("OWNER_MARKED_BELOW", "You marked this Test below target: choose the next move",
                               reason, owner="repair, next cluster or stop",
                               proposal={"keep_ecs": qualified or strong, "next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
        else:
            steps.append(_step("OWNER_DECISION", "Owner decision needed", reason, owner="decide", priority=2))
    elif action in ("RUN_US_SIGNAL_V2", "RUN_US_SIGNAL_V2_OR_REPLACE", "RUN_ACCOUNT_QUALIFICATION_V2") \
            and stage == "account_qualification" and qual_no_v2():   # WR-8: R-QUAL-NO-V2, the account is the one lever
        steps.append(_no_v2_replace_step(v.get("reason") or "Valid V1 under 30%."))
    elif action in ("RUN_US_SIGNAL_V2", "RUN_US_SIGNAL_V2_OR_REPLACE"):
        steps.append(_step("QUALIFICATION_V2", "One matched V2: same design, one US package (Outfit / Background / Presentation), its own 48 h clock",
                           (v.get("reason") or "Valid V1 under 30%.") + (" Or replace the account." if action.endswith("REPLACE") else ""),
                           owner="approve the V2 US package" + (" or replace" if action.endswith("REPLACE") else ""),
                           proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"}, priority=2))
    elif action == "CHANGE_CLUSTER_OR_EC":
        steps.append(_step("NEXT_CLUSTER", "No strong source: try the next cluster",
                           "Most Reels missed attention; repairs need attention first.", owner="choose the next cluster",
                           proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster})}, priority=2))
    elif action in ("RUN_NEW_STAGE_A_TEST", "RUN_FRESH_ECS"):
        used = keep_strong_retries(tests, acct, cluster)
        if strong and stage in ("stage_a", "usr_repair", "pvr_repair") and used >= KEEP_STRONG_MAX_RETRIES:
            steps.append(_step("NEXT_CLUSTER", f"Keep-strong retries used ({used} of {KEEP_STRONG_MAX_RETRIES}): try the next cluster",
                               "No EC qualified again (Stage A needs 1 strong EC with its own US 30%+, owner 2026-10-26); the strong sources stay as evidence for this cluster.",
                               owner="choose the next cluster", proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster}),
                                                                           "keep_as_evidence": strong}, priority=2))
        elif strong and stage in ("stage_a", "usr_repair", "pvr_repair"):
            steps.append(_step("KEEP_STRONG_REPLACE_WEAK", f"Keep the strong sources, replace the weak ones (retry {used + 1} of {KEEP_STRONG_MAX_RETRIES})",
                               "No EC qualified (Stage A passes on 1 strong EC with its own US 30%+, owner 2026-10-26 18:03 ICT); the strong sources are evidence to keep. Retries do not count toward the 12-Reel repair cap.",
                               owner="approve the replacement sources",
                               proposal={"keep_ecs": strong, "replace_ecs": weak, "same_cluster": cluster, "new_test_stage": "stage_a",
                                         "retry": used + 1, "max_retries": KEEP_STRONG_MAX_RETRIES}, priority=2))
        elif stage in ("stage_a", "usr_repair", "pvr_repair"):
            _dr = stage_a_dead_reach_verdict(test, tests, cluster=cluster, profile_id=acct)
            if _dr.get("replace_account"):
                steps.append(_step("REPLACE_ACCOUNT", f"Stage A dead reach ({_dr['total_views']:,} views / 6 Reels): replace account",
                                   _dr["reason"], owner="replace the account",
                                   dot=["marketing_account_retire"],
                                   proposal={"rule": "R-REPLACE-PROPOSAL", **_dr}, priority=1))
            else:
                _why = "Most Reels missed attention; repairs need attention first."
                if _dr.get("dead_reach"):
                    _why = _dr["reason"]
                steps.append(_step("NEXT_CLUSTER", "No strong source: try the next cluster",
                                   _why, owner="choose the next cluster",
                                   proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster}),
                                             **({"dead_reach_warning": _dr} if _dr.get("dead_reach") else {})}, priority=2))
        else:
            steps.append(_step("FRESH_ECS", "New episodes under the working pair",
                               "The batch did not produce 2 qualified ECs; keep the individually qualified ones.",
                               proposal={"keep_ecs": strong}, priority=3))
    elif evr == "PRODUCTION_ACTIVE" or stage == "production":
        pass  # Production is steered by Production Health reviews and the funnel loop (production / funnel steps)
    elif evr == "FORMAT_PASS":
        steps.append(_step("C2_FORMAT_PASS", "C2 won: adopt the new Format for this pair", v.get("reason") or "",
                           owner="confirm the Format change", priority=3))
    elif evr == "B_PASS" or (stage in ("stage_b", "c2") and gate == "PASS" and action == "PRODUCE_FRESH_ECS"):
        steps.append(_step("B_PASS_KEEP_EPISODES", "Stage B passed: add the qualified episodes to Production",
                           v.get("reason") or "", owner="confirm", proposal={"qualified_ecs": qualified or strong,
                                                                         "next_one_change_test": one_change_test(test)}, priority=3))
    elif (action == "PRODUCE_FRESH_ECS" or evr == "A_PASS") and any(
            t.get("profile_id") == acct and _cluster_id(t) == cluster and t.get("ofm_stage") in ("production", "stage_b")
            and not t.get("archived") for t in tests):
        pass  # Production + Stage B already exist for this pair
    elif (action == "PRODUCE_FRESH_ECS" or evr == "A_PASS") and stage in ("stage_a", "usr_repair", "pvr_repair") and             (_bar := _stagea_bar(test, tests)).get("state") in ("fail", "hold"):
        # ap1129 STG (R-STAGEA-LIFT, only while in force): a later cluster must also reach her bar (half of her best running
        # cluster's current lift). Under it = the R-STAGEA-SWAP path (a fail for this model only); unreadable = hold, never a pass.
        if _bar["state"] == "fail":
            steps.append(_step("PARK_AND_NEXT_CLUSTER", f"Stage A under her bar: swap {cluster} for the next cluster",
                               _bar.get("why") or "", owner="choose the next cluster", dot=["marketing_cluster_evidence"],
                               proposal={"next_clusters": rank_clusters(acct, tests, clusters, {cluster}), "stagea_bar": _bar_brief(_bar)},
                               priority=2))
        else:
            steps.append(_step("STAGEA_BAR_HOLD", "Stage A passed today's judge; her bar cannot be read yet: hold",
                               _bar.get("why") or "", proposal={"stagea_bar": _bar_brief(_bar)}, priority=3))
    elif action == "PRODUCE_FRESH_ECS" or evr == "A_PASS":
        steps.append(_step("PRODUCTION_STAGE_B", "A PASS: start Production + Stage B with the winning sources",
                           "The pair works on this account; only ECs with their own US 30%+ go into Production (owner 2026-10-20).",
                           owner="confirm Production", dot=["marketing_test_start_production", "marketing_cluster_evidence_review"],
                           proposal={**_carry_ecs(ecs), "cluster_level": "TESTING (CORE after repeated owned wins)",
                                     "first_one_change_test": one_change_test(test)}, priority=2))
    elif action == "RUN_ACCOUNT_QUALIFICATION_V2":
        steps.append(_step("QUALIFICATION_V2", "One matched V2: same design, one US package (Outfit / Background / Presentation), its own 48 h clock",
                           "Valid V1 under 30% and V2 unused.", owner="approve the V2 US package",
                           proposal={"change": US_PACKAGE_FIELDS, "size": "same as V1", "read": "48 h"}, priority=2))
    elif action in ("REPLACE_ACCOUNT",) and stage == "account_qualification" and qual_no_v2():   # WR-8: no V2 words, no question
        steps.append(_no_v2_replace_step(v.get("reason")))
    elif action in ("REPLACE_ACCOUNT",):
        steps.append(_step("REPLACE_ACCOUNT", "Stop posting and replace this account",
                           "V1 missed and the completed V2 stayed under 30%.", owner="confirm the replacement", priority=2))
    elif gate == "UNPROVEN" or action == "UNPROVEN":
        steps.append(_step("UNPROVEN_RETIRE", "No valid pass by the budget cutoff: owner call (inconclusive, not proof)",
                           v.get("reason") or "", priority=2,
                           owner="qualify, replace or wait - never automatic" if qual_no_v2() else "qualify, run V2, replace or wait - never automatic"))
    elif action in ("AWARD_C1_PASS", "DECLARE_WINNER"):
        steps.append(_step("KEEP_NEW_TREATMENT", "C1 won: keep the new Hook/treatment as the control",
                           "Matched pairs beat the control by the declared uplift with USR/PVR held.",
                           owner="confirm the new control", priority=3))
    elif action in ("KEEP_CONTROL_TREATMENT", "REVERT_C1_VARIANT"):
        steps.append(_step("KEEP_CONTROL", "C1 lost: keep the original treatment",
                           "The challenger did not beat the control; test the next weakest signal.",
                           proposal={"next": one_change_test(test)}, priority=3))
    elif action == "KEEP_CONTROL_FORMAT":
        steps.append(_step("KEEP_FORMAT", "C2 lost: keep the current Format", v.get("reason") or "", priority=3))
    elif action == "SEND_CHANGED_STORY_TO_STAGE_B":
        steps.append(_step("STORY_CHANGE_IS_B", "The change altered the story/payoff: run it as a Stage B episode test",
                           "C1/C2 must keep the story; a new story belongs in Stage B.", priority=3))
    elif action == "REJECT_REPAIR_PACKAGE":
        steps.append(_step("REJECT_PACKAGE", "Reject the repair package, keep the original as control",
                           "The package broke an earlier KPI; that repair is used.", priority=2))
    elif action and action.startswith("RESTORE_"):
        steps.append(_step("ENTER_READINGS", "Enter the missing readings", v.get("reason") or action,
                           dot=["marketing_qualification_read_save"], priority=3))
    elif action:
        steps.append(_step(action, action.replace("_", " ").capitalize(), v.get("reason") or "", priority=4))

    # 3b. USR evidence: every scored read feeds the USR library (usr-feedback-loop step 4)
    if stage not in (None, "production") and gate not in ("WAIT", "PENDING", None) and _usr_unrecorded(test):
        steps.append({**_step("RECORD_USR_EVIDENCE", "Record this read in the USR library",
                           "Each scored Reel's US% and its Outfit / Background / Presentation feed the positive USR library.",
                           dot=["marketing_usr_evidence_record"], priority=5), "owner_bot": "analyst"})

    # 4. account rule: repeated USR misses with attention passing → replace the account
    usr_misses = (account_usr_misses or {}).get(acct, [])
    if len({(x[1] if isinstance(x, (tuple, list)) else x) for x in usr_misses} - {None}) >= 2:  # distinct clusters (owner 2026-10-25: 2, guide)
        steps.append(_step("REPLACE_ACCOUNT_USR", "This account keeps missing USR: replace it",
                           f"{len(usr_misses)} completed batches passed attention but missed USR on this account.",
                           owner="approve the replacement", priority=1))
    return {**head, "status": "live", "verdict": gate, "steps": sorted(steps, key=lambda s: s["priority"])}


FUNNEL_ORDER = ("bio_link", "platform_card", "platform_arrival", "subscriber_cvr", "first_buyer_cvr", "repeat_buyer_cvr")
# The OFM Doctor's one-variable equations per transition (letter: variable), in the order to try them.
FUNNEL_VARS = {
    "bio_link": [("W", "reason to click"), ("C", "bio call to action"), ("T", "link trust"), ("R", "pinned Reels"),
                 ("H", "highlights"), ("P", "profile picture"), ("F", "feed consistency")],
    "platform_card": [("W", "card wording (remove scammy language)"), ("C", "card call to action"), ("P", "picture"), ("B", "background")],
    "platform_arrival": [("D", "deep link"), ("R", "redirect"), ("I", "Instagram in-app browser"), ("S", "page speed"), ("L", "link provider")],
    "subscriber_cvr": [("I", "Instagram-to-Platform promise match"), ("B", "banner"), ("C", "bio copy"), ("P", "profile picture"),
                       ("F", "free-page positioning"), ("M", "model consistency"), ("Q", "content quantity")],
    "first_buyer_cvr": [("W", "welcome-message sequence"), ("T", "first-PPV delay"), ("E", "teaser asset"), ("G", "curiosity gap"),
                        ("S", "chatter-script wording"), ("P", "price"), ("F", "free-content quantity")],
    "repeat_buyer_cvr": [("F", "follow-up timing and frequency"), ("M", "teaser-to-purchase match"), ("Q", "PPV quality"),
                         ("C", "story/content continuity"), ("R", "relationship interaction"), ("S", "segmentation rule"), ("O", "second offer")]}
FUNNEL_SAMPLE = {"bio_link": "200 profile visits per version + 72 h", "platform_card": "100 bridge visits per version + 72 h",
                 "platform_arrival": "100 card clicks per version + 72 h", "subscriber_cvr": "500 platform visits + 250K views",
                 "first_buyer_cvr": "400 new subscribers, each observed 7 days", "repeat_buyer_cvr": "160 first buyers, each observed 14 days"}
# funnel Test changed_step (core/funnels.py) <-> funnel_period check key
STEP_OF = {"bio_link": "link_clicks", "platform_card": "card_clicks", "platform_arrival": "fanvue_clicks",
           "subscriber_cvr": "subs", "first_buyer_cvr": "first_buyers", "repeat_buyer_cvr": "repeat_buyers"}
KEY_OF = {v: k for k, v in STEP_OF.items()}
# Gate 8 buyer steps are Chatting-side Tests: the chat variable changes for new subscribers on the link; Reels, profile
# and links stay fixed. Read from the Chatting API cohorts (first PPV within 7 days; repeat within 14 days).
CHATTING_STEPS = {"first_buyer_cvr", "repeat_buyer_cvr"}


def _funnel_tests(tests: list[dict], handle_or_pid) -> list[dict]:
    out = []
    for c in tests:
        if c.get("evidence_domain") != "funnel":
            continue
        ids = set(c.get("profile_ids") or []) | {c.get("profile_id")}
        if handle_or_pid in ids:
            out.append(c)
    return out


def _tested(ft: list[dict], key: str) -> list[str]:
    return [str((c.get("funnel_scope") or {}).get("changed_variable") or "").lower() for c in ft
            if (c.get("funnel_scope") or {}).get("changed_step") == STEP_OF[key]]


def _next_variable(key: str, tested: list[str]):
    for letter, name in FUNNEL_VARS[key]:
        if not any(name.split(" (")[0].lower() in x or x == letter.lower() for x in tested):
            return {"letter": letter, "variable": name}
    return None


def funnel_steps(period: dict | None, tests: list[dict] | None = None, verdicts: dict | None = None) -> list[dict]:
    """Funnel loop for accounts in Production (testing-flow section 9). Per account:
    a live funnel Test -> follow its verdict (wait / lock and move to the next gate / revert and try the next variable);
    otherwise the FIRST transition below target with its sample met -> propose a one-variable funnel Test (V1 control vs
    V2), sample not met -> wait; a transition that passed before and is now below -> check the route first."""
    tests, verdicts = tests or [], verdicts or {}
    out = []
    for a in (period or {}).get("accounts") or []:
        if not a.get("applicable"):
            continue  # not in Production: the funnel is not counted (owner rule)
        pid, handle = a.get("profile_id"), a.get("handle")
        ft = _funnel_tests(tests, pid)
        live = [c for c in ft if not c.get("archived") and not c.get("failed")
                and (verdicts.get(c.get("id")) or {}).get("gate_status") not in ("PASS", "BELOW_TARGET")]
        if live:
            c = live[0]
            v = verdicts.get(c.get("id")) or {}
            key = KEY_OF.get((c.get("funnel_scope") or {}).get("changed_step"), "")
            act = v.get("next_action") or ""
            if act in ("COMPLETE_FUNNEL_TEST_SETUP",):
                code, title = "FUNNEL_FINISH_SETUP", "Finish the funnel Test setup (destination ID, one named changed variable)"
            elif act == "REPAIR_FUNNEL_TRACKING":
                code, title = "FUNNEL_FIX_TRACKING", "Fix the funnel tracking for this version"
            else:
                code, title = "FUNNEL_WAIT", "Funnel Test running: wait for its sample and reporting delay"
            out.append(_step(code, "{} - {}".format(title, handle), "{} ({}). Sample: {}".format(c.get("id"), (c.get("funnel_scope") or {})
                             .get("changed_variable"), FUNNEL_SAMPLE.get(key, "")), priority=4))
            continue
        decided = [c for c in ft if (verdicts.get(c.get("id")) or {}).get("gate_status") in ("PASS", "BELOW_TARGET")]
        decided.sort(key=lambda c: str(c.get("created") or ""))
        if decided:
            last = decided[-1]
            v = verdicts.get(last.get("id")) or {}
            key = KEY_OF.get((last.get("funnel_scope") or {}).get("changed_step"), "")
            if v.get("gate_status") == "BELOW_TARGET" and key:
                nxt = _next_variable(key, _tested(ft, key))
                if nxt is None:  # owner 2026-10-20: every variable on this step lost
                    out.append(_step("FUNNEL_ALL_LOST", "Funnel: every variable on {} lost on {} - your call".format(key.replace("_", " "), handle),
                                     "All {} variables were tested and none reached the target. Choose: a positioning review, or accept this step "
                                     "as it is and move on to the next one.".format(len(FUNNEL_VARS[key])),
                                     owner="positioning review, or accept and move on", proposal={"step": key, "options": ["positioning_review", "accept_and_move_on"]},
                                     priority=2))
                    continue
                out.append(_step("FUNNEL_REVERT_NEXT_VARIABLE", "Funnel: {} lost - revert it and test the next variable on {}".format(
                                 (last.get("funnel_scope") or {}).get("changed_variable"), handle),
                                 "V2 did not reach the target; the control stays. One variable at a time.",
                                 owner="approve the next variable", proposal={"step": key, "next_variable": nxt, "sample": FUNNEL_SAMPLE[key]},
                                 priority=3))
                continue
        checks = {c.get("key"): c for c in a.get("checks") or []}
        passed_before = {KEY_OF.get((c.get("funnel_scope") or {}).get("changed_step")) for c in decided
                         if (verdicts.get(c.get("id")) or {}).get("gate_status") == "PASS"}
        for key in FUNNEL_ORDER:
            c = checks.get(key) or {}
            value, target = _num(c.get("value")), _num(c.get("target"))
            sample = c.get("sample") or {}
            sv, req = _num(sample.get("value")), _num(sample.get("required"))
            if c.get("status") in ("pass", "within") or (value is not None and target is not None and value >= target):
                continue
            if c.get("status") in ("not_applicable",):
                continue
            if key == "subscriber_cvr" and value is not None and (_num((a.get("values") or {}).get("views")) or 0) < 250000:
                out.append(_step("FUNNEL_COLLECT_SAMPLE", "Funnel: {} needs 250K views on {}".format(c.get("label") or key, handle),
                                 "{} views so far; the subscription gate needs 500 platform visits AND 250K views.".format(
                                     (a.get("values") or {}).get("views")), priority=6))
                break
            if value is None or (req and (sv or 0) < req):
                out.append(_step("FUNNEL_COLLECT_SAMPLE", "Funnel: {} needs more data on {}".format(c.get("label") or key, handle),
                                 "{} so far; needed {}. Earlier steps pass or are still collecting.".format(sv, FUNNEL_SAMPLE[key]), priority=6))
                break
            if key in passed_before:
                out.append(_step("FUNNEL_ROUTE_REGRESSION", "Funnel: {} passed before and dropped on {}".format(c.get("label") or key, handle),
                                 "Sudden drop on a locked step: check the last passing route (links, redirect, page) before any copy edit.",
                                 owner="confirm the route check", priority=2))
                break
            nxt = _next_variable(key, _tested(ft, key))
            chat = key in CHATTING_STEPS
            why = ("First failing buyer step with its cohort met. Chatting Test (HoleAI runs the chats; Vincent decides): change ONE chat "
                   "variable in HoleAI for new subscribers (V1 current vs V2). One shared Stacked link: subscriber and buyer numbers "
                   "are account-wide, not per link or per account. Reels, profile and links stay as they are." if chat else
                   "First failing transition with its sample met. Change ONE variable (V1 control vs V2); never change "
                   "winning Reels for a downstream problem.")
            out.append(_step("PROPOSE_FUNNEL_TEST", "{} test: {} on {} ({} vs target {})".format("Chatting" if chat else "Funnel",
                             c.get("label") or key, handle, value, target), why, owner="approve the variable and the V2 change",
                             proposal={"step": key, "changed_step": STEP_OF[key], "next_variable": nxt, "sample": FUNNEL_SAMPLE[key],
                                       "team": "chatting" if chat else "marketing",
                                       "declaration": "V1 = current; V2 = V1 with {} changed".format((nxt or {}).get("variable"))},
                             priority=3))
            break
        else:
            # every transition passes: check the per-1M-views yields (a pass on rates can still be thin on volume)
            for key, upstream in (("subs_per_1m", "Production PVR and the bio link"), ("buyers_per_1m", "subscriber volume and first-PPV conversion")):
                c = checks.get(key) or {}
                value, target = _num(c.get("value")), _num(c.get("target"))
                sample = c.get("sample") or {}
                sv, req = _num(sample.get("value")), _num(sample.get("required"))
                if value is not None and target is not None and value < target and (not req or (sv or 0) >= req):
                    out.append(_step("FUNNEL_PER_1M_LOW", "Funnel: {} below target on {} ({} vs {})".format(c.get("label") or key, handle, value, target),
                                     "Every conversion passes but the yield per 1M views is low: look upstream at {}.".format(upstream),
                                     owner="choose the upstream test", priority=4))
                    break
    return out


# v221b (Vincent 2026-10-28 20:32 ICT "yes tell claude to fix that"): POS-02 no longer waits for a PVR repair (removed in v221).
# Doc values (testing-flow POS-02), not new rules: 2 distinct clusters, organic US 30%+, 3,000+ reach, PVR under 2.5%.
POS02 = {"clusters": 2, "usr": 30.0, "reach": 3000, "pvr": 2.5}


# pull-1112 (R-PULL-IN-PRODUCTION, Vincent Nov 12): positioning iterates only from Production evidence and climbs a ladder:
# 2 low clusters of ONE desire = the desire does not pull -> move off that desire (no positioning review); low clusters across
# 2+ desires -> the positioning review (POS-02). Before the Monday window the old trigger (any 2 clusters) stands.
PULL_FROM_ISO = "2026-11-15T23:00:00Z"


def _now_utc():
    from datetime import datetime as _d, timezone as _tz
    return _d.now(_tz.utc)


def _desire_of() -> dict:
    try:
        import market_desire as MD
        out = {}
        for k, r in MD.desire_rows().items():
            for c in r.get("clusters_confirmed") or []:
                out.setdefault(c, k)
        return out
    except Exception:  # noqa: BLE001  unknown desires = treated as different desires (never hides a review)
        return {}


def pull_ladder(clusters, desire_of: dict, now=None) -> dict:
    """Pure. {review: bool, move_off: [desires with 2+ low clusters]} for an account's low-pull clusters (2+ assumed)."""
    from datetime import datetime as _d, timezone as _tz
    now = now or _now_utc()
    if now < _d(2026, 11, 15, 23, 0, tzinfo=_tz.utc):
        return {"review": True, "move_off": []}
    by = {}
    for i, c in enumerate(list(clusters or [])):
        by.setdefault((desire_of or {}).get(c) or f"?{c or i}", []).append(c)
    return {"review": len(by) >= 2, "move_off": sorted(d for d, cs in by.items() if len(cs) >= 2 and not d.startswith("?"))}


def _move_off_step(acct, desire, clusters) -> dict:
    return _step("MOVE_OFF_DESIRE", "Views, no pull: clusters {} of desire {} on {} stay under PVR 2.5% - move off this desire".format(
                     ", ".join(str(c) for c in clusters), desire, acct),
                 "R-PULL-IN-PRODUCTION (Vincent Nov 12): two clusters of one desire held views but not profile visits, so the desire does "
                 "not pull, not the position. No PVR repair (R-REPAIR). Stop deepening this desire (R-EXPLORE: it is closed for picks) "
                 "and keep the fortresses that still pay. The positioning review waits until clusters of 2+ desires are low.",
                 owner="confirm moving off the desire", priority=2)


def pos02_clusters(tests: list[dict], verdicts: dict | None) -> dict:
    """POS-02 trigger data per account: {profile_id: {cluster: test_id}}. Per account x cluster only the LATEST scored
    PVR-gated read counts (Stage B and later; Stage A never judges PVR). It counts when the engine passed the declared
    sample at equal age (else WAIT), attention + USR passed (first failed KPI = PVR), USR 30%+, reach 3,000+ and PVR
    under 2.5%. A later read at 2.5%+ clears that cluster. Escalation flag only; Polaris never decides it."""
    latest = {}
    for t in tests:
        v = (verdicts or {}).get(t.get("id")) or {}
        m = v.get("measurements") or {}
        cl = _cluster_id(t)
        if t.get("archived") or cl is None or not m.get("pvr_gate") or _num(m.get("pvr")) is None:
            continue
        if v.get("gate_status") in (None, "WAIT", "UNSCORED", "INVALID", "ERROR"):
            continue
        key, when = (t.get("profile_id"), cl), str(t.get("final_read_at") or t.get("created") or "")
        if key not in latest or when >= latest[key][0]:
            latest[key] = (when, t, v, m)
    out = {}
    for (acct, cl), (_w, t, v, m) in latest.items():
        usr, reach, pvr = _num(m.get("usr")), _num(m.get("pvr_denominator")), _num(m.get("pvr"))
        if (v.get("first_failed_kpi") == "PVR" and pvr < POS02["pvr"] and usr is not None and usr >= POS02["usr"]
                and reach is not None and reach >= POS02["reach"]):
            out.setdefault(acct, {})[cl] = t.get("id")
    return out


def portfolio_steps(tests: list[dict], target: int | None = None, feeds: dict | None = None,
                    verdicts: dict | None = None) -> list[dict]:
    """Account portfolio: the owner's goal is at least 3 qualified accounts (not one replacement per failed account)."""
    target = int(target or _cfg("qualified_accounts_target", 3))
    qualified = {t.get("profile_id") for t in tests if t.get("ofm_stage") == "account_qualification"
                 and ((t.get("qualification_read") or {}).get("decision") or {}).get("value") == "QUALIFY"}
    running = [t for t in tests if t.get("ofm_stage") == "account_qualification" and not t.get("failed") and not t.get("archived")
               and not ((t.get("qualification_read") or {}).get("decision") or {}).get("value")
               and (feeds is None or ((feeds.get(t.get("profile_id")) or {}).get("updated_at")))]  # dropped accounts do not count
    steps = []
    # Positioning review (POS-02), v221b (Vincent 2026-10-28 20:32 ICT "yes tell claude to fix that"): no PVR repair step any more (v221). Trigger = pos02_clusters():
    # 2 distinct clusters pass attention + organic US 30%+, reach 3,000+ at equal age, both stay PVR under 2.5%.
    for acct, cl in pos02_clusters(tests, verdicts).items():
        _lad = {"review": False, "move_off": []}
        if len(cl) >= POS02["clusters"]:   # pull-1112: desire step first
            _lad = pull_ladder(sorted(cl), _desire_of(), _now_utc())
            _dof = _desire_of()
            for _d in _lad["move_off"]:
                steps.append(_move_off_step(acct, _d, sorted(c for c in cl if _dof.get(c) == _d)))
        if _lad["review"]:
            steps.append(_step("POSITIONING_REVIEW", "Two clusters stay under PVR 2.5% on {}: positioning review (POS-02)".format(acct),
                               "Clusters {} (Tests {}) passed attention + organic US 30%+ with 3,000+ reach at equal age and stay "
                               "under PVR 2.5% (no PVR repair, Vincent 2026-10-28). Escalation flag only: also check tracking / "
                               "account health and that no repeatable winner or qualified Polaris contradicts it. The Strategist "
                               "drafts the POS-02 challenger, Vincent decides; no bot edits ICP / POS / Brand Core.".format(
                                   ", ".join(sorted(cl)), ", ".join(str(cl[k]) for k in sorted(cl))),
                               owner="decide whether to test POS-02", priority=1))
    try:   # v224 (Vincent 2026-10-28 22:04 ICT "lets close all the loops"): the 30-day model check, flag to Vincent only
        import market_desire as MD
        mc = MD.model_check(tests, verdicts)
        if mc.get("suspected"):
            steps.append(_step("MODEL_SUSPECTED", "Model (ICP / POS) suspected: every tested cluster is low after 30+ days",
                               mc["status"] + " Clusters: " + ", ".join(c["cluster"] for c in mc["clusters"] if c.get("counted"))
                               + ". Flag for Vincent only: the Strategist drafts what to question (ICP desire, POS, Brand Core);"
                               " no bot edits ICP / POS / Brand Core / the model, nothing runs by itself.",
                               owner="Vincent: is the model wrong?", priority=1))
    except Exception:
        pass
    if len(qualified) < target and not running:
        steps.append(_step("PREPARE_NEXT_ACCOUNT", f"Get the next account into qualification ({len(qualified)}/{target} qualified)",
                           "Owner goal: at least 3 qualified accounts. Reuse Position, Brand Core and research; one fresh account at a time.",
                           owner="which prepared account goes next", priority=3))
    return steps


def parent_check_steps(tests_all: list[dict], verdicts: dict) -> list[dict]:
    """pivot-check 2026-10-25 (Vincent: "read our docs ... and add that to the feedback loops"). Drive "A.I OFM Marketing",
    20K - NEW Macro 2 "When to challenge the parent hypothesis" + STEP 27 POSITION / NICHE SUSPECT RULE: three distinct
    evidence-backed Strategy Clusters all fail valid Stage-A attention under the same Position -> POSITION SUSPECT.
    Review shared execution / production problems first; an owner decision is required to open a POS-02 challenger.
    Never an automatic pivot. Only valid Stage A reads with no strong EC count (next_action CHANGE_CLUSTER_OR_EC);
    INVALID windows never count; a cluster that ever passed Stage A / reached Stage B or Production never counts.
    POS-02 (PVR), ICP-02 and the economics trigger stay in marketing_operating_state parent_review."""
    failed, passed = {}, set()
    for t in tests_all:
        c = _cluster_id(t)
        if not c:
            continue
        v = verdicts.get(t.get("id")) or {}
        stage = t.get("ofm_stage")
        if str(v.get("evidence_result") or "").upper() in ("A_PASS", "B_PASS") or stage in ("stage_b", "production", "c1", "c2"):
            passed.add(c)
        if (stage == "stage_a" and v.get("next_action") == "CHANGE_CLUSTER_OR_EC"
                and str(v.get("gate_status") or "").upper() != "INVALID"):
            failed.setdefault(c, []).append(t.get("id"))
    bad = {c: ids for c, ids in failed.items() if c not in passed}
    if len(bad) < 3:
        return []
    return [{**_step("POSITION_SUSPECT", "Position suspect: {} distinct clusters failed valid Stage A attention".format(len(bad)),
                     "Clusters: {}. 20K - NEW STEP 27: review shared execution / production problems first, then Vincent decides "
                     "whether to open a declared POS-02 challenger. Not proof the Position is dead; never an automatic pivot "
                     "(skill testing-flow 6b).".format("; ".join("{} ({})".format(c, ", ".join(str(i) for i in ids))
                                                                    for c, ids in sorted(bad.items()))),
                     owner="decide whether to open a POS-02 challenger", priority=2),
             "proposal": {"clusters": sorted(bad), "tests": bad, "rule": "20K - NEW STEP 27"}, "owner_bot": "strategist"}]


LANE_STEPS = {
    # Formal Repair (core/formal_repair, 7-day original vs replacement)
    "KEEP_ORIGINAL": ("FORMAL_KEEP_ORIGINAL", "Formal Repair: keep the original account", "confirm keeping the original", 2),
    "REPLACE_ORIGINAL": ("FORMAL_REPLACE_ORIGINAL", "Formal Repair: replace the original account", "confirm the replacement", 2),
    "RUN_FOCUSED_RETEST": ("FORMAL_FOCUSED_RETEST", "Formal Repair: run the focused retest", "approve the retest", 2),
    "OWNER_DECISION_REQUIRED": ("FORMAL_OWNER_DECISION", "Formal Repair: owner decision needed", "decide", 2),
    "DO_NOT_RUN_FORMAL_REPAIR": ("FORMAL_NOT_ELIGIBLE", "Formal Repair is not eligible here", None, 4),
    # Carousels (core/carousel_ofm, 9 distinct posts read at 7 days)
    "FINISH_CAROUSEL_SAMPLE": ("CAROUSEL_FINISH_SAMPLE", "Carousels: post the 9 distinct posts and read at 7 days", None, 4),
    "RUN_CAROUSEL_STAGE_A": ("CAROUSEL_START_STAGE_A", "Carousel baseline frozen (not a win): start the carousel Stage A", "confirm", 3),
    # owner 2026-10-25 (guide 5): carousel versions V2 (cover / presentation or fresh ECs), V3 (US package S/L/O/M),
    # V4 (personality / curiosity / CTA); new Test ID, same 9-post / 7-day plan
    "RUN_FRESH_CAROUSEL_ECS_OR_C1": ("CAROUSEL_ATTENTION_V2", "Carousels: attention below 1.5x - fresh ECs or a V2 cover / presentation test (C1)", "choose fresh ECs or the one treatment", 3),
    "RUN_CAROUSEL_USR_REPAIR": ("CAROUSEL_USR_REPAIR", "Carousels: V3 US package (Situation / Language / Outfit / Music)", "approve the US package", 3),
    # v221 (Vincent 2026-10-28: no PVR repairs): the engine's V4 PVR package is a PVR miss = lesson + fresh ECs
    "RUN_CAROUSEL_PVR_REPAIR": ("CAROUSEL_PVR_MISS", "Carousels: PVR under 2.5% - write the lesson, then fresh ECs (no PVR repair)", "approve the lesson text", 3),
    # cleanup-1202 R4-3: the scorer's own lesson code once the core/carousel_ofm release lands (R-REPAIR: "No PVR repair: a PVR miss =
    # a lesson + the next source"); the old code above stays for verdicts stored before it
    "WRITE_CAROUSEL_PVR_LESSON": ("CAROUSEL_PVR_MISS", "Carousels: PVR under 2.5% - write the lesson, then fresh ECs (no PVR repair)", "approve the lesson text", 3),
    "REJECT_CAROUSEL_PACKAGE": ("CAROUSEL_REJECT_PACKAGE", "Carousels: the package broke an earlier KPI - reject or revise it", "reject or revise", 2),
    "RESTORE_POST_US_REACH": ("CAROUSEL_READ_US", "Carousels: add each post's reached-audience US % (7-day read)", None, 3),
    "RESTORE_FROZEN_CAROUSEL_BASELINE": ("CAROUSEL_BASELINE", "Carousels: enter the preceding 9 comparable carousels' reach (frozen baseline)", None, 3),
    "RECORD_CAROUSEL_STAGE_B_CRITERIA": ("CAROUSEL_KEEP_RECIPE", "Carousels: lane holds - keep the recipe, supply fresh ECs (Stage B)", "confirm the lane", 3),
    "RERUN_VALID_CAROUSEL_BATCH": ("CAROUSEL_RERUN", "Carousels: invalid batch, fix and rerun", None, 2),
}


def carousel_portfolio_steps(tests_all: list[dict], verdicts: dict) -> list[dict]:
    """Guide 5 portfolio loop (owner 2026-10-25): 2-3 candidate carousel lanes per account (one Test = one Strategy
    Cluster x Carousel Format); archive a weak lane and queue the next; repeated PVR misses after PVR packages on
    distinct clusters -> Positioning review."""
    out, by_acct = [], {}
    for t in tests_all:
        if t.get("evidence_domain") == "carousel" and not t.get("archived"):
            by_acct.setdefault(t.get("profile_id"), []).append(t)
    for acct, ts in by_acct.items():
        lanes = {(_cluster_id(t), str((t.get("carousel_format") or t.get("format") or {}).get("id") or "carousel"))
                 for t in ts if not t.get("failed")}
        if len(lanes) < 2:
            out.append(_step("CAROUSEL_QUEUE_LANE", f"Carousels on {acct}: queue a second candidate lane",
                             f"{len(lanes)} carousel lane running; the guide keeps 2-3 Position/ICP-aligned lanes "
                             "(Strategy Cluster x Carousel Format) so a weak one can be replaced.",
                             owner="choose the next lane", dot=["marketing_carousel_test_create"],   # [cclist-1108] clusters: Elle's registry only
                             priority=6))
        weak = [t for t in ts if not t.get("failed") and (verdicts.get(t.get("id")) or {}).get("next_action") == "REJECT_CAROUSEL_PACKAGE"]
        for t in weak:
            out.append(_step("CAROUSEL_ARCHIVE_WEAK_LANE", f"Carousel lane {t.get('id')}: archive it and start the next candidate",
                             "Its package broke an earlier KPI; keep the evidence, archive the lane and replace it.",
                             owner="archive or revise", priority=4))
        pvr_misses = {_cluster_id(t) for t in ts if (t.get("ofm_metrics") or {}).get("package_kpi") == "PVR"
                      and (verdicts.get(t.get("id")) or {}).get("first_failed_kpi") == "PVR"}
        if len(pvr_misses - {None}) >= 2:
            out.append(_step("CAROUSEL_POSITIONING_REVIEW", f"Carousels on {acct}: PVR keeps failing after repairs - Positioning review",
                             "PVR stayed under 2.5% after a V4 package on {} clusters. Review the Position; protect the working "
                             "Reel positioning.".format(len(pvr_misses - {None})), owner="decide on the Positioning review", priority=2))
    return out


def lane_steps(tests_all: list[dict], verdicts: dict, lessons: set | None = None) -> list[dict]:
    """Formal Repair and carousel Tests (testing-flow sections 6 and 11) plus carousel qualification posts; and the lesson
    of every decided non-Reel Test (funnel, Chatting, Formal Repair, carousel)."""
    out = []
    for t in tests_all:
        if t.get("evidence_domain") in (None, "reel") or t.get("id") in (lessons or set()):
            continue
        v = verdicts.get(t.get("id")) or {}
        decided = t.get("failed") or t.get("archived") or v.get("gate_status") in ("PASS", "BELOW_TARGET") and \
            v.get("next_action") not in (None, "WAIT_FOR_GATE_6_SAMPLE_OR_REPORTING_DELAY")
        if decided:
            out.append({**_step("WRITE_LESSON", "Write the takeaway for this decided {} Test".format(t.get("evidence_domain")),
                                "Every decided Test gets a lesson (skill test-lesson-analysis): what changed, what it did, what to try next.",
                                owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6),
                        "test_id": t.get("id"), "lane": t.get("evidence_domain")})
    for t in tests_all:
        if t.get("evidence_domain") not in ("formal_repair", "carousel") or t.get("archived") or t.get("failed"):
            continue
        v = verdicts.get(t.get("id")) or {}
        act = v.get("next_action") or ""
        code, title, owner, prio = LANE_STEPS.get(act) or (
            ("LANE_FIX_EVIDENCE", "Enter or fix the missing evidence", None, 3) if act.startswith(("RESTORE_", "FIX_"))
            else ("LANE_" + (act or "WAIT"), (act or "wait").replace("_", " ").capitalize(), None, 5))
        why = v.get("reason") or act
        if v.get("flow_next"):
            title = v["flow_next"]
        if t.get("evidence_domain") == "carousel":
            if v.get("next_package"):
                pk = v["next_package"]
                why += " Next: {} = {}; change {}; keep {}.".format(pk["version"], pk["kind"], ", ".join(pk["change"]), ", ".join(pk["keep"]))
            if v.get("missing"):
                why += " Missing: " + "; ".join(v["missing"][:4]) + "."
        out.append({**_step(code, "{} - {}".format(title, t.get("id")), why, owner=owner,
                            dot=["marketing_carousel_tests", "marketing_carousel_test_post"] if t.get("evidence_domain") == "carousel" else None,
                            priority=prio),
                    "test_id": t.get("id"), "lane": t.get("evidence_domain")})
    out.extend(carousel_portfolio_steps(tests_all, verdicts))
    try:
        import carousel_qualification as CQ
        from datetime import datetime as _d, timezone as _tz
        for row in CQ.dataset().get("posts") or []:
            sig = row.get("signal") or {}
            if row.get("archived") or not row.get("posted_at"):
                continue
            try:
                age = (_d.now(_tz.utc) - _d.fromisoformat(str(row["posted_at"]).replace("Z", "+00:00"))).days
            except (ValueError, TypeError):
                age = 0
            if sig.get("outcome") == "MISSING_POST_GEOGRAPHY" and age >= 7:
                out.append(_step("CAROUSEL_READ_POST", "Read the carousel post's US reach ({})".format(row.get("id")),
                                 "Posted {} days ago: add the post-level reached-audience US% (follower geography never substitutes).".format(age),
                                 dot=["marketing_carousel_read_add"], priority=5))
            elif sig.get("outcome") == "LOW_USR_REVIEW" and not row.get("latest_review"):
                out.append(_step("CAROUSEL_LOW_USR_REVIEW", "Carousel post under 30% US: review it ({})".format(row.get("id")),
                                 sig.get("next_action") or "", owner="review the post", dot=["marketing_carousel_review"], priority=5))
    except Exception:
        pass
    return out


def loop_steps() -> list[dict]:
    """2026-10-20 loops: system alerts (holefm-health), stories readings / drops, posting-time advice."""
    out = []
    try:
        hs = json.loads(Path("/var/lib/holefm-health/status.json").read_text(encoding="utf-8"))
        for al in hs.get("alerts") or []:
            out.append(_step("SYSTEM_ALERT", al.get("title") or "System alert", al.get("detail") or "",
                             owner="fix or tell Claude Code" if al.get("level") == "critical" else "check when you can",
                             priority=1 if al.get("level") == "critical" else 2))
    except (OSError, ValueError):
        pass
    try:
        import stories as ST
        _held = ST.hold()   # v167 (bots' dry check 2026-10-25): no Story readings are asked for while the hold is on
        for a in ([] if _held else (ST.summary().get("accounts") or [])):
            if a.get("missing_days"):
                out.append(_step("ENTER_STORY_READINGS", "Type yesterday's story numbers for {}".format(a.get("handle") or a.get("profile_id")),
                                 "Missing days: {}. Story views, link taps and replies from Vincent's Pixel Insights screenshots (missing stays missing).".format(
                                     ", ".join(a["missing_days"])), dot=["marketing_story_read_save"], priority=6))
            for f in a.get("flags") or []:
                out.append(_step("STORY_DROP", "Stories: {} on {}".format(f, a.get("handle") or a.get("profile_id")),
                                 "Check what changed (story type, timing, link sticker) before the next week.", owner="look at the stories", priority=5))
    except Exception:
        pass
    try:
        import look_loop as LL
        lk = LL.build()
        for r in lk["recommendations"]:
            if r["kind"] == "promote":
                out.append(_step("LOOK_PROMOTE", r["title"], r["why"] + ". " + r["how"] + ".",
                                 owner="approve the look in the USR library", dot=["marketing_looks", "marketing_look_adopt"], priority=4))
            elif r["kind"] == "brand_core":
                out.append(_step("LOOK_BRAND_CORE", r["title"], r["why"] + ". A Brand Core change is the owner's call.",
                                 owner="decide", dot=["marketing_looks", "marketing_look_adopt"], priority=6))
            elif r["kind"] == "describe":
                out.append({**_step("LOOK_DESCRIBE", r["title"], r["why"] + ". The Analyst records the evidence (marketing_usr_evidence_record); adopting a look is ask first.",
                                 dot=["marketing_looks", "marketing_usr_evidence_record", "marketing_look_adopt"], priority=7), "owner_bot": "analyst"})
    except Exception:
        pass
    try:
        import posting_time as PT
        for pid, a in PT.all_accounts().items():
            if a.get("status") != "ok":
                continue
            judged = [x for x in a.get("slots") or [] if x.get("verdict") not in ("too few",)]
            if any(x.get("verdict") == "better" for x in judged):
                out.append(_step("POSTING_TIME", "Posting time on {}: {}".format(a.get("handle") or pid, a.get("advice")),
                                 "Median views at 72 h by US Eastern time slot vs the account median (3+ Reels per slot).",
                                 owner="adjust the schedule if you agree", priority=8))
            elif len(judged) <= 1:
                out.append(_step("POSTING_TIME_SPREAD", "Posting time on {}: almost every Reel goes out in one time slot".format(a.get("handle") or pid),
                                 "To learn the best time, post a few Reels in another US-time slot (morning or afternoon ET).",
                                 owner="optional", priority=9))
    except Exception:
        pass
    return out


def scale_plan(period: dict | None, ph: dict | None) -> dict:
    """Macro 10-12: owned 30-day NET per 1M views -> required monthly views -> Reels -> Production accounts.
    Needs a mature cohort NET; until then it says what is missing (never a guess)."""
    target = _num(_cfg("monthly_net_target", 20000)) or 20000
    per_acct = _per_account_month()
    net1m = None
    for a in (period or {}).get("accounts") or []:
        c = next((c for c in a.get("checks") or [] if c.get("key") == "net_per_1m"), {})
        if _num(c.get("value")) is not None and a.get("applicable"):
            net1m = (net1m or 0) + _num(c["value"])
    views = []
    for g in (ph or {}).get("groups") or []:
        views += [_num(r.get("views")) for r in g.get("reels") or [] if _num(r.get("views")) is not None]
    avg_views = round(sum(views) / len(views)) if views else None
    missing = [m for m, v in (("mature 30-day NET per 1M views (a 400-subscriber cohort aged 30 days)", net1m),
                              ("Production Reels with views", avg_views)) if v is None]
    if missing:
        return {"status": "needs_data", "missing": missing, "target_monthly_net": target,
                "formula": "required views = target / (NET per 1M) x 1M; Reels = views / average views per Reel; "
                           "accounts = Reels / Reels per account per month"}
    req_views = target / net1m * 1_000_000
    reels = req_views / avg_views
    return {"status": "ready", "target_monthly_net": target, "net_per_1m": round(net1m, 2), "required_monthly_views": round(req_views),
            "avg_views_per_reel": avg_views, "required_reels_month": round(reels), "reels_per_account_month": per_acct,
            "required_production_accounts": -(-round(reels) // int(per_acct)),
            "rule": "Check capacity, direct cost and contribution margin (owner limits) before adding input; one scale lever at a time."}


# Steps that start a new batch: their brief is drafted from what the loops already learned (owner 2026-10-19).
NEW_BATCH_CODES = {"FINISH_SAMPLE", "START_STAGE_A", "KEEP_STRONG_REPLACE_WEAK", "NEXT_CLUSTER", "PARK_AND_NEXT_CLUSTER", "FRESH_ECS",
                   "KEEP_NEW_TREATMENT", "KEEP_CONTROL", "KEEP_FORMAT", "USR_REPAIR", "PVR_MISS", "PRODUCTION_STAGE_B",
                   "PROD_USR_REPAIR", "PROD_C1_HOOK", "PROD_PVR_MISS", "QUALIFICATION_V2", "REJECT_PACKAGE", "STORY_CHANGE_IS_B"}


def brief_inputs(cluster, tests: list[dict], learnings: dict, clusters: dict | None, account=None) -> dict:
    """What the next brief must start from: the owner-approved lessons of earlier Tests on this cluster (newest first),
    the cluster's evidence level / role, and the positive USR combination. Dot quotes these in the brief."""
    cid = _cluster_id({"strategy_cluster": cluster}) if cluster and not isinstance(cluster, dict) else _cluster_id({"strategy_cluster": cluster or {}})
    same = [t.get("id") for t in tests if (cid and _cluster_id(t) == cid) or (account and t.get("profile_id") == account)]
    notes = []
    for tid in same:
        for n in (learnings or {}).get(tid) or []:
            if isinstance(n, dict) and n.get("learned"):
                notes.append({"test_id": tid, "learned": n["learned"], "tags": n.get("tags") or [], "at": n.get("at")})
    notes.sort(key=lambda n: str(n.get("at") or ""), reverse=True)
    card = next((c for c in (clusters or {}).get("clusters") or [] if str(c.get("id") or "").upper() == str(cid or "").upper()), None) or {}
    decided = {t.get("id") for t in tests if t.get("failed") or t.get("archived") or
               ((t.get("qualification_read") or {}).get("decision") or {}).get("value")}
    return {"cluster": cid, "lessons": notes[:6],
            "lessons_missing_for": [t for t in same if t in decided and not (learnings or {}).get(t)],
            "evidence_level": card.get("evidence_level"), "primary_role": card.get("primary_role") or card.get("role"),
            "us_package": us_package_suggestion(cid),
            "source_creators": _top_creators(),
            "rule": "Start the brief from these lessons; never repeat a change a lesson says lost. Missing lessons first. "
                    "Pick sources first from the creators whose ECs already passed (source_creators)."}


def _top_creators():
    try:
        import source_yield as SY
        return [c for c in SY.build().get("creators") or [] if c.get("reels", 0) >= 2][:5]
    except Exception:
        return []


DOT_CODES = {"AUTO_VARIABLES_RUN", "FINISH_SAMPLE", "RECORD_USR_EVIDENCE", "REJECT_PACKAGE", "FRESH_ECS", "KEEP_FORMAT", "KEEP_CONTROL", "LOOK_DESCRIBE",
             "FIX_TRACKING", "RECONCILE_TRACKING", "FUNNEL_FIX_TRACKING", "FUNNEL_FINISH_SETUP", "CONFIRM_REEL_MAPPING"}
WAIT_CODES = {"AWAIT_POSTS", "AWAIT_REACH", "FUNNEL_COLLECT_SAMPLE", "FUNNEL_WAIT", "ACCOUNT_QUALIFYING", "WAIT_STABLE",
              "WAIT_PHONE_READ"}   # verdicts5 change 1


def step_lane(step: dict) -> str:
    """Owner 2026-10-20: the list is grouped into Your call / the bots are on it (lane id 'dot' kept) / Waiting."""
    code = step.get("code")
    if code in WAIT_CODES:
        return "wait"
    if code in DOT_CODES:
        return "dot"
    return "you"


_GUIDE_CACHE: dict = {}
_GUIDE_LOCK = None


def _state_stamp() -> float:
    """Newest change among the state files the guide reads (state/*.json and *.jsonl)."""
    import os as _os
    newest = 0.0
    try:
        for e in _os.scandir(ROOT / "state"):
            if e.name.endswith((".json", ".jsonl")) and not e.name.startswith(("autoloop", "autopilot_", "insights_reader", "net_attribution")):
                newest = max(newest, e.stat().st_mtime)
    except OSError:
        pass
    return newest


def guide(test_id: str | None = None) -> dict:
    """Cached _guide_build (see module note 2026-10-25): reuse a build made after the last state change and under 30 s old."""
    import copy as _copy
    import threading as _th
    import time as _time
    global _GUIDE_LOCK
    if _GUIDE_LOCK is None:
        _GUIDE_LOCK = _th.Lock()
    key = test_id or ""
    with _GUIDE_LOCK:
        hit = _GUIDE_CACHE.get(key)
        stamp = _state_stamp()
        if hit and hit[0] >= stamp and _time.time() - hit[1] < 30:
            return _copy.deepcopy(hit[2])
        started = _time.time()
        out = _guide_build(test_id)
        _GUIDE_CACHE[key] = (started, _time.time(), out)
        return _copy.deepcopy(out)


def _guide_build(test_id: str | None = None) -> dict:
    import funnels as F
    import state as S
    import tracking_check as TC
    tests_all = [t for t in S.get_campaigns() if isinstance(t, dict)]
    tests = [t for t in tests_all if t.get("evidence_domain") in (None, "reel")]
    try:
        import reel_observation as RO
        recs = RO.list_records()
        observed = {(r.get("context") or {}).get("ec_id") for r in recs}
        flags = {}
        for r in recs:
            tid_ = (r.get("context") or {}).get("test_id")
            if tid_ and r.get("flags") and (r.get("review") or {}).get("status") != "owner_dismissed":
                flags.setdefault(tid_, []).extend(r["flags"])
    except Exception:
        observed, flags = set(), {}
    lessons = {t.get("id") for t in tests if t.get("learned") or t.get("learning_notes")}
    learnings = {}
    try:
        tl = json.loads((ROOT / "state" / "test_learnings.json").read_text(encoding="utf-8"))
        learnings = tl if isinstance(tl, dict) else {}
        lessons |= {k for k, v in learnings.items() if v}  # {test_id: [notes]}
    except (OSError, ValueError):
        pass
    try:
        import cluster_intelligence as CI
        clusters = CI.dataset()
    except Exception:
        clusters = None
    _LIVE_DATA[:] = [clusters] if clusters is not None else []   # stagea2-1202: park proposals rank live
    gate1 = TC.check(tests=tests)
    discarded = {p.get("id") for p in F.profiles(include_archived=True) if p.get("discarded") or p.get("archived")}
    feeds = {}
    for f in (ROOT / "state" / "my_reels").glob("*.json"):
        try:
            feeds[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            feeds[f.stem] = {}
    verdicts = {}
    for t in tests + [c for c in tests_all if c.get("evidence_domain") in ("funnel", "formal_repair", "carousel")]:
        if t.get("archived") or not t.get("ofm_stage"):
            continue
        try:
            verdicts[t["id"]] = F.evaluate_campaign(t)
        except Exception as exc:
            verdicts[t["id"]] = {"gate_status": "ERROR", "next_action": None, "reason": str(exc)[:200]}
    try:   # carousels, Vincent Nov 8 "1 post decides": the flow judges a one-post Test (core/carousel_flow), the pinned scorer wants 9
        import carousel_flow as _CF
        verdicts = _CF.overlay_verdicts(verdicts, tests_all)
    except Exception:  # noqa: BLE001  the steps fall back to the scorer's words
        pass
    # A Test replaced by a newer version (repair, V2, new A) only keeps its lesson (audit 6)
    superseded = {t.get("supersedes_test_id") for t in tests if t.get("supersedes_test_id") and not t.get("archived")}
    usr_misses = {}
    for t in tests:
        v = verdicts.get(t.get("id")) or {}
        if t.get("ofm_stage") not in (None, "account_qualification") and v.get("first_failed_kpi") == "USR" \
                and v.get("gate_status") == "BELOW_TARGET":
            if t.get("id") in superseded or t.get("archived") or t.get("failed"):
                continue
            usr_misses.setdefault(t.get("profile_id"), []).append((t.get("id"), _cluster_id(t)))
    out = []
    for t in tests:
        if test_id and t.get("id") != test_id:
            continue
        if not test_id and (t.get("archived") or t.get("ofm_stage") in (None,)):
            continue
        verdict = verdicts.get(t["id"]) or {}
        if t.get("id") in superseded and not test_id:
            g = {"test_id": t["id"], "account": t.get("profile_id"), "stage": t.get("ofm_stage"), "cluster": _cluster_id(t),
                 "status": "superseded", "verdict": "SUPERSEDED", "steps": [] if t["id"] in lessons else
                 [_step("WRITE_LESSON", "Write the takeaway for this replaced Test", "Its newer version carries the work.",
                        owner="approve the lesson text", dot=["marketing_test_learning", "marketing_test_learning_note"], priority=6)]}
            if g["steps"]:
                out.append(g)
            continue
        g = guide_test(t, tests, verdict=verdict, gate1=gate1, lessons=lessons, observed_ecs=observed, feeds=feeds,
                       account_usr_misses=usr_misses, flags=flags, discarded=discarded, clusters=clusters)
        try:
            import cluster_choice as _CC
            g = _CC.humanize_group(g, t)
        except Exception:
            pass
        for st in g["steps"]:
            if st.get("code") in NEW_BATCH_CODES:
                st["proposal"] = {**(st.get("proposal") or {}), "brief_inputs": brief_inputs(t.get("strategy_cluster"), tests, learnings, clusters,
                                                                                            account=t.get("profile_id"))}
        if g["steps"] or test_id:
            out.append(g)
    out.sort(key=lambda g: min([s["priority"] for s in g["steps"]] or [9]))
    try:
        import production_health as PH
        _ph = PH.build()
        prod = production_steps(_ph)
        prod_notes = production_notes(_ph)   # verdicts5 3c/3d: notes only
        import funnel_period as FP
        for st in prod:
            if st.get("code") in NEW_BATCH_CODES:
                st["proposal"] = {**(st.get("proposal") or {}),
                                  "brief_inputs": brief_inputs(((st.get("proposal") or {}).get("draft") or {}).get("repair_test", {}).get("strategy_cluster"),
                                                               tests, learnings, clusters,
                                                               account=((st.get("proposal") or {}).get("draft") or {}).get("repair_test", {}).get("profile_id"))}
        _period = FP.build("30")
        prod += reconcile_steps(_period) + funnel_steps(_period, tests_all, verdicts)
        economics = scale_plan(_period, PH.build())
    except Exception as exc:
        prod = [_step("PRODUCTION_HEALTH_UNREADABLE", "Production Health could not be read", str(exc)[:160], priority=9)]
        prod_notes = []
        economics = {"status": "unreadable", "error": str(exc)[:160]}
    try:  # owner 2026-10-20: the portfolio engine (OKR target, ramp-up / steady, 1 stable week, 3 clusters per account)
        import portfolio_engine as PE
        engine = PE.build(tests, verdicts)
        old = [s for s in portfolio_steps(tests, target=engine["target"], feeds=feeds, verdicts=verdicts) if s.get("code") != "PREPARE_NEXT_ACCOUNT"]
        portfolio = engine["steps"] + old
        covered = {a["profile_id"] for a in engine["accounts"] if a["qualified"]}
        for g in out:
            g["steps"] = [x for x in g["steps"] if not (x.get("code") == "START_STAGE_A" and g.get("account") in covered)]
        out = [g for g in out if g["steps"] or test_id]
        engine_summary = {k: engine.get(k) for k in ("mode", "mode_label", "target", "target_source", "qualified", "qualifying_n",
                                                     "stage_a_running", "production_accounts", "full_stable", "qualifying", "rules",
                                                     "plan", "settings")}
        try:  # every key result of this month's OKR, with the Goals page's own progress numbers
            import goals as _G
            _gv = _G.cached_view() or _G.view()
            engine_summary["okr"] = {"month": (_gv.get("month") or {}).get("label"), "elapsed_pct": (_gv.get("month") or {}).get("elapsed_pct"),
                                     "objectives": [o.get("title") for o in _gv.get("objectives") or []],
                                     "key_results": [{k: kr.get(k) for k in ("metric", "label", "month_actual", "month_target", "week_actual",
                                                                              "week_target", "expected", "status")} for kr in _gv.get("key_results") or []]}
        except Exception as _exc:
            engine_summary["okr"] = {"error": str(_exc)[:160]}
        engine_summary["production_clusters"] = sum(int(a.get("production_clusters") or 0) for a in engine["accounts"])
        engine_summary["accounts"] = [{k: a.get(k) for k in ("profile_id", "handle", "state", "qualified", "production_clusters",
                                                             "production_cluster_ids", "stable", "stable_days", "stage_a_test",
                                                             "stage_a_cluster", "qualifying_test", "launch_missing")} for a in engine["accounts"]]
        engine_summary["mode_goals"] = mode_goals(engine, engine_summary.get("okr") or {}, economics)
        if not test_id:  # planned Qualification cards: the launch checklist gates the real card (core/auto_tests.py)
            try:
                import auto_tests as AT
                for pc in AT.planned():
                    pc = _v234_checklist(pc)
                    st = _step("FINISH_ACCOUNT_CHECKLIST", "finish the account checklist",
                               "Missing: " + "; ".join(pc.get("missing") or []) + ". The Stage A batch (6 distinct ECs, zero RV2) becomes real by itself once setup is done.",
                               owner="finish the launch checklist", priority=2)
                    st.update(action={"kind": "open_accounts", "label": "Open checklist", "profile_id": pc["profile_id"]}, lane="you",
                              missing=list(pc.get("missing") or []))
                    out.append({"test_id": "plan:" + str(pc["profile_id"]), "account": pc["profile_id"], "handle": pc["account"],
                                "stage": "stage_a", "cluster": pc.get("cluster_id"), "status": "planned",
                                "verdict": None, "planned": True, "checklist": {"missing": pc.get("missing") or [], **(pc.get("auto_info") or {})},
                                "choice": {"cluster_id": pc.get("cluster_id"), "label": pc.get("cluster_label"), "auto": True,
                                           "by": "auto (prefilled; review at Produce)", "usr": pc.get("usr")},
                                "steps": [st]})
            except Exception as _exc:
                engine_summary["planned_error"] = str(_exc)[:160]
    except Exception as exc:
        portfolio, engine_summary = portfolio_steps(tests, feeds=feeds, verdicts=verdicts), {"error": str(exc)[:200]}
    for _grp in out:
        for _st in _grp.get("steps") or []:
            _st.setdefault("lane", step_lane(_st))
            if not _st.get("owner_bot") and _st.get("lane") == "dot" and code_bot(_st.get("code")):
                _st["owner_bot"] = code_bot(_st.get("code"))   # v169 audit: grok-team-rules code table
            if _st.get("owner_bot"):   # v163: lane id 'dot' (= the bots) is kept for routing; the bot doing it is named
                _st.setdefault("assigned_bot", _st["owner_bot"])
    try:   # pivot-check 2026-10-25: 20K - NEW STEP 27 (skill testing-flow 6b)
        portfolio = list(portfolio) + parent_check_steps(tests, verdicts)   # Reel Tests only (carousels have their own review)
    except Exception:
        pass
    try:   # v224: readable test names on every Next steps group ("account · idea · date" + plain status)
        import reel_factory as _RF
        _nm = _RF.names()
        for _grp in out:
            _x = _nm.get(_grp.get("test_id")) or {}
            if _x:
                _grp["test_name"], _grp["test_status"] = _x.get("name"), _x.get("status")
    except Exception:
        pass
    portfolio = [{**_st, "lane": _st.get("lane") or step_lane(_st)} for _st in portfolio]
    for _st in portfolio:   # v169 audit
        if not _st.get("owner_bot") and _st.get("lane") == "dot" and code_bot(_st.get("code")):
            _st["owner_bot"] = _st["assigned_bot"] = code_bot(_st.get("code"))
    return {"tests": out, "portfolio": portfolio + archive_steps(tests, verdicts), "engine": engine_summary, "production": prod, "production_notes": prod_notes,
            "lanes": lane_steps(tests_all, verdicts, lessons), "loops": loop_steps(), "economics": economics, "settings": {"pvr_repair": "none (v221, Vincent 2026-10-28: no PVR repairs; PVR = read metric + Stage B gate 2.5%)",
                                       "geo_reach_threshold": _cfg("geo_reach_threshold", None)},
            "rules": "docs/testing-flow.md (skill testing-flow)"}


# v169 audit (Vincent 2026-10-25): bot-lane steps without an owner_bot go to the bot grok-team-rules names (was: chief).
CODE_BOT = {
    **dict.fromkeys(("FINISH_SAMPLE", "FINISH_CURRENT_SAMPLE", "QUALIFICATION_V2", "USR_REPAIR", "PRODUCTION_STAGE_B",
                     "B_PASS_KEEP_EPISODES", "C2_FORMAT_PASS", "NEW_PRODUCTION_VERSION", "DECLARE_VARIABLES",
                     "REJECT_PACKAGE", "SOURCE_FIDELITY_BREAK", "UNDECLARED_CHANGE", "INVALID_UNDECLARED_CHANGE",
                     "FINISH_CAROUSEL_SAMPLE", "RERUN_VALID_CAROUSEL_BATCH", "REJECT_CAROUSEL_PACKAGE"), "producer"),
    **dict.fromkeys(("FRESH_ECS", "PVR_MISS", "PROD_PVR_MISS", "CAROUSEL_PVR_MISS", "KEEP_STRONG_REPLACE_WEAK", "NEXT_CLUSTER", "PARK_AND_NEXT_CLUSTER", "START_STAGE_A", "CHOOSE_CLUSTER",
                     "START_NEXT_CLUSTER", "PROPOSE_ARCHIVE", "DIAGNOSE_ACCOUNT_OR_CLUSTER", "REPLACE_ACCOUNT_USR", "REPLACE_ACCOUNT",
                     "FORMAL_REPAIR", "RUN_FOCUSED_RETEST", "DO_NOT_RUN_FORMAL_REPAIR", "POSITIONING_REVIEW", "MOVE_OFF_DESIRE", "POSITION_SUSPECT", "PARENT_REVISION_REVIEW",
                     "LOOK_BRAND_CORE", "CAROUSEL_QUEUE_LANE", "CAROUSEL_ARCHIVE_WEAK_LANE",
                     "CAROUSEL_POSITIONING_REVIEW", "CAROUSEL_LOW_USR_REVIEW"), "strategist"),
    **dict.fromkeys(("POSTING_TIME", "POSTING_TIME_SPREAD", "AWAIT_POSTS", "STORY_DROP"), "publisher"),
    **dict.fromkeys(("ENTER_READINGS", "DECISION_DUE", "CONFIRM_REEL_MAPPING", "RECORD_USR_EVIDENCE", "LOOK_DESCRIBE", "WRITE_LESSON", "AUTO_VARIABLES_RUN",
                     "OFFER_VARIABLES_RUN", "RECONCILE_TRACKING", "CAROUSEL_READ_US", "CAROUSEL_READ_POST", "CAROUSEL_BASELINE",
                     "RESTORE_FROZEN_CAROUSEL_BASELINE", "RECORD_CAROUSEL_STAGE_B_CRITERIA", "ENTER_STORY_READINGS",
                     "LOOK_PROMOTE", "FIX_TRACKING"), "analyst"),   # v169b flowchart
}


def code_bot(code) -> str | None:
    c = str(code or "")
    if c in CODE_BOT:
        return CODE_BOT[c]
    if c.startswith("PROD_") or c.startswith("RUN_CAROUSEL_"):
        return "producer"
    if c.startswith("FUNNEL_") or c == "PROPOSE_FUNNEL_TEST":
        return "growth"
    return None


def mode_goals(engine: dict, okr: dict, economics: dict | None) -> dict:
    """Each mode's goals (owner 2026-10-20). Ramp-up builds the pool; Steady fills and keeps Production healthy; Scale grows
    NET toward the monthly target with more full, stable accounts."""
    def tile(label, actual, target=None, note="", pace=None, status=None):
        pct = round(100 * (actual or 0) / target) if isinstance(target, (int, float)) and target else None
        return {"label": label, "actual": actual, "target": target, "pct": min(100, pct) if pct is not None else None, "note": note,
                "pace": pace, "status": status}
    krs = {k.get("metric"): k for k in (okr.get("key_results") or [])}
    accts = engine.get("accounts") or []
    pool = [a for a in accts if a.get("qualified")]
    prod = [a for a in accts if a.get("production_clusters")]
    econ = economics or {}
    try:
        # COS 2026-10-25: same NET as marketing_autopilot (money.net_month: the larger of tracking-link NET and Stacked
        # earnings); the tracking links alone read $0 while Stacked had real sales.
        import money as _MO
        from datetime import datetime as _d, timezone as _tz
        net = _MO.net_month(_d.now(_tz.utc))[0]
        try:   # the connector cannot read the Stacked token: fall back to the hourly autoloop run's saved NET
            import json as _js
            _st = _js.loads((Path(_MO.__file__).resolve().parent.parent / "state" / "autoloop.json").read_text(encoding="utf-8"))
            _saved = (_st.get("money") or {}).get("net")
            if _saved is not None and (net is None or float(_saved) > float(net)):
                net = round(float(_saved), 2)
        except Exception:
            pass
    except Exception:
        net = None
    kr = lambda m, label: tile(label, (krs.get(m) or {}).get("month_actual"), (krs.get(m) or {}).get("month_target"),
                               f"this week {(krs.get(m) or {}).get('week_actual', 0)} / {round(float((krs.get(m) or {}).get('week_target') or 0), 1)}"
                               if krs.get(m) else "no key result this month", pace=okr.get("elapsed_pct"),
                               status=(krs.get(m) or {}).get("status"))
    # Each mode's TEMPLATE goals by key (owner 2026-10-20: "merge it into 1" + "set the KPIs for me"): every template goal
    # with a metric gets an automatic target from the operating rules and today's accounts; the owner can override it.
    import mode_goals as _MG
    target_n = engine.get("target") or 0
    qualified_n, qualifying_n = engine.get("qualified") or 0, engine.get("qualifying_n") or 0
    stage_a_n = engine.get("stage_a_running") or 0
    stage_a_n = len(stage_a_n) if isinstance(stage_a_n, list) else int(stage_a_n or 0)
    gap = max(0, target_n - qualified_n - qualifying_n)
    okr_month = lambda m: (krs.get(m) or {}).get("month_target")
    try:
        _a = _MG._safe_actuals()
        _views_m, _mfrac = ((_a.get("month") or {}).get("views") or 0), (_a.get("mfrac") or 0)
        views_week = round(_views_m / max(_mfrac * (_a.get("dim") or 30), 1) * 7 * 1.1) if _views_m else None
    except Exception:
        views_week = None
    n_prod = len(prod)
    req_prod = econ.get("required_production_accounts")
    views_month = (round(float((engine.get("settings") or {}).get("monthly_net") or 20000) / econ["net_per_1m"] * 1_000_000)
                   if econ.get("net_per_1m") else None)
    A = lambda mode, key, target, note: _MG.auto_tile(mode, key, target, note)
    defaults = {
        "ramp_up": {"pool": tile("Qualified (all-time)", engine.get("qualified"), engine.get("target"), "standing target - ends ramp-up"),
                    "qualifying": tile("Qualifying now", engine.get("qualifying_n"), max(0, target_n - qualified_n),
                                       f"{len((engine.get('plan') or {}).get('qualification') or [])} card(s) planned, readiest first"
                                       + (f" · backup: {', '.join((engine.get('plan') or {}).get('backup') or [])}" if (engine.get('plan') or {}).get('backup') else "")),
                    "qual_reels": A("ramp_up", "qual_reels", 6 * qualifying_n, f"6 per qualifying account ({qualifying_n})"),
                    "ecs_made": A("ramp_up", "ecs_made", 3 * (qualifying_n + stage_a_n),
                                  f"3 per running test ({qualifying_n + stage_a_n})"),
                    "tests_decided": A("ramp_up", "tests_decided", qualifying_n, "1 per qualifying account"),
                    "accounts_created": A("ramp_up", "accounts_created", okr_month("accounts_created") or gap + 2,
                                          "your OKR" if okr_month("accounts_created") else f"the gap ({gap}) + 2 spares"),
                    "clusters_tested": A("ramp_up", "clusters_tested", okr_month("clusters_tested") or 3 * qualified_n,
                                         "your OKR" if okr_month("clusters_tested") else f"3 per qualified account ({qualified_n})")},
        "steady": {"prod_clusters": tile("Production clusters live", sum(a.get("production_clusters") or 0 for a in pool), len(pool) * 3, "3 per qualified account"),
                   "stable": tile("Accounts stable 1 week", sum(1 for a in prod if a.get("stable")), len(prod), "of the accounts in Production"),
                   "normal_reels": A("steady", "normal_reels", 21 * n_prod, f"3 a day x 7 per Production account ({n_prod})"),
                   "trial_reels": A("steady", "trial_reels", round(10.5 * n_prod), f"1.5 a day x 7 per Production account ({n_prod})"),
                   "fresh_ecs": A("steady", "fresh_ecs", round(21 * n_prod / 2), "half the Normal Reels (2 RVs per EC)"),
                   "views": A("steady", "views", views_week, "this month's pace + 10%" if views_week else "needs views this month"),
                   "health": tile("Health windows within target", None, None, "9-Reel windows read at 72-96 h")},
        "scale": {"net": tile("NET this month", net, float((engine.get("settings") or {}).get("monthly_net") or 20000), "after platform fees"),
                  "net_per_1m": tile("NET per 1M views", econ.get("net_per_1m"), None, "needs a 30-day cohort" if econ.get("status") != "ready" else ""),
                  "prod_accounts": tile("Production accounts", len(prod), req_prod, "needed by the capacity calculation"),
                  "views_month": A("scale", "views_month", views_month,
                                   "NET target / NET per 1M views" if views_month else "set once NET per 1M is known"),
                  "reels_month": A("scale", "reels_month", 90 * (req_prod or n_prod) if (req_prod or n_prod) else None,
                                   f"3 a day x 30 per Production account ({req_prod or n_prod})"),
                  "funnel": tile("Funnel steps passing", None, 6, "bio link -> repeat buyers")}}
    out = {"active": engine.get("mode")}
    try:
        import mode_goals as MG
        for mode in ("ramp_up", "steady", "scale"):
            out[mode] = MG.compose(mode, defaults[mode])
        out["metrics"] = MG.metrics()
        out["custom"] = MG.get()
        out["template"] = MG.template()
        out["layout"] = {m: MG.layout(m) for m in ("ramp_up", "steady", "scale")}
    except Exception as exc:
        out["kpi_error"] = str(exc)[:160]
        CORE = {"ramp_up": 2, "steady": 2, "scale": 3}
        for mode, keep in CORE.items():
            out[mode] = list(defaults[mode].values())
            for t in out[mode][:keep]:
                t["core"] = True
    return out


def _v234_checklist(pc: dict) -> dict:
    """v234 (task_v234): a planned Qualification card's launch checklist with the items verified from data ticked
    (core/checklist_auto.py, read-only, live: a tick disappears with its data). The pinned gate is unchanged."""
    try:
        import checklist_auto as CA
        e = CA.effective_missing(pc.get("profile_id"), list(pc.get("missing") or []))
    except Exception:  # noqa: BLE001
        return pc
    out = dict(pc)
    out["missing"] = e["missing"]
    out["auto_info"] = {"auto": e.get("auto") or [], "human": e.get("human") or [], "done": e.get("done"), "total": e.get("total"),
                        "next_owner": e.get("next_owner"), "complete": not e["missing"]}
    return out


if __name__ == "__main__":
    res = guide(sys.argv[1] if len(sys.argv) > 1 else None)
    for s in res["portfolio"] + res["production"]:
        print(f"PORTFOLIO P{s['priority']} {s['code']}: {s['title']}")
    for g in res["tests"]:
        print(f"{g['test_id']} [{g['stage']}] {g['status']} verdict={g.get('verdict')} cluster={g.get('cluster')}")
        for s in g["steps"]:
            print(f"   P{s['priority']} {s['code']}: {s['title']}" + (f"  (owner: {s['needs_owner']})" if s["needs_owner"] else ""))
