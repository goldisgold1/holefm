"""audit1-1202 (rules 2026.12.02-24, the R-LAUNCH-HOLD one-Reel exception; Vincent Dec 2: "Yes, run one Reel"): the ONE audit Reel
named in state/one_reel_pass.json may be burned (and so sent) while production is held. Every other Reel stays held, the Zernio payment
hold is never lifted, and the pass ends by itself at its expiry. Stubs and temp files only."""
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
RV = "EC-DRAFT-309863E17D-RV1"
LAUNCH = "production held until launch (R-LAUNCH-HOLD): nothing is posted on an unfinished machine"


class Temp(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.p = self.d / "one_reel_pass.json"

    def write(self, **kw):
        self.p.write_text(json.dumps({"rv_id": RV, "expires": "2026-12-04T00:00:00Z", **kw}))


class PassFile(Temp):
    def test_absent_file_is_no_pass(self):
        self.assertFalse(AP.one_reel_pass(RV, NOW, self.p))

    def test_only_the_named_rv(self):
        self.write()
        self.assertTrue(AP.one_reel_pass(RV, NOW, self.p))
        self.assertFalse(AP.one_reel_pass("EC-DRAFT-309863E17D-RV2", NOW, self.p))
        self.assertFalse(AP.one_reel_pass("", NOW, self.p))
        self.assertFalse(AP.one_reel_pass(None, NOW, self.p))

    def test_expires_by_itself(self):
        self.write()
        self.assertFalse(AP.one_reel_pass(RV, datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc), self.p))

    def test_no_expiry_or_unreadable_is_no_pass(self):
        self.p.write_text(json.dumps({"rv_id": RV}))
        self.assertFalse(AP.one_reel_pass(RV, NOW, self.p))
        self.p.write_text("{")
        self.assertFalse(AP.one_reel_pass(RV, NOW, self.p))

    def test_the_pass_names_encode_holds_own_launch_text(self):
        f = self.d / "production_autorelease.json"
        f.write_text(json.dumps({"on": False, "batch_mode": False}))
        with mock.patch.object(RP, "zernio_refuses", lambda: ""), mock.patch.object(WD, "AUTORELEASE", f):
            self.assertTrue(AP.encode_hold().startswith(AP.ONE_REEL_LIFTS))


class CaptionHonoursThePass(unittest.TestCase):
    def setUp(self):
        rw = types.ModuleType("reel_workspace")
        rw.get_card = lambda ec: {"variants": [{"id": RV, "output": "/api/reel-workspace/media/x.mp4"}]}
        rw.media_path = lambda name: None   # no local file: the step stops right after the hold check
        p = mock.patch.dict(sys.modules, {"reel_workspace": rw})
        p.start()
        self.addCleanup(p.stop)
        for name in ("_burn", "_render_caption_text"):
            q = mock.patch.object(AP, name, side_effect=AssertionError(f"{name} ran"))
            q.start()
            self.addCleanup(q.stop)
        s = mock.patch.object(AP, "_sub_state", lambda v, out, rec: (None, False))
        s.start()
        self.addCleanup(s.stop)

    def caption(self, rv, hold, passed):
        row = {"ec_id": "EC1", "rv_id": rv, "output": "/api/reel-workspace/media/x.mp4"}
        with mock.patch.object(AP, "one_reel_pass", lambda r, *a, **k: passed and r == RV):
            return AP.caption(row, {"encode_hold": hold}, {"rvs": {}}, False)

    def test_named_reel_passes_the_launch_hold(self):
        self.assertEqual(self.caption(RV, LAUNCH, True), "error: the attached output is not a local file")

    def test_other_reel_stays_held(self):
        self.assertTrue(self.caption("EC-OTHER-RV1", LAUNCH, True).startswith(AP.ENCODE_HOLD_PREFIX))

    def test_zernio_payment_hold_is_never_lifted(self):
        self.assertTrue(self.caption(RV, "Zernio refuses: payment required", True).startswith(AP.ENCODE_HOLD_PREFIX))

    def test_no_pass_stays_held(self):
        self.assertTrue(self.caption(RV, LAUNCH, False).startswith(AP.ENCODE_HOLD_PREFIX))


if __name__ == "__main__":
    unittest.main()
