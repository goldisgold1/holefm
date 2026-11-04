"""ICP and Position cards (owner 2026-10-14: "put my ICP and Positioning V1 in the dashboard; I can modify the POS and ICP,
but read it and add the framework first").

The framework is the playbook's Niche + Positioning SOP, Step 16 (write and lock ICP-01 + POS-01) and Steps 26-33
(reopen the right parent layer; POS-02): ICP is written first, then the Position for that ICP, then the pair chain is
checked and the pair is locked together. After the lock:
  - ICP fields that only sharpen language, context details, triggers or objections may be refined in place (logged);
  - a different Adult market, Core desire or relationship role is ICP-02, and any Position change is POS-02:
    a new version drafted from the current card, edited, then frozen by the owner (core/business_state.py).
Cards live in state/parent_cards.json (deploys never touch state/)."""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "state" / "parent_cards.json"

# Step 16 fields, in the SOP's order. kind: text | list | clusters. core: changing it after the lock needs a new version.
ICP_FIELDS = [
    ("sentence", "ICP sentence", "text", True, "Adult men in [Adult market], using [Language / cultural code], within [Audience context]. They want "
     "[Core desire] and prefer her in the [Relationship role] role. Their Top content triggers are [1–3 cues]. They visit the "
     "profile for [Profile continuation] and may pay for [Paid continuation]. Evidence: [2–3 signals]. Unknowns: [gaps]."),
    ("adult_market", "Adult market", "text", True, "The adult market you target; say what is a target choice vs what the research shows."),
    ("language_code", "Language / cultural code", "text", False, "The language and cultural signals the audience responds to."),
    ("audience_context", "Audience context", "text", False, "The content they are watching when they meet her."),
    ("core_desire", "Core desire", "text", True, "In the buyer's words: “I want …”."),
    ("relationship_role", "Relationship role", "text", True, "Who she is to him."),
    ("triggers", "Top content triggers (1–3)", "list", False, "Observable cues that activate the Core desire."),
    ("profile_continuation", "Profile continuation", "text", False, "Why he visits the profile: more of what?"),
    ("paid_continuation", "Paid continuation", "text", False, "What he may pay for, continuing the same role."),
    ("alternatives", "Alternatives / low-intent audience", "text", False, "Who watches for something else (and is not the buyer)."),
    ("confidence", "Confidence", "text", False, "How strong the evidence is for the buyer motive."),
    ("unknowns", "Unknowns", "text", False, "Gaps owned tests must answer."),
    ("evidence", "Evidence / sources", "text", False, "Creators and Reel IDs the slice rests on."),
]
POS_FIELDS = [
    ("sentence", "Position sentence", "text", True, "Among [comparable creators], she is the [remembered meaning] for ICP-01, made believable by [3–5 Proof signals]."),
    ("meaning", "Remembered meaning (3–7 words)", "text", True, "The one association viewers should keep."),
    ("face", "Face", "text", True, "The locked identity the Position must fit."),
    ("persona", "Broad Persona", "text", True, "The recognizable archetype on the Face."),
    ("category", "Category", "text", True, "The category that gives every signal its context."),
    ("target_viewer", "Target viewer", "text", True, "The ICP this Position is for."),
    ("relationship_role", "Relationship role", "text", True, "Who she is to him (must match the ICP)."),
    ("core_difference", "Observable difference", "text", True, "What she visibly does that the alternatives don't."),
    ("viewer_value", "Why the ICP values it", "text", True, "The value the difference gives the viewer."),
    ("proof_signals", "Proof signals (3–5)", "list", True, "What makes the Position visible on screen. Mark proposed ones."),
    ("she_is_not", "“She is NOT” boundaries", "list", True, "What she never becomes; different situations allowed, different meanings not."),
    ("alternatives", "Main alternatives", "list", True, "The creators the viewer actually compares her with."),
    ("funnel_fit", "Funnel fit", "text", True, "Reel → profile → paid: the same girl, deeper."),
    ("content_depth", "Content depth", "text", True, "Clusters, ECs and episode capacity behind it."),
    ("control_format", "Initial Control Format", "text", True, "The one Format Stage A starts with."),
    ("market_evidence", "Market evidence", "text", True, "What the competitor research supports."),
    ("missing_proof", "Missing proof", "text", True, "What only owned tests can prove."),
    ("clusters", "Candidate Strategy Clusters", "clusters", True, "Context × Core Tension, not Format or Hook."),
]
# Brand Core (Step 17 + the BC-01 Lock instruction sheet): how she behaves so viewers reach the Position.
BC_FIELDS = [
    ("premise", "Character premise", "text", True, "She is a [Persona], remembered as [Position]. She makes [viewer] feel [value] by [observable behavior]."),
    ("traits", "Three traits → behaviors → contradiction", "list", True, "Exactly 3 traits that change what she says or does: trait → 3+ things viewers see/hear → 1 contradicting behavior."),
    ("voice", "Voice", "text", True, "How she talks: words, rhythm, language."),
    ("humor", "Humor + teasing style", "text", True, "What she finds funny and how she teases."),
    ("wardrobe", "Wardrobe direction", "text", True, "Core visual read, 4–6 outfit families, allowed sexy range, rejects."),
    ("world", "Recurring world / locations / routines", "text", True, "1 home base + 3–5 recurring locations + 3 routines/interests + props/supporting characters; allowed vs rejected settings."),
    ("expressions", "Expression rules", "list", True, "Neutral, warm smile, half-smile, playful, skeptical, candid laugh, prop reaction, optional wink — and when each is used."),
    ("relationship", "Relationship behavior + boundaries", "text", True, "Inherited from the Position: how she initiates, responds, handles awkwardness, disagrees, says no, deepens access; what she cannot promise."),
    ("continuity", "Reel → Profile → Platform → DM → PPV continuity", "list", True, "For each stage: why they want the next step and what gets deeper."),
    ("always_never", "Always / Never rules", "list", True, "Observable QA rules: identity, feminine base, voice, role, wardrobe, world, offer claims."),
]
BC_CHECKS = [("ten_concept", "Ten-Concept Fit", "Ten draft episode ideas from more than one cluster classify FIT / ADAPT / REJECT without new character rules."),
             ("five_reel", "Five-Reel Character Check", "Five scripts from one cluster each reveal something about her beyond the gimmick."),
             ("funnel", "Funnel Continuity", "Reel → profile → bio page → Platform → subscription → DMs → PPV feels like deeper access to the same girl."),
             ("handoff", "Operator Handoff", "Another operator can judge an image, episode, caption and reply from the Lock Card and references alone.")]

