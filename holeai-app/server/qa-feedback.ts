// Owner QA in the Playground (owner 2026-10-12: "add the flag buttons & like button so I could easily flag stuff"): 👍 or 🚩 on
// one of her replies, saved with a snapshot of what was behind it (his turn, the Brain's read, the Director's move, the policy's
// reasons, the chat around it), so a fix lands on the layer that owns the problem without asking the owner again. Every flag
// becomes a regression case; "what I'd send" is her own line for that moment. tools/eval/flags.ts reads them.
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import {stepOf,type PlayExample} from './playbook.ts';
import type {TalkMove} from './talk.ts';
import {STAGE_LABELS,type Conversation,type Creator,type Job,type QaFeedback,type ReplyInfo} from '../shared/types.ts';

export function qaFeedback(engine:Engine,conv:Conversation,b:{jobId:string;kind:'like'|'flag';tags:string[];note?:string;better?:string}):QaFeedback {
  const job=engine.store.get<Job>('job',b.jobId);
  if(!job||job.conversationId!==conv.id)throw new Error('That reply is not in this chat');
  const all=engine.messages(conv.id),mine=all.filter(m=>m.jobId===job.id);
  if(!mine.length)throw new Error('That reply was not sent');
  const first=all.findIndex(m=>m.id===mine[0].id),last=all.findIndex(m=>m.id===mine.at(-1)!.id);
  // His turn number: his messages until she replies are one turn (server/ledger.ts).
  let turn=0;for(let i=0;i<first;i++)if(all[i].role==='fan'&&(i===0||all[i-1].role!=='fan'))turn++;
  const d=job.decision,o=job.brain?.output,offer=mine.at(-1)!.offer,cfg=engine.creatorFor(conv).config;
  const note=b.note?.trim(),better=b.better?.trim();
  return {id:job.id,conversationId:conv.id,creatorId:conv.creatorId,jobId:job.id,kind:b.kind,source:conv.playground?'playground':'live',tags:b.tags,...(note?{note}:{}),...(better?{better}:{}),at:engine.now(),
    snapshot:{turn,bubbles:mine.map(m=>m.content),
      ...(offer?{offer:{price:offer.price,...(offer.origin?{origin:offer.origin}:{}),items:offer.media.map(m=>m.name||m.id)}}:{}),
      stage:d?.stage,beat:d?.beat,move:job.talkMove,tactic:job.talkTactic,
      ...(o?{brain:{intent:o.intent,heat:o.heat,engagement:o.engagement,offerInterest:o.offerInterest,mood:o.mood}}:{}),
      reasons:d?.reasons??[],
      chat:all.slice(conv.playground?0:Math.max(0,last-39),last+1).map(m=>({role:m.role==='fan'?'fan' as const:'her' as const,text:m.content})),
      settings:{aggro:cfg.aggroMult,pacing:cfg.pacing}}};
}

