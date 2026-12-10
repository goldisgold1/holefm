"""open_lists (C-SL05, sourcing2-1202): formats and verticals are lists that grow. The reader names what it sees, then says
"same as X" or "new"; the machine questions itself and merges each night.

Vincent Nov 30: "The format isnt suppose to be strictly choose tho , it can choose or add a new formats and merge and question itself
and merge if it just thought if sth new ... So are verticals". Dec 2: "its not suppose to sort into prewritten stuff we dont know
rhat it suppose to look at the market as a human a nd thi k about what to call them and if they exist it merge".

  READER  (core/reel_labels, video reader, switch on): for each dimension it writes its OWN name (2-5 plain words), a one-line
          meaning and the moments that show it FIRST, then same_as = a name already on the list when it is really the same thing,
          else "new". The list's names are shown as things to match, never as boxes. -> label["named"][dim].
  NIGHTLY (core/label_clusters.run, switch on; nightly()):
    1 GROUP     the readers' "new" names, by their words (names that share most words are one name; the bigger one keeps it)
    2 QUESTION  each group is questioned before it may stand: more than half of its Reels said "same as X" -> merged into X;
                or more than half of its Reels already sit in X by their closed read -> merged into X ("it existed").
                Every earlier merge is questioned again each night: when most of its Reels now say otherwise, it is undone.
    3 BIRTH     format: a group that survived with BIRTH_REELS+ Reels from BIRTH_CREATORS+ creators joins the list by itself
                (logged; Vincent can Undo). vertical: its name becomes the pile's name and goes through the ONE birth gate
                (core/verticals.sweep_piles -> R-CLUSTER-BIRTH; a passing pile approves itself, Vincent can Undo).
  Only the two dimensions in DIMS exist here: adding a whole new dimension stays Vincent's (never made by this code).
State: state/open_lists.json (this module is its only writer). Switch: upstream_switches "label_open_lists" (absent = off: the reader,
the nightly job and the piles run exactly as before). Free: no model call.
    python -m core.open_lists nightly [--dry] | show
"""
from __future__ import annotations

