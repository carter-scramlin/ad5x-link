import {useEffect,useRef,useState} from 'react';
import {Search,ExternalLink,ImageOff,ChevronDown} from 'lucide-react';
import {searchModels,modelFiles,type Model,type ModelFile,type ModelFilter,type SearchResult} from './modelApi';
interface Props {token:string;locked:boolean;importing:boolean;onImport:(model:Model,file:ModelFile)=>void}
export default function Discover({token,locked,importing,onImport}:Props){
 const [query,setQuery]=useState('');const [filter,setFilter]=useState<ModelFilter>('all');const [result,setResult]=useState<SearchResult|null>(null);
 const [searched,setSearched]=useState('');const [loading,setLoading]=useState(false);const [error,setError]=useState('');
 const [chosen,setChosen]=useState<string|null>(null);const [files,setFiles]=useState<ModelFile[]>([]);const [fileId,setFileId]=useState('');const [fileLoading,setFileLoading]=useState(false);const [fileError,setFileError]=useState('');const [fileMessage,setFileMessage]=useState('');
 const searchController=useRef<AbortController|null>(null);const fileController=useRef<AbortController|null>(null);
 useEffect(()=>()=>{searchController.current?.abort();fileController.current?.abort();},[token]);
 const search=async()=>{
  if(!token||!query.trim())return;
  searchController.current?.abort();fileController.current?.abort();const controller=new AbortController();searchController.current=controller;
  setLoading(true);setError('');setResult(null);setChosen(null);setFiles([]);setSearched(query.trim());
  try{const data=await searchModels(token,filter,query.trim(),controller.signal);if(!controller.signal.aborted)setResult(data);}
  catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:'Model search unavailable. Please retry.');}
  finally{if(!controller.signal.aborted)setLoading(false);}
 };
 const choose=async(model:Model)=>{
  fileController.current?.abort();if(chosen===model.source+':'+model.id){setChosen(null);return;}
  const controller=new AbortController();fileController.current=controller;setChosen(model.source+':'+model.id);setFiles([]);setFileId('');setFileLoading(true);setFileError('');setFileMessage('');
  try{const data=await modelFiles(token,model.source,model.id,controller.signal);if(!controller.signal.aborted){setFiles(data.files);setFileMessage(data.message||'');}}
  catch(e){if(!controller.signal.aborted)setFileError(e instanceof Error?e.message:'Files unavailable. Open the source and import manually.');}
  finally{if(!controller.signal.aborted)setFileLoading(false);}
 };
 return <section className="discover" aria-label="Model discovery">
  <form className="model-search" role="search" onSubmit={e=>{e.preventDefault();void search();}}>
   <label htmlFor="model-query">Find a model</label><div className="search-row"><Search size={20} aria-hidden="true"/><input id="model-query" type="search" placeholder="Search models, objects, ideas…" value={query} maxLength={200} onChange={e=>setQuery(e.target.value)}/><button className="primary" disabled={!token||!query.trim()}>Search</button></div>
   <div className="source-chips" aria-label="Model source">{(['all','printables','makerworld'] as const).map(source=><button type="button" key={source} aria-pressed={filter===source} onClick={()=>setFilter(source)}>{source==='all'?'All sources':source==='printables'?'Printables':'MakerWorld'}</button>)}</div>
  </form>
  {!token&&<p className="note">Connect your workspace to search sources and import models.</p>}
  {loading&&<p role="status">Searching sources…</p>}{error&&<p className="error" role="alert">{error} You can also download from the source and import a file.</p>}
  {result&&<div className="source-statuses">{result.sources.map(source=><div className="source-status" key={source.id}><div><strong>{source.label}</strong><span className={'source-state '+source.status}>{source.status==='browser_only'?'Browser download':source.status==='available'?'Available':'Unavailable'}</span></div><p>{source.message}</p>{source.status!=='available'&&<a className="text-link" target="_blank" rel="noopener noreferrer" href={source.id==='makerworld'?'https://makerworld.com/en/search/models?keyword='+encodeURIComponent(searched):'https://www.printables.com/search/models?q='+encodeURIComponent(searched)}>Download on {source.label}<ExternalLink size={14}/></a>}</div>)}</div>}
  {!loading&&!error&&(!result||!result.items.length)&&<div className="discovery-empty"><h2>{result?'No integrated results':'What would you like to make?'}</h2><p>{result?'Try another search, or download from a source and use Import file.':'Search Printables and MakerWorld, or bring a model you already have.'}</p><p className="note">Source access can vary. When integrated search is unavailable, open the source and import a downloaded file.</p></div>}
  {result&&result.items.length>0&&<><div className="results-heading"><h2>Models</h2><span>Results for “{searched}”</span></div><div className="model-grid">{result.items.map(model=>{const open=chosen===model.source+':'+model.id;return <article className={'model-card '+(open?'model-open':'')} key={model.source+':'+model.id}>
   <a className="model-image" href={model.source_url} target="_blank" rel="noopener noreferrer" aria-label={'View '+model.title+' on '+model.source}>{model.thumbnail_url?<img src={model.thumbnail_url} alt={model.title} loading="lazy" referrerPolicy="no-referrer" onError={e=>{e.currentTarget.hidden=true;}}/>:<span><ImageOff size={25}/>No preview provided</span>}</a>
   <div className="model-content"><div className="model-source">{model.source==='printables'?'Printables':'MakerWorld'}</div><h3>{model.title}</h3><p>by {model.author}</p><small>{model.license||'License not provided — check source'}</small>
   {model.download_mode==='direct'?<button className="choose-files" aria-expanded={open} aria-label={'Choose files for '+model.title} onClick={()=>void choose(model)}>Choose files<ChevronDown size={16}/></button>:<><a className="button-link" href={model.source_url} target="_blank" rel="noopener noreferrer">Download on {model.source==='makerworld'?'MakerWorld':'Printables'}<ExternalLink size={14}/></a><p className="note">Then use Import file. External downloads are not automatic.</p></>}
   {open&&<div className="model-files">{fileLoading&&<p role="status">Loading files…</p>}{fileError&&<p role="alert">{fileError}</p>}{fileMessage&&<p>{fileMessage}</p>}{!fileLoading&&!fileError&&!files.length&&<p>No downloadable files. Open the source to download manually.</p>}{files.length>0&&<><fieldset disabled={locked||importing}><legend>Choose one file</legend>{files.map(file=><label className="file-option" key={file.id}><input type="radio" name={'model-file-'+model.id} checked={fileId===file.id} disabled={!file.importable} onChange={()=>setFileId(file.id)}/><span>{file.name}<small>{file.kind==='unsupported'?'Unsupported file':file.kind==='project3mf'?'3MF · preserved original; editing not qualified':'STL · ready for slicing'}{file.size_bytes!==null?' · '+new Intl.NumberFormat().format(file.size_bytes)+' bytes':''}</small></span></label>)}</fieldset><button className="primary" disabled={!fileId||locked||importing||!token} onClick={()=>{const file=files.find(f=>f.id===fileId);if(file?.importable&&!locked&&!importing)onImport(model,file);}}>{importing?'Importing…':'Import selected file'}</button>{locked&&<p className="note">Wait for preparation to finish before replacing the model.</p>}</>}<a className="text-link" href={model.source_url} target="_blank" rel="noopener noreferrer">Open source<ExternalLink size={14}/></a></div>}
   </div></article>;})}</div>{result.has_more&&<p className="note">More models may be available on the source. Refine your search to narrow these results.</p>}</>}
 </section>;
}
