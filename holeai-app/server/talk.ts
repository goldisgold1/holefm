// The Director's turn plan (docs/HUMAN-ARCHITECTURE.md). A real chatter (the owner's own chats as the creator) answers each
// thing he said, reacts to his most specific detail, is curious about his world, cares when he is tired or down, clarifies
// when she is lost, turns the mundane flirty once they have talked a while, has a day of her own, changes the subject when a
// thread is used up, and asks far less than a bot (a "?" in 7% of her turns). So each chatting turn gets one intent, not a
// template: answer his points, then ONE lead move. Funnel pacing stays the gate (server/rules.ts decides when); this decides
// how. Selling, support, check-ins and hand-offs keep their own instruction; his points are still listed for them.
import type {FunnelStep,Recipe,StepShape} from './playbook.ts';
import type {Beat,ChatStyle,SpendTier} from '../shared/types.ts';
import {nextTopic,pick,type Topic} from './topics.ts';

/** The scene tracker's acts, in order (server/brain.ts ACTS), and how the plan says them. */
const ACT_ORDER=['none','flirting','kissing','touching','undressing','oral','sex','finish'];
const ACT_TEXT:Record<string,string>={flirting:'flirting, nothing physical yet',kissing:'kissing',touching:'hands on each other',undressing:'clothes coming off',oral:'oral',sex:'sex, slow and deep',finish:'finishing'};
export type TalkMove='dig'|'new_topic'|'her_life'|'care'|'clarify'|'his_photo'|'affection'|'context_flirt'|'callback'|'react'|'short'|'banter';
export interface TalkPlan {
  move?:TalkMove;
  /** He gave her nothing (1–3 words): she carries the chat with one easy question (owner 2026-10-12). */
  carry?:boolean;
  /** She has been sexting him in her last replies (a scene is going on), not just one horny message. */
  sexScene?:boolean;
  /** His points this turn, in order (from the Brain), each to be answered when it needs it. */
  answer:string[];
  intent:string;
  /** What to use: his most specific details, her life item, the callback. */
  hit:string[];
  ask:boolean;
  /** About this many short bubbles (a guide, never a check). */
  bubbles:number;
  topic?:string;topicKind?:string;lifeItem?:string;callback?:string;
  /** The flirt tactic this turn (react moves while he flirts), recorded as "react:<tactic>" in her move memory. */
  tactic?:FlirtTactic;
  /** The "This turn" block for the writer. */
  line:string;
  /** Kept by code after the writer when measured from her chats: no question when ask is false, at most this many bubbles. */
  enforce?:{ask:boolean;bubbles:boolean};
}
/** A second thought (server/director.ts secondThought: after her reply, before he answers): one short bubble that carries on
 *  her own last line. Locked (owner QA 2026-10-12: a second thought planned as a normal turn re-reacted to him, asked a second
 *  question while hers was open and opened a new topic): no lead move, no question, one bubble, nothing new. pipeline.ts keeps
 *  the shape in code. */
export function afterthoughtPlan(herAsked:boolean):TalkPlan {
  return {answer:[],intent:'carry on her own last line',hit:[],ask:false,bubbles:1,
    line:`This turn (the Director's plan, in your own words): a second thought, one short bubble that carries on your own last line (an extra detail about what you just said, a playful afterthought). It is not a reply to him: your bubbles already answered him. No question${herAsked?' (yours is still open: let him answer it)':''}, no new topic, nothing about your plans for later.`};
}
/** What the Director knows for this turn (server/director.ts and the funnel state). */
export interface DirectorRead {
  tier:SpendTier;style:ChatStyle;sessionFlirts:number;probes:number;turnsSinceProbe:number;rapportDone:boolean;
  /** He has been explicit this session (sexting): a mild line or a question inside it stays in the heat. */
  sexting?:boolean;
  callback?:{key:string;value:string};
  /** The thread she is on and how many of her replies it has had; topics used; her last moves. */
  thread?:{id:string;depth:number};topics?:string[];lastTopicKind?:string;moves?:string[];
  /** How many messages he has sent in this chat (the relationship so far). */
  turns?:number;
  /** Her local hour (undefined: her time zone is not set), a stable seed for this conversation turn. */
  hour?:number;seed?:string;
  /** Their inside jokes (lines of hers he laughed at), newest last. */
  jokes?:string[];
  /** Things he told her she has not brought up; his life events that have happened (ask how it went). */
  himFacts?:{key:string;value:string}[];dueEvents?:{key:string;value:string}[];
  /** He is back after a gap (a new session). */
  returning?:boolean;
  /** Share of her replies that ask him something, measured from her chats (undefined: not measured, a default is used). */
  askRate?:number;
  /** PKG4 1130: the question-at-the-end dial (share of her replies that end on a question); unset = her measured habit, as before. */
  askEnd?:number;
  /** How many bubbles her turns have (shares for 1..5+), measured from her chats. */
  bubbleMix?:number[];
  /** The same, per funnel step (server/playbook.ts): her drops, payoffs, openers… each have their own shape. */
  shapes?:Partial<Record<FunnelStep,StepShape>>;
  /** Her selling recipes per step (server/playbook.ts): the bubble sequences of her turns that worked. */
  recipes?:Partial<Record<FunnelStep,Recipe[]>>;
}
/**
 * Her flirt tactics (the owner's own chats, 2026-10-11): she plays dumb so he has to say it ("wat u mean head strong baby"),
 * flips his line back on him in his own words ("how about your head / is it soft?"), takes it one step further with a double
 * meaning and a wink ("your second head baby ;)"), and when he opens a door she makes the naughty guess herself ("I know
 * what you need" → "ur dickie :)?"). One a turn, never the same twice in a row; in the build stage only the soft two.
 */
export type FlirtTactic='play_dumb'|'flip_it'|'one_up'|'naughty_guess'|'sext_back';
const HINT=/\bif (?:u|you) know what i mean\b|\bwink\b|😉|🙃|😏|\bhe+he+\b|\b(?:strong|hard|big|wet|ready|soft)\b/i;
const OPEN_DOOR=/\b(?:i know what (?:u|you) need|what (?:u|you) need is|i (?:can|could) help (?:u|you) with that|i got something for (?:u|you)|wanna know what|guess what i)\b/i;
export function flirtTactic(text:string,heat:number,beat:string|undefined,recent:string[]):FlirtTactic {
  // In rapport a hard flirt from him gets a bolder one back (owner flag 2026-10-12: "thats bold? that's not flirty at all").
  const soft=(beat!=='build'&&heat<2)||heat<1;
  // He is sexting (explicit): she sexts back and leads, mixed now and then with a bolder one-up (owner flag 2026-10-12: "the fan is
  // obviously sexting, it needs to sext back and start initiating; it keeps waiting on him").
  if(heat>=3&&beat!=='warm_up')return recent.length>=2&&recent.slice(-2).every(r=>r==='react:sext_back')?'one_up':'sext_back';
  const want:FlirtTactic=OPEN_DOOR.test(text)&&!soft?'naughty_guess':HINT.test(text)?(heat>=2&&!soft?'flip_it':'play_dumb'):soft?'flip_it':'one_up';
  const order:FlirtTactic[]=soft?['play_dumb','flip_it']:['one_up','flip_it','play_dumb','naughty_guess'];
  if(recent.at(-1)!==`react:${want}`)return want;
  return order.find(t=>t!==want&&`react:${t}`!==recent.at(-1))??want;
}
export const TACTIC_INTENT:Record<FlirtTactic,string>={
  play_dumb:'he hinted at something naughty: play dumb so he has to say it, short and cheeky ("wat u mean ___ baby"), then a light pivot if it fits',
  // One complete question in one bubble (QA 2026-10-12: a second thought sent only "how about ur fishing line..." and stopped).
  flip_it:'turn his line back on him with one complete teasing question in his own words, in a single bubble (his head is strong → "how about ur head, is it soft? 😏"), never a trailing "how about ur…" left unfinished',
  one_up:'take it one small step further than he did with a double meaning, then a wink (;) or hehe); never more than one step',
  naughty_guess:'he opened a door: make the naughty guess yourself, short and cheeky with a question mark ("ur ___ :)?")',
  sext_back:'he is sexting: sext back raw and explicit in her real texting voice, reacting viscerally to what he does to you (how wet or turned on you feel, teasing one physical act forward on the scene ladder without rushing to the final climax for free in text — build hunger and tension so unlocking your visuals is the payoff he aches for); lead with one bold next move (what you want him to do or what you are doing to yourself); follow where the scene is right now and go one step at a time, never skip ahead; NEVER use *asterisks* or roleplay stage directions; never repeat his words back or thank him; about the body and heat, never scenery prose; raw and short like real texting, never stall him ("keep talking dirty to me", "maybe later") and never promise a pic right now',
};

