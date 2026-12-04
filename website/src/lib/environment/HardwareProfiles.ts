export const profiles={economy:{width:640,height:360,mistResolution:120},pi4:{width:850,height:480,mistResolution:160},standard:{width:1280,height:720,mistResolution:200}} as const;
export type HardwareProfile=typeof profiles[keyof typeof profiles];
