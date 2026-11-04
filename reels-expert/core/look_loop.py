"""Look loop (owner 2026-10-20): learn which outfits and backgrounds win organic US % and views, promote the winners into
the USR package (the original-frame / composite mode) and, once proven across Tests, propose them for the Brand Core.

The flow the owner described:
1. Discovery - swap mode (1:1 competitor frame) keeps the source's outfit and background. Each Reel's kept look is its
   outfit/background element in the USR result history (core/usr_evidence.py), ideally linked to a USR library item
   (adopt(): a candidate item with origin = the competitor Reel). Swap + USR outfit tests our outfit in a proven scene.
2. Score - daily: Reels pooled per look (library item, else the normalized description); reach-weighted US %, a
   reach-aware 95% lower bound, views against the account's median.
3. Recommend - promote a winning look into the package (the owner approves it in the USR library), test a promising
   one more, avoid a losing one (dot's kept-look audit reads this list), describe looks still unknown on measured Reels.
4. Shift - per account, how much to make with swap (discovery) vs composite (our own original frames).
5. Brand Core - a look that wins across 2+ Tests is proposed for the Brand Core wardrobe / world (owner decision).
Cold start: when an account has no winners, competitor looks observed on EC cards are offered as seeds, clearly a
hypothesis (us_fit is an AI culture-fit guess, never measured US %).

Signal rule (discovery, looser than the positive library on purpose): a Reel counts when its US % was measured on at
least 100 reach (Instagram shows geography from 100 reach, owner rule). Tracking and read-age gaps are shown, not
blocking. The strict positive library (usr_evidence.positive_library) is unchanged. Correlation, not cause: language,
audio and CTA came from the source too. Nothing here approves, maps, spends, schedules or publishes.
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

try:
    from . import usr_evidence as E
    from . import usr_library as L
except ImportError:
    import usr_evidence as E
    import usr_library as L

ROOT = Path(__file__).resolve().parent.parent
FAMILIES = ("outfit", "background")
MIN_REACH = 100                 # geography shows from 100 reach (owner rule)
WIN_USR, AVOID_USR = 30.0, 25.0
WIN_REELS = 3                   # measurable Reels before a look can be promoted
WIN_STORIES = 2                 # from at least 2 different source stories (owner 2026-10-20: separate the look from the story)
VIEWS_FLOOR = 0.8               # a winner must not cost reach: median views >= 0.8x the account median
STOP = {"a", "an", "the", "and", "with", "in", "on", "of", "her", "she", "is", "at", "to", "for"}
ORIGINS = ("owned", "competitor", "discovered")


def _norm(text: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in STOP]
    return " ".join(sorted(set(words)))[:200]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _items() -> dict:
    """item_id -> {package_id, family, item} for every library item."""
    out = {}
    for pid, lib in (L._read().get("libraries") or {}).items():
        for fam, f in (lib.get("families") or {}).items():
            for it in f.get("items") or []:
                out[it["id"]] = {"package_id": pid, "family": fam, "item": it}
    return out


def _entries() -> list[dict]:
    return list((E._store(L._read()).get("reels") or {}).values())


def _reading(entry):
    r = E.current(entry) or {}
    usr, reach, views = _num(r.get("us_pct")), _num(r.get("reach")), _num(r.get("views"))
    return {"usr": usr, "reach": reach, "views": views, "measurable": usr is not None and (reach or 0) >= MIN_REACH,
            "captured_at": r.get("captured_at")}


def _story(entry):
    """Which source story a Reel tells: its source Reel, else its EC (one EC = one story)."""
    c = entry.get("context") or {}
    for k in ("source_reel", "ec_id"):
        v = c.get(k)
        if v and v != "unknown":
            return f"{k}:{v}"
    return None


def score(profile_id: str | None = None, cluster: str | None = None) -> dict:
    entries = [e for e in _entries() if (not profile_id or e.get("profile_id") == profile_id)
               and (not cluster or (e.get("context") or {}).get("cluster") == cluster)]
    items = _items()
    acct_views = {}
    for e in _entries():
        v = _reading(e)["views"]
        if v is not None:
            acct_views.setdefault(e.get("profile_id"), []).append(v)
    acct_median = {k: statistics.median(v) for k, v in acct_views.items() if v}
    looks = {f: {} for f in FAMILIES}
    describe = []
    for e in entries:
        rd = _reading(e)
        el = e.get("elements") or {}
        for fam in FAMILIES:
            x = el.get(fam) or {}
            if not x.get("known"):
                if rd["measurable"]:
                    describe.append({"profile_id": e.get("profile_id"), "reel_url": e.get("reel_url"), "family": fam,
                                     "account": (e.get("context") or {}).get("account"), "usr": rd["usr"], "reach": rd["reach"]})
                continue
            key = ("item:" + x["item_id"]) if x.get("item_id") and x["item_id"] in items else ("text:" + _norm(x.get("value")))
            g = looks[fam].setdefault(key, {"key": key, "family": fam, "labels": set(), "rows": []})
            g["labels"].add(str(x.get("value"))[:160])
            g["rows"].append((e, rd))
    out = {}
    for fam, groups in looks.items():
        rows_out = []
        for key, g in groups.items():
            meas = [(e, r) for e, r in g["rows"] if r["measurable"]]
            reach = sum(r["reach"] for _, r in meas)
            us = sum(r["reach"] * r["usr"] / 100 for _, r in meas)
            w = us / reach * 100 if reach else None
            lower = E._wilson_lower((w or 0) / 100, reach) if reach else None
            ratios = [r["views"] / acct_median[e.get("profile_id")] for e, r in g["rows"]
                      if r["views"] is not None and acct_median.get(e.get("profile_id"))]
            vr = round(statistics.median(ratios), 2) if ratios else None
            above = sum(1 for _, r in meas if r["usr"] > WIN_USR)
            tests = sorted({(e.get("context") or {}).get("test_id") for e, _ in g["rows"] if (e.get("context") or {}).get("test_id")})
            stories = {_story(e) for e, _ in meas} - {None}
            if not meas:
                verdict = "unscored"
            elif w > WIN_USR and len(meas) >= WIN_REELS and above >= 2 and len(stories) >= WIN_STORIES and (vr is None or vr >= VIEWS_FLOOR):
                verdict = "winner"
            elif w > WIN_USR:
                verdict = "promising"
            elif len(meas) >= 2 and w < AVOID_USR:
                verdict = "avoid"
            else:
                verdict = "mixed"
            info = items.get(key[5:]) if key.startswith("item:") else None
            it = (info or {}).get("item") or {}
            rows_out.append({
                "key": key, "family": fam, "label": it.get("label") or sorted(g["labels"])[0],
                "descriptions": sorted(g["labels"])[:5], "item_id": it.get("id"), "package_id": (info or {}).get("package_id"),
                "item_status": it.get("status"), "origin": it.get("origin"), "brand_core_fit": it.get("brand_core_fit"),
                "reels": len(g["rows"]), "measurable": len(meas), "above_30": above, "total_reach": round(reach),
                "reach_weighted_usr": round(w, 1) if w is not None else None,
                "usr_lower_bound_95": round(lower * 100, 1) if lower is not None else None,
                "views_vs_account_median": vr, "tests": tests, "stories": len(stories),
                "accounts": sorted({(e.get("context") or {}).get("account") or e.get("profile_id") for e, _ in g["rows"]}),
                "verdict": verdict,
                "evidence": [{"reel_url": e.get("reel_url"), "account": (e.get("context") or {}).get("account"),
                              "test_id": (e.get("context") or {}).get("test_id"), "usr": r["usr"], "reach": r["reach"],
                              "views": r["views"]} for e, r in g["rows"]][:12]})
        order = {"winner": 0, "promising": 1, "mixed": 2, "avoid": 3, "unscored": 4}
        rows_out.sort(key=lambda r: (order[r["verdict"]], -(r["usr_lower_bound_95"] or 0), -r["reels"]))
        out[fam] = rows_out
    return {"looks": out, "describe": describe[:40], "describe_total": len(describe)}


def _seeds(limit=12) -> list[dict]:
    """Cold start: competitor looks observed on EC cards (source Reels), ranked by the creator's us_fit (AI guess)."""
    try:
        cards = json.loads((ROOT / "state" / "episode_cards.json").read_text(encoding="utf-8"))
        comp = json.loads((ROOT / "state" / "competitors.json").read_text(encoding="utf-8")).get("accounts") or {}
    except (OSError, ValueError):
        return []
    cards = cards.get("cards") if isinstance(cards, dict) and "cards" in cards else cards
    cards = list(cards.values()) if isinstance(cards, dict) else (cards or [])
    seen, out = set(), []
    for c in cards:
        rec = (c or {}).get("usr_recipe") or {}
        src = rec.get("source") or {}
        m = re.search(r"instagram\.com/([^/]+)/reel", str(src.get("url") or ""))
        handle = "@" + m.group(1) if m else None
        us_fit = _num(((comp.get(handle) or {}).get("niche") or {}).get("us_fit_avg")) if handle else None
        baseline = _num((comp.get(handle) or {}).get("baseline")) if handle else None
        for fam in FAMILIES:
            obs = (rec.get(fam) or {}).get("source_observed")
            text = obs[0] if isinstance(obs, list) and obs else obs if isinstance(obs, str) else None
            if not text or _norm(text) in seen:
                continue
            seen.add(_norm(text))
            out.append({"family": fam, "label": str(text)[:160], "source_reel": src.get("url"), "handle": handle,
                        "us_fit": us_fit, "creator_baseline_views": baseline, "basis": "hypothesis: seen on a competitor source Reel; us_fit is an AI culture-fit"
                                                    " guess, not measured US %"})
    out.sort(key=lambda s: (-(s["us_fit"] or 0), -(s["creator_baseline_views"] or 0)))
    return out[:limit]


