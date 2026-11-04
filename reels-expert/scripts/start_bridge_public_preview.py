"""Start an isolated, free HTTPS bridge test address on the existing VPS.

No production page configuration or bridge environment is changed. Cloudflare
credentials are read only on the server; the returned proof contains no secrets.
Stop the preview with systemctl stop bridge-preview-tunnel bridge-preview-gateway
bridge-preview-app on the VPS.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import vps

REMOTE = r"""import os,json,sys,subprocess,urllib.request,urllib.error,hashlib,re,secrets,pwd,socket,time
from pathlib import Path
root=Path('/home/admin/reels-expert'); preview=root/'linkpage/state/public-preview'; binary=root/'tools/cloudflared'
if preview.exists():raise RuntimeError('A preview already exists; inspect it before changing it')
for port in [8789,8791,8792]:
    with socket.socket() as probe:probe.bind(('127.0.0.1',port))
original=hashlib.sha256((root/'linkpage/state/pages.json').read_bytes()).hexdigest()
pid=subprocess.check_output(['systemctl','show','reels-dash','--property=MainPID','--value'],text=True).strip()
for item in Path('/proc/'+pid+'/environ').read_bytes().split(bytes([0])):
    if b'=' in item:
        k,v=item.split(b'=',1);os.environ[k.decode()]=v.decode()
sys.path[:0]=[str(root),str(root/'core')]
import bridge_domains as BD
request=urllib.request.Request('https://api.github.com/repos/cloudflare/cloudflared/releases/latest',headers={'User-Agent':'owned-bridge-preview-setup'})
with urllib.request.urlopen(request,timeout=25) as response:release=json.load(response)
asset=next(a for a in release['assets'] if a['name']=='cloudflared-linux-amd64')
digest=asset.get('digest','')
if not digest.startswith('sha256:'):raise RuntimeError('Official download has no checksum')
with urllib.request.urlopen(asset['browser_download_url'],timeout=40) as response:data=response.read()
if hashlib.sha256(data).hexdigest()!=digest.split(':',1)[1]:raise RuntimeError('Cloudflared checksum mismatch')
binary.parent.mkdir(exist_ok=True);binary.write_bytes(data);os.chmod(binary,0o755)
user=pwd.getpwnam('admin');preview.mkdir(mode=0o700)
os.chown(preview,user.pw_uid,user.pw_gid)

def write_private(name,value):
    target=preview/name
    target.write_text(value);os.chmod(target,0o600);os.chown(target,user.pw_uid,user.pw_gid)

write_private('info.json',json.dumps({'host':'','country_trusted':False,'app_port':8789}))
units={
 'bridge-preview-tunnel':f'''[Unit]
Description=Temporary bridge Cloudflare Quick Tunnel
After=network-online.target
[Service]
Type=simple
User=admin
WorkingDirectory={preview}
ExecStart={binary} tunnel --url http://127.0.0.1:8791 --metrics 127.0.0.1:8792 --no-autoupdate
Restart=no
''',
 'bridge-preview-app':f'''[Unit]
Description=Isolated bridge test application
After=network-online.target
[Service]
Type=simple
User=admin
WorkingDirectory={root}/linkpage
EnvironmentFile={preview}/bridge.env
ExecStart=/usr/bin/node {root}/linkpage/node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 8789
Restart=on-failure
RestartSec=3
''',
 'bridge-preview-gateway':f'''[Unit]
Description=Loopback gateway for temporary bridge testing
After=network-online.target
[Service]
Type=simple
User=admin
WorkingDirectory={root}
ExecStart={root}/.venv/bin/python {root}/scripts/bridge_public_preview.py
Restart=on-failure
RestartSec=3
'''}
for name,value in units.items():
    target=Path('/etc/systemd/system')/(name+'.service')
    if target.exists():raise RuntimeError('Preview unit already exists')
    target.write_text(value)
