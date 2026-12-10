"""sheet_picks (Vincent Nov 26 approved mockup docs/mockups/birdseye-picks-v2-full-1280.png): the market machine's picks inside the
existing Bird's-eye parts. Read-only, from files; Vincent only; nothing invented (a part with no data says so).
  machine: Stage A candidates that pass the volume gate (add), the best rising one under it (watch, with why), small groups held back.
  per live model: girls like her (her look group), the wardrobe + hair pick (her build, better than now), Stage A next (top gate-passing
  candidate), profile picks counted from the bios we hold.
  per draft model: the start-from-the-map road.
ap1128 G1 Task 6.2: stage_a_candidates(model) / stage_a_births() / annotate_rank() turn the Stage A candidates into real clusters per
model (born through core/label_clusters' birth bar and checks, then ranked by core/next_test.rank_clusters like any cluster), behind
the picks_stage_a switch and each model's sourcing scope (core/upstream_switches.pick_mode).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
CANDS_HOOK = LOOKS_HOOK = HER_HOOK = MODELS_HOOK = BIOS_HOOK = None   # tests
_MEMO: dict = {}
TTL = 600


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


_read_real = _read

def _shared(p, default):
    """speed2-1203: a READ-ONLY shared parse (core/json_memo) of a big file; a test's replaced _read is honoured."""
    if _read is not _read_real:
        return _read(p, default)
    try:
        try:
            from . import json_memo as _JM
        except ImportError:
            import json_memo as _JM
    except Exception:  # noqa: BLE001  any doubt = the old read
        return _read(p, default)
    return _JM.shared(p, default)


def _state_campaigns(state_dir, readonly=False):
    """speed-1203: campaigns.json through core.state (its per-process memo) when state_dir is the store core.state reads;
    None = read the file here as before (a test's temp dir, or core.state not importable)."""
    try:
        try:
            from . import state as _S
        except ImportError:
            import state as _S
        if Path(state_dir).resolve() != Path(_S.STATE).resolve():
            return None
        if readonly:   # speed2-1203: the one shared parse, READ ONLY
            return getattr(_S, "campaigns_readonly", _S.get_campaigns)()
        return _S.get_campaigns()
    except Exception:  # noqa: BLE001  any doubt = the old direct read
        return None


def _cands(model: str | None = None) -> list:
    """The market report's Stage A candidates. model = the key a model's own results are filed under (_proof_key): gate_rank then
    weighs her own Reel results on each group (H32-fix our_factor; stagea-ready-1202 SG-3). None = the market's order, no model."""
    if CANDS_HOOK:
        return CANDS_HOOK()
    import market_space_report as R
    return R.report(model=model).get("new_candidates") or []


def _proof_key(m: dict) -> str | None:
    """SG-3: our_proof.group_proof files a model's results under her name, else her id; gate_rank's our_factor reads that key."""
    return (m or {}).get("name") or (m or {}).get("id")


def _looks() -> list:
    if LOOKS_HOOK:
        return LOOKS_HOOK()
    import iterate_view as IV
    ms = _read(STATE / "market_space.json", {}) or {}
    mem = {g: r.get("members") or [] for g, r in ((ms.get("look") or {}).get("groups") or {}).items()}
    return [dict(l, members=mem.get(l["id"], [])) for l in IV.look_metrics()]


def _her(mid: str, looks: list):
    if HER_HOOK:
        return HER_HOOK(mid, looks)
    import iterate_view as IV
    return IV._her_look(mid, looks)


GUARD_HOOK = None   # tests: fn(mid, looks) -> (kept, held_out)


def _guard_fn():
    """ap1128 N: the full fixed-trait guard lives in iterate_view._guarded (looks.guard on all five fixed traits)."""
    if GUARD_HOOK:
        return GUARD_HOOK
    import iterate_view as IV
    return IV._guarded


def _models() -> list:
    if MODELS_HOOK:
        return MODELS_HOOK()
    import pmf_ladder as PL
    d, _ = PL.api_get("Vincent")
    return [{"id": m.get("id"), "name": m.get("name"), "status": m.get("status")} for m in d.get("models") or []]


def _bios() -> list:
    if BIOS_HOOK:
        return BIOS_HOOK()
    hs = (_read(STATE / "sourcing.json", {}) or {}).get("handles") or {}
    hs = hs.values() if isinstance(hs, dict) else hs
    return [str(h.get("bio") or "") for h in hs if h.get("bio")]


