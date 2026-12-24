import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
// Mock-canvas smoke test; not a real browser or a performance benchmark.
let raf, strokes=0, ellipses=0, reflectionDraws=0;
const samples=[];const originalInfo=console.info;console.info=(v,...args)=>{if(typeof v==='string'&&v.startsWith('AETHER_DOCK_SAMPLE '))samples.push(JSON.parse(v.slice('AETHER_DOCK_SAMPLE '.length)));else originalInfo(v,...args);};
class Context {
  constructor(){this.poly=[];this.fills=0;}
  beginPath(){this.poly=[];} moveTo(x,y){this.poly.push([x,y]);} lineTo(x,y){this.poly.push([x,y]);} closePath(){} fill(){} clearRect(){} fillRect(){this.fills++;} drawImage(source){if(source?.width===64&&source?.height===128)reflectionDraws++;} rect(){} clip(){} save(){} restore(){} stroke(){strokes++;} ellipse(){ellipses++;} createRadialGradient(){return {addColorStop(){}};} createLinearGradient(){return {addColorStop(){}};}
  getImageData(_x,_y,w,h){const data=new Uint8ClampedArray(w*h*4);for(let y=0;y<h;y++)for(let x=0;x<w;x++){let inside=false;for(let i=0,j=this.poly.length-1;i<this.poly.length;j=i++){const [a,b]=this.poly[i],[c,d]=this.poly[j];if((b>y)!=(d>y)&&x<(c-a)*(y-b)/(d-b)+a)inside=!inside;}if(inside)data[(y*w+x)*4+3]=255;}return {data};}
}
class Element {constructor(value=''){this.value=value;this.style={};this.classList={add(){}};this.handlers={};this.width=960;this.height=544;this.complete=true;this.naturalWidth=1920;this.naturalHeight=1088;this.ctx=new Context();} addEventListener(k,fn){(this.handlers[k]??=[]).push(fn);} removeEventListener(k,fn){this.handlers[k]=(this.handlers[k]??[]).filter(f=>f!==fn);} fire(k){for(const f of [...(this.handlers[k]??[])])f();} appendChild(){} remove(){} getContext(){return this.ctx;} querySelector(){return img;} getBoundingClientRect(){return {width:1280,height:725};}}
const img=new Element(), nodes=new Map();
function get(key){if(!nodes.has(key))nodes.set(key,new Element(key.endsWith('rain')||key.endsWith('rainfall')||key.endsWith('lights')||key.endsWith('reflections')?'100':key.endsWith('wind')?'20':'0'));return nodes.get(key);}
globalThis.document={querySelector:get,createElement:()=>new Element(),body:new Element(),addEventListener(){}};
globalThis.window=globalThis;window.parent=window;window.addEventListener=()=>{};window.removeEventListener=()=>{};
globalThis.location={search:'?quality=pi4&debug=1&metrics=1',origin:'http://localhost'};
globalThis.devicePixelRatio=1;
globalThis.ResizeObserver=class{constructor(fn){this.fn=fn;}observe(){this.fn();}disconnect(){}};
globalThis.requestAnimationFrame=fn=>{raf=fn;return 1;};globalThis.cancelAnimationFrame=()=>{};
const component=readFileSync(new URL('../src/components/scene-lab/RoyalAlbertDock.astro',import.meta.url),'utf8');
const controller=readFileSync(new URL('../src/lib/scene-lab/ullswater-weather-controller.ts',import.meta.url),'utf8');
const source=component.split('<script>')[1].split('</script>')[0].replace(/^\s*import[^\n]+/,'');
const js=stripTypeScriptTypes(controller+'\n'+source,{mode:'transform'});
await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
assert.match(get('#albert-dock-status').textContent,/Water mask ready: [1-9][0-9]* eligible/);
assert.equal(get('#albert-dock-weather').width,847);
for(let i=1;i<=360;i++)raf(i*1000/60);
assert(strokes>1000);assert(ellipses>100);
console.log(get('#albert-dock-status').textContent, {strokes,ellipses,width:get('#albert-dock-weather').width,height:get('#albert-dock-weather').height});

// V1.2: static lighting layer should only redraw on changes, not every particle frame.
const tone=get('#albert-dock-tone');assert.equal(tone.width,847);assert.equal(tone.height,480);
assert(tone.ctx.fills>0);assert.equal(get('#albert-dock-lights-value').textContent,'0 active');assert.equal(reflectionDraws,0);const cached=tone.ctx.fills;raf(361*1000/60);assert.equal(tone.ctx.fills,cached);
get('#albert-dock-time').value='100';raf(362*1000/60);assert(tone.ctx.fills>cached);assert.equal(get('#albert-dock-time-value').textContent,'Night');assert.equal(get('#albert-dock-lights-value').textContent,'30 active');assert.equal(get('#albert-dock-reflections-value').textContent,'6 active');assert.equal(reflectionDraws,6);
get('#albert-dock-cloud').value='25';raf(363*1000/60);assert.equal(get('#albert-dock-cloud-value').textContent,'25%');
const beforeMask=tone.ctx.fills;get('#albert-dock-sky-check').checked=true;raf(364*1000/60);assert(tone.ctx.fills>beforeMask);
console.log('V1.2 tone cache, time-of-day, cloud and sky-mask controls passed');

