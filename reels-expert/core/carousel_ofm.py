"""Deterministic, carousel-only Iterative OFM evaluator.

This lane follows the controlling carousel pilot rules and is intentionally
separate from Reel qualification.  A carousel result can never award a Reel
RV, Reel EC, Reel Cluster PASS, or Production protection.

Owner 2026-10-25 (guide section 5, v152): a carousel Test can carry its raw
post rows (metrics.posts, one row per post, each read at 7 days) and the
preceding comparable posts (metrics.baseline_posts); the sample, the frozen
baseline median, Attention, USR, PVR and the diagnostic KPI read are then
computed here instead of being typed in.  Aggregate metrics still work.
"""
from __future__ import annotations

from copy import deepcopy
from statistics import median
from typing import Any


SCHEMA_VERSION = "carousel-ofm.v2"
STAGES = {"baseline", "stage_a", "stage_b", "c1", "c2", "production"}
RULES = {"posts": 9, "read_age_days": 7, "combined_reach": 3000,
         "attention_ratio": 1.5, "usr": 30.0, "pvr": 2.5,
         "read_age_window_days": 1, "usr_min_post_reach": 100}
MUST_STAY_FIXED = ["Position", "model look (USR look store)", "offer", "qualified account",   # F19: the brandcore layer is removed (Vincent Nov 22)
                   "Strategy Cluster", "Carousel Format", "Reel production"]
# Guide section 5 "SCORE + NEXT TEST": diagnostic only, missing counts = N/A, never a gate.
KPI_TARGETS = {"nf_share_pct": (">=", 60.0), "sends_per_1k": (">", 5.0), "saves_per_1k": (">", 10.0),
               "follows_per_visit_pct": ("8-15", (8.0, 15.0))}
# The next version per first failed KPI (V1 -> V2 -> V3 -> V4; skip any unnecessary repair).
NEXT_PACKAGE = {
    "ATTENTION": {"version": "V2", "kind": "fresh ECs, or C1: one cover / presentation treatment",
                  "change": ["H", "Q", "P", "X"],
                  "keep": ["SC", "F", "S", "T", "A", "O", "L", "M", "CTA"],
                  "example": "cover line 'Date night' -> 'Why did he book two tables?'; image and other slides fixed"},
    "USR": {"version": "V3", "kind": "US package (may combine)", "change": ["S", "L", "O", "M"],
            "keep": ["account", "SC", "F", "story meaning"],
            "example": "same story in a US diner, matching outfit, English captions"},
}
# F19 (release4-1202), R-REPAIR "No PVR repair": a PVR miss is a lesson + the next source, never a V4 package.
PVR_LESSON = {"version": None, "kind": "lesson + next source (R-REPAIR: no PVR repair)", "change": [], "keep": [],
              "example": "write the lesson; the next card uses the next source"}


def next_package(kpi: str | None) -> dict | None:
    """The next version for the first failed KPI; PVR (and anything without a package) gets the lesson path."""
    if not kpi:
        return None
    return deepcopy(NEXT_PACKAGE.get(kpi) or PVR_LESSON)


# F19: Stage A and a USR repair are ONE post (R-CAROUSEL-FLOW, Vincent Nov 8 "we only relies on 1 carousels"); a Production
# window is 6 posts (R-CAROUSEL-PROD). No stage given = the old cap (10 = 9 posts + one replacement).
POST_WINDOW = {"stage_a": 1, "usr_repair": 1, "production": 6}
SLIDE_MAP = ["cover", "context", "escalation", "pattern_break", "payoff", "cta (optional)"]


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True", "yes"):
        return True
    if value in (0, "0", "false", "False", "no"):
        return False
    return None


