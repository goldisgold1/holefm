"""Reader A: the weekly pattern batch (upbank-1125, plan docs/superpowers/plans/2026-11-25-upstream-banks.md, Phase 2).

Vincent Nov 25: no one-Reel-at-a-time judging. The week's outliers are read as ONE batch, mapped by structure. The server pre-groups
the Reels by their label structure (situation + central action word overlap, no model call); the Analyst confirms, splits or re-homes
the groups from files (state/reel_facts, synced to HoleBot), never from card text over ~8,000 characters.

Owns: state/pattern_batches.json (the index: weeks -> parts -> files, request ids, fingerprints, wakes, saves) and
      state/reel_facts/batch-<week>-p<k>.md (the part files). A Reel's read is still written ONLY by source_video_fit.record_analyst.
Reads: state/sourcing.json (creators + Reels, x = views / her usual), reel_labels (facts v3), state/source_clusters.json (patterns),
       state/source_supply.json (free stock, for the refill stop).
Numbers: OUTLIER 3x, PART_MAX 60, PART_CHARS 200,000, PARTS_WEEK 4 (TARGET); REFILL_X 1.5 (GUESS).
CLI: python core/pattern_batch.py build|run [--dry] [--week 2026-W48]
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("UPBANK_STATE_DIR") or ROOT / "state")
INDEX = STATE / "pattern_batches.json"
FACTS = STATE / "reel_facts"
LOCK = STATE / ".pattern_batches.lock"
UTC = timezone.utc
ICT = timezone(timedelta(hours=7))

OUTLIER = 3.0          # TARGET: a Reel this far above her usual is an outlier (it can discover a pattern)
PART_MAX = 60          # TARGET: Reels per part
PART_CHARS = 200_000   # TARGET: characters per part file
PARTS_WEEK = 4         # TARGET: parts a week; the rest roll to next week, highest outlier first
REFILL_X = 1.5         # GUESS: an ordinary Reel of a bank cluster that holds 36+ free sources joins only this far above her usual
WINDOW_D = 7
SYNC_DIR = "Shared/holefm-sync/state/reel_facts"   # where HoleBot sees state/reel_facts
STATE_WORDS = {"bank": "in the bank", "watch": "on the watch list", "live_legacy": "on the watch list", "archived": "resting (can come back)"}


class Refused(ValueError):
    """A batch result the server will not save; the message is the plain reason."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _dump(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.stem}-", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _Lock:
    def __enter__(self):
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK, "w")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.fh.close()


def week_key(now: datetime) -> str:
    import creator_life as CL
    return CL.week_key(now)


def week_end(week: str) -> datetime:
    """Sunday 22:00 ICT of the ISO week (the weekly build time, TARGET: results before Vincent's Monday)."""
    y, w = week.split("-W")
    mon = datetime.fromisocalendar(int(y), int(w), 1).replace(tzinfo=ICT)
    return (mon + timedelta(days=6, hours=22)).astimezone(UTC)


def _prev_week(week: str) -> str:
    return week_key(week_end(week) - timedelta(days=7))


def index() -> dict:
    d = _read(INDEX, {}) or {}
    d.setdefault("weeks", {})
    return d


# ------------------------------------------------------------------ the pattern table
def _words(s) -> set:
    import label_clusters as LC
    return LC._text_words(s)


def _struct(d: dict) -> set:
    return _words(f"{(d or {}).get('situation') or ''} {(d or {}).get('central_action') or ''}")


def _overlap(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _plain(name) -> str:
    s = re.sub(r"[_\-]+", " ", str(name or "")).strip()
    return s[:1].upper() + s[1:] if s else ""


def _free(supply: dict | None, cid: str) -> int | None:
    v = (supply or {}).get(cid)
    if not isinstance(v, dict):
        return None
    return max(0, int(v.get("usable") or 0) - int(v.get("in_use") or 0))


def patterns(st: dict, catalog: list | None = None, supply: dict | None = None) -> list[dict]:
    """Bank, watch and resting (archived) patterns the reader maps Reels to: {id, name, state, situation, central_action, hook, payoff,
    trigger, formats, free, short}. Merged ids are left out (their Reels belong to the survivor). Catalog clusters (C2, C5) come from the
    strategy library; their bank state lives in st["catalog_bank"]."""
    import cluster_bank as CB
    try:
        import market_trends as MT
        stop = int(MT.DEFAULTS.get("auto_read_stock_stop") or 36)
    except Exception:  # noqa: BLE001
        stop = 36
    merged = {str(k).upper() for k in (st.get("merged") or {})}
    try:
        main = CB.main_posting()
    except Exception:  # noqa: BLE001
        main = set()
    out, seen = [], set()
    rows = [(str(c.get("id")).upper(), c.get("label") or c.get("name"), c.get("dna") or {}, c.get("formats") or []) for c in catalog or []]
    rows += [(str(k).upper(), v.get("name"), v.get("dna") or {}, v.get("formats") or ([v["format"]] if v.get("format") else []))
             for k, v in (st.get("discovered") or {}).items() if isinstance(v, dict)]
    for cid, name, dna, formats in rows:
        if cid in seen or cid in merged:
            continue
        s = CB.state_of(cid, st)
        if s == "live_legacy" and cid in main:
            s = "bank"   # main posting (C2, C5) counts as bank for the stock stop before the founding entry is written
        if s == "live_legacy":
            row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == cid), None)
            if row is not None and not row.get("live"):
                continue   # a legacy row that is neither live, watch nor bank: not a pattern any more
        if s == "archived" and not (dna.get("situation") and dna.get("central_action")):
            continue
        seen.add(cid)
        free = _free(supply, cid)
        out.append({"id": cid, "name": _plain(name) or cid, "state": "watch" if s == "live_legacy" else s,
                    **{k: str(dna.get(k) or "")[:240] for k in ("situation", "central_action", "hook", "trigger", "payoff")},
                    "formats": list(formats)[:3], "free": free, "short": free is None or free < stop})
    return sorted(out, key=lambda p: ({"bank": 0, "watch": 1, "archived": 2}.get(p["state"], 3), len(p["id"]), p["id"]))


