"""Stage 4: rectangular time/channel averages, white noise and linear ADC.

Uses existing spectra, DM, drift and scattered-pulse CDF. Physics is unchanged:
the continuous model is integrated rather than resampled from a center-sampled
array. Time averaging is analytic; frequency averaging uses fixed-order Gauss-
Legendre nodes including intra-channel delays. No FAST/PSRFITS encoding or gains.
"""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import warnings

import numpy as np
from numpy.polynomial.legendre import leggauss
from scipy.special import ndtr

from frb_simulator import (FWHM_TO_SIGMA, SignalConfig, SamplingWarning,
                           dispersion_delay_ms, resolved_components)
from spectral import intrinsic_spectrum
from propagation import drift_delays_ms, scattering_times_ms, pulse_cdf


@dataclass(frozen=True)
class InstrumentConfig:
    dt_ms: float
    observation_start_ms: float
    observation_duration_ms: float
    freq_min_mhz: float
    freq_max_mhz: float
    nchan: int
    frequency_quadrature: int = 64

    def __post_init__(self):
        if (self.dt_ms <= 0 or self.observation_duration_ms <= 0
                or self.freq_min_mhz <= 0 or self.freq_max_mhz <= self.freq_min_mhz
                or self.nchan < 1 or self.frequency_quadrature < 2):
            raise ValueError("Positive resolutions, ascending band and valid quadrature required")
        n=self.observation_duration_ms/self.dt_ms
        if not np.isclose(n,round(n),rtol=0,atol=1e-8):
            raise ValueError("Duration must be an integer number of time bins")


@dataclass(frozen=True)
class NoiseConfig:
    reference_noise_std: float = 1.0  # Per OUTPUT pixel; no radiometer scaling implied.
    background_mean: float = 0.0
    seed: int = 20261009
    enabled: bool = True

    def __post_init__(self):
        if self.reference_noise_std <= 0:
            raise ValueError("A positive reference noise variance is required for ideal S/N")


@dataclass(frozen=True)
class NormalizationConfig:
    amplitude_mode: str = "fixed_amplitude"
    requested_amplitude: float | None = 1.0
    target_snr: float | None = None

    def __post_init__(self):
        if self.amplitude_mode == "fixed_amplitude":
            if self.requested_amplitude is None or self.requested_amplitude <= 0 or self.target_snr is not None:
                raise ValueError("fixed_amplitude requires only a positive requested_amplitude")
        elif self.amplitude_mode == "fixed_ideal_snr":
            if self.target_snr is None or self.target_snr <= 0 or self.requested_amplitude is not None:
                raise ValueError("fixed_ideal_snr requires only a positive target_snr")
        else:
            raise ValueError("Unknown amplitude_mode")


@dataclass(frozen=True)
class QuantizationConfig:
    mode: str = "float32"  # float32, 8bit, 2bit
    lower: float = 0.0
    upper: float = 10.0

    def __post_init__(self):
        if self.mode not in {"float32","8bit","2bit"} or self.upper <= self.lower:
            raise ValueError("Valid quantization mode and ascending linear range required")


def quantize(data, config: QuantizationConfig):
    """ADC on background+signal; returns codes, decoded intensity and diagnostics.

    Integer modes: q=clip(floor((x-offset)/scale+0.5),0,2^b-1),
    offset=lower, scale=(upper-lower)/(2^b-1), decoded=offset+scale*q.
    Ties round upward. Clipping means x outside [lower,upper], distinct from
    merely occupying an endpoint code. 2bit uses unpacked uint8 values 0..3.
    """
    x=np.asarray(data,dtype=np.float64)
    if config.mode == "float32":
        codes=x.astype(np.float32)
        decoded=codes.astype(np.float64)
        meta={"mode":"float32","bits":None,"offset":0.,"scale":1.,
              "clip_fraction":0.,"rail_fraction":None,"packing":"floating reference"}
    else:
        bits=8 if config.mode=="8bit" else 2
        maximum=2**bits-1
        scale=(config.upper-config.lower)/maximum
        codes=np.clip(np.floor((x-config.lower)/scale+.5),0,maximum).astype(np.uint8)
        decoded=config.lower+scale*codes.astype(np.float64)
        meta={"mode":config.mode,"bits":bits,"offset":config.lower,"scale":scale,
              "clip_fraction":float(np.mean((x<config.lower)|(x>config.upper))),
              "rail_fraction":float(np.mean((codes==0)|(codes==maximum))),
              "packing":"unpacked uint8 codes; NOT FAST PSRFITS"}
    error=decoded-x
    meta.update(input_unit="arbitrary linear intensity",input_min=float(x.min()),input_max=float(x.max()),
                quantization_bias=float(error.mean()),quantization_rmse=float(np.sqrt(np.mean(error**2))),
                max_absolute_error=float(np.max(abs(error))))
    return codes,decoded,meta


