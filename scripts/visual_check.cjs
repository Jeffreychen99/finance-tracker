// Local browser checks; screenshots stay in ignored state/visual-checks.
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
(async()=>{
 const root=process.env.FINANCE_URL||'http://127.0.0.1:8882';
 const out=path.resolve('state/visual-checks');fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
 const errors=[];
 const baseline=path.resolve(process.env.VISUAL_BASELINES||'state/visual-baselines');
 async function compareExposure(frame,width){
  const file=path.join(out,'exposure-crop-'+width+'.png');
  await frame.locator('#exposures').screenshot({path:file});
  const gold=path.join(baseline,'exposure-'+width+'.png');
  if(process.argv.includes('--update')){fs.mkdirSync(baseline,{recursive:true});fs.copyFileSync(file,gold);return;}
  if(!fs.existsSync(gold))return;
  const {PNG}=require('pngjs'),a=PNG.sync.read(fs.readFileSync(file)),b=PNG.sync.read(fs.readFileSync(gold));
  if(a.width!==b.width||a.height!==b.height){errors.push('Exposure dimensions changed at '+width);return;}
  let changed=0;for(let i=0;i<a.data.length;i+=4)if(Math.abs(a.data[i]-b.data[i])+Math.abs(a.data[i+1]-b.data[i+1])+Math.abs(a.data[i+2]-b.data[i+2])>60)changed++;
  if(changed/(a.width*a.height)>.005)errors.push('Exposure visual baseline differs at '+width);
 }
 for(const width of [1440,900,390]){
  const page=await browser.newPage({viewport:{width,height:1000},deviceScaleFactor:1});
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>new URL(route.request().url()).origin===new URL(root).origin?route.continue():route.abort());
  await page.goto(root+'/investments/',{waitUntil:'networkidle'});
  const frame=page;assert(await page.locator('iframe').count()===0,'Tabs must share one document');
  await frame.waitForSelector('#overview');
  const overflow=await frame.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2);
  if(overflow)errors.push('Page overflow at '+width);
  await page.screenshot({path:path.join(out,'investments-'+width+'.png')});
  assert(await frame.locator('section#by-account').count()===1,'By account must be inline');
  assert(await frame.locator('.price-movement details').count()===0,'Movers must be inline');
  assert(await frame.locator('#recommendations .review-item[open]').count()===0,'Actions must start collapsed');
  assert(!(await frame.locator('#recommendations').innerText()).includes('Goals and context for the review'));
  await frame.locator('#news .news-point>summary').first().click();
  assert(await frame.locator('.news-assets b').filter({hasText:'No trade suggested'}).count()>0,'Action should be bold');
  assert((await frame.locator('.news-assets').first().innerText()).includes('Weak buy'));
  await frame.locator('#news .news-point>summary').first().click();
  await frame.locator('#exposures').scrollIntoViewIfNeeded();
  const child=frame.locator('.business-panel:not([hidden]) .subcategory-assets').first();
  assert(!(await child.evaluate(e=>e.open)),'Subcategory assets should start collapsed');
  await child.locator('summary').click();
  assert((await child.innerText()).includes('AAA'),'Subcategory should list contributing assets');
  assert(await child.locator('tbody tr').count()===3,'Duplicate account positions should aggregate by asset');
  await child.locator('summary').click();
  const slices=frame.locator('.business-slice');
  assert(await frame.locator('.business-legend').count()===0,'Redundant legend removed');
  assert(await slices.count()>1);
  await slices.last().dispatchEvent('pointerenter');
  assert((await frame.locator('.business-panel:not([hidden])').innerText()).includes('Cash'));
  await slices.last().dispatchEvent('click');await slices.first().dispatchEvent('pointerenter');
  assert((await frame.locator('.business-panel:not([hidden])').innerText()).includes('Cash'),'Pinned category should not change on hover');
  await frame.locator('.unpin').click();await slices.first().focus();
  assert((await frame.locator('.business-panel:not([hidden])').innerText()).includes('Technology'));

  await page.screenshot({path:path.join(out,'exposure-'+width+'.png')});
  await compareExposure(frame,width);
  const bars=await frame.locator('.exposure-row').evaluateAll(rows=>rows.filter(r=>r.offsetHeight).every(r=>{const label=r.querySelector('.exposure-label').getBoundingClientRect(),bar=r.querySelector('.bar').getBoundingClientRect();return label.bottom<=bar.top+2;}));
  assert(bars,'Exposure labels must sit above bars');
  await frame.locator('#portfolio-tools>summary').click();await frame.locator('#holdings>summary').click();
  await frame.waitForFunction(()=>document.querySelector('#holding-count').textContent.includes('positions'));
  assert(await frame.locator('#holding-rows>tr').count()<=10);
  await frame.locator('#holding-search').fill(process.env.TEST_TICKER||'AAA');
  await frame.waitForTimeout(500);
  if(await frame.locator('#holding-rows>tr').count())assert((await frame.locator('#holding-rows').innerText()).includes(process.env.TEST_TICKER||'AAA'));
  await page.getByRole('link',{name:'Spending',exact:true}).click();
  await page.waitForTimeout(400);
  const spending=page;
  await spending.waitForSelector('.spending-explorer svg path');
  await spending.locator('.spending-explorer').scrollIntoViewIfNeeded();
  for(const target of [spending]){
   const outside=await target.locator('.business-explorer svg').evaluateAll(charts=>charts.every(svg=>{
    const box=svg.viewBox.baseVal,cx=box.width/2,cy=box.height/2;
    return [...svg.querySelectorAll('.donut-callout polyline')].every(line=>{
     const pts=[...line.points].map(p=>[p.x,p.y]);
     const radius=Math.hypot(pts[0][0]-cx,pts[0][1]-cy)/.92;
     // After the radial stem, no connector may cut back through the chart.
     for(let i=1;i<pts.length-1;i++)for(let t=0;t<=1;t+=.05){
      const x=pts[i][0]*(1-t)+pts[i+1][0]*t,y=pts[i][1]*(1-t)+pts[i+1][1]*t;
      if(Math.hypot(x-cx,y-cy)<radius-0.1)return false;
     }
     return pts.length===4;
    });
   }));
   assert(outside,'Label connector crosses another slice');
   const labels=await target.locator('.donut-callout text').evaluateAll(nodes=>nodes.map(n=>{const r=n.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,text:n.textContent};}));
   assert(labels.length>0,'Chart pointer labels missing');
   for(const label of labels){assert(label.text.includes('%'));assert(label.left>=-1&&label.right<=width+1,'Chart label clipped');}
   for(let i=0;i<labels.length;i++)for(let j=i+1;j<labels.length;j++){const a=labels[i],b=labels[j];assert(!(a.left<b.right&&b.left<a.right&&a.top<b.bottom&&b.top<a.bottom),'Chart labels overlap');}
  }

  const dining=spending.locator('.spending-explorer .business-slice[aria-label^="Dining / drinks"]');
  await dining.dispatchEvent('click');
  const panel=spending.locator('.spending-explorer .business-panel:not([hidden])');
  assert((await panel.innerText()).includes('Coffee'));
  await panel.locator('.category-toggle').click();
  await panel.locator('.expense-breakdown').waitFor();
  assert((await panel.locator('.expense-breakdown').innerText()).includes('dinner'));
  await panel.locator('.category-toggle').click();
  assert(!(await spending.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)),'Spending overflow');
  await spending.locator('.spending-explorer').screenshot({path:path.join(out,'spending-guide-'+width+'.png')});
  // Main totals explain their contributors without cluttering the overview.
  await page.locator('[data-explain=spend]').click();
  await page.locator('.number-dialog h2').waitFor();
  assert((await page.locator('.number-dialog').innerText()).includes('dinner'));
  await page.keyboard.press('Escape');
  const token=await page.evaluate(()=>window.__navigationSentinel=123);
  await page.getByRole('link',{name:'Accounts',exact:true}).click();
  await page.locator('#connect').waitFor({state:'attached'});
  await page.getByRole('link',{name:'Investments',exact:true}).click();
  await page.locator('#overview').waitFor();
  assert(await page.evaluate(()=>window.__navigationSentinel)===token,'Tab switch reloaded document');
  assert(await page.locator('iframe').count()===0);
  await page.locator('[data-explain=portfolio]').click();
  await page.locator('.number-dialog h2').waitFor();
  assert((await page.locator('.number-dialog').innerText()).includes('30,000.00'));
  await page.keyboard.press('Escape');
  await page.locator('[data-explain=cash]').click();
  await page.locator('.number-dialog h2').waitFor();
  assert((await page.locator('.number-dialog').innerText()).includes('3,000.00'));
  await page.keyboard.press('Escape');
  if(width===1440){
   await page.getByRole('link',{name:'Spending',exact:true}).click();
   await page.locator('#budget-settings').click();
   const settings=page.locator('form[action="/budget-settings"]');
   await settings.locator('[name=income]').fill('15000');
   await settings.getByRole('button',{name:'Save targets'}).click();
   await page.waitForFunction(()=>document.querySelector('[data-explain=budget]')?.textContent==='$12000.00');
   await page.getByRole('link',{name:'Investments',exact:true}).click();await page.locator('#overview').waitFor();
   await page.getByRole('link',{name:'Spending',exact:true}).click();
   await page.waitForSelector('[data-explain=budget]');
   assert(await page.locator('[data-explain=budget]').innerText()==='$12000.00','Saved budget became stale after switching tabs');
   await page.goBack();await page.locator('#overview').waitFor();
   assert(await page.evaluate(()=>window.__navigationSentinel)===token,'Saving or history navigation reloaded the document');
  }
  await page.close();
 }
 await browser.close();
 console.log(JSON.stringify({errors,screenshots:out},null,2));if(errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
