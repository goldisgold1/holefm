"""Verticals (ap1129 BIRTHGATE, owner Nov 29-30): the cluster level resized and renamed. format -> vertical -> its variations.

Vincent Nov 29-30: "it's useless when a cluster doesn't have enough supply anyway, so what's the point of birthing them?"; "Our goal is
to find good cluster families that have like 80+ volume anyway"; "if we switch to testing only verticals / format then we only have a
few types ... does the cluster thing make sense or do we make verticals now"; "competitors call it verticals".

A VERTICAL is a Reel format carried by one repeatable bit (the model's persona world, the setting, dresses it). It is the unit that is
banked, tested, supplied and judged. Verticals are a CLOSED list like formats: the machine assigns a Reel to one and never makes one.
Today's clusters become VARIATIONS inside a vertical (a tag kept for learning which variation pulls; never tested, supplied or carded
on their own). C2 and C5 are verticals already: their ids do not change. A vertical's id is its anchor cluster's id, so every reader
of cluster ids keeps working; a variation is folded into its vertical through the cluster file's existing merge alias
(st["merged"][variation] = {"into": vertical}), which source_video_fit.resolve / cluster_bank._resolver already follow.

Bars (no number is written twice):
  test minimum   the Nov 25 volume gate, R-BANK-GATE, read through cluster_bank.gate_cfg() / cluster_bank.gate()
  good vertical  R-CLUSTER-BIRTH value "vertical_reels" (Vincent's "like 80+", TARGET); VERTICAL_REELS_FALLBACK until that rule is live

Modes (mode()):
  "verticals"  switch "verticals" on (state/upstream.json, switch only, default off): no writer ever makes a cluster. A new pattern
               JOINS the vertical its Reels sit in, else it is WATCHING (recorded, counted, re-checked each run, never a cluster,
               never on the Board, never in Stage A ranking, never a supply card). An unassigned pile that passes the test minimum
               becomes ONE proposal row for Vincent; only he adds a vertical (approve()).
  "gate"       verticals off, R-CLUSTER-BIRTH live with value "gate": a new cluster is born only when its own Reels pass the test
               minimum (the same gate it would need to be tested); below it the pattern is watching.
  None         the writers run exactly as before (upstream_switches.birth_bar).
This module's one file: state/verticals.json (approved list, watching patterns, joins, proposals). Moves on the cluster file go
through cluster_bank's own audit log (state/bank_actions.json): merge lines undo through cluster_bank.undo -> cluster_merge.unmerge,
watching lines (archived, comes back by the bank's comeback rule) undo through cluster_bank.undo's snapshot. Nothing is deleted.
Free: no model call, no Instagram load. CLI: python -m core.verticals dry [--out FILE] | fold [--apply] | mode
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("VERTICALS_STATE_DIR") or ROOT / "state")
FILE = STATE / "verticals.json"
LOCK = STATE / ".verticals.lock"
SWITCH = "verticals"
RULE = "R-CLUSTER-BIRTH"
VERTICAL_REELS_FALLBACK = 80   # TARGET (Vincent Nov 30 "like 80+"); R-CLUSTER-BIRTH value "vertical_reels" wins once live
MAX_MERGES_RUN = 3             # GUESS: folds into a vertical per run (the nightly market-map merges act only through fold())
MAX_WATCH_RUN = 5              # GUESS: clusters moved to watching per run
JOIN_SHARE = 0.5               # GUESS: more than half of a pattern's labelled Reels in one vertical = it joins that vertical
BY = "server (verticals, R-CLUSTER-BIRTH)"
ON_HOOK = MODE_HOOK = INPUTS_HOOK = LABELS_HOOK = None     # tests
WATCH_KEEP = 2000             # GUESS: watching rows kept (oldest last_seen dropped first)
_MEMO: dict = {}
TTL = 60.0

# The PROPOSED closed list (Nov 30). A vertical = one repeatable bit = a FORMAT (how it is filmed, core/format_level closed list) + a
# DESIRE (what he feels, the approved bank of six in state/market_desire.json bank_list.approved) + a one-line concept. C2 and C5 are
# verticals already (their desire is the confirmed one in market_desire cluster_tags). Vincent approves the list (approve()).
PROPOSED = {
    "C5": {"name": "Direct address", "format": "talking", "desire": "singled_out_a_personal_invitation_to_him",
           "bit": "She talks straight to him: a line, a question or a permission meant only for the viewer."},
    "C2": {"name": "Near-stranger in her space", "format": "skit", "desire": "chosen_by_a_woman_who_makes_the_first_move",
           "bit": "A man she barely knows (neighbour, stranger, delivery) is in her space and she makes the first move.",
           "note": "MEASURED: C2's own labelled Reels read 49 accepted-by-a-stranger, 37 singled-out, 14 chosen; the confirmed tag "
                   "(Oct 29, a close call on 8/7/5/4) says chosen. Owner call: keep chosen, or re-tag C2 to accepted-by-a-stranger."},
}
MAIN = ("C2", "C5")
LEGACY_ALIAS = {"C2": "V-7", "C5": "V-8"}
LEGACY_REVERSE = {"V-7": "C2", "V-8": "C5"}


def canonical_id(cid: str, ap: dict | None = None) -> str:
    """Map legacy cluster ids C2/C5 -> V-7/V-8 when V-7/V-8 are approved verticals."""
    c = str(cid or "").strip().upper()
    mapped = LEGACY_ALIAS.get(c)
    if not mapped:
        return c
    approved = ap if ap is not None else (load().get("approved") or {})
    return mapped if mapped in approved else c
# Formats with no place on the closed list yet (format_level.PROPOSED body-led ones): their Reels are open ground until Vincent adds
# the format. A pile is "format|desire".
PILES = ("outfit", "walk", "pose", "activity", "captions")
SETTING = re.compile(r"\b(bed|bedroom|car|range|shooting|doorstep|door|dinner|table|kitchen|gym|street|public|holiday|halloween|"
                     r"pumpkin|podcast|wall|bar|beach|pool|office|store|wedding|porch)\b", re.I)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# BIRTHGATE phase B: the name a person reads, "format · desire · the bit" (short words; no codes)
# labeller-1202 (Vincent Dec 2, relayed: vertical names = "<format, spelled out> · <desire name>", no catchphrase names)
FORMAT_SHORT = {"talking": "Talking to camera", "skit": "Skit (POV or couple)", "mirror": "Mirror selfie", "dance": "Dance or lip-sync"}
DESIRE_SHORT = {
    "singled_out_a_personal_invitation_to_him": "Feeling personally wanted by her",
    "chosen_by_a_woman_who_makes_the_first_move": "A hot girl chases him first",
    "uninhibited_sexual_candour": "Dirty talk with zero judgment",
    "adored_and_praised_girlfriend_warmth": "Girlfriend warmth when he's lonely",
    "asks_viewer_to_choose_her": "Being the prize she tries to impress",
    "makes_viewer_jealous": "Winning her over other guys",
    "playful_double_meaning_tease": "Dirty talk with zero judgment",
    "accepted_by_a_stranger_she_says_yes": "A hot girl chases him first",
    "lets_viewer_into_her_day": "Girlfriend warmth when he's lonely",
}


def display_name(vid: str, vlist: dict | None = None, desire: bool = True) -> str:
    """Pure over the list. 'C5' -> 'Talking · Singled out · Direct address' (desire=False: 'Talking · Direct address', for anyone
    but Vincent). Unknown id -> the id."""
    _pool = vlist if vlist is not None else {**PROPOSED, **(load().get("approved") or {})}
    _key = str(vid).upper()
    v = _pool.get(_key) or _pool.get(LEGACY_ALIAS.get(_key, "")) or _pool.get(LEGACY_REVERSE.get(_key, ""))
    if not isinstance(v, dict):
        return str(vid)
    parts = [FORMAT_SHORT.get(v.get("format"), str(v.get("format") or "").replace("_", " ").capitalize()),
             _desire_words(v.get("desire")) if desire else None,
             None if v.get("from_pile") else v.get("name")]   # launch1202: a pile's name IS "format · desire": never said twice
    return " · ".join(p for p in parts if p)


# ------------------------------------------------------------------ switch, rule, bars
def on() -> bool:
    if ON_HOOK is not None:
        return bool(ON_HOOK())
    try:
        import upstream_switches as US
        return US.on(SWITCH)
    except Exception:  # noqa: BLE001 - unreadable = off
        return False


def rule_value() -> dict:
    try:
        import upstream_switches as US
        return US.rule_value(RULE) if US.on("cluster_birth") else {}
    except Exception:  # noqa: BLE001
        return {}


def mode() -> str | None:
    """"verticals" | "gate" | None (the writers run as before)."""
    if MODE_HOOK is not None:
        return MODE_HOOK()
    if on():
        return "verticals"
    return "gate" if rule_value().get("gate") == "R-BANK-GATE" else None


def bars() -> dict:
    """{"test": the R-BANK-GATE numbers (cluster_bank.gate_cfg), "vertical_reels": the good-vertical target}."""
    import cluster_bank as CB
    v = rule_value()
    try:
        vr = int(v.get("vertical_reels")) if v.get("vertical_reels") is not None else VERTICAL_REELS_FALLBACK
    except (TypeError, ValueError):
        vr = VERTICAL_REELS_FALLBACK
    return {"test": _gate_cfg(), "vertical_reels": vr,
            "vertical_reels_from": "R-CLUSTER-BIRTH" if v.get("vertical_reels") is not None else "fallback (TARGET, rule not live)"}


def _memo(key, fn):
    import time
    hit = _MEMO.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    v = fn()
    _MEMO[key] = (time.time(), v)
    return v


def inputs() -> dict:
    """The bank inputs (cluster_bank._live_inputs), read once a minute at most (a writer run asks once per group)."""
    if INPUTS_HOOK is not None:
        return INPUTS_HOOK()
    import cluster_bank as CB
    return _memo("inp", CB._live_inputs)


def labels() -> dict:
    if LABELS_HOOK is not None:
        return LABELS_HOOK()
    import reel_labels as RL
    return _memo("labels", lambda: RL.load()["labels"])


def _gate_cfg() -> dict:
    import cluster_bank as CB
    return _memo("cfg", CB.gate_cfg)


# ------------------------------------------------------------------ this module's file
def _paths(state_dir=None) -> tuple:
    """A4: (file, lock, dir) in the caller's state dir (the writer's own), else this module's."""
    if state_dir is None:
        return FILE, LOCK, STATE
    d = Path(state_dir)
    return d / "verticals.json", d / ".verticals.lock", d