// V1.3: lighting is deterministic and has an independent intensity override.
get('#albert-dock-lights').value='0';raf(365*1000/60);assert.equal(get('#albert-dock-lights-value').textContent,'0 active');assert.equal(get('#albert-dock-reflections-value').textContent,'0 active');
get('#albert-dock-lights').value='100';get('#albert-dock-time').value='50';raf(366*1000/60);const duskCount=parseInt(get('#albert-dock-lights-value').textContent,10);assert(duskCount>0&&duskCount<30);
const duskCache=tone.ctx.fills;raf(367*1000/60);assert.equal(tone.ctx.fills,duskCache);
const beforeLightMask=tone.ctx.fills;get('#albert-dock-light-check').checked=true;raf(368*1000/60);assert(tone.ctx.fills>beforeLightMask);
console.log('V1.3 lighting: daylight off, partial dusk, 30 night fixtures, independent override and cached map passed', {duskCount});

// V1.4: reflection draws are bounded, independent, and tied to light intensity.
get('#albert-dock-time').value='100';get('#albert-dock-lights').value='100';get('#albert-dock-reflections').value='100';const beforeReflections=reflectionDraws;raf(369*1000/60);assert.equal(reflectionDraws-beforeReflections,6);
get('#albert-dock-reflections').value='0';const beforeOff=reflectionDraws;raf(370*1000/60);assert.equal(reflectionDraws,beforeOff);assert.equal(get('#albert-dock-reflections-value').textContent,'0 active');assert.equal(get('#albert-dock-lights-value').textContent,'30 active');
get('#albert-dock-reflections').value='100';get('#albert-dock-lights').value='0';raf(371*1000/60);assert.equal(reflectionDraws,beforeOff);
get('#albert-dock-lights').value='100';get('#albert-dock-time').value='0';raf(372*1000/60);assert.equal(reflectionDraws,beforeOff);
console.log('V1.4 reflection groups: 6 maximum sprite blits, independent control, lights-off and daylight gates passed');

// V1.5: repeatable keyframes, cycle wrap, manual override and opt-in typed samples.
get('#albert-dock-sky-check').checked=false;get('#albert-dock-light-check').checked=false;
const show=get('#albert-dock-showcase-toggle');const weather=get('#albert-dock-weather-toggle');
show.fire('click');const start=10000;raf(start);
assert.equal(get('#albert-dock-rainfall').value,'0');assert.equal(get('#albert-dock-time').value,'0');assert.equal(get('#albert-dock-lights-value').textContent,'0 active');
raf(start+26000);assert.equal(get('#albert-dock-rainfall').value,'100');
raf(start+43000);assert.equal(get('#albert-dock-time').value,'48');assert.equal(get('#albert-dock-vapour').value,'45');
raf(start+62000);assert.equal(get('#albert-dock-time').value,'100');assert.equal(get('#albert-dock-rainfall').value,'0');assert.equal(get('#albert-dock-lights-value').textContent,'30 active');assert.equal(get('#albert-dock-reflections-value').textContent,'6 active');
raf(start+75000);assert.equal(get('#albert-dock-rainfall').value,'100');assert.equal(get('#albert-dock-time').value,'100');
raf(start+90000);assert.equal(get('#albert-dock-time').value,'0');assert.equal(get('#albert-dock-rainfall').value,'0');assert.equal(get('#albert-dock-reflections-value').textContent,'0 active');
get('#albert-dock-rainfall').value='42';get('#albert-dock-rainfall').fire('input');raf(start+91000);assert.equal(get('#albert-dock-rainfall').value,'42');assert.equal(show.textContent,'Start 90-second showcase');
show.fire('click');raf(start+92000);weather.fire('click');assert.equal(show.textContent,'Start 90-second showcase');assert.equal(weather.textContent,'Stop weather sequence');
assert(samples.length>1);assert(samples.every((s,i)=>s.schema===1&&s.sequence===i+1&&s.scene==='royal-albert-dock'&&Number.isFinite(s.fps)&&Number.isFinite(s.worstGapMs)));assert(samples.some(s=>s.showcase&&s.cycle===2&&s.phase===0));assert(samples.some(s=>s.showcase&&s.phase===75&&s.lights===30&&s.reflections===6));
console.info=originalInfo;
console.log('V1.5 showcase: day, rain, dusk, night, rainy night, cycle reset, manual interruption, weather exclusion and structured metrics passed');
