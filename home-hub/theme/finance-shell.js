/* One Finance page shell. Page content fills slots; it never owns the outer grid. */
(()=>{
 if(window.HubFinanceShell)return;
 document.querySelectorAll('.finance-tabs>a:not(.hub-return)').forEach(link=>link.classList.add('hub-nav-tab'));
 function mount(host,{refreshSlot,refreshFeedback,content}={}){
  const existing=host.querySelector(':scope > .finance-body');if(existing&&!content)return existing;
  const source=content||host;
  const body=source.querySelector(':scope > .w,:scope > .wrap')||document.createElement('div');
  if(!body.parentElement)body.append(...source.childNodes);
  body.classList.add('finance-body');
  const header=host.querySelector(':scope > .finance-shell-header')||document.createElement('div');header.className='finance-shell-header';
  const toolbar=header.querySelector(':scope > .finance-toolbar')||document.createElement('div');toolbar.replaceChildren();toolbar.className='finance-toolbar';toolbar.setAttribute('role','group');toolbar.setAttribute('aria-label','Page controls');
  const scope=body.querySelector('#spending-tools,.finance-lookup-controls');
  if(scope){scope.classList.add('finance-scope-controls');toolbar.append(scope);}
  if(refreshSlot){
   // Find this page's form before attaching the persistent slot from the old page.
   const form=body.querySelector('.finance-refresh-form');
   refreshSlot.replaceChildren();refreshFeedback?.replaceChildren();
   if(form){const button=form.querySelector('button');if(button){button.classList.remove('hub-compact','hub-utility-tool');button.classList.add('hub-control');globalThis.HubControlLabels?.set(button,'Refresh');}refreshSlot.append(form);const status=form.querySelector('[role=status]');if(status&&refreshFeedback)refreshFeedback.append(status);}
   toolbar.append(refreshSlot);
  }
  if(toolbar.parentElement!==header)header.append(toolbar);host.classList.add('finance-shell');
  if(existing)existing.replaceWith(body);else host.replaceChildren(header,body);
  return body;
 }
 window.HubFinanceShell={mount};
})();
