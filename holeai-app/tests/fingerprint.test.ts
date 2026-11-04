// Her style fingerprint (from her voice lines): told to the writer as habits, and applied to drafts once she has enough
// lines (her laugh, her pet name, u/ur, no full stops); words she never uses ("glad", "lovely") make a draft be rewritten.
import test from 'node:test';
import assert from 'node:assert/strict';
import {applyStyle,habitsLine,softProblem,softRules,styleProfile} from '../server/writer.ts';
import type {Message} from '../shared/types.ts';

// Test lines only: lowercase, laughs "lol", calls him "babe", writes u/ur, stretches words, no full stops.
const lines=['lol ur so bad babe 😏','stoppp u did not','omg babe u always make me laugh lol','ur trouble fr','lol nooo','what r u doing to me babe','sooo bored rn entertain me','u wish lol','ur cute when u try babe','lmao stop'];

test('her habits are read from her lines and told to the writer',()=>{
  const p=styleProfile(lines);
  assert.deepEqual(p.laughs?.slice(0,2),['lol','lmao']);assert.deepEqual(p.pets,['babe']);assert.equal(p.shortYou,true);
  assert.equal(p.periodShare,0);assert.ok((p.stretchShare??0)>=0.2);assert.ok(p.slang?.includes('u')&&p.slang.includes('rn'));
  const habits=habitsLine(p);
  assert.match(habits,/laughs with "lol" or "lmao" \(never "haha" or "hehe"\)/);assert.match(habits,/calls him "babe"/);
  assert.match(habits,/writes "u" and "ur", never "you" or "your"/);assert.match(habits,/never ends a text with a full stop/);assert.match(habits,/stretches words/);
  assert.equal(habitsLine(styleProfile(lines.slice(0,3))),'','too few lines to be sure of her habits');
});

test('a draft gets her habits: her laugh, her pet name, u/ur, no full stop',()=>{
  const p=styleProfile(lines);
  assert.equal(applyStyle("haha you're so sweet baby.",p),'lol ur so sweet babe');
  assert.equal(applyStyle('hehehe your turn now honey 😘',p),'lol ur turn now babe 😘');
  assert.equal(applyStyle('wait... really?',p),'wait... really?','an ellipsis and a question mark stay');
  assert.equal(applyStyle("haha you're so sweet baby.",styleProfile(lines.slice(0,5))),"haha you're so sweet baby.",'not before she has 8 lines');
});

test('words she never uses make a draft be rewritten; words she does use are fine',()=>{
  // He says something (a bare "hey" is a dry reply she carries with a question: talk.test.ts); this test is about her words.
  const fan:Message={id:'f',conversationId:'c',role:'fan',content:'hey, just got back from the gym lol',at:1,status:'received'};
  const soft={...softRules([fan],{stage:'tease',beat:'build',reasons:[]},{voice:lines})};
  assert.equal(softProblem("i'm so glad u came back babe 😏",soft),'Sounds off her voice');
  assert.equal(softProblem('that sounds lovely tbh',soft),'Sounds off her voice');
  assert.equal(softProblem('lol u came back for me 😏',soft),undefined);
  assert.equal(softProblem("i'm so glad u came back",{...softRules([fan],{stage:'tease',beat:'build',reasons:[]},{voice:[...lines,'so glad ur here babe']})}),undefined,'she says "glad" herself');
});
