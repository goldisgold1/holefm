// Her playbook (server/playbook.ts): every turn she wrote herself labeled with its funnel step and whether it worked; bot turns
// (Substy, mass messages) left out; the writer gets what worked first; a decision names its step.
import test from 'node:test';
import assert from 'node:assert/strict';
import type {ChatTurn,ImportedChat} from '../server/chats.ts';
import {buildPlaybook,pickPlay,playOf,stepOf,type PlayExample} from '../server/playbook.ts';

const H=3_600_000;
let at=Date.UTC(2026,9,1,10);
const him=(text:string,after=60_000):ChatTurn=>({who:'him',at:at+=after,bubbles:[text]});
const her=(text:string|string[],after=60_000,extra:Partial<ChatTurn>={}):ChatTurn=>({who:'her',at:at+=after,bubbles:Array.isArray(text)?text:[text],...extra});
const chatOf=(id:string,turns:ChatTurn[]):ImportedChat=>({id,importedAt:1,source:'fanvue',turns});
const all=(chat:ImportedChat)=>playOf(chat,1);

test('her turns get their funnel step: opener, rapport, tease, drop, payoff, nudge, haggle, objection, re-engage, aftercare',()=>{
  at=Date.UTC(2026,9,1,10);
  const turns=[
    her('heyyy thanks for subbing 🥰'),
    him('hey gorgeous, just got off work'),
    her('omg how was work? what do u do'),
    him('i fix cars lol'),
    her('thats hot ngl'),
    him('haha u think so'),
    her('mhm... i was just trying on something for u'),
    him('oh yeah? show me'),
    her('[PPV $20] just for u',60_000,{sell:[{ppv:{price:20,sold:true}}],media:['photo']}),
    him('wow worth it'),
    her('glad u liked it babe'),
    him('damn ur so sexy'),
    her('mmm keep talking like that'),
    him('gtg, talk later'),
    her('nighty babe 😘',60_000),
    her('heyyy u disappeared on me',20*H),
    him('sorry been busy'),
    her('[PPV $40] made this one for u',60_000,{sell:[{ppv:{price:40,sold:false}}],media:['video']}),
    him('omg thats too much would u do 20'),
    her('hmm i can do 30 just for u'),
    him('im broke till payday tbh'),
    her('aw no worries babe, we can just chat'),
    him('ok'),
    her('did u peek at it yet? 👀',2*H),
  ];
  const steps=all(chatOf('a',turns));
  const stepAt=(start:string)=>steps.find(e=>e.her[0].startsWith(start))?.step;
  assert.equal(stepAt('heyyy thanks'),'opener');
  assert.equal(stepAt('omg how was work'),'opener');
  assert.equal(stepAt('thats hot'),'tease','build-up within 6h before the drop');
  assert.equal(stepAt('[PPV $20]'),'drop');
  assert.equal(stepAt('glad u liked'),'payoff');
  assert.equal(stepAt('mmm keep talking'),'heated');
  assert.equal(stepAt('nighty babe'),'aftercare');
  assert.equal(stepAt('heyyy u disappeared'),'reengage');
  assert.equal(stepAt('hmm i can do 30'),'haggle');
  assert.equal(stepAt('aw no worries'),'objection');
  assert.equal(stepAt('did u peek'),'nudge');
  // Worked: the $20 drop sold, the $40 one did not; he came back after the re-engage.
  assert.equal(steps.find(e=>e.step==='drop'&&e.price===20)?.worked,1);
  assert.equal(steps.find(e=>e.step==='drop'&&e.price===40)?.worked,0);
  assert.equal(steps.find(e=>e.step==='reengage')?.worked,1);
  assert.equal(steps.find(e=>e.step==='nudge')?.worked,0,'that PPV never sold');
});

test('turns a bot wrote on her account (Substy, mass messages) are never her examples',()=>{
  at=Date.UTC(2026,9,2,10);
  const chat=chatOf('b',[her('welcome to my page!!',60_000,{bot:true}),him('hey'),her('heyy u'),him('whats up'),her('just chilling wbu?',60_000,{bot:true}),him('same'),her('lol same old same old')]);
  const ex=all(chat);
  assert.ok(ex.every(e=>!/welcome|chilling/.test(e.her.join(' '))));
  assert.equal(ex.length,2);
});

test('only the first 70% of a chat is used (the human test cuts from the rest)',()=>{
  at=Date.UTC(2026,9,3,10);
  const turns=Array.from({length:20},(_,k)=>k%2?her(`reply ${k}`):him(`msg ${k}`));
  const ex=playOf(chatOf('c',turns));
  assert.ok(ex.every(e=>Number(e.her[0].split(' ')[1])<14));
});

