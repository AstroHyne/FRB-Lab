"""Reproducible linear-domain, row-streamed PSRFITS injection.

Uses Stage 4's channel/time integrator and all Stage 1--3 physics unchanged.
Ideal S/N assumes independent pixels with row/channel MAD noise estimates;
it is neither a search statistic nor a completeness claim. Overlapping events
are added before one ADC operation. Their individual actual contributions use
ordered quantized marginal increments, which sum to the joint written delta.
"""
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import shutil
import warnings
import numpy as np
from astropy.io import fits
from frb_simulator import SignalConfig, resolved_components, SamplingWarning
from instrument import InstrumentConfig, sample_signal
from psrfits import PSRFITS


@dataclass(frozen=True)
class InjectionEvent:
    signal: SignalConfig
    amplitude_mode: str = 'fixed_amplitude'
    amplitude: float | None = 1.0
    target_snr: float | None = None

    def __post_init__(self):
        if self.amplitude_mode == 'fixed_amplitude':
            if self.amplitude is None or not np.isfinite(self.amplitude) or self.amplitude<0 or self.target_snr is not None:
                raise ValueError('fixed_amplitude needs nonnegative amplitude only')
        elif self.amplitude_mode == 'fixed_ideal_snr':
            if self.amplitude is not None or self.target_snr is None or not np.isfinite(self.target_snr) or self.target_snr<=0:
                raise ValueError('fixed_ideal_snr needs positive target_snr only')
        else:
            raise ValueError('Unknown amplitude mode')


def row_template(reader,row,origin,signal,quadrature=8):
    """Rectangular bins centred on real DAT_FREQ; retain original channel order."""
    edges=reader.row_edges_ms(row,origin)
    frequency=reader.frequency_mhz
    inst=InstrumentConfig(reader.dt_ms,edges[0],reader.nsblk*reader.dt_ms,
        float(frequency.min()-reader.channel_width_mhz/2),
        float(frequency.max()+reader.channel_width_mhz/2),reader.nchan,quadrature)
    with warnings.catch_warnings():
        # Row boundaries truncate each row by construction; total loss is in truth.
        warnings.filterwarnings("ignore", message="Observation window truncates.*", category=SamplingWarning)
        _,_,parts,meta=sample_signal(signal,inst)
    if reader.descending:
        parts=parts[:,::-1,:]
    # Flagged channels retain background without an artificial injected signal.
    parts=parts*(reader.weights[row]>0)[None,:,None]
    return parts,meta


def noise_std(reader,row,hdul):
    intensity=reader.stokes_i(reader.decode_row(row,hdul)[1])
    sigma=1.482602218505602*np.median(abs(intensity-np.median(intensity,axis=0)),axis=0)
    # No fabricated noise floor: zero-MAD channels cannot constrain ideal S/N.
    return np.where((reader.weights[row]>0)&(sigma>0),sigma,np.inf)


def encode_addition(reader,row,codes,decoded,signal,affected_signal=None):
    """One nearest-code (half-up) quantization, using original row gains/offsets."""
    target=decoded.copy()
    n=1 if reader.npol==1 else 2
    target[:,:n,:]+=signal.T[:,None,:]/n
    real_code=(target-reader.offset[row][None,:,:])/reader.scale[row][None,:,:]
    clip=(real_code<0)|(real_code>255)
    updated=np.clip(np.floor(real_code+.5),0,255).astype(np.uint8)
    # Retain all non-injected products byte-exactly, including cross terms.
    updated[:,n:,:]=codes[:,n:,:]
    reconstructed=updated.astype(float)*reader.scale[row][None,:,:]+reader.offset[row][None,:,:]
    actual=(reader.stokes_i(reconstructed)-reader.stokes_i(decoded)).T
    affected=(signal if affected_signal is None else affected_signal).T>0
    clipping=float(np.count_nonzero(clip[:,:n,:]&affected[:,None,:]))
    return updated,actual,clipping,int(np.count_nonzero(affected)*n)


