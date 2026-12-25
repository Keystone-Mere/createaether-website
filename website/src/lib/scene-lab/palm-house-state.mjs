// Pure scene state: no browser, network, or wall-clock dependency.
export const DURATION = 90;
export const KEYS = ['time','cloud','rain','snow','wind'];
const frames = [
 [0,0,0,0,0,15], [8,0,0,0,0,15],
 [22,15,85,100,0,35], [32,15,85,100,0,35],
 [45,55,15,0,0,10], [60,100,0,0,0,10],
 [70,100,25,0,0,10], [82,65,65,0,65,5],
 [90,0,0,0,0,15]
];
export const limit = (value, min=0, max=100) =>
 Math.min(max, Math.max(min, Number.isFinite(value) ? value : min));
export function showcaseState(seconds) {
 const t = ((Number.isFinite(seconds) ? seconds : 0) % DURATION + DURATION) % DURATION;
 let i=0;
 while(i<frames.length-2 && t>=frames[i+1][0]) i++;
 const a=frames[i], b=frames[i+1], x=(t-a[0])/(b[0]-a[0]), u=x*x*(3-2*x);
 return Object.fromEntries(KEYS.map((key,j)=>[key,Math.round(a[j+1]+(b[j+1]-a[j+1])*u)]));
}
export function particleBudget(state, quality='pi4') {
 const rain=Math.round(limit(state.rain)/100*(quality==='pi4'?220:380));
 const snow=Math.round(limit(state.snow)/100*(quality==='pi4'?65:110));
 // Independent controls, with deterministic bound even under simultaneous weather.
 return {rain,snow};
}
export function toneState(state) {
 const t=limit(state.time)/100, c=limit(state.cloud)/100, r=limit(state.rain)/100, s=limit(state.snow)/100;
 return {dark: Math.min(.65,.52*t+.14*Math.max(c,r,s)), warm:.13*Math.sin(Math.PI*t), cool:.11*t};
}
