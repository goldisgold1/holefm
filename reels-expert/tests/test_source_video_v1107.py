"""R-SOURCE-VIDEO / R-REF-LEGEND / R-RENDER-CAP guards (Vincent 2026-11-07 ~22:55-23:15 ICT: "it need to include the source video",
"when we doing DIRECT COPY NEVVER NEVER DROp the source video build that guard in that would be dumb, and the prompt need to be about
scarlett, not the girl", "not the source video girl", "yeah please implement thats painful it burn my credits"). No network, no writes.
    TMPDIR=/tmp/x /home/admin/reels-expert/.venv/bin/python tests/test_source_video_v1107.py"""
import sys
import unittest

sys.path.insert(0, "/home/admin/reels-expert/core")
sys.path.insert(0, "/opt/dot-bridge/bridge")
import contract as C            # noqa: E402
import grok_hub as G            # noqa: E402
import higgsfield_step as HS    # noqa: E402
import reel_post as RP          # noqa: E402

BC = {"id": "BC-01", "name": "Scarlett", "hair": "long honey-brown hair with bangs"}


def good_prompt():
    return (HS.prompt_template(BC)
            .replace("<Her outfit and the setting, in the words of Image 1.>", "She wears a red bandeau top on a US apartment balcony.")
            .replace("<Her action beat by beat, copied from Video 1.>", "She leans on the rail and turns to the camera.")
            .replace("<Each spoken line once, with its start time.>", '0.5 s "You must be my new neighbor."'))


class DirectCopyNeverDropsSource(unittest.TestCase):
    def test_brief_without_source_video_refused(self):
        for txt in ("Render wan3_0 on Higgsfield WITHOUT the source video as reference.",
                    "Kling 4.0 with NO source video ref; image refs only.", "Drop the source video to stop the hair leak."):
            self.assertTrue(C.source_video_refusal(txt), txt)

    def test_rule_wording_passes(self):
        self.assertIsNone(C.source_video_refusal("Never render a Reel without the source video. Do not drop the source video."))

    def test_attach_needs_source_video_and_legend(self):
        rec = {"rv_id": "EC-1-RV1", "status": "awaiting_higgsfield_generation", "model": "wan3_0", "resolution": "720p", "duration": 8,
               "source": {"duration_s": 8.0}, "prompt_check": {"ok": True, "images": 3}, "gates": HS.GATES_VERSION,
               "paid_renders": 0, "render_cap": 2}
        old = (G.hf_snapshot, G.hf_ledger, G.USR_GATE)
        G.hf_snapshot = lambda path=None: {"records": {"job-x|EC-1": rec}, "config": {"aspect_ratio": "9:16"}}
        G.hf_ledger, G.USR_GATE = (lambda path=None: []), "/nonexistent"
        try:
            h = G.GrokHub.__new__(G.GrokHub)
            h._live = lambda *a, **k: (_ for _ in ()).throw(ValueError("test"))
            body = {"ec_id": "EC-1", "higgsfield_job_id": "abcd-1234", "output_url": "https://x/y.mp4", "model": "wan3_0",
                    "resolution": "720p", "duration": 8, "credits_used": 14, "dry_run": True}
            self.assertEqual(h.hf_attach("job-x", dict(body, note="images=3"))[0], 400)                         # no source video
            self.assertEqual(h.hf_attach("job-x", dict(body, note="source_video=med-123456"))[0], 400)          # no images=
            self.assertEqual(h.hf_attach("job-x", dict(body, note="source_video=med-123456 images=4"))[0], 400)  # count mismatch
            self.assertEqual(h.hf_attach("job-x", dict(body, note="source_video=med-123456 images=3"))[0], 200)
            rec["paid_renders"] = 2
            self.assertEqual(h.hf_attach("job-x", dict(body, note="source_video=med-123456 images=3"))[0], 409)  # cap
        finally:
            G.hf_snapshot, G.hf_ledger, G.USR_GATE = old

    def test_post_gate_blocks_no_record(self):
        self.assertTrue(RP.source_video_msg({"job_id": "job-x", "source_video": None}).startswith("R-SOURCE-VIDEO"))
        self.assertTrue(RP.source_video_msg({"job_id": "job-x", "source_video": False}).startswith("R-SOURCE-VIDEO"))
        self.assertIsNone(RP.source_video_msg({"job_id": "job-x", "source_video": True}))


class PromptIsAboutScarlett(unittest.TestCase):
    def test_template_passes(self):
        self.assertIsNone(HS.legend_check(good_prompt(), bc=BC))

    def test_refusals(self):
        g = good_prompt()
        bad = {
            "no legend": "The first image reference is the exact look: her face, long brown hair, body. Use the identity and face"
                         " references only for her face and hair.",
            "blonde": g + " Her honey-blonde look.",
            "4 images": g.replace("Video 1 =", "Image 4 = extra pose\nVideo 1 ="),
            "source image": g.replace("Image 3 = SCARLETT IDENTITY, full photo", "Image 3 = SCARLETT IDENTITY, source frame"),
            "no IDENTITY label": g.replace("SCARLETT IDENTITY", "Scarlett ref"),
            "source girl described": g + " The source girl has dark hair and walks in.",
            "no video line": "\n".join(ln for ln in g.splitlines() if not ln.startswith("Video 1")),
        }
        for name, p in bad.items():
            self.assertTrue(HS.legend_check(p, bc=BC), name)

    def test_outfit_word_next_to_hair_is_fine(self):
        self.assertIsNone(HS.legend_check(good_prompt().replace("red bandeau top", "red bandeau top and her long honey-brown hair"), bc=BC))


class PaidRenderCap(unittest.TestCase):
    def test_counts_across_jobs_and_dedupes(self):
        rows = [{"kind": "attached", "ec_id": "EC-9", "job_id": "job-a", "model": "wan3_0", "credits_used": 14, "higgsfield_job_id": "h1"},
                {"kind": "attached", "ec_id": "EC-9", "job_id": "job-a", "model": "wan3_0", "credits_used": 14, "higgsfield_job_id": "h1"},
                {"kind": "attached", "ec_id": "EC-9", "job_id": "job-a-r2", "model": "kling4_0", "credits_used": 82.5, "higgsfield_job_id": "h2"},
                {"kind": "attached", "ec_id": "EC-9", "job_id": "job-a-r2", "model": "nano_banana_2_1", "credits_used": 2, "higgsfield_job_id": "h3"},
                {"kind": "failed", "ec_id": "EC-9", "job_id": "job-a-r3", "model": "wan3_0", "credits_used": 0, "higgsfield_job_id": "h4"}]
        old = HS._ledger
        HS._ledger = lambda: rows
        try:
            self.assertEqual(len(HS.paid_renders("EC-9")), 2)
        finally:
            HS._ledger = old


if __name__ == "__main__":
    unittest.main(verbosity=1)
