// Inactive local adapter. Fixed trusted roots only; no routes, secrets or I/O
// except an existing lock inode, exact code reads and a fixed Python helper.
import fs from 'node:fs';
import childProcess from 'node:child_process';
import {AsyncLocalStorage} from 'node:async_hooks';
import {createHash} from 'node:crypto';
import {dirname,resolve,join,isAbsolute} from 'node:path';
import {fileURLToPath} from 'node:url';

const schema='native-parent-admission.v1',lockName='.production-admission.lock';
const symbol=Symbol.for('hole.native.node.production.admission.v1');
const registry=globalThis[symbol]??= {scope:new AsyncLocalStorage(),roots:new Map()};
const SHA=/^[a-f0-9]{64}$/,LEASE=/^[A-Za-z0-9][A-Za-z0-9_.:-]{15,159}$/;
const digest=b=>createHash('sha256').update(b).digest('hex');
const fail=code=>{throw Error(code);};

function canonicalRoot(raw){
  if(typeof raw!=='string'||!isAbsolute(raw)||resolve(raw)!==raw||fs.realpathSync(raw)!==raw)fail('admission_root_not_canonical');
  const state=join(raw,'state'),s=fs.lstatSync(state);
  if(!s.isDirectory()||s.isSymbolicLink()||(process.platform==='linux'&&(s.mode&0o002)))fail('admission_state_directory_unsafe');
  return raw;
}
function identity(root,fd){
  canonicalRoot(root);
  const path=join(root,'state',lockName),s=fs.lstatSync(path,{bigint:true});
  if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1n||(s.mode&0o022n))fail('admission_lock_file_unsafe');
  if(fd!==undefined){const o=fs.fstatSync(fd,{bigint:true});if(o.dev!==s.dev||o.ino!==s.ino)fail('admission_lock_inode_changed');}
  return `${s.dev}:${s.ino}`;
}
function bounded(ms){if(!Number.isSafeInteger(ms)||ms<10||ms>30000)fail('admission_timeout_invalid');return ms;}
function stateFor(root){let s=registry.roots.get(root);if(!s){s={busy:false,queue:[]};registry.roots.set(root,s);}return s;}
function releaseSlot(state){const next=state.queue.shift();if(next){clearTimeout(next.timer);next.accept();}else state.busy=false;}
function slot(state,ms){
  if(!state.busy){state.busy=true;return Promise.resolve();}
  return new Promise((accept,reject)=>{const entry={accept,timer:setTimeout(()=>{const n=state.queue.indexOf(entry);if(n>=0)state.queue.splice(n,1);reject(Error('admission_busy'));},ms)};state.queue.push(entry);});
}
function syncCallback(fn){if(typeof fn!=='function'||fn.constructor?.name==='AsyncFunction')fail('admission_sync_callback_required');}
function syncValue(value){if(value&&typeof value.then==='function'){value.catch?.(()=>{});fail('admission_sync_callback_required');}return value;}
function current(root){
  const c=registry.scope.getStore();if(!c)return;
  if(!c.active)fail('admission_lease_closed');if(c.root!==root)fail('admission_cross_root_nesting');c.check();return c;
}
function fixedCheck(fn){if(typeof fn!=='function')fail('reviewed_admission_source_check_required');return ()=>{const value=fn();if(value&&typeof value.then==='function')fail('synchronous_source_check_required');};}
function closedReply(reply,phase,lease){
  if(!reply||Object.keys(reply).sort().join('|')!=='lease|phase|schema'||reply.schema!==schema||reply.phase!==phase||!LEASE.test(reply.lease)||lease!==undefined&&reply.lease!==lease)fail('parent_admission_reply_invalid');
  return reply.lease;
}

