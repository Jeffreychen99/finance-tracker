/* Shared Home Hub labels: preserve mounted control artwork and semantics. */
(()=>{
 if(globalThis.HubControlLabels)return;
 globalThis.HubControlLabels={set(control,value){
  if(!control)return;const text=String(value??'');
  const label=control.querySelector?.(':scope>.hub-control-label')||control;
  if(label.textContent!==text)label.textContent=text;
 }};
})();
/* End shared Home Hub labels */
/* One document, explicit page lifetimes, and revision-aware in-memory HTML. */
(() => {
 const tabs=[['/investments/','Investing'],['/','Spending'],['/connections/','Accounts']];
 const keyFor=path=>path.startsWith('/stocks/')?'/investments/':tabs.find(([p])=>p==='/'?path==='/':path.startsWith(p))?.[0];
 const nativeFetch=window.fetch.bind(window),cache=new Map(),states=new Map(),assets=new Map();
 let revision=null,current='',generation=0,scope=null,resetFields=false;
 const nav=document.querySelector('.app-tabs');if(!nav)return;
 // Normalize older cached shells: Stocks belongs inside Investing.
 for(const link of nav.querySelectorAll('a'))if(link.textContent.trim()==='Stocks')link.remove();
 document.querySelectorAll('body style,body link[rel=stylesheet]').forEach(node=>document.head.append(node));
 const host=document.createElement('div');host.id='app-content';
 const refreshSlot=document.createElement('div');refreshSlot.className='finance-refresh-slot';
 const refreshFeedback=document.createElement('div');refreshFeedback.className='finance-refresh-feedback';
 nav.classList.add('finance-tabs');
 const notice=document.createElement('p');notice.className='navigation-status';notice.setAttribute('role','status');
 // The initial response is a lightweight shell, not a second copy of the page.
 document.body.replaceChildren(nav,notice,refreshFeedback,host);
 function invalidate(){cache.clear();resetFields=true;for(const state of states.values())state.fields=[];}
 function acceptRevision(value){if(value&&revision&&value!==revision)invalidate();if(value)revision=value;}
 function lifetime(){
  const controller=new AbortController(),cleanups=[];
  return {signal:controller.signal,
   cleanup(fn){cleanups.push(fn)},
   listen(target,type,fn,options={}){target.addEventListener(type,fn,{...options,signal:controller.signal});},
   timeout(fn,ms){const id=setTimeout(fn,ms);cleanups.push(()=>clearTimeout(id));return id;},
   interval(fn,ms){const id=setInterval(fn,ms);cleanups.push(()=>clearInterval(id));return id;},
   async fetch(url,options={}){
    const response=await nativeFetch(url,{...options,signal:controller.signal});
    acceptRevision(response.headers.get('X-Data-Revision'));
    if(options.method&&options.method.toUpperCase()!=='GET'&&response.ok){invalidate();window.dispatchEvent(new CustomEvent('finance:data-changed'));}
    return response;
   },
   dispose(){controller.abort();cleanups.forEach(fn=>fn());}
  };
 }
 function saveState(){
  if(!current)return;
  if(states.size>12)states.delete(states.keys().next().value);
  states.set(current,{scroll:scrollY,panes:[...host.querySelectorAll('[data-finance-scroll]')].map(e=>({key:e.dataset.financeScroll,top:e.scrollTop,left:e.scrollLeft})),charts:[...host.querySelectorAll('.business-explorer')].map(e=>({selected:e.dataset.selected,pinned:e.dataset.pinned})),details:[...host.querySelectorAll('details')].map(d=>d.open),
   fields:(resetFields?[]:[...host.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(e=>!e.closest('.section-picker'))).map(e=>({value:e.value,checked:e.checked}))});
 }
 function restoreState(state){
  if(!state)return;
  host.querySelectorAll('.business-explorer').forEach((e,i)=>{const c=state.charts?.[i];if(c){e.dataset.selected=c.selected;e.dataset.pinned=c.pinned}});
  host.querySelectorAll('details').forEach((d,i)=>{if(i<state.details.length)d.open=state.details[i]});
  [...host.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(e=>!e.closest('.section-picker')).forEach((e,i)=>{const f=state.fields[i];if(f){e.value=f.value;e.checked=f.checked}});
 }
 function restoreLocalScroll(state){
  if(!state?.panes)return;
  for(const node of host.querySelectorAll('[data-finance-scroll]')){
   const saved=state.panes.find(p=>p.key===node.dataset.financeScroll);
   if(saved){node.scrollTop=saved.top;node.scrollLeft=saved.left;}
  }
 }
 function reveal(){
  let id;try{id=decodeURIComponent(location.hash.slice(1))}catch{return}
  const target=document.getElementById(id);if(!target)return;
  let section=target.closest('details');while(section){section.open=true;section=section.parentElement?.closest('details')}
  target.scrollIntoView({block:'start'});
 }
 function loadScript(url){
  if(!assets.has(url))assets.set(url,new Promise((resolve,reject)=>{
   const tag=document.createElement('script'),timer=setTimeout(()=>{tag.remove();assets.delete(url);reject(Error('Connection service took too long to load. Try again.'))},15000);
   tag.src=url;tag.onload=()=>{clearTimeout(timer);resolve()};tag.onerror=()=>{clearTimeout(timer);assets.delete(url);tag.remove();reject(Error('Could not load the connection service. Try again.'))};document.head.append(tag);
  }));
  return assets.get(url);
 }
 async function scriptCode(script){
  if(!script.src)return script.textContent;
  const url=new URL(script.src,location.origin);
  if(url.origin!==location.origin){await loadScript(url.href);return '';}
  if(!assets.has(url.href))assets.set(url.href,nativeFetch(url.href).then(r=>{if(!r.ok)throw Error('Unable to load interface code');return r.text()}));
  return assets.get(url.href);
 }
 async function mount(html,url,id,{push=false}={}){
  const doc=new DOMParser().parseFromString(html,'text/html');
  const scripts=[...doc.querySelectorAll('script')].filter(s=>!s.type||s.type==='text/javascript');
  const code=window.HubFeatureContext?window.HubFeatureContext.pageScripts(html):await Promise.all(scripts.filter(s=>!s.src.includes('/static/tabs.js')).map(scriptCode));
  if(id!==generation)return;
  // Load incoming CSS without applying it to the still-visible current page.
  const styles=[];
  try{
   await Promise.all([...doc.querySelectorAll('style,link[rel=stylesheet]')].filter(style=>!(style.href&&/\/(controls|navigation|ui)\.css/.test(style.href))).map(style=>{
    const node=style.cloneNode(true);node.dataset.pageStyle='';node.media='not all';styles.push(node);
    if(node.tagName!=='LINK'){document.head.append(node);return Promise.resolve();}
    return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>reject(Error('Page styling took too long to load. Try again.')),15000);
     node.onload=()=>{clearTimeout(timer);resolve()};node.onerror=()=>{clearTimeout(timer);reject(Error('Could not load page styling. Try again.'))};document.head.append(node);
    });
   }));
  }catch(error){styles.forEach(node=>node.remove());throw error;}
  if(id!==generation){styles.forEach(node=>node.remove());return;}
  doc.querySelectorAll('script,style,link[rel=stylesheet],.app-tabs').forEach(e=>e.remove());
  let committed=false;
  const commit=()=>{
  if(id!==generation)return;committed=true;
  saveState();scope?.dispose();scope=lifetime();Finance.page=scope;
  document.querySelectorAll('[data-page-style]').forEach(node=>{if(!styles.includes(node))node.remove();});
  for(const node of styles)node.media='all';
  if(push)history.pushState({},'',url.pathname+url.search+url.hash);
  host.classList.remove('screen-host','finance-screen-host','spending-shell');
  document.title=doc.title;
  window.HubFinanceShell.mount(host,{refreshSlot,refreshFeedback,content:doc.body});
  current=url.pathname+url.search;
  host.querySelectorAll('details details').forEach(d=>d.open=d.hasAttribute('data-default-open'));
  restoreState(states.get(current));resetFields=false;
  for(const source of code){
   if(typeof source==='function'){source(document,window,Finance.page.fetch,location,history,Finance,window.setInterval,window.setTimeout,window.requestAnimationFrame,window.MutationObserver,window.ResizeObserver,window.IntersectionObserver);continue;}
   if(!source.trim())continue;
   const tag=document.createElement('script');
   tag.textContent='(() => { const fetch=window.Finance.page.fetch;\n'+source+'\n})();';
   host.append(tag);tag.remove();
  }
  for(const link of nav.querySelectorAll('a:not(.hub-return)')){
   if(new URL(link.href,location.origin).pathname===keyFor(url.pathname))link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
  }
  setupFinanceScreens();
  requestAnimationFrame(()=>{if(id===generation)restoreLocalScroll(states.get(current));});
  notice.textContent='';host.removeAttribute('aria-busy');
  if(url.hash){reveal();window.dispatchEvent(new HashChangeEvent('hashchange'))}
  else scrollTo(0,states.get(current)?.scroll||0);
  window.HubScenes?.refresh();
  window.dispatchEvent(new CustomEvent('finance:page-ready'));
  };
  const changing=current&&current!==url.pathname+url.search;
  try{if(changing)await window.HubFamilyNavigation.swap(host,commit);else commit();}
  finally{if(!committed&&id!==generation)styles.forEach(node=>node.remove());}
 }
 async function open(path,{push=true,fresh=false,response=null}={}){
  const url=new URL(path,location.origin);if(url.origin!==location.origin){location.assign(url.href);return}
  const id=++generation;host.setAttribute('aria-busy','true');notice.dataset.state='loading';notice.textContent='Loading…';
  try{
   const key=url.pathname+url.search;
   let html;
   if(!fresh&&!response&&cache.has(key)){
    const stamp=await nativeFetch('/data-revision');
    const version=stamp.ok?(await stamp.json()).revision:null;
    if(id!==generation)return;
    acceptRevision(version);
    if(version)html=cache.get(key);
   }
   if(!html){
    const result=response||await nativeFetch(key);
    if(!result.ok)throw Error('Could not load this page. Please try again.');
    const version=result.headers.get('X-Data-Revision');
    if(id!==generation)return;
    acceptRevision(version);
    html=await result.text();
    if(id!==generation)return;
    if(version&&version===revision){
     cache.set(key,html);
     if(cache.size>12)cache.delete(cache.keys().next().value);
    }
   }
   await mount(html,url,id,{push});
  }catch(e){if(id===generation){notice.dataset.state='error';notice.textContent=e.message;host.removeAttribute('aria-busy');window.dispatchEvent(new CustomEvent('finance:page-error',{detail:e.message}))}}
 }
 window.Finance={page:null,open,invalidate,loadScript,reload(){invalidate();return open(location.href,{push:false,fresh:true})}};
 document.addEventListener('click',event=>{
  const a=event.target.closest('a');if(event.defaultPrevented||!a||event.button||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||a.target||a.hasAttribute('download'))return;
  const url=new URL(a.href,location.href);if(url.origin!==location.origin||!keyFor(url.pathname))return;
  if(url.pathname+url.search===current&&url.hash)return;
  event.preventDefault();open(url.href);
 });
 document.addEventListener('submit',async event=>{
  if(event.defaultPrevented)return;
  const form=event.target;if(form.target)return;
  const url=new URL(form.action||location.href,location.href);if(url.origin!==location.origin)return;
  event.preventDefault();
  const data=new FormData(form);if(event.submitter?.name)data.append(event.submitter.name,event.submitter.value);
  if(form.method.toLowerCase()==='get'){url.search=new URLSearchParams(data);if(form.id==='spending-month-form')url.hash=location.hash;return open(url.href)}
  const button=event.submitter;if(button)button.disabled=true;
  try{
   const result=await scope.fetch(url.href,{method:'POST',body:data});
   if(!result.ok)throw Error((await result.text()).slice(0,150)||'Save failed');
   if(result.headers.get('Content-Type')?.includes('text/html'))await open(result.url,{response:result,fresh:true});
   else await Finance.reload();
  }catch(e){if(e.name!=='AbortError')notice.textContent='Could not save. '+e.message;}
  finally{if(button)button.disabled=false}
 });
 window.addEventListener('popstate',()=>open(location.href,{push:false}));
 window.addEventListener('hashchange',reveal);
 open(location.href,{push:false});
const oldInvestmentSections={
 'account-breakdown':'exposures',news:'investment-insights',
 recommendations:'investment-insights','portfolio-tools':'investment-insights',helper:'investment-insights',
};
function createHubScreens(root,entries,{prefix='',initial=entries[0].id,navLabel='Sections',onSelect=()=>{},routing=true}={}){
 const nav=document.createElement('nav');nav.className='screen-nav';nav.setAttribute('aria-label',navLabel);
 const stack=document.createElement('div');stack.className='screen-stack';root.classList.add('screen-host');
 const panels=new Map(),buttons=new Map();let selected=null;
 for(const entry of entries){
  const panel=document.createElement('section');panel.className='app-screen';panel.id='screen-'+prefix.replaceAll('/','-')+entry.id;panel.setAttribute('aria-label',entry.label);panel.tabIndex=0;
  for(const node of entry.nodes.filter(Boolean))panel.append(node);
  const button=document.createElement('button');button.type='button';button.textContent=entry.label;button.setAttribute('aria-controls',panel.id);
  button.onclick=()=>select(entry.id,true);nav.append(button);stack.append(panel);panels.set(entry.id,panel);buttons.set(entry.id,button);
 }
 nav.hidden=entries.length<2;root.append(stack,nav);
 function current(){const hash=location.hash.slice(1);let id=hash.startsWith(prefix)?hash.slice(prefix.length).split('/')[0]:null;if(location.pathname==='/'){if(['section-0','section-1','monthly-progress','spending-guide'].includes(id))id='spending-overview';if(id==='section-4')id='spending-excluded';}if(location.pathname.startsWith('/investments/')&&Object.hasOwn(oldInvestmentSections,id))id=oldInvestmentSections[id];return id;}
 function select(id,push=false,settled=false){
  const destination=entries.find(entry=>entry.id===id)?.path;if(destination)return Finance.open(destination);
  if(!panels.has(id)||buttons.get(id)?.disabled)id=[...buttons].find(([,b])=>!b.disabled&&!b.hidden)?.[0]||initial;
  if(!settled&&selected!==null&&selected!==id&&window.HubTransitionSwap)return window.HubTransitionSwap(()=>select(id,push,true));
  selected=id;
  for(const [key,panel] of panels){panel.hidden=key!==id;buttons.get(key).setAttribute('aria-current',key===id?'page':'false');}
  if(push&&routing&&location.hash!=='#'+prefix+id)location.hash=prefix+id;
  onSelect(id);window.dispatchEvent(new Event('resize'));
 }
 const hash=()=>select(current());if(routing)window.addEventListener('hashchange',hash);
 select(current()||initial);
 return {select,panels,buttons,dispose(){window.removeEventListener('hashchange',hash)}};
}
function setupFinanceScreens(){
 const root=host.querySelector(':scope > .finance-body');
 const children=[...root.children].filter(e=>!e.matches('script,style,link'));
 const groups=[],lead=[];let active=null;
 for(const child of children){
  const title=child.matches('details')?child.querySelector(':scope > summary'):child.matches('section,.card')?child.querySelector('h2,h3'):null;
  if(title){
   const label=(title.childNodes[0]?.textContent||title.textContent).trim();
   const shortLabels={overview:'Portfolio',exposures:'Allocation','investment-insights':'Insights',helper:'Questions','spending-overview':'Overview','spending-excluded':'Excluded','spending-patterns':'Patterns',transactions:'Payments','account-review':'Fixes',backups:'Backups'};
   active={id:child.id||title.id||'section-'+groups.length,label:shortLabels[child.id||title.id]||({'Spending guide':'Categories','Excluded this month':'Excluded','Spending institutions':'Spending','Investment institutions':'Investing'}[label])||label||'Details',nodes:[child]};groups.push(active);
  }else if(active)active.nodes.push(child);else lead.push(child);
 }
 if(!groups.length){groups.push({id:'overview',label:'Overview',nodes:lead});}else groups[0].nodes.unshift(...lead);
 // Investing subjects share one section row, even when a subject has its own data route.
 const stockRoute=location.pathname.startsWith('/stocks/');
 if(stockRoute){
  const stock=groups.find(g=>g.id==='stock-lookup');
  groups.splice(0,groups.length,...[['overview','Portfolio'],['exposures','Allocation'],['investment-insights','Insights']].map(([id,label])=>({id,label,nodes:[],path:'/investments/#screen/'+id})),stock);
 }else if(location.pathname.startsWith('/investments/'))groups.push({id:'stock-lookup',label:'Stocks',nodes:[],path:'/stocks/'});
 const screens=createHubScreens(root,groups,{prefix:'screen/',initial:stockRoute?'stock-lookup':groups[0].id,navLabel:'Finance sections',onSelect(id){const p=root.querySelector('#screen-screen-'+id);p?.querySelectorAll(':scope > details').forEach(d=>d.open=true)}});
 root.classList.add('finance-screen-host');
 for(const panel of screens.panels.values())for(const region of panel.querySelectorAll(':scope > details')){region.classList.add('finance-panel');region.setAttribute('aria-label',panel.getAttribute('aria-label'));}
 // Separate long stacked subjects into focused views without discarding their state.
 const topicRoutes=[];
 function subjectTabs(container,labels){
  if(!container)return;const panels=[...container.children];if(panels.length!==labels.length)return;
  const tabs=document.createElement('div');tabs.className='finance-subtabs';tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Topics');
  const buttons=labels.map((label,i)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.className='hub-compact';b.id='topic-'+container.parentElement.id+'-'+i;b.setAttribute('role','tab');const panel=panels[i];panel.id ||= b.id+'-panel';panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',b.id);b.setAttribute('aria-controls',panel.id);b.addEventListener('click',()=>select(i));b.addEventListener('keydown',e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();const n=e.key==='Home'?0:e.key==='End'?buttons.length-1:(i+(e.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;select(n);buttons[n].focus();}});tabs.append(b);return b;});
  function select(index){panels.forEach((p,i)=>{p.hidden=i!==index;if(p.tagName==='DETAILS'&&i===index)p.open=true;buttons[i].setAttribute('aria-selected',String(i===index));buttons[i].tabIndex=i===index?0:-1;});window.dispatchEvent(new Event('resize'));}
  container.before(tabs);container.classList.add('finance-topic-panels');
  topicRoutes.push(target=>{
   const index=panels.findIndex(panel=>panel.contains(target));
   if(index>=0)select(index);
  });
  select(0);
 }
 subjectTabs(root.querySelector('#exposures>.exposure-grid'),['Business areas','Asset types','Regions','By account']);
 subjectTabs(root.querySelector('#investment-insights>.investment-insights-topics'),['News','Actions','Explore','Questions']);
 subjectTabs(root.querySelector('#news>div'),['Headlines','Earnings & events']);
 subjectTabs(root.querySelector('#transactions>div'),['Reimbursements','Edit transactions','Category rules','Income']);
 subjectTabs(root.querySelector('#portfolio-tools>div'),['Fund overlap','Holdings','Allocation examples','Performance','Follow-up']);

 const nav=root.querySelector(':scope > .screen-nav');
 const label=document.createElement('label');label.className='section-picker';label.textContent='View';
 const select=document.createElement('select');select.setAttribute('aria-label','Finance section');
 for(const g of groups){const o=document.createElement('option');o.value=g.id;o.textContent=g.label;select.append(o)}
 label.append(select);nav.prepend(label);
 const originalSelect=screens.select;
 const update=()=>{const visible=[...screens.panels].find(([,p])=>!p.hidden);if(visible)select.value=visible[0]};
 select.onchange=()=>{screens.select(select.value,true);update()};
 function deepLink(){
  let id;
  try{id=decodeURIComponent(location.hash.slice(1))}catch{return}
  const legacy=id.startsWith('screen/')&&location.pathname.startsWith('/investments/')
   &&Object.hasOwn(oldInvestmentSections,id.slice(7));
  const target=(!id.startsWith('screen/')||legacy)?document.getElementById(legacy?id.slice(7):id):null;
  if(target){
   const group=groups.find(g=>screens.panels.get(g.id).contains(target));
   if(group){
    if(!legacy)originalSelect(group.id);
    for(const route of topicRoutes)route(target);
    if(!legacy)reveal();
   }
  }
  update();
 }
 Finance.page.listen(window,'hashchange',deepLink);Finance.page.cleanup(()=>screens.dispose());deepLink();
}
})();
;

