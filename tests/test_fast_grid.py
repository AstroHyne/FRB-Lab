"""Replay native browser grids and unsigned 32-bit samples without a browser."""

from dataclasses import asdict
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest

from frb_simulator import resolved_components
from morphologies import preset

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from render_scene import render_scene


def scene_for_grid(nf, nt):
    # A flat spectrum at zero DM gives the same noiseless pulse in every channel.
    model = preset("P05")
    signal = asdict(model)
    dt = 0.049152
    signal.update(channel_count=nf, dm_pc_cm3=0, amplitude=128,
                  time_start_ms=-nt * dt / 2, time_stop_ms=nt * dt / 2, time_resolution_ms=dt,
                  components=[asdict(c) for c in resolved_components(model)])
    return dict(format="frb-studio-3", signal=signal, comparison_dm_pc_cm3=[0],
                display=dict(nbit=8, baseline_counts=32, noise_counts=0, depth=0, bandwidth=10))


def test_uint32_counts_round_and_saturate():
    scene = scene_for_grid(4, 401)
    baseline = 2**31 + 17
    scene["display"].update(nbit=32, baseline_counts=baseline)
    for amplitude, expected in [(128.5, baseline + 129), (2**31, 2**32 - 1)]:
        scene["signal"]["amplitude"] = amplitude
        data = render_scene(scene)
        assert data["raw"].dtype == np.uint32
        np.testing.assert_array_equal(data["raw"][:, 200], expected)
        np.testing.assert_array_equal(data["raw"][:, 0], baseline)
        np.testing.assert_array_equal(data["dedispersed"], data["raw"])


@pytest.mark.parametrize("nbit", [17, 31, 32.0, 33])
def test_v3_rejects_unsupported_depths(nbit):
    scene = scene_for_grid(4, 401)
    scene["display"]["nbit"] = nbit
    with pytest.raises(ValueError, match="nbit"):
        render_scene(scene)


@pytest.mark.parametrize("nf, nt", [(4096, 1101), (8192, 201), (2, 250_000)])
def test_v3_replays_larger_grids(nf, nt):
    data = render_scene(scene_for_grid(nf, nt))
    assert data["raw"].shape == (nf, nt)
    np.testing.assert_allclose(np.diff(data["time_ms"]), 0.049152)
    np.testing.assert_allclose(np.diff(data["frequency_mhz"]), 500 / nf)
    np.testing.assert_array_equal(data["raw"][:, nt // 2], 160)
    np.testing.assert_array_equal(data["dedispersed"][:, nt // 2], 160)


@pytest.mark.parametrize("nf, nt", [(8193, 401), (2, 250_001), (4096, 39_063)])
def test_v3_rejects_oversized_grid(nf, nt):
    with pytest.raises(ValueError, match="grid"):
        render_scene(scene_for_grid(nf, nt))


def test_v2_keeps_grid_and_bit_depth_limits():
    scene = scene_for_grid(4096, 1101)
    scene.update(format="frb-studio-2", display=dict(nbit=8, noise=0, depth=0, bandwidth=10))
    with pytest.raises(ValueError, match="grid"):
        render_scene(scene)
    scene["signal"]["channel_count"] = 4
    scene["display"]["nbit"] = 32
    with pytest.raises(ValueError, match="nbit"):
        render_scene(scene)


@pytest.mark.skipif(not shutil.which("node"), reason="Optional browser model cross-check")
def test_native_intervals_and_uint32_browser_counts():
    code = """
    const assert = require('node:assert/strict');
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    const scene = FRB.newScene('P01');
    scene.signal.channel_count = 4096;
    for (const dt of [.049152, .098304, .196608]) {
      scene.step = dt;
      const plan = FRB.plan(scene);
      assert.ok(plan.fits && plan.cells > 4500000);
      assert.equal(plan.dt, dt);
      const f = FRB.band(plan.s);
      assert.equal(f.length, 4096);
      assert.equal(f[1] - f[0], 500/4096);
    }
    scene.step = .0001;
    assert.equal(FRB.plan(scene).dt, scene.step);
    assert.throws(()=>FRB.generate(scene), /Grid/);
    scene.step = .049152;
    scene.signal.dm_pc_cm3 = scene.trial = 0;
    scene.noise = 0;
    FRB.setBits(scene,32);
    scene.baseline = 2**31 + 17;
    const data = FRB.generate(scene);
    assert.ok(data.rows[0] instanceof Uint32Array);
    assert.equal(data.rawMin, scene.baseline);
    assert.equal(data.rawMax, 2**32 - 1);
    const [raw] = FRB.project(data,0,false);
    assert.equal(raw.image[0], scene.baseline);
    assert.equal(FRB.json(scene,data).signal.time_resolution_ms,.049152);
    """
    subprocess.run(["node", "-e", code], cwd=Path(__file__).resolve().parents[1] / "web",
                   check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Optional browser model cross-check")
def test_drag_preview_and_native_projection():
    code = """
    const assert = require('node:assert/strict');
    require('./presets.js');
    require('./modulation.js');
    require('./physics.js');
    const scene = FRB.newScene('cascade');
    scene.signal.channel_count = 512;
    scene.step = .1;
    scene.depth = .4;
    FRB.setBits(scene, 32);
    const record = FRB.generate(scene);
    const {summary, grids} = FRB.preview(scene, false);
    assert.ok(summary.freq.length < record.freq.length);
    assert.equal(summary.dt, record.dt);
    assert.equal(summary.t0, record.t0);
    assert.equal(summary.measurement, undefined);
    const subset = Array.from(summary.freq, f => record.freq.indexOf(f));
    const sampled = {...record, freq:summary.freq, rows:subset.map(i => record.rows[i])};
    subset.forEach((i, k) => assert.equal(record.gains[i], summary.gains[k]));
    // Same noise draws, scintillation and sample times as those native rows.
    for (const [i, trial] of [0, scene.trial].entries()) {
      const domain = FRB.bounds(record.s, trial);
      assert.deepEqual(grids[i], FRB.renderGrid(sampled, trial, domain, 540));
    }
    const trial = scene.trial - 1;
    const [raw, corrected] = FRB.project(record, trial, false);
    const [omitted, reused] = FRB.project(record, trial, false, true);
    assert.equal(omitted, null);
    assert.deepEqual(reused, corrected);
    assert.equal(raw.image.length, 512 * raw.cols);
    const m = record.measurement;
    const first = Math.round((m.origin - record.t0) / record.dt);
    for (const i of [0, 1, m.profile.length - 1]) {
      let sum = 0;
      record.freq.forEach((f,j) => {
        const shift = FRB.delay(f, trial, record.s.reference_frequency_mhz)/record.dt;
        sum += FRB.sample(record.rows[j], first + i + shift);
      });
      assert.equal(m.profile[i], sum / record.freq.length - m.baseline);
    }
    // Unequal bin sizes and blank margins on both sides of the recording.
    const small = {s:record.s, n:5, dt:1, t0:0, nbit:32, freq:record.freq.slice(0,2),
                   rows:[Uint32Array.of(2,8,3,6,0), Uint32Array.of(4,1,5,6,2)]};
    const grid = FRB.renderGrid(small, 0, [-2, 7], 6);
    assert.deepEqual([...grid.image], [NaN,4,5,6,NaN,NaN, NaN,8,3,6,NaN,NaN]);
    assert.deepEqual([...grid.trace], [NaN,4.5,4,6,NaN,NaN]);
    """
    subprocess.run(["node", "-e", code], cwd=Path(__file__).resolve().parents[1] / "web",
                   check=True)
