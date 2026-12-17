"""Inject one simulated FRB into a synthetic Stokes-I array on a narrow subband."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from injection import family_signal, inject_float32


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=[f"P{i:02d}" for i in range(1, 9)], default="P07")
    parser.add_argument("--rho", type=float, default=10.0, help="Target template norm")
    parser.add_argument("--seed", type=int, default=2026, help="Synthetic noise seed")
    parser.add_argument("--output", type=Path, help="Optional new .npz file")
    args = parser.parse_args()
    if args.output and (args.output.exists() or args.output.suffix != ".npz"):
        parser.error("Choose an unused .npz path")

    signal = family_signal(args.family, toa_ms=132.7104, seed=args.seed,
                           event_id=f"synthetic_{args.family}")
    # Keep the native spacing but only 64 channels close to the signal center.
    # A flat spectrum has no preferred center, so use 1250 MHz for P05.
    dt_ms = 0.049152
    df_mhz = 0.1220703125
    center = signal.center_freq_mhz or 1250.0
    freq_mhz = center + np.arange(-32, 32) * df_mhz
    rng = np.random.default_rng(args.seed)
    bg = rng.normal(160.0, 6.0, size=(32768, freq_mhz.size)).astype(np.float32)
    injected, report = inject_float32(bg, signal, freq_mhz, dt_ms, args.rho)
    report.update(family=args.family, background="synthetic Gaussian", noise_seed=args.seed,
                  background_mean=160.0, background_sigma=6.0, axis_order="time,frequency")
    print(json.dumps(report, indent=2, allow_nan=False))
    if not report["delivery_ok"]:
        raise SystemExit("Injection failed the delivery checks")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as stream:
            np.savez_compressed(
                stream, background=bg, injected=injected, frequency_mhz=freq_mhz,
                time_ms=(np.arange(bg.shape[0]) + 0.5) * dt_ms,
                config_json=json.dumps(asdict(signal), allow_nan=False),
                report_json=json.dumps(report, allow_nan=False),
            )


if __name__ == "__main__":
    main()