@dataclass(frozen=True)
class Observation:
    config: SignalConfig  # Physics; legacy axis fields are ignored by observe().
    instrument: InstrumentConfig
    time_ms: np.ndarray
    time_edges_ms: np.ndarray
    frequency_mhz: np.ndarray
    frequency_edges_mhz: np.ndarray
    intensity: np.ndarray  # Bin-averaged signal, before noise or quantization.
    component_intensity: np.ndarray
    background: np.ndarray
    data_before_quantization: np.ndarray
    quantized_codes: np.ndarray
    reconstructed: np.ndarray
    metadata: dict


def sample_signal(physics: SignalConfig, instrument: InstrumentConfig):
    """Unit event-amplitude response and metadata; ignore legacy sample axes/amplitude.

    R[j,n]=(1/(df*dt)) integral_channel integral_bin I(nu,t) dt dnu.
    Rectangular frequency/time response, no hidden peak or area renormalization.
    """
    p,c=physics,instrument
    time_edges=c.observation_start_ms+np.arange(round(c.observation_duration_ms/c.dt_ms)+1)*c.dt_ms
    freq_edges=np.linspace(c.freq_min_mhz,c.freq_max_mhz,c.nchan+1)
    freq=(freq_edges[:-1]+freq_edges[1:])/2
    nodes,weights=leggauss(c.frequency_quadrature)
    components=resolved_components(p)
    arrays=np.zeros((len(components),c.nchan,len(time_edges)-1),dtype=np.float64)
    full_area=0.; window_area=0.; max_node_gap_ratio=0.
    component_meta=[]
    for k,comp in enumerate(components):
        area=np.sqrt(2*np.pi)*comp.width_ms/FWHM_TO_SIGMA
        for j in range(c.nchan):
            df=freq_edges[j+1]-freq_edges[j]
            subfreq=freq[j]+.5*df*nodes
            spectrum=intrinsic_spectrum(subfreq,comp.spectrum)
            centers=p.reference_toa_ms+comp.time_offset_ms+dispersion_delay_ms(
                subfreq,p.dm_pc_cm3,p.reference_frequency_mhz)+drift_delays_ms(
                subfreq,p.reference_frequency_mhz,comp.drift_rate)
            tau=scattering_times_ms(subfreq,p.scattering_ms,p.scattering_ref_freq_mhz,p.scattering_index)
            cdf=pulse_cdf(time_edges[None,:]-centers[:,None],comp.width_ms,tau[:,None])
            bin_mean=area*np.maximum(np.diff(cdf,axis=1),0.)/c.dt_ms
            spectral_weight=.5*weights*spectrum*comp.relative_amplitude
            arrays[k,j]=spectral_weight@bin_mean
            full_area+=df*area*np.sum(spectral_weight)
            window_area+=df*area*np.sum(spectral_weight*(cdf[:,-1]-cdf[:,0]))
            max_node_gap_ratio=max(max_node_gap_ratio,float(np.max(abs(np.diff(centers)))/comp.width_ms))
        component_meta.append({**asdict(comp),"component_id":comp.component_id or f"c{k+1:02d}",
                               "event_id":p.event_id})
    if max_node_gap_ratio>1/3:
        warnings.warn("Frequency quadrature may underresolve intra-channel structure; double order and check convergence",
                      SamplingWarning,stacklevel=2)
    fraction=window_area/full_area
    if fraction<.9999:
        warnings.warn("Observation window truncates signal/scattering area; loss recorded, no renormalization",
                      SamplingWarning,stacklevel=2)
    meta={"event_id":p.event_id,"component_count":len(components),"components":component_meta,
          "time_integration":"analytic Gaussian/ex-Gaussian CDF differences",
          "frequency_integration":"fixed-order Gauss-Legendre channel average; DM evaluated at every node",
          "frequency_quadrature":c.frequency_quadrature,"max_node_time_gap_over_width":max_node_gap_ratio,
          "analytic_window_fraction":float(fraction),"unit_amplitude_band_area":float(full_area),
          "unit_amplitude_window_area":float(window_area),
          "sampled_band_area":float(arrays.sum()*c.dt_ms*(freq_edges[1]-freq_edges[0])),
          "legacy_physics_axes_used":False,"intensity_unit":"arbitrary linear intensity",
          "band_area_unit":"arbitrary linear intensity * ms * MHz"}
    return time_edges,freq_edges,arrays,meta


