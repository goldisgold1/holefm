"""sourcing2-1202 (label reader, Part 2): sound decides talking (C-SL06), growing piles first (C-SL07), the answer key + score per
field (B13 / C-SL08, A34 bot filter), the re-read waits on the score (D11), open lists named by the reader and merged nightly (C-SL05),
the job survives an unreadable .env (C-LH29). Every test runs on temp folders and hooks; no live state, no model call.
Run: .venv/bin/python -m unittest tests/test_sourcing2_labels_1202.py"""
import fcntl, json, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import label_rules as LR  # noqa: E402
import label_key as LK  # noqa: E402
import open_lists as OL  # noqa: E402
import reel_labels as RL  # noqa: E402
import verticals as VT  # noqa: E402

VL = {"C5": {"name": "Direct address", "format": "talking", "desire": "singled_out_a_personal_invitation_to_him", "bit": "talks to him"},
      "C2": {"name": "Near-stranger", "format": "skit", "desire": "chosen_by_a_woman_who_makes_the_first_move", "bit": "first move"}}
V4 = {"formats": list(RL.FORMATS), "hooks": list(RL.HOOKS), "sounds": list(RL.SOUNDS), "bank": [], "groups": [], "clusters": [],
      "verticals": VL, "reader": RL.LV}


def raw(fmt="talking", sound="talking", fit=85, **extra):
    return {"format": fmt, "place": "car", "with_man": False, "hook": "direct_address", "desire_read": "He feels picked.",
            "desire_evidence": ["2s: only you"], "new_pattern": {"situation": "car", "central_action": "talks", "payoff": "wink"},
            "cluster_guess": "C5", "cluster_fits": [{"id": "C5", "fit": fit, "matched": ["format", "desire"]}],
            "conf": {"format": 0.9, "desire": 0.8, "bit": 0.6}, "positioning_cue": "x", "us_cues": [], "what_happened": "x",
            "actions": [], "on_screen_text": [], "frames_seen": ["1 @0s: car"], "sound_type": sound, **extra}


