"""World pieces the scenarios add on top of the base world (machine.Sim.world): the look market for the persona picker (the same
shape tests/test_one_thing_pickers_ap1128I.py builds), a look test with its stamped Reels and phone reads, profile days, subs reads,
carousel proof. Everything is written into the sandbox state with the shapes the machine's own readers expect."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import clock

HERT = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s"}
LOOKS = {   # group: (name, creator handle, median views)
    "ML1": ("White · Light brown · Long hair · Slim · Casual", "ann", 40000),     # where she is now
    "ML2": ("White · Light brown · Long hair · Slim · Gym", "bea", 150000),       # outfit only (closest)
    "ML3": ("White · Blonde · Long hair · Slim · Dressy", "cat", 300000),         # outfit + hair (furthest, top ranked)
    "ML4": ("White · Blonde · Long hair · Slim · Casual", "dee", 120000),         # hair only
}
HANDLES = {
    "ann": {"handle": "ann", "median_views": 40000, "bio": "hi", "profile_side": {"grid": [{"type": "reel"}], "highlights": [], "pinned": [], "has_story": False}},
    "cat": {"handle": "cat", "median_views": 300000, "bio": "come say hi on my story", "grid": {"png": "profile_grids/cat.png"},
            "profile_side": {"grid": [{"type": "carousel", "code": "cg1"}, {"type": "carousel", "code": "cg2"}, {"type": "reel"}],
                             "highlights": [{"title": "me"}, {"title": "here"}], "pinned": ["p1", "p2"], "has_story": True}},
    "bea": {"handle": "bea", "median_views": 150000, "bio": "gym girl", "profile_side": {"grid": [{"type": "carousel", "code": "bg1"}, {"type": "carousel", "code": "bg2"}],
                                                                                         "highlights": [{"title": "gym"}], "pinned": [], "has_story": False}},
    "dee": {"handle": "dee", "median_views": 120000, "bio": "blonde days", "profile_side": {"grid": [{"type": "carousel", "code": "dg1"}, {"type": "carousel", "code": "dg2"}],
                                                                                            "highlights": [{"title": "day"}], "pinned": [], "has_story": False}},
}
LIB = {"o1": {"id": "o1", "family": "outfit", "status": "active", "tag": "gym leggings and sports bra"},
       "o2": {"id": "o2", "family": "outfit", "status": "active", "tag": "satin dress"},
       "h1": {"id": "h1", "family": "hair", "status": "active", "tag": "blonde long hair"}}


def _w(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")


def _j(p: Path, d=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def look_market(sim, groups=None, fixed=True) -> None:
    """The look market map + creator Reels + fingerprints the persona picker ranks from (fixture shape of builder I's test)."""
    import looks as LK
    import iterate_view as IV
    st = sim.state
    groups = groups or LOOKS
    reels, rows = {}, {}
    now = clock.now_dt()
    prof = lambda **top: {dim: {v: (0.9 if v == top.get(dim) else 0.1 / (len(vals) - 1)) for v in vals} for dim, vals in LK.DIMS.items()}  # noqa: E731
    for g, (name, h, views) in groups.items():
        p = IV._parts(name)
        for i in range(6):
            code = f"{h}{i}"
            reels[code] = {"creator": h, "views": views, "posted_at": (now - timedelta(days=3 + i)).isoformat().replace("+00:00", "Z"), "x": 2}
            rows[code] = {"look": prof(**{**HERT, "hair_colour": p["colour"] or "black", "hair_length": p["length"] or "long",
                                          "outfit": (p["outfit"] or "casual").lower()})}
    _w(st / "market_space.json", {"look": {"groups": {g: {"level": "fine", "status": "live", "name": n, "members": [h]}
                                                      for g, (n, h, _v) in groups.items()}}})
    _w(st / "sourcing.json", {"reels": reels, "handles": {h: HANDLES[h] for _n, h, _v in groups.values() if h in HANDLES}})
    _w(st / "fingerprints" / "looks.json", {"reels": rows})
    _w(st / "look_labels.json", {h: {"chest": "large", "by": "sim"} for _n, h, _v in groups.values()})
    _w(st / "conquest.json", {"basis": {"net_per_1m_views_traced": 4000.0}})
    ml = {"models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large",
                                      "hair_colour": "light_brown", "hair_length": "long"}}}}
    if fixed:
        ml["fixed"] = {"M1": {"ethnic": "white", "age": "early_20s", "by": "Vincent"}}
    _w(st / "model_looks.json", ml)
    _w(st / "our_proof.json", {"models": {"M1": {"name": "Scarlett", "looks": {}, "personas": {}}}})
    IV.LIB_HOOK = lambda: LIB   # the look store (state/look_library.json is root-only, unreadable as admin)
    sim.face_body0 = sim.face_body()


