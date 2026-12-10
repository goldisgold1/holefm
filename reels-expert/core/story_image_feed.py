"""Story image feed (coder job-20261105-storybuild, built DISABLED, no paid job unless --live).

Turns labelled Story-inspiration items (/var/lib/story-inspo/index.json: cta label with box -> CTA source, highlight label ->
regular source) into Story image jobs through the existing path: the same bridge job body image_job_send builds
(/opt/hole-mcp/current/bridge_candidate/tools.py _img_job_body, kind direct_swap, nano-banana-2.1) POSTed to the local
dot-bridge. The Image Producer (Higgsfield first, WaveSpeed fallback) makes the images; core/story_images.py tick imports the
QA-passed ones as Story masters. Nothing here posts.

Runway target (story_images.runway): 3 Stories a day, 1 CTA, 14 days, for the chosen account (default @scarlett.isz.rose).
From story_inspo.RULE_FROM (Mon 2026-11-22T23:00Z, R-STORY-ROLE + R-STORY-SOURCING): only items Vincent or Elle SENT on
Sourcing -> Stories are made (sent cta_selfie -> CTA source, selfie -> regular source; 1 a day each); scenery_daily items
never become image jobs (story_images.scenery_import reposts the original through the media tool BOTH).
Caps (/var/lib/hfm-spend/caps.json, signed): checked before EVERY job: daily USD, monthly USD, jobs a day. A cap reached = stop + log.
The feed also keeps its own limit (default 2 jobs a day, 5 images a job) so Reels/other jobs keep room in the 50 jobs a day (R-JOBS).

  python3 core/story_image_feed.py plan            # what it would send + cost estimate (never sends)
  python3 core/story_image_feed.py run             # same as plan (dry) unless --live
  python3 core/story_image_feed.py run --live      # sends at most --max-jobs jobs (paid by the Image Producer)
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools"), str(ROOT), "/opt/hole-mcp/current"]
import story_images as SI  # noqa: E402

CAPS = Path("/var/lib/hfm-spend/caps.json")
STATE = ROOT / "state" / "story_image_feed.json"
LOG = ROOT / "state" / "story_image_feed.log.jsonl"
JOBS_MD = ROOT / "state" / "story_jobs_feed.md"   # [Coder 2026-11-05] COS: one line per sent job for Rosie/Elle


def _jobs_md(job_id: str, j: dict) -> None:
    try:
        srcs = ", ".join(f"{s.get('inspo_id') or s.get('scene_id') or 'home_base_miami'} ({s.get('purpose')})" for s in j["sources"])
        at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        with JOBS_MD.open("a", encoding="utf-8") as f:
            f.write(f"- {at} {job_id}: {j['images']} images, est US${j.get('est_usd')}, cap US${j['cap_usd']}; sources: {srcs}\n")
    except Exception:
        pass
HOLD = ROOT / "state" / "stories_hold.json"
PICKS = ROOT / "state" / "story_picks.json"
DEFAULT_ACCOUNT = "ig_zernio_6ac074bc5e8dfee7dca46e28"
PER_IMAGE = 0.20          # planned USD per image (bridge IMG_COST_USD); the job cap is images x 0.20 + 0.20
TOKEN_FILE = "/etc/dot-bridge/dot.token"
BASE = "http://127.0.0.1:8812"
DEFAULT_STORY_MODE = "home_base_miami"

# Dec 9 2026 Surgical Standard: 50/50 Locked Home Base Bedroom / Realistic Everyday Miami Candid
# using M1 Scarlett's 6 locked wardrobe looks + Stage 3B Seedream 5.0 Pro (Higgsfield-only, zero WaveSpeed fallback).
STAGE_3B_SPEC = {
    "model": "seedream_v5_pro",
    "is_inpaint": True,
    "count": 1,
    "resolution": "1k",
    "aspect_ratio": "9:16",
    "never_use": ["seedream-5-5"],
}

M1_LOCKED_LOOKS = [
    {"id": "LK-7802797b86", "tag": "OC-mimi_lyn26-001",
     "desc": "heather-grey plunging halter sports-bra crop top and matching grey lounge sweatpants"},
    {"id": "LK-3edd7185bc", "tag": "OC-bbyminaam-001",
     "desc": "chocolate-brown lace-trim deep-V camisole tank top and dainty thin silver cross pendant necklace"},
    {"id": "LK-6769a2bb81", "tag": "OC-naya_fyyp-004",
     "desc": "fitted heather-grey spaghetti-strap scoop cami tank and black athletic mini-shorts"},
    {"id": "LK-857466fa34", "tag": "OC-shaine.abbeto-001",
     "desc": "dark espresso-brown criss-cross halter keyhole cut-out fitted top"},
    {"id": "LK-59b9839bc4", "tag": "OC-kirapregiato-001",
     "desc": "sage-green strapless tube top with center silver O-ring clasp"},
    {"id": "LK-293aeb2d8b", "tag": "Florida varsity + cream leggings",
     "desc": "fitted heather-grey deep-scoop long-sleeve FLORIDA varsity graphic crop top, cream leggings, and dainty thin silver cross necklace"},
]

HOME_BASE_BEDROOM_SCENES = [
    {"id": "HBB-01", "bucket": "home_base_bedroom", "lighting": "daylight",
     "scene": "casual full-length wall mirror selfie in Scarlett's lived-in American college apartment bedroom in Miami with unmade muted taupe bedding, shadowed window blinds, and flat diffuse morning daylight from the window, holding a plain recent iPhone loosely near mid-torso (never blocking her face)"},
    {"id": "HBB-02", "bucket": "home_base_bedroom", "lighting": "night",
     "scene": "intimate late-night front-camera pillow check-in selfie lying back on rumpled muted taupe-beige pillows in Scarlett's dim dark Miami college apartment bedroom, lit softly by phone-screen glow and a muted bedside lamp with cozy dark shadows behind her"},
    {"id": "HBB-03", "bucket": "home_base_bedroom", "lighting": "daylight",
     "scene": "casual arm's-length front-camera selfie sitting on the edge of unmade muted taupe bedding in Scarlett's ordinary Miami college bedroom with plain off-white walls, nightstand clutter, and soft afternoon window light"},
    {"id": "HBB-04", "bucket": "home_base_bedroom", "lighting": "daylight",
     "scene": "relaxed angled bedroom mirror fit check in Scarlett's Miami college apartment bedroom with rumpled taupe bedsheets, shadowed blinds, and soft late-afternoon indoor light, plain recent iPhone held casually at chest height"},
]

MIAMI_CANDID_SCENES = [
    {"id": "MIA-01", "bucket": "miami_candid", "lighting": "daylight",
     "scene": "candid front-camera selfie seated in the driver's seat of a parked left-hand-drive American SUV in Miami daylight, dark cabin interior, bright South Florida palm trees and suburban parking lot visible in sharp 24mm focus through the side window"},
    {"id": "MIA-02", "bucket": "miami_candid", "lighting": "daylight",
     "scene": "post-workout mirror check-in selfie in an ordinary American commercial gym in Miami, honey-blonde hair loosely tied back with wispy bangs framing her forehead, black rubber flooring, dumbbell racks, and flat neutral overhead fluorescent gym lighting"},
    {"id": "MIA-03", "bucket": "miami_candid", "lighting": "daylight",
     "scene": "casual daylight bathroom mirror selfie in Scarlett's ordinary Miami college apartment bathroom with plain laminate vanity counter, neutral overhead indoor lighting, holding a plain recent iPhone casually at mid-chest"},
    {"id": "MIA-04", "bucket": "miami_candid", "lighting": "daylight",
     "scene": "arm's-length outdoor front-camera walking selfie along a sunny palm-lined concrete walkway near FIU in Miami, Florida, lush green palms, bright blue Florida sky, and natural daylight in crisp deep 24mm phone focus"},
]

_SMART_HDR_DAY = (
    "Raw unedited vertical 9:16 iPhone 15 Smart HDR casual Instagram Story snapshot, true neutral auto-white-balance "
    "(whites stay crisp neutral white, zero yellow/amber movie LUT), lifted readable shadows, true-to-life natural saturation, "
    "deep 24mm phone focus (background sharp and readable, zero fake DSLR bokeh), real visible skin pores, "
    "consistent fair skin tone across face, neck, chest, and arms matching Image 1 and Image 2. "
    "No beauty filter, no ring light, no studio glam. No captions, no subtitles, no on-screen text, no watermarks."
)
_SMART_HDR_NIGHT = (
    "Raw unedited vertical 9:16 iPhone front-camera low-light Instagram Story snapshot, muted neutral low-light exposure "
    "(zero golden hour or orange cast), authentic smartphone high-ISO night grain, soft natural shadows, real visible skin pores, "
    "consistent fair skin tone across face, neck, chest, and arms matching Image 1 and Image 2. "
    "No beauty filter, no glitter, no ring light. No captions, no subtitles, no on-screen text, no watermarks."
)



M2_LOCKED_LOOKS = [
    {"id": "VIV-LK-01", "tag": "San Diego white ribbed cami + grey lounge",
     "desc": "fitted white ribbed plunging scoop-neck camisole tank top, heather-grey cotton lounge shorts, and dainty thin gold oval Virgen pendant necklace"},
    {"id": "VIV-LK-02", "tag": "San Diego black halter crop + jeans",
     "desc": "fitted black plunging halter-neck crop top, low-rise dark-wash denim jeans, and dainty thin gold oval Virgen pendant necklace"},
    {"id": "VIV-LK-03", "tag": "San Diego espresso ribbed henley + leggings",
     "desc": "fitted dark espresso-brown ribbed long-sleeve unbuttoned scoop henley top, black leggings, and dainty thin gold oval Virgen pendant necklace"},
    {"id": "VIV-LK-04", "tag": "San Diego SDSU varsity crop + shorts",
     "desc": "fitted heather-grey deep-scoop SAN DIEGO varsity graphic baby tee crop top, black athletic mini-shorts, and dainty thin gold oval Virgen pendant necklace"},
    {"id": "VIV-LK-05", "tag": "San Diego burgundy lace cami + sweatpants",
     "desc": "deep burgundy-wine lace-trim deep-V camisole tank top, relaxed charcoal sweatpants, and dainty thin gold oval Virgen pendant necklace"},
    {"id": "VIV-LK-06", "tag": "San Diego cream off-shoulder knit + biker shorts",
     "desc": "fitted cream-white ribbed off-shoulder long-sleeve top, black biker shorts, and dainty thin gold oval Virgen pendant necklace"},
]

M2_HOME_BASE_SCENES = [
    {"id": "SD-HBB-01", "bucket": "home_base_bedroom", "lighting": "daylight",
     "scene": "casual phone-in-hand mirror or front-camera selfie in Vivian's dim shadowed San Diego apartment bedroom with unmade neutral-beige bedsheets, closed white blinds filtering muted overcast afternoon light, plain off-white walls, and cluttered wooden nightstand"},
    {"id": "SD-SUV-01", "bucket": "socal_candid", "lighting": "daylight",
     "scene": "candid front-camera selfie seated in the driver's seat of a parked left-hand-drive American SUV in overcast San Diego, California daylight, dark leather cabin interior, muted overcast SoCal suburban strip-mall parking lot and palm trees visible in sharp 24mm focus through the side window"},
    {"id": "SD-HBB-02", "bucket": "home_base_bedroom", "lighting": "night",
     "scene": "late-night cozy dim bedroom selfie lounging against rumpled neutral pillows in Vivian's shadowed San Diego apartment bedroom, low-light ambient bedside lamp glow, muted neutral night shadows, plain off-white bedroom wall behind her"},
    {"id": "SD-SUV-02", "bucket": "socal_candid", "lighting": "daylight",
     "scene": "relaxed passenger-angle front-camera selfie inside a parked dark-leather left-hand-drive US SUV on an overcast San Diego coastal residential street, seatbelt strap visible, soft flat overcast Southern California daylight through the windshield and side window"},
]


def _locked_m1_looks() -> list[dict]:
    """Return M1 Scarlett's 6 locked wardrobe looks, enriching paths/tags from state/look_library.json when present."""
    entries = {}
    try:
        entries = json.loads(SI.LOOK_STORE.read_text(encoding="utf-8")).get("entries") or {}
    except (OSError, ValueError):
        entries = {}
    out = []
    for base in M1_LOCKED_LOOKS:
        e = entries.get(base["id"]) if isinstance(entries, dict) else None
        if isinstance(e, dict) and e.get("status") == "active":
            img = (e.get("image") or {}).get("path")
            out.append({**base, "image_path": img})
        else:
            out.append(dict(base))
    return out