def _mode_advice(looks: dict) -> dict:
    ready = {f: [r for r in looks[f] if r["verdict"] == "winner" and r["item_status"] in L.READY] for f in FAMILIES}
    win = {f: [r for r in looks[f] if r["verdict"] == "winner"] for f in FAMILIES}
    if len(ready["outfit"]) >= 2 and len(ready["background"]) >= 2:
        mode, swap = "composite_first", 30
        why = "2+ proven, approved outfits and backgrounds: make most first frames as originals; keep some swaps to keep discovering"
    elif ready["outfit"] or ready["background"] or win["outfit"] or win["background"]:
        mode, swap = "mixed", 50
        why = "some winning looks: half swap (discovery), half composite with the winners (approve them in the USR library first)"
    else:
        mode, swap = "swap_discovery", 80
        why = "no proven looks yet: mostly 1:1 swaps of competitor frames to discover what wins US %"
    return {"suggested": mode, "swap_share_pct": swap, "composite_share_pct": 100 - swap, "why": why,
            "ready_winners": {f: [r["label"] for r in ready[f]] for f in FAMILIES}}


def build(profile_id: str | None = None, cluster: str | None = None) -> dict:
    s = score(profile_id, cluster)
    looks = s["looks"]
    recs = []
    for fam in FAMILIES:
        for r in looks[fam]:
            base = {"family": fam, "label": r["label"], "item_id": r["item_id"], "package_id": r["package_id"],
                    "usr": r["reach_weighted_usr"], "reels": r["measurable"], "views_vs_median": r["views_vs_account_median"]}
            if r["verdict"] == "winner" and r["item_status"] not in L.READY:
                recs.append({**base, "kind": "promote", "priority": 1,
                             "title": f"Add {fam} '{r['label']}' to the USR package",
                             "why": f"USR {r['reach_weighted_usr']}% over {r['measurable']} measurable Reels ({r['above_30']} above 30%)"
                                    + (f", views {r['views_vs_account_median']}x the account median" if r["views_vs_account_median"] else ""),
                             "how": ("approve it: marketing_usr_library_item_save status approved (owner)" if r["item_id"] else
                                     "first marketing_look_adopt (makes it a library item), then the owner approves it")})
            elif r["verdict"] == "promising":
                recs.append({**base, "kind": "test_more", "priority": 2, "title": f"Test {fam} '{r['label']}' again",
                             "why": f"USR {r['reach_weighted_usr']}% on {r['measurable']} measurable Reel(s) from {r['stories']} source "
                                    f"story/stories; a winner needs {WIN_REELS} Reels from {WIN_STORIES}+ stories",
                             "how": "use it in the next swap (keep source) or swap + USR outfit job"})
            elif r["verdict"] == "avoid":
                recs.append({**base, "kind": "avoid", "priority": 3, "title": f"Avoid {fam} '{r['label']}'",
                             "why": f"USR {r['reach_weighted_usr']}% over {r['measurable']} measurable Reels",
                             "how": "kept-look audit: verdict low for similar looks"})
            if r["verdict"] == "winner" and len(r["tests"]) >= 2 and ((r["brand_core_fit"] or {}).get("status") != "accepted"):
                recs.append({**base, "kind": "brand_core", "priority": 2,
                             "title": f"Propose {fam} '{r['label']}' for the Brand Core {'wardrobe' if fam == 'outfit' else 'world'}",
                             "why": f"won across {len(r['tests'])} Tests ({', '.join(r['tests'])})",
                             "how": "owner decides; record it on the item (marketing_look_adopt brand_core_fit) - a Brand Core change needs the owner"})
    if s["describe_total"]:
        recs.append({"kind": "describe", "priority": 2, "title": f"Describe the look of {s['describe_total']} measured Reel part(s)",
                     "why": "their US % is measured but the outfit/background was never recorded, so they teach nothing yet",
                     "how": "watch the Reel; marketing_usr_evidence_record with elements.outfit / elements.background "
                            "(the same reading again only adds the elements), or marketing_look_adopt to link a library item"})
    seeds = _seeds() if not any(r["verdict"] in ("winner", "promising") for f in FAMILIES for r in looks[f]) else []
    if seeds:
        recs.append({"kind": "seed", "priority": 3, "title": f"{len(seeds)} competitor looks to try first (cold start)",
                     "why": "no winning looks yet", "how": "add the best as candidates (marketing_look_adopt with origin competitor) and use swap jobs"})
    recs.sort(key=lambda r: r["priority"])
    return {"profile_id": profile_id, "cluster": cluster, "looks": looks, "recommendations": recs,
            "mode_advice": _mode_advice(looks), "describe": s["describe"], "seeds": seeds,
            "rules": {"signal": f"US % measured on >= {MIN_REACH} reach", "winner": f"reach-weighted USR > {WIN_USR:g}% on >= {WIN_REELS} "
                      f"measurable Reels from >= {WIN_STORIES} different source stories, 2+ above {WIN_USR:g}%, views >= {VIEWS_FLOOR}x the account median",
                      "avoid": f"< {AVOID_USR:g}% on 2+ measurable Reels", "note": E.ATTRIBUTION_NOTE,
                      "never": "The loop never approves, maps, spends or publishes; the owner approves promotions and Brand Core changes."}}


