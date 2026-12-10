"""Format level (ap1129 FMT, owner decision Nov 29): format is the top level, a cluster sits inside ONE format.

Vincent Nov 29: formats are a CLOSED list the machine assigns to and never adds to; a Reel that fits none goes to "does not fit" and
only the owner turns that into a new format. Each format carries a route (skill_possible / words_only / copy_only; the sorting question
is "mute it and freeze her body: is there still a Reel?"). Clusters merge by default: same format + a viewer would call two Reels
"the same bit" = one cluster, whatever the room, outfit or wording (place is a variable, not part of the definition).

The list is NOT final: the reader's list (core/reel_labels.FORMATS) lacks the body-led formats, which sit in "other". So this module
maps today's reader labels onto a provisional closed list and changes no label and no reader list. PROPOSED holds the body-led formats
as evidence for the owner's decision only: nothing is ever assigned to them.

Read-only over existing state (reel labels, the cluster file). Its one file is state/format_twins.json (the "possible twin" list for a
person + the Analyst path's "same as" rows; written only by the birth paths while the switch is on, by tick and by resolve_twin).
Switch: upstream_switches "format_level" (state/upstream.json, switch only, absent = off). Everything here is free: no model call,
no Instagram load.
ap1129 TW: birth_decision() is the ONE duplicate check both cluster writers run (core/label_clusters.run, the Reel labels; and
core/source_video_fit.discover, the Analyst's reads). Each new possible twin raises ONE owner card through core/problems (key
fmt-twin:<group key>; answered on the Board's Decide card / Inbox through the existing answer path); tick() (start of both writers)
consumes his answer once, and after TWIN_WAIT_DAYS unanswered treats an upper-half twin as "same" and re-raises a lower-half one.
CLI: python -m core.format_level table | report [--out FILE] | twins | twin-answer <key> same|new|<cluster> [--by NAME]
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FORMAT_LEVEL_STATE_DIR") or ROOT / "state")
TWINS = STATE / "format_twins.json"
TWINS_LOCK = STATE / ".format_twins.lock"
SWITCH = "format_level"
ON_HOOK = None                 # tests: fn() -> bool

DOES_NOT_FIT = "does_not_fit"
SORT_QUESTION = "Mute it and freeze her body: is there still a Reel?"
ROUTES = {
    "skill_possible": "the idea carries it: we can write our own",
    "words_only": "new words over a copied clip",
    "copy_only": "copy it: the body, beat or look carries it",
}
ROUTE_WORD = {"skill_possible": "skill", "words_only": "words", "copy_only": "copy"}
# The provisional closed list (Nov 29, from today's reader labels). The owner approves the final list from data.
FORMATS = {
    "talking": {"name": "Talking to camera", "route": "skill_possible", "reader": ("talking_to_camera",)},
    "skit": {"name": "Skit (POV or couple)", "route": "skill_possible", "reader": ("pov_skit", "couple_skit")},
    "mirror": {"name": "Mirror selfie", "route": "copy_only", "reader": ("mirror",)},
    "dance": {"name": "Dance or lip-sync", "route": "copy_only", "reader": ("dance_trend",)},
}
# Reader labels that are not formats: their Reels land in "does not fit" (never guessed into a format).
NOT_FORMATS = {"car": "a place, not a format: her Reels sort by what she does there",
               "other": "the reader's catch-all: no format yet"}
# Evidence only (the free first-pass sort of "other" and "car"); NOT in the closed list.
PROPOSED = {
    "pose": {"name": "Pose", "route": "copy_only"},
    "walk": {"name": "Walk and glance back", "route": "copy_only"},
    "outfit": {"name": "Outfit change or reveal", "route": "copy_only"},
    "captions": {"name": "Quick cuts with captions", "route": "words_only"},
}

SPLIT_SHARE = 0.6        # GUESS: under 60% of a cluster's labelled Reels in one format = a split (suspect) cluster
TWIN_FIT = 40            # GUESS: a Reel "fits" the other cluster at fit 40+ with central_action matched (place not required)
TWIN_FIT_AUTO = 0.5      # more than half the candidate's Reels fit it (and 2+ Reels) = the same bit (auto)
TWIN_FIT_GREY = 0.25     # 25%+ (and 2+ Reels) = possible twin, a person looks
TWIN_WORDS_AUTO = 0.45   # GUESS: weighted word overlap (place stripped, wardrobe as one word) = the same bit (auto)
TWIN_WORDS_GREY = 0.25   # GUESS: possible twin, a person looks


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def on() -> bool:
    """The switch: upstream_switches "format_level" (switch only; absent or unreadable = off)."""
    if ON_HOOK is not None:
        return bool(ON_HOOK())
    try:
        import upstream_switches as US
        return US.on(SWITCH)
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ the closed list
def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").lower()).strip("_")


def table() -> list[dict]:
    """The closed list: key, plain name, route, route word, the reader labels that map to it."""
    return [{"key": k, "name": v["name"], "route": v["route"], "route_word": ROUTE_WORD[v["route"]], "means": ROUTES[v["route"]],
             "reader": list(v["reader"])} for k, v in FORMATS.items()]


def assign(value) -> str:
    """A format key or a reader label -> its format in the closed list; anything else (car, other, a proposed or unknown name) ->
    does_not_fit. Never adds a format."""
    t = _norm(value)
    if t in FORMATS:
        return t
    for k, v in FORMATS.items():
        if t in v["reader"]:
            return k
    return DOES_NOT_FIT


def route_of(fmt) -> str | None:
    """skill_possible / words_only / copy_only; None for does_not_fit or anything not in the closed list."""
    f = FORMATS.get(_norm(fmt))
    return f["route"] if f else None


def name_of(fmt) -> str:
    f = FORMATS.get(_norm(fmt)) or PROPOSED.get(_norm(fmt))
    return f["name"] if f else "Does not fit a format yet"


def format_of_label(lab: dict, code=None) -> str:
    """ap1129 BACKLOG 3: with the Reel's code, a reader "other" re-sorted into the closed list (core/format_resort, only while the
    label it was made from is still the label) counts as that format. No code = the reader's label alone, as before."""
    if not isinstance(lab, dict):
        return DOES_NOT_FIT
    if code is not None and lab.get("format") == "other":
        try:
            import format_resort as _FR
            f = _FR.row_for(code, lab)
            if f:
                return f
        except Exception:  # noqa: BLE001  the re-sort file cannot be read: the reader's label alone
            pass
    return assign(lab.get("format"))


# ------------------------------------------------------------------ the free first-pass sort (evidence for the owner, nothing more)
_DANCE = re.compile(r"\bdanc|\btwerk|lip[- ]?sync|choreo|\bshuffl")
_OUTFIT = re.compile(r"transition|try(ing)?[- ]?on|fit check|dress(es|ed|ing)? up|haul|(outfit|costume|clothes) (reveal|change|swap|check)|"
                     r"chang(e|es|ing) (into|her clothes|clothes|outfit)|(reveal|show)(s|ing)? (off )?(her |the |a )?(new )?"
                     r"(look|outfit|costume|dress|bikini|lingerie|swimsuit)|ways to (wear|button)|how (to wear|her \w+ fit)")
