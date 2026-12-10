"""Policy adapter: the machine's REAL decision functions where they are pure, faithful re-statements where they need live state.

REAL (imported from core/, called as they are):
  autoloop.kpi_guide            R-KPI-GUIDE verdict on one try (pass / fail / hold, near / clear miss)
  autoloop.kpi_guide_cfg        its numbers, parsed from the rule's own words
  autoloop.us_gate_lines        R-US-GATE lines (30 / 40) parsed from the rule's own words
  autoloop.thresholds           R-FIT-LADDER profile line / sample / lever order and R-PROD window / line, parsed from the live rule table
  persona_reads.us_gate         R-US-GATE on a batch
  persona_reads.diag_grid       the look diagnosis grid (US-held Reels read 72 h+, 9 per cell, PVR per cell)
  persona_reads.diagnose        wait / cluster / look / drop (face and body) / fits
R-US-GATE and R-KPI-GUIDE are filed but bind only at 2026-11-29 23:00Z; this adapter serves their pending text (the last filed version,
read-only from state/rules_of_record.json) to the real parsers by replacing autoloop._table_rule IN THIS PROCESS ONLY. Nothing is written.

RE-STATED (the code needs live state; the rule text is followed):
  Stage A attention verdict (R-STAGEA / R-STAGEA-ATTENTION / R-STAGEA-SWAP), cluster pick order (R-NEXT-CLUSTER "code's top-ranked"),
  persona_pick (R-PERSONA-ONE: one thing per try, near miss -> closest better look, clear miss -> furthest, max 3 tries),
  profile_pick + grid try (R-PROFILE-ONE / R-GRID-TRY: one part per try in the ladder order, the grid as a 6-carousel set held still),
  R-REPLACE-PROPOSAL (replacing an account is a card to Vincent), R-ACCOUNT-DEMAND (make = need / pass rate), R-CAPACITY scale card,
  the owner's answers (a stated policy: approve after N days).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))
os.environ.setdefault("PERSONA_READS_FILE", "/nonexistent/persona_reads.json")   # never touch the live store (only read on demand anyway)

import autoloop as AL          # noqa: E402
import persona_reads as PR     # noqa: E402

_TABLE = json.loads((ROOT / "state" / "rules_of_record.json").read_text(encoding="utf-8"))
_LIVE = {r["id"]: r for r in _TABLE.get("rules") or [] if isinstance(r, dict)}
_PENDING = {}
for _p in _TABLE.get("pending") or []:
    _PENDING[_p["rule"]] = {"id": _p["rule"], "text": _p.get("text") or (_LIVE.get(_p["rule"]) or {}).get("text"), "value": _p.get("value")}


def _table_rule_sim(rule_id):
    """Live rule first (exactly as autoloop reads it); else its pending text (the version that binds tonight)."""
    return _PENDING.get(rule_id) or _LIVE.get(rule_id)


AL._table_rule = _table_rule_sim

US_LINES = AL.us_gate_lines()              # REAL parse -> {"low": 30, "excellent": 40}
KPI_CFG = AL.kpi_guide_cfg()               # REAL parse -> {clear_miss_share .5, min_views 3000, hold_visits 300}
PROFILE_TH = AL.thresholds("profile")      # REAL parse of R-FIT-LADDER -> line .30, need 200, order
PROD_TH = AL.thresholds("production")      # REAL parse of R-PROD -> window 9, line .025
PV_LINE = PR.PV_LINE                       # 0.025, R-FIT-LADDER gate 2
CELL_NEED = PR.CELL_NEED                   # 9
US_LINE = PR.USR_LINE                      # 30.0
MAX_PERSONA_TRIES = 3                      # R-PERSONA-ONE "Maximum 3 persona tries" (core/iterate_view.MAX_PERSONA_TRIES)
N_DROP = 3                                 # persona_reads.DROP_DEFAULT / R-MODEL-AFTER persona_versions_before_drop 3
STAGEA_REELS = 6                           # R-STAGEA
STAGEA_READ_DAYS = 2                       # read 48 h after the last Reel
PROFILE_ORDER = list((PROFILE_TH or {}).get("order") or ["profile grid", "highlights", "bio CTA", "avatar", "Stories", "pinned Reels"])
PROFILE_LINE = float((PROFILE_TH or {}).get("line") or 0.30)
PROFILE_NEED = int((PROFILE_TH or {}).get("need") or 200)

RULES_TABLE = [
    ("R-US-GATE", "REAL", "persona_reads.us_gate + autoloop.us_gate_lines (pending text, parsed by the real code)"),
    ("R-KPI-GUIDE", "REAL", "autoloop.kpi_guide + autoloop.kpi_guide_cfg (pending text, last version: 3,000 views / half / 300 visits)"),
    ("R-FIT-LADDER gate 2 (POS fit)", "REAL", "persona_reads.diag_grid + persona_reads.diagnose (9 US-held Reels read 72 h+ per cell, 2 clusters, 2.5%)"),
    ("R-FIT-LADDER gate 3 (profile fit)", "REAL parse / RE-STATED verdict", "autoloop.thresholds('profile'): 30% on 200+ visits, lever order; verdict re-stated"),
    ("R-PROD", "REAL parse", "autoloop.thresholds('production'): 9-Reel windows, 2.5%"),
    ("R-STAGEA / R-STAGEA-ATTENTION / R-STAGEA-SWAP", "RE-STATED", "6 Reels, read 48 h after the last, median views >= account baseline and US 30%+ (real us_gate); fail = swap cluster"),
    ("R-NEXT-CLUSTER", "RE-STATED", "next Stage A on the code's top-ranked pick (market median x, trend, crowding); 2 confirmed clusters for POS"),
    ("R-PERSONA-ONE", "RE-STATED", "iterate_view.persona_pick needs live state: one look per try, near miss -> closest better, clear miss -> furthest, max 3"),
    ("R-PROFILE-ONE / R-GRID-TRY", "RE-STATED", "iterate_view.profile_pick / grid try need live state: one part per try in the ladder order; grid = 6-carousel set held still"),
    ("R-SUBS-LEVERS", "NOT USED (main mode)", "sales are fixed at the targets on record, so the Stacked page levers cannot change anything"),
    ("R-PACE / R-POST-CAP", "RE-STATED", "4 Reels / account / day (table); the code's 6 is the drift"),
    ("R-REPLACE-PROPOSAL", "RE-STATED", "replace = a card to Vincent; answered after the owner delay"),
    ("R-ACCOUNT-DEMAND / R-CAPACITY", "RE-STATED", "make = need / pass rate; accounts follow the goal path; one scale-lever card when the path needs more"),
    ("R-QUAL", "RE-STATED", "new account qualifies with the MEASURED pass rate (2 of 13)"),
]


def us_gate(us_pct):
    return PR.us_gate(us_pct, US_LINES)


def kpi_cfg(**over):
    c = dict(KPI_CFG or AL.KPI_GUIDE_DEFAULTS)
    c.update({k: v for k, v in over.items() if v is not None})
    return c


def kpi(raw, rate, line, visits, subs_in, at_target, views, cfg):
    return AL.kpi_guide(raw, rate, line, visits, {"subs_in": subs_in, "at_target": at_target}, cfg, views=views)


def diag(reels, versions, n_drop=N_DROP):
    grid = PR.diag_grid(reels)
    return grid, PR.diagnose(grid, versions, None, n_drop)


# ------------------------------------------------------------------ ap1129 TR: the draft rule words (not filed), served in-process only
# Cfg(rules=...) picks which words the REAL parsers and verdict code read:
#   "filed"           today's / tonight's text (default; exactly the MKT runs)
#   "filed_faithful"  as filed, but the profile step no longer passes by money before its 200-visit sample (the real
#                     autoloop.profile_read gives no verdict under its sample, so kpi_guide holds; the MKT re-statement passed it)
#   "tr12"            filed_faithful + the draft R-KPI-GUIDE (change 1 subs as a rate, change 2 money floor)
#   "tr12_visits"     as tr12, but the Look step's subs rate is taken on her profile visits (the literal reading of the brief)
#   "tr123"           tr12 + the draft R-PERSONA-ONE (change 3: 3 tries after her first look)
DRAFTS = {}
try:
    _d = json.loads((Path(os.environ.get("TR_DRAFTS") or "/root/ap1129/TR/drafts.json")).read_text(encoding="utf-8"))
    DRAFTS = {k: {"id": k, "text": v["text"]} for k, v in _d.items()}
except (OSError, ValueError):
    DRAFTS = {}


def _with_drafts(fn, ids):
    old = AL._table_rule
    AL._table_rule = lambda rid: (DRAFTS.get(rid) if rid in ids else None) or _table_rule_sim(rid)
    try:
        return fn()
    finally:
        AL._table_rule = old


KPI_CFG_TR = _with_drafts(AL.kpi_guide_cfg, {"R-KPI-GUIDE"}) if "R-KPI-GUIDE" in DRAFTS else None


def kpi_cfg_tr(**over):
    c = dict(KPI_CFG_TR or {})
    c.update({k: v for k, v in over.items() if v is not None})
    return c


def kpi_tr(raw, rate, line, visits, subs, at_target, views, cfg, reach=None, step=None):
    """The REAL kpi_guide with the try's subs count, reach and step (change 1 and 2 read them only while their words are in cfg)."""
    return AL.kpi_guide(raw, rate, line, visits, {"subs_in": subs > 0, "subs": subs, "at_target": at_target}, cfg, views=views,
                        reach=reach, step=step)


