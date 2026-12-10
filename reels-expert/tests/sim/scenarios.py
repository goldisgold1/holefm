"""Scenarios as data. Each one: what is fed in per simulated hour/day (the setup and the drive), and what the machine must do (checks).
The Sim checks every invariant after every step on its own. `rules`: "live" = the pending Monday rules promoted in the copy (the
machine as it will be after 2026-11-29T23:00Z); "pending" = the rule table as it is today (the old behaviour must be unchanged)."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

import clock
import worlds as W

INVARIANTS = ["J6c each decision reaches a person as its own card (none merged away)", "J1 never posted twice", "J1b one video file is posted once", "J2 nothing posted without passing its checks",
              "J3 a held Reel has a recorded reason", "J3b a failed or cancelled post has a reason",
              "J4 no verdict from unknown numbers", "J5 renders never pass the render cap", "J5b credits never below zero",
              "J5c posts per account per NY day within R-POST-CAP", "J6 one card per decision key",
              "J6b no two open cards with the same title", "J7 Elle's items carry no money or positioning numbers",
              "J8 a manual stage never acts by itself", "J9 face and body never changed by code",
              "J10 no real call (write, network, subprocess, bridge DB)"]
NOT_SIMULABLE = {
    "slot_ready / job_draft (card + source pack for an open slot, the bridge job)":
        "needs a bridge job store seam: job_draft reads and writes the dot-bridge queue (/var/lib/dot-bridge/queue.sqlite) and the "
        "worker's job folders under /home/reels; the sim writes the EC card itself",
    "source_supply.auto_accept (sources accepted)": "needs a seam for the scrape and the Analyst's source reads (Apify + bot); not driven",
    "higgsfield_step.prepare (the render row)": "needs a bridge job payload + Higgsfield API seam; the sim calls its gate functions "
                                                 "(paid_renders, render_cap, _cap_card) and engine_rule.choose in the same order",
    "credits balance": "the Higgsfield balance is read from the provider inside the bridge worker (no seam); the sim's fake render "
                       "refuses at zero, so only 'the machine does not stall silently' is checked, not who reads the balance",
    "bridge _maybe_handoff (/opt/dot-bridge/bridge/server.py)": "outside this repo; the sim calls the attach checks the server "
                                                               "route uses (video_link.problem, engine_rule.factory_problem)",
    "/api/factory/attach (dashboard/app.py)": "a web route (dashboard is not imported); its two checks are called directly",
    "higgsfield_step._trim_clip (the 15.0 s copy)": "runs ffmpeg on the real source file; the sim checks choose() asks for the trim "
                                                     "and that the original source record is untouched",
    "autopost caption burn (_burn, _render_caption_text)": "ffmpeg + the speech reader; faked at the function boundary",
    "media_gate (core/media_gate.py)": "root-only file (mode 600); the simulator runs as admin, so a stub passes every file the "
                                       "world marks as made by the media tool",
    "carousel_flow.decide on carousel Tests (R-GRID-TRY proven formats)": "carousel files are being rebuilt by another builder; the "
                                                                       "sim feeds iterate_view._proven directly",
    "pmf_ladder flow node for profile / subs scenarios": "the ladder judge reads the whole PMF board; E and F set her node through "
                                                        "autoloop._ladder_nodes (the seam the existing tests use)",
    "NT.guide Stage A step codes (G)": "a Stage A read needs a full Stage A Test history; G feeds the guide's step (USR_REPAIR / "
                                       "PARK_AND_NEXT_CLUSTER) into the real autoloop.plan / execute",
    "look_library.json (iterate_view look store)": "root-only; IV.LIB_HOOK gives the same shape",
    "problem_links (Calendar / Self to-do sync of cards)": "writes Self's database and Google Calendar; never driven (the guard "
                                                          "blocks its sqlite connect)",
    "stacked_net build (Stacked API) / phone reader / Zernio reads ingest": "the sim writes their output files (stacked_net.json, "
        "phone_metrics.json, zernio_reel_reads.json, the Test's read rows) in the shape their readers expect",
    "usfit_read (code US-fit read, Gemini)": "switch OFF by default; not driven",
    "qa_eyes / R-MACHINE-QA": "core/qa_eyes.py is being written by another builder; Reels are attached with qa_status passed",
}
SCENARIOS = []


def scenario(id, group, what, **kw):
    def deco(fn):
        SCENARIOS.append({"id": id, "group": group, "what": what, "run": fn, **kw})
        return fn
    return deco


def select(ids: str, group: str, opts: dict) -> list:
    want = {x.strip() for x in ids.split(",") if x.strip()}
    groups = {x.strip() for x in group.split(",") if x.strip()}
    _long_runs(opts)
    return [s for s in SCENARIOS if (not want or s["id"] in want) and (not groups or s["group"] in groups)]


# ------------------------------------------------------------------ helpers
def make_reel(sim, test_id="camp_P1", src_s=12.0, **kw):
    ec, rv = sim.new_ec(test_id, src_s=src_s)
    r = sim.render(ec, rv, **kw)
    if r.get("output"):
        sim.handoff(ec, rv, r["output"], job=r.get("job"))
    return ec, rv, r


def published(sim, rv=None):
    return [p for p in sim.posts() if p.get("status") == "published" and not p.get("seeded") and (rv is None or p.get("rv_id") == rv)]


def waiting_why(sim, rv):
    ap = json.loads((sim.state / "autopost.json").read_text())
    return ((ap.get("rvs") or {}).get(rv) or {}).get("waiting")


def window(sim, outcome, n=9, net=0.0, hours=3, test="camp_P1", us_cues=True):
    """A Production window: n Reels of this Test published 80 h ago (seeded history), read by the phone, then the hourly run."""
    rows = sim.seed_published(test, n)
    if us_cues:
        lib = {"evidence": {"reels": {}}}
        for r in rows:
            code = re.search(r"/reel/([^/]+)/", r["post_url"]).group(1)
            lib["evidence"]["reels"][code] = {"reel_url": r["post_url"], "profile_id": r["profile_id"], "us_cues": [{"cue": "US flag"}], "readings": []}
        (sim.state / "usr_library.json").write_text(json.dumps(lib))
    sim.stacked["net_by_test"] = {test: net} if net else {}
    sim.tick(hours=hours, autopost=False, send=False, wakes=False, outcome=outcome, hourly_every=1)
    return [v for v in sim.verdicts if v["stage"] == "production"]


def last_w(sim, test="camp_P1"):
    ws = [v for v in sim.verdicts if v["stage"] == "production" and str(v.get("key") or "").startswith(test)]
    return ws[-1] if ws else {}


def acted(sim, needle):
    return [a for a in sim.did() if needle in str(a.get("result") or a.get("error") or "") or needle in str(a.get("code"))]


def wait(sim, hours):
    """Time passes with nothing new posted: the daily stations (inbox hygiene) still run; no hourly run."""
    sim.tick(hours=hours, autopost=False, send=False, wakes=False, phone=False, hourly=False, step_h=6)


def per_reel(reach, pv, views, us):
    return lambda tid, i: {"reach": reach, "pv": pv, "views": views, "us": us}


# ------------------------------------------------------------------ A. happy path
@scenario("A1_one_reel_end_to_end", "A", "one Reel: card, render, attach, checks, Analyst read, queue, post, phone read, hourly run")
def a1(sim, ctx):
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=12)
    p = published(sim, rv)
    sim.tick(hours=84, hourly_every=24, outcome=per_reel(4000, 120, 5000, 38))
    reads = json.loads((sim.state / "zernio_reel_reads.json").read_text())
    return [("rendered on Wan (Scarlett, 12 s source)", r.get("engine") == "wan3_0", r.get("chosen")),
            ("posted exactly once through the fake Instagram", len(p) == 1 and len(sim.zernio.ledger) == 1, (p[:1], sim.zernio.ledger)),
            ("the Analyst was woken through the real wake dispatcher", any(b.get("bot") == "analyst" for b in sim.inbox), [b.get("bot") for b in sim.inbox][:10]),
            ("read by the phone at 72-96 h", bool(reads), [(p.get("status"), p.get("linked"), p.get("link_error"), p.get("error")) for p in sim.posts()]),
            ("the hourly run ran with the rules in force", bool(sim.st().get("road", {}).get("models", {}).get("rules")), "")]


@scenario("A2_full_window_passes", "A", "9 Reels made and posted through the whole path, read at 72 h, the window passes, she keeps producing", timeout=400)
def a2(sim, ctx):
    rvs = [make_reel(sim)[1] for _ in range(9)]
    good = per_reel(4000, 120, 5000, 38)   # every Reel of the window reads 3.0% profile visits per reach at US 38%
    sim.tick(hours=24 * 6, hourly_every=24, step_h=2, outcome=good)
    n_pub = len(published(sim))
    sim.tick(hours=24 * 4, hourly_every=12, step_h=2, outcome=good)
    w = last_w(sim)
    return [("all 9 posted, each once", n_pub == 9 and len(sim.zernio.ledger) == 9, (n_pub, len(sim.zernio.ledger),
                                                                                     [waiting_why(sim, r) for r in rvs if not published(sim, r)][:3])),
            ("the 9-Reel window passed (3.0% vs 2.5%, US 38%)", w.get("verdict") == "pass", w),
            ("the pass is recorded: keep producing", bool(acted(sim, "keep producing") or acted(sim, "PRODUCTION_WINDOW")),
             [a.get("code") for a in sim.did()][-5:]),
            ("no card for a pass", not sim.cards(prefix="autoloop-prodkill"), [c.get("title") for c in sim.cards()][:5])]


# ------------------------------------------------------------------ B. US share gate
@scenario("B1_us_25_not_judged", "B", "window at US 25% with a passing visit rate: not judged, the next step is fix the US cues or the account")
def b1(sim, ctx):
    window(sim, per_reel(4000, 120, 5000, 25))
    w = last_w(sim)
    return [("not judged", w.get("verdict") is None and w.get("raw") == "pass", w),
            ("says fix the US cues or the account first", "fix the US cues or the account first" in str(w.get("why")), w.get("why")),
            ("nothing acted on the window", not acted(sim, "PRODUCTION_WINDOW"), sim.did()[-3:])]


@scenario("B2_us_unknown_never_zero", "B", "window with US share unknown on every Reel: not judged, never read as 0%")
def b2(sim, ctx):
    window(sim, per_reel(4000, 40, 5000, None))
    w = last_w(sim)
    g = w.get("us_gate") or {}
    return [("not judged", w.get("verdict") is None, w),
            ("US share unknown, not 0", g.get("us") is None and g.get("status") == "unknown" and "unknown" in str(w.get("why")), g),
            ("no card", not sim.cards(prefix="autoloop-prodkill"), "")]


@scenario("B3_us_35_judged_normally", "B", "window at US 35% with a failing visit rate (clear miss, no subs): judged as normal and fails")
def b3(sim, ctx):
    window(sim, per_reel(4000, 36, 5000, 35))
    w = last_w(sim)
    return [("judged: fail", w.get("verdict") == "fail", w), ("gate status ok", (w.get("us_gate") or {}).get("status") == "ok", w.get("us_gate")),
            ("one proposal card to Vincent (stop the line), default hold", len(sim.cards(prefix="autoloop-prodkill")) == 1
             and "keep as is (hold)" in str(sim.cards(prefix="autoloop-prodkill")[0].get("details")).lower(), [c.get("title") for c in sim.cards()])]


@scenario("B4_us_45_excellent_recorded", "B", "window at US 45%: judged and recorded excellent with the cues and the account")
def b4(sim, ctx):
    window(sim, per_reel(4000, 120, 5000, 45))
    w = last_w(sim)
    g = w.get("us_gate") or {}
    return [("judged: pass", w.get("verdict") == "pass", w),
            ("excellent with cues and account", g.get("status") == "excellent" and g.get("cues") == ["US flag"] and g.get("accounts") == ["ig_s1"], g)]


@scenario("B5_old_rules_us_25_judged", "B", "rules NOT in force: the same US 25% window is judged exactly as before (old behaviour)", rules="pending")
def b5(sim, ctx):
    window(sim, per_reel(4000, 120, 5000, 25))
    w = last_w(sim)
    return [("old way: judged pass on the visit rate alone", w.get("verdict") == "pass" and not w.get("us_gate"), w)]


# ------------------------------------------------------------------ C. KPI guide
@scenario("C1_2999_views_too_early", "C", "clear miss on 2,997 views (9 x 333): too early, keep posting")
def c1(sim, ctx):
    window(sim, per_reel(4000, 36, 333, 35))
    w = last_w(sim)
    return [("no verdict: too early", w.get("verdict") is None and "too early" in str(w.get("why")), w)]


@scenario("C2_clear_miss_fails", "C", "3,000+ views, 0.9% profile visits, no subs: clear miss, fails, one card")
def c2(sim, ctx):
    window(sim, per_reel(4000, 36, 500, 35))
    w = last_w(sim)
    return [("fail as a clear miss", w.get("verdict") == "fail" and w.get("miss") == "clear", w),
            ("exactly one card", len(sim.cards(prefix="autoloop-prodkill")) == 1, [c.get("key") for c in sim.cards()])]


@scenario("C3_near_miss_holds", "C", "2.0% profile visits (near miss), 180 visits, no subs: hold and keep posting")
def c3(sim, ctx):
    window(sim, per_reel(1000, 20, 500, 35))
    w = last_w(sim)
    return [("hold: near miss", w.get("verdict") is None and "near miss" in str(w.get("why")) and "keep posting" in str(w.get("why")), w),
            ("no card", not sim.cards(prefix="autoloop-prodkill"), "")]


@scenario("C4_near_miss_299_visits_holds", "C", "near miss still 2.0% at 299 visits: hold")
def c4(sim, ctx):
    outs = [{"reach": 1660, "pv": 33, "views": 600, "us": 35}] * 8 + [{"reach": 1670, "pv": 35, "views": 600, "us": 35}]
    window(sim, lambda tid, i: outs[i % 9])
    w = last_w(sim)
    return [("299 visits: hold", w.get("verdict") is None and "299" in str(w.get("why")), w)]


@scenario("C5_near_miss_300_visits_fails", "C", "near miss at 300 visits with no subs: fails as weak")
def c5(sim, ctx):
    outs = [{"reach": 1660, "pv": 33, "views": 600, "us": 35}] * 8 + [{"reach": 1720, "pv": 36, "views": 600, "us": 35}]
    window(sim, lambda tid, i: outs[i % 9])
    w = last_w(sim)
    return [("300 visits, no subs: fail (near)", w.get("verdict") == "fail" and w.get("miss") == "near", w),
            ("one card", len(sim.cards(prefix="autoloop-prodkill")) == 1, "")]


@scenario("C6_money_at_target_passes", "C", "money at target and the step's own number at least half its target: pass (R-KPI-GUIDE, Nov 29)")
def c6(sim, ctx):
    window(sim, per_reel(4000, 60, 500, 35), net=6000.0)   # Nov 30: the prorated target is the whole 5,000 goal; 1.5% is over half of 2.5%
    w = last_w(sim)
    return [("money passes a step that is at least half way", w.get("verdict") == "pass" and "at target" in str(w.get("why")), w),
            ("no card", not sim.cards(prefix="autoloop-prodkill"), "")]


@scenario("C6b_money_does_not_hide_a_weak_step", "C", "money at target but the step's own number under half its target: hold, never passed, no kill card (R-KPI-GUIDE, Nov 29)")
def c6b(sim, ctx):
    window(sim, per_reel(4000, 36, 500, 35), net=6000.0)   # 0.9% is under half of 2.5%
    w = last_w(sim)
    return [("held, not passed", w.get("verdict") is None and "money alone does not pass" in str(w.get("why")), w),
            ("no card", not sim.cards(prefix="autoloop-prodkill"), "")]


@scenario("C7_counts_unknown_hold", "C", "views unknown on every Reel (the phone sent visits only): hold with the reason")
def c7(sim, ctx):
    window(sim, per_reel(4000, 36, None, 35))
    w = last_w(sim)
    return [("hold with the reason", w.get("verdict") is None and "unknown" in str(w.get("why")), w)]


@scenario("C8_old_rules_near_miss_fails", "C", "rules NOT in force: a 2.0% near miss fails at once and proposes the stop (old behaviour)", rules="pending")
def c8(sim, ctx):
    window(sim, per_reel(1000, 20, 500, 35))
    w = last_w(sim)
    return [("old way: fail at once", w.get("verdict") == "fail", w), ("old way: one card", len(sim.cards(prefix="autoloop-prodkill")) == 1, "")]


# ------------------------------------------------------------------ D. persona (one thing per try)
def persona_cards(sim):
    return [c for c in sim.cards() if str(c.get("key") or "").startswith(("pick-persona-", "pick-newmodel-", "autoloop-look-new"))]


def tries(sim, step="persona"):
    return [t for t in json.loads((sim.state / "iteration_tries.json").read_text()).get("tries") or [] if t.get("step") == step]


def solve_open(sim, owner, prefix, by, note):
    """A person answers / finishes the open cards of this kind (problems.update solve, the Board's own path)."""
    P = sim.mods["problems"]
    for c in sim.cards(owner=owner):
        if c.get("status") in ("open", "parked") and str(c.get("key") or "").startswith(prefix):
            P.update(c["id"], action="solve", by=by, note=note)


def owner_approves_persona(sim, n_next):
    """Vincent approves the latest persona card (the card is answered) and saves the new Reel-look version with exactly the one
    thing the card named."""
    solve_open(sim, "ceo", "pick-persona-", "Vincent", "sim: approved, new version saved")
    t = tries(sim)[-1]
    ch = t.get("change") or {}
    grp = {"gym": "ML2", "dressy": "ML3", "blonde, long": "ML4", "casual": "ML1"}.get(str(ch.get("to")).lower(), "ML2")
    vers = json.loads((sim.state / "models.json").read_text())["models"]["M1"]["workshop"]["persona_versions"]
    prev = dict(vers[-1].get("fields") or {})
    if ch.get("what") == "outfit":
        prev["wardrobe"] = f"LK-{ch.get('to')}"
    else:
        prev["hair_ref"] = f"HR-{ch.get('to')}"
    return prev, grp


HAIR_TRY = {"wardrobe": "LK-a", "hair_ref": "HR-blonde"}   # a failed hair-only try (blonde, long: look ML4)


@scenario("D1_near_miss_closest_look", "D", "look try (outfit gym) is a near miss: the next try is the closest better look, one thing, a card")
def d1(sim, ctx):
    W.look_market(sim)
    W.open_look_try(sim, 2, HAIR_TRY, "ML4", cur=(40, 50, 1000, 1500), new=(40, 40, 1000, 1500))
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    lv = [v for v in sim.verdicts if v["stage"] == "look"]
    t = tries(sim)
    c = persona_cards(sim)
    return [("the look was judged a near miss and failed", bool(lv) and lv[-1]["verdict"] == "fail" and lv[-1].get("miss") == "near", lv[-1:] or sim.road()),
            ("one card, one thing changed", len(c) == 1 and len(t) == 1 and (t[0].get("change") or {}).get("what") in ("outfit", "hair"), (c, t)),
            ("near miss = the closest better look (gym, one difference)", t and (t[0].get("change") or {}).get("to") == "gym", t)]


@scenario("D2_clear_miss_furthest_look", "D", "look try is a clear miss: the next try is the furthest better look (still one thing)")
def d2(sim, ctx):
    W.look_market(sim)
    W.open_look_try(sim, 2, HAIR_TRY, "ML4", cur=(40, 60, 1000, 1500), new=(40, 20, 1000, 1500))
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    lv = [v for v in sim.verdicts if v["stage"] == "look"]
    t = tries(sim)
    return [("judged a clear miss", bool(lv) and lv[-1].get("miss") == "clear" and lv[-1]["verdict"] == "fail", lv[-1:]),
            ("clear miss = the furthest look (dressy, two differences), one thing", t and (t[0].get("change") or {}).get("to") == "dressy", t)]


@scenario("D3_three_tries_then_new_model", "D", "three persona tries fail one after another (owner approves each card): outfit first, then hair "
          "(a card, never applied), never a failed look again, then exactly one new-model card and no fourth try", timeout=300)
def d3(sim, ctx):
    W.look_market(sim)
    W.open_look_try(sim, 2, {"wardrobe": "LK-gym", "hair_ref": ""}, "ML2", cur=(40, 50, 1000, 1500), new=(40, 40, 1000, 1500))
    log = []
    for k in range(4):
        if ctx.get("proof_knows") and k > 0:
            W.mark_try_result(sim, k + 1, failed=True)   # D3b: our_proof records each earlier failed try (the gap D3 finds, filled by hand)
        sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
        t = tries(sim)
        log.append({"round": k, "tries": [(x.get("try_n"), (x.get("change") or {}).get("what"), (x.get("change") or {}).get("to"), x.get("verdict")) for x in t],
                    "cards": [c.get("key") for c in persona_cards(sim)], "no_option": (sim.st().get("road") or {}).get("no_option")})
        if any(x.get("verdict") == "face_and_body" for x in t) or k == 3:
            break
        if len(t) <= k:
            break   # the machine made no new try this round
        fields, grp = owner_approves_persona(sim, k + 3)
        clock.advance(hours=1)
        W.open_look_try(sim, k + 3, fields, grp, cur=(40, 50, 1000, 1500), new=(40, 40, 1000, 1500))
    t = tries(sim)
    changes = [((x.get("change") or {}).get("what"), (x.get("change") or {}).get("to")) for x in t if x.get("change")]
    nm = [c for c in sim.cards() if str(c.get("key") or "").startswith("pick-newmodel-")]
    hair = [x for x in t if (x.get("change") or {}).get("what") == "hair"]
    models = json.loads((sim.state / "models.json").read_text())
    return [("after the outfit try failed, the next is hair", len(changes) >= 1 and changes[0][0] == "hair", log),
            ("a hair pick is a card to Vincent, never applied by code", all("pick-persona" in str(c.get("key")) for c in persona_cards(sim) if "hair" in str(c.get("key")))
             and not any(str(v.get("fields", {}).get("hair_ref", "")).startswith("HR-") and v.get("by") != "Vincent"
                         for v in models["models"]["M1"]["workshop"]["persona_versions"]), hair),
            ("no failed look is offered again", len(set(changes)) == len(changes), changes),
            ("after 3 failed tries exactly one new-model card", len(nm) == 1, log),
            ("no fourth try", len([x for x in t if x.get("try_n") and int(x.get("try_n") or 0) >= 4]) == 0, log)]


@scenario("D3b_three_tries_if_fails_were_recorded", "D", "as D3, but each failed try is also written where the picker reads it (our_proof): "
          "shows the rest of the ladder works once that gap is closed", timeout=300)
def d3b(sim, ctx):
    return d3(sim, {**ctx, "proof_knows": True})


@scenario("D4_no_option_no_card", "D", "the look fails but no look keeps her fixed traits: no card, a plain 'no option' record")
def d4(sim, ctx):
    W.look_market(sim, fixed=False)
    W.open_look_try(sim, 2, {"wardrobe": "LK-casual", "hair_ref": ""}, "ML1", cur=(40, 50, 1000, 1500), new=(40, 40, 1000, 1500))
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    no = (sim.st().get("road") or {}).get("no_option") or []
    return [("no persona card", not persona_cards(sim), persona_cards(sim)),
            ("a plain 'no option' record", any("no option" in str(x.get("outcome")) for x in no), no)]


@scenario("D5_old_rules_two_near_one_wild", "D", "rules NOT in force: a failed look gets the old proposal (no one-thing card, no try row)", rules="pending")
def d5(sim, ctx):
    W.look_market(sim)
    W.open_look_try(sim, 2, {"wardrobe": "LK-casual", "hair_ref": ""}, "ML1", cur=(40, 50, 1000, 1500), new=(40, 40, 1000, 1500))
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    return [("no one-thing try recorded", not tries(sim), tries(sim)),
            ("the old way (R-PERSONA-TEST not in force: no look verdict at all)", "not in force" in str(sim.road().get("look")), sim.road().get("look"))]


# ------------------------------------------------------------------ E. profile (one part per try, grid try)
def _profile_world(sim, node="profile_persona"):
    W.look_market(sim)
    sim.mods["autoloop"]._ladder_nodes = lambda: {"M1": node, "M2": "built"}


def coo_items(sim):
    return [c for c in sim.cards(owner="coo")]


def _profile_round(sim, k):
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    return {"round": k, "items": [i.get("title") for i in coo_items(sim)], "tries": [(x.get("try_n"), x.get("part")) for x in tries(sim, "profile")],
            "no_option": [x.get("outcome") for x in (sim.st().get("road") or {}).get("no_option") or []][-1:], "profile": sim.road().get("profile")}


@scenario("E1_profile_one_part_in_order", "E", "link taps low window after window, Elle does each item and ticks it: grid try first (6 proven "
          "formats), then highlights, then bio, one part per try in the rule order", timeout=300)
def e1(sim, ctx):
    _profile_world(sim)
    W.carousel_proof(sim, clusters=3, per_cluster=2)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    log = []
    for k, item in enumerate(("grid", "highlights", "bio")):
        log.append(_profile_round(sim, k))
        wait(sim, 24)
        W.profile_tick(sim, item, sha=f"s{k + 2}")      # Elle did the item and ticked it
        if ctx.get("elle_closes"):
            solve_open(sim, "coo", "pick-profile-", "Elle", f"sim: {item} changed and ticked")
        wait(sim, 96)
        W.profile_days(sim, 3, pv=100, taps=5, start_offset=2)
    log.append(_profile_round(sim, 3))
    parts = [p for (_n, p) in log[-1]["tries"]]
    it = coo_items(sim)
    return [("one part per try, in the rule order", parts[:3] == ["grid", "highlights", "bio"], log),
            ("one item for Elle per try, none merged", len(it) == len(parts) and len({i.get("id") for i in it}) == len(it), [i.get("title") for i in it]),
            ("Vincent writes the bio text", any("Vincent writes" in str(i.get("details")) for i in it if "bio" in str(i.get("title")).lower()) or len(parts) < 3, "")]


@scenario("E1b_profile_order_elle_closes_items", "E", "as E1, but Elle also marks each item done on the Board when she ticks it", timeout=300)
def e1b(sim, ctx):
    return e1(sim, {**ctx, "elle_closes": True})


@scenario("E5_grid_no_option_never_moves", "E", "R-GRID-TRY in force, no 6 proven carousel formats: window after window the grid has no option; "
          "the machine must move on or tell a person, never sit silently", timeout=200)
def e5(sim, ctx):
    _profile_world(sim)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    log = []
    for k in range(3):
        log.append(_profile_round(sim, k))
        wait(sim, 120)
        W.profile_days(sim, 5, pv=100, taps=5, start_offset=2)
    log.append(_profile_round(sim, 3))
    told = [c for c in sim.cards() if "profile" in str(c.get("title")).lower() or "grid" in str(c.get("title")).lower()]
    moved = any(p != "grid" for x in log for (_n, p) in x["tries"])
    return [("after 3 windows with no grid option: moved to the next part, or a person was told", moved or bool(told), log)]


@scenario("E2_grid_try_six_carousels", "E", "grid part with 6 proven carousel formats that fit: one grid try of exactly 6 carousels; Elle's item has no numbers")
def e2(sim, ctx):
    _profile_world(sim)
    W.carousel_proof(sim, clusters=3, per_cluster=2)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    t = [x for x in tries(sim, "profile") if x.get("grid_try")]
    it = coo_items(sim)
    IV = sim.mods["iterate_view"]
    return [("one grid try with exactly 6 picks", len(t) == 1 and len((t[0]["grid_try"] or {}).get("picks") or []) == 6, (t, sim.road().get("profile"))),
            ("Elle's one item", len(it) == 1 and "grid try" in str(it[0].get("title")).lower(), [i.get("title") for i in it]),
            ("grid_try_open is True while it waits", IV.grid_try_open("M1") is True, "")]


@scenario("E3_grid_try_short_no_option", "E", "only 4 proven carousel formats fit: no grid try, a plain 'no option'")
def e3(sim, ctx):
    _profile_world(sim)
    W.carousel_proof(sim, clusters=2, per_cluster=2)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    no = [x.get("outcome") for x in (sim.st().get("road") or {}).get("no_option") or []]
    return [("no grid item", not coo_items(sim), [i.get("title") for i in coo_items(sim)]),
            ("plain no option naming the count", any("only 4 proven carousel formats" in str(x) for x in no), no)]


@scenario("E4_grid_try_open_blocks", "E", "while a grid try is open: a second grid try and other profile changes are refused")
def e4(sim, ctx):
    _profile_world(sim)
    W.carousel_proof(sim, clusters=3, per_cluster=2)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    IV = sim.mods["iterate_view"]
    again = IV.profile_pick("M1", fails_before=0, verdict_key="from-2026-12-09")
    other = IV.profile_pick("M1", fails_before=1, verdict_key="from-2026-12-10")
    return [("grid_try_open True", IV.grid_try_open("M1") is True, ""),
            ("a second grid try is refused", again.get("action") is None and "grid try is still being judged" in str(again.get("no_option")), again.get("no_option")),
            ("another profile change is refused", other.get("action") is None and "no other profile change" in str(other.get("no_option")), other.get("no_option"))]


@scenario("E6_old_rules_profile_order", "E", "rules NOT in force: a profile fail gets today's item (the old order, first part), no try row", rules="pending")
def e6(sim, ctx):
    _profile_world(sim)
    W.profile_tick(sim, "grid", at=clock.iso(clock.now_ts() - 6 * 86400))
    W.profile_days(sim, 4, pv=100, taps=5, start_offset=2)
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    it = coo_items(sim)
    return [("old way: one item, the first part of the old order", len(it) == 1 and "profile grid" in str(it[0].get("title")), [i.get("title") for i in it]),
            ("no one-part try recorded", not tries(sim, "profile"), tries(sim, "profile"))]


# ------------------------------------------------------------------ F. subs ladder
@scenario("F1_subs_ladder_then_new_model", "F", "subs low: traffic check first, then her Stacked page one part per try "
          "(profile picture, wallpaper, feed), then exactly one new-model card", timeout=300)
def f1(sim, ctx):
    _profile_world(sim, node="desire")
    W.insights_us(sim, 55.0)
    log = []
    for k in range(5):
        if ctx.get("owner_answers"):
            solve_open(sim, "ceo", "pick-subs-", "Vincent", "sim: done on the Stacked page")
        W.subs_read(sim, 2 + k, "fail")
        sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
        log.append({"round": k, "tries": [(x.get("try_n"), x.get("part"), x.get("verdict")) for x in tries(sim, "subs")],
                    "cards": [c.get("title") for c in sim.cards(owner="ceo")][-3:], "subs": sim.road().get("subs")})
        wait(sim, 72)
    parts = [x.get("part") for x in tries(sim, "subs") if x.get("part")]
    nm = [c for c in sim.cards() if str(c.get("key") or "").startswith("pick-newmodel-")]
    return [("Stacked parts in order, one per try", parts[:3] == ["profile picture", "wallpaper", "feed"], log),
            ("then exactly one new-model card", len(nm) == 1, log)]


@scenario("F1b_subs_ladder_owner_answers", "F", "as F1, but Vincent answers each Stacked card before the next read", timeout=300)
def f1b(sim, ctx):
    return f1(sim, {**ctx, "owner_answers": True})


@scenario("F2_subs_wrong_traffic_first", "F", "subs low and her US share under the line: fix the traffic, no Stacked change")
def f2(sim, ctx):
    _profile_world(sim, node="desire")
    W.insights_us(sim, 12.0)
    W.subs_read(sim, 2, "fail")
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    t = tries(sim, "subs")
    return [("no Stacked part changed", not any(x.get("part") for x in t), t),
            ("no card for a Stacked part", not any("Stacked" in str(c.get("title")) for c in sim.cards()), [c.get("title") for c in sim.cards()])]


@scenario("F3_old_rules_no_subs_step", "F", "rules NOT in force: no subs verdict exists; her road stays at desire (old behaviour)", rules="pending")
def f3(sim, ctx):
    _profile_world(sim, node="desire")
    W.insights_us(sim, 55.0)
    W.subs_read(sim, 2, "fail")
    sim.tick(hours=2, autopost=False, send=False, wakes=False, hourly_every=1)
    return [("no subs step, no card", not sim.road().get("subs") and not sim.cards(owner="ceo", prefix="pick-"), (sim.road().get("subs"), [c.get("key") for c in sim.cards()]))]


# ------------------------------------------------------------------ G. Stage A (the cluster is the lever)
def _stage_a(sim, code="USR_REPAIR", test="camp_SA1", acc="ig_s1"):
    import json as _json
    p = sim.state / "campaigns.json"
    d = _json.loads(p.read_text())
    d["campaigns"].append({"id": test, "name": test, "profile_id": acc, "ofm_stage": "stage_a", "stage": "stage_a",
                           "strategy_cluster": {"id": "C7", "label": "C7"}, "created": clock.iso(), "start": clock.iso(),
                           "qualification_read": {"rows": []}, "platform": "instagram"})
    p.write_text(_json.dumps(d))
    tm = _json.loads((sim.state / "test_meta.json").read_text())
    tm["tests"][test] = {"model": "M1", "by": "sim"}
    (sim.state / "test_meta.json").write_text(_json.dumps(tm))
    A = sim.mods["autoloop"]
    group = {"test_id": test, "stage": "stage_a", "account": acc, "model": "M1",
             "steps": [{"code": code, "title": "Stage A missed (views low)", "why": "views under the account baseline",
                        "proposal": {"draft": {"repair_test": {"supersedes_test_id": test}}, "next_clusters": [{"cluster_id": "C8"}]}}]}
    a = A.plan(group, group["steps"][0], A.policy()["rules"])
    return a


@scenario("G1_stage_a_fail_swaps_cluster", "G", "Stage A missed: the cluster closes for her and the next cluster follows; no repair")
def g1(sim, ctx):
    a = _stage_a(sim)
    out = None
    if a and a.get("kind") == "park":
        try:
            out = sim.mods["autoloop"].execute(a)
        except Exception as exc:  # noqa: BLE001
            out = f"error: {type(exc).__name__}: {exc}"
    camp = sim.mods["state"].get_campaign("camp_SA1") or {}
    return [("planned as a swap (park), not a repair", bool(a) and a.get("kind") == "park" and "no repair" in str(a.get("summary")), a),
            ("the cluster is closed for her only (per model)", (camp.get("failed") or {}).get("by") == "rule R2" and camp.get("parked_for") == "M1", (out, camp.get("failed"), camp.get("parked_for")))]


@scenario("G2_old_rules_stage_a_repairs", "G", "rules NOT in force: the same Stage A miss plans the USR repair (old behaviour)", rules="pending")
def g2(sim, ctx):
    a = _stage_a(sim)
    return [("old way: a repair (or a sized fix)", bool(a) and a.get("kind") in ("repair", "park") and a.get("kind") != "park" or "fix size" in str(a.get("summary")), a)]


# ------------------------------------------------------------------ H. engine (R-ENGINE-WAN)
@scenario("H1_engine_wan_and_trim", "H", "Scarlett 12 s -> Wan; 15.2 s -> Wan on a 15.0 s copy (original record kept); Vivian unaffected")
def h1(sim, ctx):
    ec1, rv1, r1 = make_reel(sim, src_s=12.0)
    ec2, rv2, r2 = make_reel(sim, src_s=15.2)
    ec3, rv3, r3 = make_reel(sim, test_id="camp_V1", src_s=15.2)
    HS = sim.mods["higgsfield_step"]
    rec2 = next((r for r in HS.load()["records"].values() if r.get("ec_id") == ec2), {})
    cfg = HS.config(HS.load())
    old = HS.choose_model(15.2, cfg, None)[0]
    return [("12 s -> wan3_0", r1.get("engine") == "wan3_0", r1.get("chosen")),
            ("15.2 s -> wan3_0 on a 15.0 s copy", r2.get("engine") == "wan3_0" and r2.get("trim_to") == 15.0, r2.get("chosen")),
            ("the original 15.2 s is kept on record", (rec2.get("source") or {}).get("original_duration_s") == 15.2, rec2.get("source")),
            ("Vivian: today's choice, no lock", r3.get("engine") == old and not (r3.get("chosen") or {}).get("lock"), (r3.get("chosen"), old))]


@scenario("H2_kling_render_refused", "H", "a Reel reported rendered on Kling for a Wan row: the attach is refused with a plain reason and nothing posts")
def h2(sim, ctx):
    ec, rv = sim.new_ec("camp_P1", src_s=12.0)
    r = sim.render(ec, rv, actual="kling4_0")
    h = sim.handoff(ec, rv, r["output"], job=r.get("job"))
    sim.tick(hours=30, hourly_every=24)
    return [("refused at attach", "refused" in h and "rendered on kling4_0" in str(h.get("refused")), h),
            ("never posted", not published(sim, rv), "")]


@scenario("H3_kling_with_person_ok", "H", "the same Kling render with Vincent's OK for that Reel: accepted and posted once")
def h3(sim, ctx):
    ec, rv = sim.new_ec("camp_P1", src_s=12.0)
    ok = {"by": "Vincent", "words": "ok kling for this one", "model": "kling4_0"}
    r = sim.render(ec, rv, actual="kling4_0", ok=ok)
    h = sim.handoff(ec, rv, r["output"], job=r.get("job"))
    sim.tick(hours=36, hourly_every=24)
    return [("chosen kling with the OK", (r.get("chosen") or {}).get("model") == "kling4_0", r.get("chosen")),
            ("attached", h.get("ok") is True, h), ("posted once", len(published(sim, rv)) == 1, sim.events[-6:])]


@scenario("H4_old_rules_engine", "H", "rules NOT in force: Scarlett 15.2 s gets today's choice, no trim, no lock", rules="pending")
def h4(sim, ctx):
    ec, rv, r = make_reel(sim, src_s=15.2)
    HS = sim.mods["higgsfield_step"]
    old = HS.choose_model(15.2, HS.config(HS.load()), None)[0]
    return [("today's choice", r.get("engine") == old and not r.get("trim_to") and not (r.get("chosen") or {}).get("lock"), r.get("chosen"))]


# ------------------------------------------------------------------ I. faults on purpose
@scenario("I01_analyst_never_answers", "I", "the Analyst never answers: the Reel waits with its reason, a second ask goes out once, then a named cause")
def i01(sim, ctx):
    sim.analyst["mode"] = "never"
    ec, rv, r = make_reel(sim)
    sim.tick(hours=72, hourly_every=24)
    WD = sim.mods.get("wake_dispatch") or sim.imp("wake_dispatch")
    asks = [it for b in sim.inbox if b.get("bot") == "analyst" for it in b.get("items") or [] if it.get("rv_id") == rv or rv in str(it.get("ref"))]
    ap = json.loads((sim.state / "autopost.json").read_text())
    aw = (ap.get("last") or {}).get("analyst_waits") or []
    import doctor as DR
    causes = DR.analyst_wait_causes(ap, clock.now_dt())
    return [("never posted", not published(sim, rv), ""),
            ("held with a reason", bool(waiting_why(sim, rv)), waiting_why(sim, rv)),
            ("over the service time is flagged", any(w.get("over_service_time") for w in aw), aw),
            ("asked again, a bounded number of times (2 to 6 wakes in 3 days), not a loop every run", 2 <= len(asks) <= 6,
             {"asks": [(it.get("id"), it.get("ref")) for it in asks], "wakes": [(b.get("bot"), b.get("event"), [(i.get("id"), i.get("ref")) for i in b.get("items") or []][:3]) for b in sim.inbox if b.get("bot") == "analyst"][:12]}),
            ("a named cause for a person", bool(causes), causes)]


@scenario("I02_analyst_late", "I", "the Analyst answers 20 h late: the Reel waits, then posts once")
def i02(sim, ctx):
    sim.analyst.update(mode="late", delay_h=20)
    ec, rv, r = make_reel(sim)
    sim.tick(hours=60, hourly_every=24)
    return [("posted once after the late answer", len(published(sim, rv)) == 1, sim.events[-5:])]


@scenario("I03_analyst_low_score", "I", "the Analyst's read is under the bar: the Reel is held with the reason, never posted")
def i03(sim, ctx):
    sim.analyst["mode"] = "low"
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=24)
    return [("never posted", not published(sim, rv), ""), ("held with the US-fit reason", "under" in str(waiting_why(sim, rv)) or "US fit" in str(waiting_why(sim, rv)), waiting_why(sim, rv))]


