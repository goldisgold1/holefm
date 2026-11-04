// Self Transcendence signs in with the HoleAI login (owner 2026-10-15): HoleAI hands a one-time code to the Self domain, Caddy
// asks /__holeai/check on every request and passes on who the person is; signing out of HoleAI signs Self out; no Self mode, no entry.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer,request as httpRequest} from 'node:http';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {frontHandler,TenantRegistry,type Workspace} from '../server/front.ts';
import {createMember} from '../server/accounts.ts';

const SELF='self.holeacquisition.com',MKT='dashboard.holeacquisition.com';
const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store);return {app,store,close:async()=>{await app.close();}};};

test('Self: one HoleAI login opens it as that person; the code works once; HoleAI sign-out closes it; no Self mode, no entry',async()=>{
  const workspaces=new Map<string,Workspace>([['main',await boot()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-self-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const port=(server.address() as any).port;
  const call=(method:string,path:string,o:{host?:string;cookie?:string;headers?:Record<string,string>;body?:unknown}={})=>new Promise<{status:number;location?:string;cookies:string[];headers:Record<string,any>;body:string}>((ok,fail)=>{
    const payload=o.body===undefined?undefined:JSON.stringify(o.body);
    const r=httpRequest({host:'127.0.0.1',port,method,path,headers:{host:o.host??`127.0.0.1:${port}`,...(o.cookie?{cookie:o.cookie}:{}),...(payload?{'content-type':'application/json'}:{}),...o.headers}},res=>{let b='';res.on('data',c=>b+=c);res.on('end',()=>ok({status:res.statusCode!,location:res.headers.location,cookies:[res.headers['set-cookie']??[]].flat(),headers:res.headers,body:b}));});
    r.on('error',fail);if(payload)r.write(payload);r.end();});
  const cookieFrom=(cs:string[],name:string)=>cs.map(c=>c.split(';')[0]).find(c=>c.startsWith(name+'='));
  const enterSelf=async(cookie:string)=>{const hop=await call('GET','/api/auth/self',{cookie});assert.equal(hop.status,302);const next=new URL(hop.location!);
    assert.equal(next.host,SELF);const enter=await call('GET',next.pathname+next.search,{host:SELF});assert.equal(enter.location,'/');return {next,self:cookieFrom(enter.cookies,'holeai_self')!};};
  try{
    assert.equal((await call('GET','/api/auth/self')).location,'/','not signed in: the HoleAI sign-in');
    const setup=await call('POST','/api/auth/setup',{body:{password:'owner-password-123'}});assert.equal(setup.status,200);
    const hole=cookieFrom(setup.cookies,'holeai_session')!,csrf=JSON.parse(setup.body).csrf;
    const {next,self}=await enterSelf(hole);assert.ok(self);
    assert.equal((await call('GET',next.pathname+next.search,{host:SELF})).location,'https://ai.holeacquisition.com/api/auth/self','a code works once');
    const ok=await call('GET','/__holeai/check',{host:SELF,cookie:self});assert.equal(ok.status,204);
    assert.match(String(ok.headers['x-holeai-user']),/^main\.[A-Za-z0-9-]{8,64}$/);assert.equal(ok.headers['x-holeai-role'],'owner');
    assert.equal(ok.headers['x-holeai-workspace'],'main');assert.equal(decodeURIComponent(ok.headers['x-holeai-workspace-name']),'hole.fm');
    assert.equal(ok.headers['x-holeai-money'],'1');assert.match(String(ok.headers['x-holeai-modes']),/marketing/);
    assert.equal((await call('GET','/__holeai/check',{host:MKT,cookie:self})).status!==204,true,'a Self cookie does not open Marketing');
    const anon=await call('GET','/__holeai/check',{host:SELF,headers:{'sec-fetch-mode':'navigate'}});assert.equal(anon.location,'https://ai.holeacquisition.com/api/auth/self');
    assert.equal((await call('GET','/__holeai/check',{host:SELF,headers:{'x-forwarded-uri':'/api/rpc/app:bootstrap'}})).status,401,'a data call gets 401');
    // A member with the Self mode reaches it as themself; a chatter without it gets no code.
    createMember(workspaces.get('main')!.store,{username:'gf',name:'Partner',password:'partner-password-123',title:'coo'});
    const gfLogin=await call('POST','/api/auth/login',{body:{username:'gf',password:'partner-password-123'}});
    const gf=await enterSelf(cookieFrom(gfLogin.cookies,'holeai_session')!);
    const gfCheck=await call('GET','/__holeai/check',{host:SELF,cookie:gf.self});
    assert.equal(gfCheck.headers['x-holeai-role'],'member');assert.equal(gfCheck.headers['x-holeai-title'],'coo');assert.equal(gfCheck.headers['x-holeai-money'],'1');assert.equal(gfCheck.headers['x-holeai-username'],'gf');assert.notEqual(gfCheck.headers['x-holeai-user'],ok.headers['x-holeai-user'],'each person is their own account');
    createMember(workspaces.get('main')!.store,{username:'cara',name:'Cara',password:'cara-password-123',title:'chatter'});
    const cara=await call('POST','/api/auth/login',{body:{username:'cara',password:'cara-password-123'}});
    assert.equal((await call('GET','/api/auth/self',{cookie:cookieFrom(cara.cookies,'holeai_session')!})).status,403);
    // Signing out of HoleAI signs Self out.
    assert.equal((await call('POST','/api/auth/logout',{cookie:hole,headers:{'x-holeai-csrf':csrf},body:{}})).status,200);
    assert.notEqual((await call('GET','/__holeai/check',{host:SELF,cookie:self})).status,204);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
