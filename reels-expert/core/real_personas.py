"""Real-World Male-Psychology Persona Engine (realpersona-1210 — Vincent CEO directive Dec 10 2026).

Replaces abstract AI-slop labels ("Playful Teasing Digital Companion", "Interactive Validation Seeker",
"Compliant Fantasy Roleplay Partner") with the real-world female archetypes men instantly sort a girl
into in 0.5 seconds, grounded in:
  - Real-world male psychology (Attainable Girl Next Door vs Aspirational Polished Baddie x Real World/Tribe)
  - Vincent's positioning_gold.json + live watched creator bios, highlights, grids, outfits & hair
  - AMA 1.0 Model Positioning (Attainability -> ICP/USP -> Character Depth/World -> Visual Stack)
  - Feed Cohesion / Visual Identity Log (3-5 repeatable locations, lighting palette, fashion & hair DNA)

Clean Separation of Concerns (NEVER mix):
  1. Hardware (Face / Body / Ethnicity / Standout Trait) -> Model Birth Studio
  2. Persona (Who She Is & Her World across BOTH halves: Profile Half [IG Grid/Carousels/Highlights/Bio]
              + Reel Half [Outfits/Hair/Feeling]) -> THIS MODULE
  3. Content (Desire x Format: V-1..V-8) -> Stage A & Verticals
"""
from __future__ import annotations

import json
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"

_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL_S = 90.0

# Hard anti-slop banlist: NEVER emit these ChatGPT abstractions as Persona names anywhere.
BANNED_SLOP_PHRASES: tuple[str, ...] = (
    "digital companion",
    "validation seeker",
    "content creator",
    "roleplay partner",
    "mission partner",
    "internet confidante",
    "bedroom confidante",
    "muse of leisure",
    "provocateur",
    "temptress",
    "bedtime caregiver",
    "campus heartbreaker",
    "homewrecker",
    "creative muse",
    "fetish muse",
    "flirtatious companion",
    "compliant fantasy",
    "seeking validation",
    "age-gap tease",
)

# 10 Real-World Male-Psychology Persona Buckets
# Every bucket describes WHO SHE IS in real life + HER VISUAL WORLD (never a Desire or Reel hook).
PERSONA_BUCKETS: list[dict[str, Any]] = [
    {
        "id": "gnd_everyday",
        "label": "Girl Next Door",
        "short": "Girl Next Door",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Cute, natural, approachable — feels like a real girl he could actually date.",
        "icp_wallet": "Broad US mass male appeal (high trust, lowest AI skepticism, strong chat conversion).",
        "fashion_dna": "Fitted tanks, hoodies, baby tees, denim shorts, casual sundresses, minimal jewelry.",
        "hair_dna": "Natural loose waves, messy bun, effortless straight hair, minimal/clean makeup.",
        "feeling_dna": "Casual, candid, unpolished iPhone Smart HDR — driver's-seat car, home mirror, everyday errands.",
        "typical_locations": ["Driver's seat of car", "Messy bedroom mirror", "Kitchen/living room", "Coffee run / Target parking lot"],
        "typical_bio": "Age + US city/state + 1 playful casual line + subtle highlight/story nudge.",
        "typical_highlights": ["me", "life", "here 👀"],
    },
    {
        "id": "glamour_baddie",
        "label": "Polished Baddie",
        "short": "Polished Baddie",
        "polish": "aspirational_baddie",
        "polish_label": "Polished Baddie",
        "male_bucket": "Out-of-his-league stunner giving him direct attention — aspirational curves & glam.",
        "icp_wallet": "Aspirational spenders & high-ticket whales chasing an upgrade fantasy.",
        "fashion_dna": "Curve-hugging mini dresses, corsets, sleek bodysuits, lace camisoles, going-out sets.",
        "hair_dna": "Glossy blowout, sleek styled waves, full soft-glam makeup, polished nails.",
        "feeling_dna": "Confident, elevated nightlife/luxury feel — upscale apartment, dinner bar, luxury car, flash night shots.",
        "typical_locations": ["Upscale apartment / mirror", "Night-out dinner / bar", "Luxury car passenger/driver", "Hotel / balcony golden hour"],
        "typical_bio": "Age + heritage/curves flex + short confident line + story/highlight CTA.",
        "typical_highlights": ["me ✨", "nights", "vip / here 🔗"],
    },
    {
        "id": "travel_beach",
        "label": "Travel / Beach",
        "short": "Travel / Beach",
        "polish": "aspirational_baddie",
        "polish_label": "Polished Baddie",
        "male_bucket": "Jet-set vacation, resort pool, & beach bikini lifestyle (NOT just a US city bio tag).",
        "icp_wallet": "Aspirational US buyers chasing vacation escape & bikini curves.",
        "fashion_dna": "String bikinis, resort cover-ups, vacation sundresses, sunglasses.",
        "hair_dna": "Sun-lit beach waves or sleek dark hair, sun-kissed glow.",
        "feeling_dna": "Bright beach, resort pool, tropical/vacation travel dumps & highlights.",
        "typical_locations": ["Resort pool deck", "Ocean beach / golden hour", "Hotel balcony", "Vacation café"],
        "typical_bio": "Travel / beach lifestyle + destinations ✈️🏝️ + story/highlight CTA.",
        "typical_highlights": ["travel ✈️", "beach 🏝️", "here 💙"],
    },
    {
        "id": "college_campus",
        "label": "College Girl",
        "short": "College Girl",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Young, real American college girl — campus anchor destroys 'fake AI bot' doubt.",
        "icp_wallet": "Huge US male trust & nostalgia pull (high PVR + strong older-male whale pull).",
        "fashion_dna": "Varsity/college hoodies, fitted tanks, dorm loungewear, pleated skirts, casual streetwear.",
        "hair_dna": "Effortless straight/wavy hair, claw-clip updos, light everyday makeup.",
        "feeling_dna": "Youthful, candid campus/dorm/apartment energy, student car, late-night study breaks.",
        "typical_locations": ["College apartment / dorm", "Campus walkway / quad", "Car before/after class", "Local coffee shop"],
        "typical_bio": "19-21 • @sdsu / @ucla / @univmiami 🇺🇸 + short cheeky line.",
        "typical_highlights": ["my life", "campus", "here ;)"],
    },
    {
        "id": "goth_alt",
        "label": "Goth / Alt Girl",
        "short": "Goth / Alt",
        "polish": "aspirational_baddie",
        "polish_label": "Polished Baddie",
        "male_bucket": "Dark, edgy alt/goth girl — taboo allure, cult obsession, unmistakable feed vibe.",
        "icp_wallet": "Lower-competition cult fanbase with intense retention & high whale LTV.",
        "fashion_dna": "All-black outfits, fishnets, corsets, leather, dark lace, chokers, oversized band tees.",
        "hair_dna": "Jet-black straight/layered hair or dark streaks, winged liner, moody dark contrast.",
        "feeling_dna": "Dim LED bedroom, moody dark-toned palette, low-light flash, strong cohesive universe.",
        "typical_locations": ["Dim LED / dark bedroom", "Night street / parking garage", "Moody mirror", "Dark car interior"],
        "typical_bio": "Age • City | dark/playful one-liner 🖤 + highlight CTA.",
        "typical_highlights": ["me 🖤", "fits", "secrets"],
    },
    {
        "id": "gamer_cosplay",
        "label": "Gamer / Cosplay Girl",
        "short": "Gamer / Cosplay",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Hot gamer/cosplay girlfriend — shares his exact hobby & triggers instant fantasy.",
        "icp_wallet": "Chronically-online gamers & anime fans (massive subscription & PPV conversion).",
        "fashion_dna": "Oversized hoodies + bikini contrast, bunny/anime/character cosplays, cute fitted sets.",
        "hair_dna": "Long dark/styled hair, cute bangs or character wigs, soft kawaii/e-girl glam.",
        "feeling_dna": "Gaming desk/RGB glow, cozy bedroom, playful costume transformations.",
        "typical_locations": ["Gaming desk / PC setup", "Bedroom mirror", "Cozy couch with controller", "Convention / hotel room"],
        "typical_bio": "ur gamer gf / Twitch / cosplay line + story/highlight CTA.",
        "typical_highlights": ["cosplay", "setup", "here 🔗"],
    },
    {
        "id": "gym_fitness",
        "label": "Gym / Fitness Girl",
        "short": "Gym / Fitness",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Fit, disciplined gym girl with crazy physique — tight athletic look & real routine.",
        "icp_wallet": "Fitness/athletic US men + body-driven spenders.",
        "fashion_dna": "Matching sports-bra + scrunch leggings sets, fitted athletic tanks, zip-up gym jackets.",
        "hair_dna": "High ponytail, sleek bun, or loose post-workout waves, fresh natural glow.",
        "feeling_dna": "Gym mirror lighting, parking-lot post-workout car selfies, healthy lifestyle routine.",
        "typical_locations": ["Gym mirror / locker room", "Post-workout car seat", "Home kitchen / smoothie", "Outdoor walk / stairs"],
        "typical_bio": "City | gym & travel 💪 + casual CTA.",
        "typical_highlights": ["gym 💪", "me", "here 🔗"],
    },
    {
        "id": "country_outdoors",
        "label": "Country / Outdoors / Sports",
        "short": "Country / Outdoors",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Down-to-earth country, farm, surf, golf, or sports girl — zero fake city drama.",
        "icp_wallet": "#1 highest-wallet US demographic: older white, suburban, Southern/Midwest/blue-collar men.",
        "fashion_dna": "Denim shorts, flannel/crop tops, cowboy boots, golf/tennis skirts, surf/truck/sport gear.",
        "hair_dna": "Sun-lit natural waves, baseball cap ponytail, fresh minimal makeup.",
        "feeling_dna": "Overcast/natural US outdoors, pickup truck cab, ranch/golf/beach/stadium — sky-high US%.",
        "typical_locations": ["Pickup truck / SUV cab", "Outdoors / porch / ranch", "Golf course / sports field / surf", "Suburban backyard"],
        "typical_bio": "TX / Midwest / Surf / Farm girl 🤠🌾 + playful line.",
        "typical_highlights": ["life 🌾", "outdoors", "me 🤍"],
    },
    {
        "id": "job_uniform",
        "label": "Job / Uniform Fantasy",
        "short": "Job / Uniform",
        "polish": "attainable_gnd",
        "polish_label": "Everyday Natural",
        "male_bucket": "Real-world working girl (nurse, flight attendant, waitress, office) — built-in taboo.",
        "icp_wallet": "High-intent taboo & roleplay whales (easiest DM chatting hooks & repeatable world).",
        "fashion_dna": "Fitted medical scrubs, waitress/server apron, flight-attendant/office blouse, off-duty loungewear.",
        "hair_dna": "Work-neat ponytail/claw clip on shift, let-down waves after shift.",
        "feeling_dna": "Break-room / locker mirror, car before/after shift, 'don't tell my boss' realism.",
        "typical_locations": ["Car before/after shift", "Work mirror / hallway", "Home decompressing after work", "Hotel layover / coffee stop"],
        "typical_bio": "City | Age | nurse / flight attendant / server ('if u know me from work no u dont').",
        "typical_highlights": ["work 🩺", "off duty", "here 👀"],
    },
]

