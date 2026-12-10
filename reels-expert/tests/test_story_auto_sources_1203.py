"""storycar-1203 part 1 + 2 (HUD): automatic Story sources and the Story Picker on Elle's HUD API.
  A1 a creator whose counted v2 card has her persona is added by itself (by "auto: positioning match"), Elle's approve not needed
  A2 a creator Elle removed (or paused) is never added again; a different persona is never added
  A3 dry run adds nothing
  H1 GET part=picks returns the Picker pipeline; POST overrule by Elle empties the slot; a stranger is refused
Run: python3 -m unittest tests.test_story_auto_sources_1203"""
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sas1203_"))
os.environ["SP_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import story_sources as SS  # noqa: E402
import story_picker as SP  # noqa: E402


def card(persona):
    return {"v": 2, "persona": {"value": persona}, "checks": {"counted": True}, "face_body": {}}


OURS = [{"id": "M1", "name": "Scarlett", "codes": {"persona": "everyday"}}]


class FakeSI:
    def __init__(self):
        self.d = {"handles": {"old": {"active": True}, "removed": {"active": False, "removed_by": "Elle"},
                              "paused1": {"active": True, "paused": {"manual": True}}},
                  "items": {"old:1": {"id": "old:1", "handle": "old", "type": "selfie", "media_type": "image"}}}
        self.added = []

    def _read(self):
        return self.d

    @contextmanager
    def _locked(self):
        yield self.d

    def add_handle(self, h, by, note=None):
        self.added.append((h, by))
        self.d["handles"][h] = {"active": True, "added_by": by}
        return {"handle": h}

    def media_link(self, i):
        return {"url": "https://x/" + i}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Auto(unittest.TestCase):
    def setUp(self):
        self.si = FakeSI()
        self.cards = {"newgirl": card("everyday"), "removed": card("everyday"), "paused1": card("everyday"), "other": card("glamour"),
                      "old": card("everyday")}
        SS._codes = lambda model, ours: {"persona": "everyday"}

    def test_a1_a2_auto_add_matches_only_new(self):
        r = SS.auto_add("M1", cards=self.cards, ours=OURS, si=self.si)
        self.assertEqual([a["handle"] for a in r["added"]], ["newgirl"])
        self.assertEqual(self.si.added, [("newgirl", SS.AUTO_BY)])
        r2 = SS.auto_add("M1", cards=self.cards, ours=OURS, si=self.si)
        self.assertEqual(r2["added"], [])

    def test_a3_dry_adds_nothing(self):
        r = SS.auto_add("M1", dry=True, cards=self.cards, ours=OURS, si=self.si)
        self.assertEqual(len(r["added"]), 1)
        self.assertEqual(self.si.added, [])


class Hud(unittest.TestCase):
    def test_h1_picks_and_overrule(self):
        si = FakeSI()
        SP.INSPO_HOOK = si
        SP.ACCOUNTS_HOOK = lambda: [{"account": "acc1", "label": "One", "model": "M1"}]
        SP.HOLD_HOOK = lambda: None
        day = SP.window()[0]
        SP.pick_save("acc1", day, "selfie", "old:1", request_id="storypicker-h1")
        code, body = SS.api("GET", "Elle", {"part": "picks"})
        self.assertEqual(code, 200)
        self.assertEqual(body["accounts"][0]["picked"], 1)
        code, body = SS.api("POST", "Elle", {"action": "overrule", "account": "acc1", "day": day, "slot": "selfie", "reason": "no"})
        self.assertEqual(code, 200, body)
        self.assertEqual(SP.pipeline()["accounts"][0]["picked"], 0)
        self.assertEqual(SS.api("POST", "Someone", {"action": "overrule"})[0], 403)


if __name__ == "__main__":
    unittest.main()
