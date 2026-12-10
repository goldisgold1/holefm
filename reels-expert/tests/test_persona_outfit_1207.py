"""Tests for Track 4: Auto Outfit-Proposal Trigger (core/persona_outfit_propose.py + core/wake_events.py)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path("/home/admin/reels-expert")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))


def _sample_models(wardrobe: str = "", status: str = "live") -> dict:
    return {
        "v": 1,
        "models": {
            "M1": {
                "id": "M1",
                "name": "Scarlett",
                "status": status,
                "workshop": {
                    "persona_versions": [
                        {
                            "n": 1,
                            "half": "first",
                            "fields": {
                                "wardrobe": wardrobe,
                                "hairstyle": "long honey-brown hair with bangs",
                            },
                            "look": {
                                "persona": "everyday",
                                "face": "soft",
                                "build": "slim",
                                "chest": "large",
                                "hair_colour": "light_brown",
                                "hair_length": "long",
                                "ethnic": None,
                                "age": None,
                            },
                            "locked": ["face", "build", "chest", "ethnic", "age"],
                        }
                    ]
                },
            },
            "M2": {
                "id": "M2",
                "name": "Vivian",
                "status": "draft",
                "workshop": {"persona_versions": []},
            },
        },
    }


def _sample_persona_map() -> dict:
    return {
        "reads": {
            "2": {
                "ariaaluvxo": {
                    "who_she_is": "Soft approachable girl-next-door with warm everyday energy.",
                    "outfit_hair": "Fitted ribbed crop tops, cozy lounge sets, and long light-brown hair worn down.",
                    "presentation": "Natural, warm, everyday feminine.",
                    "usable": True,
                    "look_family": "Latina",
                    "evidence": [{"cite": "reel:AAA1", "saw": "Cream ribbed tank in sunlit bedroom"}],
                },
                "sarahberryrose": {
                    "who_she_is": "Playful casual crush with effortless off-shoulder knits.",
                    "outfit_hair": "Off-shoulder knit tops, oversized jerseys with white shorts, long brown hair.",
                    "presentation": "Casual cozy relatable crush.",
                    "usable": True,
                    "look_family": "White",
                    "evidence": [{"cite": "reel:BBB2", "saw": "White off-shoulder knit top in car"}],
                },
                "chloee.bankss": {
                    "who_she_is": "Polished everyday college-girl vibe.",
                    "outfit_hair": "Fitted camisoles, soft loungewear shorts, simple sundresses; long wavy hair.",
                    "presentation": "Everyday soft feminine.",
                    "usable": True,
                    "look_family": "White",
                    "evidence": [{"cite": "reel:CCC3", "saw": "Soft pastel camisole and shorts"}],
                },
                "unusable_creator": {
                    "who_she_is": "Not usable.",
                    "outfit_hair": "Cosplay.",
                    "usable": False,
                    "evidence": [],
                },
            }
        },
        "groups_pass2": {
            "MP4": {"members": ["ariaaluvxo"], "level": "group"},
            "MP10": {"members": ["sarahberryrose", "chloee.bankss"], "level": "group"},
        },
        "scores": {
            "MP4": {"market": {"creators": 1, "reels": 30, "outliers": 9, "outlier_rate": 0.30, "median_x": 1.4}},
            "MP10": {"market": {"creators": 2, "reels": 60, "outliers": 15, "outlier_rate": 0.25, "median_x": 1.2}},
        },
    }


def _sample_look_library() -> dict:
    return {
        "schema": "look-library.v220",
        "entries": {
            "LK-1": {
                "id": "LK-1",
                "family": "outfit",
                "tag": "White off-shoulder knit top",
                "description": "White fitted long-sleeve ribbed knit top with folded off-shoulder neckline.",
                "status": "active",
                "image_status": "ready",
                "image": {"path": "/var/lib/reel-sources/look-library/LK-1.jpg"},
                "image_src": "https://cdn.example/LK-1.jpg",
            },
            "LK-2": {
                "id": "LK-2",
                "family": "outfit",
                "tag": "Gray 84 off-shoulder jersey + white shorts",
                "description": "Oversized gray off-shoulder jersey T-shirt with white fitted shorts.",
                "status": "active",
                "image_status": "ready",
                "image": {"path": "/var/lib/reel-sources/look-library/LK-2.jpg"},
                "image_src": "https://cdn.example/LK-2.jpg",
            },
            "LK-3": {
                "id": "LK-3",
                "family": "outfit",
                "tag": "Cream ribbed camisole + drawstring shorts",
                "description": "Cream ribbed spaghetti-strap crop top with matching drawstring shorts.",
                "status": "active",
                "image_status": "ready",
                "image": {"path": "/var/lib/reel-sources/look-library/LK-3.jpg"},
                "image_src": "https://cdn.example/LK-3.jpg",
            },
            "LK-DRAFT": {
                "id": "LK-DRAFT",
                "family": "outfit",
                "tag": "Not ready outfit",
                "description": "Should be ignored.",
                "status": "archived",
                "image_status": "missing",
            },
        },
    }


def _sample_persona_reads(protected: bool = False) -> dict:
    return {
        "models": {
            "M1": {
                "guard": {
                    "protected": protected,
                    "why": "on path to month target" if protected else "",
                    "on_path": protected,
                    "money_fit": False,
                }
            }
        }
    }


def _sample_positioning(pvr: float = 0.13, reach: int = 4596) -> dict:
    return {
        "model": "Scarlett",
        "pos": "POS-01",
        "status": "testing",
        "clusters": [
            {"id": "C1", "reach": 5215, "pvr": 3.28, "attention": True},
            {"id": "C2", "reach": reach, "pvr": pvr, "attention": True},
        ],
    }


def _fake_creator_look(handle: str) -> dict:
    vecs = {
        "ariaaluvxo": {
            "look": {
                "face": {"soft": 0.8},
                "build": {"slim": 0.7},
                "chest": {"large": 0.6},
                "hair_colour": {"light_brown": 0.85},
                "hair_length": {"long": 0.9},
            }
        },
        "sarahberryrose": {
            "look": {
                "face": {"soft": 0.7},
                "build": {"slim": 0.6},
                "chest": {"large": 0.5},
                "hair_colour": {"light_brown": 0.6},
                "hair_length": {"long": 0.8},
            }
        },
        "chloee.bankss": {
            "look": {
                "face": {"soft": 0.6},
                "build": {"slim": 0.6},
                "chest": {"large": 0.4},
                "hair_colour": {"light_brown": 0.5},
                "hair_length": {"long": 0.7},
            }
        },
    }
    return vecs.get(handle, {"look": {}})


class PersonaOutfitProposeTests(unittest.TestCase):
    def test_trigger_a_pvr_gate2_fail_with_filled_wardrobe(self):
        from core import persona_outfit_propose as POP

        proposals = POP.evaluate_models(
            models_data=_sample_models(wardrobe="Cream tank + denim shorts"),
            persona_map=_sample_persona_map(),
            look_library=_sample_look_library(),
            persona_reads=_sample_persona_reads(protected=False),
            positioning_by_model={"M1": _sample_positioning(pvr=0.13, reach=4596)},
            active_stage_models={"M1"},
            creator_look_fn=_fake_creator_look,
        )
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["model_id"], "M1")
        self.assertIn("pvr_gate2_fail", p["triggers"])
        self.assertNotIn("empty_wardrobe", p["triggers"])
        card = p["decision_card"]
        self.assertTrue(2 <= len(card["options"]) <= 3)
        self.assertEqual([o["choice"] for o in card["options"]], ["A", "B", "C"][: len(card["options"])])
        self.assertIn(card["default"], ("A", "B", "C"))
        for o in card["options"]:
            self.assertTrue(o["creator_evidence"]["handle"])
            self.assertIn(o["library_ref"]["id"], ("LK-1", "LK-2", "LK-3"))

    def test_trigger_a_ignores_under_3000_reach_or_above_1_5_pvr(self):
        from core import persona_outfit_propose as POP

        res_low_reach = POP.evaluate_models(
            models_data=_sample_models(wardrobe="Set"),
            persona_map=_sample_persona_map(),
            look_library=_sample_look_library(),
            persona_reads=_sample_persona_reads(protected=False),
            positioning_by_model={"M1": _sample_positioning(pvr=0.5, reach=1200)},
            active_stage_models={"M1"},
            creator_look_fn=_fake_creator_look,
        )
        self.assertEqual(res_low_reach, [])

        res_watch = POP.evaluate_models(
            models_data=_sample_models(wardrobe="Set"),
            persona_map=_sample_persona_map(),
            look_library=_sample_look_library(),
            persona_reads=_sample_persona_reads(protected=False),
            positioning_by_model={"M1": _sample_positioning(pvr=1.8, reach=5000)},
            active_stage_models={"M1"},
            creator_look_fn=_fake_creator_look,
        )
        self.assertEqual(res_watch, [])

    def test_trigger_b_empty_wardrobe_on_live_stage_a_model(self):
        from core import persona_outfit_propose as POP

        proposals = POP.evaluate_models(
            models_data=_sample_models(wardrobe=""),
            persona_map=_sample_persona_map(),
            look_library=_sample_look_library(),
            persona_reads=_sample_persona_reads(protected=False),
            positioning_by_model={},
            active_stage_models={"M1"},
            creator_look_fn=_fake_creator_look,
        )
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]["triggers"], ["empty_wardrobe"])

    def test_money_guard_blocks_proposal(self):
        from core import persona_outfit_propose as POP

        proposals = POP.evaluate_models(
            models_data=_sample_models(wardrobe=""),
            persona_map=_sample_persona_map(),
            look_library=_sample_look_library(),
            persona_reads=_sample_persona_reads(protected=True),
            positioning_by_model={"M1": _sample_positioning(pvr=0.13, reach=4596)},
            active_stage_models={"M1"},
            creator_look_fn=_fake_creator_look,
        )
        self.assertEqual(proposals, [])

    def test_never_mutates_models_json(self):
        from core import persona_outfit_propose as POP

        with tempfile.TemporaryDirectory() as td:
            models_path = Path(td) / "models.json"
            orig = json.dumps(_sample_models(wardrobe=""), indent=2)
            models_path.write_text(orig, encoding="utf-8")

            POP.evaluate_models(
                models_data=json.loads(models_path.read_text(encoding="utf-8")),
                persona_map=_sample_persona_map(),
                look_library=_sample_look_library(),
                persona_reads=_sample_persona_reads(protected=False),
                positioning_by_model={"M1": _sample_positioning(pvr=0.13, reach=4596)},
                active_stage_models={"M1"},
                creator_look_fn=_fake_creator_look,
            )
            self.assertEqual(models_path.read_text(encoding="utf-8"), orig)

    def test_wake_events_wiring_non_breaking(self):
        from core import wake_events as WE
        from core import persona_outfit_propose as POP

        self.assertIn("persona_outfit_propose", WE.BY_EVENT)
        ev = WE.BY_EVENT["persona_outfit_propose"]
        self.assertEqual(ev["bot"], "strategist")
        self.assertFalse(ev["urgent"])

        fake_rows = [
            {
                "key": "persona_outfit_propose:M1:v1",
                "bot": "strategist",
                "event": "persona_outfit_propose",
                "kind": "outfit_propose",
                "ref": "M1",
                "model": "M1",
                "label": "Scarlett V1 outfit proposal (Pick A/B/C)",
            }
        ]
        with mock.patch.object(POP, "wake_candidates", return_value=fake_rows), \
             mock.patch.dict(os.environ, {"PERSONA_OUTFIT_PROPOSE_FORCE": "1"}):
            rows = ev["detector"]({"now": datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc)})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["bot"], "strategist")
        self.assertEqual(rows[0]["event"], "persona_outfit_propose")


if __name__ == "__main__":
    unittest.main()
