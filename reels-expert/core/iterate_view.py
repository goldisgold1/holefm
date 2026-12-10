"""iterate_view (Vincent Nov 26, mockup docs/mockups/warmap-iterate-v1 approved): the war map's iteration panel.

Shows ONLY when a model's step is due (pmf_ladder persona_ask: the POS gate failed -> change her Reel look, half "reel"), and where
she would move: look groups of girls with her build (face/body fixed), ranked by what one of our Reels would be worth there (median
views x our measured $ per 1M views) and growth (last 30 days vs the 30 before). Options worse than her current look are greyed, never
offered. Read-only, computed from files (sourcing.json, market_space.json, model_looks.json, conquest.json); Vincent only.
"""
from __future__ import annotations

import json
import os
import statistics as st
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
LADDER_HOOK = NOW_HOOK = None   # tests
BUILDS = {"petite": "Petite", "slim": "Slim", "athletic": "Athletic", "curvy": "Curvy", "plus": "Plus"}
COLOURS = ["blonde", "light_brown", "dark_brown", "black", "red", "dyed_other"]
COLOUR_WORD = {"Blonde": "blonde", "Light brown": "light_brown", "Dark brown": "dark_brown", "Black": "black", "Red": "red", "Dyed": "dyed_other"}
LENGTH_WORD = {"Short hair": "short", "Shoulder-length hair": "shoulder", "Long hair": "long"}
MIN_REELS = 6          # a look needs this many Reels in 30 days to be placed (GUESS)
MIN_PRIOR = 3          # growth needs this many Reels in the 30 days before, else None
WILD_MIN = 3           # same-build options needed before a wild card is offered


