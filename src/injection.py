"""Bin-integrated FRB templates and a digital Stokes-I overlay.

Arrays supplied by the caller are never modified. Times are in milliseconds
from the leading edge of sample 0. Frequencies in MHz denote channel centers.
The sparse arrays have one row per frequency, while an input Stokes-I block
has shape (time, frequency). No receiver gain, quantizer or search is applied.
"""

from dataclasses import replace

import numpy as np

from frb_simulator import (
    ComponentConfig,
    SignalConfig,
    dispersion_delay_ms,
    resolved_components,
)
from profiles import FWHM_TO_SIGMA
from propagation import drift_delays_ms, pulse_cdf, scattering_times_ms
from spectral import intrinsic_spectrum


def family_signal(family, toa_ms, seed=0, event_id="event_0001"):
    """Build one of the eight fixed-DM, 2 ms templates used in the paper.

    toa_ms specifies the pre-scattering center of the first component at
    1500 MHz. The seed identifies an event. These templates are deterministic.
    The point-sampling defaults in SignalConfig are retained for provenance.
    Pass the actual observing grid separately to sparse_template.
    """
    if family not in ("P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"):
        raise ValueError("Unknown family. Choose P01 through P08.")
    base = SignalConfig(
        dm_pc_cm3=500.0, intrinsic_fwhm_ms=2.0, reference_toa_ms=toa_ms,
        reference_frequency_mhz=1500.0, spectral_center_mhz=None,
        center_freq_mhz=1250.0, spectral_fwhm_mhz=50.0, spectral_model="gaussian",
        spectral_index=0.0, spectral_ref_freq_mhz=1250.0, scattering_ms=0.0,
        scattering_ref_freq_mhz=1250.0, scattering_index=4.0,
        drift_rate=0.0, components=(), random_seed=seed, event_id=event_id,
        frequency_min_mhz=1000.0, frequency_max_mhz=1500.0, channel_count=256,
        time_start_ms=-10.0, time_stop_ms=480.0, time_resolution_ms=0.2,
        amplitude=1.0,
    )
    if family == "P02":
        return replace(base, center_freq_mhz=1125.0)
    if family == "P03":
        return replace(base, center_freq_mhz=1375.0)
    if family == "P04":
        return replace(base, spectral_fwhm_mhz=150.0)
    if family == "P05":
        return replace(base, spectral_model="power_law", center_freq_mhz=None,
                       spectral_fwhm_mhz=None)
    if family == "P06":
        return replace(base, scattering_ms=3.0)
    if family == "P07":
        return replace(base, drift_rate=-20.0)
    if family == "P08":
        return replace(base, components=tuple(
            ComponentConfig(time_offset_ms=offset, width_ms=2.0,
                            relative_amplitude=amplitude, center_freq_mhz=1250.0,
                            spectral_fwhm_mhz=50.0)
            for offset, amplitude in [(0.0, 1.0), (4.0, 0.7)]
        ))
    return base


def physics(row):
    """Adapt a typed campaign row, whose arrival time is in seconds."""
    return family_signal(row["signal_type"], row["toa_seconds"] * 1000.0,
                         row["seed"], row["experiment_id"])


def _channel_centers(freq_mhz):
    freq = np.asarray(freq_mhz)
    if freq.ndim != 1 or freq.size < 2 or freq.dtype.kind not in "iuf" or not np.isfinite(freq).all():
        raise ValueError("Provide at least two finite real channel centers in MHz")
    return freq.astype(float, copy=False)


def _check_grid(signal, freq, dt, order):
    if (signal.reference_frequency_mhz != 1500.0
            or signal.scattering_ref_freq_mhz != 1250.0
            or signal.scattering_index != 4.0 or signal.amplitude != 1.0):
        raise ValueError("Sparse templates require unit amplitude, a 1500 MHz "
                         "arrival reference and scattering proportional to "
                         "(frequency / 1250 MHz)**-4. For other conventions "
                         "use instrument.sample_signal and scale its output.")
    if not np.isfinite(dt) or dt <= 0:
        raise ValueError("dt_ms must be positive and finite")
    if not isinstance(order, (int, np.integer)) or order < 2:
        raise ValueError("Use an integer quadrature order of at least two")
    steps = np.diff(freq)
    df = float(np.median(steps))
    if df <= 0 or not np.allclose(steps, df, rtol=1e-9, atol=1e-12):
        raise ValueError("Channel centers must be ascending and uniformly spaced")
    if freq[0] - df / 2 <= 0:
        raise ValueError("The lower channel edge must be positive")
    return df


