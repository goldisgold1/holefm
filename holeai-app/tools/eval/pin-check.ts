// Chat loop preflight (plan 2026-11-22-chat-loop, Task 1): read-only check that no pinned HoleAI file changed.
// Two checks: (1) every path the connector's pin files record (chat_parity source-pins.json, native_compat profile.json, all
// releases) still hashes to one of its recorded sha256 values; (2) the plan's do-not-edit list still matches the snapshot taken
// before the chat loop build (`--snapshot` writes it once). Prints counts and paths only.
import {createHash} from 'node:crypto';
import {existsSync,readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';

const APP='/opt/holeai/app',REL='/opt/hole-mcp/releases',SNAP=join(APP,'tools/eval/chat-loop-pin-snapshot.json');
export const DO_NOT_EDIT=['server/app.ts','server/accounts.ts','server/crm.ts','server/engine.ts','server/scopes.ts','server/store.ts',
  'server/front.ts','server/generate.ts','server/index.ts','server/keys.ts','server/team.ts','server/wavespeed.ts','shared/types.ts','shared/generate-prompts.json'];
const sha=(p:string)=>existsSync(p)?createHash('sha256').update(readFileSync(p)).digest('hex'):'missing';

function recorded():Map<string,Set<string>>{
  const out=new Map<string,Set<string>>(),add=(p:string,h:string)=>{(out.get(p)??out.set(p,new Set()).get(p)!).add(h);};
  if(!existsSync(REL))return out;
  for(const r of readdirSync(REL)){
    const sp=join(REL,r,'chat_parity_candidate/source-pins.json');
    if(existsSync(sp))for(const [k,v] of Object.entries(JSON.parse(readFileSync(sp,'utf8')) as Record<string,string>))if(/^(server|shared)\//.test(k))add(k,v);
    const pf=join(REL,r,'production_release_integration_candidate/native_compat/profile.json');
    if(existsSync(pf)){const walk=(o:unknown):void=>{if(Array.isArray(o)){o.forEach(walk);return;}if(o&&typeof o==='object')for(const [k,v] of Object.entries(o)){
      if(typeof v==='string'&&/^[0-9a-f]{64}$/.test(v)&&k.includes('holeai/')){const p=k.split('holeai/')[1];if(/^(server|shared)\//.test(p))add(p,v);}walk(v);}};
      walk(JSON.parse(readFileSync(pf,'utf8')));}
  }
  return out;
}

export function check():{ok:boolean;files:number;bad:string[]}{
  const bad:string[]=[];const rec=recorded();
  for(const [p,hs] of rec)if(!hs.has(sha(join(APP,p))))bad.push(`${p} (not a pinned hash)`);
  if(existsSync(SNAP)){const snap=JSON.parse(readFileSync(SNAP,'utf8')) as Record<string,string>;
    for(const [p,h] of Object.entries(snap))if(sha(join(APP,p))!==h)bad.push(`${p} (changed since the chat loop snapshot)`);}
  else bad.push('no snapshot yet: run with --snapshot once before editing');
  return {ok:!bad.length,files:new Set([...rec.keys(),...DO_NOT_EDIT]).size,bad};
}

if(process.argv[1]?.endsWith('pin-check.ts')){
  if(process.argv.includes('--snapshot')){
    if(existsSync(SNAP)){console.log('snapshot exists, left as is');}
    else{writeFileSync(SNAP,JSON.stringify(Object.fromEntries(DO_NOT_EDIT.map(p=>[p,sha(join(APP,p))])),null,1));console.log(`snapshot written (${DO_NOT_EDIT.length} files)`);}
  }
  const r=check();
  if(r.ok){console.log(`pins ok (${r.files} files)`);process.exit(0);}
  console.log('PINS CHANGED:\n'+r.bad.join('\n'));process.exit(1);
}
