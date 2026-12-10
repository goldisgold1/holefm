"""cleanup-1202 R4-3 (F19 remainder): every writer of a carousel Test's post rows passes the Test's stage to carousel_ofm.apply_post,
so the one-post Stage A / USR repair window and the 6-post Production window apply (R-CAROUSEL-FLOW: Vincent Nov 8 "for carousel
process we only relies on 1 carousels not like 9 different one thats dumb"; R-CAROUSEL-PROD: 6-post windows, Vincent Nov 22).
Writers: core/carousel_flow._save_post (7-day counts), core/carousel_post._link (Zernio post), core/pixel_carousels._link (phone post).
The stage comes from core/carousel_flow.kind_of (the one reader of a carousel Test's stage).
Also: next_test reads the scorer's lesson code (WRITE_CAROUSEL_PVR_LESSON, staged release for core/carousel_ofm) as the lesson step,
and keeps reading the old RUN_CAROUSEL_PVR_REPAIR on stored verdicts (R-REPAIR: "No PVR repair: a PVR miss = a lesson + the next source").
Pure: a stub state module and stubbed stores; nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_cleanup_r43_carousel_stage_1202"""
from __future__ import annotations

import contextlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import carousel_flow as CF  # noqa: E402
import carousel_post as CP  # noqa: E402
import next_test as NT  # noqa: E402
import pixel_carousels as PC  # noqa: E402


def post(n):
    return {"id": f"https://www.instagram.com/p/x{n}", "ec_id": f"EC-{n}", "post_url": f"https://www.instagram.com/p/x{n}",
            "posted_at": "2026-11-20T15:00:00Z"}


def test_row(stage, n_posts, **kw):
    t = {"id": "camp_c1", "evidence_domain": "carousel", "profile_id": "ig_x", "ofm_stage": stage,
         "ofm_metrics": {"posts": [post(i) for i in range(1, n_posts + 1)]}}
    t.update(kw)
    return t


class StubState:
    """The state module as the writers use it: campaigns_lock, get_campaign, upsert_campaign. Live state is never touched."""

    def __init__(self, camp):
        self.camp = camp
        self.saved = []
        self.mod = types.ModuleType("state")
        self.mod.campaigns_lock = contextlib.nullcontext
        self.mod.get_campaign = lambda tid: self.camp if tid == self.camp["id"] else None
        self.mod.upsert_campaign = self._upsert

    def _upsert(self, c):
        self.saved.append(c)
        if c.get("id") == self.camp["id"]:
            self.camp = {**self.camp, **c}


class Base(unittest.TestCase):
    def use(self, camp):
        st = StubState(camp)
        p = mock.patch.dict(sys.modules, {"state": st.mod})
        p.start()
        self.addCleanup(p.stop)
        for mod, name in ((CP, "_test_open"), (PC, "_open")):
            q = mock.patch.object(mod, name, lambda t: True)
            q.start()
            self.addCleanup(q.stop)
        self.cp_saved = []
        q = mock.patch.object(CP, "_save", lambda rid, **kw: self.cp_saved.append(kw) or {"request_id": rid, **kw})
        q.start()
        self.addCleanup(q.stop)
        return st


class FlowCounts(Base):
    """carousel_flow._save_post (the 7-day counts from Zernio)."""

    def test_a_new_post_on_a_one_post_stage_a_test_is_refused(self):
        st = self.use(test_row("stage_a", 1))
        with self.assertRaises(ValueError) as cm:
            CF._save_post("camp_c1", {**post(2), "reach": 900})
        self.assertIn("one post", str(cm.exception))
        self.assertEqual([], st.saved, "nothing is written when the window is full")

    def test_counts_on_the_tests_own_post_still_save(self):
        st = self.use(test_row("stage_a", 1))
        CF._save_post("camp_c1", {**post(1), "reach": 900, "read_at": "2026-11-27T15:00:00Z"})
        posts = st.camp["ofm_metrics"]["posts"]
        self.assertEqual((1, 900), (len(posts), posts[0]["reach"]))

    def test_a_usr_repair_test_is_one_post_too(self):
        self.use(test_row("stage_a", 1, carousel_version="V3"))
        with self.assertRaises(ValueError):
            CF._save_post("camp_c1", post(2))


