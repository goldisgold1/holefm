"""labeller (labeller-1202): the server side of the Labeller agent (HoleBot, Gemini 4 Hydrogen).

Vincent, Dec 2 2026 (plan approved: "Yes i approves"): labelling moves to a Labeller agent that watches each Reel with its sound and
labels it in one pass; paid Whisper / speech reading leaves labelling; the Sorter (core/verticals) stays code: it counts, runs the
birth gate, merges and re-checks nightly, and never re-judges a Reel. Order: Labeller -> Sorter -> Market map. Language is a label,
not a filter. His Dec 2 change (relayed by the coordinator): "a vertical = format + desire. The Labeller does NOT pick a vertical":
it picks ONE format and ONE desire group from closed lists, each with evidence; code computes vertical = format x desire.

One owner per fact:
  the Labeller (agent)     the per-Reel judgment: format, place, desire + evidence, what happens, words, language, US cues
  this module              the save checks, the label write, the label queue + wake rows, the answer-key score
  core/verticals (Sorter)  vertical = format x desire (verticals.assign), counts, the birth gate (R-CLUSTER-BIRTH, R-VERTICAL)
  core/label_key           the answer-key file (state/label_answer_key.jsonl): rows are appended there, never a second key file

Where a save goes (one label store): switch "labeller_live" OFF (default) = the shadow store state/label_shadow.json (side by side
with the old reader, scripts/labeller_shadow.py); ON = state/reel_labels.json under its own lock, after the old timer
(reels-reel-labels.timer) is stopped. Two writers on reel_labels.json at once would lose writes (the old tick saves its whole load).

No model call here, no wake sent here, no spend. CLI:
    python -m core.labeller sheet [--write]       # pick the 30 answer-key Reels for Vincent
    python -m core.labeller score                 # the Labeller against his answer key, per field, counts beside rates
    python -m core.labeller queue [--n 20]        # what the next label batch would hold (dry)
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("LABELLER_STATE_DIR") or ROOT / "state")
LV = 5                                  # the label version this agent writes (lv 4 = the old video reader in core/reel_labels)
REQ_PREFIX = "labeller-"                # only the Labeller's own saves (its workers hand drafts to it; it reviews, then saves)
SWITCH_LIVE = "labeller_live"           # off: saves go to the shadow store
SWITCH_WAKE = "labeller_agent"          # off: no wake rows (the agent does not exist until Vincent creates it)
SHEET_ID = "labeller-key-1202"
BATCH_N = 50                            # GUESS: Reels per wake (one wake = one job, then a new chat)
BATCH_OPEN_H = 24                       # GUESS: a batch not finished in 24 h is offered again
MAX_AGE_DAYS = 90                       # the source age limit (Analyst rule, Oct 26)
UNSURE = "unsure"
NEW = "new"
TIME_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*s\s*:\s*\S")
LANG_RE = re.compile(r"^(?:[a-z]{2}|none|unsure)$")

# The 6 starting seed Latent Conditions (Vincent Dec 9 2026: NOT a frozen closed list — an open Darwinian registry that can
# birth new Latent Conditions via live_desires(), merge similar ones via desire_merges.json, and verify them from Market + Own data).
# Stable keys are preserved for backwards compatibility.
DESIRES = {
    "singled_out_a_personal_invitation_to_him": {
        "n": 1,
        "name": "Feeling personally wanted by her",
        "why": "he feels singled out and personally wanted instead of invisible",
        "signal": "direct eye contact with camera plus a personal line, invite, or tease aimed at him",
        "not_this": "talking to a general crowd or vlogging her day without addressing him",
    },
    "chosen_by_a_woman_who_makes_the_first_move": {
        "n": 2,
        "name": "A hot girl chases him first",
        "why": "he gets effortless male validation without rejection because she initiates or warmly says yes",
        "signal": "she approaches/invites him first in a real-world encounter, or immediately warms up and says yes to his approach",
        "not_this": "solo talking head in her room with no approach/encounter, or rejecting him",
    },
    "uninhibited_sexual_candour": {
        "n": 3,
        "name": "Dirty talk with zero judgment",
        "why": "she matches his dirty mind openly with zero prudishness or judgment",
        "signal": "blunt sexual admission, dirty talk, or suggestive double-meaning joke delivered knowingly",
        "not_this": "mild innocent flirting with no sexual meaning",
    },
    "adored_and_praised_girlfriend_warmth": {
        "n": 4,
        "name": "Girlfriend warmth when he's lonely",
        "why": "he feels comforted, praised, and let into her private everyday life like her man",
        "signal": "affectionate girlfriend warmth/praise, bedtime closeness, or cozy daily-life POV filmed like he is right there with her",
        "not_this": "a punchline comedy skit or cold posing to music",
    },
    "asks_viewer_to_choose_her": {
        "n": 5,
        "name": "Being the prize she tries to impress",
        "why": "he holds the status and leverage as the man she dresses up for and asks to choose or approve",
        "signal": "she asks him to pick between options ('outfit 1 or 2', 'this gift or me') or rate/approve how she looks for him",
        "not_this": "generic 'like and subscribe' engagement bait",
    },
    "makes_viewer_jealous": {
        "n": 6,
        "name": "Winning her over other guys",
        "why": "triggers mate-competition, exclusivity, or possessive pull over rival men",
        "signal": "a rival man/option creates playful jealousy, or she shuts down unwanted guys so being chosen by her feels exclusive",
        "not_this": "her alone with zero rival, ex, or other-guy contrast",
    },
}
SEED_DESIRES = DESIRES
OLD_GROUPS = {   # retired / merged desire groups (Dec 9 2026) — kept for the record; merged via state/desire_merges.json or filtered
    "shows_more_of_her_body": "surface action (visual body reveal), not a standalone male latent condition; filtered as surface_action",
    "funny_relatable_girl": "persona trait, not a male latent condition; filtered as persona_trait",
    "shy_and_awkward": "persona trait, not a male latent condition; filtered as persona_trait",
    "lets_viewer_into_her_day": "merged into adored_and_praised_girlfriend_warmth (Girlfriend warmth when he's lonely)",
    "accepted_by_a_stranger_she_says_yes": "merged into chosen_by_a_woman_who_makes_the_first_move (A hot girl chases him first)",
    "playful_double_meaning_tease": "merged into uninhibited_sexual_candour (Dirty talk with zero judgment)",
}
_NEW_DESIRE_LEAD_BAN = re.compile(r"^(?:she|her|a woman|woman|girl|he and she)\b", re.I)
_NEW_DESIRE_SLOP_BAN = (
    "candour",
    "double meaning",
    "double-meaning",
    "lip-sync",
    "lip sync",
    "skit",
    "thirst trap",
    "outfit rating",
)


def live_desires(state_dir: Path | None = None) -> dict:
    """Open Darwinian desire registry: starts with the 6 SEED_DESIRES and automatically includes every self-born
    approved desire from state/desire_map.json (status == 'approved'), named via state/desire_names.json."""
    out = dict(DESIRES)
    sdir = Path(state_dir) if state_dir is not None else STATE
    dmap = _read(sdir / "desire_map.json", {}) or {}
    dnames = _read(sdir / "desire_names.json", {}) or {}
    for d in dmap.get("desires") or []:
        if not isinstance(d, dict) or d.get("status") != "approved":
            continue
        k = str(d.get("key") or "").strip()
        if not k or k in out:
            continue
        nm = dnames.get(k) if isinstance(dnames.get(k), dict) else {}
        name = str(nm.get("name") or d.get("name") or k.replace("other:", "").replace("_", " ")).strip()
        why = str(nm.get("sells") or d.get("sells") or d.get("name") or name).strip()
        out[k] = {
            "name": name,
            "why": why,
            "signal": "recurring viewer feeling born from market Reels",
            "not_this": "surface action with no emotional pull",
        }
    return out

class Refused(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix="." + p.name, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _switch(name: str) -> bool:
    try:
        import upstream_switches as US
        return bool(US.on(name))
    except Exception:  # noqa: BLE001 - unreadable = off
        return False


def live() -> bool:
    return _switch(SWITCH_LIVE)


# ------------------------------------------------------------------ the closed lists
def formats() -> dict:
    """{key: name}: the live formats (core/format_level.FORMATS) + the body-led ones it proposes (format_level.PROPOSED; the Sorter
    piles them as open ground until Vincent adds the format) + does_not_fit. One home: format_level; nothing is written twice."""
    import format_level as FL
    out = {k: v["name"] for k, v in FL.FORMATS.items()}
    out.update({k: v["name"] for k, v in getattr(FL, "PROPOSED", {}).items()})
    out[FL.DOES_NOT_FIT] = "Does not fit any format"
    return out


def places() -> tuple:
    import reel_labels as RL
    return tuple(RL.PLACES)


def hooks() -> tuple:
    import reel_labels as RL
    return tuple(RL.HOOKS)


def sounds() -> tuple:
    import reel_labels as RL
    return tuple(RL.SOUNDS)


TO_OLD = {"talking": "talking_to_camera", "skit": "pov_skit", "mirror": "mirror", "dance": "dance_trend"}   # format_level reader values


def _key(s) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s or "").lower())).strip("_")[:40]


def _txt(x, n: int) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


def _evidence(field: str, ev, secs: float | None, why: list) -> list:
    """Each item "<second>s: what is seen or heard" (a range "3-5s: ..." is fine). Missing, unnamed or past the end = refused."""
    items = [_txt(x, 200) for x in (ev or []) if _txt(x, 200)] if isinstance(ev, list) else []
    if not items:
        why.append(f"{field}: no evidence (the moment it happens, \"<second>s: what is seen or heard\")")
        return []
    for it in items:
        m = TIME_RE.match(it)
        if not m:
            why.append(f"{field}: {it[:60]!r} does not name the second (\"4s: she says ...\")")
        elif secs and float(m.group(2) or m.group(1)) > float(secs) + 1:
            why.append(f"{field}: {it[:60]!r} is after the Reel ends ({secs:.0f} s)")
    return items[:3]


def check(raw: dict, secs: float | None = None) -> tuple[dict, list]:
    """Pure. The agent's answer -> (the clean label part, the reasons it is refused). An empty list of reasons = it may be saved."""
    why: list = []
    d = raw if isinstance(raw, dict) else {}
    for k in ("vertical", "cluster_guess", "cluster_fits"):
        if k in d:
            why.append(f"{k}: the vertical is computed by code (format x desire); the Labeller never sends it")
    fl = formats()
    fmt = _txt(d.get("format"), 40)
    if fmt not in fl and fmt != UNSURE:
        why.append(f"format {fmt!r} is not on the list ({', '.join(fl)}, or unsure)")
    f_ev = _evidence("format_evidence", d.get("format_evidence"), secs, why)
    dl = live_desires()
    des = _txt(d.get("desire"), 80)
    d_ev = _evidence("desire_evidence", d.get("desire_evidence"), secs, why)
    vf = _txt(d.get("viewer_feeling"), 240)
    new = None
    if des == NEW:
        n = d.get("desire_new") if isinstance(d.get("desire_new"), dict) else {}
        name, diff = _txt(n.get("name"), 80), _txt(n.get("differs"), 300)
        hwiw = _txt(n.get("hwiw"), 200)
        low_name = name.lower()
        if not name or not diff:
            why.append("desire_new: a new desire needs its name and one line on what is different from the live desires")
        elif (
            not (3 <= len(name.split()) <= 10)
            or _NEW_DESIRE_LEAD_BAN.match(name)
            or any(bad in low_name for bad in _NEW_DESIRE_SLOP_BAN)
        ):
            why.append(
                "desire_new.name must describe what the male viewer FEELS (his latent condition, 3-10 plain words), "
                "never 'She ...' surface actions or format gimmicks"
            )
        elif len(diff) < 20:
            why.append("desire_new.differs: say in one line (20+ characters) what is different from the closest desire")
        else:
            new = {"name": name, "differs": diff, "key": _key(name), **({"hwiw": hwiw} if hwiw else {})}
    elif des not in dl and des != UNSURE:
        why.append(f"desire {des!r} is not on the live desire list ({len(dl)} ids, unsure, or new with its line)")
    pl = _txt(d.get("place"), 40)
    if pl not in places():
        why.append(f"place {pl!r} is not on the list ({', '.join(places())})")
    wh = d.get("what_happens") if isinstance(d.get("what_happens"), dict) else {}
    wh = {k: _txt(wh.get(k), 240) for k in ("situation", "central_action", "payoff")}
    for k, v in wh.items():
        if not v:
            why.append(f"what_happens.{k}: missing (describe it, never name it)")
    lang = _txt(d.get("language"), 10).lower()
    if not LANG_RE.match(lang):
        why.append(f"language {lang!r}: a two-letter code (en, es, pt...), none (no speech) or unsure")
    if not isinstance(d.get("words"), str):
        why.append("words: what she says, word for word (\"\" when nothing is said)")
    if not isinstance(d.get("us_cues"), list):
        why.append("us_cues: a list ([] when none)")
    snd = _txt(d.get("sound_type"), 30)
    if snd not in sounds():
        why.append(f"sound_type {snd!r} is not on the list ({', '.join(sounds())})")
    hook = _txt(d.get("hook"), 30)
    if hook not in hooks():
        why.append(f"hook {hook!r} is not on the list ({', '.join(hooks())})")
    if not isinstance(d.get("with_man"), bool):
        why.append("with_man: true or false")
    lab = {"format_closed": fmt, "format_evidence": f_ev,
           "desire": ("other:" + new["key"]) if new else des, "desire_evidence": d_ev,
           **({"viewer_feeling": vf} if vf else {}),
           **({"desire_new": {"name": new["name"], "differs": new["differs"],
                              **({"hwiw": new["hwiw"]} if new.get("hwiw") else {})}} if new else {}),
           "place": pl, "with_man": d.get("with_man") is True, "hook": hook, "sound_type": snd, "language": lang,
           "us_cues": [_txt(x, 60) for x in (d.get("us_cues") or []) if _txt(x, 60)][:5] if isinstance(d.get("us_cues"), list) else [],
           "what_happens": wh, "words": str(d.get("words") or "")[:4000],
           "on_screen_text": [_txt(x, 160) for x in (d.get("on_screen_text") or []) if _txt(x, 160)][:6],
           "actions": [_txt(x, 160) for x in (d.get("actions") or []) if _txt(x, 160)][:8],
           "positioning_cue": _txt(d.get("positioning_cue"), 80)}
    return lab, why


