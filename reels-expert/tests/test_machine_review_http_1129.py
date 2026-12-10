"""REVIEWER Nov 29: thumbs up / down / comment on a machine output through the EXISTING Review paths (review_queue.http):
approve "mrfb:<item>" = up, sendback = down, sendback decision "comment" = comment only. Temp state only; posts nothing.
Usage: .venv/bin/python tests/test_machine_review_http_1129.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="mrh-"); os.environ["MACHINE_REVIEW_STATE"] = TMP
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import machine_review as MR  # noqa: E402
import review_queue as RQ  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


RQ._authorized = lambda a: True
RQ.list_stale = lambda: None
MR.record("reel", "RV1", "/o1", {"verdict": "pass", "reasons": []})
MR.record("reel", "RV2", "/o2", {"verdict": "fail", "reasons": ["not her face"]})
vk1, vk2 = MR._vk("reel", "RV1", "/o1"), MR._vk("reel", "RV2", "/o2")
r, code = RQ.http("POST", "/api/review/v1/sendback", {}, {"person": "Elle", "rv_id": "mrfb:" + vk1, "note": "hair wrong"}, "x")
check("thumbs down on a pass through sendback = missed fault", code == 200 and r.get("counted_as") == "missed fault", (r, code))
r, code = RQ.http("POST", "/api/review/v1/approve", {}, {"person": "Vincent", "rv_id": "mrfb:" + vk2}, "x")
check("thumbs up on a reject through approve = false alarm", code == 200 and r.get("counted_as") == "false alarm", (r, code))
r, code = RQ.http("POST", "/api/review/v1/sendback", {}, {"person": "Vincent", "rv_id": "mrfb:" + vk1, "decision": "comment", "note": "ok-ish"}, "x")
check("a comment only is stored", code == 200 and r["feedback"]["thumb"] is None, (r, code))
r, code = RQ.http("POST", "/api/review/v1/approve", {}, {"person": "Elle", "rv_id": "mrfb:reel|nope|x"}, "x")
check("an unknown item is refused", code == 409, (r, code))
st = MR._load()
check("nothing else was written (no Review queue decision)", set(st["feedback"]) == {vk1, vk2})
print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
