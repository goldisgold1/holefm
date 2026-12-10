// The Director's move mix against her own chats (2026-11-29). Live Stacked replies were 65% react: sexting turns always
// reacted (sext_back), heated turns varied only a third of the time and only right after a react, and the tease build-up
// told her what she is up to in a third of turns (her own chats: 12%). These tests run seeded sequences of turns per funnel
// step through the real chooser, feed each move back into her move memory, and hold the mix near hers.
//
// Her numbers (MEASURED Nov 29 from her labelled chats, 75 imports, server/moves.ts labelTurn over server/playbook.ts playOf;
// counts only). SHAPES is what the Director reads (her step shares, as stored in her playbook). HER_* are her shares for turns
// where HIS message had that heat, which is what each branch below answers.
import test from 'node:test';
import assert from 'node:assert/strict';
import {planTalk,type DirectorRead,type TurnInput} from '../server/talk.ts';

const SHAPES:DirectorRead['shapes']={
  heated:{n:480,mix:[0.4,0.3,0.2,0.1,0],ask:0.148,emoji:0.3,moves:{react:0.287,context_flirt:0.202,affection:0.119,banter:0.11,her_life:0.108,care:0.071,short:0.031,dig:0.029,new_topic:0.027,his_photo:0.006,clarify:0.004}},
  tease:{n:190,mix:[0.4,0.3,0.2,0.1,0],ask:0.179,emoji:0.3,moves:{react:0.4,her_life:0.147,context_flirt:0.111,new_topic:0.079,banter:0.074,affection:0.053,dig:0.047,care:0.042,short:0.032,clarify:0.005,his_photo:0.005}},
  chat:{n:721,mix:[0.4,0.3,0.2,0.1,0],ask:0.202,emoji:0.3,moves:{react:0.388,her_life:0.179,new_topic:0.118,short:0.092,banter:0.085,care:0.058,dig:0.043,clarify:0.021,affection:0.008,his_photo:0.001}},
};
/** Her share of react and her_life by step and his heat (MEASURED Nov 29). */
const HER={
  heatedExplicit:{react:0.38,her_life:0.14,n:132},   // heated step, his heat 3
  heatedWarm:{react:0.45,her_life:0.08,n:110},       // heated step, his heat 1-2
  tease:{react:0.48,her_life:0.10,n:71},             // tease step, his heat 1-3 (small: 71 turns)
  chat:{react:0.39,her_life:0.18,n:718},             // chat step, his heat 0
};
/** Her react runs (MEASURED): 97% of 521 runs are 4 or shorter (301×1, 121×2, 53×3, 30×4, 17 longer). */
const REACT_RUN=4;
/** TARGET tolerances: react within 12 points of hers, her_life within 7 points. */
const TOL_REACT=0.12,TOL_LIFE=0.07;

const dir=(extra:Partial<DirectorRead>={}):DirectorRead=>({tier:'regular',style:'neutral',sessionFlirts:3,probes:2,turnsSinceProbe:2,rapportDone:true,turns:30,askRate:0.2,shapes:SHAPES,...extra});
const TEXTS:Record<string,string[]>={
  explicit:['i want to fuck u so bad right now','i wanna feel u riding me all night','my cock is throbbing thinking about u','i want u naked on my bed tonight'],
  warm:['u look so sexy in that pic babe','ur lips look so kissable today','id love to cuddle u all night long','ur body is unreal i cant stop staring'],
  plain:['work was long today but im home now','just made some pasta for dinner tonight','watching the game with my brother rn','got my car fixed finally this afternoon'],
};
function run(step:'heated'|'tease'|'chat',heat:number,texts:string[],n=600,extra:Partial<TurnInput>={},d:Partial<DirectorRead>={}){
  const moves:string[]=[],out:string[]=[],lines:string[]=[];
  for(let k=0;k<n;k++){
    const fanText=texts[k%texts.length];
    const plan=planTalk({beat:'build',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:fanText.split(' ').length,fanText,step,
      brain:{heat,intent:'casual',points:[{text:fanText,kind:'news'}],details:[fanText.split(' ').slice(-3).join(' ')]},
      director:dir({seed:`${step}:${heat}:${k}`,moves:moves.slice(-6),sexting:heat>=3,...d}),...extra})!;
    out.push(plan.move!);lines.push(plan.line);moves.push(plan.tactic?`${plan.move}:${plan.tactic}`:plan.move!);
  }
  return {out,lines};
}
const share=(xs:string[],m:string)=>xs.filter(x=>x===m).length/xs.length;
const longestReact=(xs:string[])=>{let best=0,cur=0;for(const x of xs){cur=x==='react'?cur+1:0;best=Math.max(best,cur);}return best;};
const repeats=(xs:string[])=>xs.filter((x,k)=>k>0&&x!=='react'&&x===xs[k-1]).length;
const report=(xs:string[])=>Object.entries(xs.reduce<Record<string,number>>((a,x)=>(a[x]=(a[x]??0)+1,a),{})).sort((a,b)=>b[1]-a[1]).map(([m,c])=>`${m}:${c}`).join(' ');

