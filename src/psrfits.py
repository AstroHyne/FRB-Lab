"""Small explicit SEARCH/uint8 PSRFITS reader; no DRAFTS dependency.

Decode = DATA * DAT_SCL + DAT_OFFS. DAT_WTS is retained as a validity
mask (positive is usable), never applied to the decoded background itself.
Timing convention must be supplied: FAST file-relative STT+OFFS_SUB or
scan-relative STT+OFFS_SUB. NSUBOFFS is used only without OFFS_SUB in scan mode.
"""
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from astropy.io import fits
from astropy.time import Time, TimeDelta
from astropy.utils import iers

# Header arithmetic is offline; do not fetch IERS/leap-second updates during injection.
iers.conf.auto_download = False


@dataclass
class PSRFITS:
    path: Path
    time_convention: str = 'file'
    time_system: str = 'utc'

    def __post_init__(self):
        self.path = Path(self.path).resolve()
        with fits.open(self.path, memmap=True) as h:
            p, s, d = h[0].header, h['SUBINT'].header, h['SUBINT'].data
            self.primary_header, self.subint_header = p.copy(), s.copy()
            self.nrow, self.nsblk, self.nchan, self.npol, self.nbits = (
                int(s[k]) for k in ['NAXIS2','NSBLK','NCHAN','NPOL','NBITS'])
            self.dt_ms = float(s['TBIN'])*1000
            self.pol_type = str(s['POL_TYPE']).strip().upper()
            layouts = {'AA+BB':2, 'AABB':2, 'AABBCRCI':4, 'I':1}
            if (p.get('OBS_MODE') != 'SEARCH' or self.nbits != 8 or
                    layouts.get(self.pol_type) != self.npol or self.dt_ms <= 0):
                raise ValueError('Supported: SEARCH uint8, I/1, AABB or AA+BB/2, AABBCRCI/4')
            self.pol_strategy = ('unpolarized Stokes I: AA=I/2, BB=I/2; CR/CI unchanged'
                                 if self.npol > 1 else 'Stokes I: direct addition')
            if s.get('SIGNINT',0) != 0 or s.get('ZERO_OFF',0) != 0:
                raise ValueError('Signed or ZERO_OFF encoding is not supported')
            col = h['SUBINT'].columns['DATA']
            self.data_shape = d['DATA'][0].shape
            if (col.format[-1] != 'B' or col.bscale not in (None,1) or col.bzero not in (None,0)
                    or self.data_shape not in [(self.nsblk,self.npol,self.nchan,1),
                                              (self.nsblk,self.npol,self.nchan)]):
                raise ValueError(f'Unsupported DATA layout {self.data_shape}; explicit TDIM required')
            self.frequency_mhz = np.array(d['DAT_FREQ'][0],dtype=float).reshape(self.nchan)
            self.frequency_rows = np.array(d['DAT_FREQ'],dtype=float)
            self.channel_width_mhz = abs(float(s['CHAN_BW']))
            delta = np.diff(self.frequency_mhz)
            self.descending = bool(np.all(delta < 0))
            if (not np.all(np.isfinite(self.frequency_rows)) or np.any(self.frequency_rows <= 0)
                    or not (np.all(delta>0) or self.descending)
                    or not np.allclose(abs(delta),self.channel_width_mhz,rtol=0,atol=1e-5)
                    or not np.allclose(self.frequency_rows,self.frequency_mhz,rtol=0,atol=1e-5)):
                raise ValueError('First version requires constant uniform DAT_FREQ and CHAN_BW')
            self.scale = np.array(d['DAT_SCL'],dtype=float).reshape(self.nrow,self.npol,self.nchan)
            self.offset = np.array(d['DAT_OFFS'],dtype=float).reshape(self.nrow,self.npol,self.nchan)
            self.weights = np.array(d['DAT_WTS'],dtype=float).reshape(self.nrow,self.nchan)
            if (np.any(self.scale<=0) or not np.all(np.isfinite(self.scale))
                    or not np.all(np.isfinite(self.offset)) or not np.all(np.isfinite(self.weights))
                    or np.any(self.weights<0)):
                raise ValueError('Finite positive scales, finite offsets and nonnegative weights required')
            if self.time_convention not in {'file','scan'}:
                raise ValueError('Explicit time_convention=file or scan required')
            if p.get('TIMESYS',self.time_system).lower() != self.time_system or self.time_system != 'utc':
                raise ValueError('Only explicit UTC input timing is supported')
            self.start_time = Time(int(p['STT_IMJD']), format='mjd',scale=self.time_system) + TimeDelta(
                float(p['STT_SMJD'])+float(p['STT_OFFS']),format='sec')
            duration = self.nsblk*self.dt_ms/1000
            if 'TSUBINT' in d.names and not np.allclose(d['TSUBINT'],duration,rtol=0,atol=1e-9):
                raise ValueError('TSUBINT differs from NSBLK*TBIN')
            self.has_offs_sub = 'OFFS_SUB' in d.names
            if self.has_offs_sub:
                self.row_start_s = np.array(d['OFFS_SUB'],dtype=float)-duration/2
            else:
                base = int(s.get('NSUBOFFS',0)) if self.time_convention=='scan' else 0
                self.row_start_s = (base+np.arange(self.nrow))*duration
            if (not np.all(np.isfinite(self.row_start_s)) or
                    np.any(np.diff(self.row_start_s)<duration-1e-9)):
                raise ValueError('Overlapping, reversed or invalid subintegration times')
            self.data_unit = col.unit or 'unspecified linear file units'

    def origin_offset_ms(self, origin):
        return float((self.start_time-origin).to_value('sec'))*1000

    def row_edges_ms(self, row, origin):
        return self.origin_offset_ms(origin)+self.row_start_s[row]*1000+np.arange(self.nsblk+1)*self.dt_ms

    def decode_row(self, row, hdul=None):
        if hdul is None:
            with fits.open(self.path,memmap=True) as h:
                return self.decode_row(row,h)
        codes = np.array(hdul['SUBINT'].data['DATA'][row],copy=True).reshape(self.nsblk,self.npol,self.nchan)
        decoded = codes.astype(float)*self.scale[row][None,:,:]+self.offset[row][None,:,:]
        return codes,decoded

    def stokes_i(self, decoded):
        return decoded[:,0,:] if self.npol==1 else decoded[:,0,:]+decoded[:,1,:]

    def read_i(self, origin=None):
        origin = self.start_time if origin is None else origin
        with fits.open(self.path,memmap=True) as h:
            values = [self.stokes_i(self.decode_row(r,h)[1]).T for r in range(self.nrow)]
        centers = [self.row_edges_ms(r,origin)[:-1]+self.dt_ms/2 for r in range(self.nrow)]
        return np.concatenate(centers),self.frequency_mhz.copy(),np.concatenate(values,axis=1)