# ------------------------------------------------------------------ which Reels go in
def _dropped(row: dict | None) -> bool:
    row = row or {}
    return bool(row.get("removed_at")) or (row.get("life") or {}).get("state") == "dropped" or row.get("status") == "suggested"


def _readable(lab: dict | None) -> bool:
    import reel_labels as RL
    return isinstance(lab, dict) and lab.get("v") == RL.LABEL_V and bool(lab.get("facts"))


def week_reels(src: dict, labels: dict, now: datetime, carry: list | tuple = (), pats: list | tuple = ()) -> list[dict]:
    """The week's Reels: (1) carry-over (rolled last week, or waiting for labels then), (2) outliers (3x+ her usual) posted in the last
    7 days from creators still watched, (3) ROUTED members (audit 5b): a new Reel whose label already matches a watch or resting pattern
    (fit 70+, situation and central action both matched: reel_labels._cluster_pick), whatever its views; a bank cluster's ordinary Reels
    only while it is short on stock, or at REFILL_X+. Outliers by x, then routed by x."""
    handles = {str(k).lstrip("@").lower(): v for k, v in (src.get("handles") or {}).items()}
    reels = src.get("reels") or {}
    by_id = {p["id"]: p for p in pats or []}
    lo, hi = (now - timedelta(days=WINDOW_D)).timestamp(), now.timestamp()
    out, seen = [], set()

    def row(code, kind, r):
        lab = labels.get(code) or {}
        g = str(lab.get("cluster_guess") or "").upper()
        return {"code": code, "creator": str(r.get("creator") or "").lstrip("@"), "views": r.get("views"), "x": r.get("x"),
                "posted_at": r.get("posted_at"), "duration": r.get("duration"), "kind": kind, "suggested": g if g in by_id else None}

    for code in carry or ():
        r = reels.get(code)
        if r and code not in seen and not _dropped(handles.get(str(r.get("creator") or "").lstrip("@").lower())):
            seen.add(code)
            out.append(row(code, "carry", r))
    fresh = []
    for code, r in reels.items():
        if code in seen or not isinstance(r, dict):
            continue
        t = _ts(r.get("posted_at"))
        if t is None or not (lo <= t <= hi) or _dropped(handles.get(str(r.get("creator") or "").lstrip("@").lower())):
            continue
        fresh.append((code, r))
    outl = sorted(((c, r) for c, r in fresh if float(r.get("x") or 0) >= OUTLIER), key=lambda cr: (-float(cr[1].get("x") or 0), cr[0]))
    for code, r in outl:
        seen.add(code)
        out.append(row(code, "outlier", r))
    routed = []
    for code, r in fresh:
        if code in seen:
            continue
        g = str((labels.get(code) or {}).get("cluster_guess") or "").upper()
        p = by_id.get(g)
        if not p:
            continue
        if p["state"] == "bank" and not p.get("short") and float(r.get("x") or 0) < REFILL_X:
            continue   # stock stop: this bank cluster holds 4+ weeks of free sources
        routed.append((code, r))
    for code, r in sorted(routed, key=lambda cr: (-float(cr[1].get("x") or 0), cr[0])):
        seen.add(code)
        out.append(row(code, "routed", r))
    return out


def pregroup(reels: list[dict], labels: dict, pats: list[dict]) -> list[dict]:
    """Audit 8, no model call: [{"group": "G1", "suggested": "<pattern id>" | "new", "codes": [...]}]. A Reel whose label names a pattern
    goes to that pattern's group; any other Reel joins the pattern (or the new group) whose situation + central action words overlap
    its own at label_clusters.DUP_DNA_MIN (0.5) or more."""
    import label_clusters as LC
    groups: list[dict] = []
    by_pat: dict = {}
    pat_words = [(p["id"], _struct(p)) for p in pats or []]
    for r in reels:
        code = r["code"]
        lab = labels.get(code) or {}
        sug = r.get("suggested") or (str(lab.get("cluster_guess") or "").upper() if str(lab.get("cluster_guess") or "").upper() in dict(pat_words) else None)
        w = _struct(lab.get("new_pattern") or {})
        if not sug and w:
            best = max(((pid, _overlap(w, pw)) for pid, pw in pat_words), key=lambda x: x[1], default=(None, 0.0))
            if best[1] >= LC.DUP_DNA_MIN:
                sug = best[0]
        if sug:
            g = by_pat.get(sug)
            if not g:
                g = by_pat[sug] = {"suggested": sug, "codes": [], "words": set()}
                groups.append(g)
            g["codes"].append(code)
            continue
        best_g, best_j = None, 0.0
        for g in groups:
            if g["suggested"] == "new":
                j = _overlap(w, g["words"])
                if j > best_j:
                    best_g, best_j = g, j
        if best_g is not None and best_j >= LC.DUP_DNA_MIN:
            best_g["codes"].append(code)
            best_g["words"] |= w
        else:
            groups.append({"suggested": "new", "codes": [code], "words": set(w)})
    order = {r["code"]: i for i, r in enumerate(reels)}
    groups.sort(key=lambda g: min(order.get(c, 0) for c in g["codes"]))
    return [{"group": f"G{i + 1}", "suggested": g["suggested"], "codes": g["codes"]} for i, g in enumerate(groups)]


