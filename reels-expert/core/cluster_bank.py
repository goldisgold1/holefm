"""Cluster bank (upbank-1125, plan docs/superpowers/plans/2026-11-25-upstream-banks.md). Bank state lives on the cluster rows of
state/source_clusters.json (row["bank"]); this module holds the rules on top. No second store.

Phase 0 parts:
  state_of(cid, st)        one state per id: merged > archived > the row's bank.state > live_legacy          (Task 0.7)
  load()                   the cluster file (SVF.cluster_state; tests: UPBANK_STATE_DIR/source_clusters.json)
  one_state_problems(st)   ids that are live AND archived/merged (the stale rows the clean fixed)            (Task 0.7)
  model_of_test(t, accs)   the model a test ran for (its model, else profile_id -> model via models.accounts) (Task 0.8)
  held(model, hold)        clusters held "old" for ONE model; held_all = held for every live model; kept       (Task 0.8)
  migrate_hold(hold)       the flat Nov 13 hold -> {"models": {"M1": {"old": [...]}}, "keep": [...]}            (Task 0.8)
Phase 2 parts (Owner answer 2: the bank moves by itself, logged, Vincent can Undo / Override):
  sources / week_row / flow / gate   usable sources (R-SOURCE-US), weekly flow by post date, the bank gate (R-BANK-GATE)   (Task 2.3)
  auto_run / plan_moves / enter / undo / override / release / actions   automatic entry, drying, retire + the audit log    (Task 2.3)
  first_test_refusal                 a first test needs a bank cluster (main posting needs no entry)                      (Task 2.3)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("UPBANK_STATE_DIR") or ROOT / "state")
STATES = ("merged", "archived", "watch", "bank", "live_legacy")


def cause_words(err: str, outage: bool) -> str:
    """Pure. plain-1125b: a label failure as plain words, never raw error text."""
    e = str(err or "").lower()
    if outage:
        return "Gemini credits or quota (labels are a payment, Vincent's)"
    if "yt-dlp" in e or "instagram link" in e or "download" in e:
        return "video download blocked by Instagram"
    return "other errors"


def _read(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


_read_real = _read


def load() -> dict:
    """The cluster file. Live: through source_video_fit.cluster_state (its defaults). Tests: UPBANK_STATE_DIR."""
    if os.environ.get("UPBANK_STATE_DIR"):
        d = _read(STATE / "source_clusters.json", {}) or {}
        for k in ("discovered", "merged", "archived"):
            d.setdefault(k, {})
        return d
    import source_video_fit as SVF
    return SVF.cluster_state()


def state_of(cid: str, st: dict | None = None) -> str:
    """merged wins, then archived, then the row's bank.state ("watch" | "bank"), else live_legacy (C2, C5 and today's NC rows)."""
    st = st if st is not None else load()
    c = str(cid or "").upper()
    if c in {str(k).upper() for k in (st.get("merged") or {})}:
        return "merged"
    if c in {str(k).upper() for k in (st.get("archived") or {})}:
        return "archived"
    row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == c), None)
    if row is None:   # upbank-1125 Phase 2: a catalog cluster (C2, C5) has no discovered row; its bank state lives in st["catalog_bank"]
        row = {"bank": (st.get("catalog_bank") or {}).get(c)}
    b = (row.get("bank") or {}).get("state") if isinstance(row.get("bank"), dict) else None
    return b if b in ("watch", "bank") else "live_legacy"


def _campaigns_readonly():
    """speed2-1203 (40-account stress test: main_posting re-parsed the whole campaigns.json once per account ranking, 10% of
    slot_plan). state.campaigns_readonly (v280: one shared parse, READ ONLY) when this store is core.state's and _read is not a
    test's; None = read the file here as before."""
    if _read is not _read_real:
        return None
    try:
        try:
            from . import state as _S
        except ImportError:
            import state as _S
        ro = getattr(_S, "campaigns_readonly", None)
        if ro is None or (ROOT / "state" / "campaigns.json").resolve() != Path(_S.CAMPAIGNS).resolve():
            return None
        camps = ro()
        return (list(camps.values()) if isinstance(camps, dict) else camps) or []
    except Exception:  # noqa: BLE001  any doubt = the old direct read
        return None


