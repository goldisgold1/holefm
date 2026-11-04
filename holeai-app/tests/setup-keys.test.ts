// Setup page keys (owner 2026-10-19): Marketing's Setup page saves keys through /api/internal/setup-keys, which answers only
// in process (SETUP_SECRET), as the named person, with Settings → Connections' rules. Values never come back.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {SETUP_SECRET} from '../server/setup-secret.ts';
import {users} from '../server/accounts.ts';

const PW='owner-password-123';
async function fixture(){
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
  const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
  const o={cookie:String(login.headers['set-cookie']).split(';')[0],csrf:login.json().csrf};
  const call=(method:'GET'|'PUT',userId:string,name?:string,value?:string,secret=SETUP_SECRET)=>app.inject({method,url:'/api/internal/setup-keys'+(name?'/'+name:''),
    headers:{host:'127.0.0.1','x-holeai-setup':secret,'x-holeai-user':userId,...(method==='PUT'?{'content-type':'application/json'}:{})},...(method==='PUT'?{payload:{value}}:{})});
  return {store,app,o,call,close:async()=>{await app.close();store.close();}};
}

test('the owner sets WaveSpeed, Stacked and the AI key; status shows only set and the last 4',async()=>{
  const f=await fixture();try{
    const owner=users(f.store).find(u=>u.role==='owner')!;
    let r=await f.call('GET',owner.id);assert.equal(r.statusCode,200);assert.equal(r.json().admin,true);
    assert.deepEqual(r.json().keys.map((k:any)=>k.name),['wavespeed','stacked','ai']);
    r=await f.call('PUT',owner.id,'wavespeed','ws-secret-value-9876');assert.equal(r.statusCode,200);assert.equal(r.json().last4,'9876');
    r=await f.call('PUT',owner.id,'ai','sk-test-ai-key-0000');assert.equal(r.statusCode,200);
    r=await f.call('GET',owner.id);const ks=r.json().keys;
    assert.equal(ks.find((k:any)=>k.name==='wavespeed').set,true);assert.equal(ks.find((k:any)=>k.name==='ai').set,true);
    assert.ok(!JSON.stringify(r.json()).includes('ws-secret-value')&&!JSON.stringify(r.json()).includes('sk-test-ai'),'values never come back');
    const p=await f.app.inject({method:'GET',url:'/api/provider',headers:{host:'127.0.0.1',cookie:f.o.cookie}});assert.equal(p.json().hasKey,true,'the AI key reached the writer settings');
  }finally{await f.close();}
});

test('without the in-process secret, for an unknown person, or an unknown key, nothing is saved',async()=>{
  const f=await fixture();try{
    const owner=users(f.store).find(u=>u.role==='owner')!;
    assert.equal((await f.call('GET',owner.id,undefined,undefined,'wrong'.padEnd(64,'0'))).statusCode,403);
    assert.equal((await f.call('PUT',owner.id,'wavespeed','ws-secret-value-9876','')).statusCode,403);
    assert.equal((await f.call('GET','no-such-user')).statusCode,403);
    assert.equal((await f.call('PUT',owner.id,'telegram','tg-token-value-1234')).statusCode,400);
    assert.equal((await f.call('PUT',owner.id,'wavespeed','short')).statusCode,400,'too short to be a key');
    // A signed-in browser session is not enough either: the route needs the secret.
    const r=await f.app.inject({method:'GET',url:'/api/internal/setup-keys',headers:{host:'127.0.0.1',cookie:f.o.cookie}});assert.equal(r.statusCode,403);
  }finally{await f.close();}
});

test('a member saves only her own WaveSpeed/Stacked key and cannot change the AI key',async()=>{
  const f=await fixture();try{
    const m=await f.app.inject({method:'POST',url:'/api/users',headers:{host:'127.0.0.1',cookie:f.o.cookie,'x-holeai-csrf':f.o.csrf},payload:{username:'mia',name:'Mia',password:'member-password-1234',modes:['chatting','marketing','generate']}});
    assert.equal(m.statusCode,200,m.body);const mia=users(f.store).find(u=>u.username==='mia')!;
    let r=await f.call('GET',mia.id);assert.equal(r.json().admin,false);assert.equal(r.json().keys.find((k:any)=>k.name==='ai').editable,false);
    assert.equal((await f.call('PUT',mia.id,'ai','sk-member-key-1111')).statusCode,403);
    assert.equal((await f.call('PUT',mia.id,'wavespeed','mia-wavespeed-5555')).statusCode,200);
    const owner=users(f.store).find(u=>u.role==='owner')!;
    r=await f.call('GET',owner.id);assert.equal(r.json().keys.find((k:any)=>k.name==='wavespeed').set,false,"her key is hers, not the workspace's");
  }finally{await f.close();}
});
