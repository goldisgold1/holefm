"""
Niche Analyzer — decompose accounts into Face x Persona x Format, score the face on the
"converts vs intimidating" spectrum, read niche saturation, and suggest what to test next.

Grounded in two framework lessons (knowledge/source-extractions/01_niche.md + 02_model_face.md,
distilled in MARKETING_PLAYBOOK.md §2-3). Rubric: prompts/face-niche-rubric.md.

Three entry points:
  - finalize(spec): tag a studied reel with niche fields. Uses the Gemini niche fields study emits
    (same pass, no extra spend) if present; else a text heuristic. Face scoring needs vision, so
    face_convert is only set when Gemini (which watched the reel) provided it.
  - score_face(image_path): a dedicated Gemini VISION pass on a single face image — for judging our
    OWN model's identity set, or a competitor face crop. Returns face_convert + levers.
  - aggregate_niches(): roll Face-types / categories / formats up across all competitors for the
    landscape — saturation (= proven demand) and gaps.
"""
from __future__ import annotations
import base64, json, mimetypes, re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))

ROOT = Path(__file__).resolve().parent.parent
RUBRIC = ROOT / "prompts" / "face-niche-rubric.md"

# Appended to the /study Gemini call so each reel is decomposed in the SAME pass that watches it.
FACE_NICHE_SCHEMA_HINT = """Also analyze the NICHE per the Persona x Face/body x Format model (our buyer is a
lonely male who won't engage an intimidating model — soft/feminine/youthful/approachable converts;
masculine/striking/old repels). Add these fields to your JSON:
 "category": "the niche category, e.g. flight attendant / gym girl / goth",
 "persona": "the character + styling in a short phrase (hair, outfit, subculture, vibe)",
 "face_spectrum": "feminine_youthful|balanced|masculine_striking",
 "face_convert": <int 0-100, how strongly the FACE reads soft-feminine-youthful-approachable>,
 "body_type": "the body read in 1-3 words: busty|curvy|slim|athletic|petite|thick (+ notable trait)",
 "format_type": "viral|talking_head|thirst_trap|other",
 "converts_who": "one line: the buyer this targets",
 "face_levers": ["ordered face changes to raise face_convert, if < 70"]"""

BANDS = [(80, "strong"), (60, "workable"), (40, "off_target"), (0, "repels")]
_FORMAT_MAP = {"dancing": "thirst_trap", "captions": "thirst_trap", "talking_head": "talking_head",
               "skit": "viral", "viral": "viral", "other": "other"}

# CANONICAL format taxonomy — a FIXED, small set every reel buckets into (so N competitors don't
# explode into N×labels). NOTE the key distinction the operator called out:
#   Talking Head       = the model is SPEAKING to camera (casual talking).
#   Captioned Movement = she is NOT talking; static on-screen text to READ over movement/posing.
CANONICAL_FORMATS = ["Uncategorized", "Talking Head", "Captioned Movement", "Dancing",
                     "Thirst Trap", "Viral", "Other"]
_CANON = {
    "uncategorized": "Uncategorized", "uncategorised": "Uncategorized",
    "unclassified": "Uncategorized", "pending": "Uncategorized",
    "talking_head": "Talking Head", "talkinghead": "Talking Head", "talking head": "Talking Head", "yap": "Talking Head",
    "captioned_movement": "Captioned Movement", "captions": "Captioned Movement", "caption": "Captioned Movement",
    "text": "Captioned Movement", "text_hook": "Captioned Movement",
    "dancing": "Dancing", "dance": "Dancing", "transition": "Dancing", "choreo": "Dancing",
    "thirst_trap": "Thirst Trap", "thirsttrap": "Thirst Trap", "thirst trap": "Thirst Trap",
    "viral": "Viral", "skit": "Viral", "shock": "Viral", "gimmick": "Viral", "meme": "Viral",
    "pov": "Talking Head", "cta_virality": "Talking Head", "cta-virality": "Talking Head",
    "static_image": "Static Image", "static": "Static Image", "image": "Static Image",
    "other": "Other",   # an EXPLICIT 'other' stays Other — don't let the caption fallback re-bucket it
}


CANON_BUCKETS = ["Uncategorized", "Talking Head", "Thirst Trap", "Dancing",
                 "Captioned Movement", "Viral", "Static Image", "Other"]


def all_buckets() -> list:
    """Every bucket the operator can assign: the built-in taxonomy + their custom categories."""
    import state as S
    out = list(CANON_BUCKETS)
    for c in S.get_custom_formats():
        if c not in out:
            out.append(c)
    return out


def canonical_format(e: dict) -> str:
    """Map a reel to ONE fixed canonical bucket. OPERATOR OVERRIDE wins first (a manual reassignment
    keyed by reel URL — survives re-scans). Otherwise TRUST the model's direct format label — it watched
    the reel's MOTION + audio and applied the taxonomy. Only with NO usable label do we fall back to the
    is_talking / on_screen_text signals."""
    try:
        import state as S
        ov = S.get_format_overrides().get(e.get("url") or "")
        if ov:
            return ov
    except Exception:
        pass
    for key in (e.get("format_type"), e.get("format_guess")):
        if key:
            c = _CANON.get(str(key).strip().lower())
            if c:
                return c
    talking = e.get("is_talking")
    text = e.get("on_screen_text")
    if talking is True:
        return "Talking Head"
    if talking is False and text is True:
        return "Captioned Movement"
    return "Other"


def rubric_text() -> str:
    return RUBRIC.read_text(encoding="utf-8")


def band(score) -> str | None:
    if not isinstance(score, (int, float)):
        return None
    for lo, name in BANDS:
        if score >= lo:
            return name
    return "repels"


def finalize(spec: dict) -> dict:
    """Niche block for a studied reel. Gemini fields if present, else a conservative text heuristic
    (format_type from format_guess; face_convert stays None without vision — we don't fake a face score)."""
    if spec.get("face_convert") is not None or spec.get("category"):
        fc = spec.get("face_convert")
        return {"category": spec.get("category"), "face_spectrum": spec.get("face_spectrum"),
                "face_convert": fc if isinstance(fc, (int, float)) else None,
                "face_band": band(fc), "persona": spec.get("persona"),
                "body_type": spec.get("body_type"),
                "format_type": spec.get("format_type") or _FORMAT_MAP.get(str(spec.get("format_guess")), "other"),
                "converts_who": spec.get("converts_who", ""),
                "face_levers": spec.get("face_levers", []), "niche_source": "gemini"}
    # heuristic fallback: format from format_guess, rough category from the summary; no face score
    fmt = _FORMAT_MAP.get(str(spec.get("format_guess", "")).lower(), "other")
    return {"category": None, "face_spectrum": None, "face_convert": None, "face_band": None,
            "persona": None, "body_type": None, "format_type": fmt, "converts_who": "",
            "face_levers": [], "niche_source": "heuristic"}


