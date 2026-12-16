(() => {

 function line(parent,text,bold=false){const p=document.createElement('p');if(bold){const b=document.createElement('b');b.textContent=text;p.append(b);}else p.textContent=text;parent.append(p);}
 function actionText(parent,text){
  const value=text||'No trade suggested';const match=value.match(/^(No trade suggested|[^.;\n]+)([\s\S]*)/i);
  const bold=document.createElement('b');bold.textContent=match?match[1]:value;parent.append(bold);if(match&&match[2])parent.append(document.createTextNode(match[2]));
 }
 function assetTable(assets){
   const scroll=document.createElement('div');scroll.className='scroll';const table=document.createElement('table');table.className='news-assets';
   const header=table.createTHead().insertRow();for(const name of ['Asset','AI outlook','Action','Wall Street view']){const th=document.createElement('th');th.textContent=name;header.append(th);}
   for(const asset of assets||[]){const row=table.insertRow();const name=row.insertCell();const strong=document.createElement('b');strong.textContent=asset.ticker||asset.name;name.append(strong);const identity=document.createElement('small');identity.className='asset-identity';identity.textContent=[asset.full_name,asset.asset_type].filter(Boolean).join(' · ');if(identity.textContent)name.append(identity);
    const impact=row.insertCell(),tone=['Strong buy','Weak buy','Hold','Weak sell','Strong sell'].includes(asset.impact)?asset.impact:'Refresh outlook';impact.textContent=tone;impact.title='AI view · next 1–3 months';impact.className=tone.endsWith('buy')?'positive':tone.endsWith('sell')?'negative':'muted';impact.style.fontWeight=tone.startsWith('Strong')?'800':'600';
    const action=row.insertCell();if(asset.trade_example){const trade=document.createElement('b');trade.textContent=asset.trade_example;action.append(trade);line(action,asset.action);}else actionText(action,asset.trade_percent===undefined?'Refresh for a specific action':asset.action);const street=row.insertCell();street.textContent=asset.street||'No current rating found';street.className=asset.street_tone==='Positive'?'positive':asset.street_tone==='Negative'?'negative':'';
    if(asset.rating_url){const source=document.createElement('a');source.href=asset.rating_url;source.textContent=' Source ↗';source.target='_blank';source.rel='noopener noreferrer';street.append(source);}
   }scroll.append(table);return scroll;
 }
 function render(root,result,form){
  root.replaceChildren();const d=result.data;
  if(d.answer){for(const paragraph of d.answer.split(/\n+/).filter(x=>x.trim()))line(root,paragraph);if(d.caveat)line(root,d.caveat);}
  if(d.events){for(const event of d.events){
   const article=document.createElement('details');article.className='news-point';
   const summary=document.createElement('summary');summary.textContent=event.name+(event.ticker?' ('+event.ticker+')':'')+' · '+event.date+' ';
   const source=document.createElement('a');source.href=event.url;source.textContent='Read announcement ↗';source.target='_blank';source.rel='noopener noreferrer';source.className='article-link';source.onclick=e=>e.stopPropagation();summary.append(source);
   const brief=document.createElement('small');brief.textContent=(event.bullets||[])[0]||event.kind||'Upcoming event';summary.append(brief);article.append(summary);
   const bullets=document.createElement('ul');for(const text of event.bullets||[]){const li=document.createElement('li');li.textContent=text;bullets.append(li);}article.append(bullets);
   if((event.assets||[]).length)article.append(assetTable(event.assets));if(!(event.assets||[]).length)line(article,'No asset-specific action in this saved brief. Refresh to research one.');
   root.append(article);
  }if(!d.events.length)line(root,'No confirmed upcoming earnings or major market events found in the next 30 days.');if(d.events.length&&d.caveat)line(root,d.caveat);}
  if(d.stories){for(const story of d.stories){
   const article=document.createElement('details');article.className='news-point';
   const summary=document.createElement('summary');summary.textContent=story.title+' ';if(story.change){const badge=document.createElement('small');badge.className='news-change';badge.textContent=story.change;summary.append(badge);}
   const link=document.createElement('a');link.href=story.url;link.textContent='Read article ↗';link.target='_blank';link.rel='noopener noreferrer';link.className='article-link';link.onclick=e=>e.stopPropagation();summary.append(link);
   const brief=document.createElement('small');brief.textContent=story.event;summary.append(brief);article.append(summary);
   const context=document.createElement('p');context.className='news-context';context.textContent=story.relevance;article.append(context);
   if((story.assets||[]).length)article.append(assetTable(story.assets));root.append(article);
  }if(!d.stories.length)line(root,'No sufficiently relevant recent stories found.');if(d.caveat)line(root,d.caveat);}
  if(d.classifications){for(const item of d.classifications){line(root,item.ticker+' · '+item.asset+' · '+item.region,true);line(root,item.reason);const link=document.createElement('a');link.href=item.url;link.textContent='Issuer source';link.target='_blank';link.rel='noopener noreferrer';root.append(link);const apply=document.createElement('form');apply.method='post';apply.action='/ai-tools/apply-classification';for(const [name,value] of Object.entries({csrf:form.querySelector('[name=csrf]').value,ticker:item.ticker})){const input=document.createElement('input');input.type='hidden';input.name=name;input.value=value;apply.append(input);}const button=document.createElement('button');button.textContent='Apply classification';apply.append(button);root.append(apply);}line(root,d.caveat);}
  if(d.items){const list=document.createElement('ol');for(const item of d.items){const li=document.createElement('li');line(li,item.title,true);line(li,item.issue);const action=document.createElement('p');actionText(action,item.action);li.append(action);list.append(li);}root.append(list);if(d.caveat)line(root,d.caveat);}
  if(d.articles){line(root,d.summary);for(const a of d.articles){const source=result.sources[a.source_id];if(!source)continue;const link=document.createElement('a');link.textContent=source.title;link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';root.append(link);line(root,source.published);line(root,a.relevance);line(root,'Watch for: '+a.watch_for);}line(root,d.caveat);}
  if(d.category){line(root,'Suggested category: '+d.category,true);line(root,d.reason);line(root,d.month_guidance);if(d.category!=='Uncertain'){const use=document.createElement('button');use.type='button';use.textContent='Use category in editor';use.onclick=()=>{const select=form.closest('.payment-item').querySelector('select[name=expense]');select.value='category:'+d.category;select.focus();line(root,'Category selected. Confirm the spending month and click Save payment treatment to apply.');use.disabled=true;};root.append(use);}}
  if(d.events)return;
 }
 document.querySelectorAll('[data-saved-result]').forEach(root=>{try{render(root,JSON.parse(root.dataset.savedResult),root.parentElement.querySelector('.llm-form'));}catch(e){root.textContent='Saved review unavailable. Refresh to retry.';}});
 document.querySelectorAll('.llm-form').forEach(form=>form.addEventListener('submit',async event=>{
  event.preventDefault();const button=form.querySelector('button'),status=form.querySelector('.llm-status'),root=form.parentElement.querySelector('.llm-result');button.disabled=true;status.textContent=' Thinking…';
  try{const response=await fetch(form.action,{method:'POST',body:new FormData(form)});const result=await response.json();if(!response.ok)throw Error(result.error||'Unable to complete this request.');render(root,result,form);status.textContent='';}
  catch(e){status.textContent=e.message;}
  finally{button.disabled=false;}
 }));
})();
