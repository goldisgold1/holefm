// Auto fans in the Playground (server/auto-qa.ts, owner 2026-10-12): a sim fan built from real fans' lines and the owner's test
// lines plays a chat through the same paths as the owner, to a checkpoint the owner takes over, or a rapport run to watch.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {DEFAULT_BRAIN} from '../server/pipeline.ts';
import {replayBrain} from '../server/brain.ts';
import {fanStyle,SIM_BUYS,SIM_META} from '../server/auto-qa.ts';
import {INITIAL_CONFIG,type Conversation,type Creator,type Job,type Media} from '../shared/types.ts';

async function fixture(fanLines:string[]){
  const sims:string[]=[];let k=0,w=0;
  const envelope=(output:unknown,raw=false)=>({provider:'fixture-provider',choices:[{finish_reason:'stop',message:{content:raw?output:JSON.stringify(output)}}],usage:{prompt_tokens:100,completion_tokens:20,cost:0.0001}});
  const transport=(async(_url:any,options:any)=>{
    const body=JSON.parse(options.body),name=body.response_format?.json_schema?.name;
    if(String(body.messages?.[0]?.content??'').startsWith('You play an adult man')){sims.push(body.messages[0].content);return Response.json(envelope(fanLines[k++%fanLines.length],true));}
    if(name==='creator_brain'){const data=JSON.parse(body.messages[1].content);return Response.json(envelope(replayBrain(data.history.map((m:any)=>({id:m.id,conversationId:'x',role:'fan',content:m.text,at:1,status:'received'})))));}
    if(name==='her_said')return Response.json(envelope({said:[]}));
    const sending=String(options.body).match(/You are sending: (.*?) \(describe only that\)/)?.[1];
    if(sending)return Response.json(envelope({bubbles:[`${['ok u earned this 😏','fine just for u 🙈','u wanted it…'][w++%3]} ${sending.replace(/\\"/g,'')}`]}));
    const n=w++,said=['haha stop ur sweet','omg wait really','lol ok i see u','mm i like that','no way haha','ur kinda cute ngl','hehe im blushing','u got me smiling rn','okay thats hot','damn u r bold','i love that energy','mmm keep going','u know what u doing','lowkey into it','fr tho','u r trouble arent u','omg ur too much','i felt that','ok wow','hmm tempting'],asks=['so what r u up to tonight?','where r u from?','what do u do for fun?','what r u wearing rn?','tell me more?','u always this sweet?','whats ur fav thing about me?','u got work tmr?','what music u into?','beach or mountains?','u a night owl?','coffee or energy drinks?','gym today?','fav food?','u got a dog?','what u watching lately?','tattoos?','early bird?','road trip or flight?','last thing that made u laugh?'];
    return Response.json(envelope({bubbles:[said[n%said.length],asks[n%asks.length]]}));
  }) as typeof fetch;
  const store=new Store(':memory:'),{app,engine,autoQa}=await createApplication(store,{transport});await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:any)=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});
  const owner:Creator={id:'auto-owner',name:'Alex',platform:'Local',revision:1,config:{...INITIAL_CONFIG,timezone:'UTC',humanChatters:false,vaultAutoSelect:true,replySpeed:'natural',texting:{busyMaxMinutes:0,secondThoughts:'off'} as any,pacing:{rapportTurns:2,firstPpvFloor:3,hotTurns:1,coldThreshold:6}}};
  store.put('creator',owner.id,owner,owner.id);store.put('scripts',owner.id,[],owner.id);store.put('catalog',owner.id,[],owner.id);
  await request('PUT','/api/provider',{key:'fixture-key-not-real',enabled:true,dailyLimit:2,totalLimit:5,brain:{...DEFAULT_BRAIN,enabled:true,providerOnly:['fixture-provider']}});
  // One clock in 5 s steps: the auto fan, then her side.
  const settle=async()=>{for(let i=0;i<6;i++)await new Promise(r=>setImmediate(r));};
  const until=async(id:string,done:(c:Conversation)=>boolean,max=400)=>{
    for(let i=0;i<max;i++){
      f_tick:{autoQa.tick();await settle();await engine.tick();await Promise.all([...engine.active.values()]);await engine.tick();}
      if(done(engine.conversation(id)))return;
      store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+5000);
    }
    throw new Error(`not done: ${JSON.stringify(engine.conversation(id).playground?.auto)}`);
  };
  return {store,engine,autoQa,request,owner,sims,until,close:async()=>{await app.close();store.close();}};
}

