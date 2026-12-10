// Telegram Bot API (https://core.telegram.org/bots/api) for her own Telegram account: a bot connected to her account through
// Telegram Business reads her chats (business_message) and answers in her name (business_connection_id). Long polling, so
// no public address is needed. The bot token stays in the server environment and is never returned by any route.
export type TelegramFetch=(url:string,init:RequestInit)=>Promise<Response>;
export class TelegramError extends Error {constructor(public readonly status:number,message:string,public readonly retryAfter?:number){super(message);this.name='TelegramError';}}

export interface TgUser {id:number;is_bot?:boolean;first_name?:string;last_name?:string;username?:string}
export interface TgPhotoSize {file_id:string;width:number;height:number}
export interface TgMessage {message_id:number;date:number;chat:{id:number;type:string;first_name?:string;username?:string};from?:TgUser;text?:string;caption?:string;
  photo?:TgPhotoSize[];video?:{file_id:string};voice?:{file_id:string};sticker?:{emoji?:string};business_connection_id?:string;sender_business_bot?:TgUser}
export interface TgBusinessConnection {id:string;user:TgUser;user_chat_id:number;date:number;is_enabled:boolean;rights?:{can_reply?:boolean}}
export interface TgUpdate {update_id:number;business_connection?:TgBusinessConnection;business_message?:TgMessage;edited_business_message?:TgMessage;message?:TgMessage}
export interface InlineButton {text:string;url:string}

