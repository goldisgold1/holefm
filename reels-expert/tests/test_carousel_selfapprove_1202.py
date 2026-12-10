"""carousel2-1202 C-SL17: carousel verticals approve themselves at the birth gate like Reel verticals (Undo kept).

A01 (Dec 2): "Verticals approve themselves at the birth gate; you can Undo." Vincent Dec 2 2026: "Wtf those we dont need approval it
approve themself , you know what decide the rest yourself all of it base on our goals visions". B25 ("Confirm 3 of the 6 carousel
verticals") is replaced by this item.
In verticals mode (R-CLUSTER-BIRTH) a carousel pile that passes the one birth gate (R-BANK-GATE numbers read live: usable carousels,
creators, new usable a week) becomes a CC vertical by itself under the same setting as Reel piles (vert_self_approve); no Gemini
check (no paid call); a pile under the gate keeps watching with its miss words; the setting off = watching only (as before); a direct
auto_create_cluster in verticals mode without the gate still refuses; Vincent's digest Undo retires it and it never comes back.
Pure: temp dirs and stubs only.   Run: sudo -u admin python3 -m unittest tests.test_carousel_selfapprove_1202"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
TMP = Path(tempfile.mkdtemp(prefix="carself-"))
for k, sub in (("CL_STATE_DIR", "cl"), ("CP_STATE_DIR", "cp"), ("CSG_STATE_DIR", "csg"), ("CSG_MEDIA_DIR", "media"),
               ("PROOF_FRAMES_ROOT", "frames"), ("LABEL_CLUSTERS_STATE_DIR", "lc")):
    os.environ[k] = str(TMP / sub)
    (TMP / sub).mkdir(parents=True, exist_ok=True)
os.environ["POSITIONING_VALUES_FILE"] = str(TMP / "pv" / "positioning_values.json")
(TMP / "pv").mkdir(exist_ok=True)

import verticals as VT  # noqa: E402
import carousel_labels as CL  # noqa: E402
import carousel_plan as CP  # noqa: E402
import cluster_bank as CB  # noqa: E402
import positioning_values as PV  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
GATE = {"usable": 18, "new_per_week": 4, "weeks": 4, "creators": 5}
REG = {"CC4": {"cluster_id": "CC4", "name": "Multi-photo dumps", "format": "multi_photo_dumps", "status": "confirmed", "source_carousels": []},
       "CC5": {"cluster_id": "CC5", "name": "Short sets", "format": "short_sets", "status": "confirmed", "source_carousels": []}}


def pile(n=20, creators=5, text_on=(), key="car_selfies", weeks=5):
    labels, posts = {}, {}
    for i in range(n):
        code = f"S{i:02d}xxxxx"
        posted = NOW - timedelta(days=7 * (i % weeks) + 1)
        labels[code] = {"v": CL.LABEL_V, "cluster_guess": "new", "cluster_fits": [],
                        "facts": {"on_slide_text": ["SALE"] if i in text_on else []},
                        "new_pattern": {"key": key, "name": "Car selfies", "situation": "parked car",
                                        "central_action": "several selfies in the front seat", "format": key}}
        posts[code] = {"code": code, "kind": "carousel", "creator": f"girl{i % creators}", "posted_at": posted.isoformat(),
                       "url": f"https://www.instagram.com/p/{code}/"}
    return labels, posts


class Base(unittest.TestCase):
    def setUp(self):
        for f in (CL.STORE, CP.CLUSTERS, Path(os.environ["POSITIONING_VALUES_FILE"])):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        reg = CP._empty_reg()
        reg.update(clusters=json.loads(json.dumps(REG)), next=7, seeded="x")
        CP._dump(CP.CLUSTERS, reg)
        self.saved = (VT.MODE_HOOK,)
        VT.MODE_HOOK = lambda: "verticals"
        CL.SELF_ON_HOOK = lambda: True
        CL.READY_HOOK = lambda codes: {c: True for c in codes}

        def no_paid(*a, **k):
            raise AssertionError("a paid check (Gemini) was reached")
        CL.CONFIRM_HOOK = CL.SECOND_READ_HOOK = no_paid
        CL.GEMINI_HOOK = no_paid
        self.gate = mock.patch.object(CB, "gate_cfg", return_value=dict(GATE))
        self.gate.start()

    def tearDown(self):
        VT.MODE_HOOK = self.saved[0]
        CL.SELF_ON_HOOK = CL.READY_HOOK = CL.CONFIRM_HOOK = CL.SECOND_READ_HOOK = CL.GEMINI_HOOK = None
        self.gate.stop()


class Gate(Base):
    def test_a_pile_past_the_gate_passes(self):
        labels, posts = pile()
        g = {"key": "car_selfies", "codes": list(labels)}
        res = CL.carousel_birth(g, labels, posts, {c: True for c in labels}, NOW)
        self.assertTrue(res["pass"], res["miss"])
        self.assertEqual((res["have"]["usable"], res["have"]["creators"]), (20, 5))

    def test_text_on_a_slide_or_missing_slides_are_not_usable(self):
        labels, posts = pile(n=20, text_on=(0, 1, 2))
        ready = {c: True for c in labels}
        ready["S03xxxxx"] = False
        res = CL.carousel_birth({"key": "k", "codes": list(labels)}, labels, posts, ready, NOW)
        self.assertEqual(res["have"]["usable"], 16)
        self.assertFalse(res["pass"])
        self.assertTrue(any("more source" in m for m in res["miss"]), res["miss"])

    def test_too_few_creators_fails(self):
        labels, posts = pile(n=20, creators=3)
        res = CL.carousel_birth({"key": "k", "codes": list(labels)}, labels, posts, {c: True for c in labels}, NOW)
        self.assertFalse(res["pass"])
        self.assertTrue(any("creator" in m for m in res["miss"]), res["miss"])


class SelfApprove(Base):
    def test_passing_pile_becomes_a_carousel_vertical_by_itself_without_a_paid_check(self):
        labels, posts = pile()
        out = CL.run_clusters(now=NOW, labels=labels, posts=posts, items={})
        self.assertEqual([c["id"] for c in out["created"]], ["CC7"], out)
        row = CP.load_registry()["clusters"]["CC7"]
        self.assertEqual((row["status"], row["state"]), ("confirmed", "provisional"))
        self.assertIn("approved itself", row["confirmed_by"])
        self.assertEqual(len(row["source_carousels"]), 12)                      # the registry keeps 12 example sources
        ev = [e for e in PV.load_store()["events"] if e["value"] == "CC7"]
        self.assertEqual((len(ev), ev[0]["kind"]), (1, "added"))                 # one digest line with Undo
        self.assertEqual(CL.run_clusters(now=NOW, labels=labels, posts=posts, items={})["created"], [])   # once only

    def test_undo_retires_it_and_it_never_comes_back(self):
        labels, posts = pile()
        CL.run_clusters(now=NOW, labels=labels, posts=posts, items={})
        ev = [e for e in PV.load_store()["events"] if e["value"] == "CC7"][0]
        with mock.patch.object(PV, "LIVE", True):
            PV.undo(ev["id"], "Vincent", now=NOW)
        self.assertEqual(CP.load_registry()["clusters"]["CC7"]["status"], "retired")
        out = CL.run_clusters(now=NOW + timedelta(days=1), labels=labels, posts=posts, items={})
        self.assertEqual(out["created"], [])
        self.assertNotIn("CC8", CP.load_registry()["clusters"])

    def test_under_the_gate_keeps_watching_with_its_miss(self):
        labels, posts = pile(n=6, creators=6)
        out = CL.run_clusters(now=NOW, labels=labels, posts=posts, items={})
        self.assertEqual(out["created"], [])
        w = out.get("watching") or []
        self.assertEqual(len(w), 1)
        self.assertTrue(w[0].get("miss"), w)
        self.assertNotIn("CC7", CP.load_registry()["clusters"])

    def test_setting_off_is_watching_only_as_before(self):
        CL.SELF_ON_HOOK = lambda: False
        labels, posts = pile()
        out = CL.run_clusters(now=NOW, labels=labels, posts=posts, items={})
        self.assertEqual(out["created"], [])
        self.assertEqual(len(out.get("watching") or []), 1)

    def test_dry_run_lists_it_and_writes_nothing(self):
        labels, posts = pile()
        out = CL.run_clusters(dry=True, now=NOW, labels=labels, posts=posts, items={})
        self.assertEqual([r["key"] for r in out.get("self_approve") or []], ["car_selfies"])
        self.assertNotIn("CC7", CP.load_registry()["clusters"])

    def test_direct_create_in_verticals_mode_still_refuses(self):
        with self.assertRaises(CP.Refused):
            CP.auto_create_cluster({"name": "x", "format": "x_y", "codes": [], "handles": []}, second=None, now=NOW)


if __name__ == "__main__":
    unittest.main()
