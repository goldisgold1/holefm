"""New Strategy Clusters from the Reel labels (clusterfit-1113).

Vincent 2026-11-13: "make sure the cluster part is bulletproof, gemini need to understand what a cluster is, give it a list of cluster
and it definitions so it can match" (after "We only keep our current production cluster then proceed to get new sources in then let
it produce new desirws and cluster").

core/reel_labels.py (label v2) names a cluster only on a proven DNA match; every other Reel is "new" with its own pattern (situation,
trigger, central action, viewer question, payoff, name, key). This module turns those into new clusters:

  1 GROUP    v2 labels with cluster_guess "new", by pattern key; keys that share most of their words join one group.
  2 ENOUGH   a group needs 3+ Reels from 2+ creators (the same bar as the Analyst's discovery, source_video_fit.discover).
  3 CONFIRM  ONE Gemini text call per group: every existing cluster's DNA (live, held and archived-by-hold all count: a new cluster
             must be NEW) + the group's Reel patterns -> {same_as: <id> | "none", name, dna, guardrail}. same_as = an existing cluster:
             nothing is created, the key is remembered as that cluster's.
  4 CREATE   same_as "none" -> NC<next> through the Analyst's own create path (source_clusters.json discovered + the Strategy
             Clusters catalog row with the DNA + a board note to the Strategist + the cluster log).
poscards-1122 T6 (plan 2026-11-22-positioning-cards.md) puts three gates in front of CREATE, in this order:
  DUP        dup_check_pure (free): (a) situation + central action word overlap 0.5+ with a bank cluster, or (b) more than half the
             group's Reels already fit one existing cluster (fit 60+, situation AND central action matched) -> remembered as that one.
             A group whose name is a Format (positioning_codebook.is_format) is never a cluster.
             ap1129 FMT/TW: switch "format_level" on = format_level.birth_decision instead (the same call the Analyst's discover
             path makes): format first, the same bit merges, the grey band waits on ONE owner card (no paid check).
  SECOND     after the Gemini check says "none", a second blind reader (positioning_values, Task 8) must also answer "none"; the group
             waits as waiting_second_read until it does. Naming a cluster -> remembered as that one.
  RULE       created only while positioning_values.auto_on("cluster") is true (R-NEW-CLUSTERS-ONLY promoted); else ready_waiting_rule.
  A created cluster is provisional for the codebook's provisional_days (30) with the second read stored on the row.
Once only: every group key is decided once (state/label_clusters.json); a created cluster is never created twice.
Caps: CONFIRM_MAX_DAY Gemini calls and CREATE_MAX_DAY new clusters a day; spend counts into the labels' daily spend cap.
No video, no Instagram load: labels only.  CLI: python -m core.label_clusters run [--dry] | show
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("LABEL_CLUSTERS_STATE_DIR") or ROOT / "state")
FILE = STATE / "label_clusters.json"
LOCK = STATE / ".label_clusters.lock"
MIN_REELS, MIN_HANDLES = 3, 2
CONFIRM_MAX_DAY, CREATE_MAX_DAY = 10, 3
JOIN = 0.6                 # word overlap (Jaccard) for two pattern keys to be one group
CONFIRM_HOOK = None        # tests: fn(prompt) -> dict
CREATE_HOOK = None         # tests: fn(cid, cluster) -> None
SECOND_READ_HOOK = None    # tests: fn(key, cand, ans) -> {"same_as": id | "none"} | None (not answered yet)
AUTO_ON_HOOK = None        # tests: fn() -> bool
DUP_DNA_MIN = 0.5          # poscards-1122 T6 (a): situation + central action word overlap that makes a duplicate
DUP_FIT_MIN = 60           # poscards-1122 T6 (b): a Reel fit that counts as "already that cluster"
FORMAT_ON_HOOK = None      # tests: fn() -> bool (ap1129 FMT: the format level switch, upstream_switches "format_level")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(FILE, {}) or {}
    d.setdefault("v", 1)
    d.setdefault("decided", {})   # group key -> {"result": "created" | "same_as" | "skipped", "id", "at", ...}
    d.setdefault("days", {})      # YYYY-MM-DD -> {"confirms": n, "creates": n, "usd": x}
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, FILE)


def _words(k: str) -> set:
    return {w for w in str(k or "").split("_") if w and w not in ("and", "the", "a", "of", "to", "her", "his", "with")}


def groups(labels: dict, creator_of, label_v: int | None = None) -> list[dict]:
    """New-pattern groups from v2 labels: [{key, codes, handles, patterns}] (biggest first). creator_of(code) -> handle.
    label_v: the label version that counts (default the Reel labels'; core/carousel_labels passes its own, poscards-1122 T13)."""
    import reel_labels as RL
    want_v = RL.LABEL_V if label_v is None else label_v
    rows = []
    for code, lab in labels.items():
        if not isinstance(lab, dict) or lab.get("v") != want_v or lab.get("cluster_guess") != "new":
            continue
        npat = lab.get("new_pattern") or {}
        if npat.get("key"):
            rows.append((code, npat))
    gs: list[dict] = []
    for code, npat in sorted(rows, key=lambda r: r[1]["key"]):
        w = _words(npat["key"])
        best = None
        for g in gs:
            inter, union = len(w & g["words"]), len(w | g["words"])
            if g["key"] == npat["key"] or (union and inter / union >= JOIN):
                best = g
                break
        if not best:
            best = {"key": npat["key"], "words": set(w), "codes": [], "handles": set(), "patterns": []}
            gs.append(best)
        best["codes"].append(code)
        h = creator_of(code)
        if h:
            best["handles"].add(h)
        best["patterns"].append(npat)
    out = [{"key": g["key"], "codes": g["codes"], "handles": sorted(g["handles"]), "patterns": g["patterns"]} for g in gs]
    out.sort(key=lambda g: (-len(g["handles"]), -len(g["codes"])))
    return out


FAMILY_HOOK = None   # tests: fn() -> {code: family id}
MARKET_SPACE = ROOT / "state" / "market_space.json"


def reel_families() -> dict:
    """code -> fingerprint family id (core/market_space.py, family zoom, nightly). Read as JSON: no numpy here. {} when missing."""
    if FAMILY_HOOK is not None:
        return FAMILY_HOOK()
    gs = ((_read(MARKET_SPACE, {}) or {}).get("reel") or {}).get("groups") or {}
    out = {}
    for gid, g in sorted(gs.items()):
        if isinstance(g, dict) and g.get("level") == "family":
            for c in g.get("members") or []:
                out.setdefault(str(c).split(":")[-1], gid)
    return out


def cell_groups(labels: dict, creator_of, fam: dict | None = None, vlist: dict | None = None) -> list[dict]:
    """VIDEO/R-VERTICAL (Nov 30, measured: 855 pattern keys for 944 "new" Reels, 791 used once: free text never repeats). Open-ground
    Reels grouped by their vertical cell (format x desire, verticals.assign) first, then inside a cell by fingerprint family; a Reel
    with no family yet sits in its cell's "unmapped" group. Reels already in a vertical are not grouped. Same row shape as groups()."""
    import reel_labels as RL
    import verticals as VT
    fam = reel_families() if fam is None else fam
    vlist = VT.verticals() if vlist is None else vlist
    by: dict = {}
    for code, lab in labels.items():
        if not isinstance(lab, dict) or lab.get("v") != RL.LABEL_V or not lab.get("format"):
            continue
        j = VT.assign(lab, code, vlist)
        if not j.startswith("open:"):
            continue
        cell, f = j[5:], fam.get(code) or "unmapped"
        g = by.setdefault((cell, f), {"key": f"cell:{cell}:{f}", "cell": cell, "family": f, "codes": [], "handles": set(), "patterns": []})
        g["codes"].append(code)
        h = creator_of(code)
        if h:
            g["handles"].add(h)
        g["patterns"].append(lab.get("new_pattern") or {})
    out = [{**g, "handles": sorted(g["handles"])} for g in by.values()]
    out.sort(key=lambda g: (-len(g["handles"]), -len(g["codes"]), g["key"]))
    return out


def _text_words(s) -> set:
    return _words(re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()))