export class TelegramBot {
  constructor(private token:()=>string,private fetchImpl:TelegramFetch=(u,i)=>fetch(u,i),private base='https://api.telegram.org'){}
  private async call<T>(method:string,params:Record<string,unknown>|FormData):Promise<T>{
    const form=params instanceof FormData;
    const res=await this.fetchImpl(`${this.base}/bot${this.token()}/${method}`,{method:'POST',...(form?{signal:AbortSignal.timeout(15000)}:{}),...(form?{body:params}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(params)})});
    const data:any=await res.json().catch(()=>({}));
    // The error text never includes the URL (it carries the token).
    if(!data?.ok)throw new TelegramError(res.status,`Telegram ${method}: ${String(data?.description??res.status).slice(0,200)}`,data?.parameters?.retry_after);
    return data.result as T;
  }
  me(){return this.call<TgUser>('getMe',{});}
  /** Her account's connection to the bot, when a message arrives before (or without) the "connected" update. */
  businessConnection(id:string){return this.call<TgBusinessConnection>('getBusinessConnection',{business_connection_id:id});}
  /** A photo a fan sent, as a data URL (the download address carries the token, so it never leaves this server); a mid size, 5 MB at most. */
  async photoDataUrl(sizes:TgPhotoSize[]):Promise<string|undefined>{
    const pick=[...sizes].sort((a,b)=>a.width-b.width).filter(s=>s.width<=1280).at(-1)??sizes[0];if(!pick)return undefined;
    const file=await this.call<{file_path?:string;file_size?:number}>('getFile',{file_id:pick.file_id});
    if(!file.file_path||(file.file_size??0)>5_000_000)return undefined;
    const res=await this.fetchImpl(`${this.base}/file/bot${this.token()}/${file.file_path}`,{method:'GET'});if(!res.ok)return undefined;
    const bytes=Buffer.from(await res.arrayBuffer());if(bytes.length>5_000_000)return undefined;
    return `data:image/jpeg;base64,${bytes.toString('base64')}`;
  }
  updates(offset:number|undefined,timeout=0){return this.call<TgUpdate[]>('getUpdates',{...(offset!==undefined?{offset}:{}),timeout,allowed_updates:['business_connection','business_message','edited_business_message']});}
  typing(chatId:number,businessConnectionId:string){return this.call<boolean>('sendChatAction',{chat_id:chatId,business_connection_id:businessConnectionId,action:'typing'});}
  sendText(chatId:number,businessConnectionId:string,text:string){return this.call<TgMessage>('sendMessage',{chat_id:chatId,business_connection_id:businessConnectionId,text});}
  /** A photo she sends; `jpeg` uploads bytes (her blurred preview), `photo` resends a file id or URL. */
  sendPhoto(chatId:number,businessConnectionId:string,opts:{jpeg?:Uint8Array;photo?:string;caption?:string;button?:InlineButton;spoiler?:boolean}){
    const form=new FormData();form.append('chat_id',String(chatId));form.append('business_connection_id',businessConnectionId);
    if(opts.jpeg)form.append('photo',new Blob([opts.jpeg as Uint8Array<ArrayBuffer>],{type:'image/jpeg'}),'preview.jpg');else if(opts.photo)form.append('photo',opts.photo);else throw new Error('sendPhoto needs a photo');
    if(opts.caption)form.append('caption',opts.caption.slice(0,1024));
    if(opts.spoiler)form.append('has_spoiler','true');
    if(opts.button)form.append('reply_markup',JSON.stringify({inline_keyboard:[[opts.button]]}));
    return this.call<TgMessage>('sendPhoto',form);
  }
  /** A line of text with one link button under it (a locked album's "Unlock $X": an album itself cannot carry buttons). */
  sendButton(chatId:number,businessConnectionId:string,text:string,button:InlineButton){
    return this.call<TgMessage>('sendMessage',{chat_id:chatId,business_connection_id:businessConnectionId,text,reply_markup:{inline_keyboard:[[button]]}});
  }
  /** Rewrites a line the bot sent for her; without a button its button goes. */
  editText(chatId:number,businessConnectionId:string,messageId:number,text:string,button?:InlineButton){
    return this.call<TgMessage|true>('editMessageText',{chat_id:chatId,business_connection_id:businessConnectionId,message_id:messageId,text,reply_markup:{inline_keyboard:button?[[button]]:[]}});
  }
  /** Up to 10 photos as one album (the caption shows under it); returns one message per photo, in order. */
  sendAlbum(chatId:number,businessConnectionId:string,jpegs:Uint8Array[],caption?:string){
    const form=new FormData();form.append('chat_id',String(chatId));form.append('business_connection_id',businessConnectionId);
    form.append('media',JSON.stringify(jpegs.slice(0,10).map((_,k)=>({type:'photo',media:`attach://p${k}`,...(k===0&&caption?{caption:caption.slice(0,1024)}:{})}))));
    jpegs.slice(0,10).forEach((j,k)=>form.append(`p${k}`,new Blob([j as Uint8Array<ArrayBuffer>],{type:'image/jpeg'}),`p${k}.jpg`));
    return this.call<TgMessage[]>('sendMediaGroup',form);
  }
  /** Her photo or video as uploaded bytes (Telegram takes up to 50 MB from a bot): a bought PPV's other items. */
  sendFile(chatId:number,businessConnectionId:string,opts:{kind:'photo'|'video';bytes:Uint8Array;mime:string;button?:InlineButton}){
    const form=new FormData();form.append('chat_id',String(chatId));form.append('business_connection_id',businessConnectionId);
    form.append(opts.kind,new Blob([opts.bytes as Uint8Array<ArrayBuffer>],{type:opts.mime}),opts.kind==='video'?'video.mp4':'photo.jpg');
    if(opts.kind==='video')form.append('supports_streaming','true');
    if(opts.button)form.append('reply_markup',JSON.stringify({inline_keyboard:[[opts.button]]}));
    return this.call<TgMessage>(opts.kind==='video'?'sendVideo':'sendPhoto',form);
  }
  /** Swaps the picture of a message the bot sent for her (a bought PPV: the blurred preview becomes the photo or video itself),
   *  keeping its caption; without a button the Unlock button goes. */
  editMedia(chatId:number,businessConnectionId:string,messageId:number,opts:{kind:'photo'|'video';bytes:Uint8Array;mime:string;caption?:string;button?:InlineButton}){
    const form=new FormData();form.append('chat_id',String(chatId));form.append('business_connection_id',businessConnectionId);form.append('message_id',String(messageId));
    form.append('media',JSON.stringify({type:opts.kind,media:'attach://file',...(opts.caption?{caption:opts.caption.slice(0,1024)}:{}),...(opts.kind==='video'?{supports_streaming:true}:{})}));
    form.append('file',new Blob([opts.bytes as Uint8Array<ArrayBuffer>],{type:opts.mime}),opts.kind==='video'?'video.mp4':'photo.jpg');
    form.append('reply_markup',JSON.stringify({inline_keyboard:opts.button?[[opts.button]]:[]}));
    return this.call<TgMessage|true>('editMessageMedia',form);
  }
}
export function createTelegramBot(token:string|undefined,fetchImpl?:TelegramFetch,base?:string){return token?new TelegramBot(()=>token,fetchImpl,base):undefined;}
