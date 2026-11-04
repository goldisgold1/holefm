"""
Two-way STATE sync between machines, through the VPS hub (core/sync.py).

The problem: the operator and his girlfriend both run reels-expert with the SAME credentials. If one
scans a competitor and the other diagnoses a niche, a naive copy would clobber whoever synced last.
So this MERGES instead of overwrites — each side's new data is unioned into a single shared brain that
lives on the VPS (the always-on source of truth).

Flow of one sync():
  1. fetch the VPS's state/ into a temp dir (never touches local yet)
  2. MERGE remote -> local per-file (union accounts/formats/history/daily; newest-wins on conflicts)
  3. write the merged result back to local state/
  4. push the merged local state/ back UP to the VPS
So after either person syncs, the VPS + that machine hold the union of everyone's work. The next person
to sync pulls that union down. Idempotent: syncing twice changes nothing.

Merge is timestamp-aware where it matters (niche diagnosis is owned by the newest diagnosed_at; a reel
example is unioned by URL) and append-only-safe elsewhere (history, daily snapshots). Files we don't
understand fall back to newest-file-wins, never a blind remote overwrite of newer local work.

CLI:
  python -m core.sync            # full two-way sync (pull+merge+push)
  python -m core.sync --pull     # only pull+merge the VPS into local (don't push back)
  python -m core.sync --dry      # show what WOULD change, touch nothing
"""
from __future__ import annotations
import json, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))   # so `import vps` works when run as `python -m core.sync`

# Per-machine runtime files that live under state/ but mean nothing on the other machine — syncing them
# just makes every sync report a phantom change (and ships one PC's pid to the other).
MACHINE_LOCAL = {".syncd.lock", ".episode_cards.lock"}


# ----------------------------- small helpers -----------------------------
def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def _newer(a: str | None, b: str | None) -> bool:
    """True if timestamp a is strictly newer than b (ISO strings; None = oldest)."""
    return (a or "") > (b or "")


def _ts(rec: dict, *keys) -> str:
    """The most recent of several timestamp fields on a record."""
    return max([str(rec.get(k) or "") for k in keys] or [""])


# ----------------------------- record mergers -----------------------------
def _merge_account(remote: dict, local: dict) -> dict:
    """One competitor/our account. Scan stats follow the newer last_scanned; the NICHE sub-record is
    owned by the newer diagnosed_at, while hero fields follow their independent hero_reviewed_at."""
    out = dict(local) if local else {}
    for k, v in (remote or {}).items():
        if k == "niche":
            continue                                  # handled below by diagnosed_at
        # newer scan stats win; otherwise fill anything local is missing
        if k not in out or (k in ("last_scanned", "followers", "baseline", "sampled")
                            and _newer(str(remote.get("last_scanned")), str(local.get("last_scanned")))):
            out[k] = v
    rn, ln = (remote or {}).get("niche") or {}, (local or {}).get("niche") or {}
    if rn or ln:
        niche = dict(
            rn if _newer(_ts(rn, "diagnosed_at", "diagnose_attempted_at"),
                         _ts(ln, "diagnosed_at", "diagnose_attempted_at")) else (ln or rn)
        )
        # Hero review is an independent saved-media operation. Without this timestamp-aware merge,
        # syncing after a successful VPS Codex review could restore a stale local "no face" value.
        rh, lh = _ts(rn, "hero_reviewed_at"), _ts(ln, "hero_reviewed_at")
        hero = rn if _newer(rh, lh) else (ln if lh else {})
        if hero:
            for key in ("hero_frame", "hero_face_visible", "hero_engine", "hero_reason",
                        "hero_error", "hero_reviewed_at"):
                if key in hero:
                    niche[key] = hero[key]
                else:
                    niche.pop(key, None)
        out["niche"] = niche
    return out


def _merge_competitors(remote: dict, local: dict) -> dict:
    base = dict(local or {})
    ra, la = (remote or {}).get("accounts", {}) or {}, (local or {}).get("accounts", {}) or {}
    merged = {}
    for h in set(ra) | set(la):
        merged[h] = _merge_account(ra.get(h, {}), la.get(h, {}))
    base["accounts"] = merged
    base.setdefault("version", (remote or {}).get("version", 1))
    return base


