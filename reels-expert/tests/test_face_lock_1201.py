"""facelock-1201 (owner rule: a live model's face and body never change; audit pG, Dec 1 2026).

1a usr_frame.set_config refuses a face_ref / identity_ref that is not the locked file.
1b before a render the locked pictures are checked against refs.json (usr_frame first-frame step, higgsfield_step video rows and
   first-frame rows); a mismatch holds the render and raises ONE owner card.
1c the first model's missing locked picture stops her video render instead of being silently dropped.
Each fault is caused on purpose on a temp copy of the lock (small stand-in pictures + their own refs.json): a swapped path, a
changed picture, a missing picture. Temp state only; the card helper is a stub; no network, no paid call.
Usage (repo root): .venv/bin/python -m unittest tests.test_face_lock_1201 -v"""
import contextlib
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
TMP = Path(tempfile.mkdtemp(prefix="facelock-test-"))
LOCK = TMP / "refs"
os.environ["REF_LOCK_DIR"] = str(LOCK)                       # read when core/ref_lock is imported
os.environ["REF_LOCK_STATE"] = str(TMP / "ref_lock.json")    # its memory of raised cards
PICS = ("identity.jpg", "face_close.jpg", "body_sheet.png", "body_front.png")
IDN, FACE, SHEET = (str(LOCK / n) for n in PICS[:3])
HELD = "awaiting_ref_lock"
READY = "awaiting_higgsfield_generation"


