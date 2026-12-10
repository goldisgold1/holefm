"""lights3-1202 C-LH45 (load build Dec 2: the doctor, usr-frame and sale-feed run as modules and spent 27-42% of their CPU re-parsing
campaigns.json): dashboard/run_cached.py also runs a module (-m), exactly as `python -m` would (same sys.argv, sys.path[0], __main__,
relative imports), with the read cache loaded; the script form is unchanged. Temp folders only.
Run: .venv/bin/python -m unittest tests.test_l3_runcached_1202"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAP = ROOT / "dashboard" / "run_cached.py"
JOB = '''import json, sys
from . import sib
print(json.dumps({"argv": sys.argv, "path0": sys.path[0], "name": __name__, "sib": sib.X,
                  "cache": "dashboard_read_cache" in sys.modules}))
'''


def world():
    d = Path(tempfile.mkdtemp(prefix="l3rc-"))
    (d / "pkgx").mkdir()
    (d / "pkgx" / "__init__.py").write_text("")
    (d / "pkgx" / "sib.py").write_text("X = 7\n")
    (d / "pkgx" / "job.py").write_text(JOB)
    (d / "plain.py").write_text('import json, sys\nprint(json.dumps({"argv": sys.argv, "path0": sys.path[0], "name": __name__, '
                                '"cache": "dashboard_read_cache" in sys.modules}))\n')
    return d


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return json.loads(r.stdout.strip().splitlines()[-1])


STATE_PY = '''import threading
CAMPAIGNS = 'x'
_CAMPAIGNS_LOCK_LOCAL = threading.Lock()
def get_campaigns():
    return []
def get_campaign(i):
    return None
def read_campaigns_strict():
    return []
'''
CORE_JOB = '''import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import state
print(json.dumps({"file": getattr(state, "__file__", None), "wrapped": hasattr(getattr(state, "get_campaigns", None), "__wrapped__")}))
'''


def repo_like():
    """The real layout's trap: a data folder state/ at the working directory and core/state.py inside the package."""
    d = Path(tempfile.mkdtemp(prefix="l3rc2-"))
    (d / "state").mkdir()
    (d / "state" / "campaigns.json").write_text("{}")
    (d / "core").mkdir()
    (d / "core" / "state.py").write_text(STATE_PY)
    (d / "core" / "job.py").write_text(CORE_JOB)
    return d


class RunCached(unittest.TestCase):
    def test_real_layout_patches_core_state(self):
        d = repo_like()
        plain = run([sys.executable, "-m", "core.job"], d)
        wrapped = run([sys.executable, str(WRAP), "-m", "core.job"], d)
        self.assertTrue(str(plain["file"]).endswith("core/state.py"), plain)
        self.assertTrue(str(wrapped["file"]).endswith("core/state.py"), wrapped)   # never the empty state/ data folder
        self.assertTrue(wrapped["wrapped"], wrapped)
        self.assertFalse(plain["wrapped"])

    def test_module_like_python_m(self):
        d = world()
        plain = run([sys.executable, "-m", "pkgx.job", "run", "--x"], d)
        wrapped = run([sys.executable, str(WRAP), "-m", "pkgx.job", "run", "--x"], d)
        self.assertEqual(wrapped["argv"], plain["argv"])
        self.assertEqual(wrapped["path0"], plain["path0"])
        self.assertEqual((wrapped["name"], wrapped["sib"]), ("__main__", 7))
        self.assertTrue(wrapped["cache"])
        self.assertFalse(plain["cache"])

    def test_script_form_unchanged(self):
        d = world()
        plain = run([sys.executable, str(d / "plain.py"), "a"], d)
        wrapped = run([sys.executable, str(WRAP), str(d / "plain.py"), "a"], d)
        self.assertEqual((wrapped["argv"], wrapped["path0"], wrapped["name"]), (plain["argv"], plain["path0"], plain["name"]))
        self.assertTrue(wrapped["cache"])

    def test_usage(self):
        r = subprocess.run([sys.executable, str(WRAP), "-m"], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("usage", r.stderr)


if __name__ == "__main__":
    unittest.main()
