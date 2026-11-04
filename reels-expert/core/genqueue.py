"""
Generation queue — the Create tab's staging and immutable-plan engine. The operator builds a batch,
Codex completes Reel DNA and production requirements in chat, and ``production_router`` resolves the
engine/method. Paid execution remains behind approval of the exact plan digest.

Queue item shape (state.gen_queue.json):
  {id, ref_url, handle, format, poster, lane, tweak, status, output, error, when}
  status: queued -> resolving -> ready -> generating -> done | error | needs_adspower | submitted

run() resolves the driving video (local, or yt-dlp download), classifies it if the lane is 'auto',
then calls pipeline.recreate() with force_lane, and records the finished file.
"""
from __future__ import annotations
import argparse, hashlib, json, re, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import state as S
import production_router as PR
import brand_assets as BA
import storyboard_pipeline as SB
import reel_lineage as RL
import business_state as BS

ROOT = Path(__file__).resolve().parent.parent

# lane options the UI offers (value -> label)
LANES = [
    {"value": "auto", "label": "Auto (let the router pick)"},
    {"value": "kling_mc", "label": "Kling Motion Control (recreate exact motion)"},
    {"value": "seedance", "label": "Seedance 2.0 via Kie (complex / storyboard)"},
    {"value": "kling_web", "label": "Legacy Kling web selection"},
    {"value": "carousel", "label": "Carousel (static slides)"},
    {"value": "kling3", "label": "Kling 3.0 generation (no Motion Control)"},
    {"value": "wan3", "label": "WAN 3.0 via Kie (skits / volume talking heads)"},
    {"value": "scail2", "label": "AIO SCAIL-2 (dancing)"},
]

INTENTS = [
    {"value": "direct_copy", "label": "Direct Copy"},
    {"value": "remix", "label": "Remix"},
    {"value": "original_creative", "label": "Original Creative"},
]

METHODS = [
    {"value": "auto", "label": "Decide with Codex"},
    {"value": "driving_video", "label": "Driving Video"},
    {"value": "first_frame", "label": "First Frame"},
    {"value": "storyboard", "label": "Storyboard"},
    {"value": "direct_prompt", "label": "Direct Prompt"},
    {"value": "references", "label": "Reference Assets"},
]

VIDEO_INPUT_MODES = [
    {"value": "auto", "label": "Auto — route default"},
    {"value": "without_video", "label": "Without video — first frame / storyboard"},
    {"value": "with_video", "label": "With video — stronger motion fidelity"},
]

CONTENT_TYPES = [
    {"value": "reel", "label": "Video Reel"},
    {"value": "carousel", "label": "Carousel"},
]

DNA_FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")

APPROVAL_STATUSES = {"awaiting_approval", "approved"}
RUNNABLE_STATUSES = {"approved", "error", "needs_adspower", "needs_review", "needs_executor"}
# Seedance and WAN storyboard packages dispatch through Kie only after the immutable plan contains a
# validated provider handoff. Direct-reference Kie methods remain blocked until RA-03 is confirmed.
KIE_STORYBOARD_LANES = {"seedance", "wan3"}
DISPATCH_SUPPORTED = {"kling_mc", "kling_web", "carousel", "kling3", *KIE_STORYBOARD_LANES}


def _identity() -> str:
    return C.get("kling.motion_control.character_reference", "assets/refs/scarlett_ref.jpg")


