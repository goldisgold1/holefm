"""lights3-1202 C-LH44: the agency Marketing instance was restarted every 2 minutes because the provision copied the owner's
livemap.json (a data file rewritten every few minutes) as if it were code. Temp folders only (SRC and the instance are temp dirs):
  P1 a rewritten livemap.json / run_schedule.json is not a code change (sync_code False) and is never copied into the instance
  P2 a real code change in dashboard/assets still is (sync_code True)
Run: .venv/bin/python -m unittest tests.test_l3_provision_1202"""
import importlib.util
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("provision_l3", ROOT / "tools" / "tenants" / "provision.py")
PV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PV)


def world():
    src, dest = Path(tempfile.mkdtemp(prefix="l3src-")), Path(tempfile.mkdtemp(prefix="l3dst-"))
    (src / "core").mkdir()
    (src / "core" / "x.py").write_text("X = 1\n")
    (src / "dashboard" / "assets" / "hole").mkdir(parents=True)
    (src / "dashboard" / "assets" / "hole" / "hf-x.js").write_text("// ui\n")
    (src / "dashboard" / "assets" / "hole" / "livemap.json").write_text('{"v": 1}')
    (src / "dashboard" / "assets" / "hole" / "run_schedule.json").write_text('{"v": 1}')
    PV.SRC = src
    PV.DRY = False
    PV.CODE_DIRS = ["dashboard/assets"]
    PV.CODE_FILES = []
    PV.sync_code(dest)   # first copy
    return src, dest


class Provision(unittest.TestCase):
    def test_p1_data_file_is_not_code(self):
        src, dest = world()
        time.sleep(1.1)
        (src / "dashboard" / "assets" / "hole" / "livemap.json").write_text('{"v": 2, "owner data": true}')
        (src / "dashboard" / "assets" / "hole" / "run_schedule.json").write_text('{"v": 2}')
        self.assertFalse(PV.sync_code(dest))
        self.assertFalse((dest / "dashboard" / "assets" / "hole" / "livemap.json").exists())
        self.assertFalse((dest / "dashboard" / "assets" / "hole" / "run_schedule.json").exists())

    def test_p1b_atomic_rewrite_folder_time_is_not_code(self):   # the live timer replaces the file: the folder's time changes
        import os
        src, dest = world()
        time.sleep(1.1)
        hole = src / "dashboard" / "assets" / "hole"
        (hole / ".livemap.tmp").write_text('{"v": 3}')
        os.replace(hole / ".livemap.tmp", hole / "livemap.json")
        self.assertFalse(PV.sync_code(dest))

    def test_p2_code_change_still_counts(self):
        src, dest = world()
        time.sleep(1.1)
        (src / "dashboard" / "assets" / "hole" / "hf-x.js").write_text("// ui v2\n")
        self.assertTrue(PV.sync_code(dest))
        self.assertEqual("// ui v2\n", (dest / "dashboard" / "assets" / "hole" / "hf-x.js").read_text())


if __name__ == "__main__":
    unittest.main()
