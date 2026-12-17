"""Unit-area exponential scattering and intrinsic linear drift, in ms/MHz.

Uses the same ex-Gaussian convolution identity as the existing DRAFTS model,
but retains the incident Gaussian's area instead of renormalizing the peak.
The analytic infinite-support convolution is evaluated, then cropped to the
requested window. No FFT wrap, finite-kernel renormalization, or tau floor.
"""

import numpy as np
from scipy.special import erfc, erfcx, ndtr

from profiles import FWHM_TO_SIGMA, gaussian


def scattering_times_ms(frequency_mhz, scattering_ms, reference_frequency_mhz, index=4.0):
    """tau(nu)=tau_ref*(nu/nu_ref)^(-index), independent of DM."""
    if scattering_ms < 0 or reference_frequency_mhz <= 0:
        raise ValueError("Nonnegative scattering time and positive reference required")
    return scattering_ms * (np.asarray(frequency_mhz) / reference_frequency_mhz) ** (-index)


def drift_delays_ms(frequency_mhz, reference_frequency_mhz, drift_rate=0.0):
    """Intrinsic delay: (nu-nu_ref)/(dnu/dt); rate=0 explicitly means no drift."""
    freq = np.asarray(frequency_mhz, dtype=float)
    if drift_rate == 0:
        return np.zeros_like(freq)
    return (freq - reference_frequency_mhz) / drift_rate


def scattered_gaussian(relative_time_ms, width_ms, tau_ms):
    """(Peak-one incident Gaussian) * (unit-area causal exponential).

    u and tau broadcast. For tau>0, p=sqrt(2pi)*sigma/(2tau) *
    exp(sigma^2/(2tau^2)-u/tau) * erfc((sigma/tau-u/sigma)/sqrt(2)).
    erfcx is used on z>=0, where it is safe; on z<0 the ordinary expression
    has a nonpositive exponent. tau=0 reuses the EXACT Stage 1 Gaussian.
    """
    u, tau = np.broadcast_arrays(np.asarray(relative_time_ms, dtype=float),
                                 np.asarray(tau_ms, dtype=float))
    if width_ms <= 0 or np.any(tau < 0):
        raise ValueError("Positive width and nonnegative scattering time required")
    result = np.empty_like(u)
    zero = tau == 0
    result[zero] = gaussian(u[zero], 0.0, width_ms)
    active = ~zero
    if np.any(active):
        sigma = width_ms / FWHM_TO_SIGMA
        y = u[active] / sigma
        ratio = sigma / tau[active]
        z = (ratio - y) / np.sqrt(2.0)
        scale = np.sqrt(2.0 * np.pi) * sigma / (2.0 * tau[active])
        out = np.empty_like(y)
        positive = z >= 0
        out[positive] = scale[positive] * np.exp(-0.5 * y[positive]**2) * erfcx(z[positive])
        out[~positive] = scale[~positive] * np.exp(
            0.5 * ratio[~positive]**2 - u[active][~positive] / tau[active][~positive]
        ) * erfc(z[~positive])
        result[active] = out
    return result


def pulse_cdf(relative_time_ms, width_ms, tau_ms):
    """CDF of the unit-area pulse, for explicit finite-window loss accounting.

    Ex-Gaussian CDF = Phi(u/sigma) - tau*p(u)/(sqrt(2pi)*sigma).
    Clipping only removes CDF floating-point roundoff; intensity is never clipped.
    """
    u, tau = np.broadcast_arrays(np.asarray(relative_time_ms, dtype=float),
                                 np.asarray(tau_ms, dtype=float))
    sigma = width_ms / FWHM_TO_SIGMA
    cdf = ndtr(u / sigma) - tau * scattered_gaussian(u, width_ms, tau) / (np.sqrt(2*np.pi)*sigma)
    return np.clip(cdf, 0.0, 1.0)
