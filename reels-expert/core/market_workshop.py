"""workshop-1111 (Vincent 2026-11-11: "We need a positioning workshop page in market where we can craft our model and look at the
market", then "Yes, build it" on the mockup). Six steps, market evidence on the left, her card on the right:
  1 Market (her main desire)  2 Face & body  3 Persona  4 Position x who it's for  5 USR looks (the USR look store)  6 The bet.
(poscards-1122: "Brand Core" is no longer a layer, Vincent Nov 22; step 5 feeds her USR look store and her positioning.)

ONE home per fact. The workshop reads the market (core/market_desire: the desire bank, competitor reads, cluster tags; read-only
here) and writes ONLY her model record (core/models.save_model, Vincent or Elle, logged with who):
  hair_words              <- step 2 (existing field: her generation prompts read it)
  offer.position_text     <- step 4 (existing: Models page checklist "Position", the Grok handoff)
  offer.icp_text          <- step 4 (existing: checklist "Who it is for")
  offer.brand_core_text   <- step 5 (existing field name kept: her USR look store text, and with pictures + hair her readiness to generate)
  goal_month_usd          <- step 6 (existing)
  workshop                <- what is new: desire pick, face / body words, persona, the card fields, bet terms.
The first model (offer kept in business_state) is never written here. Competitor pictures are shown, never stored on her record
or sent to any prompt: her own pictures come only from the Models page upload."""
from __future__ import annotations

import json
import re
import statistics
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TTL = 900
_LOCK = threading.Lock()
_MEMO: dict = {}
_BUSY: set = set()
MAXLEN = 400

# step -> {field: (label, max chars)}; the screen draws exactly these, the API accepts exactly these
STEPS = [
    {"key": "market", "title": "Market", "q": "Which desire does she enter?"},
    {"key": "face", "title": "Face & body", "q": "What should she look like?"},
    {"key": "persona", "title": "Persona", "q": "Who is she?"},
    {"key": "position", "title": "Position × who it's for", "q": "What is she remembered for, and by which men?"},
    {"key": "brand", "title": "USR looks", "q": "How does she show up? (her USR look store)"},
    {"key": "bet", "title": "The bet", "q": "What do we risk, and when do we stop?"},
]
FIELDS = {
    "face": {"age_look": "Age look (adult, e.g. early 20s)", "face": "Face (shape, eyes, skin, look)", "hair": "Hair words (colour exactly)",
             "body": "Body type", "not_like_first": "How she differs from the first model"},
    "persona": {"job": "Job or hobby (depth + fantasy)", "role": "Relationship role she plays", "voice": "Voice (how she talks)",
                "pillars": "Content pillars (3-5)", "extra": "Extra layer (optional)", "not": "She is NOT",
                # personafields-1123 (R-FIT-LADDER POS fit + Profile fit variables)
                "wardrobe": "Wardrobe: her outfits as look ids (LK-...) from the USR look store; every Reel swaps into one",
                "cues": "US cues: subtle US details for her first frames (look ids)",   # personalooks-1123
                "hair_ref": "Hairstyle picture (look id)",
                "hairstyle": "Hairstyle for this version (a change = a new ref pic)",
                "bio": "Bio", "bio_cta": "Bio CTA (the line that sends them to the link)", "avatar": "Avatar (profile picture)",
                "highlights": "Highlights (names + what each shows)", "grid": "Profile grid: the first 9 posts and what they show",
                "pinned": "Pinned posts (3)", "stories": "Stories: what she shows every day",
                "bridge_card": "Bridge page: card copy and layout"},   # upbank-1125 Task 5.1 (locked until Vincent opens it)
    "position": {"remembered_for": "Remembered for (3-7 words)", "alternatives": "Main alternatives (who else he could follow)",
                 "proof": "3-5 proof signals", "pos_not": "She is NOT (position)",
                 "market": "Who it's for: adult market, language, culture", "context": "His context (where, when he scrolls)",
                 "desire": "His core desire", "wanted_role": "The role he wants her in", "triggers": "Top triggers",
                 "profile": "What he expects on her profile", "paid": "What he expects on the paid page"},
    "brand": {"outfits": "Outfits", "locations": "Locations", "presentation": "Presentation (camera feel, light)", "cues": "US cues"},
    "bet": {"budget_usd": "Budget cap for her test (USD)", "kill_line": "Kill line (when we stop)", "goal_month_usd": "Monthly NET goal (USD)"},
}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _h(v) -> str:
    return "@" + str(v or "").strip().lstrip("@").lower()


def _with_card(p: dict, c: dict | None) -> dict:
    """market-bot-1111, poscards-1122: the Market bot's card (when there is one). A v2 card gives the CODEBOOK labels of its checked
    persona and face / body (never free text); a v1 card keeps remembered_for, bio, format and desire only (its joined face /
    persona words are no longer shown: they could hold ethnicity or age words)."""
    if not c:
        return p
    out = dict(p, remembered_for=c.get("remembered_for") or p["remembered_for"], bio=c.get("bio") or p["bio"], format=c.get("format") or p["format"],
               desire=c.get("core_desire") or p["desire"], confidence=c.get("confidence") or p["confidence"], card=True, card_at=c.get("at"),
               card_v=c.get("v") or 1)
    if c.get("v") == 2:
        try:
            import positioning_codebook as PC
            book = PC.load()
            lab = lambda dim, key: str(((book["dims"].get(dim) or {}).get("values") or {}).get(key, {}).get("label") or key)  # noqa: E731
        except Exception:  # noqa: BLE001
            lab = lambda dim, key: str(key)  # noqa: E731
        fb = c.get("face_body") or {}
        pv = str((c.get("persona") or {}).get("value") or "")
        parts = [lab(d, str((fb.get(d) or {}).get("value"))) for d in ("face", "build", "chest") if (fb.get(d) or {}).get("value") not in (None, "", "cant_tell")]
        hair = fb.get("hair") or {}
        parts += [lab(d, str(hair.get(k))) for d, k in (("hair_colour", "colour"), ("hair_length", "length")) if hair.get(k) not in (None, "", "cant_tell")]
        out.update(persona=lab("persona", pv) if pv and pv != "unclear" else p["persona"], face_body=" · ".join(parts) or p["face_body"],
                   persona_key=pv or None, counted=bool((c.get("checks") or {}).get("counted")) and c.get("gate_open") is True)
    return out


