"""ap1128 Task 0.5 (builder D): the nightly sourcing run reports its own failures.
fingerprints.nightly keeps every step's result (a failed step = a `<step>_error` key) in state/fingerprints/nightly_last.json;
the Doctor turns any `_error` key into ONE cause naming the failed steps in plain words, and a run that has not finished in 36 h into
another. Both are display-only (no bot wake, no card). Temp dirs and stubs only, never live state.
Run: .venv/bin/python -m unittest tests.test_nightly_alarm_1128"""
import json
import os
import re
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="nightly1128-"))
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
os.environ["DOCTOR_STATE_DIR"] = str(TMP / "doctor")
os.environ["UPBANK_STATE_DIR"] = str(TMP / "up")   # fix1201: radar / traits / pre-flight run only while market_unread_steps is on
(TMP / "up").mkdir(exist_ok=True)
(TMP / "up" / "upstream.json").write_text(json.dumps({"switches": {"market_unread_steps": True}}))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as D  # noqa: E402
import fingerprints as FP  # noqa: E402

NOW = datetime(2026, 11, 28, 22, 0, tzinfo=timezone.utc)
CODE = re.compile(r"_|\b[A-Z]{1,4}-?\d|Error\b")


def stub_steps(fail=()):
    """sys.modules stubs for the nightly's later steps; a name in `fail` raises KeyError('ethnic')."""
    def mk(name, attr, val):
        def fn(*a, **k):
            if name in fail:
                raise KeyError("ethnic")
            return val
        m = types.ModuleType(name)
        setattr(m, attr, fn)
        sys.modules[name] = m
    mk("market_space", "build", {"groups": {}})
    sys.modules["market_space"].draft_names = lambda k: 0
    mk("market_scores", "build", {"reel": {}})
    mk("desire_map", "build", {"desires": []})
    mk("group_namer", "run", {"named": 0})
    mk("our_proof", "build", {"models": []})
    mk("conquest", "build", {"verdicts": 0})
    mk("trait_weights", "build", {"groups": {}})
    mk("trend_radar", "build", {"moves": []})
    mk("preflight", "train", {"auc": 0.7})


class NightlyRecord(unittest.TestCase):
    def setUp(self):
        self._run, self._cand = FP.run, FP.run_candidates
        FP.run = lambda n=600: {"embedded": 0}
        FP.run_candidates = lambda n=60: {"scored": 0}
        self._mods = {k: sys.modules.get(k) for k in ("market_space", "market_scores", "desire_map", "group_namer", "our_proof",
                                                      "conquest", "trait_weights", "trend_radar", "preflight")}

    def tearDown(self):
        FP.run, FP.run_candidates = self._run, self._cand
        for k, v in self._mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def rec(self):
        return json.loads((TMP / "fingerprints" / "nightly_last.json").read_text(encoding="utf-8"))

    def test_a_failed_step_is_kept_on_record(self):
        stub_steps(fail=("trait_weights",))
        out = FP.nightly()
        self.assertIn("traits_error", out)
        r = self.rec()
        self.assertEqual(r["errors"], {"traits": "KeyError: 'ethnic'"})
        self.assertIn("traits_error", r["result"])
        self.assertTrue(r["at"])

    def test_a_clean_run_records_no_errors(self):
        stub_steps()
        FP.nightly()
        self.assertEqual(self.rec()["errors"], {})

    def test_a_busy_run_is_recorded_too(self):
        FP.run = lambda n=600: {"busy": True}
        FP.nightly()
        self.assertEqual(self.rec()["result"]["reels"], {"busy": True})

    def test_twice_is_safe(self):
        stub_steps(fail=("trend_radar",))
        FP.nightly()
        FP.nightly()
        self.assertEqual(list(self.rec()["errors"]), ["radar"])
        self.assertFalse([p for p in (TMP / "fingerprints").iterdir() if p.name.startswith(".")])   # no temp file left behind


class NightlyCause(unittest.TestCase):
    def rec(self, errors, hours_ago=2):
        res = {"reels": {"embedded": 3}, **{k + "_error": v for k, v in errors.items()}}
        return {"at": (NOW - timedelta(hours=hours_ago)).isoformat(), "errors": errors, "result": res}

    def test_any_error_key_is_one_cause_naming_the_steps(self):
        cs = D.nightly_causes(self.rec({"traits": "KeyError: 'ethnic'", "radar": "ValueError: x"}), NOW)
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c["id"], c["n"], c["owner"], c["station"]), ("nightly_failed", 2, "code", "sources"))
        self.assertIn("look trait weights", c["label"])
        self.assertIn("trend radar", c["label"])
        self.assertIn("KeyError: 'ethnic'", c["sample"])          # the dev detail stays in the sample, not the label
        self.assertFalse(CODE.search(c["label"]), c["label"])

    def test_error_keys_are_read_from_the_result_even_without_the_errors_field(self):
        r = self.rec({})
        r.pop("errors")
        r["result"]["bot_names_error"] = "Timeout: gemini"
        c = D.nightly_causes(r, NOW)[0]
        self.assertIn("group names", c["label"])

    def test_an_unknown_step_still_gets_a_plain_name(self):
        c = D.nightly_causes(self.rec({"new_thing": "E"}), NOW)[0]
        self.assertIn("new thing", c["label"])
        self.assertFalse(CODE.search(c["label"]), c["label"])

    def test_a_clean_fresh_run_is_no_cause(self):
        self.assertEqual(D.nightly_causes(self.rec({}), NOW), [])

    def test_no_record_yet_is_no_cause(self):
        self.assertEqual(D.nightly_causes(None, NOW), [])
        self.assertEqual(D.nightly_causes({}, NOW), [])

    def test_a_run_not_finished_in_36_h_is_a_cause(self):
        cs = D.nightly_causes(self.rec({}, hours_ago=50), NOW)
        self.assertEqual([c["id"] for c in cs], ["nightly_stale"])
        self.assertEqual(cs[0]["oldest_h"], 50)
        self.assertFalse(CODE.search(cs[0]["label"]), cs[0]["label"])

    def test_the_causes_are_display_only(self):
        cs = D.nightly_causes(self.rec({"traits": "KeyError: 'ethnic'"}, hours_ago=60), NOW)
        self.assertTrue(cs and all(c.get("display") for c in cs))
        D.stamp_due(cs, {}, NOW)
        wakes, cards = [], []
        acts = D.route(cs, {}, {}, {"now": NOW, "wake": lambda *a: wakes.append(a), "card": lambda *a: cards.append(a)})
        self.assertEqual((acts, wakes, cards), ([], [], []))
        self.assertEqual(D.texts_for("Vincent", cs, NOW), [])


if __name__ == "__main__":
    unittest.main()
