"""stopalarm-1201: alarms for a machine that silently stops (core/stop_alarms.py, run hourly from core/stuck_watch.run).
 S1 err_words: a provider answer in plain words (JSON message + status, an empty answer, plain text)
 S2 failed posts: every failed row newer than the lookback raises ONE card naming the account and the error; older rows are
    history; the same row never raises twice, even when the card was deleted from the board
 S3 empty queue: a live account set up for posting with posting on and 0 Reels queued in the next 24 h raises one card a day;
    a Story does not count as a Reel; a paused account, Stop all, a broken switch file raise nothing
 S4 readings: Zernio journal / phone / US estimate; stopped = no good read for 6 h and the last try failed (or silence past
    6 h + its own read gap); one card per source per outage; the newest good read is remembered (the US record forgets it)
 S5 bio link: a missing or different bio link raises one card per account per change; the right link raises nothing
 S6 titles carry no codes; a dry run raises and writes nothing
 S7 stuck_watch.run calls the stop alarms on a real run and survives them failing
Tests use temp folders and injected inputs only; nothing here reads or writes live state."""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import stop_alarms as SA  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)   # 17:00 ICT


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeBoard:
    """auto_verdict._card twin: one card per key; forget() drops the cards (as if a person deleted them)."""
    def __init__(self):
        self.cards, self.calls = {}, []

    def __call__(self, kind, owner, title, details, tid, key, live, links_ok=True, notice=False):
        self.calls.append(key)
        if key in self.cards:
            return self.cards[key]
        self.cards[key] = {"id": f"task_{len(self.cards) + 1}", "owner": owner, "title": title, "details": details}
        return self.cards[key]

    def forget(self):
        self.cards = {}


PROFILES = [{"id": "p1", "label": "Model — @alpha.rose", "platform": "instagram"},
            {"id": "p2", "label": "Model — @beta.rose", "platform": "instagram"},
            {"id": "p3", "label": "IG19 gamma_rose", "platform": "instagram"}]


def quiet_inputs(now=NOW, **over):
    """Inputs where nothing is wrong at `now`: no failed post, a Reel queued on each posting account, fresh reads, right bio links."""
    inp = {
        "profiles": PROFILES,
        "live": [{"profile_id": "p1", "handle": "alpha.rose"}, {"profile_id": "p2", "handle": "beta.rose"}],
        "posting": [{"profile_id": "p1", "handle": "alpha.rose"}],
        "posts": [{"request_id": "q1", "profile_id": "p1", "status": "queued", "scheduled_for": iso(now + timedelta(hours=8))}],
        "switch": {"stopped": None, "paused": {}},
        "zernio_lines": [f"{(now - timedelta(minutes=20)).isoformat()} host python[1]: " + json.dumps({"reels_rows": 3, "errors": []})],
        "ingest": {"phone": {"seen": True}, "received_at": iso(now - timedelta(minutes=3)),
                   "runs": [{"at": iso(now - timedelta(hours=1)), "counts": {"read": 4}, "reels": 4}], "users": []},
        "metrics": {"days": {}},
        "insights": {"accounts": {"p1": {"basis": "account_engaged_audience_7d", "us_pct_est": 60.0, "at": iso(now - timedelta(hours=2))}}},
        "own": {"accounts": {"alpha.rose": {"profile_id": "p1", "snaps": [{"day": "2026-12-01", "at": iso(now), "link": "https://site.com/alpha/"}]}}},
        "pages": {"p1": [{"live": True, "addresses": ["site.com/alpha"]}]},
    }
    inp.update(over)
    return inp


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.p = [mock.patch.object(SA, "STATE", d), mock.patch.object(SA, "STORE", d / "stop_alarms.json"),
                  mock.patch.object(SA, "LOCK", d / ".stop_alarms.lock")]
        for x in self.p:
            x.start()
        self.board = FakeBoard()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def go(self, inp, now=NOW, dry=False):
        return SA.run(now=now, dry=dry, card=self.board, inputs=inp)

    def titles(self):
        return [c["title"] for c in self.board.cards.values()]


