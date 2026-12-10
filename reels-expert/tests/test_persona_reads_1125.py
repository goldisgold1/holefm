"""upbank-1125 Task 5.2: the two reads per persona version (one half at a time) + the drop rule (owner, Nov 25).

PROBE (live, read-only, Nov 25 09:45 UTC; /root/hudv2/upbank1125/t52_probe*.txt), funnel_period custom 2026-11-18..24:
  @scarlett.rose.i not applicable (all None); @scarlett.isz.rose: views None, reach None, profile_visits None, link_taps 7,
  bridge_visits 4, bridge_clicks 4, stacked_visitors 4, subscribers 0.  => views / reach / profile_visits come back EMPTY in a custom
  window (they need the Insights phone or Elle's manual read).
  Second probe: Zernio account insights for the same account + week: profile_views 363, reach 494, website_clicks 7 (all filled).
  => an account-level profile-views number EXISTS (Q14): built as a second source behind switch profile_views_zernio (off until
  Vincent says; it counts every profile view, not only Reel-driven ones).

 Q1 a Reel-half version is judged only on profile visits per reach; taps are shown greyed as "held"
 Q2 a profile-half version is judged only on link taps per profile visit
 Q3 68 visits -> "not enough data: 68 of 200", no verdict
 Q3b taps = Instagram link taps; bridge visits sit beside as a cross-check, never the judge
 Q3c the bridge card gate is frozen until taps per visit pass, then judged on 100+ bridge visits
 Q3e a window is cut at the next version's start day
 Q4 accounts on different versions are never pooled
 Q6 a read that beats the version before is "kept"; worse -> "go back"
 Q7 expected verdict from the last-14-day pace; 16 visits a week -> ~12 weeks, slow; 110 a week -> ~2 weeks
 Q8 40 sticker taps + 100 bridge visits -> cross-check 60, card gate mixed; with the Story's own bridge link the bio visits are used as-is
 Q9 a Reel-half read under 3,000 reach or under 9 read Reels stays "not enough data"
 D1 drop: profile visits fail on every Reel-half version (setting persona_versions_before_drop, default 3)
 D2 drop: visits pass but subscribers fail on every persona version with the profile fixed and the offer held
 D3 bio taps / bridge numbers never trigger a drop; 2 failed versions with the setting at 3 -> no drop
 D4 the setting is read from state/upstream.json settings.persona_versions_before_drop
 Z1 the Zernio second source is used only with switch profile_views_zernio on
Usage: python tests/test_persona_reads_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="pr-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["PERSONA_READS_FILE"] = str(TMP / "persona_reads.json")
(TMP / "upstream.json").write_text(json.dumps({"switches": {}, "settings": {}}))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import persona_reads as PR  # noqa: E402
import upstream_switches as US  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


REEL = {"n": 2, "half": "reel", "accounts": [{"profile_id": "A", "from_day": "2026-11-01", "until_day": None}]}
PROF = {"n": 3, "half": "profile", "accounts": [{"profile_id": "B", "from_day": "2026-11-01", "until_day": None}]}
r = PR.read(REEL, {"reach": 4000, "profile_visits": 120, "link_taps": 30}, reels_read=12)
check("Q1 Reel half judged on profile visits per reach", r["judge"] == "profile visits per reach" and r["value"] == round(120 / 4000, 4)
      and r["verdict"] == "pass", r)
check("Q1b taps shown greyed as held", any(g["name"] == "link taps per profile visit" and g.get("held") for g in r["held"]), r.get("held"))
r = PR.read(PROF, {"profile_visits": 250, "link_taps": 90, "bridge_visits": 70, "bridge_clicks": 60})
check("Q2 profile half judged on link taps per profile visit", r["judge"] == "link taps per profile visit" and r["value"] == round(90 / 250, 4), r)
r = PR.read(PROF, {"profile_visits": 68, "link_taps": 20})
check("Q3 68 visits -> not enough data: 68 of 200", r["verdict"] is None and "68 of 200" in r["note"], r)
r = PR.read(PROF, {"profile_visits": 250, "link_taps": 90, "bridge_visits": 70, "bridge_clicks": 60})
check("Q3b bridge visits are a cross-check, never the judge", r["cross_check"]["bridge_visits"] == 70 and r["judge"] != "bridge visits", r)
g = r["next_gates"][0]
check("Q3c card gate open after taps pass, needs 100 bridge visits", g["name"] == "bridge card taps per bridge visit" and not g["frozen"]
      and g["need"] == 100 and g["verdict"] is None, g)
r2 = PR.read(PROF, {"profile_visits": 250, "link_taps": 20, "bridge_visits": 170, "bridge_clicks": 160})
check("Q3c2 card gate frozen while taps per visit fail", r2["verdict"] == "fail" and r2["next_gates"][0]["frozen"], r2["next_gates"][0])
# Q3e window cut
w = PR.window({"profile_id": "A", "from_day": "2026-11-01", "until_day": "2026-11-10"}, "2026-11-25")
check("Q3e window cut at the next version's day", w == ("2026-11-01", "2026-11-09"), w)
check("Q3e2 open window runs to today", PR.window({"profile_id": "A", "from_day": "2026-11-01", "until_day": None}, "2026-11-25") == ("2026-11-01", "2026-11-25"))
check("Q3e3 profile window not started -> None", PR.window({"profile_id": "B", "from_day": None}, "2026-11-25") is None)
# Q4 pooling
vals = {"A": {"profile_visits": 100, "link_taps": 40}, "B": {"profile_visits": 100, "link_taps": 10}, "C": {"profile_visits": 100, "link_taps": 50}}
pooled = PR.pool({"accounts": [{"profile_id": "A"}, {"profile_id": "C"}]}, vals)
check("Q4 only the version's own accounts pooled", pooled == {"profile_visits": 200, "link_taps": 90}, pooled)
# Q6
check("Q6 better than the version before -> kept", PR.compare({"value": 0.012, "verdict": "fail"}, {"value": 0.02, "verdict": "fail"}) == "kept")
check("Q6b worse -> go back", PR.compare({"value": 0.02}, {"value": 0.012, "verdict": "fail"}) == "go back")
check("Q6c no earlier read -> None", PR.compare(None, {"value": 0.02}) is None)
# Q7
e = PR.expected_verdict("profile", have=0, per_week=16, today="2026-11-25")
check("Q7 16 visits a week -> ~12 weeks, slow", e["slow"] and 80 <= e["days"] <= 90, e)
e = PR.expected_verdict("profile", have=0, per_week=110, today="2026-11-25")
check("Q7b 110 a week -> ~2 weeks, not slow", not e["slow"] and 12 <= e["days"] <= 14, e)
check("Q7c no pace -> no date", PR.expected_verdict("reel", have=0, per_week=0, today="2026-11-25")["date"] is None)
# Q8 sticker split
r = PR.read(PROF, {"profile_visits": 250, "link_taps": 90, "bridge_visits": 100, "bridge_clicks": 95}, sticker_taps=40)
check("Q8 cross-check = bridge visits - sticker taps", r["cross_check"]["bio_bridge_visits"] == 60, r["cross_check"])
check("Q8b card gate marked mixed (stickers 40%)", r["next_gates"][0].get("mixed") is True and r["next_gates"][0]["sticker_share"] == 0.4,
      r["next_gates"][0])
r = PR.read(PROF, {"profile_visits": 250, "link_taps": 90, "bridge_visits": 100, "bridge_clicks": 95}, sticker_taps=40, story_link_visits=35)
check("Q8c with the Story's own bridge link: bio visits as-is, not mixed", r["cross_check"]["bio_bridge_visits"] == 100
      and not r["next_gates"][0].get("mixed") and r["cross_check"]["story_link_visits"] == 35, r["cross_check"])
# Q9
check("Q9 Reel half under 3,000 reach -> not enough data", PR.read(REEL, {"reach": 2500, "profile_visits": 90}, reels_read=12)["verdict"] is None)
check("Q9b under 9 read Reels -> not enough data", PR.read(REEL, {"reach": 5000, "profile_visits": 200}, reels_read=6)["verdict"] is None)
# D drop rule
fail_reel = lambda n: {"n": n, "half": "reel", "read": {"verdict": "fail", "value": 0.01}}  # noqa: E731
pass_reel = lambda n: {"n": n, "half": "reel", "read": {"verdict": "pass", "value": 0.03, "next_gates": []}}  # noqa: E731
d = PR.drop_status([{"n": 1, "half": "first"}, fail_reel(2), fail_reel(3), fail_reel(4)])
check("D1 visits fail on 3 Reel-half versions -> drop", d["drop"] and "profile visits" in d["why"], d)
d = PR.drop_status([{"n": 1, "half": "first"}, fail_reel(2), fail_reel(3)])
check("D3 2 failed with the setting at 3 -> no drop", not d["drop"], d)
subs_fail = lambda n, h: {"n": n, "half": h, "offer_held": True, "read": {"verdict": "pass", "value": 0.03,  # noqa: E731
                                                                          "next_gates": [{"name": "subscribers per arrival", "verdict": "fail"}]}}
d = PR.drop_status([{"n": 1, "half": "first"}, subs_fail(2, "reel"), subs_fail(3, "profile"), subs_fail(4, "reel")])
check("D2 visits pass but subscribers fail on 3 versions, profile fixed + offer held -> drop", d["drop"] and "subscri" in d["why"], d)
taps_fail = lambda n: {"n": n, "half": "profile", "offer_held": True, "read": {"verdict": "fail", "value": 0.05,  # noqa: E731
                                                           "next_gates": [{"name": "bridge card taps per bridge visit", "verdict": "fail"}]}}
d = PR.drop_status([{"n": 1, "half": "first"}, taps_fail(2), taps_fail(3), taps_fail(4), taps_fail(5)])
check("D3b bio taps / bridge fails never drop", not d["drop"], d)
(TMP / "upstream.json").write_text(json.dumps({"switches": {}, "settings": {"persona_versions_before_drop": 2}}))
US.forget()
check("D4 setting read from upstream.json (2)", PR.versions_before_drop() == 2 and PR.drop_status([fail_reel(2), fail_reel(3)])["drop"])
(TMP / "upstream.json").write_text(json.dumps({"switches": {}, "settings": {}}))
US.forget()
check("D4b default 3", PR.versions_before_drop() == 3)
# Z1
calls = []
PR.ZERNIO_HOOK = lambda zid, a, b: (calls.append(zid), {"profile_views": 363, "reach": 494})[1]
v = PR.second_source("ig_zernio_6ac074bc5e8dfee7dca46e28", "2026-11-18", "2026-11-24", {"link_taps": 7})
check("Z1 switch off: no Zernio call, values unchanged", calls == [] and v == {"link_taps": 7}, (calls, v))
(TMP / "upstream.json").write_text(json.dumps({"switches": {"profile_views_zernio": True}}))
US.forget()
v = PR.second_source("ig_zernio_6ac074bc5e8dfee7dca46e28", "2026-11-18", "2026-11-24", {"link_taps": 7, "profile_visits": None})
check("Z1b switch on: empty visits + reach filled from Zernio, marked", v["profile_visits"] == 363 and v["reach"] == 494
      and v.get("source_profile_visits") == "zernio account profile views", v)
v = PR.second_source("ig_zernio_6ac074bc5e8dfee7dca46e28", "2026-11-18", "2026-11-24", {"profile_visits": 50, "reach": 900})
check("Z1c a phone / manual read is never overwritten", v["profile_visits"] == 50 and v["reach"] == 900, v)
# Q5 a test is tied to the persona version its account carried on its start day (derived, never stored)
MV = {"name": "Scarlett", "status": "live", "workshop": {"persona_versions": [
    {"n": 1, "half": "first", "accounts": [{"profile_id": "A", "from_day": "2026-10-01", "until_day": "2026-11-10"}]},
    {"n": 2, "half": "reel", "accounts": [{"profile_id": "A", "from_day": "2026-11-10", "until_day": None}]}]}}
check("Q5 version on the test's start day", PR.version_at(MV, "A", "2026-11-05") == {"persona_version": 1, "half": "First version"}
      and PR.version_at(MV, "A", "2026-11-12") == {"persona_version": 2, "half": "Reel look"}, (PR.version_at(MV, "A", "2026-11-05"), PR.version_at(MV, "A", "2026-11-12")))
check("Q5b no version on record -> {}", PR.version_at(MV, "Z", "2026-11-12") == {})
import cluster_bank as CB  # noqa: E402
camp = [{"id": "camp_1", "profile_id": "A", "ofm_stage": "stage_a", "strategy_cluster": "NC30", "created_at": "2026-11-12T00:00:00Z", "failed": True}]
md = {"models": {"M1": MV}, "accounts": {"A": {"model": "M1"}}}
sq = CB.squares(camp, md, {"discovered": {"NC30": {"name": "x"}}}, {}, {}, {}, accounts=[{"profile_id": "A", "model": "M1"}])
t0 = next(r for r in sq["rows"] if r["cluster"] == "NC30")["cells"]["M1"]["tests"][0]
check("Q5c squares test rows carry persona version + half", t0.get("persona_version") == 2 and t0.get("half") == "Reel look", t0)
# R refresh (the one writer: state/persona_reads.json), funnel stubbed
from datetime import datetime, timezone  # noqa: E402
import market_workshop as MW  # noqa: E402
import profile_setup as PSU  # noqa: E402
calls = []


def fun(a, b):
    calls.append((a, b))
    return {"A": {"reach": 5000, "profile_visits": 150, "posts": 10, "link_taps": 9}, "B": {"profile_visits": 80, "link_taps": 30, "reach": 900}}


PR.FUNNEL_HOOK = fun
PR.GUARD_HOOK = lambda mid: {"protected": False}
MR = {"models": {"M1": {"name": "Scarlett", "status": "live", "workshop": {"persona": {}, "persona_versions": [
    {"n": 1, "half": "first", "accounts": [{"profile_id": "A", "from_day": "2026-10-01", "until_day": "2026-11-01"},
                                           {"profile_id": "B", "from_day": "2026-10-01", "until_day": None}]},
    {"n": 2, "half": "reel", "changed": ["wardrobe"], "fields": {"wardrobe": "LK-aaaaaa"},
     "accounts": [{"profile_id": "A", "from_day": "2026-11-01", "until_day": None}]},
    {"n": 3, "half": "profile", "changed": ["bio"], "fields": {"bio": "new bio"},
     "accounts": [{"profile_id": "B", "from_day": None, "until_day": None}]}]}}}}
NOWR = datetime(2026, 11, 25, 6, tzinfo=timezone.utc)
o1 = PR.refresh(now=NOWR, models=MR, ticks={}, reads={})
st = PR.load_store()
check("R1 Reel-look version read and stored with its verdict", st["models"]["M1"]["2"]["read"]["verdict"] == "pass", st.get("models"))
check("R2 profile version without Elle's last tick: no window yet", "M1 v3: no window open yet" in o1["skipped"], o1)
n0 = len(calls)
PR.refresh(now=NOWR, models=MR, ticks={}, reads={})
check("R1b a stored verdict is never read again (only the pace window is re-read)", all(c[0] != "2026-11-01" for c in calls[n0:]), calls[n0:])
ticks = {"M1": {"bio": {"B": {"sha": PSU._sha("new bio"), "by": "Elle", "at": "2026-11-20T02:00:00Z"}}}}
o3 = PR.refresh(now=NOWR, models=MR, ticks=ticks, reads={})
st = PR.load_store()
check("R2b after her last tick the window opens from that day", st["models"]["M1"]["3"]["from_days"]["B"] == "2026-11-20"
      and st["models"]["M1"]["3"]["read"]["note"] == "not enough data: 80 of 200 profile visits", st["models"]["M1"]["3"])
check("R2c the open read carries an expected verdict date", (st["models"]["M1"]["3"].get("expected") or {}).get("days") is not None,
      st["models"]["M1"]["3"].get("expected"))
mw = PR.with_reads("M1", MR["models"]["M1"])
v2 = mw["workshop"]["persona_versions"][1]
check("R4 with_reads merges the verdict -> the next version is no longer blocked", v2.get("read", {}).get("verdict") == "pass"
      and not MW._unread(v2), v2.get("read"))
check("R4b an open read shows as progress, not a verdict", "progress" in mw["workshop"]["persona_versions"][2]
      and not mw["workshop"]["persona_versions"][2].get("read"))
PR.MAX_WINDOWS = 0
calls.clear()
PR.STORE.unlink()
o5 = PR.refresh(now=NOWR, models=MR, ticks=ticks, reads={})
check("R3 the window cap holds (0 -> no funnel call)", calls == [] and any("window cap" in x for x in o5["skipped"]), o5)
PR.MAX_WINDOWS = 6
# G money guard (Owner answer 4, Nov 25: "we don't mess with a system if it produces money and is within North Stars")
g = PR.money_guard(net=1800, month="2026-11", day_share=25 / 30, money_verdict=None, month_target=2000)
check("G1 NET on the R-POLARIS path to date (1,800 >= 2,000 x 25/30) -> protected", g["protected"] and g["why"] == "Protected: making money on path", g)
g = PR.money_guard(net=1080, month="2026-11", day_share=25 / 30, money_verdict="pass", month_target=2000)
check("G2 money fit passes -> protected even off the NET path", g["protected"], g)
g = PR.money_guard(net=1080, month="2026-11", day_share=25 / 30, money_verdict="fail", month_target=2000)
check("G3 off path and no money fit -> not protected", not g["protected"] and g["path_to_date"] == 1667, g)
g0 = PR.money_guard(net=None, month="2026-11", day_share=0.5, money_verdict=None, month_target=2000)
check("G3b no NET read and no money fit -> not protected (says why)", not g0["protected"] and "not read" in g0["note"], g0)
prot = PR.money_guard(net=1800, month="2026-11", day_share=25 / 30, money_verdict=None, month_target=2000)
(TMP / "upstream.json").write_text(json.dumps({"switches": {}}))
US.forget()
d = PR.drop_status([fail_reel(2), fail_reel(3), fail_reel(4)], 3, guard=prot)
check("G0 rule R-MONEY-GUARD not live: the guard does not act yet", d["drop"] is True, d)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"money_guard": True}}))
US.forget()
d = PR.drop_status([fail_reel(2), fail_reel(3), fail_reel(4)], 3, guard=prot)
check("G4 a met drop rule is BLOCKED while money is on path", not d["drop"] and d.get("blocked") and d.get("rule_met")
      and "Protected" in d["why"], d)
d = PR.drop_status([fail_reel(2), fail_reel(3), fail_reel(4)], 3, guard=PR.money_guard(net=100, month="2026-11", day_share=0.9, money_verdict="fail", month_target=2000))
check("G4b off path the rule drops as before", d["drop"], d)
check("G5 no monthly goal on record is never 'on path'", not PR.money_guard(net=99999, month="2027-09", day_share=0.5, money_verdict=None)["protected"])
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
