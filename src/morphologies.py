"""Paper templates and illustrative dynamic spectra for the interactive viewer.

All times refer to 1500 MHz. The extra examples are synthetic combinations of
Gaussian components. They carry no population weights or inferred emission
mechanism. In particular, the narrow structures in 'patches' are intrinsic
envelopes and the small DM in 'micro' keeps a microsecond preview affordable.

Use dataclasses.replace on the returned SignalConfig or its components for
custom variations. Revisit the sampling grid when changing physical scales.
"""

from dataclasses import replace
from math import ceil, floor

from frb_simulator import ComponentConfig, SignalConfig, dispersion_delay_ms, resolved_components
from injection import family_signal


PRESETS = {
    "narrow": "窄带单脉冲",
    "P01": "高斯谱宽 50 MHz",
    "P02": "低频窄带",
    "P03": "高频窄带",
    "P04": "高斯谱宽 150 MHz",
    "P05": "平坦频谱",
    "P06": "窄带散射",
    "P07": "向下漂移",
    "P08": "双脉冲",
    "cascade": "三级下漂",
    "rise": "向上漂移",
    "train": "等间隔脉冲",
    "micro": "微秒子脉冲",
    "patches": "斑块频谱",
    "tilted": "低频更亮的幂律谱",
    "tail": "宽带散射",
}


def _component(offset_ms, width_ms, amplitude, center_mhz, bandwidth_mhz, drift=0.0):
    return ComponentConfig(
        time_offset_ms=offset_ms, width_ms=width_ms, relative_amplitude=amplitude,
        center_freq_mhz=center_mhz, spectral_fwhm_mhz=bandwidth_mhz, drift_rate=drift,
    )


def _example(name):
    base = family_signal("P01", toa_ms=0.0, event_id=name)
    if name == "narrow":
        # Illustrative Gaussian scales from arXiv:2210.03607, Section 2.3
        # and Fig. 5. Convert the observed FWTM peaks (7.4 ms, 277 MHz)
        # to FWHM with sqrt(ln(2)/ln(10)) and round for the initial controls.
        return replace(base, dm_pc_cm3=410.0, intrinsic_fwhm_ms=4.0,
                       spectral_fwhm_mhz=150.0)
    if name == "cascade":
        return replace(base, dm_pc_cm3=80.0, components=(
            _component(0.0, 4.0, 0.88, 1405.0, 165.0, -28.0),
            _component(8.0, 5.0, 1.00, 1255.0, 195.0, -28.0),
            _component(16.0, 5.5, 0.76, 1110.0, 175.0, -28.0),
        ))
    if name == "rise":
        return replace(base, dm_pc_cm3=120.0, intrinsic_fwhm_ms=3.0,
                       spectral_fwhm_mhz=400.0, drift_rate=18.0)
    if name == "train":
        return replace(base, dm_pc_cm3=65.0, components=tuple(
            _component(5.0 * k, 1.5, amp, 1250.0, 330.0)
            for k, amp in enumerate((1.0, 0.72, 0.90, 0.50, 0.61))
        ))
    if name == "micro":
        return replace(base, dm_pc_cm3=0.04, components=(
            _component(0.000, 0.004, 0.82, 1290.0, 310.0),
            _component(0.008, 0.002, 1.00, 1190.0, 250.0),
            _component(0.023, 0.005, 0.58, 1250.0, 390.0),
        ))
    if name == "patches":
        return replace(base, dm_pc_cm3=95.0, components=(
            _component(0.0, 2.5, 0.75, 1310.0, 46.0),
            _component(0.9, 2.0, 0.53, 1435.0, 35.0),
            _component(2.6, 1.8, 1.00, 1165.0, 62.0),
            _component(3.2, 2.4, 0.65, 1060.0, 33.0),
            _component(6.5, 2.1, 0.85, 1350.0, 60.0),
        ))
    if name in ("tilted", "tail"):
        # A full-band pulse isolates spectral weighting from scattering.
        broadband = replace(base, spectral_model="power_law", center_freq_mhz=None,
                            spectral_fwhm_mhz=None, intrinsic_fwhm_ms=4.0)
        if name == "tilted":
            return replace(broadband, dm_pc_cm3=130.0, spectral_index=-2.0)
        return replace(broadband, dm_pc_cm3=100.0, scattering_ms=6.0)
    raise ValueError(f"Unknown morphology {name!r}. Choose from {', '.join(PRESETS)}.")


def preset(name: str) -> SignalConfig:
    """Return the physical model with a point-sampling grid for preview.

    P01–P08 use the paper's physical parameters, with a new time origin and
    display grid. For injection use the actual observing grid instead.
    """
    if name in PRESETS and name.startswith("P"):
        signal = family_signal(name, toa_ms=0.0, event_id=name)
    else:
        signal = _example(name)
    parts = resolved_components(signal)
    # Include all intrinsic centers before and after removal of dispersion.
    # Their linear drifts attain both extrema at the band edges.
    low, high = signal.frequency_min_mhz, signal.frequency_max_mhz
    shifts = [(low - high) / c.drift_rate if c.drift_rate else 0.0 for c in parts]
    start = min(c.time_offset_ms + min(0.0, shift) - 5 * c.width_ms
                for c, shift in zip(parts, shifts))
    stop = max(c.time_offset_ms + max(0.0, shift) + 5 * c.width_ms
               for c, shift in zip(parts, shifts))
    stop += float(dispersion_delay_ms(low, signal.dm_pc_cm3, high))
    stop += 14 * signal.scattering_ms * (low / signal.scattering_ref_freq_mhz) ** (
        -signal.scattering_index
    )
    dt = min(c.width_ms for c in parts) / 8
    return replace(signal, channel_count=192, time_resolution_ms=dt,
                   time_start_ms=floor(start / dt) * dt,
                   time_stop_ms=ceil(stop / dt) * dt)
