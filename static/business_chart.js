(() => {
 for(const root of document.querySelectorAll('.business-explorer')){
  const groups=JSON.parse(root.dataset.groups),total=Number(root.dataset.total);if(!groups.length)continue;
  const svg=root.querySelector('svg'),panels=[...root.querySelectorAll('[data-panel]')],paths=[],slices=[];
  let pinned=null,selected=0;
  // Slices and callout labels share accessible preview/pin behavior.
  function bindSelection(element,i,svgControl=false){
   if(svgControl){
    element.addEventListener('pointerenter',()=>{if(pinned===null)show(i)});
    element.addEventListener('focus',()=>{if(pinned===null)show(i)});
   }
   element.addEventListener('click',()=>{pinned=pinned===i?null:i;show(i)});
   if(svgControl)element.addEventListener('keydown',e=>{
    if(e.key==='Enter'||e.key===' '){e.preventDefault();element.dispatchEvent(new MouseEvent('click'));}
   });
  }
  // Split the trailing small-slice cluster across the top, rather than
  // forcing every small category and its label onto the same side.
  let tail=0;
  for(const group of [...groups].reverse()){
   if(total<=0||group.value/total>=.05)break;
   tail+=group.value/total;
  }
  const startAngle=-Math.PI/2+tail*Math.PI;
  let angle=startAngle;
  groups.forEach((group,i)=>{
   const span=(total>0?group.value/total:0)*Math.PI*2;
   const path=document.createElementNS('http://www.w3.org/2000/svg','path');
   path.setAttribute('fill',group.color);path.setAttribute('class','business-slice');path.setAttribute('tabindex','0');path.setAttribute('role','button');path.setAttribute('aria-label',`${group.name}: ${(total>0?100*group.value/total:0).toFixed(1)}%`);
   const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=path.getAttribute('aria-label');path.append(title);svg.append(path);paths.push(path);if(span>0)slices.push({i,angle:angle+span/2});angle+=span;
   if(span>0)bindSelection(path,i,true);else{path.hidden=true;path.setAttribute('tabindex','-1');path.setAttribute('aria-hidden','true');}
  });
  function drawLabels(){
   const width=Math.max(280,svg.getBoundingClientRect().width),radius=Math.min(112,width*.205),labelWidth=(width/2-radius-24),font=11;
   const measure=document.createElement('canvas').getContext('2d');measure.font='500 '+font+'px system-ui';
   const callouts=slices.map(slice=>{const words=groups[slice.i].name.split(' '),lines=[];let line='';for(const word of words){const next=line?line+' '+word:word;if(line&&measure.measureText(next).width>labelWidth){lines.push(line);line=word;}else line=next;}if(line)lines.push(line);return {...slice,lines,side:Math.cos(slice.angle)>=0?1:-1,height:lines.length*14+18};});
   const sides=[callouts.filter(x=>x.side<0),callouts.filter(x=>x.side>0)];
   const height=Math.max(radius*2+60,...sides.map(items=>items.reduce((n,x)=>n+x.height+9,20))),cx=width/2,cy=height/2,inner=radius*.65;
   svg.setAttribute('viewBox',`0 0 ${width} ${height}`);svg.style.height=height+'px';
   const center=root.querySelector('.donut-center');center.style.width=inner*1.8+'px';
   const pt=(r,a)=>[cx+r*Math.cos(a),cy+r*Math.sin(a)];let start=startAngle;
   groups.forEach((group,i)=>{const span=(total>0?group.value/total:0)*Math.PI*2,end=start+Math.min(span,Math.PI*2-.000001),large=span>Math.PI?1:0;paths[i].setAttribute('d',`M ${pt(radius,start)} A ${radius} ${radius} 0 ${large} 1 ${pt(radius,end)} L ${pt(inner,end)} A ${inner} ${inner} 0 ${large} 0 ${pt(inner,start)} Z`);start+=span;});
   svg.querySelectorAll('.donut-callout').forEach(x=>x.remove());
   for(const items of sides){items.sort((a,b)=>Math.sin(a.angle)-Math.sin(b.angle));let bottom=10;
    for(const item of items){item.y=Math.max(cy+Math.sin(item.angle)*(radius+15)-item.height/2,bottom);bottom=item.y+item.height+9;}
    let ceiling=height-10;for(const item of [...items].reverse()){item.y=Math.min(item.y,ceiling-item.height);ceiling=item.y-9;}
    for(const item of items){const group=groups[item.i],endX=cx+item.side*(radius+20),y=item.y+item.height/2;
     const wrap=document.createElementNS(svg.namespaceURI,'g');wrap.setAttribute('class','donut-callout');wrap.setAttribute('role','button');wrap.setAttribute('tabindex','0');wrap.setAttribute('aria-label',paths[item.i].getAttribute('aria-label'));
     const leader=document.createElementNS(svg.namespaceURI,'polyline');leader.setAttribute('points',`${pt(radius*.92,item.angle)} ${pt(radius+6,item.angle)} ${cx+item.side*(radius+8)},${pt(radius+6,item.angle)[1]} ${endX},${y}`);leader.setAttribute('fill','none');leader.setAttribute('stroke',group.color);leader.setAttribute('stroke-width','1');wrap.append(leader);
     // First leave the slice radially, then route outside its bounding circle.
     // Sorted anchors and labels keep the final fan of connectors in the same order.
     const dot=document.createElementNS(svg.namespaceURI,'circle');
     const anchor=pt(radius*.92,item.angle);
     dot.setAttribute('cx',anchor[0]);dot.setAttribute('cy',anchor[1]);dot.setAttribute('r','2');dot.setAttribute('fill',group.color);dot.setAttribute('stroke','white');dot.setAttribute('stroke-width','.7');wrap.append(dot);
     const text=document.createElementNS(svg.namespaceURI,'text');text.setAttribute('x',endX+item.side*4);text.setAttribute('y',item.y+11);text.setAttribute('text-anchor',item.side<0?'end':'start');
     [...item.lines,(100*group.value/total).toFixed(1)+'%'].forEach((line,index)=>{const span=document.createElementNS(svg.namespaceURI,'tspan');span.setAttribute('x',endX+item.side*4);span.setAttribute('dy',index?'14':'0');span.textContent=line;if(index===item.lines.length)span.setAttribute('font-weight','750');text.append(span);});wrap.append(text);
     bindSelection(wrap,item.i,true);svg.append(wrap);
    }
   }
  }
  let chartWidth=0;const observer=new ResizeObserver(entries=>{const width=entries[0].contentRect.width;if(width>0&&Math.abs(width-chartWidth)>1){chartWidth=width;drawLabels();}});observer.observe(svg);Finance.page.cleanup(()=>observer.disconnect());
  function show(i){selected=i;root.dataset.selected=String(i);root.dataset.pinned=pinned===null?'':String(pinned);panels.forEach((p,j)=>p.hidden=i!==j);paths.forEach((p,j)=>{p.style.opacity=i===j?'1':'.65';p.setAttribute('aria-pressed',String(i===j));});root.querySelector('.donut-center b').textContent=(total>0?100*groups[i].value/total:0).toFixed(1)+'%';root.querySelector('.donut-center span').textContent=groups[i].name;root.querySelector('.selection-state').textContent=pinned===null?'Hover to explore · click to pin':'Pinned · '+groups[i].name;root.querySelector('.unpin').hidden=pinned===null;}
  root.querySelector('.unpin').onclick=()=>{pinned=null;show(selected)};
  root.addEventListener('keydown',e=>{if(e.key==='Escape'){pinned=null;show(selected)}});
  const saved=Number(root.dataset.selected);pinned=root.dataset.pinned?Number(root.dataset.pinned):null;
  show(Number.isInteger(saved)&&saved>=0&&saved<groups.length?saved:Math.max(0,groups.findIndex(g=>g.name==='Technology')));
  function revealHash(){const target=document.getElementById(location.hash.slice(1));const panel=target?.closest('.business-panel');if(panel&&root.contains(panel)){pinned=Number(panel.dataset.panel);show(pinned);}}
  Finance.page.listen(window,'hashchange',revealHash);revealHash();
 }
})();
