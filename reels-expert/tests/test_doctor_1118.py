"""doctor-1118 (Vincent 2026-11-18, grilled 2 rounds: "Yes ok go implement all"). The station doctor: every parked item gets ONE cause,
an owner and a re-check; a cleared cause releases its parked work by itself; humans see their causes once (mute until it changes).
Spec: hole-fm-handover/docs/superpowers/specs/2026-11-18-station-doctor-design.md. Stubs only.
Run: python3 tests/test_doctor_1118.py"""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

T = Path(tempfile.mkdtemp(prefix="doctor_"))
os.environ["DOCTOR_STATE_DIR"] = str(T)
sys.path.insert(0, "/home/admin/reels-expert/core")
import business_map as BM  # noqa: E402
import doctor as D  # noqa: E402

bad = 0
def case(n, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:500])

NOW = datetime(2026, 11, 18, 14, 0, tzinfo=timezone.utc)
CREDIT = "No jobs drafted. Block: Higgsfield balance 65.76 credits, below the 150 video-render floor (problem PB-B3CE55D47F). Vincent must top up"
CAPTION = "the source has burned-in captions and they are still readable after inpaint (4s: inside): a Wan render would copy them"

def ask(i, note, age=61, bot="producer"):
    return {"source": "ask", "ref": f"batch:pb-2026-11-16:acct:C2:{i}", "bot": bot, "age_h": age, "text": note, "model": "M1"}

# ── business map ──
bm = BM.load()
case("map: Scarlett posts 4 Production (steer.LIMITS = R-PACE, Nov 29) + 12 trials per account per day", BM.quota(bm, "M1", "posted") == {"per_account_day": 4, "trials_per_account_day": 12}, BM.quota(bm, "M1", "posted"))   # wrapup-1202 C-MN09
case("map: Review decided within 24 h, PVR 2.5%, views 1,167", BM.quota(bm, "M1", "review") == {"decide_within_h": 24} and BM.quota(bm, "M1", "pvr") == {"rate_pct": 2.5} and BM.quota(bm, "M1", "views") == {"per_reel": 1167}, bm)
case("map: owners per station", BM.owner(bm, "M1", "review") == {"bot": "producer", "human": "Elle"} and BM.owner(bm, "M1", "pvr") == {"bot": None, "human": "Elle"} and BM.owner(bm, "M1", "views")["human"] == "Vincent", bm)
case("map: Vivian has no line until launch", BM.stations(bm, "M2") == [], BM.stations(bm, "M2"))

# ── classify ──
c = D.classify(CREDIT)
case("credit-floor note -> credits cause on Made", c and c["id"] == "credits_floor" and c["station"] == "made", c)
c = D.classify(CAPTION)
case("caption-gate note -> caption cause on Made, owner code", c and c["id"] == "caption_gate" and c["owner"] == "code", c)
c = D.classify("Pixel phone not connected (wireless debugging on the phone)")
case("pixel note -> PVR read cause, owner Elle", c and c["station"] == "pvr" and c["owner"] == "Elle", c)
case("unknown note -> None (grouped as parked-by-bot)", D.classify("something odd happened") is None)

# ── group ──
items = [ask(i, CREDIT) for i in range(17)] + [ask(99, "something odd", age=8, bot="strategist"), ask(100, CREDIT, age=1)]
causes = D.group(items, NOW)
cr = [x for x in causes if x["id"] == "credits_floor"]
case("17 asks with one cause = ONE cause, n 17, oldest 61 h (the 1 h one is not stuck yet)", len(cr) == 1 and cr[0]["n"] == 17 and cr[0]["oldest_h"] == 61, causes)
odd = [x for x in causes if x["id"].startswith("parked:")]
case("unknown note groups as parked by its bot with the note", odd and odd[0]["owner"] == "strategist" and "something odd" in odd[0]["sample"], odd)

# ── release (re-check) ──
woke, cards, texts = [], [], []
fns = {"wake": lambda key, bot, ref, note: woke.append((key, bot)) or True, "card": lambda owner, title, body, key: cards.append((owner, key)), "now": NOW}
probes = {"render_attached_24h": True, "caption_gate_off": True}
st = {}
D.route(causes, probes, st, fns)
rel = [w for w in woke if "release" in w[0]]
case("a cleared cause (credits back) wakes its owner ONCE to run the parked work", len(rel) == 1 and rel[0][1] == "producer", woke)
D.route(causes, probes, st, fns)
case("...and never twice the same day", len([w for w in woke if "release" in w[0]]) == 1, woke)
woke.clear()
D.route(causes, {"render_attached_24h": False}, {}, fns)
case("an uncleared bot cause wakes its bot with the cause (once), not a release", ("doctor-credits_floor-M1-2026-11-18", "producer") in woke and not any("release" in w[0] for w in woke), woke)