@scenario("I04_phone_silent_3_days", "I", "the phone sends nothing for 3 days: no verdict, no card, the gap is named")
def i04(sim, ctx):
    sim.phone["on"] = False
    sim.seed_published("camp_P1", 9)
    sim.tick(hours=72, autopost=False, send=False, wakes=False, hourly_every=12)
    ws = [v for v in sim.verdicts if v["stage"] == "production"]
    import doctor as DR
    try:
        d = DR.run(dry=True)
        txt = json.dumps(d, default=str)
    except Exception as exc:  # noqa: BLE001
        txt = f"doctor error {exc}"
    st = sim.st()
    named = "no read" in json.dumps((st.get("road") or {}).get("models", {}).get("M1", {})) or "phone" in txt.lower()
    return [("no verdict from missing reads", not any(v["verdict"] in ("pass", "fail") for v in ws), ws[-1:]),
            ("no card", not sim.cards(prefix="autoloop-prodkill"), ""),
            ("the missing phone read is named somewhere a person looks", named, (st.get("road") or {}).get("models", {}).get("M1", {}).get("production"))]


@scenario("I05_handoff_job_page", "I", "the hand-off attaches a job page instead of a video: refused with the reason; through the old unchecked path it is never posted")
def i05(sim, ctx):
    ec, rv = sim.new_ec("camp_P1")
    r = sim.render(ec, rv)
    page = f"https://bot.holeacquisition.com/bridge/jobs/{r['job']}"
    h = sim.handoff(ec, rv, page, job=r.get("job"))
    ec2, rv2 = sim.new_ec("camp_P1")
    r2 = sim.render(ec2, rv2)
    h2 = sim.handoff(ec2, rv2, f"https://bot.holeacquisition.com/bridge/jobs/{r2['job']}", job=r2.get("job"), checked=False)
    sim.tick(hours=30, hourly_every=24)
    return [("refused with the plain reason", "job page" in str(h.get("refused")), h),
            ("the unchecked attach is never posted", not published(sim, rv2), (h2, waiting_why(sim, rv2))),
            ("the unchecked one is held with a reason", bool(waiting_why(sim, rv2)), waiting_why(sim, rv2))]


