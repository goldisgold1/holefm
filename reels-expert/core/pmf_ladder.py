"""pmf-1121: one PMF ladder per model, so we know in real time where each model is on the way to product-market fit.

Vincent 2026-11-21 (PC Claude chat): "add the PMF progress to the today dashboard for every model so we know in real time where
we at", "everything follow this cuz at the end of the day we are finding PMF"; the order he set, checked against the rules of
record; mockup docs/mockups/pmf-ladder-studio-v1.html (v3); "make this" (Nov 21, before he went to sleep).

The seven steps, in the rules' order:
  1 craft      her studio card (core/market_workshop.done; the first model's offer lives in business_state = done)
  2 accounts   her accounts on the Tests-in-flight track (R-NEW-ACCOUNTS)
  3 qualify    qualified accounts; her OWN bank of high-USR Reels (R-QUAL, R-QUAL-BANK). Bank empty = Vincent's rule (Nov 21):
               pick a high-USR cluster + the subtle USR method; that pick flashes here and goes to the Producer.
  4 stage_a    attention test (R-STAGEA, R-STAGEA-ATTENTION)
  5 production first 9-Reel window (R-PROD, R-PULL-IN-PRODUCTION)
  6 position   profile visits 2.5%+ on N clusters either way (R-TRACKER). Failed = Vincent drafts the next POS on the market maps.
  7 keep       after 2 failed positions or her kill line, Vincent decides keep or drop (R-PULL-IN-PRODUCTION, R-NICHE)

Read-only except ONE write: the qualification-cluster pick (Vincent or Elle) -> state/qual_cluster_picks.json + one Producer
one-off. Sources: state/models.json, the Tests-in-flight view (core/tests_flight.view: accounts, tests, positioning),
state/qual_bank.json. Elle's answer carries no positioning numbers and never the POS ask. A step a bot should move but did not
is red ("warn"); only a step that waits on a person flashes ("ask")."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import fit_ladder as _FLB  # judge-1203 part 3: the visits band (gate 2)

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("PMF_STATE_DIR") or ROOT / "state")
PICKS = STATE / "qual_cluster_picks.json"
PEOPLE = ("Vincent", "Elle")
USR_MIN = 30.0      # R-QUAL-BANK: bankable = USR 30%+
_LOCK = threading.Lock()
_CID = re.compile(r"^[A-Z]{1,3}\d{1,4}$")

STEPS = (
    ("craft", "Craft her", "All 6 studio steps filled: market, face & body, persona, position, Brand Core, the bet (R-NICHE)"),
    ("accounts", "Accounts", "Her account goal ({t}) set up and past setup; setup-complete accounts enter Stage A directly (Dec 7 2026)"),
    # drop-qual-1207 (Vincent Dec 7 2026): standalone Qualification retired & merged into Stage A (6 distinct ECs x 1, zero RV2)
    ("stage_a", "Stage A", "6 distinct ECs (zero RV2), US >=30% (<18% fail, 18-29% extend to 12); 2+ strong (>=1.5x baseline) + 3,000+ reach, read 48h after #6 (R-STAGEA)"),
    ("production", "Production", "Volume, not a test: one check, her first 9 Production Reels hold the Stage A median views "
                                 "(R-POS-CONFIRM); a US repair runs by itself after 2 blocks under 30%"),
    ("position", "Views fit", "Profile visits 2.5%+ on {n} verticals that passed the Production check, either way (R-TRACKER)"),
    # chatloop-1122 (Vincent Nov 22: "shouldnt pmf also have a first ppv buyer, repeat ppv buyer and fans count + revenue threshold
    # within time period? ... our current pmf are more like VIEWS MARKET FIT"): the money gate, per position version.
    ("money", "Money fit", "Per position: fans who chatted, first PPV 12%+ (R-FUNNEL), repeat 30%+, revenue over your line inside your window"),
    ("keep", "Keep or drop", "After 2 failed positions or her kill line, you decide (R-PULL-IN-PRODUCTION, R-NICHE)"),
)
_WS_TITLES = {"market": "Market", "face": "Face & body", "persona": "Persona", "position": "Position", "brand": "Brand Core", "bet": "The bet"}


def _workshop_done(m: dict) -> dict:
    try:
        import market_workshop as MW
        return MW.done(MW.card(m))
    except Exception:  # noqa: BLE001  the same test, inline, if the workshop module cannot load
        w, o = m.get("workshop") or {}, m.get("offer") or {}
        return {"market": True, "face": bool((w.get("face") or {}).get("face") or m.get("hair_words")),   # BIRTHGATE: a suggestion
                "persona": bool((w.get("persona") or {}).get("job") or (w.get("persona") or {}).get("role")),
                "position": bool(o.get("position_text") and o.get("icp_text")), "brand": bool(o.get("brand_core_text")),
                "bet": bool((w.get("bet") or {}).get("kill_line"))}


def _bank_of(model_id: str, accounts: dict, bank: list) -> int:
    return sum(1 for b in bank or [] if isinstance(b, dict) and b.get("status") == "active" and (b.get("usr") or 0) >= USR_MIN
               and (accounts.get(b.get("profile_id")) or {}).get("model") == model_id)


def qual_options(bank: list) -> list:
    """Retired Dec 7 2026 (Qualification merged into Stage A). Stub kept for import safety."""
    return []


# upbank-1125 Phase 6b (one PMF truth): ONE function decides where a model is on her road. The Board strip
# (today_view.model_strip), this ladder's own "here" (-> /api/pmf/v1 -> pmf.html, the HUD PmfCard) and the model sheet road
# (model_sheet.road) all read it; none computes its own HERE.
FLOW = (("built", "Built"), ("accounts", "Accounts"), ("stage_a", "Stage A"), ("main_posting", "Main posting"),
        ("reel_persona", "Reel persona"), ("profile_persona", "Profile persona"), ("desire", "Desire"), ("pays", "Pays"), ("fit", "Fit"))
_LADDER_ORDER = ("craft", "accounts", "stage_a", "production", "position", "money", "keep")
_LAD_NODE = {"craft": "built", "accounts": "accounts", "qualify": "accounts", "stage_a": "stage_a", "production": "main_posting",
             "position": "reel_persona", "money": "pays", "keep": "fit"}
_GATE_NODE = {"pos": "reel_persona", "profile": "profile_persona", "desire": "desire", "first_ppv": "pays", "repeat": "pays", "money": "pays"}
_NODE_LADDER = {"built": "craft", "stage_a": "stage_a", "main_posting": "production", "reel_persona": "position",
                "profile_persona": "position", "desire": "money", "pays": "money", "fit": "keep"}
_LAD_STRIP = {"craft": "craft", "accounts": "accounts", "qualify": "qualify", "stage_a": "cluster", "production": "cluster",
              "position": "pos", "money": "money", "keep": "money"}


def flow_state(steps: list, fit: dict | None) -> dict:
    """Pure. {"node": flow node key, "strip": Board strip cell key, "ladder": ladder step key}.
    The fit gate that is HERE wins once the fit ladder has started (a cluster gate while main posting runs = Main posting);
    before that the setup road decides: the LAST step that is live (active / warn / ask), else the first one not done."""
    st = {s.get("key"): s.get("state") for s in steps or [] if isinstance(s, dict)}
    order = ("craft", "accounts", "qualify", "stage_a", "production", "position", "money", "keep") if "qualify" in st else _LADDER_ORDER
    live = [k for k in order if st.get(k) in ("active", "warn", "ask")]
    lad = live[-1] if live else next((k for k in order if st.get(k) == "todo"), "keep")
    f = fit or {}
    gh = next((x.get("key") for x in f.get("gates") or [] if isinstance(x, dict) and x.get("state") == "here"), None)
    started = f.get("started") if "started" in f else bool(gh or any(isinstance(x, dict) and x.get("state") == "done" for x in f.get("gates") or []))
    if started:
        g = f.get("here") if "here" in f else gh
        if g is None:
            return {"node": "fit", "strip": "money", "ladder": "keep"}
        if g == "cluster":
            node = "main_posting" if st.get("production") in ("active", "warn", "ask", "done") else "stage_a"
        else:
            node = _GATE_NODE.get(g, "reel_persona")
        return {"node": node, "strip": g, "ladder": _NODE_LADDER.get(node, lad)}
    node = _LAD_NODE.get(lad, "built")
    return {"node": node, "strip": _LAD_STRIP.get(lad, "craft"), "ladder": lad}


def _step(key, name, decides, state="todo", value="", sub="", ask=None):
    return {"key": key, "name": name, "decides": decides, "state": state, "value": value, "sub": sub, "ask": ask}


def _confirm(cid) -> str:
    """poscount-1123: Production's hold on a cluster (core/pos_confirm): confirmed (its read counts) / pending / not_held / unknown."""
    try:
        import pos_confirm as PC
        return str(PC.status(str(cid)))
    except Exception:  # noqa: BLE001
        return "unknown"


