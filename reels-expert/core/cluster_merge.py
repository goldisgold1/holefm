"""Cluster merges by the Analyst + the duplicate gate for new clusters (merge-1113).

Vincent 2026-11-13: "the analyst can think of add new cluster tags but it need to check for similar and merge them everytime cause it
might keep spawning in new cluster" (after "we are removing every cluster except for the productions so we could add new cluster and
the agents/ whos responsible will make new cluster tags base on the market").

Three guards against duplicate clusters:
  1 TAGGING   the Analyst's batch card lists every live cluster with its key and DNA: reuse a key when the structure is the same.
  2 CREATING  source_video_fit.discover() calls similar_new() first: a new pattern whose key shares most words with a live NEW cluster
              (NC..) joins it as an alias instead of spawning another one. C2 / C5 are never joined this way (the Analyst already
              scored those Reels under 60 against them).
  3 MERGING   the Analyst writes `CLUSTER_MERGE <from> <into> <why>` on a line of any wake-ack note; every 10 min from_acks() applies
              it: both must be live, <from> never a Production / Test cluster (C2, C5, protected()), never the same id. Once per ack.
CLI: python -m core.cluster_merge acks [--dry]
upbank-1125 Task 2.4 (Owner answer 2): pairs() lists same-structure pairs for the weekly batch, apply_pair() merges a pair ruled "same" by
itself (newer into older, never a main-posting / running-test source, history kept, one audit line), unmerge() is Undo (Vincent).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
WAKE = ROOT / "state" / "wake_items.json"
LINE = re.compile(r"\bCLUSTER_MERGE\s+([A-Za-z0-9]+)\s+(?:->\s*|into\s+)?([A-Za-z0-9]+)\s*(.*)", re.I)
STOP = {"and", "the", "a", "of", "to", "her", "his", "with", "no", "in", "on", "for", "at"}
JOIN = 0.5


def words(s) -> set:
    return {w for w in re.split(r"[^a-z0-9]+", str(s or "").lower()) if w and w not in STOP}


def similar_new(key: str, st: dict | None = None) -> str | None:
    """A live NEW cluster (NC..) whose key / aliases / name share most words with this key, else None."""
    import source_video_fit as SVF
    st = st or SVF.cluster_state()
    live = set(SVF.judge_ids())
    w = words(key)
    best, score = None, 0.0
    for cid, c in (st.get("discovered") or {}).items():
        if cid not in live or not c.get("live", True):
            continue
        for k in [c.get("key"), c.get("name")] + list(c.get("aliases") or []):
            kw = words(k)
            if w and kw:
                j = len(w & kw) / len(w | kw)
                if j > score:
                    best, score = cid, j
    return best if score >= JOIN else None


def merge(src: str, into: str, why: str, by: str, dry: bool = False, log=print) -> dict:
    """One merge with the guards; returns {ok, why}."""
    import source_video_fit as SVF
    src, into = str(src).upper(), str(into).upper()
    live = set(SVF.judge_ids())
    if src == into:
        return {"ok": False, "why": "same cluster"}
    if src not in live or into not in live:
        return {"ok": False, "why": f"both must be live clusters ({', '.join(sorted(live))})"}
    if src in {"C2", "C5"} | set(SVF.protected()):
        return {"ok": False, "why": f"{src} is a Production / Test cluster: merge the other way ({into} into {src})"}
    if dry:
        return {"ok": True, "dry": True}
    with SVF._StoreLock():
        st = SVF.cluster_state()
        st["merged"][src] = {"into": into, "at": SVF._now(), "by": by, "evidence": f"merge-1113 ({by}): {str(why)[:300]}", "shared": []}
        SVF._dump(SVF.CLUSTERS, st)
    SVF._log_cluster(f"MERGE {src} -> {into} by {by}: {str(why)[:200]}")
    return {"ok": True}


def from_acks(dry: bool = False, wake: Path | None = None, log=print) -> dict:
    """CLUSTER_MERGE lines in the Analyst's wake-ack notes, each applied once."""
    import source_video_fit as SVF
    w = json.loads((wake or WAKE).read_text(encoding="utf-8")) if (wake or WAKE).exists() else {}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    st = SVF.cluster_state()
    seen = set(st.get("merge_acks_seen") or [])
    out = {"applied": [], "refused": []}
    for it in items:
        la = (it or {}).get("last_ack") or {}
        note = str(la.get("note") or "")
        if str(it.get("bot") or "") != "analyst" or "CLUSTER_MERGE" not in note.upper():
            continue
        key = f"{it.get('id')}|{la.get('at')}"
        if key in seen:
            continue
        seen.add(key)
        for m in LINE.finditer(note):
            r = merge(m.group(1), m.group(2), m.group(3) or "the Analyst: same structure", "analyst", dry=dry, log=log)
            (out["applied"] if r["ok"] else out["refused"]).append({"from": m.group(1).upper(), "into": m.group(2).upper(), **r})
    if not dry and seen != set(st.get("merge_acks_seen") or []):
        with SVF._StoreLock():
            st = SVF.cluster_state()
            st["merge_acks_seen"] = sorted(seen)[-500:]
            SVF._dump(SVF.CLUSTERS, st)
    return out


