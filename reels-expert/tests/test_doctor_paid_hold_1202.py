"""H05-fix, doctor part (STAGED with patch_doctor_h05.py; runs against the doctor.py beside it).
  D1 while Zernio is paused for payment (fresh register, payment=True) the doctor's posting causes (parked:publisher,
     loop_content) wake no bot and are marked held_for_payment; other bots' causes still wake
  D2 no pause on record (or an old register) = the old rule: the Publisher is woken
  D3 the paid-service cause itself stays Vincent's (no bot wake), as before
Run: .venv/bin/python -m unittest tests.test_doctor_paid_hold_1202
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
TMP = Path(tempfile.mkdtemp(prefix="doc-h05-"))
_saved = os.environ.get("DOCTOR_STATE_DIR")
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
try:
    spec = importlib.util.spec_from_file_location("dr_h05", REPO / "core" / "doctor.py")
    DR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(DR)
finally:
    if _saved is None:
        os.environ.pop("DOCTOR_STATE_DIR", None)
    else:
        os.environ["DOCTOR_STATE_DIR"] = _saved
NOW = datetime(2026, 12, 1, 18, 25, tzinfo=timezone.utc)


def reg(pay=True, age_h=0.2):
    return {"at": (NOW - timedelta(hours=age_h)).isoformat(), "services": [
        {"id": "zernio", "status": "down" if pay else "ok", "payment": pay}, {"id": "stacked", "status": "ok", "payment": False}]}


def causes():
    items = [{"source": "ask", "ref": "C2-PROD-EC26-RV1", "bot": "publisher", "age_h": 9, "text": "queued, waiting", "model": "M1"},
             {"source": "ask", "ref": "x", "bot": "strategist", "age_h": 9, "text": "needs sources", "model": "M1"},
             {"source": "ask", "ref": "y", "bot": "publisher", "age_h": 9,
              "text": "Nothing posted. Zernio is paused for payment (HTTP 402)", "model": "M1"}]
    return DR.group(items, NOW) + DR.loop_causes({"content": 40})


def run(probe):
    woken = []
    fns = {"wake": lambda key, bot, ref, note: woken.append((key.split("-M1")[0], bot)) or True,
           "card": lambda *a: True, "now": NOW}
    cs = causes()
    DR.route(cs, probe, {}, fns)
    return woken, cs


class PaidHold(unittest.TestCase):
    def test_d1_posting_causes_wake_no_bot_while_zernio_is_paused(self):
        pr = {"paid_ok": False, "paid_paused": DR.paid_paused(reg(True), NOW)}
        self.assertEqual(["zernio"], pr["paid_paused"])
        woken, cs = run(pr)
        self.assertFalse([w for w in woken if w[1] == "publisher"], woken)
        self.assertIn(("doctor-parked:strategist", "strategist"), woken)
        held = {c["id"] for c in cs if c.get("held_for_payment")}
        self.assertEqual({"parked:publisher", "loop_content"}, held)

    def test_d2_no_pause_old_rule(self):
        for r in (reg(False), reg(True, age_h=3), None):
            woken, _ = run({"paid_ok": True, "paid_paused": DR.paid_paused(r, NOW)})
            self.assertIn(("doctor-parked:publisher", "publisher"), woken, r)
            self.assertIn(("doctor-loop_content", "publisher"), woken, r)

    def test_d3_paid_service_cause_stays_vincents(self):
        woken, cs = run({"paid_ok": False, "paid_paused": ["zernio"]})
        ps = [c for c in cs if c["id"] == "paid_service"]
        self.assertTrue(ps and ps[0]["owner"] == "Vincent", ps)
        self.assertFalse([w for w in woken if "paid_service" in w[0]], woken)


if __name__ == "__main__":
    unittest.main()