# ------------------------------------------------------------------ the part file
def _sheets(code: str) -> list[str]:
    return sorted(p.name for p in FACTS.glob(f"{code}-*.jpg")) if FACTS.exists() else []


def reel_block(r: dict, lab: dict) -> str:
    f = lab.get("facts") or {}
    own = lab.get("new_pattern") or {}
    x = r.get("x")
    lines = [f"#### ig:{r['code']}", f"- creator @{r.get('creator')}, views {r.get('views')}, x her usual {x if x is not None else '?'}, "
             f"posted {str(r.get('posted_at') or '')[:10]}, length {r.get('duration') or '?'} s, in this batch as {r.get('kind')}",
             f"- format {lab.get('format') or '?'}, hook {lab.get('hook') or '?'}",
             "- what happened: " + str(f.get("what_happened") or "").replace("\n", " "),
             "- actions: " + " | ".join(f.get("actions") or []),
             "- on-screen text: " + (" | ".join(f.get("on_screen_text") or []) or "none"),
             "- transcript: " + (str(lab.get("transcript") or "").replace("\n", " ")[:1500] or "no speech"),
             "- her own structure (the label's read; you judge): " + "; ".join(f"{k}: {own[k]}" for k in ("situation", "central_action", "payoff")
                                                                                if own.get(k))]
    sh = _sheets(r["code"])
    md = (FACTS / f"{r['code']}.md")
    if md.exists():
        lines.append(f"- full facts: {r['code']}.md")
    lines.append("- frame sheets: " + (", ".join(sh) if sh else "none kept (use the text above)"))
    return "\n".join(lines) + "\n"


def _cluster_def() -> str:
    try:
        import reel_labels as RL
        return RL.CLUSTER_DEF
    except Exception:  # noqa: BLE001
        return "A cluster is a REPEATABLE REEL STRUCTURE (situation + central action), never a look, a girl, an outfit or a format."


def pattern_table(pats: list[dict]) -> str:
    rows = ["| id | name | state | situation | central action | hook | payoff |", "|---|---|---|---|---|---|---|"]
    for p in pats:
        cell = lambda s: str(s or "").replace("|", "/").replace("\n", " ")   # noqa: E731
        rows.append(f"| {p['id']} | {cell(p['name'])} | {STATE_WORDS.get(p['state'], p['state'])} | {cell(p['situation'])} | "
                    f"{cell(p['central_action'])} | {cell(p['hook'])} | {cell(p['payoff'])} |")
    return "\n".join(rows)


def request_id(week: str, k: int) -> str:
    return f"pattern-{week}-p{k}"


def file_name(week: str, k: int) -> str:
    return f"batch-{week}-p{k}.md"


ANSWER_SHAPE = ('{"week": "<week>", "part": <k>, "patterns": [{"ref": "new:1", "name": "...", "situation": "...", "central_action": "...", '
                '"hook": "...", "format": "<one of the label formats>", "payoff": "...", "differs_from": "<only when the server names a near '
                'pattern: 30+ characters on what differs>"}], "reels": [{"code": "...", "pattern": "<pattern id> | new:<n> | none | '
                'unavailable", "fit": 0-100, "us": {"language": 0-30, "cultural_specificity": 0-25, "non_primitive_hook": 0-20}, "note": "..."}], '
                '"pairs": [{"a": "<id>", "b": "<id>", "same": true|false, "why": "..."}]}')


def part_text(week: str, k: int, n_parts: int, pats: list[dict], groups: list[dict], blocks: dict, pairs: list, waiting: list) -> str:
    head = [f"# Weekly pattern batch {week}, part {k} of {n_parts}", "",
            f"request id: {request_id(week, k)}", "",
            "## What to do", "Read this whole file first. The server already grouped the Reels by their structure (no model read them as a "
            "group yet). For each group: confirm it belongs to the suggested pattern, split it, or move Reels to another pattern from the "
            "table. A group marked new with 2+ Reels of the same structure becomes ONE new pattern (all five fields). Open a frame sheet only "
            "for a Reel you cannot place from the text. Score every Reel: fit to its pattern (0-100) and the US parts. Answer every pair "
            "below. Save ONE result for this part with marketing_pattern_batch_save (the request id above). A Reel you cannot open: "
            "pattern unavailable. A one-off that fits nothing: pattern none.", "",
            "## Answer shape", ANSWER_SHAPE, "",
            "## Cluster definition", _cluster_def(), "",
            "## Patterns (bank, watch list, resting)", pattern_table(pats), ""]
    if pairs:
        head += ["## Pairs to rule on (same structure under two names?)"]
        head += [f"- {a} and {b}: structure overlap {j:.2f}" for a, b, j in pairs] + [""]
    body = []
    for g in groups:
        sug = g["suggested"]
        body.append(f"### {g['group']}: server suggests {'a NEW pattern' if sug == 'new' else sug} ({len(g['codes'])} Reels)")
        body += [blocks[c] for c in g["codes"]]
    tail = []
    if waiting:
        tail = ["", "## Waiting for labels (not in this part; they come with a later part)"] + [f"- ig:{c}" for c in waiting[:200]]
    return "\n".join(head + body + tail).rstrip() + "\n"