/* Shared Home Hub motion: source-backed geometry, clocks and camera response. */
(() => {
 const clamp=(value,min=-1,max=1)=>Math.max(min,Math.min(max,value));
 function axisAngle(input){const x=clamp(input);return Math.abs(x)<=.4?0:30*(x-Math.sign(x)*.4)/.6;}
 function loopFrame(frame,{start,end,loop}){if(frame<start)return start;if(loop==null)return Math.min(frame,end);return frame<end?frame:loop+(frame-end)%(end-loop);}
 function geometry(width,height){const w=width/height*100,c=w-50;return {w,c,outer:`M42 8H${c}A42 42 0 0 1 ${c} 92H24L5 64Z`,hole:`M46 17H${c}A33 33 0 0 1 ${c+4} 82.8V94H${c-1}V68C${c+23} 64 ${c+23} 32 ${c-2} 31V83H28L14 63Z`,counter:`M${c+4} 43V55C${c+12} 53 ${c+12} 45 ${c+4} 43Z`};}
 function keyValue(keys,time){let k=keys[0];for(const next of keys){if(next.time>time)break;k=next;}if(!k)return 0;if(k.kind==='Constant')return k.p0;const t=clamp(k.duration?(time-k.time)/k.duration:1,0,1);if(k.kind==='Linear')return k.p0+(k.p1-k.p0)*t;return (2*t*t*t-3*t*t+1)*k.p0+(t*t*t-2*t*t+t)*k.d0+(-2*t*t*t+3*t*t)*k.p1+(t*t*t-t*t)*k.d1;}
 const api={axisAngle,loopFrame,geometry,keyValue,camera:{pitch:0,yaw:0},target:{pitch:0,yaw:0}};
 api.ringTracks=[[{"kind":"Linear","time":0,"duration":59,"p0":0.149993896484375,"p1":0},{"kind":"Linear","time":59,"duration":59,"p0":0,"p1":0},{"kind":"Linear","time":118,"duration":1,"p0":0,"p1":0.249969482421875},{"kind":"Linear","time":119,"duration":50,"p0":0.249969482421875,"p1":0},{"kind":"Linear","time":169,"duration":49,"p0":0,"p1":0},{"kind":"Linear","time":218,"duration":1,"p0":0,"p1":0.25},{"kind":"Linear","time":219,"duration":50,"p0":0.25,"p1":0},{"kind":"Constant","time":269,"p0":0}],[{"kind":"Linear","time":0,"duration":29,"p0":0.029998779296875,"p1":0},{"kind":"Constant","time":29,"p0":0},{"kind":"Linear","time":60,"duration":50,"p0":0.20831298828125,"p1":0},{"kind":"Linear","time":110,"duration":39,"p0":0,"p1":0},{"kind":"Linear","time":149,"duration":1,"p0":0,"p1":0.249969482421875},{"kind":"Linear","time":150,"duration":60,"p0":0.249969482421875,"p1":0},{"kind":"Linear","time":210,"duration":39,"p0":0,"p1":0},{"kind":"Linear","time":249,"duration":1,"p0":0,"p1":0.249969482421875},{"kind":"Linear","time":250,"duration":60,"p0":0.249969482421875,"p1":0},{"kind":"Constant","time":310,"p0":0}],[{"kind":"Linear","time":0,"duration":59,"p0":0.149993896484375,"p1":0},{"kind":"Constant","time":59,"p0":0},{"kind":"Linear","time":70,"duration":10,"p0":0.041656494140625,"p1":0},{"kind":"Linear","time":80,"duration":40,"p0":0,"p1":0},{"kind":"Linear","time":120,"duration":0,"p0":0,"p1":0.249969482421875},{"kind":"Linear","time":120,"duration":60,"p0":0.249969482421875,"p1":0},{"kind":"Linear","time":180,"duration":38,"p0":0,"p1":0},{"kind":"Linear","time":218,"duration":2,"p0":0,"p1":0.249969482421875},{"kind":"Linear","time":220,"duration":60,"p0":0.249969482421875,"p1":0},{"kind":"Constant","time":280,"p0":0}]];
 globalThis.HubMelee=api;
 if(typeof document==='undefined')return;
 const base=document.currentScript?.src||location.href;api.ringURL=new URL('melee-assets/ring.png',base).href;
 api.rings=(center,groupClass,waveClass)=>`<g class="${groupClass}" transform="translate(${center} 50)">${[0,1,2].map(i=>`<image class="${waveClass}" data-ring="${i}" x="-36" y="-36" width="72" height="72" href="${api.ringURL}"/>`).join('')}</g>`;
 api.setPointer=(x,y)=>{api.target.yaw=axisAngle(x?Math.sign(x)*(.4+.6*Math.abs(clamp(x))):0);api.target.pitch=axisAngle(y?Math.sign(y)*(.4+.6*Math.abs(clamp(y))):0);};
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');let last=performance.now(),cameraFrame=0;
 const pointer=api.setPointer;api.setPointer=(x,y)=>{pointer(x,y);wakeCamera();};
 let previousStage=null,previousTransform='';
 function wakeCamera(){if(!cameraFrame&&!document.hidden){last=performance.now();cameraFrame=requestAnimationFrame(cameraStep);}}
 function cameraStep(now){cameraFrame=0;const dt=Math.min(Math.max((now-last)/1000,.001),.1);last=now;
  for(const axis of ['pitch','yaw']){const target=reduced.matches?0:api.target[axis];api.camera[axis]+=(target-api.camera[axis])*(1-Math.exp(-dt*12));if(Math.abs(api.camera[axis]-target)<.001)api.camera[axis]=target;}
  const stage=window.HubFeatures?.scene()?.root||(document.body.dataset.activeView==='codex'?document.querySelector('#chat'):null)||document.querySelector('#app-content')||document.querySelector('main');
  if(stage){if(!stage.classList.contains('melee-camera-stage'))stage.classList.add('melee-camera-stage');
   let transform='none';
   if(!reduced.matches&&(api.camera.pitch||api.camera.yaw)){const p=api.camera.pitch*Math.PI/180,y=api.camera.yaw*Math.PI/180,cp=Math.cos(p),sp=Math.sin(p),cy=Math.cos(y),sy=Math.sin(y);const matrix=[cy,sy*sp,sy*cp,0,0,cp,-sp,0,-sy,cy*sp,cy*cp,0,0,0,0,1];const distance=stage.clientHeight/(2*Math.tan(41.53899765*Math.PI/360));transform=`perspective(${distance}px) matrix3d(${matrix.join(',')})`;}
   if(stage!==previousStage||transform!==previousTransform){stage.style.setProperty('--menu-camera',transform);previousStage=stage;previousTransform=transform;}
  }
  if(!document.hidden&&['pitch','yaw'].some(axis=>api.camera[axis]!== (reduced.matches?0:api.target[axis])))cameraFrame=requestAnimationFrame(cameraStep);
 }
 window.addEventListener('resize',wakeCamera);window.addEventListener('hashchange',wakeCamera);document.addEventListener('visibilitychange',wakeCamera);reduced.addEventListener('change',wakeCamera);
 wakeCamera();document.body.classList.add('melee-motion-ready');
 const selected=e=>e.matches('.is-selected,[aria-current=page],[aria-current=true],[aria-selected=true],[aria-pressed=true]');
 const motionRoots=new Set([document]);
 api.watchRoot=root=>{motionRoots.add(root);const observer=new MutationObserver(()=>watch());observer.observe(root,{subtree:true,childList:true,attributes:true,attributeFilter:['class','aria-current','aria-selected','aria-pressed']});watch();return ()=>{observer.disconnect();motionRoots.delete(root);for(const a of timelines)if(a.effect?.target?.getRootNode()===root){a.cancel();timelines.delete(a)}}};api.refreshMotion=()=>watch();
 const ringAnimations=new WeakMap(),known=new WeakMap(),epoch=performance.now(),timelines=new Set();
 reduced.addEventListener('change',()=>{for(const a of timelines){if(!a.effect?.target?.isConnected){a.cancel();timelines.delete(a);}else if(reduced.matches)a.pause();else a.play();}});
 function watch(){for(const a of timelines)if(!a.effect?.target?.isConnected){a.cancel();timelines.delete(a);}
 [...motionRoots].flatMap(root=>[...root.querySelectorAll('.feature-card,.hub-control')]).forEach(control=>{
  const was=known.get(control),is=selected(control)&&control.getClientRects().length>0;if(was===undefined||was!==is){known.set(control,is);control.dataset.motionState=is?'selected':'idle';
   if(is&&was===false&&!reduced.matches){const rim=control.querySelector('.continuous-rim,.hc-rim');rim?.animate([{opacity:.65},{opacity:1}],{duration:10/60*1000,easing:'linear'});}
  }
  control.querySelectorAll('[data-ring]').forEach(ring=>{
   if(!is){const old=ringAnimations.get(ring);if(old){old.cancel();timelines.delete(old);ringAnimations.delete(ring);delete ring.dataset.motionBound;}return;}
   if(ring.dataset.motionBound)return;ring.dataset.motionBound='true';const keys=api.ringTracks[Number(ring.dataset.ring)];
   const frames=Array.from({length:201},(_,i)=>{const scale=keyValue(keys,50+i)/.25*2.15;return {offset:i/200,transform:`scale(${Math.max(0,scale)})`,opacity:scale>.005?1:0};});
   const animation=ring.animate(frames,{duration:200/60*1000,iterations:Infinity,easing:'linear'});animation.currentTime=performance.now()-epoch;timelines.add(animation);ringAnimations.set(ring,animation);if(reduced.matches)animation.pause();
  });
 });}
 let pending=false;new MutationObserver(records=>{if(records.every(r=>r.type==='attributes'&&r.attributeName==='data-motion-state'))return;if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;watch();})}}).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['class','aria-current','aria-selected','aria-pressed']});
 // A panel transition has an explicit exit, entrance, then idle phase.
 const panel=document.querySelector('.menu-preview'),pane=panel?.querySelector('.preview-pane');let transition=0;
 if(panel&&pane){new MutationObserver(()=>{const ticket=++transition;pane.getAnimations().forEach(a=>a.cancel());panel.dataset.motionState='exit';if(reduced.matches){panel.dataset.motionState='idle';return;}
  const exit=pane.animate([{opacity:1},{opacity:0}],{duration:5/60*1000,fill:'forwards'});
  exit.finished.then(()=>{if(ticket!==transition)return;panel.dataset.motionState='enter';exit.cancel();const enter=pane.animate([{opacity:0,translate:'12px 0'},{opacity:1,translate:'0 0'}],{duration:50/60*1000,easing:'cubic-bezier(.18,.8,.25,1)',fill:'both'});enter.finished.then(()=>{if(ticket===transition){panel.dataset.motionState='idle';enter.cancel();}}).catch(()=>{});}).catch(()=>{});
 }).observe(panel,{attributes:true,attributeFilter:['data-feature']});}
 watch();
})();

