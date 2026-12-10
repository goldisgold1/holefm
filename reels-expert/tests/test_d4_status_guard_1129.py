"""ap1129 D4 item 4 (Vincent Nov 29: "if an account has a status problem, posting to it stops until it is fixed"): the account
status guard in core/post_switch.py (status_sweep), through the existing per-account pause.

Rules (each broken once on the code before the change, see /root/ap1129/D4/red_status.txt):
 G1 a latest read saying Instagram can't recommend the account to non-followers pauses THAT account only, with a plain reason
 G2 another notice (removed content, a link flag, monetization ...) does not pause; nor does an unknown read (the field
    missing) or an old read; the status line says when the read is old
 G3 one card per account and episode, however many runs; accounts of every model are handled alike
 G4 a later read that says it can be recommended again releases the server's pause by itself (and only the server's)
 G5 a person's pause is never taken over or released by the guard; a person who resumes a guarded account wins until a clean
    read ends the episode; a new bad read after that starts a new episode (a new card)
 G6 Stop all / Resume all behave as before: Resume all clears only the stop, the guarded account stays paused
 G7 a broken switch file: the sweep writes nothing (posting is already stopped by the file); a dry run writes nothing
 G8 tracking_check records the field (true / false only) with the read
Temp state and a fake card store only; nothing live is read or written."""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
CARDS = []
_fake = types.ModuleType("problems")
_fake.log = lambda **k: CARDS.append(k) or {"key": k.get("key")}
sys.modules["problems"] = _fake
import post_switch as PS  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
FIELD = "recommended_to_non_followers"


def at(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def acct(pid, model="M1", **status):
    return {"id": pid, "label": f"@{pid}", "platform": "instagram", "model": model,
            "account_status": ({"value": "ok", "at": at(2), **status} if status is not None else None)}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        PS.FILE, PS.LOCKF, PS.ADS_CFG = self.tmp / "post_switch.json", self.tmp / ".post_switch.lock", self.tmp / "ads.json"
        CARDS.clear()

    def sweep(self, rows, now=NOW, **k):
        if not hasattr(PS, "status_sweep"):
            self.fail("there is no account status guard: an account Instagram won't recommend keeps posting")
        return PS.status_sweep(profiles=rows, now=now, **k)


class G1G2Pause(Base):
    def test_g1_non_recommendation_pauses_that_account_only(self):
        rows = [acct("a", **{FIELD: False}), acct("b"), acct("c", **{FIELD: True})]
        self.sweep(rows)
        ok, why = PS.allowed("a")
        self.assertFalse(ok)
        self.assertIn("non-followers", why)
        self.assertEqual((PS.allowed("b")[0], PS.allowed("c")[0]), (True, True))

    def test_g2_other_notices_unknown_and_old_do_not_pause(self):
        rows = [acct("n1", flags=["content_removed", "link_flagged", "monetization_limited"]),   # other notices
                acct("n2", value="not_read"), acct("n3", **{FIELD: True, "at": at(24 * 20)}), {"id": "n4", "label": "@n4"},
                acct("n5")]   # preflight1203 C-PO11: not_recommendable = the reader's "can't be recommended" (test_status_guard_reads_1203)
        self.sweep(rows)
        self.assertTrue(all(PS.allowed(r["id"])[0] for r in rows))
        self.assertEqual(CARDS, [])
        lines = PS.status_view(rows, now=NOW)
        self.assertIn("old", lines["n3"]["line"])
        self.assertIn("unknown", lines["n5"]["line"])   # no flags list, no field: the read does not say


class G3OneCard(Base):
    def test_g3_one_card_per_account_whatever_the_runs(self):
        rows = [acct("a", **{FIELD: False}), acct("v1", model="M2", **{FIELD: False})]
        for h in range(5):
            self.sweep(rows, now=NOW + timedelta(minutes=15 * h))
        self.assertEqual(sorted(c["links"]["profile_id"] for c in CARDS), ["a", "v1"], CARDS)
        self.assertFalse(PS.allowed("v1")[0], "every model's accounts alike")
        self.assertEqual(sum(1 for x in PS.load()["log"] if x["act"] == "pause"), 2)


class G4Release(Base):
    def test_g4_clean_read_releases(self):
        self.sweep([acct("a", **{FIELD: False})])
        self.sweep([acct("a", **{FIELD: None, "at": at(1)})])          # a later read that does not say: still paused
        self.assertFalse(PS.allowed("a")[0])
        self.sweep([acct("a", **{FIELD: True, "at": at(1)})])
        self.assertEqual(PS.allowed("a"), (True, ""))
        self.assertEqual(len(CARDS), 1)


class G5People(Base):
    def test_g5_person_pause_is_kept(self):
        PS.pause("a", "Elle", "proxy check")
        self.sweep([acct("a", **{FIELD: False})])
        self.assertEqual(PS.load()["paused"]["a"]["by"], "Elle")
        self.sweep([acct("a", **{FIELD: True, "at": at(1)})])
        self.assertEqual(PS.load()["paused"]["a"]["by"], "Elle", "the guard never releases a person's pause")
        self.assertEqual(len(CARDS), 1)

    def test_g5_person_resume_wins_for_the_episode(self):
        bad = [acct("a", **{FIELD: False})]
        self.sweep(bad)
        PS.resume("a", "Vincent")
        self.sweep(bad)
        self.sweep([acct("a", **{FIELD: False, "at": at(1)})])          # the next day's read is still bad: his resume stands
        self.assertTrue(PS.allowed("a")[0])
        self.sweep([acct("a", **{FIELD: True, "at": at(0.5)})])         # clean: the episode ends
        self.sweep([acct("a", **{FIELD: False, "at": at(0.1)})])        # bad again: a new episode
        self.assertFalse(PS.allowed("a")[0])
        self.assertEqual(len(CARDS), 2)


class G6StopAll(Base):
    def test_g6_stop_all_and_resume_all(self):
        self.sweep([acct("a", **{FIELD: False}), acct("b")])
        PS.stop_all("Elle", "test")
        self.assertFalse(PS.allowed("b")[0])
        PS.resume_all("Vincent", "safe again")
        self.assertTrue(PS.allowed("b")[0])
        self.assertFalse(PS.allowed("a")[0], "the guarded account stays paused after Resume all")


class G7BrokenAndDry(Base):
    def test_g7_broken_file_and_dry(self):
        self.sweep([acct("a", **{FIELD: False})], dry=True)
        self.assertFalse(PS.FILE.exists(), "a dry run writes nothing")
        PS.FILE.write_text('{"paused": {', encoding="utf-8")
        out = self.sweep([acct("a", **{FIELD: False})])
        self.assertIn("skipped", out)
        self.assertEqual(PS.FILE.read_text(encoding="utf-8"), '{"paused": {', "the broken file is left as it is")
        self.assertFalse(PS.allowed("a")[0])


class G8Record(Base):
    def test_g8_tracking_check_keeps_the_field(self):
        import tracking_check as TC
        self.assertEqual(TC._clean_check({FIELD: False}).get(FIELD), False)
        self.assertEqual(TC._clean_check({FIELD: True}).get(FIELD), True)
        self.assertNotIn(FIELD, TC._clean_check({}))
        with self.assertRaises(ValueError):
            TC._clean_check({FIELD: "no"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
