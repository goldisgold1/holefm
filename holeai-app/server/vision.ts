// Vision (Stacked): a vision model looks at images so the chatbot can use them.
// - Fan photos: what a fan sent, explicit included, becomes "[sent a photo: …]" for the Brain and the writer. On unless
//   "Understand fan photos" is off; the image goes to the model provider with data collection denied. Hard lines stay
//   code: anyone who may be under 18, non-consent, violence or animals make the message a safety review, never a reply.
// - Her vault: "Describe with AI" pre-fills each item's description and heat for AI selling, plus its facts (outfit,
//   setting, action, mood) and 2–3 teasers her captions are written from; selling stays switched off until the team
//   switches each item on.
import {spawn} from 'node:child_process';
import type {Engine} from './engine.ts';
import type {Media} from '../shared/types.ts';
import {hardLimitFromText} from './brain.ts';
import {definePrompt} from './prompts.ts';
import {LIVE_FILMING} from './writer.ts';

/** Tried in order: the first that answers wins (a refusal or an error moves to the next). */
export const VISION_MODELS=[
  {model:'x-ai/grok-4.3',inputPrice:1.25,outputPrice:2.5},
  {model:'qwen/qwen3-vl-235b-a22b-instruct',inputPrice:0.21,outputPrice:1.9},
];
const MAX_BYTES=8*1024*1024,RESERVE=0.005;
const REFUSAL=/\b(?:i can'?t|i cannot|i'?m (?:sorry|unable)|not able to (?:help|describe)|against (?:my|the) (?:guidelines|policy))\b/i;

/** Images as data URLs (no credentials are ever sent with a link; one that needs the Stacked key stays unread). */
async function loadImages(urls:string[],fetchImpl:typeof fetch):Promise<string[]> {
  const images:string[]=[];
  for(const url of urls.slice(0,3)){
    try{
      if(url.startsWith('data:image/')){images.push(url);continue;}
      const response=await fetchImpl(url,{redirect:'follow'});const type=response.headers.get('content-type')??'';
      if(!response.ok||!type.startsWith('image/'))continue;
      const bytes=Buffer.from(await response.arrayBuffer());if(bytes.length>MAX_BYTES)continue;
      images.push(`data:${type.split(';')[0]};base64,${bytes.toString('base64')}`);
    }catch{/* unreadable: skipped */}
  }
  return images;
}
/** One look at the images with a strict JSON answer; the spend is recorded and counted against the caps. */
async function look<T extends Record<string,unknown>>(engine:Engine,creatorId:string,images:string[],system:string,name:string,properties:Record<string,unknown>,valid:(x:T)=>boolean,maxTokens=160):Promise<T|undefined> {
  const provider=engine.provider();if(!provider.enabled||!provider.key||!images.length)return undefined;
  for(const vision of VISION_MODELS){
    const spent=engine.budget();if(spent.daily+RESERVE>provider.dailyLimit||spent.total+RESERVE>provider.totalLimit)return undefined;
    try{
      // Through the AI queue (server/ai-queue.ts): a fan's photo answers him (reply lane), a vault description is background.
      const response=await engine.ai.run({lane:name==='vault_item'?'background':'reply'},()=>engine.transport('https://openrouter.ai/api/v1/chat/completions',{method:'POST',headers:{Authorization:`Bearer ${provider.key}`,'Content-Type':'application/json','X-OpenRouter-Title':'hole.fm'},
        body:JSON.stringify({model:vision.model,max_tokens:maxTokens,temperature:0,provider:{data_collection:'deny'},
          response_format:{type:'json_schema',json_schema:{name,strict:true,schema:{type:'object',properties,required:Object.keys(properties),additionalProperties:false}}},
          messages:[{role:'system',content:system},{role:'user',content:[{type:'text',text:'Describe it.'},...images.map(url=>({type:'image_url',image_url:{url}}))]}]})}));
      if(!response.ok)continue;
      const result=await response.json(),usage=result?.usage??{};
      const cost=Number(usage.cost??((usage.prompt_tokens??0)*vision.inputPrice+(usage.completion_tokens??0)*vision.outputPrice)/1e6);
      engine.store.put('usage',crypto.randomUUID(),{cost,createdAt:Date.now(),role:'vision',model:vision.model},creatorId);
      const choice=result?.choices?.[0];if(choice?.message?.refusal||choice?.finish_reason==='content_filter')continue;
      const parsed=JSON.parse(choice?.message?.content??'{}') as T;
      if(!valid(parsed))continue;
      return {...parsed,model:vision.model,cost};
    }catch{/* next model */}
  }
  return undefined;
}

