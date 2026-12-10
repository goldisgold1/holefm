"""REVIEWER Nov 29: core/machine_review.py (the machine passes / rejects on its own, people look after the fact) and its gates
(reel_post.look_ok, autopost.machine_gate, content_ok.state_of / decide, review_queue filters).
Every state path is a temp folder (MACHINE_REVIEW_STATE, content_ok.STORE); switches, readers, cards and the Review queue are
replaced by hooks / fakes: no live file is written, nothing posts, nobody is woken, no network, no paid call, no dlib.
Usage: .venv/bin/python tests/test_machine_review_1129.py   (MRV_TEST_TMP = use this temp folder; for the break runs)"""
import json, os, sys, tempfile, types
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..")
TMP = os.environ.get("MRV_TEST_TMP") or tempfile.mkdtemp(prefix="mrv-")
os.environ["MACHINE_REVIEW_STATE"] = TMP
sys.path.insert(0, os.path.join(ROOT, "core"))
import machine_review as MR  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


SW = {"reel": False, "story": False, "carousel": False}
NAMED = {"machine_qa_shape": False}
CARDS = []
MR.TEST_HOOKS.update(switch=lambda k: SW[k], named=lambda n: NAMED.get(n, False), card=lambda **kw: CARDS.append(kw) or "card-1",
                    deciding=lambda: ["face_gemini"])  # machine-qa-mode-1202: this suite tests "machine decides" (a check may decide); "person approves" is in tests/test_machine_qa_mode_1202
PERSON = {}
MR.person_decision = lambda kind, i, f: PERSON.get((kind, i))
SENT = []
fake_rq = types.SimpleNamespace(
    sendback=lambda person, rv, ec="", reasons=None, note="": SENT.append(("sendback", person, rv, note)) or {"ok": True, "plan": {"redo": "Producer woken"}},
    content_decide=lambda person, key, ec, action, note="", reasons=None: SENT.append((action, person, key, note)) or {"ok": True},
    autopost_view=lambda: ({}, {}))
sys.modules["review_queue"] = fake_rq
VID = os.path.join(TMP, "r.mp4"); open(VID, "wb").write(b"x")
EYES = {"band": "CLEAN", "shape": None}
MR.TEST_HOOKS["eyes"] = lambda p, m: {"band": EYES["band"], "reasons": [] if EYES["band"] == "CLEAN" else ["x"], "seconds": 1.0,
                                      **({"shape": EYES["shape"]} if EYES["shape"] else {})}
R = lambda: {"id": "RV1", "file_ref": "/o1", "path": VID, "model": "M1"}   # noqa: E731
# reviewer-gate-1201: what happens to a Reel is its gate (skip Elle / fail alone / Elle decides), not the bare verdict
SKIP, FAIL, ELLE = ({"gate": {"route": r, "why": w}} for r, w in (("skip", ""), ("fail", "not her face"), ("elle", "blur")))

# ---- 1. pass / fail / unsure; never a pass on an error, a missing input or no check
check("clean reading -> pass", MR.judge("reel", R())["verdict"] == "pass")
EYES["band"] = "BROKEN"
check("broken reading -> fail", MR.judge("reel", R())["verdict"] == "fail")
EYES["band"] = "UNSURE"
check("unsure reading -> unsure (not passed)", MR.judge("reel", R())["verdict"] == "unsure")
EYES["band"] = "CLEAN"
check("missing video file -> unsure", MR.judge("reel", {**R(), "path": "/nope.mp4"})["verdict"] == "unsure")
check("unknown model (wrong / no account) -> unsure", MR.judge("reel", {**R(), "model": None})["verdict"] == "unsure")
keep = MR.TEST_HOOKS["eyes"]; MR.TEST_HOOKS["eyes"] = lambda p, m: 1 / 0
check("a reader that crashes -> unsure", MR.judge("reel", R())["verdict"] == "unsure")
MR.TEST_HOOKS["eyes"] = keep
check("a kind with no checks -> unsure", MR.judge("nothing", {"id": "x", "file_ref": "f"})["verdict"] == "unsure")
FACE = {}
MR.TEST_HOOKS["face"] = lambda p: FACE[p]
IMG1 = os.path.join(TMP, "s1.jpg"); IMG2 = os.path.join(TMP, "s2.jpg")
for p in (IMG1, IMG2):
    open(p, "wb").write(b"x")
