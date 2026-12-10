"""REVIEWER Nov 29 (outputs view + wording + ready): machine_review.ready / outputs_card / board_line / board_into, the COO HUD
thumbs route (review_cache.api_post tab "outputs") and today_view's Review words. Temp state only; switches and media are hooks;
nothing posts, nobody is woken. Usage: .venv/bin/python tests/test_machine_review_outputs_1129.py"""
import os, sys, tempfile, types
from datetime import datetime, timedelta, timezone

TMP = tempfile.mkdtemp(prefix="mro-"); os.environ["MACHINE_REVIEW_STATE"] = TMP
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import machine_review as MR  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


SW = {"reel": False, "story": False, "carousel": False}
MR.TEST_HOOKS["switch"] = lambda k: SW[k]
MR.TEST_HOOKS["deciding"] = lambda: ["face_gemini"]  # machine-qa-mode-1202: this suite tests "machine decides" (a check may decide); "person approves" is in tests/test_machine_qa_mode_1202
PERSON = {}
MR.person_decision = lambda kind, i, f: PERSON.get((kind, i))
now = datetime.now(timezone.utc)

# ---- ready(): the coordinator's bar (>= 10 rated, <= 1 in 10 passes turned down, <= 1 in 10 false alarms); never switches
for i in range(9):
    MR.record("reel", f"P{i}", f"/p{i}", {"verdict": "pass", "reasons": []})
    MR.feedback("Elle", MR._vk("reel", f"P{i}", f"/p{i}"), "up")
r = MR.ready()
check("9 rated: NOT YET", r["reel"]["status"] == "NOT YET" and r["reel"]["rated"] == 9, r["reel"])
MR.record("reel", "P9", "/p9", {"verdict": "pass", "reasons": []}); MR.feedback("Elle", MR._vk("reel", "P9", "/p9"), "up")
r = MR.ready()
check("10 rated, all agree: enough to look, still NOT YET to switch (30 under one version needed)", r["reel"]["status"].startswith("NOT YET"), r["reel"])
MR.record("reel", "F1", "/f1", {"verdict": "fail", "reasons": ["x"]}); MR.feedback("Elle", MR._vk("reel", "F1", "/f1"), "up", "it was fine")
MR.record("reel", "F2", "/f2", {"verdict": "fail", "reasons": ["x"]}); MR.feedback("Elle", MR._vk("reel", "F2", "/f2"), "up", "fine too")
r = MR.ready()
check("2 false alarms of 12 rated (> 1 in 10): NOT YET", r["reel"]["status"].startswith("NOT YET") and r["reel"]["false_alarms"] == 2, r["reel"])
check("ready never flips a switch", SW == {"reel": False, "story": False, "carousel": False})
check("ready names its bar as defaults", r["_bar"]["min_rated"] == 10 and r["_bar"]["min_items_per_version"] == 30 and "default" in r["_bar"]["note"], r.get("_bar"))

# ---- outputs_card: picture-first rows, plain reason, colour mark + word, practice label in shadow, person beside
MR.record("reel", "RV1", "/o1", {"verdict": "fail", "reasons": ["not her face for about 1 s around 3.0 s (distance 0.65, bar 0.55)"],
                                 "media": "/x.mp4"})
MR.record("story", "story:a", ["b1"], {"verdict": "pass", "reasons": [], "media": "/s.jpg"})
PERSON[("reel", "RV1")] = {"decision": "approved", "by": "Elle", "same_file": True}
media = lambda row: ("https://t/" + row["id"] + ".jpg", "https://v/" + row["id"] + ".mp4" if row["kind"] == "reel" else None)  # noqa: E731
c = MR.outputs_card(media=media, now=now)
it = {x["id"]: x for x in c["items"]}
check("a rejected Reel row: word + colour mark", it["RV1"]["mark"] == "rejected" and it["RV1"]["tone"] == "bad", it["RV1"])
check("its reason is plain words (no numbers in brackets)", it["RV1"]["reason"] == "not her face for about 1 s around 3.0 s", it["RV1"]["reason"])
check("picture first: a thumbnail and a play link", it["RV1"]["thumb"].endswith("RV1.jpg") and it["RV1"]["play"].endswith(".mp4"))
check("in shadow it says practice and shows the person's call beside", it["RV1"]["practice"] and it["RV1"]["person"] == "Elle approved", it["RV1"])
check("the kind's heading in shadow: practice, people still decide", c["kinds"]["reel"]["title"] == "Practice: people still decide", c["kinds"]["reel"])
check("no codes on screen (no ids in the words)", all("|" not in x["reason"] for x in c["items"]))
check("today flag set for today's items", it["story:a"]["today"])
MR.feedback("Elle", MR._vk("reel", "RV1", "/o1"), "up", "approved in Review", via="review")
c2 = MR.outputs_card(media=media, now=now)
check("a decision mirrored from Review is not shown as her own thumb or comment", not {x["id"]: x for x in c2["items"]}["RV1"]["looked"],
      {x["id"]: x for x in c2["items"]}["RV1"]["looked"])
