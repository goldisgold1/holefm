"""
A5 /study + A6 format clustering + A9 selection gate.

Default ingestion is deliberately MANUAL-FIRST: every newly scraped outlier is stored in the
``Uncategorized`` bucket with its metrics and saved media, without calling Gemini or another model.
The operator assigns its category from the dashboard. Legacy Gemini analysis remains available only
when an explicit Codex skill call passes ``use_gemini=True``.

Clustering (A6) is signature-based + explainable: each reel gets a skeleton signature
{hook_type, beat_count_bucket, camera, has_text, loopable}; a format is a centroid signature.
A reel joins an existing format when signature similarity >= threshold, else opens a new format.
Codex can override/merge semantically when running the `/study` workflow.
"""
from __future__ import annotations
import json, re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import state as S
import finish as F
import culture as CULT
import niche as NICHE

ROOT = Path(__file__).resolve().parent.parent

def _parse_spec(raw) -> dict:
    """Parse a Gemini analysis response into a DICT no matter what shape came back: a JSON object,
    a JSON ARRAY wrapping the object, or a TRUNCATED response (the combined schema can overflow the
    token cap and cut off mid-JSON). For the truncated case we SALVAGE the classification fields by
    regex — the early fields (summary/format/is_talking) are intact — so a talking head never gets
    dumped into 'other' just because the tail of the JSON didn't finish."""
    import json as _json, re as _re
    try:
        obj = _json.loads(raw)
        if isinstance(obj, list):
            obj = next((x for x in obj if isinstance(x, dict)), None)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    txt = str(raw)

    def _g(key, pat):
        m = _re.search(r'"' + key + r'"\s*:\s*' + pat, txt)
        return m.group(1) if m else None

    fmt = _g("format_guess", r'"([a-z_]+)"') or _g("format", r'"([a-z_]+)"')
    if fmt:                                   # salvage a truncated-but-usable response
        talk = _g("is_talking", r'(true|false)')
        text = _g("on_screen_text", r'(true|false)')
        ch = _g("characters", r'(\d+)')
        uf = _g("us_fit", r'(\d+)') or _g("us_fit_score", r'(\d+)')
        return {"summary": _g("summary", r'"([^"]{0,200})"') or txt[:200],
                "format_guess": fmt,
                "is_talking": (talk == "true") if talk else None,
                "on_screen_text": (text == "true") if text else None,
                "characters": int(ch) if ch else None,
                "us_fit": int(uf) if uf else None,
                "hook_type": "other", "beat_count": 1, "camera": "mixed",
                "has_text_overlay": bool(text == "true"), "loopable": False, "_salvaged": True}
    return {"summary": txt[:200], "format_guess": "other", "hook_type": "other",
            "beat_count": 1, "camera": "mixed", "has_text_overlay": False, "loopable": False}


ANALYSIS_SCHEMA_HINT = """Return STRICT JSON only:
{
 "summary":"one line",
 "is_talking": true|false,   // is the model SPEAKING to camera (mouth moving / her own voice narrating)? NOT just on-screen text.
 "on_screen_text": true|false,  // is there STATIC caption text the viewer READS (a written hook/story) while she moves or poses?
 "characters": <int number of DISTINCT people on screen>,   // 1 = single subject; >=2 (or a POV partner) = multi-character
 "format_guess":"talking_head|cta_virality|dancing|thirst_trap|captioned_movement|static_image|viral|other",
 // OPERATOR TAXONOMY (be strict):
 //  'viral'            = a MULTI-SCENE / multi-story reel (>=3 shots, a narrative, POV, or 2+ characters). Only this is Seedance.
 //  'dancing'          = any dancing.
 //  'talking_head'     = she is SPEAKING to camera (is_talking true) with a STATIC background.
 //  'cta_virality'     = a talking_head VARIATION where she asks the viewer to like/comment/follow/DM.
 //  'thirst_trap'      = a SINGLE girl just doing something / posing / moving (no talking), driven by the video ref.
 //  'captioned_movement' = video with STATIC captions + light movement (she is NOT speaking) — "caption post + simple motion".
 //  'static_image'     = a static photo (little/no motion) with captions — a carousel/photo, NOT a video.
 //  Do NOT label a single-subject reel 'viral'. 'viral' REQUIRES multiple scenes/story/characters.
 "pillar":"lifestyle|fashion|personality|teaser",
 // CONTENT PILLAR (SFW grid mix — targets lifestyle 30% / fashion 25% / personality 25% / teaser 20%):
 //  'lifestyle'   = day-in-the-life, apartment, travel, cooking — grounds her in physical reality.
 //  'fashion'     = outfit transitions, styling, makeup — showcases aesthetics while fully SFW.
 //  'personality' = trending audio, lip-sync, relatable humor — cultural competence, approachable.
 //  'teaser'      = conversion content: implied intimacy / curiosity-gap hook that bridges to the paid page.
 "hook_type":"text_bait|reveal|question|shock|pov|aesthetic|other",
 "hook_style":"pattern_interrupt|bold_claim|relatable|other",
 "scroll_stop_reason":"first 3s: what makes someone STOP scrolling (the emotion/curiosity)",
 "cta":"what the reel asks the viewer to do, or '' if none",
 "beat_count": <int number of distinct shots>,
 "pacing":"slow|medium|fast",
 "camera":"static|handheld|pan|zoom|cuts|mixed",
 "has_text_overlay": true|false,
 "loopable": true|false,
 "duration_seconds": <number>,
 "why_it_works":"one line",
 "seedance_notes":"one line"
}"""


