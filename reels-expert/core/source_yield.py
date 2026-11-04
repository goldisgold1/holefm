"""Source-creator yield loop (owner 2026-10-20): which market creators' Reels give us strong / qualified ECs.

Joins each Test read row (ec_id) to its Episode Card's source Reel (workspace.source_url -> creator handle) and counts,
per creator: ECs tested, Reels read, attention passes (Views >= 1.5x the Test's baseline median, skip <= 40%), and
reach-weighted organic US. Research should look first at creators whose ECs keep passing. Reads only.

v226 (task_v226 item 8; Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops"): a read row without ec_id is
mapped by its own Reel URL when the data allows: an Episode Card variant whose published_url (or publication_sync.url) is
that Reel, or a reel_lineage record with that reel_url + execution_concept_id. Nothing is guessed; the rest stay unmapped
and are listed by unmapped_list() (one owner card).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def creator_of(url) -> str | None:
    m = re.search(r"instagram\.com/([A-Za-z0-9_.]+)/reels?/", str(url or ""))
    return m.group(1).lower() if m else None


def shortcode(url) -> str | None:
    m = re.search(r"/reels?/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


def reel_ec_map(cards: list[dict], lineage: list[dict] | None = None) -> dict:
    """{own Reel shortcode: EC id} from recorded data only (EC variant published URLs, reel lineage)."""
    out = {}
    for c in cards:
        if not isinstance(c, dict):
            continue
        for v in c.get("variants") or []:
            if not isinstance(v, dict):
                continue
            for u in (v.get("published_url"), (v.get("publication_sync") or {}).get("url")):
                sc = shortcode(u)
                if sc:
                    out.setdefault(sc, c.get("id"))
    for r in lineage or []:
        sc = shortcode((r or {}).get("reel_url"))
        if sc and r.get("execution_concept_id"):
            out.setdefault(sc, r["execution_concept_id"])
    return out


def _lineage() -> list[dict]:
    try:
        d = json.loads((ROOT / "state" / "reel_lineage.json").read_text(encoding="utf-8"))
        return (d.get("records") or []) if isinstance(d, dict) else []
    except (OSError, ValueError):
        return []


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build(tests: list[dict] | None = None, cards: list[dict] | None = None, lineage: list[dict] | None = None,
          detail: bool = False) -> dict:
    if tests is None:
        raw = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        tests = raw if isinstance(raw, list) else raw.get("campaigns", [])
    if cards is None:
        d = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8"))
        cards = d.get("cards", d) if isinstance(d, dict) else d
    src = {c.get("id"): creator_of((c.get("workspace") or {}).get("source_url")) for c in cards if isinstance(c, dict)}
    by_reel = reel_ec_map(cards, _lineage() if lineage is None else lineage)
    per, unmapped, mapped_by_url, left = {}, 0, 0, []
    for t in tests:
        if not isinstance(t, dict) or t.get("evidence_domain") not in (None, "reel"):
            continue
        base = _num(((t.get("ofm_metrics") or {}).get("attention_baseline") or {}).get("views_median"))
        for r in (t.get("qualification_read") or {}).get("rows") or []:
            if r.get("status") == "removed":
                continue
            ec = r.get("ec_id")
            if not ec and by_reel.get(shortcode(r.get("reel_url"))):
                ec = by_reel[shortcode(r.get("reel_url"))]
                mapped_by_url += int(bool(src.get(ec)))
            who = src.get(ec)
            if not who:
                unmapped += 1
                left.append({"test_id": t.get("id"), "n": r.get("n"), "reel_url": r.get("reel_url"), "ec_id": ec,
                             "why": "EC has no source Reel URL" if ec else "no EC recorded for this Reel"})
                continue
            r = {**r, "ec_id": ec}
            e = per.setdefault(who, {"creator": who, "ecs": set(), "tests": set(), "reels": 0, "attention_pass": 0,
                                     "attention_judged": 0, "us_num": 0.0, "us_den": 0.0})
            e["ecs"].add(r.get("ec_id")); e["tests"].add(t.get("id")); e["reels"] += 1
            v, skip = _num(r.get("views")), _num(r.get("skip_pct"))
            if base and v is not None and skip is not None:
                e["attention_judged"] += 1
                e["attention_pass"] += int(v >= 1.5 * base and skip <= 40)
            reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
            if reach is not None and us is not None:
                e["us_num"] += reach * us / 100; e["us_den"] += reach
    rows = []
    for e in per.values():
        rows.append({"creator": e["creator"], "ecs": len(e["ecs"]), "tests": sorted(e["tests"]), "reels": e["reels"],
                     "attention_pass_rate": round(100 * e["attention_pass"] / e["attention_judged"]) if e["attention_judged"] else None,
                     "usr_pct": round(100 * e["us_num"] / e["us_den"], 1) if e["us_den"] else None})
    rows.sort(key=lambda x: (-(x["attention_pass_rate"] or -1), -(x["usr_pct"] or -1), -x["reels"]))
    out = {"creators": rows, "unmapped_reels": unmapped, "mapped_by_reel_url": mapped_by_url,
            "rule": "Look first at creators whose ECs keep passing attention with US >= 30%; never judge on 1 Reel.",
            "status": "ok" if rows else "needs_data"}
    if detail:
        out["unmapped"] = left
    return out


def unmapped_list(data: dict | None = None) -> dict:
    """ONE owner card for the Reels whose source creator cannot be read from recorded data (title + details < 8000)."""
    left = (data or build(detail=True)).get("unmapped") or []
    by = {}
    for x in left:
        by.setdefault((x["test_id"], x["why"]), []).append(x)
    lines = []
    for (tid, why), xs in sorted(by.items()):
        lines.append(f"{tid} ({len(xs)} Reels, {why}): " + ", ".join(
            f"#{x.get('n')} {shortcode(x.get('reel_url')) or x.get('reel_url')}" for x in xs))
    details = ("v226 (task_v226 item 8): these Test Reels have no Episode Card / source Reel on record, so the source-creator"
               " yield loop cannot count them. Nothing was guessed. To map one, record its EC on the Test read row (ec_id)"
               " or the EC variant's published URL; camp_0012 / camp_0014 also wait on the open CONFIRM_REEL_MAPPING card."
               " Early Tests made before EC tracking can stay unmapped (they are only missing from the creator yield, not"
               " from the Test results).\n" + "\n".join(lines))
    return {"title": f"Map {len(left)} Test Reels to their source EC (or leave unmapped)"[:200], "details": details[:7900],
            "count": len(left)}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
