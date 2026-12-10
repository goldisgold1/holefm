"""usage: t.py <higgsfield_step.py> <core>. Temp copy + temp gates db; nothing live."""
import importlib.util,sqlite3,sys,tempfile,shutil
from pathlib import Path
T=Path(tempfile.mkdtemp(prefix="oo_")); shutil.copytree(sys.argv[2],T/"core",ignore=shutil.ignore_patterns("__pycache__","*.bak*","*.before-*")); shutil.copy(sys.argv[1],T/"core/higgsfield_step.py"); (T/"state").mkdir()
sys.path[:]=[str(T/"core")]+[p for p in sys.path if "reels-expert" not in p]
import higgsfield_step as H
assert str(H.__file__).startswith(str(T))
db=T/"q.sqlite"; c=sqlite3.connect(db); c.execute("create table gates(job_id,ec_id,gate,decision,by,note,ts)")
H.BRIDGE_DB=db
E="C2-PROD-20261027-EC04"; fails=[]
def case(name,rows,want,ec=E):
    c.execute("delete from gates"); [c.execute("insert into gates values('j',?,'first_frame',?,?,'',?)",(r[0],r[1],r[2],i)) for i,r in enumerate(rows)]; c.commit()
    got=H._owner_ok('j',ec)[0]; print("PASS" if got==want else "FAIL",name,got); (got==want or fails.append(name))
case("full id approved",[(E,"approved","dot")],True)
case("short id approved",[("EC04","approved","dot")],True)
case("no approval",[],False)
case("auto approval does not count",[(E,"approved","auto (job QA)")],False)
case("short auto does not count",[("EC04","approved","auto (job QA)")],False)
case("other EC does not count",[("EC03","approved","dot")],False)
case("EC1 does not match EC10",[("EC1","approved","dot")],False,"C2-PROD-20261027-EC10")
case("rejected does not count",[("EC04","rejected","dot")],False)
case("later rejection wins",[("EC04","approved","dot"),("EC04","rejected","dot")],False)
case("short rejection beats full approval",[(E,"approved","dot"),("EC04","rejected","dot")],False)
case("empty id does not count",[("","approved","dot")],False)
print("RESULT",fails); shutil.rmtree(T); sys.exit(bool(fails))
