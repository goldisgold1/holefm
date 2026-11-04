// V1 live Stacked check — READ ONLY. Run: npx tsx tools/stacked-live-check.ts [creatorUserId] [--pilot=fanUserId,fanUserId]
// Reads STACKED_API_KEY from .env, uses its own data folder (output/v1-live-check), never calls a model,
// and refuses any non-GET request to Stacked, so nothing can be sent to a fan.
import 'dotenv/config';
import {mkdirSync,writeFileSync,rmSync} from 'node:fs';
import {resolve} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Conversation,type Creator} from '../shared/types.ts';

export interface LiveCheckResult {
  account?:{type:string;id:string};keyPrefix?:string;scopes?:string[];creators:{userId:string;username:string}[];
  linkedCreatorUserId?:string;synced?:{assets:number;lists:number;chats:number};polled?:{messages:number;payments:number};
  conversations:number;requests:{method:string;path:string;status:number}[];error?:string;
}

/** Wraps fetch so only GET reaches Stacked; anything else throws before leaving the machine. */
export function readOnlyFetch(base:typeof fetch,log:LiveCheckResult['requests']):typeof fetch {
  return (async(input:any,init:RequestInit={})=>{
    const method=(init.method??'GET').toUpperCase(),url=new URL(String(input));
    if(method!=='GET')throw new Error(`Read-only check refused ${method} ${url.pathname}`);
    const response=await base(input,init);log.push({method,path:url.pathname,status:response.status});return response;
  }) as typeof fetch;
}

export async function runLiveCheck(opts:{key:string;dataDir:string;creatorUserId?:string;pilotFanUserIds?:string[];fetchImpl?:typeof fetch}):Promise<LiveCheckResult>{
  const result:LiveCheckResult={creators:[],conversations:0,requests:[]};
  rmSync(opts.dataDir,{recursive:true,force:true});mkdirSync(opts.dataDir,{recursive:true});
  const store=new Store(resolve(opts.dataDir,'workspace.sqlite'));
  const {app,sync}=await createApplication(store,{stackedKey:opts.key,stackedFetch:readOnlyFetch(opts.fetchImpl??fetch,result.requests)});
  try{
    await app.ready();
    const status:any=await sync.status();
    if(status.lastError)throw new Error(status.lastError);
    result.account=status.me?.account;result.keyPrefix=status.me?.keyPrefix;result.scopes=status.me?.scopes;
    result.creators=(status.creators??[]).map((c:any)=>({userId:c.userId,username:c.username}));
    const target=opts.creatorUserId??(result.creators.length===1?result.creators[0].userId:undefined);
    if(!target){result.error=result.creators.length?'Several creators are reachable: rerun with the creatorUserId to link':'The key reaches no creators';return result;}
    const local:Creator={id:'stacked-live-check',name:'Live check',platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,humanChatters:false,vaultAutoSelect:false}};
    store.put('creator',local.id,local,local.id);store.put('scripts',local.id,[],local.id);store.put('catalog',local.id,[],local.id);
    // Only pilot fans' chats are imported; with none, the check still lists chats but reads no fan messages.
    sync.saveConfig({links:{[local.id]:target},liveSend:false,pollSeconds:0,pilotFanUserIds:opts.pilotFanUserIds??[]});
    result.linkedCreatorUserId=target;
    result.synced=await sync.sync(local.id);
    result.polled=await sync.poll();
    result.conversations=store.all<Conversation>('conversation',local.id).length;
    if(store.all('outbox').length)throw new Error('Unexpected outbox items in a read-only check');
  }catch(error){result.error=(error as Error).message;}
  finally{await app.close();store.close();}
  return result;
}

if(import.meta.url===`file:///${process.argv[1]?.replace(/\\/g,'/')}`||process.argv[1]?.endsWith('stacked-live-check.ts')){
  const key=process.env.STACKED_API_KEY;
  if(!key){console.error('STACKED_API_KEY is not set in creator-chatbot/.env');process.exit(1);}
  const dataDir=resolve(import.meta.dirname,'..','output','v1-live-check');
  const args=process.argv.slice(2),pilot=args.find(a=>a.startsWith('--pilot='))?.slice(8).split(',').filter(Boolean);
  const result=await runLiveCheck({key,dataDir,creatorUserId:args.find(a=>!a.startsWith('--')),pilotFanUserIds:pilot});
  writeFileSync(resolve(dataDir,'report.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify({...result,requests:`${result.requests.length} GET requests (${result.requests.filter(r=>r.status>=400).length} errors)`},null,2));
  process.exit(result.error?2:0);
}
