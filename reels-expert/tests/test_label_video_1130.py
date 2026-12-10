"""VIDEO + R-VERTICAL reader (Vincent Nov 30: "Why are you not giving it the video"; "Raise the spending cap, i will top up").
The Reel labeller sends the whole mp4 (with sound) in the same ONE call; one fallback to the frames (over the inline limit, the video
refused, a video error that is not an outage); an outage never falls back and uses no tries; each label says how it was read; cost
comes from the API's usage numbers; the daily caps still hold; old labels are re-read by video only after the new Reels and inside
the same caps and Instagram link-fetch limit. The lv 4 reader answers the closed format + place, two desires + evidence, the bit and a
confidence per sort, sees only the approved verticals, and the label job joins the vertical (format + desire). Open-ground Reels group
by vertical cell, then fingerprint family (never by the exact free-text key).
Run: .venv/bin/python -m unittest tests/test_label_video_1130.py"""
import json, shutil, subprocess, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import reel_labels as RL  # noqa: E402
import upstream_switches as US  # noqa: E402

NOW = datetime.now(timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
S = {"label_max_age_days": 60, "label_spend_cap_usd_day": 5.0, "label_max_per_day": 600, "label_max_per_run": 6,
     "label_model": "gemini-3.1-flash-lite", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.50, "label_link_fetch_per_day": 100}
VL = {"C5": {"name": "Direct address", "format": "talking", "desire": "singled_out_a_personal_invitation_to_him", "bit": "talks to him"},
      "C2": {"name": "Near-stranger", "format": "skit", "desire": "chosen_by_a_woman_who_makes_the_first_move", "bit": "first move"}}
BANK = [{"key": "singled_out_a_personal_invitation_to_him", "label": "Singled out", "description": "", "source_groups": []},
        {"key": "playful_double_meaning_tease", "label": "Tease", "description": "", "source_groups": []},
        {"key": "chosen_by_a_woman_who_makes_the_first_move", "label": "Chosen", "description": "", "source_groups": []}]
V4 = {"formats": list(RL.FORMATS), "hooks": list(RL.HOOKS), "sounds": list(RL.SOUNDS), "bank": BANK, "groups": [], "clusters": [],
      "verticals": VL, "reader": RL.LV}
USAGE = {"promptTokenCount": 7000, "candidatesTokenCount": 800, "thoughtsTokenCount": 0,
         "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 2000}, {"modality": "VIDEO", "tokenCount": 4000},
                                 {"modality": "AUDIO", "tokenCount": 1000}]}


def answer(fmt="talking", conf_d=0.8, read="He feels she picked him out of everyone.", fit=85, matched=("format", "desire")):
    return json.dumps({"format": fmt, "place": "car", "with_man": False, "hook": "direct_address", "desire_read": read,
                       "desire_evidence": ["2s: she says 'only you'"],
                       "new_pattern": {"situation": "in her car", "central_action": "tells him he is the only one", "payoff": "a wink"},
                       "cluster_guess": "C5", "cluster_fits": [{"id": "C5", "fit": fit, "matched": list(matched)}],
                       "conf": {"format": 0.9, "desire": conf_d, "bit": 0.6}, "positioning_cue": "girl who picks you",
                       "us_cues": [], "what_happened": "x", "actions": [], "on_screen_text": [], "frames_seen": ["1 @0s: car"],
                       "sound_type": "talking"})


