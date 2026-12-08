import type {EnvironmentalState} from './EnvironmentalState';
import {normaliseLighting} from './LightingEffect';

export const environmentPresets = {
  morning: {name:'Clear morning', state:{mist:.10,rain:0,wind:.10,lighting:'bright'}},
  afternoon: {name:'Peaceful afternoon', state:{mist:.05,rain:0,wind:.15,lighting:'neutral'}},
  coastal: {name:'Coastal mist', state:{mist:.65,rain:0,wind:.25,lighting:'overcast'}},
  rainfall: {name:'Gentle rainfall', state:{mist:.30,rain:.35,wind:.15,lighting:'overcast'}},
  evening: {name:'Autumn evening', state:{mist:.25,rain:0,wind:.10,lighting:'dusk'}},
  night: {name:'Still night', state:{mist:.15,rain:0,wind:.05,lighting:'night'}}
} as const satisfies Record<string,{name:string;state:EnvironmentalState}>;
export type PresetId=keyof typeof environmentPresets;
export const presetOrder=Object.keys(environmentPresets) as PresetId[];
export const TRANSITION_MS=8000;
export const CYCLE_STEP_MS=20000;

export function presetForHour(hour:number):PresetId {
  if(!Number.isFinite(hour)||hour<0||hour>=24)throw new RangeError('Hour must be in [0,24)');
  return hour<6?'night':hour<12?'morning':hour<18?'afternoon':hour<22?'evening':'night';
}
export function cyclePreset(elapsedMs:number):PresetId {
  if(!Number.isFinite(elapsedMs))throw new RangeError('Invalid elapsed time');
  return presetOrder[Math.floor(Math.max(0,elapsedMs)/CYCLE_STEP_MS)%presetOrder.length];
}
function clamp(value:number,min:number,max:number,fallback:number):number {
  return Number.isFinite(value)?Math.min(max,Math.max(min,value)):fallback;
}
function clean(state:EnvironmentalState):EnvironmentalState {
  return {mist:clamp(state.mist,0,1,0),rain:clamp(state.rain,0,1,0),
    wind:clamp(state.wind,-1,1,0),lighting:normaliseLighting(state.lighting)};
}

// Pure state transition driver: the host owns timing, rendering and scheduling.
// Numeric channels use elapsed-time smoothstep. Lighting is a discrete target
// applied once; LightingEffectV133 owns its existing CSS transition.
export class EnvironmentalStateControllerV14 {
  private current:EnvironmentalState;
  private transition?:{from:EnvironmentalState;to:EnvironmentalState;start:number;duration:number};
  constructor(initial:EnvironmentalState){this.current=clean(initial);}
  snapshot():EnvironmentalState{return {...this.current};}
  get transitioning(){return this.transition!==undefined;}
  setManual(state:EnvironmentalState):EnvironmentalState {
    this.transition=undefined;this.current=clean(state);return this.snapshot();
  }
  setTarget(state:EnvironmentalState,now:number,duration=TRANSITION_MS):EnvironmentalState {
    if(!Number.isFinite(now)||!Number.isFinite(duration)||duration<0)throw new RangeError('Invalid transition timing');
    const target=clean(state);
    if(duration===0||(target.mist===this.current.mist&&target.rain===this.current.rain&&target.wind===this.current.wind))return this.setManual(target);
    // Retarget from last displayed state, even when a tab has been suspended.
    this.transition={from:this.snapshot(),to:target,start:now,duration};
    this.current={...this.current,lighting:target.lighting};
    return this.snapshot();
  }
  tick(now:number):EnvironmentalState {
    if(!Number.isFinite(now))throw new RangeError('Invalid clock');
    const tr=this.transition;
    if(!tr)return this.snapshot();
    const t=Math.max(0,Math.min(1,(now-tr.start)/tr.duration));
    if(t===1){this.current=tr.to;this.transition=undefined;return this.snapshot();}
    const eased=t*t*(3-2*t);
    const mix=(a:number,b:number)=>a+(b-a)*eased;
    this.current={mist:mix(tr.from.mist,tr.to.mist),rain:mix(tr.from.rain,tr.to.rain),
      wind:mix(tr.from.wind,tr.to.wind),lighting:tr.to.lighting};
    return this.snapshot();
  }
  // Halt a transition at the last actually displayed state.
  hold():EnvironmentalState {this.transition=undefined;return this.snapshot();}
}