class SoundDecidesTalking(unittest.TestCase):
    """C-SL06: Vincent Nov 30 "the format is determine if the audio evne have spoken word or not"."""

    def test_old_label_talking_with_a_song_is_not_talking(self):
        lab = {"format": "talking_to_camera", "sound_type": "trending_song", "cluster_guess": "C5"}
        self.assertTrue(LR.apply_sound_rule(lab, VL, "2026-12-02T00:00:00Z"))
        self.assertEqual(lab["format"], "other")
        self.assertEqual(lab["format_reader"]["format"], "talking_to_camera")
        self.assertIn("no spoken word", lab["format_rule"])
        self.assertEqual(lab["cluster_guess"], "new")                 # C5 needs the talking format
        self.assertEqual(lab["format_reader"]["cluster_guess"], "C5")

    def test_talking_fits_move_with_the_join(self):
        lab = {"format": "talking_to_camera", "sound_type": "none", "cluster_guess": "C5",
               "cluster_fits": [{"id": "C5", "fit": 85, "matched": ["format"]}, {"id": "C2", "fit": 40, "matched": []}]}
        LR.apply_sound_rule(lab, VL)
        self.assertEqual([f["id"] for f in lab["cluster_fits"]], ["C2"])
        self.assertEqual(len(lab["format_reader"]["cluster_fits"]), 2)
        old = {"format": "other", "sound_type": "none", "format_rule": "x", "format_reader": {"format": "talking_to_camera"},
               "cluster_fits": [{"id": "C5", "fit": 85}]}               # fixed by the first apply, before fits moved
        out = LR.fix_stored({"z": old}, VL, "t")
        self.assertEqual((out["changed"], out["fits_moved"], old["cluster_fits"]), (0, 1, []))

    def test_voice_and_voice_over_are_left_as_read(self):
        for st in ("talking", "voice_over"):
            lab = {"format": "talking_to_camera", "sound_type": st}
            self.assertFalse(LR.apply_sound_rule(lab, VL))
            self.assertEqual(lab["format"], "talking_to_camera")

    def test_no_sound_and_original_music_count_too(self):
        for st in ("none", "original_music"):
            self.assertTrue(LR.talking_contradicted({"format_closed": "talking", "format": "talking_to_camera", "sound_type": st}))
        self.assertIsNone(LR.talking_contradicted({"format": "mirror", "sound_type": "none"}))

    def test_video_reader_label_time(self):
        lab = RL.clean_v4(raw(sound="none"), V4, "ab12345")
        self.assertEqual(lab["format_closed"], "does_not_fit")
        self.assertEqual(lab["format"], "other")
        self.assertEqual(lab["cluster_guess"], "new")
        self.assertEqual(lab["format_reader"], {"format": "talking_to_camera", "format_closed": "talking", "cluster_guess": "C5",
                                               "cluster_fits": [{"id": "C5", "fit": 85, "matched": ["desire", "format"]}]})
        self.assertEqual(lab["cluster_fits"], [])
        ok = RL.clean_v4(raw(sound="talking"), V4, "ab12345")
        self.assertEqual((ok["format_closed"], ok["cluster_guess"]), ("talking", "C5"))
        self.assertNotIn("format_rule", ok)

    def test_old_reader_label_time(self):
        v = {"formats": list(RL.FORMATS), "hooks": list(RL.HOOKS), "sounds": list(RL.SOUNDS), "bank": [], "groups": [],
             "clusters": [{"id": "C5", "name": "x"}]}
        lab = RL.clean({"format": "talking_to_camera", "hook": "other", "desire": "x", "sound_type": "trending_song",
                        "confidence": 0.5, "cluster_guess": "new"}, v)
        self.assertEqual(lab["format"], "other")
        self.assertEqual(lab["format_reader"], {"format": "talking_to_camera"})

    def test_stored_fix_counts_and_skips_errors(self):
        labels = {"a1": {"format": "talking_to_camera", "sound_type": "none"},
                  "a2": {"format": "talking_to_camera", "sound_type": "talking"},
                  "a3": {"error": "x", "tries": 1},
                  "a4": {"format": "talking_to_camera", "sound_type": "trending_song"}}
        out = LR.fix_stored(labels, VL, "t")
        self.assertEqual((out["changed"], sorted(out["codes"])), (2, ["a1", "a4"]))
        self.assertEqual(LR.fix_stored(labels, VL, "t")["changed"], 0)   # once only: a fixed label is no longer talking

    def test_stored_fix_waits_for_a_running_label_job(self):
        with tempfile.TemporaryDirectory() as t:
            keep = (RL.RUN_LOCK, RL.LOCK, RL.STORE)
            RL.RUN_LOCK, RL.LOCK, RL.STORE = Path(t) / ".r", Path(t) / ".l", Path(t) / "reel_labels.json"
            try:
                RL.STORE.write_text(json.dumps({"labels": {"a1": {"format": "talking_to_camera", "sound_type": "none"}}}))
                with open(RL.RUN_LOCK, "a+") as fh:
                    fcntl.flock(fh, fcntl.LOCK_EX)
                    self.assertIn("busy", LR.fix_talking(apply=True, log=lambda *a: None))
                self.assertEqual(json.loads(RL.STORE.read_text())["labels"]["a1"]["format"], "talking_to_camera")
                with mock.patch.object(LR, "_vlist", lambda: VL), mock.patch("market_trends._write",
                                                                           lambda p, d: Path(p).write_text(json.dumps(d))):
                    out = LR.fix_talking(apply=True, log=lambda *a: None)
                self.assertTrue(out["applied"])
                self.assertEqual(json.loads(RL.STORE.read_text())["labels"]["a1"]["format"], "other")
            finally:
                RL.RUN_LOCK, RL.LOCK, RL.STORE = keep