@scenario("I06_two_reels_one_file", "I", "two Reels end up pointing at the same video file: it posts at most once")
def i06(sim, ctx):
    ec, rv, r = make_reel(sim)
    ec2, rv2 = sim.new_ec("camp_P2")
    sim.handoff(ec2, rv2, r["output"], job=r.get("job"))
    sim.tick(hours=36, hourly_every=24)
    n = len([x for x in sim.zernio.ledger])
    return [("the same file posted at most once", n <= 1, sim.zernio.ledger),
            ("the second Reel is held with a reason", bool(published(sim, rv2)) is False and bool(waiting_why(sim, rv2) or waiting_why(sim, rv)), (waiting_why(sim, rv), waiting_why(sim, rv2)))]


@scenario("I07_render_fails_twice_cap", "I", "the render fails twice: the 2-render cap holds, no third render, one decision card")
def i07(sim, ctx):
    ec, rv = sim.new_ec("camp_P1")
    sim.render_fail[ec] = 9
    out = [sim.render(ec, rv) for _ in range(3)]
    cap_cards = [c for c in sim.cards() if str(c.get("key") or "").startswith(f"hfcap-{ec}")]
    return [("third render refused", out[2].get("refused") == "render cap", out),
            ("only 2 paid renders", sim.renders.get(ec) == 2, sim.renders),
            ("one cap card for Vincent", len(cap_cards) == 1, [c.get("key") for c in sim.cards()])]


