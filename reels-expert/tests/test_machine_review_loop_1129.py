"""REVIEWER Nov 29: reason tags (Elle's decisions teach the reviewer) + the closed loop (daily log, KPIs, version, volume, one-knob
tune with a held-out split, apply with rollback, doctor, weekly summary). Temp state only; person decisions, switches, timer state and
the face bank are hooks. Nothing posts, nobody is woken, no network, no paid call. Usage: .venv/bin/python tests/test_machine_review_loop_1129.py"""
import json, os, sys, tempfile, types
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="mrl-"); os.environ["MACHINE_REVIEW_STATE"] = TMP
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import machine_review as MR  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"[:400]))
    if not ok:
        fails.append(name)


SW = {"reel": False, "story": False, "carousel": False}
MR.TEST_HOOKS.update(switch=lambda k: SW[k], timer=lambda: True, bank=lambda m: {"exists": True, "age_days": 1})
PERSON = {}
MR.person_decision = lambda kind, i, f: PERSON.get((kind, i))
now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)

# ================================================================= TAGS
T = MR.TAGS
check("reel reject tags: at most 10 + other, plain words", 3 <= len(T["reel"]["reject"]) <= 10 and "Other" not in T["reel"]["reject"]
      and all(t[0].isupper() and "_" not in t for t in T["reel"]["reject"]), T["reel"]["reject"])
check("approve tags: at most 5 per kind", all(len(T[k]["approve"]) <= 5 for k in MR.KINDS))
check("every tag list says where it came from (records or builder's default)", all(T[k].get("source") for k in MR.KINDS))
check("Story tags from her Story records include breast size", "Breast size" in T["story"]["reject"])
FR = T["reel"]["from_reason"]
check("each existing Why? button maps to a tag (codes untouched)", FR["face"] == "Face not hers" and FR["text"] == "Doubled or garbled captions"
      and FR["body"] == "Body size" and FR["motion"] == "Glitch" and FR["source"] == "Source not followed" and FR["background"] == "Background moves", FR)
check("low quality keeps its own tag (her records never tie it to 'looks fake')", FR["quality"] == "Low quality", FR.get("quality"))
check("a mapped tag is accepted when stored", MR.record_tags("Elle", "reel", "RVm", "/om", "reject", ["Low quality"], "")["tags"] == ["Low quality"])
MR._load()  # noqa: B018
with MR._locked() as _d:
    _d["tags"] = [x for x in _d["tags"] if x["id"] != "RVm"]
r = MR.record_tags("Elle", "reel", "RV1", "/o1", "reject", ["Face not hers", "Made up tag"], "the face doesnt look like scarlett")
st = MR._load()["tags"][-1]
check("tags stored with person, kind, exact file, decision, note, time", st["by"] == "Elle" and st["kind"] == "reel" and st["file"] == MR.file_id("reel", "/o1")
      and st["decision"] == "reject" and st["note"].startswith("the face") and st["at"], st)
check("an unknown tag is not stored as a tag", st["tags"] == ["Face not hers"], st["tags"])
check("only Elle or Vincent tag", not MR.record_tags("Bot", "reel", "RV1", "/o1", "reject", ["Glitch"], "")["ok"])
check("a decision with no tag and no note stores nothing (one tap still works)", MR.record_tags("Elle", "reel", "RV2", "/o2", "approve", [], "")["ok"]
      and len(MR._load()["tags"]) == 1)
check("derived tags by rule from her Vietnamese note", MR.derive_tags("reel", "mặt kh giống scarlett", []) == ["Face not hers"], MR.derive_tags("reel", "mặt kh giống scarlett", []))
check("derived: mirror / hair note", "Wrong hair" in MR.derive_tags("reel", "cái gương phản chiếu đằng sau tóc nó màu đen", []))
check("derived: Story breast note", MR.derive_tags("story", "ngực nhỏ quá", []) == ["Breast size"])
check("derived: nothing matched -> nothing (never guessed)", MR.derive_tags("reel", "khúc đầu", []) == [])
LOG = Path(TMP) / "review_log.jsonl"
rows = [{"at": "2026-11-28T08:16:04Z", "person": "Elle", "action": "reject", "rv_id": "RVa", "tab": "production", "output": "/a",
         "reasons": [], "note": "mặt kh giống scarlett"},
        {"at": "2026-11-28T08:20:00Z", "person": "Elle", "action": "story_reject", "rv_id": "story:s1", "both": ["b1"], "reasons": ["body"],
         "note": "ngực nhỏ quá"}]