def _demand() -> dict:
    """pmfacc-1123: each model's account target from core/account_demand's last snapshot: {model: {target, qualified, on_way}}."""
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "state" / "account_demand.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {r.get("model"): r for r in ((d.get("snapshot") or {}).get("models") or []) if isinstance(r, dict) and r.get("model")}


TAPS_LINE, TAPS_SAMPLE = 0.30, 200   # R-FIT-LADDER profile fit: link taps per profile visit, sample 200 visits


NOT_MEASURED = "not measured"   # judge-1203 part 4: a read that should exist and does not (red, never a grey dash or 0)
STRATEGIST_CALL = "the Strategist's call (verdict card); the ladder only keeps score"
GUARD_WHY = None   # AUDIT_ENG fixes3 #1 (Nov 30): why the money guard holds on this ladder read (None = it was read)


def _guard_on() -> bool:
    """AUDIT_ENG fixes3 #1 (Nov 30): any error HOLDS (True: the iteration stays optional while money is on path), never switches the guard off."""
    global GUARD_WHY
    GUARD_WHY = None
    try:
        import persona_reads as PRD
        on = PRD.guard_on()
        GUARD_WHY = getattr(PRD, "GUARD_WHY", None)
        return on
    except Exception as exc:  # noqa: BLE001  unreadable = the guard holds, with the reason
        GUARD_WHY = f"the money guard could not be read ({type(exc).__name__}: {str(exc)[:100]}), so it holds"
        return True


