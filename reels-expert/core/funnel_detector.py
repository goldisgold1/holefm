"""Adult-funnel detector (C-SL04) and its answer key (B15). Vincent Nov 30, on the creator door ("save that"):
  1. answer key by Vincent: a yes pile (the 44 creators he added) and a no pile of about 40 look-alike girls who do not sell;
  2. read outside signals per girl (bio link and its kind of address, bio wording, highlight titles, grid);
  3. score each signal against both piles; keep the three or four that separate them;
  4. one yes/no, tested on girls it has not seen: target 90% right, floor 80%;
  5. keeps learning (a confirmed bridge, a girl the fast exit drops, his corrections go into the key).

Answer key (labels are Vincent's only; nothing here invents one):
  yes = state/sourcing.json creators added by Vincent (his 44 of Nov 12: "Jusr add them wtf (the 44 older competitors, to watch the
        market)"), read through core/sourcing.
  no  = state/funnel_key.json "no" (this module is its one writer). add_no() takes Vincent, or a relay (PC Claude / the Chief of Staff)
        carrying his quoted words, the way the yes pile was added. A no-pile girl is never watched or scraped.
Signals are read from STORED data only (no paid call, no page opened): her Sourcing row (bio, bio link, followers, the profile side's
highlights and grid) plus creator_screen's stored profile read (bio, bio link, followers). A no-pile girl has signals only after one
profile read (`read-no`, the existing capped reader creator_screen.reread_profiles: Apify, about $0.0026 a girl); before that her
signals are unknown, never False.
Training is pure: score() counts each signal on both piles (count beside the share); train() keeps the top KEEP signals that separate
by at least MIN_SEP and picks "at least m of them" with the best accuracy; evaluate() judges every girl with a detector trained without
her (leave-one-out). Bar: 90% target, 80% floor. Under MIN_NO read no-pile girls: "waits on the no pile", never a verdict.
Owner of state/funnel_key.json (atomic writes under a lock). Nothing here adds, drops or gates a creator: the door reads none of it yet.
CLI: python -m core.funnel_detector report                                   read only
     python -m core.funnel_detector add-no --by "PC Claude" --words "<his words + ICT time>" @a @b ...
     python -m core.funnel_detector read-no --max-usd 0.20                     PAID (Apify profile reads of the unread no pile)
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FUNNEL_STATE_DIR") or ROOT / "state")
KEY = STATE / "funnel_key.json"
SIGNALS = ("bio_link_funnel", "bio_paid_words", "highlight_paid_words", "has_highlights", "size_band", "reels_heavy_grid")
KEEP = 4             # Vincent Nov 30: "keep the three or four that separate them"
MIN_SEP = 0.2        # GUESS: a signal must be at least 20 points more common on the yes pile than on the no pile
MIN_YES, MIN_NO = 20, 20   # GUESS: fewer read girls in a pile than this = no verdict (leave-one-out on tiny piles means nothing)
TARGET, FLOOR = 0.9, 0.8   # LAUNCH_BRIEF: 90% target, 80% floor
SIZE_BAND = (10_000, 1_400_000)   # the door's follower floor and ceiling (core/creator_feed CFG), the same numbers
MAX_ADD = 60
LABELLERS = ("Vincent",)
RELAYS = ("PC Claude", "Chief of Staff")   # may label only with his quoted words (8+ characters), the way the 44 were added


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ the answer key (B15: his no pile)
class _Locked:
    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(STATE / ".funnel_key.lock", "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.fh.close()


def _load_key() -> dict:
    d = _read(KEY, None)
    if d is None and KEY.exists():
        raise RuntimeError("state/funnel_key.json is unreadable: not overwritten")
    d = d if isinstance(d, dict) else {}
    d.setdefault("schema", "funnel_key.v1")
    d.setdefault("no", {})
    d.setdefault("log", [])
    return d


def _save_key(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    d["log"] = list(d.get("log") or [])[-500:]
    fd, tmp = tempfile.mkstemp(prefix=".funnel_key-", suffix=".tmp", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, KEY)


def _who(person, words: str) -> None:
    if person in LABELLERS:
        return
    if person in RELAYS and len(str(words or "").strip()) >= 8:
        return
    raise PermissionError("only Vincent labels the no pile (or a relay carrying his quoted words)")


def _yes_handles() -> set:
    import sourcing as SO
    return {SO.norm_handle(h) for h, r in (SO.load().get("handles") or {}).items() if (r or {}).get("added_by") == "Vincent"}


def add_no(text, person, words: str = "", now: datetime | None = None) -> dict:
    """B15: Vincent's no pile (look-alike girls who do not sell). Handles or profile links; never watched or scraped."""
    import sourcing as SO
    _who(person, words)
    hs = SO.parse_handles(text)
    if not hs:
        raise ValueError("type a creator's @name or paste a profile link")
    if len(hs) > MAX_ADD:
        raise ValueError(f"at most {MAX_ADD} at a time")
    now = now or _now()
    yes = _yes_handles()
    out = {"added": [], "already": [], "in_yes_pile": []}
    with _Locked():
        d = _load_key()
        for h in hs:
            if h in yes:
                out["in_yes_pile"].append("@" + h)
            elif h in d["no"]:
                out["already"].append("@" + h)
            else:
                d["no"][h] = {"at": _iso(now), "by": str(person), **({"words": str(words)[:500]} if words else {})}
                out["added"].append("@" + h)
        d["log"].append({"at": _iso(now), "by": str(person), "action": "add_no", "handles": ["@" + h for h in hs], **out,
                         **({"words": str(words)[:500]} if words else {})})
        _save_key(d)
    return out


