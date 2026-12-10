"""pfix-1129 A: the hand-off rescue for finished Reels whose card variant has no id, and a look-back that covers them.
Measured Nov 29 (/root/ap1129/POST/REPORT.txt): 4 paid Kling renders (EC-DRAFT-27FA9B7661, 45F8D58508, FEC83955FD, 943F50C690)
completed Nov 20-21 with no hand-off row; each card has ONE variant with no id, so run() skipped them ("no matching variant"), and
since Nov 27-28 they are also past the 7-day look-back of orphans().
Rules: A1 an orphan job + a card with one id-less variant (or none) -> the variant is named {EC}-RV1 (save_card) and the video is
attached as needs_review, then carry_test runs; A2 an 8-9-day-old orphan is seen, a 22-day-old one is not; A3 a second run attaches
nothing, two id-less variants are skipped (never guessed), qa_status is never "passed".
Stubs only: temp sqlite bridge DB, temp state file, a fake reel_workspace; nothing live is read or written.
Run: python3 tests/test_pfix_rescue_1129.py"""
import copy
import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import handoff_rescue as HR  # noqa: E402

NOW = 1795795000.0
DAY = 86400


def vid(ec):
    return f"https://ai.example/bridge/files/x/{ec}-higgsfield-kling4_0-1.mp4"


def make_db(path, jobs):
    """jobs: [(job_id, ec, rv, age_days)] - completed, no hand-off row, one video_master event each (rv '' as on the bridge)."""
    con = sqlite3.connect(path)
    con.executescript("""
    create table handoffs(job_id text, reel text, ec_card text, rv_id text, output_url text, status text, revision text,
      post_url text, request_id text, note text, by text, created_at real, updated_at real, primary key(job_id, reel));
    create table jobs(job_id text primary key, state text, created_at real, updated_at real, payload text, result text);
    create table events(job_id text, kind text, data text);
    """)
    for j, ec, rv, age in jobs:
        t = NOW - age * DAY
        con.execute("insert into jobs values (?,?,?,?,?,?)", (j, "completed", t, t + 1800, "{}", None))
        con.execute("insert into events values (?,?,?)", (j, "stage", json.dumps({"stage": "video_master", "url": vid(ec), "rv_id": rv,
                                                                                    "ec_card": ec, "ec_id": ec})))
    con.commit()
    con.close()


class FakeRW(types.ModuleType):
    class RevisionConflict(ValueError):
        pass

    def __init__(self, cards):
        super().__init__("reel_workspace")
        self.cards = cards
        self.saves, self.attaches = [], []

    def _read(self):
        return {"cards": copy.deepcopy(self.cards)}

    def get_card(self, ec_id):
        return next((copy.deepcopy(c) for c in self.cards if c["id"] == ec_id), None)

    def _card(self, ec_id, rev):
        c = next(c for c in self.cards if c["id"] == ec_id)
        if int(c["workspace"]["revision"]) != int(rev):
            raise self.RevisionConflict("EC changed")
        return c

    def save_card(self, payload, *, expected_revision=None, actor=""):
        c = self._card(payload["id"], expected_revision)
        for k, v in payload.items():
            if k not in ("id", "workspace"):
                c[k] = copy.deepcopy(v)
        c["workspace"]["revision"] += 1
        self.saves.append(payload["id"])
        return copy.deepcopy(c)

    def attach_output(self, ec_id, rv_id, *, output, qa_status, expected_revision, actor=""):
        c = self._card(ec_id, expected_revision)
        v = next((x for x in c.get("variants") or [] if x.get("id") == rv_id), None)
        if not v:
            raise ValueError("RV does not belong to this EC")
        v.update(output=output, qa_status=qa_status)
        c["workspace"]["revision"] += 1
        self.attaches.append((ec_id, rv_id, qa_status))
        return copy.deepcopy(c)


def card(ec, variants):
    return {"id": ec, "workspace": {"revision": 3, "status": "draft"}, "variants": variants}