PAIR_FIELDS = [
    ("chain", "Final pair chain check", "list", "ICP wants [Core desire] → sees her as [Position] → responds to [triggers / Clusters] → "
     "visits the profile for [Profile continuation] → pays for [Paid continuation]."),
    ("role_fit", "Relationship-role fit", "text", "Does the ICP's wanted role match the Position's role?"),
    ("weakest_arrow", "Weakest arrow", "text", "The link with the least evidence; repair or test it first."),
    ("challenger", "Runner-up (separate challenger)", "text", "Saved as a named challenger; never blended into the winner."),
]
FIELDS = {"ICP": ICP_FIELDS, "POS": POS_FIELDS, "BC": BC_FIELDS}


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cards": {}, "pairs": {}, "log": []}


def _save(data: dict) -> dict:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(FILE)
    return data


def framework() -> dict:
    return {"ICP": [{"key": k, "label": l, "kind": t, "core": c, "hint": h} for k, l, t, c, h in ICP_FIELDS],
            "POS": [{"key": k, "label": l, "kind": t, "core": c, "hint": h} for k, l, t, c, h in POS_FIELDS],
            "BC": [{"key": k, "label": l, "kind": t, "core": c, "hint": h} for k, l, t, c, h in BC_FIELDS],
            "BC_CHECKS": [{"key": k, "label": l, "hint": h} for k, l, h in BC_CHECKS],
            "PAIR": [{"key": k, "label": l, "kind": t, "hint": h} for k, l, t, h in PAIR_FIELDS],
            "rules": ["Write ICP-01 first, then POS-01 for that ICP; check the chain; lock the pair together (Step 16).",
                      "Competitor research justifies the test; owned USR, PVR, subscriptions, buyers and NET validate the pair.",
                      "After the lock, refine ICP-01 in place only when the Adult market and Core desire stay the same; a "
                      "different buyer or desire is ICP-02. Any Position change is POS-02 (Steps 26–28).",
                      "Never reopen a parent layer because a child layer failed (Theory 35); Position compounds (Theory 36)."]}