/* Shared Home Hub menu drag: pointer input, including mobile implicit capture. */
(() => {
 if(window.hubMenuDragInstalled)return;window.hubMenuDragInstalled=true;
 const capture=document.body;
 let drag=null,suppressClick=false;
 const home=()=>capture.dataset.activeView==='home';
 const clamp=value=>Math.max(-1,Math.min(1,value));
 const move=(x,y)=>HubMelee.setPointer(clamp(x),clamp(y));
 function reset(){
  const previous=drag;drag=null;
  capture.classList.remove('menu-dragging');move(0,0);
  if(previous&&capture.hasPointerCapture(previous.id))capture.releasePointerCapture(previous.id);
 }
 document.addEventListener('pointerdown',event=>{
  if(drag||event.isPrimary===false||
     (event.pointerType!=='touch'&&event.button!==0)||
     (event.composedPath?.()[0]||event.target).closest?.('input,textarea,select,button,summary,[contenteditable=true],[role=button],[role=slider],.portfolio-chart,.business-explorer,audio,video'))return;
  suppressClick=false;drag={id:event.pointerId,x:event.clientX,y:event.clientY,moved:false};
 });
 document.addEventListener('pointermove',event=>{
  if(!drag||drag.id!==event.pointerId)return;
  const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)<7)return;
  // Feature pages reserve vertical touch gestures for their lists and forms.
  if(!drag.moved&&!home()&&event.pointerType==='touch'&&Math.abs(dy)>Math.abs(dx)){reset();return;}
  drag.moved=true;capture.classList.add('menu-dragging');
  // A touch starts with implicit capture on its original target. Transferring it
  // emits lostpointercapture there; only loss from our owner cancels the drag.
  if(!capture.hasPointerCapture(event.pointerId))capture.setPointerCapture(event.pointerId);
  if(event.pointerType==='touch'&&event.cancelable)event.preventDefault();
  move(dx/Math.min(230,innerWidth*.5),dy/Math.min(200,innerHeight*.35));
 },{passive:false});
 document.addEventListener('pointerup',event=>{
  if(!drag||drag.id!==event.pointerId)return;
  suppressClick=drag.moved;reset();
 });
 document.addEventListener('pointercancel',event=>{if(drag?.id===event.pointerId)reset();});
 document.addEventListener('lostpointercapture',event=>{
  if(event.target===capture&&drag?.id===event.pointerId)reset();
 });
 document.addEventListener('click',event=>{
  if(suppressClick&&event.detail!==0){event.preventDefault();event.stopImmediatePropagation();suppressClick=false;}
 },true);
 document.addEventListener('dragstart',event=>{if(drag)event.preventDefault();});
 window.addEventListener('blur',reset);window.addEventListener('hashchange',reset);
})();