FACE[IMG1] = {"faces": 1, "dist": 0.40}; FACE[IMG2] = {"faces": 1, "dist": 0.70}
check("Story with her face -> pass", MR.judge("story", {"id": "story:a", "file_ref": ["b1"], "path": IMG1, "model": "M1"})["verdict"] == "pass")
check("Story with another face (mix-up) -> fail", MR.judge("story", {"id": "story:b", "file_ref": ["b2"], "path": IMG2, "model": "M1"})["verdict"] == "fail")
FACE[IMG2] = {"faces": 1, "dist": 0.55}
check("Story with a doubtful face -> unsure (never passed on doubt)",
      MR.judge("story", {"id": "story:b", "file_ref": ["b2"], "path": IMG2, "model": "M1"})["verdict"] == "unsure")
FACE[IMG2] = {"faces": 0}
check("Story with no face found -> unsure", MR.judge("story", {"id": "story:c", "file_ref": ["b3"], "path": IMG2, "model": "M1"})["verdict"] == "unsure")
check("carousel of 1 slide -> fail", MR.judge("carousel", {"id": "carousel:j|e", "file_ref": ["s"], "paths": [IMG1], "model": "M1"})["verdict"] == "fail")
check("carousel: her face on one slide, no face on another -> pass",
      MR.judge("carousel", {"id": "carousel:j|e", "file_ref": ["s", "t"], "paths": [IMG1, IMG2], "model": "M1"})["verdict"] == "pass")
check("carousel slide file missing -> unsure",
      MR.judge("carousel", {"id": "carousel:j|e", "file_ref": ["s", "t"], "paths": [IMG1, None], "model": "M1"})["verdict"] == "unsure")
# prepost_shape rides along in shadow: recorded, never decides while its own switch is off
EYES["shape"] = {"result": "hold", "reasons": ["text hard to read"]}
j = MR.judge("reel", R())
check("shape hold with its switch off: verdict stays pass, shape recorded", j["verdict"] == "pass"
      and j["checks"][0]["shape"]["result"] == "hold" and not j["checks"][0]["shape"]["counted"], j)
NAMED["machine_qa_shape"] = True
check("shape hold with its switch on: not passed", MR.judge("reel", R())["verdict"] == "unsure")
NAMED["machine_qa_shape"] = False; EYES["shape"] = None

# ---- 2. once per file; an unsure file is read once more, then "could not judge"
a, n1 = MR.record("reel", "RV1", "/o1", {"verdict": "pass", "reasons": [], **SKIP})
b, n2 = MR.record("reel", "RV1", "/o1", {"verdict": "fail", "reasons": ["late"]})
check("the same file is judged once (second record keeps the first)", n1 and not n2 and b["verdict"] == "pass", (n1, n2, b))
check("a pass is never re-read", MR.reread("reel", "RV1", "/o1", {"verdict": "fail", "reasons": []}) is None)
MR.record("reel", "RU", "/u", {"verdict": "unsure", "reasons": ["blur"]})
r2 = MR.reread("reel", "RU", "/u", {"verdict": "unsure", "reasons": ["blur"]})
check("unsure twice -> could not judge", r2 and r2["final"] == "could_not_judge" and r2["reads"] == 2, r2)
check("no third read", MR.reread("reel", "RU", "/u", {"verdict": "pass", "reasons": []}) is None)
MR.record("reel", "RU2", "/u2", {"verdict": "unsure", "reasons": ["x"]})
check("unsure then clean on the re-read -> pass", (MR.reread("reel", "RU2", "/u2", {"verdict": "pass", "reasons": []}) or {}).get("verdict") == "pass")
lines = open(os.path.join(TMP, "machine_review_log.jsonl")).read().splitlines()
check("every verdict and re-read is in the audit log", len(lines) == 5, len(lines))

