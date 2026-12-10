"""sim-1119 (Vincent Nov 19: "simulate real bottlenecks, every scenario: is it goal-deterministic, automatic and loopable").
Read-only sandbox: runs the REAL birdseye.chain (the one mark), goal_loop.step (order + ladder) and doctor (outages) on made-up
states. Writes nothing live (state dirs pointed at a temp dir, evidence + card hooks replaced). Prints one row per scenario:
OK = the system does what a goal-driven loop should, GAP = it does not (with what it did)."""
import copy, os, sys, tempfile
from datetime import datetime, timedelta, timezone
TMP = tempfile.mkdtemp(prefix="sim1119-")
os.environ["GOAL_LOOP_STORE"] = os.path.join(TMP, "goal_loop.json")
os.environ["DOCTOR_STATE_DIR"] = TMP
os.environ["STEER_STATE_DIR"] = TMP
sys.path.insert(0, "core")
import birdseye as BE, goal_loop as GL, doctor as DR

ROWS = []
def row(sid, area, scen, want, got, ok):
    ROWS.append((sid, area, scen, want, got, "OK" if ok else "GAP"))

def kp(v, t, st):
    return {"value": v, "target": t, "status": st, "value_label": str(v), "target_label": str(t), "word": st}
def K(posted=("red", 20, 42), views=("green", 2000, 1887), visits=("green", 3, 2.5), buyers=("green", 5, 4), supply=None):
    k = {"prod_posted": kp(posted[1], posted[2], posted[0]) if posted else None, "views_per_reel": kp(views[1], views[2], views[0]) if views else None,
         "profile_visits": kp(visits[1], visits[2], visits[0]) if visits else None, "ig_buyers": kp(buyers[1], buyers[2], buyers[0]) if buyers else None}
    if supply: k["supply"] = kp(supply[1], supply[2], supply[0])
    return {a: b for a, b in k.items() if b}
def F(started=60, finished=50, decided=40, approved=30, posted=28, made=None, review=None, post=None):
    r = {}
    if made is not None: r["started -> finished"] = made
    if review is not None: r["decided -> approved"] = review
    if post is not None: r["approved -> posted"] = post
    return {"started": started, "finished": finished, "decided": decided, "approved": approved, "posted": posted, "rates": r, "days": 7}
def mark(k, f=None):
    return (BE.chain(k, None, None, f).get("fix") or {}).get("step")

# ---------------------------------------------------------------- 1. the detector: does it name the right ONE step?
D = [
 ("D1", "Reels posted not read at all", K(posted=None), None, "posted"),
 ("D2", "Posting behind, too few Reels started (supply dry)", K(), F(started=20, made=90, review=80, post=95), "sources"),
 ("D3", "Posting behind, making is the worst pass rate", K(), F(made=40, review=80, post=95), "made"),
 ("D4", "Posting behind, Review rejects most", K(), F(made=90, review=39, post=95), "review"),
 ("D5", "Posting behind, approved Reels not getting posted", K(), F(made=90, review=80, post=30), "posted"),
 ("D6", "Posting behind, no step has 5+ Reels yet", K(), F(), "posted"),
 ("D7", "Posting on target, views per Reel too low", K(posted=("green", 45, 42), views=("red", 670, 1887)), F(made=90, review=80, post=95), "views"),
 ("D8", "Posting + views fine, profile visits not measured", K(posted=("green", 45, 42), visits=("grey", None, 2.5)), None, "visits"),
 ("D9", "Profile visits below bar", K(posted=("green", 45, 42), visits=("red", 1.2, 2.5)), None, "visits"),
 ("D10", "Everything fine except buyers", K(posted=("green", 45, 42), buyers=("red", 0, 4)), None, "buyers"),
 ("D11", "Everything on target", K(posted=("green", 45, 42)), None, None),
 ("D12", "Posting AND views behind: upstream first", K(views=("red", 670, 1887)), F(made=90, review=39, post=95), "review"),
 ("D13", "Posting fine NOW but sources run out in days", K(posted=("green", 45, 42), supply=("red", 0.5, 2)), None, "sources"),
]
for sid, scen, k, f, want in D:
    got = mark(k, f)
    row(sid, "Detector", scen, want, got, got == want)
a = [mark(K(), F(made=90, review=39, post=95)) for _ in range(5)]
row("D14", "Detector", "Same numbers 5 times -> same mark", "review x5", a, len(set(a)) == 1)

# ---------------------------------------------------------------- 2. the loop: order, judge on the record, ladder
T0 = datetime(2026, 11, 19, 3, 0, tzinfo=timezone.utc)   # 10:00 ICT
def pic(step_):
    tbl = {"sources": (K(), F(started=20, made=90, review=80, post=95)), "made": (K(), F(made=40, review=80, post=95)),
           "review": (K(), F(made=90, review=39, post=95)), "posted": (K(), F(made=90, review=80, post=30)),
           "views": (K(posted=("green", 45, 42), views=("red", 670, 1887)), F(made=90, review=80, post=95)),
           "visits": (K(posted=("green", 45, 42), visits=("red", 1.2, 2.5)), None), "buyers": (K(posted=("green", 45, 42), buyers=("red", 0, 4)), None)}
    k, f = tbl[step_]
    return BE.chain(k, None, None, f)
