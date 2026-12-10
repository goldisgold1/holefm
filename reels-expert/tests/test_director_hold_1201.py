"""director-hold-1201 (Vincent Dec 1 2026, Part 6 of the audit: "No silent fallback: if Gemini can't read what the Reel can't
lose, hold the render (no money spent) and raise a card" -> "aight").

Seen: the smart prompter (core/reel_director, director-1130) was switched on Nov 30 10:00 UTC; its only good reads were test runs.
The two live renders after that (Nov 30 18:51 and 23:49 UTC) got "Gemini 402: prepayment credits are depleted" and went out on
the old fixed prompt with nothing said (prompt_source "server (source pack)").

 H1 no read = the video row WAITS (awaiting_director): no links, no params, 0 credits; the reason is on the row
 H2 a read = the row is ready with the director's prompt
 H3 a read whose prompt fails a pre-payment check = the row waits too (never the template instead)
 H4 director_hold off = the old way (template)          H5 director off = unchanged
 H6 an error inside the director step = the row waits (never silent)
 H7 a held row opens by itself once a read works (after the wait)
 H8 ONE owner card per outage, plain words; the outage ends when nothing waits; a new outage = a new card
 H9 the row tells the Producer not to render, not to block, not to cancel
Temp state, stubbed Gemini (CALL_HOOK), stubbed variables card, stubbed card helper: no network, no paid call, no live state.
Usage (repo root): .venv/bin/python -m unittest tests.test_director_hold_1201 -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="director-hold-"))
os.environ["RD_STATE_DIR"] = str(TMP)          # core/reel_director's store: read when it is imported
os.environ["HF_STATE_DIR"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core"), str(ROOT / "tests")]

import test_face_lock_1201 as FL   # noqa: E402  its render-step stubs (temp lock pictures, no network)
import reel_director as RD         # noqa: E402
import reel_vars as RV             # noqa: E402
import source_pack as SP           # noqa: E402

HELD = "awaiting_director"
READY = "awaiting_higgsfield_generation"
GOOD = {"outfit": "She wears a red knit top and jeans.", "outfit_needed": "A white bikini under the top, shown when she lifts it.",
        "extra_elements": [], "action": "Medium shot. She lifts her top to show the bikini and smiles.", "outfit_is_the_point": True,
        "direction": "Switch her outfit to Image 1, but underneath she still wears the white bikini from Video 1."}


def no_credit(text, image, video, model):
    raise RuntimeError("Gemini 402: Your prepayment credits are depleted. Please go to AI Studio")


def good(text, image, video, model):
    return json.dumps(GOOD), {"promptTokenCount": 10}


class Cards:
    def __init__(self):
        self.made = []

    def __call__(self, kind, owner, title, body, tid, key, live, links_ok=True, notice=False):
        self.made.append({"kind": kind, "owner": owner, "title": title, "body": body, "key": key})
        return {"id": f"card-{len(self.made)}"}


class _Base(FL._HiggsfieldStubs, unittest.TestCase):
    def setUp(self):
        FL.make_lock()
        FL.install_cards(self)
        self.stub_higgsfield()
        self.bad = None
        for obj, name, val in [
                (SP, "prompt_for", lambda code, ft=None, bc=None, director=None: ("DIRECTED " if director else "SERVER PROMPT ") * 10),
                (self.HS, "take_check", lambda p, *a, **k: self.bad if (self.bad and "DIRECTED" in str(p)) else None),
                (RV, "card", lambda *a, **k: None), (RV, "last_miss", lambda *a, **k: ""), (RV, "text", lambda c: "")]:
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        (TMP / "reel_director.json").unlink(missing_ok=True)
        self.addCleanup(setattr, RD, "CALL_HOOK", None)
        self.cfg = dict(self.HS.DEFAULTS, owner_ok_gate=False, director=True)

    def prepare(self):
        return self.HS.prepare(self.job, {"ec_id": "EC-1"}, self.cfg, {}, True, log=lambda *a: None)


class DirectorHold(_Base):
    def test_h1_no_read_holds_the_render(self):
        RD.CALL_HOOK = no_credit
        r = self.prepare()
        self.assertEqual(r["status"], HELD, r.get("message"))
        self.assertNotIn("params", r)
        self.assertNotIn("links", r)
        self.assertIn("402", r.get("director_why", ""))
        self.assertIn("0 credits", r["message"])

    def test_h2_a_read_makes_the_row_ready_with_the_direction(self):
        RD.CALL_HOOK = good
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r["prompt_source"], "server (director + source pack)")
        self.assertIn("DIRECTED", r["prompt"])

    def test_h3_a_refused_direction_holds(self):
        RD.CALL_HOOK = good
        self.bad = "a described scene outside the director's line"
        r = self.prepare()
        self.assertEqual(r["status"], HELD, r.get("message"))
        self.assertIn("check", r.get("director_why", ""))
        self.assertNotIn("params", r)

    def test_h4_hold_switch_off_is_the_old_way(self):
        RD.CALL_HOOK = no_credit
        self.cfg["director_hold"] = False
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r["prompt_source"], "server (source pack)")

    def test_h5_director_off_is_unchanged(self):
        RD.CALL_HOOK = no_credit
        self.cfg["director"] = False
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertIn("SERVER PROMPT", r["prompt"])

    def test_h6_an_error_inside_holds(self):
        RD.CALL_HOOK = good
        with mock.patch.object(RD, "lines", side_effect=KeyError("boom")):
            r = self.prepare()
        self.assertEqual(r["status"], HELD, r.get("message"))
        self.assertIn("KeyError", r.get("director_why", ""))

    def test_h7_held_row_opens_once_a_read_works(self):
        RD.CALL_HOOK = no_credit
        self.assertEqual(self.prepare()["status"], HELD)
        RD.CALL_HOOK = good
        self.assertEqual(self.prepare()["status"], HELD, "inside the wait no new call is made")
        d = json.loads((TMP / "reel_director.json").read_text())
        for v in d["reads"].values():
            v["tried_ts"] = 0          # the 30-minute wait is over
        (TMP / "reel_director.json").write_text(json.dumps(d))
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertEqual(r["prompt_source"], "server (director + source pack)")

    def test_h9_the_row_tells_the_producer_what_to_do(self):
        RD.CALL_HOOK = no_credit
        m = self.prepare()["message"].lower()
        for words in ("do not render", "do not block", "end your turn"):
            self.assertIn(words, m)


class OneCardPerOutage(unittest.TestCase):
    def setUp(self):
        import higgsfield_step as HS
        self.HS = HS
        self.cards = Cards()
        self.d = {}
        self.rows = [{"ec_id": "EC-1", "director_why": "gemini-3.1-flash-lite: Gemini 402: Your prepayment credits are depleted."},
                     {"ec_id": "EC-2", "director_why": "gemini-3.1-flash-lite: Gemini 402: Your prepayment credits are depleted."}]

    def alarm(self, rows):
        return self.HS._director_alarm(self.d, rows, card=self.cards, log=lambda *a: None)

    def test_h8_one_card_plain_words(self):
        self.alarm(self.rows)
        self.alarm(self.rows)
        self.assertEqual(len(self.cards.made), 1)
        c = self.cards.made[0]
        self.assertEqual(c["owner"], "ceo")
        self.assertIn("2", c["title"])
        self.assertIn("top up gemini", c["body"].lower())
        self.assertNotRegex(c["title"] + c["body"], r"EC-\d|402|awaiting_|director-hold")

    def test_h8_outage_ends_and_a_new_one_gets_a_new_card(self):
        self.alarm(self.rows)
        self.alarm([])
        self.assertFalse(self.d["director_hold"].get("since"))
        self.alarm(self.rows[:1])
        self.assertEqual(len(self.cards.made), 2)
        self.assertNotEqual(self.cards.made[0]["key"], self.cards.made[1]["key"])

    def test_h8_a_failed_card_is_tried_again(self):
        def broken(*a, **k):
            raise OSError("board down")
        self.HS._director_alarm(self.d, self.rows, card=broken, log=lambda *a: None)
        self.alarm(self.rows)
        self.assertEqual(len(self.cards.made), 1)


if __name__ == "__main__":
    unittest.main()
