"""lights3-1202 (PC Claude after the Dec 2 bot drill: the Doctor's never-sent count included held Market items; label held vs
unsent). A wake item held on purpose by a rule (state held WITH a held_reason: the gold check, a launch hold, a stopped bot) is
"held by a rule", never "waiting to be sent"; the "asks to bots are not moving" line and the parked verdict leave it out and name it
separately; the Doctor never counts it. A held item with no reason stays a fault. Stubs only.
Run: .venv/bin/python -m unittest tests.test_l3_stuck_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="l3stuck-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import stuck_watch as SW  # noqa: E402
import doctor as DR  # noqa: E402

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)
OLD = (NOW - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")


def it(i, bot, state, reason=None):
    return {"id": i, "key": f"k:{i}", "bot": bot, "state": state, "ready_since": OLD, "created_at": OLD,
            **({"held_reason": reason} if reason else {})}


ITEMS = [it(f"m{i}", "market", "held", "waits: the gold check is under the bar") for i in range(6)] + \
        [it("c1", "chief", "ready"), it("c2", "chief", "held")] + [it(f"p{i}", "producer", "ready") for i in range(4)]


class Held(unittest.TestCase):
    def test_kinds(self):
        asks = {a["key"]: a for a in SW.classify_asks(ITEMS, NOW)}
        self.assertEqual(asks["k:m0"]["kind"], "held by a rule")
        self.assertIn("gold check", asks["k:m0"]["note"])
        self.assertEqual(asks["k:c1"]["kind"], "waiting to be sent")
        self.assertEqual(asks["k:c2"]["kind"], "waiting to be sent")      # held with no reason: still a fault

    def test_line_leaves_held_out_and_names_it(self):
        s = {"asks": SW.classify_asks(ITEMS, NOW)}
        line = next(x for x in SW.summary(s) if "not moving" in x["title"])
        self.assertTrue(line["title"].startswith("6 asks to bots are not moving"), line)
        self.assertNotIn("market", line["detail"].split(";")[0])
        self.assertIn("also 6 held by a rule (market 6), not stuck", line["detail"])

    def test_verdict_leaves_held_out(self):
        v = SW.doctor({"asks": SW.classify_asks(ITEMS, NOW)})
        self.assertNotIn("market", str(v.get("text")))

    def test_doctor_never_counts_held(self):
        live = Path(os.environ["DOCTOR_STATE_DIR"])
        (live / "stuck_watch.json").write_text(json.dumps({"asks": SW.classify_asks(ITEMS, NOW)}))
        DR.LIVE = live
        DR.QUEUE_URI = "file:/nonexistent/queue.sqlite?mode=ro"
        refs = [x["ref"] for x in DR.collect(NOW) if x.get("source") == "ask"]
        self.assertFalse([r for r in refs if str(r).startswith("k:m")], refs)


if __name__ == "__main__":
    unittest.main()
