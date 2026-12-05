export const lightingPresets = {
 bright: 'brightness(1.12) contrast(1.04) saturate(1.08) sepia(0.06)',
 neutral: 'brightness(1) contrast(1) saturate(1) sepia(0)',
 overcast: 'brightness(0.78) contrast(0.92) saturate(0.68) sepia(0)',
 dusk: 'brightness(0.58) contrast(1.03) saturate(0.82) sepia(0.28)',
 night: 'brightness(0.28) contrast(1.06) saturate(0.45) sepia(0)',
} as const;
export type LightingPreset = keyof typeof lightingPresets;
export function normaliseLighting(value: unknown): LightingPreset {
 return typeof value === 'string' && Object.prototype.hasOwnProperty.call(lightingPresets,value) ? value as LightingPreset : 'neutral';
}
export class LightingEffect {
 constructor(private scene: HTMLElement) {}
 setPreset(value: LightingPreset) {
  this.scene.style.filter = lightingPresets[normaliseLighting(value)];
 }
}