# ---------------- dedicated face-convert vision scorer ----------------
def score_face(image_path: str, model: str | None = None) -> dict:
    """Score ONE face image on the convert-spectrum via Gemini vision + the verbatim rubric.
    Use for our model's identity set (does she convert?) or a competitor face crop."""
    from gemini_client import GeminiClient
    import config_loader as C
    g = GeminiClient(model=model or C.get("gemini.model", "gemini-3.1-pro-preview"))
    p = Path(image_path)
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode()
    prompt = (rubric_text() + "\n\n---\nScore ONLY the face in this image using Part B. "
              "Return STRICT JSON with exactly these keys: face_convert (int 0-100), face_band, "
              "face_spectrum, converts_who, face_levers (list). Nothing else.")
    parts = [{"inlineData": {"mimeType": mime, "data": b64}}, {"text": prompt}]
    raw = g.generate(parts, json_out=True)
    try:
        d = json.loads(raw)
    except Exception:
        d = {"face_convert": None, "face_band": None, "face_levers": [], "_raw": raw[:200]}
    if isinstance(d.get("face_convert"), (int, float)) and not d.get("face_band"):
        d["face_band"] = band(d["face_convert"])
    d["_image"] = image_path
    return d


def visual_profile(image_paths: list[str], handle: str = "", format_hint: str = "",
                   model: str | None = None) -> dict:
    """Gemini VISION over several of an account's images: pick the clearest face+body shot, infer the
    Dominant Niche (Persona + Face/body + Format), describe face + body, and explain WHY this account
    belongs to that niche. Powers the visual niche report card."""
    from gemini_client import GeminiClient
    import config_loader as C
    g = GeminiClient(model=model or C.get("gemini.model", "gemini-3.1-pro-preview"))
    parts = []
    usable = []
    for i, p in enumerate(image_paths):
        pth = Path(str(p))
        if not pth.exists():
            continue
        mime = mimetypes.guess_type(pth.name)[0] or "image/jpeg"
        parts.append({"text": f"Image {len(usable)}:"})
        parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(pth.read_bytes()).decode()}})
        usable.append(str(pth))
    if not usable:
        return {"error": "no usable images"}
    hint = f" The account's content format is roughly: {format_hint}." if format_hint else ""
    prompt = (rubric_text() + "\n\n---\nYou are shown " + str(len(usable)) + f" images from one AI-model "
              f"Instagram account ({handle}).{hint} Using Part A (niche layering) + Part B (face convert), "
              "return STRICT JSON only.\n"
              "CRITICAL for best_image: pick the frame that best serves as this account's HERO card — the "
              "face MUST be clearly visible and UNOBSCURED (not blocked by a phone, hand, or hair; not turned "
              "away, cropped, motion-blurred, or in deep shadow). Among frames with a clear face, prefer one "
              "where the BODY is also visible. NEVER pick a frame where you cannot read the face — a body-only "
              "or phone-covered-face shot is disqualified even if the body looks best.\n"
              '{"best_image": <int index of the best HERO frame per the rule above>,'
              ' "face_visible": <true only if the chosen frame shows a clear, readable, unobscured face>,'
              ' "persona": "the character + styling in a phrase",'
              ' "face_spectrum": "feminine_youthful|balanced|masculine_striking",'
              ' "face": "face read: key features (thirds, brows, eyes, etc.)",'
              ' "body": "body type in 1-3 words (busty/curvy/slim/athletic...) + notable trait",'
              ' "face_convert": <int 0-100>, "face_band": "strong|workable|off_target|repels",'
              ' "content_format_visual_guess": "talking_head|thirst_trap|viral|other — TENTATIVE, from stills only",'
              ' "why_this_niche": "2-3 sentences citing what is VISIBLE about persona/face/body for this niche"}')
    parts.append({"text": prompt})
    d = {}
    for _ in range(3):  # Gemini occasionally returns truncated/non-JSON — retry until we get persona
        raw = g.generate(parts, json_out=True)
        try:
            d = json.loads(raw)
            if d.get("persona"):
                break
        except Exception:
            d = {"error": "parse", "_raw": raw[:300]}
    if isinstance(d.get("face_convert"), (int, float)) and not d.get("face_band"):
        d["face_band"] = band(d["face_convert"])
    bi = d.get("best_image")
    d["best_image_path"] = usable[bi] if isinstance(bi, int) and 0 <= bi < len(usable) else usable[0]
    d["images_considered"] = usable
    return d


# ---------------- whole-profile niche diagnosis (the 14-day rediagnose entrypoint) ----------------
def _allowed_formats() -> list[str]:
    """The operator's format taxonomy: canonical buckets + their custom categories."""
    import state as S
    base = ["viral", "talking_head", "thirst_trap", "dancing", "captioned_movement",
            "static_image", "cta_virality"]
    try:
        for c in S.get_custom_formats():
            n = (c.get("name") or c.get("id") or "").strip()
            if n and n.lower() not in base:
                base.append(n)
    except Exception:
        pass
    return base


def _first_frames(handle: str, cap: int = 10) -> list[str]:
    """One FIRST frame per reel on disk (lowest index per code) — a cross-profile sample."""
    hh = handle.lstrip("@")
    d = ROOT / "competitors" / hh / "frames"
    if not d.exists():
        return []
    by_code = {}
    for p in sorted(d.glob("*.jpg")):
        m = re.match(r"(.+)_(\d+)\.jpg$", p.name)
        if not m:
            continue
        code, idx = m.group(1), int(m.group(2))
        if code not in by_code or idx < by_code[code][0]:
            by_code[code] = (idx, str(p))
    return [v[1] for v in list(by_code.values())[:cap]]


