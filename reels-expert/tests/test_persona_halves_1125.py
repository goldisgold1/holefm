"""upbank-1125 Task 5.1: persona versions with two halves (Reel half: wardrobe + hair; profile half: bio, CTA, avatar, highlights,
grid, pins, Stories, bridge card). One half per version, judged apart; Vincent only; per account; windows. Pure + temp files.
 V0 a bio / bio CTA holding a stacked.com link is refused ("the bio and stickers carry only her bridge link")
 V1 the first save of half fields creates version 1, half "first"; an existing persona becomes version 1 before the first change
 V2 bio + wardrobe together refused with the plain sentence (version 1 may set both)
 V3 only wardrobe -> version n+1, half reel, judge profile visits per reach, profile fields = the previous version's
 V4 a second version before the first is read refused; accepted with override words (8+ chars, logged on the entry)
 V5 only voice -> saved, no new version
 V6 Elle's version save refused (Vincent only); Elle may still save the words fields
 V7 versions list with plain half names (Reel look / Profile / First version)
 V8 an account whose profile-visit reads are blind is stamped blind (owner answer 2: accepted SPOF; the read says not enough data)
 V9 persona_for_account: account A on the new version gets the new wardrobe, B keeps the old; usr_frame._wardrobe_ids follows
 V10 a Reel-half version on an account with an open first test refused; a first-test pick inside a window refused with the date
 V11 a profile-half version gives Elle rows only on its accounts, no numbers / position words; from_day empty until the last tick
 V12 a wardrobe edit during an open Reel-half window refused (override words close it)
 V13 switch off (R-MODEL-AFTER not live): today's behaviour (Elle saves, both halves allowed) but the version is still recorded
 V14 bridge_card is locked while the switch bridge_in_profile_half is off
Usage: python tests/test_persona_halves_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="ph-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import market_workshop as MW  # noqa: E402
import upstream_switches as US  # noqa: E402
import profile_setup as PS  # noqa: E402
import usr_frame as UF  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def refused(fn, match=""):
    try:
        fn()
        return "accepted"
    except (ValueError, PermissionError) as e:
        return True if match.lower() in str(e).lower() else f"other reason: {e}"


IG = ["ig_a", "ig_b"]


def ctx(**kw):
    c = {"ig": IG, "accounts": None, "override_words": "", "modeled_after": None, "open_tests": set(), "blind": set(), "today": "2026-11-25"}
    c.update(kw)
    return c


def save(m, fields, who="Vincent", now="2026-11-25T05:00:00Z", **kw):
    out = MW.plan_save(m, "persona", fields, {}, who, now, ctx=ctx(**kw))
    m = dict(m)
    m["workshop"] = out["workshop"]
    return m


M0 = {"name": "Vivian", "status": "draft", "workshop": {}}
check("V0 stacked link in a bio refused", refused(lambda: save(M0, {"bio": "hi, see stacked.com/vivian"}), "bridge link") is True)
check("V0b stacked link in the bio CTA refused", refused(lambda: save(M0, {"bio_cta": "tap https://www.stacked.com/x"}), "bridge link") is True)
m1 = save(M0, {"job": "nurse", "voice": "soft", "wardrobe": "LK-aaaaaa LK-bbbbbb", "bio": "night shift nurse", "bio_cta": "my diary below"})
v1 = MW.persona_version(m1)
check("V1 first save -> version 1, half first", v1 and v1["n"] == 1 and v1["half"] == "first", v1)
check("V1b version 1 stamped on every IG account", [a["profile_id"] for a in v1["accounts"]] == IG, v1 and v1["accounts"])
check("V2 bio + wardrobe together refused", refused(lambda: save(m1, {"bio": "new bio", "wardrobe": "LK-cccccc"}),
                                                    "change her reel look or her profile, not both") is True)
m2 = save(m1, {"wardrobe": "LK-cccccc"}, accounts=["ig_a"])
v2 = MW.persona_version(m2)
check("V3 wardrobe only -> v2 half reel, judge profile visits per reach",
      v2["n"] == 2 and v2["half"] == "reel" and v2["judge"] == "profile_visits_per_reach" and v2["changed"] == ["wardrobe"], v2)
check("V3b profile fields held from v1", v2["fields"]["bio"] == "night shift nurse" and v2["fields"]["bio_cta"] == "my diary below", v2["fields"])
check("V3c v2 only on the chosen account, from today", [(a["profile_id"], a["from_day"]) for a in v2["accounts"]] == [("ig_a", "2026-11-25")],
      v2["accounts"])
check("V4 a second version before v2 is read refused", refused(lambda: save(m2, {"bio": "other bio"}), "not read yet") is True)
m3 = save(m2, {"bio": "other bio"}, override_words="Vincent: go on, the phone is down", accounts=["ig_b"])
v3 = MW.persona_version(m3)
check("V4b accepted with override words, logged", v3["n"] == 3 and v3["half"] == "profile" and "phone is down" in v3.get("override_words", ""), v3)
check("V4c judge of a profile version = link taps per profile visit", v3["judge"] == "link_taps_per_profile_visit", v3.get("judge"))
check("V4d short override words refused", refused(lambda: save(m3, {"wardrobe": "LK-dddddd"}, override_words="ok go"), "not read yet") is True)
m5 = save(m3, {"voice": "playful"})
check("V5 voice only -> saved, no new version", MW.persona_version(m5)["n"] == 3 and m5["workshop"]["persona"]["voice"] == "playful",
      MW.persona_version(m5)["n"])
check("V6 Elle's version save refused", refused(lambda: save(m3, {"wardrobe": "LK-eeeeee"}, who="Elle", override_words="x" * 9),
                                                "vincent") is True)
m6 = save(m3, {"pillars": "nights, coffee"}, who="Elle")
check("V6b Elle may save the words fields", m6["workshop"]["persona"]["pillars"] == "nights, coffee")
vs = MW.version_rows(m3)
check("V7 plain half names", [r["half_name"] for r in vs] == ["First version", "Reel look", "Profile"], [r.get("half_name") for r in vs])
check("V7b no codes in the rows", "LK-" not in json.dumps([{k: v for k, v in r.items() if k != "fields"} for r in vs]))

# V8 blind account
mb = save(m1, {"wardrobe": "LK-ffffff"}, accounts=["ig_a"], blind={"ig_a"})
check("V8 a blind account is stamped blind (saved, owner answer 2)", MW.persona_version(mb)["accounts"][0].get("blind") is True,
      MW.persona_version(mb)["accounts"])

# V9 per account
pa, pb = MW.persona_for_account(m2, "ig_a"), MW.persona_for_account(m2, "ig_b")
check("V9 account A on v2 gets the new wardrobe, B keeps v1", pa["wardrobe"] == "LK-cccccc" and pb["wardrobe"] == "LK-aaaaaa LK-bbbbbb", (pa, pb))
st = TMP / "uf" / "state"
st.mkdir(parents=True)
(st / "models.json").write_text(json.dumps({"models": {"M2": m2}, "accounts": {"ig_a": {"model": "M2"}, "ig_b": {"model": "M2"}}}))
UF.ROOT = TMP / "uf"
check("V9b usr_frame._wardrobe_ids follows the account's version", UF._wardrobe_ids({"profile_id": "ig_a"}) == ["LK-cccccc"]
      and UF._wardrobe_ids({"profile_id": "ig_b"}) == ["LK-aaaaaa", "LK-bbbbbb"], (UF._wardrobe_ids({"profile_id": "ig_a"}), UF._wardrobe_ids({"profile_id": "ig_b"})))

# V10 lane rule
check("V10 Reel-half version on an account with an open first test refused",
      refused(lambda: save(m1, {"wardrobe": "LK-gggggg"}, accounts=["ig_a"], open_tests={"ig_a"}), "first test") is True)
why = MW.window_refusal(m2, "ig_a", "2026-11-27")
check("V10b first-test pick inside a Reel-half window refused with the date", bool(why) and "2026-11-25" in why, why)
check("V10c the other account is free", MW.window_refusal(m2, "ig_b", "2026-11-27") is None)

# V11 Elle's profile rows
models = {"models": {"M2": m3}}
accts = [{"profile_id": "ig_a", "handle": "a", "model": "M2", "platform": "instagram"},
         {"profile_id": "ig_b", "handle": "b", "model": "M2", "platform": "instagram"}]
PS.STORE = str(TMP / "profile_setup.json")
for acc in IG:   # Elle had ticked v1's bio on both accounts
    (TMP / "profile_setup.json").write_text(json.dumps({"M2": {"bio": {a: {"sha": PS._sha("night shift nurse"), "by": "Elle", "at": "2026-11-20T01:00:00Z"} for a in IG}}}))
view = PS.view("M2", models, accts)
bio = next(r for r in view["rows"] if r["key"] == "bio")
check("V11 the profile version's account (B) has its bio row to do; A (not on it) stays done",
      bio["cells"]["ig_b"]["state"] in ("todo", "changed") and bio["cells"]["ig_a"]["state"] == "done", bio["cells"])
check("V11b Elle's rows carry no numbers / position words", not any(k in json.dumps(view) for k in ("judge", "reach", "remembered", "position")),
      [k for k in ("judge", "reach", "remembered", "position") if k in json.dumps(view)])
check("V11c from_day empty until the last tick", MW.persona_version(m3)["accounts"][0]["from_day"] in (None, ""), MW.persona_version(m3)["accounts"])
ticks = {"M2": {"bio": {"ig_b": {"sha": PS._sha("other bio"), "by": "Elle", "at": "2026-11-26T03:00:00Z"}}}}
check("V11d from_day = the day of her last tick", MW.profile_live_since(MW.persona_version(m3), "ig_b", ticks.get("M2")) == "2026-11-26",
      MW.profile_live_since(MW.persona_version(m3), "ig_b", ticks.get("M2")))

# V12 wardrobe edit during an open Reel-half window
check("V12 wardrobe edit during an open Reel-half window refused", refused(lambda: save(m2, {"wardrobe": "LK-hhhhhh"}), "not read yet") is True)

# V14 bridge card locked
check("V14 bridge card locked while bridge_in_profile_half is off", refused(lambda: save(m1, {"bridge_card": "new card copy"}), "bridge page is locked") is True)

# V13 switch off
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": False}}))
US.forget()
mo = save(m1, {"bio": "x bio", "wardrobe": "LK-zzzzzz"}, who="Elle")
check("V13 switch off: Elle saves both halves as today", mo["workshop"]["persona"]["bio"] == "x bio")
check("V13b ...and the version is still recorded (half mixed)", MW.persona_version(mo)["half"] == "mixed", MW.persona_version(mo))
check("V13c switch off: no window refusal on picks", MW.window_refusal(m2, "ig_a", "2026-11-27") is None)
check("V0c switch off: a stacked link is still refused (R-CHANNELS is live)", refused(lambda: save(M0, {"bio": "stacked.com/a"}), "bridge link") is True)
# V15 models.check_test: a persona test re-runs the same clusters on any account once the rule is live (owner answer 1)
import models as MOD  # noqa: E402
MOD.of_account = lambda acct, d=None: "M1"
MOD.can_generate = lambda m, d=None: (True, "")
MOD.link_issues = lambda d=None: []
MOD.role_of = lambda acct, d=None: "money"
TST = {"profile_id": "ig_a", "variables": [{"name": "persona:reel", "role": "changed"}]}
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
US.forget()
check("V15 persona:reel is a persona variable", "persona:reel" in MOD.PERSONA_VARIABLES)
ok15, why15 = MOD.check_test(TST, {"models": {}, "accounts": {}})
check("V15b rule live: a persona test may run on a main-posting account", ok15, why15)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": False}}))
US.forget()
ok15b, why15b = MOD.check_test(TST, {"models": {}, "accounts": {}})
check("V15c rule not live: today's tester-account line holds", not ok15b and "tester account" in why15b, why15b)
# V16 tests_board.pick refuses a first test inside a Reel-look window (the one path every pick takes)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
US.forget()
import tests_board as TB  # noqa: E402
import cluster_choice as CCH  # noqa: E402
import job_exclusions as JXX  # noqa: E402
import cluster_bank as CBK  # noqa: E402
MOD.load = lambda: {"models": {"M2": m2}, "accounts": {}}
MOD.accounts = lambda d=None: [{"profile_id": "ig_a", "model": "M2"}, {"profile_id": "ig_b", "model": "M2"}]
CCH.cluster_id = lambda c: str(c).upper()
CCH._clusters = lambda: {"C5": {"label": "C5 label"}}
JXX.check = lambda c: None
CBK.first_test_refusal = lambda c: None
wrote = []
CCH._read = lambda: {}
CCH._write = lambda ch: wrote.append(ch)
TB.PR_TODAY = "2026-11-27"
check("V16 pick inside the window refused with the date", refused(lambda: TB.pick("M2", "ig_a", "C5", "Vincent"), "2026-11-25") is True
      and wrote == [], wrote)
# V17 money guard: the server checks money first; a protected version may still start (optional) and records the guard
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True}}))
US.forget()
mg = MW.plan_save(m1, "persona", {"wardrobe": "LK-qqqqqq"}, {}, "Vincent", "2026-11-25T05:00:00Z",
                  ctx=ctx(accounts=["ig_a"], money_guard={"protected": True, "why": "Protected: making money on path"}))
e17 = mg["workshop"]["persona_versions"][-1]
check("V17 a version started while protected records the guard (optional iteration)", e17.get("money_guard", {}).get("protected") is True
      and e17.get("optional") is True, e17)
# V18 Owner answer 5 (switch look_arm): no account roles; the look is an arm on main-posting Reels, so Stage A keeps running beside it
(TMP / "upstream.json").write_text(json.dumps({"switches": {"persona_halves": True, "look_arm": True}}))
US.forget()
m18 = save(m1, {"wardrobe": "LK-rrrrrr"}, open_tests={"ig_a"})
e18 = MW.persona_version(m18)
check("V18 look arm: an open Stage A no longer blocks a Reel-look version; arm = all accounts by default", e18["arm"] == "all"
      and [a["profile_id"] for a in e18["accounts"]] == IG, e18)
check("V18b look arm: no Stage A refusal inside the window", MW.window_refusal(m18, "ig_a", "2026-11-27") is None)
m18b = save(m1, {"wardrobe": "LK-ssssss"}, accounts=["ig_b"])
check("V18c ticked accounts only", MW.persona_version(m18b)["arm"] == ["ig_b"], MW.persona_version(m18b).get("arm"))
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