def _result(stage: str, gate_status: str, next_action: str, reason: str,
            *, evidence_result: str | None = None, first_failed_kpi: str | None = None,
            missing: list[str] | None = None, measurements: dict | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION, "evidence_domain": "carousel", "stage": stage,
        "gate_status": gate_status, "evidence_result": evidence_result,
        "next_action": next_action, "first_failed_kpi": first_failed_kpi,
        "next_package": next_package(first_failed_kpi) if gate_status == "BELOW_TARGET" else None,
        "reason": reason, "missing": missing or [], "measurements": measurements or {},
        "required": dict(RULES), "kpi_targets": dict(KPI_TARGETS), "must_stay_fixed": list(MUST_STAY_FIXED),
        "protected_reel_production": True, "reel_cluster_pass_eligible": False,
        "prohibited_actions": ["AWARD_REEL_CLUSTER_PASS", "MIX_WITH_REEL_WINDOW",
                                 "MUTATE_REEL_PRODUCTION_WINNER"],
    }


def _ratio(rows: list[dict], key: str, den_key: str = "reach", scale: float = 1.0):
    """Sum(key) / Sum(den_key) * scale over rows that have both; None (N/A) when any row lacks the count."""
    if not rows or any(_num(r.get(key)) is None or _num(r.get(den_key)) is None for r in rows):
        return None
    den = sum(_num(r.get(den_key)) for r in rows)
    return round(sum(_num(r.get(key)) for r in rows) / den * scale, 4) if den else None


def kpi_read(rows: list[dict]) -> dict:
    """Guide 5 CAROUSEL KPI READ: NF share, sends/1k, saves/1k, follows/visit. Missing counts = N/A."""
    values = {"nf_share_pct": _ratio(rows, "non_follower_reach", scale=100),
              "sends_per_1k": _ratio(rows, "sends", scale=1000),
              "saves_per_1k": _ratio(rows, "saves", scale=1000),
              "follows_per_visit_pct": _ratio(rows, "follows", "profile_visits", scale=100)}
    out = {}
    for key, value in values.items():
        op, target = KPI_TARGETS[key]
        if value is None:
            status = "N/A"
        elif op == ">=":
            status = "AT_TARGET" if value >= target else "BELOW_TARGET"
        elif op == ">":
            status = "AT_TARGET" if value > target else "BELOW_TARGET"
        else:
            status = "AT_TARGET" if target[0] <= value <= target[1] else "BELOW_TARGET" if value < target[0] else "ABOVE_RANGE"
        out[key] = {"value": value, "status": status}
    return out


