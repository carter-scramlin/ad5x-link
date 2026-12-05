import {afterEach,expect,it,vi} from 'vitest';
import {request,validateProject} from './api';
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});
it.each(['stl','project3mf','sliced3mf','gcode'])('accepts minimal %s projects without extra display fields',kind=>{
 expect(validateProject({id:'p-1',kind})).toEqual({id:'p-1',kind});
});
it.each([null,[],{}, {id:'',kind:'stl'}, {id:'p/q',kind:'stl'}, {id:'p',kind:'STL'}, {id:'p',kind:'stl',filename:null}])('rejects unsafe project records: %j',value=>{
 expect(()=>validateProject(value)).toThrow('Invalid project response');
});
function stalledFetch(){
 const fetch=vi.fn((_url:unknown,options?:RequestInit)=>new Promise<Response>((_resolve,reject)=>{
  const signal=options?.signal;
  if(signal?.aborted)reject(signal.reason);
  else signal?.addEventListener('abort',()=>reject(signal.reason),{once:true});
 }));
 vi.stubGlobal('fetch',fetch);return fetch;
}
it('reads an authenticated artifact as a blob without putting the token in its URL',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response('G1 X1 E1')));
 const blob=await request<Blob>('/slices/test/artifact','test',{},'blob');expect(blob.size).toBe(8);expect(blob.type).toContain('text/plain');
 expect(fetch).toHaveBeenCalledWith('/api/v1/slices/test/artifact',expect.objectContaining({headers:{Authorization:'Bearer test'}}));
});
it('shows a bounded backend error code rather than disguising profile qualification failures',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response('{"detail":{"code":"nozzle_mismatch"}}',{status:422})));
 await expect(request('/slicing/snapshots','test')).rejects.toThrow('nozzle_mismatch');
});
it('times out a stalled fetch even when a lifecycle signal is supplied',async()=>{
 vi.useFakeTimers();const fetch=stalledFetch();const lifecycle=new AbortController();
 const result=request('/status','test',{signal:lifecycle.signal});
 const rejected=expect(result).rejects.toMatchObject({name:'TimeoutError'});
 await vi.advanceTimersByTimeAsync(12000);await rejected;
 expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
 expect(lifecycle.signal.aborted).toBe(false);
 expect(vi.getTimerCount()).toBe(0);
});
it('cancels a stalled fetch on lifecycle abort and removes its timer and listener',async()=>{
 vi.useFakeTimers();stalledFetch();const lifecycle=new AbortController();
 const remove=vi.spyOn(lifecycle.signal,'removeEventListener');
 const result=request('/status','test',{signal:lifecycle.signal});
 const rejected=expect(result).rejects.toMatchObject({name:'AbortError'});
 lifecycle.abort();await rejected;
 expect(vi.getTimerCount()).toBe(0);
 expect(remove).toHaveBeenCalledWith('abort',expect.any(Function));
});
it('cleans deadline and lifecycle listener after a successful response body',async()=>{
 vi.useFakeTimers();const lifecycle=new AbortController();
 const remove=vi.spyOn(lifecycle.signal,'removeEventListener');
 vi.stubGlobal('fetch',vi.fn(async()=>new Response('{"ok":true}')));
 await expect(request('/status','test',{signal:lifecycle.signal})).resolves.toEqual({ok:true});
 expect(vi.getTimerCount()).toBe(0);
 expect(remove).toHaveBeenCalledWith('abort',expect.any(Function));
});