# ------------------------------------------------------------------ upbank-1125 Task 2.4 + Owner answer 2: bank-wide weekly dedupe
# Vincent Nov 25: "It auto merges and auto approves, why do I have to approve it? ... I can override and review." Pairs the weekly batch
# reader rules "same" merge BY THEMSELVES (merges that touch tests too): nothing is rewritten (campaigns, EC cards and the pinned library
# keep the old id; every count resolves ids through source_video_fit.resolve), one audit line in state/bank_actions.json, Undo = unmerge.
PAIR_MIN = 0.5   # label_clusters.DUP_DNA_MIN: situation + central action word overlap


def _struct(p: dict) -> set:
    import label_clusters as LC
    d = p.get("dna") if isinstance(p.get("dna"), dict) else p
    return LC._text_words(f"{d.get('situation') or ''} {d.get('central_action') or ''}")


def pairs(pats: list[dict], apart: set) -> list[tuple[str, str, float]]:
    """Pattern pairs whose structure (situation + central action) overlaps PAIR_MIN+, not already ruled apart. Names never decide."""
    apart = {tuple(sorted(str(x).upper() for x in p)) for p in apart or ()}
    ws = [(str(p["id"]).upper(), _struct(p)) for p in pats or [] if p.get("id")]
    out = []
    for i, (a, wa) in enumerate(ws):
        for b, wb in ws[i + 1:]:
            if not wa or not wb or tuple(sorted((a, b))) in apart:
                continue
            j = len(wa & wb) / len(wa | wb)
            if j >= PAIR_MIN:
                out.append((a, b, round(j, 2)))
    return sorted(out, key=lambda x: (-x[2], x[0], x[1]))


def _camps() -> list:
    d = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8")) if (ROOT / "state" / "campaigns.json").exists() else {}
    c = d.get("campaigns") or []
    return list(c.values()) if isinstance(c, dict) else c


def _in_use(cid: str, main: set, camps: list, res) -> str | None:
    """Why a cluster may not be a merge source: main posting, or a running test (finished tests do not block: their history is kept)."""
    import cluster_bank as CB
    if cid in main:
        return "in main posting"
    if any(res(CB._cid(t)) == cid and CB.test_result(t) == "running" for t in camps):
        return "in a running test"
    return None


def _age_key(st: dict, cid: str) -> tuple:
    row = (st.get("discovered") or {}).get(cid) or {}
    m = re.match(r"^NC(\d+)$", cid)
    return (0 if not m else 1, str(row.get("created_at") or ""), int(m.group(1)) if m else 0, cid)


