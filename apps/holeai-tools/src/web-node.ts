// Hole AI desktop tools in the browser (HoleAI Generate → Tools, web version). The app was written for Electron with Node in
// the page (window.require('fs'), child_process, ipcRenderer). On the web only the tools that call AI APIs work: their API
// requests and API-key handlers go through the tools host (apps/holeai-tools/host/host.cjs). Tools that work on files with
// ffmpeg, Python or exiftool stay in the desktop app (owner 2026-10-12): file and program calls here answer "desktop only".
import {Buffer} from 'buffer';
import pathBrowser from 'path-browserify';

const API='/api/generate/tools';
type Env={platform:string;arch:string;workspace:string;tmpdir:string;homedir:string;cwd:string;execPath:string;resourcesPath:string;cpus:number;totalmem:number;version:string;versions:Record<string,string>;env:Record<string,string>;mainError:string;handlers:string[]};

// ── Session: the dashboard's sign-in cookie, plus its CSRF token for anything that is not a GET ──
function syncGet(url:string){
  const x=new XMLHttpRequest();x.open('GET',url,false);x.send(null);
  if(x.status===401){location.href='/';throw new Error('Signed out: sign in to HoleAI again');}
  return JSON.parse(x.responseText||'{}');
}
const status=syncGet('/api/auth/status');
if(!status.authenticated)location.href='/';
const CSRF:string=status.csrf??'';
const ENV:Env=syncGet(`${API}/env`);
const jsonHeaders={'content-type':'application/json','x-holeai-csrf':CSRF};

// ── Values crossing HTTP keep their shape (Buffers, errors) ──
const enc=(v:any):any=>{
  if(v instanceof Uint8Array)return {__b64:Buffer.from(v).toString('base64')};
  if(v instanceof ArrayBuffer)return {__b64:Buffer.from(new Uint8Array(v)).toString('base64')};
  if(Array.isArray(v))return v.map(enc);
  if(v&&typeof v==='object'&&(v.constructor===Object||Object.getPrototypeOf(v)===null)){const o:any={};for(const k of Object.keys(v))if(typeof v[k]!=='function')o[k]=enc(v[k]);return o;}
  return v;
};
const dec=(v:any):any=>{
  if(Array.isArray(v))return v.map(dec);
  if(v&&typeof v==='object'){
    if('__b64' in v)return Buffer.from(v.__b64,'base64');
    if('__error' in v)return failure(v.__error);
    const o:any={};for(const k of Object.keys(v))o[k]=dec(v[k]);return o;
  }
  return v;
};
function failure(e:{message?:string;code?:string}={}){const err:any=new Error(e.message||'Failed');if(e.code)err.code=e.code;return err;}
const callAsync=async(route:string,body:unknown)=>{const res=await fetchNative(API+route,{method:'POST',credentials:'same-origin',headers:jsonHeaders,body:JSON.stringify(body)});const r=await res.json();if(!r.ok)throw failure(r.error);return dec(r.value);};
const callSync=(route:string,body:unknown)=>{const x=new XMLHttpRequest();x.open('POST',API+route,false);for(const [k,v] of Object.entries(jsonHeaders))x.setRequestHeader(k,v);x.send(JSON.stringify(body));const r=JSON.parse(x.responseText||'{}');if(!r.ok)throw failure(r.error);return dec(r.value);};

// ── Tiny EventEmitter (child processes, http responses) ──
class Emitter{
  private map=new Map<string,Function[]>();
  on(e:string,f:Function){this.map.set(e,[...(this.map.get(e)??[]),f]);return this;}
  addListener(e:string,f:Function){return this.on(e,f);}
  once(e:string,f:Function){const w=(...a:any[])=>{this.off(e,w);f(...a);};return this.on(e,w);}
  off(e:string,f:Function){this.map.set(e,(this.map.get(e)??[]).filter(x=>x!==f));return this;}
  removeListener(e:string,f:Function){return this.off(e,f);}
  removeAllListeners(e?:string){if(e)this.map.delete(e);else this.map.clear();return this;}
  emit(e:string,...a:any[]){const fs=this.map.get(e)??[];fs.forEach(f=>f(...a));return fs.length>0;}
  listenerCount(e:string){return (this.map.get(e)??[]).length;}
}