/* Sibling pages retain their shell; only the changed content is transitioned. */
(()=>{
 if(window.HubFamilyNavigation)return;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');let active=null,animation=null,epoch=0;
 function swap(root,update){
  const ticket=++epoch;active?.skipTransition();animation?.cancel();
  const commit=()=>{if(ticket===epoch)return update();};
  if(reduced.matches){commit();return Promise.resolve();}
  if(document.startViewTransition){
   const transition=document.startViewTransition(commit);active=transition;
   transition.finished.catch(()=>{}).finally(()=>{if(active===transition)active=null;});
   return transition.updateCallbackDone;
  }
  commit();const body=root.querySelector(':scope > .finance-body');
  if(body?.animate){animation=body.animate([{opacity:.72},{opacity:1}],{duration:120,easing:'ease-out'});animation.finished.catch(()=>{});}
  return Promise.resolve();
 }
 reduced.addEventListener('change',()=>{if(reduced.matches){active?.skipTransition();animation?.cancel();}});
 window.HubFamilyNavigation={swap};
})();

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

/* Feature layouts follow their named game screens; business nodes stay in place. */
(()=>{
 if(window.HubScenes)return;
 const visible=e=>!e.closest('[hidden]');
 const active=()=>[...document.querySelectorAll('.app-screen:not([hidden])')].find(visible)||(document.body.dataset.activeView==='codex'?document.querySelector('#chat'):document.querySelector('#app-content')||document.querySelector('main'));
 function resolve(){
  if(document.body.dataset.activeView==='app'&&window.HubFeatures?.scene())return window.HubFeatures.scene();
  const panel=active(),id=panel?.id||'',label=panel?.getAttribute('aria-label')||'';
  if(document.body.dataset.activeView==='home')return {kind:'home',section:'Home Hub',title:'Home Hub',root:document.querySelector('main'),panel};
  if(document.body.classList.contains('endless-page'))return {kind:'character',section:'Endless Online',title:label||'Watch',root:document.querySelector('main'),panel};
  if(document.querySelector('#search-form'))return {kind:'stage',section:'Music',title:document.querySelector('#page-title')?.textContent||label||'Add',root:document.querySelector('main'),panel};
  if(document.querySelector('#app-content'))return {kind:/connections|settings|budget|rules|backups/.test(location.pathname)||/settings|rules/.test(id)?'options':'event',section:'Finances',title:label||panel?.querySelector('h1')?.textContent||(location.pathname.startsWith('/investments')?'Portfolio':location.pathname==='/'?'Progress':'Accounts'),root:document.querySelector('#app-content'),panel};
  if(document.body.dataset.activeView==='style')return {kind:'options',section:'Style',title:'',root:document.querySelector('#style-library'),panel};
  if(document.body.dataset.activeView==='codex')return {kind:'event',section:'Codex',title:'Chats',root:document.querySelector('#chat'),panel};
  return {kind:'options',section:'Home Hub',title:label||'Computer',root:document.querySelector('main'),panel};
 }
 let last='',queued=false,waveform=null,updatePreview=()=>{};const decorated=new WeakSet();
 function refresh(){
  queued=false;if(document.body.dataset.activeView==='app')return resolve();const scene=resolve();document.body.dataset.meleeScene=scene.kind;document.body.dataset.meleeSection=scene.section;
  for(const root of document.querySelectorAll('.melee-scene-root'))if(root!==scene.root||scene.kind==='home')root.classList.remove('melee-scene-root');
  if(scene.section==='Music'){const method=document.querySelector('label[for=search-mode]'),query=document.querySelector('#query-label');if(method&&method.textContent!=='Source')method.textContent='Source';if(query&&query.textContent!=='Search')query.textContent='Search';}
  if(scene.kind==='home'){document.querySelectorAll('.melee-scene-title').forEach(e=>e.hidden=true);return scene;}
  if(!scene.root)return scene;scene.root.classList.add('melee-scene-root');
  if(scene.root.id!=='chat'){
   const headingHost=scene.root.querySelector(':scope>.finance-shell-header')||scene.root;
   let title=headingHost.querySelector(':scope>.melee-scene-title');
   if(!title){title=document.createElement('div');title.className='melee-scene-title';title.setAttribute('aria-hidden','true');const section=document.createElement('span'),name=document.createElement('strong');title.append(section,name);headingHost.prepend(title);}
   title.hidden=false;if(title.firstChild.textContent!==scene.section)title.firstChild.textContent=scene.section;if(title.lastChild.textContent!==scene.title)title.lastChild.textContent=scene.title;
   for(const h of scene.root.querySelectorAll('.intro h1,.app-screen>header h1,.app-screen>h1'))h.classList.add('scene-caption-source');
  }
  for(const nav of document.querySelectorAll('.finance-screen-host>.screen-nav,#session-list'))for(const [index,button] of [...nav.querySelectorAll('button')].entries()){button.classList.add('melee-row');if(!button.hasAttribute('aria-label'))button.setAttribute('aria-label',button.textContent.trim());button.dataset.rowNumber=String(index+1).padStart(2,'0');}
  for(const row of document.querySelectorAll('.mover-row,.account-line,.session-row'))row.classList.add('melee-data-row');
  // Keep the source title/edit controls together; one large preview beside metadata.
  const details=document.querySelector('#screen-details>.details');
  if(details&&!decorated.has(details)){
   decorated.add(details);const figure=document.createElement('figure');figure.className='track-gallery';figure.setAttribute('aria-label','Selected audio');
   const wave=document.createElement('canvas');wave.width=720;wave.height=360;wave.setAttribute('aria-hidden','true');const caption=document.createElement('figcaption'),name=document.createElement('strong'),artist=document.createElement('span');caption.append(name,artist);figure.append(wave,caption);details.prepend(figure);
   const update=()=>{name.textContent=document.querySelector('#title')?.value||'Selected audio';artist.textContent=document.querySelector('#artist')?.value||'';if(waveform?.length){const ctx=wave.getContext('2d'),peak=Math.max(...waveform,.01);ctx.clearRect(0,0,720,360);ctx.fillStyle='#d9bd58';for(let x=0;x<720;x+=2){const start=Math.floor(x/720*waveform.length),end=Math.max(start+1,Math.ceil((x+2)/720*waveform.length));let v=0;for(let i=start;i<end;i++)v=Math.max(v,waveform[i]||0);const h=Math.max(1,v/peak*270);ctx.fillRect(x,180-h/2,1.5,h);}}};
   updatePreview=update;details.addEventListener('input',update);window.addEventListener('hashchange',update);window.addEventListener('music:prepared',update);update();
  }
  const key=scene.kind+':'+scene.title+':'+(scene.panel?.id||'');if(last!==key){last=key;window.dispatchEvent(new CustomEvent('hub:scene',{detail:scene}));}
  return scene;
 }
 const schedule=()=>{if(!queued){queued=true;requestAnimationFrame(refresh);}};
 window.HubScenes={resolve,active,refresh};
 new MutationObserver(records=>{if(records.some(r=>r.type==='attributes'||[...r.addedNodes].some(n=>n.nodeType===1&&(n.matches('.app-screen,.youtube-result,.discovery-column,.session-row')||n.querySelector('.app-screen,.youtube-result,.discovery-column,.session-row')))))schedule();}).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden']});
 window.addEventListener('hashchange',schedule);window.addEventListener('music:waveform',event=>{waveform=event.detail;updatePreview();});window.addEventListener('music:recommendations',schedule);refresh();
})();