def main_posting(hold: dict | None = None, camps: list | None = None) -> set:
    """Clusters in main posting: the hold's keep list (C2, C5) + clusters of a live Production test (campaigns ofm_stage production,
    not failed or archived). A main-posting cluster is never a merge source and needs no bank entry for its own posting."""
    out = set(kept(hold))
    if camps is None:
        camps = _campaigns_readonly()
    if camps is None:
        camps = (_read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
        camps = list(camps.values()) if isinstance(camps, dict) else camps
    for t in camps or []:
        if not isinstance(t, dict) or t.get("ofm_stage") != "production" or t.get("archived") or t.get("failed"):
            continue
        sc = t.get("strategy_cluster")
        sc = sc.get("id") if isinstance(sc, dict) else sc
        if sc:
            out.add(str(sc).upper())
    return out


def one_state_problems(st: dict) -> list[str]:
    """Ids whose row says live while the id is archived or merged (two states at once)."""
    gone = {str(k).upper() for k in (st.get("archived") or {})} | {str(k).upper() for k in (st.get("merged") or {})}
    return sorted(k for k, v in (st.get("discovered") or {}).items() if isinstance(v, dict) and v.get("live") and str(k).upper() in gone)


# ------------------------------------------------------------------ Task 0.8: a test blocks a cluster only for its own model
FIRST_MODEL = "M1"   # the Nov 13 hold was made for Scarlett (the only model then)


def _models(d: dict | None = None) -> dict:
    if d is not None:
        return d
    import models as M
    return M.load()


def model_name(mid: str | None, d: dict | None = None) -> str:
    try:
        return str(((_models(d).get("models") or {}).get(mid) or {}).get("name") or mid or "this model")
    except Exception:  # noqa: BLE001
        return str(mid or "this model")


def live_models(d: dict | None = None) -> list[str]:
    """Models past draft and not retired (a draft model has no column and no hold)."""
    try:
        ms = _models(d).get("models") or {}
    except Exception:  # noqa: BLE001
        return [FIRST_MODEL]
    return sorted(k for k, v in ms.items() if (v or {}).get("status") not in ("draft", "retired")) or [FIRST_MODEL]


def model_of_test(t: dict, accounts: list) -> str | None:
    """The model a test ran for: its own `model` field, else its account's model (models.accounts rows)."""
    if not isinstance(t, dict):
        return None
    if t.get("model"):
        return str(t["model"])
    pid = str(t.get("profile_id") or "")
    return next((str(a.get("model")) for a in accounts or [] if str(a.get("profile_id")) == pid and a.get("model")), None)


def model_of_account(profile_id: str | None, accounts: list | None = None) -> str | None:
    if not profile_id:
        return None
    if accounts is None:
        try:
            import models as M
            accounts = M.accounts(M.load())
        except Exception:  # noqa: BLE001
            return None
    return next((str(a.get("model")) for a in accounts if str(a.get("profile_id")) == str(profile_id) and a.get("model")), None)


def migrate_hold(h: dict) -> dict:
    """Pure, idempotent: the flat Nov 13 hold {"old": [...], "keep": [...]} -> {"models": {"M1": {"old": [...]}}, "keep": [...]}."""
    h = dict(h or {})
    if "models" in h and "old" not in h:
        return h
    models = dict(h.get("models") or {})
    if "old" in h:
        row = dict(models.get(FIRST_MODEL) or {})
        row["old"] = sorted(set(row.get("old") or []) | set(h.pop("old") or []), key=lambda c: (len(str(c)), str(c)))
        row.setdefault("at", h.get("at"))
        models[FIRST_MODEL] = row
    h["models"] = models
    h.setdefault("migrated", "upbank-1125: the hold is per model (R-CLUSTER-PER-MODEL); the Nov 13 list was made for Scarlett")
    return h


def _hold(hold: dict | None) -> dict:
    if hold is None:
        hold = _read(ROOT / "state" / "stage_a_hold.json", {}) or {}
    return migrate_hold(hold)


def per_model_on() -> bool:
    """Held until R-CLUSTER-PER-MODEL is live (core/upstream_switches)."""
    try:
        import upstream_switches as US
        return US.on("per_model")
    except Exception:  # noqa: BLE001
        return False


def held_global(hold: dict | None = None) -> set:
    """The rule in force before R-CLUSTER-PER-MODEL: every model's held list counts for every model."""
    h = _hold(hold)
    if h.get("lifted_at"):
        return set()
    keep = {str(c).upper() for c in h.get("keep") or []}
    return {str(c).upper() for row in (h.get("models") or {}).values() for c in (row or {}).get("old") or []} - keep


def held(model: str | None, hold: dict | None = None) -> set:
    """Clusters held "old" for one model (minus the kept Production ones). Lifted hold or unknown model: none.
    Switch off (rule not live): the global hold."""
    h = _hold(hold)
    if not per_model_on():
        return held_global(h)
    if h.get("lifted_at") or not model:
        return set()
    keep = {str(c).upper() for c in h.get("keep") or []}
    return {str(c).upper() for c in ((h.get("models") or {}).get(model) or {}).get("old") or []} - keep


def held_all(hold: dict | None = None, models: list | None = None) -> set:
    """For views with no model: clusters held for EVERY live model (one live model = exactly today's list)."""
    if not per_model_on():
        return held_global(hold)
    ms = models if models is not None else live_models()
    sets = [held(m, hold) for m in ms]
    return set.intersection(*sets) if sets else set()


def kept(hold: dict | None = None) -> set:
    h = _hold(hold)
    return set() if h.get("lifted_at") else {str(c).upper() for c in h.get("keep") or []}


# ------------------------------------------------------------------ Task 2.3 + Owner answer 2: weekly flow, the gate, automatic bank moves
# Vincent Nov 25 (on the v2 Board mockup): "It auto merges and auto approves, why do I have to approve it? The tests are auto-approved but I
# can override and review." So bank entry, drying / retire exits and comebacks run BY THEMSELVES when the rule passes; each writes one
# audit line in state/bank_actions.json (this module is its one writer) and can be undone or overridden by Vincent. Nothing is deleted.
GATE = {"usable": 18, "new_per_week": 0, "weeks": 4, "creators": 5}   # R-SUPPLY (Vincent Nov 30): 18+ usable & 5+ creators enters bank (new_per_week=0)
DRY_NEW, DRY_WEEKS = 2, 4      # GUESS (Q10, "ok"): under 2 new usable sources a week for 4 weeks -> back to the watch list
RETIRE_FAILS = 3               # GUESS (Q10, "ok"): failed with 3 model-positions and passed with none -> retired (archived)
HOLD_DAYS = 28                 # after an Undo the rule does not redo the same move for 4 weeks (the plan's "asked again after 4 more weeks")
KEEP_WEEKS = 26
FIT_MIN = 60                   # R-SOURCE-US: cluster fit 60+ (verticals mode off only: vert-labels-1201, label_verticals)
US_MIN = 60                    # R-SOURCE-US: US 60+
MAX_S = 30.0                   # R-SOURCE-US: 30 s or shorter
# lang-1201 (Vincent Dec 1 2026: "remove that US thingy to be a good stage a, thats only for qualifcations if its a new and we
# dont have qualifcations bank"; "we always use the subtle cue anyway").
# Stage A and production sources need English or no speech: the language part of the Analyst's US read, LANG_MIN of 30.
# Her words are copied from the source (R-USR); we add the subtle US cue ourselves, so culture and hook do not gate a source.
# US_MIN (the whole US score) stays only for a new model's Qualification with an empty bank: source_us_ok(us, purpose="qual").
LANG_MIN = 18


def source_us_ok(us, *, purpose: str = "stagea", media: dict | None = None) -> bool:
    """us = the Analyst's US read {"score", "parts": {"language", ...}}; media = the same read's media block. An old read without
    parts keeps the US_MIN bar. lang-1201b: a Reel with no speech (media.transcription_status "no_speech") passes for Stage A."""
    if purpose != "qual" and isinstance(media, dict) and media.get("transcription_status") == "no_speech":
        return True
    if not isinstance(us, dict):
        return False
    score = us.get("score")
    lang = (us.get("parts") or us.get("breakdown") or {}).get("language")
    if purpose == "qual" or not isinstance(lang, (int, float)):
        return isinstance(score, (int, float)) and score >= US_MIN
    return lang >= LANG_MIN


def unknown_length_blocks() -> bool:
    """AUDIT_ENG fix 4 (Nov 30) setting: state/upstream.json settings.unknown_length_not_usable (absent = off = as before: an unknown
    length counts as usable). On: a source whose length is not known is not usable for making until it is measured (probed)."""
    try:
        d = json.loads((STATE / "upstream.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return ((d.get("settings") or {}) if isinstance(d, dict) else {}).get("unknown_length_not_usable") is True
AUTO = "server (rule R-BANK-GATE)"
FOUNDING_WORDS = ('Vincent, Nov 25 2026: "We dont need a lot of cluster we need quality high volume cluster" + "It auto merges and auto '
                  'approves, why do I have to approve it?" (founding members: the two main-posting clusters, on their stock)')
ACTIONS = STATE / "bank_actions.json"
ACT_LOCK = STATE / ".bank_actions.lock"
KIND_WORDS = {"watching": "moved to watching (below the volume bar, fits no vertical)",   # BIRTHGATE (core/verticals.fold)
              "enter": "entered the bank", "drying": "left the bank (drying)", "retire": "retired", "revive": "came back",
              "merge": "merged", "override": "set by Vincent"}


def bank_on() -> bool:
    try:
        import upstream_switches as US
        return US.on("bank_gate")
    except Exception:  # noqa: BLE001
        return False


def gate_cfg() -> dict:
    """GATE, or the numbers of R-BANK-GATE once it is live (its value carries the same keys)."""
    try:
        import upstream_switches as US
        t = _read(US.RULES, {}) or {}
        r = next((x for x in t.get("rules") or [] if isinstance(x, dict) and x.get("id") == "R-BANK-GATE"), None)
        v = (r or {}).get("value") or {}
        return {k: int(v.get(k, GATE[k])) for k in GATE}
    except Exception:  # noqa: BLE001
        return dict(GATE)


def week_key(now) -> str:
    import creator_life as CL
    return CL.week_key(now)


def _ts(v) -> float | None:
    from datetime import datetime
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _iso(d) -> str:
    from datetime import timezone
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _weeks_back(now, n: int) -> list[str]:
    """The n complete ISO weeks (ICT) before the current one, oldest first."""
    from datetime import timedelta
    return [week_key(now - timedelta(days=7 * i)) for i in range(n, 0, -1)]


def _resolver(st: dict):
    merged = {str(k).upper(): str((v or {}).get("into") or "").upper() for k, v in (st.get("merged") or {}).items()}

    def res(c):
        c, seen = str(c or "").upper(), set()
        while c in merged and c not in seen:
            seen.add(c)
            c = merged[c]
        return c
    return res


def bank_of(st: dict, cid: str) -> dict:
    """The bank dict of a cluster (read): the discovered row's, else st["catalog_bank"][cid] (catalog clusters C2, C5)."""
    c = str(cid).upper()
    _V7V8_REV = {"V-7": "C2", "V-8": "C5"}
    row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == c), None)
    if row is None and c in _V7V8_REV:
        row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == _V7V8_REV[c]), None)
    _cat = st.get("catalog_bank") or {}
    b = (row or {}).get("bank") if row is not None else (_cat.get(c) or _cat.get(_V7V8_REV.get(c, "")))
    return b if isinstance(b, dict) else {}


def _bank_mut(st: dict, cid: str) -> dict:
    c = str(cid).upper()
    key = next((k for k in (st.get("discovered") or {}) if str(k).upper() == c), None)
    if key is not None:
        row = st["discovered"][key]
        if not isinstance(row.get("bank"), dict):
            row["bank"] = {}
        return row["bank"]
    cb = st.setdefault("catalog_bank", {})
    if not isinstance(cb.get(c), dict):
        cb[c] = {}
    return cb[c]


def label_verticals(inp: dict) -> dict | None:
    """vert-labels-1201 (Vincent Dec 1 2026, "ok fix that"; R-VERTICAL "the machine assigns Reels to one"): {code: the vertical the
    label reader puts the Reel in (core/verticals.assign: format + desire), "open:<format|desire>" or "unsorted"}, worked out once per
    inputs dict and kept in it as "label_vertical". None = verticals mode off: the Analyst's cluster fit decides, as before. In
    verticals mode labels that cannot be sorted = {} (no Reel counts by label this run, said on stderr), never the old fit."""
    if "label_vertical" in inp:
        return inp["label_vertical"]
    lv = None
    try:
        import verticals as _VT
        on = _VT.mode() == "verticals"
    except Exception:  # noqa: BLE001 - the mode unreadable = off (verticals.mode's own rule)
        on = False
    if on:
        try:
            vl = _VT.verticals()
            lv = {str(k): _VT.assign(v, str(k), vl) for k, v in (_VT.labels() or {}).items() if isinstance(v, dict)}
        except Exception as exc:  # noqa: BLE001
            lv = {}
            print(f"cluster_bank.label_verticals: labels not sorted ({type(exc).__name__}: {str(exc)[:120]}): no Reel counts by "
                  "label this run", file=sys.stderr)
    inp["label_vertical"] = lv
    return lv


