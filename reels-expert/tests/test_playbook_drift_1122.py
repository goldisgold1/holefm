"""poscards-1122 Task 10: one codebook in every playbook + the drift test.

Every playbook links state/playbooks/codebook.md (generated from state/positioning_codebook.json) and never restates
persona / face-body values, a banned dimension (ethnicity, race, age look, nationality) or a cluster definition list.
drift() scans every *.md in the playbook folder except codebook.md, *.bak-* and the data rows of
brief-cluster-bank-1119.md (table lines starting "| ig:"). Run: sudo -u admin python3 tests/test_playbook_drift_1122.py
Read only (the live playbooks + the codebook); the detection tests use temp dirs."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import positioning_codebook as PC  # noqa: E402

PB = ROOT / "state" / "playbooks"
PERSONA_HINT = re.compile(r"(?i)\b(girl.next.door|baddie|gym girl|goth|cosplay|glamour|e-?girl|college[- ]coded|mature[- ]coded)\b")
BANNED_DIM = re.compile(r"(?i)\b(ethnicity|race|age look|age_look|nationality)\b\s*[:(]")
CLUSTER_DEF = re.compile(r"(?i)\b(situation|central_action)\s*=")
BANK_ROW = "| ig:"


def _labels(book: dict) -> list[str]:
    vals = ((book.get("dims") or {}).get("persona") or {}).get("values") or {}
    out = [str(v.get("label") or "") for v in vals.values()] + list(vals)
    return sorted({x for x in out if x}, key=len, reverse=True)


def drift(playbook_dir: Path, book: dict) -> list[str]:
    """'<file>:<line>: <reason>' for every playbook line that restates what only the codebook may hold."""
    labels = [re.compile(re.escape(x), re.I) for x in _labels(book)]
    out = []
    for f in sorted(Path(playbook_dir).glob("*.md")):
        if f.name == "codebook.md" or ".bak-" in f.name:
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if f.name == "brief-cluster-bank-1119.md" and line.startswith(BANK_ROW):
                continue
            rest = line
            for rx in labels:
                rest = rx.sub(" ", rest)
            if BANNED_DIM.search(line):
                out.append(f"{f.name}:{n}: banned dimension ({BANNED_DIM.search(line).group(1)})")
            elif PERSONA_HINT.search(rest):
                out.append(f"{f.name}:{n}: persona label outside the codebook ({PERSONA_HINT.search(rest).group(1)})")
            elif CLUSTER_DEF.search(line):
                out.append(f"{f.name}:{n}: cluster definition list outside codebook.md")
    return out


class Drift(unittest.TestCase):
    def setUp(self):
        self.book = PC.load()
        self.dir = PB

    def test_no_playbook_defines_values_outside_the_codebook(self):
        self.assertEqual(drift(self.dir, self.book), [])

    def test_drift_detects_a_restated_value(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.md").write_text("Persona options: Baddie / luxury, Girl next door\n")
            self.assertEqual(len(drift(Path(d), self.book)), 1)

    def test_drift_detects_a_banned_dimension(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.md").write_text("face / age look (adult only) / hair\n")
            self.assertTrue(drift(Path(d), self.book))

    def test_codebook_label_itself_is_fine(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.md").write_text("Pick `glamour` (Glamour / model) or Goth / alternative from codebook.md\n")
            self.assertEqual(drift(Path(d), self.book), [])

    def test_codebook_md_is_fresh(self):
        self.assertEqual((self.dir / "codebook.md").read_text(), PC.render_md(self.book, PC.clusters()))

    def test_every_bot_playbook_links_the_codebook(self):
        for f in ("market.md", "analyst.md", "strategist.md", "README.md", "story_maker.md", "image_producer.md"):   # + Task 15
            self.assertIn("codebook.md", (self.dir / f).read_text(), f)

    # Task 7 landed (Nov 22): market_supply keyword buckets removed.
    def test_no_keyword_buckets_left_in_code(self):
        import market_supply as MS
        self.assertFalse([k for k, *_ in MS.DIMS if k in ("ethnicity", "persona", "build", "chest", "hair")])


if __name__ == "__main__":
    unittest.main()
