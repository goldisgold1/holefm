// Marketing signs in with the HoleAI login (owner 2026-10-13): HoleAI hands a one-time code to the Marketing domain, Caddy asks
// /__holeai/check on every request; signing out of HoleAI signs Marketing out; no Marketing mode, no entry.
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

const MKT='dashboard.holeacquisition.com';
const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store);return {app,store,close:async()=>{await app.close();}};};

test('Marketing: one HoleAI login opens it; the code works once; HoleAI sign-out closes it; no Marketing mode, no entry',async()=>{
  const workspaces=new Map<string,Workspace>([['main',await boot()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-mkt-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const port=(server.address() as any).port;
  const call=(method:string,path:string,o:{host?:string;cookie?:string;headers?:Record<string,string>;body?:unknown}={})=>new Promise<{status:number;location?:string;cookies:string[];body:string}>((ok,fail)=>{
    const payload=o.body===undefined?undefined:JSON.stringify(o.body);
    const r=httpRequest({host:'127.0.0.1',port,method,path,headers:{host:o.host??`127.0.0.1:${port}`,...(o.cookie?{cookie:o.cookie}:{}),...(payload?{'content-type':'application/json'}:{}),...o.headers}},res=>{let b='';res.on('data',c=>b+=c);res.on('end',()=>ok({status:res.statusCode!,location:res.headers.location,cookies:[res.headers['set-cookie']??[]].flat(),body:b}));});
    r.on('error',fail);if(payload)r.write(payload);r.end();});
  const cookieFrom=(cs:string[],name:string)=>cs.map(c=>c.split(';')[0]).find(c=>c.startsWith(name+'='));
  try{
    assert.equal((await call('GET','/api/auth/marketing')).location,'/','not signed in: the HoleAI sign-in');
    const setup=await call('POST','/api/auth/setup',{body:{password:'owner-password-123'}});assert.equal(setup.status,200);
    const hole=cookieFrom(setup.cookies,'holeai_session')!,csrf=JSON.parse(setup.body).csrf;
    const hop=await call('GET','/api/auth/marketing',{cookie:hole});assert.equal(hop.status,302);
    const next=new URL(hop.location!);assert.equal(next.host,MKT);assert.equal(next.pathname,'/__holeai/enter');
    assert.equal((await call('GET',next.pathname+next.search,{host:'ai.holeacquisition.com'})).status,404,'only on the Marketing domain');
    const enter=await call('GET',next.pathname+next.search,{host:MKT});assert.equal(enter.status,302);assert.equal(enter.location,'/');
    const mkt=cookieFrom(enter.cookies,'holeai_mkt')!;assert.ok(mkt);assert.match(enter.cookies.join(';'),/HttpOnly/);
    assert.equal((await call('GET',next.pathname+next.search,{host:MKT})).location,'https://ai.holeacquisition.com/api/auth/marketing','a code works once');
    assert.equal((await call('GET','/__holeai/check',{host:MKT,cookie:mkt})).status,204,'signed in: Marketing opens');
    const anon=await call('GET','/__holeai/check',{host:MKT,headers:{'sec-fetch-mode':'navigate'}});assert.equal(anon.status,302);assert.equal(anon.location,'https://ai.holeacquisition.com/api/auth/marketing');
    assert.equal((await call('GET','/__holeai/check',{host:MKT,headers:{'x-forwarded-uri':'/api/state'}})).status,401,'a data call gets 401, not a redirect');
    // Signing out of HoleAI signs Marketing out.
    assert.equal((await call('POST','/api/auth/logout',{cookie:hole,headers:{'x-holeai-csrf':csrf},body:{}})).status,200);
    assert.notEqual((await call('GET','/__holeai/check',{host:MKT,cookie:mkt})).status,204);
    // A member without the Marketing mode gets no code.
    createMember(workspaces.get('main')!.store,{username:'cara',name:'Cara',password:'cara-password-123',title:'chatter'});
    const login=await call('POST','/api/auth/login',{body:{username:'cara',password:'cara-password-123'}});assert.equal(login.status,200);
    const cara=cookieFrom(login.cookies,'holeai_session')!;
    assert.equal((await call('GET','/api/auth/marketing',{cookie:cara})).status,403);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