# ---- 3. the clearance answer: only switch on + machine pass of THIS file
check("switch off (shadow): a machine pass clears nothing", MR.machine_ok("reel", "RV1", "/o1") is None)
SW["reel"] = True
check("switch on: a machine pass of this file clears it", (MR.machine_ok("reel", "RV1", "/o1") or {}).get("by") == MR.BY)
MR.record("reel", "RVE", "/oe", {"verdict": "pass", "reasons": [], **ELLE})
check("switch on: a pass the gate sent to Elle is not cleared", MR.machine_ok("reel", "RVE", "/oe") is None)
check("switch on: another file of the same Reel is not cleared", MR.machine_ok("reel", "RV1", "/o2") is None)
check("switch on: unsure / could-not-judge is not cleared", MR.machine_ok("reel", "RU", "/u") is None)
check("switch on: an unread Reel is not cleared", MR.machine_ok("reel", "RV3", "/o3") is None)
check("the Story switch is separate from the Reel switch", MR.machine_ok("story", "RV1", "/o1") is None)

# ---- 4. routing: a reject / could-not-judge goes to the existing remake path by itself, never to a person queue
SW["reel"] = False
check("switch off: nothing is routed (shadow)", MR.route("reel", {"id": "R8", "file_ref": "/8"}, {"verdict": "fail", "reasons": ["x"]}) is None)
SW["reel"] = True
rt = MR.route("reel", {"id": "R9", "ec_id": "EC", "file_ref": "/9"}, {"verdict": "fail", "reasons": ["not her face"], **FAIL})
check("switch on: a Reel reject is sent to remake by the machine itself", rt["to"] == "remake" and SENT[-1][:3] == ("sendback", MR.BY, "R9"), (rt, SENT))
rt = MR.route("reel", {"id": "R10", "file_ref": "/10"}, {"verdict": "unsure", "final": "could_not_judge", "reasons": ["blur"], **ELLE})
check("could not judge stays with Elle (reviewer-gate-1201: not sent to remake)", rt is None, rt)
check("a fail the gate sent to Elle is not routed", MR.route("reel", {"id": "R10b", "file_ref": "/10b"}, {"verdict": "fail", "reasons": ["x"], **ELLE}) is None)
check("a first unsure is not routed (it is read again)", MR.route("reel", {"id": "R11", "file_ref": "/11"}, {"verdict": "unsure"}) is None)
fake_rq.sendback = lambda *a, **k: {"ok": True, "plan": {"redo": "no redo left (2 per Reel): it stays held until approved"}}
rt = MR.route("reel", {"id": "R12", "file_ref": "/12"}, {"verdict": "fail", "reasons": ["x"], **FAIL})
check("no remake left: dropped and counted (no person queue)", rt["dropped"], rt)
PERSON[("reel", "R13")] = {"decision": "approved", "by": "Elle", "same_file": True}
check("a person who decided is never overridden", MR.route("reel", {"id": "R13", "file_ref": "/13"}, {"verdict": "fail", **FAIL}) == {"skipped": "a person already decided"})
SW["story"] = True
MR.route("story", {"id": "story:q", "file_ref": ["bq"]}, {"verdict": "fail", "reasons": ["not her face"]})
check("a Story reject goes to its maker's Fix by the machine", SENT[-1][:3] == ("fix", MR.BY, "story:q"), SENT[-1])
SW["story"] = False

# ---- 5. outputs view (after the fact): today / week / a random few; blocks nothing
now = datetime.now(timezone.utc)
ow = MR.outputs("week"); ot = MR.outputs("today", now=now)
check("outputs list passed, rejected and could-not-judge items", {"passed", "machine could not judge"} <= {r["label"] for r in ow}, [r["label"] for r in ow])
check("outputs 'today' lists today's items", len(ot) == len(ow))
check("outputs 'a random few' gives at most n", len(MR.outputs("week", random_n=2)) == 2)
check("last week's items are not in today's", MR.outputs("today", now=now + timedelta(days=8)) == [])

