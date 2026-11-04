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
BATCH = 10                      # Reels per Analyst card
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
            out.append({"id": cid, "label": c.get("name"), "pattern": c.get("premise"), "dna": {}, "guardrail": None,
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
                   queue_cluster: str | None = None, duration=None) -> dict:
    """Store the Grok Analyst's read as the Reel's fit record (the only reader since v201)."""
    ids = judge_ids()
    fits = {str(k).upper(): int(v) for k, v in (fits or {}).items()}
    scored = {k: v for k, v in fits.items() if k in ids}
    best = max(scored, key=lambda k: scored[k]) if scored else None
    complete = (all(i in fits for i in ids) and us.get("score") is not None
                and isinstance((icp or {}).get("pass"), bool) and isinstance((positioning or {}).get("pass"), bool))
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
               "what_happened": str(what_happened or "")[:500], "actions": list(actions or [])[:16],
               "on_screen_text": list(on_screen_text or [])[:10], "reasons": list(reasons or [])[:16],
               "transcript": list(transcript or [])[:80],
               "fit_basis": "video watched by the Grok Analyst: dialogue + on-screen actions + on-screen text "
                            "(creator, views, age: zero weight)",
               "evidence_basis": "video: frames+transcript (grok analyst)",
               "media": {"video": True, "frames": int(frames or 0), "transcription_status": transcription_status,
                         "duration_seconds": duration},
               "superseded": sup[-3:]}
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
    return not (is_grok(rec) and rec.get("complete") and not rec.get("rejudge"))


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
        elif not (st == "rejected" and (r or {}).get("rejudge")):
            continue
        age = age_days(it, now)
        if age is None or age > MAX_AGE_DAYS:
            continue
        pr = it.get("priority") if "priority" in it else it.get("fit")
        out.append((-(pr or 0), age, it))
    return [x[2] for x in sorted(out, key=lambda x: (x[0], x[1]))]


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


def card_details(codes: list[tuple[str, str]], waiting: int) -> str:
    ids = ", ".join(judge_ids())
    arch = sorted(cluster_state()["archived"])
    if arch:   # v209: the connector's save check may still list them until its next restart
        ids += " (archived, not judged: " + ", ".join(arch) + "; if the save still asks for them, score them 0)"
    return ("v201 source read (Vincent 2026-10-26: the Grok Analyst watches the Reels; no other model). For EACH Reel:"
            " marketing_reel_media_link content_id, download the 15-minute link, WATCH it (frames + listen), then ONE"
            " marketing_reel_analysis_save kind source_filter with: cluster_fit for EVERY cluster (" + ids + "; definitions"
            " in marketing_clusters + marketing_source_filter_queue judge_clusters), cluster_reasons quoting what you saw"
            "/heard with times, us_rubric.breakdown language (0-30), cultural_specificity (0-25), non_primitive_hook (0-20)"
            " (no look, no persona, no penalties), icp_fit {pass, why} vs ICP-01, positioning_fit {pass, why} vs POS-01"
            " (no She is NOT check), frames [{at, seen}], transcript [{start,end,text}] or transcription_status no_speech,"
            " actions, on_screen_text, what_happened; if NO cluster reaches 60 and you see a repeating premise, new_pattern"
            " {key, premise} (reuse a key from judge_pattern_keys when it is the same premise). The server decides:"
            " pass = ICP + positioning + US >= 75 + fit >= 60 in the best cluster (rerouted there). This card closes by"
            " itself when every Reel below has a full read; the next batch opens.\n"
            + "\n".join(f"- ig:{c} (queued under {cl})" for c, cl in codes)
            + f"\nWaiting after this batch: {waiting}. request_id grok-analyst-src-<shortcode>.")