# ── human texts + mute ──
pvr = D.group([{"source": "test", "ref": "camp_0025", "bot": None, "age_h": 30, "text": "Pixel phone not connected", "model": "M1"}], NOW)
tv = D.texts_for("Vincent", causes + pvr)
te = D.texts_for("Elle", causes + pvr)
case("a bot cause never pops on a human HUD", not any("credits" in t["id"] for t in tv + te), tv + te)
case("Elle gets her PVR-read cause; Vincent does not", any("pvr" in t["id"] for t in te) and not any("pvr" in t["id"] for t in tv), (tv, te))
t1 = D.texts_for("Elle", pvr)[0]["id"]
more = D.group([{"source": "test", "ref": f"camp_{i}", "bot": None, "age_h": 30, "text": "Pixel phone not connected", "model": "M1"} for i in range(6)], NOW)
t2 = D.texts_for("Elle", more)[0]["id"]
case("same cause, same size -> same text id (stays muted after Got it)", D.texts_for("Elle", pvr)[0]["id"] == t1)
case("the cause grows -> new text id (pops again)", t2 != t1, (t1, t2))
code = D.group([ask(1, CAPTION, age=30)], NOW)
cards.clear()
D.route(code, {"caption_gate_off": False}, {}, fns)
case("a code cause opens no card: it is a row on Claude's list (codefaults-1203)", not cards, cards)

# ── R-NORESULT ──
lane_starved = {"source": "test_overdue", "ref": "camp_0028", "bot": None, "age_h": 120, "model": "M1", "text": "Stage A overdue", "posted": 1, "needed": 6}
lane_done = {"source": "test_overdue", "ref": "camp_0099", "bot": None, "age_h": 30, "model": "M1", "text": "Stage A overdue", "posted": 6, "needed": 6}
cs = D.group([lane_starved, lane_done], NOW)
st_ = [x for x in cs if "camp_0028" in x["refs"]]
nr = [x for x in cs if "camp_0099" in x["refs"]]
case("overdue test short of Reels -> production cause to the Producer, never a close", st_ and st_[0]["id"] == "test_starved" and st_[0]["owner"] == "producer", cs)
case("overdue test with all Reels and no numbers 12 h after due -> NO RESULT close card to the COS", nr and nr[0]["id"] == "no_result" and nr[0]["owner"] == "chief", cs)


# ── game feed (HUD texts + Z-Z) ──
os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
import game_events as GE  # noqa: E402
mix = D.group([ask(i, CREDIT) for i in range(3)] + [{"source": "test", "ref": "camp_0025", "bot": None, "age_h": 30, "text": "Pixel phone not connected", "model": "M1"},
               ask(7, "Reels held at the render cap (Vincent card)", age=11)], NOW)
tx, err = GE.texts({"texts_doctor": mix})
ids = [x["id"] for x in tx]
case("Vincent's feed gets his doctor cause (render cap), not Elle's or a bot's", any("render_cap" in i for i in ids) and not any("pixel" in i or "credits" in i for i in ids), (ids, err))
case("a doctor text is from 'Doctor' and unread until seen", tx and tx[0]["from"] == "Doctor" and tx[0]["new"] is True, tx)
GE._PEOPLE_CACHE.clear()
pe = GE.payload_person("Elle", mits=[], doctor=mix)
case("Elle's feed gets her PVR-read cause as a text", any("pvr" in x["id"] for x in pe.get("texts") or []), pe.get("texts"))
case("both feeds carry the doctor causes for Z-Z", [c["id"] for c in pe.get("doctor") or []] and all(set(c) >= {"station", "label", "n", "owner"} for c in pe["doctor"]), pe.get("doctor"))

# ── blocked jobs: a blocked job is final in the bridge; count it only while live and not redone ──
H = 3600
jobs = [
    {"job_id": "old-ec06", "state": "blocked", "created_at": NOW.timestamp() - 230 * H, "updated_at": NOW.timestamp() - 220 * H, "ecs": {"EC06"}, "details": "Not claimed by the Grok Producer"},
    {"job_id": "new-ec06", "state": "completed", "created_at": NOW.timestamp() - 200 * H, "updated_at": NOW.timestamp() - 190 * H, "ecs": {"EC06"}, "details": ""},
    {"job_id": "ec38", "state": "blocked", "created_at": NOW.timestamp() - 12 * H, "updated_at": NOW.timestamp() - 9 * H, "ecs": {"EC38"}, "details": "caption gate"},
    {"job_id": "ancient", "state": "blocked", "created_at": NOW.timestamp() - 240 * H, "updated_at": NOW.timestamp() - 238 * H, "ecs": {"EC99"}, "details": "x"},
]
live = [j["job_id"] for j in D.blocked_live(jobs, NOW)]
case("a blocked job already redone by a newer job for the same Reel is not stuck", "old-ec06" not in live, live)
case("a blocked job older than 7 days is history, not stuck", "ancient" not in live, live)
case("a recent blocked job nobody redid is stuck", live == ["ec38"], live)

# ── wakes held by a daily wake cap are Vincent's call (caps are his), not a code fault ──
capped = D.group([{"source": "ask", "ref": "market:card:x", "bot": "market", "age_h": 13, "text": "wake cap hit: market 6/day, 15 waiting", "model": "M1"}], NOW)
# lights2-1202 E22 (decision A61, Dec 2): a wake cap spends nothing, so it is the COS's; money caps stay Vincent's
case("a capped bot's waiting wakes -> wake_cap cause owned by the COS", capped and capped[0]["id"] == "wake_cap" and capped[0]["owner"] == "chief", capped)

case("a 'pack not built' note names its source Reel for the re-check", D.pack_codes([{"text": "Video row stuck: server source pack for DQ__VSHgakF not built 04:01-04:17"}]) == {"DQ__VSHgakF"})

print("FAILED" if bad else "ALL PASS", bad)
sys.exit(1 if bad else 0)