def sources(cid: str, inp: dict) -> list[dict]:
    """A cluster's usable sources (R-SOURCE-US): in verticals mode (vert-labels-1201) the label reader put it in this vertical
    (label_verticals: the Analyst's old cluster fit no longer counts), otherwise fit 60+ to it (or to an id merged into it); English or
    no speech (source_us_ok), 30 s or shorter, not dead; plus its library sources (source_supply usable_ids, US-gated there); plus a
    person's picks (R-PERSON-PICK). bars = passed the bars itself (a pick that did not pass them counts toward stock only: audit 14)."""
    st = inp.get("st") or {}
    res = _resolver(st)
    c = res(cid)
    ids = {c} | {str(k).upper() for k in (st.get("merged") or {}) if res(k) == c}
    reels, dead = inp.get("reels") or {}, inp.get("dead") or frozenset()
    picks = {k: v for k, v in (inp.get("picks") or {}).items() if res((v or {}).get("cluster")) == c}
    lv = label_verticals(inp)
    out: dict = {}
    for code, r in (inp.get("recs") or {}).items():
        if not isinstance(r, dict) or r.get("status") != "judged" or code in dead:
            continue
        if lv is not None:   # vert-labels-1201: the labels' vertical (format + desire), never the old cluster fit
            if res(lv.get(code)) != c or not source_us_ok(r.get("us"), media=r.get("media")):
                continue
        else:
            fits = r.get("fits") or {}
            fit = max((int(v) for k, v in fits.items() if str(k).upper() in ids and isinstance(v, (int, float))), default=None)
            if fit is None or fit < FIT_MIN or not source_us_ok(r.get("us"), media=r.get("media")):   # lang-1201
                continue
        dur = (reels.get(code) or {}).get("duration") or ((r.get("media") or {}).get("duration_seconds"))
        try:
            if dur is not None and float(dur) > MAX_S:
                continue
        except (TypeError, ValueError):
            dur = None
        if dur is None and unknown_length_blocks():   # AUDIT_ENG fix 4: length not known = not usable until measured
            continue
        out[code] = True
    for i in ids:
        for code in ((inp.get("supply") or {}).get(i) or {}).get("usable_ids") or []:
            if code not in out and code not in dead:
                out[code] = code not in picks
    for code in picks:
        if code not in out and code not in dead:
            out[code] = False
    rows = []
    for code, bars in out.items():
        r = reels.get(code) or {}
        posted = _ts(r.get("posted_at")) or _ts(((inp.get("recs") or {}).get(code) or {}).get("judged_at"))
        rows.append({"code": code, "creator": str(r.get("creator") or "").lstrip("@").lower() or None, "posted": posted, "bars": bars})
    return rows


def week_row(cid: str, inp: dict, now) -> dict:
    """{"usable": stock, "new": usable posted this ISO week that passed the bars, "creators": creators of passed Reels, "week"}."""
    rows = sources(cid, inp)
    wk = week_key(now)
    from datetime import datetime, timezone
    new = sum(1 for r in rows if r["bars"] and r["posted"] and week_key(datetime.fromtimestamp(r["posted"], timezone.utc)) == wk)
    return {"usable": len(rows), "new": new, "creators": len({r["creator"] for r in rows if r["bars"] and r["creator"]}), "week": wk}


def flow(cid: str, inp: dict, now, weeks: int = 8) -> dict:
    """New usable sources per complete ISO week by their POST date (so the first run backfills the history at once: audit 5b)."""
    from datetime import datetime, timezone
    ws = _weeks_back(now, weeks)
    out = {w: 0 for w in ws}
    for r in sources(cid, inp):
        if r["bars"] and r["posted"]:
            w = week_key(datetime.fromtimestamp(r["posted"], timezone.utc))
            if w in out:
                out[w] += 1
    return out


def _first_week(cid: str, inp: dict) -> str | None:
    from datetime import datetime, timezone
    ts = [r["posted"] for r in sources(cid, inp) if r["bars"] and r["posted"]]
    return week_key(datetime.fromtimestamp(min(ts), timezone.utc)) if ts else None


def gate(row: dict, cfg: dict | None = None, now=None) -> dict:
    """R-BANK-GATE on a row's measured bank data: {"pass", "have": {usable, creators, weeks: [...]}, "miss": [plain words]}."""
    from datetime import datetime, timezone
    cfg = cfg or gate_cfg()
    now = now or datetime.now(timezone.utc)
    b = (row or {}).get("bank") if isinstance((row or {}).get("bank"), dict) else (row or {})
    have = b.get("have") or {}
    u, cr = int(have.get("usable") or 0), int(have.get("creators") or 0)
    ws = _weeks_back(now, cfg["weeks"])
    first = b.get("first_week")
    hist = sum(1 for w in ws if first and w >= first)
    vals = [int((b.get("weeks") or {}).get(w) or 0) for w in ws]
    miss = []
    if u < cfg["usable"]:
        k = cfg["usable"] - u
        miss.append(f"needs {k} more source{'s' if k > 1 else ''}")
    if cr < cfg["creators"]:
        k = cfg["creators"] - cr
        miss.append(f"needs {k} more creator{'s' if k > 1 else ''}")
    per_week = int(cfg.get("new_per_week") or 0)
    if per_week > 0:
        if hist < cfg["weeks"]:
            k = cfg["weeks"] - hist
            miss.append(f"needs {k} more week{'s' if k > 1 else ''} of history")
        low = [(w, v) for w, v in zip(ws, vals) if (not first or w >= first) and v < per_week]
        if low:
            w, v = low[0]
            miss.append(f"needs {per_week}+ new sources a week (had {v} in week {w.split('-W')[-1]})")
    return {"pass": not miss, "have": {"usable": u, "creators": cr, "weeks": vals}, "miss": miss}


def in_bank(cid: str, st: dict | None = None) -> bool:
    st = st if st is not None else load()
    return state_of(_resolver(st)(cid), st) == "bank"


def first_test_refusal(cid: str, st: dict | None = None, main: set | None = None) -> str | None:
    """With the bank gate on: a first test needs a bank cluster (a main-posting cluster needs no entry). None = allowed."""
    if not bank_on():
        return None
    st = st if st is not None else load()
    c = _resolver(st)(cid)
    main = main if main is not None else main_posting()
    if c in main or state_of(c, st) == "bank":
        return None
    g = gate({"bank": bank_of(st, c)})
    return "not in the bank yet: " + ("; ".join(g["miss"]) if g["miss"] else "the server has not measured it yet")


# ---- outcomes per model x position (retire rule; Phase 3 squares read the same)
def _cid(t: dict) -> str | None:
    sc = (t or {}).get("strategy_cluster")
    sc = sc.get("id") if isinstance(sc, dict) else sc
    return str(sc).upper() if sc else None


def position_of_test(t: dict) -> str | None:
    """The position version a test ran under, when the test records it."""
    for k in ("position", "position_id", "pos"):
        if t.get(k):
            return str(t[k])
    for k in ("design", "fit_for"):
        v = t.get(k) if isinstance(t.get(k), dict) else {}
        if v.get("position") or v.get("pos"):
            return str(v.get("position") or v.get("pos"))
    return None


def test_result(t: dict) -> str | None:
    """"main" (in Production / Stage B), "pass", "fail", "running" or None (not a cluster test)."""
    if not isinstance(t, dict) or t.get("archived") and not t.get("failed"):
        return None
    dec = str(((t.get("qualification_read") or {}).get("decision") or {}).get("value") or "").upper()
    if t.get("ofm_stage") in ("production", "stage_b") and not t.get("failed"):
        return "main"
    if t.get("failed") or t.get("parked") or t.get("next_test_status") == "parked" or dec in ("FAIL", "PARK"):
        return "fail"
    if dec == "PASS":
        return "pass"
    if t.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair", "c2", "qualified"):
        return "running"
    return None


def outcomes(cid: str, camps: list, accounts: list, st: dict | None = None) -> dict:
    """{"failed": {(model, position)}, "passed": {...}} for a cluster (ids merged into it count: audit 9)."""
    res = _resolver(st or {})
    c = res(cid)
    out = {"failed": set(), "passed": set()}
    for t in camps or []:
        if not isinstance(t, dict) or res(_cid(t)) != c:
            continue
        r = test_result(t)
        if r not in ("fail", "pass", "main"):
            continue
        key = (model_of_test(t, accounts) or "?", position_of_test(t) or "current")
        out["failed" if r == "fail" else "passed"].add(key)
    return out


# ---- the audit log (one writer)
class _ActLock:
    def __enter__(self):
        ACT_LOCK.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(ACT_LOCK, "w")
        import fcntl
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.fh.close()


def _dump(p: Path, d) -> None:
    import tempfile
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.stem}-", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _log() -> dict:
    d = _read(ACTIONS, {}) or {}
    d.setdefault("actions", [])
    return d


def actions(limit: int = 100, person: str | None = None) -> list:
    """Newest first. Every automatic move and every Vincent override, with Undo state."""
    return list(reversed(_log()["actions"]))[:limit]


def _log_write(entry: dict | None = None, update: dict | None = None) -> dict | None:
    with _ActLock():
        d = _log()
        got = None
        if entry is not None:
            got = next((a for a in d["actions"] if a.get("id") == entry["id"]), None)
            if got is None:
                d["actions"].append(entry)
                got = entry
        if update is not None:
            for a in d["actions"]:
                if a.get("id") == update["id"]:
                    a.update({k: v for k, v in update.items() if k != "id"})
                    got = a
        d["actions"] = d["actions"][-2000:]
        _dump(ACTIONS, d)
        return got


class _ClusterLock:
    def __enter__(self):
        import source_video_fit as SVF
        self.lk = SVF._StoreLock()
        self.lk.__enter__()
        return self

    def __exit__(self, *exc):
        self.lk.__exit__(*exc)


def _st_read() -> dict:
    import source_video_fit as SVF
    return SVF.cluster_state()


def _st_write(st: dict) -> None:
    import source_video_fit as SVF
    SVF._dump(SVF.CLUSTERS, st)


def _snapshot_of(st: dict, cid: str) -> dict:
    c = str(cid).upper()
    row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == c), None)
    return {"state": state_of(c, st), "live": (row or {}).get("live"), "archived": (st.get("archived") or {}).get(c)}


