import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFile} from 'node:fs/promises';
const source = await readFile(new URL('../../apps/android/bridge.js', import.meta.url),'utf8').catch(()=>null);
function install(timers={setTimeout,clearTimeout}){
 assert.ok(source,'shared UI native fetch adapter is not implemented');
 const sent=[];const store=new Map();
 class Storage {setItem(k,v){store.set(k,v);}getItem(k){return store.get(k);}removeItem(k){store.delete(k);}}
 const context={window:null,Ad5xNative:{session:()=> 'test-session',cancel:(session,id)=>sent.push({cancel:id,session}),request:s=>sent.push(JSON.parse(s)),disconnect:session=>sent.push({disconnect:session})},sessionStorage:new Storage(),Storage,Response,Request,Headers,FormData,Blob,Uint8Array,ArrayBuffer,URL,DOMException,AbortController,TextDecoder,btoa,atob,...timers,console};
 context.window=context;vm.runInNewContext(source,context);
 return {context,sent};
}
test('native adapter routes only versioned relative API calls and never forwards JS bearer',async()=>{
 const {context:c,sent}=install();
 assert.equal(c.sessionStorage.getItem('ad5x-token'),'native-keystore');
 const pending=c.fetch('/api/v1/printers/ad5x/status',{headers:{Authorization:'Bearer must-not-forward'}});
 await new Promise(r=>setImmediate(r));
 assert.equal(sent.length,1);assert.equal(sent[0].path,'/api/v1/printers/ad5x/status');
 assert.equal(JSON.stringify(sent).includes('must-not-forward'),false);
 c.__ad5xResult(sent[0].id,200,btoa('{"mode":"mock"}'),'application/json','', 'test-session');
 assert.deepEqual(await (await pending).json(),{mode:'mock'});
 for(const path of ['https://evil.test/api/v1/x','//evil.test','/secret','/api/v1/../secret','/api/v1/%2e%2e/secret']) await assert.rejects(c.fetch(path));
});
test('multipart file bytes and generated boundary reach native transport',async()=>{
 const {context:c,sent}=install();const body=new FormData();body.append('file',new Blob(['solid test\nendsolid test']),'part.stl');
 const pending=c.fetch('/api/v1/projects',{method:'POST',body});
 await new Promise(r=>setTimeout(r,20));
 assert.match(sent[0].contentType,/multipart\/form-data; boundary=/);
 const bytes=atob(sent[0].body);assert.match(bytes,/filename="part.stl"/);assert.match(bytes,/solid test/);
 c.__ad5xResult(sent[0].id,201,btoa('{"id":"project"}'),'application/json','', 'test-session');assert.equal((await pending).status,201);
});
test('abort rejects stale delivery and disconnect removes persisted native bearer',async()=>{
 const {context:c,sent}=install();const controller=new AbortController();
 const pending=c.fetch('/api/v1/projects',{signal:controller.signal});
 await new Promise(r=>setImmediate(r));controller.abort();await assert.rejects(pending,{name:'AbortError'});
 assert.deepEqual(sent[1],{cancel:sent[0].id,session:'test-session'});
 c.__ad5xResult(sent[0].id,200,btoa('{}'),'application/json','', 'test-session');
 c.sessionStorage.removeItem('ad5x-token');assert.deepEqual(sent.at(-1),{disconnect:'test-session'});
});

test('JS deadline cancels native request rather than merely dropping promise',async()=>{
 const timers=[];const {context:c,sent}=install({setTimeout:fn=>{timers.push(fn);return 1;},clearTimeout:()=>{}});
 const pending=c.fetch('/api/v1/projects');
 timers[0]();await assert.rejects(pending,/timed out/);
 assert.deepEqual(sent[1],{cancel:sent[0].id,session:'test-session'});
 assert.equal(sent[0].session,'test-session');
});
test('response identity rejects stale page delivery even when request id is reused',async()=>{
 const {context:c,sent}=install();const abort=new AbortController();
 const pending=c.fetch('/api/v1/projects',{signal:abort.signal});
 c.__ad5xResult(sent[0].id,200,btoa('"stale"'),'application/json','', 'old-session');
 c.__ad5xResult(sent[0].id,200,btoa('"fresh"'),'application/json','', 'test-session');
 try {assert.equal(await (await pending).json(),'fresh');} finally {abort.abort();}
});
test('oversized imports fail before invoking native transport',async()=>{
 const {context:c,sent}=install();
 await assert.rejects(c.fetch('/api/v1/projects',{method:'POST',body:new Blob([new Uint8Array(8*1024*1024+65537)])}),/8 MiB/);
 assert.equal(sent.length,0);
});
