"""fixes2-1130 item 1: a finished render whose video is not on its card goes red with the job id (doctor cause render_no_card), judged
on the CARD (the hand-off rescue attaches to the card and never changes the bridge row); bridge rows of those jobs are no longer counted
as "not handed on"; the window is the setting render_handoff_h (core/factory_settings, default 1 h). Stubs and temp files only.
Run: .venv/bin/python -m unittest tests.test_fixes2_render_card_1130"""
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="fx2render-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as D  # noqa: E402
import factory_settings as FS  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
T = NOW.timestamp()
URL = "https://ai.example.test/bridge/files/abc/EC1-higgsfield-wan3_0-1234.mp4"


def r(job="job-1", ec="EC1", h=2.0, url=URL):
    return {"job": job, "ec": ec, "rv": f"{ec}-RV1", "url": url, "done": T - h * 3600}


def card(ec="EC1", output=None, completed=None, hist=(), published=None):
    v = {"id": f"{ec}-RV1", "output": output, "completed_at": completed, "output_history": list(hist)}
    if published:
        v["published_url"] = published
    return {"id": ec, "variants": [v]}


def iso(h):
    return (NOW - timedelta(hours=h)).isoformat()


class RenderOnCard(unittest.TestCase):
    def test_a_render_not_on_its_card_after_the_window_is_red_with_the_job_id(self):
        cs = D.render_causes([r(h=2)], {"EC1": card()}, NOW, 1.0)
        self.assertEqual(len(cs), 1)
        self.assertEqual((cs[0]["id"], cs[0]["n"], cs[0]["refs"], cs[0]["station"]), ("render_no_card", 1, ["job-1"], "made"))
        self.assertIn("1 h", cs[0]["label"])

    def test_inside_the_window_is_not_red(self):
        self.assertEqual(D.render_causes([r(h=0.5)], {"EC1": card()}, NOW, 1.0), [])

    def test_the_window_is_the_setting(self):
        self.assertEqual(D.render_causes([r(h=2)], {"EC1": card()}, NOW, 3.0), [])
        self.assertEqual(len(D.render_causes([r(h=4)], {"EC1": card()}, NOW, 3.0)), 1)

    def test_healthy_on_the_card_by_file_name_by_job_id_or_in_history(self):
        self.assertEqual(D.render_on_card(r(), card(output=URL, completed=iso(1))), "reached")
        self.assertEqual(D.render_on_card(r(), card(output="https://x.test/bridge/files/q/job-1_EC1_001.mp4")), "reached")
        old = {"output": URL, "replaced_at": iso(1)}
        self.assertEqual(D.render_on_card(r(), card(output="/api/reel-workspace/media/" + "a" * 32 + ".mp4", hist=[old])), "reached")
        self.assertEqual(D.render_causes([r(h=5)], {"EC1": card(output=URL)}, NOW, 1.0), [])

    def test_a_stored_copy_is_matched_by_the_worker_file_sha(self):
        f = TMP / "work" / "job-1" / "output"
        f.mkdir(parents=True)
        (f / "EC1-x.mp4").write_bytes(b"video bytes")
        sha = hashlib.sha256(b"video bytes").hexdigest()[:32]
        c = card(output=f"/api/reel-workspace/media/{sha}.mp4", completed=iso(3))
        self.assertEqual(D.render_on_card(r(h=4), c, lambda j: D._worker_shas(j, TMP / "work")), "reached")
        other = card(output="/api/reel-workspace/media/" + "b" * 32 + ".mp4", completed=iso(5))
        self.assertNotEqual(D.render_on_card(r(h=4), other, lambda j: D._worker_shas(j, TMP / "work")), "reached")

    def test_a_later_output_from_another_render_is_not_red(self):
        c = card(output="https://x.test/bridge/files/z/EC1-later.mp4", completed=iso(1))
        self.assertEqual(D.render_on_card(r(h=3), c), "replaced")
        self.assertEqual(D.render_causes([r(h=3)], {"EC1": c}, NOW, 1.0), [])

    def test_a_later_output_on_another_version_does_not_hide_this_one(self):
        c = {"id": "EC1", "variants": [{"id": "EC1-RV1", "output": "https://x.test/f/EC1-other.mp4", "completed_at": iso(1)},
                                       {"id": "EC1-RV2", "output": None}]}
        self.assertNotIn(D.render_on_card({**r(h=3), "rv": "RV2"}, c), ("reached", "replaced"))
        self.assertEqual(D.render_on_card({**r(h=3), "rv": "EC1-RV1"}, c), "replaced")

    def test_a_job_id_inside_a_longer_job_id_is_not_a_match(self):
        c = card(output="https://x.test/bridge/files/q/job-1r_EC1_001.mp4", completed=iso(9))
        self.assertNotEqual(D.render_on_card(r(h=6), c), "reached")
        c = card(output="https://x.test/bridge/files/q/job-1_EC1_001.mp4", completed=iso(9))
        self.assertEqual(D.render_on_card(r(h=6), c), "reached")

    def test_reasons_are_counted_in_the_sample(self):
        pub = card(ec="EC2", output="/api/reel-workspace/media/" + "c" * 32 + ".mp4", completed=iso(200), published="https://ig/p")
        cs = D.render_causes([r(h=3), r(job="job-2", ec="EC2", h=60, url="https://x.test/f/EC2-new.mp4"), r(job="job-3", ec="EC9", h=9)],
                             {"EC1": card(), "EC2": pub}, NOW, 1.0, {"job-2": "card already has an output"})
        self.assertEqual(cs[0]["n"], 3)
        self.assertEqual(cs[0]["refs"][0], "job-2")                       # oldest first
        self.assertIn("already published", cs[0]["sample"])
        self.assertIn("hand-off rescue: card already has an output", cs[0]["sample"])
        self.assertIn("no card", cs[0]["sample"])


