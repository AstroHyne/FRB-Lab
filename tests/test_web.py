"""Check browser scene replay without requiring a web server or a browser."""

from dataclasses import asdict
from html import unescape
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
import pytest

from frb_simulator import resolved_components, simulate
from morphologies import PRESETS, preset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from render_scene import render_scene


def test_offline_bundle_is_current():
    """Ensure the offline page and generated preset list match the sources."""
    web = ROOT / "web"
    sys.path.insert(0, str(web))
    try:
        spec = importlib.util.spec_from_file_location("frb_web_build", web / "build.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        from export_presets import collect
    finally:
        sys.path.remove(str(web))
    presets = (web / "presets.js").read_text(encoding="utf-8")
    assert json.loads(presets.split("globalThis.FRBPresets = ", 1)[1].rstrip(";\n")) == collect()
    page = (ROOT / "FRB-Lab.html").read_text(encoding="utf-8")
    assert page == builder.build()
    assert 'src="' not in page and 'rel="stylesheet"' not in page
    assert "Thinking Park" in page and "<canvas" in page


def example():
    model = preset("cascade")
    signal = asdict(model)
    signal["components"] = [asdict(c) for c in resolved_components(model)]
    return dict(format="frb-studio-1", signal=signal, comparison_dm_pc_cm3=[0.0],
                display=dict(noise=0.0, depth=0.0, bandwidth=10.0))


def test_cli_replay_and_no_overwrite(tmp_path):
    scene = tmp_path / "scene.json"
    scene.write_text(json.dumps(example()), encoding="utf-8")
    output = tmp_path / "out" / "scene.npz"
    cmd = [sys.executable, "-I", "-B", str(ROOT / "examples/render_scene.py"),
           str(scene), "--output", str(output)]
    subprocess.run(cmd, check=True)
    with np.load(output, allow_pickle=False) as result:
        np.testing.assert_allclose(result["raw"], simulate(preset("cascade")).intensity)
        np.testing.assert_array_equal(result["raw"], result["dedispersed"])
        assert json.loads(result["metadata_json"].item()) == example()
        assert result["raw"].shape == (len(result["frequency_mhz"]), len(result["time_ms"]))
    output.write_bytes(b"keep")
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert output.read_bytes() == b"keep"


def test_prevent_oversized_scene():
    scene = example()
    scene["signal"]["components"] *= 5
    with pytest.raises(ValueError, match="components"):
        render_scene(scene)
    scene = example()
    scene["signal"].update(channel_count=512, time_start_ms=0, time_stop_ms=10000,
                           time_resolution_ms=1)
    with pytest.raises(ValueError, match="grid"):
        render_scene(scene)


@pytest.mark.parametrize("nbit", [1, 2, 4, 8, 12, 16])
def test_unsigned_codes_and_saturation(nbit):
    scene = example()
    scene["format"] = "frb-studio-2"
    scene["display"]["nbit"] = nbit
    scene["signal"]["amplitude"] = 10.0
    result = render_scene(scene)
    intensity = 10.0 * simulate(preset("cascade")).intensity
    limit = 2**nbit - 1
    expected = np.floor(np.clip((intensity + 0.25) / 2, 0, 1) * limit + 0.5)
    assert result["raw"].dtype == (np.uint8 if nbit <= 8 else np.uint16)
    assert result["raw"].max() == limit
    np.testing.assert_array_equal(result["raw"], expected)
    np.testing.assert_array_equal(result["dedispersed"], expected)  # zero trial DM


def test_legacy_v2_calibration_is_metadata_only():
    scene = example()
    scene["format"] = "frb-studio-2"
    scene["display"]["noise"] = 0.5
    scene["comparison_dm_pc_cm3"] = [72.4]
    result = render_scene(scene)
    assert result["raw"].dtype == np.uint8
    assert result["raw"].min() == 0 and result["raw"].max() == 255
    assert np.isnan(result["dedispersed"]).any()
    assert np.any(np.modf(result["dedispersed"])[0] > 0)
    scene["display"]["calibration"] = dict(baseline_counts=32, jy_per_count=0.003)
    calibrated = render_scene(scene)
    assert json.loads(calibrated["metadata_json"]) == scene
    for key in ("raw", "dedispersed"):
        np.testing.assert_array_equal(result[key], calibrated[key])


def counts_scene():
    scene = example()
    scene["format"] = "frb-studio-3"
    scene["signal"]["amplitude"] = 128
    scene["display"] = dict(nbit=8, baseline_counts=32, noise_counts=0,
                            depth=0.0, bandwidth=10.0)
    return scene


@pytest.mark.parametrize("amplitude,peak", [(128, 160), (128.5, 161), (250, 255)])
def test_counts_at_pulse_center_and_off_pulse(amplitude, peak):
    # A flat spectrum, zero DM, no noise and a time cell centered at 0 ms.
    scene = counts_scene()
    scene["signal"].update(amplitude=amplitude, dm_pc_cm3=0, channel_count=8,
                           time_start_ms=-10.125, time_stop_ms=10.125,
                           time_resolution_ms=0.25,
                           components=[asdict(c) for c in resolved_components(preset("P05"))])
    result = render_scene(scene)
    assert result["raw"].dtype == np.uint8
    assert result["time_ms"][40] == 0
    np.testing.assert_array_equal(result["raw"][:, 40], peak)
    np.testing.assert_array_equal(result["raw"][:, [0, -1]], 32)
    np.testing.assert_array_equal(result["raw"], result["dedispersed"])
    assert json.loads(result["metadata_json"]) == scene


@pytest.mark.parametrize("key,value", [("baseline_counts", -1), ("baseline_counts", 256),
                                       ("baseline_counts", None), ("baseline_counts", np.nan),
                                       ("noise_counts", -1), ("noise_counts", np.inf),
                                       ("noise_counts", False), ("noise", 0), ("calibration", {})])
def test_counts_reject_invalid_or_mixed_units(key, value):
    scene = counts_scene()
    scene["display"][key] = value
    with pytest.raises(ValueError, match=key):
        render_scene(scene)


@pytest.mark.parametrize("rho", [None, 0.0, 0.7])
@pytest.mark.parametrize("version", [2, 3])
def test_channel_noise_statistics_across_slabs(rho, version):
    if version == 3:
        scene = counts_scene()
        scene["display"].update(nbit=16, baseline_counts=8192, noise_counts=1000)
        baseline, sigma = 8192, 1000
    else:
        scene = example()
        scene["format"] = "frb-studio-2"
        scene["display"].update(nbit=16, noise=0.03)
        baseline, sigma = 65535 / 8, 65535 * 0.03 / 2
    # Only archived scenes explicitly specify a channel correlation.
    if rho is not None:
        scene["display"]["rho"] = rho
    expected_corr = rho if rho is not None else 0.0
    # Negligible source, 192 × 2600 samples spanning two computational slabs.
    scene["signal"].update(amplitude=1e-10, time_start_ms=-100, time_stop_ms=420,
                           time_resolution_ms=0.2)
    x = render_scene(scene)["raw"].astype(float) - baseline
    corr = np.corrcoef(x)
    np.testing.assert_allclose(x.mean(), 0, atol=10)
    np.testing.assert_allclose(x.std(), sigma, rtol=0.01)
    np.testing.assert_allclose(corr[95, 96], expected_corr, atol=0.06)
    for lag in (1, 2):
        np.testing.assert_allclose(np.diag(corr, lag).mean(), expected_corr**lag, atol=0.01)
    np.testing.assert_allclose((x[:, 1:] * x[:, :-1]).mean() / x.var(), 0, atol=0.01)


@pytest.mark.parametrize("key,value", [("nbit", 0), ("nbit", 17), ("nbit", 1.5),
                                       ("nbit", True), ("rho", -0.2), ("rho", 1.0)])
def test_invalid_receiver_settings(key, value):
    scene = example()
    scene["format"] = "frb-studio-2"
    scene["display"][key] = value
    with pytest.raises(ValueError, match=key):
        render_scene(scene)


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js cross-check")
def test_bit_depth_preserves_fraction_of_full_scale_and_csv_contains_raw_counts():
    code = r"""
    const check = require('node:assert/strict');
    globalThis.Blob ??= require('node:buffer').Blob;
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    const scene = FRB.newScene('P05');
    scene.signal.channel_count = 4;
    scene.signal.dm_pc_cm3 = scene.trial = 0;
    for (let b=1; b<=16; b++) {
      FRB.setBits(scene,b);
      const maxCode = 2**b - 1;
      check.ok(Math.abs(scene.signal.amplitude/maxCode - 128/255) < 1e-12);
      check.ok(Math.abs(scene.noise/maxCode - 4/255) < 1e-12);
      check.ok(Math.abs(scene.baseline/maxCode - 32/255) < 1e-12);
      const data = FRB.generate(scene);
      check.equal(data.maxCode,maxCode);
      const values = data.rows.flatMap(row=>Array.from(row));
      check.equal(data.rawMin,Math.min(...values));
      check.equal(data.rawMax,Math.max(...values));
      check.ok(data.rawMin>=0 && data.rawMax<=maxCode);
    }
    FRB.setBits(scene,4);
    scene.noise=32;
    const data=FRB.generate(scene);
    check.ok(data.clipped>0);
    check.equal(data.rawMin,0);
    check.equal(data.rawMax,15);
    FRB.csv(data).text().then(csv=>{
      const [header, ...lines] = csv.trim().split('\n');
      check.match(header,/4bit_counts/);
      check.equal(lines.length,data.freq.length);
      lines.forEach((line,j)=>{
        const [freq,...samples] = line.split(',').map(Number);
        check.equal(freq,data.freq[j]);
        check.deepEqual(samples,Array.from(data.rows[j]));
      });
    }).catch(err=>{console.error(err);process.exitCode=1;});
    """
    subprocess.run(["node", "-e", code], cwd=ROOT / "web", check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js cross-check")
def test_web_presets_and_modified_scene():
    # Compare every native sample before pixel pooling. The process writes a
    # JSON header and typed arrays in the same host byte order as NumPy.
    code = """
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    const id = process.argv[1];
    const scene = FRB.newScene(id === 'custom' ? 'cascade' : id);
    if ('rho' in scene) throw new Error('Unexpected receiver correlation setting');
    if (id === 'custom') {
      scene.signal.scattering_ms = 1.6;
      scene.signal.scattering_index = 3.5;
      scene.signal.random_seed = 0xffffffff;
      scene.depth = 0.84;
      FRB.setBits(scene,12);
      scene.signal.amplitude = 1500;
      scene.noise = 85;
      scene.baseline = 440.5;
      scene.trial = 72.4;
      scene.linked = false;
    }
    const data = FRB.generate(scene);
    console.log(JSON.stringify({scene:FRB.json(scene,data), gains:Array.from(data.gains)}));
    for (const row of data.rows) {
      const codes = scene.nbit <= 8 ? Uint8Array : Uint16Array;
      if (!(row instanceof codes)) throw new Error("Unexpected sample type");
      process.stdout.write(Buffer.from(Float64Array.from(row).buffer));
    }
    data.rows.forEach((row,j) => {
      const shift = FRB.delay(data.freq[j], scene.trial, data.s.reference_frequency_mhz)/data.dt;
      const corrected = Float64Array.from(row, (_,i) => FRB.sample(row,i+shift));
      process.stdout.write(Buffer.from(corrected.buffer));
    });
    """
    for name in [*PRESETS, "custom"]:
        stream = subprocess.check_output(["node", "-e", code, name], cwd=ROOT / "web")
        header, body = stream.split(b"\n", 1)
        check = json.loads(header)
        assert check["scene"]["format"] == "frb-studio-3"
        assert check["scene"]["signal"]["amplitude"] == (1500 if name == "custom" else 128)
        display = check["scene"]["display"]
        assert display["nbit"] == (12 if name == "custom" else 8)
        assert "rho" not in display
        assert display["noise_counts"] == (85 if name == "custom" else 4)
        assert display["baseline_counts"] == (440.5 if name == "custom" else 32)
        assert "calibration" not in display and "noise" not in display
        result = render_scene(check["scene"])
        grids = np.frombuffer(body, dtype=np.float64).reshape(2, *result["raw"].shape)
        np.testing.assert_allclose(result["gains"], check["gains"], atol=2e-12, rtol=0)
        np.testing.assert_array_equal(result["raw"], grids[0], err_msg=f"{name} raw")
        np.testing.assert_allclose(result["dedispersed"], grids[1],
                                   atol=2e-10, rtol=1e-10, equal_nan=True,
                                   err_msg=f"{name} dedispersed")


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js cross-check")
def test_dedispersed_window_spectrum_and_drift():
    code = """
    const check = require('node:assert/strict');
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    // Only the recorded counts, grid and the off-pulse margins are available.
    for (const id of Object.keys(FRBPresets)) {
      const scene=FRB.newScene(id), {rows,n,freq,t0,dt,s,off}=FRB.generate(scene);
      const ref=s.reference_frequency_mhz;
      const record={rows,n,freq,t0,dt,off,s:{reference_frequency_mhz:ref}};
      const m=FRB.measure(record,scene.trial);
      const {gate,span,timeFit,counts,profile,baseline}=m;
      let sumOff=0, nOff=0;
      for(const row of rows)for(let i=0;i<n;i++){
        if(i<off.before||i>=off.after){sumOff+=row[i];nOff++;}
      }
      check.equal(baseline,sumOff/nOff);
      check.ok(gate && gate.count>0, id);
      const start=Math.round((m.origin-t0)/dt);
      const halfWidth=Math.sqrt(2*Math.log(2))*timeFit.sigma;
      check.equal(gate.first,Math.ceil(timeFit.center-halfWidth));
      check.equal(gate.last,Math.floor(timeFit.center+halfWidth));
      check.equal(gate.count,gate.last-gate.first+1);
      const total=new Float64Array(gate.count);
      for (let j=0;j<freq.length;j++){
        let sum=0;
        const shift=FRB.delay(freq[j],scene.trial,ref)/dt;
        for(let i=gate.first;i<=gate.last;i++){
          const x=start+i+shift, k=Math.floor(x), u=x-k;
          const value=(1-u)*rows[j][k]+u*rows[j][k+1];
          sum+=value;
          total[i-gate.first]+=value;
        }
        check.ok(Math.abs(sum/gate.count-baseline-counts[j])<1e-9,id);
      }
      total.forEach((v,i)=>check.ok(Math.abs(v/freq.length-baseline-profile[gate.first+i])<1e-9,id));
      const mean=x=>x.reduce((a,b)=>a+b,0)/x.length;
      check.ok(Math.abs(mean(profile.slice(gate.first,gate.last+1))-mean(counts))<1e-9,id);
      if(id==='P01'){
        check.ok(Math.abs(gate.width-2)<.05 && gate.count===12);
        check.ok(Math.abs(baseline-32)<.1);
        check.ok(Math.min(...counts)<0);
        check.ok(Math.abs(span.low-1225)<1 && Math.abs(span.high-1275)<1);
        check.ok(FRB.delay(span.low,500,span.high)<FRB.delay(1000,500,1500)/10);
        const shifted=FRB.measure(record,499);
        check.notDeepEqual(shifted.counts,counts);
        check.equal(shifted.baseline,baseline);
        check.equal(FRB.measure(record,3000).gate,null);
      }
      if(id==='P05')check.equal(span,null);  // no pair of in-band half-maxima
    }
    const scene=FRB.newScene('P01'),s=scene.signal,c=s.components[0];
    c.drift_rate = -20;
    check.deepEqual([1500,1480,1460].map(f=>FRB.componentTime(c,f,s)), [0,1,2]);
    c.drift_rate = 0;
    check.deepEqual([1500,1480,1460].map(f=>FRB.componentTime(c,f,s)), [0,0,0]);
    c.spectral_model = 'gaussian_power_law';
    c.spectral_index = 4;
    check.ok(Math.abs(FRB.spectrum(c,1275)/FRB.spectrum(c,1225) - (1275/1225)**4) < 1e-12);
    c.center_freq_mhz=8000;
    const noise=FRB.measure(FRB.generate(scene),scene.trial);
    check.equal(noise.candidate,false);
    check.equal(noise.counts,null);
    scene.noise=0;
    check.equal(FRB.measure(FRB.generate(scene),scene.trial).gate,null);
    c.center_freq_mhz=1250;
    const clean=FRB.measure(FRB.generate(scene),scene.trial);
    check.ok(clean.gate && clean.span);
    check.ok((clean.span.low+clean.span.high)/2>1250);
    """
    subprocess.run(["node", "-e", code], cwd=ROOT / "web", check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js cross-check")
def test_web_background_width_and_dispersion_readouts():
    code = """
    const check=require('node:assert/strict');
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    for(const id of ['narrow','train']){
      const scene=FRB.newScene(id);
      scene.signal.channel_count=256;
      const m=FRB.measure(FRB.generate(scene),scene.trial);
      check.ok(Math.abs(m.baseline-32)<.1);
      const {low,high,width}=m.span;
      check.ok(Math.abs(high-low-width)<1e-9);
      check.ok(Math.abs(width-scene.signal.components[0].spectral_fwhm_mhz)<1);
      if(id==='narrow'){
        check.equal(m.gate.count,12);
        check.ok(Math.abs(low-1175)<1 && Math.abs(high-1325)<1);
        check.ok(Math.abs(FRB.delay(low,410,high)-263.7)<.1);
      }
      // A raised integer pedestal must cancel from both plots equally.
      scene.baseline+=12;
      const raised=FRB.measure(FRB.generate(scene),scene.trial);
      check.equal(raised.baseline,m.baseline+12);
      for(const key of ['profile','counts']){
        m[key].forEach((v,i)=>check.ok(Math.abs(v-raised[key][i])<1e-9));
      }
      // The measured background is the quantized one, even for low bit depths.
      FRB.setBits(scene,2);
      scene.noise=0;
      const quiet=FRB.measure(FRB.generate(scene),scene.trial);
      check.equal(quiet.baseline,Math.round(scene.baseline));
    }
    """
    subprocess.run(["node", "-e", code], cwd=ROOT / "web", check=True)


@pytest.mark.parametrize("language,suffix", [("zh-CN", ""), ("en", ".en")])
def test_guide_formula_rendering(language, suffix):
    """Check the pre-rendered formulas without requiring npm or a browser."""
    web = ROOT / "web"
    source = (web / f"guide-source{suffix}.html").read_text(encoding="utf-8")
    script = (web / "guide.js").read_text(encoding="utf-8")
    guides = json.loads(script.split("globalThis.FRBGuides=", 1)[1].rstrip(";\n"))
    html = guides[language]
    if language == "en":
        assert not re.search(r"[\u3400-\u9fff]", html)
        for pattern in (r'<annotation encoding="application/x-tex">(.*?)</annotation>',
                        r'<span>\((\d+[a-z]?)\)</span>', r'(?:id|href)="([^"]+)"'):
            assert re.findall(pattern, html, re.S) == re.findall(pattern, guides["zh-CN"], re.S)
    formulas = [re.sub(r"\\tag\{\d+[a-z]?\}$", "", (block or inline).strip()).rstrip()
                for block, inline in re.findall(r"\\\[(.*?)\\\]|\\\((.*?)\\\)", source, re.S)]
    rendered = re.findall(r'<annotation encoding="application/x-tex">(.*?)</annotation>', html, re.S)
    assert [unescape(tex) for tex in rendered] == formulas
    assert re.findall(r"<span>\((\d+[a-z]?)\)</span>", html) == re.findall(
        r"\\tag\{(\d+[a-z]?)\}", source)
    # Nested radicals also carry KaTeX's compact-layout class.
    classes = " ".join(re.findall(r'class="([^"]*)"', html)).split()
    assert html.count("<msqrt>") == classes.count("sqrt") == source.count(r"\sqrt")
    assert html.count("<mfrac>") == classes.count("mfrac") == source.count(r"\frac")
    css = (web / "guide-math.css").read_text(encoding="utf-8")
    assert "data:font/woff2;base64," in css
    assert not re.search(r"url\((?!data:)", css)


def test_offline_guide_and_export_only_layout():
    page = (ROOT / "FRB-Lab.html").read_text(encoding="utf-8")
    assert not any(key in page for key in (
        '&amp;lt;', '&amp;gt;', '导入', 'id="insight"', 'type="file"', '怎么用这个模拟器'))
    assert all(f'id="{key}"' in page for key in ('png', 'scene', 'yaml', 'samples'))
    assert not any(f'id="{key}"' in page for key in (
        "ops", "component", "add", "remove", "v-time_offset_ms", "flux", "applyCal", "clearCal"))
    assert "frb-flux-Jy.csv" not in page and "jy_per_count" not in page
    content = (ROOT / "web" / "guide-source.html").read_text(encoding="utf-8")
    assert content.index('class="contents"') < content.index('<section id="intensity"')
    guide = (ROOT / "原理与参数.md").read_text(encoding="utf-8")
    assert guide.index("](#") < guide.index("## 1 基本假设")
    subprocess.run([sys.executable, str(ROOT / "web" / "export_guide_md.py"), "--check"],
                   check=True)
    assert not any('？' in line or '?' in line for line in content.splitlines()
                   if '<h2>' in line or '<h3>' in line)
