"""USR feedback loop: complete per-Reel result history + the positive Cluster x USR-thesis library derived from it.

Owner 2026-10-19 (Scarlett operates this loop through the board and the hole.fm tools):
- One store, no parallel library: the history lives in state/usr_library.json under "evidence", next to the thesis
  libraries (core/usr_library.py) whose frozen per-EC mappings say which Outfit / Background / Presentation an EC used.
- SIX elements are stored for every Reel: Outfit, Background, Presentation (the adjustable thesis controls, highlighted)
  and Language, Music/Audio, CTA (recorded exactly as used, with their source reference, LOCKED to the source Reel and
  never adjustable here). Unknown details stay unknown; nothing is inferred or fabricated.
- The positive library is a VIEW over the history, never hand-entered: a Reel is a positive signal when its measured
  USR is STRICTLY above 30% (POSITIVE_USR_THRESHOLD) with traceable reached-audience US geography, actual publication
  time, a declared read age, valid tracking (score-eligible lineage) and known Outfit + Background. This >30% library
  criterion is separate from the >=30% Test pass rules, which this module never reads or changes.
- Every result (failures, unknown geography, incomplete assets) stays in the history for diagnosis. Re-ingesting the
  same reading is a no-op; a new reading of the same Reel is appended (measurement history); a correction marks the
  corrected reading. A Reel that was positive and no longer is gets flagged so it is not recommended.
- Nothing here approves a Test, dispatches generation, spends, publishes, schedules or changes accounts or repair limits.
  Correlation only: a high USR may also come from the source's language, audio or CTA, so no output ever attributes
  success to Outfit / Background / Presentation alone.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timezone

try:
    from . import usr_library as L
    from . import reel_lineage as RLN
except ImportError:
    import usr_library as L
    import reel_lineage as RLN

SCHEMA = "usr-evidence.v1"
POSITIVE_USR_THRESHOLD = 30.0          # strictly above; the Test pass rule (>=30) is a different, untouched rule
ADJUSTABLE = ("outfit", "background", "presentation")
LOCKED = ("language", "music", "cta")
ELEMENTS = ADJUSTABLE + LOCKED
LABELS = {"outfit": "Outfit", "background": "Background", "presentation": "Presentation",
          "language": "Language", "music": "Music / audio", "cta": "CTA"}
GEO_BASES = ("accounts_reached", "views", "owner_hand_reading", "unknown")
STAGE_OF = {"account_qualification": "qualification", "qualification": "qualification", "stage_a": "stage_a",
            "stage_b": "stage_b", "production": "production", "c1": "c1", "c2": "c2",
            "usr_repair": "usr_repair", "pvr_repair": "pvr_repair"}
ATTRIBUTION_NOTE = ("Correlation, not cause: this result also used the source Reel's language, audio and CTA, so its USR "
                    "may come from those as much as from Outfit, Background or Presentation.")
CROSS_CLUSTER_NOTE = "Experimental: transfer to another cluster is not shown by this evidence."
UNKNOWN = "unknown"
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _num(value):
    if isinstance(value, bool) or value is None or value == "":
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _store(data: dict) -> dict:
    ev = data.setdefault("evidence", {"schema": SCHEMA, "reels": {}})
    ev.setdefault("schema", SCHEMA)
    ev.setdefault("reels", {})
    return ev


def _key(profile_id: str, reel_url: str) -> str:
    return f"{profile_id}::{RLN.canonical_url(reel_url)}"


def _unknown(reason: str = "not recorded", source_ref=None) -> dict:
    return {"known": False, "value": None, "reason": reason, "source_ref": source_ref}


def _element(value, *, source: str, source_ref=None, item_id=None, locked: bool) -> dict:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str) if value is not None else None
    if text is None or not str(text).strip() or str(text).strip().upper() in {"UNVERIFIED", "UNKNOWN", "PENDING", "TBD"}:
        return {**_unknown("not verifiably recorded", source_ref), "locked": locked}
    return {"known": True, "value": str(text).strip()[:500], "source": source, "source_ref": source_ref,
            "item_id": item_id, "locked": locked}


# ---------------------------------------------------------------------------------------------------- six elements
def _from_mapping(package_id, version, ec_id, libs):
    """Outfit / Background / Presentation from the thesis library's per-EC mapping (frozen once produced)."""
    if not package_id or version is None or not ec_id:
        return {}
    lib = (libs or {}).get(package_id) or {}
    m = ((lib.get("mappings") or {}).get(str(version)) or {}).get(ec_id) or {}
    out = {}
    for fam in ADJUSTABLE:
        sel = (m.get("selections") or {}).get(fam)
        if sel and sel.get("label"):
            out[fam] = _element(sel["label"], source=f"usr_library mapping {package_id} V{version}", item_id=sel.get("item_id"),
                                source_ref={"package_id": package_id, "version": int(version), "ec_id": ec_id}, locked=False)
    return out


