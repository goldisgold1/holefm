"""Start the official WaveSpeed MCP server using the local project credential.

The key stays in .env or the process environment and is never copied into
Codex's MCP configuration or printed to stdio.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "@wavespeed/mcp@1.0.7"


def main() -> int:
    env = os.environ.copy()
    if not env.get("WAVESPEED_API_KEY"):
        key = dotenv_values(ROOT / ".env").get("WAVESPEED_API_KEY")
        if key:
            env["WAVESPEED_API_KEY"] = str(key)
    if not env.get("WAVESPEED_API_KEY"):
        print("WaveSpeed MCP needs WAVESPEED_API_KEY in the process environment or project .env.", file=sys.stderr)
        return 1

    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not npx:
        print("WaveSpeed MCP needs Node.js npx on PATH.", file=sys.stderr)
        return 1
    return subprocess.call([npx, "-y", PACKAGE], env=env, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
