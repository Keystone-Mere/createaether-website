import type {EnvironmentalEffect} from './EnvironmentalEffect';
import {normaliseState,type EnvironmentalState} from './EnvironmentalState';
import type {HardwareProfile} from './HardwareProfiles';

export type RenderingSample = {
  fps:number; js:number; p95:number; width:number; height:number;
  elapsed:number; frames:number;
};

export class EnvironmentalRuntimeV132 {
  private ctx:CanvasRenderingContext2D;
  private raf=0; private last=0; private running=false;
  private observer:ResizeObserver; private state:EnvironmentalState;
  private frames=0; private cost=0; private since=0;
  private intervals:number[]=[]; private history:{time:number,fps:number}[]=[];
  private native=false;
  constructor(private canvas:HTMLCanvasElement,private effects:EnvironmentalEffect[],
    private profile:HardwareProfile,state:EnvironmentalState,
    private report:(s:string,sample?:RenderingSample)=>void){
    const ctx=canvas.getContext('2d');
    if(!ctx)throw Error('Canvas unavailable');
    this.ctx=ctx;this.state=normaliseState(state);
    this.observer=new ResizeObserver(()=>this.resize());
    this.observer.observe(canvas);this.resize();
  }
  setState(s:EnvironmentalState){this.state=normaliseState(s);}
  setProfile(p:HardwareProfile){this.profile=p;this.resize();this.resetMetrics();}
  setNativeResolution(native:boolean){this.native=native;this.resize();this.resetMetrics();}
  resetMetrics(){this.last=0;this.since=0;this.frames=0;this.cost=0;this.intervals=[];this.history=[];}
  private resize(){
    const r=this.canvas.getBoundingClientRect();
    const d=this.native
      ? Math.min(devicePixelRatio||1,3840/Math.max(1,r.width),2160/Math.max(1,r.height))
      : Math.min(devicePixelRatio||1,this.profile.width/Math.max(1,r.width),this.profile.height/Math.max(1,r.height));
    const w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d));
    if(w!==this.canvas.width||h!==this.canvas.height){
      this.canvas.width=w;this.canvas.height=h;this.resetMetrics();
    }
  }
  start(){if(this.running)return;this.running=true;this.resetMetrics();this.raf=requestAnimationFrame(this.tick);}
  private tick=(now:number)=>{
    if(!this.running)return;
    const interval=this.last?now-this.last:0;
    if(interval)this.intervals.push(interval);
    const dt=Math.min(.1,interval/1000);this.last=now;
    if(!this.since)this.since=now;
    const start=performance.now(),width=this.canvas.width,height=this.canvas.height;
    this.ctx.clearRect(0,0,width,height);
    try{
      for(const effect of this.effects){
        this.ctx.save();try{effect.render({ctx:this.ctx,width,height,dt,state:this.state,profile:this.profile});}
        finally{this.ctx.restore();}
      }
    }catch(e){this.stop();this.report(String(e));return;}
    if(interval){this.frames++;this.cost+=performance.now()-start;}
    const elapsed=now-this.since;
    if(elapsed>=1000&&this.frames){
      const fps=this.frames*1000/elapsed;
      this.history.push({time:now,fps});
      this.history=this.history.filter(v=>now-v.time<10000);
      const sorted=this.intervals.sort((a,b)=>a-b);
      const sample:RenderingSample={fps,js:this.cost/this.frames,p95:sorted[Math.ceil(sorted.length*.95)-1]||0,width,height,elapsed,frames:this.frames};
      this.intervals=[];this.frames=0;this.cost=0;this.since=now;
      this.report(`${fps.toFixed(1)} FPS | ${sample.js.toFixed(2)} ms JS/frame | ${width} x ${height}\nMin FPS (10s): ${Math.min(...this.history.map(v=>v.fps)).toFixed(1)} | P95 (1s): ${sample.p95.toFixed(2)} ms`,sample);
    }
    if(this.running)this.raf=requestAnimationFrame(this.tick);
  };
  stop(){this.running=false;cancelAnimationFrame(this.raf);}
  destroy(){this.stop();this.observer.disconnect();for(const effect of this.effects)effect.destroy();}
}
