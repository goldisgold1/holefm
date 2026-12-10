"""Operating state: the dashboard's Today and Tests views as one read-only record (owner 2026-10-13).

Codex and the dashboard read the same thing, written from the A.I OFM Marketing playbook (20K - NEW, Iterative
OFM / The OFM Doctor, Metrics (FV)): where the business is (the first unfinished Macro), the one bottleneck with
its evidence, each account's qualification clock, every declared test by stage lane with its sample and gate
numbers, upcoming reads, the Reel pipeline and the rules of the current stage. Nothing here changes state.

    python -m core.operating_state                 # Markdown brief for a Codex session
    python -m core.operating_state --json          # the full record (same as GET /api/operating-state)
    python -m core.operating_state --test camp_0004    # one test's brief
    python -m core.operating_state --ec <EC id>        # one Execution Concept's brief
    python -m core.operating_state --review            # ICP × Position review (when to iterate the parent pair)
    python -m core.operating_state --live [...]    # run it on the VPS (the shared brain) over core.vps

The dashboard's "Copy for Codex" buttons call GET /api/operating-state?format=md[&test=ID|&ec=ID].
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
try:
    from . import owner_workflow as OW
except ImportError:
    import owner_workflow as OW
try:
    from . import test_design as TD
except ImportError:
    try:
        import test_design as TD
    except ImportError:  # loaded by file path (tests)
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("test_design", Path(__file__).with_name("test_design.py"))
        TD = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(TD)


def _design_text(test: dict | None = None, stage: str = "account_qualification") -> str:
    """'3 ECs × 2 RVs = 6 Normal Reels' for a test (its own design) or for a new test (the current setting)."""
    if test is not None:
        own = TD.of(test)
        if not own:
            return "3 ECs × 3 RVs = 9 Normal Reels (declared before the configurable Test design)"
        ecs, rvs = own["ecs"], own["rvs_per_ec"]
    else:
        row = TD.get()["stages"].get(stage) or TD.get()["stages"]["account_qualification"]
        ecs, rvs = row["ecs"], row["rvs_per_ec"]
    return f"{ecs} ECs × {rvs} RVs = {ecs * rvs} Normal Reels"

ROOT = Path(__file__).resolve().parent.parent


def _stories_hold() -> bool:
    """v166: Vincent 2026-10-25 "Don't make the Stories for now." (state/stories_hold.json on=true)."""
    try:
        return bool(json.loads((ROOT / "state" / "stories_hold.json").read_text(encoding="utf-8")).get("on"))
    except (OSError, ValueError, AttributeError):
        return False
for p in (ROOT / "core", ROOT / "clients"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

DOC = "https://docs.google.com/document/d/1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU/edit?tab="


def _g(heading: str = "") -> str:
    return DOC + "t.1lj4fitn2da6" + (f"#heading=h.{heading}" if heading else "")


LINKS = {"playbook": _g(), "ofm_doctor": DOC + "t.qcbiomk2fgsz", "metrics": DOC + "t.d9curva3ov70",
         "macro_checklist": DOC + "t.8zhs3x4gfoid"}

PHASES = ["Prepare", "Qualify", "Prove content", "Funnel", "Scale to $20K"]

# 20K - NEW "MACRO OBJECTIVES — KPI SCORECARD TO $20K", in order. The first unfinished one is where the business is.
MACROS = [
    {"n": "1", "short": "Tracking", "name": "Foundation + tracking", "phase": 0, "sop": _g("x6da0nqsbx1v"),
     "exit": "Account, Reel and Test IDs, links and Platform events reconcile; the live chain is verified."},
    {"n": "2", "short": "Positioning", "name": "ICP, Position, Brand Core and Reel Intelligence", "phase": 0, "sop": _g(),
     "exit": "ICP-01 + POS-01 + Brand Core locked, Reel Intelligence scored, the qualification assets for the Test design (now 3 ECs x 2 RVs = 6) approved."},
    {"n": "3", "short": "Qualify accounts", "name": "Account creation + qualification", "phase": 1, "sop": _g("37741elhvv84"),
     "exit": "Qualified accounts reach this month's OKR target (key result accounts_qualified; 3 only when no OKR is set), each with its Test design's valid equal-age Normal Reels (now 6), each with 100+ views (no reach floor), "
             "organic US ≥30% (owner override; playbook 40%), clean status and working tracking."},
    {"n": "3.5", "short": "Roles", "name": "Account roles + discovery handoff", "phase": 1, "sop": _g("p9gbgoek5eq8"),
     "exit": "Every account has a role (Tester until Stage A passes), a frozen baseline and a launch-ready brief."},
    {"n": "4", "short": "Stage A", "name": "Qualify content: Attention → USR", "phase": 2, "sop": _g("6y97ao9poyae"),
     "exit": "≥1 qualified EC (strong + its own US ≥30%; owner 2026-10-26), batch USR ≥30%, ≥3,000 combined reach (PVR recorded as evidence; it counts from Stage B)."},
    {"n": "5", "short": "Production", "name": "Production handoff + content engine", "phase": 2, "sop": _g("ui0bhyfdmphd"),
     "exit": "Winner live; fresh EC queue and one challenger scheduled."},
    {"n": "6", "short": "Recheck", "name": "Recheck production content", "phase": 2, "sop": _g("6y97ao9poyae"),
     "exit": "Content floor holds: attention rules, USR ≥30%, PVR ≥2.5%."},
    {"n": "7", "short": "Link path", "name": "Link + destination path", "phase": 3, "sop": _g("2jpd6oya4645"),
     "exit": "Bio-link ≥30%, Platform card ≥90%, arrival ≥90%."},
    {"n": "8", "short": "Subscribers", "name": "Destination conversion", "phase": 3, "sop": _g("mgi4yeokuhrc"),
     "exit": "Subscriber CVR ≥12% and ≥400 subscribers per 1M views."},
    {"n": "9", "short": "Buyers", "name": "First PPV + repeat buyers", "phase": 3, "sop": _g("wbvu4r13hux3"),
     "exit": "First-buyer ≥12%, repeat ≥30%, ≥48 first buyers per 1M views."},
    {"n": "10", "short": "Economics", "name": "30-day economics", "phase": 4, "sop": _g("kkw73uhvkpy1"),
     "exit": "Owned NET per 1M views calculated; margin and direct-cost limits pass."},
    {"n": "11", "short": "Capacity", "name": "$20K capacity calculation", "phase": 4, "sop": _g("w3vdhl9n584l"),
     "exit": "Required monthly views, Reels and production accounts calculated."},
    {"n": "12", "short": "Scale", "name": "Controlled scale to $20K", "phase": 4, "sop": _g("rnztrp6az9x8"),
     "exit": "One full month ≥$20K Platform NET; the next on pace with margin intact."},
]

# Test stage -> index into MACROS.
# Owner rule 2026-10-14: Macro 3 is done once at least three accounts are qualified. Accounts move on their own: one that
# qualifies early goes to 3.5 / Stage A / Production while others still qualify; the business Macro then follows the
# qualified accounts, and accounts still qualifying (or failed) no longer hold the business back.
QUALIFIED_NEEDED = 3  # fallback only: the target is this month's OKR (owner 2026-10-20)


def _qualified_needed() -> int:
    """Qualified accounts needed = the OKR key result accounts_qualified this month (core/portfolio_engine.okr_target)."""
    try:
        try:
            from . import portfolio_engine as PE
        except ImportError:
            import portfolio_engine as PE
        return int(PE.okr_target()["target"]) or QUALIFIED_NEEDED
    except Exception:
        return QUALIFIED_NEEDED
STAGE_MACRO = {"account_qualification": 2, "stage_a": 4, "usr_repair": 4, "pvr_repair": 4, "stage_b": 5, "c1": 5,
               "c2": 5, "production": 5, "funnel_path": 7, "destination_conversion": 8, "buyer_conversion": 9}

# The Iterative OFM board: one lane per stage family, with the stage's tick-one rules (Iterative OFM / 20K - NEW).
LANES = [
    {"id": "qual", "title": "Qualification", "macro": "Macro 3", "stages": ["account_qualification"], "sop": _g("37741elhvv84"),
     "empty": "New accounts start here.", "rules": [
         "Test design (Settings, owner 2026-10-18): 3 distinct source ECs × 2 RVs = 6 unboosted Normal Reels; one approved master per EC, two RV edits on one declared axis.",
         "Read and decide 48 h after the LAST Reel is posted (6 Reels take ~2 days): all 6 Reels, each with 100+ views (under 100 = LOW_VIEWS, not counted; no reach floor, owner 2026-10-26).",
         "Qualify at reach-weighted organic US ≥30% (owner rule), clean Account Status, tracking working. No attention or PVR gates here.",
         "V1 under target → one matched V2 retest of the same design (6 Normal Reels, one US package: Outfit / Background / Presentation) with its own 48 h clock; after that the owner decides.",
         "Insufficient evidence stays inconclusive: never demand more sources or retire an account automatically."]},
    {"id": "a", "title": "Stage A", "macro": "Macro 4", "stages": ["stage_a"], "sop": _g("6y97ao9poyae"),
     "empty": "Opens once an account qualifies.", "rules": [
         "Test design (Settings): 3 ECs × 2 RVs = 6 unboosted Reels in one Vertical × Format; direct copies of 3 market sources.",
         "RV passes: Views ≥1.5× the frozen baseline (the account's Qualification Reels), skip ≤40%, reached ÷ views ≤ the account's frozen baseline reached ÷ views (baseline reach median ÷ views median; signed by Vincent 2026-10-25).",
         "Strong EC: at least 1 of its 2 RVs passes (owner 2026-10-18; Test design setting). Qualified EC: strong + EC USR ≥30% (PVR is evidence only until Stage B, owner 2026-10-26).",
         "PASS: 2 of the 3 ECs qualify, batch USR ≥30%, ≥3,000 combined reach → Production. PVR never blocks Stage A.",
         "Most Reels miss attention → next vertical. USR <30% → USR repair. PVR (2.5%) and the funnel KPIs apply from Stage B (owner 2026-10-26)."]},
    {"id": "repair", "title": "Repairs", "macro": "Macro 4", "stages": ["usr_repair", "pvr_repair"], "sop": _g("qm3ntt7plc30"),
     "empty": "Only when attention passes but USR misses. No PVR repairs (Vincent 2026-10-28).", "rules": [
         "One USR package per failed Test, with its own Test ID; each repair is the Test design's 3 × 2 = 6 Reels; cap 12 Reels per candidate.",
         "USR package: Outfit, Background and Presentation only (owner); language, music and CTA stay as in the source Reel.",
         "No PVR repair (Vincent 2026-10-28): PVR is a read metric and the Stage B gate (2.5%); a PVR miss = the lesson + the next source.",
         "Still under after the USR repair → park the candidate and try another vertical.",
         "POS-02: 2 distinct verticals pass attention + organic US ≥30%, ≥3,000 reach at equal age, both PVR <2.5% → Positioning review (Strategist drafts, Vincent decides)."]},
    {"id": "prod", "title": "Production + optimize", "macro": "Macro 5", "stages": ["production", "stage_b", "c1", "c2"],
     "sop": _g("ui0bhyfdmphd"), "empty": "Starts after a Stage A pass.", "rules": [
         "Keep the winner live; publish fresh ECs (70% reference-led, 20% remix, 10% original).",
         "New story = new EC/RV1. Same story with a new Hook = RV2.",
         "C1: one Hook or treatment, ≥3 matched pairs, ≥20% uplift.",
         "C2: the same ECs in a new Format, median ≥ control (the Test design's 3 × 2 = 6 Reels).",
         "Max 3 active verticals per account; one challenger at a time."]},
    {"id": "funnel", "title": "Funnel", "macro": "Macros 7–9",
     "stages": ["funnel_path", "destination_conversion", "buyer_conversion"], "sop": _g("2jpd6oya4645"),
     "empty": "Link path, subscribers and buyers.", "rules": [
         "Bio-link ≥30% (200 profile visits); card ≥90% and arrival ≥90% (100 each); allow 72h.",
         "Subscribers ÷ Platform visits ≥12% and ≥400 per 1M views (500 visits + 250K views).",
         "First buyers ≥12% (400 subscribers, 7 days); repeat ≥30% (160 buyers, 14 days).",
         "Change one variable in the first failed step only."]},
]

ACTIONS = {"AWAIT_ACTUAL_PUBLICATION": "Waiting for results",
           "ASSIGN_TESTER_ROLE": "Qualified: set up Stage A (Macro 3.5)",
           "ENTER_MISSING_READINGS": "Enter the missing readings", "AWAIT_REACH": "Waiting for reach", "POST_MORE_OR_REVIEW_ACCOUNT": "Too few Reels with 100+ views: post more or review the account",
           "RECONNECT_OR_RETIRE": "Gone from Zernio: reconnect or retire",
           "DECIDE_SHORT_SAMPLE": "Short sample: your call",
           "RUN_US_SIGNAL_V2": "Run one US-signal V2", "RUN_US_SIGNAL_V2_OR_REPLACE": "Below target: one V2, or replace",
           "REPLACE_ACCOUNT": "Replace the account",
           "SELECT_OR_CREATE_TEST": "Create or bind a test", "CREATE_CAROUSEL_TEST": "Create a carousel test"}

EC_SOURCE_RULES = {
    "direct": ["Qualification and Stage A use 100% direct copy of a market source.",
               "Copy the full Hook → Situation, Trigger, Action, Question → Payoff; change only Scarlett, the outfit and the setting.",
               "Make the Test design's RVs per EC (now 2) as edits of one approved master on one declared axis (e.g. caption style)."],
    "fresh": ["Stage B / Production: fresh ECs, 70% reference-led, 20% coherent remix, 10% original.",
              "New story = new EC/RV1; same story with a new Hook = RV2. One Reel per fresh EC in daily production."],
}
FINISHED_REEL_REVIEW = [
    "Opening: the first moment shows a specific situation or question.",
    "Script: lines and reactions progress; Scarlett visibly notices a cue.",
    "Payoff: delivered clearly on first watch, with a reason to visit her profile.",
    "US signals: a US-looking outfit, a US background/setting and the presentation; language, music and CTA come from the source Reel.",
]


def _words(s) -> str:
    t = str(s or "").replace("_", " ").strip().lower()
    return t[:1].upper() + t[1:] if t else ""


def _action(s) -> str:
    return ACTIONS.get(str(s or ""), _words(s))


def _dt(v):
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _handle(label) -> str:
    s = str(label or "")
    at = s.find("@")
    if at >= 0:
        return s[at:].split()[0]
    return s.split("—")[-1].strip() or s


def _num(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _safe(fn, default):
    try:
        return fn()
    except Exception as exc:  # one failing source must not blank the whole page
        return {**default, "error": f"{type(exc).__name__}: {exc}"} if isinstance(default, dict) else default


def _sources() -> dict:
    import control_center as CC
    import board_data as BD
    control = _safe(CC.build, {})
    camps = _safe(BD.campaigns, {})

    def _ws():
        import reel_workspace as RW
        return RW.query_cards(view="active", page=1, limit=1)
    ws = _safe(_ws, {})
    return {"control": control, "camps": camps, "ws": ws}


def _metric(sb: dict, key: str):
    for m in (sb.get("metrics") or []):
        if m.get("key") == key:
            return _num(m.get("value"))
    return None


def _metric_target(sb: dict, key: str):
    for m in (sb.get("metrics") or []):
        if m.get("key") == key:
            return _num(m.get("target"))
    return None


def _reels(n: int) -> str:
    return f"{n} Reel" + ("" if n == 1 else "s")


def _q_target() -> float:
    """Macro 3 organic-US target: reel_schedule.QUALIFICATION_POLICY (owner override 30% since 2026-10-13)."""
    try:
        import reel_schedule as RS
        return float(RS.QUALIFICATION_POLICY["usr_target"])
    except Exception:
        return 30.0


def _read_of(test_id: str):
    """The test's structured qualification read (POST /api/qualification-read), scored by reel_schedule."""
    try:
        import state as S
        import reel_schedule as RS
        camp = S.get_campaign(test_id) or {}
        summary = RS.read_summary(camp)
        if summary is not None:
            summary["rows_detail"] = [dict(r) for r in (camp.get("qualification_read") or {}).get("rows") or []]
        return summary
    except Exception:
        return None


