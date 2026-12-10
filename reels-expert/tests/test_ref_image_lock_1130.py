"""face-lock-1130: her reference pictures (face, teeth) change only when Vincent is signed in.
Loads only the one helper from dashboard/app.py (importing the whole app reads live config)."""
import ast, unittest
from pathlib import Path
SRC = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"

def _helper():
    tree = ast.parse(SRC.read_text())
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_ref_image_refusal"), None)
    if fn is None:
        raise AssertionError("_ref_image_refusal is missing from dashboard/app.py")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(SRC), "exec"), ns)
    return ns["_ref_image_refusal"]

class RefImageLock(unittest.TestCase):
    def test_other_person_refused(self):
        f = _helper()
        self.assertTrue(f({"character_image": "data:x"}, "Elle"))
        self.assertTrue(f({"teeth_image": "data:x"}, None))
    def test_vincent_allowed(self):
        self.assertIsNone(_helper()({"character_image": "data:x"}, "Vincent"))
    def test_other_settings_untouched(self):
        f = _helper()
        self.assertIsNone(f({"setting_auto": True}, "Elle"))
        self.assertIsNone(f({"character_image": ""}, "Elle"))
    def test_route_calls_the_guard_before_saving(self):
        src = SRC.read_text()
        i = src.rindex('if u.path == "/api/settings":')  # the POST route is the last one
        block = src[i:i + 600]
        self.assertIn("_ref_image_refusal(body, self._ops_person())", block)
        self.assertLess(block.index("_ref_image_refusal"), block.index("save_mc_settings(body)"))
