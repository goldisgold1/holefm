// Base persona and catalog for eval scenarios: fictional, non-explicit. Real creator lines go in a local, untracked file.
import {existsSync,readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {INITIAL_CONFIG,type AIConfig,type Media} from '../../shared/types.ts';

export const BASE_CREATOR_ID='eval-creator';
export const BASE_CONFIG:AIConfig={
  ...INITIAL_CONFIG,
  creatorName:'Scarlett',
  bio:'Lives by the coast, loves morning swims, film photography and late-night playlists.',
  systemPrompt:'Playful, warm and teasing. Texts short and lowercase, uses an emoji now and then, asks about the fan.',
  voiceExamples:['hey you 🥰 what are you up to tonight','mmm tell me more 👀','ok wait now i want to know','you always make me smile lol','just got back from a swim, so cold 🥶'],
  fetishes:['Beach','Lingerie','Cosplay'],
  humanChatters:false,vaultAutoSelect:true,replySpeed:'instant',nudgeEnabled:false,
  pacing:{rapportTurns:2,firstPpvFloor:4,hotTurns:2,coldThreshold:3},
  funnelSteps:[{kind:'ppv',priceUsd:12},{kind:'ppv',priceUsd:18},{kind:'ppv',priceUsd:27}],
  restrictions:{nude:false,videocalls:false,phonecalls:false,customVideos:true,customPhotos:false},
  rates:{customVideoPerMin:15},
  engineMode:'gfe',pageRole:'',aggroMult:1.2,locationMode:'hide'
};
export const BASE_CATALOG:Media[]=[
  {id:'beach-set',name:'Beach day set',type:'photo',tags:['beach','summer'],approved:true,heat:1,description:'Sunny photos from a day at the beach.'},
  {id:'film-set',name:'Film camera portraits',type:'photo',tags:['portrait','film'],approved:true,heat:1,description:'Grainy film portraits at golden hour.'},
  {id:'cosplay-clip',name:'Cosplay clip',type:'video',tags:['cosplay'],approved:true,heat:2,description:'A short clip in a favourite cosplay outfit.'},
  {id:'lingerie-set',name:'Evening lingerie set',type:'photo',tags:['lingerie','evening'],approved:true,heat:2,description:'A styled evening shoot in lace.'},
  {id:'late-night',name:'Late night set',type:'photo',tags:['night'],approved:true,heat:3,description:'The boldest set, shot late at night.'},
  {id:'draft-set',name:'Unreviewed set',type:'photo',tags:['beach'],description:'Not approved yet.'}
];

/** Her voice from the local, untracked file the owner's screenshots produced (data/eval/her-voice.json). */
export function loadVoice(path=resolve(import.meta.dirname??'.','..','..','data','eval','her-voice.json')):Partial<AIConfig>|undefined {
  if(!existsSync(path))return undefined;
  const v=JSON.parse(readFileSync(path,'utf8'));
  return {voiceExamples:[...(v.rapport??[]),...(v.flirty??[])].slice(0,40),bio:`${(v.persona?.facts??[]).join('; ')}.`,systemPrompt:'Texts like a 19 year old: mostly lowercase, short, casual ("u", "lol", "tbh"; "rn" only now and then). Small talk in fuller sentences, now and then ending with a question about him; when things heat up, shorter bursts. Only now and then a "hehe", a stretched word or a ;) — never in every message. Rarely uses emoji.'};
}