subprocess.run(['systemctl','daemon-reload'],check=True,capture_output=True)
started=[]
try:
    subprocess.run(['systemctl','start','bridge-preview-tunnel'],check=True,capture_output=True,timeout=15);started.append('bridge-preview-tunnel')
    host=None
    for _ in range(60):
        log=subprocess.check_output(['journalctl','-u','bridge-preview-tunnel','--no-pager','-o','cat','-n','80'],text=True)
        found=re.findall(r'https://([a-z0-9-]+\.trycloudflare\.com)',log)
        if found:host=found[-1];break
        time.sleep(0.5)
    if not host:raise RuntimeError('Quick Tunnel did not return a test hostname')
    account=BD._credentials()['account_id']
    widget=BD._cf('POST','/accounts/'+account+'/challenges/widgets',{'name':'Bridge temporary preview','domains':[host],'mode':'managed','clearance_level':'no_clearance'})
    values={'NODE_ENV':'production','NEXT_TELEMETRY_DISABLED':'1','BRIDGE_STATE_FILE':str(preview/'pages.json'),
        'BRIDGE_DB_FILE':str(preview/'analytics.sqlite'),'BRIDGE_MEDIA_DIR':str(root/'linkpage/state/media'),
        'BRIDGE_SESSION_SECRET':secrets.token_hex(32),'BRIDGE_ADMIN_TOKEN':'','BRIDGE_STATS_TOKEN':'','BRIDGE_TRUST_CADDY':'true',
        'TURNSTILE_SITE_KEY':widget['sitekey'],'TURNSTILE_SECRET_KEY':widget['secret']}
    write_private('bridge.env',chr(10).join(key+'='+value for key,value in values.items())+chr(10))
    info={'host':host,'country_trusted':False,'app_port':8789,'widget_sitekey':widget['sitekey'],'created_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    write_private('info.json',json.dumps(info))
    from scripts.bridge_public_preview import sync_config
    sync_config(host);os.chown(preview/'pages.json',user.pw_uid,user.pw_gid)
    subprocess.run(['/usr/bin/node','--experimental-strip-types','--input-type=module','-e',"import { validateConfig } from './src/lib/config.ts'; import { readFileSync } from 'node:fs'; validateConfig(JSON.parse(readFileSync(process.argv[1],'utf8'))); console.log('Preview configuration valid');",str(preview/'pages.json')],cwd=root/'linkpage',check=True,capture_output=True,timeout=15)
    for name in ['bridge-preview-app','bridge-preview-gateway']:
        subprocess.run(['systemctl','start',name],check=True,capture_output=True,timeout=15);started.append(name)
    for _ in range(40):
        try:
            with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8791/',headers={'Host':host,'CF-Connecting-IP':'198.51.100.2'}),timeout=3) as response:
                body=response.read().decode()
            if 'One quick check' in body:break
        except urllib.error.URLError:pass
        time.sleep(0.5)
    else:raise RuntimeError('Preview human gate did not become ready')
    def probe(headers):
        request=urllib.request.Request('https://'+host+'/__preview/probe',headers={'User-Agent':'Mozilla/5.0',**headers})
        try:
            with urllib.request.urlopen(request,timeout=8) as response:return response.status,json.load(response)
        except urllib.error.HTTPError as response:return response.code,{}
    normal_status,normal=probe({})
    country_status,country=probe({'CF-IPCountry':'US'})
    ip_status,ip=probe({'CF-Connecting-IP':'192.0.2.10'})
    info['country_trusted']=normal_status==200 and bool(re.fullmatch('[A-Z]{2}',normal.get('received_country',''))) and normal['received_country']!='XX' and (country_status==403 or country.get('received_country')==normal['received_country'])
    write_private('info.json',json.dumps(info))
    print(json.dumps({'url':'https://'+host,'human_check_configured':True,'separate_test_stats':True,'production_config_unchanged':original==hashlib.sha256((root/'linkpage/state/pages.json').read_bytes()).hexdigest(),'country_headers_available':info['country_trusted'],'client_ip_spoof_rejected':ip_status==403 or not ip.get('ip_is_test_spoof',True),'cloudflared_version':release['tag_name'],'services':{name:subprocess.check_output(['systemctl','is-active',name],text=True).strip() for name in started}}))
except Exception as error:
    for name in reversed(started):subprocess.run(['systemctl','stop',name],capture_output=True,timeout=15)
    print(json.dumps({'setup_failed':True,'error_type':type(error).__name__,'reason':str(error) if isinstance(error,(RuntimeError,BD.BridgeError)) else 'Local preview setup failed; private details were withheld'}))
    sys.exit(1)
"""


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    compile(REMOTE, "remote-preview-setup", "exec")
    with tempfile.TemporaryFile() as archive:
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            tar.add(ROOT / "scripts/bridge_public_preview.py", arcname="scripts/bridge_public_preview.py", recursive=False)
        archive.seek(0)
        result = vps._sprun(vps._argv("tar xzf - -C /home/admin/reels-expert"), stdin=archive,
                            capture_output=True, text=True, timeout=35)
    if result.returncode:
        raise SystemExit("Preview helper upload failed")
    result = vps._sprun(vps._argv("cd /home/admin/reels-expert && .venv/bin/python -"), input=REMOTE,
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=140)
    print(result.stdout.strip())
    if result.returncode:
        raise SystemExit("Preview setup did not complete")
    proof = json.loads(result.stdout.strip().splitlines()[-1])
    (ROOT / "output/bridge-editor/public-preview.json").write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    main()
