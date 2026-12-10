"""Story flow (Vincent Nov 25 "Yeah do it" on: "status bar for each one above ... she only reviews when the stories finish all
stories queues and counts drop off for Elle to select and fill in, some will fail and she can either send to redo or fill in new
one"). Pure: stub items, masters, jobs. Rules proved here:
  R1 one status bar per Story type for 14 days: posted / scheduled / ready / in review / in making / sent / needed, and a Story made
     but not reviewed yet never counts as needed (the old count dropped it and invited over-sending).
  R2 Review opens per sitting: a Story made from a sitting is held until every Story sent in that sitting is made (or failed);
     72 h after the first one was made the sitting opens anyway. Old auto-picked Stories (no sent record) are never held.
  R3 a failed or rejected Story is a call for Elle: Redo (same source, made again by its maker, at most 2) or Replace (dropped,
     its slot counts as needed again).
  R4 one needed number: the Board (coo_hud) and the Sourcing page read the same function."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import story_sources as SS  # noqa: E402

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def iso(h_ago: float) -> str:
    return (NOW - timedelta(hours=h_ago)).isoformat(timespec="seconds")


def sent(iid, purpose, h_ago, model="M1", media="image", **extra):
    s = {"by": "Elle", "at": iso(h_ago), "purpose": purpose, "model": model, **extra}
    return {"id": iid, "handle": iid.split(":")[0], "media_type": media, "path": "/x.jpg", "sent": s}


def master(sha, h_ago, decision=None, both="ready", why=""):
    return {"sha": sha, "added_at": iso(h_ago), "decision": decision, "both": both, "why": why}


class Stage(unittest.TestCase):
    def st(self, it, masters=(), jobs=()):
        return SS.item_stage(it, list(masters), list(jobs), NOW)["stage"]

    def test_sent_no_job_no_master(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 1)), "sent")

    def test_open_job_is_making(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5), jobs=[{"state": "running", "ts": NOW.timestamp() - 3600}]), "making")

    def test_master_waiting_both_back_is_review(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5), [master("s1", 2)]), "review")

    def test_master_waiting_both_pending_is_making(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5), [master("s1", 2, both="pending")]), "making")

    def test_approved_is_done(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5), [master("s1", 2, decision="approved")]), "done")

    def test_rejected_is_a_call(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5), [master("s1", 2, decision="skipped", why="face off")]), "rejected")

    def test_job_over_without_master_failed(self):
        it = sent("a:1", "selfie", 30)
        self.assertEqual(self.st(it, jobs=[{"state": "completed", "ts": NOW.timestamp() - 20 * 3600}]), "failed")
        self.assertEqual(self.st(it, jobs=[{"state": "failed", "ts": NOW.timestamp() - 20 * 3600}]), "failed")

    def test_video_selfie_cannot_be_made(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 1, media="video")), "failed")

    def test_replaced_leaves_the_flow(self):
        self.assertEqual(self.st(sent("a:1", "selfie", 5, replaced={"by": "Elle", "at": iso(1)}),
                                 [master("s1", 2, decision="skipped")]), "replaced")

    def test_redo_after_reject_is_making_then_review(self):
        it = sent("a:1", "selfie", 50, redo=[{"by": "Elle", "at": iso(10)}])
        self.assertEqual(self.st(it, [master("s1", 30, decision="skipped")]), "making")
        self.assertEqual(self.st(it, [master("s1", 30, decision="skipped"), master("s2", 2)]), "review")

    def test_redo_nothing_back_in_24h_is_failed_again(self):
        it = sent("a:1", "selfie", 80, redo=[{"by": "Elle", "at": iso(SS.REDO_STALL_H + 1)}])
        self.assertEqual(self.st(it, [master("s1", 60, decision="skipped")]), "failed")


class Hold(unittest.TestCase):
    def test_sitting_held_until_all_made(self):
        items = {"a:1": sent("a:1", "selfie", 10), "a:2": sent("a:2", "selfie", 9.5), "a:3": sent("a:3", "cta_selfie", 9)}
        mb = {"a:1": [master("s1", 2)], "a:2": [master("s2", 1)]}
        out = SS.review_hold(items, mb, {}, NOW)
        self.assertEqual(set(out["hold"]), {"s1", "s2"})
        self.assertEqual([(b["made"], b["total"], b["open"]) for b in out["batches"]], [(2, 3, False)])

    def test_sitting_opens_when_last_one_made(self):
        items = {"a:1": sent("a:1", "selfie", 10), "a:2": sent("a:2", "selfie", 9.5), "a:3": sent("a:3", "cta_selfie", 9)}
        mb = {"a:1": [master("s1", 2)], "a:2": [master("s2", 1)], "a:3": [master("s3", 0.5)]}
        out = SS.review_hold(items, mb, {}, NOW)
        self.assertEqual(out["hold"], {})
        self.assertTrue(out["batches"][0]["open"])

    def test_failed_item_does_not_block_its_sitting(self):
        items = {"a:1": sent("a:1", "selfie", 10), "a:2": sent("a:2", "selfie", 9.5, media="video")}
        out = SS.review_hold(items, {"a:1": [master("s1", 2)]}, {}, NOW)
        self.assertEqual(out["hold"], {})

    def test_stalled_sitting_opens_after_72h(self):
        items = {"a:1": sent("a:1", "selfie", 100), "a:2": sent("a:2", "selfie", 99)}
        mb = {"a:1": [master("s1", SS.BATCH_STALL_H + 1)]}
        out = SS.review_hold(items, mb, {}, NOW)
        self.assertEqual(out["hold"], {})
        self.assertTrue(out["batches"][0]["open"])
        self.assertIn("still making", out["batches"][0]["why"])

    def test_later_sitting_never_holds_an_earlier_one(self):
        items = {"a:1": sent("a:1", "selfie", 40), "b:1": sent("b:1", "selfie", 2)}
        mb = {"a:1": [master("s1", 20)]}
        out = SS.review_hold(items, mb, {}, NOW)
        self.assertEqual(out["hold"], {})
        self.assertEqual([(b["made"], b["total"], b["open"]) for b in out["batches"]], [(1, 1, True), (0, 1, False)])

    def test_redo_in_open_sitting_holds_nothing(self):
        it = sent("a:1", "selfie", 40, redo=[{"by": "Elle", "at": iso(5)}])
        items = {"a:1": it, "a:2": sent("a:2", "selfie", 39)}
        mb = {"a:1": [master("s1", 30, decision="skipped")], "a:2": [master("s2", 30)]}
        out = SS.review_hold(items, mb, {}, NOW)
        self.assertEqual(out["hold"], {})


class Bars(unittest.TestCase):
    BASE = {"scenery_daily": {"posted": 0, "scheduled": 0, "ready": 0, "review": 0, "fix_making": 0},
            "selfie": {"posted": 2, "scheduled": 2, "ready": 3, "review": 5, "fix_making": 1},
            "cta_selfie": {"posted": 0, "scheduled": 0, "ready": 0, "review": 0, "fix_making": 0}}

    def test_segments_and_needed(self):
        items = {"a:1": sent("a:1", "selfie", 10), "a:2": sent("a:2", "selfie", 9.5),
                 "a:3": sent("a:3", "cta_selfie", 9, media="video")}
        mb = {"a:1": [master("s1", 2)]}
        out = SS.flow("M1", items, mb, {}, self.BASE, NOW)
        row = {r["type"]: r for r in out["types"]}["selfie"]
        # a:1 made but held (its sitting waits for a:2, a:3 failed): counts as in making, never as needed
        self.assertEqual({k: row[k] for k in ("posted", "scheduled", "ready", "review", "making", "sent")},
                         {"posted": 2, "scheduled": 2, "ready": 3, "review": 4, "making": 2, "sent": 1})
        self.assertEqual(row["needed"], 0)
        cta = {r["type"]: r for r in out["types"]}["cta_selfie"]
        self.assertEqual((cta["failed"], cta["needed"]), (1, 14))
        self.assertEqual(out["total"], 14 + 0 + 14)
        self.assertEqual([c["item_id"] for c in out["calls"]], ["a:3"])

    def test_made_unreviewed_never_counts_as_needed(self):
        """Break-test for the old count: 5 sent selfies made and waiting in Review leave needed at 14 - 5."""
        items = {f"a:{i}": sent(f"a:{i}", "selfie", 30) for i in range(5)}
        mb = {f"a:{i}": [master(f"s{i}", 20)] for i in range(5)}
        base = {t: {"posted": 0, "scheduled": 0, "ready": 0, "review": 5 if t == "selfie" else 0, "fix_making": 0} for t in SS.TYPES}
        row = {r["type"]: r for r in SS.flow("M1", items, mb, {}, base, NOW)["types"]}["selfie"]
        self.assertEqual(row["needed"], 9)

    def test_replace_drops_the_bar(self):
        it = sent("a:1", "selfie", 30)
        mb = {"a:1": [master("s1", 20, decision="skipped", why="hands")]}
        base = {t: {"posted": 0, "scheduled": 0, "ready": 0, "review": 0, "fix_making": 0} for t in SS.TYPES}
        before = SS.flow("M1", {"a:1": it}, mb, {}, base, NOW)
        row = {r["type"]: r for r in before["types"]}["selfie"]
        self.assertEqual((row["rejected"], row["needed"]), (1, 14))
        self.assertEqual(before["calls"][0]["why"], "hands")
        self.assertTrue(before["calls"][0]["can_redo"])
        it2 = {**it, "sent": {**it["sent"], "replaced": {"by": "Elle", "at": iso(1)}}}
        after = SS.flow("M1", {"a:1": it2}, mb, {}, base, NOW)
        self.assertEqual(after["calls"], [])

    def test_compat_keys_for_the_board(self):
        out = SS.flow("M1", {}, {}, {}, self.BASE, NOW)
        for r in out["types"]:
            self.assertEqual(r["need"], r["needed"])
            self.assertIn("ready", r)
            self.assertIn("sent_waiting", r)


class Act(unittest.TestCase):
    class SI:
        def __init__(self):
            self.marks = []

        def mark(self, item_id, kind, *, by):
            self.marks.append((item_id, kind, by))
            return {"item_id": item_id, kind: {"by": by}}

    def call(self, stage, action="redo", person="Elle", purpose="selfie", redos=0):
        si, wakes = self.SI(), []
        res = SS.act(person, action, "a:1",
                     stage_of=lambda iid: {"stage": stage, "type": purpose, "redos": redos, "why": "x"},
                     si=si, wake=lambda task: wakes.append(task) or "oneoff:" + task["key"])
        return res, si.marks, wakes

    def test_only_vincent_or_elle(self):
        with self.assertRaises(PermissionError):
            self.call("failed", person="Rosie")

    def test_replace_marks_and_never_wakes(self):
        res, marks, wakes = self.call("rejected", action="replace")
        self.assertEqual(marks, [("a:1", "replaced", "Elle")])
        self.assertEqual(wakes, [])

    def test_redo_marks_first_then_wakes_the_maker(self):
        res, marks, wakes = self.call("failed")
        self.assertEqual(marks, [("a:1", "redo", "Elle")])
        self.assertEqual(len(wakes), 1)
        self.assertEqual(wakes[0]["bot"], "image_producer")
        self.assertIn("a:1", wakes[0]["note"])
        self.assertTrue(wakes[0]["key"].endswith("-1"))

    def test_redo_cap(self):
        with self.assertRaises(ValueError):
            self.call("failed", redos=SS.REDO_CAP)

    def test_redo_refused_while_still_in_flow(self):
        for st in ("sent", "making", "review", "done"):
            with self.assertRaises(ValueError):
                self.call(st)

    def test_scenery_has_no_maker_to_redo(self):
        with self.assertRaises(ValueError):
            self.call("failed", purpose="scenery_daily")
        res, marks, wakes = self.call("failed", action="replace", purpose="scenery_daily")
        self.assertEqual(marks, [("a:1", "replaced", "Elle")])


class InspoMark(unittest.TestCase):
    """story_inspo owns the sent record: mark() writes redo / replaced on it, through its own lock."""

    def test_mark_writes_on_the_sent_record(self):
        import story_inspo as SIN
        old = SIN.STORE, SIN.LOCK
        with tempfile.TemporaryDirectory() as td:
            SIN.STORE, SIN.LOCK = Path(td) / "s.json", Path(td) / ".l"
            d = SIN._empty()
            d["items"] = {"a:1": sent("a:1", "selfie", 5), "a:2": {"id": "a:2", "handle": "a"}}
            SIN.STORE.write_text(json.dumps(d))
            try:
                SIN.mark("a:1", "redo", by="Elle")
                SIN.mark("a:1", "replaced", by="Elle")
                with self.assertRaises(ValueError):
                    SIN.mark("a:2", "redo", by="Elle")   # never sent
                with self.assertRaises(PermissionError):
                    SIN.mark("a:1", "redo", by="Rosie")
                s = json.loads(SIN.STORE.read_text())["items"]["a:1"]["sent"]
                self.assertEqual(len(s["redo"]), 1)
                self.assertEqual(s["replaced"]["by"], "Elle")
                self.assertEqual(s["purpose"], "selfie")
            finally:
                SIN.STORE, SIN.LOCK = old


class ReviewHeld(unittest.TestCase):
    """review_queue: a held Story is not decidable; the refusal says it waits for its batch."""

    def test_decide_on_held_story_refused(self):
        import review_queue as RQ
        view = {"items": [], "pending": [], "reviewed": [], "held_keys": ["story:abc"],
                "making": {"made": 2, "total": 5}}
        r = RQ.content_decide("Elle", "story:abc", "", "approve", view=view)
        self.assertFalse(r["ok"])
        self.assertIn("2 of 5", r["error"])

    def test_split_moves_held_items(self):
        import review_queue as RQ
        items = [{"key": "story:a", "sha": "a"}, {"key": "story:b", "sha": "b"}]
        shown, held = RQ._hold_split(items, {"a": 0})
        self.assertEqual([i["key"] for i in shown], ["story:b"])
        self.assertEqual([i["key"] for i in held], ["story:a"])


class OneNumber(unittest.TestCase):
    def test_board_reads_the_sourcing_function(self):
        import coo_hud as CH
        old = SS.needed_live
        try:
            SS.needed_live = lambda model="M1": {"types": [], "total": 7, "marker": True}
            self.assertEqual(CH._r_story_need(), {"types": [], "total": 7, "marker": True})
        finally:
            SS.needed_live = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