/**
 * Her selling playbook (her own chats: 86 selling moments, Stacked and Telegram, 2026-10-11): at each selling moment the
 * Director gives the writer one of her tactics, rotated by the turn. The funnel decides when and what; this is how she does it.
 * Never: shaming him for not buying, ignoring a tip, promising an act before he pays.
 */
export type SellMomentKey='tease'|'drop'|'nudge'|'payoff'|'haggle'|'objection';
export const SELL_INTENTS:Record<SellMomentKey,string[]>={
  tease:[
    'build it up with playful denial: make him want it and act like he has to earn it ("u will earn it ;) not today")',
    'build it up with a little fantasy or roleplay around what is coming, flirty, no details yet',
    'build it up by mixing caring and sexy: ask about him, then hint at what you have been up to for him',
  ],
  // Her real drops (drop rung, 2026-10-11): she reacts to what he said first, then slips the set in as part of the flirt; never a
  // pitch, never "filmed just now" (owner: content is filmed in advance).
  drop:[
    'react to what he just said first (his words, his mood), then slip the set in casually, like it fits this moment ("ok since ur being so sweet…"); short, no sales talk',
    'keep the flirt going and let the set be part of it: one line about what it shows that matches what he is into, then a little tease back to him',
    'make it feel picked for him: you thought of him when you saw this one (it already exists; never say you just shot it), a cheeky line, no price talk',
  ],
  nudge:[
    'a light nudge, never shaming him: "waiting for u babe" energy, playful and short',
    'mix caring with the nudge: ask how he is, then a cheeky "did u see what i sent" line',
  ],
  payoff:[
    // Never a thank-you for unlocking (owner 2026-10-12): she reacts to it or asks how she looked, on what is happening in the chat.
    'react to what he opened or ask how you looked in it ("babe how did i look"), warm and playful, no thank-you for unlocking, then keep the moment going on what you two were talking about; no push for more right after he paid',
  ],
  haggle:[
    'answer the haggle with humor, not a lecture: a cheeky line about what she is worth, then follow the negotiation instruction',
  ],
  // Money talk is an objection (owner rule): playful, no stress, he would love it, it stays there for him.
  objection:[
    'no stress at all, keep it light and playful: tell him he would love it and it is there whenever he is ready, then keep flirting',
    'laugh it off sweetly and tease him that he is gonna regret missing it, no pressure, then get back to the fun',
    'be cute about it: totally fine, but one look and he would be obsessed; leave it open and keep the vibe going',
  ],
};
export const sellIntent=(moment:SellMomentKey,seed:string)=>{const list=SELL_INTENTS[moment];return list[pick(`${seed}:${moment}`,list.length)];};

/**
 * Her humor (the owner's own chats, 2026-10-11): she teases him ("babe so weird"), pokes fun at herself ("i think im dumb
 * lmao"), exaggerates ("worse than my period, period"), plays up a mix-up ("lmaooo thats a poster"), and brings back a
 * running joke. One kind a turn, rotated; never while he is down, venting or leaving; at her rate, in waves.
 */
export type HumorTactic='tease_him'|'self_deprecate'|'exaggerate'|'play_up'|'inside_joke';
export const HUMOR_INTENT:Record<HumorTactic,string>={
  tease_him:'he is being playful: tease him back about exactly what he said, light and cheeky (roast him a little, never mean)',
  self_deprecate:'be funny about yourself in a relatable way (a little self-roast about what you are doing or how you are), then hand it back to him',
  exaggerate:'answer with a playful exaggeration or a pun about what he said, the way she jokes, short',
  play_up:'there was a mix-up or something absurd: play it up and laugh about it together ("lmaooo"), do not explain it',
  inside_joke:'bring back your inside joke with him, naturally, like it is your thing',
};
/** He laughs or jokes: a laugh word with more than a few words, a laughing emoji, or a playful tone in the scene. */
export const JOKING=/\b(?:lo+l+|lmao+|lmfao+|(?:ha){2,}h?|(?:he){2,}h?|im dead|dying)\b|😂|🤣|💀/i;
export function humorTactic(seed:string,recent:string[],hasJoke:boolean):HumorTactic {
  const order:HumorTactic[]=hasJoke?['inside_joke','tease_him','exaggerate','self_deprecate','play_up']:['tease_him','exaggerate','self_deprecate','play_up'];
  const want=order[pick(`${seed}:humor`,order.length)];
  return recent.at(-1)===`banter:${want}`?order.find(t=>t!==want)!:want;
}

/** What one bubble of hers does in a selling turn. */
export type BubbleRole='react'|'her'|'send'|'tease'|'ask'|'nudge'|'thanks'|'sweet';
export const ROLE_TEXT:Record<BubbleRole,string>={react:'a quick reaction to what he said',her:'something about you (what you are doing, how you feel)',send:'the moment you show him, about him (he got you naughty, he made you do this), never an announcement or the kind of item',
  tease:'a playful tease that makes him want it',ask:'a little question to him',nudge:'nudge him to open it',thanks:'thank him',sweet:'something sweet to him'};