def load(state_dir=None) -> dict:
    d = _read(_paths(state_dir)[0], {}) or {}
    for k in ("approved", "watching", "joins", "proposals"):
        d.setdefault(k, {})
    d.setdefault("log", [])
    return d


def _save(d: dict, state_dir=None) -> None:
    f_, _l, dir_ = _paths(state_dir)
    dir_.mkdir(parents=True, exist_ok=True)
    d["log"] = (d.get("log") or [])[-300:]
    w = d.get("watching") or {}
    if len(w) > WATCH_KEEP:
        d["watching"] = dict(sorted(w.items(), key=lambda kv: str((kv[1] or {}).get("last_seen") or ""))[-WATCH_KEEP:])
    fd, tmp = tempfile.mkstemp(prefix=".verticals-", suffix=".tmp", dir=str(dir_))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    try:
        st = f_.stat()
        os.chown(tmp, st.st_uid, st.st_gid)
    except (OSError, AttributeError):
        pass
    os.replace(tmp, f_)


class _Lock:
    def __init__(self, state_dir=None):
        self.f, self.lock, self.dir = _paths(state_dir)

    def __enter__(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.lock, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.fh.close()


def verticals() -> dict:
    """The live closed list: Vincent's approved verticals (V-1..V-8; legacy C2/C5 only if V-7/V-8 absent)."""
    ap = load()["approved"]
    out = {k: dict(v) for k, v in ap.items() if isinstance(v, dict)}
    for c in MAIN:
        canon = LEGACY_ALIAS.get(c)
        if canon and canon in out:
            continue
        out.setdefault(c, dict(PROPOSED[c]))
    return out


FINISH_HOOK = None   # tests


def finish_on(name: str) -> bool:
    """vert_finish (Nov 30): one behaviour setting of the verticals finish, state/upstream.json settings[name]. True only in verticals
    mode and only when the setting is exactly true; absent / unreadable / verticals off = False = as before."""
    if FINISH_HOOK is not None:
        return bool(FINISH_HOOK(name))
    if mode() != "verticals":
        return False
    d = _read(STATE / "upstream.json", {})
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get(name) is True


def is_vertical(cid, st: dict | None = None) -> bool:
    """vert_finish: the id, read through the merge alias (cluster_bank._resolver), is on the live closed list."""
    c = str(cid or "").upper()
    try:
        import cluster_bank as CB
        c = CB._resolver(st if st is not None else CB.load())(c)
    except Exception:  # noqa: BLE001 - unreadable alias = the raw id
        pass
    v = verticals()
    return c in v or LEGACY_ALIAS.get(c, "") in v


def approve(ids: list, person: str, words: str, now: datetime | None = None) -> dict:
    """Vincent only: the closed list becomes these proposed verticals (by anchor id). One log line."""
    if person != "Vincent":
        raise PermissionError("Only Vincent adds a vertical.")
    if len(str(words or "").strip()) < 3:
        raise ValueError("Say in a few words (it is kept on the record).")
    bad = [i for i in ids if str(i).upper() not in PROPOSED]
    if bad:
        raise ValueError(f"not on the proposed list: {bad}")
    with _Lock():
        d = load()
        for i in ids:
            d["approved"][str(i).upper()] = {**PROPOSED[str(i).upper()], "by": person, "at": _iso(now), "words": str(words)[:300]}
        d["log"].append({"at": _iso(now), "kind": "approve", "ids": [str(i).upper() for i in ids], "by": person})
        _save(d)
    return {"approved": sorted(d["approved"])}


def approve_pile(cell: str, person: str, words: str, now: datetime | None = None) -> dict:
    """approve-pile-1201 (Vincent Dec 1 2026: approve() only took C2 / C5, so a pile proposal could never become a vertical).
    Vincent only: a pile proposal "format|desire" joins the closed list as a new vertical (id V-<n>), named in plain words; its Reels
    then sort into it (assign). Approving the same pile again returns the same id. The proposal row is marked approved."""
    if person != "Vincent":
        raise PermissionError("Only Vincent adds a vertical.")
    if len(str(words or "").strip()) < 3:
        raise ValueError("Say in a few words (it is kept on the record).")
    cell = str(cell or "").strip()
    with _Lock():
        d = load()
        prop = (d.get("proposals") or {}).get(cell)
        if not isinstance(prop, dict):
            raise ValueError(f"not a proposed pile: {cell}")
        vid, again = _add_pile(d, cell, prop, person, words, now, "approved", "approve_pile")
        if again:
            return {"id": vid, "approved": sorted(d["approved"]), "again": True}
        _save(d)
    return {"id": vid, "approved": sorted(d["approved"])}


def _add_pile(d: dict, cell: str, prop: dict, by: str, words: str, now, status: str, kind: str) -> tuple:
    """In memory, under the caller's lock: the pile joins the closed list as V-<n> -> (id, already there)."""
    f, _, de = cell.partition("|")
    for vid, v in (d.get("approved") or {}).items():
        if isinstance(v, dict) and v.get("format") == f and v.get("desire") == de:
            return vid, True
    n = 1 + max([int(k[2:]) for k in list(d["approved"]) + list(d.get("archived_verticals") or {})
                 if str(k).startswith("V-") and str(k)[2:].isdigit()] or [0])   # an undone V-n id is never given out again
    vid = f"V-{n}"
    d["approved"][vid] = {"name": proposal_title(cell), "format": f, "desire": de, "bit": "", "from_pile": cell,
                          "volume_at_approval": prop.get("volume"), "by": by, "at": _iso(now), "words": str(words)[:300]}
    prop.update(status=status, vertical=vid, approved_at=_iso(now))
    d["log"].append({"at": _iso(now), "kind": kind, "pile": cell, "vertical": vid, "by": by})
    return vid, False


# ------------------------------------------------------------------ launch1202: verticals approve themselves (Vincent Dec 2 2026)
SELF_SETTING = "vert_self_approve"   # state/upstream.json settings (verticals mode only); absent / not exactly true = off = as before
BY_SELF = "server (R-CLUSTER-BIRTH: passed the birth gate, approved itself)"
SELF_WORDS = ('Vincent, Dec 2 2026: "Wtf those we dont need approval it approve themself , you know what decide the rest yourself '
              'all of it base on our goals visions"')
BANK_HOOK = None   # tests: fn(kind, vid, entry) instead of the bank's audit log + bank entry
AUTOBIRTH_FORMATS = frozenset({"talking", "skit", "pov_skit", "car"})
AUTOBIRTH_JUNK = frozenset({"other", "does_not_fit", "?", ""})


def autobirth_allowed(cell: str) -> bool:
    """Zero-junk auto-birth guard (vert-autobirth-1207): block junk/zero-ICP piles from auto-birth.
    Non-ICP formats (dance, mirror, pose, walk, outfit, etc.) and junk desires (other, other:*, does_not_fit, ?, '')
    stay watching unless Vincent manually approves."""
    if not isinstance(cell, str) or "|" not in cell:
        return False
    fmt, _, des = cell.partition("|")
    fmt, des = fmt.strip().lower(), des.strip().lower()
    if fmt in AUTOBIRTH_JUNK or des in AUTOBIRTH_JUNK or des.startswith("other:"):
        return False
    return fmt in AUTOBIRTH_FORMATS


def self_approve(passing: list, now: datetime | None = None, state_dir=None, dry: bool = False) -> list:
    """A pile proposal that passes the birth gate (R-CLUSTER-BIRTH, measured on this run: passing = sweep_piles' proposals) becomes a
    vertical by itself. Only proposals still waiting ("for Vincent"): a withdrawn or undone one never comes back by itself (Vincent's
    Undo wins; approve_pile stays for his own hand). Each = one log line + one bank notice with Undo + its bank entry (the pile passed the
    same gate a bank entry needs). -> [{"pile", "id", "usable", "creators"}] (dry: what would join, nothing written)."""
    now = now or _now()
    out = []
    with _Lock(state_dir):
        d = load(state_dir)
        for cell in sorted(set(passing or [])):
            if not autobirth_allowed(cell):
                continue
            prop = (d.get("proposals") or {}).get(cell)
            if not isinstance(prop, dict) or prop.get("status") != "for Vincent":
                continue
            vol = prop.get("volume") or {}
            row = {"pile": cell, "name": proposal_title(cell), "usable": vol.get("usable"), "creators": vol.get("creators")}
            if dry:
                out.append({**row, "id": None})
                continue
            vid, again = _add_pile(d, cell, prop, BY_SELF, SELF_WORDS, now, "approved by itself", "self_approve")
            if not again:
                out.append({**row, "id": vid})
        if out and not dry:
            _save(d, state_dir)
    if not dry:
        for r in out:
            _bank_side(r, now, state_dir)
    return out


def _bank_side(r: dict, now: datetime, state_dir=None) -> None:
    """The live writer only (a temp dir never reaches the bank): one done-notice with Undo (kind vertical_added; Vincent only, it names a
    desire) and the bank entry (R-BANK-GATE) so Stage A can offer it. A failure here never undoes the approval (said on stderr)."""
    entry = {"id": f"vertical-{r['id']}", "kind": "vertical_added", "cluster": r["id"], "before": "open ground", "after": "vertical",
             "title_text": f"New vertical added by itself: {r['name']} (its pile passed the birth gate; Undo removes it)",
             "at": _iso(now), "by": BY_SELF, "applied": True, "undone": None,
             "why": f"{r.get('usable', '?')} usable sources from {r.get('creators', '?')} creators passed R-CLUSTER-BIRTH",
             "evidence": {"rule": RULE, "pile": r["pile"], "words": SELF_WORDS}}
    if BANK_HOOK is not None:
        BANK_HOOK("vertical_added", r["id"], entry)
        return
    try:
        import cluster_bank as CB
        here = Path(state_dir) if state_dir is not None else STATE
        if here.resolve() != Path(CB.STATE).resolve():
            return
        CB._log_write(entry=entry)
        CB.enter(r["id"], CB.AUTO, now=now, why="a new vertical: its pile passed the birth gate (R-CLUSTER-BIRTH = R-BANK-GATE)",
                 evidence={"pile": r["pile"], "usable": r.get("usable"), "creators": r.get("creators")})
    except Exception as exc:  # noqa: BLE001
        print(f"verticals.self_approve: {r['id']} approved; bank notice/entry not written ({type(exc).__name__}: {str(exc)[:160]})",
              file=sys.stderr)


def undo_vertical(vid: str, person: str, now: datetime | None = None, state_dir=None) -> dict:
    """Vincent's Undo of a vertical that approved itself (or any V-n): a reversible archive with his name. The row moves to
    archived_verticals (nothing deleted), its pile proposal reads "undone by Vincent" so it never approves itself again, one log line.
    Its Reels go back to open ground on the next sort."""
    if person != "Vincent":
        raise PermissionError("Only Vincent can undo a vertical.")
    now = now or _now()
    vid = str(vid or "").upper()
    if vid in MAIN:
        raise ValueError(f"{vid} is a Production vertical: it is never undone here")
    with _Lock(state_dir):
        d = load(state_dir)
        row = (d.get("approved") or {}).pop(vid, None)
        if not isinstance(row, dict):
            return {"changed": False, "id": vid}
        d.setdefault("archived_verticals", {})[vid] = {**row, "undone_by": person, "undone_at": _iso(now)}
        p = (d.get("proposals") or {}).get(row.get("from_pile"))
        if isinstance(p, dict):
            p.update(status=f"undone by {person}", undone_at=_iso(now))
        d["log"].append({"at": _iso(now), "kind": "vertical_undone", "vertical": vid, "pile": row.get("from_pile"), "by": person})
        _save(d, state_dir)
    return {"changed": True, "id": vid}


# ------------------------------------------------------------------ sorting a Reel: format + desire -> its vertical or open ground
def desire_of(lab: dict) -> str:
    d = str((lab or {}).get("desire") or "")
    return "other" if not d or d.startswith("other:") else d


def cell(lab: dict, code: str | None = None) -> str | None:
    """"format|desire" from fields the label reader already wrote (format_level.format_of_label, free_sort): no model call.
    None = no label / no format yet / too little on the label / fits no format at all (unsorted)."""
    import format_level as FL
    if not isinstance(lab, dict) or not lab.get("format"):
        return None
    if lab.get("lv") == 5:   # labeller-1202 (Vincent Dec 2: "a vertical = format + desire"): the Labeller's two closed picks, as they are;
        f, de = str(lab.get("format_closed") or ""), str(lab.get("desire") or "")   # unsure / does_not_fit never pile
        return None if f in ("", "unsure", FL.DOES_NOT_FIT) or de in ("", "unsure") else f"{f}|{desire_of(lab)}"
    f = FL.format_of_label(lab, code)
    if f == FL.DOES_NOT_FIT:
        b = FL.free_sort(lab, drop_place=(lab.get("format") == "car"))
        f = {"talking": "talking", "skit": "skit", "dance": "dance"}.get(b) or (b if b in PILES else None)
        if f is None:
            return None
    named = _open_pile(lab)   # sourcing2-1202 C-SL05: the reader's own vertical name, merged nightly (switch label_open_lists)
    return f"{f}|{named or desire_of(lab)}"


OPEN_HOOK = None   # tests: fn(lab) -> "n:<key>" | None


def _open_pile(lab: dict) -> str | None:
    """C-SL05: "n:<name key>" from core/open_lists while its switch is on and the reader named the Reel's vertical; else None (the
    pile is format|desire as before)."""
    if OPEN_HOOK is not None:
        return OPEN_HOOK(lab)
    if not ((lab or {}).get("named") or {}).get("vertical"):
        return None
    try:
        import open_lists as OL
        return OL.pile_name(lab) if OL.on() else None
    except Exception:  # noqa: BLE001
        return None


def assign(lab: dict, code: str | None = None, vlist: dict | None = None) -> str:
    """A labelled Reel -> the vertical whose format + desire it has, "open:<format>|<desire>" (open ground) or "unsorted"."""
    vlist = vlist if vlist is not None else PROPOSED
    if isinstance(lab, dict) and lab.get("lv") == 4 and lab.get("cluster_guess") in vlist:
        return lab["cluster_guess"]   # VIDEO lv 4: the label job joined it (reader fit, format + desire matched; no bank key any more)
    c = cell(lab, code)
    if c is None:
        return "unsorted"
    f, _, de = c.partition("|")
    if de.startswith("n:") and de[2:] in vlist:   # C-SL05: the reader's name stands for a vertical on the list: it joins it (same
        return de[2:] if (vlist.get(de[2:]) or {}).get("format") == f else f"open:{f}|other"   # format), never a copy of it
    for vid, v in vlist.items():
        if f"{v.get('format')}|{v.get('desire')}" == c:
            return vid
    return "open:" + c


def vertical_of_codes(codes: list, labels: dict, vlist: dict | None = None) -> dict:
    """{"vertical": id | None, "top", "share", "n", "counts"}: the vertical more than JOIN_SHARE of the labelled Reels sit in."""
    cnt = Counter(assign(labels.get(c), c, vlist) for c in codes or [] if isinstance((labels or {}).get(c), dict))
    n = sum(cnt.values())
    if not n:
        return {"vertical": None, "top": None, "share": 0.0, "n": 0, "counts": {}, "why": "none of its Reels is labelled yet"}
    top, k = cnt.most_common(1)[0]
    ok = k / n > JOIN_SHARE and not top.startswith("open:") and top != "unsorted"
    return {"vertical": top if ok else None, "share": round(k / n, 2), "n": n, "counts": dict(cnt.most_common()), "top": top,
            "why": f"{k} of {n} labelled Reels sort to {top.replace('open:', 'open ground ')}"}


# ------------------------------------------------------------------ volume: the same gate a test needs
def _usable(code: str, inp: dict) -> bool:
    """R-SOURCE-US bars without the cluster fit (a vertical has no DNA fit yet): judged, English or no speech (lang-1201,
    cluster_bank.source_us_ok), 30 s or shorter, not dead."""
    import cluster_bank as CB
    r = (inp.get("recs") or {}).get(code)
    if not isinstance(r, dict) or r.get("status") != "judged" or code in (inp.get("dead") or frozenset()):
        return False
    if not CB.source_us_ok(r.get("us"), media=r.get("media")):   # lang-1201
        return False
    dur = ((inp.get("reels") or {}).get(code) or {}).get("duration") or ((r.get("media") or {}).get("duration_seconds"))
    try:
        return float(dur) <= CB.MAX_S if dur is not None else not CB.unknown_length_blocks()
    except (TypeError, ValueError):
        return not CB.unknown_length_blocks()   # AUDIT_ENG fix 4: an unreadable length is an unknown length


def volume(codes, inp: dict, now: datetime, extra_rows: list | None = None) -> dict:
    """All source Reels, usable, creators, new usable a week (last complete weeks) and the R-BANK-GATE verdict (cluster_bank.gate),
    plus good = all source Reels >= the vertical target. extra_rows = cluster_bank.sources rows of folded clusters (bars kept)."""
    import cluster_bank as CB
    reels = inp.get("reels") or {}
    rows = {}
    for c in codes or []:
        if c not in rows:
            r = reels.get(c) or {}
            rows[c] = {"code": c, "creator": str(r.get("creator") or "").lstrip("@").lower() or None,
                       "posted": CB._ts(r.get("posted_at")) or CB._ts(((inp.get("recs") or {}).get(c) or {}).get("judged_at")),
                       "bars": _usable(c, inp)}
    for x in extra_rows or []:
        if x["code"] not in rows or (x["bars"] and not rows[x["code"]]["bars"]):
            rows[x["code"]] = dict(x)
    cfg = _gate_cfg()
    ws = CB._weeks_back(now, 8)
    weeks = {w: 0 for w in ws}
    first = None
    for r in rows.values():
        if r["bars"] and r["posted"]:
            w = CB.week_key(datetime.fromtimestamp(r["posted"], timezone.utc))
            first = w if first is None or w < first else first
            if w in weeks:
                weeks[w] += 1
    use = [r for r in rows.values() if r["bars"]]
    have = {"usable": len(use), "creators": len({r["creator"] for r in use if r["creator"]})}
    g = CB.gate({"bank": {"weeks": weeks, "first_week": first, "have": have}}, cfg=cfg, now=now)
    b = bars()
    return {"all": len(rows), "usable": have["usable"], "creators": have["creators"],
            "creators_all": len({r["creator"] for r in rows.values() if r["creator"]}),
            "weeks": [weeks[w] for w in ws[-cfg["weeks"]:]], "test_gate": g["pass"], "test_miss": g["miss"],
            "good": len(rows) >= b["vertical_reels"], "good_target": b["vertical_reels"]}


# ------------------------------------------------------------------ the birth gate both writers call
def birth(key: str, codes: list, handles: list, labels: dict, inp: dict | None = None, now: datetime | None = None,
          dry: bool = False, origin: str = "labels") -> dict | None:
    """The ONE birth gate (label_clusters.run, its market-map groups, source_video_fit.discover). None = off: the writer runs as
    before. Else {"verdict": "join" | "watching" | "born", "vertical", "why", "volume"}:
      verticals mode  join the vertical its Reels sit in, else watching; NEVER born (a passing pile -> one proposal row)
      gate mode       born only when its own Reels pass the test minimum, else watching
    A watching pattern is recorded in state/verticals.json (unless dry) and re-checked by the next run of either writer."""
    m = mode()
    if m is None:
        return None
    now = now or _now()
    inp = inp if inp is not None else inputs()
    vol = volume(codes, inp, now)
    if m == "verticals":
        vo = vertical_of_codes(codes, labels, verticals())
        if vo["vertical"]:
            res = {"verdict": "join", "vertical": vo["vertical"], "why": vo["why"], "volume": vol}
        else:
            res = {"verdict": "watching", "vertical": None, "why": vo["why"] + "; it fits no vertical on the list: watching", "volume": vol}
            if vol["test_gate"] and str(vo.get("top") or "").startswith("open:"):
                res["proposal"] = vo["top"][5:]   # open ground that passes the test minimum: ONE proposal row for Vincent
    else:
        if vol["test_gate"]:
            res = {"verdict": "born", "vertical": None, "why": "passes the volume gate it would need to be tested", "volume": vol}
        else:
            res = {"verdict": "watching", "vertical": None, "why": "below the volume gate: " + "; ".join(vol["test_miss"]), "volume": vol}
    if not dry:
        _record(key, res, len(codes), len(set(handles or [])), origin, now)
    return res


def sweep_piles(labels: dict | None = None, inp: dict | None = None, now: datetime | None = None, state_dir=None,
                dry: bool = False) -> dict:
    """piles-1201 (Vincent Dec 1 2026 "lets finish the stuff"; measured: 4 open piles held 137-166 labelled Reels and 0 proposals
    were ever made, because the gate only saw their small fingerprint groups of 2-3 Reels). Every WHOLE open pile (format x desire
    cell) goes through the one birth gate; one that passes the test minimum (R-CLUSTER-BIRTH as written) becomes ONE proposal for Vincent
    (only he adds a vertical). Rows are kept under the key "pile:<cell>"."""
    if mode() != "verticals":
        return {"off": True}
    now = now or _now()
    labels = labels if labels is not None else globals()["labels"]()
    inp = inp if inp is not None else inputs()
    vlist = verticals()
    reels = inp.get("reels") or {}
    cells: dict = {}
    for code, lab in (labels or {}).items():
        if not isinstance(lab, dict) or lab.get("error"):
            continue
        j = assign(lab, code, vlist)
        if str(j).startswith("open:"):
            cells.setdefault(j[5:], []).append(code)
    rows, out = [], {"piles": len(cells), "proposals": []}
    for cell, codes in cells.items():
        handles = sorted({str((reels.get(c) or {}).get("creator") or "").lstrip("@").lower() for c in codes} - {""})
        res = birth("pile:" + cell, codes, handles, labels, inp, now, dry=True, origin="pile")
        if res is None:
            continue
        if res.get("proposal") and not autobirth_allowed(res["proposal"]):
            res.pop("proposal", None)
        rows.append(("pile:" + cell, res, len(codes), len(handles), "pile"))
        if res.get("proposal"):
            out["proposals"].append(res["proposal"])
    if rows and not dry:
        record_many(rows, now, state_dir=state_dir)
    if finish_on(SELF_SETTING):   # launch1202: a passing pile approves itself (dry: listed under "self_approve" only)
        out["self_approve"] = self_approve(out["proposals"], now, state_dir=state_dir, dry=dry)
    return out


def _record(key: str, res: dict, n: int, h: int, origin: str, now: datetime) -> list:
    return record_many([(key, res, n, h, origin)], now)


def record_many(items: list, now: datetime | None = None, state_dir=None) -> list:
    """One lock and one write for a whole writer run: items = [(key, result, reels, creators, origin)]. -> the keys that JOINED a
    vertical for the first time (the writer logs those once)."""
    now = now or _now()
    new_joins = []
    with _Lock(state_dir):   # A4: the writer's own state dir (a test on a temp dir never reaches the live file)
        d = load(state_dir)
        for key, res, n, h, origin in items:
            if res.get("verdict") == "join" and d["joins"].get(key, {}).get("vertical") != res["vertical"]:
                new_joins.append(key)
            _apply(d, key, res, n, h, origin, now)
        _proposal_notices(d, now, state_dir)   # PN: one done-notice a day for a new proposal (live writer only)
        _save(d, state_dir)
    return new_joins


NOTICES_PER_DAY = 1   # TARGET (owner Nov 30: "cap one per day")


def proposal_title(cell: str) -> str:
    """Plain words for a proposal: 'Talking · Tease' (no keys, no codes)."""
    f, _, de = str(cell or "").partition("|")
    fs = FORMAT_SHORT.get(f, f.replace("_", " ").capitalize())
    ds = _desire_words(de)
    return f"{fs} · {ds}" if ds else fs


def _desire_words(de: str) -> str:
    """A pile's second part in plain words: a desire key, or (C-SL05) the reader's own vertical name "n:<key>"."""
    if str(de or "").startswith("n:"):
        try:
            import open_lists as OL
            return OL.display(de)
        except Exception:  # noqa: BLE001
            return str(de)[2:].replace("_", " ").capitalize()
    try:   # labeller-1202: the plain desire names (core/labeller.DESIRES, Vincent Dec 2) win over the old short words
        import labeller as LB
        dl = LB.live_desires()
        if de in dl:
            return dl[de]["name"]
    except Exception:  # noqa: BLE001
        pass
    return DESIRE_SHORT.get(de, str(de or "").replace("_", " ").capitalize())


def _proposal_notices(d: dict, now: datetime, state_dir=None) -> list:
    """PN: for proposals with no notice yet, raise at most NOTICES_PER_DAY a day as bank done-notices (kind proposal, Undo).
    Only when this run writes the live state (the bank's own dir): a test or a copy never reaches the bank's notices."""
    import cluster_bank as CB
    here = Path(state_dir) if state_dir is not None else STATE
    try:
        if here.resolve() != Path(CB.STATE).resolve():
            return []
    except OSError:
        return []
    day = _iso(now)[:10]
    sent = sum(1 for x in d.get("log") or [] if x.get("kind") == "proposal_notice" and str(x.get("at", ""))[:10] == day)
    out = []
    for cell, p in sorted((d.get("proposals") or {}).items(), key=lambda kv: str((kv[1] or {}).get("at") or "")):
        if sent >= NOTICES_PER_DAY:
            break
        if not isinstance(p, dict) or p.get("notice_id") or str(p.get("status") or "").startswith("withdrawn"):
            continue
        title = proposal_title(cell)
        vol = p.get("volume") or {}
        entry = {"id": f"proposal-{cell}", "kind": "proposal", "cluster": cell, "before": "open ground", "after": "proposed",
                 "title_text": f"New vertical proposed: {title} (open ground passed the volume gate; only you add a vertical)",
                 "at": _iso(now), "by": BY, "applied": True, "undone": None,
                 "why": f"{vol.get('usable', '?')} usable sources from {vol.get('creators', '?')} creators; weeks {vol.get('weeks')}",
                 "evidence": {"rule": RULE, "volume": vol}}
        CB._log_write(entry=entry)
        p["notice_id"] = entry["id"]
        d.setdefault("log", []).append({"at": _iso(now), "kind": "proposal_notice", "pile": cell})
        sent += 1
        out.append(entry["id"])
    return out


def withdraw_proposal(cell: str, by: str, now: datetime | None = None, state_dir=None) -> bool:
    """Undo of a proposal notice: the proposal stays on record, withdrawn."""
    now = now or _now()
    with _Lock(state_dir):
        d = load(state_dir)
        p = (d.get("proposals") or {}).get(cell)
        if not isinstance(p, dict):
            return False
        p["status"] = f"withdrawn by {by}"
        p["withdrawn_at"] = _iso(now)
        d["log"].append({"at": _iso(now), "kind": "proposal_withdrawn", "pile": cell, "by": by})
        _save(d, state_dir)
    return True


def _apply(d: dict, key: str, res: dict, n: int, h: int, origin: str, now: datetime) -> None:
    if True:   # one pattern's row: join / watching / gone (born goes on to the writer's own checks)
        if res["verdict"] == "join":
            if d["joins"].get(key, {}).get("vertical") != res["vertical"]:
                d["joins"][key] = {"vertical": res["vertical"], "at": _iso(now), "origin": origin, "why": res["why"][:200]}
                d["log"].append({"at": _iso(now), "kind": "join", "key": key, "vertical": res["vertical"], "reels": n})
            d["watching"].pop(key, None)
        elif res["verdict"] == "watching":
            w = d["watching"].get(key) or {"first_seen": _iso(now), "origin": origin}
            w.update(last_seen=_iso(now), reels=n, creators=h, usable=res["volume"]["usable"], weeks=res["volume"]["weeks"],
                     why=res["why"][:240], checks=int(w.get("checks") or 0) + 1)
            d["watching"][key] = w
            if res.get("proposal") and res["proposal"] not in d["proposals"]:
                d["proposals"][res["proposal"]] = {"at": _iso(now), "key": key, "volume": res["volume"], "status": "for Vincent"}
                d["log"].append({"at": _iso(now), "kind": "proposal", "pile": res["proposal"], "key": key})
        else:
            d["watching"].pop(key, None)


# ------------------------------------------------------------------ the fold: today's clusters -> variations of a vertical
def _protected(cid: str, inp: dict, st: dict) -> str | None:
    import cluster_bank as CB
    res = CB._resolver(st)
    main = CB.main_posting(inp.get("hold"), inp.get("camps"))
    if cid in MAIN or cid in main:
        return "main posting"
    if any(res(CB._cid(t)) == cid and CB.test_result(t) == "running" for t in inp.get("camps") or []):
        return "in a running test"
    return None


def fold_plan(st: dict, labels: dict, inp: dict, now: datetime, vlist: dict | None = None, names: dict | None = None) -> list:
    """Pure over its inputs. One row per live cluster: keep (a vertical, or protected), variation (merge into its vertical),
    watching (fits no vertical, below the bar). C2, C5, main posting and running tests are never moved."""
    import cluster_bank as CB
    import format_level as FL
    vlist = vlist if vlist is not None else PROPOSED
    names = names or {}
    live = FL._live_ids(st)
    rows = []
    for c in live:
        codes = FL.cluster_codes(c, labels, st)
        srcs = CB.sources(c, {**inp, "st": st})
        own = volume(codes, inp, now, extra_rows=srcs)
        vo = vertical_of_codes(codes, labels, vlist)
        drow = (st.get("discovered") or {}).get(c) or {}
        nm = names.get(c) or drow.get("name") or c
        dna = " ".join(str(v) for v in (drow.get("dna") or {}).values())
        setting = sorted({m.lower() for m in SETTING.findall(str(drow.get("name") or "") + " " + dna)})
        row = {"cluster": c, "name": nm, "labelled": len(codes), "volume": own, "sorts_to": vo, "setting_words": setting,
               "created": drow.get("created_at")}
        prot = _protected(c, inp, st)
        if c in vlist:
            row.update(verdict="vertical", into=None, why=("main posting, id unchanged" if c in MAIN else "anchor of its vertical")
                       + (f" ({prot})" if prot and c not in MAIN else ""))
        elif prot:
            row.update(verdict="untouched", into=vo["vertical"], why=f"{prot}: never moved" +
                       (f"; it belongs to {vo['vertical']} when the test ends" if vo["vertical"] else ""))
        elif vo["vertical"]:
            row.update(verdict="variation", into=vo["vertical"], why=vo["why"],
                       production_pool=vo["vertical"] in MAIN)
        else:
            row.update(verdict="watching", into=None, why=vo["why"] + "; fits no vertical on the list")
        rows.append(row)
    return rows


def _merge(src: str, into: str, why: str, now: datetime) -> dict:
    """One fold = one merge alias + one cluster_bank audit line (kind merge, so cluster_bank.undo -> cluster_merge.unmerge)."""
    import cluster_bank as CB
    import source_video_fit as SVF
    aid = f"merge-{src}-{into}-{CB.week_key(now)}"
    if any(x.get("id") == aid and x.get("applied") and not x.get("undone") for x in CB._log()["actions"]):
        return {"applied": False, "why": "already folded this week"}
    st = SVF.cluster_state()
    entry = {"id": aid, "kind": "merge", "cluster": src, "into": into, "before": CB.state_of(src, st), "after": "merged",
             "snap": {"merged": None}, "at": CB._iso(now), "by": BY, "why": f"variation of the vertical {into}: {why[:200]}",
             "evidence": {"rule": RULE}, "applied": False, "undone": None}
    CB._log_write(entry=entry)
    with SVF._StoreLock():
        st = SVF.cluster_state()
        st["merged"][src] = {"into": into, "at": CB._iso(now), "by": BY, "action": aid, "shared": [],
                             "evidence": f"verticals fold (R-CLUSTER-BIRTH): {why[:300]}"}
        SVF._dump(SVF.CLUSTERS, st)
    SVF._log_cluster(f"FOLD {src} -> {into} (variation of the vertical; undo: cluster_bank.undo {aid}): {why[:200]}")
    CB._log_write(update={"id": aid, "applied": True})
    return {"applied": True, "action": aid}


def fold(apply: bool = False, now: datetime | None = None, inputs: dict | None = None, labels: dict | None = None,
         production_ok: bool = False) -> dict:
    """The reversible fold. Dry by default. Live only with the switch on (verticals mode), capped (MAX_MERGES_RUN folds and
    MAX_WATCH_RUN watching moves a run). A fold into C2 / C5 adds that variation's sources to Production's pool: held unless
    production_ok (Vincent's OK). Each move is one cluster_bank audit line, undone with cluster_bank.undo(action_id, "Vincent")."""
    import cluster_bank as CB
    import reel_labels as RL
    import source_video_fit as SVF
    now = now or _now()
    inp = inputs or CB._live_inputs()
    st = inp.get("st") or CB.load()
    labels = labels if labels is not None else RL.load()["labels"]
    vlist = verticals() if on() else PROPOSED
    plan = fold_plan(st, labels, inp, now, vlist)
    out = {"mode": mode(), "applied": [], "held": [], "plan": plan}
    if not apply:
        return out
    if mode() != "verticals":
        out["refused"] = "the verticals switch is off: dry run only"
        return out
    merges = watch = 0
    for r in plan:
        if r["verdict"] == "variation":
            if r.get("production_pool") and not production_ok:
                out["held"].append({"cluster": r["cluster"], "into": r["into"], "why": "adds its sources to Production's pool: Vincent's OK"})
                continue
            if merges >= MAX_MERGES_RUN:
                out["held"].append({"cluster": r["cluster"], "into": r["into"], "why": f"cap {MAX_MERGES_RUN} folds a run"})
                continue
            if r["cluster"] in set(SVF.protected()):
                out["held"].append({"cluster": r["cluster"], "why": "a test uses it (protected)"})
                continue
            res = _merge(r["cluster"], r["into"], r["why"], now)
            merges += bool(res.get("applied"))
            out["applied"].append({"cluster": r["cluster"], "into": r["into"], **res})
        elif r["verdict"] == "watching":
            if watch >= MAX_WATCH_RUN:
                out["held"].append({"cluster": r["cluster"], "why": f"cap {MAX_WATCH_RUN} watching moves a run"})
                continue
            a = CB._do("watching", r["cluster"], "archived", BY, "watching: " + r["why"][:200] + " (comes back by itself when it passes the gate)",
                       {"volume": r["volume"], "rule": RULE}, now)
            watch += bool(a)
            if a:
                SVF._log_cluster(f"WATCHING {r['cluster']} (below the bar, fits no vertical; undo: cluster_bank.undo {a.get('id')}): {r['why'][:160]}")
            out["applied"].append({"cluster": r["cluster"], "watching": bool(a), "action": (a or {}).get("id")})
    return out


# ------------------------------------------------------------------ the dry run Vincent reads
def dry_run(now: datetime | None = None) -> dict:
    """Everything read-only: the proposed list with volumes, the fold of today's clusters, the unsorted pile, twins. Writes nothing."""
    import cluster_bank as CB
    import format_level as FL
    import reel_labels as RL
    now = now or _now()
    labels = RL.load()["labels"]
    inp = CB._live_inputs()
    st = copy.deepcopy(inp.get("st") or CB.load())
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        nm = {}
    sorts = {c: assign(l, c) for c, l in labels.items() if isinstance(l, dict)}
    plan = fold_plan(st, labels, inp, now, PROPOSED, nm)
    vt = {}
    for vid, v in PROPOSED.items():
        codes = [c for c, s in sorts.items() if s == vid]
        members = [vid] + [r["cluster"] for r in plan if r.get("into") == vid and r["verdict"] in ("variation", "untouched")]
        srcs = []
        for m in members:
            srcs += CB.sources(m, {**inp, "st": st})
        vt[vid] = {**v, "members": members, "labelled": len(codes), "volume": volume(codes, inp, now, extra_rows=srcs),
                   "variations": dict(Counter(str(labels[c].get("cluster_guess") or "new").upper() for c in codes).most_common(8))}
    # the format x desire grid: every cell, its volume, the vertical placed on it or open ground
    reels = inp.get("reels") or {}
    cells: dict = {}
    for c, l in labels.items():
        k = cell(l, c) if isinstance(l, dict) else None
        if k:
            cells.setdefault(k, []).append(c)
    grid = {}
    for k, codes in sorted(cells.items(), key=lambda kv: -len(kv[1])):
        vid = next((v for v, row in PROPOSED.items() if f"{row['format']}|{row['desire']}" == k), None)
        views = sum(int((reels.get(c) or {}).get("views") or (reels.get(c) or {}).get("plays") or 0) for c in codes)
        grid[k] = {"vertical": vid, "labelled": len(codes), "views": views, "volume": volume(codes, inp, now)}
    unsorted = sum(1 for s_ in sorts.values() if s_ == "unsorted")
    failed = sum(1 for l in labels.values() if isinstance(l, dict) and not l.get("format"))
    pr = FL.pair_report(st, labels, None, nm)
    return {"at": _iso(now), "bars": bars(), "verticals": vt, "grid": grid, "unsorted_labelled": unsorted - failed,
            "failed_reads": failed, "labelled": len(sorts) - failed, "sourcing_reels": len(reels),
            "never_labelled": sum(1 for c in reels if c not in labels), "judged": len(inp.get("recs") or {}),
            "fold": plan, "mapping": mapping(st, plan), "twins": [{k: p[k] for k in ("a", "b", "kind", "score", "why")} for p in pr["pairs"]],
            "resort": _resort_counts()}


def mapping(st: dict, plan: list) -> dict:
    """Every cluster id ever written (discovered, merged, archived, catalog C1..C11) -> its vertical, or "unsorted". History stays
    readable: a past test or ledger row keyed by an old id reads under the vertical through this map (and the merge alias once folded)."""
    import cluster_bank as CB
    res = CB._resolver(st)
    ids = {str(k).upper() for k in (st.get("discovered") or {})} | {str(k).upper() for k in (st.get("merged") or {})}         | {str(k).upper() for k in (st.get("archived") or {})} | {f"C{i}" for i in range(1, 12)}
    by = {r["cluster"]: r for r in plan}
    out = {}
    for c in sorted(ids, key=lambda x: (x[:2] == "NC", len(x), x)):
        r = by.get(c)
        if c in PROPOSED:
            out[c] = {"vertical": c, "how": "is a vertical (id unchanged)"}
        elif r and r.get("into"):
            out[c] = {"vertical": r["into"], "how": f"{r['verdict']}: {r['why'][:120]}"}
        elif res(c) != c:
            t = res(c)
            out[c] = {"vertical": t if t in PROPOSED else (by.get(t) or {}).get("into") or "unsorted",
                      "how": f"merged into {t} before (Oct 27)"}
        elif r:
            out[c] = {"vertical": "unsorted", "how": f"{r['verdict']}: {r['why'][:120]}"}
        else:
            out[c] = {"vertical": "unsorted", "how": "archived, no labelled Reels: open ground until its Reels are sorted"}
    return out


def _resort_counts() -> dict:
    try:
        import format_resort as FR
        rows = (_read(FR.path(), {}) or {}).get("rows") or {}
        return {"resorted": len(rows)}
    except Exception:  # noqa: BLE001
        return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["dry", "fold", "mode", "piles", "self-approve"])
    ap.add_argument("--out")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if a.cmd == "piles":   # piles-1201: --apply writes the pile rows and proposals; without it, read only
        print(json.dumps(sweep_piles(dry=not a.apply), indent=1, ensure_ascii=False))
    elif a.cmd == "self-approve":   # launch1202: the gate measured now; without --apply, read only (what would join)
        res = sweep_piles(dry=True)
        passing = res.get("proposals") or [] if isinstance(res, dict) else []
        if a.apply and not finish_on(SELF_SETTING):
            print(json.dumps({"refused": f"setting {SELF_SETTING} is off", "passing": passing}, indent=1))
        else:
            print(json.dumps({"passing": passing, "joined" if a.apply else "would_join":
                              self_approve(passing, dry=not a.apply)}, indent=1, ensure_ascii=False))
    elif a.cmd == "mode":
        print(json.dumps({"mode": mode(), "bars": bars(), "verticals": sorted(verticals())}, indent=1))
    elif a.cmd == "dry":
        rep = dry_run()
        txt = json.dumps(rep, indent=1, ensure_ascii=False, default=str)
        if a.out:
            Path(a.out).write_text(txt, encoding="utf-8")
        print(txt[:4000])
    else:
        print(json.dumps(fold(apply=a.apply), indent=1, ensure_ascii=False, default=str)[:6000])


if __name__ == "__main__":
    main()
