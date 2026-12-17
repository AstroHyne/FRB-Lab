from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from frb_simulator import (FWHM_TO_SIGMA, dedisperse, dispersion_delay_ms, gaussian,
                           load_config, sampled_peak, simulate)

CONFIG = Path(__file__).resolve().parents[1] / "configs" / "basic.yaml"


def test_zero_dm_no_delay_and_no_dedispersion_change():
    cfg, _ = load_config(CONFIG)
    sim = simulate(replace(cfg, dm_pc_cm3=0))
    np.testing.assert_array_equal(sim.arrival_ms, np.full(cfg.channel_count, cfg.reference_toa_ms))
    np.testing.assert_array_equal(sim.intensity, dedisperse(sim))


def test_inverse_frequency_square_and_known_delay():
    freq = np.array([1000., 1100., 1250., 1500.])
    dt = dispersion_delay_ms(freq, 120, 1500)
    # Independently specified physical check in seconds, rather than importing K.
    assert dt[0] == pytest.approx(4148.808 * 120 * (1/1000**2 - 1/1500**2) * 1000)
    slopes = np.diff(dt) / np.diff(freq ** -2)
    np.testing.assert_allclose(slopes, slopes[0], rtol=1e-13)
    assert dt[-1] == 0
    assert np.all(np.diff(dt) < 0)


def test_dm_scaling():
    freq = np.array([1000., 1200., 1500.])
    np.testing.assert_allclose(dispersion_delay_ms(freq, 180, 1500),
                               3 * dispersion_delay_ms(freq, 60, 1500))


def test_reference_frequency_can_be_inside_or_outside_band():
    freq = np.array([1000., 1250., 1500.])
    dt = dispersion_delay_ms(freq, 120, 1250)
    assert dt[0] > 0 and dt[1] == 0 and dt[2] < 0
    # Changing reference and TOA consistently must preserve the SAME physical signal.
    cfg, _ = load_config(CONFIG)
    new_toa = cfg.reference_toa_ms + float(dispersion_delay_ms(1250., 120, 1500))
    a = simulate(cfg)
    b = simulate(replace(cfg, reference_frequency_mhz=1250, reference_toa_ms=new_toa))
    np.testing.assert_allclose(a.intensity, b.intensity, atol=2e-14)
    assert np.all(dispersion_delay_ms(freq, 120, 1800) > 0)


def test_measured_arrivals_from_actual_array_follow_theory():
    cfg, _ = load_config(CONFIG)
    sim = simulate(cfg)
    measured = np.array([sampled_peak(sim.time_ms, row) for row in sim.intensity])
    assert np.max(np.abs(measured - sim.arrival_ms)) < cfg.time_resolution_ms / 100


@pytest.mark.parametrize("resolution", [0.2, 0.1, 0.05])
def test_correct_dm_aligns_actual_samples_with_interpolation_error_bound(resolution):
    cfg, _ = load_config(CONFIG)
    cfg = replace(cfg, time_resolution_ms=resolution)
    sim = simulate(cfg)
    aligned = dedisperse(sim)
    central = abs(sim.time_ms - cfg.reference_toa_ms) < 10
    measured = np.array([sampled_peak(sim.time_ms, row) for row in aligned])
    assert np.max(abs(measured - cfg.reference_toa_ms)) < resolution / 10
    ideal = cfg.amplitude * sim.spectral_envelope[:, None] * gaussian(
        sim.time_ms[None, :], cfg.reference_toa_ms, cfg.intrinsic_fwhm_ms)
    # Linear interpolation |error| <= dt^2 max|f''|/8; Gaussian max <= A/sigma^2.
    sigma = cfg.intrinsic_fwhm_ms / FWHM_TO_SIGMA
    bound = cfg.amplitude * resolution**2 / (8 * sigma**2)
    assert np.max(abs(aligned[:, central] - ideal[:, central])) <= bound * 1.001


def test_wrong_dm_does_not_align():
    cfg, _ = load_config(CONFIG)
    sim = simulate(cfg)
    wrong = dedisperse(sim, dm_pc_cm3=100)
    peaks = np.array([sampled_peak(sim.time_ms, row) for row in wrong])
    assert np.ptp(peaks) > 40  # ~46 ms residual across the observed band.


def test_no_circular_wrap_and_invalid_coverage_is_nan():
    cfg, _ = load_config(CONFIG)
    sim = simulate(cfg)
    aligned = dedisperse(sim)
    delay = dispersion_delay_ms(sim.frequency_mhz, cfg.dm_pc_cm3, cfg.reference_frequency_mhz)
    for i in [0, 127, 255]:
        invalid = sim.time_ms + delay[i] > sim.time_ms[-1]
        assert np.all(np.isnan(aligned[i, invalid]))
        assert np.all(np.isfinite(aligned[i, ~invalid]))


@pytest.mark.parametrize("frequency,dm,reference", [([0],120,1500), ([np.nan],120,1500),
    ([1000],-1,1500), ([1000],120,0)])
def test_invalid_physical_delay_rejected(frequency, dm, reference):
    with pytest.raises(ValueError):
        dispersion_delay_ms(frequency, dm, reference)