/** A message that only says hello or checks she is there ("hey", "hi babe 😘", "u there?"): his whole turn of these is a greeting. */
export const HELLO_LINE=/^\s*(?:hey+|hi+|hii+|hello+|helo+|yo+|sup|hiya|wassup|whats up|good (?:morning|evening)|(?:hey+|hi+|hello+) (?:babe|baby|beautiful|gorgeous|cutie|sexy|love|there|u|you|girl)|(?:r |are )?(?:u|you) (?:there|up|around)|anyone (?:there|home))[\s!.?,]*(?:\p{Extended_Pictographic}|\s)*$/iu;
/** He says who he is ("i'm Raul", "my name is Mike", "Peter from Poland"): she never asks his name after that. */
const SELF_INTRO=/\b(?:[Mm]y name(?:'?s| is)|[Nn]ame'?s|[Cc]all me|[Ii]'?m|[Tt]his is|[Ii]t'?s)\s+[A-Z][a-z]+\b|^\s*[A-Z][a-z]+ (?:from|here)\b/;
/** He asks about her (her day, what she is up to, how she is): she can talk about herself. */
/** He turns it back to her with a bare "u?" ("im from usa u?", "same, and you?"). */
export const ASKED_BACK=/(?:^|\s)(?:and |what about )?(?:u|you|ya|urself|yourself)\s*\?+\s*$/i;
export const ASKED_HER=/\b(?:wyd|wbu|hbu|what(?:'?s| is| are)? (?:u|you) (?:up to|doing|doin)|how(?:'?s| is| was| are)? (?:ur|your|u|you)\b|how r u|tell me about (?:u|you|urself|yourself)|what do (?:u|you) do|what about (?:u|you))\b/i;
/** What the Brain read in his messages (server/brain.ts). */
export interface TurnBrain {mood?:string;points?:{text:string;kind:string}[];details?:string[];unclear?:boolean;heat?:number;intent?:string;
  requestedContent?:{terms:string[];mediaType:'photo'|'video'|'any'};
  scene?:{act?:string;topic:string;herMood:string;tone:string;hisNeed:string;openThreads:string[];avoid:string}}

/** Question topics she already knows from what he told her (accepted memory facts) or his nickname. */
export function knownTopics(facts:{key:string}[],nickname?:string):string[] {
  const keys=new Set(facts.map(f=>f.key.toLowerCase()));
  return [...(nickname||keys.has('name')?['his name']:[]),...(keys.has('age')||keys.has('noted: age')?['his age']:[]),...(keys.has('job')||keys.has('work')||keys.has('noted: workplace')?['his work']:[]),...(keys.has('city')||keys.has('location')||keys.has('noted: home')?['where he is from']:[])];
}

/** Filler that gives her nothing to work with. */
/** A day item fits the talk when it shares a word stem with what he said or the subject (pre-QA 2026-10-13: the same guitar story
 *  was dropped into 9 of 12 rapport chats, after "cod's fine", "where u from", "what kinda stuff u post"). */
const STEM_STOP=new Set(['that','this','with','just','what','your','have','like','been','about','really','today','earlier','tonight','gonna','wanna','kinda','pretty','some','they','them','then','than','when','where','there','here','from','into','over','after','before','still','much','very','good','nice','cool','yeah','haha','lmao']);
const stems=(t:string)=>new Set(t.toLowerCase().split(/[^a-z']+/).filter(w=>w.length>=4&&!STEM_STOP.has(w)).map(w=>w.slice(0,4)));
export function dayItemFits(item:string,talk:string){const a=stems(item),b=stems(talk);return [...a].some(w=>b.has(w));}
// Only filler ("haha nice", "lol ok"): he let her question go.
const DODGE=/^\s*(?:(?:lol+|lmao+|haha+|ok+|okay|k+|kk|hmm+|cool|nice|wow|same|ya|yeah|yep|yes|no|nah|sure|idk|maybe|nm|nothing|ig|fine|good|true|word)\W*){1,3}$/i;
/** How often each move asks him something (before her recent questions and her own rate are taken into account). */
const ASK_WEIGHT:Record<TalkMove,number>={banter:0.2,dig:0.6,new_topic:0.75,his_photo:0.6,callback:1,clarify:1,care:0.35,her_life:0.25,affection:0.25,context_flirt:0.35,react:0.2,short:0};

export interface TurnInput {
  beat?:Beat;busy:boolean;fanAsked:boolean;lastAsked:boolean;asked:string[];known:string[];fanWords:number;fanText?:string;
  /** Whether each of her last replies asked him something (latest last). */
  recentAsks?:boolean[];
  /** Her last message was her free pic and this is his answer to it. */
  afterFreebie?:boolean;
  /** Her last turn was a post-unlock payoff; favor warm 2-turn aftercare before ramping into the next pitch. */
  afterPayoff?:boolean;
  brain?:TurnBrain;director?:DirectorRead;
  /** The selling moment the funnel is at (server/moves.ts sellMomentOf), when it is one. */
  sell?:SellMomentKey;
  /** The funnel step this reply is at (server/playbook.ts stepOf): picks her shape for that step. */
  step?:FunnelStep;
  /** Her life for this reply (server/life.ts): things she has not told him, news on his threads. */
  life?:{share:{id:string;text:string}[];follow:{id:string;text:string;thread:string}[];
    /** Things from her day she already told him (server/life.ts told log). */
    told?:string[]};
  /** Pre-selected upcoming Script step or Vault PPV (setting/outfit/action) for 3-beat scene foreshadowing. */
  upcomingScene?:{outfit?:string;setting?:string;action?:string;stepName?:string;inScript?:boolean};
}

/** The plan for one turn. Undefined when there is nothing to plan (a scripted beat with a single point). */
export function planTalk(i:TurnInput):TalkPlan|undefined {
  const d=i.director,b=i.brain,seed=d?.seed??`${i.fanText??''}`;
  // Sexting is the session, not one message: inside it a mild line ("show me something more") or a question stays in the heat.
  const sextingNow=(b?.heat??0)>=3||(!!d?.sexting&&((b?.heat??0)>=1||['question','content_request'].includes(b?.intent??'')));
  // A sex scene is going on: she has been sexting him in her last replies, not only one horny message of his (owner flag 2026-10-12:
  // "stop saying ready for round 2, the fan didn't initiate any role play or fucking yet").
  const sexScene=(d?.moves??[]).slice(-4).some(m=>m.includes('sext_back')||m.includes('one_up'));
  // His points, then anything still open from before (his unanswered question, a story he started).
  const scene=b?.scene,answer=[...(b?.points??[]).filter(p=>p.kind!=='other'||p.text.length>12).map(p=>p.text),...(scene?.openThreads??[])].filter((x,k,a)=>a.indexOf(x)===k).slice(0,3);
  const details=(b?.details??[]).slice(0,2);
  const sceneAnchor=i.upcomingScene?[i.upcomingScene.outfit?`wearing ${i.upcomingScene.outfit}`:'',i.upcomingScene.setting?`in/at ${i.upcomingScene.setting}`:''].filter(Boolean).join(' '):'';
  const chatting=!i.busy&&['warm_up','build'].includes(i.beat??'');
  if(!chatting){
    // A scripted beat (selling, support, check-in): its own instruction leads. At a selling moment the Director adds her tactic
    // (her playbook); several points from him are still answered.
    // Right after an unlock while they are sexting, no "thank u babe" (owner flags 2026-10-12): what it did to him, then she leads.
    const missingBio=i.sell==='payoff'?['his name','his age'].find(k=>!i.known.includes(k)&&!i.asked.includes(k)):undefined;
    const bioSlip=missingBio?` After reacting warmly to the unlock, since his guard is down you can casually slip in one sweet, natural line asking ${missingBio==='his name'?'his name (like "wait i dont even know ur name yet haha")':'how old he is (like "wait how old r u btw haha")'} — warm and playful, zero interview tone and zero cold-read guesses`:'';
    const baseHow=i.sell==='payoff'&&sextingNow&&sexScene?'he just unlocked it in the middle of sexting: no thank-you words, stay inside the fantasy; ask how you looked in it ("was my breast good? was my pussy wet for u?") and lead on ("i bet ur rock hard, ready for round 2")'
      // A nudge while they are sexting is part of the sexting (owner flag 2026-10-12: "u gonna see how wet iam or what?").
      :i.sell==='nudge'&&sextingNow?'keep sexting him (explicit, leading, about the sex not the setting) and make the nudge part of it ("u gonna see how wet i am or what?"), never "did u open it"'
      :i.sell?sellIntent(i.sell,seed):'';
    const how=baseHow+bioSlip,shape=i.step?d?.shapes?.[i.step]:undefined;
    if(answer.length<2&&!how&&!shape)return undefined;
    // Her own shape at this step (her drops, payoffs, nudges…) when it is measured: how many bubbles, whether she asks back.
    // Her recipe at this step (one of her most-used sequences in turns that worked), rotated by the seed: bubble by bubble.
    // Her shape decides how many bubbles; when that is two or more, one of her sequences from turns that worked gives each one
    // its job (rotated by the seed, so she never repeats one).
    // A step with too few of her turns for its own shape (haggle: 12) follows her overall bubble mix, never "one per point + 1"
    // (haggle rung 2026-10-12: 3 bubbles vs her 1.7).
    const sampled=shape?sampleMix(shape.mix,seed):d?.bubbleMix?.length?Math.max(answer.length>=2?2:1,sampleMix(d.bubbleMix,seed)):Math.min(5,Math.max(1,answer.length)+1);
    // Her recipes the size she sampled, none when she has no recipe that size (her bubble mix decides the length, not her most
    // common recipe: drop rung, always 3 vs her 2.4).
    const all=i.step&&sampled>=2?d?.recipes?.[i.step]??[]:[],recipes=all.filter(r=>r.roles.length===sampled);
    // On a drop (a PPV or her free pic) she never asks him anything: her caption is flirty and about it (owner flag 2026-10-12).
    const dropping=i.sell==='drop';
    const fit=dropping?recipes.filter(r=>!r.roles.includes('ask')):recipes;
    const recipe=fit.length?fit[pick(`${seed}:recipe`,Math.min(3,fit.length))]:undefined;
    // She asks back at her own rate at this step, even when the recipe has no question (drop rung: bot 0% vs her 28%).
    const askRoll=!!shape&&pick(`${seed}:ask`,100)<Math.round(shape.ask*100);
    const ask=dropping?false:recipe?recipe.roles.includes('ask')||askRoll:askRoll,bubbles=recipe?recipe.roles.length:sampled;
    return {sexScene,answer,intent:how,hit:details,ask,bubbles,line:[answer.length>=2?pointsLine(answer):'',how?`How she sells right now: ${how}.`:'',
      recipe?`Do it the way her turns that worked go, bubble by bubble: ${recipe.roles.map((r,k)=>`${k+1}) ${ROLE_TEXT[r]}`).join(' ')}.`
        :shape||d?.bubbleMix?.length?(bubbles===1?'One bubble, the way she does this.':`About ${bubbles} short bubbles, the way she does this.`):'',ask&&!recipe?.roles.includes('ask')?'End with a little question back to him.':'',
      shape?.words?`Her bubbles here are about ${shape.words} words: keep yours that size, no explaining.`:''].filter(Boolean).join(' '),
      ...(shape||recipe||d?.bubbleMix?.length?{enforce:{ask:false,bubbles:true}}:{})};
  }
  // Never a question right after her own question (owner feedback: question after question reads like an interview).
  // Never a third question in a row. One right after her own is her habit when he answered it (her chats: she follows up 39% of the
  // time in the first turns vs 24% when she had not asked; owner flag 2026-10-12: "need a follow up question to start the convo").
  const recent=i.recentAsks??[],askedTwice=recent.length>=2&&recent.slice(-2).every(Boolean);
  const dodged=DODGE.test(i.fanText??'')||(i.fanWords<=1&&!i.lastAsked);
  // Just his name ("the name is Ryan"): nothing to build a flirt on. A name inside a turn that says more ("im kinda soft tho, im an
  // engineer / im chris") still has something (flag 54, 2026-10-12).
  const onlyIntro=SELF_INTRO.test(i.fanText??'')&&(i.fanText??'').replace(SELF_INTRO,' ').split(/\s+/).filter(w=>w.length>2).length<4;
  const short=dodged||i.fanWords<=3,heated=sextingNow||(b?.heat??0)>=2||(i.beat==='build'&&(b?.heat??0)>=1&&(d?.sessionFlirts??0)>=2);
  const moves=d?.moves??[],last=moves.at(-1)?.split(':')[0],twice=(m:TalkMove)=>moves.length>=2&&moves.slice(-2).every(x=>x.split(':')[0]===m);
  // Rapport give and take (owner QA 2026-10-12: "it's on a questioning streak instead of sharing about herself; it should share a bit
  // about herself to get the guy to open up").
  let rapportShare=false;
  // He flirted or complimented her and she flirts back: her hook stays on his flirt (question review 2026-10-13: "ur eyes and that
  // smile. dangerous combo" → "i like that / so where u from?").
  let flirtBack=false;
  let move:TalkMove,intent='',hit=[...details],topic:Topic|undefined,lifeItem:string|undefined,callback:string|undefined,tactic:FlirtTactic|undefined,humor:HumorTactic|undefined;
  // His reaction to her free pic, or him getting horny early: nothing from her day (pre-QA 2026-10-13: "had me blushing when i took it"
  // then a guitar story).
  const back=d?.returning&&last!=='callback'?d.himFacts?.[0]:undefined;
  const dropDay=()=>{if(!lifeItem)return;const text=[...(i.life?.follow??[]),...(i.life?.share??[])].find(x=>x.id===lifeItem)?.text;lifeItem=undefined;if(text)hit=hit.filter(h=>h!==text);};

  // A "hey" early in the chat: she greets him back the way she opens chats, short, maybe one easy question about him; no story
  // about her day, no new topic, no welcome speech (owner QA 2026-10-12: "it immediately jumps into topics, so unnatural").
  const greeting=(b?.intent==='greeting'||(!!i.fanText?.trim()&&i.fanText.split('\n').every(l=>!l.trim()||HELLO_LINE.test(l))))&&(d?.turns??0)<=4;
  if(greeting){move='react';intent='greet him back the way she opens a chat: short and warm, a little playful, maybe one easy question about him; no story about your day, no new topic, no welcome speech, and never as if you already know him or were thinking about him (you just met)';}
  else if(d?.tier==='timewaster'){move='short';intent='one short, playful bubble; do not chase him with questions or offers, he has to put in some effort';}
  else if(b?.unclear){move='clarify';intent='you did not understand him: say so, short and playful ("huh?", "wut do u mean lol"), nothing else';}
  // Only a photo he really sent ("[sent a photo: …]"): the Brain sometimes tags "show me a pic" as one (tease rung: 18% vs her 1%).
  else if(b?.points?.some(p=>p.kind==='photo'&&/\[sent an? (?:photo|video|pic)/i.test(`${p.text} ${i.fanText??''}`))){move='his_photo';intent='he sent a photo: react to exactly what it shows, and be curious about his world (where he is, what is going on there)';}
  else if(scene?.hisNeed==='leaving'){move='react';intent='he is wrapping up: let him go warmly, in her own way, with a little hook for next time ("dont be a stranger"); never keep him, never sell';}
  else if(['tired','stressed','down'].includes(b?.mood??'')||['vent','reassure'].includes(scene?.hisNeed??'')){
    // His mood when he has one; venting with a neutral mood is venting (the replay had "he seems neutral: care first").
    const why=['tired','stressed','down'].includes(b?.mood??'')?`he seems ${b!.mood}`:scene?.hisNeed==='reassure'?'he needs a little reassurance':'he is venting';
    // Never care twice in a row (ROUND2 1129: 5 of the 9 back-to-back side moves in the 99-job Stacked replay were care while he
    // kept venting): right after her care she stays warm and on exactly what he said, the way a person keeps listening.
    if(last==='care'){move='react';intent=`${why}, and you already comforted him: stay warm and react to exactly what he said, short and real, like you are really listening; no new topic${heated?'':' and nothing flirty'} this turn`;}
    else{move='care';intent=`${why}: care first, in her way ("u need a hug", "hard work pays off", "have u eaten?"), warm and short; no new topic${heated?'':' and nothing flirty'} this turn`;}}
  else if(d?.dueEvents?.length&&last!=='callback'){move='callback';const e=d.dueEvents[0];callback=e.key;hit=[e.value];intent=`ask how something he told you about went: ${e.value} (like you remembered and care)`;}
  // No dated event of his (the Brain saved none on real chats, 2026-11-29): when he is back after a gap, one thing he told her
  // before (his accepted memory facts she has not brought up) is called back; the key is recorded, so it is never asked twice.
  else if(d?.returning&&(d.style==='gfe'||['regular','whale'].includes(d.tier))&&last!=='affection'){move='affection';intent='he is back after a while: show you missed him or thought about him, warm and short, then pick up where you left off';
    if(back){callback=back.key;hit=[...hit,back.value];intent+=`; you remember something he told you before, ask about it like you care: ${back.value}`;}}
  else if(back){move='callback';callback=back.key;hit=[back.value];intent=`he is back: ask about something he told you before, like you remembered it and care: ${back.value}`;}
  // Rapport is done and he has not flirted: she opens the flirt herself, out of what she learned about him (owner 2026-10-12: "then
  // it shifts to flirting topics"); twice at most, a few turns apart. This starts the tease stage (server/rules.ts).
  // Only off something he just shared (owner QA 2026-10-12: right after "the name is Ryan" her flirt came out as a random "or are u the
  // type to head straight to the beach after like me": off topic).
  else if(d&&(i.beat==='build'||i.beat==='warm_up')&&d.rapportDone&&d.sessionFlirts===0&&d.probes<2&&d.turnsSinceProbe>=3&&!dodged&&d.style!=='transactional'&&details.length>0&&!short&&!onlyIntro){
    move='context_flirt';
    // Clearly flirty (owner QA 2026-10-12: "it said it flirts back but I had no idea it was flirting, the flirting is weak").
    // Flirting, not teasing (owner QA 2026-10-12: "picturing u with a fishing rod trying to look all tough" was "teasing, not really a
    // flirt; it needs to flirt harder"): she lets him feel she is into him.
    intent=`flirt with him, not just tease: let him feel you are into him. Build it out of what he just told you${details.length?` (${details.join(', ')})`:''}: compliment him (his looks, his body, his vibe) and add a bold suggestive double meaning about him or the two of you (he fishes → "bet u look so good out there in the sun… id let u reel me in 😏"; he does construction → "so ur strong huh 😏 bet u could pick me up easy"), never explicit and never making fun of him${d.style==='gfe'?'; the sweet version: how into him you are, a little shy':''}. If he flirts back, take it further next time`;
  }
  // He is joking or the chat is playful (and he is not down or leaving): banter, one of her kinds of humor, in waves.
  // (Only when he clearly laughs, three times in ten: her own mix already draws banter at her rate. Rungs 1–2: banter 27–33% of
  // the bot's moves against her 7–9%.)
  else if(JOKING.test(i.fanText??'')&&(i.fanWords>=3||/😂|🤣|💀/.test(i.fanText??''))&&(b?.heat??0)<2&&!twice('banter')&&last!=='banter'&&pick(`${seed}:joke`,10)<3){
    move='banter';tactic=undefined;
    const kind=humorTactic(seed,moves,!!d?.jokes?.length);humor=kind;
    intent=kind==='inside_joke'?`${HUMOR_INTENT.inside_joke}: ${d!.jokes!.at(-1)}`:HUMOR_INTENT[kind];
  }
  else if(i.afterPayoff&&i.beat==='build'){move=last==='affection'?'react':'affection';intent=sextingNow?'post-unlock aftercare (second beat after his unlock): react warmly and playfully to what he just said inside the vibe, make him feel wanted without thanking him for buying or rushing straight into a new pitch':'post-unlock aftercare (second beat after his unlock): stay warm, sweet, and playful with him on what he just said, make him feel good without thanking him for buying or rushing straight into a new pitch';}
  else if(d?.style==='transactional'&&i.beat==='build'){move='react';intent=b?.requestedContent?.terms?.length?'react with a flirty edge that keeps him interested; no getting-to-know questions':'he is straight to the point: tease him playfully and ask one quick kink/preference question (like "hehe bold… wat kinda spicy stuff u into?" in your own words); ZERO getting-to-know bio interrogation';}
  // The build-up to a drop (her tease turns, 190 in her chats): she reacts to his flirting about 40% of the time, and just as often
  // tells him what she is up to (a picture in his head), flirts off the moment or jokes; never the same move twice in a row.
  // When he is explicit (heat 3) the build-up is sexting, not a scene from her day (owner QA 2026-10-12: "wtf is shower?").
  else if(i.step==='tease'&&(heated||(b?.heat??0)>=1)&&!sextingNow){
    // (No banter in the draw: a clear laugh already brings it at about her 7%; tease rung round 5 had it at 33%.)
    // Her own tease mix when it is measured (2026-11-29: the fixed draw gave her_life 24% against her 15%), never the same
    // side move twice, react at most REACT_RUN times in a row; without her chats the old draw.
    const order:TalkMove[]=['react','react','react','her_life','her_life','context_flirt'],want=order[pick(`${seed}:tease`,order.length)];
    const mixed=i.step&&d?.shapes?.[i.step]?.moves?heatVariety(i,seed,moves,TEASE_POOL)??'react':undefined;
    move=mixed??(want===last&&want!=='react'?'react':want);
    if(move==='react'){tactic=flirtTactic(i.fanText??'',b?.heat??0,i.beat,moves);intent=`he is flirting: ${TACTIC_INTENT[tactic]}; react to exactly what he said, no topic change`;}
    else if(move==='her_life')intent=sceneAnchor
      ?`tell him what you are up to right this moment anchored to this exact scene (${sceneAnchor}${i.upcomingScene?.inScript?', continuing this active script room/moment':''}) so he pictures you there, playful and subtle; plant the seed without announcing content or prices, and NEVER invent a different room or outfit`
      :'tell him what you are up to right this moment in a way that makes him picture you (getting ready, just out of the shower, trying something on), playful; a hint of what is coming, without describing it or offering it; about this moment, never a random fact or hobby';
    else if(move==='context_flirt')intent=sceneAnchor
      ?`flirt off what he just said, one step bolder than him, subtly pulling the vibe toward your scene right now (${sceneAnchor}) without announcing content or prices; no topic change`
      :'flirt off what he just said or the moment, one step bolder than him, a playful double meaning; no topic change';
    else if(move==='affection')intent='something sweet and a little flirty about him or how he makes you feel, short and real; no topic change';
    else{const kind=humorTactic(seed,moves,!!d?.jokes?.length);humor=kind;intent=kind==='inside_joke'?`${HUMOR_INTENT.inside_joke}: ${d!.jokes!.at(-1)}`:HUMOR_INTENT[kind];}
  }
  // While they are sexting she always leads the scene: a variety move (a flirt off his words, banter, her life) let a compliment
  // mid-sex ("ur really good at this") get "lol u know i try" with nothing next (owner flag 2026-10-12: "it suppose to lead").
  else if((heated||((b?.heat??0)>=1&&(HINT.test(i.fanText??'')||OPEN_DOOR.test(i.fanText??''))))&&!heatVariety(i,seed,moves)){
    move='react';tactic=flirtTactic(i.fanText??'',sextingNow?3:b?.heat??0,i.beat,moves);
    // Sexting: she leads; "react to exactly what he said" made her mirror him (owner flag 2026-10-12: "it needs to initiate and lead now").
    intent=tactic==='sext_back'?`${TACTIC_INTENT.sext_back}; at most one short reaction to what he said, then take the lead: the next thing you do to him or make him do (a new act or position), so he follows you`
      :`he is flirting: ${TACTIC_INTENT[tactic]}; react to exactly what he said, no topic change`;
    // A question in the middle of sexting is answered in character (owner flag 2026-10-12: a pregnancy question got "technically the
    // risk is lower… im not a doctor"; she would say "damn i want ur babies").
    if(sextingNow&&b?.intent==='question')intent+='; he asked something: answer in character, turned on and playful ("damn i want ur babies" energy), never facts, advice or "im not a doctor"';
    // The scene tracker (flag audit 2026-10-12): where they are, and one act further, never skipping ("we only kissed, we haven't
    // started fucking yet"); when he jumped ahead she follows him there, slowly; no setting or scenery, the act itself.
    if(tactic==='sext_back'){const act=b?.scene?.act??'none',k=ACT_ORDER.indexOf(act);
      if(k>=1){const next=k>=ACT_ORDER.indexOf('sex')?act:ACT_ORDER[k+1];intent+=`; the scene right now: ${ACT_TEXT[act]??act}${next!==act?`; take it one step further, to ${ACT_TEXT[next]}, and no further`:'; stay in it and make it hotter, never skip ahead'}; describe what you do and feel, never the room or the setting`;}}
  }
  else if(heated||((b?.heat??0)>=1&&(HINT.test(i.fanText??'')||OPEN_DOOR.test(i.fanText??'')))){
    // About a third of her heated replies are not a straight reaction (heated rung 2026-10-12, her heated chats: her life 15%,
    // banter 9%, a flirt off his words 8%, affection 5%; the bot reacted every time and read as repetitive).
    const v=heatVariety(i,seed,moves)!;move=v;
    intent=v==='her_life'?'stay in the heat, but share one small real thing about you right now (what you are wearing, lying in bed, what he is doing to you), tied to what he said'
      :v==='banter'?'stay flirty but tease him playfully about exactly what he said, a little cheeky, then keep the heat going'
      :v==='affection'?'a sweet, intimate moment in the heat: how he makes you feel, short and real, then keep it going'
      :'flirt off exactly what he said with a playful double meaning, one step bolder than him';
    // Mid-sexting her other moves still lead the scene (owner flag 2026-10-12: "it suppose to lead"): explicit, then her next move.
    if(sextingNow)intent+='; keep it explicit like her own heated lines, then take the lead: the next thing you do to him or make him do, so he follows you; never stall him';
  }
  else{
    const depth=d?.thread?.depth??0,limit=(d?.style==='gfe'?3:2)+pick(`${seed}:depth`,2);
    const lifeOk=!!(i.life?.follow.length||i.life?.share.length)&&last!=='her_life';
    // She shares when the moment calls for it, never on a dice roll (owner 2026-10-13: "like a brain decide it… dont ground it in
    // Math"): he asked about her, something from her day fits what he said, or there is news on something he already heard about.
    const fitsDay=lifeOk&&!!i.life?.share.some(x=>dayItemFits(x.text,`${i.fanText??''} ${scene?.topic??''}`));
    // Her own move mix at this step (her playbook) picks the default move, so she reacts, shares, jokes and changes topic as often
    // as she really does (rapport: react 40%, new topic 8%). The old "dig two or three times, then a new topic" changed the subject
    // far more often than she does ("random but…" read as abrupt to the judge, rungs 1 and 2). Without her chats: the old order.
    const herMix=i.step?d?.shapes?.[i.step]?.moves:undefined;
    // Getting to know him (owner 2026-10-12: "ask questions / stuff for the fan to talk, along with her talk occasionally; the sole
    // goal is getting to know the fan"): until rapport is done she digs into what he tells her or opens a topic about him, and
    // shares a bit of herself when the moment calls for it (owner 2026-10-13, "her real rhythm", decided by the moment, not dice).
    const knowing=!!d&&!d.rapportDone&&i.beat==='warm_up'&&!heated;
    // Never a story about her day on his first turns (opener check 2026-10-12: "lounging on my couch with iced tea", "rearranging my
    // plants" on his first message read as off-topic): from his third turn, or when he asks about her.
    const shareOk=(d?.turns??0)>=3||ASKED_HER.test(i.fanText??'');
    // His first two turns: react to what he said, and the question follows from it (how he found her, what he is up to).
    // Tease stage (she opened the flirt or he warmed up): she keeps flirting, about every other reply (owner QA 2026-10-12: the
    // flirting was too weak to notice).
    const teasing=i.beat==='build'&&!heated&&!!d?.rapportDone;
    // He flirts while they are still getting to know each other (heat 1: "i love ur look and body", "my typical day is with u"):
    // she flirts back first, then the question (owner flags 2026-10-12: "hes clearly flirting, why go off topic?"; a side move
    // brought "the breeze at the beach" and "u just scrolling til u find me").
    const flirtedAt=knowing&&(b?.heat??0)>=1;
    const drawn=flirtedAt?'flirt_back':knowing&&(d?.turns??0)<=2?'react':knowing?(shareOk&&last!=='her_life'&&(ASKED_HER.test(i.fanText??'')||ASKED_BACK.test(i.fanText??'')||fitsDay)?'her_life':!short&&(details.length>0||depth>0)&&depth<limit&&!twice('dig')?'dig':last==='new_topic'?'react':'new_topic')
      :teasing&&last!=='context_flirt'&&pick(`${seed}:teaseflirt`,2)===0?'context_flirt':herMix?drawMove(herMix,seed,{dig:!short&&(details.length>0||depth>0)&&!twice('dig'),topic:last!=='new_topic',again:last,reacts:reactRun(moves)}):undefined;
    if(drawn==='flirt_back'){move='react';flirtBack=true;intent='he is flirting with you: flirt back a little first, playful and warm (a cheeky compliment back or a wink: "lol handsome man", "we will get to that 😏"), on exactly what he said; if he asks for something (a kiss, a cuddle, to see you) play along in kind with a tease, never comment on his flirting from the outside; no new topic, nothing he did not say';}
    else if(drawn==='react'){move='react';intent='react to what he said like a real girl texting: your own take, a feeling or a little tease; stay on what he said, no new topic';}
    else if(drawn==='banter'){move='banter';const kind=humorTactic(seed,moves,!!d?.jokes?.length);humor=kind;intent=kind==='inside_joke'?`${HUMOR_INTENT.inside_joke}: ${d!.jokes!.at(-1)}`:HUMOR_INTENT[kind];}
    else if(drawn==='context_flirt'){move='context_flirt';intent=teasing
      ?`flirt with him, not just tease: show you are into him, a compliment about him and a bold suggestive double meaning built on what he just said${details.length?` (${details.join(', ')})`:''}, one step bolder than last time, never explicit`
      :`a light, playful flirt built on what he just said${details.length?` (${details.join(', ')})`:''}: a compliment with a wink or a double meaning, never explicit`;}
    else if(drawn==='affection'){move='affection';intent='something sweet about him or how talking to him makes you feel, short and real';}
    else if(drawn==='short'){move='short';intent='one short, natural reaction, the way she sometimes just answers in a word or two';}
    else if(drawn==='her_life'&&knowing){move='her_life';rapportShare=true;
      // One thing from her day, picked here (owner flag 58, 2026-10-12: "it takes two facts at once": shown her whole day, the
      // writer put gaming and a guitar song in one bubble). The writer sees only this one from her day.
      // Only one that connects (news on a thread he already knows always does); otherwise something true about her, no day item.
      const one=lifeOk?i.life!.follow[0]??i.life!.share.find(x=>dayItemFits(x.text,`${i.fanText??''} ${scene?.topic??''}`)):undefined;if(one){lifeItem=one.id;hit=[...hit,one.text];}
      intent=`share one small thing about yourself that connects to what he just said (your own studies or work, a similar experience, your take on it), from what is true about you, so he opens up too; never an errand, a purchase or a random object, and never the same subject you already talked about${one?`. From your day, the one thing you may use if it fits: ${one.text}. One thing only`:''}`;}
    else if(drawn==='her_life'&&(teasing||!lifeOk)){move='her_life';intent=teasing?(sceneAnchor?`share one small flirty detail about you right now anchored to this exact scene (${sceneAnchor}) so he pictures you there; never invent a different room or outfit and never announce content`:'share one small thing about you right now that is a little flirty (what you are wearing, lying in bed, just out of the shower), tied to what you two are talking about; never a random errand or object'):'share one small, real thing about you right now (what you are doing, eating or watching), short and honest, tied to what you two are talking about';}
    else if((!drawn||drawn==='dig')&&!short&&depth<limit&&!twice('dig')){
      move='dig';
      intent=`dig into his thing: react to his most specific detail${details.length?` (${details[0]})`:''} like you really listened, in a few words`;
    }else if(drawn!=='new_topic'&&lifeOk&&(drawn==='her_life'||i.life!.follow.length||fitsDay)){
      const follow=i.life!.follow[0],item=follow??i.life!.share.find(x=>dayItemFits(x.text,`${i.fanText??''} ${scene?.topic??''}`))??i.life!.share[0];move='her_life';lifeItem=item.id;hit=[...hit,item.text];
      intent=`share one thing from your day, short and honest, in your own words: ${follow?`news on something he already knows about (${follow.thread}): ${follow.text}`:item.text}`;
    }else if(scene?.hisNeed==='bored'&&scene.topic&&last!=='new_topic'){
      // He went quiet on it ("cool", "ok"): a person bridges from what they were talking about, not a random question.
      move='new_topic';intent=`he gave you little on ${scene.topic}: react lightly, then bridge from it to something that connects (your own take, a related little story, or a playful turn), the way a real girl keeps it going`;
    }else if(last==='new_topic'){
      // Never a new topic twice in a row (ROUND2 1129: the other 4 back-to-back side moves in the replay): she reacts to what he
      // said this time, and the question rule below still gives him something easy to answer.
      move='react';intent='react to what he said like a real girl texting: your own take, a feeling or a little tease; stay on it, no second new topic in a row';
    }else{
      topic=d?nextTopic({beat:i.beat as 'warm_up'|'build',style:d.style,used:d.topics??[],lastKind:d.lastTopicKind,hour:d.hour,seed,turn:d.turns,done:[...i.asked,...i.known,...(SELF_INTRO.test(i.fanText??'')?['his name']:[])],rapportDone:d.rapportDone,early:(d.turns??0)<20,warm:d.sessionFlirts>0||d.probes>0,himFacts:d.himFacts??[]}):undefined;
      move='new_topic';
      intent=topic?`${short?'he gave you little, so':'the thread is used up:'} react in a few words, then change the subject the way a real girl does ("sooo", "random but", "wait")${topic.share?`: share ${topic.share}`:''}`
        :'react to him in a few words, then change the subject to something light and easy he can answer';
    }
  }
  // Horny early, still in rapport: a little tease, no sexting yet, then back to getting to know him (owner flag 2026-10-12).
  // Not back to questions right after (owner flag 2026-10-12: "she clearly flirts, but why bring back the questions?").
  const hornyEarly=i.beat==='warm_up'&&(b?.heat??0)>=2&&move!=='care';
  if(hornyEarly||(i.afterFreebie&&!i.busy))dropDay();
  // No quoted lines here (test round 2026-10-13: "i might get u rock hard" was pasted into 3 chats, once after he talked about
  // music, and she then asked "wat u mean rock hard"): the writer says it in her words, built on what he said.
  if(hornyEarly)intent=b?.requestedContent?.terms?.length?'he is getting horny early: answer what he said with a little suggestive tease built on his own words (never explicit), and playfully hold him off for now in your own words; no sexting yet, and no getting-to-know question in this reply':'he is getting horny early: answer what he said with a little suggestive tease built on his own words (never explicit), playfully hold him off for now, and ask one quick kink/preference question (like "hehe bold… wat kinda spicy stuff u into?" in your own words); no sexting yet, and no getting-to-know question in this reply';
  // Whatever the move, a question in the middle of sexting is answered in character, never with facts or advice.
  if(sextingNow&&b?.intent==='question'&&!intent.includes('answer in character'))intent+='; he asked something: answer in character, turned on and playful ("damn i want ur babies" energy), never facts, advice or "im not a doctor"';
  // Ask or not: the move's own pull, her rate, never three in a row, always when he gave nothing to answer.
  // Her question rate at this step when measured (her openers ask more than her heated replies), else overall, else a third.
  const stepShape=i.step?d?.shapes?.[i.step]:undefined;
  const rate=typeof d?.askEnd==='number'?Math.min(1,Math.max(0,d.askEnd)):stepShape?Math.max(0.1,stepShape.ask):d?.askRate??0.35;
  // Each move's pull, scaled so that over her own move mix at this step she asks at her own rate (tease: 18%; the flat scale gave 0%).
  const pull=stepShape?.moves?Object.entries(stepShape.moves).reduce((a,[m,w])=>a+w*(ASK_WEIGHT[m as TalkMove]??0.3),0):0.55;
  // He answered her question: a follow-up comes more often (her chats: about 1.6× her usual rate; owner flag 2026-10-12).
  const followUp=i.lastAsked&&!dodged?1.6:1;
  let ask=move==='clarify'||move==='callback'?true:askedTwice?false:pick(`${seed}:ask`,100)<Math.round(Math.min(0.95,ASK_WEIGHT[move]*rate*followUp/Math.max(0.15,pull))*100);
  // (A short reply with a new topic no longer forces a question: she often shares something instead; rapport rung round 2 had her
  // asking 43% of the time against her real 27%. The move weights are scaled by her rate over the usual mix, about 0.55.)
  if(move==='short')ask=false;
  // Early rapport: she keeps it going (owner QA 2026-10-12, three flags: "need a follow up question to start the convo", "need to
  // follow up with a question to keep the conversation going", "that's it? it needs to elaborate or ask the fan a question"): in
  // his first turns she answers and turns it back to him ("hbu?"). In rapport every reply ends on a hook, a question or a new
  // topic, even after her own questions (owner 2026-10-12, Josh chat: "asking way too few questions; at the rapport stage
  // questions and topics are fine to build rapport"); the "never three in a row" limit applies after rapport.
  const early=!heated&&(i.beat==='warm_up'||(d?.turns??99)<=5);
  // Every rapport reply hands it back to him, her share turns and short reactions too (pre-QA auto fans 2026-10-12: 8 of 161
  // replies ended flat, "awww / thank u hehe", "miami born n raised", a guitar story; owner flags 1, 3, 9–11, 13, 14: "where are
  // the questions"). A short reaction becomes a quick reaction plus one easy question.
  if(early&&move==='short'){move='react';intent='a quick, warm reaction to what he said';}
  // His answer to her free pic (test round 2026-10-13: he said "damn" and she went on about games): she takes his reaction,
  // flirty and a little proud, and hints there is more; no question, no new topic, nothing offered or priced.
  if(i.afterFreebie&&!i.busy){move='react';tactic=undefined;humor=undefined;intent='he is reacting to the pic you just sent him: take his reaction, flirty and a little proud (what it does to him, how you felt taking it), and hint there is more where that came from; no question, no new topic, never offer or name a price';ask=false;}
  if(early&&!i.afterFreebie&&!['clarify','care'].includes(move))ask=true;
  if(hornyEarly)ask=!b?.requestedContent?.terms?.length&&!askedTwice;
  if(d?.style==='transactional'&&i.beat==='build'&&!b?.requestedContent?.terms?.length&&!askedTwice)ask=true;
  // He gives her nothing (owner 2026-10-12: "if the fan is cold, 1 word reply, then it includes a question to advance the
  // conversation"): she carries the chat, a quick reaction and one easy question, never the one-word move. When he has let her last
  // two questions go, she switches angle instead of a third: a tease or a share that ends on a light hook, questions again once he
  // engages. Not while he leaves, vents (care), sexts, or for a time waster (she does not chase him).
  const dry=i.fanWords<=3&&!heated&&!sextingNow&&!i.afterFreebie&&scene?.hisNeed!=='leaving'&&d?.tier!=='timewaster'&&!['care','clarify','callback'].includes(move??'');
  // Only when he really let her questions go: in rapport a short answer to her question ("cod's fine", "run n gun") or a question
  // of his own ("sooo where u from?") is him playing along, and she keeps it going with one more (pre-QA 2026-10-13: 7 of 8 flat
  // rapport replies came from this switch).
  const switchAngle=dry&&askedTwice&&!i.fanAsked&&(!early||dodged);
  if(dry&&!switchAngle){if(move==='short'){move='react';intent='a quick, warm reaction to what he said';}ask=true;}
  if(switchAngle){ask=false;if(move!=='her_life'&&move!=='banter'){move='banter';intent='he has not picked up her last questions: switch angle, no question this time; a playful tease about him or a little share about her day that he will want to react to, ending on a light hook';}}
  const kinkAsk=(hornyEarly||(d?.style==='transactional'&&i.beat==='build'))&&!b?.requestedContent?.terms?.length;
  const question=kinkAsk?'one quick, playful kink/preference question (like "hehe bold… wat kinda spicy stuff u into?" in your own words), never explicit and no getting-to-know bio questions':dry&&!switchAngle?'one easy question he can answer in a word or two (either/or, or playful) that moves the chat forward':move==='dig'?'one question about it that goes a bit deeper (how it went, what it is like, why)'
    :move==='new_topic'?topic?`ask him ${topic.ask}${short?' (easy to answer in a word)':''}`:'one easy question'
    :move==='his_photo'?'one curious question about it'
    // After his flirt or compliment: a flirty hook on it, never a getting-to-know question (question review 2026-10-13: "ur so hot"
    // → "what u up to tonight?", "u should come visit" → "what r u up to tonight anyways").
    :flirtBack||move==='context_flirt'?'one flirty hook about what he just said to you: a playful question or a dare on his flirt ("oh yeah? what else u like 😏"), never a getting-to-know question'
    // Rapport: one real question that grows out of what he said (question review 2026-10-13: "where u from" 8 times as a default,
    // "u chillin too?" right after he said he was): the curious follow-up of a girl who listened.
    :(d?.turns??99)<=2&&!heated?'one easy question that follows from exactly what he just said, never his name, never "what u up to" when he already said, never his own words back as a question'
    :(i.beat==='warm_up'||(d?.turns??99)<=5)&&!heated?'ONE real question that grows out of what he just said (his thing, his words: a curious follow-up); only if he gave you nothing to follow, a new easy question about him. Never "where u from" or "what u up to" as a default, never something he already told you, never his own words back as a question'
    // Sexting: after her own explicit line, a dirty question about him ("how hard r u rn?"), never a tease of what she might do.
    :tactic==='sext_back'||(b?.heat??0)>=3?'one dirty question about him right now, after your own explicit line (how hard he is, what he would do next), never a tease of what you might do':'one easy question back to him';
  const shareFirst=move==='her_life'||(move==='new_topic'&&!!topic?.share);
  // How many bubbles: her own mix when it is measured (38% of her turns are one bubble), else from what the turn holds.
  const fromTurn=Math.max(1,Math.min(5,answer.length+(move==='short'||move==='clarify'?0:1)+(shareFirst?1:0)+(ask&&move!=='clarify'&&move!=='callback'?1:0)));
  const mix=stepShape?.mix??d?.bubbleMix;
  const sampled=mix?sampleMix(mix,seed):undefined;
  // He asked her something early on: her answer, then the question back (two bubbles), like "yeah part time, interior design" /
  // "how about u? what do u do for work?".
  // In rapport, one thought per bubble, up to three (owner flag 2026-10-12, "it needs to space things out": a reaction, a thank-you
  // and a compliment crammed into one bubble; "ohhhh u were scrollin instead of workin / lol i know im hot / i bet ur cute too :)").
  const bubbles=move==='short'||move==='clarify'?1:greeting?Math.min(2,sampled??fromTurn):early?Math.max(sampled??1,Math.min(3,fromTurn)):sampled??fromTurn;
  const line=[
    answer.length?pointsLine(answer):'',
    `Then: ${intent}.`,
    hit.length?`Use: ${hit.join('; ')}.`:'',
    ask?(move==='clarify'||move==='callback'?'':`Ask him ${question}.`):'No question this time: end on a reaction, a tease or something about you (he can still answer that).',
    bubbles===1?'One bubble (she often answers with just one): a full thought the way she writes one, not a clipped one-liner.':`About ${bubbles} short bubbles, one thought each, the way she texts.`,
    stepShape?.words?`Her bubbles here are about ${stepShape.words} words: keep yours that size, messy and casual, no explaining.`:'',
  ].filter(Boolean).join(' ');
  // The scene in plain words first: what they are on, the tone, what he needs, her mood (it carries over), what not to do.
  const sceneLine=scene?[scene.topic?`You two are talking about ${scene.topic}`:'',scene.tone!=='casual'?`the chat feels ${scene.tone}`:'',`he wants ${({chat:'to chat',vent:'to vent about his day',flirt:'to flirt',attention:'attention from you',reassure:'reassurance',buy:'to see or buy something',bored:'something more interesting',leaving:'to wrap up'} as Record<string,string>)[scene.hisNeed]??'to chat'}`,
    scene.herMood!=='neutral'?`you have been ${scene.herMood} in this chat: stay in that mood unless he changes it`:'',scene.avoid?`don't: ${scene.avoid}`:''].filter(Boolean).join('; '):'';
  return {sexScene,carry:dry&&!switchAngle,move,answer,intent,hit,ask,bubbles,topic:topic?.id,topicKind:topic?.kind,lifeItem,callback,tactic:tactic??(humor as FlirtTactic|undefined),line:`This turn (the Director's plan, in your own words): ${sceneLine?`${sceneLine}. `:''}${line}`,
    enforce:{ask:d?.askRate!==undefined||!!stepShape,bubbles:!!mix}};
}
/** A bubble count drawn from her mix (shares for 1..5+), the same for the same seed. */
/** Moves the Director can draw from her mix by default; the rest (care, clarify, his photo, a callback) need their moment. */
const DRAWABLE=new Set<TalkMove>(['react','dig','new_topic','her_life','banter','context_flirt','affection','short']);
/** One of her moves at her own rates (the same for the same seed): no dig without something to dig into, no new topic or the same
 *  joke twice in a row. */
export function drawMove(mix:Record<string,number>,seed:string,can:{dig:boolean;topic:boolean;again?:string;reacts?:number}):TalkMove|undefined {
  const options=Object.entries(mix).filter(([m,w])=>w>0&&DRAWABLE.has(m as TalkMove)&&(m!=='dig'||can.dig)&&(m!=='new_topic'||can.topic)&&!(m!=='react'&&m===can.again)&&!(m==='react'&&(can.reacts??0)>=REACT_RUN));
  const total=options.reduce((a,[,w])=>a+w,0);if(!total)return undefined;
  let roll=pick(`${seed}:draw`,1000)/1000*total;
  for(const [m,w] of options){roll-=w;if(roll<0)return m as TalkMove;}
  return options.at(-1)![0] as TalkMove;
}
function sampleMix(mix:number[],seed:string):number {
  const roll=pick(`${seed}:bubbles`,1000)/1000;
  return 1+Math.max(0,mix.findIndex((_,k)=>mix.slice(0,k+1).reduce((a,b)=>a+b,0)>roll));
}

const pointsLine=(answer:string[])=>answer.length===1?`He said: "${answer[0]}". Answer it first (talk to him, never about him: no "he said").`
  :`He said ${answer.length} things: ${answer.map((a,k)=>`${k+1}) "${a}"`).join(' ')}. Answer the ones that need it, in order, in as few bubbles as she would (she often covers two things in one). Talk to him, never about him (no "he said"). React in your own words: never repeat his words back as a question, and never say he did something he did not tell you (how he found you, what he was doing); a compliment gets a short reaction, not a question. A joke only when it plays on what he really said, never on a detail he did not give.`;
/** Her react runs in her own chats (2026-11-29, 521 runs): 97% are 4 or shorter. */
export const REACT_RUN=4;
/** How many of her last moves in a row were reactions. */
const reactRun=(moves:string[])=>{let n=0;for(const m of [...moves].reverse()){if(m.split(':')[0]!=='react')break;n++;}return n;};
type Variety='her_life'|'banter'|'affection'|'context_flirt';
const HEAT_POOL:readonly Variety[]=['her_life','banter','affection','context_flirt'];
const TEASE_POOL:readonly Variety[]=['her_life','context_flirt','affection','banter'];
/** In heated chat (and the tease build-up) she reacts or makes one of her other moves at her own weights at this step (heated:
 *  react 29%, a flirt off his words 20%, affection 12%, banter 11%, her life 11%). Undefined: she reacts. Never the same side move
 *  twice in a row; after REACT_RUN reactions in a row, a side move. (Until 2026-11-29 a side move came a third of the time, only
 *  right after a react and never while sexting: live Stacked replies were 65% react against her 29% heated.) */
function heatVariety(i:TurnInput,seed:string,moves:string[],poolOf:readonly Variety[]=HEAT_POOL):Variety|undefined {
  const mix=i.step?i.director?.shapes?.[i.step]?.moves:undefined;if(!mix)return undefined;
  const last=moves.at(-1)?.split(':')[0];
  const streak=reactRun(moves);
  const pool=poolOf.filter(m=>m!==last).map(m=>[m,mix[m]??0] as const).filter(([,w])=>w>0);
  const side=pool.reduce((a,[,w])=>a+w,0);if(!side)return undefined;
  const react=streak>=REACT_RUN?0:mix.react??0;
  let roll=pick(`${seed}:heatpick`,1000)/1000*(react+side);if(roll<react)return undefined;roll-=react;
  for(const [m,w] of pool){roll-=w;if(roll<0)return m;}
  return pool.at(-1)![0];
}