def adopt(*, profile_id: str | None = None, reel_url: str | None = None, family: str, package_id: str,
          item_id: str | None = None, item: dict | None = None, origin: dict | None = None, brand_core_fit: dict | None = None,
          from_ec: str | None = None, test_id: str | None = None, qa_passed: bool = False, actor: str = "dot") -> dict:
    """Make a look a USR library item (new candidate, or an existing item) and, when a Reel is given, link that Reel's
    outfit/background element to it so its results pool under the item.
    from_ec: keep the competitor's look of that EC (swap mode) - the item is built from the EC's source Reel (its observed
    outfit / background and the frame that shows it), origin competitor. qa_passed: the dot checked the picture shows the
    look clearly (needed before the EC can be mapped). Never sets approved: that is the owner's call for winners."""
    if family not in FAMILIES:
        raise ValueError("family is outfit or background")
    if from_ec:
        try:
            from . import ec_board as B
        except ImportError:
            import ec_board as B
        card = B._card(from_ec)
        if not card:
            raise ValueError("EC not found")
        comp = B._competitor_row(card)
        cell = comp["cells"].get("outfit" if family == "outfit" else "setting_background") or {}
        if not cell.get("value"):
            raise ValueError("the competitor's " + family + " is not described yet: run the analyzer on this EC "
                             "(marketing_ec_read_request) or pass item with a label")
        item = {"label": str(cell["value"])[:110], "description": str(cell["value"])[:2000],
                **({"asset_ref": cell["frame"]} if cell.get("frame") else {}), **(item or {})}
        origin = origin or {"kind": "competitor", "handle": comp.get("creator") or "", "reel_url": comp.get("url") or "",
                            "note": f"kept from the source of {from_ec}"}
    if origin is not None:
        if not isinstance(origin, dict) or origin.get("kind") not in ORIGINS:
            raise ValueError("origin.kind is owned, competitor or discovered")
        origin = {k: str(origin.get(k) or "")[:300] for k in ("kind", "handle", "reel_url", "note")}
    if brand_core_fit is not None:
        if not isinstance(brand_core_fit, dict) or brand_core_fit.get("status") not in ("proposed", "accepted", "rejected"):
            raise ValueError("brand_core_fit.status is proposed, accepted or rejected")
        brand_core_fit = {k: str(brand_core_fit.get(k) or "")[:300] for k in ("bc_id", "status", "note", "decided_by")}
    with L._locked():
        data = L._read()
        if package_id not in data["libraries"] and not L._versions(package_id):
            raise ValueError("USR thesis not found")
        lib = L._library(data, package_id, create=True)
        items = lib["families"][family]["items"]
        entry = None
        if reel_url:
            want = E.RLN.canonical_url(reel_url)
            entry = next((x for x in (E._store(data)["reels"]).values()
                          if x.get("profile_id") == profile_id and E.RLN.canonical_url(x.get("reel_url")) == want), None)
            if entry is None:
                raise ValueError("that Reel has no USR evidence yet: record its reading first (marketing_usr_evidence_record)")
        if item_id:
            row = next((i for i in items if i["id"] == item_id), None)
            if row is None:
                raise ValueError("item not found in that thesis and family")
            action = "linked"
        else:
            raw = dict(item or {})
            if not raw.get("label") and entry and ((entry.get("elements") or {}).get(family) or {}).get("known"):
                raw["label"] = entry["elements"][family]["value"][:120]
            raw.pop("status", None)                       # adopt never approves
            if qa_passed:
                raw["status"] = "qa_passed"
            row = L._clean_item(raw, None, False)
            same = next((i for i in items if i["label"].lower() == row["label"].lower() and not i.get("archived")), None)
            if same:
                row, action = same, "matched"
            else:
                row.update(id=f"{family}_{L.secrets.token_hex(4)}", archived=False, created_at=L._now(), created_by=str(actor)[:80])
                items.append(row)
                action = "added"
        if qa_passed and row.get("status") == "candidate":
            row["status"] = "qa_passed"
        if origin:
            row["origin"] = origin
        if brand_core_fit:
            row["brand_core_fit"] = {**brand_core_fit, "at": L._now()}
        if entry is not None:
            el = (entry.get("elements") or {}).get(family) or {}
            entry.setdefault("elements", {})[family] = {
                **(el if el.get("known") else {"known": True, "value": row["label"], "locked": False}),
                "item_id": row["id"], "source": (el.get("source") if el.get("known") else "look adopt") or "look adopt",
                "source_ref": el.get("source_ref") or {"package_id": package_id, "item_id": row["id"]}}
            entry.setdefault("history", []).append({"at": L._now(), "by": str(actor)[:80], "event": f"look_{family}_linked",
                                                    "item_id": row["id"]})
        lib["revision"] = int(lib["revision"]) + 1
        lib["updated_at"] = L._now()
        lib.setdefault("history", []).append({"revision": lib["revision"], "at": lib["updated_at"], "actor": str(actor)[:80],
                                              "event": "look_adopted", "family": family, "item_id": row["id"], "action": action})
        lib["history"] = lib["history"][-300:]
        L._write(data)
        return {"item": row, "action": action, "package_id": package_id, "revision": lib["revision"],
                "linked_reel": entry.get("id") if entry else None}