def dup_check_pure(cand: dict, bank: list[dict], fits: list[list[dict]]) -> dict:
    """poscards-1122 T6. cand = {key, dna, codes}; bank = [{id, dna}] (merged-away clusters left out); fits[i] = the cluster_fits of
    the i-th Reel. -> {"dup_of": id | None, "why"}."""
    import reel_labels as RL
    dna = cand.get("dna") or {}
    cw = _text_words(f"{dna.get('situation') or ''} {dna.get('central_action') or ''}")
    best = None
    for b in bank or []:
        if b.get("merged_into") or str(b.get("state") or "") == "merged":
            continue
        bd = b.get("dna") or {}
        bw = _text_words(f"{bd.get('situation') or ''} {bd.get('central_action') or ''}")
        if not cw or not bw:
            continue
        j = len(cw & bw) / len(cw | bw)
        if j >= DUP_DNA_MIN and (best is None or j > best[1]):
            best = (b.get("id"), j)
    if best:
        return {"dup_of": best[0], "why": f"same DNA as {best[0]} (situation + central action word overlap {best[1]:.2f})"}
    n = max(len(cand.get("codes") or []), len(fits or []))
    count: dict = {}
    for row in fits or []:
        for cid in {f.get("id") for f in row or [] if isinstance(f, dict) and float(f.get("fit") or 0) >= DUP_FIT_MIN
                    and all(k in (f.get("matched") or []) for k in RL.MUST_MATCH)}:
            count[cid] = count.get(cid, 0) + 1
    hits = sorted(((c, cid) for cid, c in count.items() if cid and c * 2 > n), reverse=True)
    if hits:
        return {"dup_of": hits[0][1], "why": f"{hits[0][0]} of {n} Reels already fit {hits[0][1]} (fit {DUP_FIT_MIN}+, situation + central action)"}
    return {"dup_of": None, "why": "no bank cluster shares its situation + central action, and no cluster holds most of its Reels"}