/* Generated by background/build-scene-tracks.py; original HSD samples. */
;window.HubSceneTracks={};

/* Shared Home Hub controls: preserve the control itself, its listeners and text updates. */
(() => {
 if(window.hubControlsInstalled)return;window.hubControlsInstalled=true;
 // A click inside the already-focused panel does not reset :focus-visible
 // in Chrome. Track pointer input separately for the panel outline only.
 let pointerPanel;
 function clearPanelPointerFocus(){
  pointerPanel?.removeAttribute('data-pointer-focused');
  pointerPanel=undefined;
 }
 document.addEventListener('pointerdown',event=>{
  clearPanelPointerFocus();
  pointerPanel=event.target.closest?.('.app-screen');
  pointerPanel?.setAttribute('data-pointer-focused','');
 },true);
 document.addEventListener('keydown',clearPanelPointerFocus,true);
 const selector='button:not(.feature-card):not(.explain-number):not(.sort-column):not(.category-toggle),a.button,a.brand,.app-tabs>a,.codex-toolbar>a,.upload-label';
 let sequence=0;
 const ids=new WeakMap(),artwork=new WeakMap(),labels=new WeakMap();
 function draw(control){
  const height=control.clientHeight,width=control.clientWidth;
  if(!height||!width||control.classList.contains('hub-compact')||control.classList.contains('hub-utility-tool'))return;
  let art=control.querySelector(':scope>.hub-control-art')||artwork.get(control);
  const {w,c,outer,hole,counter}=HubMelee.geometry(width,height);if(w<150)return;
  if(!ids.has(control))ids.set(control,'hub-control-'+(++sequence));
  const id=ids.get(control);
  if(!art){art=document.createElementNS('http://www.w3.org/2000/svg','svg');art.setAttribute('class','hub-control-art');art.setAttribute('aria-hidden','true');art.setAttribute('focusable','false');artwork.set(control,art);}if(art.parentElement!==control)control.prepend(art);
  const key=`${width}:${height}`;if(art.dataset.size===key)return;art.dataset.size=key;
  art.setAttribute('viewBox',`0 0 ${w} 100`);
  art.innerHTML=`<defs><mask id="${id}" maskUnits="userSpaceOnUse" x="-20" y="-20" width="${w+40}" height="140"><rect x="-20" y="-20" width="${w+40}" height="140" fill="white"/><path d="${hole} ${counter}" fill="black"/></mask><linearGradient id="${id}-fade" x1="0" y1="8" x2="0" y2="92" gradientUnits="userSpaceOnUse"><stop stop-color="#99752b" stop-opacity=".1"/><stop offset=".12" stop-color="#99752b"/><stop offset=".88" stop-color="#99752b"/><stop offset="1" stop-color="#99752b" stop-opacity=".1"/></linearGradient></defs><path class="hc-surface" d="${outer}"/><path class="hc-fill" d="M46 17H${c-2}V83H28L14 63Z"/><g mask="url(#${id})"><path class="hc-aura" fill-rule="evenodd" d="${outer} ${hole} ${counter}"/></g><path class="hc-rim" fill="url(#${id}-fade)" fill-rule="evenodd" d="${outer} ${hole} ${counter}"/><circle class="hc-halo" cx="${c}" cy="50" r="35"/>${HubMelee.rings(c,"hc-waves","hc-wave-image")}<path class="hc-glint" d="M28 83L14 63L46 17H${c}"/>`;
  art.querySelector('.hc-rim').style.setProperty('--hc-idle',`url(#${id}-fade)`);
 }
 const resize=new ResizeObserver(entries=>entries.forEach(({target})=>draw(target)));
 function decorate(control){
   if(control.matches('.screen-nav>button,.finance-tabs>a:not(.hub-return)'))control.classList.add('hub-nav-tab');
   if(control.closest('.feature-menu')||control.matches('.account-name-editor>button,.melee-row,.hub-utility-tool,.melee-back'))return;
   if(!control.classList.contains('hub-control')){
    const compact=(control.textContent.trim().length<3||control.matches('.account-name-editor>button,.melee-row,.hub-utility-tool,.melee-back'));
    control.classList.add('hub-control');if(compact)control.classList.add('hub-compact');
    if(/^(kill playtest|stop|delete|remove|cancel)/i.test(control.textContent.trim()))control.classList.add('hub-danger');
    resize.observe(control);
   }
   if(!control.classList.contains('hub-compact')){for(const node of [...control.childNodes]){if(node.nodeType===Node.TEXT_NODE&&node.textContent.trim()){const label=labels.get(control)||document.createElement('span');label.className='hub-control-label';if(label.textContent!==node.textContent)label.textContent=node.textContent;labels.set(control,label);node.replaceWith(label);}}}
   draw(control);
 }
 function scan(){document.querySelectorAll(selector).forEach(decorate);}
 let pending=false;
 new MutationObserver(records=>{
  for(const record of records){
   // Repair legacy whole-control writes before the browser can present a blank frame.
   const control=record.target.closest?.('.hub-control');
   if(control?.isConnected&&!record.target.closest?.('.hub-control-art'))decorate(control);
   for(const node of record.removedNodes){if(node.nodeType===Node.ELEMENT_NODE&&!node.isConnected){if(node.classList.contains('hub-control'))resize.unobserve(node);node.querySelectorAll('.hub-control').forEach(e=>resize.unobserve(e));}}
  }
  if(records.every(r=>r.target.closest?.('.hub-control-art')))return;
  if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;scan()});}
 }).observe(document.body,{childList:true,subtree:true});
 scan();
})();

