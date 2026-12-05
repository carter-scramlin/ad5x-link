import {cleanup,render,screen,waitFor,fireEvent,act} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,expect,it,vi} from 'vitest';
import Slicing from './Slicing';
// HTTP fixtures only: no sample geometry or profiles are bundled in the live UI.
const profiles={engine:{version:'0.5.8'},library:{document:{schema:14,revision:10,printers:[{id:'profile:p',name:'Engine AD5X',model:'Flashforge AD5X',nozzles:[{diameter:0.4}],slots:[{id:'slot:a',filament:'profile:f',colour:'#123456'}]}],processes:[{id:'profile:q',name:'Everyday'}],filaments:[{id:'profile:f',name:'PLA'}]},notices:[],problems:{}}};
const project={id:'project',filename:'part.stl',kind:'stl'};
const preview={segments:[{from:[0,0,0.2],to:[5,0,0.2],tool:0,z:0.2},{from:[0,0,0.4],to:[0,5,0.4],tool:1,z:0.4}],layers:[0.2,0.4],truncated:true,unsupported_motion:['G2'],estimates:{'estimated printing time (normal mode)':'12s'}};
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});
function fixture(){const calls:{url:string;options?:RequestInit}[]=[];vi.stubGlobal('fetch',vi.fn(async(url,options)=>{calls.push({url:String(url),options});const path=String(url);let data:unknown={};if(path.endsWith('/profiles'))data=profiles;else if(path.endsWith('/snapshots'))data={id:'a'.repeat(64),verification:'unverified'};else if(path.endsWith('/projects/project/slices'))data={id:'slice',status:'slicing'};else if(path.endsWith('/slices/slice'))data={id:'slice',status:'completed',artifact_sha256:'b'.repeat(64)};else if(path.endsWith('/preview'))data=preview;else if(path.endsWith('/metadata'))data={inputs:{mode:'off'}};return new Response(JSON.stringify(data));}));return calls;}
async function select(user:ReturnType<typeof userEvent.setup>){await user.click(screen.getByRole('button',{name:'Load engine profiles'}));await user.selectOptions(await screen.findByLabelText('Printer profile'),'profile:p');await user.selectOptions(screen.getByLabelText('Process profile'),'profile:q');await user.selectOptions(screen.getByLabelText('Engine slot'),'slot:a');await user.selectOptions(screen.getByLabelText('Filament profile'),'profile:f');await user.type(screen.getByLabelText('Nozzle diameter (mm)'),'0.4');await user.type(screen.getByLabelText('Layer height (mm)'),'0.2');}
it('rejects nested malformed engine profiles before committing them',async()=>{
 fixture();const real=fetch;vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/profiles')?new Response(JSON.stringify({...profiles,library:{...profiles.library,document:{...profiles.library.document,printers:[{...profiles.library.document.printers[0],slots:null}]}}})):real(url,options)));
 render(<Slicing token="session" project={project}/>);await userEvent.click(screen.getByRole('button',{name:'Load engine profiles'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Unsupported engine profile library');expect(screen.queryByLabelText('Printer profile')).not.toBeInTheDocument();
});
it('rejects overflow coordinates before committing a preview',async()=>{
 fixture();const real=fetch;vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/preview')?new Response(JSON.stringify(preview).replace('"from":[0,0,0.2]','"from":[1e400,0,0.2]')):real(url,options)));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));
 expect(await screen.findByRole('alert')).toHaveTextContent('Invalid or oversized toolpath preview');expect(screen.queryByRole('img')).not.toBeInTheDocument();expect(screen.queryByText('Actual G-code preview')).not.toBeInTheDocument();
});
it('polls serially, cancels only the slice and aborts stale preview reads on unmount',async()=>{
 const calls=fixture();const real=fetch;let finish!:(r:Response)=>void;let pendingSignal:AbortSignal|undefined|null;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  if(String(url).endsWith('/slices/slice'))return new Response(JSON.stringify({id:'slice',status:'slicing',progress:null,stage:null}));
  if(String(url).endsWith('/cancel'))return new Response(JSON.stringify({id:'slice',status:'slicing',cancel_requested:true}));
  return real(url,options);
 }));
 const user=userEvent.setup();const view=render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('button',{name:'Cancel slice'});
 expect(screen.getByLabelText('Printer profile')).toBeDisabled();expect(screen.getByLabelText('Process profile')).toBeDisabled();expect(screen.getByLabelText('Layer height (mm)')).toBeDisabled();
 expect(screen.getByRole('button',{name:'Load engine profiles'})).toBeDisabled();expect(screen.getByRole('button',{name:'Capture profile snapshot'})).toBeDisabled();expect(screen.getByRole('button',{name:'Slice model'})).toBeDisabled();
 expect(screen.queryByText(/Engine progress/)).not.toBeInTheDocument();await user.click(screen.getByRole('button',{name:'Cancel slice'}));await screen.findByText(/waiting for terminal confirmation/);expect(screen.getByRole('button',{name:'Cancel slice'})).toBeDisabled();
 let polls=0;vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  if(String(url).endsWith('/slices/slice')){polls++;pendingSignal=options?.signal;return new Promise<Response>(r=>{finish=r;});}return real(url,options);
 }));
 await waitFor(()=>expect(polls).toBe(1),{timeout:2000});vi.useFakeTimers();
 await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});expect(polls).toBe(1);
 await act(async()=>{view.unmount();});expect(pendingSignal?.aborted).toBe(true);
 await act(async()=>finish(new Response(JSON.stringify({id:'slice',status:'completed'}))));expect(calls.filter(c=>c.url.endsWith('/preview'))).toHaveLength(0);
});
it('blocks 3MF slicing without hiding the preservation qualification gap',()=>{
 render(<Slicing token="session" project={{id:'3mf',filename:'assembly.3mf',kind:'project3mf'}}/>);
 expect(screen.getByRole('alert')).toHaveTextContent('per-object/material assignments');expect(screen.getByRole('button',{name:'Slice model'})).toBeDisabled();
});
it('invalidates a snapshot when explicit selections change and blocks nozzle mismatch',async()=>{
 fixture();const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));
 await user.clear(screen.getByLabelText('Nozzle diameter (mm)'));await user.type(screen.getByLabelText('Nozzle diameter (mm)'),'0.6');expect(screen.queryByText('Snapshot: '+'a'.repeat(64))).not.toBeInTheDocument();expect(screen.getByRole('button',{name:'Capture profile snapshot'})).toBeDisabled();expect(screen.getByText(/Nozzle mismatch/)).toBeInTheDocument();
});
it.each([
 ['Printer profile',''],['Process profile',''],['Nozzle diameter (mm)','0.6'],['Layer height (mm)','0.3'],
 ['Filament profile',''],['Engine slot',''],['Infill (%)','37'],['Wall loops','4'],['Supports','on'],['Refresh profiles',''],
])('invalidates the prior result when changing %s',async(label,value)=>{
 const calls=fixture();const real=fetch;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/settings')?new Response(JSON.stringify({available:true,fields:['infill_percent','wall_loops','supports']})):real(url,options)));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);
 await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(screen.getByText('Actual engine result metadata')).toBeInTheDocument();expect(screen.getByRole('button',{name:'Download G-code (unqualified)'})).toBeEnabled();
 if(label==='Refresh profiles')await user.click(screen.getByRole('button',{name:'Load engine profiles'}));
 else fireEvent.change(screen.getByLabelText(label),{target:{value}});
 expect(screen.queryByText('Snapshot: '+'a'.repeat(64))).not.toBeInTheDocument();
 expect(screen.queryByText('Slice slice: completed')).not.toBeInTheDocument();
 expect(screen.queryByRole('img',{name:'Actual linear extrusion toolpaths'})).not.toBeInTheDocument();
 expect(screen.queryByText('Actual engine result metadata')).not.toBeInTheDocument();
 expect(screen.queryByText(/Artifact SHA-256/)).not.toBeInTheDocument();expect(screen.queryByText('12s')).not.toBeInTheDocument();
 expect(screen.queryByRole('button',{name:'Download G-code (unqualified)'})).not.toBeInTheDocument();
 expect(screen.getByText('Your toolpath appears here')).toBeInTheDocument();expect(screen.getByRole('button',{name:'Start print'})).toBeDisabled();
 expect(calls.filter(c=>c.url.endsWith('/projects/project/slices'))).toHaveLength(1);
});
it.each([
 {type:'text/x-gcode',bytes:new TextEncoder().encode('; unqualified café\nG1 X5 E0.2\n')},
 {type:'application/octet-stream',bytes:new Uint8Array([0,10,13,127,128,255])},
])('downloads the exact $type artifact bytes through authenticated session requests and revokes its object URL',async({type,bytes})=>{
 const calls=fixture();const real=fetch;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  if(String(url).endsWith('/slices/slice/artifact')){calls.push({url:String(url),options});return new Response(bytes,{headers:{'Content-Type':type}});}
  return real(url,options);
 }));
 const create=vi.fn<(blob:Blob)=>string>(()=> 'blob:test-artifact'),revoke=vi.fn();const RealURL=URL;vi.stubGlobal('URL',class extends RealURL{static createObjectURL=create;static revokeObjectURL=revoke;});
 const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(function(this:HTMLAnchorElement){
  expect(this.href).toBe('blob:test-artifact');expect(this.download).toBe('unqualified-slice-slice.gcode');expect(this.isConnected).toBe(true);
 });
 try{
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 await user.click(screen.getByRole('button',{name:'Download G-code (unqualified)'}));await waitFor(()=>expect(revoke).toHaveBeenCalledWith('blob:test-artifact'));
 expect(create).toHaveBeenCalledOnce();expect(create.mock.calls[0]).toHaveLength(1);
 // Node's Response.blob() and jsdom's Blob can have different constructors.
 // Check the actual payload, not realm-dependent instanceof identity.
 const [blob]=create.mock.calls[0];expect(blob.type).toBe(type);expect(blob.size).toBe(bytes.byteLength);
 // jsdom Blob lacks arrayBuffer(); FileReader covers that implementation.
 const buffer=typeof blob.arrayBuffer==='function'?await blob.arrayBuffer():await new Promise<ArrayBuffer>((resolve,reject)=>{
  const reader=new FileReader();reader.onload=()=>resolve(reader.result as ArrayBuffer);reader.onerror=()=>reject(reader.error);reader.readAsArrayBuffer(blob);
 });
 expect(Array.from(new Uint8Array(buffer))).toEqual(Array.from(bytes));
 expect(click).toHaveBeenCalledOnce();expect(revoke).toHaveBeenCalledOnce();expect(document.querySelector('a[download]')).toBeNull();
 const downloads=calls.filter(c=>c.url.endsWith('/slices/slice/artifact'));expect(downloads).toHaveLength(1);
 expect(new Headers(downloads[0].options?.headers).get('Authorization')).toBe('Bearer session');
 expect(screen.getByRole('button',{name:'Start print'})).toBeDisabled();
 }finally{click.mockRestore();}
});
it('disables unsupported native blob downloads with an explicit save-flow limitation',async()=>{
 const calls=fixture();Object.defineProperty(window,'Ad5xNative',{value:{request:vi.fn()},configurable:true});
 try{
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('img');
 expect(screen.getByRole('button',{name:'Download G-code (unqualified)'})).toBeDisabled();expect(screen.getByText(/Native G-code saving is not supported/)).toBeInTheDocument();expect(calls.some(c=>c.url.endsWith('/artifact'))).toBe(false);
 }finally{delete (window as unknown as Record<string,unknown>).Ad5xNative;}
});
it('reports a workspace lock until pending profile work completes',async()=>{
 let finish!:(r:Response)=>void;vi.stubGlobal('fetch',vi.fn((url)=>String(url).endsWith('/settings')?Promise.resolve(new Response(JSON.stringify({available:false,fields:[]}))):new Promise<Response>(r=>{finish=r;})));const lock=vi.fn();
 const user=userEvent.setup();render(<Slicing token="session" project={project} onLockChange={lock}/>);
 await user.click(screen.getByRole('button',{name:'Load engine profiles'}));expect(lock).toHaveBeenLastCalledWith(true);
 await act(async()=>finish(new Response(JSON.stringify(profiles))));expect(lock).toHaveBeenLastCalledWith(false);
});
it('keeps profiles locked while completed result reads are pending',async()=>{
 fixture();const real=fetch;let finish!:(r:Response)=>void;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/preview')?new Promise<Response>(r=>{finish=r;}):real(url,options)));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByText('Slice slice: completed');
 expect(screen.getByRole('button',{name:'Slice model'})).toBeDisabled();
 await act(async()=>finish(new Response(JSON.stringify(preview))));await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(screen.getByRole('button',{name:'Slice model'})).toBeEnabled();
});
it.each(['failed','cancelled'])('recovers from an immediate %s creation response without polling',async status=>{
 const calls=fixture();const real=fetch;let submissions=0;const lock=vi.fn();
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  if(String(url).endsWith('/projects/project/slices')){submissions++;return new Response(JSON.stringify({id:'terminal',status,error_code:status==='failed'?'fixture_failure':undefined}));}
  return real(url,options);
 }));
 const user=userEvent.setup();render(<Slicing token="session" project={project} onLockChange={lock}/>);await select(user);
 await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByText('Slice terminal: '+status);
 expect(screen.getByRole('button',{name:'Slice model'})).toBeEnabled();expect(screen.getByRole('button',{name:'Capture profile snapshot'})).toBeEnabled();
 expect(screen.getByRole('button',{name:'Load engine profiles'})).toBeEnabled();expect(screen.getByLabelText('Process profile')).toBeEnabled();
 expect(lock).toHaveBeenLastCalledWith(false);expect(screen.queryByRole('button',{name:'Cancel slice'})).not.toBeInTheDocument();
 expect(screen.queryByRole('button',{name:'Download G-code (unqualified)'})).not.toBeInTheDocument();
 expect(calls.some(c=>c.url.includes('/slices/terminal'))).toBe(false);
 await user.click(screen.getByRole('button',{name:'Slice model'}));await waitFor(()=>expect(submissions).toBe(2));
 await user.click(screen.getByRole('button',{name:'Load engine profiles'}));await screen.findByLabelText('Printer profile');
 expect(screen.queryByText('Slice terminal: '+status)).not.toBeInTheDocument();expect(lock).toHaveBeenLastCalledWith(false);
});
it('reads an immediately completed creation result and recovers after a result-read failure',async()=>{
 const calls=fixture();const real=fetch;let fail=true;const lock=vi.fn();
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  if(String(url).endsWith('/projects/project/slices')){calls.push({url:String(url),options});return new Response(JSON.stringify({id:'slice',status:'completed',artifact_sha256:'b'.repeat(64)}));}
  if(String(url).endsWith('/preview')&&fail){fail=false;return new Response('{}',{status:503});}
  return real(url,options);
 }));
 const user=userEvent.setup();render(<Slicing token="session" project={project} onLockChange={lock}/>);await select(user);
 await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('alert');
 expect(screen.getByRole('button',{name:'Slice model'})).toBeEnabled();expect(lock).toHaveBeenLastCalledWith(false);
 await user.click(screen.getByRole('button',{name:'Retry result reads'}));await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(screen.getByText('Actual engine result metadata')).toBeInTheDocument();expect(screen.getByRole('button',{name:'Download G-code (unqualified)'})).toBeEnabled();
 expect(calls.filter(c=>c.url.endsWith('/projects/project/slices'))).toHaveLength(1);expect(lock).toHaveBeenLastCalledWith(false);
 expect(screen.getByRole('button',{name:'Start print'})).toBeDisabled();
});
it('can retry a failed preview read without submitting another slice',async()=>{
 const calls=fixture();const real=fetch;let failed=false;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>{if(String(url).endsWith('/preview')&&!failed){failed=true;return new Response('{}',{status:503});}return real(url,options);}));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));await screen.findByRole('alert');
 await user.click(screen.getByRole('button',{name:'Retry result reads'}));await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(calls.filter(c=>c.url.endsWith('/projects/project/slices'))).toHaveLength(1);
});
it('fits the selected observed plane without distant custom-start purge geometry from another height',async()=>{
 fixture();const real=fetch;
 const geometry={...preview,segments:[{from:[0,0,0.2],to:[5,5,0.2],tool:0,z:0.2},{from:[200,200,0.25],to:[220,210,0.25],tool:1,z:0.25}],layers:[0.2,0.25]};
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/preview')?new Response(JSON.stringify(geometry)):real(url,options)));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));
 const svg=await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(svg).toHaveAttribute('viewBox','-1 -6 7 7');expect(svg.querySelectorAll('line')).toHaveLength(1);
 expect(screen.getByText(/Observed heights include custom start\/end extrusion/)).toBeInTheDocument();
 expect(screen.getByText('Tool 1 (engine index, not IFS lane)')).toBeInTheDocument();
 expect(svg.querySelector('line')).toHaveAttribute('stroke','#6ee7b7');
 fireEvent.change(screen.getByLabelText('Observed extrusion height'),{target:{value:'1'}});
 expect(svg).toHaveAttribute('viewBox','199 -211 22 12');expect(svg.querySelector('line')).toHaveAttribute('stroke','#60a5fa');
});
it('uses a finite fallback viewport for an observed plane without bounded segments',async()=>{
 fixture();const real=fetch;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/preview')?new Response(JSON.stringify({...preview,layers:[0.25,0.2]})):real(url,options)));
 const user=userEvent.setup();render(<Slicing token="session" project={project}/>);await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));
 const svg=await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(svg.querySelectorAll('line')).toHaveLength(0);expect(svg).toHaveAttribute('viewBox','0 0 10 10');
 fireEvent.change(screen.getByLabelText('Observed extrusion height'),{target:{value:'1'}});
 expect(svg).toHaveAttribute('viewBox','-1 -1 7 2');expect(svg.querySelectorAll('line')).toHaveLength(1);
});
it('captures explicit profiles and traces an actual API slice to bounded layered toolpaths',async()=>{
 const calls=fixture();const user=userEvent.setup();render(<Slicing token="session" project={project}/>);
 expect(screen.getByText(/Unqualified profiles/)).toBeInTheDocument();expect(screen.getByRole('button',{name:'Slice model'})).toBeDisabled();
 await select(user);await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));
 await screen.findByText('Snapshot: '+'a'.repeat(64));await user.click(screen.getByRole('button',{name:'Slice model'}));
 await screen.findByRole('img',{name:'Actual linear extrusion toolpaths'});
 expect(JSON.parse(calls.find(c=>c.url.endsWith('/snapshots'))!.options!.body as string)).toEqual({selection:{printer:'profile:p',print:'profile:q',filaments:['profile:f'],slots:['slot:a'],layerHeight:0.2},nozzle:0.4});
 expect(calls.find(c=>c.url.endsWith('/projects/project/slices'))?.options?.body).toBe(JSON.stringify({snapshot_id:'a'.repeat(64)}));
 expect(screen.getByText(/Preview truncated/)).toBeInTheDocument();expect(screen.getByText(/Unsupported motion: G2/)).toBeInTheDocument();expect(screen.getByText('12s')).toBeInTheDocument();
 const svg=screen.getByRole('img',{name:'Actual linear extrusion toolpaths'});expect(svg.querySelectorAll('line')).toHaveLength(1);expect(svg.querySelector('line')).toHaveAttribute('x2','5');
 fireEvent.change(screen.getByLabelText('Observed extrusion height'),{target:{value:'1'}});expect(svg.querySelector('line')).toHaveAttribute('y2','-5');
 expect(screen.getByRole('button',{name:'Start print'})).toBeDisabled();
 expect(calls.every(c=>new Headers(c.options?.headers).get('Authorization')==='Bearer session')).toBe(true);
});
