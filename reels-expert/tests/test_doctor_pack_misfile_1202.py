"""launch1202 making C-MK01: the doctor filed a caption-clean timeout as "source pack not built" (its pattern matched the row
status awaiting_source), then cleared it because the pack existed, and woke the Producer about it daily. Real blocked notes
(bridge queue, Nov 18-29), shortened. Pure: classify() only.
Run: .venv/bin/python -m unittest tests.test_doctor_pack_misfile_1202"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import doctor as D  # noqa: E402

CLEAN_TIMEOUT = ("claude_blocked No caption-clean source clip for the kling4_0 video row. bridge_higgsfield_jobs row (snapshot "
                 "2026-11-29 18:04:27Z) is awaiting_source with prep error: TimeoutExpired: /usr/local/bin/caption-inpaint "
                 "/var/lib/reel-sources/C5/yukiphan.3_DekdaqEzgtL.mp4 -> /var/lib/reel-sources/higgsfield/clips/.job-x-clean.p0.mp4 "
                 "(band 0.743-0.835) timed out after 420")
LATE_PACKS = [
    "claude_blocked Missing input: the server source pack for Df2v9HjhMhg was never built (/var/lib/reel-sources/packs/Df2v9HjhMhg "
    "has only timeline.jpg). The wan3_0 video row stayed awaiting_source for 47+ min (~9 timer cycles) after the first frame passed",
    "claude_blocked Missing input: server source pack for DesXuOvJROA not built (video row awaiting_source for ~10 min, "
    "reels-source-pack.timer). First frame done and passed",
    "claude_blocked Missing input: the wan3_0 video row stayed awaiting_source from ~18:31 to 19:12 UTC (50+ min, ~10 timer cycles). "
    "/var/lib/reel-sources/packs/De3F-DeyyAa only has timeline.jpg, so no source pack/prompt/caption-clean clip.",
]


class PackMisfile(unittest.TestCase):
    def test_caption_clean_timeout_is_not_a_missing_pack(self):
        c = D.classify(CLEAN_TIMEOUT)
        self.assertIsNotNone(c)
        self.assertEqual(c["id"], "caption_gate")

    def test_real_late_packs_stay_source_pack(self):
        for t in LATE_PACKS:
            self.assertEqual((D.classify(t) or {}).get("id"), "source_pack", t[:60])


if __name__ == "__main__":
    unittest.main()