test('a bursty auto fan plays a rapport run: his burst gets one reply, and the run ends after its turns',async()=>{
  const f=await fixture(['omg\nim so bored','haha ya\nwbu']);try{
    const [conv]=f.autoQa.start(f.owner.id,'rapport',[{persona:'burst',until:'turns',turns:3}]);
    assert.equal(conv.playground?.auto?.status,'playing');assert.equal(conv.mode,'auto');
    await f.until(conv.id,c=>c.playground!.auto!.status!=='playing');
    const auto=f.engine.conversation(conv.id).playground!.auto!;
    assert.equal(auto.status,'done',String(auto.note));assert.equal(auto.sent,3);
    const fans=f.engine.messages(conv.id).filter(m=>m.role==='fan');
    assert.equal(fans.length,auto.posted,'every message of his came from the auto fan');assert.ok(fans.length>=5,'his bursts: 2 messages a turn');
    const replies=f.store.all<Job>('job').filter(j=>j.conversationId===conv.id&&j.kind==='reply'&&j.status==='sent');
    assert.equal(replies.length,3,'one reply of hers per turn of his, not per message');
  }finally{await f.close();}
});

test('the owner typing in the chat takes it over: the auto fan stops',async()=>{
  const f=await fixture(['ya good']);try{
    const [conv]=f.autoQa.start(f.owner.id,'rapport',[{persona:'dry',until:'turns',turns:10}]);
    await f.until(conv.id,c=>c.playground!.auto!.sent>=1);
    await f.request('POST',`/api/conversations/${conv.id}/messages`,{content:'hey its me',eventId:randomUUID(),role:'fan',autoGenerate:true,source:'model',pipeline:'two_layer'});
    await f.until(conv.id,c=>c.playground!.auto!.status!=='playing');
    const auto=f.engine.conversation(conv.id).playground!.auto!;
    assert.equal(auto.status,'stopped');assert.match(auto.note??'',/took over/);
    // Stop from the dashboard works too.
    const [two]=f.autoQa.start(f.owner.id,'rapport',[{persona:'dry',until:'turns',turns:10}]);
    await f.request('POST',`/api/conversations/${two.id}/auto-qa/stop`,{});
    assert.equal(f.engine.conversation(two.id).playground!.auto!.status,'stopped');
  }finally{await f.close();}
});

test('ready for selling: he flirts to her first PPV, then the chat is the owner\'s',async()=>{
  const f=await fixture(['ur so hot babe','i want to see more of u 😍','send me something sexy']);try{
    const pic=(i:number):Media=>({id:`m${i}`,name:`pink lace set ${i}`,description:'her in a pink lace lingerie set on the bed',type:'image',approved:true,heat:2} as Media);
    await f.request('PUT',`/api/creators/${f.owner.id}/catalog`,[pic(1)]);
    const [conv]=f.autoQa.start(f.owner.id,'selling',[{persona:'eager',until:'first_ppv',turns:20}]);
    await f.until(conv.id,c=>c.playground!.auto!.status!=='playing',800);
    const auto=f.engine.conversation(conv.id).playground!.auto!;
    const last=f.store.all<Job>('job').filter(j=>j.conversationId===conv.id&&j.kind==='reply').sort((x,y)=>x.createdAt-y.createdAt).at(-1);
    const trail=f.store.all<Job>('job').filter(j=>j.conversationId===conv.id).sort((x,y)=>x.createdAt-y.createdAt).map(j=>`${j.kind}:${j.status}:${j.decision.offer?`$${j.decision.offer.price}`:'-'}:${(j.error??'').slice(0,60)}`).join(' | ');
    const rejected=f.store.all<{action:string;reason?:string}>('audit').filter(a=>a.action==='writer_draft_rejected').map(a=>a.reason).slice(-6).join(' / ');
    assert.equal(auto.status,'ready',`${auto.note} | ${trail} || ${rejected}`);assert.match(auto.note??'',/\$\d+ PPV is waiting: your turn/);
    assert.ok(f.engine.messages(conv.id).some(m=>m.role==='ai'&&(m.offer?.price??0)>0));
  }finally{await f.close();}
});