BUCKET_BY_ID: dict[str, dict[str, Any]] = {b["id"]: b for b in PERSONA_BUCKETS}

# Direct mapping from Vincent's positioning_gold.json labels -> clean real-world bucket IDs
GOLD_TO_BUCKET: dict[str, str] = {
    "everyday": "gnd_everyday",
    "glamour": "glamour_baddie",
    "travel_beach": "travel_beach",
    "city_lifestyle": "glamour_baddie",
    "goth_alt": "goth_alt",
    "alt_performance": "goth_alt",
    "cosplay": "gamer_cosplay",
    "anime": "gamer_cosplay",
    "fitness": "gym_fitness",
    "occupation": "job_uniform",
    "sports_entertainment": "country_outdoors",
    "fashion_sporty": "country_outdoors",
    "hobby_host": "country_outdoors",
    "cooking_host": "gnd_everyday",
    "quirky_conversational": "gnd_everyday",
}


def is_slop_name(name: str) -> bool:
    low = str(name or "").strip().lower()
    if not low:
        return True
    return any(p in low for p in BANNED_SLOP_PHRASES)


def _cached(key: str, loader, ttl: float = _CACHE_TTL_S):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and (now - hit[0]) < ttl:
        return hit[1]
    val = loader()
    _CACHE[key] = (now, val)
    return val


def invalidate_cache() -> None:
    _CACHE.clear()


def _rjson(path: Path, default: Any):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wjson_atomic(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + f".tmp.{int(time.time() * 1000)}")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_handle(h: Any) -> str:
    return str(h or "").strip().lstrip("@").lower()


def _norm_ethnic(raw: str) -> str:
    s = str(raw or "").strip().lower()
    if any(w in s for w in ("latina", "latino", "hispanic", "mexican", "colombian", "chicana", "🇨🇴", "🇲🇽")):
        return "latina"
    if any(w in s for w in ("asian", "korean", "chinese", "japanese", "vietnamese", "thai", "cambod", "🇰🇭", "🇻🇳", "🇨🇳")):
        return "asian"
    if any(w in s for w in ("white", "caucasian", "european")):
        return "white"
    if any(w in s for w in ("black", "african", "ebony")):
        return "black"
    return ""


def _short_sentence(txt: str, limit: int = 120) -> str:
    s = re.sub(r"\s+", " ", str(txt or "")).strip()
    if not s:
        return ""
    # Strip verbose lead-ins from old Gemini descriptions
    s = re.sub(
        r"^(She\s+(?:typically\s+|frequently\s+|often\s+)?(?:wears|presents\s+herself\s+(?:as|with)|presents|uses|favors|maintains)\s+)",
        "",
        s,
        flags=re.I,
    )
    if s:
        s = s[0].upper() + s[1:]
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;.") + "…"


def _split_fashion_hair(oh: str) -> tuple[str, str]:
    raw = re.sub(r"\s+", " ", str(oh or "")).strip()
    if not raw:
        return "", ""
    parts = re.split(r";\s*|\.\s+|\bpaired with\b|\bwith her hair\b", raw, maxsplit=1, flags=re.I)
    fashion = _short_sentence(parts[0], 95)
    hair = _short_sentence(parts[1], 85) if len(parts) > 1 else ""
    if not hair and "hair" in raw.lower():
        m = re.search(r"([^.;,]*hair[^.;]*)", raw, re.I)
        if m:
            hair = _short_sentence(m.group(1), 85)
    return fashion, hair