class S1Words(unittest.TestCase):
    def test_err_words(self):
        self.assertEqual(SA.err_words('ig_x: {"error":true,"message":"Account paused: payment required","status":402}'),
                         "Account paused: payment required (402)")
        self.assertEqual(SA.err_words("{}", "403"), "HTTP 403, no reason given")
        self.assertEqual(SA.err_words("HTTP Error 404: Not Found"), "HTTP Error 404: Not Found")


class S0Quiet(Base):
    def test_nothing_wrong_raises_nothing(self):
        r = self.go(quiet_inputs())
        self.assertEqual(self.board.cards, {}, r)
        self.assertEqual(r.get("errors"), [])


class S2FailedPosts(Base):
    def test_one_card_per_failed_row_never_twice(self):
        row = {"request_id": "autopost-C2-PROD-20261027-EC38-RV1", "ec_id": "C2-PROD-20261027-EC38", "rv_id": "C2-PROD-20261027-EC38-RV1",
               "profile_id": "p1", "status": "failed", "http": "403", "error": "{}", "at": iso(NOW - timedelta(days=3)),
               "scheduled_for": (NOW - timedelta(hours=10)).isoformat()}
        old = {**row, "request_id": "old-1", "at": iso(NOW - timedelta(days=20)), "scheduled_for": iso(NOW - timedelta(days=19))}
        inp = quiet_inputs(posts=quiet_inputs()["posts"] + [row, old])
        r = self.go(inp)
        self.assertEqual(len(self.board.cards), 1, r)
        c = list(self.board.cards.values())[0]
        self.assertIn("@alpha.rose", c["title"])
        self.assertIn("HTTP 403, no reason given", c["details"])
        self.assertEqual(c["owner"], "ceo")
        self.board.forget()                       # a person deleted the card: it must not come back
        self.go(inp, now=NOW + timedelta(hours=1))
        self.assertEqual(self.board.cards, {})

    def test_failed_at_uses_slot_when_past_else_request_time(self):
        p = {"at": iso(NOW - timedelta(days=3)), "scheduled_for": iso(NOW - timedelta(hours=10))}
        self.assertEqual(SA.failed_at(p, NOW), NOW - timedelta(hours=10))
        p = {"at": iso(NOW - timedelta(hours=1)), "scheduled_for": iso(NOW + timedelta(days=2))}
        self.assertEqual(SA.failed_at(p, NOW), NOW - timedelta(hours=1))


class S3EmptyQueue(Base):
    def test_story_is_not_a_reel_and_card_once_a_day(self):
        story = {"request_id": "v188-story-1", "profile_id": "p1", "status": "queued", "kind": "bonus", "content_type": "story",
                 "scheduled_for": iso(NOW + timedelta(hours=3))}
        self.go(quiet_inputs(posts=[story]))
        self.assertEqual(len(self.board.cards), 1)
        self.assertIn("No Reels queued", self.titles()[0])
        self.assertIn("@alpha.rose", self.titles()[0])
        t = NOW + timedelta(hours=1)                          # same ICT day: no second card
        self.go(quiet_inputs(t, posts=[story]), now=t)
        self.assertEqual(len(self.board.cards), 1)
        t = NOW + timedelta(hours=24)                         # next ICT day: a new card
        self.go(quiet_inputs(t, posts=[story]), now=t)
        self.assertEqual(len(self.board.cards), 2, self.titles())

    def test_reel_due_after_24h_does_not_count(self):
        later = {"request_id": "q2", "profile_id": "p1", "status": "scheduled", "scheduled_for": iso(NOW + timedelta(hours=30))}
        self.go(quiet_inputs(posts=[later]))
        self.assertEqual(len(self.board.cards), 1)

    def test_paused_stopped_broken_raise_nothing(self):
        for sw in ({"stopped": None, "paused": {"p1": {"by": "Elle"}}}, {"stopped": {"by": "Elle"}, "paused": {}},
                   {"stopped": None, "paused": {}, "broken": "is half-written"}):
            self.board.forget()
            self.go(quiet_inputs(posts=[], switch=sw))
            self.assertEqual(self.board.cards, {}, sw)

    def test_account_not_set_up_for_posting_raises_nothing(self):
        self.go(quiet_inputs(posts=[], posting=[]))
        self.assertEqual(self.board.cards, {})