class OrphanIdless(unittest.TestCase):
    JOBS = [("job-a", "EC-A", "", 9.0),     # like ec03 / ec04: 9 days, one id-less variant
            ("job-b", "EC-B", "", 8.0),     # like ec05 / ec06: 8 days
            ("job-n", "EC-N", "", 8.5),     # card with no variants at all
            ("job-two", "EC-TWO", "", 8.0),   # two id-less variants: not guessed
            ("job-old", "EC-OLD", "", 22.0),  # outside the bounded look-back
            ("job-ok", "EC-OK", "RV1", 3.0)]  # normal orphan with a named variant (regression)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pfixA_")
        db = os.path.join(self.tmp, "q.sqlite")
        make_db(db, self.JOBS)
        self.rw = FakeRW([card("EC-A", [{"treatment": "Direct copy"}]), card("EC-B", [{"treatment": "x"}]), card("EC-N", None),
                          card("EC-TWO", [{"treatment": "1"}, {"treatment": "2"}]), card("EC-OLD", [{"treatment": "x"}]),
                          card("EC-OK", [{"id": "EC-OK-RV1"}])])
        self.carried = []
        stub_rvr = types.SimpleNamespace(sweep=lambda dry=False, log=None: {"stub": True})
        self.p = [mock.patch.object(HR, "DB", f"file:{db}?mode=ro"), mock.patch.object(HR, "STATE", Path(self.tmp) / "st.json"),
                  mock.patch.dict(sys.modules, {"reel_workspace": self.rw, "rv_rename": stub_rvr}),
                  mock.patch.object(HR, "stuck", lambda *a, **k: []), mock.patch.object(HR, "page_attached", lambda *a, **k: []),
                  mock.patch.object(HR, "captions", lambda *a, **k: {}),
                  mock.patch.object(HR, "_engine_problem", lambda *a, **k: None),
                  mock.patch.object(HR, "carry_test", lambda ec, job, dry=False, **k: self.carried.append((ec, job, dry)) or {})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def v(self, ec):
        return self.rw.get_card(ec).get("variants") or []

    def test_a1_idless_variant_named_and_attached_needs_review(self):
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        got = sorted((a["ec"], a["rv"]) for a in res["attached"])
        self.assertIn(("EC-A", "EC-A-RV1"), got, res)
        self.assertIn(("EC-B", "EC-B-RV1"), got, res)
        self.assertIn(("EC-N", "EC-N-RV1"), got, res)
        self.assertEqual([(x["id"], x["output"], x["qa_status"], x["treatment"]) for x in self.v("EC-A")],
                         [("EC-A-RV1", vid("EC-A"), "needs_review", "Direct copy")])
        self.assertIn(("EC-A", "job-a", False), self.carried, "the card gets its job's Test after the attach")

    def test_a2_lookback_bounded(self):
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        ecs = {a["ec"] for a in res["attached"]} | {s["ec"] for s in res["skipped"]}
        self.assertIn("EC-B", ecs)
        self.assertNotIn("EC-OLD", ecs, "a 22-day-old job is outside the look-back")
        self.assertEqual(self.v("EC-OLD"), [{"treatment": "x"}])

    def test_a3_once_never_guessed_never_passed(self):
        r1 = HR.run(dry=False, now=NOW, log=lambda *a: None)
        saves, att = list(self.rw.saves), list(self.rw.attaches)
        r2 = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual(r2["attached"], [])
        self.assertEqual((self.rw.saves, self.rw.attaches), (saves, att), "a second run writes nothing")
        why = {s["ec"]: s["why"] for s in r1["skipped"]}
        self.assertIn("several variants without an id", why.get("EC-TWO", ""))
        self.assertEqual(self.v("EC-TWO"), [{"treatment": "1"}, {"treatment": "2"}])
        self.assertTrue(all(q == "needs_review" for _, _, q in self.rw.attaches), self.rw.attaches)
        self.assertEqual(len([v for v in self.v("EC-A") if v.get("id")]), 1, "one variant, not a second one")

    def test_a3_dry_writes_nothing(self):
        res = HR.run(dry=True, now=NOW, log=lambda *a: None)
        self.assertIn(("EC-A", "EC-A-RV1"), sorted((a["ec"], a["rv"]) for a in res["attached"]))
        self.assertEqual((self.rw.saves, self.rw.attaches), ([], []))
        self.assertFalse((Path(self.tmp) / "st.json").exists())

    def test_regression_named_orphan_still_attached(self):
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertIn(("EC-OK", "EC-OK-RV1"), sorted((a["ec"], a["rv"]) for a in res["attached"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
