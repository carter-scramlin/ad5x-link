import {useCallback,useEffect,useRef,useState} from 'react';
import {Printer,Layers,Library,ArrowUpFromLine,Sun,Moon,ShieldCheck,Box,Search,RefreshCw} from 'lucide-react';
import {request,validateProject,type Status,type Project} from './api';
import {importModel,type Model,type ModelFile} from './modelApi';
import Discover from './Discover';
import Slicing from './Slicing';
type Tab='Discover'|'Prepare'|'Library'|'Printer';
export default function App(){
 const [token,setToken]=useState(()=>sessionStorage.getItem('ad5x-token')||'');
 const [draft,setDraft]=useState('');const [status,setStatus]=useState<Status|null>(null);const [error,setError]=useState('');
 const [tab,setTab]=useState<Tab>('Discover');const [dark,setDark]=useState(false);
 const [projects,setProjects]=useState<Project[]>([]);const [uploading,setUploading]=useState(false);const [uploadMessage,setUploadMessage]=useState('');const [libraryLoading,setLibraryLoading]=useState(false);
 const [sliceLocked,setSliceLocked]=useState(false);const [selectedProject,setSelectedProject]=useState<Project|null>(null);
 const session=useRef<AbortController|null>(null);const importingRef=useRef(false);const lockedRef=useRef(false);const libraryGeneration=useRef(0);
 const updateSliceLock=useCallback((locked:boolean)=>{lockedRef.current=locked;setSliceLocked(locked);},[]);
 useEffect(()=>{
  const controller=new AbortController();session.current=controller;importingRef.current=false;lockedRef.current=false;
  setStatus(null);setError('');setProjects([]);setSelectedProject(null);setUploading(false);setUploadMessage('');setSliceLocked(false);setLibraryLoading(false);
  return()=>controller.abort();
 },[token]);
 const disconnect=()=>{session.current?.abort();sessionStorage.removeItem('ad5x-token');setToken('');setStatus(null);setError('');};
 const loadProjects=async()=>{
  const signal=session.current?.signal;if(!token||!signal||signal.aborted)return;
  const generation=++libraryGeneration.current;setLibraryLoading(true);
  try{const data=await request<Project[]|{projects:Project[]}>('/projects',token,{signal});if(!signal.aborted&&generation===libraryGeneration.current){const rows=Array.isArray(data)?data:data?.projects;if(!Array.isArray(rows))throw new Error('Invalid project response. Refresh the library and retry.');setProjects(rows.map(validateProject));}}
  catch(e){if(!signal.aborted&&generation===libraryGeneration.current)setUploadMessage(e instanceof Error?e.message:'Library unavailable.');}
  finally{if(!signal.aborted&&generation===libraryGeneration.current)setLibraryLoading(false);}
 };
 useEffect(()=>{if(tab==='Library')void loadProjects();},[tab,token]);
 const performImport=async(create:(signal:AbortSignal)=>Promise<Project>,name:string)=>{
  const signal=session.current?.signal;if(!token||!signal||signal.aborted||importingRef.current||lockedRef.current)return;
  importingRef.current=true;setUploading(true);setUploadMessage('');
  try{
   const result=await create(signal);if(signal.aborted)return;
   const project=validateProject(result);
   const fetched=await request<unknown>('/projects/'+encodeURIComponent(project.id),token,{signal});if(signal.aborted)return;
   const readback=validateProject(fetched);
   if(readback.id!==project.id)throw new Error('Invalid project response. Project identity changed; refresh the library and retry.');
   setSelectedProject(readback);setUploadMessage('Imported '+name);setTab('Prepare');await loadProjects();
  }catch(e){if(!signal.aborted)setUploadMessage(e instanceof Error?e.message:'Import failed. Please retry.');}
  finally{if(!signal.aborted){importingRef.current=false;setUploading(false);}}
 };
 const upload=async(file:File)=>{
  if(!/\.(stl|3mf|gcode)$/i.test(file.name)){setUploadMessage('Choose an STL, 3MF or G-code file.');return;}
  await performImport(signal=>{const form=new FormData();form.append('file',file);return request<Project>('/projects',token,{method:'POST',body:form,signal});},file.name);
 };
 const importDiscovered=(model:Model,file:ModelFile)=>{if(file.importable)void performImport(signal=>importModel(token,model.source,model.id,file.id,signal),file.name);};
 const importControl=<label className={'button-link file-button '+(!token||uploading||sliceLocked?'disabled':'')}><ArrowUpFromLine size={17}/>{uploading?'Importing…':'Import file'}<input aria-label="Choose STL, 3MF or G-code" type="file" accept=".stl,.3mf,.gcode" disabled={!token||uploading||sliceLocked} onChange={e=>{const file=e.target.files?.[0];if(file)void upload(file);e.target.value='';}}/></label>;
 useEffect(()=>{
  if(!token)return;let alive=true;let timer:ReturnType<typeof setTimeout>|undefined;const controller=new AbortController();
  const poll=async()=>{try{const data=await request<Status>('/printers/ad5x/status',token,{signal:controller.signal});if(alive){setStatus(data);setError('');}}catch(e){if(alive){setStatus(null);setError(e instanceof Error&&e.message.startsWith('Access')?e.message:'Printer service unavailable. Check your connection; current readings unavailable.');}}finally{if(alive)timer=setTimeout(poll,5000);}};
  void poll();return()=>{alive=false;controller.abort();clearTimeout(timer);};
 },[token]);
 return <div className={dark?'app dark':'app light'}>
  <a className="skip-link" href="#workspace">Skip to workspace</a>
  <header className="app-header"><a className="brand" href="#workspace" onClick={()=>setTab('Discover')}><Layers size={23}/>AD5X <span>Link</span></a><div className="header-tools"><span className="workspace-label">Your print workspace</span><button className="icon-button" aria-label={dark?'Use light theme':'Use dark theme'} onClick={()=>setDark(!dark)}>{dark?<Sun size={19}/>:<Moon size={19}/>}</button></div></header>
  <nav className="main-nav" aria-label="Main navigation">{[{name:'Discover' as const,Icon:Search},{name:'Prepare' as const,Icon:Layers},{name:'Library' as const,Icon:Library},{name:'Printer' as const,Icon:Printer}].map(({name,Icon})=><button key={name} aria-current={tab===name?'page':undefined} onClick={()=>setTab(name)}><Icon size={20}/><span>{name}</span></button>)}<div className="nav-foot"><ShieldCheck size={16}/><span>Printer monitoring only</span></div></nav>
  <main id="workspace"><div className="page-heading"><div><span className="eyebrow">{tab==='Printer'?'ADVENTURER 5X':'WORKSPACE'}</span><h1>{tab}</h1><p>{tab==='Discover'?'Find the next thing worth making.':tab==='Prepare'?'Your model. Your material. Your settings.':tab==='Library'?'Original files, saved in your workspace.':'Live readings, without printer commands.'}</p></div>{importControl}</div>
   {!token&&<section className="card connection"><h2>Connect your workspace</h2><p>Use your application access token. Printer credentials stay on your server.</p><form onSubmit={e=>{e.preventDefault();if(draft.trim()){sessionStorage.setItem('ad5x-token',draft.trim());setToken(draft.trim());setDraft('');}}}><label htmlFor="token">Access token</label><div className="input-row"><input id="token" type="password" autoComplete="off" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Paste your access token" required/><button className="primary">Connect</button></div></form><small>Stored in this browser tab’s session only.</small></section>}
   {error&&<div role="alert" className="error"><strong>Connection needs attention</strong><p>{error}</p><button onClick={disconnect}>Change access token</button></div>}
   {uploadMessage&&<p className="import-message" role="status">{uploadMessage}</p>}
   <div hidden={tab!=='Discover'}><Discover key={token} token={token} locked={sliceLocked} importing={uploading} onImport={importDiscovered}/></div>
   {tab==='Library'&&<section className="card library"><div className="section-heading"><h2>Application library</h2><button disabled={!token||libraryLoading} onClick={()=>void loadProjects()}><RefreshCw size={15}/>Refresh library</button></div><p>Original uploads, not files on the printer. 3MF files are preserved; project editing is not yet qualified.</p>{!token?<p>Connect to browse saved projects.</p>:libraryLoading?<p role="status">Loading library…</p>:projects.length?<div className="project-list">{projects.map(p=><article className="project-row" key={p.id}><Box size={23}/><div><h3>{p.filename||p.name||p.id}</h3><small>Original upload</small></div><span className="file-kind">{p.kind||'FILE'}</span><button disabled={sliceLocked||uploading} aria-label={'Prepare '+(p.filename||p.name||p.id)} onClick={()=>{if(lockedRef.current||importingRef.current)return;setSelectedProject(p);setTab('Prepare');}}>Prepare</button></article>)}</div>:<div className="empty-state"><h3>No projects yet</h3><p>Find a model in Discover or use Import file.</p></div>}</section>}
   {tab==='Printer'&&<><div className="mode-banner"><ShieldCheck size={16}/><strong>{status?status.mode==='mock'?'MOCK · Simulated printer':'LIVE · Read-only monitoring':'NOT CONNECTED'}</strong><span>No printer actions enabled</span></div><div className="printer-layout"><Telemetry status={status}/><section className="card"><h2>Read-only connection</h2><p>Updates every 5 seconds. No commands are sent to the printer.</p><p className="note">Camera availability has not been verified. Physical controls are unavailable.</p>{token&&<button onClick={disconnect}>Disconnect session</button>}</section></div><section className="card"><h2>IFS · Four-slot system</h2><p>Saved material details and actual sensor readings are separate.</p><div className="slots">{[1,2,3,4].map(n=>{const slot=status?.slots?.find(s=>s.slot===n);return <article className="slot" key={n}><div className="slot-top"><span className="slot-number">Slot {n}</span><span className="swatch" style={{background:slot?.color&&/^#[0-9a-fA-F]{6}$/.test(slot.color)?slot.color:'var(--raised)'}}/></div><h3>{slot?.material||'Unknown material'}</h3><p>{slot?.color||'Color not recorded'}</p><dl><dt>Presence sensor</dt><dd>{slot?.present==null?'Unknown':slot.present?'Present':'Not present'}</dd><dt>Active sensor</dt><dd>{slot?.active==null?'Unknown':slot.active?'Active':'Inactive'}</dd><dt>Lane identifier</dt><dd>{slot?.lane_id||'Not reported'}</dd></dl></article>;})}</div><p className="note">Unknown does not mean empty. Load, unload and metadata editing are not enabled.</p></section></>}
   <div hidden={tab!=='Prepare'}><Slicing key={token+':'+(selectedProject?.id||'')} token={token} project={selectedProject} importing={uploading} onLockChange={updateSliceLock}/></div>
   <footer><span><ShieldCheck size={14}/>Original files stay in your workspace. Physical printing is disabled.</span>{tab!=='Printer'&&<span className="session-status">{status?status.mode==='mock'?'MOCK · Simulated printer':'LIVE · Read-only monitoring':'NOT CONNECTED'}</span>}</footer>
   {!window.isSecureContext&&<p className="secure-note">Installation and offline PWA features require HTTPS or localhost.</p>}
  </main>
 </div>;
}
function Telemetry({status}:{status:Status|null}){
 const val=(x:number|null|undefined)=>x==null?'—':Math.round(x)+'°';
 return <section className="card telemetry"><div className="section-heading"><h2>Printer status</h2><span className={'status-dot '+(status?.connected?'connected':'')}/></div><div className="printer-state">{status?.state||'Waiting for connection'}</div><p>{status?.filename||'No active file reported'}</p><div className="temperature-grid"><div><span>Nozzle</span><strong>{val(status?.temperatures?.extruder?.actual)}<small> / {val(status?.temperatures?.extruder?.target)}</small></strong></div><div><span>Build plate</span><strong>{val(status?.temperatures?.bed?.actual)}<small> / {val(status?.temperatures?.bed?.target)}</small></strong></div></div><div className="progress-label"><span>Print progress</span><strong>{status?.progress==null?'Not reported':Math.round(status.progress*100)+'%'}</strong></div><progress aria-label="Print progress" max="1" value={status?.progress??0}/><small>Layer {status?.current_layer??'not reported'} · {status?.connected?'Printer connected':'Printer connection not confirmed'}</small></section>;
}
