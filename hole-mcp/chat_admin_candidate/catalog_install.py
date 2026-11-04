"""Opt-in catalog bridge for this inactive candidate.

Merge only after reviewed deployment; import alone never changes a catalog.
Copy this file and holeai_read_tools.json beside the connector package, add the
fixed Node dispatch described in INTEGRATION.md, and then explicitly call install.
"""
import json
from pathlib import Path

from hole_mcp.security import Fault

READ_TOOLS = json.loads(Path(__file__).with_name("holeai_read_tools.json").read_text(encoding="utf-8"))


def supported(backend, name, principal):
    spec = READ_TOOLS.get(name)
    return bool(spec and backend.config.get("enable_admin_reads", False)
                and getattr(backend, "node", None)
                and (not spec["ownerOnly"] or principal.role == "owner"))


def install(catalog):
    """Register only when the new activation flag is explicitly true."""
    if not catalog.backend.config.get("enable_admin_reads", False):
        return
    for name, spec in READ_TOOLS.items():
        if name in catalog.tools:
            raise ValueError("Candidate read tool collides with an existing tool")

        def handler(principal, args, name=name, spec=spec):
            principal.require(spec["scope"])
            if not supported(catalog.backend, name, principal):
                raise Fault("activation_required", "This additional read has not been activated", 403)
            return catalog.backend.node.call("admin_read." + name, principal, args)

        catalog.add(name, spec["description"], spec["inputSchema"], spec["scope"], handler,
                    read_only=True, destructive=False, open_world=False)
