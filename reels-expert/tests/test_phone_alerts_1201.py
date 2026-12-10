"""phonealert-1201: Vincent's phone hears when the machine stops (core/phone_alerts.py, called hourly by core/stop_alarms.run) and
gets a machine-health summary at 08:00 ICT.
 P1 nothing wrong -> no push; the sender only ever calls a local address and reads HoleAI's count of phones reached
 P2 ONE push per outage and ONE when it clears; never a repeat
 P3 a push no phone got (0 or no answer) is tried again next run; only a delivered push counts as told
 P4 at most LIMIT_DAY pushes an ICT day; the rest wait for the next day
 P5 several new outages in one run = ONE push, worst first, within HoleAI's 80 / 180 character limits
 P6 a source that cannot be read (stale or missing) never reads as "fixed"
 P7 each kind from its own record: posting (empty queue, newest try failed, pause, Stop all), paid (payment flag, WaveSpeed floor,
    Higgsfield credit), phone offline 6 h, Test stuck 48 h, pin, face lock, readings (stop_alarms keys; folded under their cause)
 P8 morning summary: plain lines, no codes, once a day from 08:00 ICT, parts within 180, money never saved, retried when no phone got it
 P9 stop_alarms.run: injected inputs never push without a push function; with one, the phone memory is saved and carried forward;
    a dry run pushes and writes nothing; before live_from nothing is sent
 P10 the timer path runs as a program (python -m core.phone_alerts)
Tests use temp folders and injected inputs only; nothing here reads or writes live state or sends a real message."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import phone_alerts as PA  # noqa: E402
import stop_alarms as SA  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)   # 17:00 ICT
CODES = r"\bp\d\b|camp_|EC\d|RV\d|C2-|ig_\d|IG\d"


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Sender:
    def __init__(self, phones=1):
        self.phones, self.calls = phones, []

    def __call__(self, title, body, tag=None):
        self.calls.append({"title": title, "body": body, "tag": tag})
        return self.phones


PROFILES = [{"id": "p1", "label": "Model — @alpha.rose", "platform": "instagram"},
            {"id": "p2", "label": "Model — @beta.rose", "platform": "instagram"}]


def inp_quiet(now=NOW, **over):
    d = {"profiles": PROFILES, "live": [{"profile_id": "p1", "handle": "alpha.rose"}, {"profile_id": "p2", "handle": "beta.rose"}],
         "posting": [{"profile_id": "p1", "handle": "alpha.rose"}],
         "posts": [{"request_id": "q1", "profile_id": "p1", "status": "queued", "scheduled_for": iso(now + timedelta(hours=3))}],
         "switch": {"stopped": None, "paused": {}}}
    d.update(over)
    return d


def parts_quiet(now=NOW, outage=None):
    return {"outage": outage or {}, "checked": {"reads": {s: {"last_good": iso(now - timedelta(hours=1)), "stopped": False}
                                                          for s in ("zernio", "phone", "us")}}}


def ex_quiet(now=NOW, **over):
    d = {"sensors": {"at": iso(now - timedelta(minutes=5)), "phone": {"offline": False, "seen_at": iso(now)},
                     "services": {"state": {}}, "pixel": {"due_reels": []}},
         "provider": {}, "health": {"checked_at": now.timestamp() - 60, "alerts": []}, "ref_lock": {}}
    d.update(over)
    return d


def offline(now, hours):
    seen = now - timedelta(hours=hours)
    return {"offline": True, "seen_at": iso(seen), "spell": {"key": f"phone-offline-{seen:%Y%m%dT%H%M}"}}


def sensors(now=NOW, **over):
    s = ex_quiet(now)["sensors"]
    s.update(over)
    return s


def step(led, now=NOW, inp=None, parts=None, ex=None, sender=None, dry=False):
    return PA.run_step(inp or inp_quiet(now), parts or parts_quiet(now), led, now, dry, sender or Sender(), extra=ex or ex_quiet(now))


class NoRealPush(unittest.TestCase):
    def setUp(self):
        self._p = mock.patch.object(PA, "push_devices", side_effect=AssertionError("a test must never send a real push"))
        self._p.start()

    def tearDown(self):
        self._p.stop()


class P1Quiet(NoRealPush):
    def test_nothing_wrong_sends_nothing(self):
        s = Sender()
        led, r = step({}, sender=s)
        self.assertEqual(s.calls, [])
        self.assertEqual(r["new"], [])
        self.assertEqual(led["open"], {})

    def test_sender_only_calls_a_local_address_and_reads_the_count(self):
        self._p.stop()
        try:
            calls = []

            class Resp:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self):
                    return b'{"sent": 2}'

            def fake_open(req, timeout=None):
                calls.append(req)
                return Resp()
            keys = {"HOLEAI_PUSH_URL": "http://127.0.0.1:8787/api/internal/marketing-push", "HOLEAI_PUSH_TOKEN": "x" * 30}
            with mock.patch("config_loader.key", side_effect=lambda k: keys.get(k, "")), \
                    mock.patch("urllib.request.urlopen", side_effect=fake_open):
                self.assertEqual(PA.push_devices("t" * 99, "b" * 400, "tag"), 2)
                body = json.loads(calls[0].data)
                self.assertEqual((len(body["title"]), len(body["body"])), (80, 180))
                self.assertEqual(calls[0].full_url, keys["HOLEAI_PUSH_URL"])
                keys["HOLEAI_PUSH_URL"] = "https://example.com/push"
                self.assertEqual(PA.push_devices("t", "b"), PA.NOT_SENT)
                self.assertEqual(len(calls), 1, "a non-local address is never called")
            keys["HOLEAI_PUSH_URL"] = "http://127.0.0.1:8787/api/internal/marketing-push"
            import socket
            import urllib.error
            for exc, want in ((urllib.error.URLError(ConnectionRefusedError(111, "refused")), PA.NOT_SENT),
                              (urllib.error.HTTPError(keys["HOLEAI_PUSH_URL"], 400, "bad", {}, None), PA.NOT_SENT),
                              (urllib.error.HTTPError(keys["HOLEAI_PUSH_URL"], 502, "bad gateway", {}, None), None),
                              (urllib.error.URLError(socket.timeout("timed out")), None), (TimeoutError("read"), None)):
                with mock.patch("config_loader.key", side_effect=lambda k: keys.get(k, "")), \
                        mock.patch("urllib.request.urlopen", side_effect=exc):
                    self.assertEqual(PA.push_devices("t", "b"), want, repr(exc))
        finally:
            self._p.start()


class P2Once(NoRealPush):
    def test_one_push_per_outage_and_one_when_it_clears(self):
        s = Sender()
        ex = ex_quiet(sensors=sensors(phone=offline(NOW, 7)))
        led, r = step({}, sender=s, ex=ex)
        self.assertEqual(len(s.calls), 1)
        self.assertIn("Insights phone offline", s.calls[0]["title"])
        for h in (1, 2, 3):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, phone=offline(NOW, 7 - h + h))))
        self.assertEqual(len(s.calls), 1, "the same outage never pushes twice")
        t = NOW + timedelta(hours=4)
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t))
        self.assertEqual(len(s.calls), 1, "one fine run is not a fix yet (a flap)")
        t = t + timedelta(hours=1)
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t))
        self.assertEqual(len(s.calls), 2)
        self.assertEqual(s.calls[1]["title"], "Fixed: The Insights phone is back online")
        for h in (1, 2):
            led, r = step(led, now=t + timedelta(hours=h), sender=s, ex=ex_quiet(t + timedelta(hours=h)))
        self.assertEqual(len(s.calls), 2)
        self.assertEqual(led["open"], {})

    def test_a_flap_or_a_second_run_minutes_later_is_no_fix(self):
        s = Sender()

        def ex_off(t):
            return ex_quiet(t, sensors=sensors(t, phone=offline(NOW, 7)))
        led, r = step({}, sender=s, ex=ex_off(NOW))
        t = NOW + timedelta(hours=1)
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t))            # fine for one run
        led, r = step(led, now=t + timedelta(hours=1), sender=s, ex=ex_off(t + timedelta(hours=1)))   # back
        self.assertEqual(len(s.calls), 1, "a flap: no 'fixed', no second alert")
        t = t + timedelta(hours=2)
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t))
        led, r = step(led, now=t + timedelta(minutes=5), sender=s, ex=ex_quiet(t + timedelta(minutes=5)))
        self.assertEqual(len(s.calls), 1, "a run by hand 5 minutes later is not 50 minutes gone")
        led, r = step(led, now=t + timedelta(hours=1), sender=s, ex=ex_quiet(t + timedelta(hours=1)))
        self.assertEqual(len(s.calls), 2)

    def test_a_readings_outage_is_never_told_twice(self):
        s = Sender()
        out = {"us": {"key": "reads-us-none", "ok_at": None, "at": iso(NOW)}}
        led, r = step({}, parts=parts_quiet(outage=out), sender=s)
        for h in (1, 2):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, parts=parts_quiet(t), sender=s, ex=ex_quiet(t))
        self.assertEqual([c["title"] for c in s.calls], ["Readings stopped: US estimate", "Fixed: The US estimate reads again"])
        for h in (3, 4):                       # the same key back (the same outage): no second alert
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, parts=parts_quiet(t, outage=out), sender=s, ex=ex_quiet(t))
        for h in (5, 6, 7):                    # and gone again: no second "fixed"
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, parts=parts_quiet(t), sender=s, ex=ex_quiet(t))
        self.assertEqual(len(s.calls), 2)


class P3Delivery(NoRealPush):
    def test_a_push_no_phone_got_is_sent_again(self):
        ex = ex_quiet(sensors=sensors(phone=offline(NOW, 7)))
        s = Sender(phones=0)
        led, r = step({}, sender=s, ex=ex)
        led, r = step(led, now=NOW + timedelta(hours=1), sender=s, ex=ex_quiet(NOW + timedelta(hours=1), sensors=sensors(NOW + timedelta(hours=1), phone=offline(NOW, 7))))
        self.assertEqual(len(s.calls), 2)
        s.phones = None
        led, r = step(led, now=NOW + timedelta(hours=2), sender=s, ex=ex_quiet(NOW + timedelta(hours=2), sensors=sensors(NOW + timedelta(hours=2), phone=offline(NOW, 7))))
        self.assertEqual(len(s.calls), 3)
        s.phones = 1
        for h in (3, 4):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, phone=offline(NOW, 7))))
        self.assertEqual(len(s.calls), 4, "delivered once, then quiet")
        self.assertTrue(all(o["alerted_at"] for o in led["open"].values()))

    def test_not_sent_is_tried_again_and_never_counted(self):
        s = Sender(phones=PA.NOT_SENT)
        led = {}
        for h in range(3):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, phone=offline(NOW, 7))))
        self.assertEqual(len(s.calls), 3)
        self.assertEqual(r["pushes_today"], 0)
        self.assertFalse(any(o.get("alerted_at") for o in led["open"].values()))

    def test_two_unanswered_tries_count_as_told_and_against_the_limit(self):
        s = Sender(phones=None)
        led = {}
        for h in range(4):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, phone=offline(NOW, 7))))
        self.assertEqual(len(s.calls), PA.NONE_TRIES)
        self.assertTrue(all(o.get("unconfirmed") for o in led["open"].values()))
        self.assertEqual(r["pushes_today"], PA.NONE_TRIES)
        self.assertEqual(len({c["tag"] for c in s.calls}), 1, "a retry replaces the earlier copy on the phone")


class P4Limit(NoRealPush):
    def test_at_most_six_pushes_an_ict_day(self):
        s = Sender()
        led, alerts = {}, []
        for i in range(8):
            t = NOW + timedelta(minutes=10 * i)
            alerts.append({"id": f"pin:core/f{i}.py", "level": "critical", "title": f"Connector pin broken: core/f{i}.py", "since": 100 + i})
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, health={"checked_at": t.timestamp(), "alerts": list(alerts)}))
        self.assertEqual(len(s.calls), PA.LIMIT_DAY)
        self.assertIn("held", r)
        t = NOW + timedelta(days=1)
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t, health={"checked_at": t.timestamp(), "alerts": list(alerts)}))
        self.assertEqual(len(s.calls), PA.LIMIT_DAY + 1)
        self.assertEqual(s.calls[-1]["title"], "2 new problems in the machine")


class P5Bundle(NoRealPush):
    def test_many_outages_one_push_worst_first(self):
        s = Sender()
        inp = inp_quiet(posts=[])
        due = [{"test_id": "camp_0015", "account": "alpha.rose", "published": iso(NOW - timedelta(hours=100)),
                "missing": ["US share", "profile visits"]}]
        sv = {"zernio": {"status": "down", "payment": True, "detail": "Account paused: payment required (402)",
                         "down_since": iso(NOW - timedelta(hours=3))}}
        alerts = [{"id": f"pin:core/file_number_{i}.py", "level": "critical", "title": "Connector pin broken", "since": i} for i in range(6)]
        ex = ex_quiet(sensors=sensors(services={"state": sv}, pixel={"due_reels": due}),
                      health={"checked_at": NOW.timestamp(), "alerts": alerts})
        led, r = step({}, inp=inp, sender=s, ex=ex)
        self.assertEqual(len(s.calls), 1)
        c = s.calls[0]
        self.assertEqual(c["title"], "9 new problems in the machine")
        self.assertTrue(c["body"].startswith("Posting stopped on @alpha.rose"), c["body"])
        self.assertLessEqual(len(c["body"]), 180)
        self.assertRegex(c["body"], r"\+\d+ more$")
        self.assertNotRegex(c["title"] + c["body"], CODES)

    def test_same_kind_named_once(self):
        a = [{"kind": "posting", "who": "@a", "say": "Posting stopped on @a"}, {"kind": "posting", "who": "@b", "say": "x"},
             {"kind": "paid", "who": "Zernio", "say": "y"}, {"kind": "paid", "who": "Gemini", "say": "z"},
             {"kind": "phone", "say": "Insights phone offline 3 days"}]
        title, body = PA.compose(a, [{"kind": "reads", "say": "Zernio views are read again"}])
        self.assertEqual(title, "5 new problems in the machine, 1 fixed")
        self.assertEqual(body, "Posting stopped on @a, @b · Paused for money: Zernio, Gemini · Insights phone offline 3 days"
                               " · Fixed: Zernio views are read again")

    def test_fit_keeps_order_and_counts_the_rest(self):
        self.assertEqual(PA.fit(["a" * 10, "b" * 10, "c" * 10], 35), "a" * 10 + " · " + "b" * 10 + " · +1 more")
        self.assertEqual(PA.fit(["a" * 10, "b" * 10, "c" * 10], 36), " · ".join(["a" * 10, "b" * 10, "c" * 10]))
        self.assertEqual(PA.fit(["a", "b"], 40), "a · b")


class P6Unreadable(NoRealPush):
    def test_records_newer_than_the_late_start_time_are_read(self):
        # measured Dec 1: stuck_watch started 17:10Z and reached this step at 17:32Z; sensors (17:30Z) and health (17:32Z) are newer
        start = NOW
        late = NOW + timedelta(minutes=22)
        sv = {"zernio": {"status": "down", "payment": True, "detail": "Account paused: payment required (402)"}}
        ex = ex_quiet(late, sensors=sensors(late, services={"state": sv}, phone=offline(NOW, 9)))
        ex["sensors"]["at"] = iso(late)
        found, ctx = PA.outages(inp_quiet(start), parts_quiet(start), ex, start)
        self.assertIn("paid-zernio", found)
        self.assertIn("phoneoff", found)
        self.assertFalse([u for u in ctx["unknown"] if u in ("phoneoff", "testwait-", "pin-", "paid-zernio")], ctx["unknown"])
        ex["sensors"]["at"] = iso(NOW + timedelta(hours=5))      # far ahead: a broken clock, not read
        self.assertIn("phoneoff", PA.outages(inp_quiet(start), parts_quiet(start), ex, start)[1]["unknown"])

    def test_a_stale_source_never_reads_as_fixed(self):
        s = Sender()
        led, r = step({}, sender=s, ex=ex_quiet(sensors=sensors(phone=offline(NOW, 8))))
        self.assertEqual(len(s.calls), 1)
        t = NOW + timedelta(hours=2)
        stale = sensors(t, phone={"offline": False})
        stale["at"] = iso(t - timedelta(hours=3))
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=stale))
        self.assertEqual(len(s.calls), 1, "stale sensors: no 'fixed'")
        self.assertIn("phoneoff", led["open"])
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=None))
        self.assertEqual(len(s.calls), 1, "missing sensors: no 'fixed'")
        led, r = step(led, now=t, sender=s, ex=ex_quiet(t))
        led, r = step(led, now=t + timedelta(hours=1), sender=s, ex=ex_quiet(t + timedelta(hours=1)))
        self.assertEqual(len(s.calls), 2)
        self.assertTrue(s.calls[1]["title"].startswith("Fixed:"))

    def test_posting_is_fixed_only_after_a_post(self):
        s = Sender()
        led, r = step({}, inp=inp_quiet(posts=[]), sender=s)
        for h in (1, 2):                       # queued again, nothing posted yet
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, inp=inp_quiet(t), sender=s, ex=ex_quiet(t))
        self.assertEqual(len(s.calls), 1, "a queue refilled is not proof: no 'Posting is back' before a post")
        pub = {"request_id": "p9", "profile_id": "p1", "status": "published", "published_at": iso(NOW + timedelta(hours=2, minutes=30))}
        for h in (3, 4):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, inp=inp_quiet(t, posts=inp_quiet(t)["posts"] + [pub]), sender=s, ex=ex_quiet(t))
        self.assertEqual(s.calls[-1]["title"], "Fixed: Posting is back on @alpha.rose")
        s2 = Sender()
        led, r = step({}, inp=inp_quiet(posts=[]), sender=s2)
        for h in (1, 2):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, inp=inp_quiet(t, posting=[]), sender=s2, ex=ex_quiet(t))
        self.assertEqual(len(s2.calls), 1, "the account left the posting list: ends quietly")
        self.assertEqual(led["open"], {})

    def test_switched_off_or_broken_never_reads_as_fixed(self):
        s = Sender()
        led, r = step({}, inp=inp_quiet(posts=[]), sender=s)
        self.assertEqual(s.calls[0]["title"], "Posting stopped on @alpha.rose")
        for h, inp in ((1, inp_quiet(posts=[], switch={"broken": True})), (2, inp_quiet(posts=[], live=None)),
                       (3, inp_quiet(posts=[], switch={"stopped": {"at": "x"}})), (4, inp_quiet(posts=[], switch={"stopped": {"at": "x"}}))):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, inp=inp, sender=s, ex=ex_quiet(t))
        self.assertEqual(len(s.calls), 1, "a broken switch, unreadable accounts or Stop all: no 'Posting is back'")
        sv = {"gemini": {"status": "down", "payment": True, "detail": "402"}}
        led, r = step({}, sender=s, ex=ex_quiet(sensors=sensors(services={"state": sv})))
        for h, row in ((1, {"status": "unknown"}), (2, {"status": "down", "payment": False}), (3, {"status": "off"}), (4, {"status": "off"})):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, services={"state": {"gemini": row}})))
        self.assertEqual([c["title"] for c in s.calls[1:]], ["Gemini paused: it needs payment or credit"],
                         "unknown or still down is not 'works again'; switched off ends quietly")


class P7Kinds(NoRealPush):
    def keys(self, inp=None, parts=None, ex=None, now=NOW):
        return PA.outages(inp or inp_quiet(now), parts or parts_quiet(now), ex or ex_quiet(now), now)[0]

    def test_posting(self):
        empty = inp_quiet(posts=[])
        self.assertEqual([o["kind"] for o in self.keys(inp=empty).values()], ["posting"])
        self.assertEqual(self.keys(inp=inp_quiet(posts=[], switch={"paused": {"p1": {}}})), {})
        self.assertEqual(self.keys(inp=inp_quiet(posts=[], switch={"stopped": {"at": "x"}})), {})
        fail = {"request_id": "f1", "profile_id": "p1", "status": "failed", "at": iso(NOW - timedelta(hours=2)),
                "error": 'x: {"message":"Account paused: payment required","status":402}'}
        posts = inp_quiet()["posts"] + [fail]
        o = list(self.keys(inp=inp_quiet(posts=posts)).values())
        self.assertEqual(len(o), 1)
        self.assertIn("its last Reel failed: Account paused: payment required (402)", o[0]["body"])
        later = {"request_id": "ok", "profile_id": "p1", "status": "published", "published_at": iso(NOW - timedelta(hours=1))}
        self.assertEqual(self.keys(inp=inp_quiet(posts=posts + [later])), {})
        story = dict(fail, content_type="story", request_id="s1")
        o = list(self.keys(inp=inp_quiet(posts=inp_quiet()["posts"] + [story])).values())
        self.assertIn("its last Story failed", o[0]["body"])
        old = dict(fail, at=iso(NOW - timedelta(days=9)))
        self.assertEqual(self.keys(inp=inp_quiet(posts=inp_quiet()["posts"] + [old])), {})
        self.assertEqual(PA.outages(inp_quiet(posts=None), parts_quiet(), ex_quiet(), NOW)[1]["unknown"][0], "posting-")

    def test_paid(self):
        sv = {"gemini": {"status": "down", "payment": True, "detail": "prepaid credit is out (402)"},
              "stacked": {"status": "down", "payment": False, "detail": "HTTP 500"},
              "zernio": {"status": "down", "payment": False, "detail": "HTTP 503"}}
        k = self.keys(ex=ex_quiet(sensors=sensors(services={"state": sv})))
        self.assertEqual(sorted(k), ["paid-gemini"])
        self.assertEqual(k["paid-gemini"]["title"], "Gemini paused: it needs payment or credit")
        prov = {"wavespeed": {"state": "under_floor", "why": "WaveSpeed $0.04 is under its $0.25 floor"},
                "higgsfield": {"state": "not_usable", "why": "no paid Higgsfield render in the last 48 h"}}
        self.assertEqual(sorted(self.keys(ex=ex_quiet(provider=prov))), ["paid-wavespeed"])
        prov["higgsfield"]["why"] = "a Higgsfield credits / balance failure at 2026-12-01 after the last paid render"
        self.assertEqual(sorted(self.keys(ex=ex_quiet(provider=prov))), ["paid-higgsfield", "paid-wavespeed"])
        sv2 = {"gemini_fallback": {"status": "down", "payment": True, "detail": "402"}}
        self.assertEqual(self.keys(ex=ex_quiet(sensors=sensors(services={"state": sv2})))["paid-gemini_fallback"]["say"],
                         "OpenRouter paused for money")

    def test_phone_seen_briefly_while_still_offline_is_no_fix(self):
        s = Sender()
        led, r = step({}, sender=s, ex=ex_quiet(sensors=sensors(phone=offline(NOW, 8))))
        for h in (1, 2, 3):
            t = NOW + timedelta(hours=h)
            led, r = step(led, now=t, sender=s, ex=ex_quiet(t, sensors=sensors(t, phone=offline(t, 1))))   # last seen 1 h ago
        self.assertEqual(len(s.calls), 1)
        self.assertIn("phoneoff", led["open"])

    def test_phone_six_hours(self):
        self.assertEqual(self.keys(ex=ex_quiet(sensors=sensors(phone=offline(NOW, 5)))), {})
        k = self.keys(ex=ex_quiet(sensors=sensors(phone=offline(NOW, 7))))
        self.assertEqual([o["kind"] for o in k.values()], ["phone"])

    def test_test_stuck_48h_past_its_read_window(self):
        def due(h, missing):
            return [{"test_id": "camp_0015", "account": "alpha.rose", "published": iso(NOW - timedelta(hours=h)), "missing": missing}]
        self.assertEqual(self.keys(ex=ex_quiet(sensors=sensors(pixel={"due_reels": due(80, ["US share"])}))), {})
        k = self.keys(ex=ex_quiet(sensors=sensors(pixel={"due_reels": due(100, ["US share"])})))
        self.assertEqual(list(k), ["testwait-camp_0015"])
        self.assertNotRegex(k["testwait-camp_0015"]["title"] + k["testwait-camp_0015"]["body"], CODES)
        o, complete = PA.test_outages(sensors(pixel={"due_reels": due(100, [])}), NOW)
        self.assertEqual((o, complete), ({}, {"camp_0015"}))

    def test_test_clears_only_with_its_numbers(self):
        s = Sender()
        d = [{"test_id": "camp_0015", "account": "alpha.rose", "published": iso(NOW - timedelta(hours=100)), "missing": ["US share"]}]
        led, r = step({}, sender=s, ex=ex_quiet(sensors=sensors(pixel={"due_reels": d})))
        led2, r = step(led, sender=s, ex=ex_quiet(sensors=sensors(pixel={"due_reels": []})))
        self.assertEqual(len(s.calls), 1, "left the list without its numbers: no 'fixed'")
        def done(t):
            return ex_quiet(t, sensors=sensors(t, pixel={"due_reels": [dict(d[0], missing=[])]}))
        led3, r = step(led, sender=s, ex=done(NOW))
        led3, r = step(led3, now=NOW + timedelta(hours=1), sender=s, ex=done(NOW + timedelta(hours=1)))
        self.assertEqual(s.calls[-1]["title"], "Fixed: The Test on @alpha.rose has all its numbers")

    def test_pin_and_face_lock(self):
        h = {"checked_at": NOW.timestamp(), "checks": {"pins": {"configs": 4, "unreadable": []}}, "alerts": [
            {"id": "pin:core/reel_post.py", "level": "critical", "title": "Connector pin broken: core/reel_post.py changed", "since": 5},
            {"id": "disk:root", "level": "warning", "title": "Server disk 90% full", "since": 5}]}
        k = self.keys(ex=ex_quiet(health=h))
        self.assertEqual([o["title"] for o in k.values()], ["Pinned file changed: reel_post.py"])
        blind = dict(h, alerts=h["alerts"] + [{"id": "pin:watch", "level": "warning", "title": "could not run", "since": 5}])
        self.assertIn("pin-", PA.outages(inp_quiet(), parts_quiet(), ex_quiet(health=blind), NOW)[1]["unknown"])
        f = self.keys(ex=ex_quiet(ref_lock={"outage": {"since": "2026-12-01T09:00:00Z", "raised": {}}}))
        self.assertEqual([o["kind"] for o in f.values()], ["facelock"])
        self.assertEqual(self.keys(ex=ex_quiet(ref_lock={"outage": None})), {})
        self.assertIn("facelock-", PA.outages(inp_quiet(), parts_quiet(), ex_quiet(ref_lock=None), NOW)[1]["unknown"])
        stale = dict(h, checked_at=NOW.timestamp() - 3600)
        self.assertIn("pin-", PA.outages(inp_quiet(), parts_quiet(), ex_quiet(health=stale), NOW)[1]["unknown"])

    def test_readings_use_stop_alarm_keys_and_fold_under_their_cause(self):
        out = {"us": {"key": "reads-us-none", "ok_at": None, "at": iso(NOW)},
               "zernio": {"key": "reads-zernio-x", "ok_at": iso(NOW - timedelta(hours=9)), "at": iso(NOW)},
               "phone": {"key": "reads-phone-y", "ok_at": iso(NOW - timedelta(days=20)), "at": iso(NOW)}}
        parts = parts_quiet(outage=out)
        k = self.keys(parts=parts)
        self.assertEqual(sorted(k), ["reads-phone-y", "reads-us-none", "reads-zernio-x"])
        self.assertFalse(any(o.get("fold") for o in k.values()))
        sv = {"zernio": {"status": "down", "payment": True, "detail": "Account paused: payment required (402)"}}
        s = Sender()
        led, r = step({}, parts=parts, sender=s, ex=ex_quiet(sensors=sensors(services={"state": sv}, phone=offline(NOW, 9))))
        self.assertEqual(sorted(r["new"]), ["paid-zernio", "phoneoff", "reads-us-none"])
        self.assertEqual(len(s.calls), 1)
        ok = {"zernio": {"status": "ok"}}
        t = NOW + timedelta(hours=1)
        led, r = step(led, now=t, parts=parts, sender=s, ex=ex_quiet(t, sensors=sensors(t, services={"state": ok}, phone=offline(NOW, 9))))
        self.assertEqual((r["new"], r["fixed"]), ([], []), "one good run: the readings still wait with their cause")
        t = NOW + timedelta(hours=2)
        led, r = step(led, now=t, parts=parts, sender=s, ex=ex_quiet(t, sensors=sensors(t, services={"state": ok}, phone=offline(NOW, 9))))
        self.assertEqual((r["new"], r["fixed"]), ([], ["paid-zernio"]), "fixed; its readings get one read gap to come back")
        t = NOW + timedelta(hours=9)
        led, r = step(led, now=t, parts=parts, sender=s, ex=ex_quiet(t, sensors=sensors(t, services={"state": ok}, phone=offline(NOW, 9))))
        self.assertEqual(r["new"], ["reads-zernio-x"], "Zernio paid again, still not reading past its gap: now it is told")


    def test_a_fold_holds_while_its_cause_is_not_read(self):
        out = {"zernio": {"key": "reads-zernio-x", "ok_at": iso(NOW - timedelta(hours=9)), "at": iso(NOW)}}
        sv = {"zernio": {"status": "down", "payment": True, "detail": "Account paused: payment required (402)"}}
        s = Sender()
        led, r = step({}, parts=parts_quiet(outage=out), sender=s, ex=ex_quiet(sensors=sensors(services={"state": sv})))
        self.assertEqual(r["new"], ["paid-zernio"])
        for h in (1, 2, 3):
            t = NOW + timedelta(hours=h)
            unread = sensors(t, services={"state": {"zernio": {"status": "unknown"}}})
            led, r = step(led, now=t, parts=parts_quiet(t, outage=out), sender=s, ex=ex_quiet(t, sensors=unread))
        self.assertEqual(len(s.calls), 1, "Zernio not read: still paused as far as we know, its readings stay folded")


class P8Summary(NoRealPush):
    D = {"cap": 4, "accounts": [{"label": "@alpha.rose", "posted": 2, "today": 1, "queued": 3},
                                {"label": "@beta.rose", "posted": 0, "today": 0, "queued": 0}],
         "reads": {"zernio": {"stopped": False, "last_good": iso(NOW)}, "phone": {"stopped": True, "last_good": "2026-11-11T21:46:53Z"},
                   "us": {"stopped": True, "last_good": None}},
         "tests": {"running": 4, "complete": 1, "waiting": 2, "missing": ["US share", "profile visits"]},
         "paid": {"paused": ["Gemini", "Zernio"], "unread": []}, "money": {"subs": 1, "net": 45.0},
         "waiting": {"n": 3, "first": "Top up WaveSpeed"},
         "alarm_age_h": 0.5}

    def test_lines(self):
        self.assertEqual(PA.summary_lines(self.D), [
            "Posted yesterday: @alpha.rose 2 of 4, @beta.rose 0 of 4",
            "Today so far: @alpha.rose 1 posted, 3 queued; @beta.rose 0 posted, 0 queued",
            "Stale readings: phone readings since Nov 12; US estimate, no good read on record; fresh: Zernio views",
            "Tests: 1 of 4 can be judged; 2 wait for US share, profile visits",
            "Paused for money: Gemini, Zernio",
            "Yesterday: 1 new subscriber, NET $45",
            "Waiting on you: 3 (first: Top up WaveSpeed)"])
        d = dict(self.D, money={"why": "not read since Nov 30, 07:00 ICT"}, paid={"paused": [], "unread": ["WaveSpeed"]}, alarm_age_h=5,
                 tests={"running": 0}, reads={"zernio": {"stopped": False}})
        lines = PA.summary_lines(d)
        self.assertIn("Money: not read since Nov 30, 07:00 ICT", lines)
        long = PA.summary_lines(dict(self.D, waiting={"n": 9, "first": "Top up WaveSpeed (1080p upscale) — $1 needed today please"}))
        self.assertEqual(long[-1], "Waiting on you: 9 (first: Top up WaveSpeed (1080p upscale)…)")
        self.assertIn("Paid services: none seen paused; not read: WaveSpeed", lines)
        self.assertIn("Readings: not readable: phone readings, US estimate; fresh: Zernio views", lines)
        fresh = {s: {"stopped": False} for s in ("zernio", "phone", "us")}
        self.assertIn("Readings: all fresh", PA.summary_lines(dict(self.D, reads=fresh)))
        self.assertIn("Tests: none running", lines)
        self.assertEqual(lines[-1], "The hourly alarm check last ran 5 h ago")
        for ln in lines:
            self.assertNotRegex(ln, CODES)

    def test_today_counts_what_posted_this_morning(self):
        at = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)          # 08:00 ICT; the US evening posts 05:15-10:45 ICT
        posts = [{"profile_id": "p1", "status": "published", "published_at": "2026-12-01T22:20:00Z"},   # 05:20 ICT today
                 {"profile_id": "p1", "status": "published", "published_at": "2026-11-30T23:20:00Z"},   # 06:20 ICT yesterday
                 {"profile_id": "p1", "status": "queued", "scheduled_for": "2026-12-02T02:45:00Z"},     # 09:45 ICT today
                 {"profile_id": "p1", "status": "published", "published_at": "2026-12-01T22:30:00Z", "content_type": "story"}]
        d = PA.summary_data(inp_quiet(at, posts=posts), parts_quiet(at), ex_quiet(at), {}, {"unknown": ()}, at)
        self.assertEqual(d["accounts"], [{"label": "@alpha.rose", "posted": 1, "today": 1, "queued": 1}])
        d = PA.summary_data(inp_quiet(at), parts_quiet(at), ex_quiet(at), {}, {"unknown": ("paid-zernio",)}, at,
                            opened={"paid-gemini": {"kind": "paid"}})
        self.assertEqual(d["paid"], {"paused": ["Gemini"], "unread": ["Zernio"]}, "still paused when last read: listed")

    def test_a_maybe_sent_part_is_tried_twice_at_most(self):
        s = Sender(phones=None)
        ex = ex_quiet(cap=4, tests_open=0, fans=None, month=None, waiting={"n": 0, "first": None})
        led = {}
        for m in (0, 60, 120, 180):
            at = datetime(2026, 12, 2, 1, 0, tzinfo=UTC) + timedelta(minutes=m)
            ex["sensors"]["at"] = iso(at)
            led, r = PA.summary_step(inp_quiet(at), parts_quiet(at), ex, {}, {}, led, at, False, s)
        self.assertEqual(len(s.calls), 2 * r["parts"])

    def test_chunks_within_180(self):
        lines = PA.summary_lines(self.D)
        parts = PA.chunks(lines)
        self.assertGreaterEqual(len(parts), 2)
        self.assertTrue(all(len(p) <= 180 for p in parts))
        self.assertEqual("\n".join(parts).split("\n"), lines)

    def test_money_from_yesterdays_ict_day_only(self):
        y0, y1 = PA._yesterday(datetime(2026, 12, 2, 1, 0, tzinfo=UTC))      # 08:00 ICT Dec 2 -> Dec 1 ICT
        fans = {"at": "2026-12-02T00:30:00Z", "days": {"2026-12-01": {"new_members": 2}, "2026-11-30": {"new_members": 5}}}
        month = {"read_at": "2026-12-02T00:30:00Z", "months": {"2026-12": {"transactions": [
            {"at": "2026-11-30T17:30:00Z", "net": 10}, {"at": "2026-12-01T16:59:00Z", "net": 5.5}, {"at": "2026-12-01T17:01:00Z", "net": 99}]}}}
        self.assertEqual(PA._money(fans, month, y0, y1), {"subs": 2, "net": 15.5})
        self.assertTrue(PA._money(dict(fans, at="2026-12-01T16:00:00Z"), month, y0, y1)["why"].startswith("not read since"))
        self.assertEqual(PA._money(None, month, y0, y1), {"why": "not readable"})

    def test_once_a_day_from_eight_and_money_never_saved(self):
        s = Sender()
        ex = ex_quiet(cap=4, tests_open=1, fans={"at": "2026-12-02T00:30:00Z", "days": {"2026-12-01": {"new_members": 2}}},
                      month={"read_at": "2026-12-02T00:30:00Z", "months": {"2026-12": {"transactions": [{"at": "2026-12-01T05:00:00Z", "net": 77}]}}},
                      waiting={"n": 0, "first": None})
        early = datetime(2026, 12, 2, 0, 30, tzinfo=UTC)   # 07:30 ICT
        led, r = PA.summary_step(inp_quiet(early), parts_quiet(early), ex, {}, {}, {}, early, False, s)
        self.assertEqual(s.calls, [])
        at8 = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)
        ex["sensors"]["at"] = iso(at8)
        led, r = PA.summary_step(inp_quiet(at8), parts_quiet(at8), ex, {}, {}, led, at8, False, s)
        self.assertGreaterEqual(len(s.calls), 2)
        self.assertTrue(s.calls[0]["title"].startswith("Machine health, Dec 2 (1 of "))
        self.assertIn("NET $77", "\n".join(c["body"] for c in s.calls))
        self.assertNotIn("77", json.dumps(led))
        n = len(s.calls)
        led, r = PA.summary_step(inp_quiet(at8), parts_quiet(at8), ex, {}, {}, led, at8 + timedelta(hours=1), False, s)
        self.assertEqual(len(s.calls), n, "once a day")
        s2 = Sender(phones=0)
        led2, r = PA.summary_step(inp_quiet(at8), parts_quiet(at8), ex, {}, {}, {}, at8, False, s2)
        s2.phones = 1
        led2, r = PA.summary_step(inp_quiet(at8), parts_quiet(at8), ex, {}, {}, led2, at8 + timedelta(hours=1), False, s2)
        self.assertEqual(len(s2.calls), 2 * r["parts"], "no phone got it: sent again")

    def test_a_summary_failure_keeps_the_alert_record_and_its_text(self):
        s = Sender()
        at = datetime(2026, 12, 2, 2, 10, tzinfo=UTC)
        ex = ex_quiet(at, sensors=sensors(at, phone=offline(at, 7)), cap=4, tests_open=0, waiting={"n": 0, "first": None},
                      fans={"at": iso(at), "days": {}}, month={"read_at": iso(at), "months": {}})
        errors = []
        with mock.patch.object(PA, "summary_lines", side_effect=ValueError("could not convert '$1,234'")):
            led, r = PA.run_step(inp_quiet(at), parts_quiet(at), {}, at, False, s, extra=ex, errors=errors)
        self.assertEqual(r["summary"], {"error": "ValueError"})
        self.assertNotIn("1,234", json.dumps([led, r, errors]))
        self.assertTrue(led["open"] and all(o["alerted_at"] for o in led["open"].values()), "the alert it just sent is kept")

    def test_hourly_step_sends_the_summary_when_due_and_strips_its_lines(self):
        s = Sender()
        at = datetime(2026, 12, 2, 2, 10, tzinfo=UTC)    # 09:10 ICT, no summary yet today
        ex = ex_quiet(at, cap=4, tests_open=0, fans=None, month=None, waiting={"n": 0, "first": None})
        led, r = PA.run_step(inp_quiet(at), parts_quiet(at), {}, at, False, s, extra=ex)
        self.assertTrue(r["summary"]["phones"])
        self.assertNotIn("lines", r["summary"])
        led, r = PA.run_step(inp_quiet(at), parts_quiet(at), led, at + timedelta(hours=1), False, s, extra=ex)
        self.assertIn("skipped", r["summary"])


class P9StopAlarmsRun(NoRealPush):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.p = [mock.patch.object(SA, "STATE", d), mock.patch.object(SA, "STORE", d / "stop_alarms.json"),
                  mock.patch.object(SA, "LOCK", d / ".stop_alarms.lock")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()
        super().tearDown()

    def inputs(self, now=NOW, **phone):
        lines = [f"{(now - timedelta(minutes=20)).isoformat()} host python[1]: " + json.dumps({"reels_rows": 3, "errors": []})]
        d = inp_quiet(now, posts=[], zernio_lines=lines,
                      ingest={"phone": {"seen": True}, "received_at": iso(now), "runs": [{"at": iso(now), "counts": {"read": 4}, "reels": 4}], "users": []},
                      metrics={"days": {}}, insights={"accounts": {"p1": {"basis": "x", "at": iso(now)}}},
                      own={"accounts": {}}, pages={})
        d["phone_extra"] = ex_quiet(now, **phone)
        return d

    def board(self, *a, **k):
        return {"id": "task_1"}

    def test_injected_inputs_never_push_without_a_push_function(self):
        r = SA.run(now=NOW, card=self.board, inputs=self.inputs())
        self.assertIn("skipped", r["phone"])

    def test_push_once_saved_and_carried_forward(self):
        s = Sender()
        r = SA.run(now=NOW, card=self.board, inputs=self.inputs(), push=s)
        self.assertEqual(len(s.calls), 1)
        self.assertEqual(s.calls[0]["title"], "Posting stopped on @alpha.rose")
        mem = json.loads(SA.STORE.read_text())
        self.assertTrue(all(o["alerted_at"] for o in mem["phone"]["open"].values()))
        r = SA.run(now=NOW + timedelta(hours=1), card=self.board, inputs=self.inputs(NOW + timedelta(hours=1)), push=s)
        self.assertEqual(len(s.calls), 1, "the next run remembers it was told")
        self.assertIn("open", json.loads(SA.STORE.read_text())["phone"])

    def test_saved_right_after_the_push(self):
        s = Sender()

        def killed(*a, **k):
            raise SystemExit("killed while making the first card")
        with self.assertRaises(SystemExit):
            SA.run(now=NOW, card=killed, inputs=self.inputs(), push=s)
        SA.run(now=NOW + timedelta(minutes=5), card=self.board, inputs=self.inputs(NOW + timedelta(minutes=5)), push=s)
        self.assertEqual(len(s.calls), 1, "told before the kill: not told again")

    def test_killed_between_summary_parts_sends_only_the_rest(self):
        at = datetime(2026, 12, 2, 2, 10, tzinfo=UTC)    # 09:10 ICT: the alert, then the summary in parts
        sent = []

        def dies_on_third(title, body, tag=None):
            if len(sent) == 2:
                raise SystemExit("killed between summary parts")
            sent.append(title)
            return 1
        extra = dict(cap=4, tests_open=0, waiting={"n": 0, "first": None}, fans=None, month=None)
        with self.assertRaises(SystemExit):
            SA.run(now=at, card=self.board, inputs=self.inputs(at, **extra), push=dies_on_third)
        mem = json.loads(SA.STORE.read_text())
        self.assertTrue(all(o["alerted_at"] for o in mem["phone"]["open"].values()))
        self.assertEqual(mem["phone"]["summary"]["ok"][:1], [True])
        s = Sender()
        SA.run(now=at + timedelta(minutes=5), card=self.board, inputs=self.inputs(at + timedelta(minutes=5), **extra), push=s)
        self.assertEqual([c["title"] for c in s.calls], [f"Machine health, Dec 2 (2 of {len(mem['phone']['summary']['ok'])})"])

    def test_one_card_when_his_phone_gets_no_alerts(self):
        cards = []

        def board(kind, owner, title, details, tid, key, live, links_ok=True):
            cards.append(key)
            return {"id": f"task_{len(cards)}"}
        s = Sender(phones=0)
        for h in range(9):
            t = NOW + timedelta(hours=h)
            SA.run(now=t, card=board, inputs=self.inputs(t), push=s)
        mine = [k for k in cards if k.startswith("phonealert-unreachable-")]
        self.assertEqual(len(mine), 1, cards)
        self.assertEqual(len(s.calls), 9, "still tried every hour")

    def test_a_test_folder_never_pushes_for_real(self):
        with mock.patch.object(SA, "live_inputs", lambda errors: self.inputs()):
            r = SA.run(now=NOW, card=self.board)
        self.assertIn("skipped", r["phone"])

    def test_dry_run_pushes_and_writes_nothing(self):
        s = Sender()
        r = SA.run(now=NOW, dry=True, card=self.board, inputs=self.inputs(), push=s)
        self.assertEqual(s.calls, [])
        self.assertTrue(r["phone"]["would_push"])
        self.assertFalse(SA.STORE.exists())

    def test_silent_until_live_from(self):
        SA.STORE.write_text(json.dumps({"on": True, "phone": {"live_from": iso(NOW + timedelta(hours=2))}}))
        s = Sender()
        r = SA.run(now=NOW, card=self.board, inputs=self.inputs(), push=s)
        self.assertEqual(s.calls, [])
        self.assertTrue(r["phone"]["would_push"])
        t = NOW + timedelta(hours=3)
        r = SA.run(now=t, card=self.board, inputs=self.inputs(t), push=s)
        self.assertEqual(len(s.calls), 1)

    def test_off_switch(self):
        SA.STORE.write_text(json.dumps({"on": True, "phone": {"on": False}}))
        s = Sender()
        r = SA.run(now=NOW, card=self.board, inputs=self.inputs(), push=s)
        self.assertEqual(s.calls, [])
        self.assertEqual(r["phone"], {"on": False})


class P10TimerPath(unittest.TestCase):
    def test_runs_as_a_program(self):
        root = os.path.abspath(os.path.join(HERE, ".."))
        cp = subprocess.run([sys.executable, "-m", "core.phone_alerts", "noop"], cwd=root, capture_output=True, text=True, timeout=120)
        self.assertEqual(cp.returncode, 0, cp.stderr[-800:])
        self.assertIn("phone_alerts (phonealert-1201)", cp.stdout)


if __name__ == "__main__":
    unittest.main()
