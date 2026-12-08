import type {RenderingSample} from './EnvironmentalRuntimeV132';

export const ID_KEY='aether.telemetry.player.v1';
export const HISTORY_LIMIT=720; // approximately 60 minutes at five-second intervals
export const EVENT_LIMIT=200;
export type Health='starting'|'healthy'|'degraded'|'stalled'|'paused'|'hidden'|'fault';
export type Context={environment:string;profile:string;mode:string;paused:boolean;hidden:boolean;fullscreen:boolean};
export type HostMetrics={
 schemaVersion:1; timestamp:string; uptimeSeconds:number|null; load1m:number|null;
 availableMemoryMiB:number|null; swapUsedMiB:number|null; temperatureC:number|null;
 throttled:string|null; chromiumProcesses:number; chromiumRssMiB:number|null;
 chromiumPssMiB:number|null; chromiumPssReadable:number;
};
type Sample={
 timestamp:string; uptimeSeconds:number; health:Health; context:Context;
 fps:number|null; jsMs:number|null; worstP95Ms:number|null; renderSamples:number;
 width:number|null;height:number|null;lastRenderAgeMs:number|null;
};
type Event={timestamp:string;kind:string;detail:string};
type StorageAccess=()=>Pick<Storage,'getItem'|'setItem'>;
const uuid=()=>{
 const c=globalThis.crypto;
 if(typeof c.randomUUID==='function')return c.randomUUID();
 const bytes=c.getRandomValues(new Uint8Array(16));bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
 const raw=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
 return [raw.slice(0,8),raw.slice(8,12),raw.slice(12,16),raw.slice(16,20),raw.slice(20)].join('-');
};
const validId=(value:unknown):value is string=>typeof value==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);
export function playerIdentity(storage:StorageAccess,makeId=uuid){
 let id=makeId();
 try{
  const s=storage(),old=s.getItem(ID_KEY);
  if(validId(old))return {id:old,persistent:true};
  s.setItem(ID_KEY,id);
  return {id,persistent:s.getItem(ID_KEY)===id};
 }catch{return {id,persistent:false};}
}
function append<T>(list:T[],value:T,limit:number){list.push(value);if(list.length>limit)list.splice(0,list.length-limit);}
function round(value:number){return Math.round(value*100)/100;}
export class PlayerTelemetryV16 {
 readonly identity:ReturnType<typeof playerIdentity>;
 readonly sessionId:string;
 private start:number; private last:number|null=null; private graceUntil:number;
 private low=0;private health:Health='starting';private fault=false;
 private current:RenderingSample|null=null;
 private elapsed=0;private frames=0;private cost=0;private p95=0;private count=0;
 private lastRecord:number;private history:Sample[]=[];private events:Event[]=[];private hostHistory:HostMetrics[]=[];
 constructor(storage:StorageAccess,now:number,makeId=uuid){
  this.identity=playerIdentity(storage,makeId);this.sessionId=makeId();
  this.start=now;this.graceUntil=now+5000;this.lastRecord=now;
 }
 private resetBucket(){this.elapsed=0;this.frames=0;this.cost=0;this.p95=0;this.count=0;}
 reset(now:number){
  this.last=null;this.current=null;this.low=0;this.graceUntil=now+5000;this.resetBucket();
 }
 render(s:RenderingSample,now:number){
  if(![s.fps,s.js,s.p95,s.elapsed,s.frames,s.width,s.height].every(Number.isFinite)||s.elapsed<=0||s.frames<=0)return;
  this.current={...s};this.last=now;
  if(now>=this.graceUntil){
   this.low=s.fps<50?Math.min(3,this.low+1):0;
   this.elapsed+=s.elapsed;this.frames+=s.frames;this.cost+=s.js*s.frames;
   this.p95=Math.max(this.p95,s.p95);this.count++;
  }
 }
 event(kind:string,detail:string,time=new Date().toISOString()){
  append(this.events,{timestamp:time,kind:kind.slice(0,40),detail:detail.slice(0,240)},EVENT_LIMIT);
 }
 rendererFault(now:number){
  this.fault=true;this.reset(now);this.event('renderer-fault','Renderer reported a fatal error and stopped.');
 }
 host(sample:HostMetrics){append(this.hostHistory,{...sample},240);}
 tick(now:number,context:Context,time=new Date().toISOString()){
  const age=this.last===null?null:now-this.last;
  const next:Health=this.fault?'fault':context.hidden?'hidden':context.paused?'paused':
    now<this.graceUntil?'starting':age===null||age>5000?'stalled':this.low>=3?'degraded':'healthy';
  if(next!==this.health){this.event('health',this.health+' -> '+next,time);this.health=next;}
  const eligible=next==='healthy'||next==='degraded';
  const sample:Sample={timestamp:time,uptimeSeconds:Math.max(0,Math.floor((now-this.start)/1000)),health:next,context:{...context},
   fps:eligible&&this.count?round(1000*this.frames/this.elapsed):null,
   jsMs:eligible&&this.count?round(this.cost/this.frames):null,
   worstP95Ms:eligible&&this.count?round(this.p95):null,renderSamples:eligible?this.count:0,
   width:eligible&&this.current?this.current.width:null,height:eligible&&this.current?this.current.height:null,
   lastRenderAgeMs:age===null?null:Math.max(0,Math.round(age))};
  if(now-this.lastRecord>=5000){append(this.history,sample,HISTORY_LIMIT);this.lastRecord=now;this.resetBucket();}
  return {health:next,uptimeSeconds:sample.uptimeSeconds,lastRenderAgeMs:sample.lastRenderAgeMs,
   latest:eligible&&this.current?{...this.current}:null,historyCount:this.history.length,eventCount:this.events.length};
 }
 export(now=new Date().toISOString()){
  return {schemaVersion:1,engineVersion:'1.6',playerId:this.identity.id,identityPersistent:this.identity.persistent,
   sessionId:this.sessionId,exportedAt:now,history:this.history.slice(),events:this.events.slice(),hostHistory:this.hostHistory.slice()};
 }
}
// Reject malformed or incompatible host responses; do not turn missing fields into zero.
export function parseHost(input:unknown):HostMetrics {
 if(!input||typeof input!=='object')throw Error('Invalid host response');
 const h=input as Record<string,unknown>;
 if(h.schemaVersion!==1||typeof h.timestamp!=='string'||!Number.isFinite(Date.parse(h.timestamp)))throw Error('Unsupported host response');
 const num=(key:string,nullable=true)=>{const n=h[key];if(nullable&&n===null)return null;if(typeof n!=='number'||!Number.isFinite(n)||n<0)throw Error('Invalid host metric');return n;};
 const temp=h.temperatureC;
 if(temp!==null&&(typeof temp!=='number'||!Number.isFinite(temp)||temp< -50||temp>150))throw Error('Invalid temperature');
 const throttle=h.throttled;
 if(throttle!==null&&(typeof throttle!=='string'||!/^0x[0-9a-f]+$/i.test(throttle)))throw Error('Invalid throttle metric');
 const processes=num('chromiumProcesses',false)!,readable=num('chromiumPssReadable',false)!;
 if(!Number.isInteger(processes)||!Number.isInteger(readable)||readable>processes)throw Error('Invalid process count');
 return {schemaVersion:1,timestamp:h.timestamp,uptimeSeconds:num('uptimeSeconds'),load1m:num('load1m'),
 availableMemoryMiB:num('availableMemoryMiB'),swapUsedMiB:num('swapUsedMiB'),temperatureC:temp,
 throttled:throttle,chromiumProcesses:processes,chromiumRssMiB:num('chromiumRssMiB'),
 chromiumPssMiB:num('chromiumPssMiB'),chromiumPssReadable:readable};
}