US_PLACE = re.compile(r"🇺🇸|\b(miami|fl|florida|chicago|nyc|ny|la|los angeles|boston|texas|tx|cali|california|ucla|usc|minnesota|mn|atlanta|vegas|usa)\b", re.I)
STORY_LINK = re.compile(r"\b(stor(y|ies)|highlights?)\b|⬇|↓|👇", re.I)
BIO_LINK = re.compile(r"link in bio|linktr\.ee|beacons|\.com", re.I)
AGE = re.compile(r"\b(1[89]|2\d)\b")


def _profile() -> dict:
    bios = _bios()
    return {"n": len(bios), "story_or_highlight_link": sum(1 for b in bios if STORY_LINK.search(b)),
            "bio_link": sum(1 for b in bios if BIO_LINK.search(b)), "us_place": sum(1 for b in bios if US_PLACE.search(b)),
            "age": sum(1 for b in bios if AGE.search(b)),
            "needs_apify": "highlights, grid, carousels and pins need the Apify profile reads"}


def build() -> dict:
    cands = _cands()
    add = [c for c in cands if c.get("gate")][:3]
    under = [c for c in cands if not c.get("gate")]
    watch = next((c for c in sorted(under, key=lambda c: (c.get("trend") != "rising", -(c.get("score") or 0)))
                  if c.get("trend") == "rising" and (c.get("creators") or 0) >= 5), None)
    keep = lambda c: {k: c.get(k) for k in ("name", "outlier_rate", "weekly_supply", "creators", "trend", "why")}
    machine = {"add": [keep(c) for c in add], "watch": keep(watch) if watch else None,
               "held_back": len(under) - (1 if watch else 0)}
    looks = _looks()
    prof = _profile()
    models = {}
    for m in _models():
        mid = m.get("id")
        if m.get("status") != "live":
            models[mid] = {"name": m.get("name"), "draft": True,
                           "road": ["Pick an empty spot", "Upload her · she gets rated", "Pick persona", "Pick desire", "Stage A queue ready"]}
            continue
        her = _her(mid, looks)
        try:   # ap1128 G1 Task 6.2: Stage A next is HER list (her holds, her fails, her look neighbourhood), not every model's add[0]
            mine = stage_a_candidates(mid, cands=_cands(_proof_key(m)), looks=looks)   # SG-3: her own results weigh her order
            nxt = mine[0]["name"] if mine else None
        except Exception:  # noqa: BLE001 - a part with no data says so
            nxt = None
        out = {"name": m.get("name"), "like_her": list((her or {}).get("members") or [])[:6], "her_usd_reel": (her or {}).get("usd_reel"),
               "stagea_next": nxt, "profile": prof, "look_pick": None, "look_why": None}
        if her:
            better = sorted([l for l in looks if l.get("build") == her.get("build") and l.get("id") != her.get("id")
                             and (l.get("usd_reel") or 0) >= (her.get("usd_reel") or 0)],
                            key=lambda l: (l.get("usd_reel") or 0) * (1 + max(0.0, min(2.0, l.get("growth") or 0.0))), reverse=True)
            held = []
            if better:   # ap1128 N: the full five-trait guard (face, build, chest, ethnic look, adult age band), not build only
                try:
                    kept, held = _guard_fn()(mid, better)
                except Exception as exc:  # noqa: BLE001 - a guard that cannot run never lets a look through
                    kept, held = [], [{"why": [f"the fixed-trait guard could not run ({type(exc).__name__})"]}]
                ok = {l.get("id") for l in kept}
                better = [l for l in better if l.get("id") in ok]
            if better:
                b = better[0]
                out["look_pick"] = {"look": b["look"], "usd_reel": b.get("usd_reel"), "growth": b.get("growth")}
            elif held:
                out["look_why"] = ("every better look of her build breaks one of her fixed traits: "
                                   + "; ".join(dict.fromkeys(w for h in held for w in (h.get("why") or [])[:2]))[:300])
            else:
                out["look_why"] = "no look of girls with her build beats hers yet"
        else:
            out["look_why"] = "her look is not on the map yet (no live look group with her build)"
        models[mid] = out
    return {"machine": machine, "models": models}


