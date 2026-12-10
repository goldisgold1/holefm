"""positioning_card (poscards-1122, Task 4): the pure v2 card check. The server refuses what breaks a codebook rule.

The Market bot writes persona and face / body, each value from state/positioning_codebook.json and proven by cites:
  reel:<code>#<n>  a stored frame of one of her pack Reels   (surface reel)
  grid:<code> / pin:<code>  frame 0 of that post of hers   (surface grid / pin)
  bio  a quote of her bio (the note must quote text found in her bio)   (surface bio)
A cite whose frame is not stored (link expired before the frame was kept) is refused and named: never a save with a dead proof.
The cluster block is NEVER the bot's: card_save fills it with cluster_block() from the Analyst pipeline's Reel labels
(market_trends.cluster_truth), 3+ of her Reels per cluster, at most 3 clusters, only ids of the live cluster bank.
`unclear` / `cant_tell` always save with zero cites; such a card is kept but not counted on the map (checks.why_not says why)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
if str(CORE) not in sys.path:
    sys.path.append(str(CORE))

import positioning_codebook as PC  # noqa: E402
import proof_frames as PF  # noqa: E402

CARD_V = 2
FORBIDDEN = ("age_look", "ethnicity", "race", "nationality", "clusters")
NOTE_MAX = 200
MAX_CITES = 12
MAX_PATTERNS = 3
# face / body block key -> (codebook dims, rule for the minimum frames)
BODY = {"face": (("face",), "face_min_frames"), "build": (("build",), "build_min_frames"),
        "chest": (("chest",), "chest_min_frames"), "hair": (("hair_colour", "hair_length"), "hair_min_frames")}
HAIR_KEYS = {"hair_colour": "colour", "hair_length": "length"}


def _txt(v, n: int = NOTE_MAX) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def _norm_text(v) -> str:
    return " ".join(re.sub(r"[^a-z0-9&@#]+", " ", str(v or "").lower()).split())


def _no_banned(where: str, text) -> None:
    hits = PC.banned(str(text or ""))
    if hits:
        raise PC.Refused(f"{where}: banned word(s) {', '.join(hits)} (ethnicity, nationality and age are never read or written)")


def _pack_codes(pack: dict) -> set:
    rows = (pack.get("recent") or []) + (pack.get("outliers") or []) + (pack.get("grid") or [])
    return {str(r.get("code")) for r in rows if isinstance(r, dict) and r.get("code")}


def _bio_quote(note: str) -> str:
    """The quoted part of a bio note: text in quotes, else what follows the first ':', else the whole note."""
    m = re.search(r"[\"“]([^\"”]{3,})[\"”]", note)
    if m:
        return m.group(1)
    return note.split(":", 1)[1] if ":" in note else note


def _cites(where: str, raw, pack: dict, resolves, frames_only: bool = False) -> list[dict]:
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise PC.Refused(f"{where}: cites must be a list of {{id, note}}")
    codes, bio = _pack_codes(pack), _norm_text((pack.get("creator") or {}).get("bio"))
    out, seen = [], set()
    for c in raw[:MAX_CITES]:
        if not isinstance(c, dict):
            raise PC.Refused(f"{where}: each cite is {{id, note}}")
        cid, note = str(c.get("id") or "").strip(), _txt(c.get("note"))
        try:
            e = PF.parse(cid)
        except ValueError as ex:
            raise PC.Refused(f"{where}: {ex}") from None
        if e["surface"] == "bio":
            if frames_only:
                raise PC.Refused(f"{where}: bio is text, not a frame; face / body cites are frames of her Reels")
            q = _norm_text(_bio_quote(note))
            if len(q) < 3 or q not in bio:
                raise PC.Refused(f"{where}: bio cite must quote text found in her bio (note {note[:60]!r} is not in it)")
        else:
            if e["code"] not in codes:
                raise PC.Refused(f"{where}: {cid} is not one of the Reels in her pack")
            if not resolves(cid):
                raise PC.Refused(f"{where}: {cid} has no stored frame (the proof is gone or was never kept): cite another frame")
        _no_banned(f"{where} note", note)
        if cid in seen:
            continue
        seen.add(cid)
        out.append({"id": cid, "surface": e["surface"], "note": note})
    return out


def _persona(p, pack: dict, book: dict, resolves) -> dict:
    if not isinstance(p, dict):
        raise PC.Refused("persona: {value, cites} is required (value from the codebook, or unclear)")
    if not str(p.get("value") or "").strip():
        raise PC.Refused("persona: value missing (a codebook persona, or unclear)")
    _no_banned("persona value", p.get("value"))
    val = PC.check_value(book, "persona", p.get("value"))
    cites = _cites("persona", p.get("cites"), pack, resolves)
    cands = []
    for c in (p.get("candidates") or [])[:3]:
        _no_banned("persona candidate", c)
        cands.append(PC.check_value(book, "persona", c))
    prop = p.get("proposed")
    if prop not in (None, {}, ""):
        if val != PC.ALWAYS["persona"]:
            raise PC.Refused("persona.proposed is allowed only with value unclear (a new value is proposed, never used)")
        if not isinstance(prop, dict) or len(_txt(prop.get("label"), 80)) < 3 or len(_txt(prop.get("definition"), 400)) < 10:
            raise PC.Refused("persona.proposed: {label, definition, must_see: [], never: []}")
        prop = {"label": _txt(prop.get("label"), 80), "definition": _txt(prop.get("definition"), 400),
                "must_see": [_txt(x) for x in (prop.get("must_see") or [])[:5]],
                "never": [_txt(x) for x in (prop.get("never") or [])[:5]]}
        for t in [prop["label"], prop["definition"]] + prop["must_see"] + prop["never"]:
            _no_banned("persona.proposed", t)
    else:
        prop = None
    if val != PC.ALWAYS["persona"]:
        need, surf = PC.rule(book, "persona_min_cites"), PC.rule(book, "persona_min_surfaces")
        if len(cites) < need:
            raise PC.Refused(f"persona {val}: {need}+ cites needed ({len(cites)} given); else unclear")
        got = {c["surface"] for c in cites}
        if len(got) < surf:
            raise PC.Refused(f"persona {val}: cites from {surf}+ surfaces needed (reel, grid, pin, bio; got {', '.join(sorted(got))}); else unclear")
    return {"value": val, "cites": cites, "candidates": cands, "proposed": prop}


def _face_body(fb, pack: dict, book: dict, resolves) -> dict:
    if not isinstance(fb, dict):
        raise PC.Refused("face_body: {face, build, chest, hair} is required (cant_tell is always allowed)")
    bad = set(fb) - set(BODY)
    if bad:
        raise PC.Refused("face_body: unknown fields " + ", ".join(sorted(bad)) + " (face, build, chest, hair)")
    out = {}
    for key, (dims, rname) in BODY.items():
        blk = fb.get(key)
        if not isinstance(blk, dict):
            raise PC.Refused(f"face_body.{key}: missing ({{value, cites}}; cant_tell is always allowed)")
        vals = {}
        for dim in dims:
            raw = blk.get(HAIR_KEYS[dim]) if key == "hair" else blk.get("value")
            if not str(raw or "").strip():
                raise PC.Refused(f"face_body.{key}: {HAIR_KEYS.get(dim, 'value')} missing (a codebook value, or cant_tell)")
            _no_banned(f"face_body.{key} value", raw)
            vals[dim] = PC.check_value(book, dim, raw)
        cites = _cites(f"face_body.{key}", blk.get("cites"), pack, resolves, frames_only=True)
        told = [v for d, v in vals.items() if v != PC.ALWAYS[d]]
        need = PC.rule(book, rname)
        if told and len(cites) < need:
            raise PC.Refused(f"face_body.{key} {'/'.join(told)}: {need}+ frames needed ({len(cites)} given); else cant_tell")
        if key == "hair":
            out[key] = {"colour": vals["hair_colour"], "length": vals["hair_length"], "cites": cites}
        else:
            out[key] = {"value": vals[dims[0]], "cites": cites}
    return out


def _patterns(raw, pack: dict) -> list[dict]:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise PC.Refused("outside_patterns: a list of {name, reels}")
    if len(raw) > MAX_PATTERNS:
        raise PC.Refused(f"outside_patterns: at most {MAX_PATTERNS}")
    codes, out = _pack_codes(pack), []
    for p in raw:
        if not isinstance(p, dict):
            raise PC.Refused("outside_patterns: each is {name, reels}")
        name = _txt(p.get("name"), 80)
        if len(name) < 3:
            raise PC.Refused("outside_patterns: each needs a name")
        if PC.is_format(name):
            raise PC.Refused(f"outside_patterns {name!r}: a format is never a cluster (name the situation x action, not the format)")
        rs = []
        for c in p.get("reels") or []:
            c = str(c or "").strip()
            if c not in codes:
                raise PC.Refused(f"outside_patterns {name!r}: {c} is not one of the Reels in her pack")
            if c not in rs:
                rs.append(c)
        if len(rs) < 2:
            raise PC.Refused(f"outside_patterns {name!r}: 2+ Reel codes of her pack")
        out.append({"name": name, "reels": rs[:12]})
    return out


def counted(rec: dict) -> tuple[bool, list[str]]:
    """Does this card count on the map? -> (counted, why_not). unclear / cant_tell / no cluster keep the card, uncounted."""
    why = []
    if ((rec.get("persona") or {}).get("value") or PC.ALWAYS["persona"]) == PC.ALWAYS["persona"]:
        why.append("persona unclear")
    if (((rec.get("face_body") or {}).get("face") or {}).get("value") or PC.ALWAYS["face"]) == PC.ALWAYS["face"]:
        why.append("face can't tell")
    if not rec.get("clusters"):
        why.append("under 3 Reels in any cluster")
    return (not why, why)


def check_v2(card: dict, pack: dict, book: dict, resolves, clusters: list[dict]) -> dict:
    """Pure. card = what the bot sent; clusters = the server's cluster_block() (the bot's own clusters key is refused).
    resolves(evidence_id) -> bool: the cited frame is stored. Raises PC.Refused with the plain reason."""
    if not isinstance(card, dict):
        raise PC.Refused("card must be an object")
    bad = [k for k in FORBIDDEN if k in card]
    if bad:
        why = "the cluster block is filled by the server from the Analyst's Reel labels" if bad == ["clusters"] else \
            "ethnicity, nationality and age are never read or written"
        raise PC.Refused(f"field(s) {', '.join(bad)} refused: {why}")
    rec = {"v": CARD_V,
           "persona": _persona(card.get("persona"), pack, book, resolves),
           "face_body": _face_body(card.get("face_body"), pack, book, resolves),
           "outside_patterns": _patterns(card.get("outside_patterns"), pack),
           "clusters": [dict(c) for c in (clusters or [])]}
    ok, why = counted(rec)
    p = rec["persona"]
    rec["checks"] = {"persona": "pending" if p["proposed"] else ("unclear" if p["value"] == PC.ALWAYS["persona"] else "ok"),
                     "face_body": "cant_tell" if rec["face_body"]["face"]["value"] == PC.ALWAYS["face"] else "ok",
                     "clusters": "ok" if rec["clusters"] else "none", "counted": ok, "why_not": why}
    return rec


CARD_V3 = 3
OUTFIT_MIN_FRAMES = 3   # upbank-1125 Task 4.2: an outfit read needs 3+ Reel frames (plan)
PROFILE_ITEMS_MAX = 6


def _prof(pack: dict) -> dict:
    return pack.get("profile") or {}


def _reel_side(rs, pack: dict, resolves, face_body: dict, clusters: list) -> dict:
    if not isinstance(rs, dict) or not isinstance(rs.get("outfit"), dict):
        raise PC.Refused("reel_side: {outfit: {value, cites}} is required (card v3: the Reel half)")
    o = rs["outfit"]
    val = _txt(o.get("value"), 160)
    if len(val) < 3:
        raise PC.Refused("reel_side.outfit: value missing (what she wears, in plain words)")
    _no_banned("reel_side.outfit", val)
    cites = _cites("reel_side.outfit", o.get("cites"), pack, resolves, frames_only=True)
    if len(cites) < OUTFIT_MIN_FRAMES:
        raise PC.Refused(f"reel_side.outfit: {OUTFIT_MIN_FRAMES}+ Reel frames needed ({len(cites)} given)")
    hair = face_body.get("hair") or {}
    return {"outfit": {"value": val, "cites": cites}, "hair": {"colour": hair.get("colour"), "length": hair.get("length")},
            "clusters": [c.get("id") for c in clusters or [] if c.get("id")]}


def _profile_side(ps, pack: dict) -> dict:
    """Every profile item must point at something in her pack's profile block (core/market_pack.profile_block)."""
    if not isinstance(ps, dict):
        raise PC.Refused("profile_side: {bio_cta, link, pins, highlights, grid, stories} is required (card v3: the profile half)")
    prof = _prof(pack)
    bio = _norm_text(prof.get("bio") or (pack.get("creator") or {}).get("bio"))
    out: dict = {}
    bc = ps.get("bio_cta")
    if bc not in (None, {}):
        q = _txt((bc or {}).get("quote"), 200)
        if len(_norm_text(q)) < 3 or _norm_text(q) not in bio:
            raise PC.Refused(f"profile_side.bio_cta: the quote must be text found in her bio ({q[:60]!r} is not in it)")
        _no_banned("profile_side.bio_cta", q)
        out["bio_cta"] = {"quote": q, "cites": ["bio"]}
    lk = ps.get("link")
    if lk not in (None, {}):
        host = _txt((lk or {}).get("host"), 120).lower().removeprefix("www.")
        if host and prof.get("link_host") is not None and host != str(prof.get("link_host") or ""):
            raise PC.Refused(f"profile_side.link: host {host!r} is not her link's host ({prof.get('link_host') or 'no link'})")
        out["link"] = {"type": _txt((lk or {}).get("type"), 60), "host": host}
    pinned = set(prof.get("pinned") or [])
    pins = []
    for p in (ps.get("pins") or [])[:PROFILE_ITEMS_MAX]:
        code = str((p or {}).get("code") or "")
        if code not in pinned:
            raise PC.Refused(f"profile_side.pins: {code or '?'} is not one of her pinned posts")
        _no_banned("profile_side.pins", (p or {}).get("shows"))
        pins.append({"code": code, "shows": _txt((p or {}).get("shows"))})
    out["pins"] = pins
    titles = {_norm_text(h.get("title")) for h in prof.get("highlights") or []}
    hls = []
    for h in (ps.get("highlights") or [])[:PROFILE_ITEMS_MAX]:
        t = _txt((h or {}).get("title"), 60)
        if _norm_text(t) not in titles or not _norm_text(t):
            raise PC.Refused(f"profile_side.highlights: {t!r} is not one of her highlight titles")
        _no_banned("profile_side.highlights", (h or {}).get("shows"))
        hls.append({"title": t, "shows": _txt((h or {}).get("shows"))})
    out["highlights"] = hls
    g = ps.get("grid")
    if g not in (None, {}):
        codes = {str(x.get("code")) for x in prof.get("grid") or []}
        gc = []
        for c in ((g or {}).get("cites") or [])[:MAX_CITES]:
            c = str(c or "")
            if not c.startswith("grid:") or c.split(":", 1)[1] not in codes:
                raise PC.Refused(f"profile_side.grid: {c or '?'} is not a post on her grid")
            if c not in gc:
                gc.append(c)
        _no_banned("profile_side.grid", (g or {}).get("shows"))
        out["grid"] = {"shows": _txt((g or {}).get("shows")), "cites": gc}
    st = ps.get("stories") or {}
    if st.get("seen"):
        raise PC.Refused("profile_side.stories: Stories are never viewed (our burner would show in her viewer list): seen stays false")
    out["stories"] = {"seen": False, "ring": bool(prof.get("has_story"))}
    return out