def classify_creator_signals(
    handle: str,
    *,
    bio: str = "",
    highlights: list[str] | None = None,
    outfit_hair: str = "",
    presentation: str = "",
    gold_persona: str = "",
    look_family: str = "",
    captions_blob: str = "",
) -> dict[str, Any]:
    """Deterministically classify a creator into clean real-world male-psychology Persona buckets."""
    h = _norm_handle(handle)
    bio_l = str(bio or "").lower()
    hl_str = " ".join(str(x or "") for x in (highlights or [])).lower()
    oh_l = str(outfit_hair or "").lower()
    pres_l = str(presentation or "").lower()
    cap_l = str(captions_blob or "").lower()
    all_txt = f"{h} {bio_l} {hl_str} {oh_l} {pres_l} {cap_l}"
    bio_hl = f"{bio_l} {hl_str}"

    # 1. Detect secondary / explicit world tags from real-world evidence
    scores: dict[str, float] = {b["id"]: 0.0 for b in PERSONA_BUCKETS}

    # Explicit Job / Uniform fantasy
    if any(w in bio_hl for w in ("nurse", "🩺", "☤", "flight attendant", "air hostess", "waitress", "hooters", "bartender", "teacher", "office", "scrubs")):
        scores["job_uniform"] += 5.0
    elif any(w in f"{oh_l} {pres_l}" for w in ("nurse", "uniforms", "scrubs", "waitress", "flight attendant", "secretary", "teacher")):
        scores["job_uniform"] += 3.5

    # Explicit College / Campus girl
    if any(w in bio_hl for w in ("@ucla", "ucla", "@sdsu", "sdsu", "@univmiami", "university of", "@umntwincities", "college", "campus", "dorm", "sorority", "fiu", "asu", "fsu")):
        scores["college_campus"] += 5.0

    # Explicit Country / Outdoors / Sports girl
    if any(w in bio_hl for w in ("farm", "🌾", "🐴", "🤠", "yihaaa", "dallas", "tx |", "texas", "ranch", "hiking", "bouldering", "free diving", "surf", "golf", "⛳", "hunting", "country girl", "tomboy")):
        scores["country_outdoors"] += 4.8
    elif any(w in f"{oh_l} {pres_l}" for w in ("farm-appropriate", "rustic", "outdoorsy", "sports field", "cowboy", "ranch", "surfboard")):
        scores["country_outdoors"] += 3.2

    # Explicit Gamer / Cosplay / Anime girl
    if any(w in bio_hl for w in ("twitch", "gamer", "cosplay", "anime", "chronically online", "discord", "uwu", "⪩")):
        scores["gamer_cosplay"] += 5.0
    elif any(w in f"{oh_l} {pres_l}" for w in ("cosplay", "costumes", "bunny", "schoolgirl", "gaming", "anime", "cheer costume")):
        scores["gamer_cosplay"] += 3.4

    # Explicit Goth / Alt girl
    if any(w in bio_hl for w in ("nightmare", "goth", "vampire", "emo ", "alt girl", "metal")):
        scores["goth_alt"] += 5.5
    elif "🖤" in bio_hl:
        scores["goth_alt"] += 4.2
    if any(w in f"{oh_l} {pres_l}" for w in ("'dark' allure", "dark, edgy", "goth", "e-girl", "fishnet", "choker")):
        scores["goth_alt"] += 3.2

    # Explicit Gym / Fitness girl
    if any(w in bio_hl for w in ("gym", "🏋", "💪", "fitness", "pilates", "workout", "athlete")):
        scores["gym_fitness"] += 4.5
    elif any(w in f"{oh_l} {pres_l}" for w in ("gym sets", "gym culture", "gym attire", "locker room")):
        scores["gym_fitness"] += 3.0

    # True Travel / Beach lifestyle ONLY (never triggered merely by a US city geo tag like Miami/LA/FL!)
    if any(w in bio_hl for w in ("travel", "✈️", "🏝", "bikini", "surf", "yacht", "resort", "island")):
        if not any(w in bio_hl for w in ("gym", "🏋", "💪")):
            scores["travel_beach"] += 4.2
    elif any(w in f"{pres_l}" for w in ("beach-vacation", "vacation lifestyle", "resort", "tropical")):
        scores["travel_beach"] += 2.6

    # Polish level: Everyday Natural (attainable_gnd) vs Polished Baddie (aspirational_baddie)
    baddie_pts = 0.0
    gnd_pts = 0.0
    for w in ("polished", "highly curated", "baddie", "glamour", "luxury", "sports cars", "upscale", "mini-dress", "short dresses", "tight dresses", "cut-out dresses", "bodysuits", "high-status", "hyper-feminine", "curves", "high-end", "expensive-looking", "slip dresses", "lace-trimmed", "physical appeal", "emphasize her figure", "miami-style"):
        if w in f"{oh_l} {pres_l} {bio_hl}":
            baddie_pts += 1.2
    for w in ("casual", "unpolished", "low-production", "low-effort", "low-maintenance", "girl next door", "girl-next-door", "relatable", "driver's seat", "hoodies", "tank tops", "sweatshirts", "everyday", "unfiltered", "messy", "authentic", "dim lighting", "loungewear"):
        if w in f"{oh_l} {pres_l} {bio_hl}":
            gnd_pts += 1.0

    if baddie_pts >= gnd_pts + 1.0:
        scores["glamour_baddie"] += 3.0
    elif gnd_pts >= baddie_pts:
        scores["gnd_everyday"] += 2.6
    else:
        scores["gnd_everyday"] += 1.5
        scores["glamour_baddie"] += 1.8

    # Respect Vincent's positioning_gold.json strongly when present!
    gold_key = str(gold_persona or "").strip().lower()
    gold_bucket = GOLD_TO_BUCKET.get(gold_key, "")
    if gold_bucket:
        if gold_bucket in ("goth_alt", "gamer_cosplay", "gym_fitness", "job_uniform", "travel_beach", "country_outdoors"):
            scores[gold_bucket] += 4.5
        elif gold_bucket == "glamour_baddie":
            scores["glamour_baddie"] += 3.2
            baddie_pts += 2.0
        elif gold_bucket == "gnd_everyday":
            scores["gnd_everyday"] += 2.0
            gnd_pts += 1.5

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    primary = ranked[0][0]
    if ranked[0][1] <= 0.1:
        primary = "gnd_everyday"

    secondary = [bid for bid, sc in ranked[1:4] if sc >= 2.2 and bid != primary][:2]

    # Final polish classification
    bucket_default_polish = BUCKET_BY_ID[primary]["polish"]
    if baddie_pts >= gnd_pts + 1.5 or primary == "glamour_baddie":
        polish = "aspirational_baddie"
    elif gnd_pts >= baddie_pts + 1.0:
        polish = "attainable_gnd"
    else:
        polish = bucket_default_polish

    polish_label = "Polished Baddie" if polish == "aspirational_baddie" else "Everyday Natural"
    fashion_sum, hair_sum = _split_fashion_hair(outfit_hair)
    feeling_sum = _short_sentence(presentation, 115)

    return {
        "handle": h,
        "primary_persona": primary,
        "primary_label": BUCKET_BY_ID[primary]["label"],
        "primary_short": BUCKET_BY_ID[primary]["short"],
        "secondary_personas": secondary,
        "secondary_labels": [BUCKET_BY_ID[s]["short"] for s in secondary if s in BUCKET_BY_ID],
        "polish": polish,
        "polish_label": polish_label,
        "ethnic": _norm_ethnic(f"{look_family} {bio}"),
        "gold_persona": gold_key or None,
        "fashion_summary": fashion_sum or BUCKET_BY_ID[primary]["fashion_dna"][:90],
        "hair_summary": hair_sum or BUCKET_BY_ID[primary]["hair_dna"][:80],
        "feeling_summary": feeling_sum or BUCKET_BY_ID[primary]["feeling_dna"][:100],
    }