class Box(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="tlv-"))
        cls.mp4 = cls.tmp / "src.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=64x64:rate=10", "-f", "lavfi",
                        "-i", "sine=duration=3", "-shortest", "-pix_fmt", "yuv420p", str(cls.mp4)], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.st = Path(tempfile.mkdtemp(prefix="tlvs-", dir=self.tmp))
        self.keep = {k: getattr(RL, k) for k in ("STATE", "STORE", "LOCK", "RUN_LOCK", "PRIORITY", "PRIORITY_LOCK", "GEMINI_HOOK",
                                                   "FETCH_HOOK", "LINK_HOOK", "TRANSCRIBE_HOOK", "VIDEO_ON_HOOK", "REREAD_ON_HOOK",
                                                   "READER_HOOK", "INLINE_VIDEO_MAX", "_analyst_codes", "log_cost", "vocab_v4",
                                                   "vocab", "_local_video", "ASR_LOCK", "music")}
        RL.STATE, RL.STORE = self.st, self.st / "reel_labels.json"
        RL.LOCK, RL.RUN_LOCK = self.st / ".l", self.st / ".r"
        RL.PRIORITY, RL.PRIORITY_LOCK = self.st / "p.json", self.st / ".p"
        RL.ASR_LOCK = self.st / "asr.lock"
        RL._analyst_codes = lambda: set()
        RL.log_cost = lambda *a, **k: None
        RL.music = lambda r, sound_type=None: {"ig_audio": "a"}   # the real one reads the root-only .env (AcoustID key)
        RL.vocab_v4 = RL.vocab = lambda: V4
        RL._local_video = lambda code: None
        RL.TRANSCRIBE_HOOK = lambda p: "only you"
        RL.FETCH_HOOK = RL.LINK_HOOK = lambda url, dest: shutil.copyfile(self.mp4, dest)
        RL.VIDEO_ON_HOOK = lambda: True
        RL.REREAD_ON_HOOK = lambda: False
        RL.READER_HOOK = lambda: True
        self.pf = sys.modules.get("proof_frames")
        sys.modules["proof_frames"] = types.SimpleNamespace(store=lambda *a, **k: None)   # never the live proof frames
        import market_trends as MT
        self.mts = MT.settings
        MT.settings = lambda: dict(S)
        self.calls = []

    def tearDown(self):
        for k, v in self.keep.items():
            setattr(RL, k, v)
        if self.pf is None:
            sys.modules.pop("proof_frames", None)
        else:
            sys.modules["proof_frames"] = self.pf
        import market_trends as MT
        MT.settings = self.mts

    def hook(self, fail_video=None, fail_frames=None, text=None):
        def h(prompt, images, video=None):
            self.calls.append({"video": video, "images": len(images), "prompt": prompt})
            if video is not None and fail_video:
                raise fail_video
            if video is None and fail_frames:
                raise fail_frames
            return text or answer(), dict(USAGE)
        RL.GEMINI_HOOK = h

    def reel(self, link=True, h=5):
        return {"creator": "a", "posted_at": iso(h), "url": "https://www.instagram.com/reel/X/", "caption": "c", "audio": "a",
                "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() + (7200 if link else -60)}}


class Request(Box):
    def test_parts_carry_the_video_as_one_mp4_part(self):
        p = RL.build_parts("t", [b"jpg"], video=b"MP4BYTES")
        self.assertEqual(len(p), 2)
        self.assertEqual(p[1]["inlineData"]["mimeType"], "video/mp4")
        import base64
        self.assertEqual(base64.b64decode(p[1]["inlineData"]["data"]), b"MP4BYTES")

    def test_frame_parts_unchanged(self):
        p = RL.build_parts("t", [b"a", b"b"])
        self.assertEqual([x["inlineData"]["mimeType"] for x in p[1:]], ["image/jpeg", "image/jpeg"])

    def test_video_mode_sends_the_video_in_one_call_and_stamps_the_label(self):
        self.hook()
        lab = RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["video"], self.mp4.read_bytes())
        self.assertEqual(self.calls[0]["images"], 0)
        self.assertIn("FULL VIDEO", self.calls[0]["prompt"])
        self.assertEqual((lab["read"], lab["model"], lab["lv"], lab["frames_sent"]), ("video", "gemini-3.1-flash-lite", 4, 0))
        self.assertEqual(lab["tokens"]["by_modality"], {"TEXT": 2000, "VIDEO": 4000, "AUDIO": 1000})
        self.assertNotIn("video_fallback", lab)

    def test_switch_off_sends_frames_only(self):
        RL.VIDEO_ON_HOOK = lambda: False
        self.hook()
        lab = RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(len(self.calls), 1)
        self.assertIsNone(self.calls[0]["video"])
        self.assertGreater(self.calls[0]["images"], 0)
        self.assertEqual(lab["read"], "frames")