def _code(url: str) -> str | None:
    m = re.search(r"/(reel|p|tv)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(2) if m else None


def _handle(url: str) -> str | None:
    m = re.search(r"instagram\.com/([^/]+)/(reel|p|tv)/", str(url or ""))
    return m.group(1) if m else None


def add_from_url(url: str, lane: str = "auto", tweak: str = "") -> dict:
    """Queue a reel from a pasted competitor LINK. The video is resolved (downloaded + classified) at
    run time — this just records the intent so the UI shows it instantly."""
    url = (url or "").strip()
    if "instagram.com" not in url and "/reel/" not in url:
        raise ValueError("paste a full Instagram reel URL")
    h = _handle(url)
    poster = ""
    # if we already scanned this reel, borrow its format + poster
    fmt = None
    for f in S.get_formats().get("formats", []):
        for e in f.get("outlier_examples", []):
            if _code(e.get("url") or "") and _code(e.get("url")) == _code(url):
                fmt = e.get("format_type")
                import board_data
                poster = board_data._reel_card(e).get("poster") or ""
                h = (e.get("handle") or h or "").lstrip("@")
                break
    return S.add_gen_item({"ref_url": url, "handle": (h or "").lstrip("@"), "format": fmt,
                           "poster": poster, "lane": lane, "tweak": tweak,
                           "instructions": tweak, "source": "link"})


def add_from_scanned(reel_url: str, lane: str = "auto", tweak: str = "") -> dict:
    """Queue a reel already in the scanned landscape (format + poster known)."""
    import board_data
    for f in S.get_formats().get("formats", []):
        for e in f.get("outlier_examples", []):
            if (e.get("url") or "") == reel_url or _code(e.get("url") or "") == _code(reel_url):
                card = board_data._reel_card(e)
                return S.add_gen_item({"ref_url": e.get("url"), "handle": (e.get("handle") or "").lstrip("@"),
                                       "format": e.get("format_type"), "poster": card.get("poster") or "",
                                       "lane": lane, "tweak": tweak, "instructions": tweak,
                                       "source": "scanner"})
    raise ValueError("reel not found in the scanned landscape")


def add_manual(source_video: str | None = None, reference_assets: list[dict] | None = None,
               lane: str = "auto", instructions: str = "", fmt: str | None = None) -> dict:
    """Queue an uploaded driving Reel or a creative job with uploaded image/audio references."""
    refs = [r for r in (reference_assets or []) if isinstance(r, dict) and r.get("url")]
    if not source_video and not refs:
        raise ValueError("upload a driving Reel or at least one reference asset")
    if not source_video and not instructions.strip():
        raise ValueError("image-only/creative jobs need instructions")
    return S.add_gen_item({"ref_url": source_video or "", "source_video": source_video,
                           "reference_assets": refs, "handle": "", "format": fmt,
                           "poster": next((r.get("url") for r in refs if str(r.get("mime", "")).startswith("image/")), ""),
                           "lane": lane, "tweak": instructions, "instructions": instructions,
                           "source": "upload"})


def character_profiles() -> list[dict]:
    """Small queue-facing character registry. Never expose private file contents or credentials."""
    rows = []
    for avatar in (C.get("refpic.avatars", []) or []):
        if isinstance(avatar, dict) and avatar.get("id"):
            rows.append({"id": str(avatar["id"]), "name": str(avatar.get("name") or avatar["id"])})
    for core in BA.registry().get("cores") or []:
        cid = str(core.get("character_id") or core.get("id") or "")
        if cid and not any(row["id"] == cid for row in rows):
            rows.append({"id": cid, "name": str(core.get("character_id") or core.get("id")),
                         "brand_core_id": core.get("id"), "identity_version": core.get("identity_version")})
    if not rows:
        rows.append({"id": "default", "name": "Default configured character"})
    return rows


def _slides_for(item: dict) -> list[str]:
    """Slide images for a static post = the frames the scanner captured for that code."""
    h, code = (item.get("handle") or "").lstrip("@"), _code(item.get("ref_url") or "")
    if not (h and code):
        return []
    d = ROOT / "competitors" / h / "frames"
    return [str(p) for p in sorted(d.glob(f"{code}_*.jpg"))] if d.exists() else []


def _resolve_video(item: dict, log=lambda m: None) -> str | None:
    """Get a local driving-video path for the item — reuse a downloaded one, else yt-dlp it."""
    uploaded = item.get("source_video")
    if uploaded:
        p = Path(str(uploaded))
        if p.is_file():
            return str(p)
        name = str(uploaded).split("/api/kie/assets/")[-1].split("?", 1)[0]
        if name and Path(name).name == name:
            local = (ROOT / "uploads" / "kie" / name).resolve()
            if str(local).startswith(str((ROOT / "uploads" / "kie").resolve())) and local.is_file():
                return str(local)
    h, url = item.get("handle") or "", item.get("ref_url") or ""
    code = _code(url)
    if not code:
        return None
    # already on disk?
    if h:
        p = ROOT / "competitors" / h / "videos" / f"{code}.mp4"
        if p.exists():
            return str(p)
    # download via yt-dlp + the cached IG cookies
    import browser_scan as B
    out = ROOT / "competitors" / (h or "_queue") / "videos" / f"{code}.mp4"
    return B.ytdlp_download("https://www.instagram.com" + (url if url.startswith("/") else "/" + url.split("instagram.com/")[-1]),
                            str(out), log=log) if not url.startswith("http") else B.ytdlp_download(url, str(out), log=log)


def _auto_lane(item: dict) -> tuple[str, str]:
    """Resolve the current operator presets through the deterministic method router."""
    route = PR.route_job({**item, "character_profile": item.get("character_profile") or "default"})
    return route["engine"], route["reason"]


def _iterative_gate(item: dict) -> dict | None:
    """Attach the authoritative test state to test-bound generation jobs."""
    test_id = item.get("test_id")
    if not test_id:
        return None
    try:
        import funnels as F
        camp = S.get_campaign(str(test_id))
        if not camp:
            return {"gate_status": "INVALID", "next_action": "RESTORE_TEST_RECORD",
                    "reason": f"The bound Iterative OFM test {test_id} was not found."}
        return F.evaluate_campaign(camp)
    except Exception as exc:
        return {"gate_status": "INVALID", "next_action": "FIX_TEST_STATE",
                "reason": str(exc)}


def _lineage_manifest(item: dict) -> dict:
    """Freeze pre-publication lineage in the plan; the published URL is bound later."""
    camp = S.get_campaign(str(item.get("test_id"))) if item.get("test_id") else None
    cluster = item.get("strategy_cluster") or (camp or {}).get("strategy_cluster") or {}
    fmt = item.get("format_id") or item.get("format") or (camp or {}).get("format") or {}
    position = item.get("position_id") or (camp or {}).get("position") or (camp or {}).get("position_id")
    brand_core = item.get("brand_core_id") or (camp or {}).get("brand_core") or (camp or {}).get("brand_core_id")

    def ident(value):
        if isinstance(value, dict):
            value = value.get("id") or value.get("key") or value.get("name") or value.get("label")
        return str(value or "").strip() or None

    manifest = {
        "schema_version": RL.SCHEMA_VERSION,
        "evidence_domain": item.get("evidence_domain") or (camp or {}).get("evidence_domain") or "reel",
        "profile_id": item.get("profile_id") or (camp or {}).get("profile_id"),
        "test_id": item.get("test_id"),
        "test_version": (camp or {}).get("test_version") or (camp or {}).get("ofm_version"),
        "position_id": ident(position), "brand_core_id": ident(brand_core),
        "strategy_cluster_id": ident(cluster), "format_id": ident(fmt),
        "execution_concept_id": item.get("execution_concept_id"),
        "reel_variant_id": item.get("reel_variant_id"),
        "queue_item_id": item.get("id"),
        "creative_revision": (item.get("ec_packet") or {}).get("creative_revision"),
        "creative_digest": (item.get("ec_packet") or {}).get("creative_digest"),
    }
    missing = [field for field in RL.REQUIRED_FIELDS if not manifest.get(field)]
    manifest["status"] = "ready_to_bind" if not missing else "incomplete"
    manifest["missing"] = missing
    return manifest


def _plan_item(item: dict) -> dict:
    packet = item.get("ec_packet") or {}
    if item.get("execution_concept_id") and item.get("test_id"):
        if not packet or packet.get("ec_id") != item.get("execution_concept_id") or packet.get("rv_id") != item.get("reel_variant_id") or packet.get("test_id") != item.get("test_id"):
            raise ValueError("linked EC production needs its saved creative version; queue it from Work")
        try:
            from . import reel_workspace as RW
        except ImportError:
            import reel_workspace as RW
        content = packet.get("creative") or {}
        if RW.creative_digest(content) != packet.get("creative_digest"):
            raise ValueError("queued EC creative snapshot no longer matches its digest")
        expected = RW.queue_fields(content, packet)
        for field in ("script_beats", "dialogue_plan", "production_choices", "generation_prompt",
                      "instructions", "character_profile", "outfit_instruction", "background_instruction",
                      "language_instruction", "music_instruction", "cta_instruction", "value_drop",
                      "source_video", "ref_url"):
            if item.get(field) != expected.get(field):
                raise ValueError(f"queued EC {field} changed; create a reviewed creative version")
        if item.get("format") != content.get("format") or (item.get("reel_dna") or {}) != (content.get("dna") or {}):
            raise ValueError("queued EC Format or anatomy changed; create a reviewed creative version")
        if item.get("ofm_stage") in {"account_qualification", "stage_a"} and item.get("intent") != "direct_copy":
            raise ValueError("Qualification and Stage A source copies must keep their declared intent")
    production_route = PR.route_job({**item, "character_profile": item.get("character_profile") or (None if packet else "default")})
    storyboard_plan = None
    if production_route.get("method") in {"seedance_storyboard", "wan_storyboard"}:
        package = item.get("storyboard_package")
        if not package and item.get("storyboard_package_id"):
            package = SB.get_package(str(item["storyboard_package_id"]))
        if not package:
            storyboard_plan = {
                "status": "missing", "errors": ["approved storyboard package is required"],
                "warnings": [], "package_id": item.get("storyboard_package_id"),
                "handoff": None,
            }
        else:
            package = json.loads(json.dumps(package))
            if package.get("engine") == "unassigned" and production_route.get("policy") != "auto":
                package["engine"] = production_route["engine"]
                package["route_status"] = "operator_selected"
            mismatch = (package.get("engine") not in {"unassigned", production_route["engine"]})
            base = SB.validate_package(package)
            handoff_validation = SB.validate_package(package, for_handoff=True)
            errors = list(base["errors"])
            if mismatch:
                errors.append("storyboard package engine conflicts with the selected production engine")
            if packet and (package.get("execution_concept_id") != packet.get("ec_id") or
                           package.get("creative_digest") != packet.get("creative_digest")):
                errors.append("storyboard package must name this EC and its saved creative digest")
            handoff = None
            if not errors and handoff_validation["valid"]:
                try:
                    handoff = SB.compile_handoff(package)
                except ValueError as exc:
                    errors.append(str(exc))
            ready = bool(handoff and handoff.get("ready_to_submit"))
            storyboard_plan = {
                "status": "ready" if ready else "review_required" if not errors else "invalid",
                "errors": errors or handoff_validation["errors"],
                "warnings": list(dict.fromkeys(base["warnings"] + handoff_validation["warnings"])),
                "package_id": package.get("id"), "digest": package.get("digest"),
                "panel_count": len(package.get("panels") or []), "handoff": handoff,
            }
    item_for_assets = dict(item)
    if storyboard_plan and storyboard_plan.get("package_id"):
        package = item.get("storyboard_package") or SB.get_package(str(storyboard_plan["package_id"])) or {}
        image_url = ((package.get("storyboard_image") or {}).get("url"))
        if image_url:
            item_for_assets["storyboard"] = image_url
        if not item_for_assets.get("identity_images"):
            item_for_assets["identity_images"] = [row.get("url") for row in
                                                   (package.get("identity_references") or [])
                                                   if row.get("url")]
    asset_plan = BA.resolve_assets(item_for_assets, production_route)
    lane, reason = production_route["engine"], production_route["reason"]
    instructions = str(item.get("instructions") or item.get("tweak") or "").strip()
    generation_prompt = str(item.get("generation_prompt") or instructions).strip()
    negative_prompt = str(item.get("negative_prompt") or "").strip()
    outfit = item.get("outfit_reference") or item.get("outfit_instruction")
    image_steps = list(production_route.get("preproduction") or ["faceswap_api", "image_qa"])
    settings = dict(production_route.get("settings") or {})
    image_cost = 0.08 * (1 + (1 if outfit else 0))
    max_attempts = int(C.get("refpic.max_attempts", 4) or 4)
    video_cost = 4.0 if lane == "seedance" else (0.0 if lane.startswith("kling") else None)
    estimated = round(image_cost + video_cost, 2) if video_cost is not None else None
    maximum = round(image_cost * max_attempts + video_cost, 2) if video_cost is not None else None
    raw_dna = item.get("reel_dna") or {}
    if not isinstance(raw_dna, dict):
        raw_dna = {}
    ofm_gate = _iterative_gate(item)
    creative_permission = BS.creative_permission(ofm_gate) if ofm_gate else {
        "allowed": True, "code": "UNTETHERED_CREATIVE"}
    current_action = str((ofm_gate or {}).get("next_action") or "").strip()
    planned_action = str(item.get("ofm_action") or current_action or "").strip()
    action_fresh = not ofm_gate or bool(planned_action and planned_action == current_action)
    if ofm_gate and not action_fresh:
        creative_permission = {"allowed": False, "code": "STALE_OFM_ACTION",
                               "ofm_action": current_action,
                               "reason": "The test state changed after this item was queued; replan it against the current next action."}
    gate_blocks = not bool(creative_permission.get("allowed"))
    return {
        "id": item["id"], "ref_url": item.get("ref_url"), "handle": item.get("handle"),
        "content_type": item.get("content_type") or "reel",
        "evidence_domain": item.get("evidence_domain") or "reel",
        "batch_name": item.get("batch_name") or "",
        "intent": item.get("intent") or "direct_copy",
        "method": item.get("method") or "auto",
        "video_input_mode": item.get("video_input_mode") or "auto",
        "resolved_method": production_route.get("method"),
        "character_profile": item.get("character_profile") or (None if packet else "default"),
        "engine_policy": item.get("engine_policy") or "preferred",
        "format": item.get("format"),
        "requested_lane": item.get("engine_preference") or item.get("lane", "auto"),
        "resolved_lane": lane, "route_reason": reason, "instructions": instructions,
        "production_route": production_route,
        "asset_plan": asset_plan,
        "storyboard_plan": storyboard_plan,
        "iterative_context": {
            "test_id": item.get("test_id"), "stage": item.get("ofm_stage"),
            "position_id": item.get("position_id"), "brand_core_id": item.get("brand_core_id"),
            "format_id": item.get("format_id") or item.get("format"),
            "execution_concept_id": item.get("execution_concept_id"),
            "reel_variant_id": item.get("reel_variant_id"),
            "gate": ofm_gate,
            "ofm_action": planned_action or None,
            "creative_permission": creative_permission,
        },
        "lineage_manifest": _lineage_manifest(item),
        "ec_packet": packet or None,
        "script_beats": item.get("script_beats") or [],
        "dialogue_plan": item.get("dialogue_plan") or {},
        "production_choices": item.get("production_choices") or {},
        "value_drop": item.get("value_drop"),
        "generation_prompt": generation_prompt, "negative_prompt": negative_prompt,
        "analysis_summary": str(item.get("analysis_summary") or "").strip(),
        "source_roles": item.get("source_roles") or [],
        "strategy_cluster": item.get("strategy_cluster"),
        "dna_mode": item.get("dna_mode") or "none",
        # Reel DNA is job-specific. Never auto-copy the cluster-level DNA into this field.
        "reel_dna": {k: str(raw_dna.get(k) or "").strip() for k in DNA_FIELDS},
        "source_video": item.get("source_video"),
        "source_asset": item.get("source_asset"),
        "reference_assets": item.get("reference_assets") or [],
        "outfit_reference": item.get("outfit_reference"),
        "outfit_instruction": item.get("outfit_instruction"),
        "setting_reference": item.get("setting_reference"),
        "background_instruction": item.get("background_instruction"),
        "image_steps": image_steps, "settings": settings,
        "estimated_cost_usd": estimated,
        "max_cost_usd": maximum,
        "cost_note": "estimate" if estimated is not None else "provider price not configured",
        "dispatch_supported": (lane in DISPATCH_SUPPORTED and
                               (lane not in KIE_STORYBOARD_LANES or bool(
                                   storyboard_plan and storyboard_plan.get("status") == "ready" and
                                   (storyboard_plan.get("handoff") or {}).get("ready_to_submit"))) and
                               not production_route.get("missing_inputs") and
                               not production_route.get("route_audit") and
                               asset_plan.get("status") == "ready" and
                               (not packet or bool((asset_plan.get("resolved") or {}).get("identity"))) and
                               (storyboard_plan is None or storyboard_plan.get("status") == "ready") and
                               not gate_blocks),
    }


def _digest(jobs: list[dict]) -> str:
    raw = json.dumps(jobs, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_plan(ids: list[str] | None = None) -> dict:
    """Create and persist an immutable, approval-required snapshot. Makes no provider calls."""
    items = S.get_gen_queue()
    selected = [i for i in items if (not ids or i.get("id") in ids) and i.get("status") not in ("done", "generating", "resolving")]
    if not selected:
        raise ValueError("no queued items available to plan")
    jobs = [_plan_item(i) for i in selected]
    digest = _digest(jobs)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    pid = time.strftime("plan-%Y%m%d-%H%M%S-") + digest[:8]
    known = [j["estimated_cost_usd"] for j in jobs if j["estimated_cost_usd"] is not None]
    maximum = [j["max_cost_usd"] for j in jobs if j["max_cost_usd"] is not None]
    plan = {"id": pid, "digest": digest, "status": "awaiting_approval", "created_at": stamp,
            "jobs": jobs, "job_ids": [j["id"] for j in jobs],
            "estimated_known_usd": round(sum(known), 2),
            "max_known_usd": round(sum(maximum), 2),
            "unknown_cost_jobs": sum(1 for j in jobs if j["estimated_cost_usd"] is None),
            "dispatch_blocked_jobs": [j["id"] for j in jobs if not j["dispatch_supported"]]}
    S.save_gen_plan(plan)
    for j in jobs:
        S.update_gen_item(j["id"], {"status": "awaiting_approval", "plan_id": pid,
                          "plan_digest": digest, "planned_route": j["resolved_lane"],
                          "estimated_cost_usd": j["estimated_cost_usd"], "when": stamp})
    return plan


def latest_plan() -> dict | None:
    return next((p for p in reversed(S.get_gen_plans()) if p.get("status") in ("awaiting_approval", "approved", "running")), None)


def edit_item(gid: str, patch: dict) -> dict | None:
    """Edit planning inputs and invalidate any previous approval."""
    safe = {k: v for k, v in patch.items() if k in {
        "lane", "format", "instructions", "tweak", "outfit_reference", "outfit_instruction",
        "first_frame", "storyboard", "audio_reference", "identity_images", "reference_assets",
        "storyboard_package_id", "storyboard_package",
        "generation_prompt", "negative_prompt", "analysis_summary", "source_roles", "settings_overrides",
        "intent", "method", "video_input_mode", "engine_preference", "engine_policy", "character_profile", "batch_name",
        "strategy_cluster", "strategy_cluster_note", "dna_mode", "reel_dna", "source_asset",
        "content_type", "evidence_domain",
        "test_id", "ofm_stage", "profile_id", "position_id", "brand_core_id", "format_id",
        "execution_concept_id", "reel_variant_id", "scene_count", "characters",
        "multi_character", "complex_action", "complexity", "exact_motion_needed",
        "motion_is_point", "volume_priority", "background_instruction", "setting_reference", "needs_captions",
        "asset_requirements", "asset_selections", "required_reference_roles",
    }}
    if "instructions" in safe:
        safe["tweak"] = safe["instructions"]
    safe.update({"status": "queued", "plan_id": None, "plan_digest": None,
                 "approved_plan_id": None, "approved_digest": None,
                 "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return S.update_gen_item(gid, safe)


def approve_plan(plan_id: str, digest: str, actor: str = "operator") -> dict:
    """Approve exactly one immutable snapshot. Any queue edit makes the digest stale."""
    plan = S.get_gen_plan(plan_id)
    if not plan:
        raise ValueError("plan not found")
    if digest != plan.get("digest"):
        raise ValueError("approval digest does not match the displayed plan")
    by_id = {i["id"]: i for i in S.get_gen_queue()}
    if any(jid not in by_id for jid in plan.get("job_ids", [])):
        raise ValueError("queue changed: one or more planned items were removed; create a new plan")
    current_jobs = [_plan_item(by_id[jid]) for jid in plan["job_ids"]]
    if _digest(current_jobs) != plan.get("digest"):
        S.update_gen_plan(plan_id, {"status": "stale"})
        raise ValueError("queue inputs changed after planning; create and approve a new plan")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    plan = S.update_gen_plan(plan_id, {"status": "approved", "approved_at": stamp,
                                      "approved_by": actor}) or plan
    for jid in plan["job_ids"]:
        S.update_gen_item(jid, {"status": "approved", "approved_plan_id": plan_id,
                                "approved_digest": digest, "when": stamp})
    return plan


def _approval_for(item: dict, plan_id: str | None = None) -> dict | None:
    pid = plan_id or item.get("approved_plan_id")
    plan = S.get_gen_plan(pid) if pid else None
    if not plan or plan.get("status") not in ("approved", "running"):
        return None
    if item.get("id") not in plan.get("job_ids", []):
        return None
    if item.get("approved_digest") != plan.get("digest"):
        return None
    return plan


def _planned_identity(planned: dict) -> str:
    """Use the asset reviewed in the approved plan for linked ECs."""
    if not planned.get("ec_packet"):
        return _identity()
    assets = ((planned.get("asset_plan") or {}).get("resolved") or {}).get("identity") or []
    selected = next((str(row.get("path") or row.get("url") or "") for row in assets
                     if row.get("path") or row.get("url")), "")
    if not selected:
        raise ValueError("approved EC plan has no selected identity asset")
    return selected


def run(gid: str, plan_id: str | None = None, log=print) -> dict:
    """Generate ONE queued reel: resolve its video, classify if the lane is 'auto', route (or force the
    chosen lane), generate + finish, and record the output. Updates the queue item's status."""
    items = {i["id"]: i for i in S.get_gen_queue()}
    item = items.get(gid)
    if not item:
        return {"error": "queue item not found"}
    approved_plan = _approval_for(item, plan_id)
    if not approved_plan:
        S.update_gen_item(gid, {"status": "awaiting_approval",
                                "error": "create and approve an exact batch plan before generation"})
        return {"status": "awaiting_approval", "error": "exact plan approval required"}
    planned = next((j for j in approved_plan.get("jobs", []) if j.get("id") == gid), None) or {}
    if planned.get("ec_packet"):
        packet = planned["ec_packet"]
        if (item.get("ec_packet") != packet or
                item.get("execution_concept_id") != packet.get("ec_id") or
                item.get("reel_variant_id") != packet.get("rv_id")):
            S.update_gen_item(gid, {"status": "needs_review", "error": "linked creative changed after approval"})
            return {"status": "needs_review", "error": "linked creative changed after approval"}
    planned_context = planned.get("iterative_context") or {}
    if planned_context.get("test_id"):
        current_gate = _iterative_gate(item)
        current_permission = BS.creative_permission(current_gate)
        frozen_action = str(planned_context.get("ofm_action") or "").strip()
        current_action = str((current_gate or {}).get("next_action") or "").strip()
        if (not current_permission.get("allowed") or not frozen_action or
                frozen_action != current_action):
            message = (current_permission.get("reason") or
                       "The Iterative OFM state changed after plan approval; create a fresh plan.")
            S.update_gen_item(gid, {"status": "needs_review", "error": message})
            return {"status": "stale_ofm_state", "error": message,
                    "frozen_action": frozen_action, "current_action": current_action,
                    "creative_permission": current_permission}
    if not planned.get("dispatch_supported", False):
        production_route = planned.get("production_route") or {}
        if production_route.get("route_audit"):
            message = "production route needs operator audit or an explicit engine selection"
        elif production_route.get("missing_inputs"):
            message = "production route is missing required inputs"
        else:
            message = f"{planned.get('resolved_lane')} is planned but its provider executor is not installed"
        S.update_gen_item(gid, {"status": "needs_executor",
                                "error": message})
        return {"status": "needs_executor", "error": message}
    S.update_gen_item(gid, {"status": "resolving"})
    lane = planned.get("resolved_lane") or item.get("lane") or "auto"
    fmt = planned.get("format")
    try:
        if lane in KIE_STORYBOARD_LANES:
            storyboard_plan = planned.get("storyboard_plan") or {}
            handoff = storyboard_plan.get("handoff") or {}
            if not handoff.get("ready_to_submit"):
                raise ValueError("approved Kie storyboard handoff is missing from the immutable plan")
            from clients.kie_client import KieClient
            S.update_gen_item(gid, {"status": "generating", "lane_used": lane})
            submitted = KieClient().create_task(
                handoff.get("input") or {}, model=handoff.get("model"))
            task_id = submitted["task_id"]
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
            safe_submission = {key: value for key, value in submitted.items() if key != "raw"}
            S.update_gen_item(gid, {
                "status": "submitted", "output": None, "lane_used": lane,
                "provider": "kie", "provider_model": handoff.get("model"),
                "provider_task_id": task_id, "work_id": task_id,
                "storyboard_package_id": storyboard_plan.get("package_id"),
                "lineage_manifest": planned.get("lineage_manifest"), "error": None, "when": stamp,
            })
            S.append_history({
                "type": "generation_submission", "provider": "kie", "engine": lane,
                "model": handoff.get("model"), "task_id": task_id,
                "queue_item_id": gid, "plan_id": approved_plan.get("id"),
                "storyboard_package_id": storyboard_plan.get("package_id"),
                "lineage_manifest": planned.get("lineage_manifest"), "when": stamp,
            })
            return {"ok": True, "status": "submitted", "task_id": task_id,
                    "provider": "kie", "model": handoff.get("model"),
                    "submission": safe_submission}
        # carousel lane (or a static-image post): there IS no video — the slides are the scanned frames
        if lane == "carousel" or fmt == "static_image":
            slides = _slides_for(planned)
            if not slides:
                S.update_gen_item(gid, {"status": "error",
                                        "error": "no slide images captured for this post — re-scan the account first"})
                return {"error": "no slides"}
            S.update_gen_item(gid, {"status": "generating"})
            import pipeline
            job = {"id": f"gen_{gid}_{int(time.time())}", "ref_video": "", "ref_id": planned.get("ref_url"),
                   "identity_img": _planned_identity(planned), "tweak": planned.get("generation_prompt") or planned.get("instructions", ""), "slides": slides,
                   "caption": planned.get("generation_prompt") or planned.get("instructions", ""), "spec": {"format": "static_image"},
                   "script_beats": planned.get("script_beats"), "dialogue_plan": planned.get("dialogue_plan"),
                   "force_lane": "carousel"}
            plan = pipeline.recreate(job, dry_run=False)
            st = plan.get("status")
            final = (plan.get("outputs") or {}).get("carousel")
            newstatus = {"done": "done", "partial": "done", "error": "error"}.get(st, st or "done")
            S.update_gen_item(gid, {"status": newstatus, "output": final, "lane_used": "carousel",
                                    "lineage_manifest": planned.get("lineage_manifest"),
                                    "error": plan.get("error"), "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
            S.append_history({"type": "generation_lineage", "job_id": job["id"],
                              "queue_item_id": gid, "plan_id": approved_plan.get("id"),
                              "output": final, "lineage_manifest": planned.get("lineage_manifest"),
                              "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
            return {"ok": st in ("done", "partial"), "status": newstatus, "final": final, "plan": plan}
        vid = _resolve_video(planned, log=log)
        if not vid:
            S.update_gen_item(gid, {"status": "error", "error": "could not resolve/download the reel video"})
            return {"error": "no video"}
        # classify for routing when the operator left it on Auto and we don't know the format
        if lane == "auto" and not fmt:
            try:
                import study
                spec = study.analyze_reel_structured(vid, extract_8_frames=False)
                fmt = spec.get("format_guess")
                S.update_gen_item(gid, {"format": fmt})
            except Exception:
                fmt = fmt or "thirst_trap"
        S.update_gen_item(gid, {"status": "generating"})
        import pipeline
        job = {"id": f"gen_{gid}_{int(time.time())}", "ref_video": vid, "ref_id": planned.get("ref_url"),
               "identity_img": _planned_identity(planned), "tweak": planned.get("generation_prompt") or planned.get("instructions", ""),
               "script_beats": planned.get("script_beats"), "dialogue_plan": planned.get("dialogue_plan"),
               "production_choices": planned.get("production_choices"), "value_drop": planned.get("value_drop"),
               "spec": {"format": fmt or "thirst_trap"},
               "force_lane": None if lane == "auto" else lane}
        plan = pipeline.recreate(job, dry_run=False)
        st = plan.get("status")
        final = (plan.get("outputs") or {}).get("final") or (plan.get("outputs") or {}).get("carousel")
        newstatus = {"done": "done", "partial": "done", "submitted": "submitted",
                     "human_handoff": "needs_review", "error": "error"}.get(st, st or "done")
        S.update_gen_item(gid, {"status": newstatus, "output": final, "lane_used": plan.get("lane"),
                                "lineage_manifest": planned.get("lineage_manifest"),
                                "work_id": plan.get("work_id"), "element": plan.get("element"),   # audit: work_id was dropped here
                                "error": plan.get("error"), "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
        S.append_history({"type": "generation_lineage", "job_id": job["id"],
                          "queue_item_id": gid, "plan_id": approved_plan.get("id"),
                          "output": final, "lineage_manifest": planned.get("lineage_manifest"),
                          "when": time.strftime("%Y-%m-%dT%H:%M:%S")})
        if newstatus == "done" and final and item.get("execution_concept_id") and item.get("reel_variant_id"):
            # This runs after the generation result is saved. A workspace outage
            # cannot erase a completed Reel or turn the provider result into an error.
            try:
                try:
                    from . import reel_workspace as RW
                except ImportError:
                    import reel_workspace as RW
                linked = RW.sync_completed_queue_item(next(
                    (row for row in S.get_gen_queue() if row.get("id") == gid), {}))
                if linked.get("saved"):
                    S.update_gen_item(gid, {"workspace_sync_pending": False,
                                            "workspace_sync_error": None,
                                            "workspace_revision": linked.get("revision")})
                else:
                    S.update_gen_item(gid, {"workspace_sync_pending": True,
                                            "workspace_sync_error": linked.get("reason")})
            except Exception as workspace_error:
                S.update_gen_item(gid, {"workspace_sync_pending": True,
                                        "workspace_sync_error": str(workspace_error)[:200]})
        return {"ok": st in ("done", "partial", "submitted"), "status": newstatus, "final": final, "plan": plan}
    except Exception as e:
        # a missing AdsPower profile is the common Kling MC blocker — say so clearly
        msg = str(e)[:200]
        status = "needs_adspower" if ("adspower" in msg.lower() or "cdp" in msg.lower() or "profile" in msg.lower()) else "error"
        S.update_gen_item(gid, {"status": status, "error": msg})
        return {"error": msg, "status": status}


_FMT_WORDS = {
    "thirst trap": "thirst_trap", "thirst traps": "thirst_trap", "thirsttrap": "thirst_trap",
    "talking head": "talking_head", "talking heads": "talking_head",
    "dancing": "dancing", "dance": "dancing", "viral": "viral", "carousel": "static_image",
    "caption": "captioned_movement", "cta": "cta_virality",
}
_LANE_WORDS = {"kling mc": "kling_mc", "motion control": "kling_mc", "seedance": "seedance",
               "kling web": "kling_web", "carousel": "carousel", "auto": "auto"}


def ai_command(message: str) -> dict:
    """Natural-language -> queued generations (the Create 'Talk to the AI' mode). Understands:
      - any pasted reel URLs -> queue each
      - 'N <format>[s] from [top] competitors' -> queue the top-N scanned reels of that format
      - a lane phrase ('with kling mc', 'as seedance', 'carousel') -> assign that lane to what it queues
    Returns {reply, added, note}. Deliberately simple + deterministic (no model call)."""
    import board_data
    msg = (message or "").strip()
    low = msg.lower()
    lane = next((v for k, v in _LANE_WORDS.items() if k in low), "auto")
    added = []
    # 1) explicit URLs
    for url in re.findall(r"https?://[^\s]+instagram\.com/[^\s]+", msg):
        try:
            added.append(add_from_url(url, lane))
        except Exception:
            pass
    # 2) "N <format>" from the scanner
    if not added:
        m = re.search(r"(\d+)\s+([a-z ]+?)(?:\s+(?:from|of|competitor|reel|please|now)|$)", low)
        fmt = None
        for w, f in _FMT_WORDS.items():
            if w in low:
                fmt = f; break
        n = int(m.group(1)) if m else (3 if fmt else 0)
        if fmt and n:
            mk = board_data.market()
            want = {"thirst_trap": "Thirst Trap", "talking_head": "Talking Head", "dancing": "Dancing",
                    "viral": "Viral", "captioned_movement": "Captioned Movement",
                    "static_image": "Static Image", "cta_virality": "Talking Head"}.get(fmt, "")
            bucket = next((b for b in mk.get("formats", []) if b["name"] == want), None)
            picks = sorted((bucket or {}).get("embeds", []), key=lambda e: e.get("multiplier") or 0, reverse=True)[:n]
            for e in picks:
                try:
                    added.append(add_from_scanned(e.get("reel_url") or e.get("url"), lane))
                except Exception:
                    pass
    if added:
        ll = "" if lane == "auto" else f" on the {lane} lane"
        return {"reply": f"Staged {len(added)} Reel brief(s){ll}. Develop and confirm them with Codex before planning or generation.",
                "added": [a.get("id") for a in added]}
    return {"reply": "I didn't catch a reel to queue. Try: paste a reel link, or say "
                     "\"queue 3 thirst traps from competitors\" / \"3 talking heads with kling mc\".", "added": []}


def _cap_lane(lane: str) -> str:
    return {"seedance": "seedance_api", "carousel": "faceswap_api",
            "wan3": "wan3_api", "scail2": "scail2_api"}.get(lane, lane)


def run_approved(plan_id: str, dry_run: bool = False, log=print) -> dict:
    """Run one approved batch in parallel, with per-lane caps. Resumable by queue item status."""
    plan = S.get_gen_plan(plan_id)
    if not plan or plan.get("status") != "approved":
        raise ValueError("plan must be approved before it can run")
    if dry_run:
        return {"status": "dry_run", "plan_id": plan_id,
                "would_run": [{"id": j["id"], "lane": j["resolved_lane"],
                               "dispatch_supported": j["dispatch_supported"]} for j in plan["jobs"]]}
    S.update_gen_plan(plan_id, {"status": "running", "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    import genpool, threading
    semaphores = {}
    for j in plan["jobs"]:
        key = _cap_lane(j["resolved_lane"])
        semaphores.setdefault(key, threading.Semaphore(genpool.lane_cap(key)))

    def worker(j: dict):
        key = _cap_lane(j["resolved_lane"])
        with semaphores[key]:
            return {"gid": j["id"], **run(j["id"], plan_id=plan_id, log=log)}

    results = []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(plan["jobs"])))) as pool:
        futures = {pool.submit(worker, j): j for j in plan["jobs"]}
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:
                results.append({"gid": futures[fut]["id"], "status": "error", "error": str(exc)[:200]})
    ok = sum(1 for r in results if r.get("status") in ("done", "submitted"))
    blocked = sum(1 for r in results if r.get("status") == "needs_executor")
    final_status = "completed" if ok == len(results) else ("partial" if ok else "needs_review")
    S.update_gen_plan(plan_id, {"status": final_status, "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                "results": results, "completed": ok, "blocked": blocked})
    return {"status": final_status, "plan_id": plan_id, "completed": ok,
            "blocked": blocked, "results": results}


def run_all(plan_id: str | None = None, log=print) -> list:
    if not plan_id:
        return [{"status": "awaiting_approval", "error": "approved plan_id required"}]
    return run_approved(plan_id, log=log).get("results", [])


def _cli(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m core.genqueue")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("list")
    q = sub.add_parser("plan"); q.add_argument("ids", nargs="*")
    q = sub.add_parser("edit")
    q.add_argument("id")
    q.add_argument("--instructions")
    q.add_argument("--prompt-file")
    q.add_argument("--negative-prompt-file")
    q.add_argument("--analysis-file")
    q.add_argument("--settings-json")
    q.add_argument("--patch-file")
    q = sub.add_parser("approve"); q.add_argument("plan_id"); q.add_argument("digest")
    q = sub.add_parser("run-approved"); q.add_argument("plan_id"); q.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "list":
        out = {"items": S.get_gen_queue(), "latest_plan": latest_plan()}
    elif a.cmd == "plan":
        out = create_plan(a.ids or None)
    elif a.cmd == "edit":
        patch = {}
        if a.patch_file:
            patch.update(json.loads(Path(a.patch_file).read_text(encoding="utf-8")))
        if a.instructions is not None:
            patch["instructions"] = a.instructions
        for arg_name, field in (("prompt_file", "generation_prompt"),
                                ("negative_prompt_file", "negative_prompt"),
                                ("analysis_file", "analysis_summary")):
            path = getattr(a, arg_name)
            if path:
                patch[field] = Path(path).read_text(encoding="utf-8")
        if a.settings_json:
            patch["settings_overrides"] = json.loads(a.settings_json)
            if not isinstance(patch["settings_overrides"], dict):
                raise ValueError("--settings-json must decode to an object")
        if not patch:
            raise ValueError("provide at least one edit field")
        out = edit_item(a.id, patch)
        if not out:
            raise ValueError("queue item not found")
    elif a.cmd == "approve":
        out = approve_plan(a.plan_id, a.digest, actor="operator")
    else:
        out = run_approved(a.plan_id, dry_run=a.dry_run)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
