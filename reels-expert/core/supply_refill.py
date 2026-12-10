"""supply_refill (supply-refill-1116): keep the next Stage A clusters fed. Vincent 2026-11-16 "Ok" to:
  Q1 the creators feeding the next 3 Stage A clusters get re-scraped too (R-SOURCE-RESULTS amended; capped at 3 clusters);
  Q2 Apify finds related creators once he adds APIFY_TOKEN (core/apify_intake.py, unchanged);
  Q3 one card per short cluster, at most once a week.
New creators are still never added by the machine (Vincent 2026-11-06 "Automatic creator discovery only when i do it",
R-ADD-SOURCES): the card tells Vincent / Elle what format to look for and links the Sourcing add box.

Short = the same rule as the System Tracker's stagea_ready box: a live discovered cluster, not archived, not held old/keep, not in
Production, with fresh sources (usable - in_use) under its threshold (14). Closest to ready first.
Feeders = the founding example creators of the first max_clusters short clusters that are already on our watchlist, max
per_cluster each. core/source_supply.py adds them to the recurring scrape list; core/source_allocation.rescrape_gate allows them.
    python3 -m core.supply_refill [--cards] [--dry]
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:   # coder-1126: next_short imports cluster_bank before weekly_cards adds this
    sys.path.insert(0, str(ROOT / "core"))
OWN = Path(os.environ.get("SUPPLY_REFILL_STATE_DIR") or STATE) / "supply_refill.json"
MAX_CLUSTERS, PER_CLUSTER = 3, 4
WORDS = 'Vincent 2026-11-16 "Ok" (Q1 re-scrape the next 3 Stage A clusters\' creators, Q3 one card per short cluster a week)'


def _j(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _h(x) -> str:
    return str(x or "").strip().lstrip("@").lower()


_MEMO = {"at": 0.0, "v": None}


def sources() -> dict:
    """The four files this reads, cached 60 s (rescrape_gate asks once per watchlist creator)."""
    import time
    if _MEMO["v"] is not None and time.time() - _MEMO["at"] < 60:
        return _MEMO["v"]
    _MEMO.update(at=time.time(), v=_sources())
    return _MEMO["v"]


def _sources() -> dict:
    ws = _j(STATE / "research_workspace.json", {})
    return {"source_clusters": _j(STATE / "source_clusters.json", {}), "source_supply": (_j(STATE / "source_supply.json", {}) or {}).get("clusters") or {},
            "stage_a_hold": _j(STATE / "stage_a_hold.json", {}), "workspace": (ws.get("creators") if isinstance(ws, dict) else None) or {}}


def next_short(src: dict | None = None) -> list[dict]:
    src = src or sources()
    sc, sup, hold = src.get("source_clusters") or {}, src.get("source_supply") or {}, src.get("stage_a_hold") or {}
    import cluster_bank as CB   # upbank-1125: per-model hold; this view has no model = held for every live model
    skip = CB.held_all(hold) | CB.kept(hold)
    skip |= {str(k).upper() for k in (sc.get("archived") or {})}
    try:   # vert_finish setting vert_feeders (R-CLUSTER-BIRTH, R-BANK-GATE "the 6-once need for a next Stage A is retired"); off = as before
        import verticals as _VT
        _vf = _VT.finish_on("vert_feeders")
    except Exception:  # noqa: BLE001
        _vf = False
    out = []
    for cid, row in (sc.get("discovered") or {}).items():
        if not isinstance(row, dict) or not row.get("live") or str(cid).upper() in skip:
            continue
        v = sup.get(cid) or {}
        if v.get("production"):
            continue
        if _vf and str(cid).upper() not in _VT.verticals():   # vert_finish vert_feeders: open ground and variations are no next Stage A
            continue
        have, need = (v.get("usable") or 0) - (v.get("in_use") or 0), int(v.get("threshold") or 14)
        if have < need:
            out.append({"cluster": cid, "have": have, "need": need, "name": row.get("name") or "", "dna": row.get("dna") or {},
                        "examples": [e.get("handle") for e in row.get("examples") or [] if isinstance(e, dict) and e.get("handle")]})
    return sorted(out, key=lambda s: (-s["have"], s["cluster"]))


def feeders(src: dict | None = None, max_clusters: int = MAX_CLUSTERS, per_cluster: int = PER_CLUSTER) -> list[str]:
    """Watchlist handles (no @, lower case) that founded the first max_clusters short clusters."""
    src = src or sources()
    ws = {_h(k) for k in (src.get("workspace") or {})}
    out: list[str] = []
    for s in next_short(src)[:max_clusters]:
        n = 0
        for h in s["examples"]:
            h = _h(h)
            if h in ws and h not in out and n < per_cluster:
                out.append(h)
                n += 1
    return out


def feeder_clusters(src: dict | None = None) -> dict:
    """handle -> the short clusters it feeds (for the gate's reason line)."""
    src = src or sources()
    fs = set(feeders(src))
    out: dict = {}
    for s in next_short(src)[:MAX_CLUSTERS]:
        for h in s["examples"]:
            if _h(h) in fs:
                out.setdefault(_h(h), []).append(s["cluster"])
    return out


def _week() -> str:
    y, w, _ = datetime.now(timezone.utc).isocalendar()
    return f"{y}-W{w:02d}"


def _card_text(s: dict, feeds: list[str]) -> tuple[str, str]:
    d = s.get("dna") or {}
    more = s["need"] - s["have"]
    title = f"{s['cluster']} needs {more} more sources for Stage A: add creators who post this format"
    look = "; ".join(f"{k.replace('_', ' ')}: {d[k]}" for k in ("hook", "situation", "central_action", "payoff") if d.get(k))
    details = (f"{s['cluster']}{(' · ' + s['name']) if s.get('name') else ''} has {s['have']} of {s['need']} fresh sources.\n"
               f"Look for creators who post this again and again: {look or 'see the cluster card'}.\n"
               f"Already re-scraped for it: {', '.join('@' + h for h in feeds) or 'none on our watchlist'}.\n"
               f"Add creators on the Sourcing page (#sourcing, Add sources, target {s['cluster']}). Only Vincent or Elle add creators; "
               f"nothing is added automatically. Related creators from Apify join this card once APIFY_TOKEN is set.\n{WORDS}")
    return title, details


def _default_card(owner: str, title: str, details: str, key: str):
    sys.path.insert(0, str(ROOT / "core"))
    import auto_verdict as AV
    return AV._card("custom", owner, title, details, "", key, True)


def weekly_cards(src: dict | None = None, make_card=None, week: str | None = None, live: bool = True) -> list[dict]:
    """One card per short cluster (first MAX_CLUSTERS), at most once per ISO week each."""
    src = src or sources()
    week = week or _week()
    st = _j(OWN, {})
    sent = st.setdefault("sent", {})
    fc = feeder_clusters(src)
    out = []

    def _save():   # READY 1130: saved after every card, so a run killed by its timeout keeps the cards it made
        st["sent"] = dict(sorted(sent.items())[-200:])
        OWN.parent.mkdir(parents=True, exist_ok=True)
        tmp = OWN.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
        os.replace(tmp, OWN)

    try:
        import supply_need as _SN   # READY 1130: the one supply rule (BIRTHGATE): a cluster that is not a vertical asks nobody
        not_vertical = _SN._not_vertical
    except Exception:  # noqa: BLE001
        not_vertical = lambda k: False  # noqa: E731
    for s in [x for x in next_short(src) if not not_vertical(x["cluster"])][:MAX_CLUSTERS]:
        key = f"supply-{s['cluster']}-{week}"
        if key in sent:
            continue
        feeds = [h for h, cl in fc.items() if s["cluster"] in cl]
        title, details = _card_text(s, feeds)
        row = {"key": key, "cluster": s["cluster"], "title": title}
        if live:
            try:
                r = (make_card or _default_card)("ceo", title, details, key)
                row["card"] = (r or {}).get("id")
                sent[key] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "card": row["card"]}
                _save()
            except Exception as exc:  # noqa: BLE001 - tried again next run
                row["error"] = str(exc)[:200]
        out.append(row)
    if live:
        _save()
    return out


def view(src: dict | None = None) -> dict:
    """For the cockpit Supply gauge: next Stage A clusters x/14 and Production clusters' fresh sources."""
    src = src or sources()
    sup = src.get("source_supply") or {}
    prod = [{"cluster": k, "fresh": (v.get("usable") or 0) - (v.get("in_use") or 0), "need": int(v.get("threshold") or 14)}
            for k, v in sorted(sup.items()) if isinstance(v, dict) and v.get("production")]
    return {"next": next_short(src)[:MAX_CLUSTERS], "production": prod, "feeders": feeders(src)}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cards:
        print(json.dumps(weekly_cards(live=not a.dry), indent=1, ensure_ascii=False))
    else:
        v = view()
        print(json.dumps({"next": [{k: s[k] for k in ("cluster", "have", "need", "examples")} for s in v["next"]],
                          "production": v["production"], "feeders": v["feeders"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
