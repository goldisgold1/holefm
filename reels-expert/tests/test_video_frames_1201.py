"""fix1201 frames (Vincent Dec 1 2026: "yeah it need to do that and redo fingerprint"). The market map's frames are cut from the Reel's
own video (core/video_frames) instead of the burner's screenshots: KEEP frames at the label step's positions, 384 px tall, checked in a
temp folder before anything moves; the old files are moved aside (never deleted); a black or unreadable video leaves the Reel as it
is; a Reel a card cites as proof is never touched; the fingerprint sees the change by itself (its hash covers frame names + sizes); the
backfill / sweep is capped, stops under the free-disk floor and gives up on a broken video after MAX_TRIES. The three download hooks
(label step, source fetch, proof_frames timer) call it. Temp paths only, real ffmpeg on tiny generated videos.
Run: .venv/bin/python -m unittest tests/test_video_frames_1201.py"""
import hashlib, importlib, json, os, shutil, subprocess, sys, tempfile, types, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "tests"))
TMP = Path(tempfile.mkdtemp(prefix="tvf-"))
_ENV = {k: os.environ.get(k) for k in ("PROOF_FRAMES_ROOT", "VIDEO_FRAMES_STATE_DIR", "VIDEO_FRAMES_SOURCES", "FINGERPRINTS_STATE_DIR")}
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
os.environ["VIDEO_FRAMES_STATE_DIR"] = str(TMP / "state")
os.environ["VIDEO_FRAMES_SOURCES"] = str(TMP / "reel-sources")
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP / "state")
import video_frames as VF  # noqa: E402

CODE, CODE2, H = "DAbcdefgh01", "DAbcdefgh02", "amy"


def _ff(args, out):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y"] + args + ["-pix_fmt", "yuv420p", str(out)], check=True)


def _shot(path, colour=(200, 120, 90), size=(339, 602)):
    from PIL import Image
    Image.new("RGB", size, colour).save(path, "JPEG")


