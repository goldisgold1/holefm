"""speed1127 (Vincent Nov 27: "every hud take a while to load for me and elle"). Measured: /api/bank/v1 had no memo (11 s CPU alone,
49-90 s inside reels-dash, the Board gives up at 30 s); decide + today built the same Decide list twice at once (18-19 s each);
the Board's 3 chain parts read chain, then warmap-week, one after the other. Rules (each fails on the old code):
 S1 decide_view.api_get: callers that arrive together share ONE build (single flight), per person
 S2 today_view.api_get: the same
 S3 decide_view.forget() during a build: that build's (pre-save) answer is not kept, so the saver sees the change
 S4 app.swr: a build that started before a page save (POST) is not kept after it (generation), the next read builds fresh
 S5 the slow Board reads go through app.swr, keyed by the signed-in person (never one person's data to another)
 S6 board.html reads chain and warmap-week at the same time, not one after the other
"""
import re
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import decide_view as DV  # noqa: E402
import today_view as TV  # noqa: E402


def _together(fn, n=6):
    out, ts = [], [threading.Thread(target=lambda: out.append(fn())) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    return out


class SingleFlight(unittest.TestCase):
    def test_s1_decide_one_build_per_person(self):
        calls = []

        def slow(person, role):
            calls.append(person)
            time.sleep(0.3)
            return {"ok": True, "person": person}
        DV.forget()
        with mock.patch.object(DV, "_build", slow):
            outs = _together(lambda: DV.api_get("Vincent"))
            DV.api_get("Elle")
        self.assertEqual(calls.count("Vincent"), 1, calls)
        self.assertEqual(calls.count("Elle"), 1, calls)
        self.assertTrue(all(o[0]["person"] == "Vincent" and o[1] == 200 for o in outs))
        self.assertEqual(DV.api_get("Elle")[0]["person"], "Elle")
        DV.forget()

    def test_s2_today_one_build_per_person(self):
        calls = []

        def slow(person):
            calls.append(person)
            time.sleep(0.3)
            return {"ok": True, "person": person}
        TV.forget()
        with mock.patch.object(TV, "build", slow):
            outs = _together(lambda: TV.api_get("Elle"))
        self.assertEqual(calls, ["Elle"])
        self.assertTrue(all(o[0]["person"] == "Elle" for o in outs))
        TV.forget()

    def test_s3_forget_during_build_drops_that_build(self):
        gate = threading.Event()

        def slow(person, role):
            gate.wait(5)
            return {"ok": True, "v": "before-save"}
        DV.forget()
        with mock.patch.object(DV, "_build", slow):
            t = threading.Thread(target=lambda: DV.api_get("Vincent"))
            t.start()
            time.sleep(0.1)
            DV.forget("Vincent")   # the save lands while the old build runs
            gate.set()
            t.join(5)
        with mock.patch.object(DV, "_build", lambda p, r: {"ok": True, "v": "after-save"}):
            self.assertEqual(DV.api_get("Vincent")[0]["v"], "after-save")
        DV.forget()


class AppSwr(unittest.TestCase):
    def test_s4_build_started_before_post_is_not_kept(self):
        from dashboard import app
        app._SWR.pop("t-s4", None)
        gate = threading.Event()
        t = threading.Thread(target=lambda: app.swr("t-s4", 60, lambda: (gate.wait(5), "old")[1]))
        t.start()
        time.sleep(0.1)
        app._swr_forget_all()   # what every POST does
        gate.set()
        t.join(5)
        self.assertEqual(app.swr("t-s4", 60, lambda: "new"), "new")

    def test_s5_slow_board_reads_are_person_keyed_swr(self):
        src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
        for path, key in (("/api/bank/v1", "bank"), ("/api/decide/v1", "decide"), ("/api/today/v1", "today"), ("/api/chain/v1", "chain"),
                          ("/api/warmap-week/v1", "warmap"), ("/api/pmf/v1", "pmf"), ("/api/pipeline/v1", "pipeline"), ("/api/model-sheet/v1", "sheet")):
            self.assertTrue(f'_view_swr("{key}", _vp' in src, f"{path} is not served through the person-keyed memo")

    def test_s5b_view_swr_key_has_person_and_query(self):
        from dashboard import app
        app._SWR.clear()
        a = app._view_swr("t5", "Vincent", {"m": ["M1"]}, 60, lambda: ({"who": "V"}, 200))
        b = app._view_swr("t5", "Elle", {"m": ["M1"]}, 60, lambda: ({"who": "E"}, 200))
        c = app._view_swr("t5", "Vincent", {"m": ["M2"]}, 60, lambda: ({"who": "V2"}, 200))
        self.assertEqual((a[0]["who"], b[0]["who"], c[0]["who"]), ("V", "E", "V2"))
        self.assertIn("data_age_s", a[0])
        err = app._view_swr("t5e", "Vincent", {}, 60, lambda: ({"ok": False}, 500))
        self.assertEqual(err[1], 500)
        self.assertEqual(app._view_swr("t5e", "Vincent", {}, 60, lambda: ({"ok": True}, 200))[1], 200, "an error answer must never be kept")


    def test_s7_saver_sees_own_change_others_served_once_then_rebuilt(self):
        from dashboard import app
        app._SWR.clear()
        app._view_swr("t7", "Vincent", None, 60, lambda: ({"v": "old"}, 200))
        app._view_swr("t7", "Elle", None, 60, lambda: ({"v": "old"}, 200))
        app._swr_after_post("Vincent")   # Vincent saved something
        self.assertEqual(app._view_swr("t7", "Vincent", None, 60, lambda: ({"v": "new"}, 200))[0]["v"], "new", "the saver must see the change")
        built = threading.Event()
        got = app._view_swr("t7", "Elle", None, 60, lambda: (built.set(), ({"v": "new"}, 200))[1], max_stale=600)
        self.assertEqual(got[0]["v"], "old")   # served at once, one rebuild behind it
        self.assertTrue(built.wait(3))
        time.sleep(0.05)
        self.assertEqual(app._view_swr("t7", "Elle", None, 60, lambda: ({"v": "x"}, 200))[0]["v"], "new")


class BoardPage(unittest.TestCase):
    def test_s6_chain_and_warmap_together(self):
        html = (ROOT / "dashboard" / "assets" / "hole" / "board.html").read_text(encoding="utf-8")
        self.assertTrue("Promise.all([get('/api/chain/v1' + q)" in html, "chain and warmap-week are still read one after the other")


if __name__ == "__main__":
    unittest.main()
