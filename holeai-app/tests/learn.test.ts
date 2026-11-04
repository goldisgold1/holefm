// Persona → "Learn from her chats": only her own good replies, sorted into moments, waiting for approval.
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {bestCandidates,chatCandidates,momentOf,type ChatLine} from '../server/learn.ts';
import {createStackedMock} from '../tools/stacked-mock.ts';
import type {Creator} from '../shared/types.ts';

let id=0;const t0=Date.parse('2026-10-01T20:00:00Z');
const fan=(text:string,min:number):ChatLine=>({id:++id,fromCreator:false,text,at:t0+min*60_000,type:''});
const her=(text:string,min:number,extra:Partial<ChatLine>={}):ChatLine=>({id:++id,fromCreator:true,text,at:t0+min*60_000,type:'',...extra});

test('only her own replies that kept him talking, in her style, never selling copy, links or his name',()=>{
  const chat=[
    fan('heyy just subscribed',0),her('omg hiii welcome 🥰 how was ur day?',2),fan('pretty good actually, just got off work',4),
    her('Thank you for your message. Kind regards.',5),fan('lol ok',6),
    her('open it babe its waiting 👀',7,{ppv:{price:1500}}),fan('maybe later',8),
    her('check my link in bio',9),fan('ok',10),
    her('ur so sweet josh',11),fan('haha',12),
    her('stoppp ur making me blush 🙈',13),
    her('from HoleAI',14,{ours:true}),
  ];
  // He answered "ur so sweet" style lines; a run of hers only counts its first line after him.
  const found=chatCandidates([...chat.slice(0,11),fan('ur so cute',12.5),...chat.slice(11)],{fanName:'Josh'});
  const texts=found.map(c=>c.text);
  assert.ok(texts.includes('omg hiii welcome 🥰 how was ur day?'),'kept him talking, asks him back');
  assert.ok(!texts.some(t=>/Kind regards/.test(t)),'not her style');
  assert.ok(!texts.some(t=>/open it babe/.test(t)),'PPV captions are never voice lines');
  assert.ok(!texts.some(t=>/link in bio/.test(t)),'platform copy and links');
  assert.ok(!texts.some(t=>/josh/i.test(t)),'never his name');
  assert.ok(!texts.some(t=>/HoleAI/.test(t)),"never HoleAI's own sends");
  assert.equal(found.find(c=>c.text.startsWith('omg hiii'))?.moment,'greeting');
  assert.equal(momentOf('stoppp ur making me blush 🙈','ur so cute'),'compliment');
  assert.equal(momentOf('gn babe sweet dreams 😴','ok i gotta sleep'),'goodnight','her own words name the moment');
});

test('the best few per moment, nothing she already has or dismissed, no duplicates',()=>{
  const c=(text:string,moment:any,score:number)=>({text,moment,score,fan:'',why:[],at:score});
  const picked=bestCandidates([c('heyy u 🥰','greeting',6),c('Heyy u 🥰','greeting',5),c('hiii','greeting',4),c('stop it 🙈','compliment',5),c('old line','greeting',9)],['old line']);
  assert.deepEqual(picked.map(x=>x.text),['heyy u 🥰','stop it 🙈','hiii']);
});

test('learn, accept and dismiss through the API (Stacked mock); accepted lines land under their moment',async()=>{
  const mock=createStackedMock(),store=new Store(':memory:');
  const {app,engine,sync}=await createApplication(store,{stackedKey:mock.token,stackedFetch:mock.fetch as typeof fetch});await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const call=async(method:string,url:string,payload?:any)=>{const r=await app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload})});if(r.statusCode>=400)throw new Error(r.body);return r.json();};
    const owner:Creator={id:'st_cr_luna',name:'Luna',platform:'Stacked',revision:1,config:{voiceExamples:[]} as any};store.put('creator',owner.id,owner,owner.id);
    sync.saveConfig({links:{st_cr_luna:mock.state.me?.userId??'cr_luna'}});
    const chat=mock.state.chats.find((x:any)=>x.channelUrl==='dm_fan_josh'),creator=sync.config().links.st_cr_luna,at=Date.now()-3600_000;
    let n=9000;const push=(userId:string,text:string,min:number)=>chat.messages.push({messageId:++n,type:'MESG',customType:'',userId,createdAt:at+min*60_000,text});
    push(creator,'heyy welcome in 🥰 what u up to?',1);push('fan_josh','just chilling after the gym, wbu',3);
    push(creator,'lazy day in bed lol 😴 how was the gym?',4);push('fan_josh','killer leg day haha',6);
    const learned=await call('POST',`/api/creators/${owner.id}/voice-candidates/learn`,{chats:10});
    assert.ok(learned.scanned>=1);assert.ok(learned.candidates.length>=1,JSON.stringify(learned));
    const first=learned.candidates[0];
    await call('POST',`/api/creators/${owner.id}/voice-candidates/accept`,{texts:[first.text]});
    const cfg=engine.creator(owner.id).config;
    assert.ok(cfg.voiceExamples!.includes(first.text));assert.equal(cfg.voiceCategories![first.text],first.moment);
    assert.ok(!(await call('GET',`/api/creators/${owner.id}/voice-candidates`)).candidates.some((x:any)=>x.text===first.text),'accepted lines leave the list');
    const rest=(await call('GET',`/api/creators/${owner.id}/voice-candidates`)).candidates;
    if(rest.length){
      await call('POST',`/api/creators/${owner.id}/voice-candidates/dismiss`,{texts:[rest[0].text]});
      const again=await call('POST',`/api/creators/${owner.id}/voice-candidates/learn`,{chats:10});
      assert.ok(!again.candidates.some((x:any)=>x.text===rest[0].text),'a dismissed line never comes back');
    }
  }finally{await app.close();store.close();}
});