# ---- 6. feedback: down / comment on a pass = missed fault; up on a reject = false alarm; agreement per kind
vk_pass = MR._vk("reel", "RV1", "/o1"); vk_cnj = MR._vk("reel", "RU", "/u")
check("only Elle or Vincent", not MR.feedback("Bot", vk_pass, "down")["ok"])
check("thumb or comment needed", not MR.feedback("Elle", vk_pass, None, "")["ok"])
check("down on a pass = missed fault", MR.feedback("Elle", vk_pass, "down", "hair black in the mirror")["counted_as"] == "missed fault")
check("up on a could-not-judge = false alarm", MR.feedback("Vincent", vk_cnj, "up", "fine")["counted_as"] == "false alarm")
check("a comment alone on a pass = missed fault", MR.feedback("Vincent", vk_pass, None, "face slightly off at 3 s")["counted_as"] == "missed fault")
st = MR._load()
check("both go to the backtest set with the comment", len(st["missed"]) == 2 and st["false_alarms"][0]["comment"] == "fine", (st["missed"], st["false_alarms"]))
MR.feedback("Elle", vk_pass, "up", "")
check("a person changing their mind replaces their own entry", len(MR._load()["missed"]) == 1)
ag = MR.agreement_rate("reel", 7)
check("agreement per kind: 3 rated, 1 pass turned down, 1 reject turned up", ag["rated"] == 3 and ag["passes_turned_down"] == 1
      and ag["rejects_turned_up"] == 1, ag)
check("weekly report has top reject reasons and people's comments", "people_comments" in MR.report()["reel"])

# ---- 7. SAFETY: pause on a bad day or on people's disagreement; one card; cleared stock still posts
T2 = tempfile.mkdtemp(prefix="mrv-p-")
MR.STATE = Path(T2); MR.STORE = MR.STATE / "machine_review.json"; MR.LOG = MR.STATE / "log.jsonl"; MR.LOCKF = MR.STATE / ".l"
MR.ALARMS = MR.STATE / "alarms.jsonl"
MR.record("reel", "OLD", "/old", {"verdict": "pass", "reasons": [], **SKIP})
with MR._locked() as d:
    d["verdicts"][MR._vk("reel", "OLD", "/old")]["at"] = MR._iso(now - timedelta(hours=30))
for i in range(4):
    MR.record("reel", f"B{i}", f"/b{i}", {"verdict": "fail", "reasons": ["x"], **FAIL})
MR.record("reel", "G0", "/g0", {"verdict": "pass", "reasons": [], **SKIP})
cp = MR.check_pause(now)
check("4 bad of 5 (under 6 items): no pause", not cp["reel"]["paused"], cp["reel"])
MR.record("reel", "G1", "/g1", {"verdict": "pass", "reasons": [], **SKIP})
SW["reel"] = False
cp = MR.check_pause(now)
check("shadow: a bad day only records 'would pause' (no card)", not cp["reel"]["paused"] and not CARDS and MR._load().get("would_pause"), cp["reel"])
SW["reel"] = True
cp = MR.check_pause(now); MR.check_pause(now)
check("4 bad of 6 (> half, >= 6): the Reel reviewer pauses", cp["reel"]["paused"], cp["reel"])
check("ONE card to Vincent, not one per run", len(CARDS) == 1 and CARDS[0]["key"].startswith("mrpause:reel:"), CARDS)
check("paused: a new pass no longer clears", MR.machine_ok("reel", "G1", "/g1") is None)
with MR._locked() as d:
    d["pause"]["reel"]["since"] = MR._iso(now - timedelta(minutes=1))
    d["verdicts"][MR._vk("reel", "G1", "/g1")]["at"] = MR._iso(now)