class Fallback(Box):
    def test_video_refused_falls_back_once_to_frames(self):
        self.hook(fail_video=RL.VideoRejected("Gemini 400: Unsupported video mime type"))
        lab = RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual([c["video"] is not None for c in self.calls], [True, False])
        self.assertEqual(lab["read"], "frames")
        self.assertIn("VideoRejected", lab["video_fallback"])

    def test_frame_failure_after_fallback_is_not_retried_again(self):
        self.hook(fail_video=RuntimeError("boom"), fail_frames=RuntimeError("boom again"))
        with self.assertRaises(RuntimeError):
            RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(len(self.calls), 2)   # never a loop: one video call, one frame call

    def test_over_the_inline_limit_goes_straight_to_frames(self):
        RL.INLINE_VIDEO_MAX = 10
        self.hook()
        lab = RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(len(self.calls), 1)
        self.assertIsNone(self.calls[0]["video"])
        self.assertIn("over the inline limit", lab["video_fallback"])

    def test_outage_on_video_never_falls_back(self):
        self.hook(fail_video=RuntimeError("Gemini 429: Your project has exceeded its monthly spending cap"))
        with self.assertRaises(RuntimeError):
            RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(len(self.calls), 1)

    def test_outage_in_a_run_uses_no_tries(self):
        self.hook(fail_video=RuntimeError("Gemini 429: Your project has exceeded its monthly spending cap"))
        (self.st / "sourcing.json").write_text(json.dumps({"handles": {"a": {}}, "reels": {"N1": self.reel(), "N2": self.reel()}}))
        out = RL.tick(follow_up=False)
        self.assertEqual(len(self.calls), 1)                      # the run stops at the first refusal
        self.assertIn("out of credit or down", out["skipped"])
        d = RL.load()
        d["labels"]["N1"]["at"] = iso(7)
        self.assertIn("N1", [c for c, _ in RL.todo({"handles": {"a": {}}, "reels": {"N1": self.reel()}},
                                                    {"labels": {"N1": {**d["labels"]["N1"], "tries": 9}}}, S, NOW)])


class Cost(Box):
    def test_cost_prices_every_modality_from_the_usage_numbers(self):
        c = RL.cost(USAGE, {**S, "label_price_audio_in_per_m": 0.5})
        self.assertAlmostEqual(c, round(6000 / 1e6 * 0.25 + 1000 / 1e6 * 0.5 + 800 / 1e6 * 1.5, 6))

    def test_cost_without_details_uses_the_prompt_count(self):
        self.assertAlmostEqual(RL.cost({"promptTokenCount": 29000, "candidatesTokenCount": 900}, S),
                               round(29000 / 1e6 * 0.25 + 900 / 1e6 * 1.5, 6))

    def test_label_cost_is_the_usage_cost(self):
        self.hook()
        lab = RL.label_one("TV1", self.reel(), S, V4)
        self.assertEqual(lab["cost_usd"], RL.cost(USAGE, S))


class Caps(Box):
    def test_spend_cap_reached_means_no_call_and_no_reread(self):
        RL.REREAD_ON_HOOK = lambda: True
        self.hook()
        day = RL._day(NOW)
        RL._save({"labels": {"O1": {"format": "talking_to_camera", "v": 3, "at": iso(900)}}, "spend": {day: 5.0}, "count": {}, "runs": []})
        (self.st / "sourcing.json").write_text(json.dumps({"handles": {"a": {}}, "reels": {"N1": self.reel(), "O1": self.reel()}}))
        out = RL.tick(follow_up=False)
        self.assertEqual(self.calls, [])
        self.assertIn("spend cap", out["skipped"])

    def test_count_cap_stops_the_reread(self):
        RL.REREAD_ON_HOOK = lambda: True
        self.hook()
        day = RL._day(NOW)
        RL._save({"labels": {f"O{i}": {"format": "talking_to_camera", "v": 3, "at": iso(900 - i)} for i in range(4)},
                  "spend": {}, "count": {day: 598}, "runs": []})
        (self.st / "sourcing.json").write_text(json.dumps({"handles": {"a": {}}, "reels": {f"O{i}": self.reel() for i in range(4)}}))
        out = RL.tick(follow_up=False)
        self.assertEqual(len(out["reread"]), 2)
        self.assertEqual(RL.load()["count"][day], 600)