def _from_recipe(card: dict | None):
    """Language / Music / CTA as recorded on the EC card's usr_recipe, with the source Reel reference. The card's
    outfit/background are source observations or drafts, not the produced assets, so they are NOT used for the
    adjustable controls (those come only from the frozen library mapping)."""
    rec = (card or {}).get("usr_recipe") or {}
    src = rec.get("source") or {}
    ref = {k: src.get(k) for k in ("url", "content_id", "sha256") if src.get(k)} or None
    la = rec.get("language_audio") or {}
    cta = rec.get("cta")
    if isinstance(cta, dict):
        cta = cta.get("text") or cta.get("value") or cta.get("used") or cta.get("source")
    return {"language": _element(la.get("speech") or la.get("language"), source="ec usr_recipe (source Reel)", source_ref=ref, locked=True),
            "music": _element(la.get("music") or la.get("audio"), source="ec usr_recipe (source Reel)", source_ref=ref, locked=True),
            "cta": _element(cta, source="ec usr_recipe (source Reel)", source_ref=ref, locked=True)}


def six_elements(explicit: dict | None = None, *, package_id=None, version=None, ec_id=None, card=None, libs=None) -> dict:
    """All six, in display order. Precedence: frozen library mapping (adjustable) / explicit caller record / card recipe.
    Locked elements are never taken from a thesis library: they belong to the source Reel."""
    explicit = explicit or {}
    unknown_keys = set(explicit) - set(ELEMENTS)
    if unknown_keys:
        raise ValueError("unknown elements: " + ", ".join(sorted(unknown_keys)))
    out = {e: {**_unknown(), "locked": e in LOCKED} for e in ELEMENTS}
    out.update({k: v for k, v in _from_recipe(card).items() if v.get("known") or not out[k].get("source_ref")})
    for e, raw in explicit.items():
        if raw in (None, "", {}):
            continue
        if not isinstance(raw, dict):
            raw = {"value": raw}
        if e in LOCKED and not raw.get("source_ref"):
            raise ValueError(f"{LABELS[e]} is locked to the source Reel: record it with its source_ref (the source Reel)")
        out[e] = _element(raw.get("value"), source=str(raw.get("source") or "recorded")[:120], source_ref=raw.get("source_ref"),
                          item_id=raw.get("item_id"), locked=e in LOCKED)
    out.update(_from_mapping(package_id, version, ec_id, libs))
    return out