def view(icp_id: str | None, pos_id: str | None, bc_id: str | None = None) -> dict:
    d = _load()
    cards = d.get("cards") or {}
    pair = (d.get("pairs") or {}).get(f"{icp_id}|{pos_id}") or {}
    drafts = [c for c in cards.values() if c.get("status") == "draft"]
    return {"icp": cards.get(icp_id or ""), "pos": cards.get(pos_id or ""), "bc": cards.get(bc_id or ""), "pair": pair, "drafts": drafts,
            "framework": framework(), "log": list(reversed(d.get("log") or []))[:8]}


def _clean(kind: str, fields: dict) -> dict:
    spec = {k: t for k, _l, t, *_ in FIELDS[kind]}
    out = {}
    for k, v in (fields or {}).items():
        if k not in spec:
            continue
        if spec[k] == "list":
            out[k] = [str(x).strip()[:400] for x in (v if isinstance(v, list) else str(v).split("\n")) if str(x).strip()][:12]
        elif spec[k] == "clusters":
            out[k] = [{kk: str(c.get(kk) or "").strip()[:500] for kk in ("id", "name", "evidence", "sources", "repeats")}
                      for c in (v or []) if isinstance(c, dict) and (c.get("id") or c.get("name"))][:8]
        else:
            out[k] = str(v or "").strip()[:2000]
    return out


def save_card(card_id: str, fields: dict, note: str = "", name: str | None = None) -> dict:
    """Edit a card. Drafts and unlocked cards take any field. A locked ICP takes only non-core refinements (logged);
    a locked Position takes none: start POS-02 from the ICP & Position page."""
    d = _load()
    card = (d.get("cards") or {}).get(card_id)
    if not card:
        raise ValueError(f"no card {card_id}")
    kind = card["kind"]
    clean = _clean(kind, fields)
    if card.get("status") == "locked":
        core = {k for k, _l, _t, c, _h in FIELDS[kind] if c}
        changed_core = sorted(k for k in clean if k in core and clean[k] != card.get("fields", {}).get(k))
        if kind in ("POS", "BC") and any(clean[k] != card.get("fields", {}).get(k) for k in clean):
            raise ValueError(f"{card_id} is locked: " + ("a Position change is a new version (POS-02)" if kind == "POS" else
                             "a Brand Core change is a linked new version (BC-02)") + ", never an in-place edit")
        if changed_core:
            raise ValueError("these define the buyer, so changing them is ICP-02, not a refinement: " + ", ".join(changed_core))
        if not str(note or "").strip():
            raise ValueError("say what owned evidence sharpened (a refinement is logged)")
    if name is not None and card.get("status") != "locked" and str(name).strip():
        card["name"] = str(name).strip()[:120]
    card["fields"] = {**(card.get("fields") or {}), **clean}
    card["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    d.setdefault("log", []).append({"at": card["updated_at"], "card": card_id, "status": card.get("status"),
                                    "fields": sorted(clean), "note": str(note or "").strip()[:500]})
    d["log"] = d["log"][-60:]
    return _save(d)["cards"][card_id]