# ---------- structured Gemini analysis ----------
def analyze_reel_structured(video_path: str, extract_8_frames: bool = True) -> dict:
    from gemini_client import GeminiClient
    g = GeminiClient(model=C.get("gemini.model", "gemini-3.1-pro-preview"))
    uploaded = g.upload_video(video_path)
    prompt = ("Analyze this reel for a recreation pipeline. Describe the story, shots, hook, camera, "
              "and pacing. Then output the classification.\n\n"
              "CLASSIFY DECISIVELY — the #1 mistake is calling a talking reel a thirst trap:\n"
              "- LISTEN to the audio and watch her mouth. If she is SPEAKING / narrating / lip-syncing to "
              "her own voice (even a car selfie, even if she's attractive, even with a low-cut top) it is a "
              "'talking_head' — NOT a thirst_trap. If that speech asks for a like/comment/follow/DM it is "
              "'cta_virality'. Speech-style on-screen captions (sentences, questions, 'the top comment says', "
              "reaction text) are strong evidence she is talking.\n"
              "- 'thirst_trap' = she does NOT speak — she poses / shows an outfit / walks, body-focused.\n"
              "- 'captioned_movement' = static caption she reads/points to, light movement, NOT speaking.\n"
              "- 'dancing' = dancing. 'viral' = multiple scenes/people/story. 'other' = no person.\n\n"
              + ANALYSIS_SCHEMA_HINT + "\n\n" + CULT.US_FIT_SCHEMA_HINT
              + "\n\n" + NICHE.FACE_NICHE_SCHEMA_HINT)
    parts = [{"fileData": {"fileUri": uploaded["uri"], "mimeType": uploaded["mimeType"]}}, {"text": prompt}]
    # the full schema over a video can truncate the JSON (raw leaks into 'summary', format falls to
    # 'other') — retry until it parses to a real classification.
    spec = {}
    for _ in range(3):
        spec = _parse_spec(g.generate(parts, json_out=True))
        if spec.get("characters") is not None or (spec.get("format_guess") and spec.get("format_guess") != "other"):
            break
    spec["_video"] = video_path
    if extract_8_frames:
        frames_dir = str(Path(video_path).with_suffix("")) + "_frames"
        try:
            spec["frames"] = F.extract_frames(video_path, frames_dir, count=8)
        except Exception as e:
            spec["frames_error"] = str(e)
    return spec


# ---------- A6: clustering ----------
def signature(spec: dict) -> dict:
    bc = spec.get("beat_count", 1) or 1
    return {"hook_type": spec.get("hook_type", "other"),
            "beat_bucket": "single" if bc <= 1 else ("short" if bc <= 3 else "multi"),
            "camera": spec.get("camera", "mixed"),
            "has_text": bool(spec.get("has_text_overlay")),
            "loopable": bool(spec.get("loopable"))}


