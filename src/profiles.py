"""Shared Gaussian mathematics, unchanged from Stage 1."""

import numpy as np

FWHM_TO_SIGMA = 2.0 * np.sqrt(2.0 * np.log(2.0))


def gaussian(x, center, fwhm):
    """Peak-normalized continuous Gaussian; no silent width clamping."""
    if not np.isfinite(fwhm) or fwhm <= 0:
        raise ValueError("FWHM must be finite and positive")
    return np.exp(-0.5 * ((np.asarray(x) - center) / (fwhm / FWHM_TO_SIGMA)) ** 2)
