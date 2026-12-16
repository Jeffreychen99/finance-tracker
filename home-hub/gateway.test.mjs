import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {once} from 'node:events';
// Exercise transport with synthetic data; never invoke a live financial write.
const finance=http.createServer((req,res)=>{
 if(req.url==='/static/example.js'){res.setHeader('Content-Type','text/javascript');res.end('window.fixture=true;');return}
 res.setHeader('Content-Type','text/html');res.setHeader('Set-Cookie','fixture=1; Path=/; SameSite=Lax');res.end('<html><script src="/static/tabs.js"></script><script src="/static/example.js"></script><script>window.inlineFixture=true;</script></html>');
});finance.listen(0,'127.0.0.1');await once(finance,'listening');process.env.FINANCE_INTERNAL_PORT=String(finance.address().port);
const hub=http.createServer((req,res)=>{res.setHeader('Content-Type','text/html');res.end('<nav class=feature-menu>Home</nav>')});hub.listen(0,'127.0.0.1');await once(hub,'listening');process.env.HUB_API_PORT=String(hub.address().port);
const {mkdtemp,writeFile,rm}=await import('node:fs/promises');
const {tmpdir}=await import('node:os');
const {fileURLToPath}=await import('node:url');
const folder=await mkdtemp(tmpdir()+'/gateway-test-');
test.after(()=>rm(folder,{recursive:true,force:true}));
process.env.HUB_CONFIG=folder+'/views.json';
await writeFile(process.env.HUB_CONFIG, JSON.stringify({adapters:[fileURLToPath(new URL('.',import.meta.url))]}));
const {scripts}=await import('./gateway.mjs');const {server}=await import('../../home-hub/gateway.mjs');server.listen(0,'127.0.0.1');await once(server,'listening');const base='http://127.0.0.1:'+server.address().port;
test.after(()=>{server.closeAllConnections();server.close();finance.closeAllConnections();finance.close();hub.closeAllConnections();hub.close()});
test('private Finance pages prepare external lexical factories without weakening script CSP',async()=>{
 const page=await fetch(base+'/finances/investments/');assert.equal(page.status,200);assert.match(page.headers.get('Set-Cookie'),/Path=\/finances\//);const csp=page.headers.get('Content-Security-Policy');assert.ok(!csp.includes('unsafe-inline'));assert.ok(!csp.includes('unsafe-eval'));
 const id=page.headers.get('X-Hub-View');assert.match(id,/^[0-9a-f]{36}$/);const bundle=await fetch(base+'/finances/_bundle?id='+id);assert.equal(bundle.status,200);const code=await bundle.text();assert.match(code,/receivePage/);assert.match(code,/window.fixture=true/);assert.match(code,/window.inlineFixture=true/);assert.ok(!code.includes('/static/tabs.js'));assert.equal(bundle.headers.get('Cache-Control'),'no-store');
});
test('gateway rejects foreign hosts and cross-site Finance requests',async()=>{
 const foreign=await new Promise(resolve=>{http.get(base+'/finances/',{headers:{Host:'evil.example'}},res=>{res.resume();resolve(res.statusCode)})});assert.equal(foreign,403);
 assert.equal((await fetch(base+'/finances/',{headers:{Origin:'https://evil.example'}})).status,403);
 assert.equal((await fetch(base+'/finances/_bundle?id=missing',{headers:{'Sec-Fetch-Site':'cross-site'}})).status,403);
 assert.equal((await fetch(base+'/finances/_bundle?id=missing')).status,410);
});
test('legacy feature entrypoints deliver the retained Home shell',async()=>{
 for(const path of ['/finances/investments/']){const r=await fetch(base+path,{headers:{'Sec-Fetch-Dest':'document'}});assert.equal(r.status,200);assert.match(await r.text(),/feature-menu/)}
});
test('script extraction excludes duplicate shared runtimes and non-JavaScript data',()=>{
 const found=scripts('<script src="/static/tabs.js"></script><script src="/static/melee-background.js"></script><script type="application/json">{"a":1}</script><script>window.sample=1</script>');assert.equal(found.length,1);assert.equal(found[0].code,'window.sample=1');
});
