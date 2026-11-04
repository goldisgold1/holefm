"""Deterministic Iterative OFM decision engine.

This module owns test-stage decisions.  It does not write prompts or select a video
provider.  Given a declared test, validation facts, sample facts and raw/derived
measurements, it returns four separate dimensions:

* stage -- what experiment is being run;
* gate_status -- whether the evidence is ready and whether it passed;
* evidence_result -- what the completed evidence actually proves;
* next_action -- the only action currently permitted by the operating method.

The rule constants below are transcribed from ``20K - NEw`` and ``Iterative OFM
to 20k (Action)``.  Callers may display the result or use it to gate queue
construction, but paid generation remains behind the existing immutable-plan
approval flow in :mod:`core.genqueue`.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "iterative-ofm.v1"
QUALIFICATION_RULES = "qualification-day5-v2-nine.v1"


def _geo_threshold():
    """Owner 2026-10-19: Instagram shows audience geography from this reach (local.config next_test.geo_reach_threshold)."""
    try:
        import config_loader as _C
        v = _C.get("next_test.geo_reach_threshold", None)
        return float(v) if v is not None else None
    except Exception:
        return None


def qualification_rules(payload):
    window = payload.get("qualification_window") or {}
    marker = payload.get("qualification_rules_version")
    # Read explicit old clocks under their original policy; never rewrite records.
    if marker == "legacy-day7-v2-three" or (not marker and window.get("day1") and
            _day(window.get("deadline")) == _day(window["day1"]) + timedelta(days=6)):
        return {"days": 7, "v2_reels": 3, "version": "legacy-day7-v2-three"}
    return {"days": 5, "v2_reels": 9, "version": QUALIFICATION_RULES}


STAGES = (
    "account_qualification",
    "stage_a",
    "stage_b",
    "c1",
    "c2",
    "production",
    "usr_repair",
    "pvr_repair",
)

STAGE_ALIASES = {
    "qualification": "account_qualification",
    "account qualification": "account_qualification",
    "a": "stage_a",
    "stage a": "stage_a",
    "b": "stage_b",
    "stage b": "stage_b",
    "usr": "usr_repair",
    "pvr": "pvr_repair",
    # Backward compatibility for old saved records. Confirmation is no longer
    # a live stage; old declarations enter Stage B with clean scoring rules.
    "confirmation": "stage_b",
    "production confirmation": "stage_b",
}

RULES: dict[str, dict[str, Any]] = {
    # v180 (Vincent 2026-10-26 12:23 ICT: 'reach in qualification doesn't matter as long as it's not under 100 views'): no combined-reach floor in Qualification;
    # each Reel needs >= 100 views to count (reel_schedule.QUALIFICATION_POLICY min_views; under 100 = LOW_VIEWS).
    "account_qualification": {"reels": 9, "min_views_per_reel": 100, "usr": 40.0},
    # v180 (Vincent 2026-10-26 12:19 ICT: 'nah profile visits doesnt matter until Stage b'): PVR is not a Stage A KPI. Stage A = Attention ->
    # USR (qualified EC = strong + USR >= 30%) + its own 3,000 combined-reach floor. PVR (2.5%) gates from Stage B.
    # v183 (Vincent 2026-10-26 18:03 ICT: 'if a good cluster 1 EC get atleast 30%+ thats a good US packages and good ECS and Cluster, so we could upgrade that'):
    # Stage A passes with 1 qualified EC (strong + its own USR >= 30%); attention, batch USR and the 3,000 reach floor unchanged.
    "stage_a": {"reels": 9, "combined_reach": 3000, "qualified_ecs": 1,
                "usr": 30.0},
    "stage_b": {"reels": 9, "qualified_ecs": 2, "usr": 30.0, "pvr": 2.5},
    "c1": {"matched_pairs": 3, "primary_uplift": 20.0},
    "c2": {"reels": 9, "qualified_ecs": 2, "usr": 30.0, "pvr": 2.5},
    "usr_repair": {"reels": 9, "combined_reach": 3000, "qualified_ecs": 1, "usr": 30.0},   # v180: PVR evidence only; v183: 1 qualified EC (Stage A family)
    "pvr_repair": {"reels": 9, "combined_reach": 3000, "usr": 30.0, "pvr": 2.5},
    "production": {},
}

ATTENTION_RULES = {
    "baseline_multiplier": 1.5,
    "three_second_watch_pct": 60.0,
    "skip_pct_max": 40.0,
    # Owner 2026-10-25 (signed by Vincent in chat, Autopilot question #9): reached/views passes at or below the account's
    # own frozen baseline reached/views (baseline reach median / baseline views median); replaces the fixed <= 60%.
    "reached_per_view_basis": "frozen_baseline",
    "variants_per_ec": 3,
    "passing_variants_per_strong_ec": 2,
    "strong_ecs": 1,   # v195 (Vincent 2026-10-26 20:13 ICT): attention gate at 1 strong EC; live setting state/test_design.json
    "baseline_reels": 9,
}
def _watch_from_skip(watch, skip):
    """Owner 2026-10-19: skip <= 40% is the retention check; Instagram's skip rate is the share that left before
    3 seconds, so an untyped 3-second watch is 100 - skip. A typed value always wins."""
    if watch is not None:
        return watch, "typed"
    if skip is not None and 0 <= skip <= 100:
        return round(100.0 - skip, 2), "derived_from_skip"
    return None, None


ATTENTION_STAGES = {"stage_a", "stage_b", "c2", "usr_repair", "pvr_repair"}

# Configurable test design (core/test_design.py). A test created after 2026-10-18 carries its own snapshot
# ``test_design`` {ecs, rvs_per_ec, passing_rvs_per_strong_ec}; tests without one keep the rules above.
DESIGN_STAGES = {"account_qualification", "stage_a", "stage_b", "c2", "usr_repair", "pvr_repair"}
DESIGN_QUALIFICATION_USR = 30.0          # owner: 30% reach-weighted USR (+ account health/tracking checks)


def test_design(payload: dict) -> dict | None:
    """The test's own design snapshot, or None for tests created before designs were configurable."""
    design = (payload or {}).get("test_design")
    if not isinstance(design, dict):
        return None
    try:
        ecs, rvs = int(design["ecs"]), int(design["rvs_per_ec"])
    except (KeyError, TypeError, ValueError):
        return None
    if ecs < 1 or rvs < 1:
        return None
    passing = design.get("passing_rvs_per_strong_ec")
    try:
        passing = int(passing) if passing not in (None, "") else None
    except (TypeError, ValueError):
        passing = None
    if passing is not None and not 1 <= passing <= rvs:
        passing = None
    return {**design, "ecs": ecs, "rvs_per_ec": rvs, "reels": ecs * rvs, "passing_rvs_per_strong_ec": passing}


def stage_rules(stage: str, design: dict | None = None) -> dict:
    rules = dict(RULES.get(stage, {}))
    if design and stage in DESIGN_STAGES:
        rules["reels"] = design["reels"]
        rules["ecs"] = design["ecs"]
        rules["rvs_per_ec"] = design["rvs_per_ec"]
        if stage == "account_qualification":
            rules["usr"] = DESIGN_QUALIFICATION_USR
        else:
            rules["passing_rvs_per_strong_ec"] = design.get("passing_rvs_per_strong_ec")
    return rules

PARENT_FIELDS = {"icp", "position", "brand_core", "face", "relationship_role"}

MUST_STAY_FIXED = {
    "account_qualification": ["ICP", "Position", "Brand Core", "account deadline", "posting conditions"],
    "stage_a": ["ICP", "Position", "Brand Core", "account role", "declared matrix", "equal-age read"],
    "stage_b": ["ICP", "Position", "Brand Core", "Strategy Cluster", "Format"],
    "c1": ["Situation", "Trigger", "Central Action", "Viewer Question", "Payoff", "Format"],
    "c2": ["matched Execution Concept stories", "ICP", "Position", "Brand Core", "Strategy Cluster"],
    "usr_repair": ["ICP", "Position", "Brand Core", "Strategy Cluster", "Format", "Attention result",
                   "source ECs (story, dialogue meaning, timing)", "Language / voice", "Music / audio", "CTA"],
    "pvr_repair": ["ICP", "Position", "Brand Core", "Strategy Cluster", "Format", "Attention", "US signal"],
    "production": ["Stage A-passing Cluster × Format", "winning Reel DNA", "locked parent recipe"],
}


