"""R-QUAL 3 Reels x 2 versions: the second distinct copy of each Reel (core/qual_flow.py add_copies / _release / make_copies).
Run:  QF_CORE=/path/with/qual_flow.py  python -m unittest tests.test_qual_flow_copies   (default: the live core dir). Sandboxed in a temp dir."""
import copy, hashlib, importlib, json, os, shutil, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="qfcopies-"))
import atexit  # noqa: E402  ap1129 DISK2: remove the sandbox when the test process ends (73+9 leaked dirs filled /tmp on Nov 29)
atexit.register(shutil.rmtree, TMP, True)
os.environ["QUAL_FLOW_STATE_DIR"] = str(TMP / "state")
os.environ["QUAL_FLOW_MEDIA_DIR"] = str(TMP / "media")
os.environ["QUAL_FLOW_COPY_DIR"] = str(TMP / "copies")
# 1115t: the multi-model guard (model_guard.ok) reads the live state/models.json, where ig_90 has no model, so no Reel is released. Point it at an
# empty temp dir (one default model = no guard), so this test never depends on live model state.
os.environ["MODELS_STATE_DIR"] = str(TMP / "models")
CORE = os.environ.get("QF_CORE") or str(ROOT / "core")
sys.path.insert(0, CORE)
sys.path.insert(1, str(ROOT / "core"))
sys.path.insert(2, str(ROOT / "tools"))
import qual_flow as QF          # noqa: E402
import qual_bank as QB          # noqa: E402

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)
ITEMS = ["QB-aaa", "QB-bbb", "QB-ccc"]


def _write(p: Path, data: bytes) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "state", ignore_errors=True)
        shutil.rmtree(TMP / "copies", ignore_errors=True)
        (TMP / "state").mkdir(parents=True)
        self.bankfile = TMP / "qual_bank.json"
        bank = {"schema": "qual-bank.v1", "requests": [], "batches": {}, "items": {}}
        for i in ITEMS:
            f = _write(TMP / "bank" / i / "master.mp4", i.encode() * 50)
            bank["items"][i] = {"id": i, "status": "active", "media": {"file": str(f)}, "uses": [], "usr": 40, "reel_url": "u/" + i}
        self.bankfile.write_text(json.dumps(bank))
        QB.STORE = self.bankfile
        QF._probe = lambda p: {"width": 1080, "height": 1920, "duration": 10.0}
        QF._gate_on = lambda: True
        QF.carrier_rows.__globals__["_gate_on"] = QF._gate_on
        self.dflt = {"items": list(ITEMS), "at": "2026-11-08T09:30:44Z", "by": "Elle"}

    def release(self, pid="ig_90", dry=False, d=None):
        d = d if d is not None else QF._empty()
        r = {"profile_id": pid, "tag": "IG" + pid[3:], "test": None}
        return d, QF._release(r, d, self.dflt, dry, NOW)

    def old_set(self, pid="ig_17"):
        """A set released before this change: 3 copy-1 rows, no copy key."""
        d = QF._empty()
        d, _ = self.release(pid, d=d)
        for k in [k for k, m in d["media"].items() if m.get("copy") == 2]:
            d["media"].pop(k)
        for m in d["media"].values():
            m.pop("copy", None)
            m["status"] = "in_media_tool"
        st = d["sets"][pid]
        st["ids"] = [k for k in d["media"]]
        st.pop("copies", None)
        return d

    def uses(self):
        return [(i, u["input"]) for i, it in json.loads(self.bankfile.read_text())["items"].items() for u in it["uses"]]


