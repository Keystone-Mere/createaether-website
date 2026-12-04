export interface ShimmerState { intensity:number; speed:number; wind:number; fine:number; broad:number; brightness:number; roughness:number; perspective:number; hz:number }
function canvas(w:number,h:number){const c=document.createElement('canvas');c.width=w;c.height=h;return c;}
function texture(seed:number, nx:number, ny:number){
 const w=512,h=256,c=canvas(w,h),ctx=c.getContext('2d')!,im=ctx.createImageData(w,h);
 const random=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
 const grid=Array.from({length:nx*ny},random);
 const smooth=(v:number)=>v*v*(3-2*v);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){
  const u=x/w*nx,v=y/h*ny,ix=Math.floor(u),iy=Math.floor(v),a=smooth(u-ix),b=smooth(v-iy);
  const at=(i:number,j:number)=>grid[(j%ny)*nx+i%nx];
  const n=(at(ix,iy)*(1-a)+at(ix+1,iy)*a)*(1-b)+(at(ix,iy+1)*(1-a)+at(ix+1,iy+1)*a)*b;
  const d=(y*w+x)*4,light=n>.5;im.data[d]=im.data[d+1]=im.data[d+2]=light?240:20;im.data[d+3]=Math.round(Math.min(1,Math.max(0,(Math.abs(n-.5)-.12)*2.6))*150);
 }
 ctx.putImageData(im,0,0);return c;
}
export class WaterShimmerEffect {
 private fine=texture(41,12,96);private broad=texture(97,7,48);
 private mask=canvas(1,1);private layer=canvas(1,1);private bounds=[0,0,1,1];private source:HTMLCanvasElement|null=null;
 private phaseA=0;private phaseB=0;private last=-Infinity;private time=0;
 setMask(img:HTMLImageElement){const c=canvas(img.naturalWidth,img.naturalHeight),ctx=c.getContext('2d')!;ctx.drawImage(img,0,0);const im=ctx.getImageData(0,0,c.width,c.height);let l=c.width,t=c.height,r=0,b=0;
 for(let y=0;y<c.height;y++)for(let x=0;x<c.width;x++){const i=(y*c.width+x)*4;const on=.2126*im.data[i]+.7152*im.data[i+1]+.0722*im.data[i+2]>180;im.data[i]=im.data[i+1]=im.data[i+2]=255;im.data[i+3]=on?255:0;if(on){l=Math.min(l,x);t=Math.min(t,y);r=Math.max(r,x+1);b=Math.max(b,y+1);}}
 if(r<=l||b<=t)throw new Error('Empty water mask');ctx.putImageData(im,0,0);this.source=c;this.bounds=[l/c.width,t/c.height,r/c.width,b/c.height];this.last=-Infinity;
 }
 resize(w:number,h:number){this.mask.width=this.layer.width=w;this.mask.height=this.layer.height=h;if(this.source)this.mask.getContext('2d')!.drawImage(this.source,0,0,w,h);this.last=-Infinity;}
 render(ctx:CanvasRenderingContext2D,now:number,s:ShimmerState,force=false){if(!this.source)return false;const w=ctx.canvas.width,h=ctx.canvas.height;if(this.layer.width!==w||this.layer.height!==h)this.resize(w,h);if(!force&&now-this.last<1000/s.hz-1)return false;
 const dt=Number.isFinite(this.last)?Math.min(.1,(now-this.last)/1000):0;this.last=now;this.time+=dt;this.phaseA+=dt*s.speed*s.wind*45;this.phaseB-=dt*s.speed*s.wind*19;
 const c=this.layer.getContext('2d')!;c.clearRect(0,0,w,h);ctx.clearRect(0,0,w,h);if(s.intensity===0)return true;
 const [l,t,r,b]=this.bounds;const x=Math.floor(l*w),y=Math.floor(t*h),rw=Math.ceil(r*w)-x,rh=Math.ceil(b*h)-y;
 const draw=(tex:HTMLCanvasElement,phase:number,strength:number,scale:number)=>{const pattern=c.createPattern(tex,'repeat');if(!pattern)return;const bands=8;for(let j=0;j<bands;j++){const y0=y+Math.floor(rh*j/bands),y1=y+Math.floor(rh*(j+1)/bands);const p=1-s.perspective*.75*(1-(j+.5)/bands);const sx=Math.max(.1,w/850*scale*p),sy=Math.max(.08,h/480*scale*p*(.65+s.roughness*.7));pattern.setTransform(new DOMMatrix([sx,0,0,sy,phase*sx,y]));c.fillStyle=pattern;c.globalAlpha=Math.min(1,s.intensity*strength*(.55+s.brightness*.8)*( .96+.04*Math.sin(this.time*.8+j*.3)));c.fillRect(x,y0,rw,y1-y0);}};
 draw(this.fine,this.phaseA,s.fine,1);draw(this.broad,this.phaseB,s.broad,1.7);c.globalAlpha=1;c.globalCompositeOperation='destination-in';c.drawImage(this.mask,0,0);c.globalCompositeOperation='source-over';ctx.drawImage(this.layer,0,0);return true;
 }
}
