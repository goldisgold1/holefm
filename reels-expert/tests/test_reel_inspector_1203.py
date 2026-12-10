"""checklist-1203 (Vincent Dec 3 2026: the Reel Worker self-checks, the Reel Inspector is gate 2, Elle audits it; both follow ONE
checklist, trained by an answer key and per-line scores). Rules proven here, all in temp folders:
  V1 the line ids come from the checklist file itself (one home), nothing hard-coded
  V2 an answer line `file | verdict | lines | seconds | confidence | saw` is accepted only when every part is valid; each refusal
     says why (unknown line, PASS with a fault line, FAIL without a line, bad seconds, bad confidence, no evidence)
  V3 the verdict tool stores a shadow verdict once per request_id, in its own store only, and says it never gates posting
  S1 score per checklist line with counts (flagged by Elle, caught, false alarms), bar 80% per line
  S2 UNSURE and missing answers count as not caught (never as a pass), and are counted
  S3 example rows (shown in the checklist) never count in the score
  S4 an always-PASS checker scores 0 on every fault line even though its PASS agreement is perfect
  S5 three-way: each pair of judges (worker, inspector, Elle) gets its agreement where both answered
Run: python3 -m unittest tests.test_reel_inspector_1203"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="ri1203_")
os.environ["RI_STATE_DIR"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import reel_inspector as RI  # noqa: E402

CHECK = """# x
### FACE · Her face
- Look at: a
### BODY · Her body
- Look at: b
### CAPTIONS · Captions
- Look at: c
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def ids():
    return RI.line_ids(CHECK)


class Lines(unittest.TestCase):
    def test_v1_ids_from_the_file(self):
        self.assertEqual(ids(), ["FACE", "BODY", "CAPTIONS"])

    def test_v1_real_checklist_has_the_owner_lines(self):
        real = RI.line_ids()
        for need in ("FACE", "HAIR", "BODY", "CLOTHES", "GLITCH", "BACKGROUND", "SOURCE", "FIRST_FRAME", "CAPTIONS", "AUDIO"):
            self.assertIn(need, real)


class Parse(unittest.TestCase):
    def ok(self, s):
        return RI.parse_answer(s, ids())

    def bad(self, s, word):
        with self.assertRaises(RI.Refused) as cm:
            RI.parse_answer(s, ids())
        self.assertIn(word, str(cm.exception))

    def test_v2_valid_answers(self):
        a = self.ok("rk-01.mp4 | FAIL | FACE+BODY | 2-5.5 | high | her face changes when she turns")
        self.assertEqual((a["file"], a["verdict"], a["lines"], a["seconds"], a["confidence"]),
                         ("rk-01.mp4", "FAIL", ["FACE", "BODY"], "2-5.5", "high"))
        self.assertEqual(self.ok("rk-02.mp4 | PASS | OK | - | medium")["lines"], [])
        self.assertEqual(self.ok("rk-03.mp4 | fix | captions | 3 | low | one layer of wrong words; fix: regenerate without captions")["verdict"], "FIX")
        self.assertEqual(self.ok("rk-04.mp4 | UNSURE | FACE | 1 | low | too dark to see her face")["verdict"], "UNSURE")

    def test_v2_refusals_say_why(self):
        self.bad("rk-01.mp4 | FAIL | NOSE | 2 | high | x", "NOSE")
        self.bad("rk-01.mp4 | PASS | FACE | - | high", "PASS")
        self.bad("rk-01.mp4 | FAIL | OK | 2 | high | x", "line")
        self.bad("rk-01.mp4 | FAIL | FACE | soon | high | x", "second")
        self.bad("rk-01.mp4 | FAIL | FACE | 5-2 | high | x", "second")
        self.bad("rk-01.mp4 | FAIL | FACE | 2 | sure | x", "confidence")
        self.bad("rk-01.mp4 | FAIL | FACE | 2 | high", "saw")
        self.bad("rk-01.mp4 | MAYBE | FACE | 2 | high | x", "verdict")
        self.bad("rk-01.mp4 | FAIL | FACE", "fields")

    def test_v2_many_lines_skip_chatter(self):
        rows, errs = RI.parse_answers("Here are my answers:\nrk-01.mp4 | PASS | OK | - | high\nrk-02.mp4 | FAIL | EARS | 1 | high | x\n", ids())
        self.assertEqual([r["file"] for r in rows], ["rk-01.mp4"])
        self.assertEqual(len(errs), 1)


