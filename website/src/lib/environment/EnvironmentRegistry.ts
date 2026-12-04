import { ullswater, type EnvironmentManifest } from './EnvironmentManifest';
export const environments: readonly EnvironmentManifest[] = [
  ullswater,
  {version:1,id:'thors-stone',name:"Thor's Stone",background:'/environments/thors-stone/background.jpg',defaults:{mist:.35,wind:.2}},
  {version:1,id:'hilbre-island',name:'Hilbre Island',background:'/environments/hilbre-island/background.jpg',defaults:{mist:.35,wind:.2}}
];