def _is_format(text) -> bool:
    try:
        import positioning_codebook as PC
        return PC.is_format(text)
    except Exception:  # noqa: BLE001 - codebook not readable: the label formats still apply
        import reel_labels as RL
        t = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
        return t in set(RL.FORMATS) | {"thirst_trap", "talking_head", "viral", "captioned_movement", "carousel"}


def _second_read(g: dict, cand: dict, ans: dict):
    """The second blind reader (positioning_values, Task 8) for dim "cluster": {"same_as": id | "none"}, or None while it has not
    answered. Until Task 8 is live this is a stub: no answer, the group waits."""
    if SECOND_READ_HOOK:
        return SECOND_READ_HOOK(g["key"], cand, ans)
    try:
        import positioning_values as PV
        return PV.second_read("cluster", g["key"], {"codes": g["codes"], "handles": g["handles"], "dna": cand.get("dna"),
                                                    "name": ans.get("name"), "proposed_dna": ans.get("dna")})
    except Exception:  # noqa: BLE001 - not built yet (Task 8) or no answer: the group waits
        return None


def _auto_on() -> bool:
    if AUTO_ON_HOOK:
        return bool(AUTO_ON_HOOK())
    try:
        import positioning_values as PV
        return bool(PV.auto_on("cluster"))
    except Exception:  # noqa: BLE001 - rule not promoted / Task 8 not live: nothing is created
        return False


def _provisional_days() -> int:
    try:
        import positioning_codebook as PC
        return PC.rule(PC.load(), "provisional_days")
    except Exception:  # noqa: BLE001
        return 30


def _format_on() -> bool:
    """ap1129 FMT (owner decision Nov 29): with the switch on, the duplicate check is core/format_level.dup_check (a different
    format is never a duplicate; the same bit in one format merges; the grey band goes to a person's possible-twin list).
    Off (absent, unreadable) = today's dup_check_pure, unchanged."""
    if FORMAT_ON_HOOK is not None:
        return bool(FORMAT_ON_HOOK())
    try:
        import upstream_switches as US
        return US.on("format_level")
    except Exception:  # noqa: BLE001 - unreadable switch = off
        return False


def _vt_mode():
    """BIRTHGATE (Vincent Nov 29-30): core/verticals.mode(): "verticals" (closed list, never a new cluster), "gate" (born only at the
    volume gate) or None (everything below runs as before). Unreadable = None only when the module is missing; any other error = closed."""
    try:
        import verticals as VT
    except ImportError:
        return None
    try:
        return VT.mode()
    except Exception:  # noqa: BLE001 - a gate we cannot read never births
        return "verticals"


def ready(g: dict) -> bool:
    import upstream_switches as US   # upstream-1126: one birth bar for both writers (R-CLUSTER-BIRTH once live)
    mr, mh = US.birth_bar((MIN_REELS, MIN_HANDLES))
    return len(g["codes"]) >= mr and len(g["handles"]) >= mh


def known_clusters() -> list[dict]:
    """Every cluster that already exists (live, held, discovered; not merged away): id, name, DNA."""
    import cluster_intelligence as CI
    import source_video_fit as SVF
    st = SVF.cluster_state()
    merged = {str(k).upper() for k in (st.get("merged") or {})}
    out = []
    for c in CI.dataset().get("clusters") or []:
        cid = str(c.get("id") or "")
        if not cid or cid.upper() in merged:
            continue
        dna = c.get("dna") if isinstance(c.get("dna"), dict) else {}
        out.append({"id": cid, "name": str(c.get("label") or cid)[:90], "pattern": str(c.get("original_pattern") or "")[:300],
                    "dna": {k: str(v)[:220] for k, v in dna.items() if v}})
    return out