# ------------------------------------------------------------------ ap1128 G1 Task 6.2: Stage A picks become real clusters, per model
# Rules (tests/test_stagea_picks_ap1128.py breaks each once):
#  - only groups that pass the volume gate (R-BANK-GATE numbers, market_space_report.gate_rank) are candidates
#  - never a duplicate of a bank cluster: a group that is a live cluster's home group, or that the birth checks matched to a cluster
#  - never a born cluster that failed for her (per model once R-CLUSTER-PER-MODEL is live; any model's fail before) or that she holds
#  - her look neighbourhood orders her list (her look group's creators 1.0, same-build look groups 0.5)
#  - switch picks_stage_a off = nothing; on = each live model's sourcing scope decides: auto acts (birth), else one shadow line a day
MEMBERS_HOOK = CREATOR_HOOK = DECIDED_HOOK = FAILED_HOOK = HELD_HOOK = LABELS_HOOK = None   # tests


def _labels() -> dict:
    if LABELS_HOOK:
        return LABELS_HOOK()
    return (_shared(ROOT / "state" / "reel_labels.json", {}) or {}).get("labels") or {}   # speed2-1203: read only
NEAR_OWN, NEAR_BUILD = 1.0, 0.5   # GUESS: her own look group counts fully, girls of her build half (an ordering, never a gate)


def _space() -> dict:
    return ((_shared(STATE / "market_space.json", {}) or {}).get("reel") or {}).get("groups") or {}   # speed2-1203: read only


def _members(gid: str) -> list:
    if MEMBERS_HOOK:
        return MEMBERS_HOOK(gid)
    return list((_space().get(gid) or {}).get("members") or [])


def _aliases(gid: str) -> list:
    if MEMBERS_HOOK:
        return []
    return list((_space().get(gid) or {}).get("aliases") or [])


