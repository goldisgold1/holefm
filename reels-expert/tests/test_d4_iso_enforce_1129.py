"""ap1129 D4 item 3 (model isolation): the callers that asked for face pictures with no model set now name the job's model, so
"enforce" can be switched on safely. The switch itself stays on "log" (this test never touches the live switch).

Rules (each broken once on the code before the change, see /root/ap1129/D4/red_iso.txt):
 I1 enforce mode: Scarlett's ready first-frame re-check (higgsfield_step._row_gate_changed, every 2 min) reads her cached
    pre-render result: a cached FAIL closes the row (re-prepare), a cached PASS keeps it; no isolation line is written and no
    "no model" refusal happens inside. (Before: the look-up ran with no model set; in enforce it was refused and swallowed, so a
    failing first frame kept its links; in log mode it wrote one line per ready row every 2 min.)
 I2 enforce mode: the source-pack face marks of a Scarlett Reel are measured against her pictures with no refusal and no line
 I3 a real cross-model request is still refused in enforce: a face check with no model set raises NoModel and is logged; work
    with no model named while two models exist raises NoModel; a job whose model and account disagree is refused; Vivian's work
    uses her own folder, never Scarlett's; Scarlett's Reel on Vivian's account is a model problem and the flag says stop
Everything is temp (models, isolation switch and log, pre-render cache, bridge queue); nothing live is read or written."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="d4-iso-"))
for k, sub in (("MODELS_STATE_DIR", "models"), ("MODEL_ISO_STATE_DIR", "iso"), ("HF_STATE_DIR", "hf"), ("MODELS_REFS_ROOT", "refs")):
    (TMP / sub).mkdir()
    os.environ[k] = str(TMP / sub)
os.environ["MODEL_ISO_QUEUE_DB"] = str(TMP / "queue.sqlite")
os.environ["MODELS_QUEUE_DB"] = str(TMP / "queue.sqlite")
os.environ["MODEL_ISO_BRIDGE_LOG"] = str(TMP / "bridge_iso.jsonl")
(TMP / "models" / "models.json").write_text(json.dumps({
    "models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state", "refs": {}},
               "M2": {"id": "M2", "name": "Vivian", "status": "live", "offer_source": "own", "refs": {}}},
    "accounts": {"ig_s": {"model": "M1"}, "ig_v": {"model": "M2"}}, "default": "M1"}))
(TMP / "models" / "accounts.json").write_text(json.dumps({"profiles": [{"id": "ig_s", "platform": "instagram"},
                                                                       {"id": "ig_v", "platform": "instagram"}]}))
(TMP / "iso" / "model_iso.json").write_text(json.dumps({"mode": "enforce"}))
db = sqlite3.connect(str(TMP / "queue.sqlite"))
db.execute("create table jobs (job_id text primary key, payload text, created_at real)")
db.execute("insert into jobs values ('job-s', ?, 1.0)", (json.dumps({"model_id": "M1", "account": "ig_s"}),))
db.commit()
db.close()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import models as MD  # noqa: E402
import model_iso as MI  # noqa: E402
import prerender_check as PC  # noqa: E402
import higgsfield_step as HS  # noqa: E402
import source_pack as SP  # noqa: E402

LOG = TMP / "iso" / "model_iso_log.jsonl"
REF = TMP / "first_frame.jpg"
REF.write_bytes(b"not really a picture")


class Spy:
    """Wraps models.face_refs: records every refusal raised inside it (callers like PC.lookup swallow them)."""
    def __init__(self):
        self.refused, self.calls, self._orig = [], 0, MD.face_refs

    def __call__(self, defaults):
        self.calls += 1
        try:
            return self._orig(defaults)
        except MD.NoModel as exc:
            self.refused.append(str(exc))
            raise


class Base(unittest.TestCase):
    def setUp(self):
        LOG.unlink(missing_ok=True)
        PC._session.clear()
        self.spy = Spy()
        self.p = [mock.patch.object(MD, "face_refs", self.spy)]
        for x in self.p:
            x.start()
        self.assertEqual(MI.mode(), "enforce")

    def tearDown(self):
        for x in self.p:
            x.stop()

    def lines(self):
        return LOG.read_text().splitlines() if LOG.exists() else []


class I1ReadyRowRecheck(Base):
    def _row(self, verdict):
        with MD.working_for("M1"):   # the prepass stores her result under her pictures' key (as higgsfield_step does)
            PC._session[PC.cache_key(str(REF), None, "m")] = {"verdict": verdict}
        au = {"status": "pass", "ref_pic": str(REF), "audit": {"mode": "m"}}
        cur = {"ref_pic": str(REF), "for_model": "M1", "prerender": {"verdict": "pass"}, "prompt": "ok"}
        self.spy.refused.clear()
        before = len(self.lines())
        with mock.patch.object(HS, "_audit_for", lambda a, e, j: au), mock.patch.object(HS, "no_text_check", lambda p: None):
            changed = HS._row_gate_changed(cur, {}, "job-s", "EC-1")
        return changed, self.lines()[before:]

    def test_i1_failing_first_frame_is_closed_in_enforce(self):
        changed, new = self._row("fail")
        self.assertTrue(changed, "a cached FAIL must close the ready row (it kept its links when the look-up was refused)")
        self.assertEqual(new, [], "no isolation line for Scarlett's own row")
        self.assertEqual(self.spy.refused, [], "no refusal inside the look-up")

    def test_i1_passing_first_frame_keeps_its_links(self):
        changed, new = self._row("pass")
        self.assertFalse(changed)
        self.assertEqual((new, self.spy.refused), ([], []))


class I2SourcePackFaces(Base):
    def test_i2_face_marks_use_her_pictures(self):
        import face_check as FC
        seen = []

        def fake_compare(source, reel, out):   # what compare() does per frame: FC.distance -> models.face_refs(FC.REFS)
            seen.append(MD.face_refs(FC.REFS))
            return {"sheet": str(out), "faces": [], "worst_face": None}
        c = {"ec_id": "EC-1", "rv_id": "EC-1-RV1", "output": "/x.mp4", "test_id": None, "profile_id": "ig_s"}
        with mock.patch.object(SP, "compare", fake_compare):
            if hasattr(SP, "compare_for_model"):
                SP.compare_for_model(c, "/src.mp4", "/x.mp4", TMP / "cmp.jpg")
            else:   # the code before the change: run()'s loop called compare() directly
                try:
                    SP.compare("/src.mp4", "/x.mp4", TMP / "cmp.jpg")
                except MD.NoModel:
                    pass
        self.assertEqual(self.spy.refused, [], "Scarlett's Reel: no refusal")
        self.assertEqual(seen, [tuple(FC.REFS)], "her (the first model's) pictures")
        self.assertEqual(self.lines(), [])


class I3CrossModelStillRefused(Base):
    def test_i3_no_model_face_check_refused_and_logged(self):
        with self.assertRaises(MD.NoModel):
            MD.face_refs(PC.REFS)
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(json.loads(self.lines()[0])["where"], "face_check")

    def test_i3_work_with_no_model_named_refused(self):
        with self.assertRaises(MD.NoModel):
            with MD.working_for(None):
                pass

    def test_i3_job_whose_model_and_account_disagree(self):
        with self.assertRaises(HS.NoModel):
            HS.model_of({"model_id": "M1", "account": "ig_v"})

    def test_i3_vivian_never_gets_scarlett_pictures(self):
        with MD.working_for("M2"):
            refs = MD.face_refs(PC.REFS)
        self.assertTrue(all(str(TMP / "refs" / "M2") in r for r in refs), refs)
        self.assertNotEqual(tuple(refs), tuple(PC.REFS))

    def test_i3_scarlett_reel_on_vivian_account_stops(self):
        why = MI.post_problem("ig_v", None, "job-s")
        self.assertTrue(why, "Scarlett's job on Vivian's account is a model problem")
        self.assertFalse(MI.flag("reel_post", why, account="ig_v"), "enforce: the step stops")
        self.assertIsNone(MI.post_problem("ig_s", None, "job-s"), "her own account: no problem")


if __name__ == "__main__":
    unittest.main(verbosity=2)