_HANDLE_URL_RE = re.compile(r"instagram\.com/([A-Za-z0-9._]{2,40})/(?:reel|reels|p)/", re.I)


def _creator_view_metrics(state_dir: Path = STATE) -> dict[str, dict[str, Any]]:
    """Standalone view/engagement aggregator from market_board_cache.json (zero dependency on peer_positioning)."""
    def _load() -> dict[str, dict[str, Any]]:
        mb = _rjson(state_dir / "market_board_cache.json", {}).get("market") or {}
        by_h_views: dict[str, list[int]] = {}
        by_h_eng: dict[str, list[float]] = {}

        def walk(o: Any) -> None:
            if isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                if "views" in o and ("handle" in o or "url" in o):
                    h = _norm_handle(o.get("handle"))
                    if not h:
                        m = _HANDLE_URL_RE.search(str(o.get("url") or o.get("reel_url") or ""))
                        if m:
                            h = m.group(1).lower()
                    v = o.get("views")
                    if h and isinstance(v, (int, float)) and v >= 0:
                        by_h_views.setdefault(h, []).append(int(v))
                        er = o.get("engagement_rate")
                        if isinstance(er, (int, float)) and er >= 0:
                            by_h_eng.setdefault(h, []).append(float(er))
                else:
                    for val in o.values():
                        if isinstance(val, (list, dict)):
                            walk(val)

        walk(mb)
        out: dict[str, dict[str, Any]] = {}
        for h, vs in by_h_views.items():
            engs = by_h_eng.get(h) or []
            out[h] = {
                "med_views": int(round(statistics.median(vs))) if vs else 0,
                "tot_views": sum(vs),
                "n_reels": len(vs),
                "eng_pct": round(sum(engs) / len(engs), 2) if engs else 0.0,
            }
        return out

    return _cached(f"creator_view_metrics:{state_dir}", _load, ttl=180.0)


def _model_ethnic_standalone(model_id: str, state_dir: Path = STATE) -> str:
    """Read model ethnicity directly from models.json (zero dependency on peer_positioning)."""
    mid = str(model_id or "M1").strip().upper()
    md = _rjson(state_dir / "models.json", {})
    m = (md.get("models") or {}).get(mid) or {}
    ws = m.get("workshop") if isinstance(m.get("workshop"), dict) else {}
    pvs = ws.get("persona_versions") or []
    look = (pvs[-1].get("look") if pvs and isinstance(pvs[-1], dict) else {}) or {}
    offer = m.get("offer") if isinstance(m.get("offer"), dict) else {}
    blob = " ".join([
        str(look.get("ethnic") or look.get("ethnicity") or look.get("look_family") or ""),
        str(offer.get("position_text") or ""),
        str(offer.get("brand_core_text") or ""),
        str(m.get("note") or ""),
        json.dumps(m.get("brand_core") or "", ensure_ascii=False),
    ])
    return _norm_ethnic(blob)


def all_creator_personas(state_dir: Path = STATE) -> dict[str, dict[str, Any]]:
    """Classify every known market creator across persona_map, positioning_gold, carousel_sources & frames."""
    def _build() -> dict[str, dict[str, Any]]:
        pm = _rjson(state_dir / "persona_map.json", {})
        pg = (_rjson(state_dir / "positioning_gold.json", {}).get("creators") or {})
        vp = (_rjson(state_dir / "vision_personas.json", {}).get("creators") or {})
        csp = (_rjson(state_dir / "creator_screen_profiles.json", {}).get("profiles") or {})
        cs = _rjson(state_dir / "carousel_sources.json", {})
        reads = (pm.get("reads") or {}).get("2") or (pm.get("reads") or {}).get("1") or {}
        profs = pm.get("profile") or {}
        metrics_by_h = _creator_view_metrics(state_dir=state_dir)

        # Collect carousel counts & sample captions per creator
        car_by_h: dict[str, list[dict[str, Any]]] = {}
        for code, post in (cs.get("posts") or {}).items():
            if not isinstance(post, dict):
                continue
            ch = _norm_handle(post.get("creator"))
            if not ch:
                continue
            car_by_h.setdefault(ch, []).append({
                "code": code,
                "likes": int(post.get("likes") or 0),
                "slides": int(post.get("slides") or post.get("slides_n") or 0),
                "caption": str(post.get("caption") or "")[:120],
            })

        # Numeric handle display mapping from outfit dedup cache if present
        dedup_cache = _rjson(state_dir / "outfit_dedup_cache.json", {})
        disp_map = dedup_cache.get("display_handles") or {}
        reverse_disp: dict[str, str] = {}
        for raw_h, disp_h in disp_map.items():
            rh = _norm_handle(raw_h)
            dh = _norm_handle(disp_h)
            if rh and dh and rh != dh:
                reverse_disp[rh] = dh

        all_handles: set[str] = set()
        for src in (vp, reads, profs, pg, csp, metrics_by_h, car_by_h):
            all_handles.update(_norm_handle(k) for k in src.keys() if _norm_handle(k))
        # Also include numeric display handles
        for dh in reverse_disp.values():
            all_handles.add(dh)

        out: dict[str, dict[str, Any]] = {}
        for h in sorted(all_handles):
            rd = reads.get(h) or {}
            pr = profs.get(h) or {}
            gd = pg.get(h) or {}
            vd = vp.get(h) or {}
            sp = csp.get(h) or {}
            mt = metrics_by_h.get(h) or {}
            cars = sorted(car_by_h.get(h) or [], key=lambda x: -x["likes"])

            bio = str(pr.get("bio") or sp.get("bio") or "").strip()
            hls = list(pr.get("highlights") or [])
            cap_blob = " ".join(c["caption"] for c in cars[:4])
            has_signal = bool(vd or rd or pr or gd or bio or cap_blob or mt.get("med_views"))
            if not has_signal:
                continue
            cls = classify_creator_signals(
                h,
                bio=bio,
                highlights=hls,
                outfit_hair=str(rd.get("outfit_hair") or ""),
                presentation=str(rd.get("presentation") or ""),
                gold_persona=str(gd.get("persona") or ""),
                look_family=str(rd.get("look_family") or mt.get("ethnic") or ""),
                captions_blob=cap_blob,
            )
            # Authoritative eye-verified vision_personas.json ALWAYS overrides regex/gold guesses!
            if vd and vd.get("primary_persona") in BUCKET_BY_ID:
                v_prim = vd["primary_persona"]
                v_pol = vd.get("polish") or BUCKET_BY_ID[v_prim]["polish"]
                v_secs = [s for s in (vd.get("secondary_personas") or []) if s in BUCKET_BY_ID and s != v_prim]
                cls["primary_persona"] = v_prim
                cls["primary_label"] = BUCKET_BY_ID[v_prim]["label"]
                cls["primary_short"] = BUCKET_BY_ID[v_prim]["short"]
                cls["secondary_personas"] = v_secs
                cls["secondary_labels"] = [BUCKET_BY_ID[s]["short"] for s in v_secs]
                cls["polish"] = v_pol
                cls["polish_label"] = "Polished Baddie" if v_pol == "aspirational_baddie" else "Everyday Natural"
                if vd.get("ethnic"):
                    cls["ethnic"] = str(vd["ethnic"])
                if vd.get("chips"):
                    cls["vision_chips"] = list(vd["chips"])
                cls["eye_verified"] = True
            else:
                cls["eye_verified"] = False
            if not cls["ethnic"] and mt.get("ethnic"):
                cls["ethnic"] = str(mt.get("ethnic") or "")

            cls["bio"] = bio
            cls["highlights"] = hls
            cls["highlights_n"] = int(pr.get("highlights_n") or len(hls))
            cls["grid_mix"] = pr.get("grid_mix") or {}
            cls["link_host"] = str(pr.get("link_host") or "")
            cls["med_views"] = int(mt.get("med_views") or 0)
            cls["tot_views"] = int(mt.get("tot_views") or 0)
            cls["n_reels"] = int(mt.get("n_reels") or 0)
            cls["eng_pct"] = float(mt.get("eng_pct") or 0.0)
            cls["carousel_count"] = len(cars)
            cls["top_carousel_codes"] = [c["code"] for c in cars[:4]]
            cls["has_deep_read"] = bool(rd or pr or gd)
            out[h] = cls

        # Alias numeric handles -> their resolved display_handle record
        for rh, dh in reverse_disp.items():
            if dh in out and rh not in out:
                out[rh] = dict(out[dh], raw_handle=rh, display_handle=dh)
        return out

    key = f"all_creator_personas:{state_dir}"
    return _cached(key, _build)


