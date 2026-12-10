"""Flow fixes A4 (Nov 28, 2026): the check chokes on the pre-publish path.

1. Analyst post-gate wake: every item carries the real card id, the Reel id and the file link, from autopost's one-off task through
   wake_events.det_oneoff, wake_dispatch.reconcile and the payload, and on the second ask. A generic Reel id (NEW-RV1 / RV1) is never
   sent alone: the note leads with the card id and the key is made unique per card.
2. A saved Analyst read that says "transcript-ok" at the start of its read (prepub us_rubric note OR the read's hook text, where the
   Analyst writes it, e.g. EC15 on Nov 28) and is newer than the transcript flag clears the transcript hold. "transcript-ok NOT ..."
   and older reads never clear.
No network, no live state: temp dirs and stubs only.
Run: .venv/bin/python -m unittest tests.test_checks_a4_1128
"""
import copy
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autopost as AP  # noqa: E402
import reel_post as RP  # noqa: E402
import wake_dispatch as WD  # noqa: E402

WE = WD.WE
OUT = "/api/reel-workspace/media/9124a013541cbc01f8099b7056505f21.mp4"
EC15_REC = Path("/root/ap1128/A4/ec15_record.json")
EC15_TX = Path("/root/ap1128/A4/ec15_tx.json")
READ_BLOCK = "R-POST-GATE: no Analyst pre-publish read of this finished Reel: the Analyst watches the finished Reel and saves a US-fit read first"
TX_BLOCK = "R-POST-GATE: transcript match 0.054 is under the 0.9 FLAG bar (x)"


