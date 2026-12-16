(() => {
 if(!window.Finance?.page)return;
 let dialog=null,trigger=null;
 Finance.page.cleanup(()=>dialog?.remove());
 Finance.page.listen(document,'click',async event=>{
  const button=event.target.closest('[data-explain]');if(!button)return;
  trigger=button;
  if(!dialog){dialog=document.createElement('dialog');dialog.className='number-dialog';dialog.setAttribute('aria-labelledby','number-title');
   const close=document.createElement('button');close.type='button';close.className='dialog-close';close.textContent='Close';close.onclick=()=>dialog.close();
   const body=document.createElement('div');body.className='number-body';dialog.append(close,body);document.body.append(dialog);
   dialog.addEventListener('close',()=>trigger?.focus());
   dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()}});
  }
  const body=dialog.querySelector('.number-body');body.textContent='Loading breakdown…';dialog.showModal();
  const query=new URLSearchParams({metric:button.dataset.explain,month:button.dataset.month||'',currency:button.dataset.currency||'USD',account:button.dataset.account||''});
  try{const response=await fetch('/number-details?'+query);if(!response.ok)throw Error();body.innerHTML=await response.text();
   const shown=Number(button.textContent.replace(/[^0-9.-]/g,'')),actual=Number(body.querySelector('[data-total]')?.dataset.total);
   if(Number.isFinite(shown)&&Number.isFinite(actual)&&Math.abs(shown-actual)>.011){const note=document.createElement('p');note.textContent='Saved data changed since this number was displayed. This breakdown shows the latest total; refresh the page to update the overview.';body.prepend(note)}}
  catch(e){if(e.name!=='AbortError')body.textContent='Could not load this breakdown. Close and try again.'}
 });
})();