def sha256(path):
    digest=hashlib.sha256()
    with open(path,'rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


def inject(input_files,output_files,events,truth_path,*,time_convention,
           time_system='utc',quadrature=8):
    """Explicitly ordered compatible files; gaps preserved, no fabricated samples.

    TOA is milliseconds from the first file's primary STT epoch (NOT first
    selected row). UTC epoch is serialized with split MJD jd1/jd2 precision.
    Streaming is one SUBINT row at a time, including copies of complete files.
    """
    inputs=[Path(p).resolve() for p in input_files]
    outputs=[Path(p).resolve() for p in output_files]
    truth_path=Path(truth_path).resolve()
    if len(inputs)!=len(outputs) or not inputs or len(set(outputs))!=len(outputs):
        raise ValueError('One unique output per input required')
    if any(p in inputs or p.exists() for p in outputs) or truth_path.exists() or truth_path in inputs+outputs:
        raise ValueError('Outputs/truth must be new paths, never original inputs')
    events=list(events)
    if not events or len({e.signal.event_id for e in events})!=len(events):
        raise ValueError('At least one event; unique event_id required')
    readers=[PSRFITS(p,time_convention,time_system) for p in inputs]
    first=readers[0]; origin=first.start_time
    previous_end=None
    gaps=[]
    for r in readers:
        if (r.nchan!=first.nchan or r.npol!=first.npol or r.pol_type!=first.pol_type
                or r.dt_ms!=first.dt_ms or r.channel_width_mhz!=first.channel_width_mhz
                or r.data_unit!=first.data_unit or not np.array_equal(r.frequency_mhz,first.frequency_mhz)):
            raise ValueError('Cross-file timing, frequency, units or encoding incompatible')
        start=r.row_edges_ms(0,origin)[0]; end=r.row_edges_ms(r.nrow-1,origin)[-1]
        if previous_end is not None:
            if start<previous_end-1e-6:
                raise ValueError('Input files overlap or are not chronologically ordered')
            if start>previous_end+1e-6:
                gaps.append([previous_end,float(start)])
        for j in range(1,r.nrow):
            a=r.row_edges_ms(j-1,origin)[-1]; b=r.row_edges_ms(j,origin)[0]
            if b>a+1e-6: gaps.append([float(a),float(b)])
        previous_end=end
    # First pass: per-row robust background noise, unit template norm and coverage.
    sigmas=[]; norms=np.zeros(len(events)); areas=np.zeros(len(events)); full=np.zeros(len(events))
    for r in readers:
        per_file=[]
        with fits.open(r.path,memmap=True) as h:
            for row in range(r.nrow):
                sigma=noise_std(r,row,h); per_file.append(sigma)
                for k,e in enumerate(events):
                    parts,meta=row_template(r,row,origin,e.signal,quadrature)
                    template=parts.sum(axis=0)
                    norms[k]+=np.sum((template/sigma[:,None])**2)
                    areas[k]+=template.sum()*r.dt_ms*r.channel_width_mhz
                    if full[k]==0: full[k]=meta['unit_amplitude_band_area']
        sigmas.append(per_file)
    amps=[]
    for k,e in enumerate(events):
        if e.amplitude_mode=='fixed_ideal_snr' and norms[k]<=0:
            raise ValueError('No valid signal coverage for fixed_ideal_snr')
        amps.append(e.target_snr/np.sqrt(norms[k]) if e.amplitude_mode=='fixed_ideal_snr' else e.amplitude)
    stats=[dict(intended_sum=0.,actual_sum=0.,actual_norm2=0.,projection=0.,
                residual2=0.,max_error=0.,clipped=0.,affected=0.,coverage=[]) for e in events]
    joint=dict(intended_sum=0.,actual_sum=0.,residual2=0.,max_error=0.,clipped=0.,affected=0.)
    fingerprints=[sha256(p) for p in inputs]
    for f,(r,out) in enumerate(zip(readers,outputs)):
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(r.path,out)
        with fits.open(r.path,memmap=True) as original, fits.open(out,mode='update',memmap=True) as dest:
            for row in range(r.nrow):
                codes,decoded=r.decode_row(row,original)
                signals=[row_template(r,row,origin,e.signal,quadrature)[0].sum(axis=0)*a
                         for e,a in zip(events,amps)]
                total=np.sum(signals,axis=0)
                new,delta,clipped,affected=encode_addition(r,row,codes,decoded,total)
                dest['SUBINT'].data['DATA'][row]=new.reshape(r.data_shape)
                error=delta-total
                joint['intended_sum']+=float(total.sum()); joint['actual_sum']+=float(delta.sum())
                joint['residual2']+=float(np.sum(error**2)); joint['max_error']=max(joint['max_error'],float(abs(error).max()))
                joint['clipped']+=clipped; joint['affected']+=affected
                cumulative=np.zeros_like(total); previous_actual=np.zeros_like(total)
                for k,signal in enumerate(signals):
                    # Counterfactual intermediate ADCs are NOT written to the file.
                    # Marginal deltas telescope to the single final ADC operation.
                    cumulative+=signal
                    _,cumulative_actual,c,a=encode_addition(r,row,codes,decoded,cumulative,signal)
                    actual=cumulative_actual-previous_actual
                    previous_actual=cumulative_actual
                    st=stats[k]; sigma=sigmas[f][row][:,None]; err=actual-signal
                    st['intended_sum']+=float(signal.sum()); st['actual_sum']+=float(actual.sum())
                    st['actual_norm2']+=float(np.sum((actual/sigma)**2))
                    st['projection']+=float(np.sum(actual*signal/sigma**2))
                    st['residual2']+=float(np.sum(err**2)); st['max_error']=max(st['max_error'],float(abs(err).max()))
                    st['clipped']+=c; st['affected']+=a
                    if signal.sum()>0:
                        st['coverage'].append(dict(input_file=str(r.path),output_file=str(out),row=row,
                            time_start_ms=float(r.row_edges_ms(row,origin)[0]),time_stop_ms=float(r.row_edges_ms(row,origin)[-1]),
                            intended_integral=float(signal.sum()*r.dt_ms*r.channel_width_mhz),
                            actual_integral=float(actual.sum()*r.dt_ms*r.channel_width_mhz)))
            # Context-manager close flushes DATA and updates existing FITS checksums.
            # Checksum comments may contain write timestamps; science data are deterministic.
    truth=dict(schema='frb-injection-1',input_files=list(map(str,inputs)),output_files=list(map(str,outputs)),
        input_sha256=fingerprints,time_system=time_system,time_convention=time_convention,
        file_metadata=[dict(input_file=str(r.path),nsblk=r.nsblk,nchan=r.nchan,npol=r.npol,nbits=r.nbits,
            pol_type=r.pol_type,tbin_seconds=r.dt_ms/1000,original_data_shape=list(r.data_shape),
            channel_width_mhz=r.channel_width_mhz,frequency_order='descending' if r.descending else 'ascending',
            stt_imjd=r.primary_header['STT_IMJD'],stt_smjd=r.primary_header['STT_SMJD'],stt_offs=r.primary_header['STT_OFFS'],
            nsuboffs=r.subint_header.get('NSUBOFFS',0),offs_sub_present=r.has_offs_sub,
            scale_range=[float(r.scale.min()),float(r.scale.max())],offset_range=[float(r.offset.min()),float(r.offset.max())],
            dat_wts_range=[float(r.weights.min()),float(r.weights.max())]) for r in readers],
        toa_definition='ms from first input primary STT epoch; reference frequency specified per event',
        origin_utc=origin.isot,origin_jd1=float(origin.jd1),origin_jd2=float(origin.jd2),
        timing_note='OFFS_SUB centres used directly; NSUBOFFS not added when OFFS_SUB present',gaps_ms=gaps,
        weight_policy='DAT_WTS>0 valid; zero-weight channels unchanged; fractional positive weights are not gains',
        ideal_snr_definition='sqrt(sum((signal/sigma_row_channel)^2)) over valid observed bins; independent-noise approximation',
        noise_definition='1.4826022185 * temporal MAD of decoded Stokes I per row/channel; zero-MAD/zero-weight channels excluded from S/N; includes real RFI; not detector S/N',
        excluded_noise_channel_rows=sum(int(np.count_nonzero(~np.isfinite(s))) for f in sigmas for s in f),
        actual_attribution='ordered marginal Q(B+sum(S[:k+1])) - Q(B+sum(S[:k])); telescopes to actual written delta; order-dependent for overlaps',
        event_attribution_order=[e.signal.event_id for e in events],
        quantization_information=dict(bits=8,rounding='nearest half-up',range=[0,255],
            decode='code*DAT_SCL+DAT_OFFS',data_unit=first.data_unit,physical_flux_calibration_verified=False),
        polarization_strategy=first.pol_strategy,frequency_quadrature=quadrature,events=[])
    for k,(e,a,st) in enumerate(zip(events,amps,stats)):
        rho=a*np.sqrt(norms[k]); projection=st['projection']/rho if rho>0 else 0.
        truth['events'].append(dict(event_id=e.signal.event_id,input_files=truth['input_files'],output_files=truth['output_files'],
            physical_parameters=asdict(e.signal),component_count=len(resolved_components(e.signal)),
            component_parameters=[{**asdict(c),'component_id':c.component_id or f'c{i+1:02d}'} for i,c in enumerate(resolved_components(e.signal))],
            dm_pc_cm3=e.signal.dm_pc_cm3,intrinsic_width_ms=e.signal.intrinsic_fwhm_ms,
            reference_toa_ms=e.signal.reference_toa_ms,reference_frequency_mhz=e.signal.reference_frequency_mhz,
            random_seed=e.signal.random_seed,amplitude_mode=e.amplitude_mode,requested_amplitude=e.amplitude,target_snr=e.target_snr,
            applied_amplitude=float(a),achieved_amplitude=float(a*projection/rho) if rho>0 else 0.,
            intended_signal_strength=dict(ideal_snr=float(rho),sum_linear_pixels=st['intended_sum']),
            actual_written_signal_strength=dict(whitened_norm=float(np.sqrt(st['actual_norm2'])),
                template_projection_snr=float(projection),sum_linear_pixels=st['actual_sum']),
            relative_integrated_bias=float(st['actual_sum']/st['intended_sum']-1) if st['intended_sum'] else 0.,
            residual_l2=float(np.sqrt(st['residual2'])),max_absolute_error=st['max_error'],
            clipping_fraction=st['clipped']/st['affected'] if st['affected'] else 0.,
            raw_coverage_fraction=float(areas[k]/full[k]),
            valid_coverage_fraction=float(np.clip(areas[k]/full[k],0.,1.)),
            coverage_note='raw fraction retained; valid fraction bounded to [0,1] against time-axis roundoff',file_coverage=st['coverage'],
            polarization_strategy=first.pol_strategy,quantization_information=truth['quantization_information']))
    truth['joint_written_signal']={**joint,'residual_l2':float(np.sqrt(joint['residual2'])),
        'clipping_fraction':joint['clipped']/joint['affected'] if joint['affected'] else 0.,
        'relative_integrated_bias':joint['actual_sum']/joint['intended_sum']-1 if joint['intended_sum'] else 0.}
    truth_path.parent.mkdir(parents=True,exist_ok=True)
    truth_path.write_text(json.dumps(truth,indent=2,allow_nan=False)+'\n')
    return truth


def inject_config(config_path):
    """CLI YAML: input_files/output_files/truth_path + events and explicit UTC timing.

    Each event references a Stage 1--4 source_config and optional signal_updates;
    relative paths resolve from this YAML's directory. No files are discovered,
    downloaded or sorted implicitly. For example:
      events: [{source_config: full.yaml, signal_updates: {event_id: e1},
                amplitude_mode: fixed_ideal_snr, amplitude: null, target_snr: 20}]
    """
    import yaml
    from dataclasses import replace
    from frb_simulator import load_config, ComponentConfig
    path=Path(config_path).resolve(); c=yaml.safe_load(path.read_text())
    resolve=lambda p: (path.parent/Path(p)).resolve()
    events=[]
    for settings in c['events']:
        signal,_=load_config(resolve(settings['source_config']))
        updates=dict(settings.get('signal_updates',{}))
        if 'components' in updates:
            updates['components']=tuple(ComponentConfig(**v) for v in updates['components'])
        signal=replace(signal,**updates)
        mode=settings.get('amplitude_mode','fixed_amplitude')
        amplitude=settings.get('amplitude',signal.amplitude if mode=='fixed_amplitude' else None)
        events.append(InjectionEvent(signal,mode,amplitude,settings.get('target_snr')))
    return inject([resolve(p) for p in c['input_files']],[resolve(p) for p in c['output_files']],
        events,resolve(c['truth_path']),time_convention=c['time_convention'],
        time_system=c['time_system'],quadrature=c.get('frequency_quadrature',8))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    args=parser.parse_args(); inject_config(args.config)
