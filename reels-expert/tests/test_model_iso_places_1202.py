"""C-LH37 (decision D06, Dec 2 2026): the model mix-up guard has a mode per place.

Posts (reel_post, carousel_post, adspower_post) enforce now; face checks stay "log" until their callers pass the model.
One switch file (state/model_iso.json): "mode" is the default for every place (and what the bridge map carries);
"places" overrides it per place. A broken switch still fails closed.
  P1 a place set to enforce refuses and logs with mode enforce; a place left on the default only logs and goes on
  P2 no "places" = the old single switch, unchanged
  P3 a place with an unknown mode = enforce for that place only (a broken safety switch fails closed)
  P4 "places" that is not an object = enforce everywhere, with "broken" saying why
  P5 mode() with no place is the default mode (the bridge map's "mode" does not change)
  P6 a real caller: a face check with no model set (models.face_refs) is logged and goes on while posts enforce,
     and is refused (NoModel) once face_check itself is switched to enforce
  P7 report() names the mode of each place
Everything is temp (switch, log, models); nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_model_iso_places_1202
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="iso-places-"))
for k, sub in (("MODELS_STATE_DIR", "models"), ("MODEL_ISO_STATE_DIR", "iso"), ("MODELS_REFS_ROOT", "refs")):
    (TMP / sub).mkdir()
    os.environ[k] = str(TMP / sub)
os.environ["MODEL_ISO_QUEUE_DB"] = str(TMP / "queue.sqlite")
os.environ["MODEL_ISO_BRIDGE_LOG"] = str(TMP / "bridge_iso.jsonl")
(TMP / "models" / "models.json").write_text(json.dumps({
    "models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state", "refs": {}},
               "M2": {"id": "M2", "name": "Vivian", "status": "draft", "offer_source": "own", "refs": {}}},
    "accounts": {"ig_s": {"model": "M1"}}, "default": "M1"}))
(TMP / "models" / "accounts.json").write_text(json.dumps({"profiles": [{"id": "ig_s", "platform": "instagram"}]}))
sys.path.insert(0, str(REPO / "core"))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


MI = _load("model_iso", "core/model_iso.py")
MD = _load("models", "core/models.py")
LIVE_LOG = (REPO / "state" / "model_iso_log.jsonl").resolve()


def _switch(obj):
    MI.CONFIG.write_text(json.dumps(obj) if not isinstance(obj, str) else obj)


def _log_rows():
    try:
        return [json.loads(x) for x in MI.LOG.read_text().splitlines() if x.strip()]
    except OSError:
        return []


class Places(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(MI.LOG.resolve(), LIVE_LOG, "the test must never write the live guard log")
        self.assertTrue(str(MI.LOG).startswith(str(TMP)))
        if MI.LOG.exists():
            MI.LOG.unlink()

    def test_p1_post_place_enforces_face_place_logs(self):
        _switch({"mode": "log", "places": {"reel_post": "enforce", "carousel_post": "enforce"}})
        self.assertFalse(MI.flag("reel_post", "Scarlett's Reel on Vivian's account", account="ig_v"))
        self.assertFalse(MI.flag("carousel_post", "wrong model", account="ig_v"))
        self.assertTrue(MI.flag("face_check", "a face check ran with no model set", refs="x"))
        rows = _log_rows()
        self.assertEqual([(r["where"], r["mode"]) for r in rows],
                         [("reel_post", "enforce"), ("carousel_post", "enforce"), ("face_check", "log")])

    def test_p2_no_places_is_the_old_single_switch(self):
        _switch({"mode": "log"})
        self.assertTrue(MI.flag("reel_post", "x"))
        _switch({"mode": "enforce"})
        self.assertFalse(MI.flag("face_check", "x"))
        _switch({"mode": "off", "places": {}})
        self.assertTrue(MI.flag("reel_post", "x"))
        self.assertEqual(len(_log_rows()), 2)   # off writes nothing

    def test_p3_unknown_place_mode_fails_closed_for_that_place_only(self):
        _switch({"mode": "log", "places": {"reel_post": "enforced"}})
        self.assertEqual(MI.mode("reel_post"), "enforce")
        self.assertEqual(MI.mode("face_check"), "log")
        self.assertFalse(MI.flag("reel_post", "x"))
        self.assertTrue(MI.flag("face_check", "x"))

    def test_p4_places_not_an_object_is_broken_and_enforces(self):
        _switch({"mode": "log", "places": ["reel_post"]})
        c = MI.config()
        self.assertEqual(c["mode"], "enforce")
        self.assertIn("places", c.get("broken", ""))
        self.assertEqual(MI.mode("face_check"), "enforce")

    def test_p5_default_mode_is_unchanged_for_the_bridge_map(self):
        _switch({"mode": "log", "places": {"reel_post": "enforce", "carousel_post": "enforce"}})
        self.assertEqual(MI.mode(), "log")

    def test_p6_real_caller_face_refs_follows_its_own_place(self):
        _switch({"mode": "log", "places": {"reel_post": "enforce", "carousel_post": "enforce"}})
        self.assertIsNone(MD.current())
        self.assertEqual(MD.face_refs(("/x/identity.jpg",)), ("/x/identity.jpg",))   # logged, goes on
        self.assertEqual([r["where"] for r in _log_rows()], ["face_check"])
        _switch({"mode": "log", "places": {"reel_post": "enforce", "face_check": "enforce"}})
        with self.assertRaises(MD.NoModel):
            MD.face_refs(("/x/identity.jpg",))
        with MD.working_for("M1"):   # a caller that names the model is never refused and writes nothing
            self.assertEqual(MD.face_refs(("/x/identity.jpg",)), ("/x/identity.jpg",))
        self.assertEqual(len(_log_rows()), 2)

    def test_p7_report_names_each_place(self):
        _switch({"mode": "log", "places": {"reel_post": "enforce"}})
        r = MI.report()
        self.assertEqual(r["mode"], "log")
        self.assertEqual(r["places"].get("reel_post"), "enforce")
        self.assertEqual(r["places"].get("face_check"), "log")


if __name__ == "__main__":
    unittest.main()