import argparse
import fcntl
import json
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
STATE = Path(os.environ.get("OPEN_LISTS_STATE_DIR") or ROOT / "state")
SWITCH = "label_open_lists"
DIMS = ("format", "vertical")
JOIN = 0.5            # GUESS: name word overlap (Jaccard) that makes two "new" names one
MAJORITY = 0.5        # more than half of a group's Reels = the group's answer
BIRTH_REELS, BIRTH_CREATORS = 8, 3    # GUESS: a new format stands on 8+ Reels from 3+ creators
MAX_LOG = 400
ON_HOOK = None        # tests
STOP = {"a", "an", "the", "her", "his", "him", "she", "he", "to", "of", "and", "or", "in", "on", "at", "with", "for", "by", "it",
        "is", "her", "who", "that", "into", "from", "reel", "video", "girl", "woman", "camera"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def on() -> bool:
    if ON_HOOK is not None:
        return bool(ON_HOOK())
    try:
        import upstream_switches as US
        return US.on(SWITCH)
    except Exception:  # noqa: BLE001 - unreadable = off
        return False


def words(name) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", str(name or "").lower()) if w not in STOP and len(w) > 1)


def key_of(name) -> str:
    return "_".join(sorted(words(name)))[:60]


def _jac(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ------------------------------------------------------------------ the store
def path(state_dir=None) -> Path:
    return Path(state_dir or STATE) / "open_lists.json"


def _seed() -> dict:
    """The names that exist today, as things to match: the four formats (core/format_level) and the live verticals."""
    out = {"format": {}, "vertical": {}}
    try:
        import format_level as FL
        for k, v in FL.FORMATS.items():
            out["format"][k] = {"name": v["name"], "meaning": FL.ROUTES.get(v["route"], ""), "by": "seed (format_level)", "at": _now()}
    except Exception:  # noqa: BLE001
        pass
    out["vertical"] = _live_verticals()
    return out


VLIST_HOOK = None   # tests: fn() -> {id: {name, format, desire, bit}}


def _live_verticals() -> dict:
    """The verticals list as it is NOW (core/verticals is its owner): each one a name to match. A pile-born vertical has no name of
    its own: its plain "format · desire" name (Vincent's view of it) stands in, so two never share a name."""
    try:
        if VLIST_HOOK is not None:
            vl, name = VLIST_HOOK(), (lambda vid, v: v.get("name") or vid)
        else:
            import verticals as VT
            vl, name = VT.verticals(), (lambda vid, v: v.get("name") if not v.get("from_pile") else VT.display_name(vid, vl))
        return {vid: {"name": name(vid, v) or vid, "meaning": v.get("bit") or "", "by": "seed (verticals)", "at": _now()}
                for vid, v in vl.items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        return {}


_MEMO: dict = {}


def load(state_dir=None) -> dict:
    """The lists; the verticals part always follows the live verticals list (a vertical added or undone there shows here)."""
    p = path(state_dir)
    try:
        mt = p.stat().st_mtime
        key = (str(p), mt)
        if _MEMO.get("key") == key:
            d = json.loads(_MEMO["text"])
        else:
            text = p.read_text(encoding="utf-8")
            _MEMO.update(key=key, text=text)
            d = json.loads(text)
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict) or not isinstance(d.get("lists"), dict):
        d = {"v": 1, "lists": _seed(), "aliases": {k: {} for k in DIMS}, "log": []}
    for k in DIMS:
        d["lists"].setdefault(k, {})
        d.setdefault("aliases", {}).setdefault(k, {})
    d.setdefault("log", [])
    live = _live_verticals()
    for vid, row in live.items():                  # a vertical approved since: on the list to match
        d["lists"]["vertical"].setdefault(vid, row)
    for vid, row in list(d["lists"]["vertical"].items()):   # a seeded vertical undone since: off the list (kept, marked)
        if isinstance(row, dict) and str(row.get("by") or "").startswith("seed") and live and vid not in live:
            row["undone"] = True
    return d


_VIEW: dict = {}


def view() -> dict:
    """Read-only copy for per-label readers (verticals.cell runs once per Reel): parsed once per file change and 30 s. Never mutate."""
    try:
        mt = path().stat().st_mtime
    except OSError:
        mt = None
    import time as _t
    k = (mt, int(_t.time() // 30))
    if _VIEW.get("k") != k:
        _VIEW.update(k=k, d=load())
    return _VIEW["d"]


def _save(d: dict, state_dir=None) -> None:
    p = path(state_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    d["log"] = d["log"][-MAX_LOG:]
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _Lock:
    def __init__(self, state_dir=None):
        self.p = Path(state_dir or STATE) / ".open_lists.lock"

    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.p, "a+")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.f.close()


def names_for_prompt(dim: str, d: dict | None = None) -> list:
    """[{"name", "meaning"}] the reader may match (live entries; merged-away names are not shown)."""
    d = d if d is not None else load()
    out, seen = [], set()
    for k, v in sorted((d["lists"].get(dim) or {}).items()):
        nm = str((v or {}).get("name") or "").strip() if isinstance(v, dict) else ""
        if nm and not v.get("undone") and nm.lower() not in seen:   # one name once (the answer's enum must not repeat a value)
            seen.add(nm.lower())
            out.append({"name": nm, "meaning": v.get("meaning") or ""})
    return out


def resolve(dim: str, name_or_key, d: dict | None = None) -> str | None:
    """A reader's name (or a key) -> the list entry it stands for (alias followed), or None when it is not on the list yet."""
    d = d if d is not None else load()
    lst, al = d["lists"].get(dim) or {}, d["aliases"].get(dim) or {}
    k = str(name_or_key or "")
    if k in lst:
        return k
    for ek, v in lst.items():
        if isinstance(v, dict) and str(v.get("name") or "").strip().lower() == k.strip().lower():
            return ek
    nk = key_of(k)
    seen = set()
    while nk in al and nk not in seen:
        seen.add(nk)
        nk = al[nk]["into"]
    return nk if nk in lst else None


# ------------------------------------------------------------------ the nightly merge (pure core)
def rows_of(labels: dict, reels: dict, dim: str) -> list:
    """[(code, creator, name, same_as, closed)] from labels the reader named (label["named"][dim])."""
    out = []
    for code, lab in (labels or {}).items():
        n = ((lab or {}).get("named") or {}).get(dim) if isinstance(lab, dict) else None
        if not isinstance(n, dict) or not str(n.get("name") or "").strip():
            continue
        closed = lab.get("format_closed") if dim == "format" else lab.get("cluster_guess")
        out.append((code, str((reels.get(code) or {}).get("creator") or "").lower(), str(n["name"]).strip(),
                    str(n.get("same_as") or "new"), closed))
    return out


def _closed_entry(dim: str, closed, lst: dict) -> str | None:
    c = str(closed or "")
    return c if c in lst and c not in ("new", "does_not_fit") else None


def plan(d: dict, labels: dict, reels: dict, dim: str, protected: frozenset = frozenset()) -> dict:
    """Pure: tonight's answer for one dimension -> {"merge": [(key, into, why)], "unmerge": [(key, why)], "born": [(key, row)],
    "groups": {key: {...}}}. A merge or a birth covers EVERY name key in the group. protected = name keys a vertical was born
    from (its pile key "n:<key>"): never merged away or unmerged, so a born vertical never loses its Reels. Nothing is written."""
    lst, al = d["lists"].get(dim) or {}, d["aliases"].get(dim) or {}
    rows = rows_of(labels, reels, dim)
    # 1 GROUP: every name not already on the list, joined by shared words
    groups: dict = {}
    for code, cr, name, same, closed in rows:
        if resolve(dim, name, d) in lst and key_of(name) not in al:
            continue                                   # the reader used a name that exists: nothing to decide
        k = key_of(name)
        if not k:
            continue
        g = next((gk for gk in groups if _jac(words(gk.replace("_", " ")), words(name)) >= JOIN), None) or k
        e = groups.setdefault(g, {"names": Counter(), "codes": [], "creators": set(), "same": Counter(), "closed": Counter(),
                                  "meaning": "", "keys": set()})
        e["names"][name] += 1
        e["keys"].add(k)
        e["codes"].append(code)
        if cr:
            e["creators"].add(cr)
        tgt = resolve(dim, same, d) if same != "new" else None
        e["same"][tgt or "new"] += 1
        ce = _closed_entry(dim, closed, lst)
        e["closed"][ce or "-"] += 1
        m = (((labels.get(code) or {}).get("named") or {}).get(dim) or {}).get("meaning")
        if m and not e["meaning"]:
            e["meaning"] = str(m)[:160]
    out = {"merge": [], "unmerge": [], "born": [], "groups": {}}
    for g, e in groups.items():
        n = len(e["codes"])
        top_same, k_same = (e["same"].most_common(1)[0] if e["same"] else ("new", 0))
        tops = [(t, c) for t, c in e["closed"].most_common() if t != "-"]
        top_closed, k_closed = tops[0] if tops else (None, 0)
        row = {"name": e["names"].most_common(1)[0][0], "meaning": e["meaning"], "reels": n, "creators": len(e["creators"])}
        keys = sorted(e["keys"] - set(protected))
        out["groups"][g] = {**row, "same": dict(e["same"]), "closed": dict(e["closed"]), "keys": sorted(e["keys"])}
        # 2 QUESTION: did it exist already?
        if top_same != "new" and k_same / n > MAJORITY:
            out["merge"] += [(k, top_same, f"{k_same} of {n} readers said it is the same as {top_same}") for k in keys if k != top_same]
        elif top_closed and k_closed / n > MAJORITY:
            out["merge"] += [(k, top_closed, f"{k_closed} of {n} of its Reels already sit in {top_closed}") for k in keys if k != top_closed]
        elif dim == "format" and g not in lst and n >= BIRTH_REELS and len(e["creators"]) >= BIRTH_CREATORS:
            out["born"].append((g, row))                # 3 BIRTH (formats; verticals go through the birth gate)
            out["merge"] += [(k, g, f"the same name as the new format {row['name']!r}") for k in keys if k != g]
    # questioning earlier merges: the Reels behind an alias now mostly say otherwise -> undo it
    for ak, a in al.items():
        if ak in protected:
            continue
        rs = [r for r in rows if key_of(r[2]) == ak]
        if len(rs) < 2:
            continue
        agree = sum(1 for r in rs if resolve(dim, r[3], d) == a["into"] or _closed_entry(dim, r[4], lst) == a["into"])
        if agree / len(rs) <= MAJORITY:
            out["unmerge"].append((ak, f"only {agree} of {len(rs)} of its Reels still point to {a['into']}"))
    return out


def nightly(labels: dict | None = None, reels: dict | None = None, now: str | None = None, state_dir=None, dry: bool = False) -> dict:
    """One run for both dimensions. Off = {"off": True} and nothing read or written."""
    if not on():
        return {"off": True}
    now = now or _now()
    if labels is None:
        import reel_labels as RL
        labels = RL.load()["labels"]
    if reels is None:
        try:
            reels = (json.loads((ROOT / "state" / "sourcing.json").read_text(encoding="utf-8")) or {}).get("reels") or {}
        except (OSError, ValueError):
            reels = {}
    res = {}
    with _Lock(state_dir):
        d = load(state_dir)
        prot = _born_keys()
        for dim in DIMS:
            p = plan(d, labels, reels, dim, prot if dim == "vertical" else frozenset())
            res[dim] = {"merged": [], "unmerged": [], "born": [], "groups": len(p["groups"])}
            if dry:
                res[dim].update(merged=p["merge"], unmerged=p["unmerge"], born=[k for k, _ in p["born"]])
                continue
            for k, why in p["unmerge"]:
                a = d["aliases"][dim].pop(k, None)
                if a:
                    d["log"].append({"at": now, "dim": dim, "kind": "unmerged", "name": k, "was": a["into"], "why": why})
                    res[dim]["unmerged"].append(k)
            for k, into, why in p["merge"]:
                if d["aliases"][dim].get(k, {}).get("into") != into:
                    d["aliases"][dim][k] = {"into": into, "at": now, "why": why}
                    d["log"].append({"at": now, "dim": dim, "kind": "merged", "name": k, "into": into, "why": why})
                    res[dim]["merged"].append(k)
            for k, row in p["born"]:
                d["lists"][dim][k] = {**row, "by": "machine (open list: named by the reader, questioned, stood)", "at": now}
                d["log"].append({"at": now, "dim": dim, "kind": "born", "name": k, "reels": row["reels"], "creators": row["creators"]})
                res[dim]["born"].append(k)
        if not dry:
            d["last_run"] = {"at": now, **{dim: {k: (len(v) if isinstance(v, list) else v) for k, v in r.items()} for dim, r in res.items()}}
            _save(d, state_dir)
    return res


def _born_keys() -> frozenset:
    """Name keys a vertical was born from (its pile "<format>|n:<key>"): they never move, or the vertical would lose its Reels."""
    try:
        vl = VLIST_HOOK() if VLIST_HOOK is not None else __import__("verticals").verticals()
        return frozenset(str(v.get("desire"))[2:] for v in vl.values() if isinstance(v, dict) and str(v.get("desire") or "").startswith("n:"))
    except Exception:  # noqa: BLE001
        return frozenset()


def pile_name(lab: dict, d: dict | None = None) -> str | None:
    """verticals.cell (switch on): the pile's vertical part = the reader's own vertical name, merged ("n:<key>"); None = no name.
    "n:<vertical id>" means the name stands for a vertical on the list (verticals.assign then joins it)."""
    n = ((lab or {}).get("named") or {}).get("vertical") if isinstance(lab, dict) else None
    if not isinstance(n, dict) or not str(n.get("name") or "").strip():
        return None
    d = d if d is not None else view()
    r = resolve("vertical", n.get("same_as") if str(n.get("same_as") or "new") != "new" else n["name"], d)
    return "n:" + (r or key_of(n["name"]))


def display(key: str, d: dict | None = None) -> str:
    """'n:<key>' or a list key -> the plain name a person reads."""
    k = str(key or "")[2:] if str(key or "").startswith("n:") else str(key or "")
    d = d if d is not None else view()
    for dim in DIMS:
        v = (d["lists"].get(dim) or {}).get(k)
        if isinstance(v, dict) and v.get("name"):
            return str(v["name"])
    return k.replace("_", " ").capitalize()


def undo(dim: str, key: str, person: str, state_dir=None) -> dict:
    """Vincent only: a name the machine added leaves the list (kept, marked undone with his name); its Reels go back to open."""
    if person != "Vincent":
        raise PermissionError("Only Vincent can undo a name on the list.")
    if dim not in DIMS:
        raise ValueError("unknown dimension")
    with _Lock(state_dir):
        d = load(state_dir)
        v = (d["lists"].get(dim) or {}).get(key)
        if not isinstance(v, dict) or str(v.get("by") or "").startswith("seed"):
            return {"changed": False}
        v.update(undone=True, undone_by=person, undone_at=_now())
        d["log"].append({"at": _now(), "dim": dim, "kind": "undone", "name": key, "by": person})
        _save(d, state_dir)
    return {"changed": True}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="open lists: formats and verticals named by the reader, merged nightly")
    ap.add_argument("cmd", choices=["nightly", "show"])
    ap.add_argument("--dry", action="store_true")
    ns = ap.parse_args(argv)
    if ns.cmd == "nightly":
        print(json.dumps(nightly(dry=ns.dry), indent=1, ensure_ascii=False, default=list))
    else:
        d = load()
        print(json.dumps({"on": on(), "lists": d["lists"], "aliases": d["aliases"], "log": d["log"][-20:]}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
