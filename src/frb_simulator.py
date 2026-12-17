"""Deterministic Gaussian time profiles, spectral models and cold-plasma dispersion.

Independent of DRAFTS and FITS. Axis ranges specify bin edges; returned coordinates
are bin centers. This stage evaluates the continuous intensity at those centers:
it does NOT integrate over channel bandwidth or time exposure, add noise, or
calibrate fluence. Arbitrary linear intensity units are used throughout.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from pathlib import Path
import warnings

import numpy as np

from profiles import FWHM_TO_SIGMA, gaussian  # Preserve Stage 1 public imports.
from spectral import SpectralConfig, intrinsic_spectrum
from propagation import drift_delays_ms, scattering_times_ms, scattered_gaussian, pulse_cdf

# Reuse the value/nu^-2 model from DRAFTS dataset_generation/simulation_utils.py
# L29-36 without importing its FITS dependencies. Seconds -> milliseconds.
DM_CONSTANT_MS = 4_148_808.0  # ms MHz^2 / (pc cm^-3)


class SamplingWarning(UserWarning):
    """Sampling or finite coverage may distort the continuous Gaussian."""


@dataclass(frozen=True)
class ComponentConfig:
    """One sub-burst in a common-DM event; width is intrinsic Gaussian FWHM."""
    component_id: str | None = None
    time_offset_ms: float = 0.0
    width_ms: float = 4.0
    relative_amplitude: float = 1.0
    spectral_model: str = "gaussian"
    center_freq_mhz: float | None = 1250.0
    spectral_fwhm_mhz: float | None = 180.0
    spectral_index: float = 0.0
    spectral_ref_freq_mhz: float = 1250.0
    drift_rate: float = 0.0  # dnu/dt, MHz/ms; zero means no drift.

    @property
    def spectrum(self):
        return SpectralConfig(self.spectral_model, self.center_freq_mhz,
                              self.spectral_fwhm_mhz, self.spectral_index,
                              self.spectral_ref_freq_mhz)

    def __post_init__(self):
        self.spectrum
        if (not all(np.isfinite(v) for v in (self.time_offset_ms, self.width_ms,
                 self.relative_amplitude, self.drift_rate)) or self.width_ms <= 0
                or self.relative_amplitude <= 0):
            raise ValueError("Component needs finite parameters, positive width and amplitude")


@dataclass(frozen=True)
class SignalConfig:
    dm_pc_cm3: float
    intrinsic_fwhm_ms: float
    reference_toa_ms: float
    reference_frequency_mhz: float
    spectral_center_mhz: float | None  # Stage 1 alias; omit in new YAML configs.
    spectral_fwhm_mhz: float | None
    frequency_min_mhz: float
    frequency_max_mhz: float
    channel_count: int
    time_start_ms: float
    time_stop_ms: float
    time_resolution_ms: float
    amplitude: float
    random_seed: int
    spectral_model: str = "gaussian"
    center_freq_mhz: float | None = None
    spectral_index: float = 0.0
    spectral_ref_freq_mhz: float = 1250.0
    event_id: str = "event_0001"
    scattering_ms: float = 0.0
    scattering_ref_freq_mhz: float = 1250.0
    scattering_index: float = 4.0
    drift_rate: float = 0.0
    components: tuple[ComponentConfig, ...] = ()

    @property
    def spectrum(self) -> SpectralConfig:
        if (self.center_freq_mhz is not None and self.spectral_center_mhz is not None
                and self.center_freq_mhz != self.spectral_center_mhz):
            raise ValueError("Conflicting center_freq_mhz and Stage 1 spectral_center_mhz")
        center = self.center_freq_mhz if self.center_freq_mhz is not None else self.spectral_center_mhz
        return SpectralConfig(self.spectral_model, center, self.spectral_fwhm_mhz,
                              self.spectral_index, self.spectral_ref_freq_mhz)

    def __post_init__(self):
        for field in fields(self):
            if field.name not in {"channel_count", "random_seed", "spectral_model",
                                  "spectral_center_mhz", "center_freq_mhz", "spectral_fwhm_mhz",
                                  "event_id", "components"}:
                if not np.isfinite(getattr(self, field.name)):
                    raise ValueError(f"{field.name} must be finite")
        for name in ("channel_count", "random_seed"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
                raise ValueError(f"{name} must be an integer")
        if self.channel_count < 2 or self.random_seed < 0:
            raise ValueError("Need >=2 channels and a nonnegative seed")
        if not self.components:
            self.spectrum  # Explicit components each have their own spectrum.
        if self.scattering_ms < 0 or self.scattering_ref_freq_mhz <= 0:
            raise ValueError("Invalid event scattering parameters")
        for name in ("intrinsic_fwhm_ms",
                     "reference_frequency_mhz", "frequency_min_mhz",
                     "time_resolution_ms"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.dm_pc_cm3 < 0 or self.amplitude <= 0:
            raise ValueError("DM must be nonnegative and amplitude positive")
        if self.frequency_max_mhz <= self.frequency_min_mhz:
            raise ValueError("Frequency edges must be ascending")
        if self.time_stop_ms <= self.time_start_ms:
            raise ValueError("Time edges must be ascending")
        bins = (self.time_stop_ms - self.time_start_ms) / self.time_resolution_ms
        if not np.isclose(bins, round(bins), rtol=0, atol=1e-8):
            raise ValueError("Time span must be an integer multiple of resolution")


@dataclass(frozen=True)
class Simulation:
    config: SignalConfig
    time_ms: np.ndarray
    frequency_mhz: np.ndarray
    intensity: np.ndarray  # [frequency, time], arbitrary linear units
    arrival_ms: np.ndarray
    spectral_envelope: np.ndarray
    component_intensity: np.ndarray  # [component, frequency, time], propagated.
    component_arrival_ms: np.ndarray  # Intrinsic centers + drift + DM; not scattered peaks.
    component_spectra: np.ndarray
    scattering_tau_ms: np.ndarray
    component_window_fraction: np.ndarray  # Analytic per-channel CDF between time edges.
    metadata: dict


def dispersion_delay_ms(frequency_mhz, dm_pc_cm3, reference_frequency_mhz):
    """K DM (nu^-2 - nu_ref^-2); channels above the reference arrive earlier."""
    freq = np.asarray(frequency_mhz, dtype=float)
    if (not np.all(np.isfinite(freq)) or np.any(freq <= 0)
            or not np.isfinite(dm_pc_cm3) or dm_pc_cm3 < 0
            or not np.isfinite(reference_frequency_mhz)
            or reference_frequency_mhz <= 0):
        raise ValueError("Positive finite frequencies and nonnegative finite DM required")
    return DM_CONSTANT_MS * dm_pc_cm3 * (freq ** -2 - reference_frequency_mhz ** -2)


def resolved_components(config: SignalConfig):
    """Shared component resolution for point samples and integrated observations."""
    return config.components or (ComponentConfig(
        width_ms=config.intrinsic_fwhm_ms, spectral_model=config.spectral_model,
        center_freq_mhz=config.spectrum.center_freq_mhz,
        spectral_fwhm_mhz=config.spectral_fwhm_mhz, spectral_index=config.spectral_index,
        spectral_ref_freq_mhz=config.spectral_ref_freq_mhz, drift_rate=config.drift_rate),)


def simulate(config: SignalConfig) -> Simulation:
    """Evaluate a common-DM event, retaining all propagated component arrays.

    Spectra scale Gaussians whose centers contain separate intrinsic-drift and DM
    delays. Unit-area scattering is then evaluated analytically for each component
    before summation (linear convolution commutes with summing and channel shifts).
    Infinite continuous signals are convolved BEFORE cropping to the output window.
    A zero-scattering legacy configuration retains the Stage 1/2 arithmetic path.
    """
    nf = config.channel_count
    df = (config.frequency_max_mhz - config.frequency_min_mhz) / nf
    freq = config.frequency_min_mhz + (np.arange(nf) + 0.5) * df
    nt = round((config.time_stop_ms - config.time_start_ms) / config.time_resolution_ms)
    time = config.time_start_ms + (np.arange(nt) + 0.5) * config.time_resolution_ms
    arrival = config.reference_toa_ms + dispersion_delay_ms(
        freq, config.dm_pc_cm3, config.reference_frequency_mhz)
    components = resolved_components(config)
    tau = scattering_times_ms(freq, config.scattering_ms, config.scattering_ref_freq_mhz,
                              config.scattering_index)
    arrays, centers_list, spectra, fractions, component_metadata, areas = [], [], [], [], [], []
    for i, component in enumerate(components):
        spectrum = component.spectrum
        envelope = intrinsic_spectrum(freq, spectrum)
        intrinsic_drift = drift_delays_ms(freq, config.reference_frequency_mhz, component.drift_rate)
        centers = arrival + component.time_offset_ms + intrinsic_drift
        sigma = component.width_ms / FWHM_TO_SIGMA
        if component.width_ms / config.time_resolution_ms < 4:
            warnings.warn("Temporal FWHM spans fewer than 4 samples: peak/FWHM may be biased",
                          SamplingWarning, stacklevel=2)
        if spectrum.spectral_fwhm_mhz is not None and spectrum.spectral_fwhm_mhz / df < 4:
            warnings.warn("Spectral FWHM spans fewer than 4 channels: center/FWHM may be biased",
                          SamplingWarning, stacklevel=2)
        if np.min(centers)-5*sigma < time[0] or np.max(centers)+5*sigma > time[-1]:
            warnings.warn("Time window truncates the 5-sigma pulse support", SamplingWarning, stacklevel=2)
        if spectrum.spectral_fwhm_mhz is not None:
            half_band = spectrum.spectral_fwhm_mhz/2
            if (spectrum.center_freq_mhz-half_band < config.frequency_min_mhz
                    or spectrum.center_freq_mhz+half_band > config.frequency_max_mhz):
                warnings.warn("Observed band truncates Gaussian envelope FWHM", SamplingWarning, stacklevel=2)
        if config.scattering_ms == 0:
            pulse = gaussian(time[None, :], centers[:, None], component.width_ms)
        else:
            pulse = scattered_gaussian(time[None, :]-centers[:, None], component.width_ms, tau[:, None])
        scale = config.amplitude * component.relative_amplitude
        arrays.append(scale * envelope[:, None] * pulse)
        fraction = pulse_cdf(config.time_stop_ms-centers, component.width_ms, tau) - pulse_cdf(
            config.time_start_ms-centers, component.width_ms, tau)
        if config.scattering_ms > 0 and np.min(fraction) < 0.9999:
            warnings.warn("Finite time window truncates scattering tails; loss recorded without renormalization",
                          SamplingWarning, stacklevel=2)
        centers_list.append(centers)
        spectra.append(envelope)
        fractions.append(fraction)
        areas.append(scale*envelope*np.sqrt(2*np.pi)*sigma)
        component_metadata.append({**asdict(component), "component_id":component.component_id or f"c{i+1:02d}",
            "event_id":config.event_id, "drift_rate_unit":"MHz/ms (dnu/dt)",
            "drift_reference_frequency_mhz":config.reference_frequency_mhz,
            "minimum_window_fraction":float(fraction.min())})
    component_intensity = np.stack(arrays)
    ids = [row["component_id"] for row in component_metadata]
    if len(set(ids)) != len(ids):
        raise ValueError("component_id must be unique within an event")
    intensity = component_intensity.sum(axis=0)
    fraction_array, area_array = np.stack(fractions), np.stack(areas)
    metadata = {"event_id":config.event_id, "component_count":len(components),
        "components":component_metadata, "dm_pc_cm3":config.dm_pc_cm3,
        "reference_toa_ms":config.reference_toa_ms,
        "dispersion_reference_frequency_mhz":config.reference_frequency_mhz,
        "scattering_ms":config.scattering_ms,"scattering_ref_freq_mhz":config.scattering_ref_freq_mhz,
        "scattering_index":config.scattering_index,"peak_renormalized":False,
        "analytic_window_fraction":float(np.sum(area_array*fraction_array)/np.sum(area_array)),
        "sampled_area_fraction":float(intensity.sum()*config.time_resolution_ms/area_array.sum()),
        "processing":"spectral Gaussian + intrinsic drift + DM shifts -> unit-area analytic scattering -> sum -> crop",
        "intensity_unit":"arbitrary linear intensity"}
    return Simulation(config,time,freq,intensity,arrival,
        np.sum(np.stack(spectra)*np.array([c.relative_amplitude for c in components])[:,None],axis=0),
        component_intensity,np.stack(centers_list),np.stack(spectra),tau,fraction_array,metadata)


def dedisperse(simulation: Simulation, dm_pc_cm3=None):
    """Known-DM (ideal-parameter) dedispersion of the ACTUAL sampled spectrum.

    y_j(t)=x_j(t+delay_j), using linear interpolation. No regenerated Gaussian,
    circular wrap, or hidden padding; unavailable input samples become NaN.
    Interpolation broadening remains and is measured by tests/report.
    """
    config = simulation.config
    dm = config.dm_pc_cm3 if dm_pc_cm3 is None else dm_pc_cm3
    delay = dispersion_delay_ms(simulation.frequency_mhz, dm,
                                config.reference_frequency_mhz)
    out = np.empty_like(simulation.intensity)
    for j, dt in enumerate(delay):
        out[j] = np.interp(simulation.time_ms + dt, simulation.time_ms,
                           simulation.intensity[j], left=np.nan, right=np.nan)
    return out


def sampled_peak(x, y):
    """Parabolic local peak estimator for diagnostic coordinates (not rescaling)."""
    x, y = np.asarray(x), np.asarray(y)
    i = int(np.nanargmax(y))
    if i == 0 or i == len(y) - 1 or not np.all(np.isfinite(y[i-1:i+2])):
        return float(x[i])
    denom = y[i-1] - 2 * y[i] + y[i+1]
    offset = 0.0 if denom == 0 else 0.5 * (y[i-1] - y[i+1]) / denom
    return float(x[i] + offset * (x[i+1] - x[i]))


def sampled_fwhm(x, y):
    """Linear half-maximum crossings using sampled max; returns NaN if truncated."""
    x, y = np.asarray(x), np.asarray(y)
    peak = int(np.nanargmax(y))
    half = y[peak] / 2
    left = np.flatnonzero(np.isfinite(y[:peak]) & (y[:peak] < half))
    right = np.flatnonzero(np.isfinite(y[peak+1:]) & (y[peak+1:] < half))
    if not len(left) or not len(right):
        return float("nan")
    i, j = left[-1], peak + 1 + right[0]
    xl = x[i] + (half - y[i]) * (x[i+1] - x[i]) / (y[i+1] - y[i])
    xr = x[j-1] + (half - y[j-1]) * (x[j] - x[j-1]) / (y[j] - y[j-1])
    return float(xr - xl)


def load_config(path: str | Path):
    """One strict YAML interface shared by the simulator and figure runner."""
    import yaml
    with Path(path).open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if (not isinstance(payload, dict) or "signal" not in payload
            or set(payload) - {"signal", "comparison_dm_pc_cm3"}):
        raise ValueError("Expected signal and optional comparison_dm_pc_cm3")
    signal = dict(payload["signal"])
    signal.setdefault("spectral_center_mhz", None)
    signal.setdefault("spectral_fwhm_mhz", None)
    if "components" in signal:
        component_configs = []
        for row in signal["components"]:
            row = dict(row)
            if row.get("spectral_model") == "power_law":
                row.setdefault("center_freq_mhz", None)
                row.setdefault("spectral_fwhm_mhz", None)
            component_configs.append(ComponentConfig(**row))
        signal["components"] = tuple(component_configs)
    config = SignalConfig(**signal)
    dms = np.asarray(payload.get("comparison_dm_pc_cm3", [config.dm_pc_cm3]), dtype=float)
    if dms.ndim != 1 or not len(dms) or not np.all(np.isfinite(dms)) or np.any(dms < 0):
        raise ValueError("Comparison DMs must be a finite nonnegative list")
    return config, dms


def save_simulation(path, simulation):
    """Self-describing compact result; load with allow_pickle=False."""
    import json
    np.savez_compressed(path, time_ms=simulation.time_ms,
                        frequency_mhz=simulation.frequency_mhz,
                        intensity=simulation.intensity,
                        arrival_ms=simulation.arrival_ms,
                        spectral_envelope=simulation.spectral_envelope,
                        component_intensity=simulation.component_intensity,
                        component_arrival_ms=simulation.component_arrival_ms,
                        component_spectra=simulation.component_spectra,
                        scattering_tau_ms=simulation.scattering_tau_ms,
                        component_window_fraction=simulation.component_window_fraction,
                        metadata_json=json.dumps(simulation.metadata,sort_keys=True),
                        config_json=json.dumps(asdict(simulation.config), sort_keys=True),
                        intensity_unit="arbitrary linear intensity",
                        dm_constant_ms=DM_CONSTANT_MS, sampling="bin-center point samples")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save_simulation(args.output, simulate(load_config(args.config)[0]))