def _split(groups: list[dict], blocks: dict) -> list[list[dict]]:
    """Groups into parts of <= PART_MAX Reels and <= PART_CHARS characters of Reel blocks (the head is small); a big group continues."""
    parts, cur, n, chars = [], [], 0, 0
    room = PART_CHARS - 60_000   # the head (definition, table, pairs) and the waiting list stay under this margin (GUESS, checked)
    for g in groups:
        for c in g["codes"]:
            if n >= PART_MAX or (n and chars + len(blocks[c]) > room):
                parts.append(cur)
                cur, n, chars = [], 0, 0
            if not cur or cur[-1]["group"] != g["group"]:
                cur.append({"group": g["group"], "suggested": g["suggested"], "codes": []})
            cur[-1]["codes"].append(c)
            n += 1
            chars += len(blocks[c])
    if cur:
        parts.append(cur)
    return parts


def _pairs(pats: list[dict], st: dict) -> list:
    try:
        import cluster_merge as CM
        apart = {tuple(sorted(x)) for x in (st.get("apart") or [])}
        return CM.pairs(pats, apart)
    except (ImportError, AttributeError):
        return []


def _prioritise(codes: list[str]) -> None:
    """Reels in the week's window without a facts label go to the label queue first (reel_labels.prioritise)."""
    if not codes:
        return
    try:
        import reel_labels as RL
        RL.prioritise(list(codes), by="pattern_batch", hint="weekly pattern batch")
    except Exception:  # noqa: BLE001
        pass


def carry_for(week: str) -> list[str]:
    """Reels the previous week rolled over or listed as waiting for labels: they head this week's list."""
    w = (index()["weeks"].get(_prev_week(week)) or {})
    return list(dict.fromkeys(list(w.get("rolled") or []) + list(w.get("waiting") or [])))


def _live_inputs() -> dict:
    import cluster_bank as CB
    import reel_labels as RL
    src = _read(ROOT / "state" / "sourcing.json", {}) or {}
    catalog = _catalog()
    sup = (_read(ROOT / "state" / "source_supply.json", {}) or {}).get("clusters") or {}
    return {"src": src, "labels": RL.load().get("labels") or {}, "st": CB.load(), "catalog": catalog, "supply": sup, "carry": None}


def build(week: str, now: datetime | None = None, dry: bool = False, inputs: dict | None = None) -> dict:
    """Write the week's part files + the index. Returns {"week", "parts": [{k, file, request_id, codes, fingerprint}], "readable",
    "wait_labels", "rolled"}. A week whose parts were already woken is frozen (returned as built). Nothing readable -> no file."""
    now = now or _now()
    end = min(now, week_end(week))
    inp = inputs or _live_inputs()
    idx = index()
    old = idx["weeks"].get(week) or {}
    if any(p.get("woken_at") or p.get("saved") for p in old.get("parts") or []):
        return {"week": week, "frozen": True, **{k: old.get(k) for k in ("parts", "readable", "wait_labels", "rolled")}}
    st, labels = inp["st"], inp["labels"]
    pats = patterns(st, inp.get("catalog"), inp.get("supply"))
    carry = inp["carry"] if inp.get("carry") is not None else carry_for(week)
    reels = week_reels(inp["src"], labels, end, carry=carry, pats=pats)
    readable = [r for r in reels if _readable(labels.get(r["code"]))]
    waiting = [r["code"] for r in reels if not _readable(labels.get(r["code"]))]
    out = {"week": week, "readable": len(readable), "wait_labels": len(waiting), "rolled": [], "parts": []}
    if not dry:
        _prioritise(waiting)
    if not readable:
        if not dry:
            with _Lock():
                idx = index()
                idx["weeks"][week] = {"built_at": _iso(now), "parts": [], "readable": 0, "wait_labels": len(waiting),
                                      "waiting": waiting, "rolled": [], "note": "nothing readable: the labels have not run on these Reels yet"}
                _dump(INDEX, idx)
        return out
    blocks = {r["code"]: reel_block(r, labels[r["code"]]) for r in readable}
    groups = pregroup(readable, labels, pats)
    chunks = _split(groups, blocks)
    keep, rolled = chunks[:PARTS_WEEK], [c for ch in chunks[PARTS_WEEK:] for g in ch for c in g["codes"]]
    pairs = _pairs(pats, st)
    parts = []
    for k, ch in enumerate(keep, 1):
        txt = part_text(week, k, len(keep), pats, ch, blocks, pairs if k == 1 else [], waiting if k == len(keep) else [])
        fp = hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]
        parts.append({"k": k, "file": file_name(week, k), "request_id": request_id(week, k), "fingerprint": fp,
                      "codes": [c for g in ch for c in g["codes"]], "groups": [{"group": g["group"], "suggested": g["suggested"],
                                                                                "codes": g["codes"]} for g in ch],
                      "pairs": [[a, b] for a, b, _ in (pairs if k == 1 else [])], "chars": len(txt), "_text": txt})
    out.update(rolled=rolled, parts=[{k: v for k, v in p.items() if k != "_text"} for p in parts])
    if dry:
        return out
    FACTS.mkdir(parents=True, exist_ok=True)
    for p in parts:
        f = FACTS / p["file"]
        if not f.exists() or f.read_text(encoding="utf-8") != p["_text"]:
            f.write_text(p["_text"], encoding="utf-8")
            os.chmod(f, 0o644)
    for f in FACTS.glob(f"batch-{week}-p*.md"):   # a part that no longer exists after a rebuild
        if f.name not in {p["file"] for p in parts}:
            f.unlink(missing_ok=True)
    with _Lock():
        idx = index()
        idx["weeks"][week] = {"built_at": _iso(now), "window": [_iso(end - timedelta(days=WINDOW_D)), _iso(end)],
                              "parts": out["parts"], "readable": len(readable), "wait_labels": len(waiting), "waiting": waiting,
                              "rolled": rolled}
        _dump(INDEX, idx)
    return out


