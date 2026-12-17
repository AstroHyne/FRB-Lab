"""Regression checks for the adjustable paper and demonstration presets."""

from dataclasses import replace
import warnings

import numpy as np
import pytest

from frb_simulator import (
    SamplingWarning, dedisperse, dispersion_delay_ms, resolved_components, simulate,
)
from injection import family_signal
from morphologies import PRESETS, preset
from spectral import intrinsic_spectrum


@pytest.mark.parametrize("name", PRESETS)
def test_display_grid_and_physics(name):
    config = preset(name)
    assert config == preset(name)
    if name.startswith("P"):
        paper = family_signal(name, toa_ms=0.0, event_id=name)
        # Only the preview grid changes.
        assert config == replace(
            paper, channel_count=config.channel_count, time_start_ms=config.time_start_ms,
            time_stop_ms=config.time_stop_ms, time_resolution_ms=config.time_resolution_ms,
        )
    with warnings.catch_warnings():
        warnings.simplefilter("error", SamplingWarning)
        sample = simulate(config)
    assert sample.intensity.size < 1_000_000
    assert sample.component_window_fraction.min() > 0.9999
    assert np.isfinite(sample.intensity).all()
    assert sample.intensity.min() >= 0 and sample.intensity.max() > 0
    corrected = dedisperse(sample)
    # Interpolation may lose samples outside the observation. The useful
    # interval must still include all intrinsic component centers.
    delay = dispersion_delay_ms(sample.frequency_mhz, config.dm_pc_cm3,
                                config.reference_frequency_mhz)
    for component, centers in zip(resolved_components(config), sample.component_arrival_ms):
        assert component.width_ms >= 8 * config.time_resolution_ms
        expected = np.full_like(delay, component.time_offset_ms)
        if component.drift_rate:
            expected += (sample.frequency_mhz - config.reference_frequency_mhz) / component.drift_rate
        np.testing.assert_allclose(centers - delay, expected, rtol=0, atol=1e-11)
        indices = np.searchsorted(sample.time_ms, expected)
        assert indices.min() > 0 and indices.max() < len(sample.time_ms)
        assert np.isfinite(corrected[np.arange(len(delay)), indices]).all()


def test_broadband_examples_isolate_scattering_and_spectral_slope():
    frequencies = np.array([1000.0, 1250.0, 1500.0])
    tail = preset("tail")
    assert tail.scattering_ms > 0
    np.testing.assert_allclose(intrinsic_spectrum(frequencies, tail.spectrum), 1.0)

    power = preset("tilted")
    assert power.drift_rate == power.scattering_ms == 0.0
    peaks = intrinsic_spectrum(frequencies, power.spectrum)
    assert peaks[0] > peaks[1] > peaks[2]
    assert peaks[0] / peaks[-1] == pytest.approx(2.25)


def test_microsecond_pulses_survive_dedispersion():
    sample = simulate(preset("micro"))
    profile = np.nansum(dedisperse(sample), axis=0)
    maxima = np.flatnonzero((profile[1:-1] > profile[:-2]) &
                            (profile[1:-1] > profile[2:]) &
                            (profile[1:-1] > 0.2 * profile.max())) + 1
    np.testing.assert_allclose(sample.time_ms[maxima] * 1000, [0, 8, 23], atol=0.25)


def test_unknown_preset_is_rejected():
    with pytest.raises(ValueError, match="Unknown morphology"):
        preset("P09")
