import {useEffect,useRef,useState} from 'react';
import {Printer,Layers,Library,ArrowUpFromLine,Sun,Moon,Link,ShieldCheck,Box,ChevronRight,WifiOff,RefreshCw} from 'lucide-react';
import {request,type Status,type Project} from './api';
import Slicing from './Slicing';
export default function App(){
 const [token,setToken]=useState(()=>sessionStorage.getItem('ad5x-token')||'');
 const [draft,setDraft]=useState('');const [status,setStatus]=useState<Status|null>(null);const [error,setError]=useState('');
 const [tab,setTab]=useState('Print');const [dark,setDark]=useState(true);
 const [projects,setProjects]=useState<Project[]>([]);const [uploading,setUploading]=useState(false);const [uploadMessage,setUploadMessage]=useState('');
 const [sliceLocked,setSliceLocked]=useState(false);
 const [selectedProject,setSelectedProject]=useState<Project|null>(null);
 const session=useRef<AbortController|null>(null);
 useEffect(()=>{
  const controller=new AbortController();session.current=controller;
  setProjects([]);setSelectedProject(null);setUploading(false);setUploadMessage('');
  return()=>controller.abort();
 },[token]);
 const loadProjects=async()=>{
  const signal=session.current?.signal;if(!token||!signal||signal.aborted)return;
  try{
   const data=await request<Project[]|{projects:Project[]}>('/projects',token,{signal});
   if(!signal.aborted)setProjects(Array.isArray(data)?data:data.projects||[]);
  }catch(e){if(!signal.aborted)setUploadMessage(e instanceof Error?e.message:'Library unavailable.');}
 };
 useEffect(()=>{if(tab==='Library')void loadProjects();},[tab,token]);
 const upload=async(file:File)=>{
  const signal=session.current?.signal;if(!token||!signal||signal.aborted||uploading||sliceLocked)return;
  if(!/\.(stl|3mf|gcode)$/i.test(file.name)){setUploadMessage('Choose an STL, 3MF or G-code file.');return;}
  setUploading(true);setUploadMessage('');
  try{
   const form=new FormData();form.append('file',file);
   const project=await request<Project>('/projects',token,{method:'POST',body:form,signal});
   if(signal.aborted)return;
   await request<Project>('/projects/'+encodeURIComponent(project.id),token,{signal});
   if(signal.aborted)return;
   setSelectedProject(project);setUploadMessage('Imported '+file.name);await loadProjects();
  }catch(e){if(!signal.aborted)setUploadMessage(e instanceof Error?e.message:'Upload failed. Please retry.');}
  finally{if(!signal.aborted)setUploading(false);}
 };
 const importControl=<div className="import-control"><label className={'primary file-button '+(!token||uploading||sliceLocked?'disabled':'')}><ArrowUpFromLine size={18}/>{uploading?'Importing…':'Import a model'}<input aria-label="Choose STL, 3MF or G-code" type="file" accept=".stl,.3mf,.gcode" disabled={!token||uploading||sliceLocked} onChange={e=>{const file=e.target.files?.[0];if(file)void upload(file);e.target.value='';}}/></label><small>STL, 3MF or G-code · original file preserved</small>{uploadMessage&&<p role="status">{uploadMessage}</p>}</div>;

 useEffect(()=>{if(!token)return;let alive=true;let timer:ReturnType<typeof setTimeout>|undefined;const controller=new AbortController();
 const poll=async()=>{try{const data=await request<Status>('/printers/ad5x/status',token,{signal:controller.signal});if(alive){setStatus(data);setError('');}}catch(e){if(alive){setStatus(null);setError(e instanceof Error&&e.message.startsWith('Access')?e.message:'Printer service unavailable. Check your connection; current readings unavailable.');}}finally{if(alive)timer=setTimeout(poll,5000);}};
 void poll();return()=>{alive=false;controller.abort();clearTimeout(timer);};},[token]);
 return <div className={dark?'app dark':'app light'}>
 <header><a className="brand" href="#"><span className="brand-icon"><Layers size={23}/></span> AD5X <span className="muted">Link</span></a><button className="icon-button" aria-label={dark?'Use light theme':'Use dark theme'} onClick={()=>setDark(!dark)}>{dark?<Sun size={21}/>:<Moon size={21}/>}</button></header>
 <main>
 <div className="eyebrow">YOUR PRINT WORKSPACE</div><div className="page-title"><h1>{tab==='Print'?'Make something.':tab==='Filament'?'Your four colors.':tab==='Printer'?'At a glance.':'Made & saved.'}</h1><span className="device-label">ADVENTURER 5X</span></div>
 <div className={'mode-banner '+(status?.mode==='live'?'live-mode':'')}><ShieldCheck size={17}/><strong>{status?status.mode==='mock'?'MOCK · Simulated printer':'LIVE · Read-only monitoring':'NOT CONNECTED'}</strong><span>No printer actions enabled</span></div>
 {!token&&<section className="card connection"><div className="section-heading"><Link size={20}/><h2>Connect your workspace</h2></div><p>Enter an application access token from your server. Printer credentials stay on the server.</p><form onSubmit={e=>{e.preventDefault();if(draft.trim()){sessionStorage.setItem('ad5x-token',draft.trim());setToken(draft.trim());setDraft('');}}}><label htmlFor="token">Access token</label><div className="input-row"><input id="token" type="password" autoComplete="off" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Paste your access token" required/><button className="primary">Connect</button></div></form><small>Stored in this browser tab’s session only.</small></section>}
 {error&&<div role="alert" className="error"><WifiOff size={20}/><div><strong>Connection needs attention</strong><p>{error}</p>{status&&<small>Last readings are stale — not a current printer state.</small>}<button onClick={()=>{sessionStorage.removeItem('ad5x-token');setToken('');setStatus(null);setError('');}}>Change access token</button></div></div>}
 {tab==='Print'&&<><section className="hero card"><div className="hero-copy"><span className="pill">A NEW START</span><h2>From idea<br/>to your next print.</h2><p>Bring a model. Keep your colors.<br/>Prepare everything in one place.</p>{importControl}</div><div className="printer-art" aria-hidden="true"><div className="printer-top">AD5X</div><div className="printer-window"><div className="gantry"/><div className="nozzle"/><div className="model-cube"/><div className="print-bed"/></div><div className="printer-base"><i/><span>FLASHFORGE</span></div></div></section><div className="two-col"><section className="card"><div className="section-heading"><Box size={20}/><h2>Preparation</h2></div><p>Original files stay in your application library.</p><div className="steps"><span className="step active">1 · Import</span><ChevronRight size={16}/><span className="step">2 · Slice</span><ChevronRight size={16}/><span className="step">3 · Print</span></div><p>Choose explicit engine profiles below. Software slicing never enables physical printing.</p></section><Telemetry status={status}/></div></>}
 {tab==='Filament'&&<section className="card"><div className="section-heading"><Layers size={20}/><h2>IFS · Four-slot system</h2></div><p>Saved material details and actual sensor readings are separate.</p><div className="slots">{[1,2,3,4].map(n=>{const slot=status?.slots?.find(s=>s.slot===n);return <article className="slot" key={n}><div className="slot-top"><span className="slot-number">{n}</span><span className="spool" style={{'--spool-color':slot?.color&&/^#[0-9a-fA-F]{6}$/.test(slot.color)?slot.color:'#77818e'} as React.CSSProperties}/></div><h3>{slot?.material||'Unknown material'}</h3><p>{slot?.color||'Color not recorded'}</p><dl><dt>Presence sensor</dt><dd>{slot?.present==null?'Unknown':slot.present?'Present':'Not present'}</dd><dt>Active sensor</dt><dd>{slot?.active==null?'Unknown':slot.active?'Active':'Inactive'}</dd><dt>Lane identifier</dt><dd>{slot?.lane_id||'Not reported'}</dd></dl><button disabled>Load</button> <button disabled>Unload</button></article>;})}</div><p className="note">Load, unload, and metadata editing are unavailable: verified filament actions are not enabled. Unknown does not mean empty.</p></section>}
 {tab==='Printer'&&<><Telemetry status={status}/><section className="card"><div className="section-heading"><Printer size={20}/><h2>Read-only connection</h2></div><p>Updates every 5 seconds. No commands are sent to the printer.</p><div className="control-row"><button disabled>Pause</button><button disabled>Resume</button><button disabled>Cancel print</button></div><p className="note">Controls need a verified command adapter and explicit authorization. Camera availability has not been verified.</p>{token&&<button onClick={()=>{sessionStorage.removeItem('ad5x-token');setToken('');setStatus(null);setError('');}}>Disconnect session</button>}</section></>}
 {tab==='Library'&&<section className="card"><h2>Application library</h2><p>Your original uploads — not files on the printer.</p>{importControl}{!token?<p className="note">Connect to import and browse saved projects.</p>:<><button onClick={()=>void loadProjects()}><RefreshCw size={16}/> Refresh library</button>{projects.length?<div className="project-list">{projects.map(p=><article className="project-row" key={p.id}><span className="file-icon"><Box size={22}/></span><div><h3>{p.filename||p.name||p.id}</h3><small>Original upload</small></div><span className="file-kind">{p.kind||'FILE'}</span><button disabled={sliceLocked||uploading} aria-label={'Prepare '+(p.filename||p.name||p.id)} onClick={()=>{setSelectedProject(p);setTab('Print');}}>Prepare</button></article>)}</div>:<div className="empty-state"><Library size={36}/><h3>A home for your next idea.</h3><p>No projects loaded. Import a file to begin.</p></div>}</>}</section>}
 <div hidden={tab!=='Print'}><Slicing key={token+':'+(selectedProject?.id||'')} token={token} project={selectedProject} importing={uploading} onLockChange={setSliceLocked}/></div>
 {!window.isSecureContext&&<div className="secure-note"><ShieldCheck size={17}/><span>Browser mode · Installation and offline PWA features require HTTPS or localhost. Local monitoring still works.</span></div>}
 <footer><span><ShieldCheck size={14}/> Your server. Your printer. Your files.</span><span>Early access · monitoring first</span></footer>
 </main><nav aria-label="Main navigation">{[{name:'Print',Icon:ArrowUpFromLine},{name:'Filament',Icon:Layers},{name:'Printer',Icon:Printer},{name:'Library',Icon:Library}].map(({name,Icon})=><button key={name} aria-current={tab===name?'page':undefined} onClick={()=>setTab(name)}><Icon size={22}/><span>{name}</span></button>)}</nav>
 </div>;
}
function Telemetry({status}:{status:Status|null}){const val=(x:number|null|undefined)=>x==null?'—':Math.round(x)+'°';return <section className="card telemetry"><div className="section-heading"><Printer size={20}/><h2>Printer status</h2><span className={'status-dot '+(status?.connected?'connected':'')}/></div><div className="printer-state">{status?.state||'Waiting for connection'}</div><p>{status?.filename||'No active file reported'}</p><div className="temperature-grid"><div><span>Nozzle</span><strong>{val(status?.temperatures.extruder.actual)}<small> / {val(status?.temperatures.extruder.target)}</small></strong></div><div><span>Build plate</span><strong>{val(status?.temperatures.bed.actual)}<small> / {val(status?.temperatures.bed.target)}</small></strong></div></div><div className="progress-label"><span>Print progress</span><strong>{status?.progress==null?'Not reported':Math.round(status.progress*100)+'%'}</strong></div><progress max="1" value={status?.progress??0}/><small>Layer {status?.current_layer??'not reported'} · {status?.connected?'Printer connected':'Printer connection not confirmed'}</small></section>;}