class WakePayload(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.oneoff = self.d / "wake_oneoff.json"
        self.cards = [{"id": "EC-DRAFT-2E447D73BA", "variants": [{"id": "NEW-RV1", "output": OUT, "qa_status": "passed"}]},
                      {"id": "C2-PROD-20261027-EC26", "variants": [{"id": "C2-PROD-20261027-EC26-RV1", "output": OUT.replace("9124", "1477"),
                                                                    "qa_status": "passed"}]}]
        rw = types.SimpleNamespace(_read=lambda: {"cards": self.cards})
        self.p = [mock.patch.object(AP, "ONEOFF", self.oneoff),
                  mock.patch.dict(sys.modules, {"reel_workspace": rw}),
                  mock.patch.object(RP, "_read", lambda: {"posts": []}),
                  mock.patch.object(RP, "source_video_block", lambda v: None),
                  mock.patch.object(RP, "_post_gate", lambda card, v: {"rule_blockers": [READ_BLOCK, TX_BLOCK],
                                                                        "transcript": {"similarity": 0.054}})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def waiting(self):
        return [{"rv_id": "NEW-RV1", "ec_id": "EC-DRAFT-2E447D73BA", "why": READ_BLOCK},
                {"rv_id": "C2-PROD-20261027-EC26-RV1", "ec_id": "C2-PROD-20261027-EC26", "why": TX_BLOCK}]

    def tasks(self):
        return {t["rv_id"]: t for t in json.loads(self.oneoff.read_text())["tasks"]}

    def test_task_carries_card_reel_and_file(self):
        AP.analyst_wakes(self.waiting())
        t = self.tasks()
        for rv, ec in (("NEW-RV1", "EC-DRAFT-2E447D73BA"), ("C2-PROD-20261027-EC26-RV1", "C2-PROD-20261027-EC26")):
            self.assertEqual(t[rv]["ec_id"], ec)
            self.assertTrue(str(t[rv].get("file") or "").startswith("https://") and t[rv]["file"].endswith(".mp4"), t[rv].get("file"))
            self.assertIn(ec, t[rv]["note"][:80], "the card id leads the note")
            self.assertLessEqual(len(t[rv]["note"]), 200)

    def test_generic_id_never_alone(self):
        AP.analyst_wakes(self.waiting())
        t = self.tasks()["NEW-RV1"]
        self.assertIn("EC-DRAFT-2E447D73BA", t["key"], "a generic Reel id makes a per-card key")
        self.assertIn("EC-DRAFT-2E447D73BA", t["ref"])
        self.assertNotRegex(t["note"], r"^R-POST-GATE: NEW-RV1 ")

    def test_real_id_key_unchanged(self):
        """Today's open asks keep their keys (no duplicate wake after the release)."""
        AP.analyst_wakes(self.waiting())
        t = self.tasks()["C2-PROD-20261027-EC26-RV1"]
        self.assertTrue(t["key"].startswith("postgate-C2-PROD-20261027-EC26-RV1-read-tx-"), t["key"])
        self.assertEqual(t["ref"], "C2-PROD-20261027-EC26-RV1")

    def test_twice_is_same(self):
        AP.analyst_wakes(self.waiting())
        a = self.oneoff.read_text()
        r = AP.analyst_wakes(self.waiting())
        self.assertEqual(r["opened"], [])
        self.assertEqual(json.loads(a)["tasks"], json.loads(self.oneoff.read_text())["tasks"])

    def test_open_old_ask_gets_ids_once(self):
        """An open ask written before this release (no file) gets the ids + file, keeps key and note; a second run changes nothing."""
        AP.analyst_wakes(self.waiting())
        d = json.loads(self.oneoff.read_text())
        for t in d["tasks"]:
            t.pop("file"); t["note"] = "old note"
        self.oneoff.write_text(json.dumps(d))
        r = AP.analyst_wakes(self.waiting())
        self.assertEqual(r["opened"], [])
        t = self.tasks()
        self.assertTrue(all(x.get("file") and x["note"] == "old note" for x in t.values()), t)
        a = self.oneoff.read_text()
        self.assertEqual(AP.analyst_wakes(self.waiting()).get("filled"), [])
        self.assertEqual(a, self.oneoff.read_text())

    def test_real_id_note_not_doubled(self):
        AP.analyst_wakes(self.waiting())
        n = self.tasks()["C2-PROD-20261027-EC26-RV1"]["note"]
        self.assertTrue(n.startswith("R-POST-GATE C2-PROD-20261027-EC26-RV1:"), n)
        self.assertTrue(n.endswith(".") and len(n) <= 200, n)   # whole note, not cut

    def test_det_oneoff_passes_ids_through(self):
        AP.analyst_wakes(self.waiting())
        stub = types.SimpleNamespace(mirror_ledger=lambda: None, default_skip=lambda: None, run=lambda: None,
                                     rewake_story_fixes=lambda: None, rewake_stalled=lambda: None)
        with mock.patch.dict(sys.modules, {"higgsfield_step": stub, "remake_ok": stub, "make_reels_rewake": stub, "review_queue": stub}), \
                mock.patch.object(WE, "_load", lambda p, d=None: json.loads(self.oneoff.read_text()) if p.name == "wake_oneoff.json" else d):
            cands = {c["key"]: c for c in WE.det_oneoff({"now": datetime(2026, 11, 28, 12, tzinfo=timezone.utc)})}
        c = next(c for c in cands.values() if c.get("rv_id") == "NEW-RV1")
        self.assertEqual(c.get("ec_id"), "EC-DRAFT-2E447D73BA")
        self.assertTrue(str(c.get("file") or "").endswith(".mp4"))
        self.assertIn("EC-DRAFT-2E447D73BA", c["ref"])

    def test_reconcile_and_payload_carry_ids(self):
        now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
        cand = {"key": "oneoff:postgate-EC-DRAFT-2E447D73BA-NEW-RV1-read-abc123", "bot": "analyst", "event": "oneoff_task",
                "kind": "oneoff", "ref": "EC-DRAFT-2E447D73BA/NEW-RV1", "account": "post gate (R-POST-GATE)", "cluster": "",
                "due": "2026-11-28", "gone_means": "done", "note": "R-POST-GATE card EC-DRAFT-2E447D73BA Reel NEW-RV1: read it",
                "ec_id": "EC-DRAFT-2E447D73BA", "rv_id": "NEW-RV1", "file": "https://ai.holeacquisition.com" + OUT}
        d = {"items": {}, "bots": {b: {} for b in WD.BOTS}, "wakes": {}, "events": [], "episodes": {}}
        WD.reconcile(d, [cand], now, WD.config())
        it = next(iter(d["items"].values()))
        for k in ("ec_id", "rv_id", "file"):
            self.assertEqual(it.get(k), cand[k], k)
        p = WD._payload("analyst", "oneoff_task", [it], False, now, "x")["items"][0]
        for k in ("ec_id", "rv_id", "file"):
            self.assertEqual(p.get(k), cand[k], k)

    def test_second_ask_carries_ids(self):
        t = {"key": "postgate-EC-DRAFT-2E447D73BA-NEW-RV1-read-abc123", "bot": "analyst", "ref": "EC-DRAFT-2E447D73BA/NEW-RV1",
             "rv_id": "NEW-RV1", "ec_id": "EC-DRAFT-2E447D73BA", "file": "https://ai.holeacquisition.com" + OUT, "sig": "read"}
        c = WD._reask_cand(t, WD._reask_note(t, {"state": "done"}, None), datetime(2026, 11, 28, 12, tzinfo=timezone.utc))
        self.assertEqual((c.get("ec_id"), c.get("rv_id"), c.get("file")), (t["ec_id"], t["rv_id"], t["file"]))
        self.assertIn("EC-DRAFT-2E447D73BA", c["note"][:90])


@unittest.skipUnless(EC15_REC.exists() and EC15_TX.exists(), "EC15 copies in /root/ap1128/A4 (taken from live state, read only)")
class TranscriptOkClears(unittest.TestCase):
    """EC15 on Nov 28: read saved 08:43 (score 70, note 'By-eye...'), 'transcript-ok: ...' at the start of the read's hook text;
    transcript flag drift 0.842 from Nov 17. It stayed held at 10:21."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "state").mkdir()
        self.rec = json.loads(EC15_REC.read_text())
        self.tx = json.loads(EC15_TX.read_text())
        self.card = {"id": "C2-PROD-20261027-EC15", "variants": []}
        self.rv = {"id": "C2-PROD-20261027-EC15-RV1", "output": self.tx["output"], "qa_status": "needs_review"}
        self.p = [mock.patch.object(RP, "ROOT", self.d)]
        for x in self.p:
            x.start()
        RP._AUF.clear(); RP._TXC.clear(); RP._STC.clear(); RP._APC.clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        RP._AUF.clear(); RP._TXC.clear(); RP._STC.clear(); RP._APC.clear()

    def write(self, rec):
        (self.d / "state" / "reel_observations.json").write_text(json.dumps({"records": {rec["id"]: rec}}))
        (self.d / "state" / "prepub_transcript.json").write_text(json.dumps({"rvs": {self.rv["id"]: self.tx},
                                                                                "by_output": {self.tx["output"]: self.tx}}))
        RP._AUF.clear(); RP._TXC.clear()

    def tx_blocked(self, rec):
        self.write(rec)
        return any("transcript match" in b for b in RP._post_gate(self.card, self.rv)["rule_blockers"])

    def test_ec15_as_saved_clears(self):
        self.assertFalse(self.tx_blocked(self.rec), "EC15's saved read says transcript-ok first in its read: the hold clears")

    def test_ec15_no_other_blocker(self):
        self.write(self.rec)
        self.assertEqual(RP._post_gate(self.card, self.rv)["rule_blockers"], [])

    def test_note_still_clears(self):
        r = copy.deepcopy(self.rec)
        r["observed"]["hook"]["value"] = "she walks"
        r["prepub_us_fit"]["note"] = "transcript-ok. words match"
        self.assertFalse(self.tx_blocked(r))

    def test_not_claimed_never_clears(self):
        for txt in ("transcript-ok NOT claimed: source lines not found", "Not transcript-ok: last line cut", "she walks; transcript-ok"):
            r = copy.deepcopy(self.rec)
            r["observed"]["hook"]["value"] = txt
            r["uncertainties"] = ["transcript-ok NOT claimed"]
            self.assertTrue(self.tx_blocked(r), txt)

    def test_older_read_never_clears(self):
        r = copy.deepcopy(self.rec)
        r["analyzed_at"] = r["prepub_us_fit"]["at"] = "2026-11-17T20:00:00+00:00"   # before the Nov 17 21:17 flag
        self.assertTrue(self.tx_blocked(r))

    def test_resave_without_rubric_uses_save_time(self):
        """A re-save without us_rubric keeps the old score (reel_observation v244); its hook claim counts from the re-save time."""
        r = copy.deepcopy(self.rec)
        r["prepub_us_fit"]["at"] = "2026-11-17T20:00:00+00:00"
        r["analyzed_at"] = "2026-11-28T09:10:00+00:00"
        self.assertFalse(self.tx_blocked(r))

    def test_hook_dict_or_missing_is_safe(self):
        for obs in (None, {}, {"hook": "transcript-ok: plain string"}, {"hook": {"value": None}}):
            r = copy.deepcopy(self.rec)
            r["observed"] = obs
            self.write(r)
            RP._post_gate(self.card, self.rv)   # never raises


class CodeReadHook(unittest.TestCase):
    """autopost.code_reads: off = nothing; on = only Reels held for "no Analyst pre-publish read", at most CODE_READ_PER_RUN."""

    def rows(self):
        return [{"ec_id": f"EC-{i}", "rv_id": f"EC-{i}-RV1", "output": f"/api/reel-workspace/media/{i}.mp4", "why": READ_BLOCK}
                for i in range(5)] + [{"ec_id": "EC-9", "rv_id": "EC-9-RV1", "output": "/x.mp4", "why": TX_BLOCK}]

    def test_off_does_nothing(self):
        import usfit_read as UR
        calls = []
        with mock.patch.object(UR, "is_on", lambda: False), mock.patch.object(UR, "read", lambda *a, **k: calls.append(a) or {}):
            self.assertEqual(AP.code_reads(self.rows()), [])
        self.assertEqual(calls, [])

    def test_on_reads_read_holds_only(self):
        import usfit_read as UR
        calls = []
        with mock.patch.object(UR, "is_on", lambda: True),                 mock.patch.object(UR, "read", lambda ec, rv, out, dry=False: calls.append(rv) or {"status": "done", "score": 75}):
            out = AP.code_reads(self.rows())
        self.assertEqual(len(calls), AP.CODE_READ_PER_RUN)
        self.assertNotIn("EC-9-RV1", calls)
        self.assertEqual(out[0]["status"], "done")

    def test_cap_stops_the_run(self):
        import usfit_read as UR
        calls = []
        with mock.patch.object(UR, "is_on", lambda: True),                 mock.patch.object(UR, "read", lambda ec, rv, out, dry=False: calls.append(rv) or {"status": "skipped", "why": "daily label cap reached"}):
            AP.code_reads(self.rows())
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