def _sig_similarity(a: dict, b: dict) -> float:
    keys = ["hook_type", "beat_bucket", "camera", "has_text", "loopable"]
    return sum(1 for k in keys if a.get(k) == b.get(k)) / len(keys)


def _slug(spec: dict, sig: dict) -> str:
    base = f"{spec.get('format_guess','fmt')}-{sig['hook_type']}-{sig['beat_bucket']}"
    return re.sub(r"[^a-z0-9-]+", "-", base.lower()).strip("-")


def cluster(specs: list[dict], match_threshold: float = 0.8) -> list[dict]:
    """Assign each spec to an existing/new format. Returns [{spec, format_id, new}]."""
    formats = S.get_formats().get("formats", [])
    out = []
    for spec in specs:
        sig = signature(spec)
        best, best_sim = None, 0.0
        for f in formats:
            fsig = f.get("skeleton_sig")
            if not fsig:
                continue
            sim = _sig_similarity(sig, fsig)
            if sim > best_sim:
                best, best_sim = f, sim
        if best and best_sim >= match_threshold:
            fid, new = best["id"], False
        else:
            fid, new = _slug(spec, sig), True
            newf = {"id": fid, "name": fid.replace("-", " "), "skeleton_sig": sig,
                    "recommended_lane": _lane_for(spec), "seen_on": [], "outlier_examples": []}
            formats.append(newf)
        out.append({"spec": spec, "format_id": fid, "new": new, "sig": sig, "sim": round(best_sim, 2)})
    return out


def _lane_for(spec: dict) -> str:
    """Single source of truth = router.route (operator rule: Seedance = viral/multi-story only, rest = Kling)."""
    import router as R
    return R.route({"format": spec.get("format_guess"), "scene_count": spec.get("beat_count"),
                    "characters": spec.get("characters"),
                    "motion_is_point": spec.get("format_guess") == "dancing"})["lane"]


def ingest_uncategorized(handle: str, when_iso: str, items: list[dict] | None) -> dict:
    """Store NEW scraped outliers for manual categorization, with zero model/API calls.

    Existing reel URLs keep their current category and only receive fresh metrics/media. A URL that
    has never been stored is added once to the built-in ``uncategorized`` format. Manual dashboard
    overrides continue to win through ``niche.canonical_format``.
    """
    handle = handle if str(handle).startswith("@") else f"@{str(handle).lstrip('@')}"
    rows = [r for r in (items or []) if isinstance(r, dict) and r.get("url")]
    data = S.get_formats()
    formats = data.setdefault("formats", [])
    existing_by_url: dict[str, tuple[dict, dict]] = {}
    for fmt in formats:
        for ex in fmt.get("outlier_examples", []) or []:
            if ex.get("url"):
                existing_by_url[str(ex["url"]).rstrip("/")] = (fmt, ex)

    pending = next((f for f in formats if f.get("id") == "uncategorized"), None)
    if pending is None:
        pending = {
            "id": "uncategorized", "name": "Uncategorized",
            "recommended_lane": None, "seen_on": [], "outlier_examples": [],
            "manual_assignment_required": True,
        }
        formats.append(pending)

    added, refreshed, changed_ids = [], [], set()
    for item in rows:
        url = str(item["url"]).rstrip("/")
        frames = [str(p) for p in (item.get("frames") or []) if p]
        thumb = item.get("frame") or (frames[0] if frames else None)
        patch = {
            "handle": handle, "url": item.get("url"),
            "multiplier": item.get("multiplier"), "when": when_iso,
            "created_at": item.get("created_at"),
            "views": item.get("views"), "likes": item.get("likes"),
            "comments": item.get("comments"), "engagement_rate": item.get("engagement_rate"),
            "audio_id": item.get("audio_id"), "audio_url": item.get("audio_url"),
            "audio_name": item.get("audio_name"),
            "thumb": thumb, "frames": frames,
            "video": item.get("video"), "format_type": "uncategorized",
            "summary": "Pending manual categorization",
            "classification_source": "manual_pending",
        }
        if url in existing_by_url:
            fmt, old = existing_by_url[url]
            # Refresh factual scrape fields without wiping a prior category/analysis.
            for key in ("multiplier", "when", "created_at", "views", "likes", "comments",
                        "engagement_rate", "audio_id", "audio_url", "audio_name",
                        "thumb", "frames", "video"):
                if patch.get(key) not in (None, "", []):
                    old[key] = patch[key]
            changed_ids.add(fmt.get("id"))
            refreshed.append(item.get("url"))
            continue
        pending.setdefault("outlier_examples", []).append(patch)
        changed_ids.add("uncategorized")
        existing_by_url[url] = (pending, patch)
        added.append(item.get("url"))

    for fmt in formats:
        if any((e.get("handle") or "").lower() == handle.lower()
               for e in fmt.get("outlier_examples", []) or []):
            seen = fmt.setdefault("seen_on", [])
            if handle not in seen:
                seen.append(handle)
                changed_ids.add(fmt.get("id"))
    for fmt in formats:
        if fmt.get("id") in changed_ids:
            S.upsert_format(fmt)
    return {
        "handle": handle, "when": when_iso, "added": added, "refreshed": refreshed,
        "analyzed": [], "clustered": [
            {"spec": ex, "format_id": "uncategorized", "new": True}
            for ex in pending.get("outlier_examples", []) if ex.get("url") in set(added)
        ],
        "niche_label": S.get_account_niche(handle),
        "classification": "manual", "model_calls": 0,
    }