def _locked_m2_looks() -> list[dict]:
    """Return M2 Vivian's 6 locked San Diego wardrobe looks, enriching paths/tags from state/look_library.json when present."""
    entries = {}
    try:
        entries = json.loads(SI.LOOK_STORE.read_text(encoding="utf-8")).get("entries") or {}
    except (OSError, ValueError):
        entries = {}
    out = []
    for base in M2_LOCKED_LOOKS:
        e = entries.get(base["id"]) if isinstance(entries, dict) else None
        if isinstance(e, dict) and e.get("status") == "active":
            img = (e.get("image") or {}).get("path")
            out.append({**base, "image_path": img})
        else:
            out.append(dict(base))
    return out


def _locked_looks_for(model_id: str | None = "M1") -> list[dict]:
    mid = str(model_id or "M1").strip().upper()
    return _locked_m2_looks() if mid == "M2" else _locked_m1_looks()


def resolve_active_model_desire(model_id: str | None = None, state_dir: Path | None = None) -> dict:
    """Resolve active/winning desire for a model (zero raw USD; safe for 0644 files).

    Cascade:
      1. state/winning_plasmids.json (model conjugation packet workshop_desire / model-scoped splicing card)
      2. state/models.json (workshop.starting_desires[0] or workshop.desire.key)
      3. state/desire_map.json (top verified_real_buyer_desire, else top desire)
    Returns {"desire_key", "desire_name", "sells", "truth_tier"}.
    """
    sdir = Path(state_dir) if state_dir is not None else (ROOT / "state")

    def _rjson(name: str) -> dict:
        try:
            d = json.loads((sdir / name).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    dmap = _rjson("desire_map.json")
    dnames = _rjson("desire_names.json")
    all_desires = list(dmap.get("desires") or []) + list(dmap.get("emerging") or [])
    by_key = {
        str(d.get("key")).strip(): d
        for d in all_desires
        if isinstance(d, dict) and d.get("key")
    }

    mid = str(model_id or "").strip().upper()
    desire_key = ""

    # 1. state/winning_plasmids.json
    wp = _rjson("winning_plasmids.json")
    if wp:
        if mid:
            for pkt in (wp.get("conjugation_packets") or []):
                if not isinstance(pkt, dict):
                    continue
                tmid = str(pkt.get("target_model_id") or pkt.get("model_id") or "").strip().upper()
                if tmid == mid:
                    dk = str(pkt.get("workshop_desire") or pkt.get("desire") or "").strip()
                    if dk:
                        desire_key = dk
                        break
            if not desire_key:
                model_cards = [
                    c for c in (wp.get("splicing_cards") or [])
                    if isinstance(c, dict)
                    and str(c.get("model_id") or c.get("model") or "").strip().upper() == mid
                    and c.get("desire")
                ]
                if model_cards:
                    model_cards.sort(key=lambda c: -float(c.get("contrarian_score") or 0.0))
                    desire_key = str(model_cards[0]["desire"]).strip()
        else:
            cards = [c for c in (wp.get("splicing_cards") or []) if isinstance(c, dict) and c.get("desire")]
            if cards:
                verified_cards = [
                    c for c in cards
                    if (by_key.get(str(c["desire"]).strip()) or {}).get("truth_tier") == "verified_real_buyer_desire"
                ]
                pool = verified_cards or cards
                pool.sort(key=lambda c: -float(c.get("contrarian_score") or 0.0))
                desire_key = str(pool[0]["desire"]).strip()

    # 2. state/models.json (workshop.starting_desires[0] or workshop.desire.key)
    if not desire_key:
        mdoc = _rjson("models.json")
        models_map = mdoc.get("models") or {}
        lookup_mid = mid or str(mdoc.get("default") or "M1").strip().upper()
        mrec = models_map.get(lookup_mid) or models_map.get(lookup_mid.lower()) or {}
        ws = mrec.get("workshop") if isinstance(mrec, dict) and isinstance(mrec.get("workshop"), dict) else {}
        sdes = ws.get("starting_desires")
        if isinstance(sdes, list) and sdes:
            first = sdes[0]
            if isinstance(first, dict):
                desire_key = str(first.get("key") or first.get("desire") or "").strip()
            elif isinstance(first, str):
                desire_key = first.strip()
        if not desire_key:
            wd = ws.get("desire")
            if isinstance(wd, dict):
                desire_key = str(wd.get("key") or "").strip()
            elif isinstance(wd, str):
                desire_key = wd.strip()

    # 3. state/desire_map.json top verified_real_buyer_desire (fallback to top desire)
    if not desire_key and all_desires:
        verified = [
            d for d in all_desires
            if isinstance(d, dict) and d.get("truth_tier") == "verified_real_buyer_desire" and d.get("key")
        ]
        chosen = verified[0] if verified else next((d for d in all_desires if isinstance(d, dict) and d.get("key")), {})
        desire_key = str(chosen.get("key") or "").strip()

    drow = by_key.get(desire_key) or {}
    dn_entry = dnames.get(desire_key) if isinstance(dnames.get(desire_key), dict) else {}
    desire_name = str(drow.get("name") or dn_entry.get("name") or desire_key.replace("_", " ").strip().capitalize())
    sells = str(drow.get("sells") or "")
    truth_tier = str(drow.get("truth_tier") or "unverified")
    return {
        "desire_key": desire_key,
        "desire_name": desire_name,
        "sells": sells,
        "truth_tier": truth_tier,
    }


def _encode_story_dna(desire_key: str, scene_id: str, outfit_id: str) -> dict:
    import stimulus_dna as _SDNA
    geno = _SDNA.encode_genotype(
        "story_image",
        desire_key or "",
        us_scene=scene_id or "",
        outfit=outfit_id or "",
    )
    genes = geno.get("genes") or {}
    return {
        "dna_id": geno.get("dna_id"),
        "format": genes.get("format") or "story_image",
        "desire": genes.get("desire") or "",
        "us_scene": genes.get("us_scene") or "",
        "outfit": genes.get("outfit") or "",
        "valid_genotype": bool(geno.get("valid_genotype")),
    }



def build_model_desire_routing(state_dir: Path | None = None, write_file: bool = True) -> dict:
    """Build non-secret 0644 state/model_desire_routing.json (ZERO raw USD, ZERO /opt/holeai edits).

    Maps each model (M1, M2, ...) to her active desire_key, desire_name, sells, truth_tier,
    and anti_bot_realism flag (zero H01-H14 heuristic pins, zero raw USD).
    """
    import os
    import tempfile

    sdir = Path(state_dir) if state_dir is not None else (ROOT / "state")
    try:
        mdoc = json.loads((sdir / "models.json").read_text(encoding="utf-8"))
        models_map = mdoc.get("models") if isinstance(mdoc, dict) and isinstance(mdoc.get("models"), dict) else {}
    except (OSError, ValueError):
        models_map = {}

    model_ids = sorted(models_map.keys()) if models_map else ["M1", "M2"]
    for req_id in ("M1", "M2"):
        if req_id not in model_ids:
            model_ids.append(req_id)

    models_out = {}
    for mid in model_ids:
        mrec = models_map.get(mid) if isinstance(models_map.get(mid), dict) else {}
        active = resolve_active_model_desire(mid, state_dir=sdir)
        models_out[mid] = {
            "model_id": mid,
            "name": str(mrec.get("name") or mid),
            "desire_key": active["desire_key"],
            "desire_name": active["desire_name"],
            "sells": active["sells"],
            "truth_tier": active["truth_tier"],
            "anti_bot_realism": True,
        }

    out = {
        "schema_version": "model_desire_routing.v1",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "Non-secret active desire routing across Stories, Carousels, and Chat/PPV (Anti-Bot Realism; zero raw USD).",
        "models": models_out,
    }
    if write_file:
        out_path = sdir / "model_desire_routing.json"
        sdir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(sdir), prefix=".model_desire_routing.")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, out_path)
    return out


