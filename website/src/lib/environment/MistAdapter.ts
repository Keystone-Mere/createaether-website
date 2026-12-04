import {AtmosphericMistEffect} from '../effects/AtmosphericMistEffect';
import type {EnvironmentalEffect,EffectFrame} from './EnvironmentalEffect';
export class MistAdapter implements EnvironmentalEffect {
 readonly id='mist';private effect:AtmosphericMistEffect|null=new AtmosphericMistEffect();
 render(f:EffectFrame){this.effect?.draw(f.ctx,f.width,f.height,f.dt,{density:f.state.mist,elevation:.25,wind:f.state.wind,speed:.35,turbulence:.45,dispersion:.30,depth:.45,resolution:f.profile.mistResolution});}
 destroy(){this.effect=null;}
}