// ── fs: no file access on the web; reads find nothing, writes say the tool runs in the desktop app ──
const desktopOnly=()=>Object.assign(new Error('This runs in the HoleAI desktop app (its files stay on your computer)'),{code:'DESKTOP_ONLY'});
const missing=(p:any)=>Object.assign(new Error(`ENOENT: no such file, ${p}`),{code:'ENOENT'});
const FS_SYNC:Record<string,(...a:any[])=>any>={
  existsSync:()=>false,readdirSync:()=>[],mkdirSync:()=>undefined,realpathSync:(p:any)=>p,
  accessSync:(p:any)=>{throw missing(p);},lstatSync:(p:any)=>{throw missing(p);},readFileSync:(p:any)=>{throw missing(p);},openSync:(p:any)=>{throw missing(p);},
  statSync:(p:any,o?:any)=>{if(o?.throwIfNoEntry===false)return undefined;throw missing(p);}
};
const fsPromises:any=new Proxy({},{get:(_t,name:string)=>async(...args:any[])=>{
  if(name==='readdir')return [];if(name==='mkdir')return undefined;
  if(['readFile','stat','lstat','access','open','realpath'].includes(name))throw missing(args[0]);
  throw desktopOnly();
}});
const fs:any=new Proxy({},{get:(_t,name:string)=>{
  if(name==='promises')return fsPromises;
  if(name==='constants')return {F_OK:0,R_OK:4,W_OK:2,X_OK:1};
  if(name in FS_SYNC)return FS_SYNC[name];
  if(name==='exists')return (_p:string,cb:(ok:boolean)=>void)=>setTimeout(()=>cb(false),0);
  if(name==='createWriteStream'||name==='createReadStream')return ()=>{throw desktopOnly();};
  if(name.endsWith('Sync'))return ()=>{throw desktopOnly();};
  return (...args:any[])=>{const cb=typeof args[args.length-1]==='function'?args.pop():null;const run=fsPromises[name](...args);if(cb){run.then((v:any)=>cb(null,v),(e:any)=>cb(e));return undefined;}return run;};
}});

// ── path (forward slashes; a Windows drive letter is kept) ──
const toSlash=(p:any)=>typeof p==='string'?p.replace(/\\/g,'/'):p;
const winDrive=/^[A-Za-z]:\//;
const pathMod:any={...pathBrowser};
for(const fn of ['join','resolve','normalize','dirname','basename','extname','relative','parse','isAbsolute','format']){
  const orig=(pathBrowser as any)[fn];
  pathMod[fn]=(...a:any[])=>{
    const args=a.map(toSlash);
    if(fn==='isAbsolute')return winDrive.test(args[0])||orig(args[0]);
    if(winDrive.test(args[0]??'')&&['join','normalize','dirname','resolve'].includes(fn)){const drive=args[0].slice(0,2);const out=orig(args[0].slice(2)||'/',...args.slice(1));return drive+(out.startsWith('/')?out:'/'+out);}
    if(fn==='resolve')return orig(ENV.cwd.replace(/\\/g,'/'),...args);
    return orig(...args);
  };
}
pathMod.sep='/';pathMod.delimiter=ENV.platform==='win32'?';':':';pathMod.posix=pathMod;pathMod.win32=pathMod;

// ── os, process, url ──
const os={tmpdir:()=>ENV.tmpdir,homedir:()=>ENV.homedir,platform:()=>ENV.platform,arch:()=>ENV.arch,type:()=>ENV.platform==='win32'?'Windows_NT':'Linux',release:()=>'',hostname:()=>'holeai',
  cpus:()=>Array.from({length:ENV.cpus},()=>({model:'',speed:0})),totalmem:()=>ENV.totalmem,freemem:()=>ENV.totalmem/2,EOL:'\n',userInfo:()=>({username:'holeai',homedir:ENV.homedir}),networkInterfaces:()=>({}),uptime:()=>0,loadavg:()=>[0,0,0]};