def persona_ask(mid: str, fit: dict | None, position_state: str, funnel: dict | None, coo: bool, guard: dict | None = None) -> dict | None:
    """upbank-1125 Task 5.4: the ask that turns a failing fit gate into a persona test, ONE half, only for the gate that is HERE
    (R-FIT-LADDER). POS gate here and the position failed -> change her Reel look; profile gate here with the sample met and taps
    under the line -> change her profile. Opens the Persona step with the half preselected; says candidates, never winners."""
    if coo:
        return None
    here = (fit or {}).get("here")
    half = None
    if here == "pos" and position_state == "ask":
        half = "reel"
    elif here == "profile":
        f = funnel or {}
        try:
            pv, taps = float(f.get("profile_visits")), float(f.get("link_taps"))
        except (TypeError, ValueError):
            return None
        if pv >= TAPS_SAMPLE and taps / pv < TAPS_LINE:
            half = "profile"
    if not half:
        return None
    out = {"kind": "persona", "half": half, "model": mid, "owner": "strategist", "decides": False,   # judge-1203 part 4: a signal only
           "label": "Change her Reel look: see candidates" if half == "reel" else "Change her profile: see candidates",
           "open": {"page": "positioning", "model": mid, "step": "persona", "half": half}}
    if (guard or {}).get("protected") and _guard_on():   # Owner answer 4: money on path -> the iteration is optional, never forced
        out.update(optional=True, state="Protected: making money on path",
                   guard_note="; ".join(x for x in ((guard or {}).get("note"), GUARD_WHY) if x) or None)
    return out


