let csrf='';
export function setCSRF(value:string){csrf=value;}
export function csrfToken(){return csrf;}
export class ApiError extends Error{
  constructor(public readonly status:number,message:string){super(message);this.name='ApiError';}
}
export function endpointMissing(error:unknown){return error instanceof ApiError&&error.status===404;}
export async function api<T=any>(path:string,method='GET',body?:unknown):Promise<T>{
  const response=await fetch(path,{method,credentials:'same-origin',headers:{'Content-Type':'application/json','X-HoleAI-CSRF':csrf},...(body!==undefined?{body:JSON.stringify(body)}:{})});
  const text=await response.text();let result:any;
  try{result=text?JSON.parse(text):undefined;}catch{if(response.ok)throw new ApiError(response.status,'Server returned an unreadable response');}
  if(!response.ok)throw new ApiError(response.status,typeof result?.error==='string'?result.error:response.status===404?'This feature is not available on this server yet':'Request failed');
  return result as T;
}
