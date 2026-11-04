// Reviewed additive main-app startup. Missing/disabled configuration is inert.
// No HTTP route, grant, key, credential, service or configuration is created.
import fs from 'node:fs';
import {resolve,join,isAbsolute} from 'node:path';
import {createHash} from 'node:crypto';
import {AsyncLocalStorage} from 'node:async_hooks';
import {KernelAdmission,SupervisedAdmission,reviewedCodeCheck} from './production-node-admission.mjs';
import {configureMainStore,coordinatedStore} from './production-native-writers.mjs';
import {allowed,publicUser} from './accounts.ts';

export const SETTINGS='/etc/hole-mcp/native-owner-writers.json';
const requestScope=new AsyncLocalStorage(),states=new WeakMap();
const SHA=/^[a-f0-9]{64}$/,ID=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/;
const ROUTES=new Set(['/api/generate/compose','/api/generate/run','/api/generate/jobs/:id/retry']);
const EFFECTS=new Set(['generate.upload','generate.submit']);
const SOURCE_FILES=['server/index.ts','server/accounts.ts','server/app.ts','server/front.ts','server/keys.ts','server/store.ts','server/generate.ts','server/team.ts','server/scopes.ts','server/wavespeed.ts','server/lock_fd.py','server/native_admission.py','server/production-native-writers.mjs','server/production-node-admission.mjs','server/production-upload.mjs','server/production-writer-runtime.mjs','shared/generate-prompts.json','server/production-request-runtime.mjs'];
const digest=value=>createHash('sha256').update(value).digest('hex');
const canonical=value=>JSON.stringify(value,(_key,row)=>row&&typeof row==='object'&&!Array.isArray(row)?Object.fromEntries(Object.entries(row).sort(([a],[b])=>a.localeCompare(b))):row);
const fail=code=>{throw Error(code);};
function safeFile(path,maximum=2000000){
 if(typeof path!=='string'||!isAbsolute(path)||resolve(path)!==path||fs.realpathSync(path)!==path)fail('fixed_native_startup_file_required');
 for(let at=path;;at=resolve(at,'..')){if(fs.lstatSync(at).isSymbolicLink())fail('fixed_native_startup_file_required');if(resolve(at,'..')===at)break;}
 const stat=fs.lstatSync(path);if(!stat.isFile()||stat.nlink!==1||stat.size>maximum)fail('fixed_native_startup_file_required');return stat;
}
function settings(value){
 const keys=['enabled','nativeRoot','pythonExecutable','pythonSha256','nativeOwnerId','nativeSubject','mainStorePath','nativeCodeRoot','sourceProfileSha256'];
 if(!value||typeof value!=='object'||Object.keys(value).sort().join('|')!==keys.sort().join('|')||value.enabled!==true||!ID.test(value.nativeOwnerId)||value.nativeSubject!=='main.'+value.nativeOwnerId||!SHA.test(value.pythonSha256)||!SHA.test(value.sourceProfileSha256))fail('closed_native_owner_startup_required');
 for(const name of ['nativeRoot','pythonExecutable','mainStorePath','nativeCodeRoot'])if(typeof value[name]!=='string'||!isAbsolute(value[name])||resolve(value[name])!==value[name])fail('fixed_native_owner_startup_paths_required');
 return Object.freeze({...value});
}
export function readNativeSettings(){
 if(!fs.existsSync(SETTINGS))return null;
 const st=safeFile(SETTINGS,20000);if(process.platform==='linux'&&(st.uid!==0||(st.mode&0o022)))fail('reviewed_root_native_settings_required');
 const raw=fs.readFileSync(SETTINGS),value=JSON.parse(raw);
 if(value&&value.enabled===false&&Object.keys(value).length===1)return null;
 const config=settings(value);
 if(config.nativeRoot!=='/home/admin/reels-expert'||config.mainStorePath!=='/opt/holeai/data/workspace.sqlite'||config.nativeCodeRoot!=='/opt/holeai/app')fail('fixed_existing_main_native_layout_required');
 return {config,checkSettings:()=>{const current=safeFile(SETTINGS,20000);if(process.platform==='linux'&&(current.uid!==0||(current.mode&0o022)))fail('reviewed_root_native_settings_required');if(digest(fs.readFileSync(SETTINGS))!==digest(raw))fail('native_startup_settings_changed');}};
}
function sourceCheck(config,checkSettings){
 const path=join(config.nativeCodeRoot,'server/production-native-source-profile.json');safeFile(path);
 const raw=fs.readFileSync(path);if(digest(raw)!==config.sourceProfileSha256)fail('explicit_native_source_profile_required');
 const profile=JSON.parse(raw);
 if(Object.keys(profile).sort().join('|')!=='activation|schema|source_pins'||profile.schema!=='shared-writer-native.v3'||profile.activation!==false||!profile.source_pins||typeof profile.source_pins!=='object')fail('explicit_native_source_profile_required');
 if(Object.keys(profile.source_pins).sort().join('|')!==[...SOURCE_FILES].sort().join('|')||Object.values(profile.source_pins).some(value=>!SHA.test(value)))fail('complete_fixed_native_source_profile_required');
 const verify=reviewedCodeCheck(config.nativeCodeRoot,profile.source_pins);
 const check=()=>{checkSettings();safeFile(path);if(digest(fs.readFileSync(path))!==config.sourceProfileSha256)fail('native_source_profile_changed');verify();safeFile(config.pythonExecutable,512*1024*1024);if(digest(fs.readFileSync(config.pythonExecutable))!==config.pythonSha256)fail('reviewed_native_python_changed');};
 check();return {check,profileSha:config.sourceProfileSha256};
}
function bodyDigest(request){
 const raw=canonical(request.body??null);if(typeof raw!=='string'||Buffer.byteLength(raw)>2000000)fail('bounded_native_original_request_required');return digest(raw);
}
function currentProof(store,config,check,userId,effect){
 check();const context=requestScope.getStore();
 if(!context||context.active!==true||context.store!==store||!EFFECTS.has(effect)||context.request.method!=='POST'||context.request.user?.id!==userId||context.bodyDigest!==bodyDigest(context.request)||Date.now()-context.started>180000)fail('current_native_original_request_required');
 const req=context.request,path=String(req.url).split('?')[0];
 const user=store.get('user',userId);if(!user||user.id!==userId||user.disabled||user.removed||!allowed(publicUser(user),path,'POST'))fail('native_request_access_revoked');
 let binding,expires=null,transport;
 const bearer=/^Bearer (hd_[0-9a-f]{64})$/.exec(String(req.headers?.authorization??''))?.[1];
 if(bearer){
  binding=digest(bearer);transport='existing_native_device';const device=store.get('device_token',binding);
  if(!device||device.userId!==userId)fail('native_device_revoked');
 }else{
  const cookie=req.cookies?.holeai_session;if(typeof cookie!=='string'||cookie.length>8192)fail('current_native_session_required');
  binding=digest(cookie);transport='existing_native_session';const session=store.get('session',binding);
  if(!session||session.expires<=Date.now()||(session.userId??config.nativeOwnerId)!==userId||typeof session.csrf!=='string'||req.headers?.['x-holeai-csrf']!==session.csrf)fail('native_session_or_csrf_changed');
  expires=session.expires;
 }
 return digest(canonical({schema:'native-current-generate-request.v1',subject:'main.'+userId,transport,binding,expires,
  public_user:publicUser(user),method:req.method,path,body:context.bodyDigest,source:config.sourceProfileSha256,effect}));
}
export function createMainRuntime(Store,fixed,approved,{admission:provided}={}){
 if(fixed.main!==true)return {store:new Store(fixed.storePath),enabled:false};
 if(approved===null)return {store:new Store(fixed.storePath),enabled:false};
 const config=settings(approved.config),checkSettings=approved.checkSettings;
 if(typeof checkSettings!=='function'||fixed.storePath!==config.mainStorePath)fail('exact_main_native_store_binding_required');
 const {check}=sourceCheck(config,checkSettings);safeFile(fixed.storePath,512*1024*1024);
 const admission=provided??new KernelAdmission({nativeRoot:config.nativeRoot,pythonExecutable:config.pythonExecutable,sourceCheck:check,enabled:true,timeoutMs:12000});
 if(!(admission instanceof KernelAdmission)&&!(admission instanceof SupervisedAdmission))fail('actual_native_admission_required');
 let store;
 admission.withAdmissionSync(()=>{
  admission.assertHeld();check();store=new Store(fixed.storePath);
  try{configureMainStore(store,{tenant:'main',nativeOwnerId:config.nativeOwnerId,nativeSubject:config.nativeSubject,storePath:fixed.storePath,admission,
    effectProof:(user,effect)=>currentProof(store,config,check,user,effect)});}catch(error){store.close();throw error;}
 });
 states.set(store,{config,check,admission});return {store,enabled:true};
}
export function createBoundNativeStore(Store,fixed){
 if(fixed.main!==true)return new Store(fixed.storePath);
 return createMainRuntime(Store,fixed,readNativeSettings()).store;
}
export function attachNativeRequestRoutes(app,store,{tenant=false}={}){
 const state=states.get(store);if(tenant===true||state===undefined)return false;
 if(!coordinatedStore(store)||typeof app?.addHook!=='function')fail('actual_native_app_binding_required');
 app.addHook('onRoute',route=>{
  const methods=Array.isArray(route.method)?route.method:[route.method];
  if(!methods.includes('POST')||!ROUTES.has(route.url))return;
  if(typeof route.handler!=='function')fail('actual_native_generate_handler_required');
  const original=route.handler;
  route.handler=async function(request,reply){
   // Fastify executes this after the unchanged original auth/Origin/CSRF hook.
   // No request body/tenant/user chooses a Store or establishes req.user.
   const context={store,request,bodyDigest:bodyDigest(request),started:Date.now(),active:true};
   try{return await requestScope.run(context,()=>original.call(this,request,reply));}
   finally{context.active=false;}
  };
 });
 return true;
}
export function currentMainBinding(store){const state=states.get(store);if(!state)return null;state.check();return {enabled:coordinatedStore(store),nativeSubject:state.config.nativeSubject,sourceProfileSha256:state.config.sourceProfileSha256,admission:state.admission};}
