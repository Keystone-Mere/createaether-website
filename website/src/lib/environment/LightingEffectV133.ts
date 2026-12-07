import {lightingPresets,normaliseLighting,type LightingPreset} from './LightingEffect';

export const lightingModes=['optimised','legacy','split-filter','filter-off'] as const;
export type LightingMode=typeof lightingModes[number];

// Background-only colour grading with approximate effect illumination.
// Keep the expensive scene-wide filter available solely as a comparison.
const effectOpacity:Record<LightingPreset,number> = {
  neutral:1, bright:1, overcast:.78, dusk:.58, night:.28
};

export class LightingEffectV133 {
  constructor(private scene:HTMLElement,private background:HTMLImageElement,
    private canvas:HTMLCanvasElement){}
  setPreset(value:unknown,mode:LightingMode,immediate=false){
    const preset=normaliseLighting(value);
    const filter=lightingPresets[preset];
    const elements=[this.scene,this.background,this.canvas];
    const transitions=elements.map(element=>element.style.transition);
    if(immediate)for(const element of elements)element.style.transition='none';

    // Neutral and bypass never create a filter layer, except the explicit V1.3.2 reference.
    this.scene.style.filter=mode==='legacy'?filter:'none';
    this.background.style.filter=(mode==='optimised'||mode==='split-filter')&&preset!=='neutral'?filter:'none';
    this.canvas.style.filter=mode==='split-filter'&&preset!=='neutral'?filter:'none';
    this.canvas.style.opacity=mode==='optimised'?String(effectOpacity[preset]):'1';

    if(immediate){
      void this.scene.offsetWidth;
      elements.forEach((element,index)=>element.style.transition=transitions[index]);
    }
  }
}