def make_lock():
    shutil.rmtree(LOCK, ignore_errors=True)
    LOCK.mkdir(parents=True)
    files = []
    for i, n in enumerate(PICS):
        b = (f"stand-in picture {n} ".encode() * 50) + bytes([i])
        (LOCK / n).write_bytes(b)
        files.append({"file": n, "path": str(LOCK / n), "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)})
    (LOCK / "refs.json").write_text(json.dumps({"identity_version": "test", "files": files}))
    Path(os.environ["REF_LOCK_STATE"]).unlink(missing_ok=True)


def change(name):     # fault: a locked picture's bytes change
    p = LOCK / name
    p.write_bytes(p.read_bytes() + b"x")


def remove(name):     # fault: a locked picture is missing
    (LOCK / name).unlink()


class Cards:
    """Stand-in for the card helper (same call as core/stop_alarms makes)."""
    def __init__(self):
        self.made = []

    def __call__(self, kind, owner, title, body, tid, key, live, links_ok=True, notice=False):
        self.made.append({"kind": kind, "owner": owner, "title": title, "body": body, "key": key, "live": live})
        return {"id": f"card-{len(self.made)}"}


def install_cards(case):
    """Every hold in these tests goes to a stub: never the live board."""
    cards = Cards()
    try:
        import ref_lock as RL
    except ImportError:   # before the build: no module, so no card can be raised (the tests that need one fail)
        return cards
    p = mock.patch.object(RL, "CARD", cards)
    p.start()
    case.addCleanup(p.stop)
    return cards


# ------------------------------------------------------------------------------------------------ the lock check itself
class RefLockCheck(unittest.TestCase):
    def setUp(self):
        make_lock()
        import ref_lock as RL
        self.RL = RL

    def test_intact_lock_has_no_problems(self):
        self.assertEqual(self.RL.problems([IDN, FACE]), [])

    def test_changed_picture_is_named(self):
        change("face_close.jpg")
        found = self.RL.problems([IDN, FACE])
        self.assertTrue(any("face_close.jpg" in f and "changed" in f for f in found), found)

    def test_changed_body_picture_is_named(self):
        change("body_front.png")
        self.assertTrue(any("body_front.png" in f for f in self.RL.problems([IDN])))

    def test_missing_picture_is_named(self):
        remove("body_sheet.png")
        self.assertTrue(any("body_sheet.png" in f and "missing" in f for f in self.RL.problems([IDN])))

    def test_unreadable_lock_record_is_a_problem_not_fine(self):
        (LOCK / "refs.json").write_text("{")
        self.assertTrue(self.RL.problems([IDN]))

    def test_same_bytes_outside_the_lock_are_refused(self):
        other = TMP / "elsewhere_face.jpg"
        shutil.copyfile(LOCK / "face_close.jpg", other)
        found = self.RL.problems([IDN, str(other)])
        self.assertTrue(any("elsewhere_face.jpg" in f for f in found), found)

    def test_empty_path_is_a_problem(self):
        self.assertTrue(self.RL.problems([IDN, ""]))

    def test_a_rewrite_after_a_good_check_is_seen(self):
        self.assertEqual(self.RL.problems([IDN]), [])
        change("identity.jpg")
        self.assertTrue(any("identity.jpg" in f for f in self.RL.problems([IDN])))

    def test_config_refusal(self):
        self.assertIsNone(self.RL.config_refusal("face_ref", FACE))
        self.assertIsNone(self.RL.config_refusal("identity_ref", IDN))
        self.assertTrue(self.RL.config_refusal("face_ref", str(TMP / "other_woman.jpg")))
        self.assertTrue(self.RL.config_refusal("face_ref", IDN))        # the other locked picture is not her face close-up
        self.assertTrue(self.RL.config_refusal("identity_ref", ""))
        self.assertIsNone(self.RL.config_refusal("score_wait_min", 30))  # not a picture key

    def test_one_card_per_fault(self):
        cards = Cards()
        change("identity.jpg")
        f1 = self.RL.problems([IDN])
        self.RL.hold(f1, "test", card=cards)
        self.RL.hold(f1, "test", card=cards)
        self.assertEqual(len(cards.made), 1)
        self.assertEqual(cards.made[0]["owner"], "ceo")
        self.assertIn("identity.jpg", cards.made[0]["body"])
        remove("face_close.jpg")                                  # a second, different fault: its own card
        self.RL.hold(self.RL.problems([IDN]), "test", card=cards)
        self.assertEqual(len(cards.made), 2)

    def test_a_card_that_failed_is_tried_again(self):
        def board_down(*a, **k):
            raise RuntimeError("board down")
        change("identity.jpg")
        found = self.RL.problems([IDN])
        self.RL.hold(found, "test", card=board_down)             # never raises: the render stays held either way
        cards = Cards()
        self.RL.hold(found, "test", card=cards)
        self.assertEqual(len(cards.made), 1)

    def test_a_fault_that_comes_back_gets_a_new_card(self):
        cards = Cards()
        remove("face_close.jpg")
        self.RL.hold(self.RL.problems([IDN]), "test", card=cards)
        make_lock()                                               # put back: the lock is intact, the outage ends
        self.assertEqual(self.RL.problems([IDN]), [])
        self.RL.ok()
        remove("face_close.jpg")                                  # the same fault again, weeks later
        self.RL.hold(self.RL.problems([IDN]), "test", card=cards)
        self.assertEqual(len(cards.made), 2)

    def test_card_call_matches_the_real_helper(self):            # the stub must not hide a wrong call shape
        import inspect
        import auto_verdict as AV
        seen = []
        change("identity.jpg")
        self.RL.hold(self.RL.problems([IDN]), "test", card=lambda *a, **k: seen.append((a, k)) or {"id": "x"})
        inspect.signature(AV._card).bind(*seen[0][0], **seen[0][1])   # TypeError if the call does not fit auto_verdict._card
        self.assertEqual(seen[0][0][:2], ("custom", "ceo"))
        self.assertIs(seen[0][0][6], True)                        # live
        self.assertTrue(seen[0][0][5].startswith("facelock-"))   # key


# ------------------------------------------------------------------------------------------------ 1a: the config tool
class SetConfigRefusesSwappedPictures(unittest.TestCase):
    def setUp(self):
        make_lock()
        install_cards(self)
        import usr_frame as UF
        self.UF = UF
        d = Path(tempfile.mkdtemp(dir=TMP))
        for name, val in (("STORE", d / "usr_frame.json"), ("LOCK", d / ".usr_frame.lock"), ("KICK", d / "kick.json")):
            p = mock.patch.object(UF, name, val)
            p.start()
            self.addCleanup(p.stop)

    def set(self, patch):
        return self.UF.set_config(patch, owner_instruction="Vincent: test line", by="test", request_id="r1", reason="test")

    def test_swapped_face_ref_is_refused(self):
        with self.assertRaises(self.UF.Refused):
            self.set({"face_ref": str(TMP / "other_woman.jpg")})
        self.assertNotEqual(self.UF.config().get("face_ref"), str(TMP / "other_woman.jpg"))

    def test_swapped_identity_ref_is_refused(self):
        with self.assertRaises(self.UF.Refused):
            self.set({"identity_ref": str(TMP / "other_woman.jpg")})

    def test_the_other_locked_picture_is_refused(self):
        with self.assertRaises(self.UF.Refused):
            self.set({"face_ref": IDN})

    def test_locked_paths_are_accepted(self):
        self.set({"face_ref": FACE, "identity_ref": IDN})
        self.assertEqual(self.UF.config()["face_ref"], FACE)

    def test_other_keys_still_work(self):
        self.set({"score_wait_min": 40})
        self.assertEqual(self.UF.config()["score_wait_min"], 40)


# ------------------------------------------------------------------------------------------------ 1b: first-frame step
class FirstFrameStepHolds(unittest.TestCase):
    def setUp(self):
        make_lock()
        self.cards = install_cards(self)
        import usr_frame as UF
        self.UF = UF
        self.d = Path(tempfile.mkdtemp(dir=TMP))
        self.write_store({"identity_ref": IDN, "face_ref": FACE})
        self.calls = []
        stubs = {"STORE": self.d / "usr_frame.json", "LOCK": self.d / ".usr_frame.lock", "KICK": self.d / "kick.json",
                 "_take_frame_picks": lambda log=print: 0, "_final_backfill": lambda cfg, log=print: 0,
                 "_camera_checks": lambda log=print: 0, "_face_checks": lambda cfg, log=print: 0,
                 "reconcile_late": lambda log=print: 0, "_timeouts": lambda cfg, log=print: 0, "_mirror_vault": lambda d: 0,
                 "sync_reads": lambda log=print: 0, "_cards": lambda cfg, log=print: 0, "write_gate": lambda log=print: 0,
                 "providers_status": lambda: {}, "_generate": lambda au, cfg, log=print: self.calls.append(au["audit_id"])}
        for name, val in stubs.items():
            p = mock.patch.object(UF, name, val)
            p.start()
            self.addCleanup(p.stop)

    def write_store(self, cfg, n=1):
        UF_store = {"schema": "usr-frame.v1", "config": cfg, "config_history": [], "remakes": {}, "counters": {},
                    "analyst_card": {"open": None, "history": []}, "log": [],
                    "audits": {f"UFA-{i}": {"audit_id": f"UFA-{i}", "ec_id": f"EC-{i}", "status": "queued_generation",
                                            "created_at": f"2026-12-01T00:00:0{i}Z", "attempts": []} for i in range(1, n + 1)}}
        (self.d / "usr_frame.json").write_text(json.dumps(UF_store))

    def status(self, aid="UFA-1"):
        return json.loads((self.d / "usr_frame.json").read_text())["audits"][aid]["status"]

    def run_once(self):
        return self.UF.run(log=lambda *a: None)

    def test_intact_lock_makes_the_first_frame(self):
        self.run_once()
        self.assertEqual(self.calls, ["UFA-1"])
        self.assertEqual(self.cards.made, [])

    def test_changed_picture_holds_and_raises_one_card(self):
        change("face_close.jpg")
        self.run_once()
        self.run_once()
        self.assertEqual(self.calls, [], "a first frame was made with a changed locked picture")
        self.assertEqual(self.status(), "queued_generation")     # held, not skipped or failed
        self.assertEqual(len(self.cards.made), 1)
        self.assertIn("face_close.jpg", self.cards.made[0]["body"])

    def test_path_swapped_in_the_state_file_holds(self):     # bypassing set_config (state/ is world-writable)
        other = TMP / "other_woman.jpg"
        other.write_bytes(b"someone else")
        self.write_store({"identity_ref": IDN, "face_ref": str(other)})
        self.run_once()
        self.assertEqual(self.calls, [])
        self.assertTrue(self.cards.made and "other_woman.jpg" in self.cards.made[0]["body"])

    def test_missing_face_picture_holds(self):
        remove("face_close.jpg")
        self.run_once()
        self.assertEqual(self.calls, [], "a first frame was made without her face close-up")

    def test_picture_changed_during_a_run_holds_the_rest(self):
        self.write_store({"identity_ref": IDN, "face_ref": FACE}, n=2)

        def gen(au, cfg, log=print):
            self.calls.append(au["audit_id"])
            change("identity.jpg")                    # the picture changes right after the first edit
        with mock.patch.object(self.UF, "_generate", gen):
            self.run_once()
        self.assertEqual(self.calls, ["UFA-1"])
        self.assertEqual(self.status("UFA-2"), "queued_generation")
        self.assertEqual(len(self.cards.made), 1)


# ------------------------------------------------------------------------------------------------ 1b + 1c: video step
class _HiggsfieldStubs:
    def stub_higgsfield(self):
        import higgsfield_step as HS
        import models as _M
        import remake_ok as RO
        import source_pack as SP
        self.HS = HS
        src = TMP / "source.mp4"
        src.write_bytes(b"video")
        self.ref = TMP / "ref_pic.png"
        self.ref.write_bytes(b"frame")
        au = {"audit_id": "A1", "status": "pass", "ref_pic": str(self.ref), "final_attempt": True, "created_at": "2026-11-01",
              "person_pick": True}
        stubs = [(HS, "IDENTITY_REFS", (IDN, FACE, SHEET)),
                 (HS, "_card", lambda ec: {"source_url": "https://www.instagram.com/reel/CODE1/"}),
                 (HS, "_code", lambda u: "CODE1"), (HS, "_audit_for", lambda a, e, j: au), (HS, "_frame_score", lambda a: 99),
                 (HS, "_identity_gate", lambda rec, ref, mid: False), (HS, "paid_renders", lambda ec: []),
                 (HS, "render_cap", lambda ec: 2), (HS, "model_of", lambda p: None),   # None = the first model (M1)
                 (HS, "_prerender_gate", lambda rec, au, job: False), (HS, "legend_check", lambda *a, **k: None),
                 (HS, "take_check", lambda *a, **k: None), (HS, "no_text_check", lambda *a, **k: None),
                 (HS, "_ro", lambda: types.SimpleNamespace(find_media=lambda k: str(src))),
                 (HS, "_render_source", lambda *a, **k: {"model": "wan3_0", "why": "test", "duration": 10, "info": {"duration_s": 10.0},
                                                         "clip": str(src), "captions_left": [], "lock": None, "captions_removed": 0}),
                 (HS, "media_link", lambda p, ttl: {"url": "https://media.test/" + Path(p).name, "expires_at": "2099-01-01T00:00:00Z"}),
                 (_M, "working_for", lambda m: contextlib.nullcontext()), (RO, "check", lambda *a, **k: (True, "ok")),
                 (SP, "prompt_for", lambda *a, **k: "SERVER PROMPT " * 10), (SP, "row", lambda *a, **k: None)]
        for obj, name, val in stubs:
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.job = {"job_id": "J1", "payload": {"account": "a"}, "cards": [{"ec_id": "EC-1"}]}
        self.cfg = dict(HS.DEFAULTS, owner_ok_gate=False)


class VideoStepHolds(_HiggsfieldStubs, unittest.TestCase):
    def setUp(self):
        make_lock()
        self.cards = install_cards(self)
        self.stub_higgsfield()

    def prepare(self):
        return self.HS.prepare(self.job, {"ec_id": "EC-1"}, self.cfg, {}, True, log=lambda *a: None)

    def test_intact_lock_row_is_ready(self):
        r = self.prepare()
        self.assertEqual(r["status"], READY, r.get("message"))
        self.assertIn("face_close", r["links"])

    def test_changed_picture_holds_the_video(self):
        change("identity.jpg")
        r = self.prepare()
        self.assertEqual(r["status"], HELD, r.get("message"))
        self.assertFalse(r.get("links"))
        self.assertIn("identity.jpg", r["message"])

    def test_missing_locked_picture_holds_the_first_models_video(self):   # 1c: it was silently dropped and the render still ran
        remove("body_sheet.png")
        r = self.prepare()
        self.assertEqual(r["status"], HELD, r.get("message"))
        self.assertIn("body_sheet.png", r["message"])
        self.assertFalse(r.get("links"))

    def test_missing_picture_not_in_the_record_still_stops_the_video(self):   # 1c's own line, for a picture refs.json does not list
        rec = json.loads((LOCK / "refs.json").read_text())
        rec["files"] = [f for f in rec["files"] if f["file"] != "body_sheet.png"]
        (LOCK / "refs.json").write_text(json.dumps(rec))
        r = self.prepare()
        self.assertEqual(r["status"], HELD, "body_sheet.png is sent but is not a locked picture")
        remove("body_sheet.png")
        with mock.patch.object(self.HS, "_ref_lock", lambda used=(): []):   # the lock check passes: the count check must stop it
            r = self.prepare()
        self.assertEqual(r["status"], "awaiting_ref", r.get("message"))
        self.assertFalse(r.get("links"))

    def _other_model(self):
        other = TMP / "M2"
        other.mkdir(exist_ok=True)
        refs = []
        for n in ("identity.jpg", "face_close.jpg", "body_sheet.png"):
            (other / n).write_bytes(b"her own " + n.encode())
            refs.append(str(other / n))
        for name, val in (("model_of", lambda p: "M2"), ("identity_refs", lambda m=None: tuple(refs)),
                          ("brand_core", lambda m=None: {"id": "BC-2", "name": "Vivian", "hair": "dark hair", "model": "M2"})):
            p = mock.patch.object(self.HS, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_other_model_unchanged_while_the_lock_is_intact(self):
        self._other_model()
        self.assertEqual(self.prepare()["status"], READY)

    def test_other_model_held_while_the_live_lock_is_broken(self):   # design pick: a broken lock stops the line
        self._other_model()
        change("face_close.jpg")
        self.assertEqual(self.prepare()["status"], HELD)


class RenderRunHolds(_HiggsfieldStubs, unittest.TestCase):
    """higgsfield_step.run: a row that was ready before the fault is held, first-frame rows go out held, ONE card."""
    def setUp(self):
        make_lock()
        self.cards = install_cards(self)
        self.stub_higgsfield()
        HS = self.HS
        import usr_frame as UF
        d = Path(tempfile.mkdtemp(dir=TMP))
        self.snapshot = d / "out" / "jobs.json"
        ready = {"key": "J1|EC-1", "job_id": "J1", "ec_id": "EC-1", "status": READY, "message": "ready", "gates": HS.GATES_VERSION,
                 "links_expire_at": "2099-01-01T00:00:00Z", "ref_pic": str(self.ref), "links": {"ref_pic": "https://media.test/r"},
                 "prepared_at": "2026-12-01T00:00:00Z", "created_at": "2026-12-01T00:00:00Z"}
        (d / "hs.json").write_text(json.dumps({"schema": HS.SCHEMA, "config": {"enabled": True}, "records": {"J1|EC-1": ready},
                                               "log": []}))
        ff = {"key": "J1|EC-1|ff", "step": "first_frame", "job_id": "J1", "ec_id": "EC-1", "audit_id": "UFA-1", "status": READY,
              "message": "ready", "links": {"1_frame": "https://media.test/f"}, "params": {"model": "nano_banana_2_1"},
              "prepared_at": "2026-12-01T00:00:00Z", "created_at": "2026-12-01T00:00:00Z"}
        rf = types.SimpleNamespace(run=lambda log=print: {}, image_records=lambda audits, cfg, log=print: {ff["key"]: dict(ff)},
                                   variant_records=lambda cfg, log=print: {})
        si = types.SimpleNamespace(higgsfield_records=lambda cfg, log=print: {})
        self.ucfg = {"identity_ref": IDN, "face_ref": FACE, "send_face_ref": True, "enabled": True}
        stubs = [(HS, "STORE", d / "hs.json"), (HS, "LOCK", d / ".hs.lock"), (HS, "OUT_DIR", d / "out"), (HS, "SNAPSHOT", self.snapshot),
                 (HS, "_prerender_prepass", lambda log=print: None), (HS, "_identity_prepass", lambda log=print: None),
                 (HS, "_live_jobs", lambda: [self.job]), (HS, "_usr_audits", lambda: {}), (HS, "_usr_enabled", lambda: True),
                 (HS, "_ledger", lambda: []), (HS, "_job_states", lambda ids: {}), (HS, "_row_gate_changed", lambda *a, **k: False),
                 (HS, "_engine_ok_changed", lambda cur: False), (UF, "config", lambda d=None: dict(self.ucfg))]
        for obj, name, val in stubs:
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(sys.modules, {"reel_factory": rf, "story_images": si})
        p.start()
        self.addCleanup(p.stop)

    def rows(self):
        self.HS.run(log=lambda *a: None)
        return json.loads(self.snapshot.read_text())["records"]

    def test_intact_lock_keeps_rows_ready(self):
        r = self.rows()
        self.assertEqual(r["J1|EC-1"]["status"], READY)
        self.assertEqual(r["J1|EC-1|ff"]["status"], READY)
        self.assertEqual(self.cards.made, [])

    def test_changed_picture_holds_ready_rows_with_one_card(self):
        change("face_close.jpg")
        self.rows()
        r = self.rows()
        for key in ("J1|EC-1", "J1|EC-1|ff"):
            self.assertEqual(r[key]["status"], HELD, (key, r[key].get("message")))
            self.assertFalse(r[key].get("links"), key)
            self.assertFalse(r[key].get("params"), key)
        self.assertEqual(len(self.cards.made), 1)
        self.assertIn("face_close.jpg", self.cards.made[0]["body"])

    def test_swapped_first_frame_config_holds_first_frame_rows(self):
        self.ucfg["face_ref"] = str(TMP / "other_woman.jpg")
        r = self.rows()
        self.assertEqual(r["J1|EC-1|ff"]["status"], HELD)
        self.assertFalse(r["J1|EC-1|ff"].get("links"))


if __name__ == "__main__":
    unittest.main()
