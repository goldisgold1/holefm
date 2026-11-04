// Exits 0 when QA is quiet: no reply in flight and no fan message for 90 s.
import {Store} from '../../server/store.ts';
const s=new Store('output/qa-voice-20261011/workspace.sqlite');
const busy=s.all<any>('job').some(j=>['pending','generating','queued','ready'].includes(j.status));
const lastFan=Math.max(0,...s.all<any>('message').filter(m=>m.role==='fan').map(m=>m.at));s.close();
process.exit(!busy&&Date.now()-lastFan>90_000?0:1);
