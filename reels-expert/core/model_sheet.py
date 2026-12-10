"""model_sheet (upbank-1125, owner extra Nov 25): the DATA the picture-first model sheet on the Board reads (the page itself is
Phase 6 after its mockup). One read: GET /api/model-sheet/v1?model=<id> (+ /api/model-sheet/v1/img?p=... for the own-profile
snapshot pictures). Plain names only; codes (cluster ids, look ids, test ids) sit only under "key".

Per model:
  reel_half     the half that earns the profile visit: face refs (fixed for a live model), wardrobe / hair / US cue looks with their
                pictures (the persona version in force)
  versions      persona versions per half (Reel look / Profile) with state and their read (verdict, or "not enough data")
  clusters      first test now (running + next) and main posting, each with the poster pictures of her posted Reels on it
  profile_half  per Instagram account: the newest read-only snapshot (core/own_profile): avatar, grid pinned first, highlights, bio,
                link, Story ring
  gauges        the newest read of each half (judge, value, line, sample)
  drop          the drop rule status (setting persona_versions_before_drop)
Elle (COO) gets assets, clusters and the profile snapshot only: no versions, reads, gauges or drop (no positioning numbers).
Read-only; nothing here writes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PEOPLE = ("Vincent", "Elle")
REF_KINDS = ("identity", "face_close", "sheet")
_LK = re.compile(r"LK-[0-9a-f]{6,}")
FIELD_NAMES = {"wardrobe": "outfits", "hair_ref": "hairstyle picture", "hairstyle": "hairstyle", "bio": "bio", "bio_cta": "bio CTA",
               "avatar": "avatar", "highlights": "highlights", "grid": "grid", "pinned": "pinned posts", "stories": "Stories",
               "bridge_card": "bridge page"}


def _code_of(url: str) -> str:
    m = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else ""


_CODE_TOK = re.compile(r"\b(?:CC|NC|C)\d+\b|\b(?=[A-Za-z0-9_-]{6,}\b)(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[a-z])[A-Za-z0-9_-]+\b")


def plain_look(name) -> str:
    """6b item 4 / Owner answer 8.2: a look-store tag shown to a person loses cluster codes and Reel codes
    ("Gray 84 jersey (C2 De2nBsFDReD)" -> "Gray 84 jersey"). The stored tag is unchanged."""
    t = _CODE_TOK.sub("", str(name or ""))
    t = re.sub(r"\(\s*[,;·-]?\s*\)", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" -·,;")
    return t or "a look from her store"


def _looks(ids_text, looks: dict) -> list:
    out = []
    for lk in _LK.findall(str(ids_text or "")):
        e = looks.get(lk) or {}
        out.append({"key": lk, "name": plain_look(e.get("tag") or e.get("description") or "a look from her store"), "img": e.get("img"),
                    "missing": not e})
    return out


def _img(rel) -> str | None:
    return f"/api/model-sheet/v1/img?p={rel}" if rel else None


def _snapshot(s: dict | None) -> dict | None:
    if not s:
        return None
    return {"day": s.get("day"), "bio": s.get("bio") or "", "link": s.get("link") or "", "name": s.get("full_name") or "",
            "avatar": _img((s.get("avatar") or {}).get("file")),
            "grid": [{"img": _img(g.get("file")), "type": g.get("type"), "pinned": bool(g.get("pinned"))} for g in s.get("grid") or []],
            "highlights": [{"title": h.get("title") or "", "img": _img(h.get("file"))} for h in s.get("highlights") or []],
            "has_story": bool(s.get("has_story"))}


def _vrow(e: dict) -> dict:
    r = e.get("read") or e.get("progress")
    return {"n": e.get("n"), "half": {"reel": "Reel look", "profile": "Profile"}.get(e.get("half"), e.get("half")),
            "changed": [FIELD_NAMES.get(k, k) for k in e.get("changed") or []], "by": e.get("by"), "at": e.get("at"),
            "accounts": [a.get("profile_id") for a in e.get("accounts") or []],
            "state": "read" if e.get("read") else "closed" if e.get("closed_at") else "open",
            "read": ({k: r.get(k) for k in ("judge", "value", "n", "need", "line", "verdict", "note")} if r else None),
            "outcome": e.get("outcome"), "expected": e.get("expected"),
            "position": _pos_words(e.get("position_version")),
            "modeled_after": (e.get("modeled_after") or {}).get("handles")}


def _pos_words(pid) -> str | None:
    m = re.search(r"(\d+)$", str(pid or ""))
    return f"position version {int(m.group(1))}" if m else None


_MON = {"01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr", "05": "May", "06": "Jun", "07": "Jul", "08": "Aug", "09": "Sep", "10": "Oct",
        "11": "Nov", "12": "Dec"}


def _next_month(mon: str) -> str | None:
    try:
        y, m = int(mon[:4]), int(mon[5:7])
    except (ValueError, IndexError):
        return None
    return f"{y + (m == 12)}-{1 if m == 12 else m + 1:02d}"


def index_pure(lads: list, person: str | None) -> dict:
    """Phase 6 (Owner answer 9 final): Bird's-eye's list: every model with her compact road (one HERE, pmf_ladder.flow_state)."""
    return {"models": [{"id": x.get("id"), "name": x.get("name") or x.get("id"), "status": x.get("status"),
                        "road": road(x, None, person)} for x in lads or [] if isinstance(x, dict)]}


def sheet_pure(inp: dict, person: str | None) -> dict:
    m = inp["model"]
    mid = m.get("id")
    w = m.get("workshop") or {}
    pe = w.get("persona") or {}
    looks = inp.get("looks") or {}
    out = {"model": {"id": mid, "name": m.get("name") or mid, "status": m.get("status")},
           "reel_half": {"face_refs": [{"kind": k.replace("_", " "), "img": f"/api/models/v1/pic?model={mid}&kind={k}"}
                                       for k in REF_KINDS if k in (inp.get("refs") or [])],
                         "wardrobe": _looks(pe.get("wardrobe"), looks), "hair": _looks(pe.get("hair_ref"), looks),
                         "hairstyle": pe.get("hairstyle") or "", "cues": _looks(pe.get("cues"), looks)}}
    accs = {a["profile_id"]: a for a in inp.get("accounts") or []}
    posters: dict = {}
    mine = {}
    for pid, reels in (inp.get("my_reels") or {}).items():
        if pid in accs:
            for r in reels or []:
                mine[_code_of(r.get("url"))] = r
    for rec in inp.get("lineage") or []:
        if rec.get("profile_id") not in accs:
            continue
        r = mine.get(_code_of(rec.get("reel_url")))
        posters.setdefault(str(rec.get("strategy_cluster_id") or "").upper(), []).append(
            {"img": (r or {}).get("thumbnail_url"), "url": rec.get("reel_url"), "at": rec.get("published_at"),
             "account": (accs.get(rec["profile_id"]) or {}).get("handle")})
    first, main = [], []
    names = {str(k).upper(): v for k, v in (inp.get("names") or {}).items() if v}
    names.update({str(r.get("cluster") or "").upper(): r.get("name") for r in (inp.get("squares") or {}).get("rows") or [] if r.get("name")})
    for row in (inp.get("squares") or {}).get("rows") or []:
        st = ((row.get("cells") or {}).get(mid) or {}).get("state")
        item = {"key": row.get("cluster"), "name": row.get("name") or "a cluster", "state": STAGE_WORDS.get(st, st),
                "posters": sorted(posters.get(str(row.get("cluster") or "").upper(), []), key=lambda p: str(p.get("at") or ""), reverse=True)[:12]}
        sup = (inp.get("supply") or {}).get(str(row.get("cluster") or "").upper())
        if sup:   # Owner answer 10 (sheet v7): weeks of fresh sources left on this Reel type (state/supply_need.json)
            item.update(weeks=sup.get("weeks_left"), low=bool(sup.get("low")))
        if st == "main posting":
            main.append(item)
        elif st in ("first test running", "next first test"):
            first.append(item)
    first.sort(key=lambda x: x["state"] != "Stage A running")
    tried = [{"key": r.get("cluster"), "name": r.get("name") or "a cluster",
              "state": "failed" if ((r.get("cells") or {}).get(mid) or {}).get("state") == "failed here" else "held",
              "posters": sorted(posters.get(str(r.get("cluster") or "").upper(), []), key=lambda p: str(p.get("at") or ""), reverse=True)[:1]}
             for r in (inp.get("squares") or {}).get("rows") or []
             if ((r.get("cells") or {}).get(mid) or {}).get("state") in ("failed here", "held here")]   # Phase 6: Stage A tried (greyed)
    out["clusters"] = {"stage_a_now": first, "main_posting": main, "tried": tried}   # Owner answer 4: his word is Stage A
    out["road"] = road(inp.get("ladder"), inp.get("guard"), person)
    out["slots"] = slots(inp.get("campaigns") or [], inp.get("accounts") or [], names)
    out["profile_half"] = {"accounts": [
        {"handle": a.get("handle"), "snapshot": _snapshot((inp.get("snapshots") or {}).get(a.get("handle"))),
         "note": "" if (inp.get("snapshots") or {}).get(a.get("handle")) else "no profile snapshot yet (taken daily, read-only)"}
        for a in inp.get("accounts") or []]}
    if person != "Vincent":
        return out
    vers = [e for e in w.get("persona_versions") or [] if isinstance(e, dict)]
    lin_by = [r for r in inp.get("lineage") or [] if r.get("profile_id") in accs]

    def running(e):   # Owner answer 4: the clusters (Reel types) running while this Reel look was measured, with thumbnails
        out_c: dict = {}
        for a in e.get("accounts") or []:
            lo, hi = str(a.get("from_day") or "")[:10], str(a.get("until_day") or "9999")[:10]
            if not lo:
                continue
            for r in lin_by:
                d = str(r.get("published_at") or "")[:10]
                if r.get("profile_id") == a.get("profile_id") and lo <= d < hi:
                    c = str(r.get("strategy_cluster_id") or "").upper()
                    rr = mine.get(_code_of(r.get("reel_url"))) or {}
                    out_c.setdefault(c, {"key": c, "name": names.get(c) or "a cluster", "posters": []})["posters"].append(
                        {"img": rr.get("thumbnail_url"), "url": r.get("reel_url"), "at": r.get("published_at")})
        return sorted(out_c.values(), key=lambda x: -len(x["posters"]))
    out["versions"] = {"first": [_vrow(e) for e in vers if e.get("half") == "first"],
                       "reel": [dict(_vrow(e), clusters_running=running(e)) for e in vers if e.get("half") == "reel"],
                       "profile": [_vrow(e) for e in vers if e.get("half") == "profile"]}
    g = {}
    for half in ("reel", "profile"):
        e = next((x for x in reversed(vers) if x.get("half") == half and (x.get("read") or x.get("progress"))), None)
        r = (e or {}).get("read") or (e or {}).get("progress")
        g[half] = ({"version": e.get("n"), **{k: r.get(k) for k in ("judge", "value", "n", "need", "line", "verdict", "note")}} if r
                   else {"version": None, "judge": {"reel": "profile visits per reach", "profile": "link taps per profile visit"}[half],
                         "note": "no version read yet"})
    out["gauges"] = g
    out["drop"] = inp.get("drop") or {"drop": False, "why": ""}
    out["guard"] = inp.get("guard")
    g = inp.get("guard") or {}
    if g.get("month_target") is not None or g.get("net") is not None:   # Owner answer 10: the money strip (R-POLARIS path, pro-rata)
        mon = str(inp.get("month") or "")
        nxt = _next_month(mon)
        # wrapup-1202 C-MN12: her goal is monthly (models.json goal_month_usd), so next month's target is the same goal
        out["money"] = {"month": _MON.get(mon[5:7]), "net": g.get("net"), "path_to_date": g.get("path_to_date"), "month_target": g.get("month_target"),
                        "next_month": _MON.get(nxt[5:7]) if nxt else None, "next_target": g.get("next_target", g.get("month_target"))}
        pl = inp.get("pl") or {}
        if person != "Elle" and pl.get("costs") is not None:   # Nov 26: this month's costs and profit (core/money_views, all models)
            out["money"].update(costs=round(float(pl["costs"])), profit=round(float(pl.get("profit") or 0)), pl_scope=pl.get("scope"))
    if inp.get("pace"):
        out["pace"] = inp["pace"]
    fam = {"outfit": "outfit", "hair": "hair", "us_item": "us_cue"}
    out["pickers"] = {v: [{"key": k, "name": plain_look(e.get("tag") or e.get("description") or "a look"), "img": e.get("img")}
                          for k, e in looks.items() if e.get("family") == f] for f, v in fam.items()}
    out["model_after"] = inp.get("model_after") or {}
    dg = inp.get("diagnosis") or {}
    if dg:   # Vincent Nov 25: rows = main-posting clusters, columns = look versions, cell = PVR of USR-held Reels + sample
        vs = dg.get("versions") or []
        vd = dict(dg.get("diagnosis") or {})
        if vd.get("why"):   # live render Nov 25: persona_reads writes cluster codes in its words; people read names
            vd["why"] = re.sub(r"\b(?:CC|NC|C)\d+\b", lambda x: names.get(x.group(0).upper()) or "a Reel type", str(vd["why"]))
        out["diagnosis"] = {"columns": [f"V{v}" for v in vs], "verdict": vd,
                            "cell_need": "9 USR-held Reels read 72 h+ (TARGET, the R-PROD window)",
                            "rows": [{"key": c, "name": names.get(c) or "a cluster",
                                      "cells": [dict((row.get(v) or {"n": 0, "pvr": None, "enough": False}), version=f"V{v}") for v in vs]}
                                     for c, row in sorted((dg.get("grid") or {}).items())]}
    t = inp.get("arm") or {}
    out["persona_test"] = {"version": t.get("version"), "looks": t.get("by_look") or {}, "progress": t.get("progress"),
                           "eta": t.get("eta"), "verdict": t.get("verdict"), "why": t.get("why") or "", "note": t.get("note") or "",
                           "repairs_waiting": len(t.get("repairs") or []), "line": t.get("line", 30.0),
                           "repairs": t.get("repair_counts"),   # Owner answer 8: running / waiting for the cap
                           "rule": "only Reels at US share 30%+ count; under 30% = a cue repair (outfit and hair kept); the new look wins "
                                   "only if US share holds AND profile visits beat the current look"} if t else None
    return out


SLOTS = 3   # Owner answer 5: every account is the same fortress with 3 slots (main posting + Stage A side by side)


def slots(campaigns: list, accounts: list, names: dict) -> list:
    """Each account's 3 slots: what runs in each (main posting / Stage A), free slots open the Stage A planner. Warm-up tests,
    failed, archived and finished tests take no slot."""
    out = []
    for a in accounts or []:
        pid = a.get("profile_id")
        run = []
        for t in campaigns or []:
            if t.get("profile_id") != pid or t.get("failed") or t.get("archived") or t.get("passed_at") or t.get("decided_at"):
                continue
            stg = str(t.get("ofm_stage") or "")
            if stg not in ("production", "stage_a"):
                continue
            sc = t.get("strategy_cluster")
            c = str((sc.get("id") if isinstance(sc, dict) else sc) or "").upper()
            if c.startswith("CC") or "carousel" in str(t.get("name") or "").lower() or any(x["key"] == c for x in run):
                continue   # the carousel lane has its own tests; one cluster = one slot
            run.append({"kind": "main posting" if stg == "production" else "Stage A", "key": c, "name": names.get(c) or "a cluster",
                        "test": t.get("id")})
        run.sort(key=lambda x: x["kind"] != "main posting")
        used = run[:SLOTS]
        free = max(0, SLOTS - len(used))
        out.append({"handle": a.get("handle"), "profile_id": pid, "free": free, "over": max(0, len(run) - SLOTS),
                    "slots": used + [{"kind": "free", "open": {"page": "tests", "plan": "Stage A", "account": pid}} for _ in range(free)]})
    return out


STAGE_WORDS = {"first test running": "Stage A running", "next first test": "next Stage A"}
ROAD = [("built", "Built"), ("accounts", "Accounts"), ("stage_a", "Stage A"), ("main_posting", "Main posting"),
        ("reel_persona", "Reel persona"), ("profile_persona", "Profile persona"), ("desire", "Desire"), ("pays", "Pays"), ("fit", "Fit")]


def flow_of(lad: dict | None) -> dict:
    """The ladder's own flow state when it carries one, else the same function on its steps + fit."""
    lad = lad or {}
    if isinstance(lad.get("flow"), dict) and lad["flow"].get("node"):
        return lad["flow"]
    import pmf_ladder as PL
    return PL.flow_state(lad.get("steps") or [], lad.get("fit"))


