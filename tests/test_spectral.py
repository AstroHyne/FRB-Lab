"""Analytic parameters, sampled spectra and band-limited measurements are distinct."""

from dataclasses import asdict, replace
from math import erf, sqrt, pi
from pathlib import Path
import warnings

import numpy as np
import pytest

from frb_simulator import (FWHM_TO_SIGMA, SamplingWarning, load_config, sampled_fwhm,
                           sampled_peak, simulate)
from spectral import SpectralConfig, intrinsic_spectrum, observed_spectrum, integrate_spectrum

STEP = Path(__file__).resolve().parents[1]
NAMES = ["full", "low", "high", "narrow", "tilted", "edge"]


def example(name):
    cfg, _ = load_config(STEP / "configs" / f"{name}.yaml")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SamplingWarning)
        return simulate(cfg)


def temporal_area(config):
    return sqrt(2 * pi) * config.intrinsic_fwhm_ms / FWHM_TO_SIGMA


def test_gaussian_analytic_center_fwhm_and_sampled_measurement():
    cfg = SpectralConfig("gaussian", 1250, 180)
    np.testing.assert_allclose(intrinsic_spectrum([1160, 1250, 1340], cfg), [0.5, 1, 0.5],
                               rtol=1e-14)
    sim = example("narrow")
    df = np.diff(sim.frequency_mhz)[0]
    assert abs(sampled_peak(sim.frequency_mhz, sim.spectral_envelope) - 1250) < df / 20
    assert abs(sampled_fwhm(sim.frequency_mhz, sim.spectral_envelope) - 45) < df / 10


@pytest.mark.parametrize("alpha", [-4., -1., 0., 1., 4.])
def test_power_law_exponent_from_integrated_dynamic_spectrum(alpha):
    cfg = replace(example("full").config, spectral_index=alpha)
    sim = simulate(cfg)
    extracted = integrate_spectrum(sim.intensity, sim.time_ms, sim.arrival_ms,
                                   cfg.intrinsic_fwhm_ms)
    slope = np.polyfit(np.log(sim.frequency_mhz / cfg.spectral_ref_freq_mhz),
                       np.log(extracted), 1)[0]
    assert abs(slope - alpha) < 1e-8
    assert intrinsic_spectrum(cfg.spectral_ref_freq_mhz, cfg.spectrum) == 1
    assert cfg.spectral_fwhm_mhz is None and cfg.spectrum.center_freq_mhz is None


def test_alpha_zero_is_constant_and_not_band_normalized():
    config = SpectralConfig("power_law", spectral_index=0)
    np.testing.assert_array_equal(intrinsic_spectrum([700, 1000, 1250, 2000], config), np.ones(4))


def test_spectral_reference_is_independent_of_dispersion_reference():
    cfg = replace(example("full").config, spectral_index=-3)
    a = simulate(cfg)
    b = simulate(replace(cfg, spectral_ref_freq_mhz=1400))
    np.testing.assert_array_equal(a.arrival_ms, b.arrival_ms)
    assert a.config.reference_frequency_mhz == b.config.reference_frequency_mhz == 1500
    factor = (cfg.spectral_ref_freq_mhz / 1400) ** cfg.spectral_index
    np.testing.assert_allclose(b.intensity, a.intensity * factor, rtol=2e-15, atol=1e-16)


def test_conflicting_legacy_and_new_centers_rejected():
    cfg, _ = load_config(STEP / "configs" / "basic.yaml")
    with pytest.raises(ValueError, match="Conflicting"):
        replace(cfg, center_freq_mhz=1400)


@pytest.mark.parametrize("alpha", [-4., 0., 4.])
def test_product_matches_independent_analytic_expression(alpha):
    freq = np.linspace(900, 1700, 1001)
    cfg = SpectralConfig("gaussian_power_law", 1250, 300, alpha, 1300)
    sigma = 300 / sqrt(8 * np.log(2))
    expected = (freq / 1300)**alpha * np.exp(-(freq-1250)**2 / (2*sigma**2))
    np.testing.assert_allclose(intrinsic_spectrum(freq, cfg), expected, rtol=2e-14, atol=0)


def test_product_peak_is_not_gaussian_envelope_center():
    sim = example("tilted")
    cfg = sim.config.spectrum
    sigma = cfg.spectral_fwhm_mhz / FWHM_TO_SIGMA
    analytic_peak = (cfg.center_freq_mhz + sqrt(cfg.center_freq_mhz**2
                    + 4*cfg.spectral_index*sigma**2)) / 2
    measured_peak = sampled_peak(sim.frequency_mhz, sim.spectral_envelope)
    assert abs(measured_peak - analytic_peak) < 0.03
    assert measured_peak - cfg.center_freq_mhz > 40
    assert sim.spectral_envelope.max() > 1  # Must not quietly renormalize.
    assert abs(sampled_fwhm(sim.frequency_mhz, sim.spectral_envelope)
               - cfg.spectral_fwhm_mhz) > 1  # Envelope FWHM != product FWHM.


