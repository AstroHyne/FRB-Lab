"""Exercise FRB Lab's native counts and both projections at the UI limits."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from render_scene import render_scene

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser engine needs Node.js")


def run_js(source):
    preamble = """
    const a = require('node:assert/strict');
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    function scene(id='narrow', dm=0, channels=64) {
      const q=FRB.newScene(id);
      q.signal.channel_count=channels;
      q.signal.dm_pc_cm3=q.trial=dm;
      return q;
    }
    """
    return subprocess.check_output(["node", "-e", preamble + source], cwd=ROOT / "web", text=True)


def test_simulator_controls_and_native_measurements():
    run_js("""
    const mean=x=>x.reduce((s,v)=>s+v,0)/x.length;
    function check(q){
      const plan=FRB.plan(q);
      a.ok(plan.fits);
      const d=FRB.generate(q), s=d.s, nf=d.freq.length;
      a.equal(d.dt,q.step||plan.autoStep);
      a.equal(d.n*nf,plan.cells);
      a.ok(d.rawMin>=0 && d.rawMax<=2**q.nbit-1);
      a.ok(Number.isFinite(d.peak));
      a.ok(d.gains.every(v=>Number.isFinite(v)&&v>=1-q.depth));
      a.ok(d.freq[0]>s.frequency_min_mhz && d.freq.at(-1)<s.frequency_max_mhz);
      for(const g of FRB.project(d,q.trial,false)){
        a.ok(Number.isFinite(g.lo)&&Number.isFinite(g.hi)&&g.lo<g.hi);
        a.equal(g.image.length,nf*g.cols);
        a.equal(g.trace.length,g.cols);
        a.ok(g.image.some(Number.isFinite));
        a.ok(g.image.every(v=>Number.isNaN(v)||(v>=0&&v<=d.maxCode)));
      }
      const m=d.measurement;
      if(m.profile)a.ok(m.profile.every(Number.isFinite));
      if(m.gate){
        a.ok(m.gate.width>=d.dt && m.gate.count>0);
        a.equal(m.counts.length,nf);
        const t=mean(m.profile.slice(m.gate.first,m.gate.last+1));
        a.ok(Math.abs(t-mean(m.counts))<=1e-10*d.maxCode);
      }else a.equal(m.counts,null);
      if(m.span){
        a.ok(m.span.low>=d.freq[0]-1e-8 && m.span.high<=d.freq.at(-1)+1e-8);
        a.ok(m.span.width>0 && Math.abs(m.span.high-m.span.low-m.span.width)<1e-8);
        a.ok(FRB.delay(m.span.low,s.dm_pc_cm3,m.span.high)>=0);
      }
      return d;
    }
    for(const id of Object.keys(FRBPresets)){
      const q=FRB.newScene(id);q.signal.channel_count=256;
      const d=check(q);
      a.ok(d.measurement.gate,id);
      for(const b of [1,2,4,8,16,32]){
        FRB.setBits(q,b);
        const p=FRB.plan(q);
        a.equal(p.n,d.n);a.equal(p.dt,d.dt);
      }
    }
    // Exercise every width, shift, slope and drift control on an affordable
    // grid so that extreme values are actually projected and fitted.
    for(const [key,values] of Object.entries({
      width_ms:[.001,4,80],drift_rate:[-200,-.1,0,.1,200],
      center_freq_mhz:[100,1250,8000],spectral_fwhm_mhz:[1,150,4000],
      spectral_index:[-8,-2,0,1,8],spectral_ref_freq_mhz:[100,1250,8000]
    })){
      for(const value of values){
        const q=scene(),c=q.signal.components[0];
        if(key==='spectral_index'||key==='spectral_ref_freq_mhz'){
          c.spectral_model='gaussian_power_law';c.spectral_index=-2;
        }
        c[key]=value;check(q);
      }
    }
    for(const factor of [.1,1,10]){
      const q=scene('cascade');
      const shifts=[100-1110,0,8000-1405];
      for(const shift of shifts){
        const variant=FRB.clone(q);
        for(const c of variant.signal.components){
          c.width_ms*=factor;c.spectral_fwhm_mhz*=factor;c.center_freq_mhz+=shift;
        }
        check(variant);
      }
    }
    for(const rate of [-8,0,8]){
      const q=scene('tilted');q.signal.components[0].spectral_index=rate;
      a.equal(check(q).measurement.span,null);
    }
    for(const tau of [0,.0001,3,50])for(const beta of [0,4,6]){
      const q=scene();q.signal.scattering_ms=tau;q.signal.scattering_index=beta;
      check(q);
    }
    for(const [lo,hi] of [[100,120],[100,8000],[7980,8000]]){
      const q=scene('P05',5000);
      Object.assign(q.signal,{frequency_min_mhz:lo,frequency_max_mhz:hi});
      check(q);
    }
    for(const dm of [0,410,5000]){
      const q=scene('narrow',dm);
      for(const trial of [0,dm,5000]){
        q.trial=trial;q.linked=dm===trial;
        const d=check(q);
        if(trial===5000&&dm===0)a.equal(d.measurement.profile,null);
      }
    }
    for(const nbit of [1,2,4,8,16,32]){
      const q=scene();FRB.setBits(q,nbit);
      const max=2**nbit-1;
      for(const [level,base,noise] of [[max/(2**32-1),0,0],[max,max,max],[max,max,0]]){
        q.signal.amplitude=level;q.baseline=base;q.noise=noise;
        const d=check(q);
        if(base===max&&noise===0){
          a.equal(d.rawMin,max);a.equal(d.measurement.gate,null);
        }
      }
    }
    for(const seed of [0,2026,0xffffffff])for(const depth of [0,.5,1]){
      for(const bandwidth of [.1,12,1000]){
        const q=scene();q.depth=depth;q.bandwidth=bandwidth;q.signal.random_seed=seed;
        const d=check(q);
        a.deepEqual(d.gains,FRB.generate(q).gains);
        if(!depth)a.ok(d.gains.every(x=>x===1));
      }
    }
    for(const n of [64,128,256,512,1024,2048,4096,8192])check(scene('narrow',0,n));
    for(const dt of [0,.0001,.001,.01,.049152,.098304,.196608,.1,.5,1]){
      const q=scene();q.step=dt;
      if(dt&&dt<.01)q.signal.components[0].width_ms=.004;
      check(q);
    }
    const heavy=scene('tail',5000,8192);
    Object.assign(heavy.signal,{frequency_min_mhz:100,scattering_ms:50,scattering_index:6});
    heavy.step=.0001;
    a.equal(FRB.plan(heavy).fits,false);
    a.throws(()=>FRB.generate(heavy),/Grid/);
    """)


def test_shared_axis_keeps_short_pulses_and_real_missing_regions():
    run_js("""
    const q=scene('micro');q.trial=5000;q.linked=false;
    const d=FRB.generate(q);
    const [raw,corrected]=FRB.project(d,q.trial,true);
    a.ok(raw.native>1e7 && d.n<500);
    a.equal(raw.lo,corrected.lo);a.equal(raw.hi,corrected.hi);
    a.equal(Math.max(...raw.image.filter(Number.isFinite)),d.rawMax);
    a.ok(corrected.image.some(Number.isFinite));
    a.ok(corrected.trace.every(Number.isNaN));
    a.ok(raw.image.includes(NaN));
    // A very narrow peak in a long record, away from any bin center.
    const row=new Uint32Array(200001);row[1024]=2**32-1;
    const input={s:d.s,n:row.length,dt:1,t0:0,nbit:32,freq:Float64Array.of(1250),rows:[row]};
    const g=FRB.renderGrid(input,0,[-1000,201000],300);
    a.equal(Math.max(...g.image.filter(Number.isFinite)),row[1024]);
    a.deepEqual(g.image,g.trace);
    """)


def test_quantized_background_with_no_signal():
    run_js("""
    // Sparse raw noise can make the median absolute deviation vanish.
    // Screen these records using measured off-pulse noise instead.
    for(const [bits,nf,dm,noise] of [[1,256,2,32],[1,256,500,32],[2,64,0,4],[2,64,500,4]]){
      const q=scene('narrow',dm,nf);q.noise=noise;FRB.setBits(q,bits);
      q.signal.components[0].center_freq_mhz=8000;
      const d=FRB.generate(q),m=FRB.measure(d,q.trial);
      a.equal(d.peak,0);a.ok(d.rawMax>d.rawMin);
      a.equal(m.candidate,false);a.equal(m.gate,null);a.equal(m.span,null);
    }
    """)


def test_bright_power_law_wings_match_full_python_replay():
    output = run_js("""
    for(const [ref,alpha,lo,hi,tau,beta] of [
      [100,8,7980,8000,0,0],[100,8,7980,8000,1,0],
      [100,8,1000,1500,3,4],[8000,-8,100,120,1,0]
    ]){
      const q=scene('tilted');FRB.setBits(q,32);q.noise=0;q.depth=.5;
      Object.assign(q.signal,{frequency_min_mhz:lo,frequency_max_mhz:hi,
                              scattering_ms:tau,scattering_index:beta});
      Object.assign(q.signal.components[0],{spectral_ref_freq_mhz:ref,spectral_index:alpha});
      const d=FRB.generate(q);
      a.equal(FRB.measure(d,0).baseline,q.baseline);
      console.log(JSON.stringify([FRB.json(q,d),d.rows.map(row=>Array.from(row))]));
    }
    """)
    for line in output.splitlines():
        scene, codes = json.loads(line)
        np.testing.assert_array_equal(codes, render_scene(scene)["raw"])
