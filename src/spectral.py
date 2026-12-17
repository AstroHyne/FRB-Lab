"""Intrinsic spectral models; independent of dispersion, time profiles and I/O.

No model is renormalized after band truncation or to a sampled maximum. Gaussian
has S(nu_c)=1; power law has S(nu_ref)=1; the product uses these exact factors.
Its peak generally differs from nu_c and may exceed one. Pure power laws do not
have a Gaussian center/FWHM or a finite global band-integrated normalization.
"""

from dataclasses import dataclass
import numpy as np

from profiles import gaussian


@dataclass(frozen=True)
class SpectralConfig:
    spectral_model: str = "gaussian"
    center_freq_mhz: float | None = None
    spectral_fwhm_mhz: float | None = None
    spectral_index: float = 0.0
    spectral_ref_freq_mhz: float = 1250.0

    def __post_init__(self):
        if self.spectral_model not in {"gaussian", "power_law", "gaussian_power_law"}:
            raise ValueError("Unknown spectral_model")
        if not np.isfinite(self.spectral_index):
            raise ValueError("spectral_index must be finite")
        if not np.isfinite(self.spectral_ref_freq_mhz) or self.spectral_ref_freq_mhz <= 0:
            raise ValueError("spectral_ref_freq_mhz must be finite and positive")
        if self.spectral_model == "power_law":
            if self.center_freq_mhz is not None or self.spectral_fwhm_mhz is not None:
                raise ValueError("Pure power_law has no Gaussian center or FWHM; omit them")
        else:
            for name in ("center_freq_mhz", "spectral_fwhm_mhz"):
                value = getattr(self, name)
                if value is None or not np.isfinite(value) or value <= 0:
                    raise ValueError(f"{name} must be finite and positive for a Gaussian envelope")
        if self.spectral_model == "gaussian" and self.spectral_index != 0:
            raise ValueError("Nonzero spectral_index requires a power-law model")


def intrinsic_spectrum(frequency_mhz, config: SpectralConfig):
    """Evaluate the specified analytic spectrum on ANY positive frequency axis."""
    freq = np.asarray(frequency_mhz, dtype=float)
    if not np.all(np.isfinite(freq)) or np.any(freq <= 0):
        raise ValueError("Spectrum requires finite positive frequencies")
    if config.spectral_model == "gaussian":
        return gaussian(freq, config.center_freq_mhz, config.spectral_fwhm_mhz)
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        try:
            result = (freq / config.spectral_ref_freq_mhz) ** config.spectral_index
            if config.spectral_model == "gaussian_power_law":
                result = result * gaussian(freq, config.center_freq_mhz, config.spectral_fwhm_mhz)
        except FloatingPointError as exc:
            raise ValueError("Spectral parameters exceed floating-point range") from exc
    return result


def observed_spectrum(frequency_mhz, config, frequency_min_mhz, frequency_max_mhz):
    """Top-hat observing band applied to the intrinsic spectrum; no renormalization.

    Edges are inclusive for a continuous evaluation. Simulator channels are bin
    centers strictly inside these edges, not edge samples or bin-integrated values.
    """
    if (not np.isfinite(frequency_min_mhz) or not np.isfinite(frequency_max_mhz)
            or frequency_min_mhz <= 0 or frequency_max_mhz <= frequency_min_mhz):
        raise ValueError("Invalid observing frequency edges")
    freq = np.asarray(frequency_mhz, dtype=float)
    intrinsic = intrinsic_spectrum(freq, config)
    return np.where((freq >= frequency_min_mhz) & (freq <= frequency_max_mhz), intrinsic, 0.0)


def integrate_spectrum(intensity, time_ms, arrival_ms, intrinsic_fwhm_ms, window_sigma=6.0):
    """Integrate ACTUAL dispersed channel data in each channel's arrival +/- n sigma.

    Rectangle quadrature of point samples, returning arbitrary intensity * ms.
    Does not sample a fixed time, dedisperse/regenerate data, fit, or renormalize.
    Requires a uniform axis and complete windows; missing coverage is an error.
    """
    from profiles import FWHM_TO_SIGMA
    time = np.asarray(time_ms, dtype=float)
    intensity = np.asarray(intensity, dtype=float)
    arrival = np.asarray(arrival_ms, dtype=float)
    if (time.ndim != 1 or len(time) < 2 or not np.all(np.isfinite(time))
            or intensity.shape != (len(arrival), len(time))
            or not np.all(np.isfinite(intensity)) or not np.all(np.isfinite(arrival))
            or not np.isfinite(intrinsic_fwhm_ms) or intrinsic_fwhm_ms <= 0
            or not np.isfinite(window_sigma) or window_sigma <= 0):
        raise ValueError("Invalid spectrum integration inputs")
    dt = time[1] - time[0]
    if dt <= 0 or not np.allclose(np.diff(time), dt, rtol=1e-10, atol=1e-12):
        raise ValueError("Uniform ascending time axis required")
    half_window = window_sigma * intrinsic_fwhm_ms / FWHM_TO_SIGMA
    if np.any(arrival - half_window < time[0]) or np.any(arrival + half_window > time[-1]):
        raise ValueError("Incomplete dispersed-channel integration window")
    mask = abs(time[None, :] - arrival[:, None]) <= half_window
    return np.sum(np.where(mask, intensity, 0.0), axis=1) * dt
