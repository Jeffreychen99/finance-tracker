(()=>{
 const resolve=({panel,id,label})=>{
  if(document.querySelector('#app-content'))return {kind:/connections|settings|budget|rules|backups/.test(location.pathname)||/settings|rules/.test(id)?'options':'event',section:'Finances',title:label||panel?.querySelector('h1')?.textContent||(location.pathname.startsWith('/investments')?'Portfolio':location.pathname==='/'?'Progress':'Accounts'),root:document.querySelector('#app-content'),panel};
 };
 window.HubSceneAdapter={resolve};
})();
