"""Verification suite for vert-autobirth-1207:
1. R-SUPPLY cadence fix: R-BANK-GATE / cluster_bank.GATE & gate() use usable>=18, creators>=5, new_per_week=0.
2. Zero-junk auto-birth guard in verticals.py: block |other, other:*, does_not_fit, ?, '' and non-ICP formats
   (only talking, skit, pov_skit, car may auto-birth).
3. All 109 connector pins SHA256 unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path("/home/admin/reels-expert")
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestVertAutobirth1207(unittest.TestCase):
    def test_r_bank_gate_aligned_with_r_supply(self):
        import cluster_bank as CB

        ror = json.loads((ROOT / "state" / "rules_of_record.json").read_text(encoding="utf-8"))
        by_id = {r["id"]: r for r in ror["rules"]}
        val = by_id["R-BANK-GATE"]["value"]
        self.assertEqual(val["usable"], 18)
        self.assertEqual(val["creators"], 5)
        self.assertEqual(val["new_per_week"], 0)

        self.assertEqual(CB.GATE["usable"], 18)
        self.assertEqual(CB.GATE["creators"], 5)
        self.assertEqual(CB.GATE["new_per_week"], 0)
        self.assertEqual(CB.gate_cfg()["new_per_week"], 0)

    def test_gate_passes_without_weekly_cadence(self):
        import cluster_bank as CB

        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        ws = CB._weeks_back(now, 4)
        weeks_map = dict(zip(ws, [3, 2, 1, 0]))
        row = {"bank": {"have": {"usable": 18, "creators": 5}, "weeks": weeks_map, "first_week": ws[0]}}
        res = CB.gate(row, now=now)
        self.assertTrue(res["pass"], f"Expected gate pass for usable=18, creators=5, weeks=[3,2,1,0]; got {res}")
        self.assertEqual(res["miss"], [])
        self.assertEqual(res["have"]["weeks"], [3, 2, 1, 0])

        # Also passes when history is shorter than 4 weeks (e.g. scraper/labeller paused or new pile)
        row_short = {"bank": {"have": {"usable": 18, "creators": 5}, "weeks": {ws[-1]: 0}, "first_week": ws[-1]}}
        self.assertTrue(CB.gate(row_short, now=now)["pass"])

        # Still fails when usable < 18 or creators < 5
        row_low_u = {"bank": {"have": {"usable": 17, "creators": 5}, "weeks": weeks_map, "first_week": ws[0]}}
        self.assertFalse(CB.gate(row_low_u, now=now)["pass"])
        row_low_c = {"bank": {"have": {"usable": 18, "creators": 4}, "weeks": weeks_map, "first_week": ws[0]}}
        self.assertFalse(CB.gate(row_low_c, now=now)["pass"])

    def test_zero_junk_autobirth_guard_helper_and_self_approve(self):
        import verticals as V

        blocked = [
            "skit|other",
            "talking|other",
            "talking|other:custom_note",
            "skit|does_not_fit",
            "talking|?",
            "talking|",
            "other|playful_double_meaning_tease",
            "dance|singled_out_a_personal_invitation_to_him",
            "dance|other",
            "pose|singled_out_a_personal_invitation_to_him",
            "mirror|playful_double_meaning_tease",
            "walk|playful_double_meaning_tease",
            "outfit|playful_double_meaning_tease",
        ]
        for cell in blocked:
            self.assertFalse(V.autobirth_allowed(cell), f"{cell} must be blocked from auto-birth")

        allowed = [
            "talking|playful_double_meaning_tease",
            "skit|singled_out_a_personal_invitation_to_him",
            "pov_skit|adored_and_praised_girlfriend_warmth",
            "car|uninhibited_sexual_candour",
        ]
        for cell in allowed:
            self.assertTrue(V.autobirth_allowed(cell), f"{cell} must be allowed for auto-birth")

        # End-to-end self_approve in isolated temp state_dir
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            props = {}
            candidates = [
                "skit|other",
                "talking|other",
                "dance|singled_out_a_personal_invitation_to_him",
                "pose|singled_out_a_personal_invitation_to_him",
                "talking|playful_double_meaning_tease",
            ]
            for c in candidates:
                props[c] = {
                    "status": "for Vincent",
                    "volume": {"usable": 25, "creators": 8, "weeks": [3, 2, 1, 0], "test_gate": True},
                }
            state_doc = {"approved": {}, "watching": {}, "joins": {}, "proposals": props, "log": []}
            (td_path / "verticals.json").write_text(json.dumps(state_doc), encoding="utf-8")

            hook_calls = []
            old_hook = V.BANK_HOOK
            V.BANK_HOOK = lambda kind, vid, entry: hook_calls.append((kind, vid, entry))
            try:
                approved = V.self_approve(candidates, now=datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc), state_dir=td_path, dry=False)
            finally:
                V.BANK_HOOK = old_hook

            self.assertEqual([r["pile"] for r in approved], ["talking|playful_double_meaning_tease"])
            self.assertEqual(len(hook_calls), 1)
            saved = json.loads((td_path / "verticals.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["approved"]), 1)
            self.assertEqual(saved["approved"]["V-1"]["from_pile"], "talking|playful_double_meaning_tease")

    def test_sweep_piles_blocks_junk_and_allows_clean(self):
        import verticals as V

        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        labels = {}
        reels = {}
        recs = {}

        def add_pile(prefix: str, fmt: str, des: str, n: int = 18):
            for i in range(n):
                code = f"{prefix}_{i:02d}"
                labels[code] = {"lv": 5, "format": fmt, "format_closed": fmt, "desire": des}
                reels[code] = {"creator": f"creator_{i % 6}", "posted_at": "2026-11-20T12:00:00Z", "duration": 15.0}
                recs[code] = {"status": "judged", "us": {"score": 80, "parts": {"language": 25}}, "media": {"transcription_status": "ok", "duration_seconds": 15.0}}

        add_pile("j1", "skit", "other")
        add_pile("j2", "talking", "other")
        add_pile("j3", "dance", "singled_out_a_personal_invitation_to_him")
        add_pile("j4", "pose", "singled_out_a_personal_invitation_to_him")
        add_pile("ok1", "car", "playful_double_meaning_tease")

        inp = {"reels": reels, "recs": recs, "dead": frozenset()}
        with tempfile.TemporaryDirectory() as td:
            res = V.sweep_piles(labels=labels, inp=inp, now=now, state_dir=pathlib.Path(td), dry=True)
            self.assertEqual(res["proposals"], ["car|playful_double_meaning_tease"])

    def test_zero_connector_pin_violations_sha256(self):
        cfg = json.loads(pathlib.Path("/opt/hole-mcp/private/active-config.json").read_text(encoding="utf-8"))
        mpins = set(cfg.get("personal_task_runtime", {}).get("marketing_pins", []))
        cpins = set(cfg.get("backend", {}).get("combined_native_pins", []))
        all_pins = sorted(mpins | cpins)
        self.assertEqual(len(all_pins), 109)

        before = json.loads(pathlib.Path("/root/ap1129/AUDIT_ENG/vert-autobirth-1207/pins_before.json").read_text(encoding="utf-8"))
        mismatches = []
        for rel in all_pins:
            p = ROOT / rel
            cur = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
            if cur != before.get(rel):
                mismatches.append(rel)
        self.assertEqual(mismatches, [], f"PIN VIOLATION! Modified pinned files: {mismatches}")


if __name__ == "__main__":
    unittest.main()
