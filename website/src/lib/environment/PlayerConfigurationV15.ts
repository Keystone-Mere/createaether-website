import type {EnvironmentalState} from './EnvironmentalState';
import type {PresetId} from './EnvironmentalStateControllerV14';

export type ControlMode='manual'|'cycle'|'schedule';
export type PlayerProfile='pi4'|'economy'|'standard';
export type DailySchedule={morning:number;afternoon:number;evening:number;night:number};
export type PlayerConfiguration={
  schemaVersion:1; environment:string; profile:PlayerProfile;
  mode:ControlMode; state:EnvironmentalState; schedule:DailySchedule;
};
export const STORAGE_KEY='aether.environmental-player.v1';
export const MAX_CONFIG_BYTES=65536;
export const defaultSchedule:Readonly<DailySchedule>=Object.freeze({morning:360,afternoon:720,evening:1080,night:1320});
export function defaultConfiguration():PlayerConfiguration {
  return {schemaVersion:1,environment:'ullswater',profile:'pi4',mode:'manual',
    state:{mist:.35,rain:0,wind:.20,lighting:'neutral'},schedule:{...defaultSchedule}};
}
function record(v:unknown):Record<string,unknown> {
  if(!v||typeof v!=='object'||Array.isArray(v))throw new Error('Expected a configuration object');
  return v as Record<string,unknown>;
}
function number(v:unknown,min:number,max:number,label:string):number {
  if(typeof v!=='number'||!Number.isFinite(v)||v<min||v>max)throw new Error('Invalid '+label);
  return v;
}
export function validateSchedule(input:unknown):DailySchedule {
  const s=record(input);
  const result={morning:number(s.morning,0,1439,'morning time'),afternoon:number(s.afternoon,0,1439,'afternoon time'),
    evening:number(s.evening,0,1439,'evening time'),night:number(s.night,0,1439,'night time')};
  const values=Object.values(result);
  if(values.some((v,i)=>!Number.isInteger(v)||(i>0&&v<=values[i-1])))throw new Error('Schedule times must be whole minutes in strictly ascending order');
  return result;
}
export function scheduledPreset(schedule:DailySchedule,minute:number):PresetId {
  if(!Number.isInteger(minute)||minute<0||minute>1439)throw new Error('Invalid local minute');
  return minute<schedule.morning?'night':minute<schedule.afternoon?'morning':minute<schedule.evening?'afternoon':minute<schedule.night?'evening':'night';
}
export function parseTime(value:string):number {
  if(!/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(value))throw new Error('Enter valid times (HH:MM)');
  return Number(value.slice(0,2))*60+Number(value.slice(3));
}
export function formatTime(minutes:number):string {
  return String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0');
}
export function validateConfiguration(input:unknown,knownEnvironments:readonly string[]):PlayerConfiguration {
  const c=record(input);
  if(c.schemaVersion!==1)throw new Error('Unsupported configuration schema version');
  if(typeof c.environment!=='string'||!knownEnvironments.includes(c.environment)||c.environment==='custom')throw new Error('Unknown or non-portable environment');
  if(c.profile!=='pi4'&&c.profile!=='economy'&&c.profile!=='standard')throw new Error('Invalid hardware profile');
  if(c.mode!=='manual'&&c.mode!=='cycle'&&c.mode!=='schedule')throw new Error('Invalid control mode');
  const s=record(c.state);
  if(s.lighting!=='neutral'&&s.lighting!=='bright'&&s.lighting!=='overcast'&&s.lighting!=='dusk'&&s.lighting!=='night')throw new Error('Invalid lighting');
  // Return only recognised fields: never apply arbitrary URLs, object keys or code.
  return {schemaVersion:1,environment:c.environment,profile:c.profile,mode:c.mode,
    state:{mist:number(s.mist,0,1,'mist'),rain:number(s.rain,0,1,'rain'),wind:number(s.wind,-1,1,'wind'),lighting:s.lighting},
    schedule:validateSchedule(c.schedule)};
}
export function parseConfiguration(text:string,knownEnvironments:readonly string[]):PlayerConfiguration {
  if(new TextEncoder().encode(text).length>MAX_CONFIG_BYTES)throw new Error('Configuration exceeds 64 KB');
  return validateConfiguration(JSON.parse(text),knownEnvironments);
}
type StateStorage=Pick<Storage,'getItem'|'setItem'>;
export function loadConfiguration(storage:()=>StateStorage,knownEnvironments:readonly string[]):{config:PlayerConfiguration;status:string;saved:boolean} {
  try {
    const raw=storage().getItem(STORAGE_KEY);
    if(raw===null)return {config:defaultConfiguration(),status:'No saved configuration. Using defaults.',saved:false};
    return {config:parseConfiguration(raw,knownEnvironments),status:'Saved configuration restored.',saved:true};
  }catch{return {config:defaultConfiguration(),status:'Saved configuration unavailable or invalid. Using safe defaults.',saved:false};}
}
export function saveConfiguration(storage:()=>StateStorage,config:PlayerConfiguration,knownEnvironments:readonly string[]):void {
  const validated=validateConfiguration(config,knownEnvironments);
  storage().setItem(STORAGE_KEY,JSON.stringify(validated));
}
