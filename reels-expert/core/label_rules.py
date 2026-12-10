"""label_rules (sourcing2-1202): free code rules over the Reel labels (core/reel_labels.py). No model call, no Instagram load.

1. SOUND DECIDES "TALKING" (C-SL06). Vincent Nov 30: "the format is determine if the audio evne have spoken word or not".
   A label that says the Reel is talking (old reader format talking_to_camera, video reader format_closed talking) while its own
   sound read says there is no spoken word (sound_type none / trending_song / original_music) contradicts itself: the format is
   not talking. The label keeps what the reader said (format_reader) and why it changed (format_rule); format becomes the
   reader's "none of these" (old "other", closed "does_not_fit"); a vertical join that needs talking is undone (the join
   needs the vertical's format, core/reel_labels.clean_v4). A voice-over has spoken word: not contradicted (left as read).
   Applied at label time by core/reel_labels.clean / clean_v4, and once to the stored labels (fix-talking below).
2. GROWING PILES FIRST (C-SL07). An open pile (verticals.assign "open:<format>|<desire>") that is near the birth line
   (verticals.bars()["vertical_reels"], 80, Vincent "like 80+") gets its Reels labelled / re-read first. An unlabelled Reel's pile
   is her creator's usual open pile (the one most of her labelled Reels sit in). A pile with no desire ("<format>|other") is a
   format, not a vertical in the making: never first. Setting label_pile_first (trend_settings) false = off; NEAR_SHARE is a GUESS.

    python -m core.label_rules fix-talking [--apply]     # dry by default: counts only; --apply writes reel_labels.json under its locks
    python -m core.label_rules piles                     # the open piles by size and which count as near the line
"""
from __future__ import annotations

import argparse
import fcntl
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

NO_VOICE = ("none", "trending_song", "original_music")   # the reader's own sound reads that mean "no spoken word"
OLD_TALKING, CLOSED_TALKING = "talking_to_camera", "talking"
NEAR_SHARE = 0.5   # GUESS: a pile at half the birth line or more (and under it) is "growing"
RULE_BY = "sound rule (C-SL06): no spoken word = not talking"


# ------------------------------------------------------------------ 1. sound decides talking
def talking_contradicted(lab) -> str | None:
    """Why this label's "talking" cannot be true by its own sound read, else None."""
    if not isinstance(lab, dict):
        return None
    talking = lab.get("format") == OLD_TALKING or lab.get("format_closed") == CLOSED_TALKING
    st = str(lab.get("sound_type") or "")
    if talking and st in NO_VOICE:
        return f"sound read '{st}': no spoken word, so the format cannot be talking"
    return None


def apply_sound_rule(lab: dict, vlist: dict | None = None, at: str | None = None) -> bool:
    """In place. True when the label changed. Keeps the reader's words (format_reader); never touches an untalking label.
    vlist = the live verticals ({id: {format}}): a join to a talking vertical is undone (it needs the talking format)."""
    why = talking_contradicted(lab)
    if not why:
        return False
    prev = {"format": lab.get("format")}
    if "format_closed" in lab:
        prev["format_closed"] = lab.get("format_closed")
    talking_v = {k for k, v in (vlist or {}).items() if (v or {}).get("format") == CLOSED_TALKING}
    cg = str(lab.get("cluster_guess") or "")
    if cg in talking_v:
        prev["cluster_guess"] = cg
        lab["cluster_guess"] = "new"
    fits = lab.get("cluster_fits")
    if isinstance(fits, list) and any(isinstance(f, dict) and f.get("id") in talking_v for f in fits):
        prev["cluster_fits"] = fits          # a fit to a talking vertical no longer holds (dup checks read the fits)
        lab["cluster_fits"] = [f for f in fits if not (isinstance(f, dict) and f.get("id") in talking_v)]
    lab["format_reader"] = prev
    lab["format"] = "other"
    if "format_closed" in lab:
        lab["format_closed"] = "does_not_fit"
    lab["format_rule"] = why
    if at:
        lab["format_rule_at"] = at
    return True


def fix_stored(labels: dict, vlist: dict | None = None, at: str | None = None) -> dict:
    """Pure over the labels dict (in place): the rule on every stored label -> {"changed": n, "codes": [...], "by_sound": {...}}."""
    codes, by, fits = [], Counter(), []
    talking_v = {k for k, v in (vlist or {}).items() if (v or {}).get("format") == CLOSED_TALKING}
    for code, lab in (labels or {}).items():
        if isinstance(lab, dict) and not lab.get("error") and lab.get("format"):
            st = str(lab.get("sound_type") or "")
            if apply_sound_rule(lab, vlist, at):
                codes.append(code)
                by[st] += 1
            elif lab.get("format_rule") and isinstance(lab.get("cluster_fits"), list) and isinstance(lab.get("format_reader"), dict) \
                    and any(isinstance(f, dict) and f.get("id") in talking_v for f in lab["cluster_fits"]):
                # fixed before the fits moved too (first apply, Dec 2 03:12 CET): the talking fits follow now
                lab["format_reader"]["cluster_fits"] = lab["cluster_fits"]
                lab["cluster_fits"] = [f for f in lab["cluster_fits"] if not (isinstance(f, dict) and f.get("id") in talking_v)]
                fits.append(code)
    return {"changed": len(codes), "codes": codes, "by_sound": dict(by), "fits_moved": len(fits), "fits_codes": fits}