class Tool(unittest.TestCase):
    def test_v3_saved_once_in_its_own_store_and_never_gates(self):
        before = set(os.listdir(TMP))
        kw = dict(item="EC1-RV1", verdict="FAIL", lines=["FACE"], seconds="2", confidence="high", saw="not her face",
                  by="mcp:reviewer", request_id="reviewer-ec1-rv1-1", ids=ids())
        r1 = RI.verdict_save(**kw)
        r2 = RI.verdict_save(**kw)
        self.assertTrue(r1["saved"])
        self.assertFalse(r1["gates_posting"])
        self.assertFalse(r2["saved"])
        self.assertEqual(r2["why"], "duplicate request_id")
        rows = [json.loads(x) for x in Path(TMP, "reel_verdicts.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(os.listdir(TMP)) - before - {"reel_verdicts.jsonl", ".reel_verdicts.lock"}, set())

    def test_v3_invalid_verdict_refused_with_reason_and_not_stored(self):
        with self.assertRaises(RI.Refused) as cm:
            RI.verdict_save(item="EC2-RV1", verdict="PASS", lines=["FACE"], seconds="-", confidence="high", saw="",
                            by="mcp:reviewer", request_id="reviewer-ec2", ids=ids())
        self.assertIn("PASS", str(cm.exception))
        p = Path(TMP, "reel_verdicts.jsonl")
        self.assertFalse(p.exists() and "EC2-RV1" in p.read_text())

    def test_v3_request_id_must_be_the_reviewers(self):
        with self.assertRaises(RI.Refused):
            RI.verdict_save(item="EC3-RV1", verdict="PASS", lines=[], seconds="-", confidence="high", saw="",
                            by="mcp:x", request_id="market-1", ids=ids())


def key(rows):
    return [{"file": f, "decision": d, "lines": l, "role": role} for f, d, l, role in rows]


KEY = key([("a1", "FAIL", ["FACE"], "score"), ("a2", "FAIL", ["FACE"], "score"), ("a3", "FAIL", ["FACE"], "score"),
           ("a4", "FAIL", ["FACE"], "score"), ("a5", "FAIL", ["FACE", "BODY"], "score"), ("p1", "PASS", [], "score"),
           ("p2", "PASS", [], "score"), ("x1", "FAIL", ["CAPTIONS"], "example"), ("f1", "FIX", ["CAPTIONS"], "score")])


def ans(verdict, lines=()):
    return {"verdict": verdict, "lines": list(lines)}


class Score(unittest.TestCase):
    def test_s1_s2_per_line_counts_and_bar(self):
        insp = {"a1": ans("FAIL", ["FACE"]), "a2": ans("FAIL", ["FACE"]), "a3": ans("FIX", ["FACE"]), "a4": ans("FAIL", ["FACE"]),
                "a5": ans("UNSURE", ["FACE"]), "p1": ans("PASS"), "p2": ans("FAIL", ["BODY"]), "f1": ans("FIX", ["CAPTIONS"])}
        r = RI.score(KEY, {"inspector": insp})["judges"]["inspector"]
        face, body = r["lines"]["FACE"], r["lines"]["BODY"]
        self.assertEqual((face["flagged"], face["caught"], face["unsure"]), (5, 4, 1))
        self.assertTrue(face["meets_bar"])                         # 4 of 5 = 80%
        self.assertEqual((body["flagged"], body["caught"], body["false_alarms"]), (1, 0, 1))
        self.assertFalse(body["meets_bar"])
        self.assertEqual((r["lines"]["OK"]["flagged"], r["lines"]["OK"]["caught"]), (2, 1))
        self.assertEqual(r["verdict"]["exact"], {"n": 8, "agree": 5})   # a1 a2 a4 p1 f1

    def test_s2_missing_answers_count_against(self):
        r = RI.score(KEY, {"inspector": {"a1": ans("FAIL", ["FACE"])}})["judges"]["inspector"]
        self.assertEqual((r["lines"]["FACE"]["flagged"], r["lines"]["FACE"]["caught"]), (5, 1))
        self.assertEqual(r["missing"], 7)

    def test_s3_examples_never_scored(self):
        r = RI.score(KEY, {"inspector": {"x1": ans("FAIL", ["CAPTIONS"])}})["judges"]["inspector"]
        self.assertEqual((r["lines"]["CAPTIONS"]["flagged"], r["lines"]["CAPTIONS"]["caught"]), (1, 0))

    def test_s4_always_pass_catches_nothing(self):
        allpass = {k["file"]: ans("PASS") for k in KEY}
        r = RI.score(KEY, {"inspector": allpass})["judges"]["inspector"]
        self.assertEqual(r["lines"]["OK"]["rate"], 1.0)
        self.assertEqual(r["lines"]["FACE"]["caught"], 0)
        self.assertFalse(r["lines"]["FACE"]["meets_bar"])

    def test_s5_three_way_pairs(self):
        worker = {"a1": ans("FAIL", ["FACE"]), "p1": ans("PASS"), "p2": ans("PASS")}
        insp = {"a1": ans("FAIL", ["FACE"]), "p1": ans("FAIL", ["BODY"])}
        rep = RI.score(KEY, {"worker": worker, "inspector": insp})
        self.assertEqual(rep["pairs"]["worker~inspector"], {"n": 2, "agree": 1})
        self.assertEqual(rep["pairs"]["worker~elle"], {"n": 3, "agree": 3})
        self.assertEqual(rep["pairs"]["inspector~elle"], {"n": 2, "agree": 1})
        self.assertIn("FACE", RI.table(rep))


if __name__ == "__main__":
    unittest.main()
