"""Ten direct checks: bin averaging, smearing, ADC and S/N; no Monte Carlo."""
from dataclasses import replace
from math import erf, sqrt, pi
from pathlib import Path
import warnings

import numpy as np

from frb_simulator import FWHM_TO_SIGMA, SamplingWarning, load_config, gaussian
from instrument import (InstrumentConfig,NoiseConfig,NormalizationConfig,QuantizationConfig,
                        observe,quantize,quantized_background_moments,matched_filter_snr)

STEP=Path(__file__).resolve().parents[1]


def physics():
    return replace(load_config(STEP/"configs/full.yaml")[0],dm_pc_cm3=0,
                   reference_toa_ms=10,reference_frequency_mhz=1250)


def response(p=None,dt=.5,nchan=16,quadrature=16):
    return observe(p or physics(),InstrumentConfig(dt,-20,80,1200,1300,nchan,quadrature),
                   noise=NoiseConfig(enabled=False))


def variance(o):
    w=o.intensity[0]/o.intensity[0].sum()
    mean=np.sum(w*o.time_ms)
    return float(np.sum(w*(o.time_ms-mean)**2))


def test_time_averages_conserve_area_at_different_resolutions():
    for dt in [.1,2.,8.]:
        o=response(dt=dt)
        expected=sqrt(2*pi)*4/FWHM_TO_SIGMA
        np.testing.assert_allclose(o.intensity.sum(axis=1)*dt,expected,rtol=1e-13)
        np.testing.assert_allclose(o.time_ms,(o.time_edges_ms[:-1]+o.time_edges_ms[1:])/2)


def test_bin_average_is_not_center_sample():
    p=replace(physics(),intrinsic_fwhm_ms=1,reference_toa_ms=.3)
    o=observe(p,InstrumentConfig(8,-4,16,1200,1300,1,16),noise=NoiseConfig(enabled=False))
    assert abs(o.intensity[0,0]-float(gaussian(0,.3,1)))>.5


def test_frequency_average_conserves_observed_gaussian_spectral_area():
    p=replace(physics(),spectral_model="gaussian",center_freq_mhz=1250,spectral_fwhm_mhz=40)
    expected_time=sqrt(2*pi)*4/FWHM_TO_SIGMA
    sigma=40/FWHM_TO_SIGMA
    expected_freq=sqrt(2*pi)*sigma*erf(50/(sqrt(2)*sigma))
    for nchan in [4,16,64]:
        o=response(p,nchan=nchan)
        total=o.intensity.sum()*o.instrument.dt_ms*(100/nchan)
        assert abs(total/(expected_time*expected_freq)-1)<1e-12
        np.testing.assert_allclose(np.diff(o.frequency_edges_mhz),100/nchan)


