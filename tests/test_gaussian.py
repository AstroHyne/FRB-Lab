from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from frb_simulator import (SamplingWarning, gaussian, load_config, sampled_fwhm,
                           sampled_peak, simulate)

CONFIG = Path(__file__).resolve().parents[1] / "configs" / "basic.yaml"


def test_continuous_gaussian_half_max_and_symmetry():
    center, width = 2.13, 4.0
    assert gaussian(center, center, width) == 1
    np.testing.assert_allclose(gaussian(center + np.array([-width/2, width/2]), center, width),
                               [0.5, 0.5], atol=1e-14)
    x = np.linspace(0, 10, 50)
    np.testing.assert_allclose(gaussian(center - x, center, width),
                               gaussian(center + x, center, width), rtol=1e-14, atol=1e-16)


@pytest.mark.parametrize("resolution", [0.2, 0.1, 0.05])
def test_temporal_width_at_each_resolution(resolution):
    cfg, _ = load_config(CONFIG)
    cfg = replace(cfg, dm_pc_cm3=0, reference_toa_ms=20.037,
                  time_resolution_ms=resolution)
    sim = simulate(cfg)
    pulse = sim.intensity[np.argmax(sim.spectral_envelope)]
    assert abs(sampled_fwhm(sim.time_ms, pulse) - cfg.intrinsic_fwhm_ms) < resolution
    assert abs(sampled_peak(sim.time_ms, pulse) - cfg.reference_toa_ms) < resolution / 20


def test_spectral_center_and_width():
    cfg, _ = load_config(CONFIG)
    sim = simulate(cfg)
    df = (cfg.frequency_max_mhz - cfg.frequency_min_mhz) / cfg.channel_count
    assert abs(sampled_peak(sim.frequency_mhz, sim.spectral_envelope)
               - cfg.spectral_center_mhz) < df / 20
    assert abs(sampled_fwhm(sim.frequency_mhz, sim.spectral_envelope)
               - cfg.spectral_fwhm_mhz) < df / 10
    # Test the spectrum measured from the actual DM=0 array, not just metadata.
    sim0 = simulate(replace(cfg, dm_pc_cm3=0))
    spectrum = sim0.intensity.sum(axis=1)
    np.testing.assert_allclose(spectrum / spectrum.max(),
                               sim0.spectral_envelope / sim0.spectral_envelope.max())


def test_resolution_change_converges_without_adjusting_signal():
    cfg, _ = load_config(CONFIG)
    cfg = replace(cfg, dm_pc_cm3=0, reference_toa_ms=20.037, time_stop_ms=470)
    errors = []
    for dt in [0.8, 0.2, 0.05]:
        sim = simulate(replace(cfg, time_resolution_ms=dt))
        width = sampled_fwhm(sim.time_ms, sim.intensity[128])
        errors.append(abs(width - cfg.intrinsic_fwhm_ms))
    assert errors[-1] < errors[1] < errors[0]


def test_seed_reproducibility_and_no_hidden_randomness():
    cfg, _ = load_config(CONFIG)
    a, b = simulate(cfg), simulate(cfg)
    np.testing.assert_array_equal(a.intensity, b.intensity)
    np.testing.assert_array_equal(a.time_ms, b.time_ms)
    np.testing.assert_array_equal(a.frequency_mhz, b.frequency_mhz)
    np.testing.assert_array_equal(a.intensity, simulate(replace(cfg, random_seed=123)).intensity)


def test_frequency_resolution_convergence():
    cfg, _ = load_config(CONFIG)
    errors = []
    for channels in [64, 256, 1024]:
        sim = simulate(replace(cfg, channel_count=channels))
        measured = sampled_fwhm(sim.frequency_mhz, sim.spectral_envelope)
        errors.append(abs(measured - cfg.spectral_fwhm_mhz))
    assert errors[-1] < errors[1] < errors[0]


def test_temporal_undersampling_warns_and_is_not_repaired():
    cfg, _ = load_config(CONFIG)
    cfg = replace(cfg, dm_pc_cm3=0, intrinsic_fwhm_ms=0.1)
    with pytest.warns(SamplingWarning, match="Temporal FWHM"):
        sim = simulate(cfg)
    assert sim.config.intrinsic_fwhm_ms == 0.1


def test_spectral_undersampling_and_truncation_warn():
    cfg, _ = load_config(CONFIG)
    with pytest.warns(SamplingWarning, match="Spectral FWHM"):
        simulate(replace(cfg, spectral_fwhm_mhz=2))
    with pytest.warns(SamplingWarning, match="band truncates"):
        simulate(replace(cfg, spectral_center_mhz=1490))


def test_finite_window_truncation_is_visible():
    cfg, _ = load_config(CONFIG)
    with pytest.warns(SamplingWarning, match="Time window truncates"):
        sim = simulate(replace(cfg, reference_toa_ms=479))
    assert np.isnan(sampled_fwhm(sim.time_ms, sim.intensity[-1]))


@pytest.mark.parametrize("changes", [dict(dm_pc_cm3=-1), dict(amplitude=0),
    dict(intrinsic_fwhm_ms=0), dict(time_resolution_ms=0), dict(channel_count=1),
    dict(channel_count=3.5), dict(random_seed=-1), dict(reference_toa_ms=np.nan),
    dict(time_stop_ms=480.03), dict(frequency_min_mhz=1500)])
def test_invalid_configuration_rejected(changes):
    cfg, _ = load_config(CONFIG)
    with pytest.raises(ValueError):
        replace(cfg, **changes)


def test_channel_and_time_centers():
    cfg, _ = load_config(CONFIG)
    sim = simulate(cfg)
    df = (cfg.frequency_max_mhz - cfg.frequency_min_mhz) / cfg.channel_count
    assert sim.frequency_mhz[0] == cfg.frequency_min_mhz + df / 2
    assert sim.frequency_mhz[-1] == cfg.frequency_max_mhz - df / 2
    np.testing.assert_allclose(np.diff(sim.time_ms), cfg.time_resolution_ms)
    assert sim.time_ms[0] == cfg.time_start_ms + cfg.time_resolution_ms / 2
    assert sim.intensity.shape == (cfg.channel_count, len(sim.time_ms))
