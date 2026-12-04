import {describe,it,expect} from 'vitest';
import {validatePreview,validateProfiles} from './slicingValidation';

const profiles=()=>({library:{document:{schema:14,revision:1,
 printers:[{id:'printer-test',name:'Test printer',model:'Flashforge AD5X',nozzles:[{diameter:.4}],slots:[{id:'slot-test',filament:'filament-test'}]}],
 processes:[{id:'process-test',name:'Test process'}],filaments:[{id:'filament-test',name:'Test filament'}]}}});
const preview=()=>({segments:[{from:[0,0,.2],to:[5,5,.2],z:.2,tool:0}],layers:[.2],truncated:false,unsupported_motion:[],estimates:{'estimated printing time':'2s'}});
const replace=(root:unknown,path:string,value:unknown)=>{
 const parts=path.split('.'); let target:any=root;
 for(const key of parts.slice(0,-1))target=target[key];
 target[parts.at(-1)!]=value;
 return root;
};

describe('profile boundary validation before React state',()=>{
 it('accepts the supported shape without substituting defaults',()=>expect(()=>validateProfiles(profiles())).not.toThrow());
 it.each([null,[],0,'not an object'])('rejects an invalid outer value %j',value=>expect(()=>validateProfiles(value)).toThrow());
 const cases:Array<[string,unknown]>=[
  ['library',null],['library',[]],['library.document',null],['library.document',[]],
  ['library.document.schema',13],['library.document.revision',-1],['library.document.revision',Infinity],
  ['library.document.printers',null],['library.document.printers',{}],['library.document.printers.0',null],
  ['library.document.printers.0.nozzles',null],['library.document.printers.0.nozzles',{}],
  ['library.document.printers.0.nozzles.0',null],['library.document.printers.0.nozzles.0.diameter',Infinity],
  ['library.document.printers.0.nozzles.0.diameter',NaN],['library.document.printers.0.slots',null],
  ['library.document.printers.0.slots',{}],['library.document.printers.0.slots.0',null],
  ['library.document.printers.0.slots.0.id',''],['library.document.printers.0.slots.0.filament',null],
  ['library.document.processes',null],['library.document.processes',{}],['library.document.processes.0',[]],
  ['library.document.filaments',null],['library.document.filaments',{}],
  ['library.document.printers.0.name','x'.repeat(4097)],['library.notices',{}],['library.problems',[]],
 ];
 it.each(cases)('rejects malformed %s (%j)',(path,value)=>expect(()=>validateProfiles(replace(profiles(),path,value))).toThrow());
 it('enforces each profile collection boundary',()=>{
  for(const key of ['printers','processes','filaments'] as const){
   const value=profiles(); const document=value.library.document;
   const entry=document[key][0];
   (document as any)[key]=Array(1000).fill(entry);
   expect(()=>validateProfiles(value)).not.toThrow();
   (document as any)[key].push(entry);
   expect(()=>validateProfiles(value)).toThrow();
  }
 });
 it('bounds nested collections and notices',()=>{
  for(const [path,entry,max] of [
   ['library.document.printers.0.nozzles',{diameter:.4},64],
   ['library.document.printers.0.slots',{id:'s',filament:'f'},64],
   ['library.notices',{message:'test'},1000],
  ] as const){
   const value=replace(profiles(),path,Array(max).fill(entry));
   expect(()=>validateProfiles(value)).not.toThrow();
   replace(value,path,Array(max+1).fill(entry));
   expect(()=>validateProfiles(value)).toThrow();
  }
 });
});

describe('toolpath boundary validation before SVG state',()=>{
 it('accepts finite supported geometry',()=>expect(()=>validatePreview(preview())).not.toThrow());
 it.each([null,[],0,'invalid'])('rejects an invalid outer value %j',value=>expect(()=>validatePreview(value)).toThrow());
 const cases:Array<[string,unknown]>=[
  ['segments',null],['segments',{}],['segments.0',null],['segments.0.from',null],['segments.0.to',{}],
  ['segments.0.from',[0,0]],['segments.0.to',[0,0,0,0]],['segments.0.from.0',NaN],
  ['segments.0.from.1',Infinity],['segments.0.to.0',-Infinity],['segments.0.z',1000001],
  ['segments.0.tool',-1],['segments.0.tool',256],['segments.0.tool',.5],['segments.0.tool','0'],
  ['layers',null],['layers',{}],['layers.0',Infinity],['truncated','false'],
  ['unsupported_motion',null],['unsupported_motion.0',{}],['estimates',null],['estimates',[]],
  ['estimates.duration',{}],['estimates.duration','x'.repeat(4097)],
 ];
 it.each(cases)('rejects malformed %s (%j)',(path,value)=>expect(()=>validatePreview(replace(preview(),path,value))).toThrow());
 it('bounds segment and layer counts',()=>{
  for(const [key,entry] of [['segments',preview().segments[0]],['layers',.2]] as const){
   const value=preview(); (value as any)[key]=Array(50000).fill(entry);
   expect(()=>validatePreview(value)).not.toThrow();
   (value as any)[key].push(entry);
   expect(()=>validatePreview(value)).toThrow();
  }
 });
 it('bounds warnings and estimate counts',()=>{
  const value=preview(); value.unsupported_motion=Array(257).fill('G2') as never[];
  expect(()=>validatePreview(value)).toThrow();
  value.unsupported_motion=[];
  value.estimates=Object.fromEntries(Array.from({length:257},(_,i)=>['test'+i,'test'])) as any;
  expect(()=>validatePreview(value)).toThrow();
 });
});