check("paused: stock cleared before the pause still posts", (MR.machine_ok("reel", "OLD", "/old") or {}).get("by") == MR.BY)
check("paused Reels do not pause Stories", not MR.paused("story"))
MR.resume("reel")
check("a person resumes it", not MR.paused("reel") and MR.machine_ok("reel", "G1", "/g1"))
T3 = tempfile.mkdtemp(prefix="mrv-q-")
MR.STATE = Path(T3); MR.STORE = MR.STATE / "machine_review.json"; MR.LOG = MR.STATE / "log.jsonl"; MR.LOCKF = MR.STATE / ".l"
MR.ALARMS = MR.STATE / "alarms.jsonl"; CARDS.clear()
for i in range(11):
    MR.record("reel", f"P{i}", f"/p{i}", {"verdict": "pass", "reasons": [], **SKIP})
    with MR._locked() as d:
        d["verdicts"][MR._vk("reel", f"P{i}", f"/p{i}")]["at"] = MR._iso(now - timedelta(days=2))
for i in range(10):
    MR.feedback("Elle", MR._vk("reel", f"P{i}", f"/p{i}"), "up" if i else "down", "face off" if not i else "")
cp = MR.check_pause(now)
check("1 of 10 rated passes turned down (10%, not more): no pause", not cp["reel"]["paused"], cp["reel"])
MR.feedback("Vincent", MR._vk("reel", "P10", "/p10"), "down", "wrong hair")
cp = MR.check_pause(now)
check("2 of 11 turned down (> 1 in 10, >= 10 rated): pause + one card", cp["reel"]["paused"] and len(CARDS) == 1, (cp["reel"], CARDS))

# ---- 8. people's waiting lists: switch on = judged items leave (nobody gates); off = unchanged
MR.resume("reel")
MR.record("reel", "RX", "/ox", {"verdict": "pass", "reasons": [], **SKIP}); MR.record("reel", "RY", "/oy", {"verdict": "fail", "reasons": ["x"], **FAIL})
MR.record("reel", "RW", "/ow", {"verdict": "fail", "reasons": ["x"], **ELLE})
with MR._locked() as d:   # reviewer-gate-1201: a fail leaves Elle's list once it was sent to remake
    d["verdicts"][MR._vk("reel", "RY", "/oy")]["routed"] = {"to": "remake", "ok": True}
B = {"tabs": {"production": [{"rv_id": "RX", "output": "/ox"}, {"rv_id": "RY", "output": "/oy"}, {"rv_id": "RZ", "output": "/oz"},
                            {"rv_id": "RW", "output": "/ow"}]},
     "waiting": 4, "waiting_by_tab": {"production": 4}}
SW["reel"] = False
check("switch off: Elle's list unchanged", MR.review_filter(json.loads(json.dumps(B))) == B)
SW["reel"] = True
f = MR.review_filter(json.loads(json.dumps(B)))
check("switch on: passed AND rejected Reels leave the waiting list; unread and Elle's stay",
      [i["rv_id"] for i in f["tabs"]["production"]] == ["RZ", "RW"] and f["waiting"] == 2, f)
MR.record("story", "story:w", ["bw"], {"verdict": "unsure", "reasons": ["x"]})
V = {"items": [{"key": "story:w", "both": ["bw"]}, {"key": "story:n", "both": ["bn"]}], "waiting": 2}
SW["story"] = True
check("Stories tab: judged items leave, unread stays", [i["key"] for i in MR.content_filter("story", V)["items"]] == ["story:n"])
SW["story"] = False
check("Stories switch off: tab unchanged", MR.content_filter("story", V) == V)

# ---- 9. THE POSTING GATE (autopost.candidates + reel_post): a Reel the machine did not pass never posts (switch on)
import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
card = {"id": "EC9", "workspace": {"test_assignments": [{"test_id": "camp_t"}], "profile_id": "P1"},
        "variants": [{"id": "RVG", "output": "/og", "qa_status": "passed"}, {"id": "RVN", "output": "/on", "qa_status": "needs_review"}]}
sys.modules["reel_workspace"] = types.SimpleNamespace(_read=lambda: {"cards": [card]})
sys.modules["state"] = types.SimpleNamespace(get_campaign=lambda t: {"ofm_stage": "production"})
sys.modules["job_exclusions"] = types.SimpleNamespace(held_tests=lambda: {})
RP._read = lambda: {"posts": []}
RP.check = lambda ec, rv, tid, reason="": {"ok": True, "profile_id": "P1", "post_gate": {"us_fit": 90, "us_fit_bar": 70, "us_fit_kind": "reel"}}
RP.bank_reel = lambda *a, **k: False
RP.review_ok = lambda rv, out: None
RP.publish_as_is = lambda rv, out: None
AP.review_gate = lambda *a, **k: None