def remove_no(handle, person, words: str = "", now: datetime | None = None) -> dict:
    import sourcing as SO
    _who(person, words)
    h = SO.norm_handle(handle)
    now = now or _now()
    with _Locked():
        d = _load_key()
        if h not in d["no"]:
            raise ValueError(f"@{h or handle} is not in the no pile")
        d["no"].pop(h)
        d["log"].append({"at": _iso(now), "by": str(person), "action": "remove_no", "handles": ["@" + h]})
        _save_key(d)
    return {"removed": "@" + h}


# ------------------------------------------------------------------ signals (stored data only)
def _titles(ps: dict):
    hl = ps.get("highlights")
    if isinstance(hl, list) and hl:
        return [str((x or {}).get("title") or "") for x in hl if isinstance(x, dict)]
    if isinstance(hl, list) and ps.get("highlights_count") == 0:
        return []
    return None


def signals_of(row: dict) -> dict:
    """{signal: True | False | None}; None = not read (never counted as False)."""
    import creator_screen as CS
    r = row if isinstance(row, dict) else {}
    ps = r.get("profile_side") if isinstance(r.get("profile_side"), dict) else {}
    read = "bio" in r or "external_url" in r
    out = dict.fromkeys(SIGNALS)
    if read:
        out["bio_link_funnel"] = CS.link_kind(CS._domain(r.get("external_url"))) in CS.FUNNEL_LINK_KINDS
    if r.get("bio") is not None and "bio" in r:
        out["bio_paid_words"] = bool(CS._text_hints(r.get("bio"), "bio"))
    titles = _titles(ps) if ps else None
    if titles is not None:
        out["highlight_paid_words"] = any(CS._text_hints(t, "highlight") for t in titles)
    if isinstance(ps.get("highlights_count"), int):
        out["has_highlights"] = ps["highlights_count"] > 0
    if isinstance(r.get("followers"), (int, float)) and not isinstance(r.get("followers"), bool):
        out["size_band"] = SIZE_BAND[0] <= int(r["followers"]) <= SIZE_BAND[1]
    grid = [p for p in ps.get("grid") or [] if isinstance(p, dict)]
    if grid:
        out["reels_heavy_grid"] = sum(1 for p in grid if str(p.get("type") or "").lower() in ("reel", "video", "clips")) / len(grid) >= 0.5
    return out


# ------------------------------------------------------------------ training (pure)
def score(yes: list, no: list) -> dict:
    """{signal: {"yes": [k, n], "no": [k, n], "sep": yes share - no share | None}} over the girls whose signal is known."""
    sy, sn = [signals_of(x) for x in yes], [signals_of(x) for x in no]
    out = {}
    for s in SIGNALS:
        ky = [v[s] for v in sy if v[s] is not None]
        kn = [v[s] for v in sn if v[s] is not None]
        sep = (sum(ky) / len(ky) - sum(kn) / len(kn)) if ky and kn else None
        out[s] = {"yes": [sum(ky), len(ky)], "no": [sum(kn), len(kn)], "sep": None if sep is None else round(sep, 6)}
    return out


def _predict(model: dict, row: dict) -> bool:
    sig = signals_of(row)
    return bool(model.get("signals")) and sum(1 for s in model["signals"] if sig.get(s) is True) >= int(model.get("m") or 1)


def _accuracy(model: dict, yes: list, no: list) -> float:
    n = len(yes) + len(no)
    if not n:
        return 0.0
    return (sum(1 for x in yes if _predict(model, x)) + sum(1 for x in no if not _predict(model, x))) / n


def train(yes: list, no: list) -> dict:
    """Keep the top KEEP signals separating by MIN_SEP+, then the rule "at least m of them" with the best accuracy (ties: smaller m)."""
    sc = score(yes, no)
    kept = sorted((s for s in SIGNALS if sc[s]["sep"] is not None and sc[s]["sep"] >= MIN_SEP), key=lambda s: (-sc[s]["sep"], s))[:KEEP]
    best = {"signals": kept, "m": None, "train_accuracy": None, "scores": sc}
    for m in range(1, len(kept) + 1):
        acc = _accuracy({"signals": kept, "m": m}, yes, no)
        if best["train_accuracy"] is None or acc > best["train_accuracy"] + 1e-12:
            best.update(m=m, train_accuracy=round(acc, 6))
    return best