// Optional local-asset renderer; CSS remains available if graphics initialization fails.
(() => {
 if(document.querySelector('script[data-melee-background]'))return;
 const current=document.currentScript;if(!current)return;
 const script=document.createElement('script');script.src=new URL('melee-background.js',current.src).href;script.dataset.meleeBackground='true';document.head.append(script);
})();

/* Original rigid-mesh sprite adapter. Text and controls remain accessible DOM. */
(()=>{
 let fontReady=0;
 const fitCache=new WeakMap();
 const fit=e=>{
  const title=e.querySelector('.feature-card h2');
  const label=title||e.querySelector(':scope>.hub-control-label');
  if(!label||!e.clientWidth)return;
  const computed=typeof getComputedStyle==='function'?getComputedStyle(e):null;
  const left=parseFloat(computed?.paddingLeft)||0,right=parseFloat(computed?.paddingRight)||0;
  const key=[e.clientWidth,e.clientHeight,label.textContent,fontReady,left,right].join(':');
  if(fitCache.get(e)===key)return;
  const available=Math.max(1,e.clientWidth-e.clientHeight*(title?1.2:1.65)-6);
  const width=label.scrollWidth;
  if(!width)return;
  const scale=Math.min(title ? .96 : 1,available/width);
  e.style.setProperty(title?'--native-label-fit':'--native-control-fit',scale);
  if(!title)e.style.setProperty('--native-control-shift',(-e.clientHeight*.175-(left-right)/2)+'px');
  fitCache.set(e,key);
 };

 const inView=new Set(),visibility=new IntersectionObserver(entries=>{for(const e of entries){if(e.isIntersecting)inView.add(e.target);else inView.delete(e.target);}}),cache=new Map();let cachePixels=0;
 const controls=new Map(),selected=e=>e.matches('.is-selected,[aria-selected=true],[aria-current=page],[aria-current=true],[aria-pressed=true],[aria-expanded=true],.hub-control:hover:not(:disabled),.hub-control:focus-visible');
 let interactionPending=false;
 const resize=new ResizeObserver(entries=>{for(const {target,contentRect}of entries){const s=controls.get(target);if(s){s.w=target.clientWidth;s.h=target.clientHeight;s.frame=-1;fit(target);}}});
 function scan(){for(const [e,s]of controls)if(!e.isConnected||e.matches('.melee-row,.hub-utility-tool,.melee-back')){s.canvas.remove();e.classList?.remove('native-art-ready');resize.unobserve(e);visibility.unobserve(e);inView.delete(e);controls.delete(e);}document.querySelectorAll('.feature-card,.hub-control:not(.hub-compact):not(.melee-row):not(.hub-utility-tool):not(.melee-back)').forEach(e=>{const old=controls.get(e);if(old){if(!old.canvas.isConnected)e.prepend(old.canvas);fit(e);return;}const art=document.createElement('canvas');art.className='native-button-art';art.width=art.height=0;art.setAttribute('aria-hidden','true');e.prepend(art);e.classList?.remove('native-art-ready');controls.set(e,{canvas:art,w:e.clientWidth,h:e.clientHeight,frame:-1});resize.observe(e);visibility.observe(e);fit(e);});}
 const interaction=event=>{const control=event.target?.closest?.('.hub-control,.feature-card');if(controls.has(control))interactionPending=true;};
 for(const type of ['pointerover','pointerout','focusin','focusout','click','keydown'])document.addEventListener?.(type,interaction,true);
 let pending=false;new MutationObserver(records=>{
  for(const record of records){
   if(record.type==='attributes'){if(controls.has(record.target))interactionPending=true;continue;}
   const control=record.target?.closest?.('.hub-control,.feature-card'),state=controls.get(control);
   if(state&&control.isConnected&&!state.canvas.isConnected)control.prepend(state.canvas);
  }
  if(records.length&&records.every(r=>r.type==='attributes'))return;
  if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;scan();});}
 }).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['aria-expanded','aria-selected','aria-current','aria-pressed','class','disabled']});scan();
 function commit(e,s,active){
  if(s.active!==active){e.setAttribute?.('data-native-selected',String(active));s.active=active;}
  if(!s.painted){e.classList?.add('native-art-ready');s.painted=true;globalThis.HubUIReady?.settle();}
 }
 let last=0;
 const epoch=performance.now(),reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const phone=matchMedia('(max-width: 700px) and (pointer: coarse)');
 function paint(now){requestAnimationFrame(paint);if(!interactionPending&&now-last<1000/(phone.matches?20:30))return;interactionPending=false;last=now;const image=document.body?.dataset.meleePresentation==='fallback'?null:globalThis.HubMelee?.buttonSheet;if(!image||document.hidden)return;const phase=reduced.matches?0:Math.floor((now-epoch)*.06)%50;
  for(const [e,s]of controls){if(!inView.has(e)||!s.w||!s.h)continue;const count=globalThis.HubMelee.buttonFrames||50,active=selected(e),frame=(active?count:0)+(phone.matches&&!active?0:Math.floor(phase*count/50)),dpr=Math.min(devicePixelRatio||1,phone.matches?3:2),w=Math.round(s.w*dpr),h=Math.round(s.h*dpr);if(frame===s.frame&&s.canvas.width===w&&s.canvas.height===h)continue;s.frame=frame;if(s.canvas.width!==w||s.canvas.height!==h){s.canvas.width=w;s.canvas.height=h;}const ctx=s.canvas.getContext('2d',{colorSpace:globalThis.HubMelee.buttonColorSpace||'srgb'});if(!ctx)continue;const key=`${w}:${h}:${frame>=count}`;let cached=cache.get(key);
   if(!cached){const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;cached={canvas,frame:-1};while(cachePixels+w*h>3000000&&cache.size){const [oldKey,old]=cache.entries().next().value;cache.delete(oldKey);cachePixels-=old.canvas.width*old.canvas.height;old.canvas.width=old.canvas.height=0;}if(w*h<=3000000){cache.set(key,cached);cachePixels+=w*h;}}
   const rc=cached.canvas.getContext('2d',{colorSpace:globalThis.HubMelee.buttonColorSpace||'srgb'});
   if(cached.frame!==frame&&rc)rc.clearRect(0,0,w,h);
   if(cached.frame===frame||(rc&&globalThis.HubMelee.paintButton?.(rc,w,h,frame))){cached.frame=frame;ctx.clearRect(0,0,w,h);ctx.drawImage(cached.canvas,0,0);commit(e,s,active);continue;}
   ctx.clearRect(0,0,w,h);const scale=Math.min(h/150,w/360),left=Math.round(140*scale),right=Math.round(188*scale),mid=w-left-right,y=Math.floor(frame/10)*150,sourceX=frame%10*768;
   ctx.imageSmoothingEnabled=true;ctx.globalCompositeOperation='copy';const slice=(sx,sw,x,width)=>{ctx.save();ctx.beginPath();ctx.rect(x,0,width,h);ctx.clip();ctx.drawImage(image,sourceX+sx,y,sw,150,x,0,width,h);ctx.restore();};slice(0,140,0,left);slice(140,440,left,Math.max(0,mid));slice(580,188,w-right,right);commit(e,s,active);
  }
 }
 document.fonts.ready.then(()=>{fontReady++;for(const e of controls.keys())fit(e);});
 requestAnimationFrame(paint);
})();