def sparse_template(signal, freq_mhz, dt_ms, order=8):
    """Return native time indices, unit-amplitude bin averages and metadata.

    For channel k, the signal values unit[k] occupy time indices idx[k].
    The support is computed before any observation window is applied. Check
    its bounds before indexing a finite array, or use inject_float32 below.
    This evaluator uses the same CDFs and node weights as instrument.sample_signal.
    The experimental support rule was designed for fine channels. For other
    grids check convergence by repeating the calculation with twice the order.
    """
    freq = _channel_centers(freq_mhz)
    df = _check_grid(signal, freq, dt_ms, order)
    components = resolved_components(signal)

    def center(component, nu):
        return (signal.reference_toa_ms + component.time_offset_ms
                + dispersion_delay_ms(nu, signal.dm_pc_cm3, 1500.0)
                + drift_delays_ms(nu, 1500.0, component.drift_rate))

    centers = np.array([center(c, freq) for c in components])
    tau = scattering_times_ms(freq, signal.scattering_ms, 1250.0, 4.0)
    pad = 9 * max(c.width_ms for c in components) / FWHM_TO_SIGMA + 4 * dt_ms
    first = np.floor((centers.min(0) - pad) / dt_ms).astype(int)
    span = centers.max(0) - centers.min(0) + 2 * pad + 24 * tau
    length = int(np.ceil(span.max() / dt_ms)) + 2
    idx = first[:, None] + np.arange(length)
    unit = np.zeros(idx.shape)
    full = kept = 0.0
    nodes, weights = np.polynomial.legendre.leggauss(order)
    for c in components:
        area = np.sqrt(2 * np.pi) * c.width_ms / FWHM_TO_SIGMA
        previous = None
        for node, weight in zip(nodes, weights):
            nu = freq + df / 2 * node
            spec = intrinsic_spectrum(nu, c.spectrum) * c.relative_amplitude * 0.5 * weight
            t0 = center(c, nu)
            if previous is not None and np.max(abs(t0 - previous)) > c.width_ms / 3:
                raise ValueError("Unresolved intra-channel delays. Increase the "
                                 "quadrature order or use finer channels.")
            previous = t0
            tau = scattering_times_ms(nu, signal.scattering_ms, 1250.0, 4.0)
            # Bound the size of the temporary CDF arrays for long scattering tails.
            for start in range(0, len(freq), 64):
                z = slice(start, start + 64)
                left = idx[z] * dt_ms - t0[z, None]
                lo = pulse_cdf(left, c.width_ms, tau[z, None])
                hi = pulse_cdf(left + dt_ms, c.width_ms, tau[z, None])
                unit[z] += spec[z, None] * area * np.maximum(hi - lo, 0) / dt_ms
                kept += float(np.sum(spec[z] * area * (hi[:, -1] - lo[:, 0])) * df)
            full += float(np.sum(spec) * area * df)
    if full <= 0 or not np.isfinite(full):
        raise ValueError("No finite, positive in-band signal integral")
    if not np.isfinite(kept) or kept / full < 0.9999:
        raise ValueError("Insufficient time support for this channel grid. "
                         "Use instrument.sample_signal with an explicit window.")
    meta = dict(
        time_retained_fraction=kept / full, band_integral_unit_template=full,
        sampled_integral_unit_template=float(unit.sum() * dt_ms * df),
        frequency_quadrature=int(order), support_sigma=9, scattering_tail_tau=24,
        raw_index_min=int(idx.min()), raw_index_max=int(idx.max()),
        actual_frequency_center_min=float(freq.min()),
        actual_frequency_center_max=float(freq.max()),
    )
    return idx, unit, meta


