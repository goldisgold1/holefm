"""coohud-1122 Task 7: the Bonus review queue (R-BONUS-REVIEW, Vincent Nov 22: "the probelm with facebook that is overly senstive to
sexual content ... need a BONUS content pipeline that get from stage a , productions reel we make for Elle to review and approve which
account to post on ( bonus account) and future snapcaht if needed"). Nothing posts on a bonus account without Elle's (or Vincent's)
approve for that account and that BOTH file. Pure: temp store, stubs; never the live store."""
import json, os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import bonus_review as BR  # noqa: E402

ACC = [{"id": "FB1", "label": "FB1 Scarlett", "platform": "facebook"}, {"id": "FB2", "label": "FB2", "platform": "facebook"}]


def reel(rv, stage="stage_a", both="/api/reel-workspace/media/a.mp4", approved=True, ec="EC1"):
    return {"ec_id": ec, "rv_id": rv, "stage": stage, "both": both, "title": "t", "account": "@a", "thumb": None, "approved": approved}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = mock.patch.object(BR, "STORE", Path(self.d) / "bonus_review.json"); self.p.start()
        self.a = mock.patch.object(BR, "bonus_accounts", lambda: ACC); self.a.start()

    def tearDown(self):
        self.p.stop(); self.a.stop()


class Candidates(Base):
    def test_stage_a_and_production_with_both_are_candidates_only(self):
        rows = [reel("R1"), reel("R2", "production"), reel("R3", "qual"), reel("R4", approved=False), reel("R5", both=None)]
        self.assertEqual([c["rv_id"] for c in BR.candidates(rows, {})], ["R1", "R2"])

    def test_decided_for_this_file_leaves_and_a_new_file_comes_back(self):
        st = {"items": {BR.key("EC1", "R1"): {"status": "approved", "both": "/api/reel-workspace/media/a.mp4", "accounts": ["FB1"]}}}
        self.assertEqual(BR.candidates([reel("R1")], st), [])
        again = BR.candidates([reel("R1", both="/api/reel-workspace/media/b.mp4")], st)
        self.assertEqual([c["rv_id"] for c in again], ["R1"])
        self.assertTrue(again[0]["again"])


class Decide(Base):
    def test_approve_needs_live_bonus_accounts(self):
        k = BR.key("EC1", "R1")
        with self.assertRaises(ValueError):
            BR.decide("Elle", k, "approve", accounts=[], both="/x.mp4")
        with self.assertRaises(ValueError):
            BR.decide("Elle", k, "approve", accounts=["ig_8"], both="/x.mp4")
        with self.assertRaises(ValueError):
            BR.decide("Elle", k, "reject", both="/x.mp4")
        with self.assertRaises(PermissionError):
            BR.decide("Rosie", k, "approve", accounts=["FB1"], both="/x.mp4")
        r = BR.decide("Elle", k, "approve", accounts=["FB1", "FB1"], both="/x.mp4")
        self.assertTrue(r["ok"])
        rec = json.loads(BR.STORE.read_text())["items"][k]
        self.assertEqual((rec["status"], rec["accounts"], rec["by"], rec["both"]), ("approved", ["FB1"], "Elle", "/x.mp4"))

    def test_may_post_reasons(self):
        ec, rv, f = "EC1", "R1", "/api/reel-workspace/media/a.mp4"
        self.assertEqual(BR.may_post(ec, rv, "FB1", f, {"items": {}}), (False, "not approved for bonus"))
        BR.decide("Vincent", BR.key(ec, rv), "reject", reasons=["Too sexual for Facebook"], both=f)
        self.assertEqual(BR.may_post(ec, rv, "FB1", f), (False, "rejected for bonus: Too sexual for Facebook"))
        BR.decide("Elle", BR.key(ec, rv), "approve", accounts=["FB1"], both=f)
        self.assertTrue(BR.may_post(ec, rv, "FB1", f)[0])
        self.assertEqual(BR.may_post(ec, rv, "FB2", f), (False, "FB2 was not ticked"))
        self.assertEqual(BR.may_post(ec, rv, "FB1", "/api/reel-workspace/media/new.mp4"),
                         (False, "new file since the approval: review it again"))

    def test_hand_post_items_and_done_tick(self):
        f = "/api/reel-workspace/media/a.mp4"
        BR.decide("Elle", BR.key("EC1", "R1"), "approve", accounts=["FB1", "FB2"], both=f, title="Reel one")
        hand = BR.hand_items(BR._load())
        self.assertEqual(sorted(h["account"] for h in hand), ["FB1", "FB2"])
        ticks = []
        with mock.patch.object(BR, "_hand_tick", lambda pid, by: ticks.append((pid, by))):
            BR.done("Elle", BR.key("EC1", "R1"), "FB1")
            BR.done("Elle", BR.key("EC1", "R1"), "FB1")          # a double click counts once
            with self.assertRaises(ValueError):
                BR.done("Elle", BR.key("EC1", "R1"), "FB9")      # not ticked for this Reel
        self.assertEqual(ticks, [("FB1", "Elle")])
        self.assertEqual([h["account"] for h in BR.hand_items(BR._load())], ["FB2"])


