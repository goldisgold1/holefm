"""stagea-1120 (Vincent Nov 20: "Build a dedicate page so we could decide stage A, port the positioning workshop and map to it
... and look at reels related to it", then "There need to be more source it open up a whole source page", "show what cluster got
into productions as well"; mockup zz-stagea-v2, "Yes, build both").

ONE page to decide the next Stage A: her positioning (the positioning loop), her clusters by state (the positioning map's own
states), the pick that waits on a person, and every scraped source Reel per cluster.

Read-only assembler; ONE home per fact:
  clusters, lanes, picks  <- core/market_map.build (cached; itself from the Tests board cache)
  positioning             <- state/game_stats.json (the HUD feed's positioning block)
  a Reel's cluster        <- the rule of market_trends.cluster_truth (Analyst read wins; else a strict v2+ label on a live cluster)
  source Reels            <- state/sourcing.json (the Sourcing page's store), labels state/reel_labels.json
The write stays where it is: Approve / Swap = POST /api/models/v1/tests-board (tests_board.pick, Vincent or Elle).
Never builds anything slow in a request: files are re-read only when they change; the map comes from its own cache.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
LIMIT = 200
POOLS = (("new", "New patterns"), ("none", "No cluster"), ("failed", "Sorting failed"), ("unsorted", "Not sorted yet"))
_POOL_IDS = {p[0] for p in POOLS}
_CID = re.compile(r"[A-Z]{1,3}\d{1,4}")
_LOCK = threading.Lock()
_FILES: dict = {}
_PAGE: dict = {}
PAGE_TTL = 60


# ------------------------------------------------------------------ pure parts (tests/test_stagea_page.py)
def _label_truth(lab: dict | None, live: set) -> str | None:
    """The label half of market_trends.cluster_truth: a v2+ guess on a live cluster, else nothing."""
    import market_trends as MT   # market-machine plan1 T2: one helper, merge-aware (was a copy without merges)
    return MT.label_pick(lab, live, MT._resolve)


def bucket(code: str, lab: dict | None, analyst: dict, live: set) -> str:
    """A scraped Reel's place on the source page: a live cluster id, or one of the pools new / none / failed / unsorted."""
    a = analyst.get(code)
    if a is not None:
        return a if a in live else "none"
    if not lab:
        return "unsorted"
    if lab.get("error"):
        return "failed"
    t = _label_truth(lab, live)
    if t:
        return t
    return "new" if lab.get("cluster_guess") == "new" and (lab.get("v") or 1) >= 2 else "none"


_RANK = {"live": 0, "planned": 1, "testing": 2, "untested": 3, "passed": 3, "failed": 4}


def _cid_key(c: str):
    m = re.match(r"([A-Z]+)(\d+)", c)
    return (m.group(1), int(m.group(2))) if m else (c, 0)


def chips(reels: dict, labels: dict, analyst: dict, live: set, states: dict, names: dict | None = None) -> list:
    """One chip per live cluster (Production first, then planned, then the rest; a cluster with no source shows 0), then the pools."""
    n: dict = {}
    for code in reels:
        b = bucket(code, labels.get(code), analyst, live)
        n[b] = n.get(b, 0) + 1
    ids = sorted(live, key=lambda c: (_RANK.get(states.get(c), 3), _cid_key(c)))
    out = [{"id": c, "label": c, "name": (names or {}).get(c), "count": n.get(c, 0), "state": states.get(c) or "untested"} for c in ids]
    out += [{"id": k, "label": lab, "name": None, "count": n.get(k, 0), "state": "pool"} for k, lab in POOLS]
    return out


def _media(r: dict, now: float) -> dict:
    try:
        import sourcing as SO
        return SO._media_links(r, now)
    except Exception:  # noqa: BLE001  the tile still shows its numbers and opens Instagram
        return {"thumb": None, "video": None, "preview": None, "expired": True,
                "embed": f"https://www.instagram.com/reel/{r.get('code')}/embed/"}