def _set_state(st: dict, cid: str, to: str, by: str, why: str, now, snap: dict | None = None) -> None:
    """Move one cluster to bank | watch | archived (or back to a saved snapshot). Merges live in cluster_merge."""
    c = str(cid).upper()
    b = _bank_mut(st, c)
    row = next((v for k, v in (st.get("discovered") or {}).items() if str(k).upper() == c), None)
    arch = st.setdefault("archived", {})
    if snap is not None:   # Undo: put back exactly what was there
        to = snap.get("state")
        if snap.get("archived"):
            arch[c] = snap["archived"]
        else:
            arch.pop(c, None)
        if row is not None and snap.get("live") is not None:
            row["live"] = snap["live"]
        if to in ("bank", "watch"):
            b["state"] = to
        else:
            b.pop("state", None)
        b["moved"] = {"to": to, "by": by, "at": _iso(now), "why": why}
        return
    if to == "archived":
        arch[c] = {"at": _iso(now), "by": by, "why": why}
        if row is not None:
            row["live"] = False
        b["state"] = "watch"
    else:
        arch.pop(c, None)
        b["state"] = to
        if to == "bank":
            b.update(entered_at=_iso(now), entered_by=by)
            if row is not None:
                row["live"] = True
    b["moved"] = {"to": to, "by": by, "at": _iso(now), "why": why}


def _held(b: dict, kind: str, now) -> bool:
    t = _ts(((b.get("hold") or {}).get(kind)))
    return bool(t and t > now.timestamp())


def _do(kind: str, cid: str, to: str, by: str, why: str, evidence: dict, now, words: str | None = None) -> dict | None:
    """One move + its audit line (once only: id kind-cluster-week). The line is written first (applied False), then the state, then the
    line is confirmed; an unconfirmed line is re-applied on the next run."""
    base = f"{kind}-{cid}-{week_key(now)}" + (f"-{_iso(now)}" if kind == "override" else "")
    same = [a for a in _log()["actions"] if a.get("id") == base or str(a.get("id") or "").startswith(base + "-r")]
    if any(a.get("applied") and not a.get("undone") for a in same):
        return None
    aid = base if not same else f"{base}-r{len(same) + 1}"
    with _ClusterLock():
        st = _st_read()
        before = _snapshot_of(st, cid)
        if before["state"] == to and kind != "override":
            return None
        entry = {"id": aid, "kind": kind, "cluster": str(cid).upper(), "before": before["state"], "after": to, "snap": before,
                 "at": _iso(now), "by": by, "why": why, "evidence": evidence, "applied": False, "undone": None,
                 **({"words": words} if words else {})}
        _log_write(entry=entry)
        _set_state(st, cid, to, by, why, now)
        if kind == "override":
            _bank_mut(st, cid)["pinned"] = {"state": to, "by": by, "at": _iso(now), "words": words}
        _st_write(st)
    return _log_write(update={"id": aid, "applied": True})


def enter(cid: str, person: str, now=None, why: str = "", evidence: dict | None = None) -> dict:
    """Into the bank: the server when R-BANK-GATE passes (AUTO), or Vincent. Elle and bots: PermissionError. Twice = no-op."""
    from datetime import datetime, timezone
    if person not in ("Vincent", AUTO):
        raise PermissionError("The bank fills itself when a cluster passes the gate; only Vincent moves one by hand.")
    now = now or datetime.now(timezone.utc)
    a = _do("enter", str(cid).upper(), "bank", person, why or "passed the bank gate", evidence or {}, now)
    return {"changed": bool(a), "action": a}


def undo(action_id: str, person: str, now=None) -> dict:
    """Vincent only. Restores the state before the move (nothing is deleted) and holds that move for 4 weeks."""
    from datetime import datetime, timedelta, timezone
    if person != "Vincent":
        raise PermissionError("Only Vincent can undo a bank move.")
    now = now or datetime.now(timezone.utc)
    a = next((x for x in _log()["actions"] if x.get("id") == action_id), None)
    if not a:
        raise ValueError("No such bank move.")
    if a.get("undone"):
        return {"changed": False, "action": a}
    if a["kind"] == "proposal":   # BIRTHGATE PN: Undo = the proposal is withdrawn (kept on record)
        import verticals as _VT
        _VT.withdraw_proposal(a.get("cluster"), "Vincent", now)
        return {"changed": True, "action": _log_write(update={"id": action_id, "undone": {"at": _iso(now), "by": person}})}
    if a["kind"] == "vertical_added":   # launch1202: Undo of a vertical that approved itself = archived with his name (reversible)
        import verticals as _VT
        _VT.undo_vertical(a.get("cluster"), person, now)
        _do("retire", str(a.get("cluster")).upper(), "archived", person, f"undo of {action_id}: the vertical was undone", {}, now)
        return {"changed": True, "action": _log_write(update={"id": action_id, "undone": {"at": _iso(now), "by": person}})}
    if a["kind"] == "merge":
        import cluster_merge as CM
        CM.unmerge(a["cluster"], "Vincent", now=now, from_action=True)
    else:
        with _ClusterLock():
            st = _st_read()
            _set_state(st, a["cluster"], a.get("before"), "Vincent", f"undo of {action_id}", now, snap=a.get("snap") or {"state": a.get("before")})
            b = _bank_mut(st, a["cluster"])
            b.setdefault("hold", {})[a["kind"]] = _iso(now + timedelta(days=HOLD_DAYS))
            if a["kind"] == "override":
                b.pop("pinned", None)
            _st_write(st)
    return {"changed": True, "action": _log_write(update={"id": action_id, "undone": {"at": _iso(now), "by": person}})}


def override(cid: str, to_state: str, person: str, words: str, now=None) -> dict:
    """Vincent sets a cluster's bank state himself (bank | watch | archived); the automatic run then leaves it alone (pinned) until he
    releases it."""
    from datetime import datetime, timezone
    if person != "Vincent":
        raise PermissionError("Only Vincent can override the bank.")
    if to_state not in ("bank", "watch", "archived"):
        raise ValueError("Pick bank, watch or archived.")
    if len(str(words or "").strip()) < 3:
        raise ValueError("Say in a few words why (it is kept on the record).")
    now = now or datetime.now(timezone.utc)
    return {"changed": True, "action": _do("override", str(cid).upper(), to_state, person, str(words)[:300], {}, now, words=str(words)[:300])}


def release(cid: str, person: str) -> dict:
    if person != "Vincent":
        raise PermissionError("Only Vincent can release an override.")
    with _ClusterLock():
        st = _st_read()
        b = _bank_mut(st, cid)
        had = b.pop("pinned", None)
        _st_write(st)
    return {"changed": bool(had)}


