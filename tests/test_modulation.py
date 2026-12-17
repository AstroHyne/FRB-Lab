"""Deterministic, statistical and browser parity checks for spectral modulation."""

import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

from modulation import scintillation_gain


def test_reproducible_gain_on_finite_band():
    gain = scintillation_gain(4, 0.5, 2, 1, 0)
    np.testing.assert_allclose(gain, [0.5561759456586649, 1.7941494614358042,
                                     0.6138819653952637, 0.26829441393184167],
                               rtol=1e-13)
    extended = scintillation_gain(32, 0.5, 2, 1, 0)
    np.testing.assert_array_equal(gain, extended[:4])
    assert not np.isclose(gain.mean(), 1)
    assert not np.array_equal(gain, scintillation_gain(4, 0.5, 2, 1, 1))
    np.testing.assert_allclose(scintillation_gain(4, 0.5, 2, 0.3, 0), 0.7 + 0.3 * gain)


def test_gain_applies_along_frequency_only():
    signal = np.arange(96, dtype=float).reshape(16, 6)
    off = scintillation_gain(16, 1, 8, 0, 123)
    np.testing.assert_array_equal(signal * off[:, None], signal)
    gain = scintillation_gain(16, 1, 8, 0.6, 123)
    assert np.all(gain >= 0.4)
    np.testing.assert_array_equal(gain[:, None] * np.zeros_like(signal), 0)
    modulated = gain[:, None] * signal
    np.testing.assert_allclose(modulated[:, 1] / signal[:, 1], modulated[:, 5] / signal[:, 5])


def test_intensity_covariance_bandwidth_is_an_e_folding_scale():
    depth = 0.8
    gains = scintillation_gain(131072, 0.5, 2.0, depth, 2026)
    residual = gains - 1
    assert abs(gains.mean() - 1) < 0.03
    assert abs(gains.var() - depth**2) < 0.04
    for lag in (1, 4, 8, 16):
        measured = np.mean(residual[lag:] * residual[:-lag])
        expected = depth**2 * np.exp(-lag * 0.5 / 2.0)
        assert abs(measured - expected) < 0.04


@pytest.mark.parametrize("index,value", [
    (0, 0), (0, 2.2), (1, -1), (1, np.nan), (2, 0), (2, np.inf),
    (3, -0.1), (3, 1.1), (4, -1), (4, 2**32), (4, True),
])
def test_rejects_invalid_arguments(index, value):
    args = [5, 0.1, 2, 0.5, 123]
    args[index] = value
    with pytest.raises(ValueError):
        scintillation_gain(*args)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js needed to check web parity")
def test_javascript_matches_python():
    root = Path(__file__).resolve().parents[1]
    cases = [[1, 0.5, 1, 0, 0], [192, 500 / 192, 22, 1, 2026],
             [4096, 0.1220703125, 10, 0.7, 2**32 - 1], [64, 40, 0.01, 0.2, 0]]
    code = """
        require('./web/modulation.js');
        const cases = JSON.parse(process.argv[1]);
        console.log(JSON.stringify(cases.map(args => Array.from(FRBModulation(...args)))));
    """
    output = subprocess.check_output(["node", "-e", code, json.dumps(cases)], cwd=root, text=True)
    results = json.loads(output)
    assert len(results) == len(cases)
    for args, js_gain in zip(cases, results):
        np.testing.assert_allclose(scintillation_gain(*args), js_gain, atol=2e-13, rtol=2e-13)