const processObj:any={env:{...ENV.env},platform:ENV.platform,arch:ENV.arch,versions:ENV.versions,version:ENV.version,execPath:ENV.execPath,resourcesPath:ENV.resourcesPath,pid:1,argv:[],cwd:()=>ENV.cwd,
  on:()=>processObj,once:()=>processObj,off:()=>processObj,nextTick:(f:Function,...a:any[])=>queueMicrotask(()=>f(...a)),hrtime:Object.assign(()=>[0,0],{bigint:()=>BigInt(Math.round(performance.now()*1e6))}),
  memoryUsage:()=>({rss:0,heapUsed:0,heapTotal:0}),exit:()=>{},kill:()=>true,stdout:{write:()=>true},stderr:{write:()=>true}};
const fileUrl=(p:string)=>new URL(`${API}/file?path=${encodeURIComponent(p)}`,location.origin);
const url={
  fileURLToPath:(u:any)=>{const s=String(u?.href??u);const m=/\/api\/generate\/tools\/file\?path=([^&]+)/.exec(s);if(m)return decodeURIComponent(m[1]);return decodeURIComponent(s.replace(/^file:\/\/\/?/,'/')).replace(/^\/([A-Za-z]:)/,'$1');},
  pathToFileURL:(p:string)=>fileUrl(p),URL,URLSearchParams,format:(u:any)=>String(u?.href??u),parse:(s:string)=>new URL(s,location.origin)
};

// ── child_process: programs (ffmpeg, Python, exiftool) run only in the desktop app ──
class ChildProcess extends Emitter{
  pid=0;exitCode:number|null=null;killed=false;stdout:any=new Emitter();stderr:any=new Emitter();stdin:any={write:()=>true,end:()=>{},on:()=>this.stdin};
  constructor(){super();for(const s of [this.stdout,this.stderr]){s.setEncoding=()=>s;s.pipe=(x:any)=>x;}setTimeout(()=>this.emit('error',desktopOnly()),0);}
  kill(){this.killed=true;return true;} unref(){return this;} ref(){return this;}
}
const childProcess={
  spawn:()=>new ChildProcess(),
  spawnSync:()=>({status:1,signal:null,stdout:Buffer.alloc(0),stderr:Buffer.from('This runs in the HoleAI desktop app'),output:[],error:desktopOnly()}),
  execFileSync:()=>{throw desktopOnly();},execSync:()=>{throw desktopOnly();},
  execFile:(...a:any[])=>{const cb=a.find(x=>typeof x==='function');setTimeout(()=>cb?.(desktopOnly(),'',''),0);return new ChildProcess();},
  exec:(...a:any[])=>{const cb=a.find(x=>typeof x==='function');setTimeout(()=>cb?.(desktopOnly(),'',''),0);return new ChildProcess();}
};

// ── crypto (the Vertex service-account token is signed on the host) ──
const cryptoMod={
  createSign:(alg:string)=>{let data=Buffer.alloc(0);const s={update:(d:any)=>{data=Buffer.concat([data,Buffer.from(Buffer.isBuffer(d)?d:String(d))]);return s;},end:()=>s,
    sign:(key:any,format?:string)=>callSync('/crypto',{op:'sign',alg,data:data.toString('base64'),inputEncoding:'base64',key:typeof key==='string'?key:key?.key,format})};return s;},
  createHash:(alg:string)=>{let data=Buffer.alloc(0);const h={update:(d:any,e?:string)=>{data=Buffer.concat([data,Buffer.isBuffer(d)?d:Buffer.from(String(d),(e as any)||'utf8')]);return h;},
    digest:(format?:string)=>callSync('/crypto',{op:'hash',alg,data:data.toString('base64'),inputEncoding:'base64',format})};return h;},
  createHmac:(alg:string,key:string)=>{let data=Buffer.alloc(0);const h={update:(d:any)=>{data=Buffer.concat([data,Buffer.from(Buffer.isBuffer(d)?d:String(d))]);return h;},
    digest:(format?:string)=>callSync('/crypto',{op:'hmac',alg,key,data:data.toString('base64'),inputEncoding:'base64',format})};return h;},
  randomUUID:()=>crypto.randomUUID(),
  randomBytes:(n:number)=>Buffer.from(crypto.getRandomValues(new Uint8Array(n))),
  randomInt:(a:number,b?:number)=>{const [lo,hi]=b===undefined?[0,a]:[a,b];return lo+Math.floor(Math.random()*(hi-lo));}
};

