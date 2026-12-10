"""loop-gaps-1119 (Vincent Nov 19 "Yes, fix all 5" after sim_bottlenecks_1119: 37 OK, 5 GAP).
1 L6 the mark moves mid-day -> the new step's owner is ordered in the same tick (one order per STEP per day, not per model);
  a step already ordered today resumes its order with no second wake.
2 L4 after the CEO card (rung 3) the order re-asks Vincent every 7 days, and it is a Doctor cause for Vincent (HUD, levels).
3 L7 Review waiting on people (Reels finished, < 5 decided) for 24 h+ is a Doctor cause for Elle.
4 L8 no Reel job open for 24 h+ counts as not moved: the order climbs.
5 L9 a picture not fresh for 6 h+ is a Doctor cause for code (Fix with Claude)."""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="gl-gaps-")
os.environ["GOAL_LOOP_STORE"] = os.path.join(TMP, "goal_loop.json")
os.environ["DOCTOR_STATE_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import goal_loop as GL  # noqa: E402

fails = 0


def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n)
    fails += 0 if c else 1


T0 = datetime(2026, 11, 19, 3, 0, tzinfo=timezone.utc)   # 10:00 ICT


def pic(step, big="1"):
    return {"fix": {"step": step, "title": step, "text": "behind"},
            "blocks": [{"steps": [{"key": k, "big": big, "rate": 40} for k in ("sources", "made", "review", "posted", "views")]}]}


EV = {"v": None}
GL.evidence = lambda o, now: EV["v"]


def tick(st, step, h, rep_lag=0, bp=None):
    now = T0 + timedelta(hours=h)
    return GL.step(st, "M1", "Scarlett", pic(step), now, bp or {}, (now - timedelta(hours=rep_lag)).isoformat())


def dos(acts):
    return [a["do"] for a in acts]


# 1. L6 -------------------------------------------------------------------------------------------------------------------
st = {}
tick(st, "sources", 0)
a = tick(st, "review", 2)
check("L6 mark moves mid-day: old order closes AND the new owner is ordered in the same tick", dos(a) == ["moved", "order"]
      and a[1]["bot"] == "producer")
a = tick(st, "sources", 3)
check("L6 mark moves back the same day: the sources order resumes with no second wake", dos(a) == ["moved", "resume"]
      and st["models"]["M1"]["order"]["step"] == "sources" and st["models"]["M1"]["order"]["key"].endswith(T0.astimezone(GL.ICT).date().isoformat()))
a = tick(st, "sources", 4)
check("L6 resumed order is judged like any order (no new wake next hour)", dos(a) == ["none"])
check("L6 apply() sends nothing for a resume", GL.apply([{"do": "resume", "step": "sources", "bot": "strategist", "key": "k"}],
                                                       {"models": {"M1": {}}}, "M1", T0, live=True)[0]["do"] == "resume")

# 2. L4 -------------------------------------------------------------------------------------------------------------------
st = {}
tick(st, "sources", 0)
seq = [dos(tick(st, "sources", h)) for h in (6, 12, 18)]
check("L3 ladder unchanged: rewake, cos, ceo", seq == [["rewake"], ["cos"], ["ceo"]])
check("L4 rung 3 then quiet inside the week", dos(tick(st, "sources", 48)) == ["none"])
a = tick(st, "sources", 18 + 168)
check("L4 still stuck 7 days after the CEO card: Vincent is asked again (new week key)", dos(a) == ["ceo"]
      and a[0]["key"] != st["models"]["M1"]["history" if False else "order"].get("key"))
check("L4 the re-ask is counted on the order", st["models"]["M1"]["order"].get("reasks") == 1)
check("L4 and not again the next hour", dos(tick(st, "sources", 19 + 168)) == ["none"])
dc = GL.doctor_causes(st, T0 + timedelta(hours=20))
ceo = [c for c in dc if c["id"] == "goal_ceo_sources"]
check("L4 a rung-3 order is a Doctor cause for Vincent at its station", len(ceo) == 1 and ceo[0]["owner"] == "Vincent"
      and ceo[0]["station"] == "sources" and ceo[0]["oldest_h"] == 20)

