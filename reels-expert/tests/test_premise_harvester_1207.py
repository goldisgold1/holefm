#!/usr/bin/env python3
"""
Unit & live-state verification tests for:
  - core/premise_harvester.py (2-Stream Angle-Sorted Premise Harvester)
  - core/script_translator_gate.py (Hard Deterministic Anti-Slop Gate)
  - state/premise_bank.json (live harvested bank)
  - /opt/hole-mcp/private/active-config.json connector pins integrity (untouched)
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import premise_harvester as ph
from core import script_translator_gate as gate


class TestStrictFourAngleSorting(unittest.TestCase):
    def test_valid_four_proven_angles(self) -> None:
        self.assertEqual(
            ph.classify_angle("If she holds eye contact and smiles across the room, walk up and say hi."),
            "personal_invite",
        )
        self.assertEqual(
            ph.classify_angle("Putting my head on his chest and telling him I am proud of him fixes everything."),
            "sweet_gf_warmth",
        )
        self.assertEqual(
            ph.classify_angle("When a guy grabs my waist and kisses my neck in the bedroom, instant turn on."),
            "spicy_candour",
        )
        self.assertEqual(
            ph.classify_angle("Get your mind out of the gutter, that double meaning sounded innocent in my head."),
            "double_meaning_tease",
        )

    def test_off_topic_lines_strictly_discarded(self) -> None:
        off_topic = [
            "Bitcoin just hit a new all time high and my mortgage rate dropped.",
            "How do I negotiate my software engineer salary on LinkedIn?",
            "What is the best tire pressure for a Honda Civic in winter?",
            "Too short",
            "",
        ]
        for line in off_topic:
            self.assertIsNone(ph.classify_angle(line), f"Expected discard for: {line!r}")

    def test_stream1_offline_fallback_populates_only_4_angles(self) -> None:
        s1 = ph.harvest_stream1(offline=True)
        self.assertEqual(set(s1["by_angle"].keys()), set(ph.PROVEN_ANGLES))
        for ang in ph.PROVEN_ANGLES:
            self.assertGreaterEqual(len(s1["by_angle"][ang]), 6, f"Angle {ang} too sparse")
            for item in s1["by_angle"][ang]:
                self.assertEqual(item["angle"], ang)


class TestFiveBlueprintGate(unittest.TestCase):
    def test_talking_pass_and_fail(self) -> None:
        ok_draft = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": "If I look back at you twice across the coffee shop, come say hi.",
        }
        res_ok = gate.validate_draft(ok_draft)
        self.assertTrue(res_ok["ok"], res_ok)

        too_long = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": " ".join(["word"] * 25),
        }
        res_fail = gate.validate_draft(too_long)
        self.assertFalse(res_fail["ok"])
        self.assertIn("word_limit_exceeded", {v["code"] for v in res_fail["violations"]})

    def test_meta_glasses_pov_pass_and_fail(self) -> None:
        ok_draft = {
            "format": "meta_glasses_pov",
            "angle": "personal_invite",
            "guy_trigger": "Wait, are you waiting for someone?",
            "scarlett_reply": "Only if you are finally going to sit down with me.",
        }
        self.assertTrue(gate.validate_draft(ok_draft)["ok"])

        bad_trigger = {
            "format": "meta_glasses_pov",
            "angle": "personal_invite",
            "guy_trigger": "One two three four five six seven eight nine",
            "scarlett_reply": "Come sit with me.",
        }
        res_trig = gate.validate_draft(bad_trigger)
        self.assertFalse(res_trig["ok"])
        self.assertIn("word_limit_exceeded", {v["code"] for v in res_trig["violations"]})

        bad_reply = {
            "format": "meta_glasses_pov",
            "angle": "personal_invite",
            "guy_trigger": "You free tonight?",
            "scarlett_reply": " ".join(["yes"] * 15),
        }
        res_rep = gate.validate_draft(bad_reply)
        self.assertFalse(res_rep["ok"])
        self.assertIn("word_limit_exceeded", {v["code"] for v in res_rep["violations"]})

    def test_skit_2p_3p_pass_and_fail(self) -> None:
        ok_draft = {
            "format": "skit_2p_3p",
            "angle": "double_meaning_tease",
            "beats": {
                "situation": "She sits on the couch folding laundry while he walks in.",
                "turn": "She pauses, looks up with a slow smirk, and drops the shirt.",
                "payoff": "He freezes in the doorway as she laughs.",
            },
            "spoken_twist": "I said I needed help finishing something fast, not whatever you just thought.",
        }
        self.assertTrue(gate.validate_draft(ok_draft)["ok"])

        missing_beat = {
            "format": "skit_2p_3p",
            "angle": "double_meaning_tease",
            "beats": {"situation": "Couch setup.", "turn": "She looks up."},
            "spoken_twist": "Short twist here.",
        }
        res_mb = gate.validate_draft(missing_beat)
        self.assertFalse(res_mb["ok"])
        self.assertIn("missing_beat", {v["code"] for v in res_mb["violations"]})

        long_twist = {
            "format": "skit_2p_3p",
            "angle": "double_meaning_tease",
            "beats": {"situation": "A", "turn": "B", "payoff": "C"},
            "spoken_twist": " ".join(["twist"] * 21),
        }
        res_lt = gate.validate_draft(long_twist)
        self.assertFalse(res_lt["ok"])
        self.assertIn("word_limit_exceeded", {v["code"] for v in res_lt["violations"]})

    def test_mic_interview_pass_and_fail(self) -> None:
        ok_draft = {
            "format": "mic_interview",
            "angle": "sweet_gf_warmth",
            "question": "What instantly makes you melt for a guy?",
            "answer": "When he remembers something small I mentioned last week without making a big deal.",
        }
        self.assertTrue(gate.validate_draft(ok_draft)["ok"])

        bad_q = {
            "format": "mic_interview",
            "angle": "sweet_gf_warmth",
            "question": " ".join(["ask"] * 11),
            "answer": "Short clean answer.",
        }
        self.assertFalse(gate.validate_draft(bad_q)["ok"])

        bad_a = {
            "format": "mic_interview",
            "angle": "sweet_gf_warmth",
            "question": "What do you want?",
            "answer": " ".join(["ans"] * 19),
        }
        self.assertFalse(gate.validate_draft(bad_a)["ok"])

    def test_snapchat_toc_pass_and_fail(self) -> None:
        ok_draft = {
            "format": "snapchat_toc",
            "angle": "sweet_gf_warmth",
            "text": "holding his hand in the car while he drives home",
            "spoken": "",
        }
        self.assertTrue(gate.validate_draft(ok_draft)["ok"])

        uppercase_fail = {
            "format": "snapchat_toc",
            "angle": "sweet_gf_warmth",
            "text": "Holding his hand in the car",
        }
        res_up = gate.validate_draft(uppercase_fail)
        self.assertFalse(res_up["ok"])
        self.assertIn("uppercase_forbidden", {v["code"] for v in res_up["violations"]})

        spoken_fail = {
            "format": "snapchat_toc",
            "angle": "sweet_gf_warmth",
            "text": "holding his hand in the car",
            "spoken": "hey guys",
        }
        res_sp = gate.validate_draft(spoken_fail)
        self.assertFalse(res_sp["ok"])
        self.assertIn("spoken_dialogue_forbidden", {v["code"] for v in res_sp["violations"]})

        long_fail = {
            "format": "snapchat_toc",
            "angle": "sweet_gf_warmth",
            "text": " ".join(["word"] * 15),
        }
        self.assertFalse(gate.validate_draft(long_fail)["ok"])


class TestAntiSlopAndFourGramGate(unittest.TestCase):
    def test_blocks_core_slop_phrases(self) -> None:
        for phrase in ("my guy", "plot twist", "fried as hell", "let's be real", "unpopular opinion"):
            draft = {
                "format": "talking",
                "angle": "personal_invite",
                "spoken": f"Hey {phrase} you should just come say hi.",
            }
            res = gate.validate_draft(draft)
            self.assertFalse(res["ok"], f"Failed to block slop phrase {phrase!r}")
            self.assertIn("ai_slop_phrase", {v["code"] for v in res["violations"]})

    def test_blocks_em_dash(self) -> None:
        draft = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": "I looked at you — come say hi.",
        }
        res = gate.validate_draft(draft)
        self.assertFalse(res["ok"])
        self.assertIn("em_dash_forbidden", {v["code"] for v in res["violations"]})

    def test_blocks_prop_stuffing(self) -> None:
        for prop in ("starbucks", "lanyard"):
            draft = {
                "format": "talking",
                "angle": "personal_invite",
                "spoken": f"Holding my {prop} waiting for you to walk over.",
            }
            res = gate.validate_draft(draft)
            self.assertFalse(res["ok"])
            self.assertIn("prop_stuffing", {v["code"] for v in res["violations"]})

    def test_blocks_multiple_ideas(self) -> None:
        draft_semicolon = {
            "format": "talking",
            "angle": "sweet_gf_warmth",
            "spoken": "I love cooking for him; also, guys need more sleep.",
        }
        res = gate.validate_draft(draft_semicolon)
        self.assertFalse(res["ok"])
        self.assertIn("multiple_ideas", {v["code"] for v in res["violations"]})

        draft_three_sentences = {
            "format": "talking",
            "angle": "sweet_gf_warmth",
            "spoken": "Walk over. Say hi. Buy dinner.",
        }
        res3 = gate.validate_draft(draft_three_sentences)
        self.assertFalse(res3["ok"])
        self.assertIn("multiple_ideas", {v["code"] for v in res3["violations"]})

    def test_blocks_four_gram_clone_of_source_transcript(self) -> None:
        sources = ["If you ever catch me staring at you from across the bar just walk over"]
        clone_draft = {
            "format": "talking",
            "angle": "personal_invite",
            "spoken": "When you catch me staring at you from the corner say hi.",
        }
        res = gate.validate_draft(clone_draft, source_transcripts=sources)
        self.assertFalse(res["ok"])
        self.assertIn("four_gram_clone", {v["code"] for v in res["violations"]})


class TestLivePremiseBankAndConnectorPins(unittest.TestCase):
    def test_live_premise_bank_structure_and_anchors(self) -> None:
        bank_path = ROOT / "state" / "premise_bank.json"
        self.assertTrue(bank_path.exists(), "state/premise_bank.json missing")
        bank = json.loads(bank_path.read_text(encoding="utf-8"))
        self.assertEqual(bank["schema"], "premise-bank.v1")
        self.assertEqual(bank["cost_usd"], 0.0)
        self.assertEqual(bank["proven_angles"], list(ph.PROVEN_ANGLES))
        self.assertEqual(bank["format_blueprints"], list(ph.FORMAT_BLUEPRINTS))

        s2 = bank["stream2_viral_anchors"]
        self.assertGreater(s2["total_joined_reels"], 1000)
        # Top 5 real 500K+ anchors per angle
        for ang in ph.PROVEN_ANGLES:
            anchors = s2["top_5_anchors_500k_by_angle"][ang]
            self.assertEqual(len(anchors), 5, f"Expected 5 500K+ anchors for {ang}")
            for a in anchors:
                self.assertGreaterEqual(a["views"], 500_000)
                self.assertEqual(a["angle"], ang)
                self.assertIn("what_happens", a)
                self.assertIn("multiplier", a)
        # Skit blocking skeletons for meta_glasses_pov & skit_2p_3p
        for fmt in ("meta_glasses_pov", "skit_2p_3p"):
            for ang in ph.PROVEN_ANGLES:
                skels = s2["skit_blocking_skeletons"][fmt][ang]
                self.assertGreaterEqual(len(skels), 1, f"Missing skeleton for {fmt} x {ang}")
                self.assertIn("0s_setup", skels[0]["beats"])
                self.assertIn("3s_turn", skels[0]["beats"])
                self.assertIn("6s_payoff", skels[0]["beats"])

    def test_all_connector_pins_in_active_config_untouched(self) -> None:
        cfg_path = Path("/opt/hole-mcp/private/active-config.json")
        self.assertTrue(cfg_path.exists(), "active-config.json missing")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

        pin_maps = [
            cfg.get("personal_task_runtime", {}).get("marketing_pins", {}),
            cfg.get("backend", {}).get("combined_native_pins", {}),
            cfg.get("production_workflow_runtime", {}).get("transport", {}).get("wavespeed_source_pins", {}),
        ]
        all_pins: dict[str, str] = {}
        for pm in pin_maps:
            if isinstance(pm, dict):
                all_pins.update(pm)

        self.assertGreaterEqual(len(all_pins), 109, f"Expected >=109 connector pins, found {len(all_pins)}")
        mismatches = []
        for rel, expected_sha in all_pins.items():
            full = ROOT / rel
            if not full.exists():
                mismatches.append((rel, "MISSING", expected_sha))
                continue
            actual_sha = hashlib.sha256(full.read_bytes()).hexdigest()
            if actual_sha != expected_sha:
                mismatches.append((rel, actual_sha, expected_sha))

        self.assertEqual(mismatches, [], f"Pinned files modified: {mismatches[:5]}")


if __name__ == "__main__":
    unittest.main()