def clarity(rec: dict) -> dict:
    """The observable 'how clearly she reads' number the recommender uses (core/model_after): cites per half + surfaces."""
    pc = (rec.get("persona") or {}).get("cites") or []
    rs, ps = rec.get("reel_side") or {}, rec.get("profile_side") or {}
    reel = len((rs.get("outfit") or {}).get("cites") or []) + sum(1 for c in pc if c.get("surface") == "reel")
    prof = (sum(1 for c in pc if c.get("surface") in ("bio", "grid", "pin")) + (1 if ps.get("bio_cta") else 0)
            + len(ps.get("pins") or []) + len(ps.get("highlights") or []) + len((ps.get("grid") or {}).get("cites") or []))
    surf = {c.get("surface") for c in pc} | ({"reel"} if (rs.get("outfit") or {}).get("cites") else set())
    surf |= ({"bio"} if ps.get("bio_cta") else set()) | ({"pin"} if ps.get("pins") else set())
    surf |= ({"highlight"} if ps.get("highlights") else set()) | ({"grid"} if (ps.get("grid") or {}).get("cites") else set())
    return {"reel": reel, "profile": prof, "surfaces": len(surf - {None})}


def check_v3(card: dict, pack: dict, book: dict, resolves, clusters: list[dict]) -> dict:
    """Pure (upbank-1125 Task 4.2): v2 + the two halves. Raises PC.Refused with the plain reason."""
    if not isinstance(card, dict):
        raise PC.Refused("card must be an object")
    if "clarity" in card:
        raise PC.Refused("clarity is computed by hole.fm from your cites; do not send it")
    if "profile_side" not in card:
        raise PC.Refused("profile_side is required on a v3 card (bio CTA, link, pins, highlights, grid, stories)")
    rec = check_v2({k: v for k, v in card.items() if k not in ("reel_side", "profile_side")}, pack, book, resolves, clusters)
    rec["v"] = CARD_V3
    rec["reel_side"] = _reel_side(card.get("reel_side"), pack, resolves, rec["face_body"], rec["clusters"])
    rec["profile_side"] = _profile_side(card.get("profile_side"), pack)
    rec["clarity"] = clarity(rec)
    return rec


