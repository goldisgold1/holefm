"""v276 (release4-1202) F19 item tests. RED on the live core, GREEN on the staged core (/root/v276_native/core).
Stores are temp files (carousel_intelligence.REGISTRY_PATH, carousel_plan.load_registry patched); nothing live is written.
Run: /home/admin/reels-expert/.venv/bin/python -B -I /root/v276/test_f19.py <core dir>   (installed as tests/test_f19_carousel_brand_1202.py)"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_HOME = Path(__file__).resolve().parent.parent   # the repo, when this runs as tests/test_f19_carousel_brand_1202.py
APP = _HOME if (_HOME / "core" / "carousel_ofm.py").is_file() else Path("/home/admin/reels-expert")
CORE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir() else APP / "core"   # repo copy: its own core
TMP = Path(tempfile.mkdtemp(prefix="v276f19-"))
sys.dont_write_bytecode = True
sys.path[:0] = [str(CORE), str(APP / "core")]
import carousel_ofm as CO  # noqa: E402
import brand_assets as BA  # noqa: E402
import carousel_intelligence as CI  # noqa: E402
import carousel_plan as CP  # noqa: E402
import label_clusters as LC  # noqa: E402

for m in (CO, BA, CI):
    assert Path(m.__file__).resolve().parent == CORE.resolve(), m.__file__
ROW = {"id": "p1", "ec_id": "EC-DRAFT-F19", "reach": 1000}


def row(n):
    return {**ROW, "id": f"p{n}"}


class CarouselOfm(unittest.TestCase):
    def test_brand_core_is_not_a_fixed_part(self):
        self.assertNotIn("Brand Core", CO.MUST_STAY_FIXED)
        self.assertIn("model look (USR look store)", CO.MUST_STAY_FIXED)
        self.assertNotIn("Brand Core", json.dumps(CO.generation_blueprint("stage_a")))

    def test_a_pvr_miss_gets_the_lesson_path_never_a_v4_package(self):
        self.assertNotIn("PVR", CO.NEXT_PACKAGE)
        r = CO._result("stage_a", "BELOW_TARGET", "X", "y", first_failed_kpi="PVR")
        self.assertIn("lesson", r["next_package"]["kind"])
        self.assertIsNone(r["next_package"]["version"])
        self.assertEqual(CO._result("stage_a", "BELOW_TARGET", "X", "y", first_failed_kpi="USR")["next_package"]["version"], "V3")

    def test_a_stage_a_carousel_test_is_one_post(self):
        m = CO.apply_post({}, row(1), stage="stage_a")
        with self.assertRaises(ValueError) as cm:
            CO.apply_post(m, row(2), stage="stage_a")
        self.assertIn("one post", str(cm.exception))
        self.assertEqual(len(CO.apply_post(m, {**row(1), "reach": 2000}, stage="stage_a")["posts"]), 1)   # an edit is not a new post
        with self.assertRaises(ValueError):
            CO.apply_post(m, row(2), stage="usr_repair")

    def test_a_production_window_is_six_posts(self):
        m = {}
        for n in range(1, 7):
            m = CO.apply_post(m, row(n), stage="production")
        with self.assertRaises(ValueError):
            CO.apply_post(m, row(7), stage="production")

    def test_no_stage_keeps_the_old_cap(self):
        m = {}
        for n in range(1, 11):
            m = CO.apply_post(m, row(n))
        with self.assertRaises(ValueError):
            CO.apply_post(m, row(11))


class BrandAssets(unittest.TestCase):
    def test_errors_and_help_say_model_look_record(self):
        for bad in (None, {"id": "x"}):
            with self.assertRaises(ValueError) as cm:
                BA.normalize_core(bad)
            self.assertNotIn("Brand Core", str(cm.exception))
            self.assertIn("model look record", str(cm.exception))
        self.assertNotIn("Brand Core", BA.__doc__ or "")

    def test_no_brand_core_words_left_in_the_file(self):
        self.assertNotIn("brand core", Path(BA.__file__).read_text(encoding="utf-8").lower())


class BackDoor(unittest.TestCase):
    def setUp(self):
        self.reg = TMP / "carousel_intelligence.json"
        self.reg.write_text(json.dumps({"schema_version": "carousel-intelligence.v1", "records": [], "clusters": [
            {"id": "CC1", "label": "Mirror outfit dump", "evidence_domain": "carousel"}]}))
        self.ps = [mock.patch.object(CI, "REGISTRY_PATH", self.reg),
                   mock.patch.object(CP, "load_registry", lambda: {"clusters": {"CC1": {
                       "cluster_id": "CC1", "name": "Mirror outfit dump", "format": "mirror_outfit_dump",
                       "description": "mirror selfies outfit dump", "status": "confirmed"}}})]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()

    def n(self):
        return len(json.loads(self.reg.read_text())["clusters"])

    def test_verticals_mode_refuses_a_new_carousel_cluster(self):
        with mock.patch.object(LC, "_vt_mode", lambda: "verticals"):
            with self.assertRaises(ValueError) as cm:
                CI.create_cluster({"label": "Gym mirror flex"})
        self.assertIn("R-CLUSTER-BIRTH", str(cm.exception))
        self.assertEqual(self.n(), 1)

    def test_a_duplicate_returns_the_existing_id_and_creates_nothing(self):
        with mock.patch.object(LC, "_vt_mode", lambda: None):
            r = CI.create_cluster({"label": "Mirror outfit dump", "format": "mirror_outfit_dump", "original_pattern": "mirror selfies outfit dump"})
        self.assertEqual((r.get("created"), r.get("duplicate_of"), r["cluster"]["id"]), (False, "CC1", "CC1"))
        self.assertEqual(self.n(), 1)

    def test_a_new_cluster_outside_verticals_mode_is_created_as_before(self):
        with mock.patch.object(LC, "_vt_mode", lambda: None):
            r = CI.create_cluster({"label": "Kitchen cooking date night recipe"})
        self.assertEqual(r["cluster"]["id"], "CC2")
        self.assertEqual(self.n(), 2)

    def test_the_image_pack_error_has_no_brand_core(self):
        with self.assertRaises(ValueError) as cm:
            CI.build_image_pack({"schema_version": "carousel-storyboard.v1", "slides": [{}]}, {"status": "draft"})
        self.assertNotIn("Brand Core", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=1)
