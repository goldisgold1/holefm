"""Dated notice cards close themselves once their date has passed (Coder 2026-11-12). Run: python tests/test_notice_autoclose_20261112.py"""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import notice_cards as NC  # noqa: E402

TODAY = "2026-11-12"


def task(i, key, date, history=None, status="planned"):
    h = history if history is not None else [{"at": "x", "action": "create", "reason": "r", "changes": {}}]
    return {"id": i, "source_key": key, "scheduled_date": date, "status": status, "owner": "chief", "history": h}


class FakeAV:
    def __init__(self, tasks):
        self.tasks, self.calls = tasks, []
    def _board(self):
        return None, "rev", {t["id"]: t for t in self.tasks}
    def _apply(self, wp, action, **kw):
        self.calls.append((action, kw["task_id"], kw["patch"], kw["reason"]))


class T(unittest.TestCase):
    def setUp(self):
        NC.STORE = Path(tempfile.mkdtemp()) / "notice_cards.json"

    def test_old_leaves_new_cancels(self):
        edited = [{"at": "x", "action": "create", "reason": "r", "changes": {}}, {"at": "y", "action": "update", "reason": "Elle", "changes": {}}]
        tasks = [
            task("past_flagged", "manual:v231-whatever-new-2026-11-10", "2026-11-10"),          # flagged at source, past -> cancel
            task("past_legacy", "manual:v231-volume-cos-2026-11-09", "2026-11-09"),             # old card, key family -> cancel
            task("today_flagged", "manual:v231-volume-cos-2026-11-12", TODAY),                  # today -> keep
            task("edited_flagged", "manual:v231-whatever-new-2026-11-08", "2026-11-08", edited),  # a person touched it -> keep
            task("non_notice", "manual:autoloop-bot-camp_0017:MAKE_REELS", "2026-11-01"),       # not a notice -> keep
            task("done_flagged", "manual:v231-whatever-new-2026-11-07", "2026-11-07", status="done"),  # already done -> keep
        ]
        NC.flag("past_flagged", "whatever-new-2026-11-10", "2026-11-10")
        NC.flag("today_flagged", "x", TODAY); NC.flag("edited_flagged", "x", "2026-11-08"); NC.flag("done_flagged", "x", "2026-11-07")
        av = FakeAV(tasks)
        dry = NC.sweep(dry=True, today=TODAY, tasks=tasks, av=av, wp=object())
        self.assertEqual(sorted(dry["ids"]), ["past_flagged", "past_legacy"])
        self.assertEqual(av.calls, [], "dry run must write nothing")
        live = NC.sweep(dry=False, today=TODAY, tasks=tasks, av=av, wp=object())
        self.assertEqual(sorted(live["cancelled"]), ["past_flagged", "past_legacy"])
        self.assertEqual({c[1] for c in av.calls}, {"past_flagged", "past_legacy"})
        for c in av.calls:
            self.assertEqual((c[0], c[2], c[3]), ("status", {"status": "cancelled"}, "notice date passed; a fresh card is written if still true"))

    def test_error_does_not_stop_rest(self):
        tasks = [task("a", "manual:v231-qaskdefault-2026-11-01", "2026-11-01"), task("b", "manual:v231-qaskdefault-2026-11-02", "2026-11-02")]
        av = FakeAV(tasks)
        orig = av._apply
        def boom(wp, action, **kw):
            if kw["task_id"] == "a":
                raise RuntimeError("x")
            return orig(wp, action, **kw)
        av._apply = boom
        r = NC.sweep(dry=False, today=TODAY, tasks=tasks, av=av, wp=object())
        self.assertEqual(r["cancelled"], ["b"]); self.assertEqual(len(r["errors"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
