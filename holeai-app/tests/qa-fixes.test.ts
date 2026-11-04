// Fixes from the auto-fan QA run (2026-10-13, 7 fans × 30 messages on Scarlett): she never sends him his own words back (word for
// word, or mirrored in texting spellings), and she never drops the price on a fan who says he is opening it.
import test from 'node:test';
import assert from 'node:assert/strict';
import {echoes,parrots} from '../server/writer.ts';
import {BUYING_NOW} from '../server/rules.ts';

test('parroting: his message word for word, or mirrored, is caught; a reply that shares a few words is not',()=>{
  assert.equal(parrots('I mean you’ve got me wrapped around your finger','i mean you’ve got me wrapped around your finger'),true);
  assert.equal(parrots('u know i cant say no to me love','you know i can’t say no to you 😉'),true);
  assert.equal(parrots('omg i love that too babe','i love that'),false);
  assert.equal(parrots('haha ur so sweet what are u up to tonight','you are so sweet'),false);
});

test('he says he is buying it: no discount that turn',()=>{
  for(const t of ['opening now','ok opening it','fine i\'ll unlock it','you\'re killing me lol fine i’ll unlock it','sending it','ok buying'])assert.ok(BUYING_NOW.test(t.replace(/’/g,"'")),t);
  for(const t of ['so expensive tho','thats still a lot babe','i cant open it rn','maybe later'])assert.ok(!BUYING_NOW.test(t),t);
});

test('"prove its really u", "are u a bot": the live-proof guide (a playful no, never a photo promise)',async()=>{
  const {FREEBIE}=await import('../server/scenarios.ts');
  for(const t of ['prove its really u and not a bot','prove it\'s really you','are u a bot?','r u real','ur a bot lol','prove it'])assert.ok(FREEBIE.test(t),t);
  for(const t of ['i love proving people wrong','ur so hot','are u up'])assert.ok(!FREEBIE.test(t),t);
});

test('after a purchase the Funnel pacing is cut short only when he asks for more in his own words (owner 2026-10-13)',async()=>{
  const {ASKS_FOR_MORE,JUST_BOUGHT}=await import('../server/rules.ts');
  for(const t of ['send me another','what else u got','more?','i want the next one','got any more pics','one more pls'])assert.ok(ASKS_FOR_MORE.test(t),t);
  for(const t of ['unlocked','holy shit babe ur killin me','wow that was hot','u look incredible'])assert.ok(!ASKS_FOR_MORE.test(t),t);
  for(const t of ['unlocked','just bought it!','opened'])assert.ok(JUST_BOUGHT.test(t),t);
});

test('QA 6 re-run: a mirror with the pronouns flipped is still his words; reciprocal questions are not echoes',()=>{
  const kind=(line:string,his:string)=>parrots(line,his)?'parrot':echoes(line,his)?'echo':'none';
  const cases:[string,string,string][]=[
    ["where'd i go?","where'd you go? don't leave me hanging like this.",'echo'],
    ['starting with my throat huh','starting with your throat','parrot'],
    ['mm i want u so bad','you want me so bad','parrot'],
    ['im good how are u?','hey how are you','none'],
    ['omg same wbu?','what are you doing tonight','none'],
    ['haha ur sweet',"you're so sweet",'none'],
    ['what u gonna do about it?','im gonna make u mine','none'],
    ['i miss u too','i miss you','none'],
  ];
  for(const [line,his,want] of cases)assert.equal(kind(line,his),want,`${line} <- ${his}`);
});
