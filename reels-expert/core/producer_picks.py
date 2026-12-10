"""v235 Producer source-picks (task_v235). Owner words, Vincent (CEO), Oct 29 2026 09:02 ICT: C2 Production stays held "until we
finish all the dashboard and theres a widge tto see what the Producer pick".

READ-ONLY builder for GET /api/producer-picks: one row per Reel the Producer queued or made, with the source Reel it picked.
Sources (nothing invented, every field is read from a record):
  - Reels Factory jobs: dot-bridge queue (/var/lib/dot-bridge/queue.sqlite, opened mode=ro): workstream production / stage_a /
    qualification, cluster "C# · label", payload account, reel_cards[{ec_id, rv_id}], plan.sources[] (Stage A prep jobs),
    result.reason / details (blocked);
  - the Episode Card of each Reel (state/episode_cards.json): source_url, us_fit, source_selection.evidence_basis /
    us_fit_basis = the only stored "why" (else "reason not recorded");
  - Reel posts (state/reel_posts.json): posted / scheduled per ec_id + rv_id;
  - sources left per cluster (state/source_supply.json clusters[C].usable, refreshed by its timer every 15 min);
  - the Analyst read of the source (state/source_video_fit.json records[code]; shown in the drawer as the Analyst's read, never
    as the Producer's reason);
  - Production holds (state/job_exclusions.json no_job_tests / no_job_clusters / lifted_tests) + open owner questions on the same
    Test (state/problems.json) so a hold is shown plainly. This module never lifts or changes a hold.
Thumbnails: competitors/<account>/frames/<code>_thumbnail.jpg (served by /frames/) when the scraper saved one; else none.
No Test IDs in visible text (names = "account · cluster · date"); ids only in "ref" fields. All times ICT."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))
QUEUE = Path("/var/lib/dot-bridge/queue.sqlite")
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
WORKSTREAMS = {"production": "Production", "stage_a": "Stage A", "qualification": "Qualification"}
STATUS = {"draft": "queued", "approved": "queued", "queued": "queued", "claimed": "making", "running": "making", "waiting": "making",
          "completed": "made", "blocked": "blocked", "failed": "blocked"}
LABEL = {"queued": "Queued", "making": "Making", "made": "Made", "posted": "Posted", "blocked": "Blocked"}
FILES = ("campaigns.json", "accounts.json", "episode_cards.json", "reel_posts.json", "source_supply.json", "job_exclusions.json", "problems.json", "dash_cache.json")
TTL = 60
_CAMP = re.compile(r"\bcamp_\d{3,8}\b")
_CODE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]{5,20})")
_ACCT = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,40})/(?:reel|reels|p|tv)/")
_lock = threading.Lock()
_cache: dict = {}
_building: dict = {}


def _now():
    return datetime.now(UTC)


def _iso(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _ict(v, fmt="%a %b %-d %H:%M ICT"):
    d = v if isinstance(v, datetime) else _ts(v)
    return d.astimezone(ICT).strftime(fmt) if d else None


def _load(name, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {} if default is None else default


def _names() -> dict:
    try:
        import conquer_view as CV
        return CV._labels()
    except Exception:  # noqa: BLE001
        return {}


def _handle(pid, reg) -> str | None:
    try:
        import conquer_view as CV
        return CV._short(pid, reg)
    except Exception:  # noqa: BLE001
        return None


def plain(text, names=None) -> str:
    return _CAMP.sub(lambda m: (names or {}).get(m.group(0)) or "the test", str(text or ""))


def fingerprint() -> str:
    h = hashlib.sha1()
    for f in FILES:
        try:
            h.update(f"{f}:{(STATE / f).stat().st_mtime_ns};".encode())
        except OSError:
            h.update(f"{f}:-;".encode())
    try:
        h.update(f"q:{QUEUE.stat().st_mtime_ns};".encode())
        w = QUEUE.with_name(QUEUE.name + "-wal")
        if w.exists():
            h.update(f"w:{w.stat().st_mtime_ns};".encode())
    except OSError:
        h.update(b"q:-")
    return h.hexdigest()[:16]


def jobs(rows=None) -> list:
    """Reel jobs from the bridge queue (read-only). rows = [(job_id, state, created_at, updated_at, payload, result)] for tests."""
    if rows is None:
        if not QUEUE.exists():
            return []
        db = sqlite3.connect(f"file:{QUEUE}?mode=ro", uri=True, timeout=3)
        try:
            rows = db.execute("select job_id, state, created_at, updated_at, payload, result from jobs").fetchall()
        finally:
            db.close()
    out = []
    for jid, st, ca, ua, pl, res in rows:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        cl = str(p.get("cluster") or "")
        if p.get("workstream") not in WORKSTREAMS or st not in STATUS or not re.match(r"^(?:V-\d+|N?C\d+)(?:\s|$)", cl, re.I):
            continue
        try:
            r = json.loads(res) if res else {}
        except ValueError:
            r = {"details": str(res)[:300]}
        out.append({"job_id": jid, "state": st, "created_at": ca, "updated_at": ua, "p": p, "result": r if isinstance(r, dict) else {}})
    return out


def _code(url) -> str | None:
    m = _CODE.search(str(url or ""))
    return m.group(1) if m else None


def _acct(url) -> str | None:
    m = _ACCT.search(str(url or ""))
    return m.group(1) if m else None


def _thumb(account, code) -> str | None:
    if not (account and code):
        return None
    f = ROOT / "competitors" / account / "frames" / f"{code}_thumbnail.jpg"
    return f"/frames/{account}/{code}_thumbnail.jpg" if f.is_file() else None


def _cards() -> dict:
    d = _load("episode_cards.json", {}) or {}
    cs = d.get("cards") or []
    cs = list(cs.values()) if isinstance(cs, dict) else cs
    return {c.get("id"): c for c in cs if isinstance(c, dict) and c.get("id")}


def _source_of(ec: dict | None, plan_src: dict | None) -> dict:
    sel = (ec or {}).get("source_selection") or {}
    refs = [r for r in (ec or {}).get("source_references") or [] if isinstance(r, dict)]
    url = (plan_src or {}).get("url") or (ec or {}).get("source_url") or sel.get("source_url") or next((r.get("url") for r in refs if r.get("url")), None)
    acct = (plan_src or {}).get("account") or sel.get("creator") or _acct(url)
    code = (plan_src or {}).get("code") or _code(url)
    score = (plan_src or {}).get("us_fit")
    if score is None:
        score = (ec or {}).get("us_fit")
    why = sel.get("evidence_basis") or sel.get("us_fit_basis") or sel.get("why") or (plan_src or {}).get("why")
    return {"url": url, "account": str(acct).lstrip("@") if acct else None, "code": code, "us_fit": score,
            "why": str(why)[:300] if why else None, "thumb": _thumb(str(acct).lstrip("@") if acct else None, code)}


def _posts() -> dict:
    out = {}
    for p in (_load("reel_posts.json", {}) or {}).get("posts") or []:
        if isinstance(p, dict) and p.get("ec_id"):
            out.setdefault((p.get("ec_id"), p.get("rv_id")), p)
            out.setdefault((p.get("ec_id"), None), p)
    return out


def _analyst(code, recs: dict) -> dict | None:
    if not code:
        return None
    r = recs.get(code)
    if not isinstance(r, dict) or not r.get("complete"):
        return None
    return {"best_cluster": r.get("best_cluster"), "fit": r.get("fit"), "us": (r.get("us") or {}).get("score"),
            "reasons": [str(x)[:160] for x in (r.get("reasons") or [])][:3], "judged_ict": _ict(r.get("judged_at"), "%b %-d %H:%M ICT")}


def holds(names=None) -> list:
    """Production holds in force, from the records (owner's words verbatim, ICT). Read-only."""
    names = names or {}
    d = _load("job_exclusions.json", {}) or {}
    out = []
    for tid, h in (d.get("no_job_tests") or {}).items():
        h = h if isinstance(h, dict) else {}
        out.append({"ref": tid, "scope": "test", "name": names.get(tid) or "a test", "by": "Vincent" if "vincent" in str(h.get("by") or "").lower() else str(h.get("by") or "owner"),
                    "since_ict": _ict(h.get("at")), "words": plain(h.get("words") or h.get("reason"), names)[:300]})
    for cl, h in (d.get("no_job_clusters") or {}).items():
        h = h if isinstance(h, dict) else {}
        out.append({"ref": cl, "scope": "cluster", "name": cl, "by": "Vincent" if "vincent" in str(h.get("by") or "").lower() else str(h.get("by") or "owner"),
                    "since_ict": _ict(h.get("at")), "words": plain(h.get("words"), names)[:300]})
    # a lifted hold with the owner's limit (e.g. "keep b1-b6 unsent") + any open owner question on the same Test
    ps = (_load("problems.json", {}) or {}).get("problems") or []
    camps = _load("campaigns.json", {}) or {}
    camps = camps.get("campaigns") if isinstance(camps, dict) and "campaigns" in camps else camps
    camps = {c.get("id"): c for c in (camps.values() if isinstance(camps, dict) else camps or []) if isinstance(c, dict)}
    for tid, l in (d.get("lifted_tests") or {}).items():
        l = l if isinstance(l, dict) else {}
        q = next((p for p in ps if p.get("status") == "open" and (p.get("links") or {}).get("test_id") == tid), None)
        if q:
            out.append({"ref": tid, "scope": "waiting", "name": names.get(tid) or "a test", "by": "Vincent", "since_ict": _ict(l.get("lifted_at")),
                        "words": plain(l.get("lift_words"), names)[:300], "waiting_on": plain(q.get("title"), names)[:200], "problem_ref": q.get("id"),
                        "account": (camps.get(tid) or {}).get("profile_id"), "cluster": (re.search(r"\b(V-\d+|N?C\d+)\b", names.get(tid) or "") or [None, None])[1]})
    return out


def build(rows=None, names=None) -> dict:
    now = _now()
    t0 = time.time()
    names = _names() if names is None else names
    cards = _cards()
    posts = _posts()
    handles = (_load("dash_cache.json", {}) or {}).get("handles") or {}
    reg = _load("accounts.json", {}) or {}
    fits = (_load("source_video_fit.json", {}) or {}).get("records") or {}   # read once per build (large file)
    supply = (_load("source_supply.json", {}) or {}).get("clusters") or {}
    hl = holds(names)
    out = []
    for j in jobs(rows):
        p = j["p"]
        cl_full = str(p.get("cluster") or "")
        cid = cl_full.split(" ")[0]
        cname = cl_full.split("·", 1)[1].strip() if "·" in cl_full else cl_full
        plan = p.get("plan") or {}
        by_ec = {s.get("ec_id"): s for s in plan.get("sources") or [] if isinstance(s, dict)}
        rcs = [r for r in p.get("reel_cards") or [] if isinstance(r, dict)] or [{"ec_id": None, "rv_id": None}]
        acct = p.get("account")
        tgt = (handles.get(acct) or _handle(acct, reg)) if acct else None
        tid = p.get("test_id") or p.get("marketing_test")
        tid = tid if isinstance(tid, str) else None
        created = _ts(j["created_at"])
        run_name = names.get(tid) if tid else None
        run_name = run_name or " · ".join(x for x in ((tgt or ("prep, account not set" if not acct else "account")), cid, _ict(created, "%b %-d")) if x)
        for rc in rcs:
            ec = cards.get(rc.get("ec_id"))
            src = _source_of(ec, by_ec.get(rc.get("ec_id")))
            st = STATUS[j["state"]]
            post = posts.get((rc.get("ec_id"), rc.get("rv_id"))) or posts.get((rc.get("ec_id"), None)) if rc.get("ec_id") else None
            if post and post.get("status") == "published":
                st = "posted"
            sup = supply.get(cid) or {}
            hold = next((h for h in hl if (h["scope"] in ("test", "waiting") and h["ref"] == tid) or (h["scope"] == "cluster" and h["ref"] == cid)
                         or (h["scope"] == "waiting" and acct and h.get("account") == acct and h.get("cluster") == cid)), None)
            why = src["why"]
            reason = (j["result"].get("reason") or "") + (": " + str(j["result"].get("details"))[:240] if j["result"].get("details") and st == "blocked" else "")
            out.append({
                "id": f"{j['job_id']}:{rc.get('rv_id') or rc.get('ec_id') or '-'}", "job_ref": j["job_id"], "ref": tid, "ec_ref": rc.get("ec_id"),
                "stage": WORKSTREAMS[p["workstream"]], "status": st, "status_label": LABEL[st],
                "source": {"url": src["url"], "account": ("@" + src["account"]) if src["account"] else None, "code": src["code"], "thumb": src["thumb"]},
                "cluster": cid, "cluster_name": cname, "target": tgt or (None if acct else None), "target_note": None if acct else "prep: account not set yet",
                "prep_ict": _ict(created, "%a %b %-d"), "prep_at": _iso(created),
                "post_ict": _ict(post.get("published_at") or post.get("scheduled_for"), "%a %b %-d %H:%M ICT") if post else None,
                "post_url": (post or {}).get("post_url"), "why": why, "why_recorded": bool(why),
                "score": src["us_fit"], "score_label": f"US fit {src['us_fit']}" if src["us_fit"] is not None else None,
                "left": sup.get("usable"), "left_low": bool(sup.get("low")), "left_label": f"{sup['usable']} left" if sup.get("usable") is not None else "count unknown",
                "run": run_name, "run_key": f"{acct or 'prep'}|{cid}|{tid or _ict(created, '%Y-%m-%d')}",
                "blocked_reason": plain(reason, names)[:300] if st == "blocked" else None,
                "hold": hold, "analyst": _analyst(src["code"], fits), "updated_ict": _ict(_ts(j["updated_at"]), "%b %-d %H:%M ICT")})
    out.sort(key=lambda r: (r["prep_at"] or "", r["id"]), reverse=True)
    groups = {}
    for r in out:
        g = groups.setdefault(r["run_key"], {"key": r["run_key"], "name": r["run"], "cluster": r["cluster"], "cluster_name": r["cluster_name"],
                                              "target": r["target"], "stage": r["stage"], "n": 0, "by_status": {}, "hold": r["hold"], "latest": r["prep_at"]})
        g["n"] += 1
        g["by_status"][r["status"]] = g["by_status"].get(r["status"], 0) + 1
    counts = {k: sum(1 for r in out if r["status"] == k) for k in LABEL}
    return {"schema": "producer_picks.v1", "built_at": _iso(now), "built_ict": _ict(now, "%H:%M ICT"), "rows": out, "groups": list(groups.values()),
            "counts": counts, "total": len(out), "why_recorded_n": sum(1 for r in out if r["why_recorded"]), "holds": hl,
            "empty_text": None if out else "The Producer has not picked any sources yet",
            "filters": {"accounts": sorted({r["target"] for r in out if r["target"]}), "clusters": sorted({r["cluster"] for r in out}, key=lambda c: (len(c), c)),
                        "statuses": [k for k in LABEL if counts.get(k)]},
            "build_ms": int((time.time() - t0) * 1000)}


def compact(n: int = 5, p: dict | None = None) -> dict:
    """The few newest picks for ops_summary (agents read it with ops_summary; no ids, no text beyond the row facts)."""
    p = p if p is not None else (get(wait_s=3)["payload"] or {})
    return {"as_of_ict": p.get("built_ict"), "counts": p.get("counts"), "total": p.get("total"),
            "newest": [{k: x.get(k) for k in ("status_label", "cluster", "target", "prep_ict", "score_label", "left_label")} | {"source": (x.get("source") or {}).get("account")}
                       for x in (p.get("rows") or [])[:n]]}


def _run(fp):
    try:
        p = build()
        with _lock:
            _cache["p"] = {"payload": p, "fp": fp, "at": time.time(), "etag": f'W/"pk-{fp}-{p["total"]}"'}
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _cache["err"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    finally:
        with _lock:
            _building.pop("p", None)


def get(wait_s: float = 1.2) -> dict:
    fp = fingerprint()
    with _lock:
        c = _cache.get("p")
        need = not c or c["fp"] != fp or time.time() - c["at"] > TTL
        th = _building.get("p")
        if need and not th:
            th = threading.Thread(target=_run, args=(fp,), daemon=True, name="producer-picks")
            _building["p"] = th
            th.start()
    if not c and th:
        th.join(wait_s)
        with _lock:
            c = _cache.get("p")
    if not c:
        with _lock:
            err = _cache.pop("err", None)
        return {"payload": None, "etag": None, "error": err}
    return {"payload": c["payload"], "etag": c["etag"], "error": None}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1, ensure_ascii=False, default=str)[:8000])
