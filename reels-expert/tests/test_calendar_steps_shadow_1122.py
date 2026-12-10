"""Nov 22: a planned block with steps must not break the next day's people lane (the steps name was reused)."""
import sys
from datetime import date, timedelta
sys.path[:0] = ["core", "."]
import calendar_board as C


def test_block_steps_do_not_shadow_sop_steps(monkeypatch):
    sop = [{"kind": "sleep", "at": "23:30"}, {"kind": "wake", "at": "07:30"}]
    monkeypatch.setattr(C, "_sop_steps", lambda p: list(sop))
    monkeypatch.setattr(C, "_plan_times", lambda p, d: {})
    d0 = date(2026, 11, 23)
    blk = {"id": "flow", "title": "Daily workflow", "start": "09:00", "end": "10:00",
           "steps": [{"title": "Check Review"}, {"title": "Check Doctor"}]}
    days = {(d0 + timedelta(days=i)).isoformat(): {p: [dict(blk)] for p in C.PEOPLE} for i in range(-1, 3)}
    real = C._json_file
    monkeypatch.setattr(C, "_json_file",
                        lambda path, default=None: {"days": days} if str(path).endswith("day_plans.json") else real(path, default))
    out, _ = C.people_events(d0, d0 + timedelta(days=2), "Vincent")
    assert any(e.get("kind") == "sleep" for e in out)
