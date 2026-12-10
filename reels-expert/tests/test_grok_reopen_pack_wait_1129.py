"""ap1129 FAC (Nov 29): "waiting is a state, not a death" (loop-1110 Phase 1.3) did not cover the commonest wait of the last 14 days:
a job blocked because its video row sat at awaiting_source while the server source pack was not built yet (8 of 30 dead Reel jobs,
e.g. job-20261126-camp0016-c5-6a56ecee4e-rv1: pack built at 22:37, job blocked at 17:46, nothing re-opened it). The rule proven here:
once that pack exists (the server can write the row's prompt) and the job's own first frame passed, the job is re-opened ONCE under
its own id, like the other cleared waits, ONLY while the switch reopen_pack_on is set (default off: a re-open leads to a paid render).
Kling rows that also wait for a caption-clean clip are left alone (a pack does not clean a Kling clip). On temp state only.
GR_PATH = module file to test (default core/grok_recovery.py)."""
import importlib.util, json, os, sqlite3, sys, tempfile, time, types
from pathlib import Path
from datetime import datetime, timezone
ROOT = Path(__file__).resolve().parent.parent
path = os.environ.get("GR_PATH") or str(ROOT / "core" / "grok_recovery.py")
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("gr_under_test", path); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
fails = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else info)
    if not ok: fails.append(name)
tmp = Path(tempfile.mkdtemp())
JID, EC, CODE = "job-20261126-camp0016-c5-6a56ecee4e-rv1", "EC-DRAFT-6A56ECEE4E", "DgDTFafRHMc"
PACK_TXT = ("Missing input: the Higgsfield video row for EC-DRAFT-6A56ECEE4E stayed awaiting_source for 42+ min; the server source pack "
            "for DgDTFafRHMc was never built (/var/lib/reel-sources/packs/DgDTFafRHMc/ empty). First frame passed (UFA-ed7a8fec17e7 a1, 82).")
KLING_TXT = ("Missing input: the kling4_0 video row's source_clip is the RAW DekdaqEzgtL mp4, which has burned-in captions in every second. "
             "There is no caption-clean clip (the pack has only timeline.jpg).")
PAYLOAD = {"executor": "grok", "reel_cards": [{"ec_id": EC, "rv_id": "RV1"}]}
world = {"pack": True, "audit": "pass", "switch": 1}
# fakes: the card's source, the pack store, the job's own first-frame audit, the switch
uf = types.ModuleType("usr_frame"); uf._card = lambda ec: {"source_url": f"https://www.instagram.com/reel/{CODE}/"}
uf._code = lambda u: CODE if CODE in str(u) else None
sp = types.ModuleType("source_pack"); sp.prompt_for = lambda code, *a, **k: ("Image 1 = ... prompt" if world["pack"] and code == CODE else None)
sys.modules.update(usr_frame=uf, source_pack=sp)
real_load = G._load
def fake_load(p, default):
    if str(p).endswith("usr_frame.json"):
        return {"audits": {"UFA-ed7a8fec17e7": {"job_id": JID, "ec_id": EC, "status": world["audit"]}}}
    return real_load(p, default)
G._load = fake_load
real_cfg = G.cfg
G.cfg = lambda: {**real_cfg(), "reopen_pack_on": world["switch"], "reopen_per_tick": 2}
# a temp bridge queue with the blocked job (never the live one)
db_path = tmp / "queue.sqlite"
db = sqlite3.connect(db_path)
db.execute("create table jobs(job_id TEXT PRIMARY KEY, idem_key TEXT, task_id TEXT, target_pc TEXT, owner TEXT, state TEXT, payload TEXT, created_at REAL, updated_at REAL, lease_owner TEXT, lease_until REAL, attempts INTEGER DEFAULT 0, cancel_requested INTEGER DEFAULT 0, checkpoint TEXT, result TEXT, archived_at REAL, mode TEXT, paused_at REAL)")
db.execute("create table events(id INTEGER PRIMARY KEY, job_id TEXT, ts REAL, kind TEXT, data TEXT)")
now = time.time()
db.execute("insert into jobs(job_id,idem_key,state,payload,created_at,updated_at,result) values(?,?,?,?,?,?,?)",
           (JID, "k", "blocked", json.dumps(PAYLOAD), now - 9000, now - 3600, json.dumps({"reason": "claude_blocked", "details": PACK_TXT})))
db.commit()
G.QUEUE_DB = db_path
G.WORK_DIR = tmp / "work"
# 1. the wait itself
r = G._wait_cleared(JID, PAYLOAD, PACK_TXT)
check("pack now built + frame passed + switch on: the wait is over", bool(r) and "source pack" in str(r), r)
world["switch"] = 0
check("switch off (the default): stays closed", G._wait_cleared(JID, PAYLOAD, PACK_TXT) is None)
check("the default switch is off", int(real_cfg().get("reopen_pack_on", 0) or 0) == 0 if "reopen_pack_on" in G.DEFAULTS else False, G.DEFAULTS.get("reopen_pack_on"))
world["switch"] = 1; world["pack"] = False
check("pack still missing: stays closed", G._wait_cleared(JID, PAYLOAD, PACK_TXT) is None)
world["pack"] = True; world["audit"] = "flagged"
check("its own first frame did not pass: stays closed", G._wait_cleared(JID, PAYLOAD, PACK_TXT) is None)
world["audit"] = "pass"
check("a Kling row that needs a caption-clean clip: stays closed", G._wait_cleared(JID, PAYLOAD, KLING_TXT) is None)
check("an unrelated block is untouched", G._wait_cleared(JID, PAYLOAD, "Video QA FAIL on render 1 of 2") is None)
# 2. end to end on the temp queue: a candidate, once, and never next to another live / newer job for the same Reel
c = G.reopen_candidates(datetime.now(timezone.utc))
check("the blocked pack-wait job is a re-open candidate", len(c) == 1 and c[0]["job_id"] == JID and c[0].get("cleared") and not c[0].get("skip"), c)
d = G.reopen(datetime.now(timezone.utc), dry=True)
check("dry run changes nothing", len(d) == 1 and d[0]["ok"] is None and db.execute("select state from jobs where job_id=?", (JID,)).fetchone()[0] == "blocked", d)
db.execute("insert into jobs(job_id,idem_key,state,payload,created_at,updated_at) values(?,?,?,?,?,?)",
           (JID + "b", "k2", "completed", json.dumps(PAYLOAD), now - 1800, now - 600))
db.commit()
c = G.reopen_candidates(datetime.now(timezone.utc))
check("a newer finished job for the same Reel: never re-opened (never two copies)", c == [] or (len(c) == 1 and str(c[0].get("skip") or "").startswith("another job")), c)
db.execute("update jobs set state=?, created_at=? where job_id=?", ("blocked", now - 1800, JID + "b"))
db.commit()
c = G.reopen_candidates(datetime.now(timezone.utc))
check("a newer BLOCKED redo for the same Reel (it may hold a paid render): stays closed", c == [], c)
db.execute("delete from jobs where job_id=?", (JID + "b",))
db.execute("insert into events(job_id,ts,kind,data) values(?,?,?,?)", (JID, now - 100, "progress", json.dumps({"message": G.CLAIM_NOTE + G.REOPEN_NOTE + ": x"})))
db.commit()
c = G.reopen_candidates(datetime.now(timezone.utc))
check("already re-opened once: never again", len(c) == 1 and c[0].get("skip") == "already re-opened once", c)
print("ALL PASS" if not fails else f"{len(fails)} FAIL: {fails}")
sys.exit(1 if fails else 0)