def _verdict(rate: float) -> str:
    if rate >= TARGET - 1e-12:
        return f"passes the {TARGET:.0%} target"
    if rate >= FLOOR - 1e-12:
        return f"passes the {FLOOR:.0%} floor, under the {TARGET:.0%} target"
    return f"under the {FLOOR:.0%} floor: not usable as a gate"


def evaluate(yes: list, no: list) -> dict:
    """Leave-one-out: every girl judged by a detector trained without her. {right, n, rate, yes_right, no_right, verdict}."""
    yr = nr = 0
    for i in range(len(yes)):
        yr += int(_predict(train(yes[:i] + yes[i + 1:], no), yes[i]))
    for i in range(len(no)):
        nr += int(not _predict(train(yes, no[:i] + no[i + 1:]), no[i]))
    n = len(yes) + len(no)
    rate = (yr + nr) / n if n else 0.0
    return {"right": yr + nr, "n": n, "rate": round(rate, 6), "yes_right": [yr, len(yes)], "no_right": [nr, len(no)],
            "verdict": _verdict(rate)}


def report_from(yes: list, no: list, no_labelled: int, no_unread: int = 0) -> dict:
    """The report for given piles (rows with stored signals). no = the READ no-pile girls; no_labelled = all he labelled."""
    sy = score(yes, [])
    out = {"yes": {"n": len(yes), "signals": {s: sy[s]["yes"] for s in SIGNALS}}, "no": {"labelled": no_labelled, "read": len(no),
                                                                                          "unread": no_unread}}
    if no_labelled < MIN_NO:
        out["status"] = (f"waits on the no pile: {no_labelled} of about 40 look-alike girls who do not sell are labelled (needs "
                         f"{MIN_NO}+; Vincent's labels only)")
        return out
    if len(no) < MIN_NO:
        out["status"] = (f"waits for a profile read of {no_unread} no-pile girl(s) (read-no: about ${0.0026 * no_unread:.2f} of Apify "
                         f"reads; needs {MIN_NO}+ read)")
        return out
    if len(yes) < MIN_YES:
        out["status"] = f"waits on the yes pile: {len(yes)} read (needs {MIN_YES}+)"
        return out
    model = train(yes, no)
    out.update(status="scored", model={k: model[k] for k in ("signals", "m", "train_accuracy")}, scores=model["scores"],
               evaluate=evaluate(yes, no))
    return out


# ------------------------------------------------------------------ live piles (read only)
def piles() -> tuple:
    """(yes rows, read no rows, no labelled, no unread) from the live files, read only."""
    import creator_screen as CS
    import sourcing as SO
    hs = SO.load().get("handles") or {}
    yes = []
    for h, r in hs.items():
        if (r or {}).get("added_by") != "Vincent":
            continue
        row = dict(r)
        sp = CS.stored_profile(h) or {}
        for k in ("bio", "external_url", "followers"):
            if row.get(k) in (None, "") and sp.get(k) not in (None, ""):
                row[k] = sp[k]
            if k not in row and k in sp:
                row[k] = sp[k]
        yes.append(row)
    key = _load_key()
    no, unread = [], 0
    for h in key["no"]:
        sp = CS.stored_profile(h)
        if sp:
            no.append({"handle": h, **sp})
        else:
            unread += 1
    return yes, no, len(key["no"]), unread


def report() -> dict:
    yes, no, n_no, unread = piles()
    return {"at": _iso(_now()), **report_from(yes, no, n_no, unread)}


def view(person=None) -> dict:
    """What the Sourcing page shows Vincent: the two piles' sizes, the no list, and where the detector stands."""
    key = _load_key()
    rep = report()
    return {"yes": len(_yes_handles()), "no": len(key["no"]), "no_list": ["@" + h for h in sorted(key["no"])][:100],
            "status": rep.get("status"), "can_label": person in LABELLERS}


def read_no(max_usd: float, log=print) -> dict:
    """PAID: one profile read for each unread no-pile girl, through the existing capped reader (creator_screen.reread_profiles)."""
    import creator_screen as CS
    key = _load_key()
    todo = [h for h in key["no"] if not CS.stored_profile(h)]
    if not todo:
        return {"read": 0, "why": "every no-pile girl is read"}
    return CS.reread_profiles(todo, max_usd, log=log)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["report", "add-no", "read-no"])
    ap.add_argument("handles", nargs="*")
    ap.add_argument("--by", default="")
    ap.add_argument("--words", default="")
    ap.add_argument("--max-usd", type=float, default=None)
    a = ap.parse_args(argv)
    if a.cmd == "report":
        print(json.dumps(report(), indent=1, ensure_ascii=False))
    elif a.cmd == "add-no":
        print(json.dumps(add_no(" ".join(a.handles), a.by, words=a.words), indent=1, ensure_ascii=False))
    else:
        if a.max_usd is None:
            print("read-no spends Apify money: give --max-usd")
            return 2
        print(json.dumps(read_no(a.max_usd), indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
