import test from 'node:test';
import assert from 'node:assert/strict';
import {readDisclosure,writeDisclosure} from './signalPreferences.js';
test('saved open and closed states remain independent',()=>{
 const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
 writeDisclosure('direct/M15/lstm',true,storage);
 writeDisclosure('direct/H1/lstm',false,storage);
 assert.equal(readDisclosure('direct/M15/lstm',false,storage),true);
 assert.equal(readDisclosure('direct/H1/lstm',true,storage),false);
 assert.equal(readDisclosure('direct/H4/lstm',false,storage),false);
});
test('blocked browser storage falls back safely',()=>{
 const storage={getItem(){throw Error('blocked')},setItem(){throw Error('blocked')}};
 assert.equal(readDisclosure('entry',true,storage),true);
 assert.doesNotThrow(()=>writeDisclosure('entry',false,storage));
});