CC_RE = re.compile(r"^CC\d{1,3}$")


def _lane_rows(by: dict, key: str, lane: str, min_n: int, max_n: int) -> list[dict]:
    rows = [{"id": cid, "lane": lane, key: codes, "n": len(codes)} for cid, codes in by.items() if len(codes) >= min_n]
    rows.sort(key=lambda x: (-x["n"], x["id"]))
    return rows[:max(0, int(max_n))]


def cluster_block(her_reels: list[dict], labels: dict, truth, bank: set, min_reels: int, max_n: int, carousels=()) -> list[dict]:
    """Pure. Reel lane: her Reels grouped by the label truth (truth(code, lab) -> cluster id | None); only ids in the bank, never a
    CC id, only clusters with min_reels+ of her Reels; biggest first (ties by id), at most max_n. Failed / unread labels give None and
    count nowhere. Carousel lane (poscards-1122 T13): carousels = her source carousels [{code, cluster}] (the Analyst's score, else the
    automatic carousel label: core/carousel_labels.her_carousels); only CC ids in the bank, the same 3+ / at most max_n.
    -> reel rows {id, lane: reel, reels, n} then carousel rows {id, lane: carousel, posts, n}."""
    by: dict[str, list[str]] = {}
    for r in her_reels or []:
        code = str((r or {}).get("code") or "")
        if not code:
            continue
        try:
            cid = truth(code, (labels or {}).get(code))
        except Exception:  # noqa: BLE001 - a broken label is not a cluster member
            cid = None
        if not cid or cid not in bank or CC_RE.match(str(cid).upper()):   # cc-not-reel-1111: a CC id is never a Reel cluster
            continue
        lst = by.setdefault(str(cid), [])
        if code not in lst:
            lst.append(code)
    cars: dict[str, list[str]] = {}
    for c in carousels or ():
        code, cid = str((c or {}).get("code") or ""), str((c or {}).get("cluster") or "").upper()
        if not code or not CC_RE.match(cid) or cid not in bank:
            continue
        lst = cars.setdefault(cid, [])
        if code not in lst:
            lst.append(code)
    return _lane_rows(by, "reels", "reel", min_reels, max_n) + _lane_rows(cars, "posts", "carousel", min_reels, max_n)