def market_pure(rows: dict, reads: dict, comps: dict, grids: dict, taken: dict, cards: dict | None = None) -> dict:
    """Pure. rows = market_desire.desire_rows (the bank, competitors per desire through its source groups), reads = competitor reads
    by handle (no @), comps = state competitors by @handle, grids = {@handle: first profile shot url}, taken = {desire key: [names]}.
    Numbers are only what is stored; a number we do not have is None (the screen says 'not read'), never a guess."""
    out = []
    for k, r in rows.items():
        if r.get("status") == "retired":
            continue
        people = []
        for h in r.get("creators") or []:
            hh = _h(h)
            rec, rd = comps.get(hh) or {}, reads.get(hh.lstrip("@")) or {}
            lab, pos = rec.get("niche") or {}, rd.get("pos") or {}
            people.append({"handle": hh, "followers": _num(rec.get("followers")), "views": _num(rec.get("baseline")),
                           "us_fit": _num(lab.get("us_fit_avg")), "remembered_for": pos.get("remembered_for") or "",
                           "persona": pos.get("persona") or lab.get("persona") or "", "face_body": (lab.get("dominant_niche") or {}).get("face_body") or "",
                           "format": (lab.get("dominant_niche") or {}).get("content_format") or "", "bio": pos.get("bio") or "",
                           "desire": rd.get("core_desire") or "", "confidence": rd.get("confidence"), "grid": grids.get(hh)})
            people[-1] = _with_card(people[-1], (cards or {}).get(hh.lstrip("@")))
        people.sort(key=lambda p: -(p["views"] or 0))
        vs = [p["views"] for p in people if p["views"]]
        us = [p["us_fit"] for p in people if p["us_fit"] is not None]
        out.append({"key": k, "label": r.get("label"), "description": r.get("description") or "", "accounts": len(people),
                    "views_median": statistics.median(vs) if vs else None, "views_n": len(vs),
                    "us_fit": round(sum(us) / len(us)) if us else None, "us_fit_n": len(us),
                    "status": r.get("status"), "clusters": r.get("clusters_confirmed") or [], "taken_by": taken.get(k) or [],
                    "tagged_only": bool(r.get("clusters_confirmed")) and not taken.get(k),
                    "competitors": people})
    out.sort(key=lambda x: (bool(x["taken_by"]), -(x["views_median"] or 0)))
    return {"desires": out, "notes": {"views": "a competitor's usual views per Reel (her baseline)",
                                      "us_fit": "US fit of her content (0-100), NOT her audience's country: that is not read",
                                      "taken": "a desire already sold by another model (her confirmed clusters)"}}


def _taken(models: dict, rows: dict, first: str) -> dict:
    t: dict = {}
    fname = (models.get(first) or {}).get("name") or first
    for k, r in rows.items():   # taken = the first model has TESTED a cluster of this desire (in test or proven); only tagged is not taken
        if r.get("clusters_tested") or r.get("passed_stage_a"):
            t.setdefault(k, []).append(fname)
    for mid, m in models.items():
        k = ((m.get("workshop") or {}).get("desire") or {}).get("key")
        if k and mid != first:
            t.setdefault(k, []).append(m.get("name") or mid)
    return t