# ---------- A5: study orchestrator ----------
def study(handle: str, when_iso: str, outlier_meta: list[dict] | None = None,
          use_gemini: bool = False) -> dict:
    """
    handle: '@name'. outlier_meta: the scored outliers from /scan (each has media_path + multiplier).
    Analyzes each downloaded outlier, clusters, upserts formats, returns a report structure.
    """
    if not use_gemini:
        return ingest_uncategorized(handle, when_iso, outlier_meta or [])
    name = handle.lstrip("@")
    comp_dir = ROOT / "competitors" / name
    videos = outlier_meta or _find_downloaded(comp_dir)
    analyzed = []
    for item in videos:
        vpath = item.get("media_path") or item.get("video") or item
        vpath = _resolve_video(vpath)
        if not vpath:
            continue
        spec = analyze_reel_structured(vpath)
        spec["_multiplier"] = item.get("multiplier") if isinstance(item, dict) else None
        spec["_url"] = item.get("url") if isinstance(item, dict) else None
        spec.update(CULT.finalize(spec))  # us_fit: Gemini score if emitted, else free heuristic
        spec.update(NICHE.finalize(spec))  # face_convert / category / format_type / persona
        analyzed.append(spec)

    return _finalize_study(handle, analyzed, when_iso)


def _finalize_study(handle: str, analyzed: list[dict], when_iso: str) -> dict:
    """Cluster analyzed specs into formats, upsert examples + tags, label the account. Shared by
    study() (from video) and study_frames() (from browser-scan frames)."""
    clustered = cluster(analyzed)
    for c in clustered:
        S.upsert_format({"id": c["format_id"], "skeleton_sig": c["sig"],
                         "recommended_lane": _lane_for(c["spec"])})
        f = next((x for x in S.get_formats()["formats"] if x["id"] == c["format_id"]), None)
        if f is not None:
            ex = f.get("outlier_examples", [])
            ex.append({"handle": handle, "url": c["spec"].get("_url"),
                       "multiplier": c["spec"].get("_multiplier"),
                       "us_fit": c["spec"].get("us_fit"), "when": when_iso,
                       "category": c["spec"].get("category"), "format_type": c["spec"].get("format_type"),
                       "face_spectrum": c["spec"].get("face_spectrum"),
                       "face_convert": c["spec"].get("face_convert"),
                       "body_type": c["spec"].get("body_type"), "persona": c["spec"].get("persona"),
                       "is_talking": c["spec"].get("is_talking"), "on_screen_text": c["spec"].get("on_screen_text"),
                       "pillar": c["spec"].get("pillar"),        # SFW grid pillar (autopilot balance needs it)
                       "created_at": c["spec"].get("_created_at") or c["spec"].get("created_at"),
                       "views": c["spec"].get("_views"), "likes": c["spec"].get("_likes"),
                       "comments": c["spec"].get("_comments"), "engagement_rate": c["spec"].get("_engagement_rate"),
                       "thumb": (c["spec"].get("frames") or [None])[0],  # gallery thumb
                       "summary": (c["spec"].get("summary") or "")[:120]})
            seen = f.get("seen_on", [])
            if handle not in seen:
                seen.append(handle)
            fits = [e.get("us_fit") for e in ex if isinstance(e.get("us_fit"), (int, float))]
            us_avg = round(sum(fits) / len(fits)) if fits else None
            S.upsert_format({"id": c["format_id"], "outlier_examples": ex, "seen_on": seen,
                             "us_fit_avg": us_avg})
    try:
        lab = NICHE.label_account(handle, specs=analyzed)
        if lab:
            prev = S.get_account_niche(handle) or {}
            if prev.get("diagnosed_at"):
                # a whole-profile diagnosis OWNS the niche axes (Face/Body + Persona + Format) — the
                # per-reel aggregate only refreshes its counters, never the label
                prev.update({"reels_labeled": lab.get("reels_labeled"),
                             "us_fit_avg": lab.get("us_fit_avg") or prev.get("us_fit_avg")})
                S.set_account_niche(handle, prev)
            else:
                S.set_account_niche(handle, lab)
    except Exception:
        pass
    # Hero face for the niche card: Gemini picks the clearest face+body frame from the OUTLIER reels
    # (falls back to the account's whole frame pool). Runs on every scan so the card is never faceless.
    try:
        from pathlib import Path as _P
        pool = []
        for sp in analyzed:                       # prefer frames from the outlier reels we just analyzed
            for fr in (sp.get("frames") or []):
                if fr and _P(str(fr)).exists():
                    pool.append(str(fr))
        if len(pool) < 4:                         # thin — widen to the account's cached frames
            h = handle.lstrip("@")
            pool += [str(p) for p in _P(f"competitors/{h}/frames").glob("*.jpg")]
        if pool:
            import board_data as _BD
            _BD.ensure_hero(handle, pool[:40])
    except Exception:
        pass
    return {"handle": handle, "analyzed": analyzed, "clustered": clustered, "when": when_iso,
            "niche_label": S.get_account_niche(handle)}


