"""lights2-1202 SIM-5: the six faults the Dec 2 stress test found silent get a light (a Doctor display cause) and, where the money line
stops, ONE phone push per outage that never repeats. Each fault is injected on built inputs (temp state, fake sender); the real light
functions are used: stuck_watch.classify_asks for the bot stall, next_test.production_notes for falling views, phone_alerts' own
reconcile / push_step for the push. Nothing live is read or written; nothing is sent.
  S1 Gemini 503 storm: light + push; a few errors or payment 402s are not a storm
  S2 our own Gemini day cap: light, no push
  S3 one bot not answering 6 h: light; the Producer 24 h+: push; another bot 30 h: light only
  S4 Reel job time over its target (core/job_time, written from data): light, red past 2 h; too few jobs = not read; no push
  S5 Review backlog 5+: light at once, push only after it has been open REVIEW_PUSH_H
  S6 views under the baseline in 2 Production windows in a row: light + push
  S7 one push per outage, never a repeat; ONE "fixed" when it clears; a record not read keeps it open (never "fixed")
  S8 texts carry no codes and no money
Run: .venv/bin/python -m unittest tests.test_silent_faults_1202"""
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["SILENT_FAULTS_STATE_DIR"] = tempfile.mkdtemp(prefix="sim5-")
import silent_faults as SF  # noqa: E402
import phone_alerts as PA  # noqa: E402
import stuck_watch as SW  # noqa: E402
import next_test as NT  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
CODES = re.compile(r"\bp\d\b|camp_|EC\d|RV\d|C2-|ig_\d|IG\d|V-\d|\$")


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def ph(run=2):
    ws = [{"id": f"w{i}", "below_on": ["attention"] if i > 3 - run else []} for i in (1, 2, 3)]
    return {"groups": [{"key": "g-isz", "profile_id": "p9", "handle": "@scarlett.isz.rose", "cluster": "V-1", "windows": ws}]}


def faults(now=NOW, **over):
    """Every fault injected at once (each part can be replaced or cleared)."""
    gem = [{"at": iso(now - timedelta(minutes=20 + i)), "status": 503} for i in range(6)] + \
          [{"at": iso(now - timedelta(minutes=30 + i)), "status": 200} for i in range(4)]
    items = [{"key": "make:prod:1", "bot": "producer", "state": "woken", "woken_at": iso(now - timedelta(hours=25))},
             {"key": "read:1", "bot": "analyst", "state": "woken", "woken_at": iso(now - timedelta(hours=30))}]
    inp = {"gemini": gem, "gemcap": (5.02, 5.0), "asks": SW.classify_asks(items, now), "jobs": dict(JT_SLOW),
           "stages": {"production": {"waiting_person": 6}, "stage_a": {"waiting_person": 0}}, "notes": NT.production_notes(ph())}
    inp.update(over)
    return inp


JT_SLOW = {"ok": False, "median_min": 62.0, "target_min": 45.0, "n": 12, "days": 7, "slow": []}   # core/job_time.read's shape
CLEAN = {"gemini": [], "gemcap": (0.4, 5.0), "asks": [], "jobs": {"ok": True, "median_min": 40.0, "target_min": 45.0, "n": 30},
         "stages": {"production": {"waiting_person": 1}},
         "notes": []}


