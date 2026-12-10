"""vert-labels-1201 (Vincent Dec 1 2026, "ok fix that"): a source Reel's vertical is the label reader's assignment
(core/verticals.assign: format + desire; R-VERTICAL "the machine assigns Reels to one"), not the Analyst's old cluster fit 60+.
Usable for a vertical = its labels put it there + English or no speech (cluster_bank.source_us_ok) + 30 s or shorter + not dead.
noicp-1202 (Vincent Dec 2): the Analyst's ICP + positioning are labels only, never a gate.
Library adds (source_supply usable_ids) and person picks keep the vertical they were added to. Verticals mode off = the old cluster
fit, unchanged. Pure: hooks and patches only; no live state is read or written.
Run: .venv/bin/python -m unittest tests.test_vert_labels_1201"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import cluster_bank as CB  # noqa: E402
import source_supply as SS  # noqa: E402
import source_video_fit as SVF  # noqa: E402
import verticals as VT  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
EN = {"score": 59, "parts": {"language": 22, "cultural_specificity": 14, "non_primitive_hook": 8}}
OTHER = {"score": 61, "parts": {"language": 8, "cultural_specificity": 25, "non_primitive_hook": 20}}
L_C5 = {"format": "talking_to_camera", "desire": "singled_out_a_personal_invitation_to_him"}
L_C2 = {"format": "pov_skit", "desire": "chosen_by_a_woman_who_makes_the_first_move"}
L_OPEN = {"format": "talking_to_camera", "desire": "playful_double_meaning_tease"}
L_NONE = {"format": None, "desire": None}
OK = {"pass": True, "why": "fits"}


def read(fits, us=EN, icp=OK, pos=OK, complete=True):
    return {"reader": SVF.READER, "status": "judged", "complete": complete, "fits": dict(fits), "us": us, "icp": dict(icp),
            "positioning": dict(pos), "analysis_id": "GRA-1", "judged_at": "2026-12-01T10:00:00Z", "media": {}}


class Base(unittest.TestCase):
    """Verticals mode on, the label reader's labels from self.labels, the closed list = C2 + C5 (no approved file)."""
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="vlab_"))
        self.labels = {}
        self.mode = "verticals"
        self.p = [mock.patch.object(VT, "MODE_HOOK", lambda: self.mode), mock.patch.object(VT, "LABELS_HOOK", lambda: dict(self.labels)),
                  mock.patch.object(VT, "FILE", self.d / "verticals.json"), mock.patch.object(SVF, "resolve", lambda c: c),
                  mock.patch.object(SS, "flagged", lambda r: False), mock.patch.object(SS, "dead_codes", lambda: frozenset()),
                  mock.patch.object(SS, "person_picks", lambda: {}), mock.patch.object(SS, "_resolver", lambda: (lambda c: c)),
                  mock.patch.object(SS.CC, "code", lambda u: str(u or "").rstrip("/").rsplit("/", 1)[-1] or None)]
        for x in self.p:
            x.start()
        getattr(SS, "_LV", {}).clear()

    def tearDown(self):
        for x in self.p:
            x.stop()
        getattr(SS, "_LV", {}).clear()

    def inp(self, recs, reels=None, supply=None, picks=None):
        return {"recs": recs, "reels": reels or {c: {"duration": 20, "creator": "@a" + c} for c in recs}, "dead": frozenset(),
                "st": {}, "supply": supply or {}, "picks": picks or {}}

    def codes(self, cid, inp):
        return {r["code"] for r in CB.sources(cid, inp)}


