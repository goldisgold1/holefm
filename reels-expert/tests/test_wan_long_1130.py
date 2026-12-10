"""Nov 30 (Vincent: "wan 3.0 can make video mroe than 15 second now so we dont have to route to kling4.0 anymore" /
"a 15 sec is more than 40 creidts now").
MEASURED in state/higgsfield_step.json, Nov 28-30: 30 Wan renders of 7-15 s, every one cost exactly 3 credits a second (15 s = 45).
The length limit has ONE home: core/higgsfield_step config wan_max_s (state/higgsfield_step.json "config").
 W1 with wan_max_s 30 a 16-30 s source picks wan3_0; the default (15) still sends it to kling4_0
 W2 the credit ceiling follows the length: the flat number up to 15 s, 3 a second above it; no number on record = None
 W3 the job draft reads the same limit (no second copy of 15)
 W4 under the live engine rule a Scarlett Reel over 16 s lands on wan3_0
 W5 the health check judges each render by the limit in force when it was made
Temp state only: no render, no credits, no live state.
Usage: python tests/test_wan_long_1130.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="wanlong-"))
os.environ["HF_STATE_DIR"] = str(TMP)
SINCE = "2026-11-30T10:00:00Z"
(TMP / "higgsfield_step.json").write_text(json.dumps({
    "schema": "higgsfield_step.v216b", "records": {}, "log": [],
    "config": {"wan_max_s": 30, "wan_max_since": SINCE, "expected_credits": {"wan3_0@720p": 45}}}))
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import higgsfield_step as HS  # noqa: E402
import engine_rule as ER      # noqa: E402
import job_draft as JD        # noqa: E402
import system_map as SM       # noqa: E402

cfg = HS.config()
old = HS.config({})
check("W1 22 s -> wan3_0 at limit 30", HS.choose_model(22.0, cfg)[0] == "wan3_0", HS.choose_model(22.0, cfg))
check("W1 30.4 s -> wan3_0 (whole seconds)", HS.choose_model(30.4, cfg)[0] == "wan3_0", HS.choose_model(30.4, cfg))
check("W1 default limit keeps the old route", HS.choose_model(22.0, old)[0] == "kling4_0", HS.choose_model(22.0, old))

ef = getattr(HS, "expected_for", None)
check("W2 expected_for exists", callable(ef))
if callable(ef):
    check("W2 15 s = 45", ef("wan3_0", 15, cfg) == 45, ef("wan3_0", 15, cfg))
    check("W2 10 s keeps the flat 45", ef("wan3_0", 10, cfg) == 45, ef("wan3_0", 10, cfg))
    check("W2 22 s = 66", ef("wan3_0", 22, cfg) == 66, ef("wan3_0", 22, cfg))
    check("W2 30 s = 90", ef("wan3_0", 30, cfg) == 90, ef("wan3_0", 30, cfg))
    check("W2 no number on record = None", ef("kling4_0", 22, cfg) is None, ef("kling4_0", 22, cfg))
    bare = dict(cfg, expected_credits={}, expected_credits_per_s={"wan3_0@720p": 3})
    check("W2 per second alone", ef("wan3_0", 22, bare) == 66, ef("wan3_0", 22, bare))

w = getattr(JD, "_wan_max_s", None)
check("W3 the job draft reads the limit from the step", callable(w) and w() == 30.0, w() if callable(w) else None)

ER._model_name = lambda mid: "Scarlett"
LIVE = {"rules": [{"id": "R-ENGINE-WAN", "text": "Scarlett Reels render on Wan.", "value": None}], "pending": []}
c = ER.choose(22.0, cfg, model_id="M1", table=LIVE)
check("W4 rule live, Scarlett, 22 s -> wan3_0", c["model"] == "wan3_0" and c["trim_to"] is None, c)


c = ER.choose(15.6, cfg, model_id="M1", table=LIVE)
check("W6 limit 30: a 15.6 s source is not cut any more, still Wan, still locked", c["model"] == "wan3_0" and c["trim_to"] is None and bool(c["lock"]), c)
c = ER.choose(15.6, old, model_id="M1", table=LIVE)
check("W6 limit 15 (default): the cut to 15 s stays", c["trim_to"] == 15.0, c)

class C:
    def __init__(self, rows):
        self.d = {"config": {"wan_max_s": 30, "wan_max_since": SINCE},
                  "records": {k: {"key": k, "model": m, "duration": s, "created_at": at} for k, m, s, at in rows}}

    def j(self, name):
        return self.d

    def code(self, rel, token):
        return True


def r5(rows):
    return SM.r5(C(rows))


def is_ok(v):
    return "wrong model" not in json.dumps(v, default=str)


BEFORE, AFTER = "2026-11-29T15:14:00Z", "2026-11-30T12:00:00Z"
check("W5 22 s on Wan after the change is right", is_ok(r5([("a", "wan3_0", 22, AFTER)])), r5([("a", "wan3_0", 22, AFTER)]))
check("W5 22 s on Kling before the change is right", is_ok(r5([("b", "kling4_0", 22, BEFORE)])), r5([("b", "kling4_0", 22, BEFORE)]))
check("W5 22 s on Kling after the change is wrong", not is_ok(r5([("c", "kling4_0", 22, AFTER)])), r5([("c", "kling4_0", 22, AFTER)]))
check("W5 12 s on Kling is wrong either way", not is_ok(r5([("d", "kling4_0", 12, BEFORE)])), r5([("d", "kling4_0", 12, BEFORE)]))

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