LOG.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8")
before = LOG.read_text(encoding="utf-8")
n = MR.backfill_derived(LOG)
d = MR._load()
check("back-fill writes a SEPARATE derived field, labelled derived", n == 2 and all(x.get("derived") for x in d["derived_tags"]), d["derived_tags"])
check("back-fill never changes her words", LOG.read_text(encoding="utf-8") == before)
check("back-fill twice adds nothing", MR.backfill_derived(LOG) == 0 and len(MR._load()["derived_tags"]) == 2)

# the COO HUD decision route carries tags; approve with no tag still works
import review_cache as RC  # noqa: E402
calls = []
sys.modules["review_queue"] = types.SimpleNamespace(
    approve=lambda p, rv, ec: calls.append(("approve", rv)) or {"ok": True},
    reject_reel=lambda p, rv, ec, rs, note: calls.append(("reject", rv)) or {"ok": True},
    sendback=lambda p, rv, ec, rs, note: calls.append(("fix", rv)) or {"ok": True},
    content_decide=lambda *a, **k: {"ok": True})
RC._item = lambda tab, k, ec="": {"rv_id": k, "output": "/o9", "both": ["b9"]}
RC.patch = lambda *a, **k: None; RC._ask = lambda *a, **k: None; RC.peek = lambda *a, **k: {}   # snapshots untouched
r, c = RC.api_post("Elle", {"tab": "production", "action": "approve", "rv_id": "RV9"})
check("one-tap Approve with no tag still works", c == 200 and calls[-1] == ("approve", "RV9"), (r, c))
r, c = RC.api_post("Vincent", {"tab": "production", "action": "reject", "rv_id": "RV9", "tags": ["Glitch"], "note": "x"})
tg = MR._load()["tags"][-1]
check("Reject with a tag stores it with the exact file (Vincent may tag too)", c == 200 and tg["tags"] == ["Glitch"] and tg["by"] == "Vincent"
      and tg["file"] == MR.file_id("reel", "/o9"), (r, c, tg))

# faults: per tag, how often, covered / not covered, top uncovered
f = MR.faults("reel")
rowsf = {x["tag"]: x for x in f["tags"]}
check("faults counts stored + derived per tag", rowsf["Face not hers"]["count"] == 2, rowsf.get("Face not hers"))
check("faults says covered / not covered", rowsf["Face not hers"]["covered"] == "covered" and rowsf["Glitch"]["covered"] == "not covered", rowsf)
check("faults names the most common uncovered reason", f["top_uncovered"] == "Glitch", f["top_uncovered"])

# ================================================================= LOOP
v0 = MR.version()
check("a version string exists", isinstance(v0, str) and v0.startswith("v"), v0)
check("the version is stamped on every new verdict", MR.record("reel", "VV", "/vv", {"verdict": "pass", "reasons": []})[0]["version"] == v0)


def item(i, verdict, person, reading, day):
    rid, out = f"R{i}", f"/r{i}"
    MR.record("reel", rid, out, {"verdict": verdict, "reasons": [] if verdict == "pass" else ["x"],
                                 "checks": [{"name": "eyes", "result": verdict, "readings": {"identity_worst": reading}}]})
    PERSON[("reel", rid)] = {"decision": person, "by": "Elle", "at": (now - timedelta(days=day)).strftime("%Y-%m-%dT%H:%M:%SZ"), "same_file": True}
    if person != "approved":
        MR.record_tags("Elle", "reel", rid, out, "reject", ["Face not hers"], "")


# 12 decided items so far: daily log + "enough to look", never a switch verdict
for i in range(12):
    item(i, "pass" if i % 4 else "fail", "approved" if i % 4 else "rejected", 0.30 if i % 4 else 0.60, day=i % 3)
rows1 = MR.daily_rows(now); rows2 = MR.daily_rows(now)
check("daily log: one row per kind per day, idempotent", rows1 == rows2 and all(set(k.split("|")[1:]) <= set(MR.KINDS) for k in rows1), list(rows1)[:3])
r0 = rows1[(now - timedelta(days=0)).strftime("%Y-%m-%d") + "|reel"]
check("daily row has both / agreed / misses / false alarms / tags / version", {"both", "agreed", "misses", "false_alarms", "tags", "version"} <= set(r0), r0)
check("credited to the day the person decided", sum(MR.daily_rows(now)[k]["both"] for k in rows1 if k.endswith("|reel")) == 12)
rd = MR.ready(now)
check("12 decided under this version: 'not enough data yet' to switch (enough to look)", rd["reel"]["status"].startswith("NOT YET")
      and "not enough data yet" in rd["reel"]["why"], rd["reel"])
