export type LightingState = { darkness: number; warmth: number; zones: number[] };
export async function mountLighting(canvas: HTMLCanvasElement, baseUrl: string, count: number) {
 const load = async (name: string) => { const im = new Image(); im.src = `${baseUrl}/${name}`; await im.decode(); return im; };
 const [base, ...masks] = await Promise.all([load('base.webp'), ...Array.from({length:count}, (_,i)=>load(`zone-${i}.png`))]);
 const w = Math.min(2048, base.width), h = Math.round(w*base.height/base.width); canvas.width=w; canvas.height=h;
 const ctx=canvas.getContext('2d'); if(!ctx) throw new Error('Canvas unavailable');
 const layers=masks.map(mask=>{const c=document.createElement('canvas'); c.width=w;c.height=h;const g=c.getContext('2d')!;g.drawImage(base,0,0,w,h);g.globalCompositeOperation='destination-in'; // grayscale masks need alpha conversion at startup only
 const mc=document.createElement('canvas');mc.width=w;mc.height=h;const mg=mc.getContext('2d')!;mg.drawImage(mask,0,0,w,h);const d=mg.getImageData(0,0,w,h);for(let i=0;i<d.data.length;i+=4)d.data[i+3]=d.data[i];mg.putImageData(d,0,0);g.drawImage(mc,0,0);return c;});
 return (s:LightingState)=>{ctx.globalCompositeOperation='source-over';ctx.globalAlpha=1;ctx.filter=`brightness(${1-s.darkness*.65})`;ctx.drawImage(base,0,0,w,h);for(let i=0;i<layers.length;i++){ctx.globalAlpha=Math.min(1,Math.max(0,s.zones[i]));ctx.filter=`brightness(${1.0+s.zones[i]*.25}) sepia(${Math.max(0,s.warmth)*.35})`;ctx.drawImage(layers[i],0,0);}ctx.filter='none';ctx.globalAlpha=1;};
}