def zline(t, errors, rows=0):
    return f"{t.isoformat()} host python[9]: " + json.dumps({"reels_rows": rows, "story_days": 0, "errors": errors})


E402 = 'p1: {"error":true,"message":"Account paused: payment required","status":402}'


class S4Readings(Base):
    def test_zernio_outage_one_card_with_error(self):
        lines = [zline(NOW - timedelta(hours=10), [], 5)] + [zline(NOW - timedelta(hours=h), [E402]) for h in (9, 5, 1)]
        inp = quiet_inputs(zernio_lines=lines)
        self.go(inp)
        self.assertEqual(len(self.board.cards), 1, self.titles())
        c = list(self.board.cards.values())[0]
        self.assertIn("Zernio", c["title"])
        self.assertIn("Account paused: payment required (402)", c["details"])
        self.assertIn("@alpha.rose", c["details"])
        self.board.forget()
        t = NOW + timedelta(hours=1)                          # same outage: never again, even with the card deleted
        self.go(quiet_inputs(t, zernio_lines=lines), now=t)
        self.assertEqual(self.board.cards, {})
        back = lines + [zline(NOW + timedelta(hours=2), [], 5)] + [zline(NOW + timedelta(hours=h), [E402]) for h in (3, 8)]
        t = NOW + timedelta(hours=9)                          # read again, stopped again: a new card
        self.go(quiet_inputs(t, zernio_lines=back), now=t)
        self.assertEqual(len(self.board.cards), 1, self.titles())

    def test_zernio_short_blip(self):
        lines = [zline(NOW - timedelta(hours=2), [], 5), zline(NOW - timedelta(hours=1), [E402])]
        self.go(quiet_inputs(zernio_lines=lines))
        self.assertEqual(self.board.cards, {})               # 2 h without a read: under the 6 h line

    def test_zernio_silence(self):
        self.go(quiet_inputs())                               # a good read now (remembered) ...
        t = NOW + timedelta(hours=7)
        self.go(quiet_inputs(t, zernio_lines=[]), now=t)      # ... then no run at all for 7 h: silence is not success
        self.assertEqual(len(self.board.cards), 1, self.titles())
        self.assertIn("no read run in the journal", list(self.board.cards.values())[0]["details"])

    def test_phone_offline_and_failed_runs(self):
        ing = {"phone": {"seen": False}, "phone_seen_at": "2026-11-28T13:31:32Z", "received_at": iso(NOW),
               "runs": [{"at": "2026-11-28T08:25:21+00:00", "counts": {"exit_country_unknown": 4}, "reels": 4}],
               "users": [{"account": "a", "last_read": "2026-11-11T21:46:53+00:00"}]}
        self.go(quiet_inputs(ingest=ing))
        self.assertEqual(len(self.board.cards), 1, self.titles())
        c = list(self.board.cards.values())[0]
        self.assertIn("phone", c["title"].lower())
        self.assertIn("not been seen since", c["details"])
        self.assertIn("exit country unknown", c["details"])

    def phone(self, h):
        return {"phone": {"seen": True}, "received_at": iso(NOW), "users": [],
                "runs": [{"at": iso(NOW - timedelta(hours=h)), "counts": {"read": 3}, "reels": 3}]}

    def test_phone_reading_on_its_own_pace_is_not_stopped(self):
        self.go(quiet_inputs(ingest=self.phone(20)))
        self.assertEqual(self.board.cards, {})               # last run read fine 20 h ago: within 6 h + its 24 h pace

    def test_phone_silent_past_its_pace(self):
        self.go(quiet_inputs(ingest=self.phone(31)))
        self.assertEqual(len(self.board.cards), 1)           # silent past 6 h + 24 h

    def test_us_estimate_memory_and_no_record(self):
        err = {"basis": "error", "why": '{"error":true,"message":"Account paused: payment required","status":402}'}
        self.go(quiet_inputs(insights={"accounts": {"p1": {**err, "at": iso(NOW - timedelta(hours=1))}}}))
        self.assertEqual(len(self.board.cards), 1)           # no good read on record at all: missing is missing
        self.assertIn("US estimate", self.titles()[0])
        self.assertIn("no good read on record", self.titles()[0])

    def test_us_estimate_remembers_last_good_read(self):
        good = {"p1": {"basis": "account_engaged_audience_7d", "us_pct_est": 55.0, "at": iso(NOW)}}
        self.go(quiet_inputs(insights={"accounts": good}))
        self.assertEqual(self.board.cards, {})
        bad = {"p1": {"basis": "error", "why": "Zernio command failed", "at": iso(NOW + timedelta(hours=6, minutes=5))}}
        t = NOW + timedelta(hours=7)
        self.go(quiet_inputs(t, insights={"accounts": bad}), now=t)
        self.assertEqual(len(self.board.cards), 1)           # the record forgot the good read; the memory did not
        c = list(self.board.cards.values())[0]
        self.assertIn("7 h", c["title"])
        self.assertIn("Zernio command failed", c["details"])

    def test_killed_run_then_trimmed_journal_makes_no_second_card(self):
        """Live fault, Dec 1 12:04: a run killed after its first cards saved no memory; the server journal was then trimmed past
        the last good read, so the next run judged 'no good read on record', made a new outage key and a second Zernio card."""
        lines = [zline(NOW - timedelta(hours=10), [], 5)] + [zline(NOW - timedelta(hours=h), [E402]) for h in (9, 5, 1)]
        us_bad = {"accounts": {"p1": {"basis": "error", "why": "Zernio command failed", "at": iso(NOW - timedelta(hours=1))}}}
        real = self.board

        def killed_on_second(*a, **k):
            if len(real.cards) >= 1:
                raise KeyboardInterrupt("session dropped")
            return real(*a, **k)
        with self.assertRaises(KeyboardInterrupt):
            SA.run(now=NOW, card=killed_on_second, inputs=quiet_inputs(zernio_lines=lines, insights=us_bad))
        self.assertEqual(len(real.cards), 1)
        mem = json.loads(SA.STORE.read_text())             # what it saw and the card it made were kept
        self.assertEqual(mem["ok_at"]["zernio"], iso(NOW - timedelta(hours=10)))
        self.assertEqual(len(mem["raised"]), 1)
        t = NOW + timedelta(hours=1)
        trimmed = [ln for ln in lines if "Account paused" in ln][-2:]   # the good read left the journal
        self.go(quiet_inputs(t, zernio_lines=trimmed, insights=us_bad), now=t)
        keys = sorted(real.cards)
        self.assertEqual(len([k for k in keys if k.startswith("reads-zernio")]), 1, keys)
        self.assertEqual(len(keys), 2, keys)                # + the US card the killed run never reached

    def test_same_outage_keeps_its_key_when_the_good_read_is_lost(self):
        lines = [zline(NOW - timedelta(hours=10), [], 5), zline(NOW - timedelta(hours=1), [E402])]
        self.go(quiet_inputs(zernio_lines=lines))
        mem = json.loads(SA.STORE.read_text())
        mem["ok_at"] = {}                                   # the memory of the good read is lost too
        SA.STORE.write_text(json.dumps(mem))
        self.board.forget()
        t = NOW + timedelta(hours=1)
        self.go(quiet_inputs(t, zernio_lines=[lines[-1]]), now=t)
        self.assertEqual(self.board.cards, {})              # still the same outage: no new card