def _vlist() -> dict:
    try:
        import verticals as VT
        return VT.verticals()
    except Exception:  # noqa: BLE001 - unreadable list = no join is undone (the format rule still applies)
        return {}


def fix_talking(apply: bool = False, log=print) -> dict:
    """The stored labels, once. Under the label job's run lock (a run in progress = come back later: it would save over us)."""
    import reel_labels as RL
    with open(RL.RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "a label run is in progress; try again in a few minutes"}
        with open(RL.LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = RL.load()
            at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            out = fix_stored(d["labels"], _vlist(), at)
            out["applied"] = bool(apply and (out["changed"] or out["fits_moved"]))
            if out["applied"]:
                RL._save(d)
    log(f"sound rule: {out['changed']} stored label(s) said talking with no spoken word {out['by_sound']}; "
        f"{out['fits_moved']} fixed label(s) had talking fits moved"
        + (" -> fixed" if out.get("applied") else " (dry run, nothing written)"))
    return out


# ------------------------------------------------------------------ 2. growing piles first
def piles(labels: dict, vlist: dict | None = None) -> dict:
    """{code: pile} for labelled Reels in open ground ("open:<format>|<desire>")."""
    import verticals as VT
    vlist = vlist if vlist is not None else VT.verticals()
    out = {}
    for code, lab in (labels or {}).items():
        if not isinstance(lab, dict) or lab.get("error") or not lab.get("format"):
            continue
        try:
            p = VT.assign(lab, code, vlist)
        except Exception:  # noqa: BLE001 - one odd label never stops the order
            continue
        if str(p).startswith("open:"):
            out[code] = p
    return out


def pile_ranker(labels: dict, reels: dict, line: int, near_share: float = NEAR_SHARE, pile_of: dict | None = None,
                predicts=None):
    """-> fn(code) -> (0, -size) for a Reel in (or, unlabelled, from a creator usually in) a growing open pile, else (1, 0).
    Growing = near_share x line <= size < line. predicts(label) -> bool: only labels made the way a NEW label is made today say
    where a creator's next Reel will land (an old reader's desire key is never written again, so it predicts nothing; Dec 2
    03:48 CET real run: 8 of 8 Reels taken for an old-desire pile landed in "<format>|other" or C5). A labelled Reel (the re-read)
    is ranked by its own pile. Pure apart from verticals.assign (pile_of passes the piles in, for tests)."""
    pile_of = pile_of if pile_of is not None else piles(labels)
    size = Counter(pile_of.values())
    lo = max(1, int(round(near_share * line)))
    # a pile with no desire ("<format>|other": the video reader writes no desire key) is a format, not a vertical in the making
    growing = {p: n for p, n in size.items() if lo <= n < line and not str(p).endswith("|other")}
    by_creator: dict = {}
    for code, p in pile_of.items():
        if predicts is not None and not predicts((labels or {}).get(code) or {}):
            continue
        cr = str((reels.get(code) or {}).get("creator") or "").lower()
        if cr:
            by_creator.setdefault(cr, Counter())[p] += 1
    usual = {cr: c.most_common(1)[0][0] for cr, c in by_creator.items() if c}

    def rank(code: str) -> tuple:
        try:
            p = pile_of.get(code)
            if p is None:
                p = usual.get(str((reels.get(code) or {}).get("creator") or "").lower())
            n = growing.get(p)
            return (0, -n) if n else (1, 0)
        except Exception:  # noqa: BLE001 - one odd row never breaks the order: as before
            return (1, 0)
    rank.growing = growing      # for the CLI / the report
    return rank


def pile_first_on(s: dict | None) -> bool:
    """trend_settings label_pile_first: absent = on (C-SL07); false / "false" / 0 / "off" = the old order."""
    v = (s or {}).get("label_pile_first", True)
    return not (v is False or str(v).strip().lower() in ("false", "0", "off", "no"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="free code rules over the Reel labels")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fix-talking")
    f.add_argument("--apply", action="store_true")
    sub.add_parser("piles")
    ns = ap.parse_args(argv)
    if ns.cmd == "fix-talking":
        out = fix_talking(apply=ns.apply)
        out["codes"] = out.get("codes", [])[:20]
        print(json.dumps(out, indent=1))
        return 0
    import reel_labels as RL
    import verticals as VT
    labels = RL.load()["labels"]
    src = RL._read(RL.STATE / "sourcing.json", {}) or {}
    line = VT.bars()["vertical_reels"]
    r = pile_ranker(labels, src.get("reels") or {}, line)
    allp = Counter(piles(labels).values())
    print(json.dumps({"line": line, "near_from": max(1, int(round(NEAR_SHARE * line))), "growing": r.growing,
                      "open_piles": dict(allp.most_common(25))}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
