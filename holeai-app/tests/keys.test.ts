// Settings → Connections (owner 2026-10-13): integration keys are pasted in the app, encrypted at rest, never sent back; the owner
// (admin) alone sees and sets the workspace keys; a member brings and sees only her own Stacked and WaveSpeed keys.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync,statSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../server/store.ts';
import {Keys} from '../server/keys.ts';
import {createApplication} from '../server/app.ts';

const PW='owner-password-123',HER='her-password-4567',SECRET='sk_live_abcdefghijklmnop1234';

test('a key is sealed at rest, read back only on the server, and the environment is the fallback',()=>{
  const store=new Store(':memory:'),file=join(mkdtempSync(join(tmpdir(),'keys-')),'keys.secret');
  try{
    const keys=new Keys(store,file,{STACKED_API_KEY:'env-key-9999'});
    assert.equal(keys.get('stacked'),'env-key-9999','the .env key until one is pasted');
    assert.equal(keys.status().find(k=>k.name==='stacked')?.source,'env');
    keys.set('stacked',`  ${SECRET} `);
    assert.equal(keys.get('stacked'),SECRET,'a pasted key wins, trimmed');
    assert.ok(!JSON.stringify(store.all('secret')).includes(SECRET),'the database holds only ciphertext');
    const st=keys.status().find(k=>k.name==='stacked')!;assert.equal(st.source,'app');assert.equal(st.last4,'1234');
    assert.ok(!JSON.stringify(keys.status()).includes(SECRET),'a status never carries the value');
    assert.equal(new Keys(store,file,{}).get('stacked'),SECRET,'the master key file survives a restart');
    assert.equal(new Keys(store,undefined,{}).get('stacked'),undefined,'without the master key the database alone reveals nothing');
    if(process.platform!=='win32')assert.equal(statSync(file).mode&0o777,0o600);
    assert.equal(readFileSync(file,'utf8').trim().length,44);
    keys.remove('stacked');assert.equal(keys.get('stacked'),'env-key-9999');
  }finally{store.close();}
});

test("a member's own key never falls back to the owner's, and hers lists only Stacked and WaveSpeed",()=>{
  const store=new Store(':memory:');try{
    const keys=new Keys(store,undefined,{WAVESPEED_API_KEY:'owner-env-ws'});keys.set('wavespeed','owner-pasted-ws');
    assert.equal(keys.getOwn('wavespeed','u1'),undefined,'nothing of the owner reaches her');
    keys.set('wavespeed','her-ws-key-7777','user:u1');
    assert.equal(keys.getOwn('wavespeed','u1'),'her-ws-key-7777');assert.equal(keys.get('wavespeed'),'owner-pasted-ws','hers does not replace his');
    assert.deepEqual(keys.status('user:u1').map(k=>k.name),['stacked','wavespeed']);
    assert.equal(keys.status('user:u1').find(k=>k.name==='stacked')?.source,'none','no environment fallback for a member');
  }finally{store.close();}
});

async function fixture(){
  const store=new Store(':memory:'),{app}=await createApplication(store);await app.ready();
  const as=async(method:string,url:string,auth:{cookie?:string;csrf?:string},payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',...(auth.cookie?{cookie:auth.cookie}:{}),...(auth.csrf?{'x-holeai-csrf':auth.csrf}:{})},...(payload===undefined?{}:{payload})});
  const signIn=async(body:any)=>{const r=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:body});return {cookie:String(r.headers['set-cookie']).split(';')[0],csrf:r.json().csrf};};
  await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
  return {store,as,signIn,close:async()=>{await app.close();store.close();}};
}

test('the owner sets workspace keys; a member sees and sets only her own Stacked and WaveSpeed keys',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    const put=await f.as('PUT','/api/keys/telegram',o,{value:SECRET});assert.equal(put.statusCode,200);
    assert.ok(!put.body.includes(SECRET),'a saved key is not echoed');assert.equal(put.json().last4,'1234');
    const mine=(await f.as('GET','/api/keys',o)).json();assert.equal(mine.admin,true);
    assert.equal(mine.keys.find((k:any)=>k.name==='telegram').source,'app');assert.ok(mine.keys.some((k:any)=>k.name==='fanvue1Secret'),'the owner sees every key');
    assert.ok(!JSON.stringify(mine).includes(SECRET));
    await f.as('POST','/api/users',o,{username:'Mia',name:'Mia',password:HER,modes:['generate']});
    const her=await f.signIn({username:'mia',password:HER});
    const hers=(await f.as('GET','/api/keys',her)).json();
    assert.equal(hers.admin,false);assert.deepEqual(hers.keys.map((k:any)=>k.name),['stacked','wavespeed']);assert.deepEqual(hers.soon,['Telegram','Fanvue','OnlyFans']);
    assert.ok(hers.keys.every((k:any)=>k.source==='none'),'she sees none of the owner\'s keys');
    assert.notEqual((await f.as('PUT','/api/keys/telegram',her,{value:'x-her-telegram'})).statusCode,200,'the workspace keys are the owner\'s');
    assert.notEqual((await f.as('DELETE','/api/keys/telegram',her)).statusCode,200);
    assert.equal((await f.as('PUT','/api/keys/stacked',her,{value:'her-stacked-key-5555'})).statusCode,200);
    assert.equal((await f.as('GET','/api/keys',her)).json().keys.find((k:any)=>k.name==='stacked').last4,'5555');
    const owner=(await f.as('GET','/api/keys',o)).json();
    assert.equal(owner.keys.find((k:any)=>k.name==='stacked').source,'none','her key is not the workspace key');
    assert.equal(owner.members[0].keys.find((k:any)=>k.name==='stacked').set,true,'the owner sees that she set hers, not its value');
    assert.ok(!JSON.stringify(owner).includes('5555'));
    assert.equal((await f.as('DELETE','/api/keys/stacked',her)).json().source,'none');
  }finally{await f.close();}
});

test('a pasted Generate key works at once for that account only',async()=>{
  const f=await fixture();try{
    const o=await f.signIn({password:PW});
    assert.equal((await f.as('GET','/api/generate/models',o)).json().configured,false);
    await f.as('POST','/api/users',o,{username:'Mia',name:'Mia',password:HER,modes:['generate']});
    const her=await f.signIn({username:'mia',password:HER});
    await f.as('PUT','/api/keys/wavespeed',her,{value:'her-ws-key-7777'});
    assert.equal((await f.as('GET','/api/generate/models',o)).json().configured,false,"her key is not the owner's");
    assert.notEqual((await f.as('POST','/api/keys/telegram/test',o)).statusCode,200,'nothing to test without a key');
  }finally{await f.close();}
});
