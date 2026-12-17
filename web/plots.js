(() => {
  "use strict";
  const {t:tr,components}=FRBLocale;
  const stops=['#070914','#11112b','#24255d','#3c42a0','#6352d1','#9758d6',
               '#cd5cae','#f2787e','#ffa963','#ffd88b','#fffae4'];
  function palette(stops) {
    const rgb=stops.map(c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)));
    // Pack the palette in the same native byte order as ImageData.
    const bytes=new Uint8ClampedArray(1025*4);
    for(let i=0;i<1024;i++){
      const p=i/1023*(rgb.length-1), j=Math.min(rgb.length-2,Math.floor(p));
      bytes.set([...rgb[j].map((v,k)=>Math.round(v+(p-j)*(rgb[j+1][k]-v))),255],4*i);
    }
    bytes.set([49,49,54,255],4096);
    return new Uint32Array(bytes.buffer);
  }
  const colors=palette(stops);
  const diverging=['#b7edf9','#579bec','#141523','#ee825f','#fff1ba'];
  const signedColors=palette(diverging);
  const signedGradient='linear-gradient(90deg,'+diverging.join(',')+')';
  const gradient='linear-gradient(90deg,'+stops.join(',')+')';
  const num=(x,n=4)=>Math.abs(x)<1e-13?'0':String(Number(x.toPrecision(n)));
  // A narrow time window can be far from t = 0 at a mismatched trial DM.
  function axisDigits(low,high,steps,minimum=4) {
    if(!(high>low))return minimum;
    const offset=Math.max(Math.abs(low),Math.abs(high));
    return Math.min(16,Math.max(minimum,2+Math.ceil(Math.log10(offset*steps/(high-low)))));
  }
  const interval=ms=>ms<1?num(ms*1000,7)+' μs':num(ms,7)+' ms';
  const timeUnit=(g)=>g.hi-g.lo<.8?{scale:1000,name:'μs'}:
    g.hi-g.lo>7000?{scale:.001,name:'s'}:{scale:1,name:'ms'};
  function ticks(a,b,count) {
    const step=(b-a)/count, base=10**Math.floor(Math.log10(step));
    const spacing=base*[1,2,2.5,5,10].find(f=>f*base>=step*.94);
    let items=[];
    for(let i=Math.ceil(a/spacing-1e-8);i<=Math.floor(b/spacing+1e-8);i++) items.push(i*spacing);
    return items;
  }
  const heatmaps=new WeakMap();
  const rasters=new WeakMap();
  // Nearest-neighbor downsampling can discard an entire unresolved pulse.
  // Retain the brightest simulated sample per screen pixel and its source
  // index for the cursor. Measurements always use the original arrays.
  function rasterize(g,width,height){
    const channels=g.image.length/g.cols;
    const cols=Math.min(g.cols,width),rows=Math.min(channels,height);
    if(g.measured||(cols===g.cols&&rows===channels))return g;
    const cached=rasters.get(g);
    if(cached&&cached.cols===cols&&cached.rows===rows)return cached;
    const image=new g.image.constructor(cols*rows).fill(NaN);
    const source=new Uint32Array(image.length);
    const x=Uint32Array.from({length:g.cols},(_,i)=>Math.floor((i+.5)*cols/g.cols));
    for(let j=0;j<channels;j++){
      const offset=Math.floor((j+.5)*rows/channels)*cols;
      for(let i=0,k=j*g.cols;i<g.cols;i++,k++){
        const p=offset+x[i],v=g.image[k];
        if(v>=0&&!(image[p]>=v)){image[p]=v;source[p]=k;}
      }
    }
    const result={image,source,cols,rows};
    rasters.set(g,result);
    return result;
  }
  function heat(g,limits) {
    const [min,max]=limits, cached=heatmaps.get(g);
    if(cached&&cached.min===min&&cached.max===max)return cached.canvas;
    const canvas=document.createElement('canvas'), w=g.cols, h=g.image.length/g.cols;
    canvas.width=w;canvas.height=h;
    const ctx=canvas.getContext('2d'), pixels=ctx.createImageData(w,h);
    const scale=1023/(max-min), lut=g.signed?signedColors:colors;
    const rgba=new Uint32Array(pixels.data.buffer);
    for(let i=0;i<g.image.length;i++) {
      const v=g.image[i];
      rgba[i]=lut[Number.isFinite(v)?Math.max(0,Math.min(1023,Math.round((v-min)*scale))):1024];
    }
    ctx.putImageData(pixels,0,0);
    heatmaps.set(g,{canvas,min,max});
    return canvas;
  }
  function thumbnail(canvas,id,template) {
    const scene=template?FRB.clone(template):FRB.newScene(id);
    scene.signal.channel_count=80;scene.step=0;
    FRB.setBits(scene,8);
    scene.noise=0;
    const data=FRB.generate(scene);
    const g=FRB.renderGrid(data,scene.trial,FRB.bounds(data.s,scene.trial),380);
    const ctx=canvas.getContext('2d');
    ctx.drawImage(heat(g,limits(data)),0,0,canvas.width,canvas.height);
  }
  function limits(data) {
    return [0,data.maxCode];
  }
  function panel(canvas,data,g,scale,tracks,panelNo,exporting=false) {
    const w=exporting?680:Math.round(canvas.getBoundingClientRect().width),
          h=exporting?460:Math.round(canvas.getBoundingClientRect().height);
    if (!w||!h) return;
    const dpr=exporting?2:Math.max(1.5,Math.min(3,window.devicePixelRatio||1));
    canvas.width=Math.round(dpr*w);canvas.height=Math.round(dpr*h);
    const ctx=canvas.getContext('2d');
    ctx.scale(canvas.width/w,canvas.height/h);
    const s=data.s, low=s.frequency_min_mhz, high=s.frequency_max_mhz;
    const small=w<450, L=data.nbit===32?(small?78:92):(small?51:61),R=w-10,B=h-43,T=Math.round(.195*h)+6;
    const W=R-L,H=B-T;
    const tx=t=>L+(t-g.lo)/(g.hi-g.lo)*W, fy=f=>T+(high-f)/(high-low)*H;
    const u=timeUnit(g);
    const mono=' Menlo, Consolas, monospace';
    const labelFont=(small?'11.5px':'12.5px')+mono;
    ctx.fillStyle='#0d1016';ctx.fillRect(0,0,w,h);
    const line=(x1,y1,x2,y2,color='#414149',stroke=1)=>{
      ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=stroke;
      ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
    };
    // The profile is a mean across the band before horizontal pooling.
    let top=-Infinity,bot=Infinity;
    for(const v of g.trace) if(Number.isFinite(v)){top=Math.max(v,top);bot=Math.min(v,bot);}
    if(!Number.isFinite(top))top=bot=0;
    if(g.measured){top=Math.max(top,0);bot=Math.min(bot,0);}
    const floor=T-(g.measured?8:18), hscale=(floor-9)/Math.max(1e-12,top-bot);
    const base=floor+hscale*bot, ink=panelNo?'#e9ba82':'#8fa3ff';
    line(L,floor,R,floor,'#34343c');
    ctx.font=labelFont;ctx.fillStyle='#aaaab8';ctx.textAlign='right';ctx.textBaseline='middle';
    if (top>bot) {
      const digits=axisDigits(bot,top,1,!g.measured&&data.nbit>=14?6:4);
      ctx.fillText(num(top,digits),L-8,11,L-10);
      if(!g.measured)ctx.fillText(num(bot,digits),L-8,floor,L-10);
    }
    const fill=ctx.createLinearGradient(0,6,0,T);
    fill.addColorStop(0,ink+'5c');fill.addColorStop(1,ink+'03');
    let begin=0;
    for(let i=0;i<=g.cols;i++) {
      const v=g.trace[i], x=L+(i+.5)*W/g.cols;
      if(!Number.isFinite(v)) {
        if(begin) {
          if(!Number.isFinite(g.trace[i-2])){
            ctx.fillStyle=ink;
            ctx.fillRect(begin-1,base-g.trace[i-1]*hscale-1,2,2);
          }
          ctx.stroke();
          ctx.lineTo(x-W/g.cols,floor);ctx.lineTo(begin,floor);
          ctx.closePath();ctx.fillStyle=fill;ctx.fill();begin=0;
        }
      } else {
        if(!begin){ctx.strokeStyle=ink;ctx.lineWidth=1.45;ctx.beginPath();begin=x;ctx.moveTo(x,base-v*hscale);}
        else ctx.lineTo(x,base-v*hscale);
      }
    }
    // The display canvas can have fewer pixels than the projected grid.
    const density=exporting?dpr:Math.min(dpr,window.devicePixelRatio||1);
    const raster=rasterize(g,Math.max(1,Math.floor(W*density)),Math.max(1,Math.floor(H*density)));
    ctx.imageSmoothingEnabled=false;
    ctx.drawImage(heat(raster,scale),L,T,W,H);
    ctx.strokeStyle='#38394a';ctx.lineWidth=.8;ctx.strokeRect(L,T,W,H);
    if(tracks) {
      ctx.save();ctx.beginPath();ctx.rect(L,T,W,H);ctx.clip();
      ctx.setLineDash([4,4]);ctx.lineWidth=1.3;
      for(const c of s.components) {
        const max=Math.max(...data.freq.map(f=>FRB.spectrum(c,f)));
        if(!(max>0))continue;
        ctx.beginPath();ctx.strokeStyle='#d2fff7';let started=false;
        for(const f of data.freq) {
          if(FRB.spectrum(c,f)<max*.03){started=false;continue;}
          const t=s.reference_toa_ms+c.time_offset_ms+
            (c.drift_rate?(f-s.reference_frequency_mhz)/c.drift_rate:0)+
            FRB.delay(f,s.dm_pc_cm3-g.trial,s.reference_frequency_mhz);
          if(started)ctx.lineTo(tx(t),fy(f));else ctx.moveTo(tx(t),fy(f));
          started=true;
        }
        ctx.stroke();
      }
      ctx.restore();
    }
    ctx.font=labelFont;ctx.textAlign='right';ctx.fillStyle='#b3b3be';
    for (const f of ticks(low,high,Math.max(4,Math.round(H/41)))) {
      const y=fy(f);line(L-4,y,L,y,'#828291');ctx.fillText(num(f,6),L-8,y);
    }
    ctx.textAlign='center';ctx.textBaseline='top';
    let prev=-Infinity;
    const steps=Math.max(4,Math.floor(W/60)), digits=axisDigits(g.lo,g.hi,steps,6);
    for(const t of ticks(g.lo*u.scale,g.hi*u.scale,steps)) {
      const x=tx(t/u.scale), txt=num(t,digits), tw=ctx.measureText(txt).width;
      if(x-tw/2<prev+8 || x+tw/2>w || x-tw/2<L-12)continue;
      line(x,B,x,B+4,'#828291');ctx.fillText(txt,x,B+8);prev=x+tw/2;
    }
    ctx.font='13px -apple-system, "PingFang SC", sans-serif';ctx.fillStyle='#bdbdc7';
    ctx.fillText(tr('时间','Time')+'  ('+u.name+')',L+W/2,h-15);
    ctx.save();ctx.translate(0,fy((low+high)/2));ctx.rotate(-Math.PI/2);
    ctx.fillText(tr('频率','Frequency')+'  (MHz)',0,0);ctx.restore();
    canvas.plotInfo={L,T,W,H,u,g,raster,data};
  }
  function cursor(canvas,e) {
    const box=canvas.getBoundingClientRect(), tip=canvas.nextElementSibling;
    const p=canvas.plotInfo;
    if(!p)return;
    const {L,T,W,H,g,raster,data,u}=p;
    const x=e.clientX-box.left,y=e.clientY-box.top;
    const a=(x-L)/W,b=(y-T)/H;
    if(a<0||b<0||a>=1||b>=1){tip.hidden=true;return;}
    const cell=Math.floor(b*(raster.rows||data.freq.length))*raster.cols+Math.floor(a*raster.cols);
    const val=raster.image[cell];
    const idx=raster.source&&Number.isFinite(val)?raster.source[cell]:
      Math.floor(b*data.freq.length)*g.cols+Math.floor(a*g.cols);
    const i=idx%g.cols,j=Math.floor(idx/g.cols),f=data.freq[data.freq.length-1-j];
    const t=(g.lo+(i+.5)/g.cols*(g.hi-g.lo))*u.scale;
    const prefix=g.native>g.cols||raster.source?tr('最大值 ','max '):'';
    const value=g.measured?(g.signed?tr('残差 ','Residual '):tr('归一化值 ','Normalized '))+num(val,5):num(val,data.nbit===32?12:7)+' counts';
    tip.textContent=num(f,7)+' MHz\n'+num(t,axisDigits(g.lo,g.hi,g.cols,6))+' '+u.name+'\n'+
      (Number.isFinite(val)?prefix+value:tr('缺少样本','Missing sample'));
    tip.hidden=false;tip.style.left=Math.max(0,Math.min(box.width-tip.offsetWidth,
      x>box.width*.61?x-tip.offsetWidth-12:x+12))+'px';
    tip.style.top=Math.max(0,y-tip.offsetHeight-9)+'px';
  }
  function imageParameters(s){
    const parts=s.components, first=parts[0];
    // Report the range across components, not a width fitted to their sum.
    function range(key,unit){
      const values=parts.map(c=>c[key]);
      const lo=Math.min(...values),hi=Math.max(...values);
      const scale=unit==='ms'&&hi<1?1000:1;
      const value=x=>num(x*scale,6);
      return value(lo)+(lo===hi?'':'–'+value(hi))+' '+(scale===1000?'μs':unit);
    }
    const fields=[[tr('本征脉宽 FWHM','Pulse FWHM'),range('width_ms','ms')]];
    if(first.spectral_model!=='power_law'){
      fields.push([tr('高斯中心频率'),range('center_freq_mhz','MHz')],
                  [tr('高斯谱宽 FWHM','Gaussian FWHM'),range('spectral_fwhm_mhz','MHz')]);
    }
    if(first.spectral_model!=='gaussian'){
      fields.push([tr('谱参考频率','Spectral reference'),range('spectral_ref_freq_mhz','MHz')],
                  [tr('谱指数 α'),num(first.spectral_index)]);
    }
    if(first.drift_rate)fields.push([tr('本征漂移率'),num(first.drift_rate,6)+' MHz/ms']);
    if(s.scattering_ms)fields.push([tr('散射时标 · ','τ at ')+s.scattering_ref_freq_mhz+' MHz',num(s.scattering_ms,5)+' ms']);
    return fields;
  }
  function saveImage(data,grids,scene,tracks,label,save){
    const sheet=document.createElement('canvas');
    sheet.width=2880;sheet.height=1380;
    const c=sheet.getContext('2d');c.scale(2,2);
    c.fillStyle='#0d1016';c.fillRect(0,0,1440,690);
    c.fillStyle='#f0f0f6';c.font='600 26px sans-serif';
    const caption=scene.id==='custom'?label:tr('模板 · '+label,'Template · '+label);
    c.fillText('Thinking Park   /   FRB Lab   ·   '+caption,34,45,658);
    c.font='16px sans-serif';c.textAlign='right';c.fillStyle='#b9b9c5';
    c.fillText('Stokes I    ·    '+components(data.s.components.length)+'    ·    '+data.freq.length+tr(' 频道',' channels')+'    ·    Δt = '+interval(data.dt)+'    ·    '+tr('时间参考频率 ','Timing reference ')+data.s.reference_frequency_mhz+' MHz',1404,44,688);
    c.textAlign='left';
    const scale=limits(data);
    grids.forEach((g,i)=>{
      const x=34+i*690, canvas=document.createElement('canvas');
      panel(canvas,data,g,scale,tracks,i,true);
      c.fillStyle='#e7e7ec';c.font='550 19px sans-serif';
      c.fillText((i?tr('消色散后     试探 DM  ','After dedispersion     Trial DM  ')+scene.trial:
        tr('消色散前     输入 DM  ','Before dedispersion     Input DM  ')+data.s.dm_pc_cm3)+' pc cm⁻³',x,97,675);
      c.drawImage(canvas,x,111,680,460);
    });
    c.fillStyle='#303544';c.fillRect(34,590,1370,1);
    c.fillStyle='#b9b9c5';c.font='16px sans-serif';
    c.fillText(tr('计数 (counts)')+'   ·   '+data.nbit+' bit',34,621);
    c.fillStyle='#e7e7ec';c.font='500 18px sans-serif';
    c.fillText(scale[0],34,656);
    const end=320-c.measureText(String(scale[1])).width;
    c.fillText(scale[1],end,656);
    const grad=c.createLinearGradient(57,0,end-12,0);
    stops.forEach((v,i)=>grad.addColorStop(i/(stops.length-1),v));
    c.fillStyle=grad;c.fillRect(57,644,end-69,10);
    const fields=imageParameters(data.s), col=(1404-350)/fields.length;
    c.textAlign='center';
    fields.forEach(([name,value],i)=>{
      const x=350+i*col;
      c.fillStyle='#303544';c.fillRect(x,608,1,52);
      c.fillStyle='#b9b9c5';c.font='16px sans-serif';
      c.fillText(name,x+col/2,621,col-16);
      c.fillStyle='#f0f0f6';c.font='600 20px sans-serif';
      c.fillText(value,x+col/2,656,col-16);
    });
    sheet.toBlob(blob=>save(blob,'frb-comparison.png'));
  }
  function diagnostic(canvas,data,spectral,view){
    const width=canvas.clientWidth, height=canvas.clientHeight;
    if(!width||!height)return;
    const ctx=canvas.getContext('2d');
    canvas.width=2*width;canvas.height=2*height;ctx.scale(2,2);
    const {freq,measurement:m}=data;
    const curve=spectral?m.counts:m.profile;
    ctx.font='11px system-ui, sans-serif';
    if(!curve){
      ctx.fillStyle='#a9b0bf';ctx.textAlign='center';
      const msg=spectral?tr('没有可用于平均的脉冲窗','No on-pulse window'):
        m.baseline===null?tr('背景采样点不足','Insufficient background data'):tr('全频带有效采样点不足','Insufficient overlap across channels');
      ctx.fillText(msg,width/2,height/2,width-20);
      return;
    }
    const range=spectral?m.span:m.gate, fit=spectral?m.spectralFit:m.timeFit;
    const origin=spectral?freq[0]:m.origin, step=spectral?freq[1]-freq[0]:m.dt;
    // Zoom only for display. Keep the fitted window visible even at a
    // mismatched trial DM, and never fit screen pixels.
    let a=0,b=curve.length-1;
    if(!spectral&&range){
      a=Math.max(0,Math.floor((Math.min(view[0],range.low-range.width/2)-origin)/step));
      b=Math.min(b,Math.ceil((Math.max(view[1],range.high+range.width/2)-origin)/step));
    }
    const lo=origin+a*step, hi=origin+b*step;
    const unit=spectral?{scale:1,name:'MHz'}:timeUnit({lo,hi});
    const color=spectral?'#8bcab3':'#8fa3ff';
    let min=0,max=fit?.amplitude||0;
    for(let i=a;i<=b;i++){min=Math.min(min,curve[i]);max=Math.max(max,curve[i]);}
    if(max===min){min-=.5;max+=.5;}
    const L=53,R=width-12,T=23,B=height-25;
    const x=i=>L+(R-L)*(i-a)/(b-a), y=v=>B-(B-T)*(v-min)/(max-min);
    ctx.textAlign='right';
    ctx.fillStyle='#a9b0bf';ctx.fillText('counts',L-6,13);
    for(const v of [min,(min+max)/2,max]){
      const py=y(v);
      ctx.fillStyle='#222b3e';ctx.fillRect(L,py,R-L,1);
      ctx.fillStyle='#a9b0bf';ctx.fillText(num(v,Math.abs(v)>=10000?5:4),L-6,py+4,L-10);
    }
    const digits=axisDigits(lo,hi,2,spectral?5:4);
    for(let i=0;i<=2;i++){
      const px=L+(R-L)*i/2;
      ctx.fillStyle='#1b2332';ctx.fillRect(px,T,1,B-T);
      ctx.fillStyle='#a9b0bf';ctx.textAlign=i===0?'left':i===2?'right':'center';
      const label=num((lo+(hi-lo)*i/2)*unit.scale,digits)+' '+unit.name;
      ctx.fillText(label,px,height-7,(R-L)/3-6);
    }
    ctx.fillStyle='#8592ab88';ctx.fillRect(L,y(0),R-L,1);
    if(range){
      const left=x((range.low-origin)/step), right=x((range.high-origin)/step);
      ctx.fillStyle=color+'2b';ctx.fillRect(left,T,right-left,B-T);
      ctx.fillStyle=color+'ae';
      for(const xx of [left,right])ctx.fillRect(xx,T,1,B-T);
    }
    ctx.lineWidth=1.65;ctx.strokeStyle=color;ctx.beginPath();
    for(let i=a;i<=b;i++)ctx.lineTo(x(i),y(curve[i]));
    ctx.stroke();
    if(fit){
      ctx.setLineDash([5,4]);ctx.lineWidth=1.6;ctx.strokeStyle='#ffca87';
      ctx.beginPath();
      for(let px=L;px<=R;px++){
        const i=a+(px-L)*(b-a)/(R-L),z=(i-fit.center)/fit.sigma;
        ctx.lineTo(px,y(fit.amplitude*Math.exp(-.5*z*z)));
      }
      ctx.stroke();
    }
    if(range){
      const left=x((range.low-origin)/step),right=x((range.high-origin)/step);
      const half=y(fit.amplitude/2);
      ctx.fillStyle='#ffca8799';ctx.fillRect(left,half-.5,right-left,1);
      ctx.fillStyle='#ffca87';
      for(const px of [left,right]){
        ctx.beginPath();ctx.arc(px,half,2.6,0,Math.PI*2);ctx.fill();
      }
    }
    if(!spectral&&range&&x(a+1)-L>=5){
      ctx.fillStyle=color;
      for(let i=range.first;i<=range.last;i++){
        ctx.beginPath();ctx.arc(x(i),y(curve[i]),2.25,0,Math.PI*2);ctx.fill();
      }
    }
  }
  globalThis.Plots={heat,panel,thumbnail,limits,gradient,signedGradient,num,axisDigits,interval,cursor,saveImage,diagnostic};
})();
