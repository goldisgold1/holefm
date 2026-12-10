"""usage: t.py <higgsfield_step.py>. Temp copy of core: the prompt check refuses a prompt without the no-text line."""
import shutil,sys,tempfile
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="nt_")); shutil.copytree('/home/admin/reels-expert/core',T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/higgsfield_step.py"); (T/"state").mkdir()
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import higgsfield_step as H
assert H.__file__.startswith(str(T))
BC={"id":"BC-01","hair":"long honey-brown hair with bangs"}
tpl=H.prompt_template(BC).replace("<the exact transcript from the Analyst's read; if none, write: No spoken words.>","Hello there")
L="No subtitles, no on-screen text, no captions anywhere in the video; clean frame."
weak=tpl.replace(L,"No new captions, no extra on-screen text, no watermarks.")
chk=lambda p:(H.legend_check(p,bc=BC) or H.take_check(p) or (H.no_text_check(p) if hasattr(H,"no_text_check") else None))
fails=0
for name,p,want in [("template passes",tpl,True),("weak line refused",weak,False),("line missing refused",tpl.replace(L,""),False),("only inside quotes refused",weak.replace("Hello there",L),False),("no final dot passes",tpl.replace("clean frame.","clean frame"),True),("lower case passes",tpl.replace(L,L.lower()),True)]:
    r=chk(p); ok=(r is None)==want; print("PASS" if ok else "FAIL",name,str(r)[:70]); fails+=not ok
print("RESULT fails",fails); shutil.rmtree(T); sys.exit(fails)
