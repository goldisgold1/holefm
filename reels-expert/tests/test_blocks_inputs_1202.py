"""blocks-1202 (Vincent Dec 2, "implement and go pull why"): MEASURED Nov 22-Dec 1, about 10 of 23 blocked Reel jobs died halfway on
an input the server could have checked first (source pack after the paid first frame, caption-clean clip made only when the video row
asked, then timed out), and 2 on the free pre-render check that could not measure ("no background left once the people are masked").
Rules proven here (stubs and temp folders only, never live state):
  1. inputs gate: a Reel card's job is drafted only when the source file, its pack (with words) and, when the pack shows captions,
     the caption-clean clip exist; a missing part is asked for and the card waits; a pack failed PACK_MAX_FAILS times = take the next source.
  2. source_pack builds what cards and held slots wait on (a slot held for its pack was never wanted: deadlock with require_pack on).
  3. the pre-render check never stops a row when it could not measure (switch or not); a measured fail still holds.
Run: .venv/bin/python -m unittest tests.test_blocks_inputs_1202"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="blocks1202-"))
os.environ["HF_STATE_DIR"] = str(TMP / "hf")
os.environ["HF_OUT_DIR"] = str(TMP / "hfout")
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
(TMP / "hf").mkdir()
(TMP / "hfout").mkdir()
CORE = Path(os.environ.get("BLOCKS_CORE") or Path(__file__).resolve().parent.parent / "core")
sys.path.insert(0, str(CORE))


def _load(name, alias):
    spec = importlib.util.spec_from_file_location(alias, str(CORE / f"{name}.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SR = _load("slot_ready", "slot_ready")          # registered under its own name: job_preflight / source_pack import it
sys.modules["slot_ready"] = SR
SR.SWITCH, SR.STORE = TMP / "slot_ready.json", TMP / "slot_ready_state.json"


def src_file(name="src.mp4") -> Path:
    p = TMP / "media" / name
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(b"x")
    return p


def sheet() -> str:
    p = TMP / "packs" / "timeline.jpg"
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(b"j")
    return str(p)


CAPS = [{"start": 0, "end": 2, "y0": 0.7, "y1": 0.75, "text": "hi there"}]


class InputsCheck(unittest.TestCase):
    def setUp(self):
        for f in (SR._want_file(),):
            f.unlink(missing_ok=True)
        self.src = src_file()
        self.man = {"ig:C1": {"path": str(self.src), "duration_s": 10.0}}
        self.calls = []

    def clean(self, ready):
        def fn(path, caps, queue):
            self.calls.append((path, len(caps), queue))
            return Path(path) if ready else None
        return fn

    def test_missing_file_waits_on_download(self):
        v = SR.inputs_check("C1", manifest={}, packs={}, failures={})
        self.assertEqual((v["ok"], v["wait"], v["step"]), (False, True, "download"))

    def test_missing_pack_waits_and_is_asked_for_only_when_recording(self):
        v = SR.inputs_check("C1", manifest=self.man, packs={}, failures={})
        self.assertEqual((v["ok"], v["wait"], v["step"]), (False, True, "pack"))
        self.assertEqual(SR.wanted_inputs(), [], "a dry check writes nothing")
        SR.inputs_check("C1", manifest=self.man, packs={}, failures={}, record=True)
        self.assertEqual(SR.wanted_inputs(), ["C1"])

    def test_pack_without_words_waits(self):
        v = SR.inputs_check("C1", manifest=self.man, packs={"C1": {"sheet": sheet(), "version": 3, "words_from": "none"}}, failures={})
        self.assertEqual((v["ok"], v["wait"], v["step"]), (False, True, "pack"))

    def test_pack_failed_five_times_on_this_file_is_out(self):
        mt = int(self.src.stat().st_mtime)
        v = SR.inputs_check("C1", manifest=self.man, packs={}, failures={"C1": {"count": 5, "error": "TimeoutExpired", "source_mtime": mt}})
        self.assertEqual((v["ok"], v["wait"], v["step"]), (False, False, "pack"))
        v = SR.inputs_check("C1", manifest=self.man, packs={}, failures={"C1": {"count": 5, "error": "x", "source_mtime": mt - 99}})
        self.assertTrue(v["wait"], "a new download starts the count again")

    def test_captions_wait_for_the_clean_clip(self):
        packs = {"C1": {"sheet": sheet(), "version": 3, "words_from": "audio", "captions": CAPS}}
        v = SR.inputs_check("C1", manifest=self.man, packs=packs, failures={}, clean=self.clean(False), record=True)
        self.assertEqual((v["ok"], v["wait"], v["step"]), (False, True, "clean"))
        self.assertEqual(self.calls[-1][2], True, "recording asks the clean step for it")
        v = SR.inputs_check("C1", manifest=self.man, packs=packs, failures={}, clean=self.clean(True))
        self.assertTrue(v["ok"], v)

    def test_no_captions_needs_no_clean(self):
        packs = {"C1": {"sheet": sheet(), "version": 3, "words_from": "audio", "captions": []}}
        v = SR.inputs_check("C1", manifest=self.man, packs=packs, failures={}, clean=self.clean(False))
        self.assertTrue(v["ok"], v)
        self.assertEqual(self.calls, [])

    def test_slot_source_check_holds_for_pack_and_clean_when_required(self):
        cfg = {**SR.DEFAULTS, "require_pack": True, "captions": "kling"}
        v = SR.source_check("C1", manifest=self.man, packs={}, cards=[], cfg=cfg)
        self.assertEqual((v["ok"], v["step"]), (False, "pack"))
        keep = SR._wan_max_s
        SR._wan_max_s = lambda: 15.0
        try:
            packs = {"C1": {"sheet": sheet(), "version": 3, "words_from": "audio", "captions": CAPS}}
            v = SR.source_check("C1", manifest=self.man, packs=packs, cards=[], cfg=cfg, clean=self.clean(False))
            self.assertEqual((v["ok"], v["wait"], v["step"]), (False, True, "clean"))
            v = SR.source_check("C1", manifest=self.man, packs=packs, cards=[], cfg=cfg, clean=self.clean(True))
            self.assertTrue(v["ok"], v)
        finally:
            SR._wan_max_s = keep


class PreflightAnyStage(unittest.TestCase):
    """job_preflight: a Stage A card (not only Production) is refused while its inputs are missing."""

    @classmethod
    def setUpClass(cls):
        hf = types.ModuleType("higgsfield_step")
        hf.ledger_ok = lambda: True
        hf.paid_renders = lambda ec: []
        hf.render_cap = lambda ec: 2
        ro = types.ModuleType("remake_ok")
        ro.entry = lambda ec: {}
        cls.saved = {k: sys.modules.get(k) for k in ("higgsfield_step", "remake_ok")}
        sys.modules.update(higgsfield_step=hf, remake_ok=ro)
        cls.JP = _load("job_preflight", "jp_blocks1202")
        cls.JP._model_gate = lambda card: ""
        cls.JP._source_s = lambda card: 10.0

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def setUp(self):
        SR.SWITCH.write_text(json.dumps({"on": True, "require_pack": True}))
        self.src = src_file()
        SR._CTX.clear()
        SR._CTX.update(at=time.monotonic() + 3600, manifest={"ig:C1": {"path": str(self.src), "duration_s": 10.0}}, packs={}, cards=[])
        self.card = {"id": "EC-1", "stage": "stage_a", "source_references": [{"source_reel_id": "C1"}]}

    def test_stage_a_card_waits_for_its_pack(self):
        ok, why, who = self.JP.check("EC-1", "EC-1-RV1", self.card)
        self.assertFalse(ok)
        self.assertIn("source pack", why)
        self.assertIn("server finishes it", who)

    def test_stage_a_card_goes_when_inputs_exist(self):
        SR._CTX["packs"] = {"C1": {"sheet": sheet(), "version": 3, "words_from": "audio", "captions": []}}
        ok, why, _ = self.JP.check("EC-1", "EC-1-RV1", self.card)
        self.assertTrue(ok, why)

    def test_require_pack_off_keeps_the_old_behaviour(self):
        SR.SWITCH.write_text(json.dumps({"on": True, "require_pack": False}))
        ok, why, _ = self.JP.check("EC-1", "EC-1-RV1", self.card)
        self.assertTrue(ok, why)


class PackRunWants(unittest.TestCase):
    def setUp(self):
        self.SP = _load("source_pack", "sp_blocks1202")
        self.SP.STORE, self.SP.LOCK, self.SP.PACKS = TMP / "sp.json", TMP / ".sp.lock", TMP / "packs"
        self.SP.STORE.unlink(missing_ok=True)
        self.SP.SLOT_STATE = SR.STORE
        uf = types.ModuleType("usr_frame")
        uf.load = lambda: {"audits": {}}
        ss = types.ModuleType("source_supply")
        ss.person_picks = lambda: {"PICK1": {}}
        self.saved = {k: sys.modules.get(k) for k in ("usr_frame", "source_supply")}
        sys.modules.update(usr_frame=uf, source_supply=ss)
        SR._want_file().unlink(missing_ok=True)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_held_slots_and_waiting_cards_are_wanted_before_picks(self):
        SR.STORE.write_text(json.dumps({"v": 1, "slots": {"s1": {"ready": False, "hold": True, "source": "HELDPACK",
                                                                     "reason": "the source pack for HELDPACK is not built yet"}}}))
        SR.note_wanted("CARDWAIT")
        w = self.SP._wanted_codes()
        self.assertIn("HELDPACK", w)
        self.assertIn("CARDWAIT", w)
        self.assertLess(w.index("CARDWAIT"), w.index("PICK1"))

    def test_run_gives_up_after_the_cap_on_the_same_file(self):
        f = src_file("cap.mp4")
        mt = int(f.stat().st_mtime)
        self.SP._wanted_codes = lambda: ["CAP1"]
        built = []
        self.SP.build = lambda code, path: built.append(code) or (_ for _ in ()).throw(RuntimeError("boom"))
        hs = types.ModuleType("higgsfield_step")
        hs._ro = lambda: types.SimpleNamespace(find_media=lambda k: str(f))
        pt = types.ModuleType("prepub_transcript")
        pt.candidates = lambda: []
        saved = {k: sys.modules.get(k) for k in ("higgsfield_step", "prepub_transcript", "reel_post")}
        sys.modules.update(higgsfield_step=hs, prepub_transcript=pt, reel_post=types.ModuleType("reel_post"))
        try:
            self.SP.STORE.write_text(json.dumps({"packs": {}, "compares": {}, "failures": {
                "CAP1": {"ts": 0, "count": self.SP.PACK_MAX_FAILS, "error": "TimeoutExpired", "source_mtime": mt}}}))
            self.SP.run(log=lambda *a: None)
            self.assertEqual(built, [], "capped: no more tries on the same file")
            self.SP.STORE.write_text(json.dumps({"packs": {}, "compares": {}, "failures": {
                "CAP1": {"ts": 0, "count": 2, "error": "TimeoutExpired", "source_mtime": mt}}}))
            self.SP.run(log=lambda *a: None)
            self.assertEqual(built, ["CAP1"], "under the cap it is tried again")
            fl = self.SP.load()["failures"]["CAP1"]
            self.assertEqual((fl["count"], fl["source_mtime"]), (3, mt))
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v


class HiggsfieldParts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for k in ("higgsfield_step", "prerender_check"):
            m = sys.modules.get(k)
            if isinstance(m, types.ModuleType) and not getattr(m, "__file__", None):
                sys.modules.pop(k)
        cls.HS = _load("higgsfield_step", "hs_blocks1202")
        import prerender_check as PC
        cls.PC = PC
        cls.keep = (PC.audit_inputs, PC.lookup, PC.override_for)
        PC.audit_inputs = lambda au: ("/x/first.png", "/x/src.jpg", "keep")
        PC.override_for = lambda *a: None

    @classmethod
    def tearDownClass(cls):
        cls.PC.audit_inputs, cls.PC.lookup, cls.PC.override_for = cls.keep

    def gate(self):
        rec = {"key": "job-1|EC1", "ec_id": "EC1"}
        return self.HS._prerender_gate(rec, {"id": "au"}, {}), rec

    def test_not_measured_never_holds_even_with_the_old_switch_on(self):
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"prerender_unverified_holds": True}))
        self.PC.lookup = lambda *a: {"verdict": "unverified", "failed": [], "mode": "keep", "face": None, "setting": None,
                                     "unverified": ["setting: RuntimeError: no background left to compare once the people are masked (0%)"]}
        closed, rec = self.gate()
        self.assertFalse(closed)
        self.assertNotEqual(rec.get("status"), "awaiting_prerender_check")
        self.assertIn("no background", rec["prerender_not_measured"]["why"][0])

    def test_an_error_inside_the_check_never_holds(self):
        def boom(*a):
            raise RuntimeError("cache broken")
        self.PC.lookup = boom
        closed, rec = self.gate()
        self.assertFalse(closed)
        self.assertIn("cache broken", rec["prerender_not_measured"]["why"][0])

    def test_a_measured_fail_still_holds(self):
        self.PC.lookup = lambda *a: {"verdict": "fail", "failed": ["face"], "unverified": [], "mode": "keep",
                                     "face": {"distance": 0.52, "ok": False}, "setting": None}
        closed, rec = self.gate()
        self.assertTrue(closed)
        self.assertEqual(rec["status"], "awaiting_prerender_check")

    def test_source_clean_queues_once_and_rows_use_it(self):
        HS = self.HS
        HS.CLEAN_QUEUE.unlink(missing_ok=True)
        f = src_file("capsrc.mp4")
        self.assertIsNone(HS.source_clean(f, CAPS, queue=False))
        self.assertFalse(HS.CLEAN_QUEUE.exists(), "a dry look queues nothing")
        self.assertIsNone(HS.source_clean(f, CAPS))
        self.assertIn(HS.source_clean_key(f), json.loads(HS.CLEAN_QUEUE.read_text()))
        out = HS._clean_out(HS.source_clean_key(f))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"clean")
        self.assertEqual(HS.source_clean(f, CAPS), out)
        self.assertEqual(HS._clean_cached(f, "job-9|EC9", CAPS), out, "the row takes the clean made before the job")
        self.assertEqual(HS.source_clean(f, []), f, "no captions = the source as is")

    def test_ahead_cleans_are_capped_and_live_rows_go_first(self):
        HS = self.HS
        HS.CLEAN_QUEUE.unlink(missing_ok=True)
        for i in range(HS.CLEAN_AHEAD_MAX + 2):
            HS.source_clean(src_file(f"cap{i}.mp4"), CAPS)
        q = json.loads(HS.CLEAN_QUEUE.read_text())
        self.assertEqual(sum(1 for k in q if k.startswith("src-")), HS.CLEAN_AHEAD_MAX)
        row = src_file("row.mp4")
        q["job-1|EC1"] = {"src": str(row), "caps": CAPS, "ts": time.time(), "first_ts": time.time() + 999}
        HS.CLEAN_QUEUE.write_text(json.dumps(q))
        order = []
        keep = HS._clean_clip
        HS._clean_clip = lambda src, key, caps: order.append(key)
        try:
            HS.clean_run(log=lambda *a: None)
        finally:
            HS._clean_clip = keep
        self.assertEqual(order[0], "job-1|EC1", order)


if __name__ == "__main__":
    unittest.main()
