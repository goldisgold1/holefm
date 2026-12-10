"""lights3-1202 (finish list Dec 2: C-LH01, C-LH02, H05-fix): lights that named the wrong reason, and wakes bots cannot act on.
  W1  WaveSpeed: the light reads the balance (core/provider_health.wavespeed, the one reader of the funds check). Under its floor =
      "warn" with payment=True (the 1080p upscale stops, finals post at their own size; topping up is the owner's act, nobody is
      woken); an unknown or stale reading is "unknown", never "ok"; errors with a good balance still count as before
  G1  Gemini: while the owner's pause file exists the light says "paused by the owner" (status off, payment False), not "credit out";
      its OpenRouter fallback says the same; without the pause file the old rules stand
  G2  the System Tracker's Gemini box (labels_health) says "paused by the owner" (yellow), not red "out of credit", while paused
  G3  the pause is read from the same file gemini_route.paused() reads (one switch, two readers that agree)
  H1  tracker red-card wakes (tracker_actions.wake_candidates): a red card whose cause is a paid service paused for payment
      (its text names the payment pause AND the outside-services register has a service down with payment=True) wakes no bot:
      not its owner bots, not the COS escalation, not the ladder rungs. Other red cards wake as before. No register = old rule
H1b the H05 cards of Dec 1 (Publisher on "Zernio accounts", Coder on "Outside services") would have woken nobody
Stubs and temp folders only: nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_lights3_1202
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for _p in (REPO / "clients", REPO / "core"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
TMP = Path(tempfile.mkdtemp(prefix="lights3_"))


def _load(name, rel, env=None):
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        spec = importlib.util.spec_from_file_location(name, REPO / rel)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


SW = _load("sw_l3", "core/sensors_watch.py")
ST = _load("st_l3", "core/system_tracker.py")
TA = _load("ta_l3", "core/tracker_actions.py", {"ST_STATE_DIR": str(TMP / "ta"), "ST_ROOT": str(TMP / "ta_root")})
GR = _load("gr_l3", "clients/gemini_route.py", {"GEMINI_ROUTE_STATE_DIR": str(TMP / "gr")})
os.environ.pop("GEMINI_PAUSED", None)
LIVE = (REPO / "state").resolve()
PAY_ERR = '{"error":true,"message":"Account paused: payment required","status":402}'


def now():
    return datetime.now(timezone.utc)


def ago(h):
    return (now() - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fresh_dir(name):
    d = TMP / f"{name}_{time.time_ns()}"
    d.mkdir(parents=True)
    return d


UNDER = {"state": "under_floor", "why": "WaveSpeed $0.04 is under its $0.25 floor (2026-12-01T21:30:41Z)",
         "evidence": {"balance_usd": 0.0414, "floor_usd": 0.25}}
ABOVE = {"state": "above_floor", "why": "WaveSpeed $12.50 is at or above its $0.25 floor (2026-12-01T21:30:41Z)",
         "evidence": {"balance_usd": 12.5, "floor_usd": 0.25}}
STALE = {"state": "unknown", "why": "the WaveSpeed reading is 95 min old", "evidence": {"balance_usd": 3.0, "floor_usd": 0.25}}


class W1WaveSpeed(unittest.TestCase):
    def test_w1_rules(self):
        st, detail, pay = SW.wavespeed_service(0, UNDER)
        self.assertEqual(("warn", True), (st, pay), detail)
        for word in ("$0.04", "$0.25", "1080p"):
            self.assertIn(word, detail)
        self.assertEqual(("ok", False), SW.wavespeed_service(0, ABOVE)[::2])
        self.assertIn("$12.50", SW.wavespeed_service(0, ABOVE)[1])
        self.assertEqual("unknown", SW.wavespeed_service(0, STALE)[0], "a stale balance is not known to be fine")
        self.assertEqual("unknown", SW.wavespeed_service(0, None)[0], "no reading is not 'ok'")
        self.assertEqual(("down", False), SW.wavespeed_service(3, ABOVE)[::2], "3 errors with money in the account = down (Coder)")
        self.assertEqual("warn", SW.wavespeed_service(1, ABOVE)[0])
        self.assertEqual(("warn", True), SW.wavespeed_service(4, UNDER)[::2], "errors while under the floor are the money stop")


class _Services(unittest.TestCase):
    def setUp(self):
        self.d = fresh_dir("sw")
        names = ("STATE", "HEALTH", "ZRUN", "REGISTER", "_http", "_http_body", "oneoff", "_gemini_inputs", "_apify_inputs",
                 "_wavespeed_inputs")
        self.saved = {k: getattr(SW, k, None) for k in names}
        SW.STATE, SW.HEALTH, SW.ZRUN, SW.REGISTER = self.d, self.d / "health.json", self.d / "zernio_reads_run.json", self.d / "reg.json"
        SW._http = lambda *a, **k: 200
        SW._http_body = lambda *a, **k: (404, b'{"error":"not_found"}')
        SW._gemini_inputs = lambda: (True, [])
        SW._apify_inputs = lambda: (False, {"apify_on": True}, {"rounds": []})
        SW._wavespeed_inputs = lambda: UNDER
        self.woken = []
        SW.oneoff = lambda key, *a, **k: self.woken.append(key) or True
        (self.d / "health.json").write_text(json.dumps({"checks": {"zernio_stale": []}}))
        (self.d / "zernio_reel_reads.json").write_text(json.dumps({"ig_a": {"p1": {"latest_at": ago(0.5)}}}))
        (self.d / "zernio_reads_run.json").write_text(json.dumps({"at": ago(0.1), "reels_rows": 9, "errors": [], "ok": True}))
        # the pause makes every call answer 402 "Gemini paused by the owner": the label store fills with 402 errors
        (self.d / "reel_labels.json").write_text(json.dumps({"labels": {
            "a": {"at": ago(10), "format": "talking"},
            "b": {"at": ago(1), "error": "RuntimeError: Gemini 402: Gemini paused by the owner (state/.gemini_paused): nothing was sent"}}}))
        self.assertNotEqual(SW.STATE.resolve(), LIVE)

    def tearDown(self):
        for k, v in self.saved.items():
            if v is not None:
                setattr(SW, k, v)


class W2WaveSpeedRow(_Services):
    def test_w2_row_reads_the_balance_and_wakes_nobody(self):
        prev = {"services": {"state": {"wavespeed": {"status": "warn", "down_since": None}}}}
        st = SW.services(now(), prev, False)["state"]
        self.assertEqual(("warn", True), (st["wavespeed"]["status"], st["wavespeed"]["payment"]), st["wavespeed"])
        self.assertIn("$0.04", st["wavespeed"]["detail"])
        self.assertIn("Vincent", st["wavespeed"].get("acts", ""))
        self.assertFalse([k for k in self.woken if "wavespeed" in k], self.woken)
        reg = json.loads((self.d / "reg.json").read_text())
        self.assertIn("Vincent", next(s for s in reg["services"] if s["id"] == "wavespeed")["acts"])

    def test_w2_tracker_box_shows_it(self):
        rows = {k: {"status": "ok", "detail": "fine", "down_min": 0, "name": k} for k in ("zernio", "stacked", "higgsfield", "holeai")}
        rows["wavespeed"] = {"status": "warn", "detail": SW.wavespeed_service(0, UNDER)[1], "down_min": 0, "payment": True,
                             "name": "WaveSpeed (1080p upscale, image fallback)"}
        d = fresh_dir("st")
        saved = ST.STATE
        ST.STATE = d
        try:
            (d / "sensors_watch.json").write_text(json.dumps({"at": ago(0.1), "services": {"state": rows}}))
            cx = ST.Ctx()
            cx.seen = set()
            r = ST.CHECKS["outside_services"](cx, {})
        finally:
            ST.STATE = saved
        self.assertEqual("yellow", r["status"], r)
        self.assertIn("$0.04", r["face"])


class G1GeminiPaused(_Services):
    def test_g1_pure_rule(self):
        labels = json.loads((self.d / "reel_labels.json").read_text())["labels"]
        st, detail, pay = SW.gemini_service(now(), labels, paused=True)
        self.assertEqual(("off", False), (st, pay), detail)
        self.assertIn("paused by the owner", detail)
        self.assertNotIn("credit", detail)
        real = {**labels, "c": {"at": ago(0.5), "error": "RuntimeError: Gemini 402: Your prepayment credits are depleted."}}
        self.assertEqual(("down", True), SW.gemini_service(now(), real)[::2], "no pause file: a real credit 402 is credit out")

    def test_g1_row_and_fallback_while_the_file_exists(self):
        (self.d / ".gemini_paused").write_text("Paused by Vincent (test)")
        st = SW.services(now(), {}, True)["state"]
        self.assertEqual(("off", False), (st["gemini"]["status"], st["gemini"]["payment"]), st["gemini"])
        self.assertIn("paused by the owner", st["gemini"]["detail"])
        self.assertEqual("off", st["gemini_fallback"]["status"], st["gemini_fallback"])
        self.assertIn("paused by the owner", st["gemini_fallback"]["detail"])

    def test_g1_no_file_old_rules(self):
        lab = json.loads((self.d / "reel_labels.json").read_text())
        lab["labels"]["c"] = {"at": ago(0.5), "error": "RuntimeError: Gemini 402: Your prepayment credits are depleted."}
        (self.d / "reel_labels.json").write_text(json.dumps(lab))
        st = SW.services(now(), {}, True)["state"]
        self.assertEqual(("down", True), (st["gemini"]["status"], st["gemini"]["payment"]))


class G2TrackerGeminiBox(unittest.TestCase):
    def setUp(self):
        self.d = fresh_dir("stg")
        self.saved = ST.STATE
        ST.STATE = self.d
        (self.d / "reel_labels.json").write_text(json.dumps({"labels": {
            "a": {"at": ago(1), "error": "RuntimeError: Gemini 402: Gemini paused by the owner (state/.gemini_paused): nothing was sent"},
            "b": {"at": ago(2), "error": "RuntimeError: Gemini 402: Your prepayment credits are depleted."}}}))
        (self.d / "sourcing.json").write_text(json.dumps({"handles": {}, "reels": {}}))

    def tearDown(self):
        ST.STATE = self.saved

    def run_box(self):
        cx = ST.Ctx()
        cx.seen = set()
        return ST.CHECKS["labels_health"](cx, {"window_h": 6})

    def test_g2_paused_is_not_credit_out(self):
        (self.d / ".gemini_paused").write_text("Paused by Vincent (test)")
        r = self.run_box()
        self.assertEqual("yellow", r["status"], r)
        self.assertIn("paused by the owner", r["face"])
        self.assertNotIn("out of credit", r["face"])

    def test_g2_no_pause_keeps_the_red(self):
        r = self.run_box()
        self.assertEqual("red", r["status"], r)
        self.assertIn("out of credit", r["face"])


class G3OneSwitch(unittest.TestCase):
    def test_g3_both_readers_agree_with_gemini_route(self):
        d = fresh_dir("g3")
        saved = (SW.STATE, ST.STATE, GR.PAUSE_FILE)
        SW.STATE, ST.STATE, GR.PAUSE_FILE = d, d, d / ".gemini_paused"
        try:
            self.assertEqual((False, False, False), (GR.paused(), SW._gemini_paused(), ST._gemini_paused()))
            (d / ".gemini_paused").write_text("x")
            self.assertEqual((True, True, True), (GR.paused(), SW._gemini_paused(), ST._gemini_paused()))
        finally:
            SW.STATE, ST.STATE, GR.PAUSE_FILE = saved


PAUSE_ERR = "RuntimeError: Gemini 402: Gemini paused by the owner (state/.gemini_paused): nothing was sent"


class G4AfterThePause(unittest.TestCase):
    """Dec 1 22:0x UTC: the owner lifted the pause; the 402 answers written DURING it ("Gemini paused by the owner") still sat in the
    window and both lights went back to "credit out" while Gemini answered fine. A pause refusal is not an answer and never credit
    out, with or without the pause file."""
    LABELS = {"ok_before": {"at": None, "format": "talking"}, "p1": {"at": None, "error": PAUSE_ERR},
              "p2": {"at": None, "error": PAUSE_ERR}}

    def labels(self):
        lab = json.loads(json.dumps(self.LABELS))
        lab["ok_before"]["at"], lab["p1"]["at"], lab["p2"]["at"] = ago(10), ago(2), ago(1)
        return lab

    def test_g4_sensors_pause_refusals_are_not_credit_out(self):
        st, detail, pay = SW.gemini_service(now(), self.labels())
        self.assertEqual(("ok", False), (st, pay), detail)
        self.assertNotIn("credit", detail)
        real = {**self.labels(), "c": {"at": ago(0.5), "error": "RuntimeError: Gemini 402: Your prepayment credits are depleted."}}
        self.assertEqual(("down", True), SW.gemini_service(now(), real)[::2], "a real credit refusal still counts")

    def test_g4_tracker_box_pause_refusals_are_not_credit_out(self):
        d = fresh_dir("stg4")
        saved = ST.STATE
        ST.STATE = d
        try:
            (d / "reel_labels.json").write_text(json.dumps({"labels": self.labels()}))
            (d / "sourcing.json").write_text(json.dumps({"handles": {}, "reels": {}}))
            cx = ST.Ctx()
            cx.seen = set()
            r = ST.CHECKS["labels_health"](cx, {"window_h": 6})
        finally:
            ST.STATE = saved
        self.assertNotEqual("red", r["status"], r)
        self.assertNotIn("out of credit", r["face"])


# ------------------------------------------------------------------------------------------------ H1 tracker wakes
class H1TrackerWakes(unittest.TestCase):
    def setUp(self):
        self.s = TMP / "ta"
        self.s.mkdir(parents=True, exist_ok=True)
        self.assertNotEqual(TA.STATE.resolve(), LIVE)
        (self.s / "system_tracker_config.json").write_text(json.dumps({"actions": {"wakes": "live"},
                                                                         "boxes": {"outside_services": {"class": "instrument"}}}))
        n = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.n = n
        red = {"state": "open", "last_red_at": n, "acks": [], "role": "cause", "explains": 1}
        cards = {
            # the Dec 1 cards (H05): Publisher woken on Zernio accounts, Coder on Outside services
            "zernio": {**red, "check": "zernio", "label": "Zernio accounts", "owner": "Publisher", "bots": ["publisher"],
                       "face": "Zernio account paused for payment: Account paused: payment required (402); last good read 22 h ago",
                       "opened_at": ago(30), "since": ago(30), "escalation": "cos", "red_h": 30},
            "outside_services": {**red, "check": "outside_services", "label": "Outside services", "owner": "Coder", "bots": ["coder"],
                                 "face": "down: Zernio (posting + Reel reads) 510 min (payment) (last read run failed: Account paused)",
                                 "opened_at": ago(80), "since": ago(80)},
            "scraper": {**red, "check": "scraper", "label": "Scraper", "owner": "Coder", "bots": ["coder"],
                        "face": "27 of 62 creators scraped in 72 h (44%)", "opened_at": ago(1), "since": ago(1)},
        }
        (self.s / "system_tracker_actions.json").write_text(json.dumps({"v": 1, "cards": cards, "wakes": [], "acks": []}))

    def register(self, zernio_payment=True, age_h=0.1):
        (self.s / "outside_services.json").write_text(json.dumps({"at": ago(age_h), "services": [
            {"id": "zernio", "status": "down" if zernio_payment else "ok", "payment": zernio_payment},
            {"id": "stacked", "status": "ok", "payment": False}]}))

    def keys(self):
        return sorted(x["key"].split(":")[1] + ":" + x["bot"] for x in TA.wake_candidates())

    def test_h1_payment_cards_wake_no_bot_others_still_do(self):
        self.register(True)
        ks = self.keys()
        self.assertEqual(["scraper:coder"], ks, ks)

    def test_h1_without_a_payment_pause_on_record_the_old_rule_stands(self):
        self.register(False)
        ks = self.keys()
        self.assertIn("zernio:publisher", ks)
        self.assertIn("outside_services:coder", ks)
        self.assertIn("zernio:chief", ks, "the COS escalation is kept when no paid service is paused")

    def test_h1_no_register_old_rule(self):
        p = self.s / "outside_services.json"
        if p.exists():
            p.unlink()
        self.assertIn("zernio:publisher", self.keys())

    def test_h1_stale_register_old_rule(self):
        self.register(True, age_h=5)
        self.assertIn("zernio:publisher", self.keys(), "an old register is not a reading")


if __name__ == "__main__":
    unittest.main()