# ICP × Position: the playbook's rules for changing the parent pair (20K - NEW, Macro 2 + Operator Steps 7-8).
# The desire each Reel tests (its "desire" field): ICP-01's own, or one of the alternatives ICP-01's card lists.
DESIRES = {"icp": "ICP-01 · she chooses him", "fumble": "Prank / fumble", "joke": "Dirty joke / provocative line",
           "beauty": "Passive beauty", "choose_me": "“Would you choose me?”", "other": "Other desire"}

PARENT_RULES = {
    "keep": "Keep the pair after one Reel, EC, Attention or USR failure; repair the earliest failed variable. A three-day "
            "check may find missing data; it never authorizes an early pivot.",
    "refine": "Refine ICP-01 (same version) when the Adult market and Core desire stay the same and owned evidence only "
              "sharpens language, context details, triggers or objections.",
    "versions": ["POS-02 × ICP-01: the buyer stays, the remembered meaning changes.",
                 "POS-01 × ICP-02: the meaning stays; the right audience preferred another desire in 2 verticals (desire test).",
                 "POS-02 × ICP-02: both change.",
                 "Freeze the new pair before retesting; structural trait/voice/world changes need a linked Brand Core version. "
                 "Keep healthy accounts, the Face, old evidence and production winners; recheck Gates 1–2 and restart Gate 3. "
                 "Old PASS does not transfer."],
    "positioning": "Two distinct verticals each pass attention and organic US ≥30% with ≥3,000 reach at equal age "
                   "and still have PVR <2.5% (no PVR repair step, Vincent 2026-10-28); tracking and account checks pass.",
    "icp": "Owner rule 2026-10-14 (desire test): the ICP is who the content reaches and what they want. It shifts when the "
           "right audience is reached (organic US ≥30%) but responds to a different desire than ICP-01: in 2 distinct "
           "verticals, Reels on one of ICP-01's listed alternatives (prank/fumble, dirty joke, passive beauty, “would you choose "
           "me?”) beat the Reels built on ICP-01's triggers — ≥1.5× the reach per Reel and at least the same PVR, with ≥3 tagged "
           "Reels on each side. Low organic US is a distribution repair, not an ICP failure; subscribers, buyers and NET never "
           "change the ICP or the Position.",
    "economics": "≥2 mature 30-day POS-01 cohorts miss the owner's NET/1M and margin limits, with a stronger matched "
                 "challenger; funnel, offer, chat, price and delivery comparable.",
    "prompt": ("Check validity and maturity first. Calculate from raw data, then diagnose the earliest failed gate. Return "
               "status; exact failed KPI/rule and sample; supporting Test IDs; remaining repair budget; protected winner; "
               "KEEP / REPAIR / REVIEW recommendation; what stays fixed; and the next test/read. Separate observed evidence "
               "from explanations. Do not rewrite ICP, Position or Brand Core without my approval. Use the current 20K - NEW "
               "rules, not the source's older gate labels."),
}


TEST_FAMILIES = [("qual", "Qualification", ("account_qualification",)),
                 ("a", "Stage A vertical testing", ("stage_a", "usr_repair", "pvr_repair")),
                 ("prod", "Stage B / production verticals", ("stage_b", "production")),
                 ("c", "C1 / C2", ("c1", "c2"))]


def _testing_map(tests: list[dict]) -> list[dict]:
    """What is being tested right now, by stage (owner 2026-10-14): Qualification as Cluster × Format, Stage A and production
    by Cluster, C1/C2, and funnel tests as account → the step under test. In-progress tests only."""
    try:
        import state as S
    except Exception:
        return []
    lab = lambda o: (o.get("label") or o.get("name") or o.get("id") or "") if isinstance(o, dict) else str(o or "")
    groups: dict = {}
    funnel = []
    for t in tests:
        raw = S.get_campaign(t["id"]) or {}
        if raw.get("evidence_domain") == "funnel":
            step = ((raw.get("funnel_scope") or {}).get("changed_step") or "funnel step").replace("_", " ")
            funnel.append({"label": f"{t['handle']} — {step}", "tests": [t["id"]], "accounts": [t["handle"]]})
            continue
        fam = next((k for k, _l, stages in TEST_FAMILIES if t["stage"] in stages), None)
        if not fam:
            continue
        cluster, fmt = lab(raw.get("strategy_cluster")) or "Vertical not set", lab(raw.get("format"))
        key = (fam, cluster, fmt if fam == "qual" else "")
        g = groups.setdefault(key, {"label": cluster + (f" × {fmt}" if fam == "qual" and fmt else ""), "tests": [], "accounts": []})
        g["tests"].append(t["id"])
        g["accounts"].append(t["handle"])
    out = [{"key": k, "title": title, "items": [g for (fam, *_), g in groups.items() if fam == k]} for k, title, _s in TEST_FAMILIES]
    out.append({"key": "funnel", "title": "Funnel testing", "items": funnel})
    return [f for f in out if f["items"]]


def _lines(bs: dict) -> dict:
    """One line per active parent layer, shown under its ID (owner 2026-10-14: "so I know what was mine")."""
    try:
        import parent_cards as PC
        v = PC.view((bs.get("active_icp") or {}).get("id"), (bs.get("active_position") or {}).get("id"),
                    (bs.get("active_brand_core") or {}).get("id"))
        return {"icp": PC.one_liner(v["icp"]), "position": PC.one_liner(v["pos"]), "brand_core": PC.one_liner(v["bc"]),
                "status": {"icp": (v["icp"] or {}).get("status"), "position": (v["pos"] or {}).get("status"),
                           "brand_core": (v["bc"] or {}).get("status")}}
    except Exception:
        return {}


def _cards(icp_id, pos_id, bc_id=None):
    try:
        import parent_cards as PC
        return PC.view(icp_id, pos_id, bc_id)
    except Exception:
        return None