# ---------------------------------------------------------------------------------------------- analyzer -> evidence
LOOK_FIELDS = {"outfit": "outfit", "background": "setting_background"}


def feed_from_observation(rec: dict, *, actor: str = "analyzer") -> dict:
    """Owner 2026-10-20: every analyzed Reel records its look. Copy the analyzer's observed outfit / background of OUR
    posted Reel into that Reel's USR evidence (only where the evidence does not know it yet; a known value is never
    overwritten). Source Reels (stage 'source') are not our results and are skipped."""
    if not rec or rec.get("stage") == "source":
        return {"linked": 0}
    codes = set(rec.get("posts") or [])
    if not codes:
        return {"linked": 0}
    linked = 0
    with L._locked():
        data = L._read()
        for entry in (E._store(data).get("reels") or {}).values():
            m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{2,})", str(entry.get("reel_url") or ""))
            if not m or m.group(1) not in codes:
                continue
            for fam, field in LOOK_FIELDS.items():
                el = (entry.get("elements") or {}).get(fam) or {}
                obs = (rec.get("observed") or {}).get(field) or {}
                if el.get("known") or obs.get("status") not in ("observed", "inferred") or not str(obs.get("value") or "").strip():
                    continue
                entry.setdefault("elements", {})[fam] = {"known": True, "value": str(obs["value"]).strip()[:500], "locked": False,
                                                         "provisional": True,      # the dot's mapped USR item replaces it
                                                         "source": f"analyzer {rec.get('id')} (AI draft)", "item_id": None,
                                                         "source_ref": {"observation_id": rec.get("id"), "evidence": (obs.get("evidence") or [])[:2]}}
                entry.setdefault("history", []).append({"at": L._now(), "by": actor, "event": f"look_{fam}_from_analyzer",
                                                        "observation_id": rec.get("id")})
                linked += 1
        if linked:
            L._write(data)
    return {"linked": linked}


def backfill_observations() -> dict:
    """Link every existing analyzer read (safe to re-run)."""
    try:
        recs = json.loads((ROOT / "state" / "reel_observations.json").read_text(encoding="utf-8")).get("records") or {}
    except (OSError, ValueError):
        recs = {}
    return {"linked": sum(feed_from_observation(r).get("linked", 0) for r in recs.values()), "records": len(recs)}
