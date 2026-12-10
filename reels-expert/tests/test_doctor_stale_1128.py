"""ap1128 Task 0.4, doctor part (builder D): three read-only alarms for stale work, each ONE cause with a count.
  - a Reel waiting to post for more than 48 h (its first waiting_at, kept by autopost; permanent Review rejects are not holds)
  - a bridge hand-off pending for more than 24 h
  - a wake item acked more than 6 h ago with no result
Display-only: no bot wake, no card, no HUD text (the Doctor's route() wakes bots for bot-owned causes). Stubs only.
Run: .venv/bin/python -m unittest tests.test_doctor_stale_1128"""
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="docstale1128-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as D  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
CODE = re.compile(r"_|\b[A-Z]{1,4}-?\d|\bEC\b|\bRV\b")


def iso(h):
    return (NOW - timedelta(hours=h)).isoformat().replace("+00:00", "Z")


def autopost(rows):
    """rows: (rv_id, why, waiting_at hours ago or None)."""
    return {"last": {"waiting": [{"rv_id": r, "why": w} for r, w, _ in rows]},
            "rvs": {r: ({"waiting_at": iso(h)} if h is not None else {}) for r, _, h in rows}}


class Holds(unittest.TestCase):
    def test_holds_past_48_h_are_one_cause_with_a_count(self):
        ap = autopost([("a", "media gate: no BOTH file", 50), ("b", "no Analyst read", 90), ("c", "transcript", 10),
                       ("d", "rejected in Review by Vincent", 300), ("e", "source video", None)])
        cs = D.hold_causes(ap, NOW)
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c["id"], c["n"], c["oldest_h"], c["station"]), ("hold_48h", 2, 90, "posted"))
        self.assertEqual(c["no_age"], 1)                       # a hold with no recorded start is counted aside, never guessed
        self.assertIn("2 Reels", c["label"])
        self.assertFalse(CODE.search(c["label"]), c["label"])

    def test_no_old_hold_is_no_cause(self):
        self.assertEqual(D.hold_causes(autopost([("a", "x", 47)]), NOW), [])
        self.assertEqual(D.hold_causes({}, NOW), [])
        self.assertEqual(D.hold_causes(None, NOW), [])

    def test_a_flat_autopost_record_is_read_too(self):   # collect() reads `last` or the record itself
        ap = autopost([("a", "x", 60)])
        flat = {**ap["last"], "rvs": ap["rvs"]}
        self.assertEqual(D.hold_causes(flat, NOW)[0]["n"], 1)


class Handoffs(unittest.TestCase):
    def test_pending_past_24_h_is_one_cause(self):
        ts = NOW.timestamp()
        rows = [("j1", "EC-1", "pending", ts - 25 * 3600), ("j2", "EC-2", "pending", ts - 18 * 86400),
                ("j3", "EC-3", "pending", ts - 3600), ("j4", "EC-4", "attached", ts - 30 * 86400)]
        c = D.handoff_causes(rows, NOW)
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]["id"], c[0]["n"], c[0]["oldest_h"], c[0]["owner"]), ("handoff_24h", 2, 432, "code"))
        self.assertFalse(CODE.search(c[0]["label"]), c[0]["label"])
        self.assertEqual(D.handoff_causes([], NOW), [])

    def test_the_live_reader_is_read_only_and_tolerates_a_missing_table(self):
        db = TMP / "q.sqlite"
        con = sqlite3.connect(db)
        con.execute("create table handoffs(job_id TEXT, reel TEXT, status TEXT, created_at REAL)")
        con.execute("insert into handoffs values ('j', 'r', 'pending', ?)", (NOW.timestamp() - 48 * 3600,))
        con.commit()
        con.close()
        self.assertEqual(len(D.handoff_rows(f"file:{db}?mode=ro")), 1)
        self.assertEqual(D.handoff_rows(f"file:{TMP / 'missing.sqlite'}?mode=ro"), [])


class Wakes(unittest.TestCase):
    def items(self):
        return {"items": {
            "w1": {"bot": "producer", "state": "acked", "acked_at": iso(7), "done_at": None},
            "w2": {"bot": "producer", "state": "acked", "acked_at": iso(100), "done_at": None},
            "w3": {"bot": "rosie", "state": "acked", "acked_at": iso(30), "done_at": None},
            "w4": {"bot": "rosie", "state": "acked", "acked_at": iso(2), "done_at": None},
            "w5": {"bot": "analyst", "state": "done", "acked_at": iso(50), "done_at": iso(40)},
            "w6": {"bot": "analyst", "state": "acked", "acked_at": iso(50), "done_at": iso(40)}}}

    def test_acked_over_6_h_without_a_result_is_one_cause(self):
        c = D.wake_causes(self.items(), NOW)
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]["id"], c[0]["n"], c[0]["oldest_h"]), ("wake_acked_6h", 3, 100))
        self.assertIn("producer 2", c[0]["sample"])
        self.assertFalse(CODE.search(c[0]["label"]), c[0]["label"])

    def test_a_list_of_items_and_broken_rows_are_tolerated(self):
        lst = list(self.items()["items"].values()) + ["junk", {"state": "acked", "acked_at": "not a date"}]
        self.assertEqual(D.wake_causes({"items": lst}, NOW)[0]["n"], 3)
        self.assertEqual(D.wake_causes(None, NOW), [])