def _from_posts(stage: str, metrics: dict) -> tuple[dict, dict, list[str]]:
    """Sample + metrics from raw post rows (one row per post; read at 7 days)."""
    rows = [r for r in metrics.get("posts") or [] if isinstance(r, dict)]
    problems = []
    valid = [r for r in rows if _bool(r.get("valid")) is not False and _bool(r.get("organic")) is not False]
    if len(valid) < len(rows):
        problems.append(f"{len(rows) - len(valid)} post(s) invalid or boosted (left out)")
    ages = [_num(r.get("read_age_days")) for r in valid]
    lo, hi = RULES["read_age_days"], RULES["read_age_days"] + RULES["read_age_window_days"]
    equal_age = bool(valid) and all(a is not None and lo <= a <= hi for a in ages)
    reach = [_num(r.get("reach")) for r in valid]
    have_reach = [x for x in reach if x is not None]
    distinct = {str(r.get("ec_id") or r.get("id") or r.get("post_url") or i) for i, r in enumerate(valid)}
    if stage not in ("c1", "c2") and len(distinct) < len(valid):
        problems.append("posts must be distinct ECs (one post = one sample)")
    primary = str(metrics.get("primary_kpi") or "reach").lower()
    key = "views" if primary == "views" else "reach"
    batch = [_num(r.get(key)) for r in valid if _num(r.get(key)) is not None]
    sample = {"posts": min(len(valid), len(distinct)) if stage not in ("c1", "c2") else len(valid),
              "combined_reach": sum(have_reach) if have_reach else None,
              "read_age_days": min(a for a in ages if a is not None) if any(a is not None for a in ages) else None,
              "equal_age_complete": equal_age,
              "sample_complete": len(valid) >= RULES["posts"] and len(have_reach) == len(valid)}
    if not equal_age:
        early = sum(1 for a in ages if a is None or a < lo)
        late = sum(1 for a in ages if a is not None and a > hi)
        if early:
            problems.append(f"{early} post(s) not yet read at 7 days")
        if late:
            problems.append(f"{late} post(s) read after day {hi:g} (re-read at 7 days or the owner accepts the late read)")
    out = {"batch_median_reach": median(batch) if len(batch) == len(valid) and batch else None,
           "primary_kpi": key, "kpi_read": kpi_read(valid)}
    base_rows = metrics.get("baseline_posts")
    if base_rows:
        vals = [_num(b.get(key) if isinstance(b, dict) else b) for b in base_rows]
        vals = [v for v in vals if v is not None]
        if len(vals) >= RULES["posts"]:
            out["frozen_baseline_median_reach"] = median(vals[-RULES["posts"]:])
        else:
            problems.append(f"baseline has {len(vals)} of {RULES['posts']} comparable posts")
    elif _num(metrics.get("frozen_baseline_median_reach")) is not None:
        out["frozen_baseline_median_reach"] = _num(metrics["frozen_baseline_median_reach"])
    # USR: posts under 100 reach have no measurable US% (owner rule; left out, never 0)
    small = RULES["usr_min_post_reach"]
    usr_rows = [r for r in valid if (_num(r.get("reach")) or 0) >= small]
    if usr_rows and all(_num(r.get("us_pct")) is not None for r in usr_rows):
        out["usr_denominator"] = sum(_num(r["reach"]) for r in usr_rows)
        out["usr_numerator"] = round(sum(_num(r["reach"]) * _num(r["us_pct"]) / 100 for r in usr_rows), 4)
    else:
        lacking = sum(1 for r in usr_rows if _num(r.get("us_pct")) is None)
        problems.append(f"{lacking} post(s) lack post-level US reach % (no follower-geography substitution)"
                        if usr_rows else "no post reaches 100 accounts, so US% is not measurable yet")
    if valid and all(_num(r.get("profile_visits")) is not None and _num(r.get("reach")) is not None for r in valid):
        out["pvr_numerator"] = sum(_num(r["profile_visits"]) for r in valid)
        out["pvr_denominator"] = sum(_num(r["reach"]) for r in valid)
    else:
        problems.append("post-attributed profile visits missing on some posts")
    return sample, out, problems


