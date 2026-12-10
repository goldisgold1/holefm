"""loops2-1203 Loop 3: Story & Carousel outcome feedback -> Story Picker (S1) & Carousel Sources (C1).
Temp state only, never touches live state.
  F1 story outcomes (views + link_taps) score winning idea types & creators; Elle rejections penalize creator; missing metrics ignored
  F2 carousel outcomes (carousel_posts + zernio_reel_reads 48h views/likes/saves + carousel_sources market x) score winning creators
  F3 atomic write of state/sc_feedback.json (0644), idempotent rebuild, graceful neutral fallback when missing/corrupt
  F4 story_picker.queue() ranks winning creators first, pushes recently-used 14d items to bottom, and exposes slot_order
  F5 carousel_sources.summary() and due_handles() rank winning creators first; neutral when sc_feedback.json absent
Run: python3 -m unittest tests.test_sc_feedback_1203"""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="scf1203_"))
os.environ["SC_FEEDBACK_STATE_DIR"] = str(TMP)
os.environ["SP_STATE_DIR"] = str(TMP)
os.environ["CS_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))

import sc_feedback as SCF  # noqa: E402
import story_picker as SP  # noqa: E402
import carousel_sources as CS  # noqa: E402

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
D0 = "2026-12-07"


def _write(name: str, obj) -> Path:
    p = TMP / name
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    return p


def _clear():
    for p in TMP.glob("*"):
        if p.is_file():
            p.unlink()


class _FakeLib:
    def __init__(self, items, handles=None):
        self.d = {
            "handles": handles or {
                "win_creator": {"active": True},
                "mid_creator": {"active": True},
                "lose_creator": {"active": True},
            },
            "items": items,
        }

    def _read(self):
        return self.d

    @contextmanager
    def _locked(self):
        yield self.d

    def media_link(self, iid):
        return {"url": f"https://x/{iid}"}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TestSCFeedback(unittest.TestCase):
    def setUp(self):
        _clear()
        SP.ACCOUNTS_HOOK = lambda: [{"account": "acc1", "label": "One", "model": "M1"}]
        SP.HOLD_HOOK = lambda: None

    def test_f1_story_outcomes_score_creators_and_types(self):
        _write("story_inspo.json", {
            "items": {
                "win:1": {"id": "win:1", "handle": "win_creator", "type": "cta_selfie", "media_type": "image"},
                "win:2": {"id": "win:2", "handle": "win_creator", "type": "cta_selfie", "media_type": "image"},
                "lose:1": {"id": "lose:1", "handle": "lose_creator", "type": "selfie", "media_type": "image"},
                "lose:2": {"id": "lose:2", "handle": "lose_creator", "type": "selfie", "media_type": "image"},
                "rej:1": {"id": "rej:1", "handle": "rej_creator", "type": "selfie", "media_type": "image"},
            }
        })
        _write("story_picks.json", {
            "v": 1,
            "accounts": {
                "acc1": {
                    "2026-12-01": {"cta_selfie": {"item": "win:1"}},
                    "2026-12-02": {"cta_selfie": {"item": "win:2"}},
                    "2026-12-03": {"selfie": {"item": "lose:1"}},
                    "2026-12-04": {"selfie": {"item": "lose:2"}},
                    "2026-12-05": {"selfie": {"item": "rej:1"}},
                }
            },
            "rejections": [
                {"id": "rj_1", "account": "acc1", "day": "2026-12-06", "slot": "selfie", "item": "rej:1", "by": "Elle"},
                {"id": "rj_2", "account": "acc1", "day": "2026-12-07", "slot": "selfie", "item": "rej:1", "by": "Elle"},
            ],
            "requests": {},
        })
        _write("story_reads.json", {
            "acc1": {
                "2026-12-01": {"posted": 1, "views": 500, "link_taps": 25},
                "2026-12-02": {"posted": 1, "views": 420, "link_taps": 18},
                "2026-12-03": {"posted": 1, "views": 30, "link_taps": 0},
                "2026-12-04": {"posted": 1, "views": 25, "link_taps": 0},
                "2026-12-05": {"posted": 1},  # missing views/taps -> ignored, not zeroed
            }
        })
        res = SCF.build(TMP)
        st = res["story"]
        self.assertGreater(st["creators"]["win_creator"]["weight"], st["creators"]["lose_creator"]["weight"])
        self.assertGreater(st["idea_types"]["cta_selfie"]["weight"], st["idea_types"]["selfie"]["weight"])
        self.assertLess(st["creators"]["rej_creator"]["weight"], 1.0)
        self.assertEqual(st["creators"]["rej_creator"]["n"], 0)  # missing metrics not counted as 0

    def test_f2_carousel_outcomes_and_market_sources(self):
        _write("carousel_sources.json", {
            "posts": {
                "CODEWIN": {"code": "CODEWIN", "creator": "car_win", "kind": "carousel", "likes": 4000, "x": 3.5, "posted_at": "2026-12-01T00:00:00+00:00"},
                "CODELOSE": {"code": "CODELOSE", "creator": "car_lose", "kind": "carousel", "likes": 200, "x": 0.4, "posted_at": "2026-12-01T00:00:00+00:00"},
                "CODEMKT": {"code": "CODEMKT", "creator": "car_mkt_only", "kind": "carousel", "likes": 2500, "x": 2.8, "posted_at": "2026-12-01T00:00:00+00:00"},
            },
            "handles": {},
            "requests": [],
            "scraper": {},
        })
        _write("carousel_posts.json", {
            "posts": [
                {"job_id": "job-1", "profile_id": "acc1", "source_code": "CODEWIN", "url": "https://www.instagram.com/p/OWNWIN1/", "status": "posted"},
                {"job_id": "job-2", "profile_id": "acc1", "source_code": "CODELOSE", "url": "https://www.instagram.com/p/OWNLOSE1/", "status": "posted"},
            ]
        })
        _write("zernio_reel_reads.json", {
            "acc1": {
                "zp1": {"url": "https://www.instagram.com/p/OWNWIN1/", "reads": {"48": {"views": 8000, "likes": 400, "saves": 90, "shares": 20}}},
                "zp2": {"url": "https://www.instagram.com/p/OWNLOSE1/", "reads": {"48": {"views": 120, "likes": 3, "saves": 0, "shares": 0}}},
            }
        })
        res = SCF.build(TMP)
        cr = res["carousel"]["creators"]
        self.assertGreater(cr["car_win"]["weight"], cr["car_lose"]["weight"])
        self.assertEqual(cr["car_win"]["own_n"], 1)
        self.assertEqual(cr["car_win"]["own_saves"], 90)
        self.assertGreater(cr["car_mkt_only"]["weight"], cr["car_lose"]["weight"])

    def test_f3_atomic_write_and_corrupt_fallback(self):
        out = SCF.build(TMP)
        p = TMP / "sc_feedback.json"
        self.assertTrue(p.exists())
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)
        loaded = SCF.load_weights(TMP)
        self.assertEqual(loaded["schema"], out["schema"])
        # Corrupt file -> safe neutral fallback
        p.write_text("{not-json", encoding="utf-8")
        fb = SCF.load_weights(TMP)
        self.assertEqual(fb["story"]["creators"], {})
        self.assertEqual(fb["carousel"]["creators"], {})

    def test_f4_story_picker_queue_uses_weights_and_avoids_recent_repeats(self):
        # Write feedback weights: win_creator > lose_creator; cta_selfie > selfie
        _write("sc_feedback.json", {
            "schema": "sc-feedback.v1",
            "story": {
                "idea_types": {
                    "cta_selfie": {"weight": 1.6},
                    "scenery_daily": {"weight": 1.1},
                    "selfie": {"weight": 0.7},
                },
                "creators": {
                    "win_creator": {"weight": 1.8},
                    "lose_creator": {"weight": 0.6},
                },
            },
            "carousel": {"creators": {}},
        })
        items = {
            "win:old_fresh": {"id": "win:old_fresh", "handle": "win_creator", "type": "selfie", "media_type": "image", "taken_at": "2026-11-01"},
            "win:used": {"id": "win:used", "handle": "win_creator", "type": "selfie", "media_type": "image", "taken_at": "2026-12-05"},
            "lose:newest": {"id": "lose:newest", "handle": "lose_creator", "type": "selfie", "media_type": "image", "taken_at": "2026-12-06"},
        }
        SP.INSPO_HOOK = _FakeLib(items)
        # Pick win:used on D0 so it's a recent repeat within 14 days
        SP.pick_save("acc1", D0, "selfie", "win:used", request_id="storypicker-used-1", now=NOW)
        q = SP.queue("acc1", now=NOW)
        ids_ranked = [r["id"] for r in q["ideas"]["selfie"]]
        # Fresh winning creator first, losing creator second, recently-used item last!
        self.assertEqual(ids_ranked, ["win:old_fresh", "lose:newest", "win:used"])
        self.assertEqual(q["feedback"]["slot_order"][0], "cta_selfie")

    def test_f5_carousel_sources_ranks_winning_creators_first(self):
        _write("research_workspace.json", {
            "creators": {
                "c_lose": {"handle": "c_lose", "status": "active"},
                "c_win": {"handle": "c_win", "status": "active"},
            }
        })
        d = {
            "posts": {
                "P1": {"code": "P1", "url": "https://www.instagram.com/p/P1/", "creator": "c_lose", "kind": "carousel", "likes": 1000, "x": 2.0, "posted_at": "2026-12-01T00:00:00+00:00"},
                "P2": {"code": "P2", "url": "https://www.instagram.com/p/P2/", "creator": "c_win", "kind": "carousel", "likes": 900, "x": 1.8, "posted_at": "2026-12-01T00:00:00+00:00"},
            },
            "handles": {},
            "requests": [],
            "scraper": {},
        }
        # Without feedback: P1 (x=2.0) ranks before P2 (x=1.8), and due_handles alphabetical (c_lose, c_win)
        s0 = CS.summary(now=NOW, d=d)
        self.assertEqual(s0["top"][0]["creator"], "@c_lose")
        self.assertEqual(CS.due_handles(d, NOW), ["c_lose", "c_win"])

        # With feedback weights favoring c_win (2.0 vs 0.6): c_win ranks first in top, top_creators, AND due_handles!
        _write("sc_feedback.json", {
            "schema": "sc-feedback.v1",
            "story": {"idea_types": {}, "creators": {}},
            "carousel": {
                "creators": {
                    "c_win": {"weight": 2.0, "own_n": 3},
                    "c_lose": {"weight": 0.6, "own_n": 3},
                }
            },
        })
        s1 = CS.summary(now=NOW, d=d)
        self.assertEqual(s1["top"][0]["creator"], "@c_win")
        self.assertEqual(s1["top_creators"][0]["creator"], "c_win")
        self.assertEqual(CS.due_handles(d, NOW), ["c_win", "c_lose"])


if __name__ == "__main__":
    unittest.main()