def _example_key(example: dict) -> str:
    """Stable identity for a saved reel, including legacy records that have no URL.

    The old fallback used ``id(example)``. Because object ids change on every JSON load, each sync
    doubled every URL-less example until formats.json reached gigabytes.
    """
    url = str((example or {}).get("url") or (example or {}).get("reel_url") or "").strip().rstrip("/")
    if url:
        return "url:" + url
    stable = [
        (example or {}).get("handle"),
        (example or {}).get("when"),
        (example or {}).get("created_at"),
        (example or {}).get("thumb"),
        (example or {}).get("summary"),
        (example or {}).get("format_type"),
        (example or {}).get("views"),
        (example or {}).get("likes"),
    ]
    return "legacy:" + json.dumps(stable, ensure_ascii=False, sort_keys=False, default=str)


def _merge_example(remote: dict, local: dict) -> dict:
    """Keep the richer analysis while refreshing factual scrape fields from the newer record."""
    remote, local = dict(remote or {}), dict(local or {})
    richness = lambda e: sum(v not in (None, "", [], {}) for v in e.values())
    rich, other = (remote, local) if richness(remote) > richness(local) else (local, remote)
    out = dict(other)
    out.update(rich)
    newer = remote if _newer(str(remote.get("when") or ""), str(local.get("when") or "")) else local
    for key in ("multiplier", "when", "created_at", "views", "likes", "comments",
                "engagement_rate", "thumb", "frames", "video"):
        if newer.get(key) not in (None, "", [], {}):
            out[key] = newer[key]
    return out


def _merge_formats(remote: dict, local: dict) -> dict:
    base = dict(local or {})
    rf = {f["id"]: f for f in (remote or {}).get("formats", []) if f.get("id")}
    lf = {f["id"]: f for f in (local or {}).get("formats", []) if f.get("id")}
    by_id = {}
    winners, owners = {}, {}
    for fid in sorted(set(rf) | set(lf)):
        r, l = rf.get(fid, {}), lf.get(fid, {})
        m = dict(l) if l else dict(r)
        m["outlier_examples"] = []
        m["seen_on"] = sorted(set(l.get("seen_on", []) + r.get("seen_on", [])))
        for k, v in r.items():
            if k not in ("outlier_examples", "seen_on"):
                m.setdefault(k, v)
        by_id[fid] = m
        # Deduplicate globally, not merely inside one historical format. Manual format overrides are
        # URL-based, so one canonical reel record is sufficient and prevents stale cluster copies.
        for e in (l.get("outlier_examples", []) + r.get("outlier_examples", [])):
            key = _example_key(e)
            if key in winners:
                winners[key] = _merge_example(e, winners[key])
            else:
                winners[key], owners[key] = dict(e), fid
    for key, example in winners.items():
        owner = owners[key]
        by_id[owner]["outlier_examples"].append(example)
    out = [by_id[fid] for fid in sorted(by_id)]
    base["formats"] = out
    base.setdefault("version", (remote or {}).get("version", 1))
    return base


def _merge_history(remote: list, local: list) -> list:
    seen, out = set(), []
    for e in (local or []) + (remote or []):          # local first (keeps its order), remote adds new
        # DEDUPE ON (type, id, when) — NOT job_id alone. History is an append-only EVENT log: one job
        # legitimately has several entries (kling_mc_submitted THEN kling_mc_collected). Keying on job_id
        # alone collapsed those into one and the sync push-back ERASED the collected records on the other
        # side (live data loss, 2026-07-16). Only an identical event re-seen via a prior sync is a dupe.
        k = (e.get("type"),
             e.get("job_id") or e.get("source") or e.get("final") or json.dumps(e, sort_keys=True),
             e.get("when"))
        if k in seen:
            continue
        seen.add(k); out.append(e)
    return out


def _merge_keyed_list(remote: dict, local: dict, list_key: str, id_key: str, when_key=None) -> dict:
    base = dict(local or {})
    rl = {i.get(id_key): i for i in (remote or {}).get(list_key, []) if i.get(id_key)}
    ll = {i.get(id_key): i for i in (local or {}).get(list_key, []) if i.get(id_key)}
    out = []
    for k in list(dict.fromkeys(list(ll) + list(rl))):     # local order first, remote-only appended
        r, l = rl.get(k), ll.get(k)
        if r and l and when_key:
            out.append(r if _newer(str(r.get(when_key)), str(l.get(when_key))) else l)
        else:
            out.append(l or r)
    base[list_key] = out
    return base