def ladder(m: dict, accounts: dict, flight: dict, bank: list, picks: dict, person: str | None, money: dict | None = None,
           funnel: dict | None = None) -> dict:
    mid, name = m.get("id"), m.get("name") or m.get("id")
    coo = person == "Elle"
    first = m.get("offer_source") == "business_state"
    rows = [r for r in (flight.get("accounts") or {}).get("rows") or [] if r.get("model") == name]
    reel = lambda t: not str(t.get("cluster") or "").upper().startswith("CC")   # pmfroad-1123: the PMF road is the Reel road  # noqa: E731
    sa = [t for t in flight.get("stage_a") or [] if (t.get("model") == mid or t.get("name") == name) and reel(t)]
    pr = [t for t in flight.get("production") or [] if (t.get("model") == mid or t.get("name") == name) and reel(t)]
    pos = next((p for p in flight.get("positioning") or [] if p.get("model") == name), None)
    nbank = _bank_of(mid, accounts, bank)
    pick = (picks or {}).get(mid)
    steps, way = {}, []

    # 1 craft
    d = {"market": True} if first else _workshop_done(m)
    n = 6 if first else sum(1 for k in _WS_TITLES if d.get(k))   # BIRTHGATE: count the six steps only (not market_picked)
    todo = [k for k in _WS_TITLES if not d.get(k)] if not first else []
    crafted = first or n == 6
    steps["craft"] = ("done", "Done", "face, persona, position") if crafted else \
        ("active", f"{n} of 6", f"next: {_WS_TITLES[todo[0]]}" if todo else "")

    # 2 accounts
    setup = [r for r in rows if (r.get("step") or 0) == 0]
    stuck_setup = [r for r in setup if r.get("stuck")]
    for r in stuck_setup:
        way.append(f"{r.get('handle')} stuck in setup" + (f", day {r['setup_day']}" if r.get("setup_day") else ""))
    dem = _demand().get(mid) or {}
    if dem.get("target"):   # pmfacc-1123 (Vincent: "the accounts stuff only need to reach 5 accounts"): the model's account target
        tgt = int(dem["target"])
        done_setup = len(rows) - len(setup)   # accsplit-1123: accounts past setup, against her account goal
        steps["accounts"] = ("done" if done_setup >= tgt and not stuck_setup else "warn" if stuck_setup else "active", f"{done_setup} of {tgt} set up",
                             " · ".join(x for x in (f"{len(setup)} in setup" if setup else "", f"{len(stuck_setup)} stuck" if stuck_setup else "") if x))
    else:
      steps["accounts"] = ("warn" if stuck_setup else "done" if rows else "todo",
                         f"{len(rows)} on record" if rows else ("0" if crafted else "-"),
                         f"{len(stuck_setup)} stuck in setup" if stuck_setup else (f"{len(setup)} in setup" if setup else ("not started" if crafted else "")))

    # drop-qual-1207: standalone Qualification retired & merged into Stage A (setup-complete accounts enter Stage A directly)
    ask_q = None

    # 4 Stage A
    sa_stuck = [t for t in sa if t.get("stuck")]
    for t in sa_stuck:
        way.append(f"Stage A {t.get('cluster')}: {t.get('stuck_why')}")
    passed_a = bool(pr) or any(c.get("attention") for c in (pos or {}).get("clusters") or [])
    if passed_a:   # pmfroad-1123: a cluster in Production means Stage A is passed; a new Stage A test is the next cluster, not a step back
        nxt = f"next: {sa[0].get('cluster')} testing" if sa else ""
        steps["stage_a"] = ("done", "passed", ", ".join(sorted({str(t.get('cluster')) for t in pr if t.get('cluster')})) + " in Production" + (f" · {nxt}" if nxt else "") if pr else nxt)
    elif sa:
        t = sa[0]
        steps["stage_a"] = ("warn" if sa_stuck else "active", f"{t.get('cluster')} running",
                            f"{t.get('posted')} of {t.get('total')} Reels posted" if t.get("posted") is not None else "")
    else:
        steps["stage_a"] = ("done", "passed", "") if passed_a else ("todo", "-", "")

    # 5 Production
    if pr:
        t = pr[0]
        bits = [f"US {t['us']}%" if t.get("us") is not None else "", f"visits {t['pvr']}%" if t.get("pvr") is not None and not coo else ""]
        _pm = re.search(r"(\d+) Reels posted", str(t.get("window") or ""))   # verdicts5 change 7: posts from the real post log (tests_board)
        if _pm:
            bits.insert(0, f"{_pm.group(1)} Reels posted")
        _miss = (not coo and (t.get("mature") or 0) > 0 and t.get("pvr") is None)   # judge-1203 part 4: a missing read is red
        if _miss:
            bits.append(f"visits {NOT_MEASURED}")
        steps["production"] = ("warn" if _miss else "active",
                               f"{t.get('mature')} of {t.get('mature_total')} mature" if t.get("mature") is not None else "running",
                               " · ".join(b for b in bits if b))
    else:
        steps["production"] = ("todo", "-", "")

    # 6 position verdict
    ask_p = None
    rule = (pos or {}).get("rule") or {}
    need = rule.get("clusters") or 2
    if not pos:
        steps["position"] = ("todo", "-", "")
    elif coo:
        steps["position"] = ("active" if pos.get("status") == "testing" else "done", "Vincent's", "")
    else:
        line = rule.get("pvr") or 2.5
        yes, no, watch_n, short_n = position_counts(pos.get("clusters") or [])   # judge-1203 part 3: the band, 3,000+ reach per read
        if (pos.get("read") or {}).get("status") == "red":
            way.append(f"Profile-visit read: {(pos.get('read') or {}).get('face')}")
        stt = pos.get("status")
        if stt == "passed":
            steps["position"] = ("done", f"{pos.get('pos')} passed", f"{yes} clusters at {_FLB.VISIT_BAND['fine']:g}%+ (target {line}%)")
        elif stt == "failed":
            # judge-1203 part 4 (Vincent Dec 3 "ok": the ladder is the scoreboard; decisions belong to the Strategist through the verdict
            # cards): no ask from the ladder; the step is red and names who acts
            steps["position"] = ("warn", f"{pos.get('pos')} failed", STRATEGIST_CALL)
        elif yes + no + watch_n == 0 and pr and not any(c.get("pvr") is not None for c in pos.get("clusters") or []):
            steps["position"] = ("warn", NOT_MEASURED, "no profile-visit read on record while Production runs")   # judge-1203 part 4
        else:
            steps["position"] = ("active", f"{yes + no} of {need} reads",
                                 f"{yes} at {_FLB.VISIT_BAND['fine']:g}%+ (target {line}%) · {watch_n} watch · {no} under "
                                 f"{_FLB.VISIT_BAND['watch']:g}%" + (f" · {short_n} under {_FLB.MIN_READ_REACH:,} reach (not counted)" if short_n else "")
                                 + " · only passing Production clusters count")

    # 7 money fit (chatloop-1122): read per position version from the chat app's summary (core/chat_loop_view.money_fit)
    mf = (money or {}).get(mid)
    views_done = steps["position"][0] == "done"
    ask_m = None
    if coo:
        steps["money"] = ("todo", "Vincent's", "")
    elif not mf or mf.get("verdict") in ("not on record", "no position live"):
        # judge-1203 part 4: once the views verdict is done, a missing money read is red "not measured", never a grey dash
        steps["money"] = ("warn", NOT_MEASURED, (mf or {}).get("text", "")[:80] or "no money read on record") if views_done else ("todo", "-", (mf or {}).get("text", "")[:80])
    else:
        fp = mf.get("first_ppv") or {}
        pf, sf = mf.get("per_fan_usd"), mf.get("so_far") or {}
        if mf.get("matured"):   # fans past their window: the judged numbers
            val = (f"{fp.get('n', 0)} of {fp.get('d', 0)} bought · " + (f"${float(pf):,.0f}/fan" if pf is not None else "")
                   + (f" · {mf['whales']['n']} whale" if (mf.get("whales") or {}).get("n") else ""))
        else:                   # Vincent Nov 22: "show the money and fans": this position's fans and money so far
            val = (f"{sf.get('fans', 0)} fans · ${float(sf.get('usd') or 0):,.0f} · {sf.get('bought', 0)} bought"
                   + (f" · {sf['whales']} whale" if sf.get("whales") else ""))
        v = mf.get("verdict")
        lvl = {"full_fit": "full fit", "buyer_fit": "buyer fit", "whale_fit": "whale fit", "one_whale": "1 whale only", "no_fit": "no fit"}.get(mf.get("level") or "")
        if v == "pass":
            steps["money"] = ("done", f"{mf.get('pos')} · {lvl}", val)
        elif v == "fail":
            # chatloop-1122: a position that gets views but no money is a failed position, same as a views fail: draft the next POS
            way.append(str(mf.get("text") or "money line missed"))
            nxt_m = re.sub(r"\d+$", lambda x: f"{int(x.group()) + 1:02d}", str(mf.get("pos") or (pos or {}).get("pos") or "POS-01"))
            steps["money"] = ("warn", val, (f"{lvl}: " if lvl else "") + f"missed the money line (next: {nxt_m}); " + STRATEGIST_CALL)   # judge-1203 part 4: no ask
        elif v == "line not set":
            steps["money"] = ("active" if views_done else "todo", val, "money line not set: fans / revenue / days")
        else:
            steps["money"] = ("active" if views_done else "todo", val, str(mf.get("text") or "")[:80])

    # 8 keep or drop: a failed position is one that missed views OR money (chatloop-1122). stagea2-1202 C-VD08: earlier positions'
    # fails come from the failed-position history (state/pmf_pos_history.json, written by api_get), so a replaced position still counts.
    failed = [f"{(pos or {}).get('pos')} views" for _ in [0] if (pos or {}).get("status") == "failed" and (pos or {}).get("pos")] + \
             [f"{(mf or {}).get('pos')} money" for _ in [0] if (mf or {}).get("verdict") == "fail" and (mf or {}).get("pos")]
    steps["keep"] = _keep(failed, [] if coo else position_history(mid), coo)

    asks = {"position": ask_p, "money": None if coo else ask_m}
    ln = (mf or {}).get("line") or _line()
    money_dec = (f"Per position, once {int(ln['fans_min'])} of its fans are past their first {int(ln['window_days'])} days. Passes as "
                 f"buyer fit ({round(ln.get('first_ppv', 0.12) * 100)}%+ bought, ${ln['per_fan_usd']:g}+ PPV per fan with each fan capped at "
                 f"${ln.get('whale_cap', 200):g}, repeat {round(ln.get('repeat', 0.3) * 100)}%+), whale fit (2+ whales), or full fit (both). "
                 f"1 whale only = fail (luck, not proof). Your line.") if ln.get("set") else None
    out_steps = []
    for key, nm, dec in STEPS:
        stt, val, sub = steps[key]
        out_steps.append(_step(key, nm, money_dec if key == "money" and money_dec else dec.format(n=need, t=(_demand().get(mid) or {}).get("target") or "not set"), stt, val, sub, asks.get(key)))
    fit = None
    if True:   # fitladder-1123 (R-FIT-LADDER): the 5 fit gates on her live position's funnel window. upbank-1125 6b: computed for Elle
        import fit_ladder as FL   # too, so her road sits on the same node; she never receives the gates (dropped below)
        road = {k: {"state": s["state"], "value": s["value"], "sub": s["sub"]} for s in out_steps for k in (s["key"],)
                if k in ("stage_a", "position", "money")}
        for k in ("first_ppv", "repeat"):   # ladsplit-1124: the chat app's buyer reads for this position version
            if isinstance((mf or {}).get(k), dict):
                road[k] = mf[k]
        fv, fnote = (funnel or {}).get(mid) or (None, "funnel not read yet")
        fit = FL.gates(road, fv, fnote)
    flow = flow_state(out_steps, fit)   # upbank-1125 6b: one PMF truth
    here = flow["ladder"]
    hs = next(s for s in out_steps if s["key"] == here)
    nxt_move = {"craft": f"Open the studio: {hs['sub'][6:]}" if hs["sub"].startswith("next: ") else "Finish her studio card",
                "accounts": "Finish account setup",
                "stage_a": "Post the rest of the Stage A Reels", "production": "Let the first 9-Reel window mature",
                "position": (ask_p or {}).get("label") or "Finish the Production window for the next read",
                "money": (ask_m or {}).get("label") or "Sell to the fans this position brings in",
                "keep": "Decide keep or drop"}[here]
    if coo:   # Elle sees no positioning: the gates stay server-side (her flow node was taken from them above)
        fit = None
    p_ask = None
    if not coo:   # upbank-1125 Task 5.4 + Owner answer 4 (money checked first)
        try:
            import persona_reads as _PRD
            _g = ((_PRD.load_store().get("models") or {}).get(mid) or {}).get("guard")
        except Exception as _exc:  # noqa: BLE001  judge-1203 part 4: the money guard fails CLOSED (holds) when it cannot be read
            _g = {"protected": True, "why": "Protected: the money guard could not be read, so it holds",
                  "note": f"money guard store unreadable ({type(_exc).__name__})"}
        _pstate = "ask" if (pos or {}).get("status") == "failed" else steps["position"][0]   # judge-1203 part 4: failed = the signal
        p_ask = persona_ask(mid, fit, _pstate, ((funnel or {}).get(mid) or (None, ""))[0], coo, guard=_g)
    return {"failed_now": [] if coo else failed,   # stagea2-1202 C-VD08: api_get keeps these in the failed-position history
            "fit": fit, "flow": flow, "persona_ask": p_ask, "id": mid, "name": name, "status": m.get("status"), "pos": None if coo or not pos else {"id": pos.get("pos"), "name": pos.get("pos_name")},
            "desire": ((m.get("workshop") or {}).get("desire") or {}).get("label"), "goal_month_usd": m.get("goal_month_usd"),
            "bank": nbank, "qual_pick": pick or None, "here": here, "decides": hs["decides"], "next": nxt_move, "in_the_way": way,
            "ask": ask_q or (None if coo else (ask_p or ask_m)), "steps": out_steps,
            "pos_since": None if coo else ((_json(STATE / "pmf_pos_since.json", {}) or {}).get(mid) or {}).get("since"),   # possince-1124
            "pos_clusters": [] if coo or not pos else [{"id": c.get("id"), "pvr": c.get("pvr"), "attention": bool(c.get("attention")),
                                                        "confirm": _confirm(c.get("id"))}
                                                       for c in pos.get("clusters") or [] if isinstance(c, dict)]}   # pmfroad-1123 + poscount-1123


