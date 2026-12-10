"""poscards-1122 Task 6: a new cluster is never a duplicate. (a) same DNA (situation + central action word overlap 0.5+), (b) more than
half its Reels already fit one existing cluster (fit 60+, situation AND central action matched), (c) the Gemini check and the second
blind reader must both answer "none"; created clusters are provisional for 30 days; nothing is created while the rule is not promoted.
Run: sudo -u admin python3 tests/test_cluster_dupes_1122.py"""
import importlib, os, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["LABEL_CLUSTERS_STATE_DIR"] = tempfile.mkdtemp()
import label_clusters as LC  # noqa: E402
import verticals as _BG_VT  # noqa: E402
import upstream_switches as _BG_US  # noqa: E402
# BIRTHGATE Nov 30: this suite tests the duplicate / format / lane mechanics of a birth and was written before the Nov 30 bind
# (R-CLUSTER-BIRTH gate + 5 / 3 floor). It is pinned to the pre-bind mode here; the birth gate itself is proved in
# tests/test_verticals_1130 (V1-V15).
_BG_SAVED = (_BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on)


def setUpModule():   # BIRTHGATE: pinned only while THIS module's tests run (no leak into other suites in one process)
    _BG_VT.MODE_HOOK = lambda: None
    _BG_US.birth_bar = lambda default: tuple(default)



D = lambda s, a: {"situation": s, "central_action": a}
BANK = [{"id": "C5", "dna": D("parked car at night, couple talking", "she teases him with a double meaning")},
        {"id": "C2", "dna": D("bedroom mirror", "outfit reveal turn")}]


class Dupes(unittest.TestCase):
    def test_same_dna_is_a_duplicate(self):
        c = {"key": "car_tease", "dna": D("couple talking in a parked car at night", "she teases him, double meaning"), "codes": ["a", "b", "c"]}
        self.assertEqual(LC.dup_check_pure(c, BANK, [[], [], []])["dup_of"], "C5")

    def test_reel_overlap_merges(self):
        c = {"key": "gym_question", "dna": D("gym floor", "asks the viewer a question"), "codes": ["a", "b", "c"]}
        fit = [{"id": "C2", "fit": 64, "matched": ["situation", "central_action"]}]
        self.assertEqual(LC.dup_check_pure(c, BANK, [fit, fit, []])["dup_of"], "C2")

    def test_overlap_needs_more_than_half_and_both_parts(self):
        c = {"key": "gym_question", "dna": D("gym floor", "asks the viewer a question"), "codes": ["a", "b", "c", "d"]}
        fit = [{"id": "C2", "fit": 64, "matched": ["situation", "central_action"]}]
        weak = [{"id": "C2", "fit": 90, "matched": ["hook"]}]
        self.assertIsNone(LC.dup_check_pure(c, BANK, [fit, fit, [], []])["dup_of"])
        self.assertIsNone(LC.dup_check_pure(c, BANK, [weak, weak, weak, weak])["dup_of"])

    def test_new_structure_passes(self):
        c = {"key": "gym_question", "dna": D("gym floor", "asks the viewer a question"), "codes": ["a", "b", "c"]}
        self.assertIsNone(LC.dup_check_pure(c, BANK, [[], [], []])["dup_of"])


NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)


def lab(key, s, a, fits=()):
    return {"v": 3, "cluster_guess": "new", "cluster_fits": list(fits), "new_pattern": {"key": key, "name": key.replace("_", " "), **D(s, a)}}


class RunOrder(unittest.TestCase):
    """The run: duplicate check -> Gemini check -> second blind reader -> rule promoted -> created provisional."""
    def setUp(self):
        os.environ["LABEL_CLUSTERS_STATE_DIR"] = tempfile.mkdtemp(); importlib.reload(LC)
        self.created, self.second, self.auto = [], None, False
        LC.CONFIRM_HOOK = lambda prompt: {"same_as": "none", "name": "Gym floor question", "dna": D("gym floor", "asks the viewer a question"), "guardrail": "x"}
        LC.CREATE_HOOK = lambda cid, c: self.created.append(c)
        LC.SECOND_READ_HOOK = lambda key, cand, ans: self.second
        LC.AUTO_ON_HOOK = lambda: self.auto
        self.labels = {"g1": lab("gym_question", "gym floor", "asks the viewer a question"), "g2": lab("gym_question", "gym", "asks a question"),
                       "g3": lab("gym_question", "gym floor", "asks viewers"),
                       "k1": lab("car_tease", "couple talking in a parked car at night", "she teases him, double meaning"),
                       "k2": lab("car_tease", "parked car, night", "teases him"), "k3": lab("car_tease", "car at night", "double meaning tease"),
                       "m1": lab("mirror", "mirror", "turns"), "m2": lab("mirror", "mirror", "turns"), "m3": lab("mirror", "mirror", "turns")}
        self.reels = {c: {"creator": "a" if c.endswith("1") else "b"} for c in self.labels}

    def run_once(self):
        return LC.run(log=lambda *a: None, now=NOW, labels=self.labels, reels=self.reels, known=[{**b, "name": b["id"], "pattern": ""} for b in BANK])

    def test_order_and_provisional(self):
        out = self.run_once()
        self.assertIn({"key": "car_tease", "id": "C5", "by": "dup_check"}, [{k: x[k] for k in ("key", "id", "by")} for x in out["same_as"]])
        self.assertIn("mirror", [x["key"] for x in out["format"]])
        self.assertEqual(out["waiting_second_read"], ["gym_question"]); self.assertEqual(self.created, [])
        self.second = {"same_as": "none"}
        out = self.run_once()
        self.assertEqual(out["ready_waiting_rule"], ["gym_question"]); self.assertEqual(self.created, [])
        self.auto = True
        out = self.run_once()
        self.assertEqual(len(self.created), 1)
        c = self.created[0]
        self.assertEqual((c["state"], c["provisional_until"][:10], c["second_read"]), ("provisional", "2026-12-22", {"same_as": "none"}))
        self.assertEqual(self.run_once()["created"], [])   # once only

    def test_second_reader_naming_a_cluster_creates_nothing(self):
        self.second, self.auto = {"same_as": "C2"}, True
        out = self.run_once()
        self.assertEqual(self.created, [])
        self.assertIn(("gym_question", "C2", "second_read"), [(x["key"], x["id"], x["by"]) for x in out["same_as"]])



def tearDownModule():   # BIRTHGATE: give the pinned functions back (other suites in the same process see the live mode)
    _BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on = _BG_SAVED

if __name__ == "__main__":
    unittest.main(verbosity=1)
