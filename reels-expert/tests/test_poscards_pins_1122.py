"""poscards-1122 Task 2: pin check, the gate before every deploy of the positioning-cards plan.

No file this plan modifies may be pinned: the sha256 of the live file must not appear in any connector / bridge config.
The check proves it can fail: the known pinned files ARE found. Run as root (the configs are root-only):
    python3 tests/test_poscards_pins_1122.py
Read only: hashes files and reads configs; prints no config content."""
import hashlib
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PLAN_FILES = [
    "core/market_bot.py", "core/market_pack.py", "core/market_supply.py", "core/market_workshop.py", "core/market_desire.py",
    "core/market_cache.py", "core/reel_labels.py", "core/label_clusters.py", "core/system_tracker.py", "core/wake_events.py",
    "dashboard/app.py", "dashboard/assets/hole/hf-supply.js", "dashboard/assets/hole/hf-map.js",
    "state/playbooks/market.md", "state/playbooks/analyst.md", "state/playbooks/strategist.md", "state/playbooks/README.md",
    "state/playbooks/brief-cluster-bank-1119.md",
    # Tasks 13-15
    "core/carousel_plan.py", "core/carousel_flow.py", "core/carousel_post.py", "core/carousel_sourcing.py",
    "core/story_inspo.py", "core/story_image_feed.py", "core/story_images.py",
    "state/playbooks/story_maker.md", "state/playbooks/image_producer.md", "state/playbooks/carousel_maker.md",
    # Task 15 / 16 (Nov 22): Story types + the last "Brand Core" playbook lines
    "core/repost_pipeline.py", "core/review_queue.py", "state/playbooks/producer.md", "state/playbooks/growth.md",
    "state/playbooks/rosie.md",
]

MUST_BE_PINNED = [
    "core/niche.py", "core/parent_cards.py", "core/board_data.py", "core/cluster_intelligence.py", "core/state.py",
    "AGENTS.md", "SOP.md",
    "core/carousel_ofm.py", "core/carousel_intelligence.py", "core/carousels.py", "core/carousel_qualification.py",
    "core/brand_assets.py",
]


def config_files() -> list[Path]:
    out = sorted(Path("/etc/hole-mcp").glob("*.json"))
    out.append(Path("/opt/hole-mcp/private/active-config.json"))
    out += sorted(Path(os.path.realpath("/opt/hole-mcp/current")).rglob("*.json"))
    out.append(Path("/etc/dot-bridge/config.json"))
    return out


def config_text() -> str:
    parts = []
    for p in config_files():
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8", errors="replace").lower())
    return "\n".join(parts)


def sha(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()


class Pins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = config_text()

    def test_configs_readable(self):
        for p in (Path("/opt/hole-mcp/private/active-config.json"), Path("/etc/dot-bridge/config.json")):
            self.assertTrue(os.access(p, os.R_OK), f"{p} not readable: run as root")
        self.assertGreater(len(self.text), 1000)

    def test_plan_files_not_pinned(self):
        pinned = []
        for rel in PLAN_FILES:
            self.assertTrue((ROOT / rel).is_file(), f"plan file missing: {rel}")
            if sha(rel) in self.text:
                pinned.append(rel)
        self.assertEqual(pinned, [], "pinned: these move to Task 12 Needs Vincent")

    def test_check_can_fail_known_pins_found(self):
        missing = [rel for rel in MUST_BE_PINNED if sha(rel) not in self.text]
        self.assertEqual(missing, [], "expected pinned but hash not found in any config")
        self.assertFalse(set(MUST_BE_PINNED) & set(PLAN_FILES))


if __name__ == "__main__":
    unittest.main()