HISTORY = STATE / "pmf_pos_history.json"   # stagea2-1202 C-VD08: {model id: [{pos, kind: views | money, at}]}, append-only


def position_counts(clusters: list) -> tuple:
    """judge-1203 part 3 (Vincent Dec 3: "it should be at 2.5% but if its around 2% its fine ... below like 1.5% then theres a problem";
    "ok" to 3,000+ reach per vertical read). (ok, problem, watch, short): ok = 2%+, problem = under 1.5%, watch = 1.5-2%, short = a
    read under 3,000 reach or with no reach (not counted)."""
    yes = no = watch = short = 0
    for c in clusters or []:
        if c.get("pvr") is None:
            continue
        b = _FLB.visits_band(c.get("pvr"), c.get("reach"))
        if not b["counts"]:
            short += 1
        elif b["ok"]:
            yes += 1
        elif b["problem"]:
            no += 1
        else:
            watch += 1
    return yes, no, watch, short


def position_history(mid: str | None) -> list:
    """stagea2-1202 C-VD08: her failed positions on record (oldest first); [] when none or unreadable."""
    rows = (_json(HISTORY, {}) or {}).get(str(mid)) if mid else None
    return [r for r in rows or [] if isinstance(r, dict) and r.get("pos")]


def record_failed(mid: str, pairs: list, now: datetime) -> list:
    """stagea2-1202 C-VD08: keep each (position, views | money) fail once, with the day it was first seen. Safe to repeat."""
    with _LOCK:
        d = _json(HISTORY, {}) or {}
        rows = d.setdefault(str(mid), [])
        have = {(r.get("pos"), r.get("kind")) for r in rows if isinstance(r, dict)}
        new = [{"pos": p, "kind": k, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")} for p, k in pairs
               if p and p != "None" and k in ("views", "money") and (p, k) not in have]
        if new:
            rows.extend(new)
            HISTORY.parent.mkdir(parents=True, exist_ok=True)
            tmp = HISTORY.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, HISTORY)
        return new


