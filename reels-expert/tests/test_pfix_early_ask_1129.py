"""pfix-1129 B: the spoken-word and US-fit checks are asked when the Reel video is attached, not after a person approves.
Measured Nov 29 (/root/ap1129/POST/REPORT.txt): autopost.analyst_wakes only looked at autopost's `waiting` list, which a needs_review
Reel reaches only after an Approve: EC26 / C5 EC01 got their Analyst ask 8-10 days late, 9 human looks went to Reels the words check had
already flagged.
Rules: B1 a needs_review Reel nobody approved gets ONE ask; B2 it waits until the words check ran on the file, then one ask covers
both, a rerun adds nothing; B3 once per file: when the read lands and only the words part still blocks, the open ask stays the ask
(no second item; also on the approved path); a new file is a new ask; B4 a trimmed done list never re-opens an ask (ledger); B5 caps
per run / per day; B6 rejected / published / old / already-posted / bank Reels are not asked, a rejected Reel's ask closes; B7 dry run
writes nothing, cards and posts are never written; B8 the Review card names the machine words result.
Stubs only: fake reel_workspace / review_queue / state, reel_post reads patched, temp wake_oneoff.json + ledger. Nothing live is written.
Run: python3 tests/test_pfix_early_ask_1129.py"""
import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
READ_MISSING = ("R-POST-GATE: no Analyst pre-publish read of this finished Reel: the Analyst watches the finished Reel and saves a "
                "US-fit read first")
TX_DRIFT = "R-POST-GATE: transcript match 0.22 is under the 0.9 FLAG bar (words changed): it posts only after a newer read"


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def gate(read=None, tx="drift", sim=0.22):
    bl = []
    if read is None:
        bl.append(READ_MISSING)
    elif read < 70:
        bl.append(f"R-POST-GATE: Analyst pre-publish US fit {read} is under 70")
    if tx in ("drift", "speech_missing"):
        bl.append(TX_DRIFT)
    return {"rule_blockers": bl, "transcript": {"verdict": tx, "similarity": sim}}


