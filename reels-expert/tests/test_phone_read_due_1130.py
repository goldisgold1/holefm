"""READY Nov 30: once the Insights phone is seen, posted Production / Stage A Reels without a US share get an Analyst
phone_read_due item (the existing read-only `pixel-job reels` job); nothing while the phone is away; caps hold."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import wake_events as WE  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
PID = "ig_zernio_6ac074bc5e8dfee7dca46e28"
ING = {"phone": {"seen": True}, "users": [{"account": "scarlett.isz.rose", "profile_id": PID, "device_user": 16}]}


def post(code, hours_ago, test="camp_0016", pid=PID, kind=None, status="published"):
    return {"status": status, "kind": kind, "test_id": test, "profile_id": pid, "post_url": f"https://www.instagram.com/reel/{code}/",
            "published_at": (NOW - timedelta(hours=hours_ago)).isoformat()}


CAMPS = [{"id": "camp_0016", "ofm_stage": "production", "profile_id": PID, "qualification_read": {"rows": [{"reel_url": "https://www.instagram.com/reel/READ1/", "us_pct": 31.0}]}},
         {"id": "camp_0015", "ofm_stage": "production", "profile_id": PID, "end": "2026-11-20"},
         {"id": "camp_0018", "ofm_stage": "account_qualification", "profile_id": PID}]


class PhoneReadDue(unittest.TestCase):
    def test_registered_for_the_analyst(self):
        e = [x for x in WE.EVENTS if x["event"] == "phone_read_due"]
        self.assertEqual(1, len(e))
        self.assertEqual("analyst", e[0]["bot"])
        self.assertIn("pixel-job reels", e[0]["instruction"])

    def test_phone_away_asks_nothing(self):
        self.assertEqual([], WE.phone_read_candidates(NOW, [post("A1", 60)], CAMPS, {**ING, "phone": {"seen": False}}))
        self.assertEqual([], WE.phone_read_candidates(NOW, [post("A1", 60)], CAMPS, {"users": ING["users"]}))

    def test_due_reels_only(self):
        posts = [post("A1", 60), post("YOUNG", 10), post("OLD", 24 * 30), post("READ1", 70), post("BONUS", 60, kind="bonus"),
                 post("CLOSED", 60, test="camp_0015"), post("QUEUED", 60, status="queued"), post("NOUSER", 60, pid="ig_99"),
                 post("QUAL", 60, test="camp_0018")]
        c = WE.phone_read_candidates(NOW, posts, CAMPS, ING)
        self.assertEqual(["A1"], [x["key"].split(":")[1] for x in c])
        x = c[0]
        self.assertEqual(("analyst", "phone_read_due", "camp_0016", "cancelled"), (x["bot"], x["event"], x["test_id"], x["gone_means"]))
        self.assertIn("device_user=16", x["label"])
        self.assertIn("reel_url=https://www.instagram.com/reel/A1/", x["label"])
        self.assertLessEqual(len(x["label"]), 200)

    def test_cap_per_account_per_day_and_new_key_next_day(self):
        posts = [post(f"R{i}", 50 + i) for i in range(10)]
        c = WE.phone_read_candidates(NOW, posts, CAMPS, ING)
        self.assertEqual(WE.PHONE_READ_PER_ACCOUNT, len(c))
        self.assertEqual("R9", c[0]["key"].split(":")[1])   # oldest first
        nxt = WE.phone_read_candidates(NOW + timedelta(days=1), posts, CAMPS, ING)
        self.assertNotEqual(c[0]["key"], nxt[0]["key"])

    def test_detector_is_quiet_on_test_state(self):
        # real detector against a non-live STATE: never reads the live files from a test
        old = WE.STATE
        try:
            WE.STATE = Path("/nonexistent")
            self.assertEqual([], WE.det_phone_read_due({"now": NOW}))
        finally:
            WE.STATE = old


if __name__ == "__main__":
    unittest.main()