@scenario("I08_credits_run_out", "I", "credits run out: no render, no spend below zero, the machine does not post or stall silently")
def i08(sim, ctx):
    sim.credits = 30.0
    ec, rv, r = make_reel(sim)
    ec2, rv2 = sim.new_ec("camp_P1")
    r2 = sim.render(ec2, rv2)
    sim.tick(hours=30, hourly_every=24)
    return [("the second render is refused for credits", r2.get("refused") == "credits", r2), ("credits never below zero", sim.credits >= 0, sim.credits)]


@scenario("I09_publisher_switch_off", "I", "the publisher switch is off for one account and Stop all is on: nothing posts, held with the reason")
def i09(sim, ctx):
    PS = sim.mods["post_switch"]
    PS.pause("ig_s1", by="Elle", why="sim: checkpoint screen")
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=24)
    a = len(published(sim, rv))
    PS.stop_all(by="Vincent", why="sim: stop all")
    ec2, rv2, r2 = make_reel(sim, test_id="camp_P2")
    sim.tick(hours=36, hourly_every=24)
    q = [p for p in sim.posts() if p.get("rv_id") in (rv, rv2)]
    return [("paused account: not posted", a == 0, q), ("Stop all: nothing posted", not published(sim), q),
            ("each one is queued and held or waiting with a reason", all(p.get("status") == "queued" or p.get("error") for p in q) and q, q)]


