import {FinanceService} from './finance-service.mjs';
import http from 'node:http';
import {randomBytes} from 'node:crypto';
const financePort=Number(process.env.FINANCE_INTERNAL_PORT||8766);
const financeService=new FinanceService(financePort);
const snapshots=new Map();let snapshotBytes=0;
function prune(){for(const [id,s]of snapshots)if(Date.now()-s.time>60000||snapshots.size>12||snapshotBytes>8*1024*1024){snapshots.delete(id);snapshotBytes-=Buffer.byteLength(s.html);}}
export function scripts(html){return [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)].filter(m=>!(/type=["'](?!text\/javascript)/i.test(m[1]))).map(m=>({src:m[1].match(/src=["']([^"']+)["']/i)?.[1]?.replaceAll('&amp;','&'),code:m[2]})).filter(s=>!s.src?.includes('/tabs.js')&&!s.src?.includes('melee-background.js'));}
async function bundle(snapshot,id,req){const rows=await Promise.all(scripts(snapshot.html).map(async s=>{if(!s.src)return s.code;const u=new URL(s.src,'http://127.0.0.1:'+financePort);if(u.hostname!=='127.0.0.1'||Number(u.port)!==financePort||!u.pathname.startsWith('/static/'))throw Error('Unsupported page script');const r=await fetch(u,{headers:{cookie:req.headers.cookie||''}});if(!r.ok)throw Error('Page code unavailable');return r.text();}));return 'window.HubFeatures.receivePage('+JSON.stringify(id)+',['+rows.map(code=>'function(document,window,fetch,location,history,Finance,setInterval,setTimeout,requestAnimationFrame,MutationObserver,ResizeObserver,IntersectionObserver){\n'+code+'\n}').join(',')+']);';}
export async function gateway({req,res,url,headers}){
 if(!url.pathname.startsWith('/finances/'))return false;
 if(url.pathname==='/finances/_bundle'){
  if(req.headers['sec-fetch-site']==='cross-site'||req.headers.origin&&new URL(req.headers.origin).host!==req.headers.host){res.writeHead(403);res.end();return;}
  prune();const id=url.searchParams.get('id'),snapshot=snapshots.get(id);if(!snapshot){res.writeHead(410);res.end('Page preparation expired');return;}
  const code=await bundle(snapshot,id,req);res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8','Cache-Control':'no-store'});res.end(code);return;
 }
 const finance=url.pathname.startsWith('/finances/');
 if(finance&&(req.headers['sec-fetch-site']==='cross-site'||req.headers.origin&&new URL(req.headers.origin).host!==req.headers.host)){res.writeHead(403);res.end();return;}
 if(finance)await financeService.ensure();
 const target=finance?url.pathname.slice('/finances'.length)+url.search:req.url;
 const requestHeaders={...req.headers};delete requestHeaders.connection;delete requestHeaders['accept-encoding'];
 if(finance){requestHeaders.host='127.0.0.1:'+financePort;delete requestHeaders['x-hub-token'];if(requestHeaders.origin)requestHeaders.origin='http://127.0.0.1:'+financePort;if(requestHeaders.referer)requestHeaders.referer='http://127.0.0.1:'+financePort+'/';}
 const upstream=http.request({host:'127.0.0.1',port:financePort,path:target,method:req.method,headers:requestHeaders},reply=>{
  const out=headers(reply);if(finance){out['cache-control']='no-store';if(out.location){const destination=new URL(out.location,'http://127.0.0.1:'+financePort);if(destination.hostname==='127.0.0.1'&&Number(destination.port)===financePort)out.location='/finances'+destination.pathname+destination.search+destination.hash;}if(out['set-cookie'])out['set-cookie']=out['set-cookie'].map(c=>c.replace(/Path=\//i,'Path=/finances/'));}
  if(finance&&String(reply.headers['content-type']).includes('text/html')){
   const chunks=[];let length=0;reply.on('data',c=>{length+=c.length;if(length>2*1024*1024){reply.destroy();res.destroy();return;}chunks.push(c)});reply.on('end',()=>{const html=Buffer.concat(chunks).toString(),id=randomBytes(18).toString('hex');snapshots.set(id,{html,time:Date.now()});snapshotBytes+=Buffer.byteLength(html);prune();out['x-hub-view']=id;res.writeHead(reply.statusCode,out);res.end(html);});
  }else{res.writeHead(reply.statusCode,out);reply.pipe(res);}
 });upstream.on('error',()=>{if(finance)financeService.invalidate();if(!res.headersSent){res.writeHead(502,{'Content-Type':'application/json'});res.end(JSON.stringify({error:'Feature service is unavailable. Your existing session is preserved.'}));}else res.destroy();});upstream.setTimeout(30000,()=>upstream.destroy());req.pipe(upstream);
 return true;
}
