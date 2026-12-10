"""ap1128 builder O: media_autoclean never picked up C1-REPAIR-20261108-EC01-RV2. Cause (records, Nov 10): rv_upscale attached the
1080p file at 12:15, then the bridge's auto-attach put the SAME 720p source back at 12:17 (qa passed). rv_upscale stays "upscaled"
(it never redoes a Reel), media_autoclean's upscale list only takes a Reel whose output is still the 1080p file, and its Review
list skips every 720p output: the Reel fell between the two for ever. Now: an upscaled Reel whose current output is the very
source the upscale was made from (from_output) is offered with its 1080p file, sent from its CURRENT output (so put re-attaches
the BOTH file over the 720p). Any other output (a new render) is still left alone. Stubs only (temp state, no ffprobe, no cards).
Run: .venv/bin/python -m unittest tests.test_media_autoclean_revert_1128"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import media_autoclean as MA  # noqa: E402

SRC = "https://ai.holeacquisition.com/bridge/files/KEYKEYKEY1/C1-REPAIR-EC01-wan3_0-66c3.mp4"
UP = "/api/reel-workspace/media/13206a86e9ee38950bcd7df0441cb74a.mp4"


class Revert(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="autoclean1128-"))
        (self.tmp / "state").mkdir()
        self.file = self.tmp / "RV2-1080.mp4"
        self.file.write_bytes(b"x" * 10)
        self.ups = {"C1-RV2": {"status": "upscaled", "ec_id": "C1-EC01", "file": str(self.file), "to_output": UP, "from_output": SRC}}
        self.ap = {"rvs": {}}
        self.v = {"id": "C1-RV2", "output": SRC, "qa_status": "passed"}
        self.p = [mock.patch.object(MA, "ROOT", self.tmp),
                  mock.patch.object(MA, "load", lambda: {"on": True, "rvs": {}, "log": []}),
                  mock.patch.object(MA, "_variant", lambda ec, rv: (None, {"id": ec}, self.v)),
                  mock.patch.object(MA, "probe", lambda f: {"width": 1080, "height": 1920, "duration": 12.0}),
                  mock.patch.object(MA, "sha", lambda f: UP.rsplit("/", 1)[-1][:32] + "0" * 32),   # ap1128 H: the upscale's own file
                  mock.patch.object(MA, "_review_rows", lambda d, have: [])]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()

    def rows(self):
        (self.tmp / "state" / "rv_upscale.json").write_text(json.dumps({"rvs": self.ups}))
        (self.tmp / "state" / "autopost.json").write_text(json.dumps(self.ap))
        return MA._pending_rows()

    def test_upscale_overwritten_by_its_own_source_is_offered(self):
        r = self.rows()
        self.assertEqual([x["rv_id"] for x in r], ["C1-RV2"])
        self.assertEqual(r[0]["_file"], str(self.file))         # the 1080p file goes to the media tool, never the 720p
        self.assertEqual(r[0]["_output"], SRC)                  # sent from the CURRENT output: put re-attaches over it
        self.assertEqual(r[0]["wh"], "1080x1920")

    def test_still_the_upscale_is_offered_as_before(self):
        self.v["output"] = UP
        r = self.rows()
        self.assertEqual([(x["rv_id"], x["_output"]) for x in r], [("C1-RV2", UP)])

    def test_a_new_render_is_left_alone(self):
        self.v["output"] = "/api/reel-workspace/media/ffffffffffffffffffffffffffffffff.mp4"
        self.assertEqual(self.rows(), [])

    def test_published_captioned_or_missing_file_left_alone(self):
        self.v["published_url"] = "https://instagram.com/reel/x"
        self.assertEqual(self.rows(), [])
        self.v.pop("published_url")
        self.ap = {"rvs": {"C1-RV2": {"captioned_output": SRC}}}
        self.assertEqual(self.rows(), [])
        self.ap = {"rvs": {}}
        self.file.unlink()
        self.assertEqual(self.rows(), [])

    def test_a_720p_upscale_file_is_never_sent(self):
        with mock.patch.object(MA, "probe", lambda f: {"width": 720, "height": 1280, "duration": 12.0}):
            self.assertEqual(self.rows(), [])

    def test_sent_records_the_current_output_so_put_checks_against_it(self):
        saved = {}
        with mock.patch.object(MA, "save", lambda d: saved.update(d)), mock.patch("builtins.print"):
            self.rows()
            self.assertEqual(MA.cmd_sent("C1-RV2"), 0)
        rec = saved["rvs"]["C1-RV2"]
        self.assertEqual((rec["status"], rec["from_output"], rec["src_file"]), ("in_media_tool", SRC, str(self.file)))


if __name__ == "__main__":
    unittest.main()
