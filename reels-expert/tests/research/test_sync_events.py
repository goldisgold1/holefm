from __future__ import annotations

import json
import tempfile
from pathlib import Path

from core import sync


def run():
    with tempfile.TemporaryDirectory() as td:
        remote = Path(td) / "remote"
        local = Path(td) / "local"
        rel_remote = remote / "state" / "research" / "events" / "host-a.jsonl"
        rel_local = local / "state" / "research" / "events" / "host-a.jsonl"
        rel_remote.parent.mkdir(parents=True, exist_ok=True)
        rel_local.parent.mkdir(parents=True, exist_ok=True)
        rel_remote.write_text(
            "\n".join([
                json.dumps({"event_id": "evt_same", "created_at": "2026-01-01T00:00:01Z", "event_type": "content_sample_captured"}),
                json.dumps({"event_id": "evt_newer", "created_at": "2026-01-01T00:00:05Z", "event_type": "content_sample_captured"}),
            ]) + "\n",
            encoding="utf-8",
        )
        rel_local.write_text(
            "\n".join([
                json.dumps({"event_id": "evt_same", "created_at": "2026-01-01T00:00:10Z", "event_type": "content_sample_captured"}),
                json.dumps({"event_id": "evt_local_only", "created_at": "2026-01-01T00:00:11Z", "event_type": "content_sample_captured"}),
            ]) + "\n",
            encoding="utf-8",
        )

        sync.merge_tree(remote / "state", local / "state", prefix="state")
        merged = (local / "state" / "research" / "events" / "host-a.jsonl").read_text(encoding="utf-8").splitlines()
        assert any("evt_same" in l for l in merged)
        assert any("evt_newer" in l for l in merged)
        assert any("evt_local_only" in l for l in merged)
        # evt_same must keep the later local event_id timestamp
        parsed = [json.loads(l) for l in merged if "evt_same" in l]
        assert len(parsed) == 1
        assert parsed[0]["created_at"] == "2026-01-01T00:00:10Z"
    print("research sync merge test: ok")


if __name__ == "__main__":
    run()
