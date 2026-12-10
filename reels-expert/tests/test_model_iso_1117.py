"""model-iso-1117 break-tests (stubs only, never live data). Run: python3 tests/test_model_iso_1117.py [core_dir] [bridge_dir]
Each case names the fault it catches."""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

CORE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/home/admin/reels-expert/core")
BRIDGE = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/opt/dot-bridge/bridge")
T = Path(tempfile.mkdtemp())
for k, v in {"MODELS_STATE_DIR": T, "MODEL_ISO_STATE_DIR": T, "MODEL_ISO_QUEUE_DB": T / "q.sqlite",
             "MODEL_ISO_HF_SNAPSHOT": T / "hf.json", "MODEL_ISO_BRIDGE_MAP": T / "map.json",
             "MODEL_ISO_BRIDGE_LOG": T / "blog.jsonl", "BRIDGE_MODEL_MAP": T / "map.json",
             "BRIDGE_MODEL_ISO_LOG": T / "blog.jsonl"}.items():
    os.environ[k] = str(v)
(T / "models.json").write_text(json.dumps({"v": 1, "default": "M1", "models": {
    "M1": {"name": "Scarlett", "offer_source": "business_state"}, "M2": {"name": "Vivian", "offer_source": "own"}},
    "accounts": {"ig_a": {"model": "M1"}, "ig_b": {"model": "M2"}}}))
(T / "accounts.json").write_text(json.dumps({"profiles": [
    {"id": "ig_a", "ig_handle": "scar.one", "platform": "instagram"}, {"id": "ig_b", "ig_handle": "viv.one", "platform": "instagram"}]}))
(T / "campaigns.json").write_text(json.dumps({"campaigns": [{"id": "camp_0001", "profile_id": "ig_a"},
                                                            {"id": "camp_0002", "profile_id": "ig_b"}]}))
sys.path.insert(0, str(CORE))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


bad = 0


def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:300])


def lines(p):
    try:
        return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]
    except OSError:
        return []


try:
    M = load("models", CORE / "models.py")
    load("model_guard", CORE / "model_guard.py")
    MI = load("model_iso", CORE / "model_iso.py")
except Exception as e:  # noqa: BLE001
    case("core model_iso module exists and loads", False, repr(e))
    sys.exit(1)

# flag: the one switch
(T / "model_iso.json").write_text(json.dumps({"mode": "log"}))
case("log mode: a problem is written down and the step goes on", MI.flag("t", "x") is True and len(lines(T / "model_iso_log.jsonl")) == 1)
(T / "model_iso.json").write_text(json.dumps({"mode": "enforce"}))
case("enforce mode: a problem stops the step", MI.flag("t", "x") is False)
case("no problem never stops, even in enforce", MI.flag("t", None) is True)
(T / "model_iso.json").write_text(json.dumps({"mode": "log"}))

# map for the bridge
m = MI.build_map()
case("map: account ids and handles point at their own model",
     m["accounts"].get("ig_b") == "M2" and m["accounts"].get("scar.one") == "M1" and m["accounts"].get("viv.one") == "M2", m["accounts"])
case("map: Tests point at their account's model", m["tests"].get("camp_0002") == "M2", m["tests"])

# post gate: content of one model on another model's account
db = sqlite3.connect(T / "q.sqlite")
db.execute("create table jobs(job_id text, payload text, created_at real)")
now = time.time()
db.execute("insert into jobs values('job-viv', ?, ?)", (json.dumps({"model_id": "M2"}), now))
db.execute("insert into jobs values('job-scar', ?, ?)", (json.dumps({"model_id": "M1"}), now))
db.execute("insert into jobs values('job-none', ?, ?)", (json.dumps({}), now))
db.commit()
db.close()
case("post: Vivian's job file on Scarlett's account is a problem", bool(MI.post_problem("ig_a", "camp_0001", "job-viv")))
case("post: Scarlett's job file on Scarlett's account is fine", MI.post_problem("ig_a", "camp_0001", "job-scar") is None,
     MI.post_problem("ig_a", "camp_0001", "job-scar"))

