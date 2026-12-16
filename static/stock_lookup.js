(() => {

 function stockPlot(raw,width=800,height=360){
  const points=raw.filter(p=>Number.isFinite(p.price)&&p.price>0&&typeof p.day==='string').slice(-600);
  if(!points.length)return {points:[],ticks:[],path:''};
  const prices=points.map(p=>p.price),low=Math.min(...prices),high=Math.max(...prices),pad=Math.max((high-low)*.08,high*.001,.01),min=Math.max(0,low-pad),max=high+pad,span=max-min;
  const left=76,right=width-18,top=18,bottom=height-30;
  const plotted=points.map((p,i)=>({...p,x:left+i*(right-left)/Math.max(1,points.length-1),y:bottom-(p.price-min)/span*(bottom-top)}));
  return {left,right,top,bottom,points:plotted,ticks:Array.from({length:5},(_,i)=>({value:min+span*i/4,y:bottom-(bottom-top)*i/4})),path:plotted.map((p,i)=>(i?'L':'M')+p.x.toFixed(2)+','+p.y.toFixed(2)).join(' ')};
 }
 function stockChart(output,ticker,csrf){
  const panel=output.querySelector('.stock-chart-panel'),svg=panel.querySelector('svg'),readout=panel.querySelector('output'),status=panel.querySelector('[role=status]');
  const cache=new Map([['3m',JSON.parse(panel.dataset.initialPoints||'[]')]]);delete panel.dataset.initialPoints;
  let selected='3m',generation=0,points=[],index=0,line,dot,geometry,disposed=false;
  Finance.page.cleanup(()=>{disposed=true;generation++;cache.clear();});
  const money=value=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2}).format(value);
  const date=value=>value.includes('T')?new Date(value).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):new Date(value+'T12:00:00Z').toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
  function node(tag,attrs={},text){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [key,value] of Object.entries(attrs))n.setAttribute(key,String(value));if(text!==undefined)n.textContent=text;svg.append(n);return n;}
  function inspect(i){if(!points.length)return;index=Math.max(0,Math.min(points.length-1,i));const p=points[index];line.setAttribute('x1',p.x);line.setAttribute('x2',p.x);dot.setAttribute('cx',p.x);dot.setAttribute('cy',p.y);line.hidden=false;dot.hidden=false;readout.textContent=money(p.price)+' · '+date(p.day);svg.setAttribute('aria-valuenow',String(index));svg.setAttribute('aria-valuetext',readout.textContent);}
  function draw(raw,emptyLabel="Price history is unavailable for this range."){const width=Math.max(280,svg.clientWidth),height=Math.max(120,svg.clientHeight),plot=stockPlot(raw,width,height);geometry=plot;svg.setAttribute('viewBox','0 0 '+width+' '+height);points=plot.points;svg.replaceChildren();svg.setAttribute('aria-valuemax',String(Math.max(0,points.length-1)));svg.setAttribute('aria-valuenow','0');
   if(!points.length){node('text',{x:width/2,y:height/2,'text-anchor':'middle'},emptyLabel);readout.textContent='';svg.removeAttribute('aria-valuetext');return;}
   for(const tick of plot.ticks){node('path',{d:'M'+plot.left+' '+tick.y+'H'+plot.right,class:'stock-chart-grid'});node('text',{x:plot.left-8,y:tick.y+5,'text-anchor':'end'},money(tick.value));}
   node('path',{d:plot.path,class:'stock-chart-line'});
   for(const [p,anchor] of [[points[0],'start'],[points.at(-1),'end']])node('text',{x:p.x,y:height-7,'text-anchor':anchor},date(p.day));
   line=node('line',{x1:plot.left,x2:plot.left,y1:plot.top,y2:plot.bottom,class:'stock-chart-crosshair'});dot=node('circle',{cx:plot.left,cy:plot.bottom,r:5,class:'stock-chart-dot'});inspect(points.length-1);
  }
  const pointAt=event=>{if(!points.length)return;const matrix=svg.getScreenCTM();if(!matrix)return;const local=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());inspect(Math.round((local.x-geometry.left)/(geometry.right-geometry.left)*(points.length-1)));};
  Finance.page.listen(svg,'pointermove',pointAt);
  Finance.page.listen(svg,'pointerdown',event=>{if(event.pointerType==='touch'&&event.cancelable)event.preventDefault();pointAt(event);svg.focus({preventScroll:true});});
  Finance.page.listen(svg,'keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();inspect(event.key==='Home'?0:event.key==='End'?points.length-1:index+(event.key==='ArrowRight'?1:-1));});
  async function load(span,force=false){selected=span;const current=++generation;
   for(const b of panel.querySelectorAll('[data-stock-range]'))b.setAttribute('aria-pressed',String(b.dataset.stockRange===span));
   if(cache.has(span))draw(cache.get(span));else draw([],'Loading history…');
   status.textContent='Loading '+span.toUpperCase()+'…';
   try{
    const body=new URLSearchParams({symbol:ticker,span,csrf,force:force?'1':'0'}),r=await Finance.page.fetch('/stocks/history',{method:'POST',body});
    if(!r.ok)throw Error('Could not update history. Select the range to retry.');
    let attempts=0;
    async function poll(){if(disposed||current!==generation)return;if(document.hidden){status.textContent='History update paused.';return;}
     const response=await Finance.page.fetch('/stocks/history?'+new URLSearchParams({symbol:ticker,span}));if(!response.ok)throw Error('History unavailable. Select the range to retry.');const data=await response.json();
     if(disposed||current!==generation)return;
     if(data.points.length&&(!data.running||!cache.has(span))){cache.set(span,data.points);draw(data.points);}else if(!data.running)draw([]);
     status.textContent=data.running?'Updating '+span.toUpperCase()+'…':data.error?(data.points.length?'Showing saved history. ':'')+data.error:span==='1d'?'1D · 5-minute prices':'Daily prices · '+span.toUpperCase();
     if(data.running&&++attempts<30)Finance.page.timeout(()=>poll().catch(fail),1000);
     else if(data.running)status.textContent='Still updating. Select the range to check again.';
    }
    await poll();
   }catch(error){fail(error);}
   function fail(error){if(!disposed&&current===generation&&error.name!=='AbortError')status.textContent=error.message;}
  }
  Finance.page.listen(panel,'click',event=>{const button=event.target.closest('[data-stock-range]');if(button)load(button.dataset.stockRange);});
  Finance.page.listen(document,'visibilitychange',()=>{if(!document.hidden)load(selected);});
  const observer=new ResizeObserver(()=>{if(!disposed)draw(cache.get(selected)||[]);});observer.observe(svg);Finance.page.cleanup(()=>observer.disconnect());
  draw(cache.get('3m'));load('3m');return {reload:force=>load(selected,force)};
 }
 const search=document.getElementById('stock-symbol'),rows=[...document.querySelectorAll('[data-stock-search]')],empty=document.getElementById('stock-no-matches');
 if(search&&rows.length){
  const filter=()=>{const query=search.value.trim().toLocaleLowerCase();let count=0;for(const row of rows){row.hidden=!row.dataset.stockSearch.toLocaleLowerCase().includes(query);if(!row.hidden)count++;}empty.hidden=count>0;};
  Finance.page.listen(search,'input',filter);filter();
 }
 const form=document.getElementById('stock-refresh');if(!form)return;
 const output=document.getElementById('stock-result'),status=document.getElementById('stock-status'),button=form.querySelector('button');
 const ticker=form.querySelector('[name=symbol]').value;let busy=false;
 const chart=stockChart(output,ticker,form.querySelector('[name=csrf]').value);
 function updateResult(html){
  const doc=new DOMParser().parseFromString(html,'text/html'),panel=output.querySelector('.stock-chart-panel'),incoming=doc.querySelector('.stock-chart-panel'),view=output.querySelector('.stock-detail-grid')?.dataset.stockView||'chart';
  if(panel&&incoming)incoming.replaceWith(panel);
  output.replaceChildren(...doc.body.childNodes);setView(view);
 }
 function setView(view){const grid=output.querySelector('.stock-detail-grid');if(grid)grid.dataset.stockView=view;for(const b of output.querySelectorAll('[data-stock-view]'))if(b.tagName==='BUTTON')b.setAttribute('aria-pressed',String(b.dataset.stockView===view));}
 Finance.page.listen(output,'click',event=>{const b=event.target.closest('button[data-stock-view]');if(b)setView(b.dataset.stockView);});
 async function refresh(force=false){
  if(busy)return;busy=true;button.disabled=true;status.textContent='Updating quote…';
  try{
   const body=new FormData(form);body.set('force',force?'1':'0');
   const response=await Finance.page.fetch('/stocks/refresh',{method:'POST',body});
   if(!response.ok)throw Error('Could not update. Try Refresh again.');
   let attempts=0;
   async function poll(){
    if(document.hidden){busy=false;button.disabled=false;status.textContent='Quote check paused while hidden.';return;}
    try{
     const r=await Finance.page.fetch('/stocks/result?'+new URLSearchParams({symbol:ticker}));if(!r.ok)throw Error();const data=await r.json();
     if(!output.isConnected)return;
     if(!data.running)updateResult(data.html);
     if(data.running&&++attempts<30){Finance.page.timeout(poll,1000);return;}
     status.textContent=data.running?'Still updating. Refresh to check again.':'';busy=false;button.disabled=false;
    }catch(e){if(e.name==='AbortError')return;status.textContent='Quote update unavailable. Try Refresh again.';busy=false;button.disabled=false;}
   }
   await poll();
  }catch(e){if(e.name==='AbortError')return;status.textContent=e.message;busy=false;button.disabled=false;}
 }
 Finance.page.listen(form,'submit',event=>{event.preventDefault();refresh(true);chart.reload(true);});
 const lookup=document.querySelector('.finance-lookup-controls');
 Finance.page.listen(lookup,'submit',event=>{
  const query=lookup.querySelector('[name=symbol]').value.trim().toUpperCase().replace(/\.([A-Z])$/,'-$1');
  if(query===ticker){event.preventDefault();refresh(true);}
 });
 Finance.page.listen(document,'visibilitychange',()=>{if(!document.hidden)refresh();});
 refresh();
})();