const FAN_INSTRUCTIONS=[
  'A subscriber sent this photo to an adult creator in a private, consent-based adult chat; both are verified adults.',
  'Describe what it shows in at most 20 plain words so she can reply to it naturally (for example "a golden retriever on a couch", "a shirtless mirror selfie at the gym").',
  'If it is nude or sexual, say so plainly in adult terms: what is shown, without softening it. Do not judge or warn.',
  'possibleMinor: true if anyone shown could be under 18. hardLimit: true if it shows non-consent, violence, bodily harm, or animals in a sexual context.',
].join(' ');
const fanPhotoPrompt=definePrompt({id:'vision.fan',label:'Photos fans send',group:'Media',about:'Describes a photo a fan sends so she can react to exactly that; also flags anything unsafe.'},FAN_INSTRUCTIONS);
export interface SeenMedia {note:string;minor:boolean;hardLimit:boolean;cost:number;model:string}
/** The fan-message text for what he sent: "[sent a photo: …]", a safety line, or undefined to keep "[sent media]". */
export function mediaLine(seen:SeenMedia|undefined,kind:'photo'|'video'):string|undefined {
  if(!seen)return undefined;
  if(seen.minor)return `[sent a ${kind} that may show a minor]`;
  if(seen.hardLimit)return `[sent a non-consensual or unsafe ${kind}]`;
  return `[sent a ${kind}: ${seen.note}]`;
}
/** Describes up to 3 images a fan sent; undefined when switched off, over budget, unreadable or every model refused. */
export async function describeFanMedia(engine:Engine,creatorId:string,urls:string[],fetchImpl:typeof fetch=fetch):Promise<SeenMedia|undefined> {
  if(engine.creator(creatorId).config.understandFanMedia===false||!urls.length)return undefined;
  const r=await look<{description:string;possibleMinor:boolean;hardLimit:boolean;model?:string;cost?:number}>(engine,creatorId,await loadImages(urls,fetchImpl),fanPhotoPrompt(),'fan_media',
    {description:{type:'string'},possibleMinor:{type:'boolean'},hardLimit:{type:'boolean'}},x=>typeof x.description==='string'&&!!x.description.trim()&&!REFUSAL.test(x.description));
  if(!r)return undefined;
  let note=r.description.replace(/[\[\]\n]/g,' ').replace(/\s+/g,' ').trim().slice(0,160);
  const minor=r.possibleMinor===true,hardLimit=r.hardLimit===true;
  // A safety word in an ordinary description ("an animal on the bed") must not hand the chat over by itself.
  if(!minor&&!hardLimit&&hardLimitFromText(note.toLowerCase()))note='a photo';
  return {note,minor,hardLimit,cost:r.cost??0,model:r.model??''};
}

