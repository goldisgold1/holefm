"""wrapup-1202 C-PO12: no subtitle burn (~8 min CPU a Reel) while posting is held: Zernio refuses for payment (R-ZERNIO-PAY) or
production is held (R-LAUNCH-HOLD). The Reel waits with a named reason and is burned once a send can happen. A Reel already captioned
is not held here (nothing to burn). Stubs and temp files only (the autopost harness of tests/test_post_fix_1201)."""
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import wake_dispatch as WD  # noqa: E402
from tests.test_post_fix_1201 import Env, ready_row  # noqa: E402

REAL_CAPTION = AP.caption
SLOT = "2026-12-01T18:15:00-05:00"
HELD = AP.ENCODE_HOLD_PREFIX + " (Zernio refuses: payment required)"


class RunHonoursTheHold(Env):
    resend = {}

    def test_held_reel_waits_named_and_is_not_queued(self):
        with mock.patch.object(AP, "caption", lambda row, c, log, dry: HELD), \
                mock.patch.object(AP, "candidates", lambda c: ([ready_row()], [])), mock.patch.object(AP, "next_slot", lambda *a: SLOT):
            out = AP.run()
        self.assertEqual(out["queued"], [])
        self.assertEqual([w["rv_id"] for w in out["waiting"]], ["RV1"])
        self.assertTrue(out["waiting"][0]["why"].startswith(AP.ENCODE_HOLD_PREFIX))
        self.assertEqual(self.rec()["waiting_reason"], "posting held (subtitles wait)")
        self.assertIn("posting held (subtitles wait)", AP.CAPTION_HOLDS)   # it backs no slot hold on the next run
        self.assertFalse(self.posts_file.exists() and self.posts())

    def test_not_held_queues_as_before(self):
        with mock.patch.object(AP, "candidates", lambda c: ([ready_row()], [])), mock.patch.object(AP, "next_slot", lambda *a: SLOT):
            out = AP.run()
        self.assertEqual([q["rv_id"] for q in out["queued"]], ["RV1"])


class CaptionStep(unittest.TestCase):
    """caption() itself: held = no burn and no caption read; already captioned = never held; not held = the burn runs."""

    def setUp(self):
        rw = types.ModuleType("reel_workspace")
        rw.get_card = lambda ec: {"variants": [{"id": "RV1", "output": "/api/reel-workspace/media/x.mp4"}]}
        rw.media_path = lambda name: None   # no local file: the step stops right after the hold check
        p = mock.patch.dict(sys.modules, {"reel_workspace": rw})
        p.start()
        self.addCleanup(p.stop)
        for name in ("_burn", "_render_caption_text"):
            q = mock.patch.object(AP, name, side_effect=AssertionError(f"{name} ran while posting is held"))
            q.start()
            self.addCleanup(q.stop)
        s = mock.patch.object(AP, "_sub_state", lambda v, out, rec: (None, False))
        s.start()
        self.addCleanup(s.stop)
        self.row = {"ec_id": "EC1", "rv_id": "RV1", "output": "/api/reel-workspace/media/x.mp4"}

    def test_held_means_no_burn(self):
        st = REAL_CAPTION(self.row, {"encode_hold": "production held until launch (R-LAUNCH-HOLD)"}, {"rvs": {}}, False)
        self.assertTrue(st.startswith(AP.ENCODE_HOLD_PREFIX), st)
        self.assertIn("R-LAUNCH-HOLD", st)

    def test_already_captioned_is_never_held(self):
        log = {"rvs": {"RV1": {"captioned_output": self.row["output"]}}}
        self.assertEqual(REAL_CAPTION(self.row, {"encode_hold": "held"}, log, False), "captioned")

    def test_not_held_goes_on_to_the_burn_step(self):
        for c in ({}, {"encode_hold": ""}):   # a caller without the run's hold (no key) burns as before
            st = REAL_CAPTION(self.row, c, {"rvs": {}}, False)
            self.assertEqual(st, "error: the attached output is not a local file")   # past the hold, at the file step


class RunReadsTheHoldOnce(Env):
    resend = {}

    def test_run_passes_the_hold_to_caption(self):
        seen = []
        with mock.patch.object(AP, "encode_hold", lambda: "Zernio refuses: payment required"),                 mock.patch.object(AP, "caption", lambda row, c, log, dry: seen.append(c.get("encode_hold")) or HELD),                 mock.patch.object(AP, "candidates", lambda c: ([ready_row()], [])), mock.patch.object(AP, "next_slot", lambda *a: SLOT):
            out = AP.run()
        self.assertEqual(seen, ["Zernio refuses: payment required"])
        self.assertEqual(out.get("encode_hold"), "Zernio refuses: payment required")
        self.assertEqual(out["queued"], [])


class EncodeHold(unittest.TestCase):
    """encode_hold() reads the two holds from their own homes: the hourly Zernio read and the production switch file."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="po12_"))
        self.addCleanup(shutil.rmtree, self.d, True)
        self.zr, self.ar = self.d / "zernio_reads_run.json", self.d / "production_autorelease.json"
        for p in (mock.patch.object(RP, "ZERNIO_RUN", self.zr), mock.patch.object(WD, "AUTORELEASE", self.ar)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, payment, on):
        now = datetime.now(timezone.utc)
        self.zr.write_text(json.dumps({"at": (now - timedelta(minutes=10)).isoformat(), "payment": payment, "why": "payment required"}))
        self.ar.write_text(json.dumps({"on": on, "batch_mode": on}))

    def test_payment_refusal_holds(self):
        self.put(True, True)
        self.assertIn("Zernio refuses", AP.encode_hold())

    def test_production_held_holds(self):
        self.put(False, False)
        self.assertIn("R-LAUNCH-HOLD", AP.encode_hold())

    def test_paid_and_production_on_burns(self):
        self.put(False, True)
        self.assertEqual(AP.encode_hold(), "")

    def test_unreadable_switch_file_is_no_hold_here(self):
        self.put(False, True)
        self.ar.write_text("{half")
        self.assertEqual(AP.encode_hold(), "")

    def test_old_payment_flag_does_not_hold(self):
        self.put(False, True)
        self.zr.write_text(json.dumps({"at": "2026-11-01T00:00:00+00:00", "payment": True}))
        self.assertEqual(AP.encode_hold(), "")


if __name__ == "__main__":
    unittest.main()