@pytest.mark.parametrize("name", NAMES)
def test_spectral_models_do_not_change_dm_or_width(name):
    sim = example(name)
    base = example("full")
    np.testing.assert_array_equal(sim.arrival_ms, base.arrival_ms)
    np.testing.assert_array_equal(sim.time_ms, base.time_ms)
    np.testing.assert_array_equal(sim.frequency_mhz, base.frequency_mhz)
    j = int(np.argmax(sim.spectral_envelope))
    # Same time profile evaluated at that channel, regardless of spectral amplitude.
    from profiles import gaussian
    measured = sim.intensity[j] / sim.spectral_envelope[j] / sim.config.amplitude
    expected = gaussian(sim.time_ms, sim.arrival_ms[j], sim.config.intrinsic_fwhm_ms)
    np.testing.assert_allclose(measured, expected, rtol=2e-15, atol=1e-16)


def test_band_edge_truncation_is_not_renormalization_or_wrong_fwhm():
    cfg, _ = load_config(STEP / "configs" / "edge.yaml")
    with pytest.warns(SamplingWarning, match="band truncates"):
        sim = simulate(cfg)
    assert cfg.spectrum.center_freq_mhz > cfg.frequency_max_mhz
    assert sim.spectral_envelope.max() < 1
    assert np.isnan(sampled_fwhm(sim.frequency_mhz, sim.spectral_envelope))
    freq = np.array([900, 1000, 1250, 1500, 1540, 1700.])
    intrinsic = intrinsic_spectrum(freq, cfg.spectrum)
    observed = observed_spectrum(freq, cfg.spectrum, 1000, 1500)
    np.testing.assert_array_equal(observed[[0,4,5]], np.zeros(3))
    np.testing.assert_array_equal(observed[1:4], intrinsic[1:4])
    assert intrinsic[4] == 1  # Intrinsic peak exists outside the observing band.
    sigma = cfg.spectral_fwhm_mhz / FWHM_TO_SIGMA
    expected_fraction = 0.5 * (erf((1500-1540)/(sqrt(2)*sigma))
                               - erf((1000-1540)/(sqrt(2)*sigma)))
    measured_fraction = sim.spectral_envelope.sum() * np.diff(sim.frequency_mhz)[0] / (sqrt(2*pi)*sigma)
    assert abs(measured_fraction - expected_fraction) < 1e-5


@pytest.mark.parametrize("name", NAMES)
def test_integrated_spectrum_recovers_theory_and_reproduces(name):
    a, b = example(name), example(name)
    np.testing.assert_array_equal(a.intensity, b.intensity)
    extracted = integrate_spectrum(a.intensity, a.time_ms, a.arrival_ms, a.config.intrinsic_fwhm_ms)
    theory = a.config.amplitude * temporal_area(a.config) * a.spectral_envelope
    # +/-6sigma loses ~2e-9 of Gaussian area; point-quadrature error also retained.
    np.testing.assert_allclose(extracted, theory, rtol=3e-9, atol=0)


def test_fixed_time_slice_is_not_valid_spectral_extraction():
    sim = example("full")
    j = np.argmin(abs(sim.time_ms-sim.config.reference_toa_ms))
    assert sim.intensity[0,j] < 1e-100
    integrated = integrate_spectrum(sim.intensity, sim.time_ms, sim.arrival_ms,
                                    sim.config.intrinsic_fwhm_ms)
    np.testing.assert_allclose(integrated, temporal_area(sim.config), rtol=3e-9)


def test_incomplete_integration_window_rejected():
    sim = example("full")
    with pytest.raises(ValueError, match="Incomplete"):
        integrate_spectrum(sim.intensity[:,:100], sim.time_ms[:100], sim.arrival_ms, 4)


def test_example_configs_only_change_spectral_parameters():
    spectral = {"spectral_center_mhz", "center_freq_mhz", "spectral_fwhm_mhz",
                "spectral_model", "spectral_index", "spectral_ref_freq_mhz"}
    base = {k:v for k,v in asdict(example("full").config).items() if k not in spectral}
    for name in NAMES:
        assert {k:v for k,v in asdict(example(name).config).items() if k not in spectral} == base


def test_stage1_arrays_unchanged_with_legacy_config():
    cfg, _ = load_config(STEP / "configs" / "basic.yaml")
    sim = simulate(cfg)
    with np.load(STEP / "tests/fixtures/dispersion.npz", allow_pickle=False) as old:
        np.testing.assert_array_equal(sim.intensity, old["dispersed"])
        np.testing.assert_array_equal(sim.time_ms, old["time_ms"])
        np.testing.assert_array_equal(sim.frequency_mhz, old["frequency_mhz"])


@pytest.mark.parametrize("kwargs", [dict(spectral_model="unknown"),
    dict(spectral_model="power_law",spectral_fwhm_mhz=100),
    dict(spectral_model="power_law",center_freq_mhz=1200),
    dict(spectral_model="power_law",spectral_ref_freq_mhz=0),
    dict(spectral_model="power_law",spectral_index=np.nan),
    dict(spectral_model="gaussian",center_freq_mhz=1200,spectral_fwhm_mhz=-1),
    dict(spectral_model="gaussian",center_freq_mhz=1200,spectral_fwhm_mhz=100,spectral_index=1)])
def test_invalid_spectral_parameters_rejected(kwargs):
    with pytest.raises(ValueError):
        SpectralConfig(**kwargs)