# 3. L7 -------------------------------------------------------------------------------------------------------------------
st = {}
tick(st, "review", 0)
EV["v"] = {"finished": 3, "decided": 0, "approved": 0, "open": 4, "posted": 0}
check("L7 under 24 h: waiting for decisions, no cause", dos(tick(st, "review", 6)) == ["none"]
      and not [c for c in GL.doctor_causes(st, T0 + timedelta(hours=6)) if c["id"] == "goal_review_waiting"])
tick(st, "review", 31)
rw = [c for c in GL.doctor_causes(st, T0 + timedelta(hours=31)) if c["id"] == "goal_review_waiting"]
check("L7 Reels waiting for Review decisions 24 h+ -> a Doctor cause for Elle at Review", len(rw) == 1 and rw[0]["owner"] == "Elle"
      and rw[0]["station"] == "review" and rw[0]["oldest_h"] == 25)
EV["v"] = {"finished": 3, "decided": 5, "approved": 4, "open": 4, "posted": 0}
tick(st, "review", 32)
check("L7 once people decide, the cause is gone", not [c for c in GL.doctor_causes(st, T0 + timedelta(hours=32)) if c["id"] == "goal_review_waiting"])

# 4. L8 -------------------------------------------------------------------------------------------------------------------
st = {}
tick(st, "made", 0)
EV["v"] = {"finished": 0, "decided": 0, "approved": 0, "open": 0, "posted": 0}
check("L8 no job open, under 24 h: wait", dos(tick(st, "made", 6)) == ["none"])
check("L8 still waiting at 20 h", dos(tick(st, "made", 26)) == ["none"])
a = tick(st, "made", 31)
check("L8 no Reel job open 24 h+ counts as not moved: the order climbs", dos(a) == ["rewake"]
      and "no Reel job" in (st["models"]["M1"]["order"].get("judged") or ""))
EV["v"] = None

# 5. L9 -------------------------------------------------------------------------------------------------------------------
st = {}
GL.run_marks = None
GL.mark_picture(st, fresh=True, now=T0)
check("L9 fresh picture: no cause", not [c for c in GL.doctor_causes(st, T0 + timedelta(hours=5)) if c["id"] == "goal_picture_stale"])
GL.mark_picture(st, fresh=False, now=T0 + timedelta(hours=7))
ps = [c for c in GL.doctor_causes(st, T0 + timedelta(hours=7)) if c["id"] == "goal_picture_stale"]
check("L9 picture not fresh for 6 h+ -> a code cause (Fix with Claude)", len(ps) == 1 and ps[0]["owner"] == "code" and ps[0]["oldest_h"] == 7)
GL.mark_picture(st, fresh=True, now=T0 + timedelta(hours=8))
check("L9 fresh again: cause gone", not [c for c in GL.doctor_causes(st, T0 + timedelta(hours=8)) if c["id"] == "goal_picture_stale"])
a = tick({}, "sources", 0, rep_lag=5)
check("L9 a stale picture still gives no order", dos(a) == ["none"])

# run() records picture freshness ---------------------------------------------------------------------------------------
be = pic("sources")
GL.run(be, (T0 - timedelta(hours=5)).isoformat(), {}, T0, live=True)
import json  # noqa: E402
s1 = json.loads(Path(os.environ["GOAL_LOOP_STORE"]).read_text())
check("run() with a stale report does not stamp the picture as fresh", not s1.get("pic_ok_at"))
GL.run(be, T0.isoformat(), {}, T0, live=True)
s2 = json.loads(Path(os.environ["GOAL_LOOP_STORE"]).read_text())
check("run() with a fresh report stamps pic_ok_at", s2.get("pic_ok_at") == GL._iso(T0))
GL.run(None, None, {}, T0 + timedelta(hours=9), live=True)
check("run() with no picture at all -> stale cause after 6 h", [c["id"] for c in GL.doctor_causes(
    json.loads(Path(os.environ["GOAL_LOOP_STORE"]).read_text()), T0 + timedelta(hours=9))] == ["goal_picture_stale"])

# the Doctor picks the loop causes up -----------------------------------------------------------------------------------
import doctor as DR  # noqa: E402
check("doctor.goal_causes() reads the loop store", [c["id"] for c in DR.goal_causes(T0 + timedelta(hours=9))] == ["goal_picture_stale"])

print("FAILS:", fails)
sys.exit(1 if fails else 0)