def _noise_scales(background, row_samples):
    """Gaussian-consistent temporal MAD, one estimate per row and channel."""
    ntime, nfreq = background.shape
    scales = np.empty((ntime // row_samples, nfreq))
    for n, start in enumerate(range(0, ntime, row_samples)):
        row = background[start:start + row_samples].astype(float, copy=False)
        residual = row - np.median(row, axis=0)
        scales[n] = 1.482602218505602 * np.median(abs(residual), axis=0)
    return scales


def inject_float32(background, signal, freq_mhz, dt_ms, target_snr,
                   row_samples=1024, order=8):
    """Add one dispersed event to a real Stokes-I block and return (copy, report).

    The background must be a finite (time, frequency) array starting at a row
    boundary. The caller supplies Stokes I, e.g. AA + BB with integer overflow
    avoided. target_snr is the noise-weighted template norm before injection.
    Zero-MAD cells have zero weight in the norm but still receive the signal.
    ingress_snr measures the actual float32 increment projected onto the
    requested template. It does not measure the blind-search S/N.
    """
    raw = np.asarray(background)
    freq = _channel_centers(freq_mhz)
    if (raw.ndim != 2 or raw.dtype.kind not in "iuf" or raw.shape[0] == 0
            or raw.shape[1] != freq.size or not np.isfinite(raw).all()):
        raise ValueError("Expected a finite real (time, frequency) Stokes-I array")
    if (not isinstance(row_samples, (int, np.integer)) or row_samples < 2
            or raw.shape[0] % row_samples):
        raise ValueError("The background must contain complete rows of at least two samples")
    if not np.isfinite(target_snr) or target_snr <= 0:
        raise ValueError("target_snr must be positive and finite")
    idx, unit, meta = sparse_template(signal, freq, dt_ms, order)
    if meta["raw_index_min"] < 0 or meta["raw_index_max"] >= raw.shape[0]:
        raise ValueError("The full sparse template must fit inside the supplied background")

    channels = np.arange(freq.size)[:, None]
    scales = _noise_scales(raw, row_samples)
    sigma = scales[idx // row_samples, channels]
    weights = np.divide(1.0, sigma ** 2, out=np.zeros_like(sigma), where=sigma > 0)
    norm = float(np.sqrt(np.sum(unit * unit * weights)))
    if not np.isfinite(norm) or norm <= 0:
        raise ValueError("Template norm is zero or invalid. Check the band and background MAD.")
    target_snr = float(target_snr)
    amplitude = target_snr / norm
    with np.errstate(over="raise", invalid="raise"):
        reference = unit * amplitude
        rho = float(np.sqrt(np.sum(reference * reference * weights)))
    if not np.isfinite(rho) or rho <= 0:
        raise ValueError("The requested strength is outside the representable range")
    with np.errstate(over="raise", invalid="raise"):
        result = raw.astype(np.float32, order="C", copy=True)
        original = result[idx, channels]
        stored = reference.astype(np.float32)
        result[idx, channels] = original + stored
        delta = (result[idx, channels] - original).astype(np.float64)
    ingress = float(np.sum(delta * reference * weights) / rho)
    error = float(np.max(abs(delta - reference)))
    report = dict(
        **meta, event_id=signal.event_id, dt_ms=float(dt_ms), row_samples=int(row_samples),
        target_snr=float(target_snr), applied_amplitude=amplitude, pre_snr=rho,
        serialized_snr=float(np.sum(stored.astype(float) * reference * weights) / rho),
        ingress_snr=ingress, max_abs_ingress_error=error,
        nonzero_signal_pixels=int(np.count_nonzero(delta)),
        zero_mad_fraction=float(np.mean(scales == 0)),
        digital_integral_code_ms_mhz=amplitude * meta["sampled_integral_unit_template"],
        delivery_ok=abs(ingress / target_snr - 1) < 1e-4 and error < 1e-4,
    )
    return result, report