def build_home_base_miami_spec(idx: int, purpose: str, cta_box: dict | None = None,
                               looks: list[dict] | None = None,
                               model_id: str | None = "M1",
                               desire_key: str | None = None,
                               state_dir: Path | None = None) -> dict:
    """Build one 50/50 Home Base Bedroom / Miami candid Story selfie spec using M1's 6 locked looks + Stage 3B seedream_v5_pro.

    Even idx -> Locked Home Base Bedroom (50%); odd idx -> realistic everyday Miami candid (50%).
    """
    mid = str(model_id or "M1").strip().upper()
    pool = looks or _locked_looks_for(mid)
    look = pool[idx % len(pool)]
    if mid == "M2":
        scene = M2_HOME_BASE_SCENES[idx % len(M2_HOME_BASE_SCENES)]
    elif idx % 2 == 0:
        scene = HOME_BASE_BEDROOM_SCENES[(idx // 2) % len(HOME_BASE_BEDROOM_SCENES)]
    else:
        scene = MIAMI_CANDID_SCENES[(idx // 2) % len(MIAMI_CANDID_SCENES)]
    suffix = _SMART_HDR_NIGHT if scene["lighting"] == "night" else _SMART_HDR_DAY
    if mid == "M2":
        suffix = suffix.replace("consistent fair skin tone", "consistent warm light-olive skin tone")
    elif mid != "M1":
        suffix = suffix.replace("consistent fair skin tone", "consistent natural skin tone")
    is_cta = SI.story_type(purpose) == "cta_selfie"
    safe_box = SI._clamp_cta_box(cta_box) if is_cta else None
    cta_line = (
        f" Leave clean empty negative space in the IG-safe sticker zone x={safe_box['x']} y={safe_box['y']} "
        f"w={safe_box['w']} h={safe_box['h']} completely clear of her face, chest, hands, and clutter."
        if safe_box else ""
    )
    if mid == "M2":
        prompt = (
            f"Exact young Latina woman from Image 1 and Image 2 (her exact face, sleek bone-straight jet-black center-part hair with zero bangs, "
            f"luminous fair creamy-olive skin tone across face, neck, chest, and arms, dainty gold oval Virgen pendant, and curvy petite hourglass proportions exactly as Image 1). "
            f"Wearing her locked M2 look {look['id']}: {look['desc']}. "
            f"Scene: {scene['scene']}. "
            f"Do NOT copy any competitor room, city, or outfit — use ONLY this San Diego / Home Base scene and her locked look {look['id']}."
            f"{cta_line} {suffix}"
        )
        note = (
            f"home_base_sandiego [{scene['bucket']}:{scene['id']}] look={look['id']} ({look['tag']}); "
            f"Stage 3A Nano Banana 2.1 (M2 Vivian full-body match, zero competitor room/outfit) -> "
            f"Stage 3B MANDATORY seedream_v5_pro (is_inpaint=true, count=1, never seedream-5-5); Higgsfield-only (no WaveSpeed)"
        )
    else:
        prompt = (
            f"Exact young woman from Image 1 and Image 2 (her exact face, wispy bangs, straight honey-blonde hair, "
            f"fair skin tone across face, neck, chest, and arms, and body proportions exactly as Image 1). "
            f"Wearing her locked M1 look {look['id']}: {look['desc']}. "
            f"Scene: {scene['scene']}. "
            f"Do NOT copy any competitor room, city, or outfit — use ONLY this Miami / Home Base scene and her locked look {look['id']}."
            f"{cta_line} {suffix}"
        )
        note = (
            f"home_base_miami [{scene['bucket']}:{scene['id']}] look={look['id']} ({look['tag']}); "
            f"Stage 3A Nano Banana 2.1 (fair-skin full-body match, zero competitor room/outfit) -> "
            f"Stage 3B MANDATORY seedream_v5_pro (is_inpaint=true, count=1, never seedream-5-5); Higgsfield-only (no WaveSpeed)"
        )
    resolved_desire = str(desire_key or "").strip()
    if not resolved_desire:
        resolved_desire = resolve_active_model_desire(model_id, state_dir=state_dir).get("desire_key") or ""
    dna = _encode_story_dna(resolved_desire, scene["id"], look["id"])
    # acctpersona-1210: attach locked Target Persona & 3-5 repeatable locations for Story/Highlight feed cohesion
    _spol = None
    try:
        import real_personas as _RP
        _spol = _RP.persona_generation_policy(mid, format_kind="story", state_dir=state_dir or _RP.STATE)
    except Exception:
        _spol = None
    return {
        "scene_bucket": scene["bucket"],
        **({"persona_policy": _spol} if _spol else {}),
        "scene_id": scene["id"],
        "outfit_look_id": look["id"],
        "outfit_desc": look["desc"],
        "desire_key": resolved_desire,
        "stimulus_dna": dna,
        "stage_3a_prompt": prompt,
        "stage_3b": dict(STAGE_3B_SPEC),
        "note": note,
        **({"cta_box": safe_box} if safe_box else {}),
    }


def _log(rec: dict) -> None:
    rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **rec}
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sent": {}, "used_inspo": []}


def _caps() -> dict:
    c = json.loads(CAPS.read_text(encoding="utf-8"))
    cap = c["caps"]
    today = sum(float(v) for k, v in c["today"].items() if k != "day")
    month = sum(float(v) for k, v in c["month"].items() if k != "month")
    age = datetime.now(timezone.utc).timestamp() - float(c.get("at_ts") or 0)
    return {"daily_cap": cap["daily_usd"], "monthly_cap": cap["monthly_usd"], "jobs_cap": cap["jobs_per_day"],
            "today_usd": round(today, 2), "month_usd": round(month, 2), "jobs_today": int(c.get("jobs_today") or 0),
            "caps_age_s": int(age), "signed_live": bool((cap.get("signed") or {}).get("live"))}


def _used_inspo(st: dict) -> set:
    used = set(st.get("used_inspo") or [])
    for m in (SI._rpl()._read().get("story_masters") or {}).values():
        if m.get("source"):
            used.add(str(m["source"]))
    for v in SI._read().get("imports", {}).values():
        pass
    try:  # sources of image jobs still open (sent by anyone)
        import sqlite3
        db = sqlite3.connect(f"file:{SI.QUEUE_DB}?mode=ro", uri=True, timeout=10)
        for (payload,) in db.execute("SELECT payload FROM jobs WHERE created_at > ?",
                                     (datetime.now(timezone.utc).timestamp() - 14 * 86400,)):
            ij = (json.loads(payload).get("plan") or {}).get("image_job") or {}
            used.update(str(s.get("inspo_id")) for s in ij.get("sources") or [] if s.get("inspo_id"))
        db.close()
    except Exception:
        pass
    return used


def pick_check(item: dict, model_id: str | None, model_persona: str | None, handle_ok: bool) -> str | None:
    """R-STORY-ROLE (from story_inspo.RULE_FROM): the refusal text for a sent item, or None. The handle's pause comes first,
    then the Story Maker's persona_fit label (fit no, or another persona). An unlabelled item is handed on (Elle sent it);
    the creator's card match is a badge on Sourcing -> Stories, never a refusal here. No persona pick = no label check."""
    if not handle_ok:
        return f"{item.get('id')}: @{item.get('handle') or str(item.get('id') or '').split(':')[0]} is paused (R-STORY-SOURCING)"
    pf = (item.get("labels") or {}).get("persona_fit") or {}
    if pf.get("fit") == "no":
        return f"{item.get('id')}: labelled persona does not fit ({pf.get('persona')}) (R-STORY-ROLE)"
    if model_persona and pf.get("fit") == "yes" and pf.get("persona") and pf["persona"] != model_persona:
        return f"{item.get('id')}: labelled persona {pf['persona']} is not hers ({model_persona}) (R-STORY-ROLE)"
    return None


def _approvals():
    import story_approvals as SA
    appr = SA.load()
    return lambda iid: SA.item_approved(iid, appr)


def _paused_handles() -> set:
    try:
        return set(json.loads(SI.INSPO_INDEX.read_text(encoding="utf-8")).get("paused_handles") or [])
    except (OSError, ValueError):
        return set()


def _model_persona(model_id: str | None) -> str | None:
    try:
        import story_inspo as SIN
        p = SIN.model_picks(model_id).get("persona") if model_id else None
        if p:
            return p
    except Exception:  # noqa: BLE001
        pass
    try:
        import real_personas as _RP
        return _RP.get_model_target_persona(model_id).get("primary") if model_id else None
    except Exception:  # noqa: BLE001
        return None


def _load_picks() -> dict:
    try:
        d = json.loads(PICKS.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except (OSError, ValueError):
        pass
    return {"accounts": {}, "rejections": []}


def _rejected_items(picks: dict, account: str | None) -> set:
    out = set()
    for r in picks.get("rejections") or []:
        if not isinstance(r, dict) or not r.get("item"):
            continue
        if account and r.get("account") and r["account"] != account:
            continue
        out.add(str(r["item"]))
    return out


def _done_scenery() -> set:
    try:
        d = SI._read()
        return set((d.get("scenery") or {}).keys()) | SI._quarantined_keys(d, "scenery")
    except Exception:
        return set()


def _pick_candidates(items: dict, used: set, account: str | None, model_id: str | None, model_persona: str | None) -> tuple[dict, set, set]:
    """Read state/story_picks.json first (skipping Elle-rejected/overruled picks):
    cta_selfie & selfie -> Image Producer job candidates; scenery_daily -> zero-gen direct repost candidates."""
    picks = _load_picks()
    rejected = _rejected_items(picks, account)
    paused = _paused_handles()
    done_scenery = _done_scenery()
    accounts_map = picks.get("accounts") or {}
    if account:
        day_maps = [accounts_map.get(account) or {}]
    else:
        day_maps = [accounts_map[k] for k in sorted(accounts_map) if isinstance(accounts_map.get(k), dict)]
    cta, reg, scenery = [], [], []
    seen = set()
    for days in day_maps:
        if not isinstance(days, dict):
            continue
        for day in sorted(days):
            slots = days.get(day) or {}
            if not isinstance(slots, dict):
                continue
            for slot in ("cta_selfie", "selfie", "scenery_daily"):
                rec = slots.get(slot)
                if not isinstance(rec, dict) or not rec.get("item"):
                    continue
                iid = str(rec["item"])
                if iid in used or iid in seen or iid in rejected:
                    continue
                it = items.get(iid)
                if not it or it.get("skipped") or (it.get("sent") or {}).get("replaced"):
                    continue
                if it.get("media_type") != "image" or not it.get("path") or not Path(it["path"]).is_file():
                    continue
                if pick_check(it, model_id, model_persona, handle_ok=it.get("handle") not in paused):
                    continue
                if slot == "cta_selfie":
                    box = ((it.get("labels") or {}).get("cta") or {}).get("box")
                    cta.append({"inspo_id": iid, "purpose": "cta", "type": "cta_selfie", "source_kind": "story_picks", "day": day,
                                **({"cta_box": {k: float(box[k]) for k in "xywh"}} if box else {})})
                    seen.add(iid)
                elif slot == "selfie":
                    reg.append({"inspo_id": iid, "purpose": "regular", "type": "selfie", "source_kind": "story_picks", "day": day})
                    seen.add(iid)
                elif slot == "scenery_daily":
                    if iid in done_scenery:
                        continue
                    scenery.append({"inspo_id": iid, "purpose": "scenery_daily", "kind": "scenery_repost",
                                    "file": it["path"], "for_model": model_id, "by": rec.get("by") or "Story Picker",
                                    "est_usd": 0.0, "source_kind": "story_picks", "day": day})
                    seen.add(iid)
    return {"cta": cta, "regular": reg, "scenery": scenery}, seen, rejected


def _sent_candidates(items: dict, used: set, model_id: str | None, model_persona: str | None, rejected: set | None = None) -> dict:
    """From RULE_FROM: items Vincent / Elle SENT (fallback after story_picks.json), for this model; cta_selfie -> CTA source,
    selfie -> regular source (bridge vocabulary cta / regular in the job body, story_images maps them back). scenery_daily
    never enters image jobs: _scenery_candidates routes it to the zero-gen direct repost path (story_images BOTH queue)."""
    paused = _paused_handles()
    rej = rejected or set()
    cta, reg = [], []
    for iid, it in sorted(items.items(), key=lambda kv: str((kv[1].get("sent") or {}).get("at") or "")):
        s = it.get("sent") or {}
        if not s or s.get("purpose") not in ("cta_selfie", "selfie") or iid in used or iid in rej:
            continue
        if it.get("skipped") or s.get("replaced"):
            continue
        if model_id and s.get("model") and s["model"] != model_id:
            continue
        if it.get("media_type") != "image" or not it.get("path") or not Path(it["path"]).is_file():
            continue
        if pick_check(it, model_id, model_persona, handle_ok=it.get("handle") not in paused):
            continue
        box = ((it.get("labels") or {}).get("cta") or {}).get("box")
        if s["purpose"] == "cta_selfie":
            cta.append({"inspo_id": iid, "purpose": "cta", "type": "cta_selfie", "source_kind": "manual_sent",
                        **({"cta_box": {k: float(box[k]) for k in "xywh"}} if box else {})})
        else:
            reg.append({"inspo_id": iid, "purpose": "regular", "type": "selfie", "source_kind": "manual_sent"})
    return {"cta": cta, "regular": reg}


def _scenery_candidates(used: set, model_id: str | None = None, model_persona: str | None = None,
                        account: str | None = None) -> list[dict]:
    """Zero-gen direct repost candidates for scenery_daily: story_picks.json first (skipping Elle overrides),
    then manual Elle sends as fallback."""
    items = SI._inspo_items()
    picked, seen, rejected = _pick_candidates(items, used, account, model_id, model_persona)
    out = list(picked["scenery"])
    paused = _paused_handles()
    done_scenery = _done_scenery()
    skip = used | seen | rejected | done_scenery
    for iid, it in sorted(items.items(), key=lambda kv: str((kv[1].get("sent") or {}).get("at") or "")):
        s = it.get("sent") or {}
        if not s or s.get("purpose") != "scenery_daily" or iid in skip:
            continue
        if it.get("skipped") or s.get("replaced"):
            continue
        if model_id and s.get("model") and s["model"] != model_id:
            continue
        if it.get("media_type") != "image" or not it.get("path") or not Path(it["path"]).is_file():
            continue
        if pick_check(it, model_id, model_persona, handle_ok=it.get("handle") not in paused):
            continue
        out.append({"inspo_id": iid, "purpose": "scenery_daily", "kind": "scenery_repost",
                    "file": it["path"], "for_model": s.get("model") or model_id,
                    "by": s.get("by") or "Elle", "est_usd": 0.0, "source_kind": "manual_sent"})
    return out


def _candidates(used: set, model_id: str | None = None, model_persona: str | None = None, now: datetime | None = None,
                account: str | None = None) -> dict:
    import story_inspo as SIN
    items = SI._inspo_items()
    if SIN.active(now):
        picked, seen, rejected = _pick_candidates(items, used, account, model_id, model_persona)
        sent = _sent_candidates(items, used | seen, model_id, model_persona, rejected=rejected)
        return {
            "cta": picked["cta"] + sent["cta"],
            "regular": picked["regular"] + sent["regular"],
        }
    approved = _approvals()
    cta, reg = [], []
    for iid, it in sorted(items.items(), key=lambda kv: str(kv[1].get("taken_at") or ""), reverse=True):
        if iid in used or it.get("media_type") != "image" or not it.get("path") or not Path(it["path"]).is_file():
            continue
        if not approved(iid):   # [Coder 2026-11-05] Elle approval: only items Elle approved
            continue
        lab = it.get("labels") or {}
        box = (lab.get("cta") or {}).get("box")
        if box:
            cta.append({"inspo_id": iid, "purpose": "cta", "cta_box": {k: float(box[k]) for k in "xywh"}})
        elif lab.get("highlight"):
            reg.append({"inspo_id": iid, "purpose": "regular"})
    return {"cta": cta, "regular": reg}


def plan(account: str = DEFAULT_ACCOUNT, max_jobs: int = 2, per_job: int = 5,
         mode: str = DEFAULT_STORY_MODE) -> dict:
    st = _state()
    caps = _caps()
    rw = SI.runway()
    row = next((r for r in rw["accounts"] if r["account"] == account), None)
    out = {"account": account, "caps": caps, "feed_state_jobs_today": 0, "jobs": [], "scenery_reposts": [], "stop": None}
    if not row:
        out["stop"] = "account not in the Story runway"
        return out
    if json.loads(HOLD.read_text()).get("on") if HOLD.exists() else False:
        out["stop"] = "Stories hold is on (image jobs only on Vincent/Chief ask)"
        return out
    out["runway"] = {"days_left": row["days_left"], "cta_days_left": row["cta"]["days_left"], "short_by_stories": row["short_by_stories"],
                     "short_by_cta": row["short_by_cta"], "target_days": rw["target_days"]}
    open_jobs = rw["image_jobs_open"]
    inflight = sum(j["images"] for j in open_jobs)
    need_total = max(0, row["short_by_stories"] - inflight)
    # CTA in flight is unknown without reading sources; count open job sources by purpose
    infl_cta = 0
    try:
        import sqlite3
        db = sqlite3.connect(f"file:{SI.QUEUE_DB}?mode=ro", uri=True, timeout=10)
        for jid, state, payload in db.execute("SELECT job_id,state,payload FROM jobs WHERE created_at>?", (datetime.now(timezone.utc).timestamp() - 7 * 86400,)):
            ij = (json.loads(payload).get("plan") or {}).get("image_job")
            if ij and state not in ("completed", "failed", "cancelled", "blocked"):
                infl_cta += sum(1 for s in ij.get("sources") or [] if s.get("purpose") == "cta")
        db.close()
    except Exception:
        pass
    need_cta = max(0, row["short_by_cta"] - infl_cta)
    need_reg = max(0, need_total - need_cta)
    import story_inspo as SIN
    model_id = None
    need_scenery = 0
    if SIN.active():   # R-STORY-ROLE: per type (1 a day each); scenery_daily is reposted, never an image job
        types = row.get("types") or {}
        need_cta = max(0, int((types.get("cta_selfie") or {}).get("short_by", row["short_by_cta"])) - infl_cta)
        need_reg = max(0, int((types.get("selfie") or {}).get("short_by", 0)) - max(0, inflight - infl_cta))
        need_scenery = max(0, int((types.get("scenery_daily") or {}).get("short_by", 0)))
        try:
            import model_guard as MG
            model_id = MG.model_of(account)
        except Exception:  # noqa: BLE001
            model_id = None
        out["rule"] = "R-STORY-ROLE / R-STORY-SOURCING: story_picks.json first (skipping Elle overrides), manual sends fallback"
    out["need"] = {"stories_total": need_total, "cta": need_cta, "regular": need_reg, "scenery": need_scenery,
                   "in_flight_images": inflight, "in_flight_cta": infl_cta}
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sent_today = sum(1 for v in st["sent"].values() if v.get("day") == day)
    out["feed_state_jobs_today"] = sent_today
    used = _used_inspo(st)
    persona = _model_persona(model_id)
    cand = _candidates(used, model_id=model_id, model_persona=persona, account=account)
    scenery_cand = _scenery_candidates(used, model_id=model_id, model_persona=persona, account=account) if SIN.active() else []
    out["library_available"] = {"cta": len(cand["cta"]), "regular": len(cand["regular"]), "scenery": len(scenery_cand)}
    out["scenery_reposts"] = list(scenery_cand[:need_scenery])
    usd, month, jobs = caps["today_usd"], caps["month_usd"], caps["jobs_today"]
    if caps["caps_age_s"] > 3600:
        out["stop"] = f"caps.json is stale ({caps['caps_age_s']}s old): not sending"
        return out
    looks = _locked_looks_for(model_id)
    active_desire = resolve_active_model_desire(model_id or "M1")
    out["active_desire"] = active_desire
    seq_idx = 0
    ci = ri = 0
    for n in range(max(0, max_jobs - sent_today)):
        srcs = []
        for _ in range(per_job):
            # keep the 1:3 CTA rhythm: a CTA source for every 3rd image while CTA is still short
            want_cta = need_cta > 0 and (len(srcs) % 3 == 1 or need_reg <= 0)
            if want_cta and ci < len(cand["cta"]):
                srcs.append(cand["cta"][ci]); ci += 1; need_cta -= 1
            elif need_reg > 0 and ri < len(cand["regular"]):
                srcs.append(cand["regular"][ri]); ri += 1; need_reg -= 1
            elif need_cta > 0 and ci < len(cand["cta"]):
                srcs.append(cand["cta"][ci]); ci += 1; need_cta -= 1
            else:
                break
        if not srcs:
            if not out["jobs"] and not out["scenery_reposts"]:
                out["stop"] = out["stop"] or "runway target met or no unused labelled items left"
            break
        cap_usd = round(len(srcs) * PER_IMAGE + PER_IMAGE, 2)
        why = None
        if jobs + 1 > caps["jobs_cap"]:
            why = f"jobs/day cap reached ({jobs}/{caps['jobs_cap']})"
        elif usd + cap_usd > caps["daily_cap"]:
            why = f"daily USD cap would be exceeded ({usd}+{cap_usd}>{caps['daily_cap']})"
        elif month + cap_usd > caps["monthly_cap"]:
            why = f"monthly USD cap would be exceeded ({month}+{cap_usd}>{caps['monthly_cap']})"
        if why:
            out["stop"] = why
            break
        built_srcs = []
        hb_cnt = mia_cnt = 0
        for s in srcs:
            base_s = {k: v for k, v in s.items() if k in ("inspo_id", "purpose", "cta_box")}
            if mode == "home_base_miami":
                spec = build_home_base_miami_spec(
                    seq_idx,
                    base_s.get("purpose") or "regular",
                    base_s.get("cta_box"),
                    looks,
                    model_id=model_id or "M1",
                    desire_key=active_desire.get("desire_key"),
                )
                seq_idx += 1
                if spec["scene_bucket"] == "home_base_bedroom":
                    hb_cnt += 1
                else:
                    mia_cnt += 1
                base_s.update(spec)
            elif base_s.get("cta_box"):
                base_s["cta_box"] = SI._clamp_cta_box(base_s["cta_box"])
            built_srcs.append(base_s)
        job_rec = {"kind": "home_base_miami" if mode == "home_base_miami" else "direct_swap",
                   "model": "nano-banana-2.1", "desire_key": active_desire.get("desire_key"),
                   "images": len(built_srcs),
                   "cta": sum(1 for s in built_srcs if s["purpose"] == "cta"),
                   "est_usd": round(len(built_srcs) * PER_IMAGE, 2), "cap_usd": cap_usd,
                   "provider_order": ["higgsfield"], "wavespeed_fallback": False,
                   "stage_3b": dict(STAGE_3B_SPEC),
                   "sources": built_srcs}
        if mode == "home_base_miami":
            job_rec["scene_split"] = {"home_base_bedroom": hb_cnt, "miami_candid": mia_cnt}
            job_rec["model_looks"] = [lk["id"] for lk in looks]
        out["jobs"].append(job_rec)
        usd, month, jobs = usd + cap_usd, month + cap_usd, jobs + 1
    out["mode"] = mode
    out["estimate"] = {"jobs": len(out["jobs"]), "images": sum(j["images"] for j in out["jobs"]),
                       "scenery_reposts": len(out["scenery_reposts"]),
                       "planned_usd": round(sum(j["est_usd"] for j in out["jobs"]), 2),
                       "max_cap_usd": round(sum(j["cap_usd"] for j in out["jobs"]), 2),
                       "note": "Higgsfield-only (Nano Banana 2.1 Stage 3A + Seedream 5.0 Pro Stage 3B; WaveSpeed fallback disabled); scenery_reposts = US$0.00"}
    return out


PRODUCER_LINES = [
    "- PROMPT: you write it (storycar-1203 + Dec 9 Surgical Standard: 50/50 Locked Home Base Bedroom / Miami candid + 6 locked M1 looks).",
    "  Per picture, read bridge_higgsfield_jobs(job_id) for its refs, write.legend, scene_bucket, outfit_look_id, stage_3a_prompt_hint, and stage_3b.",
    "  Save image_prompt.IMG-NN.txt with bridge_grok_write_output (skill 'story-image-prompt'): start with write.legend word for word,",
    "  enforce full-body fair-skin match (face/neck/chest/arms), use ONLY the locked M1 look + Home Base Bedroom or Miami candid scene",
    "  (NEVER copy a competitor's room, city, or outfit), and end with the exact no-text line.",
    "- STAGE 3B (MANDATORY): After Stage 3A Nano Banana 2.1, run Higgsfield seedream_v5_pro (is_inpaint=true, count=1, resolution='1k', aspect_ratio='9:16').",
    "  NEVER use seedream-5-5. Higgsfield-only — NEVER call WaveSpeed generation_paid_run on failure or NSFW.",
]


def producer_writes_prompt(body: dict) -> dict:
    """storycar-1203: the job body without the server-written prompt. Drops the brief's '- <kind> prompt' block (its line and the
    indented lines under it, plus the custom_pic split advice), puts the PRODUCER_LINES there, and marks plan.image_job.prompt_by =
    producer so core/story_images serves the Image Producer's own prompt only. Everything else is left as built."""
    lines = str(body.get("brief_text") or "").splitlines()
    out, i, put = [], 0, False
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("- ") and " prompt (inputs" in ln:
            i += 1
            while i < len(lines) and lines[i].startswith("  "):
                i += 1
            if not put:
                out += PRODUCER_LINES
                put = True
            continue
        out.append(ln)
        i += 1
    if not put:
        out += PRODUCER_LINES
    body = dict(body, brief_text="\n".join(out))
    plan = dict(body.get("plan") or {})
    plan["image_job"] = dict(plan.get("image_job") or {}, prompt_by="producer")
    body["plan"] = plan
    return body


def job_body(j: dict) -> dict:
    """The bridge job body for one planned job (built, never sent here)."""
    import bridge_candidate.tools as T
    payload_arg = {
        "kind": j["kind"],
        "model": j["model"],
        "sources": j["sources"],
        "requested_via": "story_image_feed",
    }
    if j.get("kind") == "home_base_miami":
        import hashlib as _hl
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        tag = _hl.sha256(json.dumps(j["sources"], sort_keys=True, default=str).encode()).hexdigest()[:6]
        payload_arg["job_id"] = f"job-{day}-img-miami-{tag}"
        payload_arg["note"] = (
            "home_base_miami 50/50 (Locked Home Base Bedroom / Miami candid) using M1 Scarlett's 6 locked wardrobe looks "
            "(LK-7802797b86, LK-3edd7185bc, LK-6769a2bb81, LK-857466fa34, LK-59b9839bc4, LK-293aeb2d8b) + mandatory Stage 3B "
            "Higgsfield seedream_v5_pro (is_inpaint=true, count=1; NEVER seedream-5-5). Higgsfield-only (WaveSpeed disabled)."
        )
    body = producer_writes_prompt(T._img_job_body(payload_arg))
    ij = body.setdefault("plan", {}).setdefault("image_job", {})
    ij["stage_3b"] = dict(j.get("stage_3b") or STAGE_3B_SPEC)
    if j.get("scene_split"):
        ij["scene_split"] = dict(j["scene_split"])
    ij["providers"] = {
        "order": ["higgsfield"],
        "higgsfield_model": SI.HF_MODEL.get(j.get("model") or "nano-banana-2.1", "nano_banana_2_1"),
        "stage_3b_model": STAGE_3B_SPEC["model"],
        "wavespeed_fallback": False,
    }
    return body


def run(live: bool, **kw) -> dict:
    p = plan(**kw)
    p["live"] = live
    if not live:
        _log({"cmd": "dry", "stop": p.get("stop"), "estimate": p.get("estimate")})
        return p
    import bridge_candidate.tools as T
    st = _state()
    for j in p["jobs"]:
        c = _caps()   # re-check right before every job
        if c["jobs_today"] + 1 > c["jobs_cap"] or c["today_usd"] + j["cap_usd"] > c["daily_cap"] or c["month_usd"] + j["cap_usd"] > c["monthly_cap"]:
            p["stop"] = "cap reached before sending: stopped"
            _log({"cmd": "live", "stop": p["stop"], "caps": c})
            break
        body = job_body(j)   # storycar-1203: no server prompt; the Image Producer writes it
        tok = open(TOKEN_FILE).read().strip()
        req = urllib.request.Request(BASE + "/bridge/api/jobs", method="POST", data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()
        st["sent"][body["job_id"]] = {"day": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "images": j["images"], "cap_usd": j["cap_usd"]}
        st.setdefault("used_inspo", []).extend(s["inspo_id"] for s in j["sources"] if s.get("inspo_id"))
        STATE.write_text(json.dumps(st, indent=1))
        _log({"cmd": "live", "job_id": body["job_id"], "images": j["images"], "cap_usd": j["cap_usd"]})
        _jobs_md(body["job_id"], j)
        try:
            refresh_ledger()
        except Exception:
            pass
        j["job_id"] = body["job_id"]
    if p.get("scenery_reposts"):
        RPL = SI._rpl()
        for sr in p["scenery_reposts"]:
            meta = [{"purpose": "scenery_daily", "kind": "scenery_repost", "source": sr["inspo_id"], "for_model": sr.get("for_model")}]
            res = RPL.stories_add([sr["file"]], by=f"scenery:{sr.get('by') or 'Story Picker'}", meta=meta, tone=False)
            with SI._locked() as d:
                d.setdefault("scenery", {})[sr["inspo_id"]] = {
                    "item": sr["inspo_id"], "file": sr["file"], **res,
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "sent": {"by": sr.get("by") or "Story Picker", "purpose": "scenery_daily", "model": sr.get("for_model")},
                }
            sr["reposted"] = True
            _log({"cmd": "live_scenery", "inspo_id": sr["inspo_id"], "file": sr["file"]})
    return p


# ---- [Coder 2026-11-10 storyrepeat] ledger of every Story image job's sources (the 14-day "used before" check reads it) ----
LEDGER = ROOT / "state" / "story_source_ledger.json"
LEDGER_LOCK = ROOT / "state" / ".story_source_ledger.lock"
ARTIFACTS = Path("/var/lib/dot-bridge/artifacts")
NOT_COUNTED = ("cancelled",)          # never blocks a source
COUNT_ONLY_IF_IMAGES = ("failed", "blocked")   # blocks only the sources whose image_NN file exists


def build_ledger() -> dict:
    """Read every image job from the bridge queue (read only) -> ledger dict. A job counts for the repeat check unless it was
    cancelled; a failed/blocked job counts only for the pictures that came back."""
    import sqlite3
    db = sqlite3.connect(f"file:{SI.QUEUE_DB}?mode=ro", uri=True, timeout=10)
    jobs = []
    try:
        rows = db.execute("SELECT job_id,state,created_at,payload FROM jobs WHERE job_id LIKE '%-img-%' ORDER BY created_at").fetchall()
    finally:
        db.close()
    for jid, state, created, payload in rows:
        try:
            p = json.loads(payload)
        except ValueError:
            continue
        ij = (p.get("plan") or {}).get("image_job")
        if not ij:
            continue
        via = str(p.get("requested_via") or "")
        fix_job = "-fix" in jid or "review fix" in via.lower()
        fx = set(ij.get("fix_remake_images") or [])
        srcs = []
        for i, s in enumerate(ij.get("sources") or [], 1):
            iid = s.get("inspo_id")
            if state in NOT_COUNTED:
                counts = False
            elif state in COUNT_ONLY_IF_IMAGES:
                counts = (ARTIFACTS / jid / f"image_{i:02d}.jpg").is_file()
            else:
                counts = True
            srcs.append({"n": i, "image": f"image_{i:02d}", "inspo_id": iid, "url": bool(s.get("url")) or None,
                         "handle": (iid or "").split(":")[0] or None, "purpose": s.get("purpose") or "regular",
                         "counts": counts, "fix_exempt": bool(fix_job or f"image_{i:02d}" in fx)})
        ts = float(created)
        jobs.append({"job_id": jid, "state": state, "ts": ts, "at": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                     "requested_via": via[:160], "fix_job": fix_job, "sources": srcs})
    return {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "jobs": jobs}


def render_jobs_md(led: dict) -> str:
    out = ["# Story image jobs: every job's sources (rebuilt every 2 min from the bridge queue; Coder 2026-11-10)",
           "Rule: a source used in a Story image job in the last 14 days is dropped from a new job; a Review Fix remake of that very picture is",
           "exempt and flagged. Cancelled jobs do not count; failed jobs count only for pictures that came back.",
           f"Updated {led['updated']}. Newest first.", ""]
    for j in sorted(led["jobs"], key=lambda x: -x["ts"]):
        extra = " FIX REMAKE job" if j.get("fix_job") else ""
        out.append(f"## {j['job_id']} ({j['state']}, {j['at']}{extra})")
        out.append(f"via: {j.get('requested_via') or '-'}")
        for s in j["sources"]:
            who = f"{s['handle']} {s['inspo_id']}" if s.get("inspo_id") else "(picture URL)"
            flags = (" [FIX remake, exempt]" if s.get("fix_exempt") else "") + ("" if s.get("counts", True) else " [not counted]")
            out.append(f"- {s['image']}: {who} ({s['purpose']}){flags}")
        out.append("")
    return "\n".join(out)


def refresh_ledger(dry: bool = False) -> dict:
    import fcntl
    import os
    import tempfile
    led = build_ledger()
    if dry:
        return {"jobs": len(led["jobs"]), "sources": sum(len(j["sources"]) for j in led["jobs"])}
    with LEDGER_LOCK.open("a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        for path, text in ((LEDGER, json.dumps(led, indent=1)), (JOBS_MD, render_jobs_md(led))):
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
    return {"jobs": len(led["jobs"]), "sources": sum(len(j["sources"]) for j in led["jobs"])}


def build_home_base_miami_batch(count: int = 6, cta_count: int = 2, start_idx: int = 0, model_id: str = "M1") -> dict:
    """Build a standalone 50/50 Home Base Bedroom / Miami candid Story batch (zero competitor rooms/outfits).

    Rotates M1 Scarlett's 6 locked wardrobe looks + mandatory Stage 3B seedream_v5_pro (Higgsfield-only).
    """
    n = max(1, int(count))
    c_left = max(0, min(int(cta_count), n))
    looks = _locked_looks_for(model_id)
    srcs = []
    hb_cnt = mia_cnt = 0
    for i in range(n):
        idx = start_idx + i
        is_cta = c_left > 0 and (i % 3 == 1 or (n - i) <= c_left)
        if is_cta:
            purpose = "cta"
            c_left -= 1
        else:
            purpose = "regular"
        spec = build_home_base_miami_spec(idx, purpose, None, looks, model_id=model_id)
        if spec["scene_bucket"] == "home_base_bedroom":
            hb_cnt += 1
        else:
            mia_cnt += 1
        srcs.append({
            "purpose": purpose,
            "source_mode": "pure_home_base_miami",
            **spec,
        })
    return {
        "kind": "home_base_miami",
        "model": "nano-banana-2.1",
        "images": len(srcs),
        "cta": sum(1 for s in srcs if s["purpose"] == "cta"),
        "scene_split": {"home_base_bedroom": hb_cnt, "miami_candid": mia_cnt},
        "model_looks": [lk["id"] for lk in looks],
        "provider_order": ["higgsfield"],
        "wavespeed_fallback": False,
        "stage_3b": dict(STAGE_3B_SPEC),
        "sources": srcs,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run", "refresh_ledger", "miami-plan"])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--account", default=DEFAULT_ACCOUNT)
    ap.add_argument("--max-jobs", type=int, default=2)
    ap.add_argument("--per-job", type=int, default=5)
    ap.add_argument("--count", type=int, default=6)
    ap.add_argument("--cta", type=int, default=2)
    a = ap.parse_args(argv)
    if a.cmd == "refresh_ledger":
        print(json.dumps(refresh_ledger(), indent=1))
        return 0
    if a.cmd == "miami-plan":
        print(json.dumps(build_home_base_miami_batch(count=a.count, cta_count=a.cta), indent=1, default=str))
        return 0
    if str(a.account or "").strip().lower() == "all":
        accts = []
        try:
            import models as _MD
            md = _MD.load()
            live_models = {k for k, v in (md.get("models") or {}).items() if (v or {}).get("status") not in ("draft", "retired")}
            seen_m = set()
            import slot_plan as _SP_FRZ
            for pid, info in sorted((md.get("accounts") or {}).items()):
                m = (info or {}).get("model")
                if m in live_models and m not in seen_m and str(pid).startswith("ig_zernio_") and not _SP_FRZ.is_frozen(m):
                    accts.append(pid)
                    seen_m.add(m)
        except Exception:
            pass
        try:
            import slot_plan as _SP_FRZ2
            if not _SP_FRZ2.is_frozen("M1") and DEFAULT_ACCOUNT not in accts:
                accts.insert(0, DEFAULT_ACCOUNT)
        except Exception:
            if DEFAULT_ACCOUNT not in accts:
                accts.insert(0, DEFAULT_ACCOUNT)
        results = [run(a.live and a.cmd == "run", account=pid, max_jobs=a.max_jobs, per_job=a.per_job) for pid in accts]
        print(json.dumps({"mode": "all_models", "accounts": accts, "results": results}, indent=1, default=str))
        return 0
    res = run(a.live and a.cmd == "run", account=a.account, max_jobs=a.max_jobs, per_job=a.per_job)
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