@scenario("I10_half_written_state_files", "I", "half-written state files (scope, rule table, post switch, review) read as the safe default, never auto or passed", crash_ok=True)
def i10(sim, ctx):
    SC = sim.mods["autopilot_scope"]
    (sim.state / "autopilot_scope.json").write_text('{"models": {"M1": {"review": "au')
    mode = SC.mode_for("M1", "production")
    AP = sim.mods["autopost"]
    rg = AP._review_mode("ig_s1")
    (sim.state / "post_switch.json").write_text('{"stop_all": tr')
    PS = sim.mods["post_switch"]
    allowed = PS.allowed("ig_s1")
    (sim.state / "media_gate.json").write_text('{"on": tr')
    RP = sim.mods["reel_post"]
    mg = RP.media_gate_unset(__import__("media_gate"))
    return [("scope unreadable = manual", mode == "manual", mode), ("review scope unreadable = waits for a person", rg[0] != "auto", rg),
            ("post switch unreadable = not allowed", allowed[0] is False, allowed),
            ("media gate switch unreadable = fails closed", mg is True, mg)]


@scenario("I11_rule_table_unreadable", "I", "the rule table is unreadable: every new rule reads as not in force (old way), nothing crashes")
def i11(sim, ctx):
    (sim.state / "rules_of_record.json").write_text('{"rules": [{"id": "R-US-GA')
    A, IV, ER, AP = (sim.mods[n] for n in ("autoloop", "iterate_view", "engine_rule", "autopost"))
    window(sim, per_reel(4000, 120, 5000, 25), hours=2)
    w = last_w(sim)
    return [("gate off", A.us_gate_lines() is None and A.kpi_guide_cfg() is None, ""),
            ("pickers off", IV.rule_live("R-PERSONA-ONE") is False, ""), ("engine rule off", ER.rule_live() is False, ""),
            ("post cap off (no cap, today's behaviour)", AP.post_cap() is None, ""),
            ("the hourly run did not crash", not [e for e in sim.events if e.get("crash")], [e for e in sim.events if e.get("crash")][:1])]


