// Offline end-to-end checks. Run with Playwright installed and CHROME_BIN
// pointing to a Chromium executable, or use Playwright's bundled Chromium.
'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const local=file=>pathToFileURL(path.join(__dirname,'..',file)).href;

async function test(page){
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  page.setDefaultTimeout(12000);
  const at=id=>page.locator('#'+id);
  const nav=id=>page.locator('[data-page="'+id+'"]').click();
  const language=lang=>page.locator('[data-lang="'+lang+'"]').click();
  const ready=()=>page.waitForFunction(()=>!document.getElementById('save').disabled&&
    document.getElementById('raw').plotInfo?.data?.measurement);
  const preset=async id=>{
    await at('preset').click();
    await page.locator('#presets [data-id="'+id+'"]').click();
    await ready();
  };
  const choose=async(id,value)=>{
    await at(id).selectOption(String(value));
    await ready();
  };
  const enter=async(id,value)=>{
    await at(id).fill(String(value));
    await at(id).press('Enter');
    await ready();
  };
  const read=()=>page.evaluate(()=>{
    const $=id=>document.getElementById(id);
    const data=$('raw').plotInfo.data, m=data.measurement;
    return {s:data.s,dt:data.dt,bits:data.nbit,trial:m.trial,counts:[data.rawMin,data.rawMax],
      plottedDM:$('corrected').plotInfo.g.trial,gate:m.gate,span:m.span,baseline:m.baseline,
      gain:data.gains[0],first:data.rows?.[0]?.[0],clipped:data.clipped};
  });
  const download=async id=>{
    const file=page.waitForEvent('download');
    await at('save').click();await at(id).click();
    const d=await file;
    assert.equal(await d.failure(),null);
    return fs.readFileSync(await d.path());
  };
  // Check actual text painted in exported images as well as the HTML.
  await page.addInitScript(()=>{
    const paint=CanvasRenderingContext2D.prototype.fillText;
    window.pngText=[];window.timeLabels=[];
    CanvasRenderingContext2D.prototype.fillText=function(...args){
      if(this.canvas.width===2880&&this.canvas.height===1380)window.pngText.push(String(args[0]));
      if(this.canvas.id==='temporal'&&String(args[0]).endsWith(' ms'))window.timeLabels.push(String(args[0]));
      return paint.apply(this,args);
    };
  });
  const checkEnglish=async()=>{
    const leaks=await page.evaluate(()=>{
      const messages=[];
      const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      while(walker.nextNode()){
        const n=walker.currentNode;
        if(!n.parentElement.closest('script,style,[data-lang]'))messages.push(n.data);
      }
      for(const key of ['aria-label','aria-valuetext','title','label','placeholder']){
        for(const el of document.querySelectorAll('['+key+']'))messages.push(el.getAttribute(key));
      }
      return messages.filter(s=>/[\u3400-\u9fff]|\b(?:undefined|NaN|Infinity)\b/.test(s)).slice(0,5);
    });
    assert.deepEqual(leaks,[]);
  };
  await page.goto(local('FRB-Lab.html'));await ready();
  assert.equal(await page.locator('html').getAttribute('lang'),'en');
  const initial=await read();
  assert.equal(initial.s.dm_pc_cm3,410);
  assert.ok(Math.abs(initial.span.width-150)<1);
  assert.ok(Math.abs(initial.gate.width-4)<.05);
  assert.ok(Math.abs(parseFloat(await at('sweep').textContent())-263.7)<1);
  await checkEnglish();
  await nav('gallery');
  assert.equal(await page.locator('.cards button').count(),16);
  await checkEnglish();
  await nav('guide');
  for(const lang of ['en','zh-CN']){
    await language(lang);
    assert.equal(await page.locator('#guide .katex').count(),390);
    assert.equal(await page.locator('#guide .katex-error').count(),0);
    assert.ok(await page.evaluate(()=>[...document.querySelectorAll('.contents a')].every(a=>
      document.querySelectorAll(a.hash).length===1)));
    if(lang==='en')await checkEnglish();
  }
  await nav('studio');
  await language('en');
  for(const id of await page.evaluate(()=>Object.keys(FRBPresets))){
    await preset(id);
    const {s,trial,plottedDM,gate}=await read();
    assert.equal(s.event_id,id);
    assert.equal(trial,s.dm_pc_cm3);assert.equal(plottedDM,trial);
    assert.ok(gate,id);await checkEnglish();
  }
  console.log('Both guides and all 16 pulse templates passed.');

  // Check the actual input ranges and number fields, including the controls
  // that only appear for a power law or a multicomponent burst.
  await preset('narrow');
  await choose('nchan',64);
  const values={
    width_ms:3.25,drift_rate:-40,center_freq_mhz:1280,spectral_fwhm_mhz:123,
    spectral_index:-2,spectral_ref_freq_mhz:1175,amplitude:97,dm_pc_cm3:89,trial:88.5,
    scattering_ms:1.25,scattering_index:3.8,depth:.37,bandwidth:17,noise:3.5,baseline:48,
    frequency_min_mhz:1020,frequency_max_mhz:1490,center_shift:-12
  };
  assert.deepEqual((await page.locator('input[type=range]').evaluateAll(list=>list.map(x=>x.id.slice(2)))).sort(),
    Object.keys(values).sort());
  for(const [key,v] of Object.entries(values)){
    if(key==='trial')await at('lock').click();
    if(key==='center_shift')await preset('cascade');
    const range=at('r-'+key);
    assert.ok(await range.isVisible(),key);
    await range.evaluate(e=>{
      e.value=String(+e.value+16);
      for(const kind of ['input','change'])e.dispatchEvent(new Event(kind,{bubbles:true}));
    });
    await ready();
    await enter('v-'+key,v);
    const {s,trial,plottedDM}=await read();
    assert.equal(Number(await at('v-'+key).inputValue()),v,key);
    if(key==='center_shift')assert.deepEqual(s.components.map(c=>c.center_freq_mhz),[1393,1243,1098]);
    else if(key==='trial'){assert.equal(trial,v);assert.equal(plottedDM,v);assert.equal(s.dm_pc_cm3,89);}
    else if(key==='dm_pc_cm3'){assert.equal(s.dm_pc_cm3,v);assert.equal(trial,v);}
    else if(!['depth','bandwidth','noise','baseline'].includes(key)){
      assert.equal(s.components[0][key]??s[key],v,key);
    }
    if(key==='spectral_index')assert.equal(await at('spec').inputValue(),'gaussian_power_law');
    if(key==='depth')assert.notEqual((await read()).gain,1);
    if(key==='frequency_max_mhz'){
      const state=await read(),scene=JSON.parse(await download('scene'));
      assert.equal(scene.display.baseline_counts,48);assert.equal(scene.display.noise_counts,3.5);
      assert.equal(scene.display.bandwidth,17);assert.equal(scene.display.depth,.37);
      assert.equal(scene.display.linked,false);
      await language('zh-CN');
      assert.deepEqual(await read(),state);
      await language('en');assert.deepEqual(await read(),state);
      assert.deepEqual(JSON.parse(await download('scene')),scene);
      await checkEnglish();
    }
  }
  await enter('v-width_ms',8);await enter('v-spectral_fwhm_mhz',198);
  assert.deepEqual((await read()).s.components.map(c=>[c.width_ms,Math.round(c.spectral_fwhm_mhz)]),
    [[8,198],[10,234],[11,210]]);
  await choose('spec','power_law');
  assert.ok(await at('v-spectral_fwhm_mhz').isHidden());
  assert.ok((await read()).s.components.every(c=>c.spectral_fwhm_mhz===null&&c.center_freq_mhz===null));
  await choose('spec','gaussian_power_law');await choose('spec','gaussian');
  assert.equal((await read()).s.components[1].spectral_fwhm_mhz,234);
  assert.equal((await read()).s.components[0].spectral_index,0);
  await at('revert').click();await ready();
  assert.deepEqual((await read()).s.components.map(c=>c.width_ms),[4,5,5.5]);
  await at('shuffle').click();await ready();assert.equal((await read()).s.event_id,'random');
  console.log('All '+Object.keys(values).length+' slider/number pairs, spectral shapes, linking, reset and randomization passed.');

  await page.reload();await ready();
  await enter('v-dm_pc_cm3',0);
  for(const b of [1,2,4,8,16,32,8]){
    await choose('nbit',b);
    const d=await read();
    assert.equal(d.bits,b);assert.ok(d.counts[0]>=0&&d.counts[1]<=2**b-1);
    assert.ok(Math.abs(d.s.amplitude/(2**b-1)-128/255)<1e-10);
    assert.equal(await at('cmax').textContent(),String(2**b-1));
  }
  for(const n of [64,128,256,512,1024,2048,4096,8192,64]){
    await choose('nchan',n);
    assert.equal((await read()).s.channel_count,n);
  }
  await enter('v-width_ms',.4);
  for(const dt of [.049152,.098304,.196608,.0001,.001,.01,.1,.5,1,0]){
    await choose('resolution',dt);const d=await read();
    assert.ok(Math.abs(d.dt-(dt||.4/12))<1e-11);
  }
  await at('fastSetup').click();await ready();
  const fast=await read();
  assert.deepEqual([fast.s.channel_count,fast.dt,fast.bits],[4096,.049152,8]);
  assert.ok(await page.locator('[data-info=grid] .info').isHidden());
  await at('demoSetup').click();await ready();
  assert.equal((await read()).s.channel_count,256);
  await enter('v-dm_pc_cm3',410);
  await at('resolution').selectOption('0.0001');
  await page.locator('#studio.grid-error').waitFor();assert.ok(await at('save').isDisabled());
  await language('zh-CN');assert.match(await at('gridStatus').textContent(),/网格/);
  await language('en');assert.match(await at('gridStatus').textContent(),/Grid/);
  await at('demoSetup').click();await ready();
  await checkEnglish();
  console.log('All bit depths, channel counts, sampling intervals, grid modes and error recovery passed.');
  await page.reload();await ready();
  await at('noisy').uncheck();await ready();
  const quiet=await read();
  await enter('seed',0);assert.equal((await read()).s.random_seed,0);
  assert.deepEqual((await read()).counts,quiet.counts);
  await enter('v-depth',.6);
  const pattern=await read();
  await enter('seed',4294967295);assert.notEqual((await read()).gain,pattern.gain);
  await enter('seed',0);assert.deepEqual(await read(),pattern);
  await at('newSeed').click();await ready();
  assert.equal((await read()).s.random_seed,Number(await at('seed').inputValue()));
  await at('noisy').check();await ready();
  assert.ok(Number(await at('v-noise').inputValue())>0);
  await at('shared').check();await ready();await at('tracks').check();await ready();
  const bounds=await page.evaluate(()=>['raw','corrected'].map(id=>{
    const {lo,hi}=document.getElementById(id).plotInfo.g;
    return [lo,hi];
  }));
  assert.deepEqual(bounds[0],bounds[1]);
  await at('shared').uncheck();await ready();
  for(const button of await page.locator('#studio .expand').all()){
    await button.click();assert.ok(await at('focus').isVisible());
    assert.match(await at('focusUnit').textContent(),/counts/);await page.keyboard.press('Escape');
  }
  await preset('micro');
  const config=JSON.parse((await download('yaml')).toString().replace(/^#.*\n/,''));
  assert.equal(config.signal.event_id,'micro');
  const rows=(await download('samples')).toString().trim().split('\n').map(r=>r.split(','));
  assert.equal(rows.length,config.signal.channel_count+1);
  assert.equal(rows[0][0],'frequency_MHz/time_ms_8bit_counts');
  assert.ok(rows.slice(1).every(r=>r.length===rows[0].length&&
    r.slice(1).every(x=>x!==''&&Number.isInteger(+x)&&+x>=0&&+x<=255)));
  await preset('cascade');await enter('v-spectral_index',-1.5);await enter('v-scattering_ms',2.5);
  await choose('nbit',32);
  for(const lang of ['en','zh-CN']){
    await language(lang);
    await page.evaluate(()=>window.pngText.length=0);
    const png=await download('png');
    assert.equal(png.readUInt32BE(16),2880);assert.equal(png.readUInt32BE(20),1380);
    const labels=(await page.evaluate(()=>window.pngText)).join(' ');
    assert.match(labels,/4294967295/);assert.match(labels,/2\.5 ms/);assert.match(labels,/-1\.5/);
    assert.doesNotMatch(labels,/undefined|NaN|Infinity|linear interpolation|线性插值/);
    if(lang==='en'){
      assert.doesNotMatch(labels,/[\u3400-\u9fff]/);
      assert.match(labels,/Trial DM/);assert.match(labels,/Spectral reference/);
    }else assert.match(labels,/试探 DM/);
  }
  await language('en');await checkEnglish();
  await enter('v-amplitude',1);await choose('nbit',8);
  assert.ok(await at('v-amplitude').evaluate(e=>e.validity.valid));
  await choose('nbit',32);assert.ok(Math.abs((await read()).s.amplitude-1)<1e-12);
  console.log('Noise, scintillation, seed, axis and track controls, zoom and all export formats passed.');

  // A single populated column on a shared axis must survive both the
  // worker projection and the final resize to a narrow browser canvas.
  await page.reload();await ready();await preset('micro');
  await at('noisy').uncheck();await ready();await at('lock').click();
  await enter('v-trial',5000);await at('shared').check();await ready();
  for(const width of [320,390,820,1024,1280]){
    await page.setViewportSize({width,height:865});
    await page.waitForFunction(()=>{
      const canvas=document.getElementById('raw');
      return Math.abs(canvas.width-1.5*canvas.getBoundingClientRect().width)<2;
    });
    const painted=await page.evaluate(()=>{
      const c=document.getElementById('raw'),{L,T,W,H,g,raster,data}=c.plotInfo;
      const dpr=c.width/c.getBoundingClientRect().width;
      const pixels=c.getContext('2d').getImageData((L+1)*dpr,(T+2)*dpr,(W-2)*dpr,(H-4)*dpr).data;
      let red=0;
      for(let i=0;i<pixels.length;i+=4)red=Math.max(red,pixels[i]);
      const cell=raster.image.indexOf(data.rawMax), source=raster.source[cell];
      const box=c.getBoundingClientRect();
      Plots.cursor(c,{clientX:box.left+L+(cell%raster.cols+.5)/raster.cols*W,
        clientY:box.top+T+(Math.floor(cell/raster.cols)+.5)/raster.rows*H});
      return red>100&&cell>=0&&g.image[source]===data.rawMax&&
        c.nextElementSibling.textContent.includes('max '+data.rawMax+' counts');
    });
    assert.ok(painted,'unresolved pulse lost at width '+width);
  }
  await page.setViewportSize({width:1400,height:960});
  await page.reload();await ready();await choose('nchan',64);
  await enter('v-frequency_max_mhz',8000);await enter('v-frequency_min_mhz',7980);
  await enter('v-center_freq_mhz',7991);await enter('v-spectral_fwhm_mhz',1);
  await enter('v-width_ms',.2);await enter('v-dm_pc_cm3',5000);
  await at('noisy').uncheck();await ready();await at('lock').click();
  await enter('v-trial',0);await choose('resolution',.049152);
  const labels=await page.evaluate(()=>window.timeLabels);
  assert.equal(new Set(labels.slice(-3)).size,3);
  assert.ok(labels.slice(-3).every(label=>parseFloat(label)<-8890));
  console.log('Narrow-pulse pixels, cursor and high-offset time ticks passed.');

  await nav('observations');
  const record=()=>page.evaluate(()=>['eventName','eventMeta','fitN','fitR','fitRms'].map(id=>document.getElementById(id).textContent));
  const before=await record();
  await at('difference').check();await at('oneFit').check();await at('nextRecord').click();
  const after=await record();assert.notEqual(after[0],before[0]);
  for(const lang of ['zh-CN','en']){
    await language(lang);assert.deepEqual(await record(),after);
    assert.ok(await at('difference').isChecked());assert.ok(await at('oneFit').isChecked());
    assert.ok(await at('resKey').isVisible());
  }
  await at('previousRecord').click();assert.equal((await record())[0],before[0]);
  await at('toggleCards').click();
  const count=await page.locator('#records button:visible').count();assert.equal(count,23);
  await at('instrumentFilter').selectOption({index:1});
  const filtered=await page.locator('#records button:visible').count();assert.ok(filtered>0&&filtered<count);
  await at('clearFilters').click();await at('recordSearch').fill('no-such-burst');
  await at('restoreRecords').click();await checkEnglish();
  for(const lang of ['en','zh-CN']){
    await language(lang);
    await nav('studio');await ready();
    await page.setViewportSize({width:320,height:580});
    for(const button of await page.locator('#studio [data-info] .info:visible').all()){
      await button.click();
      const valid=await at('infoTip').evaluate(el=>{
        const box=el.getBoundingClientRect();
        return !el.hidden&&box.x>=0&&box.y>=0&&box.right<=innerWidth&&box.bottom<=innerHeight&&
          el.textContent.length>10&&!/undefined|NaN|Infinity/.test(el.textContent);
      });
      assert.ok(valid,await button.getAttribute('aria-label'));await page.keyboard.press('Escape');
    }
    for(const name of ['studio','observations','gallery','guide']){
      await nav(name);
      for(const width of [320,390,768,1024,1280]){
        await page.setViewportSize({width,height:915});
        const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
        assert.ok(overflow<=1,[name,lang,width,overflow].join(' '));
      }
    }
  }
  await page.goto(local('web/index.html'));await ready();
  assert.equal(await page.locator('html').getAttribute('lang'),'en');
  assert.deepEqual(await read(),initial);await checkEnglish();
  console.log('Observation filters, residuals, fits, responsive layout and unbundled page passed.');

  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||undefined});
  try{
    const page=await browser.newPage({offline:true,viewport:{width:1400,height:960}});
    await test(page);
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});

