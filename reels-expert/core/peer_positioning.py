"""Peer-Positioning Priority Engine (peerpos-1210 — Vincent CEO directive Dec 10 2026).

Universal multi-model (M1, M2, M3+) positioning matcher backed by live hole.fm market data:
  Positioning = Visual Look (60%: ethnicity/race, hair colour + bangs, build/chest, ML* group)
              + Persona Archetype (40%: girl-next-door, playful, flirtatious, provocative, roleplay, skit, etc.)
  Peer Score  = Similarity(creator, model) * MarketPerformance(creator median views & engagement)

Two clean, non-blocking hooks:
  1. Stage A Vertical & Format Order (core/next_test.py): ranks Format #1 inside each Desire and
     orders Round 1 verticals so the Desire x Format where similar high-performing creators crush
     comes FIRST (instead of blindly picking the vertical with the highest raw Reel count).
  2. Source Picking (core/production_autorelease.py & core/slot_ready.py): soft-prioritizes proven
     US-safe Reels from high-performing peer-positioned creators FIRST (after R-PERSON-PICK), while
     keeping 100% of all other proven Reels in the vertical eligible (zero hard walls / zero starvation).
"""
from __future__ import annotations

import json
import math
import re
import statistics
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"

_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL_S = 120.0

_PERSONA_KEYWORDS = {
    "girl_next_door": ("girl next door", "girl-next-door", "everyday", "accessible", "relatable", "approachable", "neighbor", "next door"),
    "playful_flirt": ("playful", "flirt", "flirtatious", "tease", "teasing", "banter", "cheeky", "play along"),
    "provocative_bold": ("provocative", "boundary", "uninhibited", "sexual", "bold", "direct", "dirty", "unfiltered", "baddie", "seductress"),
    "skit_roleplay": ("skit", "roleplay", "scenario", "encounter", "pov", "dating", "protagonist", "situation"),
    "warm_girlfriend": ("girlfriend", "warm", "warmth", "comfort", "sweet", "soft", "companion", "affection", "intimate"),
    "cosplay_gamer": ("cosplay", "costume", "gamer", "anime", "goth", "schoolgirl", "bunny"),
    "campus_college": ("campus", "college", "student", "dorm", "university", "sdsu", "fiu"),
}

_CODE_RE = re.compile(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{6,20})")
_HANDLE_URL_RE = re.compile(r"instagram\.com/([A-Za-z0-9._]{2,40})/(?:reel|reels|p)/", re.I)


def _cached(key: str, loader, ttl: float = _CACHE_TTL_S):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and (now - hit[0]) < ttl:
        return hit[1]
    val = loader()
    _CACHE[key] = (now, val)
    return val