def _merge_controls(remote: dict, local: dict) -> dict:
    out = dict(local or {})
    ov = dict((remote or {}).get("overrides", {})); ov.update((local or {}).get("overrides", {}))
    out["overrides"] = ov                             # local override wins a tie (it's the operator's latest fix)
    out["custom"] = sorted(set((remote or {}).get("custom", []) + (local or {}).get("custom", [])))
    return out


def _merge_elements(remote: dict, local: dict) -> dict:
    """Kling element registry: per-avatar NEWER-`created`-wins. Plain deep-merge let a machine's STALE
    alias overwrite a fresh registration on the other side (day3b live regression, 2026-07-16): the
    registry maps avatar->element and re-registration is always the correction, so recency decides."""
    out = dict(local or {})
    ra = (remote or {}).get("avatars", {}) or {}
    la = (local or {}).get("avatars", {}) or {}
    merged = dict(la)
    for k, r in ra.items():
        l = la.get(k)
        merged[k] = r if (not l or _newer(str(r.get("created")), str(l.get("created")))) else l
    out["avatars"] = merged
    return out


def _merge_whiteboard_reels(remote: dict, local: dict) -> dict:
    """Explicit Reel imports are keyed by shortcode; the newest record edit owns each record."""
    remote, local = dict(remote or {}), dict(local or {})
    rr, lr = remote.get("reels", {}) or {}, local.get("reels", {}) or {}
    merged = {}
    for code in set(rr) | set(lr):
        r, l = rr.get(code), lr.get(code)
        if r and l:
            # Post-import upgrades (for example regenerated posters) must survive a sync even though
            # their original import timestamps do not change.
            rw = str(r.get("updated_at") or r.get("imported_at") or r.get("when") or "")
            lw = str(l.get("updated_at") or l.get("imported_at") or l.get("when") or "")
            merged[code] = r if _newer(rw, lw) else l
        else:
            merged[code] = r or l
    updated = max(str(remote.get("updated_at") or ""), str(local.get("updated_at") or ""))
    return {"updated_at": updated, "reels": merged}


def _deep_merge(remote, local):
    """Generic dict deep-merge; local wins scalar ties (assumed to be the one you just edited)."""
    if isinstance(remote, dict) and isinstance(local, dict):
        out = dict(remote)
        for k, v in local.items():
            out[k] = _deep_merge(remote.get(k), v) if k in remote else v
        return out
    return local if local is not None else remote


# ----------------------------- per-file dispatch -----------------------------
def _merge_json(relpath: str, remote_obj, local_obj):
    name = relpath.replace("\\", "/")
    if name in {"state/episode_cards.json", "state/usr_workflow.json"}:
        # EC drafts are edited through the VPS workspace. A stale laptop copy
        # may be read locally, but it never becomes the authority on sync.
        return remote_obj if remote_obj is not None else local_obj
    if name.startswith("state/whiteboards/"):
        # Boards are edited through the shared VPS app. A laptop that syncs later must not restore an
        # older canvas wholesale, so the saved scene with the newest server timestamp owns the file.
        rw = str((remote_obj or {}).get("updated_at") or "")
        lw = str((local_obj or {}).get("updated_at") or "")
        return remote_obj if _newer(rw, lw) else local_obj
    if name.startswith("state/facebook_insights/"):
        # Facebook snapshots are append-only reads. Prefer the newer dashboard
        # capture instead of letting a stale local `latest.json` overwrite fields
        # that were just read on the VPS.
        rw = str((remote_obj or {}).get("when") or "")
        lw = str((local_obj or {}).get("when") or "")
        return remote_obj if _newer(rw, lw) else local_obj
    if name == "state/competitors.json":
        return _merge_competitors(remote_obj, local_obj)
    if name == "state/formats.json":
        return _merge_formats(remote_obj, local_obj)
    if name == "state/history.json":
        return _merge_history(remote_obj or [], local_obj or [])
    if name == "state/gen_queue.json":
        return _merge_keyed_list(remote_obj, local_obj, "items", "id", when_key="when")
    if name == "state/gen_plans.json":
        return _merge_keyed_list(remote_obj, local_obj, "plans", "id", when_key="created_at")
    if name == "state/campaigns.json":
        return _merge_keyed_list(remote_obj, local_obj, "campaigns", "id")
    if name == "state/format_controls.json":
        return _merge_controls(remote_obj, local_obj)
    if name == "state/kling_elements.json":
        return _merge_elements(remote_obj, local_obj)
    if name == "state/whiteboard_reels.json":
        return _merge_whiteboard_reels(remote_obj, local_obj)
    if name == "state/funnel.json":
        return _deep_merge(remote_obj, local_obj)
    return _deep_merge(remote_obj, local_obj)          # safe default: union dicts, local wins scalars


