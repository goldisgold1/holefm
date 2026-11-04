"""Read-only decision for the seven-day account-wide Formal Repair test.

Input is one dictionary with ``validation``, ``sample`` and ``metrics``:

* ``sample.days`` has one row for each day 1..7. Each row gives ``original`` and
  ``replacement`` counts (``normal`` and ``meaningful_trials``), plus the day's
  ``boost`` (or ``None``). Boosts carry account, reel_id, spend_usd, us_only and
  advantage_plus. ``sample.read_day`` is the day at which the evidence is read.
* ``metrics.original_organic_reels`` contains raw US/total organic reach for
  comparable, unboosted Reels. ``metrics.original_clicks`` contains raw US and
  total tracked clicks. ``metrics.organic_reach_comparison`` contains both
  accounts' seven-day organic US reach and a sourced downstream comparison.
* ``metrics.original_quality`` records sustained subscriber and buyer quality,
  usable buyer quality, and a human-readable evidence reference. Qualitative
  judgments are explicit evidence, not percentages inferred by this module.

This evaluator never publishes, boosts, starts a retest, or modifies account
state. Its result is a decision aid after a complete fixed seven-day window.
"""
from __future__ import annotations

from typing import Any


SCHEMA_VERSION = "formal-repair.v1"
STAGE = "formal_repair"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number != float("inf") and number != float("-inf") else None


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _result(status: str, decision: str | None, action: str, reason: str,
            *, first_failed_kpi: str | None = None, missing: list[str] | None = None,
            evidence: dict | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "stage": STAGE,
        "gate_status": status,
        "evidence_result": decision,
        "next_action": action,
        "first_failed_kpi": first_failed_kpi,
        "reason": reason,
        "missing": missing or [],
        "evidence": evidence or {},
    }