SW["reel"] = True
c = MR.outputs_card(media=media, now=now)
check("switched on: the kind's heading is the outputs wording", c["kinds"]["reel"]["title"] == "Outputs · look when you like, comment", c["kinds"]["reel"])
check("switched on: no practice label on its rows", not {x["id"]: x for x in c["items"]}["RV1"]["practice"])
check("Stories still in practice while Reels are on", c["kinds"]["story"]["title"] == "Practice: people still decide")

# ---- v2 (owner: "how can we look at the output when it's that small"): big overlay data + folded summary
MR.record("carousel", "carousel:j|e", ["c1", "c2"], {"verdict": "pass", "reasons": [], "media": "/c1.jpg", "media_all": ["/c1.jpg", "/c2.jpg"]})
media3 = lambda row: ("https://t/x.jpg", None, ["https://s/1.jpg", "https://s/2.jpg"] if row["kind"] == "carousel" else [])  # noqa: E731
c3 = MR.outputs_card(media=media3, now=now)
car = {x["id"]: x for x in c3["items"]}["carousel:j|e"]
check("a carousel row carries every slide for the overlay", car["slides"] == ["https://s/1.jpg", "https://s/2.jpg"], car)
check("the folded line is ready: 'Outputs this week: N passed, M rejected'", c3["summary"].startswith("Outputs this week:"), c3.get("summary"))
SW["reel"] = False
check("all kinds in practice: the block is to be hidden", MR.outputs_card(media=media3, now=now)["any_on"] is False)
SW["reel"] = True

# ---- Vincent's one line: only when a kind is on
SW["reel"] = False
check("no kind on: no line for Vincent", MR.board_line(now) is None)
SW["reel"] = True
ln = MR.board_line(now)
check("a kind on: 'Outputs this week: N passed, M rejected'", ln and ln.startswith("Outputs this week:") and "passed" in ln and "rejected" in ln, ln)
steps = [{"key": "production", "why": "quiet when on pace"}, {"key": "money", "why": "x"}]
out = MR.board_into(steps, now)
check("the line goes into his existing Production section", out[0]["why"].startswith("Outputs this week:") and out[1]["why"] == "x", out)
SW["reel"] = False
check("off: his Production section is untouched", MR.board_into([{"key": "production", "why": "q"}], now)[0]["why"] == "q")

# ---- the COO HUD thumbs route: tab outputs -> feedback (posts nothing)
import review_cache as RC  # noqa: E402
vk = MR._vk("story", "story:a", ["b1"])
r, code = RC.api_post("Elle", {"tab": "outputs", "action": "down", "rv_id": vk, "note": "breast too small"})
check("thumbs down from the COO HUD = missed fault", code == 200 and r.get("counted_as") == "missed fault", (r, code))
r, code = RC.api_post("Elle", {"tab": "outputs", "action": "comment", "rv_id": vk, "note": "ok"})
check("a comment from the COO HUD is stored", code == 200 and r.get("ok"), (r, code))
r, code = RC.api_post("Nobody", {"tab": "outputs", "action": "up", "rv_id": vk})
check("only Elle or Vincent", code == 401, (r, code))

# ---- Elle's Review words follow the Reel switch
import today_view as TV  # noqa: E402
check("switch on: Elle's Review card says outputs", TV.REVIEW_WORDS[True][0] == "Outputs · look when you like, comment", TV.REVIEW_WORDS[True])
check("shadow: Elle keeps today's Review words", TV.REVIEW_WORDS[False][0].startswith("Review"), TV.REVIEW_WORDS[False])

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
