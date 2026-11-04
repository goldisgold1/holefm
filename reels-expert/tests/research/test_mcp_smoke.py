from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "schemas" / "research" / "v1" / "fixtures"
EXPECTED_TOOLS = {
    "competitor_profile_get",
    "competitor_reels_get",
    "reel_inspect",
    "comment_sample_get",
    "competitor_row_save",
    "research_rows_get",
}


class ResearchMcpSmokeTests(unittest.TestCase):
    def test_exact_six_public_tools(self) -> None:
        from mcp_server import research_server

        self.assertTrue(research_server._HAS_MCP)
        tools = asyncio.run(research_server.mcp.list_tools())
        self.assertEqual({tool.name for tool in tools}, EXPECTED_TOOLS)

    def test_every_tool_has_request_and_response_fixture(self) -> None:
        for name in EXPECTED_TOOLS:
            request = json.loads((FIXTURES / f"{name}.request.json").read_text(encoding="utf-8"))
            response = json.loads((FIXTURES / f"{name}.response.json").read_text(encoding="utf-8"))
            self.assertIsInstance(request, dict)
            self.assertEqual(response["schema_version"], "research.v1")
            self.assertIn(response["status"], {"ok", "partial", "error"})
            self.assertIn("data", response)
            self.assertIn("missing", response)
            self.assertIn("warnings", response)
            self.assertIn("provenance", response)


if __name__ == "__main__":
    unittest.main()