EV = {"v": None}
GL.evidence = lambda o, now: EV["v"]
def tick(st, p, now, bp=None, rep_at=None):
    return GL.step(st, "M1", "Scarlett", p, now, bp or {}, (rep_at or now).isoformat())
owner = {"sources": "strategist", "made": "producer", "review": "producer", "posted": "publisher", "views": "strategist"}
for i, s in enumerate(owner):
    st = {}
    acts = tick(st, pic(s), T0)
    got = [(x["do"], x.get("bot")) for x in acts]
    row(f"L1{chr(97 + i)}", "Loop", f"Tightest = {s}: one order to its owner", f"order -> {owner[s]}", got, got == [("order", owner[s])])
st = {}; tick(st, pic("sources"), T0); a2 = tick(st, pic("sources"), T0 + timedelta(hours=1))
row("L2", "Loop", "Next hour, same step: no second wake", "none", [x["do"] for x in a2], [x["do"] for x in a2] == ["none"])
st = {}; tick(st, pic("sources"), T0); seq = []
for h in (6, 12, 18, 24, 48, 24 * 8):
    seq.append((h, [x["do"] for x in tick(st, pic("sources"), T0 + timedelta(hours=h))]))
row("L3", "Loop", "Step never moves: wake again 6 h, COS 12 h, CEO 18 h", "rewake, cos, ceo", seq[:3],
    [x[1] for x in seq[:3]] == [["rewake"], ["cos"], ["ceo"]])
row("L4", "Loop", "Still stuck after the CEO card (day 2 .. day 8)", "keeps escalating / re-asks + Vincent cause", seq[3:],
    any(x[1] != ["none"] for x in seq[3:]) and any(c["owner"] == "Vincent" for c in GL.doctor_causes(st, T0 + timedelta(hours=24 * 8))))
st = {}; tick(st, pic("views"), T0)
p2 = pic("views")
for b in p2["blocks"]:
    for s_ in b["steps"]:
        if s_["key"] == "views":
            s_["big"] = "900"
a = tick(st, p2, T0 + timedelta(hours=1))
row("L5", "Loop", "Owner moves the number: order closes as moved", "moved", [x["do"] for x in a], "moved" in [x["do"] for x in a])
st = {}; tick(st, pic("sources"), T0); a = tick(st, pic("review"), T0 + timedelta(hours=2))
lat = [x["do"] for x in a]
nxt = None
for h in range(3, 30):
    if any(x["do"] == "order" for x in tick(st, pic("review"), T0 + timedelta(hours=h))):
        nxt = h; break
row("L6", "Loop", "Mid-day the bottleneck moves to Review", "new owner ordered within 1 h", f"{lat}; Review ordered at +{nxt} h", "order" in lat)
st = {}; tick(st, pic("review"), T0); EV["v"] = {"finished": 3, "decided": 0, "approved": 0, "open": 4, "posted": 0}
seq = [[x["do"] for x in tick(st, pic("review"), T0 + timedelta(hours=h))] for h in (6, 24, 72, 120)]
EV["v"] = None
l7 = [c["owner"] for c in GL.doctor_causes(st, T0 + timedelta(hours=120)) if c["id"] == "goal_review_waiting"]
row("L7", "Loop", "Review stuck because people don't decide", "escalates (Doctor cause for Elle)", (seq, l7), l7 == ["Elle"])
st = {}; tick(st, pic("made"), T0); EV["v"] = {"finished": 0, "decided": 0, "approved": 0, "open": 0, "posted": 0}
seq = [[x["do"] for x in tick(st, pic("made"), T0 + timedelta(hours=h))] for h in (6, 24, 72)]
EV["v"] = None
row("L8", "Loop", "Making stuck and no job open for days", "escalates", seq, any(s_ != ["none"] for s_ in seq))
st = {}; a = tick(st, pic("sources"), T0, rep_at=T0 - timedelta(hours=5))
st9 = {}; GL.mark_picture(st9, True, T0 - timedelta(hours=7)); GL.mark_picture(st9, False, T0)
told = [c["owner"] for c in GL.doctor_causes(st9, T0)]
row("L9", "Loop", "Picture stale (report not refreshed 7 h)", "no order + someone told", ([x.get("why") for x in a], told),
    [x["do"] for x in a] == ["none"] and told == ["code"])
for s in ("visits", "buyers"):
    st = {}; a = tick(st, pic(s), T0)
    row(f"L10{s[0]}", "Loop", f"Tightest = {s} (no bot may move it)", "held + shown", [x["do"] for x in a], [x["do"] for x in a] == ["held"])
