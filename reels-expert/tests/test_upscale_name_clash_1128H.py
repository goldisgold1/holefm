"""ap1128 H: one shared 1080p file name gave seven Reels another Reel's video (Nov 28).

Measured: rv_upscale wrote every upscale to outputs/rv_upscale/<rv_id>-1080.mp4. Cards whose Reel id was still the placeholder
"NEW-RV1" all wrote NEW-RV1-1080.mp4, each over the last. The attached copy (content-named) was right, but the upscale record
keeps "file" = that shared path. After the rv1128 rename, media_autoclean sent each record's "file" to the media tool, so
EC-DRAFT-2E447D73BA, -3C23FF99B3, -3ADF2F33FD, -6291F0536A, -8EB6486066 and -8EC158D197 all got EC-DRAFT-9CDADBDCAE's 7 s video
back as their BOTH file (same src_sha 5857f624...). The transcript check caught it (match 0.98 -> 0.05).
Now: (1) the 1080p file name is per card when the Reel id is generic; (2) media_autoclean sends the file the Reel actually has
(the content-named copy of to_output), and a "file" whose content is not that copy is never sent; (3) put refuses a media tool
result made from a file that was not this Reel's; (4) repair_swapped lists (dry) / restores a Reel's own file where (2) went
wrong, and never touches a Reel rejected in Review or published. Stubs and temp files only.
Run: .venv/bin/python tests/test_upscale_name_clash_1128H.py"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import rv_upscale as RU  # noqa: E402
import media_autoclean as MA  # noqa: E402


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class UpscaleName(unittest.TestCase):
    def test_generic_ids_get_a_file_per_card(self):
        a = RU._dest({"ec_id": "EC-DRAFT-AAAA", "rv_id": "NEW-RV1"})
        b = RU._dest({"ec_id": "EC-DRAFT-BBBB", "rv_id": "NEW-RV1"})
        self.assertNotEqual(a, b)
        self.assertNotEqual(RU._dest({"ec_id": "EC-X", "rv_id": "RV1"}), RU._dest({"ec_id": "EC-Y", "rv_id": "RV1"}))
        self.assertEqual("C2-PROD-EC05-RV1-1080.mp4", RU._dest({"ec_id": "C2-PROD-EC05", "rv_id": "C2-PROD-EC05-RV1"}).name,
                         "a real Reel id keeps today's name")
        self.assertNotIn(":", a.name)


class AutocleanSendsTheReelsOwnFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ma1128h-"))
        (self.tmp / "state").mkdir()
        self.media = self.tmp / "media"
        self.media.mkdir()
        self.own = b"own 1080p of EC-A" * 50
        self.other = b"another Reel EC-Z" * 50
        self.own_name = _sha(self.own)[:32] + ".mp4"
        (self.media / self.own_name).write_bytes(self.own)
        self.shared = self.tmp / "NEW-RV1-1080.mp4"
        self.shared.write_bytes(self.other)   # overwritten by a later NEW-RV1 upscale
        self.to_output = "/api/reel-workspace/media/" + self.own_name
        ups = {"rvs": {"EC-A-RV1": {"status": "upscaled", "ec_id": "EC-A", "file": str(self.shared), "to_output": self.to_output,
                                    "from_output": "https://ai.example/bridge/files/KEYKEYKEY1/EC-A.mp4"}}}
        (self.tmp / "state" / "rv_upscale.json").write_text(json.dumps(ups))
        (self.tmp / "state" / "autopost.json").write_text(json.dumps({"rvs": {}}))
        (self.tmp / "state" / "media_autoclean.json").write_text(json.dumps({"on": True, "rvs": {}, "log": []}))
        self.v = {"id": "EC-A-RV1", "output": self.to_output, "qa_status": "passed"}
        media = self.media
        self.p = [mock.patch.object(MA, "ROOT", self.tmp), mock.patch.object(MA, "STATE", self.tmp / "state" / "media_autoclean.json"),
                  mock.patch.object(MA, "_variant", lambda ec, rv: (None, {}, dict(self.v))),
                  mock.patch.object(MA, "probe", lambda f: {"width": 1080, "height": 1920, "duration": 7.0}),
                  mock.patch.object(MA, "_review_rows", lambda d, have: []),
                  mock.patch.object(MA, "_media_file", lambda out: (media / out.rsplit("/", 1)[-1]) if str(out).startswith("/api/reel-workspace/media/") and (media / out.rsplit("/", 1)[-1]).is_file() else None)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()

    def test_the_attached_copy_is_sent_not_the_shared_name(self):
        rows = MA._pending_rows()
        self.assertEqual(1, len(rows))
        self.assertEqual(str(self.media / self.own_name), rows[0]["_file"])
        self.assertEqual(_sha(self.own), rows[0]["sha"])

    def test_a_foreign_file_is_never_sent(self):
        (self.media / self.own_name).unlink()   # the content-named copy is gone: the shared file is not proof of anything
        self.assertEqual([], MA._pending_rows())

    def test_put_refuses_a_result_made_from_another_reels_file(self):
        rec = {"from_output": self.to_output, "src_sha": _sha(self.other), "src_file": str(self.shared)}
        self.assertIn("not this Reel's file", MA._sent_mismatch(rec) or "")
        self.assertIsNone(MA._sent_mismatch({**rec, "src_sha": _sha(self.own)}))
        self.assertIsNone(MA._sent_mismatch({"from_output": "https://ai.example/bridge/files/K/x.mp4", "src_sha": "ab"}),
                          "a bridge link is not content-named: the old checks apply")


class RepairSwapped(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ma1128h-r-"))
        (self.tmp / "state").mkdir()
        own = "/api/reel-workspace/media/" + "a" * 32 + ".mp4"
        bad = "/api/reel-workspace/media/" + "c" * 32 + ".mp4"
        self.recs = {
            "EC-A-RV1": {"ec_id": "EC-A", "status": "attached", "src_sha": "b" * 64, "from_output": own, "output": bad},   # swapped
            "EC-R-RV1": {"ec_id": "EC-R", "status": "attached", "src_sha": "b" * 64, "from_output": own, "output": bad},   # rejected
            "EC-N-RV1": {"ec_id": "EC-N", "status": "attached", "src_sha": "b" * 64, "from_output": own, "output": bad},   # moved on
            "EC-OK-RV1": {"ec_id": "EC-OK", "status": "attached", "src_sha": "a" * 64, "from_output": own, "output": bad},  # fine
        }
        (self.tmp / "state" / "media_autoclean.json").write_text(json.dumps({"on": True, "rvs": self.recs, "log": []}))
        self.cur = {"EC-A-RV1": bad, "EC-R-RV1": bad, "EC-N-RV1": "/api/reel-workspace/media/" + "d" * 32 + ".mp4", "EC-OK-RV1": bad}
        self.attached = []

        class _RW:
            RevisionConflict = RuntimeError

            @staticmethod
            def get_card(ec):
                rv = ec + "-RV1"
                return {"id": ec, "workspace": {"revision": 3}, "variants": [{"id": rv, "output": self.cur[rv], "qa_status": "passed"}]}

            @staticmethod
            def attach_output(ec, rv, **k):
                self.attached.append((ec, rv, k.get("output"), k.get("qa_status")))
        self.p = [mock.patch.object(MA, "STATE", self.tmp / "state" / "media_autoclean.json"),
                  mock.patch.object(MA, "_variant", lambda ec, rv: (_RW, _RW.get_card(ec), _RW.get_card(ec)["variants"][0])),
                  mock.patch.object(MA, "_rejected", lambda: {"EC-R-RV1"}),
                  mock.patch.object(MA, "_media_file", lambda out: Path("/own.mp4"))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()

    def test_dry_lists_only_the_swapped_unrejected_reel(self):
        r = MA.repair_swapped(dry=True)
        self.assertEqual(["EC-A-RV1"], [x["rv_id"] for x in r["restore"]])
        self.assertEqual({"EC-R-RV1": "rejected in Review: Elle's call"}, {x["rv_id"]: x["why"] for x in r["left"] if x["rv_id"] == "EC-R-RV1"})
        self.assertEqual([], self.attached)

    def test_live_restores_its_own_file_for_a_persons_look_and_resends(self):
        MA.repair_swapped(dry=False)
        own = "/api/reel-workspace/media/" + "a" * 32 + ".mp4"
        self.assertEqual([("EC-A", "EC-A-RV1", own, "needs_review")], self.attached)
        d = json.loads((self.tmp / "state" / "media_autoclean.json").read_text())
        self.assertNotIn("EC-A-RV1", d["rvs"], "record cleared so the normal path sends its own file again")
        self.assertIn("EC-R-RV1", d["rvs"])
        self.assertEqual("swapped_restored", d["log"][-1]["event"])
        MA.repair_swapped(dry=False)
        self.assertEqual(1, len(self.attached), "safe to run twice")


if __name__ == "__main__":
    unittest.main()
