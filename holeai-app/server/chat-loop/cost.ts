// Chat loop cost per sale (plan Task 11): what the AI costs against the PPV money the AI itself made. Usage rows carry no model id
// on record (checked Nov 22: creator_id is empty on 'usage'), so the spend is the workspace's AI spend, used only while one model
// has real fans; with two or more it is "not on record per model" (null), never split by a guess.
import type {Store} from '../store.ts';
import type {Conversation,Creator} from '../../shared/types.ts';
import {isRealFan} from '../live-learning.ts';
import {load} from './scoreboard.ts';

export function costOf(store:Store,creatorId:string,from:number,to:number):{aiSpendUsd:number|null;aiSales:number;aiUsd:number;perSaleUsd:number|null;perRevenueUsd:number|null} {
  const rows=store.db.prepare(`SELECT creator_id AS c,json_extract(data,'$.cost') AS cost,json_extract(data,'$.createdAt') AS at FROM records WHERE kind='usage'`).all() as {c:string;cost:number|null;at:number|null}[];
  const inWin=rows.filter(r=>(r.at??0)>=from&&(r.at??0)<=to),mine=inWin.filter(r=>r.c===creatorId),untagged=inWin.filter(r=>!r.c);
  const active=store.all<Creator>('creator').filter(c=>store.all<Conversation>('conversation',c.id).some(isRealFan)).length;
  let spend:number|null=mine.reduce((a,r)=>a+(Number(r.cost)||0),0);
  if(untagged.length){spend=active<=1?spend+untagged.reduce((a,r)=>a+(Number(r.cost)||0),0):(mine.length?spend:null);}
  const sales=load(store,creatorId).flatMap(l=>l.sales).filter(s=>s.seller==='ai'&&s.at>=from&&s.at<=to);
  const aiUsd=sales.reduce((a,s)=>a+s.usd,0),round=(x:number)=>Math.round(x*100)/100;
  return {aiSpendUsd:spend===null?null:round(spend),aiSales:sales.length,aiUsd,
    perSaleUsd:spend!==null&&sales.length?round(spend/sales.length):null,perRevenueUsd:spend!==null&&aiUsd>0?Math.round(10000*spend/aiUsd)/10000:null};
}
