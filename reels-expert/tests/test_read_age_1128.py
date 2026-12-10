"""ap1128 builder A (Task 1.4): the 48 h read is taken at 48 h. A read frozen later than 49 h (the age + 1 h) is still stored,
but flagged late=True; on time = late False. Reads frozen before this change get the flag from their own age_at_read_h, and a
frozen read's numbers never change. Safe to run twice. Stubs and a temp store only (no Zernio call, no live state).
Run: .venv/bin/python -m unittest tests.test_read_age_1128"""
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "core", ROOT / "clients"):
    sys.path.insert(0, str(p))
spec = importlib.util.spec_from_file_location("zri_under_test", ROOT / "core" / "zernio_reads_ingest.py")
ZRI = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ZRI)


class _ST:
    NY = timezone(timedelta(hours=-5))

    @staticmethod
    def active_profiles():
        return [{"id": "ig_a", "zernio_account_id": "z1", "platform": "instagram"}]

    @staticmethod
    def _read():
        return {}

    @staticmethod
    def record(*a, **k):
        raise AssertionError("no story writes in this test")


def _post(pid, hours_ago, views=100):
    when = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"_id": pid, "platformPostUrl": f"https://www.instagram.com/reel/{pid}/", "publishedAt": when, "mediaProductType": "REELS",
            "platforms": [{"platform": "instagram", "analytics": {"views": views, "reach": views // 2}}]}


class ReadAge(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (ZRI.STORE, ZRI._raw_posts, ZRI.ST)
        ZRI.STORE = self.tmp / "zernio_reel_reads.json"
        ZRI.ST = _ST
        self.posts = []
        ZRI._raw_posts = lambda zid, days=30: list(self.posts)

    def tearDown(self):
        ZRI.STORE, ZRI._raw_posts, ZRI.ST = self.saved

    def run_once(self):
        return ZRI.ingest(log=lambda *_: None)

    def store(self):
        return json.loads(ZRI.STORE.read_text(encoding="utf-8"))

    def test_on_time_read_is_not_late(self):
        self.posts = [_post("ONTIME", 48.4)]
        self.run_once()
        r = self.store()["ig_a"]["ONTIME"]["reads"]["48"]
        self.assertIs(r["late"], False)

    def test_late_read_is_stored_and_flagged(self):
        self.posts = [_post("LATE", 50.0, views=777)]
        out = self.run_once()
        r = self.store()["ig_a"]["LATE"]["reads"]["48"]
        self.assertEqual(r["views"], 777)          # stored, not dropped
        self.assertIs(r["late"], True)
        self.assertGreaterEqual(out.get("late_reads_frozen", 0), 1)

    def test_72h_read_uses_its_own_age(self):
        self.posts = [_post("OLD", 72.5)]
        self.run_once()
        reads = self.store()["ig_a"]["OLD"]["reads"]
        self.assertIs(reads["72"]["late"], False)  # 72.5 h for the 72 h read: on time
        self.assertIs(reads["48"]["late"], True)   # first seen at 72.5 h: its 48 h read is late

    def test_old_reads_get_the_flag_and_keep_their_numbers(self):
        old = {"ig_a": {"PRE": {"url": "https://www.instagram.com/reel/PRE/", "published_at": "2026-11-01T00:00:00Z",
                                "reads": {"48": {"views": 5, "read_at": "2026-11-03T03:00:00Z", "age_at_read_h": 51.0,
                                                 "late_by_h": 3.0, "equal_age": True},
                                          "72": {"views": 9, "read_at": "2026-11-04T00:20:00Z", "age_at_read_h": 72.3,
                                                 "late_by_h": 0.3, "equal_age": True}}}}}
        ZRI.STORE.write_text(json.dumps(old), encoding="utf-8")
        self.posts = []
        self.run_once()
        reads = self.store()["ig_a"]["PRE"]["reads"]
        self.assertIs(reads["48"]["late"], True)
        self.assertIs(reads["72"]["late"], False)
        self.assertEqual((reads["48"]["views"], reads["48"]["equal_age"], reads["72"]["views"]), (5, True, 9))

    def test_twice_is_safe(self):
        self.posts = [_post("TWICE", 50.0)]
        self.run_once()
        first = self.store()["ig_a"]["TWICE"]["reads"]
        out = self.run_once()
        self.assertEqual(self.store()["ig_a"]["TWICE"]["reads"], first)
        self.assertEqual(out["reel_reads_frozen"], 0)

    def test_equal_age_meaning_unchanged(self):
        self.posts = [_post("EQ", 53.0)]
        self.run_once()
        r = self.store()["ig_a"]["EQ"]["reads"]["48"]
        self.assertIs(r["equal_age"], True)        # the old 6 h window is left as it was; judges are not changed here
        self.assertIs(r["late"], True)


if __name__ == "__main__":
    unittest.main()
