"""v201 (task_v201; Vincent 2026-10-26 18:48-18:49 CDT: "I thought grokbot watch the vids not codex or claude wtf"): the
source filter queue's cluster fit comes from the Grok ANALYST bot watching the Reel. No Codex, Claude or Gemini reader
is left on this path (v199's local Claude/Codex judge is gone); when the Analyst is backed up, Reels wait in order.

One Analyst read per Reel (marketing_reel_media_link -> watch -> marketing_reel_analysis_save kind source_filter) gives
everything the queue decides on: the fit 0-100 against EVERY cluster in the judge's list (clusters() below: the saved
Strategy Clusters + auto-discovered ones, minus merged ones), the US score (language + cultural specificity +
non-primitive hook only, rescaled /75 -> 0-100), ICP-01 desire fit and POS-01 positioning fit (pass + why), plus
what was seen and heard (frames, transcript, actions, on-screen text, quoted reasons). reel_observation.save_analysis
validates the read and calls record_analyst(); source_supply turns the record into the verdict.

This module (reels-source-video-fit.timer, every 10 min) never reads a video itself. It:
  1. downloads queued Reels that are not on the server yet (source_fetch, burner pacing, best priority first),
  2. keeps ONE open Analyst card with the next batch of Reels to watch (closed by the server once every Reel in it
     has a full read, then the next batch is opened), so the Analyst's routine always has work in order,
  3. discovers new clusters from no-fit Reels that share the same pattern key, and merges two clusters whose Reels
     score 60+ in both (never a cluster a Test uses) - live at once (Vincent 18:36 CDT), logged with evidence.
The v199 Codex/Claude fit records are kept under `superseded` for comparison only; they decide nothing.

Run: python -m core.source_video_fit [--limit N] [--migrate] [--status] [--dry]   (reels-source-video-fit.timer)
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "source_video_fit.json"
QUEUE = ROOT / "state" / "source_filter_queue.json"
CLUSTERS = ROOT / "state" / "source_clusters.json"      # v201 discovered + merged clusters (the judge's list)
CLUSTER_LOG = ROOT / "state" / "source_clusters.log"
LOCK = ROOT / "state" / ".source_video_fit.lock"
SCHEMA = "source-video-fit.v2"
PROMPT_VERSION = "v201.grok"
READER = "grok-analyst"
MAX_AGE_DAYS = 90               # Vincent 2026-10-26 18:24 CDT: "Set the age limit to 90 days"
FIT_MIN = 60
DOWNLOADS_PER_RUN = 8           # same ceiling as source_fetch (burner pacing)
DOWNLOAD_RETRY_H = 24
BATCH = 15                      # Reels per Analyst card (fixall-1113: was 10)
ROLLOVER_H = 12                 # sourcing-fix-1107: a batch card still unfinished after 24 h is rolled over (next card opens)
DISCOVER_MIN_REELS, DISCOVER_MIN_HANDLES = 3, 2
MERGE_MIN_SHARED, MERGE_MIN_SHARE = 4, 0.6
# v201 US score for source Reels (Vincent 18:19 CDT): language (30) + cultural specificity (25) + non-primitive hook
# (20) from prompts/us-culture-rubric.md, rescaled to 0-100; look (aesthetic) and persona are dropped, no penalties.
US_PARTS = {"language": 30, "cultural_specificity": 25, "non_primitive_hook": 20}
US_ALIASES = {"language": "language", "language_gate": "language", "cultural_specificity": "cultural_specificity",
              "cultural": "cultural_specificity", "specificity": "cultural_specificity", "culture": "cultural_specificity",
              "non_primitive_hook": "non_primitive_hook", "hook": "non_primitive_hook"}
_CODE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
_STOP = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "her", "his", "she", "he", "x", "with", "for", "by",
         "is", "it", "as", "into", "from", "then", "who", "that", "this"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ict() -> str:
    return datetime.now(timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d %H:%M ICT")


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _dump(path: Path, d: dict) -> None:
    # v203: .<stem>-XXXX.tmp (like reel_observation._write) so the write worker's reel_observations grant accepts it
    fd, tmp = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load() -> dict:
    d = _read(STORE, {})
    d.setdefault("schema_version", SCHEMA)
    d.setdefault("records", {})
    return d


def _write(d: dict) -> None:
    d["updated_at"] = _now()
    d["schema_version"] = SCHEMA
    _dump(STORE, d)


class _StoreLock:
    def __enter__(self):
        self.fh = open(STORE.with_name(".source_video_fit.store.lock"), "w")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.fh.close()


def save_record(code: str, rec: dict) -> None:
    with _StoreLock():
        d = load()
        d["records"][code] = rec
        _write(d)


def get(code: str) -> dict | None:
    return load()["records"].get(code)


def is_grok(rec: dict | None) -> bool:
    return bool(rec) and rec.get("reader") == READER and rec.get("status") == "judged"


# ---------------------------------------------------------------- the judge's cluster list

def cluster_state() -> dict:
    d = _read(CLUSTERS, {})
    d.setdefault("schema_version", "source-clusters.v1")
    d.setdefault("discovered", {})
    d.setdefault("merged", {})
    d.setdefault("archived", {})   # v209: archived clusters with no live merge target (NC1, NC2): never judged
    return d


def _log_cluster(line: str) -> None:
    with open(CLUSTER_LOG, "a", encoding="utf-8") as fh:
        fh.write(f"{_ict()} {line}\n")


def clusters() -> list[dict]:
    """Every cluster the Analyst scores, as it sees it: the saved Strategy Clusters (marketing_clusters: label, pattern,
    DNA, guardrail, up to 8 accepted source Reels as the bar) plus live auto-discovered clusters, minus clusters merged
    into another one (their definition is listed under the survivor's also_covers) and minus archived clusters (v209:
    state/source_clusters.json `archived`; the catalog row stays, the judge never scores or routes to it)."""
    import cluster_intelligence as CI
    st = cluster_state()
    merged = st["merged"]
    gone = set(merged) | {str(k).upper() for k in st["archived"]}
    out = []
    for c in CI.dataset().get("clusters") or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        ex = [str(r.get("what_happens"))[:220] for r in (c.get("source_reels") or [])
              if isinstance(r, dict) and r.get("what_happens") and not str(r["what_happens"]).startswith("Pending")][:8]
        out.append({"id": str(c["id"]).upper(), "label": c.get("label"), "pattern": c.get("original_pattern"),
                    "dna": c.get("dna") or {}, "guardrail": c.get("guardrail"), "examples": ex, "origin": "strategy"})
    have = {c["id"] for c in out}
    for cid, c in st["discovered"].items():
        if c.get("live") and cid.upper() not in have:   # v208: catalog row already listed (no NC1, NC1 dupes)
            out.append({"id": cid, "label": c.get("name"), "pattern": c.get("premise"), "dna": c.get("dna") or {}, "guardrail": None,
                        "examples": [f"ig:{x['code']}: {x.get('what_happened') or ''}"[:220] for x in c.get("examples") or []][:8],
                        "origin": "discovered"})
    by_id = {c["id"]: c for c in out}
    for src, m in merged.items():
        if src in by_id and m.get("into") in by_id:
            by_id[m["into"]].setdefault("also_covers", []).append({"id": src, "label": by_id[src]["label"],
                                                                   "pattern": by_id[src]["pattern"]})
    return [c for c in out if c["id"] not in gone]


def judge_ids() -> list[str]:
    return [c["id"] for c in clusters()]


def resolve(cluster: str | None) -> str | None:
    """A merged cluster id -> the cluster it now lives in (following chains)."""
    merged, seen = cluster_state()["merged"], set()
    c = str(cluster or "").upper() or None
    while c in merged and c not in seen:
        seen.add(c)
        c = merged[c].get("into")
    return c


def protected() -> set:
    """Clusters a Test uses (any campaign's strategy_cluster) or configured as Production source clusters: never
    merged or renamed (task_v201 G)."""
    out = set()
    camps = (_read(ROOT / "state" / "campaigns.json", {}).get("campaigns") or {})
    for r in (camps.values() if isinstance(camps, dict) else camps):
        sc = (r or {}).get("strategy_cluster")
        cid = sc.get("id") if isinstance(sc, dict) else sc
        if cid:
            out.add(str(cid).upper())
    out |= {str(k).upper() for k in (_read(ROOT / "state" / "production_sources.json", {}).get("clusters") or {})}
    return out


# ---------------------------------------------------------------- US score (v201)

def us_score(breakdown: dict | None) -> tuple[int | None, dict]:
    """(score 0-100 or None, the three parts used). None when a part is missing."""
    parts = {}
    for k, v in (breakdown or {}).items():
        key = US_ALIASES.get(str(k).strip().lower())
        if key and key not in parts:
            try:
                parts[key] = max(0, min(US_PARTS[key], int(v)))
            except (TypeError, ValueError):
                pass
    if set(parts) != set(US_PARTS):
        return None, parts
    return round(100 * sum(parts.values()) / sum(US_PARTS.values())), parts


# ---------------------------------------------------------------- the Analyst's read -> fit record

def _pattern_key(text) -> str | None:
    words = sorted({w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in _STOP and len(w) > 1})
    return " ".join(words[:8]) or None


def record_analyst(code: str, *, fits: dict, us: dict, icp: dict | None, positioning: dict | None, analysis_id: str,
                   what_happened: str = "", actions=None, on_screen_text=None, reasons=None, transcript=None,
                   frames: int = 0, transcription_status: str | None = None, new_pattern: dict | None = None,
                   queue_cluster: str | None = None, duration=None, dna: dict | None = None) -> dict:
    """Store the Grok Analyst's read as the Reel's fit record (the only reader since v201)."""
    ids = judge_ids()
    fits = {str(k).upper(): int(v) for k, v in (fits or {}).items()}
    scored = {k: v for k, v in fits.items() if k in ids}
    best = max(scored, key=lambda k: scored[k]) if scored else None
    complete = all(i in fits for i in ids) and us.get("score") is not None   # noicp-1202: ICP / positioning are labels, not needed
    with _StoreLock():
        d = load()
        prev = d["records"].get(code) or {}
        sup = list(prev.get("superseded") or [])
        if prev and prev.get("reader") != READER and prev.get("status") not in (None, "awaiting_analyst"):
            sup.append({k: v for k, v in prev.items() if k != "superseded"})
        np = None
        if isinstance(new_pattern, dict) and (new_pattern.get("key") or new_pattern.get("premise")):
            np = {"key": _pattern_key(new_pattern.get("key") or new_pattern.get("premise")),
                  "label": str(new_pattern.get("key") or "")[:80], "premise": str(new_pattern.get("premise") or "")[:400]}
        rec = {"content_id": f"ig:{code}", "status": "judged", "reader": READER, "model": "grok-analyst (video)",
               "prompt_version": PROMPT_VERSION, "judged_at": _now(), "analysis_id": analysis_id,
               "queue_cluster": queue_cluster or prev.get("queue_cluster"), "complete": bool(complete),
               "judged_against": ids, "fits": fits, "best_cluster": best, "fit": fits.get(str(queue_cluster or "").upper()),
               "us": us, "icp": icp, "positioning": positioning, "new_pattern": np,
               "what_happened": str(what_happened or "")[:500], "dna": dict(dna or prev.get("dna") or {}), "actions": list(actions or [])[:16],
               "on_screen_text": list(on_screen_text or [])[:10], "reasons": list(reasons or [])[:16],
               "transcript": list(transcript or [])[:80],
               "fit_basis": "video watched by the Grok Analyst: dialogue + on-screen actions + on-screen text "
                            "(creator, views, age: zero weight)",
               "evidence_basis": "video: frames+transcript (grok analyst)",
               "media": {"video": True, "frames": int(frames or 0), "transcription_status": transcription_status,
                         "duration_seconds": duration},
               "superseded": sup[-3:]}
        try:   # inv-1113: the model cards this read judged ICP / positioning against
            import source_supply as _SS
            rec["fit_for"] = _SS.active_fit()
        except Exception:  # noqa: BLE001
            rec["fit_for"] = {"icp": "ICP-01", "pos": "POS-01"}
        d["records"][code] = rec
        _write(d)
    return rec


def migrate(log=print) -> dict:
    """v201 one-off: every Codex/Claude fit record -> superseded (kept for comparison); every earlier Grok Analyst
    read that carried its own frames + transcript becomes a PARTIAL Grok record (the clusters it scored, the v201 US
    score from its breakdown; no ICP/positioning yet), so a full read is still asked for."""
    obs = (_read(ROOT / "state" / "reel_observations.json", {}).get("records") or {}).values()
    latest = {}
    for r in obs:
        if not isinstance(r, dict) or not r.get("filter_checks") or r.get("model") != "grok-analyst (video)":
            continue
        if not str(r.get("evidence_basis") or "").startswith("video: frames+transcript (analyst"):
            continue
        for code in r.get("posts") or []:
            if str(r.get("analyzed_at") or "") >= str((latest.get(code) or {}).get("analyzed_at") or ""):
                latest[code] = r
    n_sup = n_part = 0
    with _StoreLock():
        d = load()
        recs = d["records"]
        for code, rec in list(recs.items()):
            if rec.get("reader") == READER or rec.get("status") == "awaiting_analyst":
                continue
            recs[code] = {"content_id": rec.get("content_id") or f"ig:{code}", "status": "awaiting_analyst",
                          "queue_cluster": rec.get("queue_cluster"), "since": _now(),
                          "note": "v201: the Codex/Claude fit below is superseded (comparison only); waiting for the "
                                  "Grok Analyst's read",
                          "superseded": [{k: v for k, v in rec.items() if k != "superseded"}]}
            n_sup += 1
        ids = judge_ids()
        for code, r in latest.items():
            if is_grok(recs.get(code)):
                continue
            fc = r["filter_checks"]
            score, parts = us_score((fc.get("us_rubric") or {}).get("breakdown"))
            fits = {str(k).upper(): int(v) for k, v in (fc.get("cluster_fit") or {}).items()}
            prev = recs.get(code) or {}
            scored = {k: v for k, v in fits.items() if k in ids}
            recs[code] = {"content_id": f"ig:{code}", "status": "judged", "reader": READER, "model": "grok-analyst (video)",
                          "prompt_version": "grok-analyst.v1 (pre-v201 read, partial)", "judged_at": r.get("analyzed_at"),
                          "analysis_id": r.get("id"), "queue_cluster": prev.get("queue_cluster"), "complete": False,
                          "judged_against": sorted(scored), "fits": fits,
                          "best_cluster": max(scored, key=lambda k: scored[k]) if scored else None,
                          "us": {"score": score, "parts": parts, "analyst_total": (fc.get("us_rubric") or {}).get("score"),
                                 "formula": "(language + cultural_specificity + non_primitive_hook) / 75 x 100"},
                          "icp": None, "positioning": None, "new_pattern": None,
                          "what_happened": r.get("what_happened"), "actions": [], "on_screen_text": [], "reasons": [],
                          "transcript": r.get("transcript") or [],
                          "fit_basis": "video watched by the Grok Analyst (pre-v201 read: only the clusters it scored)",
                          "evidence_basis": r.get("evidence_basis"),
                          "media": {"video": True, "frames": len(r.get("frames") or []),
                                    "transcription_status": r.get("transcription_status")},
                          "superseded": prev.get("superseded") or []}
            n_part += 1
        _write(d)
    log(f"migrate: {n_sup} Codex/Claude records superseded, {n_part} earlier Grok reads kept as partial records")
    return {"superseded": n_sup, "partial_grok": n_part}


# ---------------------------------------------------------------- media (downloads only; never read here)

def _url(item: dict) -> str:
    u = str(item.get("url") or "").split("?")[0]
    if u.startswith("/"):
        u = "https://www.instagram.com" + u
    return u.rstrip("/") + "/"


def media_for(item: dict, *, download: bool, log=print) -> tuple[Path | None, str | None]:
    """(video path, error). Looks on disk first (reel_observation.find_media); else downloads with source_fetch."""
    import reel_observation as RO
    code = str(item["content_id"]).split(":")[-1]
    p = RO.find_media("ig:" + code)
    if p:
        return p, None
    if not download:
        return None, "not on disk yet"
    import source_fetch as SF
    url = _url(item)
    k = SF._key(url)
    m = SF._read_manifest()
    row = (m.get("items") or {}).get(k) or {}
    if row.get("attempts", 0) >= SF.MAX_ATTEMPTS:
        row["attempts"] = SF.MAX_ATTEMPTS - 1
        m["items"][k] = row
        SF._write_manifest(m)
    SF.run(only={k: {"url": url, "clusters": {str(item.get("cluster") or "C2")}, "ec_ids": set()}}, log=log)
    p = RO.find_media("ig:" + code)
    if p:
        return p, None
    row = (SF._read_manifest().get("items") or {}).get(k) or {}
    return None, str(row.get("last_error") or "download failed")[:300]


# ---------------------------------------------------------------- what the Analyst watches next

def age_days(item: dict, now: float | None = None) -> float | None:
    import c2_candidates as CC
    t, _ = CC.post_time(str(item.get("content_id") or "").split(":")[-1], item.get("created_at"))
    return None if t is None else max(0.0, ((now or time.time()) - t.timestamp()) / 86400)


def needs_read(rec: dict | None) -> bool:
    if is_grok(rec) and rec.get("complete") and not rec.get("rejudge") and refit_due(rec):   # inv-1113: the model cards changed
        return True
    return not (is_grok(rec) and rec.get("complete") and not rec.get("rejudge"))


def refit_due(rec: dict | None) -> bool:
    """inv-1113: a full read judged against older model cards (ICP / positioning) than the active ones: re-judge it from its facts."""
    try:
        import source_supply as SS
        cur = SS.active_fit()
    except Exception:  # noqa: BLE001
        return False
    had = (rec or {}).get("fit_for") or {"icp": "ICP-01", "pos": "POS-01"}   # every read before inv-1113 was against ICP-01 / POS-01
    return had.get("icp") != cur["icp"] or had.get("pos") != cur["pos"]


def _stale(rec: dict | None, item: dict) -> bool:
    """v209: an operator-added Reel whose only Grok read is older than the operator's add (queue row reread_after)."""
    return bool(item.get("reread_after")) and str((rec or {}).get("judged_at") or "")[:19] < str(item["reread_after"])[:19]


def todo(queue: dict | None = None, store: dict | None = None, now: float | None = None) -> list[dict]:
    """Queue Reels waiting for a full Grok Analyst read, in review order (metadata priority = order only, never a
    verdict): pending / recommended items, and rejected ones flagged for a re-judge after a cluster change; posted
    within MAX_AGE_DAYS."""
    queue = queue if queue is not None else _read(QUEUE, {})
    recs = (store if store is not None else load())["records"]
    out = []
    try:   # sourcing-fix-1107: allocation order (Production clusters, then in-test), owner sends + assigned creators first
        import source_allocation as SA
        _alloc, _amap = SA._load(SA.OUT, {}) or {}, SA.assigned_map()
        _rkey = lambda it: tuple(SA.read_key(it, _alloc, _amap))
    except Exception:  # noqa: BLE001
        _rkey = lambda it: (-((it.get("priority") if "priority" in it else it.get("fit")) or 0),)
    for it in queue.get("items") or []:
        if not isinstance(it, dict):
            continue
        code = str(it.get("content_id") or "").split(":")[-1]
        if not _CODE.match(code):
            continue
        r = recs.get(code)
        st = it.get("status")
        if st in ("pending", "recommended"):
            if not needs_read(r) and not _stale(r, it):
                continue
        elif st == "accepted" and it.get("person_pick"):   # R-PERSON-PICK: never judged, still read once for its Reel DNA
            if not needs_read(r) and (r or {}).get("dna"):
                continue
        elif st == "accepted" and it.get("recheck"):   # sourcing-fix-1107: accepted on an old partial read that misses the bars
            if not needs_read(r) and str((r or {}).get("judged_at") or "") > str(it["recheck"].get("at") or ""):
                continue
        elif not (st == "rejected" and ((r or {}).get("rejudge") or (r and refit_due(r)))):   # fixall-1113: + model-card refits
            continue
        age = age_days(it, now)
        if age is None or age > MAX_AGE_DAYS:
            continue
        out.append((_rkey(it), age, it))
    return [x[2] for x in sorted(out, key=lambda x: (0 if x[1] >= NEAR_EXPIRY else 1, x[0], x[1]))]   # fixall-1113: about to expire first


def _download_some(items: list[dict], log=print) -> int:
    import reel_observation as RO
    store = load()["records"]
    n = 0
    for it in items:
        if n >= DOWNLOADS_PER_RUN:
            break
        if RO.find_media(it["content_id"]) is not None:
            continue
        code = str(it["content_id"]).split(":")[-1]
        last = (store.get(code) or {}).get("download_failed_at")
        if last and time.time() - datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp() < DOWNLOAD_RETRY_H * 3600:
            continue
        n += 1
        try:
            p, err = media_for(it, download=True, log=log)
        except Exception as exc:
            p, err = None, str(exc)[:200]
        if p is None:
            with _StoreLock():
                d = load()
                rec = d["records"].setdefault(code, {"content_id": f"ig:{code}", "status": "awaiting_analyst",
                                                     "queue_cluster": it.get("cluster")})
                rec.update(download_failed_at=_now(), download_error=err)
                _write(d)
    return n


# ---------------------------------------------------------------- the Analyst's work card (one open batch)

CARD_TITLE = "Watch source Reels (v201): {n} to read, {waiting} waiting ({unreviewed} unreviewed + {rechecks} re-checks)"
_WAIT_LINE = re.compile(r"\nWaiting after this batch[^\n]*?\. request_id")
_CODE_LINE = re.compile(r"^- ig:(\S+) \(queued under ([^)]*)\)(?: \[read\])?$", re.M)


KEEP_GOING = 'KEEP GOING (clearq-1113, Vincent: clear the whole queue, not one batch): the Reels below are only where you start. After them, take the next waiting Reels from marketing_source_filter_queue (pending ones and ones marked re-judge; oldest posts first, then the ones that have a facts file in Shared/holefm-sync/state/reel_facts/) and keep saving one read per Reel until no Reel is waiting or this session ends. Never stop just because this list is done.'
CLUSTER_DEF_CARD = ("CLUSTER DEFINITION (clusterdef-1115): a Strategy Cluster is a REPEATABLE REEL STRUCTURE, not a look, a girl, an outfit, "
                    "a brand, a trend script or a filming setup (podcast set, wall, car). Its DNA: situation (where she is, what is going "
                    "on), trigger, central_action (what she DOES), viewer_question, payoff, hook. Same cluster = same situation AND "
                    "central_action. When NO cluster reaches 60: hook_structure MUST give the Reel's DNA (situation + central_action at "
                    "least; the save is refused without it) and new_pattern {key, premise} names that STRUCTURE in plain words "
                    "(no names, brands, outfits or sets in the key).\n")
CARD_MAX = 7800   # the board keeps 8000 characters of a card


def facts_for(code: str) -> dict | None:
    """facts-1113: Gemini's extracted facts for one Reel (label v3), or None."""
    try:
        import reel_labels as RL
        lab = (RL.load()["labels"].get(code) or {})
    except Exception:  # noqa: BLE001
        return None
    if lab.get("v") != getattr(RL, "LABEL_V", None) or not lab.get("facts"):
        return None
    return {**lab["facts"], "facts_file": lab.get("facts_file") or {}, "transcript": lab.get("transcript") or "", "format": lab.get("format"), "hook": lab.get("hook"),
            "sound": lab.get("sound_type"), "us_cues": lab.get("us_cues") or [], "own_dna": lab.get("new_pattern") or {}}


def _facts_text(code: str, f: dict, room: int) -> str:
    dna = f.get("own_dna") or {}
    parts = [f"ig:{code} FACTS (Gemini, from 6 frames + transcript):",
             "what happened: " + (f.get("what_happened") or ""),
             "actions: " + " | ".join(f.get("actions") or []),
             "frames: " + " | ".join(f.get("frames_seen") or []),
             "on-screen text: " + (" | ".join(f.get("on_screen_text") or []) or "none"),
             "transcript: " + (f.get("transcript") or "no speech"),
             f"format {f.get('format')}, hook {f.get('hook')}, sound {f.get('sound')}, US cues: " + (", ".join(f.get("us_cues")) or "none"),
             "her own structure: " + "; ".join(f"{k}: {dna[k]}" for k in ("situation", "trigger", "central_action", "payoff") if dna.get(k))]
    ff = (f.get("facts_file") or {})
    if ff.get("md"):   # allframes-1113: the full context lives in a file; the card keeps the summary
        parts = parts[:2] + [f"FULL FACTS (open before judging): Shared/holefm-sync/state/reel_facts/{ff['md']} - every distinct frame "
                             f"described with its time; frame sheets: " + ", ".join(ff.get("sheets") or [])] + parts[6:]
    t = "\n".join(parts)
    return t if len(t) <= room else t[:max(0, room - 3)] + "..."


def card_details(codes: list[tuple[str, str]], waiting: int) -> str:
    """facts-1113: Reels with Gemini facts are judged from the facts (no download); the rest are watched as before."""
    with_f = [(c, cl, facts_for(c)) for c, cl in codes]
    if not any(f for _, _, f in with_f):
        return _card_details_watch(codes, waiting)
    ids = ", ".join(judge_ids())
    head = CLUSTER_DEF_CARD + ("Cluster judge (facts-1113; Vincent 2026-11-13: \"judging relies on my claude holebot\"). Gemini watched each Reel and wrote "
            "the FACTS below; YOU judge. Do not download Reels that have facts (download + watch only the ones marked NO FACTS). For EACH "
            "Reel ONE marketing_reel_analysis_save kind source_filter: cluster_fit for EVERY cluster (" + ids + ") from each cluster's "
            "DNA in marketing_clusters: 60+ only when the situation AND the central action match (format, outfit, look or desire alone "
            "never count); cluster_reasons quoting the facts; us_rubric.breakdown language (0-30), cultural_specificity (0-25), "
            "non_primitive_hook (0-20); icp_fit {pass, why} vs ICP-01; positioning_fit {pass, why} vs POS-01; frames = the frames lines "
            "as [{at: 'frame N', seen}]; transcript = [{start: 0, end: 0, text: <the transcript>}] or transcription_status no_speech; "
            "actions; on_screen_text; what_happened. When NO cluster reaches 60, new_pattern {key, premise} is REQUIRED (the save is "
            "refused without it; reuse a key from judge_pattern_keys when it is the same structure). " + KEEP_GOING + "\n")
    try:   # merge-1113: check for a similar cluster before naming a new one; merge duplicates
        _st = cluster_state()
        _lines = []
        for _c in clusters():
            _d = _c.get("dna") or {}
            _k = (_st["discovered"].get(_c["id"]) or {}).get("key") or ""
            _lines.append(f"{_c['id']} {(_k or _c.get('label') or '')[:40]}: " + (str(_d.get("situation") or _c.get("pattern") or "")[:90]
                          + (" / " + str(_d.get("central_action"))[:70] if _d.get("central_action") else "")))
        head += ("LIVE CLUSTERS (check before naming a new pattern; same situation + central action = reuse that key, never a new "
                 "one):\n" + "\n".join(_lines[:30]) + "\nTwo listed clusters that are the same structure: put CLUSTER_MERGE <from> "
                 "<into> <why> on a line of your wake-ack note (C2 / C5 are never merged away).\n")
    except Exception:  # noqa: BLE001
        pass
    tail = f"\nWaiting in the queue: {waiting} (clear them all). request_id grok-analyst-src-<shortcode>. Person picks: hook_structure with their DNA (R-PERSON-PICK)."
    room = CARD_MAX - len(head) - len(tail)
    per = max(300, room // max(1, len(with_f)))
    body = "\n".join(_facts_text(c, f, per) if f else f"ig:{c} NO FACTS: download (marketing_reel_media_link) and watch it" for c, _, f in with_f)
    return (head + body[:room] + tail)[:CARD_MAX]


def _card_details_watch(codes: list[tuple[str, str]], waiting: int) -> str:
    ids = ", ".join(judge_ids())
    arch = sorted(cluster_state()["archived"])
    if arch:   # v209: the connector's save check may still list them until its next restart
        ids += " (archived, not judged: " + ", ".join(arch) + "; if the save still asks for them, score them 0)"
    return (CLUSTER_DEF_CARD + "v201 source read (Vincent 2026-10-26: the Grok Analyst watches the Reels; no other model). For EACH Reel:"
            " marketing_reel_media_link content_id, download the 15-minute link, WATCH it (frames + listen), then ONE"
            " marketing_reel_analysis_save kind source_filter with: cluster_fit for EVERY cluster (" + ids + "; definitions"
            " in marketing_clusters + marketing_source_filter_queue judge_clusters), cluster_reasons quoting what you saw"
            "/heard with times, us_rubric.breakdown language (0-30), cultural_specificity (0-25), non_primitive_hook (0-20)"
            " (no look, no persona, no penalties), icp_fit {pass, why} vs ICP-01, positioning_fit {pass, why} vs POS-01"
            " (no She is NOT check), frames [{at, seen}], transcript [{start,end,text}] or transcription_status no_speech,"
            " actions, on_screen_text, what_happened; if NO cluster reaches 60 and you see a repeating premise, new_pattern"
            " {key, premise} (reuse a key from judge_pattern_keys when it is the same premise). The server decides:"
            " pass = ICP + positioning + US >= 60 + fit >= 60 in the best cluster (rerouted there). " + KEEP_GOING + "\n"
            + "\n".join(f"- ig:{c} (queued under {cl})" for c, cl in codes)
            + f"\nWaiting in the queue: {waiting} (clear them all). request_id grok-analyst-src-<shortcode>."
            + "\nReels Vincent or Elle sent (queue rows with person_pick) are already in their cluster: the save needs hook_structure with their Reel DNA, and your scores cannot fail them (R-PERSON-PICK).")


def _batch_done(c: str, recs: dict, q_now: dict) -> bool:
    st = (q_now.get(c) or {}).get("status")
    if st == "accepted" and (q_now.get(c) or {}).get("person_pick"):   # R-PERSON-PICK: done when its Reel DNA is in
        return bool((recs.get(c) or {}).get("dna")) and not needs_read(recs.get(c))
    return ((not needs_read(recs.get(c)) and not _stale(recs.get(c), q_now.get(c) or {}))
            or (st == "accepted" and not (q_now.get(c) or {}).get("recheck")) or st in ("expired", "unavailable")
            or (st == "rejected" and not (recs.get(c) or {}).get("rejudge")))


def card_counts(codes: list[str], queue: dict | None = None, store: dict | None = None) -> dict:
    """v207 (task_v207): live batch-card counts from the queue (never frozen at creation). to_read = this batch's Reels
    still without a full read; waiting = every other Reel the Analyst still has to read = unreviewed (pending /
    recommended without a full Grok read) + re-checks (rejected Reels flagged rejudge after a cluster change)."""
    q = queue if queue is not None else _read(QUEUE, {})
    d = store if store is not None else load()
    q_now = {str(i.get("content_id")).split(":")[-1]: i for i in (q.get("items") or []) if isinstance(i, dict)}
    rest = [i for i in todo(queue=q, store=d) if str(i.get("content_id")).split(":")[-1] not in set(codes)]
    unrev = sum(1 for i in rest if i.get("status") in ("pending", "recommended"))
    done = [c for c in codes if _batch_done(c, d["records"], q_now)]
    return {"to_read": len(codes) - len(done), "done": done, "waiting": len(rest), "unreviewed": unrev,
            "rechecks": len(rest) - unrev}


def refresh_card(task_id: str | None = None, force: bool = False, log=print) -> dict:
    """v207: rewrite the Analyst batch card's title counts + 'Waiting after this batch' line from the live queue (called
    after every queue write). Open card only unless force (display fix of a closed card); status / owner untouched.
    Never writes state/source_video_fit.json (the reels-source-reads path unit watches it)."""
    meta = load().get("analyst_cards") or {}
    known = [meta.get("open") or {}] + list(reversed(meta.get("history") or []))
    card = next((c for c in known if c.get("task_id") and (task_id is None or c["task_id"] == task_id)), None)
    if not card or (task_id is None and not meta.get("open")):
        return {"card": None}
    WP = _wp()
    task = (WP.view(task_id=card["task_id"], include_all=True).get("task") or {})
    if not task or (task.get("status") in ("done", "dropped") and not force):
        return {"card": card["task_id"], "status": task.get("status"), "refreshed": False}
    n = card_counts(card["codes"])
    title = CARD_TITLE.format(n=n["to_read"], waiting=n["waiting"], unreviewed=n["unreviewed"], rechecks=n["rechecks"])
    details = str(task.get("details") or "")
    details = _CODE_LINE.sub(lambda m: m.group(0).replace(" [read]", "") + (" [read]" if m.group(1) in n["done"] else ""), details)
    line = (f"\nWaiting after this batch (live {_ict()}): {n['waiting']} = {n['unreviewed']} never read + {n['rechecks']}"
            " rejected Reels flagged for a re-check after a cluster change. request_id")
    details = _WAIT_LINE.sub(lambda m: line, details, count=1)
    out = {"card": card["task_id"], "status": task.get("status"), **{k: v for k, v in n.items() if k != "done"}}
    old_title = task.get("title")
    if title == old_title and _WAIT_LINE.sub("", details) == _WAIT_LINE.sub("", str(task.get("details") or "")):
        return {**out, "refreshed": False}
    patch = {"title": title} if title != old_title else {}
    if details != task.get("details"):
        patch["details"] = details[:7900]
    for attempt in range(3):
        try:
            rev = WP.view(include_all=True)["revision"]
            WP.apply("update", task_id=card["task_id"], patch=patch, expected_revision=rev,
                     request_id=f"v207-counts-{card['task_id']}-{int(time.time())}"[:120],
                     reason="v207: live batch counts from the source filter queue (server refresh, no ownership/status change)")
            return {**out, "refreshed": True, "title": title, "was": old_title}
        except Exception as exc:
            if "revision" in str(exc).lower() and attempt < 2:
                continue
            log(f"could not refresh {card['task_id']}: {exc}")
            return {**out, "refreshed": False, "error": str(exc)[:200]}


def _wp():
    import work_planning as WP
    return WP


def _card_status(task_id: str) -> str | None:
    try:
        return (_wp().view(task_id=task_id, include_all=True).get("task") or {}).get("status")
    except Exception:
        return None


def _close_card(task_id: str, evidence: str, log=print) -> None:
    WP = _wp()
    for attempt in range(3):
        try:
            rev = WP.view(include_all=True)["revision"]
            WP.apply("status", task_id=task_id, patch={"status": "done", "done_evidence": evidence[:7900]},
                     expected_revision=rev, request_id=f"v201-close-{task_id}-{int(time.time())}"[:120],
                     reason="v201: every Reel in this batch has a full Grok Analyst read (server check)")
            return
        except Exception as exc:
            if "revision" in str(exc).lower() and attempt < 2:
                continue
            log(f"could not close {task_id}: {exc}")
            return


def _age_h(iso) -> float:
    try:
        return (time.time() - datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()) / 3600
    except (TypeError, ValueError):
        return 0.0


def _roll_card(task_id: str, done: list, unread: list, log=print) -> bool:
    """sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"): a batch card still unfinished ROLLOVER_H hours after it opened is
    cancelled with the reason; its unread Reels stay in the queue in allocation order and the next card opens at once, so new
    Production re-reads never wait behind an old card."""
    WP = _wp()
    ev = (f"{_ict()}: rolled over after {ROLLOVER_H} h with {len(done)} of {len(done) + len(unread)} Reels read"
          + (" (" + ", ".join("ig:" + c for c in done) + ")" if done else "")
          + ". Unread: " + ", ".join("ig:" + c for c in unread) + ". They wait in the source queue in allocation order"
          " (Production clusters first); the next card opens now. Server rollover (sourcing-fix-1107).")
    for attempt in range(3):
        try:
            rev = WP.view(include_all=True)["revision"]
            WP.apply("status", task_id=task_id, patch={"status": "cancelled", "done_evidence": ev[:7900]}, expected_revision=rev,
                     request_id=f"sfix-roll-{task_id}-{int(time.time())}"[:120],
                     reason="sourcing-fix-1107: Analyst source batch card rolled over after 24 h (server)")
            log(f"rolled over {task_id}")
            return True
        except Exception as exc:
            if "revision" in str(exc).lower() and attempt < 2:
                continue
            log(f"could not roll over {task_id}: {exc}")
            return False
    return False


FACTS_PER_RUN = 8   # facts-cap-1128


def _need_facts(codes: list, _RL) -> list:
    """facts-cap-1128: waiting codes (review order kept) with a v3 label and no facts file on disk yet."""
    try:
        labels = _RL.load()["labels"]
    except Exception:  # noqa: BLE001
        return list(codes)
    out = []
    for c in codes:
        lab = labels.get(c) or {}
        if lab.get("v") != _RL.LABEL_V or not lab.get("facts"):
            continue
        md = (lab.get("facts_file") or {}).get("md")
        if md and (_RL.FACTS_DIR / md).is_file():
            continue
        out.append(c)
    return out


def cards(log=print, dry: bool = False) -> dict:
    """Keep exactly one open Analyst batch card while Reels wait."""
    import reel_observation as RO
    d = load()
    meta = d.get("analyst_cards") or {}
    open_c = meta.get("open")
    recs = d["records"]
    items = todo(store=d)
    try:   # allframes-1113: facts files only for Reels still waiting (keeps HoleBot's copy small)
        import reel_labels as _RL
        _RL.clean_facts({str(i.get("content_id")).split(":")[-1] for i in items})
        # facts-cap-1128 (Coder): back-fill in review order, FACTS_PER_RUN a run. Uncapped, ~90 missing facts (1 ffmpeg pass
        # each, ~1 min under load) ran past the 50 min unit limit, so the card step below never ran and the Analyst got
        # its top Reels with no transcript.
        _RL.ensure_facts(_need_facts([str(i.get("content_id")).split(":")[-1] for i in items], _RL)[:FACTS_PER_RUN],
                         log=log)   # factsfill-1125
    except Exception:  # noqa: BLE001
        pass
    if open_c:
        st = _card_status(open_c["task_id"])
        q_now = {str(i.get("content_id")).split(":")[-1]: i for i in (_read(QUEUE, {}).get("items") or [])}
        done = [c for c in open_c["codes"] if _batch_done(c, recs, q_now)]   # v207: + unavailable
        stale = _age_h(open_c.get("opened_at")) >= ROLLOVER_H and len(done) < len(open_c["codes"])   # sourcing-fix-1107
        if stale and st not in ("done", "dropped", "cancelled", None) and not dry:
            if not _roll_card(open_c["task_id"], done, [c for c in open_c["codes"] if c not in done], log=log):
                return {"open": open_c["task_id"], "read": len(done), "of": len(open_c["codes"]), "waiting": len(items),
                        "rollover_failed": True}
        if st in ("done", "dropped", "cancelled", None) or len(done) == len(open_c["codes"]) or stale:
            if st not in ("done", "dropped", "cancelled", None) and not dry and not stale:
                _close_card(open_c["task_id"], f"{_ict()}: all {len(done)} Reels in this batch have a full Grok Analyst read "
                            "(server check): " + ", ".join("ig:" + c for c in done), log=log)
            meta.setdefault("history", []).append({**open_c, "closed_at": _now(), "read": len(done),
                                                   **({"rolled_over": True} if stale else {})})
            meta["history"] = meta["history"][-50:]
            open_c = None
        else:
            try:   # v207: live counts on the open card
                refresh_card(log=log)
            except Exception as exc:
                log(f"card refresh failed: {exc}")
            return {"open": open_c["task_id"], "read": len(done), "of": len(open_c["codes"]), "waiting": len(items)}
    _f = lambda i: facts_for(str(i["content_id"]).split(":")[-1]) is not None   # noqa: E731  facts-1113: Reels with facts first
    ready = sorted([i for i in items if RO.find_media(i["content_id"]) is not None or _f(i)], key=lambda i: not _f(i))[:BATCH]
    if not ready:
        meta["open"] = None
        if not dry:
            with _StoreLock():
                dd = load(); dd["analyst_cards"] = meta; _write(dd)
        return {"open": None, "waiting": len(items), "on_disk": 0}
    codes = [(str(i["content_id"]).split(":")[-1], str(i.get("cluster") or "?")) for i in ready]
    if dry:
        return {"would_open": [c for c, _ in codes], "waiting": len(items)}
    n = card_counts([c for c, _ in codes], store=d)
    task = RO._analyst_card(CARD_TITLE.format(n=len(codes), waiting=n["waiting"], unreviewed=n["unreviewed"], rechecks=n["rechecks"]),
                            card_details(codes, n["waiting"]),
                            f"v201-src-{time.strftime('%Y%m%d%H%M')}-{codes[0][0]}")
    meta["open"] = {"task_id": task, "codes": [c for c, _ in codes], "opened_at": _now()}
    with _StoreLock():
        dd = load(); dd["analyst_cards"] = meta; _write(dd)
    log(f"Analyst card {task}: {len(codes)} Reels")
    return {"open": task, "read": 0, "of": len(codes), "waiting": len(items)}


# ---------------------------------------------------------------- G: cluster discovery and merging

def _board_note(title: str, details: str, request_id: str, log=print) -> str | None:
    try:
        WP = _wp()
        rev = WP.view(include_all=True)["revision"]
        r = WP.apply("create", patch={"kind": "custom", "owner": "strategist", "title": title[:200], "details": details[:2000],
                                      "links": {}},
                     expected_revision=rev, request_id=request_id[:120],
                     reason="v201 G: cluster create/merge (Vincent 2026-10-26 18:36 CDT: new clusters go live automatically)")
        return r["task"]["id"]
    except Exception as exc:
        log(f"board note failed: {exc}")
        return None


NEAR_EXPIRY = 75   # fixall-1113: days; Reels this old are read first (211 expired unread at 90)
JOIN = 0.6


def _join_key(key: str, groups: dict) -> str:
    """fixall-1113: a pattern key joins an existing group when most of its words are the same (keys never matched unless identical).
    upbank-1125: words come from cluster_merge.words (any separator, lower case, one stop list); the Analyst's keys use spaces, so
    split("_") never joined them (0 joins MEASURED Nov 25)."""
    try:
        from cluster_merge import words as _words
    except Exception:  # noqa: BLE001  (cluster_merge missing or disabled: same rule inline)
        def _words(s):
            return {x for x in re.split(r"[^a-z0-9]+", str(s or "").lower()) if x and x not in
                    {"and", "the", "a", "of", "to", "her", "his", "with", "no", "in", "on", "for", "at"}}
    w = _words(key)
    for k in groups:
        kw = _words(k)
        if w and kw and len(w & kw) / len(w | kw) >= JOIN:
            return k
    return key


def _has_dna(r: dict) -> bool:
    d = r.get("dna") if isinstance(r.get("dna"), dict) else {}
    return bool(str(d.get("situation") or "").strip() and str(d.get("central_action") or "").strip())


def _format_inputs() -> tuple:
    """(Reel labels, the known clusters): the same inputs the label writer's check uses. Tests replace this function."""
    import label_clusters as LC
    import reel_labels as RL
    return RL.load()["labels"], LC.known_clusters()


def _format_check(dry: bool, log=print) -> dict | None:
    """ap1129 TW: the format-level check for the Analyst's own births, switch "format_level" (state/upstream.json, absent = off).
    None = off (or not readable) = discover runs exactly as before. On: the owner's twin answers are read first (format_level.tick)."""
    try:
        import format_level as FL
        if not FL.on():
            return None
    except Exception:  # noqa: BLE001
        return None
    try:
        labels, known = _format_inputs()
    except Exception as exc:  # noqa: BLE001 - inputs not readable: no birth this run (never a birth without the check)
        log(f"discover: format check inputs not readable ({type(exc).__name__}: {str(exc)[:120]}): births wait")
        return {"FL": FL, "broken": True}
    try:
        t = FL.tick(known=known, dry=dry)
        if any(t.get(k) for k in t):
            log(f"discover: twin answers {json.dumps(t, default=str)[:300]}")
    except Exception as exc:  # noqa: BLE001
        log(f"discover: twin tick failed: {type(exc).__name__}: {str(exc)[:120]}")
    return {"FL": FL, "labels": labels, "known": known, "bf": None}


def _format_birth(ctx: dict, key: str, rows: list, handles: set, st: dict, dry: bool, log=print) -> str | None:
    """ap1129 TW: format_level.birth_decision for one Analyst pattern group. -> "same" (recorded as the same as a cluster, no row),
    "twin" (waits for the owner's card, no row) or None (new: today's create goes on)."""
    FL = ctx["FL"]
    if ctx.get("broken"):
        return "twin"
    tkey = "analyst:" + key
    if FL.same_as_of(tkey):
        return "same"
    dna = next((r["dna"] for _, r in rows if _has_dna(r)), {}) or {}
    cand = {"key": key, "dna": {"situation": str(dna.get("situation") or ""), "central_action": str(dna.get("central_action") or "")},
            "codes": [c for c, _ in rows]}
    if ctx["bf"] is None:
        ctx["bf"] = FL.bank_formats(ctx["labels"], [c["id"] for c in ctx["known"]])
    bd = FL.birth_decision(tkey, cand, ctx["known"], ctx["labels"], ctx["bf"], dry=dry,
                           meta={"origin": "analyst", "creators": len(handles)})
    if bd["verdict"] == "twin":
        log(f"discover: WAIT pattern '{key}' ({len(rows)} Reels): possible twin of {bd['twin_of']}, the owner's card decides")
        return "twin"
    if bd["verdict"] != "same":
        return None
    into = str(bd["dup_of"]).upper()
    if not dry and FL.record_same(tkey, into, bd["why"], bd["by"]):
        row = st["discovered"].get(into)
        if isinstance(row, dict):   # the same alias the merge-1113 join keeps (cluster_merge.similar_new reads it)
            row.setdefault("aliases", [])
            if key not in row["aliases"]:
                row["aliases"].append(key)
                _dump(CLUSTERS, st)
        _log_cluster(f"SAME pattern '{key}' -> {into} (ap1129 TW format level, {bd['by']}: {bd['why'][:200]}); {len(rows)} Reels, "
                     "no new cluster")
    log(f"discover: SAME pattern '{key}' -> {into}: {bd['why'][:160]}")
    return "same"


def _vertical_gate(key: str, rows: list, handles: set, dry: bool, log=print) -> str | None:
    """BIRTHGATE (Vincent Nov 29-30): the same birth gate as the label writer (core/verticals.birth). None = off or born (the lines
    below run as before); "join" / "watching" = no cluster; "error" = the gate cannot be read while it is on: nothing is born."""
    try:
        import verticals as _VT
    except ImportError:
        return None
    try:
        if _VT.mode() is None:
            return None
        vb = _VT.birth(key, [c for c, _ in rows], sorted(handles), _VT.labels(), _VT.inputs(), dry=True, origin="analyst")
    except Exception as exc:  # noqa: BLE001
        log(f"discover: vertical gate unreadable ({type(exc).__name__}): pattern '{key}' waits, nothing is born")
        return "error"
    if vb["verdict"] == "born":
        return None
    if not dry:
        new = _VT.record_many([(key, vb, len(rows), len(handles), "analyst")], state_dir=Path(CLUSTERS).parent)   # A4
        if new:
            _log_cluster(f"JOIN pattern '{key}' -> vertical {vb['vertical']} (BIRTHGATE: {vb['why'][:160]}); no new cluster")
    log(f"discover: {vb['verdict'].upper()} pattern '{key}': {vb['why'][:160]}")
    return vb["verdict"]


def discover(log=print, dry: bool = False) -> list[dict]:
    """No-fit Reels (no cluster >= 60, full Grok read) that share the Analyst's pattern key, from 3+ Reels and 2+
    creators, become a new live cluster (NC1, NC2 ...) in the judge's list. The no-fit Reels are re-judged."""
    d = load()
    q = {str(i.get("content_id")).split(":")[-1]: i for i in (_read(QUEUE, {}).get("items") or [])}
    groups = {}
    for code, r in d["records"].items():
        if not is_grok(r) or not r.get("complete") or not (r.get("new_pattern") or {}).get("key"):
            continue
        fits = [v for k, v in (r.get("fits") or {}).items() if k in (r.get("judged_against") or [])]
        if fits and max(fits) >= FIT_MIN:
            continue
        if not _has_dna(r):   # clusterdef-1115: a Reel without its DNA (situation + central_action) never seeds a cluster
            continue
        groups.setdefault(_join_key(r["new_pattern"]["key"], groups), []).append((code, r))   # fixall-1113: close keys join
    st = cluster_state()
    known = {c.get("key") for c in st["discovered"].values()}
    made = []
    try:   # upstream-1126: one birth bar for both cluster writers (R-CLUSTER-BIRTH once live)
        import upstream_switches as _US
        min_r, min_h = _US.birth_bar((DISCOVER_MIN_REELS, DISCOVER_MIN_HANDLES))
    except Exception:  # noqa: BLE001
        min_r, min_h = DISCOVER_MIN_REELS, DISCOVER_MIN_HANDLES
    _fmt = _format_check(dry, log)   # ap1129 TW: None = switch off = every line below runs as before
    for key, rows in groups.items():
        handles = {str((q.get(c) or {}).get("handle") or "").lower() for c, _ in rows} - {""}
        if key in known or len(rows) < min_r or len(handles) < min_h:
            continue
        _exact = [(c, r) for c, r in rows if r["new_pattern"]["key"] == key]   # upbank-1125: a group made only by the wider join is
        _eh = {str((q.get(c) or {}).get("handle") or "").lower() for c, _ in _exact} - {""}   # never born here (birth moves to the gate)
        if len(_exact) < min_r or len(_eh) < min_h:
            log(f"discover: HOLD joined pattern '{key}' ({len(rows)} Reels, {len(handles)} creators): joined keys wait for the bank gate")
            continue
        rows, handles = _exact, _eh
        if _vertical_gate(key, rows, handles, dry, log) is not None:   # BIRTHGATE: joined a vertical / watching / gate unreadable
            known.add(key)
            continue
        try:   # merge-1113: never a second cluster for the same structure
            import cluster_merge as _CM
            _sim = _CM.similar_new(key, st)
        except Exception:  # noqa: BLE001
            _sim = None
        if _sim:
            st["discovered"][_sim].setdefault("aliases", [])
            if key not in st["discovered"][_sim]["aliases"]:
                st["discovered"][_sim]["aliases"].append(key)
            if not dry:
                _dump(CLUSTERS, st)
                _log_cluster(f"JOIN pattern '{key}' -> {_sim} (merge-1113: same structure as a live new cluster; {len(rows)} Reels)")
            known.add(key)
            continue
        if _fmt is not None:   # ap1129 TW: the same duplicate check the label writer runs (format_level.birth_decision)
            bd = _format_birth(_fmt, key, rows, handles, st, dry, log)
            if bd is not None:
                known.add(key)
                continue
        n = 1 + max([int(x[2:]) for x in st["discovered"] if x[2:].isdigit()] or [0])
        cid = f"NC{n}"
        labels = [r["new_pattern"].get("label") for _, r in rows if r["new_pattern"].get("label")]
        prem = max((r["new_pattern"].get("premise") or "" for _, r in rows), key=len)
        c = {"id": cid, "key": key, "name": (max(set(labels), key=labels.count) if labels else key)[:80], "premise": prem,
             "examples": [{"code": code, "handle": (q.get(code) or {}).get("handle"), "what_happened": r.get("what_happened")}
                          for code, r in rows][:12],
             "dna": dict(next(r["dna"] for _, r in rows if _has_dna(r))),   # clusterdef-1115: the cluster keeps its DNA
             "live": True, "created_at": _now(), "origin": "auto-discovered from Grok Analyst reads (task_v201 G)",
             "evidence": f"{len(rows)} Reels from {len(handles)} creators fit no cluster at {FIT_MIN}+ and share pattern '{key}'"}
        made.append(c)
        if dry:
            continue
        st["discovered"][cid] = c
        _dump(CLUSTERS, st)
        _log_cluster(f"CREATE {cid} '{c['name']}': {c['evidence']}; examples " + ", ".join("ig:" + x["code"] for x in c["examples"]))
        c["card"] = _board_note(f"New cluster {cid} live: {c['name']}", f"{c['evidence']}.\nPremise: {prem}\nExamples: "
                                + ", ".join("ig:" + x["code"] for x in c["examples"]) + "\nLog: state/source_clusters.log. "
                                "Live in the source judge at once (Vincent 2026-10-26 18:36 CDT). Its no-fit Reels are re-judged.",
                                f"v201-cluster-{cid}", log=log)
        st["discovered"][cid]["card"] = c["card"]
        _dump(CLUSTERS, st)
        _dna = c["dna"]   # clusterdef-1115 (was: first row with a situation, else a premise-only stub)
        catalog_row(cid, dna=_dna, log=log)
        _flag_rejudge(lambda r: _recheck_ok(r) and ((r.get("new_pattern") or {}).get("key") == key or _nofit(r)), log=log)
    return made


def catalog_row(cid: str, dna: dict | None = None, log=print) -> dict | None:
    """v208 (task_v208, Vincent 2026-10-26 18:36 CDT: new clusters go live automatically): a discovered cluster also
    becomes a Strategy Clusters catalog row (state/cluster_intelligence custom_clusters, the same create_cluster path
    and shape as NC1), so marketing_cluster_reel_add / marketing_cluster_edit_context find it. Idempotent: an existing
    row (catalog or a Test's) is never touched."""
    import cluster_intelligence as CI
    c = cluster_state()["discovered"].get(cid)
    if not c:
        return None
    have = {str(x.get("id")).upper() for x in CI.dataset().get("clusters") or [] if isinstance(x, dict)}
    if cid.upper() in have:
        return None
    prem = c.get("premise") or c.get("key") or ""
    row = {"id": cid, "label": c.get("name") or c.get("key") or cid, "fit_grade": "Transferable fit",
           "evidence_level": "UNPROVEN (performance unverified)", "original_pattern": prem,
           "dna": dna or {"hook": "", "situation": prem, "trigger": "", "central_action": "", "viewer_question": "",
                          "payoff": ""},
           "position_translation": f"DISCOVERED (source judge origin=discovered): preserve {prem[:1].lower() + prem[1:]}",
           "guardrail": "", "example_content_ids": []}
    try:
        CI.create_cluster(row)
    except ValueError as exc:   # id taken meanwhile
        log(f"catalog row {cid} not created: {exc}")
        return None
    _log_cluster(f"CATALOG {cid} '{row['label']}': Strategy Clusters catalog row saved (task_v208; marketing_cluster_reel_add can use it)")
    log(f"catalog row {cid} saved")
    return row


def _recheck_ok(r: dict) -> bool:
    """v208: only a reject that passed ICP, positioning and US 75+ and failed only on best-cluster fit < 60 is worth a
    re-check when a new cluster appears (an ICP / positioning / US fail stays a fail in any cluster)."""
    import source_supply as SS
    us = (r.get("us") or {}).get("score") if isinstance(r.get("us"), dict) else None
    # inventory-1119 (R-SOURCE-INVENTORY; Vincent Nov 19 "we are not rejecting positioning any more ... the cluster bank is for
    # other models too"): an ICP / positioning miss is the active model's, never a reject. Only the market read (US) decides.
    return (is_grok(r) and bool(r.get("complete")) and us is not None and us >= int(SS.DEFAULTS["us_fit_min"]))


def clear_wrong_rechecks(dry: bool = False, log=print) -> list[str]:
    """v208: drop the rejudge flag from Reels that do not meet _recheck_ok (+ no-fit). Returns the cleared codes."""
    out = []
    with _StoreLock():
        d = load()
        for code, r in d["records"].items():
            if r.get("rejudge") and not (_recheck_ok(r) and _nofit(r)):
                out.append(code)
                if not dry:
                    r.pop("rejudge", None)
                    r["rejudge_cleared"] = {"at": _now(), "why": "inventory-1119: US under 60 (a market miss), not only cluster fit"}
        if out and not dry:
            _write(d)
    log(f"{len(out)} re-check flags {'would be ' if dry else ''}cleared")
    return out


def _nofit(r: dict) -> bool:
    fits = [v for k, v in (r.get("fits") or {}).items() if k in (r.get("judged_against") or [])]
    return bool(fits) and max(fits) < FIT_MIN


def _flag_rejudge(pred, log=print) -> int:
    n = 0
    with _StoreLock():
        d = load()
        for code, r in d["records"].items():
            if is_grok(r) and pred(r):
                r["rejudge"] = True
                n += 1
        _write(d)
    log(f"{n} Reels flagged for a Grok re-judge")
    return n


def merges(log=print, dry: bool = False) -> list[dict]:
    """Two clusters whose Reels score 60+ in both (4+ shared Reels and 60%+ of each cluster's 60+ Reels): the one
    with fewer 60+ Reels merges into the other. Never a cluster a Test uses or a Production source cluster."""
    d = load()
    ids = judge_ids()
    prot = protected()
    hi = {i: set() for i in ids}
    for code, r in d["records"].items():
        if not is_grok(r) or not r.get("complete"):
            continue
        for k, v in (r.get("fits") or {}).items():
            if k in hi and v >= FIT_MIN:
                hi[k].add(code)
    out = []
    st = cluster_state()
    gone = set()
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in gone or b in gone or a in prot or b in prot:
                continue
            shared = hi[a] & hi[b]
            if len(shared) < MERGE_MIN_SHARED or not hi[a] or not hi[b]:
                continue
            if len(shared) / len(hi[a]) < MERGE_MIN_SHARE or len(shared) / len(hi[b]) < MERGE_MIN_SHARE:
                continue
            src, into = (a, b) if len(hi[a]) < len(hi[b]) else (b, a)
            m = {"from": src, "into": into, "at": _now(), "shared": sorted(shared)[:20],
                 "evidence": f"{len(shared)} Reels score {FIT_MIN}+ in both ({len(hi[src])} in {src}, {len(hi[into])} in {into})"}
            out.append(m)
            gone.add(src)
            if dry:
                continue
            st["merged"][src] = {"into": into, "at": m["at"], "evidence": m["evidence"], "shared": m["shared"]}
            _dump(CLUSTERS, st)
            _log_cluster(f"MERGE {src} -> {into}: {m['evidence']}; shared " + ", ".join("ig:" + x for x in m["shared"]))
            st["merged"][src]["card"] = _board_note(f"Clusters merged: {src} into {into}", m["evidence"] + ".\nShared: "
                                                    + ", ".join("ig:" + x for x in m["shared"]) + "\nLog: state/source_clusters.log."
                                                    " Neither cluster is used by a Test. Queue Reels under " + src + " move to " + into + ".",
                                                    f"v201-merge-{src}-{into}", log=log)
            _dump(CLUSTERS, st)
    return out


# ---------------------------------------------------------------- timer entry

CLEAR_EVERY_MIN = 30      # clearq-1113 part 2: a waiting queue re-wakes the Analyst at most every 30 min
CLEAR_NO_PROGRESS = 2     # this many wakes in a row with no new read: stop and wake the Coder
CLEAR_REARM_H = 24        # upbank-1125: a stall stop re-arms itself after this many hours (it stayed stopped from Nov 18 to Nov 25)


def _iso_ts(v) -> float:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _close_old_clear_wakes(keep_key: str | None = None) -> int:
    """clrack-1115: the Analyst works the queue across clear-loop wakes and seldom acks each one, so every earlier one-off stayed
    "woken" and turned the Wake system box red (judge the record, not the ack). When reads moved on since the last wake (or the
    queue is empty), earlier analyst-clear-<n>-<ts> one-offs are marked done in state/wake_oneoff.json; the dispatcher then closes
    them as "left its detector after the wake: work seen". Stall wakes to the Coder are never touched."""
    import sensors_watch as SW
    pat = re.compile(r"^analyst-clear-\d+-\d+$")
    lock = open(SW.STATE / ".wake_oneoff.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = SW._load(SW.ONEOFF, {}) or {}
        n = 0
        for t in d.get("tasks") or []:
            if (isinstance(t, dict) and not t.get("done") and t.get("bot") == "analyst" and pat.match(str(t.get("key") or ""))
                    and t.get("key") != keep_key):
                t["done"], t["done_why"] = True, "clrack-1115: reads moved on since this wake"
                n += 1
        if n:
            SW._save(SW.ONEOFF, d)
        return n
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def clear_loop_note_parts() -> dict:
    import collections
    c = collections.Counter()
    for it in todo():
        st = it.get("status")
        c["re-judge" if st == "rejected" else "person pick" if st == "accepted" and it.get("person_pick")
          else "recheck" if st == "accepted" else "new"] += 1
    return dict(c)


def clear_note(waiting: int) -> str:
    """clrq-1115: fits the 200 characters a one-off keeps; names where the Reels are (status unreviewed, read_waiting)."""
    try:
        parts = ", ".join(f"{v} {k}" for k, v in sorted(clear_loop_note_parts().items(), key=lambda x: -x[1]))
    except Exception:  # noqa: BLE001
        parts = ""
    note = (f"Clear the source queue: {waiting} Reels wait for a read ({parts}). marketing_source_filter_queue status=unreviewed"
            " lists them (read_waiting). Save one read each; keep going.")
    hint = " Transcript: reel_facts/<code>.md"   # factsfill-1125: the transcript lives there (no ASR on HoleBot)
    for n in (note + hint, note.replace(f" ({parts})", "") + hint, note):
        if len(n) <= 200:
            return n
    return note.replace(f" ({parts})", "")


def batch_mode() -> bool:
    """upbank-1125 Task 2.6: R-BATCH-READERS (switch batch_readers in state/upstream.json): the weekly pattern batch reads the Reels; the
    15-Reel cards and name-key cluster births stop; this loop serves the Reels a person picked (R-PERSON-PICK) only."""
    try:
        import upstream_switches as US
        return US.on("batch_readers")
    except Exception:  # noqa: BLE001
        return False


def _loop_items() -> list:
    items = todo()
    if batch_mode():
        import source_supply as SS
        picks = SS.person_picks()
        items = [i for i in items if str(i.get("content_id") or "").split(":")[-1] in picks]
    return items


def pick_note(items: list) -> str:
    codes = [str(i.get("content_id") or "").split(":")[-1] for i in items]
    note = f"Read the {len(codes)} Reel(s) Vincent or Elle picked (R-PERSON-PICK): " + ", ".join("ig:" + c for c in codes[:8])
    return (note + ". One read each (marketing_reel_analysis_save).")[:200]


def clear_loop(dry: bool = False, log=print, now: float | None = None, wake=None) -> dict:
    """clearq-1113 part 2: while Reels wait, keep the Analyst going. One one-off wake per CLEAR_EVERY_MIN, only after progress since
    the last one (new reads); CLEAR_NO_PROGRESS wakes without a read stop the loop and wake the Coder (a broken tool, not a lazy bot)."""
    import time as _t
    now = now or _t.time()
    _loop = _loop_items()   # upbank-1125 Task 2.6: batch mode = person picks only
    waiting = len(_loop)
    d = load()
    st = d.get("clear_loop") or {}
    _done = [r for r in d["records"].values() if is_grok(r) and r.get("complete")]
    reads = len(_done)
    # stallfix-1115: a re-judge overwrites a record that was already complete, so the count stays flat while the Analyst works
    # (Nov 15 04:33: 143 reads that hour, false stall). A newer judged_at also counts as progress.
    last = max((str(r.get("judged_at") or "") for r in _done), default="")
    out = {"waiting": waiting, "reads": reads}
    if waiting:   # upbank-1125: "readable" = has Gemini facts; nothing readable (labels down) wakes nobody and is never a stall
        try:
            _items = _loop
            readable = sum(1 for it in _items if facts_for(str(it.get("content_id") or "").split(":")[-1]) is not None)
        except Exception:  # noqa: BLE001
            readable = waiting
        out["readable"] = readable
        if not readable:
            return {**out, "no_facts": True}
    if not waiting:
        if not dry:
            try:
                _close_old_clear_wakes()   # clrack-1115
            except Exception:  # noqa: BLE001
                pass
        if st and not dry:
            with _StoreLock():
                dd = load(); dd["clear_loop"] = {"done_at": _now(), "reads": reads}; _write(dd)
        return {**out, "idle": True}
    rearmed = False
    if st.get("stopped"):
        # upbank-1125: re-arm once CLEAR_REARM_H after the stop (and never twice inside CLEAR_REARM_H); the first wake is "fresh"
        if (now - _iso_ts(st["stopped"]) < CLEAR_REARM_H * 3600
                or now - _iso_ts(st.get("rearmed_at")) < CLEAR_REARM_H * 3600):
            return {**out, "stopped": st["stopped"]}
        st = {k: v for k, v in st.items() if k not in ("stopped", "stalls")}
        st.update({"fresh": True, "at_ts": 0, "rearmed_at": _now()})
        rearmed = True
        if not dry:
            with _StoreLock():
                dd = load(); dd["clear_loop"] = dict(st); _write(dd)
        log(f"clear_loop: re-armed {CLEAR_REARM_H} h after the stall stop")
    if not rearmed and now - float(st.get("at_ts") or 0) < CLEAR_EVERY_MIN * 60:
        return {**out, "wait": True}
    moved = reads > int(st.get("reads") or 0) or (bool(st.get("last")) and last > str(st.get("last")))
    stalls = ((int(st.get("stalls") or 0) + 1) if (st.get("at_ts") and not st.get("fresh") and not moved)
              else 0)   # loopfix-1114: in a row (a read resets it); "fresh" = first wake after a pause never counts
    if rearmed:
        out["rearmed"] = True
    if wake is None:
        import sensors_watch as SW
        wake = SW.oneoff
    n = int(st.get("n") or 0) + 1
    if stalls >= CLEAR_NO_PROGRESS:
        note = (f"The Analyst was woken {stalls} times to clear the source queue ({waiting} Reels waiting) and saved no read. Check its "
                "tools (marketing_source_filter_queue, marketing_reel_analysis_save) and its last wake errors. clearq-1113")
        if not dry:
            wake(f"analyst-clear-stall-{int(now)}", "coder", "source queue", "", note, False)
            with _StoreLock():
                dd = load(); dd["clear_loop"] = {**st, "stopped": _now(), "stalls": stalls}; _write(dd)
        return {**out, "stalled": stalls}
    if not dry and st.get("at_ts") and moved:
        try:
            _close_old_clear_wakes()   # clrack-1115: progress since the last wake closes the earlier ones
        except Exception:  # noqa: BLE001
            pass
    if not dry:
        wake(f"analyst-clear-{n}-{int(now)}", "analyst", "source queue", "", pick_note(_loop) if batch_mode() else clear_note(waiting), False)   # clrq-1115
        with _StoreLock():
            dd = load(); dd["clear_loop"] = {"n": n, "at_ts": now, "at": _now(), "reads": reads, "last": last, "stalls": stalls,
                                             **({"rearmed_at": st["rearmed_at"]} if st.get("rearmed_at") else {})}; _write(dd)
    return {**out, "woke": n, "stalls": stalls}


def run(limit: int = 6, dry: bool = False, log=print, **_ignored) -> dict:
    try:   # merge-1113: the Analyst's CLUSTER_MERGE lines, each once
        import cluster_merge as _CM
        _m = _CM.from_acks(dry=dry, log=log)
        if _m["applied"] or _m["refused"]:
            log(f"cluster merges from the Analyst: {_m}")
    except Exception as _exc:  # noqa: BLE001
        log(f"cluster merge acks failed: {type(_exc).__name__}")
    return _run_core(limit=limit, dry=dry, log=log)


def _run_core(limit: int = 6, dry: bool = False, log=print, **_ignored) -> dict:
    try:   # clearq-1113 part 2
        _c = clear_loop(dry=dry, log=log)
        if _c.get("woke") or _c.get("stalled"):
            log(f"clear loop: {_c}")
    except Exception as _exc:  # noqa: BLE001
        log(f"clear loop failed: {type(_exc).__name__}: {str(_exc)[:160]}")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("another source_video_fit run is active; skipping")
            return {"skipped": True}
        items = todo()
        out = {"waiting": len(items)}
        batch = batch_mode()   # upbank-1125 Task 2.6: the weekly pattern batch reads; no 15-Reel cards, no name-key births
        if dry:
            out["next"] = [i["content_id"] for i in items[:BATCH]]
            out["cards"] = {"skipped": "batch mode (R-BATCH-READERS)"} if batch else cards(log=log, dry=True)
            out["discover"] = [] if batch else discover(log=log, dry=True)
            out["merge"] = merges(log=log, dry=True)
            return out
        out["downloaded"] = _download_some(items, log=log)
        out["discover"] = [] if batch else [c["id"] for c in discover(log=log)]
        out["catalog"] = [cid for cid, c in cluster_state()["discovered"].items()
                          if c.get("live") and cid not in cluster_state()["merged"] and catalog_row(cid, log=log)]
        out["merge"] = [f"{m['from']}->{m['into']}" for m in merges(log=log)]
        out["cards"] = {"skipped": "batch mode (R-BATCH-READERS)"} if batch else cards(log=log)
        return out


def status() -> dict:
    d = load()
    recs = d["records"].values()
    grok = [r for r in recs if is_grok(r)]
    return {"records": len(d["records"]), "grok": len(grok), "grok_complete": sum(1 for r in grok if r.get("complete")),
            "awaiting_analyst": sum(1 for r in recs if r.get("status") == "awaiting_analyst"),
            "superseded_kept": sum(1 for r in recs if r.get("superseded")),
            "waiting": len(todo()), "judge_clusters": judge_ids(), "cards": d.get("analyst_cards", {}).get("open")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--migrate", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--shard", help="v199 backlog compatibility: no reads here any more (the Grok Analyst reads)")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--code")
    ap.add_argument("--rejected-only", action="store_true")
    a = ap.parse_args(argv)
    if a.shard:   # v199-backlog shards: the judge moved to the Grok Analyst (task_v201); nothing to watch here
        print(json.dumps({"watched": 0, "note": "v201: source Reels are watched by the Grok Analyst"}))
        return 0
    if a.migrate:
        print(json.dumps(migrate(), indent=1))
        return 0
    if a.status:
        print(json.dumps(status(), indent=1))
        return 0
    print(json.dumps(run(limit=a.limit, dry=a.dry), indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