def _merge_jsonl_by_date(remote_lines: list[str], local_lines: list[str]) -> list[str]:
    """Daily/series snapshots: one JSON object per line keyed by 'date'; newest 'when' wins per date."""
    by_date = {}
    for ln in (remote_lines + local_lines):           # local after remote -> local wins equal 'when'
        ln = ln.strip()
        if not ln:
            continue
        try:
            o = json.loads(ln)
        except Exception:
            continue
        d = o.get("date") or o.get("when") or ln
        if d not in by_date or _newer(str(o.get("when")), str(by_date[d].get("when"))):
            by_date[d] = o
    return [json.dumps(by_date[d], ensure_ascii=False) for d in sorted(by_date)]


def _merge_jsonl_by_event_id(remote_lines: list[str], local_lines: list[str]) -> list[str]:
    """Research event shards: dedupe by event_id; keep newest line per event id."""
    entries = {}
    def _ts(rec: dict) -> str:
        return str(rec.get("created_at") or rec.get("observed_at") or rec.get("when") or "")
    for ln in (remote_lines + local_lines):
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
        except Exception:
            continue
        eid = obj.get("event_id") or f"legacy:{obj.get('when', '')}:{obj.get('date', '')}"
        prev = entries.get(eid)
        if prev is None or _newer(_ts(obj), _ts(prev)):
            entries[eid] = obj
    ordered = sorted(entries.values(), key=lambda o: _ts(o))
    return [json.dumps(x, ensure_ascii=False) for x in ordered]


# ----------------------------- the sync driver -----------------------------
def merge_tree(remote_state: Path, local_state: Path, dry=False, prefix="state", changes=None) -> dict:
    """Merge remote_state/ INTO local_state/ (local becomes the union). `prefix` labels the tree in the
    change log + drives the per-file JSON merge rules ('state' vs 'competitors' for frames). Pass an
    existing `changes` dict to accumulate across several trees. Returns the change summary."""
    changes = changes if changes is not None else {"json_merged": [], "jsonl_merged": [], "files_added": [], "files_updated": []}
    if not remote_state.exists():
        return changes
    for rp in remote_state.rglob("*"):
        if rp.is_dir() or rp.name in MACHINE_LOCAL:
            continue
        rel = rp.relative_to(remote_state)
        lp = local_state / rel
        relname = f"{prefix}/{rel.as_posix()}"
        if rp.suffix == ".json":
            r, l = _load(rp), _load(lp)
            merged = _merge_json(relname, r, l)
            if not dry:
                _save(lp, merged)
            changes["json_merged"].append(relname)
        elif rp.suffix == ".jsonl":
            rlines = rp.read_text(encoding="utf-8", errors="replace").splitlines() if rp.exists() else []
            llines = lp.read_text(encoding="utf-8", errors="replace").splitlines() if lp.exists() else []
            merged = _merge_jsonl_by_event_id(rlines, llines) if relname.startswith("state/research/events/") else _merge_jsonl_by_date(rlines, llines)
            if not dry:
                lp.parent.mkdir(parents=True, exist_ok=True)
                lp.write_text("\n".join(merged) + ("\n" if merged else ""), encoding="utf-8")
            changes["jsonl_merged"].append(relname)
        else:
            # opaque file (scan blobs, frames, logs): add if missing, else newest-mtime wins
            if not lp.exists():
                if not dry:
                    lp.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(rp, lp)
                changes["files_added"].append(relname)
            elif rp.stat().st_mtime > lp.stat().st_mtime:
                if not dry:
                    shutil.copy2(rp, lp)
                changes["files_updated"].append(relname)
    return changes


