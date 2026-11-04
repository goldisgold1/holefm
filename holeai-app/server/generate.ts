// Generate mode (owner 2026-10-12: aio.fm's studio, rebuilt in the HoleAI chatting theme, at /generate). Create (Generate ·
// Playground · Results), Vault, Models and Tools. Everything a person makes or uploads is stored here (files on disk, records
// in the store, per account) so the Vault, Results and the image/video pickers read one place. Runs go to WaveSpeed: their
// inputs are uploaded to WaveSpeed first (media/upload/binary) and their outputs are downloaded into the Vault when done.
import {mkdirSync,writeFileSync,existsSync,statSync,createReadStream,unlinkSync,readFileSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import sharp from 'sharp';
import {withNativeAdmission,withNativeAdmissionSync,nativeEffect} from './production-native-writers.mjs';
import {readOriginalBytes} from './production-upload.mjs';
import {z} from 'zod';
import type {FastifyInstance} from 'fastify';
import type {Store} from './store.ts';
import type {WaveSpeed,WsModel} from './wavespeed.ts';

export type MediaSource='generated'|'uploaded'|'scraped'|'edited';
export type MediaKind='image'|'video'|'audio';
export interface GenAsset {id:string;userId:string;kind:MediaKind;source:MediaSource;name:string;mime:string;ext:string;size:number;width?:number;height?:number;
  createdAt:number;jobId?:string;modelId?:string;modelLabel?:string;prompt?:string;characterIds:string[];collectionIds:string[];thumb?:boolean;wsUrl?:string;wsUrlAt?:number}
export interface ProductionOriginalUploads {url(a:GenAsset,current:()=>GenAsset,read:()=>Buffer,send:(bytes:Buffer)=>Promise<string>,cache:(url:string,at:number)=>void):Promise<string>}
export interface GenCollection {id:string;userId:string;name:string;createdAt:number}
export interface GenCharacter {id:string;userId:string;name:string;avatarId?:string;referenceIds:string[];notes?:string;createdAt:number}
export interface GenPrompt {id:string;name:string;mode:'sfw'|'nsfw';aspect?:string;image?:string;prompt:string;custom?:boolean}
export type JobKind='playground'|'clone_video'|'face_swap'|'single_image'|'prompt_library';
export interface GenJob {id:string;userId:string;kind:JobKind;modelId:string;label:string;input:Record<string,unknown>;inputAssetIds:string[];characterIds:string[];
  prompt?:string;status:string;getUrl?:string;outputs?:string[];assetIds:string[];error?:string;price:number;createdAt:number;updatedAt:number;batch?:string;request?:unknown;
  /** A two-step run (Clone Video): what starts when this one is done, with its first output as `image`; and the run it started. */
  next?:{modelId:string;label:string;input:Record<string,unknown>;prompt?:string};chainedId?:string}

/** Generate → Settings: each type's prompt and models. Defaults are the owner's own prompts from the Hole AI app ({{refs}} = her
 *  reference photos, {{source}} = the picked image or the clip's first frame, {{notes}} = the notes box). */
export interface GenSettings {faceSwap:{prompt:string;backbone:string};singleImage:{prompt:string;backbone:string};
  cloneVideo:{stillPrompt:string;stillBackbone:string;motionPrompt:string;videoModel:string;keepSound:boolean;orientation:'video'|'image'};promptLibrary:{backbone:string;suffix:string}}
export const DEFAULT_SETTINGS:GenSettings={
  faceSwap:{backbone:'NB2.1',prompt:"Insert the woman from {{refs}} into the scene from {{source}}. Preserve her exact face, identity, hair, body and likeness from {{refs}}. Match the body pose, posture, limb placement, hand position, body angle, camera angle, framing, expression, crop, and composition of {{source}} as closely as possible. Copy the outfit exactly from {{source}} including garment type, cut, fit, length, fabric, and visible folds. Preserve the background from {{source}} exactly. The result should look like a real photo naturally captured in the original scene, with realistic anatomy and accurate body proportions. Don't keep the face of {{source}}. Keep effects and lighting of {{source}} identical. Keep expressions identical as {{source}}. Remove any text overlays. {{notes}}"},
  singleImage:{backbone:'NB2.1',prompt:'Create a new photorealistic image that keeps the face identity, hair and body proportions of the woman in {{refs}}, using {{source}} only as visual direction: a similar pose, outfit style, framing, background, lighting, camera angle and social-media aesthetic, not an exact copy. {{notes}}'},
  cloneVideo:{stillBackbone:'gpt2',stillPrompt:'Swap the face, hair, body and skin tone of {{refs}} into {{source}}, and keep the setting, facial expression, pose and lighting of {{source}}.',
    motionPrompt:'Recreate the selected source motion with the created character. Preserve the original camera rhythm, body motion, pose timing, framing, and social reel realism. {{notes}}',videoModel:'standard',keepSound:true,orientation:'video'},
  promptLibrary:{backbone:'NBP',suffix:'The woman is the one in {{refs}}: keep her exact face, hair and body. {{notes}}'}};
/** A prompt template with her references as images 1…n and the source as the image after them. */
export function fillPrompt(template:string,refs:number,notes='',source=true){
  const list=Array.from({length:refs},(_,i)=>`@image_${i+1}`).join(' ');
  return template.replaceAll('{{refs}}',list).replaceAll('{{source}}',source?`@image_${refs+1}`:'the scene').replaceAll('{{notes}}',notes.trim()).replace(/[ \t]{2,}/g,' ').trim();
}

/** Face Swap and Single Image run on one of these (aio.fm's picker; AIO Pose Swap needs a character LoRA, so it is shown locked). */
export const BACKBONES:Record<string,{label:string;modelId:string}>={
  'NB2.1':{label:'Nano Banana 2.1',modelId:'google/nano-banana-2.1/edit'},NBP:{label:'Nano Banana Pro',modelId:'google/nano-banana-pro/edit'},
  SD5:{label:'Seedream 5.0 Pro',modelId:'bytedance/seedream-v5.0-pro/edit'},'Wan 2.7':{label:'Wan 2.7',modelId:'alibaba/wan-2.7/image-edit'},
  gpt2:{label:'GPT Image 2',modelId:'openai/gpt-image-2/edit'}};
/** Clone Video: your model in the clip, same motion and sound (Kling motion control). */
export const VIDEO_MODELS:Record<string,{label:string;modelId:string}>={
  standard:{label:'Standard',modelId:'kwaivgi/kling-v3.0-std/motion-control'},pro:{label:'Pro',modelId:'kwaivgi/kling-v3.0-pro/motion-control'}};

const MIME:Record<string,string>={jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',gif:'image/gif',avif:'image/avif',heic:'image/heic',
  mp4:'video/mp4',mov:'video/quicktime',webm:'video/webm',m4v:'video/mp4',mp3:'audio/mpeg',wav:'audio/wav',m4a:'audio/mp4'};
const extOf=(name:string,mime?:string)=>{const e=/\.([a-z0-9]{2,5})(?:$|\?)/i.exec(name)?.[1]?.toLowerCase();if(e&&MIME[e])return e;return Object.entries(MIME).find(([,m])=>m===mime)?.[0]??'bin';};
const kindOf=(mime:string):MediaKind=>mime.startsWith('video/')?'video':mime.startsWith('audio/')?'audio':'image';
const cleanName=(s:string)=>s.replace(/[\\/:*?"<>|\x00-\x1f]+/g,' ').trim().slice(0,140)||'file';

/** The model field her reference photos go into: its list-of-images field (WaveSpeed names it per model). */
export function refField(params:Record<string,any>):string|undefined {
  const lists=Object.entries(params).filter(([k,p])=>p?.type==='array'&&/(^|_)(images?|image_urls?|reference_images?|reference_image_urls?|ref_images?|input_images?)$/.test(k)).map(([k])=>k);
  return ['images','reference_images','image_urls','reference_image_urls'].find(k=>lists.includes(k))??lists[0];
}
/** wavespeedFor: the signed-in account's WaveSpeed (a member's own key, the owner's workspace key); undefined when none is set. */
export function createGenerate(store:Store,dir:string,wavespeedFor:(userId:string)=>WaveSpeed|undefined,fetchImpl:typeof fetch=fetch,productionUploads?:ProductionOriginalUploads){
  const need=(userId:string)=>{const w=wavespeedFor(userId);if(!w)throw new Error('Add your WaveSpeed API key in Settings → Connections');return w;};
  const mediaDir=join(dir,'media'),thumbDir=join(dir,'thumbs');
  mkdirSync(mediaDir,{recursive:true});mkdirSync(thumbDir,{recursive:true});
  const file=(a:GenAsset)=>join(mediaDir,`${a.id}.${a.ext}`);
  const assets=(userId:string)=>store.all<GenAsset>('gen_asset',userId);
  const asset=(userId:string,id:string)=>{const a=store.get<GenAsset>('gen_asset',id);if(!a||a.userId!==userId)throw new Error('Not found');return a;};
  const save=(a:GenAsset)=>store.put('gen_asset',a.id,a,a.userId);

  /** Stores a file in the Vault (an image also gets a small preview). */
  async function addMedia(userId:string,bytes:Buffer,meta:{name:string;mime?:string;source:MediaSource;jobId?:string;modelId?:string;modelLabel?:string;prompt?:string;characterIds?:string[]}){
    return withNativeAdmission(store,async()=>{
      const ext=extOf(meta.name,meta.mime),mime=meta.mime&&meta.mime!=='application/octet-stream'?meta.mime.split(';')[0]:MIME[ext]??'application/octet-stream';
      const a:GenAsset={id:randomUUID(),userId,kind:kindOf(mime),source:meta.source,name:cleanName(meta.name),mime,ext,size:bytes.length,createdAt:Date.now(),
        jobId:meta.jobId,modelId:meta.modelId,modelLabel:meta.modelLabel,prompt:meta.prompt?.slice(0,4000),characterIds:meta.characterIds??[],collectionIds:[]};
      writeFileSync(file(a),bytes);
      if(a.kind==='image'){
        try{const img=sharp(bytes,{failOn:'none'});const m=await img.metadata();a.width=m.width;a.height=m.height;
          await img.rotate().resize({width:560,height:560,fit:'inside',withoutEnlargement:true}).webp({quality:78}).toFile(join(thumbDir,`${a.id}.webp`));a.thumb=true;}
        catch{/* shown from the file itself */}
      }
      save(a);return a;
    });
  }
  function removeMedia(a:GenAsset){return withNativeAdmissionSync(store,()=>{store.remove('gen_asset',a.id);for(const p of [file(a),join(thumbDir,`${a.id}.webp`)])try{unlinkSync(p);}catch{}});}

  /** A Vault file as a WaveSpeed input: uploaded once (kept 6 hours), then its WaveSpeed address is used. */
  async function productionUrl(a:GenAsset){
    if(!productionUploads)throw new Error('Production original upload is not configured');
    return productionUploads.url(a,()=>asset(a.userId,a.id),()=>readOriginalBytes(file(asset(a.userId,a.id)),a.size),
      bytes=>need(a.userId).upload(new Blob([new Uint8Array(bytes)],{type:a.mime}),`${a.id}.${a.ext}`),
      (url,at)=>{const fresh=asset(a.userId,a.id);fresh.wsUrl=url;fresh.wsUrlAt=at;save(fresh);});
  }
  async function wsUrl(a:GenAsset){
    if(productionUploads)return productionUrl(a);
    if(a.wsUrl&&a.wsUrlAt&&Date.now()-a.wsUrlAt<6*3600_000)return a.wsUrl;
    const url=await nativeEffect(store,a.userId,'generate.upload',()=>need(a.userId).upload(new Blob([new Uint8Array(readFileSync(file(a)))],{type:a.mime}),`${a.id}.${a.ext}`));
    a.wsUrl=url;a.wsUrlAt=Date.now();save(a);return url;
  }

  // ── Runs ──
  const jobs=(userId:string)=>store.all<GenJob>('gen_job',userId).map(j=>({...j,kind:j.kind??'playground',assetIds:j.assetIds??[],inputAssetIds:j.inputAssetIds??[],characterIds:j.characterIds??[]}));
  async function submit(userId:string,spec:{kind:JobKind;modelId:string;label:string;input:Record<string,unknown>;inputAssetIds:string[];characterIds:string[];prompt?:string;batch?:string;next?:GenJob['next']}){
    const wavespeed=need(userId),m=(await wavespeed.models()).find(x=>x.modelId===spec.modelId);if(!m)throw new Error(`Unknown model ${spec.modelId}`);
    const now=Date.now();let job:GenJob;
    try{const task=await nativeEffect(store,userId,'generate.submit',()=>wavespeed.submit(spec.modelId,spec.input));
      job={id:task.id,userId,...spec,status:task.status,getUrl:task.getUrl,assetIds:[],price:m.basePrice,createdAt:now,updatedAt:now};}
    catch(error){job={id:randomUUID(),userId,...spec,status:'failed',error:(error as Error).message.slice(0,300),assetIds:[],price:0,createdAt:now,updatedAt:now};}
    store.put('gen_job',job.id,job,userId);store.audit('generate_run',{userId,kind:spec.kind,modelId:spec.modelId,price:job.price,status:job.status});
    return job;
  }
  /** Runs still going are checked (at most 10 a call, for an hour); finished outputs are downloaded into the Vault. */
  async function refresh(userId:string){
    const all=jobs(userId),wavespeed=wavespeedFor(userId);
    if(wavespeed)for(const j of all.filter(j=>!['completed','failed'].includes(j.status)&&Date.now()-j.createdAt<3600_000).slice(0,10)){
      try{const t=await wavespeed.result(j);Object.assign(j,{status:t.status||j.status,outputs:t.outputs??j.outputs,error:t.error,updatedAt:Date.now()});}
      catch(e){j.error=(e as Error).message.slice(0,200);}
      if(j.status==='completed'&&j.outputs?.length&&!j.assetIds.length){
        for(const [i,url] of j.outputs.entries()){
          try{const res=await fetchImpl(url);if(!res.ok)throw new Error(`HTTP ${res.status}`);
            const a=await addMedia(userId,Buffer.from(await res.arrayBuffer()),{name:`${j.label} ${i+1}.${extOf(url,res.headers.get('content-type')??'')}`,mime:res.headers.get('content-type')??undefined,source:'generated',jobId:j.id,modelId:j.modelId,modelLabel:j.label,prompt:j.prompt,characterIds:j.characterIds});
            j.assetIds.push(a.id);}
          catch(e){j.error=`Saved ${j.assetIds.length} of ${j.outputs.length}: ${(e as Error).message}`.slice(0,200);}
        }
      }
      // A two-step run: its first output starts the next step (Clone Video: the identity still goes into the clip's motion).
      if(j.status==='completed'&&j.next&&!j.chainedId&&j.outputs?.[0]){
        const n=await submit(userId,{kind:j.kind,modelId:j.next.modelId,label:j.next.label,input:{...j.next.input,image:j.outputs[0]},inputAssetIds:[...j.inputAssetIds.slice(0,1),...j.assetIds.slice(0,1)],characterIds:j.characterIds,prompt:j.next.prompt,batch:j.batch});
        j.chainedId=n.id;
      }
      store.put('gen_job',j.id,j,userId);
    }
    return all.sort((a,b)=>b.createdAt-a.createdAt);
  }

  /** The four Generate types (aio.fm's Create → Generate), each a recipe on a WaveSpeed model. */
  const settings=(userId:string):GenSettings=>{const s=store.get<Partial<GenSettings>>('gen_settings',userId)??{};
    return {faceSwap:{...DEFAULT_SETTINGS.faceSwap,...s.faceSwap},singleImage:{...DEFAULT_SETTINGS.singleImage,...s.singleImage},cloneVideo:{...DEFAULT_SETTINGS.cloneVideo,...s.cloneVideo},promptLibrary:{...DEFAULT_SETTINGS.promptLibrary,...s.promptLibrary}};};
  async function compose(userId:string,b:{type:'clone_video'|'face_swap'|'single_image'|'prompt_library';characterIds:string[];sourceIds:string[];frameIds?:string[];notes?:string;backbone?:string;videoModel?:string;count:number;promptIds?:string[];aspect?:string}){
    const chars=b.characterIds.map(id=>{const c=store.get<GenCharacter>('gen_character',id);if(!c||c.userId!==userId)throw new Error('Pick one of your models');return c;});
    if(!chars.length)throw new Error('Pick a model first (Models → Add)');
    const refIds=[...new Set(chars.flatMap(c=>[c.avatarId,...c.referenceIds]).filter(Boolean) as string[])].slice(0,8);
    if(!refIds.length)throw new Error('Your model needs at least one reference photo (Models)');
    const refs=await Promise.all(refIds.map(id=>wsUrl(asset(userId,id))));
    const cfg=settings(userId),notes=b.notes??'',batch=randomUUID(),out:GenJob[]=[];
    if(b.type==='clone_video'){
      // Two steps (aio.fm's Clone Video): her identity still from the clip's first frame, then that still in the clip's motion and sound.
      if(!b.sourceIds.length)throw new Error('Select a source video');
      const vm=VIDEO_MODELS[b.videoModel??cfg.cloneVideo.videoModel]??VIDEO_MODELS.standard,still=BACKBONES[cfg.cloneVideo.stillBackbone]??BACKBONES.gpt2;
      for(const [k,id] of b.sourceIds.entries()){const src=asset(userId,id);if(src.kind!=='video')throw new Error('Clone Video needs a source video');
        const motion={video:await wsUrl(src),character_orientation:cfg.cloneVideo.orientation,keep_original_sound:cfg.cloneVideo.keepSound,prompt:fillPrompt(cfg.cloneVideo.motionPrompt,refs.length,notes,false)};
        const frameId=b.frameIds?.[k];
        if(frameId){const frame=asset(userId,frameId);if(frame.kind!=='image')throw new Error('The frame must be an image');
          const prompt=fillPrompt(cfg.cloneVideo.stillPrompt,refs.length,notes);
          out.push(await submit(userId,{kind:'clone_video',modelId:still.modelId,label:`Clone Video · identity still`,inputAssetIds:[id,frameId,...refIds],characterIds:b.characterIds,batch,prompt,
            input:{prompt,images:[...refs,await wsUrl(frame)]},next:{modelId:vm.modelId,label:`Clone Video · ${vm.label}`,input:motion,prompt:motion.prompt}}));}
        else out.push(await submit(userId,{kind:'clone_video',modelId:vm.modelId,label:`Clone Video · ${vm.label}`,inputAssetIds:[id,...refIds],characterIds:b.characterIds,batch,prompt:motion.prompt,input:{...motion,image:refs[0]}}));
      }
      return out;
    }
    const bb=BACKBONES[b.backbone??(b.type==='face_swap'?cfg.faceSwap.backbone:b.type==='single_image'?cfg.singleImage.backbone:cfg.promptLibrary.backbone)]??BACKBONES.NBP;
    const params=(prompt:string,images:string[])=>({prompt,images,...(b.aspect?{aspect_ratio:b.aspect}:{})});
    if(b.type==='prompt_library'){
      const library=prompts(userId);const picked=(b.promptIds??[]).map(id=>library.find(p=>p.id===id)).filter(Boolean) as GenPrompt[];
      if(!picked.length)throw new Error('Select at least one prompt');
      const empty=picked.filter(p=>!p.prompt.trim());if(empty.length)throw new Error(`Add the prompt text first: ${empty.map(p=>p.name).join(', ')}`);
      for(const p of picked){const prompt=`${p.prompt.trim()}\n${fillPrompt(cfg.promptLibrary.suffix,refs.length,notes,false)}`.trim();
        for(let i=0;i<b.count;i++)out.push(await submit(userId,{kind:'prompt_library',modelId:bb.modelId,label:p.name,inputAssetIds:refIds,characterIds:b.characterIds,batch,
          prompt,input:{...params(prompt,refs),...(p.aspect&&!b.aspect?{aspect_ratio:p.aspect}:{})}}));}
      return out;
    }
    if(!b.sourceIds.length)throw new Error(b.type==='face_swap'?'Select the image to recreate':'Select an inspiration image');
    const template=b.type==='face_swap'?cfg.faceSwap.prompt:cfg.singleImage.prompt;
    for(const id of b.sourceIds){const src=asset(userId,id);if(src.kind!=='image')throw new Error('Pick an image');const srcUrl=await wsUrl(src);
      const prompt=fillPrompt(template,refs.length,notes);
      for(let i=0;i<b.count;i++)out.push(await submit(userId,{kind:b.type,modelId:bb.modelId,label:`${b.type==='face_swap'?'Face Swap':'Single Image'} · ${bb.label}`,inputAssetIds:[id,...refIds],characterIds:b.characterIds,batch,prompt,input:params(prompt,[...refs,srcUrl])}));}
    return out;
  }

  // ── Prompt Library: aio.fm's prompts (names and covers) plus the team's own; a prompt needs its text before it runs ──
  const seed:GenPrompt[]=(()=>{try{return JSON.parse(readFileSync(new URL('../shared/generate-prompts.json',import.meta.url),'utf8'));}catch{return [];}})();
  function prompts(userId:string){
    const edits=new Map(store.all<GenPrompt&{userId:string}>('gen_prompt',userId).map(p=>[p.id,p] as const));
    return [...seed.map(p=>({...p,...edits.get(p.id)})),...[...edits.values()].filter(p=>p.custom)];
  }

  function register(app:FastifyInstance,me:(req:any)=>{id:string}){
    const uid=(req:any)=>me(req).id;
    const ids=z.array(z.string().max(80)).max(500);
    // Vault
    app.get('/api/generate/assets',async(req:any)=>{
      const q=z.object({source:z.enum(['all','generations','uploaded','scraped','edited']).default('all'),kind:z.enum(['all','image','video']).default('all'),collection:z.string().max(80).optional(),
        character:z.string().max(80).optional(),q:z.string().max(200).optional(),offset:z.coerce.number().int().min(0).default(0),limit:z.coerce.number().int().min(1).max(500).default(200)}).parse(req.query??{});
      const src=q.source==='generations'?'generated':q.source;
      const list=assets(uid(req)).filter(a=>(src==='all'||a.source===src)&&(q.kind==='all'||a.kind===q.kind)&&(!q.collection||a.collectionIds.includes(q.collection))
        &&(!q.character||a.characterIds.includes(q.character))&&(!q.q||`${a.name} ${a.prompt??''}`.toLowerCase().includes(q.q.toLowerCase()))).sort((a,b)=>b.createdAt-a.createdAt);
      return {total:list.length,items:list.slice(q.offset,q.offset+q.limit).map(({wsUrl:_u,wsUrlAt:_t,...a})=>a)};
    });
    app.post('/api/generate/assets/upload',{bodyLimit:1024*1024*1024},async(req:any)=>{
      const bytes=req.body as Buffer;if(!Buffer.isBuffer(bytes)||!bytes.length)throw new Error('Send the file as application/octet-stream');
      const name=decodeURIComponent(String(req.headers['x-file-name']??'upload')),mime=String(req.headers['x-file-type']??'');
      if(!/^(image|video|audio)\//.test(mime)&&!MIME[extOf(name)])throw new Error('Photos, videos and audio only');
      const source=['uploaded','scraped','edited'].includes(String(req.query?.source))?String(req.query.source) as MediaSource:'uploaded';
      return addMedia(uid(req),bytes,{name,mime,source});
    });
    app.get('/api/generate/media/:id',async(req:any,reply)=>{
      const a=asset(uid(req),req.params.id),p=file(a);if(!existsSync(p))return reply.code(404).send({error:'Missing file'});
      const size=statSync(p).size,range=/bytes=(\d*)-(\d*)/.exec(String(req.headers.range??''));
      reply.header('Content-Type',a.mime).header('Accept-Ranges','bytes').header('Cache-Control','private, max-age=86400');
      if(req.query?.download)reply.header('Content-Disposition',`attachment; filename="${encodeURIComponent(a.name.includes('.')?a.name:`${a.name}.${a.ext}`)}"`);
      if(range){const start=range[1]?Number(range[1]):Math.max(0,size-Number(range[2]));const end=range[1]&&range[2]?Math.min(Number(range[2]),size-1):size-1;
        reply.code(206).header('Content-Range',`bytes ${start}-${end}/${size}`).header('Content-Length',end-start+1);return reply.send(createReadStream(p,{start,end}));}
      reply.header('Content-Length',size);return reply.send(createReadStream(p));
    });
    app.get('/api/generate/media/:id/thumb',async(req:any,reply)=>{
      const a=asset(uid(req),req.params.id),t=join(thumbDir,`${a.id}.webp`);
      if(a.thumb&&existsSync(t))return reply.header('Content-Type','image/webp').header('Cache-Control','private, max-age=604800').send(createReadStream(t));
      return reply.redirect(`/api/generate/media/${a.id}`);
    });
    app.patch('/api/generate/assets/:id',async(req:any)=>{
      const a=asset(uid(req),req.params.id),b=z.object({name:z.string().trim().min(1).max(140).optional(),characterIds:ids.optional()}).strict().parse(req.body);
      Object.assign(a,b);save(a);return a;
    });
    app.post('/api/generate/assets/delete',async(req:any)=>{const b=z.object({ids:ids.min(1)}).strict().parse(req.body);let n=0;for(const id of b.ids){try{removeMedia(asset(uid(req),id));n++;}catch{}}return {deleted:n};});
    app.post('/api/generate/assets/collect',async(req:any)=>{
      const b=z.object({ids:ids.min(1),collectionId:z.string().max(80),remove:z.boolean().default(false)}).strict().parse(req.body);
      const c=store.get<GenCollection>('gen_collection',b.collectionId);if(!c||c.userId!==uid(req))throw new Error('Collection not found');
      for(const id of b.ids){const a=asset(uid(req),id);a.collectionIds=b.remove?a.collectionIds.filter(x=>x!==c.id):[...new Set([...a.collectionIds,c.id])];save(a);}
      return {ok:true};
    });
    // Collections
    app.get('/api/generate/collections',async(req:any)=>{const all=assets(uid(req));return store.all<GenCollection>('gen_collection',uid(req)).sort((a,b)=>a.createdAt-b.createdAt).map(c=>({...c,count:all.filter(a=>a.collectionIds.includes(c.id)).length}));});
    app.post('/api/generate/collections',async(req:any)=>{const b=z.object({name:z.string().trim().min(1).max(80)}).strict().parse(req.body);const c:GenCollection={id:randomUUID(),userId:uid(req),name:b.name,createdAt:Date.now()};store.put('gen_collection',c.id,c,c.userId);return c;});
    app.patch('/api/generate/collections/:id',async(req:any)=>{const c=store.get<GenCollection>('gen_collection',req.params.id);if(!c||c.userId!==uid(req))throw new Error('Not found');c.name=z.object({name:z.string().trim().min(1).max(80)}).parse(req.body).name;store.put('gen_collection',c.id,c,c.userId);return c;});
    app.delete('/api/generate/collections/:id',async(req:any)=>{const c=store.get<GenCollection>('gen_collection',req.params.id);if(!c||c.userId!==uid(req))throw new Error('Not found');
      for(const a of assets(uid(req)).filter(a=>a.collectionIds.includes(c.id))){a.collectionIds=a.collectionIds.filter(x=>x!==c.id);save(a);}store.remove('gen_collection',c.id);return {ok:true};});
    // Models (characters)
    const charBody=z.object({name:z.string().trim().min(1).max(60),avatarId:z.string().max(80).optional(),referenceIds:ids.max(14).default([]),notes:z.string().max(2000).optional()}).strict();
    const checkRefs=(userId:string,c:{avatarId?:string;referenceIds:string[]})=>{for(const id of [c.avatarId,...c.referenceIds].filter(Boolean) as string[])if(asset(userId,id).kind!=='image')throw new Error('Model references are photos');};
    app.get('/api/generate/characters',async(req:any)=>store.all<GenCharacter>('gen_character',uid(req)).sort((a,b)=>a.createdAt-b.createdAt));
    app.post('/api/generate/characters',async(req:any)=>{const b=charBody.parse(req.body);checkRefs(uid(req),b);const c:GenCharacter={id:randomUUID(),userId:uid(req),...b,createdAt:Date.now()};store.put('gen_character',c.id,c,c.userId);return c;});
    app.patch('/api/generate/characters/:id',async(req:any)=>{const c=store.get<GenCharacter>('gen_character',req.params.id);if(!c||c.userId!==uid(req))throw new Error('Not found');const b=charBody.partial().parse(req.body);const next={...c,...b} as GenCharacter;checkRefs(uid(req),next);store.put('gen_character',c.id,next,c.userId);return next;});
    app.delete('/api/generate/characters/:id',async(req:any)=>{const c=store.get<GenCharacter>('gen_character',req.params.id);if(!c||c.userId!==uid(req))throw new Error('Not found');store.remove('gen_character',c.id);return {ok:true};});
    // Prompt Library
    app.get('/api/generate/prompts',async(req:any)=>prompts(uid(req)));
    app.put('/api/generate/prompts/:id',async(req:any)=>{
      const b=z.object({name:z.string().trim().min(1).max(80).optional(),prompt:z.string().max(4000),mode:z.enum(['sfw','nsfw']).optional(),aspect:z.string().max(10).optional()}).strict().parse(req.body);
      const base=seed.find(p=>p.id===req.params.id),own=store.get<GenPrompt&{userId:string}>('gen_prompt',req.params.id);
      if(!base&&own&&own.userId!==uid(req))throw new Error('Not found');
      const p={...(base??{id:req.params.id==='new'?randomUUID():req.params.id,name:b.name??'New prompt',mode:b.mode??'sfw',custom:true}),...own,...b,userId:uid(req)} as GenPrompt&{userId:string};
      if(!base&&!p.custom)p.custom=true;store.put('gen_prompt',p.id,p,uid(req));return p;
    });
    // Generate → Settings: each type's prompt and models (defaults: the owner's Hole AI prompts).
    const settingsBody=z.object({faceSwap:z.object({prompt:z.string().min(1).max(6000),backbone:z.string().max(20)}).partial(),singleImage:z.object({prompt:z.string().min(1).max(6000),backbone:z.string().max(20)}).partial(),
      cloneVideo:z.object({stillPrompt:z.string().min(1).max(6000),stillBackbone:z.string().max(20),motionPrompt:z.string().max(6000),videoModel:z.string().max(20),keepSound:z.boolean(),orientation:z.enum(['video','image'])}).partial(),
      promptLibrary:z.object({backbone:z.string().max(20),suffix:z.string().max(2000)}).partial()}).partial().strict();
    app.get('/api/generate/settings',async(req:any)=>({settings:settings(uid(req)),defaults:DEFAULT_SETTINGS}));
    app.put('/api/generate/settings',async(req:any)=>{const b=settingsBody.parse(req.body),cur=store.get<Partial<GenSettings>>('gen_settings',uid(req))??{};
      const next=Object.fromEntries(Object.keys({...cur,...b}).map(k=>[k,{...(cur as any)[k],...(b as any)[k]}]));store.put('gen_settings',uid(req),next,uid(req));return settings(uid(req));});
    app.get('/api/generate/recipes',async(req:any)=>{
      const all=await wavespeedFor(uid(req))?.models().catch(()=>[])??[],price=(id:string)=>all.find(m=>m.modelId===id)?.basePrice??0;
      return {backbones:Object.entries(BACKBONES).map(([id,b])=>({id,...b,price:price(b.modelId)})),videoModels:Object.entries(VIDEO_MODELS).map(([id,v])=>({id,...v,price:price(v.modelId)}))};
    });
    // Runs
    app.post('/api/generate/compose',async(req:any)=>compose(uid(req),z.object({type:z.enum(['clone_video','face_swap','single_image','prompt_library']),characterIds:ids.min(1).max(4),sourceIds:ids.max(20).default([]),frameIds:ids.max(20).optional(),
      notes:z.string().max(2000).optional(),backbone:z.string().max(20).optional(),videoModel:z.string().max(20).optional(),count:z.number().int().min(1).max(8).default(1),promptIds:ids.max(100).optional(),aspect:z.string().max(10).optional()}).strict().parse(req.body)));
    app.post('/api/generate/run',async(req:any)=>{
      const b=z.object({modelId:z.string().max(200),label:z.string().max(120).optional(),input:z.record(z.string(),z.unknown()),assets:z.record(z.string(),z.union([z.string().max(80),z.array(z.string().max(80)).max(20)])).default({}),
        characterIds:ids.max(4).default([]),batch:z.number().int().min(1).max(8).default(1)}).strict().parse(req.body);
      const input:Record<string,unknown>={...b.input},used:string[]=[];
      const m=(await wavespeedFor(uid(req))?.models())?.find(x=>x.modelId===b.modelId);
      for(const [field,v] of Object.entries(b.assets)){const list=Array.isArray(v)?v:[v];const urls=await Promise.all(list.map(id=>wsUrl(asset(uid(req),id))));used.push(...list);input[field]=Array.isArray(v)?urls:urls[0];}
      // Her model's reference photos (Models), like Face Swap and the other Generate types (owner 2026-10-13): into the model's own
      // list-of-images field, whatever WaveSpeed calls it, ahead of the images picked by hand and within the field's limit. (Before:
      // only a field named "images" got them; a model with "image_urls" or "reference_images" silently ran without her.)
      const key=m?refField(m.params):undefined;
      if(b.characterIds.length&&key){const refs=[...new Set(b.characterIds.flatMap(id=>{const c=store.get<GenCharacter>('gen_character',id);return c&&c.userId===uid(req)?[c.avatarId,...c.referenceIds].filter(Boolean) as string[]:[];}))];
        const picked=Array.isArray(input[key])?input[key] as string[]:[],max=Number((m!.params as any)[key]?.maxItems)||14,take=refs.slice(0,Math.max(0,Math.min(8,max-picked.length)));
        const urls=await Promise.all(take.map(id=>wsUrl(asset(uid(req),id))));used.push(...take);
        if(urls.length)input[key]=[...urls,...picked];}
      const out:GenJob[]=[];const batch=randomUUID();
      for(let i=0;i<b.batch;i++)out.push(await submit(uid(req),{kind:'playground',modelId:b.modelId,label:b.label??m?.name??b.modelId,input,inputAssetIds:used,characterIds:b.characterIds,prompt:typeof input.prompt==='string'?input.prompt:undefined,batch}));
      return out.length===1?out[0]:out;
    });
    app.get('/api/generate/jobs',async(req:any)=>(await refresh(uid(req))).slice(0,300).map(({request:_r,...j})=>j));
    app.post('/api/generate/jobs/:id/retry',async(req:any)=>{const j=jobs(uid(req)).find(x=>x.id===req.params.id);if(!j)throw new Error('Not found');
      return submit(uid(req),{kind:j.kind,modelId:j.modelId,label:j.label,input:j.input,inputAssetIds:j.inputAssetIds,characterIds:j.characterIds,prompt:j.prompt});});
    app.delete('/api/generate/jobs/:id',async(req:any)=>{const j=jobs(uid(req)).find(x=>x.id===req.params.id);if(!j)throw new Error('Not found');
      if(req.query?.withMedia)for(const id of j.assetIds){try{removeMedia(asset(uid(req),id));}catch{}}store.remove('gen_job',j.id);return {ok:true};});
  }
  /** A Vault file as it is (for sending it on to a platform vault). */
  const fileOf=(userId:string,id:string)=>{const a=asset(userId,id);return {bytes:readFileSync(file(a)),mimeType:a.mime,name:a.name.includes('.')?a.name:`${a.name}.${a.ext}`};};
  return {register,addMedia,refresh,compose,assets,prompts,fileOf,prepareProductionOriginal:(userId:string,id:string)=>productionUrl(asset(userId,id))};
}

/** WaveSpeed's own list for the Playground picker, as the controls need it. */
export const modelView=(m:WsModel,label?:string,group?:string)=>({modelId:m.modelId,label:label??m.name,group:group??m.type,type:m.type,basePrice:m.basePrice,params:m.params,required:m.required});
