"""rp-1127 FIX B (Vincent 2026-11-27 "Yes, fix all"): approved Reels held in the post queue because Instagram answers yt-dlp with
HTTP 400 for the source caption, and autopost rewrote waiting_at every run (age always 0 h).
R-CAPTION: post text = the source Reel's caption, never our own. Now, when the fetch fails, the post text falls back to what we
stored about the SOURCE Reel: the card's own source caption field, then the sourcing scrape's caption, then the source Reel's own
spoken words (state/prepub_transcript.json sources). Other creators' @handles / #tags are removed. Nothing stored = still waits.
The FIRST waiting_at is kept while a Reel keeps waiting.
Run: python3 tests/test_autopost_caption_fallback_1127.py"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import autopost as AP  # noqa: E402

URL = "https://www.instagram.com/someone/reel/DcTESTcode1"
FAIL = mock.Mock(returncode=1, stdout="", stderr="ERROR: [Instagram] DcTESTcode1: HTTP Error 400: Bad Request")


class Fallback(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="apfb_"))
        self.card = {"id": "EC-T", "workspace": {"source_url": URL}}
        self.rw = types.ModuleType("reel_workspace")
        self.rw.get_card = lambda ec: self.card if ec == "EC-T" else None
        self.sourcing = {"reels": {"DcTESTcode1": {"caption": ""}}}
        self.prepub = {"sources": {"ig:DcTESTcode1|abc": {"text": "Your package came to my house again @someone #fyp"}}}
        self.p = [mock.patch.object(AP, "CAPS", self.tmp / "caps.json"), mock.patch.dict(sys.modules, {"reel_workspace": self.rw}),
                  mock.patch.object(AP.subprocess, "run", return_value=FAIL)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def call(self, dry=False):
        (self.tmp / "sourcing.json").write_text(json.dumps(self.sourcing))
        (self.tmp / "prepub.json").write_text(json.dumps(self.prepub))
        with mock.patch.object(AP, "SOURCING", self.tmp / "sourcing.json"), mock.patch.object(AP, "PREPUB", self.tmp / "prepub.json"):
            return AP.source_caption(URL, {}, dry, ec_id="EC-T")

    def test_failed_fetch_uses_source_transcript(self):
        text, how = self.call()
        self.assertEqual(text, "Your package came to my house again")
        self.assertIn("fallback", how)

    def test_card_source_caption_wins(self):
        self.card["workspace"]["source_caption"] = "new neighbor, wwd first? #genx"
        self.sourcing["reels"]["DcTESTcode1"]["caption"] = "scraped caption"
        self.assertEqual(self.call()[0], "new neighbor, wwd first?")

    def test_scraped_source_caption_beats_transcript(self):
        self.sourcing["reels"]["DcTESTcode1"]["caption"] = "Would you help her? #colorado"
        self.assertEqual(self.call()[0], "Would you help her?")

    def test_nothing_stored_still_waits(self):
        self.prepub = {"sources": {}}
        text, how = self.call()
        self.assertIsNone(text)
        self.assertIn("400", how)

    def test_dry_run_shows_the_fallback_without_fetching(self):
        text, how = self.call(dry=True)
        self.assertEqual(text, "Your package came to my house again")
        AP.subprocess.run.assert_not_called()

    def test_fallback_is_cached_so_instagram_is_not_hit_every_run(self):
        self.call()
        AP.subprocess.run.reset_mock()
        self.assertEqual(self.call()[0], "Your package came to my house again")
        AP.subprocess.run.assert_not_called()


class FirstWaitingAtKept(unittest.TestCase):
    def test_waiting_at_not_overwritten(self):
        tmp = Path(tempfile.mkdtemp(prefix="apwa_"))
        log = tmp / "autopost.json"
        log.write_text(json.dumps({"rvs": {"EC-T-RV1": {"waiting": "old reason", "waiting_at": "2026-11-20T10:00:00Z",
                                                        "captioned_output": "/o.mp4"}}, "runs": []}))
        rp = types.ModuleType("reel_post")
        rp.post_gate_sweep = lambda dry=False: {"held": [], "failed": []}
        row = {"ec_id": "EC-T", "rv_id": "EC-T-RV1", "test_id": "t1", "output": "/o.mp4", "source_url": URL, "profile_id": "p"}
        with mock.patch.object(AP, "LOG", log), mock.patch.object(AP, "RUN_LOCK", tmp / ".lock"), \
                mock.patch.object(AP, "CFG", tmp / "cfg.json"), mock.patch.dict(sys.modules, {"reel_post": rp}), \
                mock.patch.object(AP, "candidates", lambda c: ([dict(row)], [])), \
                mock.patch.object(AP, "caption", lambda *a, **k: "captioned"), \
                mock.patch.object(AP, "source_caption", lambda *a, **k: (None, "source caption not readable: HTTP 400")), \
                mock.patch.object(AP, "analyst_wakes", lambda *a, **k: {}):
            AP.run(dry=False)
            AP.run(dry=False)
        rec = json.loads(log.read_text())["rvs"]["EC-T-RV1"]
        self.assertEqual(rec["waiting"], "source caption not readable: HTTP 400")
        self.assertEqual(rec["waiting_at"], "2026-11-20T10:00:00Z")


if __name__ == "__main__":
    unittest.main(verbosity=1)