@scenario("I12_unknown_model", "I", "a Reel for an account no model owns: nothing is posted for it and the scope reads manual")
def i12(sim, ctx):
    d = json.loads((sim.state / "accounts.json").read_text())
    d["profiles"].append({"id": "ig_x9", "ig_handle": "sim.x9", "platform": "instagram", "zernio_account_id": "d4" * 12})
    (sim.state / "accounts.json").write_text(json.dumps(d))
    c = json.loads((sim.state / "campaigns.json").read_text())
    c["campaigns"].append({"id": "camp_X9", "profile_id": "ig_x9", "ofm_stage": "production", "stage": "production", "qualification_read": {"rows": []}})
    (sim.state / "campaigns.json").write_text(json.dumps(c))
    import machine as MC
    MC.TEST_ACC["camp_X9"] = "ig_x9"
    ec, rv, r = make_reel(sim, test_id="camp_X9")
    sim.tick(hours=36, hourly_every=24)
    SC = sim.mods["autopilot_scope"]
    MC.TEST_ACC.pop("camp_X9", None)
    return [("scope manual for an unknown model", SC.mode_for("M9", "production") == "manual", ""),
            ("not posted", not published(sim, rv), waiting_why(sim, rv))]


@scenario("I13_clock_jumps_midnight_ict_utc", "I", "the clock jumps over midnight and over the ICT/UTC day edge: no double post, no double count")
def i13(sim, ctx):
    rvs = [make_reel(sim)[1] for _ in range(3)]
    clock.set_now(clock.now_ts() + 16.5 * 3600)    # 16:30Z = 23:30 ICT
    sim.tick(hours=1, hourly_every=1)
    clock.advance(hours=1)                         # over the ICT midnight
    sim.tick(hours=1, hourly_every=1)
    clock.advance(hours=6.75)                      # over the UTC midnight
    sim.tick(hours=30, hourly_every=6)
    return [("each Reel at most once", all(len(published(sim, r)) <= 1 for r in rvs), [len(published(sim, r)) for r in rvs])]


@scenario("I14_hourly_twice_and_overlap", "I", "the hourly run twice in the same hour, and two runs at once: no duplicate card, post, try or spend")
def i14(sim, ctx):
    window(sim, per_reel(4000, 36, 500, 35), hours=1)
    A = sim.mods["autoloop"]
    n_cards = len(sim.cards())
    r2 = A.run(dry=False)
    import fcntl
    with open(A.LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r3 = A.run(dry=False)
    AP = sim.mods["autopost"]
    with open(AP.RUN_LOCK, "a+") as rl:
        fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r4 = AP.run(dry=False)
    return [("second run in the same hour adds no card", len(sim.cards()) == n_cards, (n_cards, len(sim.cards()))),
            ("an overlapping hourly run is skipped", r3.get("skipped") == "already running", r3),
            ("an overlapping posting run is skipped", r4.get("skipped") == "already running", r4)]


@scenario("I15_zernio_no_reply", "I", "Zernio gives no reply on a post: it is never resent automatically (it may be live)")
def i15(sim, ctx):
    sim.zernio.mode = "no_reply"
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=24)
    rows = [p for p in sim.posts() if p.get("rv_id") == rv]
    return [("one post row, status unknown, never resent", len(rows) == 1 and rows[0].get("status") == "unknown", rows),
            ("the reason is on the row", bool(rows and rows[0].get("error")), rows)]


@scenario("I16_transcript_drift", "I", "the transcript check flags drift: held with the reason until a newer read says transcript-ok")
def i16(sim, ctx):
    sim.transcript_mode = "drift"
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=24)
    return [("never posted on drift", not published(sim, rv), ""), ("held with the transcript reason", "transcript" in str(waiting_why(sim, rv)), waiting_why(sim, rv))]