def test_scattered_finite_window_loss_is_recorded():
    p=replace(physics(),scattering_ms=20,scattering_index=0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",SamplingWarning)
        o=observe(p,InstrumentConfig(.5,-10,40,1200,1300,4,16),noise=NoiseConfig(enabled=False))
    fraction=o.metadata['analytic_window_fraction']
    assert .63<fraction<.64
    assert abs(o.metadata['sampled_band_area']/o.metadata['unit_amplitude_band_area']-fraction)<1e-14


def test_intra_channel_smearing_matches_analytic_delay_span():
    inst=InstrumentConfig(.05,-60,120,1246,1254,1,256)
    p=replace(physics(),reference_toa_ms=0,intrinsic_fwhm_ms=.4)
    a=observe(p,inst,noise=NoiseConfig(enabled=False))
    b=observe(replace(p,dm_pc_cm3=600),inst,noise=NoiseConfig(enabled=False))
    equivalent_span=sqrt(12*(variance(b)-variance(a)))
    approximation=.0083*600*8/1.25**3
    assert abs(equivalent_span/approximation-1)<5e-4


def test_fine_results_average_to_coarse_time_and_frequency():
    p=replace(physics(),dm_pc_cm3=500,intrinsic_fwhm_ms=.8)
    inst=InstrumentConfig(.1,-150,500,1200,1300,32,64)
    fine=observe(p,inst,noise=NoiseConfig(enabled=False))
    coarse_time=observe(p,replace(inst,dt_ms=2),noise=NoiseConfig(enabled=False))
    np.testing.assert_allclose(fine.intensity.reshape(32,-1,20).mean(axis=2),coarse_time.intensity,atol=1e-13)
    coarse_freq=observe(p,replace(inst,nchan=8,frequency_quadrature=256),noise=NoiseConfig(enabled=False))
    np.testing.assert_allclose(fine.intensity.reshape(8,4,-1).mean(axis=1),coarse_freq.intensity,atol=1e-7)
    doubled=observe(p,replace(inst,nchan=8,frequency_quadrature=512),noise=NoiseConfig(enabled=False))
    np.testing.assert_allclose(coarse_freq.intensity,doubled.intensity,atol=1e-7)


def test_adc_codes_decode_clipping_and_error():
    q=QuantizationConfig("2bit",0,9)
    x=np.array([-1.,0.,1.4,1.5,3.,6.,9.,10.])
    codes,decoded,meta=quantize(x,q)
    np.testing.assert_array_equal(codes,[0,0,0,1,1,2,3,3])
    np.testing.assert_array_equal(decoded,codes*3.)
    assert meta['clip_fraction']==.25 and meta['scale']==3 and meta['offset']==0
    assert np.max(abs(decoded[1:-1]-x[1:-1]))<=1.5
    codes,decoded,_=quantize(np.array([0.,.5,255.,256.]),QuantizationConfig("8bit",0,255))
    np.testing.assert_array_equal(codes,[0,1,255,255])
    a,b,m=quantize(x,QuantizationConfig("float32"))
    assert a.dtype==np.float32 and m['clip_fraction']==0
    np.testing.assert_array_equal(b,x.astype(np.float32).astype(float))


def test_fixed_ideal_snr_and_reproducible_background():
    p=physics(); inst=InstrumentConfig(.5,-20,80,1200,1300,16,16)
    fixed=observe(replace(p,amplitude=2),inst,noise=NoiseConfig(enabled=False))
    unit=observe(p,inst,noise=NoiseConfig(enabled=False))
    np.testing.assert_array_equal(fixed.intensity,2*unit.intensity)
    assert fixed.metadata['requested_amplitude']==2 and fixed.metadata['amplitude_mode']=='fixed_amplitude'
    norm=NormalizationConfig("fixed_ideal_snr",None,12)
    a=observe(p,inst,NoiseConfig(.2,5,77),norm)
    b=observe(p,inst,NoiseConfig(.2,5,77),norm)
    assert abs(a.metadata['achieved_ideal_snr']-12)<1e-12
    np.testing.assert_array_equal(a.background,b.background)
    assert abs(matched_filter_snr(a.intensity,a.intensity,0,.2)-12)<1e-12


def test_noise_only_adc_moments_define_common_snr_units():
    noise=NoiseConfig(1,5)
    for mode in ['float32','8bit','2bit']:
        mean,std=quantized_background_moments(noise,QuantizationConfig(mode,0,10))
        assert abs(mean-5)<1e-12 and std>0
    mean,std=quantized_background_moments(noise,QuantizationConfig("2bit",0,10))
    assert 1.6<std<1.7  # Four-level output noise differs from input sigma=1.


def test_instrument_combines_existing_scattering_components_and_drift():
    p=replace(load_config(STEP/"configs/drift.yaml")[0],scattering_ms=2)
    o=observe(p,InstrumentConfig(1,-30,680,1000,1500,16,128),noise=NoiseConfig(enabled=False))
    np.testing.assert_allclose(o.intensity,o.component_intensity.sum(axis=0),atol=1e-15)
    assert o.metadata['component_count']==3
