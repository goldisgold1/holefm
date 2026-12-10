"""Source-creator yield loop (owner 2026-10-20): which market creators' Reels give us strong / qualified ECs.

Joins each Test read row (ec_id) to its Episode Card's source Reel (workspace.source_url -> creator handle) and counts,
per creator: ECs tested, Reels read, attention passes (Views >= 1.5x the Test's baseline median, skip <= 40%), and
reach-weighted organic US. Research should look first at creators whose ECs keep passing. Reads only.

v226 (task_v226 item 8; Vincent 2026-10-28 22:56 ICT "Ok call claude to close all the loops"): a read row without ec_id is
mapped by its own Reel URL when the data allows: an Episode Card variant whose published_url (or publication_sync.url) is
that Reel, or a reel_lineage record with that reel_url + execution_concept_id. Nothing is guessed; the rest stay unmapped
and are listed by unmapped_list() (one owner card).

sourcing2-1202 H17-fix (Dec 2; finish list: "Join each posted Reel to its source Reel through the card's source_url and the ledger's
source_video_media_id"): every RECORDED route is used, in this order, and still nothing is guessed:
  Reel -> card: the read row's ec_id; the card variant / lineage by Reel URL; the post record (state/reel_posts.json) by Zernio post id
                or by Reel shortcode.
  card -> source Reel: the render record's own source (state/higgsfield_step.json records: the file that was actually rendered and
                uploaded as source_video_media_id), else workspace.source_url, else the card's source_url, else its primary
                source_references.
  source Reel -> creator: the handle in the URL; the competitors/<handle>/ folder of the rendered file; the scraped Reel's creator
                (state/sourcing.json reels by shortcode). A source that is one of OUR posted Reels (a remake) is followed to that
                Reel's own source (at most 3 steps, loops stop).
creator_us() hands the source pick each creator's measured US share, only from 3+ Reels with a US read (never judge on 1 Reel).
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


def _state(name: str, default):
    try:
        return json.loads((ROOT / "state" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _posts() -> list[dict]:
    d = _state("reel_posts.json", {})
    return [p for p in ((d.get("posts") if isinstance(d, dict) else d) or []) if isinstance(p, dict)]


def _renders() -> dict:
    d = _state("higgsfield_step.json", {})
    return (d.get("records") or {}) if isinstance(d, dict) else {}


def _scraped() -> dict:
    d = _state("sourcing.json", {})
    return (d.get("reels") or {}) if isinstance(d, dict) else {}


MAX_HOPS = 3        # a remake of a remake of our own Reel is followed this far, never further
US_MIN_READS = 3    # creator_us(): a creator's US share counts for the pick only from this many Reels with a US read


def _handle_of_path(path) -> str | None:
    m = re.search(r"/competitors/([A-Za-z0-9_.]+)/", str(path or ""))
    return m.group(1).lower() if m else None


class _Joiner:
    """Pure over its inputs: Reel -> card -> source Reel -> creator, by recorded data only."""

    def __init__(self, cards: list, by_reel: dict, posts: list, renders: dict, reels: dict, rows_by_sc: dict):
        self.cards = {c.get("id"): c for c in cards if isinstance(c, dict) and c.get("id")}
        self.by_reel = by_reel
        self.post_by_id = {p.get("zernio_post_id"): p for p in posts if p.get("zernio_post_id") and p.get("ec_id")}
        self.post_by_sc = {shortcode(p.get("post_url")): p for p in posts if shortcode(p.get("post_url")) and p.get("ec_id")}
        self.render_src = {}
        for r in (renders or {}).values():
            src = (r or {}).get("source") or {}
            if isinstance(r, dict) and r.get("ec_id") and (src.get("url") or src.get("path")):
                self.render_src.setdefault(r["ec_id"], src)
        self.reels = reels or {}
        self.rows_by_sc = rows_by_sc
        self.own = set(by_reel) | set(self.post_by_sc) | set(rows_by_sc)

    def ec_of(self, sc: str | None, post_id=None, ec=None) -> tuple:
        if ec:
            return ec, "row"
        if sc and self.by_reel.get(sc):
            return self.by_reel[sc], "card variant / lineage"
        p = self.post_by_id.get(post_id) or self.post_by_sc.get(sc)
        if p:
            return p["ec_id"], "post record"
        if sc and (self.rows_by_sc.get(sc) or {}).get("ec_id"):
            return self.rows_by_sc[sc]["ec_id"], "row"
        return None, None

    def source_of(self, ec: str) -> tuple:
        rs = self.render_src.get(ec)
        if rs:
            return rs.get("url"), rs.get("path"), "render record"
        c = self.cards.get(ec) or {}
        for u, how in (((c.get("workspace") or {}).get("source_url"), "card workspace"), (c.get("source_url"), "card")):
            if u:
                return u, None, how
        refs = [r for r in c.get("source_references") or [] if isinstance(r, dict) and r.get("url")]
        refs.sort(key=lambda r: r.get("role") != "primary")
        return (refs[0]["url"], None, "card references") if refs else (None, None, None)

    def creator(self, url, path) -> str | None:
        who = creator_of(url) or _handle_of_path(path)
        if who:
            return who
        sc = shortcode(url)
        c = str((self.reels.get(sc) or {}).get("creator") or "").strip().lower() if sc else ""
        return c or None

    def trace(self, ec: str) -> tuple:
        """-> (creator, how, why_not). Follows a remake of our own Reel to that Reel's source."""
        seen, how = set(), []
        for _ in range(MAX_HOPS + 1):
            if ec in seen:
                return None, how, "a remake of our own Reel that loops back to itself"
            seen.add(ec)
            if ec not in self.cards and ec not in self.render_src:
                return None, how, "EC not on record"
            url, path, via = self.source_of(ec)
            if not (url or path):
                return None, how, "EC has no source Reel URL"
            how.append(via)
            sc = shortcode(url)
            if sc and sc in self.own:
                nxt, _ = self.ec_of(sc)
                if not nxt:
                    return None, how, "source is our own Reel, posted before its card was recorded"
                how.append("remake of our own Reel")
                ec = nxt
                continue
            who = self.creator(url, path)
            self.last_code = sc or (Path(str(path)).stem if path else None)   # H32-fix: the exact source Reel
            return (who, how, None) if who else (None, how, "source Reel's creator not on record")
        return None, how, f"more than {MAX_HOPS} remakes deep"


