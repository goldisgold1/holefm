"""upbank-1125 Task 0.1: no top-level def/class after `if __name__ == "__main__":` (a function defined below the main block does not
exist yet when the file runs as a script: market_desire's `cards` printed "analyst card error name 'retired_handles' is not defined").
 M1 every core/*.py (skip *.bak*): no top-level def/class follows the __main__ guard -> list offenders (only CALLED_FROM_MAIN must be clean)
 M2 `python core/market_desire.py cards --dry` on a temp copy of its state prints no "analyst card error"
Usage: python tests/test_main_last_1125.py [core_dir]   (core_dir lets the break-test point at a temp copy)
"""
import ast
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "core")
CALLED_FROM_MAIN = {"market_desire.py", "sourcing.py"}   # the two whose misplaced function the main path reaches (plan Task 0.1)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def _is_main(node):
    return (isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "__name__")


def offenders(path):
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []
    seen, bad = False, []
    for node in tree.body:
        if _is_main(node):
            seen = True
        elif seen and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bad.append(node.name)
    return bad


allbad = {}
for fn in sorted(os.listdir(CORE)):
    if fn.endswith(".py") and ".bak" not in fn:
        b = offenders(os.path.join(CORE, fn))
        if b:
            allbad[fn] = b
mine = {k: v for k, v in allbad.items() if k in CALLED_FROM_MAIN}
check("M1 market_desire.py and sourcing.py define nothing below the main block", not mine, mine)
others = sorted(k for k in allbad if k not in CALLED_FROM_MAIN)
print("INFO other files with defs below main (not on a main path, listed only):", others)

T = tempfile.mkdtemp(prefix="ml-")
for f in ("desire_pos_cards.json", "market_desire.json", "market_owner.json", "source_filter_queue.json", "source_video_fit.json",
          "usr_library.json"):
    try:
        shutil.copy(os.path.join(ROOT, "state", f), T)
    except OSError:
        pass
before = sorted(os.listdir(T))
p = subprocess.run([sys.executable, os.path.join(CORE, "market_desire.py"), "cards", "--dry"], cwd=ROOT, capture_output=True,
                   text=True, timeout=300, env={**os.environ, "MD_STATE_DIR": T})
check("M2 cards --dry prints no 'analyst card error'", "analyst card error" not in p.stdout and p.returncode == 0,
      (p.returncode, [l for l in p.stdout.splitlines() if "error" in l][:3], p.stderr[-300:]))
check("M2b dry run wrote no new file into the temp state", sorted(os.listdir(T)) == before, sorted(os.listdir(T)))
shutil.rmtree(T, ignore_errors=True)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
