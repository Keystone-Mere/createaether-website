export class RendererTelemetry {
  private baseline: {frames:number; ms:number} | null = null;
  private frames = 0;
  private elapsed = 0;
  private recovering = false;
  private sessionStart = performance.now();
  private data = {scene:'', currentFps:null as number|null, minFps:null as number|null, maxFps:null as number|null, samples:0, latencyMs:0, rendererUptimeMs:0, failures:0, heartbeatTimeouts:0, stalls:0, contextLosses:0, recoveryAttempts:0, successfulRecoveries:0, lastFailure:''};
  resetRenderer(scene:string) { this.baseline=null; this.data.scene=scene; this.data.currentFps=null; this.data.rendererUptimeMs=0; }
  failure(reason:string) { this.data.failures++; this.data.lastFailure=reason; this.recovering=true; if(reason==='Renderer heartbeat not acknowledged') this.data.heartbeatTimeouts++; if(reason==='Renderer animation stalled') this.data.stalls++; }
  contextLost() { this.data.contextLosses++; }
  attempt() { this.data.recoveryAttempts++; this.resetRenderer(this.data.scene); }
  sample(frames:number, ms:number, latency:number, uptime?:number) {
    this.data.latencyMs=latency;
    if(typeof uptime==='number' && Number.isFinite(uptime) && uptime>=0) this.data.rendererUptimeMs=uptime;
    const previous=this.baseline; this.baseline={frames,ms};
    if(!previous || ms<=previous.ms || frames<previous.frames) return;
    const delta=frames-previous.frames, duration=ms-previous.ms, fps=delta*1000/duration;
    this.frames+=delta; this.elapsed+=duration; this.data.samples++;
    this.data.currentFps=fps; this.data.minFps=Math.min(this.data.minFps??fps,fps); this.data.maxFps=Math.max(this.data.maxFps??fps,fps);
    if(this.recovering && delta>0) {this.recovering=false; this.data.successfulRecoveries++;}
  }
  snapshot() {return {...this.data, averageFps:this.elapsed?this.frames*1000/this.elapsed:null, playerUptimeMs:performance.now()-this.sessionStart};}
}
