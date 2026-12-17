"""Numerical checks for the standalone digital injection interface."""

from dataclasses import replace

import numpy as np
import pytest

from injection import family_signal, inject_float32, physics, sparse_template
from instrument import InstrumentConfig, sample_signal


DT = 0.049152
DF = 0.1220703125
TOA = 2700 * DT
FREQ = 1250.0 + np.arange(-2, 2) * DF


@pytest.mark.parametrize("family", [f"P{i:02d}" for i in range(1, 9)])
def test_family_matches_general_sampler(family):
    signal = family_signal(family, TOA)
    # Test the emitting part of each spectrum, including the displaced families.
    center = signal.center_freq_mhz or 1250.0
    freq = center + np.arange(-1, 2) * DF
    idx, unit, meta = sparse_template(signal, freq, DT)
    assert meta["time_retained_fraction"] == pytest.approx(1.0, abs=1e-10)
    assert meta["sampled_integral_unit_template"] == pytest.approx(
        meta["band_integral_unit_template"], rel=1e-10)
    for k, nu in enumerate(freq):
        grid = InstrumentConfig(DT, idx[k, 0] * DT, idx.shape[1] * DT,
                                nu - DF / 2, nu + DF / 2, 1, frequency_quadrature=8)
        _, _, parts, _ = sample_signal(signal, grid)
        np.testing.assert_allclose(unit[k], parts.sum(axis=0)[0], atol=1e-10, rtol=0)


def test_family_parameters_and_arrival_time_units():
    row = dict(signal_type="P07", toa_seconds=0.1327104, seed=13, experiment_id="drift")
    signal = physics(row)
    assert signal.reference_toa_ms == pytest.approx(TOA)
    assert signal.event_id == "drift" and signal.random_seed == 13
    assert signal.drift_rate == -20 and signal.dm_pc_cm3 == 500
    assert [family_signal(f, TOA).center_freq_mhz for f in ("P01", "P02", "P03")] == [
        1250, 1125, 1375]
    assert family_signal("P04", TOA).spectral_fwhm_mhz == 150
    flat = family_signal("P05", TOA)
    assert flat.spectral_model == "power_law" and flat.spectral_index == 0
    assert family_signal("P06", TOA).scattering_ms == 3
    pair = family_signal("P08", TOA).components
    assert [(c.time_offset_ms, c.relative_amplitude) for c in pair] == [(0, 1), (4, 0.7)]
    with pytest.raises(ValueError, match="family"):
        family_signal("P09", TOA)


def test_float_overlay_normalization_delivery_and_original_array():
    # Per-row and per-channel scales are known exactly, including one zero MAD.
    row_size = 128
    factors = np.arange(1, 129)[:, None] % 3 + 1
    mad = factors * np.arange(4)
    signs = np.tile([-1, 1], row_size // 2)
    raw = (170 + mad[:, None, :] * signs[None, :, None]).reshape(-1, 4).astype(np.int16)
    original = raw.copy()
    signal = family_signal("P08", TOA)
    out, report = inject_float32(raw, signal, FREQ, DT, target_snr=10, row_samples=row_size)
    assert out.dtype == np.float32 and not np.shares_memory(raw, out)
    np.testing.assert_array_equal(raw, original)
    t, template, _ = sparse_template(signal, FREQ, DT)
    chan = np.arange(4)[:, None]
    sigma = mad[t // row_size, chan] * 1.482602218505602
    sigma[0] = np.inf
    amplitude = 10 / np.linalg.norm(template / sigma)
    expected = original.astype(np.float32)
    expected[t, chan] += (amplitude * template).astype(np.float32)
    np.testing.assert_array_equal(out, expected)
    assert np.any(out[:, 0] != original[:, 0])
    delivered = (out[t, chan] - original[t, chan]).astype(float)
    projection = np.sum(delivered * amplitude * template / sigma**2) / 10
    assert report["applied_amplitude"] == pytest.approx(amplitude)
    assert report["zero_mad_fraction"] == 0.25
    assert report["pre_snr"] == pytest.approx(10)
    assert report["ingress_snr"] == pytest.approx(projection, abs=1e-12)
    assert report["delivery_ok"] and report["max_abs_ingress_error"] < 1e-4


def test_grid_and_convention_checks():
    signal = family_signal("P01", TOA)
    for grid in (FREQ[::-1], [1200, 1201, 1203], [1200], [1200, np.nan], FREQ + 1j):
        with pytest.raises(ValueError):
            sparse_template(signal, grid, DT)
    for kw in (dict(reference_frequency_mhz=1300), dict(scattering_index=3),
               dict(scattering_ref_freq_mhz=1400), dict(amplitude=2)):
        with pytest.raises(ValueError, match="unit amplitude"):
            sparse_template(replace(signal, **kw), FREQ, DT)
    with pytest.raises(ValueError, match="quadrature"):
        sparse_template(signal, FREQ, DT, order=1)
    with pytest.raises(ValueError, match="Unresolved"):
        sparse_template(signal, [1100, 1110], DT)


def test_loss_of_tiny_float_increment_is_reported():
    raw = np.tile([169, 171], 8192)[:, None] + np.zeros((1, 4))
    out, report = inject_float32(raw, family_signal("P01", TOA), FREQ, DT, 1e-9)
    np.testing.assert_array_equal(out, raw)
    assert not report["delivery_ok"]
    assert report["ingress_snr"] == 0 and report["nonzero_signal_pixels"] == 0


def test_invalid_background_and_support():
    signal = family_signal("P01", TOA)
    raw = np.zeros((16384, 4))
    with pytest.raises(ValueError, match="MAD"):
        inject_float32(raw, signal, FREQ, DT, 10)
    with pytest.raises(ValueError, match="complete rows"):
        inject_float32(raw[:-1], signal, FREQ, DT, 10)
    with pytest.raises(ValueError, match="must fit"):
        inject_float32(raw[:1024], signal, FREQ, DT, 10)
    with pytest.raises(ValueError, match="must fit"):
        inject_float32(raw, family_signal("P01", -500), FREQ, DT, 10)
    with pytest.raises(ValueError, match="target_snr"):
        inject_float32(raw, signal, FREQ, DT, -1)
    raw[0, 1] = np.nan
    with pytest.raises(ValueError, match="finite"):
        inject_float32(raw, signal, FREQ, DT, 10)
