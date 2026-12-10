"""postswitch-1123 (Vincent Nov 23: "for each account there a button to pause posting, then one universal stop all and resume all"):
core/post_switch.py is the one posting switch. Rules proven here (temp state, stubs, never live data):
 1 a paused account posts nothing; others keep posting
 2 Stop all stops every account; Resume all needs a reason and brings back exactly the pre-stop state (paused stay paused)
 3 the server trips Stop all itself on login/checkpoint screens on 2 different accounts within 60 min; it never resumes itself
 4 the first AdsPower switch-on is Vincent's only, and only after a passed dry run
 5 every poster holds (leaves queued, never fails, never calls the provider) when its account is stopped"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import post_switch as PS  # noqa: E402

T0 = datetime(2026, 11, 23, 8, 0, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        PS.FILE, PS.LOCKF = self.tmp / "post_switch.json", self.tmp / ".post_switch.lock"
        PS.ADS_CFG = self.tmp / "adspower_poster.json"
        PS.ADS_CFG.write_text(json.dumps({"live": {}, "trials": {"fb2:spotlight": {"status": "dry_run_ok"},
                                                                    "fb3:story": {"status": "failed"}}}))


class Pause(Base):
    def test_default_allows(self):
        self.assertEqual(PS.allowed("fb1"), (True, ""))

    def test_pause_blocks_only_that_account(self):
        PS.pause("fb1", "Elle", "ban warning")
        ok, why = PS.allowed("fb1")
        self.assertFalse(ok)
        self.assertIn("Elle", why)
        self.assertTrue(PS.allowed("fb2")[0])

    def test_resume(self):
        PS.pause("fb1", "Elle")
        PS.resume("fb1", "Elle")
        self.assertTrue(PS.allowed("fb1")[0])

    def test_stranger_refused(self):
        with self.assertRaises(PermissionError):
            PS.pause("fb1", "dot")


class StopAll(Base):
    def test_stop_all_blocks_everyone(self):
        PS.stop_all("Elle", "ban wave")
        self.assertFalse(PS.allowed("fb1")[0])
        self.assertFalse(PS.allowed("anything")[0])

    def test_resume_all_needs_reason(self):
        PS.stop_all("Elle")
        with self.assertRaises(ValueError):
            PS.resume_all("Elle", "  ")
        self.assertFalse(PS.allowed("fb1")[0])

    def test_resume_all_restores_pre_stop_state(self):
        PS.pause("fb2", "Elle", "checkpoint")
        PS.stop_all("Elle", "ban wave")
        PS.resume_all("Elle", "warning cleared")
        self.assertTrue(PS.allowed("fb1")[0])
        self.assertFalse(PS.allowed("fb2")[0], "an account paused before the stop stays paused")

    def test_resume_all_never_switches_adspower_on(self):
        PS.stop_all("Vincent")
        PS.resume_all("Vincent", "ok")
        self.assertEqual(json.loads(PS.ADS_CFG.read_text())["live"], {})

    def test_log_records_who_and_why(self):
        PS.stop_all("Elle", "ban wave")
        PS.resume_all("Elle", "cleared")
        log = PS.load()["log"]
        self.assertEqual([(e["act"], e["by"]) for e in log[-2:]], [("stop_all", "Elle"), ("resume_all", "Elle")])
        self.assertEqual(log[-1]["why"], "cleared")


class Trip(Base):
    def test_one_screen_no_trip(self):
        self.assertFalse(PS.note_checkpoint("fb1", "adspower", now=T0))
        self.assertTrue(PS.allowed("fb2")[0])

    def test_same_account_twice_no_trip(self):
        PS.note_checkpoint("fb1", "adspower", now=T0)
        self.assertFalse(PS.note_checkpoint("fb1", "adspower", now=T0 + timedelta(minutes=10)))

    def test_two_accounts_within_hour_trips(self):
        PS.note_checkpoint("fb1", "adspower", now=T0)
        self.assertTrue(PS.note_checkpoint("fb2", "adspower", now=T0 + timedelta(minutes=50)))
        st = PS.load()["stopped"]
        self.assertTrue(st["auto"])
        self.assertFalse(PS.allowed("fb3")[0])

    def test_two_accounts_far_apart_no_trip(self):
        PS.note_checkpoint("fb1", "adspower", now=T0)
        self.assertFalse(PS.note_checkpoint("fb2", "adspower", now=T0 + timedelta(minutes=61)))

    def test_trip_only_stops(self):
        PS.note_checkpoint("fb1", "adspower", now=T0)
        PS.note_checkpoint("fb2", "adspower", now=T0 + timedelta(minutes=5))
        PS.note_checkpoint("fb3", "adspower", now=T0 + timedelta(hours=5))
        self.assertIsNotNone(PS.load()["stopped"], "the server never resumes by itself")


class SwitchOn(Base):
    def test_elle_cannot(self):
        with self.assertRaises(PermissionError):
            PS.switch_on("fb2", "Elle")

    def test_needs_passed_dry_run(self):
        with self.assertRaises(ValueError):
            PS.switch_on("fb3", "Vincent")
        with self.assertRaises(ValueError):
            PS.switch_on("fb1", "Vincent")

    def test_vincent_after_dry_run(self):
        PS.switch_on("fb2", "Vincent")
        live = json.loads(PS.ADS_CFG.read_text())["live"]
        self.assertTrue(live["fb2"]["on"])
        self.assertEqual(live["fb2"]["by"], "Vincent")
        self.assertEqual(PS.ads_state("fb2"), "live")
        self.assertEqual(PS.ads_state("fb3"), "not tested")


class Gates(Base):
    """The posters hold when stopped: record stays queued and no provider call happens."""

    def test_reel_post_bonus_holds(self):
        import reel_post as RP
        rec = {"request_id": "r1", "kind": "bonus", "profile_id": "fb1", "status": "queued", "content_type": "story"}
        saved = {"posts": [rec]}
        orig = RP._read, RP._write, RP._call, RP.bonus_check
        RP._read, RP._write = (lambda: saved), (lambda d: None)
        RP._call = lambda *a, **k: self.fail("Zernio called while stopped")
        RP.bonus_check = lambda *a, **k: self.fail("checked while stopped")
        try:
            PS.stop_all("Elle")
            out = RP._send_bonus("r1")
        finally:
            RP._read, RP._write, RP._call, RP.bonus_check = orig
        self.assertEqual(out["status"], "queued")
        self.assertIn("held", out)

    def test_reel_post_reel_holds(self):
        import reel_post as RP
        rec = {"request_id": "r2", "profile_id": "ig1", "status": "queued", "ec_id": "e", "rv_id": "v"}
        orig = RP._read, RP._write, RP.check
        RP._read, RP._write = (lambda: {"posts": [rec]}), (lambda d: None)
        RP.check = lambda *a, **k: self.fail("checked while paused")
        try:
            PS.pause("ig1", "Elle")
            out = RP._send("r2")
        finally:
            RP._read, RP._write, RP.check = orig
        self.assertEqual(out["status"], "queued")

    def test_carousel_holds(self):
        import carousel_post as CP
        orig = CP.phone_route, CP.check
        CP.phone_route = lambda: False
        CP.check = lambda *a, **k: self.fail("checked while stopped")
        try:
            PS.stop_all("Elle")
            out = CP._send({"request_id": "c1", "profile_id": "ig1", "status": "queued"}, {})
        finally:
            CP.phone_route, CP.check = orig
        self.assertEqual(out["status"], "queued")

    def test_adspower_holds(self):
        import adspower_poster as AP
        import reel_post as RP
        rec = {"request_id": "a1", "kind": "bonus", "route": "adspower", "profile_id": "fb2", "status": "queued", "content_type": "spotlight"}
        orig = RP._read, RP._set_post, AP.post_one, AP.route_ok
        RP._read = lambda: {"posts": [rec]}
        RP._set_post = lambda *a, **k: self.fail("record changed while stopped")
        AP.post_one = lambda *a, **k: self.fail("posted while stopped")
        AP.route_ok = lambda *a, **k: []
        try:
            PS.pause("fb2", "Elle")
            out = AP.run_queue()
        finally:
            RP._read, RP._set_post, AP.post_one, AP.route_ok = orig
        self.assertIn("held", out[0])

    def test_adspower_checkpoint_feeds_trip(self):
        import adspower_poster as AP
        import reel_post as RP
        recs = [{"request_id": f"a{i}", "kind": "bonus", "route": "adspower", "profile_id": p, "status": "queued",
                 "content_type": "spotlight"} for i, p in enumerate(("fb1", "fb2"))]
        orig = RP._read, RP._set_post, AP.post_one, AP.route_ok, AP.time.sleep
        RP._read = lambda: {"posts": recs}
        RP._set_post = lambda *a, **k: None
        AP.post_one = lambda *a, **k: {"status": "needs_operator", "error": "checkpoint screen"}
        AP.route_ok = lambda *a, **k: []
        AP.time.sleep = lambda s: None
        try:
            AP.run_queue(limit=2)
        finally:
            RP._read, RP._set_post, AP.post_one, AP.route_ok, AP.time.sleep = orig
        self.assertTrue((PS.load()["stopped"] or {}).get("auto"))

    def test_phone_rows_blocked(self):
        PS.pause("ig1", "Elle", "warning")
        rows = PS.gate_rows([{"account": "ig1"}, {"account": "ig2"}])
        self.assertIn("paused", rows[0]["blocker"])
        self.assertNotIn("blocker", rows[1])
        self.assertIsNone(rows[0].get("file"))


if __name__ == "__main__":
    unittest.main()