def analyze_frame_structured(image_path: str) -> dict:
    """Same tag schema as analyze_reel_structured but from a single FRAME (browser scan). Format
    from a still is a rough guess; aggregating across many reels makes the account's mix robust."""
    import base64, mimetypes
    from gemini_client import GeminiClient
    g = GeminiClient(model=C.get("gemini.model", "gemini-3.1-pro-preview"))
    p = Path(image_path)
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    prompt = ("Analyze this reel FRAME (a single still from the reel). Infer what you can; audio unknown.\n\n"
              + ANALYSIS_SCHEMA_HINT + "\n\n" + CULT.US_FIT_SCHEMA_HINT + "\n\n" + NICHE.FACE_NICHE_SCHEMA_HINT)
    parts = [{"inlineData": {"mimeType": mime, "data": base64.b64encode(p.read_bytes()).decode()}},
             {"text": prompt}]
    raw = g.generate(parts, json_out=True)
    spec = _parse_spec(raw)
    spec["_video"] = None
    spec["frames"] = [image_path]
    return spec


def analyze_reel_from_frames(frames: list[str]) -> dict:
    """Classify a reel from a DENSE ORDERED sequence of its frames (Instagram serves fragmented DASH we
    can't upload as one file, so we send the frames themselves). Gemini infers MOTION from how the pose
    changes across frames — dancing vs a steady thirst-trap pose vs a talking head. Same schema as the
    video path, so downstream tagging is identical."""
    import base64, mimetypes
    from gemini_client import GeminiClient
    g = GeminiClient(model=C.get("gemini.model", "gemini-3.1-pro-preview"))
    # cap at 8 evenly-spaced frames — enough to read motion, small enough that the JSON never truncates
    frames = [f for f in frames if f]
    if len(frames) > 8:
        step = len(frames) / 8.0
        frames = [frames[int(i * step)] for i in range(8)]
    parts, n = [], 0
    for fr in frames:
        p = Path(str(fr))
        if not p.exists():
            continue
        parts.append({"text": f"Frame {n} (in order):"})
        parts.append({"inlineData": {"mimeType": mimetypes.guess_type(p.name)[0] or "image/jpeg",
                                     "data": base64.b64encode(p.read_bytes()).decode()}})
        n += 1
    if not n:
        raise RuntimeError("no frames")
    prompt = (f"These are {n} still frames sampled IN ORDER across ONE Instagram reel (no audio). Read them "
              "as a sequence and classify DECISIVELY. The #1 mistake is calling a TALKING reel a thirst trap "
              "— avoid it:\n"
              "- If the on-screen captions are SPEECH (sentences, a question, 'the top comment says', a "
              "reaction, narration) OR her mouth changes like she's mid-word, she is TALKING -> 'talking_head' "
              "(or 'cta_virality' if she asks for a like/comment/follow/DM). This holds even for a car selfie, "
              "even if she is attractive or in a low-cut top.\n"
              "- 'thirst_trap' = a single girl POSING / showing an outfit / walking, body-focused, NOT speaking "
              "and NOT dancing, captions (if any) are just a vibe word.\n"
              "- 'captioned_movement' = a static caption she reads/points at with light movement, not speaking.\n"
              "- 'dancing' = clear dance motion across frames. 'viral' = multiple settings/people/story. "
              "'other' = no visible person.\n\n"
              + ANALYSIS_SCHEMA_HINT + "\n\n" + CULT.US_FIT_SCHEMA_HINT + "\n\n" + NICHE.FACE_NICHE_SCHEMA_HINT)
    parts.append({"text": prompt})
    # many images + the full schema can truncate the JSON — retry until it parses to a real spec
    spec = {}
    for _ in range(3):
        spec = _parse_spec(g.generate(parts, json_out=True))
        if spec.get("format_guess") and spec.get("format_guess") != "other":
            return spec
        if spec.get("format_guess") == "other" and spec.get("characters"):   # a genuine 'other' with a full parse
            return spec
    return spec