class ManyBecomeOne(unittest.TestCase):
    def test_hundreds_of_items_are_still_one_cause_each(self):
        ap = autopost([(f"r{i}", "x", 60 + i) for i in range(300)])
        wi = {"items": {f"w{i}": {"bot": "producer", "state": "acked", "acked_at": iso(10), "done_at": None} for i in range(500)}}
        ho = [(f"j{i}", "r", "pending", NOW.timestamp() - 90000) for i in range(200)]
        cs = D.hold_causes(ap, NOW) + D.wake_causes(wi, NOW) + D.handoff_causes(ho, NOW)
        self.assertEqual([(c["id"], c["n"]) for c in cs], [("hold_48h", 300), ("wake_acked_6h", 500), ("handoff_24h", 200)])
        self.assertTrue(all(len(c["refs"]) <= 20 for c in cs))


class DisplayOnly(unittest.TestCase):
    def causes(self):
        ap = autopost([("a", "x", 500)])
        wi = {"items": {"w": {"bot": "producer", "state": "acked", "acked_at": iso(400), "done_at": None}}}
        return D.hold_causes(ap, NOW) + D.wake_causes(wi, NOW) + D.handoff_causes([("j", "r", "pending", NOW.timestamp() - 400 * 3600)], NOW)

    def test_no_wake_no_card_no_text_even_when_long_overdue(self):
        cs = self.causes()
        D.stamp_due(cs, {}, NOW)
        self.assertTrue(all(c["overdue"] for c in cs))
        wakes, cards = [], []
        acts = D.route(cs, {}, {}, {"now": NOW, "wake": lambda *a: wakes.append(a), "card": lambda *a: cards.append(a)})
        self.assertEqual((acts, wakes, cards), ([], [], []))
        for p in ("Vincent", "Elle"):
            self.assertEqual([t for t in D.texts_for(p, cs, NOW) if not t["id"].startswith("doctor:claude_list:")], [])   # codefaults-1203: + one quiet count line

    def test_an_ordinary_cause_still_routes_as_before(self):
        cs = D.group([{"source": "ask", "ref": "k", "bot": "producer", "age_h": 5, "text": "render cap", "model": "M1"},
                      {"source": "ask", "ref": "k2", "bot": "producer", "age_h": 5, "text": "Reel Worker slots are busy", "model": "M1"}], NOW)
        D.stamp_due(cs, {}, NOW)
        wakes, cards = [], []
        D.route(cs + self.causes(), {}, {}, {"now": NOW, "wake": lambda *a: wakes.append(a), "card": lambda *a: cards.append(a)})
        self.assertEqual([w[1] for w in wakes], ["producer"])     # worker_slots wakes the producer; the new causes add nothing
        self.assertEqual(cards, [])
        self.assertEqual([t["id"].split(":")[1] for t in D.texts_for("Vincent", cs + self.causes(), NOW) if not t["id"].startswith("doctor:claude_list:")], ["render_cap"])


class Wired(unittest.TestCase):
    def test_run_adds_the_stale_causes_once(self):
        import types
        from unittest import mock
        ap = autopost([("a", "x", 60)])
        st, ds = types.ModuleType("steer"), types.ModuleType("day_shape")
        st.view = lambda: {"lamps": []}
        ds.doctor_causes = lambda now: []
        with mock.patch.dict(sys.modules, {"steer": st, "day_shape": ds}), mock.patch.object(D, "collect", lambda now: []), mock.patch.object(D, "probes", lambda now, items: {}), \
                mock.patch.object(D, "_live_fns", lambda dry: {"now": NOW, "wake": lambda *a: None, "card": lambda *a: None}), \
                mock.patch.object(D, "stale_inputs", lambda: (ap, {"items": {}}, [])), \
                mock.patch.object(D, "nightly_record", lambda: None), \
                mock.patch.object(D, "loop_ages", lambda now: {}), mock.patch.object(D, "goal_causes", lambda now: []):
            out = D.run(dry=True)
        ids = [c["id"] for c in out["causes"]]
        self.assertEqual(ids.count("hold_48h"), 1)


if __name__ == "__main__":
    unittest.main()
