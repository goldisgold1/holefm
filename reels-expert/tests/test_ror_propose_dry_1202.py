"""C-LH19 (finish list Dec 2): "rules_of_record propose --dry" must not write (it added a pending rule change anyway).
  D1 the real CLI, propose ... --dry: the rule table and the change log are byte-for-byte unchanged; it prints what it would add,
     marked dry
  D2 the same command without --dry still adds exactly one pending change (the normal path is untouched)
  D3 propose(dry=True) called as a function writes nothing either
The module is copied into a temp root (its state folder is ROOT/state), so nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_ror_propose_dry_1202
"""
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PY = sys.executable


def _root():
    r = Path(tempfile.mkdtemp(prefix="ror-dry-"))
    (r / "core").mkdir()
    (r / "state").mkdir()
    shutil.copy2(REPO / "core" / "rules_of_record.py", r / "core" / "rules_of_record.py")
    table = {"version": "2026.12.01-1", "effective": "2026-12-01T00:00:00Z", "rules": [{"id": "R-X", "area": "A", "text": "old",
             "value": 1, "source": "s", "code": None}], "pending": [], "history": [{"version": "2026.12.01-1",
             "effective": "2026-12-01T00:00:00Z", "by": "t", "words": "w", "changes": []}], "watch": [], "watch_hashes": {}}
    (r / "state" / "rules_of_record.json").write_text(json.dumps(table), encoding="utf-8")
    return r


def _sig(r):
    out = {}
    for n in ("rules_of_record.json", "rule_changes.jsonl", "rules_of_record.md"):
        p = r / "state" / n
        out[n] = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
    out["files"] = sorted(x.name for x in (r / "state").iterdir())
    return out


def _cli(r, *extra):
    cmd = [PY, str(r / "core" / "rules_of_record.py"), "propose", "R-X", "--text", "new text", "--value", "2",
           "--words", "Vincent: test words", "--reason", "test", *extra]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=str(r), stdin=subprocess.DEVNULL)


class ProposeDry(unittest.TestCase):
    def test_d1_cli_dry_writes_nothing(self):
        r = _root()
        before = _sig(r)
        p = _cli(r, "--dry")
        self.assertEqual(0, p.returncode, p.stderr[-800:])
        self.assertEqual(before, _sig(r), "a dry run changed the rule table or its log")
        out = json.loads(p.stdout)
        self.assertTrue(out.get("dry"), out)
        self.assertEqual("R-X", out.get("rule"))

    def test_d2_cli_without_dry_still_writes_one_pending(self):
        r = _root()
        p = _cli(r)
        self.assertEqual(0, p.returncode, p.stderr[-800:])
        t = json.loads((r / "state" / "rules_of_record.json").read_text())
        self.assertEqual(1, len(t["pending"]))
        self.assertEqual("new text", t["pending"][0]["text"])
        self.assertNotIn("dry", t["pending"][0])

    def test_d3_function_dry_writes_nothing(self):
        r = _root()
        spec = importlib.util.spec_from_file_location("ror_dry_fn", r / "core" / "rules_of_record.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.TABLE, r / "state" / "rules_of_record.json")
        before = _sig(r)
        item = m.propose("R-X", "new", 2, "Vincent: words", "why", dry=True)
        self.assertTrue(item.get("dry"))
        self.assertEqual(before, _sig(r))


if __name__ == "__main__":
    unittest.main()
