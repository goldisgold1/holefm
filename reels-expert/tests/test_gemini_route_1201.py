"""clients/gemini_route: Google first, OpenRouter when Google cannot answer. Temp folder only, never the network."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PAYLOAD = {"contents": [{"role": "user", "parts": [
    {"text": "label this"}, {"inlineData": {"mimeType": "video/mp4", "data": "QUJD"}},
    {"inlineData": {"mimeType": "image/jpeg", "data": "REVG"}}]}],
    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 16384,
                         "thinkingConfig": {"thinkingLevel": "minimal"},
                         "responseSchema": {"type": "OBJECT", "required": ["format"], "properties": {
                             "format": {"type": "STRING", "enum": ["skit", "dance"]},
                             "fits": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"fit": {"type": "NUMBER"}}}}}}}}
DEPLETED = (402, {"error": {"message": "Your prepayment credits are depleted."}})
OR_OK = (200, {"model": "google/gemini-3.1-flash-lite", "choices": [{"message": {"content": '{"format": "skit"}'},
                                                                     "finish_reason": "stop"}],
               "usage": {"prompt_tokens": 900, "completion_tokens": 40, "total_tokens": 940, "cost": 0.0003}})


class Route(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        t = Path(self.td.name)
        os.environ["GEMINI_ROUTE_STATE_DIR"] = str(t)
        os.environ["GEMINI_ROUTE_ENV_FILE"] = str(t / ".env")
        os.environ.pop("OPENROUTER_API_KEY", None)
        os.environ.pop("GEMINI_FALLBACK_OFF", None)
        (t / ".env").write_text("OPENROUTER_API_KEY=or-test\n")
        from clients import gemini_route
        self.R = importlib.reload(gemini_route)
        self.or_calls = []

    def tearDown(self):
        self.td.cleanup()

    def _or(self, answer):
        def f(body, key, timeout):
            self.or_calls.append((body, key))
            return answer
        return f

    def _rows(self):
        return [json.loads(x) for x in self.R.LOG.read_text().splitlines()] if self.R.LOG.is_file() else []

    def test_google_ok_is_returned_untouched_and_openrouter_is_not_called(self):
        g = {"candidates": [{"content": {"parts": [{"text": "hi"}]}}], "usageMetadata": {"totalTokenCount": 5}}
        self.R.GOOGLE_POST = lambda *a: (200, g)
        self.R.OR_POST = self._or(OR_OK)
        r = self.R.post("gemini-3.1-flash-lite", "gk", PAYLOAD)
        self.assertTrue(r.ok)
        self.assertEqual(r.json(), g)
        self.assertEqual(self.or_calls, [])
        self.assertEqual(self._rows(), [])

    def test_depleted_credit_is_answered_by_openrouter_in_google_shape(self):
        self.R.GOOGLE_POST = lambda *a: DEPLETED
        self.R.OR_POST = self._or(OR_OK)
        r = self.R.post("gemini-3.1-flash-lite", "gk", PAYLOAD)
        self.assertTrue(r.ok)
        self.assertTrue(r.headers["content-type"].startswith("application/json"))
        d = r.json()
        self.assertEqual(d["candidates"][0]["content"]["parts"][0]["text"], '{"format": "skit"}')
        self.assertEqual(d["usageMetadata"]["promptTokenCount"], 900)
        self.assertTrue(d["usageMetadata"]["viaOpenRouter"])
        body, key = self.or_calls[0]
        self.assertEqual(key, "or-test")
        self.assertEqual(body["model"], "google/gemini-3.1-flash-lite")
        kinds = [p["type"] for p in body["messages"][0]["content"]]
        self.assertEqual(kinds, ["text", "video_url", "image_url"])
        self.assertEqual(body["messages"][0]["content"][1]["video_url"]["url"], "data:video/mp4;base64,QUJD")
        sch = body["response_format"]["json_schema"]["schema"]
        self.assertEqual(sch["type"], "object")
        self.assertEqual(sch["properties"]["format"], {"type": "string", "enum": ["skit", "dance"]})
        self.assertEqual(sch["properties"]["fits"]["items"]["properties"]["fit"]["type"], "number")
        self.assertEqual((body["max_tokens"], body["temperature"], body["reasoning"]), (16384, 0.2, {"effort": "minimal"}))
        row = self._rows()[-1]
        self.assertEqual((row["result"], row["cost_usd"]), ("answered by OpenRouter", 0.0003))
        self.assertNotIn("or-test", json.dumps(row))

    def test_ordinary_google_error_does_not_fall_back(self):
        bad = (400, {"error": {"message": "response_schema enum cannot be empty"}})
        self.R.GOOGLE_POST = lambda *a: bad
        self.R.OR_POST = self._or(OR_OK)
        r = self.R.post("gemini-3.1-flash-lite", "gk", PAYLOAD)
        self.assertEqual((r.ok, r.status_code), (False, 400))
        self.assertEqual(r.json(), bad[1])
        self.assertEqual(self.or_calls, [])

    def test_openrouter_failing_too_returns_googles_own_error(self):
        self.R.GOOGLE_POST = lambda *a: DEPLETED
        self.R.OR_POST = self._or((402, {"error": {"message": "Insufficient credits"}}))
        r = self.R.post("gemini-3.1-flash-lite", "gk", PAYLOAD)
        self.assertEqual(r.status_code, 402)
        self.assertIn("depleted", r.json()["error"]["message"])
        self.assertIn("OpenRouter 402", self._rows()[-1]["result"])

    def test_uploaded_file_reference_is_not_sent_to_openrouter(self):
        p = {"contents": [{"role": "user", "parts": [{"fileData": {"fileUri": "files/abc", "mimeType": "video/mp4"}}]}]}
        self.R.GOOGLE_POST = lambda *a: DEPLETED
        self.R.OR_POST = self._or(OR_OK)
        r = self.R.post("gemini-3.1-pro-preview", "gk", p)
        self.assertEqual(r.status_code, 402)
        self.assertEqual(self.or_calls, [])
        self.assertIn("not translatable", self._rows()[-1]["result"])

    def test_off_switch_and_daily_cap(self):
        self.R.GOOGLE_POST = lambda *a: DEPLETED
        self.R.OR_POST = self._or(OR_OK)
        self.R.OFF_FILE.write_text("")
        self.assertEqual(self.R.post("m", "gk", PAYLOAD).status_code, 402)
        self.assertEqual(self.or_calls, [])
        self.R.OFF_FILE.unlink()
        self.R.DAY_CAP_USD = 0.0005
        self.assertTrue(self.R.post("m", "gk", PAYLOAD).ok)          # 0.0003 spent
        self.assertTrue(self.R.post("m", "gk", PAYLOAD).ok)          # 0.0006 spent: at the cap now
        self.assertEqual(self.R.post("m", "gk", PAYLOAD).status_code, 402)
        self.assertEqual(len(self.or_calls), 2)
        self.assertIn("daily cap", self._rows()[-1]["result"])

    def test_no_connection_to_google_falls_back_or_reraises(self):
        def down(*a):
            raise ConnectionError("no route")
        self.R.GOOGLE_POST = down
        self.R.OR_POST = self._or(OR_OK)
        self.assertTrue(self.R.post("m", "gk", PAYLOAD).ok)
        self.R.OR_POST = self._or((500, {}))
        with self.assertRaises(ConnectionError):
            self.R.post("m", "gk", PAYLOAD)


if __name__ == "__main__":
    unittest.main()
