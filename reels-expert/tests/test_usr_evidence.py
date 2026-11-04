"""USR feedback loop (core/usr_evidence.py): positive library vs complete history. Temp stores only."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import usr_evidence as E, usr_library as L, usr_workflow as U, reel_lineage as RLN  # noqa: E402

URL = "https://www.instagram.com/reel/AAA111/"
URL2 = "https://www.instagram.com/reel/BBB222/"
SRC = {"url": "https://www.instagram.com/x/reel/SRC1", "content_id": "ig:SRC1"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (L.STORE, L.LOCK, U.STORE, RLN.REGISTRY_PATH, E._campaign, E._card, E._binding_package)
        L.STORE, L.LOCK = self.tmp / "usr_library.json", self.tmp / ".usr_library.lock"
        U.STORE = self.tmp / "usr_workflow.json"
        RLN.REGISTRY_PATH = self.tmp / "reel_lineage.json"
        self.camps = {"camp_1": {"id": "camp_1", "ofm_stage": "account_qualification", "test_version": 1, "strategy_cluster": "C5", "format": "Talking Head"},
                      "camp_2": {"id": "camp_2", "ofm_stage": "stage_a", "test_version": 2, "strategy_cluster": "C5", "format": "Talking Head"},
                      "camp_3": {"id": "camp_3", "ofm_stage": "production", "test_version": 1, "strategy_cluster": "C2", "format": "Talking Head"}}
        self.cards = {"EC1": {"id": "EC1", "usr_recipe": {"source": SRC, "language_audio": {"speech": "English (US), spoken", "music": "trending audio X"},
                                                         "cta": "comment 'yes'"}},
                      "EC2": {"id": "EC2", "usr_recipe": {"source": SRC, "language_audio": {"speech": "UNVERIFIED", "music": "UNVERIFIED"}}}}
        self.bindings = {}
        E._campaign = lambda t: self.camps.get(t)
        E._card = lambda ec: self.cards.get(ec)
        E._binding_package = lambda t: self.bindings.get(t)

    def tearDown(self):
        L.STORE, L.LOCK, U.STORE, RLN.REGISTRY_PATH, E._campaign, E._card, E._binding_package = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lineage(self, url, ec, rv, test="camp_1", profile="p1", complete=True, version="1"):
        data = json.loads(RLN.REGISTRY_PATH.read_text()) if RLN.REGISTRY_PATH.exists() else {"schema_version": "reel-lineage.v1", "records": []}
        data["records"].append({"profile_id": profile, "reel_url": RLN.canonical_url(url), "test_id": test, "test_version": version,
                                "strategy_cluster_id": "C5", "format_id": "Talking Head", "execution_concept_id": ec, "reel_variant_id": rv,
                                "published_at": "2026-10-01T10:00:00Z", "id": "RL-" + ec + rv, "status": "complete" if complete else "incomplete",
                                "score_eligible": complete, "missing": [] if complete else ["format_id"]})
        RLN.REGISTRY_PATH.write_text(json.dumps(data))

    def thesis(self, ecs=("EC1",), freeze=False, test="camp_1"):
        pkg = U.save_package({"thesis": "US-legible suburban casual"})
        lib = L.get(pkg["id"])
        lib = L.save_item(pkg["id"], "outfit", {"label": "white tee + jeans", "status": "approved"}, expected_revision=lib["revision"])
        lib = L.save_item(pkg["id"], "background", {"label": "US driveway", "status": "approved"}, expected_revision=lib["revision"])
        lib = L.save_item(pkg["id"], "presentation", {"label": "handheld POV"}, expected_revision=lib["revision"])
        ids = {f: lib["families"][f]["items"][0]["id"] for f in ("outfit", "background", "presentation")}
        for ec in ecs:
            lib = L.map_ec(pkg["id"], 1, ec, ids, expected_revision=lib["revision"])
        if freeze:
            with U.transaction() as d:
                d["packages"][0]["frozen_at"] = "2026-10-01T00:00:00Z"
        self.bindings[test] = {"id": pkg["id"], "version": 1}
        return pkg

    def rec(self, url=URL, us=35.0, reach=5000, basis="accounts_reached", age=72, test="camp_1", captured="2026-10-04T10:00:00Z", **kw):
        return {"profile_id": kw.pop("profile", "p1"), "reel_url": url, "test_id": test,
                "reading": {"captured_at": captured, "us_pct": us, "reach": reach, "read_age_hours": age, "geo_basis": basis, "source": "test"}, **kw}

    def full(self, **kw):
        self.lineage(kw.get("url", URL), "EC1", "EC1-RV-1", test=kw.get("test", "camp_1"), profile=kw.get("profile", "p1"))
        return E.ingest(self.rec(**kw), actor="t")


class Threshold(Base):
    def test_exactly_30_is_history_not_library(self):
        self.thesis()
        r = self.full(us=30.0)
        self.assertFalse(r["eligibility"]["positive"])
        self.assertIn("not_above_positive_threshold", r["eligibility"]["reasons"])
        self.assertEqual(E.history()["total"], 1)                       # kept for diagnosis
        self.assertEqual(E.positive_library()["combinations"], [])

    def test_just_above_30_is_positive(self):
        self.thesis()
        r = self.full(us=30.01)
        self.assertTrue(r["eligibility"]["positive"], r["eligibility"]["reasons"])
        self.assertEqual(len(E.positive_library()["combinations"]), 1)


class Geography(Base):
    def test_missing_geography_is_unknown_not_zero(self):
        self.thesis()
        r = self.full(us=None)
        self.assertIsNone(r["eligibility"]["usr"])
        self.assertIn("geography_missing", r["eligibility"]["reasons"])
        self.assertNotIn("not_above_positive_threshold", r["eligibility"]["reasons"])

    def test_hand_reading_needs_owner_confirmation(self):
        self.thesis()
        r = self.full(basis="owner_hand_reading")
        self.assertIn("geography_basis_unverified", r["eligibility"]["reasons"])
        with self.assertRaises(PermissionError):
            E.review("p1", URL, actor="dot", basis_verified=True, owner=False)
        v = E.review("p1", URL, actor="Vincent", basis_verified=True, owner=True)
        self.assertTrue(v["eligibility"]["positive"], v["eligibility"]["reasons"])

    def test_read_age_and_publication_required(self):
        self.thesis()
        r = self.full(age=None)
        self.assertIn("read_age_undeclared", r["eligibility"]["reasons"])


class Assets(Base):
    def test_unknown_assets_are_incomplete_never_fabricated(self):
        self.lineage(URL, "EC2", "EC2-RV-1")
        r = E.ingest(self.rec(), actor="t")
        self.assertIn("assets_incomplete", r["eligibility"]["reasons"])
        el = r["entry"]["elements"]
        self.assertFalse(el["outfit"]["known"])
        self.assertIsNone(el["outfit"]["value"])
        self.assertFalse(el["language"]["known"])                       # "UNVERIFIED" on the card stays unknown
        self.assertEqual(el["language"]["source_ref"]["url"], SRC["url"])

    def test_tracking_must_be_valid(self):
        self.thesis()
        self.lineage(URL, "EC1", "EC1-RV-1", complete=False)
        r = E.ingest(self.rec(), actor="t")
        self.assertIn("tracking_unverified", r["eligibility"]["reasons"])


class SixElements(Base):
    def test_all_six_shown_adjustable_highlighted_locked_from_source(self):
        self.thesis()
        r = self.full()
        disp = r["entry"]["elements_display"]
        self.assertEqual([d["element"] for d in disp], ["outfit", "background", "presentation", "language", "music", "cta"])
        self.assertTrue(all(d["highlight"] and d["adjustable"] for d in disp[:3]))
        self.assertTrue(all(d["locked"] and not d["adjustable"] for d in disp[3:]))
        self.assertEqual(r["entry"]["elements"]["outfit"]["value"], "white tee + jeans")
        self.assertEqual(r["entry"]["elements"]["language"]["value"], "English (US), spoken")
        self.assertEqual(r["entry"]["elements"]["cta"]["source_ref"]["url"], SRC["url"])
        combo = E.positive_library()["combinations"][0]
        self.assertTrue(any("language, audio and CTA" in n for n in combo["notes"]))
        self.assertEqual(len(combo["evidence"][0]["elements"]), 6)

    def test_locked_element_needs_source_reference(self):
        self.lineage(URL, "EC9", "EC9-RV-1")
        with self.assertRaises(ValueError):
            E.ingest({**self.rec(), "elements": {"cta": {"value": "DM me"}}}, actor="t")
        r = E.ingest({**self.rec(), "elements": {"cta": {"value": "DM me", "source_ref": {"url": SRC["url"]}}}}, actor="t")
        self.assertEqual(r["entry"]["elements"]["cta"]["value"], "DM me")


class Idempotency(Base):
    def test_duplicate_ingestion_is_a_no_op(self):
        self.thesis()
        self.full()
        again = E.ingest(self.rec(), actor="t")
        self.assertFalse(again["created"])
        self.assertFalse(again["changed"])
        self.assertEqual(len(again["entry"]["readings"]), 1)
        self.assertEqual(E.history()["total"], 1)

    def test_later_reading_appends_history_one_entry(self):
        self.thesis()
        self.full(us=33, captured="2026-10-04T10:00:00Z")
        r = E.ingest(self.rec(us=36, captured="2026-10-05T10:00:00Z"), actor="t")
        self.assertEqual(len(r["entry"]["readings"]), 2)
        self.assertEqual(r["entry"]["current_reading"]["us_pct"], 36)
        self.assertEqual(sorted(x["status"] for x in r["entry"]["readings"]), ["current", "superseded"])


class Corrections(Base):
    def test_correction_below_threshold_flags_no_longer_eligible(self):
        self.thesis()
        self.full(us=40)
        r = E.ingest(self.rec(us=25), actor="owner")                 # same read time, new numbers = correction
        self.assertTrue(r["entry"]["flags"]["corrected"])
        self.assertTrue(r["entry"]["flags"]["no_longer_eligible"])
        self.assertIn("corrected", [x["status"] for x in r["entry"]["readings"]])
        self.assertEqual(E.positive_library()["combinations"], [])
        self.assertEqual(E.history()["total"], 1)

    def test_removed_post_leaves_library_stays_in_history(self):
        self.thesis()
        self.full()
        v = E.review("p1", URL, actor="dot", removed=True)
        self.assertIn("post_removed", v["eligibility"]["reasons"])
        self.assertTrue(v["flags"]["no_longer_eligible"])


class Versions(Base):
    def test_frozen_mapping_never_rewritten(self):
        pkg = self.thesis(freeze=True)
        lib = L.get(pkg["id"])
        with self.assertRaises(L.Conflict):
            L.map_ec(pkg["id"], 1, "EC1", {f: lib["families"][f]["items"][0]["id"] for f in ("outfit", "background")}, expected_revision=lib["revision"])

    def test_fork_records_predecessor_reason_changed_and_held(self):
        pkg = self.thesis(freeze=True)
        out = E.fork_version(pkg["id"], reason="USR 24% in camp_1", changed_families=["outfit"], actor="Scarlett")
        self.assertEqual(out["package"]["version"], 2)
        meta = L.get(pkg["id"])["version_meta"]["2"]
        self.assertEqual(meta["predecessor"], {"id": pkg["id"], "version": 1})
        self.assertEqual(meta["changed_families"], ["outfit"])
        self.assertEqual(meta["held_constants"], ["background", "presentation", "language", "music", "cta"])

    def test_locked_elements_can_never_be_changed_families(self):
        pkg = self.thesis(freeze=True)
        for fam in ("cta", "language", "music"):
            with self.assertRaises(ValueError):
                E.fork_version(pkg["id"], reason="x", changed_families=[fam], actor="Scarlett")

    def test_outfit_background_consistent_across_ec_rvs(self):
        self.lineage(URL, "EC5", "EC5-RV-1")
        self.lineage(URL2, "EC5", "EC5-RV-2")
        src = {"source_ref": {"url": SRC["url"]}}
        E.ingest({**self.rec(), "elements": {"outfit": "red dress", "background": "beach"}}, actor="t")
        with self.assertRaises(L.Conflict):
            E.ingest({**self.rec(url=URL2), "elements": {"outfit": "blue jeans", "background": "beach"}}, actor="t")


class Lineage(Base):
    def test_stage_and_v1_v2_separation(self):
        self.thesis(test="camp_2")
        self.lineage(URL, "EC1", "EC1-RV-1", test="camp_2", version="2")
        r = E.ingest(self.rec(test="camp_2"), actor="t")
        self.assertEqual(r["entry"]["context"]["stage"], "stage_a")
        self.assertEqual(r["entry"]["context"]["evidence_version"], "V2")
        self.lineage(URL2, "EC1", "EC1-RV-2", test="camp_1")
        self.bindings["camp_1"] = self.bindings["camp_2"]
        q = E.ingest(self.rec(url=URL2, test="camp_1"), actor="t")
        self.assertEqual(q["entry"]["context"]["stage"], "qualification")
        self.assertEqual(q["entry"]["context"]["evidence_version"], "V1")


class Ranking(Base):
    def test_tiny_reach_does_not_outrank_and_cross_cluster_is_experimental(self):
        self.thesis()
        self.full(url=URL, us=80, reach=40)                           # tiny reach, huge %
        lib = E.positive_library()["combinations"][0]
        self.assertEqual(lib["strength"], "one Reel only: a lead, not proven")
        self.assertLess(lib["usr_lower_bound_95"], 80)
        self.assertEqual(E.positive_library(cluster="C2")["combinations"], [])
        other = E.positive_library(cluster="C2", include_other_clusters=True)["combinations"][0]
        self.assertTrue(other["experimental"])
        self.assertTrue(any("Experimental" in n for n in other["notes"]))


class Boundaries(Base):
    def test_never_touches_tests_generation_or_publishing(self):
        import inspect
        src = inspect.getsource(E)
        for forbidden in ("save_campaign", "set_campaign", "bind_test", "approve(", "dispatch(", ".publish(", "schedule(", "repairs_used"):
            self.assertNotIn(forbidden, src.split('"""', 2)[2], forbidden)
        self.thesis()
        before = json.dumps(self.camps, sort_keys=True)
        self.full()
        self.assertEqual(json.dumps(self.camps, sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