def _market_live() -> dict:
    import market_desire as MD
    import models as M
    import state as S
    d = MD.load()
    rows = MD.desire_rows(d)
    comps = S.get_competitors().get("accounts") or {}
    grids = {}
    for k, r in rows.items():
        for h in r.get("creators") or []:
            hh = _h(h)
            shots = sorted((ROOT / "competitors" / hh.lstrip("@") / "profile").glob("shot_*"))
            if shots:
                grids[hh] = f"/profile/{hh.lstrip('@')}/{shots[0].name}"
    md = M.load()
    mb = {}
    try:   # market-bot-1111: the Market bot's cards, memo, options and score (core/market_bot, read-only here)
        import market_bot as MB
        mb = MB.view()
        mb_score = MB.judge_bets()
    except Exception:  # noqa: BLE001
        mb_score = None
    out = market_pure(rows, d.get("reads") or {}, comps, grids, _taken(md["models"], rows, M.default(md)), mb.get("cards") or {})
    memos = mb.get("memos") or {}
    out["memo"] = memos[max(memos)] if memos else None
    out["options"] = mb.get("options") or {}
    try:   # desire guard: groups the market shows that are NOT in the approved bank yet (pending = waits for the merger)
        import market_bot as MB
        used = {g for r in rows.values() for g in (r.get("source_groups") or [])}
        newd = [{"key": g["key"], "label": g["label"], "competitors": g["count"], "state": "cleared"} for g in MD.bank(d)["groups"] if g["key"] not in used]
        newd += [{"key": k, "label": g.get("label"), "competitors": len(g.get("cards") or []), "state": "pending"} for k, g in MB.pending_groups(d).items()]
        out["new_desires"] = newd
    except Exception:  # noqa: BLE001
        out["new_desires"] = []
    out["score"] = mb_score
    out["at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


def market() -> dict | None:
    """Never makes a page wait: the last market at once, a fresh one built in the background every 15 min."""
    now = time.time()
    with _LOCK:
        hit = _MEMO.get("m")
        start = not (hit and now - hit[0] < TTL) and "m" not in _BUSY
        if start:
            _BUSY.add("m")

    def run():
        try:
            m = _market_live()
            with _LOCK:
                _MEMO["m"] = (time.time(), m)
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _LOCK:
                _BUSY.discard("m")
    if start:
        threading.Thread(target=run, daemon=True, name="workshop-market").start()
    with _LOCK:
        hit = _MEMO.get("m")
    return hit[1] if hit else None


def card(m: dict) -> dict:
    """Her card: what the workshop holds + the existing fields it fills (one home per fact)."""
    w = dict(m.get("workshop") or {})
    o = m.get("offer") or {}
    return {"desire": w.get("desire"), "face": dict(w.get("face") or {}, hair=m.get("hair_words") or (w.get("face") or {}).get("hair") or ""),
            "persona": w.get("persona") or {}, "position": w.get("position") or {}, "brand": w.get("brand") or {},
            "bet": dict(w.get("bet") or {}, goal_month_usd=m.get("goal_month_usd")),
            "position_text": o.get("position_text") or "", "icp_text": o.get("icp_text") or "", "brand_core_text": o.get("brand_core_text") or "",
            "by": w.get("by"), "at": w.get("at")}


def done(c: dict) -> dict:
    # BIRTHGATE phase B (Vincent Nov 30): the main desire is a suggestion, never a required pick; her desires are read from the
    # verticals she runs. So the Market step never blocks her craft step or her launch ("market_picked" says whether one was picked).
    return {"market": True, "market_picked": bool(c.get("desire")), "face": bool((c.get("face") or {}).get("face") or (c.get("face") or {}).get("hair")),
            "persona": bool(((c.get("persona") or {}).get("job") or (c.get("persona") or {}).get("role"))
                            and (c.get("persona") or {}).get("wardrobe") and (c.get("persona") or {}).get("bio")),   # personafields-1123
            "position": bool(c.get("position_text") and c.get("icp_text")), "brand": bool(c.get("brand_core_text")),
            "bet": bool((c.get("bet") or {}).get("kill_line"))}


def _clean(step: str, fields: dict) -> dict:
    allowed = FIELDS.get(step) or {}
    bad = set(fields or {}) - set(allowed)
    if bad:
        raise ValueError("unknown fields: " + ", ".join(sorted(bad)))
    return {k: str(v if v is not None else "").strip()[:MAXLEN] for k, v in (fields or {}).items()}


def _text(pairs: list) -> str:
    return "\n".join(f"{lab}: {v}" for lab, v in pairs if v)


# ------------------------------------------------------------------ upbank-1125 Task 5.1: persona versions with two halves
REEL_HALF = ("wardrobe", "hair_ref", "hairstyle")            # earns the profile visit (face / body never changes for a live model)
PROFILE_HALF = ("bio", "bio_cta", "avatar", "highlights", "grid", "pinned", "stories", "bridge_card")   # earns the link tap
# "cues" (US cues) and the words fields (job, role, voice, pillars, extra, not) belong to neither half and never open a version.
# The bio link is always the account's bridge link (R-CHANNELS); Stories carry their own bridge link (owner answer 3): not fields.
HALF_NAMES = {"first": "First version", "reel": "Reel look", "profile": "Profile", "mixed": "Both halves (before the rule)"}
JUDGE = {"reel": "profile_visits_per_reach", "profile": "link_taps_per_profile_visit"}
OVERRIDE_MIN = 8
STACKED_RE = re.compile(r"stacked\.com", re.I)
STACKED_WHY = "the bio and stickers carry only her bridge link (never a Stacked link)"
BOTH_WHY = "change her Reel look or her profile, not both: the other half is held so the test can be read"


def halves_on() -> bool:
    """The two-half rules (R-MODEL-AFTER): Vincent only, one half per version, read before the next, windows. Off = today's saves."""
    try:
        import upstream_switches as US
        return US.on("persona_halves")
    except Exception:  # noqa: BLE001
        return False


def bridge_open() -> bool:
    """Owner Q9: the bridge page joins the profile half only when Vincent says so (switch bridge_in_profile_half; default off)."""
    try:
        import upstream_switches as US
        return US.on("bridge_in_profile_half")
    except Exception:  # noqa: BLE001
        return False


def half_of(changed) -> str | None:
    ch = set(changed or ())
    r, p = bool(ch & set(REEL_HALF)), bool(ch & set(PROFILE_HALF))
    if r and p:
        raise ValueError(BOTH_WHY)
    return "reel" if r else "profile" if p else None


def _vers(w: dict) -> list:
    return [v for v in (w or {}).get("persona_versions") or [] if isinstance(v, dict)]


def persona_version(m: dict) -> dict | None:
    v = _vers((m or {}).get("workshop") or {})
    return v[-1] if v else None


def _snap(p: dict) -> dict:
    return {k: p.get(k, "") for k in REEL_HALF + PROFILE_HALF}


def _on(entry: dict, pid: str) -> dict | None:
    return next((a for a in entry.get("accounts") or [] if a.get("profile_id") == pid), None)


def persona_for_account(m: dict, profile_id: str) -> dict:
    """The persona fields this account runs on: the newest version stamped on it whose window is still open, over the version in
    force (workshop.persona). An account on no version runs the version in force."""
    w = (m or {}).get("workshop") or {}
    base = dict(w.get("persona") or {})
    for e in reversed(_vers(w)):
        a = _on(e, str(profile_id))
        if a and not a.get("until_day"):
            return {**base, **(e.get("fields") or {})}
    return base


def _unread(e: dict | None) -> bool:
    return bool(e) and e.get("half") in ("reel", "profile") and not e.get("read") and not e.get("closed_at")


def _look_arm() -> bool:
    try:
        import upstream_switches as US
        return US.on("look_arm")
    except Exception:  # noqa: BLE001
        return False


def window_refusal(m: dict, profile_id: str, today: str) -> str | None:
    """tests_board.pick: no first test on an account inside an open Reel-half window (its clusters are held for the read).
    Owner answer 5 (look_arm on): no roles, the look is an arm on main-posting Reels, Stage A runs beside it -> never refused."""
    if not halves_on() or _look_arm():
        return None
    for e in reversed(_vers((m or {}).get("workshop") or {})):
        a = _on(e, str(profile_id))
        if a and _unread(e) and e.get("half") == "reel" and not a.get("until_day"):
            return (f"this account is reading her new look (version {e['n']}, from {a.get('from_day') or e.get('from_day')}): "
                    "no first test here until that read is in")
    return None


def profile_live_since(e: dict, profile_id: str, ticks: dict | None) -> str | None:
    """A profile-half window starts the day Elle ticks the LAST changed item on that account (core/profile_setup ticks), else None."""
    import profile_setup as PS
    last = None
    for k in e.get("changed") or []:
        if k not in dict(PS.ITEMS):
            continue
        t = ((ticks or {}).get(k) or {}).get(str(profile_id)) or {}
        if t.get("sha") != PS._sha((e.get("fields") or {}).get(k) or ""):
            return None
        last = max(last or "", str(t.get("at") or "")[:10])
    return last or None


# ap1128 Task 6.3: the look picks meet the persona versions (all behind the picks_look switch; missing = off = today's behaviour)
AUTOPILOT = "autopilot"
LOOK_KEYS = ("wardrobe", "hair_ref")        # the look itself: outfit + hairstyle pictures (USR look store ids)
LOOK_PICK_KEYS = ("group", "look", "outfit", "hair")


def _picks_look() -> bool:
    try:
        import upstream_switches as US
        return US.on("picks_look")
    except Exception:  # noqa: BLE001  not there yet / unreadable = off
        return False


def _failed_versions(mid) -> set:
    """Persona versions that failed for THIS model (state/our_proof.json personas; a fail is never another model's)."""
    try:
        d = json.loads((ROOT / "state" / "our_proof.json").read_text(encoding="utf-8"))
        ps = ((d.get("models") or {}).get(str(mid or "")) or {}).get("personas") or {}
        return {str(k) for k, v in ps.items() if int(v.get("failed") or 0) > int(v.get("passed") or 0)}
    except (OSError, ValueError, AttributeError):
        return set()


def _look_mode(mid) -> str:
    try:
        import autopilot_scope as AS
        return AS.mode_for(mid, "look")
    except Exception:  # noqa: BLE001
        return "manual"


def _look_of(fields: dict) -> tuple:
    return tuple(" ".join(sorted(str((fields or {}).get(k) or "").split())) for k in LOOK_KEYS)


def _lookpick_checks(m: dict, vers: list, after: dict, changed: list, who: str, c: dict) -> int | None:
    """Raises when a look rule is broken; returns the approved version a swap goes back to (autopilot only), else None."""
    on = c.get("picks_look", _picks_look())
    mid = c.get("model") or (m or {}).get("id")
    if who == AUTOPILOT:   # the machine never saves a NEW look; it may only switch back to one Vincent already approved
        n = c.get("swap_to")
        if not on:
            raise PermissionError("the autopilot saves no persona version while picks_look is off")
        if n is None:
            raise PermissionError("the autopilot never saves a new look: a new look is a proposal card to Vincent")
        if c.get("look_mode", _look_mode(mid)) != "auto":
            raise PermissionError("switching back to an approved look is automatic only when the look stage is auto")
        if set(changed) - set(REEL_HALF):
            raise PermissionError("the autopilot swap changes the Reel look only, never her profile")
        failed = set(c.get("failed_versions", _failed_versions(mid)))
        v = next((x for x in vers if x.get("n") == n), None)
        if not v or v.get("by") != "Vincent" or str(n) in failed:
            raise PermissionError(f"version {n} is not a look Vincent approved that did not fail")
        if _look_of(after) != _look_of(v.get("fields") or {}):
            raise ValueError(f"the swap must be exactly version {n}'s outfit and hair")
        return n
    if on and set(changed) & set(REEL_HALF):
        failed = set(c.get("failed_versions", _failed_versions(mid)))
        for v in vers:
            if str(v.get("n")) in failed and _look_of(after) == _look_of(v.get("fields") or {}) and any(_look_of(after)):
                raise ValueError(f"this outfit and hair failed for her in version {v.get('n')}: a failed look is never repeated")
    return None


def plan_version(m: dict, before: dict, after: dict, who: str, now: str, c: dict) -> dict | None:
    """Pure. The new persona_versions entry for this save, or None (no half field changed). Raises ValueError / PermissionError."""
    changed = sorted(k for k in REEL_HALF + PROFILE_HALF if str(after.get(k, "") or "") != str(before.get(k, "") or ""))
    if not changed:
        return None
    on = c.get("halves_on", halves_on())
    vers = _vers((m or {}).get("workshop") or {})
    newest = vers[-1] if vers else None
    swap_of = _lookpick_checks(m, vers, after, changed, who, c)   # ap1128 6.3
    if "bridge_card" in changed and not c.get("bridge_open", bridge_open()):
        raise ValueError("the bridge page is locked (R-FIT-LADDER: plumbing, fixed never iterated) until Vincent opens it")
    first = not vers
    if on:
        if who != "Vincent" and swap_of is None:
            raise PermissionError("Only Vincent saves a new persona version (his creative call). Words fields are open to Elle.")
        half = "first" if first else half_of(changed)
    else:
        try:
            half = "first" if first else (half_of(changed) or "mixed")
        except ValueError:
            half = "mixed"
    words = str(c.get("override_words") or "").strip()
    if on and _unread(newest) and len(words) < OVERRIDE_MIN:
        raise ValueError(f"version {newest['n']} ({HALF_NAMES.get(newest['half'])}) is not read yet: wait for its read, or give "
                         f"override words ({OVERRIDE_MIN}+ characters, logged)")
    ig = list(c.get("ig") or [])
    accs = [a for a in (c.get("accounts") or ig) if a in ig] if ig else list(c.get("accounts") or [])
    arm_on = c.get("look_arm", _look_arm())
    if on and half == "reel" and not arm_on:   # Owner answer 5 (look_arm): Stage A runs beside the arm, no slot is taken
        busy = sorted(set(accs) & set(c.get("open_tests") or ()))
        if busy:
            raise ValueError(f"a Reel-look version needs an account with no first test open ({', '.join(busy)} has one): "
                             "it re-runs the same clusters with only the new outfit and hair")
    day = str(c.get("today") or now[:10])
    rows = [{"profile_id": a, "from_day": None if half == "profile" else day, "until_day": None,
             **({"blind": True} if a in set(c.get("blind") or ()) else {})} for a in accs]
    e = {"n": (newest["n"] + 1) if newest else 1, "half": half, "changed": changed, "fields": _snap(after),
         "modeled_after": c.get("modeled_after") or None, "by": who, "at": now, "from_day": None if half == "profile" else day,
         "accounts": rows, "judge": JUDGE.get(half), "read": None,
         "position_version": c.get("position") or None}   # 6b item 3: money fit / chat read the fans of THIS position version
    if words and _unread(newest):
        e["override_words"] = words[:300]
    lp = c.get("look_pick")
    if isinstance(lp, dict) and lp.get("group"):   # ap1128 6.3: which machine pick this version came from (a later fail is tied to it)
        e["look_pick"] = {k: (str(lp.get(k))[:160] if lp.get(k) is not None else None) for k in LOOK_PICK_KEYS}
    if swap_of is not None:
        e["swap_of"] = swap_of
        if c.get("swap_by"):   # ap1128 Q: who switched her back and why (autopilot_swap)
            e["swap_by"] = str(c["swap_by"])[:60]
        if c.get("swap_why"):
            e["swap_why"] = str(c["swap_why"])[:300]
    if half == "reel":   # Owner answer 5: the arm runs on all her accounts by default, or only on the ones Vincent ticked
        e["arm"] = [a for a in (c.get("accounts") or []) if not ig or a in ig] if c.get("accounts") else "all"
    g = c.get("money_guard")
    if half in ("reel", "profile") and isinstance(g, dict):   # Owner answer 4: money is checked first and recorded on the version
        e["money_guard"] = {k: g.get(k) for k in ("protected", "why", "note", "net", "path_to_date")}
        if g.get("protected"):
            e["optional"] = True   # protected: an iteration is his free choice, never forced by a low visit rate
    return e


def _stamp(vers: list, e: dict, now: str) -> list:
    """Close the accounts' previous windows where the new version starts (Q3e: a window is cut at the next version's day)."""
    out = [dict(v, accounts=[dict(a) for a in v.get("accounts") or []]) for v in vers]
    ids = {a["profile_id"] for a in e["accounts"]}
    for v in out:
        for a in v["accounts"]:
            if a["profile_id"] in ids and not a.get("until_day"):
                a["until_day"] = e.get("from_day") or now[:10]
    if out and _unread(out[-1]) and e.get("override_words"):
        out[-1]["closed_at"], out[-1]["closed_why"] = now, "override: " + e["override_words"][:120]
    return out + [e]


def version_rows(m: dict) -> list:
    """Plain rows for the sheet / workshop (no look ids or codes outside 'fields')."""
    out = []
    for e in _vers((m or {}).get("workshop") or {}):
        out.append({"n": e.get("n"), "half": e.get("half"), "half_name": HALF_NAMES.get(e.get("half"), e.get("half")),
                    "changed": e.get("changed") or [], "by": e.get("by"), "at": e.get("at"), "from_day": e.get("from_day"),
                    "accounts": [{k: a.get(k) for k in ("profile_id", "from_day", "until_day", "blind")} for a in e.get("accounts") or []],
                    "state": "read" if e.get("read") else "closed" if e.get("closed_at") else "open" if e.get("half") in ("reel", "profile") else "base",
                    "read": e.get("read"), "modeled_after": e.get("modeled_after"), "fields": e.get("fields") or {}})
    return out


def plan_save(m: dict, step: str, fields: dict, desire_keys: dict, who: str, now: str, ctx: dict | None = None) -> dict:
    """Pure: the save_model fields for one step. Raises ValueError with a plain reason.
    upbank-1125 Task 5.1: step persona MERGES into the version in force and records a persona version when a half field changed."""
    if m.get("offer_source") == "business_state" and step != "persona":   # personafields-1123: her Persona step is filled here
        raise ValueError("The first model's position and offer are not changed in the workshop (only her Persona step).")
    w = dict(m.get("workshop") or {})
    out: dict = {}
    if step == "market":
        k = str((fields or {}).get("desire") or "")
        if k not in desire_keys:
            raise ValueError("Pick one of the desires on the left.")
        w["desire"] = {"key": k, "label": desire_keys[k]}
    elif step in FIELDS:
        f = _clean(step, fields)
        if step == "face":
            age = f.get("age_look", "")
            if age and re.search(r"\b(1[0-7]|teen|minor|child|kid|school ?girl|underage|young-looking)\b", age, re.I):
                raise ValueError("Her age look is adult only (18+), e.g. 'early 20s'.")
            if f.get("hair"):
                out["hair_words"] = f["hair"][:200]
        o = dict(m.get("offer") or {})
        if step == "position":
            o["position_text"] = _text([("Remembered for", f.get("remembered_for")), ("Alternatives", f.get("alternatives")),
                                        ("Proof signals", f.get("proof")), ("She is NOT", f.get("pos_not"))])[:1500]
            o["icp_text"] = _text([("Market", f.get("market")), ("Context", f.get("context")), ("Core desire", f.get("desire")),
                                   ("Role he wants", f.get("wanted_role")), ("Triggers", f.get("triggers")),
                                   ("Profile", f.get("profile")), ("Paid page", f.get("paid"))])[:1500]
            out["offer"] = o
        if step == "brand":
            o["brand_core_text"] = _text([("Outfits", f.get("outfits")), ("Locations", f.get("locations")),
                                          ("Presentation", f.get("presentation")), ("US cues", f.get("cues"))])[:1500]
            out["offer"] = o
        if step == "bet":
            for k in ("budget_usd", "goal_month_usd"):
                if f.get(k):
                    v = _num(f[k].replace(",", "").replace("$", ""))
                    if v is None or v < 0:
                        raise ValueError("Budget and goal are numbers, like 500.")
                    f[k] = v
            if f.get("goal_month_usd") not in (None, ""):
                out["goal_month_usd"] = f["goal_month_usd"]
        if step == "persona":   # upbank-1125 Task 5.1
            bad = [k for k in ("bio", "bio_cta", "highlights", "stories", "pinned", "grid") if STACKED_RE.search(str(f.get(k) or ""))]
            if bad:
                raise ValueError(STACKED_WHY)
            before = dict(w.get("persona") or {})
            vers = _vers(w)
            if not vers and any(before.get(k) for k in REEL_HALF + PROFILE_HALF):   # an existing persona is version 1
                d0 = str(w.get("at") or now)[:10]
                vers = [{"n": 1, "half": "first", "changed": [], "fields": _snap(before), "modeled_after": None, "by": w.get("by") or "existing",
                         "at": w.get("at") or now, "from_day": d0, "judge": None, "read": None,
                         "accounts": [{"profile_id": a, "from_day": d0, "until_day": None} for a in (ctx or {}).get("ig") or []]}]
                w = dict(w, persona_versions=vers)
            after = {**before, **f}
            e = plan_version(dict(m, workshop=w), before, after, who, now, ctx or {})
            if e:
                w["persona_versions"] = _stamp(vers, e, now)
            w[step] = after
        else:
            w[step] = {**(dict(w.get("face") or {}) if step == "face" else {}), **{k: v for k, v in f.items() if k != "goal_month_usd"}}   # studio-pics-1112: keeps her inspos
    else:
        raise ValueError("Unknown step.")
    w.update(by=who, at=now)
    out["workshop"] = w
    return out


def versions(mid: str, m: dict, M) -> dict:
    """studio-1112 (Vincent Nov 12: persona iteration = a new position version of the SAME model; face/body change = a new model).
    Read-only: the position in force vs the draft. Face and body are shown LOCKED. A draft comes from the existing POS-02 flow
    (core/market_desire.pos02_draft_save: Strategist / Market bot drafts, Vincent decides)."""
    rule = ("A new version changes persona cues and her profile (bio, pins, highlights), never her face or body (that is a new model). "
            "It is drafted when profile visits stay under 2.5% of reach on 2 passing clusters; you decide; it runs on one tester account first.")
    cur, face = {"name": "", "rows": []}, ""
    if m.get("offer_source") == "business_state":
        import json as _j
        try:
            cards = (_j.loads((ROOT / "state" / "parent_cards.json").read_text(encoding="utf-8")).get("cards") or {})
        except (OSError, ValueError):
            cards = {}
        pid = (M.offer(mid) or {}).get("position")
        c = cards.get(pid) or {}
        f = c.get("fields") or {}
        cur = {"name": f"{pid} · {c.get('name') or ''}".strip(" ·"), "status": c.get("status"),
               "rows": [[k, f.get(v)] for k, v in (("Remembered for", "meaning"), ("Persona", "persona"), ("Relationship role", "relationship_role"),
                                                     ("What makes her different", "core_difference"), ("In one sentence", "sentence")) if f.get(v)]}
        face = f.get("face") or ""
    else:
        w = m.get("workshop") or {}
        p, pe, fc = w.get("position") or {}, w.get("persona") or {}, w.get("face") or {}
        cur = {"name": "Version 1 (from the workshop)", "status": m.get("status"),
               "rows": [[lab, v] for lab, v in (("Remembered for", p.get("remembered_for")), ("Persona", " · ".join(x for x in (pe.get("job"), pe.get("voice")) if x)),
                                                 ("Relationship role", pe.get("role")), ("She is NOT", pe.get("not") or p.get("pos_not"))) if v]}
        face = " · ".join(x for x in (fc.get("age_look"), fc.get("face"), m.get("hair_words") or fc.get("hair"), fc.get("body")) if x)
    draft = None
    if m.get("offer_source") == "business_state":   # the POS-02 draft lives in the shared desire store (the first model's)
        try:
            import market_desire as MD
            p2 = (MD.load().get("pos_sets") or {}).get("POS-02") or {}
            if p2.get("state") not in (None, "none"):
                draft = {"name": "POS-02", "status": p2.get("state"),
                         "rows": [[k, p2.get(v)] for k, v in (("Who she is in this set", "hypothesis"), ("Bio", "bio"), ("Grid", "grid"), ("Stories", "stories")) if p2.get(v)]
                         + ([["Clusters", ", ".join(p2.get("clusters") or [])]] if p2.get("clusters") else [])}
        except Exception:  # noqa: BLE001
            draft = None
    try:   # todraft-1112: battle-map plans sent to the positioning steps for this model
        import market_supply as _MSU
        pls = [x for x in (_MSU.plans_load().get("plans") or []) if x.get("model") == mid and x.get("status") == "drafting"]
    except Exception:  # noqa: BLE001
        pls = []
    for pl in pls[-2:]:
        rows = [["From the battle map", f"{pl.get('name')} (saved by {pl.get('by')}, sent {str(pl.get('draft_at') or '')[:10]})"],
                ["Persona", pl.get("persona") or "–"], ["Format", pl.get("format") or "–"], ["Face and body", "unchanged (locked)"]]
        if draft:
            draft["rows"] = list(draft.get("rows") or []) + rows
        else:
            draft = {"name": f"Plan: {pl.get('name')}", "status": "asked the Strategist for a POS-02 draft", "rows": rows}
    return {"current": cur, "draft": draft, "face": face, "rule": rule}


def persona_ctx(mid: str, body: dict) -> dict:
    """Live context for a persona save: her IG accounts, the chosen ones, accounts with an open first test, blind accounts."""
    import models as M
    ig = [a["profile_id"] for a in M.accounts() if a.get("model") == mid and a.get("platform") == "instagram"]
    open_tests, blind = set(), set()
    try:
        import state as S   # pinned: call only
        for t in S.get_campaigns() or []:
            if (t.get("profile_id") in ig and t.get("ofm_stage") == "stage_a" and not t.get("archived") and not t.get("failed")
                    and not t.get("passed") and not t.get("decided_at") and "carousel" not in str(t.get("name") or "").lower()):
                open_tests.add(t["profile_id"])
    except Exception:  # noqa: BLE001
        pass
    try:
        import funnel_period as FP   # pinned: call only. Blind = no profile-visits reading counted for the account
        for a in (FP.cached("all") or {}).get("accounts") or []:
            if a.get("profile_id") in ig and (a.get("values") or {}).get("profile_visits") is None:
                blind.add(a["profile_id"])
    except Exception:  # noqa: BLE001
        pass
    acc = body.get("accounts")
    try:
        import persona_reads as PRD
        guard = PRD.live_money_guard(mid)
    except Exception:  # noqa: BLE001
        guard = None
    try:   # 6b item 3: the position version in force (business_state is pinned: read through models.offer only)
        pos = (M.offer(mid) or {}).get("position")
    except Exception:  # noqa: BLE001  not on record = None, never invented
        pos = None
    return {"ig": ig, "accounts": [str(x) for x in acc] if isinstance(acc, list) and acc else None, "money_guard": guard, "position": pos,
            "override_words": str(body.get("override_words") or "")[:300], "modeled_after": body.get("modeled_after") if isinstance(body.get("modeled_after"), dict) else None,
            "open_tests": open_tests, "blind": blind, "today": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "model": mid, "look_pick": body.get("look_pick") if isinstance(body.get("look_pick"), dict) else None}   # ap1128 6.3


def api_get(q: dict, person: str | None) -> tuple[dict, int]:
    import models as M
    mid = q.get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    d = M.load()
    m = d["models"].get(mid)
    if not m:
        return {"ok": False, "error": "No such model."}, 404
    mk = market()
    c = card(m)
    try:
        setup = M.setup(mid, d)
    except Exception:  # noqa: BLE001
        setup = None
    try:
        vers = versions(mid, m, M)
    except Exception:  # noqa: BLE001
        vers = None
    try:   # upbank-1125 Task 5.1/5.2: the persona versions with their reads (Vincent only: Elle sees no positioning numbers)
        import persona_reads as PRD
        pv = version_rows(PRD.with_reads(mid, m)) if person == "Vincent" else []
        drop = ((PRD.load_store().get("models") or {}).get(mid) or {}).get("drop") if person == "Vincent" else None
    except Exception:  # noqa: BLE001
        pv, drop = [], None
    return {"ok": True, "persona_versions": pv, "drop": drop, "halves": {"reel": list(REEL_HALF), "profile": list(PROFILE_HALF)},
            "model": {"id": mid, "name": m.get("name") or mid, "status": m.get("status"), "team": (m.get("team") or {}).get("executor"),
                                  "first": m.get("offer_source") == "business_state"},
            "models": [{"id": k, "name": v.get("name") or k, "first": v.get("offer_source") == "business_state", "status": v.get("status")}
                       for k, v in sorted(d["models"].items())],
            "versions": vers,
            "steps": STEPS, "fields": FIELDS, "card": c, "done": _done_pics(c, setup), "setup": setup, "market": mk, "building": mk is None,
            "inspo_pool": _pool_live(), "inspo": [dict(x, url=f"/api/models/v1/pic?model={mid}&kind=inspo:{x.get('code')}")
                                                for x in ((c.get("face") or {}).get("inspo") or []) if isinstance(x, dict)],   # studio-pics-1112
            "can_edit": person in M.PEOPLE and m.get("offer_source") != "business_state",
            "can_edit_persona": person in M.PEOPLE, "looks": _looks(), "hair_words": _hair_words(mid, m), "person": person}, 200


def _hair_words(mid: str, m: dict) -> str | None:
    """poswidget-1123: the hair words every prompt uses today (higgsfield_step.brand_core: persona hairstyle > her identity lock)."""
    try:
        import higgsfield_step as HS
        return str(HS.brand_core(None if m.get("offer_source") == "business_state" else mid).get("hair") or "") or None
    except Exception:  # noqa: BLE001
        return None


def _looks() -> dict:
    """personalooks-1123: what her Persona step picks from: outfits, US cues, hairstyles in the look store (active only)."""
    try:
        import reel_factory as RF
        rows = RF._lib()["entries"].values()
    except Exception:  # noqa: BLE001
        return {}
    out: dict = {"outfit": [], "us_item": [], "hair": []}
    for e in rows:
        f = e.get("family")
        if f in out and e.get("status") == "active":
            u = e.get("usr") or {}
            out[f].append({"id": e["id"], "tag": e.get("tag"), "description": e.get("description") or "",
                           "img": f"/api/brand-store/v1/image?id={e['id']}" if (e.get("image") or {}).get("path") else None,
                           "pending": e.get("image_status") == "pending", "uses": len(u.get("uses") or []), "us": u.get("avg_usr")})
    return out


def api_post(body: dict, person: str | None) -> tuple[dict, int]:
    import models as M
    if person not in M.PEOPLE:
        return {"ok": False, "error": "Only Vincent or Elle can change a model."}, 403
    mid = str(body.get("model") or "")
    d = M.load()
    m = d["models"].get(mid)
    if not m:
        return {"ok": False, "error": "No such model."}, 404
    if body.get("step") == "face_inspo":   # studio-pics-1112: pick / unpick one market picture as her face & body inspo
        if m.get("offer_source") == "business_state":
            return {"ok": False, "error": "The first model's face and body are set; they are not changed here."}, 400
        pool = _pool_live()
        handle, code, on = str(body.get("handle") or ""), str(body.get("code") or ""), bool(body.get("on"))
        try:
            w = plan_inspo(m.get("workshop") or {}, handle, code, on, pool, person, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        except ValueError as e:
            return {"ok": False, "error": str(e)}, 400
        kept = True
        if on:
            url = next((g["thumb"] for p in pool for g in p["grid"] if g["code"] == code), "")
            kept = _keep_copy(mid, code, url)
        M.save_model(mid, person, workshop=w)
        return {"ok": True, "note": ("Added to her inspos." if on else "Removed.") + ("" if kept else " (picture copy not saved; it shows while the link works)")}, 200
    mk = market() or _market_live()
    keys = {x["key"]: x["label"] for x in (mk or {}).get("desires") or []}
    ctx = None
    if body.get("step") == "persona":   # upbank-1125 Task 5.1: the persona version context (accounts, open tests, reads)
        try:
            import persona_reads as PRD
            m = PRD.with_reads(mid, m)
            ctx = persona_ctx(mid, body)
        except Exception as e:  # noqa: BLE001  never save a version without its checks
            return {"ok": False, "error": f"Could not check the persona version ({type(e).__name__}); nothing saved."}, 503
    try:
        f = plan_save(m, str(body.get("step") or ""), body.get("fields") or {}, keys, person,
                      datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), ctx=ctx)
        if ctx is not None and isinstance(f.get("workshop"), dict):   # reads live in state/persona_reads.json, not on the record
            f["workshop"]["persona_versions"] = [{k: v for k, v in e.items() if k not in ("progress", "expected", "outcome")}
                                                 for e in f["workshop"].get("persona_versions") or []]
        M.save_model(mid, person, **f)
    except PermissionError as e:
        return {"ok": False, "error": str(e)}, 403
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400
    if body.get("step") == "market":
        with _LOCK:
            _MEMO.pop("m", None)   # the "taken" marks follow at once
    return {"ok": True, "note": "Saved on her card."}, 200


def autopilot_swap(model_id: str, to_version: int, by: str = AUTOPILOT, why: str | None = None) -> str:
    """ap1128 Q: switch a model back to a look version Vincent ALREADY approved (builder K's Look verdict, core/autoloop._look_swap).

    Goes through the look picker's own save (plan_save -> plan_version -> _lookpick_checks with who = autopilot): refused unless
    picks_look is on, the look stage is auto, and version `to_version` is one Vincent saved that did not fail for her. Only the Reel
    look fields of that version (REEL_HALF: outfit, hair picture, hairstyle) are copied back; face, body and her profile half are
    never touched; a NEW look is never saved here (always Vincent's approval). The new version entry records swap_of, swap_by and
    swap_why. Safe twice: a model already on that look is not saved again. Raises PermissionError / ValueError on a refusal."""
    import models as M
    mid = str(model_id or "")
    m = (M.load().get("models") or {}).get(mid)
    if not m:
        raise ValueError(f"no such model {mid!r}")
    n = int(to_version)
    v = next((x for x in _vers(m.get("workshop") or {}) if x.get("n") == n), None)
    if not v:
        raise ValueError(f"{mid} has no look version {n}")
    target = {k: str((v.get("fields") or {}).get(k) or "") for k in REEL_HALF}
    now_p = dict((m.get("workshop") or {}).get("persona") or {})
    newest = (_vers(m.get("workshop") or {}) or [{}])[-1]
    if newest.get("swap_of") == n and all(str(now_p.get(k) or "") == target[k] for k in REEL_HALF):   # safe twice
        return f"{mid} is already switched back to the look of version {n}: nothing saved"
    try:
        import persona_reads as PRD
        m = PRD.with_reads(mid, m)
    except Exception:  # noqa: BLE001  never save a version without its checks (same as api_post)
        raise ValueError("could not read her persona versions; nothing saved")
    ctx = dict(persona_ctx(mid, {}), swap_to=n, swap_by=str(by or AUTOPILOT), swap_why=str(why or "")[:300] or None)
    f = plan_save(m, "persona", target, {}, AUTOPILOT, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), ctx=ctx)
    w = f.get("workshop") or {}
    if not (w.get("persona_versions") or [{}])[-1].get("swap_of") == n:
        raise PermissionError(f"the look picker did not record a switch back to version {n}; nothing saved")
    w["persona_versions"] = [{k: x for k, x in e.items() if k not in ("progress", "expected", "outcome")}
                             for e in w.get("persona_versions") or []]
    M.save_model(mid, str(by or AUTOPILOT), **f)
    return f"{mid} switched back to the look of version {n} (new version {w['persona_versions'][-1].get('n')}, by {by or AUTOPILOT})"