class ZernioLink(Base):
    """carousel_post._link (a live Zernio carousel becomes the Test's post row)."""

    def link(self, n):
        return CP._link({"request_id": f"r{n}", "test_id": "camp_c1", "ec_id": f"EC-{n}",
                         "post_url": f"https://www.instagram.com/p/x{n}", "published_at": "2026-11-20T15:00:00Z"})

    def test_second_post_on_a_stage_a_test_is_not_linked(self):
        st = self.use(test_row("stage_a", 1))
        self.link(2)
        self.assertEqual(1, len(self.cp_saved))
        self.assertIs(False, self.cp_saved[0].get("linked"))
        self.assertIn("one post", self.cp_saved[0].get("link_error") or "")
        self.assertEqual(1, len(st.camp["ofm_metrics"]["posts"]))

    def test_first_post_on_a_stage_a_test_links(self):
        st = self.use(test_row("stage_a", 0))
        self.link(1)
        self.assertIs(True, self.cp_saved[0].get("linked"))
        self.assertEqual(1, len(st.camp["ofm_metrics"]["posts"]))

    def test_production_window_takes_six_and_refuses_the_seventh(self):
        st = self.use(test_row("production", 5))
        self.link(6)
        self.assertIs(True, self.cp_saved[-1].get("linked"))
        self.assertEqual(6, len(st.camp["ofm_metrics"]["posts"]))
        self.link(7)
        self.assertIs(False, self.cp_saved[-1].get("linked"))
        self.assertIn("6 posts", self.cp_saved[-1].get("link_error") or "")
        self.assertEqual(6, len(st.camp["ofm_metrics"]["posts"]))


class PhoneLink(Base):
    """pixel_carousels._link (a phone carousel becomes the Test's post row)."""

    def link(self, n):
        return PC._link({"request_id": f"r{n}", "test_id": "camp_c1", "ec_id": f"EC-{n}",
                         "post_url": f"https://www.instagram.com/p/x{n}", "published_at": "2026-11-20T15:00:00Z"})

    def test_second_phone_post_on_a_stage_a_test_is_not_linked(self):
        st = self.use(test_row("stage_a", 1))
        self.link(2)
        self.assertIs(False, self.cp_saved[-1].get("linked"))
        self.assertIn("one post", self.cp_saved[-1].get("link_error") or "")
        self.assertEqual(1, len(st.camp["ofm_metrics"]["posts"]))

    def test_seventh_phone_post_on_a_production_window_is_not_linked(self):
        st = self.use(test_row("production", 6))
        self.link(7)
        self.assertIs(False, self.cp_saved[-1].get("linked"))
        self.assertEqual(6, len(st.camp["ofm_metrics"]["posts"]))

    def test_a_baseline_test_keeps_the_old_cap(self):
        st = self.use(test_row("baseline", 3))
        self.link(4)
        self.assertIs(True, self.cp_saved[-1].get("linked"))
        self.assertEqual(4, len(st.camp["ofm_metrics"]["posts"]))


class PvrLesson(unittest.TestCase):
    """The scorer's PVR miss is a lesson step, under the new code and the old one."""

    def steps(self, act):
        t = {"id": "camp_c1", "evidence_domain": "carousel", "profile_id": "ig_x", "ofm_stage": "stage_a"}
        cq = types.ModuleType("carousel_qualification")
        cq.dataset = lambda: {"posts": []}   # the carousel qualification store is never read here
        with mock.patch.dict(sys.modules, {"carousel_qualification": cq}):
            out = NT.lane_steps([t], {"camp_c1": {"gate_status": "BELOW_TARGET", "next_action": act, "first_failed_kpi": "PVR",
                                                  "reason": "PVR under 2.5%"}})
        return [s for s in out if s.get("test_id") == "camp_c1" and s.get("code") != "WRITE_LESSON"]

    def test_new_lesson_code_is_the_lesson_step(self):
        s = self.steps("WRITE_CAROUSEL_PVR_LESSON")
        self.assertEqual(["CAROUSEL_PVR_MISS"], [x["code"] for x in s])
        self.assertIn("lesson", s[0]["title"])
        self.assertNotIn("repair package", s[0]["title"])

    def test_old_code_on_stored_verdicts_still_reads_as_the_lesson(self):
        self.assertEqual(["CAROUSEL_PVR_MISS"], [x["code"] for x in self.steps("RUN_CAROUSEL_PVR_REPAIR")])


if __name__ == "__main__":
    unittest.main()
