// Reject malformed service data before it can reach React state. Limits are UI
// resource/number guards, not a claim that toolpaths fit the physical printer.
const object=(x:unknown):x is Record<string,unknown>=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const text=(x:unknown)=>typeof x==='string'&&x.length<=4096;
const list=(x:unknown,max:number,check:(v:unknown)=>boolean):boolean=>Array.isArray(x)&&x.length<=max&&x.every(check);
const number=(x:unknown,min:number,max:number)=>typeof x==='number'&&Number.isFinite(x)&&x>=min&&x<=max;
const profile=(x:unknown)=>object(x)&&text(x.id)&&!!x.id&&text(x.name)&&(x.archived===undefined||typeof x.archived==='boolean');
const note=(x:unknown)=>object(x)&&text(x.message);

const coordinate=(x:unknown)=>number(x,-1000000,1000000);
const point=(x:unknown)=>Array.isArray(x)&&x.length===3&&x.every(coordinate);
export function validatePreview(value:unknown):void{
 if(!object(value)||!list(value.segments,50000,s=>object(s)&&point(s.from)&&point(s.to)&&coordinate(s.z)&&number(s.tool,0,255)&&Number.isInteger(s.tool))||
 !list(value.layers,50000,coordinate)||typeof value.truncated!=='boolean'||!list(value.unsupported_motion,256,text)||
 !object(value.estimates)||Object.keys(value.estimates).length>256||!Object.entries(value.estimates).every(([k,v])=>text(k)&&text(v)))throw new Error('Invalid or oversized toolpath preview.');
}
export function validateProfiles(value:unknown):void{
 const fail=()=>{throw new Error('Unsupported engine profile library. No profile defaults were substituted.');};
 if(!object(value)||!object(value.library)||!object(value.library.document))return fail();
 const lib=value.library,doc=value.library.document;
 if(doc.schema!==14||!number(doc.revision,0,Number.MAX_SAFE_INTEGER)||!Number.isInteger(doc.revision)||
 !list(doc.printers,1000,p=>object(p)&&profile(p)&&text(p.model)&&
 list(p.nozzles,64,n=>object(n)&&number(n.diameter,0.01,10))&&
 list(p.slots,64,s=>object(s)&&text(s.id)&&!!s.id&&text(s.filament)&&(s.colour===undefined||text(s.colour))))||
 !list(doc.processes,1000,profile)||!list(doc.filaments,1000,profile)||
 (lib.notices!==undefined&&!list(lib.notices,1000,note))||
 (lib.problems!==undefined&&(!object(lib.problems)||Object.keys(lib.problems).length>1000||!Object.entries(lib.problems).every(([k,v])=>text(k)&&note(v)))))fail();
}