def evaluate(payload: dict) -> dict:
    stage = str(payload.get("stage") or "").strip().lower().replace("-", "_")
    if stage not in STAGES:
        raise ValueError(f"unknown carousel stage: {stage!r}")
    validation = payload.get("validation") or {}
    sample = dict(payload.get("sample") or {})
    metrics = dict(payload.get("metrics") or {})
    notes: list[str] = []
    if metrics.get("posts"):
        sample, derived, notes = _from_posts(stage, metrics)
        metrics = {**{k: v for k, v in metrics.items() if k not in ("usr_numerator", "usr_denominator",
                                                                   "pvr_numerator", "pvr_denominator")}, **derived}
    tracking = _bool(validation.get("tracking_valid"))
    account = _bool(validation.get("account_healthy"))
    fixed = _bool(validation.get("fixed_conditions_valid"))
    if tracking is not True:
        return _result(stage, "UNSCORED", "RESTORE_TRACKING",
                       "Carousel tracking or attribution is missing.", missing=["valid tracking"])
    if account is not True or fixed is not True:
        return _result(stage, "INVALID", "RERUN_VALID_CAROUSEL_BATCH",
                       "Account health and fixed conditions must both be valid.",
                       missing=[name for name, value in (("account health", account),
                                                        ("fixed conditions", fixed)) if value is not True])

    posts = int(_num(sample.get("posts")) or 0)
    combined_reach = _num(sample.get("combined_reach"))
    read_age = _num(sample.get("read_age_days"))
    equal_age = _bool(sample.get("equal_age_complete"))
    complete = _bool(sample.get("sample_complete"))
    measured = {"posts": posts, "combined_reach": combined_reach, "read_age_days": read_age,
                "equal_age_complete": equal_age, "sample_complete": complete}
    if metrics.get("kpi_read"):
        measured["kpi_read"] = metrics["kpi_read"]
    if notes:
        measured["notes"] = notes
    sample_missing = []
    if posts < RULES["posts"]:
        sample_missing.append(f"posts {posts}/{RULES['posts']}")
    if combined_reach is None or combined_reach < RULES["combined_reach"]:
        sample_missing.append(f"combined reach {combined_reach or 0:g}/{RULES['combined_reach']}")
    if read_age is None or read_age < RULES["read_age_days"] or equal_age is not True:
        sample_missing.append("equal-age 7-day read")
    if complete is not True:
        sample_missing.append("declared sample")
    if sample_missing:
        return _result(stage, "WAIT", "FINISH_CAROUSEL_SAMPLE",
                       "The nine-post carousel batch or its 7-day read is incomplete.",
                       missing=sample_missing + [n for n in notes if "7 days" in n or "day " in n], measurements=measured)

    batch_median = _num(metrics.get("batch_median_reach"))
    baseline_median = _num(metrics.get("frozen_baseline_median_reach"))
    if stage == "baseline":
        if batch_median is None or batch_median <= 0:
            return _result(stage, "UNSCORED", "RESTORE_CAROUSEL_REACH_ROWS",
                           "The first nine posts can establish a baseline only from raw post reach.",
                           missing=["batch median reach"], measurements=measured)
        measured["frozen_baseline_median_reach"] = batch_median
        # never a PASS: the first nine posts cannot be compared with themselves
        return _result(stage, "BASELINE", "RUN_CAROUSEL_STAGE_A",
                       "The first valid nine-post window establishes the frozen carousel baseline; it is not a win.",
                       evidence_result="CAROUSEL_BASELINE", measurements=measured)
    if baseline_median is None or baseline_median <= 0 or batch_median is None:
        return _result(stage, "UNSCORED", "RESTORE_FROZEN_CAROUSEL_BASELINE",
                       "Attention requires a separate frozen baseline (median of the preceding 9 comparable carousels) "
                       "and raw batch post reach.",
                       missing=[n for n, v in (("frozen baseline median reach", baseline_median),
                                               ("batch median reach", batch_median)) if v in (None, 0)] +
                       [n for n in notes if "baseline" in n], measurements=measured)
    attention_ratio = round(batch_median / baseline_median, 4)
    measured.update({"frozen_baseline_median_reach": baseline_median, "batch_median_reach": batch_median,
                     "attention_ratio": attention_ratio})
    package_kpi = str(metrics.get("package_kpi") or "").upper() or None  # the KPI this version repairs
    if attention_ratio < RULES["attention_ratio"]:
        if package_kpi in ("USR", "PVR"):
            return _result(stage, "BELOW_TARGET", "REJECT_CAROUSEL_PACKAGE",
                           f"The {package_kpi} package broke Attention (an earlier KPI): reject or revise it; keep the old evidence.",
                           evidence_result="CAROUSEL_ONLY", first_failed_kpi="ATTENTION", measurements=measured)
        return _result(stage, "BELOW_TARGET", "RUN_FRESH_CAROUSEL_ECS_OR_C1",
                       "Carousel Attention is the first failed KPI.", evidence_result="CAROUSEL_ONLY",
                       first_failed_kpi="ATTENTION", measurements=measured)

    usr_num = _num(metrics.get("usr_numerator"))
    usr_den = _num(metrics.get("usr_denominator"))
    if usr_num is None or not usr_den:
        return _result(stage, "UNSCORED", "RESTORE_POST_US_REACH",
                       "Attention passed; USR needs post-level US reach % on every post (follower geography never substitutes).",
                       missing=[n for n in notes if "US" in n] or ["USR numerator / denominator"], measurements=measured)
    usr = round(usr_num / usr_den * 100, 4)
    measured.update({"usr_numerator": usr_num, "usr_denominator": usr_den, "usr": usr})
    if usr < RULES["usr"]:
        if package_kpi == "PVR":
            return _result(stage, "BELOW_TARGET", "REJECT_CAROUSEL_PACKAGE",
                           "The PVR package broke USR (an earlier KPI): reject or revise it; keep the successful US cues.",
                           evidence_result="CAROUSEL_ONLY", first_failed_kpi="USR", measurements=measured)
        return _result(stage, "BELOW_TARGET", "RUN_CAROUSEL_USR_REPAIR",
                       "Carousel Attention passed and USR is the first failed KPI: test one declared US package "
                       "(Situation, Language, Outfit, Music); keep account, cluster and Format fixed.",
                       evidence_result="CAROUSEL_ONLY", first_failed_kpi="USR", measurements=measured)

    pvr_num = _num(metrics.get("pvr_numerator"))
    pvr_den = _num(metrics.get("pvr_denominator"))
    if pvr_num is None or not pvr_den:
        return _result(stage, "UNSCORED", "RESTORE_RAW_CAROUSEL_KPI_COUNTS",
                       "Attention and USR passed; PVR needs post-attributed profile visits on every post.",
                       missing=["PVR numerator / denominator"], measurements=measured)
    pvr = round(pvr_num / pvr_den * 100, 4)
    measured.update({"pvr_numerator": pvr_num, "pvr_denominator": pvr_den, "pvr": pvr})
    if pvr < RULES["pvr"]:
        return _result(stage, "BELOW_TARGET", "RUN_CAROUSEL_PVR_REPAIR",
                       "Carousel Attention and USR passed; PVR is the first failed KPI: test one declared "
                       "personality / curiosity / CTA package and keep the successful US cues.",
                       evidence_result="CAROUSEL_ONLY", first_failed_kpi="PVR", measurements=measured)
    action = ("RUN_CAROUSEL_FACTORY" if stage in {"stage_b", "production"}
              else "RECORD_CAROUSEL_STAGE_B_CRITERIA")
    return _result(stage, "PASS", action,
                   "The carousel lane cleared Attention, USR and PVR: keep the recipe and test fresh ECs for repeatability. "
                   "It remains carousel-only evidence.",
                   evidence_result="CAROUSEL_LANE_SIGNAL", measurements=measured)


