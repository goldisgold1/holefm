"""ap1129 UPSCALE: a WaveSpeed "Insufficient credits" answer must not use up a Reel's 1080p tries (Nov 29).

Measured Nov 29: since 00:42 UTC WaveSpeed answered "Insufficient credits"; 9 Reels each spent their MAX_TRIES (2) on it and
were then skipped for good, so they could never get their 1080p copy and never pass the post gate.
Rules proved here (temp state only; the upscale call is a stub, nothing reaches WaveSpeed):
 1. a no-credit answer keeps the Reel eligible (its tries are not used up);
 2. while the provider is out of credits, at most one probe call per back-off window (PROVIDER_WAIT_MIN, doubling to
    PROVIDER_WAIT_MAX_MIN), never one per Reel per run;
 3. Reels already stuck with the no-credit text (old records, tries 2) come back by themselves once credits return;
    a Reel that failed for another reason stays skipped;
 4. once-only (upscaled_once) and daily_max still hold;
 5. the funds card says the truth: new Reels cannot post, N waiting; never "stay at 720p".
Run: .venv/bin/python tests/test_upscale_no_credit_1129.py"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import rv_upscale as RU  # noqa: E402

NOCREDIT = ('RuntimeError: wavespeed run failed: ✖ Failed to submit prediction: HTTP 400: {"code":400,"message":"Insufficient '
            'credits. Please top up your account to continue (https://wavespeed.ai/top-up)."}\n')
OTHER = ('RuntimeError: wavespeed run failed: ✖ Failed to submit prediction: HTTP 400: {"code":4006,"message":"Could not read '
         'the duration of the provided media."}\n')
T0 = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def cand(n):
    return {"ec_id": f"EC-T{n}", "rv_id": f"EC-T{n}-RV1", "output": f"https://x/bridge/files/K/EC-T{n}.mp4", "qa_status": "passed"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ru1129-"))
        self.p = [mock.patch.object(RU, "STATE", self.tmp), mock.patch.object(RU, "STORE", self.tmp / "rv_upscale.json"),
                  mock.patch.object(RU, "LOCK", self.tmp / ".lock"), mock.patch.object(RU, "WORK", self.tmp / "work"),
                  mock.patch.object(RU, "PROBE_HOOK", lambda p: {"width": 720, "height": 1280, "duration": 8.0, "audio": True}),
                  mock.patch.object(RU, "_spend_ok", lambda: None),
                  mock.patch.object(RU, "_new_render_since", lambda c, d: False),
                  mock.patch.object(RU, "_funds", lambda: (None, 0.0, 0.25), create=True)]   # never the real balance file
        for x in self.p:
            x.start()
        import reel_post
        self.p.append(mock.patch.object(reel_post, "_local_file", lambda o: (Path("/nonexistent/" + o.rsplit("/", 1)[-1]), False)))
        self.p[-1].start()
        self.cands = [cand(1), cand(2), cand(3)]
        self.p.append(mock.patch.object(RU, "candidates", lambda now=None: list(self.cands)))
        self.p[-1].start()
        self.calls = []
        self.credits = False

    def tearDown(self):
        for x in self.p:
            x.stop()

    def fake_upscale(self, c, log=print):
        self.calls.append(c["rv_id"])
        if not self.credits:
            raise RuntimeError(NOCREDIT.split("RuntimeError: ", 1)[1])
        return {"ec_id": c["ec_id"], "from_output": c["output"], "at": RU._iso(), "status": "upscaled",
                "to_output": c["output"] + ".1080", "cost_usd_est": 0.0072}

    def run_at(self, t):
        with mock.patch.object(RU, "upscale_one", self.fake_upscale):
            return RU.run(now=t, log=lambda *_: None)

    def store(self):
        return json.loads((self.tmp / "rv_upscale.json").read_text())

    def seed(self, d):
        (self.tmp / "rv_upscale.json").write_text(json.dumps(d))


class NoCreditKeepsTries(Base):
    def test_no_credit_does_not_skip_the_reel_forever(self):
        for i in range(8):                                   # ~40 min of 5-min runs with no credits
            self.run_at(T0 + timedelta(minutes=5 * i))
        self.credits = True
        for i in range(30):                                  # credits back: the next 2.5 h of runs
            self.run_at(T0 + timedelta(minutes=45 + 5 * i))
        st = {k: v.get("status") for k, v in self.store()["rvs"].items()}
        self.assertEqual({"EC-T1-RV1": "upscaled", "EC-T2-RV1": "upscaled", "EC-T3-RV1": "upscaled"}, st,
                         "every Reel that failed only for no credits must get its 1080p once credits are back")

    def test_out_of_credit_means_one_probe_per_window_not_one_per_run(self):
        for i in range(12):                                  # 1 h of 5-min runs, credits out
            self.run_at(T0 + timedelta(minutes=5 * i))
        self.assertLessEqual(len(self.calls), 1 + 60 // getattr(RU, "PROVIDER_WAIT_MIN", 15),
                             f"provider called {len(self.calls)} times in 1 h while out of credits")
        self.assertGreaterEqual(len(self.calls), 1, "a probe must still happen, or recovery never starts")


class StuckRecordsComeBack(Base):
    def test_old_stuck_records_recover_only_if_no_credit(self):
        at = (T0 - timedelta(hours=2)).isoformat()
        self.seed({"config": {"enabled": True, "daily_max": 20}, "upscaled_once": [], "log": [
            {"at": at, "rv_id": "EC-T1-RV1", "status": "error", "error": NOCREDIT}],
            "rvs": {"EC-T1-RV1": {"ec_id": "EC-T1", "from_output": cand(1)["output"], "at": at, "status": "error", "error": NOCREDIT, "tries": 2},
                    "EC-T2-RV1": {"ec_id": "EC-T2", "from_output": cand(2)["output"], "at": at, "status": "error", "error": OTHER, "tries": 2}}})
        self.cands = [cand(1), cand(2)]
        self.credits = True
        for i in range(6):
            self.run_at(T0 + timedelta(minutes=5 * i))
        rv = self.store()["rvs"]
        self.assertEqual("upscaled", rv["EC-T1-RV1"]["status"], "stuck only for no credits -> eligible again")
        self.assertEqual("error", rv["EC-T2-RV1"]["status"], "a Reel that failed for another reason stays skipped")
        self.assertNotIn("EC-T2-RV1", self.calls)

    def test_once_only_and_daily_cap_hold(self):
        at = (T0 - timedelta(hours=2)).isoformat()
        today = T0.date().isoformat()
        rvs = {f"X{i}": {"status": "upscaled", "at": today + "T01:00:00+00:00"} for i in range(20)}
        rvs["EC-T1-RV1"] = {"ec_id": "EC-T1", "from_output": cand(1)["output"], "at": at, "status": "error", "error": NOCREDIT, "tries": 2}
        self.seed({"config": {"enabled": True, "daily_max": 20}, "upscaled_once": ["EC-T2-RV1"], "log": [], "rvs": rvs})
        self.cands = [cand(1), cand(2)]
        self.credits = True
        r = self.run_at(T0)
        self.assertEqual([], self.calls, "daily_max 20 already used: nothing may be called")
        self.assertIn("daily_max", str(r.get("waiting")))
        self.assertNotIn("EC-T2-RV1", r.get("todo") or [], "an RV upscaled once is never upscaled again")


class LowBalanceMeansNoCall(Base):
    def test_fresh_low_balance_means_no_call_and_a_top_up_lets_the_probe_go(self):
        at = (T0 - timedelta(hours=2)).isoformat()
        self.seed({"config": {"enabled": True, "daily_max": 20}, "upscaled_once": [], "log": [
            {"at": at, "rv_id": "EC-T1-RV1", "status": "error", "error": NOCREDIT}],
            "rvs": {"EC-T1-RV1": {"ec_id": "EC-T1", "from_output": cand(1)["output"], "at": at, "status": "error", "error": NOCREDIT, "tries": 2}}})
        self.cands = [cand(1)]
        bal = {"v": 0.04}
        with mock.patch.object(RU, "_funds", lambda: (bal["v"], self.t.timestamp(), 0.25), create=True):
            for i in range(24):                                   # 2 h of runs, the free balance read says $0.04
                self.t = T0 + timedelta(minutes=5 * i)
                self.run_at(self.t)
            self.assertEqual([], self.calls, "a fresh balance under the floor: the provider must not be called at all")
            self.assertEqual(2, RU._real_tries(self.store()["rvs"]["EC-T1-RV1"]) + 2, "nothing reset or used while waiting")
            bal["v"], self.credits = 5.0, True                    # the auto top-up ran
            self.t = T0 + timedelta(hours=2, minutes=5)
            self.run_at(self.t)
        self.assertEqual(["EC-T1-RV1"], self.calls)
        self.assertEqual("upscaled", self.store()["rvs"]["EC-T1-RV1"]["status"])


class FundsCardWording(unittest.TestCase):
    def test_card_says_reels_cannot_post_and_how_many_wait(self):
        import grok_recovery as GR
        with mock.patch.object(GR, "_upscale_enabled", lambda: True),                 mock.patch.object(RU, "waiting_for_credit", lambda: 9, create=True):
            r = GR.funds_check(dry=True, now=T0, funds={"balance_usd": 0.0, "at": T0.timestamp()},
                               planned={"jobs": 0, "batches": []})
        text = json.dumps(r, ensure_ascii=False)
        self.assertNotIn("stay at 720p", text)
        self.assertIn("cannot post", text)
        self.assertIn("9 Reels are waiting", text)

    def test_disabled_upscale_suppresses_wavespeed_topup_card(self):
        import grok_recovery as GR
        with mock.patch.object(GR, "_upscale_enabled", lambda: False):
            r = GR.funds_check(dry=True, now=T0, funds={"balance_usd": 0.0, "at": T0.timestamp()},
                               planned={"jobs": 3, "batches": []})
        self.assertFalse(r.get("short"))
        self.assertTrue(r.get("upscale_disabled"))
        self.assertIsNone(r.get("problem"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
