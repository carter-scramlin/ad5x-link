import {afterEach,expect,it,vi} from 'vitest';
import {searchModels,modelFiles,importModel} from './modelApi';
const item={id:'42',source:'printables',title:'A tray',author:'Designer',thumbnail_url:'https://media.printables.com/tray.jpg',source_url:'https://www.printables.com/model/42',license:'CC BY',download_mode:'direct'};
afterEach(()=>vi.unstubAllGlobals());
it('rejects oversized model identifiers instead of truncating them',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({items:[{...item,id:'x'.repeat(2001)},item],sources:[],has_more:false}))));
 expect((await searchModels('t','all','tray')).items).toEqual([item]);
});
it('uses the authenticated request transport and normalizes real results',async()=>{
 const signal=new AbortController().signal;
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({items:[item],sources:[{id:'printables',label:'Printables',status:'available',message:'Live results'}],has_more:false}))));
 expect((await searchModels('secret','all','tray & box',signal)).items).toEqual([item]);
 expect(fetch).toHaveBeenCalledWith('/api/v1/models/search?source=all&q=tray%20%26%20box',expect.objectContaining({headers:{Authorization:'Bearer secret'},signal:expect.any(AbortSignal)}));
});
it('rejects malformed payloads and removes untrusted source links and images',async()=>{
 const payloads=[{items:[{...item,source_url:'javascript:alert(1)'},{...item,id:'43',thumbnail_url:'https://printables.com.evil.test/x'},{...item,id:'44',source_url:'https://makerworld.com/en/models/44'}],sources:[],has_more:false},{items:'not a list',sources:[],has_more:false}];
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(payloads.shift()))));
 const data=await searchModels('t','all','tray');expect(data.items).toHaveLength(1);expect(data.items[0].thumbnail_url).toBeNull();
 await expect(searchModels('t','all','tray')).rejects.toThrow('Invalid model search response');
});
it('rejects oversized file identifiers and deduplicates accepted file IDs',async()=>{
 const file={id:'f',name:'tray.stl',kind:'stl',importable:true,size_bytes:20};
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({files:[{...file,id:'x'.repeat(2001)},file,{...file,name:'duplicate.stl'}],source_url:item.source_url}))));
 expect((await modelFiles('t','printables','42')).files).toEqual([file]);
});
it.each([
 {id:'p',kind:7}, {id:'p',kind:'unknown'}, {id:'p',kind:'stl',filename:8},
 {id:'p',kind:'stl',name:{}}, {id:'p',kind:'stl',created_at:4},
 {id:'../p',kind:'stl'}, {id:'x'.repeat(2001),kind:'stl'}, {id:'p'},
])('rejects malformed imported projects without coercing fields: %j',async(project)=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(project))));
 await expect(importModel('t','printables','42','f')).rejects.toThrow('Invalid project response');
});
it('validates file kinds and imports with explicit JSON fields',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(url)=>new Response(JSON.stringify(String(url).endsWith('/files')?{files:[{id:'f',name:'tray.stl',size_bytes:20,kind:'stl',importable:true},{id:'g',name:'bad.gcode',size_bytes:null,kind:'unsupported',importable:true}],source_url:item.source_url}:{id:'project',filename:'tray.stl',kind:'stl'}))));
 const files=await modelFiles('t','printables','42');expect(files.files[1].importable).toBe(false);
 expect(await importModel('t','printables','42','f')).toMatchObject({id:'project'});
 expect(fetch).toHaveBeenLastCalledWith('/api/v1/models/import',expect.objectContaining({method:'POST',headers:expect.objectContaining({'Content-Type':'application/json'}),body:JSON.stringify({source:'printables',model_id:'42',file_id:'f'})}));
});