def apply_pair(a: str, b: str, same: bool, why: str, by: str, now=None) -> dict:
    """A ruled pair. different -> st["apart"] (never paired again). same -> the newer merges into the older by itself (bank rule on);
    a main-posting or running-test cluster is never the source (the merge goes the other way); both in use -> no merge, one line for
    review."""
    import cluster_bank as CB
    import source_video_fit as SVF
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    a, b = str(a).upper(), str(b).upper()
    if not same:
        with SVF._StoreLock():
            st = SVF.cluster_state()
            ap = {tuple(sorted(p)) for p in st.get("apart") or []}
            ap.add(tuple(sorted((a, b))))
            st["apart"] = [list(p) for p in sorted(ap)]
            SVF._dump(SVF.CLUSTERS, st)
        return {"applied": True, "kept_apart": True}
    if not CB.bank_on():
        return {"applied": False, "why": "merges from the weekly batch start when the bank rule goes live (R-BANK-GATE)"}
    st = SVF.cluster_state()
    res = CB._resolver(st)
    a, b = res(a), res(b)
    if a == b:
        return {"applied": False, "why": "already one cluster"}
    main, camps = CB.main_posting(), _camps()
    ua, ub = _in_use(a, main, camps, res), _in_use(b, main, camps, res)
    week = CB.week_key(now)
    if ua and ub:
        entry = {"id": f"merge_held-{min(a, b)}-{max(a, b)}-{week}", "kind": "merge_held", "cluster": a, "into": b, "before": "two clusters",
                 "after": "two clusters", "at": CB._iso(now), "by": CB.AUTO, "why": f"same structure, but {a} is {ua} and {b} is {ub}: "
                 "kept apart for review", "evidence": {"ruled_by": by, "reader_why": str(why)[:300]}, "applied": True, "undone": None}
        CB._log_write(entry=entry)
        return {"applied": False, "why": entry["why"]}
    older, newer = sorted((a, b), key=lambda c: _age_key(st, c))
    src, into = (newer, older) if not _in_use(newer, main, camps, res) else (older, newer)
    aid = f"merge-{src}-{into}-{week}"
    if any(x.get("id") == aid and x.get("applied") and not x.get("undone") for x in CB._log()["actions"]):
        return {"applied": False, "why": "already merged this week"}
    tests = sorted({t.get("id") for t in camps if res(CB._cid(t)) == src and t.get("id")})
    entry = {"id": aid, "kind": "merge", "cluster": src, "into": into, "before": CB.state_of(src, st), "after": "merged",
             "snap": {"merged": None}, "at": CB._iso(now), "by": CB.AUTO,
             "why": f"same structure as {into} (ruled by {by}): {str(why)[:200]}", "evidence": {"tests_kept": tests, "ruled_by": by},
             "applied": False, "undone": None}
    CB._log_write(entry=entry)
    with SVF._StoreLock():
        st = SVF.cluster_state()
        st["merged"][src] = {"into": into, "at": CB._iso(now), "by": CB.AUTO, "action": aid, "shared": [],
                             "evidence": f"upbank-1125 weekly batch ({by}): {str(why)[:300]}"}
        SVF._dump(SVF.CLUSTERS, st)
    SVF._log_cluster(f"MERGE {src} -> {into} by the bank rule (ruled by {by}): {str(why)[:200]}")
    CB._log_write(update={"id": aid, "applied": True})
    return {"applied": True, "merged": src, "into": into, "action": aid}


def unmerge(src: str, person: str, now=None, from_action: bool = False) -> dict:
    """Vincent only: the merged id comes back as its own cluster (kept in st["unmerged"]); the pair is ruled apart so it is not merged
    again. Called by cluster_bank.undo for a merge line."""
    import cluster_bank as CB
    import source_video_fit as SVF
    from datetime import datetime, timezone
    if person != "Vincent":
        raise PermissionError("Only Vincent can undo a merge.")
    now = now or datetime.now(timezone.utc)
    src = str(src).upper()
    with SVF._StoreLock():
        st = SVF.cluster_state()
        m = st["merged"].pop(src, None)
        if not m:
            return {"changed": False, "why": f"{src} is not merged"}
        st.setdefault("unmerged", {})[src] = {**m, "unmerged_at": CB._iso(now), "unmerged_by": person}
        ap = {tuple(sorted(p)) for p in st.get("apart") or []}
        ap.add(tuple(sorted((src, str(m.get("into") or "").upper()))))
        st["apart"] = [list(p) for p in sorted(ap)]
        SVF._dump(SVF.CLUSTERS, st)
    SVF._log_cluster(f"UNMERGE {src} (was into {m.get('into')}) by {person}")
    if not from_action and m.get("action"):
        CB._log_write(update={"id": m["action"], "undone": {"at": CB._iso(now), "by": person}})
    return {"changed": True, "back": src, "was_into": m.get("into")}


if __name__ == "__main__":
    print(json.dumps(from_acks(dry="--dry" in sys.argv), indent=1))
