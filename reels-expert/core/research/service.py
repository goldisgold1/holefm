"""Public entry points for research-toolset MCP tools."""
from __future__ import annotations

from . import acquisition, contracts, ids, inspection, privacy, rows, sheets_projection, store


def _invalid_input(tool: str, exc: Exception) -> dict:
    if isinstance(exc, contracts.ResearchContractError):
        code = getattr(exc, "code", "INVALID_INPUT")
    else:
        code = "INVALID_INPUT"
    return contracts.error_envelope(
        tool,
        code,
        str(exc),
        request_id=ids.make_request_id(),
        run_id=ids.make_run_id(),
    )


def _internal_error(tool: str, exc: Exception, *, request_id: str, run_id: str) -> dict:
    """Return a bounded failure envelope without leaking paths, cookies, or tokens."""
    return contracts.error_envelope(
        tool,
        "INTERNAL_ERROR",
        f"{type(exc).__name__}: tool execution failed",
        request_id=request_id,
        run_id=run_id,
    )


def _run_id(payload: dict) -> str:
    return payload.get("run_id") or ids.make_run_id()


def _request_id(payload: dict) -> str:
    return payload.get("request_id") or ids.make_request_id()


# ---------- Public wrappers ---------------------------------------------------

def competitor_profile_get(
    handle_or_url: str,
    force_refresh: bool = False,
    profile_screenshot_count: int = 1,
    grid_screenshot_count: int = 3,
) -> dict:
    try:
        payload = contracts.validate_profile_get_payload(
            {
                "handle_or_url": handle_or_url,
                "force_refresh": force_refresh,
                "profile_screenshot_count": profile_screenshot_count,
                "grid_screenshot_count": grid_screenshot_count,
            }
        )
    except Exception as e:
        return _invalid_input("competitor_profile_get", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    return run_competitor_profile_get(payload)


def competitor_reels_get(
    creator_id: str,
    recent_count: int = 10,
    older_strong_count: int = 3,
    include_carousels: bool = True,
    force_refresh: bool = False,
) -> dict:
    try:
        payload = contracts.validate_reels_get_payload(
            {
                "creator_id": creator_id,
                "recent_count": recent_count,
                "older_strong_count": older_strong_count,
                "include_carousels": include_carousels,
                "force_refresh": force_refresh,
            }
        )
    except Exception as e:
        return _invalid_input("competitor_reels_get", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    return run_competitor_reels_get(payload)


def reel_inspect(
    content_id: str,
    start_time: float | None = None,
    end_time: float | None = None,
    frame_interval: float | None = None,
    dense: bool = False,
    transcribe: bool = False,
    allow_approved_specialist: bool = False,
) -> dict:
    try:
        payload = contracts.validate_reel_inspect_payload(
            {
                "content_id": content_id,
                "start_time": start_time,
                "end_time": end_time,
                "frame_interval": frame_interval,
                "dense": dense,
                "transcribe": transcribe,
                "allow_approved_specialist": allow_approved_specialist,
            }
        )
    except Exception as e:
        return _invalid_input("reel_inspect", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    return run_reel_inspect(payload)


def comment_sample_get(
    creator_id: str,
    content_ids: list[str],
    target_sample_size: int = 30,
    include_public_profile_clues: bool = True,
    force_refresh: bool = False,
) -> dict:
    try:
        payload = contracts.validate_comment_sample_get_payload(
            {
                "creator_id": creator_id,
                "content_ids": content_ids,
                "target_sample_size": target_sample_size,
                "include_public_profile_clues": include_public_profile_clues,
                "force_refresh": force_refresh,
            }
        )
    except Exception as e:
        return _invalid_input("comment_sample_get", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    return run_comment_sample_get(payload)


def competitor_row_save(
    row_id: str | None = None,
    parent_revision_id: str | None = None,
    state: str = "DRAFT",
    source: dict | None = None,
    analysis: dict | None = None,
    evidence: dict | None = None,
    change_note: str | None = None,
) -> dict:
    try:
        payload = contracts.validate_competitor_row_save_payload(
            {
                "row_id": row_id,
                "parent_revision_id": parent_revision_id,
                "state": state,
                "source": source or {},
                "analysis": analysis or {},
                "evidence": evidence or {},
                "change_note": change_note or "",
            }
        )
    except Exception as e:
        return _invalid_input("competitor_row_save", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    payload["actor"] = "codex"
    return run_competitor_row_save(payload)


def research_rows_get(
    approved_only: bool = True,
    creator_ids: list[str] | None = None,
    broad_personas: list[str] | None = None,
    positions: list[str] | None = None,
    reviewed_from: str | None = None,
    reviewed_to: str | None = None,
    include_evidence: bool = False,
    include_history: bool = False,
    limit: int = 100,
) -> dict:
    try:
        payload = contracts.validate_research_rows_get_payload(
            {
                "approved_only": approved_only,
                "creator_ids": creator_ids or [],
                "broad_personas": broad_personas or [],
                "positions": positions or [],
                "reviewed_from": reviewed_from,
                "reviewed_to": reviewed_to,
                "include_evidence": include_evidence,
                "include_history": include_history,
                "limit": limit,
            }
        )
    except Exception as e:
        return _invalid_input("research_rows_get", e)
    payload["request_id"] = ids.make_request_id()
    payload["run_id"] = ids.make_run_id()
    return run_research_rows_get(payload)


# ---------- Tool runs ----------------------------------------------------------

def run_competitor_profile_get(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    handle = contracts.normalize_handle(payload["handle_or_url"])
    try:
        data = acquisition.capture_profile_snapshot(
            handle,
            profile_screenshot_count=payload["profile_screenshot_count"],
            grid_screenshot_count=payload["grid_screenshot_count"],
            force_refresh=payload.get("force_refresh", False),
        )
        data = dict(data)
        data["snapshot_id"] = data.get("snapshot_id") or ids.make_snapshot_id(
            f"profile:{handle}:{run_id}"
        )
        status = data.get("status", "ok")
        missing = data.get("missing") or []
        for field in ("bio", "follower_count", "external_link", "visible_funnel_route"):
            if data.get(field) is None and field == "visible_funnel_route":
                missing.append(contracts.make_missing_entry(field, "not visible in public profile header"))

        store.append_profile_snapshot(
            run_id=run_id,
            request_id=request_id,
            creator_id=f"ig-handle:{handle}",
            status=status,
            data=data,
            missing=missing,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/", "captured_at": contracts.now_iso()}],
        )
        data = dict(data)
        data.pop("missing", None)
        return contracts.result_envelope(
            "competitor_profile_get",
            status,
            data=data,
            request_id=request_id,
            run_id=run_id,
            missing=missing,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/", "captured_at": contracts.now_iso()}],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "competitor_profile_get",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("competitor_profile_get", e, request_id=request_id, run_id=run_id)


def run_competitor_reels_get(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    creator_id = payload["creator_id"]
    handle = contracts.creator_handle_from_id(creator_id)
    try:
        data = acquisition.capture_reels_for_creator(
            creator_id=creator_id,
            recent_count=payload["recent_count"],
            older_strong_count=payload["older_strong_count"],
            include_carousels=bool(payload.get("include_carousels", True)),
            force_refresh=payload.get("force_refresh", False),
        )
        data = dict(data)
        data["snapshot_id"] = data.get("snapshot_id") or ids.make_snapshot_id(
            f"content:{creator_id}:{run_id}"
        )
        status = data.get("status", "ok")
        missing = data.get("missing") or []
        for rec in data.get("content_items", []):
            if rec.get("shares") is None:
                rec.setdefault("missing", [])
                rec["missing"].append(contracts.make_missing_entry("shares", "not exposed on public grid/list UI"))

        store.append_content_sample(
            run_id=run_id,
            request_id=request_id,
            creator_id=f"ig-handle:{handle}",
            status=status,
            data=data,
            missing=missing,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/reels/", "captured_at": contracts.now_iso()}],
        )
        data = dict(data)
        data.pop("missing", None)
        return contracts.result_envelope(
            "competitor_reels_get",
            status,
            data=data,
            request_id=request_id,
            run_id=run_id,
            missing=missing,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/reels/", "captured_at": contracts.now_iso()}],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "competitor_reels_get",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("competitor_reels_get", e, request_id=request_id, run_id=run_id)


def run_reel_inspect(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    content_id = payload["content_id"]
    try:
        item = store.find_content_item(content_id)
        creator_id = item.get("creator_id") if isinstance(item, dict) else None
        inspect_result = inspection.run_reel_inspection(
            content_id=content_id,
            start_time=payload["start_time"],
            end_time=payload["end_time"],
            frame_interval=payload["frame_interval"],
            dense=payload["dense"],
            transcribe=payload["transcribe"],
            allow_approved_specialist=payload["allow_approved_specialist"],
            force_refresh=payload.get("force_refresh", False),
        )
        if not isinstance(inspect_result, tuple):
            data = inspect_result  # legacy compatibility with earlier return shape
            missing = data.get("missing") or []
            warnings = data.get("warnings") or []
        else:
            if len(inspect_result) != 3:
                raise contracts.ResearchContractError("inspection returned unexpected payload shape")
            data, missing, warnings = inspect_result
        if not isinstance(missing, list):
            missing = data.get("missing") or []
        if not isinstance(warnings, list):
            warnings = data.get("warnings", []) or []
        status = "ok" if not missing else "partial"

        store.append_content_inspection(
            run_id=run_id,
            request_id=request_id,
            creator_id=creator_id or "unknown",
            status=status,
            data=data,
            missing=missing,
            warnings=warnings,
            provenance=data.get("provenance") or [],
        )
        clean = dict(data)
        clean.pop("missing", None)
        clean.pop("warnings", None)
        return contracts.result_envelope(
            "reel_inspect",
            status,
            data=clean,
            request_id=request_id,
            run_id=run_id,
            missing=missing,
            warnings=warnings,
            provenance=data.get("provenance") or [],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "reel_inspect",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("reel_inspect", e, request_id=request_id, run_id=run_id)


def run_comment_sample_get(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    creator_id = payload["creator_id"]
    handle = contracts.creator_handle_from_id(creator_id)
    try:
        sampled, missing, warnings = acquisition.capture_comment_samples(
            creator_id=creator_id,
            content_ids=payload["content_ids"],
            target_sample_size=payload["target_sample_size"],
            include_public_profile_clues=payload["include_public_profile_clues"],
            force_refresh=payload.get("force_refresh", False),
        )
        output = []
        for row in sampled.get("comment_samples", []) or []:
            text = row.get("comment_text", "")
            comment = dict(row)
            comment["comment_intent"] = privacy.classify_comment_intent(text)
            comment["anonymous_commenter_id"] = privacy.anonymize_commenter(comment.get("commenter_handle", ""))
            comment["public_language_clues"] = privacy.extract_public_language_clues(text)
            comment["explicit_visible_interests"] = privacy.extract_visible_interests(text)
            comment["explicit_self_stated_location"] = privacy.extract_location_text(text)
            comment["adult_status"] = privacy.infer_adult_status(text)
            comment.setdefault("comment_evidence_id", ids.make_evidence_id(f"{creator_id}:{row.get('content_id', 'unknown')}"))
            comment.setdefault("captured_at", contracts.now_iso())
            comment.pop("commenter_handle", None)
            # A profile URL contains the raw username, so it must never leave or enter the store.
            comment.pop("commenter_profile_url", None)
            output.append(comment)

        sampled = dict(sampled)
        sampled["comment_samples"] = output
        status = "ok" if not missing else "partial"

        store.append_comment_sample(
            run_id=run_id,
            request_id=request_id,
            creator_id=creator_id,
            status=status,
            data=sampled,
            missing=missing,
            warnings=warnings,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/", "captured_at": contracts.now_iso()}],
            count=len(output),
        )
        return contracts.result_envelope(
            "comment_sample_get",
            status,
            data=sampled,
            request_id=request_id,
            run_id=run_id,
            missing=missing,
            warnings=warnings,
            provenance=[{"source": "instagram_public", "url": f"https://www.instagram.com/{handle}/", "captured_at": contracts.now_iso()}],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "comment_sample_get",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("comment_sample_get", e, request_id=request_id, run_id=run_id)


def run_competitor_row_save(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    actor = payload.get("actor", "codex")
    row_id = payload.get("row_id")
    try:
        row_id, revision_id, warnings = rows.prepare_row_revision(
            row_id=row_id,
            parent_revision_id=payload.get("parent_revision_id"),
            state=payload["state"],
            source=payload.get("source") or {},
            analysis=payload["analysis"],
            evidence=payload.get("evidence") or {},
            change_note=payload.get("change_note"),
            actor=actor,
        )

        data = {
            "row_id": row_id,
            "revision_id": revision_id,
            "parent_revision_id": payload.get("parent_revision_id"),
            "state": payload["state"],
            "source": payload["source"],
            "analysis": payload["analysis"],
            "evidence": payload.get("evidence") or {},
            "change_note": payload.get("change_note"),
            "framework_marker": rows.framework_marker(),
        }

        event = store.append_row_revision(
            run_id=run_id,
            request_id=request_id,
            creator_id=data.get("source", {}).get("creator_id") or "unknown",
            status="ok",
            revision_id=revision_id,
            row_id=row_id,
            parent_revision_id=payload.get("parent_revision_id"),
            data=data,
            missing=[],
            warnings=warnings or [],
            provenance=[{"source": "research-tool", "url": "research://competitor_row_save", "captured_at": contracts.now_iso()}],
            actor=actor,
        )
        if event.get("data", {}).get("state") != payload["state"]:
            warnings = (warnings or []) + ["state_rewritten_by_store"]

        sheet_projection, outbox_path = sheets_projection.enqueue_projection(
            data,
            reviewed_at=event.get("created_at"),
        )
        data["sheet_sync"] = {
            "status": "pending_connector_upsert",
            "outbox_file": outbox_path,
            "projection": sheet_projection,
        }

        return contracts.result_envelope(
            "competitor_row_save",
            "ok",
            data=data,
            request_id=request_id,
            run_id=run_id,
            missing=[],
            warnings=warnings or [],
            provenance=[{"source": "research-tool", "url": "research://competitor_row_save", "captured_at": contracts.now_iso()}],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "competitor_row_save",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("competitor_row_save", e, request_id=request_id, run_id=run_id)


def run_research_rows_get(payload: dict) -> dict:
    run_id = _run_id(payload)
    request_id = _request_id(payload)
    try:
        rows_payload = store.get_research_rows(
            approved_only=payload["approved_only"],
            creator_ids=payload["creator_ids"],
            broad_personas=payload["broad_personas"],
            positions=payload["positions"],
            reviewed_from=payload["reviewed_from"],
            reviewed_to=payload["reviewed_to"],
            include_evidence=payload["include_evidence"],
            include_history=payload["include_history"],
            limit=payload["limit"],
        )
        return contracts.result_envelope(
            "research_rows_get",
            "ok",
            data=rows_payload,
            request_id=request_id,
            run_id=run_id,
            missing=[],
            warnings=[],
            provenance=[{"source": "state/research", "url": "state/research/indexes", "captured_at": contracts.now_iso()}],
        )
    except contracts.ResearchContractError as e:
        return contracts.error_envelope(
            "research_rows_get",
            getattr(e, "code", "INVALID_INPUT"),
            str(e),
            request_id=request_id,
            run_id=run_id,
            missing=[contracts.make_missing_entry("input", str(e))],
        )
    except Exception as e:
        return _internal_error("research_rows_get", e, request_id=request_id, run_id=run_id)