class BridgeRowsNotDoubleCounted(unittest.TestCase):
    def test_rows_of_renders_judged_on_the_card_are_skipped(self):
        rows = [("job-1", "EC1", "pending", T - 30 * 3600), ("job-slides", "EC-1·slide-01", "pending", T - 400 * 3600)]
        old = D.handoff_causes(rows, NOW)
        self.assertEqual(old[0]["n"], 2)                                     # before: every pending row
        new = D.handoff_causes(rows, NOW, {"job-1"})
        self.assertEqual((new[0]["n"], new[0]["refs"]), (1, ["job-slides:EC-1·slide-01"]))
        self.assertEqual(D.handoff_causes(rows[:1], NOW, {"job-1"}), [])


class LiveReader(unittest.TestCase):
    def test_render_rows_reads_completed_or_blocked_jobs_with_a_final_video_only(self):
        db = TMP / "q.sqlite"
        con = sqlite3.connect(db)
        con.execute("create table jobs(job_id TEXT, state TEXT, created_at REAL, updated_at REAL, result TEXT)")
        con.execute("create table events(job_id TEXT, kind TEXT, data TEXT)")
        con.execute("create table handoffs(job_id TEXT, ec_card TEXT)")
        res = json.dumps({"reason": "claude_blocked", "details": "Render done but attach refused: 409 first-frame gate"})
        for j, st in (("job-a", "completed"), ("job-b", "completed"), ("job-c", "blocked"), ("job-d", "failed"), ("job-x-img-1", "completed")):
            con.execute("insert into jobs values (?, ?, ?, ?, ?)", (j, st, T - 3600 * 5, T - 3600 * 4, res if st == "blocked" else None))
            con.execute("insert into events values (?, 'stage', ?)", (j, json.dumps({"stage": "video_master", "url": URL, "ec_card": "EC1"})))
        con.execute("update events set data = ? where job_id = 'job-b'", (json.dumps({"stage": "first_frame", "url": "x.png"}),))
        con.commit()
        con.close()
        rows = D.render_rows(f"file:{db}?mode=ro", now=NOW)
        self.assertEqual(sorted(x["job"] for x in rows), ["job-a", "job-c"])          # failed jobs and images are not Reel renders
        a = next(x for x in rows if x["job"] == "job-a")
        c = next(x for x in rows if x["job"] == "job-c")
        self.assertEqual((a["ec"], a["url"], a["blocked"]), ("EC1", URL, None))
        self.assertIn("attach refused", c["blocked"])
        cs = D.render_causes([c], {"EC1": card()}, NOW, 1.0)                           # a paid render blocked at the attach is red
        self.assertEqual(cs[0]["refs"], ["job-c"])
        self.assertIn("job blocked after the render (Render done but attach refused", cs[0]["sample"])
        self.assertEqual(D.render_rows(f"file:{TMP / 'none.sqlite'}?mode=ro", now=NOW), [])

    def test_a_stub_doctor_run_reads_no_live_records(self):
        self.assertEqual(D.render_check(NOW), ([], set()))


class Settings(unittest.TestCase):
    def tearDown(self):
        Path(os.environ["FACTORY_SETTINGS"]).unlink(missing_ok=True)

    def test_defaults_without_a_file(self):
        self.assertEqual((FS.get("render_handoff_h"), FS.get("repeat_fail_n")), (1.0, 3))
        self.assertIs(FS.get("prerender_unverified_holds"), False)
        self.assertIs(FS.get("wake_done_needs_yes"), False)

    def test_a_value_and_bad_values(self):
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"render_handoff_h": 2.5, "repeat_fail_n": "x",
                                                                    "wake_done_needs_yes": "yes", "prerender_unverified_holds": True}))
        self.assertEqual(FS.get("render_handoff_h"), 2.5)
        self.assertEqual(FS.get("repeat_fail_n"), 3)                          # wrong type = default
        self.assertIs(FS.get("wake_done_needs_yes"), False)                   # a string is not a switch
        self.assertIs(FS.get("prerender_unverified_holds"), True)


if __name__ == "__main__":
    unittest.main()
