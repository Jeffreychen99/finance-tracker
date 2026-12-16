import {readFinance} from './finance.mjs';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
export {gateway} from './gateway.mjs';
export const sources={'script-src':['https://cdn.plaid.com'],'frame-src':['https://cdn.plaid.com']};
export function transform(code){return code.replace('window.Finance={','Finance=window.Finance={');}
export function create(){
 const root=fileURLToPath(new URL('.',import.meta.url));
 return {
  status:{financeURL:process.env.FINANCE_URL||'http://127.0.0.1:8766'},
  async handle(req,res,url,send){
   if(req.method!=='GET')return false;
   if(url.pathname==='/finance.js'){
    const script=await readFile(new URL('public/finance.js',import.meta.url));
    res.writeHead(200,{'Content-Type':'text/javascript'});res.end(script);return true;
   }
   if(url.pathname!=='/api/finance')return false;
   const month=url.searchParams.get('month')||'';
   if(month&&!/^\d{4}-(0[1-9]|1[0-2])$/.test(month))send(400,{error:'Choose a valid month.'});
   else try{send(200,await readFinance(root,month));}
   catch{send(503,{error:'Finance data is unavailable. Check the tracker setup on your Mac, then retry.'});}
   return true;
  }
 };
}
