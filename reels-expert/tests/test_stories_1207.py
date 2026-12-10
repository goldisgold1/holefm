"""stories-1207 tests: story_picks -> story_image_feed wiring, FIDELITY checklist line, and Image Inspector scorer."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "core", ROOT / "tools", ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import reel_inspector as RI  # noqa: E402
import story_image_feed as SF  # noqa: E402
import story_picker as SP  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
SCORER_PATH = Path("/root/ap1129/AUDIT_ENG/stories-1207/score_story_inspector_1207.py")


class _FakeInspo:
    def __init__(self, items: dict, handles: dict | None = None):
        self.data = {"items": items, "handles": handles or {"alice": {"active": True}}}

    def _read(self):
        return self.data

    def _locked(self):
        data = self.data
        class _Ctx:
            def __enter__(self_inner):
                return data
            def __exit__(self_inner, *exc):
                return False
        return _Ctx()


def _make_image(tmp: Path, name: str) -> str:
    p = tmp / name
    p.write_bytes(b"\xff\xd8\xff\xd9")
    return str(p)


class TestStoryPicksWiring(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.acct1 = "ig_zernio_6ac0704905b4c2dc2d964e85"
        self.acct2 = "ig_zernio_6ac074bc5e8dfee7dca46e28"
        self.items = {}
        for slot in ("cta_selfie", "selfie", "scenery_daily"):
            for i in range(1, 20):
                iid = f"alice:{slot}_{i:02d}"
                img_path = _make_image(self.tmp, f"{slot}_{i:02d}.jpg")
                it = {
                    "id": iid,
                    "handle": "alice",
                    "type": slot,
                    "media_type": "image",
                    "path": img_path,
                    "taken_at": f"2026-12-01T{i:02d}:00:00Z",
                }
                if slot == "cta_selfie":
                    it["labels"] = {"cta": {"box": {"x": 0.1, "y": 0.5, "w": 0.4, "h": 0.1}}}
                self.items[iid] = it
        self.caps_file = self.tmp / "caps.json"
        self.caps_file.write_text(json.dumps({
            "caps": {"daily_usd": 50.0, "monthly_usd": 500.0, "jobs_per_day": 50, "signed": {"live": True}},
            "today": {"day": "2026-12-07", "img": 0.0},
            "month": {"month": "2026-12", "img": 0.0},
            "jobs_today": 0,
            "at_ts": datetime.now(timezone.utc).timestamp(),
        }), encoding="utf-8")
        self.hold_file = self.tmp / "stories_hold.json"
        self.hold_file.write_text(json.dumps({"on": False}), encoding="utf-8")
        self.feed_state = self.tmp / "story_image_feed.json"
        self.feed_log = self.tmp / "story_image_feed.log.jsonl"
        self.picks_file = self.tmp / "story_picks.json"
        self.picks_lock = self.tmp / ".story_picks.lock"

    def tearDown(self):
        self._td.cleanup()

    def _runway_stub(self, short_cta=14, short_selfie=14, short_scenery=14):
        return {
            "target_days": 14,
            "image_jobs_open": [],
            "accounts": [
                {
                    "account": self.acct1,
                    "label": "@scarlett.rose.i",
                    "days_left": 0.0,
                    "short_by_stories": short_cta + short_selfie + short_scenery,
                    "short_by_cta": short_cta,
                    "cta": {"days_left": 0.0},
                    "types": {
                        "cta_selfie": {"short_by": short_cta},
                        "selfie": {"short_by": short_selfie},
                        "scenery_daily": {"short_by": short_scenery},
                    },
                },
                {
                    "account": self.acct2,
                    "label": "@scarlett.isz.rose",
                    "days_left": 0.0,
                    "short_by_stories": short_cta + short_selfie + short_scenery,
                    "short_by_cta": short_cta,
                    "cta": {"days_left": 0.0},
                    "types": {
                        "cta_selfie": {"short_by": short_cta},
                        "selfie": {"short_by": short_selfie},
                        "scenery_daily": {"short_by": short_scenery},
                    },
                },
            ],
        }

    def test_picks_first_and_scenery_zero_gen_and_elle_fallback(self):
        # Put 1 cta_selfie, 1 selfie, 1 scenery_daily in story_picks.json
        # Plus 1 overruled/rejected selfie that must be skipped, and 1 manual Elle send as fallback
        self.items["alice:selfie_05"]["sent"] = {"by": "Elle", "at": "2026-12-06T10:00:00Z", "purpose": "selfie", "model": None}
        self.items["alice:selfie_02"]["sent"] = {"by": "Story Picker", "at": "2026-12-06T09:00:00Z", "purpose": "selfie", "model": None}
        picks_doc = {
            "v": 1,
            "accounts": {
                self.acct1: {
                    "2026-12-07": {
                        "cta_selfie": {"item": "alice:cta_selfie_01", "by": "Story Picker", "at": "2026-12-07T00:00:00Z", "request_id": "storypicker-1"},
                        "selfie": {"item": "alice:selfie_01", "by": "Story Picker", "at": "2026-12-07T00:00:00Z", "request_id": "storypicker-2"},
                        "scenery_daily": {"item": "alice:scenery_daily_01", "by": "Story Picker", "at": "2026-12-07T00:00:00Z", "request_id": "storypicker-3"},
                    },
                    "2026-12-08": {
                        # Stale rejected item must be skipped
                        "selfie": {"item": "alice:selfie_02", "by": "Story Picker", "at": "2026-12-07T00:00:00Z", "request_id": "storypicker-4"},
                    },
                }
            },
            "rejections": [
                {"id": "rj_1", "account": self.acct1, "day": "2026-12-08", "slot": "selfie", "item": "alice:selfie_02", "by": "Elle", "at": "2026-12-07T01:00:00Z", "reason": "no", "refilled_at": None}
            ],
            "requests": {},
        }
        self.picks_file.write_text(json.dumps(picks_doc), encoding="utf-8")

        with mock.patch.object(SF, "PICKS", self.picks_file), \
             mock.patch.object(SF, "CAPS", self.caps_file), \
             mock.patch.object(SF, "HOLD", self.hold_file), \
             mock.patch.object(SF, "STATE", self.feed_state), \
             mock.patch.object(SF, "LOG", self.feed_log), \
             mock.patch.object(SF, "_used_inspo", return_value=set()), \
             mock.patch.object(SF, "_paused_handles", return_value=set()), \
             mock.patch.object(SF, "_model_persona", return_value=None), \
             mock.patch.object(SF.SI, "runway", return_value=self._runway_stub(short_cta=1, short_selfie=2, short_scenery=1)), \
             mock.patch.object(SF.SI, "_inspo_items", return_value=self.items), \
             mock.patch.object(SF.SI, "_read", return_value={"scenery": {}, "imports": {}}):
            p = SF.plan(account=self.acct1, max_jobs=2, per_job=5)

        self.assertIsNone(p.get("stop"))
        # Jobs contain cta_selfie_01, selfie_01 (pick first), selfie_05 (Elle fallback) — NOT selfie_02 (rejected) and NOT scenery_daily_01
        job_ids = [s["inspo_id"] for j in p["jobs"] for s in j["sources"]]
        self.assertIn("alice:cta_selfie_01", job_ids)
        self.assertIn("alice:selfie_01", job_ids)
        self.assertIn("alice:selfie_05", job_ids)
        self.assertNotIn("alice:selfie_02", job_ids)
        self.assertNotIn("alice:scenery_daily_01", job_ids)
        # Pick comes before fallback
        self.assertLess(job_ids.index("alice:selfie_01"), job_ids.index("alice:selfie_05"))
        # Scenery goes to zero-gen direct repost path
        scenery = p.get("scenery_reposts") or []
        self.assertEqual([s["inspo_id"] for s in scenery], ["alice:scenery_daily_01"])
        self.assertEqual(scenery[0]["est_usd"], 0.0)
        self.assertEqual(scenery[0]["kind"], "scenery_repost")

    def test_stories_hold_blocks_both_jobs_and_scenery(self):
        self.hold_file.write_text(json.dumps({"on": True}), encoding="utf-8")
        with mock.patch.object(SF, "HOLD", self.hold_file), \
             mock.patch.object(SF, "CAPS", self.caps_file), \
             mock.patch.object(SF, "STATE", self.feed_state), \
             mock.patch.object(SF.SI, "runway", return_value=self._runway_stub()):
            p = SF.plan(account=self.acct1)
        self.assertIn("hold", (p.get("stop") or "").lower())
        self.assertEqual(p["jobs"], [])
        self.assertEqual(p.get("scenery_reposts") or [], [])

    def test_14_day_schedule_both_ig_accounts_zero_repeats_dry_run(self):
        fake_si = _FakeInspo(self.items)
        accs = [
            {"account": self.acct1, "label": "@scarlett.rose.i", "model": None},
            {"account": self.acct2, "label": "@scarlett.isz.rose", "model": None},
        ]
        with mock.patch.object(SP, "STATE", self.tmp), \
             mock.patch.object(SP, "STORE", self.picks_file), \
             mock.patch.object(SP, "LOCK", self.picks_lock), \
             mock.patch.object(SP, "INSPO_HOOK", fake_si), \
             mock.patch.object(SP, "ACCOUNTS_HOOK", lambda: accs):
            days = SP.window(NOW)
            self.assertEqual(len(days), 14)
            for acc in (self.acct1, self.acct2):
                for idx, day in enumerate(days, 1):
                    for slot in SP.SLOTS:
                        SP.pick_save(
                            acc, day, slot, f"alice:{slot}_{idx:02d}",
                            request_id=f"storypicker-{acc[-4:]}-{day}-{slot}",
                            why="14d dry-run test", now=NOW,
                        )
            ch = SP.check(now=NOW)
            self.assertTrue(ch["ok"], msg=str(ch))
            for acc in (self.acct1, self.acct2):
                self.assertEqual(ch["accounts"][acc]["picked"], 42)
                self.assertEqual(ch["accounts"][acc]["holes"], [])
                self.assertEqual(ch["accounts"][acc]["repeats"], [])
                self.assertEqual(ch["accounts"][acc]["wrong"], [])

            with mock.patch.object(SF, "PICKS", self.picks_file), \
                 mock.patch.object(SF, "CAPS", self.caps_file), \
                 mock.patch.object(SF, "HOLD", self.hold_file), \
                 mock.patch.object(SF, "STATE", self.feed_state), \
                 mock.patch.object(SF, "LOG", self.feed_log), \
                 mock.patch.object(SF, "_used_inspo", return_value=set()), \
                 mock.patch.object(SF, "_paused_handles", return_value=set()), \
                 mock.patch.object(SF, "_model_persona", return_value=None), \
                 mock.patch.object(SF.SI, "runway", return_value=self._runway_stub(14, 14, 14)), \
                 mock.patch.object(SF.SI, "_inspo_items", return_value=self.items), \
                 mock.patch.object(SF.SI, "_read", return_value={"scenery": {}, "imports": {}}):
                for acc in (self.acct1, self.acct2):
                    res = SF.run(live=False, account=acc, max_jobs=10, per_job=5)
                    self.assertFalse(res["live"])
                    all_srcs = [s for j in res["jobs"] for s in j["sources"]]
                    cta_cnt = sum(1 for s in all_srcs if s["purpose"] == "cta")
                    reg_cnt = sum(1 for s in all_srcs if s["purpose"] == "regular")
                    self.assertEqual(cta_cnt, 14)
                    self.assertEqual(reg_cnt, 14)
                    self.assertEqual(len(res.get("scenery_reposts") or []), 14)
                    # Zero repeats across all 42 planned items
                    ids = [s["inspo_id"] for s in all_srcs] + [s["inspo_id"] for s in res["scenery_reposts"]]
                    self.assertEqual(len(ids), 42)
                    self.assertEqual(len(set(ids)), 42)


class TestChecklistFidelityAndImages(unittest.TestCase):
    def test_fidelity_and_pic_lines_present(self):
        text = RI.CHECKLIST.read_text(encoding="utf-8")
        ids = RI.line_ids(text)
        self.assertIn("FIDELITY", ids)
        self.assertIn("the Reel lands the source's hook, beats and payoff", text)
        for pic in ("PIC_FACE", "PIC_HAIR", "PIC_SKIN", "PIC_BODY", "PIC_MARKS", "PIC_PROPS", "PIC_CLOTHES", "PIC_REAL", "PIC_STORY"):
            self.assertIn(pic, ids)


class TestStoryInspectorScorer(unittest.TestCase):
    def test_scorer_module_and_per_line_agreement(self):
        self.assertTrue(SCORER_PATH.is_file(), f"Missing {SCORER_PATH}")
        spec = importlib.util.spec_from_file_location("score_story_inspector_1207", SCORER_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Synthetic Elle truth (3 rows: approve, fix PIC_PROPS, reject PIC_STORY)
        truth = [
            {"file": "img:story:aaa", "decision": "PASS", "lines": [], "example": False},
            {"file": "img:story:bbb", "decision": "FIX", "lines": ["PIC_PROPS"], "example": False},
            {"file": "img:story:ccc", "decision": "FAIL", "lines": ["PIC_STORY"], "example": False},
        ]
        # 100% agreement judge
        perfect = {
            "img:story:aaa": {"verdict": "PASS", "lines": []},
            "img:story:bbb": {"verdict": "FIX", "lines": ["PIC_PROPS"]},
            "img:story:ccc": {"verdict": "FAIL", "lines": ["PIC_STORY"]},
        }
        rep_ok = mod.evaluate_verdicts(truth, perfect)
        self.assertTrue(rep_ok["ready_to_replace_elle"])
        self.assertEqual(rep_ok["scored_verdicts"], 3)

        # Empty shadow verdicts -> NOT ready to replace Elle
        rep_empty = mod.evaluate_verdicts(truth, {})
        self.assertFalse(rep_empty["ready_to_replace_elle"])
        self.assertEqual(rep_empty["scored_verdicts"], 0)


if __name__ == "__main__":
    unittest.main()