class GrowingPilesFirst(unittest.TestCase):
    """C-SL07: piles near the 80-Reel birth line before old Reels."""

    def ranker(self, line=10):
        pile_of = {f"g{i}": "open:talking|tease" for i in range(7)}          # 7 of 10: growing
        pile_of.update({f"s{i}": "open:skit|other" for i in range(2)})       # 2: small
        pile_of.update({f"b{i}": "open:dance|other" for i in range(12)})     # 12: over the line already
        pile_of.update({f"o{i}": "open:talking|other" for i in range(7)})    # 7 but no desire: a format, not a vertical in the making
        reels = {c: {"creator": "ann" if c.startswith("g") else "bob"} for c in pile_of}
        reels.update({"new_ann": {"creator": "ann"}, "new_bob": {"creator": "bob"}, "new_cat": {"creator": "cat"}})
        return LR.pile_ranker({}, reels, line, pile_of=pile_of)

    def test_growing_pile_and_its_creators_new_reels_rank_first(self):
        r = self.ranker()
        self.assertEqual(r("g3"), (0, -7))
        self.assertEqual(r("new_ann"), (0, -7))      # unlabelled: her usual pile is growing
        for c in ("s1", "b1", "o1", "new_bob", "new_cat"):
            self.assertEqual(r(c), (1, 0))

    def test_only_labels_made_like_a_new_one_predict_a_creators_pile(self):
        """Real run Dec 2 03:48 CET: 8 Reels taken for an old-desire pile all landed in "<format>|other" or C5 (the video reader
        writes no desire key). An old reader's label never decides where a NEW Reel goes; a labelled Reel keeps its own pile."""
        pile_of = {f"g{i}": "open:talking|tease" for i in range(7)}
        labels = {c: {"format": "x", "v": 3} for c in pile_of}                 # all old reads
        reels = {c: {"creator": "ann"} for c in pile_of}
        reels["new_ann"] = {"creator": "ann"}
        r = LR.pile_ranker(labels, reels, 10, pile_of=pile_of, predicts=lambda lab: lab.get("lv") == 4)
        self.assertEqual(r("new_ann"), (1, 0))                                 # outliers first stays for her new Reels
        self.assertEqual(r("g1"), (0, -7))                                     # the re-read of a labelled pile Reel: first
        for c in ("g0", "g1", "g2", "g3"):
            labels[c]["lv"] = 4
        r = LR.pile_ranker(labels, reels, 10, pile_of=pile_of, predicts=lambda lab: lab.get("lv") == 4)
        self.assertEqual(r("new_ann"), (0, -7))

    def test_todo_puts_the_growing_pile_before_an_outlier(self):
        now = datetime.now(timezone.utc)
        src = {"handles": {"ann": {}, "zed": {}},
               "reels": {"x1": {"creator": "zed", "x": 50, "posted_at": now.isoformat(), "media": {"video": "u", "expires_ts": now.timestamp() + 9e4}},
                         "y1": {"creator": "ann", "x": 1, "posted_at": now.isoformat(), "media": {"video": "u", "expires_ts": now.timestamp() + 9e4}}}}
        d = {"labels": {}}
        s = {"label_max_age_days": 60, "label_link_fetch_per_day": 10}
        keep = (RL.PILE_HOOK, RL._analyst_codes, RL.priority_codes)
        RL._analyst_codes, RL.priority_codes = (lambda: set()), (lambda: set())
        try:
            RL.PILE_HOOK = lambda d, src, s: (lambda c: (0, -40) if c == "y1" else (1, 0))
            self.assertEqual([c for c, _ in RL.todo(src, d, s, now)], ["y1", "x1"])
            RL.PILE_HOOK = lambda d, src, s: (lambda c: (1, 0))      # off: outliers first, as before
            self.assertEqual([c for c, _ in RL.todo(src, d, s, now)], ["x1", "y1"])
        finally:
            RL.PILE_HOOK, RL._analyst_codes, RL.priority_codes = keep

    def test_setting_off_and_reread_order(self):
        self.assertFalse(LR.pile_first_on({"label_pile_first": False}))
        self.assertFalse(LR.pile_first_on({"label_pile_first": "false"}))
        self.assertTrue(LR.pile_first_on({}))
        now = datetime.now(timezone.utc)
        d = {"labels": {"old": {"format": "x", "v": 3, "at": "2026-11-01T00:00:00Z"},
                        "grow": {"format": "x", "v": 3, "at": "2026-11-20T00:00:00Z"}}}
        src = {"reels": {"old": {"media": {"video": "u", "expires_ts": now.timestamp() + 9e4}},
                         "grow": {"media": {"video": "u", "expires_ts": now.timestamp() + 9e4}}}}
        lo = lambda c: None
        self.assertEqual([x[0] for x in RL.reread_todo(d, src, now, lo)], ["old", "grow"])
        self.assertEqual([x[0] for x in RL.reread_todo(d, src, now, lo, rank=lambda c: (0, -5) if c == "grow" else (1, 0))],
                         ["grow", "old"])