def _count(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number >= 0 and number.is_integer() else None


def _protocol(sample: dict) -> tuple[str | None, list[str], dict]:
    """Validate fixed schedule, keeping incomplete and invalid distinct."""
    read_day = _count(sample.get("read_day"))
    days = sample.get("days")
    if read_day is None:
        return "UNSCORED", ["sample.read_day"], {}
    if read_day > 7 or not isinstance(days, list):
        return "INVALID" if read_day > 7 else "UNSCORED", ["seven-day log"], {}
    by_day: dict[int, dict] = {}
    for row in days:
        if not isinstance(row, dict):
            return "INVALID", ["malformed daily row"], {}
        day = _count(row.get("day"))
        if day is None or day < 1 or day > 7 or day in by_day:
            return "INVALID", ["daily rows must have unique days 1–7"], {}
        by_day[day] = row
    missing_days = [day for day in range(1, 8) if day not in by_day]
    if read_day < 7:
        return "WAIT", [f"Day {day}" for day in missing_days], {"read_day": read_day}
    if missing_days:
        return "UNSCORED", [f"Day {day} activity" for day in missing_days], {"read_day": read_day}

    missing: list[str] = []
    invalid: list[str] = []
    boost_ids: dict[int, str] = {}
    for day in range(1, 8):
        row = by_day[day]
        for account in ("original", "replacement"):
            counts = row.get(account)
            if not isinstance(counts, dict):
                missing.append(f"Day {day} {account} Reel counts")
                continue
            for field, required in (("normal", 2), ("meaningful_trials", 5)):
                count = _count(counts.get(field))
                if count is None:
                    missing.append(f"Day {day} {account} {field}")
                elif count != required:
                    invalid.append(f"Day {day} {account} {field} {count}/{required}")
        boost = row.get("boost")
        if day == 7:
            if boost not in (None, {}):
                invalid.append("Day 7 must be unboosted")
            continue
        if not isinstance(boost, dict):
            missing.append(f"Day {day} boost record")
            continue
        if boost.get("account") != "original":
            invalid.append(f"Day {day} boost must be on original only")
        reel_id = str(boost.get("reel_id") or "").strip()
        if not reel_id:
            missing.append(f"Day {day} boosted Reel ID")
        else:
            boost_ids[day] = reel_id
        spend = _number(boost.get("spend_usd"))
        if spend is None:
            missing.append(f"Day {day} boost spend")
        elif abs(spend - 5.0) > 0.001:
            invalid.append(f"Day {day} boost spend must be $5")
        if _flag(boost.get("us_only")) is None or _flag(boost.get("advantage_plus")) is None:
            missing.append(f"Day {day} boost targeting")
        elif boost["us_only"] is not True or boost["advantage_plus"] is not False:
            invalid.append(f"Day {day} boost targeting must be US-only, Advantage+ off")
    if len(boost_ids) == 6:
        if len({boost_ids[d] for d in (1, 2, 3)}) != 1:
            invalid.append("Days 1–3 must boost Reel A")
        if len({boost_ids[d] for d in (4, 5, 6)}) != 1:
            invalid.append("Days 4–6 must boost Reel B")
        if boost_ids[1] == boost_ids[4]:
            invalid.append("Reel B must differ from Reel A")
    evidence = {"read_day": read_day, "daily_rows": len(by_day),
                "boost_reel_a": boost_ids.get(1), "boost_reel_b": boost_ids.get(4)}
    if invalid:
        return "INVALID", invalid, evidence
    if missing:
        return "UNSCORED", missing, evidence
    return None, [], evidence


def _organic_usr(metrics: dict) -> tuple[dict, list[str], list[str]]:
    rows = metrics.get("original_organic_reels")
    if not isinstance(rows, list):
        return {}, ["original comparable unboosted Reel rows"], []
    selected = [row for row in rows if isinstance(row, dict) and
                row.get("comparable") is True and row.get("boosted") is False]
    if len(selected) < 3:
        return {"comparable_unboosted_reels": len(selected)}, ["at least 3 comparable unboosted Reels"], []
    us_total = 0.0
    reach_total = 0.0
    missing: list[str] = []
    invalid: list[str] = []
    seen: set[str] = set()
    for index, row in enumerate(selected, 1):
        reel_id = str(row.get("reel_id") or "").strip()
        if not reel_id:
            missing.append(f"comparable Reel {index} ID")
        elif reel_id in seen:
            invalid.append(f"duplicate comparable Reel ID {reel_id}")
        else:
            seen.add(reel_id)
        us = _number(row.get("organic_us_reach"))
        reach = _number(row.get("organic_reach"))
        if us is None or reach is None:
            missing.append(f"comparable Reel {index} organic US/total reach")
        elif reach <= 0 or us < 0 or us > reach:
            invalid.append(f"comparable Reel {index} has impossible organic reach counts")
        else:
            us_total += us
            reach_total += reach
    return {"comparable_unboosted_reels": len(selected),
            "organic_us_reach": us_total, "organic_reach": reach_total,
            "organic_usr_pct": round(us_total / reach_total * 100, 4) if reach_total else None}, missing, invalid


def evaluate(payload: dict) -> dict:
    """Apply Formal Repair's Day 7 decision order to a completed evidence packet."""
    if not isinstance(payload, dict):
        raise TypeError("Formal Repair input must be an object")
    validation = payload.get("validation") or {}
    sample = payload.get("sample") or {}
    metrics = payload.get("metrics") or {}
    if not all(isinstance(part, dict) for part in (validation, sample, metrics)):
        raise TypeError("validation, sample and metrics must be objects")
    required_flags = ("previously_qualified_original", "account_wide_decline",
                      "replacement_normal_access", "replacement_trial_access")
    missing = [f"validation.{key}" for key in required_flags if _flag(validation.get(key)) is None]
    if missing:
        return _result("UNSCORED", None, "RESTORE_ELIGIBILITY_EVIDENCE",
                       "Formal Repair eligibility is not established.", missing=missing)
    failed = [key for key in required_flags if validation[key] is False]
    if failed:
        return _result("INVALID", None, "DO_NOT_RUN_FORMAL_REPAIR",
                       "This account pair is not eligible for Formal Repair.",
                       first_failed_kpi="ELIGIBILITY", missing=failed)
    protocol_status, protocol_missing, protocol_evidence = _protocol(sample)
    if protocol_status:
        actions = {"WAIT": "FINISH_FIXED_WEEK", "UNSCORED": "RESTORE_REPAIR_LOG",
                   "INVALID": "RERUN_VALID_REPAIR"}
        return _result(protocol_status, None, actions[protocol_status],
                       "The fixed seven-day comparison is not scoreable yet.",
                       first_failed_kpi="PROTOCOL" if protocol_status == "INVALID" else None,
                       missing=protocol_missing, evidence=protocol_evidence)

    evidence: dict = {"protocol": protocol_evidence}
    restricted = _flag(validation.get("restriction_continues"))
    if restricted is None:
        return _result("UNSCORED", None, "RESTORE_ACCOUNT_STATUS",
                       "Original account restriction status is missing.",
                       missing=["validation.restriction_continues"], evidence=evidence)
    evidence["restriction_continues"] = restricted
    if restricted:
        return _result("BELOW_TARGET", "REPLACE", "REPLACE_ORIGINAL",
                       "Continuing restriction overrides other Day 7 results.",
                       first_failed_kpi="ACCOUNT_RESTRICTION", evidence=evidence)

    comparison = metrics.get("organic_reach_comparison") or {}
    if not isinstance(comparison, dict):
        comparison = {}
    original_us = _number(comparison.get("original_us_reach"))
    replacement_us = _number(comparison.get("replacement_us_reach"))
    if original_us is None or replacement_us is None:
        return _result("UNSCORED", None, "RESTORE_ORGANIC_REACH_COMPARISON",
                       "The replacement override needs both organic US reach counts.",
                       missing=["original and replacement organic US reach"], evidence=evidence)
    if original_us < 0 or replacement_us < 0:
        return _result("INVALID", None, "FIX_ORGANIC_REACH_COUNTS",
                       "Organic reach counts cannot be negative.",
                       first_failed_kpi="ORGANIC_REACH_COMPARISON", evidence=evidence)
    ratio = replacement_us / original_us if original_us > 0 else (float("inf") if replacement_us > 0 else 0.0)
    evidence["organic_reach_comparison"] = {
        "original_us_reach": original_us, "replacement_us_reach": replacement_us,
        "replacement_to_original_ratio": round(ratio, 4) if ratio != float("inf") else None,
    }
    if ratio >= 1.5:
        equal_or_better = _flag(comparison.get("downstream_equal_or_better"))
        source = str(comparison.get("downstream_evidence") or "").strip()
        if equal_or_better is None or not source:
            return _result("UNSCORED", None, "RESTORE_DOWNSTREAM_COMPARISON",
                           "The replacement reach override needs sourced downstream results.",
                           missing=["replacement downstream comparison and evidence"], evidence=evidence)
        evidence["organic_reach_comparison"]["downstream_equal_or_better"] = equal_or_better
        evidence["organic_reach_comparison"]["downstream_evidence"] = source
        if equal_or_better:
            return _result("BELOW_TARGET", "REPLACE", "REPLACE_ORIGINAL",
                           "Replacement cleared the organic reach and downstream override.",
                           first_failed_kpi="REPLACEMENT_ADVANTAGE", evidence=evidence)

    usr, usr_missing, usr_invalid = _organic_usr(metrics)
    evidence["organic_usr"] = usr
    clicks = metrics.get("original_clicks") or {}
    if not isinstance(clicks, dict):
        clicks = {}
    us_clicks = _number(clicks.get("us_tracked_clicks"))
    total_clicks = _number(clicks.get("total_tracked_clicks"))
    if us_clicks is None or total_clicks is None:
        usr_missing.append("original raw US/total tracked clicks")
    elif total_clicks <= 0 or us_clicks < 0 or us_clicks > total_clicks:
        usr_invalid.append("original tracked-click counts are impossible")
    else:
        evidence["us_click_share"] = {
            "us_tracked_clicks": us_clicks, "total_tracked_clicks": total_clicks,
            "pct": round(us_clicks / total_clicks * 100, 4),
        }
    if usr_invalid:
        return _result("INVALID", None, "FIX_ORGANIC_MEASUREMENTS",
                       "Raw organic measurement counts are inconsistent.",
                       first_failed_kpi="RAW_METRICS", missing=usr_invalid, evidence=evidence)
    if usr_missing:
        return _result("UNSCORED", None, "RESTORE_ORGANIC_MEASUREMENTS",
                       "Organic geography and tracked-click share must use raw counts.",
                       missing=usr_missing, evidence=evidence)

    quality = metrics.get("original_quality") or {}
    if not isinstance(quality, dict):
        quality = {}
    source = str(quality.get("evidence") or "").strip()
    sustained_subs = _flag(quality.get("sustained_subscriber_quality"))
    sustained_buyers = _flag(quality.get("sustained_buyer_quality"))
    usable_buyers = _flag(quality.get("usable_buyer_quality"))
    paid_only = _flag(metrics.get("paid_only_improvement"))
    evidence["original_quality"] = {
        "sustained_subscriber_quality": sustained_subs,
        "sustained_buyer_quality": sustained_buyers,
        "usable_buyer_quality": usable_buyers,
        "evidence": source or None,
    }
    evidence["paid_only_improvement"] = paid_only
    missing_quality = []
    if not source or any(flag is None for flag in (sustained_subs, sustained_buyers, usable_buyers)):
        missing_quality.append("sourced subscriber/buyer quality judgment")
    if paid_only is None:
        missing_quality.append("paid-only improvement assessment")
    if paid_only is True and not str(metrics.get("paid_only_evidence") or "").strip():
        missing_quality.append("paid-only improvement evidence")
    if missing_quality:
        return _result("UNSCORED", None, "RESTORE_DOWNSTREAM_EVIDENCE",
                       "A Day 7 account decision needs sourced downstream quality.",
                       missing=missing_quality, evidence=evidence)
    if paid_only:
        evidence["paid_only_evidence"] = str(metrics["paid_only_evidence"]).strip()
        return _result("BELOW_TARGET", "REPLACE", "REPLACE_ORIGINAL",
                       "Observed improvement exists only with paid distribution.",
                       first_failed_kpi="PAID_ONLY_IMPROVEMENT", evidence=evidence)

    usr_pct = usr["organic_usr_pct"]
    click_pct = evidence["us_click_share"]["pct"]
    if usr_pct >= 40 and click_pct >= 40 and sustained_subs and sustained_buyers:
        return _result("PASS", "KEEP", "KEEP_ORIGINAL",
                       "Organic USR, US click share and sustained downstream quality cleared KEEP.",
                       evidence=evidence)
    if usr_pct < 25 or click_pct < 25:
        return _result("BELOW_TARGET", "REPLACE", "REPLACE_ORIGINAL",
                       "At least one organic US measure is below 25%.",
                       first_failed_kpi="ORGANIC_USR" if usr_pct < 25 else "US_CLICK_SHARE",
                       evidence=evidence)
    if (usr_pct < 40 or click_pct < 40) and usable_buyers:
        evidence["focused_retest_options"] = ["culture/persona cues", "replacement"]
        return _result("BELOW_TARGET", "FOCUSED_RETEST", "RUN_FOCUSED_RETEST",
                       "Both US measures are at least 25%, with one below 40% and usable buyer quality.",
                       first_failed_kpi="ORGANIC_USR" if usr_pct < 40 else "US_CLICK_SHARE",
                       evidence=evidence)
    return _result("UNSCORED", None, "OWNER_DECISION_REQUIRED",
                   "This quality/US-metric combination has no explicit master-rule branch.",
                   first_failed_kpi="DOWNSTREAM_QUALITY", evidence=evidence)