class Lights(unittest.TestCase):
    def test_s1_gemini_storm(self):
        o = SF.gemini_storm(faults()["gemini"], NOW)
        self.assertEqual(list(o), ["silent-gemini"])
        self.assertTrue(o["silent-gemini"]["push"])
        few = [{"at": iso(NOW - timedelta(minutes=5)), "status": 503}] * 3 + [{"at": iso(NOW), "status": 200}] * 10
        self.assertEqual(SF.gemini_storm(few, NOW), {})
        pay = [{"at": iso(NOW - timedelta(minutes=5)), "status": 402}] * 20
        self.assertEqual(SF.gemini_storm(pay, NOW), {}, "a payment stop belongs to paid_outages")
        old = [{"at": iso(NOW - timedelta(hours=5)), "status": 503}] * 20
        self.assertEqual(SF.gemini_storm(old, NOW), {})

    def test_s2_day_cap_light_no_push(self):
        o = SF.gemini_cap(5.02, 5.0, NOW)
        self.assertEqual(list(o), ["silent-gemcap"])
        self.assertFalse(o["silent-gemcap"]["push"])
        self.assertEqual(SF.gemini_cap(1.0, 5.0, NOW), {})

    def test_s3_one_stalled_bot_is_enough(self):
        items = [{"key": "make:1", "bot": "producer", "state": "woken", "woken_at": iso(NOW - timedelta(hours=7))}]
        asks = SW.classify_asks(items, NOW)
        self.assertEqual(SW.doctor({"asks": asks})["step"], "none", "the old line needed 5+ parked asks")
        o = SF.bot_stalls(asks, NOW)
        self.assertEqual(list(o), ["silent-stall-producer"])
        self.assertFalse(o["silent-stall-producer"]["push"], "6 h: a light; the buffer still covers posting")
        o = SF.bot_stalls(faults()["asks"], NOW)
        self.assertTrue(o["silent-stall-producer"]["push"], "the Producer 24 h+: pushed")
        self.assertFalse(o["silent-stall-analyst"]["push"], "not on the money line: light only")
        fresh = SW.classify_asks([{"key": "m", "bot": "producer", "state": "woken", "woken_at": iso(NOW - timedelta(hours=2))}], NOW)
        self.assertEqual(SF.bot_stalls(fresh, NOW), {})

    def test_s4_job_time(self):
        o = SF.job_time(JT_SLOW)["silent-jobtime"]
        self.assertFalse(o["red"])
        self.assertFalse(o["push"])
        self.assertTrue(SF.job_time({**JT_SLOW, "median_min": 130.0})["silent-jobtime"]["red"])
        self.assertEqual(SF.job_time({**JT_SLOW, "ok": True, "median_min": 40.0}), {})
        found, unread = SF.outages({**CLEAN, "jobs": {"ok": None, "why": "3 jobs: not read"}}, NOW)
        self.assertEqual(unread, ["silent-jobtime"], "too few jobs is not read, never fine")

    def test_s5_review_backlog(self):
        o = SF.review_backlog({"production": {"waiting_person": 6}})["silent-review"]
        self.assertTrue(o["push"])
        self.assertEqual(o["min_open_h"], SF.REVIEW_PUSH_H)
        self.assertEqual(SF.review_backlog({"production": {"waiting_person": 4}}), {})

    def test_s6_views_falling(self):
        o = SF.decay(NT.production_notes(ph(2)))
        self.assertEqual(len(o), 1)
        self.assertTrue(list(o.values())[0]["push"])
        self.assertEqual(SF.decay(NT.production_notes(ph(1))), {}, "one weak window is not a fall")

    def test_doctor_lights_are_display_causes(self):
        cs = SF.doctor_causes(faults(), NOW)
        self.assertEqual({c["id"].split("-")[0] for c in cs},
                         {"sim5_gemini", "sim5_gemcap", "sim5_stall", "sim5_jobtime", "sim5_review", "sim5_decay"})
        self.assertTrue(all(c["display"] for c in cs))
        cs = SF.doctor_causes({**CLEAN, "jobs": None}, NOW)
        self.assertEqual([c["id"] for c in cs], ["sim5_unread_jobtime"], "a record not read is named, never fine")

    def test_s8_no_codes_no_money(self):
        found, _ = SF.outages(faults(), NOW)
        for o in found.values():
            for t in (o["title"], o["body"], o["say"], o["clear"]):
                self.assertFalse(CODES.search(t), t)
                self.assertLessEqual(len(t), 180)


class Push(unittest.TestCase):
    def run_at(self, now, silent, led):
        sent = []
        found, ctx = PA.outages({}, {}, {"silent": silent}, now)
        led, res = PA.push_step(found, ctx, led, now, False, lambda t, b, tag=None: sent.append((t, b)) or 1)
        return led, res, sent

    def test_s7_one_push_per_outage_never_repeats(self):
        led = {}
        led, res, sent = self.run_at(NOW, faults(), led)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sorted(res["new"]), ["silent-decay-g-isz", "silent-gemini", "silent-stall-producer"])
        self.assertNotIn("silent-gemcap", res["open"])
        self.assertNotIn("silent-jobtime", res["open"])
        led, res, sent = self.run_at(NOW + timedelta(hours=1), faults(NOW + timedelta(hours=1)), led)
        self.assertEqual(sent, [], "never a repeat")
        led, res, sent = self.run_at(NOW + timedelta(hours=25), faults(NOW + timedelta(hours=25)), led)
        self.assertEqual(res["new"], ["silent-review"], "the backlog is pushed once it has been open a day")
        self.assertEqual(len(sent), 1)
        led, res, sent = self.run_at(NOW + timedelta(hours=26), {**faults(NOW + timedelta(hours=26)), "stages": None}, led)
        self.assertEqual(sent, [])
        self.assertIn("silent-review", res["open"], "not read = still open, never fixed")
        led, res, sent = self.run_at(NOW + timedelta(hours=27), CLEAN, led)
        self.assertEqual(sent, [], "a flap is not a fix: wait")
        led, res, sent = self.run_at(NOW + timedelta(hours=28), CLEAN, led)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sorted(res["fixed"]), ["silent-decay-g-isz", "silent-gemini", "silent-review", "silent-stall-producer"])
        led, res, sent = self.run_at(NOW + timedelta(hours=29), CLEAN, led)
        self.assertEqual(sent, [], "one fixed, never twice")

    def test_without_the_part_nothing_changes(self):
        found, ctx = PA.outages({}, {}, {}, NOW)
        self.assertFalse([k for k in found if k.startswith("silent-")])
        self.assertFalse([u for u in ctx["unknown"] if u.startswith("silent-")])


if __name__ == "__main__":
    unittest.main()