class T(Base):
    def test_new_set_gets_6_rows(self):
        d, plan = self.release()
        rows = list(d["media"].values())
        self.assertEqual(6, len(rows))
        self.assertEqual(6, len(d["sets"]["ig_90"]["ids"]))
        self.assertEqual(3, sum(1 for m in rows if m["status"] == "queued"))
        self.assertEqual(3, sum(1 for m in rows if m.get("copy") == 2 and m["status"] == "copy_pending"))
        self.assertEqual(6, len({m["input_name"] for m in rows}))
        self.assertEqual(6, QF._batch_state("ig_90", d, [])["n"])
        self.assertEqual(6, len(self.uses()))

    def test_existing_set_gets_only_the_3_missing(self):
        d = self.old_set()
        before = copy.deepcopy(d["media"])
        added = QF.add_copies(d, NOW, False)
        self.assertEqual(3, len(added))
        self.assertEqual(6, len(d["media"]))
        for k, m in before.items():
            self.assertEqual(m, d["media"][k], "the running first copies must stay untouched")
        self.assertEqual(6, len(d["sets"]["ig_17"]["ids"]))

    def test_rerun_adds_nothing(self):
        d = self.old_set()
        QF.add_copies(d, NOW, False)
        snap, uses = copy.deepcopy(d), self.uses()
        self.assertEqual([], QF.add_copies(d, NOW + timedelta(hours=1), False))
        self.assertEqual(snap["media"], d["media"])
        self.assertEqual(uses, self.uses())
        d2, _ = self.release()                   # a born-with-6 set also gets nothing more
        self.assertEqual([], QF.add_copies(d2, NOW, False))

    def test_dry_run_writes_nothing(self):
        d = self.old_set()
        snap, bank = copy.deepcopy(d), self.bankfile.read_bytes()
        self.assertEqual(3, len(QF.add_copies(d, NOW, True)))
        self.assertEqual(snap, d)
        d3, plan = self.release("ig_91", dry=True, d=QF._empty())
        self.assertEqual({}, d3["media"])
        self.assertEqual(bank, self.bankfile.read_bytes())
        QF._save(QF.STORE, d)
        raw = QF.STORE.read_bytes()
        QF.make_copies(dry=True, now=NOW, maker=lambda *a: self.fail("dry run must not build"))
        self.assertEqual(raw, QF.STORE.read_bytes())

    def _maker(self, fail_items=(), calls=None):
        def mk(item, account, n, out_dir, strength):
            src = Path(item["media"]["file"])
            calls is not None and calls.append((src.parent.name, account))
            if src.parent.name in fail_items:
                raise RuntimeError("ffmpeg exploded")
            return {"file": str(_write(Path(out_dir) / f"{src.parent.name}.c{n}.mp4", b"copy" + src.read_bytes())), "seed_tag": "x"}
        return mk

    def store_with(self, d):
        QF._save(QF.STORE, d)

    def test_copies_differ_by_sha_and_get_queued_once(self):
        d, _ = self.release()
        self.store_with(d)
        calls = []
        out = QF.make_copies(now=NOW, cap=9, maker=self._maker(calls=calls))
        self.assertEqual(3, len(out["made"]))
        d = QF.store()
        for m2 in (m for m in d["media"].values() if m.get("copy") == 2):
            m1 = d["media"][f"qf-{m2['item']}__ig_90"]
            self.assertEqual("queued", m2["status"])
            self.assertNotEqual(m1["src_sha"], m2["src_sha"])
        self.assertEqual(6, len(QF.carrier_rows()))
        self.assertEqual(6, len({r["sha"] for r in QF.carrier_rows()}))
        QF.make_copies(now=NOW + timedelta(hours=9), cap=9, maker=self._maker(calls=calls))
        self.assertEqual(3, len(calls), "never make the same copy twice")

    def test_cap_per_run(self):
        d, _ = self.release()
        self.store_with(d)
        self.assertEqual(1, len(QF.make_copies(now=NOW, cap=1, maker=self._maker())["made"]))
        self.assertEqual(2, len(QF.make_copies(now=NOW, cap=1, maker=self._maker())["made"]) + 1)

    def test_failed_copy_visible_retried_late_and_does_not_block(self):
        d, _ = self.release()
        self.store_with(d)
        calls = []
        out = QF.make_copies(now=NOW, cap=9, maker=self._maker(("QB-bbb",), calls))
        self.assertEqual(2, len(out["made"]))
        bad = QF.store()["media"]["qf-QB-bbb-c2__ig_90"]
        self.assertEqual("copy_pending", bad["status"])
        self.assertIn("ffmpeg exploded", bad["error"])
        self.assertEqual(2, sum(1 for m in QF.store()["media"].values() if m.get("copy") == 2 and m["status"] == "queued"))
        QF.make_copies(now=NOW + timedelta(minutes=15), cap=9, maker=self._maker(("QB-bbb",), calls))
        self.assertEqual(3, len(calls), "no tight retry: nothing is built again 15 min later")
        QF.make_copies(now=NOW + timedelta(hours=7), cap=9, maker=self._maker(("QB-bbb",), calls))
        bad = QF.store()["media"]["qf-QB-bbb-c2__ig_90"]
        self.assertEqual("copy_failed", bad["status"])
        n = len(calls)
        QF.make_copies(now=NOW + timedelta(hours=30), cap=9, maker=self._maker(("QB-bbb",), calls))
        self.assertEqual(n, len(calls), "after copy_failed nothing retries")
        b = QF._batch_state("ig_90", QF.store(), [])
        self.assertEqual("qf-QB-bbb-c2__ig_90", b["copy_failed"][0]["id"])
        self.assertIn("ffmpeg exploded", b["copy_failed"][0]["error"])
        nx, _ = QF._next_step({"tag": "IG90", "role": "qualify", "profile_id": "ig_90", "test": None,
                               "checklist": {"items": []}, "cooldown": {"ready": True}}, QF.store(), b, self.dflt, NOW)
        self.assertEqual("Coder", nx["owner"])
        self.assertIn("ffmpeg exploded", nx["text"])

    def test_identical_to_master_is_refused(self):
        d, _ = self.release()
        self.store_with(d)

        def same(item, account, n, out_dir, strength):
            src = Path(item["media"]["file"])
            return {"file": str(_write(Path(out_dir) / "same.mp4", src.read_bytes())), "seed_tag": "x"}
        out = QF.make_copies(now=NOW, cap=9, maker=same)
        self.assertEqual(0, len(out["made"]))
        self.assertEqual(3, len(out["failed"]))

    def test_real_ffmpeg_copy_differs(self):
        src = TMP / "real" / "master.mp4"
        src.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:d=2:r=30", "-pix_fmt", "yuv420p",
                        str(src)], check=True, stdin=subprocess.DEVNULL)
        res = QB._make_copy({"media": {"file": str(src)}}, "ig_90", 2, TMP / "real" / "out", "maximum")
        self.assertNotEqual(hashlib.sha256(src.read_bytes()).hexdigest(), res["sha256"])
        self.assertTrue(res["seed_tag"].endswith(".c2"))


if __name__ == "__main__":
    unittest.main()