_WALK = re.compile(r"\bwalk|glanc|look(s|ing)? back|over (her|the|his) shoulder|turns? (around|back)|struts?\b|catwalk")
_POSE = re.compile(r"\bpos(e|es|ing)\b|show(s|ing)? off|flaunt|\bflex|\blying\b|\blies\b|lounge|figure|"
                   r"curves|smirk|\bgaze|bends? over|arches")
_ACTIVITY = re.compile(r"football|\bthrow|\bgym\b|workout|exercis|squat|\bmow|grill|cooking|\bcooks?\b|\bdrill|ladder|golf|\baxe\b|"
                       r"arcade|shooting|\brange\b|fishing|boxing|cycling|spin class|yoga|stretch|\bstud(y|ies|ying)\b|\bsplits?\b|"
                       r"\bdrums?\b|guitar|\bplays? (the|a)\b|brush(es|ing)? (her )?teeth|wash(es|ing)? (her )?face")
_HIM = re.compile(r"\b(he|him|his|man|men|guy|guys|boyfriend|husband|bf|couple|date|stranger|friend)\b")
_CUTS = re.compile(r"\bcuts?\b|\bclips?\b|montage|slideshow|photo dump|compilation|sequence of")
BUCKETS = ("dance", "outfit", "walk", "talking", "skit", "activity", "captions", "pose", "does_not_fit", "too_thin")
BUCKET_NAMES = {"dance": "Dance or lip-sync", "outfit": "Outfit change or reveal", "walk": "Walk and glance back",
                "activity": "Doing an activity (sport, gym, chores, music)",
                "talking": "Talking (the reader put it in other)", "skit": "Skit (the reader put it in other)",
                "captions": "Quick cuts with captions", "pose": "Pose", "does_not_fit": "Does not fit",
                "too_thin": "Too little on the label to sort"}


def _label_text(lab: dict, drop_place: bool = False) -> str:
    np_ = lab.get("new_pattern") or {}
    f = lab.get("facts") or {}
    parts = [np_.get("name"), np_.get("situation"), np_.get("central_action"), np_.get("payoff"), f.get("what_happened"),
             " ".join(str(a) for a in f.get("actions") or [])]
    t = " ".join(str(p) for p in parts if p).lower()
    if drop_place:
        t = re.sub(r"\b(car|cars|driver|driving|drives|seat|steering|wheel|parked|passenger)\b", " ", t)
    return t


def _speech_words(lab: dict) -> int:
    if str(lab.get("sound_type") or "") not in ("talking", "voice_over"):
        return 0   # a song's lyrics in the transcript are not her words
    return len([w for w in re.findall(r"[a-z']+", str(lab.get("transcript") or "").lower()) if w])


def free_sort(lab: dict, drop_place: bool = False) -> str:
    """One bucket for a Reel the closed list cannot place (other, car), from fields already on the label. Pure, free."""
    if not isinstance(lab, dict):
        return "too_thin"
    t = _label_text(lab, drop_place)
    ost = len((lab.get("facts") or {}).get("on_screen_text") or [])
    words = _speech_words(lab)
    if not t.strip() and not words:
        return "too_thin"
    if _DANCE.search(t):
        return "dance"
    if _OUTFIT.search(t):
        return "outfit"
    if words >= 12:   # her words carry it
        return "skit" if (_HIM.search(t) or lab.get("hook") == "pov_setup") else "talking"
    if _ACTIVITY.search(t):
        return "activity"
    if _WALK.search(t):
        return "walk"
    if words >= 6:
        return "skit" if (_HIM.search(t) or lab.get("hook") == "pov_setup") else "talking"
    if ost >= 2 or (_CUTS.search(t) and ost >= 1):
        return "captions"
    if _POSE.search(t):
        return "pose"
    return "does_not_fit"


def sort_pile(labels: dict, reader_format: str, n_examples: int = 5, drop_place: bool = False) -> dict:
    """{bucket: {"n", "name", "examples": [codes]}} for every labelled Reel the reader put in reader_format."""
    out: dict = {}
    for code, lab in sorted((labels or {}).items()):
        if not isinstance(lab, dict) or lab.get("format") != reader_format:
            continue
        b = free_sort(lab, drop_place)
        row = out.setdefault(b, {"n": 0, "name": BUCKET_NAMES[b], "examples": []})
        row["n"] += 1
        if len(row["examples"]) < n_examples:
            row["examples"].append(code)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["n"]))


# ------------------------------------------------------------------ a cluster's format
def _resolver(st: dict):
    merged = {str(k).upper(): str((v or {}).get("into") or "").upper() for k, v in ((st or {}).get("merged") or {}).items()}

    def res(c):
        c, seen = str(c or "").upper(), set()
        while c in merged and c not in seen:
            seen.add(c)
            c = merged[c]
        return c
    return res


def cluster_codes(cid: str, labels: dict, st: dict | None = None) -> list[str]:
    """A cluster's labelled Reels: labels whose cluster_guess is it (or an id merged into it) + its row's example Reels."""
    st = st or {}
    res = _resolver(st)
    c = res(cid)
    out = [code for code, lab in (labels or {}).items()
           if isinstance(lab, dict) and lab.get("format") and str(lab.get("cluster_guess") or "").upper() not in ("", "NEW", "NONE")
           and res(lab.get("cluster_guess")) == c]
    seen = set(out)
    for k, row in ((st.get("discovered") or {}).items()):
        if res(k) != c or not isinstance(row, dict):
            continue
        for e in row.get("examples") or []:
            code = (e or {}).get("code") if isinstance(e, dict) else e
            if code and code not in seen and isinstance((labels or {}).get(code), dict) and labels[code].get("format"):
                out.append(code)
                seen.add(code)
    return out


def format_of_codes(codes: list, labels: dict) -> dict:
    """{"format": majority format (does_not_fit counts as its own pile), "share", "n", "counts", "split"}."""
    cnt = Counter(format_of_label(labels.get(c), c) for c in codes or [] if isinstance((labels or {}).get(c), dict))
    n = sum(cnt.values())
    if not n:
        return {"format": DOES_NOT_FIT, "share": 0.0, "n": 0, "counts": {}, "split": False, "why": "no labelled Reels"}
    ranked = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
    top, k = ranked[0]
    share = k / n
    # ap1129 TW: a tie at the top (1 skit + 1 talking) is no majority: no one format (was: the alphabet picked "skit")
    tie = len(ranked) > 1 and ranked[1][1] == k
    split = (n >= 3 and share < SPLIT_SHARE) or tie
    return {"format": top, "share": round(share, 2), "n": n, "counts": dict(cnt.most_common()), "split": split,
            "why": f"{k} of {n} labelled Reels are {name_of(top).lower()}" + (" (split across formats: suspect)" if split else "")}