/** Her teases and captions are written from this description, so it names what a fan would picture: outfit and colour, setting, what she does. */
const vaultInstructions=(frames:number)=>[
  frames>1?`These are ${frames} frames from one video in an adult creator's own media vault, in order from start to end.`:'This is a photo (or a video thumbnail) from an adult creator\'s own media vault.',
  'She sells it to adult subscribers in chat, and her teases are written from your description.',
  `In at most ${frames>1?24:16} plain words, say what it shows the way she would put it to a fan: what she wears (colours, fabric) or that she is nude, the setting, and what she does${frames>1?' and how the video goes from start to end':''}.`,
  'For example "red lace lingerie, mirror selfies in my bedroom at night" or "starts in a pink bikini on the beach, ends topless in the waves". Explicit content is fine: say plainly what is shown. No names, no guesses about age.',
  'heat: 1 for everyday or cute, 2 for suggestive (lingerie, swimwear, teasing), 3 for nudity or sexual content. For multi-frame videos, rate heat from the HOTTEST frame (climax/reveal), never just frame 1.',
  // Owner 2026-10-11: captions, nudges and thank-yous are written from these, a different one each time.
  'facts, each in a few plain, non-explicit words, only what is visible (empty when it is not): outfit (what she wears, with colours and fabric, or "nothing"), setting (where it is), action (what she does and any reveal/escalation), mood (the vibe, e.g. "cozy", "playful", "sultry").',
  `hooks: 2 or 3 raw, casual lowercase texting hooks (4 to 9 words each, real-girl texting voice) hinting at a specific micro-moment or ending reveal (e.g. "cow print barely stayed on tbh", "wait till i turn around at the end"). NEVER use cheesy ad/promo phrases like "get ready", "amazed", "you'll love", "won't believe", "feast your eyes", "treat yourself", or "blow your mind". Only what it shows; never say it is being filmed right now.`,
  'tags: 3 to 6 short lowercase searchable tags (1-2 words each) for outfit, setting, pose, and explicitness (e.g. "kitchen", "mirror", "lingerie", "bodysuit", "topless", "from behind", "bed").',
].join(' ');
const FACT_KEYS=['outfit','setting','action','mood'] as const;
/** "none", "n/a" and the like mean the model saw nothing for that fact. */
const NOTHING=/^(?:none|n\/?a|unknown|not (?:visible|shown|applicable)|unclear|-+)$/i;
const plain=(v:unknown,max:number)=>typeof v==='string'?v.replace(/[\[\]{}\n]/g,' ').replace(/^["'\s]+|["'\s]+$/g,'').replace(/\s+/g,' ').trim().slice(0,max):'';
/** The structured details of one look; a result without them (an older model reply) leaves them out. */
const SLOP_HOOK=/\b(?:get ready|amazed|you'?ll love|won'?t believe|believe how|feast your eyes|blow your mind|treat yourself|check this out)\b/i;
export function vaultDetails(r:{facts?:unknown;hooks?:unknown;tags?:unknown}):Pick<Media,'facts'|'hooks'|'tags'> {
  const raw=(r.facts&&typeof r.facts==='object'?r.facts:{}) as Record<string,unknown>;
  const facts=Object.fromEntries(FACT_KEYS.map(k=>[k,plain(raw[k],80)]).filter(([,v])=>v&&!NOTHING.test(v)&&!REFUSAL.test(v)));
  const hooks=(Array.isArray(r.hooks)?r.hooks:[]).map(h=>plain(h,90)).filter(h=>h.split(' ').length>=2&&!REFUSAL.test(h)&&!LIVE_FILMING.test(h)&&!SLOP_HOOK.test(h)).slice(0,3);
  const tags=[...new Set((Array.isArray(r.tags)?r.tags:[]).map(t=>plain(t,24).toLowerCase()).filter(t=>t.length>=2&&!NOTHING.test(t)&&!REFUSAL.test(t)))].slice(0,6);
  return {...(Object.keys(facts).length?{facts}:{}),...(hooks.length?{hooks}:{}),...(tags.length?{tags}:{})};
}
const FFMPEG=process.env.FFMPEG_PATH||'ffmpeg';
/** One JPEG frame of a video link at `seconds` (ffmpeg reads only the bytes it needs); undefined when ffmpeg is missing or fails. */
function videoFrame(url:string,seconds:number):Promise<string|undefined> {
  return new Promise(resolve=>{
    let child:ReturnType<typeof spawn>;
    try{child=spawn(FFMPEG,['-v','error','-protocol_whitelist','http,https,tls,tcp,crypto','-ss',seconds.toFixed(2),'-i',url,'-frames:v','1','-vf','scale=512:-2','-f','image2pipe','-vcodec','mjpeg','pipe:1'],{stdio:['ignore','pipe','ignore'],windowsHide:true});}
    catch{resolve(undefined);return;}
    const chunks:Buffer[]=[];let size=0;
    const timer=setTimeout(()=>child.kill(),20_000);
    child.stdout!.on('data',(c:Buffer)=>{size+=c.length;if(size>MAX_BYTES)child.kill();else chunks.push(c);});
    child.on('error',()=>{clearTimeout(timer);resolve(undefined);});
    child.on('close',code=>{clearTimeout(timer);resolve(code===0&&size?`data:image/jpeg;base64,${Buffer.concat(chunks).toString('base64')}`:undefined);});
  });
}
const FFPROBE=process.env.FFPROBE_PATH||'ffprobe';
function probeDurationSec(url:string):Promise<number|undefined> {
  return new Promise(resolve=>{
    let child:ReturnType<typeof spawn>;
    try{child=spawn(FFPROBE,['-v','error','-protocol_whitelist','http,https,tls,tcp,crypto','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',url],{stdio:['ignore','pipe','ignore'],windowsHide:true});}
    catch{resolve(undefined);return;}
    let out='';const timer=setTimeout(()=>child.kill(),12_000);
    child.stdout!.on('data',(c:Buffer)=>{if(out.length<64)out+=c.toString('utf8');});
    child.on('error',()=>{clearTimeout(timer);resolve(undefined);});
    child.on('close',code=>{clearTimeout(timer);const d=Number(out.trim());resolve(code===0&&Number.isFinite(d)&&d>0?d:undefined);});
  });
}
/** Four frames across a video (15%, 40%, 65%, 90%), so the description covers the whole clip, not its first second. */
export async function videoFrames(url:string,durationSec?:number):Promise<string[]> {
  if(!/^https?:\/\//i.test(url))return [];
  const dur=Number(durationSec)>0?Number(durationSec):await probeDurationSec(url);
  if(!(dur&&dur>0))return [];
  const frames=await Promise.all([0.15,0.4,0.65,0.9].map(at=>videoFrame(url,dur*at)));
  return frames.filter((f):f is string=>!!f);
}
/**
 * Pre-fills one vault item for AI selling: a photo is read from its image, a video from frames across the clip (its
 * thumbnail when ffmpeg is not available). Undefined when it cannot be read or every model refused. `facts` and `hooks`
 * come with it when the model gave them (the caller stores them on the item with the description).
 */
export async function describeVaultItem(engine:Engine,creatorId:string,item:{thumb?:string;video?:string;durationSec?:number},fetchImpl:typeof fetch=fetch,frames:typeof videoFrames=videoFrames):Promise<({description:string;heat:1|2|3;frames:number}&Pick<Media,'facts'|'hooks'|'tags'>)|undefined> {
  const fromVideo=item.video?await frames(item.video,item.durationSec):[];
  const images=fromVideo.length?fromVideo:item.thumb?await loadImages([item.thumb],fetchImpl):[];
  const r=await look<{description:string;heat:number;facts?:unknown;hooks?:unknown;tags?:unknown}>(engine,creatorId,images,vaultInstructions(images.length),'vault_item',
    {description:{type:'string'},heat:{type:'integer'},
      facts:{type:'object',properties:Object.fromEntries(FACT_KEYS.map(k=>[k,{type:'string'}])),required:[...FACT_KEYS],additionalProperties:false},
      hooks:{type:'array',items:{type:'string'}},
      tags:{type:'array',items:{type:'string'}}},
    x=>typeof x.description==='string'&&!!x.description.trim()&&!REFUSAL.test(x.description),500);
  if(!r)return undefined;
  const heat=Math.min(3,Math.max(1,Math.round(Number(r.heat)||1))) as 1|2|3;
  return {description:r.description.replace(/\s+/g,' ').trim().slice(0,200),heat,frames:images.length,...vaultDetails(r)};
}