def diagnose_account(handle: str, take_screenshots: bool = True, model: str | None = None) -> dict:
    """THE niche diagnosis: Face/Body (race + femininity + concrete body) + Persona (role/costume
    archetype) + Content Format (operator taxonomy), read from the WHOLE profile — grid screenshots +
    her clear face + one first-frame per reel + the outlier study specs as text. Stores the result on
    the account's niche record with diagnosed_at (the 14-day cadence gate).
    take_screenshots=False reuses the last saved grid shots (offline / AdsPower down)."""
    import state as S
    from gemini_client import GeminiClient
    import config_loader as C
    h = handle if handle.startswith("@") else f"@{handle}"
    hh = h.lstrip("@")

    # 1) grid screenshots — the whole-profile view (bio + covers). Fresh when possible, else last set.
    shots = []
    if take_screenshots:
        try:
            import browser_scan as B
            shots = B.profile_screenshots(hh)
        except Exception:
            shots = []
    if not shots:
        shots = [str(p) for p in sorted((ROOT / "competitors" / hh / "profile").glob("shot_*.jpg"))]

    # 2) her clear face (the vetted hero frame) + 3) one first-frame per reel
    lab = S.get_account_niche(h) or {}
    hero = lab.get("hero_frame")
    hp = Path(str(hero).replace("\\", "/")) if hero else None      # Windows-written state, read on the Linux VPS
    if hp and not hp.is_absolute():
        hp = ROOT / hp
    hero = str(hp) if hp and hp.exists() else None
    if hero:
        normalized = hp.as_posix().lower()
        if "/profile/" in normalized or hp.name.lower().startswith("profile_hero") or "avatar" in hp.name.lower():
            hero = None
        else:
            try:
                from PIL import Image
                with Image.open(hp) as im:
                    w, hgt = im.size
                if min(w, hgt) < 240 or (w * hgt) < 140_000:
                    hero = None
            except Exception:
                hero = None
    firsts = _first_frames(h)

    # 4) the outlier study specs as TEXT context (what already went viral, in which format)
    outlier_lines = []
    for f in S.get_formats().get("formats", []):
        for e in f.get("outlier_examples", []):
            if e.get("handle") == h or e.get("handle") == hh:
                outlier_lines.append(f"- {e.get('format_type') or '?'} · x{e.get('multiplier') or '?'} views"
                                     f" · {(e.get('persona') or '')[:40]} · {(e.get('summary') or '')[:80]}")
    outliers_txt = "\n".join(outlier_lines[:12]) or "(no outlier reels studied yet)"

    imgs = ([("PROFILE GRID SCREENSHOT", s) for s in shots[:4]]
            + ([("HER CLEAR FACE", hero)] if hero else [])
            + [("REEL FIRST FRAME", f) for f in firsts])
    if not imgs:
        S.set_account_niche(h, dict(lab, diagnose_attempted_at=__import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
                                    diagnose_error="no images"))
        return {"error": f"{h}: no profile screenshots or frames on disk to diagnose from"}

    g = GeminiClient(model=model or C.get("gemini.model", "gemini-3.1-pro-preview"))
    parts = []
    for tag, p in imgs:
        pth = Path(p)
        if not pth.exists():
            continue
        parts.append({"text": f"[{tag}]"})
        parts.append({"inlineData": {"mimeType": mimetypes.guess_type(pth.name)[0] or "image/jpeg",
                                     "data": base64.b64encode(pth.read_bytes()).decode()}})
    fmts = _allowed_formats()
    parts.append({"text": rubric_text() + f"""

---
You are diagnosing the Instagram account {h} from its WHOLE profile: grid screenshots (bio + post
covers), her clear face frame, and one first-frame per reel. Her studied OUTLIER reels (text):
{outliers_txt}

Operator's format categories (pick the DOMINANT one; only coin a new name if none fit):
{', '.join(fmts)}

Follow Part A exactly — race said plainly, face femininity in plain words, body concrete with chest
size first. Persona is the ROLE/COSTUME archetype (college girl, air hostess, police girl, gym girl...),
NOT a vague content theme. Return STRICT JSON exactly per the Output contract in the rubric."""})

    d = {}
    for _ in range(3):
        raw = g.generate(parts, json_out=True)
        try:
            d = json.loads(raw)
            if d.get("persona") and isinstance(d.get("face_body"), dict):
                break
        except Exception:
            d = {"error": "parse", "_raw": str(raw)[:300]}
    fb = d.get("face_body") or {}
    if not d.get("persona") or not isinstance(fb, dict) or not fb:
        # graceful fail (never crash on a string/short face_body) — stamp the attempt so the daily
        # cadence backs off instead of re-queuing this account every day (see _stale_niches).
        S.set_account_niche(h, dict(lab, diagnose_attempted_at=__import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
                                    diagnose_error="parse failed"))
        return {"error": f"{h}: diagnosis parse failed", "_raw": d.get("_raw", "")}

    race = (fb.get("race") or "?").strip()
    fem = (fb.get("femininity") or "?").strip()
    body = (fb.get("body") or "?").strip()
    persona = str(d.get("persona") or "?").strip()
    fmt = str(d.get("format_type") or "other").strip()
    fmt_label = fmt.replace("_", " ").title()
    one_liner = f"{race.title()} · {fem.lower()} · {body} — {persona.title()} — {fmt_label}"

    fc = d.get("face_convert")
    rec = dict(lab)                                   # keep hero fields etc.
    rec.update({
        "label": one_liner,
        "dominant_niche": {"face_body": f"{race} · {fem} · {body}", "persona": persona,
                           "content_format": fmt_label, "one_liner": one_liner},
        "race": race, "femininity": fem, "body_type": body, "body": body,
        "age_band": fb.get("age_band"),
        "persona": persona, "persona_detail": d.get("persona_detail"),
        "primary_format": fmt, "format_is_new": bool(d.get("format_is_new")),
        "face_convert_avg": fc if isinstance(fc, (int, float)) else lab.get("face_convert_avg"),
        "face_band": d.get("face_band") or band(fc),
        "converts_who": d.get("converts_who"), "face_levers": d.get("face_levers") or [],
        "test_suggestion": d.get("test_suggestion"),
        "niche_source": "profile_diagnosis",
        "datapoints": {"grid_shots": len(shots), "hero": bool(hero), "first_frames": len(firsts),
                       "outlier_specs": len(outlier_lines)},
        "diagnosed_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
    })
    S.set_account_niche(h, rec)
    return rec