def format_of_cluster(cid: str, labels: dict | None = None, st: dict | None = None) -> dict:
    """A cluster's format = the majority format of its labelled Reels (+ split flag). Live labels / cluster file when not given."""
    if labels is None:
        import reel_labels as RL
        labels = RL.load()["labels"]
    if st is None:
        st = _bank_state()
    return {"cluster": str(cid).upper(), **format_of_codes(cluster_codes(cid, labels, st), labels)}


def match_format(info: dict) -> str:
    """The format a cluster or group is matched under: its majority, or does_not_fit when split (a split cluster has no one format)."""
    return DOES_NOT_FIT if not info or info.get("split") else info.get("format") or DOES_NOT_FIT


def _bank_state() -> dict:
    try:
        import cluster_bank as CB
        return CB.load()
    except Exception:  # noqa: BLE001
        return {}


def bank_formats(labels: dict, ids: list, st: dict | None = None) -> dict:
    """{cid: format_of_cluster info} for the given ids."""
    st = st if st is not None else _bank_state()
    return {str(c).upper(): {"cluster": str(c).upper(), **format_of_codes(cluster_codes(c, labels, st), labels)} for c in ids or []}


# ------------------------------------------------------------------ "the same bit": the free signal
STOP = set("a an the of to and or in on at for with her his him she he it its is are be as by from into this that their them they you your "
           "viewer viewers camera while then who what which one some such like either often very just about over up down out off".split())
PLACE = set("bedroom room hotel kitchen bathroom car cars street public private space home house bed couch sofa gym bar restaurant table "
            "dinner dining office outdoor outdoors outside indoor indoors inside porch doorway hallway party event shop store pool beach wall "
            "plain night day setting area place location field park city road mall club lobby elevator driveway parking lot seat backseat "
            "window desk stairs garden yard balcony shower".split())
WARDROBE = set("outfit outfits costume costumes dress dresses dressed clothes clothing jeans bikini lingerie robe top tops skirt shirt "
               "look looks style wardrobe swimsuit heels uniform".split())


def _stem(w: str) -> str:
    for s in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(s):
            return w[:-len(s)]
    return w


def bit_words(text) -> set:
    """Situation + central action words with place words stripped and wardrobe words read as one word (OUTFIT)."""
    out = set()
    for w in re.findall(r"[a-z]+", str(text or "").lower()):
        if w in STOP or len(w) < 3 or w in PLACE:
            continue
        out.add("OUTFIT" if w in WARDROBE else _stem(w))
    return out


def _dna_words(dna: dict) -> set:
    d = dna or {}
    return bit_words(f"{d.get('situation') or ''} {d.get('central_action') or ''}")


def idf_of(docs: list[set]) -> dict:
    df: Counter = Counter()
    for d in docs:
        df.update(set(d))
    n = max(1, len(docs))
    return {w: math.log(1 + n / k) for w, k in df.items()}


def word_score(a: set, b: set, idf: dict | None = None) -> float:
    """Weighted Jaccard: words most bank clusters share (alone, asks) weigh less than the words that name the bit."""
    if not a or not b:
        return 0.0
    w = (lambda t: (idf or {}).get(t, 1.0))
    inter, union = sum(w(t) for t in a & b), sum(w(t) for t in a | b)
    return round(inter / union, 3) if union else 0.0


def fit_hits(codes: list, labels: dict, target: str, ids: set | None = None) -> int:
    """How many of these Reels fit target (or an id merged into it) at TWIN_FIT+ with central_action matched (place not required)."""
    want = {str(target).upper()} | set(ids or ())
    n = 0
    for c in codes or []:
        for f in ((labels or {}).get(c) or {}).get("cluster_fits") or []:
            if (isinstance(f, dict) and str(f.get("id") or "").upper() in want and float(f.get("fit") or 0) >= TWIN_FIT
                    and "central_action" in (f.get("matched") or [])):
                n += 1
                break
    return n


def _old_hit(cand: dict, b: dict, fits: list) -> str | None:
    """Today's two bars against ONE bank cluster (label_clusters.dup_check_pure's numbers, kept as they are)."""
    import label_clusters as LC
    import reel_labels as RL
    dna, bd = cand.get("dna") or {}, b.get("dna") or {}
    cw = LC._text_words(f"{dna.get('situation') or ''} {dna.get('central_action') or ''}")
    bw = LC._text_words(f"{bd.get('situation') or ''} {bd.get('central_action') or ''}")
    if cw and bw and len(cw & bw) / len(cw | bw) >= LC.DUP_DNA_MIN:
        return "same words (today's bar)"
    n = max(len(cand.get("codes") or []), len(fits or []))
    k = sum(1 for row in fits or [] if any(isinstance(f, dict) and str(f.get("id") or "").upper() == str(b.get("id")).upper()
                                           and float(f.get("fit") or 0) >= LC.DUP_FIT_MIN
                                           and all(m in (f.get("matched") or []) for m in RL.MUST_MATCH) for f in row or []))
    return "most Reels already fit it (today's bar)" if n and k * 2 > n else None


def dup_check(cand: dict, bank: list[dict], labels: dict, bank_fmt: dict, cand_fmt: dict | None = None) -> dict:
    """The merge bar with the format level on. cand = {key, dna, codes}; bank = [{id, dna}] (merged rows are skipped);
    bank_fmt = {cid: format info}. Different known formats = never a duplicate. Same format: today's bars, or the same bit
    (Reel fits at TWIN_FIT, or weighted word overlap) at the auto bar = duplicate; the grey band = a possible twin for a person.
    A side with no one format (does not fit, split) gets no new automatic merge: today's bars only, the band goes to a person.
    -> {"dup_of", "twin_of", "why", "score", "format"}."""
    codes = list(cand.get("codes") or [])
    cf = cand_fmt or format_of_codes(codes, labels)
    cfk = match_format(cf)
    fits = [((labels or {}).get(c) or {}).get("cluster_fits") or [] for c in codes]
    rows = [b for b in bank or [] if not b.get("merged_into") and str(b.get("state") or "") != "merged"]
    cw = _dna_words(cand.get("dna"))
    idf = idf_of([_dna_words(b.get("dna")) for b in rows] + [cw])
    best_auto, best_grey = None, None
    for b in rows:
        bid = str(b.get("id") or "").upper()
        bfk = match_format(bank_fmt.get(bid) or {})
        known = cfk != DOES_NOT_FIT and bfk != DOES_NOT_FIT
        if known and cfk != bfk:
            continue   # different format: never a duplicate
        old = _old_hit(cand, b, fits)
        ws = word_score(cw, _dna_words(b.get("dna")), idf)
        hits = fit_hits(codes, labels, bid)
        share = hits / len(codes) if codes else 0.0
        score = round(max(ws, share), 3)
        why = (f"{hits} of {len(codes)} Reels fit {bid} (fit {TWIN_FIT}+, same central action), word overlap {ws:.2f}, "
               f"format {name_of(cfk).lower()} / {name_of(bfk).lower()}")
        auto = bool(old) or (known and ((hits >= 2 and share > TWIN_FIT_AUTO) or ws >= TWIN_WORDS_AUTO))
        grey = (hits >= 2 and share >= TWIN_FIT_GREY) or ws >= TWIN_WORDS_GREY
        sig = {"hits": hits, "n": len(codes), "share": round(share, 3), "words": ws, "twin_format": bfk}   # ap1129 TW: the signals
        if auto:
            if best_auto is None or score > best_auto[1]:
                best_auto = (bid, score, (old + ": " if old else "same bit: ") + why, sig)
        elif grey and (best_grey is None or score > best_grey[1]):
            best_grey = (bid, score, "possible twin: " + why, sig)
    if best_auto:
        return {"dup_of": best_auto[0], "twin_of": None, "why": best_auto[2], "score": best_auto[1], "format": cfk, **best_auto[3]}
    if best_grey:
        return {"dup_of": None, "twin_of": best_grey[0], "why": best_grey[2], "score": best_grey[1], "format": cfk, **best_grey[3]}
    return {"dup_of": None, "twin_of": None, "why": f"no bank cluster in {name_of(cfk).lower()} shares its bit", "score": 0.0,
            "format": cfk}