def observe(physics, instrument, noise=NoiseConfig(), normalization=None,
            quantization=QuantizationConfig()):
    """Sample, set amplitude using the integrated template, add background, then ADC.

    White noise is independent per final time/channel pixel with known variance.
    ideal_snr=A*||R||_2/sigma, NOT physical fluence or DRAFTS search S/N.
    Default fixed_amplitude preserves physics.amplitude; an explicit normalization
    controller replaces that coefficient, retaining component relative amplitudes.
    """
    if normalization is None:
        normalization=NormalizationConfig(requested_amplitude=physics.amplitude)
    te,fe,components,metadata=sample_signal(physics,instrument)
    template=components.sum(axis=0)
    norm=float(np.linalg.norm(template))
    if normalization.amplitude_mode=="fixed_ideal_snr":
        amplitude=normalization.target_snr*noise.reference_noise_std/norm
    else:
        amplitude=normalization.requested_amplitude
    components=components*amplitude
    signal=template*amplitude
    rng=np.random.default_rng(noise.seed)
    background=np.full(signal.shape,noise.background_mean,dtype=float)
    if noise.enabled:
        background+=rng.normal(0,noise.reference_noise_std,signal.shape)
    total=background+signal
    codes,decoded,qmeta=quantize(total,quantization)
    metadata.update(amplitude_mode=normalization.amplitude_mode,
        requested_amplitude=normalization.requested_amplitude,target_snr=normalization.target_snr,
        reference_noise_std=noise.reference_noise_std,applied_amplitude=float(amplitude),
        achieved_ideal_snr=float(np.linalg.norm(signal)/noise.reference_noise_std),
        noise=asdict(noise),quantization=qmeta,instrument=asdict(instrument),
        signal_band_area=float(signal.sum()*instrument.dt_ms*(fe[1]-fe[0])))
    return Observation(physics,instrument,(te[:-1]+te[1:])/2,te,(fe[:-1]+fe[1:])/2,fe,
                       signal,components,background,total,codes,decoded,metadata)


def quantized_background_moments(noise, quantization):
    """Exact noise-only ADC mean/std under specified iid Gaussian input background."""
    if quantization.mode=="float32":
        return noise.background_mean,noise.reference_noise_std
    n=256 if quantization.mode=="8bit" else 4
    levels=np.linspace(quantization.lower,quantization.upper,n)
    thresholds=(levels[:-1]+levels[1:])/2
    cdf=ndtr((thresholds-noise.background_mean)/noise.reference_noise_std)
    probability=np.diff(np.r_[0.,cdf,1.])
    mean=float(levels@probability)
    std=float(np.sqrt(np.sum((levels-mean)**2*probability)))
    return mean,std


def matched_filter_snr(decoded, signal_template, background_mean, background_std):
    """Known-template score in noise-only output sigma units, for one realization.

    Unit-L2 template u; z=<u,decoded-mu>/sigma. For ADC data mu/sigma are the
    noise-only quantized Gaussian moments. This is a background-calibrated score,
    not a DRAFTS search statistic, optimal nonlinear-ADC detector or completeness.
    """
    unit=signal_template/np.linalg.norm(signal_template)
    return float(np.sum(unit*(decoded-background_mean))/background_std)


def save_observation(path, observation):
    o=observation
    np.savez_compressed(path,time_ms=o.time_ms,time_edges_ms=o.time_edges_ms,
        frequency_mhz=o.frequency_mhz,frequency_edges_mhz=o.frequency_edges_mhz,
        signal=o.intensity,component_signal=o.component_intensity,background=o.background,
        data_before_quantization=o.data_before_quantization,codes=o.quantized_codes,
        reconstructed=o.reconstructed,metadata_json=json.dumps(o.metadata,sort_keys=True),
        physical_config_json=json.dumps(asdict(o.config),sort_keys=True))
