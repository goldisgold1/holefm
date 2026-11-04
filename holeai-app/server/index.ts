import 'dotenv/config';
import {existsSync,readFileSync} from 'node:fs';
import {learningCycle} from './learn-cycle.ts';
import {resolve} from 'node:path';
import {createServer} from 'vite';
import staticFiles from '@fastify/static';
import {Store} from './store.ts';
import {createApplication} from './app.ts';
import {createBoundNativeStore} from './production-request-runtime.mjs';
import {toolsHost} from './tools.ts';
import {createServer as createHttpServer} from 'node:http';
import {frontHandler,TenantRegistry,type Workspace} from './front.ts';

const root=resolve(import.meta.dirname,'..'),dataDir=resolve(process.env.CHATBOT_DATA_DIR??resolve(root,'data'));
/**
 * One workspace: its database, the app and its background loops. "main" is the owner's (the server's .env keys are its fallback);
 * a creator account's workspace lives in data/tenants/<id> and brings its own keys (server/front.ts).
 */
async function boot(dir:string,main:boolean):Promise<Workspace&{preparePages:()=>Promise<unknown>}>{
const store=createBoundNativeStore(Store,{main,storePath:resolve(dir,'workspace.sqlite')});
const {app,engine,sync,telegram,autoDescribe,preparePages,prepareLives,autoQa}=await createApplication(store,{tenant:!main,generateDir:resolve(dir,'generate'),keysFile:resolve(dir,'keys.secret'),wavespeedKey:main?process.env.WAVESPEED_API_KEY:undefined,telegramToken:main?process.env.TELEGRAM_BOT_TOKEN:undefined,dropfansKey:main?process.env.DROPFANS_API_KEY:undefined,envKey:main?process.env.OPENROUTER_API_KEY:undefined,stackedKey:main?process.env.STACKED_API_KEY:undefined,stackedBaseUrl:process.env.STACKED_BASE_URL,devTools:process.env.CHATBOT_DEV==='1'||process.env.HOLEAI_DEV_TOOLS==='1',onShutdown:()=>{void app.close().then(()=>process.exit(0));}});
engine.recover();
// A reply a restart cut off before any of it went out is written again (pilot deploys must not leave a fan waiting).
engine.resumeReplies();
// Generate → Tools: the Hole AI desktop app's web tools (server/tools.ts); the page is built into dist-tools.
toolsHost(root,dir).register(app);
// Generate mode is its own page (Create · Vault · Models · Tools); it checks the sign-in itself.
if(existsSync(resolve(root,'dist/generate.html'))&&process.env.CHATBOT_DEV!=='1')app.get('/generate',async(_req,reply)=>reply.type('text/html').send(readFileSync(resolve(root,'dist/generate.html'))));
if(existsSync(resolve(root,'dist-tools/index.html')))await app.register(staticFiles,{root:resolve(root,'dist-tools'),prefix:'/generate/tools/',decorateReply:false});
if(existsSync(resolve(root,'dist/index.html'))&&process.env.CHATBOT_DEV!=='1'){
  await app.register(staticFiles,{root:resolve(root,'dist')});
}else{
  const vite=await createServer({root,server:{middlewareMode:true,hmr:false},appType:'custom'});
  app.setNotFoundHandler(async(req,reply)=>{
    if(req.url.startsWith('/api/'))return reply.code(404).send({error:'API route not found'});
    reply.hijack();
    vite.middlewares(req.raw,reply.raw,async()=>{try{const html=await vite.transformIndexHtml(req.url,readFileSync(resolve(root,'index.html'),'utf-8'));reply.raw.setHeader('Content-Type','text/html');reply.raw.end(html);}catch{reply.raw.statusCode=500;reply.raw.end('Preview error');}});
  });
  app.addHook('onClose',async()=>{await vite.close();});
}
const interval=setInterval(()=>{void engine.tick().catch(()=>store.audit('engine_tick_failed'));void sync.flush().catch(()=>store.audit('stacked_flush_failed'));void telegram.flush().catch(()=>store.audit('telegram_flush_failed'));void prepareLives().catch(()=>store.audit('prepare_lives_failed'));autoQa.tick();},500);
// Polling is off until an operator sets a poll interval (Model connection → Stacked). Reads only; sending is governed by Live sending.
let lastPoll=0;const poller=setInterval(()=>{const seconds=sync.config().pollSeconds;if(!sync.configured||!seconds||Date.now()-lastPoll<seconds*1000)return;lastPoll=Date.now();void sync.poll().then(()=>autoDescribe()).catch(()=>store.audit('stacked_poll_failed'));},1000);
// Telegram polling is off until an operator sets its poll interval (Model connection → Telegram); sending follows its own Live sending.
// The Learning Loop's cycle (server/learn-cycle.ts): every 6 h, and once a minute after start; trials roll out from the main workspace only.
const cycle=()=>{try{learningCycle(store,Date.now(),main);}catch{store.audit('learning_cycle_failed');}};const learnFirst=setTimeout(cycle,60_000),learnTimer=setInterval(cycle,6*3_600_000);
let lastTg=0;const tgPoller=setInterval(()=>{const seconds=telegram.config().pollSeconds;if(!telegram.configured||!seconds||Date.now()-lastTg<seconds*1000)return;lastTg=Date.now();void telegram.poll().catch(()=>store.audit('telegram_poll_failed'));},1000);
app.addHook('onClose',async()=>{clearInterval(interval);clearInterval(poller);clearInterval(tgPoller);clearTimeout(learnFirst);clearInterval(learnTimer);await engine.shutdown();store.close();});
return {app,store,preparePages,close:async()=>{await app.close();}};
}
const workspaces=new Map<string,Workspace>(),registry=new TenantRegistry(dataDir);
const mainWs=await boot(dataDir,true);workspaces.set('main',mainWs);
for(const t of registry.list())if(!t.disabled)workspaces.set(t.id,await boot(registry.dir(t.id),false));
for(const ws of workspaces.values())await ws.app.ready();
const app=mainWs.app,store=mainWs.store,preparePages=mainWs.preparePages;
const port=Number(process.env.CHATBOT_PORT??8787);
// Local only by default. HOLEAI_BIND (with HOLEAI_LAN_HOSTS in server/app.ts) opens a QA server to the home Wi-Fi, e.g. a phone
// (owner 2026-10-12, QA only); the main server never sets it.
// One server for every workspace: the front router sends each request to the workspace its browser signed in to.
const server=createHttpServer(frontHandler({workspaces,registry,boot:id=>boot(registry.dir(id),false)}));
await new Promise<void>(ok=>server.listen(port,process.env.HOLEAI_BIND||'127.0.0.1',ok));
console.log(`hole.fm local workspace: http://127.0.0.1:${port}${process.env.HOLEAI_PUBLIC_HOST?` (public: https://${process.env.HOLEAI_PUBLIC_HOST})`:''}`);
// Linked Stacked pages: voice line suggestions and vault descriptions are ready without a click (read-only on Stacked).
void preparePages().catch(()=>store.audit('prepare_pages_failed'));
for(const signal of ['SIGINT','SIGTERM'] as const)process.on(signal,()=>{void Promise.all([...workspaces.values()].map(ws=>ws.close())).then(()=>process.exit(0));});
