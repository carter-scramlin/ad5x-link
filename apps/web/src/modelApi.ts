import {request,validateProject,type Project} from './api';
export type ModelSource='printables'|'makerworld';
export type ModelFilter=ModelSource|'all';
export interface Model {id:string;source:ModelSource;title:string;author:string;thumbnail_url:string|null;source_url:string;license:string|null;download_mode:'direct'|'browser'}
export interface SourceState {id:ModelSource;label:string;status:'available'|'unavailable'|'browser_only';message:string}
export interface ModelFile {id:string;name:string;size_bytes:number|null;kind:'stl'|'project3mf'|'unsupported';importable:boolean}
export interface SearchResult {items:Model[];sources:SourceState[];has_more:boolean}
const record=(value:unknown):Record<string,unknown>=>value&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:{};
const text=(value:unknown)=>typeof value==='string'?value.slice(0,2000):'';
const identifier=(value:unknown)=>typeof value==='string'&&value.length<=2000&&value.trim()?value:'';
const source=(value:unknown):value is ModelSource=>value==='printables'||value==='makerworld';
export function safeModelUrl(value:unknown,provider:ModelSource,image=false):string|null {
 if(typeof value!=='string')return null;
 try {const url=new URL(value);const domains=provider==='printables'?(image?['printables.com','prusaprinters.org','prusa3d.com']:['printables.com']):(image?['makerworld.com','bblmw.com','bambulab.com']:['makerworld.com']);
  return url.protocol==='https:'&&!url.username&&!url.password&&(!url.port||url.port==='443')&&domains.some(d=>url.hostname===d||url.hostname.endsWith('.'+d))?url.href:null;
 }catch{return null;}
}
export async function searchModels(token:string,filter:ModelFilter,q:string,signal?:AbortSignal):Promise<SearchResult>{
 const data=record(await request<unknown>('/models/search?source='+filter+'&q='+encodeURIComponent(q),token,{signal}));
 if(!Array.isArray(data.items)||!Array.isArray(data.sources)||typeof data.has_more!=='boolean')throw new Error('Invalid model search response. Please retry.');
 const items:Model[]=[];const seen=new Set<string>();
 for(const entry of data.items){const v=record(entry);if(!source(v.source)||!identifier(v.id)||!text(v.title)||(v.download_mode!=='direct'&&v.download_mode!=='browser'))continue;const url=safeModelUrl(v.source_url,v.source);const key=v.source+':'+v.id;if(!url||seen.has(key))continue;seen.add(key);items.push({id:identifier(v.id),source:v.source,title:text(v.title),author:text(v.author)||'Author not provided',thumbnail_url:safeModelUrl(v.thumbnail_url,v.source,true),source_url:url,license:text(v.license)||null,download_mode:v.download_mode});}
 const sources:SourceState[]=data.sources.flatMap(entry=>{const v=record(entry);return source(v.id)&&(v.status==='available'||v.status==='unavailable'||v.status==='browser_only')?[{id:v.id,label:text(v.label)||v.id,status:v.status,message:text(v.message)}]:[];});
 return {items,sources,has_more:data.has_more};
}
export async function modelFiles(token:string,provider:ModelSource,id:string,signal?:AbortSignal):Promise<{files:ModelFile[];source_url:string;message?:string}>{
 const data=record(await request<unknown>('/models/'+provider+'/'+encodeURIComponent(id)+'/files',token,{signal}));
 const url=safeModelUrl(data.source_url,provider);if(!Array.isArray(data.files)||!url)throw new Error('Invalid model files response. Please retry.');
 const seen=new Set<string>();
 const files:ModelFile[]=data.files.flatMap(entry=>{const v=record(entry);const id=identifier(v.id);if(!id||!text(v.name)||seen.has(id))return [];seen.add(id);const kind=v.kind==='stl'||v.kind==='project3mf'?v.kind:'unsupported';return [{id,name:text(v.name),kind,importable:v.importable===true&&kind!=='unsupported',size_bytes:typeof v.size_bytes==='number'&&Number.isFinite(v.size_bytes)&&v.size_bytes>=0?v.size_bytes:null}];});
 return {files,source_url:url,message:text(data.message)||undefined};
}
export async function importModel(token:string,provider:ModelSource,modelId:string,fileId:string,signal?:AbortSignal):Promise<Project>{
 return validateProject(await request<unknown>('/models/import',token,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:provider,model_id:modelId,file_id:fileId}),signal}));
}