def open_codes() -> set:
    """Reels in an unsaved part of the two newest built weeks (reel_labels.clean_facts keeps their facts files)."""
    weeks = index()["weeks"]
    out = set()
    for wk in sorted(weeks)[-2:]:
        for p in (weeks[wk] or {}).get("parts") or []:
            if not p.get("saved"):
                out |= set(p.get("codes") or [])
    return out


def card_text(week: str, part: int) -> str:
    """The wake card for one part: what to do, the file, the request id, the answer shape. The pattern table and the Reels stay in the
    file (cards are cut at 8,000 characters; SVF.CARD_MAX 7,800)."""
    w = index()["weeks"].get(week) or {}
    p = next((x for x in w.get("parts") or [] if x.get("k") == part), {}) or {}
    n = len(p.get("codes") or [])
    t = (f"Weekly pattern batch {week}, part {part} of {len(w.get('parts') or []) or '?'}: {n} Reels, already grouped by structure.\n"
         f"File: {SYNC_DIR}/{file_name(week, part)} (read it whole before answering; frame sheets sit beside it).\n"
         f"request id: {request_id(week, part)}\n"
         "Confirm, split or re-home each group, score fit + US per Reel, answer every pair, then ONE save for the part with "
         "marketing_pattern_batch_save. A result that misses a Reel is refused whole and names the missing ones.\n"
         f"Answer shape: {ANSWER_SHAPE}")
    return t[:7799]


# ------------------------------------------------------------------ Task 2.2: check and save a part's result
SAVERS = re.compile(r"^(analyst|analyst[ _-]?worker[ _-]?\d*|grok[ _-]?analyst)$", re.I)
NEW_REF = re.compile(r"^new:\d+$")
FIELD_MIN = 10
DIFFERS_MIN = 30


def _field_ok(v) -> bool:
    return len(str(v or "").strip()) >= FIELD_MIN


