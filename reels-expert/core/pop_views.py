"""popup-1124 (Vincent Nov 24: "everything lives inside the Board, click stuff and a popup shows up to control it"; "everything needs to
go back together and only in a few DB"): one READ-ONLY view per object for the Board's popups.

Each view joins the object's OWNER stores (state/STORES register) and never writes. Actions in a popup go through the endpoints
that already exist (posting switch, profile ticks, decide/cap, inbox, sourcing). A block whose store can't be read says "not read";
the rest of the popup still shows. Elle's views carry no money and no positioning numbers.

Objects: account (accounts + models + qual_flow + account_checks + post_switch + profile_setup + the HUD test lanes),
test (the HUD lanes + campaigns + bridge jobs per Reel), cluster (source_clusters + supply_need + source_supply + its Reels),
reel (remake_ok + paid renders + render cap + bridge jobs).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
BRIDGE_DB = "/var/lib/dot-bridge/queue.sqlite"
PEOPLE = ("Vincent", "Elle")
OBJECTS = ("account", "test", "cluster", "reel")
TTL = 30
_LOCK = threading.Lock()
_MEMO: dict = {}
NA = "not read"


def _j(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _lanes() -> list:
    """[(model id, model name, lane)] from the HUD feed's test lanes (game_stats.tests)."""
    out = []
    for m in (_j("game_stats.json", {}) or {}).get("tests") or []:
        for ln in m.get("lanes") or []:
            out.append((m.get("model"), m.get("name"), ln))
    return out


def _bridge(sql: str, args: tuple) -> list:
    try:
        c = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=5)
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return []


# ---------------------------------------------------------------- Reel making steps (from the bridge jobs of one test or EC)
STEPS = ["Source", "First frame", "Render", "Captions + QA", "Review", "Scheduled", "Posted"]


def step_of(job_id: str, state: str, remake: dict | None, handoff: dict | None) -> tuple[str, str]:
    """Pure. (step, mark) for one Reel from its newest bridge job + its Review/remake record + its handoff.
    mark: 'work' (a bot is on it), 'stuck' (blocked / held), 'done' (posted) or ''."""
    st = str(state or "")
    rm = remake or {}
    if (handoff or {}).get("post_url") or rm.get("state") in ("published_as_is", "posted"):
        return "Posted", "done"
    if rm.get("state") in ("waiting", "fix"):
        return "Review", ("stuck" if rm.get("held") else "")
    if rm.get("state") == "approved":
        return "Scheduled", ""
    j = job_id.lower()
    step = "First frame" if re.search(r"-ff\d*$|first.?frame", j) else "Captions + QA" if re.search(r"finish|caption|qa", j) else "Render"
    mark = "stuck" if st in ("blocked", "failed") else "work" if st in ("running", "leased", "claimed", "queued", "offered") else ""
    if st == "completed" and step != "Captions + QA":
        step = "Captions + QA" if step == "Render" else "Render"
    return step, mark


def reels_of(prefix: str, remakes: dict, cap_of=None) -> list:
    """Every Reel of one test, keyed by its EC CARD id (the bridge handoffs' ec_card, e.g. C1-REPAIR-20261112-EC04) so the Reel popup
    opens it and its Review state is its own record only. A job not yet handed off borrows the card id of a sibling job of the SAME
    test and EC number; with none it keeps a test-scoped key (no record from another batch is attached). Newest job = its step;
    posted when ANY handoff row of its jobs has a post_url."""
    rows = _bridge("SELECT job_id, state, updated_at FROM jobs WHERE job_id LIKE ? ORDER BY updated_at DESC LIMIT 200", (f"%{prefix}%",))
    card, posted = {}, set()
    for jid, ec_card, url in _bridge("SELECT job_id, ec_card, post_url FROM handoffs WHERE job_id LIKE ?", (f"%{prefix}%",)):
        if ec_card:
            card.setdefault(jid, ec_card)
        if url:
            posted.add(jid)
    num = {}   # EC number within this test -> its card id (from any handed-off job)
    for jid, c in card.items():
        m = re.search(r"-(ec\d+)", jid, re.I)
        if m:
            num.setdefault(m.group(1).upper(), c)
    groups: dict = {}
    for jid, st, at in rows:
        m = re.search(r"-(ec\d+)", jid, re.I)
        if not m:
            continue
        key = card.get(jid) or num.get(m.group(1).upper()) or f"{prefix}-{m.group(1).upper()}"
        groups.setdefault(key, []).append((jid, st))
    out = []
    for key, jobs in groups.items():
        jid, st = jobs[0]   # newest first
        rm = remakes.get(key)
        hand = {"post_url": "x"} if any(j in posted for j, _ in jobs) else None
        step, mark = step_of(jid, st, rm, hand)
        out.append({"ec": key, "job": jid, "state": st, "step": step, "mark": mark})
    return sorted(out, key=lambda r: r["ec"])