# The funnel/revenue STATS are owned by the operator's machine + the VPS (the only two places the daily
# scheduler + Fanvue/IG scrapers run). The girlfriend's machine PULLS these down so she can VIEW the
# stats on her dashboard, but must NEVER PUSH them back — else a stale copy she pulled could clobber a
# fresher number the operator just logged. So on a "market" push scope we upload everything she legit
# produces (competitor scans, niches, formats, her created reels) but hold these files back.
STATS_OWNED = ["state/funnel.json", "state/campaigns.json", "state/daily", "state/funnel_series",
               "state/insights", "state/scrape_log.json", "state/telegram.json"]


def _push_exclude() -> list[str]:
    """Files this machine must not push. 'market' scope (the GF machine) withholds the funnel/revenue
    stats; 'full' scope (operator + VPS) pushes everything. Set sync.push_scope in local.config.json."""
    import config_loader as C
    base = [f"state/{n}" for n in MACHINE_LOCAL] + ["state/episode_cards.json", "state/usr_workflow.json", "state/usr_workflow.lock", "state/usr_worker.lock"]
    return base + STATS_OWNED if str(C.get("sync.push_scope", "full")).lower() == "market" else base


import threading as _threading
_SYNC_LOCK = _threading.Lock()   # serialize sync() across in-process callers (syncd thread + post-daily)


def sync(pull_only=False, dry=False, frames=True, log=print) -> dict:
    """Two-way sync through the VPS: fetch remote -> merge into local -> push merged back. The push honors
    sync.push_scope: 'full' pushes all; 'market' (GF) withholds the funnel/revenue stats so she reads them
    but never updates them. `frames=True` also syncs competitor FRAMES (the dashboard's hero faces + reel
    posters) — the hourly poller passes frames=False to stay light; manual /sync + the daily push carry
    them so the partner's dashboard looks complete. Serialized: concurrent callers run one at a time."""
    import vps
    with _SYNC_LOCK:
        return _sync_impl(pull_only, dry, frames, log, vps)


def _sync_impl(pull_only, dry, frames, log, vps) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="reels_sync_"))
    try:
        log("↓ fetching shared state from the VPS…")
        fr = vps.fetch_state(tmp)
        if fr.returncode != 0:
            return {"ok": False, "error": (fr.stderr or "fetch failed")[:200]}
        changes = merge_tree(tmp / "state", STATE, dry=dry, prefix="state")
        if frames:                                      # pull competitor faces/posters too
            log("↓ fetching competitor frames (faces + posters)…")
            vps.fetch_frames(tmp)                       # best-effort; empty if the VPS has none yet
            merge_tree(tmp / "competitors", ROOT / "competitors", dry=dry, prefix="competitors", changes=changes)
        n = sum(len(v) for v in changes.values())
        log(f"⇄ merged {n} file(s) ({len(changes['json_merged'])} json, {len(changes['jsonl_merged'])} daily, "
            f"{len(changes['files_added'])} new, {len(changes['files_updated'])} updated)")
        if dry:
            return {"ok": True, "dry": True, "changes": changes, "counts": {k: len(v) for k, v in changes.items()}}
        pushed = False
        if not pull_only:
            excl = _push_exclude()
            log("↑ pushing merged state back to the VPS…"
                + (" (market scope — holding funnel/revenue stats)" if excl else ""))
            pr = vps.push_state(exclude=excl)
            pushed = pr.returncode == 0
            if not pushed:
                log(f"  (push failed: {(pr.stderr or '')[:120]} — local is merged, VPS unchanged)")
            if frames:                                  # push our faces/posters up so the partner gets them
                log("↑ pushing competitor frames to the VPS…")
                vps.push_frames()
        return {"ok": True, "pushed": pushed, "push_scope": ("market" if _push_exclude() else "full"),
                "changes": changes, "counts": {k: len(v) for k, v in changes.items()}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    res = sync(pull_only=("--pull" in a), dry=("--dry" in a))
    print(json.dumps(res.get("counts", res), indent=2))
    sys.exit(0 if res.get("ok") else 1)