class Live(unittest.TestCase):
    def test_live_only_when_rule_is_in_the_live_table(self):
        self.assertFalse(BR.live({"rules": [{"id": "R-AUTOPOST"}], "pending": [{"rule": "R-BONUS-REVIEW"}]}))
        self.assertTrue(BR.live({"rules": [{"id": "R-BONUS-REVIEW", "text": "x"}]}))


class Gates(Base):
    def test_fb_plan_keeps_only_allowed_pairs_when_live(self):
        import repost_pipeline as RPL
        import model_guard as MGU
        rows = [{"ec_id": "EC1", "rv_id": "R1", "output": "/o1.mp4", "test_id": "t"}, {"ec_id": "EC2", "rv_id": "R2", "output": "/o2.mp4", "test_id": "t"}]
        acc = {"facebook": [{"id": "FB1", "label": "FB1"}, {"id": "FB2", "label": "FB2"}]}
        gate = lambda ec, rv, pid, media: ((rv, pid) == ("R1", "FB1"), "no")  # noqa: E731
        with mock.patch.object(RPL, "_read", lambda: {"fb": {}}), mock.patch.object(RPL, "accounts", lambda: acc), \
                mock.patch.object(RPL, "stage_a_reels", lambda: rows), mock.patch.object(MGU, "ok", lambda *a, **k: (True, "")):
            with mock.patch.object(BR, "live", lambda table=None: True):
                p = RPL.fb_plan(gate=gate)
                self.assertEqual([i["key"] for i in p["items"]], ["R1|FB1"])
                self.assertEqual(len(p["held"]), 3)
            with mock.patch.object(BR, "live", lambda table=None: False):
                self.assertEqual(len(RPL.fb_plan(gate=gate)["items"]), 4)

    def test_bonus_check_gains_the_bonus_blocker_for_reels_only(self):
        import reel_post as RP
        import types
        MG = types.SimpleNamespace(check_output=lambda *a: None)   # the real media_gate is root-only on the server

        class RW:
            @staticmethod
            def _read():
                return {"cards": [{"id": "EC1", "variants": [{"id": "R1", "output": "https://x/a.mp4", "qa_status": "passed"}]}]}

            @staticmethod
            def media_path(_):
                return Path("/tmp/x")
        acct = {"platform": "snapchat", "zernio_account_id": "z"}
        with mock.patch.object(RP, "_snap_account", lambda pid: (acct, [])), mock.patch.object(RP, "_rw", lambda: RW), \
                mock.patch.dict(sys.modules, {"media_gate": MG}), mock.patch.object(BR, "live", lambda table=None: True), \
                mock.patch.object(BR, "may_post", lambda *a, **k: (False, "not approved for bonus")):
            c = RP.bonus_check("SC1", content_type="spotlight", ec_id="EC1", rv_id="R1")
            self.assertIn("not approved for bonus (R-BONUS-REVIEW)", c["blockers"])
            with mock.patch("content_ok.story_file_block", lambda *a: None):
                s = RP.bonus_check("SC1", content_type="story", media="https://x/s.jpg")
            self.assertFalse(any("R-BONUS-REVIEW" in b for b in s["blockers"]))
        with mock.patch.object(RP, "_snap_account", lambda pid: (acct, [])), mock.patch.object(RP, "_rw", lambda: RW), \
                mock.patch.dict(sys.modules, {"media_gate": MG}), mock.patch.object(BR, "live", lambda table=None: False):
            self.assertFalse(any("R-BONUS-REVIEW" in b for b in RP.bonus_check("SC1", content_type="spotlight", ec_id="EC1", rv_id="R1")["blockers"]))


