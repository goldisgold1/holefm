"""labels-link-1120 (Vincent Nov 20 "Yes, build it"): about 1,570 source Reels inside the age limit have an expired preview link, so
the sorter could never read them. They are now fetched by their Instagram link (the burner + yt-dlp route of core/source_fetch.py).
Rules: Reels with a live preview link go first (that link dies in about 35 h); a daily limit protects the burner; when Instagram
refuses the burner, fetching by link stops for the day and the Reel is not blamed.
Run: python3 -m unittest tests/test_reel_labels_link_1120.py"""
import json, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import reel_labels as RL  # noqa: E402

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
S = {"label_max_age_days": 60, "label_spend_cap_usd_day": 1.0, "label_max_per_day": 300, "label_max_per_run": 6,
     "label_link_fetch_per_day": 3}
LAB = {"format": "pov_skit", "desire": "x", "cluster_guess": "new", "cost_usd": 0.0, "v": 3}


def reel(code, link=True, posted_h=24, url=True):
    r = {"creator": "a", "posted_at": iso(posted_h),
         "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() + (7200 if link else -60)}}
    if url:
        r["url"] = f"https://www.instagram.com/a/reel/{code}/"
    return r


def src(*reels):
    return {"handles": {"a": {}}, "reels": dict(reels)}


class Todo(unittest.TestCase):
    def setUp(self):
        self._aq = RL._analyst_codes
        RL._analyst_codes = lambda: set()

    def tearDown(self):
        RL._analyst_codes = self._aq

    def codes(self, d, *reels):
        return [c for c, _ in RL.todo(src(*reels), {"labels": {}, **d}, S, NOW)]

    def test_a_reel_with_an_expired_link_is_queued_when_it_has_an_instagram_link(self):
        self.assertEqual(self.codes({}, ("old", reel("old", link=False))), ["old"])

    def test_without_an_instagram_link_it_stays_out(self):
        self.assertEqual(self.codes({}, ("old", reel("old", link=False, url=False))), [])

    def test_live_link_reels_go_first(self):
        got = self.codes({}, ("old", reel("old", link=False, posted_h=2)), ("new", reel("new", posted_h=30)))
        self.assertEqual(got, ["new", "old"])

    def test_no_more_than_what_is_left_of_the_daily_limit(self):
        reels = [(f"o{i}", reel(f"o{i}", link=False, posted_h=10 + i)) for i in range(5)]
        self.assertEqual(self.codes({"link_fetch": {RL._day(NOW): 1}}, *reels), ["o0", "o1"])

    def test_limit_used_up_queues_none(self):
        self.assertEqual(self.codes({"link_fetch": {RL._day(NOW): 3}}, ("old", reel("old", link=False))), [])

    def test_instagram_refused_today_queues_none(self):
        self.assertEqual(self.codes({"link_block": {"day": RL._day(NOW), "why": "login required"}}, ("old", reel("old", link=False))), [])

    def test_a_reel_instagram_refused_before_goes_behind_the_others(self):
        got = self.codes({"link_refused": {"bad": 1}}, ("bad", reel("bad", link=False, posted_h=2)), ("ok", reel("ok", link=False, posted_h=30)))
        self.assertEqual(got, ["ok", "bad"])

    def test_a_refusal_from_yesterday_no_longer_blocks(self):
        self.assertEqual(self.codes({"link_block": {"day": "2026-11-18", "why": "login required"}}, ("old", reel("old", link=False))), ["old"])


class Fetch(unittest.TestCase):
    def setUp(self):
        self.keep = (RL.FETCH_HOOK, RL.LINK_HOOK)
        self.got = []
        RL.FETCH_HOOK = lambda url, dest: self.got.append(("preview", url))
        RL.LINK_HOOK = lambda url, dest: self.got.append(("link", url))

    def tearDown(self):
        RL.FETCH_HOOK, RL.LINK_HOOK = self.keep

    def test_expired_preview_is_fetched_by_the_instagram_link(self):
        RL.fetch_video(reel("old", link=False), Path("/tmp/x.mp4"), NOW)
        self.assertEqual(self.got, [("link", "https://www.instagram.com/a/reel/old/")])

    def test_live_preview_is_fetched_directly(self):
        RL.fetch_video(reel("new"), Path("/tmp/x.mp4"), NOW)
        self.assertEqual(self.got, [("preview", "https://cdn/x.mp4")])

    def test_a_refusal_is_told_apart_from_a_reel_that_is_gone(self):
        self.assertTrue(RL.link_refused("yt-dlp: ERROR: [Instagram] x: Requested content is not available, rate-limit reached or login required"))
        self.assertTrue(RL.link_refused("burner cookies could not be refreshed"))
        self.assertFalse(RL.link_refused("yt-dlp: ERROR: [Instagram] x: Unable to extract video url"))


class Run(unittest.TestCase):
    KEEP = ("STATE", "STORE", "LOCK", "RUN_LOCK", "label_one", "vocab", "_analyst_codes", "log_cost", "_save", "_now")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.keep = {k: getattr(RL, k) for k in self.KEEP}
        RL.STATE, RL.STORE = self.tmp, self.tmp / "reel_labels.json"
        RL.LOCK, RL.RUN_LOCK = self.tmp / ".l", self.tmp / ".r"
        RL.vocab, RL._analyst_codes, RL.log_cost, RL._now = (lambda: {}), (lambda: set()), (lambda d, now=None: None), (lambda: NOW)
        RL._save = lambda d: RL.STORE.write_text(json.dumps(d))
        (self.tmp / "sourcing.json").write_text(json.dumps(src(("new", reel("new")), ("o1", reel("o1", link=False)), ("o2", reel("o2", link=False)))))
        self.mt = sys.modules.get("market_trends")
        sys.modules["market_trends"] = types.SimpleNamespace(settings=lambda: dict(S))
        self.calls = []

    def tearDown(self):
        for k, v in self.keep.items():
            setattr(RL, k, v)
        if self.mt is not None:
            sys.modules["market_trends"] = self.mt
        else:
            sys.modules.pop("market_trends", None)

    def store(self):
        return json.loads(RL.STORE.read_text())

    def test_each_fetch_by_link_counts_against_the_daily_limit(self):
        RL.label_one = lambda code, r, s, v, tmp_root=None: self.calls.append(code) or dict(LAB)
        RL.tick(log=lambda *_: None, now=NOW, follow_up=False)
        self.assertEqual(self.calls, ["new", "o1", "o2"])
        self.assertEqual(self.store()["link_fetch"][RL._day(NOW)], 2)

    def test_one_refusal_alone_does_not_stop_the_day(self):
        def one(code, r, s, v, tmp_root=None):
            self.calls.append(code)
            if code == "o1":
                raise RL.LinkRefused("login required")
            return dict(LAB)
        RL.label_one = one
        RL.tick(log=lambda *_: None, now=NOW, follow_up=False)
        d = self.store()
        self.assertEqual(self.calls, ["new", "o1", "o2"])
        self.assertNotIn("link_block", d)
        self.assertEqual(d["link_refused"], {"o1": 1})

    def test_two_refusals_in_a_row_stop_fetching_by_link_for_the_day_and_blame_no_reel(self):
        def one(code, r, s, v, tmp_root=None):
            self.calls.append(code)
            if code != "new":
                raise RL.LinkRefused("login required")
            return dict(LAB)
        RL.label_one = one
        out = RL.tick(log=lambda *_: None, now=NOW, follow_up=False)
        d = self.store()
        self.assertEqual(self.calls, ["new", "o1", "o2"])
        self.assertEqual(d["link_block"]["day"], RL._day(NOW))
        self.assertNotIn("o1", d["labels"])
        self.assertNotIn("o2", d["labels"])
        self.assertIn("Instagram refused", out["skipped"])


if __name__ == "__main__":
    unittest.main()