def parent_review(all_tests: list[dict], bs: dict, polaris: list[dict]) -> dict:
    """Where ICP and Position stand against the playbook's rules for changing them (20K - NEW, Macro 2 + Operator
    Steps 7-8). Each layer gets a status (too early / working / watch / change allowed), the requirement that would
    unlock a new version with its progress, and the KPI signals so far with how many times each failed. Child failures
    (one Reel, EC, Attention, USR, account) never count against the parent pair."""
    norm = lambda g: str(g or "").upper().replace(" ", "_")
    # A manual planning label must not erase already-published/scored evidence.
    live = [t for t in all_tests if t["phase"] not in {"planned", "ready"} or
            t.get("first_published_at") or norm(t.get("gate_status")) in {"PASS", "BELOW_TARGET", "FAIL"}]
    later = ("stage_a", "usr_repair", "pvr_repair", "stage_b", "c1", "c2", "production")

    # Signals: every scored KPI so far, how often it passed or failed, and which layer it can ever count against.
    def tally(rows, failed, passed, latest):
        return {"fails": sum(1 for t in rows if failed(t)), "passes": sum(1 for t in rows if passed(t)),
                "latest": latest(rows), "tests": [t["id"] for t in rows if failed(t)]}
    q = [t for t in live if t["stage"] == "account_qualification"]
    q_done = lambda t: (t.get("read") or {}).get("rows_scored", 0) >= ((t.get("read") or {}).get("sample_size") or 9)
    sa = [t for t in live if t["stage"] in later]
    nxt = lambda t: str(t.get("next_action") or "").upper()
    # v223 (Vincent 2026-10-28 21:46 ICT): POS-02 counts the PVR-gated reads (Stage B and later) whose first failed KPI is PVR; no PVR repair step.
    PVR_FIRST = {"RUN_PVR_REPAIR", "PVR_MISS", "PROD_PVR_MISS", "PARK_CANDIDATE", "OWNER_REVIEW_REQUIRED"}
    gated = lambda t: t.get("pvr_target") is not None and t.get("pvr") is not None and norm(t.get("gate_status")) in (
        "PASS", "BELOW_TARGET", "FAIL", "OWNER_REVIEW_REQUIRED")
    pvr_miss = lambda t: (gated(t) and t["pvr"] < 2.5 and nxt(t) in PVR_FIRST and t.get("usr") is not None and t["usr"] >= 30
                          and (t.get("combined_reach") or 0) >= 3000)
    subs = next((x.get("value") for x in polaris if x.get("key") == "subs_per_1m"), None)
    buyers = next((x.get("value") for x in polaris if x.get("key") == "first_buyers_per_1m"), None)
    signals = [
        {"key": "q_usr", "label": "Organic US at qualification (≥30%)", "counts_against": "account",
         **tally(q, lambda t: q_done(t) and t.get("usr") is not None and t["usr"] < (t.get("usr_target") or 30),
                 lambda t: norm(t.get("gate_status")) == "PASS", lambda rows: next((t["usr"] for t in rows if t.get("usr") is not None), None)),
         "note": "Account level: V2 or replace the account. Never a reason to change ICP or Position."},
        {"key": "attention", "label": "Attention (Stage A: 2 of 3 ECs; strong EC = 1 of 2 RVs)", "counts_against": "test",
         **tally(sa, lambda t: nxt(t) in ("RUN_NEW_STAGE_A_TEST", "RERUN_INVALID_ATTENTION_WINDOW"),
                 lambda t: norm(t.get("evidence_result")) in ("A_PASS", "B_PASS"), lambda rows: None),
         "note": "Child failure: new ECs in the same Vertical × Format."},
        {"key": "usr", "label": "Organic US / USR (Stage A and later, ≥30%)", "counts_against": "test",
         **tally(sa, lambda t: nxt(t) == "RUN_USR_REPAIR" or (t["stage"] == "usr_repair" and norm(t.get("gate_status")) in ("BELOW_TARGET", "FAIL")),
                 lambda t: t.get("usr") is not None and t["usr"] >= 30, lambda rows: next((t["usr"] for t in rows if t.get("usr") is not None), None)),
         "note": "A distribution repair (Outfit, Background, Presentation); never an ICP vote on its own."},
        {"key": "pvr", "label": "PVR on PVR-gated reads (Stage B and later, <2.5%)", "counts_against": "position",
         **tally(sa, pvr_miss, lambda t: gated(t) and t["pvr"] >= 2.5, lambda rows: next((t["pvr"] for t in rows if t.get("pvr") is not None), None)),
         "note": "No PVR repair (Vincent 2026-10-28). Counts toward POS-02 per distinct vertical: attention + organic US ≥30% passed, ≥3,000 reach, PVR <2.5%."},
        {"key": "subs", "label": "Subscribers per 1M views (≥400)", "counts_against": "business", "fails": 0, "passes": 0,
         "latest": subs, "tests": [], "note": "Selling metric (Polaris): tracked for the business, never used to change the ICP or Position."},
        {"key": "buyers", "label": "First buyers per 1M views (≥48)", "counts_against": "business", "fails": 0, "passes": 0,
         "latest": buyers, "tests": [], "note": "Selling metric (Polaris): tracked for the business, never used to change the ICP or Position."},
    ]

    # Position: one ladder per Strategy Cluster that reached Stage A.
    clusters: dict = {}
    for t in sa:
        c = clusters.setdefault(t.get("cluster") or "Vertical not set", {"cluster": t.get("cluster") or "Vertical not set", "tests": [],
                                                                         "a_pass": False, "pvr_read": None, "usr_repair": None,
                                                                         "usr_ok": False, "step": "Stage A running"})
        c["tests"].append(t["id"])
        if norm(t.get("evidence_result")) in ("A_PASS", "B_PASS") or t["stage"] == "production":
            c["a_pass"] = True
        if t.get("pvr_target") is not None:   # v223 (Vincent 2026-10-28 21:46 ICT): latest PVR-gated read per Cluster (a later 2.5%+ read clears it)
            when = t.get("decide_at") or t.get("last_published_at") or t.get("start") or ""
            if when >= c.get("_pvr_at", ""):
                c["_pvr_at"] = when
                c["pvr_read"] = ("failed" if pvr_miss(t) else "passed" if gated(t) and t["pvr"] >= 2.5 else
                                 "running" if not gated(t) else c["pvr_read"])
        if t["stage"] == "usr_repair":
            done = norm(t.get("gate_status")) in ("PASS", "BELOW_TARGET", "FAIL")
            c["usr_repair"] = ("failed" if done and t.get("usr") is not None and t["usr"] < 30 else "passed" if done else "running")
        if t["stage"] in ("stage_a", "usr_repair", "pvr_repair") and t.get("usr") is not None and t["usr"] >= 30:
            c["usr_ok"] = True
    for c in clusters.values():
        c.pop("_pvr_at", None)
        c["step"] = ("PVR <2.5% on its latest Stage B+ read (attention + organic US ≥30%, ≥3,000 reach): counts toward POS-02"
                     if c["pvr_read"] == "failed" else
                     "PVR ≥2.5% on its latest Stage B+ read: the Position works here" if c["pvr_read"] == "passed" else
                     "PVR-gated read running" if c["pvr_read"] == "running" else
                     "Passed Stage A: PVR is read from Stage B" if c["a_pass"] else "In Stage A")
    pos_fail = [c for c in clusters.values() if c["pvr_read"] == "failed"]
    pos_status = ("review" if len(pos_fail) >= 2 else
                  "working" if any(c["pvr_read"] == "passed" for c in clusters.values()) or (
                      not pos_fail and any(c["a_pass"] for c in clusters.values())) else
                  "watch" if pos_fail or any(c["pvr_read"] == "running" for c in clusters.values()) else "too_early")
    pos_note = {"review": "Two distinct verticals pass attention + organic US ≥30% with ≥3,000 reach and stay under PVR 2.5% "
                          "(no PVR repair): POS-02 may be started (Strategist drafts, Vincent decides).",
                "working": "A vertical passed Stage A or holds PVR ≥2.5% on this Position: keep it and add challengers.",
                "watch": f"{len(pos_fail)} of 2 verticals under PVR 2.5% on a passing read; a second one would open POS-02.",
                "too_early": "No Stage A read yet. Qualification results judge accounts, never the Position."}[pos_status]

    # ICP (owner rule: desire test). Per Stage A+ Cluster: is the right audience reached, and do Reels on ICP-01's desire hold
    # against the best alternative-desire Reels? Rows come from each test's entered Reels (read rows with a "desire" tag).
    def _desire_read(c):
        rows = [r for t in sa if (t.get("cluster") or "Vertical not set") == c["cluster"]
                for r in ((t.get("read") or {}).get("rows_detail") or []) if r.get("status") != "removed" and _num(r.get("reach"))]
        us = [r for r in rows if _num(r.get("us_pct")) is not None]
        usr = round(sum(_num(r["reach"]) * _num(r["us_pct"]) for r in us) / sum(_num(r["reach"]) for r in us), 1) if us else None
        def side(rs):
            reach = sum(_num(r["reach"]) for r in rs)
            pv = [r for r in rs if _num(r.get("profile_visits")) is not None]
            return {"n": len(rs), "reach_per_reel": round(reach / len(rs)) if rs else None,
                    "pvr": round(sum(_num(r["profile_visits"]) for r in pv) / sum(_num(r["reach"]) for r in pv) * 100, 2) if pv else None}
        icp = side([r for r in rows if r.get("desire") == "icp"])
        alts = {k: side([r for r in rows if r.get("desire") == k]) for k in DESIRES if k != "icp"}
        best_k = max((k for k in alts if alts[k]["n"]), key=lambda k: (alts[k]["n"] >= 3, alts[k]["reach_per_reel"] or 0), default=None)
        alt = alts.get(best_k) if best_k else None
        if usr is not None and usr < 30:
            verdict, text = "audience_off", f"Organic US {usr:g}%: fix distribution first (not an ICP vote)"
        elif not alt or icp["n"] < 3 or alt["n"] < 3:
            verdict, text = "not_enough", f"Needs ≥3 tagged Reels each side (ICP-01: {icp['n']}, best alternative: {alt['n'] if alt else 0})"
        else:
            wins = (alt["reach_per_reel"] or 0) >= 1.5 * (icp["reach_per_reel"] or 0) and (
                alt["pvr"] is None or icp["pvr"] is None or alt["pvr"] >= icp["pvr"])
            verdict = "alt_wins" if wins else "icp_holds"
            text = (f"{DESIRES[best_k]} beats ICP-01: {alt['reach_per_reel']:,} vs {icp['reach_per_reel']:,} reach per Reel"
                    + (f", PVR {alt['pvr']:g}% vs {icp['pvr']:g}%" if alt["pvr"] is not None and icp["pvr"] is not None else "")
                    if wins else f"ICP-01 holds: {icp['reach_per_reel']:,} vs {alt['reach_per_reel']:,} reach per Reel ({DESIRES[best_k]})")
        return verdict, text
    icp_rows, icp_fail, icp_hold = [], [], []
    for c in clusters.values():
        verdict, text = _desire_read(c)
        icp_rows.append({"cluster": c["cluster"], "tests": c["tests"], "step": text})
        if verdict == "alt_wins":
            icp_fail.append(c)
        elif verdict == "icp_holds":
            icp_hold.append(c)
    icp_status = ("review" if len(icp_fail) >= 2 else "watch" if icp_fail else "working" if icp_hold else "too_early")
    icp_note = {"review": "In two distinct verticals the right audience preferred another desire over ICP-01's: a new ICP may be started.",
                "working": "With the right audience reached, Reels on ICP-01's desire hold against the alternatives: the ICP holds.",
                "watch": "One vertical's audience preferred another desire over ICP-01's; a second vertical would open an ICP change.",
                "too_early": "No desire read yet: Stage A Reels tagged ICP-01 vs an alternative desire (≥3 each) decide it. "
                             "Qualification and organic US never do."}[icp_status]

    requirements = [
        {"layer": "position", "title": "Change the Position (POS-02)", "need": "The right audience is reached but doesn't want more of her: "
         "PVR <2.5% at equal age with ≥3,000 reach in 2 distinct verticals, each with passing attention and organic US ≥30% "
         "(no PVR repair step, Vincent 2026-10-28); tracking and account checks pass.",
         "progress": len(pos_fail), "needed": 2, "unit": "verticals under PVR 2.5% on a passing Stage B+ read",
         "ready": pos_status == "review", "ladder": list(clusters.values())},
        {"layer": "icp", "title": "Change the ICP (ICP-02)", "need": PARENT_RULES["icp"],
         "progress": len(icp_fail), "needed": 2, "unit": "verticals where the right audience preferred another desire",
         "ready": icp_status == "review", "ladder": icp_rows},
        {"layer": "economics", "title": "Retire the Position on economics", "need": "≥2 mature 30-day cohorts miss your NET/1M and margin limits, "
         "with a stronger matched challenger.", "progress": 0, "needed": 2, "unit": "mature 30-day cohorts missing your NET/1M and margin",
         "ready": False, "ladder": []},
    ]
    pos_ok = pos_status == "review" or requirements[2]["ready"]
    icp_ok = requirements[1]["ready"]
    ready = [r for r in requirements if r["ready"]]
    child = sum(x["fails"] for x in signals if x["counts_against"] in ("account", "test"))
    return {
        "pair": {"icp": (bs.get("active_icp") or {}).get("id"), "position": (bs.get("active_position") or {}).get("id"),
                 "brand_core": (bs.get("active_brand_core") or {}).get("id")},
        "verdict": "REVIEW" if ready else "KEEP",
        "headline": (f"{ready[0]['title']} is open: start the new version below, or keep the pair" if ready
                     else "Keep ICP and Position: repair the earliest failed variable"),
        "why": (f"{child} account/test-level failure{'s' if child != 1 else ''} so far: those are repairs, not reasons to change the pair."
                if child and not ready else PARENT_RULES["keep"] if not ready else
                "Opening a change is permission to try a new version, not proof; you freeze it before any retest."),
        "position": {"status": pos_status, "note": pos_note}, "icp": {"status": icp_status, "note": icp_note},
        "requirements": requirements, "signals": signals,
        "triggers": [{"key": r["layer"], "title": r["title"], "rule": r["need"], "progress": r["progress"], "needed": r["needed"],
                      "ready": r["ready"], "state": f"{r['progress']} of {r['needed']} {r['unit']}"} for r in requirements],
        "unlocked": {"POS": pos_ok, "ICP": icp_ok, "BOTH": pos_ok and icp_ok},
        "drafts": [d for d in bs.get("parent_drafts") or [] if d.get("status") == "draft"],
        "cards": _cards((bs.get("active_icp") or {}).get("id"), (bs.get("active_position") or {}).get("id"),
                        (bs.get("active_brand_core") or {}).get("id")),
        "lines": _lines(bs),
        "history": list(reversed(bs.get("parent_history") or []))[:5],
        "refinements": list(reversed(bs.get("parent_refinements") or []))[:5],
        "rules": PARENT_RULES,
    }


def _bridge_window(c: dict, start, end, now: datetime):
    """The account's bridge page activity inside this test's window: from its first publish (or declared start) to its
    final read (or today while it runs). None when the account has no bridge page or stats are not connected."""
    try:
        import bridge_admin as BA
        pid = c.get("profile_id")
        if not pid or not BA.pages_by_account().get(pid):
            return None
        s = str(start or c.get("start") or "")[:10]
        if not s:
            return None
        e = min(str(end or "")[:10] or now.date().isoformat(), now.date().isoformat())
        return BA.account_stats(pid, s, max(e, s))
    except Exception:
        return None


def _phase(c: dict, entered, first_published) -> dict:
    """In progress / Planned / Failed (owner 2026-10-14). Failed: the owner marked the test failed (with a reason) or
    discarded its account. Planned: nothing of it is published yet. Only in-progress tests reach Today."""
    try:
        import state as S
        import funnels as F
        raw = S.get_campaign(c.get("id")) or {}
        import test_workflow as WF
        states = [x.get("state") for x in ((entered or {}).get("row_needs") or [])]
        flow = WF.workflow(raw, first_published, states)
        if flow["phase"] == "failed":
            return flow
        prof = F.profile(raw.get("profile_id") or c.get("profile_id")) or {}
        if prof.get("discarded") or prof.get("archived"):
            d = prof.get("discarded") or {}
            return {**flow, "phase": "failed", "reason": "Account discarded" + (f": {d['reason']}" if d.get("reason") else ""),
                    "at": d.get("at") or prof.get("updated"), "source": "manual"}
        return flow
    except Exception:
        pass
    states = [x.get("state") for x in ((entered or {}).get("row_needs") or [])]
    if not first_published and (not states or all(st == "planned" for st in states)):
        return {"phase": "planned", "reason": None, "at": None}
    return {"phase": "in_progress", "reason": None, "at": None}


def _declared(c: dict, key: str):
    """A test's declared vertical or Format label (from its own record)."""
    v = c.get(key)
    if v is None:
        try:
            import state as S
            v = (S.get_campaign(c.get("id")) or {}).get(key)
        except Exception:
            v = None
    if isinstance(v, dict):
        v = v.get("label") or v.get("name") or v.get("id")
    return (str(v).strip() or None) if v else None


def _failure_scope(test_id):
    import state as S
    failed = (S.get_campaign(test_id) or {}).get("failed")
    return failed.get("scope") if isinstance(failed, dict) else None


_CARD_PUBS: dict = {"key": None, "rows": {}}


def _card_publications(test_id) -> list[dict]:
    """v164: actual publication times linked on the EC cards (variants[].publication_sync written by the Zernio sync).
    Same times as the post queue; readable on the connector's read path, where state/reel_posts.json is not."""
    f = ROOT / "state" / "episode_cards.json"
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size)
        if _CARD_PUBS["key"] != key:
            rows: dict = {}
            for c in (json.loads(f.read_text(encoding="utf-8")) or {}).get("cards") or []:
                if not isinstance(c, dict):
                    continue
                for v in c.get("variants") or []:
                    ps = v.get("publication_sync") if isinstance(v, dict) else None
                    if (isinstance(ps, dict) and ps.get("test_id") and ps.get("published_at")
                            and ps.get("status") in ("linked", "published")):
                        rows.setdefault(ps["test_id"], []).append({
                            "ec_id": c.get("id"), "rv_id": v.get("id"), "status": "published",
                            "published_at": ps["published_at"], "post_url": ps.get("url"), "test_id": ps["test_id"]})
            _CARD_PUBS.update(key=key, rows=rows)
    except (OSError, ValueError, AttributeError):
        return []
    return list(_CARD_PUBS["rows"].get(test_id) or [])


