import {useEffect,useRef,useState} from 'react';
import {request,type Project} from './api';
import './slicing.css';
import {validateProfiles,validatePreview} from './slicingValidation';
type RecordProfile={id:string;name:string;archived?:unknown};
type EnginePrinter=RecordProfile&{model:string;nozzles:{diameter:number}[];slots:{id:string;filament:string;colour?:string}[]};
type Profiles={engine:unknown;library:{document:{schema:number;revision:number;printers:EnginePrinter[];processes:RecordProfile[];filaments:RecordProfile[]};notices?:{message:string}[];problems?:Record<string,{message:string}>}};
type Slice={id:string;status:string;progress?:number|null;stage?:string|null;error_code?:string;artifact_sha256?:string;cancel_requested?:boolean};
type Segment={from:number[];to:number[];tool:number;z:number};
type Preview={segments:Segment[];layers:number[];truncated:boolean;unsupported_motion:string[];estimates:Record<string,string>};
const colors=['#6ee7b7','#60a5fa','#fbbf24','#f472b6','#c4b5fd','#fb923c'];
const message=(e:unknown)=>e instanceof Error?e.message:'Slicing service unavailable.';
const json=(value:unknown)=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
export default function Slicing({token,project,importing=false,onLockChange}:{token:string;project:Project|null;importing?:boolean;onLockChange?:(locked:boolean)=>void}){
 const [profiles,setProfiles]=useState<Profiles|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [printer,setPrinter]=useState(''),[process,setProcess]=useState(''),[filament,setFilament]=useState(''),[slot,setSlot]=useState(''),[nozzle,setNozzle]=useState(''),[height,setHeight]=useState('');
 const [snapshot,setSnapshot]=useState(''),[job,setJob]=useState<Slice|null>(null),[preview,setPreview]=useState<Preview|null>(null),[metadata,setMetadata]=useState<unknown>(null),[layer,setLayer]=useState(0);
 const [polling,setPolling]=useState(false),[cancelRequested,setCancelRequested]=useState(false);
 const lifecycle=useRef<AbortController|null>(null);const operation=useRef(false);
 useEffect(()=>{const controller=new AbortController();lifecycle.current=controller;return()=>controller.abort();},[]);
 const nativeDownloadUnsupported='Ad5xNative' in window;
 const doc=profiles?.library.document;const machine=doc?.printers.find(p=>p.id===printer);
 const active=job?.status==='slicing';const workspaceLocked=busy||active||polling;const locked=workspaceLocked||importing;
 useEffect(()=>{onLockChange?.(workspaceLocked);},[workspaceLocked,onLockChange]);
 useEffect(()=>()=>onLockChange?.(false),[onLockChange]);
 const valid=project?.kind==='stl'&&!!printer&&!!process&&!!filament&&!!slot&&Number(height)>0&&Number(height)<=Number(nozzle)&&machine?.nozzles.length===1&&machine.nozzles[0].diameter===Number(nozzle);
 const perform=async(fn:(signal:AbortSignal)=>Promise<void>)=>{
  const signal=lifecycle.current?.signal;if(!token||!signal||signal.aborted||operation.current||importing)return;
  operation.current=true;setBusy(true);setError('');
  try{await fn(signal);}catch(e){if(!signal.aborted)setError(message(e));}finally{operation.current=false;if(!signal.aborted)setBusy(false);}
 };
 const change=()=>{setSnapshot('');};
 useEffect(()=>{
  if(!polling||!job||(job.status!=='slicing'&&job.status!=='completed'))return;
  const controller=new AbortController();let timer:ReturnType<typeof setTimeout>|undefined;
  const poll=async()=>{
   try{
    const value=await request<Slice>('/slices/'+encodeURIComponent(job.id),token,{signal:controller.signal});
    if(controller.signal.aborted)return;setJob(value);setError('');
    if(value.status==='completed'){
     const [geometry,record]=await Promise.all([request<Preview>('/slices/'+encodeURIComponent(job.id)+'/preview',token,{signal:controller.signal}),request<unknown>('/slices/'+encodeURIComponent(job.id)+'/metadata',token,{signal:controller.signal})]);
     if(!controller.signal.aborted){validatePreview(geometry);setPreview(geometry);setMetadata(record);setLayer(0);setPolling(false);}
    }else if(value.status==='slicing'){timer=setTimeout(poll,1000);}else setPolling(false);
   }catch(e){if(!controller.signal.aborted){setError(message(e));setPolling(false);}}
  };
  void poll();return()=>{controller.abort();clearTimeout(timer);};
 },[job?.id,polling,token]);
 return <section className="card slicing" aria-labelledby="slice-heading">
  <h2 id="slice-heading">Planar slicing</h2>
  <p className="note"><strong>Unqualified profiles — preview only.</strong> Engine library profiles are not proven desktop/ZMod AD5X profiles. Start code, purge and IFS mapping are unverified. Physical printing is always disabled.</p>
  <p>{project?'Selected original: '+(project.filename||project.name||project.id):'Import an STL or choose an original from the library to begin.'}</p>
  {project&&project.kind!=='stl'&&<p role="alert">{project.kind==='project3mf'?'3MF editing is not qualified: plate selection, foreign settings and per-object/material assignments must be preserved. This upload remains intact; use an STL for planar slicing.':'Already-sliced files cannot be sliced again. Choose an original STL.'}</p>}
  <button disabled={!token||locked} onClick={()=>void perform(async signal=>{setProfiles(null);setSnapshot('');setPrinter('');setProcess('');setSlot('');setFilament('');const data=await request<Profiles>('/slicing/profiles',token,{signal});if(signal.aborted)return;validateProfiles(data);setProfiles(data);})}>Load engine profiles</button>
  {doc&&<><small>Engine library revision {doc.revision}. Selection is explicit; engine slots are not physical IFS lanes.</small>
   <details><summary>Engine identity</summary><pre>{JSON.stringify(profiles?.engine,null,2)}</pre></details>
   {profiles?.library.notices?.map((n,i)=><p className="note" key={i}>{n.message}</p>)}
   {Object.entries(profiles?.library.problems||{}).map(([id,p])=><p className="note" key={id}>{id}: {p.message}</p>)}
   <fieldset disabled={locked} className="slice-fields"><legend>Exact engine profile selection</legend>
    <label>Printer profile<select value={printer} onChange={e=>{change();setPrinter(e.target.value);setSlot('');setFilament('');setNozzle('');}}><option value="">Choose printer</option>{doc.printers.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id} disabled={p.model!=='Flashforge AD5X'}>{p.name} · {p.model}</option>)}</select></label>
    <label>Process profile<select value={process} onChange={e=>{change();setProcess(e.target.value);}}><option value="">Choose process</option>{doc.processes.filter(p=>!p.archived).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
    <label>Engine slot<select value={slot} onChange={e=>{change();setSlot(e.target.value);}}><option value="">Choose engine slot</option>{machine?.slots.map((s,i)=><option key={s.id} value={s.id}>{i+1} · {s.id} · assigned {doc.filaments.find(f=>f.id===s.filament)?.name||s.filament}</option>)}</select></label>
    <label>Filament profile<select value={filament} onChange={e=>{change();setFilament(e.target.value);}}><option value="">Choose filament</option>{doc.filaments.filter(f=>!f.archived).map(f=><option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
    <label>Nozzle diameter (mm)<input type="number" min="0.1" max="1.2" step="0.01" value={nozzle} onChange={e=>{change();setNozzle(e.target.value);}}/></label>
    <label>Layer height (mm)<input type="number" min="0.01" max="1.2" step="0.01" value={height} onChange={e=>{change();setHeight(e.target.value);}}/></label>
   </fieldset>
   {machine&&<p className="note">Library nozzle: {machine.nozzles.map(n=>n.diameter+' mm').join(', ')}. Enter the matching profile diameter explicitly; this is not a hardware measurement. {nozzle&&machine.nozzles[0]?.diameter!==Number(nozzle)?'Nozzle mismatch — snapshot capture blocked.':''}</p>}
  </>}
  <div className="control-row"><button disabled={!valid||locked} onClick={()=>void perform(async signal=>{setSnapshot('');const value=await request<{id:string}>('/slicing/snapshots',token,{...json({selection:{printer,print:process,filaments:[filament],slots:[slot],layerHeight:Number(height)},nozzle:Number(nozzle)}),signal});if(!signal.aborted)setSnapshot(value.id);})}>Capture profile snapshot</button>
  <button className="primary" disabled={!snapshot||!valid||locked} onClick={()=>void perform(async signal=>{setPreview(null);setMetadata(null);setCancelRequested(false);const value=await request<Slice>('/projects/'+encodeURIComponent(project!.id)+'/slices',token,{...json({snapshot_id:snapshot}),signal});if(!signal.aborted){setJob(value);setPolling(true);}})}>Slice model</button></div>
  {snapshot&&<p className="hash">Snapshot: {snapshot}</p>}
  {job&&<div role="status"><p>Slice {job.id}: {job.status}{job.progress!=null?' · Engine progress '+job.progress:''}{job.stage?' · '+job.stage:''}</p>{job.error_code&&<p>{job.error_code}</p>}{active&&<><button disabled={busy||cancelRequested} onClick={()=>void perform(async signal=>{const value=await request<Slice>('/slices/'+encodeURIComponent(job.id)+'/cancel',token,{...json({}),signal});if(!signal.aborted)setCancelRequested(!!value.cancel_requested);})}>Cancel slice</button>{cancelRequested&&<p>Slice cancellation requested; waiting for terminal confirmation. No printer cancellation was sent.</p>}{!polling&&<button onClick={()=>setPolling(true)}>Resume slice polling</button>}</>}</div>}
  {job?.status==='completed'&&!preview&&!polling&&<button onClick={()=>setPolling(true)}>Retry result reads</button>}
  {error&&<p role="alert">{error} No automatic submission retry was attempted.</p>}
  {preview&&<><Toolpaths preview={preview} layer={layer} setLayer={setLayer}/><details><summary>Actual engine result metadata</summary><pre>{JSON.stringify(metadata,null,2)}</pre></details><p className="hash">Artifact SHA-256: {job?.artifact_sha256||'Not reported'}</p></>}
  {job?.status==='completed'&&<button disabled={locked||nativeDownloadUnsupported} onClick={()=>void perform(async signal=>{
   if(nativeDownloadUnsupported)return;
   const blob=await request<Blob>('/slices/'+encodeURIComponent(job.id)+'/artifact',token,{signal},'blob');if(signal.aborted)return;
   const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='unqualified-slice-'+job.id+'.gcode';document.body.appendChild(link);
   try{link.click();}finally{link.remove();URL.revokeObjectURL(url);}
  })}>Download G-code (unqualified)</button>}
  {nativeDownloadUnsupported&&<p className="note">Native G-code saving is not supported: the native transport has a 2 MiB response limit and no qualified file-save flow. Use the browser application for unqualified artifact download.</p>}
  <button disabled className="wide">Start print</button><small>Physical printing is disabled, even when a software slice completes.</small>
 </section>;
}
function Toolpaths({preview,layer,setLayer}:{preview:Preview;layer:number;setLayer:(n:number)=>void}){
 const segments=preview.segments.slice(0,50000);const layers=preview.layers;const selected=layers[layer];const visible=segments.filter(s=>s.z===selected);
 let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
 for(const s of visible)for(const p of [s.from,s.to]){minX=Math.min(minX,p[0]);maxX=Math.max(maxX,p[0]);minY=Math.min(minY,-p[1]);maxY=Math.max(maxY,-p[1]);}
 const viewBox=visible.length?`${minX-1} ${minY-1} ${Math.max(2,maxX-minX+2)} ${Math.max(2,maxY-minY+2)}`:'0 0 10 10';
 const tools=[...new Set(segments.map(s=>s.tool))].sort((a,b)=>a-b);
 return <div className="toolpath"><h3>Actual G-code preview</h3><p>G0/G1 positive extrusion only · {segments.length} bounded segments. Observed heights include custom start/end extrusion, not only model layers. Not a safety analyzer.</p>
 {preview.truncated||preview.segments.length>50000?<p className="note">Preview truncated at the segment limit; this is not the complete toolpath.</p>:null}
 {!!preview.unsupported_motion.length&&<p className="note">Unsupported motion: {preview.unsupported_motion.join(', ')}. Arcs are omitted, not approximated.</p>}
 {layers.length>0?<><label>Observed extrusion height<input type="range" min="0" max={layers.length-1} step="1" value={layer} onChange={e=>setLayer(Number(e.target.value))}/></label><p>Height {selected} mm · observed plane {layer+1} of {layers.length}</p><svg role="img" aria-label="Actual linear extrusion toolpaths" viewBox={viewBox}>{visible.map((s,i)=><line key={i} x1={s.from[0]} y1={-s.from[1]} x2={s.to[0]} y2={-s.to[1]} stroke={colors[s.tool%colors.length]} strokeWidth="1.5" vectorEffect="non-scaling-stroke"/>)}</svg><ul className="tool-legend">{tools.map(t=><li key={t}><span style={{background:colors[t%colors.length]}}/>Tool {t} (engine index, not IFS lane)</li>)}</ul></>:<p>No linear extrusion geometry was reported.</p>}
 <h3>Estimates parsed from actual G-code</h3>{Object.keys(preview.estimates).length?<dl>{Object.entries(preview.estimates).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>:<p>No estimates reported in G-code comments.</p>}
 </div>;
}