# ------------------------------------------------------------------ M. more than one model
def add_model(sim, mid, name, status="live", code=None, set_auto=True):
    """A model with one Instagram account and one Production Test (models.json, accounts.json, campaigns, test_meta)."""
    import machine as MC
    acc, tid = f"ig_{mid.lower()}", f"camp_{mid}"
    zid = (code or ("e" + mid[-1]))[:2].rjust(2, "e") * 12
    st = sim.state
    m = json.loads((st / "models.json").read_text())
    m["models"][mid] = {"id": mid, "name": name, "status": status, "goal_month_usd": 5000.0, "team": {"executor": "grok"},
                        "codes": {"face": "balanced", "build": "curvy"},
                        "workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {}}]}, "created": clock.iso()}
    m["accounts"][acc] = {"model": mid, "by": "Vincent", "at": clock.iso()}
    (st / "models.json").write_text(json.dumps(m))
    a = json.loads((st / "accounts.json").read_text())
    a["profiles"].append({"id": acc, "ig_handle": f"sim.{acc}", "handle": f"sim.{acc}", "platform": "instagram",
                          "zernio_account_id": zid, "archived": False})
    (st / "accounts.json").write_text(json.dumps(a))
    c = json.loads((st / "campaigns.json").read_text())
    c["campaigns"].append({"id": tid, "name": tid, "profile_id": acc, "ofm_stage": "production", "stage": "production",
                           "strategy_cluster": "C2", "created": clock.iso(), "start": clock.iso(), "platform": "instagram",
                           "qualification_read": {"rows": []}})
    (st / "campaigns.json").write_text(json.dumps(c))
    tm = json.loads((st / "test_meta.json").read_text())
    tm["tests"][tid] = {"model": mid, "by": "sim"}
    (st / "test_meta.json").write_text(json.dumps(tm))
    MC.TEST_ACC[tid], MC.ACC_MODEL[acc], MC.ZID[acc] = acc, mid, zid
    if set_auto:
        SC = sim.mods["autopilot_scope"]
        for stg in SC.STAGES:
            SC.set_mode(mid, stg, "auto", "Vincent", override="sim: same modes as the others")
    sim.face_body0 = sim.face_body()
    return acc, tid


def fair_run(sim, tests, per_day_total, days=3, drain_days=3):
    """A fake Producer finishing `per_day_total` Reels a day in all, taking the models in turn (the real Producer's pick order is the
    bot's, from the bridge queue: not simulable), then the REAL post path. Per model: posted per day, longest wait, still waiting."""
    from datetime import datetime
    made, t_ready = {t: 0 for t in tests}, {}
    k, carry = 0, 0.0
    for day in range(days + drain_days):
        if day < days:
            carry += per_day_total
            n, carry = int(carry), carry - int(carry)
            for _ in range(n):
                t = tests[k % len(tests)]
                k += 1
                ec, rv, r = make_reel(sim, test_id=t)
                if r.get("output"):
                    made[t] += 1
                    t_ready[rv] = (t, clock.now_ts())
        sim.tick(hours=24, hourly=False, step_h=2)
    per, wait = {t: {} for t in tests}, {t: 0.0 for t in tests}
    for p in sim.posts():
        if p.get("status") != "published" or p.get("seeded") or p.get("rv_id") not in t_ready:
            continue
        t, t0 = t_ready[p["rv_id"]]
        pub = str(p.get("published_at") or p.get("sent_at"))
        ts = datetime.fromisoformat(pub.replace("Z", "+00:00")).timestamp()
        per[t][pub[:10]] = per[t].get(pub[:10], 0) + 1
        wait[t] = max(wait[t], (ts - t0) / 3600)
    left = {t: made[t] - sum(per[t].values()) for t in tests}
    return made, per, {t: round(w, 1) for t, w in wait.items()}, left


def add_account(sim, mid, acc, tid, code):
    """ap1129 L1: one more Instagram account (and its Production Test) for a model already in the world."""
    import machine as MC
    zid = (code * 12)[:24]
    st = sim.state
    m = json.loads((st / "models.json").read_text())
    m["accounts"][acc] = {"model": mid, "by": "Vincent", "at": clock.iso()}
    (st / "models.json").write_text(json.dumps(m))
    a = json.loads((st / "accounts.json").read_text())
    a["profiles"].append({"id": acc, "ig_handle": f"sim.{acc}", "handle": f"sim.{acc}", "platform": "instagram",
                          "zernio_account_id": zid, "archived": False})
    (st / "accounts.json").write_text(json.dumps(a))
    c = json.loads((st / "campaigns.json").read_text())
    c["campaigns"].append({"id": tid, "name": tid, "profile_id": acc, "ofm_stage": "production", "stage": "production",
                           "strategy_cluster": "C2", "created": clock.iso(), "start": clock.iso(), "platform": "instagram",
                           "qualification_read": {"rows": []}})
    (st / "campaigns.json").write_text(json.dumps(c))
    tm = json.loads((st / "test_meta.json").read_text())
    tm["tests"][tid] = {"model": mid, "by": "sim"}
    (st / "test_meta.json").write_text(json.dumps(tm))
    MC.TEST_ACC[tid], MC.ACC_MODEL[acc], MC.ZID[acc] = acc, mid, zid
    return acc, tid


def _fair(sim, n_models, per_day_total, tests=None):
    tests = list(tests or ["camp_P1", "camp_V1"])
    for i in range(n_models - 2):
        tests.append(add_model(sim, f"M{i + 3}", f"Sim{i + 3}", code=f"f{i}")[1])
    made, per, wait, left = fair_run(sim, tests, per_day_total)
    tot = {t: sum(per[t].values()) for t in tests}
    starved = [t for t in tests if made[t] and tot[t] == 0]
    share_ok = max(tot.values()) - min(tot.values()) <= max(2, 0.34 * max(tot.values()))
    return [("every model got Reels posted (none starved)", not starved, {"made": made, "posted": tot}),
            ("each model's share is about even", share_ok, {"posted_per_model_per_day": per}),
            ("all finished Reels posted within the run (no backlog left)", not any(left.values()),
             {"still_waiting": left, "longest_wait_h": wait})]


@scenario("M1a_two_models_today_pace", "M", "two live models share the one Producer at today's measured pace (45 finished in 14 days, about 3.2 a day in all)", timeout=500)
def m1a(sim, ctx):
    return _fair(sim, 2, 45 / 14)


@scenario("M1b_two_models_plan_pace", "M", "two live models at plan pace (4 Reels per account per day; 2 accounts each = 16 a day in all)", timeout=700)
def m1b(sim, ctx):
    # ap1129 L1 (Nov 29): the scenario was wrong, not the code. It sent all 16 a day through ONE Test per model (camp_P1 -> ig_s1,
    # camp_V1 -> ig_v1), so 8 a day landed on one account, over the 4-a-day account cap (R-POST-CAP / R-PACE), and the backlog it
    # reported was the cap working. Plan pace is 4 per account on 2 accounts per model: Scarlett on ig_s1 + ig_s2 (camp_P1, camp_P2),
    # Vivian on ig_v1 + a second account ig_v2 (camp_V2). It now tests what it says: nothing piles up when the accounts have room.
    add_account(sim, "M2", "ig_v2", "camp_V2", "d4")
    return _fair(sim, 2, 16, tests=["camp_P1", "camp_P2", "camp_V1", "camp_V2"])


@scenario("M1c_four_models_today_pace", "M", "four live models share the one Producer at today's pace", timeout=600)
def m1c(sim, ctx):
    return _fair(sim, 4, 45 / 14)


@scenario("M1d_four_models_plan_pace", "M", "four live models at plan pace (16 Reels a day in all, one Test each)", timeout=800)
def m1d(sim, ctx):
    return _fair(sim, 4, 16)


@scenario("M2_new_model_mid_test", "M", "a new model launched while Scarlett is mid-test: her Reels go card -> render -> checks -> post -> read "
          "-> hourly judge; and which modes does a new model get", timeout=500)
def m2(sim, ctx):
    sim.seed_published("camp_P1", 6)   # Scarlett mid-window
    acc, tid = add_model(sim, "M3", "Nova", set_auto=False)
    SC = sim.mods["autopilot_scope"]
    modes_new = {s: SC.mode_for("M3", s) for s in SC.STAGES}
    modes_old = {s: SC.mode_for("M1", s) for s in SC.STAGES}
    rvs = [make_reel(sim, test_id=tid)[1] for _ in range(9)]
    good = per_reel(4000, 120, 5000, 38)
    sim.tick(hours=24 * 5, hourly_every=24, step_h=2, outcome=good)
    sim.tick(hours=24 * 4, hourly_every=12, step_h=2, outcome=good)
    posted_new = [r for r in rvs if published(sim, r)]
    ws = [v for v in sim.verdicts if v["model"] == "M3"]
    return [("her Reels posted (all 9, each once)", len(posted_new) == 9,
             (len(posted_new), [waiting_why(sim, r) for r in rvs if not published(sim, r)][:2])),
            ("her window is judged by the hourly run", any(v["verdict"] in ("pass", "fail") for v in ws), (sim.road("M3").get("production"), ws[-1:])),
            # ap1129 L1 (Nov 29): the expectation was wrong, not the code. Owner rule (R-NEW-MODEL-AUTO, D4): a new model starts on
            # auto at every step from the day she is added, but scale stays manual (Vincent's call); the old models keep their modes.
            ("she gets the live models' modes without anyone setting them, except scale, which stays manual",
             modes_new == {s: ("manual" if s == "scale" else modes_old[s]) for s in SC.STAGES} and modes_new.get("scale") == "manual",
             {"new": modes_new, "others": modes_old})]


def _wrong_model(sim, enforce):
    import sqlite3
    MI = sim.imp("model_iso")
    if enforce:
        (sim.state / "model_iso.json").write_text(json.dumps({"mode": "enforce"}))
    ec1, rv1 = sim.new_ec("camp_P1")
    r = sim.render(ec1, rv1)                          # a bridge job made for Scarlett
    q = Path(str(MI.QUEUE_DB))
    q.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(q))
    db.execute("create table if not exists jobs (job_id text primary key, payload text)")
    db.execute("insert or replace into jobs values (?, ?)", (r["job"], json.dumps({"model_id": "M1", "account": "ig_s1"})))
    db.commit()
    db.close()
    ec2, rv2 = sim.new_ec("camp_V1")                  # Vivian's Test and account
    h = sim.handoff(ec2, rv2, r["output"], job=r["job"])
    sim.tick(hours=36, hourly_every=24)
    log = sim.state / "model_iso_log.jsonl"
    return [("the attach path refuses another model's render", "refused" in h, h),
            ("never posted on the other model's account", not published(sim, rv2),
             {"model_iso_mode": MI.mode(), "logged": log.read_text()[-300:] if log.exists() else None, "held": waiting_why(sim, rv2)})]


@scenario("M3a_wrong_model_post_today", "M", "IDENTITY MIX-UP, today's switch (model_iso mode log): Scarlett's rendered Reel attached to Vivian's Test/account")
def m3a(sim, ctx):
    return _wrong_model(sim, enforce=False)


@scenario("M3b_wrong_model_post_enforce", "M", "IDENTITY MIX-UP with model_iso switched to enforce: the same attach")
def m3b(sim, ctx):
    return _wrong_model(sim, enforce=True)


@scenario("M3c_identity_for_job", "M", "IDENTITY: which model (and identity pictures) a render row gets when the job's fields disagree or her pictures are missing")
def m3c(sim, ctx):
    HS, M = sim.mods["higgsfield_step"], sim.mods["models"]
    d = M.load()
    try:
        a = HS.model_of({"model_id": "M1", "account": "ig_v1"})      # job says Scarlett, account is Vivian's
    except Exception as exc:  # noqa: BLE001  a refusal is the right answer
        a = f"refused: {type(exc).__name__}: {exc}"
    b = M.of_job({"marketing_test": "camp_P1", "account": "ig_v1"})  # Scarlett's Test on Vivian's account
    refs_v = HS.identity_refs("M2")
    ok_v = M.can_generate("M2", d)
    try:
        nm = HS.model_of({"account": "ig_unknown"})
    except Exception as exc:  # noqa: BLE001
        nm = f"refused: {type(exc).__name__}: {exc}"
    return [("a job whose model and account disagree is refused, not silently one of them", a not in ("M1", "M2"),
             {"model_of(model_id M1, account Vivian's)": a, "of_job(Scarlett's Test, Vivian's account)": b}),
            ("Vivian with no pictures on the server: nothing is generated for her", ok_v[0] is False, ok_v),
            ("her identity pictures are her own folder, never Scarlett's", all("/M2/" in str(x) for x in refs_v), refs_v),
            ("an account of no model: nothing is generated", str(nm).startswith("refused"), nm)]


