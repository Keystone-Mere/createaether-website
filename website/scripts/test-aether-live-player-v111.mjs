import assert from 'node:assert/strict';
import fs from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
const stubs=`
const normaliseLighting=v=>['bright','neutral','overcast','dusk','night'].includes(v)?v:'neutral';
class EnvironmentalRuntimeV132 {
 constructor(canvas,effects,profile,state,report){activeProfile=profile;renderState=state;callback=report;}
 setState(s){renderState=s;} setProfile(p){activeProfile=p;} start(){running=true;} stop(){running=false;} destroy(){running=false;} resetMetrics(){}
}
class LightingEffectV133{setPreset(v,mode,immediate){lightingCalls.push([v,mode,immediate]);}}
class RainfallEffect{};class MistAdapter{};
const profiles={pi4:'pi4',economy:'economy',standard:'standard'};
const environments=[{id:'ullswater',background:'lake.jpg'},{id:'hilbre-island',background:'island.jpg'},{id:'thors-stone',background:'rocks.jpg'}];
`;
const source=p=>fs.readFileSync(p,'utf8').replace(/^import .*\n/gm,'').replace(/^export /gm,'');
const page=fs.readFileSync('website/src/pages/display/enterprise-v111/index.astro','utf8').split('<script>')[1].split('</script>')[0].replace(/^import .*\n/gm,'');
const js=stripTypeScriptTypes(stubs+source('website/src/lib/environment/EnvironmentalStateControllerV14.ts')+'\n'+source('website/src/lib/environment/PlayerConfigurationV15.ts')+'\n'+source('website/src/lib/environment/PlayerTelemetryV16.ts')+'\n'+page,{mode:'transform'});
const evaluate=new Function('document','window','location','performance','Image','fetch','setTimeout','clearTimeout','setInterval','clearInterval','innerWidth','innerHeight',`
 let renderState,activeProfile,running,callback,lightingCalls=[];
 ${js}
 return {read:()=>({config,configSource,active,renderState,activeProfile,running,lightingCalls,health,disk,host,accepted,rejected,pendingLive,liveStatus}),
 render:sample=>callback('60 FPS',sample), failRender:()=>callback('fault'), telemetry,pollLive,step};`);

const storage=new Map(),sample={fps:60,js:4.5,p95:16.8,elapsed:1000,frames:60,width:850,height:478};
const config={schemaVersion:1,environment:'hilbre-island',profile:'economy',mode:'manual',state:{mist:.8,rain:1,wind:.2,lighting:'overcast'},schedule:{morning:360,afternoon:720,evening:1080,night:1320}};
const revision=(n,c=config)=>({deviceId:'desktop-lab',revision:n,digest:String(n).repeat(64),config:c});
function boot({initial,remote=false}={}){
 const nodes=new Map(),listeners=new Map();let now=1000,posts=[],requests=0,file=initial,decodeFail=false;
 const node=q=>{if(!nodes.has(q))nodes.set(q,{hidden:true,style:{},textContent:'',src:'lake.jpg'});return nodes.get(q)};
 const document={querySelector:node,hidden:false,fullscreenElement:null,addEventListener:(key,fn)=>listeners.set(key,fn),removeEventListener(){}};
 const window={localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)},addEventListener(){},removeEventListener(){}};
 const fetch=async(url,options)=>{requests++;if(url.endsWith('live-config'))return file?{ok:true,text:async()=>JSON.stringify(file)}:{ok:false,status:503};
 posts.push(JSON.parse(options.body));return {ok:true,json:async()=>({accepted:true,host:null})};};
 class Image{async decode(){if(decodeFail&&this.src!=='lake.jpg')throw Error('asset');}}
 const location={protocol:remote?'https:':'http:',hostname:remote?'example.com':'127.0.0.1'};
 const u=evaluate(document,window,location,{now:()=>now},Image,fetch,()=>1,()=>{},()=>1,()=>{},1920,1080);
 return {...u,node,posts,requests:()=>requests,setFile:r=>{file=r;},failAsset:()=>{decodeFail=true;},tick:(ms)=>{now+=ms;u.step(now);},hide:()=>{document.hidden=true;},show:()=>{document.hidden=false;listeners.get('visibilitychange')();}};
}
const settle=()=>new Promise(r=>setTimeout(r,5));
function confirm(u){u.tick(10000);for(let i=0;i<3;i++){u.tick(1000);u.render(sample);}}
let u=boot({initial:revision(1)});await settle();
assert.equal(u.read().active,'hilbre-island');assert.ok(u.read().pendingLive);assert.equal(u.read().accepted,undefined);
confirm(u);assert.equal(u.read().accepted.revision,1);assert.equal(u.read().renderState.mist,.8);assert.equal(u.read().activeProfile,'economy');
assert.ok(u.telemetry.export().events.some(e=>e.kind==='config-rendered'));console.log('PASS 1: Apply and confirm after transition and healthy samples');
u.setFile(revision(1));await u.pollLive();assert.equal(u.read().pendingLive,undefined);console.log('PASS 2: No duplicate application');
u.setFile({...revision(2),deviceId:'wrong-device'});await u.pollLive();assert.equal(u.read().pendingLive,undefined);assert.equal(u.read().accepted.revision,1);console.log('PASS 3: Reject different device');
u.setFile(revision(2,{...config,environment:'thors-stone',profile:'pi4',state:{...config.state,mist:.2}}));await u.pollLive();
assert.equal(u.read().active,'thors-stone');u.failRender();assert.equal(u.read().active,'hilbre-island');assert.equal(u.read().accepted.revision,1);assert.equal(u.read().rejected.revision,2);assert.equal(u.read().running,true);
await u.pollLive();assert.equal(u.read().pendingLive,undefined);console.log('PASS 4: Renderer failure rollback, no retry loop');
u.setFile(revision(3,{...config,state:{...config.state,mist:.1}}));await u.pollLive();u.tick(10000);for(let i=0;i<4;i++){u.tick(1000);u.render({...sample,fps:30});}u.tick(20000);assert.equal(u.read().accepted.revision,1);assert.equal(u.read().rejected.revision,3);console.log('PASS 5: Slow renderer rolls back');
u.setFile(revision(4,{...config,environment:'thors-stone'}));u.failAsset();await u.pollLive();assert.equal(u.read().active,'hilbre-island');assert.equal(u.read().rejected.revision,4);console.log('PASS 6: Asset failure preserves scene');
u.setFile(undefined);await u.pollLive();assert.equal(u.read().accepted.revision,1);console.log('PASS 7: Offline retention');
u=boot({initial:revision(4,{...config,environment:'thors-stone'})});await settle();assert.equal(u.read().active,'hilbre-island');assert.equal(u.read().accepted.revision,1);assert.equal(u.read().pendingLive,undefined);console.log('PASS 8: Reload restores prior confirmed configuration');
u.setFile(revision(5));u.hide();await u.pollLive();assert.equal(u.read().pendingLive,undefined);u.show();await u.pollLive();assert.ok(u.read().pendingLive);u.hide();u.tick(40000);u.show();assert.ok(u.read().pendingLive);confirm(u);assert.equal(u.read().accepted.revision,5);console.log('PASS 9: Hidden page does not trigger false rollback');
u=boot({remote:true});await settle();assert.equal(u.requests(),0);console.log('PASS 10: No network calls from public origin');