// ── http/https: API requests the page cannot make itself go through the host (AI APIs only) ──
function proxied(target:string,method:string,headers:Record<string,string>,body?:BodyInit|null){
  return fetchNative(`${API}/proxy?url=${encodeURIComponent(target)}`,{method:'POST',credentials:'same-origin',headers:{'x-holeai-csrf':CSRF,'x-proxy-method':method,'x-proxy-headers':JSON.stringify(headers)},body:body??undefined});
}
const makeHttp=()=>{
  const request=(input:any,optsOrCb?:any,maybeCb?:any)=>{
    const opts=typeof optsOrCb==='object'?optsOrCb:{};const cb=typeof optsOrCb==='function'?optsOrCb:maybeCb;
    const target=typeof input==='string'?input:input instanceof URL?input.href:`${input.protocol||'https:'}//${input.hostname||input.host}${input.path||'/'}`;
    const req:any=new Emitter();const chunks:Buffer[]=[];
    req.write=(d:any)=>{chunks.push(Buffer.isBuffer(d)?d:Buffer.from(String(d)));return true;};
    req.setTimeout=()=>req;req.destroy=()=>{req.aborted=true;};req.abort=req.destroy;
    req.end=(d?:any)=>{if(d)req.write(d);
      proxied(target,(opts.method||input?.method||'GET').toUpperCase(),opts.headers||input?.headers||{},chunks.length?Buffer.concat(chunks):undefined).then(async r=>{
        const res:any=new Emitter();res.statusCode=r.status;res.statusMessage=r.statusText;
        try{res.headers=JSON.parse(decodeURIComponent(r.headers.get('x-proxy-headers')||'%7B%7D'));}catch{res.headers={};}
        res.setEncoding=(e:string)=>{res.encoding=e;return res;};res.resume=()=>res;res.pipe=(dest:any)=>{res.on('data',(b:any)=>dest.write?.(b));res.on('end',()=>dest.end?.());return dest;};
        cb?.(res);req.emit('response',res);
        const b=Buffer.from(new Uint8Array(await r.arrayBuffer()));res.emit('data',res.encoding?b.toString(res.encoding):b);res.emit('end');
      },e=>req.emit('error',e));
      return req;};
    return req;
  };
  return {request,get:(i:any,o?:any,c?:any)=>{const r=request(i,o,c);r.end();return r;},Agent:class{}};
};

// ── Electron for the page: ipcRenderer to the host (API handlers only), shell opens in a new tab ──
const busListeners=new Map<string,Function[]>();let bus:EventSource|null=null;
function ensureBus(){
  if(bus)return;bus=new EventSource(`${API}/events`);
  bus.onmessage=m=>{const {channel,args}=JSON.parse(m.data);const decoded=dec(args??[]);
    if(channel==='holeai-web-open'){const o=decoded[0]??{};if(o.url)window.open(o.url,'_blank','noopener');else if(o.path)window.open(fileUrl(o.path).href,'_blank','noopener');return;}
    if(channel==='holeai-web-message'){const o=decoded[0]??{};notice([o.title,o.message,o.detail].filter(Boolean).join('\n'));return;}
    for(const fn of busListeners.get(channel)??[])fn({sender:ipcRenderer},...decoded);};
}
function notice(text:string){if(!text)return;const el=document.createElement('div');el.textContent=text;el.style.cssText='position:fixed;right:16px;bottom:16px;z-index:99999;max-width:420px;white-space:pre-wrap;background:#18181b;color:#e5e7eb;border:1px solid #3f3f46;border-radius:12px;padding:12px 14px;font:13px system-ui;box-shadow:0 12px 30px rgba(0,0,0,.5)';document.body.append(el);setTimeout(()=>el.remove(),9000);}
const ipcRenderer={
  invoke:async(channel:string,...args:any[])=>{
    const res=await fetchNative(`${API}/ipc/${encodeURIComponent(channel)}`,{method:'POST',credentials:'same-origin',headers:jsonHeaders,body:JSON.stringify({args:enc(args)})});
    const r=await res.json();
    if(res.status===409)throw desktopOnly();
    if(!r.ok)throw failure(r.error);
    return dec(r.value);
  },
  on:(channel:string,fn:Function)=>{ensureBus();busListeners.set(channel,[...(busListeners.get(channel)??[]),fn]);return ipcRenderer;},
  once:(channel:string,fn:Function)=>{const w=(...a:any[])=>{ipcRenderer.removeListener(channel,w);fn(...a);};return ipcRenderer.on(channel,w);},
  removeListener:(channel:string,fn:Function)=>{busListeners.set(channel,(busListeners.get(channel)??[]).filter(f=>f!==fn));return ipcRenderer;},
  removeAllListeners:(channel?:string)=>{if(channel)busListeners.delete(channel);else busListeners.clear();return ipcRenderer;},
  send:()=>{},sendSync:()=>undefined
};
const electron={
  ipcRenderer,
  shell:{openPath:async()=>desktopOnly().message,openExternal:async(u:string)=>{window.open(u,'_blank','noopener');},showItemInFolder:()=>{}},
  clipboard:{writeText:(t:string)=>{void navigator.clipboard?.writeText(t);},readText:()=>''},
  webUtils:{getPathForFile:()=>''}
};

