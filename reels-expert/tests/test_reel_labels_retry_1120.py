"""labels-retry-1120 (Vincent Nov 20 "Yes, do both"): 955 of the 957 failed Reel sorts were Gemini out of credit (Nov 13-17). The
3-try limit then locked them out for good, so 72 Reels with a live link sat unsorted while the sorter was idle.
Rule: a failure caused by the provider being down or out of credit never uses up the tries of a Reel; its own failures still do.
During such an outage one refusal ends the run (no download + speech-to-text for Reels that will be refused too).
Run: python3 -m unittest tests/test_reel_labels_retry_1120.py"""
import json, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import reel_labels as RL  # noqa: E402

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
E402 = "RuntimeError: Gemini 402: Your prepayment credits are depleted. Please go to AI Studio"
E503 = "RuntimeError: Gemini 503: The service is currently unavailable."
EJSON = "JSONDecodeError: Expecting value: line 1 column 1 (char 0)"
S = {"label_max_age_days": 60, "label_spend_cap_usd_day": 1.0, "label_max_per_day": 300, "label_max_per_run": 6}


def reel(link=True, posted_h=24):
    return {"creator": "a", "posted_at": iso(posted_h),
            "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() + (7200 if link else -60)}}


def src(**reels):
    return {"handles": {"a": {}}, "reels": reels}


class Todo(unittest.TestCase):
    def setUp(self):
        self._aq = RL._analyst_codes
        RL._analyst_codes = lambda: set()

    def tearDown(self):
        RL._analyst_codes = self._aq

    def codes(self, labels, **reels):
        return [c for c, _ in RL.todo(src(**reels), {"labels": labels}, S, NOW)]

    def test_out_of_credit_failure_at_three_tries_is_sorted_again(self):
        self.assertEqual(self.codes({"r1": {"error": E402, "tries": 3, "at": iso(72)}}, r1=reel()), ["r1"])

    def test_provider_down_failure_is_sorted_again_too(self):
        self.assertEqual(self.codes({"r1": {"error": E503, "tries": 9, "at": iso(72)}}, r1=reel()), ["r1"])

    def test_own_failure_at_three_tries_stays_out(self):
        self.assertEqual(self.codes({"r1": {"error": EJSON, "tries": 3, "at": iso(72)}}, r1=reel()), [])

    def test_out_of_credit_failure_still_waits_six_hours(self):
        self.assertEqual(self.codes({"r1": {"error": E402, "tries": 3, "at": iso(2)}}, r1=reel()), [])

    def test_out_of_credit_failure_with_an_expired_link_waits_for_a_fresh_link(self):
        self.assertEqual(self.codes({"r1": {"error": E402, "tries": 3, "at": iso(72)}}, r1=reel(link=False)), [])

    def test_never_sorted_reels_come_before_the_retries(self):
        got = self.codes({"old": {"error": E402, "tries": 3, "at": iso(72)}}, old=reel(posted_h=2), new=reel(posted_h=30))
        self.assertEqual(got, ["new", "old"])


class Run(unittest.TestCase):
    """tick() against a temp state folder; the label call is a stub."""

    KEEP = ("STATE", "STORE", "LOCK", "RUN_LOCK", "label_one", "vocab", "_analyst_codes", "log_cost", "_save", "_now")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.keep = {k: getattr(RL, k) for k in self.KEEP}
        RL.STATE, RL.STORE = self.tmp, self.tmp / "reel_labels.json"
        RL.LOCK, RL.RUN_LOCK = self.tmp / ".l", self.tmp / ".r"
        RL.vocab, RL._analyst_codes, RL.log_cost, RL._now = (lambda: {}), (lambda: set()), (lambda d, now=None: None), (lambda: NOW)
        RL._save = lambda d: RL.STORE.write_text(json.dumps(d))
        (self.tmp / "sourcing.json").write_text(json.dumps(src(**{f"r{i}": reel(posted_h=10 + i) for i in range(4)})))
        self.mt = sys.modules.get("market_trends")
        sys.modules["market_trends"] = types.SimpleNamespace(settings=lambda: dict(S))
        self.calls = []

    def tearDown(self):
        for k, v in self.keep.items():
            setattr(RL, k, v)
        if self.mt is not None:
            sys.modules["market_trends"] = self.mt
        else:
            sys.modules.pop("market_trends", None)

    def fail_with(self, msg):
        def one(code, r, s, v, tmp_root=None):
            self.calls.append(code)
            raise RuntimeError(msg)
        RL.label_one = one

    def test_one_out_of_credit_refusal_ends_the_run(self):
        self.fail_with("Gemini 402: Your prepayment credits are depleted.")
        out = RL.tick(log=lambda *_: None, now=NOW, follow_up=False)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("out of credit or down", out["skipped"])

    def test_own_failure_does_not_end_the_run(self):
        self.fail_with("could not read the video")
        out = RL.tick(log=lambda *_: None, now=NOW, follow_up=False)
        self.assertEqual(len(self.calls), 4)
        self.assertIsNone(out["skipped"])


if __name__ == "__main__":
    unittest.main()
