"""fixes2-1130 item 3: (a) the source-pack compare never downloads a card output that is not a video, and the same card + output +
cause `repeat_fail_n` times in a row (default 3) is held: no more tries until the output changes; the doctor shows it (repeat_fail).
(b) an "unverified" pre-render check is not a pass: switch prerender_unverified_holds OFF (default) = the row goes on, marked
prerender_would_hold and counted (prerender_would_hold); ON = held like a fail until a person's override. Stubs, temp store only.
Run: .venv/bin/python -m unittest tests.test_fixes2_repeat_fail_1130"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="fx2rep-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["HF_STATE_DIR"] = str(TMP / "hf")
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))
import doctor as DR  # noqa: E402

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
PAGE = "https://ai.example.test/bridge/jobs/job-20261128-x-rv1"
VIDEO = "https://ai.example.test/bridge/files/k/EC1-x.mp4"


def load_sp():
    spec = importlib.util.spec_from_file_location("sp_fx2", str(CORE / "source_pack.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.STORE, m.LOCK, m.PACKS = TMP / "sp.json", TMP / ".sp.lock", TMP / "packs"
    return m


class CompareRepeat(unittest.TestCase):
    def setUp(self):
        self.S = load_sp()
        self.S.STORE.unlink(missing_ok=True)
        self.saved = {k: sys.modules.get(k) for k in ("higgsfield_step", "prepub_transcript", "reel_post")}
        self.downloads, self.compares = [], []
        hs = types.ModuleType("higgsfield_step")
        hs._ro = lambda: types.SimpleNamespace(find_media=lambda c: None)
        self.cands = []
        pt = types.ModuleType("prepub_transcript")
        pt.candidates = lambda: self.cands
        pt.source_file = lambda i: "/s.mp4"
        rp = types.ModuleType("reel_post")
        rp._local_file = lambda o: (self.downloads.append(o) or ("/r.mp4", False))
        sys.modules.update(higgsfield_step=hs, prepub_transcript=pt, reel_post=rp)
        self.S._wanted_codes = lambda: []

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        Path(os.environ["FACTORY_SETTINGS"]).unlink(missing_ok=True)

    def run_s(self):
        return self.S.run(log=lambda m: None, clock=lambda: 0.0)

    def store(self):
        return json.loads(self.S.STORE.read_text()) if self.S.STORE.exists() else {}

    def test_a_page_output_is_never_downloaded_and_is_held_after_three_runs(self):
        self.cands = [{"rv_id": "EC1-RV1", "ec_id": "EC1", "output": PAGE, "source_id": "s"}]
        self.S.compare_for_model = lambda c, a, b, o: self.compares.append(1) or {"worst_face": 0.1}
        for _ in range(3):
            self.run_s()
        self.assertEqual(self.downloads, [])                                    # the page was never fetched as a video
        row = self.store()["compare_fails"]["EC1|EC1-RV1"]
        self.assertEqual((row["count"], row["held"]), (3, True))
        self.assertIn("not a video file", row["cause"])
        r = self.run_s()
        self.assertEqual((r["held"], r["errors"]), (1, 0))                      # held: no 4th try
        self.assertEqual(self.store()["compare_fails"]["EC1|EC1-RV1"]["count"], 3)

    def test_the_same_error_three_times_holds_and_a_new_output_is_tried_again(self):
        self.cands = [{"rv_id": "EC1-RV1", "ec_id": "EC1", "output": VIDEO, "source_id": "s"}]
        n = [0]

        def boom(c, a, b, o):
            n[0] += 1
            raise RuntimeError(f"ffmpeg could not open /root/mkt-tmp/tmp{n[0]}abc.mp4")
        self.S.compare_for_model = boom
        for _ in range(4):
            self.run_s()
        self.assertEqual(n[0], 3)                                                # held after 3 identical failures
        self.cands = [{"rv_id": "EC1-RV1", "ec_id": "EC1", "output": VIDEO.replace("x.mp4", "y.mp4"), "source_id": "s"}]
        self.S.compare_for_model = lambda c, a, b, o: {"worst_face": 0.2}
        r = self.run_s()
        self.assertEqual(r["compares"], 1)                                       # a new output is tried and clears the count
        self.assertNotIn("EC1|EC1-RV1", self.store().get("compare_fails", {}))

    def test_n_is_the_setting(self):
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"repeat_fail_n": 5}))
        self.cands = [{"rv_id": "EC1-RV1", "ec_id": "EC1", "output": PAGE, "source_id": "s"}]
        for _ in range(4):
            self.run_s()
        self.assertFalse(self.store()["compare_fails"]["EC1|EC1-RV1"]["held"])
        self.run_s()
        self.assertTrue(self.store()["compare_fails"]["EC1|EC1-RV1"]["held"])

    def test_different_failures_do_not_add_up(self):
        s = {}
        self.S.note_compare_fail(s, "k", "o", "cause A", 3)
        self.S.note_compare_fail(s, "k", "o", "cause B", 3)
        self.assertEqual(s["compare_fails"]["k"]["count"], 1)
        self.assertEqual(self.S.fail_cause("x /root/mkt-tmp/tmpab_12.mp4 y"), self.S.fail_cause("x /root/mkt-tmp/tmpzz9.mp4 y"))
        self.assertEqual(self.S.fail_cause("[mov @ 0x55dfcb8d0ec0] moov"), self.S.fail_cause("[mov @ 0x6108c817aec0] moov"))


class DoctorLights(unittest.TestCase):
    def test_held_compares_are_one_cause(self):
        sp = {"compare_fails": {"EC1|EC1-RV1": {"held": True, "cause": "not a video file"}, "EC2|EC2-RV1": {"held": False}}}
        cs = DR.repeat_fail_causes(sp)
        self.assertEqual((cs[0]["id"], cs[0]["n"], cs[0]["refs"]), ("repeat_fail", 1, ["EC1"]))
        self.assertEqual(DR.repeat_fail_causes({}), [])

    def test_would_hold_rows_in_7_days_are_counted(self):
        at = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hf = {"records": {"a": {"prerender_would_hold": {"at": at(5)}}, "b": {"prerender_would_hold": {"at": at(200)}}, "c": {}}}
        cs = DR.would_hold_causes(hf, NOW)
        self.assertEqual((cs[0]["id"], cs[0]["n"], cs[0]["refs"]), ("prerender_would_hold", 1, ["a"]))


class PrerenderUnverified(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (TMP / "hf").mkdir(exist_ok=True)
        for k in ("higgsfield_step", "prepub_transcript", "reel_post"):
            if isinstance(sys.modules.get(k), types.ModuleType) and not getattr(sys.modules[k], "__file__", None):
                sys.modules.pop(k)
        import higgsfield_step as HS
        import prerender_check as PC
        cls.HS, cls.PC = HS, PC
        cls.keep = (PC.audit_inputs, PC.lookup, PC.override_for)
        PC.audit_inputs = lambda au: ("/x/first.png", "/x/src.jpg", "keep")
        PC.lookup = lambda *a: {"verdict": "unverified", "failed": [], "unverified": ["setting: no background left once masked (0%)"],
                                "mode": "keep", "face": {"distance": 0.3}, "setting": None}
        cls.override = None
        PC.override_for = lambda *a: cls.override

    @classmethod
    def tearDownClass(cls):
        cls.PC.audit_inputs, cls.PC.lookup, cls.PC.override_for = cls.keep

    def tearDown(self):
        Path(os.environ["FACTORY_SETTINGS"]).unlink(missing_ok=True)
        type(self).override = None

    def gate(self):
        rec = {"key": "job-1|EC1", "ec_id": "EC1"}
        return self.HS._prerender_gate(rec, {"id": "au"}, {}), rec

    def test_off_goes_on_but_is_marked_and_not_a_pass(self):
        closed, rec = self.gate()
        self.assertFalse(closed)
        self.assertEqual(rec["prerender"]["verdict"], "unverified")
        self.assertIn("setting: no background", rec["prerender_would_hold"]["why"][0])

    def test_on_no_longer_holds_it(self):
        # blocks-1202 (Vincent Dec 2, "implement and go pull why"): a check that could not measure never stops a row, switch or not;
        # it is recorded as not measured (jobs ...113098ce32 and ...f7afebd17e were blocked by this hold on Nov 30 / Dec 1).
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"prerender_unverified_holds": True}))
        closed, rec = self.gate()
        self.assertFalse(closed)
        self.assertNotEqual(rec.get("status"), "awaiting_prerender_check")
        self.assertIn("setting: no background", rec["prerender_not_measured"]["why"][0])

    def test_on_a_persons_override_lets_it_through(self):
        Path(os.environ["FACTORY_SETTINGS"]).write_text(json.dumps({"prerender_unverified_holds": True}))
        type(self).override = {"by": "Vincent", "words": "close-up, face checked by eye"}
        closed, rec = self.gate()
        self.assertFalse(closed)
        self.assertEqual(rec["prerender_override"]["by"], "Vincent")


if __name__ == "__main__":
    unittest.main()