def road(lad: dict | None, guard: dict | None, person: str | None) -> list:
    """The v3 flowchart road (Owner answer 3) from the PMF ladder + fit gates. HERE = the fit gate that is here, else the ladder's."""
    lad = lad or {}
    st = {x.get("key"): x for x in lad.get("steps") or []}
    gt = {g.get("key"): g for g in (lad.get("fit") or {}).get("gates") or []}
    here = flow_of(lad)["node"]   # upbank-1125 6b: one PMF truth (pmf_ladder.flow_state), never computed here
    val = lambda k: str((st.get(k) or {}).get("value") or "")  # noqa: E731
    rows = {"built": (st.get("craft") or {}).get("state"), "accounts": (st.get("accounts") or {}).get("state"),
            "stage_a": (st.get("stage_a") or {}).get("state"), "main_posting": (st.get("production") or {}).get("state"),
            "reel_persona": (gt.get("pos") or {}).get("state"), "profile_persona": (gt.get("profile") or {}).get("state"),
            "desire": (gt.get("desire") or {}).get("state"), "pays": (st.get("money") or {}).get("state"),
            "fit": "done" if (st.get("money") or {}).get("state") == "done" else "todo"}
    values = {"built": val("craft"), "accounts": " · ".join(x for x in (val("accounts"), val("qualify")) if x),
              "stage_a": val("stage_a"), "main_posting": val("production"), "reel_persona": str((gt.get("pos") or {}).get("value") or ""),
              "profile_persona": str((gt.get("profile") or {}).get("value") or ""), "desire": str((gt.get("desire") or {}).get("value") or ""),
              "pays": val("money"), "fit": ""}
    out = []
    for k, name in ROAD:
        r = {"key": k, "name": name, "state": rows.get(k) or "todo", "here": k == here}
        if person == "Vincent":   # Elle sees the road and its states, never the positioning numbers
            r["value"] = values.get(k) or ""
            if k in ("reel_persona", "profile_persona") and (guard or {}).get("protected"):
                r["guard"] = guard.get("why")
                r["guard_note"] = guard.get("note")
        out.append(r)
    return out