class AnswerKeyAndScore(unittest.TestCase):
    """B13 + C-SL08: his 20 hand labels, a score per field with the count, 80% floor; A34 bot writes never count."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.keep = LK.STATE
        LK.STATE = Path(self.t.name)

    def tearDown(self):
        LK.STATE = self.keep
        self.t.cleanup()

    def docs(self, n=20, fmt="talking"):
        return [{"id": c, "data": {"format": fmt, "desire": f"he feels chosen {i}", "at": "2026-12-02T00:00:00Z"}}
                for i, c in enumerate(LK.SHEET[:n])]

    def test_only_his_rows_from_the_sheet_count(self):
        with self.assertRaises(PermissionError):
            LK.sheet_rows(self.docs(1), "grok", "x")
        rows, refused = LK.sheet_rows(self.docs(2) + [{"id": "Zzzzzzzzzzz", "data": {"format": "talking"}},
                                                     {"id": LK.SHEET[5], "data": {"format": "car"}}], "Vincent", "tracker-step4")
        self.assertEqual(len(rows), 2)
        self.assertEqual({w for _, w in refused}, {"not a Reel on the sheet", "format 'car' is not on the sheet's list"})
        rows, refused = LK.sheet_rows(self.docs(1), "Vincent", "x", request_id="market-77")
        self.assertEqual((rows, refused[0][1]), ([], "a bot write (A34)"))

    def test_import_reads_a_saved_folder_of_docs(self):
        """ArtifactData list with out_dir saves one <code>.json per doc: the file name is the code."""
        src = Path(self.t.name) / "dl" / "labels"
        src.mkdir(parents=True)
        (src / f"{LK.SHEET[0]}.json").write_text(json.dumps({"format": "skit", "desire": "he is chosen"}))
        (src / f"{LK.SHEET[1]}.json").write_text(json.dumps({"id": LK.SHEET[1], "data": {"format": "mirror"}, "version": 2}))
        docs = sorted(LK.load_docs(src), key=lambda x: x["id"])
        self.assertEqual(docs, sorted([{"format": "skit", "desire": "he is chosen", "id": LK.SHEET[0]},
                                       {"id": LK.SHEET[1], "data": {"format": "mirror"}, "version": 2}], key=lambda x: x["id"]))
        LK.main(["import", str(src), "--by", "Vincent"])
        self.assertEqual({c: r["format"] for c, r in LK.key().items()}, {LK.SHEET[0]: "skit", LK.SHEET[1]: "mirror"})

    def test_the_two_swap_reels_are_accepted(self):
        """DfzmKgCiITj and Df6SxUEyviB are not in the source store (the reader cannot read them): their swaps may be labelled."""
        rows, refused = LK.sheet_rows([{"id": c, "data": {"format": "mirror"}} for c in LK.SHEET_SWAPS], "Vincent", "x")
        self.assertEqual((len(rows), refused), (2, []))

    def test_bot_writes_never_count_in_the_key_or_the_relabels(self):
        rows = [{"kind": "label", "code": LK.SHEET[0], "format": "talking", "by": "Vincent"},
                {"kind": "label", "code": LK.SHEET[1], "format": "skit", "by": "Vincent", "request_id": "gold-1"},
                {"kind": "label", "code": LK.SHEET[2], "format": "skit", "by": "Vincent", "request_id": "GROK-abc"}]
        self.assertEqual(list(LK.key(rows)), [LK.SHEET[0]])
        corr = [{"code": "c1", "to": "C5", "by": "Vincent"}, {"code": "c2", "to": "C2", "by": "Vincent", "request_id": "market-x"},
                {"code": "c3", "to": "C2", "by": "Analyst"}]
        self.assertEqual(LK.corrections_key(corr), {"c1": "C5"})

    def test_score_per_field_with_counts_and_the_floor(self):
        LK.import_sheet(self.docs(20))
        labels = {c: {"format": "talking_to_camera", "format_closed": "talking" if i < 16 else "skit", "lv": 4, "read": "video",
                      "desire_read": "x"} for i, c in enumerate(LK.SHEET[:18])}
        labels[LK.SHEET[18]] = {"format": "talking_to_camera", "v": 3}            # old picture read: counted apart
        sc = LK.score(labels)
        f = sc["fields"]["format"]
        self.assertEqual((f["agree"], f["n"], f["rate"], f["status"], f["trusted"]), (16, 18, 0.889, "ok", True))
        self.assertFalse(f["at_target"])
        self.assertEqual(sorted(sc["not_read_by_current_reader"]), sorted(LK.SHEET[18:20]))
        self.assertEqual(sc["fields"]["desire"]["status"], "too few")            # no judge yet: never guessed
        self.assertEqual(len(sc["unjudged_desire"]), 18)

    def test_under_the_floor_is_not_trusted_and_no_score_is_not_trusted(self):
        self.assertFalse(LK.trusted("format"))                                    # no score file
        LK.import_sheet(self.docs(20))
        labels = {c: {"format": "x", "format_closed": "talking" if i < 14 else "mirror", "lv": 4, "read": "video"}
                  for i, c in enumerate(LK.SHEET[:18])}
        sc = LK.score(labels)
        self.assertEqual((sc["fields"]["format"]["rate"], sc["fields"]["format"]["status"]), (0.778, "under floor"))
        LK.write_scores(sc)
        self.assertFalse(LK.trusted("format"))

    def test_desire_is_scored_only_from_judge_verdicts(self):
        LK.import_sheet(self.docs(16))
        LK._append([{"kind": "desire_verdict", "code": c, "same": i < 13, "judge": "Vincent", "label_at": "T1"}
                    for i, c in enumerate(LK.SHEET[:16])])
        labels = {c: {"format": "x", "format_closed": "talking", "lv": 4, "read": "video", "desire_read": "y", "at": "T1"}
                  for c in LK.SHEET[:16]}
        d = LK.score(labels)["fields"]["desire"]
        self.assertEqual((d["agree"], d["n"], d["rate"], d["status"]), (13, 16, 0.812, "ok"))
        for c in LK.SHEET[:4]:
            labels[c]["at"] = "T2"                                                 # read again since: those verdicts are stale
        self.assertEqual(LK.score(labels)["fields"]["desire"]["n"], 12)

    def test_bot_judges_and_doc_authors_never_count(self):
        rows = [{"kind": "desire_verdict", "code": "a1", "same": True, "judge": "grok", "label_at": "T"},
                {"kind": "desire_verdict", "code": "a2", "same": True, "judge": "Vincent", "label_at": "T", "request_id": "grok-9"},
                {"kind": "desire_verdict", "code": "a3", "same": True, "judge": "Claude"},
                {"kind": "desire_verdict", "code": "a4", "same": True, "judge": "Elle", "label_at": "T"}]
        self.assertEqual(list(LK.verdicts(rows)), ["a4"])
        rows, refused = LK.sheet_rows([{"id": LK.SHEET[0], "data": {"format": "skit", "by": "grok"}},
                                       {"id": LK.SHEET[1], "data": {"format": "skit", "request_id": "market-3"}}], "Vincent", "x")
        self.assertEqual((rows, [w for _, w in refused]), ([], ["written by grok, not Vincent", "a bot write (A34)"]))
        with self.assertRaises(SystemExit):
            LK.main(["import", "nofile"])                                          # who labelled it must be said

    def test_trusted_rechecks_the_numbers(self):
        self.assertFalse(LK.trusted("format", {"fields": {"format": {"trusted": True, "n": 3, "rate": 1.0}}}))
        self.assertFalse(LK.trusted("format", {"fields": {"format": {"trusted": True, "n": 20, "rate": 0.7}}}))
        self.assertTrue(LK.trusted("format", {"fields": {"format": {"trusted": True, "n": 20, "rate": 0.85}}}))

    def test_grouping_score_counts_pairs_not_words(self):
        his = {"a": "chosen", "b": "chosen", "c": "tease"}
        same_groups_other_words = {"a": "picked out", "b": "picked out", "c": "teasing him"}
        self.assertEqual(LK.pair_agreement(his, same_groups_other_words)["rate"], 1.0)
        split = {"a": "picked out", "b": "teasing him", "c": "teasing him"}
        p = LK.pair_agreement(his, split)
        self.assertEqual((p["agree"], p["n"], p["together"], p["apart"]), (1, 3, [0, 1], [1, 2]))

    def test_reread_waits_on_the_score_scored_now(self):
        keep = RL.REREAD_ON_HOOK
        RL.REREAD_ON_HOOK = None
        labels = {c: {"format": "x", "format_closed": "talking", "lv": 4, "read": "video", "desire_read": "y", "at": "T1"}
                  for c in LK.SHEET[:16]}
        try:
            with mock.patch.object(RL, "_switch", lambda name, hook: True), mock.patch.object(RL, "load", lambda: {"labels": labels}):
                self.assertFalse(RL.reread_on())                                  # switch on, no key: no re-read
                LK.write_scores({"fields": {"format": {"trusted": True, "n": 20, "rate": 1}, "desire": {"trusted": True, "n": 20, "rate": 1}}})
                self.assertFalse(RL.reread_on())                                  # a stored flag alone never opens it
                LK.import_sheet(self.docs(16))
                self.assertFalse(RL.reread_on())                                  # format trusted, desire not judged
                LK._append([{"kind": "desire_verdict", "code": c, "same": True, "judge": "Vincent", "label_at": "T1"} for c in LK.SHEET[:16]])
                self.assertTrue(RL.reread_on())
            with mock.patch.object(RL, "_switch", lambda name, hook: False):
                self.assertFalse(RL.reread_on())                                  # switch off: never
        finally:
            RL.REREAD_ON_HOOK = keep


class OpenLists(unittest.TestCase):
    """C-SL05: the reader names it first, then same as X or new; the machine questions itself and merges nightly."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.st = Path(self.t.name)
        self.keep = (OL.ON_HOOK, OL.VLIST_HOOK)
        OL.ON_HOOK = lambda: True
        OL.VLIST_HOOK = lambda: {"C5": {"name": "Direct address", "format": "talking", "desire": "singled", "bit": "talks"}}

    def tearDown(self):
        OL.ON_HOOK, OL.VLIST_HOOK = self.keep
        self.t.cleanup()

    def d0(self):
        return {"v": 1, "lists": {"format": {"talking": {"name": "Talking to camera", "meaning": "", "by": "seed"},
                                             "dance": {"name": "Dance or lip-sync", "meaning": "", "by": "seed"}},
                                  "vertical": {"C5": {"name": "Direct address", "by": "seed"}}},
                "aliases": {"format": {}, "vertical": {}}, "log": []}

    def lab(self, fname, same="new", vname=None, vsame="new", closed="does_not_fit", cg="new"):
        n = {"format": {"name": fname, "meaning": "m", "same_as": same}}
        if vname:
            n["vertical"] = {"name": vname, "meaning": "m", "same_as": vsame}
        return {"format": "other", "format_closed": closed, "cluster_guess": cg, "named": n}

    def test_switch_off_reader_prompt_and_schema_are_unchanged(self):
        p = RL.prompt_v4({"caption": "c"}, "t", V4)
        self.assertIn("Only these exist; never invent one:", p)
        self.assertNotIn("Name it yourself", p)
        self.assertNotIn("format_named", RL.schema_v4(V4)["properties"])
        self.assertNotIn("named", RL.clean_v4(raw(format_named={"name": "x"}), V4, "ab12345"))
        OL.ON_HOOK = lambda: False
        self.assertEqual(OL.nightly({}, {}, state_dir=self.st), {"off": True})
        self.assertFalse((self.st / "open_lists.json").exists())

    def test_switch_on_reader_names_first_then_matches(self):
        v = {**V4, "open": {"format": [{"name": "Talking to camera", "meaning": "she talks"}], "vertical": [{"name": "Direct address"}]}}
        p = RL.prompt_v4({"caption": "c"}, "t", v)
        self.assertIn("FIRST write: name", p)
        self.assertIn('"Talking to camera": she talks', p)
        self.assertNotIn("never invent one", p)
        sch = RL.schema_v4(v)
        self.assertEqual(sch["properties"]["format_named"]["properties"]["same_as"]["enum"], ["Talking to camera", "new"])
        lab = RL.clean_v4(raw(format_named={"name": "Bed  pose", "meaning": "lies on the bed", "evidence": ["1s: lies"],
                                            "same_as": "Pole dance"},
                              vertical_named={"name": "Lazy morning tease", "meaning": "m", "evidence": [], "same_as": "Direct address"}),
                          v, "ab12345")
        self.assertEqual(lab["named"]["format"], {"name": "Bed pose", "meaning": "lies on the bed", "evidence": ["1s: lies"],
                                                  "same_as": "new"})    # a same_as not on the list is "new"
        self.assertEqual(lab["named"]["vertical"]["same_as"], "Direct address")

    def test_same_names_group_and_a_majority_vote_merges(self):
        labels = {f"r{i}": self.lab("talking in the car" if i % 2 else "car talking", same="Talking to camera" if i < 3 else "new")
                  for i in range(4)}
        p = OL.plan(self.d0(), labels, {}, "format")
        self.assertEqual(len(p["groups"]), 1)                                  # word overlap: one name
        self.assertEqual(p["merge"][0][1], "talking")                         # 3 of 4 said same as Talking to camera
        self.assertIn("3 of 4", p["merge"][0][2])

    def test_it_existed_by_closed_read_then_merged(self):
        labels = {f"r{i}": self.lab("hip sway lip sync", closed="dance") for i in range(3)}
        self.assertEqual(OL.plan(self.d0(), labels, {}, "format")["merge"][0][1], "dance")

    def test_a_new_format_stands_only_with_enough_reels_and_creators(self):
        reels = {f"r{i}": {"creator": f"c{i % 3}"} for i in range(8)}
        labels = {f"r{i}": self.lab("outfit reveal") for i in range(8)}
        out = OL.nightly(labels, reels, "2026-12-02T00:00:00Z", state_dir=self.st)
        self.assertEqual(out["format"]["born"], ["outfit_reveal"])
        d = OL.load(self.st)
        self.assertIn("outfit_reveal", d["lists"]["format"])
        small = {f"r{i}": self.lab("hair flip") for i in range(5)}
        self.assertEqual(OL.plan(d, small, {f"r{i}": {"creator": "a"} for i in range(5)}, "format")["born"], [])

    def test_questions_its_own_merges_and_undoes_them(self):
        d = self.d0()
        d["aliases"]["format"]["bed_pose"] = {"into": "dance", "at": "t", "why": "x"}
        labels = {f"r{i}": self.lab("bed pose") for i in range(4)}             # nobody points at dance any more
        self.assertEqual(OL.plan(d, labels, {}, "format")["unmerge"][0][0], "bed_pose")

    def test_vertical_pile_name_and_display(self):
        d = self.d0()
        d["aliases"]["vertical"][OL.key_of("Picked him car")] = {"into": "C5", "at": "t", "why": "x"}
        self.assertEqual(OL.pile_name(self.lab("x", vname="Picked him car"), d), "n:C5")
        self.assertEqual(OL.pile_name(self.lab("x", vname="Lazy morning tease"), d), "n:lazy_morning_tease")
        self.assertEqual(OL.display("n:C5", d), "Direct address")
        self.assertIsNone(OL.pile_name(self.lab("x"), d))
        keep = VT.OPEN_HOOK
        VT.OPEN_HOOK = lambda lab: "n:lazy_morning_tease"
        try:
            self.assertEqual(VT.cell({"format": "talking_to_camera", "desire": ""}, None), "talking|n:lazy_morning_tease")
        finally:
            VT.OPEN_HOOK = keep
        self.assertEqual(VT.cell({"format": "talking_to_camera", "desire": ""}, None), "talking|other")   # no name: as before

    def test_a_name_for_a_listed_vertical_joins_it_never_a_copy(self):
        keep = VT.OPEN_HOOK
        try:
            VT.OPEN_HOOK = lambda lab: "n:C5"
            self.assertEqual(VT.assign({"format": "talking_to_camera", "desire": ""}, None, VL), "C5")
            self.assertEqual(VT.assign({"format": "pov_skit", "desire": ""}, None, VL), "open:skit|other")   # other format: no join
        finally:
            VT.OPEN_HOOK = keep

    def test_a_merge_covers_every_name_in_the_group_and_born_keys_never_move(self):
        labels = {"r0": self.lab("car talking", same="Talking to camera"), "r1": self.lab("talking in the car", same="Talking to camera"),
                  "r2": self.lab("talking car seat", same="Talking to camera")}
        p = OL.plan(self.d0(), labels, {}, "format")
        self.assertEqual(sorted(k for k, into, _ in p["merge"]), ["car_seat_talking", "car_talking"])
        d = self.d0()
        d["aliases"]["vertical"]["lazy_morning"] = {"into": "C5", "at": "t", "why": "x"}
        labs = {f"r{i}": self.lab("x", vname="lazy morning") for i in range(3)}
        self.assertEqual(OL.plan(d, labs, {}, "vertical", protected=frozenset({"lazy_morning"}))["unmerge"], [])
        self.assertEqual(OL.plan(d, labs, {}, "vertical")["unmerge"][0][0], "lazy_morning")

    def test_the_list_follows_the_live_verticals_and_names_are_unique(self):
        d = OL.load(self.st)
        self.assertIn("C5", d["lists"]["vertical"])
        OL.VLIST_HOOK = lambda: {"C5": {"name": "Direct address"}, "V-2": {"name": "Direct address"}, "V-3": {"name": "Gym tease"}}
        d = OL.load(self.st)
        self.assertIn("V-3", d["lists"]["vertical"])
        self.assertEqual([x["name"] for x in OL.names_for_prompt("vertical", d)], ["Direct address", "Gym tease"])

    def test_only_two_dimensions_and_only_vincent_undoes(self):
        self.assertEqual(OL.DIMS, ("format", "vertical"))
        labels = {"r1": {"named": {"persona": {"name": "gym girl", "same_as": "new"}}}}
        out = OL.nightly(labels, {}, state_dir=self.st)
        self.assertEqual(set(out), {"format", "vertical"})                     # a new dimension stays Vincent's
        with self.assertRaises(PermissionError):
            OL.undo("format", "x", "Elle", state_dir=self.st)


class RunsAsAdmin(unittest.TestCase):
    """C-LH29: run as admin, the root-only .env cannot be read: the music read says "no key", the label is not failed."""

    def test_unreadable_env_is_no_key(self):
        with mock.patch.dict("os.environ", {"ACOUSTID_API_KEY": ""}), \
                mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")), \
                mock.patch.object(Path, "exists", return_value=True):
            m = RL.music({"audio": None}, "talking")
        self.assertIn("no AcoustID key", m["fingerprint"])


if __name__ == "__main__":
    unittest.main()
