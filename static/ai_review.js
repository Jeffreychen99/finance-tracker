(() => {

  const root=document.querySelector('.ai-review');if(!root)return;
  const form=root.querySelector('.ai-refresh'),button=form.querySelector('button'),status=root.querySelector('.ai-status');
  let watching=false;
  async function watch(){
    if(watching)return;watching=true;
    const deadline=Date.now()+240000;
    try{
      while(Date.now()<deadline){
        await new Promise(resolve=>Finance.page.timeout(resolve,2500));
        const response=await fetch('/ai-review/status');if(!response.ok)throw Error('Unable to check review status. Reload to check again.');
        const data=await response.json();
        if(!data.running){Finance.invalidate();Finance.reload();return;}
      }
      throw Error('Review is taking longer than expected. Reload to check its status.');
    }catch(e){status.textContent=e.message;button.disabled=false;button.textContent='Refresh AI review';watching=false;}
  }
  form.addEventListener('submit',async event=>{
    event.preventDefault();button.disabled=true;button.textContent='Reviewing…';status.textContent='Reviewing saved spending and investments…';
    try{const response=await fetch(form.action,{method:'POST',body:new FormData(form)});const data=await response.json();if(!response.ok)throw Error(data.error||'Could not start review.');watch();}
    catch(e){status.textContent=e.message;button.disabled=false;button.textContent='Refresh AI review';}
  });
  if(root.dataset.running==='true')watch();
})();
