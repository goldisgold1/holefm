// Minimal OpenRouter client for the eval fan simulator and judge. Non-Claude models only; no data retention.
import {existsSync} from 'node:fs';
import {resolve} from 'node:path';
import {DatabaseSync} from 'node:sqlite';

/** The server-side OpenRouter key: OPENROUTER_API_KEY, else the key saved in the local workspace (never printed). */
export function evalKey(root:string):string {
  if(process.env.OPENROUTER_API_KEY)return process.env.OPENROUTER_API_KEY;
  const db=resolve(root,'data','workspace.sqlite');
  if(!existsSync(db))throw new Error('No OpenRouter key: set OPENROUTER_API_KEY or save one in Model connection');
  const sql=new DatabaseSync(db,{readOnly:true});
  try{const row=sql.prepare("SELECT data FROM records WHERE kind='secret' AND id='provider'").get() as {data:string}|undefined;const key=row?JSON.parse(row.data).key:undefined;if(!key)throw new Error('No OpenRouter key saved in Model connection');return key;}
  finally{sql.close();}
}

export interface ChatResult {text:string;cost:number;}

export async function chat(key:string,model:string,messages:{role:string;content:string}[],opts:{providers?:string[];maxTokens?:number;temperature?:number;json?:object}={}):Promise<ChatResult> {
  if(/anthropic|claude/i.test(model))throw new Error('Eval roles never use a Claude model');
  // Rate limits and host hiccups (429, 5xx) are retried with a growing wait, so a long sim or human-test run is not cut short.
  let response:Response;
  for(let attempt=0;;attempt++){
  response=await fetch('https://openrouter.ai/api/v1/chat/completions',{method:'POST',headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json','X-OpenRouter-Title':'HoleAI eval'},
    body:JSON.stringify({model,messages,max_tokens:opts.maxTokens??200,temperature:opts.temperature??0.8,usage:{include:true},
      ...(opts.json?{response_format:{type:'json_schema',json_schema:{name:'out',strict:true,schema:opts.json}}}:{}),
      provider:{data_collection:'deny',require_parameters:!!opts.json,...(opts.providers?.length?{only:opts.providers,allow_fallbacks:opts.providers.length>1}:{})}})});
  if((response.status===429||response.status>=500)&&attempt<5){await new Promise(done=>setTimeout(done,Math.min(30,2**(attempt+1))*1000));continue;}
  break;
  }
  if(!response.ok)throw new Error(`OpenRouter HTTP ${response.status}: ${(await response.text().catch(()=>'')).replace(/s+/g,' ').slice(0,160)}`);
  const body:any=await response.json();
  return {text:String(body?.choices?.[0]?.message?.content??'').trim(),cost:Number(body?.usage?.cost??0)};
}
