import assert from 'node:assert/strict';
import {DURATION,KEYS,showcaseState,particleBudget,toneState,limit} from '../src/lib/scene-lab/palm-house-state.mjs';
assert.equal(DURATION,90);
assert.deepEqual(showcaseState(0),showcaseState(90));
assert.deepEqual(showcaseState(22),showcaseState(112));
assert.equal(showcaseState(22).rain,100);
assert.equal(showcaseState(60).time,100);
assert.equal(showcaseState(82).snow,65);
for(let t=-90;t<=180;t+=.1){
 const s=showcaseState(t);
 assert.deepEqual(Object.keys(s),KEYS);
 for(const value of Object.values(s))assert.ok(Number.isInteger(value)&&value>=0&&value<=100);
 const b=particleBudget(s);
 assert.ok(b.rain<=220&&b.snow<=65);
 const tones=toneState(s);
 for(const v of Object.values(tones))assert.ok(Number.isFinite(v)&&v>=0&&v<=.65);
}
assert.deepEqual(particleBudget({rain:200,snow:200}),{rain:220,snow:65});
assert.deepEqual(particleBudget({rain:100,snow:100},'high'),{rain:380,snow:110});
assert.deepEqual(particleBudget({rain:NaN,snow:-1}),{rain:0,snow:0});
assert.equal(limit(Infinity),0);
console.log('PASS: Palm House V1 state, loop continuity, tone bounds and particle budgets');