_NUM = re.compile(r"\b(US|PVR|profile visits?)\b[^.;·]*?[\d.]+\s*%", re.I)


def _elle_test(t: dict | None) -> dict | None:
    """Elle sees a test's state, never its positioning numbers: why / verdict dropped, US / PVR percentages cut from the window."""
    if not t:
        return t
    return dict(t, why=None, verdict=None, window=_NUM.sub("", str(t.get("window") or "")).strip(" ·,") or None)


# ---------------------------------------------------------------- the four views
def account(pid: str, person: str) -> dict | None:
    import models as M
    accs = M.accounts(include_archived=True)
    a = next((x for x in accs if x.get("profile_id") == pid or str(x.get("handle")).lstrip("@") == pid.lstrip("@")), None)
    if not a:
        return None
    pid = a["profile_id"]
    handle = "@" + str(a.get("handle") or "").lstrip("@") if a.get("platform") == "instagram" else a.get("handle")
    chk = ((_j("account_checks.json", {}) or {}).get("accounts") or {}).get(pid)
    ps = _j("post_switch.json", {}) or {}
    pkey = next((k for k in (pid, str(handle), str(handle).lstrip("@")) if k in (ps.get("paused") or {})), pid)
    paused = (ps.get("paused") or {}).get(pkey)
    setup = None
    try:
        import qual_flow as Q
        f = Q.cached_facts()
        setup = NA if not f else next((r for r in (Q.derive(f).get("accounts") or []) if r.get("profile_id") == pid), None)
    except Exception:  # noqa: BLE001
        setup = NA
    prof = None
    try:
        import profile_setup as PS
        v = PS.view(a.get("model") or "", M.load(), accs)
        prof = [{"item": r["label"], "state": (r["cells"].get(pid) or {}).get("state")} for r in v["rows"]] if any(x["id"] == pid for x in v["accounts"]) else []
    except Exception:  # noqa: BLE001
        prof = None
    tests = [{"model": n, **ln} for _m, n, ln in _lanes() if str(ln.get("handle") or "").lstrip("@") == str(handle or "").lstrip("@")]
    if person == "Elle":   # no positioning numbers on Elle's views
        tests = [dict(t, test=_elle_test(t.get("test"))) for t in tests]
    return {"object": "account", "id": pid, "title": handle, "model": a.get("model"), "platform": a.get("platform"), "role": a.get("role"),
            "status": ({"state": chk.get("state"), "health": (chk.get("server") or {}).get("health"), "detail": (chk.get("server") or {}).get("detail"),
                        "zernio": chk.get("zernio_connected"), "phone": (chk.get("phone") or {}).get("value")} if chk else NA),
            "posting": {"stopped_all": bool(ps.get("stopped")), "paused": bool(paused), "why": (paused or {}).get("why") if paused else None},
            "setup": (NA if setup == NA else {"state": setup.get("state"), "done": setup["checklist"]["done"], "total": setup["checklist"]["total"],
                       "items": [{"label": i["label"], "done": i["done"], "who": i.get("who"), "how": i.get("how")} for i in setup["checklist"]["items"]]}
                      if setup else None),
            "profile": prof if prof is not None else NA, "tests": tests,
            "actions": [{"label": "Resume posting" if paused else "Pause posting", "post": "/api/coo/v1/posting",
                         "body": {"do": "resume" if paused else "pause", "account": pkey if paused else pid, "why": "from the account popup"}}]}