def study_frames(handle: str, when_iso: str, items: list[dict],
                 use_gemini: bool = False) -> dict:
    """Study a competitor. items: scored reels with 'url','multiplier','views','likes','comments',
    'engagement_rate', and 'frames' (a DENSE sequence Gemini reads as motion) or 'video' (the mp4, when
    downloadable). Motion is what tells dancing / thirst-trap / talking-head apart. Tags → cluster → store."""
    if not use_gemini:
        return ingest_uncategorized(handle, when_iso, items)
    analyzed = []
    for it in items:
        vid = it.get("video")
        frames = [f for f in (it.get("frames") or []) if f and Path(str(f)).exists()]
        fp = it.get("frame")
        spec = None
        if vid and Path(str(vid)).exists():
            try:
                spec = analyze_reel_structured(str(vid), extract_8_frames=False)   # WATCH the real video
            except Exception:
                spec = None
        if spec is None and len(frames) >= 2:
            try:
                spec = analyze_reel_from_frames(frames)                            # WATCH the frame sequence
            except Exception:
                spec = None
        if spec is None:
            if not fp or not Path(str(fp)).exists():
                continue
            spec = analyze_frame_structured(fp)                                    # single-still fallback
        spec["frames"] = frames or ([fp] if fp else [])
        spec["_multiplier"] = it.get("multiplier")
        spec["_url"] = it.get("url")
        spec["_created_at"] = it.get("created_at")
        for k in ("views", "likes", "comments", "engagement_rate"):                # carry engagement
            spec["_" + k] = it.get(k)
        spec.update(CULT.finalize(spec))
        spec.update(NICHE.finalize(spec))
        analyzed.append(spec)
    return _finalize_study(handle, analyzed, when_iso)


def _resolve_video(p) -> str | None:
    p = Path(str(p))
    if p.exists() and p.suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}:
        return str(p)
    # media_path may be an extension-less base; find sibling video
    for ext in (".mp4", ".mov", ".webm", ".m4v"):
        if Path(str(p) + ext).exists():
            return str(p) + ext
    return None


def _find_downloaded(comp_dir: Path) -> list[dict]:
    vids = []
    if comp_dir.exists():
        for v in comp_dir.rglob("*"):
            if v.suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}:
                vids.append({"media_path": str(v)})
    return vids


