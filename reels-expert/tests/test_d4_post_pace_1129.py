"""ap1129 D4 item 1 (Vincent Nov 29, "the per-account limit is the one that counts"): core/autopost.next_slot.

Rules (each broken once on the code before the change, see /root/ap1129/D4/red_pace.txt):
 P1 with the per-account cap set (4), ONE Test on an account gets 4 Reels on one New York day (it used to stop at 2 per Test)
 P2 the cap still binds: the 5th Reel of that day goes to the next day, counted over every Test on the account
 P3 no cap set (R-POST-CAP not live) = exactly today: 2 a day per Test
 P4 the other guards stay: 20 minutes between uploads, only the slot times, the lead time, bonus reposts not counted
Pure: stubs only (reel_posts read is stubbed, the clock is fixed); nothing live is read or written."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)   # 07:00 New York: every slot of the day is still ahead


def fill(test_id, cap, posts=(), n=6, profile="p1"):
    """Ask next_slot n times for one Test, each answer taken like autopost's run does (taken rows carry profile_id)."""
    c = {**AP.cfg(), "per_account_day": cap, "days_ahead": 1}
    taken, out = [], []
    with mock.patch.object(RP, "_read", lambda: {"posts": list(posts)}), mock.patch.object(AP, "_now", lambda: NOW):
        for _ in range(n):
            s = AP.next_slot(profile, test_id, c, taken)
            out.append(s)
            if s:
                taken.append({"scheduled_for": s, "test_id": test_id, "profile_id": profile})
    return out


def day(s):
    return s[:10] if s else None


class Pace(unittest.TestCase):
    def test_p1_one_test_fills_the_account_cap(self):
        got = fill("camp_1", 4)
        self.assertEqual([day(s) for s in got[:4]], ["2026-11-30"] * 4, got)

    def test_p2_cap_binds_over_every_test(self):
        got = fill("camp_1", 4)
        self.assertEqual(day(got[4]), "2026-12-01", got)
        other = [{"profile_id": "p1", "status": "scheduled", "test_id": "camp_2", "scheduled_for": s}
                 for s in ("2026-11-30T18:15:00-05:00", "2026-11-30T21:15:00-05:00", "2026-11-30T19:45:00-05:00")]
        got2 = fill("camp_1", 4, posts=other, n=2)
        self.assertEqual([day(s) for s in got2], ["2026-11-30", "2026-12-01"], got2)

    def test_p3_no_cap_is_today(self):
        got = fill("camp_1", None)
        self.assertEqual([day(s) for s in got[:3]], ["2026-11-30", "2026-11-30", "2026-12-01"], got)

    def test_p4_spacing_slots_and_bonus(self):
        got = [s for s in fill("camp_1", 4) if s and s.startswith("2026-11-30")]
        ts = sorted(datetime.fromisoformat(s) for s in got)
        self.assertTrue(all((b - a).total_seconds() >= 20 * 60 for a, b in zip(ts, ts[1:])), got)
        self.assertTrue(all(s[11:16] in AP.DEFAULT["slots_et"] for s in got), got)
        bonus = [{"profile_id": "p1", "status": "scheduled", "kind": "bonus", "test_id": "camp_1",
                  "scheduled_for": f"2026-11-30T{h}:00-05:00"} for h in ("10:00", "11:00", "12:00", "13:00")]
        got3 = fill("camp_1", 4, posts=bonus, n=4)
        self.assertEqual([day(s) for s in got3], ["2026-11-30"] * 4, "bonus reposts are not counted (unchanged)")
        late = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)   # 18:30 New York: 18:15 is past; the first slot in list order after the lead time is 21:15
        with mock.patch.object(RP, "_read", lambda: {"posts": []}), mock.patch.object(AP, "_now", lambda: late):
            s = AP.next_slot("p1", "camp_1", {**AP.cfg(), "per_account_day": 4}, [])
        self.assertEqual(s, "2026-11-30T21:15:00-05:00", "the lead time and slot order are unchanged")


if __name__ == "__main__":
    unittest.main(verbosity=2)