def test(tid: str, person: str) -> dict | None:
    hit = next(((m, n, ln) for m, n, ln in _lanes() if (ln.get("test") or {}).get("id") == tid), None)
    camps = (_j("campaigns.json", {}) or {}).get("campaigns") or []
    c = next((x for x in camps if x.get("id") == tid), None)
    if not hit and not c:
        return None
    m, n, ln = hit or (None, None, {})
    t = (ln or {}).get("test") or {}
    rem = ((_j("remake_ok.json", {}) or {}).get("ecs")) or {}
    reels = reels_of(tid.replace("_", ""), rem)
    out = {"object": "test", "id": tid, "title": (c or {}).get("name") or f"{t.get('cluster')} · {t.get('stage')}", "model": n,
           "account": (ln or {}).get("handle"), "cluster": t.get("cluster") or ((c or {}).get("strategy_cluster") or {}).get("id"),
           "stage": t.get("stage") or (c or {}).get("ofm_stage"), "start": (c or {}).get("start"), "window": t.get("window"),
           "why": t.get("why"), "verdict": t.get("verdict"), "next": (ln or {}).get("next"),
           "steps": STEPS, "reels": reels, "count": {s: sum(1 for r in reels if r["step"] == s) for s in STEPS}}
    if person == "Elle":   # no positioning numbers on Elle's view
        out.update(_elle_test({"why": out["why"], "verdict": out["verdict"], "window": out["window"]}))
    return out


_TRUTH: dict = {}


def _truth(SP):
    """stagea_page._truth_parts() (analyst clusters + live ids) at most once per 10 min."""
    hit = _TRUTH.get("t")
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    v = SP._truth_parts()
    _TRUTH["t"] = (time.time(), v)
    return v


def cluster(cid: str, person: str) -> dict | None:
    cid = cid.upper()
    sc = _j("source_clusters.json", {}) or {}
    d = (sc.get("discovered") or {}).get(cid)
    sup = ((_j("supply_need.json", {}) or {}).get("clusters") or {}).get(cid)
    ss = ((_j("source_supply.json", {}) or {}).get("clusters") or {}).get(cid)
    camps = (_j("campaigns.json", {}) or {}).get("campaigns") or []
    label = next((((x.get("strategy_cluster") or {}).get("label")) for x in camps if ((x.get("strategy_cluster") or {}).get("id") == cid)), None)
    if not (d or sup or ss or label):
        return None
    reels = []
    try:
        import stagea_page as SP
        r, lab = SP._store()
        an, live = _truth(SP)
        for x in ((SP.sources(cid, r, lab, an, live) or {}).get("reels") or [])[:6]:
            md = x.get("media") or {}
            reels.append({"code": x.get("code"), "creator": x.get("creator"), "views": x.get("views"), "thumb": md.get("thumb"),
                          "embed": md.get("embed") or f"https://www.instagram.com/reel/{x.get('code')}/embed/"})
    except Exception:  # noqa: BLE001
        reels = []
    where = [{"model": n, "account": ln.get("handle"),
              "stage": (ln.get("test") or {}).get("stage") if (ln.get("test") or {}).get("cluster") == cid else "queued next"}
             for _m, n, ln in _lanes() if (ln.get("test") or {}).get("cluster") == cid or (ln.get("next") or {}).get("cluster") == cid]
    merged = [k for k, v in (sc.get("merged") or {}).items() if (v or {}).get("into") == cid]
    usable, in_use, thr = (ss or {}).get("usable"), (ss or {}).get("in_use"), (ss or {}).get("threshold") or 14
    return {"object": "cluster", "id": cid, "title": (d or {}).get("name") or label or cid, "premise": (d or {}).get("premise") or label,
            "examples": [{"code": e.get("code"), "handle": e.get("handle"), "what": e.get("what_happened")} for e in (d or {}).get("examples") or []][:6],
            "kind": (sup or {}).get("kind") or ("candidate" if d else None), "weeks": (sup or {}).get("weeks_left"), "low": bool((sup or {}).get("low")),
            "sources": {"fresh": None if usable is None else (usable or 0) - (in_use or 0), "need": thr},
            "reels": reels, "where": where, "merged_from": merged, "created": str((d or {}).get("created_at") or "")[:10] or None,
            "actions": [{"label": "Add creators", "open": "sourcing"}]}