class Reread(Box):
    def setUp(self):
        super().setUp()
        RL.REREAD_ON_HOOK = lambda: True
        self.hook()

    def seed(self, olds, news=(), link=True):
        RL._save({"labels": {c: {"format": "talking_to_camera", "desire": "x", "v": 3, "at": iso(1000 - i), "cost_usd": 0.0086,
                                 "tokens": {"in": 29000}} for i, c in enumerate(olds)}, "spend": {}, "count": {}, "runs": []})
        reels = {c: self.reel(link=link) for c in olds}
        reels.update({c: self.reel() for c in news})
        (self.st / "sourcing.json").write_text(json.dumps({"handles": {"a": {}}, "reels": reels}))

    def test_new_reels_first_then_the_oldest_old_label(self):
        self.seed(["O_old", "O_new"], news=["N1"])
        out = RL.tick(max_n=2, follow_up=False)
        self.assertEqual([x["code"] for x in out["labeled"]], ["N1"])
        self.assertEqual([x["code"] for x in out["reread"]], ["O_old"])
        lab = RL.load()["labels"]["O_old"]
        self.assertEqual((lab["read"], lab["prev"]["read"], lab["prev"]["tokens_in"]), ("video", "frames", 29000))
        self.assertEqual(lab["desire"], "x")   # the old desire field is carried over untouched

    def test_switch_off_no_reread(self):
        RL.REREAD_ON_HOOK = lambda: False
        self.seed(["O1"])
        out = RL.tick(follow_up=False)
        self.assertNotIn("reread", out)
        self.assertEqual(self.calls, [])

    def test_reread_uses_the_same_link_fetch_limit(self):
        self.seed(["O1", "O2", "O3"], link=False)
        import market_trends as MT
        MT.settings = lambda: {**S, "label_link_fetch_per_day": 1}
        out = RL.tick(follow_up=False)
        self.assertEqual(len(out["reread"]), 1)
        self.assertEqual(RL.load()["link_fetch"][RL._day(NOW)], 1)

    def test_outage_during_reread_keeps_the_old_label(self):
        self.hook(fail_video=RuntimeError("Gemini 429: monthly spending cap"))
        self.seed(["O1"])
        out = RL.tick(follow_up=False)
        lab = RL.load()["labels"]["O1"]
        self.assertEqual((lab.get("read"), lab.get("format"), lab.get("error")), (None, "talking_to_camera", None))
        self.assertIn("out of credit or down", out["skipped"])

    def test_unfetchable_reel_is_marked_and_skipped_next_time(self):
        RL.LINK_HOOK = lambda url, dest: (_ for _ in ()).throw(RuntimeError("fetch by Instagram link failed: gone"))
        self.seed(["O1"], link=False)
        RL.tick(follow_up=False)
        self.assertIn("gone", RL.load()["labels"]["O1"]["reread_skip"])
        self.assertEqual(RL.reread_todo(RL.load(), json.loads((self.st / "sourcing.json").read_text()), NOW), [])


