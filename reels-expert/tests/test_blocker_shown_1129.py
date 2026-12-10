"""ap1129 OWNER1 Fix A: a card that blocks the machine (top-up, sign-in / login, reconnect) is never hidden for a format reason.
It is shown to its owner AND stays on the rewrite list (its raiser still gets the rewrite card). An ordinary card that fails the
format check stays hidden. Fixture = read-only copies of the real records (state/problems.json, Nov 29) on a temp state dir.
  sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_blocker_shown_1129"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import inbox as IB  # noqa: E402
import needs_you as NY  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "owner1129_blockers.json"
BLOCKERS = ["PB-2F44FC62B6", "PB-2624A885DB", "PB-E2E90F109F", "PB-AC527B4D05", "PB-BD6C2FC00D"]   # WaveSpeed, Drive, Google, Higgsfield, Gemini
ORDINARY = ["PB-B8111CE00B", "PB-C9C83E543B", "PB-5A9EFE4690"]   # two "Fix with Claude" + one "rebuild or keep patching?"


class FixA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(FIX.read_text(encoding="utf-8"))["problems"]
        cls.tmp = Path(tempfile.mkdtemp(prefix="owner1129a-"))
        (cls.tmp / "problems.json").write_text(json.dumps({"problems": cls.rows}), encoding="utf-8")
        cls._state = IB.STATE
        IB.STATE = cls.tmp
        # CARHOOKS: no provider records (empty dirs) = every liveness check reads unknown = shown; Fix A is tested on its own here
        # (the live check has its own tests: test_blocker_live_1129)
        import os
        os.environ["PROVIDER_HEALTH_STATE_DIR"] = str(cls.tmp / "no_provider_records")
        os.environ["PROVIDER_HEALTH_DRIVE_DIR"] = str(cls.tmp / "no_provider_records")
        cls.c = IB.collect("ceo", names={})

    @classmethod
    def tearDownClass(cls):
        IB.STATE = cls._state
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a0_fixture_is_the_real_failing_records(self):
        by = {p["id"]: p for p in self.rows}
        for k in BLOCKERS + ORDINARY:
            self.assertIn(k, by)
            self.assertTrue(any("Moves:" in m for m in NY.missing(by[k])), k)   # each fails the Moves: line check today

    def test_a1_blockers_are_shown(self):
        shown = {i["key"]: i for i in self.c["items"]}
        self.assertEqual([k for k in BLOCKERS if k not in shown], [])
        self.assertTrue(all(shown[k]["group"] == "blockers" for k in BLOCKERS))

    def test_a2_blockers_still_sent_for_rewrite(self):
        rw = {r["key"] for r in self.c["rewrite"]}
        self.assertEqual([k for k in BLOCKERS if k not in rw], [])

    def test_a3_ordinary_cards_stay_hidden(self):
        shown = {i["key"] for i in self.c["items"]}
        rw = {r["key"] for r in self.c["rewrite"]}
        self.assertEqual([k for k in ORDINARY if k in shown], [])
        self.assertEqual([k for k in ORDINARY if k not in rw], [])

    def test_a4_class_field_first_then_pattern(self):
        by = {p["id"]: p for p in self.rows}
        self.assertTrue(NY.machine_blocker(by["PB-2F44FC62B6"]).startswith("top-up (record key"))   # key wslow: = the funds check
        for k in ("PB-2624A885DB", "PB-E2E90F109F", "PB-AC527B4D05", "PB-BD6C2FC00D"):
            self.assertIn("pattern", NY.machine_blocker(by[k]))                                     # no field says it: pattern table
        for k in ORDINARY:
            self.assertIsNone(NY.machine_blocker(by[k]))

    def test_a5_v234_box_same_rule(self):
        # the old v234 box (conquer_view) lists status "open" only; the 4 board cards are "parked" (auto_triage A5), so only the
        # WaveSpeed card is in its scope
        b = NY.build(self.rows, "ceo")
        open_b = [k for k in BLOCKERS if next(p for p in self.rows if p["id"] == k)["status"] == "open"]
        self.assertEqual(open_b, ["PB-2F44FC62B6"])
        self.assertEqual([k for k in open_b if k not in {x["id"] for x in b["blockers"] + b["decisions"]}], [])
        self.assertEqual([k for k in open_b if k not in {x["id"] for x in b["needs_rewrite"]}], [])
        self.assertEqual([k for k in ORDINARY if k in {x["id"] for x in b["blockers"] + b["decisions"]}], [])


if __name__ == "__main__":
    unittest.main()