def check_result(result: dict, part: dict, pats: list[dict], resolve=None) -> dict:
    """Pure. The whole result is checked before anything is written; raises Refused(plain reason) on the first problem.
    Returns {"patterns": {ref: row}, "reels": [rows], "pairs": [rows]}."""
    import label_clusters as LC
    import reel_labels as RL
    import source_video_fit as SVF
    resolve = resolve or (lambda c: c)
    if not isinstance(result, dict):
        raise Refused("Send the result as one object: week, part, patterns, reels, pairs.")
    ids = {p["id"] for p in pats}
    news = {}
    for p in result.get("patterns") or []:
        ref = str((p or {}).get("ref") or "")
        if not NEW_REF.match(ref):
            raise Refused(f"A new pattern needs a ref like new:1 (got {ref or 'nothing'}).")
        if ref in news:
            raise Refused(f"{ref} is defined twice.")
        miss = [k for k in ("situation", "central_action", "hook", "payoff") if not _field_ok(p.get(k))]
        if len(str(p.get("name") or "").strip()) < 3:
            miss.insert(0, "name")
        if p.get("format") not in RL.FORMATS:
            miss.append("format (one of: " + ", ".join(RL.FORMATS) + ")")
        if miss:
            raise Refused(f"New pattern {ref} needs all five fields ({FIELD_MIN}+ characters each): missing {', '.join(miss)}.")
        dup = LC.dup_check_pure({"dna": p}, [{"id": x["id"], "dna": x} for x in pats], [])
        if dup.get("dup_of") and len(str(p.get("differs_from") or "").strip()) < DIFFERS_MIN:
            raise Refused(f"New pattern {ref} has the same structure as {dup['dup_of']} ({dup['why']}): reuse {dup['dup_of']}, or say in "
                          f"{DIFFERS_MIN}+ characters what differs (differs_from).")
        news[ref] = {k: str(p.get(k) or "").strip()[:400] for k in ("name", "situation", "central_action", "hook", "format", "payoff",
                                                                     "trigger", "differs_from")}
        news[ref]["dup_near"] = dup.get("dup_of")
    rows, seen = [], set()
    want = list(part.get("codes") or [])
    for r in result.get("reels") or []:
        code = str((r or {}).get("code") or "").replace("ig:", "")
        if code not in want:
            raise Refused(f"ig:{code} is not in this part.")
        if code in seen:
            raise Refused(f"ig:{code} has two rows: give each Reel exactly one.")
        seen.add(code)
        pat = str(r.get("pattern") or "").strip()
        pu = pat.upper()
        if pat in ("none", "unavailable"):
            pid = pat
        elif NEW_REF.match(pat):
            if pat not in news:
                raise Refused(f"ig:{code} points at {pat}, which is not defined in patterns.")
            pid = pat
        elif resolve(pu) in ids or pu in ids:
            pid = resolve(pu) if resolve(pu) in ids else pu
        else:
            raise Refused(f"ig:{code} points at {pat or 'nothing'}: use a pattern id from the table, new:<n>, none or unavailable.")
        row = {"code": code, "pattern": pid, "note": str(r.get("note") or "")[:300]}
        if pid != "unavailable":
            score, parts = SVF.us_score(r.get("us"))
            if score is None:
                raise Refused(f"ig:{code} needs all three US parts (language, cultural_specificity, non_primitive_hook).")
            try:
                fit = int(r.get("fit"))
            except (TypeError, ValueError):
                raise Refused(f"ig:{code} needs a fit from 0 to 100.")
            if not 0 <= fit <= 100:
                raise Refused(f"ig:{code} needs a fit from 0 to 100.")
            row.update(fit=fit, us={"score": score, "parts": parts, "breakdown": parts,
                                    "formula": "(language + cultural_specificity + non_primitive_hook) / 75 x 100"})
        rows.append(row)
    missing = [c for c in want if c not in seen]
    if missing:
        raise Refused(f"{len(missing)} Reels of this part have no row: " + ", ".join("ig:" + c for c in missing) + ". Nothing was saved.")
    unused = [ref for ref in news if not any(r["pattern"] == ref for r in rows)]
    if unused:
        raise Refused(f"New pattern {', '.join(unused)} has no Reel: put its Reels on it or leave it out.")
    pairs, answered = [], set()
    for p in result.get("pairs") or []:
        a, b = str((p or {}).get("a") or "").upper(), str((p or {}).get("b") or "").upper()
        if not isinstance(p.get("same"), bool):
            raise Refused(f"Pair {a} / {b}: say same true or false.")
        answered.add(tuple(sorted((a, b))))
        pairs.append({"a": a, "b": b, "same": p["same"], "why": str(p.get("why") or "")[:300]})
    left = [f"{a} / {b}" for a, b in (part.get("pairs") or []) if tuple(sorted((str(a).upper(), str(b).upper()))) not in answered]
    if left:
        raise Refused("Answer every pair in the file: " + ", ".join(left) + ".")
    return {"patterns": news, "reels": rows, "pairs": pairs}


def _next_nc(st: dict) -> str:
    n = 0
    for k in list(st.get("discovered") or {}) + list(st.get("merged") or {}) + list(st.get("archived") or {}):
        m = re.match(r"^NC(\d+)$", str(k).upper())
        if m:
            n = max(n, int(m.group(1)))
    return f"NC{n + 1}"


def _slug(s) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s or "").lower())).strip("_")[:60]


def _new_rows(news: dict, rows: list, request: str, by: str, now: datetime) -> dict:
    """ref -> NC id. One row per new pattern, keyed born_from <request>#<ref> so a retry after a crash reuses it (once only)."""
    import source_video_fit as SVF
    if not news:
        return {}
    try:   # BIRTHGATE (Vincent Nov 29-30): the weekly batch goes through the same birth gate as every writer
        import verticals as _VT
        _mode = _VT.mode()
    except ImportError:
        _VT, _mode = None, None
    except Exception:  # noqa: BLE001 - a gate we cannot read never births
        import verticals as _VT
        _mode = "verticals"
    _closed = _mode == "verticals"
    if _closed:   # A3: no write here (the MCP write guard allows only this grant's files); the pattern is simply not made
        return {}
    if _mode == "gate":   # BIRTHGATE A2: a new row only for a pattern whose own Reels pass the volume gate; the rest are watching
        keep = {}
        for ref, p in news.items():
            codes = [r["code"] for r in rows if r["pattern"] == ref]
            try:
                vb = _VT.birth(f"{request}#{ref}", codes, [], _VT.labels(), _VT.inputs(), now, dry=True, origin="batch")
            except Exception as exc:  # noqa: BLE001 - a gate we cannot read never births
                vb = {"verdict": "watching", "vertical": None, "volume": {"usable": 0, "weeks": []},
                      "why": f"gate unreadable ({type(exc).__name__}): waits"}
            if vb["verdict"] == "born":
                keep[ref] = p
        news = keep   # A3: thin patterns are not made; nothing is written outside this grant's files
        if not news:
            return {}
    src = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
    out = {}
    with SVF._StoreLock():
        st = SVF.cluster_state()
        born = {str(v.get("born_from")): k for k, v in (st.get("discovered") or {}).items() if isinstance(v, dict) and v.get("born_from")}
        for ref, p in news.items():
            key = f"{request}#{ref}"
            if key in born:
                out[ref] = born[key]
                continue
            cid = _next_nc(st)
            codes = [r["code"] for r in rows if r["pattern"] == ref]
            st["discovered"][cid] = {
                "id": cid, "key": SVF._pattern_key(p["name"]), "name": _slug(p["name"]), "premise": f"{p['situation']}; {p['central_action']}"[:400],
                "dna": {k: p.get(k) or "" for k in ("hook", "situation", "trigger", "central_action", "payoff")}, "format": p["format"],
                "formats": [p["format"]], "live": False, "bank": {"state": "watch", "at": _iso(now), "by": by, "from": request},
                "examples": [{"code": c, "handle": "@" + str((src.get(c) or {}).get("creator") or "?")} for c in codes][:8],
                "created_at": _iso(now), "origin": "weekly pattern batch (Reader A, upbank-1125)", "born_from": key,
                **({"differs_from": p["differs_from"], "near": p.get("dup_near")} if p.get("differs_from") else {})}
            out[ref] = cid
        SVF._dump(SVF.CLUSTERS, st)
    for ref, cid in out.items():
        SVF._log_cluster(f"WATCH {cid} born from the weekly pattern batch {request} ({news[ref]['name'][:80]}) by {by}")
    return out