def open_look_try(sim, n: int, fields: dict, group: str, cur=(40.0, 30, 1000, 1500), new=(40.0, 50, 1000, 1500), cues=True,
                  read_age=80, reels=9) -> None:
    """Persona version n (a Reel-look try) open as a test arm: `reels` current-look and `reels` new-look main-posting Reels, stamped,
    in the lineage, read by the phone (us %, profile visits, reach, views) read_age hours after posting."""
    st = sim.state
    models = _j(st / "models.json", {})
    vers = models["models"]["M1"]["workshop"]["persona_versions"]
    vers.append({"n": n, "half": "reel", "by": "Vincent", "fields": fields, "look_pick": {"group": group}, "at": clock.iso()})
    _w(st / "models.json", models)
    stamps = _j(st / "look_stamps.json", {"stamps": {}}) or {"stamps": {}}
    lin = _j(st / "reel_lineage.json", {"records": []}) or {"records": []}
    lib = _j(st / "usr_library.json", {}) or {}
    ev = lib.setdefault("evidence", {}).setdefault("reels", {})
    for arm, (us, pv, reach, views) in (("current", cur), ("new", new)):
        for i in range(reels):
            aid = f"au-v{n}-{arm}-{i}"
            code = "LK" + hashlib.md5(aid.encode()).hexdigest()[:9]
            url = f"https://www.instagram.com/reel/{code}/"
            stamps["stamps"][aid] = {"model": "M1", "test_version": n, "arm": arm, "cluster": "C2", "ec_id": aid, "test_id": "camp_P1",
                                     "at": clock.iso()}
            lin["records"].append({"execution_concept_id": aid, "test_id": "camp_P1", "reel_url": url, "evidence_domain": "reel"})
            ev[code] = {"reel_url": url, "profile_id": "ig_s1", "us_cues": [{"cue": "US flag"}] if cues and arm == "new" else [],
                        "readings": [{"us_pct": us, "profile_visits": pv, "reach": reach, "views": views, "read_age_hours": read_age,
                                      "status": "current"}]}
    _w(st / "look_stamps.json", stamps)
    _w(st / "reel_lineage.json", lin)
    _w(st / "usr_library.json", lib)


def mark_try_result(sim, n: int, failed: bool) -> None:
    """What our_proof would say about persona version n (passed / failed count)."""
    p = sim.state / "our_proof.json"
    d = _j(p, {"models": {}})
    pers = d.setdefault("models", {}).setdefault("M1", {"name": "Scarlett", "looks": {}, "personas": {}}).setdefault("personas", {})
    pers[str(n)] = {"tested": 1, "passed": 0 if failed else 1, "failed": 1 if failed else 0}
    _w(p, d)


def profile_days(sim, days: int, pv: float, taps: float, us=40.0, reach=5000, views=6000, start_offset=1, accounts=("ig_s1",)) -> None:
    """Daily-log rows (the phone's account-days) for her Instagram accounts: profile visits, link taps (UTC day), US share."""
    base = clock.now_dt() + timedelta(hours=7)
    for k in range(days):
        d = (base - timedelta(days=start_offset + k)).strftime("%Y-%m-%d")
        f = sim.state / "daily_log" / f"{d}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        for a in accounts:
            lines.append(json.dumps({"account": a, "profile_visits": pv, "link_visits_utc": taps, "us_pct": us, "reach_48h": reach,
                                     "views_48h": views}))
        f.write_text("\n".join(lines) + "\n")


def profile_tick(sim, item: str, at: str | None = None, sha="s1", accounts=("ig_s1",)) -> None:
    """Elle's tick on 'Set up her profile' (core/profile_setup's file)."""
    p = sim.state / "profile_setup.json"
    d = _j(p, {}) or {}
    for a in accounts:
        d.setdefault("M1", {}).setdefault(item, {})[a] = {"sha": sha, "by": "Elle", "at": at or clock.iso()}
    _w(p, d)


def subs_read(sim, version: int, verdict: str, value=0.05, line=0.12, n=600) -> None:
    """persona_reads' stored read for her persona version with the 'subscribers per arrival' gate."""
    p = sim.state / "persona_reads.json"
    d = _j(p, {}) or {}
    d.setdefault("models", {}).setdefault("M1", {})[str(version)] = {
        "read": {"next_gates": [{"name": "subscribers per arrival", "verdict": verdict, "value": value, "line": line, "n": n}]},
        "at": clock.iso()}
    _w(p, d)


def insights_us(sim, us, account="ig_s1") -> None:
    p = sim.state / "insights_reader.json"
    d = _j(p, {}) or {}
    d.setdefault("accounts", {})[account] = ({"us_pct_est": us, "basis": "account_engaged_audience_7d"} if us is not None else
                                             {"us_pct_est": None, "basis": "not_measurable", "why": "Instagram needs 100+ engagements this week"})
    _w(p, d)
    now = clock.now_dt()
    _w(sim.state / "stacked_fans.json", {"by_account_days": {account: {(now - timedelta(days=2)).strftime("%Y-%m-%d"): {"new_members": 3.0}}}})


def carousel_proof(sim, clusters: int, per_cluster: int = 2, slides=6) -> None:
    """Confirmed carousel clusters proven for traffic, each with its source carousels (the R-GRID-TRY picks come from these)."""
    import iterate_view as IV
    reg, posts, proven = {}, {}, {}
    for c in range(clusters):
        cid = f"CC{c + 1}"
        srcs = []
        for k in range(per_cluster):
            code = f"car{c}x{k}"
            srcs.append({"link": f"https://www.instagram.com/p/{code}/", "account": f"src{c}", "metrics": {"likes": 1000 - k}})
            posts[code] = {"code": code, "slides": slides}
        reg[cid] = {"cluster_id": cid, "name": f"Carousel format {c + 1}", "format": "dump", "status": "confirmed",
                    "source_carousels": srcs, "market_score": 10 - c}
        proven[cid] = [f"camp_C{c + 1}"]
    for h in ("cat", "bea", "dee"):   # the winners' grid tiles carry slide counts too
        for t in HANDLES[h]["profile_side"]["grid"]:
            if t.get("code"):
                posts[t["code"]] = {"code": t["code"], "slides": slides}
    _w(sim.state / "carousel_clusters.json", {"clusters": reg})
    _w(sim.state / "carousel_sources.json", {"posts": posts})
    IV._proven = lambda: (proven, reg, None)   # carousel_flow.decide on carousel Tests: not simulable here (see NOT_SIMULABLE)
