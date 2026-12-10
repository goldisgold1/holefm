// Chat loop change log (plan Task 3; Imperium "the version of each variable noted on the row"): every change the loop or the owner
// makes to chat content, when, from which version to which, and how to remove it. Versions are short hashes, never text: a line's
// text stays in the bank only, so the log, the summary and hole.fm never carry it.
import {createHash,randomUUID} from 'node:crypto';
import type {Store} from '../store.ts';
import {resetPrompt,savePrompt} from '../prompts.ts';

export type ChangeKind='line_added'|'line_removed'|'line_retired'|'prompt_trial'|'prompt_adopted'|'prompt_rolled_back'|'setting_trial'|'setting_adopted'|'setting_rolled_back'|'human_approved';
export interface Change {id:string;at:number;creatorId:string;kind:ChangeKind;variable:string;
  from?:string;to?:string;by:'loop'|'owner';reason:string;gate?:{passed:boolean;score:number;baseline:number};
  undo?:{type:'remove_line'|'restore_prompt'|'restore_setting';ref:string};undoneAt?:number;count?:number}
const KIND='chat_change',UNDO_TEXT='chat_change_undo';

export const shortHash=(text:string)=>createHash('sha256').update(text).digest('hex').slice(0,12);

/** `previousText` (a prompt's text before the change) is kept apart, owner-side, only so the change can be undone. */
export function recordChange(store:Store,c:Omit<Change,'id'>,previousText?:string|null):Change {
  const change:Change={...c,id:randomUUID()};store.put(KIND,change.id,change,c.creatorId);
  if(previousText!==undefined)store.put(UNDO_TEXT,change.id,{text:previousText},c.creatorId);
  return change;
}
export const changesSince=(store:Store,creatorId:string,from:number)=>store.all<Change>(KIND,creatorId).filter(c=>c.at>=from).sort((a,b)=>a.at-b.at);

/** Each variable's version live at `at`: the `to` of its newest change at or before then that was not undone before then. */
export function liveVersions(store:Store,creatorId:string,at:number):Record<string,string> {
  const out:Record<string,string>={};
  for(const c of store.all<Change>(KIND,creatorId).filter(c=>c.at<=at&&c.to!==undefined&&!(c.undoneAt&&c.undoneAt<=at)).sort((a,b)=>a.at-b.at))out[c.variable]=c.to!;
  return out;
}

/** The owner's veto: apply the undo, mark the change, record the reverse. */
export function undoChange(store:Store,id:string,now:number):Change {
  const c=store.get<Change>(KIND,id);if(!c)throw new Error('Change not found');if(c.undoneAt)throw new Error('Already undone');
  if(!c.undo)throw new Error('This change cannot be undone');
  if(c.undo.type==='remove_line'){
    const [kind,...rest]=c.undo.ref.split(':'),key=rest.join(':'),keys=new Set(key.split('|'));
    const row=store.get<{examples:{key?:string}[]}>(kind,c.creatorId);
    if(row)store.put(kind,c.creatorId,{...row,examples:row.examples.filter(e=>!keys.has(e.key??''))},c.creatorId);
  }else if(c.undo.type==='restore_prompt'){
    const prev=store.get<{text:string|null}>(UNDO_TEXT,c.id);
    if(!prev||prev.text===null)resetPrompt(store,c.undo.ref);else savePrompt(store,c.undo.ref,prev.text);
  }else if(c.undo.type==='restore_setting'){
    // PKG4 1130: a kept dial-trial value goes back to the override it replaced (ref listOverrides:<key>).
    const key=c.undo.ref.slice(c.undo.ref.indexOf(':')+1),row=store.get<{text:string|null}>(UNDO_TEXT,c.id),prev=row?.text?JSON.parse(row.text):null;
    const cr=store.get<{id:string;revision?:number;config:{listOverrides?:Record<string,unknown>}}>('creator',c.creatorId);if(!cr)throw new Error('Model not found');
    const lo={...(cr.config.listOverrides??{})};if(prev===null)delete lo[key];else lo[key]=prev;
    store.put('creator',cr.id,{...cr,config:{...cr.config,listOverrides:lo},revision:(cr.revision??0)+1},cr.id);
  }else throw new Error('Unknown undo');
  const done:Change={...c,undoneAt:now};store.put(KIND,c.id,done,c.creatorId);
  recordChange(store,{at:now,creatorId:c.creatorId,kind:c.undo.type==='remove_line'?'line_removed':c.undo.type==='restore_setting'?'setting_rolled_back':'prompt_rolled_back',variable:c.variable,
    from:c.to,to:c.from,by:'owner',reason:`Removed on the weekly review (change of ${new Date(c.at).toISOString().slice(0,10)})`});
  store.audit('chat_loop_change_undone',{changeId:c.id,kind:c.kind},c.creatorId);
  return done;
}