def _queue_published(test_id) -> list[dict]:
    """v163 (owner 2026-10-25): this Test's Reels confirmed live in the post queue (state/reel_posts.json; published_at
    is Zernio's actual publication time), one per RV, earliest first. The clock for a Test with no scheduled ledger.
    v164: plus the same times linked on the EC cards (the read path cannot open reel_posts.json)."""
    try:
        posts = json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or []
    except (OSError, ValueError, AttributeError):
        posts = []
    posts = list(posts) + _card_publications(test_id)
    by_rv: dict = {}
    for p in posts:
        if p.get("kind") == "bonus" or p.get("status") != "published" or not p.get("published_at"):
            continue
        if test_id not in (p.get("test_id"), p.get("requested_test_id")):
            continue
        key = p.get("rv_id") or p.get("request_id")
        if key not in by_rv or _dt(p["published_at"]) < _dt(by_rv[key]["published_at"]):
            by_rv[key] = {"ec": p.get("ec_id"), "rv": p.get("rv_id"), "scheduled_for": p.get("scheduled_for"),
                          "published_at": p.get("published_at"), "post_url": p.get("post_url")}
    return sorted((r for r in by_rv.values() if _dt(r["published_at"])), key=lambda r: _dt(r["published_at"]))


def _test_row(c: dict, acct: dict, now: datetime) -> dict:
    trk = c.get("scheduled_tracking") or {}
    sb = acct.get("scoreboard") or {}
    sample = sb.get("sample") or {}
    stage = c.get("ofm_stage") or ""
    q = stage == "account_qualification"
    entered = _read_of(c.get("id"))  # the Reels entered for this test (any stage)
    read = entered if q else None     # qualification scores straight from it; later stages go through their evaluator
    if read:  # a structured read replaces the scheduled-post ledger for this test's numbers and clock
        trk = {**trk, "published": read["rows_with_reach"], "total": read["sample_size"],
               "first_published_at": read["first_published_at"], "posts": []}
    queue = []
    if not trk.get("first_published_at") and not (entered or {}).get("first_published_at"):
        queue = _queue_published(c.get("id"))   # v163: no ledger and no read rows -> the post queue's actual publication
        if queue:
            trk = {**trk, "first_published_at": queue[0]["published_at"], "published": len(queue),
                   "total": trk.get("total") or sample.get("reels_required") or TD.reels(c),
                   "posts": trk.get("posts") or queue, "clock_source": "actual publication (Zernio, post queue / EC cards)"}
    qrows = [r for r in (((c.get("qualification_read") or {}).get("rows")) or (entered or {}).get("rows_detail") or [])
             if isinstance(r, dict)]   # v179b: the snapshot's campaign list carries no read rows; the read does
    first = _dt(trk.get("first_published_at") or (entered or {}).get("first_published_at"))
    # Owner 2026-10-19: the decision is due 72 h after the LAST Reel of the sample is posted (6 Reels take ~2 days to post);
    # until every Reel is up, the last post is expected on Day 2.
    pubs = [_dt(r.get("published_at")) for r in qrows if r.get("status") != "removed" and r.get("published_at")]
    pubs = [x for x in pubs if x] or [x for x in (_dt(r["published_at"]) for r in queue) if x]
    want = trk.get("total") or sample.get("reels_required") or TD.reels(c)
    last = max(pubs) if pubs else None
    if first and (not last or len(pubs) < (want or 0)):
        last = max(last or first, first + timedelta(days=1))
    try:   # v179: 48 h for every test, 72 h for Production (reel_schedule.read_age_for)
        import reel_schedule as _RS
        read_h = int(_RS.read_age_for(c))
    except Exception:
        read_h = 48
    decide = (last + timedelta(hours=read_h)) if last else None
    posts = trk.get("posts") or []
    due = sorted(p.get("scheduled_for") for p in posts if p.get("scheduled_for"))
    # v166 (owner 2026-10-25, testing-flow): Stage A and later read each RV at its own 72 h mark (equal-age read vs the
    # 72 h baseline); the Test is decided 72 h after the last Reel. read_v1_at = the first RV's read.
    rv_reads = [{"ec": p.get("ec"), "rv": p.get("rv"), "published_at": p.get("published_at"),
                 "read_at": (_dt(p["published_at"]) + timedelta(hours=read_h)).isoformat()}
                for p in (posts or queue or [{"ec": r.get("ec_id"), "rv": r.get("rv_id"), "published_at": r.get("published_at")}
                                             for r in qrows if r.get("status") != "removed"])
                if p.get("published_at") and _dt(p.get("published_at"))]
    rv_reads.sort(key=lambda r: r["read_at"])
    sched = c.get("qualification_schedule") or {}
    return {
        "id": c.get("id"), "name": c.get("name"), "account": c.get("profile_label"), "handle": _handle(c.get("profile_label")),
        "profile_id": c.get("profile_id"), "stage": stage, "evidence_domain": c.get("evidence_domain") or "reel", "lane": next((L["id"] for L in LANES if stage in L["stages"]), None),
        "gate_status": c.get("gate_status"), "evidence_result": c.get("evidence_result"),
        **({"failure_scope": _failure_scope(c.get("id"))} if OW.enabled() else {}),
        "gate_reason": c.get("gate_reason"), "gate_missing": c.get("gate_missing") or [],
        "validation": c.get("validation") or {},
        "next_action": c.get("next_action"), "next_action_label": _action(c.get("next_action")),
        # Stage A and later: the test's own Cluster x Format (each declares one); qualification keeps the account's.
        "cluster": (None if q else _declared(c, "strategy_cluster")) or acct.get("cluster"),
        "format": (None if q else _declared(c, "format")) or acct.get("format"),
        "role": acct.get("role"), "start": c.get("start"),
        "planned_start": c.get("planned_start") if "planned_start" in c else c.get("start"),
        "design": None if sched.get("standard_qualification_matrix", True) else sched.get("design"),
        "batch_id": trk.get("batch_id") or sched.get("batch_id"),
        "published": trk.get("published") if trk.get("total") else sample.get("reels"),
        "total": trk.get("total") or sample.get("reels_required") or TD.reels(c),   # the test's own design; legacy 9
        "first_due": due[0] if due else (trk.get("first_published_at") if not q else None),
        "first_published_at": trk.get("first_published_at") or (first.isoformat() if first else None),
        "last_published_at": max(pubs).isoformat() if pubs else None,
        "clock_source": trk.get("clock_source") or ("read rows" if read else "scheduled ledger" if trk.get("first_published_at") else None),
        "day": (int((now - first).total_seconds() // 86400) + 1) if first else None,
        "read_v1_at": (decide.isoformat() if decide else None) if q else ((first + timedelta(hours=read_h)).isoformat() if first else None),
        "decide_at": decide.isoformat() if decide else None,   # 48 h after the last Reel (Production 72 h; v179)
        **({} if q else {"rv_reads": rv_reads, "read_rule": f"each RV at its own {read_h} h mark; decision {read_h} h after the last Reel"}),
        "combined_reach": read["combined_reach"] if read else _num(sample.get("combined_reach")),
        "reach_target": (int(read["reach_floor"]) if read.get("reach_floor") is not None else None) if read else (None if q else 3000),
        "min_views": read.get("min_views") if read else (100 if q else None),
        "low_views": (read.get("low_views") or []) if read else [],
        # Stage A and later: the test's own Reels (its read), never the account's current scoreboard.
        "usr": read["usr"] if read else (entered["usr"] if entered and entered.get("usr") is not None else _metric(sb, "usr")),
        "usr_target": (read["usr_target"] if read else _metric_target(sb, "usr")) or (_q_target() if q else 30),
        "read": entered,
        **{("phase" if k == "phase" else "phase_" + k): v
           for k, v in _phase(c, entered, trk.get("first_published_at") or (entered or {}).get("first_published_at")).items()},
        "bridge": _bridge_window(c, trk.get("first_published_at") or (entered or {}).get("first_published_at"),
                                 (first + timedelta(days=6)).isoformat() if (q and first) else (c.get("end") or c.get("final_read_at")), now),
        "profile_visits": ((entered.get("totals") or {}).get("profile_visits") if entered else None),
        "link_clicks": ((entered.get("totals") or {}).get("link_clicks") if entered else None),
        "pvr": None if q else (entered["pvr"] if entered and entered.get("pvr") is not None else _metric(sb, "pvr")),
        "pvr_target": None if q or c.get("ofm_stage") in ("stage_a", "usr_repair") else 2.5,   # v180: PVR evidence only in Stage A
        "posts": [{"ec": p.get("ec"), "rv": p.get("rv"), "scheduled_for": p.get("scheduled_for"),
                   "published_at": p.get("published_at"), "post_url": p.get("post_url")} for p in posts],
    }


TASKS_FILE = ROOT / "state" / "marketing_tasks.json"


def _stored_tasks() -> list[dict]:
    """Owner/Codex tasks the data cannot derive (e.g. a verified dead link). Codex may add entries; done ones are kept."""
    try:
        data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{**t, "stored": True} for t in (data.get("tasks") or []) if not t.get("done_at")]


def set_task_done(task_id: str) -> dict:
    """Mark one stored task done (the dashboard's Done button). Derived tasks clear themselves when their data is fixed."""
    try:
        data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("no stored tasks")
    hit = next((t for t in data.get("tasks") or [] if t.get("id") == task_id), None)
    if not hit:
        raise ValueError(f"task {task_id} not found")
    hit["done_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tmp = TASKS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(TASKS_FILE)
    return hit


def _stage_a_of(profile_id) -> dict | None:
    """The account's declared Stage A (or repair) test that is not marked failed, if any (planned ones included)."""
    try:
        import state as S
        live = [c for c in S.get_campaigns() if c.get("profile_id") == profile_id and not c.get("failed") and not c.get("archived")
                and c.get("active", True) is not False and c.get("ofm_stage") in ("stage_a", "usr_repair", "pvr_repair")]
    except Exception:
        return None
    return sorted(live, key=lambda c: str(c.get("created") or ""))[-1] if live else None


def _goal_tasks() -> list[dict]:
    """Weekly KPIs / OKRs behind pace (core/goals.py; the cached week only, no provider calls): one Today task each
    (owner 2026-10-14: behind pace = a Today task + one Monday push)."""
    try:
        import goals as G
        v = G.cached_view()
    except Exception:
        return []
    if not v or not (v.get("week") or {}).get("current"):
        return []
    day, out = v["week"]["day"], []
    for r in v.get("output") or []:
        if r["metric"] == "carousels" and r.get("production"):
            production = r["production"]
            items = []
            for group in production["groups"]:
                shared = group["scope"] == "shared"
                items.append({"id": f"goal:carousel_assets:{group['id']}", "metric": "carousels",
                    "period": v["week"]["start"],
                    **({} if shared else {"profile_id": group["accounts"][0]}),
                    "title": (f"Prepare this week's shared set of {group['target']:g} carousel assets" if shared else
                              f"{group['handles'][0]}: prepare {group['target']:g} account-specific carousel assets"),
                    "detail": (f"Prepare {group['target']:g} unique carousel assets for " + ", ".join(group["handles"]) +
                               ". Reuse the shared set across these accounts." if shared else
                               f"Explicit account-specific exception: prepare {group['target']:g} unique assets for {group['handles'][0]}.") +
                              " Record the approved asset pack as completion evidence. Preparation does not record publication; distribute and log each account separately."})
            for account in r["accounts"]:
                if account["status"] == "behind" and account.get("enabled"):
                    scope = next((g["scope"] for g in production["groups"] if account["id"] in g["accounts"]), "shared")
                    items.append({"id": f"goal:carousels:{account['id']}", "profile_id": account["id"],
                        "metric": "carousels", "period": v["week"]["start"],
                        "title": f"{account['handle']}: distribute or log this week's carousel placements",
                        "detail": f"{account['actual']:g} of {account['target']:g} placements posted this week. " +
                                  ("Reuse this week's shared carousel assets." if scope == "shared" else "Use the explicit account-specific carousel assets.") +
                                  " Log only verified posts for this account. Prepared or shared assets do not complete publication."})
            if items:
                out.append({"id": "goal:carousels", "owner": "you", "kind": "goal", "target": "carousels",
                    "title": f"Carousels this week: {production['target']:g} unique assets to prepare; {r['actual']:g} of {r['target']:g} placements posted",
                    "planning_items": items,
                    "detail": "Preparation is tracked once per asset set; publication is tracked separately for each account."})
            continue
        if r["status"] == "behind" and not (r["metric"] == "stories" and _stories_hold()):   # v166 Stories hold
            late = [f"{a['handle']} {a['actual']}/{a['target']:g}" for a in r["accounts"] if a["status"] == "behind"]
            out.append({"id": f"goal:{r['metric']}", "owner": "you", "kind": "goal", "target": r["metric"],
                        "title": f"Behind this week: {r['label']} {r['actual']:g} of {r['target']:g}",
                        "planning_items": [{"id": f"goal:{r['metric']}:{a['id']}", "profile_id": a["id"],
                            "period": v["week"]["start"], "metric": r["metric"],
                            "title": (f"{a['handle']}: this week's Stories posted ({a['actual']:g} of {a['target']:g})" if r["metric"] == "stories"
                                      else f"{a['handle']}: prepare or log this week's {r['label']}"),
                            "detail": (f"{a['actual']:g} of {a['target']:g} Stories posted this week. The Producer makes the shared set"
                                       " (bridge job; Elle never makes Stories) and the Publisher posts it; Zernio sends count by themselves."
                                       if r["metric"] == "stories" else
                                       f"{a['actual']:g} of {a['target']:g} this week. Use the approved account cadence and content plan.")}
                            for a in r["accounts"] if a["status"] == "behind" and a.get("enabled")],
                        "detail": f"About {r['expected']:g} expected by day {day} of 7." + (f" Behind: {', '.join(late)}." if late else "")
                                  + (" Stories: posts across the active accounts (3 a day each) from ONE shared set of 21 unique Stories a week;"
                                     " the Producer makes it, the Publisher posts it (marketing_loops -> Stories)." if r["metric"] == "stories"
                                     else " Post, or log what went out outside Zernio (Today → This week).")})
    for k in v.get("key_results") or []:
        if k["status"] == "behind":
            flow = k["kind"] == "flow"
            out.append({"id": f"goal:kr:{k['id']}", "owner": "you", "kind": "goal", "target": k["metric"],
                        "title": f"Behind on a key result: {k['label']}" + (f" ({k['account_handle']})" if k.get("account_handle") else ""),
                        "detail": (f"{k['week_actual']} of {k['week_target']:g} this week, about {k['expected']:g} expected by now" if flow
                                   else f"{k['month_actual']} of {k['month_target']:g} this month") + f" · Objective: {k['objective']}."})
    return out


def _bio_link_unused(a: dict) -> dict | None:
    """Owner 2026-10-21: a published bridge page does not prove its link is in the Instagram bio. While the account needs
    its bio link (owner_workflow.bio_link_required) and its live page has had no visit from outside Vietnam in 30 days
    (the team's own checks come from VN), ask for the link in the bio. Stats unavailable: no task (never guess)."""
    try:
        from . import bridge_admin as BA
    except ImportError:
        import bridge_admin as BA
    try:
        live = [p for p in ((BA.pages_by_account() or {}).get(a["id"]) or []) if p.get("live") and p.get("addresses")]
        if not live:
            return None
        today = datetime.now(timezone.utc).date()
        stats = BA.account_stats(a["id"], (today - timedelta(days=30)).isoformat(), today.isoformat())
    except Exception:
        return None
    if not stats:
        return None
    real = sum(int(c.get("visits") or 0) for c in stats.get("countries") or [] if str(c.get("country") or "").upper() != "VN")
    if real > 0:
        return None
    address = "https://" + live[0]["addresses"][-1]
    return {"id": f"bio-link:{a['id']}", "owner": "you", "kind": "account", "target": a["id"],
            "title": f"Put the bridge link in {a['handle']}'s Instagram bio",
            "detail": (f"Its bridge page {address} is published, but it has had no visits from outside Vietnam in 30 days, so the "
                       "link is not in the Instagram bio yet (or nobody can see it). Paste it into the bio and add a Story link "
                       "sticker. This task ticks off by itself after the first real visit.")}


def _tasks(accounts: list[dict], tests: list[dict], now: datetime, all_tests: list[dict] | None = None) -> list[dict]:
    """The to-do list behind Today: who does what next. Derived tasks disappear once their data is fixed."""
    out = []
    fresh = []  # owner 2026-10-19: one fresh-account readiness task at a time
    for a in accounts:
        if OW.enabled() and OW.qualification_failed(a):
            continue
        if not a["route_ok"] and (not OW.enabled() or a.get("bio_link_required", OW.bio_link_required(a, tests))):
            issues = a["route_issues"]
            no_page = any("bio page" in i.lower() or "oopsie" in i.lower() for i in issues)
            no_link = any("stacked" in i.lower() for i in issues)
            if no_page and not no_link:
                links = ", ".join(f"“{x}”" for x in a["stacked_links"]) or "its Stacked link"
                title = f"Set up the bio link page for {a['handle']}"
                detail = (f"Its Stacked tracking link {links} is mapped. In Bridge links, create this account's page (Marketing "
                          f"account: {a['handle']}) with a link to it and publish: this task ticks off by itself. Then put the "
                          "page's address in the Instagram bio.")
            else:
                title = f"Create a Stacked tracking link for {a['handle']}"
                detail = ("Put it on this account's bio card, then map it here (" + "; ".join(issues)
                          + "). One link per account keeps each account's funnel separate.")
            out.append({"id": f"route:{a['id']}", "owner": "you", "kind": "account", "target": a["id"], "title": title, "detail": detail})
        elif a["route_ok"] and OW.enabled() and OW.bio_link_required(a, all_tests if all_tests is not None else tests):
            gap = _bio_link_unused(a)
            if gap:
                out.append(gap)
        setup = a.get("fresh_setup_summary") or {}
        if setup.get("enrolled") and not setup.get("qualification_ready"):
            cooldown = setup.get("cooldown") or {}
            readiness = (f" Recorded cooldown ends {cooldown['ready_at']}." if cooldown.get("ready_at")
                         else " Record the actual start and chosen 24-48 hour cooldown.")
            missing = "; ".join(setup.get("missing") or [])
            fresh.append({"id": f"fresh-setup:{a['id']}", "owner": "you", "kind": "account_setup", "target": a["id"],
                          "title": f"Fresh launch readiness for {a['handle']}", "_missing": len(setup.get("missing") or []),
                          "detail": "Qualification stays blocked until all launch prerequisites are ready." + readiness
                                    + (" Missing: " + missing if missing else "")})
        elif not a["test_id"] and (a.get("platform") or "instagram") == "instagram":   # v166: bonus channels are never tested
            out.append({"id": f"declare:{a['id']}", "owner": "codex", "kind": "account", "target": a["id"],
                        "title": f"Declare the qualification test for {a['handle']}",
                        "detail": "This account has no Test ID, so its readings have no card to move. Declare its Macro 3 test with "
                                  "POST /api/campaign (action create, stage_source account_master, its profile_id, Cluster × Format and "
                                  "" + _design_text() + "), then save its read with POST /api/qualification-read."})
    if fresh:
        first = min(fresh, key=lambda x: x["_missing"])
        others = [x["title"].replace("Fresh launch readiness for ", "") for x in fresh if x is not first]
        first.pop("_missing", None)
        if others:
            first["detail"] += f" Also prepared, one at a time after this one: {', '.join(others)}."
        out.append(first)
    stalled = {}
    for t in tests:
        if OW.enabled() and any(a["id"] == t.get("profile_id") and OW.qualification_failed(a) for a in accounts):
            continue
        if t["next_action"] == "RECONNECT_OR_RETIRE":
            if not any(s.get("target") in (t["id"], t.get("profile_id")) for s in _stored_tasks()):
                out.append({"id": f"reconnect:{t['id']}", "owner": "you", "kind": "account", "target": t["id"],
                            "title": f"Reconnect {t['handle']} in Zernio or retire it",
                            "detail": "Zernio no longer returns this account, so its Reels cannot be read. Reconnect it in Zernio, "
                                      "or retire the test (its history is kept)."})
            continue
        r = t.get("read")
        if r:  # the Reels entered for this test (any stage) drive its tasks
            q = t["stage"] == "account_qualification"
            ov = r.get("override") or {}
            nums = lambda ns: ", ".join(f"#{n}" for n in ns)
            if r["unmapped_readings"]:
                out.append({"id": f"match:{t['id']}", "owner": "codex", "kind": "test", "target": t["id"],
                            "title": f"Match {t['handle']}'s readings to their posts",
                            "detail": (f"{r['unmapped_readings']} owner readings are not tied to a post yet. Pair each reading with its "
                                       "Zernio post (publish order, views), then save the whole read with POST /api/qualification-read.")})
            if r.get("auto_missing") and ov.get("combined_reach") is None:
                late = [d["n"] for d in r["auto_missing"]]
                out.append({"id": f"reach:{t['id']}", "owner": "codex", "kind": "test", "target": t["id"],
                            "title": f"Zernio has no numbers for {_reels(len(late))} of {t['handle']}",
                            "detail": (f"Reels {nums(late)} were published over a day ago without views or reach. Run POST "
                                       f"/api/qualification-read/sync {{\"test_id\": \"{t['id']}\"}}; if Zernio still has nothing, check the "
                                       "Reel exists (mark it removed) or type its numbers in on the Tests page.")})
            if r["rows_absent"] and ov.get("usr") is None:
                out.append({"id": f"assign:{t['id']}", "owner": "codex", "kind": "test", "target": t["id"],
                            "title": f"Assign {_reels(r['rows_absent'])} to {t['handle']}'s test",
                            "detail": (f"The test reads {r['sample_size']} Reels and has {r['rows']}. Right after scheduling, pre-assign "
                                       "each Zernio post id with POST /api/qualification-read/assign (the skill test-reels-tracking).")})
            label = {"us_pct": "organic US", "profile_visits": "profile visits", "three_second_watch_pct": "3-second watch"}
            due = [{"n": d["n"], "fields": [f for f in d["fields"] if not (f == "us_pct" and ov.get("usr") is not None)]}
                   for d in r.get("due_manual") or []]
            due = [d for d in due if d["fields"]]
            if due and not r["unmapped_readings"] and not r["decision"]:  # after your call the stats are optional
                k = sum(len(d["fields"]) for d in due)
                out.append({"id": f"fill:{t['id']}", "owner": "you", "kind": "test", "target": t["id"],
                            "title": f"Fill {k} stat{'s' if k != 1 else ''} for {t['handle']}",
                            "detail": ("From Instagram Insights (each Reel is read at 48 hours): "
                                       + "; ".join(f"#{d['n']} {', '.join(label.get(f, f) for f in d['fields'])}" for d in due)
                                       + ". They're highlighted on the test's Reels.")})
            if r.get("ids_missing"):
                out.append({"id": f"ids:{t['id']}", "owner": "codex", "kind": "test", "target": t["id"],
                            "title": f"Set EC and RV ids on {_reels(len(r['ids_missing']))} of {t['handle']}",
                            "detail": (f"Reels {nums([d['n'] for d in r['ids_missing']])} need their Execution Concept and Reel variant ids "
                                       "(the stage scores each EC from its RVs, per the test's design). Send them with POST /api/qualification-read/row.")})
            if q and t["next_action"] == "DECIDE_SHORT_SAMPLE" and not r["decision"]:
                out.append({"id": f"decide:{t['id']}", "owner": "you", "kind": "test", "target": t["id"],
                            "title": f"Decide on {t['handle']}: {_reels(len(r['removed']))} removed from Instagram",
                            "detail": (f"{r['sample_size'] - len(r['removed'])} of {r['sample_size']} Reels are valid: organic US "
                                       + (f"{r['usr']:.1f}%" if r["usr"] is not None else "not scored")
                                       + f" against {r['usr_target']:g}% on {r['combined_reach']:,.0f} reach. Qualify on the short "
                                         "sample, run one US-signal V2, or replace (owner: incomplete data is inconclusive, never an automatic replacement). "
                                         "Codex records your call as the read's decision.")})
            if q and t["gate_status"] == "PASS":
                staged = _stage_a_of(t.get("profile_id"))
                if not staged:
                    out.append({"id": f"stage-a:{t['id']}", "owner": "you", "kind": "test", "target": t["id"],
                                "title": f"Set up Stage A for {t['handle']} (Macro 3.5)",
                                "detail": "Qualified" + (" by your decision" if r["decision"] else "")
                                          + ": choose its vertical (each Stage A account tests a different one). Codex then runs "
                                            f"python -m core.test_reels stage-a --account {t['handle']} --cluster \"<vertical>\" (baseline frozen "
                                            "from the qualification Reels, Tester role) and builds " + _design_text(stage="stage_a") + "."})
                elif not ((staged.get("qualification_read") or {}).get("rows")):
                    sc = staged.get("strategy_cluster") or {}
                    out.append({"id": f"batch:{staged['id']}", "owner": "codex", "kind": "test", "target": staged["id"],
                                "title": f"Build and pre-assign the Stage A batch for {t['handle']} ({staged['id']})",
                                "detail": f"Vertical {sc.get('label') if isinstance(sc, dict) else sc}: {_design_text(staged)}. Schedule them in "
                                          f"Zernio, then python -m core.test_reels assign --test {staged['id']} --post POST_ID:EC_ID:RV_ID for each, "
                                          "and tag each Reel's desire (icp or the alternative)."})
            elif q and str(t["gate_status"] or "").upper().replace("_", " ") == "BELOW TARGET" and not r["decision"]:
                out.append({"id": f"decide:{t['id']}", "owner": "you", "kind": "test", "target": t["id"],
                            "title": f"Decide on {t['handle']}: one US-signal V2, or replace",
                            "detail": f"Organic US {r['usr']:.1f}% against {r['usr_target']:g}% on {r['combined_reach']:,.0f} reach."})
            continue
        due = _dt(t["first_due"])
        if t["next_action"] == "RECONNECT_OR_RETIRE":
            continue  # its own stored task covers it; Zernio refuses the refresh for a dropped account
        if t["posts"] and not t["first_published_at"] and due and now - due > timedelta(hours=12) and t["batch_id"]:
            stalled.setdefault(t["batch_id"], []).append(t)
        elif t["stage"] == "account_qualification" and t["first_published_at"] and t["usr"] is None:
            out.append({"id": f"audience:{t['id']}", "owner": "you", "kind": "test", "target": t["id"],
                        "title": f"Enter organic US for {t['handle']}'s Reels",
                        "detail": "Audience geography is entered by hand from Instagram Insights (Zernio has views and engagement only). "
                                  "Record US reached and total reached per Reel in the test's read form."})
    for batch_id, group in stalled.items():
        out.append({"id": f"publication:{batch_id}", "owner": "codex", "kind": "test", "target": group[0]["id"],
                    "title": f"Read publication from Zernio for {sum(len(t['posts']) for t in group)} qualification posts",
                    "detail": (f'POST /api/reel-schedule/refresh {{"batch_id": "{batch_id}"}} records each post\'s actual publish time; '
                               "that starts every account's clock (decide 48 h after the last Reel).")})
    out += _lesson_tasks()
    return out + _stored_tasks()


def _lesson_tasks() -> list[dict]:
    """Owner 2026-10-19: every decided Test gets a takeaway (skill test-lesson-analysis), then vertical evidence."""
    try:
        camps = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        camps = camps if isinstance(camps, list) else camps.get("campaigns", [])
    except (OSError, ValueError):
        return []
    try:
        tl = json.loads((ROOT / "state" / "test_learnings.json").read_text(encoding="utf-8"))
        noted = {k for k, v in tl.items() if v} if isinstance(tl, dict) else set()  # {test_id: [notes]}
    except (OSError, ValueError, AttributeError):
        noted = set()
    out = []
    for c in camps:
        if not isinstance(c, dict) or c.get("archived") or c.get("evidence_domain") not in (None, "reel"):
            continue
        dec = ((c.get("qualification_read") or {}).get("decision") or {}).get("value")
        if (dec or c.get("failed")) and c.get("id") not in noted and not c.get("learned"):
            out.append({"id": f"lesson:{c['id']}", "owner": "codex", "kind": "test", "target": c["id"],
                        "title": f"Write the takeaway for {c.get('name') or c['id']}",
                        "detail": "Dot drafts it with the skill test-lesson-analysis (recompute USR, coverage, verdict); the owner "
                                  "approves before marketing_test_learning_note records it, then the vertical evidence is checked."})
    return out


def build(*, include_work_plan=True) -> dict:
    now = datetime.now(timezone.utc)
    src = _sources()
    control, camps, ws = src["control"], src["camps"], src["ws"]
    accts = control.get("accounts") or []
    bs = control.get("business_state") or {}
    by_test = {}
    for a in accts:
        for tid in [a.get("test_id")] + [t.get("id") for t in (a.get("tests") or [])]:
            if tid:
                by_test.setdefault(tid, a)
    active = [c for c in (camps.get("campaigns") or []) if c.get("active", True) is not False]
    all_tests = [_test_row(c, by_test.get(c.get("id")) or {}, now) for c in active]
    for t in all_tests:
        if t.get("next_action") == "ASSIGN_TESTER_ROLE" and _stage_a_of(t.get("profile_id")):
            t["next_action"], t["next_action_label"] = "STAGE_A_SET_UP", "Qualified: Stage A is set up"
    try:   # mk1127 (Vincent 2026-11-27 "Yes, fix all"): a Production Test names its work ticket (the HoleOS task_id the
        import production_autorelease as _AR   # Producer's bridge_draft_job needs); the connector's Test detail shows this row
        _tc = {}
        for t in all_tests:
            if t.get("stage") == "production":
                t["task_id"] = _AR.task_for_test(t["id"], _tc)
    except Exception:  # noqa: BLE001  the ticket is extra; the snapshot never depends on it
        pass
    # Today works from in-progress tests only; planned and failed ones stay on the Tests board under their filter.
    tests = [t for t in all_tests if t["phase"] == "in_progress"]
    phases = {k: sum(1 for t in all_tests if t["phase"] == k) for k in ("in_progress", "planned", "ready", "failed")}

    # Where am I: the first unfinished Macro across the active accounts.
    prep = bool((bs.get("active_icp") or {}).get("id") and (bs.get("active_position") or {}).get("id")
                and (bs.get("active_brand_core") or {}).get("id"))
    # Each account's own place, from its tests: failed tests drop out; a later-stage test wins; a qualification PASS
    # (numbers or the owner's call) means qualified, waiting for its role and Stage A (Macro 3.5).
    norm = lambda g: str(g or "").upper().replace(" ", "_")
    progress = []
    for a in accts:
        if (a.get("platform") or "instagram") != "instagram":   # v167 (Vincent 2026-10-25): Facebook / Snapchat repost only, never tested
            continue
        mine = [t for t in all_tests if t.get("profile_id") == a.get("id")]
        alive = [t for t in mine if t["phase"] != "failed"]
        later = [t for t in alive if t["stage"] != "account_qualification" and t["stage"] in STAGE_MACRO]
        quals = [t for t in alive if t["stage"] == "account_qualification"]
        row = {"id": a.get("id"), "handle": _handle(a.get("label")), "test_id": None, "macro": 2, "column": "qualifying",
               "label": "No test yet", "next": "Declare its qualification test"}
        if later:
            t = max(later, key=lambda x: STAGE_MACRO[x["stage"]])
            m = STAGE_MACRO[t["stage"]]
            a_pass = m == 4 and (norm(t.get("evidence_result")) == "A_PASS" or norm(t["gate_status"]) == "PASS")
            if a_pass:  # Stage A passed on this account: Production starts here (Macro 5), the M4 tick fills
                m = 5
            row.update(test_id=t["id"], macro=m, column="production" if m >= 5 else "stage_a",
                       label="Stage A passed" if a_pass else _words(t["stage"]),
                       next="Start Production on this account (Macro 5)" if a_pass else
                       (t["next_action_label"] or _words(t["next_action"]) or "—"))
        elif any(norm(t["gate_status"]) == "PASS" for t in quals):
            t = next(t for t in quals if norm(t["gate_status"]) == "PASS")
            row.update(test_id=t["id"], macro=3, column="qualified", label="Qualified" + (" (your call)" if (t.get("read") or {}).get("decision") else ""),
                       next="Set up Stage A with Codex (test_reels stage-a: baseline frozen from its qualification Reels), " + _design_text(stage="stage_a"))
        elif quals:
            t = quals[-1]
            row.update(test_id=t["id"], macro=2, column="qualifying", label=_words(t["phase"]) if t["phase"] != "in_progress" else "Qualifying",
                       next=t["next_action_label"] or "—")
        elif mine:
            t = mine[-1]
            row.update(test_id=t["id"], macro=None, column="failed", label="Failed", next=t.get("phase_reason") or "Marked failed")
        if OW.enabled():
            row = OW.progress(a, mine, row)
        progress.append(row)
    qualified = [r for r in progress if r["macro"] is not None and r["macro"] >= 3]
    cur = 1 if not prep else 2 if len(qualified) < _qualified_needed() else min(r["macro"] for r in qualified)
    # Partial ticks (owner 2026-10-14: "a fade tick like 1/3 accounts, 1/3 entered production"): how many accounts have
    # reached each account-level step, out of the three Macro 3 needs. M3 = qualified, M3.5 = Stage A set up,
    # M4 = Stage A passed, M5 = producing.
    reached = lambda m: sum(1 for r in progress if r["macro"] is not None and r["macro"] >= m)
    frac = {2: reached(3), 3: reached(4), 4: reached(5), 5: reached(5)}
    active_tests = {test["id"] for test in all_tests if test.get("phase") == "in_progress"}
    planned_tests = {test["id"] for test in all_tests if test.get("phase") in {"planned", "ready"}}
    running = {2: sum(row["column"] == "qualifying" and row["test_id"] in active_tests for row in progress),
               4: sum(row["column"] == "stage_a" and row["test_id"] in active_tests for row in progress)}
    preparing = {2: sum(row["column"] == "qualifying" and row["test_id"] in planned_tests for row in progress),
                 4: sum(row["column"] == "stage_a" and row["test_id"] in planned_tests for row in progress)}
    # Out of every active account (failed ones drop out), never fewer than the three Macro 3 needs: adding accounts
    # raises the count and the fill adjusts (owner 2026-10-14).
    of = max(sum(1 for r in progress if r["column"] not in ({"failed", "review"} if OW.enabled() else {"failed"})), _qualified_needed())
    journey = [{"n": m["n"], "short": m["short"], "name": m["name"], "phase": m["phase"],
                "state": "done" if i < cur else "current" if i == cur else "next",
                **({"progress": {"done": min(frac[i], of), "of": of, "needed": _qualified_needed() if i == 2 else None,
                                  "in_progress": running.get(i, 0), "preparing": preparing.get(i, 0),
                                  "label": "passed" if i == 4 else "qualified" if i == 2 else "reached"}} if i in frac else {})}
               for i, m in enumerate(MACROS)]
    qual = [t for t in tests if t["stage"] == "account_qualification"]
    # The stage passes only when every qualification test passes; any account still waiting keeps it at WAIT.
    gates = [str(t["gate_status"] or "WAIT").upper().replace(" ", "_") for t in qual]
    open_gates = [g for g in gates if g != "PASS"]
    stage_status = ((control.get("primary") or {}).get("status") or "SETUP" if not gates
                    else "PASS" if not open_gates
                    else "WAIT" if any(g not in ("BELOW_TARGET", "INVALID") for g in open_gates)
                    else open_gates[0])
    if cur == 2 and len(qualified) < _qualified_needed() and stage_status == "PASS":
        stage_status = "WAIT"  # every read test passes, but Macro 3 needs three qualified accounts
    macro = {**MACROS[cur], "index": cur, "phase_name": PHASES[MACROS[cur]["phase"]], "status": stage_status}

    # The one thing: the earliest stage step that needs a decision or a read. Tracking is Zernio's job (Codex reads the
    # stats; owner 2026-10-13), so account logins and publication sync are never the bottleneck here.
    def _not_tracking(x: dict) -> bool:
        text = " ".join(str(x.get(k) or "") for k in ("kind", "action", "label", "status", "headline")).lower()
        return "relogin" not in text and "login" not in text
    scored = [t for t in tests if str(t["gate_status"] or "").upper().replace("_", " ") in ("PASS", "BELOW TARGET", "INVALID")]
    undecided = [t for t in scored if not (t.get("read") or {}).get("decision")]  # scored by numbers, owner call pending
    decided = [t for t in scored if t not in undecided]
    waiting_q = [t for t in qual if t not in scored]
    lane_q = LANES[0]
    done_note = "; ".join(f"{t['handle']} {('qualified' if t['gate_status'] == 'PASS' else 'below target')}"
                          + (" (owner decision)" if (t.get("read") or {}).get("decision") else "") for t in decided)

    def _missing(t: dict) -> str:
        r = t.get("read")
        if t["next_action"] == "RECONNECT_OR_RETIRE":
            return "gone from Zernio: reconnect the account or retire the test"
        if not r:
            return "no read recorded yet"
        bits = []
        if r["missing_reach"] or r["rows_absent"]:
            bits.append(f"reach for {_reels(len(r['missing_reach']) + r['rows_absent'])}")
        if r["unmapped_readings"]:
            bits.append(f"{r['unmapped_readings']} readings to tie to posts")
        if r["missing_us"] or r["rows_absent"]:
            bits.append(f"organic US for {_reels(len(r['missing_us']) + r['rows_absent'])}")
        if r["removed"]:
            bits.append(f"{_reels(len(r['removed']))} removed from Instagram")
        if r.get("low_views"):
            bits.append(f"{_reels(len(r['low_views']))} under 100 views (LOW_VIEWS, not counted)")
        if not bits and r.get("reach_floor") is not None and r["combined_reach"] < r["reach_floor"]:
            bits.append(f"combined reach {r['combined_reach']:,.0f} of {r['reach_floor']:,.0f}")
        return ", ".join(bits) or "ready to score"
    if undecided:
        bottleneck = {"kind": "decision_ready", "status": "WAIT", "gate": "Final read", "sop": LINKS["ofm_doctor"],
                      "title": f"{len(undecided)} test{'s' if len(undecided) != 1 else ''} ready for your decision",
                      "why": "The declared sample is read. Record one evidence result and one next action per test; never extend the window.",
                      "steps": [f"{t['id']} · {t['handle']}: {t['gate_status']} → {t['next_action_label'] or 'choose the next action'}" for t in undecided]}
    elif cur >= 3:
        here = [r for r in progress if r["macro"] == cur]
        background = [r["handle"] for r in progress if r["column"] == "qualifying"]
        bottleneck = {"kind": "stage", "status": "WAIT", "gate": f"Macro {MACROS[cur]['n']}", "sop": MACROS[cur]["sop"],
                      "title": f"Macro {MACROS[cur]['n']}: {MACROS[cur]['name']}",
                      "why": (f"{len(qualified)} accounts qualified, so Macro 3 is done. Exit when: {MACROS[cur]['exit']}"
                              + (f" Still qualifying in the background: {', '.join(background)}." if background else "")),
                      "steps": [f"{r['handle']} ({r['test_id'] or 'no test'}): {r['next']}" for r in here]}
    elif waiting_q:
        target = next((t["usr_target"] for t in waiting_q if t.get("read")), None) or _q_target()
        bottleneck = {"kind": "qualification_read", "status": "WAIT", "gate": "Macro 3 · Qualification", "sop": lane_q["sop"],
                      "title": (f"{len(qualified)} of {_qualified_needed()} accounts qualified · {len(waiting_q)} "
                                f"still in qualification"),
                      "why": ((f"Done: {done_note}. " if done_note else "")
                              + f"Each account needs its test's Reels ({_design_text(stage='account_qualification')}) with 100+ views each (no reach floor) and organic US ≥{target:g}%. "
                              "Reach and views come from Zernio; organic US is entered by hand. Codex saves each read with POST /api/qualification-read."),
                      "steps": [f"{t['handle']} ({t['id']}): {_missing(t)}" for t in waiting_q]}
    elif cur == 2 and qualified:
        # Macro 3 still needs accounts, but no qualification test is being read: decided tests never come back as
        # "Decision ready" and failed tests / discarded accounts drop out (owner 2026-10-14).
        need = _qualified_needed() - len(qualified)
        stuck = [r for r in progress if r["column"] == "qualifying"]
        by_id = {t["id"]: t for t in all_tests}
        bottleneck = {"kind": "qualification_more", "status": "WAIT", "gate": "Macro 3 · Qualification", "sop": lane_q["sop"],
                      "title": f"{len(qualified)} of {_qualified_needed()} accounts qualified · {need} more needed",
                      "why": ((f"Done: {', '.join(r['handle'] for r in qualified)} qualified. ")
                              + "No qualification test is being read right now: get the next account qualifying. "
                              "The qualified accounts set up Stage A in parallel (Macro 3.5)."),
                      "steps": [f"{r['handle']} ({r['test_id'] or 'no test'}): "
                                + (_missing(by_id[r["test_id"]]) if r["test_id"] in by_id else r["next"]) for r in stuck]
                               + ([] if len(stuck) >= need else
                                  [f"Add {need - len(stuck)} new account{'s' if need - len(stuck) != 1 else ''} and declare "
                                   "its qualification test"])
                               + [f"In parallel: {r['handle']} ({r['test_id']}): {r['next']}" for r in qualified]}
    else:
        p = control.get("primary") or {}
        p = p if _not_tracking(p) else {}
        items = [x for x in (control.get("priority_items") or []) if _not_tracking(x)]
        # The portfolio queue knows neither owner decisions nor the Failed mark: keep in-progress, undecided tests only.
        live_ids = {t["id"] for t in tests} - {t["id"] for t in decided}
        items = [x for x in items if not x.get("test_id") or x["test_id"] in live_ids]
        if p.get("test_id") and p["test_id"] not in live_ids:
            p = {}
        lane = next((L for L in LANES if L["macro"] == f"Macro {MACROS[cur]['n']}"), None)
        bottleneck = {"kind": "stage", "status": p.get("status") or stage_status, "gate": f"Macro {MACROS[cur]['n']}",
                      "sop": MACROS[cur]["sop"], "title": p.get("headline") or f"Macro {MACROS[cur]['n']}: {MACROS[cur]['name']}",
                      "why": p.get("explanation") or f"Exit when: {MACROS[cur]['exit']}",
                      "steps": ([f"{x.get('label') or 'Action'}: {_handle(x.get('account'))}" + (f" · {x['detail']}" if x.get("detail") else "")
                                 for x in items[:4]] or (lane["rules"] if lane else []))}

    reads = []
    for r in control.get("upcoming_reads") or []:
        at = r.get("final_read_at") or r.get("date") or r.get("at")
        if at:
            reads.append({"at": at, "label": r.get("label") or r.get("test_name") or "Final read",
                          "account": _handle(r.get("account") or r.get("account_label") or ""), "test_id": r.get("test_id")})
    for t in qual:
        if t["read_v1_at"]:
            reads.append({"at": t["read_v1_at"], "label": "Read V1 (48 h after the last Reel)", "account": t["handle"], "test_id": t["id"]})
            reads.append({"at": t["decide_at"], "label": "Decision (48 h after the last Reel): qualify, V2 or replace (owner call)", "account": t["handle"], "test_id": t["id"]})
    reads.sort(key=lambda r: r["at"])

    week = now - timedelta(days=7)
    published_7d = sum(1 for t in tests for p in t["posts"] if _dt(p.get("published_at")) and _dt(p["published_at"]) > week)
    a0 = accts[0] if accts else {}
    MODE = {"account_qualification": "Build"}
    accounts = []
    for a in accts:
        stage = a.get("stage") or a.get("master_stage") or ""
        fac = a.get("factory") or {}
        mapping = a.get("mapping") or {}
        integrity = mapping.get("integrity") or {}
        accounts.append({
            "id": a.get("id"), "label": a.get("label"), "handle": _handle(a.get("label")), "platform": a.get("platform"),
            "mode": MODE.get(stage, "Healthy" if stage else "Build"), "job": _words(a.get("role") or "unassigned"),
            "stage": stage, "test_id": a.get("test_id"), "gate_status": a.get("status"),
            "fresh_setup_summary": a.get("fresh_setup_summary") or {},
            "next_action": a.get("next_action"), "next_action_label": _action(a.get("next_action")),
            "cluster": a.get("cluster"), "format": a.get("format"),
            "slots_used": fac.get("content_slot_count"), "slots_limit": fac.get("content_slot_limit") or 3,
            "destination": mapping.get("destination_label"), "route_ok": bool(integrity.get("ok")),
            "route_issues": integrity.get("issues") or [], "stacked_links": mapping.get("stacked_link_ids") or [],
            "bridge_pages": mapping.get("bridge_pages") or []})
        if OW.enabled():
            accounts[-1]["qualification_failure"] = a.get("qualification_failure")
            accounts[-1]["bio_link_required"] = OW.bio_link_required(accounts[-1], all_tests)
    lanes = [{**{k: L[k] for k in ("id", "title", "macro", "rules", "sop", "empty")},
              "tests": [t["id"] for t in all_tests if t["stage"] in L["stages"]]} for L in LANES]
    # Production health (owner 2026-10-16): its own record; a review task only when the approved monitoring policy triggers.
    # A failure here stays inside production_health and never blanks Today or blocks the work planner.
    try:
        import production_health as PH
        production_health = PH.build(now=now)
    except Exception as exc:
        production_health = {"schema_version": "production-health.v1", "groups": [], "tasks": [],
                             "error": f"{type(exc).__name__}: {exc}"}
    tasks = _tasks(accounts, tests, now, all_tests=all_tests) + _goal_tasks() + production_health.get("tasks", [])
    try:  # owner labels (CEO / COO / AI) when the account has a team; none for a creator working alone (core/team.py)
        import team as TM
        tasks = TM.assign(tasks)
    except Exception:
        pass
    work_plan = {"ok": True, "suppressed": True}
    if include_work_plan:
        try:
            import work_planning as WP
            work_plan = WP.view(date=now.date().isoformat(), now=now, rules={
                "tasks": tasks, "accounts": accounts, "tests": all_tests, "reads": reads,
                "generated_at": now.isoformat()})
        except Exception:
            work_plan = {"ok": False, "error": "Work plan is unavailable; refresh after resolving its saved data."}
    polaris_rows = [{"key": "subs_per_1m", "label": "Subscribers per 1M views", "target": 400, "macro": "8", "value": None},
                    {"key": "first_buyers_per_1m", "label": "First buyers per 1M views", "target": 48, "macro": "9", "value": None},
                    {"key": "net_per_1m", "label": "NET per 1M views (mature 30-day cohort)", "target": None, "macro": "10", "value": None}]
    try:  # the last Polaris read (core/polaris.py, 30 days) feeds the ICP × Position signals; Today's card reads it live
        import polaris as PL
        last = {r["key"]: r for r in (PL.cached("30") or {}).get("rows") or []}
        for row in polaris_rows:
            if row["key"] in last:
                row.update(value=last[row["key"]]["value"], status=last[row["key"]]["status"])
    except Exception:
        pass
    return {
        "schema_version": "operating-state.v1", "generated_at": now.isoformat(timespec="seconds"), "links": LINKS,
        **({"owner_workflow_corrections": True} if OW.enabled() else {}),
        "macro": macro, "journey": journey, "phases": PHASES, "bottleneck": bottleneck,
        "strategy": {"icp": (bs.get("active_icp") or {}).get("id"), "position": (bs.get("active_position") or {}).get("id"),
                     "brand_core": (bs.get("active_brand_core") or {}).get("id"), "cluster": a0.get("cluster"),
                     "format": a0.get("format"), "stage": a0.get("stage"), "accounts": len(accts)},
        "parent_review": parent_review(all_tests, bs, polaris_rows),
        "account_progress": progress, "qualified_needed": _qualified_needed(), "qualified_count": len(qualified),
        "testing_map": _testing_map(tests), "production_health": production_health,
        "tasks": tasks, "work_plan": work_plan, "accounts": accounts, "tests": all_tests, "lanes": lanes,
        "test_summary": {**(camps.get("summary") or {}), "phases": phases},
        "reads": reads[:12], "pipeline": ws.get("counts") or {}, "published_last_7d": published_7d,
        "polaris": polaris_rows,
        "errors": {**{k: v["error"] for k, v in src.items() if isinstance(v, dict) and v.get("error")},
                   **({"work_planning": work_plan["error"]} if work_plan.get("error") else {})},
        "for_codex": {"endpoint": "/api/operating-state", "markdown": "/api/operating-state?format=md",
                      "cli": "python -m core.operating_state [--test ID | --ec ID] [--live]"},
    }


def _fmt(v, unit="", empty="—") -> str:
    v = _num(v)
    return empty if v is None else (f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}") + unit


def _test_md(t: dict) -> list[str]:
    lane = next((L for L in LANES if t["stage"] in L["stages"]), None)
    out = [f"## Test {t['id']} · {t['handle']}",
           f"- Stage: {_words(t['stage'])} ({lane['macro'] if lane else '—'}) · Gate status: {t['gate_status'] or '—'}"
           f" · Evidence: {t['evidence_result'] or '—'} · Next action: {t['next_action'] or '—'} ({t['next_action_label']})",
           f"- Vertical × Format: {t['cluster'] or '—'} × {t['format'] or '—'} · Role: {t['role'] or '—'} · Since {t['start'] or '—'}",
           f"- Sample: {_fmt(t['total'])} Reels · reach {_fmt(t['combined_reach'], empty='not read yet')}"
           + (f" / {t['reach_target']:,}" if t.get('reach_target') else " (no reach floor; 100+ views per Reel)")
           + f" · organic US {_fmt(t['usr'], '%', 'not read yet')} / {t['usr_target']}%"
           + (f" · PVR {_fmt(t['pvr'], '%', 'not read yet')} / 2.5%" if t['pvr_target'] else
              f" · PVR {_fmt(t['pvr'], '%', 'not read yet')} (evidence; counts from Stage B)" if t['stage'] in ('stage_a', 'usr_repair') else "")]
    r = t.get("read")
    if r and t["stage"] == "account_qualification":
        out.append(f"- Read (recorded {str(r['recorded_at'] or '')[:16]}, {r['source'] or 'manual'}): {r['rows_scored']}/{r['sample_size']} Reels scored · "
                   f"organic US {_fmt(r['usr'], '%', 'not scored')} vs target {r['usr_target']:g}% · combined reach {r['combined_reach']:,.0f} "
                   + (f"vs floor {r['reach_floor']:,.0f}" if r.get('reach_floor') is not None else "(no reach floor; 100+ views per Reel"
                      + (f"; LOW_VIEWS #{', #'.join(str(n) for n in r['low_views'])}" if r.get('low_views') else "") + ")") + (f" · owner decision {r['decision']}" + (f" ({r['decision_basis']})" if r['decision_basis'] else "") if r['decision'] else ""))
    elif r:  # Stage A and later: the entered Reels feed the stage's evaluator (per-EC attention, USR, PVR)
        out.append(f"- Reels entered (recorded {str(r['recorded_at'] or '')[:16]}): {r['rows']} · batch organic US {_fmt(r['usr'], '%', 'not scored')}"
                   f" · PVR {_fmt(r.get('pvr'), '%', 'not scored')} · combined reach {r['combined_reach']:,.0f}"
                   + (f" · owner decision {r['decision']}" + (f" ({r['decision_basis']})" if r['decision_basis'] else "") if r['decision'] else ""))
    if r and r.get("override"):
        o = r["override"]
        out.append("- Owner-edited numbers (scored instead of the Reels' totals): " + ", ".join(x for x in (
            f"organic US {o['usr']:g}% (Reels: {_fmt(r.get('usr_computed'), '%', '—')})" if o.get("usr") is not None else "",
            f"combined reach {o['combined_reach']:,.0f} (Reels: {_fmt(r.get('reach_computed'))})" if o.get("combined_reach") is not None else "",
            f"PVR {o['pvr']:g}% (Reels: {_fmt(r.get('pvr_computed'), '%', '—')})" if o.get("pvr") is not None else "") if x)
            + (f" — {o['basis']}" if o.get("basis") else ""))
    if r:
        tot = r.get("totals") or {}
        extra = [f"{lbl} {tot[k]:,.0f}" for k, lbl in (("views", "views"), ("profile_visits", "profile visits"), ("link_clicks", "link clicks"),
                                                       ("follows", "follows")) if tot.get(k) is not None]
        if r.get("pvr") is not None:
            extra.append(f"PVR {r['pvr']:.2f}% ({r['pvr_reels']} Reels)")
        if r.get("link_click_rate") is not None:
            extra.append(f"link clicks ÷ profile visits {r['link_click_rate']:.1f}%")
        if extra:
            out.append("- Totals: " + " · ".join(extra))
        out.append("- Read rows: " + "; ".join(f"#{x.get('n')}" + (" REMOVED" if x.get("status") == "removed" else "")
                                               + f" reach {_fmt(x.get('reach'), empty='?')} US {_fmt(x.get('us_pct'), '%', '?')}"
                                               + (f" visits {_fmt(x['profile_visits'])}" if x.get("profile_visits") is not None else "")
                                               + (f" clicks {_fmt(x['link_clicks'])}" if x.get("link_clicks") is not None else "")
                                               + (f" {x['reel_url']}" if x.get('reel_url') else "") for x in r.get("rows_detail") or []))
        if r["unmapped_readings"]:
            out.append(f"- {r['unmapped_readings']} owner readings are saved but not tied to a post yet (unmapped_readings).")
        out.append("- One Reel: POST /api/qualification-read/row {\"test_id\": \"" + t["id"] + "\", \"row\": {n, reel_url, views, reach, us_pct, "
                   "profile_visits, link_clicks, geo, age, gender, rv_id, ec_id, three_second_watch_pct, skip_pct}} (or {\"delete\": n}); "
                   "Zernio Reels: POST /api/qualification-read/assign {test_id, profile_id, post_ids} and /sync {test_id}; "
                   "owner call: /decision {test_id, value, basis}; edited numbers: /override {test_id, override}. "
                   "The owner does the same on the Tests page.")
        out.append("- Save or update this read: POST /api/qualification-read {\"test_id\": \"" + t["id"] + "\", \"read\": {rows, policy, decision, source, unmapped_readings}}; "
                   "GET /api/qualification-read?test_id=" + t["id"] + " returns the stored read.")
    if t["design"]:
        out.append(f"- Declared design: {t['design']} (not the standard 3 EC × 3 RV matrix)")
    if t["day"]:
        out.append(f"- Clock: Day {t['day']} · read and decide {t['decide_at'][:16].replace('T', ' ')} (48 h after the last Reel)")
    else:
        out.append("- Clock: no first-publish date recorded on this test yet (stats come from Zernio).")
    if t["batch_id"] and not r:
        out.append(f"- Recording the read: publication syncs from Zernio only on request: POST /api/reel-schedule/refresh "
                   f'{{"batch_id": "{t["batch_id"]}"}}. Reach and organic US come from the Zernio stats you read for these posts.')
    if t["posts"] and not r:
        out.append("- Planned posts: " + "; ".join(f"{p['ec']}/RV{p['rv']} {str(p['scheduled_for'] or '')[:10]}" for p in t["posts"]))
    if lane:
        out += ["", f"Rules for {lane['title']} ({lane['sop']}):"] + [f"{i}. {r}" for i, r in enumerate(lane["rules"], 1)]
    return out


def _ec_md(ec_id: str) -> list[str]:
    import reel_workspace as RW
    card = RW.get_card(ec_id) or {}
    if not card:
        return [f"EC {ec_id} not found."]
    w = card.get("workspace") or {}
    dna = card.get("dna") or {}
    stage = card.get("stage") or ""
    direct = stage in ("account_qualification", "stage_a", "source_preparation") or (card.get("source_fidelity") or {}).get("adaptation_mode") == "direct_copy"
    out = [f"## EC {card.get('id')} · {w.get('title') or ''}",
           f"- Stage: {_words(stage)} · Vertical: {card.get('strategy_cluster') or '—'} · Format: {w.get('format_label') or card.get('format') or '—'}"
           f" · Status: {w.get('status') or card.get('status') or '—'}",
           f"- Tests: {', '.join(a.get('test_id', '') for a in (w.get('test_assignments') or [])) or 'not assigned'}"
           f" · Source: {w.get('source_url') or (card.get('source_fidelity') or {}).get('primary_source_url') or '—'}",
           "- DNA: " + " | ".join(f"{code}: {dna.get(k) or '—'}" for code, k in (("H", "hook"), ("S", "situation"), ("T", "trigger"),
                                                                              ("A", "central_action"), ("Q", "viewer_question"), ("P", "payoff")))]
    if card.get("story"):
        out.append(f"- Story: {card['story']}")
    rv = card.get("variants") or []
    if rv:
        out.append("- Variants: " + "; ".join(f"{v.get('id')} {v.get('type') or ''} {v.get('treatment') or ''}".strip() for v in rv))
    out += ["", "Source rule for this stage:"] + [f"- {r}" for r in EC_SOURCE_RULES["direct" if direct else "fresh"]]
    out += ["", "Finished Reel review:"] + [f"- {r}" for r in FINISHED_REEL_REVIEW]
    return out


def review_brief(s: dict) -> str:
    """The ICP × Position review packet (Today → "Copy review brief for Codex"): the active pair, today's verdict, each
    review trigger with its evidence, the playbook rules, the tests' raw evidence, and the playbook's review prompt."""
    r = s["parent_review"]
    pr = r["pair"]
    out = [f"# ICP × Position review · {s['generated_at'][:16].replace('T', ' ')} UTC",
           f"Active pair: {pr['icp'] or 'ICP not locked'} × {pr['position'] or 'Position not locked'} · Brand Core {pr['brand_core'] or 'not locked'}",
           f"Verdict now: {r['verdict']} — {r['headline']}.", r["why"], "", "## Review triggers (all must hold before a parent change)"]
    for t in r["triggers"]:
        out.append(f"- {t['title']}: {t['state']}. Rule: {t['rule']}" + (f" Evidence: {'; '.join(t['evidence'])}." if t.get("evidence") else ""))
    rules = r["rules"]
    out += ["", "## When to iterate (20K - NEW, Macro 2 + Operator Steps 7–8)", f"- {rules['keep']}", f"- {rules['refine']}"]
    out += [f"- {v}" for v in rules["versions"]]
    out += ["", "## Evidence (every Reel test, raw)", "| Test | Account | Stage | Phase | Gate | Reels | Reach | Organic US | PVR | Next |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for t in s["tests"]:
        rd = t.get("read") or {}
        out.append(f"| {t['id']} | {t['handle']} | {_words(t['stage'])} | {t['phase']}{' — ' + t['phase_reason'] if t.get('phase_reason') else ''} | "
                   f"{t['gate_status'] or '—'} | {rd.get('rows', '—')} | {_fmt(t['combined_reach'], empty='—')} | "
                   f"{_fmt(t['usr'], '%', '—')}" + (f" ({rd['usr_numerator']:g}/{rd['usr_denominator']:g})" if rd.get('usr_denominator') else "")
                   + f" | {_fmt(rd.get('pvr') if rd else t.get('pvr'), '%', '—')} | {t['next_action_label'] or '—'} |")
    pol = ", ".join(f"{x['label']} {_fmt(x['value'], empty='not measured')}" for x in s.get("polaris") or [])
    out += ["", f"Polaris: {pol}.", "", "## Review prompt (the owner's, from the playbook)", f"> {rules['prompt']}", "",
            "Return KEEP / REPAIR / REVIEW with what stays fixed and the next test or read. A review only permits considering "
            "a challenger; the owner approves any new ICP/POS/Brand Core version (POS-02 × ICP-01, POS-01 × ICP-02 or both)."]
    return "\n".join(out) + "\n"


def _work_md(s: dict) -> list[str]:
    work = s.get("work_plan") or {}
    if not work:
        return []
    out = ["", "## Scheduled work (same records as Weekly planner)"]
    if not work.get("ok"):
        return out + ["- " + work.get("error", "Work plan unavailable")]
    today = work.get("today") or {}
    rows = [*today.get("tasks", []), *today.get("waiting", [])]
    if not rows:
        return out + ["- No work due today."]
    for task in rows:
        links = task.get("links") or {}
        scope = ", ".join(f"{key}={value}" for key, value in links.items() if value)
        out.append(f"- {task['id']} | {task.get('scheduled_date') or 'Unscheduled'} | "
                   f"{task.get('owner_label') or task['owner']} | {task['status']} | {task['title']}"
                   + (" | " + scope if scope else ""))
        out += [f"  - [{'x' if check['done'] else ' '}] {check['text']}" for check in task.get("done_checks", [])]
        if task.get("done_evidence"):
            out.append("  - Completion evidence: " + task["done_evidence"])
    return out


def brief(state: dict | None = None, test_id: str = "", ec_id: str = "", review: bool = False) -> str:
    s = state or build()
    if review:
        return review_brief(s)
    m = s["macro"]
    b = s["bottleneck"]
    out = [f"# Reels Expert · operating state · {s['generated_at'][:16].replace('T', ' ')} UTC",
           f"Business stage: Macro {m['n']} · {m['name']} (phase: {m['phase_name']}) · status {m['status']}",
           f"Exit when: {m['exit']}", f"SOP: {m['sop']}", ""]
    if ec_id:
        out += _ec_md(ec_id)
    elif test_id:
        t = next((t for t in s["tests"] if t["id"] == test_id), None)
        out += _test_md(t) if t else [f"Test {test_id} is not an active declared test."]
    else:
        out += [f"## The one thing{' · ' + b['gate'] if b.get('gate') else ''}", f"**{b['title']}**"]
        if b.get("why"):
            out.append(b["why"])
        out += [f"{i}. {x}" for i, x in enumerate(b.get("steps") or [], 1)]
        if s.get("tasks"):
            out += ["", "## Tasks"] + [f"- [{t.get('owner_label') or t['owner']}] {t['title']} ({t['id']}): {t['detail']}" for t in s["tasks"]]
        out += _work_md(s)
        ph = s.get("production_health") or {}
        if ph.get("groups") or ph.get("error"):
            try:
                import production_health as PH
                out += [""] + (["## Production health", f"- unavailable: {ph['error']}"] if ph.get("error") else [PH.brief(ph)])
            except Exception:
                pass
        try:  # Weekly KPIs / OKRs (core/goals.py, cached week)
            import goals as G
            gv = G.cached_view()
        except Exception:
            gv = None
        if gv:
            w = gv["week"]
            out += ["", f"## This week ({w['label']}, day {w['day']} of 7) · `python -m core.goals week`"]
            out += [f"- {r['label']}: {_fmt(r['actual'])} of {r['target']:g} ({r['status'].replace('_', ' ')})" for r in gv["output"] if r["target"]]
            out += [f"- KR {k['label']}{' ' + k['account_handle'] if k.get('account_handle') else ''}: "
                    + (f"{_fmt(k['week_actual'])} of {k['week_target']:g} this week" if k["kind"] == "flow" else f"{_fmt(k['month_actual'])} of {k['month_target']:g} this month")
                    + f" ({k['status'].replace('_', ' ')}) · {k['objective']}" for k in gv["key_results"]]
        ts = s.get("test_summary") or {}
        out += ["", f"## Tests ({ts.get('declared', len(s['tests']))} declared · {ts.get('waiting', 0)} waiting · {ts.get('ready', 0)} decision ready)",
                "| Test | Account | Stage | Gate | Sample | Reach | Organic US | Next action |", "|---|---|---|---|---|---|---|---|"]
        out += [f"| {t['id']} | {t['handle']} | {_words(t['stage'])} | {t['gate_status'] or '—'} | {_fmt(t['total'])} Reels"
                f" | {_fmt(t['combined_reach'], empty='not read')} | {_fmt(t['usr'], '%', 'not read')} | {t['next_action_label'] or '—'} |"
                for t in s["tests"] if t["phase"] == "in_progress"]
        idle = [t for t in s["tests"] if t["phase"] != "in_progress"]
        if idle:
            out.append("")
            out += [f"- {'Failed' if t['phase'] == 'failed' else 'Planned'}: {t['id']} · {t['handle']}"
                    + (f" — {t['phase_reason']}" if t.get("phase_reason") else "") for t in idle]
        out += ["", "## Reads and decisions"] + ([f"- {r['at'][:10]} · {r['label']} · {r['account']}" for r in s["reads"]]
                                                  or ["- None scheduled yet (each account gets its read and decision 48 h after its last Reel publishes)."])
        p = s.get("pipeline") or {}
        out += ["", "## Reel pipeline", " · ".join(f"{k} {p.get(k, 0)}" for k in ("draft", "review", "approved", "in_progress", "produced", "published"))]
        st = s["strategy"]
        out += ["", "## Accounts", "| Account | Mode | Job | Stage | Verticals | Active test | Destination |", "|---|---|---|---|---|---|---|"]
        out += [f"| {a['handle']} ({a['id']}) | {a['mode']} | {a['job']} | {_words(a['stage'])} | {a['slots_used'] if a['slots_used'] is not None else '—'}/{a['slots_limit']}"
                f" | {a['test_id'] or '-'} | {a['destination'] or '-'}{'' if a['route_ok'] or not a.get('bio_link_required', True) else ' (route needs mapping)'} |" for a in s.get("accounts") or []]
        out += ["", "## Locked strategy", f"ICP {st['icp'] or '—'} · Position {st['position'] or '—'} · Brand Core {st['brand_core'] or '—'}"
                f" · Vertical {st['cluster'] or '—'} · Format {st['format'] or '—'} · {st['accounts']} accounts"]
        lane = next((L for L in LANES if L["macro"] == f"Macro {m['n']}"), None)
        if lane:
            out += ["", f"## Rules for the current stage ({lane['title']})"] + [f"{i}. {r}" for i, r in enumerate(lane["rules"], 1)]
    if s.get("errors"):
        out += ["", "Data gaps: " + "; ".join(f"{k}: {v}" for k, v in s["errors"].items())]
    out += ["", f"Labels stay separate: gate status (WAIT/UNSCORED/MATURING/PASS/BELOW TARGET), evidence result, next action. "
                f"The OFM Doctor: {LINKS['ofm_doctor']}"]
    return "\n".join(out)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Read-only operating state (dashboard Today/Tests) for Codex.")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--test", default="")
    ap.add_argument("--ec", default="")
    ap.add_argument("--review", action="store_true", help="the ICP × Position review brief (when to iterate the parent pair)")
    ap.add_argument("--live", action="store_true", help="run on the VPS (shared state) over core.vps")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.live:
        import vps
        rdir = vps.cfg().get("remote_dir", "/root/reels-expert")
        args = " ".join(x for x in (["--json"] if a.json else []) + ([f"--test {a.test}"] if a.test else []) + ([f"--ec {a.ec}"] if a.ec else []) + (["--review"] if a.review else []))
        r = vps.run(f"cd {rdir} && (.venv/bin/python -m core.operating_state {args} || python3 -m core.operating_state {args})", timeout=180)
        sys.stdout.write(r.stdout or r.stderr)
        return r.returncode
    if a.json:
        print(json.dumps(build(), ensure_ascii=False, indent=2))
    else:
        print(brief(test_id=a.test, ec_id=a.ec, review=a.review))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
