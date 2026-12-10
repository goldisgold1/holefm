"""lights2-1202 C-LH20 / C-LH38: chat_loop_view.summaries() reads the DB path when called, so a sandbox (or a test) that points DB
elsewhere is obeyed; the simulator guard refuses /opt/holeai. Temp files only: the live chat DB is never named as a path to open.
Run: .venv/bin/python -m unittest tests.test_lights2_iso_1202"""
import importlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))


def db(rows):
    p = Path(tempfile.mkdtemp(prefix="clv_")) / "w.sqlite"
    con = sqlite3.connect(p)
    con.execute("create table records (kind text, id text, data text)")
    for i, r in enumerate(rows):
        con.execute("insert into records values ('meta', ?, ?)", (f"chat_loop_summary:{i}", json.dumps(r)))
    con.commit()
    con.close()
    return str(p)


class ChatLoopPath(unittest.TestCase):
    def test_a_rebound_db_is_obeyed(self):
        a, b = db([{"x": "a"}]), db([{"x": "b"}, {"x": "b2"}])
        os.environ["CHATLOOP_DB"] = a
        try:
            CLV = importlib.import_module("chat_loop_view")
            CLV = importlib.reload(CLV)
        finally:
            os.environ.pop("CHATLOOP_DB", None)
        self.assertEqual(CLV.DB, a)
        CLV.DB = b   # what the simulator's rebind does
        CLV._MEMO.clear()
        self.assertEqual([r["x"] for r in CLV.summaries()], ["b", "b2"])

    def test_guard_refuses_holeai(self):
        sys.path.insert(0, str(ROOT / "tests" / "sim"))
        import guard
        self.assertTrue(any(p.startswith("/opt/holeai") for p in guard.NO_READ))


if __name__ == "__main__":
    unittest.main()