def _read(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


_read_real = _read


def _shared(name: str, default):
    """speed2-1203: a READ-ONLY shared parse (core/json_memo) of a big state file; a test's replaced _read is honoured."""
    if _read is not _read_real:
        return _read(name, default)
    try:
        try:
            from . import json_memo as _JM
        except ImportError:
            import json_memo as _JM
    except Exception:  # noqa: BLE001  any doubt = the old read
        return _read(name, default)
    return _JM.shared(STATE / name, default)


def _now() -> datetime:
    return NOW_HOOK() if NOW_HOOK else datetime.now(timezone.utc)


def _ladder() -> list:
    if LADDER_HOOK:
        return LADDER_HOOK()
    import pmf_ladder as PL
    d, _ = PL.api_get("Vincent")
    return d.get("models") or []


def _parts(name: str) -> dict:
    p = [x.strip() for x in str(name or "").split("·")]
    out = {"colour": None, "length": None, "build": None, "outfit": None}
    for x in p:
        if x in COLOUR_WORD:
            out["colour"] = COLOUR_WORD[x]
        elif x in LENGTH_WORD:
            out["length"] = LENGTH_WORD[x]
        elif x.lower() in BUILDS:
            out["build"] = x.lower()
        else:
            out["outfit"] = x
    return out


def _t(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def look_metrics() -> list:
    """Every live look group with enough Reels: what a Reel there is worth, growth, worth a month, girls, top girl's share, faces."""
    ms = _shared("market_space.json", {}) or {}   # speed2-1203: the three are only read here
    reels = (_shared("sourcing.json", {}) or {}).get("reels") or {}
    per = float(((_shared("conquest.json", {}) or {}).get("basis") or {}).get("net_per_1m_views_traced") or 0)
    now = _now(); c30, c60 = now - timedelta(days=30), now - timedelta(days=60)
    out = []
    for g, r in ((ms.get("look") or {}).get("groups") or {}).items():
        if r.get("status") != "live" or r.get("level") != "fine":
            continue
        mem = {str(h).lower() for h in r.get("members") or []}
        cur, prev, by, best = [], [], {}, {}
        for code, rr in reels.items():
            h = str((rr or {}).get("creator") or "").lower()
            t = _t(rr.get("posted_at"))
            if h not in mem or t is None or t < c60:
                continue
            v = float(rr.get("views") or 0)
            if t >= c30:
                cur.append(v); by[h] = by.get(h, 0) + v
                x = float(rr.get("x") or 0)   # her best Reel by outlier (a top-views first frame can be a black cut)
                if x >= best.get(h, (-1, ""))[0]:
                    best[h] = (x, code)
            else:
                prev.append(v)
        if len(cur) < MIN_REELS:
            continue
        v30, vp = sum(cur), sum(prev)
        top = sorted(by, key=by.get, reverse=True)
        out.append({"id": g, "look": r.get("name"), **_parts(r.get("name")),
                    "usd_reel": round(st.median(cur) / 1e6 * per, 2), "size": round(v30 / 1e6 * per),
                    "growth": (round((v30 - vp) / vp, 2) if len(prev) >= MIN_PRIOR and vp > 0 else None),
                    "girls": len(mem), "top_share": round(by[top[0]] / v30, 2) if v30 else 0,
                    "faces": [_frame(h, best[h][1]) for h in top[:3]]})
    return out


def _frame(h: str, code: str) -> str:
    """The first kept frame of her Reel that is not a near-empty cut (a black first frame is a tiny JPEG); falls back to frame 0."""
    root = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors") / h / "frames"
    for i in range(6):
        f = root / f"{code}_{i}.jpg"
        try:
            if f.stat().st_size >= 9000:
                return f"/frames/{h}/{code}_{i}.jpg"
        except OSError:
            continue
    return f"/frames/{h}/{code}_0.jpg"


def _her_look(model_id: str, looks: list) -> dict | None:
    codes = (((_read("model_looks.json", {}) or {}).get("models") or {}).get(model_id) or {}).get("codes") or {}
    build = str(codes.get("build") or "").lower()
    same = [l for l in looks if l["build"] == build]
    if not same:
        return None
    col = str(codes.get("hair_colour") or "")
    def score(l):
        s = 2 if l["length"] == codes.get("hair_length") else 0
        if col in COLOURS and l["colour"] in COLOURS:
            s += 1.5 - 0.5 * abs(COLOURS.index(col) - COLOURS.index(l["colour"]))
        return s
    return max(same, key=score)


def _guarded(mid: str, cands: list) -> tuple:
    """(kept, held_out): looks.guard on all five fixed traits against her stored traits; held_out carries the reasons."""
    import looks as LK
    her_fx = LK.her_fixed(mid, _read("model_looks.json", {}) or {})
    groups = ((_read("market_space.json", {}) or {}).get("look") or {}).get("groups") or {}
    mem = {g: (groups.get(g) or {}).get("members") or [] for g in (l["id"] for l in cands)}
    tops = LK.creator_tops({h for ms in mem.values() for h in ms}) if cands else {}
    kept, out = [], []
    for l in cands:
        why = LK.guard(her_fx, LK.group_fixed(mem.get(l["id"]), tops))
        if why:
            out.append({"id": l["id"], "look": l["look"], "why": why})
        else:
            kept.append(l)
    return kept, out


def _rank(l: dict) -> float:
    return l["usd_reel"] * (1 + max(0.0, min(2.0, l["growth"] or 0.0)))


def model_view(m: dict, looks: list, preview: bool = False) -> dict | None:
    ask = m.get("persona_ask") or {}
    half = ask.get("half") or ("reel" if preview else None)
    if half != "reel":
        return None     # profile half: needs profile data (Apify); added when it exists
    her = _her_look(m.get("id"), looks)
    if not her:
        return None
    same = [l for l in looks if l["build"] == her["build"] and l["id"] != her["id"]]
    kept, held_out = _guarded(m.get("id"), same)   # ap1128 6.3: every fixed trait, not build only
    better = sorted([l for l in kept if l["usd_reel"] >= her["usd_reel"]], key=_rank, reverse=True)
    gates = (m.get("fit") or {}).get("gates") or []
    return {"model": m.get("id"), "name": m.get("name"), "preview": bool(preview and not ask), "half": "reel",
            "variable": "outfit + hair", "held": ["Face", "Body", "Desire", "Clusters"], "her": her,
            "moves": better[:2], "worse": [l for l in same if l["usd_reel"] < her["usd_reel"]],
            "wild": (better[2] if len(better) >= WILD_MIN else {"why": f"not enough looks yet: {len(kept)} of {len(same)} same-build looks keep all her fixed traits"}),
            "held_out": held_out,
            "other": [{"look": l["look"], "usd_reel": l["usd_reel"], "growth": l["growth"], "size": l["size"]} for l in looks if l["build"] != her["build"]],
            "locked": [{"key": g.get("key"), "name": g.get("name") or g.get("key")} for g in gates if g.get("state") == "locked" and g.get("key") in ("profile", "desire")],
            "cost": "alternating arm on main posting", "kill": "no gain in profile visits per reach while US share holds"}


def view(person: str | None, q: dict) -> dict:
    if person != "Vincent":
        return {"models": [], "why": "Vincent only"}
    preview = str((q.get("preview") or [""])[0]) == "1"
    looks = look_metrics()
    out = []
    for m in _ladder():
        v = model_view(m, looks, preview=preview)
        if v:
            out.append(v)
    return {"models": out, "at": _now().isoformat()}


# ------------------------------------------------------------------ ap1128 Task 6.3: the look proposal (guarded, mapped, never applied)
# proposal(model) -> what the sourcing machine would propose for her next outfit + hair:
#   every live look group is guarded on all five fixed traits (looks.guard); a look or persona version that failed for THIS model
#   is never proposed again (state/our_proof.json, per model); worse than her look now = not offered (as the war map greys it);
#   two near options (fewest outfit / hair changes) + one wild option when WILD_MIN looks pass, else "not enough looks yet";
#   each option maps to USR look store ids (state/look_library.json, call-only read); a missing item = a COO request;
#   one owner card (problems.log owner ceo, kind decision) "Default: keep as is (hold)": a NEW look is never applied.
#   A switch back to a look Vincent already approved is planned (swap) only when autopilot_scope says the look stage is auto.
# run(model, dry) writes only when picks_look is on (upstream_switches; missing = off) and the look scope is not manual, and the
# card only when every option's pictures resolve on disk. It never saves a persona version (market_workshop, Vincent's action).
LIB_HOOK = MODELS_HOOK = LOG_HOOK = SWITCH_HOOK = MODE_HOOK = None   # tests
DEFAULT_DAYS = 3        # the card's default date: today + 3 days (GUESS)
RAISED_BY = "Sourcing machine"
OUTFIT_WORDS = {   # GUESS: the look store has no outfit-style field; an entry's own "style" wins over these words
    "casual": r"t-?shirt|\btee\b|jersey|jeans|denim|shorts|hoodie|sweater|sweatshirt|\btop\b|sneakers|knit|crop",
    "gym": r"\bgym\b|sports? bra|leggings|workout|yoga|activewear",
    "dressy": r"\bdress\b|gown|heels|satin|going[- ]out|skirt|cocktail",
    "swimwear": r"bikini|swim",
    "lounge": r"pajama|pyjama|loungewear|\brobe\b|camisole|\blounge\b|sleepwear",
    "costume": r"costume|cosplay|uniform",
}
HAIR_COLOUR_WORDS = {"blonde": r"blonde?", "light_brown": r"light[- ]brown", "dark_brown": r"dark[- ]brown|brunette",
                     "black": r"\bblack\b", "red": r"\bred\b|ginger|auburn", "dyed_other": r"\bpink\b|\bblue\b|purple|dyed"}
HAIR_LENGTH_WORDS = {"short": r"\bshort\b|\bbob\b|pixie", "shoulder": r"shoulder", "long": r"\blong\b"}


def _lib() -> dict:
    if LIB_HOOK:
        return LIB_HOOK()
    try:   # the USR look store (core/reel_factory owns it; read only)
        d = json.loads((ROOT / "state" / "look_library.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return (d or {}).get("entries") or {}


def _models_doc() -> dict:
    if MODELS_HOOK:
        return MODELS_HOOK()
    try:
        return json.loads((ROOT / "state" / "models.json").read_text(encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        return {}


def _switch(name: str) -> bool:
    if SWITCH_HOOK:
        return bool(SWITCH_HOOK(name))
    try:
        import upstream_switches as US
        return bool(US.on(name))
    except Exception:  # noqa: BLE001  unreadable or missing switch = off
        return False


def _look_mode(mid: str) -> str:
    if MODE_HOOK:
        return MODE_HOOK(mid)
    try:
        import autopilot_scope as AS
        return AS.mode_for(mid, "look")
    except Exception:  # noqa: BLE001  unknown = manual
        return "manual"


def _style_of(e: dict) -> str | None:
    import re
    if e.get("style") in OUTFIT_WORDS:
        return e["style"]
    text = f"{e.get('tag') or ''} {e.get('description') or ''}".lower()
    hits = {k: len(re.findall(rx, text)) for k, rx in OUTFIT_WORDS.items()}
    best = max(hits.values()) if hits else 0
    top = [k for k, v in hits.items() if v == best]
    return top[0] if best and len(top) == 1 else None


def to_library(pick: dict, her_levers: dict, lib: dict | None = None) -> dict:
    """A look pick -> USR look store ids: outfit (by style) and hair (colour + length), active entries only. A lever the pick does not
    change needs no item; a changed lever with no item is listed in 'missing' (the caller asks the COO; never skipped silently)."""
    import re
    lib = lib if lib is not None else _lib()
    act = [e for e in lib.values() if isinstance(e, dict) and e.get("status") == "active"]
    out = {"outfit": None, "hair": None, "missing": []}
    style = str(pick.get("outfit") or "").lower() or None
    if style:
        hit = sorted((e for e in act if e.get("family") == "outfit" and _style_of(e) == style),
                     key=lambda e: len(((e.get("usr") or {}).get("uses") or [])))
        out["outfit"] = hit[0]["id"] if hit else None
        if not hit:
            out["missing"].append("outfit")
    col, ln = pick.get("colour"), pick.get("length")
    if (col, ln) != (her_levers.get("hair_colour"), her_levers.get("hair_length")) and col and ln:
        def ok(e):
            t = f"{e.get('tag') or ''} {e.get('description') or ''}".lower()
            return re.search(HAIR_COLOUR_WORDS.get(col, "^$"), t) and re.search(HAIR_LENGTH_WORDS.get(ln, "^$"), t)
        hit = [e for e in act if e.get("family") == "hair" and ok(e)]
        out["hair"] = hit[0]["id"] if hit else None
        if not hit:
            out["missing"].append("hair")
    return out


def _failed(mid: str) -> tuple:
    """(look groups, persona versions) that failed for THIS model only (our_proof.json; a fail is never global)."""
    m = ((_read("our_proof.json", {}) or {}).get("models") or {}).get(mid) or {}
    bad = lambda d: {str(k) for k, v in (d or {}).items() if isinstance(v, dict) and int(v.get("failed") or 0) > int(v.get("passed") or 0)}  # noqa: E731
    looks, pers = bad(m.get("looks")), bad(m.get("personas"))
    pers |= {k[1:] for k, v in _verdicts(mid, "persona").items() if v == "fail" and str(k).startswith("v")}   # ap1129 FX1
    for v in ((_models_doc().get(mid) or {}).get("workshop") or {}).get("persona_versions") or []:
        g = (v.get("look_pick") or {}).get("group") if isinstance(v, dict) else None
        if g and str(v.get("n")) in pers:
            looks.add(str(g))
    return looks, pers


def _pic_ok(url: str) -> bool:
    try:
        h, f = str(url).split("/frames/", 1)[1].split("/", 1)
        p = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors") / h / "frames" / f
        return p.is_file() and p.stat().st_size > 0
    except (IndexError, ValueError, OSError):
        return False


def _changes(her_lv: dict, l: dict) -> list:
    out = []
    if (l.get("outfit") or "").lower() != str(her_lv.get("outfit") or "").lower():
        out.append(("outfit", her_lv.get("outfit"), (l.get("outfit") or "").lower()))
    if l.get("colour") != her_lv.get("hair_colour"):
        out.append(("hair colour", her_lv.get("hair_colour"), l.get("colour")))
    if l.get("length") != her_lv.get("hair_length"):
        out.append(("hair length", her_lv.get("hair_length"), l.get("length")))
    return out


def _word(v) -> str:
    return str(v or "?").replace("_", " ")


def proposal(mid: str, dry: bool = True, current_version: int | None = None) -> dict:
    """Read-only. What the machine would propose for this model's next outfit + hair (see the block comment above)."""
    import looks as LK
    rec = _models_doc().get(mid) or {}
    name = rec.get("name") or mid
    looks = look_metrics()
    doc = _read("model_looks.json", {}) or {}
    her_fx = LK.her_fixed(mid, doc)
    codes = (((doc.get("models") or {}).get(mid) or {}).get("codes") or {})
    her = _her_look(mid, looks)
    her_lv = {"hair_colour": codes.get("hair_colour"), "hair_length": codes.get("hair_length"),
              "outfit": (her or {}).get("outfit", "").lower() if her else None}
    groups = ((_read("market_space.json", {}) or {}).get("look") or {}).get("groups") or {}
    members = {g: r.get("members") or [] for g, r in groups.items()}
    tops = LK.creator_tops({h for ms in members.values() for h in ms})
    f_looks, f_pers = _failed(mid)
    passing, dropped = [], []
    for l in looks:
        if her and l["id"] == her["id"]:
            continue
        fx = LK.group_fixed(members.get(l["id"]), tops)
        why = LK.guard(her_fx, fx)
        if l["id"] in f_looks:
            why.append(f"this look failed for {name} before (never repeated)")
        if her and l["usd_reel"] < her["usd_reel"]:
            why.append("worth less per Reel than her look now")
        ch = _changes(her_lv, l)
        if not ch:
            why.append("same outfit and hair as now")
        row = {"id": l["id"], "look": l["look"], "fixed": {k: fx.get(k) for k in LK.FIXED}}
        if why:
            dropped.append(dict(row, why=why))
        else:
            passing.append(dict(row, l=l, changes=ch))
    passing.sort(key=lambda o: (len(o["changes"]), -_rank(o["l"])))
    near = passing[:2]
    rest = sorted(passing[2:], key=lambda o: (-len(o["changes"]), -_rank(o["l"])))
    wild = rest[:1] if len(passing) >= WILD_MIN else []
    wild_note = None if wild else f"not enough looks yet: {len(passing)} look(s) keep all her fixed traits (a wild option needs {WILD_MIN})"
    lib = _lib()
    options, requests = [], []
    for kind, o in [("near", o) for o in near] + [("wild", o) for o in wild]:
        l = o["l"]
        libmap = to_library(l, her_lv, lib)
        pics = [p for p in l.get("faces") or [] if _pic_ok(p)]
        options.append({"kind": kind, "id": o["id"], "look": o["look"], "fixed": o["fixed"], "library": libmap,
                        "changes": [{"what": w, "from": a, "to": b} for w, a, b in o["changes"]], "pics": pics,
                        "pics_all": len(pics) == len(l.get("faces") or []) and bool(pics)})
        for miss in libmap["missing"]:
            item = f"a {(l.get('outfit') or '').lower()} outfit" if miss == "outfit" else \
                f"a hairstyle picture: {_word(l.get('colour'))}, {_word(l.get('length'))} hair"
            requests.append({"owner": "coo", "kind": "other", "key": f"lookreq-{mid}-{miss}-{(l.get('outfit') or '').lower() if miss == 'outfit' else str(l.get('colour')) + '-' + str(l.get('length'))}",
                             "title": f"{name}: add {item} to the USR look store",
                             "details": (f"Working on: the sourcing machine's next look for {name} (outfit and hair only; her face and body stay).\n"
                                         f"Why: the look store has no {('outfit of this style' if miss == 'outfit' else 'hairstyle picture like this')}, "
                                         "so this look cannot be made into a Reel yet.\nAdd one clear picture to the USR look store."),
                             "asks_for": ["Added it", "Cannot find one"], "recommendation": "Add one picture"})
    seen = set()
    requests = [r for r in requests if not (r["key"] in seen or seen.add(r["key"]))]
    pics_ok = bool(options) and all(o["pics_all"] for o in options)
    card = _card(mid, name, her_fx, options, wild_note) if options else None
    swap = None
    vers = [v for v in ((rec.get("workshop") or {}).get("persona_versions") or []) if isinstance(v, dict)]
    cur = current_version if current_version is not None else (vers[-1].get("n") if vers else None)
    if cur is not None and str(cur) in f_pers and _look_mode(mid) == "auto":
        ok = [v for v in vers if v.get("by") == "Vincent" and v.get("n") != cur and str(v.get("n")) not in f_pers
              and v.get("half") in ("first", "reel") and str((v.get("look_pick") or {}).get("group") or "") not in f_looks]
        if ok:
            v = ok[-1]
            swap = {"to_version": v.get("n"), "from_version": cur, "fields": {k: (v.get("fields") or {}).get(k) for k in ("wardrobe", "hair_ref", "hairstyle")},
                    "why": f"version {cur} failed for {name}; version {v.get('n')} is a look Vincent already approved"}
    return {"model": mid, "name": name, "dry": dry, "her_fixed": her_fx, "her": {k: (her or {}).get(k) for k in ("id", "look")} if her else None,
            "her_levers": her_lv, "options": options, "wild_note": wild_note, "dropped": dropped, "requests": requests,
            "pics_ok": pics_ok, "card": card, "swap": swap, "action": "propose", "applied": False,
            "failed": {"looks": sorted(f_looks), "personas": sorted(f_pers)},
            # ap1128 I: every look that passes, best first (the one-thing pickers below take single changes from these)
            "ranked": [{"id": o["id"], "look": o["look"], "changes": o["changes"], "outfit": (o["l"].get("outfit") or "").lower() or None,
                        "colour": o["l"].get("colour"), "length": o["l"].get("length"), "faces": o["l"].get("faces") or []}
                       for o in sorted(passing, key=lambda o: -_rank(o["l"]))]}


def _card(mid: str, name: str, her_fx: dict, options: list, wild_note) -> dict:
    import hashlib
    today = _now().date()
    due = (today + timedelta(days=DEFAULT_DAYS)).isoformat()
    lines = []
    labels = []
    for i, o in enumerate(options, 1):
        what = "; ".join(f"{c['what']} {_word(c['from'])} -> {_word(c['to'])}" for c in o["changes"])
        lab = f"{'Near' if o['kind'] == 'near' else 'Wild'} {i}: {o['look']}"
        labels.append(lab[:150])
        lines.append(f"{lab} ({what}). Pictures: {' '.join(o['pics'])}")
    if wild_note:
        lines.append("Wild option: " + wild_note)
    fx = ", ".join(f"{k.replace('_', ' ')} {_word(v)}" for k, v in her_fx.items())
    details = "\n".join([f"Working on: {name}'s next Reel look (outfit + hair), proposed by the sourcing machine.",
                         f"Why: her look test is due; these looks keep her fixed traits ({fx}). Her face, body, ethnic look and age band stay hers; only outfit and hair change.",
                         *lines,
                         "Bottleneck: S9 positioning (her Reel look).",
                         "Moves: profile visits per reach on her Reel-look test (read before the next change).",
                         "Your approval saves the new persona version; nothing changes until you save it.",
                         f"Default: keep as is (hold) by {due}"])
    key = "lookpick-" + mid + "-" + hashlib.sha1("|".join(o["id"] for o in options).encode()).hexdigest()[:10]
    return {"title": f"{name}: a new outfit + hair to test? (keep as is by default)", "owner": "ceo", "raised_by": RAISED_BY,
            "kind": "decision", "details": details, "asks_for": labels[:5] + ["Keep as is (hold)"],
            "recommendation": "Keep as is (hold) unless one of these pictures looks like her; then save it as her next persona version.",
            "severity": "normal", "due": due, "key": key}


def _log(**k):
    if LOG_HOOK:
        return LOG_HOOK(**k)
    import problems as P
    return P.log(**k, merge="exact") if k.get("key") else P.log(**k)   # ap1129 FX1: a keyed card is its own decision (no look-alike merge)


def run(mid: str, dry: bool = True) -> dict:
    """One pass for one model. Writes at most one owner card and its COO requests; never a persona version, never twice (keys)."""
    pr = proposal(mid, dry=dry)
    if rule_live(PERSONA_RULE):   # ap1128 I: R-PERSONA-ONE in force -> the one-thing card (or no card), never the 2 near + 1 wild card
        pp = persona_pick(mid)
        pa = (pp.get("action") or {}).get("proposal")
        pr = dict(pr, card=(None if not pa else {"title": pa["title"], "owner": "ceo", "raised_by": RAISED_BY, "kind": "decision",
                                                 "details": pa["details"] + f"\nDefault: keep as is (hold) by {(_now().date() + timedelta(days=DEFAULT_DAYS)).isoformat()}",
                                                 "asks_for": [pa["option"], "Keep as is (hold)"], "recommendation": "Keep as is (hold) unless the picture looks like her",
                                                 "severity": "normal", "due": (_now().date() + timedelta(days=DEFAULT_DAYS)).isoformat(), "key": pa["key"]}),
                  pics_ok=bool(pa) and (pp.get("verdict") == "face_and_body" or bool((pp.get("option") or {}).get("pics"))), persona_one=pp)
    out = {"model": mid, "dry": dry, "card": None, "requests": [], "why": "", "proposal": pr}
    if dry:
        out["why"] = "dry pass: nothing written"
        return out
    if not _switch("picks_look"):
        out["why"] = "picks_look is off (or not there yet): nothing written"
        return out
    mode = _look_mode(mid)
    if mode == "manual":
        out["why"] = "the look stage is manual for this model: nothing written"
        return out
    if not pr["card"]:
        out["why"] = "no look keeps all her fixed traits: no card"
        return out
    if not pr["pics_ok"]:
        out["why"] = "a picture of an option does not resolve on disk: no card"
        return out
    out["card"] = _log(**pr["card"])
    out["requests"] = [_log(**{k: r[k] for k in ("title", "owner", "kind", "details", "asks_for", "recommendation", "key")},
                            raised_by=RAISED_BY) for r in pr["requests"]]
    out["why"] = f"one owner card and {len(out['requests'])} COO request(s) (scope {mode})"
    return out


# ------------------------------------------------------------------ ap1128 I: the one-thing pickers (R-PERSONA-ONE, R-PROFILE-ONE, R-SUBS-LEVERS)
# What the machine proposes to change when a test step fails. Each rule is read from the rule table exactly like autoloop._table_rule
# (in force = in state/rules_of_record.json "rules"; a pending proposal never counts; unreadable = not in force) and, until it is in
# force, the picker answers the old way. Read-only: a pick returns an action in autoloop's own shapes ("proposal" = one card for
# Vincent, default keep as is; "coo_item" = one item for Elle with no positioning or money numbers). record(pick) is the only writer:
# state/iteration_tries.json (this module only), one row per verdict key, so a pick recorded twice is recorded once.
# No valid option = option None + no_option (the plain reason), never an invented one.
RULE_HOOK = PS_HOOK = ACCOUNTS_HOOK = None   # tests
CAROUSEL_TESTS_HOOK = None                     # tests (ap1128 G): the carousel Tests instead of campaigns.json
PERSONA_RULE, PROFILE_RULE, SUBS_RULE = "R-PERSONA-ONE", "R-PROFILE-ONE", "R-SUBS-LEVERS"
GRID_RULE = "R-GRID-TRY"                       # ap1128 G: the grid part is a whole-grid try once this rule is in force
MAX_PERSONA_TRIES = 3                          # R-PERSONA-ONE: "Maximum 3 persona tries"
STACKED_PARTS = ("profile picture", "wallpaper", "feed")   # R-SUBS-LEVERS step 2, one part per try, in this order
PROFILE_ORDER = ("grid", "highlights", "bio", "avatar", "Stories", "pinned")   # R-PROFILE-ONE words; its own text wins when readable
PROFILE_ITEM = {"grid": ("grid",), "highlights": ("highlights",), "bio": ("bio", "bio_cta"), "avatar": ("avatar",),
                "stories": ("stories",), "pinned": ("pinned",)}   # part -> core/profile_setup ITEMS keys (the live version)
TRIES = "iteration_tries.json"


def _rule(rule_id: str) -> dict | None:
    if RULE_HOOK:
        return RULE_HOOK(rule_id)
    try:
        import rules_of_record as RR
        t = RR.load() or {}
    except Exception:  # noqa: BLE001  unreadable table = not in force = the old way
        return None
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def rule_live(rule_id: str) -> bool:
    """True only while the rule is in force in the rule table (the same read as autoloop._table_rule / autopost.post_cap)."""
    return _rule(rule_id) is not None


def _tries_doc() -> dict:
    d = _read(TRIES, {}) or {}
    return d if isinstance(d.get("tries"), list) else {"tries": []}


def _recorded(mid: str, step: str) -> list:
    return [t for t in _tries_doc()["tries"] if isinstance(t, dict) and t.get("model") == mid and t.get("step") == step]


def _tries_lock():
    """ap1129 TR: one writer at a time for state/iteration_tries.json. record(), close_try() and mark_grid_live() each read the file,
    change it and write it back (atomic replace); two writers at once could each read the old file and the later write dropped the
    other's row. They now hold an exclusive lock on state/.iteration_tries.lock for the read-change-write (the repo's flock pattern;
    the lock file is opened 0666 so the hourly root run and the admin dashboard can both take it)."""
    import contextlib
    import fcntl

    @contextlib.contextmanager
    def _held():
        STATE.mkdir(parents=True, exist_ok=True)
        p = STATE / ".iteration_tries.lock"
        fd = os.open(str(p), os.O_CREAT | os.O_RDWR, 0o666)
        try:
            os.chmod(str(p), 0o666)
        except OSError:
            pass
        with os.fdopen(fd, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
    return _held()


def record(pk: dict) -> dict:
    """Record one pick's try (model, step, try number, the ONE thing changed, the live version of each part). Writes only for a
    rule-live pick that names a change or a verdict; the same verdict key twice = one row ({"again": True}). Under the tries lock."""
    with _tries_lock():
        return _record(pk)


def _record(pk: dict) -> dict:
    """Record one pick's try (model, step, try number, the ONE thing changed, the live version of each part). Writes only for a
    rule-live pick that names a change or a verdict; the same verdict key twice = one row ({"again": True})."""
    if not isinstance(pk, dict) or not pk.get("rule_live") or not (pk.get("option") or pk.get("verdict") == "face_and_body"):
        return {"written": False, "why": "nothing to record (old way, or no option)"}
    key = f"{pk.get('model')}:{pk.get('step')}:{pk.get('verdict_key') or pk.get('try_n')}"
    doc = _tries_doc()
    if any(t.get("key") == key for t in doc["tries"]):
        return {"written": False, "again": True, "key": key}
    row = {"key": key, "model": pk.get("model"), "step": pk.get("step"), "rule": pk.get("rule"), "try_n": pk.get("try_n"),
           "verdict": pk.get("verdict"), "change": pk.get("change"), "part": pk.get("part"), "live_version": pk.get("live_version"),
           "verdict_key": pk.get("verdict_key"), "at": _now().strftime("%Y-%m-%dT%H:%M:%SZ")}
    if isinstance(pk.get("grid_try"), dict):   # ap1128 G: the grid try's sentence, its 6 picks and the grid as it was before
        g = pk["grid_try"]
        row["grid_try"] = {**{k: g.get(k) for k in ("sentence", "from", "picks", "side", "grid_before", "accounts")},
                           "live_from": None, "judged": None}
    doc["tries"].append(row)
    _write_tries(doc)
    return {"written": True, "key": key}


# ---- try verdicts (ap1129 FX1): the ONE record of "this try passed / failed", in this module's own file
# The judge (autoloop's hourly run: look / profile / subs verdicts) writes each pass or fail here through close_try(); the pickers
# read it back (a persona try is closed by its look verdict; a grid try by a profile verdict on a window from its live day). Before
# this, a look verdict lived only in autoloop's done list and our_proof.json (which nothing fills for look tries), so try 2 stayed
# "still being judged" for ever. our_proof.json is still read as well (results written there by hand or by its owner count too).
VERDICT_STEP = {"look": "persona", "persona": "persona", "profile": "profile", "subs": "subs"}


def close_try(model_id: str, stage: str, verdict_key: str | None, verdict: str, version=None, by: str = "autoloop") -> dict:
    """close_try under the tries lock (ap1129 TR)."""
    with _tries_lock():
        return _close_try(model_id, stage, verdict_key, verdict, version, by)


def _close_try(model_id: str, stage: str, verdict_key: str | None, verdict: str, version=None, by: str = "autoloop") -> dict:
    """Record the judge's verdict on one try (once per model + step + verdict key; the first verdict stays). Writes only while the
    step's own rule is in force (the old way writes nothing)."""
    step = VERDICT_STEP.get(str(stage or "").lower())
    if not step or verdict not in ("pass", "fail") or not verdict_key or not model_id:
        return {"written": False, "why": "not a pass or fail verdict on a picker step"}
    if not rule_live({"persona": PERSONA_RULE, "profile": PROFILE_RULE, "subs": SUBS_RULE}[step]):
        return {"written": False, "why": "the step's rule is not in force (old way)"}
    key = f"{model_id}:{step}:{verdict_key}"
    doc = _tries_doc()
    vs = doc.get("verdicts") if isinstance(doc.get("verdicts"), dict) else {}
    if key in vs:
        return {"written": False, "again": True, "key": key, "verdict": (vs[key] or {}).get("verdict")}
    vs[key] = {"model": model_id, "step": step, "verdict_key": verdict_key, "verdict": verdict, "version": version, "by": by,
               "at": _now().strftime("%Y-%m-%dT%H:%M:%SZ")}
    doc["verdicts"] = vs
    _write_tries(doc)
    return {"written": True, "key": key}


def _verdicts(mid: str, step: str) -> dict:
    """{verdict key: "pass" | "fail"} of this model's step, from close_try's record."""
    vs = _tries_doc().get("verdicts")
    return {str(v.get("verdict_key")): v.get("verdict") for v in (vs.values() if isinstance(vs, dict) else [])
            if isinstance(v, dict) and v.get("model") == mid and v.get("step") == step}


def _write_tries(doc: dict) -> None:
    import tempfile
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".it-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / TRIES)


def _card_action(key: str, title: str, option: str, details: str, summary: str) -> dict:
    return {"kind": "proposal", "always_proposal": True, "summary": summary,
            "proposal": {"key": key, "title": title, "option": option, "details": details}}


def _new_model_action(mid: str, name: str, why: str) -> dict:
    return _card_action(f"pick-newmodel-{mid}", f"{name}: start a new model? (keep as is by default)",
                        "Start a new model (a new face and body; she stays as she is)",
                        (f"{why} Face and body never change on a live model, so the next lever is a new model. This card only "
                         f"asks; no model is created until you start one."),
                        f"propose to Vincent: a new model instead of {name} (face and body)")


def stuck_action(pk: dict) -> dict | None:
    """ap1129 FX1: a failed step whose picker has no option is not a silent dead end. A wait with its own clock (an open try still
    being judged, a grid try held still: waiting=True) stays a plain no_option. Any other no option = ONE card for Vincent per
    model + step + part + verdict (keyed: the hourly run asks once, never once an hour), default keep as is; nothing moves by
    itself (skipping a part of the rule's order, or a new model, is his call)."""
    if not isinstance(pk, dict) or not pk.get("rule_live") or pk.get("action") or not pk.get("no_option") or pk.get("waiting"):
        return None
    mid, step = pk.get("model"), pk.get("step")
    if not mid or step not in ("persona", "profile", "subs"):
        return None   # a pick that does not say whose step it is cannot be named on a card (no card with a half-blank key)
    name = pk.get("name") or (_models_doc().get(mid) or {}).get("name") or mid
    part = pk.get("part")
    what = {"persona": "her persona (outfit / hair) tries", "subs": "her subs ladder (Stacked page)"}.get(step) \
        or (f"her profile {part}" if part else "her profile")
    nxt = ""
    order = pk.get("order") or []
    if step == "profile" and part in order and order.index(part) + 1 < len(order):
        nxt = f" The next part in the order would be the {order[order.index(part) + 1]}; the machine does not skip a part by itself."
    tag = str(part or "next").replace(" ", "")
    return _card_action(f"pick-stuck-{mid}-{step}-{tag}-{pk.get('verdict_key') or 'now'}",
                        f"{name}: {what} has no next change (keep as is by default)",
                        "Decide what changes next (in your own words)",
                        (f"The step failed, but the machine has no change it may make: {pk['no_option']}.{nxt} It keeps checking every hour "
                         f"and makes the change by itself as soon as one is possible. Until you decide, nothing else changes."),
                        f"tell Vincent once: {what} has no option ({str(pk['no_option'])[:120]})")


# ---- persona (R-PERSONA-ONE)

def _persona_tries(mid: str, vers: list, current_version=None) -> list:
    """Her persona tries (Reel-look versions after the first), each with the ONE thing it changed (outfit / hair / outfit+hair for an
    old two-thing try) and its result from our_proof (per model). current_version = the version a verdict just failed."""
    m = ((_read("our_proof.json", {}) or {}).get("models") or {}).get(mid) or {}
    pers = m.get("personas") or {}
    judged = _verdicts(mid, "persona")   # ap1129 FX1: the judge's own verdicts on each look try (close_try)
    try:   # carousel2-1202 C-VD06: a look try closed as NO RESULT (no readings for 7 days) is not one of her tries (R-NORESULT)
        import persona_reads as _PR
        void = _PR.no_result_closed(mid)
    except Exception:  # noqa: BLE001 - unreadable = nothing voided (as before)
        void = set()
    groups = ((_read("market_space.json", {}) or {}).get("look") or {}).get("groups") or {}
    out, prev = [], None
    for v in sorted((v for v in vers if isinstance(v, dict) and v.get("half") in ("first", "reel")), key=lambda v: int(v.get("n") or 0)):
        if v.get("half") == "reel" and prev is not None and str(v.get("n")) in void:
            continue                                 # C-VD06: voided, not a try; the version before stays the comparison
        if v.get("half") == "reel" and prev is not None:
            f, pf = v.get("fields") or {}, prev.get("fields") or {}
            what = [w for w, ks in (("outfit", ("wardrobe",)), ("hair", ("hair_ref", "hairstyle"))) if any(f.get(k) != pf.get(k) for k in ks)]
            p = _parts((groups.get(str((v.get("look_pick") or {}).get("group") or "")) or {}).get("name"))
            r = pers.get(str(v.get("n"))) or {}
            jv = judged.get(f"v{v.get('n')}")
            failed = (int(r.get("failed") or 0) > int(r.get("passed") or 0) or jv == "fail"
                      or (current_version is not None and str(v.get("n")) == str(current_version)))
            passed = not failed and (int(r.get("passed") or 0) > int(r.get("failed") or 0) or jv == "pass")
            changed = "+".join(what) or "nothing"
            to = (p.get("outfit") or "").lower() if changed == "outfit" else (f"{_word(p.get('colour'))}, {_word(p.get('length'))}" if changed == "hair" else None)
            out.append({"n": v.get("n"), "changed": changed, "to": to, "group": (v.get("look_pick") or {}).get("group"),
                        "failed": failed, "passed": passed, "open": not failed and not passed})
        prev = v
    return out


def persona_pick(mid: str, current_version=None, verdict_key: str | None = None, miss: str | None = "near") -> dict:
    """R-PERSONA-ONE: the next persona try changes ONE thing. Old way (rule not in force) = proposal() unchanged.
    miss = the size of the last miss from the verdict ("near" / "clear"; unknown = "near"): near -> the closest better look (fewest
    outfit / hair differences, as the war map's near options), clear -> the furthest one (most differences, as its wild option)."""
    miss = "clear" if str(miss or "").lower() == "clear" else "near"
    pr = proposal(mid, dry=True, current_version=current_version)
    base = {"model": mid, "step": "persona", "rule": PERSONA_RULE, "verdict_key": verdict_key, "applied": False}
    if not rule_live(PERSONA_RULE):
        return {**base, "rule_live": False, "old_way": True, "proposal": pr, "card": pr.get("card"), "option": None}
    name = pr.get("name") or mid
    rec = _models_doc().get(mid) or {}
    tries = _persona_tries(mid, (rec.get("workshop") or {}).get("persona_versions") or [], current_version)
    out = {**base, "rule_live": True, "old_way": False, "name": name, "max_tries": MAX_PERSONA_TRIES, "tries": tries,
           "try_n": len(tries) + 1, "miss": miss, "option": None, "change": None, "action": None, "verdict": None, "no_option": None,
           "hair_matters": None}
    if len(tries) >= MAX_PERSONA_TRIES and all(t["failed"] for t in tries[-MAX_PERSONA_TRIES:]) or sum(t["failed"] for t in tries) >= MAX_PERSONA_TRIES:
        out.update(verdict="face_and_body", try_n=None,
                   action=_new_model_action(mid, name, f"{name}'s {MAX_PERSONA_TRIES} persona tries (outfit / hair) did not pass."))
        return out
    if len(tries) >= MAX_PERSONA_TRIES:
        out.update(try_n=None, no_option=f"all {MAX_PERSONA_TRIES} persona tries are used and not all failed: Vincent decides")
        return out
    if any(t["open"] for t in tries):
        t = next(t for t in tries if t["open"])
        out.update(try_n=None, waiting=True, no_option=f"persona try {t['n']} is still being judged: no new try until it has a verdict")
        return out
    ranked = pr.get("ranked") or []
    if not ranked:
        why = sorted({w for d in pr.get("dropped") or [] for w in d.get("why") or []})
        out["no_option"] = "no look keeps all her fixed traits and beats her look now" + (f": {'; '.join(why)}" if why else "")
        return out
    lv = pr.get("her_levers") or {}
    bad = {(t["changed"], t["to"]) for t in tries if t["failed"]}
    out["hair_matters"] = any(c[0] in ("hair colour", "hair length") for c in ranked[0]["changes"])   # GUESS: the top winner wears other hair
    outfit_failed = any(t["failed"] and "outfit" in t["changed"] for t in tries)
    cands = []
    for r in ranked:   # combos best first; each gives its single changes (outfit alone, hair alone)
        ws = {c[0] for c in r["changes"]}
        if "outfit" in ws and ("outfit", r["outfit"]) not in bad:
            cands.append(("outfit", r, {"outfit": r["outfit"]}))
        if ws & {"hair colour", "hair length"} and ("hair", f"{_word(r['colour'])}, {_word(r['length'])}") not in bad:
            cands.append(("hair", r, {"hair_colour": r["colour"], "hair_length": r["length"]}))
    hair_ok = bool(out["hair_matters"]) or outfit_failed
    rank_of = {r["id"]: i for i, r in enumerate(ranked)}
    cands.sort(key=lambda c: ((len(c[1]["changes"]) if miss == "near" else -len(c[1]["changes"])), rank_of[c[1]["id"]]))
    order = ("hair", "outfit") if outfit_failed else ("outfit", "hair")
    pick = next((c for w in order for c in cands if c[0] == w and (w == "outfit" or hair_ok)), None)
    if pick is None:
        out["no_option"] = ("only hair changes are left, and hair is tried only when the market shows hair matters for creators like "
                            "her or an outfit try failed" if cands else "every single change left was already tried and failed for her")
        return out
    what, r, to = pick
    if what == "outfit":
        frm, tov, keeps = lv.get("outfit"), r["outfit"], {"hair_colour": lv.get("hair_colour"), "hair_length": lv.get("hair_length")}
        lib = to_library({"outfit": r["outfit"], "colour": lv.get("hair_colour"), "length": lv.get("hair_length")}, lv)
    else:
        frm, tov, keeps = f"{_word(lv.get('hair_colour'))}, {_word(lv.get('hair_length'))}", f"{_word(r['colour'])}, {_word(r['length'])}", {"outfit": lv.get("outfit")}
        lib = to_library({"outfit": None, "colour": r["colour"], "length": r["length"]}, lv)
    pics = [p for p in r.get("faces") or [] if _pic_ok(p)]
    opt = {"what": what, "from_look": r["id"], "look": r["look"], "to": to, "keeps": keeps, "library": lib, "pics": pics,
           "needs_ref_picture": what == "hair", "approval": "Vincent", "miss": miss,
           "distance": len(r["changes"])}
    n = out["try_n"]
    details = (f"Persona try {n} of {MAX_PERSONA_TRIES} for {name} changes ONE thing: {what} {_word(frm)} -> {_word(tov)}; everything else stays "
               f"({', '.join(f'{k.replace('_', ' ')} {_word(v)}' for k, v in keeps.items())}; face, body, ethnic look and age band stay hers). "
               f"Taken from the winning look '{r['look']}' (creators like her; the {'closest' if miss == 'near' else 'furthest'} better look after a {miss} miss). try {n} of {MAX_PERSONA_TRIES}. Pictures: {' '.join(pics) or 'none on disk'}.")
    if what == "hair":
        details += (" A hair change needs a new reference picture of her with this hair and your approval; it is never applied by itself."
                    + (" The look store has no hairstyle picture like this yet." if lib.get("hair") is None else ""))
    elif lib.get("outfit") is None:
        details += " The look store has no outfit of this style yet (Elle adds one)."
    out.update(option=opt, change={"what": what, "from": frm, "to": tov},
               action=_card_action(f"pick-persona-{mid}-t{n}-{what}-{str(tov).replace(' ', '')}",
                                   f"{name}: persona try {n} of {MAX_PERSONA_TRIES}: change her {what}? (keep as is by default)",
                                   f"Test {what} {_word(tov)} (one change)", details,
                                   f"propose to Vincent: persona try {n}, change {what} only (default keep as is)"))
    return out


# ---- profile (R-PROFILE-ONE)

def _ps() -> dict:
    if PS_HOOK:
        return PS_HOOK()
    try:
        import profile_setup as PS
        return PS._load()
    except Exception:  # noqa: BLE001
        return {}


def _accounts(mid: str) -> list:
    if ACCOUNTS_HOOK:
        return [a for a in ACCOUNTS_HOOK() if a.get("model") == mid]
    try:
        import models as M
        return [a for a in M.accounts(M.load()) if a.get("model") == mid]
    except Exception:  # noqa: BLE001
        return []


def _profile_order(fallback=None) -> list:
    import re
    t = (_rule(PROFILE_RULE) or {}).get("text") or ""
    m = re.search(r"order \(([^)]*)\)", t)
    got = [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []
    return got or list(fallback or PROFILE_ORDER)


def _part_key(word: str) -> str:
    w = str(word or "").lower()
    for k in ("grid", "highlight", "bio", "avatar", "stor", "pin"):
        if k in w:
            return {"highlight": "highlights", "stor": "stories", "pin": "pinned"}.get(k, k)
    return w


def _like_her(mid: str) -> list:
    """Creators like her: her look group's girls and the girls of the looks that keep her fixed traits and beat her look, best first."""
    pr = proposal(mid, dry=True)
    groups = ((_read("market_space.json", {}) or {}).get("look") or {}).get("groups") or {}
    ids = ([pr["her"]["id"]] if pr.get("her") else []) + [r["id"] for r in pr.get("ranked") or []]
    hs = (_read("sourcing.json", {}) or {}).get("handles") or {}
    hs = hs if isinstance(hs, dict) else {str(h.get("handle")): h for h in hs if isinstance(h, dict)}
    seen, out = set(), []
    for g in ids:
        for h in (groups.get(g) or {}).get("members") or []:
            row = hs.get(h) or {}
            if h not in seen and row:
                seen.add(h)
                out.append(row)
    return sorted(out, key=lambda r: -float(r.get("median_views") or 0)), bool(pr.get("her"))


def _profile_source(part: str, row: dict) -> dict | None:
    ps = row.get("profile_side") or {}
    h = row.get("handle")
    if part == "grid" and ps.get("grid"):
        kinds = [str(x.get("type") or "") for x in ps["grid"] if isinstance(x, dict)]
        top = max(sorted(set(kinds)), key=kinds.count) if kinds else None
        return {"handle": h, "what": f"grid mostly {top}s" if top else "grid", "picture": (row.get("grid") or {}).get("png")}
    if part == "highlights" and ps.get("highlights"):
        return {"handle": h, "what": "highlights: " + ", ".join(str(x.get("title") or "") for x in ps["highlights"][:5] if isinstance(x, dict))}
    if part == "bio" and row.get("bio"):
        return {"handle": h, "what": "bio: " + str(row["bio"])[:160]}
    if part == "stories" and ps.get("has_story") is True:
        return {"handle": h, "what": "Stories up (Story ring on)"}
    if part == "pinned" and ps.get("pinned"):
        return {"handle": h, "what": "pinned posts on top"}
    return None   # avatar: no creator avatar is kept in the sourcing data


def profile_pick(mid: str, fails_before: int | None = None, verdict_key: str | None = None, order: list | None = None) -> dict:
    """R-PROFILE-ONE: link taps too low -> ONE profile part per try in the rule's order, replaced from winning profiles of creators
    like her, with the live version recorded. Old way = order[fails_before] (what autoloop._plan_road does today)."""
    base = {"model": mid, "step": "profile", "rule": PROFILE_RULE, "verdict_key": verdict_key, "applied": False}
    done = [t for t in _recorded(mid, "profile") if t.get("verdict_key") != verdict_key]
    k = int(fails_before) if fails_before is not None else len(done)
    if not rule_live(PROFILE_RULE):
        o = list(order or PROFILE_ORDER)
        return {**base, "rule_live": False, "old_way": True, "part": o[min(k, len(o) - 1)], "option": None}
    o = _profile_order(order)
    name = (_models_doc().get(mid) or {}).get("name") or mid
    out = {**base, "rule_live": True, "old_way": False, "order": o, "try_n": k + 1, "part": None, "option": None, "action": None,
           "live_version": {}, "no_option": None}
    held = _grid_held(mid, verdict_key)   # ap1128 G (R-GRID-TRY): an open grid try holds her profile still until it is judged
    if held:
        out.update(try_n=None, waiting=True, no_option=held)
        return out
    if k >= len(o):
        out.update(try_n=None, no_option=f"every profile part was tried once ({', '.join(o)}): Vincent decides what is next")
        return out
    part = o[k]
    pk = _part_key(part)
    out["part"] = part
    ticks = (_ps().get(mid) or {})
    for item in PROFILE_ITEM.get(pk, (pk,)):
        for acc, c in ((ticks.get(item) or {}).items()):
            if isinstance(c, dict):
                out["live_version"][acc] = {"item": item, "sha": c.get("sha"), "at": c.get("at")}
    if not out["live_version"]:
        out["live_version_why"] = f"no tick on 'Set up her profile' for the {part}: the live version is not on record"
    if pk == "grid" and rule_live(GRID_RULE):   # ap1128 G: a whole-grid try, never a single-tile change
        return _grid_try(mid, name, out, verdict_key, k)
    like, has_her = _like_her(mid)
    src = [s for s in (_profile_source(pk, r) for r in like) if s][:3]
    if not src:
        out["no_option"] = (f"no winning profile of creators like her shows the {part} we can copy"
                            + (" (the sourcing data keeps no creator avatar)" if pk == "avatar" else "")
                            + ("" if has_her else " (her look group is not found on the market map)"))
        return out
    out["option"] = {"part": part, "from": src}
    refs = "; ".join(f"@{s['handle']} ({s['what']})" for s in src)
    who = "Vincent writes the new text; you put it up. " if pk == "bio" else ""
    details = (f"Change ONE part of {name}'s profile: the {part}. Keep everything else as it is. Copy the idea from these creators like her: "
               f"{refs}. {who}When it is up, tick it on 'Set up her profile'. The order is {', '.join(o)}; one part at a time.")
    out["action"] = {"kind": "coo_item", "summary": f"her profile did not pass: Elle changes the {part} next",
                     "item": {"key": f"pick-profile-{mid}-{verdict_key or k + 1}", "title": f"Change {name}'s profile: the {part}", "details": details}}
    return out


# ---- grid try (R-GRID-TRY, ap1128 G)
# Once R-GRID-TRY is in force the grid part of profile_pick is a whole-grid try: one sentence (what the winning creators' grids like
# her have in common, from the scraped grids in sourcing.json + slide counts in carousel_sources.json), exactly GRID_SET carousels as
# a set from carousel clusters proven for traffic (a carousel Test that PASSed, or a Production window that held: core/carousel_flow
# .decide, read only), made in her current look, and a side list that produces nothing (pins from posts that fit, redo highlight
# covers, clashing tiles in her top 5 rows to archive: a list only, nothing is archived here). The try is held still until judged:
# the day the whole set is live (live_from: mark_grid_live, else Elle's first grid tick on 'Set up her profile' after the try) and a
# profile verdict on a window from that day (autoloop's done key) closes it. grid_try_open(model) = the hold, for the carousel planner.
GRID_SET = 6            # R-GRID-TRY: "6 new carousels made as a set"
TOP_TILES = 15          # R-GRID-TRY: "the top 5 rows" (3 tiles a row)
MIN_WINNERS = 3         # GUESS: a story needs at least this many winning creators with a scraped grid
WIN_MAX = 5             # GUESS: the story reads the best this many creators like her
COMMON = 0.6            # GUESS: a trait is "in common" when this share of those creators show it
PHOTO_TYPES = ("carousel", "photo")
CC_CONFIRMED = ("confirmed", "auto_confirmed", "elle_edited")   # core/carousel_plan.CONFIRMED
BUCKET_WORDS = {"single": "single photos", "short": "short sets of two or three photos", "dump": "dumps of four to seven photos",
                "long": "long dumps of eight or more photos"}


def _bucket(n) -> str | None:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return None
    return "single" if n <= 1 else "short" if n <= 3 else "dump" if n <= 7 else "long"


def _code_of(link) -> str | None:
    import re
    m = re.search(r"/(?:p|reel|reels|tv)/([^/?#]+)", str(link or ""))
    return m.group(1) if m else None


def _slides() -> dict:
    posts = (_read("carousel_sources.json", {}) or {}).get("posts") or {}
    rows = posts.values() if isinstance(posts, dict) else posts
    return {r["code"]: int(r["slides"]) for r in rows if isinstance(r, dict) and r.get("code") and isinstance(r.get("slides"), int)}


def _grid_story(mid: str) -> dict:
    """What the winning creators like her (best first, as R-PROFILE-ONE's sources) show in their top rows. No clear story = no sentence."""
    like, has_her = _like_her(mid)
    sl = _slides()
    win = [r for r in like if isinstance((r.get("profile_side") or {}).get("grid"), list) and r["profile_side"]["grid"]][:WIN_MAX]
    if len(win) < MIN_WINNERS:
        return {"sentence": None, "why": f"only {len(win)} winning creators like her have a scraped grid (a story needs {MIN_WINNERS})"
                + ("" if has_her else " (her look group is not found on the market map)")}
    per = []
    for r in win:
        g = [t for t in r["profile_side"]["grid"] if isinstance(t, dict)]
        top = g[:TOP_TILES]
        photo = sum(1 for t in top if t.get("type") in PHOTO_TYPES)
        n_sl = [sl[t["code"]] for t in top if t.get("type") in PHOTO_TYPES and t.get("code") in sl]
        pins = [("carousel" if t.get("type") in PHOTO_TYPES else "reel") for t in g if t.get("pinned")]
        per.append({"handle": r.get("handle"), "lead": "carousel" if top and photo * 2 >= len(top) else "reel",
                    "buckets": {_bucket(x) for x in n_sl}, "main": _bucket(st.median(n_sl)) if n_sl else None, "pins": pins,
                    "types": {("carousel" if t.get("type") in PHOTO_TYPES else "reel") for t in top}})
    n = len(per)
    lead_c = sum(1 for p in per if p["lead"] == "carousel")
    lead = "carousel" if lead_c / n >= COMMON else "reel" if (n - lead_c) / n >= COMMON else None
    base = {"sentence": None, "winners": [p["handle"] for p in per]}
    if lead is None:
        return {**base, "why": "the winning grids of creators like her do not agree on what fills their top rows (carousels or Reels)"}
    if lead == "reel":
        return {**base, "why": "the winning creators like her open their grid with mostly Reels, so a grid try of carousels would not match them"}
    mains = [p["main"] for p in per if p["main"]]
    fmt = None
    if mains:
        top_b = max(sorted(set(mains)), key=mains.count)
        fmt = top_b if mains.count(top_b) / n >= COMMON else None
    pinners = [p for p in per if p["pins"]]
    if len(pinners) / n >= COMMON:
        kinds = [k for p in pinners for k in p["pins"]]
        pin = "carousel" if kinds.count("carousel") >= kinds.count("reel") else "reel"
    elif (n - len(pinners)) / n >= COMMON:
        pin = "none"
    else:
        pin = None
    used = {}
    for p in per:
        for b in p["buckets"]:
            if b:
                used[b] = used.get(b, 0) + 1
    s = ("Her grid opens the way the winning creators like her open theirs: mostly carousels"
         + (f", most of them {BUCKET_WORDS[fmt]}" if fmt else "")
         + {"carousel": ", with carousels pinned on top", "reel": ", with Reels pinned on top", "none": ", with nothing pinned",
            None: ""}[pin] + ".")
    return {**base, "sentence": s, "why": None, "from": [p["handle"] for p in per if p["lead"] == "carousel"], "lead": lead,
            "format": fmt, "pin": pin, "used": used, "types": sorted({k for p in per for k in p["types"]})}


def _proven() -> tuple:
    """Confirmed carousel clusters proven for traffic: a carousel Stage A / USR repair Test that PASSed, or a Production window that
    held (core/carousel_flow.decide, read only; proof from any of our accounts). (proven {cid: [test ids]}, registry, why)"""
    reg = (_read("carousel_clusters.json", {}) or {}).get("clusters") or {}
    try:
        import carousel_flow as CF
        tests = CAROUSEL_TESTS_HOOK() if CAROUSEL_TESTS_HOOK else CF.carousel_tests()
        out = {}
        for t in tests:
            k, code = CF.kind_of(t), (CF.decide(t, tests) or {}).get("code")
            if (k in ("stage_a", "usr_repair") and code == "PASS") or (k == "production" and code == "WINDOW_OK"):
                out.setdefault(CF.cluster_of(t), []).append(t.get("id"))
    except Exception as exc:  # noqa: BLE001  unreadable = nothing proven (never an invented proof)
        return {}, reg, f"the carousel Tests cannot be read ({type(exc).__name__})"
    return {c: ids for c, ids in out.items() if (reg.get(c) or {}).get("status") in CC_CONFIRMED}, reg, None


def _grid_picks(story: dict, look: dict) -> tuple:
    """GRID_SET carousels from proven clusters whose format the winning grids use (most used first), best sources first, round robin
    over the clusters, each source once. (picks, how many fit, why when short)"""
    proven, reg, err = _proven()
    sl = _slides()
    fit = []
    for cid, ids in proven.items():
        c = reg.get(cid) or {}
        n_sl = [sl[x] for x in (_code_of((s or {}).get("link")) for s in c.get("source_carousels") or [] if isinstance(s, dict)) if x in sl]
        b = _bucket(st.median(n_sl)) if n_sl else None
        if b and story["used"].get(b):
            fit.append((c, b, ids))
    fit.sort(key=lambda f: (-story["used"][f[1]], -float(f[0].get("market_score") or 0), str(f[0].get("cluster_id"))))

    def likes(s):
        try:
            return float(str((s.get("metrics") or {}).get("likes") or 0).replace(",", ""))
        except ValueError:
            return 0.0
    queues = [(c, ids, sorted([s for s in c.get("source_carousels") or [] if isinstance(s, dict) and s.get("link")], key=lambda s: -likes(s)))
              for c, _b, ids in fit]
    n_fit = len({s["link"] for _c, _i, q in queues for s in q})
    picks, seen = [], set()
    while len(picks) < GRID_SET and any(q for _c, _i, q in queues):
        for c, ids, q in queues:
            while q and q[0]["link"] in seen:
                q.pop(0)
            if q and len(picks) < GRID_SET:
                s = q.pop(0)
                seen.add(s["link"])
                picks.append({"n": len(picks) + 1, "cluster_id": c.get("cluster_id"), "cluster": c.get("name"), "format": c.get("format"),
                              "source": s["link"], "source_creator": s.get("account"), "look": look, "proven_by": ids})
    why = (err or ("no carousel cluster is proven for traffic yet (no carousel Test has passed)" if not proven else
                   f"{len(proven)} proven cluster(s), {len(fit)} in a format the winning grids use; a grid try needs {GRID_SET} carousels"))
    return picks, n_fit, why


def _her_grids(mid: str) -> list:
    accs = (_read("own_profiles.json", {}) or {}).get("accounts") or {}
    out = []
    for h, a in sorted(accs.items()):
        if not isinstance(a, dict) or a.get("model") != mid:
            continue
        snaps = [x for x in a.get("snaps") or [] if isinstance(x, dict)]
        last = max(snaps, key=lambda x: str(x.get("day") or "")) if snaps else {}
        out.append({"handle": a.get("handle") or h, "profile_id": a.get("profile_id"),
                    "grid": [t for t in last.get("grid") or [] if isinstance(t, dict) and t.get("code")]})
    return out


def _post_days() -> dict:
    out = {}
    for name in ("reel_posts.json", "carousel_posts.json"):
        d = _read(name, {}) or {}
        rows = d.get("posts") if isinstance(d.get("posts"), list) else list(d.values()) if isinstance(d, dict) else []
        for p in rows:
            if isinstance(p, dict) and p.get("published_at"):
                c = _code_of(p.get("post_url") or p.get("url"))
                if c:
                    out[c] = str(p["published_at"])[:10]
    return out


def _look_start(mid: str) -> str | None:
    vers = [v for v in ((_models_doc().get(mid) or {}).get("workshop") or {}).get("persona_versions") or [] if isinstance(v, dict)]
    vers.sort(key=lambda v: int(v.get("n") or 0))
    at = (vers[-1].get("at") or vers[-1].get("approved_at")) if vers else None
    return str(at)[:10] if at else None


def _grid_side(mid: str, story: dict) -> dict:
    """No production: pins from her posts that fit, redo highlight covers, clashing tiles in the top 5 rows (the old tiles that stay
    there once the set is in) to archive. A list only."""
    grids, days, start = _her_grids(mid), _post_days(), _look_start(mid)
    keep = TOP_TILES - GRID_SET
    win_types = set(story.get("types") or [])
    want = {"carousel": PHOTO_TYPES, "reel": ("reel",)}.get(story.get("pin"))
    archive, pins = [], []
    for a in grids:
        mine = []
        for i, t in enumerate(a["grid"]):
            kind = "carousel" if t.get("type") in PHOTO_TYPES else "reel"
            d = days.get(t["code"])
            why = []
            if start and d and d < start:
                why.append("made before her current look")
            if win_types and kind not in win_types:
                why.append(f"the winning grids show no {'Reels' if kind == 'reel' else 'carousels'} in their top rows")
            tile = {"account": a["handle"], "code": t["code"], "link": f"https://www.instagram.com/p/{t['code']}/"}
            if why and i < keep:
                archive.append({**tile, "why": "; ".join(why)})
            elif not why and want and t.get("type") in want and (not start or d) and len(mine) < 3:
                mine.append(tile)
        pins += mine
    return {"pins": pins, "pins_why": (("picked by post type only: her current look has no start date on record" if not start else None)
                                       if pins else "no post of hers fits the winners' pins yet" if want else
                                       "the winning creators like her do not pin" if story.get("pin") == "none" else
                                       "the winning grids do not agree on pins"),
            "highlights": "redo highlight covers", "archive": archive,
            "archive_why": None if start else "her current look has no start date on record, so no tile is marked as made in an old look",
            "archived_by_code": False}


def _grid_try(mid: str, name: str, out: dict, verdict_key, k: int) -> dict:
    out["grid_try"] = None
    story = _grid_story(mid)
    out["story"] = {x: story.get(x) for x in ("sentence", "why", "winners")}
    if not story.get("sentence"):
        out["no_option"] = story["why"]
        return out
    lv = proposal(mid, dry=True).get("her_levers") or {}
    lib = to_library({"outfit": lv.get("outfit"), "colour": lv.get("hair_colour"), "length": lv.get("hair_length")}, lv)
    look = {"outfit": lv.get("outfit"), "hair_colour": lv.get("hair_colour"), "hair_length": lv.get("hair_length"), "outfit_item": lib.get("outfit")}
    picks, n_fit, why = _grid_picks(story, look)
    if len(picks) < GRID_SET:
        out["no_option"] = f"only {n_fit} proven carousel formats fit ({why})"
        out["fit"] = n_fit
        return out
    side = _grid_side(mid, story)
    grids = _her_grids(mid)
    g = {"rule": GRID_RULE, "sentence": story["sentence"], "from": story["from"], "picks": picks, "side": side,
         "grid_before": {a["handle"]: [t["code"] for t in a["grid"][:TOP_TILES]] for a in grids},
         "accounts": [a["handle"] for a in grids], "live_from": None}
    out["grid_try"] = g
    out["option"] = {"part": "grid", "kind": "grid_try", "sentence": story["sentence"], "picks": picks}
    import re
    plain = lambda x: re.sub(r"\s*\([^)]*\)", "", str(x or "")).strip()  # noqa: E731  "Short sets (2-3 slides)" -> "Short sets"
    lookw = f"{_word(lv.get('outfit'))} outfit, {_word(lv.get('hair_colour'))} {_word(lv.get('hair_length'))} hair"
    pinw = ("pin " + ", ".join(t["link"] for t in side["pins"])) if side["pins"] else "keep the pins as they are (none of her posts fits yet)"
    arw = (("archive (never delete) these tiles from her top five rows: " + ", ".join(t["link"] for t in side["archive"]))
           if side["archive"] else "no tile in her top five rows needs archiving")
    where = ", ".join(g["accounts"]) or "her Instagram accounts"
    details = (f"Grid try for {name}: change the whole first impression of her profile, as one set. The story: {story['sentence']} "
               f"Make six new carousels as one set, all in her current look ({lookw}): "
               + "; ".join(f"{plain(p['cluster'])} like {p['source']}" for p in picks) + ". "
               f"Post all six together on the same day on {where}; then nothing on her profile changes until it is judged. "
               f"Without making anything: {pinw}; redo the highlight covers; {arw}. "
               "When all six are up, tick the grid on 'Set up her profile': link taps count only from that day.")
    out["action"] = {"kind": "coo_item", "summary": f"her profile did not pass: Elle makes a grid try for {name} (six new carousels as one set)",
                     "item": {"key": f"pick-profile-{mid}-{verdict_key or k + 1}", "title": f"{name}'s grid try: six new carousels as one set",
                              "details": details}}
    return out


def _grid_row(mid: str) -> dict | None:
    rows = [t for t in _recorded(mid, "profile") if isinstance(t.get("grid_try"), dict)]
    return rows[-1] if rows else None


def _day(v) -> str | None:
    import re
    m = re.match(r"^(?:from-)?(\d{4}-\d{2}-\d{2})", str(v or ""))
    return m.group(1) if m else None


def _live_from(mid: str, row: dict) -> str | None:
    g = row.get("grid_try") or {}
    if g.get("live_from"):
        return g["live_from"]
    ticks = [str(c.get("at")) for c in ((_ps().get(mid) or {}).get("grid") or {}).values()
             if isinstance(c, dict) and c.get("at") and str(c.get("at")) >= str(row.get("at") or "")]
    return max(ticks)[:10] if ticks else None   # every account's grid ticked after the try = the set is live on all of them


def _judged(mid: str, row: dict) -> bool:
    import re
    if (row.get("grid_try") or {}).get("judged"):
        return True
    lf = _live_from(mid, row)
    if not lf:
        return False
    if any((d := _day(k)) and d >= lf for k in _verdicts(mid, "profile")):   # ap1129 FX1: the judge's verdict record (close_try)
        return True
    rx = re.compile(rf"^road:{re.escape(str(mid))}:profile:from-(\d{{4}}-\d{{2}}-\d{{2}}):(pass|fail)$")
    done = (_read("autoloop.json", {}) or {}).get("done") or {}   # verdicts acted on before the record existed
    return any((m := rx.match(str(key))) and m.group(1) >= lf for key in done)


def grid_live_from(model_id: str) -> str | None:
    """The day her latest grid try's whole set went live (link taps per visit count only from that day); None = not live yet."""
    row = _grid_row(model_id)
    return _live_from(model_id, row) if row else None


def grid_try_open(model_id: str) -> bool:
    """R-GRID-TRY hold: True while her latest grid try is not judged (made, going live, or live and waiting for its verdict).
    The carousel planner asks this before testing an unproven carousel cluster on her main grid. Rule not in force (or anything
    unreadable) = False, the old way."""
    try:
        if not rule_live(GRID_RULE):
            return False
        row = _grid_row(model_id)
        return bool(row) and not _judged(model_id, row)
    except Exception:  # noqa: BLE001
        return False


def _grid_held(mid: str, verdict_key) -> str | None:
    if not grid_try_open(mid):
        return None
    row = _grid_row(mid) or {}
    if verdict_key and row.get("verdict_key") == verdict_key:
        return None   # the same try asked again (record keeps one row)
    lf, d = _live_from(mid, row), _day(verdict_key)
    if lf and d and d >= lf:
        return None   # this verdict reads a window from the day the set went live: it judges the try
    return ("a grid try is still being judged (" + (f"live from {lf}" if lf else "its set is not live yet")
            + "): her profile is held still until it is judged, so no second grid try and no other profile change")


def mark_grid_live(model_id: str, day: str, by: str | None = None) -> dict:
    """mark_grid_live under the tries lock (ap1129 TR)."""
    with _tries_lock():
        return _mark_grid_live(model_id, day, by)


def _mark_grid_live(model_id: str, day: str, by: str | None = None) -> dict:
    """Record the day her open grid try's whole set went live (once; a later, different day does not move it)."""
    if not rule_live(GRID_RULE):
        return {"written": False, "why": f"{GRID_RULE} is not in force"}
    d = _day(day)
    if not d or d != str(day):
        return {"written": False, "why": "day must be YYYY-MM-DD"}
    doc = _tries_doc()
    rows = [t for t in doc["tries"] if isinstance(t, dict) and t.get("model") == model_id and t.get("step") == "profile"
            and isinstance(t.get("grid_try"), dict)]
    if not rows or _judged(model_id, rows[-1]):
        return {"written": False, "why": "no open grid try"}
    g = rows[-1]["grid_try"]
    if g.get("live_from"):
        return {"written": False, "already": g["live_from"]}
    g.update(live_from=d, live_from_by=by, live_from_at=_now().strftime("%Y-%m-%dT%H:%M:%SZ"))
    _write_tries(doc)
    return {"written": True, "key": rows[-1].get("key"), "live_from": d}


# ---- subs (R-SUBS-LEVERS)

def _traffic(mid: str) -> dict:
    """Step 1: is the traffic the right people? US share of her Instagram accounts' engaged audience (insights_reader cache, no
    live call) against the R-QUAL 30% line, and where her subs came from (stacked_fans, last 30 days, by channel)."""
    accs = _accounts(mid)
    ig = [a for a in accs if a.get("platform") == "instagram"]
    us = (_read("insights_reader.json", {}) or {}).get("accounts") or {}
    reads = [{"account": a.get("handle") or a.get("profile_id"), "us_pct": (us.get(a.get("profile_id")) or {}).get("us_pct_est"),
              "why": (us.get(a.get("profile_id")) or {}).get("why") or ("no US read on record" if a.get("profile_id") not in us else "")} for a in ig]
    try:
        import persona_reads as PRD
        line = float(PRD.USR_LINE)
    except Exception:  # noqa: BLE001
        line = None
    fans = (_read("stacked_fans.json", {}) or {}).get("by_account_days") or {}
    since = (_now() - timedelta(days=30)).strftime("%Y-%m-%d")
    plat = {a.get("profile_id"): a.get("platform") for a in accs}
    ch = {"instagram": 0, "facebook": 0, "other": 0}
    for acc, days in fans.items():
        n = sum(float((v or {}).get("new_members") or 0) for d, v in (days or {}).items() if str(d) >= since)
        p = plat.get(acc)
        if p is None and acc not in plat:
            continue   # another model's account or a channel that is not hers
        ch[p if p in ("instagram", "facebook") else "other"] += int(round(n))
    measured = [r for r in reads if isinstance(r["us_pct"], (int, float))]
    if line is None:
        return {"right": None, "why": "the US share line cannot be read", "us": reads, "channel": ch}
    if not measured:
        why = "; ".join(sorted({r["why"] for r in reads if r["why"]})) or "she has no Instagram account"
        return {"right": None, "why": f"US share is not measurable on her Instagram accounts ({why})", "us": reads, "channel": ch}
    low = [r for r in measured if r["us_pct"] < line]
    return {"right": not low, "line": line, "us": reads, "channel": ch,
            "why": (f"US share under {line:g}% on {', '.join(r['account'] for r in low)}" if low else f"US share at or over {line:g}%")}


def subs_pick(mid: str, verdict_key: str | None = None) -> dict:
    """R-SUBS-LEVERS: subs too low -> 1) traffic check, 2) her Stacked page one part per try, 3) face and body (a new-model card).
    Old way = the Desire fit variables from core/fit_ladder (no one-part ladder existed)."""
    base = {"model": mid, "step": "subs", "rule": SUBS_RULE, "verdict_key": verdict_key, "applied": False}
    if not rule_live(SUBS_RULE):
        import fit_ladder as FL
        return {**base, "rule_live": False, "old_way": True, "change_now": list(FL.CHANGE.get("desire") or []), "option": None}
    name = (_models_doc().get(mid) or {}).get("name") or mid
    out = {**base, "rule_live": True, "old_way": False, "steps": ["traffic", "stacked", "face_and_body"], "rung": "traffic",
           "part": None, "option": None, "action": None, "verdict": None, "no_option": None, "try_n": None}
    tr = _traffic(mid)
    out["traffic"] = tr
    if tr["right"] is None:
        out["no_option"] = f"the traffic check cannot be done: {tr['why']}; the Stacked page is not changed on traffic we cannot check"
        return out
    if tr["right"] is False:
        out.update(verdict="wrong_traffic", no_option=None,
                   option={"what": "traffic", "why": tr["why"]},
                   action=_card_action(f"pick-subs-traffic-{mid}-{verdict_key or 'now'}", f"{name}: subs are low because the traffic is not the right people?",
                                       "Fix the traffic first (US share on her accounts); her Stacked page stays",
                                       f"Step 1 of R-SUBS-LEVERS: {tr['why']}. Her Stacked page is not changed while the traffic is wrong.",
                                       "subs too low: the traffic is wrong; fix traffic before her Stacked page"))
        return out
    done = [t for t in _recorded(mid, "subs") if t.get("verdict_key") != verdict_key and t.get("part")]
    same = [t for t in _recorded(mid, "subs") if verdict_key and t.get("verdict_key") == verdict_key and t.get("part")]
    k = len(done)
    out["live_version"] = {p: 1 + sum(1 for t in done if t.get("part") == p) for p in STACKED_PARTS}
    if same:
        k = STACKED_PARTS.index(same[0]["part"]) if same[0]["part"] in STACKED_PARTS else k
    if k >= len(STACKED_PARTS):
        out.update(rung="face_and_body", verdict="face_and_body",
                   action=_new_model_action(mid, name, f"{name}'s Stacked page was changed one part at a time ({', '.join(STACKED_PARTS)}) on the right traffic and subs stayed low."))
        return out
    part = STACKED_PARTS[k]
    out.update(rung="stacked", part=part, try_n=k + 1, option={"what": "stacked", "part": part},
               change={"what": part, "from": f"version {out['live_version'][part]}", "to": f"version {out['live_version'][part] + 1}"})
    out["action"] = _card_action(f"pick-subs-{mid}-{part.replace(' ', '')}-{verdict_key or k + 1}",
                                 f"{name}: change her Stacked {part}? (keep as is by default)",
                                 f"Change her Stacked {part} (one part; a person does it)",
                                 (f"Step 2 of R-SUBS-LEVERS, try {k + 1} of {len(STACKED_PARTS)}: the traffic is the right people ({tr['why']}), so "
                                  f"change ONE part of her Stacked page: the {part} (now version {out['live_version'][part]}). Everything else on the "
                                  f"page stays. The order is {', '.join(STACKED_PARTS)}; after that comes face and body (a new model)."),
                                 f"subs too low: change her Stacked {part} only")
    return out


STEP_ALIAS = {"look": "persona", "reel": "persona", "persona": "persona", "profile": "profile", "subs": "subs", "desire": "subs",
              "positioning": "subs"}


def pick(mid: str, step: str, **kw) -> dict:
    """One entry for every failing step. With R-SUBS-LEVERS in force, "desire" / "positioning" is no longer a step: it is the subs
    ladder. Before that, desire stays the old step (fit_ladder's Desire fit variables)."""
    s = str(step or "").lower()
    if s in ("desire", "positioning") and not rule_live(SUBS_RULE):
        r = subs_pick(mid, verdict_key=kw.get("verdict_key"))
        return {**r, "step_asked": s}
    tgt = STEP_ALIAS.get(s)
    if tgt is None:
        return {"model": mid, "step_asked": s, "option": None, "no_option": f"no picker for step {step!r}"}
    fn = {"persona": persona_pick, "profile": profile_pick, "subs": subs_pick}[tgt]
    allowed = {"persona": ("current_version", "verdict_key", "miss"), "profile": ("fails_before", "verdict_key", "order"), "subs": ("verdict_key",)}[tgt]
    return {**fn(mid, **{k: v for k, v in kw.items() if k in allowed}), "step_asked": s}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(HERE))
    if sys.argv[1:2] == ["pick"]:   # ap1128 I: dry, read-only; --live reads the three rules as in force (nothing is written)
        if "--live" in sys.argv:
            import rules_of_record as _RR
            _tab = _RR.load() or {}

            def RULE_HOOK(rid):   # noqa: N802  the table as it is, plus the three pending rules as if in force (dry only)
                r = next((x for x in _tab.get("rules") or [] if isinstance(x, dict) and x.get("id") == rid), None)
                if r is None and rid in (PERSONA_RULE, PROFILE_RULE, SUBS_RULE, GRID_RULE):
                    r = {"id": rid, "text": next((x.get("text") for x in reversed(_tab.get("pending") or []) if x.get("rule") == rid), "")}
                return r
        args = [a for a in sys.argv[2:] if a != "--live"]
        kw = dict(x.split("=", 1) for x in args[2:])
        if "fails_before" in kw:
            kw["fails_before"] = int(kw["fails_before"])
        print(json.dumps(pick(args[0], args[1], **kw), indent=1, default=str, ensure_ascii=False))
    elif sys.argv[1:2] == ["propose"]:
        print(json.dumps(proposal(sys.argv[2] if len(sys.argv) > 2 else "M1", dry=True), indent=1, default=str))
    else:
        print(json.dumps(view("Vincent", {"preview": ["1"]}), default=str)[:3000])
