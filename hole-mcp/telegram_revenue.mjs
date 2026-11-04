/** Telegram (incl. confirmed DropFans) revenue from SAVED HoleAI records only (owner-approved 2026-10-18). */
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
const PERIODS=new Set(['day','week','month','year','all']);
let mod;
export async function telegramRevenueCall(i,a,{chatStore,creator,chatApp,permitted}){
  const period=a.period??'month';
  if(!PERIODS.has(period))throw Object.assign(new Error('period must be day, week, month, year or all'),{code:'invalid_arguments',status:400});
  const {store,user}=await chatStore(i);
  if(!permitted(user,'/api/telegram/dash/analytics-detail','GET'))throw Object.assign(new Error('The current native permission rejects this read'),{code:'forbidden',status:403});
  mod??=await import(pathToFileURL(join(chatApp,'server/telegram-analytics.ts')).href);
  const ids=a.creator_id?[a.creator_id]:i.creator_ids;
  const creators=[];
  for(const id of ids){
    creator(i,user,id);
    const detail=mod.telegramAnalyticsDetail(store,id,period);
    if(a.creator_id||detail.count>0||detail.gross>0||detail.prevGross>0)creators.push({creator_id:id,...detail});
  }
  const total=Math.round(creators.reduce((n,c)=>n+(c.gross||0),0)*100)/100;
  return {period,total_gross_usd:total,creators,source:'Saved Telegram purchases and tips (DropFans sales confirmed by reconcile); simulated activity excluded'};
}
