"""Small, direct physical checks for scattering, shared-DM components and drift."""

from dataclasses import replace
from pathlib import Path
import warnings

import numpy as np
import pytest
from scipy.integrate import quad

from frb_simulator import (FWHM_TO_SIGMA, ComponentConfig, SamplingWarning, dedisperse,
                           gaussian, load_config, sampled_peak, simulate)
from propagation import drift_delays_ms, scattered_gaussian, scattering_times_ms

STEP = Path(__file__).resolve().parents[1]


def config(name="scattering"):
    return load_config(STEP / "configs" / f"{name}.yaml")[0]


def test_zero_scattering_and_drift_reproduce_stage2():
    cfg = load_config(STEP/"configs/tilted.yaml")[0]
    sim = simulate(replace(cfg,scattering_ms=0,drift_rate=0))
    with np.load(STEP/"tests/fixtures/tilted.npz",allow_pickle=False) as saved:
        np.testing.assert_array_equal(sim.intensity,saved["intensity"])


@pytest.mark.parametrize("tau",[0.001,2.0,20.0])
def test_stable_scattering_matches_independent_quadrature(tau):
    u=np.array([-5.,0.,2.,10.,40.])
    actual=scattered_gaussian(u,4.,tau)
    # Substitute scattering-kernel lag s=tau*v, integrate g(u-s)*exp(-v).
    reference=[]
    sigma=4/FWHM_TO_SIGMA
    for t in u:
        # Split around the localized convolution integrand so adaptive integration
        # cannot miss a late, small peak when mapping the infinite interval.
        edges=sorted({0.,1.,10.,50.,*[(t+n*sigma)/tau for n in [-8,0,8] if t+n*sigma>0]})
        edges.append(np.inf)
        reference.append(sum(quad(lambda v: float(gaussian(t-tau*v,0,4))*np.exp(-v),
                                  a,b,epsabs=1e-13,epsrel=1e-11)[0]
                             for a,b in zip(edges[:-1],edges[1:])))
    np.testing.assert_allclose(actual,reference,atol=2e-11,rtol=1e-9)


def test_scattering_conserves_area_and_does_not_restore_peak():
    cfg=replace(config(),dm_pc_cm3=0,scattering_ms=8.,channel_count=16,
                time_start_ms=-30.,time_stop_ms=650.,time_resolution_ms=.05)
    sim=simulate(cfg)
    area=np.sqrt(2*np.pi)*cfg.intrinsic_fwhm_ms/FWHM_TO_SIGMA
    np.testing.assert_allclose(sim.intensity.sum(axis=1)*cfg.time_resolution_ms,area,rtol=1e-10)
    unscattered=simulate(replace(cfg,scattering_ms=0))
    assert np.all(sim.intensity.max(axis=1)<unscattered.intensity.max(axis=1))
    u=np.array([60.,80.,100.])
    tail=scattered_gaussian(u,4,8)
    np.testing.assert_allclose(np.diff(np.log(tail))/np.diff(u),-1/8,rtol=1e-12)


def test_finite_window_loss_recorded_not_renormalized():
    cfg=replace(config(),dm_pc_cm3=0,scattering_ms=20,scattering_index=0,
                reference_toa_ms=10.,time_start_ms=-10.,time_stop_ms=30.,
                time_resolution_ms=.02,channel_count=16)
    with pytest.warns(SamplingWarning,match="truncates scattering tails"):
        sim=simulate(cfg)
    analytic=sim.metadata["analytic_window_fraction"]
    sampled=sim.metadata["sampled_area_fraction"]
    assert .5<analytic<.7
    assert abs(sampled-analytic)<1e-7
    assert sim.metadata["peak_renormalized"] is False


def test_frequency_scattering_index_and_dm_independence():
    freq=np.array([1000.,1250.,1500.])
    tau=scattering_times_ms(freq,8,1250,4)
    assert tau[1]==8 and tau[0]>tau[1]>tau[2]
    slope=np.polyfit(np.log(freq/1250),np.log(tau/8),1)[0]
    assert slope==pytest.approx(-4,abs=1e-12)
    a,b=simulate(config()),simulate(replace(config(),dm_pc_cm3=60))
    np.testing.assert_array_equal(a.scattering_tau_ms,b.scattering_tau_ms)


def test_components_sum_one_event_and_combined_modules():
    cfg=replace(config("components"),scattering_ms=2)
    components=tuple(replace(c,drift_rate=-20+i*5) for i,c in enumerate(cfg.components))+(ComponentConfig(
        component_id="c04",time_offset_ms=30,width_ms=4,relative_amplitude=.3,
        spectral_model="power_law",center_freq_mhz=None,spectral_fwhm_mhz=None,
        spectral_index=-1,drift_rate=15),)
    cfg=replace(cfg,components=components)
    sim=simulate(cfg)
    np.testing.assert_array_equal(sim.intensity,sim.component_intensity.sum(axis=0))
    for i,c in enumerate(components):
        single=simulate(replace(cfg,components=(c,)))
        np.testing.assert_array_equal(single.intensity,sim.component_intensity[i])
    assert sim.metadata["component_count"]==4
    assert {c["event_id"] for c in sim.metadata["components"]}=={cfg.event_id}
    assert [c["component_id"] for c in sim.metadata["components"]]==["c01","c02","c03","c04"]


def test_explicit_single_component_matches_legacy_signal():
    cfg=load_config(STEP/"configs/basic.yaml")[0]
    c=ComponentConfig(width_ms=cfg.intrinsic_fwhm_ms,center_freq_mhz=cfg.spectral_center_mhz,
                      spectral_fwhm_mhz=cfg.spectral_fwhm_mhz)
    np.testing.assert_array_equal(simulate(cfg).intensity,simulate(replace(cfg,components=(c,))).intensity)


@pytest.mark.parametrize("rate",[20.,-20.])
def test_signed_drift_remains_after_correct_dedispersion(rate):
    cfg=replace(config("drift"),components=(),drift_rate=rate)
    sim=simulate(cfg)
    aligned=dedisperse(sim)
    measured=np.array([sampled_peak(sim.time_ms,row) for row in aligned])
    expected=cfg.reference_toa_ms+drift_delays_ms(sim.frequency_mhz,cfg.reference_frequency_mhz,rate)
    assert np.max(abs(measured-expected))<.001
    fitted_rate=1/np.polyfit(sim.frequency_mhz,measured,1)[0]
    assert fitted_rate==pytest.approx(rate,rel=1e-5)
    assert np.sign(measured[-1]-measured[0])==np.sign(rate)


def test_no_drift_is_exactly_zero_delay():
    np.testing.assert_array_equal(drift_delays_ms([1000,1250,1500],1500,0),np.zeros(3))
