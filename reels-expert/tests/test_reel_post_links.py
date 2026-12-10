"""v243 (task_v243): expired dot-bridge video links on Reel posts (core/reel_post.py). No network, no Zernio call, temp dirs only."""
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import reel_post as RP  # noqa: E402
# ap1129 D4: this test never writes into the LIVE isolation log (state/model_iso_log.jsonl): model_iso points at a temp folder
import model_iso as _MI_D4  # noqa: E402
_MI_D4.STATE = Path(tempfile.mkdtemp(prefix="test-model-iso-"))
_MI_D4.CONFIG, _MI_D4.LOG = _MI_D4.STATE / "model_iso.json", _MI_D4.STATE / "model_iso_log.jsonl"

KEY, JOB, ZID = "AbCdEfGhIjKlMnOpQrStUvWxYz012345", "job-20261021-stagea-nine-c5", "6ac074bc5e8dfee7dca46e28"
NAME = "EC-T-RV1-final.mp4"
LINK = f"https://ai.holeacquisition.com/bridge/files/{KEY}/{NAME}"


class FakeRW:
    def __init__(self, output):
        self.card = {"id": "EC-T", "workspace": {"revision": 3, "test_assignments": [{"test_id": "camp_t", "profile_id": "ig_t"}]},
                     "variants": [{"id": "EC-T-RV1", "output": output, "qa_status": "passed"}]}

    def _read(self):
        return {"cards": [self.card]}

    def _publication_index(self):
        return {}

    def media_path(self, rel):
        return None