def _keep(failed_now: list, hist: list, coo: bool) -> tuple:
    """stagea2-1202 C-VD08. Pure. The keep-or-drop step from the live position's fails ("POS-01 views") plus the history of earlier
    ones, counted per POSITION (views and money of one position = one failed position; R-PULL-IN-PRODUCTION "2 failed positions")."""
    if coo:
        return ("todo", "Not reached", "")
    rows = list(dict.fromkeys(list(failed_now or []) + [f"{h.get('pos')} {h.get('kind')}" for h in hist or [] if h.get("pos")]))
    if not rows:
        return ("todo", "Not reached", "after 2 failed positions (views or money) or her kill line")
    n = len({r.rsplit(" ", 1)[0] for r in rows})
    return ("active", f"{n} failed on record", f"{', '.join(rows)}; after 2 failed positions you decide")


def ladders(models: list, accounts: dict, flight: dict, bank: list, picks: dict, person: str | None, money: dict | None = None,
            funnel: dict | None = None) -> list:
    return [ladder(m, accounts or {}, flight or {}, bank or [], picks or {}, person, money, funnel) for m in models or []
            if isinstance(m, dict) and m.get("id")]


# ------------------------------------------------------------------ fitladder-1123: the funnel per live position (C)
FUNNEL_FIELDS = ("views", "reach", "profile_visits", "link_taps", "bridge_visits", "bridge_clicks", "stacked_visitors", "subscribers")
POS_FUNNEL = STATE / "pmf_pos_funnel.json"
_FBUSY: set = set()


