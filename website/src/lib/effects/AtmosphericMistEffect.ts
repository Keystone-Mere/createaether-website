export class AtmosphericMistEffect {
 public metrics = {generation:0, composite:0, updates:0};
 private canvas = document.createElement('canvas');
 private ctx = this.canvas.getContext('2d')!;
 private pixels!: ImageData;
 private time=0; private drift=0; private elapsed=1;
 private hash(x:number,y:number){let n=Math.imul(x,374761393)+Math.imul(y,668265263)|0;n=Math.imul(n^(n>>>13),1274126177);return ((n^(n>>>16))>>>0)/4294967295;}
 private noise(x:number,y:number){const i=Math.floor(x),j=Math.floor(y);let u=x-i,v=y-j;u=u*u*(3-2*u);v=v*v*(3-2*v);const a=this.hash(i,j),b=this.hash(i+1,j),c=this.hash(i,j+1),d=this.hash(i+1,j+1);return (a+(b-a)*u)*(1-v)+(c+(d-c)*u)*v;}
 private smooth(a:number,b:number,x:number){const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);}
 draw(ctx:CanvasRenderingContext2D,w:number,h:number,dt:number,p:{density:number,elevation:number,wind:number,speed:number,turbulence:number,dispersion:number,depth:number,resolution:number},profile=false){
 if(profile){this.metrics.generation=0;this.metrics.composite=0;this.metrics.updates=0;}
 if(p.density<=0)return;
 this.time+=dt;this.drift+=dt*p.wind*p.speed*.15;this.elapsed+=dt;
 const rw=p.resolution,rh=Math.max(24,Math.round(rw*h/w));
 if(this.canvas.width!==rw||this.canvas.height!==rh||!this.pixels){this.canvas.width=rw;this.canvas.height=rh;this.pixels=this.ctx.createImageData(rw,rh);this.elapsed=1;}
 if(this.elapsed>=.05){const started=profile?performance.now():0;this.elapsed=0;const t=this.time;const data=this.pixels.data;
 for(let y=0;y<rh;y++)for(let x=0;x<rw;x++){
 const u=x/rw,v=y/rh;const a=u*5-this.drift,b=v*12;
 const warp=(this.noise(a*.7+t*.035,b*.6)-.5)*p.turbulence*2;
 const n=.58*this.noise(a+warp,b+t*.025)+.28*this.noise(a*2.1+warp,b*2.1-t*.04)+.14*this.noise(a*4.3,b*4.3+t*.06);
 const center=.57-p.elevation*.28;const spread=.10+p.depth*.19;
 const envelope=Math.exp(-Math.pow((v-center)/spread,2))* (1-this.smooth(.76,.91,v));
 const density=this.smooth(.18+p.dispersion*.30,.85,n)*envelope;
 const i=(y*rw+x)*4;data[i]=211;data[i+1]=222;data[i+2]=225;data[i+3]=Math.round(255*Math.min(.88,density*p.density));
 }this.ctx.putImageData(this.pixels,0,0);if(profile){this.metrics.generation=performance.now()-started;this.metrics.updates=1;}}
 const compositeStart=profile?performance.now():0;
 ctx.drawImage(this.canvas,0,0,w,h);
 if(profile)this.metrics.composite=performance.now()-compositeStart;
 }
}
