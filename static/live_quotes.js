(() => {

 let revision=null,busy=false,poll=null;
 const visible=()=>!document.hidden&&!window.frameElement?.hidden;
 function message(text){const node=document.getElementById('quote-status');if(node)node.textContent=text;}
 async function update(){
  const current=document.getElementById('overview');
  if(!current)return false;
  // Avoid interrupting account-name editing or a currency selection.
  if(document.activeElement.matches('input,select')&&document.activeElement.closest('#overview,#account-breakdown'))return false;
  const scope=current.querySelector('.value-scope');
  const open=new Map([...current.querySelectorAll('details[id]')].map(d=>[d.id,d.open]));
  const response=await fetch('/investments/quotes/view?'+new URLSearchParams({currency:document.querySelector('[name=currency]')?.value||'USD'}));
  if(!response.ok)throw Error();
  const doc=new DOMParser().parseFromString(await response.text(),'text/html'),next=doc.getElementById('overview');
  if(!next||!current.isConnected)return false;
  for(const d of next.querySelectorAll('details[id]'))if(open.has(d.id))d.open=open.get(d.id);
  for(const label of ['Mover ranking','Mover direction']){const selector='[aria-label="'+label+'"]',control=current.querySelector(selector);if(control)next.querySelector(selector).value=control.value;}
  const accounts=document.getElementById('account-breakdown'),newAccounts=doc.getElementById('account-breakdown');if(accounts&&newAccounts){
   // Keep the live tab panel itself. Its focus, visibility and ARIA belong to the router.
   accounts.replaceChildren(...newAccounts.childNodes);
  }
  const nextScope=next.querySelector('.value-scope');
  if(scope&&nextScope)nextScope.open=scope.open;
  current.replaceWith(next);return true;
 }
 async function watch(){
  clearTimeout(poll);
  try{
   const response=await fetch('/investments/quotes/status');if(!response.ok)throw Error();const state=await response.json();
   if(state.revision!==revision&&state.revision){if(await update())revision=state.revision;}
   message(state.running?'Updating prices…':state.error|| (state.failures?'Some prices unavailable · saved account values retained':(state.revision?'Prices checked '+new Date(state.revision).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'No price history yet')));
   if(state.running)poll=Finance.page.timeout(watch,1500);
  }catch(e){message('Price refresh unavailable · saved values retained');}
 }
 async function refresh(){if(!visible()||busy)return;busy=true;try{
  const form=new FormData();form.set('csrf',document.querySelector('[name=csrf]').value);
  const response=await fetch('/investments/quotes/refresh',{method:'POST',body:form});if(!response.ok)throw Error();await watch();
 }catch(e){message('Price refresh unavailable · saved values retained');}finally{busy=false;}}
 watch();Finance.page.interval(refresh,300000);
 Finance.page.listen(document,'visibilitychange',()=>{if(visible())watch();});
 Finance.page.listen(window,'message',e=>{if(e.origin===location.origin&&e.data==='finance-tab-visible')refresh();});
})();