def _creator_fn():
    if CREATOR_HOOK:
        return CREATOR_HOOK
    reels = (_shared(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}   # speed2-1203: read only
    return lambda code: str((reels.get(code) or {}).get("creator") or "").lower() or None


def _decided() -> dict:
    if DECIDED_HOOK:
        return DECIDED_HOOK()
    import label_clusters as LC
    return LC.load().get("decided") or {}


def _failed(mid: str, global_: bool = False) -> set:
    """Clusters failed for this model (global_: for any model, the rule in force until R-CLUSTER-PER-MODEL is live)."""
    if FAILED_HOOK:
        return set(FAILED_HOOK(mid, global_))
    import cluster_bank as CB
    camps = _state_campaigns(ROOT / "state", readonly=True)   # speed2-1203: read only below
    if camps is None:
        camps = (_read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    try:
        import models as M
        accs = M.accounts(M.load())
    except Exception:  # noqa: BLE001
        accs = []
    out = set()
    for t in camps:
        if CB.test_result(t) != "fail" or not CB._cid(t):
            continue
        if global_ or CB.model_of_test(t, accs) == mid:
            out.add(str(CB._cid(t)).upper())
    return out


def _held(mid: str) -> set:
    if HELD_HOOK:
        return set(HELD_HOOK(mid))
    import cluster_bank as CB
    return {str(c).upper() for c in CB.held(mid)}


def _near(mid: str, looks: list) -> dict:
    her = _her(mid, looks)
    if not her:
        return {}
    w = {}
    for l in looks:
        if l.get("build") == her.get("build") and l.get("id") != her.get("id"):
            for h in l.get("members") or []:
                w[str(h).lower()] = max(w.get(str(h).lower(), 0.0), NEAR_BUILD)
    for h in her.get("members") or []:
        w[str(h).lower()] = NEAR_OWN
    return w


def stage_a_candidates(mid: str, cands: list | None = None, looks: list | None = None) -> list:
    """Her Stage A candidates from the map, best first: [{group, name, score, closeness, born, why}]."""
    import cluster_bank as CB
    cands = _cands() if cands is None else cands
    looks = _looks() if looks is None else looks
    decided = _decided()
    failed = _failed(mid, global_=not CB.per_model_on())
    held = _held(mid)
    near = _near(mid, looks)
    creator = _creator_fn()
    labels = _labels()
    out = []
    for c in cands:
        gid = c.get("group") or c.get("name")
        if not c.get("gate") or not gid or c.get("home_of"):
            continue
        dec = next((decided[k] for k in ["map:" + str(gid)] + ["map:" + str(a) for a in _aliases(gid)] if k in decided), {})
        if dec.get("result") in ("same_as", "skipped"):
            continue
        born = str(dec.get("id")).upper() if dec.get("result") == "created" and dec.get("id") else None
        if born and (born in failed or born in held):
            continue
        if not born:   # most of its labelled Reels already fit one bank cluster = that cluster, never a new pick
            import label_clusters as LC
            if LC.map_dup(_members(gid), labels).get("dup_of"):
                continue
        hs = {h for h in (creator(code) for code in _members(gid)) if h}
        close = round(sum(near.get(h, 0.0) for h in hs) / len(hs), 3) if hs and near else 0.0
        out.append({"group": gid, "name": c.get("name"), "score": c.get("score"), "closeness": close, "born": born,
                    "why": ("born as " + born if born else "passes the volume gate; not a bank cluster yet")})
    out.sort(key=lambda x: (-x["closeness"], -(x.get("score") or 0), str(x["group"])))
    return out


def stage_a_births(dry: bool = False, now: str | None = None) -> dict:
    """What the birth bar gets tonight: {"birth": [{group, name, models}], "models": {mid: {mode, candidates}}}. A model whose sourcing
    scope is not auto adds nothing to the birth list; its picks go to the shadow record (one line a model a day; dry writes nothing)."""
    import upstream_switches as US
    day = (now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))[:10]
    looks = _looks()
    birth, per = {}, {}
    for m in _models():
        mid = m.get("id")
        if m.get("status") != "live" or not mid:
            continue
        mode = US.pick_mode("picks_stage_a", mid)
        if mode == "off":
            continue
        mine = stage_a_candidates(mid, cands=_cands(_proof_key(m)), looks=looks)   # SG-3: her own results weigh her order
        new = [c for c in mine if not c["born"]]
        per[mid] = {"mode": mode, "candidates": mine}
        if mode == "act":
            for i, c in enumerate(new):
                row = birth.setdefault(c["group"], {"group": c["group"], "name": c["name"], "models": [], "best": (i, -(c.get("score") or 0))})
                row["models"].append(mid)
                row["best"] = min(row["best"], (i, -(c.get("score") or 0)))
        if not dry:
            import autopilot_shadow as SH
            would = {"birth": [c["group"] for c in new], "rank": [c["born"] for c in mine if c["born"]]}
            ev = {"candidates": [{k: c[k] for k in ("group", "name", "closeness", "score", "born")} for c in mine[:10]],
                  "switch": "picks_stage_a"}
            key = f"picks_stage_a:{mid}:{day}"
            if mode == "act":   # fix1201: her line waits for the label step's answer (record_births), never "did: birth" before it
                per[mid]["shadow"] = {"would": would, "evidence": ev, "key": key}
            else:
                SH.record(mid, "sourcing", would, "not acted: her sourcing scope is not auto", ev, key=key)
    rows = sorted(birth.values(), key=lambda r: (r["best"], str(r["group"])))
    return {"birth": [{k: r[k] for k in ("group", "name", "models")} for r in rows], "models": per}


BORN_WORDS = ("born",)   # fix1201: the label step's answers that mean the pick is now a cluster


def record_births(births: dict, outcome: dict, now: str | None = None) -> int:
    """fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 2): after the label step (core/label_clusters.run) has answered every map pick, ONE
    shadow line per acting model with what really happened. did.birth = the picks now born as a cluster; when that is not every pick,
    did.say + did.outcome give the label step's answer per pick (watching, proposal, join, waiting, same as, born, ...). The line is
    never written before the answer. births = stage_a_births(); outcome = {map group: {"word", "id", "why"}} (label_clusters.
    map_outcomes). The same model and day twice = one line. -> lines written."""
    import autopilot_shadow as SH
    wrote = 0
    for mid, m in ((births or {}).get("models") or {}).items():
        sh = (m or {}).get("shadow")
        if not isinstance(sh, dict):
            continue
        would = sh["would"]
        sent = list(would.get("birth") or [])
        word = {g: str(((outcome or {}).get(g) or {}).get("word") or "no answer") for g in sent}
        did = {"birth": [g for g in sent if word[g] in BORN_WORDS], "rank": list(would.get("rank") or [])}
        if did["birth"] != sent:
            cnt: dict = {}
            for g in sent:
                cnt[word[g]] = cnt.get(word[g], 0) + 1
            did["say"] = "the label step answered: " + ", ".join(f"{k} {w}" for w, k in sorted(cnt.items(), key=lambda t: (-t[1], t[0])))
            did["outcome"] = word
        ev = dict(sh.get("evidence") or {}, outcome={g: (outcome or {}).get(g) for g in sent}, answered_at=now)
        wrote += int(bool(SH.record(mid, "sourcing", would, did, ev, key=sh["key"])))
    return wrote


def annotate_rank(out: list, model: str | None, tests: list | None = None) -> None:
    """The hook in next_test.rank_clusters (ap1128 G1). Only while picks_stage_a is on AND her sourcing scope is auto: a cluster that
    failed for her model is never offered again, and a cluster the machine bore from a map group says so. Otherwise nothing."""
    import upstream_switches as US
    if not model or US.pick_mode("picks_stage_a", model) != "act":
        return
    import cluster_bank as CB
    failed = _failed(model, global_=not CB.per_model_on())
    born = {str(d.get("id")).upper(): k[4:] for k, d in _decided().items()
            if str(k).startswith("map:") and isinstance(d, dict) and d.get("result") == "created" and d.get("id")}
    out[:] = [x for x in out if str(x.get("cluster_id") or "").upper() not in failed
              or x.get("pop_retry")]   # ap1129 TR change 4: next_test marked it as her ONE retry (R-STAGEA-POP-RETRY in force)
    for x in out:
        g = born.get(str(x.get("cluster_id") or "").upper())
        if g:
            x["machine_pick"] = {"group": g, "why": "born by the sourcing machine from a map group that passes the volume gate"}
    _annotate_closeness(out, model)   # Nov 30: setting stage_a_rank_closeness (off = nothing)


CODES_HOOK = RANK_HOOK = None   # tests
RANK_SETTING = "stage_a_rank_closeness"   # state/upstream.json settings; absent = off = the old order
MIN_CREATORS = 5   # GUESS (the volume gate's own creator minimum): fewer creators = closeness unknown, never a 1.0 from one girl


def _rank_on() -> bool:
    if RANK_HOOK:
        return bool(RANK_HOOK())
    import test_close as TC
    return TC.on(RANK_SETTING)


def _codes_by(cids: list) -> dict:
    """{vertical id: [its labelled source Reel codes]} by the one sorter every other step uses (core/verticals.assign)."""
    if CODES_HOOK:
        return CODES_HOOK(cids)
    import verticals as VT
    vl = VT.verticals()
    want = {str(c).upper() for c in cids}
    out = {c: [] for c in want}
    for code, lab in _labels().items():
        v = str(VT.assign(lab, code, vl)).upper()
        if v in want:
            out[v].append(code)
    return out


def closeness_for(mid: str, cids: list, looks: list | None = None) -> dict:
    """Nov 30 (Vincent: rank Stage A by girls close to her on the market map). Per vertical: the share of its source creators who are
    girls like her (her own look group 1.0, same build 0.5: _near). {cid: {closeness (None = unknown), creators, near}}; {} when
    her place on the map is not known."""
    looks = _looks() if looks is None else looks
    near = _near(mid, looks)
    if not near:
        return {}
    creator = _creator_fn()
    by = _codes_by(list(cids))
    out = {}
    for cid in cids:
        hs = {h for h in (creator(c) for c in by.get(str(cid).upper(), by.get(cid, []))) if h}
        n_near = sum(1 for h in hs if near.get(h))
        close = round(sum(near.get(h, 0.0) for h in hs) / len(hs), 3) if len(hs) >= MIN_CREATORS else None
        out[cid] = {"closeness": close, "creators": len(hs), "near": n_near}
    return out


def _annotate_closeness(out: list, model: str) -> None:
    """Setting on: each row gets closeness + why, and rank_close (the number next_test sorts on first). Any miss = nothing added."""
    try:
        if not _rank_on():
            return
        got = closeness_for(model, [x.get("cluster_id") for x in out if x.get("cluster_id")])
    except Exception:  # noqa: BLE001 - never blocks a pick: the old order stays
        return
    if not got:
        return
    for x in out:
        g = got.get(x.get("cluster_id"))
        if not g:
            continue
        x["closeness"] = g["closeness"]
        x["rank_close"] = g["closeness"] or 0.0
        x["closeness_why"] = (f"{g['near']} of {g['creators']} creators in it are girls like her" if g["closeness"] is not None
                              else f"too few creators to say ({g['creators']}, needs {MIN_CREATORS})")


def view(person: str | None) -> dict:
    if person != "Vincent":
        return {"models": {}, "why": "Vincent only"}
    hooked = any((CANDS_HOOK, LOOKS_HOOK, HER_HOOK, MODELS_HOOK, BIOS_HOOK, MEMBERS_HOOK, DECIDED_HOOK, FAILED_HOOK, HELD_HOOK, LABELS_HOOK, GUARD_HOOK))
    if not hooked and _MEMO.get("at", 0) > time.time() - TTL:
        return _MEMO["v"]
    v = build()
    if not hooked:
        _MEMO.update(at=time.time(), v=v)
    return v


if __name__ == "__main__":
    print(json.dumps(view("Vincent"), default=str)[:3000])
