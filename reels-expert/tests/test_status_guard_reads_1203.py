"""preflight1203 C-PO11: the account status guard (core/post_switch.status_sweep) reads what the status reads really write.

Seen Dec 1: the guard's not-recommended path read account_status.recommended_to_non_followers; no writer sets it. The only writer
is the connector's marketing_account_health_record (core/tracking_check.record_account_status), which passes value + source,
proxy, flags, link_action, link_url, evidence, device_user; the phone reader (pixel_reader.read_account_status) writes Instagram's
"can't be recommended" / recommendation-section warning as the flag not_recommendable. 45 stored reads: 0 carry the field.

R-STATUS-GUARD (rules_of_record, Dec 2): "When the latest Account Status read of an account says Instagram can't recommend it to
non-followers, the server pauses all posting to that account ... A later read saying it can be recommended to non-followers again
resumes it by itself. Nothing else on that screen pauses posting (removed content, monetization, link or other notices) ... a read
that does not say never pauses it (unknown is no stop) ... A latest Account Status read whose value is a restriction ... pauses that
account the same way, one card per episode; a later read with value ok releases it."

 R1 a read in the writer's real shape (via tracking_check._clean_check) listing not_recommendable pauses THAT account, one card
 R2 a later read that lists what the screen shows (a flags list) without not_recommendable, value ok, releases the server's pause
 R3 a read with no flags list and no field does not say: it neither pauses nor releases
 R4 other notices (content_removed, link_flagged, monetization_limited, features_limited, at_risk) never pause
 R5 the restriction path is unchanged: value restricted pauses, a later read with value ok releases
 R6 the field, when a read carries it, still decides (False pauses, True releases)
Temp state and a fake card store only. PF_CORE=<dir> tests a staged copy."""
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
if os.environ.get("PF_CORE"):
    sys.path.insert(0, os.environ["PF_CORE"])
CARDS = []
_fake = types.ModuleType("problems")
_fake.log = lambda **k: CARDS.append(k) or {"key": k.get("key")}
sys.modules["problems"] = _fake
import post_switch as PS  # noqa: E402
import tracking_check as TC  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
FIELD = "recommended_to_non_followers"


def at(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def reader_read(pid, value="ok", flags=(), hours_ago=2, **extra):
    """A read exactly as the connector stores it: record_account_status keeps value, note, at + _clean_check(check)."""
    check = {"source": "pixel_reader", "proxy": "connected", "flags": list(flags), "evidence": "Pixel read, exit US",
             "device_user": "32", **extra}
    return {"id": pid, "label": f"@{pid}", "platform": "instagram",
            "account_status": {"value": value, "note": "", "at": at(hours_ago), **TC._clean_check(check)}}


def bare_read(pid, value="ok", hours_ago=2):
    return {"id": pid, "label": f"@{pid}", "platform": "instagram", "account_status": {"value": value, "note": "", "at": at(hours_ago)}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        PS.FILE, PS.LOCKF, PS.ADS_CFG = self.tmp / "post_switch.json", self.tmp / ".post_switch.lock", self.tmp / "ads.json"
        CARDS.clear()

    def sweep(self, rows, now=NOW):
        return PS.status_sweep(profiles=rows, now=now)


class R1R2Reader(Base):
    def test_r1_reader_flag_pauses_that_account(self):
        self.sweep([reader_read("a", flags=["not_recommendable"]), reader_read("b")])
        ok, why = PS.allowed("a")
        self.assertFalse(ok, "a read saying Instagram can't recommend the account (flag not_recommendable) did not stop posting")
        self.assertIn("non-followers", why)
        self.assertTrue(PS.allowed("b")[0])
        self.assertEqual([c["links"]["profile_id"] for c in CARDS], ["a"])
        for h in range(3):   # one card per episode, however many runs
            self.sweep([reader_read("a", flags=["not_recommendable"])], now=NOW + timedelta(minutes=15 * (h + 1)))
        self.assertEqual(len(CARDS), 1)

    def test_r2_later_clean_reader_read_releases(self):
        self.sweep([reader_read("a", flags=["not_recommendable"])])
        self.assertFalse(PS.allowed("a")[0], "the not_recommendable read did not pause (R1)")
        self.sweep([reader_read("a", flags=["content_removed"], hours_ago=1)])
        self.assertEqual(PS.allowed("a"), (True, ""), "a later read showing the recommendation part clean did not release")


class R3R4Unknown(Base):
    def test_r3_read_that_does_not_say(self):
        self.sweep([reader_read("a", flags=["not_recommendable"])])
        self.assertFalse(PS.allowed("a")[0], "the not_recommendable read did not pause (R1)")
        self.sweep([bare_read("a", hours_ago=1)])   # no flags list, no field: does not say
        self.assertFalse(PS.allowed("a")[0], "a read that does not say released the pause")
        self.sweep([bare_read("c")])
        self.assertTrue(PS.allowed("c")[0])
        self.assertIn("unknown", PS.status_of(bare_read("c"), NOW)["line"])

    def test_r4_other_notices_never_pause(self):
        rows = [reader_read("n1", flags=["content_removed", "link_flagged", "monetization_limited", "features_limited", "at_risk"])]
        self.sweep(rows)
        self.assertTrue(PS.allowed("n1")[0])
        self.assertEqual(CARDS, [])


class R5R6Kept(Base):
    def test_r5_restriction_path_unchanged(self):
        self.sweep([reader_read("r", value="restricted")])
        self.assertFalse(PS.allowed("r")[0])
        self.sweep([reader_read("r", hours_ago=1)])
        self.assertTrue(PS.allowed("r")[0])

    def test_r6_field_still_decides(self):
        self.sweep([reader_read("f", **{FIELD: False})])
        self.assertFalse(PS.allowed("f")[0])
        self.sweep([reader_read("f", flags=["not_recommendable"], hours_ago=1, **{FIELD: True})])
        self.assertTrue(PS.allowed("f")[0], "the field True on a read is the read's own answer")


if __name__ == "__main__":
    unittest.main(verbosity=2)