def _apply_pairs(pairs: list, by: str) -> list:
    out = []
    try:
        import cluster_merge as CM
        fn = CM.apply_pair
    except (ImportError, AttributeError):
        return [{"a": p["a"], "b": p["b"], "same": p["same"], "applied": False, "why": "pair rules arrive with the bank dedupe"} for p in pairs]
    for p in pairs:
        try:
            out.append({"a": p["a"], "b": p["b"], "same": p["same"], **fn(p["a"], p["b"], p["same"], p["why"], by)})
        except Exception as e:  # noqa: BLE001
            out.append({"a": p["a"], "b": p["b"], "same": p["same"], "applied": False, "why": f"{type(e).__name__}: {e}"[:200]})
    return out


def _catalog() -> list:
    try:
        import source_video_fit as SVF
        return [c for c in SVF.clusters() if c.get("origin") == "strategy"]
    except Exception:  # noqa: BLE001
        return []


def save(result: dict, *, by: str, request_id: str, now: datetime | None = None) -> dict:
    """The one save per part. Checked whole first (Refused = nothing written); then new patterns -> watch rows, each Reel ->
    source_video_fit.record_analyst (the one writer; an earlier read's other scores, ICP and positioning are kept), pairs -> the bank
    dedupe. The same request id again returns the first answer."""
    import cluster_bank as CB
    import source_video_fit as SVF
    now = now or _now()
    if not SAVERS.match(str(by or "").strip()):
        raise Refused("Only the Analyst or an Analyst Worker saves a pattern batch.")
    week, k = str((result or {}).get("week") or ""), (result or {}).get("part")
    w = index()["weeks"].get(week) or {}
    part = next((p for p in w.get("parts") or [] if p.get("k") == k), None)
    if not part:
        raise Refused(f"No part {k} was built for {week or 'that week'}.")
    if request_id != part.get("request_id"):
        raise Refused(f"This part's request id is {part.get('request_id')}.")
    if part.get("saved"):
        if part["saved"].get("request_id") == request_id:
            return {**part["saved"].get("answer", {}), "again": True}
        raise Refused("This part is already saved.")
    st = CB.load()
    pats = patterns(st, _catalog(), (_read(ROOT / "state" / "source_supply.json", {}) or {}).get("clusters") or {})
    plan = check_result(result, part, pats, resolve=SVF.resolve)
    ids = _new_rows(plan["patterns"], plan["reels"], request_id, by, now)
    recs = SVF.load()["records"]
    try:
        import reel_labels as RL
        labels = RL.load().get("labels") or {}
    except Exception:  # noqa: BLE001
        labels = {}
    saved, unavailable, placed = [], [], {}
    for r in plan["reels"]:
        code, pid = r["code"], r["pattern"]
        if pid == "unavailable":
            unavailable.append(code)
            continue
        pid = ids.get(pid, "none" if pid in plan["patterns"] else pid)   # BIRTHGATE: a new pattern with no row = a one-off
        prev = recs.get(code) or {}
        fits = {str(a).upper(): int(b) for a, b in (prev.get("fits") or {}).items() if isinstance(b, (int, float))}
        if pid != "none":
            fits[pid] = r["fit"]
        lab = labels.get(code) or {}
        f = lab.get("facts") or {}
        own = lab.get("new_pattern") or {}
        SVF.record_analyst(code, fits=fits, us=r["us"], icp=prev.get("icp"), positioning=prev.get("positioning"), analysis_id=request_id,
                           what_happened=r.get("note") or f.get("what_happened") or prev.get("what_happened") or "",
                           actions=f.get("actions") or prev.get("actions"), on_screen_text=f.get("on_screen_text") or prev.get("on_screen_text"),
                           reasons=[f"weekly pattern batch {week} part {k}: " + (f"pattern {pid}" if pid != "none" else "a one-off (no pattern)")],
                           transcript=[lab["transcript"]] if lab.get("transcript") else prev.get("transcript"),
                           queue_cluster=pid if pid != "none" else prev.get("queue_cluster"),
                           dna=prev.get("dna") or {kk: own.get(kk) for kk in ("situation", "central_action", "payoff") if own.get(kk)})
        placed[code] = pid
        saved.append(code)
    pairs = _apply_pairs(plan["pairs"], by)
    answer = {"ok": True, "week": week, "part": k, "saved": len(saved), "unavailable": unavailable, "new_patterns": ids,
              "pairs": pairs, "by_pattern": {p: sum(1 for v in placed.values() if v == p) for p in sorted(set(placed.values()))}}
    with _Lock():
        idx = index()
        for p in idx["weeks"].get(week, {}).get("parts") or []:
            if p.get("k") == k:
                p["saved"] = {"request_id": request_id, "at": _iso(now), "by": by, "answer": answer}
        _dump(INDEX, idx)
    return answer