st = {}; a = tick(st, pic("sources"), T0, bp={"sources": T0.astimezone(GL.ICT).date().isoformat()})
row("L11", "Loop", "Back-plan already sent today's sources task", "adopt (no 2nd wake)", [x["do"] for x in a], [x["do"] for x in a] == ["adopt"])
be = {"models": [{"id": "M1", "name": "Scarlett", "launched": True, "pic": pic("sources")}, {"id": "M2", "name": "Vivian", "launched": True, "pic": pic("views")}]}
st = {}; got = [(m, [(x["do"], x.get("bot")) for x in GL.step(st, m, n, p, T0, {}, T0.isoformat())]) for m, n, p in GL.pictures(be)]
row("L12", "Loop", "Two models, two bottlenecks: one order each", "M1 + M2 strategist", got,
    got == [("M1", [("order", "strategist")]), ("M2", [("order", "strategist")])])
r1 = [tick({}, pic("posted"), T0), tick({}, pic("posted"), T0)]
row("L13", "Loop", "Same state twice -> same actions", "equal", "equal" if r1[0] == r1[1] else r1, r1[0] == r1[1])

# ---------------------------------------------------------------- 3. the Doctor: outages get an owner, once, then climb
NOW = T0
def it(text, age, bot="producer", ref="j1"):
    return {"text": text, "age_h": age, "bot": bot, "ref": ref, "model": "M1"}
cases = [("X1", "Higgsfield credits under the render floor", it("balance 3 credits below the 8 video-render floor", 3), "credits_floor", "producer"),
         ("X2", "Reels held at the render cap", it("held: render cap reached", 3), "render_cap", "Vincent"),
         ("X3", "Account waiting on Elle (Zernio)", it("connect IG4 to Zernio first", 5, "publisher"), "account_setup_elle", "Elle"),
         ("X4", "Wake cap hit", it("wake cap hit: producer 40/40", 3, "chief"), "wake_cap", "Vincent"),
         ("X5", "Unknown new failure text", it("weird new error 0x77", 4, "publisher"), "parked:publisher", "publisher"),
         ("X6", "Parked 1 h only (not stuck yet)", it("balance 3 credits below floor", 1), None, None)]
for sid, scen, item, cid, own in cases:
    g = DR.group([item], NOW)
    got = (g[0]["id"], g[0]["owner"]) if g else (None, None)
    row(sid, "Doctor", scen, (cid, own), got, got == (cid, own))
sent, calls = {}, []
fns = {"now": NOW, "wake": lambda *a: calls.append(("wake",) + a[:2]), "card": lambda *a: calls.append(("card", a[0], a[1][:60]))}
cs = DR.group([it("balance 3 credits below floor", 3), it("render cap", 3, "producer", "j2"), it("caption recheck failed", 3, "producer", "j3")], NOW)
DR.stamp_due(cs, {}, NOW); DR.route(cs, {}, sent, fns); n1 = len(calls); DR.route(cs, {}, sent, fns)
row("X7", "Doctor", "Same outages next run, same day", "no repeat", f"{n1} sends then {len(calls) - n1}", len(calls) == n1)
seen = {f"{c['id']}|M1": (NOW - timedelta(hours=60)).isoformat() for c in cs}
cs2 = copy.deepcopy(cs); DR.stamp_due(cs2, seen, NOW); calls.clear(); DR.route(cs2, {}, {}, fns)
cos = [c for c in calls if c[0] == "card" and c[1] == "chief"]
row("X8", "Doctor", "3 causes overdue 2.5 days", "ONE COS card + level 3", (len(cos), sorted({c['level'] for c in cs2})),
    len(cos) == 1 and 3 in {c["level"] for c in cs2})
hud = [t["id"].split(":")[1] for t in DR.texts_for("Vincent", cs2, NOW)]
row("X9", "Doctor", "Vincent's HUD shows his + code causes", "render_cap, caption_gate", hud, set(hud) >= {"render_cap", "caption_gate"})
cs3 = copy.deepcopy(cs); calls.clear(); DR.route(cs3, {"render_attached_24h": True}, {}, fns)
row("X10", "Doctor", "Credits topped up (re-check passes)", "release wake to the Producer", [c[:3] for c in calls if c[0] == "wake"][:1],
    any(c[0] == "wake" and "release" in c[1] for c in calls))
lc = DR.loop_causes({"positioning": 40, "content": 31, "money": 13, "sources": 50})
row("X11", "Doctor", "Data stale: Pixel 40 h, no post 31 h, NET 13 h, sources 50 h", "4 causes with owners",
    [(c["id"], c["owner"]) for c in lc], len(lc) == 4)

w = max(len(r[2]) for r in ROWS)
for r in ROWS:
    print(f"{r[5]:3} {r[0]:5} {r[1]:8} {r[2]:<{w}}  want: {r[3]}  got: {r[4]}")
print(f"\n{sum(r[5] == 'OK' for r in ROWS)} OK, {sum(r[5] == 'GAP' for r in ROWS)} GAP of {len(ROWS)}")