def _sha(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vids = Path(tempfile.mkdtemp(prefix="vids-", dir=TMP))
        cls.good = cls.vids / "good.mp4"
        _ff(["-f", "lavfi", "-i", "testsrc=duration=4:size=108x192:rate=10"], cls.good)
        cls.black = cls.vids / "black.mp4"
        _ff(["-f", "lavfi", "-i", "color=c=black:s=108x192:d=4:r=10"], cls.black)
        cls.fade = cls.vids / "fade.mp4"
        _ff(["-f", "lavfi", "-i", "testsrc=duration=4:size=108x192:rate=10", "-vf", "fade=in:st=0:d=0.4"], cls.fade)

    def setUp(self):
        for d in ("competitors", "state", "reel-sources"):
            shutil.rmtree(TMP / d, ignore_errors=True)
        (TMP / "state").mkdir(parents=True)
        self.src({CODE: {"creator": H, "x": 9.0}, CODE2: {"creator": H, "x": 2.0}})
        importlib.reload(VF)
        self.fr = TMP / "competitors" / H / "frames"
        self.fr.mkdir(parents=True)

    def src(self, reels):
        (TMP / "state" / "sourcing.json").write_text(json.dumps({"handles": {H: {}}, "reels": reels}))

    def screenshots(self, code=CODE, n=12):
        for i in range(n):
            _shot(self.fr / f"{code}_{i}.jpg", (40 + i * 10, 120, 90))
        return {i: _sha(self.fr / f"{code}_{i}.jpg") for i in range(n)}

    def on_disk(self, code=CODE):
        return VF.frames_on_disk(H, code)

    def snapshot(self):
        return {p.name: _sha(p) for p in sorted(self.fr.iterdir()) if p.is_file()}


class Refresh(Base):
    def test_screenshots_are_replaced_by_video_cuts_and_kept_aside(self):
        before = self.screenshots()
        res = VF.refresh(H, CODE, self.good)
        self.assertEqual(res["result"], "cut")
        files = self.on_disk()
        self.assertEqual(sorted(files), list(range(VF.KEEP)))          # numbers 6..11 are gone from the fingerprint's folder
        from PIL import Image
        for p in files.values():
            with Image.open(p) as im:
                self.assertEqual(im.size[1], VF.HEIGHT)
            self.assertFalse(VF.is_black(p))
        arch = TMP / "competitors" / H / VF.ARCHIVE
        kept = {p.name: _sha(p) for p in arch.iterdir()}
        self.assertEqual(kept, {f"{CODE}_{i}.jpg": s for i, s in before.items()})   # every screenshot kept byte for byte

    def test_black_video_leaves_the_screenshots_untouched(self):
        self.screenshots()
        snap = self.snapshot()
        res = VF.refresh(H, CODE, self.black)
        self.assertEqual(res["result"], "failed")
        self.assertIn("black", res["why"])
        self.assertEqual(self.snapshot(), snap)
        self.assertFalse((TMP / "competitors" / H / VF.ARCHIVE).exists())
        self.assertEqual([p.name for p in (TMP / "competitors" / H).iterdir()], ["frames"])   # no temp folder left behind

    def test_frames_sit_at_the_label_steps_positions(self):
        """6 one-second colour blocks: frame n (at 6*n/6 = n s) must show block n."""
        cols = ["red", "lime", "blue", "yellow", "cyan", "magenta"]
        rgb = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255)]
        v = TMP / "blocks.mp4"
        args = []
        for c in cols:
            args += ["-f", "lavfi", "-i", f"color=c={c}:s=108x192:d=1:r=25"]
        _ff(args + ["-filter_complex", "".join(f"[{i}:v]" for i in range(6)) + "concat=n=6:v=1:a=0"], v)
        out = Path(tempfile.mkdtemp(prefix="pos-", dir=TMP))
        from PIL import Image, ImageStat
        frames = VF.cut(v, out)
        self.assertEqual(len(frames), VF.KEEP)
        for n, p in enumerate(frames):
            with Image.open(p) as im:
                m = ImageStat.Stat(im.convert("RGB")).mean
            self.assertTrue(all(abs(a - b) < 60 for a, b in zip(m, rgb[n])), f"frame {n} is {m}, want {rgb[n]}")

    def test_a_black_first_frame_is_cut_again_a_moment_later(self):
        res = VF.refresh(H, CODE, self.fade)
        self.assertEqual(res["result"], "cut")
        self.assertFalse(VF.is_black(self.on_disk()[0]))

    def test_a_reel_cited_as_proof_is_never_touched(self):
        self.screenshots()
        snap = self.snapshot()
        (TMP / "state" / "market_poscards.json").write_text(json.dumps({"cards": [{"evidence": [f"reel:{CODE}#2"]}]}))
        self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "held")
        self.assertEqual(self.snapshot(), snap)

    def test_a_citation_that_appears_during_the_cut_holds_the_swap(self):
        self.screenshots()
        snap = self.snapshot()
        real = VF.cut

        def cut_then_cite(v, out):
            frames = real(v, out)
            (TMP / "state" / "market_poscards.json").write_text(json.dumps({"e": [f"reel:{CODE}#4"]}))
            return frames
        VF.cut = cut_then_cite
        try:
            self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "held")
        finally:
            VF.cut = real
        self.assertEqual(self.snapshot(), snap)

    def test_a_swap_cut_short_leaves_every_name_filled_and_keeps_the_old_pictures(self):
        before = self.screenshots()
        real, calls = os.replace, []

        def flaky(src, dst):
            if Path(dst).parent.name == "frames":
                calls.append(dst)
                if len(calls) == 3:
                    raise OSError("disk hiccup")
            return real(src, dst)
        VF.os.replace = flaky
        try:
            res = VF.refresh(H, CODE, self.good)
        finally:
            VF.os.replace = real
        self.assertEqual(res["result"], "failed")
        self.assertIn("swap stopped", res["why"])
        self.assertEqual(sorted(self.on_disk()), list(range(12)))      # no name was ever left empty
        arch = TMP / "competitors" / H / VF.ARCHIVE
        self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "cut")
        self.assertTrue(set(before.values()) <= {_sha(p) for p in arch.iterdir()})   # every screenshot still on disk

    def test_a_cut_stops_at_its_time_budget(self):
        self.screenshots()
        snap = self.snapshot()
        keep = VF.CUT_BUDGET_S
        VF.CUT_BUDGET_S = 0
        try:
            res = VF.refresh(H, CODE, self.good)
        finally:
            VF.CUT_BUDGET_S = keep
        self.assertEqual(res["result"], "failed")
        self.assertIn("time budget", res["why"])
        self.assertEqual(self.snapshot(), snap)

    def test_a_done_reel_is_left_alone(self):
        self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "cut")
        mt = {p.name: p.stat().st_mtime_ns for p in self.fr.iterdir()}
        self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "done")
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in self.fr.iterdir()}, mt)

    def test_a_black_old_cut_frame_is_replaced(self):
        VF.refresh(H, CODE, self.good)
        from PIL import Image
        Image.new("RGB", (216, 384), (0, 0, 0)).save(self.fr / f"{CODE}_0.jpg", "JPEG")
        self.assertEqual(VF.refresh(H, CODE, self.good)["result"], "cut")
        self.assertFalse(VF.is_black(self.on_disk()[0]))

    def test_not_a_sourcing_reel_writes_nothing(self):
        res = VF.refresh(H, "DZzzzzzzz99", self.good)
        self.assertEqual(res["result"], "skipped")
        self.assertEqual(list(self.fr.iterdir()), [])

    def test_frames_go_to_the_sourcing_creators_folder(self):
        res = VF.refresh("someone_else", CODE, self.good)
        self.assertEqual(res["result"], "cut")
        self.assertEqual(sorted(self.on_disk()), list(range(VF.KEEP)))
        self.assertFalse((TMP / "competitors" / "someone_else").exists())

    def test_the_fingerprint_sees_the_new_frames_by_itself(self):
        import numpy  # noqa: F401  (fingerprints imports it)
        import fingerprints as FP
        importlib.reload(FP)
        self.screenshots()
        h0 = FP.reel_inputs(CODE)["hash"]
        VF.refresh(H, CODE, self.good)
        FP._sources(fresh=True)
        after = FP.reel_inputs(CODE)
        self.assertNotEqual(after["hash"], h0)          # stale: the nightly re-embeds it
        self.assertEqual(len(after["frames"]), VF.KEEP)


