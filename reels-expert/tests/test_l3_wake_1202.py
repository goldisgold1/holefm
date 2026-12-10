"""lights3-1202 wake loop (finish list C-LH06 rest + bot drill Dec 2 BOT-2, BOT-5, BOT-6, BOT-7). Stubs and temp folders only.
  N1 (BOT-7)  a bot's answer is stored up to 1,000 characters (the connector's own limit), not cut at 200
  N2 (BOT-2)  "done" with a not-done clause past character 200: stored failed AND the matched clause is stored (last_ack.blocked_by)
              and named in why, so the reason is visible; the check runs on the stored text
  N3          blocked_clause() fires exactly when note_blocked() does (one rule, two readers)
  S1 (BOT-6)  a bot on the stop list (push_config.json stopped_bots) gets its candidates held with the stop words; others untouched
  H1 (BOT-5)  while R-LAUNCH-HOLD stands (production_autorelease on false AND batch_mode false, or the file unreadable) the
              Reel-making nudges (one-offs drain-producer-*, volume-*) are held; with production on they pass
  E1 (C-LH06) a skipped item 3+ days after its first skip is closed unfinished (cancelled, expired); under 3 days it stays
  E2          the first skip time is kept across later skips (a bot that keeps skipping still expires)
  E3          one owner line per owner (Vincent / Elle by push_config elle_agents) with the count per bot
  E4          an expired item still on its detector is never purged (so its one-off never comes back as a new wake)
  M1 (C-LH06) a Market item whose record closed (card saved with that fingerprint) is done when it leaves its list, even after a
              blocked answer; a record not closed keeps the old rule
Run: .venv/bin/python -m unittest tests.test_l3_wake_1202
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="l3wake-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

WD.STATE, WD.STORE, WD.LOCK = TMP, TMP / "wake_items.json", TMP / ".wake_items.lock"
WD.CONFIG = TMP / "wake_config.json"
WD.PUSH_CONFIG = TMP / "push_config.json"
WD.AUTORELEASE = TMP / "production_autorelease.json"
NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
CFG = WD.config()


def store(items, wakes=None):
    d = WD._empty()
    d["items"] = {i["id"]: i for i in items}
    d["wakes"] = wakes or {}
    WD.STORE.write_text(json.dumps(d))


def item(key, bot="producer", state="woken", **kw):
    it = {"id": WE.item_id(key), "key": key, "bot": bot, "event": "oneoff_task", "kind": "oneoff", "state": state,
          "woken_at": WD._iso(NOW - timedelta(hours=1)), "created_at": WD._iso(NOW - timedelta(hours=2)), "attempts": 1,
          "gone_means": "done", "wake_id": "W1"}
    it.update(kw)
    return it


class Notes(unittest.TestCase):
    def setUp(self):
        WD.PUSH_CONFIG.write_text("{}")

    def ack_one(self, note, state="done"):
        it = item("oneoff:n1")
        store([it], {"W1": {"bot": "producer", "item_ids": [it["id"]]}})
        WD.ack("W1", [it["id"]], state, "producer", note=note)
        return WD._read()["items"][it["id"]]

    def test_n1_long_answer_kept(self):
        note = "(1) producer (2) 00:23 UTC " + "x" * 600 + " END"
        self.assertEqual(self.ack_one(note)["last_ack"]["note"], note)

    def test_n1_capped_at_1000(self):
        self.assertEqual(len(self.ack_one("y" * 1500)["last_ack"]["note"]), WD.NOTE_KEEP)
        self.assertEqual(WD.NOTE_KEEP, 1000)

    def test_n2_clause_past_200_is_stored_and_named(self):
        note = "(1) producer (2) 2026-12-02 00:23 UTC (3) the rule words " + "z" * 170 + ". Blocked: Higgsfield key missing"
        it = self.ack_one(note)
        self.assertEqual(it["state"], "failed")
        self.assertIn("Blocked: Higgsfield key missing", it["last_ack"]["note"])
        self.assertEqual(it["last_ack"]["blocked_by"], "Blocked: Higgsfield key missing")
        self.assertIn("Blocked: Higgsfield key missing", it["why"])

    def test_n2_plain_done_has_no_clause(self):
        it = self.ack_one("Drafted job-1 and spawned its worker")
        self.assertEqual(it["state"], "done")
        self.assertNotIn("blocked_by", it["last_ack"])

    def test_n3_clause_matches_check(self):
        for s in ("Blocked: x", "Not done, no Reel started", "Nothing was made today", "No job drafted", "it is BLOCKED here",
                  "Unblocked and posted", "the post that was blocked is live", "Done: made 3 Reels", "", None):
            self.assertEqual(WD.blocked_clause(s) is not None, WD.note_blocked(s), s)


class Skipped(unittest.TestCase):
    def setUp(self):
        WD.PUSH_CONFIG.write_text(json.dumps({"elle_agents": ["rosie", "image_producer", "growth"]}))

    def test_e2_first_skip_kept(self):
        it = item("oneoff:s1")
        store([it], {"W1": {"bot": "producer", "item_ids": [it["id"]]}})
        WD.ack("W1", [it["id"]], "skipped", "producer", note="no room")
        first = WD._read()["items"][it["id"]]["first_skip_at"]
        d = WD._read()
        d["items"][it["id"]]["state"] = "woken"
        WD.STORE.write_text(json.dumps(d))
        WD.ack("W1", [it["id"]], "skipped", "producer", note="still no room")
        self.assertEqual(WD._read()["items"][it["id"]]["first_skip_at"], first)

    def test_e1_expire_after_3_days(self):
        old = item("oneoff:old", state="skipped", first_skip_at=WD._iso(NOW - timedelta(days=3, minutes=1)))
        new = item("oneoff:new", state="skipped", first_skip_at=WD._iso(NOW - timedelta(days=2)))
        nofirst = item("oneoff:nofirst", state="skipped", last_ack={"at": WD._iso(NOW - timedelta(days=4)), "state": "skipped", "note": ""})
        d = {"items": {i["id"]: i for i in (old, new, nofirst)}}
        rep = WD.expire_skipped(d, NOW)
        self.assertEqual(d["items"][old["id"]]["state"], "cancelled")
        self.assertTrue(d["items"][old["id"]]["expired"])
        self.assertIn("not done", d["items"][old["id"]]["why"])
        self.assertEqual(d["items"][new["id"]]["state"], "skipped")
        self.assertEqual(d["items"][nofirst["id"]]["state"], "cancelled")
        self.assertEqual(rep["expired"], 2)

    def test_e3_owner_lines(self):
        rows = [item(f"oneoff:p{i}", state="skipped", first_skip_at=WD._iso(NOW - timedelta(days=5))) for i in range(3)]
        rows.append(item("oneoff:r1", bot="rosie", state="skipped", first_skip_at=WD._iso(NOW - timedelta(days=4))))
        rows.append(item("oneoff:a1", bot="analyst", state="skipped", first_skip_at=WD._iso(NOW - timedelta(days=4))))
        d = {"items": {i["id"]: i for i in rows}}
        WD.expire_skipped(d, NOW)
        lines = {x["owner"]: x for x in WD.expired_lines(d, NOW)}
        self.assertEqual(set(lines), {"Vincent", "Elle"})
        self.assertEqual(lines["Vincent"]["n"], 4)
        self.assertEqual(lines["Vincent"]["bots"], {"Producer": 3, "Analyst": 1})
        self.assertEqual(lines["Elle"]["n"], 1)
        self.assertIn("Rosie 1", lines["Elle"]["text"])

    def test_e4_expired_on_detector_not_purged(self):
        it = item("oneoff:keep", state="cancelled", expired=True, cancelled_at=WD._iso(NOW - timedelta(days=20)))
        gone = item("oneoff:gone", state="cancelled", expired=True, cancelled_at=WD._iso(NOW - timedelta(days=20)))
        d = {"items": {it["id"]: it, gone["id"]: gone}, "episodes": {}}
        cands = [{"key": "oneoff:keep", "bot": "producer", "event": "oneoff_task", "kind": "oneoff"}]
        WD.reconcile(d, cands, NOW, CFG)
        self.assertIn(it["id"], d["items"])
        self.assertEqual(d["items"][it["id"]]["state"], "cancelled")
        self.assertNotIn(gone["id"], d["items"])


class Holds(unittest.TestCase):
    def test_s1_stopped_bot_held(self):
        WD.PUSH_CONFIG.write_text(json.dumps({"stopped_bots": {"growth": {"by": "Vincent", "words": "stop the growth bot"}}}))
        cands = [{"key": "g1", "bot": "growth", "event": "growth_funnel_check"}, {"key": "a1", "bot": "analyst", "event": "x"},
                 {"error": "boom", "event": "y"}]
        out = WD.hold_rules(cands)
        self.assertIn("stopped", out[0]["held"])
        self.assertIn("stop the growth bot", out[0]["held"])
        self.assertNotIn("held", out[1])
        self.assertNotIn("held", out[2])

    def test_h1_launch_hold(self):
        WD.PUSH_CONFIG.write_text("{}")
        WD.AUTORELEASE.write_text(json.dumps({"on": False, "batch_mode": False}))
        cands = [{"key": "oneoff:drain-producer-2026-12-02-r1", "bot": "producer", "event": "oneoff_task"},
                 {"key": "oneoff:volume-2026-12-02-camp_0017-producer", "bot": "producer", "event": "oneoff_task"},
                 {"key": "oneoff:other-task", "bot": "producer", "event": "oneoff_task"},
                 {"key": "oneoff:volume-2026-12-02-camp_0017-coder", "bot": "coder", "event": "oneoff_task"}]
        out = WD.hold_rules([dict(c) for c in cands])
        self.assertNotIn("R-LAUNCH-HOLD", out[3].get("held", ""))   # only the Producer's Reel-making nudges (codefaults-1203: the Coder's
        self.assertEqual(out[3]["held"], WD.CODE_TO_CLAUDE)                # wakes are held for Claude's list instead)
        self.assertIn("R-LAUNCH-HOLD", out[0]["held"])
        self.assertIn("R-LAUNCH-HOLD", out[1]["held"])
        self.assertNotIn("held", out[2])
        WD.AUTORELEASE.write_text(json.dumps({"on": True, "batch_mode": False}))
        self.assertIsNone(WD.launch_hold())
        self.assertNotIn("held", WD.hold_rules([dict(c) for c in cands])[0])
        WD.AUTORELEASE.write_text("not json")
        self.assertIsNotNone(WD.launch_hold())


class Market(unittest.TestCase):
    def setUp(self):
        WD.PUSH_CONFIG.write_text("{}")
        self.cards = {"abby": {"fingerprint": "f1", "v": 2}}
        WD._market_view = lambda: {"cards": self.cards, "memos": {"2026-W48": {}}, "options": {}}

    def run_off(self, it):
        d = {"items": {it["id"]: it}, "episodes": {}}
        WD.reconcile(d, [], NOW, CFG)
        return d["items"][it["id"]]

    def blocked(self, key):
        return item(key, bot="market", event="market_competitor", kind="routine", state="failed",
                    blocked_at=WD._iso(NOW - timedelta(days=1)),
                    last_ack={"at": WD._iso(NOW - timedelta(days=1)), "state": "failed", "note": "Blocked: write guard"})

    def test_m1_record_closed_is_done(self):
        it = self.run_off(self.blocked("market:card:abby:f1"))
        self.assertEqual(it["state"], "done")
        self.assertIn("record closed", it["why"])

    def test_m1_memo_closed_is_done(self):
        it = self.run_off(item("market:memo:2026-W48", bot="market", event="market_memo", kind="routine"))
        self.assertEqual(it["state"], "done")

    def test_m1_record_open_keeps_old_rule(self):
        it = self.run_off(self.blocked("market:card:abby:f2"))
        self.assertEqual(it["state"], "failed")
        self.assertNotIn("record closed", str(it.get("why")))


if __name__ == "__main__":
    unittest.main()
