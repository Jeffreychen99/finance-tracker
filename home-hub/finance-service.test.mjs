import test from 'node:test';import assert from 'node:assert/strict';import {FinanceService} from './finance-service.mjs';
test('an existing listener is reused without a new process',async()=>{let launches=0;const s=new FinanceService(1,{probe:async()=>true,launch:()=>launches++});await s.ensure();await s.ensure();assert.equal(launches,0)});
test('simultaneous feature requests start one independent service and wait for readiness',async()=>{let live=false,launches=0;const s=new FinanceService(1,{probe:async()=>live,launch:async()=>{launches++;return()=>false},sleep:async()=>{live=true}});await Promise.all([s.ensure(),s.ensure(),s.ensure()]);assert.equal(launches,1)});
test('a failed launch has bounded retries and no process storm',async()=>{let launches=0,now=1;const s=new FinanceService(1,{clock:()=>now,probe:async()=>false,launch:async()=>{launches++;return()=>true},sleep:async()=>{}});await assert.rejects(s.ensure(),/could not start/);await assert.rejects(s.ensure(),/reconnecting/);assert.equal(launches,1);now+=11000;await assert.rejects(s.ensure(),/could not start/);assert.equal(launches,2)});
test('service loss after readiness can reconnect without touching an unrelated owner',async()=>{let live=true,launches=0;const s=new FinanceService(1,{probe:async()=>live,launch:async()=>{launches++;live=true;return()=>false}});await s.ensure();live=false;s.invalidate();await s.ensure();assert.equal(launches,1)});
test('managed Finance waits for the login agent to restore its listener',async t=>{
 const prior=process.env.FINANCE_MANAGED_BY_LAUNCHD;
 t.after(()=>{if(prior===undefined)delete process.env.FINANCE_MANAGED_BY_LAUNCHD;else process.env.FINANCE_MANAGED_BY_LAUNCHD=prior;});
 process.env.FINANCE_MANAGED_BY_LAUNCHD='1';
 let probes=0;
 const service=new FinanceService(8766,{probe:async()=>++probes===3,sleep:async()=>{}});
 await service.ensure();
 assert.equal(probes,3);
});