def _batch_done(c: str, recs: dict, q_now: dict) -> bool:
    st = (q_now.get(c) or {}).get("status")
    return ((not needs_read(recs.get(c)) and not _stale(recs.get(c), q_now.get(c) or {}))
            or st in ("accepted", "expired", "unavailable")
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


def cards(log=print, dry: bool = False) -> dict:
    """Keep exactly one open Analyst batch card while Reels wait."""
    import reel_observation as RO
    d = load()
    meta = d.get("analyst_cards") or {}
    open_c = meta.get("open")
    recs = d["records"]
    items = todo(store=d)
    if open_c:
        st = _card_status(open_c["task_id"])
        q_now = {str(i.get("content_id")).split(":")[-1]: i for i in (_read(QUEUE, {}).get("items") or [])}
        done = [c for c in open_c["codes"] if _batch_done(c, recs, q_now)]   # v207: + unavailable
        if st in ("done", "dropped", None) or len(done) == len(open_c["codes"]):
            if st not in ("done", "dropped", None) and not dry:
                _close_card(open_c["task_id"], f"{_ict()}: all {len(done)} Reels in this batch have a full Grok Analyst read "
                            "(server check): " + ", ".join("ig:" + c for c in done), log=log)
            meta.setdefault("history", []).append({**open_c, "closed_at": _now(), "read": len(done)})
            meta["history"] = meta["history"][-50:]
            open_c = None
        else:
            try:   # v207: live counts on the open card
                refresh_card(log=log)
            except Exception as exc:
                log(f"card refresh failed: {exc}")
            return {"open": open_c["task_id"], "read": len(done), "of": len(open_c["codes"]), "waiting": len(items)}
    ready = [i for i in items if RO.find_media(i["content_id"]) is not None][:BATCH]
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
        groups.setdefault(r["new_pattern"]["key"], []).append((code, r))
    st = cluster_state()
    known = {c.get("key") for c in st["discovered"].values()}
    made = []
    for key, rows in groups.items():
        handles = {str((q.get(c) or {}).get("handle") or "").lower() for c, _ in rows} - {""}
        if key in known or len(rows) < DISCOVER_MIN_REELS or len(handles) < DISCOVER_MIN_HANDLES:
            continue
        n = 1 + max([int(x[2:]) for x in st["discovered"] if x[2:].isdigit()] or [0])
        cid = f"NC{n}"
        labels = [r["new_pattern"].get("label") for _, r in rows if r["new_pattern"].get("label")]
        prem = max((r["new_pattern"].get("premise") or "" for _, r in rows), key=len)
        c = {"id": cid, "key": key, "name": (max(set(labels), key=labels.count) if labels else key)[:80], "premise": prem,
             "examples": [{"code": code, "handle": (q.get(code) or {}).get("handle"), "what_happened": r.get("what_happened")}
                          for code, r in rows][:12],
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
        catalog_row(cid, log=log)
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
    return (is_grok(r) and bool(r.get("complete")) and (r.get("icp") or {}).get("pass") is True
            and (r.get("positioning") or {}).get("pass") is True and us is not None
            and us >= int(SS.DEFAULTS["us_fit_min"]))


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
                    r["rejudge_cleared"] = {"at": _now(), "why": "task_v208: failed ICP / positioning / US, not only cluster fit"}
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

def run(limit: int = 6, dry: bool = False, log=print, **_ignored) -> dict:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("another source_video_fit run is active; skipping")
            return {"skipped": True}
        items = todo()
        out = {"waiting": len(items)}
        if dry:
            out["next"] = [i["content_id"] for i in items[:BATCH]]
            out["cards"] = cards(log=log, dry=True)
            out["discover"] = discover(log=log, dry=True)
            out["merge"] = merges(log=log, dry=True)
            return out
        out["downloaded"] = _download_some(items, log=log)
        out["discover"] = [c["id"] for c in discover(log=log)]
        out["catalog"] = [cid for cid, c in cluster_state()["discovered"].items()
                          if c.get("live") and cid not in cluster_state()["merged"] and catalog_row(cid, log=log)]
        out["merge"] = [f"{m['from']}->{m['into']}" for m in merges(log=log)]
        out["cards"] = cards(log=log)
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
