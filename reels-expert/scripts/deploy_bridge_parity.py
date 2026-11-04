"""Build and release the bridge feature extension, preserving all runtime state and secrets.

Only enumerated source files are staged. Activation checks the inspected baseline,
backs up SQLite consistently, and refuses to restart a busy dashboard.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import sys
import tarfile
import tempfile
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));from core import vps
if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
PROOF=ROOT/"output/bridge-editor/parity-stage.json"

def ssh(code,timeout=60):
    r=vps._sprun(vps._argv("cd /home/admin/reels-expert && .venv/bin/python -"),input=code,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout)
    if r.returncode:raise RuntimeError((r.stderr or r.stdout)[-1600:])
    return r.stdout

def stage():
    base=json.loads((ROOT/"output/bridge-editor/parity-source-baseline.json").read_text())["sources"]
    base.update(json.loads((ROOT/"output/bridge-editor/parity-extra-baseline.json").read_text())["hashes"])
    updates={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name,old in base.items() if (ROOT/name).is_file() and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=old}
    expected={name:base[name] for name in updates}
    guard="""import pathlib,json,hashlib
root=pathlib.Path('/home/admin/reels-expert')
for name,expected in EXPECTED.items():
 file=root/name;actual=hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None
 if actual!=expected:raise RuntimeError('Source changed since inspection: '+name)
