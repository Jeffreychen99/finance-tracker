(() => {
 const el=id=>document.getElementById(id);
 let generation=0;
 function row(name,value,detail){
  const r=document.createElement('div');r.className='finance-row';
  const label=document.createElement('div'),title=document.createElement('span');title.textContent=name;label.append(title);
  if(detail){const small=document.createElement('small');small.textContent=detail;label.append(small);}
  const amount=document.createElement('strong');amount.textContent=value;r.append(label,amount);return r;
 }
 async function refresh(){
  const id=++generation;el('finance-refresh').disabled=true;el('finance-status').textContent='Loading saved finances…';
  try{
   const response=await fetch('/api/finance?'+new URLSearchParams({month:el('finance-month').value}),{cache:'no-store'});
   if(!response.ok)throw Error('Finance data is unavailable. Check the tracker setup on your Mac, then retry.');
   const data=await response.json();if(id!==generation)return;
   const select=el('finance-month');select.replaceChildren();
   for(const month of [...new Set([data.month,...data.months])]){const option=document.createElement('option');option.value=month;option.textContent=new Date(month+'-02T12:00:00').toLocaleDateString(undefined,{month:'long',year:'numeric'});select.append(option);}
   select.value=data.month;select.disabled=false;
   el('finance-content').hidden=data.empty||data.mixedCurrencies;
   if(data.empty){el('finance-status').textContent='No posted transactions for this month.';return;}
   if(data.mixedCurrencies){el('finance-status').textContent='This month includes mixed or unknown currencies. Open the full tracker to review them; combined totals are hidden.';return;}
   const money=value=>new Intl.NumberFormat(undefined,{style:'currency',currency:data.currency}).format(value);
   for(const field of ['income','spending','net'])el('finance-'+field).textContent=money(data[field]);
   el('finance-net').classList.toggle('finance-negative',data.net<0);
   el('finance-categories').replaceChildren(...data.categories.map(c=>row(c.name,money(c.amount))));
   el('finance-recent').replaceChildren(...data.recent.map(t=>row(t.name,money(t.amount),t.date+' · '+t.category)));
   if(!data.recent.length)el('finance-recent').textContent='No expenses this month.';
   if(!data.categories.length)el('finance-categories').textContent='No spending this month.';
   el('finance-freshness').replaceChildren(...data.freshness.map(f=>row(f.name,f.status,f.fetched?'Last sync: '+f.fetched:'No successful sync recorded')));
   const stale=data.freshness.some(f=>f.status!=='Fetched recently');
   el('finance-status').textContent=stale?'Saved data · Some connections need an update.':'Saved data · '+data.currency;
   if(!data.freshness.length)el('finance-freshness').textContent='No connection sync dates available.';
  }catch(error){if(id===generation){el('finance-content').hidden=true;el('finance-status').textContent=error.message;}}
  finally{if(id===generation)el('finance-refresh').disabled=false;}
 }
 el('finance-refresh').onclick=refresh;el('finance-month').onchange=refresh;
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
 refresh();
})();