/* Character/Stage-style BACK is the only shared return control. */
(()=>{
 if(window.hubBackNavigation)return;window.hubBackNavigation=true;
 let link,host,queued=false;
 const sources=()=>[...document.querySelectorAll('body>header a.brand,.topbar a.brand,.app-tabs>.hub-return,.codex-toolbar>a[aria-label="Home Hub main menu"]')];
 function sync(){
  queued=false;if(document.body.dataset.activeView==='app'){link?.remove();host?.classList.remove('hub-has-back');host=null;return;}const scene=window.HubScenes?.resolve();if(!scene?.root)return;
  const originals=sources();for(const source of originals)source.classList.add('hub-back-source');
  if(scene.kind==='home'){link?.remove();host?.classList.remove('hub-has-back');host=null;return;}
  const codex=document.body.dataset.activeView==='codex';
  const next=codex?document.querySelector('.codex-toolbar'):(scene.root.querySelector(':scope>.finance-shell-header')||scene.root);
  const source=(codex?originals.find(e=>e.closest('.codex-toolbar')):null)||originals[0];if(!next||!source)return;
  if(!link){link=document.createElement('a');link.id='hub-back';link.className='melee-back';link.setAttribute('aria-label','Back to main menu');
   link.innerHTML='<svg class="melee-back-art" viewBox="0 0 140 48" preserveAspectRatio="none" aria-hidden="true"><path class="back-edge" d="M36 2H140V46H3Z"/><path class="back-face" d="M38 5H140V43H9Z"/><path class="back-chevron" d="M29 5H35L7 43H1Z"/></svg><span>BACK</span>';
  }
  link.href=source.href;
  if(host!==next){host?.classList.remove('hub-has-back');host=next;host.classList.add('hub-has-back');host.append(link);}
  else if(link.parentElement!==host)host.append(link);
 }
 const schedule=()=>{if(!queued){queued=true;requestAnimationFrame(sync);}};
 window.addEventListener('hub:scene',schedule);window.addEventListener('hashchange',schedule);window.addEventListener('finance:page-ready',schedule);sync();
})();

