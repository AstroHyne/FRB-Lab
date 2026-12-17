from dataclasses import replace
import json
import numpy as np
import pytest
from astropy.io import fits
from frb_simulator import load_config, ComponentConfig
from psrfits_injection import InjectionEvent, inject, row_template
from psrfits import PSRFITS
from psrfits_fixture import synthetic
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]


def physics(**updates):
    p,_=load_config(BASE/'configs/full.yaml')
    return replace(p,dm_pc_cm3=2.,reference_toa_ms=45.,intrinsic_fwhm_ms=2.,**updates)


def run(tmp_path,events,files=None):
    files=files or [synthetic(tmp_path/'in.fits')]
    outputs=[tmp_path/f'out{i}.fits' for i in range(len(files))]
    truth=inject(files,outputs,events,tmp_path/'truth.json',time_convention='file',quadrature=16)
    return files,outputs,truth


def test_zero_and_coordinates(tmp_path):
    files,outs,truth=run(tmp_path,[InjectionEvent(physics(),amplitude=0.)])
    a,b=PSRFITS(files[0]),PSRFITS(outs[0])
    for row in range(a.nrow):
        np.testing.assert_array_equal(a.decode_row(row)[0],b.decode_row(row)[0])
        np.testing.assert_array_equal(a.decode_row(row)[1],b.decode_row(row)[1])
    for x,y in zip(a.read_i(),b.read_i()): np.testing.assert_array_equal(x,y)
    assert truth['events'][0]['actual_written_signal_strength']['sum_linear_pixels']==0


def test_linear_decode_and_quantization(tmp_path):
    files,outs,truth=run(tmp_path,[InjectionEvent(physics(),amplitude=3.2)])
    a,b=PSRFITS(files[0]),PSRFITS(outs[0]); errors=[]; actual_sum=0
    for row in range(a.nrow):
        codes,decoded=a.decode_row(row); after_codes,after=b.decode_row(row)
        np.testing.assert_allclose(decoded,codes*.25-4.,rtol=0,atol=0)
        parts,_=row_template(a,row,a.start_time,physics(),16); expected=3.2*parts.sum(axis=0)
        actual=(b.stokes_i(after)-a.stokes_i(decoded)).T
        errors.append(abs(actual-expected).max()); actual_sum+=actual.sum()
        np.testing.assert_array_equal(codes[:,2:],after_codes[:,2:])
    assert max(errors)<=.25+1e-12  # two half-steps in decoded I.
    assert actual_sum==truth['events'][0]['actual_written_signal_strength']['sum_linear_pixels']
    assert truth['joint_written_signal']['clipping_fraction']==0
    with fits.open(files[0]) as a, fits.open(outs[0]) as b:
        for name in a[1].columns.names:
            if name!='DATA': np.testing.assert_array_equal(a[1].data[name],b[1].data[name])
        assert b[1].verify_checksum()==1


def test_multiple_truth_and_combined_physics(tmp_path):
    comp=(ComponentConfig(component_id='c1',width_ms=2.,drift_rate=-50.),
          ComponentConfig(component_id='c2',time_offset_ms=6.,width_ms=1.))
    e1=InjectionEvent(physics(event_id='one',components=comp,scattering_ms=1.),amplitude=2.)
    e2=InjectionEvent(replace(physics(),event_id='two',reference_toa_ms=85.),amplitude_mode='fixed_ideal_snr',amplitude=None,target_snr=20.)
    files,outs,t=run(tmp_path,[e1,e2])
    saved=json.loads((tmp_path/'truth.json').read_text())
    assert [e['event_id'] for e in saved['events']]==['one','two']
    assert saved['events'][0]['component_count']==2
    assert saved['events'][1]['intended_signal_strength']['ideal_snr']==pytest.approx(20.)
    a=PSRFITS(files[0]); b=PSRFITS(outs[0]); delta=b.read_i()[2]-a.read_i()[2]
    assert delta.sum()==pytest.approx(t['joint_written_signal']['actual_sum'])
    assert 'telescopes' in t['actual_attribution']
    assert sum(e['actual_written_signal_strength']['sum_linear_pixels'] for e in t['events'])==pytest.approx(delta.sum())


def test_cross_file_timing_and_gap(tmp_path):
    files=[synthetic(tmp_path/'a.fits'),synthetic(tmp_path/'b.fits',start_s=.148)]
    p=replace(physics(),reference_toa_ms=125.,intrinsic_fwhm_ms=12.)
    _,outs,t=run(tmp_path,[InjectionEvent(p,amplitude=5.)],files)
    assert t['gaps_ms'][0]==pytest.approx([128.,148.],abs=1e-6)
    r0,r1=PSRFITS(files[0]),PSRFITS(files[1])
    assert r1.row_edges_ms(0,r0.start_time)[0]==pytest.approx(148.,abs=1e-6)
    coverage=t['events'][0]['file_coverage']
    assert len(set(c['input_file'] for c in coverage))==2
    assert 0<t['events'][0]['valid_coverage_fraction']<1
    for i in range(2):
        np.testing.assert_array_equal(PSRFITS(files[i]).frequency_mhz,PSRFITS(outs[i]).frequency_mhz)


def test_descending_frequency(tmp_path):
    a=synthetic(tmp_path/'a.fits'); b=synthetic(tmp_path/'b.fits',descending=True)
    r,s=PSRFITS(a),PSRFITS(b)
    x,_=row_template(r,0,r.start_time,physics(),16)
    y,_=row_template(s,0,s.start_time,physics(),16)
    np.testing.assert_allclose(x,y[:,::-1],rtol=0,atol=0)


def test_saturation_recorded(tmp_path):
    files,outs,t=run(tmp_path,[InjectionEvent(physics(),amplitude=200.)])
    event=t['events'][0]
    assert event['clipping_fraction']>0
    assert event['relative_integrated_bias']<0
    assert PSRFITS(outs[0]).decode_row(0)[0].max()==255


def test_reproducible_and_source_unchanged(tmp_path):
    source=synthetic(tmp_path/'in.fits'); before=source.read_bytes()
    e=InjectionEvent(physics(),amplitude=4.)
    for n in [1,2]:
        inject([source],[tmp_path/f'o{n}.fits'],[e],tmp_path/f't{n}.json',time_convention='file')
    assert source.read_bytes()==before
    with fits.open(tmp_path/'o1.fits') as a, fits.open(tmp_path/'o2.fits') as b:
        np.testing.assert_array_equal(a[1].data,b[1].data)
        # FITS checksum comments may record different wall-clock write times.
        for x,y in zip(a,b):
            for key in x.header:
                if key not in {'CHECKSUM','DATASUM'}: assert x.header[key]==y.header[key]
    a=json.loads((tmp_path/'t1.json').read_text()); b=json.loads((tmp_path/'t2.json').read_text())
    assert a['events'][0]['actual_written_signal_strength']==b['events'][0]['actual_written_signal_strength']


def test_known_format_only_and_weights(tmp_path):
    p=synthetic(tmp_path/'i.fits',pol_type='I')
    with fits.open(p,mode='update') as h: h[1].data['DAT_WTS'][:,0]=0
    _,outs,t=run(tmp_path,[InjectionEvent(physics(),amplitude=3.)],[p])
    a,b=PSRFITS(p),PSRFITS(outs[0])
    np.testing.assert_array_equal(a.read_i()[2][0],b.read_i()[2][0])
    assert 'direct' in t['polarization_strategy']
    with fits.open(p,mode='update') as h: h[1].header['NBITS']=2
    with pytest.raises(ValueError,match='Supported'): PSRFITS(p)
