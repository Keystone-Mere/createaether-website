import type {EnvironmentalEffect} from './EnvironmentalEffect';
import {normaliseState,type EnvironmentalState} from './EnvironmentalState';
import type {HardwareProfile} from './HardwareProfiles';
export class EnvironmentalRuntime {
 private ctx:CanvasRenderingContext2D;private raf=0;private last=0;private running=false;private observer:ResizeObserver;private state:EnvironmentalState;private frames=0;private cost=0;private since=0;
 constructor(private canvas:HTMLCanvasElement,private effects:EnvironmentalEffect[],private profile:HardwareProfile,state:EnvironmentalState,private report:(s:string)=>void){const ctx=canvas.getContext('2d');if(!ctx)throw Error('Canvas unavailable');this.ctx=ctx;this.state=normaliseState(state);this.observer=new ResizeObserver(()=>this.resize());this.observer.observe(canvas);this.resize();}
 setState(s:EnvironmentalState){this.state=normaliseState(s);}
 setProfile(p:HardwareProfile){this.profile=p;this.resize();}
 private resize(){const r=this.canvas.getBoundingClientRect();const d=Math.min(devicePixelRatio||1,this.profile.width/Math.max(1,r.width),this.profile.height/Math.max(1,r.height));this.canvas.width=Math.max(1,Math.round(r.width*d));this.canvas.height=Math.max(1,Math.round(r.height*d));}
 start(){if(this.running)return;this.running=true;this.last=0;this.since=0;this.frames=0;this.cost=0;this.raf=requestAnimationFrame(this.tick);}
 private tick=(now:number)=>{if(!this.running)return;const dt=this.last?Math.min(.1,(now-this.last)/1000):0;this.last=now;if(!this.since)this.since=now;const start=performance.now();const width=this.canvas.width,height=this.canvas.height;this.ctx.clearRect(0,0,width,height);try{for(const effect of this.effects){this.ctx.save();try{effect.render({ctx:this.ctx,width,height,dt,state:this.state,profile:this.profile});}finally{this.ctx.restore();}}}catch(e){this.stop();this.report(String(e));return;}this.frames++;this.cost+=performance.now()-start;if(now-this.since>=1000){this.report(`${(this.frames*1000/(now-this.since)).toFixed(1)} FPS | ${(this.cost/this.frames).toFixed(2)} ms JS/frame | ${width} x ${height}`);this.frames=0;this.cost=0;this.since=now;}this.raf=requestAnimationFrame(this.tick);};
 stop(){this.running=false;cancelAnimationFrame(this.raf);}
 destroy(){this.stop();this.observer.disconnect();for(const effect of this.effects)effect.destroy();}
}