# ---------------------------------------------------------------------------------------------------- eligibility
def eligibility(entry: dict, threshold: float = POSITIVE_USR_THRESHOLD) -> dict:
    """Positive-library eligibility of one Reel from its CURRENT reading. Reasons are kept for diagnosis."""
    r = current(entry)
    reasons = []
    usr = _num((r or {}).get("us_pct"))
    reach = _num((r or {}).get("reach"))
    if r is None:
        reasons.append("no_reading")
    else:
        if usr is None:
            reasons.append("geography_missing")                 # unknown, never zero
        basis = r.get("geo_basis") or "unknown"
        verified = basis == "accounts_reached" or bool((entry.get("review") or {}).get("basis_verified"))
        if usr is not None and not verified:
            reasons.append("geography_basis_unverified")
        if r.get("read_age_hours") is None:
            reasons.append("read_age_undeclared")
        if reach is None or reach <= 0:
            reasons.append("reach_missing")
    if not entry.get("published_at"):
        reasons.append("publication_time_missing")
    if not (entry.get("tracking") or {}).get("valid"):
        reasons.append("tracking_unverified")
    el = entry.get("elements") or {}
    if not all((el.get(f) or {}).get("known") for f in ("outfit", "background")):
        reasons.append("assets_incomplete")
    if (entry.get("flags") or {}).get("removed"):
        reasons.append("post_removed")
    if usr is not None and not usr > threshold:
        reasons.append("not_above_positive_threshold")
    return {"positive": not reasons, "reasons": reasons, "usr": usr, "reach": reach, "threshold": threshold,
            "rule": f"USR strictly above {threshold:g}% (library rule; Test pass rules are separate and unchanged)"}


def current(entry: dict):
    rid = entry.get("current_reading_id")
    return next((r for r in entry.get("readings") or [] if r["id"] == rid), None)