class BankSources(Base):
    """cluster_bank.sources: the bank stock of a vertical (R-BANK-GATE volume, the Board counts)."""
    def test_labels_put_it_in_c5_whatever_the_old_fit(self):
        self.labels = {"LOWFIT": L_C5, "HIGHFIT": L_OPEN}
        inp = self.inp({"LOWFIT": {"status": "judged", "us": EN, "fits": {"C5": 10}},
                        "HIGHFIT": {"status": "judged", "us": EN, "fits": {"C5": 95}}})
        self.assertEqual(self.codes("C5", inp), {"LOWFIT"})

    def test_the_other_bars_stay(self):
        self.labels = {"TONGUE": L_C5, "LONG": L_C5, "DEAD": L_C5, "UNREAD": L_C5, "GOOD": L_C5}
        recs = {"TONGUE": {"status": "judged", "us": OTHER}, "LONG": {"status": "judged", "us": EN},
                "DEAD": {"status": "judged", "us": EN}, "UNREAD": {"status": "awaiting_analyst"}, "GOOD": {"status": "judged", "us": EN}}
        inp = self.inp(recs, reels={c: {"duration": 45 if c == "LONG" else 20} for c in recs})
        inp["dead"] = frozenset({"DEAD"})
        self.assertEqual(self.codes("C5", inp), {"GOOD"})

    def test_no_speech_passes(self):
        self.labels = {"SILENT": L_C5}
        inp = self.inp({"SILENT": {"status": "judged", "us": {"score": 20, "parts": {"language": 3}},
                                   "media": {"transcription_status": "no_speech"}}})
        self.assertEqual(self.codes("C5", inp), {"SILENT"})

    def test_library_adds_and_picks_keep_their_vertical(self):
        self.labels = {"LIB": L_OPEN, "PICK": L_OPEN}
        inp = self.inp({"LIB": {"status": "judged", "us": EN}, "PICK": {"status": "judged", "us": EN}},
                       supply={"C2": {"usable_ids": ["LIB"]}}, picks={"PICK": {"cluster": "C2"}})
        self.assertEqual(self.codes("C2", inp), {"LIB", "PICK"})

    def test_c2_counts_its_own_labels(self):
        self.labels = {"SKIT": L_C2, "TALK": L_C5}
        inp = self.inp({"SKIT": {"status": "judged", "us": EN, "fits": {"C2": 0}}, "TALK": {"status": "judged", "us": EN, "fits": {"C2": 90}}})
        self.assertEqual(self.codes("C2", inp), {"SKIT"})

    def test_given_label_verticals_are_used_as_is(self):
        inp = self.inp({"X": {"status": "judged", "us": EN, "fits": {"C2": 0}}})
        inp["label_vertical"] = {"X": "C2"}
        self.assertEqual(self.codes("C2", inp), {"X"})

    def test_verticals_off_keeps_the_old_fit(self):
        self.mode = None
        self.labels = {"LOWFIT": L_C5, "HIGHFIT": L_OPEN}
        inp = self.inp({"LOWFIT": {"status": "judged", "us": EN, "fits": {"C5": 10}},
                        "HIGHFIT": {"status": "judged", "us": EN, "fits": {"C5": 95}}})
        self.assertEqual(self.codes("C5", inp), {"HIGHFIT"})

    def test_labels_that_cannot_be_sorted_never_fall_back_to_the_fit(self):
        inp = self.inp({"HIGHFIT": {"status": "judged", "us": EN, "fits": {"C5": 95}}, "LIB": {"status": "judged", "us": EN}},
                       supply={"C5": {"usable_ids": ["LIB"]}})

        def broken():
            raise OSError("labels file unreadable")
        with mock.patch.object(VT, "LABELS_HOOK", broken):
            self.assertEqual(self.codes("C5", inp), {"LIB"})


