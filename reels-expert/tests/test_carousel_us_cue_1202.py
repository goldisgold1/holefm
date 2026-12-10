"""trials-1202 GP-1: a direct-copy carousel Test carries the strict US cue (temp files and stubs only; carousels stay held).
Vincent 2026-11-29: "Do we add subtle us cues" / "But it need strict us cues cause it can hurt our profile US cuss , cuz if it
get pusj to japan that hurt iutgoing reels".
 1 direct mode: the brief has the Test's US ITEM line (the us_item of its package) and the legend lists the US ITEM image;
   plan.usr_package carries that one image; the rest of the direct copy stays (outfit and scene from the source slide)
 2 no US item stored = the direct brief as before (no line, no image)
 3 no stale words in any mode: Brand Core / BC-01 (removed Nov 22) and "Elle's Approve" (carousels need no Approve since Dec 1)
Run: .venv/bin/python -m unittest tests.test_carousel_us_cue_1202
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="gp1-1202-"))
for k in ("CSG_STATE_DIR", "CSG_MEDIA_DIR"):
    os.environ[k] = str(TMP / k)
    (TMP / k).mkdir(exist_ok=True)

import carousel_sourcing as CSG  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
US = {"id": "L-US1", "tag": "us_item", "description": "a Starbucks cup on the table"}
OUT = {"id": "L-O1", "tag": "outfit", "description": "white tank top"}
BG = {"id": "L-B1", "tag": "background", "description": "Texas kitchen"}
POST = {"code": "Kus1", "creator": "amy", "slides": 3, "posted_at": "2026-11-30T10:00:00+00:00", "url": "https://www.instagram.com/p/Kus1/"}


def job(mode, pkg):
    d = {"items": {"Kus1": {"creator": "amy", "slides": 3, "url": POST["url"], "sent_by": "Elle",
                            "review": {"score": 80, "us": 70, "cluster": None},
                            "copy": {"mode": mode, "account_row": {"profile_id": "ig_1", "account": "@her", "stage": "stage_a", "test_id": "T1"}}}}}
    with mock.patch.object(CSG, "_posts", return_value={"Kus1": POST}), \
            mock.patch.object(CSG, "media_state", return_value={"slides": [{"n": i, "file": f"s{i}.jpg"} for i in (1, 2, 3)]}), \
            mock.patch.object(CSG, "cc_list", return_value={}), mock.patch.object(CSG, "_usr_package", return_value=pkg), \
            mock.patch.object(CSG, "_usr_links", side_effect=lambda p: {f: dict(e, link="https://x/" + e["id"]) for f, e in (p or {}).items()}), \
            mock.patch.object(CSG, "_elle_task_id", return_value=None):
        return CSG._copy_job_m1("Kus1", d, NOW)


class DirectUsCue(unittest.TestCase):
    def test_direct_brief_carries_the_us_item(self):
        a = job("direct", {"outfit": OUT, "background": BG, "us_item": US})
        b = a["brief_text"]
        self.assertIn("US ITEM, small and natural in the scene: a Starbucks cup on the table", b)
        self.assertIn("the US ITEM image", b)
        self.assertEqual(set(a["plan"]["usr_package"]), {"us_item"})
        self.assertEqual(a["plan"]["usr_package"]["us_item"]["link"], "https://x/L-US1")

    def test_rest_of_the_direct_copy_stays(self):
        b = job("direct", {"outfit": OUT, "background": BG, "us_item": US})["brief_text"]
        self.assertIn("DIRECT COPY for", b)
        self.assertIn("Scene, pose, framing, camera, outfit and the source expression come from each source slide", b)
        self.assertIn("last image = the SOURCE SLIDE (scene, pose, framing, outfit and light only)", b)
        for w in ("OUTFIT on every slide", "BACKGROUND on every slide", "USR OUTFIT", "USR BACKGROUND", "white tank top", "Texas kitchen"):
            self.assertNotIn(w, b)

    def test_no_us_item_stored_leaves_the_direct_brief_as_before(self):
        a = job("direct", {"outfit": OUT, "background": BG})
        self.assertNotIn("US ITEM", a["brief_text"])
        self.assertIsNone(a["plan"]["usr_package"])

    def test_usr_mode_still_carries_it(self):
        b = job("usr", {"outfit": OUT, "background": BG, "us_item": US})["brief_text"]
        self.assertIn("US ITEM, small and natural in the scene: a Starbucks cup on the table", b)
        self.assertIn("then the USR OUTFIT image, the USR BACKGROUND image, the US ITEM image", b)


class StaleWords(unittest.TestCase):
    def test_no_brand_core_and_no_approve_in_any_mode(self):
        for mode in ("direct", "usr", "remix"):
            b = job(mode, {"outfit": OUT, "background": BG, "us_item": US})["brief_text"]
            self.assertNotIn("Brand Core", b, mode)
            self.assertNotIn("BC-01", b, mode)
            self.assertNotIn("Elle's Approve", b, mode)
            self.assertIn("no Approve", b, mode)
            self.assertIn("Never post or schedule.", b, mode)


if __name__ == "__main__":
    unittest.main()
