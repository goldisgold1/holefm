"""persona_exam (posmap-1202, C-PS03; Nov 26 plan Task 13; Vincent Dec 2: "The latest one i set tecently").

The exam for the open persona map (core/persona_map). The answer key is Vincent's September groups: state/positioning_gold.json
"creators" (imported Nov 22 from his Sept research "ICP + Positioning Research Review" / "Positioning - What Matters"), where each
row's notes carry a Sept code like "E1a": letter = persona family (E everyday, G glamour, ...), letter + number = position group
(E1), full code = a split of that group (E1a). Rows the import left "unmapped" enter only with a code read from the same Sept doc
(doc_codes), and are marked source "sept_doc".

Scored PAIRWISE, never by words (open names cannot match a list): for every two key creators the map has read, did the map put the
ones he put together together, and keep the ones he kept apart apart? Each gated field reports both rates WITH their counts.
Bar: 80% on both sides (TARGET 90%, floor 80%; engineer stage 4). Under MIN_TOGETHER together-pairs a field gets no verdict.
A grouping that puts everyone together scores 100% "together" and 0% "apart": it fails, as it must.
Never in the key (decision A34): writes whose request id starts with market-, gold- or grok- (bot reads signed "mcp:Vincent"),
and the monthly "reads" block (the Market bot's blind reads).
Face/body fields (look family, age band, build) have NO answer key from him (all "cant_tell"): reported as not scored.
Owner of state/persona_exam.json (one writer: this module). Pure functions are tested on stubs."""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("PERSONA_MAP_STATE_DIR") or ROOT / "state")
BAR = 0.80                     # floor (engineer stage 4); TARGET 0.90
MIN_TOGETHER = 10              # GUESS: fewer together-pairs than this gives no verdict
try:   # sourcing2-1202 C-SL19: one definition of a bot write (core/answer_key)
    from answer_key import BOT_PREFIXES, bot_write
except ImportError:  # run as core.<module> without core/ on the path
    from core.answer_key import BOT_PREFIXES, bot_write
CODE_RE = re.compile(r"Sept position group ([A-Z])(\d+)([a-z]?)\b")
GATED = (("family", "family"), ("group", "group"))   # (key level, map level)
NOT_SCORED = {"look_family": "no answer key: his September groups carry no look family (face/body all cant_tell)",
              "age_band": "no answer key: no age band labels from him",
              "build": "no answer key: face/build all cant_tell in positioning_gold.json",
              "profile_half": "no answer key: the September groups were read from Reels, not profiles"}


def _bot(row: dict) -> bool:
    return str((row or {}).get("request_id") or "").startswith(BOT_PREFIXES)


def _code_parts(code: str) -> dict | None:
    m = re.fullmatch(r"([A-Z])(\d+)([a-z]?)", str(code or "").strip())
    if not m:
        return None
    return {"family": m.group(1), "group": m.group(1) + m.group(2), "sub": m.group(0)}


def load_key(gold: dict, doc_codes: dict | None = None) -> dict:
    """Pure. {handle: {family, group, sub, persona, source}} from the gold document. Bot-signed rows are skipped (A34); the monthly
    'reads' are never read. doc_codes {handle: 'C2'} adds unmapped rows from the same Sept doc."""
    out = {}
    for h, r in ((gold or {}).get("creators") or {}).items():
        if not isinstance(r, dict) or _bot(r):
            continue
        m = CODE_RE.search(str(r.get("notes") or ""))
        if not m:
            continue
        p = _code_parts(m.group(1) + m.group(2) + m.group(3))
        out[str(h).lstrip("@").lower()] = {**p, "persona": r.get("persona"), "source": "positioning_gold"}
    for u in (gold or {}).get("unmapped") or []:
        h = str((u or {}).get("handle") or "").lstrip("@").lower()
        p = _code_parts((doc_codes or {}).get(h))
        if h and p and h not in out and not _bot(u):
            out[h] = {**p, "persona": u.get("persona_label_sheet"), "source": "sept_doc"}
    return out


MIN_CLUSTER = 3   # every Sept cluster (family or group) with this many placed creators must clear the bar by itself (doubt pass Dec 2)


