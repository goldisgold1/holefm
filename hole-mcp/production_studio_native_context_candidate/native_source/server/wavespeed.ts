// WaveSpeed for Generate mode (owner 2026-10-12: "the model controls wire to WaveSpeed; keep them accurate and up to date with the
// APIs"). Every model and its parameter schema come from WaveSpeed's own catalog (GET /api/v3/models), cached for a day, so the
// controls follow the API on their own. Submit: POST /api/v3/{model_id}; poll the result URL it returns. The key stays in the
// server environment (WAVESPEED_API_KEY) and is never returned by any route.
export type WaveSpeedFetch=(url:string,init:RequestInit)=>Promise<Response>;
export interface WsParam {type?:string;description?:string;default?:unknown;enum?:unknown[];minimum?:number;maximum?:number;items?:unknown;format?:string}
export interface WsModel {modelId:string;name:string;type:string;basePrice:number;description?:string;apiPath?:string;params:Record<string,WsParam>;required:string[]}
export interface WsTask {id:string;status:string;outputs?:string[];error?:string;getUrl?:string}

const BASE='https://api.wavespeed.ai/api/v3';
const DAY=24*3600_000;

/** WaveSpeed's catalog entry → the model the Generate controls are built from. */
export function toModel(x:any):WsModel{
  const schema=(x?.api_schema?.api_schemas??[]).find((s:any)=>s?.request_schema)??{};
  const req=schema.request_schema??{};
  return {modelId:String(x.model_id),name:String(x.name??x.model_id),type:String(x.type??''),basePrice:Number(x.base_price??0),description:x.description,
    apiPath:schema.api_path,params:req.properties??{},required:Array.isArray(req.required)?req.required:[]};
}

export class WaveSpeed {
  private cache?:{at:number;models:WsModel[]};
  constructor(private key:()=>string,private fetchImpl:WaveSpeedFetch=(u,i)=>fetch(u,i),private base=BASE,private now=()=>Date.now()){}
  private async call(url:string,init:RequestInit={}){
    const res=await this.fetchImpl(url,{...init,headers:{Authorization:`Bearer ${this.key()}`,...(init.body?{'Content-Type':'application/json'}:{}),...(init.headers??{})}});
    const j:any=await res.json().catch(()=>({}));
    if(!res.ok||(j?.code&&j.code!==200))throw new Error(`WaveSpeed ${res.status}: ${String(j?.message??'request failed').slice(0,200)}`);
    return j?.data;
  }
  /** Every model with its parameter schema (cached a day; refresh=true reloads). */
  async models(refresh=false):Promise<WsModel[]>{
    if(!refresh&&this.cache&&this.now()-this.cache.at<DAY)return this.cache.models;
    const data=await this.call(`${this.base}/models`);
    const models=(Array.isArray(data)?data:[]).map(toModel);this.cache={at:this.now(),models};return models;
  }
  /** Starts a generation; only the parameters the model's schema has are sent. */
  async submit(modelId:string,input:Record<string,unknown>):Promise<WsTask>{
    const model=(await this.models()).find(m=>m.modelId===modelId);if(!model)throw new Error(`Unknown WaveSpeed model ${modelId}`);
    const missing=model.required.filter(k=>input[k]===undefined||input[k]==='');if(missing.length)throw new Error(`Missing ${missing.join(', ')}`);
    const body=Object.fromEntries(Object.entries(input).filter(([k])=>k in model.params));
    const d=await this.call(`${this.base}/${modelId}`,{method:'POST',body:JSON.stringify(body)});
    return {id:String(d?.id),status:String(d?.status??'created'),getUrl:d?.urls?.get};
  }
  /** A file as a model input: POST /media/upload/binary (form field "file") returns its address (data.download_url). */
  async upload(file:Blob,name:string):Promise<string>{
    const form=new FormData();form.append('file',file,name);
    const res=await this.fetchImpl(`${this.base}/media/upload/binary`,{method:'POST',headers:{Authorization:`Bearer ${this.key()}`},body:form});
    const j:any=await res.json().catch(()=>({}));const url=j?.data?.download_url??j?.data?.url;
    if(!res.ok||!url)throw new Error(`WaveSpeed upload ${res.status}: ${String(j?.message??'failed').slice(0,200)}`);
    return String(url);
  }
  async result(task:Pick<WsTask,'id'|'getUrl'>):Promise<WsTask>{
    const d=await this.call(task.getUrl??`${this.base}/predictions/${encodeURIComponent(task.id)}/result`);
    return {id:String(d?.id??task.id),status:String(d?.status??''),outputs:Array.isArray(d?.outputs)?d.outputs:undefined,error:d?.error||undefined};
  }
}
export function createWaveSpeed(key:string|undefined,fetchImpl?:WaveSpeedFetch){return key?new WaveSpeed(()=>key,fetchImpl):undefined;}

/** aio.fm's picker names → the closest WaveSpeed model ids (normalised words; the owner confirms the mapping once). */
export function matchModels(names:string[],models:WsModel[]){
  const norm=(s:string)=>s.toLowerCase().replace(/[^a-z0-9.]+/g,' ').trim();
  return names.map(name=>{
    const want=norm(name).split(' ').filter(w=>w.length>1);
    const scored=models.map(m=>{const have=new Set(norm(`${m.name} ${m.modelId}`).split(' '));const hit=want.filter(w=>have.has(w)).length;return {m,score:hit/Math.max(1,want.length)};})
      .filter(x=>x.score>0).sort((a,b)=>b.score-a.score||a.m.modelId.length-b.m.modelId.length);
    return {name,best:scored[0]?.m.modelId,score:Math.round((scored[0]?.score??0)*100)/100,alternatives:scored.slice(1,4).map(x=>x.m.modelId)};
  });
}