class QueueDecision(Base):
    """source_supply._decide: the filter queue's pass / reroute / reject (what Elle's Add all passed then adds)."""
    IDS = ["C2", "C5", "NC9"]

    def decide(self, cluster, vf, keep=None):
        r = {"content_id": "ig:R1", "cluster": cluster, "status": "pending"}
        kw = {} if keep is None else {"keep": keep}
        SS._decide(r, vf, dict(SS.DEFAULTS), NOW, self.IDS, **kw)
        return r

    def test_labels_reroute_to_their_vertical_despite_the_old_fit(self):
        self.labels = {"R1": L_C5}
        r = self.decide("C2", read({"C2": 85, "C5": 5, "NC9": 0}))
        self.assertEqual((r["status"], r["cluster"]), ("recommended", "C5"))
        self.assertIn("label", r["rerouted"][-1]["why"])

    def test_open_ground_is_a_market_miss_not_a_model_miss(self):
        self.labels = {"R1": L_OPEN}
        r = self.decide("C5", read({"C2": 90, "C5": 90, "NC9": 90}))
        self.assertEqual((r["status"], r["fit_scope"]), ("rejected", "market"))
        self.assertIn("no vertical", r["rejected_reason"])

    def test_no_label_yet_waits(self):
        self.labels = {"R1": L_NONE}
        r = self.decide("C5", read({"C2": 0, "C5": 90, "NC9": 0}))
        self.assertEqual(r["status"], "pending")
        self.assertIn("label", r["checks"]["cluster_fit"])
        self.labels = {}
        getattr(SS, "_LV", {}).clear()
        self.assertEqual(self.decide("C5", read({"C2": 0, "C5": 90, "NC9": 0}))["status"], "pending")

    def test_icp_miss_is_only_a_label(self):   # noicp-1202 (Vincent Dec 2: "remove that rules")
        self.labels = {"R1": L_C5}
        r = self.decide("C5", read({"C2": 0, "C5": 0, "NC9": 0}, icp={"pass": False, "why": "not her buyer"}))
        self.assertEqual(r["status"], "recommended")

    def test_language_still_rejects(self):
        self.labels = {"R1": L_C5}
        r = self.decide("C5", read({"C2": 0, "C5": 0, "NC9": 0}, us=OTHER))
        self.assertEqual(r["status"], "rejected")
        self.assertIn("language", r["rejected_reason"])

    def test_a_library_reel_keeps_its_vertical_on_a_newer_read(self):
        self.labels = {"R1": L_OPEN}
        r = self.decide("C2", read({"C2": 10, "C5": 10, "NC9": 0}), keep=True)
        self.assertEqual((r["status"], r["cluster"]), ("recommended", "C2"))

    def test_verticals_off_keeps_the_old_fit(self):
        self.mode = None
        self.labels = {"R1": L_C5}
        r = self.decide("C2", read({"C2": 85, "C5": 5, "NC9": 0}))
        self.assertEqual((r["status"], r["cluster"]), ("recommended", "C2"))

    def test_labels_that_cannot_be_sorted_hold_the_reel(self):
        def broken():
            raise OSError("labels file unreadable")
        with mock.patch.object(VT, "LABELS_HOOK", broken):
            r = self.decide("C2", read({"C2": 85, "C5": 5, "NC9": 0}))
        self.assertEqual((r["status"], r["cluster"]), ("pending", "C2"))

    def test_a_vertical_that_is_not_a_sourcing_cluster_waits_where_it_is(self):
        (self.d / "verticals.json").write_text(json.dumps({"approved": {"V-1": {
            "name": "Tease", "format": "talking", "desire": "playful_double_meaning_tease"}}}))
        self.labels = {"R1": L_OPEN}
        r = self.decide("C5", read({"C2": 0, "C5": 90, "NC9": 0}))
        self.assertEqual((r["status"], r["cluster"]), ("pending", "C5"))
        self.assertIn("V-1", r["checks"]["cluster_fit"])


class LibraryCredit(Base):
    """source_supply.dual_credit and the re-check hold of accepted rows."""
    def row(self, code, home):
        return {"url": f"https://www.instagram.com/reel/{code}/", "content_id": f"ig:{code}", "normalized_cluster_id": home,
                "us_fit_score": 70}

    def test_dual_credit_follows_the_labels(self):
        self.labels = {"A": L_C5, "B": L_OPEN}
        lib = [self.row("A", "C2"), self.row("B", "C2")]
        vf = {"A": read({"C2": 80, "C5": 0, "NC9": 0}), "B": read({"C2": 80, "C5": 95, "NC9": 0})}
        self.assertEqual([r["content_id"] for r in SS.dual_credit("C5", lib, vf, dict(SS.DEFAULTS))], ["ig:A"])

    def test_dual_credit_ignores_positioning(self):   # noicp-1202
        self.labels = {"A": L_C5}
        vf = {"A": read({"C5": 0}, pos={"pass": False, "why": "not her position"})}
        self.assertEqual(len(SS.dual_credit("C5", [self.row("A", "C2")], vf, dict(SS.DEFAULTS))), 1)

    def test_recheck_hold_reads_only_the_language(self):
        r = {"content_id": "ig:A", "cluster": "C2", "status": "accepted"}
        self.assertFalse(SS._misses_bars(r, read({}, complete=False)))
        self.assertTrue(SS._misses_bars(r, read({}, us=OTHER, complete=False)))


if __name__ == "__main__":
    unittest.main()