def normalize_stage(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_")
    raw = STAGE_ALIASES.get(raw, raw.replace(" ", "_"))
    if raw not in STAGES:
        raise ValueError(f"unknown Iterative OFM stage: {value!r}")
    return raw


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _integer(value: Any) -> int | None:
    n = _num(value)
    return int(n) if n is not None else None


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True", "yes", "pass", "clean", "valid"):
        return True
    if value in (0, "0", "false", "False", "no", "fail", "restricted", "invalid"):
        return False
    return None


def _get(d: dict, *keys: str) -> Any:
    for key in keys:
        if key in d and d[key] not in (None, ""):
            return d[key]
    return None


def _result(stage: str, gate_status: str, evidence_result: str | None,
            next_action: str, reason: str, *, first_failed_kpi: str | None = None,
            missing: list[str] | None = None, measurements: dict | None = None,
            required: dict | None = None, permitted_actions: list[str] | None = None,
            prohibited_actions: list[str] | None = None, protected: bool = False,
            repair_budget: dict | None = None, must_stay_fixed: list[str] | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "stage": stage,
        "gate_status": gate_status,
        "evidence_result": evidence_result,
        "next_action": next_action,
        "first_failed_kpi": first_failed_kpi,
        "reason": reason,
        "missing": missing or [],
        "measurements": measurements or {},
        "required": required or dict(RULES.get(stage, {})),
        "permitted_actions": permitted_actions or [next_action],
        "prohibited_actions": prohibited_actions or [],
        "protected_production": bool(protected),
        "repair_budget": repair_budget or {},
        "must_stay_fixed": must_stay_fixed or list(MUST_STAY_FIXED.get(stage, [])),
    }


def _sample_check(stage: str, sample: dict, metrics: dict, design: dict | None = None) -> tuple[list[str], dict]:
    rules = stage_rules(stage, design)
    if stage == "account_qualification" and str(sample.get("qualification_phase") or "v1").lower() == "v2":
        rules["reels"] = int(sample.get("qualification_v2_reels") or 9)
    c1_pairs = metrics.get("c1_pairs") or metrics.get("matched_pairs") or []
    measured = {
        "reels": _integer(_get(sample, "reels", "reel_count") or _get(metrics, "reels", "reel_count")),
        "combined_reach": _num(_get(sample, "combined_reach") or _get(metrics, "combined_reach", "reach")),
        "matched_pairs": (_integer(_get(sample, "matched_pairs")) or
                          (len(c1_pairs) if isinstance(c1_pairs, list) and c1_pairs else
                           _integer(_get(metrics, "matched_pair_count")))),
        "equal_age_complete": _bool(_get(sample, "equal_age_complete", "equal_age")),
        "sample_complete": _bool(_get(sample, "complete", "sample_complete")),
    }
    missing: list[str] = []
    if "reels" in rules and (measured["reels"] is None or measured["reels"] < rules["reels"]):
        missing.append(f"reels {measured['reels'] or 0}/{rules['reels']}")
    if "combined_reach" in rules and (measured["combined_reach"] is None or
                                       measured["combined_reach"] < rules["combined_reach"]):
        missing.append(f"combined reach {measured['combined_reach'] or 0:g}/{rules['combined_reach']}")
    if "matched_pairs" in rules and (measured["matched_pairs"] is None or
                                      measured["matched_pairs"] < rules["matched_pairs"]):
        missing.append(f"matched pairs {measured['matched_pairs'] or 0}/{rules['matched_pairs']}")
    if measured["equal_age_complete"] is not True:
        missing.append("equal-age read")
    if measured["sample_complete"] is not True:
        missing.append("declared sample")
    return missing, measured


def _pct(numerator: float | None, denominator: float | None) -> float | None:
    return round(numerator / denominator * 100, 4) if (
        numerator is not None and denominator is not None and denominator > 0) else None


BASELINE_RPV_MISSING = "baseline missing: frozen baseline reach median / views median (reached/views rule)"


def _baseline_reached_per_view(frozen, baseline_reach: float | None, baseline_views: float | None) -> float | None:
    """Owner 2026-10-25 (signed by Vincent): the RV's reached/views limit is the account's own frozen baseline
    reached/views = baseline reach median / baseline views median. None when the baseline is not frozen or either
    median is missing; the RV is then not scored (BASELINE_RPV_MISSING), never passed or failed silently."""
    if frozen is not True:
        return None
    return _pct(baseline_reach, baseline_views)


def _attention(metrics: dict, design: dict | None = None, pvr_gate: bool = True) -> dict:
    """Derive RV, strong-EC and qualified-EC results from raw evidence.

    ``attention_pass``, ``strong_ecs`` and ``qualified_ecs`` are accepted only as consistency checks;
    they never create a PASS. The controlling source requires a frozen preceding-nine baseline and
    three RV rows per EC.
    """
    baseline = metrics.get("attention_baseline") or metrics.get("baseline") or {}
    variants = metrics.get("reel_variants") or metrics.get("rv_metrics") or []
    missing: list[str] = []
    errors: list[str] = []
    if not isinstance(baseline, dict):
        baseline = {}
    if not isinstance(variants, list) or not variants:
        return {"status": "UNSCORED", "attention_pass": None, "strong_ecs": None,
                "qualified_ecs": None, "missing": ["raw Reel-variant attention rows"],
                "errors": [], "baseline": {}, "variants": [], "execution_concepts": []}

    frozen = _bool(_get(baseline, "frozen", "is_frozen"))
    baseline_reels = _integer(_get(baseline, "reels", "reel_count", "sample_size"))
    baseline_views = _num(_get(baseline, "views_median", "median_views"))
    baseline_reach = _num(_get(baseline, "reach_median", "median_reach"))
    # Owner 2026-10-19: the attention KPI is Views >= 1.5x the frozen baseline unless a test declares Reach.
    primary = str(baseline.get("primary_kpi") or metrics.get("attention_primary_kpi") or "views").lower()
    if metrics.get("require_declared_primary") and primary not in {"views", "reach"}:
        missing.append("predeclared primary Attention KPI (views or reach)")
    if frozen is None:
        missing.append("frozen baseline record")
    elif frozen is False:
        errors.append("attention baseline was not frozen before launch")
    pending: list[str] = []
    # Owner 2026-10-19: a designed test's baseline is its Qualification Reels (e.g. 6); historical tests keep nine.
    want_baseline = int((design or {}).get("baseline_reels") or (design or {}).get("reels") or 6) if design \
        else ATTENTION_RULES["baseline_reels"]
    if baseline_reels is None:
        missing.append("baseline sample size")
    elif baseline_reels < (min(want_baseline, 6) if design else want_baseline):
        # Owner 2026-10-19: the Stage A baseline is the account's own Qualification Reels; a Qualification read of 6+
        # Reels (e.g. 8) is a valid baseline even when an older design snapshot says 9.
        errors.append(f"attention baseline has {baseline_reels}/{min(want_baseline, 6) if design else want_baseline} Reels")
    if baseline_views is None and baseline_reach is None:
        missing.append("baseline median views or reach")
    baseline_rpv = _baseline_reached_per_view(frozen, baseline_reach, baseline_views)

    rows: list[dict] = []
    by_ec: dict[str, list[dict]] = {}
    for index, raw in enumerate(variants, 1):
        if not isinstance(raw, dict):
            errors.append(f"RV row {index} is not an object")
            continue
        rv_id = str(_get(raw, "id", "reel_variant_id", "rv_id") or f"RV-{index}").strip()
        ec_id = str(_get(raw, "execution_concept_id", "ec_id") or "").strip()
        views = _num(_get(raw, "views"))
        reach = _num(_get(raw, "reach", "accounts_reached"))
        watch = _num(_get(raw, "three_second_watch_pct", "watch_3s_pct", "three_sec_watch_pct"))
        skip = _num(_get(raw, "skip_pct", "skip_rate_pct", "skip_rate"))
        watch, watch_basis = _watch_from_skip(watch, skip)
        valid = _bool(_get(raw, "valid", "data_valid", "attention_valid"))
        distribution = _pct(reach, views)
        row_missing = []
        if not ec_id:
            row_missing.append("execution_concept_id")
        if views is None or views <= 0:
            row_missing.append("views")
        if reach is None or reach < 0:
            row_missing.append("accounts_reached")
        if skip is None:
            row_missing.append("skip percentage")
        if valid is None:
            row_missing.append("valid-data result")
        if baseline_rpv is None:
            row_missing.append(BASELINE_RPV_MISSING)
        performance = None
        if ((views is not None and baseline_views is not None) or
                (reach is not None and baseline_reach is not None)):
            performance = bool(
                (views is not None and baseline_views is not None and
                 views >= ATTENTION_RULES["baseline_multiplier"] * baseline_views) or
                (reach is not None and baseline_reach is not None and
                 reach >= ATTENTION_RULES["baseline_multiplier"] * baseline_reach))
        else:
            row_missing.append("comparable baseline/current views or reach")
        if primary in {"views", "reach"}:
            current_primary = views if primary == "views" else reach
            baseline_primary = baseline_views if primary == "views" else baseline_reach
            performance = (current_primary >= ATTENTION_RULES["baseline_multiplier"] * baseline_primary
                           if current_primary is not None and baseline_primary is not None else None)
            if performance is None:
                row_missing.append("declared primary KPI baseline/current value")
        supplied_distribution = _num(_get(raw, "reached_per_view_pct", "distribution_pct"))
        if (supplied_distribution is not None and distribution is not None and
                abs(supplied_distribution - distribution) > 0.011):
            errors.append(
                f"{rv_id} distribution {supplied_distribution:g}% != raw {distribution:g}%")
        if valid is False:
            errors.append(f"{rv_id} has invalid attention data")
        passed = None if row_missing else bool(
            performance and  # 3-second watch is recorded for diagnosis, not a gate (guide; owner 2026-10-25)
            skip <= ATTENTION_RULES["skip_pct_max"] and
            distribution is not None and
            distribution <= baseline_rpv and valid)
        result = {
            "id": rv_id, "execution_concept_id": ec_id, "views": views,
            "accounts_reached": reach, "baseline_views_median": baseline_views,
            "baseline_reach_median": baseline_reach, "performance_pass": performance,
            "three_second_watch_pct": watch, "three_second_watch_basis": watch_basis, "skip_pct": skip,
            "reached_per_view_pct": distribution, "baseline_reached_per_view_pct": baseline_rpv,
            "reached_per_view_pass": (distribution <= baseline_rpv
                                      if distribution is not None and baseline_rpv is not None else None),
            "valid": valid,
            "attention_pass": passed, "missing": row_missing,
            "usr_numerator": _num(_get(raw, "usr_numerator", "organic_us_reach")),
            "usr_denominator": _num(_get(raw, "usr_denominator", "total_reach", "reach", "accounts_reached")),
            "pvr_numerator": _num(_get(raw, "pvr_numerator", "profile_visits")),
            "pvr_denominator": _num(_get(raw, "pvr_denominator", "reach", "accounts_reached")),
        }
        rows.append(result)
        if ec_id:
            by_ec.setdefault(ec_id, []).append(result)
        missing.extend(f"{rv_id}: {field}" for field in row_missing)

    want_ecs = design["ecs"] if design else 3
    want_rvs = design["rvs_per_ec"] if design else ATTENTION_RULES["variants_per_ec"]
    want_pass = (design.get("passing_rvs_per_strong_ec") if design
                 else ATTENTION_RULES["passing_variants_per_strong_ec"])
    if len(rows) != want_ecs * want_rvs:
        errors.append(f"attention matrix has {len(rows)}/{want_ecs * want_rvs} Reel variants")
    if len(by_ec) != want_ecs:
        errors.append(f"attention matrix has {len(by_ec)}/{want_ecs} Execution Concepts")
    for ec_id, ec_rows in by_ec.items():
        if len(ec_rows) != want_rvs:
            errors.append(f"{ec_id} has {len(ec_rows)}/{want_rvs} Reel variants")

    ec_results = []
    all_ec_counts_complete = bool(by_ec)
    for ec_id, ec_rows in sorted(by_ec.items()):
        passing = sum(row.get("attention_pass") is True for row in ec_rows)
        complete_attention = len(ec_rows) == want_rvs and all(
            row.get("attention_pass") is not None for row in ec_rows)
        # The within-EC rule comes from the test's design; while the owner has not set it, strength is unknown.
        strong = (passing >= want_pass if complete_attention and want_pass else None)
        geo = _geo_threshold()
        us_rows = [row for row in ec_rows if not (row["usr_numerator"] is None and geo is not None and
                                                  row.get("accounts_reached") is not None and row["accounts_reached"] < geo)]
        usr_num = sum(row["usr_numerator"] for row in us_rows
                      if row["usr_numerator"] is not None)
        usr_den = sum(row["usr_denominator"] for row in us_rows
                      if row["usr_numerator"] is not None and row["usr_denominator"] is not None)
        pvr_num = sum(row["pvr_numerator"] for row in ec_rows
                      if row["pvr_numerator"] is not None)
        pvr_den = sum(row["pvr_denominator"] for row in ec_rows
                      if row["pvr_denominator"] is not None)
        counts_complete = bool(us_rows) and all(
            row[key] is not None for row in us_rows for key in ("usr_numerator", "usr_denominator")) and all(
            row[key] is not None for row in ec_rows for key in ("pvr_numerator", "pvr_denominator"))
        all_ec_counts_complete = all_ec_counts_complete and counts_complete
        # v179b (2026-10-26): an EC's USR comes from its own US counts, its PVR from its own profile-visit counts, so a
        # missing profile-visit row no longer hides a USR miss. Qualified = strong + USR >= 30% + PVR >= 2.5% (unchanged);
        # it is False as soon as one of them is known to fail, True only when all are measured and pass, else unknown.
        us_complete = bool(us_rows) and all(row[key] is not None for row in us_rows
                                            for key in ("usr_numerator", "usr_denominator"))
        us_unmeasurable = not us_rows and bool(ec_rows)   # every row under the geography threshold: USR not shown
        pvr_complete = all(row[key] is not None for row in ec_rows for key in ("pvr_numerator", "pvr_denominator"))
        usr = _pct(usr_num, usr_den) if us_complete else None
        pvr = _pct(pvr_num, pvr_den) if pvr_complete else None
        usr_pass = (False if strong is False or us_unmeasurable or (usr is not None and usr < 30)
                    else True if strong and usr is not None else None)
        if not pvr_gate:
            # v180 (owner 2026-10-26): Stage A / USR repair: qualified = strong + USR >= 30%; PVR is recorded, never a gate.
            qualified = usr_pass
        elif usr_pass is False or (pvr is not None and pvr < 2.5 and strong is not None):
            qualified = False
        elif usr_pass and pvr is not None:
            qualified = True
        else:
            qualified = None
        ec_results.append({
            "id": ec_id, "variant_count": len(ec_rows), "attention_passing_variants": passing,
            "strong": strong, "usr": usr, "pvr": pvr,
            "usr_numerator": usr_num if us_complete else None,
            "usr_denominator": usr_den if us_complete else None,
            "pvr_numerator": pvr_num if pvr_complete else None,
            "pvr_denominator": pvr_den if pvr_complete else None,
            "usr_pass": usr_pass, "usr_measurable": not us_unmeasurable,
            "qualified": qualified,
        })

    if errors:
        status = "INVALID"
        attention_pass = strong_ecs = qualified_ecs = None
    elif missing:
        status = "UNSCORED"
        attention_pass = strong_ecs = qualified_ecs = None
    elif not want_pass or pending:
        status = "PENDING_RULE"
        attention_pass = strong_ecs = qualified_ecs = None
        if not want_pass:
            pending.insert(0, "owner decision: passing RVs per strong EC")
    else:
        strong_ecs = sum(row["strong"] is True for row in ec_results)
        attention_pass = strong_ecs >= _strong_ecs_needed(design)
        qualified_ecs = (sum(row["qualified"] is True for row in ec_results)
                         if all(row["qualified"] is not None for row in ec_results) else None)
        status = "PASS" if attention_pass else "FAIL"

    conflicts = []
    for field, calculated in (("attention_pass", attention_pass),
                              ("strong_ecs", strong_ecs),
                              ("qualified_ecs", qualified_ecs)):
        supplied = (_bool(_get(metrics, field)) if field == "attention_pass"
                    else _integer(_get(metrics, field)))
        if supplied is not None and calculated is not None and supplied != calculated:
            conflicts.append(f"{field}: supplied {supplied} != raw {calculated}")
    if conflicts and status not in {"INVALID", "UNSCORED"}:
        status = "INVALID"
        errors.extend(conflicts)
        attention_pass = strong_ecs = qualified_ecs = None
    return {
        "status": status, "attention_pass": attention_pass, "strong_ecs": strong_ecs,
        "qualified_ecs": qualified_ecs, "missing": list(dict.fromkeys(missing)),
        # v179b: the count bounds while some EC is unknown, and the ECs that are strong and clear USR (A_PASS_PENDING_PVR)
        "qualified_ecs_min": (sum(r["qualified"] is True for r in ec_results) if attention_pass is not None else None),
        "qualified_ecs_max": (sum(r["qualified"] is not False for r in ec_results) if attention_pass is not None else None),
        "usr_qualified_ecs": (sum(r["usr_pass"] is True for r in ec_results) if attention_pass is not None else None),
        "usr_qualified_ecs_max": (sum(r["usr_pass"] is not False for r in ec_results) if attention_pass is not None else None),
        "errors": errors, "baseline": {
            "frozen": frozen, "reel_count": baseline_reels,
            "views_median": baseline_views, "reach_median": baseline_reach,
            "reached_per_view_pct": baseline_rpv,
        },
        "variants": rows, "execution_concepts": ec_results,
        "design": {"ecs": want_ecs, "rvs_per_ec": want_rvs, "passing_rvs_per_strong_ec": want_pass,
                   "strong_ecs_for_attention": _strong_ecs_needed(design)},
        "pending": pending,
    }


def _strong_ecs_needed(design: dict | None) -> int:
    """Strong ECs the Attention gate needs. v187 (Vincent 2026-10-26: "Yes, attention gate at 1 strong EC"): a setting,
    state/test_design.json stage_a.strong_ecs_for_attention. A Test's own snapshot wins; designed Tests without one use
    the current setting; Tests from before designs existed keep the fixed rule."""
    if not design:
        return ATTENTION_RULES["strong_ecs"]
    value = design.get("strong_ecs_for_attention")
    if value in (None, ""):
        try:
            import test_design as _TD
            value = _TD.get()["stages"]["stage_a"].get("strong_ecs_for_attention")
        except Exception:
            value = None
    try:
        value = int(value)
    except (TypeError, ValueError):
        return ATTENTION_RULES["strong_ecs"]
    return max(1, min(value, int(design.get("ecs") or value)))


def _c1_evidence(metrics: dict) -> dict:
    """Derive the C1 matched-pair result from six or more raw Reel rows.

    C1 is a treatment test, not a manual checkbox.  Every pair supplies one
    control and one challenger with the same story and matched conditions.  The
    challenger must retain the ordinary Attention, USR and PVR guardrails, and
    the matched primary KPI uplift is calculated from raw control/challenger
    values rather than accepted as a typed percentage.
    """
    baseline = metrics.get("attention_baseline") or metrics.get("baseline") or {}
    pairs = metrics.get("c1_pairs") or metrics.get("matched_pairs") or []
    missing: list[str] = []
    errors: list[str] = []
    if not isinstance(baseline, dict):
        baseline = {}
    if not isinstance(pairs, list) or not pairs:
        return {
            "status": "UNSCORED", "attention_pass": None, "guardrails_pass": None,
            "primary_uplift_pct": None, "usr": None, "pvr": None,
            "missing": ["raw C1 matched-pair rows"], "errors": [], "pairs": [],
        }

    frozen = _bool(_get(baseline, "frozen", "is_frozen"))
    baseline_reels = _integer(_get(baseline, "reels", "reel_count", "sample_size"))
    baseline_views = _num(_get(baseline, "views_median", "median_views"))
    baseline_reach = _num(_get(baseline, "reach_median", "median_reach"))
    # Owner 2026-10-19: the attention KPI is Views >= 1.5x the frozen baseline unless a test declares Reach.
    primary = str(baseline.get("primary_kpi") or metrics.get("attention_primary_kpi") or "views").lower()
    if metrics.get("require_declared_primary") and primary not in {"views", "reach"}:
        missing.append("predeclared primary Attention KPI (views or reach)")
    if frozen is None:
        missing.append("frozen baseline record")
    elif frozen is False:
        errors.append("C1 attention baseline was not frozen before launch")
    if baseline_reels is None:
        missing.append("preceding-nine baseline sample size")
    elif baseline_reels < ATTENTION_RULES["baseline_reels"]:
        errors.append(f"C1 attention baseline has {baseline_reels}/9 Reels")
    if baseline_views is None and baseline_reach is None:
        missing.append("baseline median views or reach")
    baseline_rpv = _baseline_reached_per_view(frozen, baseline_reach, baseline_views)

    parsed_pairs: list[dict] = []
    primary_control = primary_challenger = 0.0
    challenger_usr_num = challenger_usr_den = 0.0
    challenger_pvr_num = challenger_pvr_den = 0.0
    challenger_counts_complete = True
    seen_pair_ids: set[str] = set()

    for index, raw_pair in enumerate(pairs, 1):
        if not isinstance(raw_pair, dict):
            errors.append(f"C1 pair {index} is not an object")
            continue
        pair_id = str(_get(raw_pair, "id", "pair_id") or f"PAIR-{index}").strip()
        if pair_id in seen_pair_ids:
            errors.append(f"duplicate C1 pair ID {pair_id}")
        seen_pair_ids.add(pair_id)
        matched = _bool(_get(raw_pair, "matched_conditions", "matched", "conditions_matched"))
        if matched is None:
            missing.append(f"{pair_id}: matched-condition result")
        elif matched is False:
            errors.append(f"{pair_id} did not preserve matched posting conditions")
        parsed = {"id": pair_id, "matched_conditions": matched}
        for role in ("control", "challenger"):
            raw = raw_pair.get(role)
            if not isinstance(raw, dict):
                missing.append(f"{pair_id}: {role} Reel row")
                parsed[role] = {}
                continue
            reel_id = str(_get(raw, "id", "reel_variant_id", "rv_id") or
                          f"{pair_id}-{role}").strip()
            views = _num(_get(raw, "views"))
            reach = _num(_get(raw, "reach", "accounts_reached"))
            watch = _num(_get(raw, "three_second_watch_pct", "watch_3s_pct", "three_sec_watch_pct"))
            skip = _num(_get(raw, "skip_pct", "skip_rate_pct", "skip_rate"))
            watch, _basis = _watch_from_skip(watch, skip)
            valid = _bool(_get(raw, "valid", "data_valid", "attention_valid"))
            primary = _num(_get(raw, "primary_value", "primary_kpi_value"))
            distribution = _pct(reach, views)
            row_missing: list[str] = []
            if views is None or views <= 0:
                row_missing.append("views")
            if reach is None or reach < 0:
                row_missing.append("accounts_reached")
            if skip is None:
                row_missing.append("skip percentage")
            if valid is None:
                row_missing.append("valid-data result")
            if primary is None or primary < 0:
                row_missing.append("primary KPI value")
            if baseline_rpv is None:
                row_missing.append(BASELINE_RPV_MISSING)
            performance = None
            if ((views is not None and baseline_views is not None) or
                    (reach is not None and baseline_reach is not None)):
                performance = bool(
                    (views is not None and baseline_views is not None and
                     views >= ATTENTION_RULES["baseline_multiplier"] * baseline_views) or
                    (reach is not None and baseline_reach is not None and
                     reach >= ATTENTION_RULES["baseline_multiplier"] * baseline_reach))
            else:
                row_missing.append("comparable baseline/current views or reach")
            if valid is False:
                errors.append(f"{reel_id} has invalid C1 evidence")
            passed = None if row_missing else bool(
                performance and  # 3-second watch is recorded for diagnosis, not a gate (guide; owner 2026-10-25)
                skip <= ATTENTION_RULES["skip_pct_max"] and distribution is not None and
                distribution <= baseline_rpv and valid)
            result = {
                "id": reel_id, "views": views, "accounts_reached": reach,
                "three_second_watch_pct": watch, "skip_pct": skip,
                "reached_per_view_pct": distribution, "baseline_reached_per_view_pct": baseline_rpv,
                "valid": valid, "performance_pass": performance, "attention_pass": passed,
                "primary_value": primary, "missing": row_missing,
                "usr_numerator": _num(_get(raw, "usr_numerator", "organic_us_reach")),
                "usr_denominator": _num(_get(raw, "usr_denominator", "total_reach", "reach", "accounts_reached")),
                "pvr_numerator": _num(_get(raw, "pvr_numerator", "profile_visits")),
                "pvr_denominator": _num(_get(raw, "pvr_denominator", "reach", "accounts_reached")),
            }
            parsed[role] = result
            missing.extend(f"{reel_id}: {field}" for field in row_missing)
            if primary is not None:
                if role == "control":
                    primary_control += primary
                else:
                    primary_challenger += primary
            if role == "challenger":
                for key in ("usr_numerator", "usr_denominator", "pvr_numerator", "pvr_denominator"):
                    if result[key] is None:
                        challenger_counts_complete = False
                        missing.append(f"{reel_id}: {key}")
                if result["usr_numerator"] is not None:
                    challenger_usr_num += result["usr_numerator"]
                if result["usr_denominator"] is not None:
                    challenger_usr_den += result["usr_denominator"]
                if result["pvr_numerator"] is not None:
                    challenger_pvr_num += result["pvr_numerator"]
                if result["pvr_denominator"] is not None:
                    challenger_pvr_den += result["pvr_denominator"]
        parsed_pairs.append(parsed)

    if len(parsed_pairs) < RULES["c1"]["matched_pairs"]:
        errors.append(f"C1 has {len(parsed_pairs)}/3 matched pairs")
    if primary_control <= 0:
        missing.append("positive summed control primary KPI")
    all_rows = [pair.get(role) or {} for pair in parsed_pairs for role in ("control", "challenger")]
    attention = (all(row.get("attention_pass") is True for row in all_rows)
                 if all_rows and not missing and not errors else None)
    usr = (_pct(challenger_usr_num, challenger_usr_den)
           if challenger_counts_complete else None)
    pvr = (_pct(challenger_pvr_num, challenger_pvr_den)
           if challenger_counts_complete else None)
    uplift = (round((primary_challenger / primary_control - 1) * 100, 4)
              if primary_control > 0 else None)
    guardrails = (bool(attention and usr is not None and usr >= RULES["stage_a"]["usr"] and
                       pvr is not None and pvr >= RULES["stage_b"]["pvr"])
                  if attention is not None and usr is not None and pvr is not None else None)
    status = "INVALID" if errors else ("UNSCORED" if missing else ("PASS" if guardrails else "FAIL"))
    return {
        "status": status, "attention_pass": attention, "guardrails_pass": guardrails,
        "primary_uplift_pct": uplift, "primary_control_total": primary_control,
        "primary_challenger_total": primary_challenger,
        "usr": usr, "pvr": pvr,
        "usr_numerator": challenger_usr_num if challenger_counts_complete else None,
        "usr_denominator": challenger_usr_den if challenger_counts_complete else None,
        "pvr_numerator": challenger_pvr_num if challenger_counts_complete else None,
        "pvr_denominator": challenger_pvr_den if challenger_counts_complete else None,
        "missing": list(dict.fromkeys(missing)), "errors": list(dict.fromkeys(errors)),
        "baseline": {"frozen": frozen, "reel_count": baseline_reels,
                     "views_median": baseline_views, "reach_median": baseline_reach},
        "pairs": parsed_pairs,
    }


def _guardrail_failure(stage: str, validation: dict, sample: dict, metrics: dict,
                       protected: bool, design: dict | None = None) -> dict | None:
    tracking = _bool(_get(validation, "tracking_valid", "tracking"))
    health = _bool(_get(validation, "account_healthy", "account_health_clean"))
    fixed = _bool(_get(validation, "fixed_conditions_valid", "fixed_conditions"))
    if tracking is not True:
        return _result(stage, "UNSCORED", None, "RESTORE_TRACKING",
                       "Required tracking or attribution is missing or invalid.",
                       missing=["valid tracking and attribution"], protected=protected,
                       prohibited_actions=["PROMOTE", "DECLARE_WINNER", "MUTATE_PRODUCTION_WINNER"])
    if health is not True:
        return _result(stage, "INVALID", None, "REPAIR_ACCOUNT_HEALTH",
                       "Account health is not confirmed clean; distribution problems must be resolved first.",
                       missing=["clean account status"], protected=protected,
                       prohibited_actions=["BLAME_CREATIVE", "PROMOTE"])
    if fixed is not True:
        return _result(stage, "INVALID", None, "RERUN_WITH_FIXED_CONDITIONS",
                       "Declared fixed conditions changed or were not verified.",
                       missing=["fixed-condition validity"], protected=protected,
                       prohibited_actions=["POOL_VERSIONS", "PROMOTE"])
    if stage == "account_qualification" and str(sample.get("qualification_phase") or "v1").lower() == "v2":
        matched = _bool(sample.get("matched_retest"))
        if matched is not True:
            return _result(stage, "INVALID" if matched is False else "UNSCORED", None,
                           "RESTORE_MATCHED_QUALIFICATION_RETEST",
                           "Qualification V2 needs a declared matched Normal-Reel retest.",
                           missing=["matched V2 retest"], required={**RULES[stage], "reels": int(sample.get("qualification_v2_reels") or 9)})
    missing, measured = _sample_check(stage, sample, metrics, design)
    if missing:
        required = stage_rules(stage, design)
        if stage == "account_qualification" and str(sample.get("qualification_phase") or "v1").lower() == "v2":
            required["reels"] = int(sample.get("qualification_v2_reels") or 9)
        return _result(stage, "WAIT", None, "FINISH_DECLARED_SAMPLE",
                       "The sample or equal-age read is incomplete.", missing=missing,
                       measurements=measured, required=required, protected=protected,
                       prohibited_actions=["ITERATE_EARLY", "DECLARE_WINNER", "PROMOTE"])
    return None


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _qualification_window(payload: dict) -> dict | None:
    """Enforce the original declared clock; retain explicit historical policy."""
    window = payload.get("qualification_window")
    if not isinstance(window, dict) or not window:
        return None  # Historical records did not carry a qualification clock.
    policy = qualification_rules(payload)
    label = f"Day {policy['days']}"
    day1, deadline = _day(window.get("day1")), _day(window.get("deadline"))
    if day1 is None and deadline is None:
        return _result("account_qualification", "WAIT", None, "START_DECLARED_SAMPLE",
                       "Day 1 begins with the first actual publication.")
    phase = str(window.get("phase") or "v1").lower()
    # Owner 2026-10-26 ("i think 48 hours are enough tbh", reel_schedule.READ_AGE_HOURS): current-design reads are due 48 h
    # after the last Reel, so the earliest valid deadline is Day 1 + 2 (every Reel posted on Day 1); v195, was Day 1 + 3 (72 h).
    # Legacy clocks keep their original Day N.
    floor = timedelta(days=2) if test_design(payload) else timedelta(days=policy["days"] - 1)
    if day1 is None or deadline is None or deadline < day1 + floor or phase not in {"v1", "v2"}:
        return _result("account_qualification", "UNSCORED", None,
                       "RESTORE_QUALIFICATION_WINDOW", f"Record Day 1, its original {label}, and V1/V2 phase.",
                       missing=["valid qualification window"])
    sample = payload.get("sample") or {}
    final_read = _day(window.get("final_read_at"))
    if test_design(payload) and (final_read is not None and final_read > deadline or
                                 date.today() > deadline and (final_read is None or sample.get("sample_complete") is not True
                                                              or sample.get("equal_age_complete") is not True)):
        # Owner 2026-10-18: insufficient or late evidence stays inconclusive; never retire an account automatically.
        return _result("account_qualification", "UNSCORED", "INCONCLUSIVE", "OWNER_REVIEW_REQUIRED",
                       "No complete valid read 48 h after the last Reel; the evidence is inconclusive (owner call).",
                       required=stage_rules("account_qualification", test_design(payload)),
                       prohibited_actions=["EXTEND_QUALIFICATION", "DECLARE_PASS", "REPLACE_ACCOUNT",
                                           "DEMAND_MORE_SOURCES"])
    if (final_read is not None and final_read > deadline) or (date.today() > deadline and (
            final_read is None or sample.get("sample_complete") is not True or sample.get("equal_age_complete") is not True)):
        # Owner 2026-10-19: incomplete or late evidence is inconclusive - an owner call, never an automatic replacement.
        return _result("account_qualification", "UNSCORED", "INCONCLUSIVE", "OWNER_REVIEW_REQUIRED",
                       "No complete valid read 48 h after the last Reel; the evidence is inconclusive (owner call).",
                       prohibited_actions=["EXTEND_QUALIFICATION", "DECLARE_PASS", "REPLACE_ACCOUNT"])
    return None


def _creative_diagnostics(metrics: dict, attention_pass: bool | None) -> dict:
    """Read optional raw Insights without turning them into PASS conditions."""
    rows = metrics.get("reel_variants") or metrics.get("rv_metrics") or []
    if not isinstance(rows, list) or not rows:
        return {"non_follower_share_pct": None, "sends_per_1000_reached": None,
                "saves_per_1000_reached": None, "profile_visits_per_1000_reached": None,
                "replays": None, "avg_watch_seconds": None, "inspection": []}
    reach_values = [_num(_get(row, "accounts_reached", "reach")) for row in rows]
    valid_reach = all(value is not None and value > 0 for value in reach_values)
    total_reach = sum(reach_values) if valid_reach else None

    def rate(keys: tuple[str, ...], multiplier: int) -> float | None:
        values = [_num(_get(row, *keys)) for row in rows]
        if total_reach is None or any(value is None or value < 0 for value in values):
            return None
        return round(sum(values) / total_reach * multiplier, 4)

    non_follower = rate(("non_follower_reach", "nf_reach"), 100)
    sends = rate(("sends", "shares"), 1000)
    saves = rate(("saves",), 1000)
    profile_visits = rate(("profile_visits", "pvr_numerator"), 1000)
    replay_values = [_num(_get(row, "replays", "replay_count")) for row in rows]
    replays = (sum(replay_values) if all(value is not None and value >= 0 for value in replay_values)
               else None)
    views = [_num(_get(row, "views")) for row in rows]
    watch = [_num(_get(row, "avg_watch_seconds", "average_watch_seconds")) for row in rows]
    avg_watch = (round(sum(seconds * count for seconds, count in zip(watch, views)) / sum(views), 4)
                 if all(count is not None and count > 0 for count in views) and
                    all(seconds is not None and seconds >= 0 for seconds in watch) else None)
    inspection = []
    if attention_pass is True and replays == 0:
        inspection.append("Inspect payoff and reason to rewatch")
    if attention_pass is True and sends is not None and sends <= 5:
        inspection.append("Inspect shareable detail; consider one believable value drop in the next declared test")
    return {"non_follower_share_pct": non_follower, "sends_per_1000_reached": sends,
            "saves_per_1000_reached": saves,
            "profile_visits_per_1000_reached": profile_visits,
            "replays": replays, "avg_watch_seconds": avg_watch,
            "targets": {"non_follower_share_pct": 60, "sends_per_1000_reached": 5,
                        "saves_per_1000_reached": 10}, "inspection": inspection}


def _account_usr_policy(payload: dict, current_usr: float | None) -> dict:
    policy = payload.get("account_usr_policy") or {}
    limit = _integer(policy.get("limit"))
    if limit not in {2, 3}:
        limit = 3
    ids: list[str] = []
    for row in policy.get("failed_batches") or []:
        if not isinstance(row, dict):
            continue
        test_id = str(row.get("test_id") or "").strip()
        if (test_id and test_id not in ids and row.get("stage") in {"stage_a", "stage_b", "usr_repair", "pvr_repair"}
                and row.get("valid") is True and row.get("complete") is True
                and row.get("attention_pass") is True and
                (_num(row.get("usr_pct")) is not None and _num(row.get("usr_pct")) < 30)):
            ids.append(test_id)
    current_id = str(payload.get("test_id") or "").strip()
    if current_id and current_id not in ids and payload.get("stage") in {"stage_a", "stage_b", "usr_repair", "pvr_repair"}:
        if current_usr is not None and current_usr < 30:
            ids.append(current_id)
    return {"limit": limit, "failed_test_ids": ids, "failed_batch_count": len(ids),
            "broken": len(ids) >= limit}


def evaluate(payload: dict) -> dict:
    """Score one test; a designed test's result always reports its own EC x RV numbers as ``required``."""
    result = _evaluate(payload)
    stage = result.get("stage")
    design = test_design(payload) if stage in DESIGN_STAGES else None
    if design:
        result["required"] = {**(result.get("required") or {}), **stage_rules(stage, design)}
        result["test_design"] = design
    return result


def _evaluate(payload: dict) -> dict:
    """Evaluate one declared Iterative OFM test without model judgment.

    ``payload`` contains ``stage``, ``validation``, ``sample``, ``metrics``,
    ``repairs_used`` and optional Production-protection fields. Missing facts
    remain missing; the evaluator never treats them as zero or invents a PASS.
    """
    stage = normalize_stage(payload.get("stage"))
    design = test_design(payload) if stage in DESIGN_STAGES else None
    validation = payload.get("validation") or {}
    sample = payload.get("sample") or {}
    metrics = payload.get("metrics") or {}
    repairs = payload.get("repairs_used") or {}
    protected = bool(payload.get("protected_production"))
    parent_change = str(payload.get("parent_change_requested") or "").strip().lower()

    if parent_change:
        parent_key = parent_change.replace("-", "_").replace(" ", "_")
        if parent_key in PARENT_FIELDS:
            return _result(stage, "OWNER_REVIEW_REQUIRED", None, "OWNER_REVIEW_REQUIRED",
                           f"Changing {parent_key} is a parent revision and requires owner approval.",
                           protected=protected,
                           prohibited_actions=["AUTO_APPLY_PARENT_CHANGE", "TRANSFER_OLD_PASS"])

    if stage == "production":
        if not protected:
            return _result(
                stage, "UNSCORED", None, "RESTORE_A_PASS_PRODUCTION_SOURCE",
                "Production needs a protected Stage A-passing Cluster × Format; a stage label alone cannot transfer an old PASS.",
                protected=False,
                missing=["protected Stage A-passing Production pair"],
                prohibited_actions=["TRANSFER_OLD_PASS", "PRODUCE_WITHOUT_A_PASS"],
            )
        if payload.get("buyer_window_open"):
            return _result(stage, "MATURING", "PRODUCTION_ACTIVE", "PRODUCE_FRESH_ECS",
                           "The acquisition line remains protected while the buyer or revenue window matures.",
                           protected=True,
                           prohibited_actions=["MUTATE_PRODUCTION_WINNER", "REUSE_WINNING_FILE_AS_NEW_PROOF"])
        downstream = str(payload.get("first_failed_downstream_gate") or "").strip()
        if downstream:
            return _result(stage, "BELOW_TARGET", "PRODUCTION_ACTIVE", "REPAIR_DOWNSTREAM_GATE",
                           f"Acquisition remains protected; repair the downstream gate: {downstream}.",
                           first_failed_kpi=downstream, protected=True,
                           prohibited_actions=["CHANGE_REEL_DNA", "MUTATE_PRODUCTION_WINNER"])
        return _result(stage, "PASS", "PRODUCTION_ACTIVE", "PRODUCE_FRESH_ECS",
                       "Production is active. Supply fresh Execution Concepts under the Stage A-passing recipe.",
                       protected=True,
                       prohibited_actions=["REPOST_WINNING_FILE_AS_NEW_EVIDENCE", "MUTATE_PRODUCTION_WINNER"])

    if stage == "account_qualification":
        window_result = _qualification_window(payload)
        if window_result:
            return window_result
        window = payload.get("qualification_window") or {}
        own = test_design(payload)
        sample = {**sample, "qualification_v2_reels": (int(own.get("v2_reels") or own["reels"]) if own
                                                       else qualification_rules(payload)["v2_reels"])}
        if window:
            sample = {**sample, "qualification_phase": str(window.get("phase") or "v1").lower(),
                      "matched_retest": window.get("matched_retest")}

    blocked = _guardrail_failure(stage, validation, sample, metrics, protected, design)
    if blocked:
        return blocked

    attention_score = (_attention(metrics, design, pvr_gate="pvr" in stage_rules(stage, design)) if stage in ATTENTION_STAGES else {
        "status": "NOT_APPLICABLE", "attention_pass": None, "strong_ecs": None,
        "qualified_ecs": None, "missing": [], "errors": [], "baseline": {},
        "variants": [], "execution_concepts": [],
    })
    attention = attention_score["attention_pass"]
    strong = attention_score["strong_ecs"]
    qualified = attention_score["qualified_ecs"]
    attention_measurements = {
        "attention_pass": attention, "strong_ecs": strong, "qualified_ecs": qualified,
        **{k: attention_score.get(k) for k in ("qualified_ecs_min", "qualified_ecs_max", "usr_qualified_ecs", "usr_qualified_ecs_max")},
        "attention": attention_score,
    }
    attention_measurements["creative_diagnostics"] = _creative_diagnostics(metrics, attention)
    if attention_score["status"] == "INVALID":
        return _result(stage, "INVALID", None, "RERUN_INVALID_ATTENTION_WINDOW",
                       "Raw attention evidence conflicts with the declared EC x RV matrix, frozen baseline, or validity rules.",
                       missing=attention_score["errors"], measurements=attention_measurements,
                       protected=protected,
                       prohibited_actions=["USE_MANUAL_ATTENTION_FLAG", "PROMOTE", "DECLARE_WINNER"])
    if attention_score["status"] == "UNSCORED":
        return _result(stage, "UNSCORED", None, "COMPLETE_RAW_ATTENTION_MEASUREMENTS",
                       "Attention must be derived from the frozen baseline and every declared raw Reel-variant row.",
                       missing=attention_score["missing"], measurements=attention_measurements,
                       protected=protected,
                       prohibited_actions=["USE_MANUAL_ATTENTION_FLAG", "PROMOTE", "DECLARE_WINNER"])
    if attention_score["status"] == "PENDING_RULE":
        return _result(stage, "PENDING", None, "OWNER_DECISION_WITHIN_EC_RULE",
                       "Every RV was read, but the test's within-EC rule (how many of an EC's RVs must pass for it to be "
                       "strong) is empty. Per-RV results are recorded; no EC is called strong and no A PASS is declared.",
                       missing=attention_score.get("pending") or ["owner decision: passing RVs per strong EC"],
                       measurements=attention_measurements,
                       required=stage_rules(stage, design), protected=protected,
                       prohibited_actions=["DECLARE_A_PASS", "AUTO_SCORE_STRONG_EC", "PROMOTE", "DECLARE_WINNER"])
    if stage in ATTENTION_STAGES and attention is False:
        # v195: with the attention gate at 1 strong EC (state/test_design.json), a failed gate means 0 strong ECs, so
        # RUN_NEW_STAGE_A_TEST (strong == 1) is unreachable; it is kept only for a Test whose own snapshot needs 2+.
        action = {
            "stage_a": "RUN_NEW_STAGE_A_TEST" if strong == 1 else "CHANGE_CLUSTER_OR_EC",
            "stage_b": "RUN_FRESH_ECS", "c2": "KEEP_CONTROL_FORMAT",
            "usr_repair": "REJECT_REPAIR_PACKAGE", "pvr_repair": "REJECT_REPAIR_PACKAGE",
        }[stage]
        return _result(stage, "BELOW_TARGET", None, action,
                       "Attention is the first failed KPI; a further Stage A attempt needs a new Test ID and full sample.",
                       first_failed_kpi="ATTENTION", measurements=attention_measurements,
                       protected=protected,
                       prohibited_actions=["SCORE_DOWNSTREAM_AS_PASS", "PROMOTE", "DECLARE_WINNER"])

    raw_required = [name for name in ("usr", "pvr") if name in stage_rules(stage, design)]
    raw_values: dict[str, tuple[float | None, float | None, float | None]] = {}
    for name in raw_required:
        if name == "usr":
            numerator = _num(_get(metrics, "usr_numerator", "organic_us_reach"))
            denominator = _num(_get(metrics, "usr_denominator", "total_reach"))
        else:
            numerator = _num(_get(metrics, "pvr_numerator", "profile_visits"))
            denominator = _num(_get(metrics, "pvr_denominator", "reach", "combined_reach"))
        calculated = round(numerator / denominator * 100, 4) if (
            numerator is not None and denominator is not None and denominator > 0) else None
        raw_values[name] = (numerator, denominator, calculated)
    missing_raw = [f"{name} numerator/denominator" for name, values in raw_values.items()
                   if values[2] is None]
    if missing_raw:
        return _result(stage, "UNSCORED", None, "RESTORE_RAW_KPI_COUNTS",
                       "Percent-only KPIs cannot be scored; raw numerators and denominators are required.",
                       missing=missing_raw, measurements=attention_measurements, protected=protected,
                       prohibited_actions=["AVERAGE_PERCENTAGES", "PROMOTE", "DECLARE_WINNER"])
    mismatched = []
    for name, (_, _, calculated) in raw_values.items():
        supplied = _num(_get(metrics, name, "organic_us_pct" if name == "usr" else "profile_visit_rate"))
        if supplied is not None and calculated is not None and abs(supplied - calculated) > 0.011 and not any(
                round(calculated, d) == supplied for d in (0, 1, 2)):   # v179: stored rounded (0% for 0.1252%) is no conflict
            mismatched.append(f"{name}: supplied {supplied:g}% != raw {calculated:g}%")
    if mismatched:
        return _result(stage, "INVALID", None, "FIX_METRIC_CALCULATION",
                       "Stored KPI percentages conflict with their raw counts.", missing=mismatched,
                       protected=protected, prohibited_actions=["PROMOTE", "DECLARE_WINNER"])

    usr = raw_values.get("usr", (None, None, None))[2]
    pvr = raw_values.get("pvr", (None, None, None))[2]
    pvr_gate = "pvr" in stage_rules(stage, design)
    if not pvr_gate and stage != "account_qualification":
        # v180: PVR is evidence only before Stage B: still computed from its raw counts and shown, never scored.
        _pn = _num(_get(metrics, "pvr_numerator", "profile_visits"))
        _pd = _num(_get(metrics, "pvr_denominator", "reach", "combined_reach"))
        pvr = round(_pn / _pd * 100, 4) if (_pn is not None and _pd) else None
    measured = {**attention_measurements, "usr": usr, "pvr": pvr,
                "usr_numerator": _num(_get(metrics, "usr_numerator", "organic_us_reach")),
                "usr_denominator": _num(_get(metrics, "usr_denominator", "total_reach")),
                "pvr_numerator": _num(_get(metrics, "pvr_numerator", "profile_visits")),
                "pvr_denominator": _num(_get(metrics, "pvr_denominator", "reach", "combined_reach")),
                "pvr_gate": pvr_gate}
    if not pvr_gate and stage != "account_qualification":
        measured["pvr_note"] = "PVR is evidence only until Stage B (owner 2026-10-26); it never blocks or fails this stage."
    repair_budget = {
        "usr_remaining": max(0, 1 - int(repairs.get("usr", 0) or 0)),
        "pvr_remaining": max(0, 1 - int(repairs.get("pvr", 0) or 0)),
        "qualification_v2_remaining": max(0, 1 - int(repairs.get("account_qualification", 0) or 0)),
    }

    if stage == "account_qualification":
        if usr is None:
            return _result(stage, "UNSCORED", None, "RESTORE_US_GEOGRAPHY_METRIC",
                           "Organic-US percentage is required to qualify the account.",
                           missing=["organic US percentage"], measurements=measured,
                           repair_budget=repair_budget)
        if usr >= stage_rules(stage, design)["usr"]:
            return _result(stage, "PASS", "BASELINE", "RUN_STAGE_A",
                           "The account met the organic-US qualification threshold. Qualification is baseline evidence, not Stage-A proof.",
                           measurements=measured, repair_budget=repair_budget,
                           prohibited_actions=["DECLARE_A_PASS"])
        if design:
            # Owner 2026-10-18/19: one matched V2 retest of the same design when it still fits the original clock;
            # otherwise (or after V2) the owner decides. Nothing retires the account automatically.
            window = payload.get("qualification_window") or {}
            in_v2 = str(window.get("phase") or sample.get("qualification_phase") or "v1").lower() == "v2"
            deadline = _day(window.get("deadline")) if window else None
            fits = (payload.get("v2_availability") or {}).get("available") is not False
            if not in_v2 and repair_budget["qualification_v2_remaining"] and fits:   # the V2 has its own clock
                return _result(stage, "BELOW_TARGET", None, "RUN_ACCOUNT_QUALIFICATION_V2",
                               f"Reach-weighted organic-US share {usr:g}% is below {DESIGN_QUALIFICATION_USR:g}%; one matched V2 "
                               f"retest of the same design ({design['reels']} Normal Reels, one US-signal package) remains.",
                               first_failed_kpi="USR", measurements=measured, repair_budget=repair_budget,
                               required=stage_rules(stage, design))
            return _result(stage, "BELOW_TARGET", None, "OWNER_REVIEW_REQUIRED",
                           f"Reach-weighted organic-US share {usr:g}% is below the {DESIGN_QUALIFICATION_USR:g}% qualification rule"
                           + (" after the V2 retest." if in_v2 else " and no V2 retest is available."),
                           first_failed_kpi="USR", measurements=measured, required=stage_rules(stage, design),
                           prohibited_actions=["DECLARE_PASS", "REPLACE_ACCOUNT", "DEMAND_MORE_SOURCES"])
        window = payload.get("qualification_window") or {}
        v2_complete = str(window.get("phase") or "v1").lower() == "v2"
        if v2_complete:
            return _result(stage, "BELOW_TARGET", None, "REPLACE_ACCOUNT",
                           "The matched V2 also stayed under the organic-US threshold.",
                           first_failed_kpi="USR", measurements=measured,
                           prohibited_actions=["EXTEND_QUALIFICATION", "DECLARE_PASS"])
        if repair_budget["qualification_v2_remaining"] and (payload.get("v2_availability") or {}).get("available") is False:
            # Owner 2026-10-19: a V2 has its own clock (48 h after its last Reel since 2026-10-26; was 72 h); if it still cannot run, the owner decides.
            return _result(stage, "BELOW_TARGET", None, "OWNER_REVIEW_REQUIRED",
                           "V1 missed organic US and a matched V2 is not available; owner call (V2, replace or wait).",
                           first_failed_kpi="USR", measurements=measured,
                           missing=(payload.get("v2_availability") or {}).get("reasons", []),
                           prohibited_actions=["EXTEND_QUALIFICATION", "READ_EARLY", "REPLACE_ACCOUNT"])
        if repair_budget["qualification_v2_remaining"]:
            return _result(stage, "BELOW_TARGET", None, "RUN_ACCOUNT_QUALIFICATION_V2",
                           "Organic-US percentage missed account qualification; one matched V2 (US package: Outfit / Background / Presentation) remains, with its own 48 h clock.",
                           first_failed_kpi="USR", measurements=measured, repair_budget=repair_budget)
        # Owner 2026-10-19: replace only when the V2 itself also missed (scored on the V2 Test); here it is an owner call.
        return _result(stage, "BELOW_TARGET", None, "OWNER_REVIEW_REQUIRED",
                       "V1 missed organic US and its V2 is already used; the V2's own result decides (replace only if it also missed).",
                       first_failed_kpi="USR", measurements=measured, repair_budget=repair_budget,
                       prohibited_actions=["REPLACE_ACCOUNT"])

    if stage == "c1":
        story_fixed = _bool(_get(validation, "story_fixed", "same_story"))
        one_axis = _bool(_get(validation, "one_treatment_axis", "single_variable"))
        if story_fixed is None or one_axis is None:
            missing = [name for name, value in (("fixed story", story_fixed),
                                                 ("one treatment axis", one_axis)) if value is None]
            return _result(stage, "UNSCORED", None, "COMPLETE_C1_MEASUREMENTS",
                           "C1 needs fixed-story and single-axis declarations before scoring.",
                           missing=missing, measurements={"story_fixed": story_fixed,
                                                         "one_treatment_axis": one_axis})
        if not story_fixed or not one_axis:
            return _result(stage, "INVALID", None, "SEND_CHANGED_STORY_TO_STAGE_B",
                           "C1 may change one Hook/treatment axis only; the story must remain fixed.",
                           measurements={"story_fixed": story_fixed,
                                         "one_treatment_axis": one_axis},
                           prohibited_actions=["AWARD_C1_PASS"])
        c1 = _c1_evidence(metrics)
        measured = {"story_fixed": story_fixed, "one_treatment_axis": one_axis,
                    "guardrails_pass": c1.get("guardrails_pass"),
                    "primary_uplift_pct": c1.get("primary_uplift_pct"),
                    "usr": c1.get("usr"), "pvr": c1.get("pvr"), "c1": c1}
        if c1["status"] == "INVALID":
            return _result(stage, "INVALID", None, "RERUN_INVALID_C1_PAIRS",
                           "C1 pair evidence conflicts with its frozen baseline or matched-condition rules.",
                           missing=c1["errors"], measurements=measured,
                           prohibited_actions=["USE_MANUAL_GUARDRAIL_FLAG", "AWARD_C1_PASS"])
        if c1["status"] == "UNSCORED":
            return _result(stage, "UNSCORED", None, "COMPLETE_C1_MEASUREMENTS",
                           "C1 needs six or more raw matched-pair Reel rows and raw KPI counts.",
                           missing=c1["missing"], measurements=measured,
                           prohibited_actions=["USE_MANUAL_GUARDRAIL_FLAG", "AWARD_C1_PASS"])
        if c1.get("attention_pass") is not True:
            return _result(stage, "BELOW_TARGET", None, "KEEP_CONTROL_TREATMENT",
                           "Attention is the first failed C1 guardrail; keep the control treatment.",
                           first_failed_kpi="ATTENTION", measurements=measured)
        if c1.get("usr") is None or c1["usr"] < RULES["stage_a"]["usr"]:
            return _result(stage, "BELOW_TARGET", None, "KEEP_CONTROL_TREATMENT",
                           "The challenger missed the C1 USR guardrail; keep the control treatment.",
                           first_failed_kpi="USR", measurements=measured)
        if c1.get("pvr") is None or c1["pvr"] < RULES["stage_b"]["pvr"]:
            return _result(stage, "BELOW_TARGET", None, "KEEP_CONTROL_TREATMENT",
                           "The challenger missed the C1 PVR guardrail; keep the control treatment.",
                           first_failed_kpi="PVR", measurements=measured)
        uplift = c1.get("primary_uplift_pct")
        if uplift is not None and uplift >= RULES[stage]["primary_uplift"]:
            return _result(stage, "PASS", "C1_PASS", "KEEP_TREATMENT_VARIANT",
                           "The matched treatment cleared the declared uplift and guardrails.", measurements=measured)
        return _result(stage, "BELOW_TARGET", None, "REVERT_C1_VARIANT",
                       "The treatment did not clear the C1 uplift and guardrails; keep the prior version.",
                       first_failed_kpi="C1_PRIMARY", measurements=measured)

    if stage == "c2":
        story_fixed = _bool(_get(validation, "story_fixed", "matched_ecs"))
        f1 = _num(_get(metrics, "f1_median_kpi", "control_median"))
        f2 = _num(_get(metrics, "f2_median_kpi", "challenger_median"))
        measured.update({"story_fixed": story_fixed, "f1_median_kpi": f1, "f2_median_kpi": f2})
        if story_fixed is not True:
            return _result(stage, "INVALID", None, "SEND_CHANGED_STORY_TO_STAGE_B",
                           "C2 changes Format while preserving matched stories.", measurements=measured)
        if None in (f1, f2, qualified, usr, pvr):
            missing = [k for k, v in (("F1 median", f1), ("F2 median", f2),
                                      ("qualified ECs", qualified), ("USR", usr), ("PVR", pvr)) if v is None]
            return _result(stage, "UNSCORED", None, "COMPLETE_C2_MEASUREMENTS",
                           "C2 needs both Format medians and full guardrail measurements.",
                           missing=missing, measurements=measured)
        if qualified >= 2 and f2 >= f1 and usr >= 30 and pvr >= 2.5:
            return _result(stage, "PASS", "FORMAT_PASS", "PRODUCE_FRESH_ECS",
                           "The challenger Format held the matched stories and cleared all C2 rules.", measurements=measured)
        return _result(stage, "BELOW_TARGET", None, "KEEP_CONTROL_FORMAT",
                       "The challenger Format did not beat or hold the control with all guardrails.",
                       first_failed_kpi="C2_FORMAT", measurements=measured)

    # Shared USR -> PVR -> repeatability sequence after raw Attention passes.
    if usr is None:
        return _result(stage, "UNSCORED", None, "RESTORE_US_GEOGRAPHY_METRIC",
                       "Attention passed but the US-reach measurement is missing.",
                       missing=["USR"], measurements=measured, repair_budget=repair_budget)
    if usr < stage_rules(stage, design).get("usr", 30.0):
        account_usr = _account_usr_policy({**payload, "stage": stage}, usr)
        measured["account_usr_policy"] = account_usr
        if account_usr["broken"] and not design:
            return _result(stage, "BELOW_TARGET", "ACCOUNT_USR_BROKEN", "REPLACE_ACCOUNT",
                           "The account reached its declared limit of valid nine-Reel USR-miss batches.",
                           first_failed_kpi="USR", measurements=measured, repair_budget=repair_budget,
                           protected=protected, prohibited_actions=["EXTEND_REPAIR_BUDGET", "REUSE_OLD_PASS"])
        if stage == "usr_repair" or not repair_budget["usr_remaining"]:
            return _result(stage, "BELOW_TARGET", None, "PARK_CANDIDATE",
                           "USR remained below target after its allowed repair package.",
                           first_failed_kpi="USR", measurements=measured, repair_budget=repair_budget,
                           protected=protected)
        return _result(stage, "BELOW_TARGET", None, "RUN_USR_REPAIR",
                       "Attention passed and USR is the first failed KPI.", first_failed_kpi="USR",
                       measurements=measured, repair_budget=repair_budget, protected=protected)
    # v180: the PVR gate applies only where the stage rules carry it (Stage B, C2; legacy pvr_repair rows); never Stage A.
    # v223 (Vincent 2026-10-28 21:46 ICT): no PVR repairs since v221; next_test.py maps RUN_PVR_REPAIR to PVR_MISS (lesson + next source) and
    # counts POS-02 itself (pos02_clusters). completed_pvr_failed_clusters is a legacy input.
    if pvr_gate:
        if pvr is None:
            return _result(stage, "UNSCORED", None, "RESTORE_PROFILE_VISIT_METRIC",
                           "Attention and USR passed but PVR is missing.", missing=["PVR"],
                           measurements=measured, repair_budget=repair_budget)
        if pvr < stage_rules(stage, design).get("pvr", 2.5):
            if stage == "pvr_repair" or not repair_budget["pvr_remaining"]:
                failed_clusters = _integer(_get(metrics, "completed_pvr_failed_clusters")) or 0
                action = "OWNER_REVIEW_REQUIRED" if failed_clusters >= 2 else "PARK_CANDIDATE"
                return _result(stage, "OWNER_REVIEW_REQUIRED" if action == "OWNER_REVIEW_REQUIRED" else "BELOW_TARGET",
                               None, action,
                               "PVR stayed below target (no PVR repair). POS-02 review opens when 2 distinct clusters pass attention + organic US 30%+ with 3,000+ reach and stay under PVR 2.5%.",
                               first_failed_kpi="PVR", measurements=measured, repair_budget=repair_budget,
                               protected=protected)
            reason = "Attention and USR passed; PVR is the first failed KPI (PVR miss: the lesson + the next source, no PVR repair)."
            return _result(stage, "BELOW_TARGET", None, "RUN_PVR_REPAIR", reason, first_failed_kpi="PVR",
                           measurements=measured, repair_budget=repair_budget, protected=protected)

    if qualified is None:
        return _result(stage, "UNSCORED", None, "COMPLETE_EC_QUALIFICATION",
                       "Batch guardrails passed but the qualified-EC count is missing.",
                       missing=["qualified EC count"], measurements=measured, repair_budget=repair_budget)
    if qualified < stage_rules(stage, design).get("qualified_ecs", 2):
        action = "RUN_NEW_STAGE_A_TEST" if stage in {"stage_a", "usr_repair", "pvr_repair"} else "RUN_FRESH_ECS"
        _need = stage_rules(stage, design).get("qualified_ecs", 2)
        _why = (f"The batch did not produce {_need} qualified Execution Concept" + ("s." if _need != 1 else "."))
        if not pvr_gate:
            _per = "; ".join(f"{r['id'].rsplit('-', 1)[-1]} " + ("qualified" if r.get("qualified") else
                             "not strong" if r.get("strong") is False else
                             (f"USR {r['usr']:.1f}%" if r.get("usr") is not None else "USR not measured"))
                             for r in ((measured.get("attention") or {}).get("execution_concepts") or []))
            _why = (f"{qualified} of {stage_rules(stage, design).get('qualified_ecs', 2)} needed ECs qualified (strong + USR >= 30%; "
                    "PVR is not a Stage A KPI)" + (f": {_per}" if _per else "") + ".")
        return _result(stage, "BELOW_TARGET", None, action,
                       _why,
                       first_failed_kpi="REPEATABILITY", measurements=measured,
                       repair_budget=repair_budget, protected=protected)

    if stage == "stage_a":
        return _result(stage, "PASS", "A_PASS", "PRODUCE_FRESH_ECS",
                       f"{qualified} EC" + ("s" if qualified != 1 else "") + " qualified (strong + USR >= 30%; 1 is enough since owner 2026-10-26 18:03 ICT) and the batch passed Attention, USR and reach. PVR is evidence only until Stage B (owner 2026-10-26). "
                       "Start Production on this account; Stage B supplies fresh ECs and remains an optional formal test.",
                       measurements=measured, repair_budget=repair_budget)
    if stage == "stage_b":
        return _result(stage, "PASS", "B_PASS", "PRODUCE_FRESH_ECS",
                       "Fresh EC supply held the confirmed Cluster x Format recipe.",
                       measurements=measured, repair_budget=repair_budget, protected=protected)
    if stage == "usr_repair":
        return _result(stage, "PASS", "A_PASS", "PRODUCE_FRESH_ECS",
                       "The repaired package qualified Stage A; start Production and fresh EC supply.",
                       measurements=measured, repair_budget=repair_budget)
    if stage == "pvr_repair":
        return _result(stage, "PASS", "A_PASS", "PRODUCE_FRESH_ECS",
                       "The repaired package qualified Stage A; start Production and fresh EC supply.",
                       measurements=measured, repair_budget=repair_budget)
    raise AssertionError(f"unhandled stage {stage}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate one Iterative OFM test JSON payload")
    parser.add_argument("payload", help="JSON file containing stage/validation/sample/metrics")
    args = parser.parse_args(argv)
    payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    print(json.dumps(evaluate(payload), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