test('his style comes from real fans (a real opener, lines that fit his kind) and the owner\'s own test lines',async()=>{
  const f=await fixture(['lol']);try{
    const chat=(id:string,turns:[string,string[]][])=>f.store.put('chat_import',`${f.owner.id}:${id}`,{id,importedAt:1,source:'telegram',turns:turns.map(([who,bubbles],i)=>({who,at:i,bubbles}))},f.owner.id);
    chat('a',[['him',['heyy']],['her',['hii']],['him',['nm u']],['her',['same']],['him',['what r u wearing rn 😏']]]);
    chat('b',[['him',['yo']],['her',['heyy']],['him',['ya']],['him',['i just got off work, long day at the warehouse lol']]]);
    const play=(await f.request('POST','/api/conversations',{creatorId:f.owner.id,fan:{name:'Jo',nickname:'',lists:[],timezone:'UTC',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},mode:'auto',playground:{placeholders:false}})).json();
    await f.request('POST',`/api/conversations/${play.id}/messages`,{content:'I live in texas and im chilling in bed',eventId:randomUUID(),role:'fan'});
    const dry=fanStyle(f.store,'dry','seed-1');
    assert.ok(['heyy','yo'].includes(dry.opener!),'a real first message');
    assert.ok(dry.lines.filter(l=>!/texas/.test(l)).every(l=>l.split(/\s+/).length<=3),'dry: real lines of 3 words or less');
    assert.ok(fanStyle(f.store,'horny','s2').lines.some(l=>/wearing/.test(l)));
    assert.ok(fanStyle(f.store,'details','s3').lines.some(l=>/texas/.test(l)),'the owner\'s own test lines');
  }finally{await f.close();}
});

test('QA 6: the sim fan never sends the model talking about its task as his text', () => {
  for (const leak of ['(I am to write only my next message. I will not write her lines or any narration.)', 'I will write what Kevin would text next, in the established style', '(he waits)', '[tip: $20]'])
    assert.ok(SIM_META.test(leak), leak);
  for (const fan of ['class was boring as hell', 'wyd?', 'i will be there in 5', 'just got back from the gym (dead lol)', 'my next door neighbor is loud'])
    assert.ok(!SIM_META.test(fan), fan);
});

test('QA 6 re-run: a sim fan who says he bought it unlocks it; one who says he will not, does not',()=>{
  for(const yes of ["hang on. i already paid for the month. but i'll unlock this cause you're worth it.",'okay sent. worth every penny for you','just opened it. your ass in those shorts…','unlocked it','just bought it'])
    assert.ok(SIM_BUYS.test(yes),yes);
  for(const no of ['im broke rn cant afford to unlock','not buying it babe','i wont pay for that','show me more','i need to see'])
    assert.ok(!SIM_BUYS.test(no),no);
});

test('QA 6 re-run: she never says she unlocked it for him (only his payment unlocks it); his unlock is fine to talk about',async()=>{
  const {UNLOCK_CLAIM}=await import('../server/writer.ts');
  for(const bad of ['just unlocked it for u babe',"i unlocked it so u can see","it's unlocked now baby",'opened it up for u'])assert.ok(UNLOCK_CLAIM.test(bad),bad);
  for(const ok of ['u just unlocked it omg','did u unlock it yet','omg u unlocked it 🙈','unlock it and see','its waiting for u'])assert.ok(!UNLOCK_CLAIM.test(ok),ok);
});