def pairs(key: dict, ours: dict, key_level: str, our_level: str, min_together: int = MIN_TOGETHER) -> dict:
    """Pure. Pairwise agreement for one field over the key creators the map has placed. The field passes only when both overall
    rates clear the bar AND every Sept cluster with MIN_CLUSTER+ placed creators keeps its own together-pairs at the bar (so one big
    family cannot carry a scattered smaller one)."""
    have = sorted(h for h in key if h in ours and (ours[h] or {}).get(our_level) not in (None, ""))
    missing = sorted(h for h in key if h not in have)
    t = {"n": 0, "kept": 0}
    a = {"n": 0, "kept": 0}
    per: dict = {}
    for x, y in itertools.combinations(have, 2):
        same_key = key[x][key_level] == key[y][key_level]
        same_ours = ours[x][our_level] == ours[y][our_level]
        side = t if same_key else a
        side["n"] += 1
        side["kept"] += 1 if same_key == same_ours else 0
        if same_key:
            c = per.setdefault(key[x][key_level], {"n": 0, "kept": 0})
            c["n"] += 1
            c["kept"] += 1 if same_ours else 0
    for side in [t, a] + list(per.values()):
        side["rate"] = round(side["kept"] / side["n"], 3) if side["n"] else None
    sizes = {c: sum(1 for h in have if key[h][key_level] == c) for c in per}
    clusters = {c: dict(v, creators=sizes[c]) for c, v in sorted(per.items()) if sizes[c] >= MIN_CLUSTER}
    low = [c for c, v in clusters.items() if v["rate"] < BAR]
    if t["n"] < min_together or not a["n"]:
        verdict, why = None, f"too few pairs to judge ({t['n']} together, {a['n']} apart; need {min_together} together)"
    else:
        verdict = t["rate"] >= BAR and a["rate"] >= BAR and not low
        why = (f"together kept {t['kept']} of {t['n']} ({t['rate']:.0%}), apart kept {a['kept']} of {a['n']} ({a['rate']:.0%});"
               f" bar {BAR:.0%} on both" + (f"; clusters under the bar: " + ", ".join(
                   f"{c} {clusters[c]['kept']}/{clusters[c]['n']}" for c in low) if low else ""))
    return {"together": t, "apart": a, "clusters": clusters, "creators": len(have), "missing": missing, "pass": verdict, "why": why}


def with_solos(key: dict, ours: dict, watched) -> dict:
    """Pure (doubt pass Dec 2). A key creator we watch but the map did not place (no usable read) counts as a pile of her own, so
    her together-pairs count as not kept; she is never silently dropped from the score."""
    out = dict(ours)
    for h in key:
        if h in (watched or ()) and h not in out:
            out[h] = {"family": "solo:" + h, "group": "solo:" + h}
    return out


def repeat(run_a: dict, run_b: dict, level: str) -> dict:
    """Pure. How often two runs agree on same / apart for every pair both runs placed (ids never matter)."""
    have = sorted(h for h in run_a if h in run_b and (run_a[h] or {}).get(level) not in (None, "") and
                  (run_b[h] or {}).get(level) not in (None, ""))
    n = kept = 0
    for x, y in itertools.combinations(have, 2):
        n += 1
        kept += 1 if (run_a[x][level] == run_a[y][level]) == (run_b[x][level] == run_b[y][level]) else 0
    return {"n": n, "kept": kept, "rate": round(kept / n, 3) if n else None, "creators": len(have)}


def score(key: dict, ours: dict, min_together: int = MIN_TOGETHER, gated=GATED) -> dict:
    """Pure. Every gated field, the failing ones named, and the face/body fields that have no key."""
    fields = {kl: pairs(key, ours, kl, ol, min_together) for kl, ol in gated}
    failing = [k for k, v in fields.items() if v["pass"] is not True]
    return {"fields": fields, "failing": failing, "pass": not failing, "bar": BAR, "not_scored": dict(NOT_SCORED)}


def analyst_field(notes: dict) -> dict:
    """Pure (A28 / C-PS10). The Analyst's reads of his picks: how often it agrees (ICP and positioning both pass). Its own gate at the
    bar, reported beside the persona exam; it never blocks a pick and never decides the persona exam."""
    n = len(notes or {})
    agree = sum(1 for x in (notes or {}).values() if x.get("kind") == "agree")
    rate = round(agree / n, 3) if n else None
    by_field = {f: sum(1 for x in (notes or {}).values() if f in (x.get("fields") or [])) for f in ("icp", "positioning")}
    return {"n": n, "agree": agree, "rate": rate, "pass": (rate >= BAR) if n else None, "fails_by_field": by_field,
            "blocks_picks": False, "why": f"the Analyst agrees with {agree} of {n} of his picks" if n else "no Analyst reads of his picks"}


def _place(groups: dict) -> dict:
    out: dict = {}
    for g, r in (groups or {}).items():
        lv = r.get("level")
        if lv in ("group", "family"):
            for h in r.get("members") or []:
                out.setdefault(h, {})[lv] = g
    return out


def _place_sort(sort: dict) -> dict:
    out: dict = {}
    for g, r in ((sort or {}).get("groups") or {}).items():
        for h in r.get("members") or []:
            out[h] = {"group": g, "family": r.get("family") or g}
    return out