def diag_tr(reels, versions, n_drop=N_DROP, persona_draft=False):
    old = PR.RULE_HOOK
    PR.RULE_HOOK = (lambda rid: DRAFTS.get(rid) if rid == "R-PERSONA-ONE" else _table_rule_sim(rid)) if persona_draft else _table_rule_sim
    try:
        return diag(reels, versions, n_drop)
    finally:
        PR.RULE_HOOK = old


def stage_a_verdict(views, baseline, us_pct):
    """RE-STATED R-STAGEA-ATTENTION: attention only. US gate first (REAL us_gate): not judged = None."""
    g = us_gate(us_pct)
    if not g["judged"]:
        return None, g["status"]
    med = sorted(views)[len(views) // 2]
    return ("pass" if med >= baseline else "fail"), g["status"]


# ------------------------------------------------------------------ ap1129 STG: R-STAGEA-LIFT (draft, not filed), switchable
# stage_a_lift_verdict(views, baseline, us, bar=None): bar None = exactly stage_a_verdict (today). With a bar (= factor x her best running
# cluster's current lift, worked out by the caller) a pass also needs lift = median / baseline >= bar; it never turns a fail into a pass.
# LIFT_FACTOR: the factor read by the REAL parser (core/stagea_lift.factor_of) from the draft words in /root/ap1129/STG/drafts.json.
def _lift_factor():
    try:
        import stagea_lift as _SL
        d = json.loads(Path(os.environ.get("STG_DRAFTS") or "/root/ap1129/STG/drafts.json").read_text(encoding="utf-8"))
        return _SL.factor_of(d["R-STAGEA-LIFT"]["text"]) or 0.5
    except Exception:  # noqa: BLE001
        return 0.5


LIFT_FACTOR = _lift_factor()


def stage_a_lift_verdict(views, baseline, us_pct, bar=None):
    verdict, st = stage_a_verdict(views, baseline, us_pct)
    if verdict != "pass" or bar is None:
        return verdict, st
    med = sorted(views)[len(views) // 2]
    return ("pass" if med / baseline >= bar else "fail"), st


def next_look(order, tried, miss):
    """RE-STATED R-PERSONA-ONE: looks ranked from winning creators (order = best first); near miss -> the closest better look still
    untried (the next in rank), clear miss -> the furthest one (the last untried)."""
    left = [i for i in order if i not in tried]
    if not left:
        return None
    return left[-1] if miss == "clear" else left[0]
