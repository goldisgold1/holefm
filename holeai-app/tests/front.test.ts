// Creator accounts (owner 2026-10-13): every creator account is its own private workspace behind the same address and sign-in page.
// The owner creates one; the creator signs in to his own empty workspace and can never reach the owner's.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {frontHandler,TenantRegistry,type Workspace} from '../server/front.ts';

const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store);return {app,store,close:async()=>{await app.close();}};};

test('a creator account is its own workspace: he signs in to it and never reaches the owner\'s',async()=>{
  const workspaces=new Map<string,Workspace>([['main',await boot()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-tenants-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const base=`http://127.0.0.1:${(server.address() as any).port}`;
  const jar=()=>{let c:Record<string,string>={};return {get:()=>Object.entries(c).map(([k,v])=>`${k}=${v}`).join('; '),take:(r:Response)=>{for(const h of r.headers.getSetCookie()){const [kv]=h.split(';');const [k,v]=kv.split('=');if(v)c[k]=v;else delete c[k];}}};};
  const call=async(j:ReturnType<typeof jar>,method:string,path:string,body?:unknown,csrf?:string)=>{const r=await fetch(base+path,{method,headers:{'content-type':'application/json',cookie:j.get(),...(csrf?{'x-holeai-csrf':csrf}:{})},...(body===undefined?{}:{body:JSON.stringify(body)})});j.take(r);return r;};
  try{
    const owner=jar();
    assert.equal((await call(owner,'POST','/api/auth/setup',{password:'owner-password-123'})).status,200);
    const login=await call(owner,'POST','/api/auth/login',{password:'owner-password-123'});assert.equal(login.status,200);const csrf=(await login.json()).csrf;
    assert.deepEqual(await (await call(owner,'GET','/api/tenants')).json(),[]);
    assert.equal((await call(owner,'POST','/api/tenants',{username:'jake',name:'Jake',password:'jake-password-123'})).status,403,'a change needs the CSRF token');
    const made=await call(owner,'POST','/api/tenants',{username:'jake',name:'Jake',password:'jake-password-123'},csrf);assert.equal(made.status,200);
    assert.equal((await call(owner,'POST','/api/tenants',{username:'jake',name:'J2',password:'jake-password-123'},csrf)).status,400,'usernames are unique');
    // The owner's workspace has a page; Jake's is empty.
    workspaces.get('main')!.store.put('creator','c-scarlett',{id:'c-scarlett',name:'Scarlett Rose',platform:'Local',revision:1,config:{}},'c-scarlett');
    const jake=jar();
    const jl=await call(jake,'POST','/api/auth/login',{username:'Jake',password:'jake-password-123'});assert.equal(jl.status,200);
    const me=await (await call(jake,'GET','/api/me')).json();assert.equal(me.username,'jake');assert.equal(me.role,'owner','he is the owner of his own workspace');
    const his=await (await call(jake,'GET','/api/creators')).json();assert.ok(!JSON.stringify(his).includes('Scarlett'),'he never sees her pages');
    assert.equal((await call(jake,'GET','/api/tenants')).status,403,'he cannot manage creator accounts');
    const mine=await (await call(owner,'GET','/api/creators')).json();assert.ok(JSON.stringify(mine).includes('Scarlett'),'the owner still sees hers');
    assert.equal((await call(jake,'POST','/api/auth/login',{username:'jake',password:'wrong-password-000'})).status,401);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});

test('the HoleAI base: a new creator account starts from the owner\'s selling settings, never his persona; prompts stay the owner\'s',async()=>{
  const bootAs=async(id?:string):Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store,{tenant:!!id});return {app,store,close:async()=>{await app.close();}};};
  const workspaces=new Map<string,Workspace>([['main',await bootAs()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-tenants-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const mainStore=workspaces.get('main')!.store;
  mainStore.put('creator','c-s',{id:'c-s',name:'Scarlett Rose',platform:'Stacked',revision:1,config:{aggroMult:1.4,pacing:{rapportTurns:5,firstPpvFloor:7,hotTurns:3,coldThreshold:5},voiceExamples:['her private line'],creatorInfo:{age:'22'},bio:'private bio'}},'c-s');
  mainStore.put('conversation','v1',{id:'v1',creatorId:'c-s',platform:{kind:'stacked',linkedAt:1},fan:{name:'f'},state:{}},'c-s');
  const server=createServer(frontHandler({workspaces,registry,boot:id=>bootAs(id)}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const base=`http://127.0.0.1:${(server.address() as any).port}`;
  const call=async(cookie:string,method:string,path:string,body?:unknown,csrf?:string)=>fetch(base+path,{method,headers:{...(body===undefined?{}:{'content-type':'application/json'}),cookie,...(csrf?{'x-holeai-csrf':csrf}:{})},...(body===undefined?{}:{body:JSON.stringify(body)})});
  const cookieOf=(r:Response)=>r.headers.getSetCookie().map(h=>h.split(';')[0]).filter(kv=>kv.split('=')[1]).join('; ');
  try{
    const setup=await call('','POST','/api/auth/setup',{password:'owner-password-123'});const oc=cookieOf(setup),csrf=(await setup.json()).csrf;
    const made=await call(oc,'POST','/api/tenants',{username:'jake',name:'Jake',password:'jake-password-123'},csrf);assert.equal(made.status,200);const id=(await made.json()).id;
    const seeded=workspaces.get(id)!.store.get<any>('meta','base_config');
    assert.equal(seeded.aggroMult,1.4);assert.equal(seeded.pacing.rapportTurns,5);
    for(const k of ['voiceExamples','creatorInfo','bio','creatorName'])assert.equal(seeded[k],undefined,`${k} stays the owner's`);
    const jl=await call('','POST','/api/auth/login',{username:'jake',password:'jake-password-123'});const jc=cookieOf(jl),jcsrf=(await jl.json()).csrf;
    assert.equal((await call(jc,'GET','/api/prompts')).status,200,'he can read the prompts');
    assert.equal((await call(jc,'PUT','/api/prompts/writer.chat',{text:'changed'},jcsrf)).status,403,'he cannot change the owner\'s prompts');
    assert.equal((await call(jc,'DELETE','/api/prompts/writer.chat',undefined,jcsrf)).status,403);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
