import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import usr_library as L  # noqa: E402
import look_loop as LL  # noqa: E402


def reel(n, usr, reach=500, views=1000, outfit=None, test="camp_t1", acct="acct1"):
    el = {f: {"known": False, "value": None, "locked": False} for f in ("outfit", "background", "presentation")}
    if outfit:
        el["outfit"] = {"known": True, "value": outfit, "locked": False}
    return {"id": f"USRE-{n}", "key": f"{acct}|r{n}", "profile_id": acct, "reel_url": f"https://www.instagram.com/reel/R{n}",
            "context": {"test_id": test, "account": "@one", "cluster": "C2"}, "elements": el, "current_reading_id": "x",
            "readings": [{"id": "x", "us_pct": usr, "reach": reach, "views": views, "status": "current"}], "flags": {}, "history": []}


class LookLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._store, self._lock = L.STORE, L.LOCK
        L.STORE, L.LOCK = Path(self.tmp.name) / "usr_library.json", Path(self.tmp.name) / ".lock"
        self._versions = L._versions
        L._versions = lambda pid: [{"id": pid, "version": 1}]
        self.data = {"schema_version": "usr-library.v2", "libraries": {}, "evidence": {"reels": {}}}

    def tearDown(self):
        L.STORE, L.LOCK, L._versions = self._store, self._lock, self._versions
        self.tmp.cleanup()

    def put(self, *rows):
        for r in rows:
            self.data["evidence"]["reels"][r["key"]] = r
        L._write(self.data)

    def test_winner_needs_three_measurable_reels_and_is_recommended_for_promotion(self):
        rows = [reel(1, 40, outfit="white fitted tank"), reel(2, 35, outfit="Fitted white tank"), reel(3, 33, outfit="white tank fitted", test="camp_t2")]
        for i, r in enumerate(rows):
            r["context"]["ec_id"] = "EC-1" if i < 2 else "EC-2"          # two different source stories
        self.put(*rows)
        b = LL.build()
        top = b["looks"]["outfit"][0]
        self.assertEqual(top["verdict"], "winner")          # pooled: same words, different order/case
        self.assertEqual(top["measurable"], 3)
        kinds = [r["kind"] for r in b["recommendations"]]
        self.assertIn("promote", kinds)
        self.assertIn("brand_core", kinds)                  # won across 2 Tests
        self.assertEqual(b["mode_advice"]["suggested"], "mixed")

    def test_one_story_is_never_a_winner(self):
        rows = [reel(i, 40, outfit="white fitted tank") for i in (1, 2, 3)]
        for r in rows:
            r["context"]["ec_id"] = "EC-1"
        self.put(*rows)
        self.assertEqual(LL.build()["looks"]["outfit"][0]["verdict"], "promising")

    def test_analyzer_read_fills_unknown_look_only(self):
        self.put(reel(1, 40), reel(2, 40, outfit="red dress"))
        rec = {"id": "OBS-1", "stage": "published", "posts": ["R1", "R2"],
               "observed": {"outfit": {"value": "white tank", "status": "observed", "evidence": ["0.5s"]},
                            "setting_background": {"value": "car interior", "status": "observed"}}}
        self.assertEqual(LL.feed_from_observation(rec)["linked"], 3)    # R1 outfit+background, R2 background only
        d = L._read()["evidence"]["reels"]
        self.assertEqual(d["acct1|r1"]["elements"]["outfit"]["value"], "white tank")
        self.assertEqual(d["acct1|r2"]["elements"]["outfit"]["value"], "red dress")   # known value kept
        self.assertEqual(LL.feed_from_observation({**rec, "stage": "source"})["linked"], 0)

    def test_dot_choice_replaces_provisional_analyzer_look(self):
        import usr_evidence as E
        entry = {"key": "k", "elements": {"outfit": {"known": True, "value": "analyzer guess", "provisional": True, "locked": False}},
                 "context": {}}
        ctx = {"elements": {f: {"known": False} for f in E.ELEMENTS}, "context": {}, "tracking": {"valid": False}, "published_at": None}
        ctx["elements"]["outfit"] = {"known": True, "value": "White fitted tank (USR item)", "item_id": "outfit_1", "locked": False}
        E._merge_context(entry, ctx)
        self.assertEqual(entry["elements"]["outfit"]["value"], "White fitted tank (USR item)")
        entry["elements"] = {"outfit": {"known": True, "value": "chosen", "locked": False}}          # a chosen look is never overwritten
        ctx = {**ctx, "elements": {**{f: {"known": False} for f in E.ELEMENTS}, "outfit": {"known": True, "value": "other", "locked": False}}}
        with self.assertRaises(L.Conflict):
            E._merge_context(entry, ctx)

    def test_adopt_can_qa_pass_but_never_approves(self):
        out = LL.adopt(family="background", package_id="USR-x", item={"label": "Bright US kitchen", "status": "approved"}, qa_passed=True)
        self.assertEqual(out["item"]["status"], "qa_passed")

    def test_small_reach_is_not_measured_and_losers_are_avoided(self):
        self.put(reel(1, 60, reach=50, outfit="red dress"), reel(2, 10, outfit="beige hoodie"), reel(3, 12, outfit="hoodie beige"))
        looks = {r["label"].lower(): r for r in LL.build()["looks"]["outfit"]}
        self.assertEqual(looks["red dress"]["verdict"], "unscored")
        self.assertEqual(looks["beige hoodie"]["verdict"], "avoid")

    def test_adopt_creates_candidate_item_links_reel_and_never_approves(self):
        self.put(reel(1, 40, outfit="white fitted tank"))
        out = LL.adopt(profile_id="acct1", reel_url="https://www.instagram.com/reel/R1", family="outfit", package_id="USR-x",
                       item={"label": "White fitted tank", "status": "approved"}, origin={"kind": "competitor", "handle": "@x"})
        self.assertEqual(out["item"]["status"], "candidate")
        self.assertEqual(out["item"]["origin"]["kind"], "competitor")
        d = L._read()
        self.assertEqual(d["evidence"]["reels"]["acct1|r1"]["elements"]["outfit"]["item_id"], out["item"]["id"])
        self.assertEqual(d["evidence"]["reels"]["acct1|r1"]["elements"]["outfit"]["value"], "white fitted tank")  # value kept
        again = LL.adopt(family="outfit", package_id="USR-x", item={"label": "white fitted tank"})
        self.assertEqual(again["action"], "matched")


if __name__ == "__main__":
    unittest.main()