# ------------------------------------------------------------------ studio-pics-1112: face & body inspos from the market
import os as _os
INSPO_ROOT = Path(_os.environ.get("MODELS_INSPO_ROOT") or "/var/lib/story-images/inspo")   # NOT her refs folder: never read by a prompt
INSPO_MAX = 12
_CODE = re.compile(r"^[A-Za-z0-9_-]{5,24}$")


def inspo_pool(packs: list) -> list:
    """Pure: the watched creators' profile grids, the pictures a person can pick from."""
    out = []
    for p in packs or []:
        grid = [{"code": g.get("code"), "thumb": g.get("thumb")} for g in (p.get("grid") or [])
                if g.get("code") and g.get("thumb") and _CODE.match(str(g.get("code")))]
        if grid:
            c = p.get("creator") or {}
            out.append({"handle": p.get("handle"), "followers": c.get("followers"), "views": c.get("median_views"), "grid": grid[:12]})
    return out


def plan_inspo(w: dict, handle: str, code: str, on: bool, pool: list, who: str, now: str) -> dict:
    """Pure: her workshop record with one inspo picked (on) or unpicked (off). Raises ValueError with a plain reason."""
    code = str(code or "")
    if not _CODE.match(code):
        raise ValueError("That picture is not one of the market's posts.")
    w = dict(w or {})
    face = dict(w.get("face") or {})
    cur = [x for x in (face.get("inspo") or []) if isinstance(x, dict) and x.get("code") != code]
    if on:
        hit = next((g for p in pool for g in p["grid"] if g["code"] == code and str(p.get("handle")) == str(handle)), None)
        if not hit:
            raise ValueError("That picture is no longer in the market feed. Pick another.")
        if len(cur) >= INSPO_MAX:
            raise ValueError(f"She has {INSPO_MAX} inspos already. Remove one first.")
        cur.append({"handle": handle, "code": code, "by": who, "at": now})
    face["inspo"] = cur
    w["face"] = face
    w["by"], w["at"] = who, now
    return w


