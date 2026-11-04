// Her voice lines by moment (Persona → Voice lines): which moment a chat is in, and the auto-sort that gives every line a
// moment (her own label, a label from before the moments, or the line's own words). The lines are only ever read by code.
import {LEGACY_VOICE,VOICE_CATEGORIES,type BrainOutput,type Decision,type VoiceCategory} from '../shared/types.ts';

/** What a line of hers sounds like it answers, first match wins (explicit and moment-only lines before general ones). */
const LINE_RULES:[VoiceCategory,RegExp][]=[
  ['goodnight',/\b(?:good ?night|gn|nighty|sweet dreams|sleep (?:well|tight)|night night|text (?:u|you) (?:tmrw|tomorrow))\b/i],
  ['welcome_back',/\b(?:welcome back|missed (?:u|you)|where (?:have|ve|'?ve) (?:u|you) been|look who'?s back|there (?:u|you) are)\b/i],
  ['after_buy',/\b(?:glad (?:u|you) (?:liked|loved|enjoyed)|thank(?:s| u| you) for (?:buying|unlocking|opening|supporting)|did (?:u|you) (?:like|enjoy|love) (?:it|them)|(?:u|you) spoil me)\b/i],
  ['nudge',/\b(?:open (?:it|them|that|my|what)|unlock\w*|what i sent|still (?:waiting|there|locked)|did (?:u|you) (?:even )?(?:see|open|check)|(?:sent|left) (?:u|you) (?:something|a little)|(?:it'?s|its) (?:waiting|still there)|peek)\b/i],
  ['saying_no',/\b(?:nice try|no (?:discounts?|freebies)|i don'?t do (?:free|discounts?|meet)|not happening|keep it (?:here|on here)|can'?t (?:meet|do that)|earn (?:my|it)|no snap|don'?t give out)\b/i],
  ['support',/\b(?:i'?m (?:so )?sorry|that sucks|sending (?:u |you )?(?:hugs|love)|are (?:u|you) ok|here for (?:u|you)|that'?s rough)\b/i],
  ['pout',/\b(?:hmph|so mean|ignoring me|ur loss|your loss|fine then)\b|🥺|😔|😢|😤|😒/iu],
  ['greeting',/^\s*(?:hey+|hi+|hello|omg hi|welcome|yo)\b/i],
  ['explicit',/\b(?:fuck\w*|cum\w*|wet|pussy|cock|dick|naked|nude|horny|moan\w*|suck\w*|tits?|ass)\b/i],
  ['compliment',/\b(?:ur (?:so )?sweet|you'?re (?:so )?sweet|stop+|ur gonna make me blush|making me blush|blush\w*|flatter\w*|ur not so bad|you'?re not so bad|smooth)\b|🙈|☺️/iu],
  // A question of hers about him ("so what do u do for fun", "u from around here?"): how she keeps it going.
  ['her_questions',/^(?=[^?]*\?\s*\S{0,6}\s*$)(?:so |ok |wait |omg |lol |haha )?(?:(?:what|where|how|when|do|did|are|have|would|whats)\b[^?]*\b(?:u|you|ur|your)\b|(?:u|you|ur|your|wyd|hbu|wbu)\b)[^?]*\?/i],
  ['wyd',/\b(?:just (?:got|chilling|chillin|laying|lying|finished|woke)|in bed|bored|lazy (?:day|night))\b/i],
  ['about_her',/\b(?:i'?m (?:a |from |studying |\d)|i (?:study|work|live|play)|my (?:fav|favorite|cat|dog|job|class))\b/i],
  ['heated',/\b(?:sexy|naughty|tease|teasing|wearing|kiss\w*|touch\w*|lingerie|bad (?:boy|girl)|want (?:u|you) (?:so bad|badly|rn)|so bad rn)\b|🥵|😈|🔥|💋/iu],
  ['dry_fan',/^\s*(?:lol|ok|k|hmm|cool|nice|wow|same)\b.{0,20}$/i],
  ['flirty',/😏|😘|😉|🤭|\b(?:cutie|babe|handsome|trouble)\b/iu],
];
const SMALL_TALK=new Set<VoiceCategory>(['her_questions','greeting','welcome_back','wyd','about_her','his_day','dry_fan','goodnight','support']);
export function classifyLine(line:string):VoiceCategory{for(const [moment,re] of LINE_RULES)if(re.test(line))return moment;return 'his_day';}
const fits=(moment:VoiceCategory,line:string)=>LINE_RULES.find(([m])=>m===moment)![1].test(line);

/**
 * Every line gets a moment. Her own label wins (a broad one is split where the line says more: a flirty line answering a
 * compliment is a compliment, a heated line that is explicit is explicit, a pout that brings up the locked set is a nudge);
 * a label from before the moments is read as its new moment; a line without one is sorted by its own words.
 */
export function sortVoice(lines:string[],categories:Record<string,string>={}):Record<string,VoiceCategory>{
  const out:Record<string,VoiceCategory>={};
  for(const raw of lines){
    const line=raw.trim();if(!line)continue;
    const was=categories[line]??categories[raw],legacy=was?LEGACY_VOICE[was]:undefined;
    let moment:VoiceCategory;
    if(was&&(VOICE_CATEGORIES as string[]).includes(was))moment=was as VoiceCategory;
    else if(legacy==='sort'){const guess=classifyLine(line);moment=SMALL_TALK.has(guess)?guess:'his_day';}
    else if(legacy)moment=legacy;
    else moment=classifyLine(line);
    if(moment==='flirty'&&fits('compliment',line))moment='compliment';
    if(moment==='heated'&&fits('explicit',line))moment='explicit';
    if(moment==='pout'&&fits('nudge',line))moment='nudge';
    out[line]=moment;
  }
  return out;
}
export const voiceCounts=(categories:Record<string,VoiceCategory>)=>Object.fromEntries(VOICE_CATEGORIES.map(m=>[m,Object.values(categories).filter(v=>v===m).length]));

const FAN_GREETS=/^\s*(?:hi+|hey+|heyy+|hello|hii+|good (?:morning|evening)|morning|gm|yo)\b/i;
const SAYING_NO=/\b(?:free|discount|cheaper|half price|for less|meet ?up|come over|(?:ur|your) (?:number|snap|insta|ig|address)|add me|snapchat|telegram|whats ?app|kik)\b|\bfor \$\s?\d+/i;
const GOODNIGHT=/^\s*(?:good ?)?(?:night|nite|nighty)\b|\b(?:goodnight|gn|gotta (?:go|sleep)|going to (?:bed|sleep)|heading to bed|ttyl|talk (?:to (?:u|you) )?(?:later|tmrw|tomorrow))\b/i;
const COMPLIMENT=/\b(?:(?:ur|you'?re|you are|u r|youre)\s+(?:so\s+|really\s+|super\s+|soo+\s+)?(?:hot+|cute|pretty|beautiful|gorgeous|sexy|stunning|fine|perfect|amazing|adorable)|(?:love|loving) (?:ur|your) (?:body|smile|eyes|pics|hair|face)|damn (?:girl|u|you)|so (?:hot|pretty|beautiful|gorgeous))/i;
const ASKS_WYD=/\b(?:wyd|what (?:are|r) (?:u|you|ya) (?:up to|doing|doin)|what u (?:up to|doing|doin)|what(?:'s| is) (?:up|good)|hbu|wbu)\b/i;
const ASKS_ABOUT_HER=/\b(?:tell me (?:about|more about) (?:u|you|urself|yourself)|what do (?:u|you) do|where (?:are|r) (?:u|you) from|how old|what do (?:u|you) like|(?:ur|your) (?:hobbies|favorite|fav)|do (?:u|you) (?:study|work|have))\b/i;
const DRY=/^\s*(?:lol+|lmao+|ok+|k+|hmm+|cool|nice|wow|same|haha+|ya|yeah|yep|sure)\W*$/i;

/**
 * The moment this reply is in, most specific first, then the next closest: what the writer is shown of her for it.
 * The selling plan comes first (sending a PPV, after he buys, a nudge), then what he said, then how hot the chat is.
 */
export function momentsFor(d:Decision,brain:BrainOutput,fanText='',ctx:{returning?:boolean;herReplies?:number}={}):VoiceCategory[]{
  const lower=fanText.toLowerCase();
  if(d.beat==='negotiate')return ['negotiate','saying_no'];
  if((d.offer?.price??0)>0||d.beat==='drop')return ['drop','heated'];
  if(d.beat==='payoff')return ['after_buy','flirty'];
  if(d.beat==='objection')return ['saying_no','pout','flirty'];
  if(d.beat==='support'||d.beat==='reassure'||(brain.vulnerability!=='none'&&brain.vulnerability!=='financial'))return ['support','his_day'];
  if(d.serviceUnavailable||d.meetupAsk||SAYING_NO.test(lower))return ['saying_no','flirty'];
  if(d.beat==='aftercare'||brain.intent==='decline')return ['pout','flirty'];
  if(d.beat==='tease_unlock'&&d.push!==false)return ['nudge','pout'];
  if(GOODNIGHT.test(lower))return ['goodnight','flirty'];
  if(ctx.returning)return ['welcome_back','greeting'];
  if(!ctx.herReplies||(FAN_GREETS.test(fanText)&&(ctx.herReplies??0)<2))return ['greeting','her_questions'];
  if(brain.heat>=3)return ['explicit','heated'];
  if(brain.heat>=2)return ['heated','explicit'];
  if(COMPLIMENT.test(lower))return ['compliment','flirty'];
  if(ASKS_WYD.test(lower))return ['wyd','her_questions'];
  if(ASKS_ABOUT_HER.test(lower))return ['about_her','her_questions'];
  if(brain.heat===1)return ['flirty','compliment'];
  if(DRY.test(fanText))return ['dry_fan','her_questions'];
  return ['his_day','her_questions'];
}