POST_COUNTS = ("reach", "views", "non_follower_reach", "sends", "saves", "profile_visits", "follows")
POST_FIELDS = {"id", "ec_id", "post_url", "posted_at", "read_at", "read_age_days", "us_pct", "organic", "valid",
               "note", *POST_COUNTS}


def _instant(value: Any):
    from datetime import datetime, timezone
    t = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def normalize_post(row: dict) -> dict:
    """One carousel post row (one post = one sample), as the dashboard and the connector save it. Counts are raw
    Insights numbers at the 7-day read; read_age_days comes from posted_at / read_at when both are given."""
    if not isinstance(row, dict):
        raise ValueError("post must be an object")
    extra = set(row) - POST_FIELDS
    if extra:
        raise ValueError("unknown carousel post fields: " + ", ".join(sorted(extra)) + " (no Reel watch / skip fields)")
    out = {k: v for k, v in row.items() if v not in (None, "")}
    if not (out.get("ec_id") and (out.get("post_url") or out.get("id"))):
        raise ValueError("a post needs its EC id and its post link (or id)")
    out["id"] = str(out.get("id") or out["post_url"]).strip()
    for key in POST_COUNTS:
        if key in out:
            value = _num(out[key])
            if value is None or value < 0:
                raise ValueError(f"{key} must be a count of 0 or more")
            out[key] = value
    if "us_pct" in out:
        value = _num(out["us_pct"])
        if value is None or not 0 <= value <= 100:
            raise ValueError("us_pct is the post's reached-audience US % (0-100)")
        out["us_pct"] = value
    if out.get("posted_at") and out.get("read_at"):
        age = (_instant(out["read_at"]) - _instant(out["posted_at"])).total_seconds() / 86400
        if age < 0:
            raise ValueError("a read cannot precede the post")
        out["read_age_days"] = round(age, 2)
    elif "read_age_days" in out:
        out["read_age_days"] = _num(out["read_age_days"])
    for key in ("organic", "valid"):
        if key in out and _bool(out[key]) is None:
            raise ValueError(key + " must be true or false")
        if key in out:
            out[key] = _bool(out[key])
    if out.get("reach") is not None and out.get("non_follower_reach", 0) > out["reach"]:
        raise ValueError("non-follower reach cannot exceed reach")
    return out


