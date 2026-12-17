"""Regression checks for the already dedispersed, masked data in FRB Lab."""
import json
from pathlib import Path
import shutil
import subprocess
import warnings

import numpy as np
import pytest

from frb_simulator import ComponentConfig, SignalConfig, SamplingWarning, simulate

WEB = Path(__file__).resolve().parents[1] / "web"
RECORDS = json.loads((WEB / "observed.js").read_text(encoding="utf-8").split(
    "globalThis.FRBObserved = ", 1)[1].strip().removesuffix(";"))
EXPECTED = {
    "CH": (64, 95, 5700),
    "FRB20190124C": (64, 38, 2242),
    "FRB20181119B": (64, 171, 8721),
    "obs7": (56, 109, 6104),
    "B3": (64, 65, 4160),
    "FRB20190111A": (64, 38, 2242),
    "FRB20190116C": (64, 38, 2280),
    "FRB20190117A": (64, 38, 2242),
    "FRB20181028A": (64, 114, 5472),
    "FRB20190122C": (64, 95, 5225),
    "FRB20190202A": (64, 38, 1976),
    "FRB20190228A": (64, 190, 11400),
    "FRB20190303B": (64, 38, 2280),
    "FRB20190423A": (64, 57, 2736),
    "FRB20190425A": (64, 19, 988),
    "obs64": (56, 171, 8892),
    "obs84": (56, 63, 3276),
    "obs94": (56, 79, 4187),
    "B2": (64, 113, 7232),
    "B4": (64, 137, 8631),
    "B9": (64, 65, 4160),
    "S30": (15, 109, 1635),
    "S43": (15, 241, 3615),
}


def reference(record, kind):
    t, f = np.array(record["t"]), np.array(record["f"])
    dt, df = np.diff(t).mean(), np.diff(f).mean()
    parts = tuple(ComponentConfig(time_offset_ms=tc, width_ms=w, relative_amplitude=a,
                                  center_freq_mhz=fc, spectral_fwhm_mhz=b)
                  for tc, fc, w, b, a in record[kind])
    # Coordinates already include the observation team's dedispersion.
    signal = SignalConfig(dm_pc_cm3=0, intrinsic_fwhm_ms=parts[0].width_ms,
                          reference_toa_ms=0, reference_frequency_mhz=1500,
                          spectral_center_mhz=None, spectral_fwhm_mhz=None,
                          time_start_ms=t[0]-dt/2, time_stop_ms=t[-1]+dt/2,
                          frequency_min_mhz=f[0]-df/2, frequency_max_mhz=f[-1]+df/2,
                          time_resolution_ms=dt, channel_count=len(f),
                          components=parts, random_seed=0, amplitude=1)
    with warnings.catch_warnings():
        # These fixed observed grids can undersample a fitted component.
        warnings.simplefilter("ignore", SamplingWarning)
        result = simulate(signal)
    np.testing.assert_allclose(result.time_ms, t, atol=1e-11, rtol=0)
    np.testing.assert_allclose(result.frequency_mhz, f, atol=1e-10, rtol=0)
    return result.intensity


@pytest.mark.parametrize("key", EXPECTED)
def test_record_and_fits(key):
    q = RECORDS[key]
    nf, nt, count = EXPECTED[key]
    a = np.asarray(q["I"], dtype=float).reshape(nf, nt)
    assert len(q["t"]) == nt and len(q["f"]) == nf
    assert np.isfinite(a).sum() == count
    assert np.nanmax(a) == 1
    assert q["t"][np.nanargmax(np.nanmean(a, axis=0))] == 0
    assert len(q["single"]) == 1 and len(q["multi"]) > 1
    rmse = [np.sqrt(np.nanmean((a-reference(q, k))**2)) for k in ["multi", "single"]]
    assert 0 < rmse[0] < rmse[1]


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js comparison")
@pytest.mark.parametrize("key", EXPECTED)
@pytest.mark.parametrize("kind", ["single", "multi"])
def test_comparison_uses_generator_and_valid_pixels(key, kind):
    # Reconstruct the complete arrays sent to the plots including row order.
    code = """
    require('./physics.js'); require('./observed.js'); require('./observations.js');
    const z=Observations.compare(FRBObserved[process.argv[1]],process.argv[2]==='single');
    console.log(JSON.stringify([z.n,z.r,z.rms]));
    for(const g of [z.observed,z.model,z.residual]) {
      for(const array of [g.image,g.trace])process.stdout.write(Buffer.from(array.buffer));
    }
    """
    raw = subprocess.check_output(["node", "-e", code, key, kind], cwd=WEB)
    header, body = raw.split(b"\n", 1)
    nf, nt, count = EXPECTED[key]
    observed = np.asarray(RECORDS[key]["I"], float).reshape(nf, nt)
    model = reference(RECORDS[key], kind)
    good = np.isfinite(observed)
    model[~good] = np.nan
    residual = observed-model
    np.testing.assert_allclose(json.loads(header), [
        count, np.corrcoef(observed[good], model[good])[0, 1],
        np.sqrt(np.nanmean(residual**2))], atol=2e-11, rtol=0)
    arrays = np.frombuffer(body, dtype=np.float64).reshape(3, nf+1, nt)
    for actual, expected in zip(arrays, [observed, model, residual]):
        np.testing.assert_allclose(actual[:-1], expected[::-1], equal_nan=True, atol=2e-11, rtol=0)
        np.testing.assert_allclose(actual[-1], np.nanmean(expected, axis=0), atol=2e-11, rtol=0)

def test_no_stale_record_keys():
    assert RECORDS.keys() == EXPECTED.keys()
    if shutil.which("node"):
        keys = subprocess.check_output(
            ["node", "-e", "require('./records.js'); console.log(JSON.stringify(Object.keys(FRBRecords)))"],
            cwd=WEB)
        assert set(json.loads(keys)) == set(EXPECTED)

@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js comparison")
def test_library_search_includes_event_source_and_instrument():
    code = """
    require('./records.js'); require('./observations.js');
    const find = (query, instrument) => Observations.matchingIds(FRBRecords, query, instrument);
    const check = require('node:assert/strict');
    check.deepEqual(find(''), Object.keys(FRBRecords));
    check.deepEqual(find('FRB 20180916B'), find('20181222a'));
    check.deepEqual(find('FRB20180814A'), ['FRB20181028A']);
    check.deepEqual(find('FRB 20121102A B30'), ['S30']);
    check.deepEqual(find('20121102a', 'Green Bank').sort(), ['S30','S43']);
    check.deepEqual(find('20121102A', 'ATA'), []);
    check.deepEqual(find('双峰', 'ATA'), ['obs94']);
    check.deepEqual(find('GBT'), find('', 'Green Bank'));
    check.equal(find('ＦＲＢ ２０２４０１１４Ａ').length, 4);
    """
    subprocess.run(["node", "-e", code], cwd=WEB, check=True)