const CASES=[
  ['heated, he is explicit (sexting)','heated',3,TEXTS.explicit,HER.heatedExplicit],
  ['heated, he is warm (heat 2)','heated',2,TEXTS.warm,HER.heatedWarm],
  ['tease build-up, he flirts (heat 1)','tease',1,TEXTS.warm,HER.tease],
] as const;
for(const [name,step,heat,texts,her] of CASES){
  test(`mix: ${name}: react and her_life near her own chats, no non-react move twice, react runs at most ${REACT_RUN}`,()=>{
    const {out}=run(step,heat,[...texts]);
    const r=share(out,'react'),l=share(out,'her_life'),mix=report(out);
    assert.ok(Math.abs(r-her.react)<=TOL_REACT,`react ${(r*100).toFixed(0)}% vs her ${her.react*100}% (${mix})`);
    assert.ok(Math.abs(l-her.her_life)<=TOL_LIFE,`her_life ${(l*100).toFixed(0)}% vs her ${her.her_life*100}% (${mix})`);
    assert.equal(repeats(out),0,`a non-react move twice in a row (${mix})`);
    assert.ok(longestReact(out)<=REACT_RUN,`react ${longestReact(out)} times in a row (${mix})`);
  });
}

test('mix: sexting variety still leads the scene (owner flag 2026-10-12: "it suppose to lead")',()=>{
  const {out,lines}=run('heated',3,[...TEXTS.explicit],120);
  const side=out.map((m,k)=>[m,lines[k]] as const).filter(([m])=>m!=='react');
  assert.ok(side.length>0,'some sexting turns are her other moves');
  for(const [m,line] of side)assert.match(line,/take the lead/,`${m} while sexting has no lead`);
});

test('mix: her_life fires at her real rate when her day has an untold moment (chat step, he is not flirting)',()=>{
  const life={share:[{id:'m1',text:'finally finished editing a big batch of videos'},{id:'m2',text:'a storm is rolling in outside'}],follow:[],told:[]};
  const {out}=run('chat',0,[...TEXTS.plain],600,{life},{rapportDone:false,sessionFlirts:0,probes:0});
  const r=share(out,'react'),l=share(out,'her_life'),mix=report(out);
  assert.ok(Math.abs(l-HER.chat.her_life)<=TOL_LIFE,`her_life ${(l*100).toFixed(0)}% vs her ${HER.chat.her_life*100}% (${mix})`);
  assert.ok(Math.abs(r-HER.chat.react)<=TOL_REACT,`react ${(r*100).toFixed(0)}% vs her ${HER.chat.react*100}% (${mix})`);
  assert.equal(repeats(out),0,`a non-react move twice in a row (${mix})`);
  assert.ok(longestReact(out)<=REACT_RUN,`react ${longestReact(out)} times in a row (${mix})`);
});

test('callback: a dated life event that is due is asked about, never two callbacks in a row',()=>{
  const base:TurnInput={beat:'build',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:8,fanText:'work was long today but im home now',step:'chat',brain:{heat:0,intent:'casual'}};
  const due=planTalk({...base,director:dir({seed:'cb1',dueEvents:[{key:'event:interview',value:'job interview (friday)'}]})})!;
  assert.equal(due.move,'callback');assert.equal(due.callback,'event:interview');assert.deepEqual(due.hit,['job interview (friday)']);
  assert.notEqual(planTalk({...base,director:dir({seed:'cb1',dueEvents:[{key:'event:interview',value:'x'}],moves:['callback']})})!.move,'callback');
});

test('callback without a life event: when he is back after a gap, something he told her before is called back',()=>{
  const base:TurnInput={beat:'build',busy:false,fanAsked:false,lastAsked:false,asked:[],known:[],fanWords:8,fanText:'work was long today but im home now',step:'chat',brain:{heat:0,intent:'casual'}};
  const facts=[{key:'hobby',value:'restoring an old mustang with his dad'}];
  const back=planTalk({...base,director:dir({seed:'cb2',tier:'new',returning:true,himFacts:facts})})!;
  assert.equal(back.move,'callback',`move ${back.move}`);assert.equal(back.callback,'hobby');assert.ok(back.hit.includes(facts[0].value));
  // A GFE fan who is back gets missed first, and the same fact rides along (recorded, so it is not called back again).
  const gfe=planTalk({...base,director:dir({seed:'cb3',returning:true,style:'gfe',himFacts:facts})})!;
  assert.equal(gfe.move,'affection');assert.equal(gfe.callback,'hobby');assert.match(gfe.line,/mustang/);
  // Not on a normal turn (only when he is back), not right after a callback, and never without a fact.
  assert.notEqual(planTalk({...base,director:dir({seed:'cb4',himFacts:facts})})!.move,'callback');
  assert.notEqual(planTalk({...base,director:dir({seed:'cb5',tier:'new',returning:true,himFacts:facts,moves:['callback']})})!.move,'callback');
  assert.notEqual(planTalk({...base,director:dir({seed:'cb6',tier:'new',returning:true,himFacts:[]})})!.move,'callback');
});