def confirm_prompt(g: dict, known: list[dict]) -> str:
    import reel_labels as RL
    kl = "\n".join(f"- {c['id']} \"{c['name']}\": " + ("; ".join(f"{k}: {c['dna'][k]}" for k in RL.DNA_KEYS if c["dna"].get(k))
                                                    or c["pattern"]) for c in known)
    pats = "\n".join("- " + "; ".join(f"{k}: {p[k]}" for k in ("name",) + RL.DNA_KEYS[1:] if p.get(k)) for p in g["patterns"][:12])
    return f"""You decide whether a group of Instagram Reels is a NEW Strategy Cluster for an adult-creator agency's market research.
{RL.CLUSTER_DEF}

Existing clusters (id "name": DNA):
{kl}

The group: {len(g['codes'])} Reels from {len(g['handles'])} creators. Each Reel's own pattern:
{pats}

1. Is this group the SAME structure as an existing cluster (situation AND central action match)? same_as = that id, else "none".
2. If "none": write the new cluster's name (4-8 words, like the existing names: "<situation> x <payoff>"), its DNA (hook,
   situation, trigger, central_action, viewer_question, payoff; one sentence each, general enough for every Reel in the group,
   specific enough to tell it from every existing cluster) and a guardrail (what does NOT belong). Answer ONLY with JSON."""


def confirm_schema(known: list[dict]) -> dict:
    import reel_labels as RL
    return {"type": "OBJECT", "properties": {
        "same_as": {"type": "STRING", "enum": [c["id"] for c in known] + ["none"]},
        "name": {"type": "STRING"}, "guardrail": {"type": "STRING"},
        "dna": {"type": "OBJECT", "properties": {k: {"type": "STRING"} for k in RL.DNA_KEYS}, "required": list(RL.DNA_KEYS)}},
        "required": ["same_as", "name", "dna", "guardrail"]}


def _confirm(g: dict, known: list[dict]) -> tuple[dict, float]:
    if CONFIRM_HOOK:
        return CONFIRM_HOOK(confirm_prompt(g, known)), 0.0
    import market_trends as MT
    import reel_labels as RL
    s = MT.settings()
    raw, usage = RL.gemini(confirm_prompt(g, known), [], s["label_model"], confirm_schema(known))
    return json.loads(raw), RL.cost(usage, s)


def _create(g: dict, ans: dict, log=print, now: datetime | None = None, second: dict | None = None) -> str:
    """NC<next> through the Analyst's own path (source_video_fit): discovered row + catalog row (with the DNA) + log + board note."""
    if _vt_mode() == "verticals":   # BIRTHGATE: verticals are a closed list; the write point refuses every new cluster
        raise ValueError("verticals are a closed list (R-CLUSTER-BIRTH): no writer makes a new cluster")
    if _is_format(g.get("key")) or _is_format((ans or {}).get("name")):   # poscards-1122 T8: the write point refuses a Format
        raise ValueError(f"{g.get('key')!r} / {(ans or {}).get('name')!r} is a Format: a Format is never a cluster")
    import reel_labels as RL
    import source_video_fit as SVF
    st = SVF.cluster_state()
    n = 1 + max([int(x[2:]) for x in st["discovered"] if str(x)[2:].isdigit()] or [0])
    cid = f"NC{n}"
    dna = {k: str((ans.get("dna") or {}).get(k) or "")[:300] for k in RL.DNA_KEYS}
    c = {"id": cid, "key": g["key"], "name": str(ans.get("name") or g["key"])[:80], "premise": dna.get("situation") or g["key"],
         "examples": [{"code": code} for code in g["codes"][:12]], "live": True, "created_at": _iso(),
         "origin": g.get("origin") or "auto-discovered from Reel labels (clusterfit-1113: label v2 'new' patterns, confirmed not an existing cluster)",
         "evidence": g.get("evidence") or f"{len(g['codes'])} Reels from {len(g['handles'])} creators share pattern '{g['key']}' and match no existing cluster",
         "dna": dna, "guardrail": str(ans.get("guardrail") or "")[:300],
         # poscards-1122 T6: provisional for the codebook's provisional_days; the second blind read that agreed is kept on the row
         "state": "provisional", "provisional_until": _iso((now or _now()) + timedelta(days=_provisional_days())),
         "second_read": dict(second or {})}
    if CREATE_HOOK:
        CREATE_HOOK(cid, c)
        return cid
    st["discovered"][cid] = c
    SVF._dump(SVF.CLUSTERS, st)
    SVF._log_cluster(f"CREATE {cid} '{c['name']}': {c['evidence']} (labels); examples " + ", ".join("ig:" + x for x in g["codes"][:8]))
    card = SVF._board_note(f"New cluster {cid} (provisional until {c['provisional_until'][:10]}): {c['name']}",
                           f"{c['evidence']}.\nSituation: {dna['situation']}\nCentral action: {dna['central_action']}\nPayoff: {dna['payoff']}\n"
                           f"Creators: {', '.join('@' + h for h in g['handles'][:8])}\nFrom the Reel labels (clusterfit-1113). It is open for "
                           "Stage A (not held): rank it with the Strategist's next pick.", f"cf-cluster-{cid}", log=log)
    st = SVF.cluster_state()
    st["discovered"][cid]["card"] = card
    SVF._dump(SVF.CLUSTERS, st)
    SVF.catalog_row(cid, dna=dna, log=log)
    try:   # poscards-1122 T8: one line in Vincent's weekly digest (Undo archives it); never undoes the create
        import positioning_values as PV
        PV.log_event("added", "cluster", cid, cards=["@" + h for h in g["handles"][:20]], note=c["name"])
    except Exception:  # noqa: BLE001
        pass
    return cid


