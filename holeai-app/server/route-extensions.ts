// Extra API routes from modules app.ts builds (owner 2026-10-23). app.ts is hash-pinned by the hole.fm connector (an edit stops its
// vault tools), so a module adds its routes here, per workspace store, and push.ts' register (which app.ts calls with the app) mounts them.
// chat-loop-1122: a mount may carry a key; adding the same key again replaces the earlier mount (a second app built on the same store,
// as tests do, declared the Telegram routes twice). Live there is one app per store, so nothing changes there.
import type {FastifyInstance} from 'fastify';
type Mount=(app:FastifyInstance,me:(req:any)=>{id:string})=>void;
const mounts=new WeakMap<object,{key?:string;mount:Mount}[]>();
export function addRoutes(store:object,mount:Mount,key?:string){mounts.set(store,[...(mounts.get(store)??[]).filter(m=>!key||m.key!==key),{key,mount}]);}
export function mountRoutes(store:object,app:FastifyInstance,me:(req:any)=>{id:string}){for(const m of mounts.get(store)??[])m.mount(app,me);}
