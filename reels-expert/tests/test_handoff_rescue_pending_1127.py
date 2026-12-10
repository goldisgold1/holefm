"""rp-1127 FIX A (Vincent 2026-11-27 "Yes, fix all"): finished Reels whose bridge hand-off is stuck at "pending" never reach Review.
The cards were saved through the connector with variants that have no id, so reel_workspace.attach_output says "RV does not belong
to this EC", and handoff_rescue.orphans skipped every job that already had a hand-off row.
Now: a hand-off pending 2+ h whose Reel has a final video gets its variant named {EC}-RV1 (through reel_workspace.save_card) and the
video attached as needs_review. Slides, fresh rows and jobs with no video are left alone. Idempotent, capped per run.
Run: python3 tests/test_handoff_rescue_pending_1127.py"""
import copy
import json
import os
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import handoff_rescue as HR  # noqa: E402

NOW = 1795795000.0
VID = "https://ai.example/bridge/files/abc/EC-X-higgsfield-kling4_0-1.mp4"
VIDY = "https://ai.example/bridge/files/def/EC-Y-higgsfield-kling4_0-2.mp4"


def make_db(path):
    con = sqlite3.connect(path)
    con.executescript("""
    create table handoffs(job_id text, reel text, ec_card text, rv_id text, output_url text, status text, revision text,
      post_url text, request_id text, note text, by text, created_at real, updated_at real, primary key(job_id, reel));
    create table jobs(job_id text primary key, state text, created_at real, updated_at real);
    create table events(job_id text, kind text, data text);
    """)
    old, fresh = NOW - 6 * 86400, NOW - 1800
    rows = [("job-x", "EC-X·RV1", "EC-X", "RV1", "https://ai.example/bridge/jobs/job-x", "pending", old),
            ("job-y", "EC-Y·RV1", "EC-Y", "RV1", VIDY, "pending", old),
            ("job-z", "EC-Z·RV1", "EC-Z", "RV1", "https://ai.example/bridge/jobs/job-z", "pending", old),
            ("job-s", "EC-1·slide-01", "EC-1", "slide-01", "https://cdn.example/s1.png", "pending", old),
            ("job-f", "EC-F·RV1", "EC-F", "RV1", "https://ai.example/bridge/files/f/EC-F.mp4", "pending", fresh),
            ("job-a", "EC-A·RV1", "EC-A", "RV1", "https://ai.example/bridge/files/a/EC-A.mp4", "attached", old)]
    for j, reel, ec, rv, url, st, t in rows:
        con.execute("insert into handoffs values (?,?,?,?,?,?,null,null,null,null,null,?,?)", (j, reel, ec, rv, url, st, t, t))
        con.execute("insert into jobs values (?,?,?,?)", (j, "completed" if j != "job-z" else "blocked", t, t))
    con.execute("insert into events values ('job-x','stage',?)", (json.dumps({"stage": "first_frame", "url": "https://ai.example/f.png", "rv_id": "RV1", "ec_card": "EC-X"}),))
    con.execute("insert into events values ('job-x','stage',?)", (json.dumps({"stage": "video_master", "url": VID, "rv_id": "RV1", "ec_card": "EC-X"}),))
    con.execute("insert into events values ('job-y','stage',?)", (json.dumps({"stage": "video_master", "url": VIDY, "rv_id": "RV1", "ec_card": "EC-Y"}),))
    con.execute("insert into events values ('job-z','stage',?)", (json.dumps({"stage": "first_frame", "url": "https://ai.example/z.png", "rv_id": "RV1", "ec_card": "EC-Z"}),))
    con.commit()
    con.close()


class FakeRW(types.ModuleType):
    """reel_workspace stand-in with the same rules that matter: ids must exist for attach_output, revisions must match."""
    class RevisionConflict(ValueError):
        pass

    def __init__(self, cards):
        super().__init__("reel_workspace")
        self.cards = cards
        self.saves = []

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
        return copy.deepcopy(c)


def cards():
    w = lambda: {"revision": 2, "status": "draft"}  # noqa: E731
    return [{"id": "EC-X", "workspace": w(), "variants": None},
            {"id": "EC-Y", "workspace": w(), "variants": [{"treatment": "Direct copy, USR package"}]},
            {"id": "EC-Z", "workspace": w(), "variants": None},
            {"id": "EC-1", "workspace": w(), "variants": None},
            {"id": "EC-F", "workspace": w(), "variants": None}]


class StuckPendingHandoffs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rp1127_")
        db = os.path.join(self.tmp, "q.sqlite")
        make_db(db)
        self.rw = FakeRW(cards())
        self.p = [mock.patch.object(HR, "DB", f"file:{db}?mode=ro"), mock.patch.object(HR, "STATE", Path(self.tmp) / "st.json"),
                  mock.patch.dict(sys.modules, {"reel_workspace": self.rw}), mock.patch.object(HR, "orphans", lambda *a, **k: [])]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def var(self, ec):
        return (self.rw.get_card(ec).get("variants") or [])

    def test_dry_run_lists_without_writing(self):
        res = HR.run(dry=True, now=NOW, log=lambda *a: None)
        got = sorted((a["ec"], a["rv"]) for a in res["attached"])
        self.assertEqual(got, [("EC-X", "EC-X-RV1"), ("EC-Y", "EC-Y-RV1")])
        self.assertEqual(self.rw.saves, [])
        self.assertIsNone(self.rw.get_card("EC-X")["variants"])

    def test_names_variant_and_attaches_needs_review(self):
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual(sorted(a["ec"] for a in res["attached"]), ["EC-X", "EC-Y"])
        x, y = self.var("EC-X"), self.var("EC-Y")
        self.assertEqual([(v["id"], v["output"], v["qa_status"]) for v in x], [("EC-X-RV1", VID, "needs_review")])
        self.assertEqual([(v["id"], v["output"], v["qa_status"], v["treatment"]) for v in y],
                         [("EC-Y-RV1", VIDY, "needs_review", "Direct copy, USR package")])
        why = {s["ec"]: s["why"] for s in res["skipped"]}
        self.assertIn("no finished video", why.get("EC-Z", ""))
        self.assertNotIn("EC-1", why)            # carousel slides are not Reels
        self.assertIsNone(self.rw.get_card("EC-F")["variants"])   # pending under 2 h: left to the bridge
        self.assertIsNone(self.rw.get_card("EC-1")["variants"])

    def test_idempotent(self):
        HR.run(dry=False, now=NOW, log=lambda *a: None)
        saves = list(self.rw.saves)
        res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual(res["attached"], [])
        self.assertEqual(self.rw.saves, saves)

    def test_cap_per_run(self):
        with mock.patch.object(HR, "MAX_PER_RUN", 1):
            res = HR.run(dry=False, now=NOW, log=lambda *a: None)
        self.assertEqual(len(res["attached"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