class Backfill(Base):
    def video(self, code=CODE, src=None):
        d = TMP / "competitors" / H / "videos"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src or self.good, d / f"{code}.mp4")

    def test_cuts_reels_with_a_video_and_records_the_run(self):
        self.screenshots(CODE)
        self.screenshots(CODE2)
        self.video(CODE)
        out = VF.backfill(log=lambda *a: None)
        self.assertEqual((out["reels_with_video"], out["cut"], out["frames_cut"], out["moved"]), (1, 1, VF.KEEP, 12))
        self.assertEqual(len(self.on_disk(CODE2)), 12)    # no video: the screenshots stay (the fallback)
        self.assertEqual(VF.load()["runs"][-1]["cut"], 1)

    def test_source_fetch_videos_count(self):
        self.screenshots(CODE)
        p = TMP / "reel-sources" / "C2" / f"amy_{CODE}.mp4"
        p.parent.mkdir(parents=True)
        shutil.copyfile(self.good, p)
        (TMP / "reel-sources" / "manifest.json").write_text(json.dumps({"items": {"ig:" + CODE: {"path": str(p)}}}))
        self.assertEqual(VF.backfill(log=lambda *a: None)["cut"], 1)

    def test_a_second_run_skips_done_reels_without_cutting(self):
        self.video(CODE)
        VF.backfill(log=lambda *a: None)
        calls = []
        real = VF.refresh
        VF.refresh = lambda *a, **k: calls.append(a) or real(*a, **k)
        try:
            out = VF.backfill(log=lambda *a: None)
        finally:
            VF.refresh = real
        self.assertEqual((out["cut"], out["done"], calls), (0, 1, []))

    def test_stops_under_the_free_disk_floor(self):
        self.screenshots(CODE)
        self.video(CODE)
        VF.FREE_HOOK = lambda p: VF.MIN_FREE_GB - 0.1
        try:
            out = VF.backfill(log=lambda *a: None)
        finally:
            VF.FREE_HOOK = None
        self.assertEqual(out["cut"], 0)
        self.assertIn("free disk", out["stopped"])
        self.assertEqual(len(self.on_disk(CODE)), 12)

    def test_a_broken_video_is_given_up_after_max_tries(self):
        self.video(CODE, self.black)
        for _ in range(VF.MAX_TRIES):
            self.assertEqual(VF.backfill(log=lambda *a: None)["failed"], 1)
        out = VF.backfill(log=lambda *a: None)
        self.assertEqual((out["failed"], out["given_up"]), (0, 1))

    def test_a_new_video_file_gets_new_tries(self):
        self.video(CODE, self.black)
        for _ in range(VF.MAX_TRIES):
            VF.backfill(log=lambda *a: None)
        self.assertEqual(VF.backfill(log=lambda *a: None)["given_up"], 1)
        self.video(CODE, self.good)          # a re-download: another file, another size
        self.assertEqual(VF.backfill(log=lambda *a: None)["cut"], 1)

    def test_temp_folders_of_a_killed_run_are_cleared(self):
        old, fresh = TMP / "competitors" / H / ".vf-old", TMP / "competitors" / H / ".vf-new"
        for t in (old, fresh):
            t.mkdir()
            (t / "f0.jpg").write_bytes(b"x")
        past = __import__("time").time() - 2 * VF.TEMP_MAX_AGE_S
        os.utime(old, (past, past))
        self.assertEqual(VF.backfill(log=lambda *a: None)["temp_cleared"], 1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())

    def test_max_caps_the_cut_attempts(self):
        self.video(CODE)
        self.video(CODE2)
        out = VF.backfill(max_n=1, log=lambda *a: None)
        self.assertEqual((out["cut"], out["left"]), (1, 1))

    def test_cited_reels_are_counted_as_held(self):
        self.screenshots(CODE)
        self.video(CODE)
        (TMP / "state" / "market_desire.json").write_text(json.dumps({"x": f"reel:{CODE}#7"}))
        out = VF.backfill(log=lambda *a: None)
        self.assertEqual((out["cut"], out["held"]), (0, 1))

    def test_one_run_at_a_time(self):
        import fcntl
        with open(VF.STATE / ".video_frames.run.lock", "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(VF.backfill(log=lambda *a: None).get("busy"))


class Hooks(unittest.TestCase):
    """Each download place calls video_frames.refresh with the video it holds (a recorder stands in; nothing live is touched)."""

    def setUp(self):
        self.calls = []
        self.vf = sys.modules.get("video_frames")
        sys.modules["video_frames"] = types.SimpleNamespace(
            refresh=lambda h, c, v, **k: self.calls.append((h, c, str(v), Path(v).is_file())) or {"result": "cut"},
            sweep=lambda *a, **k: self.calls.append(("sweep",)) or {"cut": 0})

    def tearDown(self):
        if self.vf is None:
            sys.modules.pop("video_frames", None)
        else:
            sys.modules["video_frames"] = self.vf

    def test_source_fetch_cuts_frames_from_the_video_it_fetched(self):
        import source_fetch as SF
        tmp = Path(tempfile.mkdtemp(prefix="sf-", dir=TMP))
        keep = (SF.BASE, SF.MANIFEST, SF.download)
        src = tmp / "src.mp4"
        _ff(["-f", "lavfi", "-i", "testsrc=duration=2:size=64x64:rate=10"], src)
        SF.BASE, SF.MANIFEST = tmp, tmp / "manifest.json"
        def dl(url, dest, log=print):   # the real download: mkdir + yt-dlp; None = fetched
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        SF.download = dl
        try:
            url = "https://www.tiktok.com/@amy/video/123456"
            done = SF._run(only={SF._key(url): {"url": url, "clusters": set(), "ec_ids": set()}}, log=lambda *a: None)
        finally:
            SF.BASE, SF.MANIFEST, SF.download = keep
        self.assertEqual(len(done), 1)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][1], "123456")
        self.assertTrue(self.calls[0][3])

    def test_proof_frames_timer_runs_the_sweep(self):
        import proof_frames as PF
        keep = PF.backfill
        PF.backfill = lambda *a, **k: {"kept": 0}
        try:
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                PF.main(["backfill", "--max", "1"])
        finally:
            PF.backfill = keep
        self.assertIn(("sweep",), self.calls)


from test_label_video_1130 import Box as _LabelBox, S as _S, V4 as _V4  # noqa: E402  (an import failure fails this file loudly)


if True:
    class LabelHook(_LabelBox):
        def test_label_step_cuts_frames_from_the_video_it_downloaded(self):
            calls = []
            vf = sys.modules.get("video_frames")
            sys.modules["video_frames"] = types.SimpleNamespace(
                refresh=lambda h, c, v, **k: calls.append((h, c, Path(v).is_file())) or {"result": "cut"})
            try:
                self.hook()
                import reel_labels as RL
                RL.label_one("TV1", self.reel(), _S, _V4)
            finally:
                if vf is None:
                    sys.modules.pop("video_frames", None)
                else:
                    sys.modules["video_frames"] = vf
            self.assertEqual(calls, [("a", "TV1", True)])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
    for k, v in _ENV.items():   # later test modules in the same run see the environment as it was
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


if __name__ == "__main__":
    unittest.main(verbosity=1)