def map_group(gid: str, name: str | None, codes: list, labels: dict, creator_of) -> dict:
    """ap1128 G1 Task 6.2: one market-map Reel group (core/market_space, a Stage A candidate that passed the volume gate) as a birth
    group, so it goes through the SAME bar and checks as a label group (birth bar, Format, duplicate DNA / Reel fits, the Gemini check,
    the second blind read, the rule, the daily caps). Its representative pattern is the most common 'new' pattern among its Reels."""
    from collections import Counter
    pats = [(labels.get(c) or {}).get("new_pattern") for c in codes if (labels.get(c) or {}).get("cluster_guess") == "new"]
    pats = [p for p in pats if isinstance(p, dict) and p.get("key")]
    top = Counter(p["key"] for p in pats).most_common(1)
    rep = next((p for p in pats if p["key"] == top[0][0]), {}) if top else {}
    key = f"map:{gid}"
    hs = sorted({h for h in (creator_of(c) for c in codes) if h})
    return {"key": key, "codes": list(codes), "handles": hs, "patterns": [{**rep, "key": key, "name": name or rep.get("name") or gid}] + pats,
            "map_group": gid,
            "origin": f"born by the sourcing machine from market-map group {gid} '{name}' (ap1128 Task 6.2: passed the volume gate, "
                      "then the same birth bar and duplicate checks as every new cluster)",
            "evidence": f"{len(codes)} Reels from {len(hs)} creators in map group {gid} ('{name}'), a group that passes the volume gate "
                        "and matches no existing cluster"}


def map_dup(codes: list, labels: dict) -> dict:
    """ap1128 G1: is a map group really one of our clusters? Judged on its LABELLED Reels only (a big group with few labels must not
    pass because its unlabelled Reels count as "fits nothing"). -> {"dup_of": id | None, "why", "wait": reason | None}.
    Fewer labelled Reels than the birth bar = wait for labels (never born on thin evidence)."""
    import reel_labels as RL
    import upstream_switches as US
    bar = US.birth_bar((MIN_REELS, MIN_HANDLES))[0]
    lab = [c for c in codes if isinstance(labels.get(c), dict) and labels[c].get("v") == RL.LABEL_V]
    if len(lab) < bar:
        return {"dup_of": None, "why": "", "wait": f"{len(lab)} of its {len(codes)} Reels are labelled (needs {bar}+)"}
    d = dup_check_pure({"key": "", "dna": {}, "codes": lab}, [], [labels[c].get("cluster_fits") or [] for c in lab])
    return {"dup_of": d["dup_of"], "why": d["why"] + f" (of {len(lab)} labelled Reels)", "wait": None}


def _machine_groups(labels: dict, reels: dict, dry: bool, log=print, keep: dict | None = None) -> list:
    """The sourcing machine's Stage A picks for tonight (core/sheet_picks: switch picks_stage_a + each model's sourcing scope).
    keep (fix1201): receives the births doc, so the run logs each pick's real answer afterwards (sheet_picks.record_births)."""
    try:
        import sheet_picks as SP
        b = SP.stage_a_births(dry=dry)
        creator_of = lambda code: str((reels.get(code) or {}).get("creator") or "").lower() or None   # noqa: E731
        groups = [map_group(r["group"], r.get("name"), SP._members(r["group"]), labels, creator_of) for r in b.get("birth") or []]
        if keep is not None:   # only picks that really go to the checks get an answer logged
            keep["births"] = b
        return groups
    except Exception as exc:  # noqa: BLE001 - the label groups still run
        log(f"label_clusters: machine picks skipped: {type(exc).__name__}: {str(exc)[:120]}")
        return []


