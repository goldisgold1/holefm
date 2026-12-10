"""Sandbox test: body_match switch. usage: test_body_match_off_20261110.py <usr_frame.py> <core dir> <expect: old|new>
old = file from before the change (swap that passes -> awaiting_body_generation); new = switch off resolves with ref_pic = swap image; new + body_match True = old path back."""
import os, shutil, sys, tempfile
from pathlib import Path
SRC, CORE, EXPECT = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
T = Path(tempfile.mkdtemp(prefix="bm_"))
shutil.copytree(CORE, T/"core", ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*"))
shutil.copy(SRC, T/"core/usr_frame.py")
(T/"state").mkdir(); (T/"vault").mkdir()
os.environ["USR_VAULT_DIR"] = str(T/"vault")
sys.path[:] = [str(T/"core")] + [p for p in sys.path if "reels-expert" not in p]
import usr_frame as UF
assert str(UF.STORE).startswith(str(T)), "sandbox leak"
UF.kick = lambda r: None
fails = []
def check(n, ok, x=""):
    print(("PASS " if ok else "FAIL ") + n, x); (ok or fails.append(n))
def mk():
    return {"audit_id": "UFA-t", "ec_id": "EC9", "job_id": "job-t", "skill_flow": True, "flags": [], "feedback": [],
            "attempts": [{"n": 0, "image": "/x/src.jpg", "score": 40}, {"n": 1, "image": "/x/swap1.jpg", "score": 82}]}
def run(cfg):
    d = UF._empty(); d["config"].update(cfg); au = mk(); d["audits"]["UFA-t"] = au
    UF._resolve(au, "pass", None, "swap accepted", d); return au
au = run({})
if EXPECT == "old":
    check("old: swap that passes -> awaiting_body_generation", au["status"] == "awaiting_body_generation", au["status"])
else:
    check("new (body_match off): resolves pass", au["status"] == "pass", au["status"])
    check("new: ref_pic = swap image", au.get("ref_pic") == "/x/swap1.jpg", str(au.get("ref_pic")))
    check("new: no body step fields", "swap_pick" not in au and "body_final" not in au)
    au2 = run({"body_match": True})
    check("new + body_match True: old path back", au2["status"] == "awaiting_body_generation", au2["status"])
    check("body_match default False", UF.config().get("body_match") is False)
print("FAILS:", fails); sys.exit(1 if fails else 0)