def format_differs(codes: list, cid: str, labels: dict, bank_fmt: dict) -> bool:
    """True when both sides have one known format and they differ (the map path's duplicate is then not a duplicate)."""
    a = match_format(format_of_codes(codes, labels))
    b = match_format(bank_fmt.get(str(cid).upper()) or {})
    return a != DOES_NOT_FIT and b != DOES_NOT_FIT and a != b


# ------------------------------------------------------------------ the possible-twin list (this module's one file)
def twins() -> dict:
    d = _read(TWINS, {}) or {}
    d.setdefault("v", 1)
    d.setdefault("twins", {})
    return d


def _save_twins(d: dict) -> None:
    import tempfile
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".format_twins-", suffix=".tmp", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    try:
        st = TWINS.stat()
        os.chown(tmp, st.st_uid, st.st_gid)
    except (OSError, AttributeError):
        pass
    os.replace(tmp, TWINS)


TWIN_WAIT_DAYS = 7         # ap1129 TW (GUESS): one full weekly review (Friday review, Monday accept) before the default
TWIN_FIT_MID = (TWIN_FIT_GREY + TWIN_FIT_AUTO) / 2      # 0.375: the upper half of the grey band (Reel fits)
TWIN_WORDS_MID = (TWIN_WORDS_GREY + TWIN_WORDS_AUTO) / 2  # 0.35: the upper half of the grey band (word overlap)
CARD_OWNER, CARD_BY = "ceo", "Cluster birth check"
ANSWER_PEOPLE = ("Vincent",)  # the card is the owner's (owner ceo): only his own answer counts, as on every ceo card
CARD_HOOK = None              # tests: fn(kwargs) -> {"problem": {...}} instead of problems.log


def upper_half(row: dict) -> bool:
    """The grey-band score sits in its upper half AND both sides have the same known format (a twin with no one format never gets
    the default: dup_check gives such a side no automatic merge, so the default does not either)."""
    fmt, tf = row.get("format"), row.get("twin_format")
    if not fmt or fmt == DOES_NOT_FIT or fmt != tf:
        return False
    return (int(row.get("hits") or 0) >= 2 and float(row.get("share") or 0) >= TWIN_FIT_MID) or float(row.get("words") or 0) >= TWIN_WORDS_MID