def sources(bucket_id: str, reels: dict, labels: dict, analyst: dict, live: set, now: float | None = None) -> dict:
    """Every scraped Reel of one chip, best outlier first (then views). The list is capped at LIMIT; total is the real count."""
    b = str(bucket_id or "")
    if b not in _POOL_IDS and not (_CID.fullmatch(b) and b in live):
        raise ValueError("Pick a cluster from the list.")
    now = time.time() if now is None else now
    rows = [r for code, r in reels.items() if bucket(code, labels.get(code), analyst, live) == b]
    rows.sort(key=lambda r: (-(r.get("x") or 0), -(r.get("views") or 0)))
    out = []
    for r in rows[:LIMIT]:
        lab = labels.get(r.get("code")) or {}
        np = lab.get("new_pattern")
        out.append({"code": r.get("code"), "url": r.get("url"), "creator": r.get("creator"), "views": r.get("views"),
                    "x": round(float(r["x"]), 1) if isinstance(r.get("x"), (int, float)) else None,
                    "posted_at": r.get("posted_at"), "caption": str(r.get("caption") or "")[:140],
                    "pattern": np.get("name") if isinstance(np, dict) else None,
                    "desire": lab.get("desire"), "media": _media(r, now)})
    return {"bucket": b, "total": len(rows), "limit": LIMIT, "reels": out}


COLS = (("production", "In Production", ("live",)), ("testing", "Testing", ("testing",)), ("planned", "Planned", ("planned",)),
        ("untested", "Untested", ("untested", "passed")), ("failed", "Failed / closed", ("failed",)))


def columns(clusters: list, counts: dict, handles: dict | None = None) -> list:
    """Her clusters in the five state columns of the page (the map's own states; Production = live). Accounts show as handles;
    an id with no known handle is left out rather than shown raw."""
    hd = handles or {}
    acc = lambda c: [hd[str(a)] for a in (c.get("accounts") or []) if str(a) in hd] if handles is not None else (c.get("accounts") or [])  # noqa: E731
    out = []
    for key, title, states in COLS:
        cs = [c for c in clusters if (c.get("state") or "untested") in states]
        out.append({"key": key, "title": title, "clusters": [
            {"id": c.get("id"), "label": c.get("label") or c.get("id"), "kind": c.get("kind") or "cluster", "state": c.get("state"),
             "why": c.get("why") or "", "value": c.get("value") or "", "accounts": acc(c),
             "next_for": c.get("next_for") or [], "pull": c.get("pull"), "pvr": c.get("pvr"),
             "sources": int(counts.get(c.get("id"), 0))} for c in cs]})
    return out


def waiting(lanes: list) -> int:
    """Picks a bot made that a person can still approve or swap (the page's red count)."""
    return sum(1 for l in lanes or [] if l.get("next") and l.get("can_pick") and l.get("next_source") in ("system", "strategist"))


def label_health(reels: dict, labels: dict, analyst: dict, live: set) -> dict:
    n = {"scraped": len(reels), "sorted": 0, "failed": 0, "unsorted": 0, "failed_last": None, "failed_why": None}
    for code in reels:
        b = bucket(code, labels.get(code), analyst, live)
        if b == "failed":
            n["failed"] += 1
            lab = labels.get(code) or {}
            if str(lab.get("at") or "") > str(n["failed_last"] or ""):
                n["failed_last"], n["failed_why"] = lab.get("at"), str(lab.get("error") or "")[:90]
        elif b == "unsorted":
            n["unsorted"] += 1
        else:
            n["sorted"] += 1
    return n


