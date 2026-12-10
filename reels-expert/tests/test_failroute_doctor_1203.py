"""failroute-1203 parts 2 + 3 (Vincent Dec 3: a stuck item goes to the bot that owns it; only a red number goes on to the COS; only a
decision goes on to Vincent. The Supervisor routes and chases; it decides nothing).

Part 2: a bot's own "failed" / "skipped" answer reaches an owner as ONE Doctor cause per (cause, owner): code faults the bot names ->
"code" (a Fix-with-Claude card, the existing path); a job sent malformed -> the station that made it (all measured makers are code);
the phone -> joins the existing Pixel cause with no new alarm; never back to the bot that said it cannot (one step up: the COS, on its
one card a day); a stopped bot's answers are not routed.
Part 3: the done-without-a-yes count only counts items closed while wake_done_needs_yes was off; with the switch on it clears.
Temp files only. Run: .venv/bin/python -m unittest tests.test_failroute_doctor_1203"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="failroute-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as DR  # noqa: E402

NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)
LIVE = Path(__file__).resolve().parent.parent / "state"


def iso(h):
    return (NOW - timedelta(hours=h)).isoformat()


def ans(iid, bot, note, state="failed", h=3, **kw):
    return {"id": iid, "key": kw.pop("key", f"oneoff:x-{iid}"), "bot": bot, "event": "oneoff_task", "state": state, "woken_at": iso(h + 1),
            "last_ack": {"at": iso(h), "state": state, "note": note}, **kw}


def wi(*rows):
    return {"items": {r["id"]: r for r in rows}}


def fns(log):
    return {"now": NOW, "wake": lambda key, bot, ref, note: log.append(("wake", bot, key)),
            "card": lambda owner, title, body, key: log.append(("card", owner, title))}


class AnswerCauses(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(DR.STATE.resolve(), LIVE.resolve())

    def causes(self, *rows, stopped=()):
        return DR.answer_causes(wi(*rows), NOW, stopped)

    def test_code_faults_are_one_code_cause_per_kind(self):
        cs, summ = self.causes(ans("1", "analyst", "Not saved: marketing_reel_analysis_save write guard refused the write"),
                               ans("2", "market", "Blocked: holefm server write guard refuses writes (Errno 1, Operation not permitted)"),
                               ans("3", "analyst", "codebook:second:cluster:carousel:bikini_angles has no pack or cluster list", "skipped"),
                               ans("4", "analyst", "Two cards match EC14: the id is ambiguous"))
        by = {c["id"]: c for c in cs}
        self.assertEqual(by["answer_write_guard"]["owner"], "code")
        self.assertEqual(by["answer_write_guard"]["n"], 2)                  # one cause, not one per item
        self.assertEqual(sorted(by["answer_write_guard"]["holders"]), ["analyst", "market"])
        self.assertEqual(by["answer_missing_list"]["owner"], "code")
        self.assertEqual(by["answer_ambiguous_id"]["owner"], "code")
        self.assertFalse(any(c.get("display") for c in cs))
        self.assertEqual(summ["n"], 4)

    def test_a_job_sent_malformed_goes_to_the_station_that_made_it(self):
        cs, _ = self.causes(ans("1", "story_maker", "Skipped: the item note only says 'Doctor: 3 parked' and points to no file",
                                "skipped", key="oneoff:doctor-parked:story_maker-M1-2026-12-03"),
                            ans("2", "analyst", "Blocked: no EC id and no media link for NEW-RV1", key="oneoff:postgate-NEW-RV1-read-e2"))
        self.assertEqual([(c["id"], c["owner"], c["n"]) for c in cs], [("answer_bad_job", "code", 2)])
        self.assertIn("Doctor", cs[0]["sample"])
        self.assertIn("post gate", cs[0]["sample"])

    def test_real_notes_seen_dec_3(self):
        cs, _ = self.causes(ans("1", "analyst", "NEW-RV1 is not unique (EC-DRAFT-C0D65E7DFC, EC-DRAFT-4A09A309B1 and others share it)"),
                            ans("2", "analyst", "No read saved. Re-send with the EC id and a link to the finished Reel."),
                            ans("3", "publisher", "EC14, EC21 have no source caption (R-CAPTION). Need Vincent: supply captions. Nothing posted."))
        self.assertEqual(sorted((c["id"], c["owner"]) for c in cs),
                         [("answer_ambiguous_id", "code"), ("answer_bad_job", "code"), ("answer_needs_vincent", "Vincent")])

    def test_the_phone_joins_the_pixel_cause_and_raises_no_new_alarm(self):
        rows = (ans("1", "chief", "Not read: Pixel offline (device null at 07:54 ICT)", "skipped"),
                ans("2", "coder", "pixel-job status: device null. Phone not connected."))
        cs, summ = self.causes(*rows)
        self.assertEqual(cs, [])
        self.assertEqual(summ["phone"], 2)
        pixel = {"id": "pixel_read", "model": "M1", "owner": "Elle", "n": 4, "refs": [], "holders": [], "oldest_h": 5}
        out = DR.merge_answers([dict(pixel)], cs, summ)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["n"], 4)                                    # same size: its HUD text stays quiet
        self.assertEqual(out[0]["answer_skips"], 2)
        self.assertEqual(DR.merge_answers([], cs, summ), [])                 # no Pixel cause today: none is made

    def test_a_known_cause_merges_into_the_existing_line(self):
        cs, summ = self.causes(ans("1", "producer", "Blocked: 14 cards carry no task id, so no job can start"))
        self.assertEqual([(c["id"], c["owner"]) for c in cs], [("no_task_id", "strategist")])
        cur = {"id": "no_task_id", "model": "M1", "owner": "strategist", "n": 3, "refs": ["a"], "holders": ["producer"], "oldest_h": 9}
        out = DR.merge_answers([cur], cs, summ)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["n"], 4)

    def test_never_back_to_the_bot_that_said_it_cannot(self):
        cs, _ = self.causes(ans("1", "analyst", "No read saved: the reader timed out twice"),   # post_gate_read is the Analyst's own
                            ans("2", "producer", "Could not finish, see my lesson file"))
        for c in cs:
            self.assertNotIn(c["owner"], ("analyst", "producer"), c["id"])
            self.assertEqual(c["owner"], "chief")
            self.assertTrue(c.get("cos_digest"))

    def test_the_cos_own_skip_is_shown_not_sent_back(self):
        cs, _ = self.causes(ans("1", "chief", "Dec 1 11:05 ICT: no new action. Vincent already has the asks", "skipped"))
        self.assertEqual(len(cs), 1)
        self.assertTrue(cs[0]["display"])

    def test_launch_hold_answers_are_shown_only(self):
        cs, _ = self.causes(ans("1", "producer", "Blocked by R-LAUNCH-HOLD: no bot starts a render; source_pack M1 parked"))
        self.assertEqual([(c["id"], c["owner"], c["display"]) for c in cs], [("answer_launch_hold", "Vincent", True)])
        self.assertEqual(DR.texts_for("Vincent", cs, NOW), [])

    def test_what_is_not_counted(self):
        cs, summ = self.causes(ans("1", "growth", "Growth is stopped (Vincent, Nov 8)", "skipped"),          # stopped bot
                               ans("2", "analyst", "write guard refused", h=8 * 24),                           # older than 7 days
                               ans("3", "analyst", "write guard refused", cause="ack_timeout"),                # its own cause already
                               {**ans("4", "analyst", "write guard refused"), "state": "done"},                # closed
                               {**ans("5", "analyst", "write guard refused"), "last_ack": {"at": iso(2), "state": "acked"}},
                               stopped=("growth",))
        self.assertEqual(cs, [])
        self.assertEqual((summ["n"], summ["stopped"]), (0, 1))


class AnswerRoute(unittest.TestCase):
    def test_code_cause_is_claudes_list_no_card_no_wake(self):
        # codefaults-1203 (Vincent Dec 3: "code faults go to u not the coder bot"): was one Fix-with-Claude card on his list
        cs, _ = DR.answer_causes(wi(ans("1", "market", "write guard refuses writes")), NOW, ())
        DR.stamp_due(cs, {}, NOW)
        log, sent = [], {}
        DR.route(cs, {}, sent, fns(log))
        self.assertEqual(log, [])
        self.assertEqual([r["key"] for r in DR.claude_rows(cs, {})], ["code:answer_write_guard|M1"])

    def test_a_bot_owned_cause_wakes_its_owner_once(self):
        cs, _ = DR.answer_causes(wi(ans("1", "producer", "Blocked: cards have no task id")), NOW, ())
        DR.stamp_due(cs, {}, NOW)
        log = []
        DR.route(cs, {}, {}, fns(log))
        self.assertEqual([x[:2] for x in log], [("wake", "strategist")])

    def test_the_cos_gets_one_card_a_day_never_one_per_cause(self):
        cs, _ = DR.answer_causes(wi(ans("1", "producer", "Could not finish, see my lesson file"),
                                    ans("2", "publisher", "Not posted. Something odd on the account"),
                                    ans("3", "analyst", "No read saved: the reader timed out twice")), NOW, ())
        other = {"id": "wake_cap", "station": "plan", "owner": "chief", "recheck": None, "model": "M1", "n": 1, "oldest_h": 1,
                 "label": "bots hit their daily wake cap", "fix": "raise or keep", "refs": [], "sample": "", "holders": []}
        allc = [other] + cs
        DR.stamp_due(allc, {}, NOW)
        log, sent = [], {}
        DR.route(allc, {}, sent, fns(log))
        DR.route(allc, {}, sent, fns(log))
        chief = [x for x in log if x[0] == "card" and x[1] == "chief"]
        answer_cards = [x for x in chief if "answer" in x[2].lower() or "Overdue" in x[2]]
        self.assertEqual(len(answer_cards), 1, chief)                       # the one daily COS card carries the answers
        self.assertFalse(any(x[0] == "wake" for x in log))


class NoYesSwitch(unittest.TestCase):
    def tearDown(self):
        Path(os.environ["FACTORY_SETTINGS"]).unlink(missing_ok=True)

    def rows(self):
        it = {"id": "1", "key": "k1", "bot": "producer", "state": "done", "woken_at": iso(30), "done_at": iso(20),
              "why": "left its detector after the wake: work seen in hole.fm (auto-ack)"}
        return {"items": {"1": it}}

    def test_switch_off_counts_as_before(self):
        self.assertEqual(DR.no_yes_causes(self.rows(), NOW)[0]["n"], 1)

    def test_switch_on_the_old_closes_are_history_and_the_cause_clears(self):
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"wake_done_needs_yes": True}))
        self.assertEqual(DR.no_yes_causes(self.rows(), NOW), [])


if __name__ == "__main__":
    unittest.main()
