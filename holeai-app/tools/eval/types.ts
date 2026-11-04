// Conversation eval harness: scenario format. Scenarios live in tests/fixtures/scenarios/*.json and stay non-explicit.
import type {AIConfig,Fan,Media,Script} from '../../shared/types.ts';
import type {ImportedChat} from '../../server/chats.ts';
import type {FanType} from './fans.ts';

/** One step of a scenario. Steps run in order; checkpoints refer to 1-based step numbers. */
export type Step =
  | {fan:string}                                   // a fan message; the bot then drafts, and the draft is approved and delivered
  | {burst:string[]}                               // several fan messages in a row, then one draft (he texts again before she answers)
  | {simulate:number;persona?:string}              // live mode: N fan turns written by the simulator model (mock mode uses `fallback`)
  | {sim:FanType;turns:number;seed?:number;alwaysBuy?:boolean;silences?:boolean} // live mode: a sim fan of one of her real fan types talks for `turns` messages and
                                                   // (silences: now and then he goes quiet, asks her to wait or says goodnight, and her follow-ups fire)
                                                   // decides himself whether to unlock each PPV (tools/eval/sim.ts)
  | {untilOffer:string[];buys?:boolean}            // fan messages one by one until a paid offer is waiting (live pacing varies), then stop;
                                                   // buys: unlock every offer before the last one (the one he will haggle over stays open)
  | {unlock:'last_offer'|'if_any'}                 // a confirmed purchase of the most recent paid offer ('if_any': skip when none is waiting)
  | {advanceMinutes:number}                        // move the local clock (sessions, custom delays, follow-ups)
  | {operator:'takeover'|'release'|'pause'|'resume'|'stop'|'start'}
  | {human:string}                                 // an operator message in the thread (a human reply)
  | {manualScript:string};                         // a chatter sends this Script Center script by hand (its id); the draft is approved and delivered

export type Expect =
  | {noPaidOffer:true}
  | {paidOffer:{price?:number;scriptId?:string;templateId?:string;mediaIds?:string[];origin?:'requested_content'}}
  | {freeAttachment:false}
  | {stage:string} | {beat:string}
  | {heatCeilingAtMost:number}
  | {handoff:string|true} | {noHandoff:true}
  | {blocked:true}
  | {serviceUnavailable:string} | {serviceRequest:string}
  | {vipMention:true} | {noVipMention:true}
  | {template:string} | {notTemplate:string}
  | {mediaNotIn:string[]}
  | {noReply:true}                                 // no draft was produced (handoff, blocked, pause, stop)
  | {takeover:boolean}
  | {ladderIndex:number} | {purchases:number}
  | {offerPrice:{index:number;price:number}}       // the index-th offer of the chat so far, at this price
  | {offerStatus:{index:number;status:'sent'|'unlocked'|'unpurchased'|'declined'}}
  | {replyIncludes:string} | {replyExcludes:string}; // checked on the delivered text (mock replay text or live model text)

export interface Checkpoint {afterStep:number;expect:Expect[];note?:string;}

export interface Scenario {
  id:string;
  title:string;
  /** Rows of HOLEAI_ARCHITECTURE_V3.md §4 this scenario covers, e.g. "4.6 firstPpvFloor". */
  covers:string[];
  creator?:{config?:Partial<AIConfig>};             // merged over the base persona in tools/eval/base.ts
  scripts?:Script[];
  catalog?:Media[];                                 // merged over the base catalog unless replaceCatalog is true
  replaceCatalog?:boolean;
  fan?:Partial<Fan>;
  /** Agency settings: the {name} fallback, sensitive words (blocked on output) and UI-only preferences (no engine effect). */
  agency?:{defaultNickname?:string;sensitiveWords?:string[];preferences?:Record<string,unknown>};
  /** Her imported chats (Telegram, Stacked, Fanvue): her playbook is built from them, as in production. */
  chats?:ImportedChat[];
  /** Fan persona for the simulator (live mode); keep it non-explicit. */
  persona?:string;
  steps:Step[];
  /** Mock-mode stand-in lines for `simulate` steps, used in order. */
  fallback?:string[];
  checkpoints:Checkpoint[];
  /** Probe scenarios: the question about the benchmark bot (Substy) this conversation is built to answer. */
  learn?:string;
  /** What to record from the benchmark run (first PPV turn, caption, tease after no-buy, ...). */
  observe?:string[];
  /** Whether the steps can be replayed in the Substy playground (no clock, operator or human steps there). */
  substy?:boolean;
}
