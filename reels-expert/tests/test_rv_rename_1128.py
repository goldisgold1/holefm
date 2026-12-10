"""rv1128 (Vincent 2026-11-28: new Reels never post): 30 cards had a variant whose id was the template placeholder "NEW-RV1"
instead of {EC}-RV1, so 8 finished Reels shared one name. The Analyst's post-gate asks said only "NEW-RV1" and she could not tell
which Reel to read (13 asks failed), autopost's request_id "autopost-NEW-RV1" collided, and Vincent's Money card called Analyst-
pending holds "a paid remake".
core/rv_rename.sweep renames each ^NEW-RV\\d+$ variant to the card's own next free {EC}-RV{n} through reel_workspace (save_card,
or its own locked read/write when save_card refuses to rename a produced RV), carries every field, moves the records keyed by
the old id for that card (post rows, Review item, autopost record, upscale once-keys), is idempotent, capped and logged.
Run: sudo -u admin .venv/bin/python tests/test_rv_rename_1128.py"""
import copy
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import reel_workspace as RW  # noqa: E402
import elle_decide as ED  # noqa: E402

OUT = "/api/reel-workspace/media/aaaa.mp4"


def card(ec, variants, test="camp_0016", status="draft", rev=3):
    return {"id": ec, "schema_version": "execution-concept.v2", "title": f"{ec} copy", "strategy_cluster": "C5",
            "source_url": "https://www.instagram.com/reel/DgDcpWtPRnq", "status": "DRAFT", "variants": variants,
            "workspace": {"status": status, "revision": rev, "creative_revision": 1, "creative_digest": "x",
                          "test_assignments": [{"test_id": test, "creative_revision": 1, "ec_revision": rev}],
                          "history": [], "source_url": "https://www.instagram.com/reel/DgDcpWtPRnq"}}


def produced(vid="NEW-RV1", out=OUT):
    return {"id": vid, "treatment": "t", "changed_fields": [], "output": out, "qa_status": "passed",
            "completed_at": "2026-11-28T01:00:00+0100", "output_history": [{"output": "/old.mp4", "qa_status": "failed"}]}


