"""ap1128 Task 4.1: core/model_road.py, a recorded copy of each model's place on the road (pmf_ladder.flow_state is the judge).
 R1 the step is flow_state's: the ladder's own flow, else pmf_ladder.flow_state on its steps + fit; never computed here
 R2 `since` stays put while the step is unchanged, moves to now when it changes; a first record says "first seen"
 R3 the gate date stays None with a reason unless sample and wait are on record; never invented
 R4 waits_on is one of data, accounts, Vincent, nothing
 R5 a failed or empty ladder read never overwrites the last good file; writes are atomic; a half-written file = no history
 R6 measured numbers never land in the copy
All paths are temp; the ladder is a stub (no live read). AP1128_CORE (optional) puts a copy of core first (red proofs)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (os.environ.get("AP1128_CORE"), str(ROOT / "core")) if p]
import model_road as MR  # noqa: E402
import pmf_ladder as PL  # noqa: E402
import test_meta as TM  # noqa: E402

T0 = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)


def step(key, state, sub="", ask=None, value=""):
    return {"key": key, "state": state, "sub": sub, "ask": ask, "value": value}


def lad(mid, steps, flow=None, status="live", nxt="Let the first 9-Reel window mature", ask=None, fit=None):
    d = {"id": mid, "name": {"M1": "Scarlett", "M2": "Vivian"}.get(mid, mid), "status": status, "steps": steps, "next": nxt, "ask": ask, "fit": fit}
    if flow is not None:
        d["flow"] = flow
    return d


PROD = [step("craft", "done"), step("accounts", "done"), step("qualify", "done"), step("stage_a", "done"),
        step("production", "active", "US 41% · visits 1.2%", value="3 of 9 mature"), step("position", "todo"),
        step("money", "todo"), step("keep", "todo")]
DRAFT = [step("craft", "active", "next: Persona", value="3 of 6"), step("accounts", "todo"), step("qualify", "todo"),
         step("stage_a", "todo"), step("production", "todo"), step("position", "todo"), step("money", "todo"), step("keep", "todo")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.clock = [T0]
        self.lads = [lad("M1", PROD), lad("M2", DRAFT, nxt="Open the studio: Persona")]
        self.ps = [mock.patch.object(MR, "STATE", self.state), mock.patch.object(TM, "STATE", self.state),
                   mock.patch.object(MR, "_now", lambda: self.clock[0]), mock.patch.object(MR, "_ladders", lambda: self.lads)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        self.tmp.cleanup()

    def file(self):
        return json.loads((self.state / "model_road.json").read_text(encoding="utf-8"))


class R1Judge(Base):
    def test_step_from_flow_state(self):
        rows = MR.build()["models"]
        want1, want2 = PL.flow_state(PROD, None), PL.flow_state(DRAFT, None)
        self.assertEqual((rows["M1"]["step"], rows["M1"]["ladder_step"], rows["M1"]["strip"]), (want1["node"], want1["ladder"], want1["strip"]))
        self.assertEqual((rows["M1"]["step"], rows["M1"]["step_name"]), ("main_posting", "Main posting"))
        self.assertEqual((rows["M2"]["step"], rows["M2"]["ladder_step"]), (want2["node"], "craft"))

    def test_ladder_flow_wins(self):
        self.lads[0]["flow"] = {"node": "reel_persona", "strip": "pos", "ladder": "position"}
        self.assertEqual(MR.build()["models"]["M1"]["step"], "reel_persona")

    def test_calls_flow_state(self):
        with mock.patch.object(PL, "flow_state", return_value={"node": "desire", "strip": "desire", "ladder": "money"}) as f:
            rows = MR.build()["models"]
        self.assertEqual(f.call_count, 2)
        self.assertEqual(rows["M1"]["step"], "desire")


class R2Since(Base):
    def test_since_stable_then_moves(self):
        MR.write()
        r = self.file()["models"]["M1"]
        self.assertEqual((r["since"], r["since_is"]), ("2026-11-20T08:00:00Z", "first seen"))
        self.clock[0] = T0 + timedelta(days=3)
        MR.write()
        r = self.file()["models"]["M1"]
        self.assertEqual((r["since"], r["since_is"], r["days_on_step"]), ("2026-11-20T08:00:00Z", "first seen", 3.0))
        self.clock[0] = T0 + timedelta(days=4)
        self.lads[0] = lad("M1", PROD, flow={"node": "reel_persona", "strip": "pos", "ladder": "position"})
        MR.write()
        r = self.file()["models"]["M1"]
        self.assertEqual((r["step"], r["since"], r["since_is"], r["days_on_step"]), ("reel_persona", "2026-11-24T08:00:00Z", "entered", 0.0))
        self.clock[0] = T0 + timedelta(days=6)
        MR.write()
        self.assertEqual((self.file()["models"]["M1"]["since"], self.file()["models"]["M1"]["since_is"]), ("2026-11-24T08:00:00Z", "entered"))

    def test_twice_same(self):
        MR.write()
        a = self.file()
        MR.write()
        self.assertEqual(self.file(), a)


class R3Gate(Base):
    def test_gate_none_with_reason(self):
        g = MR.build()["models"]["M1"]["gate"]
        self.assertIsNone(g["date"])
        self.assertIn("not on record", g["why"])

    def test_gate_none_even_with_sample_and_wait(self):
        TM.stamp("camp_0028", model="M1", sample=6, wait_h=48, by="test")
        g = MR.build()["models"]["M1"]["gate"]
        self.assertIsNone(g["date"])
        self.assertIn("not linked", g["why"])


class R4Waits(Base):
    def test_waits(self):
        rows = MR.build()["models"]
        self.assertEqual((rows["M1"]["waits_on"], rows["M2"]["waits_on"]), ("data", "Vincent"))
        cases = [
            (lad("M3", [step("craft", "done"), step("accounts", "active", "2 in setup")], nxt="Finish account setup"), "accounts"),
            (lad("M3", [step("craft", "done"), step("accounts", "done"), step("qualify", "ask", ask={"kind": "qual", "label": "Pick her qualification cluster"})]), "Vincent"),
            (lad("M3", PROD[:5] + [step("position", "ask", ask={"kind": "pos", "label": "Draft POS-02 on the market maps"})]), "Vincent"),
            (lad("M3", PROD, status="retired"), "nothing"),
            (lad("M3", PROD, flow={"node": "fit", "strip": "money", "ladder": "keep"}), "nothing"),
            (lad("M3", PROD, flow={"node": "pays", "strip": "money", "ladder": "money"}) | {"steps": PROD[:6] + [step("money", "active", "money line not set: fans / revenue / days")]}, "Vincent"),
        ]
        for lv, want in cases:
            self.lads[:] = [lv]
            got = MR.build()["models"]["M3"]
            self.assertIn(got["waits_on"], MR.WAITS)
            self.assertEqual(got["waits_on"], want, (lv["steps"][-1], got))


class R5Failures(Base):
    def test_failed_read_keeps_last_file(self):
        MR.write()
        before = (self.state / "model_road.json").read_bytes()

        def boom():
            raise RuntimeError("down")
        with mock.patch.object(MR, "_ladders", boom):
            r = MR.write()
        self.assertFalse(r["ok"])
        self.lads[:] = []
        self.assertFalse(MR.write()["ok"])
        self.assertEqual((self.state / "model_road.json").read_bytes(), before)

    def test_half_written_is_no_history(self):
        (self.state / "model_road.json").write_text('{"models": {"M1": {"step": "main_posting", "since": "2026-')
        MR.write()
        self.assertEqual(self.file()["models"]["M1"]["since"], "2026-11-20T08:00:00Z")
        self.assertEqual(sorted(p.name for p in self.state.iterdir() if p.name.startswith(("model_road", ".model_road"))), ["model_road.json"])


class R6NoNumbers(Base):
    def test_no_measured_numbers(self):
        self.lads[0]["next"] = "visits 1.2% (target 2.5%)"
        MR.write()
        text = json.dumps(self.file()["models"])
        for bad in ("1.2%", "41%", "3 of 9", "2.5"):
            self.assertNotIn(bad, text)
        self.assertEqual(self.file()["models"]["M1"]["why"], "the next read")

    def test_rule_words_kept(self):
        self.assertEqual(MR.build()["models"]["M1"]["why"], "Let the first 9-Reel window mature")


if __name__ == "__main__":
    unittest.main()
