#!/usr/bin/env python3
"""
Unit tests for Anti-Bot Realism Gate & Retired Heuristics No-Op Compatibility:
  - premise_harvester.py: retired heuristic pin-counting (empty VALID_HEURISTICS, no-op detect_heuristics
    & build_heuristic_combos_summary), Stream 3 buyer_triggers loader, and local stream2 preservation.
  - script_translator_gate.py: retired pin-counting no-op (validate_lollapalooza_stack & CLI flags
    --heuristics / --require-heuristics are harmless no-ops), while all real Anti-Bot Realism &
    anti-slop checks (robotic sign-offs, AI slop, em-dashes, prop-stuffing) remain hard-enforced.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import premise_harvester as ph
import script_translator_gate as stg


class TestPremiseHarvesterRetiredHeuristics(unittest.TestCase):
    def test_valid_heuristics_is_empty_retired(self) -> None:
        self.assertEqual(ph.VALID_HEURISTICS, ())

    def test_detect_heuristics_is_empty_noop(self) -> None:
        text = (
            "Wait, guys think they bother us, honestly I was staring at you in the gym "
            "because you look like a quiet guy with a dirty mind, come over tonight?"
        )
        pins = ph.detect_heuristics(text, fmt="talking", angle="double_meaning_tease")
        self.assertEqual(pins, [])

    def test_build_heuristic_combos_summary_is_empty_noop(self) -> None:
        items = [
            {"id": "r1", "multiplier": 8.0, "views": 900_000, "icp_us60": True},
            {"id": "r2", "multiplier": 6.5, "views": 700_000, "icp_us60": True},
        ]
        summary = ph.build_heuristic_combos_summary(items)
        self.assertEqual(summary["total_items_analyzed"], 2)
        self.assertEqual(summary["items_with_3plus_pins"], 0)
        self.assertEqual(summary["total_unique_3pin_combos"], 0)
        self.assertEqual(summary["top_3pin_combos"], [])

    def test_stream3_buyer_triggers_loader_and_empty_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "does_not_exist.json"
            empty_res = ph.load_stream3_buyer_triggers(missing)
            self.assertFalse(empty_res["loaded"])
            self.assertEqual(empty_res["total_triggers"], 0)
            self.assertEqual(empty_res["items"], [])

            bt_path = Path(tmpdir) / "buyer_triggers.json"
            payload = [
                {
                    "id": "whale_01",
                    "angle": "sweet_gf_warmth",
                    "text": "Honestly I just want to lay my head on your chest after a long day, you awake tonight?",
                    "whale_usd": 450,
                    "note": "Top HoleAI recurring theme",
                },
                {
                    "id": "whale_02",
                    "angle": "personal_invite",
                    "text": "I sat next to you at the gym waiting for you to say hi.",
                    "whale_usd": 220,
                },
            ]
            bt_path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = ph.load_stream3_buyer_triggers(bt_path)
            self.assertTrue(loaded["loaded"])
            self.assertEqual(loaded["total_triggers"], 2)
            self.assertEqual(loaded["counts_by_angle"]["sweet_gf_warmth"], 1)
            self.assertEqual(loaded["counts_by_angle"]["personal_invite"], 1)
            for item in loaded["items"]:
                self.assertEqual(item["heuristics"], [])
                self.assertIn("whale_usd", item)

    def test_build_premise_bank_graceful_local_preserves_stream2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            existing_bank = tmp / "premise_bank.json"
            prev_doc = {
                "schema": "premise-bank.v1",
                "stream2_viral_anchors": {
                    "total_joined_reels": 1,
                    "discarded_off_angle": 0,
                    "unmatched_sourcing": 0,
                    "counts_by_angle": {a: (1 if a == "personal_invite" else 0) for a in ph.PROVEN_ANGLES},
                    "counts_by_format": {f: (1 if f == "talking" else 0) for f in ph.FORMAT_BLUEPRINTS},
                    "counts_by_format_x_angle": {
                        f: {a: (1 if (f == "talking" and a == "personal_invite") else 0) for a in ph.PROVEN_ANGLES}
                        for f in ph.FORMAT_BLUEPRINTS
                    },
                    "counts_500k_by_angle": {a: (1 if a == "personal_invite" else 0) for a in ph.PROVEN_ANGLES},
                    "top_5_anchors_500k_by_angle": {
                        a: (
                            [
                                {
                                    "code": "TEST001",
                                    "creator": "demo",
                                    "angle": "personal_invite",
                                    "format": "talking",
                                    "views": 800_000,
                                    "multiplier": 7.5,
                                    "words": "Honestly I was staring at you in the car waiting for you to say hi?",
                                    "transcript": "",
                                    "on_screen_text": [],
                                    "what_happens": {"situation": "", "central_action": "", "payoff": ""},
                                    "place": "car",
                                }
                            ]
                            if a == "personal_invite"
                            else []
                        )
                        for a in ph.PROVEN_ANGLES
                    },
                    "skit_blocking_skeletons": {
                        "meta_glasses_pov": {a: [] for a in ph.PROVEN_ANGLES},
                        "skit_2p_3p": {a: [] for a in ph.PROVEN_ANGLES},
                    },
                    "by_format_x_angle": {
                        f: {a: [] for a in ph.PROVEN_ANGLES} for f in ph.FORMAT_BLUEPRINTS
                    },
                    "source_transcripts_for_4gram_gate": [],
                },
            }
            existing_bank.write_text(json.dumps(prev_doc), encoding="utf-8")

            bt_path = tmp / "buyer_triggers.json"
            bt_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "bt_1",
                            "angle": "personal_invite",
                            "text": "Are you coming over tonight? I am waiting for you.",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            bank = ph.build_premise_bank(
                labels_path=tmp / "missing_labels.json",
                sourcing_path=tmp / "missing_sourcing.json",
                offline=True,
                buyer_triggers_path=bt_path,
                existing_bank_path=existing_bank,
            )
            self.assertEqual(bank["stream2_viral_anchors"]["total_joined_reels"], 1)
            preserved = bank["stream2_viral_anchors"]["top_5_anchors_500k_by_angle"]["personal_invite"][0]
            self.assertEqual(preserved["heuristics"], [])
            self.assertEqual(bank["stream3_buyer_triggers"]["total_triggers"], 1)
            self.assertEqual(bank["heuristic_combos_summary"]["total_unique_3pin_combos"], 0)


class TestScriptTranslatorGateAntiBotRealism(unittest.TestCase):
    def test_retired_heuristics_noop_always_passes(self) -> None:
        for val, req in (
            (None, False),
            (None, True),
            (["H01"], True),
            (["H01", "H02", "H03", "H04", "H05"], True),
            ("H01,H99_fake", True),
        ):
            res = stg.validate_lollapalooza_stack(val, require=req)
            self.assertTrue(res["ok"], f"Expected no-op PASS for {val!r}, require={req}")
            self.assertEqual(res["normalized"], [])
            self.assertEqual(res["violations"], [])

        draft = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": "are you really gonna stay up scrolling past midnight when you could just come over?",
        }
        v = stg.validate_draft(draft, heuristics="H01", require_heuristics=True)
        self.assertTrue(v["ok"], v)

    def test_robotic_signoff_phrases_all_fail(self) -> None:
        signoff_phrases = [
            "anyway bye",
            "hope that helps",
            "have a good night",
            "thanks for listening",
            "thanks for watching",
            "that's all for today",
            "goodnight guys",
            "see you tomorrow",
        ]
        for phrase in signoff_phrases:
            draft = {
                "format": "talking",
                "angle": "sweet_gf_warmth",
                "spoken": f"you should come over later, {phrase}.",
            }
            res = stg.validate_draft(draft)
            self.assertFalse(res["ok"], f"Expected FAIL for robotic signoff '{phrase}'")
            codes = {v["code"] for v in res["violations"]}
            self.assertIn("robotic_signoff_forbidden", codes, f"Missing code for '{phrase}'")

    def test_anti_slop_and_prop_stuffing_still_fail(self) -> None:
        sloppy = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": "plot twist my guy, hold my starbucks cup while you watch till the end.",
        }
        res = stg.validate_draft(sloppy)
        self.assertFalse(res["ok"])
        codes = {v["code"] for v in res["violations"]}
        self.assertIn("ai_slop_phrase", codes)
        self.assertIn("prop_stuffing", codes)

    def test_cli_heuristics_flags_accepted_as_harmless_noops(self) -> None:
        draft_json = json.dumps(
            {
                "format": "talking",
                "angle": "personal_invite",
                "spoken": "are you really gonna stay up scrolling past midnight when you could just come over?",
            }
        )
        buf_ok = io.StringIO()
        with redirect_stdout(buf_ok):
            rc_ok = stg.main(
                [
                    "--draft-json",
                    draft_json,
                    "--heuristics",
                    "H01,H02,H03,H04,H05",
                    "--require-heuristics",
                ]
            )
        self.assertEqual(rc_ok, 0)
        parsed_ok = json.loads(buf_ok.getvalue())
        self.assertTrue(parsed_ok["ok"])
        self.assertEqual(parsed_ok["heuristics"], [])

        bad_json = json.dumps(
            {
                "format": "talking",
                "angle": "personal_invite",
                "spoken": "you should come over tonight, anyway bye.",
            }
        )
        buf_fail = io.StringIO()
        with redirect_stdout(buf_fail):
            rc_fail = stg.main(["--draft-json", bad_json, "--require-heuristics"])
        self.assertEqual(rc_fail, 1)
        parsed_fail = json.loads(buf_fail.getvalue())
        self.assertFalse(parsed_fail["ok"])
        self.assertIn("robotic_signoff_forbidden", {v["code"] for v in parsed_fail["violations"]})


if __name__ == "__main__":
    unittest.main()
