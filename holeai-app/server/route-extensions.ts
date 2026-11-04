// Extra API routes from modules app.ts builds (owner 2026-10-23). app.ts is hash-pinned by the hole.fm connector (an edit stops its
// vault tools), so a module adds its routes here, per workspace store, and push.ts' register (which app.ts calls with the app) mounts them.
import type {FastifyInstance} from 'fastify';
type Mount=(app:FastifyInstance,me:(req:any)=>{id:string})=>void;
const mounts=new WeakMap<object,Mount[]>();
export function addRoutes(store:object,mount:Mount){mounts.set(store,[...(mounts.get(store)??[]),mount]);}
export function mountRoutes(store:object,app:FastifyInstance,me:(req:any)=>{id:string}){for(const m of mounts.get(store)??[])m(app,me);}
