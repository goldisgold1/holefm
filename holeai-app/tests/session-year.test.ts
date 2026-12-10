// The HoleAI login itself stays signed in (Vincent 2026-11-09: "hole.fm signin keep expiring everywhere and im annoyed").
// app.ts is pinned and still creates a 24 h login; the unpinned sign-in layer extends it on the first status check.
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

const DAY=86_400_000,YEAR_S=365*86400;
const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const boot=async():Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store);return {app,store,close:async()=>{await app.close();}} as any;};

test('a HoleAI login lasts a year from the first status check, and signing out still signs out',async()=>{
  const workspaces=new Map<string,Workspace>([['main',await boot()]]),registry=new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-year-')));
  for(const ws of workspaces.values())await ws.app.ready();
  const store=workspaces.get('main')!.store;
  const server=createServer(frontHandler({workspaces,registry,boot}));await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));
  const port=(server.address() as any).port;
  const call=(method:string,path:string,o:{cookie?:string;headers?:Record<string,string>;body?:unknown}={})=>new Promise<{status:number;cookies:string[];body:string}>((ok,fail)=>{
    const payload=o.body===undefined?undefined:JSON.stringify(o.body);
    const r=httpRequest({host:'127.0.0.1',port,method,path,headers:{host:`127.0.0.1:${port}`,...(o.cookie?{cookie:o.cookie}:{}),...(payload?{'content-type':'application/json'}:{}),...o.headers}},res=>{let b='';res.on('data',c=>b+=c);res.on('end',()=>ok({status:res.statusCode!,cookies:([] as string[]).concat(res.headers['set-cookie']??[]),body:b}));});
    r.on('error',fail);if(payload)r.write(payload);r.end();});
  const age=(cs:string[])=>Number((cs.find(c=>c.startsWith('holeai_session='))??'').match(/Max-Age=(\d+)/i)?.[1]??0);
  try{
    const setup=await call('POST','/api/auth/setup',{body:{password:'owner-password-123'}});assert.equal(setup.status,200);
    const raw=setup.cookies.find(c=>c.startsWith('holeai_session='))!,hole=raw.split(';')[0]!,key=digest(hole.split('=')[1]!),csrf=JSON.parse(setup.body).csrf;
    assert.ok(/Max-Age=86400/i.test(raw),'the pinned login still starts at 24 h');
    const s1=await call('GET','/api/auth/status',{cookie:hole});
    assert.equal(JSON.parse(s1.body).authenticated,true);
    assert.equal(age(s1.cookies),YEAR_S,'the browser keeps the login for a year');
    assert.ok(/HttpOnly/i.test(s1.cookies.join(';'))&&/SameSite=Strict/i.test(s1.cookies.join(';')),'same cookie protections');
    assert.ok(store.get<{expires:number}>('session',key)!.expires>Date.now()+364*DAY,'the login record lasts a year');
    const s2=await call('GET','/api/auth/status',{cookie:hole,headers:{'x-forwarded-proto':'https'}});
    assert.ok(/Secure/i.test(s2.cookies.join(';')),'Secure behind the proxy');
    const home=await call('GET','/',{cookie:hole});assert.equal(age(home.cookies),YEAR_S,'opening the app refreshes it too');
    const none=await call('GET','/api/auth/status');assert.equal(none.cookies.filter(c=>c.startsWith('holeai_session=')).length,0,'no login, no cookie');
    const fake=await call('GET','/api/auth/status',{cookie:'holeai_session=deadbeef'});
    assert.equal(age(fake.cookies),0,'a made-up token gets nothing');assert.equal(JSON.parse(fake.body).authenticated,false);
    const s=store.get<any>('session',key)!;
    store.put('session',key,{...s,expires:Date.now()-DAY});
    const back=await call('GET','/api/auth/status',{cookie:hole});assert.equal(JSON.parse(back.body).authenticated,true,'lapsed yesterday: brought back');
    store.put('session',key,{...s,expires:Date.now()-31*DAY});
    const old=await call('GET','/api/auth/status',{cookie:hole});assert.equal(JSON.parse(old.body).authenticated,false,'over 30 days: sign in again');assert.equal(age(old.cookies),0);
    store.put('session',key,{...s,expires:Date.now()+DAY});
    assert.equal((await call('POST','/api/auth/logout',{cookie:hole,headers:{'x-holeai-csrf':csrf},body:{}})).status,200);
    const after=await call('GET','/api/auth/status',{cookie:hole});
    assert.equal(JSON.parse(after.body).authenticated,false,'signed out stays signed out');assert.equal(age(after.cookies),0);
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
