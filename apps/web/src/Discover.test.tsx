import {act,cleanup,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,expect,it,vi} from 'vitest';
import Discover from './Discover';
const item={id:'42',source:'printables',title:'Desk tray',author:'Alex',thumbnail_url:'https://media.printables.com/tray.jpg',source_url:'https://www.printables.com/model/42',license:'CC BY',download_mode:'direct'};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const renderDiscover=(props={})=>render(<Discover token="t" locked={false} importing={false} onImport={vi.fn()} {...props}/>);
it('searches only on submit with source filters and real attribution',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({items:[item],sources:[{id:'printables',label:'Printables',status:'available',message:'Live results'}],has_more:false}))));
 renderDiscover();const user=userEvent.setup();expect(fetch).not.toHaveBeenCalled();
 await user.click(screen.getByRole('button',{name:'Printables'}));await user.type(screen.getByRole('searchbox'),'tray');await user.click(screen.getByRole('button',{name:'Search'}));
 expect(await screen.findByText('Desk tray')).toBeInTheDocument();expect(screen.getByText('by Alex')).toBeInTheDocument();expect(screen.getByText('CC BY')).toBeInTheDocument();expect(screen.getByRole('img')).toHaveAttribute('src',item.thumbnail_url);
 expect(fetch).toHaveBeenCalledWith('/api/v1/models/search?source=printables&q=tray',expect.anything());
});
it('shows source failures and browser-only download honestly, without invented results',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({items:[],sources:[{id:'makerworld',label:'MakerWorld',status:'browser_only',message:'Download in your browser, then import the file.'}],has_more:false}))));
 renderDiscover();const user=userEvent.setup();await user.type(screen.getByRole('searchbox'),'tray');await user.click(screen.getByRole('button',{name:'Search'}));
 expect(await screen.findByText('Download in your browser, then import the file.')).toBeInTheDocument();expect(screen.getByRole('link',{name:'Download on MakerWorld'})).toHaveAttribute('href','https://makerworld.com/en/search/models?keyword=tray');expect(screen.getByText(/No integrated results/)).toBeInTheDocument();
});
it('opens inline file choices and only permits supported imports',async()=>{
 const onImport=vi.fn();vi.stubGlobal('fetch',vi.fn(async(url)=>new Response(JSON.stringify(String(url).includes('/files')?{source_url:item.source_url,files:[{id:'f',name:'tray.stl',kind:'stl',size_bytes:30,importable:true},{id:'g',name:'tray.gcode',kind:'unsupported',size_bytes:null,importable:false}]}:{items:[item],sources:[],has_more:false}))));
 renderDiscover({onImport});const user=userEvent.setup();await user.type(screen.getByRole('searchbox'),'tray');await user.click(screen.getByRole('button',{name:'Search'}));await user.click(await screen.findByRole('button',{name:'Choose files for Desk tray'}));
 expect(await screen.findByLabelText(/tray.gcode/)).toBeDisabled();expect(screen.getByRole('button',{name:'Import selected file'})).toBeDisabled();await user.click(screen.getByLabelText(/tray.stl/));await user.click(screen.getByRole('button',{name:'Import selected file'}));expect(onImport).toHaveBeenCalledWith(expect.objectContaining({id:'42'}),expect.objectContaining({id:'f'}));
});
it('reports provider errors and suppresses superseded search responses',async()=>{
 let finish!:(r:Response)=>void;vi.stubGlobal('fetch',vi.fn().mockImplementationOnce(()=>new Promise<Response>(r=>{finish=r;})).mockResolvedValueOnce(new Response('{}',{status:503})));
 renderDiscover();const user=userEvent.setup();await user.type(screen.getByRole('searchbox'),'old');await user.click(screen.getByRole('button',{name:'Search'}));await user.clear(screen.getByRole('searchbox'));await user.type(screen.getByRole('searchbox'),'new');await user.click(screen.getByRole('button',{name:'Search'}));expect(await screen.findByRole('alert')).toHaveTextContent('503');
 await act(async()=>finish(new Response(JSON.stringify({items:[item],sources:[],has_more:false}))));expect(screen.queryByText('Desk tray')).not.toBeInTheDocument();
});
it('disables model imports while the prepare workspace is locked',async()=>{
 vi.stubGlobal('fetch',vi.fn(async(url)=>new Response(JSON.stringify(String(url).includes('/files')?{source_url:item.source_url,files:[{id:'f',name:'tray.stl',kind:'stl',size_bytes:30,importable:true}]}:{items:[item],sources:[],has_more:false}))));
 const view=renderDiscover();const user=userEvent.setup();await user.type(screen.getByRole('searchbox'),'tray');await user.click(screen.getByRole('button',{name:'Search'}));await user.click(await screen.findByRole('button',{name:'Choose files for Desk tray'}));await user.click(await screen.findByLabelText(/tray.stl/));view.rerender(<Discover token="t" locked importing={false} onImport={vi.fn()}/>);expect(screen.getByRole('button',{name:'Import selected file'})).toBeDisabled();
});
