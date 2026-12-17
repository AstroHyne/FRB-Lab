(() => {
"use strict";
const $=id=>document.getElementById(id), all=sel=>Array.from(document.querySelectorAll(sel));
const {t,components}=FRBLocale;
const fmt=Plots.num, names=Object.keys(FRBPresets), thumb=new Map();
const FAST_STEP=.049152, DEMO_CHANNELS=256;
function setGrid(q,fast){
  q.signal.channel_count=fast?4096:DEMO_CHANNELS;
  q.step=fast?FAST_STEP:0;
}
let scene=FRB.newScene('narrow');
setGrid(scene,false);
let baseline=FRB.clone(scene), shape, showProgress=false;
let data,grids,frame,fullIndex=0,noiseLevel=scene.noise,needData=true,timer;
let worker=null,job=0,viewKey='',exporting=false,working=false;
let sliding=false,settleTimer,previewWorker=null,previewBusy=false,previewQueued=false,gesture=0;
const currentView=()=>scene.trial+'/'+$('shared').checked;
const canReuseRaw=()=>!needData&&!!grids&&!$('shared').checked&&viewKey.endsWith('/false');
const signal=()=>scene.signal, state=()=>scene, intrinsic=()=>shape;
const controls={};
const help={
  observedScale:['实测峰值为 1。实测负值表示读数低于基线，灰色表示缺测。实测图和拟合图共用同一色标。',
      'The observed peak is 1. Negative measurements fall below the baseline. Gray marks missing samples. The observation and model share a color scale.'],
  comparison:['两幅动态谱共用含基线的计数色标。第一幅为原始整数计数，第二幅用线性插值消色散。上方曲线为全频带平均计数。多个时频格落在同一像素时，显示其中的最大计数。拟合使用原始采样网格。',
      'Both spectra use the same count scale, including the baseline. The first shows raw counts and the second uses linear interpolation for dedispersion. The curves show the mean across the band. When several bins share a pixel, its color shows the highest count. Fits use the original sampling grid.'],
  delay:['取拟合频谱的两个半高点，用输入 DM 估算色散使低频信号比高频信号晚到多久。',
      'We use the input DM and the half-maximum frequencies of the fitted spectrum to estimate how much later the lower frequency arrives due to dispersion.'],
  band:['对扣除基线的窗内频谱做单高斯拟合。两个半高点的频率差就是拟合谱宽。漂移、多峰或散射都可能使它偏离输入的高斯谱宽。',
      'We fit a single Gaussian to the baseline-subtracted on-pulse spectrum. The fitted bandwidth is the separation between its half-maximum points. Drift, multiple peaks and scattering can shift this value away from the input Gaussian width.'],
  time:['消色散后，逐时刻对全部频道取平均并扣除基线。虚线为单高斯拟合，阴影为两个半高点之间的脉冲窗。其他脉冲峰或散射拖尾可能落在窗外。',
      'After dedispersion, we average all channels at each time and subtract the baseline. The dashed line is a single Gaussian fit. The shaded on-pulse window spans its half-maximum points. Other peaks or a scattering tail may extend beyond it.'],
  spectrum:['逐频道对同一脉冲窗内的采样点取平均，扣除与时间轮廓相同的基线。虚线为单高斯拟合，阴影为频谱的半高全宽。',
      'We average each channel over the same on-pulse window and subtract the baseline used for the time profile. The dashed line shows a single Gaussian fit. Shading marks its full width at half maximum.'],
  residual:['残余 DM = 输入 DM − 消色散 DM。正值表示低频仍有未校正的色散延迟，负值表示校正过量。',
      'Residual DM equals the input DM minus the trial DM. A positive value leaves a dispersive delay at low frequencies. A negative value means that the correction was too large.'],
  noise:['量化前，每个时频格独立加入均值为 0、标准差为 σ 的高斯噪声。',
      'Before quantization, each time–frequency bin receives an independent Gaussian noise sample with zero mean and standard deviation σ.'],
  seed:['种子决定每个时频格的噪声值，以及开启闪烁时各频道的增益。点击骰子换一组。参数和网格相同时，填回原种子即可复现。噪声和闪烁都关闭时，换种子没有影响。',
      'The seed sets the noise samples and, when scintillation is on, the channel gains. Roll the dice for a new realization. Reuse a seed with the same settings and grid to reproduce the data. With noise and scintillation off, the seed has no effect.'],
  quantization:['先把信号和噪声加到基线 B 上，再截到量程内并取整。改变位数时，A、B 和 σ 按满量程同比缩放。',
      'We add the signal and noise to baseline B, clip to the available range, then round to the nearest integer. Changing the bit depth rescales A, B and σ in proportion to the full-scale count.'],
  grid:['点击“演示”可切换到 256 个频道和自动采样。每个时频格的计数直接由中心时刻和中心频率处的模型值生成。自动采样间隔以最窄分量脉宽的 1/12 为目标，记录较长时会增大。',
      'Demo selects 256 channels and automatic time sampling. Each sample uses the signal at the center of the time and frequency bin. Automatic sampling targets 12 samples across the narrowest pulse FWHM and uses a longer interval for large grids.']
};
const tip=$('infoTip');
const readouts={};
let activeInfo=null,pinned=false;
function closeInfo(){
  if(!activeInfo)return;
  activeInfo.setAttribute('aria-expanded','false');
  activeInfo.removeAttribute('aria-describedby');
  activeInfo=null;pinned=false;tip.hidden=true;
}
function openInfo(button,pin=false){
  closeInfo();
  activeInfo=button;pinned=pin;
  const key=button.parentElement.dataset.info;
  tip.textContent=t(...help[key])+(readouts[key]&&!$('save').disabled?'\n'+readouts[key]:'');
  tip.hidden=false;
  button.setAttribute('aria-expanded','true');
  button.setAttribute('aria-describedby','infoTip');
  positionInfo();
}
function positionInfo(){
  const r=activeInfo.getBoundingClientRect(),gap=8;
  const above=r.top-gap*2,below=window.innerHeight-r.bottom-gap*2;
  tip.style.maxHeight=Math.max(above,below,0)+'px';
  const x=lim(r.left+(r.width-tip.offsetWidth)/2,gap,document.documentElement.clientWidth-tip.offsetWidth-gap);
  const y=above>=below||above>=tip.offsetHeight?r.top-gap-tip.offsetHeight:r.bottom+gap;
  tip.style.left=x+'px';tip.style.top=Math.max(gap,y)+'px';
}
for(const heading of all('[data-info]')){
  const button=document.createElement('button');
  button.className='info';button.type='button';
  button.innerHTML='<svg aria-hidden="true"><use href="#infoIcon"/></svg>';

  button.setAttribute('aria-expanded','false');
  button.setAttribute('aria-controls','infoTip');
  button.onpointerenter=e=>{if(e.pointerType==='mouse'&&!pinned)openInfo(button);};
  button.onpointerleave=()=>{if(activeInfo===button&&!pinned&&!button.matches(':focus-visible'))closeInfo();};
  button.onfocus=()=>{if(button.matches(':focus-visible'))openInfo(button);};
  button.onblur=()=>{if(activeInfo===button)closeInfo();};
  button.onclick=()=>activeInfo===button&&pinned?closeInfo():openInfo(button,true);
  heading.append(button);
}
document.addEventListener('click',e=>{if(!e.target.closest('.info'))closeInfo();});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeInfo();});
function repositionInfo(){
  if(!activeInfo)return;
  // Keyboard focus may scroll the button into view after the focus event.
  const r=activeInfo.getBoundingClientRect();
  if((pinned||activeInfo.matches(':focus-visible'))&&r.bottom>0&&r.top<innerHeight)positionInfo();
  else closeInfo();
}
window.addEventListener('scroll',repositionInfo,{passive:true});
window.addEventListener('resize',repositionInfo);
function toast(msg){
  $('toast').textContent=msg;$('toast').hidden=false;
  clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,3200);
}
function closeMenus(){
  for(const [id,menu] of [['preset','presets'],['save','saveOptions']]){
    $(id).setAttribute('aria-expanded','false');$(menu).hidden=true;
  }
}
for(const [id,menu] of [['preset','presets'],['save','saveOptions']]){
  $(id).onclick=()=>{
    const open=$(menu).hidden;closeMenus();$(menu).hidden=!open;
    $(id).setAttribute('aria-expanded',String(open));
    if(open&&id==='preset')buildGallery();
  };
}
document.addEventListener('click',e=>{if(!e.target.closest('.menu'))closeMenus();});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenus();});
function navigate(id) {
  closeMenus();closeInfo();
  $('toast').hidden=true;
  for(const b of all('nav button')){
    if(b.dataset.page===id)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
    $(b.dataset.page).hidden=b.dataset.page!==id;
  }
  if(id==='gallery')buildGallery();
  if(id==='guide')showGuide();
  if(id==='observations')Observations.show();
  if(id==='studio')request(false);
  window.scrollTo(0,0);
}
function showGuide(){
  const lang=document.documentElement.lang;
  if($('guide').lang===lang)return;
  $('guide').innerHTML=FRBGuides[lang];
  $('guide').lang=lang;
}
function infoLabels(){
  for(const button of all('[data-info] .info')){
    const label=button.parentElement.dataset.info==='grid'?t('观测网格'):button.parentElement.textContent;
    button.setAttribute('aria-label',t(label+'说明','About '+label));
  }
}
function switchLanguage(lang){
  if(lang===document.documentElement.lang)return;
  closeInfo();closeMenus();$('toast').hidden=true;
  tip.textContent=$('toast').textContent='';
  for(const cursor of all('.cursor')){cursor.hidden=true;cursor.textContent='';}
  $('focus').querySelector('h2').textContent=$('focusUnit').textContent='';
  FRBLocale.set(lang);
  // Relabel existing controls without restoring template defaults, drawing
  // another noise realization or invalidating a computation in flight.
  for(const control of Object.values(controls)){control.rename();control.sync();}
  labelWidths();syncLink();refreshTitle();
  describeGrid(FRB.plan(scene));
  status(...lastStatus);
  if(thumb.size)buildGallery();
  if($('guide').lang)showGuide();
  Observations.localize();
  infoLabels();
  if(data&&grids&&!working&&!needData&&viewKey===currentView())draw();
}
for(const b of all('[data-lang]'))b.onclick=()=>switchLanguage(b.dataset.lang);
for(const b of all('nav button')) b.onclick=()=>navigate(b.dataset.page);
function title(){return t(FRBPresets[scene.id]?.title||'随机模板');}
function refreshTitle(){
  $('name').textContent=title();
  for(const e of all('#presets button'))e.setAttribute('aria-pressed',String(e.dataset.id===scene.id));
}
function load(q){
  // Receiver settings stay in effect when comparing different templates.
  FRB.setBits(q,scene.nbit);
  for(const key of ['noise','baseline'])q[key]=scene[key];
  // Automatic sampling adapts to the new template, including microsecond bursts.
  q.step=scene.step;
  for(const k of ['channel_count','frequency_min_mhz','frequency_max_mhz'])q.signal[k]=signal()[k];
  scene=q;baseline=FRB.clone(q);if(q.noise)noiseLevel=q.noise;
  sync();navigate('studio');request(true);
}
function buildGallery(){
  if($('single').childElementCount&&$('single').lang===document.documentElement.lang)return;
  $('single').lang=document.documentElement.lang;
  for(const id of ['single','multiple','presets'])$(id).replaceChildren();
  const reading={
    narrow:['信号集中在 1250 MHz 附近。脉宽 4 ms，谱宽 150 MHz。',
      'A single pulse centered at 1250 MHz, with a temporal FWHM of 4 ms and a spectral FWHM of 150 MHz.'],
    P01:['信号集中在 1250 MHz 附近。脉宽 2 ms，谱宽 50 MHz。',
      'A 2 ms pulse centered at 1250 MHz with a spectral FWHM of 50 MHz.'],
    P02:['谱中心降至 1125 MHz，亮斑靠下。',
      'The spectral peak moves to 1125 MHz, in the lower half of the band.'],
    P03:['谱中心升至 1375 MHz，亮斑靠上。',
      'The spectral peak moves to 1375 MHz, in the upper half of the band.'],
    P04:['与 50 MHz 高斯谱相比，亮斑沿频率方向展宽，脉宽仍为 2 ms。',
      'The spectral FWHM increases from 50 to 150 MHz while the pulse width stays at 2 ms.'],
    P05:['所有频道的本征峰高相同。',
      'The intrinsic peak is the same in every channel.'],
    P06:['信号集中在 1250 MHz 附近。散射使脉冲在峰后向右拖尾。',
      'Emission is concentrated near 1250 MHz. Scattering produces a tail after the peak.'],
    P07:['低频晚到，漂移率 −20 MHz/ms。预设谱宽 50 MHz。',
      'Lower frequencies arrive later. The drift rate is −20 MHz/ms and the intrinsic spectral FWHM is 50 MHz.'],
    rise:['高频晚到，漂移率 +18 MHz/ms。预设谱宽 400 MHz。',
      'Higher frequencies arrive later. The drift rate is +18 MHz/ms and the intrinsic spectral FWHM is 400 MHz.'],
    tilted:['消色散后各频道同时达峰。谱指数 α = −2，1000 MHz 的本征峰高是 1500 MHz 的 2.25 倍。',
      'The channels peak together after dedispersion. With α = −2, the intrinsic peak at 1000 MHz is 2.25 times that at 1500 MHz.'],
    tail:['整个频带都有脉冲。各频道本征峰高相同，散射使低频的峰更低、拖尾更长。',
      'All channels start with the same intrinsic peak. Scattering lowers the peak and lengthens the tail at low frequencies.'],
    P08:['两个分量相隔 4 ms，后一个峰较低。',
      'Two components arrive 4 ms apart. The second peak is weaker.'],
    cascade:['三个亮斑依次向右下排列，各自也向下漂移。',
      'Three sub-bursts appear at progressively lower frequencies. Each also drifts downward.'],
    train:['五个脉冲等间隔排列，间隔为 5 ms。',
      'Five pulses arrive at regular intervals of 5 ms.'],
    micro:['三个分量的本征脉宽为 4、2、5 μs。',
      'Three sub-bursts have intrinsic widths of 4, 2 and 5 μs.'],
    patches:['多个窄带分量分布在不同频段。',
      'Several narrowband components occupy different parts of the band.']
  };
  const makeLabel=t=>{const el=document.createElement('div');el.textContent=t;$('presets').append(el);};
  for(const group of ['single','multiple']){
    makeLabel(t(group==='single'?'单分量':'多分量'));
    for(const id of names.filter(n=>(group==='single')===(FRBPresets[n].signal.components.length===1))){
      const {title,signal:s}=FRBPresets[id], label=t(title);
      let canvas=thumb.get(id);
      if(!canvas){
        canvas=document.createElement('canvas');canvas.width=492;canvas.height=250;
        Plots.thumbnail(canvas,id);thumb.set(id,canvas);
      }
      const button=document.createElement('button');button.append(canvas);
      const heading=document.createElement('strong');heading.textContent=label;button.append(heading);
      const sub=document.createElement('small');
      sub.textContent='DM '+s.dm_pc_cm3+' pc cm⁻³   ·   '+components(s.components.length);
      button.append(sub);
      if(reading[id]){
        const note=document.createElement('small');note.textContent=t(...reading[id]);button.append(note);
      }
      button.onclick=()=>load(FRB.newScene(id));$(group).append(button);
      const pick=document.createElement('button'),mini=document.createElement('canvas');
      mini.width=82;mini.height=48;mini.getContext('2d').drawImage(canvas,0,0,82,48);
      pick.dataset.id=id;pick.append(mini,document.createTextNode(label));
      pick.onclick=button.onclick;$('presets').append(pick);
    }
  }
  refreshTitle();
}
// Enter widths in physical units. The first component is the reference,
// and every edit preserves the template's original ratios without drift.
function updateShape(){
  const parts=signal().components, multi=parts.length>1;
  const first=baseline.signal.components[0];
  parts.forEach((c,i)=>{
    const base=baseline.signal.components[i];
    c.width_ms=shape.width_ms*(base.width_ms/first.width_ms);
    c.drift_rate=shape.drift_rate;
    c.spectral_model=shape.spectral_model;
    c.spectral_index=shape.spectral_index;
    c.spectral_ref_freq_mhz=shape.spectral_ref_freq_mhz;
    const power=c.spectral_model==='power_law';
    c.center_freq_mhz=power?null:multi?base.center_freq_mhz+shape.center_shift:shape.center_freq_mhz;
    const ratio=multi?base.spectral_fwhm_mhz/first.spectral_fwhm_mhz:1;
    c.spectral_fwhm_mhz=power?null:shape.spectral_fwhm_mhz*ratio;
  });
  $('spec').value=shape.spectral_model;
  const power=shape.spectral_model==='power_law';
  controls.center_freq_mhz.box.hidden=multi||power;
  controls.center_shift.box.hidden=!multi||power;
  controls.spectral_fwhm_mhz.box.hidden=power;
  controls.spectral_ref_freq_mhz.box.hidden=shape.spectral_model==='gaussian';
  labelWidths();
}
function labelWidths(){
  const parts=signal().components;
  for(const key of ['width_ms','spectral_fwhm_mhz']){
    const {box,label,unit,rename}=controls[key];
    const distinct=parts.some(c=>c[key]!==parts[0][key]);
    const name=distinct?(key==='width_ms'?'首分量脉宽 FWHM':'首分量谱宽 FWHM'):label;
    rename(name);
    const rest=box.querySelector('small');
    rest.hidden=!distinct;
    rest.textContent=distinct?t('其余分量 ','Other components ')+parts.slice(1).map(c=>fmt(c[key],5)).join(t('、',', '))+' '+unit:'';
  }
}
function request(recalc=true){
  needData=needData||recalc;
  if(needData||viewKey!==currentView()){
    // A changed recording invalidates a running job, but an idle pool can be reused.
    if(worker&&((needData&&working)||exporting)){
      worker.terminate();worker=null;working=exporting=false;needData=true;
    }
    status('',false,true);
  }
  if(!frame)frame=requestAnimationFrame(render);
}
function finishSlide(){
  clearTimeout(settleTimer);
  if(!sliding)return;
  gesture++;
  sliding=previewQueued=false;
  request(false);
}
function preview(){
  if(previewBusy){previewQueued=true;return;}
  if(!previewWorker){
    try{previewWorker=FRB.createWorker('preview');}catch{return;}
    previewWorker.onmessage=({data:msg})=>{
      previewBusy=false;
      if(!sliding)return;
      if(!msg.error&&msg.job===gesture&&(needData||viewKey!==currentView())){
        // Never use sampled rows for fitted readouts, the cursor or export.
        const limits=Plots.limits(msg.summary);
        $('beforeDM').textContent='DM '+msg.summary.s.dm_pc_cm3+' pc cm⁻³';
        $('afterDM').textContent='DM '+msg.grids[1].trial+' pc cm⁻³';
        ['raw','corrected'].forEach((id,i)=>{
          if(!msg.grids[i])return;
          Plots.panel($(id),msg.summary,msg.grids[i],limits,$('tracks').checked,i);
          $(id).plotInfo=null;
          $(id).nextElementSibling.hidden=true;
        });
      }
      if(previewQueued)preview();
    };
    previewWorker.onerror=()=>{
      previewWorker.terminate();previewWorker=null;previewBusy=previewQueued=false;
    };
  }
  previewQueued=false;previewBusy=true;
  previewWorker.postMessage({job:gesture,scene,shared:$('shared').checked,reuseRaw:canReuseRaw()});
}
function lim(x,a,b){return Math.max(a,Math.min(b,x));}
function slider(id,owner,key,label,unit,min,max,step,mode='linear'){
  const box=document.createElement('div');
  box.className='control';
  box.innerHTML='<label for="v-'+key+'"></label><input id="v-'+key+
    '" type="number"><span class="unit">'+unit+'</span><input type="range" id="r-'+key+'">';
  $(id).append(box);
  const [number,range]=box.querySelectorAll('input');
  const count=unit==='counts',widthControl=key==='width_ms'||key==='spectral_fwhm_mhz';
  const defaults={min,max,step};
  range.min=0;range.max=2000;range.step=1;number.step=step;
  function rename(name=label){
    const value=t(name);
    box.querySelector('label').textContent=value;
    number.setAttribute('aria-label',value+t('数值',' value'));
    range.setAttribute('aria-label',value);
  }
  rename();
  const c={box,number,range,label,unit,rename};
  if(widthControl){
    const rest=document.createElement('small');rest.className='other-widths';box.append(rest);
  }
  controls[key]=c;
  const pos=x=>mode==='shift' ? .5+.5*Math.sign(x)*Math.cbrt(x/(x<0?min:max)):
     mode==='log'?Math.log(x/min)/Math.log(max/min):
     mode==='root'?Math.sqrt((x-min)/(max-min)):(x-min)/(max-min);
  const value=x=>mode==='shift'?(2*x-1)**3*(x<.5?-min:max):
    mode==='log'?min*(max/min)**x:mode==='root'?min+(max-min)*x*x:min+(max-min)*x;
  c.sync=()=>{
    if(widthControl){
      // Keep the original 0.1–10x slider range for multi-component templates.
      const parts=baseline.signal.components;
      if(parts.length>1){
        min=parts[0][key]/10;max=parts[0][key]*10;
        step=Math.min(defaults.step,min/100);
        number.step='any';
      }else{
        ({min,max,step}=defaults);
        number.step=step;
      }
    }
    if(count) {
      max=2**scene.nbit-1;
      // Keep the same positive lower bound as a fraction of full scale.
      min=key==='amplitude'?max/(2**32-1):0;
      step=scene.nbit<4 ? .001 : scene.nbit<8 ? .01 : scene.nbit<=12 ? .1 : 1;
      number.step='any';
    }
    const v=owner()[key];
    const disabled=v===null;
    number.disabled=range.disabled=disabled;
    number.min=min;number.max=max;
    number.value=v===null?'':count?fmt(v,scene.nbit===32?10:6):key==='scattering_ms'?fmt(v,5):v;
    if(count&&number.valueAsNumber<min)number.min=number.value;
    number.placeholder='—';
    const p=v===null?0:lim(pos(v),0,1);
    range.value=Math.round(2000*p);range.style.setProperty('--pct',100*p+'%');
    range.setAttribute('aria-valuetext',v===null?t('不适用','Not applicable'):number.value+' '+unit);
  };
  function set(x){
    if(!Number.isFinite(x))return c.sync();
    x=lim(x,min,max);
    if(key==='scattering_ms')x=Number(x.toFixed(4));
    if(key==='drift_rate'&&Math.abs(x)<0.1)x=0;
    if(key==='frequency_min_mhz')x=Math.min(signal().frequency_max_mhz-20,x);
    if(key==='frequency_max_mhz')x=Math.max(signal().frequency_min_mhz+20,x);
    if(key==='center_shift') {
      const centers=baseline.signal.components.map(c=>c.center_freq_mhz);
      x=lim(x,100-Math.min(...centers),8000-Math.max(...centers));
    }
    owner()[key]=x;
    if(owner===intrinsic){
      if(key==='spectral_index'&&x!==0&&shape.spectral_model==='gaussian')shape.spectral_model='gaussian_power_law';
      updateShape();
    }
    if(scene.linked && (key==='dm_pc_cm3'||key==='trial')){
      // Changing either end changes the source array as well as the trial shift.
      signal().dm_pc_cm3=scene.trial=x;
      controls.dm_pc_cm3.sync();
      controls.trial.sync();
      request();
      return;
    }
    if(key==='noise'){$('noisy').checked=x>0;if(x>0)noiseLevel=x;}
    c.sync();request(key!=='trial');
  }
  range.oninput=()=>{
    sliding=true;
    clearTimeout(settleTimer);
    settleTimer=setTimeout(finishSlide,120);
    const v=value(Number(range.value)/2000);
    const dx=mode==='log'||mode==='root'?Math.max(step,10**(Math.floor(Math.log10(Math.abs(v)||1))-2)):step;
    set(Number((Math.round(v/dx)*dx).toFixed(6)));
  };
  range.onchange=finishSlide;
  number.onchange=()=>set(number.valueAsNumber);
  number.onkeydown=e=>{if(e.key==='Enter')number.blur();};
  number.onfocus=()=>number.select();
}
slider('medium',signal,'dm_pc_cm3','输入 DM','pc cm⁻³',0,5000,.01,'root');
slider('medium',state,'trial','消色散 DM','pc cm⁻³',0,5000,.01,'root');
slider('medium',signal,'scattering_ms','散射时标 τ','ms',0,50,.0001,'root');
slider('medium',signal,'scattering_index','散射指数 β','',0,6,.1);
slider('pulse',intrinsic,'width_ms','本征脉宽 FWHM','ms',.001,80,.001,'log');
slider('pulse',intrinsic,'drift_rate','本征漂移率','MHz/ms',-200,200,.1);
slider('spectral',intrinsic,'center_freq_mhz','高斯中心频率','MHz',100,8000,1,'log');
slider('spectral',intrinsic,'center_shift','谱中心整体平移','MHz',-1400,6900,1,'shift');
slider('spectral',intrinsic,'spectral_fwhm_mhz','高斯谱宽 FWHM','MHz',1,4000,1,'log');
slider('spectral',intrinsic,'spectral_index','谱指数 α','',-8,8,.1);
slider('spectral',intrinsic,'spectral_ref_freq_mhz','谱参考频率','MHz',100,8000,1,'log');
slider('grid',signal,'frequency_min_mhz','频带下限','MHz',100,7980,1,'log');
slider('grid',signal,'frequency_max_mhz','频带上限','MHz',120,8000,1,'log');
slider('emitter',signal,'amplitude','模板振幅 A','counts',0,255,.1);
slider('pedestal',state,'baseline','背景基线 B','counts',0,255,.1);
slider('receiver',state,'noise','噪声标准差 σ','counts',0,255,.1,'root');
slider('screen',state,'depth','闪烁调制深度','',0,1,.01);
slider('screen',state,'bandwidth','闪烁带宽','MHz',.1,1000,.1,'log');
function syncLink(){
  $('lock').setAttribute('aria-pressed',String(scene.linked));
  $('lock').querySelector('span').textContent=t(scene.linked?'DM 联动':'DM 独立');
  $('lock').title=scene.linked?
    t('调整任意一项，两项同步。点击切换为独立调节。','Adjust either DM to update both. Click to set them independently.'):
    t('两项独立。点击以输入 DM 为准恢复联动。','The DMs are independent. Click to link them using the input DM.');
}
function changeDepth(bits){
  noiseLevel*=FRB.setBits(scene,bits);
  $('nbit').value=bits;
  for(const key of ['amplitude','baseline','noise']) controls[key].sync();
}
$('nbit').onchange=()=>{changeDepth(+$('nbit').value);request();};
function chooseGrid(fast){
  setGrid(scene,fast);
  if(fast){
    signal().frequency_min_mhz=1000;
    signal().frequency_max_mhz=1500;
    controls.frequency_min_mhz.sync();controls.frequency_max_mhz.sync();
    changeDepth(8);
  }
  $('nchan').value=signal().channel_count;
  $('resolution').value=scene.step;
  request();
}
$('fastSetup').onclick=()=>chooseGrid(true);
$('demoSetup').onclick=()=>chooseGrid(false);
function sync(){
  const s=signal(), first=s.components[0];
  shape={...first,center_shift:0,
    center_freq_mhz:first.center_freq_mhz??(s.frequency_max_mhz+s.frequency_min_mhz)/2,
    spectral_fwhm_mhz:first.spectral_fwhm_mhz??150};
  $('noisy').checked=scene.noise>0;
  $('nbit').value=scene.nbit;
  $('nchan').value=s.channel_count;$('seed').value=s.random_seed;$('resolution').value=scene.step;
  syncLink();updateShape();
  for(const c of Object.values(controls))c.sync();
  // The selector shows the template, even after changing the propagation.
  const mini=$('spark'), preview=thumb.get(scene.id);
  if(preview)mini.getContext('2d').drawImage(preview,0,0,mini.width,mini.height);
  else Plots.thumbnail(mini,scene.id,baseline);
  refreshTitle();
}
$('spec').onchange=e=>{
  shape.spectral_model=e.target.value;
  if(shape.spectral_model==='gaussian')shape.spectral_index=0;
  updateShape();controls.spectral_index.sync();request();
};
$('lock').onclick=()=>{
  scene.linked=!scene.linked;
  if(scene.linked)scene.trial=signal().dm_pc_cm3;
  syncLink();controls.trial.sync();request(false);
};
$('shared').onchange=$('tracks').onchange=()=>request(false);
$('noisy').onchange=()=>{scene.noise=$('noisy').checked?noiseLevel:0;controls.noise.sync();request();};
$('nchan').onchange=()=>{signal().channel_count=+$('nchan').value;request();};
$('resolution').onchange=()=>{scene.step=+$('resolution').value;request();};
$('seed').onchange=()=>{
  const seed=$('seed').valueAsNumber;
  if(!Number.isFinite(seed)){$('seed').value=signal().random_seed;return;}
  signal().random_seed=Math.round(lim(seed,0,4294967295));
  $('seed').value=signal().random_seed;request();
};
$('newSeed').onclick=()=>{$('seed').value=Math.floor(Math.random()*4294967296);$('seed').onchange();};
$('revert').onclick=()=>{scene=FRB.clone(baseline);noiseLevel=scene.noise||4*(2**scene.nbit-1)/255;
  $('shared').checked=$('tracks').checked=false;sync();request();toast(t('已恢复初始场景','Initial settings restored'));};
