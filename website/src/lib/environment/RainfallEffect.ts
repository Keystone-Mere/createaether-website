import type {EnvironmentalEffect,EffectFrame} from './EnvironmentalEffect';
type Drop={x:number;y:number;speed:number;length:number;opacity:number;threshold:number;depth:number};
export class RainfallEffect implements EnvironmentalEffect {
 readonly id='rain';
 private drops:Drop[]=Array.from({length:560},(_,i)=>{
  const near=i%8>=5;
  return {x:Math.random(),y:Math.random(),speed:(near?.66:.30)+Math.random()*(near?.34:.27),length:(near?.021:.010)+Math.random()*(near?.015:.010),opacity:(near?.23:.12)+Math.random()*.13,threshold:Math.random(),depth:near?1:0};
 });
 render({ctx,width:w,height:h,dt,state,profile}:EffectFrame){
  const level=state.rain??0;if(level<=0)return;
  const wind=state.wind;const budget=profile.width<=640?220:profile.width<=850?380:560;
  dt=Math.min(.05,dt);
  for(let i=0;i<budget;i++){
   const d=this.drops[i];d.y+=dt*d.speed;d.x+=dt*(.016+wind*.085)*d.speed;
   if(d.y>1.03){d.y=-d.length;d.x=Math.random();d.threshold=Math.random();}
   if(d.x>1.04)d.x=-.02;if(d.x<-.04)d.x=1.02;
   if(d.threshold>level)continue;
   ctx.beginPath();ctx.moveTo(d.x*w,d.y*h);ctx.lineTo((d.x+wind*d.length*.55)*w,(d.y+d.length)*h);
   ctx.strokeStyle=`rgba(219,238,250,${d.opacity*(.45+.55*level)})`;
   ctx.lineWidth=d.depth?Math.max(.8,w/950):Math.max(.55,w/1500);ctx.stroke();
  }
 }
 destroy(){this.drops.length=0;}
}