def _live_inputs() -> dict:
    import source_supply as SS
    import source_video_fit as SVF
    camps = (_read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
    try:
        import models as M
        accs = M.accounts(M.load())
    except Exception:  # noqa: BLE001
        accs = []
    try:
        dead = SS.dead_codes()
    except Exception:  # noqa: BLE001
        dead = frozenset()
    try:
        picks = SS.person_picks()
    except Exception:  # noqa: BLE001
        picks = {}
    return {"recs": SVF.load()["records"], "reels": (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {},
            "supply": (_read(ROOT / "state" / "source_supply.json", {}) or {}).get("clusters") or {}, "picks": picks, "st": load(),
            "camps": list(camps.values()) if isinstance(camps, dict) else camps, "accounts": accs, "dead": dead, "models": _models_or_none(),
            "hold": _read(ROOT / "state" / "stage_a_hold.json", {}) or {}}


def _models_or_none():
    try:
        import models as M
        return M.load()
    except Exception:  # noqa: BLE001
        return None


def tracked(st: dict, main: set) -> list[str]:
    """Clusters the weekly snapshot measures: watch + bank rows, live legacy rows, archived rows with a structure, main posting."""
    out = set(main) | {str(k).upper() for k in (st.get("catalog_bank") or {})}
    merged = {str(k).upper() for k in (st.get("merged") or {})}
    for k, v in (st.get("discovered") or {}).items():
        if not isinstance(v, dict):
            continue
        s = state_of(k, st)
        if s in ("watch", "bank", "archived") or (s == "live_legacy" and v.get("live")):
            out.add(str(k).upper())
    out |= {str(k).upper() for k in (st.get("archived") or {})}   # Task 3.2: every archived cluster is measured (it may come back)
    try:   # launch1202 (H01): an approved vertical (V-1 and up) has no cluster row: measured here so it can enter the bank and rank
        import verticals as _VT
        if _VT.mode() == "verticals":
            out |= {str(k).upper() for k in _VT.verticals()}
    except Exception:  # noqa: BLE001 - unreadable list = as before
        pass
    return sorted(out - merged, key=lambda c: (len(c), c))


def measure(st: dict, inp: dict, now, main: set) -> dict:
    """In memory: each tracked cluster's measured bank data (weeks merged into what is stored, 26 kept) + its gate."""
    out = {}
    for c in tracked(st, main):
        b = dict(bank_of(st, c))
        ws = dict(b.get("weeks") or {})
        ws.update(flow(c, inp, now))
        ws = dict(sorted(ws.items())[-KEEP_WEEKS:])
        fws = [x for x in (_first_week(c, inp), b.get("first_week")) if x]
        fw = min(fws) if fws else None
        wr = week_row(c, inp, now)
        b.update(weeks=ws, first_week=fw, have={"usable": wr["usable"], "creators": wr["creators"]}, snap_at=_iso(now))
        out[c] = {"bank": b, "gate": gate({"bank": b}, now=now), "state": state_of(c, st)}
    return out


def plan_moves(st: dict, inp: dict, now) -> tuple[dict, list]:
    """The moves the rules call for this week (pure): founding entries, gate entries, retire, drying. Comebacks (Task 3.2) too."""
    main = main_posting(inp.get("hold"), inp.get("camps"))
    m = measure(st, inp, now, main)
    cfg = gate_cfg()
    moves = []
    for c, v in m.items():
        b, g, s = v["bank"], v["gate"], v["state"]
        if b.get("pinned"):
            continue
        ev = {"gate": g, "have": b.get("have"), "weeks": {w: b["weeks"][w] for w in list(b["weeks"])[-cfg["weeks"]:]}}
        if s != "bank" and s != "archived" and c in main and int((b.get("have") or {}).get("usable") or 0) >= cfg["usable"]:
            if not _held(b, "enter", now):
                moves.append({"kind": "enter", "cluster": c, "to": "bank", "why": "founding member: main posting with "
                              f"{b['have']['usable']} usable sources", "evidence": {**ev, "words": FOUNDING_WORDS}})
            continue
        if s in ("watch", "live_legacy") and g["pass"] and not _held(b, "enter", now):
            moves.append({"kind": "enter", "cluster": c, "to": "bank", "why": "passed the bank gate", "evidence": ev})
        elif s == "bank" and c not in main:
            o = outcomes(c, inp.get("camps") or [], inp.get("accounts") or [], st)
            hist = _weeks_back(now, DRY_WEEKS)
            fw = b.get("first_week")
            if len(o["failed"]) >= RETIRE_FAILS and not o["passed"] and not _held(b, "retire", now):
                moves.append({"kind": "retire", "cluster": c, "to": "archived", "evidence": {**ev, "failed": sorted("|".join(x) for x in o["failed"])},
                              "why": f"failed with {len(o['failed'])} model-positions and passed with none"})
            elif (fw and all(w >= fw for w in hist) and all(int(b["weeks"].get(w) or 0) < DRY_NEW for w in hist)
                  and not _held(b, "drying", now)):
                moves.append({"kind": "drying", "cluster": c, "to": "watch", "evidence": ev,
                              "why": f"under {DRY_NEW} new usable sources a week for {DRY_WEEKS} weeks"})
    try:
        moves += comeback_moves(st, inp, now, m, main)
    except NameError:
        pass
    try:   # vert_finish setting vert_bank_entry (R-BANK-GATE "A vertical enters the bank", R-VERTICAL closed list); off = as before
        import verticals as _VT
        if _VT.finish_on("vert_bank_entry"):
            moves = [x for x in moves if x.get("to") != "bank" or x.get("cluster") in main or _VT.is_vertical(x.get("cluster"), st)]
    except Exception:  # noqa: BLE001 - unreadable = as before
        pass
    return m, moves


def auto_run(now=None, dry: bool = False, inputs: dict | None = None) -> dict:
    """The weekly bank run (pattern_batch.run calls it; CLI `python -m core.cluster_bank week [--dry]`). Switch off (R-BANK-GATE not live)
    or dry: nothing is written, the moves are listed under "would". On: the measured weeks are stored on the rows, then each move is
    applied with its audit line. Unconfirmed lines from a crash are re-applied first."""
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    inp = inputs or _live_inputs()
    st = inp.get("st") if inp.get("st") is not None else load()
    m, moves = plan_moves(st, inp, now)
    if dry or not bank_on():
        return {"on": bank_on(), "would": moves, "measured": {c: {"have": v["bank"].get("have"), "gate": v["gate"]["miss"] or "passes",
                                                                    "state": v["state"]} for c, v in m.items()}}
    for a in [x for x in _log()["actions"] if not x.get("applied") and not x.get("undone")]:
        with _ClusterLock():
            s2 = _st_read()
            _set_state(s2, a["cluster"], a["after"], a["by"], a["why"], now)
            _st_write(s2)
        _log_write(update={"id": a["id"], "applied": True})
    with _ClusterLock():   # store the measured weeks (data only)
        s2 = _st_read()
        for c, v in m.items():
            b = _bank_mut(s2, c)
            for k in ("weeks", "first_week", "have", "snap_at"):
                b[k] = v["bank"].get(k)
        _st_write(s2)
    done = []
    for mv in moves:
        a = _do(mv["kind"], mv["cluster"], mv["to"], AUTO, mv["why"], mv["evidence"], now)
        if a:
            done.append(a)
    return {"on": True, "done": done, "would": []}


# ------------------------------------------------------------------ Phase 3 Task 3.1: squares (cluster x model x position), derived, never stored
CELL_ORDER = ("main posting", "first test running", "passed here", "next first test", "failed here", "held here",
              "failed with her earlier position", "not tried")
OPEN = {"next first test", "failed with her earlier position", "not tried"}   # a first test may still be planned for this model here


def _pos_words(p: str | None) -> str:
    """No codes on screens: POS-02 -> "position version 2"."""
    import re as _re
    m = _re.match(r"^POS-0*(\d+)$", str(p or ""))
    return f"position version {m.group(1)}" if m else ("no position set" if not p else "her position")


def _persona_at(models: dict, mid: str, t: dict) -> dict:
    """upbank-1125 Task 5.2 Q5: the persona version (number + half) the test's account carried on its start day; {} if none."""
    try:
        import persona_reads as PRD
        m = ((models or {}).get("models") or {}).get(mid) or {}
        return PRD.version_at(m, str(t.get("profile_id") or ""), str(t.get("created_at") or t.get("started_at") or ""))
    except Exception:  # noqa: BLE001
        return {}


def squares(campaigns: list, models: dict, st: dict, picks: dict, hold: dict, positions: dict, accounts: list | None = None,
            names: dict | None = None, supply: dict | None = None) -> dict:
    """Pure. {"models": [{id, name, position}], "rows": [{cluster, name, state, have, flow, cells: {model: {state, since, tests, why,
    open}}}]}. One cell per cluster x live model; a result belongs to its square only (R-CLUSTER-PER-MODEL). Merged ids fold into the
    survivor (both tests listed). A fail made under an earlier position version of the same model leaves the square open. Draft models
    have no column. Account warm-up (qualification) tests are account checks, not cluster results."""
    res = _resolver(st or {})
    names = names or {}
    live = live_models(models)
    accs = accounts or []
    cols = [{"id": m, "name": model_name(m, models), "position": _pos_words((positions.get(m) or {}).get("current"))} for m in live]
    by_cluster: dict = {}
    for t in campaigns or []:
        if not isinstance(t, dict) or t.get("ofm_stage") in (None, "account_qualification"):
            continue
        if str(_cid(t) or "").startswith("CC") or "carousel" in str(t.get("name") or "").lower():
            continue   # the carousel lane keeps its own tests (tests_board._is_reel_test)
        c = res(_cid(t))
        r = test_result(t)
        if not c or not r:
            continue
        by_cluster.setdefault(c, []).append(t)
    ids = set(by_cluster) | set(tracked(st or {}, set()))
    ids |= {str(k).upper() for k in (st.get("catalog_bank") or {})}
    ids = {res(c) for c in ids} - {str(k).upper() for k in (st.get("merged") or {})}
    acc_model = {str(a.get("profile_id")): a.get("model") for a in accs}
    rows = []
    for c in sorted(ids, key=lambda x: (len(x), x)):
        b = bank_of(st, c)
        s = state_of(c, st)
        cells = {}
        for m in live:
            cur = (positions.get(m) or {}).get("current")
            tests = []
            states = []
            for t in by_cluster.get(c, []):
                if model_of_test(t, accs) != m:
                    continue
                r = test_result(t)
                p = position_of_test(t)
                earlier = bool(cur and p and p != cur)
                tests.append({"test": t.get("id"), "result": r, "position": _pos_words(p) if p else None, "earlier_position": earlier,
                              "at": t.get("created_at") or t.get("started_at"), "account": t.get("profile_id"),
                              **({"merged_from": _cid(t)} if _cid(t) != c else {}), **_persona_at(models, m, t)})
                states.append(({"main": "main posting", "running": "first test running", "pass": "passed here",
                                "fail": "failed with her earlier position" if earlier else "failed here"}[r], tests[-1]["at"]))
            for k, pk in (picks or {}).items():
                if (str(k).startswith("pick:") and acc_model.get(str(k)[5:]) == m and not (pk or {}).get("used_at")
                        and res((pk or {}).get("cluster_id")) == c):
                    states.append(("next first test", (pk or {}).get("at")))
            if c in held(m, hold):
                states.append(("held here", None))
            if not states:
                states = [("not tried", None)]
            best = min(states, key=lambda x: CELL_ORDER.index(x[0]))
            why = {"failed with her earlier position": "failed with her earlier position: open again for her new one",
                   "held here": "held for her (the Nov 13 hold)"}.get(best[0])
            cells[m] = {"state": best[0], "since": best[1], "open": best[0] in OPEN, "tests": sorted(tests, key=lambda x: str(x.get("at") or "")),
                        **({"why": why} if why else {})}
        rows.append({"cluster": c, "name": names.get(c) or _plain_name((st.get("discovered") or {}).get(c, {}).get("name")) or c,
                     "state": {"live_legacy": "watch"}.get(s, s),
                     "have": int((b.get("have") or {}).get("usable") if (b.get("have") or {}).get("usable") is not None
                                 else ((supply or {}).get(c) or {}).get("usable") or 0),
                     "flow": [int((b.get("weeks") or {}).get(w) or 0) for w in sorted(b.get("weeks") or {})[-4:]], "cells": cells})
    order = {"bank": 0, "watch": 1, "archived": 2}
    rows.sort(key=lambda r: (order.get(r["state"], 3), -r["have"], r["cluster"]))
    return {"models": cols, "rows": rows}


def _plain_name(slug) -> str:
    import re as _re
    s = _re.sub(r"[_\-]+", " ", str(slug or "")).strip()
    return s[:1].upper() + s[1:] if s else ""


def squares_for(sq: dict, person: str | None) -> dict:
    """Vincent sees everything; anyone else (Elle) gets names, states and source counts only: no position text, no test details."""
    if person == "Vincent":
        return sq
    return {"models": [{"id": m["id"], "name": m["name"]} for m in sq.get("models") or []],
            "rows": [{"cluster": r["cluster"], "name": r["name"], "state": r["state"], "have": r["have"],
                      "cells": {m: {"state": "failed here" if c["state"] == "failed with her earlier position" else c["state"], "open": c["open"]}
                                for m, c in r["cells"].items()}} for r in sq.get("rows") or []]}


def _positions_live(models: dict) -> dict:
    out = {}
    for m, v in (models.get("models") or {}).items():
        cur = None
        if (v or {}).get("offer_source") == "business_state":
            try:
                import source_supply as SS
                cur = SS.active_fit().get("pos")
            except Exception:  # noqa: BLE001
                cur = None
        else:
            cur = ((v or {}).get("workshop") or {}).get("position") or (v or {}).get("position")
            cur = cur.get("id") if isinstance(cur, dict) else cur
        out[m] = {"current": cur}
    return out


def battlefield(person: str | None) -> dict:
    """Live inputs (read only). Cards on the Board read this (Phase 6)."""
    import models as M
    md = M.load()
    camps = (_read(ROOT / "state" / "campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    picks = _read(ROOT / "state" / "cluster_choices.json", {}) or {}
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        nm = {}
    sup = (_read(ROOT / "state" / "source_supply.json", {}) or {}).get("clusters") or {}
    sq = squares(camps, md, load(), picks, _hold(None), _positions_live(md), accounts=M.accounts(md), names=nm, supply=sup)
    return squares_for(sq, person)


# ------------------------------------------------------------------ Phase 3 Task 3.2: archived clusters come back, per model, by themselves
def _open_for(c: str, inp: dict, st: dict, live: list) -> tuple[list, list]:
    o = outcomes(c, inp.get("camps") or [], inp.get("accounts") or [], st)
    failed = sorted({m for m, _ in o["failed"]})
    return [m for m in live if m not in failed], failed


def comeback_moves(st: dict, inp: dict, now, m: dict, main: set) -> list:
    """An archived cluster that passes the bank gate again comes back into the bank when at least one live model has an open square on
    it (a model that failed it keeps its fail on record: the comeback is for the others)."""
    md = inp.get("models")
    live = live_models(md) if md is not None else live_models()
    merged = {str(k).upper() for k in (st.get("merged") or {})}
    out = []
    for c, v in m.items():
        b = v["bank"]
        if v["state"] != "archived" or c in merged or b.get("pinned") or _held(b, "revive", now) or not v["gate"]["pass"]:
            continue
        open_for, failed = _open_for(c, inp, st, live)
        if not open_for:
            continue
        names = ", ".join(model_name(x, md) for x in open_for)
        out.append({"kind": "revive", "cluster": c, "to": "bank", "why": f"passed the bank gate again; open for {names}"
                    + (f" ({', '.join(model_name(x, md) for x in failed)} keeps her old fail)" if failed else ""),
                    "evidence": {"gate": v["gate"], "have": b.get("have"), "open_for": open_for, "failed_for": failed}})
    return out


def revive_candidates(st: dict | None = None, now=None, inp: dict | None = None) -> list:
    """Every archived (not merged) cluster with its gate result and the models it would be open for: Vincent's review list."""
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    inp = inp or _live_inputs()
    st = st if st is not None else inp.get("st") or load()
    main = main_posting(inp.get("hold"), inp.get("camps"))
    md = inp.get("models")
    live = live_models(md) if md is not None else live_models()
    merged = {str(k).upper() for k in (st.get("merged") or {})}
    out = []
    for c, v in measure(st, inp, now, main).items():
        if v["state"] != "archived" or c in merged:
            continue
        open_for, failed = _open_for(c, inp, st, live)
        out.append({"cluster": c, "name": _plain_name(((st.get("discovered") or {}).get(c) or {}).get("name")) or c,
                    "have": v["bank"].get("have"), "gate": v["gate"], "open_for": open_for, "failed_for": failed,
                    "comes_back": bool(v["gate"]["pass"] and open_for)})
    return sorted(out, key=lambda r: (not r["comes_back"], -int((r["have"] or {}).get("usable") or 0), r["cluster"]))


def revive(cid: str, person: str, words: str = "", now=None) -> dict:
    """Vincent brings an archived cluster back himself: into the bank when its gate passes, else onto the watch list."""
    from datetime import datetime, timezone
    if person != "Vincent":
        raise PermissionError("Archived clusters come back by themselves when they pass the gate; only Vincent brings one back by hand.")
    now = now or datetime.now(timezone.utc)
    st = load()
    c = _resolver(st)(cid)
    if c in {str(k).upper() for k in (st.get("merged") or {})} or state_of(c, st) != "archived":
        raise ValueError(f"{c} is not an archived cluster.")
    g = gate({"bank": bank_of(st, c)}, now=now)
    to = "bank" if g["pass"] else "watch"
    a = _do("revive", c, to, person, (str(words).strip() or "brought back by Vincent")[:300], {"gate": g}, now, words=str(words)[:300] or None)
    return {"changed": bool(a), "to": to, "action": a}


# ------------------------------------------------------------------ Phase 3 Task 3.3: the upstream numbers (feedback-loop table) + faults
SCRAPE_H = 72          # R-HANDLE-HEALTH / chain row 2: watched creators scraped in 72 h
SCRAPE_RED_PCT = 70    # GUESS: under this share scraped in 72 h is red (target 100%)
LABEL_WAIT_RED = 200   # plan U3: more than 200 Reels of the last 7 days waiting for labels is red
BLIND_DAYS = 7         # plan U6 / audit 2


def _ict_weekday(now) -> int:
    from datetime import timedelta, timezone
    return now.astimezone(timezone(timedelta(hours=7))).weekday()


def _row(key, name, state, value, why) -> dict:
    return {"key": key, "name": name, "state": state, "value": value, "why": why}


def health(now, inp: dict) -> dict:
    """Pure. {"rows": [{key, name, state green|yellow|red|grey, value, why}], "faults": [plain sentences], "polaris": n}.
    Upstream first (intake -> scrape -> labels -> reader -> bank), as the doctor reads it."""
    from datetime import datetime, timedelta, timezone
    import creator_life as CL
    rows = []
    # 1 intake: creators added this ICT week / 20, by niche
    wi = CL.week_intake(inp.get("handles") or {}, week_key(now))
    n, tgt = int(wi.get("added") or 0), int(wi.get("target") or 20)
    late = _ict_weekday(now) >= 4   # Friday
    rows.append(_row("intake", "Creators added this week", "green" if n >= tgt else "yellow" if late else "grey", n,
                     f"{n} of {tgt} creators added this week" + (" (Friday: the week's 20 are short)" if late and n < tgt else "")))
    # 2 scrape: share of watched creators scraped in 72 h
    hs = [h for h in (inp.get("handles") or {}).values() if isinstance(h, dict) and not h.get("removed_at")
          and (h.get("life") or {}).get("state") != "dropped" and h.get("status") != "suggested"]
    fresh = sum(1 for h in hs if (_ts(h.get("last_scrape")) or 0) >= now.timestamp() - SCRAPE_H * 3600)
    pct = round(100 * fresh / len(hs)) if hs else None
    rows.append(_row("scrape", "Creators scraped in 72 h", "grey" if pct is None else "green" if pct >= 100 else "yellow" if pct >= SCRAPE_RED_PCT else "red",
                     pct, "no creators watched" if pct is None else f"{fresh} of {len(hs)} watched creators scraped in 72 h"))
    # 3 labels: Reels of the last 7 days waiting for facts; failures by cause
    import reel_labels as RL
    labels = inp.get("labels") or {}
    week_codes = [c for c, r in (inp.get("reels") or {}).items() if (_ts((r or {}).get("posted_at")) or 0) >= now.timestamp() - 7 * 86400]
    wait = [c for c in week_codes if not (isinstance(labels.get(c), dict) and labels[c].get("v") == RL.LABEL_V and labels[c].get("facts"))]
    causes: dict = {}
    for c in wait:
        e = str((labels.get(c) or {}).get("error") or "")
        if e:
            k = cause_words(e, RL.outage(e))
            causes[k] = causes.get(k, 0) + 1
    top = ", ".join(f"{k} {v}" for k, v in sorted(causes.items(), key=lambda x: -x[1])[:2])
    rows.append(_row("labels", "Reels waiting for labels (7 days)", "red" if len(wait) > LABEL_WAIT_RED else "yellow" if wait and causes else "green",
                     len(wait), f"{len(wait)} Reels of the last 7 days wait for labels" + (f"; failing: {top}" if top else "")))
    # 4 reader A: the newest built week's batch saved by Tuesday
    weeks = (inp.get("index") or {}).get("weeks") or {}
    built = sorted(w for w, v in weeks.items() if (v or {}).get("parts"))
    if not built:
        rows.append(_row("reader_a", "Weekly pattern batch", "grey", None, "no weekly batch built yet (the first build is Sunday 22:00 ICT)"))
    else:
        w = built[-1]
        parts = weeks[w]["parts"]
        saved = sum(1 for p in parts if p.get("saved"))
        y, k = w.split("-W")
        tue = datetime.fromisocalendar(int(y), int(k), 1).replace(tzinfo=timezone(timedelta(hours=7))) + timedelta(days=8)
        if saved == len(parts):
            rows.append(_row("reader_a", "Weekly pattern batch", "green", saved, f"week {k}: all {len(parts)} part(s) read and saved"))
        else:
            red = now >= tue
            rows.append(_row("reader_a", "Weekly pattern batch", "red" if red else "yellow", saved,
                             ("weekly batch not read: " if red else "weekly batch waiting for the Analyst: ")
                             + f"week {k}, {saved} of {len(parts)} part(s) saved"))
    # 5 bank: Polaris = bank clusters with an open square, per live model (the smallest)
    sq = squares(inp.get("camps") or [], inp.get("models") or {"models": {}}, inp.get("st") or {}, inp.get("picks") or {}, inp.get("hold") or {},
                 inp.get("positions") or {}, accounts=inp.get("accounts") or [])
    per = {m["id"]: sum(1 for r in sq["rows"] if r["state"] == "bank" and (r["cells"].get(m["id"]) or {}).get("open")) for m in sq["models"]}
    pol = min(per.values()) if per else 0
    names = {m["id"]: m["name"] for m in sq["models"]}
    rows.append(_row("bank", "Bank clusters open for a first test", "red" if pol == 0 else "green", pol,
                     "; ".join(f"{names[m]}: {v}" for m, v in per.items()) or "no live model"))
    if pol == 0 and per:
        rows[-1]["why"] = "no bank vertical is open for " + ", ".join(names[m] for m, v in per.items() if not v) + " (upstream first: intake, scrape, labels, reader, gate)"
    if not inp.get("bank_on", True):   # before R-BANK-GATE is live the bank is empty by design: say so, do not alarm
        rows[-1].update(state="grey", why="the bank fills itself once the bank rule is live (Mon Nov 30 06:00 ICT); " + rows[-1]["why"])
    # 6 persona reads blind (audit 2): an open persona version with no profile-visits read for 7 days
    blind = [p for p in inp.get("persona") or [] if p.get("open") and (_ts(p.get("last_read")) or 0) < now.timestamp() - BLIND_DAYS * 86400]
    if blind:
        since = min(str(p.get("last_read") or "never")[:10] for p in blind)
        rows.append(_row("persona_reads", "Persona reads", "red", len(blind), f"persona reads blind since {since} ({len(blind)} account(s) on an open version)"))
    else:
        rows.append(_row("persona_reads", "Persona reads", "grey" if not inp.get("persona") else "green", 0,
                         "no open persona version" if not inp.get("persona") else "every open version has a fresh read"))
    # 7 passed Reels waiting for Elle's Add all passed (Owner answer 10)
    import source_supply as SS
    pw = SS.passed_waiting(inp.get("queue") or [], inp.get("st") or {}, set(inp.get("main") or ()), now, lib=inp.get("lib") or [])
    rows.append(_row("passed_waiting", "Passed Reels waiting to be added", "yellow" if pw else "green", None, pw or "none waiting 24 h+"))
    faults = [r["why"] for r in rows if r["state"] in ("red", "yellow")]
    return {"at": _iso(now), "rows": rows, "faults": faults, "polaris": pol, "polaris_by_model": per}


def upstream_lines(h: dict) -> list[str]:
    """Stuck-check lines: every red row + the passed-Reels line, in plain words."""
    try:
        import plain_names as PN
        pl = PN.plain
    except Exception:  # noqa: BLE001
        pl = lambda t, nm=None: t   # noqa: E731
    return [pl("Upstream: " + r["why"]) for r in h.get("rows") or [] if r["state"] == "red" or (r["key"] == "passed_waiting" and r["state"] == "yellow")]


def health_live(now=None) -> dict:
    from datetime import datetime, timezone
    import reel_labels as RL
    import pattern_batch as PB
    now = now or datetime.now(timezone.utc)
    inp = _live_inputs()
    src = _read(ROOT / "state" / "sourcing.json", {}) or {}
    md = inp.get("models") or {"models": {}}
    try:
        import cluster_intelligence as CI
        lib = [r for c in (CI.dataset().get("clusters") or []) for r in (c.get("source_reels") or []) if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        lib = []
    main = main_posting(inp.get("hold"), inp.get("camps"))
    h = health(now, {"handles": src.get("handles") or {}, "reels": src.get("reels") or {}, "labels": RL.load().get("labels") or {},
                        "index": PB.index(), "st": inp["st"], "camps": inp["camps"], "accounts": inp["accounts"], "models": md,
                        "picks": _read(ROOT / "state" / "cluster_choices.json", {}) or {}, "hold": _hold(None), "positions": _positions_live(md),
                        "queue": (_read(ROOT / "state" / "source_filter_queue.json", {}) or {}).get("items") or [], "lib": lib,
                        "persona": [], "main": main, "bank_on": bank_on()})
    try:   # the measured gate per cluster (data only; with the rule off nothing is stored on the rows): the API shows these numbers
        h["measured"] = {c: {"have": v["bank"].get("have"), "weeks": v["gate"]["have"]["weeks"], "miss": v["gate"]["miss"], "state": v["state"]}
                         for c, v in measure(inp["st"], inp, now, main).items()}
    except Exception:  # noqa: BLE001
        h["measured"] = {}
    return h


HEALTH = STATE / "upstream_health.json"   # written hourly by pattern_batch.run (one producer); stuck_watch + the tracker read it
HEALTH_STALE_H = 3


def write_health(now=None) -> dict:
    h = health_live(now)
    _dump(HEALTH, h)
    return h


def health_lines(d: dict | None, now) -> list[str]:
    """Stuck-check lines from the stored snapshot; a snapshot older than HEALTH_STALE_H is itself a line (the hourly run stopped)."""
    if not d or not d.get("at"):
        return ["Upstream: the upstream numbers were never measured (core/pattern_batch.py run, hourly)."]
    age = (now.timestamp() - (_ts(d["at"]) or 0)) / 3600
    if age > HEALTH_STALE_H:
        return [f"Upstream: the upstream numbers are {age:.0f} h old (the hourly pattern batch run stopped)."]
    return upstream_lines(d)


# ------------------------------------------------------------------ Phase 6: the "Creators this week" card (Board, Vincent)
def creators_card(handles: dict, life_of, now, book: dict) -> dict:
    """Pure. This week's adds of the 20 (creator_life.week_intake: Vincent + Elle adds count), the niche spread of the creators
    still watched (codebook persona names; untagged = "not sure yet") and their life counts. Removed creators never count;
    dropped ones count only under "dropped". life_of(handle, row) -> new | active | quiet | dropped."""
    import creator_life as CL
    wk = CL.week_intake(handles or {}, CL.week_key(now))
    life = {"new": 0, "active": 0, "quiet": 0, "dropped": 0}
    spread: dict = {}
    for h, row in sorted((handles or {}).items()):
        if not isinstance(row, dict) or row.get("removed_at") or row.get("status") == "suggested":
            continue
        st = (row.get("life") or {}).get("state") if isinstance(row.get("life"), dict) else None
        st = st or life_of(h, row)
        life[st if st in life else "active"] += 1
        if st == "dropped":
            continue
        n = str(row.get("niche") or "not_sure")
        name = "not sure yet" if n == "not_sure" else (book or {}).get(n) or n.replace("_", " ")
        spread[name] = spread.get(name, 0) + 1
    order = sorted(spread.items(), key=lambda kv: (kv[0] == "not sure yet", -kv[1], kv[0]))
    return {"niches": [{"key": k, "name": v} for k, v in sorted((book or {}).items(), key=lambda kv: str(kv[1]))],   # the + Add box's pick
            "week": wk.get("week"), "added": wk.get("added", 0), "target": wk.get("target", 20),
            "spread": [{"name": k, "n": v} for k, v in order], "life": life, "watched": sum(v for _k, v in order)}


def passed_card(rows: list, src: dict, nm: dict, now_ts: float, n_pics: int = 6) -> dict:
    """Pure. Passed source Reels of bank / main-posting clusters waiting for Add all passed (Owner answer 10): the count and up to
    n_pics items {code, cluster, name, img}; a picture only while its Instagram link is still valid (never a dead image)."""
    items = []
    for code, cid, _r in rows or []:
        m = ((src or {}).get(code) or {}).get("media") or {}
        ok = m.get("thumb") and float(m.get("expires_ts") or 0) > now_ts
        items.append({"code": code, "cluster": cid, "name": (nm or {}).get(cid) or "a cluster", "img": m.get("thumb") if ok else None})
    return {"n": len(items), "items": items[:n_pics]}


def _passed_live() -> dict:
    import time
    import source_supply as SS
    import sourcing as SO
    import cluster_intelligence as ci   # pinned: call only (read)
    q = (json.loads(SS.QUEUE.read_text(encoding="utf-8")) or {}).get("items") or []
    lib = [r for c in (ci.dataset().get("clusters") or []) for r in (c.get("source_reels") or []) if isinstance(r, dict)]
    rows = SS._passed_rows(q, load(), main_posting(), lib)
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        nm = {}
    return passed_card(rows, (SO.load() or {}).get("reels") or {}, nm, time.time())


def _creators_feed_on() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("creator_feed"))
    except Exception:  # noqa: BLE001
        return False


def with_feed(card: dict) -> dict:
    """ap1129 DAILY: the Creators card says the feed adds them once the creator feed is on (an unread card stays unread)."""
    if not isinstance(card, dict) or card.get("error"):
        return card
    return dict(card, feed=_creators_feed_on())


def _suggest_on() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("elle_suggests"))
    except Exception:  # noqa: BLE001
        return False


def _creators_live() -> dict:
    """Live inputs for creators_card: state/sourcing.json handles, their life (stored, else computed the Sourcing way), codebook names."""
    from datetime import datetime, timezone
    import sourcing as SO
    now = datetime.now(timezone.utc)
    d = SO.load()
    newest = SO._newest(d)
    try:
        import positioning_codebook as PC
        vals = ((PC.load().get("dims") or {}).get("persona") or {}).get("values") or {}
        book = {k: (v or {}).get("label") or k for k, v in vals.items()}
    except Exception:  # noqa: BLE001  names fall back to the tag itself
        book = {}
    return creators_card(d.get("handles") or {}, lambda h, r: SO.life_of(h, r, d, now, newest)["state"], now, book)


# ------------------------------------------------------------------ the API the Board cards read (Phase 6 builds the cards)
def _notice(a: dict, nm: dict) -> dict:
    c = a.get("cluster")
    name = nm.get(c) or c
    into = nm.get(a.get("into")) or a.get("into")
    title = {"enter": f"{name} entered the bank", "drying": f"{name} left the bank (drying)", "retire": f"{name} was retired",
             "revive": f"{name} came back", "merge": f"{name} was merged into {into}", "merge_held": f"{name} and {into} look the same; kept apart",
             "override": f"You set {name} to {a.get('after')}",
             "proposal": a.get("title_text") or "A new vertical is proposed",
             "vertical_added": a.get("title_text") or "A new vertical added itself"}.get(a.get("kind"), f"{name}: {a.get('kind')}")
    return {"id": a.get("id"), "kind": a.get("kind"), "cluster": c, "title": title, "why": a.get("why"), "at": a.get("at"),
            "by": "the bank rule" if a.get("by") == AUTO else a.get("by"), "undone": bool(a.get("undone")),
            "can_undo": bool(a.get("applied")) and not a.get("undone") and a.get("kind") != "merge_held"}


def bank_rows(st: dict, nm: dict) -> list:
    """calls-1125: the bank + watch rows (stock, new a week, creators, flow_low) the Board's /api/bank/v1 and Bird's-eye's
    on-node calls (core/node_calls.py) both read. One builder, one truth."""
    rows = []
    meas = (_read(HEALTH, {}) or {}).get("measured") or {}
    _main = main_posting()
    for c in tracked(st, _main):
        s = state_of(c, st)
        if s not in ("bank", "watch", "live_legacy"):
            continue
        b = bank_of(st, c)
        if not b.get("have") and meas.get(c):   # not stored on the row yet (rule off): the hourly measure
            b = {**b, "have": meas[c].get("have")}
        g = gate({"bank": b}) if b.get("weeks") or not meas.get(c) else {"have": {"weeks": meas[c].get("weeks") or []}, "miss": meas[c].get("miss") or []}
        rows.append({"cluster": c, "name": nm.get(c) or _plain_name(((st.get("discovered") or {}).get(c) or {}).get("name")) or c,
                     "state": "bank" if s == "bank" else "watch", "have": int((b.get("have") or {}).get("usable") or 0),
                     "creators": int((b.get("have") or {}).get("creators") or 0), "weeks": g["have"]["weeks"],
                     "why": "; ".join(g["miss"]) if g["miss"] else "passes the gate", "pinned": bool(b.get("pinned")),
                     "main": c in _main,   # Phase 6: main-posting clusters are the bank's founding members (a ring on the Board)
                     "flow_low": any(int(w or 0) < GATE["new_per_week"] for w in (g["have"]["weeks"] or [])[-GATE["weeks"]:])})
    return rows


def api_get(path: str, q: dict, person: str | None) -> tuple:
    """GET /api/bank/v1 (bank + watch list + done notices + battlefield + upstream health), /api/bank/v1/action?id= (review popup).
    Elle: names, states and source counts only."""
    if person not in ("Vincent", "Elle"):
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    try:
        import plain_names as PN
        nm = PN.names()
    except Exception:  # noqa: BLE001
        PN, nm = None, {}
    pt = (lambda d: PN.plain_tree(d, nm)) if PN else (lambda d: d)
    if path.rstrip("/") == "/api/bank/v1/action":
        if person != "Vincent":
            return {"ok": False, "error": "Only Vincent reviews bank moves."}, 403
        aid = (q.get("id") or [""])[0] if isinstance(q.get("id"), list) else q.get("id")
        a = next((x for x in _log()["actions"] if x.get("id") == aid), None)
        if not a:
            return {"ok": False, "error": "No such bank move."}, 404
        return pt({"ok": True, "notice": _notice(a, nm), "evidence": a.get("evidence"), "before": a.get("before"), "after": a.get("after")}), 200
    st = load()
    rows = bank_rows(st, nm)
    out = {"ok": True, "on": bank_on(), "bank": [r for r in rows if r["state"] == "bank"], "watch": [r for r in rows if r["state"] == "watch"],
           "notices": [_notice(a, nm) for a in actions(30)], "battlefield": battlefield(person)}
    try:   # Phase 6: Elle's "Passed Reels wait to go in" card (Add all passed, Owner answer 10); Vincent sees the same count
        out["passed"] = _passed_live()
    except Exception as e:  # noqa: BLE001
        out["passed"] = {"n": None, "items": [], "error": type(e).__name__}
    try:   # Phase 6: the "Creators this week" card; Elle only learns whether she may add and whether it waits for Vincent's tick
        out["creators"] = with_feed(_creators_live()) if person == "Vincent" else {"can_add": True, "suggest": _suggest_on()}
    except Exception as e:  # noqa: BLE001  the card says "not read"
        out["creators"] = {"error": type(e).__name__} if person == "Vincent" else {"can_add": True, "suggest": False}
    if person == "Vincent":
        try:
            out["health"] = health_live()
        except Exception as e:  # noqa: BLE001
            out["health"] = {"error": f"{type(e).__name__}"}
        try:
            out["comebacks"] = [r for r in revive_candidates()][:15]
        except Exception as e:  # noqa: BLE001
            out["comebacks"] = []
    else:
        for r in out["bank"] + out["watch"]:
            r.pop("weeks", None)
            r.pop("why", None)
            r.pop("pinned", None)
            r.pop("flow_low", None)
        out["notices"] = [{k: v for k, v in n.items() if k in ("id", "kind", "cluster", "title", "at", "undone")} for n in out["notices"]
                          if n.get("kind") != "proposal"]   # BIRTHGATE PN: a proposal (it names a desire) is Vincent's only
        out["notices"] = [n for n in out["notices"] if n.get("kind") != "vertical_added"]   # launch1202: it names a desire too
    return pt(out), 200


def api_post(path: str, body: dict, person: str | None) -> tuple:
    """POST /api/bank/v1/undo {id} | /override {cluster, state, words} | /release {cluster} | /revive {cluster, words} | /unmerge {cluster}
    (Vincent only) | /add-passed {} (Elle or Vincent: Owner answer 10)."""
    p = path.rstrip("/").rsplit("/", 1)[-1]
    try:
        if p == "add-passed":
            import source_supply as SS
            return SS.add_all_passed(person, dry=bool(body.get("dry"))), 200
        if person != "Vincent":
            return {"ok": False, "error": "Only Vincent can undo or override a bank move."}, 403
        if p == "undo":
            return {"ok": True, **undo(str(body.get("id") or ""), person)}, 200
        if p == "override":
            return {"ok": True, **override(str(body.get("cluster") or ""), str(body.get("state") or ""), person, str(body.get("words") or ""))}, 200
        if p == "release":
            return {"ok": True, **release(str(body.get("cluster") or ""), person)}, 200
        if p == "revive":
            return {"ok": True, **revive(str(body.get("cluster") or ""), person, str(body.get("words") or ""))}, 200
        if p == "unmerge":
            import cluster_merge as CM
            return {"ok": True, **CM.unmerge(str(body.get("cluster") or ""), person)}, 200
        return {"ok": False, "error": "unknown bank action"}, 404
    except PermissionError as e:
        return {"ok": False, "error": str(e)}, 403
    except ValueError as e:
        return {"ok": False, "error": str(e)}, 400


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["week", "health"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.cmd == "health":
        print(json.dumps(health_live() if a.dry else write_health(), indent=1, default=str))
    else:
        print(json.dumps(auto_run(dry=a.dry), indent=1, default=str))