# ------------------------------------------------------------------ Task 2.5: the weekly run, the wake, the re-wake
REWAKE_H = 6       # TARGET: an unsaved part is woken again once after 6 h
CODER_H = 12       # TARGET: still unsaved 12 h after the re-wake -> one Coder wake (a broken tool, not a lazy bot)
CATCHUP_H = 48     # a build missed by the timer (server down) is made up to 48 h late, never later


def _bank_run(now, dry):
    import cluster_bank as CB
    r = CB.auto_run(now=now, dry=dry)
    return {"on": r.get("on"), "done": [f"{a.get('kind')} {a.get('cluster')}" for a in r.get("done") or []],
            "would": [f"{m.get('kind')} {m.get('cluster')}" for m in r.get("would") or []]}


def wake_note(week: str, k: int) -> str:
    """The one-off wake note (sensors_watch keeps 200 characters): where the file is and how to save."""
    return (f"Weekly pattern batch {week} part {k}: read {SYNC_DIR}/{file_name(week, k)} whole, then ONE "
            f"marketing_pattern_batch_save (request id {request_id(week, k)}).")[:200]


def _wakes(weeks: list, now: datetime, dry: bool, wake) -> list:
    """Judged by the saved record only: an unsaved part gets its wake, one re-wake after REWAKE_H, one Coder wake CODER_H later."""
    try:
        import upstream_switches as US
        if not US.on("batch_readers"):
            return []
    except Exception:  # noqa: BLE001
        return []
    if wake is None:
        import sensors_watch as SW
        wake = SW.oneoff
    done, marks = [], []
    for wk in weeks:
        for p in (index()["weeks"].get(wk) or {}).get("parts") or []:
            if p.get("saved"):
                continue
            k, rid = p.get("k"), p.get("request_id")
            t_w, t_r = _ts(p.get("woken_at")), _ts(p.get("rewoken_at"))
            if not t_w:
                step = ("woken_at", rid, "analyst", wake_note(wk, k))
            elif not t_r and now.timestamp() - t_w >= REWAKE_H * 3600:
                step = ("rewoken_at", rid + "-r1", "analyst", wake_note(wk, k))
            elif t_r and not p.get("coder_at") and now.timestamp() - t_r >= CODER_H * 3600:
                step = ("coder_at", rid + "-coder", "coder", f"The Analyst was woken twice for {file_name(wk, k)} and saved nothing: "
                        "check marketing_pattern_batch_save and its last wake errors (upbank-1125).")
            else:
                continue
            if dry:
                done.append({"would_wake": step[1], "bot": step[2]})
                continue
            wake(step[1], step[2], file_name(wk, k), "", step[3], False)
            marks.append((wk, k, step[0]))
            done.append({"woke": step[1], "bot": step[2]})
    if marks:
        with _Lock():
            idx = index()
            for wk, k, field in marks:
                for p in (idx["weeks"].get(wk) or {}).get("parts") or []:
                    if p.get("k") == k:
                        p[field] = _iso(now)
            _dump(INDEX, idx)
    return done


def run(now: datetime | None = None, dry: bool = False, wake=None) -> dict:
    """Hourly (reels-pattern-batch.timer): the bank run (cluster_bank.auto_run: measured weeks + automatic moves, R-BANK-GATE), then the
    week's build once it is Sunday 22:00 ICT (made up to CATCHUP_H late), then wakes / re-wakes for unsaved parts (switch
    batch_readers, which goes on with R-BATCH-READERS once the save tool ships). Never more than PARTS_WEEK wakes + PARTS_WEEK re-wakes."""
    now = now or _now()
    out = {"at": _iso(now)}
    try:
        out["bank"] = _bank_run(now, dry)
    except Exception as e:  # noqa: BLE001
        out["bank"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    wk = week_key(now)
    target = wk if now >= week_end(wk) else _prev_week(wk)
    late = now - week_end(target)
    due = timedelta(0) <= late and (target == wk or late < timedelta(hours=CATCHUP_H))
    if target not in index()["weeks"] and due:
        out["build"] = build(target, now=now, dry=dry)
    elif dry:
        out["build"] = build(target, now=now, dry=True)
    else:
        out["build"] = {"week": target, "built": target in index()["weeks"]}
    out["wakes"] = _wakes(sorted({target, _prev_week(target)}), now, dry, wake)
    if not dry and not inputs_stubbed():
        try:   # upbank-1125 Task 3.3: the upstream numbers, one producer, read by stuck_watch + the System Tracker box
            import cluster_bank as CB
            out["health"] = {"polaris": CB.write_health(now).get("polaris")}
        except Exception as e:  # noqa: BLE001
            out["health"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    return out


def inputs_stubbed() -> bool:
    """Tests replace _live_inputs; the health snapshot is then not written."""
    return getattr(_live_inputs, "__name__", "") != "_live_inputs"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "run"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--week")
    a = ap.parse_args()
    if a.cmd == "run":
        print(json.dumps(run(dry=a.dry), indent=1, default=str))
    else:
        print(json.dumps(build(a.week or week_key(_now()), dry=a.dry), indent=1, default=str))