class S5Bio(Base):
    def own(self, link, days=("2026-11-30", "2026-12-01")):
        return {"accounts": {"alpha.rose": {"profile_id": "p1", "snaps": [{"day": d, "at": iso(NOW), "link": link} for d in days]}}}

    def test_missing_link_one_card_per_change(self):
        self.go(quiet_inputs(own=self.own("")))
        self.assertEqual(len(self.board.cards), 1)
        c = list(self.board.cards.values())[0]
        self.assertIn("no link in her bio", c["title"])
        self.assertIn("site.com/alpha", c["details"])
        t = NOW + timedelta(days=1)
        self.go(quiet_inputs(t, own=self.own("")), now=t)
        self.assertEqual(len(self.board.cards), 1)           # same state: no second card
        t = NOW + timedelta(days=2)
        self.go(quiet_inputs(t, own=self.own("https://site.com/alpha")), now=t)
        self.assertEqual(len(self.board.cards), 1)
        t = NOW + timedelta(days=3)
        self.go(quiet_inputs(t, own=self.own("", days=("2026-12-03", "2026-12-04"))), now=t)
        self.assertEqual(len(self.board.cards), 2, self.titles())   # fixed, then broken again: a new card

    def test_different_link(self):
        self.go(quiet_inputs(own=self.own("linktr.ee/other")))
        self.assertEqual(len(self.board.cards), 1)
        self.assertIn("not her link page", self.titles()[0])

    def test_right_link_any_spelling(self):
        self.go(quiet_inputs(own=self.own("HTTPS://www.Site.com/alpha/")))
        self.assertEqual(self.board.cards, {})