def save_pair(icp_id: str, pos_id: str, fields: dict) -> dict:
    d = _load()
    key = f"{icp_id}|{pos_id}"
    pair = (d.setdefault("pairs", {})).setdefault(key, {"icp": icp_id, "pos": pos_id, "status": "draft"})
    spec = {k: t for k, _l, t, _h in PAIR_FIELDS}
    for k, v in (fields or {}).items():
        if k in spec:
            pair[k] = ([str(x).strip()[:400] for x in (v if isinstance(v, list) else str(v).split("\n")) if str(x).strip()]
                       if spec[k] == "list" else str(v or "").strip()[:2000])
    pair["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _save(d)
    return pair


def lock_pair(icp_id: str, pos_id: str) -> dict:
    """The owner's approval: ICP + Position locked together (Step 16 PAIR LOCK)."""
    d = _load()
    cards = d.get("cards") or {}
    for cid in (icp_id, pos_id):
        if cid not in cards:
            raise ValueError(f"no card {cid}")
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    for cid in (icp_id, pos_id):
        cards[cid].update(status="locked", locked_at=now)
    pair = d.setdefault("pairs", {}).setdefault(f"{icp_id}|{pos_id}", {"icp": icp_id, "pos": pos_id})
    pair.update(status="locked", locked_at=now)
    d.setdefault("log", []).append({"at": now, "card": f"{icp_id} × {pos_id}", "status": "locked", "fields": [], "note": "pair locked by the owner"})
    return _save(d)


def draft_version(kind: str, new_id: str, from_id: str | None) -> dict:
    """A new version starts as a copy of the current card (draft), edited on the page, frozen with the pair."""
    d = _load()
    cards = d.setdefault("cards", {})
    if new_id in cards:
        return cards[new_id]
    base = copy.deepcopy(cards.get(from_id or "") or {"fields": {}})
    cards[new_id] = {"id": new_id, "kind": kind, "name": base.get("name", ""), "status": "draft", "from": from_id,
                     "fields": base.get("fields") or {}, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _save(d)
    return cards[new_id]


def set_status(card_id: str, status: str) -> None:
    d = _load()
    if card_id in (d.get("cards") or {}):
        d["cards"][card_id]["status"] = status
        _save(d)


def drop_draft(card_id: str) -> None:
    d = _load()
    if (d.get("cards") or {}).get(card_id, {}).get("status") == "draft":
        d["cards"].pop(card_id)
        _save(d)


def lock_brand_core(bc_id: str, checks: dict) -> dict:
    """Brand Core locks only when all four lock checks pass (Step 18); then ICP + POS + BC are the locked parent layers."""
    d = _load()
    card = (d.get("cards") or {}).get(bc_id)
    if not card or card.get("kind") != "BC":
        raise ValueError(f"no Brand Core {bc_id}")
    card["checks"] = {k: bool((checks or {}).get(k)) for k, _l, _h in BC_CHECKS}
    missing = [l for k, l, _h in BC_CHECKS if not card["checks"][k]]
    empty = [l for k, l, _t, _c, _h in BC_FIELDS if not card.get("fields", {}).get(k)]
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    if missing or empty:
        card["updated_at"] = now
        _save(d)
        raise ValueError("not locked yet: " + "; ".join(([f"lock checks not passed: {', '.join(missing)}"] if missing else [])
                                                         + ([f"sections still empty: {', '.join(empty)}"] if empty else [])))
    card.update(status="locked", locked_at=now)
    d.setdefault("log", []).append({"at": now, "card": bc_id, "status": "locked", "fields": [], "note": "Brand Core locked by the owner (four checks passed)"})
    return _save(d)["cards"][bc_id]


def save_checks(bc_id: str, checks: dict) -> dict:
    d = _load()
    card = (d.get("cards") or {}).get(bc_id)
    if not card:
        raise ValueError(f"no Brand Core {bc_id}")
    card["checks"] = {k: bool((checks or {}).get(k)) for k, _l, _h in BC_CHECKS}
    return _save(d)["cards"][bc_id]


def one_liner(card: dict | None) -> str:
    """What the card means in one line (shown under its ID): the ICP's name, the Position's remembered meaning, the
    Brand Core premise's first sentence."""
    if not card:
        return ""
    f = card.get("fields") or {}
    if card.get("kind") == "POS":
        return (f.get("meaning") or card.get("name") or "").rstrip(".")
    if card.get("kind") == "BC":
        return (str(f.get("premise") or "").split(". ")[0] or card.get("name") or "").rstrip(".")
    return card.get("name") or str(f.get("core_desire") or "")
