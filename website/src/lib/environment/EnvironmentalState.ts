import {normaliseLighting,type LightingPreset} from './LightingEffect';
export interface EnvironmentalState { mist: number; wind: number; rain?: number; lighting?: LightingPreset }
export function normaliseState(s: EnvironmentalState): EnvironmentalState {
 const clamp=(v:number,min:number,max:number)=>Number.isFinite(v)?Math.max(min,Math.min(max,v)):0;
 return {mist:clamp(s.mist,0,1),wind:clamp(s.wind,-1,1),rain:clamp(s.rain ?? 0,0,1),lighting:normaliseLighting(s.lighting)};
}
