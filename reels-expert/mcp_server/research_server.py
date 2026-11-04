from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
for p in [ROOT, ROOT / "core"]:
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

try:
    from mcp.server.fastmcp import FastMCP
    _HAS_MCP = True
except Exception:
    FastMCP = None
    _HAS_MCP = False

from core.research import service


if _HAS_MCP:
    mcp = FastMCP("reels-research")

    @mcp.tool()
    def competitor_profile_get(
        handle_or_url: str,
        force_refresh: bool = False,
        profile_screenshot_count: int = 1,
        grid_screenshot_count: int = 3,
    ) -> dict:
        return service.competitor_profile_get(
            handle_or_url=handle_or_url,
            force_refresh=force_refresh,
            profile_screenshot_count=profile_screenshot_count,
            grid_screenshot_count=grid_screenshot_count,
        )

    @mcp.tool()
    def competitor_reels_get(
        creator_id: str,
        recent_count: int = 10,
        older_strong_count: int = 3,
        include_carousels: bool = True,
        force_refresh: bool = False,
    ) -> dict:
        return service.competitor_reels_get(
            creator_id=creator_id,
            recent_count=recent_count,
            older_strong_count=older_strong_count,
            include_carousels=include_carousels,
            force_refresh=force_refresh,
        )

    @mcp.tool()
    def reel_inspect(
        content_id: str,
        start_time: float | None = None,
        end_time: float | None = None,
        frame_interval: float | None = None,
        dense: bool = False,
        transcribe: bool = False,
        allow_approved_specialist: bool = False,
    ) -> dict:
        return service.reel_inspect(
            content_id=content_id,
            start_time=start_time,
            end_time=end_time,
            frame_interval=frame_interval,
            dense=dense,
            transcribe=transcribe,
            allow_approved_specialist=allow_approved_specialist,
        )

    @mcp.tool()
    def comment_sample_get(
        creator_id: str,
        content_ids: list[str],
        target_sample_size: int = 30,
        include_public_profile_clues: bool = True,
        force_refresh: bool = False,
    ) -> dict:
        return service.comment_sample_get(
            creator_id=creator_id,
            content_ids=content_ids,
            target_sample_size=target_sample_size,
            include_public_profile_clues=include_public_profile_clues,
            force_refresh=force_refresh,
        )

    @mcp.tool()
    def competitor_row_save(
        row_id: str | None = None,
        parent_revision_id: str | None = None,
        state: str = "DRAFT",
        source: dict | None = None,
        analysis: dict | None = None,
        evidence: dict | None = None,
        change_note: str | None = None,
    ) -> dict:
        return service.competitor_row_save(
            row_id=row_id,
            parent_revision_id=parent_revision_id,
            state=state,
            source=source,
            analysis=analysis,
            evidence=evidence,
            change_note=change_note,
        )

    @mcp.tool()
    def research_rows_get(
        approved_only: bool = True,
        creator_ids: list[str] | None = None,
        broad_personas: list[str] | None = None,
        positions: list[str] | None = None,
        reviewed_from: str | None = None,
        reviewed_to: str | None = None,
        include_evidence: bool = False,
        include_history: bool = False,
        limit: int = 100,
    ) -> dict:
        return service.research_rows_get(
            approved_only=approved_only,
            creator_ids=creator_ids,
            broad_personas=broad_personas,
            positions=positions,
            reviewed_from=reviewed_from,
            reviewed_to=reviewed_to,
            include_evidence=include_evidence,
            include_history=include_history,
            limit=limit,
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-schema", action="store_true", help="print known tools and exit")
    args = parser.parse_args(argv)
    if args.print_schema:
        tools = {
            "competitor_profile_get": {
                "handle_or_url": "string",
                "force_refresh": False,
                "profile_screenshot_count": 1,
                "grid_screenshot_count": 3,
            },
            "competitor_reels_get": {
                "creator_id": "ig:<id>",
                "recent_count": 10,
                "older_strong_count": 3,
                "include_carousels": True,
                "force_refresh": False,
            },
            "reel_inspect": {
                "content_id": "ig:<shortcode>",
                "start_time": None,
                "end_time": None,
                "frame_interval": None,
                "dense": False,
                "transcribe": False,
                "allow_approved_specialist": False,
            },
            "comment_sample_get": {
                "creator_id": "ig:<id>",
                "content_ids": ["ig:<shortcode>"],
                "target_sample_size": 30,
                "include_public_profile_clues": True,
                "force_refresh": False,
            },
            "competitor_row_save": {
                "row_id": None,
                "parent_revision_id": None,
                "state": "DRAFT",
                "source": {},
                "analysis": {},
                "evidence": {},
                "change_note": "",
            },
            "research_rows_get": {
                "approved_only": True,
                "creator_ids": [],
                "broad_personas": [],
                "positions": [],
                "reviewed_from": None,
                "reviewed_to": None,
                "include_evidence": False,
                "include_history": False,
                "limit": 100,
            },
        }
        print(json.dumps(tools, indent=2))
        return 0
    if not _HAS_MCP:
        print(
            "MCP runtime not installed. Add mcp to clients/requirements.txt and install dependencies."
        )
        return 1
    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