def reel(ec: str, person: str) -> dict | None:
    """One Reel by its EC card id: its Review record (remake_ok) when it has one, its paid renders vs cap, and ONLY its own jobs
    (bridge handoffs with that ec_card). A card that only the bridge knows still opens (no Review record yet)."""
    rem = ((_j("remake_ok.json", {}) or {}).get("ecs")) or {}
    key = next((k for k in rem if k.upper() == ec.upper()), None)
    jids = [r[0] for r in _bridge("SELECT job_id, post_url FROM handoffs WHERE ec_card = ?", (key or ec,))]
    if not key and not jids:
        return None
    key = key or ec
    e = rem.get(key) or {}
    paid = cap = None
    try:
        import remake_ok as RO
        import higgsfield_step as HS
        paid, cap = len(RO._paid(key)), HS.render_cap(key)
    except Exception:  # noqa: BLE001
        pass
    jobs = _bridge(f"SELECT job_id, state, updated_at FROM jobs WHERE job_id IN ({','.join('?' * len(jids))}) ORDER BY updated_at DESC",
                   tuple(jids)) if jids else []
    out = {"object": "reel", "id": key, "title": key, "review": e.get("state") or "not in Review yet", "paid": paid, "cap": cap,
           "at_cap": paid is not None and cap is not None and paid >= cap and e.get("state") in ("waiting", "fix"),
           "jobs": [{"job": j, "state": s} for j, s, _ in jobs]}
    if out["at_cap"] and person == "Vincent":
        out["actions"] = [{"label": lab, "post": "/api/decide/v1", "body": {"op": "cap", "ec": key, "choice": lab}}
                          for lab in ("Remake once more", "Skip this source", "Park")]
    return out


VIEWS = {"account": account, "test": test, "cluster": cluster, "reel": reel}


STAGE_WORDS = {"stage_a": "first test", "usr_repair": "repair test", "production": "main posting", "qualifying": "warming up",
               "in_test": "in a test", "setup": "in setup", "training": "training", "pvr_gate": "profile-visit test"}
_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _job_words(job: str) -> str:
    m = re.match(r"^job-(\d{4})(\d{2})(\d{2})-.*?ec\d+-?(.*)$", str(job or ""))
    if not m:
        return "a job"
    rest = m.group(4).replace("-", " ").strip()
    return f"made {_MON[int(m.group(2)) - 1]} {int(m.group(3))}" + (f" · {rest}" if rest else "")


def plainify(v: dict, nm: dict) -> dict:
    """Pure. plain-1124b (Vincent: "I hate IDS an jargon"): names and plain words in what a popup shows; ids stay for opening."""
    import plain_names as PN
    o = v.get("object")
    if o == "test":
        st = STAGE_WORDS.get(str(v.get("stage") or ""), str(v.get("stage") or "").replace("_", " "))
        v["title"] = " · ".join(x for x in (nm.get(v.get("cluster")), st, v.get("account")) if x) or "this test"
        v["stage_words"] = st
    elif o == "reel":
        v["title"] = PN.reel_name(v.get("id"), nm)
        for j in v.get("jobs") or []:
            if isinstance(j, dict):
                j["label"] = _job_words(j.get("job"))
    elif o == "cluster":
        v["title"] = nm.get(v.get("id")) or PN._words(v.get("title")) or "this cluster"
    for k in ("why", "window", "premise", "sub", "note", "verdict"):
        if isinstance(v.get(k), str):
            v[k] = PN.plain(v[k], nm)
    if isinstance(v.get("next"), dict) and v["next"].get("cluster"):
        v["next"]["name"] = nm.get(v["next"]["cluster"]) or "the next cluster"
    v["names"] = nm
    return v


def api_get(person: str | None, q: dict) -> tuple[dict, int]:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    pick = lambda k: str((q.get(k)[0] if isinstance(q.get(k), list) and q.get(k) else q.get(k)) or "")  # noqa: E731
    o, oid = pick("o"), pick("id")
    if o not in VIEWS or not oid:
        return {"ok": False, "error": "Unknown object."}, 400
    key = (person, o, oid)
    now = time.time()
    with _LOCK:
        hit = _MEMO.get(key)
    if pick("fresh"):
        forget()
    elif hit and now - hit[0] < TTL:
        return hit[1], 200
    v = VIEWS[o](oid, person)
    if v is None:
        return {"ok": False, "error": f"No {o} {oid} on record."}, 404
    import plain_names as PN
    out = {"ok": True, "person": person, **plainify(v, PN.names())}
    with _LOCK:
        _MEMO[key] = (now, out)
        if len(_MEMO) > 300:
            _MEMO.clear()
    return out, 200


def forget() -> None:
    with _LOCK:
        _MEMO.clear()
