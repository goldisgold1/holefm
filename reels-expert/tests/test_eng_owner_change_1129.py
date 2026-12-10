"""ap1129 L1 item 1: an owner decision or a rule change is recorded in the engineering ledger as `owner_change`, not as a fault.
  O1 owner_change is accepted (same mandatory scenario + map + proof), kept in the ledger and counted per part for the map
  O2 it never raises a "the same kind of fault came back" (loop failure) card: not twice in a row, not after a real fault
  O3 it never counts toward the weekly engineer-fix cap (can_install, the week-cap card, over_cap)
  O4 it never counts toward the "3 fixes in one part -> rebuild?" card; real faults in that part still do, exactly as before
  O5 real fault classes behave exactly as before (same class twice = loop failure, raised once; repeat_of kept)
  O6 a withdrawn notice is never sent by the loop's card path
  O7 an unknown class is still refused
Stubs and temp folders only (ENG_STATE_DIR); never live state. Run: .venv/bin/python tests/test_eng_owner_change_1129.py
L1_ROOT=<folder> runs it against another copy of the code (the break test)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(os.environ.get("L1_ROOT") or Path(__file__).resolve().parent.parent)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
os.environ["ENG_STATE_DIR"] = tempfile.mkdtemp(prefix="eng-l1-")

import eng_loop as EL  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.p = mock.patch.multiple(EL, STATE=self.dir, TICKETS=self.dir / "eng_tickets.json", LEDGER=self.dir / "eng_ledger.json",
                                     LOCK=self.dir / ".eng_loop.lock", MODULES_MD=self.dir / "MODULES.md")
        self.p.start()
        (self.dir / "MODULES.md").write_text("### Hand-off and rescue (x)\n### Pre-post checks (x)\n### Autopost and posting (x)\n"
                                             "### Job draft and render (x)\n### Pickers (x)\n### Autoloop judges (x)\n", encoding="utf-8")
        self.scn = self.dir / "test_repro.py"
        self.scn.write_text("# reproduces\n", encoding="utf-8")
        self.k = 0

    def tearDown(self):
        self.p.stop()
        self.td.cleanup()

    def rec(self, fc, part="autopost and posting", at=None, **kw):
        self.k += 1
        a = dict(ticket_id="", part=part, fault_class=fc, what_changed="x", scenario_added=str(self.scn), recipe_added="",
                 map_updated="docs/MODULES.md: " + part, proof_path=str(self.scn), by="builder",
                 now=at or NOW + timedelta(minutes=self.k))
        a.update(kw)
        return EL.record_fix(**a)

    def ledger(self):
        return json.loads((self.dir / "eng_ledger.json").read_text())

    def notes(self, kind):
        return [n for n in self.ledger()["notices"] if n["kind"] == kind]


class OwnerChange(Base):
    def test_o1_kept_and_counted_for_the_map(self):
        e = self.rec("owner_change")
        self.assertEqual("owner_change", e["fault_class"])
        self.assertEqual([e["id"]], [f["id"] for f in self.ledger()["fixes"]])
        st = EL.stats(NOW + timedelta(hours=1))
        self.assertEqual(1, st["per_part_30d"]["autopost and posting"], "the map counts it per part")
        self.assertEqual(1, st["owner_changes_per_part_30d"]["autopost and posting"])
        self.assertEqual({}, st["fault_fixes_per_part_30d"])
        with self.assertRaises(EL.Refused):
            self.rec("owner_change", scenario_added="")
        with self.assertRaises(EL.Refused):
            self.rec("owner_change", map_updated="")

    def test_o2_never_a_loop_failure_card(self):
        self.rec("gate_disagree")                      # a real fault first
        a = self.rec("owner_change", part="pickers")
        b = self.rec("owner_change", part="autoloop judges")
        c = self.rec("owner_change")
        for e in (a, b, c):
            self.assertNotIn("loop", e)
            self.assertNotIn("repeat_of", e)
        self.assertEqual([], self.notes("loop_failure"))
        cards = []
        EL.sync([], now=NOW + timedelta(hours=2), wd={"at": NOW.isoformat(), "stations": [], "alarm_causes": [], "causes": []},
                card=lambda *x: cards.append(x))
        self.assertFalse([x for x in cards if "came back" in x[1]], cards)
        self.assertEqual([], EL.stats(NOW + timedelta(hours=2))["loop_failures"])

    def test_o3_not_in_the_weekly_cap(self):
        cap = EL.cfg("week_cap")
        classes = list(EL.FAULT_CLASSES)
        for i in range(cap - 1):
            self.rec(classes[i], part=["hand-off and rescue", "pre-post checks", "job draft and render", "pickers"][i % 4])
        for _ in range(cap + 2):
            e = self.rec("owner_change")
            self.assertNotIn("over_cap", e)
        ok, why = EL.can_install(NOW + timedelta(hours=1))
        self.assertTrue(ok, why)
        self.assertEqual([], self.notes("week_cap"))
        self.assertEqual(cap - 1, EL.stats(NOW + timedelta(hours=1))["this_week"])
        self.rec(classes[cap - 1], part="hand-off and rescue")    # the 5th REAL fix reaches the cap, exactly as before
        self.assertFalse(EL.can_install(NOW + timedelta(hours=2))[0])
        self.assertEqual(1, len(self.notes("week_cap")))

    def test_o4_not_in_the_rebuild_count(self):
        for _ in range(4):
            self.rec("owner_change", part="pickers")
        self.rec("wrong_link", part="pickers")
        self.rec("shared_key", part="pickers")
        self.assertEqual([], self.notes("rebuild"), "owner changes never make a part look broken")
        self.assertEqual([], EL.stats(NOW + timedelta(hours=1))["parts_at_rebuild"])
        self.rec("missing_input", part="pickers")              # the third REAL fix: one rebuild card, as before
        self.assertEqual(1, len(self.notes("rebuild")))
        self.assertEqual(["pickers"], EL.stats(NOW + timedelta(hours=1))["parts_at_rebuild"])

    def test_o5_real_classes_exactly_as_before(self):
        a = self.rec("wrong_link")
        self.rec("owner_change")
        b = self.rec("wrong_link", part="pre-post checks")
        self.assertEqual("loop failure: same class twice", b["loop"])
        self.assertEqual(a["id"], b["repeat_of"], "an owner change in between is not the repeat")
        self.assertEqual(1, len(self.notes("loop_failure")))
        self.assertIn(a["id"], EL.stats(NOW + timedelta(hours=1))["repeats"]["wrong_link"])

    def test_o6_withdrawn_notice_never_sent(self):
        self.rec("wrong_link")
        self.rec("wrong_link", part="pre-post checks")
        L = self.ledger()
        L["notices"][0]["withdrawn"] = "lead: not a fault"
        (self.dir / "eng_ledger.json").write_text(json.dumps(L))
        cards = []
        EL.sync([], now=NOW + timedelta(hours=2), wd={"at": NOW.isoformat(), "stations": [], "alarm_causes": [], "causes": []},
                card=lambda *x: cards.append(x))
        self.assertEqual([], cards)

    def test_o7_unknown_class_refused(self):
        with self.assertRaises(EL.Refused):
            self.rec("rule_change_typo")
        self.assertFalse((self.dir / "eng_ledger.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
