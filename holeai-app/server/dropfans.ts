// DropFans as the vault and the paywall for Telegram (owner 2026-10-12; https://www.dropfans.io/developers, openapi.json):
// list her vault, create a paid drop from vault items, attach our blurred previews, check which drops sold, and her buy-link
// templates. One key per creator (Vault → API Connect), kept in the server environment and never returned by any route.
export type DropFansFetch=(url:string,init:RequestInit)=>Promise<Response>;
export class DropFansError extends Error {constructor(public readonly status:number,message:string,public readonly code?:string){super(message);this.name='DropFansError';}}

export interface VaultItem {id:string;fileName:string;filePath?:string;thumbnailPath?:string;fileType:'image'|'video'|'audio';fileSize?:number;durationSeconds?:number|null;createdAt?:string;folderId?:string|null;contentTags?:string[];downloadUrl?:string;moderationStatus?:string}
export interface VaultPage {items:VaultItem[];folders?:{id:string;name:string}[];hasMore:boolean;total?:number;page:number;limit:number}
export interface CreatedDrop {productId:string;buyUrl:string;mediaCount:number}
export interface DropSale {paid:true;saleAmountCents:number;buyerEmail:string|null}
export interface Links {username:string;web:{profile:string;tip:string;tipTemplate:string;subscribe:string;buyTemplate:string};telegram:{bot:string;profile:string;tip:string;tipTemplate:string;subscribe:string;spin?:string;buyTemplate:string}|null}

const BASE='https://www.dropfans.io';
/** Drops are free (0) or $5 to $750 (DropFans' limits). */
export const dropPrice=(usd:number)=>usd<=0?0:Math.min(750,Math.max(5,Math.round(usd)));

export class DropFansClient {
  constructor(private key:()=>string,private fetchImpl:DropFansFetch=(u,i)=>fetch(u,i),private base=BASE,private sleep=(ms:number)=>new Promise(r=>setTimeout(r,ms))){}
  private async call<T>(method:'GET'|'POST',path:string,body?:unknown,form?:FormData):Promise<T>{
    for(let attempt=1;;attempt++){
      const res=await this.fetchImpl(`${this.base}/api/external${path}`,{method,headers:{Authorization:`Bearer ${this.key()}`,...(body!==undefined?{'Content-Type':'application/json'}:{})},body:form??(body!==undefined?JSON.stringify(body):undefined)});
      // Rate limited (60 a minute on a personal key): wait what it asks, at most twice.
      if(res.status===429&&attempt<3){await this.sleep(Math.min(60,Number(res.headers.get('Retry-After'))||5)*1000);continue;}
      const text=await res.text();let data:any;try{data=text?JSON.parse(text):{};}catch{data={};}
      if(!res.ok)throw new DropFansError(res.status,typeof data?.error==='string'?data.error:`DropFans ${res.status}`,data?.code);
      return data as T;
    }
  }
  vault(page=1,limit=50){return this.call<VaultPage>('GET',`/vault?page=${page}&limit=${Math.min(50,limit)}&includePending=true`);}
  async allVault(max=2000){const items:VaultItem[]=[];for(let page=1;items.length<max;page++){const r=await this.vault(page);items.push(...r.items);if(!r.hasMore||!r.items.length)break;}return items;}
  createDrop(input:{priceUsd:number;vaultItemIds:string[];name?:string}){
    if(!input.vaultItemIds.length||input.vaultItemIds.length>10)throw new Error('A drop has 1 to 10 vault items');
    return this.call<CreatedDrop>('POST','/drops',{price:dropPrice(input.priceUsd),vaultItemIds:input.vaultItemIds,...(input.name?{name:input.name.slice(0,120)}:{})});
  }
  getDrop(id:string){return this.call<any>('GET',`/drops/${encodeURIComponent(id)}`);}
  /** One baked blur per vault item (JPEG, max 8 MB). DropFans skips bad parts silently, so `updated` is compared by the caller. */
  attachPreviews(productId:string,previews:{vaultItemId:string;jpeg:Uint8Array}[]){
    const form=new FormData();
    for(const p of previews){form.append(`previewBlob_${p.vaultItemId}`,new Blob([p.jpeg as Uint8Array<ArrayBuffer>],{type:'image/jpeg'}),`${p.vaultItemId}.jpg`);form.append(`blurMeta_${p.vaultItemId}`,'full');}
    return this.call<{success:boolean;updated:number}>('POST',`/drops/${encodeURIComponent(productId)}/previews`,undefined,form);
  }
  /** Which of these drops sold (up to 200 ids a call; only sold ones come back). */
  async sold(productIds:string[]):Promise<Record<string,DropSale>>{
    const out:Record<string,DropSale>={};
    for(let i=0;i<productIds.length;i+=200)Object.assign(out,(await this.call<{sales:Record<string,DropSale>}>('POST','/drops/check-status',{productIds:productIds.slice(i,i+200)})).sales);
    return out;
  }
  links(){return this.call<Links>('GET','/links');}
}
/** Her buy link for one drop: the Telegram mini app when DropFans' bot is set up for her, else the web page. */
export function buyLink(links:Links|undefined,drop:CreatedDrop){
  const template=links?.telegram?.buyTemplate??links?.web.buyTemplate;
  return template?template.replace('{productId}',encodeURIComponent(drop.productId)):drop.buyUrl;
}
export function createDropFansClient(key:string|undefined,fetchImpl?:DropFansFetch,base?:string){return key?new DropFansClient(()=>key,fetchImpl,base):undefined;}
