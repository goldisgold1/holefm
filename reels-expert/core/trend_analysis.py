"""Deterministic market-trend analysis over the existing Reel library.

This module never scrapes and never calls a model.  It treats an already-assigned
Strategy Cluster as the semantic label, then measures repetition across independent
creators and time windows.  Uncategorized Reels remain pending for the existing Codex
assignment workflow.  Sounds are grouped only from durable audio IDs/URLs (or a
non-generic saved title); transcript similarity is never presented as sound evidence.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
from typing import Any


MIN_REELS = 3
MIN_CREATORS = 3
ACTIVE_WINDOW_DAYS = 14
_GENERIC_AUDIO = {
    "original audio", "original sound", "audio", "sound", "unknown", "none", "n/a",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _creator(reel: dict) -> str:
    return str(reel.get("creator") or reel.get("handle") or "").strip().lower()


def _posted(reel: dict) -> datetime | None:
    return _parse_date(reel.get("post_date") or reel.get("created_at") or reel.get("posted_at"))


def _counts(rows: list[dict], now: datetime) -> dict[str, int]:
    dated = [(row, _posted(row)) for row in rows]
    dated = [(row, value) for row, value in dated if value is not None and value <= now]
    def within(days: int) -> list[dict]:
        return [row for row, value in dated if value >= now - timedelta(days=days)]
    recent = {days: within(days) for days in (3, 7, 14, 30)}
    recent_7 = len(recent[7])
    recent_14 = len(recent[14])
    return {
        "d3": len(recent[3]), "d7": recent_7, "d14": recent_14,
        "d30": len(recent[30]), "previous_7": max(0, recent_14 - recent_7),
        "creators_d3": len({_creator(row) for row in recent[3] if _creator(row)}),
        "creators_d7": len({_creator(row) for row in recent[7] if _creator(row)}),
        "creators_d14": len({_creator(row) for row in recent[14] if _creator(row)}),
        "creators_d30": len({_creator(row) for row in recent[30] if _creator(row)}),
        "dated": len(dated),
    }


def _status(reels: int, creators: int, counts: dict[str, int]) -> tuple[str, str]:
    if reels < MIN_REELS or creators < MIN_CREATORS:
        return "candidate", f"Needs {max(0, MIN_REELS-reels)} more Reel(s) and {max(0, MIN_CREATORS-creators)} more creator(s)."
    if counts["d14"] < MIN_REELS or counts["creators_d14"] < MIN_CREATORS:
        if counts["d7"] == 0 and counts["previous_7"] > 0:
            return "fading", "The pattern no longer meets the active fourteen-day repetition rule."
        return "historical", "Repeated before, but not across three creators in the latest fourteen days."
    if counts["d7"] == 0:
        return "fading", "No observed use in the latest seven-day window."
    current, previous = counts["d7"], counts["previous_7"]
    if counts["creators_d14"] >= 8 and counts["d14"] >= 8:
        return "saturated", "Repeated broadly across at least eight creators in fourteen days."
    if current >= max(2, previous + 1) and current > previous and counts["creators_d7"] >= 2:
        return "rising", "Latest seven-day use is higher than the preceding seven days."
    if current >= MIN_REELS and counts["creators_d7"] >= MIN_CREATORS and previous == 0:
        return "emerging", "Recently appeared across enough independent creators to qualify."
    return "established", "Evidence threshold is met and repetition remains active."


def _active(counts: dict[str, int]) -> bool:
    return (counts["d14"] >= MIN_REELS and counts["creators_d14"] >= MIN_CREATORS
            and counts["d7"] > 0)


def _format_names(reel: dict) -> list[str]:
    tags = reel.get("format_tags") or {}
    values = tags.get("delivery_format") if isinstance(tags, dict) else None
    if not values:
        values = [reel.get("format") or reel.get("format_type")]
    if not isinstance(values, (list, tuple)):
        values = [values]
    return [str(value).strip() for value in values if str(value or "").strip()]


def _audio(reel: dict) -> dict | None:
    audio_id = next((str(reel.get(key)).strip() for key in
                     ("audio_id", "sound_id", "music_id") if reel.get(key)), "")
    audio_url = next((str(reel.get(key)).strip() for key in
                      ("audio_url", "sound_url", "music_url") if reel.get(key)), "")
    name = next((str(reel.get(key)).strip() for key in
                 ("audio_name", "sound_name", "music_title", "audio_title") if reel.get(key)), "")
    fingerprint = str(reel.get("audio_fingerprint") or "").strip()
    if audio_id:
        key = f"id:{audio_id.lower()}"
    elif fingerprint:
        key = f"fp:{fingerprint.lower()}"
    elif audio_url:
        key = "url:" + audio_url.rstrip("/").lower()
    elif name and name.lower() not in _GENERIC_AUDIO:
        key = "name:" + re.sub(r"\s+", " ", name.lower())
    else:
        return None
    return {"key": key, "audio_id": audio_id or None, "audio_url": audio_url or None,
            "name": name or audio_id or "Saved audio", "fingerprint": fingerprint or None}


def _example(reel: dict) -> dict:
    return {key: deepcopy(reel.get(key)) for key in (
        "content_id", "url", "creator", "handle", "views", "likes", "comments",
        "post_date", "created_at", "poster", "video", "contact_sheet", "what_happens",
        "caption", "normalized_cluster_id", "normalized_cluster",
    ) if reel.get(key) not in (None, "")}


def _carousel_row(record: dict) -> dict:
    """Flatten a saved Carousel Intelligence record for trend counting."""
    source = record.get("source") or {}
    analysis = record.get("analysis") or {}
    cluster = analysis.get("strategy_cluster") or {}
    slides = sorted(record.get("slides") or [], key=lambda row: int(row.get("index") or 0))
    first_slide = slides[0] if slides else {}
    sequence = analysis.get("sequence") or []
    return {
        "content_id": record.get("content_id"),
        "url": source.get("url"),
        "creator": source.get("creator") or source.get("handle") or record.get("creator") or record.get("handle"),
        "handle": source.get("handle") or source.get("creator") or record.get("handle"),
        "post_date": source.get("post_date") or source.get("created_at") or source.get("posted_at"),
        "created_at": source.get("created_at") or record.get("created_at"),
        "poster": first_slide.get("path") or first_slide.get("url"),
        "caption": source.get("caption"),
        "what_happens": (sequence[0] or {}).get("value") if sequence else "",
        "normalized_cluster_id": cluster.get("value"),
        "normalized_cluster": cluster.get("value"),
        "format": (analysis.get("format") or {}).get("value") or "carousel",
        "slide_count": len(slides),
    }


def _ordered_examples(rows: list[dict], limit: int = 6) -> list[dict]:
    ordered = sorted(rows, key=lambda row: (
        _posted(row) or datetime.min.replace(tzinfo=timezone.utc),
        float(row.get("views") or 0),
    ), reverse=True)
    return [_example(row) for row in ordered[:limit]]


def _cluster_trends(dataset: dict, now: datetime) -> list[dict]:
    labels = {str(row.get("id")): str(row.get("label") or row.get("id"))
              for row in dataset.get("clusters", []) if row.get("id")}
    groups: dict[str, list[dict]] = defaultdict(list)
    for reel in dataset.get("reels", []):
        cluster_id = str(reel.get("normalized_cluster_id") or "").strip()
        if cluster_id:
            groups[cluster_id].append(reel)

    result = []
    for cluster_id, rows in groups.items():
        creators = {_creator(row) for row in rows if _creator(row)}
        counts = _counts(rows, now)
        status, reason = _status(len(rows), len(creators), counts)
        formats = Counter(value for row in rows for value in _format_names(row))
        sounds = Counter((audio or {}).get("key") for row in rows if (audio := _audio(row)))
        dates = sorted(value for row in rows if (value := _posted(row)) is not None)
        result.append({
            "cluster_id": cluster_id,
            "label": labels.get(cluster_id) or str(rows[0].get("normalized_cluster") or cluster_id),
            "status": status, "status_reason": reason,
            "reel_count": len(rows), "creator_count": len(creators), "counts": counts,
            "first_seen": _iso(dates[0]) if dates else None,
            "last_seen": _iso(dates[-1]) if dates else None,
            "dominant_formats": [{"name": name, "reels": count}
                                 for name, count in formats.most_common(4)],
            "sound_keys": [{"key": key, "reels": count}
                           for key, count in sounds.most_common(4) if key],
            "examples": _ordered_examples(rows),
            "evidence_ready": _active(counts),
            "evidence_type": "market_hypothesis",
        })
    order = {"rising": 0, "emerging": 1, "established": 2, "saturated": 3,
             "fading": 4, "historical": 5, "candidate": 6}
    result.sort(key=lambda row: (order.get(row["status"], 9), -row["counts"]["d7"],
                                 -row["creator_count"], -row["reel_count"]))
    return result


def _sound_trends(dataset: dict, now: datetime) -> list[dict]:
    grouped: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for reel in dataset.get("reels", []):
        audio = _audio(reel)
        if audio:
            grouped[audio["key"]].append((reel, audio))
    result = []
    for key, pairs in grouped.items():
        rows = [pair[0] for pair in pairs]
        audio = pairs[0][1]
        creators = {_creator(row) for row in rows if _creator(row)}
        counts = _counts(rows, now)
        status, reason = _status(len(rows), len(creators), counts)
        clusters = Counter(str(row.get("normalized_cluster_id") or "unassigned") for row in rows)
        dates = sorted(value for row in rows if (value := _posted(row)) is not None)
        result.append({
            **audio, "status": status, "status_reason": reason,
            "reel_count": len(rows), "creator_count": len(creators), "counts": counts,
            "first_seen": _iso(dates[0]) if dates else None,
            "last_seen": _iso(dates[-1]) if dates else None,
            "clusters": [{"cluster_id": name, "reels": count}
                         for name, count in clusters.most_common(5)],
            "examples": _ordered_examples(rows),
            "evidence_ready": _active(counts),
            "evidence_type": "market_hypothesis",
        })
    order = {"rising": 0, "emerging": 1, "established": 2, "saturated": 3,
             "fading": 4, "historical": 5, "candidate": 6}
    result.sort(key=lambda row: (order.get(row["status"], 9), -row["counts"]["d7"],
                                 -row["creator_count"], -row["reel_count"]))
    return result


def _carousel_trends(records: list[dict], labels: dict[str, str], now: datetime) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        if record.get("status") != "complete" or record.get("evidence_domain") != "carousel":
            continue
        row = _carousel_row(record)
        cluster_id = str(row.get("normalized_cluster_id") or "").strip()
        if cluster_id:
            groups[cluster_id].append(row)
    result = []
    for cluster_id, rows in groups.items():
        creators = {_creator(row) for row in rows if _creator(row)}
        counts = _counts(rows, now)
        status, reason = _status(len(rows), len(creators), counts)
        formats = Counter(value for row in rows for value in _format_names(row))
        dates = sorted(value for row in rows if (value := _posted(row)) is not None)
        result.append({
            "cluster_id": cluster_id, "label": labels.get(cluster_id) or cluster_id,
            "status": status, "status_reason": reason,
            "carousel_count": len(rows), "creator_count": len(creators), "counts": counts,
            "first_seen": _iso(dates[0]) if dates else None,
            "last_seen": _iso(dates[-1]) if dates else None,
            "dominant_formats": [{"name": name, "carousels": count}
                                 for name, count in formats.most_common(4)],
            "examples": _ordered_examples(rows), "evidence_ready": _active(counts),
            "evidence_type": "carousel_market_hypothesis", "evidence_domain": "carousel",
            "reel_cluster_pass_eligible": False,
        })
    order = {"rising": 0, "emerging": 1, "established": 2, "saturated": 3,
             "fading": 4, "historical": 5, "candidate": 6}
    result.sort(key=lambda row: (order.get(row["status"], 9), -row["counts"]["d7"],
                                 -row["creator_count"], -row["carousel_count"]))
    return result


def snapshot(dataset: dict | None = None, *, now: datetime | None = None,
             uncategorized: list[dict] | None = None,
             carousel_records: list[dict] | None = None) -> dict:
    """Return a current view; no writes, scraping, model calls, or OFM promotion."""
    if dataset is None:
        from core import cluster_intelligence
        dataset = cluster_intelligence.dataset()
    now = now or _now()
    cluster_evaluations = _cluster_trends(dataset, now)
    sound_evaluations = _sound_trends(dataset, now)
    if carousel_records is None:
        try:
            from core import carousel_intelligence
            carousel_records = carousel_intelligence.records()
        except Exception:
            carousel_records = []
    try:
        from core import carousel_intelligence
        labels = {str(row.get("id")): str(row.get("label") or row.get("id"))
                  for row in carousel_intelligence.clusters() if row.get("id")}
    except Exception:
        labels = {}
    carousel_evaluations = _carousel_trends(list(carousel_records or []), labels, now)
    # The Trends surface contains detected trends only. Candidate, historical,
    # and fading evidence remains available for audit without being mislabeled.
    cluster_trends = [row for row in cluster_evaluations if row["evidence_ready"]]
    sound_trends = [row for row in sound_evaluations if row["evidence_ready"]]
    carousel_trends = [row for row in carousel_evaluations if row["evidence_ready"]]
    pending = list(uncategorized if uncategorized is not None else dataset.get("unassigned_reels", []))
    return {
        "schema_version": "market-trends.v1", "generated_at": _iso(now),
        "rules": {"minimum_reels": MIN_REELS, "minimum_independent_creators": MIN_CREATORS,
                  "active_window_days": ACTIVE_WINDOW_DAYS, "requires_latest_7_day_use": True,
                  "windows_days": [3, 7, 14, 30]},
        "cluster_trends": cluster_trends, "sound_trends": sound_trends,
        "carousel_trends": carousel_trends,
        "cluster_evaluations": cluster_evaluations, "sound_evaluations": sound_evaluations,
        "carousel_evaluations": carousel_evaluations,
        "uncategorized_count": len(pending),
        "summary": {
            "rising_clusters": sum(row["status"] in {"rising", "emerging"} for row in cluster_trends),
            "confirmed_cluster_patterns": len(cluster_trends),
            "rising_sounds": sum(row["status"] in {"rising", "emerging"} for row in sound_trends),
            "confirmed_sounds": len(sound_trends),
            "audio_coverage_reels": sum(row["reel_count"] for row in sound_trends),
            "rising_carousels": sum(row["status"] in {"rising", "emerging"} for row in carousel_trends),
            "confirmed_carousel_patterns": len(carousel_trends),
        },
        "policy": {
            "cluster_meaning": "Strategy Cluster is Context × Core Tension; Format remains delivery grammar.",
            "market_only": "Trend evidence permits a test; it never awards Cluster PASS, Production, or CORE.",
            "uncategorized": "Codex is used only to suggest an existing or proposed Cluster for uncategorized Reels; operator review remains required.",
            "sounds": "Sounds require saved audio IDs, URLs, fingerprints, or non-generic titles. Transcript similarity is not sound evidence.",
            "carousels": "Carousel trends use the independent Carousel Cluster taxonomy and ordered slide evidence. They cannot inherit or award a Reel Cluster PASS.",
        },
    }