# ---------------------------------------------------------------------------------------------------- ingestion
def _clean_reading(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("a reading is an object")
    captured = str(raw.get("captured_at") or "").strip()
    if not captured:
        raise ValueError("a reading needs captured_at (when it was read)")
    usr = _num(raw.get("us_pct"))
    if usr is not None and not 0 <= usr <= 100:
        raise ValueError("us_pct is a percentage 0-100, or omitted when unknown")
    reach = _num(raw.get("reach"))
    if reach is not None and reach < 0:
        raise ValueError("reach cannot be negative")
    age = _num(raw.get("read_age_hours"))
    pv = _num(raw.get("profile_visits"))   # READFIX ap1130: kept (was dropped); unknown stays None, never 0
    if pv is not None and pv < 0:
        raise ValueError("profile_visits cannot be negative")
    basis = str(raw.get("geo_basis") or "unknown")
    if basis not in GEO_BASES:
        raise ValueError("geo_basis is one of " + ", ".join(GEO_BASES))
    return {"captured_at": captured, "us_pct": usr, "reach": reach, "views": _num(raw.get("views")), "profile_visits": pv,
            "read_age_hours": age, "geo_basis": basis, "geo": raw.get("geo") if isinstance(raw.get("geo"), dict) else None,
            "source": str(raw.get("source") or "recorded")[:300]}


def ingest(record: dict, *, actor: str, threshold: float = POSITIVE_USR_THRESHOLD) -> dict:
    """Idempotently add one measurement of one Reel (any stage). Returns {entry, created, changed, eligibility}."""
    if not isinstance(record, dict):
        raise ValueError("record is an object")
    profile_id, reel_url = str(record.get("profile_id") or "").strip(), RLN.canonical_url(record.get("reel_url"))
    if not profile_id or not reel_url:
        raise ValueError("profile_id and reel_url identify the Reel")
    reading = _clean_reading(record.get("reading") or {})
    correction_of = record.get("correction_of")
    with L._locked():
        data = L._read()
        ev = _store(data)
        key = _key(profile_id, reel_url)
        entry = ev["reels"].get(key)
        created = entry is None
        ctx = _context(profile_id, reel_url, record, data)
        if created:
            entry = {"id": "USRE-" + _digest(key)[:16], "key": key, "profile_id": profile_id, "reel_url": reel_url,
                     "created_at": _now(), "readings": [], "flags": {}, "review": {}, "history": []}
            ev["reels"][key] = entry
        before = copy.deepcopy({k: entry.get(k) for k in ("context", "elements", "tracking", "published_at", "current_reading_id")})
        _merge_context(entry, ctx)
        # Identity = the measurement itself (not where it was copied from), so one reading carried through several
        # read versions is stored once.
        ident = {k: reading[k] for k in ("captured_at", "us_pct", "reach", "views", "read_age_hours", "geo_basis")}
        if reading.get("profile_visits") is not None:   # READFIX ap1130: only then part of the identity (old ids unchanged)
            ident["profile_visits"] = reading["profile_visits"]
        rid = "USRR-" + _digest({"key": key, **ident})[:20]
        exists = next((r for r in entry["readings"] if r["id"] == rid), None)
        changed = False
        if exists is None:
            reading.update(id=rid, recorded_at=_now(), recorded_by=str(actor)[:80], status="current")
            same_time = [r for r in entry["readings"] if r["status"] != "corrected" and r["captured_at"] == reading["captured_at"]]
            if same_time and not correction_of:
                correction_of = same_time[-1]["id"]          # same read, new numbers: the newer record corrects it
            if correction_of:
                old = next((r for r in entry["readings"] if r["id"] == correction_of), None)
                if old is None:
                    raise ValueError("correction_of: reading not found on this Reel")
                old["status"] = "corrected"
                old["corrected_by"] = rid
                reading["correction_of"] = correction_of
                entry["flags"]["corrected"] = True
            entry["readings"].append(reading)
            changed = True
        cur = _pick_current(entry)
        if cur != entry.get("current_reading_id"):
            entry["current_reading_id"] = cur
            changed = True
        for r in entry["readings"]:
            if r["status"] == "current" and r["id"] != cur:
                r["status"] = "superseded"
        after = {k: entry.get(k) for k in ("context", "elements", "tracking", "published_at", "current_reading_id")}
        changed = changed or after != before
        el = eligibility(entry, threshold)
        if el["positive"]:
            entry["flags"]["was_positive"] = True
            entry["flags"].pop("no_longer_eligible", None)
        elif entry["flags"].get("was_positive"):
            entry["flags"]["no_longer_eligible"] = True
        if changed:
            entry["updated_at"] = _now()
            entry["history"].append({"at": entry["updated_at"], "by": str(actor)[:80],
                                     "event": "created" if created else "reading_added" if exists is None else "context_updated",
                                     "reading_id": rid, "positive": el["positive"]})
            entry["history"] = entry["history"][-100:]
            L._write(data)
        return {"entry": view(entry, threshold), "created": created, "changed": changed, "eligibility": el}


def _pick_current(entry: dict):
    live = [r for r in entry["readings"] if r["status"] != "corrected"]
    if not live:
        return None
    return max(live, key=lambda r: (str(r["captured_at"]), str(r["recorded_at"])))["id"]


def _context(profile_id, reel_url, record, data) -> dict:
    """What the stores already say about this Reel; caller values only fill what is not known."""
    lin = RLN.get(profile_id, reel_url) or {}
    camp = _campaign(record.get("test_id") or lin.get("test_id"))
    stage_raw = record.get("stage") or (camp or {}).get("ofm_stage")
    tv = str(record.get("test_version") or lin.get("test_version") or (camp or {}).get("test_version") or "1")
    ec_id = record.get("ec_id") or lin.get("execution_concept_id")
    pkg = record.get("package") or _binding_package((camp or {}).get("id")) or {}
    card = _card(ec_id)
    elements = six_elements(record.get("elements"), package_id=pkg.get("id"), version=pkg.get("version"), ec_id=ec_id,
                            card=card, libs=data.get("libraries"))
    tracking_valid = bool(lin.get("score_eligible")) and lin.get("status") == "complete"
    return {"context": {"test_id": record.get("test_id") or lin.get("test_id"), "test_version": tv, "evidence_version": f"V{tv}",
                        "stage": STAGE_OF.get(str(stage_raw or ""), str(stage_raw) if stage_raw else UNKNOWN),
                        # Tests store cluster/format as records ({id,label}); keep the id, as lineage does.
                        "cluster": RLN._value_id(record.get("cluster") or lin.get("strategy_cluster_id") or (camp or {}).get("strategy_cluster")) or UNKNOWN,
                        "format": RLN._value_id(record.get("format") or lin.get("format_id") or (camp or {}).get("format")) or UNKNOWN,
                        "account": record.get("account") or _handle(profile_id) or profile_id,
                        "ec_id": ec_id or UNKNOWN, "rv_id": record.get("rv_id") or lin.get("reel_variant_id") or UNKNOWN,
                        "source_reel": ((card or {}).get("usr_recipe") or {}).get("source", {}).get("url") or record.get("source_reel") or UNKNOWN,
                        "package": {"id": pkg.get("id"), "version": pkg.get("version")} if pkg.get("id") else None,
                        "post_ref": record.get("post_ref") or lin.get("id") or None},
            "elements": elements,
            "tracking": {"valid": tracking_valid, "lineage_id": lin.get("id"), "missing": lin.get("missing") if lin else ["no lineage record"]},
            "published_at": record.get("published_at") or lin.get("published_at")}


def _merge_context(entry: dict, ctx: dict) -> None:
    old = entry.get("elements") or {}
    new = ctx["elements"]
    # A Reel's six elements never silently change once known; a different known value is a provenance conflict.
    for e in ELEMENTS:
        a, b = old.get(e) or {}, new.get(e) or {}
        if a.get("provisional") and b.get("known") and not b.get("provisional"):
            continue          # owner 2026-10-20: the dot's chosen look replaces the analyzer's provisional read
        if a.get("known") and b.get("known") and a.get("value") != b.get("value"):
            raise L.Conflict(f"{LABELS[e]} for this Reel was recorded as '{a['value']}'; a different value needs a reviewed correction")
        if a.get("known") and not b.get("known"):
            new[e] = a
    prev = entry.get("context") or {}
    entry["context"] = {k: (v if v not in (None, UNKNOWN) else (prev.get(k, v) if not isinstance(prev.get(k), dict) or k == "package" else v))
                        for k, v in ctx["context"].items()}
    _rv_consistency(entry, new)
    entry["elements"] = new
    entry["tracking"] = ctx["tracking"] if ctx["tracking"]["valid"] or not (entry.get("tracking") or {}).get("valid") else entry["tracking"]
    entry["published_at"] = ctx["published_at"] or entry.get("published_at")


def _rv_consistency(entry: dict, elements: dict) -> None:
    """Outfit and Background are the EC's: every RV of one EC (same package version) must carry the same ones."""
    ec, pkg = (entry.get("context") or {}).get("ec_id"), (entry.get("context") or {}).get("package")
    if not ec or ec == UNKNOWN:
        return
    for other in _all_entries():
        if other.get("key") == entry.get("key") or (other.get("context") or {}).get("ec_id") != ec or (other.get("context") or {}).get("package") != pkg:
            continue
        for fam in ("outfit", "background"):
            a, b = (other.get("elements") or {}).get(fam) or {}, elements.get(fam) or {}
            if a.get("known") and b.get("known") and a.get("value") != b.get("value"):
                raise L.Conflict(f"{LABELS[fam]} differs between RVs of {ec}; an EC's outfit and background are shared by all its RVs")


def _handle(profile_id):
    try:
        profiles = json.loads((L.ROOT / "state" / "accounts.json").read_text(encoding="utf-8")).get("profiles") or []
    except Exception:
        return None
    p = next((x for x in profiles if x.get("id") == profile_id), None) or {}
    h = p.get("ig_handle") or p.get("handle")
    return ("@" + h.lstrip("@")) if h else None


def _all_entries():
    try:
        return list(_store(L._read())["reels"].values())
    except Exception:
        return []


def _campaign(test_id):
    if not test_id:
        return None
    try:
        try:
            from . import state as S
        except ImportError:
            import state as S
        return S.get_campaign(test_id)
    except Exception:
        return None


def _binding_package(test_id):
    if not test_id:
        return None
    try:
        try:
            from . import usr_workflow as U
        except ImportError:
            import usr_workflow as U
        b = next((b for b in U.read().get("bindings") or [] if b.get("test_id") == test_id), None)
        return (b or {}).get("package")
    except Exception:
        return None


def _card(ec_id):
    if not ec_id or ec_id == UNKNOWN:
        return None
    try:
        cards = json.loads((L.ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8")).get("cards") or []
    except Exception:
        return None
    return next((c for c in cards if c.get("id") == ec_id), None)


# ---------------------------------------------------------------------------------------------------- review
def review(profile_id: str, reel_url: str, *, actor: str, basis_verified: bool | None = None, removed: bool | None = None,
           note: str = "", owner: bool = False) -> dict:
    """Human review: confirm the geography basis was reached-audience (owner only), or flag a removed post."""
    if basis_verified is not None and not owner:
        raise PermissionError("only the owner can confirm a reading's geography basis")
    with L._locked():
        data = L._read()
        entry = _store(data)["reels"].get(_key(profile_id, reel_url))
        if entry is None:
            raise ValueError("this Reel has no USR evidence yet")
        if basis_verified is not None:
            entry["review"].update(basis_verified=bool(basis_verified), basis_verified_by=str(actor)[:80], at=_now())
        if removed is not None:
            entry["flags"]["removed"] = bool(removed)
        if note:
            entry["review"]["note"] = str(note)[:1000]
        el = eligibility(entry)
        if el["positive"]:
            entry["flags"]["was_positive"] = True
            entry["flags"].pop("no_longer_eligible", None)
        elif entry["flags"].get("was_positive"):
            entry["flags"]["no_longer_eligible"] = True
        entry["history"].append({"at": _now(), "by": str(actor)[:80], "event": "reviewed", "positive": el["positive"]})
        L._write(data)
        return view(entry)


# ---------------------------------------------------------------------------------------------------- views
def view(entry: dict, threshold: float = POSITIVE_USR_THRESHOLD) -> dict:
    out = copy.deepcopy(entry)
    out["eligibility"] = eligibility(entry, threshold)
    out["current_reading"] = current(entry)
    out["elements_display"] = [{"element": e, "label": LABELS[e], "adjustable": e in ADJUSTABLE, "highlight": e in ADJUSTABLE,
                                **(entry.get("elements") or {}).get(e, _unknown())} for e in ELEMENTS]
    out["attribution_note"] = ATTRIBUTION_NOTE
    return out


def history(*, cluster=None, format=None, stage=None, test_id=None, profile_id=None, positive=None, limit=200, offset=0) -> dict:
    """Complete result history (failures included), newest first."""
    rows = [view(e) for e in _store(L._read())["reels"].values()]
    f = lambda r, k, v: v is None or (r.get("context") or {}).get(k) == v
    rows = [r for r in rows if f(r, "cluster", cluster) and f(r, "format", format) and f(r, "stage", stage) and f(r, "test_id", test_id)
            and (profile_id is None or r["profile_id"] == profile_id) and (positive is None or r["eligibility"]["positive"] == positive)]
    rows.sort(key=lambda r: str((r.get("current_reading") or {}).get("captured_at") or ""), reverse=True)
    return {"total": len(rows), "rows": rows[offset:offset + limit], "threshold": POSITIVE_USR_THRESHOLD}


def _wilson_lower(p: float, n: float, z: float = 1.96) -> float | None:
    """95% lower bound of the US share given n reached accounts: small reach -> low bound, so tiny samples don't win."""
    if not n or n <= 0:
        return None
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / denom)


def positive_library(*, cluster=None, format=None, include_other_clusters=False, threshold: float = POSITIVE_USR_THRESHOLD) -> dict:
    """Positive Cluster x USR-thesis combinations, grouped by the adjustable controls + cluster + format.
    Ranked by repeated success (distinct Tests), then the reach-aware 95% lower bound, then recency; never by the raw
    highest percentage alone. Each combination shows all six elements of its Reels."""
    entries = [view(e, threshold) for e in _store(L._read())["reels"].values()]
    pos = [e for e in entries if e["eligibility"]["positive"]]
    groups = {}
    for e in pos:
        c = e["context"]
        el = e["elements"]
        combo = (c.get("cluster"), c.get("format"), (el.get("outfit") or {}).get("value"), (el.get("background") or {}).get("value"),
                 (el.get("presentation") or {}).get("value"))
        groups.setdefault(combo, []).append(e)
    out = []
    for (cl, fmt, outfit, bg, pres), rows in groups.items():
        same = cluster is None or cl == cluster
        if not same and not include_other_clusters:
            continue
        if format is not None and fmt != format:
            continue
        reach = sum(r["eligibility"]["reach"] for r in rows)
        us_reached = sum(r["eligibility"]["reach"] * r["eligibility"]["usr"] / 100 for r in rows)
        weighted = us_reached / reach * 100 if reach else None
        tests = sorted({r["context"].get("test_id") for r in rows if r["context"].get("test_id")})
        accounts = sorted({r["profile_id"] for r in rows})
        latest = max(str((r.get("current_reading") or {}).get("captured_at") or "") for r in rows)
        lower = _wilson_lower((weighted or 0) / 100, reach)
        strength = ("one Reel only: a lead, not proven" if len(rows) == 1 else
                    f"{len(rows)} Reels in one Test: repeated inside a Test, not across Tests" if len(tests) <= 1 else
                    f"repeated across {len(tests)} Tests and {len(accounts)} account(s)")
        out.append({"cluster": cl, "format": fmt, "controls": {"outfit": outfit, "background": bg, "presentation": pres},
                    "reels": len(rows), "tests": tests, "accounts": accounts, "stages": sorted({r["context"].get("stage") for r in rows}),
                    "total_reach": reach, "reach_weighted_usr": round(weighted, 2) if weighted is not None else None,
                    "usr_lower_bound_95": round(lower * 100, 2) if lower is not None else None,
                    "best_usr": max(r["eligibility"]["usr"] for r in rows), "latest_reading_at": latest, "strength": strength,
                    "experimental": not same, "notes": [ATTRIBUTION_NOTE] + ([CROSS_CLUSTER_NOTE] if not same else []),
                    "packages": sorted({f"{r['context']['package']['id']} V{r['context']['package']['version']}" for r in rows if r["context"].get("package")}),
                    "evidence": [{"reel_url": r["reel_url"], "account": r["context"].get("account"), "test_id": r["context"].get("test_id"),
                                  "evidence_version": r["context"].get("evidence_version"), "stage": r["context"].get("stage"),
                                  "ec_id": r["context"].get("ec_id"), "rv_id": r["context"].get("rv_id"), "usr": r["eligibility"]["usr"],
                                  "reach": r["eligibility"]["reach"], "read_age_hours": (r.get("current_reading") or {}).get("read_age_hours"),
                                  "captured_at": (r.get("current_reading") or {}).get("captured_at"), "elements": r["elements_display"]} for r in rows]})
    out.sort(key=lambda g: g["latest_reading_at"], reverse=True)                      # recency breaks ties (stable sort)
    out.sort(key=lambda g: (g["experimental"], -len(g["tests"]), -(g["usr_lower_bound_95"] or 0)))
    return {"threshold": threshold, "rule": f"USR strictly above {threshold:g}% with verified reached-audience geography, publication time, "
            "read age, valid tracking and known Outfit + Background. Library eligibility never approves, launches, spends or publishes.",
            "combinations": out, "positive_reels": len(pos), "all_reels": len(entries)}


# ---------------------------------------------------------------------------------------------------- versions
def fork_version(package_id: str, *, reason: str, changed_families, actor: str, expected_revision=None) -> dict:
    """A changed thesis is a NEW version: predecessor, reason, changed families (adjustable only) and held constants.
    Language / Music / CTA can never be a changed family here: they stay locked to the source Reel."""
    try:
        from . import usr_workflow as U
    except ImportError:
        import usr_workflow as U
    changed = sorted(set(changed_families or []))
    if not changed:
        raise ValueError("name the changed families (outfit, background and/or presentation)")
    bad = [f for f in changed if f not in ADJUSTABLE]
    if bad:
        raise ValueError(", ".join(bad) + ": only Outfit, Background and Presentation are adjustable; Language, Music/Audio and CTA stay locked to the source Reel")
    if not str(reason or "").strip():
        raise ValueError("give the reason for the new version")
    versions = sorted((p for p in U.read().get("packages") or [] if p["id"] == package_id), key=lambda p: p["version"])
    if not versions:
        raise ValueError("USR thesis not found")
    prev = versions[-1]
    row = U.save_package(copy.deepcopy(prev["spec"]), package_id=package_id,
                         expected_revision=prev["revision"] if expected_revision is None else expected_revision, new_version=True)
    meta = {"predecessor": {"id": package_id, "version": prev["version"]}, "reason": str(reason).strip()[:1000],
            "changed_families": changed, "held_constants": [f for f in ADJUSTABLE if f not in changed] + list(LOCKED),
            "by": str(actor)[:80], "at": _now()}
    with L._locked():
        data = L._read()
        lib = L._library(data, package_id, create=True)
        lib.setdefault("version_meta", {})[str(row["version"])] = meta
        lib["revision"] = int(lib["revision"]) + 1
        lib.setdefault("history", []).append({"revision": lib["revision"], "at": meta["at"], "actor": meta["by"], "event": "version_forked",
                                              "version": row["version"], "predecessor": prev["version"], "changed_families": changed})
        L._write(data)
    return {"package": row, "version_meta": meta}


# ---------------------------------------------------------------------------------------------------- backfill
def backfill(*, actor: str = "backfill", dry_run: bool = False) -> dict:
    """From verified existing records only: each Test's qualification read (current + history) row is one reading of
    that Reel. Hand readings keep geo_basis owner_hand_reading (unverified) until the owner confirms the basis."""
    try:
        from . import state as S
    except ImportError:
        import state as S
    camps = json.loads((L.ROOT / "state" / "campaigns.json").read_text(encoding="utf-8")).get("campaigns") or []
    report = {"tests": 0, "rows": 0, "ingested": 0, "unchanged": 0, "skipped": [], "positive": 0, "by_reason": {}}
    for camp in camps:
        if camp.get("evidence_domain", "reel") != "reel":
            continue
        reads = list(camp.get("qualification_read_history") or []) + ([camp["qualification_read"]] if camp.get("qualification_read") else [])
        if not reads:
            continue
        report["tests"] += 1
        for read in reads:
            src = str(read.get("source") or "")
            hand = "by hand" in src.lower()
            for row in read.get("rows") or []:
                report["rows"] += 1
                url = row.get("reel_url")
                if not url:
                    report["skipped"].append({"test_id": camp["id"], "n": row.get("n"), "why": "no reel_url"})
                    continue
                captured = row.get("locked_at") or row.get("zernio_updated_at") or read.get("recorded_at")
                if not captured:
                    report["skipped"].append({"test_id": camp["id"], "reel_url": url, "why": "no read time"})
                    continue
                rec = {"profile_id": camp.get("profile_id"), "reel_url": url, "test_id": camp["id"], "stage": camp.get("ofm_stage"),
                       "test_version": camp.get("test_version") or 1, "published_at": row.get("published_at"), "post_ref": row.get("post_id"),
                       "reading": {"captured_at": str(captured), "us_pct": row.get("us_pct"), "reach": row.get("reach"), "views": row.get("views"),
                                   "profile_visits": row.get("profile_visits"),   # READFIX ap1130
                                   "read_age_hours": row.get("read_age_hours"), "geo": row.get("geo"),
                                   "geo_basis": "owner_hand_reading" if (hand and row.get("us_pct") is not None) else "unknown",
                                   "source": f"{camp['id']} qualification read v{read.get('version')}: {src[:200]}"}}
                if not rec["profile_id"]:
                    report["skipped"].append({"test_id": camp["id"], "reel_url": url, "why": "Test has no account"})
                    continue
                if dry_run:
                    continue
                try:
                    res = ingest(rec, actor=actor)
                except (ValueError, L.Conflict) as exc:
                    report["skipped"].append({"test_id": camp["id"], "reel_url": url, "why": str(exc)})
                    continue
                report["ingested" if res["changed"] else "unchanged"] += 1
    for e in _store(L._read())["reels"].values():
        el = eligibility(e)
        report["positive"] += el["positive"]
        for reason in el["reasons"]:
            report["by_reason"][reason] = report["by_reason"].get(reason, 0) + 1
    report["reels"] = len(_store(L._read())["reels"])
    return report
