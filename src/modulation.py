"""Optional, single-scale spectral modulation for synthetic Stokes I.

This stationary model is a qualitative illustration of spectral scintillation.
It does not propagate a wave through a physical scattering screen, impose a
relation to pulse broadening, integrate the gain within a channel, or model
temporal evolution. It is separate from the eight injection benchmarks.
"""

import math
from numbers import Integral, Real

import numpy as np


def _uniforms(seed):
    """Weyl counter with the MurmurHash3 fmix32 finalizer, as in modulation.js."""
    mask = 0xFFFFFFFF
    state = seed
    while True:
        state = (state + 0x9E3779B9) & mask
        z = state
        z = ((z ^ (z >> 16)) * 0x85EBCA6B) & mask
        z = ((z ^ (z >> 13)) * 0xC2B2AE35) & mask
        z ^= z >> 16
        yield (z + 0.5) / 4294967296.0  # Open interval, safe for log.


def scintillation_gain(nchan, df_mhz, bandwidth_mhz, depth, seed):
    """Return a reproducible dimensionless intensity gain per frequency channel.

    df_mhz is the positive spacing between channel centers. bandwidth_mhz is
    the e-folding scale of the intensity covariance, not a half-power width.
    The underlying stationary complex Gaussian field is an AR(1) process with
    unit mean intensity and correlation exp(-df_mhz / (2 * bandwidth_mhz)).
    For G = 1 - depth + depth * |E|^2, E[G] = 1 and
    Cov(G_i, G_j) = depth^2 exp(-|i-j| df_mhz / bandwidth_mhz).

    Use 0 <= depth <= 1 and an unsigned 32-bit integer seed. The mean over
    one finite band can differ from unity. Apply G[:, None] to a noiseless
    (frequency, time) signal, before adding receiver noise. For narrow
    features resolve their frequency structure before channel averaging.
    """
    if isinstance(nchan, bool) or not isinstance(nchan, Integral) or nchan < 1:
        raise ValueError("nchan must be a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, Integral) or not 0 <= seed <= 0xFFFFFFFF:
        raise ValueError("seed must be an unsigned 32-bit integer")
    for value in (df_mhz, bandwidth_mhz, depth):
        if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
            raise ValueError("Channel spacing, bandwidth and depth must be finite numbers")
    if df_mhz <= 0 or bandwidth_mhz <= 0 or not 0 <= depth <= 1:
        raise ValueError("Use positive spacing and bandwidth in MHz and depth in [0, 1]")
    if depth == 0:
        return np.ones(nchan)

    step = float(df_mhz) / float(bandwidth_mhz)
    correlation = math.exp(-0.5 * step)
    innovation = math.sqrt(-math.expm1(-step))
    uniform = _uniforms(int(seed))
    gain = np.empty(nchan)
    real = imag = 0.0
    for k in range(nchan):
        # Draw the initial value from the stationary distribution. The two
        # independent Gaussian coordinates each have variance 1/2.
        radius = math.sqrt(-math.log(next(uniform))) * (innovation if k else 1.0)
        phase = math.tau * next(uniform)
        real = correlation * real + radius * math.cos(phase)
        imag = correlation * imag + radius * math.sin(phase)
        gain[k] = 1.0 - depth + depth * (real * real + imag * imag)
    return gain
