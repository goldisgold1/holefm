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
export const replyFan=new AsyncLocalStorage<{seed:string;used:Set<string>}>();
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
    const inTest=!!ex&&!!fan&&bucketOf(fan.seed,spec.id)<ex.share;if(inTest)fan!.used.add(spec.id);
    const t=inTest?ex!.text:overrides[spec.id]?.text??text;
    return t.replace(/\{\{(\w+)\}\}/g,(m,k)=>k in vars?vars[k]:m);
  };
}

const KEY='prompt_overrides';
/** Loads the saved edits (at start). */
export function loadPrompts(store:Store){overrides=store.get<typeof overrides>('meta',KEY)??{};experiments=store.get<typeof experiments>('meta',EXP_KEY)??{};}
const EXP_KEY='prompt_experiments';
export const experimentsNow=()=>experiments;
/** Try a version on a share of fans (20% by default); one experiment per prompt. */
export function startExperiment(store:Store,id:string,text:string,share=0.2){const p=defined.get(id);if(!p)throw new Error('Unknown prompt');const t=text.replace(/\r\n/g,'\n').trim();if(!t)throw new Error('Write the new version first');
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
