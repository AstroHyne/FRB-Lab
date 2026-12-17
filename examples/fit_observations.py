"""Fit the reduced observations embedded in FRB Lab. No network access.

Run with --write to update the displayed comparison models, or supply
--inputs DIR containing reduced <record key>.npz to rebuild the data.
Each NPZ contains time t (ms), frequency f (MHz), dedispersion dm and I[f,t].
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import least_squares

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from profiles import gaussian

OUTPUT = Path(__file__).resolve().parents[1] / "web" / "observed.js"
PREFIX = "globalThis.FRBObserved = "
# Visual starting points: center ms, center MHz, FWHM ms, FWHM MHz, peak.
INITIAL = {
    "CH": [[-7, 712, 6, 65, .4], [-1.97, 707, 1.1, 48, .55],
           [.2, 697, 1.3, 56, .95], [8.1, 672, 4.6, 45, .5],
           [15, 651, 12, 74, .14]],
    "B3": [[0, 1332, .012, 9, .82], [.019, 1332, .018, 10, .53],
           [.002, 1376, .023, 14, .32]],
    # Additional CHIME/FRB Catalog 1 events. Broad or asymmetric features
    # may require several terms even when only one peak is resolved.
    "FRB20181028A": [[-5, 490, 12, 74, .42], [0, 485, 5, 65, .62],
                     [17.7, 464, 6, 66, .55], [32, 457, 13, 51, .21]],
    "FRB20181119B": [[-1, 690, 7, 190, .6], [7, 645, 15, 230, .54],
                     [23, 610, 28, 284, .21], [52, 535, 38, 155, .08]],
    "FRB20190111A": [[-.4, 678, 1.7, 155, .85], [2.9, 490, 2.6, 150, .91],
                     [7.9, 468, 1.25, 80, .23]],
    "FRB20190116C": [[0, 690, 1.25, 126, .92], [1.2, 643, 2.7, 140, .19]],
    "FRB20190117A": [[0, 506, 3.1, 72, .88], [-3.9, 524, 4.5, 28, .33]],
    "FRB20190122C": [[-.5, 581, 3.1, 210, .47], [2, 498, 7, 153, .52],
                     [9, 455, 10, 110, .35]],
    "FRB20190124C": [[-1, 675, 3.3, 156, .58], [0, 482, 2.1, 125, .71],
                     [9.2, 471, 5.8, 208, .84]],
    "FRB20190202A": [[0, 479, 1.8, 138, .86], [0, 606, 1.2, 136, .51]],
    "FRB20190228A": [[-1, 702, 5.2, 118, .69], [7, 689, 17, 125, .36]],
    "FRB20190303B": [[0, 623, 1.7, 216, .79], [1.2, 488, 3.7, 157, .74],
                     [5.4, 434, 7.7, 126, .45]],
    "FRB20190423A": [[0, 520, 2.1, 103, .92], [3.9, 419, 4.1, 51, .84]],
    "FRB20190425A": [[0, 618, 1.2, 203, .77], [0, 766, 1, 89, .57]],
    # Effelsberg, FRB 20200120E.
    "B2": [[.004, 1309, .046, 12, .68], [0, 1353, .042, 17, .54],
           [.005, 1423, .029, 85, .19]],
    "B4": [[-.055, 1398, .03, 12, .6], [0, 1397, .05, 15, .65],
           [-.005, 1350, .086, 40, .19]],
    "B9": [[0, 1304, .068, 23, .86], [0, 1413, .069, 125, .48]],
    # Allen Telescope Array, FRB 20240114A.
    "obs7": [[-1.92, 1968, .86, 141, .18], [-.896, 1972, .35, 132, .42],
             [0, 1915, .70, 183, 1], [1.28, 1858, .83, 177, .67]],
    "obs84": [[-1.153, 3003, .23, 191, .30], [0, 2942, .40, 241, 1],
              [.64, 2937, .27, 250, .57]],
    "obs64": [[-2.432, 3107, .39, 382, .045], [0, 2973, .20, 134, 1],
              [.896, 2964, .18, 114, .36], [1.536, 2929, .52, 159, .20]],
    "obs94": [[0, 3899, .40, 200, 1], [.896, 3902, .37, 209, .52]],
    # Green Bank, FRB 20121102A. Restricted sub-bands only.
    "S30": [[0, 6219, .0012, 12, .67], [.0031, 6210, .0018, 9, .56]],
    "S43": [[-.001, 4991, .0012, 9, .64], [.0001, 4977, .004, 12, .62]],
}


def reduce_to_json(file):
    with np.load(file, allow_pickle=False) as obs:
        t, f, values = (obs[key].astype(float) for key in ("t", "f", "I"))
        assert values.shape == (len(f), len(t))
        assert np.allclose(np.diff(f), f[1] - f[0]) and np.allclose(np.diff(t), t[1] - t[0])
        assert t[np.nanargmax(np.nanmean(values, axis=0))] == 0
        peak = float(np.nanmax(values))
        intensity = np.round(values.ravel() / peak, 6)
        return dict(t=t.tolist(), f=f.tolist(), dm=float(obs["dm"]), peak=peak,
                    I=[float(v) if np.isfinite(v) else None for v in intensity])


def read_data():
    return json.loads(OUTPUT.read_text(encoding="utf-8").strip().removeprefix(PREFIX).removesuffix(";"))


def predict(params, x, y):
    # Same Gaussian component as the interactive model with residual DM,
    # scatter, modulation, tilt and additive noise set to zero.
    return sum(amp * gaussian(x, t, w) * gaussian(y, f, b)
               for t, f, w, b, amp in np.asarray(params).reshape(-1, 5))


def fit(record, initial):
    t, f = np.array(record["t"]), np.array(record["f"])
    a = np.array(record["I"], dtype=float)
    valid = np.isfinite(a)
    x, y = [v.ravel()[valid] for v in np.meshgrid(t, f)]
    a = a[valid]
    lower = np.tile([t[0], f[0], t[1]-t[0], 2*(f[1]-f[0]), 0], len(initial))
    upper = np.tile([t[-1], f[-1], np.ptp(t), np.ptp(f), 2], len(initial))
    result = least_squares(lambda p: predict(p, x, y)-a, np.ravel(initial),
                           x_scale="jac", bounds=(lower, upper))
    if not result.success:
        raise RuntimeError(result.message)
    m = result.fun + a
    print(f"  {len(initial)} components, N={a.size}, r={np.corrcoef(m,a)[0,1]:.5f}, "
          f"RMSE={np.mean(result.fun**2)**.5:.6f}")
    return sorted(result.x.reshape(-1, 5).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = ({k: reduce_to_json(args.inputs / (k+".npz")) for k in INITIAL}
            if args.inputs else read_data())
    for key, record in data.items():
        print(key)
        record["single"] = fit(record, [max(INITIAL[key], key=lambda c: c[-1])])
        record["multi"] = fit(record, INITIAL[key])
        print(np.round(record["multi"], 5))
    if args.write:
        OUTPUT.write_text(PREFIX + json.dumps(data, allow_nan=False, separators=(",", ":")) + ";\n",
                          encoding="utf-8")


if __name__ == "__main__":
    main()