class S6TitlesAndDry(Base):
    def test_no_codes_in_titles_and_dry_writes_nothing(self):
        row = {"request_id": "autopost-C2-PROD-20261027-EC38-RV1", "ec_id": "C2-PROD-20261027-EC38", "profile_id": "p3",
               "status": "failed", "http": "403", "error": "{}", "at": iso(NOW - timedelta(hours=5))}
        inp = quiet_inputs(posts=[row], zernio_lines=[], insights={"accounts": {}}, own={"accounts": {"alpha.rose": {"profile_id": "p1", "snaps": [{"day": "2026-12-01", "link": ""}]}}})
        r = self.go(inp, dry=True)
        self.assertEqual(self.board.calls, [])
        self.assertFalse(SA.STORE.exists())
        self.assertGreaterEqual(len(r["would_raise"]), 4, r)
        self.go(inp)
        for t in self.titles():
            self.assertNotRegex(t, r"\bp\d\b|camp_|EC\d|RV\d|C2-|ig_\d|IG\d", t)
        self.assertTrue(any("@gamma_rose" in t for t in self.titles()), self.titles())


class S7StuckWatchHook(unittest.TestCase):
    def test_run_calls_stop_alarms_and_survives_a_failure(self):
        import stuck_watch as SW
        tmp = tempfile.TemporaryDirectory()
        d = Path(tmp.name)
        now = datetime(2026, 12, 1, 22, 0, tzinfo=UTC)   # 05:00 ICT: before the day-plan hour, so plan_heal builds nothing
        scan = {"at": iso(now), "asks": [], "jobs": {}, "stages": {}, "posts_failed_24h": 0, "checks_failed": [], "unposted": [],
                "doctor": {"step": "none", "text": "", "n": 0}, "job_outcomes": {}, "funnel": {}}
        stub = types.SimpleNamespace(entries=lambda: {}, _paid=lambda ec: [], register=lambda *a, **k: None)
        patches = [mock.patch.object(SW, "STATE", d), mock.patch.object(SW, "STORE", d / "stuck_watch.json"),
                   mock.patch.object(SW, "DAILY", d / "stuck_daily.jsonl"), mock.patch.object(SW, "scan", lambda now: dict(scan)),
                   mock.patch.object(SW, "unposted_cards", lambda items: []), mock.patch.object(SW, "ladder_cards", lambda items: []),
                   mock.patch.object(SW, "hold_cards", lambda stale: []), mock.patch.object(SW, "plan_heal", lambda now: {}),
                   mock.patch.dict(sys.modules, {"remake_ok": stub})]
        try:
            for x in patches:
                x.start()
            seen = []
            with mock.patch.object(SA, "run", lambda now=None, **k: seen.append(now) or {"raised": ["k1"]}):
                s = SW.run(now=now)
            self.assertEqual(seen, [now])
            self.assertEqual(s["stop_alarms"], {"raised": ["k1"]})

            def boom(**k):
                raise RuntimeError("journal unreadable")
            with mock.patch.object(SA, "run", boom):
                s = SW.run(now=now)
            self.assertIn("journal unreadable", s["stop_alarms"]["error"])
            with mock.patch.object(SA, "run", lambda **k: self.fail("a dry run must not raise cards")):
                SW.run(now=now, dry=True)
        finally:
            for x in patches:
                x.stop()
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
