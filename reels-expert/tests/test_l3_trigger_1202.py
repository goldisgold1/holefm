"""lights3-1202 C-VD10: trigger cards for the build-later gates. Each fires once, to its owner, when its condition holds; a guessed
condition says GUESS; an unreadable input raises nothing. Temp folders and stub card writers only.
Run: .venv/bin/python -m unittest tests.test_l3_trigger_1202"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import trigger_cards as TC  # noqa: E402

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)


def model(pos="here", profile="locked", money="todo", mid="M1"):
    return {"id": mid, "name": "Scarlett", "fit": {"gates": [{"key": "pos", "state": pos}, {"key": "profile", "state": profile}]},
            "steps": [{"key": "money", "state": money}]}


def keys(inp):
    return {c["key"]: c for c in TC.due(inp)}


class Due(unittest.TestCase):
    def test_nothing_today(self):   # Dec 2 live: pos "here", money todo, 0 due fans, 107 link visits / 30 days
        self.assertEqual(keys({"models": [model()], "followers": {"ig_2": 150}, "link_visits_day": 3.6, "usfit_n": 9,
                               "due_fans": 0}), {})

    def test_originals_on_pos_pass(self):
        c = keys({"models": [model(pos="done")]})
        self.assertIn("originals-M1", c)
        self.assertEqual(c["originals-M1"]["owner"], "ceo")
        self.assertFalse(c["originals-M1"]["guess"])

    def test_bridge_split_needs_both_steps_and_40_a_day_and_says_guess(self):
        self.assertNotIn("bridge_split-M1", keys({"models": [model(pos="done", profile="done")], "link_visits_day": 39}))
        self.assertNotIn("bridge_split-M1", keys({"models": [model(pos="done")], "link_visits_day": 50}))
        c = keys({"models": [model(pos="done", profile="done")], "link_visits_day": 41})
        self.assertIn("GUESS", c["bridge_split-M1"]["body"])

    def test_milking(self):
        inp = {"models": [model(pos="done")], "followers": {"ig_2": 210, "ig_3": 199}, "model_of": {"ig_2": "M1"}, "ticks": {}}
        c = keys(inp)
        self.assertEqual(c["milk_check-ig_2"]["owner"], "coo")
        self.assertNotIn("milk_check-ig_3", c)
        self.assertNotIn("milk_unlock-ig_2", c)
        c = keys({**inp, "ticks": {"ig_2": True}})
        self.assertEqual(c["milk_unlock-ig_2"]["owner"], "ceo")
        self.assertNotIn("milk_unlock-ig_2", keys({**inp, "models": [model()], "ticks": {"ig_2": True}}))

    def test_usfit_agency_limits(self):
        c = keys({"usfit_n": 20, "due_fans": 30, "models": [model(money="done")]})
        self.assertIn("GUESS", c["usfit_learner"]["body"])
        self.assertIn("business_limits", c)
        self.assertIn("agency-M1", c)
        self.assertEqual(keys({"usfit_n": 19, "due_fans": 29}), {})

    def test_usfit_counts_only_rows_joined_to_their_card(self):
        d = Path(tempfile.mkdtemp(prefix="l3usfit-"))
        rows = [{"us_pct": 30.0, "joined_card": True}] * 12 + [{"us_pct": 25.0, "joined_card": False}] * 22 + [{"us_pct": None}]
        (d / "us_fit_rows.json").write_text(json.dumps({"rows": rows}))
        st = TC.STATE
        try:
            TC.STATE = d
            self.assertEqual(TC._usfit_n(), 12)
        finally:
            TC.STATE = st

    def test_unread_inputs_raise_nothing(self):
        self.assertEqual(keys({"models": None, "followers": None, "usfit_n": None, "due_fans": None, "link_visits_day": None}), {})

    def test_fired_once(self):
        self.assertEqual(keys({"models": [model(pos="done")], "fired": {"originals-M1"}}), {})


class Run(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp(prefix="l3trig-"))
        TC.STATE, TC.STORE = d, d / "trigger_cards.json"
        TC._models = lambda: [model(pos="done")]
        TC._followers = lambda: {}
        TC._model_of = lambda: {}
        TC._link_visits_day = lambda: None
        TC._usfit_n = lambda: (_ for _ in ()).throw(OSError("unreadable"))
        TC._due_fans = lambda: 0
        self.sent = []

    def card(self, owner, title, body, key):
        self.sent.append(key)
        return {"id": "wp_1"}

    def test_raises_once_and_records(self):
        r = TC.run(NOW, card=self.card, force=True)
        self.assertEqual(r["raised"], ["originals-M1"])
        self.assertIn("usfit_n: OSError", r["not_read"])
        r2 = TC.run(NOW + timedelta(hours=2), card=self.card)
        self.assertEqual(r2["raised"], [])
        self.assertEqual(self.sent, ["trigger-originals-M1"])
        self.assertIn("originals-M1", json.loads(TC.STORE.read_text())["fired"])

    def test_hourly(self):
        TC.run(NOW, card=self.card, force=True)
        self.assertIn("skipped", TC.run(NOW + timedelta(minutes=30), card=self.card))

    def test_dry_writes_nothing(self):
        r = TC.run(NOW, card=self.card, dry=True, force=True)
        self.assertEqual(r["due"], ["originals-M1"])
        self.assertEqual(self.sent, [])
        self.assertFalse(TC.STORE.exists())


if __name__ == "__main__":
    unittest.main()
