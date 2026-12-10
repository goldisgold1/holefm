"""workers_pcs: a PC whose slots are all on jobs sends no heartbeat, but its leases prove it is alive.
Run: python3 tests/test_tracker_pcs_busy_20261109.py [path to system_tracker.py]"""
import importlib.util, os, sqlite3, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
tmp = tempfile.mkdtemp()
db_path = Path(tmp) / "queue.sqlite"
os.environ["ST_QUEUE"] = str(db_path)
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("st_under_test", SRC)
st = importlib.util.module_from_spec(spec)
sys.modules["st_under_test"] = st
spec.loader.exec_module(st)
st.QUEUE = db_path


def scene(jobs, pc_age_s=1800):
    db_path.unlink(missing_ok=True)
    d = sqlite3.connect(db_path)
    d.execute("create table pcs(pc_id text, label text, last_seen real)")
    d.execute("create table jobs(job_id text, target_pc text, state text, lease_owner text, lease_until real, updated_at real)")
    now = time.time()
    d.execute("insert into pcs values(?,?,?)", ("vps-worker", "Server worker (VPS)", now - pc_age_s))
    for i, (pc, state, owner, until, upd) in enumerate(jobs):
        d.execute("insert into jobs values(?,?,?,?,?,?)", (f"j{i}", pc, state, owner, now + until, now - upd))
    d.commit(); d.close()
    return st.pc_seen(type("Cx", (), {"q": lambda self, s, a=(): sqlite3.connect(db_path).execute(s, a).fetchall()})())["vps-worker"][1] * 60


cases = [
    ("busy: live lease, stale heartbeat = online", [("vps-worker", "running", "vps-worker:ab", 170, 10)], lambda m: m < 1),
    ("dead: expired lease stays offline", [("vps-worker", "running", "vps-worker:ab", -600, 700)], lambda m: m > 15),
    ("idle: no jobs stays offline", [], lambda m: m > 15),
    ("finished job with lease left does not count", [("vps-worker", "completed", "vps-worker:ab", 100, 5)], lambda m: m > 15),
    ("dot 10-year lease does not count", [("vps-worker", "running", "dot", 10 ** 8, 5)], lambda m: m > 15),
    ("other PC lease does not count", [("elle-pc", "running", "elle-pc:ab", 170, 5)], lambda m: m > 15),
    ("look-alike PC id does not count", [("vps-worker", "running", "vps-worker2:ab", 170, 5)], lambda m: m > 15),
]
bad = 0
for name, jobs, ok in cases:
    m = scene(jobs)
    good = ok(m)
    bad += not good
    print("PASS" if good else "FAIL", name, f"(seen {m:.1f} min ago)")
sys.exit(1 if bad else 0)