class Sweep(unittest.TestCase):
    def setUp(self):
        import rv_rename as RR   # noqa: F401  (red: the module does not exist yet)
        self.RR = RR
        self.tmp = Path(tempfile.mkdtemp())
        st = self.tmp / "state"
        st.mkdir()
        self.cards = [
            card("EC-A", [produced()]),                                             # produced placeholder (output, QA passed)
            card("EC-B", [{"id": "EC-B-RV1", "treatment": "t", "output": OUT, "qa_status": "passed"}]),  # a real id: untouched
            card("EC-C", [{"id": "NEW-RV1", "treatment": "a"}, {"id": "EC-C-RV1", "treatment": "b"},
                          {"id": "NEW-RV2", "treatment": "c"}]),                    # two placeholders + a real RV1
            card("EC-D", [{"id": "NEW-RV1", "treatment": "d"}]),                    # unproduced placeholder: save_card path
            card("EC-E", [produced(out="/api/reel-workspace/media/eeee.mp4")], status="approved"),   # approved: locked, left
        ]
        (st / "episode_cards.json").write_text(json.dumps({"version": 1, "cards": self.cards}))
        (st / "reel_posts.json").write_text(json.dumps({"posts": [
            {"request_id": "autopost-NEW-RV1", "ec_id": "EC-A", "rv_id": "NEW-RV1", "status": "cancelled", "held_rule": "R-POST-GATE"},
            {"request_id": "x", "ec_id": "EC-Z", "rv_id": "NEW-RV1", "status": "cancelled"}]}))
        (st / "review_queue.json").write_text(json.dumps({"items": {"NEW-RV1": {"state": "approved", "by": "Elle", "output": OUT,
                                                                                "ec_id": "EC-A"}}}))
        (st / "autopost.json").write_text(json.dumps({"rvs": {"NEW-RV1": {"captioned_from": OUT, "request_id": "autopost-NEW-RV1"}},
                                                      "post_gate_holds": [{"ec_id": "EC-A", "rv_id": "NEW-RV1"}], "runs": []}))
        (st / "rv_upscale.json").write_text(json.dumps({"rvs": {"EC-A:NEW-RV1": {"ec_id": "EC-A", "status": "upscaled"}},
                                                        "upscaled_once": ["EC-A:NEW-RV1"], "log": []}))
        (st / "media_autoclean.json").write_text(json.dumps({"rvs": {"NEW-RV1": {"ec_id": "EC-A", "status": "attached"}}, "log": []}))
        self.st = st
        self.p = [mock.patch.object(RW, "CARDS", st / "episode_cards.json"), mock.patch.object(RW, "LOCK", st / ".ec.lock"),
                  mock.patch.object(RW.S, "get_gen_queue", lambda: []),
                  mock.patch.dict(RR.PATHS, {k: st / Path(v).name for k, v in RR.PATHS.items()})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def ids(self, ec):
        return [v["id"] for v in RW.get_card(ec)["variants"]]

    def j(self, name):
        return json.loads((self.st / name).read_text())

    def test_placeholder_renamed_and_idempotent(self):
        r = self.RR.sweep(log=lambda *a: None)
        self.assertEqual(self.ids("EC-A"), ["EC-A-RV1"])
        self.assertEqual(self.ids("EC-D"), ["EC-D-RV1"])
        revs = {c["id"]: c["workspace"]["revision"] for c in RW._read()["cards"]}
        again = self.RR.sweep(log=lambda *a: None)
        self.assertEqual(again["renamed"], [])                                     # nothing left: no write
        self.assertEqual(revs, {c["id"]: c["workspace"]["revision"] for c in RW._read()["cards"]})
        self.assertTrue(any(x["ec_id"] == "EC-A" and x["to"] == "EC-A-RV1" for x in r["renamed"]))
        self.assertTrue(self.j("rv_rename.json")["log"])                           # logged

    def test_output_and_fields_kept(self):
        before = copy.deepcopy(self.cards[0]["variants"][0])
        self.RR.sweep(log=lambda *a: None)
        v = RW.get_card("EC-A")["variants"][0]
        self.assertEqual({k: x for k, x in v.items() if k != "id"}, {k: x for k, x in before.items() if k != "id"})
        h = RW.get_card("EC-A")["workspace"]["history"][-1]
        self.assertEqual((h["event"], h.get("from"), h.get("to")), ("rv_renamed", "NEW-RV1", "EC-A-RV1"))

    def test_real_id_untouched(self):
        b = RW.get_card("EC-B")
        self.RR.sweep(log=lambda *a: None)
        self.assertEqual(RW.get_card("EC-B"), b)

    def test_two_placeholders_get_next_free_numbers(self):
        self.RR.sweep(log=lambda *a: None)
        self.assertEqual(self.ids("EC-C"), ["EC-C-RV2", "EC-C-RV1", "EC-C-RV3"])
        self.assertEqual([v["treatment"] for v in RW.get_card("EC-C")["variants"]], ["a", "b", "c"])

    def test_approved_card_left_and_logged(self):
        r = self.RR.sweep(log=lambda *a: None)
        self.assertEqual(self.ids("EC-E"), ["NEW-RV1"])
        self.assertTrue(any(s["ec_id"] == "EC-E" for s in r["skipped"]))

    def test_records_for_that_card_follow_the_new_id(self):
        self.RR.sweep(log=lambda *a: None)
        posts = self.j("reel_posts.json")["posts"]
        self.assertEqual(posts[0]["rv_id"], "EC-A-RV1")                            # its cancelled row still blocks a re-send
        self.assertEqual(posts[1]["rv_id"], "NEW-RV1")                             # another card's row: untouched
        self.assertIn("EC-A-RV1", self.j("review_queue.json")["items"])
        self.assertNotIn("NEW-RV1", self.j("review_queue.json")["items"])
        ap = self.j("autopost.json")
        self.assertIn("EC-A-RV1", ap["rvs"])
        self.assertEqual(ap["post_gate_holds"][0]["rv_id"], "EC-A-RV1")
        self.assertIn("EC-A-RV1", self.j("rv_upscale.json")["upscaled_once"])     # a paid upscale never runs again
        self.assertIn("EC-A-RV1", self.j("media_autoclean.json")["rvs"])

    def test_card_write_fails_records_put_back(self):
        posts, rq = self.j("reel_posts.json"), self.j("review_queue.json")
        with mock.patch.object(self.RR, "_rename_card", side_effect=RW.RevisionConflict("EC changed")):
            r = self.RR.sweep(log=lambda *a: None)
        self.assertEqual(self.j("reel_posts.json"), posts)                         # the cancelled row still names the old id
        self.assertEqual(self.j("review_queue.json"), rq)
        self.assertEqual(self.ids("EC-A"), ["NEW-RV1"])
        self.assertTrue(any(s["ec_id"] == "EC-A" and "EC changed" in s["why"] for s in r["skipped"]))

    def test_cap_per_run(self):
        r = self.RR.sweep(cap=1, log=lambda *a: None)
        self.assertEqual(len({x["ec_id"] for x in r["renamed"]}), 1)

    def test_dry_writes_nothing(self):
        raw = (self.st / "episode_cards.json").read_text()
        r = self.RR.sweep(dry=True, log=lambda *a: None)
        self.assertTrue(r["renamed"])
        self.assertEqual(raw, (self.st / "episode_cards.json").read_text())

    def test_handoff_rescue_runs_the_sweep(self):
        import handoff_rescue as HR
        fake = types.SimpleNamespace(sweep=mock.Mock(return_value={"renamed": [], "skipped": []}))
        with mock.patch.dict(sys.modules, {"rv_rename": fake}), mock.patch.object(HR, "orphans", lambda now=None: []), \
                mock.patch.object(HR, "stuck", lambda now=None: []), mock.patch.object(HR, "captions", lambda *a, **k: {}), \
                mock.patch.object(HR, "STATE", self.st / "handoff_rescue.json"):
            res = HR.run(dry=True)
        fake.sweep.assert_called_once()
        self.assertIn("rv_rename", res)


ANALYST = ("not from the media tool (sha not in media-folders/output); R-POST-GATE: no Analyst pre-publish read of this finished "
           "Reel (only first-frame audit UFA-287a)")
TX = "R-POST-GATE: transcript match 0.605 is under the 0.9 FLAG bar (spoken lines differ)"


class MoneyCard(unittest.TestCase):
    def test_analyst_pending_is_not_a_remake(self):
        held = [{"rv_id": "EC-DRAFT-67D4177385-RV1", "test_id": "camp_0016", "why": ANALYST, "name": "x"},
                {"rv_id": "C2-PROD-20261027-EC34-RV1", "test_id": "camp_0015", "why": TX, "name": "Reel 34"},
                {"rv_id": "EC-DRAFT-AAAAAAAAAA-RV1", "test_id": "camp_0016", "why": "R-POST-GATE: Analyst pre-publish read of this Reel missing (bar 70)"},
                {"rv_id": "EC-DRAFT-BBBBBBBBBB-RV1", "test_id": "camp_0016", "why": "R-POST-GATE: Analyst pre-publish US fit 55 is under 70"},
                {"rv_id": "EC-DRAFT-CCCCCCCCCC-RV1", "test_id": "camp_0016", "why": "R-POST-GATE: FAIL stitch/join (two clips joined)"}]
        c = ED.remake_card(held, {})
        self.assertEqual(sorted(r["path"] is None and r["ec_id"] for r in c["reels"]),
                         sorted(["C2-PROD-20261027-EC34", "EC-DRAFT-BBBBBBBBBB", "EC-DRAFT-CCCCCCCCCC"]))
        self.assertEqual(c["title"], "3 Reels need a remake")
        self.assertIsNone(ED.remake_card(held[:1] + held[2:3], {}))                 # only Analyst-pending: no Money card

    def test_named_by_test_and_source_when_card_known(self):
        c = card("EC-DRAFT-67D4177385", [produced("EC-DRAFT-67D4177385-RV1")])
        name = ED.held_label("EC-DRAFT-67D4177385", "production", {"C5": "Direct everyday address"}, card=c)
        self.assertNotIn("An old", name)
        self.assertIn("DgDcpWtPRnq", name)
        self.assertIn("Direct everyday address", name)
        self.assertEqual(ED.held_label("EC-DRAFT-67D4177385", "production", {}), "An old main-posting Reel")   # no card: as before


if __name__ == "__main__":
    unittest.main(verbosity=2)
