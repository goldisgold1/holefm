"""face-lock-1130 core/identity_lock: the face/body fingerprint check before a paid render, behind state/identity_lock_check.on.
  I1 switch OFF (default) = go on, nothing read (even with no record and a broken registry)
  I2 ON + no record = hold with a plain reason
  I3 ON + recorded and unchanged = go on; a wardrobe-only core change = go on
  I4 ON + one reference picture changed / removed / added = hold naming the picture
  I5 ON + her identity words changed in the Brand Core = hold
Temp state, temp refs and temp registry only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core")]
import brand_assets as BA  # noqa: E402
import identity_lock as IL  # noqa: E402
import models as MD  # noqa: E402


class IdentityLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.refs = t / "refs"
        self.refs.mkdir()
        (self.refs / "identity.jpg").write_bytes(b"face")
        (self.refs / "body_sheet.png").write_bytes(b"body")
        (self.refs / "refs.json").write_text("{}")   # not a picture: ignored
        (t / "models.json").write_text(json.dumps({"v": 1, "default": "M1", "models": {
            "M1": {"name": "Live", "status": "live", "character_id": "ama", "brand_core": "BC-LIVE", "offer_source": "business_state"}}}))
        self.reg = t / "brand_cores.json"
        self.core = {"id": "BC-LIVE", "character_id": "ama", "identity_version": "v1",
                     "never_change_without_instruction": ["long honey-brown hair with bangs"],
                     "assets": [{"id": "face", "role": "identity", "path": str(self.refs / "identity.jpg"), "status": "approved"},
                                {"id": "dress", "role": "wardrobe", "path": "refs/dress.png", "status": "approved"}]}
        self.reg.write_text(json.dumps({"cores": [self.core]}))
        self.p = [mock.patch.object(IL, "STATE", t), mock.patch.object(MD, "STATE", t),
                  mock.patch.object(MD, "REFS_ROOT", self.refs), mock.patch.object(BA, "REGISTRY_PATH", self.reg),
                  mock.patch.object(BA, "_configured_default", lambda: None)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()
        self.tmp.cleanup()

    def on(self):
        IL.switch_path().write_text("on")

    def save_core(self, **change):
        self.reg.write_text(json.dumps({"cores": [{**self.core, **change}]}))

    def test_i1_off_by_default(self):
        self.reg.write_text("not json")
        self.assertEqual((True, "off"), IL.check())
        self.assertFalse(IL.record_path().exists())

    def test_i2_on_without_record_holds(self):
        self.on()
        ok, why = IL.check()
        self.assertFalse(ok)
        self.assertIn("no recorded", why)

    def test_i3_recorded_same_goes_on(self):
        self.on()
        IL.record("M1", by="test")
        self.assertEqual((True, "same face and body as recorded"), IL.check())
        self.save_core(assets=[self.core["assets"][0], {**self.core["assets"][1], "path": "refs/red.png"}])
        self.assertTrue(IL.check()[0])

    def test_i4_picture_changed_removed_added(self):
        self.on()
        IL.record("M1")
        (self.refs / "body_sheet.png").write_bytes(b"another body")
        ok, why = IL.check()
        self.assertFalse(ok)
        self.assertIn("body_sheet.png changed", why)
        (self.refs / "body_sheet.png").write_bytes(b"body")
        self.assertTrue(IL.check()[0])
        (self.refs / "body_sheet.png").unlink()
        self.assertIn("missing", IL.check()[1])
        (self.refs / "body_sheet.png").write_bytes(b"body")
        (self.refs / "face_new.jpg").write_bytes(b"new")
        self.assertIn("new reference picture face_new.jpg", IL.check()[1])

    def test_i5_identity_words_changed(self):
        self.on()
        IL.record("M1")
        self.save_core(never_change_without_instruction=["short black hair"])
        ok, why = IL.check()
        self.assertFalse(ok)
        self.assertIn("identity record", why)


if __name__ == "__main__":
    unittest.main()
