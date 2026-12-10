"""blind-reread-1202 (C-SL18, decision A27): the weekly blind re-read of 10 Reels by the label reader, with its agreement rate.
Rules proved here (stubs only; temp switch and log; no model, no live store is read or written):
 1. the sample is the live reader's own labels (same lv, video read, same model), last 7 days (14 when short), free to fetch,
    fixed for the week, at most n;
 2. the re-read is BLIND (no old answer passed) and writes nothing of the reader's: its facts / frame side writes are off during
    the read and back after;
 3. the rate = Reels whose format AND vertical came out the same, with counts; per-field rates; cost added up;
 4. an outage stops the run; three failed reads in a row stop it; a failed read is listed, never counted as agreement;
 5. tick: switch off = nothing; once per ISO week; never while the server load is 20 or more; a hand test run does not count
    as the week's run;
 6. the reviewer's timer calls tick, and a crash there never stops the reviewer.
Run: .venv/bin/python -m unittest tests.test_blind_reread_1202"""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import blind_reread as BR  # noqa: E402

NOW = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)
S = {"label_model": "flash-lite"}


def lab(fmt="talking", vert="C2", at=NOW - timedelta(days=1), lv=4, read="video", model="flash-lite", **kw):
    return {"format_closed": fmt, "cluster_guess": vert, "desire": "", "place": "bedroom", "with_man": False, "hook": "other",
            "sound_type": "talking", "lv": lv, "read": read, "model": model, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **kw}


class Outage(Exception):
    pass


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="blindrr_"))
        self.p = [mock.patch.object(BR, "SWITCH", self.d / "sw.json"), mock.patch.object(BR, "LOG", self.d / "log.json"),
                  mock.patch.object(BR, "LOAD_HOOK", lambda: 3.0), mock.patch.object(BR, "SLEEP_HOOK", lambda s: self.slept.append(s))]
        self.slept = []
        for x in self.p:
            x.start()
        self.reads = []

    def tearDown(self):
        for x in self.p:
            x.stop()
        BR.READ_HOOK = None

    def inputs(self, labels, free=lambda c, r: True):
        reels = {c: {"code": c} for c in labels}
        return S, {"reader": 4}, labels, reels, free, 4, lambda e: isinstance(e, Outage)


class Sample(Base):
    def test_only_the_live_readers_recent_labels_free_to_fetch_and_at_most_n(self):
        labels = {f"A{i}": lab() for i in range(12)}
        labels.update({"OLD": lab(at=NOW - timedelta(days=20)), "LV3": lab(lv=3), "FRAMES": lab(read="frames"),
                       "PRO": lab(model="pro"), "NOFMT": lab(fmt=""), "NOTFREE": lab()})
        _s, _v, L, R, _f, lv, _o = self.inputs(labels)
        got = BR.sample(L, R, NOW, 10, "flash-lite", lv, lambda c, r: c != "NOTFREE")
        self.assertEqual(len(got), 10)
        self.assertTrue(all(c.startswith("A") for c in got))
        self.assertEqual(got, BR.sample(L, R, NOW, 10, "flash-lite", lv, lambda c, r: c != "NOTFREE"))   # fixed for the week

    def test_fourteen_days_when_seven_are_short(self):
        labels = {"N1": lab(), "N2": lab(at=NOW - timedelta(days=10)), "N3": lab(at=NOW - timedelta(days=13))}
        _s, _v, L, R, _f, lv, _o = self.inputs(labels)
        self.assertEqual(sorted(BR.sample(L, R, NOW, 10, "flash-lite", lv, lambda c, r: True)), ["N1", "N2", "N3"])


