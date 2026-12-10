"""coohud-1122 Task 13: Review that never builds inside a request (core/review_cache.py). Per-tab snapshots on disk, kept warm by a
refresher; a request only reads them. review_queue.build() takes ~12.6 s, so a build inside a request = HTTP 502 on HoleBot /review/.
Also Task 14's server part: carousel rows carry account ticks (Stage A + Production ticked, Qualification unticked). Pure: temp dir, stubs."""
import importlib, os, sys, tempfile, threading, time, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]


class Snap(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ["REVIEW_CACHE_DIR"] = self.d
        os.environ["REVIEW_LIST_CACHE_DIR"] = tempfile.mkdtemp()
        import review_cache as RC
        importlib.reload(RC); self.RC = RC
        self.calls = []
        RC._ASKED.clear()
        self.nobg = mock.patch.object(RC, "_ask", lambda tab: self.calls.append(("ask", tab))); self.nobg.start()

    def tearDown(self):
        self.nobg.stop()

    def slow(self, items, wait=5.0):
        def b():
            self.calls.append("build"); time.sleep(wait); return {"items": items}
        return b

    def test_get_never_builds_and_answers_at_once(self):
        RC = self.RC
        with mock.patch.dict(RC.BUILDERS, {"stories": self.slow([{"key": "s1"}])}):
            t0 = time.time()
            g = RC.get("stories", "Elle")
            self.assertLess(time.time() - t0, 0.2)
            self.assertEqual((g["items"], g["waiting"], g["warming"]), ([], 0, True))
            self.assertIn(("ask", "stories"), self.calls)
            RC.refresh("stories", {"stories": lambda: {"items": [{"key": "s1"}]}})
            t0 = time.time()
            g = RC.get("stories", "Elle")
            self.assertLess(time.time() - t0, 0.2)
            self.assertEqual((len(g["items"]), g["waiting"], g["warming"]), (1, 1, False))
            self.assertLess(g["age_s"], 2)
        self.assertNotIn("build", self.calls)

    def test_two_refreshes_at_once_build_once(self):
        RC, gate, n = self.RC, threading.Event(), []

        def b():
            n.append(1); gate.wait(2); return {"items": [{"key": "a"}]}
        t = threading.Thread(target=RC.refresh, args=("stories", {"stories": b})); t.start()
        time.sleep(0.2)
        r2 = RC.refresh("stories", {"stories": b})
        self.assertTrue(r2.get("busy"))
        gate.set(); t.join(3)
        self.assertEqual(len(n), 1)

    def test_a_builder_that_raises_keeps_the_old_items(self):
        RC = self.RC
        RC.refresh("remakes", {"remakes": lambda: {"items": [{"key": "r1"}]}})

        def boom():
            raise RuntimeError("ffprobe died")
        RC.refresh("remakes", {"remakes": boom})
        g = RC.get("remakes", "Elle")
        self.assertEqual([i["key"] for i in g["items"]], ["r1"])
        self.assertIn("ffprobe died", g["error"])

    def test_patch_drops_one_item(self):
        RC = self.RC
        RC.refresh("carousels", {"carousels": lambda: {"items": [{"key": "c1", "ec_id": "E"}, {"key": "c2", "ec_id": "E"}]}})
        RC.patch("carousels", "c1")
        g = RC.get("carousels", "Elle")
        self.assertEqual(([i["key"] for i in g["items"]], g["waiting"]), (["c2"], 1))

    def test_reels_sorted_nearest_slot_first(self):
        RC, now = self.RC, datetime.now(timezone.utc)
        it = lambda rv, m: {"rv_id": rv, "ec_id": "E", "slot": (now + timedelta(minutes=m)).isoformat() if m is not None else None,  # noqa: E731
                            "review": {"state": "new"}}
        RC.refresh("stage_a", {"stage_a": lambda: {"items": [it("a", 200), it("b", None), it("c", 30)]}})
        g = RC.get("stage_a", "Elle")
        self.assertEqual([i["rv_id"] for i in g["items"]], ["c", "a", "b"])
        self.assertTrue(25 <= g["items"][0]["slot_in_min"] <= 30)
        self.assertIsNone(g["items"][2]["slot_in_min"])
        self.assertEqual(g["next_slot_in_min"], g["items"][0]["slot_in_min"])

    def test_counts_are_the_sum_of_the_snapshots(self):
        RC = self.RC
        RC.refresh("stories", {"stories": lambda: {"items": [{"key": "1"}, {"key": "2"}]}})
        RC.refresh("bonus", {"bonus": lambda: {"items": [{"key": "b"}]}})
        c = RC.counts()
        w = {t["key"]: t["waiting"] for t in c["tabs"]}
        self.assertEqual([t["key"] for t in c["tabs"]], list(RC.TABS))
        self.assertEqual((w["stories"], w["bonus"], w["stage_a"]), (2, 1, 0))
        self.assertTrue(c["warming"])                               # some tabs never read yet

    def test_holebot_list_path_reads_the_cache_and_never_builds(self):
        import review_queue as RQ
        importlib.reload(RQ)
        RC = self.RC
        for t in RC.TABS:
            RC.refresh(t, {t: lambda: {"items": []}})

        def boom(*a, **k):
            raise AssertionError("built inside a request")
        with mock.patch.object(RQ, "_build", boom), mock.patch.object(RQ, "_list_payload_build", boom), \
                mock.patch.object(RQ, "_authorized", lambda h: True):
            t0 = time.time()
            j, code = RQ.http("GET", "/api/review/v1/list", {"person": ["Elle"]}, None, "t")
        self.assertEqual(code, 200)
        self.assertLess(time.time() - t0, 0.5)
        self.assertIn("tabs", j)
        self.assertIn("stories", j)

    def test_find_uses_the_snapshot_not_a_build(self):
        import review_queue as RQ
        RC = self.RC
        RC.refresh("production", {"production": lambda: {"items": [{"rv_id": "R1", "ec_id": "E1", "output": "/o.mp4", "review": {"state": "new"}}]}})

        def boom(*a, **k):
            raise AssertionError("built inside a request")
        with mock.patch.object(RQ, "build", boom):
            self.assertEqual(RQ._find("R1", "E1")["output"], "/o.mp4")

    def test_api_routes_people_and_actions(self):
        RC = self.RC
        RC.refresh("production", {"production": lambda: {"items": [{"rv_id": "R1", "ec_id": "E1", "review": {"state": "new"}}]}})
        self.assertEqual(RC.api_get(None, {"tab": ["production"]})[1], 401)
        self.assertEqual(RC.api_get("Rosie", {"tab": ["production"]})[1], 401)
        self.assertEqual(RC.api_get("Elle", {"tab": ["nope"]})[1], 400)
        j, code = RC.api_get("Elle", {"tab": ["production"]})
        self.assertEqual((code, j["waiting"]), (200, 1))
        import review_queue as RQ
        with mock.patch.object(RQ, "approve", lambda p, rv, ec="": {"ok": True, "rv_id": rv}) as _:
            j, code = RC.api_post("Elle", {"tab": "production", "action": "approve", "rv_id": "R1", "ec_id": "E1"})
        self.assertEqual(code, 200)
        self.assertEqual(RC.get("production", "Elle")["waiting"], 0)       # patched out at once
        self.assertEqual(RC.api_post("Elle", {"tab": "production", "action": "dance", "rv_id": "R1"})[1], 400)
        self.assertEqual(RC.api_post(None, {"tab": "production", "action": "approve"})[1], 401)
        import bonus_review as BR
        seen = []
        with mock.patch.object(BR, "decide", lambda *a, **k: seen.append((a, k)) or {"ok": True}):
            RC.refresh("bonus", {"bonus": lambda: {"items": [{"key": "E1|R1", "both": "/b.mp4", "title": "T"}]}})
            j, code = RC.api_post("Elle", {"tab": "bonus", "action": "approve", "rv_id": "E1|R1", "accounts": ["FB1"]})
        self.assertEqual(code, 200)
        self.assertEqual(seen[0][0][:3], ("Elle", "E1|R1", "approve"))
        self.assertEqual((seen[0][1]["accounts"], seen[0][1]["both"]), (["FB1"], "/b.mp4"))


class CarouselTicks(unittest.TestCase):
    def test_carousel_rows_tick_stage_a_and_production_not_qualification(self):
        import review_queue as RQ
        import post_accounts as PA
        el = [{"id": "q1", "label": "Q", "platform": "instagram", "stage": "qualification"},
              {"id": "a1", "label": "A", "platform": "instagram", "stage": "stage_a"},
              {"id": "b1", "label": "B", "platform": "instagram", "stage": "stage_b"}]
        with mock.patch.object(PA, "active", lambda now=None: True), mock.patch.object(PA, "eligible", lambda kind, now=None: el):
            t = RQ._carousel_accounts_ticks()
            self.assertEqual({r["id"]: r["ticked"] for r in t}, {"q1": False, "a1": True, "b1": True})
            self.assertEqual(RQ._carousel_accounts_pick(["a1", "q1", "a1"]), ["a1", "q1"])
            with self.assertRaises(ValueError):
                RQ._carousel_accounts_pick([])
            with self.assertRaises(ValueError):
                RQ._carousel_accounts_pick(["w1"])
            self.assertEqual(RQ._carousel_accounts_pick(None), ["a1", "b1"])
        with mock.patch.object(PA, "active", lambda now=None: False):
            self.assertIsNone(RQ._carousel_accounts_ticks())
            self.assertIsNone(RQ._carousel_accounts_pick(["a1"]))


if __name__ == "__main__":
    unittest.main()