def map_outcomes(out: dict, vt_rows: list, decided: dict, keys: list) -> dict:
    """fix1201 (owner Dec 1 2026): what this run answered for each map pick (keys "map:<group>") -> {group: {"word", "id", "why"}},
    read from the run's own result: the vertical gate first (join / watching / proposal), then the checks after it (waiting, same as,
    format, possible twin, waiting for the second read / the rule, error, born). A pick decided on an earlier run says so; one the run
    never reached (a daily cap) says that."""
    res: dict = {}

    def put(key, word, cid=None, why=None):
        if str(key or "").startswith("map:"):
            res[str(key)[4:]] = {"word": word, "id": cid, "why": str(why or "")[:200]}
    for key, vb, *_rest in vt_rows or []:
        v = (vb or {}).get("verdict")
        if v == "join":
            put(key, "join", vb.get("vertical"), vb.get("why"))
        elif v == "watching":
            put(key, "proposal" if vb.get("proposal") else "watching", vb.get("proposal"), vb.get("why"))
    for w in out.get("waiting") or []:
        put(w.get("key"), "waiting", None, w.get("why") or f"{w.get('reels')} Reels from {w.get('creators')} creators: under the birth bar")
    for s in out.get("same_as") or []:
        put(s.get("key"), "same as", s.get("id"), s.get("why"))
    for f in out.get("format") or []:
        put(f.get("key"), "format", None, "a Format is never a cluster")
    for t in out.get("possible_twin") or []:
        put(t.get("key"), "possible twin", t.get("twin_of"), t.get("why"))
    for k in out.get("waiting_second_read") or []:
        put(k, "waiting for the second read")
    for k in out.get("ready_waiting_rule") or []:
        put(k, "waiting for the rule")
    for e in out.get("errors") or []:
        put(e.get("key"), "error", None, e.get("error"))
    for c in out.get("created") or []:
        put(c.get("key"), "would check" if c.get("would_check") else "born", c.get("id"), c.get("name"))
    for key in keys or []:
        if str(key).startswith("map:") and str(key)[4:] not in res:
            prev = (decided or {}).get(key)
            if isinstance(prev, dict):
                put(key, "decided earlier", prev.get("id"), f"{prev.get('result')} on {str(prev.get('at') or '')[:10]}")
            else:
                put(key, "not reached", None, out.get("skipped") or "")
    return res