def map_stamp(groups: dict) -> str:
    rows = sorted((g, sorted(r.get("members") or [])) for g, r in (groups or {}).items())
    return hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:16]


def exam_from_map(key: dict, pm: dict, min_together: int = MIN_TOGETHER, watched=None) -> dict:
    """The whole record from state/persona_map.json. TWICE (C-PS03): the map of record (pass 1 piles) AND the second independent
    read (pass 2 piles) must both pass; their repeat rate, the all-at-once sort and the Analyst field are reported beside them."""
    ours = with_solos(key, _place(pm.get("groups")), watched)
    main = score(key, ours, min_together)
    two, p2, rep = None, None, {}
    if pm.get("groups_pass2"):
        two = with_solos(key, _place(pm["groups_pass2"]), watched)
        p2 = score(key, two, min_together)
        rep = {lv: repeat(_place(pm.get("groups")), _place(pm["groups_pass2"]), lv) for lv in ("family", "group")}
    srt = score(key, _place_sort(pm.get("sort_all")), min_together) if (pm.get("sort_all") or {}).get("groups") else None
    failing = list(main["failing"]) + (["pass2:" + f for f in p2["failing"]] if p2 else ["pass2: not run"])
    w = sorted(h for h in key if h in (watched or ()))
    return {"map": main, "map_pass2": p2, "repeat": rep, "sort_all": srt, "analyst": analyst_field(pm.get("analyst_notes") or {}),
            "pass": bool(main["pass"] and p2 and p2["pass"]), "failing": failing, "summary": summary(main),
            "summary_pass2": summary(p2) if p2 else None, "summary_sort_all": summary(srt) if srt else None,
            "coverage": {"watched_key_creators": len(w), "placed_by_map": sum(1 for h in w if h in _place(pm.get("groups"))),
                         "counted_alone": sorted(h for h in w if h not in _place(pm.get("groups")))},
            "map_stamp": map_stamp(pm.get("groups")), "min_together": min_together}


# Rows the Nov 22 import left "unmapped" (no gold persona value), with their codes from the same Sept doc ("Positioning - What
# Matters", Sept 13 2026, Source-records table; read Dec 2). The gold file's own sheet labels agree: College-coded x2, Age-positive.
DOC_CODES = {"lysmikasyl": "C2", "m.ai_vu": "C4", "yukiphan.3": "M1"}


def run(min_together: int = MIN_TOGETHER) -> dict:
    key = load_key(load_gold(), DOC_CODES)
    pm = _read(STATE / "persona_map.json", {}) or {}
    handles = (_read(STATE / "sourcing.json", {}) or {}).get("handles") or {}
    watched = {h for h, r in handles.items() if not (r or {}).get("removed_at")}
    ex = exam_from_map(key, pm, min_together, watched=watched)
    ex["key"] = {"creators": len(key), "from_doc": sorted(h for h, r in key.items() if r["source"] == "sept_doc"),
                 "path": "state/positioning_gold.json creators (notes: Sept position group <code>)"}
    return save(ex)


# ------------------------------------------------------------------ the record
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_gold() -> dict:
    return _read(STATE / "positioning_gold.json", {}) or {}


def last() -> dict:
    return _read(STATE / "persona_exam.json", {}) or {}


def passed() -> bool:
    """True only when the newest exam on record passed, on at least MIN_TOGETHER together-pairs, for the map as it is NOW (its
    stamp matches state/persona_map.json groups). Missing, unreadable, stale or thin = False (fails closed)."""
    rec = last()
    if rec.get("pass") is not True or int(rec.get("min_together") or 0) < MIN_TOGETHER:
        return False
    pm = _read(STATE / "persona_map.json", {}) or {}
    return bool(rec.get("map_stamp")) and rec.get("map_stamp") == map_stamp(pm.get("groups"))


def save(result: dict) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    doc = last()
    hist = list(doc.get("history") or [])[-19:]
    if doc.get("at"):
        hist.append({k: doc.get(k) for k in ("at", "run", "pass", "failing", "summary")})
    rec = dict(result, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), history=hist)
    fd, tmp = tempfile.mkstemp(prefix=".pe-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "persona_exam.json")
    return rec


def summary(ex: dict) -> dict:
    out = {}
    for k, v in (ex.get("fields") or {}).items():
        t, a = v["together"], v["apart"]
        out[k] = f"together {t['kept']}/{t['n']}, apart {a['kept']}/{a['n']}, {v['creators']} creators, pass {v['pass']}"
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        r = run()
        print(json.dumps({k: r.get(k) for k in ("pass", "failing", "summary", "summary_sort_all", "repeat", "analyst", "key")},
                         indent=1, ensure_ascii=False))
    else:
        print("usage: python -m core.persona_exam run")