def creator_persona(handle: str, state_dir: Path = STATE) -> dict[str, Any] | None:
    h = _norm_handle(handle)
    if not h:
        return None
    return all_creator_personas(state_dir).get(h)


def _resolve_account_override(
    account: str | None,
    overrides: dict[str, Any],
    md: dict[str, Any],
) -> tuple[str, str]:
    """Resolve an optional account (profile_id or @handle) to (matched_key, persona_bucket_id)."""
    raw = str(account or "").strip()
    if not raw or not isinstance(overrides, dict) or not overrides:
        return "", ""
    norm_map = {str(k).strip().lstrip("@").lower(): str(v).strip().lower() for k, v in overrides.items() if k and v}
    cand = raw.lstrip("@").lower()
    if cand in norm_map and norm_map[cand] in BUCKET_BY_ID:
        return cand, norm_map[cand]
    # Also resolve profile_id <-> @handle via models.json["accounts"]
    accts = md.get("accounts") if isinstance(md.get("accounts"), dict) else {}
    for pid, ainfo in accts.items():
        if not isinstance(ainfo, dict):
            continue
        p_low = str(pid).strip().lower()
        h_low = str(ainfo.get("handle") or "").strip().lstrip("@").lower()
        if cand in (p_low, h_low):
            for probe in (p_low, h_low):
                if probe and probe in norm_map and norm_map[probe] in BUCKET_BY_ID:
                    return probe, norm_map[probe]
    return "", ""


def get_model_target_persona(
    model_id: str,
    state_dir: Path = STATE,
    *,
    account: str | None = None,
) -> dict[str, Any]:
    """Read the model's locked real-world Target Persona & Visual Identity Log from state/models.json.

    When `account` (profile_id or @handle) is passed and present in `target_persona.account_overrides`,
    that account's split-test Persona overrides the model default cleanly (Gap #2).
    """
    mid = str(model_id or "M1").strip().upper()
    md = _rjson(state_dir / "models.json", {})
    m = (md.get("models") or {}).get(mid) or {}
    tp = m.get("target_persona")
    if isinstance(tp, dict) and tp.get("primary") in BUCKET_BY_ID:
        overrides = dict(tp.get("account_overrides") or {})
        ov_key, ov_bucket = _resolve_account_override(account, overrides, md)
        primary = ov_bucket or tp["primary"]
        sec = "" if ov_bucket else (tp.get("secondary") if tp.get("secondary") in BUCKET_BY_ID else "")
        b = BUCKET_BY_ID[primary]
        vil = tp.get("visual_identity_log") if isinstance(tp.get("visual_identity_log"), dict) else {}
        eff_polish = b["polish"] if ov_bucket else (tp.get("polish") or b["polish"])
        eff_locs = list(b["typical_locations"][:4]) if ov_bucket else list(vil.get("locations") or b["typical_locations"][:4])
        return {
            "locked": True,
            "primary": primary,
            "primary_label": b["label"],
            "secondary": sec,
            "secondary_label": BUCKET_BY_ID[sec]["label"] if sec else "",
            "polish": eff_polish,
            "polish_label": "Polished Baddie" if eff_polish == "aspirational_baddie" else "Everyday Natural",
            "visual_identity_log": {
                "locations": eff_locs,
                "lighting_palette": b["feeling_dna"] if ov_bucket else str(vil.get("lighting_palette") or b["feeling_dna"]),
                "usp": str(vil.get("usp") or ""),
                "fashion_dna": b["fashion_dna"] if ov_bucket else str(vil.get("fashion_dna") or b["fashion_dna"]),
                "hair_dna": b["hair_dna"] if ov_bucket else str(vil.get("hair_dna") or b["hair_dna"]),
            },
            "account_overrides": overrides,
            "account_override_active": bool(ov_bucket),
            "account_override_key": ov_key or None,
            "updated_at": tp.get("updated_at"),
            "updated_by": tp.get("updated_by"),
        }

    # Smart unlocked recommendation based on existing brand_core / identity
    bc = m.get("brand_core") if isinstance(m.get("brand_core"), dict) else {}
    bc_txt = json.dumps(bc, ensure_ascii=False).lower()
    if mid == "M2" or any(w in bc_txt for w in ("san diego", "socal", "latina")):
        rec_primary = "glamour_baddie"
        rec_secondary = "gnd_everyday"
        rec_usp = "Soft Girl-Next-Door 21yo Latina face + Polished Baddie curves & jet-black hair"
    else:
        rec_primary = "gnd_everyday"
        rec_secondary = ""
        rec_usp = "Soft blonde girl-next-door with candid car/bedroom warmth"
    b = BUCKET_BY_ID[rec_primary]
    return {
        "locked": False,
        "recommended_primary": rec_primary,
        "recommended_secondary": rec_secondary,
        "primary": rec_primary,
        "primary_label": b["label"],
        "secondary": rec_secondary,
        "secondary_label": BUCKET_BY_ID[rec_secondary]["label"] if rec_secondary else "",
        "polish": b["polish"],
        "polish_label": b["polish_label"],
        "visual_identity_log": {
            "locations": list(b["typical_locations"][:4]),
            "lighting_palette": b["feeling_dna"],
            "usp": rec_usp,
            "fashion_dna": b["fashion_dna"],
            "hair_dna": b["hair_dna"],
        },
        "account_overrides": {},
        "account_override_active": False,
        "account_override_key": None,
        "updated_at": None,
        "updated_by": None,
    }