def card(ec, out="/api/reel-workspace/media/a.mp4", qa="needs_review", age_h=1.0, tests=("camp_0016",), **extra):
    v = {"id": f"{ec}-RV1", "output": out, "qa_status": qa, "completed_at": iso(NOW - timedelta(hours=age_h)), **extra}
    return {"id": ec, "workspace": {"revision": 3, "test_assignments": [{"test_id": t} for t in tests]}, "variants": [v]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pfixB_"))
        self.cards = [card("EC-1")]
        self.posts = []
        self.gates = {}
        self.default_gate = gate()
        self.rejected = {}
        rw = types.ModuleType("reel_workspace")
        rw._read = lambda: {"cards": copy.deepcopy(self.cards)}
        rq = types.ModuleType("review_queue")
        rq.autopost_view = lambda: (dict(self.rejected), {})
        st = types.ModuleType("state")
        st.get_campaign = lambda tid: {"id": tid, "stage": "production"}
        self.p = [mock.patch.object(AP, "ONEOFF", self.tmp / "wake_oneoff.json"), mock.patch.object(AP, "_now", lambda: NOW),
                  mock.patch.dict(sys.modules, {"reel_workspace": rw, "review_queue": rq, "state": st}),
                  mock.patch.object(RP, "_read", lambda: {"posts": copy.deepcopy(self.posts)}),
                  mock.patch.object(RP, "_post_gate", lambda c, v: copy.deepcopy(self.gates.get((c["id"], v.get("output")), self.default_gate))),
                  mock.patch.object(RP, "source_video_block", lambda v: None),
                  mock.patch.object(RP, "bank_reel", lambda rv, out, work: rv == "EC-BANK-RV1")]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def tasks(self):
        f = self.tmp / "wake_oneoff.json"
        return json.loads(f.read_text())["tasks"] if f.exists() else []

    def open_tasks(self):
        return [t for t in self.tasks() if not t.get("done")]


class EarlyAsk(Base):
    def test_b1_needs_review_reel_asked_before_review(self):
        r = AP.analyst_wakes([])
        self.assertEqual(len(r["opened"]), 1, r)
        t = self.open_tasks()
        self.assertEqual(len(t), 1, t)
        self.assertTrue(t[0]["key"].startswith("postgate-EC-1-RV1-read-tx-"), t[0]["key"])
        self.assertEqual((t[0]["bot"], t[0]["ec_id"], t[0]["rv_id"]), ("analyst", "EC-1", "EC-1-RV1"))

    def test_b2_waits_for_the_words_check_then_one_ask(self):
        self.default_gate = gate(tx="not_checked")
        self.assertEqual(AP.analyst_wakes([])["opened"], [])
        self.assertEqual(self.tasks(), [])
        self.default_gate = gate()
        self.assertEqual(len(AP.analyst_wakes([])["opened"]), 1)
        before = (self.tmp / "wake_oneoff.json").read_text()
        r = AP.analyst_wakes([])
        self.assertEqual((r["opened"], r["closed"]), ([], []))
        self.assertEqual(before, (self.tmp / "wake_oneoff.json").read_text())

    def test_b3_read_lands_words_still_drift_same_ask(self):
        AP.analyst_wakes([])
        k0 = self.open_tasks()[0]["key"]
        self.default_gate = gate(read=75)          # the Analyst saved 75, the words part still blocks
        r = AP.analyst_wakes([])
        self.assertEqual(r["opened"], [], r)
        self.assertEqual([t["key"] for t in self.open_tasks()], [k0], "the open ask stays the one ask for this file")

    def test_b3_new_file_is_a_new_ask(self):
        AP.analyst_wakes([])
        k0 = self.open_tasks()[0]["key"]
        self.cards = [card("EC-1", out="/api/reel-workspace/media/b.mp4")]
        r = AP.analyst_wakes([])
        self.assertEqual(r["closed"], [k0])
        self.assertEqual(len(r["opened"]), 1)
        self.assertNotEqual(r["opened"][0], k0)

    def test_b4_trimmed_done_list_never_reopens(self):
        AP.analyst_wakes([])
        d = json.loads((self.tmp / "wake_oneoff.json").read_text())
        d["tasks"] = []                            # the done tail was trimmed / the item vanished
        (self.tmp / "wake_oneoff.json").write_text(json.dumps(d))
        r = AP.analyst_wakes([])
        self.assertEqual(r["opened"], [], "the same file is never asked twice")

    def test_b5_caps_per_run_and_day(self):
        self.cards = [card(f"EC-{i}", out=f"/api/reel-workspace/media/{i}.mp4", age_h=10 - i) for i in range(6)]
        with mock.patch.object(AP, "EARLY_PER_RUN", 4), mock.patch.object(AP, "EARLY_PER_DAY", 5):
            r1 = AP.analyst_wakes([])
            self.assertEqual(len(r1["opened"]), 4, r1)
            self.assertEqual(len(r1["early_deferred"]), 2, r1)
            self.assertTrue(r1["opened"][0].startswith("postgate-EC-0-RV1"), "oldest finished first")
            r2 = AP.analyst_wakes([])
            self.assertEqual(len(r2["opened"]), 1, "the day cap (5) binds")
            r3 = AP.analyst_wakes([])
            self.assertEqual(r3["opened"], [])
        self.assertEqual(len(self.open_tasks()), 5)

    def test_b6_scope(self):
        self.cards = [card("EC-REJ"), card("EC-PUB", published_url="https://instagram.com/reel/x"), card("EC-OLD", age_h=24 * 10),
                      card("EC-ROW"), card("EC-BANK"), card("EC-OK")]
        self.posts = [{"ec_id": "EC-ROW", "rv_id": "EC-ROW-RV1", "status": "cancelled", "cancel_reason": "other"}]
        self.rejected = {"EC-REJ-RV1": "rejected in Review by Elle"}
        r = AP.analyst_wakes([])
        self.assertEqual([k.split("-RV1")[0] for k in r["opened"]], ["postgate-EC-OK"], r)

    def test_b6_rejected_after_ask_closes(self):
        AP.analyst_wakes([])
        self.rejected = {"EC-1-RV1": "rejected in Review by Elle"}
        r = AP.analyst_wakes([])
        self.assertEqual(len(r["closed"]), 1, r)
        self.assertEqual(self.open_tasks(), [])

    def test_b7_dry_writes_nothing(self):
        r = AP.analyst_wakes([], dry=True)
        self.assertEqual(len(r["opened"]), 1)
        self.assertFalse((self.tmp / "wake_oneoff.json").exists())
        self.assertFalse((self.tmp / "postgate_asked.json").exists())


class ApprovedPath(Base):
    """The path that existed (autopost waiting rows): keys unchanged, and now also once per file."""
    def setUp(self):
        super().setUp()
        self.cards = [card("C2-PROD-EC26", qa="passed", age_h=24 * 12)]   # old: only the approved path sees it
        self.w = [{"ec_id": "C2-PROD-EC26", "rv_id": "C2-PROD-EC26-RV1", "why": "R-POST-GATE: Analyst pre-publish read of this Reel missing"}]

    def test_key_format_unchanged(self):
        AP.analyst_wakes(self.w)
        self.assertTrue(self.open_tasks()[0]["key"].startswith("postgate-C2-PROD-EC26-RV1-read-tx-"))

    def test_b3_once_per_file_on_the_approved_path(self):
        AP.analyst_wakes(self.w)
        k0 = self.open_tasks()[0]["key"]
        self.default_gate = gate(read=75)
        r = AP.analyst_wakes(self.w)
        self.assertEqual(r["opened"], [], "no second ask for the same file when the read lands")
        self.assertEqual([t["key"] for t in self.open_tasks()], [k0])

    def test_met_closes(self):
        AP.analyst_wakes(self.w)
        self.default_gate = {"rule_blockers": [], "transcript": {"verdict": "match", "similarity": 0.97}}
        r = AP.analyst_wakes(self.w)
        self.assertEqual(len(r["closed"]), 1)
        self.assertEqual(self.open_tasks(), [])


class ReviewCard(unittest.TestCase):
    def test_b8_review_card_names_the_words_result(self):
        import review_queue as RQ
        v = {"id": "EC-1-RV1", "output": "/api/reel-workspace/media/a.mp4", "qa_status": "needs_review"}
        with mock.patch.object(RP, "transcript_check", lambda rv, out: {"verdict": "drift", "similarity": 0.22, "flag": True}), \
                mock.patch.object(RQ, "_publish_waits", lambda *a: []):
            m = RQ.machine_checks(v)
            self.assertEqual((m["words"]["verdict"], m["words"]["similarity"]), ("drift", 0.22))
            self.assertIn("0.22", m["flag"])
            note = RQ._not_posting_note(v, "EC-1", "camp_0016", None)
            self.assertIn("words match source 0.22", note)
        with mock.patch.object(RP, "transcript_check", lambda rv, out: {"verdict": "match", "similarity": 0.97, "flag": False}), \
                mock.patch.object(RQ, "_publish_waits", lambda *a: []):
            self.assertIsNone(RQ.machine_checks(v)["flag"])
            self.assertNotIn("words match", RQ._not_posting_note(v, "EC-1", "camp_0016", None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
