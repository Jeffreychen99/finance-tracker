import {fileURLToPath} from 'node:url';
// Finance is an independent local service, not a child of a visible workspace.
import {spawn} from 'node:child_process';
import {mkdir,open,stat,rename} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
export class FinanceService{
 constructor(port=8766,deps={}){
  this.port=port;this.pending=null;this.readyUntil=0;this.retryAfter=0;
  this.clock=deps.clock||Date.now;this.sleep=deps.sleep||(ms=>new Promise(r=>setTimeout(r,ms)));
  this.probe=deps.probe|| (async()=>{try{const r=await fetch('http://127.0.0.1:'+port+'/data-revision',{method:'HEAD',signal:AbortSignal.timeout(750)});await r.body?.cancel();return true;}catch{return false;}});
  this.launch=deps.launch||(()=>this.start());
 }
 invalidate(){this.readyUntil=0;}
 async start(){
  // The login agent restarts Finance. Wait for it instead of racing it for port 8766.
  if(process.env.FINANCE_MANAGED_BY_LAUNCHD==='1')return ()=>false;
  const project=process.env.FINANCE_PROJECT||fileURLToPath(new URL('..',import.meta.url));
  const directory=path.join(os.homedir(),'Library/Application Support/HomeHub');await mkdir(directory,{recursive:true,mode:0o700});
  const logPath=path.join(directory,'finance.log');
  try{if((await stat(logPath)).size>1024*1024)await rename(logPath,logPath+'.previous');}catch(error){if(error.code!=='ENOENT')throw error;}
  const log=await open(logPath,'a',0o600);
  try{
   const child=spawn(process.env.FINANCE_PYTHON||path.join(project,'.venv/bin/python'),['-m','flask','--app','dashboard','run','--host','127.0.0.1','--port',String(this.port)],{cwd:project,detached:true,stdio:['ignore',log.fd,log.fd]});
   let failed=false;child.once('error',()=>{failed=true;});child.once('exit',()=>{failed=true;});child.unref();return ()=>failed;
  }finally{await log.close();}
 }
 async ensure(){
  if(this.clock()<this.readyUntil)return;
  if(this.pending)return this.pending;
  this.pending=(async()=>{
   if(await this.probe()){this.readyUntil=this.clock()+2000;this.retryAfter=0;return;}
   if(this.clock()<this.retryAfter)throw Error('Finances is reconnecting. Please retry shortly.');
   this.retryAfter=this.clock()+10000;
   const failed=await this.launch();
   for(let attempt=0;attempt<40;attempt++){
    if(await this.probe()){this.readyUntil=this.clock()+2000;this.retryAfter=0;return;}
    if(failed?.())break;await this.sleep(200);
   }
   throw Error('Finances could not start. Please retry shortly.');
  })();
  try{return await this.pending;}finally{this.pending=null;}
 }
}
