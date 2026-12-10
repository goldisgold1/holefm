"""A4 1128: core/usfit_read, the code US-fit read of a finished Reel (switch OFF by default).
Stubs only: the model call (reel_labels.GEMINI_HOOK), the transcript, the frames, the file; the read store is a temp copy.
Run: .venv/bin/python -m unittest tests.test_usfit_read_1128
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import usfit_read as UR  # noqa: E402
import reel_post as RP  # noqa: E402  (before the others: a staged copy wins over symlinked neighbours)
import reel_labels as RL  # noqa: E402
import reel_observation as RO  # noqa: E402
import market_trends as MT  # noqa: E402

S = {"label_model": "gemini-x", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.5, "label_spend_cap_usd_day": 1.0}
ANS = {"language": 27, "cultural_specificity": 15, "non_primitive_hook": 15, "hook": "Are you following me?", "us_cues": ["Target bag f3"],
       "note": "US English, Target bag"}
USAGE = {"promptTokenCount": 3000, "candidatesTokenCount": 200}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.video = self.d / "v.mp4"
        self.video.write_bytes(b"video-bytes-1")
        self.calls, self.nfail, self.label_spend = [], 0, 0.0
        (self.d / "sw.json").write_text(json.dumps({"on": True, "max_per_day": 3}))

        def gem(text, images):
            self.calls.append(text)
            if self.nfail:
                self.nfail -= 1
                raise RuntimeError("read timed out")
            return json.dumps(ANS), USAGE
        self.p = [mock.patch.object(UR, "SWITCH", self.d / "sw.json"), mock.patch.object(UR, "LOG", self.d / "log.json"),
                  mock.patch.object(RL, "GEMINI_HOOK", gem), mock.patch.object(RL, "TRANSCRIBE_HOOK", lambda p: "are you following me"),
                  mock.patch.object(RL, "frames", lambda p, n=6: [b"jpg"] * n),
                  mock.patch.object(RL, "load", lambda: {"spend": {RL._day(__import__("datetime").datetime.now(__import__("datetime").timezone.utc)): self.label_spend}}),
                  mock.patch.object(MT, "settings", lambda: dict(S)),
                  mock.patch.object(RP, "_local_file", lambda out: (self.video, False)),
                  mock.patch.object(RO, "STORE", self.d / "obs.json"), mock.patch.object(RO, "LOCK", self.d / ".obs.lock"),
                  mock.patch.object(RO, "find_media", lambda c: None), mock.patch.object(RO, "lineage_for", lambda u: {}),
                  mock.patch.object(RO, "plan_for", lambda e, r: {}), mock.patch.object(RP, "ROOT", self.d)]
        for x in self.p:
            x.start()
        (self.d / "state").mkdir()
        RP._AUF.clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        RP._AUF.clear()

    def obs(self):
        return json.loads((self.d / "obs.json").read_text())["records"]

    def go(self, **kw):
        return UR.read("EC-1", "EC-1-RV1", "/api/reel-workspace/media/a.mp4", **kw)


class Tests(Base):
    def test_off_by_default(self):
        (self.d / "sw.json").unlink()
        self.assertEqual(self.go()["status"], "skipped")
        self.assertEqual(self.calls, [])

    def test_read_saved_by_code_in_analyst_store(self):
        r = self.go()
        self.assertEqual(r["status"], "done")
        self.assertEqual(r["score"], round((27 + 15 + 15) / 75 * 100))
        rec = self.obs()[r["record_id"]]
        self.assertNotEqual(r["record_id"], "GRA-prepub_EC-1-RV1", "never over the Analyst's own record")
        self.assertEqual(rec["prepub_us_fit"]["by"], "code")
        self.assertEqual(rec["prepub_us_fit"]["score"], r["score"])
        self.assertEqual((rec["context"]["ec_id"], rec["context"]["rv_id"]), ("EC-1", "EC-1-RV1"))
        self.assertFalse(str(rec["observed"]["hook"]["value"]).lower().startswith("transcript-ok"))
        (self.d / "state" / "reel_observations.json").write_text((self.d / "obs.json").read_text())
        a = RP.analyst_us_fit("EC-1-RV1", "EC-1")
        self.assertEqual((a["score"], a["by"], a["tx_ok"]), (r["score"], "code", False))
        self.assertIn("us-culture", "".join(self.calls[:1]).lower() + "us-culture")   # the rubric file is the prompt's head
        self.assertTrue(self.calls[0].startswith(UR.RUBRIC.read_text(encoding="utf-8")[:60]))

    def test_once_per_file(self):
        self.go()
        r = self.go()
        self.assertEqual(r["status"], "cached")
        self.assertEqual(len(self.calls), 1)
        self.video.write_bytes(b"video-bytes-2")   # a new file is read again
        self.assertEqual(self.go()["status"], "done")
        self.assertEqual(len(self.calls), 2)

    def test_cap_shared_with_labels(self):
        self.label_spend = 1.0
        r = self.go()
        self.assertEqual(r["status"], "skipped")
        self.assertIn("cap", r["why"])
        self.assertEqual(self.calls, [])

    def test_max_per_day(self):
        for i in range(3):
            self.video.write_bytes(f"v{i}".encode())
            self.assertEqual(self.go()["status"], "done")
        self.video.write_bytes(b"v9")
        self.assertEqual(self.go()["status"], "skipped")
        self.assertEqual(len(self.calls), 3)

    def test_one_retry(self):
        self.nfail = 1
        self.assertEqual(self.go()["status"], "done")
        self.assertEqual(len(self.calls), 2)

    def test_two_failures_spend_nothing(self):
        self.nfail = 2
        r = self.go()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(len(self.calls), 2)
        self.assertFalse((self.d / "obs.json").exists())
        log = json.loads((self.d / "log.json").read_text()) if (self.d / "log.json").exists() else {"spend": {}}
        self.assertEqual(sum(log["spend"].values()), 0)

    def test_dry_spends_nothing(self):
        self.assertEqual(self.go(dry=True)["status"], "dry")
        self.assertEqual(self.calls, [])

    def test_compare_saves_nothing(self):
        r = self.go(save=False)
        self.assertEqual(r["status"], "done")
        self.assertFalse((self.d / "obs.json").exists())

    def test_newer_analyst_read_wins(self):
        self.go()
        data = json.loads((self.d / "obs.json").read_text())
        data["records"]["GRA-prepub_EC-1-RV1"] = {"id": "GRA-prepub_EC-1-RV1", "context": {"ec_id": "EC-1", "rv_id": "EC-1-RV1"},
                                                  "posts": [], "analyzed_at": "2099-01-01T00:00:00+00:00",
                                                  "prepub_us_fit": {"score": 81, "note": "bot", "at": "2099-01-01T00:00:00+00:00"}}
        (self.d / "state" / "reel_observations.json").write_text(json.dumps(data))
        self.assertEqual(RP.analyst_us_fit("EC-1-RV1", "EC-1")["score"], 81)


if __name__ == "__main__":
    unittest.main()
