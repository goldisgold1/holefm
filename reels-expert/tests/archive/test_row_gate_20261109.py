"""usage: t.py <higgsfield_step.py>. Temp copy: a ready row must reopen when its gates change."""
import shutil,sys,tempfile
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="gt_")); shutil.copytree('/home/admin/reels-expert/core',T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/higgsfield_step.py"); (T/"state").mkdir()
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import higgsfield_step as H
assert H.__file__.startswith(str(T))
f=getattr(H,"_row_gate_changed",None)
if not f: print("FAIL no re-check of a ready row"); shutil.rmtree(T); sys.exit(1)
L=H.NO_TEXT_LINE; ok_row={"ref_pic":"/a.png","prompt":"x "+L}
A=lambda st,ref="/a.png":{"A":{"audit_id":"A","ec_id":"E","job_id":"J","status":st,"ref_pic":ref,"created_at":"t"}}
fails=0
for name,row,aud,want in [("still pass, same frame",ok_row,A("pass"),False),("audit no longer pass",ok_row,A("awaiting_image_generation",None),True),("audit flagged",ok_row,A("flagged"),True),("frame changed",ok_row,A("pass","/b.png"),True),("no audit",ok_row,{},True),("prompt lost the line",{"ref_pic":"/a.png","prompt":"No new captions"},A("pass"),True)]:
    g=f(row,aud,"J","E"); ok=g==want; print("PASS" if ok else "FAIL",name,g); fails+=not ok
print("RESULT fails",fails); shutil.rmtree(T); sys.exit(fails)
