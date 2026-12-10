"""Tests for Dec 9 2026 master upgrade: autopost >=120m spacing, spread slots, legacy_backlog_audit, and rules_of_record v2026.12.09-1 (0 drift)."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "core"))

from core import autopost as AP
from core import rules_of_record as ROR


class TestAutopostSpacing1209(unittest.TestCase):
    def test_default_slots_and_min_gap(self):
        expected_slots = ["09:30", "12:00", "14:30", "17:15", "19:45", "22:15"]
        self.assertEqual(AP.DEFAULT["slots_et"], expected_slots)
        self.assertEqual(AP.DEFAULT["min_gap_min"], 120)
        # Verify adjacent slots are all >= 150 min (2.5h) apart
        mins = [int(h) * 60 + int(m) for hm in expected_slots for h, m in [hm.split(":")]]
        for a, b in zip(mins, mins[1:]):
            self.assertGreaterEqual(b - a, 150, f"slots {a}->{b} closer than 2.5h")

    def test_slot_pick_enforces_120_min_default_spacing(self):
        # 2026-12-09 08:00 ET = 13:00 UTC
        fake_now = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
        # Existing post at 11:00 ET blocks 09:30 (90m before) and 12:00 (60m after), allows 14:30 (210m after)
        posts = [
            {
                "profile_id": "ig_test_1",
                "test_id": "T-OTHER",
                "status": "scheduled",
                "scheduled_for": "2026-12-09T11:00:00-05:00",
            }
        ]
        cfg = {
            **AP.DEFAULT,
            "per_account_day": 4,
            "lead_min": 30,
            "days_ahead": 2,
        }
        with mock.patch.object(AP, "_now", return_value=fake_now):
            picked = AP._slot_pick("ig_test_1", "T-NEW", cfg, posts)
        self.assertEqual(picked, "2026-12-09T14:30:00-05:00")

    def test_slot_pick_respects_custom_min_gap_min(self):
        fake_now = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
        # Existing post at 11:00 ET; with custom min_gap_min=20, 09:30 ET (90m before) IS allowed
        posts = [
            {
                "profile_id": "ig_test_1",
                "test_id": "T-OTHER",
                "status": "scheduled",
                "scheduled_for": "2026-12-09T11:00:00-05:00",
            }
        ]
        cfg = {
            **AP.DEFAULT,
            "min_gap_min": 20,
            "per_account_day": 4,
            "lead_min": 30,
            "days_ahead": 2,
        }
        with mock.patch.object(AP, "_now", return_value=fake_now):
            picked = AP._slot_pick("ig_test_1", "T-NEW", cfg, posts)
        self.assertEqual(picked, "2026-12-09T09:30:00-05:00")

    def test_legacy_backlog_audit_filters_correctly(self):
        sample = [
            {"request_id": "r1", "status": "queued", "ec_id": "C2-PROD-20261027-01"},
            {"request_id": "r2", "status": "scheduled", "ec_id": "C5-STAGEA-20261207-02"},
            {"request_id": "r3", "status": "waiting", "ec_id": "EC-2026-11-15-03"},
            {"request_id": "r4", "status": "queued", "ec_id": "C2-PROD-20261208-01"},
            {"request_id": "r5", "status": "scheduled", "ec_id": "C2-PROD-20261209-01"},
            {"request_id": "r6", "status": "published", "ec_id": "C2-PROD-20261027-99"},
            {"request_id": "r7", "status": "cancelled", "ec_id": "C2-PROD-20261027-98"},
            {"request_id": "r8", "status": "queued", "ec_id": None},
        ]
        found = AP.legacy_backlog_audit(sample)
        self.assertEqual([p["request_id"] for p in found], ["r1", "r2", "r3"])

    def test_legacy_backlog_audit_live_readonly(self):
        live = AP.legacy_backlog_audit()
        self.assertIsInstance(live, list)


class TestRulesOfRecord1209(unittest.TestCase):
    def setUp(self):
        self.table = ROR.load()
        self.assertIsNotNone(self.table)
        self.by_id = {r["id"]: r for r in self.table["rules"]}

    def test_version_and_zero_drift(self):
        self.assertEqual(self.table["version"], "2026.12.09-1")
        self.assertEqual(ROR.drift(self.table), [])
        md_text = ROR.MD.read_text(encoding="utf-8")
        self.assertIn("# Rules of record — version 2026.12.09-1", md_text)

    def test_retired_rules_in_superseded_not_active(self):
        for rid in ("R-EXPLORE", "R-STAGEA-CONTRARIAN", "R-DESIRE-LABEL", "R-QUAL-FLOW"):
            self.assertNotIn(rid, self.by_id, f"{rid} should be retired")
        sup_text = "\n".join(self.table.get("superseded") or [])
        for rid in ("R-EXPLORE", "R-STAGEA-CONTRARIAN", "R-DESIRE-LABEL", "R-QUAL-FLOW"):
            self.assertIn(rid, sup_text, f"{rid} should be noted in superseded")

    def test_new_rules_present(self):
        for rid in ("R-STARTING-DESIRES", "R-REALISM-GATE", "R-DESIRE-TRUTH", "R-NO-PAID-UPSCALE"):
            self.assertIn(rid, self.by_id, f"{rid} missing")
        self.assertIn("REALISM", self.by_id["R-REALISM-GATE"]["text"])
        self.assertIn("PIC_REAL", self.by_id["R-REALISM-GATE"]["text"])
        self.assertIn("0600", self.by_id["R-DESIRE-TRUTH"]["text"])
        self.assertIn("720p", self.by_id["R-NO-PAID-UPSCALE"]["text"])

    def test_key_values_and_source_c5_code_cleared(self):
        self.assertEqual(self.by_id["R-BANK-GATE"]["value"]["usable"], 14)
        self.assertEqual(self.by_id["R-BANK-GATE"]["value"]["creators"], 5)
        self.assertEqual(self.by_id["R-AUTOPOST"]["value"]["min_gap_min"], 120)
        self.assertEqual(
            self.by_id["R-AUTOPOST"]["value"]["slots_et"],
            ["09:30", "12:00", "14:30", "17:15", "19:45", "22:15"],
        )
        self.assertIsNone(self.by_id["R-SOURCE-C5"].get("code"))
        self.assertEqual(self.by_id["R-SOURCE-VIDEO"]["value"]["gen_mode"], "prompt_only")
        self.assertEqual(self.by_id["R-SOURCE-VIDEO"]["value"]["engine"], "wan3_0")

    def test_unified_us_bands_prod_hold_and_monetization(self):
        for rid in ("R-STAGEA", "R-STAGEA-SWAP", "R-STAGEA-NO-REPAIR", "R-FIX-SIZE", "R-REPAIR"):
            txt = self.by_id[rid]["text"]
            self.assertIn("30%", txt, rid)
            self.assertIn("18", txt, rid)
            self.assertIn("12", txt, rid)
        for rid in ("R-POS-CONFIRM", "R-PROVEN", "R-TRACKER", "R-FIT-LADDER"):
            txt = self.by_id[rid]["text"]
            self.assertIn("1.0x", txt, rid)
            self.assertIn("0.5x", txt, rid)
        for rid in ("R-FUNNEL", "R-NET", "R-MONEY-FIT", "R-SELL-SHIFTS", "R-SUBS-LEVERS"):
            txt = self.by_id[rid]["text"]
            for chan in ("Stacked", "Telegram", "HoleAI", "2fans"):
                self.assertIn(chan, txt, f"{rid} missing {chan}")


if __name__ == "__main__":
    unittest.main()

