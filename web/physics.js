/* All receiver amplitudes are in counts. The model predicts excess counts
   above the baseline. Only the raw recorded samples are unsigned integers. */
(function initPhysics(role) {
  "use strict";
  const K = 4148808, FWHM = Math.sqrt(8 * Math.log(2));
  const delay = (f, dm, ref) => K * dm * (1/(f*f) - 1/(ref*ref));
  const componentTime = (c, f, s) => s.reference_toa_ms + c.time_offset_ms +
    (c.drift_rate ? (f - s.reference_frequency_mhz) / c.drift_rate : 0);
  const tauAt = (s, f) => s.scattering_ms * (f / s.scattering_ref_freq_mhz) ** -s.scattering_index;
  function spectrum(c, f) {
    const power = c.spectral_model === 'gaussian' ? 1 :
      Math.pow(f / c.spectral_ref_freq_mhz, c.spectral_index);
    if (c.spectral_model === 'power_law') return power;
    const z = (f - c.center_freq_mhz) * FWHM / c.spectral_fwhm_mhz;
    return power * Math.exp(-0.5 * z * z);
  }
  // Scaled erfc for nonnegative x. A series about zero and a continued
  // fraction away from zero avoid the overflow in exp(x*x) * erfc(x).
  function erfcx(x) {
    if (x < 2) {
      let t = x, sum = x;
      for (let i = 1; i < 40; i++) {
        t *= 2*x*x/(2*i+1);
        sum += t;
        if (t < 1e-17) break;
      }
      return Math.exp(x*x) - 2 * sum / Math.sqrt(Math.PI);
    }
    let tail = 0;
    for (let k = x > 12 ? 10 : 48; k > 0; --k) tail = (0.5 * k) / (x + tail);
    return 1 / (Math.sqrt(Math.PI) * (x + tail));
  }
  function pulse(u, sigma, tau) {
    const y = u/sigma;
    // The exponential response tends to a delta function as tau -> 0.
    // Avoid overflowing sigma/tau when an extremely small time is entered.
    if (tau<=Number.EPSILON*sigma) return Math.exp(-0.5*y*y);
    const r = sigma/tau, z = (r-y)*Math.SQRT1_2, a = Math.sqrt(Math.PI/2)*r;
    if (z >= 0) return a * Math.exp(-0.5*y*y) * erfcx(z);
    return a * Math.exp(r*(0.5*r-y)) * (z < -6 ? 2 : 2-Math.exp(-z*z)*erfcx(-z));
  }

  // Counter-based noise shared with examples/render_scene.py. The same raw
  // sample is used on both sides, including its noise and channel gain.
  function uniform(i) {
    i = Math.imul(i ^ (i >>> 16), 0x7feb352d);
    i = Math.imul(i ^ (i >>> 15), 0x846ca68b);
    return (((i ^ (i >>> 16)) >>> 0) + 0.5) / 4294967296;
  }
  function gaussian(i) {
    return Math.sqrt(-2 * Math.log(uniform(i))) * Math.cos(2*Math.PI*uniform(i ^ 0x9e3779b9));
  }
  const clone = obj => JSON.parse(JSON.stringify(obj));
  function newScene(id) {
    const signal = clone(FRBPresets[id].signal);
    signal.random_seed = 2026;
    signal.amplitude=128;
    return {id, signal, linked:true, trial:signal.dm_pc_cm3, noise:4, baseline:32,
            depth:0, bandwidth:12, step:0, nbit:8};
  }
  // Older saved scenes may use any depth from 1 to 16.
  const validBits=b=>Number.isInteger(b)&&((b>=1&&b<=16)||b===32);
  function setBits(scene,b) {
    if(!validBits(b))throw new RangeError('Invalid bit depth');
    const ratio=(2**b-1)/(2**scene.nbit-1);
    scene.signal.amplitude*=ratio;
    scene.baseline=Math.min(2**b-1,scene.baseline*ratio);
    scene.noise*=ratio;
    scene.nbit=b;
    return ratio;
  }
  function band(s) {
    const df = (s.frequency_max_mhz - s.frequency_min_mhz)/s.channel_count;
    return Float64Array.from({length:s.channel_count}, (_, j)=>s.frequency_min_mhz+(j+0.5)*df);
  }
  // Physical support for computation uses all components. Display windows
  // frame the visible signal separately, including residual dispersion.
  function timeRange(s, trial, full, gains) {
    let min=Infinity, max=-Infinity;
    let offMin=Infinity,offMax=-Infinity;
    const dm=s.dm_pc_cm3-trial, ref=s.reference_frequency_mhz;
    const frequencies=band(s);
    for (const c of s.components) {
      const amps=full?null:frequencies.map(f=>spectrum(c,f)), peak=full?0:Math.max(...amps);
      const n=full ? 4.5 : 1.55;
      for (let j=0;j<frequencies.length;j++) {
        if (!full && amps[j]<peak*0.015) continue;
        const f=frequencies[j], t=componentTime(c,f,s)+delay(f,dm,ref);
        const width=n*c.width_ms,tau=tauAt(s,f);
        min=Math.min(min,t-width);
        max=Math.max(max,t+width+(full?15:4.3)*tau);
        if(gains){
          // At t = z*sigma + k*tau the normalized convolution is at most
          // exp(-z²/2) + exp(-k), splitting paths at delay k*tau.
          // Exclude bright tails down to 1/4 count summed over components
          // from the margins used to estimate the background. Do not
          // change the sampling grid when bit depth, amplitude or seed vary.
          const a=s.amplitude*c.relative_amplitude*spectrum(c,f)*gains[j];
          const limit=Math.log(8*a*s.components.length);
          if(limit>15){
            const wing=Math.max(width,Math.sqrt(2*limit)*c.width_ms/FWHM);
            offMin=Math.min(offMin,t-wing);
            offMax=Math.max(offMax,t+wing+limit*tau);
          }
        }
      }
    }
    const gap=(max-min)*(full?0.13:0.085);
    return {min,max,gap,offMin:Math.min(min,offMin),offMax:Math.max(max,offMax)};
  }
  function bounds(s, trial, full=false) {
    const {min,max,gap}=timeRange(s,trial,full);
    return [min-gap,max+gap];
  }
  function plan(scene) {
    const s=clone(scene.signal);
    const freq=band(s);
    const gains=FRBModulation(freq.length, freq[1]-freq[0], scene.bandwidth, scene.depth,s.random_seed);
    const {min,max,gap,offMin,offMax}=timeRange(s,0,true,gains), [c,d]=bounds(s,s.dm_pc_cm3,true);
    const start=Math.min(min-gap,c), end=Math.max(max+gap,d);
    const width=Math.min(...s.components.map(c=>c.width_ms));
    // Only the adaptive teaching grid trades resolution for speed. Explicit
    // sample intervals are exact, including when the grid is too big to run.
    const minStep=(end-start)/Math.min(24500,Math.floor(4500000/s.channel_count));
    const autoStep=Math.max(width/12, minStep);
    const dt=scene.step || autoStep;
    const n=Math.max(4,Math.ceil((end-start)/dt));
    s.time_start_ms=start;
    s.time_stop_ms=start+n*dt;
    s.time_resolution_ms=dt;
    const first=s.components[0];
    s.intrinsic_fwhm_ms=first.width_ms;
    for (const k of ['drift_rate','center_freq_mhz','spectral_fwhm_mhz','spectral_index',
                     'spectral_ref_freq_mhz','spectral_model']) s[k]=first[k];
    s.spectral_center_mhz=null;
    s.components.forEach((c,k)=>c.component_id='c'+(k+1));
    const cells=n*s.channel_count;
    // Keep these bounds in sync with frb-studio-3 replay in render_scene.py.
    const fits=n>=1 && n<=250000 && s.channel_count<=8192 && cells<=160000000;
    // Sample centers in the original recording's margins, outside every
    // component at every frequency. These indices do not depend on trial DM.
    const t0=start+dt/2;
    const off={before:Math.max(0,Math.ceil((offMin-t0)/dt)),
               after:Math.min(n,Math.floor((offMax-t0)/dt)+1)};
    return {s,dt,n,cells,fits,autoStep,off,freq,gains};
  }
  function grid(scene) {
    return plan(scene).s;
  }
  function prepare(scene) {
    const {nbit}=scene;
    if(!validBits(nbit))throw new RangeError('Invalid bit depth');
    const maxCode=2**nbit-1;
    if(![scene.baseline,scene.noise,scene.signal.amplitude].every(Number.isFinite)||
       scene.baseline<0||scene.baseline>maxCode||scene.noise<0||scene.signal.amplitude<=0)
      throw new RangeError('Invalid count model');
    const {s,dt,n,fits,off,freq,gains}=plan(scene);
    if(!fits)throw new RangeError('Grid exceeds the browser limit');
    const t0=s.time_start_ms+dt/2;
    return {s,n,freq,dt,t0,gains,nbit,maxCode,off};
  }

  // Compute gains across the entire band before splitting it. Noise is keyed
  // by the original sample index so row order and parallelism cannot change it.
  function synthesize(scene,meta,firstChannel,stopChannel,stride=1,progress=null) {
    const {s,n,freq,dt,t0,gains,nbit,maxCode}=meta;
    const Codes=nbit<=8?Uint8Array:nbit<=16?Uint16Array:Uint32Array;
    const codes=new Codes(Math.ceil((stopChannel-firstChannel)/stride)*n);
    const row=new Float64Array(n);
    const batch=Math.ceil((stopChannel-firstChannel)/16);
    let peak=0, clipped=0,rawMin=maxCode,rawMax=0;
    for (let j=firstChannel,offset=0;j<stopChannel;j+=stride,offset+=n) {
      const f=freq[j], tau=tauAt(s,f), lag=delay(f,s.dm_pc_cm3,s.reference_frequency_mhz);
      row.fill(0);
      for (const c of s.components) {
        const center=componentTime(c,f,s)+lag, sig=c.width_ms/FWHM;
        const amplitude=s.amplitude*c.relative_amplitude*spectrum(c,f)*gains[j];
        if (!amplitude) continue;
        // The usual 10-sigma / 36-tau cutoff is a relative tolerance.
        // Also bound omitted contributions in absolute receiver counts.
        const limit=Math.log(amplitude*s.components.length*2e6);
        const wing=sig*(limit>50?Math.sqrt(2*limit):10);
        const first=Math.max(0,Math.floor((center-wing-t0)/dt));
        const last=Math.min(n,Math.ceil((center+wing+Math.max(36,limit)*tau-t0)/dt)+1);
        for (let i=first;i<last;i++) {
          row[i]+=amplitude*pulse(t0+i*dt-center,sig,tau);
          if (row[i]>peak) peak=row[i];
        }
      }
      // One independent Gaussian draw per (channel, time) cell, before quantization.
      const key=Math.imul(s.random_seed,0x85ebca6b)+j*n;
      for(let i=0;i<n;i++) {
        let x=row[i];
        if(scene.noise)x+=scene.noise*gaussian(key+i);
        x+=scene.baseline;
        if(x<0||x>maxCode) clipped++;
        const count=Math.floor(Math.max(0,Math.min(maxCode,x))+.5);
        rawMin=Math.min(rawMin,count);rawMax=Math.max(rawMax,count);
        codes[offset+i]=count;
      }
      if(progress){
        const done=j+1-firstChannel;
        if(done%batch===0||j+1===stopChannel)progress(done);
      }
    }
    return {codes,peak,clipped,rawMin,rawMax};
  }
  function combine(meta,parts) {
    const rows=[],n=meta.n;
    let peak=0,clipped=0,rawMin=meta.maxCode,rawMax=0;
    for(const part of parts){
      const {codes}=part;
      for(let i=0;i<codes.length;i+=n)rows.push(codes.subarray(i,i+n));
      peak=Math.max(peak,part.peak);
      clipped+=part.clipped;
      rawMin=Math.min(rawMin,part.rawMin);
      rawMax=Math.max(rawMax,part.rawMax);
    }
    return {...meta,rows,peak,clipped,rawMin,rawMax};
  }
  function generate(scene) {
    const meta=prepare(scene);
    return combine(meta,[synthesize(scene,meta,0,meta.freq.length)]);
  }

  // Preview only the two images while a range input is moving. Keep native
  // sample times, channel centers, noise and gain for every displayed row.
  function preview(scene,shared,reuseRaw=false) {
    const meta=prepare(scene), nf=meta.freq.length;
    const target=Math.min(256,Math.max(4,480000/meta.n));
    // Stable spacing through small width/DM changes on the receiver's power-of-two grids.
    const stride=Math.max(1,2**Math.round(Math.log2(nf/target))), first=Math.floor(stride/2);
    const part=synthesize(scene,meta,first,nf,stride);
    const select=(_,j)=>j>=first&&(j-first)%stride===0;
    const data=combine({...meta,freq:meta.freq.filter(select),gains:meta.gains.filter(select)},[part]);
    const {rows,...summary}=data;
    return {summary,grids:images(data,scene.trial,shared,540,reuseRaw)};
  }

  function csv(data,progress) {
    const times=Array.from({length:data.n},(_,i)=>data.t0+i*data.dt);
    const unit=data.nbit+'bit_counts';
    // Release each small batch of strings before formatting the next one.
    const chunks=['frequency_MHz/time_ms_'+unit+','+times.join(',')+'\n'];
    const batch=Math.max(1,Math.floor(250000/data.n)), lines=[];
    data.rows.forEach((row,j)=>{
      lines.push(data.freq[j]+','+row.join(',')+'\n');
      if(lines.length===batch||j+1===data.rows.length) {
        chunks.push(new Blob(lines));lines.length=0;
        if(progress)progress((j+1)/data.rows.length);
      }
    });
    return new Blob(chunks,{type:'text/csv;charset=utf-8'});
  }

  function sample(row, x) {
    if(x<0||x>row.length-1) return NaN;
    const k=Math.floor(x);
    return k===row.length-1 ? row[k] : row[k]+(x-k)*(row[k+1]-row[k]);
  }

  // Both diagnostic curves already have the same background removed.
  // Fit A exp[-(i-center)^2/(2 sigma^2)] in sample coordinates.
  function fitGaussian(values) {
    const n=values.length;
    let m=0, lo=Infinity, hi=-Infinity, first=n, last=-1;
    for(let i=0;i<n;i++){
      const v=values[i];
      if(!Number.isFinite(v))continue;
      m++;lo=Math.min(lo,v);hi=Math.max(hi,v);
      first=Math.min(first,i);last=i;
    }
    if(m<3||hi===lo||hi<=0)return null;
    function evaluate(center,sigma,derivatives=false) {
      if(center<first||center>last||!(sigma>0))return null;
      let h=0,h1=0,h2=0,h3=0,h4=0,y=0,y1=0,y2=0;
      const start=Math.max(first,Math.floor(center-10*sigma));
      const stop=Math.min(last,Math.ceil(center+10*sigma));
      for(let i=start;i<=stop;i++){
        if(!Number.isFinite(values[i]))continue;
        const z=(i-center)/sigma, u=Math.exp(-0.5*z*z), v=u*u, w=values[i]*u;
        h+=v;y+=w;
        if(derivatives){
          y1+=z*w;y2+=z*z*w;
          h1+=z*v;h2+=z*z*v;h3+=z*z*z*v;h4+=z*z*z*z*v;
        }
      }
      if(!(h>0&&y>0))return null;
      const amplitude=y/h;
      const fit={center,sigma,amplitude,score:amplitude*y};
      if(!derivatives)return fit;
      // Normal equations for center/sigma and log(sigma), after projecting
      // the two derivative columns off the amplitude column.
      fit.xx=h2-h1*h1/h;
      fit.xy=h3-h1*h2/h;
      fit.yy=h4-h2*h2/h;
      fit.dx=y1/amplitude-h1;fit.dy=y2/amplitude-h2;
      return fit;
    }
    // Initialize at the strongest boxcar location for each dyadic width.
    // Prefix sums avoid a scan of every Gaussian at every time index.
    const sums=new Float64Array(n+1), valid=new Uint32Array(n+1);
    for(let i=first;i<=last;i++){
      const ok=Number.isFinite(values[i]);
      sums[i+1]=sums[i]+(ok?values[i]:0);
      valid[i+1]=valid[i]+Number(ok);
    }
    let best=null;
    for(let w=1;w<=last-first+1;w*=2){
      let center=NaN, peak=0;
      for(let i=first;i+w<=last+1;i++){
        const k=valid[i+w]-valid[i], area=sums[i+w]-sums[i];
        if(k===0||area<=0)continue;
        const score=area*area/k;
        if(score>peak){peak=score;center=i+(w-1)/2;}
      }
      if(!Number.isFinite(center))continue;
      const r=evaluate(center,Math.max(0.5,w/FWHM));
      if(r&&(!best||r.score>best.score))best=r;
    }
    if(!best)return null;
    // Damped Gauss-Newton refinement.
    let lambda=0.001;
    for(let iter=0;iter<60;iter++){
      const r=evaluate(best.center,best.sigma,true);
      const a=r.xx+lambda,d=r.yy+lambda,det=a*d-r.xy*r.xy;
      if(!(det>0))break;
      const x=(d*r.dx-r.xy*r.dy)/det, y=(a*r.dy-r.xy*r.dx)/det;
      if(Math.hypot(x,y)<1e-8)break;
      const center=Math.max(first,Math.min(last,r.center+x*r.sigma));
      const trial=evaluate(center,r.sigma*Math.exp(y));
      if(trial&&trial.score>best.score){best=trial;lambda*=0.3;}
      else lambda*=10;
    }
    const {center,sigma,amplitude}=best;
    return {center,sigma,amplitude,width:FWHM*sigma};
  }

  // Estimate the common receiver background in recorded counts, including
  // clipping and rounding. Never fit the other peaks as a constant offset.
  function offPulseStats(rows,off) {
    if(!off)return null;
    const n=rows[0].length, count=off.before+n-off.after;
    if(!count)return null;
    // Center before squaring so that weak noise on a large 32-bit pedestal
    // is not lost when subtracting two nearly equal second moments.
    const anchor=rows[0][off.before?0:off.after];
    let sum=0,squares=0;
    for(const row of rows){
      for(let i=0;i<off.before;i++){
        const v=row[i]-anchor;sum+=v;squares+=v*v;
      }
      for(let i=off.after;i<n;i++){
        const v=row[i]-anchor;sum+=v;squares+=v*v;
      }
    }
    const size=rows.length*count;
    return {baseline:(sum+anchor*size)/size,count,
            variance:Math.max(0,(squares-sum*sum/size)/(size-1))};
  }

  // A single trial DM. Screen the frequency-averaged series with boxcars
  // (Petroff et al. 2019, sec. 4.1; Tianlai search settings, Table 2).
  // This check does not set the boundaries of the spectroscopic window.
  function candidate(profile,shifts,background) {
    // A mostly zero 1- or 2-bit time series can have a zero median absolute
    // deviation even when the receiver recorded measurable noise.
    if(!background.variance)return null;
    const variance=background.variance/shifts.length;
    // A sum of w consecutive linearly interpolated samples uses w-1 full
    // weights and endpoints 1-u and u. Their squared sum is w-2u(1-u).
    let loss=0;
    for(const shift of shifts){
      const u=shift-Math.floor(shift);loss+=2*u*(1-u);
    }
    loss/=shifts.length;
    const sums=new Float64Array(profile.length+1);
    for(let i=0;i<profile.length;i++)sums[i+1]=sums[i]+profile[i];
    for(let w=1;w<=128&&w<=profile.length;w*=2){
      // Estimating the common baseline adds w^2 / count to the variance
      // factor. This is conservative for windows overlapping the margins.
      const threshold=8*Math.sqrt(variance*(w-loss+w*w/background.count));
      for(let i=w;i<sums.length;i++)if(sums[i]-sums[i-w]>=threshold)return true;
    }
    return false;
  }

  // The fit uses native sample positions. Report a width only when both
  // half-maxima lie within the measured centers and the width is resolved.
  function halfMaximum(fit,length,origin,step) {
    const width=fit.width;
    const left=fit.center-width/2, right=fit.center+width/2;
    if(!(left>=0&&right<=length-1&&width>=1))return null;
    return {low:origin+left*step,high:origin+right*step,width:width*step,
            first:Math.ceil(left),last:Math.floor(right)};
  }

  // Spitler et al. (2018), sec. 3.2: fit the total time profile and
  // average the recorded signal during its FWHM. No component information.
  function measure({rows,freq,n,dt,t0,off,s:{reference_frequency_mhz:ref}},trial) {
    const shifts=freq.map(f=>delay(f,trial,ref)/dt);
    const start=Math.ceil(-Math.min(...shifts)), end=Math.floor(n-1-Math.max(...shifts));
    const background=offPulseStats(rows,off);
    const baseline=background?.baseline??null;
    const result={trial,origin:t0+start*dt,dt,baseline,profile:null,gate:null,counts:null,span:null};
    if(baseline===null||end-start+1<4)return result;
    const profile=result.profile=new Float64Array(end-start+1);
    for(let j=0;j<freq.length;j++){
      const shift=shifts[j],row=rows[j];
      // The common interval guarantees two neighbors except at its last sample.
      const last=profile.length-1;
      for(let i=0;i<last;i++){
        const x=start+i+shift, k=Math.floor(x), v=row[k];
        profile[i]+=v+(x-k)*(row[k+1]-v);
      }
      profile[last]+=sample(row,start+last+shift);
    }
    for(let i=0;i<profile.length;i++)profile[i]=profile[i]/freq.length-baseline;
    result.candidate=candidate(profile,shifts,background);
    if(result.candidate===false)return result;
    const time=result.timeFit=fitGaussian(profile);
    if(!time)return result;
    const gate=result.gate=halfMaximum(time,profile.length,result.origin,dt);
    if(!gate)return result;
    gate.count=gate.last-gate.first+1;
    result.counts=freq.map((f,j)=>{
      let sum=0;
      for(let i=gate.first;i<=gate.last;i++)sum+=sample(rows[j],start+i+shifts[j]);
      return sum/gate.count-baseline;
    });
    const spec=result.spectralFit=fitGaussian(result.counts);
    if(spec)result.span=halfMaximum(spec,freq.length,freq[0],freq[1]-freq[0]);
    return result;
  }

  // Work on the native grid, using linear interpolation and no wrap. Only
  // when displaying a wide interval combine adjacent native samples by max.
  function renderGrid(data, trial, domain, pixels=850) {
    const {s,freq,n,rows,dt,t0}=data;
    const start=Math.floor((domain[0]-t0)/dt), last=Math.ceil((domain[1]-t0)/dt);
    const length=last-start+1;
    const cols=Math.min(pixels,length);
    // Every 32-bit integer must survive pooling and cursor readout exactly.
    const Display=data.nbit===32?Float64Array:Float32Array;
    const image=new Display(cols*freq.length).fill(NaN);
    // A shared axis and a mismatched trial DM can place short recordings
    // millions of samples apart. Visit the actual data in each pixel bin,
    // never a single representative sample or a huge array of empty times.
    const shifts=freq.map(f=>delay(f,trial,s.reference_frequency_mhz)/dt);
    const commonStart=Math.max(start,Math.ceil(-Math.min(...shifts)));
    const commonEnd=Math.min(last,Math.floor(n-1-Math.max(...shifts)));
    const profile=new Float64Array(Math.max(0,commonEnd-commonStart+1));
    const edges=Float64Array.from({length:cols+1},(_,k)=>start+Math.ceil(k*length/cols));
    for(let j=0;j<freq.length;++j) {
      const row=rows[j], offset=(freq.length-j-1)*cols;
      const shift=shifts[j];
      const left=Math.max(start,Math.ceil(-shift)),right=Math.min(last,Math.floor(n-1-shift));
      if(left>right)continue;
      const firstBin=Math.floor((left-start)*cols/length);
      const lastBin=Math.floor((right-start)*cols/length);
      for(let k=firstBin;k<=lastBin;k++){
        const from=Math.max(left,edges[k]),to=Math.min(right+1,edges[k+1]);
        let max=0;
        if(!trial){
          for(let i=from;i<to;i++){
            const v=row[i];
            profile[i-commonStart]+=v;
            max=Math.max(max,v);
          }
        }else{
          for(let i=from;i<to;i++){
            const v=sample(row,i+shift);
            if(i>=commonStart&&i<=commonEnd)profile[i-commonStart]+=v;
            max=Math.max(max,v);
          }
        }
        image[offset+k]=max;
      }
    }
    const trace=new Display(cols).fill(NaN);
    for(let i=0;i<profile.length;i++) {
      const k=Math.floor((commonStart+i-start)*cols/length), v=profile[i]/freq.length;
      if(!(trace[k]>=v)) trace[k]=v;
    }
    const lo=t0+(start-.5)*dt, hi=t0+(last+.5)*dt;
    return {lo,hi,cols,image,trace,oversize:false,trial,native:length};
  }

  function json(scene,data) {
    return {format:"frb-studio-3",signal:data.s,comparison_dm_pc_cm3:[scene.trial],
      display:{id:scene.id,linked:scene.linked,noise_counts:scene.noise,baseline_counts:scene.baseline,
        depth:scene.depth,bandwidth:scene.bandwidth,step:scene.step,nbit:scene.nbit}};
  }
  function images(data,trial,shared,pixels=1024,reuseRaw=false) {
    const domains=[bounds(data.s,0),bounds(data.s,trial)];
    if(shared){
      const common=[Math.min(domains[0][0],domains[1][0]),Math.max(domains[0][1],domains[1][1])];
      domains.fill(common);
    }
    return domains.map((d,i)=>!i&&reuseRaw?null:renderGrid(data,i?trial:0,d,pixels));
  }
  function project(data,trial,shared,reuseRaw=false) {
    if(data.measurement?.trial!==trial)data.measurement=measure(data,trial);
    return images(data,trial,shared,1024,reuseRaw);
  }

  // Workers are self-contained so both file:// and the offline bundle work.
  function createWorker(kind='record') {
    const script=new Blob(['globalThis.FRBModulation=',FRBModulation.toString(),';(',
      initPhysics.toString(),')(',JSON.stringify(kind),');'],{type:'text/javascript'});
    const url=URL.createObjectURL(script);
    try{return new Worker(url);}finally{URL.revokeObjectURL(url);}
  }
  // Keep a small pool warm. Only the channel synthesis is parallel; sums,
  // fits and CSV rows retain their original channel order.
  const pool=[];
  async function parallelRecord(scene,progress) {
    const meta=prepare(scene), nf=meta.freq.length;
    const count=Math.min(6,(navigator.hardwareConcurrency||2)-1,nf,Math.floor(nf*meta.n/1200000));
    if(count>=2 && typeof Worker!=='undefined'){
      try{
        while(pool.length<count)pool.push(createWorker('channels'));
        const completed=new Uint32Array(count);
        const tasks=pool.slice(0,count).map((w,k)=>new Promise((resolve,reject)=>{
          w.onmessage=({data})=>{
            if(data.done===undefined){resolve(data);return;}
            // Each worker reports its own completed channels, in any order.
            completed[k]=data.done;
            progress(completed.reduce((a,b)=>a+b,0));
          };
          w.onerror=e=>{e.preventDefault();reject(e);};
          w.postMessage({scene,meta,report:!!progress,first:Math.floor(k*nf/count),stop:Math.floor((k+1)*nf/count)});
        }));
        return combine(meta,await Promise.all(tasks));
      }catch{
        for(const w of pool)w.terminate();
        pool.length=0;
      }
    }
    return combine(meta,[synthesize(scene,meta,0,nf,1,progress)]);
  }
  if(role==='channels'){
    self.onmessage=({data:{scene,meta,first,stop,report}})=>{
      const part=synthesize(scene,meta,first,stop,1,report?done=>self.postMessage({done}):null);
      self.postMessage(part,[part.codes.buffer]);
    };
  }else if(role){
    let record;
    self.onmessage=async({data:{scene,trial,shared,job,exportCSV,reuseRaw,showProgress}})=>{
      try{
        if(exportCSV){
          const file=csv(record,progress=>self.postMessage({job,progress}));
          self.postMessage({job,file});
          return;
        }
        let result;
        if(role==='preview')result=preview(scene,shared,reuseRaw);
        else{
          if(scene){
            record=null;
            let last=0;
            const report=done=>{
              const generated=Math.floor(100*done/scene.signal.channel_count);
              if(generated>last && (generated-last>=4||generated===100)){
                last=generated;
                self.postMessage({job,generated});
              }
            };
            record=await parallelRecord(scene,showProgress?report:null);
          }
          const grids=project(record,trial,shared,reuseRaw);
          const {rows,...summary}=record;
          result={summary,grids};
        }
        self.postMessage({job,...result},result.grids.filter(Boolean).flatMap(g=>[g.image.buffer,g.trace.buffer]));
      }catch(error){
        self.postMessage({job,error:String(error)});
      }
    };
  }
  globalThis.FRB={delay,spectrum,pulse,bounds,grid,generate,renderGrid,sample,
                  newScene,setBits,json,band,clone,componentTime,measure,csv,plan,project,createWorker,preview};
})();
