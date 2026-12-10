// PKG5 1130: the routes behind "Copy from another page" (Selling, Funnel pacing, Scripts) and the Voice checklist's new items.
// Mounted from push.ts beside the chat loop's, because app.ts is hash-pinned. Owner, COO and Manager only (the roles that edit
// her AI settings); counts and names only, never chat text.
import type {FastifyInstance} from 'fastify';
import {z} from 'zod';
import type {Store} from './store.ts';
import type {Creator} from '../shared/types.ts';
import {users} from './accounts.ts';
import {copySetup,setupStatus} from './setup-copy.ts';

const EDITORS=new Set(['owner','coo','manager']);
const isDemo=(id:string)=>/^[a-z]{2,5}_demo_/.test(id);
export function setupRoutes(store:Store,app:FastifyInstance,me:(req:any)=>{id:string}|undefined){
  const editor=(req:any,reply:any)=>{const u=me(req),role=u?users(store).find(x=>x.id===u.id)?.role:undefined;reply.header('Cache-Control','no-store');
    if(!role||!EDITORS.has(role)){reply.code(403).send({error:'Only the owner, COO or a manager can change her setup'});return false;}return true;};
  const page=(id:unknown)=>{const s=String(id??'').slice(0,200);if(!store.get('creator',s))throw new Error('No such page');return s;};
  app.get('/api/setup/pages',async(req:any,reply:any)=>{if(!editor(req,reply))return;
    return {pages:store.all<Creator>('creator').filter(c=>!isDemo(c.id)).map(c=>({id:c.id,name:c.name}))};});
  app.get('/api/setup/:id/status',async(req:any,reply:any)=>{if(!editor(req,reply))return;return setupStatus(store,page(req.params.id));});
  app.post('/api/setup/:id/copy',async(req:any,reply:any)=>{if(!editor(req,reply))return;
    const b=z.object({from:z.string().max(200),part:z.enum(['selling','pacing','scripts'])}).strict().parse(req.body);
    try{return copySetup(store,page(req.params.id),page(b.from),b.part,Date.now());}catch(e){reply.code(409);return {error:(e as Error).message};}});
}