def ready():
    r, w = AP.candidates({"stages": ["production"]})
    return sorted(x["rv_id"] for x in r), {x["rv_id"]: x["why"] for x in w}


SW["reel"] = False
r, w = ready()
check("switch off: today's gate (QA passed posts, needs_review waits for a person)", r == ["RVG"], (r, w))
SW["reel"] = True
r, w = ready()
check("switch on: a Reel the machine has not passed never posts", r == [], (r, w))
check("switch on: it says why in plain words", "not read yet" in w.get("RVG", ""), w)
MR.record("reel", "RVG", "/og", {"verdict": "pass", "reasons": [], **SKIP}); MR.record("reel", "RVN", "/on", {"verdict": "pass", "reasons": [], **SKIP})
r, w = ready()
check("switch on: machine-passed Reels post with no person (QA passed and needs_review)", r == ["RVG", "RVN"], (r, w))
MR.record("reel", "RVG", "/og2", {"verdict": "fail", "reasons": ["not her face"], **FAIL}); card["variants"][0]["output"] = "/og2"
r, w = ready()
check("switch on: a machine reject of the new file does not post, with the reason", "RVG" not in r and "not her face" in w.get("RVG", ""), (r, w))
MR.record("reel", "RVG", "/og3", {"verdict": "unsure", "reasons": ["blur"], **ELLE}); card["variants"][0]["output"] = "/og3"
r, w = ready()
check("switch on: unsure does not post", "RVG" not in r, (r, w))
RP.review_ok = lambda rv, out: {"by": "Elle", "at": "x"} if rv == "RVG" else None
r, w = ready()
check("a person's Approve still wins over the machine", "RVG" in r, (r, w))
RP.review_ok = lambda rv, out: None
with MR._locked() as d:
    d["pause"]["reel"] = {"on": True, "since": MR._iso(now - timedelta(days=30))}
r, w = ready()
check("paused: new passes do not post", r == [], (r, w))
check("paused: the reason says paused", "paused" in MR.held_reason("reel", "RVN", "/on"), MR.held_reason("reel", "RVN", "/on"))
MR.resume("reel")

# ---- 10. Stories / carousels: content_ok accepts the machine only with the switch on, never over a person
import content_ok as CO  # noqa: E402
CO.STORE = Path(T3) / "content_ok.json"; CO.LOCK = Path(T3) / ".content_ok.lock"
CO.STORE.write_text(json.dumps({"items": {"story:p": {"state": "skipped", "by": "Elle", "both": ["bp"]}}, "log": []}))
MR.record("story", "story:m", ["bm"], {"verdict": "pass", "reasons": []}); MR.record("story", "story:p", ["bp"], {"verdict": "pass", "reasons": []})
SW["story"] = False
check("Story switch off: a machine pass leaves it waiting", CO.state_of("story:m", ["bm"])[0] == "waiting")
dz = CO.decide(MR.BY, "story", "story:z", "fix", both=["bz"], note="x")
check("Story switch off: the machine may not decide a Story", not dz.get("ok"), dz)
SW["story"] = True
st_, rec_ = CO.state_of("story:m", ["bm"])
check("Story switch on: a machine pass of this BOTH file counts as approved", st_ == "approved" and rec_.get("by") == MR.BY, (st_, rec_))
check("Story switch on: another BOTH file is not approved", CO.state_of("story:m", ["other"])[0] == "waiting")
check("Story switch on: Elle's reject is never overridden", CO.state_of("story:p", ["bp"])[0] == "skipped")
dz = CO.decide(MR.BY, "story", "story:z", "fix", both=["bz"], note="x")
check("Story switch on: the machine's Fix is accepted (remake path)", "Only Elle" not in str(dz.get("error") or ""), dz)
check("carousel switch (off) is separate", CO.state_of("carousel:j|e", ["c1"])[0] == "waiting")

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
