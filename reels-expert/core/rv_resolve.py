"""fa2-1129 P1: which Reel version on THIS card a bridge job means, when the job's Reel id is not written the way the card writes it.

Why (MEASURED Nov 29, /var/lib/dot-bridge/queue.sqlite events, 30 days): 36 "could not attach to the Reel library: RV does not belong
to this EC" events on 13 jobs. 12 jobs named the version "RV1" while the card's version is "{EC}-RV1"; 1 job named "{EC}-RV1" while
the card's version is the bare "RV1". The bridge's own attach (POST /api/factory/attach, qa "passed" = the job's QA, owner
2026-10-22) then failed and the hand-off rescue attached the same file 2+ h later as "needs_review" (a person's Review hop).
"NEW-RV<n>" is NOT "make the next version": it is the template placeholder the copy cards carry (core/source_pack, core/rv_rename);
core/rv_rename renames it on the card to the next free {EC}-RV<n> and writes that on the card ("rv_renamed" from/to, or a "saved"
event by the rv1128 sweep naming "A -> B") and in state/rv_rename.json. So a job that still says "NEW-RV1" means the version the
rename record names; with no record it is not guessed.

resolve() is pure: it never reads a store and never picks another card. It answers (rv, None) = use this id (unchanged when no rule
applies, so attach_output keeps saying what it says today), or (None, reason) = refuse with that reason.
- the id is on the card: unchanged;
- "RV<n>": "{EC}-RV<n>" when that is on the card; refused as ambiguous when the card also has another version ending in RV<n>
  (a placeholder NEW-RV<n> or a version of another prefix);
- "{EC}-RV<n>" of THIS card: the bare "RV<n>" when only that is on the card;
- "<other card>-RV<n>": refused, it names another card;
- "NEW-RV<n>": the rename record's target when exactly one is recorded and it is on the card; two targets, or a target no longer
  on the card = refused with the reason; no record at all = unchanged (not guessed; the attach refuses as today).
"""
from __future__ import annotations

import json
import re

_BARE = re.compile(r"RV(\d+)")
_NEW = re.compile(r"NEW-RV(\d+)")
_FULL = re.compile(r"(.+)-RV(\d+)")
_PAIR = re.compile(r"(NEW-RV\d+) -> (\S+?)(?:,|$)")


def renames(card: dict, log: list | None = None) -> dict:
    """{placeholder: {targets}} from the card's own history and the rv_rename log entries of this card."""
    out: dict = {}
    ec = str((card or {}).get("id") or "")
    for h in ((card or {}).get("workspace") or {}).get("history") or []:
        if not isinstance(h, dict):
            continue
        if h.get("event") == "rv_renamed":
            pairs = dict(h.get("renamed") or {}) if isinstance(h.get("renamed"), dict) else {}
            if h.get("from") and h.get("to"):
                pairs[str(h["from"])] = str(h["to"])
        elif h.get("event") == "saved" and str(h.get("actor") or "").startswith("rv1128"):
            pairs = dict(_PAIR.findall(str(h.get("actor") or "")))
        else:
            continue
        for a, b in pairs.items():
            out.setdefault(str(a), set()).add(str(b))
    for e in log or []:
        if isinstance(e, dict) and e.get("ec_id") == ec and not e.get("skipped") and not e.get("dry") and e.get("from") and e.get("to"):
            out.setdefault(str(e["from"]), set()).add(str(e["to"]))
    return out


def resolve(ec_id: str, rv_id: str, card: dict | None, log: list | None = None) -> tuple:
    """(rv id to attach, None) or (None, reason). Pure. See the module note."""
    ec, rv = str(ec_id or ""), str(rv_id or "").strip()
    if not card or not rv or card.get("id") != ec:
        return rv, None   # no card / no id: today's behaviour (the attach says what is missing)
    ids = [str(v.get("id")) for v in card.get("variants") or [] if isinstance(v, dict) and v.get("id")]
    if rv in ids:
        return rv, None
    m = _BARE.fullmatch(rv)
    if m:
        want = f"{ec}-RV{m.group(1)}"
        if want not in ids:
            return rv, None
        others = [i for i in ids if i != want and re.search(rf"(?:^|-)RV{m.group(1)}$", i)]
        if others:
            return None, (f"the job names version {rv} but this card has {', '.join([want] + others)}: it is not clear which one;"
                          " not attached (name the full version id)")
        return want, None
    m = _NEW.fullmatch(rv)
    if m:
        to = sorted(renames(card, log).get(rv) or [])
        to_here = [t for t in to if t in ids]
        if len(to_here) == 1 and len(to) == 1:
            return to_here[0], None
        if len(to) > 1:
            return None, f"the placeholder {rv} was renamed more than once on this card ({', '.join(to)}): not attached"
        if to:
            return None, f"the placeholder {rv} became {to[0]}, which is no longer on this card: not attached"
        return rv, None   # no rename record: not guessed; the attach answers as today ("RV does not belong to this EC")
    m = _FULL.fullmatch(rv)
    if m:
        if m.group(1) != ec:
            return None, f"the job's version {rv} belongs to another card ({m.group(1)}), not {ec}: not attached"
        bare = f"RV{m.group(2)}"
        if bare in ids:
            return bare, None
    return rv, None


def _key(out) -> tuple:
    path = re.split(r"[?#]", str(out or ""), 1)[0]
    name = path.rsplit("/", 1)[-1]
    return path, (name if len(name) >= 16 and "." in name else "")


def already_on(variant: dict | None, output: str) -> bool:
    """True when this video file is already this version's output or in its output history (same link, or the same bridge file
    name). Measured Nov 29: the bridge re-tries its pending hand-offs (Nov 13, 17, 26, 28); once ids match, a re-try would put the
    720p bridge link back over the rescue's 1080p copy and turn qa "needs_review" (Review pending, approved or REJECTED) into
    "passed". The route leaves such a version as it is."""
    if not isinstance(variant, dict) or not output:
        return False
    path, name = _key(output)
    for o in [variant.get("output")] + [h.get("output") for h in variant.get("output_history") or [] if isinstance(h, dict)]:
        if not o:
            continue
        p2, n2 = _key(o)
        if p2 == path or (name and n2 == name):
            return True
    return False


def load_log(path) -> list:
    """state/rv_rename.json 'log' entries ([] when unreadable)."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return list((d or {}).get("log") or [])
    except (OSError, ValueError, AttributeError):
        return []
