"""makereask-1110: old (bak) vs new _ctrlfix_rearm on a synthetic state; no live state, no network.
  .venv/bin/python tests/test_make_reels_reask_20261110.py"""
import copy, importlib.util, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "core"))
os.environ.setdefault("CP_WAKE_STORE", os.path.join(tempfile.mkdtemp(), "wi.json"))

def load(path, name):
    from importlib.machinery import SourceFileLoader; sp = importlib.util.spec_from_file_location(name, path, loader=SourceFileLoader(name, path)); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
NEW = load(os.path.join(ROOT, "core", "wake_dispatch.py"), "wd_new")
OLD = load(os.path.join(ROOT, "core", "wake_dispatch.py.bak-coder-20261110makereask"), "wd_old")
T0 = datetime(2026, 11, 10, 10, 0, tzinfo=timezone.utc)
iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
def store():
    return {"items": {"a": {"id": "a", "key": "todo:camp_1:MAKE_REELS:2026-11-10", "bot": "producer", "kind": "todo", "ref": "camp_1:MAKE_REELS",
                            "test_id": "camp_1", "account": "@x", "state": "acked", "acked_at": iso(T0), "why": None}}}
def job(t, tid="camp_1"): return {"job_id": "j", "ids": f"None None None job-x-{tid.replace('_', '')}-c1", "text": "", "account": "@x", "created_at": t.timestamp()}
CFG = NEW.config()

class T(unittest.TestCase):
    def run_(self, mod, hours, jobs, d=None, cfg=None):
        d = d or store()
        r = mod._ctrlfix_rearm(d, T0 + timedelta(hours=hours)) if mod is OLD else mod._ctrlfix_rearm(d, T0 + timedelta(hours=hours), cfg or CFG, jobs)
        return d["items"]["a"], r
    def test_config_values(self):
        self.assertEqual(CFG["make_reels_reask"], {"after_h": 3, "max": 2})
    def test_old_quiet_24h(self):
        it, _ = self.run_(OLD, 4, []); self.assertEqual(it["state"], "acked")        # old: no re-ask at 4 h
        it, _ = self.run_(OLD, 25, []); self.assertEqual(it["state"], "ready")       # old: only at 24 h
    def test_new_reask_at_3h(self):
        it, _ = self.run_(NEW, 2.9, []); self.assertEqual(it["state"], "acked")
        it, r = self.run_(NEW, 3.1, []); self.assertEqual((it["state"], it["mr_reasks"]), ("ready", 1)); self.assertEqual(r["make_reels_reask"], 1)
    def test_matching_job_no_reask(self):
        it, _ = self.run_(NEW, 4, [job(T0 + timedelta(minutes=30))]); self.assertEqual(it["state"], "acked")
    def test_job_before_ack_does_not_count(self):
        it, _ = self.run_(NEW, 4, [job(T0 - timedelta(hours=2))]); self.assertEqual(it["state"], "ready")
    def test_other_test_job_does_not_count(self):
        it, _ = self.run_(NEW, 4, [job(T0 + timedelta(minutes=30), "camp_9")]); self.assertEqual(it["state"], "ready")
    def test_max_two(self):
        d = store(); n = 0
        for h in (3.1, 6.2, 9.3, 12.4):                      # producer never re-acks: item reset to acked each time below
            it, r = self.run_(NEW, h, [], d)
            if it["state"] == "ready":
                n += 1; it["state"] = "acked"                # re-acked; acked_at stays old, mr_reasked_at spaces the next one
        self.assertEqual(n, 2); self.assertEqual(d["items"]["a"]["mr_reasks"], 2)
    def test_spacing_between_reasks(self):
        d = store(); self.run_(NEW, 3.1, [], d); d["items"]["a"]["state"] = "acked"
        it, _ = self.run_(NEW, 4.0, [], d); self.assertEqual(it["state"], "acked")   # 0.9 h after the first re-ask
class Real(unittest.TestCase):
    """the real queue shape: payload test_id is None, the test is only in the job id / brief. Temp sqlite, not the live queue."""
    def test_sqlite_match(self):
        import json, sqlite3
        f = os.path.join(tempfile.mkdtemp(), "q.sqlite"); db = sqlite3.connect(f)
        db.execute("create table jobs(job_id, payload, created_at)")
        db.execute("insert into jobs values(?,?,?)", ("job-20261110-camp0001-c1-ec03", json.dumps({"account": "@x", "test_id": None, "marketing_test": None, "brief": {"text": "camp_0001 C1"}}), (T0 + timedelta(minutes=5)).timestamp()))
        db.execute("insert into jobs values(?,?,?)", ("job-20261110-camp0009-c1", json.dumps({"account": "@x", "test_id": None}), (T0 + timedelta(minutes=5)).timestamp()))
        db.commit(); db.close()
        NEW.WE.QUEUE_DB = f
        jobs = NEW._make_reels_jobs(T0.timestamp() - 60)
        self.assertTrue(NEW._make_reels_has_job({"test_id": "camp_0001", "account": "@x"}, T0, jobs))
        self.assertFalse(NEW._make_reels_has_job({"test_id": "camp_0002", "account": "@x"}, T0, jobs))
        NEW.WE.QUEUE_DB = "/nonexistent/q.sqlite"
        self.assertIsNone(NEW._make_reels_jobs(0))          # unreadable queue -> unknown -> no re-ask
        d = store(); NEW._ctrlfix_rearm(d, T0 + timedelta(hours=5), CFG); self.assertEqual(d["items"]["a"]["state"], "acked")

if __name__ == "__main__":
    unittest.main()
