"""review2-1202 (D08; Vincent Dec 1 2026 "Yes, switch on"): the code US-fit read reaches the older finished Reels, 20 a day.
1. A code read is saved under the Reel's FULL id: two cards whose Reel id is the generic "RV1" get two records (one was
   overwritten before: GRA-prepubcode_RV1 held two Reels on Dec 1).
2. backfill reads finished, unposted Reels whose file has no code read: Reels with no US read at all first (they cannot post),
   then the ones the Analyst read; newest first inside each; never a file already read or one it could not read; never past the
   day's room (max_per_day, the label cap); dry spends nothing; switch off = nothing.
3. The reviewer's run gives the backfill a small budget each run and never fails because of it.
Stubs only: temp switch, temp log, stubbed model / transcript / frames / file / store. Nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_usfit_backfill_1202"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import usfit_read as UR  # noqa: E402
import reel_post as RP  # noqa: E402
import reel_labels as RL  # noqa: E402
import market_trends as MT  # noqa: E402

S = {"label_model": "gemini-x", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.5, "label_spend_cap_usd_day": 1.0}


def item(n, done, ec=None, rv=None, path="/x.mp4"):
    ec = ec or f"EC-DRAFT-{n}"
    return {"id": rv or f"{ec}-RV1", "ec_id": ec, "file_ref": f"/api/reel-workspace/media/f{n}.mp4", "path": path, "done_at": done}


class FullId(unittest.TestCase):
    def test_generic_reel_ids_of_two_cards_get_two_records(self):
        a = UR._content_id("EC-DRAFT-F21C5B2D1B", "RV1")
        b = UR._content_id("EC-DRAFT-9F086E6779", "RV1")
        self.assertNotEqual(a, b)
        self.assertEqual(a, "prepubcode_EC-DRAFT-F21C5B2D1B-RV1")

    def test_full_reel_id_is_unchanged(self):
        self.assertEqual(UR._content_id("EC-DRAFT-27FA9B7661", "EC-DRAFT-27FA9B7661-RV1"), "prepubcode_EC-DRAFT-27FA9B7661-RV1")

    def test_long_ids_stay_within_40_and_apart(self):
        a = UR._content_id("C2-PROD-20261027-EC20-LONGER-NAME", "NEW-RV1")
        b = UR._content_id("C2-PROD-20261027-EC21-LONGER-NAME", "NEW-RV1")
        self.assertLessEqual(len(a), 40)
        self.assertNotEqual(a, b)

    def test_store_saves_under_the_full_id(self):
        seen = {}

        class Lock:
            def __enter__(self):
                return None

            def __exit__(self, *a):
                return False
        import reel_observation as RO
        with mock.patch.object(RO, "save_analysis", lambda a, by=None, request_id=None: seen.update(a) or {"id": "GRA-x"}), \
                mock.patch.object(RO, "_locked", lambda: Lock()), mock.patch.object(RO, "_read", lambda: {"records": {}}), \
                mock.patch.object(RO, "_write", lambda d: None), mock.patch.object(MT, "settings", lambda: dict(S)):
            UR._store("EC-DRAFT-F21C5B2D1B", "RV1", {"hook": "h", "note": "n"}, 90, {}, 0.001, {})
        self.assertEqual(seen["content_id"], "prepubcode_EC-DRAFT-F21C5B2D1B-RV1")


class Backfill(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="usfitbf_"))
        self.video = self.d / "v.mp4"
        self.video.write_bytes(b"video-1")
        self.calls = []
        (self.d / "sw.json").write_text(json.dumps({"on": True, "max_per_day": 3}))
        self.bot = set()

        def gem(text, images):
            self.calls.append(text)
            return json.dumps({"language": 27, "cultural_specificity": 15, "non_primitive_hook": 15, "hook": "h", "note": "n"}), {}

        def local_file(out):   # every Reel its own bytes, so each is its own file (sha)
            p = self.d / (Path(out).name)
            p.write_bytes(out.encode())
            return p, False
        self.read_order = []
        real_read = UR.read

        def spy(ec, rv, out, **k):
            self.read_order.append(rv)
            return real_read(ec, rv, out, **k)
        self.p = [mock.patch.object(UR, "SWITCH", self.d / "sw.json"), mock.patch.object(UR, "LOG", self.d / "log.json"),
                  mock.patch.object(UR, "BACKFILL_LOCK", self.d / ".lock"),
                  mock.patch.object(RL, "GEMINI_HOOK", gem), mock.patch.object(RL, "TRANSCRIBE_HOOK", lambda p: "hi"),
                  mock.patch.object(RL, "frames", lambda p, n=6: [b"jpg"] * n),
                  mock.patch.object(RL, "load", lambda: {"spend": {}}), mock.patch.object(MT, "settings", lambda: dict(S)),
                  mock.patch.object(RP, "_local_file", local_file),
                  mock.patch.object(RP, "analyst_us_fit", lambda rv, ec="", bot_only=False: {"score": 80} if rv in self.bot else None),
                  mock.patch.object(UR, "_store", lambda *a, **k: "GRA-" + UR._content_id(a[0], a[1])),
                  mock.patch.object(UR, "read", spy)]
        for x in self.p:
            x.start()
        getattr(UR, "_LOGC", {}).clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        getattr(UR, "_LOGC", {}).clear()

    def test_no_read_first_then_analyst_read_newest_first_and_the_day_cap(self):
        its = [item(1, "2026-11-20T00:00:00Z"), item(2, "2026-11-29T00:00:00Z"), item(3, "2026-11-25T00:00:00Z"),
               item(4, "2026-11-30T00:00:00Z")]
        self.bot = {"EC-DRAFT-4-RV1", "EC-DRAFT-2-RV1"}
        out = UR.backfill(its, n=10)
        # no read at all: 3 (Nov 25) then 1 (Nov 20); then the Analyst-read ones newest first: 4 (Nov 30); cap 3 a day stops 2
        self.assertEqual([r["rv_id"] for r in out if r.get("status") == "done"], ["EC-DRAFT-3-RV1", "EC-DRAFT-1-RV1", "EC-DRAFT-4-RV1"])
        self.assertEqual(len(self.calls), 3)

    def test_never_a_file_already_read_or_failed_and_n_per_run(self):
        its = [item(1, "2026-11-20T00:00:00Z"), item(2, "2026-11-21T00:00:00Z"), item(3, "2026-11-22T00:00:00Z")]
        UR.backfill(its[:1], n=1)
        self.assertEqual(len(self.calls), 1)
        log = json.loads((self.d / "log.json").read_text())
        log["failed"] = {its[2]["file_ref"]: {"why": "no frames"}}
        (self.d / "log.json").write_text(json.dumps(log))
        getattr(UR, "_LOGC", {}).clear()
        out = UR.backfill(its, n=1)
        self.assertEqual([r["rv_id"] for r in out], ["EC-DRAFT-2-RV1"])
        self.assertEqual(len(self.calls), 2)

    def test_file_not_on_this_server_is_left_alone(self):
        out = UR.backfill([item(1, "2026-11-20T00:00:00Z", path=None)], n=5)
        self.assertEqual(out, [])
        self.assertEqual(self.calls, [])

    def test_dry_spends_nothing(self):
        out = UR.backfill([item(1, "2026-11-20T00:00:00Z")], n=5, dry=True)
        self.assertEqual([r["status"] for r in out], ["dry"])
        self.assertEqual(self.calls, [])

    def test_a_second_backfill_at_the_same_time_reads_nothing(self):
        import fcntl
        with open(self.d / ".lock", "a") as fh:   # another backfill (the reviewer timer, a hand run) holds the lock
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            out = UR.backfill([item(1, "2026-11-20T00:00:00Z")], n=5)
        self.assertEqual(out, [{"status": "skipped", "why": "another backfill is running"}])
        self.assertEqual(self.calls, [])
        self.assertEqual(len(UR.backfill([item(1, "2026-11-20T00:00:00Z")], n=5)), 1)   # free again: it reads
        self.assertEqual(len(self.calls), 1)

    def test_switch_off_reads_nothing(self):
        (self.d / "sw.json").write_text(json.dumps({"on": False}))
        self.assertEqual(UR.backfill([item(1, "2026-11-20T00:00:00Z")], n=5), [])
        self.assertEqual(self.calls, [])


    def test_keep_is_asked_only_before_a_read_and_a_no_skips_the_reel(self):
        its = [item(1, "2026-11-20T00:00:00Z"), item(2, "2026-11-21T00:00:00Z"), item(3, "2026-11-22T00:00:00Z")]
        asked = []

        def keep(i):
            asked.append(i["id"])
            return i["id"] != "EC-DRAFT-3-RV1"
        out = UR.backfill(its, n=1, keep=keep)
        self.assertEqual([r["rv_id"] for r in out], ["EC-DRAFT-2-RV1"])
        self.assertEqual(asked, ["EC-DRAFT-3-RV1", "EC-DRAFT-2-RV1"])   # item 1 never looked at: the run's budget was spent


class ReviewerRunGivesItABudget(unittest.TestCase):
    """The reviewer's TIMER run (CLI "run" -> timer_run) gives the backfill a budget; run() itself never does (tests call run())."""
    def _run(self, backfill, decision=lambda *a: None, on=True, fn="timer_run", kinds=("reel",)):
        import machine_review as MR
        import blind_reread as BR   # the weekly re-read rides on the same timer: never reached from here
        two = [item(1, "2026-11-20T00:00:00Z"), item(2, "2026-11-21T00:00:00Z")]
        with mock.patch.object(BR, "tick", lambda now=None, log=None: None), \
                mock.patch.object(UR, "backfill", backfill), mock.patch.object(UR, "is_on", lambda: on), \
                mock.patch.object(MR, "run", MR.run if fn == "run" else (lambda kinds=(), limit=None, now=None: {})), \
                mock.patch.object(MR, "pending_reels", lambda now=None: two), \
                mock.patch.object(MR, "person_decision", decision), mock.patch.object(MR, "judge", lambda k, i: {"verdict": "pass"}), \
                mock.patch.object(MR, "_load", lambda: {"verdicts": {}}), mock.patch.object(MR, "record", lambda *a: ({}, True)), \
                mock.patch.object(MR, "feedback_scan", lambda: 0), mock.patch.object(MR, "check_pause", lambda now=None: {}), \
                mock.patch.object(MR, "backfill_derived", lambda log_path=None: 0), mock.patch.object(MR, "write_daily", lambda now=None: 0):
            return MR, getattr(MR, fn)(kinds)

    def test_timer_run_calls_the_backfill_once_and_survives_its_crash(self):
        got = []

        def boom(items, n=None, dry=False, keep=None):
            got.append(n)
            raise RuntimeError("model down")
        MR, res = self._run(boom)
        self.assertEqual(got, [MR.USFIT_PER_RUN])
        self.assertIn("model down", str(res.get("usfit_backfill")))

    def test_a_reel_a_person_rejected_is_not_read(self):
        seen = {}

        def bf(items, n=None, dry=False, keep=None):
            seen.update({i["id"]: keep(i) for i in items})
            return []
        self._run(bf, decision=lambda kind, i, f: {"decision": "rejected"} if i == "EC-DRAFT-1-RV1" else None)
        self.assertEqual(seen, {"EC-DRAFT-1-RV1": False, "EC-DRAFT-2-RV1": True})

    def test_switch_off_no_call(self):
        got = []
        _MR, res = self._run(lambda *a, **k: got.append(1), on=False)
        self.assertEqual(got, [])
        self.assertIsNone(res.get("usfit_backfill"))

    def test_plain_run_never_reaches_the_paid_read(self):
        got = []
        _MR, res = self._run(lambda *a, **k: got.append(1) or [], fn="run")
        self.assertEqual(got, [])
        self.assertNotIn("usfit_backfill", res)

    def test_a_stories_only_run_reads_no_reel(self):
        got = []
        self._run(lambda *a, **k: got.append(1) or [], kinds=("story",))
        self.assertEqual(got, [])


if __name__ == "__main__":
    unittest.main()
