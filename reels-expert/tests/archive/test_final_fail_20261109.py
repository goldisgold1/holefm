"""usage: t.py <usr_frame.py>. Temp copy: the final-check outcomes."""
import os,shutil,sys,tempfile
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="fi_")); shutil.copytree('/home/admin/reels-expert/core',T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/usr_frame.py"); (T/"state").mkdir(); (T/"v").mkdir()
os.environ["USR_VAULT_DIR"]=str(T/"v")
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import usr_frame as U
assert str(U.STORE).startswith(str(T))
U.kick=lambda r:None; U._card=lambda e:{"id":e}
fails=0
for name,pick,score,fb,miss,want in [
 ("pick, written FAIL, score 60",True,60,"FINAL CHECK FAIL. Body exaggerated",[],"flagged"),
 ("pick, written FAIL, score 90",True,90,"final check fail: hair",[],"flagged"),
 ("pick, low score, no fail words",True,60,"ok for a pick",[],"pass"),
 ("pick, body named",True,80,"",["body too big"],"flagged"),
 ("pick, only cue missing",True,80,"",["no US cue"],"pass"),
 ("not pick, 80 clean",False,80,"looks right",[],"pass"),
 ("not pick, 60",False,60,"",[],"flagged"),
 ("not pick, written FAIL",False,90,"FINAL CHECK FAIL setting",[],"flagged"),
]:
    d=U.load(); d["config"]={"enabled":True,"bands_live":True,"face_check":True,"final_check":True}
    at={"n":2,"image":"/x/a.png","score":score,"feedback":fb,"must_keep_missing":miss}
    au={"audit_id":"A","ec_id":"E","flags":[],"status":"awaiting_score","final_attempt":2,"swap_pick":1,"attempts":[{"n":1,"image":"/x/p.png","score":84},at],"face_check":{"attempt":2,"ok":True,"distance":0.2},"feedback":[]}
    if pick: au["person_pick"]={"by":"Vincent"}
    d["audits"]["A"]=au
    U._final_maybe(au,d); g=au["status"]; ok=g==want
    print("PASS" if ok else "FAIL",name,g); fails+=not ok
print("RESULT fails",fails); shutil.rmtree(T); sys.exit(fails)