def desire_name(key: str) -> str:
    dl = live_desires()
    return (dl.get(key) or {}).get("name") or ("unsure" if key == UNSURE else str(key or "").replace("other:", "").replace("_", " "))


# ------------------------------------------------------------------ the write path (the connector tool calls save)
def _verticals() -> dict:
    import verticals as VT
    return VT.verticals()


def _source() -> dict:
    return _read(STATE / "sourcing.json", {}) or {}


def _secs(code: str) -> float | None:
    r = (_source().get("reels") or {}).get(code) or {}
    try:
        v = r.get("duration") or (r.get("media") or {}).get("duration_seconds")
        return float(v) if v else None
    except (TypeError, ValueError):
        return None


def _music(code: str, sound_type: str) -> dict:
    import reel_labels as RL
    return RL.music((_source().get("reels") or {}).get(code) or {}, sound_type)


def build(code: str, part: dict, by: str, request_id: str, model: str, now: datetime) -> dict:
    """The stored label: the Labeller's part + the keys old readers parse (format, v, read, transcript, new_pattern, facts) + the
    vertical computed by the Sorter's own assign (never the agent's)."""
    import verticals as VT
    fc = part["format_closed"]
    old = TO_OLD.get(fc, "other")
    if fc == "skit" and part["with_man"]:
        old = "couple_skit"
    wh = part["what_happens"]
    lab = {**part, "lv": LV, "v": 3, "reader": "labeller", "read": "video", "model": _txt(model, 60) or "unknown",
           "format": old, "desire_name": desire_name(part["desire"]),
           "transcript": part["words"], "speech": "heard by the Labeller (no speech-to-text)",
           "new_pattern": {**wh, "key": _key(wh.get("central_action"))},
           "facts": {"what_happened": " ".join(x for x in (wh["situation"], wh["central_action"], wh["payoff"]) if x)[:700],
                     "actions": part["actions"], "on_screen_text": part["on_screen_text"], "frames_seen": []},
           "cluster_fits": [], "by": by, "request_id": request_id, "at": _iso(now)}
    lab["music"] = _music(code, part["sound_type"])
    v = VT.assign(lab, code, _verticals())
    lab["vertical"] = v                                     # derived; the Sorter re-computes it from format + desire every run
    lab["cluster_guess"] = v if not (v.startswith("open:") or v == "unsorted") else "new"   # old readers' key
    return lab


