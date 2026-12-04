import {act,cleanup,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import App from './App';
const status={mode:'mock',connected:true,state:'standby',temperatures:{extruder:{actual:22,target:0},bed:{actual:21,target:0}},progress:null,current_layer:null,filename:null,revision:'1',slots:[{slot:4,lane_id:'lane-x',material:'PLA',color:'#ff0000',present:null,active:false}]};
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();});
beforeEach(()=>{sessionStorage.clear();vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(status))));});
it('does not overlap polling while the previous status request is pending',async()=>{
 vi.useFakeTimers();sessionStorage.setItem('ad5x-token','test');
 vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})));
 render(<App/>);
 await act(async()=>{await vi.advanceTimersByTimeAsync(10000);});
 expect(fetch).toHaveBeenCalledTimes(1);
});
it('retries a timed-out lifecycle-bound poll and cancels pending work on unmount',async()=>{
 vi.useFakeTimers();sessionStorage.setItem('ad5x-token','test');
 const signals:AbortSignal[]=[];
 vi.stubGlobal('fetch',vi.fn((_url,options)=>new Promise<Response>((_resolve,reject)=>{
  const signal=options.signal as AbortSignal;signals.push(signal);
  signal.addEventListener('abort',()=>reject(signal.reason),{once:true});
 })));
 const view=render(<App/>);
 await act(async()=>{await vi.advanceTimersByTimeAsync(12000);});
 expect(signals).toHaveLength(1);expect(signals[0].aborted).toBe(true);
 expect(screen.getByRole('alert')).toBeInTheDocument();
 await act(async()=>{await vi.advanceTimersByTimeAsync(4999);});
 expect(signals).toHaveLength(1);
 await act(async()=>{await vi.advanceTimersByTimeAsync(1);});
 expect(signals).toHaveLength(2);
 await act(async()=>{view.unmount();});
 expect(signals[1].aborted).toBe(true);expect(vi.getTimerCount()).toBe(0);
 await act(async()=>{await vi.advanceTimersByTimeAsync(20000);});
 expect(signals).toHaveLength(2);
});
it('clears connected telemetry after a failed refresh and recovers on the next poll',async()=>{
 vi.useFakeTimers();sessionStorage.setItem('ad5x-token','test');
 vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(status))).mockRejectedValueOnce(new Error('offline')).mockImplementation(async()=>new Response(JSON.stringify(status))));
 render(<App/>);
 await act(async()=>{await vi.advanceTimersByTimeAsync(0);});
 expect(screen.getByText(/Printer connected/)).toBeInTheDocument();
 await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
 expect(screen.getByRole('alert')).toBeInTheDocument();
 expect(screen.queryByText(/Printer connected/)).not.toBeInTheDocument();
 expect(screen.queryByText('MOCK · Simulated printer')).not.toBeInTheDocument();
 expect(screen.getByText('NOT CONNECTED')).toBeInTheDocument();
 expect(screen.queryByText('standby')).not.toBeInTheDocument();
 await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
 expect(screen.queryByRole('alert')).not.toBeInTheDocument();
 expect(screen.getByText(/Printer connected/)).toBeInTheDocument();
});
it('connects using a session-only bearer token and labels simulated telemetry',async()=>{
 render(<App/>); const user=userEvent.setup();
 await user.type(screen.getByLabelText('Access token'),'session-secret');
 await user.click(screen.getByRole('button',{name:'Connect'}));
 await screen.findByText('MOCK · Simulated printer');
 expect(fetch).toHaveBeenCalledWith('/api/v1/printers/ad5x/status',expect.objectContaining({headers:expect.objectContaining({Authorization:'Bearer session-secret'})}));
 expect(sessionStorage.getItem('ad5x-token')).toBe('session-secret');
 expect(window.localStorage.getItem('ad5x-token')).toBeNull();
 expect(screen.getByRole('button',{name:'Slice model'})).toBeDisabled();
});
it('imports an original STL into the application library without starting a print',async()=>{
 sessionStorage.setItem('ad5x-token','upload-token');
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>new Response(JSON.stringify(String(url).endsWith('/projects')?(options?.method==='POST'?{id:'p-1',filename:'part.stl',kind:'stl'}:{projects:[{id:'p-1',filename:'part.stl',kind:'stl'}]}):status))));
 render(<App/>);const user=userEvent.setup();
 await user.upload(screen.getByLabelText('Choose STL, 3MF or G-code'),new File(['solid test\nendsolid test'],'part.stl',{type:'model/stl'}));
 await screen.findByText('Imported part.stl');
 expect(screen.getByText('Selected original: part.stl')).toBeInTheDocument();
 expect(fetch).toHaveBeenCalledWith('/api/v1/projects',expect.objectContaining({method:'POST',body:expect.any(FormData)}));
 await user.click(screen.getByRole('button',{name:'Library'}));
 await screen.findByText('part.stl');
 expect(screen.getByText('Original upload')).toBeInTheDocument();
 await user.click(screen.getByRole('button',{name:'Prepare part.stl'}));
 expect(screen.getByText('Selected original: part.stl')).toBeVisible();
});
it('clears the previous session library and import message on reconnect',async()=>{
 sessionStorage.setItem('ad5x-token','old');
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>new Response(JSON.stringify(String(url).includes('/projects')?(options?.method==='POST'?{id:'old',filename:'old.stl'}:{projects:[{id:'old',filename:'old.stl'}]}):status))));
 render(<App/>);const user=userEvent.setup();
 await user.upload(screen.getByLabelText('Choose STL, 3MF or G-code'),new File(['solid'],'old.stl'));
 await screen.findByText('Imported old.stl');
 await user.click(screen.getByRole('button',{name:'Library'}));await screen.findByText('old.stl');
 await user.click(screen.getByRole('button',{name:'Printer'}));
 await user.click(screen.getByRole('button',{name:'Disconnect session'}));
 expect(screen.queryByText('Imported old.stl')).not.toBeInTheDocument();
 // Leave the new session library pending so old data cannot be masked by a fast response.
 vi.stubGlobal('fetch',vi.fn(async(url)=>String(url).endsWith('/projects')?new Promise<Response>(()=>{}):new Response(JSON.stringify(status))));
 await user.type(screen.getByLabelText('Access token'),'new');await user.click(screen.getByRole('button',{name:'Connect'}));
 await user.click(screen.getByRole('button',{name:'Library'}));
 expect(screen.queryByText('old.stl')).not.toBeInTheDocument();
 expect(screen.queryByText('Imported old.stl')).not.toBeInTheDocument();
});
it('ignores a previous session library response arriving after reconnect',async()=>{
 sessionStorage.setItem('ad5x-token','old');let finish!:(response:Response)=>void;
 vi.stubGlobal('fetch',vi.fn(async(url,options)=>String(url).endsWith('/projects')?(new Headers(options?.headers).get('Authorization')==='Bearer old'?new Promise<Response>(resolve=>{finish=resolve;}):new Response('{"projects":[]}')):new Response(JSON.stringify(status))));
 render(<App/>);const user=userEvent.setup();
 await user.click(screen.getByRole('button',{name:'Library'}));
 await user.click(screen.getByRole('button',{name:'Printer'}));await user.click(screen.getByRole('button',{name:'Disconnect session'}));
 await user.type(screen.getByLabelText('Access token'),'new');await user.click(screen.getByRole('button',{name:'Connect'}));
 await user.click(screen.getByRole('button',{name:'Library'}));
 await act(async()=>{finish(new Response('{"projects":[{"id":"old","filename":"private-old.stl"}]}'));});
 expect(screen.queryByText('private-old.stl')).not.toBeInTheDocument();
});
it.each(['post','detail'])('ignores an old upload %s result without affecting a new session import',async(phase)=>{
 sessionStorage.setItem('ad5x-token','old');let finish!:(response:Response)=>void;let oldSignal:AbortSignal|undefined|null;
 const fetchMock=vi.fn(async(url,options)=>{
  if(!String(url).includes('/projects'))return new Response(JSON.stringify(status));
  const old=new Headers(options?.headers).get('Authorization')==='Bearer old';
  if(old&&((phase==='post'&&options?.method==='POST')||(phase==='detail'&&String(url).endsWith('/old')))){
   oldSignal=options?.signal;return new Promise<Response>(resolve=>{finish=resolve;});
  }
  if(!old&&options?.method==='POST')return new Promise<Response>(()=>{});
  return new Response(JSON.stringify({id:'old',filename:'old.stl'}));
 });vi.stubGlobal('fetch',fetchMock);
 render(<App/>);const user=userEvent.setup();
 await user.upload(screen.getByLabelText('Choose STL, 3MF or G-code'),new File(['solid'],'old.stl'));
 await user.click(screen.getByRole('button',{name:'Printer'}));await user.click(screen.getByRole('button',{name:'Disconnect session'}));
 await user.type(screen.getByLabelText('Access token'),'new');await user.click(screen.getByRole('button',{name:'Connect'}));
 await user.click(screen.getByRole('button',{name:'Print'}));
 expect(screen.getByLabelText('Choose STL, 3MF or G-code')).toBeEnabled();
 await user.upload(screen.getByLabelText('Choose STL, 3MF or G-code'),new File(['solid'],'new.stl'));
 await act(async()=>{finish(new Response('{"id":"old","filename":"old.stl"}'));});
 expect(screen.queryByText('Imported old.stl')).not.toBeInTheDocument();
 expect(screen.getByLabelText('Choose STL, 3MF or G-code')).toBeDisabled();
 expect(oldSignal?.aborted).toBe(true);
 expect(fetchMock.mock.calls.filter(([url,options])=>String(url).includes('/projects')&&new Headers(options?.headers).get('Authorization')==='Bearer old')).toHaveLength(phase==='post'?1:2);
});
it('blocks replacing the project while slice workspace work is pending',async()=>{
 sessionStorage.setItem('ad5x-token','test');vi.stubGlobal('fetch',vi.fn(async(url)=>String(url).endsWith('/profiles')?new Promise<Response>(()=>{}):new Response(JSON.stringify(status))));
 render(<App/>);await userEvent.click(screen.getByRole('button',{name:'Load engine profiles'}));
 expect(screen.getByLabelText('Choose STL, 3MF or G-code')).toBeDisabled();
});
it('blocks profile capture and slicing of A while upload B is pending',async()=>{
 sessionStorage.setItem('ad5x-token','test');let finish!:(r:Response)=>void;
 const profiles={engine:{},library:{document:{schema:14,revision:1,printers:[{id:'p',name:'AD5X',model:'Flashforge AD5X',nozzles:[{diameter:0.4}],slots:[{id:'s',filament:'f'}]}],processes:[{id:'q',name:'Process'}],filaments:[{id:'f',name:'PLA'}]}}};
 const calls:string[]=[];vi.stubGlobal('fetch',vi.fn(async(url,options)=>{
  const path=String(url);calls.push(path);
  if(path.endsWith('/profiles'))return new Response(JSON.stringify(profiles));
  if(path.endsWith('/snapshots'))return new Response(JSON.stringify({id:'a'.repeat(64)}));
  if(path.endsWith('/projects')&&options?.method==='POST')return new Promise<Response>(r=>{finish=r;});
  if(path.endsWith('/projects'))return new Response(JSON.stringify([{id:'A',filename:'A.stl',kind:'stl'}]));
  if(path.endsWith('/B'))return new Response(JSON.stringify({id:'B',filename:'B.stl',kind:'stl'}));
  return new Response(JSON.stringify(status));
 }));
 render(<App/>);const user=userEvent.setup();await user.click(screen.getByRole('button',{name:'Library'}));await user.click(await screen.findByRole('button',{name:'Prepare A.stl'}));
 await user.click(screen.getByRole('button',{name:'Load engine profiles'}));
 for(const [label,value] of [['Printer profile','p'],['Process profile','q'],['Engine slot','s'],['Filament profile','f']])await user.selectOptions(screen.getByLabelText(label),value);
 await user.type(screen.getByLabelText('Nozzle diameter (mm)'),'0.4');await user.type(screen.getByLabelText('Layer height (mm)'),'0.2');
 await user.click(screen.getByRole('button',{name:'Capture profile snapshot'}));await screen.findByText('Snapshot: '+'a'.repeat(64));
 await user.upload(screen.getByLabelText('Choose STL, 3MF or G-code'),new File(['solid'],'B.stl'));
 for(const name of ['Load engine profiles','Capture profile snapshot','Slice model'])expect(screen.getByRole('button',{name})).toBeDisabled();
 expect(screen.getByLabelText('Printer profile')).toBeDisabled();
 await user.click(screen.getByRole('button',{name:'Slice model'}));expect(calls.some(p=>p.endsWith('/projects/A/slices'))).toBe(false);
 await act(async()=>finish(new Response(JSON.stringify({id:'B',filename:'B.stl',kind:'stl'}))));
 await screen.findByText('Selected original: B.stl');expect(screen.getByRole('button',{name:'Load engine profiles'})).toBeEnabled();expect(screen.queryByText('Snapshot: '+'a'.repeat(64))).not.toBeInTheDocument();
});
it('lets an invalid session token be replaced immediately',async()=>{
 sessionStorage.setItem('ad5x-token','revoked');
 vi.stubGlobal('fetch',vi.fn(async()=>new Response('{}',{status:401})));
 render(<App/>);await screen.findByRole('alert');
 await userEvent.click(screen.getByRole('button',{name:'Change access token'}));
 expect(screen.getByLabelText('Access token')).toBeInTheDocument();
 expect(sessionStorage.getItem('ad5x-token')).toBeNull();
});