def persona_generation_policy(
    model_id: str,
    *,
    format_kind: str = "talking",
    account: str | None = None,
    state_dir: Path = STATE,
) -> dict[str, Any]:
    """Format-aware Persona & Repeatable-Location policy (Vincent CEO rule Dec 10 2026):
      - Solo Talking Heads, Carousels, Highlights & Daily Stories -> USE her locked 3-5 repeatable locations.
      - Multi-Cam / POV Skits & Outdoor Action formats -> KEEP the proven competitor setting (with US cues),
        applying ONLY her Persona wardrobe/hair/polish so the physical comedy premise stays intact.
    """
    tp = get_model_target_persona(model_id, state_dir=state_dir, account=account)
    vil = tp.get("visual_identity_log") or {}
    fk = str(format_kind or "talking").strip().lower()
    use_locs = fk in ("talking", "talking_head", "carousel", "story", "stories", "highlight", "highlights")
    return {
        "model_id": str(model_id or "M1").strip().upper(),
        "account": str(account or "") or None,
        "format_kind": fk,
        "persona_id": tp["primary"],
        "persona_label": tp["primary_label"],
        "secondary_persona_id": tp.get("secondary") or None,
        "polish": tp["polish"],
        "polish_label": tp["polish_label"],
        "account_override_active": bool(tp.get("account_override_active")),
        "use_repeatable_locations": use_locs,
        "background_policy": "use_model_repeatable_locations" if use_locs else "keep_competitor_setting_with_us_cues",
        "repeatable_locations": list(vil.get("locations") or []) if use_locs else [],
        "fashion_dna": str(vil.get("fashion_dna") or ""),
        "hair_dna": str(vil.get("hair_dna") or ""),
        "lighting_palette": str(vil.get("lighting_palette") or "") if use_locs else "",
        "usp": str(vil.get("usp") or ""),
    }


def set_model_target_persona(
    model_id: str,
    *,
    primary: str,
    secondary: str = "",
    polish: str = "",
    visual_identity_log: dict[str, Any] | None = None,
    account_overrides: dict[str, str] | None = None,
    by: str = "Vincent",
    state_dir: Path = STATE,
) -> dict[str, Any]:
    """Save the model's real-world Target Persona & Visual Identity Log to state/models.json."""
    mid = str(model_id or "M1").strip().upper()
    prim = str(primary or "").strip().lower()
    if prim not in BUCKET_BY_ID:
        raise ValueError(f"Unknown persona bucket '{prim}'. Valid: {', '.join(BUCKET_BY_ID.keys())}")
    sec = str(secondary or "").strip().lower()
    if sec and sec not in BUCKET_BY_ID:
        sec = ""
    if sec == prim:
        sec = ""
    b = BUCKET_BY_ID[prim]
    pol = str(polish or b["polish"]).strip().lower()
    if pol not in ("attainable_gnd", "aspirational_baddie"):
        pol = b["polish"]

    models_path = state_dir / "models.json"
    md = _rjson(models_path, {"models": {}})
    models = md.setdefault("models", {})
    if mid not in models or not isinstance(models[mid], dict):
        raise ValueError(f"Model '{mid}' not found in models.json")

    existing_tp = models[mid].get("target_persona") if isinstance(models[mid].get("target_persona"), dict) else {}
    existing_vil = existing_tp.get("visual_identity_log") if isinstance(existing_tp.get("visual_identity_log"), dict) else {}
    in_vil = visual_identity_log if isinstance(visual_identity_log, dict) else {}

    locs = in_vil.get("locations")
    if isinstance(locs, str):
        locs = [x.strip() for x in locs.split(",") if x.strip()]
    elif isinstance(locs, list):
        locs = [str(x).strip() for x in locs if str(x).strip()]
    else:
        locs = list(existing_vil.get("locations") or b["typical_locations"][:4])

    merged_overrides = dict(existing_tp.get("account_overrides") or {})
    if isinstance(account_overrides, dict):
        for acc, pid in account_overrides.items():
            ac = str(acc or "").strip().lstrip("@").lower()
            p_clean = str(pid or "").strip().lower()
            if ac and p_clean in BUCKET_BY_ID:
                merged_overrides[ac] = p_clean
            elif ac and not p_clean:
                merged_overrides.pop(ac, None)

    models[mid]["target_persona"] = {
        "primary": prim,
        "secondary": sec,
        "polish": pol,
        "visual_identity_log": {
            "locations": locs[:5],
            "lighting_palette": str(in_vil.get("lighting_palette") or existing_vil.get("lighting_palette") or b["feeling_dna"])[:260],
            "usp": str(in_vil.get("usp") if "usp" in in_vil else existing_vil.get("usp") or "")[:240],
            "fashion_dna": str(in_vil.get("fashion_dna") or existing_vil.get("fashion_dna") or b["fashion_dna"])[:260],
            "hair_dna": str(in_vil.get("hair_dna") or existing_vil.get("hair_dna") or b["hair_dna"])[:240],
        },
        "account_overrides": merged_overrides,
        "updated_at": _now_iso(),
        "updated_by": str(by or "Vincent"),
    }
    _wjson_atomic(models_path, md)
    invalidate_cache()
    try:
        import peer_positioning as PP
        PP._CACHE.clear()
    except Exception:  # noqa: BLE001
        pass
    return get_model_target_persona(mid, state_dir=state_dir)