# ---------------- cross-competitor niche aggregation (for /landscape + /niche) ----------------
def _strip_ours(formats: list[dict]) -> list[dict]:
    """Drop our OWN accounts' reels from every format's outlier_examples — our reels belong in Funnel
    Insights, never in competitor market intelligence (config market.our_handles)."""
    import config_loader as C
    ours = {("@" + str(x).lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
    if not ours:
        return formats
    return [dict(f, outlier_examples=[e for e in f.get("outlier_examples", [])
                                      if ("@" + str(e.get("handle") or "").lstrip("@")).lower() not in ours])
            for f in formats]


def aggregate_niches(formats: list[dict] | None = None) -> dict:
    """Roll Face-types / categories / formats up across all scanned competitors.
    Saturation = how many distinct accounts run a niche (= proven demand)."""
    import state as S
    formats = _strip_ours(formats if formats is not None else S.get_formats().get("formats", []))
    examples = [dict(e, _fmt=f) for f in formats for e in f.get("outlier_examples", [])]

    def _tally(key):
        d = {}
        for e in examples:
            v = e.get(key)
            if v:
                slot = d.setdefault(v, {"count": 0, "accounts": set()})
                slot["count"] += 1
                if e.get("handle"):
                    slot["accounts"].add(e["handle"])
        return sorted(({"value": k, "count": v["count"], "accounts": len(v["accounts"])}
                       for k, v in d.items()), key=lambda r: (r["accounts"], r["count"]), reverse=True)

    categories = _tally("category")
    formats_mix = _tally("format_type")
    spectra = _tally("face_spectrum")

    fcs = [e.get("face_convert") for e in examples if isinstance(e.get("face_convert"), (int, float))]
    field_face_avg = round(sum(fcs) / len(fcs)) if fcs else None

    # saturation buckets: category recurring across >=2 accounts = validated demand
    validated = [c for c in categories if c["accounts"] >= 2]
    thin = [c for c in categories if c["accounts"] == 1]

    return {"categories": categories, "formats_mix": formats_mix, "face_spectra": spectra,
            "field_face_avg": field_face_avg, "validated_niches": validated, "thin_niches": thin,
            "tagged": len([e for e in examples if e.get("category") or e.get("face_convert") is not None])}


def _mode(values):
    """Most common non-empty value."""
    vals = [v for v in values if v]
    if not vals:
        return None
    counts = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    return max(counts, key=counts.get)


def label_account(handle: str, specs: list[dict] | None = None, formats: list[dict] | None = None) -> dict:
    """Aggregate an account's studied reels into a single NICHE LABEL: dominant category, persona,
    format, face read, and a human-readable label string. `specs` = fresh study specs for the account;
    else derive from the account's outlier_examples in formats.json."""
    import state as S
    if specs is None:
        formats = formats if formats is not None else S.get_formats().get("formats", [])
        specs = [e for f in formats for e in f.get("outlier_examples", []) if e.get("handle") == handle]
    if not specs:
        return {}
    category = _mode(s.get("category") for s in specs)
    persona = _mode(s.get("persona") for s in specs)
    body = _mode(s.get("body_type") for s in specs)
    fmt = _mode(s.get("format_type") or s.get("format_guess") for s in specs)
    spectrum = _mode(s.get("face_spectrum") for s in specs)
    fcs = [s.get("face_convert") for s in specs if isinstance(s.get("face_convert"), (int, float))]
    ufs = [s.get("us_fit") for s in specs if isinstance(s.get("us_fit"), (int, float))]
    fc_avg = round(sum(fcs) / len(fcs)) if fcs else None
    uf_avg = round(sum(ufs) / len(ufs)) if ufs else None

    # Dominant Niche = Persona + Face/body + Content Format
    persona_part = category or persona or "unclassified"
    face_read = (spectrum or "").replace("_", "-") or None
    face_body = " · ".join(x for x in [face_read, body] if x) or "—"
    fmt_part = (fmt or "").replace("_", " ") or "—"
    dominant = {"persona": persona_part, "face_body": face_body, "content_format": fmt_part,
                "styling": persona if persona and persona != category else None,
                "one_liner": f"{persona_part} + {face_body} + {fmt_part}"}

    return {"label": dominant["one_liner"], "dominant_niche": dominant,
            "category": category, "persona": persona, "body_type": body, "primary_format": fmt,
            "face_spectrum": spectrum, "face_convert_avg": fc_avg, "face_band": band(fc_avg),
            "us_fit_avg": uf_avg, "reels_labeled": len(specs)}


def format_niche_report(handle: str, lab: dict | None = None, formats: list[dict] | None = None) -> str:
    """The per-account Dominant-Niche report: Persona + Face/body + Content Format. Works for any
    account (competitor or ours) that has niche-tagged content."""
    if lab is None:
        lab = label_account(handle, formats=formats)
    if not lab or not lab.get("dominant_niche"):
        return f"**{handle}** — not enough niche-tagged content yet. Run `/study` on it first."
    d = lab["dominant_niche"]
    L = [f"**{handle} — Dominant Niche**", "",
         f"> **{d['one_liner']}**", "",
         f"- **Persona:** {d['persona']}" + (f"  ({d['styling']})" if d.get("styling") else ""),
         f"- **Face/body:** {d['face_body']}"
         + (f"  · face-convert {lab['face_convert_avg']}/100 ({lab.get('face_band')})" if lab.get("face_convert_avg") is not None else ""),
         f"- **Content Format:** {d['content_format']}"]
    if lab.get("us_fit_avg") is not None:
        L.append(f"- **US-fit:** {lab['us_fit_avg']}/100")
    L.append(f"- _based on {lab.get('reels_labeled', 0)} analyzed reels_")
    return "\n".join(L)


def market_intel(formats: list[dict] | None = None) -> dict:
    """Build the Market Intelligence view: niches (by category) → content-format examples, with
    labels, stats, and account rosters. This is the 'what is every niche doing + show me examples' board."""
    import state as S
    formats = _strip_ours(formats if formats is not None else S.get_formats().get("formats", []))
    accounts = S.get_competitors().get("accounts", {})
    examples = [dict(e, _format_id=f.get("id"), _format_name=f.get("name", f.get("id")),
                     _lane=f.get("recommended_lane"))
                for f in formats for e in f.get("outlier_examples", [])]

    niches = {}
    for e in examples:
        cat = e.get("category") or "unclassified"
        n = niches.setdefault(cat, {"label": cat, "accounts": set(), "examples": [],
                                    "formats": {}, "face": [], "us": []})
        n["accounts"].add(e.get("handle"))
        n["examples"].append(e)
        ft = e.get("format_type") or "other"
        n["formats"].setdefault(ft, []).append(e)
        if isinstance(e.get("face_convert"), (int, float)):
            n["face"].append(e["face_convert"])
        if isinstance(e.get("us_fit"), (int, float)):
            n["us"].append(e["us_fit"])

    out = []
    for cat, n in niches.items():
        faces, uss = n["face"], n["us"]
        # content-format breakdown with the top example reels per format
        fmts = []
        for ft, exs in sorted(n["formats"].items(), key=lambda kv: -len(kv[1])):
            top = sorted(exs, key=lambda e: e.get("multiplier") or 0, reverse=True)[:6]
            fmts.append({"format": ft, "count": len(exs), "examples": [{
                "handle": e.get("handle"), "url": e.get("url"), "multiplier": e.get("multiplier"),
                "us_fit": e.get("us_fit"), "face_convert": e.get("face_convert"),
                "thumb": e.get("thumb"), "summary": e.get("summary", ""),
                "format_name": e.get("_format_name")} for e in top]})
        out.append({
            "label": cat, "accounts": sorted(a for a in n["accounts"] if a),
            "n_accounts": len([a for a in n["accounts"] if a]), "n_examples": len(n["examples"]),
            "face_convert_avg": round(sum(faces) / len(faces)) if faces else None,
            "us_fit_avg": round(sum(uss) / len(uss)) if uss else None,
            "peak": round(max((e.get("multiplier") or 0) for e in n["examples"]), 1),
            "validated": len([a for a in n["accounts"] if a]) >= 2,
            "formats": fmts,
        })
    out.sort(key=lambda r: (r["n_accounts"], r["n_examples"]), reverse=True)

    # account roster with each account's niche label
    roster = [{"handle": h, "niche": (a.get("niche") or {}).get("label"),
               "category": (a.get("niche") or {}).get("category"),
               "face_convert": (a.get("niche") or {}).get("face_convert_avg"),
               "us_fit": (a.get("niche") or {}).get("us_fit_avg")}
              for h, a in accounts.items()]
    roster.sort(key=lambda r: (r.get("category") or "zzz"))

    return {"niches": out, "roster": roster,
            "totals": {"niches": len(out), "accounts": len(accounts), "examples": len(examples)}}


def _thumb_b64(path, px: int = 220) -> str:
    """Tiny base64 JPEG data-URI for a frame image (via ffmpeg), so the dashboard is self-contained.
    Returns '' if no usable image."""
    if not path or not Path(str(path)).exists():
        return ""
    import subprocess, config_loader as C
    ff = C.get("assets.ffmpeg", "") or "ffmpeg"
    try:
        p = subprocess.run([ff, "-v", "error", "-i", str(path), "-vf", f"scale={px}:-2",
                            "-frames:v", "1", "-f", "mjpeg", "-"],
                           capture_output=True, timeout=20)
        if p.returncode == 0 and p.stdout:
            return "data:image/jpeg;base64," + base64.b64encode(p.stdout).decode()
    except Exception:
        pass
    return ""


def render_market_html(mi: dict) -> str:
    """Self-contained Market Intelligence board: account roster with niche labels, and per-niche
    content-format example galleries (thumbnails when frames are available)."""
    t = mi["totals"]
    FACE_C = {"strong": "#37c871", "workable": "#4a9eff", "off_target": "#ff9f43", "repels": "#ff5c5c", None: "#6b6b6b"}

    def esc(s):
        return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    tiles = "".join(f'<div class="tile"><div class="tv">{esc(v)}</div><div class="tl">{esc(k)}</div></div>'
                    for k, v in [("Niches", t["niches"]), ("Accounts", t["accounts"]), ("Example reels", t["examples"])])

    # account roster: account -> niche label
    rrows = ""
    for r in mi["roster"]:
        fc = r.get("face_convert")
        chip = (f'<span class="chip" style="background:{FACE_C.get(band(fc))}22;color:{FACE_C.get(band(fc))}">face {fc}</span>'
                if isinstance(fc, (int, float)) else "")
        rrows += (f"<tr><td>{esc(r['handle'])}</td><td>{esc(r.get('niche') or '—')}</td>"
                  f"<td>{chip}</td><td class='sub'>{('US '+str(r['us_fit'])) if r.get('us_fit') is not None else ''}</td></tr>")
    roster_card = (f'<div class="card"><h2>Account roster <span class="hint">each input account → its niche label</span></h2>'
                   f'<table><thead><tr><th>Account</th><th>Niche label</th><th>Face</th><th>US-fit</th></tr></thead>'
                   f'<tbody>{rrows or "<tr><td colspan=4 class=sub>No labeled accounts yet — /study labels them.</td></tr>"}</tbody></table></div>')

    # niche panels with content-format example galleries
    panels = ""
    for n in mi["niches"]:
        val = '<span class="chip" style="background:#37c87122;color:#37c871">validated</span>' if n["validated"] else '<span class="sub">thin</span>'
        fcb = band(n["face_convert_avg"])
        fchip = (f'<span class="chip" style="background:{FACE_C.get(fcb)}22;color:{FACE_C.get(fcb)}">face {n["face_convert_avg"]} {esc(fcb)}</span>'
                 if n["face_convert_avg"] is not None else "")
        uchip = f'<span class="chip muted">US {n["us_fit_avg"]}</span>' if n["us_fit_avg"] is not None else ""
        fmt_blocks = ""
        for fb in n["formats"]:
            cards = ""
            for e in fb["examples"]:
                thumb = _thumb_b64(e.get("thumb"))
                media = (f'<img src="{thumb}" alt="">' if thumb else '<div class="noimg">reel</div>')
                url = esc(e.get("url") or "")
                link = f'<a href="{url}" target="_blank">open ↗</a>' if url else ""
                uf = f'US {e["us_fit"]}' if e.get("us_fit") is not None else ""
                fcx = f'face {e["face_convert"]}' if e.get("face_convert") is not None else ""
                cards += (f'<div class="ex">{media}<div class="exmeta"><b>{e.get("multiplier")}x</b> '
                          f'<span class="sub">{esc(e.get("handle"))}</span><div class="exsub">{uf} {fcx}</div>'
                          f'<div class="exsum">{esc((e.get("summary") or "")[:70])}</div>{link}</div></div>')
            fmt_blocks += (f'<div class="fmt"><div class="fmthead">{esc(fb["format"].replace("_"," "))} '
                           f'<span class="sub">×{fb["count"]}</span></div><div class="exrow">{cards}</div></div>')
        panels += (f'<div class="card niche"><div class="nhead"><h2>{esc(n["label"])}</h2>'
                   f'<div class="nchips">{val} <span class="chip muted">{n["n_accounts"]} accts</span> '
                   f'<span class="chip muted">{n["n_examples"]} reels</span> <span class="chip muted">peak {n["peak"]}x</span> {fchip} {uchip}</div></div>'
                   f'<div class="sub" style="margin:4px 0 12px">{esc(", ".join(n["accounts"]))}</div>{fmt_blocks}</div>')

    empty = not mi["niches"] and not mi["roster"]
    body = ('<div class="empty">No niche data yet. Run <code>/scan</code> + <code>/study</code> on a '
            'few competitors — accounts get labeled and their content lands here.</div>') if empty else \
           f'<div class="tiles">{tiles}</div>{roster_card}{panels}'

    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Reels — Market Intelligence</title>
<style>
:root{{--bg:#141413;--card:#1e1e1c;--line:#2e2e2b;--txt:#eceae3;--mut:#9a978d;--acc:#7c5cff}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px;max-width:1100px;margin:0 auto}}
h1{{font-size:26px;font-weight:800;letter-spacing:-.5px}}h1 span{{color:var(--acc)}}
.meta{{color:var(--mut);margin:4px 0 22px;font-size:12px}}
.tiles{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:16px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}
.tv{{font-size:26px;font-weight:800;color:var(--acc)}}.tl{{color:var(--mut);font-size:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}}
.card h2{{font-size:15px}}.hint{{color:var(--mut);font-weight:400;font-size:11px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--mut);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.04em;padding:6px 8px;border-bottom:1px solid var(--line)}}
td{{padding:8px;border-bottom:1px solid var(--line)}}
.sub{{color:var(--mut);font-size:11px}}
.chip{{padding:2px 8px;border-radius:20px;font-size:11px;font-weight:700}}.chip.muted{{background:#2c2c29;color:#b7b4aa}}
.niche .nhead{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px}}
.nchips{{display:flex;gap:6px;flex-wrap:wrap;align-items:center}}
.fmt{{margin-top:12px}}.fmthead{{font-weight:600;font-size:13px;margin-bottom:8px;text-transform:capitalize}}
.exrow{{display:flex;gap:10px;overflow-x:auto;padding-bottom:6px}}
.ex{{flex:0 0 150px;background:#141413;border:1px solid var(--line);border-radius:10px;overflow:hidden}}
.ex img{{width:100%;height:150px;object-fit:cover;display:block}}
.noimg{{width:100%;height:150px;display:flex;align-items:center;justify-content:center;color:#555;background:#171716;font-size:12px}}
.exmeta{{padding:8px}}.exsub{{color:var(--acc);font-size:11px;margin:2px 0}}.exsum{{color:var(--mut);font-size:10px;line-height:1.35;margin-bottom:6px}}
.exmeta a{{color:var(--acc);text-decoration:none;font-size:11px}}
.empty{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:40px;text-align:center;color:var(--mut)}}
code{{background:#2c2c29;padding:1px 6px;border-radius:5px;color:var(--acc)}}
@media(max-width:720px){{.tiles{{grid-template-columns:1fr}}}}
</style></head><body>
<h1>Reels — <span>Market Intelligence</span></h1>
<div class="meta">Niches, labels & content-format examples across the field · reels-expert</div>
{body}
</body></html>"""


def build_market_dashboard(out_path: str | None = None) -> str:
    mi = market_intel()
    out = Path(out_path) if out_path else (ROOT / "reports" / "market_intel.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_market_html(mi), encoding="utf-8")
    return str(out)


def content_formats(handle: str, specs: list[dict] | None = None, formats: list[dict] | None = None) -> dict:
    """The account's content-format profile from MULTIPLE analyzed pieces (not one datapoint).
    Aggregates format_type across the account's studied reels → distribution, dominant format, and
    per-format performance. `specs` = fresh study specs; else derive from formats.json outlier_examples."""
    if specs is None:
        import state as S
        formats = formats if formats is not None else S.get_formats().get("formats", [])
        target = ("@" + str(handle or "").lstrip("@")).lower()
        specs = [e for f in formats for e in f.get("outlier_examples", [])
                 if ("@" + str(e.get("handle") or "").lstrip("@")).lower() == target]
    # One reel can appear in more than one historical cluster. Count its current operator-assigned
    # category once so moving it immediately changes the creator percentages instead of leaving a
    # duplicate behind in the old category.
    unique = {}
    anonymous = []
    for e in specs:
        key = (e.get("url") or "").strip()
        if key:
            unique[key] = e
        else:
            anonymous.append(e)
    specs = list(unique.values()) + anonymous
    total = len(specs)
    if not total:
        return {"total": 0, "distribution": [], "dominant": None, "dominant_share": None}
    dist, perf = {}, {}
    for e in specs:
        ft = canonical_format(e)      # canonical bucket, not a granular per-reel label
        dist[ft] = dist.get(ft, 0) + 1
        perf.setdefault(ft, []).append(e.get("multiplier") or e.get("views") or 0)
    rows = []
    for ft, n in sorted(dist.items(), key=lambda kv: -kv[1]):
        vals = [v for v in perf[ft] if v]
        rows.append({"format": ft, "count": n, "share": round(100 * n / total),
                     "avg_perf": round(sum(vals) / len(vals), 1) if vals else None})
    return {"total": total, "distribution": rows, "dominant": rows[0]["format"] if rows else None,
            "dominant_share": rows[0]["share"] if rows else None}


def format_content_report(handle: str, cf: dict | None = None, specs: list[dict] | None = None,
                          formats: list[dict] | None = None) -> str:
    """Standalone Content-Format report for an account — which formats they run + how each performs."""
    cf = cf or content_formats(handle, specs=specs, formats=formats)
    if not cf["total"]:
        return (f"**{handle} — Content Format report**\n\n_No analyzed content yet. Run `/study` on this "
                f"account (or `/insights`-analyze our own reels) so format is read from real content, "
                f"not a single image._")
    L = [f"**{handle} — Content Format report** _(from {cf['total']} analyzed reels — multi-datapoint)_", "",
         f"Dominant format: **{cf['dominant']}** ({cf['dominant_share']}% of content)", "",
         "| format | share | reels | avg perf |", "|---|---|---|---|"]
    for r in cf["distribution"]:
        L.append(f"| {r['format'].replace('_',' ')} | {r['share']}% | {r['count']} | {r['avg_perf'] or '—'} |")
    return "\n".join(L)


def account_top_formats(handle: str, formats: list[dict] | None = None, k: int = 4) -> list[dict]:
    """This account's top-performing content formats with example reels (for the niche card)."""
    import state as S
    formats = formats if formats is not None else S.get_formats().get("formats", [])
    exs = [e for f in formats for e in f.get("outlier_examples", []) if e.get("handle") == handle]
    by = {}
    for e in exs:
        by.setdefault(canonical_format(e), []).append(e)     # canonical buckets
    out = []
    for ft, items in sorted(by.items(), key=lambda kv: -len(kv[1]))[:k]:
        top = sorted(items, key=lambda e: e.get("multiplier") or 0, reverse=True)[:3]
        out.append({"format": ft, "count": len(items),
                    "peak": round(max((e.get("multiplier") or 0) for e in items), 1),
                    "examples": top})
    return out


def _img_b64(path, px: int = 460) -> str:
    if not path or not Path(str(path)).exists():
        return ""
    import subprocess, config_loader as C
    ff = C.get("assets.ffmpeg", "") or "ffmpeg"
    try:
        p = subprocess.run([ff, "-v", "error", "-i", str(path), "-vf", f"scale={px}:-2",
                            "-frames:v", "1", "-f", "mjpeg", "-"], capture_output=True, timeout=20)
        if p.returncode == 0 and p.stdout:
            return "data:image/jpeg;base64," + base64.b64encode(p.stdout).decode()
    except Exception:
        pass
    try:
        return "data:image/jpeg;base64," + base64.b64encode(Path(str(path)).read_bytes()).decode()
    except Exception:
        return ""


def _embed_url(url) -> str | None:
    """IG permalink -> playable embed iframe URL (works for /reel/, /p/, /tv/)."""
    if not url:
        return None
    m = re.search(r"/(reel|p|tv)/([A-Za-z0-9_-]+)", str(url))
    return f"https://www.instagram.com/{m.group(1)}/{m.group(2)}/embed/" if m else None


def render_niche_card(handle: str, vp: dict, top_formats: list[dict] | None = None,
                      cf: dict | None = None) -> str:
    """Visual niche report card: the model's clearest face+body shot + Dominant Niche + why +
    content-format mix (multi-datapoint) + top formats."""
    def esc(s):
        return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    FC = {"strong": "#37c871", "workable": "#4a9eff", "off_target": "#ff9f43", "repels": "#ff5c5c", None: "#6b6b6b"}
    # content-format mix (from multiple analyzed reels)
    if cf and cf.get("total"):
        mix = ""
        for r in cf["distribution"]:
            mix += (f'<div class="mixrow"><span class="ml">{esc(r["format"].replace("_"," "))}</span>'
                    f'<div class="bar"><i style="width:{r["share"]}%"></i></div>'
                    f'<b>{r["share"]}%</b><span class="sub">{r["count"]} reels'
                    + (f' · {r["avg_perf"]} avg' if r.get("avg_perf") else '') + '</span></div>')
        mixcard = (f'<div class="card"><h2>Content format mix <span class="hint">from {cf["total"]} analyzed reels · dominant {esc(cf.get("dominant"))} ({cf.get("dominant_share")}%)</span></h2>{mix}</div>')
    else:
        mixcard = ('<div class="card"><h2>Content format mix</h2><div class="sub">Not analyzed yet — run '
                   '<code>/study</code> so the format is read from the account\'s real content (many reels), '
                   'not a single image.</div></div>')
    hero = _img_b64(vp.get("best_image_path"))
    heroimg = f'<img src="{hero}" alt="model">' if hero else '<div class="noimg">no image</div>'
    fcb = vp.get("face_band")
    fchip = (f'<span class="chip" style="background:{FC.get(fcb)}22;color:{FC.get(fcb)}">face {vp.get("face_convert")}/100 · {esc(fcb)}</span>'
             if vp.get("face_convert") is not None else "")
    fmts = ""
    for f in (top_formats or []):
        flabel = esc(f["format"].replace("_", " "))
        cells = ""
        for e in f.get("examples", []):
            emb = _embed_url(e.get("url"))
            if emb:  # playable reel embed
                cells += (f'<div class="embed"><iframe src="{emb}" loading="lazy" scrolling="no" '
                          f'frameborder="0" allowfullscreen></iframe>'
                          f'<div class="elabel"><b>{flabel}</b> · {e.get("multiplier")}x</div></div>')
            else:    # fallback thumbnail if we can't build an embed
                tb = _img_b64(e.get("thumb"), 160)
                inner = (f'<img src="{tb}">' if tb else '<div class="tnoimg">reel</div>')
                cells += (f'<a class="embed th" href="{esc(e.get("url") or "")}" target="_blank">{inner}'
                          f'<div class="elabel"><b>{flabel}</b> · {e.get("multiplier")}x</div></a>')
        fmts += (f'<div class="fmt"><div class="fmthead">{flabel} '
                 f'<span class="sub">×{f.get("count")} · peak {f.get("peak")}x</span></div>'
                 f'<div class="embeds">{cells}</div></div>')
    if not fmts:
        fmts = '<div class="sub">Watchable format examples appear once this account is studied (/study).</div>'
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Niche — {esc(handle)}</title>
<style>
:root{{--bg:#141413;--card:#1e1e1c;--line:#2e2e2b;--txt:#eceae3;--mut:#9a978d;--acc:#7c5cff}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font:14px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px;max-width:1000px;margin:0 auto}}
h1{{font-size:24px;font-weight:800}}h1 span{{color:var(--acc)}}
.meta{{color:var(--mut);font-size:12px;margin:4px 0 20px}}
.top{{display:grid;grid-template-columns:320px 1fr;gap:20px}}
.hero{{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden}}
.hero img{{width:100%;display:block}}
.noimg{{height:400px;display:flex;align-items:center;justify-content:center;color:#555}}
.info{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px}}
.dominant{{font-size:20px;font-weight:800;color:var(--acc);margin-bottom:6px}}
.chip{{padding:2px 9px;border-radius:20px;font-size:11px;font-weight:700}}
.why{{background:#141413;border-left:3px solid var(--acc);border-radius:6px;padding:12px 14px;margin:14px 0;color:#d8d5cc;font-style:italic}}
.kv{{display:grid;grid-template-columns:90px 1fr;gap:6px 12px;margin-top:10px}}
.kv b{{color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;margin-top:18px}}
.card h2{{font-size:15px;margin-bottom:12px}}
.fmt{{margin-bottom:14px}}.fmthead{{font-weight:600;text-transform:capitalize;margin-bottom:8px}}
.sub{{color:var(--mut);font-size:11px;font-weight:400}}
.thumbs{{display:flex;gap:8px;flex-wrap:wrap}}
.th{{position:relative;width:90px;height:120px;border-radius:8px;overflow:hidden;border:1px solid var(--line);text-decoration:none}}
.th img{{width:100%;height:100%;object-fit:cover}}
.tnoimg{{width:100%;height:100%;display:flex;align-items:center;justify-content:center;color:#555;background:#171716;font-size:11px}}
.th span{{position:absolute;bottom:4px;left:4px;background:#000a;color:#fff;font-size:10px;font-weight:700;padding:1px 5px;border-radius:4px}}
.mixrow{{display:flex;align-items:center;gap:10px;margin-bottom:9px}}
.ml{{width:120px;text-transform:capitalize;font-size:13px}}
.bar{{flex:1;height:8px;background:#2c2c29;border-radius:6px;overflow:hidden}}
.bar i{{display:block;height:100%;background:linear-gradient(90deg,var(--acc),#b39bff)}}
.mixrow b{{width:42px;text-align:right}}
.embeds{{display:flex;gap:14px;flex-wrap:wrap}}
.embed{{width:280px;background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;text-decoration:none}}
.embed iframe{{width:100%;height:440px;border:0;display:block;background:#fff}}
.embed .tnoimg,.embed img{{width:100%;height:360px;object-fit:cover;display:block}}
.elabel{{padding:7px 10px;font-size:11px;color:var(--mut);background:var(--card)}}
.elabel b{{color:var(--acc);text-transform:capitalize}}
@media(max-width:720px){{.top{{grid-template-columns:1fr}}.embed{{width:100%}}}}
</style></head><body>
<h1>Niche — <span>{esc(handle)}</span></h1>
<div class="meta">Visual niche profile · clearest face+body chosen by Gemini · reels-expert</div>
<div class="top">
  <div class="hero">{heroimg}</div>
  <div class="info">
    <div class="dominant">{esc(vp.get('dominant_niche') or 'unclassified')}</div>
    <div>{fchip}</div>
    <div class="why">{esc(vp.get('why_this_niche') or '')}</div>
    <div class="kv">
      <b>Persona</b><span>{esc(vp.get('persona'))}</span>
      <b>Face</b><span>{esc(vp.get('face'))}</span>
      <b>Body</b><span>{esc(vp.get('body'))}</span>
      <b>Format</b><span>{esc(vp.get('content_format'))} <span class="sub">({esc(vp.get('content_format_source'))})</span></span>
    </div>
  </div>
</div>
{mixcard}
<div class="card"><h2>Top performing content formats</h2>{fmts}</div>
</body></html>"""


def build_niche_profile(handle: str, image_paths: list[str], out_path: str | None = None,
                        format_hint: str = "", formats: list[dict] | None = None) -> dict:
    """Visual identity (face+body+persona) from images + CONTENT-FORMAT from multi-datapoint content
    analysis of the account (not the images). Writes the card HTML."""
    vp = visual_profile(image_paths, handle=handle, format_hint=format_hint)
    hk = handle if handle.startswith("@") else f"@{handle}"
    cf = content_formats(hk, formats=formats)
    if not cf["total"]:
        cf = content_formats(handle.lstrip("@"), formats=formats)
    tops = account_top_formats(hk, formats) or account_top_formats(handle.lstrip("@"), formats)

    # AUTHORITATIVE content format = multi-datapoint content analysis; images can't tell format reliably
    if cf.get("dominant"):
        fmt = cf["dominant"]
        vp["content_format"] = fmt.replace("_", " ")
        vp["content_format_source"] = f"content analysis of {cf['total']} reels ({cf.get('dominant_share')}%)"
    else:
        fmt = None
        vp["content_format"] = "needs content analysis (/study)"
        vp["content_format_source"] = "not analyzed — do not trust a single-image guess"
    # compose the Dominant Niche one-liner from the AGGREGATED parts
    persona = vp.get("persona") or "unclassified"
    fb = " · ".join(x for x in [(vp.get("face_spectrum") or "").replace("_", "-") or None, vp.get("body")] if x) or "—"
    vp["dominant_niche"] = f"{persona} + {fb} + {(fmt or 'format TBD').replace('_',' ')}"

    out = Path(out_path) if out_path else (ROOT / "reports" / f"niche_{handle.lstrip('@')}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_niche_card(handle, vp, tops, cf), encoding="utf-8")
    return {"profile": vp, "content_formats": cf, "top_formats": tops, "card": str(out)}


def test_matrix(hold: dict | None = None) -> list[str]:
    """Suggest hold-2-vary-1 A/B tests (the course's systematic method)."""
    hold = hold or {}
    cat = hold.get("category", "your category")
    persona = hold.get("persona", "your persona")
    fmt = hold.get("format_type", "talking_head")
    face = hold.get("face", "the winning face")
    return [
        f"Vary FACE: fix persona ({persona}) + format ({fmt}); swap face blonde -> brunette -> latina -> asian across accounts; keep the highest-converting.",
        f"Vary FORMAT: fix {face} + persona ({persona}); test viral vs talking_head vs thirst_trap to find the best traffic engine.",
        f"Vary PERSONA: fix {face} + format ({fmt}); test styling variants within {cat} (e.g. uniform vs casual vs alt).",
    ]


# ---------------- report formatters ----------------
def format_report(agg: dict) -> str:
    if not agg["categories"] and agg["field_face_avg"] is None:
        return ("**Niche analysis — not enough tagged data.** Run `/study` on a few competitors first "
                "(it now tags face/niche per reel), then `/niche`.")
    L = ["**Niche landscape** — Face × Persona × Format across the field", ""]
    if agg["field_face_avg"] is not None:
        L.append(f"- Field face-convert avg: **{agg['field_face_avg']}/100** ({band(agg['field_face_avg'])})")
    if agg["validated_niches"]:
        L.append("- **Validated niches** (≥2 accounts = proven demand): "
                 + ", ".join(f"{c['value']} ({c['accounts']} accts)" for c in agg["validated_niches"][:6]))
    if agg["formats_mix"]:
        L.append("- **Format mix:** " + ", ".join(f"{c['value']} ×{c['count']}" for c in agg["formats_mix"]))
    if agg["face_spectra"]:
        L.append("- **Face spectrum:** " + ", ".join(f"{c['value']} ×{c['count']}" for c in agg["face_spectra"]))
    L.append("")
    L.append("**Suggested tests (hold two, vary one):**")
    for t in test_matrix():
        L.append(f"- {t}")
    return "\n".join(L)


if __name__ == "__main__":
    # offline: heuristic finalize + a synthetic aggregate
    for g in ("dancing", "talking_head", "skit"):
        print(g, "->", finalize({"format_guess": g})["format_type"])
    demo = [{"outlier_examples": [
        {"handle": "@a", "category": "flight attendant", "format_type": "talking_head", "face_spectrum": "feminine_youthful", "face_convert": 84},
        {"handle": "@b", "category": "flight attendant", "format_type": "thirst_trap", "face_spectrum": "feminine_youthful", "face_convert": 78},
        {"handle": "@c", "category": "goth", "format_type": "thirst_trap", "face_spectrum": "masculine_striking", "face_convert": 41}]}]
    print(format_report(aggregate_niches(demo)))
