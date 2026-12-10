"""ap1129 MACROMAP: the commander facts in the Bird's-eye feed (core/livemap_feed.py, "macro" block + accounts[].doing).
Every path is a temp dir or a stub; nothing live is read or written. Run: python3 -m unittest tests/test_macromap_feed_1129.py"""
import json
import os
import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(os.environ.get("LIVEMAP_ROOT") or Path(__file__).resolve().parent.parent)
sys.path[:0] = [str(ROOT / "tests"), str(ROOT), str(ROOT / "core")]
import livemap_feed as LF  # noqa: E402
import test_livemap_feed_1129 as T  # noqa: E402   (its temp-dir fixture: posts, timers, accounts, bridge db)

NOW, ISZ, ROSEI, iso = T.NOW, T.ISZ, T.ROSEI, T.iso


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.w("doctor.json", {"causes": [
            {"id": "cleared_one", "station": "pvr", "owner": "Elle", "label": "phone offline (cleared)", "cleared": True},
            {"id": "parked:rosie", "station": "pvr", "owner": "rosie", "label": "parked by the rosie", "n": 4},
            {"id": "pixel_read", "station": "pvr", "owner": "Elle", "label": "Pixel reads not back", "fix": "phone online", "n": 3,
             "oldest_h": 30, "first_seen": iso(NOW - timedelta(days=2))},
            {"id": "second_pvr", "station": "pvr", "owner": "rosie", "label": "a later cause on the same part", "n": 1},
            {"id": "parked:producer", "station": "made", "owner": "producer", "label": "parked by the producer, top up $1 needed",
             "fix": "read its note", "n": 46, "first_seen": iso(NOW - timedelta(days=17))}]})
        self.w("campaigns.json", {"campaigns": [
            {"id": "c1", "ofm_stage": "stage_a", "created": iso(NOW - timedelta(hours=3)), "strategy_cluster": {"id": "NC9"},
             "ofm_sample": {"reels": 0}, "test_design": {"reels": 6}, "end": None, "final_read_at": None},
            {"id": "c2", "ofm_stage": "stage_a", "created": iso(NOW - timedelta(days=2)), "strategy_cluster": {"id": "C2"},
             "ofm_sample": {"reels": 2}, "test_design": {"reels": 6}},
            {"id": "c3", "ofm_stage": "stage_a", "created": iso(NOW - timedelta(days=1)), "strategy_cluster": {"id": "C2"},
             "ofm_sample": {"reels": 1}, "test_design": {"reels": 6}},
            {"id": "old", "ofm_stage": "stage_a", "created": iso(NOW - timedelta(days=40)), "strategy_cluster": {"id": "C1"},
             "ofm_sample": {"reels": 0}},
            {"id": "read", "ofm_stage": "stage_a", "created": iso(NOW - timedelta(days=3)), "strategy_cluster": {"id": "C3"},
             "final_read_at": iso(NOW - timedelta(days=1))},
            {"id": "car", "ofm_stage": "stage_a", "evidence_domain": "carousel", "created": iso(NOW - timedelta(days=1)),
             "strategy_cluster": {"id": "CAR1"}, "ofm_sample": {"reels": 0}},
            {"id": "prod", "ofm_stage": "production", "created": iso(NOW - timedelta(days=1)), "strategy_cluster": {"id": "C5"}}]})
        self.w("slot_plan.json", {"models": {"M1": {"on": True, "at": iso(NOW - timedelta(hours=1))}, "M2": {"on": False}}})
        self.hand = {"post": {"in": 16, "out": 6}, "num": {"in": 6, "out": 0}}

    def macro(self, **kw):
        kw.setdefault("handovers", lambda _now: self.hand)
        return self.feed(**kw)["macro"]


class TestAccountsDoing(Base):
    def test_each_account_says_what_it_is_doing_now(self):
        a = {x["name"]: x["doing"] for x in self.feed(handovers=lambda _n: {})["accounts"]}
        self.assertEqual(a, {"isz.rose": "main", "rose.i": "test", "2_rosie": "lost"})