# ------------------------------------------------------------------ live sources (files re-read only when they change)
def _file(name: str, default):
    p = STATE / name
    try:
        m = p.stat().st_mtime
    except OSError:
        return default
    with _LOCK:
        hit = _FILES.get(name)
        if hit and hit[0] == m:
            return hit[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    with _LOCK:
        _FILES[name] = (m, v)
    return v


def _truth_parts() -> tuple:
    import market_trends as MT
    import source_video_fit as SVF
    return dict(MT._analyst_clusters()), set(SVF.judge_ids())


def _store() -> tuple:
    reels = (_file("sourcing.json", {}) or {}).get("reels") or {}
    labels = (_file("reel_labels.json", {}) or {}).get("labels") or {}
    return (reels if isinstance(reels, dict) else {}), (labels if isinstance(labels, dict) else {})


def _positioning(model_name: str | None) -> dict | None:
    g = _file("game_stats.json", {}) or {}
    for p in g.get("positionings") or []:
        if isinstance(p, dict) and model_name and p.get("model") == model_name:
            return p
    p = g.get("positioning")
    return p if isinstance(p, dict) and (not model_name or p.get("model") == model_name) else None


def _feed(model_id: str) -> tuple:
    g = _file("game_stats.json", {}) or {}
    t = next((x for x in g.get("tests") or [] if isinstance(x, dict) and x.get("model") == model_id), None) or {}
    line = next((x for x in ((g.get("lines") or {}).get(model_id) or []) if isinstance(x, dict) and x.get("id") == "sources"), None)
    return t, line, g.get("read_at")


def page(model_id: str = "M1", person: str | None = None) -> dict:
    with _LOCK:
        hit = _PAGE.get(model_id)
    if hit and time.time() - hit[0] < PAGE_TTL:
        return {**hit[1], "person": person, "can_pick": person in ("Vincent", "Elle")}
    import market_map as MM
    m = MM.build(model_id) or {}
    reels, labels = _store()
    try:
        analyst, live = _truth_parts()
    except Exception:  # noqa: BLE001  without the cluster truth the page says so instead of guessing
        analyst, live = None, set()
    cl = m.get("clusters") or []
    states = {c.get("id"): c.get("state") for c in cl}
    names = {c.get("id"): c.get("label") for c in cl}
    ch = chips(reels, labels, analyst, live, states, names) if analyst is not None else []
    counts = {c["id"]: c["count"] for c in ch}
    t, line, read_at = _feed(model_id)
    dates = {l.get("handle"): l.get("next") or {} for l in t.get("lanes") or [] if isinstance(l, dict)}
    lanes = []
    for l in m.get("lanes") or []:
        nx = dates.get(l.get("handle")) or {}
        lanes.append({"handle": l.get("handle"), "profile_id": l.get("profile_id"), "state": l.get("state"), "test": l.get("test"),
                      "test_why": l.get("test_why"), "test_window": l.get("test_window"), "next": l.get("next"),
                      "next_label": names.get(l.get("next")), "next_source": l.get("next_source"), "can_pick": bool(l.get("can_pick")),
                      "next_date": nx.get("date"), "next_by": nx.get("by"),
                      "sources": int(counts.get(l.get("next"), 0)) if l.get("next") else None})
    out = {"model": model_id, "name": t.get("name"), "positioning": _positioning(t.get("name")),
           "columns": columns(cl, counts, {str(l.get("profile_id")): l.get("handle") for l in m.get("lanes") or [] if l.get("handle")}),
           "lanes": lanes, "waiting": waiting(lanes), "chips": ch, "truth_ok": analyst is not None,
           "health": label_health(reels, labels, analyst, live) if analyst is not None else None,
           "sources_line": line, "board_building": bool(m.get("board_building")), "read_at": read_at,
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with _LOCK:
        _PAGE[model_id] = (time.time(), out)
    return {**out, "person": person, "can_pick": person in ("Vincent", "Elle")}


def forget(model_id: str | None = None) -> None:
    """After a pick: the next read shows it."""
    with _LOCK:
        _PAGE.clear() if model_id is None else _PAGE.pop(model_id, None)
    try:   # the map's own short memory, so a pick made a moment ago shows (the Tests board itself rebuilds in the background)
        import market_map as MM
        MM._MEMO.clear()
    except Exception:  # noqa: BLE001
        pass


def api_get(path: str, q: dict, person: str | None) -> tuple:
    def one(k, d=""):
        v = q.get(k)
        return str((v[0] if isinstance(v, list) and v else v) or d)
    mid = one("model", "M1")
    if not re.fullmatch(r"M\d{1,3}", mid):
        return {"ok": False, "error": "model must look like M1"}, 400
    try:
        if path == "/api/stagea/v1":
            if one("fresh") == "1":
                forget(mid)
            return page(mid, person), 200
        if path == "/api/stagea/v1/sources":
            reels, labels = _store()
            analyst, live = _truth_parts()
            return sources(one("cluster"), reels, labels, analyst, live), 200
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 400
    except Exception as exc:  # noqa: BLE001  a read page answers plainly, never a stack trace
        return {"ok": False, "error": f"The Stage A page could not be read ({type(exc).__name__})."}, 503
    return {"ok": False, "error": "unknown"}, 404
