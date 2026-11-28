import type { SignageConfig } from './SignageConfig.ts';
export const merseyPilotConfig: SignageConfig = {
 schemaVersion: 1, venueId: 'aether-pilot', deviceId: 'display-01', timezone: 'Europe/London', performanceProfile: 'pi4', defaultSceneId: 'mersey',
 scenes: [{id:'mersey',name:'Mersey Blue Hour',path:'/display/mersey/',defaultState:{wind:.47,current:-.29,roughness:.13,waveScale:.77,reflection:.84,shimmer:.55}}], schedule: []
};