# ---------- report + A9 selection ----------
def format_report(res: dict) -> str:
    lines = [f"# /study {res['handle']}", ""]
    # group by format
    by_fmt = {}
    for c in res["clustered"]:
        by_fmt.setdefault(c["format_id"], []).append(c)
    for i, (fid, items) in enumerate(sorted(by_fmt.items(), key=lambda kv: -len(kv[1])), 1):
        specs = [it["spec"] for it in items]
        lane = _lane_for(specs[0])
        peak = max((s.get("_multiplier") or 0) for s in specs)
        fits = [s.get("us_fit") for s in specs if isinstance(s.get("us_fit"), (int, float))]
        avg_fit = round(sum(fits) / len(fits)) if fits else None
        fit_tag = f" · US {avg_fit}/100 ({CULT.band(avg_fit)})" if avg_fit is not None else ""
        new = any(it["new"] for it in items)
        lines.append(f"### {i}. Format: {fid}  {'(NEW)' if new else ''} — {len(items)} outlier(s), peak {peak}x{fit_tag}")
        lines.append(f"- lane: **{lane}** · hook: {specs[0].get('hook_type')} · beats: {specs[0].get('beat_count')}")
        lines.append(f"- why it works: {specs[0].get('why_it_works','')}")
        if avg_fit is not None and avg_fit < 55:
            lever = (specs[0].get("us_levers") or ["add English hook + US reference"])[0]
            lines.append(f"- ⚠ US-fit low — global-traffic risk. Lever: {lever}")
        for j, s in enumerate(specs):
            uf = f"US {s.get('us_fit')}" if s.get("us_fit") is not None else "US ?"
            lines.append(f"    - [{i}.{j}] {s.get('summary','')[:76]}  ({s.get('_multiplier')}x · {uf})  {s.get('_url','')}")
        lines.append("")
    lines.append("**Pick with `/recreate <ids>` (e.g. 1.0, 3.1). Tweaks allowed ('1.0 but make it beach').**")
    lines.append("_US score = will it push to Americans (primitive/non-primitive). <55 = adapt before recreating._")
    return "\n".join(lines)


def selection_to_jobs(res: dict, picks: list[str], tweaks: dict | None = None) -> list[dict]:
    """A9: turn chosen [i.j] ids into recreate job dicts."""
    tweaks = tweaks or {}
    by_fmt = {}
    for c in res["clustered"]:
        by_fmt.setdefault(c["format_id"], []).append(c)
    ordered = [fid for fid, _ in sorted(by_fmt.items(), key=lambda kv: -len(kv[1]))]
    jobs = []
    for pick in picks:
        try:
            i, j = (int(x) for x in pick.split("."))
        except ValueError:
            continue
        fid = ordered[i - 1]
        spec = by_fmt[fid][j]["spec"]
        jobs.append({
            "id": f"job_{fid}_{i}_{j}",
            "ref_video": spec.get("_video"),
            "ref_id": spec.get("_url") or f"{fid}-{i}-{j}",
            "spec": {"format": spec.get("format_guess"), "scene_count": spec.get("beat_count"),
                     "motion_is_point": spec.get("format_guess") == "dancing"},
            "us_fit": spec.get("us_fit"), "us_band": spec.get("us_band"),
            "us_levers": spec.get("us_levers", []),
            "tweak": tweaks.get(pick, ""),
            "gemini_json": json.dumps(spec, ensure_ascii=False),
        })
    return jobs


if __name__ == "__main__":
    # A6 clustering unit test (no network)
    demo = [
        {"format_guess": "talking_head", "hook_type": "text_bait", "beat_count": 1, "camera": "static", "has_text_overlay": True, "loopable": False, "_url": "a"},
        {"format_guess": "talking_head", "hook_type": "text_bait", "beat_count": 1, "camera": "static", "has_text_overlay": True, "loopable": False, "_url": "b"},
        {"format_guess": "skit", "hook_type": "pov", "beat_count": 4, "camera": "cuts", "has_text_overlay": False, "loopable": False, "_url": "c"},
    ]
    cl = cluster(demo)
    for c in cl:
        print(f"{c['spec']['_url']} -> {c['format_id']} (new={c['new']}, sim={c['sim']})")
