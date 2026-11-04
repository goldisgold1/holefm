// Layer 3 (server/network.ts): anonymous numbers only, off unless the account's own owner shares them, pooled for the main owner
// only from 3+ sharing accounts.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {frontHandler,TenantRegistry,type Workspace} from '../server/front.ts';
import {MIN_ACCOUNTS,patternsOf,pool,SHARE_KEY} from '../server/network.ts';

/** A workspace with `fans` real chats, each with two PPVs he let go and one he bought (heated turns 3, unlocked in 10 min). */
function seed(store:Store,fans:number){
  for(let i=0;i<fans;i++){const at=1_790_000_000_000+i*1000;
    store.put('conversation',`c${i}`,{id:`c${i}`,creatorId:'cr',platform:{kind:'stacked',fanUserId:`f${i}`,linkedAt:1},fan:{name:`Private Name ${i}`,lists:[]},
      state:{offers:[{id:`o${i}a`,messageId:'m',source:'ladder',mediaIds:['secret-media'],price:20,status:'unpurchased',sessionId:'s',sentAt:at,heatedTurns:1},
        {id:`o${i}b`,messageId:'m',source:'ladder',mediaIds:[],price:40,status:'unlocked',sessionId:'s',sentAt:at,resolvedAt:at+10*60_000,heatedTurns:3},
        {id:`o${i}c`,messageId:'m',source:'ladder',mediaIds:[],price:30,status:'declined',sessionId:'s',sentAt:at,heatedTurns:0,deal:'negotiation'}]}},'cr');}
}

test('an account\'s numbers: counts only, and nothing while it is too small to share without singling anyone out',()=>{
  const small=new Store(':memory:');seed(small,2);assert.equal(patternsOf(small),undefined,'2 fans: nothing');
  const s=new Store(':memory:');seed(s,6);const p=patternsOf(s)!;
  assert.equal(p.fans,6);assert.equal(p.offers,18);
  assert.deepEqual(p.prices.find(x=>x.label==='$40–59'),{label:'$40–59',sent:6,bought:6});
  assert.deepEqual(p.timeToUnlock.find(x=>x.label==='5–30 min'),{label:'5–30 min',count:6});
  assert.ok(!/Private Name|secret-media|f\d|c\d/.test(JSON.stringify(p)),'no names, fans or media');
  assert.equal(pool([p,p]).offers,36,'pooled counts add up');
});

test('only a creator account\'s own owner shares; the pooled view needs 3 sharing accounts and the main owner',async()=>{
  const bootAs=async(id?:string):Promise<Workspace>=>{const store=new Store(':memory:'),{app}=await createApplication(store,{tenant:!!id});return {app,store,close:async()=>{await app.close();}};};
  const workspaces=new Map<string,Workspace>([['main',await bootAs()]]);
  for(const id of ['t1','t2','t3']){const ws=await bootAs(id);seed(ws.store,6);workspaces.set(id,ws);}
  for(const ws of workspaces.values())await ws.app.ready();
  const server=createServer(frontHandler({workspaces,registry:new TenantRegistry(mkdtempSync(join(tmpdir(),'holeai-net-'))),boot:id=>bootAs(id)}));
  await new Promise<void>(ok=>server.listen(0,'127.0.0.1',ok));const base=`http://127.0.0.1:${(server.address() as any).port}`;
  try{
    // The main workspace is the base itself: nothing to share.
    const setup=await fetch(base+'/api/auth/setup',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({password:'owner-password-123'})});
    const cookie=setup.headers.getSetCookie().map(h=>h.split(';')[0]).filter(kv=>kv.split('=')[1]).join('; '),csrf=(await setup.json()).csrf;
    const put=await fetch(base+'/api/network/share',{method:'PUT',headers:{'content-type':'application/json',cookie,'x-holeai-csrf':csrf},body:JSON.stringify({on:true})});assert.equal(put.status,400);
    const view=async()=>(await fetch(base+'/api/network/patterns',{headers:{cookie}})).json();
    let v=await view();assert.equal(v.ready,false);assert.equal(v.sharing,0);assert.equal(v.patterns,null);
    // Two accounts share: still closed (a single account could be worked out).
    workspaces.get('t1')!.store.put('meta',SHARE_KEY,{on:true,at:1});workspaces.get('t2')!.store.put('meta',SHARE_KEY,{on:true,at:1});
    v=await view();assert.equal(v.sharing,2);assert.equal(v.ready,false);
    workspaces.get('t3')!.store.put('meta',SHARE_KEY,{on:true,at:1});
    v=await view();assert.equal(v.ready,true);assert.equal(v.patterns.accounts,MIN_ACCOUNTS);assert.equal(v.patterns.offers,54);
    assert.equal((await fetch(base+'/api/network/patterns')).status,403,'signed out: no numbers');
  }finally{server.close();for(const ws of workspaces.values())await ws.close();}
});