/** A line in "what I'd send" that is a note to us, not a message to him ("the reply is good but needs…", "for example:"). */
// Lines about him or the bot (he, his, the fan, PPV, should) are notes: a message to him says "u".
const NOTE_LINE=/^(?:for example|for ex|e\.?g\.?|example|like|continue|keep)\b|:\s*$|\b(?:the reply|reply (?:is|are)|replies|follow ?up questions?|should|suppose(?:d)? to|needs? (?:a|to|more)|the bot|the ai|the fan|ppv|he'?s|hes|he|his|him|cause he|it need)\b/i;
/**
 * The owner's QA as her own examples (plan 3g.8): "what I'd send" on a flag is her line for that moment and goes first for that
 * funnel step and move (worked 1); a liked reply is next (0.95). His turn before the reply is the fan side.
 */
export function ownerExamples(store:Store,creatorId:string):PlayExample[] {
  // The owner's QA is his voice for every creator he runs (owner 2026-10-12: "yes update that widely"; all of it had been on his
  // test creator, so Scarlett had none): feedback on any creator's chats counts for all of them, her own first. A line that names
  // another creator's private details (her name, her VIP handle) stays with that creator.
  const creators=store.all<Creator>('creator');
  const privateWords=(id:string)=>{const c=creators.find(x=>x.id===id);if(!c)return [];
    return [c.name.split(/\s+/)[0],c.config.creatorName?.split(/\s+/)[0],c.config.vipPage?.handle?.replace(/^@/,'')].filter((w):w is string=>!!w&&w.length>=3).map(w=>w.toLowerCase());};
  const others=new Map<string,string[]>();
  return store.all<QaFeedback>('qa_feedback').flatMap(f=>{
    const s=f.snapshot,her=f.kind==='flag'?(f.better??'').split(/\n+/).map(l=>l.trim()).filter(l=>l&&!NOTE_LINE.test(l)):s.bubbles;
    if(!her.length||(f.kind==='flag'&&!f.better))return [];
    const own=f.creatorId===creatorId;
    // PKG5 1130 (Vincent approved, Nov 30; replaces the Oct 12 "update that widely"): each model's writer sees only her own lines.
    if(!own)return [];
    if(!own){if(!others.has(f.creatorId))others.set(f.creatorId,privateWords(f.creatorId));
      const words=others.get(f.creatorId)!;if(her.some(l=>words.some(w=>new RegExp(`\\b@?${w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')}\\b`,'i').test(l))))return [];}
    const fan:string[]=[];for(let k=s.chat.length-s.bubbles.length-1;k>=0&&s.chat[k].role==='fan';k--)fan.unshift(s.chat[k].text);
    return [{step:stepOf({stage:s.stage,beat:s.beat,offer:s.offer},{turns:s.turn,intent:s.brain?.intent}),...(s.move?{move:s.move as TalkMove}:{}),heat:s.brain?.heat??0,fan,her,
      worked:f.kind==='flag'?(own?1:0.98):(own?0.95:0.93),chat:`${f.kind==='flag'?'owner':'liked'}:${f.id}`}];
  });
}
const MOVE_LABEL:Record<string,string>={dig:'asks about him',new_topic:'opens a new topic',her_life:'shares her day',care:'cares about him',clarify:'asks what he means',
  his_photo:'reacts to his photo',affection:'affection',context_flirt:'flirts back',callback:'brings back something he said',react:'reacts to him',short:'short reply',banter:'banter'};
/** His turn number before each of her replies (his messages until she replies are one turn), and what each reply was meant to do. */
export function replyInfos(engine:Engine,conv:Conversation):Map<string,ReplyInfo> {
  const all=engine.messages(conv.id),out=new Map<string,ReplyInfo>();let turn=0;
  for(const [i,m] of all.entries()){
    if(m.role==='fan'&&(i===0||all[i-1].role!=='fan'))turn++;
    if(!m.jobId||out.has(m.jobId))continue;
    const job=engine.store.get<Job>('job',m.jobId);if(!job)continue;
    const d=job.decision,o=job.brain?.output,offer=d?.offer;
    out.set(m.jobId,{jobId:m.jobId,turn,stage:STAGE_LABELS[d?.stage??'']??d?.stage??'chat',
      ...(d?.funnel?.label?{step:d.funnel.label}:{}),...(d?.beat?{beat:d.beat.replace(/_/g,' ')}:{}),
      ...(job.talkMove?{move:MOVE_LABEL[job.talkMove]??job.talkMove.replace(/_/g,' ')}:{}),
      ...(offer?{offer:offer.origin==='life'?'photo from her day (free)':offer.price>0?`$${offer.price} PPV`:'free teaser'}:{}),
      ...(o?{read:`he is ${o.intent.replace(/_/g,' ')} · heat ${o.heat}${o.mood&&o.mood!=='neutral'?` · ${o.mood}`:''}`}:{}),
      ...(d?.reasons?.length?{why:d.reasons.at(-1)!.slice(0,220)}:{})});
  }
  return out;
}
