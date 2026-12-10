"""coohud-1122 Task 1: pin and baseline check, the gate before every edit of the COO HUD plan.

No file this plan edits may be pinned: its live sha256 must appear in no connector / bridge config. The called-only pinned files
(core/fresh_accounts.py, core/funnels.py) must carry no coo backup sibling (never edited). The check proves it can fail: the known
pinned files ARE found. Run as root (configs are root-only):  python3 tests/test_coohud_pins_1122.py
Read only: hashes files and reads configs; prints no config content."""
import hashlib
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EDITED = ["dashboard/app.py", "core/game_events.py", "core/steer.py", "core/repost_pipeline.py", "core/reel_post.py",
          "core/review_queue.py", "core/decision_type.py", "core/sourcing.py", "core/reel_labels.py", "core/carousel_sourcing.py",
          "core/carousel_post.py", "core/pixel_stories.py", "core/story_inspo.py", "core/post_accounts.py",
          "dashboard/assets/hole/hf-steer.js", "tests/test_game_people_1118.py"]
CALLED_PINNED = ["core/fresh_accounts.py", "core/funnels.py"]
MUST_BE_PINNED = ["core/niche.py", "core/state.py", "AGENTS.md", "SOP.md"] + CALLED_PINNED


def config_files() -> list:
    out = sorted(Path("/etc/hole-mcp").glob("*.json"))
    out.append(Path("/opt/hole-mcp/private/active-config.json"))
    out += sorted(Path(os.path.realpath("/opt/hole-mcp/current")).rglob("*.json"))
    out.append(Path("/etc/dot-bridge/config.json"))
    return out


def config_text() -> tuple:
    parts, skipped = [], []
    for p in config_files():
        try:
            parts.append(p.read_text(encoding="utf-8", errors="replace").lower())
        except OSError:
            skipped.append(str(p))
    return "\n".join(parts), skipped


def sha(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()


class Pins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.skipped = config_text()
        if cls.skipped:
            print("skipped (not readable):", ", ".join(cls.skipped))

    def test_configs_readable(self):
        self.assertEqual(self.skipped, [], "run as root")
        self.assertGreater(len(self.text), 1000)

    def test_no_edited_file_is_pinned(self):
        pinned = []
        for rel in EDITED:
            self.assertTrue((ROOT / rel).is_file(), f"plan file missing: {rel}")
            if sha(rel) in self.text:
                pinned.append(rel)
        self.assertEqual(pinned, [], "pinned: these move to Task 12 Needs Vincent")

    def test_called_files_are_pinned_and_untouched(self):
        missing = [rel for rel in MUST_BE_PINNED if sha(rel) not in self.text]
        self.assertEqual(missing, [], "expected pinned but hash not found in any config")
        for rel in CALLED_PINNED:
            sibs = sorted(p.name for suf in (".bak-coo-1122*", ".bak-coohud-1122*")
                          for p in (ROOT / rel).parent.glob(Path(rel).name + suf))
            self.assertEqual(sibs, [], f"{rel} has a coo backup: it was edited")
        self.assertFalse(set(CALLED_PINNED) & set(EDITED))


if __name__ == "__main__":
    unittest.main()
