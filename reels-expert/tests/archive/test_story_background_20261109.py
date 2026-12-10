"""usage: t.py <usr_frame.py>. Temp copy of core + temp state: score 52 with and without the story flag."""
import os,shutil,sys,tempfile
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="sk_")); shutil.copytree('/home/admin/reels-expert/core',T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/usr_frame.py"); (T/"state").mkdir(); (T/"v").mkdir()
for f in ('look_library.json','usr_library.json'):
    p=Path('/home/admin/reels-expert/state')/f
    if p.exists(): shutil.copy(p,T/"state"/f)
os.environ["USR_VAULT_DIR"]=str(T/"v")
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import usr_frame as U
assert str(U.STORE).startswith(str(T))
U.kick=lambda r:None
U._card=lambda e:{"id":e,"source_url":"https://www.instagram.com/reel/ABC","profile_id":"p","stage":"production","strategy_cluster":"C2"}
called=[]
U._skill_swap=lambda au,d,c,s,w,p,**k:(called.append("swap"),True)[1]
U._skill_keep=lambda au,d,c,s:called.append("keep")
fails=0
for name,flag,score,want in [("flag, 52",True,52,"keep"),("no flag, 52",False,52,"swap"),("no flag, 80",False,80,"keep"),("flag, none",True,None,"keep")]:
    called.clear(); d=U.load(); d["config"]={"enabled":True,"swap_first_frame":True}
    au={"audit_id":"A","ec_id":"E","flags":[],"skill_flow":True}
    if flag: au["story_background"]=True
    U._decide(au,d,score,"t"); g=called[0] if called else None
    print("PASS" if g==want else "FAIL",name,g); fails+=g!=want
print("RESULT fails",fails); shutil.rmtree(T); sys.exit(fails)
