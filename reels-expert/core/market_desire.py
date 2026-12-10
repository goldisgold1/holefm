"""v224 (task_v224; Vincent 2026-10-28 22:04 ICT "Idk u decide lets close all the loops", COS decided): close the open loops of
the v222 owner model ("ICP = the market's core desire, found by grouping competitor Reels; a cluster test = ICP desire + POS").

What lives here (state/market_desire.json, UNPINNED; the write worker grant 'market_desire'):
  1. Competitor ICP + POS read, one per competitor (account level). The server only PREPS the inputs (the existing
     marketing_competitor_dossier material: card / bio, research row, profile grid, recent + outlier Reels with their
     source_position / persona_tags / cluster) and STORES the Grok Analyst's read: core_desire (one line: the fantasy / desire
     she sells), desire_group (the bank group it belongs to), POS (what she is remembered for: bio, grid, persona), evidence
     Reel ids, confidence. Each read carries the dossier fingerprint: when the dossier refreshes (new scrape / new analysed
     Reels) the read turns 'stale' and the competitor is due again.
  2. Market desire bank (read-only): competitor reads grouped by desire_group, with counts, creators, evidence and the
     clusters linked to the group (tagged clusters + the clusters the evidence Reels sit in).
  3. Per-cluster core_desire tag, proposed by the Analyst from the bank (stored as a tag, history kept). The next-cluster
     pick shows the desire + bank strength; the pick stays the owner's (marketing_next_cluster_confirm unchanged).
  4. 30-day model check (replaces the v222 "minimum data: not set"): the model (ICP / POS) is SUSPECTED only when
     30+ days of cluster testing AND 3+ distinct clusters tested, each with a read of 3,000+ reach, AND every one of those
     clusters is low on PVR and on the other stats (no attention pass, organic US under 30%, PVR under 2.5%). Flag to Vincent
     only; no automatic action; no bot edits ICP / POS / Brand Core / the model.
     (v225 replaces this rule, see 8.)

v225 (task_v225; Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our
grokbot systems"; model agreed 22:05-22:32 ICT) hardwires the desire / POS / model system and AMENDS v224:
  5. ONE ICP (ICP-01) -> a FIXED desire bank of 3-6 core desires. The Analyst proposes the list from the competitor reads
     (v224 groups above); Vincent approves it (decision card; the COS records his words). A new proposal never replaces the
     approved list until Vincent approves it. v224's free-text bank groups are the evidence, not the bank.
  6. Every cluster carries TWO tags: desire (one desire of the fixed bank) and POS fit (POS-01 / POS-02). The Analyst
     proposes, the Strategist confirms. Only confirmed tags count. The next-cluster pick shows both (confirm unchanged).
  7. Desire status: validated = 2 distinct clusters tagged with it pass Stage A; weak (failed) = 3 distinct clusters tagged
     with it parked on low attention after a fair test (qualified account, the full 6 Reels, 3,000+ reach). Low USR never
     counts against a desire (USR package -> USR repair). A weak desire stays in the bank marked weak, never deleted.
     POS = a chosen SET of clusters (plus bio / grid / Stories). POS-01 = the active set (every tested cluster without a
     confirmed POS-02 tag); POS-02 = a hypothesis set the Strategist drafts and Vincent approves (decision card). A POS is
     judged on PVR only from clusters that PASSED Stage A: validated = 2+ passing clusters at PVR 2.5%+; failed = 2 passing
     clusters both PVR under 2.5% at 3,000+ reach, equal age (the v221b trigger) -> POS-02 review. The active POS stays
     fixed while its clusters test.
  8. Model suspected (flag to Vincent only, decision card, no automatic action): POS-01 failed AND POS-02 failed AND 30+
     days AND 3+ distinct clusters tested, each 3,000+ reach. Early warning: low attention across all clusters and both POS
     sets. ICP-02 probe unchanged (operating_state parent_review). No bot edits ICP / POS / Brand Core / the model.
  9. Decision cards to Vincent (Weekly work, owner "you"; core/market_desire.py cards, root timer reels-desire-cards):
     approve the desire bank list, approve a POS-02 draft, the model-suspected flag. State/desire_pos_cards.json.

v226 (task_v226; Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops"):
  10. The competitor reads get a trigger: the same root timer (reels-desire-cards, `cards`) keeps ONE open Analyst card
      (owner analyst) listing the due competitors (processable, no current read) with live counts; it closes itself when
      none is due. The Grok Analyst is the only reader (no scoring here). progress() = competitor reads done / processable
      + the source Reels still waiting for the Analyst's video read (state/source_filter_queue.json status pending; the
      batch card itself is core/source_video_fit.py), shown on /api/desire-pos and the #desire view.

Run: python -m core.market_desire status | competitors | bank | model | overview | progress | cards [--dry] | prep HANDLE | init
"""
from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MD_STATE_DIR") or ROOT / "state")
STORE = STATE / "market_desire.json"
LOCK = STATE / ".market_desire.lock"

OWNER_V224 = ('Vincent 2026-10-28 22:04 ICT "Idk u decide lets close all the loops" (COS decided: competitor ICP + POS read with a'
              ' desire bank and per-cluster desire tag; model check minimum = 3 distinct clusters tested, each 3,000+ reach, after'
              ' 30 days; readable test names)')
MIN_REELS = 3                 # a competitor is processable with 3+ analysed Reels in her dossier
MIN_EVIDENCE = 2              # a read cites 2+ of her Reels
CONFIDENCE = ("low", "medium", "high")
# 4. model check (COS decision under Vincent's 22:04 words; doc values, not a gate on any Test)
MODEL = {"days": 30, "clusters": 3, "reach": 3000, "pvr": 2.5, "usr": 30.0}
NOT_SCORED = (None, "WAIT", "UNSCORED", "INVALID", "ERROR")

OWNER_V225 = ('Vincent 2026-10-28 22:36 ICT "Lets hardwire these new stuff with claude if needed for both the dashboard and our'
              ' grokbot systems" (model agreed 22:05-22:32 ICT: 1 ICP -> fixed desire bank 3-6 -> many clusters; desire + POS tag'
              ' per cluster; POS = a set of clusters; desire / POS / model rules)')
# v225 owner rules (Vincent 22:05-22:32 ICT); doc values, not gates on any Test
BANK = {"min": 3, "max": 6}
DESIRE = {"validated_clusters": 2, "weak_clusters": 3, "fair_reels": 6, "fair_reach": 3000}
POS = {"clusters": 2, "pvr": 2.5, "reach": 3000}   # pvr = the target; judge-1203: the band (fit_ladder.VISIT_BAND) decides
import fit_ladder as _FL  # noqa: E402  judge-1203 part 3


def pos_split(passing: list) -> tuple:
    """judge-1203 part 3 (Vincent Dec 3 "it should be at 2.5% but if its around 2% its fine ... below like 1.5% then theres a problem"):
    (read, ok, problem, watch) of the passing clusters. A read counts only with 3,000+ reach; ok = 2%+ (target or fine); problem =
    under 1.5%; watch = 1.5-2% (counts neither way)."""
    read, hi, lo, watch = [], [], [], []
    for c in passing or []:
        b = _FL.visits_band(c.get("pvr"), c.get("pvr_reach"), POS["reach"])
        if not b["counts"]:
            continue
        read.append(c)
        (hi if b["ok"] else lo if b["problem"] else watch).append(c)
    return read, hi, lo, watch
POS_IDS = ("POS-01", "POS-02")
STAGE_A = ("stage_a", "usr_repair")
PASS_RESULTS = ("A_PASS", "B_PASS")
PASS_DECISIONS = ("PASS", "A_PASS_PENDING_PVR")
CARDS = STATE / "desire_pos_cards.json"


class Refused(ValueError):
    pass


# ---------------------------------------------------------------- io (same pattern as core/reel_factory.py)
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def _empty() -> dict:
    # v225: bank_list (fixed 3-6, approval state), cluster_tags (desire + pos, proposed / confirmed), pos_sets, model_flag.
    # cluster_desires = the v224 free-text tags, kept for history only (v225 tags live in cluster_tags).
    return {"schema": "market-desire.v225", "reads": {}, "cluster_desires": {}, "history": [], "owner_words": OWNER_V224,
            "bank_list": {"approved": None, "proposal": None, "versions": 0},
            "cluster_tags": {},
            "pos_sets": {"POS-01": {"id": "POS-01", "state": "active", "label": "POS-01 (the current Position)",
                                    "note": "every tested cluster without a confirmed POS-02 tag"},
                         "POS-02": {"id": "POS-02", "state": "none"}},
            "model_flag": None, "owner_words_v225": OWNER_V225}


def readable() -> bool:
    """poscards-1122: load() turns a permission error into an empty store; callers that decide work from it (market_bot.due)
    ask this first and fail closed. Missing = readable (an empty store is the truth then)."""
    return not STORE.exists() or os.access(STORE, os.R_OK)


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = _empty()
    for k, v in _empty().items():
        d.setdefault(k, copy.deepcopy(v))
    return d


