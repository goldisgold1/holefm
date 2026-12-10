"""sourcing2-1202 (C-PS01 follow-ups after test run posmap-2, Dec 2): the all-at-once sort answer was cut at the output limit
(JSONDecodeError at char 5361, thinking tokens share the 8,192 budget), and one pile name carried a youth word although persona
age bands are adult only (rules of record, R-POSITIONING-CODEBOOK). Behaviour tests on stubs; nothing live is read or written."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT))
os.environ["PERSONA_MAP_STATE_DIR"] = tempfile.mkdtemp(prefix="pm-sb-")
import persona_map as PM  # noqa: E402


class _Resp:
    def __init__(self, body):
        self.ok, self.status_code, self.headers, self._b, self.text = True, 200, {"content-type": "application/json"}, body, ""

    def json(self):
        return self._b


class SortBudget(unittest.TestCase):
    def setUp(self):
        self.sent = []
        sent = self.sent
        answer = {"groups": [{"name": "Girl next door", "meaning": "m", "family": "Everyday", "members": ["@a", "@b"]}]}

        class FakeClient:
            def __init__(self, model=None):
                self.model = model

            def post(self, payload, timeout=None):
                sent.append(payload)
                return _Resp({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}], "usageMetadata": {}})
        mod = types.ModuleType("clients.gemini_client")
        mod.GeminiClient = FakeClient
        self._old = sys.modules.get("clients.gemini_client")
        sys.modules["clients.gemini_client"] = mod
        PM.CALL_HOOK = None

    def tearDown(self):
        if self._old is not None:
            sys.modules["clients.gemini_client"] = self._old
        else:
            sys.modules.pop("clients.gemini_client", None)

    def test_sort_all_gets_room_for_the_whole_market(self):
        reads = {h: {"usable": True, "name": "n", "who_she_is": "w", "role_to_him": "r", "presentation": "p"} for h in ("a", "b")}
        res = PM.sort_all(reads, real=True)
        self.assertEqual(res["groups"]["S1"]["members"], ["a", "b"])
        self.assertGreaterEqual(self.sent[0]["generationConfig"]["maxOutputTokens"], 32768)

    def test_one_creator_read_keeps_the_small_budget(self):
        PM._call([{"text": "x"}], PM.MODEL_READ, {"type": "OBJECT"})
        self.assertEqual(self.sent[0]["generationConfig"]["maxOutputTokens"], 8192)


class AdultWording(unittest.TestCase):
    def test_pile_name_drops_a_youth_word(self):
        groups = {"G1": {"level": "group", "members": ["a", "b", "c"], "status": "live"}}
        out, _ = PM.apply_names(groups, {"groups": [{"id": "G1", "name": "Secret Forbidden Teenage Girlfriend", "meaning": "m",
                                                     "same_as": "new"}]})
        self.assertEqual(out["G1"]["name"], "Secret Forbidden Girlfriend")

    def test_reader_name_drops_a_youth_word(self):
        pack = {"reels": [{"code": "X1"}], "images": [], "profile": {"bio": "hi", "highlights": []}}
        ans = {"evidence": [{"cite": "reel:X1", "saw": "s"}, {"cite": "bio", "saw": "s"}], "name": "Schoolgirl crush next door"}
        self.assertEqual(PM.checked(ans, pack)["name"], "crush next door")

    def test_ordinary_names_are_untouched(self):
        self.assertEqual(PM.adult_name("Playful Bedroom Content Creator"), "Playful Bedroom Content Creator")


if __name__ == "__main__":
    unittest.main()