def _pos_window(m: dict) -> tuple:
    """(period, note) for her live position: 'all' when it is her first position (adopted, no history), else its go-live day."""
    st = _json(STATE / "steer.json", {})
    slot = st if m.get("offer_source") == "business_state" else ((st.get("models") or {}).get(m.get("id")) or {})
    live = slot.get("live") or {}
    if not live:
        return None, "no position live"
    since = ((_json(STATE / "pmf_pos_since.json", {}) or {}).get(m.get("id")) or {}).get("since")
    if since:   # possince-1124 (Vincent Nov 24 "Yes"): only Reels in her own outfit + hair count, from the swap day
        return str(since)[:10], f"since {since[:10]} (outfit swap): Reels in her own outfit only"
    if live.get("adopted") or not slot.get("history"):
        return "all", f"since {live.get('pos')} (her first position): all of Production"
    day = str(live.get("live_at") or "")[:10]
    return day, f"since {live.get('pos')} went live {day}"


def _custom(day: str):
    """A non-first position's window is a custom funnel read (slow provider calls): built in the background at most hourly,
    the last result served with its age. Never blocks a request."""
    d = _json(POS_FUNNEL, {})
    hit = d.get(day)
    fresh = isinstance(hit, list) and len(hit) == 2 and time.time() - float(hit[0] or 0) < 3600
    if not fresh and day not in _FBUSY:
        _FBUSY.add(day)

        def run():
            try:
                import funnel_period as FP
                data = FP.build("custom", day, time.strftime("%Y-%m-%d", time.gmtime()))
                with _LOCK:
                    cur = _json(POS_FUNNEL, {})
                    cur[day] = [time.time(), data]
                    tmp = POS_FUNNEL.with_suffix(".tmp")
                    tmp.write_text(json.dumps(cur), encoding="utf-8")
                    os.replace(tmp, POS_FUNNEL)
            except Exception:  # noqa: BLE001  a failed read leaves the last one; the page says "not read"
                pass
            finally:
                _FBUSY.discard(day)
        threading.Thread(target=run, daemon=True).start()
    return hit[1] if isinstance(hit, list) and len(hit) == 2 else None


def _pos_funnel(models: list, accounts: dict) -> dict:
    """model id -> (summed funnel values of her Production accounts over her live position window, note). Fails soft."""
    out = {}
    first = next((m.get("id") for m in models if m.get("offer_source") == "business_state"), None)
    try:
        import funnel_period as FP
    except Exception:  # noqa: BLE001
        return out
    for m in models:
        key, note = _pos_window(m)
        if key is None:
            out[m.get("id")] = (None, note)
            continue
        try:
            data = FP.cached("all") if key == "all" else _custom(key)
        except Exception:  # noqa: BLE001
            data = None
        if not data:
            out[m.get("id")] = (None, note + " · funnel not read yet")
            continue
        rows = [a for a in data.get("accounts") or [] if a.get("applicable")
                and ((accounts.get(a.get("profile_id")) or {}).get("model") or first) == m.get("id")]
        if not rows:
            out[m.get("id")] = (None, note + " · no Production account counting")
            continue
        vals = {}
        for k in FUNNEL_FIELDS:
            known = [r["values"].get(k) for r in rows if (r.get("values") or {}).get(k) is not None]
            vals[k] = sum(known) if known else None
        out[m.get("id")] = (vals, note + f" · {len(rows)} account{'s' if len(rows) != 1 else ''}")
    return out


def _line() -> dict:
    """Vincent's money line (state/pmf_money_gate.json), for a model with no chat summary yet; {} if it cannot be read."""
    try:
        import chat_loop_view as CLV
        return CLV.gate_line()
    except Exception:  # noqa: BLE001
        return {}


def _money(flight: dict) -> dict:
    """model id -> money fit of her live position (chatloop-1122). Fails soft: no chat summary = no money step yet."""
    try:
        import chat_loop_view as CLV
        rows = {r.get("creatorId"): r for r in CLV.summaries()}
        pos, line = CLV._positions(flight), CLV.gate_line()
        return {w["model"]: CLV.money_fit(rows.get(cid), pos.get(w["name"]), line) for cid, w in CLV.creator_models().items()}
    except Exception:  # noqa: BLE001
        return {}


