"""codefix-1129 FIX A: nothing top-level may follow the `if __name__ == "__main__":` guard in core/*.py.
Code below the guard does not exist yet when the file runs as a script/timer (`python -m core.X tick`): with
`raise SystemExit(main())` it is never defined at all, so a call to it is a NameError (carousel_sourcing._rules_for,
usr_frame._final_next_for/_all). Stricter than test_main_last_1125 (which only guards two files and only def/class):
 A1 no core/*.py (skip *.bak*) has a top-level def/class/assignment after a __main__ guard
 A2 break-test: the scanner flags a def and an assignment after a raising guard, and after a plain guard
 A3 break-test: a clean file (main last) is not flagged
"""
import ast
import os
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CORE = os.path.join(ROOT, "core")
_KINDS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign, ast.AugAssign)


def _is_main(node) -> bool:
    if not isinstance(node, ast.If):
        return False
    t = node.test
    return (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == "__name__"
            and any(isinstance(c, ast.Constant) and c.value == "__main__" for c in t.comparators))


def after_main(path) -> list:
    """Top-level defs/assignments that follow a __main__ guard, as name@line."""
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except (SyntaxError, UnicodeDecodeError, OSError):
        return []
    seen, bad = False, []
    for node in tree.body:
        if _is_main(node):
            seen = True
        elif seen and isinstance(node, _KINDS):
            name = getattr(node, "name", None)
            if name is None:
                tgt = node.targets[0] if isinstance(node, ast.Assign) else node.target
                name = ast.unparse(tgt)
            bad.append(f"{name}@{node.lineno}")
    return bad


def scan(core_dir) -> dict:
    out = {}
    for fn in sorted(os.listdir(core_dir)):
        if fn.endswith(".py") and ".bak" not in fn:
            b = after_main(os.path.join(core_dir, fn))
            if b:
                out[fn] = b
    return out


class NoCodeAfterMain(unittest.TestCase):
    def test_a1_core_clean(self):
        self.assertEqual(scan(CORE), {}, "top-level code after the __main__ guard (move it above the guard)")

    def test_a2_break_flags_code_after_guard(self):
        d = tempfile.mkdtemp(prefix="cam-")
        with open(os.path.join(d, "bad_raise.py"), "w") as f:
            f.write("def main():\n    return _late()\n\nif __name__ == \"__main__\":\n    raise SystemExit(main())\n\n"
                    "def _late():\n    return 1\nX = 2\n")
        with open(os.path.join(d, "bad_plain.py"), "w") as f:
            f.write("if __name__ == \"__main__\":\n    print(1)\n\nclass Late:\n    pass\n")
        got = scan(d)
        self.assertEqual(got.get("bad_raise.py"), ["_late@7", "X@9"])
        self.assertEqual(got.get("bad_plain.py"), ["Late@4"])

    def test_a3_break_clean_file_passes(self):
        d = tempfile.mkdtemp(prefix="cam-")
        with open(os.path.join(d, "good.py"), "w") as f:
            f.write("import os\nX = 1\n\ndef main():\n    return 0\n\nif __name__ == \"__main__\":\n    raise SystemExit(main())\n")
        self.assertEqual(scan(d), {})


if __name__ == "__main__":
    unittest.main()
