// What she keeps repeating (heated rung 2026-10-12): his name in 21 of 50 bubbles, the same line 5 times, "babe" every time. Her
// own chats rotate pet names (babe, baby, love) and rarely repeat a phrase a third time. Deterministic, no model.
import test from 'node:test';
import assert from 'node:assert/strict';
import {repeatsOf,softProblem,softRepair,type SoftRules} from '../server/writer.ts';

const base:SoftRules={noQuestion:false,recentOpeners:[],recentTopics:[],maxBubbles:5,fanWords:6,noNag:false,catalog:[],persona:'',lockedWords:[]} as SoftRules;

test('a phrase she already used twice lately is flagged and trimmed, the rest of the reply stays',()=>{
  const replies=['matt u really know how to make a girl feel good','omg u really know how to make me blush','haha stop it'];
  const r=repeatsOf(replies,['Matt']);
  assert.ok(r.phrases.includes('u really know how'));
  const soft={...base,...r};
  const draft='mmm u really know how to make me melt. what are u doing tonight?';
  assert.equal(softProblem(draft,soft),'Repeats a phrase she keeps using');
  assert.equal(softRepair(draft,soft),'what are u doing tonight?');
});

test('his name only now and then: dropped when she used it in her last 3 replies, kept otherwise',()=>{
  const recent=repeatsOf(['hey matt how was work','lol ok'],['Matt']);
  assert.deepEqual(recent.nameRecent,['matt']);
  assert.equal(softRepair('matt ur so sweet\n\nwhat did u eat',{...base,...recent}),'ur so sweet\n\nwhat did u eat');
  assert.equal(softRepair('omg stop, Matt, ur too much',{...base,...recent}),'omg stop, ur too much');
  const old=repeatsOf(['hey matt how was work','lol ok','haha','same'],['Matt']);
  assert.deepEqual(old.nameRecent,[],'not in her last 3: she may use it');
});

test('pet names rotate like hers: the one she just used becomes another',()=>{
  const r=repeatsOf(['hey babe how was ur day','lol ok'],[]);
  assert.deepEqual(r.petRecent,['babe']);
  const fixed=softRepair('mmm babe u make me smile',{...base,...r});
  assert.match(fixed,/^mmm (baby|love) u make me smile$/);
  assert.equal(softRepair('mmm baby u make me smile',{...base,...repeatsOf(['hey babe'],[])}),'mmm baby u make me smile','a different one stays');
});

// QA 2026-10-13: the scrolling trim cut her only question ("or are u just scrolling like me rn?") and the reply went out flat. When
// the plan says ask, a trim never takes away her only question: the draft stays and is rewritten instead.
test('a trim never takes away her only question when the plan says ask',()=>{
  const draft='aww u know how to make a girl blush\n\nor are u just scrolling like me rn?';
  assert.equal(softRepair(draft,{...base,hisWords:'ur so fine'} as SoftRules),'aww u know how to make a girl blush','without the plan to ask, the scrolling line goes');
  // (Question-fix round 2026-10-13: a question that is itself the problem is trimmed even when the plan says ask; the rewrite asks
  // a good one, and the keep rule only protects a question no check flags.)
  assert.equal(softRepair(draft,{...base,hisWords:'ur so fine',mustAsk:true} as SoftRules),'aww u know how to make a girl blush','a scrolling question is itself the problem: it goes');
  assert.equal(softRepair('omg stop\n\nor are u just scrolling like me rn?\n\nwhat u up to tonight?',{...base,hisWords:'ur so fine',mustAsk:true} as SoftRules),'omg stop\n\nwhat u up to tonight?','another question is left: the trim goes ahead');
});

// Spot check 2026-10-13: "what kind of stuff u watch? like streams or clips", then two replies later "whats ur favorite thing to watch btw?".
test('the same question in other words is caught by its key word; a new subject is fine',async()=>{
  const {questionWords}=await import('../server/writer.ts');
  const soft={...base,askedWords:questionWords('what kind of stuff u watch? like streams or clips')} as SoftRules;
  assert.equal(softProblem('haha i bet u could make it less boring\n\nwhats ur favorite thing to watch btw?',soft),'Asks the same question again');
  assert.equal(softProblem('haha i bet u could make it less boring\n\nwhat do u do for work?',soft),undefined);
  assert.equal(softRepair('haha i bet u could make it less boring\n\nwhats ur favorite thing to watch btw?',soft),'haha i bet u could make it less boring','trimmed when she does not have to ask');
});

// Test round 2026-10-13: a free pic's caption was the item's own description, "*attached: white ribbed crop top and shorts, …".
test('a bubble that labels the attachment or pastes its description is caught; her own words about it are fine',async()=>{
  const {writerGuards,ATTACH_LABEL}=await import('../server/writer.ts');
  const desc='white ribbed crop top and shorts, bedroom, holding camera on selfie mode, big breast cleavage reveal';
  const opts={ownRecent:[],creatorRecent:[],ceiling:3,profile:{avgWords:8,lowercaseShare:1,emojiShare:0.1,emojis:[],lines:20} as any,attached:true,mediaText:[desc]};
  assert.equal(writerGuards("they're just me being messy lol\n\n*attached: white ribbed crop top and shorts, bedroom, holding camera on selfie mode",opts),'Shows the item description');
  assert.equal(writerGuards('took this one in my white ribbed crop top and shorts in bed lol',opts),'Shows the item description','five words in a row from the description');
  assert.equal(writerGuards('this crop top barely holds them in 😏',opts),undefined,'her own words');
  assert.ok(ATTACH_LABEL.test('[photo: me in bed]'));assert.ok(!ATTACH_LABEL.test('sent u something special'));
});

// Question-fix round 2026-10-13: "u from around here?", "what brings a sweet girl like u here tonight?" and "tell me somethin about u"
// went out because the keep-her-question rule protected them. Only a good question is protected.
test('a bad question is trimmed even when it is her only one; a good one is kept for a rewrite',()=>{
  const ask={...base,hisWords:'n8',mustAsk:true} as SoftRules;
  assert.equal(softRepair("n8, huh? that's kinda cute\n\nu from around here?",ask),"n8, huh? that's kinda cute",'"around here" goes, her good question stays');
  assert.equal(softRepair('lena huh? i like that\n\nwhat brings a sweet girl like u here tonight?',ask),'lena huh? i like that');
  assert.equal(softProblem('tell me somethin about u',base),'Asks like an interviewer');
});
