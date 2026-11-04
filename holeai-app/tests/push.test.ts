// Phone notifications (owner 2026-10-12): a phone subscribes, a team alert is pushed to it with no chat text, and a subscription
// the push service no longer knows (410) is removed.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {alertMessage} from '../server/push.ts';

const PW='owner-password-123';
test('a subscribed phone gets team alerts (kind and fan name only); a gone subscription is dropped',async()=>{
  const sent:{endpoint:string;payload:any}[]=[];let gone=false;
  const pushSend=async(sub:{endpoint:string},payload:string)=>{if(gone)throw Object.assign(new Error('gone'),{statusCode:410});sent.push({endpoint:sub.endpoint,payload:JSON.parse(payload)});};
  const store=new Store(':memory:'),{app,engine}=await createApplication(store,{pushSend});await app.ready();
  try{
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const h={host:'127.0.0.1',cookie:String(login.headers['set-cookie']).split(';')[0],'x-holeai-csrf':login.json().csrf};
    const key=(await app.inject({method:'GET',url:'/api/push/key',headers:h})).json();assert.match(key.publicKey,/^[A-Za-z0-9_-]{80,}$/);
    const sub={endpoint:'https://web.push.apple.com/abc123',keys:{p256dh:'BPk-key',auth:'auth-secret'}};
    assert.equal((await app.inject({method:'POST',url:'/api/push/subscribe',headers:h,payload:{subscription:sub,device:'iPhone'}})).statusCode,200);
    assert.equal((await app.inject({method:'POST',url:'/api/push/test',headers:h})).json().sent,1);
    engine.onNotify!({type:'whale',fan:'Casey',conversationId:'c1'});await new Promise(r=>setTimeout(r,20));
    const alert=sent.at(-1)!.payload;assert.equal(alert.title,'A whale is waiting');assert.equal(alert.body,'Casey · open the chat');assert.equal(alert.tag,'conv-c1');
    assert.deepEqual(alertMessage({type:'complaint',fan:'Mo'}).title,'A fan is unhappy');
    gone=true;await app.inject({method:'POST',url:'/api/push/test',headers:h});
    assert.deepEqual((await app.inject({method:'GET',url:'/api/push/devices',headers:h})).json(),[],'a 410 subscription is removed');
  }finally{await app.close();store.close();}
});

// Marketing reminders (owner 2026-10-14): the Marketing dashboard on the same server posts to 127.0.0.1 with the shared
// token; owners get them per their 'marketing' setting; a call through the public proxy or with a wrong token is refused.
test('marketing reminders reach owners only from a local caller with the shared token',async()=>{
  const sent:any[]=[],TOKEN='m'.repeat(40),prev=process.env.MARKETING_PUSH_TOKEN;process.env.MARKETING_PUSH_TOKEN=TOKEN;
  const pushSend=async(_s:{endpoint:string},payload:string)=>{sent.push(JSON.parse(payload));};
  const store=new Store(':memory:'),{app}=await createApplication(store,{pushSend,publicHost:'ai.example.test'});await app.ready();
  try{
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const h={host:'127.0.0.1',cookie:String(login.headers['set-cookie']).split(';')[0],'x-holeai-csrf':login.json().csrf};
    await app.inject({method:'POST',url:'/api/push/subscribe',headers:h,payload:{subscription:{endpoint:'https://web.push.apple.com/m1',keys:{p256dh:'k',auth:'a'}}}});
    const msg={title:'Fill 2 stats for @scarlett',body:'#1 organic US',url:'https://dashboard.holeacquisition.com/',tag:'fill-camp_0007'};
    const call=(headers:Record<string,string>,payload:any=msg)=>app.inject({method:'POST',url:'/api/internal/marketing-push',headers,payload});
    assert.equal((await call({host:'127.0.0.1','x-internal-token':'wrong'.padEnd(40,'x')})).statusCode,403,'wrong token');
    assert.equal((await call({host:'ai.example.test','x-internal-token':TOKEN})).statusCode,401,'through the public proxy it needs a session');
    const ok=await call({host:'127.0.0.1','x-internal-token':TOKEN});assert.equal(ok.statusCode,200);assert.equal(ok.json().sent,1);
    assert.equal(sent.at(-1).title,'Fill 2 stats for @scarlett');assert.equal(sent.at(-1).url,'https://dashboard.holeacquisition.com/');
    await app.inject({method:'PUT',url:'/api/push/prefs',headers:h,payload:{types:{marketing:false}}});
    assert.equal((await call({host:'127.0.0.1','x-internal-token':TOKEN})).json().sent,0,'turned off in the phone settings');
    assert.equal((await call({host:'127.0.0.1','x-internal-token':TOKEN},{...msg,url:'https://evil.example/'})).statusCode,400,'links stay on hole.fm');
  }finally{await app.close();store.close();if(prev===undefined)delete process.env.MARKETING_PUSH_TOKEN;else process.env.MARKETING_PUSH_TOKEN=prev;}
});

// Marketing Polaris stats (owner 2026-10-14): same local-only, shared-token guard as the reminders.
test('marketing stats are local-only and need the shared token',async()=>{
  const TOKEN='s'.repeat(40),prev=process.env.MARKETING_PUSH_TOKEN;process.env.MARKETING_PUSH_TOKEN=TOKEN;
  const store=new Store(':memory:'),{app}=await createApplication(store,{publicHost:'ai.example.test'});await app.ready();
  try{
    const url='/api/internal/marketing-stats?creator=st_user_x&start=2026-10-01T00:00:00Z&end=2026-10-14T00:00:00Z';
    assert.equal((await app.inject({method:'GET',url,headers:{host:'127.0.0.1','x-internal-token':'x'.repeat(40)}})).statusCode,403,'wrong token');
    assert.equal((await app.inject({method:'GET',url,headers:{host:'ai.example.test','x-internal-token':TOKEN}})).statusCode,401,'through the public proxy it needs a session');
    assert.equal((await app.inject({method:'GET',url:'/api/internal/marketing-stats?creator=x&start=bad&end=bad',headers:{host:'127.0.0.1','x-internal-token':TOKEN}})).statusCode,400,'bad window');
  }finally{await app.close();store.close();if(prev===undefined)delete process.env.MARKETING_PUSH_TOKEN;else process.env.MARKETING_PUSH_TOKEN=prev;}
});