def _keep_access(target: Path, temp: str) -> None:
    ref = target if target.exists() else STATE / "usr_library.json"
    try:
        st = os.stat(ref)
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        if os.geteuid() == 0:
            os.chown(temp, st.st_uid, st.st_gid)
    except OSError:
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(ref, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _dump(d: dict) -> None:
    # temp ".market_desire-XXXX.tmp": the write worker's market_desire grant accepts it (v203 rule)
    d["updated_at"] = _now()
    d["history"] = d.get("history", [])[-800:]
    fd, name = tempfile.mkstemp(prefix=".market_desire-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(d, h, ensure_ascii=False, indent=1)
            h.flush()
            os.fsync(h.fileno())
        _keep_access(STORE, name)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _flock():
    with LOCK.open("a+b") as h:
        fcntl.flock(h.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(h.fileno(), fcntl.LOCK_UN)


def _handle(v) -> str:
    try:
        from core import research_workspace as RW
        return RW.normalize_handle(v)
    except ImportError:
        import research_workspace as RW
        return RW.normalize_handle(v)


def group_key(label) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(label or "").lower()).strip("_")[:60]


def _line(v, n) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


# ---------------------------------------------------------------- inputs
DS_TTL = 60          # mapload-1121: seconds the market dataset is reused
_DS_MEMO: dict = {}
_DS_LOCK = __import__("threading").Lock()
_clock = __import__("time").monotonic


def _dataset() -> dict:
    """mapload-1121 (measured Nov 21): the Tests board rebuild asked for this once per ranked cluster, each time globbing every
    media folder, and the Battle map / Stage A page waited minutes behind it. Read at most once a minute; readers never change it."""
    with _DS_LOCK:
        hit = _DS_MEMO.get("d")
        if hit and _clock() - hit[0] < DS_TTL:
            return hit[1]
    import cluster_intelligence as CI
    import vertical_id as _VID
    d = dict(CI.dataset())
    cl_list = list(d.get("clusters") or [])
    have = {c.get("id") for c in cl_list if isinstance(c, dict)}
    for vid, v in _VID.approved_verticals().items():
        if vid not in have:
            cl_list.append({"id": vid, "label": v.get("name") or vid, "dna": {"format": v.get("format"), "desire": v.get("desire"), "bit": v.get("bit")}})
    d["clusters"] = cl_list
    with _DS_LOCK:
        _DS_MEMO["d"] = (_clock(), d)
    return d


def _staged() -> dict:
    try:
        from core import research_workspace as RW
    except ImportError:
        import research_workspace as RW
    out = {}
    for c in RW.snapshot().get("creators") or []:
        try:
            out[_handle(c.get("handle"))] = c
        except ValueError:
            continue
    return out


def _reels_by_creator(data: dict) -> dict:
    out = {}
    for r in data.get("reels") or []:
        try:
            h = _handle(r.get("creator"))
        except ValueError:
            continue
        if h != "unknown":
            out.setdefault(h, []).append(r)
    return out


def fingerprint(handle: str, reels: list, staged: dict | None) -> str:
    """Changes when the dossier refreshes: a new scrape (last_scraped_at) or a different set of analysed Reels / clusters."""
    rows = sorted((str(r.get("content_id")), str(r.get("normalized_cluster_id") or ""), str(r.get("selection_bucket") or ""))
                  for r in reels)
    raw = json.dumps({"h": handle, "scraped": (staged or {}).get("last_scraped_at"), "reels": rows}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _read_state(rec: dict | None, fp: str) -> str:
    if not rec:
        return "missing"
    return "current" if rec.get("fingerprint") == fp else "stale"


def competitors(include_retired: bool = False) -> dict:
    """Every competitor we hold material on: the staged research list + creators with analysed Reels. processable = 3+ Reels.
    legacy-1112: a competitor Vincent / Elle retired is left out unless include_retired (its old read stays as history)."""
    data, staged, d = _dataset(), _staged(), load()
    gone = set() if include_retired else retired_handles(d)
    by = _reels_by_creator(data)
    rows = []
    for h in sorted(set(staged) | set(by)):
        if h.lower() in gone:   # legacy-1112
            continue
        reels, st = by.get(h, []), staged.get(h)
        fp = fingerprint(h, reels, st)
        rec = d["reads"].get(h)
        state = _read_state(rec, fp)
        processable = len(reels) >= MIN_REELS
        rows.append({"handle": "@" + h, "staged": bool(st), "scrape_status": (st or {}).get("status"),
                     "last_scraped_at": (st or {}).get("last_scraped_at"), "analysed_reels": len(reels),
                     "processable": processable, "read": state,
                     "due": processable and state != "current",
                     "core_desire": (rec or {}).get("core_desire"), "desire_group": (rec or {}).get("desire_group"),
                     "confidence": (rec or {}).get("confidence"), "read_at": (rec or {}).get("saved_at")})
    rows.sort(key=lambda r: (not r["due"], not r["processable"], -r["analysed_reels"], r["handle"]))
    return {"rule": f"processable = {MIN_REELS}+ analysed Reels in the dossier; due = processable and no current read (none yet,"
                    " or the dossier refreshed since: stale)",
            "counts": {"total": len(rows), "processable": sum(r["processable"] for r in rows),
                       "read_current": sum(r["read"] == "current" for r in rows), "stale": sum(r["read"] == "stale" for r in rows),
                       "due": sum(r["due"] for r in rows)},
            "competitors": rows}


REEL_KEYS = ("content_id", "url", "selection_bucket", "post_date", "views", "likes", "comments", "caption", "hook", "what_happens",
             "central_action", "payoff", "persona_tags", "source_position", "position_fit_signal", "normalized_cluster_id",
             "candidate_strategy_cluster", "suspected_viral_mechanisms", "us_fit_score", "contact_sheet")
CARD_SKIP = re.compile(r"image|img|thumb|avatar|data:|html|embed|history|raw", re.I)


def _compact(v, depth=0):
    if isinstance(v, str):
        return None if v.startswith("data:") else v[:600]
    if isinstance(v, dict):
        if depth > 2:
            return None
        return {k: _compact(x, depth + 1) for k, x in list(v.items())[:40] if not CARD_SKIP.search(str(k))}
    if isinstance(v, list):
        return [_compact(x, depth + 1) for x in v[:12]]
    return v


def _dossier(h: str, reels: list) -> dict:
    """The marketing_competitor_dossier material (research_workspace.creator_dossier) without its 30 s niche-board build:
    the card fields from state/competitors.json, the research row, the profile grid, recent (10) + outlier (5) Reels."""
    out = {"card": {}, "research_row": None, "profile_grid": [], "recent": [], "outliers": []}
    try:
        import state as S
        rec = (S.get_competitors().get("accounts") or {}).get("@" + h) or {}
        lab = rec.get("niche") or {}
        dn = lab.get("dominant_niche") or {}
        out["card"] = {"handle": "@" + h, "followers": rec.get("followers"), "dominant": lab.get("label"), "persona": lab.get("persona"),
                       "persona_detail": lab.get("persona_detail"), "face_body": dn.get("face_body"),
                       "content_format": dn.get("content_format"), "us_fit": lab.get("us_fit_avg"),
                       "why": lab.get("why") or lab.get("converts_who"), "baseline_views": rec.get("baseline"),
                       "last_scanned": rec.get("last_scanned")}
    except Exception:
        pass
    try:
        from core.research import store
        rows = store.get_research_rows(approved_only=False, creator_ids=[h], broad_personas=[], positions=[], reviewed_from=None,
                                       reviewed_to=None, include_evidence=True, include_history=False, limit=10).get("rows", [])
        out["research_row"] = rows[0] if rows else None
    except Exception:
        pass
    out["profile_grid"] = [f"/profile/{h}/{p.name}" for p in sorted((ROOT / "competitors" / h / "profile").glob("shot_*")) if p.is_file()]
    recent = [x for x in reels if "recent" in str(x.get("selection_bucket") or "").lower()][:10] or reels[:10]
    outl = [x for x in reels if any(w in str(x.get("selection_bucket") or "").lower() for w in ("outlier", "older", "strong"))]
    out["recent"], out["outliers"] = recent, ([x for x in outl if x not in recent] or [x for x in reels if x not in recent])[:5]
    return out


def prep(handle) -> dict:
    """The Analyst's inputs for one competitor (server prep only, no model): her dossier material + analysed Reels."""
    h = _handle(handle)
    data, staged = _dataset(), _staged()
    reels = _reels_by_creator(data).get(h, [])
    st = staged.get(h)
    fp = fingerprint(h, reels, st)
    dossier = _dossier(h, reels)
    picked = list(dossier["recent"]) + list(dossier["outliers"])
    seen = {str(r.get("content_id")) for r in picked}
    picked += [r for r in reels if str(r.get("content_id")) not in seen]      # the rest of her analysed Reels
    rows = [{k: r.get(k) for k in REEL_KEYS if r.get(k) not in (None, "", [], {})} for r in picked[:20]]
    d = load()
    groups = bank()["groups"]
    clusters = {c.get("id"): c.get("label") for c in data.get("clusters") or [] if c.get("evidence_level") != "ARCHIVED"}
    return {"handle": "@" + h, "fingerprint": fp, "processable": len(reels) >= MIN_REELS, "analysed_reels": len(reels),
            "read": _read_state(d["reads"].get(h), fp), "current_read": d["reads"].get(h),
            "card": _compact(dossier["card"]), "research_row": _compact(dossier["research_row"] or {}),
            "profile_grid": dossier["profile_grid"], "creator": _compact(st or {}),
            "reels": rows, "clusters": clusters,
            "desire_groups": [{"desire_group": g["label"], "creators": g["count"]} for g in groups],
            "how": ("Grok Analyst: look at the profile grid + bio (marketing_competitor_dossier) and her Reels (contact sheets /"
                    " marketing_reel_media_link), then marketing_competitor_read_save: core_desire = ONE line, the fantasy / desire"
                    " she sells to the viewer (not a format, not a trait); desire_group = an existing group above when it is the same"
                    " desire, else a new short name; pos = what she is remembered for (remembered_for + bio / grid / persona);"
                    f" evidence_reel_ids = {MIN_EVIDENCE}+ of the Reels above; confidence low / medium / high. Pass this fingerprint."
                    " Reel traits (gaze, talking head) are cluster traits, not her desire. Low US% is a USR package, never ICP.")}


def check_read_persona(text) -> str:
    """poscards-1122 Task 8: pos.persona of a competitor read is empty or a codebook persona (key or label, any case) ->
    that value's label. Anything else is refused with the allowed values (state/playbooks/codebook.md)."""
    try:
        import positioning_values as PV
    except ImportError:
        from core import positioning_values as PV  # type: ignore
    try:
        return PV.check_read_persona(text)
    except PV.PC.Refused as e:   # the codebook module PV itself loaded (one class, whatever the import path)
        raise Refused(f"pos.persona: {e}") from None


# ---------------------------------------------------------------- 1. save the Analyst's read
def read_save(handle, read: dict, *, fingerprint_seen: str, by: str, request_id: str, reason: str = "") -> dict:
    if not isinstance(read, dict):
        raise Refused("read must be an object")
    h = _handle(handle)
    data, staged = _dataset(), _staged()
    reels = _reels_by_creator(data).get(h, [])
    if len(reels) < MIN_REELS:
        raise Refused(f"@{h} has {len(reels)} analysed Reels; a read needs {MIN_REELS}+ (scrape + analyse her first)")
    fp = fingerprint(h, reels, staged.get(h))
    if str(fingerprint_seen or "") != fp:
        raise Refused("the dossier changed since your prep (fingerprint differs): call marketing_competitor_read_prep again")
    core = _line(read.get("core_desire"), 220)
    if len(core) < 8:
        raise Refused("core_desire: one line (8+ characters), the fantasy / desire she sells")
    group = _line(read.get("desire_group"), 60)
    if len(group_key(group)) < 3:
        raise Refused("desire_group: a short group name (reuse an existing bank group when it is the same desire)")
    pos = read.get("pos") or {}
    if not isinstance(pos, dict) or len(_line(pos.get("remembered_for"), 300)) < 8:
        raise Refused("pos.remembered_for: what she is remembered for (8+ characters)")
    pos = dict(pos, persona=check_read_persona(pos.get("persona")))   # poscards-1122 T8: a codebook persona or nothing
    ids = {str(r.get("content_id")) for r in reels}
    ev = []
    for x in read.get("evidence_reel_ids") or []:
        x = str(x).strip()
        x = x if x.startswith("ig:") else "ig:" + x
        if x not in ids:
            raise Refused(f"{x}: not one of her analysed Reels (see marketing_competitor_read_prep)")
        if x not in ev:
            ev.append(x)
    if len(ev) < MIN_EVIDENCE:
        raise Refused(f"evidence_reel_ids: {MIN_EVIDENCE}+ of her Reels")
    conf = str(read.get("confidence") or "").lower()
    if conf not in CONFIDENCE:
        raise Refused("confidence: low / medium / high")
    cl = Counter(str(r.get("normalized_cluster_id")) for r in reels if str(r.get("content_id")) in ev and r.get("normalized_cluster_id"))
    with _flock():
        d = load()
        cur = d["reads"].get(h)
        rec = {"handle": "@" + h, "core_desire": core, "desire_group": group, "group_key": group_key(group),
               "pos": {k: _line(pos.get(k), 300) for k in ("remembered_for", "bio", "grid", "persona")},
               "evidence_reel_ids": ev[:12], "evidence_clusters": dict(cl), "confidence": conf,
               "fingerprint": fp, "version": int((cur or {}).get("version") or 0) + 1,
               "by": by, "request_id": request_id, "saved_at": _now()}
        d["reads"][h] = rec
        d["history"].append({"at": _now(), "event": "read_replaced" if cur else "read_saved", "handle": "@" + h, "by": by,
                             "request_id": request_id, "group": group, "previous": (cur or {}).get("core_desire"),
                             "reason": _line(reason, 300)})
        _dump(d)
    return {"saved": True, "read": rec}


# ---------------------------------------------------------------- 2. market desire bank (read-only)
def bank(d: dict | None = None, data: dict | None = None) -> dict:
    d = d if d is not None else load()
    try:
        data = data if data is not None else _dataset()
        by = _reels_by_creator(data)
        staged = _staged()
        fps = {h: fingerprint(h, by.get(h, []), staged.get(h)) for h in d["reads"]}
        labels = {c.get("id"): c.get("label") for c in data.get("clusters") or []}
    except Exception:
        fps, labels = {}, {}
    groups = {}
    al = (d.get("market") or {}).get("aliases") or {}   # market-bot-1111: a merged name follows its alias (one thing, one name)

    def _res(k):
        seen = set()
        while k in al and k not in seen:
            seen.add(k)
            k = al[k]
        return k
    for h, r in d["reads"].items():
        k = _res(r.get("group_key") or group_key(r.get("desire_group")))
        g = groups.setdefault(k, {"key": k, "labels": Counter(), "creators": [], "desires": [], "evidence": 0,
                                  "market_clusters": Counter(), "stale": 0})
        g["labels"][r.get("desire_group")] += 1
        g["creators"].append(r.get("handle"))
        g["desires"].append({"handle": r.get("handle"), "core_desire": r.get("core_desire"), "confidence": r.get("confidence"),
                             "remembered_for": (r.get("pos") or {}).get("remembered_for")})
        g["evidence"] += len(r.get("evidence_reel_ids") or [])
        g["market_clusters"].update(r.get("evidence_clusters") or {})
        if fps and fps.get(h) != r.get("fingerprint"):
            g["stale"] += 1
    for h, c in ((d.get("market") or {}).get("cards") or {}).items():   # market-bot-1111: the Market bot's cards count; pending never
        if c.get("group_pending") or not c.get("group_key") or ("@" + h) in sum((g["creators"] for g in groups.values()), []):
            continue
        k = _res(c["group_key"])
        g = groups.setdefault(k, {"key": k, "labels": Counter(), "creators": [], "desires": [], "evidence": 0,
                                  "market_clusters": Counter(), "stale": 0})
        g["labels"][c.get("desire_group")] += 1
        g["creators"].append("@" + h)
        g["desires"].append({"handle": "@" + h, "core_desire": c.get("core_desire"), "confidence": c.get("confidence"),
                             "remembered_for": c.get("remembered_for"), "source": "market card"})
        g["evidence"] += len(c.get("evidence") or [])
    tags = d.get("cluster_desires") or {}
    out = []
    for k, g in groups.items():
        tagged = sorted(c for c, t in tags.items() if t.get("group_key") == k)
        out.append({"key": k, "label": g["labels"].most_common(1)[0][0], "count": len(g["creators"]),
                    "creators": sorted(g["creators"]), "desires": g["desires"], "evidence_reels": g["evidence"],
                    "stale_reads": g["stale"],
                    "linked_clusters": [{"cluster_id": c, "label": labels.get(c)} for c in tagged],
                    "market_clusters": [{"cluster_id": c, "label": labels.get(c), "evidence_reels": n}
                                        for c, n in g["market_clusters"].most_common(6)]})
    out.sort(key=lambda g: (-g["count"], -g["evidence_reels"], g["key"]))
    return {"groups": out, "competitors_read": len(d["reads"]),
            "how": "Read-only view for the Strategist and Vincent. count = competitors whose core desire is in the group (bank"
                   " strength); linked_clusters = clusters tagged with this desire; market_clusters = where her evidence Reels sit."}


# ---------------------------------------------------------------- 3. cluster tags (v225: desire from the FIXED bank + POS fit)
def _catalog_cluster(cluster_id: str, data: dict | None = None) -> tuple[str, dict]:
    cid = str(cluster_id or "").strip().upper()
    data = data if data is not None else _dataset()
    c = next((x for x in data.get("clusters") or [] if str(x.get("id")).upper() == cid), None)
    if not c:
        raise Refused(f"{cid}: not a cluster in the catalog")
    if str(c.get("evidence_level") or "").upper().startswith("ARCHIVED"):
        raise Refused(f"{cid} is archived")
    return cid, c


def _bank_desires(d: dict, *, allow_proposal: bool = True) -> dict:
    """{key: desire} of the approved fixed bank (+ the pending proposal's desires, flagged, when allowed)."""
    bl = d.get("bank_list") or {}
    out = {}
    for which in ("approved", "proposal") if allow_proposal else ("approved",):
        lst = bl.get(which) or {}
        for x in lst.get("desires") or []:
            out.setdefault(x["key"], {**x, "list": which, "list_version": lst.get("version")})
    return out


def tags_propose(cluster_id: str, *, desire: str | None = None, pos: str | None = None, by: str, request_id: str,
                 note: str = "") -> dict:
    """v225 Analyst: propose a cluster's desire tag (a desire of the fixed bank: the approved list, or the pending proposal
    before Vincent decides) and / or its POS fit (POS-01 / POS-02). Only the Strategist's confirm makes a tag count."""
    if not desire and not pos:
        raise Refused("pass desire and / or pos")
    cid, _c = _catalog_cluster(cluster_id)
    with _flock():
        d = load()
        t = d["cluster_tags"].setdefault(cid, {"cluster_id": cid})
        out = {"cluster_id": cid}
        if desire:
            bank = _bank_desires(d)
            k = group_key(desire)
            if k not in bank:
                raise Refused(f"'{desire}' is not a desire of the fixed bank (approved list or pending proposal):"
                              f" {', '.join(sorted(bank)) or 'no bank list yet - marketing_desire_bank_propose first'}")
            prev = (t.get("desire") or {}).get("proposed")
            t["desire"] = {**(t.get("desire") or {}), "proposed": k, "proposed_label": bank[k]["label"], "proposed_by": by,
                           "proposed_at": _now(), "proposed_note": _line(note, 400)}
            d["history"].append({"at": _now(), "event": "desire_tag_proposed", "cluster_id": cid, "desire": k, "by": by,
                                 "request_id": request_id, "previous": prev})
            out["desire_proposed"] = k
        if pos:
            p = str(pos).strip().upper()
            if p not in POS_IDS:
                raise Refused("pos: POS-01 or POS-02")
            prev = (t.get("pos") or {}).get("proposed")
            t["pos"] = {**(t.get("pos") or {}), "proposed": p, "proposed_by": by, "proposed_at": _now()}
            d["history"].append({"at": _now(), "event": "pos_tag_proposed", "cluster_id": cid, "pos": p, "by": by,
                                 "request_id": request_id, "previous": prev})
            out["pos_proposed"] = p
        _dump(d)
    return {"saved": True, **out, "tags": d["cluster_tags"][cid],
            "next": "the Strategist confirms (marketing_cluster_tags_confirm); only confirmed tags count"}


def tags_confirm(cluster_id: str, *, desire: str | None = None, pos: str | None = None, by: str, request_id: str,
                 reason: str = "") -> dict:
    """v225 Strategist: confirm (or correct, with a reason) a cluster's desire tag (approved bank only) and / or POS fit.
    pos=POS-02 needs an approved POS-02 set (Vincent); a cluster of an approved POS-02 set is tagged by that decision."""
    if not desire and not pos:
        raise Refused("pass desire and / or pos (the value you confirm)")
    cid, _c = _catalog_cluster(cluster_id)
    with _flock():
        d = load()
        t = d["cluster_tags"].setdefault(cid, {"cluster_id": cid})
        out = {"cluster_id": cid}
        if desire:
            bank = _bank_desires(d, allow_proposal=False)
            k = group_key(desire)
            if not bank:
                raise Refused("the desire bank list is not approved by Vincent yet: tags are confirmed against the approved list")
            if k not in bank:
                raise Refused(f"'{desire}' is not in the approved bank: {', '.join(sorted(bank))}")
            cur = t.get("desire") or {}
            if cur.get("proposed") and cur["proposed"] != k and len(_line(reason, 300)) < 8:
                raise Refused(f"the Analyst proposed '{cur['proposed']}': a different desire needs a reason (8+ characters)")
            t["desire"] = {**cur, "confirmed": k, "confirmed_label": bank[k]["label"], "confirmed_by": by, "confirmed_at": _now(),
                           "confirm_reason": _line(reason, 300)}
            d["history"].append({"at": _now(), "event": "desire_tag_confirmed", "cluster_id": cid, "desire": k, "by": by,
                                 "request_id": request_id, "previous": cur.get("confirmed")})
            out["desire_confirmed"] = k
        if pos:
            p = str(pos).strip().upper()
            if p not in POS_IDS:
                raise Refused("pos: POS-01 or POS-02")
            p2 = d["pos_sets"].get("POS-02") or {}
            if p == "POS-02" and p2.get("state") != "approved":
                raise Refused("POS-02 is not approved by Vincent: draft it as a set (marketing_pos02_draft_save), he decides")
            cur = t.get("pos") or {}
            t["pos"] = {**cur, "confirmed": p, "confirmed_by": by, "confirmed_at": _now(), "confirm_reason": _line(reason, 300)}
            d["history"].append({"at": _now(), "event": "pos_tag_confirmed", "cluster_id": cid, "pos": p, "by": by,
                                 "request_id": request_id, "previous": cur.get("confirmed")})
            out["pos_confirmed"] = p
        _dump(d)
    return {"saved": True, **out, "tags": d["cluster_tags"][cid]}


def cluster_desire_save(cluster_id: str, desire_group: str, *, by: str, request_id: str, note: str = "") -> dict:
    """v224 tool name, v225 meaning (AMENDED): the Analyst PROPOSES the cluster's desire tag from the fixed bank list."""
    r = tags_propose(cluster_id, desire=desire_group, by=by, request_id=request_id, note=note)
    d = load()
    k = r.get("desire_proposed")
    s = desire_rows(d).get(k) or {}
    return {**r, "core_desire": s.get("label"), "bank_strength": s.get("competitors", 0), "creators": s.get("creators", [])}


def cluster_desires() -> dict:
    """{cluster_id: {core_desire, bank_strength, creators, desire_tag, pos_tag}} for the next-cluster pick and cluster cards.
    v225: core_desire = the confirmed desire tag (else the proposed one, state 'proposed'), bank_strength = competitors."""
    d = load()
    rows = desire_rows(d)
    out = {}
    for cid, t in (d.get("cluster_tags") or {}).items():
        de, po = t.get("desire") or {}, t.get("pos") or {}
        k = de.get("confirmed") or de.get("proposed")
        r = rows.get(k) or {}
        out[cid] = {"core_desire": r.get("label") or de.get("confirmed_label") or de.get("proposed_label"),
                    "bank_strength": r.get("competitors", 0), "creators": r.get("creators", []),
                    "desire_tag": {"key": k, "state": "confirmed" if de.get("confirmed") else ("proposed" if k else None),
                                   "status": r.get("status")} if k else None,
                    "pos_tag": {"id": po.get("confirmed") or po.get("proposed"),
                                "state": "confirmed" if po.get("confirmed") else "proposed"} if (po.get("confirmed") or po.get("proposed")) else None,
                    "tagged_by": de.get("confirmed_by") or de.get("proposed_by"), "at": de.get("confirmed_at") or de.get("proposed_at")}
    return out


def annotate(rows: list) -> list:
    """Add core_desire + bank_strength + desire_tag + pos_tag to ranked cluster rows (next_test.rank_clusters /
    cluster_choice). Never reorders. An untagged cluster shows POS-01 implicit (the active POS)."""
    try:
        cd = cluster_desires()
    except Exception:
        return rows
    for r in rows:
        x = cd.get(str(r.get("cluster_id") or "").upper())
        r["core_desire"] = x["core_desire"] if x else None
        r["bank_strength"] = x["bank_strength"] if x else 0
        r["desire_tag"] = x["desire_tag"] if x else None
        r["pos_tag"] = (x or {}).get("pos_tag") or {"id": "POS-01", "state": "implicit"}
    return rows


# ---------------------------------------------------------------- 5. fixed desire bank list (v225)
def bank_propose(desires: list, *, by: str, request_id: str, reason: str = "") -> dict:
    """v225 Analyst: propose the FIXED desire bank (3-6 core desires) from the competitor reads. Each desire names the v224
    bank groups (competitor desire_group keys) it is built from. Goes to Vincent as a decision card; the approved list
    stays in force until he approves a new one."""
    if not isinstance(desires, list) or not BANK["min"] <= len(desires) <= BANK["max"]:
        raise Refused(f"desires: {BANK['min']}-{BANK['max']} core desires (one ICP, a fixed bank)")
    with _flock():
        d = load()
        groups = {g["key"]: g for g in bank(d)["groups"]}
        if not groups:
            raise Refused("no competitor reads yet: save reads first (marketing_competitor_read_save), the bank is built from them")
        out, seen_groups, keys = [], set(), set()
        for x in desires:
            if not isinstance(x, dict):
                raise Refused("each desire: {label, description, source_groups}")
            label = _line(x.get("label"), 80)
            k = group_key(label)
            if len(k) < 3 or k in keys:
                raise Refused(f"desire label '{label}': short, unique name (3+ letters)")
            desc = _line(x.get("description"), 300)
            if len(desc) < 8:
                raise Refused(f"{label}: description = the fantasy / desire in one line (8+ characters)")
            src = []
            for gk in x.get("source_groups") or []:
                gk = group_key(gk)
                if gk not in groups:
                    raise Refused(f"{label}: source group '{gk}' is not a competitor desire group ({', '.join(sorted(groups))})")
                if gk in seen_groups:
                    raise Refused(f"{label}: group '{gk}' already belongs to another desire (one group -> one desire)")
                seen_groups.add(gk)
                src.append(gk)
            if not src:
                raise Refused(f"{label}: source_groups = 1+ competitor desire groups (marketing_desire_bank)")
            keys.add(k)
            out.append({"key": k, "label": label, "description": desc, "source_groups": src})
        bl = d["bank_list"]
        bl["versions"] = int(bl.get("versions") or 0) + 1
        prev = bl.get("proposal")
        bl["proposal"] = {"version": bl["versions"], "state": "proposed", "desires": out, "by": by, "request_id": request_id,
                          "reason": _line(reason, 400), "at": _now(),
                          "unassigned_groups": sorted(set(groups) - seen_groups)}
        d["history"].append({"at": _now(), "event": "bank_list_proposed", "version": bl["versions"], "by": by,
                             "request_id": request_id, "desires": [x["key"] for x in out],
                             "replaced_proposal": (prev or {}).get("version")})
        _dump(d)
    return {"saved": True, "proposal": bl["proposal"],
            "next": "decision card to Vincent; the COS records his answer (marketing_desire_bank_decide)"}


def bank_decide(decision: str, *, version: int, owner_words: str, by: str, request_id: str, note: str = "") -> dict:
    """v225 Vincent's decision on the proposed bank list (recorded by the COS / operator with his own words)."""
    if decision not in ("approve", "reject"):
        raise Refused("decision: approve or reject")
    if len(_line(owner_words, 1000)) < 2:
        raise Refused("owner_words: Vincent's own words, verbatim")
    with _flock():
        d = load()
        bl = d["bank_list"]
        p = bl.get("proposal")
        if not p:
            raise Refused("no proposed bank list to decide")
        if int(version) != int(p["version"]):
            raise Refused(f"the pending proposal is version {p['version']} (not {version})")
        rec = {"decision": decision, "owner_words": _line(owner_words, 1000), "by": by, "request_id": request_id,
               "note": _line(note, 400), "at": _now()}
        if decision == "approve":
            old = bl.get("approved")
            kept = {x["key"] for x in (old or {}).get("desires") or []} - {x["key"] for x in p["desires"]}
            bl["approved"] = {**p, "state": "approved", "decision": rec,
                              # a dropped desire stays visible (never deleted): marked retired with its last status
                              "retired": sorted(kept | set((old or {}).get("retired") or []))}
            bl["proposal"] = None
        else:
            bl["proposal"] = {**p, "state": "rejected", "decision": rec}
            bl.setdefault("rejected", []).append(bl["proposal"])
            bl["rejected"] = bl["rejected"][-10:]
            bl["proposal"] = None
        d["history"].append({"at": _now(), "event": "bank_list_" + decision + "d", "version": p["version"], "by": by,
                             "request_id": request_id, "owner_words": rec["owner_words"][:300]})
        _dump(d)
    return {"saved": True, "decision": decision, "version": p["version"], "bank_list": d["bank_list"]}


# ---------------------------------------------------------------- 6. POS-02 draft (a set of clusters) + Vincent's decision
def pos02_draft_save(clusters: list, *, hypothesis: str, by: str, request_id: str, bio: str = "", grid: str = "",
                     stories: str = "", submit: bool = False, reason: str = "") -> dict:
    """v225 Strategist: draft POS-02 as a SET of clusters (2-6) that together say who she is, plus bio / grid / Stories to
    match. submit=true sends it to Vincent (decision card); submit is refused while POS-01 is not failed (the active POS
    stays fixed while its clusters test)."""
    if not isinstance(clusters, list) or not 2 <= len(clusters) <= 6:
        raise Refused("clusters: 2-6 clusters (POS = a set of clusters)")
    hyp = _line(hypothesis, 500)
    if len(hyp) < 12:
        raise Refused("hypothesis: who she is in this set, one or two lines (12+ characters)")
    data = _dataset()
    ids = []
    for c in clusters:
        cid, _ = _catalog_cluster(c, data)
        if cid not in ids:
            ids.append(cid)
    if len(ids) < 2:
        raise Refused("clusters: 2+ distinct clusters")
    st = status_all() if submit else None
    if submit and (st["pos"]["POS-01"]["status"] != "failed"):
        raise Refused("POS-01 is not failed (" + st["pos"]["POS-01"]["plain"] + "): keep the active POS fixed while its"
                      " clusters test. Save the draft without submit; it goes to Vincent when POS-01 fails.")
    with _flock():
        d = load()
        cur = d["pos_sets"].get("POS-02") or {}
        if cur.get("state") == "approved":
            raise Refused("POS-02 is already approved and testing; a change is Vincent's call (new draft after his decision)")
        rec = {"id": "POS-02", "state": "submitted" if submit else "draft", "members": ids, "hypothesis": hyp,
               "bio": _line(bio, 300), "grid": _line(grid, 300), "stories": _line(stories, 300),
               "version": int(cur.get("version") or 0) + 1, "by": by, "request_id": request_id, "reason": _line(reason, 400),
               "at": _now(), "submitted_at": _now() if submit else None}
        d["pos_sets"]["POS-02"] = rec
        d["history"].append({"at": _now(), "event": "pos02_" + rec["state"], "version": rec["version"], "members": ids,
                             "by": by, "request_id": request_id})
        _dump(d)
    return {"saved": True, "pos02": rec,
            "next": "decision card to Vincent; the COS records his answer (marketing_pos02_decide)" if submit else
                    "draft only: submit it when POS-01 fails (POS-02 review)"}


def pos02_decide(decision: str, *, version: int, owner_words: str, by: str, request_id: str, note: str = "") -> dict:
    """v225 Vincent's decision on a submitted POS-02 set. approve = a hypothesis to test: each member cluster gets the
    POS-02 tag (confirmed by his decision) and runs normal Stage A. Nothing else changes (Position / Brand Core text untouched)."""
    if decision not in ("approve", "reject"):
        raise Refused("decision: approve or reject")
    if len(_line(owner_words, 1000)) < 2:
        raise Refused("owner_words: Vincent's own words, verbatim")
    with _flock():
        d = load()
        p = d["pos_sets"].get("POS-02") or {}
        if p.get("state") != "submitted":
            raise Refused(f"POS-02 is '{p.get('state') or 'none'}': only a submitted draft is decided")
        if int(version) != int(p.get("version") or 0):
            raise Refused(f"the submitted POS-02 is version {p.get('version')} (not {version})")
        rec = {"decision": decision, "owner_words": _line(owner_words, 1000), "by": by, "request_id": request_id,
               "note": _line(note, 400), "at": _now()}
        p = {**p, "state": "approved" if decision == "approve" else "rejected", "decision": rec}
        d["pos_sets"]["POS-02"] = p
        if decision == "approve":
            for cid in p["members"]:
                t = d["cluster_tags"].setdefault(cid, {"cluster_id": cid})
                t["pos"] = {**(t.get("pos") or {}), "confirmed": "POS-02", "confirmed_by": "Vincent (pos02_decide) via " + by,
                            "confirmed_at": _now(), "confirm_reason": "POS-02 set approved by Vincent"}
        d["history"].append({"at": _now(), "event": "pos02_" + p["state"], "version": p["version"], "by": by,
                             "request_id": request_id, "owner_words": rec["owner_words"][:300]})
        _dump(d)
    return {"saved": True, "pos02": p}


def model_flag_answer(answer: str, *, owner_words: str, by: str, request_id: str) -> dict:
    """v225 records Vincent's answer to the model-suspected flag (closes its card). It changes nothing else: no bot edits
    ICP / POS / Brand Core / the model; whatever he decides is a separate, owner-worded change."""
    if len(_line(owner_words, 1000)) < 2:
        raise Refused("owner_words: Vincent's own words, verbatim")
    mc = model_check()
    if not mc["suspected"]:
        raise Refused("the model is not suspected now: nothing to answer (" + mc["status"] + ")")
    with _flock():
        d = load()
        d["model_flag"] = {"answer": _line(answer, 500), "owner_words": _line(owner_words, 1000), "by": by,
                           "request_id": request_id, "at": _now(), "flag_key": mc["flag_key"]}
        d["history"].append({"at": _now(), "event": "model_flag_answered", "by": by, "request_id": request_id,
                             "owner_words": d["model_flag"]["owner_words"][:300]})
        _dump(d)
    return {"saved": True, "model_flag": d["model_flag"]}


# ---------------------------------------------------------------- 7. per-cluster evidence + desire / POS status
def _cluster_of(t: dict):
    import vertical_id as _VID
    sc = t.get("strategy_cluster")
    v = (sc.get("id") or sc.get("label")) if isinstance(sc, dict) else sc
    return _VID.norm_id(v)


def _f(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _tests_verdicts(tests=None, verdicts=None):
    if tests is None or verdicts is None:
        import funnels as F
        import state as S
        tests = [t for t in S.get_campaigns() if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")]
        verdicts = {}
        for t in tests:
            if t.get("archived") or not t.get("ofm_stage"):
                continue
            try:
                verdicts[t["id"]] = F.evaluate_campaign(t)
            except Exception:
                pass
    return tests, verdicts


def _decision(t: dict):
    return ((t.get("qualification_read") or {}).get("decision") or {}).get("value")


_EV_CACHE = {"at": 0.0, "ev": None}


_PP_CACHE = {"at": 0.0, "pp": {}}


def _prod_pull() -> dict:
    """prodpull-1113 (R-PULL-IN-PRODUCTION): the pull read = profile visits / reach over the FIRST window of 9 mature Production
    Reels, which core/production_health.py computes (windows[0].kpis.pvr). Production verdicts never carry pvr_gate, so without
    this the pull gauge could never fill. {production test id: (pvr, window end)}. Cached 15 min; any failure = {} (pull unknown)."""
    import time
    if time.time() - _PP_CACHE["at"] < 900:
        return _PP_CACHE["pp"]
    pp = {}
    try:
        import production_health as PH
        for g in PH.build().get("groups") or []:
            w = (g.get("windows") or [None])[0] or {}
            v = _f(((w.get("kpis") or {}).get("pvr") or {}).get("value"))
            if v is None:
                continue
            for tid in g.get("production_test_ids") or []:
                pp[tid] = (v, str(w.get("to") or ""))
    except Exception:  # noqa: BLE001  fail safe: no pull number, never a wrong one
        pp = {}
    _PP_CACHE.update(at=time.time(), pp=pp)
    return pp


def cluster_evidence(tests: list | None = None, verdicts: dict | None = None, prod_pull: dict | None = None) -> dict:
    """Per cluster (brand level, all accounts): scored reads, max reach, attention / USR / latest PVR, Stage A pass,
    fair low-attention parks, first test date. Read only. Called without arguments: cached 60 s."""
    import time
    if tests is None and verdicts is None:
        if _EV_CACHE["ev"] is not None and time.time() - _EV_CACHE["at"] < 60:
            return _EV_CACHE["ev"]
        ev = cluster_evidence(*_tests_verdicts(), prod_pull=_prod_pull())
        _EV_CACHE.update(at=time.time(), ev=ev)
        return ev
    tests, verdicts = _tests_verdicts(tests, verdicts)
    qualified = {t.get("profile_id") for t in tests if t.get("ofm_stage") == "account_qualification" and _decision(t) == "QUALIFY"}
    per = {}
    for t in tests:
        cl = _cluster_of(t)
        if not cl or t.get("evidence_domain") not in (None, "reel") or t.get("ofm_stage") in (None, "account_qualification"):
            continue
        c = per.setdefault(cl, {"cluster": cl, "tests": [], "scored_tests": [], "reach": 0.0, "attention_pass": False,
                                "usr": None, "pvr": None, "pvr_reach": None, "pvr_test": None, "pvr_at": "", "pvr_prod": None, "pvr_prod_at": "",   # pvrprod-1113
                                "stage_a_pass": [], "fair_low_attention": [], "first": None})
        c["tests"].append(t.get("id"))
        start = _ts(t.get("start") or t.get("created") or "")
        if start and (c["first"] is None or start < c["first"]):
            c["first"] = start
        if t.get("archived"):
            continue
        v = (verdicts or {}).get(t.get("id")) or {}
        stage, dec = t.get("ofm_stage"), _decision(t)
        if stage in STAGE_A and (str(v.get("evidence_result") or "").upper() in PASS_RESULTS or dec in PASS_DECISIONS) \
                and not t.get("failed"):
            c["stage_a_pass"].append(t.get("id"))
        _pp = (prod_pull or {}).get(t.get("id"))   # prodpull-1113: the first 9 Production Reels' pull read
        if _pp and stage == "production" and _pp[1] >= c["pvr_prod_at"]:
            c.update(pvr_prod=_pp[0], pvr_prod_at=_pp[1])
        if v.get("gate_status") in NOT_SCORED:
            continue
        m = v.get("measurements") or {}
        reach = max([x for x in (_f(m.get("combined_reach")), _f(m.get("usr_denominator")), _f(m.get("pvr_denominator")))
                     if x is not None] or [0.0])
        att = m.get("attention_pass")
        if att is None:
            att = ((m.get("attention") or {}).get("status") == "PASS") if isinstance(m.get("attention"), dict) else False
        usr, pvr = _f(m.get("usr")), _f(m.get("pvr"))
        c["scored_tests"].append(t.get("id"))
        c["reach"] = max(c["reach"], reach)
        c["attention_pass"] = c["attention_pass"] or bool(att)
        if usr is not None:
            c["usr"] = usr if c["usr"] is None else max(c["usr"], usr)
        when = str(t.get("final_read_at") or t.get("created") or "")
        if pvr is not None and when >= c["pvr_at"]:
            c.update(pvr=pvr, pvr_reach=_f(m.get("pvr_denominator")) or reach, pvr_test=t.get("id"), pvr_at=when)
        # pvrprod-1113 (R-PULL-IN-PRODUCTION): the pull test reads profile visits from Production only, never a Stage A read
        if pvr is not None and stage in ("production", "stage_b") and m.get("pvr_gate") and when >= c["pvr_prod_at"]:
            c.update(pvr_prod=pvr, pvr_prod_at=when)
        # fair test parked on LOW ATTENTION (a USR-only miss never counts against a desire)
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        parked = (t.get("failed") or t.get("parked") or t.get("next_test_status") == "parked" or dec in ("FAIL", "PARK", "REPLACE")
                  or v.get("next_action") == "CHANGE_CLUSTER_OR_EC")
        if (stage == "stage_a" and parked and not att and t.get("profile_id") in qualified
                and len(rows) >= DESIRE["fair_reels"] and reach >= DESIRE["fair_reach"]):
            c["fair_low_attention"].append(t.get("id"))
    for c in per.values():
        c["passed_stage_a"] = bool(c["stage_a_pass"])
        c["parked_low_attention"] = bool(c["fair_low_attention"]) and not c["passed_stage_a"]
        c["tested"] = bool(c["scored_tests"])
        c["counted"] = c["reach"] >= MODEL["reach"]
    return per


def _pos_of(cid: str, d: dict) -> tuple[str, str]:
    t = (d.get("cluster_tags") or {}).get(cid) or {}
    p = t.get("pos") or {}
    if p.get("confirmed"):
        return p["confirmed"], "confirmed"
    return "POS-01", ("implicit, proposed " + p["proposed"]) if p.get("proposed") else "implicit"


def desire_rows(d: dict | None = None, ev: dict | None = None) -> dict:
    """{desire key: row} for the bank list in force (approved, else the pending proposal) + retired desires: competitor
    count / reach from the source groups, confirmed + proposed clusters, roll-up (attention, USR, PVR), status."""
    d = d if d is not None else load()
    bl = d.get("bank_list") or {}
    lst = bl.get("approved") or bl.get("proposal") or {}
    if not lst:
        return {}
    try:
        data = _dataset()
        views = {str(r.get("content_id")): _f(r.get("views")) or 0.0 for r in data.get("reels") or []}
        groups = {g["key"]: g for g in bank(d, data)["groups"]}
    except Exception:
        views, groups = {}, {}
    if ev is None:
        try:
            ev = cluster_evidence()
        except Exception:
            ev = {}
    tags = d.get("cluster_tags") or {}
    out = {}
    for x in lst.get("desires") or []:
        k = x["key"]
        creators, reach = set(), 0.0
        for gk in x.get("source_groups") or []:
            for h in (groups.get(gk) or {}).get("creators") or []:
                creators.add(h)
                for rid in ((d["reads"].get(_handle(h)) or {}).get("evidence_reel_ids") or []):
                    reach += views.get(rid, 0.0)
        conf = sorted(c for c, t in tags.items() if (t.get("desire") or {}).get("confirmed") == k)
        prop = sorted(c for c, t in tags.items() if (t.get("desire") or {}).get("proposed") == k
                      and (t.get("desire") or {}).get("confirmed") != k)
        cl = [ev[c] for c in conf if c in ev]
        passed = [c["cluster"] for c in cl if c["passed_stage_a"]]
        weak = [c["cluster"] for c in cl if c["parked_low_attention"]]
        tested = [c["cluster"] for c in cl if c["tested"]]
        if len(passed) >= DESIRE["validated_clusters"]:
            status = "validated"
        elif len(weak) >= DESIRE["weak_clusters"]:
            status = "weak"
        elif tested:
            status = "testing"
        else:
            status = "untested"
        usrs = [c["usr"] for c in cl if c["usr"] is not None]
        pvrs = [c["pvr"] for c in cl if c["pvr"] is not None and c["passed_stage_a"]]
        out[k] = {"key": k, "label": x["label"], "description": x.get("description"), "source_groups": x.get("source_groups"),
                  "list": "approved" if bl.get("approved") else "proposal", "competitors": len(creators),
                  "creators": sorted(creators), "competitor_reach": int(reach),
                  "clusters_confirmed": conf, "clusters_proposed": prop, "clusters_tested": tested,
                  "passed_stage_a": passed, "parked_low_attention": weak, "status": status,
                  "progress": f"validated {len(passed)}/{DESIRE['validated_clusters']} · weak {len(weak)}/{DESIRE['weak_clusters']}",
                  "rollup": {"reach": int(sum(c["reach"] for c in cl)),
                             "attention_pass": f"{sum(c['attention_pass'] for c in cl if c['tested'])}/{len(tested)}",
                             "usr_max": max(usrs) if usrs else None,
                             "pvr_passing": [{"cluster": c["cluster"], "pvr": c["pvr"], "reach": c["pvr_reach"], "pvr_prod": c.get("pvr_prod")}
                                             for c in cl if c["passed_stage_a"] and c["pvr"] is not None],
                             "pvr_max": max(pvrs) if pvrs else None}}
    for k in (bl.get("approved") or {}).get("retired") or []:
        out.setdefault(k, {"key": k, "label": k.replace("_", " "), "status": "retired", "list": "retired",
                           "competitors": 0, "clusters_confirmed": [], "clusters_proposed": []})
    return out


def pos_rows(d: dict | None = None, ev: dict | None = None) -> dict:
    """POS-01 / POS-02: members, passing clusters + their PVR, status (validated / failed / testing / draft ...)."""
    d = d if d is not None else load()
    if ev is None:
        try:
            ev = cluster_evidence()
        except Exception:
            ev = {}
    sets = d.get("pos_sets") or {}
    p2 = sets.get("POS-02") or {"state": "none"}
    members = {"POS-01": [], "POS-02": []}
    how = {}
    for cid in sorted(set(ev) | set(d.get("cluster_tags") or {})):
        p, src = _pos_of(cid, d)
        if cid not in ev and src.startswith("implicit"):
            continue                                    # untested and untagged: not in a set yet
        members[p].append(cid)
        how[cid] = src
    out = {}
    for pid in POS_IDS:
        s = sets.get(pid) or {}
        cl = [ev[c] for c in members[pid] if c in ev]
        import pos_confirm as _PC   # L23 (Vincent 2026-11-06 "handle l17l23"): a pass counts only once Production holds it
        passing = [c for c in cl if c["passed_stage_a"] and _PC.status(c["cluster"]) == "confirmed"]
        awaiting = [c["cluster"] for c in cl if c["passed_stage_a"] and _PC.status(c["cluster"]) != "confirmed"]
        read, hi, lo, watch = pos_split(passing)   # judge-1203 part 3: the visits band, 3,000+ reach per read
        if pid == "POS-02" and p2.get("state") != "approved":
            status = p2.get("state") or "none"          # none / draft / submitted / rejected: not testing yet
        elif len(hi) >= POS["clusters"]:
            status = "validated"
        elif len(lo) >= POS["clusters"]:
            status = "failed"
        else:
            status = "testing"
        plain = {"validated": f"validated: {len(hi)} passing clusters at PVR {_FL.VISIT_BAND['fine']:g}%+ (target {POS['pvr']}%)",
                 "failed": f"failed: {len(lo)} passing clusters under PVR {_FL.VISIT_BAND['watch']:g}% at {POS['reach']:,}+ reach -> persona visits test",
                 "testing": f"testing: PVR read on {len(read)} passing cluster(s) ({len(hi)} at {_FL.VISIT_BAND['fine']:g}%+, {len(lo)} under "
                            f"{_FL.VISIT_BAND['watch']:g}%, {len(watch)} watch);"
                            f" needs {POS['clusters']} either way",
                 "none": "no POS-02 drafted", "draft": "POS-02 draft (Strategist), not sent to Vincent",
                 "submitted": "POS-02 sent to Vincent: waiting for his decision", "rejected": "POS-02 rejected by Vincent"}.get(status, status)
        out[pid] = {"id": pid, "state": "active" if pid == "POS-01" else p2.get("state", "none"), "status": status, "plain": plain,
                    "members": members[pid] if pid == "POS-01" or p2.get("state") == "approved" else (p2.get("members") or []),
                    "membership": {c: how.get(c) for c in members[pid]},
                    "passing": [{"cluster": c["cluster"], "pvr": c["pvr"], "reach": c["pvr_reach"], "test": c["pvr_test"]}
                                for c in passing],
                    "pvr_high": [c["cluster"] for c in hi], "pvr_low": [c["cluster"] for c in lo],
                    "tested": [c["cluster"] for c in cl if c["tested"]],
                    "awaiting_production_confirmation": awaiting,
                    "attention_pass": [c["cluster"] for c in cl if c["attention_pass"]],
                    **{k: s.get(k) for k in ("label", "hypothesis", "bio", "grid", "stories", "version", "by", "at", "decision")
                       if s.get(k) is not None}}
    return out


# ---------------------------------------------------------------- 8. model check (v225 rule; replaces v224's)
def model_check(tests: list | None = None, verdicts: dict | None = None, now: float | None = None) -> dict:
    """v225 (Vincent 22:05-22:32 ICT): model SUSPECTED = POS-01 failed AND POS-02 failed AND 30+ days AND 3+ distinct
    clusters tested, each 3,000+ reach. Early warning: low attention across all clusters and both POS sets. Flag to Vincent
    only (decision card); nothing acts on it; no bot edits ICP / POS / Brand Core / the model."""
    tests, verdicts = _tests_verdicts(tests, verdicts)
    now = now or datetime.now(timezone.utc).timestamp()
    ev = cluster_evidence(tests, verdicts)
    d = load()
    pos = pos_rows(d, ev)
    firsts = [c["first"] for c in ev.values() if c["first"]]
    days = round((now - min(firsts)) / 86400, 1) if firsts else 0.0
    counted = sorted(c["cluster"] for c in ev.values() if c["tested"] and c["counted"])
    cond = [
        {"key": "pos01_failed", "label": "POS-01 failed", "met": pos["POS-01"]["status"] == "failed", "detail": pos["POS-01"]["plain"]},
        {"key": "pos02_failed", "label": "POS-02 failed", "met": pos["POS-02"]["status"] == "failed", "detail": pos["POS-02"]["plain"]},
        {"key": "days", "label": f"{MODEL['days']}+ days", "met": days >= MODEL["days"], "detail": f"{days:.0f} days since the first cluster test"},
        {"key": "clusters", "label": f"{MODEL['clusters']}+ distinct clusters tested, each {MODEL['reach']:,}+ reach",
         "met": len(counted) >= MODEL["clusters"], "detail": f"{len(counted)} ({', '.join(counted) or 'none'})"},
    ]
    suspected = all(c["met"] for c in cond)
    by_pos = {p: [c for c in pos[p]["tested"] if c in counted] for p in POS_IDS}
    early = bool(by_pos["POS-01"] and by_pos["POS-02"] and not any(ev[c]["attention_pass"] for c in counted))
    met = sum(c["met"] for c in cond)
    if suspected:
        status = (f"MODEL SUSPECTED: POS-01 and POS-02 both failed, {days:.0f} days, {len(counted)} clusters with"
                  f" {MODEL['reach']:,}+ reach. Vincent decides; the Strategist drafts; nothing changes by itself.")
    elif early:
        status = "EARLY WARNING: low attention across every tested cluster in both POS sets (not a model flag yet)."
    else:
        status = f"Model not suspected: {met}/4 conditions met (" + "; ".join(c["label"] + (" ✓" if c["met"] else " ✗") for c in cond) + ")."
    rows = [{**{k: ev[c][k] for k in ("cluster", "reach", "attention_pass", "usr", "pvr", "counted", "passed_stage_a")},
             "pos": _pos_of(c, d)[0]} for c in sorted(ev)]
    for r in rows:   # v224 keys kept for next_test's MODEL_SUSPECTED step
        r["low"] = not r["attention_pass"]
    return {"suspected": suspected, "early_warning": early, "conditions": cond, "conditions_met": met,
            "minimum_data_met": cond[2]["met"] and cond[3]["met"], "days": days, "clusters_counted": len(counted),
            "clusters": rows, "status": status,
            "flag_key": hashlib.sha256(json.dumps([pos["POS-01"]["pvr_low"], pos["POS-02"]["pvr_low"], counted]).encode()).hexdigest()[:12],
            "answer": d.get("model_flag"),
            "icp02_probe": "unchanged: alternative-desire Reels beat ICP-01 by 1.5x reach at >= PVR, 3+ tagged Reels each side"
                           " -> Vincent (marketing_operating_state parent_review)",
            "rule": ("v225: POS-01 failed AND POS-02 failed AND 30+ days AND 3+ distinct clusters tested, each 3,000+ reach ->"
                     " flag 'model suspected' to Vincent only (decision card). Early warning: low attention across all"
                     " clusters and both POS sets. No automatic action; no bot edits ICP / POS / Brand Core / the model."),
            "owner_words": OWNER_V225}


def status_all(tests: list | None = None, verdicts: dict | None = None) -> dict:
    tests, verdicts = _tests_verdicts(tests, verdicts)
    ev = cluster_evidence(tests, verdicts)
    d = load()
    return {"desires": desire_rows(d, ev), "pos": pos_rows(d, ev), "model": model_check(tests, verdicts), "evidence": ev}


def _test_names() -> dict:
    try:
        import reel_factory as RF
        return RF.names()
    except Exception:
        return {}


def overview() -> dict:
    """v225 the Desire / POS / Model view (dashboard /api/desire-pos, connector marketing_desire_pos). Read only."""
    d = load()
    tests, verdicts = _tests_verdicts()
    st = status_all(tests, verdicts)
    names = _test_names()
    bl = d.get("bank_list") or {}
    try:
        data = _dataset()
        labels = {c.get("id"): c.get("label") for c in data.get("clusters") or []}
    except Exception:
        labels = {}
    nm = lambda tid: {"test_id": tid, "name": (names.get(tid) or {}).get("name") or tid, "status": (names.get(tid) or {}).get("status")}
    clusters = []
    tags = d.get("cluster_tags") or {}
    for cid in sorted(set(st["evidence"]) | set(tags), key=lambda c: (len(c), c)):
        e = st["evidence"].get(cid) or {}
        t = tags.get(cid) or {}
        p, src = _pos_of(cid, d)
        clusters.append({"cluster_id": cid, "label": labels.get(cid), "desire": t.get("desire"), "pos": p, "pos_source": src,
                         "passed_stage_a": e.get("passed_stage_a", False), "parked_low_attention": e.get("parked_low_attention", False),
                         "reach": e.get("reach"), "attention_pass": e.get("attention_pass"), "usr": e.get("usr"), "pvr": e.get("pvr"),
                         "tests": [nm(x) for x in e.get("tests") or []]})
    try:
        import next_test as N
        pick = N.rank_clusters(None, tests)
    except Exception:
        pick = []
    items = brief_items(st, d)
    return {"bank": {"state": "approved" if bl.get("approved") else ("proposed" if bl.get("proposal") else "none"),
                     "approved": bl.get("approved"), "proposal": bl.get("proposal"), "rule": f"one ICP (ICP-01) -> a fixed bank of"
                     f" {BANK['min']}-{BANK['max']} core desires; Analyst proposes from competitor reads, Vincent approves"},
            "desires": list(st["desires"].values()), "pos": st["pos"], "model": st["model"], "clusters": clusters,
            "next_cluster_pick": pick, "competitors": competitors()["counts"], "brief_items": items,
            "progress": progress(),
            "cards": _cards_state().get("cards", {}),
            "rules": {"desire": f"validated = {DESIRE['validated_clusters']} distinct confirmed clusters pass Stage A; weak = "
                                f"{DESIRE['weak_clusters']} parked on low attention after a fair test (qualified, the full "
                                f"{DESIRE['fair_reels']} Reels, {DESIRE['fair_reach']:,}+ reach); low USR never counts; weak stays in the bank",
                      "pos": f"judged on PVR from Stage A PASS clusters only: validated = {POS['clusters']}+ at PVR {POS['pvr']}%+;"
                             f" failed = {POS['clusters']} under {POS['pvr']}% at {POS['reach']:,}+ reach, equal age -> POS-02 review",
                      "model": st["model"]["rule"]},
            "owner_words": OWNER_V225}


def brief_items(st: dict | None = None, d: dict | None = None) -> list:
    """Chief of Staff brief items (decisions for Vincent): desire validated / weak, POS-01 failed (POS-02 trigger), POS-02
    validated / failed, bank list or POS-02 waiting, model flag / early warning."""
    st = st or status_all()
    d = d if d is not None else load()
    out = []
    bl = d.get("bank_list") or {}
    if bl.get("proposal"):
        out.append({"kind": "bank_approval", "who": "Vincent", "text": f"Approve the desire bank list v{bl['proposal']['version']}"
                    f" ({', '.join(x['label'] for x in bl['proposal']['desires'])})"})
    for r in st["desires"].values():
        if r.get("status") in ("validated", "weak"):
            out.append({"kind": "desire_" + r["status"], "who": "Vincent",
                        "text": f"Desire '{r['label']}' {r['status']} ({r.get('progress')}); "
                                + ("keep feeding clusters with it" if r["status"] == "validated" else
                                   "marked weak in the bank (never deleted): no new clusters with it unless Vincent says")})
    p1, p2 = st["pos"]["POS-01"], st["pos"]["POS-02"]
    if p1["status"] == "failed":
        out.append({"kind": "pos02_trigger", "who": "Vincent", "text": "POS-01 failed (" + p1["plain"] + "): the Strategist drafts"
                    " POS-02 as a cluster set; Vincent decides"})
    if p2.get("state") == "submitted":
        out.append({"kind": "pos02_approval", "who": "Vincent", "text": f"Approve POS-02 v{p2.get('version')}: "
                    f"{', '.join(p2.get('members') or [])} - {p2.get('hypothesis') or ''}"[:300]})
    if p2.get("state") == "approved" and p2["status"] in ("validated", "failed"):
        out.append({"kind": "pos02_" + p2["status"], "who": "Vincent", "text": "POS-02 " + p2["plain"]})
    m = st["model"]
    if m["suspected"] and not (m.get("answer") and m["answer"].get("flag_key") == m["flag_key"]):
        out.append({"kind": "model_suspected", "who": "Vincent", "text": m["status"]})
    elif m["early_warning"]:
        out.append({"kind": "model_early_warning", "who": "Vincent", "text": m["status"]})
    return out


# ---------------------------------------------------------------- 9. decision cards to Vincent (root timer)
def _cards_state() -> dict:
    try:
        return json.loads(CARDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cards": {}}


def _wanted(d: dict, st: dict) -> dict:
    """{card key: patch} for the decisions open now. Key changes with the version, so a new proposal = a new card."""
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
    out = {}
    bl = d.get("bank_list") or {}
    p = bl.get("proposal")
    if p:
        lines = "\n".join(f"- {x['label']}: {x['description']} (from {', '.join(x['source_groups'])})" for x in p["desires"])
        out[f"bank:v{p['version']}"] = {
            "title": f"Decide: approve the desire bank list v{p['version']} ({len(p['desires'])} core desires)",
            "details": (f"The Grok Analyst proposes the FIXED desire bank for ICP-01 (one ICP -> {BANK['min']}-{BANK['max']} core"
                        f" desires -> many clusters), built from the competitor reads:\n{lines}\n"
                        + (f"Not used: {', '.join(p.get('unassigned_groups') or [])}\n" if p.get("unassigned_groups") else "")
                        + "Reply in your own words (approve / reject / change). The Chief of Staff records it with"
                          f" marketing_desire_bank_decide(version={p['version']}). Every cluster then gets a desire tag from"
                          " this list. Dashboard: Positioning & ICP -> Desire / POS / Model (#desire). This card closes itself"
                          " when it is decided.")}
    p2 = (d.get("pos_sets") or {}).get("POS-02") or {}
    if p2.get("state") == "submitted":
        out[f"pos02:v{p2.get('version')}"] = {
            "title": f"Decide: approve the POS-02 draft v{p2.get('version')} ({len(p2.get('members') or [])} clusters)",
            "details": (f"POS-01 failed ({st['pos']['POS-01']['plain']}). The Grok Strategist drafts POS-02 as a set of clusters"
                        f" that together say who she is:\nClusters: {', '.join(p2.get('members') or [])}\n"
                        f"Hypothesis: {p2.get('hypothesis')}\nBio: {p2.get('bio') or '-'}\nGrid: {p2.get('grid') or '-'}\n"
                        f"Stories: {p2.get('stories') or '-'}\n"
                        "Approve = a hypothesis to test: each cluster runs normal Stage A under POS-02; nothing else changes."
                        " Reply in your own words; the Chief of Staff records it with marketing_pos02_decide"
                        f"(version={p2.get('version')}). Dashboard: #desire. This card closes itself when it is decided.")}
    m = st["model"]
    if m["suspected"] and not (m.get("answer") and m["answer"].get("flag_key") == m["flag_key"]):
        out[f"model:{m['flag_key']}"] = {
            "title": "Decide: the model (ICP / POS) is suspected",
            "details": (m["status"] + "\n" + "\n".join(f"- {c['label']}: {'met' if c['met'] else 'not met'} ({c['detail']})"
                                                     for c in m["conditions"])
                        + "\nFlag only: no bot edits ICP / POS / Brand Core / the model and nothing runs by itself. The"
                          " Strategist drafts what to question. Your answer (own words) is recorded by the Chief of Staff with"
                          " marketing_model_flag_answer. Dashboard: #desire.")}
    try:   # [PC Claude 2026-11-07 trends] ONE weekly proposal from the Sourcing trends (core/market_trends.py); a card, never an approval
        import market_trends as MT
        out.update(MT.weekly_card(d))
    except Exception:  # noqa: BLE001
        pass
    for v in out.values():
        v.update(kind="custom", owner="you", scheduled_date=today, links={})
        v["title"], v["details"] = v["title"][:200], v["details"][:7900]
    return out


def sync_cards(dry: bool = False) -> list:
    """Create / close the decision cards (Weekly work, owner 'you' = Vincent) through work_planning.apply, like
    core/grok_job_cards.py. A card closes (done, with evidence) when its decision is recorded or it is no longer open."""
    import work_planning as WP
    d = load()
    st = status_all()
    want = _wanted(d, st)
    state = _cards_state()
    cards = state.setdefault("cards", {})
    acts = []

    def apply(action, **kw):
        for attempt in range(3):
            try:
                return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                    continue
                raise
    for key, patch in want.items():
        if key in cards:
            continue
        rid = "v225-decision-" + re.sub(r"[^A-Za-z0-9_.:-]", "-", key)
        acts.append(("create", key, patch["title"]))
        if dry:
            continue
        try:
            r = apply("create", patch=patch, request_id=rid, reason="v225: decision for Vincent (desire / POS / model)")
            cards[key] = {"task_id": r["task"]["id"], "status": "open", "title": patch["title"], "at": _now()}
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "request_conflict":
                cards[key] = {"task_id": WP._source_id("manual:" + rid), "status": "open", "title": patch["title"], "at": _now()}
            else:
                acts.append(("error", key, str(exc)[:200]))
    board = None
    for key, c in cards.items():
        if c.get("status") != "open" or key in want:
            continue
        acts.append(("close", key, c["task_id"]))
        if dry:
            continue
        if board is None:
            board = {x["id"]: x for x in WP.view(include_all=True).get("all_tasks") or []}
        task = board.get(c["task_id"])
        if task and task.get("status") not in ("done", "cancelled"):
            ev = _close_evidence(key, d)
            try:
                apply("status", task_id=c["task_id"], patch={"status": "done", "done_evidence": ev},
                      request_id="v225-decision-done-" + re.sub(r"[^A-Za-z0-9_.:-]", "-", key), reason="v225: decision recorded")
            except WP.WorkPlanningError as exc:
                acts.append(("error", key, str(exc)[:200]))
                continue
        c.update(status="closed", closed_at=_now())
    if not dry:
        tmp = CARDS.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        _keep_access(STORE, str(tmp))
        tmp.replace(CARDS)
    return acts


def _close_evidence(key: str, d: dict) -> str:
    kind = key.split(":")[0]
    if kind == "bank":
        a = (d.get("bank_list") or {}).get("approved") or {}
        rj = ((d.get("bank_list") or {}).get("rejected") or [{}])[-1]
        rec = a.get("decision") if a.get("version") and f"v{a['version']}" == key.split(":")[1] else rj.get("decision")
    elif kind == "pos02":
        rec = ((d.get("pos_sets") or {}).get("POS-02") or {}).get("decision")
    elif kind == "trend":   # [PC Claude 2026-11-07 trends]
        return (f"Weekly market-trend proposal {key.split(':', 1)[1]} closed at the week's end. Nothing was approved automatically; a"
                " bank change goes through marketing_desire_bank_propose / _decide, a POS-02 draft through marketing_pos02_draft_save.")
    else:
        rec = d.get("model_flag")
    if rec:
        return (f"Vincent decided ({rec.get('decision') or rec.get('answer') or 'answered'}) {rec.get('at')}: "
                f"\"{rec.get('owner_words')}\" (recorded by {rec.get('by')})")[:1000]
    return "No longer open (superseded by a newer version or the condition cleared); see marketing_desire_pos."


# ---------------------------------------------------------------- 10. v226 Analyst read card + progress (root timer)
ANALYST_KEY = "analyst:competitor_reads"
SRC_QUEUE = STATE / "source_filter_queue.json"
SRC_FIT = STATE / "source_video_fit.json"
STALL_H = 6          # the open source batch card made no progress for this long: shown as stalled


def _jread(p: Path) -> dict:
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def time_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")


def progress(counts: dict | None = None) -> dict:
    """Read-only progress of the two Analyst read queues (no scoring here)."""
    c = counts or competitors()["counts"]
    q, f = _jread(SRC_QUEUE), _jread(SRC_FIT)
    items = [i for i in q.get("items") or [] if isinstance(i, dict)]
    pending = sorted((i for i in items if i.get("status") == "pending"), key=lambda i: str(i.get("queued_at") or ""))
    meta = f.get("analyst_cards") or {}
    oc = meta.get("open") or {}
    recs = f.get("records") or {}
    closed = [h.get("closed_at") for h in meta.get("history") or [] if h.get("closed_at")]
    last = max(closed) if closed else None
    since = max([x for x in (last, oc.get("opened_at")) if x] or [None])
    idle_h = round((datetime.now(timezone.utc).timestamp() - _ts(since)) / 3600, 1) if since and _ts(since) else None
    batch_read = sum(1 for code in oc.get("codes") or [] if (recs.get(code) or {}).get("status") == "judged")
    st = _cards_state().get("analyst", {}).get(ANALYST_KEY) or {}
    return {"competitor_reads": {"read": c.get("read_current", 0), "processable": c.get("processable", 0),
                                 "due": c.get("due", 0), "stale": c.get("stale", 0),
                                 "card": st.get("task_id") if st.get("status") == "open" else None},
            "source_reads": {"pending": len(pending), "oldest_queued_at": (pending[0].get("queued_at") if pending else None),
                             "open_batch": {"task_id": oc.get("task_id"), "read": batch_read, "of": len(oc.get("codes") or []),
                                            "opened_at": oc.get("opened_at")} if oc else None,
                             "last_batch_closed_at": last,
                             "stalled_h": idle_h if oc and idle_h is not None and idle_h >= STALL_H and not batch_read else None},
            "rule": "Grok Analyst is the only reader: competitor ICP + POS reads (marketing_competitor_read_save) feed the desire"
                    " bank; source Reel video reads (marketing_reel_analysis_save kind source_filter) feed the source queue."}


def _analyst_patch(rows: list, counts: dict) -> dict:
    due = [r for r in rows if r.get("due")]
    lines = "\n".join(f"- {r['handle']} ({r['analysed_reels']} analysed Reels, read {r['read']})" for r in due[:60])
    more = f"\n... and {len(due) - 60} more (marketing_competitor_reads)" if len(due) > 60 else ""
    return {"title": f"Read competitors (v226): {len(due)} due, {counts.get('read_current', 0)}/{counts.get('processable', 0)} read",
            "details": ("v226 (Vincent 2026-10-28 22:56 ICT \"Ok call claude to close all the loops\"): the desire bank is empty"
                        " until these competitor ICP + POS reads exist. You (Grok Analyst) are the only reader; nothing is"
                        " scored by the server. For EACH competitor below: marketing_competitor_read_prep handle -> look at"
                        " the grid + bio (marketing_competitor_dossier) and her Reels -> ONE marketing_competitor_read_save"
                        " (core_desire, desire_group, pos, evidence_reel_ids 2+, confidence, the prep fingerprint),"
                        " request_id grok-analyst-cr-<handle>. When most are read: marketing_desire_bank_propose (3-6 core"
                        " desires from the groups; Vincent approves) and marketing_cluster_tags_propose per cluster (the"
                        " Strategist confirms). Live counts: marketing_desire_pos progress / dashboard #desire. This card"
                        " updates its list by itself and closes when no competitor is due.\nDue now:\n" + lines + more)[:7900]}


def market_owns() -> bool:
    """market-align-1112: True once the Market bot owns competitor reads (state/market_owner.json, written by the v253 switch and
    removed by its rollback). Then the Analyst's competitor card closes and no new one opens: one reader of the market."""
    try:
        return (json.loads((STATE / "market_owner.json").read_text(encoding="utf-8")) or {}).get("owner") == "market"
    except (OSError, ValueError, AttributeError):
        return False


def sync_analyst_card(dry: bool = False) -> list:
    """Keep ONE open Analyst card while competitor reads are due; refresh its counts/list; close it when none is due."""
    import work_planning as WP
    comp = competitors()
    counts, rows = comp["counts"], comp["competitors"]
    c = dict(_cards_state().get("analyst", {}).get(ANALYST_KEY) or {})
    acts = []

    def apply(action, **kw):
        for attempt in range(3):
            try:
                return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
            except WP.WorkPlanningError as exc:
                if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                    continue
                raise
    task = None
    if c.get("status") == "open":
        task = WP.view(task_id=c["task_id"], include_all=True).get("task") or {}
        if task.get("status") in ("done", "cancelled", None):      # closed by hand: a fresh one opens if still due
            c.update(status="closed", closed_at=_now())
            task = None
    patch = _analyst_patch(rows, counts)
    owned = market_owns()   # market-align-1112
    if counts.get("due") and not owned:
        if task is None:
            from zoneinfo import ZoneInfo
            today = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
            acts.append(("create", ANALYST_KEY, patch["title"]))
            if not dry:
                r = apply("create", patch={**patch, "kind": "custom", "owner": "analyst", "scheduled_date": today, "links": {}},
                          request_id=f"v226-competitor-reads-{time_key()}",
                          reason="v226: competitor ICP + POS reads due (Grok Analyst only)")
                c = {"task_id": r["task"]["id"], "status": "open", "title": patch["title"], "at": _now()}
        else:
            upd = {k: v for k, v in patch.items() if v != task.get(k)}
            if upd:
                acts.append(("update", ANALYST_KEY, patch["title"]))
                if not dry:
                    apply("update", task_id=c["task_id"], patch=upd, request_id=f"v226-competitor-reads-upd-{time_key()}",
                          reason="v226: live due list / counts (server refresh, no owner/status change)")
                    c["title"] = patch["title"]
    elif task is not None:
        acts.append(("close", ANALYST_KEY, c["task_id"]))
        if not dry:
            apply("status", task_id=c["task_id"], patch={"status": "done", "done_evidence":
                  ("Competitor reads moved to the Market bot (market cards + weekly memo), Vincent Nov 11-12; nothing left for the Analyst."
                   if owned else
                   f"No competitor read due: {counts.get('read_current', 0)}/{counts.get('processable', 0)} processable"
                   " competitors have a current Grok Analyst read (server check).")},
                  request_id=f"v226-competitor-reads-done-{time_key()}", reason="v226: every processable competitor read")
            c.update(status="closed", closed_at=_now())
    if not dry and c:
        state = _cards_state()                 # re-read: sync_cards wrote it earlier in the same run
        state.setdefault("analyst", {})[ANALYST_KEY] = c
        tmp = CARDS.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        _keep_access(STORE, str(tmp))
        tmp.replace(CARDS)
    return acts


# ---------------------------------------------------------------- status / init / cli
def status() -> dict:
    d = load()
    c = competitors()["counts"]
    return {"competitors": c, "desire_groups": len({r.get("group_key") for r in d["reads"].values()}),
            "clusters_tagged": len(d.get("cluster_tags") or {}), "clusters_tagged_v224": len(d["cluster_desires"]),
            "bank_list": "approved v%s" % d["bank_list"]["approved"]["version"] if (d.get("bank_list") or {}).get("approved")
            else ("proposed" if (d.get("bank_list") or {}).get("proposal") else "none"),
            "pos02": ((d.get("pos_sets") or {}).get("POS-02") or {}).get("state"),
            "history_tail": d["history"][-6:], "owner_words": OWNER_V225}


def init() -> dict:
    """Create the store + lock (root, same owner/mode/ACL as state/usr_library.json) so the write worker can write them."""
    made = []
    if not STORE.exists():
        _dump(_empty())
        made.append(STORE.name)
    if not LOCK.exists():
        fd, name = tempfile.mkstemp(prefix=".market_desire-", suffix=".tmp", dir=STATE)
        os.close(fd)
        _keep_access(STATE / "usr_library.json", name)
        os.replace(name, LOCK)
        made.append(LOCK.name)
    return {"created": made}


# ------------------------------------------------------------------ legacy-1112: older competitors not on Sourcing
def retired_handles(d: dict | None = None) -> set:
    d = d if d is not None else load()
    return set(((d.get("market") or {}).get("retired_competitors") or {}).keys())


def legacy_rows(rows: list, watched: set, retired: set, cards: dict | None = None) -> list:
    """Pure. The competitors we hold material on that are NOT on the Sourcing watch list and not retired: Vincent / Elle decide."""
    out = []
    for r in rows:
        h = str(r.get("handle") or "").lstrip("@").lower()
        if not h or h in watched or h in retired:
            continue
        c = (cards or {}).get(h) or {}
        out.append({"handle": h, "followers": c.get("followers"), "analysed_reels": r.get("analysed_reels"),
                    "desire": r.get("core_desire") or r.get("desire_group"), "read": r.get("read"), "read_at": r.get("read_at")})
    out.sort(key=lambda x: (-(x["analysed_reels"] or 0), x["handle"]))
    return out


def legacy(watched: set) -> dict:
    d = load()
    try:
        import state as S
        cards = {k.lstrip("@").lower(): v for k, v in (S.get_competitors().get("accounts") or {}).items()}
    except Exception:  # noqa: BLE001
        cards = {}
    rows = legacy_rows(competitors(include_retired=True)["competitors"], {w.lower() for w in watched}, retired_handles(d), cards)
    return {"rows": rows, "retired": sorted(retired_handles(d))}


def set_retired(handle: str, on: bool, person: str | None) -> dict:
    if person not in ("Vincent", "Elle"):
        raise PermissionError("Only Vincent or Elle retire a competitor.")
    h = str(handle or "").strip().lstrip("@").lower()
    if not re.match(r"^[a-z0-9._]{1,40}$", h):
        raise ValueError("That is not an Instagram handle.")
    with _flock():
        d = load()
        r = d.setdefault("market", {}).setdefault("retired_competitors", {})
        if on:
            r[h] = {"by": person, "at": _now()}
        else:
            r.pop(h, None)
        d["history"].append({"at": _now(), "event": "competitor_retired" if on else "competitor_unretired", "handle": "@" + h, "by": person})
        _dump(d)
    return {"ok": True, "handle": h, "retired": on}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "competitors", "bank", "model", "overview", "progress", "cards", "prep", "init"])
    ap.add_argument("handle", nargs="?")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "cards":
        for x in sync_cards(dry=a.dry):
            print(*x)
        try:                                   # v226: the Analyst's competitor-read card (separate from Vincent's cards)
            for x in sync_analyst_card(dry=a.dry):
                print(*x)
        except Exception as exc:
            print("analyst card error", str(exc)[:200])
        return 0
    r = {"status": status, "competitors": competitors, "bank": bank, "model": model_check, "overview": overview,
         "progress": progress, "init": init}.get(a.cmd)
    r = prep(a.handle) if a.cmd == "prep" else r()
    print(json.dumps(r, indent=1, default=str, ensure_ascii=False)[:12000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
