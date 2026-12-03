import {afterEach,expect,it,vi} from 'vitest';
import {request} from './api';
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});
function stalledFetch(){
 const fetch=vi.fn((_url:unknown,options?:RequestInit)=>new Promise<Response>((_resolve,reject)=>{
  const signal=options?.signal;
  if(signal?.aborted)reject(signal.reason);
  else signal?.addEventListener('abort',()=>reject(signal.reason),{once:true});
 }));
 vi.stubGlobal('fetch',fetch);return fetch;
}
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