def _sample_media_maps(state_dir: Path = STATE) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Return (top_3_distinct_reel_frame_urls_by_handle, top_3_carousel_thumb_urls_by_handle)."""
    def _load():
        frames_by_h: dict[str, list[tuple[float, str, str]]] = {}
        ff = _rjson(state_dir / "front_facing_market_frames.json", {})
        dedup = _rjson(state_dir / "outfit_dedup_cache.json", {})
        disp = dedup.get("display_handles") or {}
        dedup_entries = dedup.get("entries") or {}
        for it in (ff.get("items") or []):
            if not isinstance(it, dict):
                continue
            raw_h = str(it.get("handle") or "")
            h = _norm_handle(disp.get(raw_h) or raw_h)
            rel = str(it.get("frame_rel") or "")
            if not h or not rel:
                continue
            ent = dedup_entries.get(rel) if isinstance(dedup_entries, dict) else None
            is_canon = bool(ent.get("is_canonical", True)) if isinstance(ent, dict) else True
            cluster = str((ent or {}).get("outfit_cluster_id") or it.get("code") or rel)
            sc = (2.0 if is_canon else 0.0) + float(it.get("det_score") or 0.0) + (0.25 if it.get("views") else 0.0)
            frames_by_h.setdefault(h, []).append((sc, cluster, f"/api/birdseye/v2/media?kind=comp&path={rel}"))

        frames_out: dict[str, list[str]] = {}
        for h, arr in frames_by_h.items():
            arr.sort(key=lambda x: -x[0])
            picked: list[str] = []
            seen_cl: set[str] = set()
            for _, cl, u in arr:
                if cl in seen_cl:
                    continue
                seen_cl.add(cl)
                picked.append(u)
                if len(picked) >= 3:
                    break
            if len(picked) < 3:
                for _, _, u in arr:
                    if u not in picked:
                        picked.append(u)
                    if len(picked) >= 3:
                        break
            frames_out[h] = picked

        car_thumbs_by_h: dict[str, list[tuple[int, str]]] = {}
        thumbs_dir = state_dir / "carousel_thumbs"
        existing_thumbs = {p.name for p in thumbs_dir.iterdir() if p.is_file()} if thumbs_dir.is_dir() else set()
        cs = _rjson(state_dir / "carousel_sources.json", {})
        posts = cs.get("posts") or {}
        for code, p in posts.items():
            if not isinstance(p, dict):
                continue
            h = _norm_handle(p.get("creator"))
            if not h:
                continue
            fn = ""
            for cand in (f"{code}_1.jpg", f"{code}.jpg", f"{code}_1.webp", f"{code}.webp"):
                if cand in existing_thumbs:
                    fn = cand
                    break
            if not fn:
                continue
            url = f"/api/birdseye/v2/media?kind=carousel_thumb&path={fn}"
            likes = int(p.get("likes") or 0)
            car_thumbs_by_h.setdefault(h, []).append((likes, url))

        cars_out: dict[str, list[str]] = {}
        for h, arr in car_thumbs_by_h.items():
            arr.sort(key=lambda x: -x[0])
            cars_out[h] = [u for _, u in arr[:4]]
        return frames_out, cars_out

    return _cached(f"sample_media_maps_v2:{state_dir}", _load, ttl=180.0)


_VIBE_CHIP_TERMS: tuple[tuple[str, str], ...] = (
    ("bikini", "bikinis"), ("mini-dress", "mini dress"), ("mini dress", "mini dress"),
    ("slip dress", "slip dress"), ("bodysuit", "bodysuits"), ("crop top", "crop tops"),
    ("tank top", "tanks"), ("hoodie", "hoodies"), ("sweatshirt", "sweatshirts"),
    ("leggings", "leggings"), ("gym", "gym sets"), ("cosplay", "cosplay"), ("corset", "corsets"),
    ("loungewear", "loungewear"), ("camisole", "camisoles"), ("robe", "robes"),
    ("car", "car"), ("bedroom", "bedroom"), ("bathroom", "bathroom"), ("pool", "pool/beach"),
    ("beach", "beach"), ("luxury", "upscale"), ("miami", "Miami"), ("california", "SoCal"),
    ("farm", "farm/ranch"), ("blonde", "blonde"), ("red hair", "ginger"), ("bangs", "bangs"),
    ("dark hair", "dark hair"), ("long, dark", "dark hair"), ("dim lighting", "dim light"),
)


def _visual_chips(c: dict[str, Any]) -> list[str]:
    blob = " ".join([
        str(c.get("fashion_summary") or ""),
        str(c.get("hair_summary") or ""),
        str(c.get("feeling_summary") or ""),
        str(c.get("bio") or ""),
    ]).lower()
    chips: list[str] = []
    for needle, label in _VIBE_CHIP_TERMS:
        if needle in blob and label not in chips:
            chips.append(label)
        if len(chips) >= 4:
            break
    return chips


def build_persona_comparator_payload(
    model_id: str = "M1",
    *,
    persona_filter: str = "",
    state_dir: Path = STATE,
) -> dict[str, Any]:
    """Build the full Market Persona Comparator payload for both IG Grid (Profile Half) and Persona Visits (Reel Half)."""
    mid = str(model_id or "M1").strip().upper()
    target = get_model_target_persona(mid, state_dir=state_dir)
    creators = all_creator_personas(state_dir=state_dir)
    frame_urls, car_urls = _sample_media_maps(state_dir=state_dir)

    # Model look info (ethnicity) to count "Same Look" peers inside each Persona bucket
    model_ethnic = _model_ethnic_standalone(mid, state_dir=state_dir)

    # Group real deep-read creators (plus gold creators) by primary persona bucket
    by_bucket: dict[str, list[dict[str, Any]]] = {b["id"]: [] for b in PERSONA_BUCKETS}
    seen_disp: set[str] = set()
    for h, c in creators.items():
        if c.get("raw_handle"):  # skip numeric duplicate aliases
            continue
        if h in seen_disp:
            continue
        seen_disp.add(h)
        bid = c["primary_persona"]
        if bid not in by_bucket:
            continue
        f_urls = (frame_urls.get(h) or [])[:3]
        c_urls = car_urls.get(h, [])[:3]
        # Keep the visual comparator board clean: require either eye_verified or real local photos
        if not c.get("eye_verified") and not f_urls and not c_urls:
            continue
        row = {
            "handle": h,
            "primary_persona": bid,
            "primary_label": c["primary_label"],
            "secondary_personas": c["secondary_personas"],
            "secondary_labels": c["secondary_labels"],
            "polish": c["polish"],
            "polish_label": c["polish_label"],
            "ethnic": c["ethnic"],
            "same_look": bool(model_ethnic and c["ethnic"] == model_ethnic),
            "eye_verified": bool(c.get("eye_verified")),
            "med_views": c["med_views"],
            "n_reels": c["n_reels"],
            "eng_pct": c["eng_pct"],
            "bio": c["bio"],
            "highlights": c["highlights"][:6],
            "highlights_n": c["highlights_n"],
            "grid_mix": c["grid_mix"],
            "carousel_count": c["carousel_count"],
            "fashion_summary": c["fashion_summary"],
            "hair_summary": c["hair_summary"],
            "feeling_summary": c["feeling_summary"],
            "chips": c.get("vision_chips") or _visual_chips(c),
            "sample_frame_url": (f_urls or [""])[0],
            "sample_frame_urls": f_urls,
            "sample_carousel_urls": c_urls,
            "has_deep_read": c["has_deep_read"],
        }
        by_bucket[bid].append(row)

    buckets_out: list[dict[str, Any]] = []
    for b in PERSONA_BUCKETS:
        bid = b["id"]
        rows = by_bucket[bid]
        # Rank peers: same look + deep read + has media + highest median views first
        rows.sort(
            key=lambda r: (
                1 if r["has_deep_read"] else 0,
                1 if (r["sample_carousel_urls"] or r["sample_frame_url"]) else 0,
                1 if r["same_look"] else 0,
                int(r["med_views"] or 0),
                int(r["carousel_count"] or 0),
            ),
            reverse=True,
        )
        mvs = [r["med_views"] for r in rows if r["med_views"] > 0]
        hls = [r["highlights_n"] for r in rows if r["has_deep_read"]]
        deep_rows = [r for r in rows if r["has_deep_read"]]
        same_look_n = sum(1 for r in rows if r["same_look"])
        buckets_out.append({
            **b,
            "creators_count": len(rows),
            "deep_creators_count": len(deep_rows),
            "same_look_count": same_look_n,
            "med_views": int(round(statistics.median(mvs))) if mvs else 0,
            "max_views": max(mvs) if mvs else 0,
            "median_highlights": int(round(statistics.median(hls))) if hls else 2,
            "top_creators": rows[:8],
            "is_target_primary": bid == target["primary"],
            "is_target_secondary": bid == target.get("secondary"),
        })

    # Active comparison bucket
    active_bid = str(persona_filter or "").strip().lower()
    if active_bid not in BUCKET_BY_ID:
        active_bid = target["primary"]
    active_bucket = next((b for b in buckets_out if b["id"] == active_bid), buckets_out[0])

    # Live Two-Half Congruence / Drift Audit for model_id against active_bucket
    md = _rjson(state_dir / "models.json", {})
    m = (md.get("models") or {}).get(mid) or {}
    ws = m.get("workshop") or {}
    wardrobe_n = len(ws.get("wardrobe") or [])
    hair_n = len(ws.get("hair") or [])
    hdoc = _rjson(state_dir / "birdseye_highlights.json", {})
    saved_hls = ((hdoc.get("models") or {}).get(mid) or {}).get("items") or {}
    active_hls = [v for v in saved_hls.values() if isinstance(v, dict) and not v.get("deleted")]
    bc_obj = m.get("brand_core") if isinstance(m.get("brand_core"), dict) else {}
    prof_obj = m.get("profile") if isinstance(m.get("profile"), dict) else {}
    bio_txt = str(bc_obj.get("bio") or prof_obj.get("bio") or "").strip()
    locs = (target.get("visual_identity_log") or {}).get("locations") or []

    checks: list[dict[str, Any]] = [
        {
            "half": "strategy",
            "id": "persona_locked",
            "label": "Target Persona locked",
            "status": "pass" if target["locked"] else "warn",
            "detail": (
                f"Locked: {target['primary_label']}" + (f" + {target['secondary_label']}" if target.get("secondary_label") else "")
                if target["locked"]
                else f"Not locked yet (recommended: {target['primary_label']}). Click 'Lock Target Persona' to sync Reels, Carousels & Stage A."
            ),
        },
        {
            "half": "profile",
            "id": "locations_log",
            "label": "3-5 Repeatable Locations",
            "status": "pass" if len(locs) >= 3 else "warn",
            "detail": f"{len(locs)} locations locked: {', '.join(locs[:4])}" if locs else "Lock 3-5 repeatable locations so her grid feels like one real world.",
        },
        {
            "half": "profile",
            "id": "highlights_parity",
            "label": "Highlights vs Persona Peers",
            "status": "pass" if len(active_hls) >= max(1, active_bucket["median_highlights"]) else "warn",
            "detail": f"Model has {len(active_hls)} highlights (peers in {active_bucket['short']} median: {active_bucket['median_highlights']}).",
        },
        {
            "half": "reel",
            "id": "wardrobe_depth",
            "label": "Reel Half Wardrobe Picks",
            "status": "pass" if wardrobe_n >= 4 else "warn",
            "detail": f"{wardrobe_n} outfits locked in Wardrobe Picker (target >= 4 matching {active_bucket['short']} fashion DNA).",
        },
        {
            "half": "reel",
            "id": "hair_locked",
            "label": "Reel Half Hair & Polish",
            "status": "pass" if hair_n >= 1 else "warn",
            "detail": f"{hair_n} hair ref(s) locked · Target polish: {target['polish_label']}.",
        },
    ]

    return {
        "ok": True,
        "model_id": mid,
        "model_name": str(m.get("name") or mid),
        "model_ethnic": model_ethnic,
        "target_persona": target,
        "active_persona_id": active_bid,
        "active_bucket": active_bucket,
        "buckets": buckets_out,
        "audit": {
            "checks": checks,
            "pass_count": sum(1 for c in checks if c["status"] == "pass"),
            "total_count": len(checks),
            "bio_present": bool(bio_txt),
        },
        "total_classified_creators": len(seen_disp),
    }


def migrate_persona_map_slop(state_dir: Path = STATE, dry_run: bool = False) -> dict[str, Any]:
    """Kill AI-slop MP*/MPF* group names in state/persona_map.json and replace with real-world Personas."""
    pm_path = state_dir / "persona_map.json"
    pm = _rjson(pm_path, {})
    if not pm:
        return {"ok": False, "error": "persona_map.json empty"}

    creators = all_creator_personas(state_dir=state_dir)
    replaced_groups: list[dict[str, Any]] = []

    for section in ("groups", "groups_pass2"):
        gdict = pm.get(section)
        if not isinstance(gdict, dict):
            continue
        for gid, g in gdict.items():
            if not isinstance(g, dict):
                continue
            old_name = str(g.get("name") or "")
            members = [_norm_handle(m) for m in (g.get("members") or []) if _norm_handle(m)]
            if not members and g.get("level") == "family":
                # Aggregate members from child groups
                for cid, cg in gdict.items():
                    if isinstance(cg, dict) and cg.get("parent") == gid:
                        members.extend(_norm_handle(m) for m in (cg.get("members") or []) if _norm_handle(m))
            if not members:
                if is_slop_name(old_name):
                    g["legacy_slop_name"] = old_name
                    g["name"] = "Girl Next Door"
                    g["real_persona_id"] = "gnd_everyday"
                continue

            # Majority vote among real-world persona classifications of members
            counts: dict[str, int] = {}
            for m in members:
                cp = creators.get(m)
                if cp:
                    bid = cp["primary_persona"]
                    counts[bid] = counts.get(bid, 0) + 1
            best_bid = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0] if counts else "gnd_everyday"
            b = BUCKET_BY_ID[best_bid]
            new_name = b["label"]
            if old_name != new_name:
                if old_name and "legacy_slop_name" not in g:
                    g["legacy_slop_name"] = old_name
                g["name"] = new_name
                g["name_by"] = "real_personas_1210"
                g["real_persona_id"] = best_bid
                g["premise"] = b["male_bucket"]
                replaced_groups.append({
                    "section": section,
                    "gid": gid,
                    "old": old_name,
                    "new": new_name,
                    "bucket": best_bid,
                    "members": len(members),
                })

    # Attach clean top-level real_personas summary map for downstream consumers
    pm["real_personas"] = {
        "schema": "real-personas.v1-1210",
        "updated_at": _now_iso(),
        "buckets": [
            {"id": b["id"], "label": b["label"], "polish": b["polish"], "male_bucket": b["male_bucket"]}
            for b in PERSONA_BUCKETS
        ],
        "creators": {
            h: {
                "primary": c["primary_persona"],
                "label": c["primary_label"],
                "secondary": c["secondary_personas"],
                "polish": c["polish"],
            }
            for h, c in creators.items()
            if not c.get("raw_handle") and c.get("has_deep_read")
        },
    }

    if not dry_run:
        bak = pm_path.with_name(pm_path.name + ".bak-1210-realpersona")
        if not bak.exists():
            bak.write_bytes(pm_path.read_bytes())
        _wjson_atomic(pm_path, pm)
        invalidate_cache()

    return {
        "ok": True,
        "replaced_count": len(replaced_groups),
        "sample_replacements": replaced_groups[:15],
        "deep_creators_mapped": len(pm["real_personas"]["creators"]),
    }