print(json.dumps({'baseline_matches':True}))
""".replace("EXPECTED",repr(expected))
    print(ssh(guard).strip(),flush=True)
    selected=set(updates)
    for file in (ROOT/"linkpage").rglob("*"):
        if not file.is_file():continue
        parts=file.relative_to(ROOT/"linkpage").parts
        if any(p in {"state","node_modules",".next","output",".playwright-cli"} for p in parts):continue
        if file.name.startswith(".env") or file.name in {"tsconfig.tsbuildinfo","generated.caddy"}:continue
        selected.add(file.relative_to(ROOT).as_posix())
    for name in ["tests/test_bridge_domains.py","scripts/bridge_editor_preview.py","scripts/bridge_parity_browser_checks.js","scripts/bridge_library_actions_checks.js"]:selected.add(name)
    manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sorted(selected)}
    release="bridge-parity-20261015-"+uuid4().hex[:8];remote="/home/admin/reels-expert/releases/"+release
    with tempfile.TemporaryFile() as archive:
        with tarfile.open(fileobj=archive,mode="w:gz") as tar:
            for name in sorted(selected):tar.add(ROOT/name,arcname=name,recursive=False)
        archive.seek(0)
        r=vps._sprun(vps._argv("mkdir -p "+shlex.quote(remote)+" && tar xzf - -C "+shlex.quote(remote)),stdin=archive,capture_output=True,text=True,timeout=90)
    if r.returncode:raise RuntimeError("Source staging failed")
    value={"release":release,"remote":remote,"expected":expected,"updates":updates,"manifest":manifest,"built":False}
    PROOF.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"release":release,"staged_files":len(manifest),"changed_runtime_files":len(updates)}),flush=True)
    r=vps.run("cd "+shlex.quote(remote+"/linkpage")+" && NEXT_TELEMETRY_DISABLED=1 npm ci --include=dev && NEXT_TELEMETRY_DISABLED=1 npm run build && npm test && npm run test:http",timeout=240)
    (ROOT/"output/bridge-editor/parity-staged-validation.log").write_text((r.stdout or "")+(r.stderr or ""),encoding="utf-8")
    if r.returncode:raise RuntimeError("Staged validation failed; see parity-staged-validation.log")
    value["built"]=True;PROOF.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"release":release,"server_build":True,"server_units":True,"server_http":True}),flush=True)

def activate():
    value=json.loads(PROOF.read_text(encoding="utf-8"));assert value["built"]
    code="RELEASE="+repr(value["release"])+"\nEXPECTED="+repr(value["expected"])+"\nUPDATES="+repr(value["updates"])+"\n"+r'''
import os,pathlib,hashlib,shutil,subprocess,json,sys,base64,urllib.request,time,sqlite3,pwd
root=pathlib.Path('/home/admin/reels-expert');stage=root/'releases'/RELEASE;backup=root/'backups'/RELEASE
def digest(file):return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None
for name,expected in EXPECTED.items():
 if digest(root/name)!=expected:raise RuntimeError('Source changed before activation: '+name)
 if digest(stage/name)!=UPDATES[name]:raise RuntimeError('Staged source hash mismatch: '+name)
def environment(service):
 pid=subprocess.check_output(['systemctl','show',service,'-p','MainPID','--value'],text=True).strip()
 return dict(item.decode().split('=',1) for item in pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(bytes([0])) if b'=' in item)
os.environ.update(environment('reels-dash'));sys.path[:0]=[str(root),str(root/'core')]
from dashboard import app
headers={'Authorization':'Basic '+base64.b64encode((app._DASH_USER+':'+app._DASH_PASS).encode()).decode()}
with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8765/api/board',headers=headers),timeout=15) as response:board=json.load(response)
if board.get('running') or board.get('queued'):raise RuntimeError('Dashboard jobs are active; activation did not start')
env=environment('bridge-linkpage');bridge=root/'linkpage'
def owned(value,default):
 file=pathlib.Path(value or default)
 if not file.is_absolute():file=bridge/file
 file=file.resolve()
 if not file.is_relative_to(bridge):raise RuntimeError('Runtime path is outside bridge workspace')
 return file
config=owned(env.get('BRIDGE_STATE_FILE'),'state/pages.json');db=owned(env.get('BRIDGE_DB_FILE'),'state/analytics.sqlite')
network=owned(env.get('BRIDGE_NETWORK_SETTINGS_FILE'),str(config.parent/'network.json'))
config_hash=digest(config);config_revision=json.loads(config.read_text())['revision']
backup.mkdir(mode=0o700,parents=True,exist_ok=False)
for name in UPDATES:
 target=root/name
 if target.exists():
  saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
with sqlite3.connect(db) as source,sqlite3.connect(backup/'analytics.before.sqlite') as target:source.backup(target)
protected={str(f):digest(f) for f in [config,bridge/'.env.local',bridge/'.env.production.local',root/'.env'] if f.is_file()}
if network.exists():shutil.copy2(network,backup/'network.before.json')
before=json.loads(config.read_text())
def counts():
 with sqlite3.connect(db) as conn:return dict(zip(['views','clicks'],conn.execute('SELECT COALESCE(SUM(visits),0),COALESCE(SUM(clicks),0) FROM daily_counts').fetchone()))
prior_counts=counts();old_build=backup/'next.before';swapped=False
try:
 subprocess.run(['systemctl','stop','bridge-linkpage'],check=True,capture_output=True)
 (bridge/'.next').rename(old_build);swapped=True
 shutil.copytree(stage/'linkpage/.next',bridge/'.next')
 user=pwd.getpwnam('admin')
 for parent,dirs,files in os.walk(bridge/'.next'):
  os.chown(parent,user.pw_uid,user.pw_gid)
  for name in files:os.chown(pathlib.Path(parent)/name,user.pw_uid,user.pw_gid)
 for name in UPDATES:
  destination=root/name;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(stage/name,destination)
 subprocess.run([str(root/'.venv/bin/python'),'-m','py_compile',str(root/'dashboard/app.py'),str(root/'core/bridge_admin.py')],check=True,capture_output=True)
 subprocess.run(['systemctl','start','bridge-linkpage'],check=True,capture_output=True)
 for attempt in range(40):
  try:
   with urllib.request.urlopen('http://127.0.0.1:8788/api/health',timeout=2) as response:
    if response.status==200:break
  except Exception:time.sleep(.25)
 else:raise RuntimeError('Bridge failed its startup check')
 subprocess.run(['systemctl','restart','reels-dash'],check=True,capture_output=True)
 time.sleep(1)
 import bridge_admin as BA
 code,connection=BA.network_settings()
 if code!=200:raise RuntimeError('Network API unavailable')
 if not connection.get('enabled'):
  code,connection=BA.network_settings({'revision':connection['revision'],'enabled':True,'fail_closed':True})
  if code!=200:raise RuntimeError('Could not enable network intelligence')
 code,test=BA.network_settings(test=True)
 if code!=200 or not test.get('ok') or not test.get('connection',{}).get('ready'):raise RuntimeError('Live provider check failed')
 if any(digest(pathlib.Path(name))!=old for name,old in protected.items()):raise RuntimeError('Protected runtime file changed during release')
 services={name:subprocess.check_output(['systemctl','is-active',name],text=True).strip() for name in ['bridge-linkpage','reels-dash','caddy']}
 if any(state!='active' for state in services.values()):raise RuntimeError('A required service is not active')
 result={'release':RELEASE,'backup':str(backup),'services':services,'configuration_revision_before':config_revision,'configuration_revision_after':json.loads(config.read_text())['revision'],'configuration_bytes_preserved':digest(config)==config_hash,'environment_files_preserved':True,'analytics_before':prior_counts,'analytics_after':counts(),'source_hashes_verified':all(digest(root/name)==value for name,value in UPDATES.items()),'network':test['connection'],'live_provider_test':True,'cloudflare_plan_changed':False,'production_destination_followed':False}
 (stage/'activation.json').write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps(result))
except Exception:
 subprocess.run(['systemctl','stop','bridge-linkpage'],capture_output=True)
 if swapped:
  failed=backup/'next.failed'
  if(bridge/'.next').exists():(bridge/'.next').rename(failed)
  old_build.rename(bridge/'.next')
 for name,old in EXPECTED.items():
  target=root/name;saved=backup/name
  if saved.exists():shutil.copy2(saved,target)
  elif old is None and target.is_file():target.unlink()
 if(backup/'network.before.json').exists():shutil.copy2(backup/'network.before.json',network)
 elif network.is_file():network.unlink()
 subprocess.run(['systemctl','start','bridge-linkpage'],capture_output=True)
 subprocess.run(['systemctl','restart','reels-dash'],capture_output=True)
 raise
'''
    output=ssh(code,timeout=120);result=json.loads(output)
    (ROOT/"output/bridge-editor/parity-release.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result))

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("mode",choices=["stage","activate"]);args=parser.parse_args()
    stage() if args.mode=="stage" else activate()
