// Model stack move 2026-11-29 (owner: "update deepseek model"; bake-off in /opt/holeai/backups/model-1129-REPORT.txt).
// DeepSeek V3.2 -> DeepSeek V4.1 Flash (Oct 17 2026 snapshot), Brain and writer, each on its own host list; Grok 4.3 stays the backup.
// Why the hosts differ: on the labelled Brain bench and on 119 real Stacked readings some hosts return the Brain's evidence array
// empty (every reading then turns "uncertain" and nothing is ever offered), so the Brain list holds only hosts that came back clear
// with a quote on 90%+ of readings. The writer has no evidence step; its list is the fastest hosts that answered every turn.
// V4.1 Flash reasons by default on most hosts: without reasoning off it spent the Brain's whole 1,400-token budget thinking
// (MEASURED 19 of 67 valid, all 3 hard limits lost), so every call to it sends reasoning:{enabled:false}.
// Not pinned (app.ts is): the one-time move runs from push.ts register, beside the chat-loop routes.
import type {Store} from './store.ts';

export const OLD_MODEL='deepseek/deepseek-v3.2';
export const FLASH_MODEL='deepseek/deepseek-v4.1-flash-1017';
/** Brain hosts (TARGET 90%+ clear with an accepted quote; MEASURED in the report). */
// Labelled bench clear-with-quote / 119 real Stacked readings clear: Fireworks 93% / 91%, Morph 93% / 95%, Parasail 93% / 92%
// (V3.2 on SiliconFlow: 0% / 2%, empty evidence arrays). Baidu (90% real, some empty arrays), Novita, Wafer, Ambient, Nebius,
// Together, Cloudflare and DeepInfra are left off the Brain list on purpose.
export const FLASH_BRAIN_ROUTE=['fireworks','morph','parasail'];
/** Writer hosts (MEASURED median about 1 s a reply on the bake-off). */
// 2026-11-29 writer-side check (writer, voice_check, guard_check alone per host, 30 calls each): fireworks, morph, crusoe 100% valid, no empty bubbles,
// 15/15 must-violate guards caught, no 429. Left off: baidu (429s), inference-net (429s under load), parasail (1 timeout), novita (empty Brain evidence).
export const FLASH_WRITER_ROUTE=['fireworks','morph','crusoe'];
/** Highest list price on each route, per million tokens (OpenRouter endpoints listing 2026-11-29): cost estimates stay on the safe side. */
export const FLASH_BRAIN_PRICE={inputPrice:0.3,outputPrice:1.2};
export const FLASH_WRITER_PRICE={inputPrice:0.3,outputPrice:1.2};

/** Request fields a model needs on every call: DeepSeek V4 models think by default, which eats the token budget. */
export function modelExtras(model:string|undefined):{reasoning?:{enabled:false}} {
  return /^deepseek\/deepseek-v4/.test(model??'')?{reasoning:{enabled:false}}:{};
}

const META='model_stack_2026_11_29';
/**
 * Once per workspace, logged: a saved provider record still on DeepSeek V3.2 moves to V4.1 Flash (writer and Brain separately,
 * each only if it is still on V3.2: a model the owner chose on purpose is never overwritten). The key, limits, switches and the
 * backup writer are kept. No saved record: nothing to move (the code defaults already are V4.1 Flash).
 */
export function migrateModelStack(store:Store,now=Date.now()):{moved:boolean;writer:boolean;brain:boolean} {
  const none={moved:false,writer:false,brain:false};
  if(store.get('meta',META))return none;
  const saved=store.get<any>('secret','provider');
  if(!saved){store.put('meta',META,{at:now,changed:false,reason:'no saved provider record'});return none;}
  const writer=saved.model===OLD_MODEL,brain=saved.brain?.model===OLD_MODEL;
  if(writer||brain){
    store.put('secret','provider',{...saved,...(writer?{model:FLASH_MODEL,providerOnly:[...FLASH_WRITER_ROUTE],...FLASH_WRITER_PRICE}:{}),
      ...(brain?{brain:{...saved.brain,model:FLASH_MODEL,providerOnly:[...FLASH_BRAIN_ROUTE],...FLASH_BRAIN_PRICE}}:{})});
    store.audit('model_stack_changed',{from:{writer:saved.model,brain:saved.brain?.model},to:{writer:writer?FLASH_MODEL:saved.model,brain:brain?FLASH_MODEL:saved.brain?.model},
      writerRoute:writer?FLASH_WRITER_ROUTE:undefined,brainRoute:brain?FLASH_BRAIN_ROUTE:undefined,reason:'2026-11-29 bake-off: V4.1 Flash (owner: update deepseek model)'});
  }
  store.put('meta',META,{at:now,changed:writer||brain,from:{writer:saved.model,writerRoute:saved.providerOnly,brain:saved.brain?.model,brainRoute:saved.brain?.providerOnly}});
  return {moved:writer||brain,writer,brain};
}

const HEADROOM_META='provider_headroom_2026_12_06';
export function ensureProviderHeadroom(store:Store,minTotalUsd=100,now=Date.now()):boolean {
  if(store.get('meta',HEADROOM_META))return false;
  const saved=store.get<any>('secret','provider');
  if(!saved||typeof saved.totalLimit!=='number'||saved.totalLimit>=minTotalUsd){store.put('meta',HEADROOM_META,{at:now,changed:false});return false;}
  store.put('secret','provider',{...saved,totalLimit:minTotalUsd});
  store.audit('provider_headroom_raised',{from:saved.totalLimit,to:minTotalUsd});
  store.put('meta',HEADROOM_META,{at:now,changed:true,from:saved.totalLimit,to:minTotalUsd});
  return true;
}
