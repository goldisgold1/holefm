"""Read-only live release checks. Never follows a production destination or prints permits."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import vps
if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
ROOT=Path(__file__).resolve().parents[1]

remote=r'''
import pathlib,subprocess,os,sys,json,hashlib,base64,urllib.request,urllib.error
from html.parser import HTMLParser
root=pathlib.Path('/home/admin/reels-expert')
def environment(service):
 pid=subprocess.check_output(['systemctl','show',service,'-p','MainPID','--value'],text=True).strip()
 return dict(item.decode().split('=',1) for item in pathlib.Path('/proc/'+pid+'/environ').read_bytes().split(bytes([0])) if b'=' in item)
os.environ.update(environment('reels-dash'));sys.path[:0]=[str(root),str(root/'core')]
from dashboard import app
import bridge_admin as BA
headers={'Authorization':'Basic '+base64.b64encode((app._DASH_USER+':'+app._DASH_PASS).encode()).decode()}
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(NoRedirect)
def request(url,extra=None,body=None,method=None):
 req=urllib.request.Request(url,headers=extra or {},data=body,method=method)
 try:
  with opener.open(req,timeout=18) as response:return response.status,response.headers,response.read()
 except urllib.error.HTTPError as error:return error.code,error.headers,error.read()
code,cfg=BA.get_config();assert code==200
code,connection=BA.network_settings();assert code==200 and connection['enabled'] and connection['ready']
for name in ['hf-bridge-library.js','hf-bridge-insights.js','hf-bridge.js','hf-bridge.css']:
 code,_,raw=request('http://127.0.0.1:8765/assets/hole/'+name,headers)
 assert code==200 and hashlib.sha256(raw).digest()==hashlib.sha256((root/'dashboard/assets/hole'/name).read_bytes()).digest(),name
code,_,html=request('http://127.0.0.1:8765/',headers);assert code==200
class Scripts(HTMLParser):
 def __init__(self):super().__init__();self.src=[]
 def handle_starttag(self,tag,attrs):
  if tag=='script':self.src.append(dict(attrs).get('src',''))
scripts=Scripts();scripts.feed(html.decode())
ordered=['/assets/hole/hf-bridge-countries.js','/assets/hole/hf-bridge-library.js','/assets/hole/hf-bridge-insights.js','/assets/hole/hf-bridge.js']
assert all(name in scripts.src for name in ordered)
assert [scripts.src.index(name) for name in ordered]==sorted(scripts.src.index(name) for name in ordered)
code,_,raw=request('http://127.0.0.1:8765/api/bridge/network',headers);assert code==200 and json.loads(raw)['ready']
for origin in ['', 'https://foreign.invalid']:
 code,_,_=request('http://127.0.0.1:8765/api/bridge/network',{**headers,'Origin':origin,'Content-Type':'application/json'},b'{"action":"test"}','POST');assert code==403
code,_,raw=request('http://127.0.0.1:8765/api/bridge/network',{**headers,'Origin':'http://127.0.0.1:8765','Content-Type':'application/json'},b'{"action":"test"}','POST');assert code==200 and json.loads(raw)['ok']
code,_,raw=request('http://127.0.0.1:8765/api/bridge/stats',headers);assert code==200
stats=json.loads(raw);prior={key:sum(row.get(key,0) for row in stats.get('accounts',[])) for key in ['visits','clicks']}
page=next(p for p in cfg['pages'] if p['enabled']);route=next(r for r in cfg['routes'] if r['page_id']==page['id'] and r['host']=='scarlettroses.com')
base='https://'+route['host'];ua='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'
public={}
for label,path,agent,expected in [('human_gate',route['path'],ua,200),('crawler_preview',route['path'],'facebookexternalhit/1.1',200),('private_config','/api/config',ua,404),('private_network','/api/config/network',ua,404),('unsigned_redirect','/go/'+page['id'],ua,403)]:
 code,head,body=request(base+path,{'User-Agent':agent});assert code==expected,(label,code)
 text=body.decode(errors='replace')
 if label in ['human_gate','crawler_preview']:
  assert all(not link.get('destination_url') or link['destination_url'] not in text for p in cfg['pages'] for link in p['links'])
  assert all(link['title'] not in text for link in page['links'] if link['visible'])
 if label=='human_gate':assert 'One quick check' in text
 if label=='crawler_preview':assert '/go/' not in text and '/handoff/' not in text
 assert not head.get('Location'),label
 public[label]=code
node=r"""import {readConfig} from './src/lib/config.ts';
import {lookupNetwork,networkStatus} from './src/lib/network.ts';
import {createPermit,humanCookieName} from './src/lib/auth.ts';
const cfg=readConfig(),page=cfg.pages.find(p=>p.enabled),host='scarlettroses.com';
const lookup=await lookupNetwork('194.233.80.34');
if(lookup.status!=='ok')throw Error('Live network lookup failed');
if(!lookup.flags.hosting&&!lookup.flags.vpn&&!lookup.flags.anonymous)throw Error('Server network is no longer detected; no negative test available');
const age=createPermit('age',page.id,host),human=createPermit('human',page.id,host),link=page.links.find(l=>l.visible&&l.destination_url);
const response=await fetch('https://'+host+'/go/'+page.id+'/'+link.id+'?age='+encodeURIComponent(age),{method:'HEAD',redirect:'manual',headers:{'User-Agent':'Mozilla/5.0 AppleWebKit/605.1.15 Version/18.0 Safari/604.1','Cookie':humanCookieName(page.id)+'='+human},signal:AbortSignal.timeout(15000)});
if(response.status!==403||response.headers.get('location'))throw Error('Detected network reached the protected redirect');
console.log(JSON.stringify({provider_flags:lookup.flags,detected_network_redirect_status:response.status,no_destination_redirect:true,network:networkStatus()}));
"""
bridge_env=environment('bridge-linkpage');env={**os.environ,**bridge_env};assert env.get('BRIDGE_TEST_MODE')!='true' and not env.get('BRIDGE_NETWORK_TEST_ORIGIN')
result=subprocess.run(['node','--input-type=module','-e',node],cwd=root/'linkpage',env=env,capture_output=True,text=True,timeout=35)
if result.returncode:raise RuntimeError('Integrated live network check failed: '+result.stderr[-500:])
live=json.loads(result.stdout)
code,_,raw=request('http://127.0.0.1:8765/api/bridge/stats',headers);after=json.loads(raw)
assert {key:sum(row.get(key,0) for row in after.get('accounts',[])) for key in ['visits','clicks']}==prior
code,_,_=request('http://127.0.0.1:8788/api/health');assert code==200
print(json.dumps({'assets_verified':True,'script_order_verified':True,'dashboard_network_proxy':True,'origin_checks':True,'stats_proxy':True,'public_http':public,'live_provider':live,'health':200,'statistics_unchanged':True,'configuration_revision':cfg['revision'],'production_destination_followed':False}))
'''
r=vps._sprun(vps._argv('cd /home/admin/reels-expert && .venv/bin/python -'),input=remote,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=110)
if r.returncode:raise SystemExit((r.stderr or r.stdout)[-1800:])
value=json.loads(r.stdout)
target=ROOT/'output/bridge-editor/parity-live-verification.json';target.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
release=ROOT/'output/bridge-editor/parity-release.json';receipt=json.loads(release.read_text(encoding='utf-8'));receipt['verification']=value;release.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
print(json.dumps(value))