def run(dry: bool = False, log=print, now: datetime | None = None, labels: dict | None = None, reels: dict | None = None,
        known: list[dict] | None = None, map_groups: list[dict] | None = None) -> dict:
    """labels / reels / known: tests only (else the live labels, state/sourcing.json and known_clusters()).
    map_groups: the sourcing machine's birth groups (map_group rows); None on a live run = asked from core/sheet_picks, None in a
    test run (labels passed) = none."""
    import reel_labels as RL
    live_inputs = labels is None
    now = now or _now()
    day = now.astimezone(timezone.utc).date().isoformat()
    out = {"groups": 0, "ready": 0, "created": [], "same_as": [], "format": [], "waiting_second_read": [], "ready_waiting_rule": [],
           "waiting": [], "skipped": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another run"}
        d = load()
        pend = d.setdefault("pending", {})   # poscards-1122 T6: key -> {stage, ans, at}: checked "none", waiting for the second read / rule
        cnt = d["days"].setdefault(day, {"confirms": 0, "creates": 0, "usd": 0.0})
        if reels is None:
            reels = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
        if labels is None:
            labels = RL.load()["labels"]
        _cr = lambda code: str((reels.get(code) or {}).get("creator") or "").lower() or None
        gs = cell_groups(labels, _cr) if _vt_mode() == "verticals" else groups(labels, _cr)   # VIDEO/R-VERTICAL: cell, then family
        out["groups"] = len(gs)
        machine: dict = {}   # fix1201: the births doc of tonight's map picks (their answer is logged after the loop)
        if map_groups is None and live_inputs:   # ap1128 G1 Task 6.2: after the label groups (their order is unchanged)
            map_groups = _machine_groups(labels, reels, dry, log=log, keep=machine)
        gs = gs + list(map_groups or [])
        out["map_groups"] = [g["key"] for g in map_groups or []]
        fixed_known = known
        known = None
        fmt_on = _format_on()   # ap1129 FMT: off = every line below runs as before
        bank_fmt: dict = {}
        if fmt_on:
            out["possible_twin"] = []
            try:   # ap1129 TW: the owner's twin answers are read once, the unanswered default applied, before any group is checked
                import format_level as FL
                out["twin_tick"] = FL.tick(known=list(fixed_known) if fixed_known is not None else None, now=now, dry=dry)
            except Exception as exc:  # noqa: BLE001 - a failing tick never stops the run; the twins keep waiting
                out["twin_tick"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}

        def _bf(ids):
            import format_level as FL
            miss = [str(i).upper() for i in ids if str(i).upper() not in bank_fmt]
            if miss:
                bank_fmt.update(FL.bank_formats(labels, miss))
            return bank_fmt

        vt_mode = _vt_mode()   # BIRTHGATE: None = off, every line below runs as before
        vt_rows: list = []
        vt_inp = None
        if vt_mode:
            import verticals as VT
            vt_inp = VT.inputs()

        def decide(g, result, cid, by, why=""):
            d["decided"][g["key"]] = {"result": result, "id": cid, "at": _iso(now), "reels": len(g["codes"]), "by": by, "why": why[:200]}
            pend.pop(g["key"], None)

        for g in gs:
            if g["key"] in d["decided"]:
                continue
            if vt_mode:   # BIRTHGATE: the ONE birth gate (core/verticals.birth), before any check that costs money
                vb = VT.birth(g["key"], g["codes"], g["handles"], labels, vt_inp, now, dry=True,
                              origin="map" if g.get("map_group") else "labels")
                vt_rows.append((g["key"], vb, len(g["codes"]), len(g["handles"]), "map" if g.get("map_group") else "labels"))
                if vb["verdict"] == "join":
                    out.setdefault("joined", []).append({"key": g["key"], "vertical": vb["vertical"]})
                    if not dry:
                        decide(g, "same_as", vb["vertical"], "vertical", vb["why"])
                        _save(d)
                    continue
                if vb["verdict"] == "watching":
                    out.setdefault("watching", []).append({"key": g["key"], "reels": len(g["codes"]), "why": vb["why"][:120]})
                    continue
            if not ready(g):
                out["waiting"].append({"key": g["key"], "reels": len(g["codes"]), "creators": len(g["handles"])})
                continue
            if g.get("map_group"):   # ap1128 G1: a map group is judged on its labelled Reels first
                md = map_dup(g["codes"], labels)
                if md["wait"]:
                    out["waiting"].append({"key": g["key"], "reels": len(g["codes"]), "creators": len(g["handles"]), "why": md["wait"]})
                    continue
                if md["dup_of"] and fmt_on:   # ap1129 FMT: a different format is never a duplicate (then the checks below go on)
                    import format_level as FL
                    if FL.format_differs(g["codes"], md["dup_of"], labels, _bf([md["dup_of"]])):
                        md = {**md, "dup_of": None}
                if md["dup_of"]:
                    out["same_as"].append({"key": g["key"], "id": md["dup_of"], "by": "map_dup", "why": md["why"]})
                    if not dry:
                        decide(g, "same_as", md["dup_of"], "map_dup", md["why"])
                        _save(d)
                    continue
            out["ready"] += 1
            rep = next((p for p in g["patterns"] if p.get("key") == g["key"]), g["patterns"][0])
            if _is_format(g["key"]) or _is_format(rep.get("name")):          # a Format is never a cluster
                out["format"].append({"key": g["key"], "name": rep.get("name")})
                if not dry:
                    decide(g, "skipped", None, "format", "a Format is never a cluster")
                    _save(d)
                continue
            known = known if known is not None else (list(fixed_known) if fixed_known is not None else known_clusters())
            cand = {"key": g["key"], "dna": {k: rep.get(k) or "" for k in ("situation", "central_action")}, "codes": g["codes"]}
            p = pend.get(g["key"])
            if not p:
                if fmt_on:   # ap1129 FMT + TW: format first, then "the same bit"; the grey band waits for a person (no paid check).
                    import format_level as FL   # TW: the ONE check both writers run (format_level.birth_decision)
                    bd = FL.birth_decision(g["key"], cand, known, labels, _bf([c["id"] for c in known]), now=now, dry=dry,
                                           meta={"origin": "labels", "creators": len(g["handles"])})
                    if bd["verdict"] == "twin":
                        out["possible_twin"].append({"key": g["key"], "twin_of": bd["twin_of"], "why": bd["why"]})
                        continue
                    dup = {"dup_of": bd["dup_of"], "why": bd["why"], "by": bd["by"] if bd["by"] != "dup_check" else None}
                else:
                    dup = dup_check_pure(cand, known, [(labels.get(c) or {}).get("cluster_fits") or [] for c in g["codes"]])
                if dup["dup_of"]:
                    by = dup.get("by") or "dup_check"
                    out["same_as"].append({"key": g["key"], "id": dup["dup_of"], "by": by, "why": dup["why"]})
                    if not dry:
                        decide(g, "same_as", dup["dup_of"], by, dup["why"])
                        _save(d)
                    continue
                if cnt["confirms"] >= CONFIRM_MAX_DAY:
                    out["skipped"] = f"{CONFIRM_MAX_DAY} checks today (cap)"
                    break
                if dry:
                    out["created"].append({"key": g["key"], "would_check": True, "reels": len(g["codes"]), "creators": len(g["handles"])})
                    continue
                try:
                    ans, usd = _confirm(g, known)
                except Exception as exc:  # noqa: BLE001  one failing check never stops the run; tried again next run
                    out.setdefault("errors", []).append({"key": g["key"], "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
                    continue
                cnt["confirms"] += 1
                cnt["usd"] = round(cnt["usd"] + usd, 6)
                same = str(ans.get("same_as") or "none")
                if same != "none" and any(c["id"] == same for c in known):
                    out["same_as"].append({"key": g["key"], "id": same, "by": "gemini_check"})
                    decide(g, "same_as", same, "gemini_check")
                    _save(d)
                    continue
                p = pend[g["key"]] = {"stage": "waiting_second_read", "ans": ans, "at": _iso(now)}
                _save(d)
            if dry:
                out[p["stage"]].append(g["key"])
                continue
            sr = _second_read(g, cand, p["ans"])
            if not sr:
                p["stage"] = "waiting_second_read"
                out["waiting_second_read"].append(g["key"])
                _save(d)
                continue
            same = str(sr.get("same_as") or "none")
            if same != "none":
                if any(c["id"] == same for c in known):
                    out["same_as"].append({"key": g["key"], "id": same, "by": "second_read"})
                    decide(g, "same_as", same, "second_read")
                else:   # names a cluster we do not know: not an agreement, ask again next run
                    out["waiting_second_read"].append(g["key"])
                _save(d)
                continue
            if not _auto_on():
                p.update(stage="ready_waiting_rule", second_read=sr)
                out["ready_waiting_rule"].append(g["key"])
                _save(d)
                continue
            if cnt["creates"] >= CREATE_MAX_DAY:
                out["skipped"] = f"{CREATE_MAX_DAY} new clusters today (cap); the rest wait for tomorrow"
                break
            ans = p["ans"]
            cid = _create(g, ans, log=log, now=now, second=sr)
            cnt["creates"] += 1
            d["decided"][g["key"]] = {"result": "created", "id": cid, "at": _iso(now), "reels": len(g["codes"]),
                                      "creators": g["handles"][:12], "name": ans.get("name"), "state": "provisional"}
            pend.pop(g["key"], None)
            out["created"].append({"key": g["key"], "id": cid, "name": ans.get("name")})
            if fixed_known is not None:
                fixed_known = list(fixed_known) + [{"id": cid, "dna": ans.get("dna") or {}}]
            known = None   # the next check sees the new cluster too
            _save(d)
        try:   # sourcing2-1202 C-SL05: the readers' own names, questioned and merged, before the piles are swept (switch off = {"off"})
            import open_lists as OL
            out["open_lists"] = OL.nightly(labels, reels, _iso(now), dry=dry) if live_inputs else {"off": "test inputs"}
        except Exception as exc:  # noqa: BLE001 - the open lists never stop the label run
            out["open_lists"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if vt_mode and not dry:   # piles-1201: every whole open pile through the same gate, once a run
            try:
                out["piles"] = VT.sweep_piles(labels, vt_inp, now, state_dir=STATE)
            except Exception as exc:  # noqa: BLE001 - a failing pile sweep never stops the label run
                out["piles"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if vt_mode and vt_rows and not dry:   # BIRTHGATE: one write for the whole run
            try:
                VT.record_many(vt_rows, now, state_dir=STATE)   # A4: this run's own state dir
            except Exception as exc:  # noqa: BLE001 - the record is a view; the next run records again
                out["watching_record_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        if machine.get("births") and not dry:   # fix1201: each map pick's real answer from this run, never "done" before it
            try:
                import sheet_picks as SP
                out["births_logged"] = SP.record_births(
                    machine["births"], map_outcomes(out, vt_rows, d.get("decided") or {}, [g["key"] for g in map_groups or []]),
                    now=_iso(now))
            except Exception as exc:  # noqa: BLE001 - the shadow line is a record; the label run's own work stands
                out["births_log_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        d["last_run"] = {"at": _iso(now), **{k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}}
        if not dry:
            _save(d)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "show"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.cmd == "run":
        print(json.dumps(run(dry=a.dry), indent=1, ensure_ascii=False, default=str))
    else:
        print(json.dumps(load(), indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main()