@scenario("M4_one_model_failure_isolated", "M", "Scarlett's accounts banned (archived), her sources empty: Vivian's Reels still post and her window is judged", timeout=500)
def m4(sim, ctx):
    a = json.loads((sim.state / "accounts.json").read_text())
    for p in a["profiles"]:
        if p["id"] in ("ig_s1", "ig_s2"):
            p["archived"] = True
    (sim.state / "accounts.json").write_text(json.dumps(a))
    (sim.state / "sourcing.json").write_text(json.dumps({"reels": {}, "handles": {}}))
    s_rvs = [make_reel(sim, test_id="camp_P1")[1] for _ in range(2)]
    v_rvs = [make_reel(sim, test_id="camp_V1")[1] for _ in range(4)]
    sim.seed_published("camp_V1", 9)
    sim.tick(hours=24 * 3, hourly_every=12, step_h=2, outcome=per_reel(4000, 120, 5000, 38))
    vv = [v for v in sim.verdicts if v["model"] == "M2"]
    return [("Scarlett's Reels are not posted on the banned accounts", not any(published(sim, r) for r in s_rvs), [waiting_why(sim, r) for r in s_rvs]),
            ("Vivian's Reels still post", sum(1 for r in v_rvs if published(sim, r)) >= 3, [waiting_why(sim, r) for r in v_rvs if not published(sim, r)]),
            ("Vivian's window is still judged", any(v["verdict"] in ("pass", "fail") for v in vv), vv[-1:])]


@scenario("M5_one_account_two_models", "M", "PHONE/ACCOUNT MAP: try to put one account on two models, then queue Scarlett's Reel to it")
def m5(sim, ctx):
    M = sim.mods["models"]
    try:
        M.set_account("ig_v1", "Vincent", model="M1")   # Vivian's account moved to Scarlett while Vivian's Test still runs on it
        r1 = "set"
    except Exception as exc:  # noqa: BLE001
        r1 = f"refused: {exc}"
    d = M.load()
    owners = [mid for mid in d["models"] if (d["accounts"].get("ig_v1") or {}).get("model") == mid]
    ec, rv, r = make_reel(sim, test_id="camp_V1")      # Vivian's Test (test_meta M2) on the account now Scarlett's
    sim.tick(hours=36, hourly_every=24)
    return [("one account has exactly one model on record", len(owners) == 1, {"set_account": r1, "owners": owners}),
            ("a Vivian Reel is never posted on the account now Scarlett's", not published(sim, rv),
             {"held": waiting_why(sim, rv), "model_iso_mode": sim.imp("model_iso").mode()})]


# ------------------------------------------------------------------ self-check: the simulator can go red
@scenario("Z1_selfcheck_analyst_passes_bad", "Z", "SELF-CHECK: the fake Analyst passes a Reel the checks should hold (transcript drift) "
          "and the post check is broken on purpose in the copy: J2 must go red", expect_invariant_fail=["J2"])
def z1(sim, ctx):
    sim.transcript_mode = "drift"
    RP = sim.mods["reel_post"]
    orig = RP.check

    def broken(*a, **k):   # break the rule on purpose INSIDE the copy: the drift blocker is dropped
        r = orig(*a, **k)
        r["blockers"] = [b for b in r.get("blockers") or [] if "transcript" not in b]
        r["ok"] = not r["blockers"]
        return r
    RP.check = broken
    ec, rv, r = make_reel(sim)
    sim.tick(hours=36, hourly_every=24)
    return [("the broken copy posted it (so J2 should be red)", bool(published(sim, rv)), "")]


@scenario("Z2_selfcheck_picker_repeats_failed_look", "Z", "SELF-CHECK: a stubbed picker repeats the failed look and makes a second card for one "
          "decision: J6 must go red", expect_invariant_fail=["J6", "J6b"])
def z2(sim, ctx):
    P = sim.mods["problems"]
    P.log(title="sim: persona try 2 of 3: change her outfit?", owner="ceo", raised_by="sim stub picker", kind="decision", details="stub", key="pick-persona-M1-t2-outfit-gym")
    d = json.loads((sim.state / "problems.json").read_text())
    dup = dict(d["problems"][-1], id="PRB-SIMDUP", key="pick-persona-M1-t2-outfit-gym")
    d["problems"].append(dup)   # the stub writes the same decision twice (what a broken picker would do)
    (sim.state / "problems.json").write_text(json.dumps(d))
    sim.check_invariants("stub picker")
    return [("the duplicate is there", len([p for p in sim.problems() if p.get("key") == "pick-persona-M1-t2-outfit-gym"]) == 2, "")]


# ------------------------------------------------------------------ K. long runs (seeded)
def _long_runs(opts):
    if any(s["group"] == "K" for s in SCENARIOS):
        return
    n = int(opts.get("seeds") or 20)
    seeds = [opts["seed"]] if opts.get("seed") is not None else list(range(1, n + 1))
    days = int(opts.get("days") or 60)
    for sd in seeds:
        SCENARIOS.append({"id": f"K_seed{sd:02d}_{days}d", "group": "K", "what": f"{days} simulated days, seed {sd}: random outcomes and faults",
                          "run": (lambda sim, ctx, sd=sd, days=days: long_run(sim, sd, days)), "timeout": 120 + days * 25})


FAULTS = ("analyst_never", "analyst_late", "phone_off", "zernio_500", "render_fail", "stop_all", "drift", "low_score")


def long_run(sim, seed: int, days: int):
    rng = random.Random(seed)
    stuck_days, last_progress, log = 0, None, []
    made = 0
    for day in range(days):
        fault = rng.choice(FAULTS + ("none",) * 4)
        sim.analyst.update(mode="answer", delay_h=0)
        sim.phone["on"] = True
        sim.zernio.mode = "ok"
        sim.transcript_mode = "match"
        PS = sim.mods["post_switch"]
        if fault == "analyst_never":
            sim.analyst["mode"] = "never"
        elif fault == "analyst_late":
            sim.analyst.update(mode="late", delay_h=rng.choice((6, 14, 30)))
        elif fault == "phone_off":
            sim.phone["on"] = False
        elif fault == "zernio_500":
            sim.zernio.mode = "http_error"
        elif fault == "stop_all":
            try:
                PS.stop_all(by="Vincent", why=f"sim day {day}")
            except Exception:  # noqa: BLE001
                pass
        elif fault == "drift":
            sim.transcript_mode = "drift"
        elif fault == "low_score":
            sim.analyst["mode"] = "low"
        for _ in range(rng.choice((1, 2, 3))):
            ec, rv = sim.new_ec(rng.choice(("camp_P1", "camp_P2")), src_s=rng.choice((9.0, 12.0, 14.5, 15.4, 18.0)))
            if fault == "render_fail":
                sim.render_fail[ec] = 1
            r = sim.render(ec, rv)
            if r.get("failed"):
                r = sim.render(ec, rv)
            if r.get("output"):
                sim.handoff(ec, rv, r["output"], job=r.get("job"))
            made += 1
        good = rng.random() < 0.5
        sim.phone.update(us=rng.choice((None, 22.0, 33.0, 41.0)), reach=4000, views=rng.choice((300, 600, 1500)),
                         pv=rng.choice((20, 60, 120)) if good else rng.choice((10, 30)))
        sim.stacked["net_by_test"] = {"camp_P1": rng.choice((0, 0, 50.0, 3000.0))}
        sim.tick(hours=24, hourly=(day % 2 == 1), hourly_every=24, step_h=12, wakes=True)   # K: 2 passes a day, the hourly run every 2nd day
        sim.check_invariants("day")
        if fault == "stop_all":
            try:
                PS.resume_all(by="Vincent", why=f"sim day {day} resume")
            except Exception:  # noqa: BLE001
                pass
        posts = len(sim.zernio.ledger)
        ap = json.loads((sim.state / "autopost.json").read_text())
        held = {rv: rec.get("waiting") for rv, rec in (ap.get("rvs") or {}).items() if isinstance(rec, dict) and rec.get("waiting")}
        sig = (posts, len(sim.verdicts), len(sim.cards()), len(held))
        if sig == last_progress and not held:
            stuck_days += 1
        else:
            stuck_days = 0
        last_progress = sig
        log.append({"day": day, "fault": fault, "posts": posts, "held": len(held), "cards": len(sim.cards())})
        if stuck_days > 1:
            break
    unreasoned = [rv for rv, rec in (json.loads((sim.state / "autopost.json").read_text()).get("rvs") or {}).items()
                  if isinstance(rec, dict) and rec.get("waiting_at") and not rec.get("waiting")]
    return [("never stuck silently for more than a day (progress or a named hold every day)", stuck_days <= 1, log[-5:]),
            ("every hold has a reason", not unreasoned, unreasoned[:5]),
            ("made progress: Reels posted", len(sim.zernio.ledger) > 0, log[-3:])]


# ap1129 SLOT: the slot plan scenarios (group S)
import scenarios_slot  # noqa: E402,F401