def build(tests: list[dict] | None = None, cards: list[dict] | None = None, lineage: list[dict] | None = None,
          detail: bool = False, posts: list | None = None, renders: dict | None = None, reels: dict | None = None) -> dict:
    if tests is None:
        raw = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        tests = raw if isinstance(raw, list) else raw.get("campaigns", [])
    if cards is None:
        d = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8"))
        cards = d.get("cards", d) if isinstance(d, dict) else d
    by_reel = reel_ec_map(cards, _lineage() if lineage is None else lineage)
    live_rows = [(t, r) for t in tests if isinstance(t, dict) and t.get("evidence_domain") in (None, "reel")
                 for r in (t.get("qualification_read") or {}).get("rows") or [] if r.get("status") != "removed"]
    rows_by_sc = {shortcode(r.get("reel_url")): r for _, r in live_rows if shortcode(r.get("reel_url"))}
    J = _Joiner(cards, by_reel, _posts() if posts is None else posts, _renders() if renders is None else renders,
                _scraped() if reels is None else reels, rows_by_sc)
    per, unmapped, mapped_by_url, left = {}, 0, 0, []
    cov = {"rows": 0, "mapped": 0, "queue_rows": 0, "queue_mapped": 0, "by_route": {}}
    joined = []   # H32-fix: one row per traced Reel (its exact source Reel and how it did)
    for t in tests:
        if not isinstance(t, dict) or t.get("evidence_domain") not in (None, "reel"):
            continue
        base = _num(((t.get("ofm_metrics") or {}).get("attention_baseline") or {}).get("views_median"))
        for r in (t.get("qualification_read") or {}).get("rows") or []:
            if r.get("status") == "removed":
                continue
            cov["rows"] += 1
            ec, via = J.ec_of(shortcode(r.get("reel_url")), r.get("post_id"), r.get("ec_id"))
            who, how, why = J.trace(ec) if ec else (None, [], "no EC recorded for this Reel (posted outside the queue)")
            if ec:
                cov["queue_rows"] += 1
            if who and via == "card variant / lineage":
                mapped_by_url += 1
            if not who:
                unmapped += 1
                left.append({"test_id": t.get("id"), "n": r.get("n"), "reel_url": r.get("reel_url"), "ec_id": ec, "why": why})
                continue
            cov["mapped"] += 1
            cov["queue_mapped"] += 1
            route = " > ".join([via] + how)
            cov["by_route"][route] = cov["by_route"].get(route, 0) + 1
            r = {**r, "ec_id": ec}
            e = per.setdefault(who, {"creator": who, "ecs": set(), "tests": set(), "reels": 0, "attention_pass": 0,
                                     "attention_judged": 0, "us_num": 0.0, "us_den": 0.0, "us_reels": 0})
            e["ecs"].add(r.get("ec_id")); e["tests"].add(t.get("id")); e["reels"] += 1
            v, skip = _num(r.get("views")), _num(r.get("skip_pct"))
            att = None
            if base and v is not None and skip is not None:
                att = bool(v >= 1.5 * base and skip <= 40)
                e["attention_judged"] += 1
                e["attention_pass"] += int(att)
            reach, us = _num(r.get("reach")), _num(r.get("us_pct"))
            joined.append({"test_id": t.get("id"), "n": r.get("n"), "source_code": getattr(J, "last_code", None), "creator": who,
                           "attention": att, "us_pct": us, "reach": reach})
            if reach is not None and us is not None:
                e["us_num"] += reach * us / 100; e["us_den"] += reach
                e["us_reels"] += 1
    rows = []
    for e in per.values():
        rows.append({"creator": e["creator"], "ecs": len(e["ecs"]), "tests": sorted(e["tests"]), "reels": e["reels"],
                     "attention_pass_rate": round(100 * e["attention_pass"] / e["attention_judged"]) if e["attention_judged"] else None,
                     "usr_pct": round(100 * e["us_num"] / e["us_den"], 1) if e["us_den"] else None, "us_reels": e["us_reels"]})
    rows.sort(key=lambda x: (-(x["attention_pass_rate"] or -1), -(x["usr_pct"] or -1), -x["reels"]))
    cov["rate"] = round(cov["mapped"] / cov["rows"], 3) if cov["rows"] else None
    cov["queue_rate"] = round(cov["queue_mapped"] / cov["queue_rows"], 3) if cov["queue_rows"] else None
    out = {"creators": rows, "unmapped_reels": unmapped, "mapped_by_reel_url": mapped_by_url, "coverage": cov,
            "rule": "Look first at creators whose ECs keep passing attention with US >= 30%; never judge on 1 Reel.",
            "status": "ok" if rows else "needs_data"}
    if detail:
        out["unmapped"] = left
        out["rows"] = joined
    return out


def source_rows(data: dict | None = None) -> list[dict]:
    """H32-fix: every traced Reel of ours with its exact source Reel code, attention verdict (None = not judged) and US read."""
    return (data or build(detail=True)).get("rows") or []


def creator_us(data: dict | None = None, min_reads: int = US_MIN_READS) -> dict:
    """{creator: {usr_pct, us_reels}} for creators whose source Reels gave us min_reads+ Reels with a real US read (the source pick's
    input; a creator under that has no measured US share, which is missing, never 0)."""
    rows = (data or build()).get("creators") or []
    return {c["creator"]: {"usr_pct": c["usr_pct"], "us_reels": c.get("us_reels") or 0} for c in rows
            if c.get("usr_pct") is not None and (c.get("us_reels") or 0) >= min_reads}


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