test('the writer gets what worked first, and one chat cannot fill a step',()=>{
  const ex=(chat:string,worked:number,k:number):PlayExample=>({step:'drop',heat:1,fan:['show me'],her:[`drop ${chat} ${k}`],worked,chat});
  const picked=pickPlay([ex('a',0,1),ex('a',0,2),ex('b',1,3),ex('c',1,4),ex('d',0,5),ex('e',0,6)],{step:'drop',ceiling:3,seed:'x'});
  assert.equal(picked.length,3);
  assert.ok(picked.filter(e=>e.worked===1).length>=2,'the ones that sold come first');
  // One whale chat with 100 drops gets at most a third of the step.
  const at2=Date.UTC(2026,9,4,10);at=at2;
  const whale=chatOf('whale',Array.from({length:300},(_,k)=>k%3===2?her(`[PPV $10] set ${k}`,60_000,{sell:[{ppv:{price:10,sold:true}}],media:['photo']}):k%3===1?her(`mmm ${k}`):him(`more ${k}`)));
  const other=chatOf('other',Array.from({length:30},(_,k)=>k%3===2?her(`[PPV $10] other ${k}`,60_000,{sell:[{ppv:{price:10,sold:true}}],media:['photo']}):k%3===1?her(`hey ${k}`):him(`hi ${k}`)));
  const bank=buildPlaybook([whale,other]);
  const drops=bank.filter(e=>e.step==='drop');
  assert.ok(drops.filter(e=>e.chat==='whale').length<=20&&drops.some(e=>e.chat==='other'));
});

test('a decision names its funnel step; pacing stays with the policy',()=>{
  assert.equal(stepOf({beat:'warm_up',stage:'rapport'},{turns:1}),'opener');
  assert.equal(stepOf({beat:'warm_up',stage:'rapport'},{turns:5}),'rapport');
  assert.equal(stepOf({beat:'build',stage:'tease',upcoming:['x']}),'tease');
  assert.equal(stepOf({beat:'drop',offer:{price:12}}),'drop');
  assert.equal(stepOf({beat:'tease_unlock',stage:'awaiting_unlock'}),'nudge');
  assert.equal(stepOf({beat:'payoff'}),'payoff');
  assert.equal(stepOf({beat:'build',stage:'heated'}),'heated');
  assert.equal(stepOf({beat:'negotiate',negotiation:{kind:'deal'}}),'haggle');
  assert.equal(stepOf({beat:'support'}),'objection');
  assert.equal(stepOf({beat:'build',checkIn:true}),'reengage');
  assert.equal(stepOf({beat:'aftercare'}),'aftercare');
  assert.equal(stepOf({beat:'build',stage:'chat'}),'chat');
});

test('her shape per step: bubble shares add up, questions and emoji are counted, from her own turns only',async()=>{
  const {measureSteps}=await import('../server/playbook.ts');
  at=Date.UTC(2026,9,5,10);
  const turns:ChatTurn[]=[];
  for(let k=0;k<10;k++){turns.push(him(`hey ${k}`));turns.push(k%2?her([`hi ${k}`,'wyd?']):her(`hii ${k} 😘`));}
  turns.push(her('spam from a bot',60_000,{bot:true}));
  const shapes=measureSteps([chatOf('s',turns)]);
  const all=Object.values(shapes);
  assert.ok(all.length>0);
  for(const s of all){assert.ok(Math.abs(s!.mix.reduce((a,b)=>a+b,0)-1)<0.01);assert.ok(s!.ask>=0&&s!.ask<=1);}
  assert.equal(all.reduce((n,s)=>n+s!.n,0),7,'her own turns in the first 70%, never the bot one');
});

test('her real pacing: his messages before the first PPV and between PPVs, prices and how often each sold (a suggestion, never a setting)',async()=>{
  const {realPacing}=await import('../server/playbook.ts');
  at=Date.UTC(2026,9,6,10);
  const ppv=(price:number,sold:boolean)=>her(`[PPV $${price}] for u`,60_000,{sell:[{ppv:{price,sold}}]});
  const a=chatOf('a',[him('hi'),her('hey'),him('wyd'),her('chilling'),him('nice'),ppv(20,true),him('wow'),her('glad u liked'),him('more'),ppv(30,false),her('did u open it?')]);
  const b=chatOf('b',[him('hey'),ppv(20,false),him('hmm'),him('ok'),ppv(25,true)]);
  const p=realPacing([a,b,chatOf('c',[him('hi'),her('hey')])])!;
  assert.equal(p.chats,2);assert.equal(p.ppvs,4);
  assert.equal(p.firstAfter,3,'median of 3 and 1 (upper)');assert.deepEqual(p.prices,[20,30]);assert.deepEqual(p.bought,[0.5,0.5]);
  assert.equal(realPacing([chatOf('d',[him('hi'),her('hey')])]),undefined,'no PPVs: no card');
});