class Links(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.bridge = self.tmp / "dot-bridge"
        (self.bridge / "hosted" / KEY).mkdir(parents=True)
        (self.bridge / "artifacts" / JOB).mkdir(parents=True)
        (self.tmp / "state").mkdir()
        self.p = [mock.patch.object(RP, "BRIDGE_STATE", self.bridge), mock.patch.object(RP, "STATE", self.tmp / "state" / "reel_posts.json"),
                  mock.patch.object(RP, "BRIDGE_INDEX", self.tmp / "state" / "bridge_links.json"),
                  mock.patch.object(RP, "_accounts", lambda: {"ig_t": {"id": "ig_t", "zernio_account_id": ZID, "ig_handle": "t"}}),
                  mock.patch.object(RP, "_post_gate", lambda c, r: {"mode": "warn", "ok": True, "missing": []}),
                  mock.patch.object(RP, "_call", self._no_zernio), mock.patch.object(RP, "_probe", self._no_net),
                  # 1115t: these tests are about the video link only. The media-tool sha gate (media_gate) and R-SOURCE-VIDEO
                  # have their own tests (test_source_video_v1107 and the media gate suite); their fixtures are stubbed to "passes".
                  mock.patch("media_gate.check_output", lambda *a, **k: None),
                  mock.patch.object(RP, "media_gate_unset", lambda MG: False, create=True),   # ap1128: the fail-closed switch-file check too
                  mock.patch.object(RP, "source_video_status", lambda rv: {"job_id": JOB, "source_video": True}),
                  mock.patch("reel_inspector.inspector_live", lambda *a, **k: False)]
        for x in self.p:
            x.start()
        self.saved_rw = RP._rw
        self.use(LINK)

    def tearDown(self):
        for x in self.p:
            x.stop()
        RP._rw = self.saved_rw
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _no_zernio(self, *a, **k):
        raise AssertionError("Zernio must not be called")

    def _no_net(self, url):
        raise AssertionError("no probe expected here")

    def use(self, output):
        self.rw = FakeRW(output)
        RP._rw = lambda: self.rw

    def host(self, hours_left, hosted=True, artifact=False, data=b"video"):
        import hashlib
        meta = {"job_id": JOB, "expires": time.time() + hours_left * 3600, "sha256": hashlib.sha256(data).hexdigest()}
        (self.bridge / "hosted" / KEY / ".meta.json").write_text(json.dumps(meta))
        if hosted:
            (self.bridge / "hosted" / KEY / NAME).write_bytes(data)
        if artifact:
            (self.bridge / "artifacts" / JOB / NAME).write_bytes(data)

    def queue(self, rid="req-t-0001"):
        RP._write({"posts": [{"request_id": rid, "ec_id": "EC-T", "rv_id": "EC-T-RV1", "caption": "c", "status": "queued",
                              "test_id": "camp_t", "requested_test_id": None}]})
        return rid

    # 1. expired link, nothing kept -> blocker
    def test_expired_no_file_blocks(self):
        self.host(-30, hosted=False)
        c = RP.check("EC-T", "EC-T-RV1")
        self.assertFalse(c["ok"])
        self.assertIn(RP.EXPIRED_MSG, c["blockers"])
        self.assertTrue(c["video"]["expired"])
        self.assertNotIn(KEY, json.dumps(c["video"]))           # the secret key is never echoed

    # 2. expired link, job artifact kept -> ok, posts the artifact (REQUIRED fallback)
    def test_expired_falls_back_to_artifact(self):
        self.host(-30, hosted=False, artifact=True)
        c = RP.check("EC-T", "EC-T-RV1")
        self.assertTrue(c["ok"], c["blockers"])
        self.assertEqual(c["video"]["source"], "artifact")
        self.assertTrue(any("expired" in w for w in c["warnings"]))
        p, temp = RP._local_file(LINK)
        self.assertEqual(p, self.bridge / "artifacts" / JOB / NAME)
        self.assertFalse(temp)

    def test_live_link_uses_hosted_file(self):
        self.host(10, artifact=True)
        self.assertEqual(RP.bridge_link(LINK)["source"], "hosted")
        self.assertEqual(RP.check("EC-T", "EC-T-RV1")["warnings"], [])

    def test_kept_hosted_copy_sha_checked(self):
        self.host(-30)                                            # the bridge kept its expired copy; no artifact
        self.assertEqual(RP.bridge_link(LINK)["source"], "hosted_kept")
        self.assertEqual(RP._local_file(LINK)[0], self.bridge / "hosted" / KEY / NAME)
        (self.bridge / "hosted" / KEY / NAME).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "does not match"):
            RP._local_file(LINK)

    # 3. _send on an expired link -> failed with the clear message, no Zernio call
    def test_send_expired_fails_clearly_without_zernio(self):
        self.host(-30, hosted=False)
        r = RP._send(self.queue())
        self.assertEqual(r["status"], "failed")
        self.assertIn("video link expired", r["error"])
        self.assertNotIn("HTTP Error", r["error"])

    # 3b. _send on a 404 download (a link this host has no record of) -> clear error, no key, no Zernio call
    def test_send_404_download_fails_clearly_without_zernio(self):
        other = "https://cdn.example.com/x/secret-path/v.mp4"
        self.use(other)
        err = urllib.error.HTTPError(other, 404, "Not Found", {}, io.BytesIO(b""))
        # 1115t: L39 now refuses a non-bridge file before the download; this test is about the download error, so lineage passes
        with mock.patch("urllib.request.urlopen", side_effect=err), mock.patch.object(RP, "_job_lineage", lambda rv: True):
            r = RP._send(self.queue("req-t-0002"))
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["error"], "video download failed (HTTP 404) from cdn.example.com/x/secret-path/v.mp4")

    def test_unknown_bridge_link_probe_404_blocks(self):
        with mock.patch.object(RP, "_probe", lambda u: 404):
            c = RP.check("EC-T", "EC-T-RV1")
        self.assertIn(f"{RP.EXPIRED_MSG} (the link answers HTTP 404)", c["blockers"])
        with mock.patch.object(RP, "_probe", lambda u: None):
            c = RP.check("EC-T", "EC-T-RV1")
        self.assertTrue(c["ok"])                                  # no network here: warn, the sender checks again
        self.assertTrue(c["warnings"])

    # connector worker: the bridge store is not readable -> the root timer's index answers
    def test_worker_reads_index(self):
        self.host(-30, artifact=True)                             # live bridge: expired hosted files stay on disk
        self.assertEqual(RP.refresh_bridge_index(), 1)
        self.assertEqual(RP.refresh_bridge_index(), 1)            # unchanged: not rewritten
        with mock.patch.object(RP, "_bridge_meta", side_effect=PermissionError):
            c = RP.check("EC-T", "EC-T-RV1")
            self.assertTrue(c["ok"], c["blockers"])
            self.assertEqual(c["video"]["source"], "artifact")
            self.assertTrue(c["video"]["expired"])
        (self.bridge / "artifacts" / JOB / NAME).unlink()
        RP.refresh_bridge_index()
        with mock.patch.object(RP, "_bridge_meta", side_effect=PermissionError):
            self.assertEqual(RP.check("EC-T", "EC-T-RV1")["video"]["source"], "hosted_kept")

    # 5. a failed post is re-sendable with a new request_id
    def test_failed_post_is_resendable(self):
        self.host(10)
        RP._write({"posts": [{"request_id": "old-req-1", "ec_id": "EC-T", "rv_id": "EC-T-RV1", "status": "failed",
                              "error": "HTTP Error 404: Not Found"}]})
        c = RP.check("EC-T", "EC-T-RV1")
        self.assertTrue(c["ok"], c["blockers"])
        self.assertIn("new request_id", c["resend"])
        r = RP.enqueue("EC-T", "EC-T-RV1", caption="c", request_id="new-req-2", share_to_feed=False)
        self.assertEqual(r["status"], "queued")

    # 4. wake flag
    def test_link_note(self):
        self.host(5, artifact=True)
        self.assertTrue(RP.link_note(LINK).startswith("output link expires "))
        self.host(20)
        self.assertEqual(RP.link_note(LINK), "")
        self.host(-1, hosted=False, artifact=False)
        (self.bridge / "artifacts" / JOB / NAME).unlink(missing_ok=True)
        (self.bridge / "hosted" / KEY / NAME).unlink(missing_ok=True)
        self.assertIn("re-attach", RP.link_note(LINK))
        self.assertEqual(RP.link_note("/api/reel-workspace/media/x.mp4"), "")


if __name__ == "__main__":
    unittest.main()
