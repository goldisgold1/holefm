"""EC board (owner 2026-10-20): click a Test -> its EC cards -> one EC's visual variables board.

Row 1, the original competitor Reel (for a direct copy): the source video plus every variable (Reel DNA, look, locked
source elements, format) with the frame that shows it. Row 2, our version: the same variables as we made them (the
analyzer's read of our posted Reel when it exists, otherwise the plan: kept from the source or changed), plus the USR
look we chose - outfit and background, whether it was kept from the competitor, and the look loop's US % prediction.

Values come from the analyzer (core/reel_observation.py, every value cites timestamps -> exact frames), then source
Reel Intelligence, then the EC card / cluster dataset. Frames placed without a timestamp are marked approx. Missing
values say "not analyzed" (the analyzer fills them on request; it never runs on a timer). Read only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEDIA_ROOTS = ("state/research/cache", "competitors", "state/reel_observation_media", "state/usr_media")

GROUPS = [
    ("story", "Story (Reel DNA)", [("hook", "Hook"), ("situation", "Situation"), ("trigger", "Trigger"),
                                    ("central_action", "Central action"), ("viewer_question", "Viewer question"), ("payoff", "Payoff")]),
    ("look", "Look (USR)", [("first_frame", "First frame"), ("outfit", "Outfit"), ("setting_background", "Background"),
                            ("caption_style", "Presentation (captions)")]),
    ("locked", "From the source (locked)", [("language_voice", "Language / voice"), ("captions", "Script / captions"),
                                            ("music", "Music / audio"), ("cta", "CTA")]),
    ("format", "Format and edit", [("performer", "Performer"), ("viewer_position", "Viewer position"),
                                   ("camera_pattern", "Camera"), ("framing_crop", "Framing / crop"), ("pacing", "Pacing"),
                                   ("edit", "Edit")]),
]
VARS = [k for _, _, items in GROUPS for k, _ in items]
# where in the Reel a variable usually shows, when no timestamp is known (fraction of the duration)
POS = {"hook": 0, "first_frame": 0, "situation": .12, "outfit": .25, "setting_background": .25, "performer": .25,
       "trigger": .35, "camera_pattern": .4, "framing_crop": .4, "central_action": .55, "caption_style": .5,
       "viewer_position": .5, "pacing": .6, "edit": .6, "viewer_question": .78, "payoff": 1.0, "cta": 1.0}
DNA = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
TEST_VAR = {"setting_background": "setting_background", "language_voice": "language_voice", "caption_style": "caption_presentation"}


def media_url(rel: str | None) -> str | None:
    if not rel:
        return None
    rel = str(rel).lstrip("/")
    if rel.startswith(("frames/", "videos/", "api/")):
        return "/" + rel
    return "/api/board-media?p=" + rel if rel.startswith(MEDIA_ROOTS) else None


def media_path(rel: str) -> Path | None:
    """Safe resolver for /api/board-media: images/videos under the analyzer and competitor folders only."""
    rel = str(rel or "").lstrip("/")
    if ".." in rel or not rel.startswith(MEDIA_ROOTS):
        return None
    p = (ROOT / rel).resolve()
    if not any(str(p).startswith(str((ROOT / r).resolve())) for r in MEDIA_ROOTS):
        return None
    return p if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".mp4") else None


def _json(path, default):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _code(url) -> str | None:
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{6,})", str(url or ""))
    if m:
        return m.group(1)
    m = re.match(r"^(?:ig:)?([A-Za-z0-9_-]{6,})$", str(url or ""))
    return m.group(1) if m else None


def _times(evidence) -> list[float]:
    out = []
    for e in evidence or []:
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:-\s*\d+(?:\.\d+)?)?\s*s\b", str(e)):
            out.append(float(m.group(1)))
            break
    return out


def _nearest(frames: list[dict], t: float | None):
    if not frames or t is None:
        return None
    return min(frames, key=lambda f: abs((f.get("t") or 0) - t))


def _frames_from_obs(rec) -> list[dict]:
    return [{"t": f.get("timestamp"), "url": media_url(f.get("image_ref"))} for f in (rec or {}).get("frames") or [] if f.get("image_ref")]


def _frames_from_ri(ri) -> list[dict]:
    return [{"t": f.get("timestamp_seconds"), "url": media_url(f.get("path")), "id": f.get("id")} for f in (ri or {}).get("frames") or []
            if f.get("path")]


def _frames_from_competitor(video_url, code, duration) -> list[dict]:
    """competitors/<id>/frames/<code>_0..N.jpg, evenly spread over the duration."""
    m = re.match(r"^/videos/([^/]+)/", str(video_url or ""))
    if not m or not code:
        return []
    d = ROOT / "competitors" / m.group(1) / "frames"
    files = sorted(d.glob(f"{code}_[0-9]*.jpg"), key=lambda p: int(re.findall(r"_(\d+)\.jpg$", p.name)[0]))
    n = len(files)
    dur = float(duration or 0) or 10.0
    return [{"t": round(i * dur / max(n - 1, 1), 2), "url": f"/frames/{m.group(1)}/{p.name}"} for i, p in enumerate(files)]


def _cell(key, value, status, frames, duration, evidence=None, *, source="", ri_refs=None, extra=None):
    t = _times(evidence)
    frame, approx = None, False
    if ri_refs:
        ids = [r for r in ri_refs if str(r).startswith("frame:")]
        frame = next((f for f in frames if f.get("id") in ids), None)
    if frame is None and t:
        frame = _nearest(frames, t[0])
    if frame is None and frames and value:
        frame = _nearest(frames, POS.get(key, .5) * float(duration or frames[-1].get("t") or 10))
        approx = True
    return {"key": key, "value": value, "status": status or ("observed" if value else "missing"), "evidence": list(evidence or [])[:4],
            "frame": frame.get("url") if frame else None, "frame_t": frame.get("t") if frame else None, "approx": approx,
            "source": source, **(extra or {})}


def _obs_index():
    d = _json("state/reel_observations.json", {"records": {}, "by_post": {}})
    return d.get("records") or {}, d.get("by_post") or {}


def _ci_row(code, reels=None):
    if not code:
        return None
    try:
        if reels is None:
            import cluster_intelligence as CI
            reels = CI.dataset()["reels"]
        return next((r for r in reels if r.get("code") == code or _code(r.get("content_id")) == code), None)
    except Exception:
        return None


def _ci_reels():
    """[Coder 2026-11-05] one dataset load per board() call"""
    try:
        import cluster_intelligence as CI
        return CI.dataset()["reels"]
    except Exception:
        return None


_CARD_MAP = {"sig": None, "by_id": {}}


def _card(ec_id):
    try:   # [coder-1119 hc] one read of episode_cards.json (10 MB) per file version, not one per card (46 reads = 9 s per board)
        import reel_workspace as RW
        st = RW.CARDS.stat()
        sig = (st.st_mtime_ns, st.st_size)
        if _CARD_MAP["sig"] != sig:
            _CARD_MAP["by_id"] = {row.get("id"): row for row in RW._read()["cards"]}
            _CARD_MAP["sig"] = sig
        c = _CARD_MAP["by_id"].get(ec_id)
        if c:
            return c
    except Exception:
        pass
    cards = _json("state/episode_cards.json", {})
    cards = cards.get("cards") if isinstance(cards, dict) and "cards" in cards else cards
    cards = list(cards.values()) if isinstance(cards, dict) else (cards or [])
    return next((c for c in cards if c.get("id") == ec_id), None)


def _source_of(card) -> dict:
    rec = (card or {}).get("usr_recipe") or {}
    refs = (card or {}).get("source_references") or []
    sel = (card or {}).get("source_selection") or {}
    ws = (card or {}).get("workspace") or {}
    url = (rec.get("source") or {}).get("url") or (refs[0].get("url") if refs else None) or sel.get("source_url") or ws.get("source_url")
    return {"url": url, "code": _code(url) or _code(sel.get("source_reel_id"))}


def _observed_text(card, fam):
    obs = (((card or {}).get("usr_recipe") or {}).get(fam if fam != "setting_background" else "background") or {}).get("source_observed")
    if isinstance(obs, list):
        return "; ".join(str(x) for x in obs[:2]) or None
    return obs or None


def _competitor_row(card) -> dict:
    src = _source_of(card)
    code = src["code"]
    ci = _ci_row(code) or {}
    recs, by_post = _obs_index()
    obs = recs.get(by_post.get(code)) if code else None
    if obs and obs.get("stage") != "source":
        obs = None                                   # that record is one of OUR Reels, not the source
    ri = ci.get("reel_intelligence") or {}
    dur = (obs or {}).get("duration_seconds") or ci.get("duration_seconds")
    frames = _frames_from_obs(obs) or _frames_from_ri(ri) or _frames_from_competitor(ci.get("video"), code, dur)
    analysis = (ri.get("analysis") or {})
    cells = {}
    for k in VARS:
        if obs and k in (obs.get("observed") or {}):
            o = obs["observed"][k]
            cells[k] = _cell(k, o.get("value"), o.get("status"), frames, dur, o.get("evidence"), source="analyzer")
        elif k in DNA and (analysis.get("dna") or {}).get(k):
            o = analysis["dna"][k]
            cells[k] = _cell(k, o.get("value"), o.get("status"), frames, dur, source="source intelligence", ri_refs=o.get("evidence_ref_ids"))
        elif k in DNA and (ci.get(k) or ((card or {}).get("dna") or {}).get(k)):
            cells[k] = _cell(k, ci.get(k) or card["dna"][k], "draft", frames, dur, source="source card")
        elif k in ("outfit", "setting_background") and _observed_text(card, k):
            cells[k] = _cell(k, _observed_text(card, k), "observed", frames, dur, source="EC card (seen on the source)")
        elif k == "captions" and ci.get("transcript_text"):
            ts = re.findall(r"\[(\d+(?:\.\d+)?)", ci["transcript_text"])
            cells[k] = _cell(k, ci["transcript_text"], "transcript", frames, dur, [ts[0] + "s"] if ts else None, source="transcript")
        elif k == "first_frame" and frames:
            cells[k] = _cell(k, "Opening frame of the source", "observed", frames, dur, ["0s"], source="frames")
        else:
            cells[k] = _cell(k, None, "not analyzed", frames, dur)
    return {"kind": "competitor", "title": "Original competitor Reel", "creator": ci.get("creator"), "url": src["url"], "code": code,
            "video": ci.get("video"), "poster": ci.get("poster") or (frames[0]["url"] if frames else None),
            "duration_s": dur, "views": ci.get("views"), "us_fit": ci.get("us_fit_score"),
            "transcript": ci.get("transcript_text") or " ".join(s.get("text", "") for s in (obs or {}).get("transcript") or [])[:1500],
            "analyzed": "analyzer" if obs else ("source intelligence" if ri else ("partial" if ci else "no")),
            "frames": frames, "cells": cells}


def _test_roles(test) -> dict:
    return {v.get("name"): v.get("role") for v in (test or {}).get("variables") or [] if isinstance(v, dict)}


def _our_reel(card, test_id):
    for v in (card or {}).get("variants") or []:
        url = v.get("published_url") or (v.get("publication_sync") or {}).get("url")
        tid = (v.get("publication_sync") or {}).get("test_id")
        if url and (not test_id or not tid or tid == test_id):
            return v, url
    return None, None


def _usr_looks(ec_id, card, comp, test, ours=None):
    """The look we chose for this EC: the USR library mapping (latest version), else kept from the source."""
    try:
        import usr_library as L
        libs = L._read().get("libraries") or {}
    except Exception:
        libs = {}
    sel, pkg = {}, None
    for pid, lib in libs.items():
        for ver in sorted((lib.get("mappings") or {}), key=lambda v: int(v) if str(v).isdigit() else 0, reverse=True):
            m = (lib["mappings"][ver] or {}).get(ec_id)
            if m:
                sel, pkg = m.get("selections") or {}, {"id": pid, "version": ver}
                break
        if sel:
            break
    items = {}
    for pid, lib in libs.items():
        for fam, f in (lib.get("families") or {}).items():
            for it in f.get("items") or []:
                items[it["id"]] = it
    try:
        import look_loop as LL
        looks = LL.score()["looks"]
    except Exception:
        looks, LL = {"outfit": [], "background": []}, None
    out = {}
    for fam, cellkey in (("outfit", "outfit"), ("background", "setting_background")):
        s = sel.get(fam) or {}
        it = items.get(s.get("item_id")) or {}
        src_val = (comp["cells"].get(cellkey) or {}).get("value")
        oc = ((ours or {}).get("cells") or {}).get(cellkey) or {}
        seen = {"value": oc.get("value"), "frame": oc.get("frame"), "vs_source": oc.get("vs_source")} \
            if oc.get("source", "").startswith("analyzer") and oc.get("value") else None
        # Owner 2026-10-20: the dot's choice (the mapped USR item and its picture) is the source of truth; the analyzer's
        # read of our Reel is only a check, or the fallback when nobody mapped a look.
        if s:
            label, kept = s.get("label") or it.get("label"), (it.get("origin") or {}).get("kind") == "competitor"
            basis = "dot's choice: USR package " + (f"{pkg['id']} V{pkg['version']}" if pkg else "")
        elif seen:
            label, kept = seen["value"], seen.get("vs_source") == "same"
            basis = "not mapped - seen in our posted Reel (analyzer, provisional)"
        else:
            label, kept, basis = src_val, bool(src_val), "kept from the source (no USR item mapped)" if src_val else "not chosen yet"
        pred = None
        if label and LL is not None:
            key_item = "item:" + s["item_id"] if s.get("item_id") else None
            norm = LL._norm(label)
            row = next((r for r in looks.get(fam) or [] if (key_item and r["key"] == key_item) or r["key"] == "text:" + norm), None)
            if row:
                pred = {"verdict": row["verdict"], "usr": row["reach_weighted_usr"], "reels": row["measurable"],
                        "lower_95": row["usr_lower_bound_95"], "views_vs_median": row["views_vs_account_median"]}
        src_frame = (comp["cells"].get(cellkey) or {}).get("frame")
        image = it.get("image_url") or it.get("preview_frame") or (it.get("asset_ref") if str(it.get("asset_ref") or "").startswith("/") else None) or ((seen or {}).get("frame") if not s else None) or (src_frame if (kept or not s) else None)
        out[fam] = {"label": label, "image": image,
                    "item_id": s.get("item_id"), "status": it.get("status"), "kept_from_competitor": kept,
                    "chosen_by_dot": bool(s), "seen_in_our_reel": seen if s else None,
                    "competitor": comp.get("creator") if kept else None, "basis": basis,
                    "prediction": pred or {"verdict": "no evidence yet", "usr": None, "reels": 0,
                                           "note": "no measured Reel with this look; its first read becomes evidence"}}
    return out


def ec(ec_id: str, test_id: str | None = None) -> dict:
    card = _card(ec_id)
    if not card:
        raise ValueError("EC not found")
    try:
        import state as S
        test = S.get_campaign(test_id) if test_id else None
    except Exception:
        test = None
    comp = _competitor_row(card)
    roles = _test_roles(test)
    variant, our_url = _our_reel(card, test_id)
    recs, by_post = _obs_index()
    obs = recs.get(by_post.get(_code(our_url))) if our_url else None
    frames = _frames_from_obs(obs)
    dur = (obs or {}).get("duration_seconds")
    vs_source = ((obs or {}).get("comparison") or {}).get("vs_source") or {}
    changed = set()
    for v in card.get("variants") or []:
        changed.update(v.get("changed_fields") or [])
    cells = {}
    for k in VARS:
        role = roles.get(TEST_VAR.get(k, k))
        planned = "changed" if (role == "changed" or k in changed or TEST_VAR.get(k) in changed) else ("kept" if role == "fixed" else None)
        if obs and k in (obs.get("observed") or {}):
            o = obs["observed"][k]
            cells[k] = _cell(k, o.get("value"), o.get("status"), frames, dur, o.get("evidence"), source="analyzer (our posted Reel)",
                             extra={"vs_source": (vs_source.get(k) or {}).get("verdict"), "planned": planned})
        else:
            src_cell = comp["cells"].get(k) or {}
            if planned == "kept" and src_cell.get("value"):
                cells[k] = {**src_cell, "status": "kept (planned)", "source": "same as the source (direct copy)", "planned": "kept"}
            elif planned == "changed":
                treat = "; ".join(sorted({v.get("treatment") for v in card.get("variants") or [] if v.get("treatment")}))[:300]
                cells[k] = {**_cell(k, treat or "changed per RV", "changed (planned)", [], None), "planned": "changed"}
            else:
                cells[k] = {**_cell(k, (card.get("dna") or {}).get(k) if k in DNA else None, "planned" if k in DNA and (card.get("dna") or {}).get(k)
                                    else "not analyzed", [], None), "planned": planned}
    looks = _usr_looks(ec_id, card, comp, test, {"cells": cells})
    for fam, ck in (("outfit", "outfit"), ("background", "setting_background")):
        lk = looks[fam]
        if lk.get("chosen_by_dot") or (not (obs and ck in (obs.get("observed") or {})) and lk.get("label")):
            seen = lk.get("seen_in_our_reel") or {}
            cells[ck] = {**cells[ck], "value": lk["label"], "frame": lk.get("image") or cells[ck].get("frame"), "approx": False,
                         "frame_t": None, "status": "kept from competitor" if lk["kept_from_competitor"] else "USR choice",
                         "source": lk["basis"], "evidence": (["seen in our Reel: " + str(seen["value"])[:200]] if seen.get("value") else [])}
    ours = {"kind": "ours", "title": "Our version", "url": our_url, "code": _code(our_url), "rv": (variant or {}).get("id"),
            "video": media_url(f"state/reel_observation_media/{_code(our_url)}.mp4") if our_url and media_path(f"state/reel_observation_media/{_code(our_url)}.mp4") else None,
            "poster": frames[0]["url"] if frames else None, "duration_s": dur,
            "analyzed": "analyzer" if obs else "plan only (our Reel not analyzed yet)",
            "flags": (obs or {}).get("flags") or [], "frames": frames, "cells": cells,
            "transcript": (" ".join(s.get("text", "") for s in (obs or {}).get("transcript") or [])
                           or ("On-screen captions: " + cells["captions"]["value"] if (cells.get("captions") or {}).get("value") and obs else ""))[:1500]}
    mo = card.get("material_origin")
    mode = card.get("adaptation_mode") or (mo.get("mode") or mo.get("type") if isinstance(mo, dict) else mo)
    return {"ec_id": ec_id, "test_id": test_id, "title": (card.get("workspace") or {}).get("title") or card.get("premise") or ec_id,
            "cluster": card.get("strategy_cluster"), "format": card.get("format"), "context": card.get("context"),
            "core_tension": card.get("core_tension"), "story": card.get("story") or card.get("premise"), "mode": mode,
            "groups": [{"id": g, "label": lbl, "vars": [{"key": k, "label": l} for k, l in items]} for g, lbl, items in GROUPS],
            "competitor": comp, "ours": ours, "usr": looks,
            "rvs": [{"id": v.get("id"), "treatment": v.get("treatment"), "changed": v.get("changed_fields") or [],
                     "url": v.get("published_url") or (v.get("publication_sync") or {}).get("url"),
                     "published_at": v.get("published_at")} for v in card.get("variants") or []],
            "analyzer": {"competitor": comp["analyzed"], "ours": ours["analyzed"],
                         "how": "Ask for the analyzer: free local read for Qualification / Stage A (frames every 0.5 s + transcript); "
                                "Stage B uses Gemini (~US$0.06 per Reel, quoted first)."}}


def board(test_id: str) -> dict:
    """The Test's EC cards (click one to open its board)."""
    import reel_workspace as RW
    r = RW.list_cards(test_id=test_id)
    rows = r.get("cards") if isinstance(r, dict) else r
    out = []
    reels = _ci_reels()   # [Coder 2026-11-05] one dataset load per board() call
    for row in rows or []:
        card = _card(row["id"]) or {}
        src = _source_of(card)
        ci = _ci_row(src["code"], reels) or {}
        out.append({"ec_id": row["id"], "title": row.get("title") or (card.get("workspace") or {}).get("title"),
                    "status": row.get("status"), "stage": row.get("stage"), "published": row.get("published_count"),
                    "variants": row.get("variant_count"), "hook": ((card.get("dna") or {}).get("hook") or ci.get("hook") or card.get("premise")),
                    "poster": ci.get("poster"), "creator": ci.get("creator"), "source_url": src["url"]})
    return {"test_id": test_id, "ecs": out}
