import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import path from 'node:path';
const run=promisify(execFile);
const pending=new Map();
export function readFinance(root,month='') {
 if(month&&!/^\d{4}-(0[1-9]|1[0-2])$/.test(month))throw new Error('Invalid month');
 if(!pending.has(month)) {
  const project=process.env.FINANCE_PROJECT||path.resolve(root,'..');
  const python=process.env.FINANCE_PYTHON||path.join(project,'.venv/bin/python');
  pending.set(month,run(python,[path.join(root,'finance-summary.py'),project,month],{timeout:15000,maxBuffer:1024*1024})
   .then(({stdout})=>JSON.parse(stdout)).finally(()=>pending.delete(month)));
 }
 return pending.get(month);
}
