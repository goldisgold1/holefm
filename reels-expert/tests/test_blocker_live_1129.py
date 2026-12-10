"""ap1129 CARHOOKS: a blocker card whose condition the live records disprove is not shown and is counted "stale" with its evidence;
unknown = shown. Read side only: no record is changed. Fixture = read-only copies of the 6 real blocker records (state/problems.json,
Nov 29) on a temp state dir; the provider records are synthetic temp files.
  sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_blocker_live_1129"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import inbox as IB  # noqa: E402
import needs_you as NY  # noqa: E402
import provider_health as PH  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "carhooks1129_blockers.json"
HF = ["PB-B3CE55D47F", "PB-AC527B4D05"]
WS, DRIVE, GEM, GOOG = "PB-2F44FC62B6", "PB-2624A885DB", "PB-BD6C2FC00D", "PB-E2E90F109F"
ALL = HF + [WS, DRIVE, GEM, GOOG]
NOW = datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(FIX.read_text(encoding="utf-8"))["problems"]
        cls.tmp = Path(tempfile.mkdtemp(prefix="carhooks-ib-"))
        cls.ph = Path(tempfile.mkdtemp(prefix="carhooks-ph-"))
        cls.drv = Path(tempfile.mkdtemp(prefix="carhooks-drv-"))
        (cls.tmp / "problems.json").write_text(json.dumps({"problems": cls.rows}), encoding="utf-8")
        cls._state = IB.STATE
        IB.STATE = cls.tmp
        os.environ["PROVIDER_HEALTH_STATE_DIR"] = str(cls.ph)
        os.environ["PROVIDER_HEALTH_DRIVE_DIR"] = str(cls.drv)

    @classmethod
    def tearDownClass(cls):
        IB.STATE = cls._state
        for d in (cls.tmp, cls.ph, cls.drv):
            shutil.rmtree(d, ignore_errors=True)

    def setUp(self):
        for d in (self.ph, self.drv):
            for f in d.iterdir():
                f.unlink()
        PH._cache.clear()

    # ---- synthetic provider records
    def hf(self, rows, age_s=30):
        p = self.ph / "higgsfield_ledger_mirror.jsonl"
        p.write_text("".join(json.dumps(r) + "\n" for r in rows))
        t = time.time() - age_s
        os.utime(p, (t, t))
        PH._cache.clear()

    def paid(self, at, credits=36.0):
        return {"at": at, "kind": "attached", "model": "wan3_0", "credits_used": credits}

    def ws(self, bal, age_s=60):
        (self.ph / "grok_recovery.json").write_text(json.dumps({"funds": {"balance_usd": bal, "checked_at": time.time() - age_s},
                                                                "config": {"upscale_min_balance_usd": 0.25, "funds_stale_s": 2400}}))
        PH._cache.clear()

    def gem(self, oks, e402s):
        labels = {f"ok{i}": {"model": "gemini-3.1-flash-lite", "at": a} for i, a in enumerate(oks)}
        labels.update({f"e{i}": {"error": "RuntimeError: Gemini 402: Your prepayment credits are depleted", "at": a}
                       for i, a in enumerate(e402s)})
        (self.ph / "reel_labels.json").write_text(json.dumps({"labels": labels}))
        PH._cache.clear()

    def drive(self, files, uploaded=0, at=None):
        (self.drv / "uploaded.json").write_text(json.dumps({"files": files, "log": [
            {"at": at or iso(NOW), "connected": True, "uploaded": uploaded, "failed": 0 if uploaded else 40}]}))
        PH._cache.clear()

    def shown(self):
        c = IB.collect("ceo", names={})
        return {i["key"] for i in c["items"]}, {s["key"]: s for s in c.get("stale") or []}, c

    def by(self, k):
        return next(p for p in self.rows if p["id"] == k)

    # ---- tests
    def test_l0_fixture_and_unknown_keeps_all(self):
        self.assertEqual(sorted(p["id"] for p in self.rows), sorted(ALL))
        sh, st, _ = self.shown()
        self.assertEqual([k for k in ALL if k not in sh], [])      # no provider record = unknown = all six shown
        self.assertEqual(st, {})

    def test_l1_higgsfield_stale_with_evidence(self):
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        sh, st, _ = self.shown()
        self.assertEqual([k for k in HF if k in sh], [])
        self.assertEqual(sorted(k for k in st if k in HF), sorted(HF))
        self.assertIn("paid Higgsfield renders since the card", st[HF[0]]["evidence"])
        self.assertIn("credit reading", st[HF[0]]["evidence"])
        self.assertEqual([k for k in ALL if k not in HF and k not in sh], [])   # the others untouched

    def test_l2_higgsfield_kept_without_proof(self):
        card_at = NY._card_at(self.by("PB-AC527B4D05"))
        cases = {
            "stale copy": ([self.paid(iso(NOW - timedelta(hours=2)))], PH.MIRROR_STALE_S + 120),
            "0-credit rows only": ([self.paid(iso(NOW - timedelta(hours=2)), credits=0.0)], 30),
            "renders only before the card": ([self.paid("2026-11-10T10:00:00Z")], 30),
            "credits failure after the last render": ([self.paid(iso(NOW - timedelta(hours=3))),
                                                       {"at": iso(NOW - timedelta(hours=1)), "kind": "failed",
                                                        "failure_kind": "credits", "reason": "balance under the floor"}], 30),
        }
        for name, (rows, age) in cases.items():
            with self.subTest(name):
                self.hf(rows, age)
                sh, st, _ = self.shown()
                self.assertEqual([k for k in HF if k not in sh], [], (name, card_at))
                self.assertEqual([k for k in HF if k in st], [])

    def test_l2b_higgsfield_renders_must_follow_the_card(self):
        p = dict(self.by("PB-AC527B4D05"), created_at=iso(NOW + timedelta(minutes=5)), updated_at=None)
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])          # usable now, but no render after this card
        self.assertEqual(NY.blocker_live(p)["state"], "unknown")

    def test_l3_wavespeed(self):
        self.ws(0.04)
        sh, st, _ = self.shown()
        self.assertIn(WS, sh)
        self.assertEqual(NY.blocker_live(self.by(WS))["state"], "true")
        self.ws(5.0)
        sh, st, _ = self.shown()
        self.assertNotIn(WS, sh)
        self.assertIn("at or above", st[WS]["evidence"])
        self.ws(5.0, age_s=5000)
        self.assertIn(WS, self.shown()[0])                         # stale reading = unknown = shown

    def test_l3b_wavespeed_reading_must_follow_the_card(self):
        p = dict(self.by(WS), created_at=iso(NOW + timedelta(minutes=5)), updated_at=None)
        self.ws(5.0)
        self.assertEqual(NY.blocker_live(p)["state"], "unknown")

    def test_l4_gemini(self):
        self.gem([iso(NOW - timedelta(hours=3))], ["2026-11-16T23:36:48Z"])
        sh, st, _ = self.shown()
        self.assertNotIn(GEM, sh)
        self.assertIn("Gemini labels succeeded since the card", st[GEM]["evidence"])
        self.gem([iso(NOW - timedelta(hours=3))], [iso(NOW - timedelta(hours=1))])
        self.assertIn(GEM, self.shown()[0])
        self.assertEqual(NY.blocker_live(self.by(GEM))["state"], "true")

    def test_l5_drive(self):
        self.drive({})
        self.assertIn(DRIVE, self.shown()[0])
        self.assertEqual(NY.blocker_live(self.by(DRIVE))["state"], "true")
        self.drive({"rv:1": {"at": iso(NOW)}}, uploaded=3)
        sh, st, _ = self.shown()
        self.assertNotIn(DRIVE, sh)
        self.assertIn(DRIVE, st)

    def test_l6_google_reconnect_always_shown(self):
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        self.ws(5.0)
        self.gem([iso(NOW - timedelta(hours=3))], [])
        self.drive({"rv:1": {}}, uploaded=3)
        sh, st, _ = self.shown()
        self.assertEqual(sh & set(ALL), {GOOG})
        self.assertEqual(NY.blocker_live(self.by(GOOG))["state"], "unknown")

    def test_l7_reading_error_shows(self):
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        real = PH.higgsfield
        PH.higgsfield = lambda *a, **k: (_ for _ in ()).throw(OSError("boom"))
        try:
            sh, st, _ = self.shown()
        finally:
            PH.higgsfield = real
        self.assertEqual([k for k in HF if k not in sh], [])

    def test_l8_build_payload_counts_stale(self):
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        b = IB.build("ceo")
        self.assertEqual(b.get("stale_n"), 2)
        self.assertEqual(sorted(s["key"] for s in b.get("stale") or []), sorted(HF))

    def test_l9_v234_box_same_rule_rewrite_unchanged(self):
        self.ws(5.0)
        b = NY.build(self.rows, "ceo")
        self.assertNotIn(WS, {x["id"] for x in b["blockers"] + b["decisions"]})
        self.assertEqual([s["key"] for s in b.get("stale") or []], [WS])
        self.assertIn(WS, {x["id"] for x in b["needs_rewrite"]})   # the rewrite list (route cards) is not changed by liveness
        self.ws(0.04)
        b = NY.build(self.rows, "ceo")
        self.assertIn(WS, {x["id"] for x in b["blockers"] + b["decisions"]})

    def test_l10_inbox_rewrite_list_unchanged(self):
        before = {r["key"] for r in IB.collect("ceo", names={})["rewrite"]}
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        self.ws(5.0)
        after = {r["key"] for r in IB.collect("ceo", names={})["rewrite"]}
        self.assertEqual(before, after)

    def test_l11_ordinary_card_never_checked(self):
        p = {"id": "PB-X", "title": "Fix with Claude: bot wakes never sent", "kind": "decision"}
        self.assertIsNone(NY.blocker_live(p)["check"])
        p2 = {"id": "PB-Y", "title": "Higgsfield prompt wording for the long Reels", "kind": "decision"}
        self.assertIsNone(NY.blocker_live(p2)["check"])

    def test_l12_records_never_written(self):
        h = hashlib.sha256((self.tmp / "problems.json").read_bytes()).hexdigest()
        self.hf([self.paid(iso(NOW - timedelta(hours=2)))])
        self.ws(5.0)
        IB.collect("ceo", names={})
        NY.build(self.rows, "ceo")
        self.assertEqual(h, hashlib.sha256((self.tmp / "problems.json").read_bytes()).hexdigest())
        self.assertEqual(sorted(f.name for f in self.tmp.iterdir()), ["problems.json"])


if __name__ == "__main__":
    unittest.main()
