"""C-SL04 + B15 (Vincent Nov 30 on the "runs an adult funnel" detector: "save that"): the answer key and the trainer.
 K: the no pile is Vincent's: add_no takes Vincent (or a relay with his words, like the 44 of Nov 12), never Elle or a bot; a girl in
    the yes pile cannot go in the no pile; a no-pile girl is never watched or scraped; remove_no undoes; everything is logged.
 T: signals are read from stored data only; score() counts each signal on both piles; train() keeps only signals that separate them
    (a noise signal is dropped); evaluate() judges every girl with a detector trained WITHOUT her (leave-one-out) and gives the count
    beside the rate and the bar (90% target, 80% floor); with too few no-pile girls the report says it waits on the no pile and never
    gives a verdict. Synthetic stub piles only: no real label is made here.
 A: the Sourcing API route: Vincent adds / removes no-pile girls; Elle gets 403.
Usage: python tests/test_funnel_detector_1202.py [core_dir]"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="fd-"))
for k in ("SOURCING_STATE_DIR", "FUNNEL_STATE_DIR", "CREATOR_SCREEN_STATE_DIR"):
    os.environ[k] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import funnel_detector as FD  # noqa: E402
import sourcing as SO  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)
check("K0 the key lives in the temp dir in this test", FD.KEY == TMP / "funnel_key.json" and SO.STORE == TMP / "sourcing.json", FD.KEY)
d = SO._empty()
d["handles"] = {"yes1": {"handle": "yes1", "added_by": "Vincent", "added_at": "2026-11-11T21:15:43Z", "bio": "hi"}}
SO._write(d)
src_before = SO.STORE.read_bytes()

# ---- K: the answer key (no pile)
for who in ("Elle", "machine:creator_feed", None):
    try:
        FD.add_no("@nope1", who, now=NOW)
        check(f"K1 {who} cannot label the no pile", False)
    except PermissionError:
        check(f"K1 {who} cannot label the no pile", True)
try:
    FD.add_no("@nope1", "Chief of Staff", words="", now=NOW)
    check("K2 a relay without his words is refused", False)
except PermissionError:
    check("K2 a relay without his words is refused", True)
r = FD.add_no("@no1 @no2\nhttps://instagram.com/no3/", "Vincent", now=NOW)
key = json.loads(FD.KEY.read_text())
check("K3 Vincent adds no-pile girls (handles or profile links), stored with who and when", r["added"] == ["@no1", "@no2", "@no3"]
      and all(key["no"][h]["by"] == "Vincent" and key["no"][h]["at"] for h in ("no1", "no2", "no3")), (r, key))
r = FD.add_no("@no4", "PC Claude", words="Vincent 2026-12-03 09:10 ICT: these dont sell", now=NOW)
check("K4 a relay with his quoted words is accepted and keeps the words (the way the yes pile was added Nov 12)",
      r["added"] == ["@no4"] and json.loads(FD.KEY.read_text())["no"]["no4"]["words"].startswith("Vincent"), r)
r = FD.add_no("@yes1 @no1", "Vincent", now=NOW)
check("K5 a girl in his yes pile cannot also be a no; one already in the no pile is not added twice",
      r["added"] == [] and r["in_yes_pile"] == ["@yes1"] and r["already"] == ["@no1"], r)
check("K6 the no pile never touches Sourcing (not watched, not scraped)", SO.STORE.read_bytes() == src_before)
r = FD.remove_no("@no2", "Vincent", now=NOW)
key = json.loads(FD.KEY.read_text())
check("K7 remove_no takes her out (logged)", "no2" not in key["no"] and r["removed"] == "@no2"
      and [x["action"] for x in key["log"]][-1] == "remove_no", (r, key.get("log")))
try:
    FD.add_no(" ".join(f"@z{i}" for i in range(FD.MAX_ADD + 1)), "Vincent", now=NOW)
    check("K8 at most MAX_ADD at a time", False)
except ValueError:
    check("K8 at most MAX_ADD at a time", True)


# ---- T: the trainer on synthetic piles (signal A separates, B half-separates, C is noise)
def girl(link, words, hl, followers, reels_share=0.8):
    return {"bio": words or "hi", "external_url": link, "followers": followers,
            "profile_side": {"highlights": [{"title": t} for t in hl], "highlights_count": len(hl),
                             "grid": [{"type": "reel"}] * int(10 * reels_share) + [{"type": "photo"}] * (10 - int(10 * reels_share))}}


sig = FD.signals_of(girl("https://linktr.ee/a", "", ["here"], 50000))
check("T1 signals: a link page in the bio, a 'here' highlight, size inside the band, a Reels-heavy grid",
      sig["bio_link_funnel"] is True and sig["highlight_paid_words"] is True and sig["size_band"] is True and sig["reels_heavy_grid"] is True, sig)
sig = FD.signals_of({"handle": "never"})
check("T2 a girl never read has unknown signals (None), never False", all(v is None for v in sig.values()), sig)
yes = [girl("https://linktr.ee/y%d" % i, "", [], 50000) for i in range(18)] + [girl("", "", [], 50000) for _ in range(2)]
no = [girl("", "", [], 50000) for _ in range(18)] + [girl("https://linktr.ee/n%d" % i, "", [], 50000) for i in range(2)]
sc = FD.score(yes, no)
check("T3 score(): each signal counted on both piles with the count beside it", sc["bio_link_funnel"]["yes"] == [18, 20]
      and sc["bio_link_funnel"]["no"] == [2, 20] and abs(sc["bio_link_funnel"]["sep"] - 0.8) < 1e-9, sc["bio_link_funnel"])
m = FD.train(yes, no)
check("T4 train() keeps the signal that separates and drops the ones that do not (size is the same on both piles)",
      m["signals"] == ["bio_link_funnel"] and m["m"] == 1, m)
ev = FD.evaluate(yes, no)
check("T5 evaluate(): leave-one-out, count beside the rate (36 of 40 = 90%) and the verdict against the 90% target",
      ev["right"] == 36 and ev["n"] == 40 and abs(ev["rate"] - 0.9) < 1e-9 and ev["verdict"].startswith("passes"), ev)
noisy_no = [girl("https://linktr.ee/n%d" % i, "", [], 50000) for i in range(10)] + [girl("", "", [], 50000) for _ in range(10)]
ev2 = FD.evaluate(yes, noisy_no)
check("T6 a weaker split scores lower and is called out against the floor", ev2["rate"] < 0.8 and "floor" in ev2["verdict"], ev2)
rep = FD.report_from(yes, no[:5], no_labelled=5)
check("T7 with too few no-pile girls the report waits on the no pile and gives no verdict",
      rep["status"].startswith("waits on the no pile") and "evaluate" not in rep and rep["yes"]["n"] == 20, rep)
rep = FD.report_from(yes, [], no_labelled=40, no_unread=40)
check("T8 no-pile girls labelled but never read: the report says they wait for one profile read each (no verdict)",
      rep["status"].startswith("waits for a profile read") and "evaluate" not in rep, rep)
rep = FD.report_from(yes, no, no_labelled=20)
check("T9 enough of both piles: the report carries the kept signals, the rule and the leave-one-out score",
      rep["status"] == "scored" and rep["evaluate"]["n"] == 40 and rep["model"]["signals"] == ["bio_link_funnel"], rep)

# ---- A: the Sourcing API route
out, code = SO.api_post("/api/sourcing/v1/funnel-key", {"action": "add_no", "handles": "@no9"}, "Elle")
check("A1 Elle cannot label the no pile through the page (403)", code == 403, (out, code))
out, code = SO.api_post("/api/sourcing/v1/funnel-key", {"action": "add_no", "handles": "@no9"}, "Vincent")
check("A2 Vincent adds a no-pile girl through the Sourcing page route", code == 200 and out["added"] == ["@no9"], (out, code))
out, code = SO.api_get("/api/sourcing/v1/funnel-key", {}, "Vincent")
check("A3 the page reads the pile counts (yes from Sourcing, no from the key)", code == 200 and out["yes"] == 1 and out["no"] == 4,
      (out, code))
out, code = SO.api_post("/api/sourcing/v1/funnel-key", {"action": "remove_no", "handle": "@no9"}, "Vincent")
check("A4 ... and removes one", code == 200 and out["removed"] == "@no9", (out, code))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