class Run(Base):
    def test_rate_counts_format_and_vertical_and_reads_blind(self):
        labels = {"A": lab(), "B": lab(), "C": lab(vert="C5")}
        seen = []

        def read(code, reel, s, v, **kw):
            seen.append(kw)
            new = lab(vert="new") if code == "C" else lab(place="car") if code == "B" else lab()
            return {**new, "cost_usd": 0.002}
        BR.READ_HOOK = read
        r = BR.run(NOW, n=10, inputs=self.inputs(labels), log=lambda *_: None)
        self.assertEqual((r["read"], r["agree"], r["rate"]), (3, 2, 0.667))
        self.assertEqual(r["fields"]["place"], [2, 3])
        self.assertEqual(r["fields"]["cluster_guess"], [2, 3])
        self.assertAlmostEqual(r["cost_usd"], 0.006)
        self.assertEqual(seen, [{}, {}, {}])   # no old answer passed in
        self.assertEqual(r["verdict"], "UNDER THE FLOOR")
        saved = json.loads((self.d / "log.json").read_text())["runs"]
        self.assertEqual(saved[-1]["agree"], 2)
        self.assertIn("2 of 3 Reels read the same twice", BR.summary())

    def test_outage_stops_and_a_failed_read_is_never_agreement(self):
        labels = {f"A{i}": lab() for i in range(5)}
        calls = []

        def read(code, *a):
            calls.append(code)
            if len(calls) == 1:
                raise RuntimeError("bad answer")
            raise Outage("Gemini 402")
        BR.READ_HOOK = read
        r = BR.run(NOW, n=5, inputs=self.inputs(labels), log=lambda *_: None)
        self.assertEqual(len(calls), 2)
        self.assertEqual((r["read"], r["agree"], len(r["not_read"])), (0, 0, 2))
        self.assertIn("outage", r["stopped"])
        self.assertIsNone(r["rate"])
        self.assertFalse((self.d / "log.json").exists())   # nothing read = not the week's run: the next tick tries again

    def test_speech_reader_busy_waits_then_stops_and_saves_nothing(self):
        class AsrBusy(Exception):
            pass
        calls = []

        def read(code, *a):
            calls.append(code)
            raise AsrBusy("ASR busy (a worker job is transcribing)")
        BR.READ_HOOK = read
        r = BR.run(NOW, n=5, inputs=self.inputs({f"A{i}": lab() for i in range(5)}), log=lambda *_: None)
        self.assertEqual(len(calls), BR.ASR_WAITS + 1)          # the same Reel, waited for, then the run stops
        self.assertEqual(len(set(calls)), 1)
        self.assertEqual(self.slept, [BR.ASR_WAIT_S] * BR.ASR_WAITS)
        self.assertEqual(len(r["not_read"]), 1)
        self.assertIn("busy", r["stopped"])
        self.assertFalse((self.d / "log.json").exists())

    def test_speech_reader_busy_for_a_moment_then_the_read_counts(self):
        class AsrBusy(Exception):
            pass
        calls = []

        def read(code, *a):
            calls.append(code)
            if len(calls) <= 2:
                raise AsrBusy("ASR busy")
            return {**lab(), "cost_usd": 0.001}
        BR.READ_HOOK = read
        r = BR.run(NOW, n=2, inputs=self.inputs({"A": lab(), "B": lab()}), log=lambda *_: None)
        self.assertEqual((r["read"], r["agree"], r["not_read"]), (2, 2, []))
        self.assertEqual(len(self.slept), 2)

    def test_three_failures_in_a_row_stop(self):
        labels = {f"A{i}": lab() for i in range(6)}
        calls = []

        def read(code, *a):
            calls.append(code)
            raise RuntimeError("timeout")
        BR.READ_HOOK = read
        r = BR.run(NOW, n=6, inputs=self.inputs(labels), log=lambda *_: None)
        self.assertEqual(len(calls), 3)
        self.assertEqual(r["stopped"], "3 failed reads in a row")

    def test_dry_reads_nothing_and_saves_nothing(self):
        BR.READ_HOOK = lambda *a: self.fail("read in a dry run")
        r = BR.run(NOW, n=2, dry=True, inputs=self.inputs({"A": lab(), "B": lab()}), log=lambda *_: None)
        self.assertEqual(sorted(r["would_read"]), ["A", "B"])
        self.assertFalse((self.d / "log.json").exists())


class Quiet(unittest.TestCase):
    def test_side_writes_are_off_during_the_read_and_back_after(self):
        RL = types.SimpleNamespace(_analyst_codes=lambda: {"X"})
        before = sys.modules.get("proof_frames")
        with BR._quiet(RL):
            self.assertEqual(RL._analyst_codes(), set())
            import proof_frames as PF  # noqa: F401  the stub, not the real module
            self.assertIsNone(PF.store("creator", "X", []))
            import video_frames as VF
            self.assertIsNone(VF.refresh("creator", "X", "path"))
        self.assertEqual(RL._analyst_codes(), {"X"})
        self.assertIs(sys.modules.get("proof_frames"), before)


class Tick(Base):
    def on(self, n=10):
        (self.d / "sw.json").write_text(json.dumps({"on": True, "n": n}))

    def test_switch_off_does_nothing(self):
        with mock.patch.object(BR, "run", lambda *a, **k: self.fail("ran")):
            self.assertIsNone(BR.tick(NOW))

    def test_once_a_week_and_a_test_run_does_not_count(self):
        self.on()
        runs = []
        with mock.patch.object(BR, "run", lambda now=None, log=None, **k: runs.append(now) or {"week": BR.week_of(now)}):
            (self.d / "log.json").write_text(json.dumps({"runs": [{"week": BR.week_of(NOW), "test_run": "review2-score"}]}))
            BR.tick(NOW)
            self.assertEqual(len(runs), 1)
            (self.d / "log.json").write_text(json.dumps({"runs": [{"week": BR.week_of(NOW), "test_run": None}]}))
            self.assertIsNone(BR.tick(NOW + timedelta(hours=1)))
            BR.tick(NOW + timedelta(days=7))
            self.assertEqual(len(runs), 2)

    def test_never_under_heavy_load(self):
        self.on()
        with mock.patch.object(BR, "LOAD_HOOK", lambda: 25.0), mock.patch.object(BR, "run", lambda *a, **k: self.fail("ran")):
            self.assertIn("server load", BR.tick(NOW)["skipped"])


class ReviewerTimer(unittest.TestCase):
    def test_timer_run_calls_tick_and_survives_its_crash(self):
        import machine_review as MR
        import usfit_read as UR

        def boom(now=None, log=None):
            raise RuntimeError("reader down")
        with mock.patch.object(MR, "run", lambda kinds=(), limit=None, now=None: {}), mock.patch.object(UR, "is_on", lambda: False), \
                mock.patch.object(BR, "tick", boom):
            res = MR.timer_run(("reel",))
        self.assertIn("reader down", str(res.get("blind_reread")))

    def test_nothing_to_do_adds_nothing(self):
        import machine_review as MR
        import usfit_read as UR
        with mock.patch.object(MR, "run", lambda kinds=(), limit=None, now=None: {}), mock.patch.object(UR, "is_on", lambda: False), \
                mock.patch.object(BR, "tick", lambda now=None, log=None: None):
            res = MR.timer_run(("reel",))
        self.assertNotIn("blind_reread", res)


if __name__ == "__main__":
    unittest.main()