def inspo_file(model_id: str, code: str):
    if not _CODE.match(str(code or "")) or not re.match(r"^[A-Za-z0-9_-]{1,40}$", str(model_id or "")):
        return None
    return INSPO_ROOT / str(model_id) / f"{code}.jpg"


def _keep_copy(model_id: str, code: str, url: str) -> bool:
    """Save a copy of the picked picture (Instagram links expire). 15 s timeout, 8 MB cap, must open as a picture."""
    import io
    import urllib.request
    dest = inspo_file(model_id, code)
    if dest is None or not str(url or "").startswith("https://"):
        return False
    if dest.is_file():
        return True
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            return False
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        im.save(tmp, "JPEG", quality=88)
        _os.replace(tmp, dest)
        return True
    except Exception:  # noqa: BLE001  (the pick is kept; the screen falls back to the live link)
        return False


def _pool_build() -> list:
    try:
        import market_pack as MP
        return inspo_pool(MP.watched())
    except Exception:  # noqa: BLE001
        return []


_POOL: dict = {}   # poolcache-1124 (Vincent Nov 24 "the positioning took so long to load"): the inspo pool took ~4 s of the 7 s page read
_POOL_TTL = 600


def _pool_live() -> list:
    """The face/body inspo pool: served from memory at once; older than 10 min -> rebuilt in the background (stale shown meanwhile).
    Only the very first read after a restart waits for the build."""
    now = time.time()
    with _LOCK:
        hit = _POOL.get("p")
        busy = _POOL.get("busy")
        stale = not hit or now - hit[0] >= _POOL_TTL
        if hit and stale and not busy:
            _POOL["busy"] = True
    if hit is None:
        v = _pool_build()
        with _LOCK:
            _POOL["p"] = (time.time(), v)
        return v
    if stale and not busy:
        def _go():
            try:
                v = _pool_build()
                with _LOCK:
                    _POOL["p"] = (time.time(), v)
            finally:
                with _LOCK:
                    _POOL["busy"] = False
        threading.Thread(target=_go, daemon=True).start()
    return hit[1]


def _done_pics(c: dict, setup) -> dict:
    """studio-pics-1112: Face & body is done when her own pictures are uploaded (or she has inspos + hair words)."""
    d = done(c)
    pics_ok = all(s.get("ok") for s in ((setup or {}).get("steps") or []) if str(s.get("key", "")).startswith("pic:")) and bool((setup or {}).get("steps"))
    d["face"] = bool(d.get("face") or pics_ok or ((c.get("face") or {}).get("inspo") and (c.get("face") or {}).get("hair")))
    return d