def add_twin(key: str, cand: dict, check: dict, now: datetime | None = None, meta: dict | None = None) -> bool:
    """One row per group key (a second call changes nothing). -> True when added."""
    STATE.mkdir(parents=True, exist_ok=True)
    with open(TWINS_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = twins()
        if key in d["twins"]:
            return False
        d["twins"][key] = {"twin_of": check.get("twin_of"), "score": check.get("score"), "why": str(check.get("why") or "")[:300],
                           "format": check.get("format"), "codes": list(cand.get("codes") or [])[:12],
                           "dna": {k: str(v)[:220] for k, v in (cand.get("dna") or {}).items()}, "at": _iso(now),
                           "answer": None, "by": None,
                           # ap1129 TW: the signals (for the default), where it came from, and its one card
                           **{k: check.get(k) for k in ("hits", "n", "share", "words", "twin_format")},
                           **{k: v for k, v in (meta or {}).items() if k in ("origin", "creators", "card")},
                           "card_key": f"fmt-twin:{key}", "card_id": None, "reraised": []}
        d["twins"][key]["upper"] = upper_half(d["twins"][key])
        _save_twins(d)
    return True


def twin_answer(key: str):
    """None while nobody answered; "none" = a person said it is new; else the cluster id it is the same bit as."""
    row = twins()["twins"].get(key) or {}
    a = row.get("answer")
    return None if not a else str(a)


def resolve_twin(key: str, answer: str, by: str, now: datetime | None = None, default: bool = False) -> dict:
    """A person's answer: "same" (= its twin), "none"/"new" (new) or a cluster id. Needs a person's name. Consumed once: a row that
    already has an answer is never changed (KeyError for an unknown key, ValueError for an answered one).
    default=True: the machine's unanswered default (tick only): "same" only, never "none"."""
    if not str(by or "").strip():
        raise ValueError("a person answers a possible twin")
    a = str(answer or "").strip()
    if default and a.lower() != "same":
        raise ValueError("the unanswered default is only ever 'same': a new cluster never comes from the grey band by default")
    with open(TWINS_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = twins()
        row = d["twins"].get(key)
        if not row:
            raise KeyError(key)
        if row.get("answer"):
            raise ValueError(f"already answered by {row.get('by')}: {row.get('answer')}")
        row["answer"] = row.get("twin_of") if a.lower() == "same" else ("none" if a.lower() in ("none", "new") else a.upper())
        row["by"], row["answered_at"], row["by_default"] = str(by)[:80], _iso(now), bool(default)
        _save_twins(d)
        return dict(row)


def _set_row(key: str, **kv) -> dict:
    with open(TWINS_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = twins()
        row = d["twins"].get(key)
        if row is None:
            raise KeyError(key)
        row.update(kv)
        _save_twins(d)
        return dict(row)


def same_as_of(key: str) -> dict | None:
    """The Analyst path's recorded duplicate for a pattern key (ap1129 TW), else None."""
    return (twins().get("same_as") or {}).get(key)


def record_same(key: str, into: str, why: str, by: str, now: datetime | None = None) -> bool:
    """The Analyst discover path's "same as <cluster>" (instead of a new row). One row per key. -> True when recorded now."""
    STATE.mkdir(parents=True, exist_ok=True)
    with open(TWINS_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = twins()
        sa = d.setdefault("same_as", {})
        if key in sa:
            return False
        sa[key] = {"into": str(into).upper(), "why": str(why or "")[:300], "by": str(by or "")[:60], "at": _iso(now)}
        _save_twins(d)
    return True


# ------------------------------------------------------------------ the one card per twin (the owner's existing Problems / Decide path)
def _pb():
    """core/problems, the owner's card store. When this module's state is redirected (tests), the cards go to that folder too."""
    import problems as PB
    if STATE.resolve() != (ROOT / "state").resolve():
        PB.PATH, PB.LOCK, PB.AUDIT = STATE / "problems.json", STATE / ".problems.lock", STATE / "auto_triage_audit.jsonl"
    return PB


_REEL_CODE = re.compile(r"\b[A-Za-z0-9_-]{11}\b(?=[ _]|$)")
_NAME_MEMO: dict = {}   # one cluster-file read per process (writer runs are one-shot)


def plain_cluster(cid: str, nm: dict | None = None, known: list | None = None) -> str:
    """A cluster's plain name (core/plain_names), never its code; a Reel code that leaked into a name is taken out."""
    cid = str(cid or "").upper()
    name = str((nm or {}).get(cid) or "").strip()
    if not name:
        row = next((c for c in known or [] if str(c.get("id") or "").upper() == cid), None)
        name = str((row or {}).get("name") or "").strip()
    name = re.split(r"\s+[x×]\s+", name)[0].strip()   # "Outfit Rating Request x Viewer Validation" -> its first half
    name = _REEL_CODE.sub(lambda m: "" if re.search(r"[A-Z]", m.group(0)) and re.search(r"[a-z]", m.group(0)) and re.search(r"[\d_-]", m.group(0)) else m.group(0),
                          name).strip(" _-")
    try:   # a name made from a key that starts with a Reel code ("Dc-VpK_NK_b_bedroom...") reads "Dc VpK NK b bedroom ...": drop it
        if "st" not in _NAME_MEMO:
            _NAME_MEMO["st"] = _bank_state()
        for e in ((_NAME_MEMO["st"].get("discovered") or {}).get(cid) or {}).get("examples") or []:
            sp = re.sub(r"[_\-\s]+", " ", str((e or {}).get("code") or "")).strip().lower()
            if sp and name.lower().startswith(sp + " "):
                name = name[len(sp):].strip()
                name = name[:1].upper() + name[1:]
    except Exception:  # noqa: BLE001
        pass
    return name or "an older cluster"


def _reel_links(codes) -> str:
    return ", ".join(f"https://www.instagram.com/reel/{c}/" for c in list(codes or [])[:2]) or "none on record"


def card_for(key: str, row: dict, nm: dict, known: list, bank_codes: list, due: str) -> dict:
    """The owner card for one possible twin, plain words: both sides, what each is, 2 Reels each, the three answers, the default."""
    tid = row.get("twin_of")
    bname = plain_cluster(tid, nm, known)
    brow = next((c for c in known or [] if str(c.get("id") or "").upper() == str(tid).upper()), {}) or {}
    bd, cd = brow.get("dna") or {}, row.get("dna") or {}
    n, hits, ws = int(row.get("n") or len(row.get("codes") or [])), int(row.get("hits") or 0), float(row.get("words") or 0)
    act = re.sub(r"\s+", " ", str(cd.get("central_action") or "")).strip().rstrip(".")
    short = (act[:70].rsplit(" ", 1)[0] + "...") if len(act) > 70 else act
    where = "the Analyst's reads" if row.get("origin") == "analyst" else "the Reel labels"
    fmt = name_of(row.get("format")).lower()
    details = "\n".join([
        f"{n} new Reels look a lot like the cluster {bname}, but not enough for the machine to merge them alone. "
        f"Say whether they are the same bit or a new one.",
        f"Working on: the cluster birth check on {where} (format first, then the same bit).",
        f"Why: {hits} of {n} new Reels already fit {bname} on what she does (fit {TWIN_FIT}+), word overlap {ws:.2f}. "
        f"The machine merges alone above half of the Reels (or overlap {TWIN_WORDS_AUTO}); from a quarter (or {TWIN_WORDS_GREY}) it asks you. "
        f"Format: {fmt}.",
        f"The new Reels: {str(cd.get('situation') or '').strip()} {str(cd.get('central_action') or '').strip()} Reels: {_reel_links(row.get('codes'))}",
        f"{bname}: {str(bd.get('situation') or '').strip()} {str(bd.get('central_action') or '').strip()} Reels: {_reel_links(bank_codes)}",
        "Bottleneck: S4 Vertical pick (two clusters for one bit split its sources and its tests).",
        # the cluster definition is positioning-codebook data (R-POSITIONING-CODEBOOK): Vincent's list, so R-SMALL-SELF keeps it his
        "Type: positioning",
        "Moves: new clusters made from these Reels 0 (same) or 1 (new)."])
    return {"title": f"Same cluster or a new one? New Reels where she {short} look like {bname}"[:240] if short else
                     f"Same cluster or a new one? New Reels look like {bname}"[:240],
            "details": details,
            "asks_for": [f"Same cluster: they join {bname}", "New cluster: a different bit, check it as new",
                         "Another cluster: write its name in the box"],
            "recommendation": f"Same cluster: they join {bname}, so no new cluster is made (clusters merge when in doubt)",
            "bname": bname}


def _due(row: dict, now: datetime) -> str:
    """The card's answer-by date: TWIN_WAIT_DAYS from when it is raised (a re-raised card gets a fresh week)."""
    from datetime import timedelta
    return (now + timedelta(days=TWIN_WAIT_DAYS)).strftime("%Y-%m-%d")


def default_line(row: dict, due: str, bname: str) -> str:
    """The card's R-DEFAULTS line. Worded "keep it waiting" so the hourly R-DEFAULT-RUNS closer closes the card as it is (never
    hands it to a bot to carry out): the twin's own default is applied by tick(), here, after TWIN_WAIT_DAYS."""
    return (f"Default: keep it waiting by {due}; after that the new Reels count as {bname} (the same cluster) and no new cluster is made."
            if row.get("upper") else
            f"Default: keep it waiting by {due}; nothing is made and it comes back to you (too close to call alone).")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def raise_card(key: str, now: datetime | None = None, card_key: str | None = None) -> str | None:
    """ONE owner card per twin through core/problems (key = the twin; problems.log keeps a key one problem forever, open or solved).
    -> the problem id (also kept on the twin row)."""
    row = twins()["twins"].get(key)
    if not row or not row.get("card"):
        return None
    ck = card_key or row.get("card_key") or f"fmt-twin:{key}"
    c = row["card"]
    due = _due(row, now or _now())
    kw = dict(title=c["title"], owner=CARD_OWNER, raised_by=CARD_BY, kind="decision",
              details=c["details"] + "\n" + default_line(row, due, c.get("bname") or "its twin"), asks_for=c["asks_for"],
              recommendation=c["recommendation"], severity="normal", due=due, key=ck,
              actor="core/format_level (ap1129 TW)")
    r = CARD_HOOK(kw) if CARD_HOOK else _pb().log(**kw, merge="exact")
    pid = ((r or {}).get("problem") or {}).get("id")
    if pid:
        _set_row(key, card_id=pid, card_key=ck, card_at=row.get("card_at") or _iso(now))
    return pid


def birth_decision(key: str, cand: dict, known: list, labels: dict, bank_fmt: dict, now: datetime | None = None, dry: bool = False,
                   meta: dict | None = None) -> dict:
    """ap1129 TW: the ONE duplicate check both cluster writers run (label_clusters.run and source_video_fit.discover), switch on.
    -> {"verdict": "same" | "twin" | "new", "dup_of", "twin_of", "why", "by", "check"}.
    same = remembered as dup_of (dup_check's bar, or a twin answer); twin = waits for a person (one row, one card; nothing made);
    new = goes on to the writer's own next steps. A grey-band twin is never "new" unless a PERSON answered new."""
    now = now or _now()
    dup = dup_check(cand, known, labels, bank_fmt)
    if dup["dup_of"]:
        return {"verdict": "same", "dup_of": dup["dup_of"], "twin_of": None, "why": dup["why"], "by": "dup_check", "check": dup}
    if not dup.get("twin_of"):
        return {"verdict": "new", "dup_of": None, "twin_of": None, "why": dup["why"], "by": "dup_check", "check": dup}
    row = twins()["twins"].get(key)
    ta = None if not row else (str(row["answer"]) if row.get("answer") else None)
    if ta is None:
        if not dry:
            add_twin(key, cand, dup, now, dict(meta or {}))
            r2 = twins()["twins"][key]
            if not r2.get("card"):
                try:
                    import plain_names as PN
                    nm = PN.names()
                except Exception:  # noqa: BLE001
                    nm = {}
                bank_codes = cluster_codes(r2.get("twin_of"), labels, _bank_state())
                _set_row(key, card=card_for(key, r2, nm, known, bank_codes, _due(r2, now)))
            if not (twins()["twins"].get(key) or {}).get("card_id"):
                try:
                    raise_card(key, now)
                except Exception as exc:  # noqa: BLE001 - the twin still waits; the next run raises the card again
                    _set_row(key, card_error=f"{type(exc).__name__}: {str(exc)[:160]}")
        return {"verdict": "twin", "dup_of": None, "twin_of": dup["twin_of"], "why": dup["why"], "by": None, "check": dup}
    if ta == "none":
        return {"verdict": "new", "dup_of": None, "twin_of": dup["twin_of"], "why": f"{row.get('by')} said it is a new bit",
                "by": "person_twin", "check": dup}
    hit = next((c["id"] for c in known or [] if str(c.get("id") or "").upper() == ta), None)
    if hit:
        by = "twin_default" if row.get("by_default") else "person_twin"
        why = (f"nobody answered in {TWIN_WAIT_DAYS} days and the score sat in the upper half of the ask band: the same bit as {hit}"
               if row.get("by_default") else f"a person said it is the same bit as {hit}")
        return {"verdict": "same", "dup_of": hit, "twin_of": dup["twin_of"], "why": why, "by": by, "check": dup}
    return {"verdict": "twin", "dup_of": None, "twin_of": dup["twin_of"], "why": f"the answer names {ta}, not a known cluster: waits",
            "by": None, "check": dup}


# ------------------------------------------------------------------ reading the owner's answer + the unanswered default
def parse_answer(text: str, row: dict, known: list, nm: dict | None = None) -> str | None:
    """The card's answer text (the option label, then ' — ' and his own words) -> "same" | "none" | a cluster id | None (unclear)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    low = t.lower()
    if low.startswith("same"):
        return "same"
    if low.startswith("new"):
        return "none"
    rest = re.split(r"\s+[—-]\s+", t, maxsplit=1)
    words = rest[1] if len(rest) > 1 else re.sub(r"(?i)^another cluster:?[^—]*", "", t)
    m = re.search(r"\b(V-\d{1,3}|NC\d{1,3}|C\d{1,2})\b", words, re.I)
    ids = {str(c.get("id") or "").upper() for c in known or []}
    if m and m.group(1).upper() in ids:
        return m.group(1).upper()
    w = set(re.findall(r"[a-z]{3,}", words.lower())) - STOP
    best, best_s, second = None, 0.0, 0.0
    for c in known or []:
        cw = set(re.findall(r"[a-z]{3,}", plain_cluster(c.get("id"), nm, known).lower())) - STOP
        if not w or not cw:
            continue
        s = len(w & cw) / len(cw)
        if s > best_s:
            best, best_s, second = str(c["id"]).upper(), s, best_s
        elif s > second:
            second = s
    return best if best and best_s >= 0.6 and best_s > second else None


def tick(known: list | None = None, now: datetime | None = None, dry: bool = False) -> dict:
    """Run at the start of both writers (switch on). For every unanswered twin: (1) the owner answered its card -> consumed once
    (resolve_twin); an unclear answer -> one new card asking again; (2) unanswered TWIN_WAIT_DAYS -> upper half of the ask band (same
    known format) = treated as "same" (the card is closed with that note); lower half = keeps waiting, re-raised once per period
    (the open card is bumped once; a card that left the list without an answer gets a new one). Never makes "new" by itself."""
    now = now or _now()
    out = {"answered": [], "unclear": [], "default_same": [], "reraised": [], "cards_raised": []}
    if known is None:
        try:
            import label_clusters as LC
            known = LC.known_clusters()
        except Exception:  # noqa: BLE001
            known = []
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        nm = {}
    rows = twins()["twins"]
    if not rows:
        return out
    try:
        allp = _pb()._read().get("problems") or []
    except Exception:  # noqa: BLE001
        allp = []
    # by id first: the same ask from both writers merges into ONE card (problems' fingerprint), and one answer settles both twins
    by_id = {p.get("id"): p for p in allp}
    by_key = {p.get("key"): p for p in allp if str(p.get("key") or "").startswith("fmt-twin:")}
    for key, row in rows.items():
        if row.get("answer"):
            continue
        p = by_id.get(row.get("card_id")) or by_key.get(row.get("card_key"))
        a = (p or {}).get("answer") or {}
        if a.get("text") and str(a.get("by") or "") in ANSWER_PEOPLE and a.get("at_utc") != row.get("unclear_at"):
            ans = parse_answer(a["text"], row, known, nm)
            if ans:
                out["answered"].append({"key": key, "answer": ans, "by": a.get("by")})
                if not dry:
                    try:
                        resolve_twin(key, ans, by=f"{a.get('by')} (card)", now=now)
                    except ValueError:
                        pass
                continue
            out["unclear"].append({"key": key, "text": a["text"][:120]})
            if not dry:
                k = 1 + len([x for x in row.get("reraised") or [] if str(x).startswith("unclear")])
                _set_row(key, unclear_at=a.get("at_utc"), reraised=list(row.get("reraised") or []) + [f"unclear{k}"])
                if raise_card(key, now, card_key=f"fmt-twin:{key}:unclear{k}"):
                    out["cards_raised"].append(key)
            continue
        if not row.get("card_id") and row.get("card"):   # the first card failed earlier: raise it now (never twice: keyed)
            if not dry and raise_card(key, now):
                out["cards_raised"].append(key)
        at = _ts(row.get("at"))
        if not at:
            continue
        age = (now - at).total_seconds() / 86400
        if age < TWIN_WAIT_DAYS:
            continue
        if upper_half(row):
            out["default_same"].append({"key": key, "twin_of": row.get("twin_of"), "age_days": round(age, 1)})
            if dry:
                continue
            try:
                resolve_twin(key, "same", by=f"default: unanswered {TWIN_WAIT_DAYS} days", now=now, default=True)
            except ValueError:
                continue
            if p and p.get("status") in ("open", "parked"):
                try:
                    _pb().update(p["id"], action="solve", by=CARD_BY,
                                 note=f"Nobody answered in {TWIN_WAIT_DAYS} days: the default applied, the new Reels count as "
                                      f"{plain_cluster(row.get('twin_of'), nm, known)} (no new cluster made)")
                except Exception:  # noqa: BLE001
                    pass
            continue
        period = int(age // TWIN_WAIT_DAYS)
        tag = f"p{period}"
        if tag in (row.get("reraised") or []):
            continue
        out["reraised"].append({"key": key, "period": period})
        if dry:
            continue
        _set_row(key, reraised=list(row.get("reraised") or []) + [tag])
        try:
            if p and p.get("status") in ("open", "parked"):
                if not p.get("bumped_at"):   # the one bump problems allows; after it the Problems list parks it on the daily card
                    _pb().update(p["id"], action="bump", by=CARD_BY,
                                 note=f"Still waiting after {int(age)} days: too close to call alone, nothing is made until you answer")
            elif raise_card(key, now, card_key=f"fmt-twin:{key}:{tag}"):   # no card, or it left the list without his answer
                out["cards_raised"].append(key)
        except Exception:  # noqa: BLE001 - tried again next period
            pass
    return out


def answer_cli(key: str, answer: str, by: str, known: list | None = None) -> dict:
    """The lead's stand-in until a screen exists: python -m core.format_level twin-answer <key> same|new|<cluster> [--by NAME].
    Same consume-once rule as the card; the card is closed with the answer so it leaves the list."""
    if known is None:
        import label_clusters as LC
        known = LC.known_clusters()
    row = twins()["twins"].get(key)
    if not row:
        raise KeyError(f"no possible twin {key!r} (list them: python -m core.format_level twins)")
    a = str(answer or "").strip()
    if a.lower() not in ("same", "new", "none"):
        cid = parse_answer("another — " + a, row, known)
        if not cid:
            raise ValueError(f"{a!r} is not a known cluster (an id like NC21 or its plain name)")
        a = cid
    out = resolve_twin(key, a, by=by)
    if row.get("card_id"):
        try:
            _pb().update(row["card_id"], action="solve", by=f"{by} (relayed on the command line)",
                         note=f"Answered on the command line: {out.get('answer')}")
        except Exception:  # noqa: BLE001
            pass
    return out


# ------------------------------------------------------------------ the dry-run report over the current bank (writes nothing)
def _merge_survivor(a: str, b: str, main: set, vol: dict) -> tuple:
    """(survivor, source, refusal). A main-posting cluster is never a merge source; both main = no merge."""
    if a in main and b in main:
        return None, None, "both are in main posting: never merged"
    if b in main:
        return b, a, None
    if a in main:
        return a, b, None
    return (a, b, None) if (vol.get(a, 0), b) >= (vol.get(b, 0), a) else (b, a, None)


def _results(cid: str, camps: list, st: dict) -> dict:
    import cluster_bank as CB
    res = _resolver(st)
    out = Counter()
    for t in camps or []:
        if isinstance(t, dict) and res(CB._cid(t)) == res(cid):
            r = CB.test_result(t)
            if r:
                out[r] += 1
    return dict(out)


def pair_report(st: dict, labels: dict, inp: dict | None = None, nm: dict | None = None, now=None) -> dict:
    """Which live bank clusters are twins under the new bar (both directions), with what a merge would do. Writes nothing."""
    import cluster_bank as CB
    st = copy.deepcopy(st)
    nm = nm or {}
    live = [c for c in _live_ids(st)]
    rows = {c: _row_of(c, st) for c in live}
    bf = bank_formats(labels, live, st)
    codes = {c: cluster_codes(c, labels, st) for c in live}
    main = set()
    camps, accounts, hold = [], [], {}
    if inp is not None:
        camps, accounts, hold = inp.get("camps") or [], inp.get("accounts") or [], inp.get("hold") or {}
        try:
            main = CB.main_posting(hold, camps)
        except Exception:  # noqa: BLE001
            main = set()
    vol = {}
    if inp is not None:
        for c in live:
            try:
                vol[c] = len(CB.sources(c, {**inp, "st": st}))
            except Exception:  # noqa: BLE001
                vol[c] = 0
    pairs = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            best = None
            for x, y in ((a, b), (b, a)):
                chk = dup_check({"key": x, "dna": rows[x].get("dna") or {}, "codes": codes[x]}, [{"id": y, "dna": rows[y].get("dna") or {}}],
                                labels, bf, bf.get(x))
                hit = chk["dup_of"] or chk["twin_of"]
                if hit and (best is None or chk["score"] > best[1]["score"] or (chk["dup_of"] and not best[1]["dup_of"])):
                    best = (x, chk)
            if not best:
                continue
            chk = best[1]
            surv, src, refusal = _merge_survivor(a, b, main, vol)
            p = {"a": a, "b": b, "name_a": nm.get(a) or a, "name_b": nm.get(b) or b, "kind": "twin" if chk["dup_of"] else "possible twin",
                 "score": chk["score"], "why": chk["why"], "format_a": match_format(bf[a]), "format_b": match_format(bf[b]),
                 "examples_a": codes[a][:2], "examples_b": codes[b][:2], "reels_a": len(codes[a]), "reels_b": len(codes[b]),
                 "survivor": surv, "source": src, "refused": refusal}
            if inp is not None:
                p["effect"] = merge_effect(a, b, surv, src, st, inp, main, now)
            pairs.append(p)
    pairs.sort(key=lambda p: (p["kind"] != "twin", -p["score"]))
    return {"live": live, "formats": bf, "pairs": pairs, "main": sorted(main), "volume": vol}


def _live_ids(st: dict) -> list:
    import cluster_bank as CB
    import vertical_id as _VID
    ids = [str(k).upper() for k in (st.get("discovered") or {})] + ["C2", "C5"] + [str(k).upper() for k in (st.get("catalog_bank") or {})] + list(_VID.approved_verticals().keys())
    out = []
    for c in ids:
        if c not in out and CB.state_of(c, st) in ("watch", "bank", "live_legacy"):
            out.append(c)
    return sorted(out, key=lambda c: (len(c), c))


def _row_of(cid: str, st: dict) -> dict:
    row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == cid), None)
    if row is not None:
        return row
    try:   # catalog clusters (C2, C5) + approved verticals (V-1)
        import cluster_intelligence as CI
        import vertical_id as _VID
        c = next((x for x in CI.dataset().get("clusters") or [] if str(x.get("id") or "").upper() == cid), None)
        if c:
            return {"name": c.get("label"), "dna": c.get("dna") or {}}
        av = _VID.approved_verticals().get(cid)
        if av:
            return {"name": av.get("name"), "dna": {"format": av.get("format"), "desire": av.get("desire"), "bit": av.get("bit")}}
        return {"name": None, "dna": {}}
    except Exception:  # noqa: BLE001
        return {}


def merge_effect(a: str, b: str, surv, src, st: dict, inp: dict, main: set, now=None) -> dict:
    """What a merge of src into surv would do (in memory): test history, per-model holds, sources and the volume gate."""
    import cluster_bank as CB
    camps, accs, hold = inp.get("camps") or [], inp.get("accounts") or [], inp.get("hold") or {}
    out = {}
    for c in (a, b):
        oc = CB.outcomes(c, camps, accs, st)
        res = _results(c, camps, st)
        try:
            models = CB.live_models(inp.get("models"))
        except Exception:  # noqa: BLE001
            models = []
        held_for = [m for m in models if c in CB.held(m, hold)]
        srcs = CB.sources(c, {**inp, "st": st})
        out[c] = {"failed": sorted("/".join(x) for x in oc["failed"]), "passed": sorted("/".join(x) for x in oc["passed"]),
                  "results": res, "held_for": held_for, "sources": len(srcs),
                  "creators": len({r["creator"] for r in srcs if r["bars"] and r["creator"]})}
    flags = []
    ra, rb = out[a]["results"], out[b]["results"]
    a_bad, b_bad = ra.get("fail", 0) > 0, rb.get("fail", 0) > 0
    a_good, b_good = any(ra.get(k) for k in ("pass", "main", "running")), any(rb.get(k) for k in ("pass", "main", "running"))
    if (a_bad and b_good) or (b_bad and a_good):
        flags.append("joins a FAILED cluster with a passed or running one: the failed tests would count against the survivor")
    if set(out[a]["held_for"]) ^ set(out[b]["held_for"]):
        flags.append("held for different models: the hold list names ids, so the merged-away id's hold no longer applies")
    if refused := (surv is None):
        flags.append("both in main posting: no merge")
    after = None
    if surv and src and not refused:
        st2 = copy.deepcopy(st)
        st2.setdefault("merged", {})[src] = {"into": surv, "dry_run": True}
        inp2 = {**inp, "st": st2}
        try:
            now2 = now or _now()
            wr = CB.week_row(surv, inp2, now2)
            fl = CB.flow(surv, inp2, now2)
            b2 = {"weeks": fl, "first_week": CB._first_week(surv, inp2), "have": {"usable": wr["usable"], "creators": wr["creators"]}}
            g = CB.gate({"bank": b2}, now=now2)
            oc2 = CB.outcomes(surv, camps, accs, st2)
            after = {"sources": wr["usable"], "creators": wr["creators"], "gate_pass": g["pass"], "gate_miss": g["miss"],
                     "failed": sorted("/".join(x) for x in oc2["failed"]), "passed": sorted("/".join(x) for x in oc2["passed"])}
        except Exception as exc:  # noqa: BLE001
            after = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
        try:
            g_before = {c: CB.gate({"bank": {"weeks": CB.flow(c, inp, now or _now()), "first_week": CB._first_week(c, inp),
                                              "have": {"usable": out[c]["sources"], "creators": out[c]["creators"]}}}, now=now or _now())["pass"]
                        for c in (a, b)}
            out["gate_before"] = g_before
        except Exception:  # noqa: BLE001
            pass
    return {"sides": out, "after": after, "flags": flags}


def dry_run(out_path: str | None = None) -> dict:
    """The whole read-only report: format table, cluster formats + splits, twins, the other-pile sort, the car re-sort,
    the bank before / after per format. Writes only out_path (a proof file), never a state file."""
    import cluster_bank as CB
    import reel_labels as RL
    labels = RL.load()["labels"]
    st = CB.load()
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        nm = {}
    try:
        inp = CB._live_inputs()
    except Exception as exc:  # noqa: BLE001
        inp = None
        print(f"bank inputs not readable: {exc}", file=sys.stderr)
    pr = pair_report(st, labels, inp, nm)
    live, bf = pr["live"], pr["formats"]
    before = Counter(match_format(bf[c]) for c in live)
    gone = {p["source"] for p in pr["pairs"] if p["kind"] == "twin" and p["source"] and not p["refused"]}
    after = Counter(match_format(bf[c]) for c in live if c not in gone)
    reader = Counter(lab.get("format") for lab in labels.values() if isinstance(lab, dict) and lab.get("format"))
    rep = {"at": _iso(), "table": table(), "proposed": PROPOSED, "not_formats": NOT_FORMATS, "reader_counts": dict(reader.most_common()),
           "closed_counts": dict(Counter(format_of_label(l, c) for c, l in labels.items() if isinstance(l, dict) and l.get("format")).most_common()),
           "clusters": {c: {**bf[c], "name": nm.get(c) or c, "state": CB.state_of(c, st), "volume": pr["volume"].get(c)} for c in live},
           "split": [c for c in live if bf[c]["split"]], "pairs": pr["pairs"], "main": pr["main"],
           "bank_before": dict(before), "bank_after": dict(after), "merged_away": sorted(gone),
           "other_sort": sort_pile(labels, "other"), "car_resort": sort_pile(labels, "car", drop_place=True)}
    if out_path:
        Path(out_path).write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["table", "report", "twins", "twin-answer"])
    ap.add_argument("key", nargs="?")
    ap.add_argument("answer", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--by", default="Vincent (relayed by the lead)")
    a = ap.parse_args()
    if a.cmd == "table":
        print(json.dumps({"on": on(), "formats": table(), "proposed": PROPOSED}, indent=1, ensure_ascii=False))
    elif a.cmd == "twins":
        d = twins()
        print(json.dumps({"twins": {k: {x: r.get(x) for x in ("twin_of", "score", "format", "upper", "at", "answer", "by", "card_id", "origin")}
                                    for k, r in d["twins"].items()}, "same_as": d.get("same_as") or {}}, indent=1, ensure_ascii=False))
    elif a.cmd == "twin-answer":
        if not (a.key and a.answer):
            ap.error("twin-answer needs <key> and same|new|<cluster>")
        try:
            print(json.dumps(answer_cli(a.key, a.answer, a.by), indent=1, ensure_ascii=False, default=str))
        except (KeyError, ValueError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
            sys.exit(2)
    else:
        rep = dry_run(a.out)
        print(json.dumps({k: rep[k] for k in ("bank_before", "bank_after", "merged_away", "split")}, indent=1))


if __name__ == "__main__":
    main()