def keep_stage_a(o, key=None):
    """Owner answer 4: plain_names turns 'Stage A' into 'first test'; this sheet keeps his word (keys are never touched)."""
    if isinstance(o, dict):
        return {k: (v if k == "key" else keep_stage_a(v, k)) for k, v in o.items()}
    if isinstance(o, list):
        return [keep_stage_a(x, key) for x in o]
    if isinstance(o, str):
        return o.replace("first test", "Stage A").replace("First test", "Stage A")
    return o


# ------------------------------------------------------------------ live inputs + route
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _inputs(mid: str) -> dict:
    import models as M
    md = M.load()
    m = (md.get("models") or {}).get(mid)
    if not m:
        raise KeyError(mid)
    import persona_reads as PRD
    m = dict(PRD.with_reads(mid, m), id=mid)
    looks = {}
    try:
        import market_workshop as MW
        for fam, rows in (MW._looks() or {}).items():
            for e in rows:
                looks[e["id"]] = dict(e, family=fam)
    except Exception:  # noqa: BLE001
        pass
    refs = []
    try:
        d = M.refs_dir(mid)
        refs = [k for k, f in M.REF_FILES.items() if (Path(d) / f).is_file()]
    except Exception:  # noqa: BLE001
        pass
    accs = [{"profile_id": a["profile_id"], "handle": str(a.get("handle") or "").lstrip("@").lower()} for a in M.accounts(md)
            if a.get("model") == mid and a.get("platform") == "instagram"]
    try:
        import cluster_bank as CB
        sq = CB.battlefield("Vincent")
    except Exception:  # noqa: BLE001
        sq = {"rows": []}
    nm = {}
    try:
        import plain_names as PN
        nm = PN.names()
        for r in sq.get("rows") or []:
            if not r.get("name") or r.get("name") == r.get("cluster"):
                r["name"] = nm.get(r.get("cluster")) or "a cluster"
    except Exception:  # noqa: BLE001
        pass
    lin = (_read(ROOT / "state" / "reel_lineage.json", {}) or {}).get("records") or []
    my = {a["profile_id"]: (_read(ROOT / "state" / "my_reels" / f"{a['profile_id']}.json", {}) or {}).get("reels") or [] for a in accs}
    snaps = {}
    try:
        import own_profile as OP
        snaps = {a["handle"]: OP.latest(a["handle"]) for a in accs}
    except Exception:  # noqa: BLE001
        pass
    drop = ((PRD.load_store().get("models") or {}).get(mid) or {}).get("drop")
    lad = None
    try:
        import pmf_ladder as PL
        d, _c = PL.api_get("Vincent")
        lad = next((x for x in d.get("models") or [] if x.get("id") == mid), None)
    except Exception:  # noqa: BLE001
        lad = None
    try:
        guard = PRD.live_money_guard(mid)
    except Exception:  # noqa: BLE001
        guard = None
    ma = {}
    try:
        import model_after as MA
        model, cards, people, ours = MA._live(mid)
        ma = {h: MA.candidates(model, h, cards, people, ours) for h in ("reel", "profile")}
    except Exception:  # noqa: BLE001
        ma = {}
    camps = (_read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    try:
        arm = PRD.arm_tracker(mid, m)
    except Exception:  # noqa: BLE001
        arm = None
    try:
        main = {str(r.get("cluster") or "").upper() for r in sq.get("rows") or [] if ((r.get("cells") or {}).get(mid) or {}).get("state") == "main posting"}
        diag = PRD.diag_live(mid, m, [a["profile_id"] for a in accs], main, guard=guard)
    except Exception:  # noqa: BLE001
        diag = None
    supply = {str(k).upper(): v for k, v in ((_read(ROOT / "state" / "supply_need.json", {}) or {}).get("clusters") or {}).items() if isinstance(v, dict)}
    pace = None
    try:   # Owner answer 10: the accounts' daily pace (the same snapshot Elle's "Start N accounts today" card reads)
        import account_demand as AD
        row = next((x for x in ((AD.load().get("snapshot") or {}).get("models") or []) if (x or {}).get("model") == mid), None)
        p = (row or {}).get("pace") or {}
        if p:
            pace = {"today_left": p.get("today_left") or 0, "line": str(p.get("line") or ""), "behind": "behind" in str(p.get("line") or "")}
    except Exception:  # noqa: BLE001
        pace = None
    pl = None
    try:   # Nov 26: the Money page's profit line (cached spend read; NET minus generation, bills, chat AI)
        import money_views as MV
        p = (MV.spend() or {}).get("profit") or {}
        if p.get("spend") is not None:
            pl = {"costs": p.get("spend"), "profit": p.get("profit"), "scope": "all models"}
    except Exception:  # noqa: BLE001
        pl = None
    from datetime import datetime, timedelta, timezone
    month = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m")
    return {"supply": supply, "pace": pace, "month": month, "pl": pl,
            "model": m, "looks": looks, "refs": refs, "squares": sq, "lineage": lin, "my_reels": my, "accounts": accs,
            "snapshots": snaps, "drop": drop, "ladder": lad, "guard": guard, "model_after": ma, "campaigns": camps, "arm": arm,
            "diagnosis": diag, "names": nm}


def api_get(q: dict, person: str | None) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = (q or {}).get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    if not mid:   # Phase 6: the index Bird's-eye reads first (live models get a full sheet, drafts one road line)
        try:
            import pmf_ladder as PL
            lads = (PL.api_get(person)[0] or {}).get("models") or []
        except Exception:  # noqa: BLE001
            lads = []
        out = index_pure(lads, person)
        try:
            import plain_names as PN
            out = PN.plain_tree(out)
        except Exception:  # noqa: BLE001
            pass
        out = dict(keep_stage_a(out), ok=True)
        if person == "Vincent":   # upbank-1125e: the picture-first Bird's-eye (machine pictures, cluster pictures, market map); Elle none
            try:
                import birdseye_pics as BP
                out["pics"] = BP.live()
            except Exception as e:  # noqa: BLE001  the page draws without pictures and says why
                out["pics"] = {"error": type(e).__name__}
            try:   # calls-1125 (Vincent Nov 25 "yeah", mockup birdseye-v12): every open Board decision ALSO on its own node; the
                # Board's own records (core/node_calls.py), answered through the Board's own endpoints. Elle gets none.
                import node_calls as NCALL
                c = NCALL.live(out.get("models") or [], person)
                if c is not None:
                    out["calls"] = keep_stage_a(c)
            except Exception as e:  # noqa: BLE001  the map draws without its calls and says why
                out["calls"] = {"error": type(e).__name__, "items": [], "count": {}, "total": 0}
        if person == "Elle":   # elle-1126 (mockup birdseye-elle-v2): her Bird's-eye map, whitelisted in core/elle_map.py (no money,
            # no positioning, no market map, no codes); her models carry no road (its steps name persona / pays). No calls: Only-you is Vincent's.
            out["models"] = [{"id": m.get("id"), "name": m.get("name"), "status": m.get("status")} for m in out.get("models") or []]
            try:
                import elle_map as EMAP
                out["elle"] = EMAP.live(out["models"])
            except Exception as e:  # noqa: BLE001  the page says her map could not be read
                out["elle"] = {"error": type(e).__name__}
        return out, 200
    try:
        inp = _inputs(mid)
    except KeyError:
        return {"ok": False, "error": "No such model."}, 404
    out = sheet_pure(inp, person)
    try:
        import plain_names as PN
        out = PN.plain_tree(out)
    except Exception:  # noqa: BLE001
        pass
    out = keep_stage_a(out)
    return dict(out, ok=True), 200


def img_file(q: dict):
    import own_profile as OP
    p = (q or {}).get("p")
    p = str((p[0] if isinstance(p, list) and p else p) or "")
    f = OP.file_path(p)
    return f if f is not None and f.is_file() else None
