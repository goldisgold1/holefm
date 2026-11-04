// The owner's spot check (launch gate): chosen QA auto-fan chats as one phone-friendly page, numbered, so the owner can answer
// "2 👍, 5 🚩 because …" from anywhere (QA itself is local-only). Test chats only (simulated fans); read from a copy.
//   npx tsx tools/eval/spot-check.ts --chats "Evan buyer,Jake slowsext,Josh shy" [--since 12:14]
import {copyFileSync,existsSync,mkdirSync,mkdtempSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {DatabaseSync} from 'node:sqlite';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const from=resolve(root,opt('from')??'output/qa-voice-20261011/workspace.sqlite');
const dir=mkdtempSync(join(tmpdir(),'spot-')),copy=join(dir,'w.sqlite');
copyFileSync(from,copy);for(const x of ['-wal','-shm'])if(existsSync(from+x))copyFileSync(from+x,copy+x);
const db=new DatabaseSync(copy,{readOnly:true});
const wanted=(opt('chats')??'').split(',').map(s=>s.trim().toLowerCase()).filter(Boolean);
const since=opt('since')?(()=>{const [h,m]=opt('since')!.split(':').map(Number);const d=new Date();d.setHours(h,m,0,0);return d.getTime();})():0;
const convs=(db.prepare("select data from records where kind='conversation'").all() as any[]).map(r=>JSON.parse(r.data))
  .filter(c=>c.playground?.auto&&wanted.includes(`${c.fan.name} ${c.playground.auto.persona}`.toLowerCase()));
const msgs=(db.prepare("select data from records where kind='message'").all() as any[]).map(r=>JSON.parse(r.data));
const esc=(s:string)=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
const time=(t:number)=>new Date(t).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
let n=0;
const sections=convs.map(c=>{
  const ms=msgs.filter(m=>m.conversationId===c.id).sort((a,b)=>a.at-b.at);
  let lastJob:string|undefined,out='';
  for(const m of ms){
    const her=m.role!=='fan',fresh=her&&m.jobId!==lastJob;if(her)lastJob=m.jobId;else lastJob=undefined;
    const label=fresh?`<span class="n">${++n}</span>`:'';
    const offer=m.offer?.price!==undefined?`<span class="ppv">${m.offer.price?`PPV $${m.offer.price}`:'free pic'}${m.offer.unlocked||m.purchasedAt?' · unlocked':''}</span>`:'';
    const old=since&&m.at<since?' old':'';
    out+=`<div class="row ${her?'her':'him'}${old}">${label}<div class="b">${esc(String(m.content))}${offer}</div><time>${time(m.at)}</time></div>`;
  }
  return `<section><h2>${esc(c.fan.name)} · ${esc(c.playground.auto.persona)}</h2>${out}</section>`;
}).join('');
const html=`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Spot check</title><style>
:root{--bg:#fff;--text:#111;--muted:#666;--her:#7c5cff;--him:#eee}
@media (prefers-color-scheme:dark){:root{--bg:#111;--text:#eee;--muted:#999;--him:#2a2a2a}}
body{margin:0;padding:16px;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,sans-serif;max-width:640px}
h1{font-size:18px;margin:0 0 4px}p.sub{color:var(--muted);margin:0 0 16px;font-size:13px}
h2{font-size:15px;margin:22px 0 8px;padding-top:12px;border-top:1px solid var(--him)}
.row{display:flex;align-items:flex-end;gap:6px;margin:3px 0}.row.her{flex-direction:row-reverse}
.b{max-width:78%;padding:7px 11px;border-radius:16px;background:var(--him);white-space:pre-wrap;word-break:break-word}
.her .b{background:var(--her);color:#fff}.n{font-size:11px;font-weight:700;min-width:22px;height:22px;border-radius:11px;background:var(--text);color:var(--bg);display:grid;place-items:center}
time{font-size:10px;color:var(--muted);white-space:nowrap}.ppv{display:block;font-size:11px;opacity:.85;margin-top:3px}.old{opacity:.45}
</style></head><body><h1>Spot check: ${convs.length} test chats</h1><p class="sub">Test fans only. Her replies are numbered. Reply in chat like "3 👍, 7 🚩 because …".${since?' Faded lines are from before the latest fixes.':''}</p>${sections}</body></html>`;
mkdirSync(resolve(root,'output','evals'),{recursive:true});
const file=resolve(root,'output','evals',`spot-check-${new Date().toISOString().slice(0,16).replace(/[:T]/g,'-')}.html`);
writeFileSync(file,html);db.close();
console.log(`${convs.length} chats, ${n} replies → ${file}`);