def apply_post(metrics: dict | None, row: dict | None = None, *, remove_id: str | None = None,
               baseline_posts: list | None = None, primary_kpi: str | None = None,
               package_kpi: str | None = None, stage: str | None = None) -> dict:
    """Return a copy of a carousel Test's ofm_metrics with one post upserted (by id) or removed, and optionally the
    frozen baseline posts (preceding 9 comparable carousels), the declared primary KPI and the repaired KPI set."""
    out = dict(metrics or {})
    posts = [dict(p) for p in out.get("posts") or []]
    if remove_id:
        if not any(p.get("id") == remove_id for p in posts):
            raise ValueError("post not found on this Test")
        posts = [p for p in posts if p.get("id") != remove_id]
    if row is not None:
        new = normalize_post(row)
        old = next((p for p in posts if p.get("id") == new["id"]), None)
        if old:
            posts[posts.index(old)] = {**old, **new}
        else:
            win = POST_WINDOW.get(str(stage or "").strip().lower().replace("-", "_")) if stage else None
            if win is not None and len(posts) >= win:
                raise ValueError("a carousel Test is one post (R-CAROUSEL-FLOW); a Production window is 6 posts (R-CAROUSEL-PROD):"
                                 f" this {stage} Test already has {len(posts)}")
            if win is None and len(posts) >= 10:
                raise ValueError("a carousel batch has 9 posts (10 at most with a replacement)")
            posts.append(new)
    out["posts"] = posts
    if baseline_posts is not None:
        vals = [_num(v.get("reach") if isinstance(v, dict) else v) for v in baseline_posts]
        if any(v is None or v < 0 for v in vals):
            raise ValueError("baseline_posts are the preceding comparable carousels' reach (or views) at 7 days")
        out["baseline_posts"] = vals
    if primary_kpi is not None:
        if primary_kpi not in ("reach", "views"):
            raise ValueError("primary_kpi is reach (default) or views, declared before the batch")
        out["primary_kpi"] = primary_kpi
    if package_kpi is not None:
        if package_kpi not in ("", "USR", "PVR"):
            raise ValueError("package_kpi is USR (V3 US package), PVR (V4 package) or empty")
        out["package_kpi"] = package_kpi or None
    return out


def generation_blueprint(stage: str = "stage_a") -> dict:
    stage = str(stage or "").strip().lower().replace("-", "_")
    if stage not in STAGES:
        raise ValueError(f"unknown carousel stage: {stage!r}")
    if stage in {"baseline", "stage_a", "stage_b", "production"}:
        slots = [{"carousel_execution_concept_slot": f"CEC-{n}",
                  "carousel_variant_slot": f"CRV-{n}-1"} for n in range(1, 10)]
    else:
        slots = [{"matched_story_slot": f"CAROUSEL-STORY-{n}",
                  "treatment_axis": "one_declared_cover_or_presentation_axis"} for n in range(1, 10)]
    return {"schema_version": "carousel-generation-blueprint.v1", "stage": stage,
            "slots": slots, "slot_count": len(slots), "one_post_is_one_sample": True,
            "slide_map": list(SLIDE_MAP), "slides": "4-6 strong images; combine roles for four; no filler",
            "posting": "default 3 posts/week, unboosted; read each post at 7 days",
            "reel_cluster_pass_eligible": False, "must_stay_fixed": list(MUST_STAY_FIXED)}