/* Shared message composers grow with drafts, then scroll within a bounded height. */
(()=>{
 if(window.HubComposer)return;
 const selector='#chat-input,.llm-form textarea,.chat-prompt textarea';
 const widths=new WeakMap();let queued=false;
 function resize(input){
  if(!input?.isConnected||!input.getClientRects().length)return;
  const style=getComputedStyle(input),border=parseFloat(style.borderTopWidth)+parseFloat(style.borderBottomWidth);
  const minimum=parseFloat(style.minHeight)||64;
  const viewport=window.visualViewport?.height||window.innerHeight;
  const maximum=Math.max(minimum,Math.min(280,viewport*.32));
  const messages=document.getElementById('chat-messages');
  const pinned=messages&&messages.scrollHeight-messages.scrollTop-messages.clientHeight<100;
  const oldHeight=input.style.height;
  input.style.height='0px';
  const natural=input.scrollHeight+border;
  const height=Math.max(minimum,Math.min(maximum,natural));
  input.style.height=height+'px';input.style.overflowY=natural>height+1?'auto':'hidden';
  if(pinned&&oldHeight!==input.style.height)messages.scrollTop=messages.scrollHeight;
 }
 const observer=new ResizeObserver(entries=>{for(const {target,contentRect}of entries){if(widths.get(target)!==contentRect.width){widths.set(target,contentRect.width);resize(target);}}});
 const seen=new WeakSet();
 function refresh(){queued=false;for(const input of document.querySelectorAll(selector)){if(!seen.has(input)){seen.add(input);observer.observe(input);}resize(input);}}
 function schedule(){if(!queued){queued=true;requestAnimationFrame(refresh);}}
 document.addEventListener('input',e=>{if(e.target.matches(selector))resize(e.target);});
 document.addEventListener('reset',schedule);
 window.addEventListener('resize',schedule);window.visualViewport?.addEventListener('resize',schedule);
 window.addEventListener('hub:scene',schedule);window.addEventListener('hashchange',schedule);
 document.fonts?.ready.then(schedule);
 new MutationObserver(records=>{if(records.some(r=>r.type==='attributes'||[...r.addedNodes].some(n=>n.nodeType===1&&(n.matches(selector)||n.querySelector(selector)))))schedule();}).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
 window.HubComposer={resize};refresh();
})();

/* Navigation never scales/reveals an unfinished page or holds it offscreen. */
(()=>{
 if(window.hubTransitions)return;window.hubTransitions=true;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)'),running=new Set();let previous=null,queued=false,restoring=false,epoch=0;
 const scene=()=>window.HubScenes?.resolve()||{kind:'event',panel:document.querySelector('.app-screen:not([hidden])'),root:document.querySelector('main')};
 const root=()=>scene().panel||scene().root;
 function cancel(){epoch++;for(const animation of running)animation.cancel();running.clear();}
 function enter(){
  const s=scene(),element=s.panel||s.root;
  if(!element||restoring||reduced.matches||s.kind==='home'||document.body.classList.contains('menu-dragging')||document.documentElement?.hasAttribute?.('data-ui-ready')===false||s.root?.classList?.contains('finance-shell')||s.root?.hasAttribute?.('data-content-navigation'))return;
  cancel();const ticket=epoch;
  // Let shared headings, control fitting and responsive layout finish before motion.
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
   if(ticket!==epoch||restoring||reduced.matches||element!==root()||element.isConnected===false)return;
   const animation=element.animate([{opacity:.92},{opacity:1}],{duration:120,easing:'ease-out'});running.add(animation);
   animation.finished.then(()=>{running.delete(animation);animation.cancel();}).catch(()=>running.delete(animation));
  }));
 }
 function changed(){queued=false;const next=root();if(next!==previous){previous=next;enter();}}
 const schedule=()=>{if(!queued){queued=true;requestAnimationFrame(changed);}};
 window.HubTransitionSwap=callback=>{
  const s=scene();cancel();
  if(s.root?.classList?.contains('finance-shell')&&window.HubFamilyNavigation&&!restoring){window.HubFamilyNavigation.swap(s.root,callback);return;}
  callback();window.HubScenes?.refresh();changed();
 };
 new MutationObserver(records=>{if(records.some(r=>r.type==='attributes'||[...r.addedNodes].some(n=>n.nodeType===1&&(n.matches('.app-screen')||n.querySelector('.app-screen')))))schedule();}).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden']});
 window.addEventListener('hashchange',schedule);window.addEventListener('hub:scene',changed);
 // Restored pages are already laid out. Never replay their entrance animation.
 function restore(){cancel();restoring=true;requestAnimationFrame(()=>{previous=root();restoring=false;});}
 window.addEventListener('pageshow',restore);window.addEventListener('popstate',restore);window.addEventListener('pagehide',cancel);
 reduced.addEventListener('change',()=>{if(reduced.matches)cancel();});
 // Cross-document links use normal browser navigation: keep the old page visible
 // while the destination loads, rather than parking an exit pose on screen.
})();

/* Reveal one settled presentation, including Home's visible native artwork. */
(()=>{
 if(window.HubUIReady)return;
 let revealed=false,fontsReady=false,homeTimer=0,queued=false;
 const root=document.documentElement,body=document.body;
 root.setAttribute('data-ui-controller','');
 function fallback(){
  body.dataset.meleePresentation='fallback';body.dataset.homePresentation='fallback';
  body.classList.remove('melee-native-controls','melee-native-frame','melee-background-ready');
  document.querySelectorAll('.native-art-ready').forEach(e=>e.classList.remove('native-art-ready'));
  window.dispatchEvent(new Event('hub:presentation-fallback'));
 }
 function reveal(){if(revealed)return;revealed=true;clearTimeout(failsafe);root.setAttribute('data-ui-ready','');}
 const home=()=>body.dataset.activeView==='home';
 function homeReady(){
  if(body.dataset.meleePresentation==='fallback'||body.dataset.meleeBackground==='fallback')return true;
  if(body.dataset.meleeBackground!=='ready'||!body.classList.contains('melee-native-frame'))return false;
  if(body.dataset.meleeButtons==='fallback')return true;
  if(body.dataset.meleeButtons!=='ready')return false;
  return [...document.querySelectorAll('.feature-card')].filter(e=>{const r=e.getBoundingClientRect();return r.width&&r.height&&r.bottom>0&&r.top<innerHeight;}).every(e=>e.classList.contains('native-art-ready'));
 }
 function deadline(){if(home()&&!homeReady())fallback();reveal();}
 const failsafe=setTimeout(deadline,2500);
 const laidOut=()=>!document.querySelector('#app-content')||!!document.querySelector('.finance-body')||document.querySelector('.navigation-status')?.dataset.state==='error';
 function settle(){
  if(!home()&&homeTimer){clearTimeout(homeTimer);homeTimer=0;}
  if(home()&&!body.dataset.homePresentation){
   if(!homeTimer)homeTimer=setTimeout(()=>{if(home()&&!homeReady())fallback();settle();},2500);
   if(!homeReady())return;
  }
  if(!fontsReady||!laidOut()||queued)return;
  if(revealed&&(!home()||body.dataset.homePresentation))return;
  queued=true;window.HubScenes?.refresh();
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
   queued=false;if(home()&&!homeReady())return;
   if(home()){body.dataset.homePresentation=body.dataset.meleePresentation==='fallback'||body.dataset.meleeBackground==='fallback'?'fallback':'native';clearTimeout(homeTimer);}
   reveal();
  }));
 }
 const fonts=document.fonts;
 const loaded=fonts?Promise.allSettled([fonts.load('20px MeleeMenu'),fonts.load('16px MeleeSIS')]).then(()=>fonts.ready):Promise.resolve();
 loaded.then(()=>{fontsReady=true;settle();},()=>{fontsReady=true;settle();});
 new MutationObserver(settle).observe(body,{subtree:true,attributes:true,attributeFilter:['class','data-active-view','data-melee-background','data-melee-buttons']});
 window.addEventListener('finance:page-ready',settle);window.addEventListener('hashchange',settle);
 window.addEventListener('pageshow',event=>{if(event.persisted){settle();if(!home()||homeReady())reveal();}});
 window.HubUIReady={settle};
})();