class Reader(unittest.TestCase):
    def test_closed_format_place_and_old_key_kept(self):
        lab = RL.clean_v4(answer(fmt="does_not_fit"), V4, None, S)
        self.assertEqual((lab["format"], lab["format_closed"], lab["place"]), ("other", "does_not_fit", "car"))
        self.assertEqual(RL.clean_v4(answer(fmt="talking"), V4)["format"], "talking_to_camera")
        self.assertNotIn("car", RL.schema_v4(V4)["properties"]["format"]["enum"])

    def test_skit_with_a_man_is_the_couple_reader_value(self):
        a = json.loads(answer(fmt="skit"))
        a["with_man"] = True
        self.assertEqual(RL.clean_v4(json.dumps(a), V4)["format"], "couple_skit")

    def test_desire_is_the_readers_own_sentence_and_the_old_field_is_untouched(self):
        lab = RL.clean_v4(answer(), V4)
        self.assertEqual((lab["desire_read"], lab["desire"]), ("He feels she picked him out of everyone.", ""))
        self.assertEqual(lab["desire_evidence"], ["2s: she says 'only you'"])
        self.assertEqual(RL.clean_v4(answer(), V4, old_desire="playful_double_meaning_tease")["desire"], "playful_double_meaning_tease")

    def test_low_confidence_desire_is_unsure(self):
        lab = RL.clean_v4(answer(conf_d=0.3), V4)
        self.assertEqual(lab["desire_read"], "unsure")
        self.assertEqual(lab["desire_read_raw"], "He feels she picked him out of everyone.")
        self.assertEqual(lab["conf"], {"format": 0.9, "desire": 0.3, "bit": 0.6})
        self.assertEqual(RL.clean_v4(answer(read="Unsure."), V4)["desire_read"], "unsure")

    def test_the_label_job_joins_the_vertical(self):
        self.assertEqual(RL.clean_v4(answer(), V4)["cluster_guess"], "C5")
        self.assertEqual(RL.clean_v4(answer(matched=("format",)), V4)["cluster_guess"], "new")     # desire not matched
        self.assertEqual(RL.clean_v4(answer(fit=60), V4)["cluster_guess"], "new")                  # fit too low
        skit = RL.clean_v4(answer(fmt="skit"), V4)                                                  # C5 is a talking vertical
        self.assertEqual((skit["cluster_guess"], skit["cluster_guess_reader"]), ("new", "C5"))

    def test_verticals_assign_honours_the_join(self):
        import verticals as VT
        self.assertEqual(VT.assign(RL.clean_v4(answer(), V4), None, VL), "C5")

    def test_the_reader_never_names_the_bit(self):
        lab = RL.clean_v4(answer(), V4)
        self.assertNotIn("name", lab["new_pattern"])
        self.assertNotIn("name", RL.schema_v4(V4)["properties"]["new_pattern"]["properties"])
        self.assertEqual(lab["new_pattern"]["payoff"], "a wink")

    def test_output_keeps_the_keys_downstream_parses(self):
        lab = RL.clean_v4(answer(), V4)
        for k in ("format", "hook", "desire", "positioning_cue", "cluster_guess", "cluster_fits", "new_pattern", "us_cues",
                  "sound_type", "confidence", "facts", "v"):
            self.assertIn(k, lab)
        self.assertEqual((lab["v"], lab["lv"]), (3, 4))

    def test_prompt_has_only_the_approved_verticals_and_no_cluster_dna(self):
        p = RL.prompt_v4({"caption": "c"}, "t", V4, mode="video")
        self.assertIn("FULL VIDEO", p)
        self.assertNotIn("Strategy Cluster", p)
        self.assertNotIn("You get 6 frames", p)
        self.assertIn("C5 \"Direct address\"", p)
        for k in ("desire_read", "desire_evidence", "place", "conf"):
            self.assertIn(k, p)
        for k in ("playful_double_meaning_tease", "singled_out_a_personal", "other:<"):
            self.assertNotIn(k, p)      # owner Nov 30: no desire bank, no keys to pick
        self.assertEqual(RL.schema_v4(V4)["properties"]["cluster_guess"]["enum"], ["C2", "C5", "new"])

    def test_old_prompt_no_longer_says_six_frames(self):
        v = {**V4, "clusters": []}
        self.assertNotIn("You get 6 frames", RL.prompt({"caption": ""}, "", v))


class Groups(unittest.TestCase):
    # imported here, not at load time: test_verticals_1130 points label_clusters at its own temp state dir when it loads
    @property
    def LCL(self):
        import label_clusters
        return label_clusters

    def lab(self, fmt, des, key):
        return {"v": 3, "format": fmt, "desire": des, "cluster_guess": "new", "new_pattern": {"key": key}}

    def test_open_ground_groups_by_cell_then_family_not_by_key(self):
        labels = {"a": self.lab("talking_to_camera", "playful_double_meaning_tease", "k1"),
                  "b": self.lab("talking_to_camera", "playful_double_meaning_tease", "k2"),
                  "c": self.lab("talking_to_camera", "playful_double_meaning_tease", "k3"),
                  "d": self.lab("mirror", "playful_double_meaning_tease", "k1"),
                  "e": self.lab("talking_to_camera", "singled_out_a_personal_invitation_to_him", "k9")}   # in C5: not grouped
        gs = self.LCL.cell_groups(labels, lambda c: c, fam={"a": "F1", "b": "F1", "c": "F2", "d": "F1"}, vlist=VL)
        got = {g["key"]: sorted(g["codes"]) for g in gs}
        self.assertEqual(got, {"cell:talking|playful_double_meaning_tease:F1": ["a", "b"],
                               "cell:talking|playful_double_meaning_tease:F2": ["c"],
                               "cell:mirror|playful_double_meaning_tease:F1": ["d"]})

    def test_no_family_yet_sits_in_its_cell(self):
        gs = self.LCL.cell_groups({"a": self.lab("mirror", "x", "k")}, lambda c: None, fam={}, vlist=VL)
        self.assertTrue(gs[0]["key"].endswith(":unmapped"))


class Switches(unittest.TestCase):
    def test_both_switches_exist_and_are_switch_only(self):
        self.assertEqual(US.GATES["label_video"], (None, None))
        self.assertEqual(US.GATES["label_video_reread"], (None, None))


if __name__ == "__main__":
    unittest.main()