# hourly catch
(T / "model_iso.json").write_text(json.dumps({"mode": "log", "stamp_since": now - 10}))
(T / "hf.json").write_text(json.dumps({"records": {"job-viv|EC1": {"job_id": "job-viv", "account": "ig_a", "for_model": "M2"},
                                                    "job-scar|EC2": {"job_id": "job-scar", "account": "ig_a", "for_model": "M1"}}}))
kinds = [(x["kind"], x["job_id"]) for x in MI.scan()]
case("scan: a new job with no model stamp is caught", ("job_no_model", "job-none") in kinds, kinds)
case("scan: a Higgsfield row made for another model is caught", ("hf_other_model", "job-viv") in kinds, kinds)
case("scan: healthy rows are not flagged", not any(j == "job-scar" for _, j in kinds), kinds)
(T / "model_iso.json").write_text(json.dumps({"mode": "log"}))

# face check: no model set with two models used to fall back to Scarlett's pictures silently
before = len(lines(T / "model_iso_log.jsonl"))
r = M.face_refs(("/x/identity.jpg", "/x/face.jpg"))
case("face: no model set (log) is written down", len(lines(T / "model_iso_log.jsonl")) == before + 1 and
     lines(T / "model_iso_log.jsonl")[-1]["where"] == "face_check", lines(T / "model_iso_log.jsonl")[-1:])
(T / "model_iso.json").write_text(json.dumps({"mode": "enforce"}))
try:
    M.face_refs(("/x/identity.jpg",))
    case("face: no model set (enforce) refuses instead of using Scarlett", False, "no refusal")
except M.NoModel:
    case("face: no model set (enforce) refuses instead of using Scarlett", True)
with M.working_for("M1"):
    n0 = len(lines(T / "model_iso_log.jsonl"))
    ok_scar = M.face_refs(("/x/identity.jpg",)) == ("/x/identity.jpg",)
    case("face: Scarlett's own check still uses her pictures, nothing logged", ok_scar and len(lines(T / "model_iso_log.jsonl")) == n0)
with M.working_for("M2"):
    refs = M.face_refs(("/x/identity.jpg", "/x/face.jpg"))
    case("folders: Vivian's face check never uses Scarlett's files", all("/M2/" in r for r in refs) and "/x/identity.jpg" not in refs, refs)
(T / "model_iso.json").write_text(json.dumps({"mode": "log"}))

# bridge side
try:
    MI.mirror(T / "map.json")
    B = load("bridge_model_iso", BRIDGE / "model_iso.py")
except Exception as e:  # noqa: BLE001
    case("bridge model_iso module exists and loads", False, repr(e))
    sys.exit(1)
mid, prob = B.stamp({"marketing_test": "camp_0002", "account": "@scar.one"})
case("bridge: the Test wins over a wrong account and stamps Vivian", mid == "M2" and prob is None, (mid, prob))
mid, prob = B.stamp({"account": "@viv.one"})
case("bridge: an account handle alone stamps its model", mid == "M2", (mid, prob))
mid, prob = B.stamp({"brief": {"text": "Test camp_0001 and camp_0002"}, "account": "x"})
case("bridge: two models' Tests in one job is refused, never guessed", mid is None and bool(prob), (mid, prob))
mid, prob = B.stamp({"account": "unknown_acct"})
case("bridge: an unknown account with two models is refused", mid is None and bool(prob), (mid, prob))
mid, prob = B.stamp({"account": "stories-shared"})
case("bridge: the shared Story job stays the first model's", mid == "M1", (mid, prob))
case("bridge: attach of a Vivian row under a Scarlett job is a problem", bool(B.attach_problem("M1", "M2")))
case("bridge: same-model attach is fine", B.attach_problem("M2", "M2") is None)
case("bridge: log mode lets the job go on and writes it down", B.flag("draft", "x") is True and len(lines(T / "blog.jsonl")) >= 1)
mp = json.loads((T / "map.json").read_text())
mp["mode"] = "enforce"
(T / "map.json").write_text(json.dumps(mp))
os.utime(T / "map.json", (time.time() + 5, time.time() + 5))
case("bridge: enforce mode stops it", B.flag("draft", "x") is False)
sys.exit(1 if bad else 0)
