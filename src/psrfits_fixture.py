"""Tiny synthetic PSRFITS fixtures and lossless row extraction for validation.

Synthetic data are explicitly labelled, never presented as observations.
Real extracts retain all channels/products and all columns; only SUBINT rows
are selected. STT/OFFS_SUB are untouched, so no timing rebasing is hidden.
"""
from pathlib import Path
import numpy as np
from astropy.io import fits


def synthetic(path,*,start_s=0.,nrow=2,nchan=16,nsblk=128,descending=False,
              pol_type='AABBCRCI',seed=31,scale=0.25,offs=-4.,gap_s=0.):
    npol={'AABBCRCI':4,'AABB':2,'I':1}[pol_type]
    rng=np.random.default_rng(seed)
    codes=np.clip(np.floor(rng.normal(90,7,(nrow,nsblk,npol,nchan))+.5),0,255).astype('uint8')
    freq=(1000+(np.arange(nchan)+.5)*500/nchan).astype('float32')
    if descending: freq=freq[::-1]
    dt=.0005; duration=nsblk*dt
    columns=[fits.Column(name='TSUBINT',format='D',array=np.full(nrow,duration)),
        fits.Column(name='OFFS_SUB',format='D',array=(np.arange(nrow)+.5)*duration+np.arange(nrow)*gap_s),
        fits.Column(name='DAT_FREQ',format=f'{nchan}E',array=np.tile(freq,(nrow,1))),
        fits.Column(name='DAT_WTS',format=f'{nchan}E',array=np.ones((nrow,nchan))),
        fits.Column(name='DAT_SCL',format=f'{npol*nchan}E',array=np.full((nrow,npol*nchan),scale)),
        fits.Column(name='DAT_OFFS',format=f'{npol*nchan}E',array=np.full((nrow,npol*nchan),offs)),
        fits.Column(name='DATA',format=f'{nsblk*npol*nchan}B',dim=f'(1,{nchan},{npol},{nsblk})',
                    unit='arb',array=codes[...,None])]
    sub=fits.BinTableHDU.from_columns(columns,name='SUBINT')
    for k,v in dict(TBIN=dt,NSBLK=nsblk,NCHAN=nchan,NPOL=npol,NBITS=8,POL_TYPE=pol_type,
                    CHAN_BW=float(freq[1]-freq[0]),NSUBOFFS=0).items(): sub.header[k]=v
    primary=fits.PrimaryHDU()
    for k,v in dict(OBS_MODE='SEARCH',TELESCOP='SYNTHETIC',STT_IMJD=60000,
                    STT_SMJD=int(start_s),STT_OFFS=start_s-int(start_s),TIMESYS='UTC').items():
        primary.header[k]=v
    for hd in [primary,sub]: hd.add_checksum(when='Validation fixture deterministic')
    fits.HDUList([primary,sub]).writeto(path,checksum=False)
    return Path(path)


def extract_rows(source,destination,start,stop):
    destination=Path(destination)
    if destination.exists() or destination.resolve()==Path(source).resolve():
        raise ValueError('Extraction needs a new output path')
    with fits.open(source,memmap=True) as original:
        h=fits.HDUList([x.copy() if x.name!='SUBINT' else
            fits.BinTableHDU(data=x.data[start:stop].copy(),header=x.header.copy(),name='SUBINT')
            for x in original])
        h[0].header.add_history(f'Validation extract: SUBINT rows [{start}:{stop}); all channels retained')
        for hd in h: hd.add_checksum(when='Validation excerpt deterministic')
        h.writeto(destination,checksum=False)
