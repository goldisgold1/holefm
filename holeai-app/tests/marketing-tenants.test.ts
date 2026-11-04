// Creator accounts get their own Marketing (owner 2026-10-14): the HoleAI login routes each workspace to its own Marketing
// instance (X-Holeai-Mkt-Upstream), and a workspace owner's Codex token opens that workspace's Marketing only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer,request as httpRequest} from 'node:http';
import {mkdtempSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {frontHandler,TenantRegistry,type Workspace} from '../server/front.ts';
import {createMember} from '../server/accounts.ts';

const MKT='dashboard.holeacquisition.com';
const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store,{tenant:true});return {app,store,close:async()=>{await app.close();}};};

test('Creator accounts: own Marketing instance, set-up message, Codex tokens scoped to the workspace',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'holeai-mkt-t-'));
  const mainStore=new Store(':memory:'),{app:mainApp}=await createApplication(mainStore);
  const workspaces=new Map<string,Workspace>([['main',{app:mainApp,store:mainStore,close:async()=>{await mainApp.close();}}]]),registry=new TenantRegistry(dir);
  await mainApp.ready();
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const port=(server.address() as any).port;
  const call=(method:string,path:string,o:{host?:string;cookie?:string;headers?:Record<string,string>;body?:unknown}={})=>new Promise<{status:number;location?:string;cookies:string[];body:string;headers:Record<string,any>}>((ok,fail)=>{
    const payload=o.body===undefined?undefined:JSON.stringify(o.body);
    const r=httpRequest({host:'127.0.0.1',port,method,path,headers:{host:o.host??`127.0.0.1:${port}`,...(o.cookie?{cookie:o.cookie}:{}),...(payload?{'content-type':'application/json'}:{}),...o.headers}},res=>{let b='';res.on('data',c=>b+=c);res.on('end',()=>ok({status:res.statusCode!,location:res.headers.location,cookies:[res.headers['set-cookie']??[]].flat(),body:b,headers:res.headers}));});
    r.on('error',fail);if(payload)r.write(payload);r.end();});
  const cookieFrom=(cs:string[],name:string)=>cs.map(c=>c.split(';')[0]).find(c=>c.startsWith(name+'='));
  const enterMarketing=async(cookie:string)=>{const hop=await call('GET','/api/auth/marketing',{cookie});if(hop.status!==302)return {hop};
    const next=new URL(hop.location!);const enter=await call('GET',next.pathname+next.search,{host:MKT});return {hop,mkt:cookieFrom(enter.cookies,'holeai_mkt')};};
  try{
    // The main owner, and the creator account they make.
    const setup=await call('POST','/api/auth/setup',{body:{password:'owner-password-123'}});const ownerCookie=cookieFrom(setup.cookies,'holeai_session')!,csrf=JSON.parse(setup.body).csrf;
    const made=await call('POST','/api/tenants',{cookie:ownerCookie,headers:{'x-holeai-csrf':csrf},body:{username:'leo',name:'Leo',password:'leo-password-1234'}});
    assert.equal(made.status,200,made.body);const tenant=JSON.parse(made.body).id;
    const login=await call('POST','/api/auth/login',{body:{username:'leo',password:'leo-password-1234'}});assert.equal(login.status,200);
    const leo=[cookieFrom(login.cookies,'holeai_session'),cookieFrom(login.cookies,'holeai_t')].join('; ');
    // No instance yet: a clear "being set up" page, no code.
    assert.equal((await call('GET','/api/auth/marketing',{cookie:leo})).status,503);
    // The provisioning job writes the instance; the creator now reaches his own Marketing, the owner hers.
    writeFileSync(join(dir,'marketing-instances.json'),JSON.stringify({[tenant]:'127.0.0.1:8771'}));
    await new Promise(r=>setTimeout(r,20));(registry as any).mkt.at=0;
    const {mkt:leoMkt}=await enterMarketing(leo);assert.ok(leoMkt,'creator gets a Marketing session');
    const chk=await call('GET','/__holeai/check',{host:MKT,cookie:leoMkt});assert.equal(chk.status,204);assert.equal(chk.headers['x-holeai-mkt-upstream'],'127.0.0.1:8771');
    const {mkt:ownMkt}=await enterMarketing(ownerCookie);
    assert.equal((await call('GET','/__holeai/check',{host:MKT,cookie:ownMkt})).headers['x-holeai-mkt-upstream'],'127.0.0.1:8765','the owner keeps the main instance');
    // Codex tokens: the creator makes one (page header required), it opens his instance only, it can be revoked.
    assert.equal((await call('POST','/__holeai/tokens',{host:MKT,cookie:leoMkt,body:{label:'Leo Codex'}})).status,403,'no page header: refused');
    const mk=await call('POST','/__holeai/tokens',{host:MKT,cookie:leoMkt,headers:{'x-hfm-request':'1'},body:{label:'Leo Codex'}});assert.equal(mk.status,200,mk.body);
    const {id,token}=JSON.parse(mk.body);assert.match(token,/^hfm_/);
    const list=JSON.parse((await call('GET','/__holeai/tokens',{host:MKT,cookie:leoMkt})).body).tokens;assert.equal(list.length,1);assert.ok(!('token' in list[0])&&!('hash' in list[0]),'never shown again');
    assert.equal(JSON.parse((await call('GET','/__holeai/tokens',{host:MKT,cookie:ownMkt})).body).tokens.length,0,'the owner does not see the creator’s tokens');
    const viaToken=await call('GET','/__holeai/check',{host:MKT,headers:{authorization:`Bearer ${token}`,'x-forwarded-uri':'/api/operating-state'}});
    assert.equal(viaToken.status,204);assert.equal(viaToken.headers['x-holeai-mkt-upstream'],'127.0.0.1:8771');
    assert.equal((await call('GET','/__holeai/check',{host:MKT,headers:{authorization:'Bearer hfm_notarealtokennotarealtoken123'}})).status,401);
    // Revoking a token closes it at once.
    const mk2=JSON.parse((await call('POST','/__holeai/tokens',{host:MKT,cookie:leoMkt,headers:{'x-hfm-request':'1'},body:{label:'old'}})).body);
    assert.equal((await call('GET','/__holeai/check',{host:MKT,headers:{authorization:`Bearer ${mk2.token}`}})).status,204);
    assert.equal((await call('DELETE',`/__holeai/tokens/${mk2.id}`,{host:MKT,cookie:leoMkt,headers:{'x-hfm-request':'1'}})).status,200);
    assert.equal((await call('GET','/__holeai/check',{host:MKT,headers:{authorization:`Bearer ${mk2.token}`}})).status,401,'revoked');
    // A member of the creator's workspace cannot manage tokens.
    createMember(workspaces.get(tenant)!.store,{username:'mia',name:'Mia',password:'mia-password-1234',title:'coo'});
    const ml=await call('POST','/api/auth/login',{body:{username:'mia',password:'mia-password-1234'}});
    const mia=[cookieFrom(ml.cookies,'holeai_session'),cookieFrom(ml.cookies,'holeai_t')].join('; ');
    const {mkt:miaMkt}=await enterMarketing(mia);assert.ok(miaMkt,'a COO with Marketing enters');
    assert.equal((await call('GET','/__holeai/check',{host:MKT,cookie:miaMkt})).headers['x-holeai-mkt-upstream'],'127.0.0.1:8771','members land on their own workspace’s Marketing');
    assert.equal((await call('GET','/__holeai/tokens',{host:MKT,cookie:miaMkt})).status,403);
    // Switching the creator account off cuts its Marketing and its tokens.
    assert.equal((await call('PATCH',`/api/tenants/${tenant}`,{cookie:ownerCookie,headers:{'x-holeai-csrf':csrf},body:{disabled:true}})).status,200);
    assert.equal((await call('GET','/__holeai/check',{host:MKT,headers:{authorization:`Bearer ${token}`}})).status,401);
    assert.notEqual((await call('GET','/__holeai/check',{host:MKT,cookie:leoMkt})).status,204);
    // Internal calls from a Marketing instance reach only a live workspace.
    assert.equal((await call('POST','/api/internal/marketing-push',{headers:{'x-holeai-tenant':'nope'},body:{}})).status,404);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
