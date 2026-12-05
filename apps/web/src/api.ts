export interface Slot {slot:number;lane_id:string|null;material:string|null;color:string|null;present:boolean|null;active:boolean|null}
export interface Status {mode:'mock'|'live';connected:boolean;state:string;temperatures:{extruder:{actual:number|null;target:number|null};bed:{actual:number|null;target:number|null}};progress:number|null;current_layer:number|null;filename:string|null;revision:string;slots:Slot[]}
export interface Project {id:string;filename?:string;name?:string;kind?:string;created_at?:string}
export function validateProject(value:unknown):Project {
 if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Invalid project response. Refresh the library and retry.');
 const p=value as Record<string,unknown>;
 if(typeof p.id!=='string'||!/^[A-Za-z0-9_-]{1,200}$/.test(p.id)||!['stl','project3mf','sliced3mf','gcode'].includes(p.kind as string)||['filename','name','created_at'].some(key=>key in p&&typeof p[key]!=='string'))throw new Error('Invalid project response. Refresh the library and retry.');
 return value as Project;
}
export async function request<T>(path:string,token:string,options:RequestInit={},format:'json'|'blob'='json'):Promise<T>{
 const controller=new AbortController();
 const cancel=()=>controller.abort(options.signal?.reason);
 const timer=setTimeout(()=>controller.abort(new DOMException('Request timed out.','TimeoutError')),12000);
 if(options.signal?.aborted)cancel();
 else options.signal?.addEventListener('abort',cancel,{once:true});
 try{
  const response=await fetch('/api/v1'+path,{...options,headers:{...options.headers,Authorization:`Bearer ${token}`},signal:controller.signal});
  if(!response.ok){
   if(response.status===401||response.status===403)throw new Error('Access denied. Check your token and reconnect.');
   let code='';try{const body=await response.json();if(typeof body.detail?.code==='string'&&/^[a-z_]{1,80}$/.test(body.detail.code))code=body.detail.code;}catch{/* Non-JSON errors do not replace the HTTP status. */}
   throw new Error(`Service error (${response.status})${code?': '+code:'. Please try again.'}`);
  }
  return await (format==='blob'?response.blob():response.json()) as T;
 }finally{
  clearTimeout(timer);
  options.signal?.removeEventListener('abort',cancel);
 }
}
