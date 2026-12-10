// Engine prompts the owner can read and edit in Settings → Prompts (owner 2026-10-13: "expose the writer prompt, and all of the
// engine prompt in settings", view and edit, admin only). Each module defines its prompt here with its default text; an edit
// replaces the default for the whole workspace until it is reset. The parts built per reply (her facts, the fan, the Director's
// plan, her lines) stay in code: Settings shows them in the full prompt of the last reply, read-only.
import {AsyncLocalStorage} from 'node:async_hooks';
import type {Store} from './store.ts';

/** A prompt version tried on a share of fans (Learning loop, 2026-10-13): the rest keep the current one; outcomes are compared. */
export interface Experiment {text:string;share:number;startedAt:number}
let experiments:Record<string,Experiment>={};
/** Which fan a reply is for, while it is written (pipeline.ts): his bucket picks the version; the versions used are recorded. */
export const replyFan=new AsyncLocalStorage<{seed:string;used:Set<string>;
  /** PKG5 1130: false = this reply is for a model the workspace's prompt edits do not belong to (she gets the defaults). */
  ownPrompts?:boolean}>();
/** A fan's stable place in [0,1) for one prompt: the same fan always gets the same version. */
export function bucketOf(seed:string,id:string){let h=2166136261;for(const c of `${seed}:${id}`){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}return ((h>>>0)%10000)/10000;}

export interface PromptSpec {id:string;label:string;group:string;about:string;vars?:string[]}
interface Defined extends PromptSpec {text:string}
const defined=new Map<string,Defined>();
let overrides:Record<string,{text:string;updatedAt:number}>={};

/** Registers a prompt and returns its reader: the owner's edit when there is one, else the default. {{name}} fills a variable. */
export function definePrompt(spec:PromptSpec,text:string){
  defined.set(spec.id,{...spec,text});
  return (vars:Record<string,string>={})=>{
    const ex=experiments[spec.id],fan=replyFan.getStore();
    const mine=fan?.ownPrompts!==false;
    const inTest=mine&&!!ex&&!!fan&&bucketOf(fan.seed,spec.id)<ex.share;if(inTest)fan!.used.add(spec.id);
    // FIX1202 C-CB03: a reply that read this prompt outside the trial is marked, so a trial of a prompt only some replies read (her
    // opener) is compared with the replies that read the current version, never with every reply (learning.ts).
    else if(mine&&ex&&fan)fan.used.add(`${spec.id}~base`);
    const t=inTest?ex!.text:mine?overrides[spec.id]?.text??text:text;
    return t.replace(/\{\{(\w+)\}\}/g,(m,k)=>k in vars?vars[k]:m);
  };
}

const KEY='prompt_overrides';
/** PKG5 1130: whose prompt edits these are. In a workspace with edits (the main one), they belong to the model with the most real
 *  fans (Scarlett); every other model writes with the defaults. A workspace without its own edits (a creator account's) keeps the
 *  shared base for all its models, as before. Cached for a minute. */
const ownerCache=new WeakMap<object,{at:number;owner?:string;edits:boolean}>();
export function ownsPrompts(store:Store,creatorId:string):boolean {
  let c=ownerCache.get(store);
  if(!c||Date.now()-c.at>60_000){const edits=!!store.get('meta',KEY)||!!store.get('meta','prompt_experiments');const fans=new Map<string,number>();
    for(const v of store.all<{creatorId:string;platform?:unknown;playground?:unknown}>('conversation'))if(v.platform&&!v.playground)fans.set(v.creatorId,(fans.get(v.creatorId)??0)+1);
    c={at:Date.now(),edits,owner:[...fans].sort((a,b)=>b[1]-a[1])[0]?.[0]};ownerCache.set(store,c);}
  return !c.edits||!c.owner||c.owner===creatorId;
}
/** Loads the saved edits (at start). */
export function loadPrompts(store:Store){overrides=store.get<typeof overrides>('meta',KEY)??{};experiments=store.get<typeof experiments>('meta',EXP_KEY)??{};}
const EXP_KEY='prompt_experiments';
export const experimentsNow=()=>experiments;
/** Try a version on a share of fans (20% by default); one experiment per prompt. */
// chat-loop-1122: a new version goes to about 10% of fans first (canary), was 20%.
export function startExperiment(store:Store,id:string,text:string,share=0.1){const p=defined.get(id);if(!p)throw new Error('Unknown prompt');const t=text.replace(/\r\n/g,'\n').trim();if(!t)throw new Error('Write the new version first');
  const missing=(p.vars??[]).filter(v=>!t.includes(`{{${v}}}`));if(missing.length)throw new Error(`Keep ${missing.map(v=>`{{${v}}}`).join(', ')} in it`);
  experiments={...experiments,[id]:{text:t,share:Math.min(0.5,Math.max(0.05,share)),startedAt:Date.now()}};store.put('meta',EXP_KEY,experiments);store.audit('prompt_experiment_started',{id,share});}
/** Stop it (adopt: the tried version becomes the prompt for every fan). */
export function stopExperiment(store:Store,id:string,adopt=false){const ex=experiments[id];if(!ex)throw new Error('No experiment on this prompt');if(adopt)savePrompt(store,id,ex.text);const {[id]:_,...rest}=experiments;experiments=rest;store.put('meta',EXP_KEY,experiments);store.audit(adopt?'prompt_experiment_adopted':'prompt_experiment_stopped',{id});}
export function listPrompts(){
  return [...defined.values()].map(p=>({...p,default:p.text,text:overrides[p.id]?.text??p.text,edited:!!overrides[p.id],updatedAt:overrides[p.id]?.updatedAt,experiment:experiments[p.id]}));
}
export function savePrompt(store:Store,id:string,text:string){
  const p=defined.get(id);if(!p)throw new Error('Unknown prompt');
  const t=text.replace(/\r\n/g,'\n').trim();if(!t)throw new Error('A prompt cannot be empty: use Reset for the default');
  const missing=(p.vars??[]).filter(v=>!t.includes(`{{${v}}}`));if(missing.length)throw new Error(`Keep ${missing.map(v=>`{{${v}}}`).join(', ')} in it: the app fills that in`);
  if(t===p.text){resetPrompt(store,id);return;}
  overrides={...overrides,[id]:{text:t,updatedAt:Date.now()}};store.put('meta',KEY,overrides);store.audit('prompt_edited',{id});
}
export function resetPrompt(store:Store,id:string){
  if(!defined.has(id))throw new Error('Unknown prompt');
  const {[id]:_,...rest}=overrides;overrides=rest;store.put('meta',KEY,overrides);store.audit('prompt_reset',{id});
}