class Summary(unittest.TestCase):
    def test_two_reels_today_from_one_post_row_and_one_hand_tick(self):
        now = datetime(2026, 11, 22, 18, 0, tzinfo=timezone.utc)   # 13:00 New York
        rows = [{"kind": "bonus", "profile_id": "FB1", "content_type": "reel", "status": "published", "sent_at": "2026-11-22T15:00:00+00:00"},
                {"kind": "bonus", "profile_id": "FB1", "content_type": "reel", "status": "failed", "sent_at": "2026-11-22T15:00:00+00:00"},
                {"kind": "bonus", "profile_id": "FB1", "content_type": "story", "status": "published", "sent_at": "2026-11-22T15:00:00+00:00"},
                {"kind": "bonus", "profile_id": "FB1", "content_type": "reel", "status": "published", "sent_at": "2026-11-21T15:00:00+00:00"}]
        ticks = {"FB1": {"2026-11-22": 1, "2026-11-21": 3}}
        daily = {"targets": {"reels": 3, "stories": 3}, "channels": [{"id": "FB1", "via": "on_hold", "stories": {"today": 2}}]}
        s = BR.summary(now, rows=rows, ticks=ticks, accounts=ACC[:1], daily=daily, store={"items": {}})
        a = s["accounts"][0]
        self.assertEqual((a["label"], a["reels_today"], a["reels_target"], a["stories_today"], a["stories_target"]),
                         ("FB1 Scarlett", 2, 3, 2, 3))
        self.assertEqual(a["route"], "AdsPower poster waiting")
        self.assertEqual(s["waiting"], 0)


class Http(Base):
    def test_review_paths_serve_the_bonus_tab(self):
        import review_queue as RQ
        import review_cache as RC
        calls = []
        rc = mock.patch.object(RC, "DIR", Path(self.d) / "rc"); rc.start(); self.addCleanup(rc.stop)
        RC.refresh("bonus", {"bonus": lambda: {"items": [{"key": "EC1|R1", "both": "/b.mp4", "title": "T"}]}})
        with mock.patch.object(RQ, "_authorized", lambda h: True), \
                mock.patch.object(RC, "get", lambda tab, person: {"tab": tab, "items": [{"key": "EC1|R1"}], "waiting": 1}), \
                mock.patch.object(RC, "patch", lambda tab, k: calls.append(("patch", tab, k))), \
                mock.patch.object(BR, "decide", lambda *a, **k: calls.append(("decide", a, k)) or {"ok": True}):
            j, code = RQ.http("GET", "/api/review/v1/list", {"tab": ["bonus"], "person": ["Elle"]}, None, "t")
            self.assertEqual((code, j["tab"], j["waiting"]), (200, "bonus", 1))
            j, code = RQ.http("POST", "/api/review/v1/approve", {}, {"person": "Elle", "rv_id": "bonus:EC1|R1", "accounts": ["FB1"]}, "t")
            self.assertEqual(code, 200)
            j, code = RQ.http("POST", "/api/review/v1/sendback", {}, {"person": "Elle", "rv_id": "bonus:EC1|R1", "decision": "reject",
                                                                       "reasons": ["Other"], "note": "n"}, "t")
            self.assertEqual(code, 200)
        dec = [c for c in calls if c[0] == "decide"]
        self.assertEqual(dec[0][1][:3], ("Elle", "EC1|R1", "approve"))
        self.assertEqual(dec[0][2]["accounts"], ["FB1"])
        self.assertEqual(dec[1][1][:3], ("Elle", "EC1|R1", "reject"))
        self.assertIn(("patch", "bonus", "EC1|R1"), calls)


if __name__ == "__main__":
    unittest.main()
