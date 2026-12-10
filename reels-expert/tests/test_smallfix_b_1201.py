"""fix1201 batchB small fixes (Vincent reviewed part B in full, Dec 1 2026).
 A  4a carousel labels get their own share, about 10 an hour, even while the Reel labels work (core/carousel_labels.backfill_desire):
    A1 the Reel labels busy no longer stops it; A2 at most the hour's share (desire reads stamped in the last 60 min count);
    A3 the shared daily cap still stops it; A4 the shared spend counts the Story idea types' reads too
 B  4b a Zernio Story day (no link sticker) is recorded as link "no link", never 0 taps (core/story_taps, core/stories.record):
    B1 new day; B2 an old "0 taps" row of the same writer is corrected, its old row kept in history; B3 a person's row is never
    touched; B4 the 7-day sums read taps as missing, not 0; B5 record() takes "no link" only; B6 dry run writes nothing
 C  4c plain Stories on every live Instagram account with posting on (core/repost_pipeline.stories_run):
    C1 platforms=["instagram"] keeps Instagram slots only; C2 a paused account (or Stop all) is held: no copy made, nothing
    queued, the reason shown in the dry run; C3 the CLI --platform reaches stories_run; C4 a switch that cannot be read = held
 G  7 the look guard lets the group's chest "unclear" pass (the reader cannot tell chest, measured Nov 28): G1 unclear / not read
    passes; G2 mixed or a different chest still blocks; G3 her chest not on record still blocks; G4 ethnic look / age band unclear
    still block
Pure: temp folders and stubs only; nothing live is written, nothing posts. Usage: python -m unittest tests.test_smallfix_b_1201"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sfb-"))
os.environ["CL_STATE_DIR"] = str(TMP / "cl")
os.environ["SIT_STATE_DIR"] = str(TMP / "sit")
os.environ["REPOST_PIPELINE_NO_EVENTS"] = "1"
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import carousel_labels as CL  # noqa: E402
import upstream_switches as US  # noqa: E402
import stories as ST  # noqa: E402
import story_taps as TAPS  # noqa: E402
import repost_pipeline as RPL  # noqa: E402
import looks as LK  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


class Patch:
    def __init__(self):
        self.saved = []

    def __call__(self, obj, name, value):
        self.saved.append((obj, name, getattr(obj, name, None), hasattr(obj, name)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, old, had in reversed(self.saved):
            if had:
                setattr(obj, name, old)
            else:
                delattr(obj, name)


# ------------------------------------------------------------------ A: 4a carousel label share
RAW = {"format": "mirror_selfies", "cluster_guess": "new", "cluster_fits": [], "confidence": 0.5, "slides_seen": [], "on_slide_text": [],
       "us_cues": [], "new_pattern": {"name": "n", "key": "k", "situation": "s", "central_action": "a", "format": "mirror_selfies"}}
V = {"clusters": [], "bank": [{"key": "tease", "label": "Tease"}]}


class A(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.calls = []
        st = TMP / "cl"
        st.mkdir(parents=True, exist_ok=True)
        self.p(CL, "label_one", lambda code, p, paths, s, v: self.calls.append(code) or {**CL.clean({**RAW, "desire": "tease"}, V),
                                                                                         "cost_usd": 0.002, "at": "x"})
        self.p(CL, "_settings", lambda: {"label_spend_cap_usd_day": 2.0, "label_max_per_day": 600, "label_max_per_run": 10,
                                         "label_max_age_days": 30})
        self.p(CL, "_registry", lambda: {"clusters": {}})
        self.p(CL, "_reel_spend", lambda now: (0.5, 10))
        self.p(CL, "slide_paths", lambda code, media: [(1, "/dev/null")])
        real_on = US.on
        self.p(US, "on", lambda name, *a, **k: True if name == "carousel_desire_backfill" else real_on(name, *a, **k))
        st = Path(tempfile.mkdtemp(prefix="cl-case-", dir=TMP))   # this case's own store, whoever imported carousel_labels first
        for name, val in (("STATE", st), ("STORE", st / "carousel_labels.json"), ("LOCK", st / ".l"), ("RUN_LOCK", st / ".rl")):
            self.p(CL, name, val)
        import reel_labels as RL
        self.p(RL, "load", lambda: {"spend": {}, "count": {}, "runs": []})   # never the live Reel label state
        self.posts = {}

    def tearDown(self):
        self.p.undo()

    def _store(self, n_old: int, stamped: int = 0):
        labs = {}
        recent = (NOW - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i in range(n_old):
            labs[f"C{i:02d}"] = {"v": CL.LABEL_V, "format": "mirror_selfies", "cluster_guess": "new", "at": "old"}
            self.posts[f"C{i:02d}"] = {"kind": "carousel", "creator": "x", "posted_at": "2026-11-01T00:00:00Z"}
        for i in range(stamped):
            labs[f"D{i:02d}"] = {"v": CL.LABEL_V, "format": "x", "cluster_guess": "new", "desire": "tease", "desire_at": recent}
        CL.STORE.write_text(json.dumps({"labels": labs, "spend": {}, "count": {}}))

    def _run(self, max_n=10):
        return CL.backfill_desire(max_n=max_n, now=NOW, log=lambda *a: None, posts=self.posts, media={}, live=set(), queued=set())

    def test_a1_reel_labels_busy_does_not_stop_it(self):
        self._store(3)
        out = self._run()
        self.assertEqual(sorted(self.calls), ["C00", "C01", "C02"], out)

    def test_a2_hour_share(self):
        self._store(12, stamped=10)
        out = self._run()
        self.assertEqual(self.calls, [], out)
        self.assertIn("share", str(out.get("skipped")))
        self._store(12, stamped=7)
        self._run(max_n=10)
        self.assertEqual(len(self.calls), 3)

    def test_a3_shared_cap(self):
        self._store(3)
        self.p(CL, "_reel_spend", lambda now: (2.0, 10))
        self._run()
        self.assertEqual(self.calls, [])

    def test_a4_shared_spend_counts_story_types(self):
        import reel_labels as RL
        import story_idea_types as SIT
        day = RL._day(NOW)
        self.p(RL, "load", lambda: {"spend": {day: 0.3}, "count": {day: 4}})
        self.p(SIT, "spent_today", lambda now=None: (0.2, 5))
        self.p(CL, "_reel_spend", self.p.saved[3][2])   # the real one (setUp patched it)
        usd, n = CL._reel_spend(NOW)
        self.assertEqual((round(usd, 6), n), (0.5, 9))

    def test_a5_failed_desire_read_keeps_the_label(self):
        """Now that the backfill runs while Gemini is out of credit, a failed desire read must never replace a good label
        (it used to write an error row over it); an outage uses no try; a label with a fresh failure waits 6 h."""
        self._store(2)

        def boom(code, p, paths, s, v):
            self.calls.append(code)
            raise RuntimeError("Gemini 429: prepayment credits are depleted")
        self.p(CL, "label_one", boom)
        out = self._run()
        self.assertEqual(len(self.calls), 1, out)   # stops at the first outage
        lab = CL.load()["labels"][self.calls[0]]
        self.assertEqual((lab.get("format"), lab.get("cluster_guess"), lab.get("v")), ("mirror_selfies", "new", CL.LABEL_V), lab)
        self.assertNotIn("error", lab)
        self.assertEqual(lab.get("desire_tries"), 0)
        self.assertTrue(lab.get("desire_error"))
        self._run()
        self.assertEqual(len(self.calls), 2)
        self.assertNotEqual(self.calls[0], self.calls[1])   # the failed one waits; the next label is tried
        self.p(CL, "label_one", lambda code, p, paths, s, v: self.calls.append(code) or {**CL.clean({**RAW, "desire": "tease"}, V),
                                                                                          "cost_usd": 0.002, "at": "x"})
        n = len(self.calls)
        self._run(max_n=10)
        self.assertEqual(len(self.calls), n)   # both failed inside the last 6 h: no read yet
        CL.backfill_desire(max_n=10, now=NOW + timedelta(hours=7), log=lambda *a: None, posts=self.posts, media={}, live=set(), queued=set())
        done = CL.load()["labels"][self.calls[1]]
        self.assertEqual(done.get("desire"), "tease")
        self.assertNotIn("desire_error", done)   # a later good read clears the failure

    def test_a6_provider_out_no_call(self):
        """While the Reel labels' fresh run says the label provider is out of credit (same key), the backfill makes no call."""
        import reel_labels as RL
        self._store(2)
        fresh = (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        why = "the label provider is out of credit or down: the rest waits for the next run"
        self.p(RL, "load", lambda: {"runs": [{"at": fresh, "skipped": why}]})
        out = self._run()
        self.assertEqual(self.calls, [], out)
        self.assertIn("out of credit", str(out.get("skipped")))
        old = (NOW - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.p(RL, "load", lambda: {"runs": [{"at": old, "skipped": why}]})   # an outage two hours old proves nothing now
        self._run()
        self.assertEqual(len(self.calls), 2)


# ------------------------------------------------------------------ B: 4b Story taps "no link"
class B(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        self.dir = Path(tempfile.mkdtemp(prefix="taps-", dir=TMP))
        self.p(ST, "PATH", self.dir / "story_reads.json")
        self.p(TAPS, "STATE", self.dir)
        self.posted_at = "2026-11-30T15:00:00+00:00"   # 22:00 ICT, Nov 30
        (self.dir / "repost_pipeline.json").write_text(json.dumps({"stories": {
            "acc1|2026-11-30|1": {"account": "acc1", "status": "published", "posted_at": self.posted_at},
            "acc1|2026-11-30|3": {"account": "acc1", "status": "published", "posted_at": self.posted_at},
            "acc2|2026-11-30|1": {"account": "acc2", "status": "published", "posted_at": self.posted_at}}}))

    def tearDown(self):
        self.p.undo()

    def test_b1_new_day_no_link(self):
        out = TAPS.run()
        row = ST._read()["acc1"]["2026-11-30"]
        self.assertEqual((row["posted"], row.get("link")), (2, "no link"), row)
        self.assertNotIn("link_taps", row)
        self.assertTrue(all(r.get("link") == "no link" and "link_taps" not in r for r in out["recorded"]), out)

    def test_b2_old_zero_row_corrected(self):
        ST.record("acc1", "2026-11-30", by=TAPS.BY, posted=2, link_taps=0)
        TAPS.run()
        row = ST._read()["acc1"]["2026-11-30"]
        self.assertEqual(row.get("link"), "no link")
        self.assertNotIn("link_taps", row)
        self.assertEqual(row["history"][-1].get("link_taps"), 0)   # the old row is kept, not lost
        n = len(TAPS.run()["recorded"])
        self.assertEqual(n, 0)   # once corrected, never written again

    def test_b3_person_row_untouched(self):
        ST.record("acc2", "2026-11-30", by="Elle (COO HUD)", posted=1, link_taps=3)
        out = TAPS.run()
        self.assertEqual(ST._read()["acc2"]["2026-11-30"]["link_taps"], 3)
        self.assertTrue(any(s["account"] == "acc2" for s in out["skipped"]))

    def test_b4_sums_read_missing(self):
        ST.record("acc1", "2026-11-29", by="Elle (COO HUD)", posted=1, views=100)   # a day with views read, taps not read
        TAPS.run()
        rows = list(ST._read()["acc1"].values())
        a = ST._agg(rows)
        self.assertIsNone(a["link_tap_pct"], a)   # the old "0 taps" made this 0.0 %: data that measured nothing

    def test_b5_record_link_values(self):
        with self.assertRaises(ValueError):
            ST.record("acc9", "2026-11-30", by="x", posted=1, link="0")
        r = ST.record("acc9", "2026-11-30", by="x", posted=1, link="no link")
        self.assertEqual(r["link"], "no link")

    def test_b6_dry(self):
        TAPS.run(dry=True)
        self.assertFalse(ST.PATH.exists())


# ------------------------------------------------------------------ C: 4c plain Stories on every live Instagram account
def _slot(acct, plat, n, cta=False):
    return {"key": f"{acct}|2026-12-02|{n}", "account": acct, "account_label": acct, "platform": plat, "day": "2026-12-02", "slot": n,
            "at": "2026-12-02T10:00:00-05:00", "master": "m1", "status": "todo",
            "link_sticker": {"url": "https://x", "status": "unsupported_by_zernio"} if cta else None}


class C(unittest.TestCase):
    def setUp(self):
        self.p = Patch()
        plan = {"slots": [_slot("ig1", "instagram", 1), _slot("ig1", "instagram", 2, True), _slot("ig2", "instagram", 1),
                          _slot("fb1", "facebook", 1)], "accounts": ["ig1", "ig2", "fb1"], "masters_ready": 1}
        self.p(RPL, "hold", lambda: None)
        self.p(RPL, "_phone_route", lambda: True)
        self.p(RPL, "stories_plan", lambda days=1, start=None: json.loads(json.dumps(plan)))
        self.p(RPL, "_read", lambda: {"stories": {}})
        self.p(RPL, "story_ready", lambda d=None: {"masters": [("m1", {"both_file": "/x.jpg", "both_sha": "s"})]})
        self.p(RPL, "event", lambda *a, **k: None)
        self.p(RPL, "_set", lambda *a, **k: None)   # never the live repost_pipeline.json, even in a broken build
        self.made = []
        self.p(RPL.RP, "make", lambda *a, **k: self.made.append(a) or {"ok": False, "meta_clean": {"leftover": "x"}})
        self.paused = {}
        self.p(RPL, "_post_allowed", lambda acct: (False, self.paused[acct]) if acct in self.paused else (True, ""))
        fake = types.SimpleNamespace(bonus_check=lambda *a, **k: {"blockers": []}, _route=lambda a: "zernio",
                                     bonus_enqueue=lambda *a, **k: self.made.append(("enqueue",)))
        self.mods = {k: sys.modules.get(k) for k in ("reel_post", "reel_workspace")}
        sys.modules["reel_post"], sys.modules["reel_workspace"] = fake, types.SimpleNamespace()

    def tearDown(self):
        self.p.undo()
        for k, v in self.mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_c1_instagram_only(self):
        out = RPL.stories_run(1, dry_run=True, skip_cta=True, only_ready=True, platforms=["instagram"])
        self.assertEqual(sorted({s["account"] for s in out["slots"]}), ["ig1", "ig2"])
        self.assertTrue(all(not s["link_sticker"] for s in out["slots"]))   # the link Story stays phone-only
        out = RPL.stories_run(1, dry_run=True, skip_cta=True, only_ready=True)
        self.assertIn("fb1", {s["account"] for s in out["slots"]})   # no filter = as before

    def test_c2_paused_account_held(self):
        self.paused["ig2"] = "posting paused for this account by Elle at 2026-12-01T10:00Z"
        dry = RPL.stories_run(1, dry_run=True, skip_cta=True, platforms=["instagram"])
        row = next(s for s in dry["slots"] if s["account"] == "ig2")
        self.assertFalse(row["would_post"])
        self.assertIn("posting paused", " ".join(row["blockers"]))
        self.assertTrue(next(s for s in dry["slots"] if s["account"] == "ig1")["would_post"])
        self.made.clear()
        self.p(RPL, "_post_allowed", lambda acct: (False, "all posting stopped by Vincent"))
        live = RPL.stories_run(1, dry_run=False, skip_cta=True, platforms=["instagram"])
        self.assertEqual({s["result"] for s in live["slots"]}, {"held"}, live["slots"])
        self.assertEqual(self.made, [])   # no copy made, nothing queued
        self.assertEqual(live["summary"].get("held"), 2)

    def test_c3_cli(self):
        seen = {}
        self.p(RPL, "stories_run", lambda *a, **k: seen.update(args=a, kw=k) or {"ok": True})
        self.p(RPL, "_log", lambda row: None)
        RPL.main(["stories-run", "--skip-cta", "--only-ready", "--days", "1", "--platform", "instagram"])
        self.assertIn(["instagram"], list(seen["args"]) + list(seen["kw"].values()), seen)

    def test_c4_switch_unreadable_holds(self):
        self.p.undo()
        self.setUp()
        sw = types.SimpleNamespace(allowed=lambda acct: (_ for _ in ()).throw(OSError("disk")))
        self.mods["post_switch"] = sys.modules.get("post_switch")
        sys.modules["post_switch"] = sw
        self.p(RPL, "_post_allowed", self.p.saved[-1][2])   # the real one (setUp stubbed it)
        ok, why = RPL._post_allowed("ig1")
        self.assertFalse(ok)
        self.assertIn("could not be read", why)


# ------------------------------------------------------------------ G: 7 look guard, chest "unclear" passes
HER = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "late_20s"}


class G(unittest.TestCase):
    def grp(self, **k):
        return {**HER, **k}

    def test_g1_unclear_chest_passes(self):
        for v in ("unclear", "cant_tell", None, ""):
            self.assertEqual(LK.guard(HER, self.grp(chest=v)), [], v)

    def test_g2_mixed_or_other_chest_blocks(self):
        self.assertTrue(any("chest" in w for w in LK.guard(HER, self.grp(chest="mixed"))))
        self.assertTrue(any("chest differs" in w for w in LK.guard(HER, self.grp(chest="medium"))))

    def test_g3_her_chest_missing_blocks(self):
        self.assertTrue(any("her chest is not on record" in w for w in LK.guard({**HER, "chest": None}, self.grp(chest="unclear"))))

    def test_g4_other_unclear_still_blocks(self):
        for dim in ("ethnic", "age", "face", "build"):
            self.assertTrue(any("cannot be read" in w for w in LK.guard(HER, self.grp(**{dim: "unclear"}))), dim)


if __name__ == "__main__":
    unittest.main()
