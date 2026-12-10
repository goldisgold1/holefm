"""usage: t.py <usr_frame.py>. Temp copy, stubs for what each rule reads. Table: rule 1 + 3 in _decide."""
import os,shutil,sys,tempfile
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="ru_")); shutil.copytree('/home/admin/reels-expert/core',T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/usr_frame.py"); (T/"state").mkdir(); (T/"v").mkdir()
os.environ["USR_VAULT_DIR"]=str(T/"v")
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import usr_frame as U
assert str(U.STORE).startswith(str(T))
U.kick=lambda r:None
U._card=lambda e:{"id":e}
fails=0
for name,score,cam,story,pick,flag,want,wpick in [
 ("under 50, static, not story",40,"static",False,False,False,"background",False),
 ("under 50, moving",40,"moving",False,False,False,"keep",False),
 ("under 50, static, story scene",40,"static",True,False,False,"keep",False),
 ("under 50, unmeasured camera",40,None,False,False,False,"keep",False),
 ("50-74, static",60,"static",False,False,False,"keep",False),
 ("75+",80,"static",False,False,False,"keep",False),
 ("story flag, 40",40,"static",False,False,True,"keep",False),
 ("pick",60,"static",False,True,False,"keep",True),
 ("pick with story flag",72,"static",False,True,True,"keep",True),
]:
    got=[]
    U._camera_kind=lambda c,cam=cam:cam
    U._story_scene=lambda c,story=story:story
    U._person_pick=lambda c,pick=pick:({"by":"Elle","at":"t"} if pick else None)
    U._skill_background=lambda au,d,c,s:(got.append("background"),True)[1]
    U._skill_keep=lambda au,d,c,s:got.append("keep")
    U._skill_swap=lambda *a,**k:(got.append("package"),True)[1]
    d=U.load(); d["config"]={"enabled":True,"swap_first_frame":True,"bands_live":True}
    au={"audit_id":"A","ec_id":"E","flags":[],"skill_flow":True}
    if flag: au["story_background"]=True
    U._decide(au,d,score,"t")
    ok=got and got[0]==want and bool(au.get("person_pick"))==wpick
    print("PASS" if ok else "FAIL",name,got,bool(au.get("person_pick"))); fails+=not ok
print("RESULT fails",fails); shutil.rmtree(T); sys.exit(fails)
