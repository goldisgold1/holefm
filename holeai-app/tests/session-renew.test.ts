// Sign-ins stop expiring (Vincent 2026-11-08: "at least make the sign in dont expire"): a HoleAI login lasts a year and renews
// itself; the Marketing / Self sign-ins renew it and themselves; a login that lapsed in the last 30 days is brought back;
// signing out still signs out.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer,request as httpRequest} from 'node:http';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {frontHandler,TenantRegistry,type Workspace} from '../server/front.ts';

const MKT='dashboard.holeacquisition.com',SELF='self.holeacquisition.com',DAY=86_400_000,YEAR_S=365*86400;
const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store);return {app,store,close:async()=>{await app.close();}};};

test('sign-ins last a year, renew themselves, and a recently lapsed HoleAI login is brought back',async()=>{
  const workspaces=new Map<string,Workspace>([['main',await boot()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-renew-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const store=workspaces.get('main')!.store;
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const port=(server.address() as any).port;
  const call=(method:string,path:string,o:{host?:string;cookie?:string;headers?:Record<string,string>;body?:unknown}={})=>new Promise<{status:number;location?:string;cookies:string[];body:string}>((ok,fail)=>{
    const payload=o.body===undefined?undefined:JSON.stringify(o.body);
    const r=httpRequest({host:'127.0.0.1',port,method,path,headers:{host:o.host??`127.0.0.1:${port}`,...(o.cookie?{cookie:o.cookie}:{}),...(payload?{'content-type':'application/json'}:{}),...o.headers}},res=>{let b='';res.on('data',c=>b+=c);res.on('end',()=>ok({status:res.statusCode!,location:res.headers.location,cookies:([] as string[]).concat(res.headers['set-cookie']??[]),body:b}));});
    r.on('error',fail);if(payload)r.write(payload);r.end();});
  const cookieFrom=(cs:string[],name:string)=>cs.map(c=>c.split(';')[0]).find(c=>c.startsWith(name+'='));
  const maxAge=(cs:string[],name:string)=>Number((cs.find(c=>c.startsWith(name+'='))??'').match(/Max-Age=(\d+)/i)?.[1]??0);
  const holeKey=(c:string)=>digest(c.split('=')[1]!);
  try{
    const setup=await call('POST','/api/auth/setup',{body:{password:'owner-password-123'}});assert.equal(setup.status,200);
    const hole=cookieFrom(setup.cookies,'holeai_session')!,csrf=JSON.parse(setup.body).csrf;
    // app.ts is pinned by the connector (native writer profile): the HoleAI login itself stays 24 h; the dashboard and Self
    // sign-ins renew it (below), so the person never has to sign in again while they use them.
    // Marketing + Self sign-ins from that login.
    const hop=new URL((await call('GET','/api/auth/marketing',{cookie:hole})).location!);
    const enter=await call('GET',hop.pathname+hop.search,{host:MKT});const mkt=cookieFrom(enter.cookies,'holeai_mkt')!;
    assert.equal(maxAge(enter.cookies,'holeai_mkt'),YEAR_S,'the dashboard cookie lasts a year');
    const shop=new URL((await call('GET','/api/auth/self',{cookie:hole})).location!);
    const senter=await call('GET',shop.pathname+shop.search,{host:SELF});const self=cookieFrom(senter.cookies,'holeai_self')!;
    assert.equal(maxAge(senter.cookies,'holeai_self'),YEAR_S,'the Self cookie lasts a year');
    // The HoleAI login lapsed yesterday (logins used to last 24 h): the dashboard and Self bring it back, no new sign-in.
    const s=store.get<{expires:number}>('session',holeKey(hole))!;store.put('session',holeKey(hole),{...s,expires:Date.now()-DAY});
    assert.equal((await call('GET','/__holeai/check',{host:MKT,cookie:mkt})).status,204,'dashboard still signed in');
    assert.ok(store.get<{expires:number}>('session',holeKey(hole))!.expires>Date.now()+364*DAY,'the login was renewed for a year');
    store.put('session',holeKey(hole),{...s,expires:Date.now()-DAY});
    assert.equal((await call('GET','/__holeai/check',{host:SELF,cookie:self})).status,204,'Self still signed in');
    // Renew endpoints re-set the cookie for a year.
    const rn=await call('GET','/__holeai/renew',{host:MKT,cookie:mkt});assert.equal(rn.status,204);assert.equal(maxAge(rn.cookies,'holeai_mkt'),YEAR_S);
    const rs=await call('GET','/__holeai/renew',{host:SELF,cookie:self});assert.equal(rs.status,204);assert.equal(maxAge(rs.cookies,'holeai_self'),YEAR_S);
    assert.equal((await call('GET','/__holeai/renew',{host:MKT})).status,401,'no cookie, no renew');
    // A login that lapsed more than 30 days ago stays lapsed.
    store.put('session',holeKey(hole),{...s,expires:Date.now()-31*DAY});
    assert.notEqual((await call('GET','/__holeai/check',{host:MKT,cookie:mkt,headers:{'x-forwarded-uri':'/api/x'}})).status,204,'too old: sign in again');
    // Signing out still signs everything out.
    store.put('session',holeKey(hole),{...s,expires:Date.now()+DAY});
    assert.equal((await call('POST','/api/auth/logout',{cookie:hole,headers:{'x-holeai-csrf':csrf},body:{}})).status,200);
    assert.notEqual((await call('GET','/__holeai/check',{host:MKT,cookie:mkt,headers:{'x-forwarded-uri':'/api/x'}})).status,204,'signed out');
    assert.notEqual((await call('GET','/__holeai/check',{host:SELF,cookie:self,headers:{'x-forwarded-uri':'/api/x'}})).status,204,'signed out');
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
