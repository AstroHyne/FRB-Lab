/* Already dedispersed observations. Use their actual samples, masks and units
   for both sides, independently of the synthesizer's editable scene. */
(() => {
"use strict";
function compare(record, single=false){
  const {t,f,I}=record, cols=t.length, rows=f.length;
  const dt=t[1]-t[0], df=f[1]-f[0];
  const data={freq:f,s:{frequency_min_mhz:f[0]-.5*df,frequency_max_mhz:f.at(-1)+.5*df}};
  function blank(signed=false){
    return {lo:t[0]-.5*dt,hi:t.at(-1)+.5*dt,cols,native:cols,measured:true,signed,
            image:new Float64Array(I.length).fill(NaN),trace:new Float64Array(cols)};
  }
  const observed=blank(), model=blank(), residual=blank(true);
  const params=single?record.single:record.multi;
  const components=params.map(([time,center,width,bandwidth,amp])=>({
    time, sigma:width/Math.sqrt(8*Math.log(2)),amp,
    spectral_model:'gaussian',center_freq_mhz:center,spectral_fwhm_mhz:bandwidth
  }));
  const count=new Uint32Array(cols);
  let n=0, sx=0, sy=0, xx=0, yy=0, xy=0, ss=0, delta=0, lo=0, hi=1;
  for(let j=0;j<rows;j++){
    const spec=components.map(c=>c.amp*FRB.spectrum(c,f[j]));
    for(let i=0;i<cols;i++){
      const x=I[j*cols+i];
      if(!Number.isFinite(x))continue;
      const k=(rows-1-j)*cols+i;
      let y=0;
      components.forEach((c,h)=>{y+=spec[h]*FRB.pulse(t[i]-c.time,c.sigma,0);});
      const d=x-y;
      observed.image[k]=x;model.image[k]=y;residual.image[k]=d;
      observed.trace[i]+=x;model.trace[i]+=y;residual.trace[i]+=d;count[i]++;
      n++;sx+=x;sy+=y;xx+=x*x;yy+=y*y;xy+=x*y;ss+=d*d;
      delta=Math.max(delta,Math.abs(d));lo=Math.min(lo,x);hi=Math.max(hi,y);
    }
  }
  for(const g of [observed,model,residual]){
    for(let i=0;i<cols;i++)g.trace[i]=count[i]?g.trace[i]/count[i]:NaN;
  }
  const r=(xy-sx*sy/n)/Math.sqrt((xx-sx*sx/n)*(yy-sy*sy/n));
  return {data,params,n,r,rms:Math.sqrt(ss/n),lo,hi,delta,observed,model,residual};
}
// Some CHIME event identifiers differ from their repeating source names.
const sourceAliases={
  '20181222A':'20180916B 180916.J0158+65',
  '20181028A':'20180814A 180814.J0422+73',
  '20190117A':'190117.J2207+17'
};
const normalize=text=>text.normalize('NFKC').toLowerCase().replace(/frb/g,'').replace(/[-‐‑]/g,' ').trim();
function matchingIds(samples,query='',instrument=''){
  const terms=normalize(query).split(/[\s·,，]+/).filter(Boolean);
  return Object.keys(samples).filter(id=>{
    const s=samples[id];
    if(instrument && s.telescope!==instrument)return false;
    // Index both languages so changing the UI never invalidates the query.
    const text=normalize([s.name,s.type,s.typeEn,s.telescope,s.tag,sourceAliases[s.tag]||'',
      s.telescope==='Green Bank'?'GBT':s.telescope==='ATA'?'艾伦 Allen Telescope Array':''].join(' '));
    return terms.every(term=>text.includes(term));
  });
}
globalThis.Observations={compare,matchingIds};
if(typeof document==='undefined')return;
const t=(zh,en)=>FRBLocale.t(zh,en);
const $=id=>document.getElementById(id);
const samples=FRBRecords, ids=Object.keys(samples);
let selected=ids[0];
function linkTo(label,url){
  const link=document.createElement('a');
  link.textContent=label;link.href=url;link.target='_blank';link.rel='noopener';return link;
}
const instruments=new Set(ids.map(id=>samples[id].telescope));
const page=$('observations'), list=$('records'), search=$('recordSearch');
const instrument=$('instrumentFilter'), toggle=$('toggleCards');
const buttons=new Map();
let matches=ids, overview=false;
for(const name of instruments)instrument.append(new Option(name,name));

function select(id){
  selected=id;
  if(overview){
    setOverview(false);
    $('eventName').focus({preventScroll:true});
  }else{
    show();
    if($('recordDetail').getBoundingClientRect().top<0)
      $('recordDetail').scrollIntoView({block:'start'});
  }
}
for(const [id,s] of Object.entries(samples)){
  const b=document.createElement('button');
  b.dataset.record=id;
  const lines=document.createElement('span'), name=document.createElement('strong');
  name.textContent=s.name.replace(/^FRB /,'');
  lines.append(name,document.createElement('small'));b.append(lines);
  b.onclick=()=>select(id);
  buttons.set(id,b);list.append(b);
}
function updateToggle(){
  toggle.querySelector('span').textContent=overview?t('返回对照','Back to plots'):t('卡片总览','Browse all');
}
function setOverview(open){
  overview=open;
  page.classList.toggle('overview',open);
  toggle.setAttribute('aria-expanded',String(open));
  updateToggle();
  toggle.querySelector('use').setAttribute('href',open?'#close':'#gridIcon');
  if(!open&&!matches.length)clearFilters();
  else show();
  if(page.getBoundingClientRect().top<0)page.scrollIntoView({block:'start'});
  if(open&&window.matchMedia('(pointer:fine)').matches)search.focus({preventScroll:true});
}
function filterRecords(){
  matches=matchingIds(samples,search.value,instrument.value);
  for(const [id,b] of buttons)b.hidden=!matches.includes(id);
  if(matches.length&&!matches.includes(selected))selected=matches[0];
  list.scrollTop=0;
  show();
}
function clearFilters(){
  search.value='';instrument.value='';
  filterRecords();
}
function move(step){
  if(matches.length)select(matches[(matches.indexOf(selected)+step+matches.length)%matches.length]);
}
search.oninput=filterRecords;
search.onkeydown=e=>{
  if(e.isComposing)return;
  if(e.key==='Enter'&&matches.length){e.preventDefault();select(selected);}
  if(e.key==='ArrowDown'&&matches.length){e.preventDefault();buttons.get(matches[0]).focus();}
};
list.onkeydown=e=>{
  const id=e.target.dataset.record;
  if(!id || !['ArrowUp','ArrowDown'].includes(e.key)||overview)return;
  e.preventDefault();
  const index=matches.indexOf(id)+(e.key==='ArrowDown'?1:-1);
  buttons.get(matches[Math.max(0,Math.min(matches.length-1,index))]).focus();
};
page.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&overview&&!(e.target===search&&search.value)){
    e.preventDefault();setOverview(false);toggle.focus();
  }
});
instrument.onchange=filterRecords;
$('clearFilters').onclick=clearFilters;
$('restoreRecords').onclick=clearFilters;
toggle.onclick=()=>setOverview(!overview);
$('previousRecord').onclick=()=>move(-1);
$('nextRecord').onclick=()=>move(1);
// Use observed pixels for thumbnails and keep each sample's missing-data mask.
function previews(){
  for(const [id,b] of buttons){
    if(b.querySelector('canvas'))continue;
    const {f,t,I}=FRBObserved[id];
    const cols=t.length, image=new Float32Array(I.length);
    let min=0;
    for(let j=0;j<f.length;j++){
      for(let i=0;i<cols;i++){
        const x=I[j*cols+i];
        image[(f.length-j-1)*cols+i]=x===null?NaN:x;
        if(x!==null)min=Math.min(min,x);
      }
    }
    const canvas=Plots.heat({image,cols},[min,1]);
    canvas.setAttribute('aria-hidden','true');
    b.prepend(canvas);
  }
}
$('obsScale').style.background=Plots.gradient;
$('resKey').querySelector('i').style.background=Plots.signedGradient;
$('oneFit').onchange=$('difference').onchange=show;
const fmt=Plots.num;
function describeFit(s,n,diff){
  $('modelTitle').textContent=diff?t('残差','Residuals'):t('拟合值','Model fit');
  $('predicted').setAttribute('aria-label',diff?t('残差轮廓与动态谱','Residual profile and dynamic spectrum'):
    t('拟合轮廓与动态谱','Fitted profile and dynamic spectrum'));
  $('fitSummary').textContent=diff?t('实测 − 拟合','Observed − fit'):
    t(n+' 个高斯分量',n+(n===1?' Gaussian component':' Gaussian components'));
  $('feature').textContent=t(s.type,s.typeEn);
  $('compareNote').textContent=t(s.hint,s.hintEn);
  const source=$('obsSource');
  source.replaceChildren(linkTo(t(s.credit,s.creditEn||s.credit),s.link),t('。'+s.note,'. '+s.noteEn));
  if(s.paper)source.append(' ',linkTo(t('目录论文','Catalog paper'),s.paper));
  if(s.cc)source.append(' ',linkTo('CC BY 4.0','https://creativecommons.org/licenses/by/4.0/'));
}
function localize(){
  $('archiveMeta').textContent=t(ids.length+' 次爆发　·　'+instruments.size+' 台望远镜　·　已消色散',
    ids.length+' bursts · '+instruments.size+' telescopes · Dedispersed');
  for(const [id,b] of buttons){
    const s=samples[id];
    b.querySelector('small').textContent=s.telescope+' · '+t(s.type,s.typeEn);
  }
  updateToggle();
  if(page.hidden||overview||!matches.length){
    const record=FRBObserved[selected];
    describeFit(samples[selected],$('oneFit').checked?1:record.multi.length,$('difference').checked);
  }
  show();
}
function show(){
  if($('observations').hidden)return;
  previews();
  const total=matches.length, filtered=!!(search.value||instrument.value);
  $('resultCount').textContent=filtered?total+' / '+ids.length:ids.length;
  $('clearFilters').hidden=!filtered;
  $('noRecords').hidden=total>0;
  $('recordDetail').hidden=!total;
  $('counter').textContent=total?String(matches.indexOf(selected)+1).padStart(2,'0')+' / '+total:'0 / 0';
  $('previousRecord').disabled=$('nextRecord').disabled=total<2;
  for(const [id,b] of buttons)b.setAttribute('aria-pressed',String(id===selected));
  if(overview||!total)return;
  const current=buttons.get(selected);
  if(total && list.clientHeight){
    const top=current.offsetTop, bottom=top+current.offsetHeight;
    if(top<list.scrollTop)list.scrollTop=top;
    else if(bottom>list.scrollTop+list.clientHeight)list.scrollTop=bottom-list.clientHeight;
  }
  const s=samples[selected], record=FRBObserved[selected];
  const fit=compare(record,$('oneFit').checked), diff=$('difference').checked;
  const dt=record.t[1]-record.t[0], df=record.f[1]-record.f[0];
  $('eventName').textContent=s.name;
  $('eventMeta').textContent='DM '+fmt(record.dm,7)+' pc cm⁻³  ·  '+(dt<.1?fmt(1000*dt,5)+' μs':fmt(dt,6)+' ms')+' × '+fmt(df,5)+' MHz';
  $('telescope').textContent=s.telescope;
  describeFit(s,fit.params.length,diff);
  $('fitN').textContent=fit.n.toLocaleString('en-US');
  $('fitCount').textContent=fit.params.length;
  $('fitR').textContent=fit.r.toFixed(3);
  $('fitRms').textContent=(fit.rms*100).toFixed(2)+'%';
  $('lowObs').textContent=fmt(fit.lo,3);$('highObs').textContent=fmt(fit.hi,3);
  $('resKey').hidden=!diff;
  $('resMin').textContent='−'+fmt(fit.delta,3);$('resMax').textContent='+'+fmt(fit.delta,3);
  const unit=record.t.at(-1)-record.t[0]+dt<.8?'μs':'ms';
  $('widthUnit').textContent=$('timeUnit').textContent=unit;
  $('fitTable').replaceChildren(...fit.params.map(row=>{
    const tr=document.createElement('tr');
    row.forEach((x,i)=>{const td=tr.insertCell();td.textContent=fmt(unit==='μs'&&(i===0||i===2)?1000*x:x,[4,5,4,4,3][i]);});
    return tr;
  }));
  for(const c of [$('measured'),$('predicted')])c.nextElementSibling.hidden=true;
  Plots.panel($('measured'),fit.data,fit.observed,[fit.lo,fit.hi],false,0);
  Plots.panel($('predicted'),fit.data,diff?fit.residual:fit.model,
              diff?[-fit.delta,fit.delta]:[fit.lo,fit.hi],false,1);
}
Observations.show=show;
Observations.localize=localize;
localize();
})();