$('shuffle').onclick=()=>{
  const pick=a=>a[Math.floor(Math.random()*a.length)], rand=(a,b)=>+(a+Math.random()*(b-a)).toFixed(2);
  const q=FRB.newScene('cascade'), s=q.signal;
  q.id='custom';s.event_id='random';q.trial=s.dm_pc_cm3=Math.floor(rand(25,280));s.random_seed=Math.floor(Math.random()*4294967296);
  const start=rand(1090,1410),n=pick([1,2,3,4,5,6]),forward=Math.random()>.55?1:-1;
  const drift=pick([0,0,0,-22,-36,30,50]);
  s.components=Array.from({length:n},(_,i)=>({...FRB.clone(s.components[0]),time_offset_ms:rand(4,8)*i,
    center_freq_mhz:Math.round(lim(start+forward*i*rand(45,80),1030,1470)),
    width_ms:rand(1.1,7),spectral_fwhm_mhz:Math.floor(rand(25,250)),relative_amplitude:rand(.35,1.3),
    drift_rate:drift}));
  s.scattering_ms=pick([0,0,0,rand(.5,4)]);
  q.depth=pick([0,0,.15,.43,.72]);
  load(q);
};
function describeGrid({s,n,dt,fits}){
  const nf=s.channel_count,df=(s.frequency_max_mhz-s.frequency_min_mhz)/nf;
  const delta=Plots.interval(dt),band=s.frequency_min_mhz===1000&&s.frequency_max_mhz===1500;
  const fastTime=[FAST_STEP,.098304,.196608].includes(scene.step);
  const fastChannels=[1024,2048,4096,8192].includes(nf);
  const unsupported=nf===8192&&scene.step===FAST_STEP;
  const fast=band&&scene.nbit===8&&fastTime&&fastChannels&&!unsupported;
  const reference=fast&&nf===4096&&scene.step===FAST_STEP;
  const demo=nf===DEMO_CHANNELS&&!scene.step;
  const mode=t(reference?'FAST 观测配置':fast?'FAST 终端配置':'演示');
  $('gridMode').textContent=mode;
  const gridHelp=document.querySelector('[data-info="grid"] .info');
  if(fast&&activeInfo===gridHelp)closeInfo();
  gridHelp.hidden=fast;
  $('sampling').textContent=mode+'  ·  '+nf+t(' 频道',' channels')+'  ·  '+delta+'  ·  '+scene.nbit+' bit';
  $('gridInfo').textContent=nf+' × '+n.toLocaleString();
  $('channelWidth').textContent=df<1?fmt(df*1000,7)+' kHz':fmt(df,7)+' MHz';
  $('gridStep').textContent=delta;
  $('gridRate').textContent=fmt(1/dt,6)+' kHz';
  $('deltaT').textContent=delta;
  $('timeSpan').textContent=fmt(n*dt,6)+' ms';
  $('fastSetup').setAttribute('aria-pressed',String(reference));
  $('demoSetup').setAttribute('aria-pressed',String(demo));
  let note=unsupported?t('FAST 的 8192 频道模式可选 98.304 或 196.608 μs。','For 8192 FAST channels, choose 98.304 or 196.608 μs.'):'';
  if(!fits)note=t('超出单次计算上限（25 万个时间格、1.6 亿个时频格）。请增大采样间隔、减少频道或选择“演示”。','Grid limit exceeded (250,000 time bins or 160 million samples). Increase the time interval, use fewer channels or select Demo.');
  $('gridNote').textContent=note;
  $('gridNote').hidden=!note;
  $('codeRange').textContent=scene.nbit+' bit · 0–'+(2**scene.nbit-1)+' counts';
}
const statusLabels={
  raw:['生成原始计数','Generating counts'],profile:['正在计算消色散轮廓','Dedispersing'],
  csv:['生成 CSV','Preparing CSV'],redraw:['正在更新动态谱','Updating spectra'],
  failed:['计算未完成，请减少频道数或选择“演示”。','Calculation failed. Use fewer channels or select Demo.'],
  large:['网格过大。请在观测网格中增大采样间隔或减少频道数。','Grid too large. Increase the sample interval or reduce the channel count.']
};
let lastStatus=[];
function status(key='',error=false,pending=false,percent){
  lastStatus=[key,error,pending,percent];
  const message=key?t(...statusLabels[key])+(percent===undefined?'':' '+percent+'%'):'';
  const disabled=pending||!!message;
  if($('save').disabled===disabled&&$('gridStatus').textContent===message)return;
  $('gridStatus').textContent=message;
  $('gridStatus').hidden=!message;
  $('gridProgress').textContent=error?t('未生成','No data'):message;
  $('studio').classList.toggle('grid-error',error);
  $('save').disabled=disabled;
  for(const b of all('#saveOptions button,#studio .expand'))b.disabled=disabled;
}
function attachWorker(){
  const current=FRB.createWorker();
  current.onmessage=({data:msg})=>{
    if(current!==worker || msg.job!==job)return;
    if(msg.error){current.onerror();return;}
    if(msg.generated!==undefined){
      if(!sliding && viewKey===currentView()){
        if(msg.generated===100)status('profile');else status('raw',false,true,msg.generated);
      }
    }else if(msg.progress!==undefined){
      status('csv',false,true,Math.floor(msg.progress*100));
    }else if(msg.file){
      save(msg.file,'frb-raw-'+scene.nbit+'bit.csv');
      exporting=false;status();
    }else{
      working=false;
      if(!msg.grids[0])msg.grids[0]=grids[0];
      data=msg.summary;grids=msg.grids;
      if(viewKey!==currentView()){request(false);return;}
      status();draw();
    }
  };
  current.onerror=()=>{
    if(current!==worker)return;
    current.terminate();worker=null;data=grids=null;working=exporting=false;needData=true;
    status('failed',true);
  };
  return current;
}
function render(){
  frame=0;
  const fresh=needData, key=currentView();
  const shared=$('shared').checked, trial=scene.trial;
  const plan=fresh?FRB.plan(scene):null;
  const fine=fresh?plan.s.channel_count>DEMO_CHANNELS||plan.dt<plan.autoStep:showProgress;
  const large=fresh?plan.cells>600000||fine:!!worker;
  if(sliding && large && (fresh||key!==viewKey)){
    if((!plan || plan.fits)&&typeof Worker!=='undefined')preview();
    return;
  }
  if(working||exporting)return;
  if(fresh){
    needData=false;data=null;grids=null;viewKey='';exporting=false;
    showProgress=fine;
    describeGrid(plan);
    if(!plan.fits){
      if(worker){worker.terminate();worker=null;}
      needData=true;
      status('large',true);
      return;
    }
    if(!large&&worker){worker.terminate();worker=null;}
    if(!worker&&large&&typeof Worker!=='undefined'){
      try{worker=attachWorker();}catch{worker=null;}
    }
    if(!worker)data=FRB.generate(scene);
  }
  if(key!==viewKey){
    const reuseRaw=canReuseRaw();
    viewKey=key;
    if(worker){
      working=true;
      status(showProgress?(fresh?'raw':'redraw'):'',false,true,fresh?0:undefined);
      worker.postMessage({job:++job,scene:fresh?scene:null,trial,shared,reuseRaw,showProgress});
      return;
    }
    if(!data)return;
    const next=FRB.project(data,trial,shared,reuseRaw);
    if(reuseRaw)next[0]=grids[0];
    grids=next;
  }
  if(data&&grids){status();draw();}
}
function draw(){
  const s=data.s,df=(s.frequency_max_mhz-s.frequency_min_mhz)/s.channel_count;
  const m=data.measurement,{gate,span}=m;
  const timeView=FRB.bounds(s,scene.trial);
  const limits=Plots.limits(data);
  $('beforeDM').textContent='DM '+s.dm_pc_cm3+' pc cm⁻³';
  $('afterDM').textContent='DM '+scene.trial+' pc cm⁻³';
  $('cmin').textContent=limits[0];$('cmax').textContent=limits[1];
  $('rawRange').textContent=data.rawMin+'–'+data.rawMax+' counts';
  $('clipCount').textContent=data.clipped.toLocaleString()+' / '+(data.n*data.freq.length).toLocaleString();
  const duration=ms=>ms>=1000?fmt(ms/1000,5)+' s':ms>0&&ms<.01?fmt(ms*1000,5)+' μs':fmt(ms,5)+' ms';
  const residual=s.dm_pc_cm3-scene.trial;
  $('sweep').textContent=span?duration(FRB.delay(span.low,s.dm_pc_cm3,span.high)):'—';
  $('span').textContent=span?fmt(span.width,5)+' MHz':'—';
  $('residual').textContent=(residual>0?'+':'')+fmt(residual,6)+' pc cm⁻³';
  $('timeWidth').textContent=gate?'FWHM '+duration(gate.width):t('未定窗','No window');
  const scale=gate&&gate.width<.1?1000:1;
  const precision=gate?Plots.axisDigits(gate.low,gate.high,1,5):5;
  $('gateInfo').textContent=gate?
    t('脉冲窗 ','Window ')+fmt(gate.low*scale,precision)+t(' 至 ',' to ')+fmt(gate.high*scale,precision)+(scale===1?' ms':' μs')+' · '+gate.count+t(' 个采样点',gate.count===1?' sample':' samples'):
    m.baseline===null?t('没有可用的背景采样点。请减小采样间隔。','No background samples. Reduce the sampling interval.'):
    !m.profile?t('各频道共同覆盖的时间太短。请检查消色散 DM。','The channels overlap too briefly. Check the trial DM.'):
    m.candidate===false?t('当前消色散 DM 下未达到候选信噪比阈值 8。','The signal falls below the S/N threshold of 8 at this trial DM.'):
    !m.timeFit?t('未能拟合出脉冲峰。','No pulse peak could be fitted.'):
    m.timeFit.width<1?t('脉宽小于一个采样间隔。','The pulse is narrower than one time bin.'):
    t('时间轮廓的半高点超出记录范围。','The record misses at least one half-maximum point.');
  $('channelCount').textContent=gate?s.channel_count+t(' 个频道',' channels'):t('无脉冲窗','No window');
  $('spanInfo').textContent=span?
    t('半高点 ','Half maximum at ')+fmt(span.low,7)+t(' 和 ',' and ')+fmt(span.high,7)+' MHz':
    !gate?t('无法确定脉冲窗，暂不计算频谱。','The spectrum requires an on-pulse window.'):
    !m.spectralFit?t('未能拟合出谱峰。','No spectral peak could be fitted.'):
    m.spectralFit.width<1?t('谱宽小于一个频道间隔，无法估算时延。','The fitted width is less than one channel. No delay estimate is available.'):
    t('频带内未测全两个半高点，无法估算时延。','The band misses at least one half-maximum point. No delay estimate is available.');
  readouts.time=readouts.spectrum=m.baseline===null?'':
    t('两图共用原始记录两端背景区的平均值 '+fmt(m.baseline,6)+' counts 作为基线。',
      'Both plots subtract the mean of the background samples at the two ends of the raw record ('+fmt(m.baseline,6)+' counts).');
  if(gate&&m.candidate===null)readouts.time+=t('噪声无法估计，未做信噪比筛选。',' The noise level was indeterminate, so the S/N test was skipped.');
  readouts.band=span?fmt(span.high,8)+' − '+fmt(span.low,8)+' ≈ '+$('span').textContent:$('spanInfo').textContent;
  readouts.delay=span?t('输入 DM 为 '+s.dm_pc_cm3+' pc cm⁻³，'+$('spanInfo').textContent+'，时延约为 '+$('sweep').textContent+'。',
    'At DM '+s.dm_pc_cm3+' pc cm⁻³, the delay between '+fmt(span.low,7)+' and '+fmt(span.high,7)+' MHz is about '+$('sweep').textContent+'.'):$('spanInfo').textContent;
  if(activeInfo)openInfo(activeInfo,pinned);
  Plots.diagnostic($('temporal'),data,false,timeView);
  Plots.diagnostic($('envelope'),data,true);
  const warnings=[];
  if(data.clipped)warnings.push(data.clipped.toLocaleString()+t(' 个原始样本超出量程，已截断。',data.clipped===1?' sample was clipped.':' samples were clipped.'));
  if(data.peak>0&&data.peak<1)warnings.push(t('量化前信号峰值不足 1 count。','The pre-quantization signal peak is below 1 count.'));
  if(s.components.some(c=>c.width_ms<4*data.dt))warnings.push(t('脉宽不足 4 个时间格。','A pulse spans fewer than four time bins at half maximum.'));
  if(s.components.some(c=>c.spectral_fwhm_mhz&&c.spectral_fwhm_mhz<4*df))warnings.push(t('频谱宽度不足 4 个频道。','A spectral FWHM spans fewer than four channels.'));
  if(scene.depth>0&&scene.bandwidth<df)warnings.push(t('闪烁带宽小于频道间隔。','The scintillation bandwidth is smaller than the channel spacing.'));
  if(s.components.some(c=>{
    const f=lim(c.center_freq_mhz??c.spectral_ref_freq_mhz,data.freq[0],data.freq.at(-2));
    return Math.abs(FRB.delay(f,s.dm_pc_cm3,f+df)-(c.drift_rate?df/c.drift_rate:0))>c.width_ms;
  }))warnings.push(t('相邻频道的到达时差超过脉宽。','The delay between adjacent channels exceeds the pulse width.'));
  if(data.peak<1e-9)warnings.push(t('网格内信号接近零。','The sampled signal is nearly zero.'));
  if(grids.some(g=>g.image.includes(NaN)))warnings.push(t('灰色区域无数据。','Gray marks missing data.'));
  $('warnings').textContent=warnings.join(' ');$('warnings').hidden=!warnings.length;
  ['raw','corrected'].forEach((id,i)=>Plots.panel($(id),data,grids[i],limits,$('tracks').checked,i));
  if($('focus').open)drawFocus();
  if(!$('observations').hidden)Observations.show();
}
function drawFocus(){
  $('focusUnit').textContent=scene.nbit+' bit · counts'+(fullIndex?t(' · 线性插值',' · linear interpolation'):'');
  Plots.panel($('focus').querySelector('canvas'),data,grids[fullIndex],Plots.limits(data),$('tracks').checked,fullIndex);
}
for(const b of all('.expand'))b.onclick=()=>{
  fullIndex=+b.dataset.panel;$('focus').querySelector('h2').textContent=t(fullIndex?'消色散后':'消色散前');
  $('focus').showModal();drawFocus();
};
$('focus').querySelector('button').onclick=()=>$('focus').close();
for(const canvas of all('.plot canvas')){
  canvas.onpointermove=e=>Plots.cursor(canvas,e);
  canvas.onpointerleave=()=>canvas.nextElementSibling.hidden=true;
}
window.addEventListener('resize',()=>request(false));
function save(blob,filename){
  const a=document.createElement('a');a.download=filename;a.href=URL.createObjectURL(blob);a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),12000);
}
function readyToSave(){
  closeMenus();
  if(frame){cancelAnimationFrame(frame);render();}
  return data&&grids&&!$('save').disabled;
}
$('samples').onclick=()=>{
  if(!readyToSave())return;
  if(worker){
    exporting=true;status('csv');
    worker.postMessage({job:++job,exportCSV:true});
    return;
  }
  save(FRB.csv(data),'frb-raw-'+scene.nbit+'bit.csv');
};
function saveJSON(full){
  if(!readyToSave())return;
  const q=FRB.json(scene,data);
  const file=full?q:{signal:q.signal,comparison_dm_pc_cm3:q.comparison_dm_pc_cm3};
  // JSON is a valid YAML flow document. Decimal exponents include a decimal
  // point for compatibility with PyYAML's implicit number resolver.
  const text=JSON.stringify(file,null,2).replace(/(:\s*)(-?\d+)e([+-]\d+)/g,'$1$2.0e$3');
  const note=full?'':'# signal.amplitude in counts above baseline. Signal model only, no receiver or quantization.\n';
  save(new Blob([note+text+'\n'],{type:full?'application/json':'application/yaml'}),full?'frb-scene.json':'frb-config.yaml');
}
$('scene').onclick=()=>saveJSON(true);
$('yaml').onclick=()=>saveJSON(false);
$('png').onclick=()=>{
  if(!readyToSave())return;
  Plots.saveImage(data,grids,scene,$('tracks').checked,title(),save);
};
document.querySelector('.legend i').style.background=Plots.gradient;
for(const b of all('[data-example]'))b.onclick=()=>load(FRB.newScene(b.dataset.example));
sync();render();infoLabels();
})();