def _rjson(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _norm_ethnic(raw: str) -> str:
    s = str(raw or "").strip().lower()
    if any(w in s for w in ("latina", "latino", "hispanic", "mexican", "colombian", "socal latina", "chicana")):
        return "latina"
    if any(w in s for w in ("asian", "east asian", "korean", "chinese", "japanese", "vietnamese", "douyin", "ulzzang")):
        return "asian"
    if any(w in s for w in ("white", "caucasian", "european", "blonde american")):
        return "white"
    if any(w in s for w in ("black", "african", "ebony")):
        return "black"
    return ""


def _norm_hair(raw: str) -> tuple[str, bool | None]:
    s = str(raw or "").strip().lower()
    col = ""
    if any(w in s for w in ("jet-black", "jet black", "black hair", "dark hair", "black", "espresso")):
        col = "black"
    elif any(w in s for w in ("blonde", "honey-brown", "honey brown", "honey blonde", "light_brown", "light brown", "golden")):
        col = "blonde_light"
    elif any(w in s for w in ("red", "ginger", "auburn", "copper")):
        col = "red"
    elif any(w in s for w in ("brown", "brunette", "chestnut")):
        col = "brown"
    bangs: bool | None = None
    if any(w in s for w in ("zero bangs", "no bangs", "never bangs", "center part", "middle part", "without bangs")):
        bangs = False
    elif any(w in s for w in ("bangs", "fringe")):
        bangs = True
    return col, bangs


def _persona_tags(text: str) -> set[str]:
    low = str(text or "").lower()
    return {k for k, words in _PERSONA_KEYWORDS.items() if any(w in low for w in words)}


def model_positioning(model_id: str, *, account: str | None = None) -> dict[str, Any]:
    """Extract normalized Visual Look + Persona positioning profile for (model, optional account) from state/models.json (acctpersona-1210)."""
    mid = str(model_id or "M1").strip().upper()
    md = _cached("models_json", lambda: _rjson(STATE / "models.json", {}))
    m = (md.get("models") or {}).get(mid) or {}
    ws = m.get("workshop") or {}
    pvs = ws.get("persona_versions") or []
    look = (pvs[-1].get("look") if pvs and isinstance(pvs[-1], dict) else {}) or {}
    offer = m.get("offer") or {}

    pos_text = " ".join([
        str(offer.get("position_text") or ""),
        str(offer.get("brand_core_text") or ""),
        str(look.get("persona") or ""),
        str((ws.get("desire") or {}).get("name") or ""),
    ])
    hair_text = " ".join([
        str(m.get("hair_words") or ""),
        str((ws.get("persona") or {}).get("hairstyle") or ""),
        str(look.get("hair_colour") or ""),
    ])
    hair_avoid = str(m.get("hair_avoid") or "").lower()

    ethnic = _norm_ethnic(str(look.get("ethnic") or "") + " " + pos_text)
    if not ethnic and mid == "M1":
        ethnic = _norm_ethnic(str(offer.get("brand_core_text") or ""))
    hair_col, bangs = _norm_hair(hair_text)
    if "bangs" in hair_avoid or "fringe" in hair_avoid:
        bangs = False

    build = str(look.get("build") or "").strip().lower()
    if "curvy" in pos_text.lower() or "hourglass" in pos_text.lower():
        build = "curvy"
    chest = str(look.get("chest") or "large").strip().lower()
    ptags = _persona_tags(pos_text)
    if not ptags:
        ptags = {"girl_next_door", "playful_flirt"}

    ml_hints = set(re.findall(r"\bML\d+\b", pos_text.upper()))
    if not ml_hints:
        if ethnic == "latina":
            ml_hints = {"ML11", "ML10"}
        elif ethnic == "white" and hair_col == "blonde_light":
            ml_hints = {"ML1", "ML17"}
        elif ethnic == "asian":
            ml_hints = {"ML15", "ML14", "ML10"}

    # realpersona-1210: attach real-world Target Persona bucket from models.json / real_personas
    rp_primary, rp_secondary, rp_polish = "", "", ""
    try:
        import real_personas as _RP
        tp = _RP.get_model_target_persona(mid, state_dir=STATE, account=account)
        rp_primary = str(tp.get("primary") or "")
        rp_secondary = str(tp.get("secondary") or "")
        rp_polish = str(tp.get("polish") or "")
    except Exception:
        pass
    return {
        "model": mid,
        "ethnic": ethnic,
        "hair_col": hair_col,
        "bangs": bangs,
        "build": build or "slim",
        "chest": chest,
        "persona_tags": ptags,
        "real_persona": rp_primary,
        "real_persona_secondary": rp_secondary,
        "real_polish": rp_polish,
        "ml_hints": ml_hints,
    }


def _market_creator_metrics() -> dict[str, dict[str, Any]]:
    """Aggregate median views, total views, engagement, and code->handle map from market_board_cache + market_space."""
    def _load():
        mb = _rjson(STATE / "market_board_cache.json", {}).get("market") or {}
        ms = _rjson(STATE / "market_space.json", {})
        pm = _rjson(STATE / "persona_map.json", {})

        by_h_views: dict[str, list[int]] = {}
        by_h_eng: dict[str, list[float]] = {}
        code_to_h: dict[str, str] = {}
        code_to_views: dict[str, int] = {}

        def walk(o):
            if isinstance(o, list):
                for x in o:
                    walk(x)
            elif isinstance(o, dict):
                if "views" in o and ("handle" in o or "url" in o):
                    h = str(o.get("handle") or "").lstrip("@").lower().strip()
                    url = str(o.get("url") or o.get("reel_url") or "")
                    if not h and url:
                        m = _HANDLE_URL_RE.search(url)
                        if m:
                            h = m.group(1).lower()
                    cm = _CODE_RE.search(url)
                    v = o.get("views")
                    if h and isinstance(v, (int, float)) and v >= 0:
                        by_h_views.setdefault(h, []).append(int(v))
                        er = o.get("engagement_rate")
                        if isinstance(er, (int, float)) and er >= 0:
                            by_h_eng.setdefault(h, []).append(float(er))
                    if cm:
                        code = cm.group(1)
                        if h:
                            code_to_h[code] = h
                        if isinstance(v, (int, float)) and v >= 0:
                            code_to_views[code] = max(int(v), code_to_views.get(code, 0))
                else:
                    for val in o.values():
                        if isinstance(val, (list, dict)):
                            walk(val)

        walk(mb)

        man = _rjson(STATE / "source_manifest.json", {}).get("items") or {}
        for k, it in man.items():
            if not isinstance(it, dict):
                continue
            code = str(k).split(":", 1)[-1].strip()
            h = str(it.get("creator") or it.get("handle") or it.get("uploader") or "").lstrip("@").lower().strip()
            if not h:
                m = _HANDLE_URL_RE.search(str(it.get("url") or ""))
                if m:
                    h = m.group(1).lower()
            if code and h and code not in code_to_h:
                code_to_h[code] = h

        h_to_ml: dict[str, set[str]] = {}
        for lid, g in ((ms.get("look") or {}).get("groups") or {}).items():
            if not isinstance(g, dict) or g.get("level") != "fine":
                continue
            for mem in g.get("members") or []:
                h_to_ml.setdefault(str(mem).lstrip("@").lower(), set()).add(str(lid).upper())

        reads = (pm.get("reads") or {}).get("2") or (pm.get("reads") or {}).get("1") or {}
        try:
            import real_personas as _RP
            rp_map = _RP.all_creator_personas(state_dir=STATE)
        except Exception:
            rp_map = {}
        creators: dict[str, dict[str, Any]] = {}
        all_handles = set(by_h_views.keys()) | {str(h).lstrip("@").lower() for h in reads.keys()}
        for h in all_handles:
            rd = reads.get(h) or {}
            vs = by_h_views.get(h) or []
            engs = by_h_eng.get(h) or []
            med = round(statistics.median(vs)) if vs else 0
            oh = str(rd.get("outfit_hair") or "")
            hcol, bangs = _norm_hair(oh)
            ptxt = " ".join([
                str(rd.get("name") or ""),
                str(rd.get("who_she_is") or ""),
                str(rd.get("role_to_him") or ""),
                str(rd.get("meaning") or ""),
                str(rd.get("presentation") or ""),
            ])
            rp_c = rp_map.get(h) or {}
            creators[h] = {
                "handle": h,
                "ethnic": _norm_ethnic(str(rd.get("look_family") or "")) or str(rp_c.get("ethnic") or ""),
                "hair_col": hcol,
                "bangs": bangs,
                "ml_groups": h_to_ml.get(h, set()),
                "persona_tags": _persona_tags(ptxt),
                "real_persona": str(rp_c.get("primary_persona") or ""),
                "real_persona_secondary": list(rp_c.get("secondary_personas") or []),
                "real_polish": str(rp_c.get("polish") or ""),
                "persona_text_low": ptxt.lower(),
                "med_views": med,
                "tot_views": sum(vs),
                "n_reels": len(vs),
                "eng_pct": round(sum(engs) / len(engs), 2) if engs else 1.5,
            }
        return {"creators": creators, "code_to_h": code_to_h, "code_to_views": code_to_views}

    return _cached("market_creator_metrics", _load)


def peer_creator_scores(model_id: str, *, account: str | None = None) -> dict[str, dict[str, Any]]:
    """Return {handle: {similarity, perf, peer_score, med_views, ethnic, ml_groups}} for creators matching (model_id, account)."""
    mid = str(model_id or "M1").strip().upper()
    acct_key = str(account or "").strip().lstrip("@").lower()

    def _compute():
        pos = model_positioning(mid, account=account)
        mc = _market_creator_metrics()
        out: dict[str, dict[str, Any]] = {}
        for h, c in mc["creators"].items():
            look_sim = 0.0
            if pos["ethnic"] and c["ethnic"]:
                if pos["ethnic"] == c["ethnic"]:
                    look_sim += 0.30
                elif {pos["ethnic"], c["ethnic"]} == {"latina", "white"}:
                    look_sim += 0.08
            if pos["hair_col"] and c["hair_col"]:
                if pos["hair_col"] == c["hair_col"]:
                    look_sim += 0.12
                elif pos["hair_col"] == "black" and c["hair_col"] == "brown":
                    look_sim += 0.06
            if pos["bangs"] is not None and c["bangs"] is not None:
                if pos["bangs"] == c["bangs"]:
                    look_sim += 0.06
            elif pos["bangs"] is False and c["bangs"] is None:
                look_sim += 0.03
            if pos["ml_hints"] and c["ml_groups"] and (pos["ml_hints"] & c["ml_groups"]):
                look_sim += 0.14
            look_sim = min(0.60, look_sim)

            m_rp = pos.get("real_persona") or ""
            m_rp2 = pos.get("real_persona_secondary") or ""
            m_pol = pos.get("real_polish") or ""
            c_rp = c.get("real_persona") or ""
            c_rp2 = c.get("real_persona_secondary") or []
            c_pol = c.get("real_polish") or ""
            if m_rp and c_rp:
                if c_rp == m_rp:
                    pers_sim = 0.40
                elif (m_rp2 and c_rp == m_rp2) or (m_rp in c_rp2):
                    pers_sim = 0.28
                elif m_pol and c_pol and m_pol == c_pol:
                    pers_sim = 0.16
                else:
                    pers_sim = 0.06
            else:
                p_m, p_c = pos["persona_tags"], c["persona_tags"]
                if p_m and p_c:
                    inter = len(p_m & p_c)
                    union = len(p_m | p_c)
                    pers_sim = min(0.40, 0.25 * (inter / max(1, union)) + 0.25 * (inter / max(1, min(len(p_m), 4))))
                else:
                    pers_sim = 0.10

            sim = round(min(1.0, look_sim + pers_sim), 3)
            med = int(c["med_views"] or 0)
            if med >= 25_000 and sim >= 0.45:
                perf = math.log10(1.0 + med / 1000.0) * (1.0 + min(0.50, float(c["eng_pct"] or 1.5) / 5.0))
                score = round(sim * perf, 3)
            else:
                perf = 0.0
                score = 0.0
            out[h] = {
                "handle": h,
                "similarity": sim,
                "look_sim": round(look_sim, 3),
                "pers_sim": round(pers_sim, 3),
                "med_views": med,
                "eng_pct": c["eng_pct"],
                "perf": round(perf, 3),
                "peer_score": score,
                "ethnic": c["ethnic"],
                "ml_groups": sorted(c["ml_groups"]),
                "persona_text_low": c["persona_text_low"],
            }
        return out

    return _cached(f"peer_creators:{mid}:{acct_key}", _compute)


def vertical_peer_scores(model_id: str, *, st: dict | None = None, vmeta: dict | None = None, account: str | None = None) -> dict[str, dict[str, Any]]:
    """Score each approved vertical by how strongly high-performing peer-positioned creators succeed in it."""
    mid = str(model_id or "M1").strip().upper()
    acct_key = str(account or "").strip().lstrip("@").lower()

    def _compute():
        peers = peer_creator_scores(mid, account=account)
        mc = _market_creator_metrics()
        code_to_h = mc["code_to_h"]
        supply = _rjson(STATE / "source_supply.json", {}).get("clusters") or {}
        vmap = vmeta
        if vmap is None:
            vraw = _rjson(STATE / "verticals.json", {})
            vmap = vraw.get("approved") or {}
        mcont = _rjson(STATE / "market_content.json", {})
        mc_desires = mcont.get("desires") or []
        mc_creators_by_cid: dict[str, set[str]] = {}
        for drow in mc_desires:
            if not isinstance(drow, dict):
                continue
            for cl in drow.get("clusters") or []:
                cid_c = str((cl or {}).get("id") or "").upper()
                if not cid_c:
                    continue
                for cr in (cl or {}).get("creator_list") or []:
                    mc_creators_by_cid.setdefault(cid_c, set()).add(str(cr).lstrip("@").lower())

        mc_cr_fmt: dict[str, str] = {}
        for kh, cv in (mcont.get("creators") or {}).items():
            if isinstance(cv, dict):
                mc_cr_fmt[str(kh).lstrip("@").lower()] = str(cv.get("format") or "").lower()

        out: dict[str, dict[str, Any]] = {}
        all_cids = set(str(k).upper() for k in (vmap or {}).keys()) | set(str(k).upper() for k in supply.keys())
        for cid in sorted(all_cids):
            vinfo = (vmap or {}).get(cid) or {}
            vfmt = str(vinfo.get("format") or "").strip().lower()
            if not vfmt:
                if cid in ("C2", "V-7"):
                    vfmt = "skit"
                elif cid in ("C5", "V-8"):
                    vfmt = "talking"

            peer_reel_counts: dict[str, int] = {}
            _V7V8_ALT = {"V-7": "C2", "V-8": "C5", "C2": "V-7", "C5": "V-8"}
            usable_ids = list(((supply.get(cid) or {}).get("usable_ids")) or [])
            _alt_c = _V7V8_ALT.get(cid)
            if _alt_c and _alt_c in supply:
                _s0 = set(usable_ids)
                usable_ids.extend([u for u in ((supply.get(_alt_c) or {}).get("usable_ids") or []) if u not in _s0])
            for code in usable_ids:
                h = code_to_h.get(str(code))
                if h and peers.get(h, {}).get("peer_score", 0.0) > 0:
                    peer_reel_counts[h] = peer_reel_counts.get(h, 0) + 1
            for h in mc_creators_by_cid.get(cid, set()):
                if peers.get(h, {}).get("peer_score", 0.0) > 0:
                    peer_reel_counts[h] = max(peer_reel_counts.get(h, 0), 1)

            scored_peers = []
            for h, cnt in peer_reel_counts.items():
                p = peers[h]
                weight = p["peer_score"] * min(1.5, 0.75 + 0.25 * cnt)
                scored_peers.append((weight, h, p["med_views"], p["similarity"], cnt))
            scored_peers.sort(reverse=True)
            direct_score = sum(x[0] for x in scored_peers[:5])

            top_overall_peers = sorted(
                [p for p in peers.values() if p["peer_score"] > 0],
                key=lambda x: -x["peer_score"],
            )[:8]
            fmt_bonus = 0.0
            fmt_matched_handles = []
            for p in top_overall_peers:
                pt = p["persona_text_low"]
                mcf = mc_cr_fmt.get(p["handle"], "")
                is_skit_peer = any(w in pt for w in ("skit", "roleplay", "scenario", "pov", "dating")) or "skit" in mcf
                is_talk_peer = any(w in pt for w in ("talking", "rant", "advice", "advisor", "confidant", "direct address")) or "talking" in mcf
                if vfmt == "skit" and is_skit_peer:
                    fmt_bonus += 0.45 * p["peer_score"]
                    fmt_matched_handles.append(p["handle"])
                elif vfmt == "talking" and is_talk_peer:
                    fmt_bonus += 0.45 * p["peer_score"]
                    fmt_matched_handles.append(p["handle"])

            total_score = round(direct_score + fmt_bonus, 3)
            top_list = [
                {"handle": x[1], "med_views": x[2], "sim": x[3], "reels": x[4]}
                for x in scored_peers[:4]
            ]
            if not top_list and fmt_matched_handles:
                top_list = [
                    {"handle": h, "med_views": peers[h]["med_views"], "sim": peers[h]["similarity"], "reels": 0}
                    for h in fmt_matched_handles[:3]
                ]
            why = ""
            if total_score > 0 and top_list:
                names = ", ".join(f"@{t['handle']} ({t['med_views']//1000}K med)" for t in top_list[:3])
                why = f"peer-positioning match {total_score:.1f} ({vfmt or 'vertical'}: {names})"
            out[cid] = {
                "peer_score": total_score,
                "direct_score": round(direct_score, 3),
                "format_affinity": round(fmt_bonus, 3),
                "peer_creators": len(scored_peers),
                "peer_reels": sum(peer_reel_counts.values()),
                "top_peers": top_list,
                "why": why,
            }
        return out

    return _cached(f"vertical_peer_scores:{mid}:{acct_key}", _compute)


def sort_sources_for_model(codes: list[str], model_id: str | None, *, picks: set[str] | None = None,
                           uses: dict | None = None, max_per_creator_front: int = 2, account: str | None = None) -> list[str]:
    """Soft-prioritize proven US-safe sources from high-performing peer-positioned creators FIRST.

    NEVER drops or bans any source — Producer can still recreate any Reel in the vertical.
    Order:
      1. Unused R-PERSON-PICK sources (human picks always #1).
      2. High-performing peer-positioned creators (peer_score >= 1.2, max 2/creator in the front tier for variety).
      3. All remaining sources in their original newest-first order.
    """
    if not codes or not model_id:
        return list(codes or [])
    picks = set(picks or ())
    uses = uses or {}
    peers = peer_creator_scores(model_id, account=account)
    code_to_h = _market_creator_metrics()["code_to_h"]

    human_picks: list[str] = []
    peer_tier: list[tuple[float, int, str, str]] = []
    rest: list[str] = []

    for idx, code in enumerate(codes):
        u_cnt = int((uses.get(code) or {}).get("use_count") or 0)
        if code in picks and u_cnt == 0:
            human_picks.append(code)
            continue
        h = code_to_h.get(str(code), "")
        ps = float((peers.get(h) or {}).get("peer_score") or 0.0)
        if h and ps >= 1.2:
            peer_tier.append((ps, -idx, code, h))
        else:
            rest.append(code)

    peer_tier.sort(key=lambda t: (-t[0], -t[1]))
    front_peers: list[str] = []
    overflow_peers: list[str] = []
    seen_per_creator: dict[str, int] = {}
    for _ps, _neg_idx, code, h in peer_tier:
        c_n = seen_per_creator.get(h, 0)
        if c_n < max_per_creator_front:
            front_peers.append(code)
            seen_per_creator[h] = c_n + 1
        else:
            overflow_peers.append(code)

    return human_picks + front_peers + overflow_peers + rest