# ------------------------------------------------------------------ the one write: the qualification-cluster pick
def pick(store: dict, models: dict, model_id: str, cluster: str, person: str | None, now: datetime, bank: list, add) -> dict:
    """Vincent or Elle picks a model's qualification cluster (only a cluster whose Reels hit US 30%+). Stored, then ONE Producer
    one-off. The same pick again changes nothing and wakes no one."""
    if person not in PEOPLE:
        return {"ok": False, "error": "only Vincent or Elle pick the qualification cluster"}
    m = (models or {}).get(model_id)
    if not m:
        return {"ok": False, "error": "unknown model"}
    cluster = str(cluster or "").strip()
    if not _CID.match(cluster) or cluster not in {o["cluster"] for o in qual_options(bank)}:
        return {"ok": False, "error": "pick a cluster whose Reels hit US 30%+"}
    cur = store.get(model_id) or {}
    if cur.get("cluster") == cluster:
        return {"ok": True, "pick": cur, "woke": False}
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    store[model_id] = {"cluster": cluster, "by": person, "at": at}
    name = m.get("name") or model_id
    add({"key": f"qualpick-{model_id}-{cluster}-{now.strftime('%Y%m%d%H%M')}", "bot": "producer", "ref": f"qual-cluster:{model_id}:{cluster}",
         "account": f"{name} qualification",
         "note": (f"QUAL CLUSTER {cluster} for {name}: make her 6 qualification Reels (3 ideas x 2) from {cluster} sources with the "
                  f"subtle USR method. Judged on US share only (R-QUAL). Picked by {person}.")[:200],
         "added_at": at, "by": f"pmf_ladder (pmf-1121: {person} picked)", "done": False})
    return {"ok": True, "pick": store[model_id], "woke": True}


# ------------------------------------------------------------------ live sources (files only, nothing slow)
def _json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _bank_items() -> list:
    d = _json(STATE / "qual_bank.json", {})
    it = d.get("items") if isinstance(d, dict) else None
    return list(it.values()) if isinstance(it, dict) else it if isinstance(it, list) else []


def _flight(person: str | None) -> dict:
    import tests_flight as TF
    data, _code = TF.api_get("Vincent" if person != "Elle" else "Elle")
    return data if isinstance(data, dict) else {}


def api_get(person: str | None) -> tuple:
    if person not in PEOPLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 403
    reg = _json(STATE / "models.json", {})
    models = sorted((reg.get("models") or {}).values(), key=lambda m: str(m.get("id")))
    bank = _bank_items()
    flight = _flight(person)
    out = ladders(models, reg.get("accounts") or {}, flight, bank, _json(PICKS, {}), person, _money(flight) if person == "Vincent" else None,
                  _pos_funnel(models, reg.get("accounts") or {}) if person == "Vincent" else None)
    if person == "Vincent":   # stagea2-1202 C-VD08: a position that failed (views or money) is kept in the history once
        try:
            for m in out:
                pairs = [tuple(x.rsplit(" ", 1)) for x in (m.get("failed_now") or []) if " " in str(x)]
                if pairs:
                    record_failed(m.get("id"), pairs, datetime.now(timezone.utc))
        except Exception:  # noqa: BLE001 - the ladder answer never waits on its history write
            pass
    if person != "Vincent":   # upbank-1125 final review: ONE truth for both people: Elle's flow comes from Vincent's inputs
        try:
            vf = ladders(models, reg.get("accounts") or {}, _flight("Vincent"), bank, _json(PICKS, {}), "Vincent", _money(_flight("Vincent")),
                         _pos_funnel(models, reg.get("accounts") or {}))
            fl = {m.get("id"): m.get("flow") for m in vf if isinstance(m.get("flow"), dict)}
            for m in out:
                if fl.get(m.get("id")):
                    m["flow"] = {k: fl[m["id"]].get(k) for k in ("node", "strip", "ladder")}   # node keys only, no numbers
        except Exception:  # noqa: BLE001  her own flow stays (same function, fewer inputs)
            pass
    if person != "Vincent":   # ap1128 Task 0.6: Elle's answer carries no money or positioning numbers (Vincent's is untouched)
        out = [{k: v for k, v in m.items() if k not in COO_DROP} if isinstance(m, dict) else m for m in out]
    return {"ok": True, "person": person, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "models": out,
            "qual_options": qual_options(bank)}, 200


COO_DROP = ("goal_month_usd", "desire")


def api_pick(body: dict, person: str | None) -> tuple:
    reg = _json(STATE / "models.json", {})
    with _LOCK:
        store = _json(PICKS, {})
        wakes: list = []
        out = pick(store, reg.get("models") or {}, str((body or {}).get("model") or ""), str((body or {}).get("cluster") or ""),
                   person, datetime.now(timezone.utc), _bank_items(), wakes.append)
        if out.get("ok") and out.get("woke"):
            tmp = PICKS.with_suffix(".tmp")   # the record first: a crash after this costs one wake, never two
            tmp.write_text(json.dumps(store, indent=1), encoding="utf-8")
            os.replace(tmp, PICKS)
            import review_queue as RQ
            for w in wakes:
                RQ._oneoff_add(w)
    return out, (200 if out.get("ok") else 403 if person not in PEOPLE else 400)


if __name__ == "__main__":
    print(json.dumps(api_get("Vincent")[0], indent=1)[:6000])
