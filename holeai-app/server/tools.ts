// Generate → Tools (owner 2026-10-12): the Hole AI desktop app's tools on the web. Its page is built from apps/holeai-tools
// into dist-tools (served at /generate/tools/ to signed-in accounts); the AI-API tools reach their APIs and API-key handlers
// through the tools host (apps/holeai-tools/host/host.cjs), a child process on 127.0.0.1 started on first use. Tools that work
// on files with ffmpeg, Python or exiftool stay in the desktop app: the host has no file system or program access for the page.
import {spawn,type ChildProcess} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {request} from 'node:http';
import {resolve} from 'node:path';
import type {FastifyInstance} from 'fastify';

export function toolsHost(root:string,dataDir:string){
  const token=randomBytes(24).toString('hex');
  let child:ChildProcess|undefined,starting:Promise<number>|undefined;
  function start(){
    if(starting)return starting;
    starting=new Promise<number>((ok,fail)=>{
      // Only what Node needs to run: no API keys or other secrets from this server's environment.
      const env:Record<string,string>={TOOLS_TOKEN:token,TOOLS_PORT:'0',TOOLS_WORKSPACE:resolve(dataDir,'tools')};
      for(const k of ['PATH','Path','SystemRoot','SYSTEMROOT','windir','TEMP','TMP','HOME','USERPROFILE','LANG'])if(process.env[k])env[k]=process.env[k]!;
      const proc=spawn(process.execPath,[resolve(root,'apps/holeai-tools/host/host.cjs')],{env,stdio:['ignore','pipe','pipe'],windowsHide:true});
      child=proc;let out='';
      const timer=setTimeout(()=>fail(new Error('The tools did not start')),20000);
      proc.stdout!.on('data',d=>{out+=String(d);const m=/HOLEAI_TOOLS_LISTENING (\d+)/.exec(out);if(m){clearTimeout(timer);ok(Number(m[1]));}});
      proc.stderr!.on('data',d=>{out+=String(d);});
      proc.on('exit',()=>{clearTimeout(timer);child=undefined;starting=undefined;fail(new Error('The tools stopped'));});
    });
    starting.catch(()=>{starting=undefined;});
    return starting;
  }
  const stop=()=>{child?.kill();child=undefined;starting=undefined;};

  /** /api/generate/tools/* → the host, as is (uploads and event streams included). Sign-in and CSRF are checked before. */
  function register(app:FastifyInstance){
    app.register(async scope=>{
      scope.removeAllContentTypeParsers();
      scope.addContentTypeParser('*',(_req,payload,done)=>done(null,payload));
      scope.all('/api/generate/tools/*',async(req,reply)=>{
        let port:number;
        try{port=await start();}catch(error){return reply.code(503).send({ok:false,error:{message:(error as Error).message}});}
        reply.hijack();
        const headers:Record<string,string>={'x-tools-token':token};
        for(const h of ['content-type','range','x-proxy-method','x-proxy-headers','accept'])if(req.headers[h])headers[h]=String(req.headers[h]);
        const up=request({host:'127.0.0.1',port,method:req.method,path:req.url,headers},res=>{
          const pass:Record<string,string|string[]>={};
          for(const [k,v] of Object.entries(res.headers))if(v!==undefined&&!['connection','transfer-encoding'].includes(k))pass[k]=v as string;
          reply.raw.writeHead(res.statusCode??502,{...pass,'cache-control':'no-store','x-content-type-options':'nosniff'});
          res.pipe(reply.raw);
        });
        up.on('error',error=>{if(!reply.raw.headersSent)reply.raw.writeHead(502,{'content-type':'application/json'});reply.raw.end(JSON.stringify({ok:false,error:{message:`Tools: ${error.message}`}}));});
        req.raw.on('close',()=>{if(!reply.raw.writableEnded)up.destroy();});
        const body=req.body as NodeJS.ReadableStream|undefined;
        if(body&&typeof (body as any).pipe==='function'&&!['GET','HEAD'].includes(req.method))body.pipe(up);else up.end();
      });
    });
    app.addHook('onClose',async()=>stop());
  }
  return {register,stop};
}
