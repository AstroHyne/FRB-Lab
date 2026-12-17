"""Reproduce the native-grid benchmarks and optionally draw all eight families."""

import argparse
import csv
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from frb_simulator import dispersion_delay_ms
from injection import family_signal, sparse_template
from instrument import InstrumentConfig, sample_signal

DT = 0.049152
TOA = 132.7104
FREQ = 1000 + np.arange(4096) * 0.1220703125
LABELS = {
    "P01": "1250 MHz, 50 MHz FWHM", "P02": "1125 MHz, 50 MHz FWHM",
    "P03": "1375 MHz, 50 MHz FWHM", "P04": "1250 MHz, 150 MHz FWHM",
    "P05": "Flat spectrum", "P06": "Scattering, 3 ms at 1250 MHz",
    "P07": "Drift, −20 MHz/ms", "P08": "Two components, 4 ms apart",
}


def display_grid(idx, unit):
    # Remove only the cold-plasma delay. Retain drift and scattering.
    t = np.linspace(-6, 24, 601)
    channels = np.arange(0, len(FREQ), 4)
    delay = dispersion_delay_ms(FREQ[channels], 500.0, 1500.0)
    view = np.array([
        np.interp(t, (idx[k] + 0.5) * DT - TOA - lag, unit[k], left=0, right=0)
        for k, lag in zip(channels, delay)
    ])
    dt, df = (t[1] - t[0]) / 2, (FREQ[4] - FREQ[0]) / 2
    return view, [t[0] - dt, t[-1] + dt, FREQ[0] - df, FREQ[channels[-1]] + df]


def compare_dense(signal, idx, unit):
    """Check the general sampler at the five native channels in the paper."""
    half = (FREQ[1] - FREQ[0]) / 2
    largest = 0.0
    for k in (0, 1024, 2048, 3072, 4095):
        grid = InstrumentConfig(DT, idx[k, 0] * DT, idx.shape[1] * DT,
                                FREQ[k] - half, FREQ[k] + half, 1, 8)
        _, _, parts, _ = sample_signal(signal, grid)
        difference = np.abs(parts.sum(axis=0)[0] - unit[k]).max()
        if not difference < 1e-10:
            raise AssertionError(f"Sampler disagreement in channel {k}")
        largest = max(largest, difference)
    return largest


def benchmark(row, double_order, plot):
    family = row["family"]
    signal = family_signal(family, toa_ms=TOA)
    idx, unit, meta = sparse_template(signal, FREQ, DT, order=8)
    dims = [unit.shape[1], idx.min(), idx.max()]
    np.testing.assert_array_equal(dims, [int(row[k]) for k in ("bins", "first", "last")])
    peak = unit.max()
    integral = meta["sampled_integral_unit_template"]
    norm = np.sqrt(np.sum(unit * unit))
    expected = [float(row[k]) for k in ("peak", "integral_ms_mhz", "l2")]
    np.testing.assert_allclose([peak, integral, norm], expected, rtol=1e-10, atol=1e-12)
    dense_error = compare_dense(signal, idx, unit)
    message = (f"{family}  {dims[0]:4d}  {peak:.6f}  {integral:10.5f}  "
               f"{norm:9.5f}  {dense_error:.3e}")
    if double_order:
        idx16, fine, _ = sparse_template(signal, FREQ, DT, order=16)
        np.testing.assert_array_equal(idx16, idx)
        del idx16
        fine_norm = np.sqrt(np.sum(fine * fine))
        fine -= unit
        maximum = abs(fine).max()
        relative = np.sqrt(np.sum(fine * fine)) / fine_norm
        if not (maximum < 1e-10 and relative < 1e-10):
            raise AssertionError(f"{family} quadrature differences exceed tolerance")
        message += f"  {maximum:.3e}  {relative:.3e}"
    print(message, flush=True)
    if plot:
        return display_grid(idx, unit)


def gallery(views, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 4, figsize=(14, 6.1), sharex=True, sharey=True,
                             layout="constrained")
    for ax, (family, (view, extent)) in zip(axes.flat, views.items()):
        image = ax.imshow(view, origin="lower", aspect="auto", extent=extent,
                          cmap="magma", vmin=0, vmax=1, interpolation="nearest")
        ax.set_title(f"{family}   {LABELS[family]}", fontsize=10, loc="left", pad=7)
        ax.set_xticks([0, 5, 10, 15, 20])
        ax.set_yticks([1000, 1125, 1250, 1375, 1500])
        ax.set_ylim(1000, 1500)
    fig.suptitle("FRB templates after removing the injected dispersion delay",
                 fontsize=15, weight="bold")
    fig.supxlabel("Time relative to the reference arrival at 1500 MHz (ms)", fontsize=11)
    fig.supylabel("Frequency (MHz)", fontsize=11)
    fig.colorbar(image, ax=axes, shrink=0.92, pad=0.015, label="Unit-amplitude intensity")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        fig.savefig(stream, dpi=150, format="png")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=LABELS, help="Only test this family")
    parser.add_argument("--convergence", action="store_true", help="Also use 16 nodes")
    parser.add_argument("--plot", type=Path, help="Write an eight-panel PNG to a new file")
    args = parser.parse_args()
    if args.plot and (args.family or args.plot.exists()):
        parser.error("Choose a new plot path and omit --family when plotting")
    with (ROOT / "docs" / "reference_templates.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    if [r["family"] for r in rows] != list(LABELS):
        raise ValueError("Expected one reference row for each of P01 through P08")
    print("ID   bins      peak    integral         L2  dense err" +
          ("   max diff   rel diff" if args.convergence else ""))
    views = {}
    for row in rows:
        if args.family is None or row["family"] == args.family:
            views[row["family"]] = benchmark(row, args.convergence, args.plot)
    if args.plot:
        gallery(views, args.plot)


if __name__ == "__main__":
    main()
