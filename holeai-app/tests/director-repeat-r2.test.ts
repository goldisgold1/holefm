// ROUND2 1129 (DIRECTOR): the 99-job Stacked replay still had 9 non-react moves back to back after the move-mix fix. Root cause
// (replay, move names only): all 9 were "care" (he keeps venting: scene.hisNeed vent/reassure, mood neutral) and "new_topic"
// (rapport, the thread used up or he gave little). Those two branches never looked at her last move; the "never the same side move
// twice" rule lived only in heatVariety and drawMove. Invented lines only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {planTalk,type DirectorRead,type TurnInput} from '../server/talk.ts';

const dir=(extra:Partial<DirectorRead>={}):DirectorRead=>({tier:'regular',style:'neutral',sessionFlirts:0,probes:0,turnsSinceProbe:99,rapportDone:false,turns:6,...extra});
const turn=(fanText:string,brain:any,d:Partial<DirectorRead>,extra:Partial<TurnInput>={}):TurnInput=>({beat:'warm_up',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],
  fanWords:fanText.split(/\s+/).length,fanText,brain,director:dir(d),...extra});
const venting=(mood='neutral')=>({heat:0,intent:'casual',mood,points:[{text:'my boss yelled at me again today',kind:'feeling'}],details:['boss yelled'],scene:{act:'none',topic:'work',herMood:'neutral',tone:'serious',hisNeed:'vent',openThreads:[],avoid:''}});
const dry={heat:0,intent:'casual',mood:'neutral',points:[],details:[]};

test('care is never her move twice in a row: he keeps venting, her next reply stays warm on what he said (a reaction, no new topic)',()=>{
  const first=planTalk(turn('my boss yelled at me again today',venting(),{seed:'v:1',moves:['react']}))!;
  assert.equal(first.move,'care','healthy case: he vents, she cares first');
  const second=planTalk(turn('he just never lets up honestly',venting(),{seed:'v:2',moves:['react','care']}))!;
  assert.notEqual(second.move,'care','not care right after care');
  assert.equal(second.move,'react');
  assert.match(second.line,/warm/i);assert.doesNotMatch(second.line,/change the subject|new topic:/i);
  const third=planTalk(turn('anyway it is what it is',venting(),{seed:'v:3',moves:['react','care','react']}))!;
  assert.equal(third.move,'care','after a reaction she may care again');
});

test('care names his mood only when he has one ("he seems neutral" was wrong): venting with a neutral mood reads as venting',()=>{
  const p=planTalk(turn('my boss yelled at me again today',venting('neutral'),{seed:'v:9',moves:[]}))!;
  assert.equal(p.move,'care');assert.doesNotMatch(p.line,/seems neutral/);
  const q=planTalk(turn('so tired after that shift',{...venting('tired'),scene:{...venting().scene,hisNeed:'chat'}},{seed:'v:10',moves:[]}))!;
  assert.equal(q.move,'care');assert.match(q.line,/seems tired/);
});

test('new_topic is never her move twice in a row: getting to know him, he gives little after her new topic, she reacts instead',()=>{
  const first=planTalk(turn('ok cool',dry,{seed:'n:1',moves:['react']}))!;
  assert.equal(first.move,'new_topic','healthy case: he gave little, she changes the subject');
  const second=planTalk(turn('yeah nice',dry,{seed:'n:2',moves:['react','new_topic']}))!;
  assert.notEqual(second.move,'new_topic');
  // Rapport done, no shapes (the old default order): the same rule.
  const third=planTalk(turn('ok cool',dry,{seed:'n:3',moves:['new_topic'],rapportDone:true,sessionFlirts:1}))!;
  assert.notEqual(third.move,'new_topic');
});

test('a run of mixed real-looking turns never repeats a side move back to back (dig, his photo, clarify, a timewaster\'s short and callbacks have their own rules)',()=>{
  const texts:[string,any][]=[['my boss yelled at me again today',venting()],['he never lets up',venting()],['ok',dry],['cool',dry],['yeah',dry],['work sucks today',venting('stressed')],['hmm',dry]];
  const moves:string[]=[];const out:string[]=[];
  for(let k=0;k<300;k++){
    const [t,b]=texts[k%texts.length];
    const p=planTalk(turn(t,b,{seed:`mix:${k}`,moves:moves.slice(-6),turns:3+k%8,rapportDone:k%3===0}))!;
    out.push(p.move!);moves.push(p.tactic?`${p.move}:${p.tactic}`:p.move!);
  }
  const OWN_RULES=new Set(['react','dig','his_photo','clarify','short','callback']);
  const repeats=out.filter((m,k)=>k>0&&!OWN_RULES.has(m)&&m===out[k-1]);
  assert.deepEqual(repeats,[],`side moves back to back: ${repeats.length}`);
  assert.ok(out.includes('care')&&out.includes('new_topic'),'both branches were exercised');
});
