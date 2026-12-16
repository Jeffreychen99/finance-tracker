import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('./static/tabs.js',import.meta.url),'utf8');
const functions=source.slice(source.indexOf(' function saveState(){'),source.indexOf(' function reveal(){'));
test('record scroll restores by stable key independently of reordered panes and field invalidation',()=>{
 const panes=[{dataset:{financeScroll:'stocks'},scrollTop:2300,scrollLeft:15},{dataset:{financeScroll:'accounts'},scrollTop:40,scrollLeft:0}];
 const c=vm.createContext({current:'/stocks/',scrollY:0,states:new Map(),resetFields:true,host:{querySelectorAll:selector=>selector==='[data-finance-scroll]'?panes:[]}});
 vm.runInContext(functions,c);c.saveState();const state=c.states.get('/stocks/');assert.equal(state.fields.length,0);
 panes.reverse();for(const node of panes){node.scrollTop=0;node.scrollLeft=0;}c.restoreLocalScroll(state);
 assert.equal(panes[1].scrollTop,2300);assert.equal(panes[1].scrollLeft,15);assert.equal(panes[0].scrollTop,40);
 assert.doesNotThrow(()=>c.restoreLocalScroll({}));
});