check("ready states the KPIs as defaults", rd["_bar"]["min_items_per_version"] == 30 and "default" in rd["_bar"]["note"], rd["_bar"])
t = MR.tune("reel", now)
check("tune below 30 decided items: not enough data yet, no proposal", t["status"] == "not enough data yet" and not t.get("proposal"), t)

# 40 decided items (newest are the held-out part); the face reading separates them at ~0.42
for i in range(12, 52):
    bad = i % 3 == 0
    item(i, "pass", "rejected" if bad else "approved", 0.43 + 0.01 * (i % 2) if bad else 0.32, day=(52 - i) // 6)
t = MR.tune("reel", now)
check("tune proposes ONE knob, the one whose tag has the most misses + false alarms", t["status"] == "proposal" and t["knob"]["tag"] == "Face not hers", t)
check("held-out split: fit on the older 70%, scored on the newest 30%", t["fit_n"] > t["score_n"] > 0 and abs(t["fit_n"] / (t["fit_n"] + t["score_n"]) - 0.7) < 0.06, t)
check("before / after misses and false alarms on the held-out part", {"misses", "false_alarms"} <= set(t["before"]) and t["after"]["misses"] <= t["before"]["misses"], t)
check("a hard check is never loosened: the face bar can only go down", t["value"] <= t["current"], (t["value"], t["current"]))
check("tune writes a proposal file only (nothing applied)", Path(t["proposal"]).is_file() and MR.version() == v0)
a = MR.tune_apply(t["proposal"], person="Vincent")
check("tune --apply changes the bar, bumps the version, keeps the old value", a["ok"] and MR.version() != v0 and a["old"] == t["current"]
      and MR.knob_value("reel", t["knob"]["name"]) == t["value"], a)
check("after apply the count starts fresh under the new version", MR.ready(now)["reel"]["decided_this_version"] == 0, MR.ready(now)["reel"])
# a loosening proposal on a hard check is refused even when applied by hand
bad_p = Path(TMP) / "bad.json"
bad_p.write_text(json.dumps({**json.loads(Path(t["proposal"]).read_text()), "value": 0.99}))
check("applying a looser face bar by hand is refused", not MR.tune_apply(str(bad_p), person="Vincent")["ok"])
# the new version does worse over 30 items -> ready says roll back, with the command
v1 = MR.version()
for i in range(100, 131):
    item(i, "pass", "rejected" if i % 2 else "approved", 0.3, day=0)
rd = MR.ready(now)
check("worse than the last version after 30 items: 'roll back' with the command", "worse than last version: roll back" in rd["reel"]["why"]
      and "tune --rollback" in rd["reel"]["why"], rd["reel"])
rb = MR.tune_rollback("reel", person="Vincent")
check("rollback puts the old value back", rb["ok"] and MR.knob_value("reel", t["knob"]["name"]) == t["current"], rb)
check("ready never switches a kind on", SW == {"reel": False, "story": False, "carousel": False})

# ================================================================= DOCTOR (fixed order) + weekly summary
MR.record("reel", "NM", "/nm", {"verdict": "unsure", "reasons": ["which model this Reel is for is not known"]})
doc = MR.doctor("reel", now)
order = [s["step"] for s in doc["sections"]]
check("doctor order: outside events, never-worked vs drop, upstream, per-knob table", order == ["outside", "drop", "upstream", "knobs"], order)
check("doctor (a) names an unmapped model", any("model" in x for x in doc["sections"][0]["found"]), doc["sections"][0])
MR.TEST_HOOKS["timer"] = lambda: False
check("doctor (a) names a stopped timer first", "timer" in MR.doctor("reel", now)["sections"][0]["found"][0], MR.doctor("reel", now)["sections"][0])
MR.TEST_HOOKS["timer"] = lambda: True
check("doctor (d) next check to build = top uncovered tag", doc["next_check"] == "Glitch", doc["next_check"])
check("doctor (b) shows what changed (version bumps) on a drop", "version" in json.dumps(doc["sections"][1]), doc["sections"][1])
rep = MR.report(now)
s = rep["reel"]["summary"]
check("weekly summary per kind: agreement, top 3 reasons, top uncovered, proposal waiting, READY / NOT YET",
      {"agreement", "top_reasons", "top_uncovered", "proposal_waiting", "status"} <= set(s), s)
check("no codes in the summary words", "|" not in json.dumps(s["top_reasons"]))

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
