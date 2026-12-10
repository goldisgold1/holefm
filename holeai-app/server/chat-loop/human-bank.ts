// Lines people typed in real chats (Vincent's sales shifts, a chatter after the AI's first sale), learned by the chat loop
// (takeover-learn.ts). They count as HERS, not the bot's: playbook.ts shows them to the writer beside her imported turns.
import type {Store} from '../store.ts';
import type {PlayExample} from '../playbook.ts';

export const HUMAN_KIND='human_examples';
export interface HumanExample extends PlayExample {key:string;at:number;afterAiSale:boolean;platform:'stacked'|'telegram'}
export const humanExamples=(store:Store,creatorId:string):HumanExample[]=>store.get<{examples:HumanExample[]}>(HUMAN_KIND,creatorId)?.examples??[];
/** For the writer: plain PlayExamples (no live flag), so they rank as her own lines. */
// FIX1202 C-CB04 (decision A25): a line typed in a Telegram chat reaches the writer only while the owner's tick is on that chat (the
// Telegram half of attribution.learnsFrom); filtered when read, nothing deleted. Stacked lines were learned under the judged rule.
const ticked=(store:Store,chat:string)=>{const c=store.get<{learn?:boolean;playground?:unknown}>('conversation',chat.slice(chat.indexOf(':')+1));return !!c&&c.learn===true&&!c.playground;};
export const humanExamplesOf=(store:Store,creatorId:string):PlayExample[]=>humanExamples(store,creatorId).filter(e=>e.platform!=='telegram'||ticked(store,e.chat??'')).map(({key:_k,afterAiSale:_a,platform:_p,...e})=>e);
