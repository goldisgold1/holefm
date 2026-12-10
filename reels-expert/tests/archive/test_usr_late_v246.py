"""v246 tests (task_v246 items 3 + 5): the first-frame audit bar is 70; a late Analyst score after the 30-min flag is kept.
Sandbox: a COPY of core + temp state; the live EC03 audit row is COPIED in read-only (arg 2 = live state/usr_frame.json).

  /home/admin/reels-expert/.venv/bin/python tests/test_usr_late_v246.py <core dir> [live usr_frame.json]"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "/root/v246/sb/core")
LIVE = Path(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else None
TMP = Path(tempfile.mkdtemp(prefix="v246uf_"))
shutil.copytree(SRC, TMP / "core", symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*"))
(TMP / "state").mkdir()
for k in [m for m in list(sys.modules) if m in ("usr_frame", "reel_factory", "system_map")]:
    sys.modules.pop(k, None)
sys.path[:] = [str(TMP / "core")] + [p for p in sys.path if "reels-expert" not in p]
import usr_frame as UF  # noqa: E402

assert str(UF.STORE).startswith(str(TMP)), "sandbox leak"
UF.kick = lambda reason: None


def audit(aid, status, resolution, chosen, attempts, flags, late=None, mode="swap"):
    return {"audit_id": aid, "ec_id": "EC-" + aid, "job_id": "job-" + aid, "status": status, "resolution": resolution,
            "chosen_attempt": chosen, "flags": flags, "attempts": attempts, "audit": {"mode": mode}, "feedback": [],
            "created_at": "2026-10-29T14:00:00Z", **({"late_scores": late} if late else {})}


def att(n, score=None, missing=None):
    return {"n": n, "image": f"/x/{n}.png", **({"score": score} if score is not None else {}), "must_keep_missing": missing or []}


TIMEOUT = "no Analyst score within 30 min: best/latest frame goes on"


def seed(*aus):
    d = UF._empty()
    for a in aus:
        d["audits"][a["audit_id"]] = a
    UF._save(d)


class Bar(unittest.TestCase):
    def test_bar_is_70(self):
        self.assertEqual((UF.US_FIT_MIN, UF.KEEP_ORIGINAL_MIN), (75, 75))   # 2026-11-07 R-FRAME-BAR 75 ("Yes, fix all")
        import reel_factory as RF
        self.assertEqual(RF.SWAP_MIN, 70)
        txt = (TMP / "core" / "usr_frame.py").read_text()
        self.assertIn("Nah score above 70 is cool", txt)
        self.assertIn("keep original if 75+", txt)          # the v215 owner quote stays verbatim

    def test_system_map_r2_reads_70(self):
        import system_map as SM
        self.assertIn('"SWAP_MIN = 70"', (TMP / "core" / "system_map.py").read_text())
        self.assertTrue(hasattr(SM, "r2"))

    def test_swap_pass_at_70(self):
        seed(audit("A1", "awaiting_score", None, None, [att(1)], []))
        r = UF.score("A1", 1, value=75, breakdown=None, feedback="ok", by="analyst", request_id="r1")   # 2026-11-07: bar 75
        self.assertEqual(r["status"], "pass")
        seed(audit("A2", "awaiting_score", None, None, [att(1)], []))
        r = UF.score("A2", 1, value=74, breakdown=None, feedback="meh", by="analyst", request_id="r2")
        self.assertNotEqual(r["status"], "pass")


class Late(unittest.TestCase):
    def test_late_score_for_used_frame_passes(self):
        seed(audit("L1", "flagged", TIMEOUT, 1, [att(1)], ["usr_frame_flagged"]))
        r = UF.score("L1", 1, value=80, breakdown=None, feedback="late", by="analyst", request_id="r3")
        self.assertEqual(r["status"], "pass")
        self.assertIn("usr_frame_late_pass", r["flags"])
        self.assertNotIn("usr_frame_flagged", r["flags"])
        self.assertEqual(r["chosen_attempt"], 1)
        d = UF.load()
        self.assertEqual(d["audits"]["L1"]["late_scores"][0]["applied"], "pass")
        self.assertTrue(any(x.get("event") == "late_pass" for x in d["log"]))

    def test_late_low_or_other_frame_or_missing_stays_flagged(self):
        seed(audit("L2", "flagged", TIMEOUT, 1, [att(1)], ["usr_frame_flagged"]),
             audit("L3", "flagged", TIMEOUT, 2, [att(1), att(2)], ["usr_frame_flagged"]),
             audit("L4", "flagged", TIMEOUT, 1, [att(1)], ["usr_frame_flagged"]))
        self.assertEqual(UF.score("L2", 1, value=65, breakdown=None, feedback="", by="a", request_id="x")["status"], "flagged")
        self.assertEqual(UF.score("L3", 1, value=90, breakdown=None, feedback="", by="a", request_id="y")["status"], "flagged")
        self.assertEqual(UF.score("L4", 1, value=88, breakdown=None, feedback="", by="a", request_id="z",
                                  must_keep_missing=["red cup"])["status"], "flagged")
        d = UF.load()
        self.assertIn("another frame", d["audits"]["L3"]["late_scores"][0]["applied"])

    def test_real_low_score_flag_is_not_upgraded(self):
        seed(audit("L5", "flagged", "3 attempts all < 70 (max 2 redos); best attempt 2 = 60", 2, [att(1, 50), att(2, 60), att(3)],
                   ["usr_frame_flagged"], mode="keep"))
        self.assertEqual(UF.score("L5", 3, value=95, breakdown=None, feedback="", by="a", request_id="q")["status"], "flagged")

    def test_late_source_score_clears_unscored_flag(self):
        a = audit("L6", "pass", "x", 1, [att(1, 80)], ["usr_source_unscored"], mode="keep")
        a["source_frame"] = "/x/0.png"
        seed(a)
        r = UF.score("L6", 0, value=76, breakdown=None, feedback="", by="a", request_id="s")   # 2026-11-07: keep bar 75
        self.assertNotIn("usr_source_unscored", r["flags"])

    def test_reconcile_recorded_late_scores_is_idempotent(self):
        seed(audit("L7", "flagged", TIMEOUT, 1, [att(1, 80)], ["usr_frame_flagged"], late=[{"attempt": 1, "score": 80, "at": "t"}]))
        done = UF.reconcile_late(log=lambda *_: None)
        self.assertEqual([(x["audit_id"], x["after"]) for x in done], [("L7", "pass")])
        self.assertEqual(UF.reconcile_late(log=lambda *_: None), [])

    @unittest.skipUnless(LIVE and LIVE.exists(), "no live usr_frame.json given")
    def test_ec03_live_row_recovers(self):
        live = json.loads(LIVE.read_text())["audits"]
        row = copy.deepcopy(next(a for a in live.values() if a.get("ec_id") == "C5-PROD-20261029-EC03"))
        self.assertEqual(row["status"], "flagged")
        seed(row)
        done = UF.reconcile_late(log=lambda *_: None)
        self.assertEqual(len(done), 1)
        au = UF.load()["audits"][row["audit_id"]]
        self.assertEqual(au["status"], "pass")
        self.assertEqual(au["chosen_attempt"], row["chosen_attempt"])
        self.assertEqual(au["ref_pic"], row["ref_pic"])                  # the frame that went on is unchanged
        self.assertIn("80", au["resolution"])


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0], "-v"], exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
