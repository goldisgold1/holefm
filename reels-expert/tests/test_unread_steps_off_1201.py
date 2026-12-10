"""fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 4: "ok"): the four nightly market outputs nobody reads (trend radar, look trait weights,
pre-flight score, US check) stop running. The code stays; one switch brings them back: state/upstream.json switches.market_unread_steps
(absent = off). Readers checked Dec 1 (core/, dashboard/, the HUD feeds, /opt/hole-mcp, /opt/holeai code, weekday, hole-goals-mcp): none.
 U1 switch absent: the nightly market run skips radar, traits and pre-flight, says so, and still runs every read step
 U2 switch on: all steps run as before
 U3 switch absent: the nightly look run skips the US check and still builds the look map
 U4 switch on: the US check runs as before
Temp dirs and stubs only, never live state.
Usage: .venv/bin/python -m unittest tests.test_unread_steps_off_1201"""
import json
import os
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="unread1201-"))
(TMP / "up").mkdir()
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
os.environ["UPBANK_STATE_DIR"] = str(TMP / "up")
CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))
import upstream_switches as US  # noqa: E402
import fingerprints as FP  # noqa: E402

STEPS = ("market_space", "market_scores", "desire_map", "group_namer", "our_proof", "conquest", "trait_weights", "trend_radar",
         "preflight", "looks", "us_check")
CALLED: list = []


def switch(on):
    p = TMP / "up" / "upstream.json"
    p.write_text(json.dumps({"switches": {"market_unread_steps": True}} if on else {"switches": {}}))
    US.forget()


def stub():
    def mk(name, attr, val):
        m = sys.modules.get(name) if isinstance(sys.modules.get(name), types.ModuleType) and getattr(sys.modules.get(name), "_stub", 0) \
            else types.ModuleType(name)
        m._stub = 1

        def fn(*a, **k):
            CALLED.append(name)
            return val
        setattr(m, attr, fn)
        sys.modules[name] = m
    mk("market_space", "build", {"groups": {}})
    sys.modules["market_space"].draft_names = lambda *a, **k: 0
    mk("market_scores", "build", {"reel": {}})
    mk("desire_map", "build", {"desires": []})
    mk("group_namer", "run", {"named": 0})
    mk("our_proof", "build", {"models": []})
    mk("conquest", "build", {"verdicts": 0})
    mk("trait_weights", "build", {"groups": {}})
    mk("trend_radar", "build", {"moves": []})
    mk("preflight", "train", {"auc": 0.7})
    mk("looks", "run", {"read": 0})
    mk("us_check", "run", {"done": 0})


class Nightly(unittest.TestCase):
    def setUp(self):
        self._saved = {k: sys.modules.get(k) for k in STEPS}
        self._run, self._cand = FP.run, FP.run_candidates
        FP.run = lambda n=600: {"embedded": 0}
        FP.run_candidates = lambda n=60: {"scored": 0}
        CALLED.clear()
        stub()

    def tearDown(self):
        FP.run, FP.run_candidates = self._run, self._cand
        for k, v in self._saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        switch(False)

    def test_u1_switch_absent_skips_the_unread_steps(self):
        switch(False)
        out = FP.nightly()
        for name in ("trait_weights", "trend_radar", "preflight"):
            self.assertNotIn(name, CALLED)
        for name in ("market_scores", "desire_map", "our_proof", "conquest"):
            self.assertIn(name, CALLED)
        self.assertEqual(sorted(out.get("off") or []), ["preflight", "radar", "traits"], out)
        self.assertFalse([k for k in out if k.endswith("_error")], out)

    def test_u2_switch_on_runs_every_step(self):
        switch(True)
        out = FP.nightly()
        for name in ("trait_weights", "trend_radar", "preflight"):
            self.assertIn(name, CALLED)
        self.assertNotIn("off", out)

    def run_looks(self):
        g = runpy.run_path(str(CORE / "looks_nightly.py"), run_name="looks_nightly_test")
        return g.get("r")

    def test_u3_switch_absent_skips_the_us_check(self):
        switch(False)
        r = self.run_looks()
        self.assertIn("looks", CALLED)
        self.assertIn("market_space", CALLED)
        self.assertNotIn("us_check", CALLED)
        self.assertEqual(r.get("off"), ["us_check"], r)

    def test_u4_switch_on_runs_the_us_check(self):
        switch(True)
        r = self.run_looks()
        self.assertIn("us_check", CALLED)
        self.assertIn("us_check", r)


if __name__ == "__main__":
    unittest.main()
