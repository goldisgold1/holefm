"""fixes2-1130 item 2: a wake item is done only on the bot's yes to its latest wake. wake_dispatch.no_yes() says why not; with the switch
wake_done_needs_yes OFF (default) reconcile() closes as before but marks the item `no_yes` (the reason); ON it stays open (failed + blocked_at)
with the reason and is never offered again by reconcile; the doctor counts them (wake_done_no_yes, display-only). Stubs only.
Run: .venv/bin/python -m unittest tests.test_fixes2_wake_yes_1130"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="fx2wake-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402
import doctor as DR  # noqa: E402

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
WOKE = WD._iso(NOW - timedelta(hours=8))
CFG = WD.config()


def item(key, la=None, woken=WOKE, state="woken", bot="producer"):
    it = {"id": WE.item_id(key), "key": key, "bot": bot, "event": "reel_job_ready", "kind": "reel_job_ready", "state": state,
          "woken_at": woken, "acked_at": None, "created_at": WOKE, "attempts": 1, "gone_means": "done", "wake_id": "W1"}
    if la:
        it["last_ack"] = {"at": la[2] if len(la) > 2 else WD._iso(NOW - timedelta(hours=1)), "state": la[0], "note": la[1], "by": bot}
    return it


def switch(on: bool):
    Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"wake_done_needs_yes": on}))


class NoYes(unittest.TestCase):
    def test_reasons(self):
        self.assertIsNone(WD.no_yes(item("a", ("done", "Drafted job-1 and spawned its worker"))))
        self.assertEqual(WD.no_yes(item("b")), "no answer")
        self.assertEqual(WD.no_yes(item("c", ("acked", "Drafting now"))), "only started (acked), no result")
        self.assertTrue(WD.no_yes(item("d", ("done", "Not done, no Reel started"))).startswith("answered done"))
        self.assertTrue(WD.no_yes(item("e", ("failed", "attach refused"))).startswith("answered failed"))
        older = WD._iso(NOW - timedelta(hours=9))
        self.assertIn("older wake", WD.no_yes(item("f", ("done", "Made it", older))))
        self.assertIsNone(WD.no_yes(item("g", woken=None)))                  # never woken: nothing to answer


class Reconcile(unittest.TestCase):
    def tearDown(self):
        Path(os.environ["FACTORY_SETTINGS"]).unlink(missing_ok=True)

    def run_one(self, it, listed_done: bool):
        d = {"items": {it["id"]: it}, "episodes": {}, "bots": {}, "wakes": {}}
        cands = [{"key": it["key"], "event": it["event"], "kind": it["kind"], "bot": it["bot"], "state_hint": "done"}] if listed_done else []
        rep = WD.reconcile(d, cands, NOW, CFG)
        return d, d["items"][it["id"]], rep, cands

    def test_switch_off_closes_as_before_but_marks_it(self):
        for listed in (True, False):
            _, it, rep, _ = self.run_one(item(f"off{listed}"), listed)
            self.assertEqual(it["state"], "done")
            self.assertEqual(it["no_yes"], "no answer")
            self.assertNotIn("unconfirmed", it)                                   # that name is the 502-delivery flag
            self.assertEqual(rep.get("no_yes"), 1)

    def test_switch_on_leaves_it_open_with_the_reason_and_never_offers_it_again(self):
        switch(True)
        for listed in (True, False):
            d, it, rep, cands = self.run_one(item(f"on{listed}", ("acked", "Drafting now")), listed)
            self.assertEqual(it["state"], "failed", it)
            self.assertTrue(it.get("blocked_at"))
            self.assertIn("gave no yes (only started (acked), no result)", it["why"])
            self.assertNotIn("done_at", {k for k, v in it.items() if v})
            for h in (1, 30):                                                 # later ticks: still open, never "ready" (no re-wake)
                WD.reconcile(d, cands, NOW + timedelta(hours=h), CFG)
                self.assertIn(d["items"][it["id"]]["state"], ("failed",), d["items"][it["id"]])

    def test_switch_on_a_yes_is_done(self):
        switch(True)
        for listed in (True, False):
            _, it, rep, _ = self.run_one(item(f"yes{listed}", ("done", "Drafted job-9")), listed)
            self.assertEqual(it["state"], "done")
            self.assertNotIn("no_yes", it)

    def test_switch_on_a_negative_answer_while_listed_done_stays_open(self):
        switch(True)
        _, it, _, _ = self.run_one(item("neg", ("done", "Not done, no Reel started")), True)
        self.assertEqual(it["state"], "failed")
        self.assertIn("answered done: Not done", it["why"])


class DoctorCount(unittest.TestCase):
    def test_done_items_without_a_yes_are_one_display_cause_by_bot(self):
        done = WD._iso(NOW - timedelta(hours=3))
        rows = {
            "1": {**item("1"), "state": "done", "done_at": done},
            "2": {**item("2", ("acked", "Drafting"), bot="analyst"), "state": "done", "done_at": done},
            "3": {**item("3", ("done", "Made job-3")), "state": "done", "done_at": done},
            "4": {**item("4"), "state": "done", "done_at": WD._iso(NOW - timedelta(days=9))},     # outside 7 days
            "5": {**item("5", woken=None), "state": "done", "done_at": done},                    # never woken
            "6": {**item("6"), "state": "acked"}}
        cs = DR.no_yes_causes({"items": rows}, NOW)
        self.assertEqual(len(cs), 1)
        self.assertEqual((cs[0]["id"], cs[0]["n"], cs[0]["display"]), ("wake_done_no_yes", 2, True))
        self.assertIn("producer 1", cs[0]["sample"])
        self.assertIn("analyst 1", cs[0]["sample"])
        self.assertEqual(DR.no_yes_causes({"items": {}}, NOW), [])


if __name__ == "__main__":
    unittest.main()
