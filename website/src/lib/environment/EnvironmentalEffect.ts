import type {EnvironmentalState} from './EnvironmentalState';
import type {HardwareProfile} from './HardwareProfiles';
export interface EffectFrame {ctx:CanvasRenderingContext2D;width:number;height:number;dt:number;state:Readonly<EnvironmentalState>;profile:HardwareProfile}
export interface EnvironmentalEffect {readonly id:string;render(frame:EffectFrame):void;destroy():void}