export class SupervisedAdmission {
  #rpc;#check;#enabled;
  constructor({nativeRoot,rpc,sourceCheck,enabled=false,timeoutMs=30000}){
    if(typeof enabled!=='boolean'||typeof rpc!=='function')fail('trusted_parent_admission_required');
    this.nativeRoot=canonicalRoot(nativeRoot);this.timeoutMs=bounded(timeoutMs);this.#rpc=rpc;this.#check=fixedCheck(sourceCheck);this.#enabled=enabled;
  }
  #enter(){
    if(!this.#enabled)fail('native_admission_disabled');this.#check();
    const lease=closedReply(this.#rpc({op:'admission_enter'}),'entered');
    return {root:this.nativeRoot,active:true,check:()=>{this.#check();closedReply(this.#rpc({op:'admission_check',lease}),'held',lease);},
      close:()=>closedReply(this.#rpc({op:'admission_leave',lease}),'left',lease)};
  }
  assertHeld(){if(!this.#enabled)fail('shared_native_admission_missing');this.#check();if(!current(this.nativeRoot))fail('shared_native_admission_missing');}
  async withAdmission(fn){
    if(typeof fn!=='function')fail('admission_callback_required');
    if(!this.#enabled)fail('native_admission_disabled');
    this.#check();
    if(current(this.nativeRoot))return await fn();
    const state=stateFor(this.nativeRoot);await slot(state,this.timeoutMs);let c;
    try{c=this.#enter();return await registry.scope.run(c,async()=>{c.check();return await fn();});}
    finally{try{if(c){c.active=false;c.close();}}finally{releaseSlot(state);}}
  }
  withAdmissionSync(fn){
    syncCallback(fn);if(!this.#enabled)fail('native_admission_disabled');
    this.#check();
    if(current(this.nativeRoot))return syncValue(fn());
    const state=stateFor(this.nativeRoot);if(state.busy)fail('admission_busy');state.busy=true;let c;
    try{c=this.#enter();return registry.scope.run(c,()=>{c.check();return syncValue(fn());});}
    finally{try{if(c){c.active=false;c.close();}}finally{releaseSlot(state);}}
  }
}

export class KernelAdmission {
  #check;#enabled;#python;#helper;
  constructor({nativeRoot,pythonExecutable,sourceCheck,enabled=false,timeoutMs=30000}){
    if(typeof enabled!=='boolean'||typeof pythonExecutable!=='string'||!isAbsolute(pythonExecutable))fail('trusted_linux_python_required');
    this.nativeRoot=canonicalRoot(nativeRoot);this.timeoutMs=bounded(timeoutMs);this.#check=fixedCheck(sourceCheck);this.#enabled=enabled;
    this.#python=fs.realpathSync(pythonExecutable);this.#helper=fileURLToPath(new URL('./lock_fd.py',import.meta.url));
  }
  #open(){
    if(!this.#enabled)fail('native_admission_disabled');if(process.platform!=='linux')fail('admission_requires_linux_flock');this.#check();
    const before=identity(this.nativeRoot),fd=fs.openSync(join(this.nativeRoot,'state',lockName),fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW??0));
    try{if(identity(this.nativeRoot,fd)!==before)fail('admission_lock_inode_changed');return {fd,before};}catch(e){fs.closeSync(fd);throw e;}
  }
  #args(){return ['-I','-B',this.#helper,this.nativeRoot,String(this.timeoutMs)];}
  #options(fd){return {stdio:['ignore','pipe','pipe',fd],windowsHide:true,env:{PATH:'/usr/bin:/bin'},timeout:this.timeoutMs+1500,maxBuffer:2048};}
  #ready(raw,status,opened){
    let reply;try{reply=JSON.parse(String(raw).trim());}catch{fail('admission_kernel_acquire_failed');}
    if(status!==0||Object.keys(reply).sort().join('|')!=='acquired|schema'||reply.schema!=='native-node-fd-admission.v1'||reply.acquired!==true)fail('admission_kernel_acquire_failed');
    this.#check();if(identity(this.nativeRoot,opened.fd)!==opened.before)fail('admission_lock_inode_changed');
    return {root:this.nativeRoot,active:true,check:()=>{this.#check();if(identity(this.nativeRoot,opened.fd)!==opened.before)fail('admission_lock_inode_changed');},close:()=>fs.closeSync(opened.fd)};
  }
  #syncLease(){const o=this.#open();try{const r=childProcess.spawnSync(this.#python,this.#args(),this.#options(o.fd));return this.#ready(r.stdout,r.status,o);}catch(e){fs.closeSync(o.fd);throw e;}}
  async #asyncLease(){
    const o=this.#open();
    try{const result=await new Promise((accept,reject)=>{
      const child=childProcess.spawn(this.#python,this.#args(),this.#options(o.fd));let stdout='',stderrBytes=0,done=false;
      const abort=()=>{if(!done){done=true;child.kill('SIGKILL');reject(Error('admission_kernel_acquire_failed'));}};
      const timer=setTimeout(abort,this.timeoutMs+1500);
      child.stdout.on('data',b=>{stdout+=String(b);if(stdout.length>2048)abort();});
      child.stderr.on('data',b=>{stderrBytes+=b.length;if(stderrBytes>2048)abort();});
      child.on('error',abort);child.on('close',code=>{clearTimeout(timer);if(!done){done=true;accept({stdout,status:code});}});
    });return this.#ready(result.stdout,result.status,o);}catch(e){fs.closeSync(o.fd);throw e;}
  }
  assertHeld(){if(!this.#enabled)fail('shared_native_admission_missing');this.#check();if(!current(this.nativeRoot))fail('shared_native_admission_missing');}
  async withAdmission(fn){
    if(typeof fn!=='function')fail('admission_callback_required');if(!this.#enabled)fail('native_admission_disabled');
    this.#check();
    if(current(this.nativeRoot))return await fn();
    const state=stateFor(this.nativeRoot);await slot(state,this.timeoutMs);let c;
    try{c=await this.#asyncLease();return await registry.scope.run(c,async()=>{c.check();return await fn();});}
    finally{try{if(c){c.active=false;c.close();}}finally{releaseSlot(state);}}
  }
  withAdmissionSync(fn){
    syncCallback(fn);if(!this.#enabled)fail('native_admission_disabled');
    this.#check();
    if(current(this.nativeRoot))return syncValue(fn());
    // A sync native writer must fail promptly instead of blocking this event
    // loop behind a local async holder which needs the loop to release.
    const state=stateFor(this.nativeRoot);if(state.busy)fail('admission_busy');state.busy=true;let c;
    try{c=this.#syncLease();return registry.scope.run(c,()=>{c.check();return syncValue(fn());});}
    finally{try{if(c){c.active=false;c.close();}}finally{releaseSlot(state);}}
  }
}

export function reviewedCodeCheck(root,pins){
  const base=resolve(root),entries=Object.entries(pins??{});
  if(!entries.length||entries.some(([p,h])=>isAbsolute(p)||p.split(/[\\/]/).includes('..')||!SHA.test(h)))fail('reviewed_node_source_pins_required');
  return ()=>{for(const [name,sha] of entries){const p=resolve(base,name),s=fs.lstatSync(p);if(fs.realpathSync(p)!==p||!s.isFile()||s.nlink!==1||digest(fs.readFileSync(p))!==sha)fail('native_node_source_changed');}};
}

export const createSupervisedAdmission=options=>new SupervisedAdmission(options);
export const createKernelAdmission=options=>new KernelAdmission(options);
