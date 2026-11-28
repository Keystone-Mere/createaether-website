import test from 'node:test';
import assert from 'node:assert/strict';
import {merseyPilotConfig} from './MerseyPilotConfig.ts';
import {parseSignageConfig} from './SignageConfigParser.ts';
import {signagePilotConfig} from './SignagePilotConfig.ts';
test('both pilots validate',()=>{assert.equal(parseSignageConfig(merseyPilotConfig).valid,true);assert.equal(parseSignageConfig(signagePilotConfig).valid,true)});
test('invalid Mersey ranges rejected',()=>{for(const [key,value] of Object.entries({wind:2,current:-2,roughness:-1,waveScale:0,reflection:2,shimmer:2})){const c=structuredClone(merseyPilotConfig);Object.assign(c.scenes[0].defaultState,{[key]:value});assert.equal(parseSignageConfig(c).valid,false)}});