// ── fetch: the page talks to WaveSpeed, KIE, OpenAI and others directly; the host makes those calls (no CORS) ──
const fetchNative=window.fetch.bind(window);
window.fetch=async(input:RequestInfo|URL,init?:RequestInit)=>{
  const req=new Request(input as any,init);const target=new URL(req.url,location.href);
  if(target.protocol==='file:')throw desktopOnly();
  if(target.origin===location.origin||['data:','blob:'].includes(target.protocol))return fetchNative(input as any,init);
  const headers:Record<string,string>={};req.headers.forEach((v,k)=>{headers[k]=v;});
  const body=['GET','HEAD'].includes(req.method)?undefined:await req.arrayBuffer();
  const r=await proxied(target.href,req.method,headers,body);
  // A result file on a CDN is not proxied: the page loads it directly (images and videos need no CORS).
  if(r.status===400){const t=await r.clone().text();if(t.includes('reach only their AI APIs'))return fetchNative(input as any,init);}
  let passed:Record<string,string>={};try{passed=JSON.parse(decodeURIComponent(r.headers.get('x-proxy-headers')||'%7B%7D'));}catch{}
  const response=new Response([101,204,205,304].includes(r.status)?null:r.body,{status:r.status,statusText:r.statusText,headers:{...passed,'content-type':r.headers.get('content-type')||'application/octet-stream'}});
  try{Object.defineProperty(response,'url',{value:decodeURIComponent(r.headers.get('x-proxy-url')||'')||target.href});}catch{}
  return response;
};

// ── window.require, as Electron's nodeIntegration gave it ──
const MODULES:Record<string,any>={
  fs,'fs/promises':fsPromises,path:pathMod,os,process:processObj,url,buffer:{Buffer},child_process:childProcess,crypto:cryptoMod,
  http:makeHttp(),https:makeHttp(),electron,'ffmpeg-static':'',
  'heic-convert':async({buffer,format,quality}:{buffer:any;format?:string;quality?:number})=>callAsync('/call/heic',{buffer:enc(Buffer.from(buffer)),format,quality}),
  'tz-lookup':(lat:number,lon:number)=>callSync('/call/tz',{lat,lon}),
  events:{EventEmitter:Emitter},util:{promisify:(f:Function)=>(...a:any[])=>new Promise((res,rej)=>f(...a,(e:any,v:any)=>e?rej(e):res(v)))}
};
(window as any).require=(name:string)=>{const key=name.replace(/^node:/,'');if(key in MODULES)return MODULES[key];throw new Error(`Module not available in the web version: ${name}`);};
(window as any).holeaiTools={web:true,env:ENV};
if(ENV.mainError)console.warn('Hole AI main process loaded with an error:',ENV.mainError);