class TestDoctor(Base):
    def test_first_open_cause_per_part_in_doctor_order(self):
        d = self.macro()["doctor"]
        self.assertEqual(d["num"]["cause"], "Pixel reads not back")     # outside event beats a bot's parked note listed first; cleared skipped
        self.assertEqual(d["num"]["who"], "Elle")
        self.assertEqual(d["make"]["who"], "Producer")

    def test_upscale_failing_every_try_gives_checks_its_own_record(self):
        err = 'RuntimeError: wavespeed run failed: HTTP 400: {"code":400,"message":"Insufficient credits. Please top up (https://x)."}'
        self.w("rv_upscale.json", {"log": [{"at": iso(NOW - timedelta(hours=5)), "status": "upscaled", "rv_id": "a"}] +
                                          [{"at": iso(NOW - timedelta(hours=4 - i)), "status": "error", "rv_id": f"r{i}", "error": err} for i in range(3)]})
        c = self.macro()["doctor"]["chk"]
        self.assertIn("Insufficient credits", c["cause"])
        self.assertIn("3 Reels wait", c["what"])
        self.assertEqual(c["worked_until"][:13], (NOW - timedelta(hours=5)).isoformat()[:13])

    def test_upscale_working_gives_no_checks_record(self):
        self.assertNotIn("chk", self.macro()["doctor"])

    def test_broken_doctor_file_drops_only_the_cards(self):
        (self.st / "doctor.json").write_text("{nope")
        f = self.feed(handovers=lambda _n: self.hand)
        self.assertEqual(f["macro"]["doctor"], {})
        self.assertEqual(f["macro"]["handovers"]["num"], {"in": 6, "out": 0})    # the rest still works
        self.assertEqual(f["map"]["main"]["light"], "green")


class TestTests(Base):
    def test_open_stage_a_tests_one_bar_per_cluster(self):
        t = {x["name"]: x for x in self.macro()["tests"]}
        self.assertEqual(len(t), 2)                       # old (40 d), already read, carousel and production tests are not bars
        c2 = next(v for v in t.values() if v["accounts"] == 2)
        self.assertEqual((c2["have"], c2["need"], c2["accounts"]), (3, 6, 2))
        nc9 = next(v for v in t.values() if v["accounts"] == 1)
        self.assertEqual(nc9["state"], "waiting")         # 0 Reels in it yet

    def test_phone_silent_means_a_running_test_cannot_be_judged(self):
        self.w("pixel_reader_ingest.json", {"users": [{"last_read": iso(NOW - timedelta(days=18))}]})
        c2 = next(v for v in self.macro()["tests"] if v["accounts"] == 2)
        self.assertEqual(c2["state"], "no_read")


class TestSwitchesAndLocks(Base):
    def test_slot_plan_reads_the_switch(self):
        s = self.macro()["slot_plan"]
        self.assertTrue(s["M1"]["on"])
        self.assertFalse(s["M2"]["on"])

    def test_slot_plan_missing_file_is_off(self):
        (self.st / "slot_plan.json").unlink()
        self.assertEqual(self.macro()["slot_plan"], {})

    def test_milking_locked_with_three_chips_when_nothing_is_on_record(self):
        m = self.macro()["locks"]["milking"]
        self.assertFalse(m["open"])
        self.assertEqual(len(m["accounts"][0]["chips"]), 3)
        self.assertTrue(all(not c["ok"] for c in m["accounts"][0]["chips"]))


class TestPublicFile(Base):
    def test_no_money_on_the_public_file(self):
        txt = json.dumps(self.macro())
        self.assertNotIn("$", txt)
        self.assertIn("parked by the producer", txt)      # the cause stays, only the figure goes

    def test_handovers_pass_through_and_tests_never_read_live_records(self):
        self.assertEqual(self.macro()["handovers"]["num"], {"in": 6, "out": 0})
        f = LF.build(NOW, self.src())                      # no stub: a temp state dir never reads the live 7-day records
        self.assertEqual(f["macro"]["handovers"], {})


class TestHandoverCounts(unittest.TestCase):
    def test_posted_but_never_read_is_zero_out(self):
        raw = {"reel_posts": {"posts": [{"status": "published", "profile_id": "p", "published_at": iso(NOW - timedelta(days=1)), "at": iso(NOW - timedelta(days=2))},
                                        {"status": "published", "profile_id": "p", "published_at": iso(NOW - timedelta(days=9))}]},
               "phone_last": {"p": iso(NOW - timedelta(days=18))}}
        h = LF.handovers_from_raw(raw, NOW)
        self.assertEqual(h["post"], {"in": 1, "out": 1})
        self.assertEqual(h["num"], {"in": 1, "out": 0})

    def test_a_read_after_the_post_counts(self):
        raw = {"reel_posts": {"posts": [{"status": "published", "profile_id": "p", "published_at": iso(NOW - timedelta(days=1))}]},
               "phone_last": {"p": iso(NOW - timedelta(hours=2))}}
        self.assertEqual(LF.handovers_from_raw(raw, NOW)["num"], {"in": 1, "out": 1})


if __name__ == "__main__":
    unittest.main()