def _store_path() -> Path:
    return STATE / ("reel_labels.json" if live() else "label_shadow.json")


def save(code: str, raw: dict, by: str, request_id: str, model: str = "", now: datetime | None = None) -> dict:
    """Check, then write one label. Refused = nothing written. Returns {"code", "vertical", "store", "desire", "format"}."""
    now = now or _now()
    if not str(request_id or "").startswith(REQ_PREFIX):
        raise Refused(f"only the Labeller saves labels (request_id {REQ_PREFIX}...)")
    if not re.match(r"^[A-Za-z0-9_-]{5,40}$", str(code or "")):
        raise Refused("code: an Instagram Reel code")
    part, why = check(raw, _secs(code))
    if why:
        raise Refused("; ".join(why))
    lab = build(code, part, by, request_id, model, now)
    p = _store_path()
    lock = STATE / (".reel_labels.lock" if p.name == "reel_labels.json" else ".label_shadow.lock")
    with open(lock, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if p.name == "reel_labels.json":
            import reel_labels as RL
            d = RL.load()
            d["labels"][code] = lab
            RL._save(d)
        else:
            d = _read(p, {}) or {}
            d.setdefault("labels", {})[code] = lab
            _write(p, d)
    if part["desire"].startswith("other:"):
        _queue_new_desire(code, part, now)
    _mark_done(code, now)
    return {"code": code, "vertical": lab["vertical"], "store": p.name, "desire": lab["desire"], "format": lab["format_closed"]}


def _queue_new_desire(code: str, part: dict, now: datetime) -> None:
    """A "new" desire waits for the Market bot's weekly name / merge (the existing merger flow); state/label_new_desires.json is
    its inbox. The label keeps desire "other:<key>", which desire_map already counts as an emerging desire."""
    p = STATE / "label_new_desires.json"
    with open(STATE / ".label_new_desires.lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _read(p, {}) or {}
        k = part["desire"][6:]
        row = d.setdefault("desires", {}).setdefault(k, {"name": part["desire_new"]["name"], "differs": part["desire_new"]["differs"],
                                                         "codes": [], "first_at": _iso(now), "state": "waits_merge"})
        if code not in row["codes"]:
            row["codes"].append(code)
        row["last_at"] = _iso(now)
        _write(p, d)


# ------------------------------------------------------------------ the label queue + the wake rows (route: bot id "labeller")
def _queue() -> dict:
    d = _read(STATE / "label_queue.json", {}) or {}
    d.setdefault("batches", {})
    return d


def _labelled() -> set:
    out = set()
    for name in ("reel_labels.json", "label_shadow.json"):
        for c, x in ((_read(STATE / name, {}) or {}).get("labels") or {}).items():
            if isinstance(x, dict) and x.get("lv") == LV:
                out.add(c)
    return out


def _has_video(code: str) -> bool:
    """labeller-1203: the agent watches the server copy; a Reel without one is not offered (it comes back once fetched)."""
    try:
        import reel_observation as RO
        return bool(RO.find_media("ig:" + code))
    except Exception:  # noqa: BLE001
        return False


_DEFAULT_HAS_VIDEO = _has_video


def _video_codes_present():
    """Single-pass index matching RO.find_media('ig:' + code) without O(N) directory walks."""
    try:
        import reel_observation as RO
    except Exception:  # noqa: BLE001
        return None
    codes = set()
    usr_names = []
    comp = RO.ROOT / "competitors"
    if comp.is_dir():
        for f in comp.glob("*/videos/*"):
            if f.suffix.lower() in RO._VIDEO and f.is_file():
                codes.add(f.stem)
    rc = RO.ROOT / "state" / "research" / "cache"
    if rc.is_dir():
        for sub in rc.iterdir():
            if sub.is_dir():
                for f in sub.rglob("*"):
                    if f.suffix.lower() in RO._VIDEO and f.is_file():
                        codes.add(sub.name)
                        break
    mf_path = RO.REEL_SOURCES / "manifest.json"
    try:
        items = (json.loads(mf_path.read_text(encoding="utf-8")).get("items") or {})
        for k, v in items.items():
            if isinstance(k, str) and k.startswith("ig:") and isinstance(v, dict) and v.get("path") and Path(v["path"]).is_file():
                codes.add(k[3:])
    except (OSError, ValueError):
        pass
    if RO.MEDIA.is_dir():
        for f in RO.MEDIA.iterdir():
            if f.suffix.lower() == ".mp4" and f.is_file():
                codes.add(f.stem)
    usr = RO.ROOT / "state" / "usr_media"
    if usr.is_dir():
        usr_names = [f.name for f in usr.rglob("*") if f.suffix.lower() in RO._VIDEO and f.is_file()]
    return codes, usr_names


def todo(now: datetime | None = None, n: int = BATCH_N) -> list:
    """Reels to label next: live Sourcing creators, posted in the last MAX_AGE_DAYS, no Labeller label yet, not in an open batch;
    newest first."""
    now = now or _now()
    src = _source()
    live_h = {h for h, x in (src.get("handles") or {}).items() if not (x or {}).get("removed_at")}
    done = _labelled()
    q = _queue()
    held = {c for b in q["batches"].values() if b.get("state") == "open" for c in b.get("codes") or []}
    t0 = (now - timedelta(days=MAX_AGE_DAYS)).timestamp()
    rows = []
    for c, r in (src.get("reels") or {}).items():
        if c in done or c in held or r.get("creator") not in live_h:
            continue
        try:
            ts = datetime.fromisoformat(str(r.get("posted_at")).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            continue
        if ts >= t0:
            rows.append((ts, c))
    rows.sort(reverse=True)
    if _has_video is _DEFAULT_HAS_VIDEO:
        idx = _video_codes_present()
        if idx is None:
            return []
        codes, usr_names = idx
        out = []
        for _, c in rows:
            if c in codes or (usr_names and any(c in nm for nm in usr_names)):
                out.append(c)
                if len(out) >= n:
                    break
        return out
    out = []
    for _, c in rows:
        if _has_video(c):   # labeller-1203: only Reels whose video is on our server (Instagram age-gates the page)
            out.append(c)
            if len(out) >= n:
                break
    return out


def open_batch(codes: list, now: datetime | None = None, tag: str = "") -> str:
    now = now or _now()
    bid = f"labeller:batch:{_iso(now)}{(':' + tag) if tag else ''}"
    with open(STATE / ".label_queue.lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        q = _queue()
        q["batches"][bid] = {"codes": list(codes), "state": "open", "opened_at": _iso(now), "done": [], **({"tag": tag} if tag else {})}
        _write(STATE / "label_queue.json", q)
    return bid


def _mark_done(code: str, now: datetime) -> None:
    p = STATE / "label_queue.json"
    if not p.exists():
        return
    with open(STATE / ".label_queue.lock", "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        q = _queue()
        hit = False
        for b in q["batches"].values():
            if b.get("state") == "open" and code in (b.get("codes") or []) and code not in b["done"]:
                b["done"].append(code)
                hit = True
                if set(b["done"]) >= set(b["codes"]):
                    b.update(state="done", done_at=_iso(now))
        if hit:
            _write(p, q)


INSTRUCTION = ("You are the Labeller (SOP label-reel). Each item is one batch of Reels: marketing_label_queue gives the Reels and "
               "their videos; watch each with its sound, label it in one pass (one format, one desire, each with the second it "
               "happens), review your workers' drafts, save each with marketing_label_save (request_id labeller-...), then ack. "
               "Never pick a vertical. One wake = one batch, then start a new chat.")


def det_labeller(snap: dict | None = None) -> list:
    """Wake rows for core/wake_events (staged wiring): at most ONE open batch at a time. Off until switch labeller_agent is on."""
    if not _switch(SWITCH_WAKE):
        return []
    now = (snap or {}).get("now") or _now()
    q = _queue()
    for bid, b in sorted(q["batches"].items()):
        if b.get("state") == "open":
            try:
                age_h = (now - datetime.fromisoformat(b["opened_at"].replace("Z", "+00:00"))).total_seconds() / 3600
            except (KeyError, ValueError):
                age_h = 0
            left = len(set(b["codes"]) - set(b.get("done") or []))
            return [{"key": bid + (":again" if age_h > BATCH_OPEN_H else ""), "bot": "labeller", "event": "label_due",
                     "kind": "routine", "ref": bid, "test_id": None, "account": "the market", "cluster": "",
                     "due": now.date().isoformat(), "gone_means": "done",
                     "note": f"Label batch {bid}: {left} Reels left. marketing_label_queue then marketing_label_save each."}]
    codes = todo(now)
    if not codes:
        return []
    bid = open_batch(codes, now)
    return [{"key": bid, "bot": "labeller", "event": "label_due", "kind": "routine", "ref": bid, "test_id": None,
             "account": "the market", "cluster": "", "due": now.date().isoformat(), "gone_means": "done",
             "note": f"Label batch {bid}: {len(codes)} Reels. marketing_label_queue then marketing_label_save each."}]


def batch_view(bid: str | None = None) -> dict:
    """What marketing_label_queue returns: the open batch's Reels with what the agent needs to watch them (link, local video path,
    length, caption, audio name), the lists, and the SOP's name."""
    q = _queue()
    open_b = {k: b for k, b in q["batches"].items() if b.get("state") == "open"}
    if bid is None and open_b:
        bid = sorted(open_b)[0]
    b = q["batches"].get(bid or "") or {}
    reels = _source().get("reels") or {}
    try:
        import reel_observation as RO
        local = lambda c: RO.find_media("ig:" + c)
    except Exception:  # noqa: BLE001
        local = lambda c: None
    out = []
    for c in b.get("codes") or []:
        if c in (b.get("done") or []):
            continue
        r = reels.get(c) or {}
        out.append({"code": c, "url": r.get("url"), "video": (r.get("media") or {}).get("video_small") or (r.get("media") or {}).get("video"),
                    "local_video": str(local(c) or "") or None, "secs": _secs(c), "caption": _txt(r.get("caption"), 600),
                    "audio": r.get("audio"), "creator": r.get("creator")})
    return {"batch": bid, "reels": out, "formats": formats(), "desires": {k: {f: v[f] for f in ("name", "why", "signal", "not_this")}
                                                                          for k, v in live_desires().items()},
            "places": list(places()), "hooks": list(hooks()), "sounds": list(sounds()), "sop": "label-reel"}


# ------------------------------------------------------------------ the answer key (Vincent labels 30) and the score
def sheet_path() -> Path:
    return STATE / "label_key_sheet_1202.json"


def sheet_codes() -> list:
    return list((_read(sheet_path(), {}) or {}).get("codes") or [])


def pick_sheet(labels: dict, src: dict, n: int = 30, seed: int = 1202) -> list:
    """Pure. n Reels for his answer key, spread over the old reader's format and desire, place and creators (max 2 a creator),
    only Reels still in Sourcing (their video can be fetched) and not on the Step 4 sheet (core/label_key.SHEET)."""
    import random
    import label_key as LK
    reels = src.get("reels") or {}
    rng = random.Random(seed)
    cells: dict = {}
    for c, x in sorted((labels or {}).items()):
        if not isinstance(x, dict) or x.get("error") or c not in reels or c in LK.SHEET + LK.SHEET_SWAPS:
            continue
        f = x.get("format_closed") or x.get("format") or "?"
        de = str(x.get("desire") or "none")
        cells.setdefault((f, de.split(":")[0] if de.startswith("other:") else de), []).append(c)
    for v in cells.values():
        rng.shuffle(v)
    order = sorted(cells, key=lambda k: (-len(cells[k]), k))
    picked, per_creator = [], {}
    while len(picked) < n and any(cells.values()):
        for k in order:
            while cells[k]:
                c = cells[k].pop()
                h = str((reels.get(c) or {}).get("creator") or "")
                if per_creator.get(h, 0) < 2:
                    per_creator[h] = per_creator.get(h, 0) + 1
                    picked.append(c)
                    break
            if len(picked) >= n:
                break
    return picked


def import_key(docs: list, by: str = "Vincent", source: str = "labeller-sheet") -> dict:
    """His answers ([{"id": code, "data": {"format", "desire", "place", "desire_new"}}]) -> rows appended to core/label_key's file
    (one answer key), tagged sheet=SHEET_ID. Only Vincent or Elle; only codes on the sheet; closed lists + unsure / new."""
    import label_key as LK
    if by not in LK.PEOPLE:
        raise PermissionError("only Vincent's or Elle's labels make the answer key")
    codes, fl, dl = set(sheet_codes()), formats(), live_desires()
    rows, refused = [], []
    for d in docs or []:
        x = d.get("data") if isinstance(d.get("data"), dict) else d
        code = str(d.get("id") or d.get("code") or "")
        f, de, pl = _txt(x.get("format"), 40), _txt(x.get("desire"), 80), _txt(x.get("place"), 40)
        if code not in codes:
            refused.append((code, "not on the sheet"))
        elif f and f not in fl and f != UNSURE:
            refused.append((code, f"format {f!r} not on the list"))
        elif de and de not in dl and de not in (UNSURE, NEW):
            refused.append((code, f"desire {de!r} not on the list"))
        else:
            row = {"kind": "label", "code": code, "format": f or None, "desire_group": de or None, "place": pl or None,
                   "desire_new": _txt(x.get("desire_new"), 300) or None, "by": by, "at": str(x.get("at") or _iso()),
                   "source": source, "sheet": SHEET_ID, "imported_at": _iso()}
            if LK.is_bot(row):
                refused.append((code, "a bot write (A34)"))
            else:
                rows.append(row)
    if rows:
        LK._append(rows)
    return {"imported": len(rows), "refused": refused}


def score(labels: dict, rows: list | None = None, min_n: int | None = None) -> dict:
    """Per field (format, desire, place): the Labeller's lv 5 label against his newest sheet row. His "unsure" is counted apart,
    never scored; the Labeller's "unsure" where he gave a value counts as a disagreement. "new" agrees with any other:<key>."""
    import label_key as LK
    rows = rows if rows is not None else LK.read_rows()
    min_n = LK.MIN_N if min_n is None else min_n
    key = {}
    for r in rows:
        if r.get("kind", "label") == "label" and r.get("sheet") == SHEET_ID and not LK.is_bot(r):
            key[str(r["code"])] = r
    out = {"at": _iso(), "key_reels": len(key), "fields": {}, "disagree": {}, "not_labelled": []}
    pairs = {"format": ("format", "format_closed"), "desire": ("desire_group", "desire"), "place": ("place", "place")}
    for field, (his_k, lab_k) in pairs.items():
        agree = n = his_unsure = 0
        bad = []
        for code, row in sorted(key.items()):
            lab = (labels or {}).get(code)
            if not (isinstance(lab, dict) and lab.get("lv") == LV):
                if field == "format":
                    out["not_labelled"].append(code)
                continue
            his, mine = row.get(his_k), str(lab.get(lab_k) or "")
            if not his:
                continue
            if his == UNSURE:
                his_unsure += 1
                continue
            n += 1
            ok = (mine.startswith("other:") if his == NEW else mine == his)
            agree += ok
            if not ok:
                bad.append({"code": code, "his": his, "labeller": mine,
                            "evidence": lab.get("desire_evidence" if field == "desire" else "format_evidence")})
        out["fields"][field] = {**LK._rate(agree, n, min_n), "his_unsure": his_unsure}
        out["disagree"][field] = bad
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="the Labeller agent's server side")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--write", action="store_true")
    sub.add_parser("score")
    q = sub.add_parser("queue")
    q.add_argument("--n", type=int, default=BATCH_N)
    ns = ap.parse_args(argv)
    if ns.cmd == "sheet":
        import reel_labels as RL
        codes = pick_sheet(RL.load()["labels"], _source())
        row = {"sheet": SHEET_ID, "codes": codes, "picked_at": _iso(), "how": pick_sheet.__doc__.split("\n")[0]}
        if ns.write:
            _write(sheet_path(), row)
        print(json.dumps(row, indent=1))
    elif ns.cmd == "score":
        lab = dict((_read(STATE / "reel_labels.json", {}) or {}).get("labels") or {})
        lab.update((_read(STATE / "label_shadow.json", {}) or {}).get("labels") or {})
        print(json.dumps(score(lab), indent=1, ensure_ascii=False))
    else:
        print(json.dumps({"would_label": todo(n=ns.n)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
