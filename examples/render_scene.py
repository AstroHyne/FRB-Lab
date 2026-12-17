"""Render a browser-exported FRB Lab scene on its native point-sampling grid.

Run from the project root with
    python examples/render_scene.py scene.json --output outputs/scene.npz

The saved arrays use (frequency, time) order. Version 3 specifies the template
amplitude, baseline and pre-quantization noise sigma in counts. Raw samples
are unsigned n-bit counts stored in uint8, uint16 or uint32. Linear interpolation
returns floating-point counts, with NaN outside the original window.
Legacy scenes keep their original version 2 quantizer or version 1 floating
point samples. Display zoom and pixel pooling are absent.
"""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import warnings

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from frb_simulator import ComponentConfig, SamplingWarning, SignalConfig, dedisperse, simulate
from modulation import scintillation_gain


def _uniform(counter):
    """The unsigned 32-bit hash used by web/physics.js, mapped into (0, 1)."""
    x = (counter ^ (counter >> 16)) * np.uint32(0x7FEB352D)
    x = (x ^ (x >> 15)) * np.uint32(0x846CA68B)
    return ((x ^ (x >> 16)).astype(np.float64) + 0.5) / 4294967296.0


def _noise(seed, offset, size):
    base = (seed * 0x85EBCA6B + offset) & 0xFFFFFFFF
    count = np.arange(size, dtype=np.uint32) + np.uint32(base)
    radius = np.sqrt(-2.0 * np.log(_uniform(count)))
    return radius * np.cos(2.0 * np.pi * _uniform(count ^ np.uint32(0x9E3779B9)))


def render_scene(scene):
    """Return full-resolution arrays and the original JSON for a browser scene."""
    version = scene.get("format") if isinstance(scene, dict) else None
    if version not in ("frb-studio-1", "frb-studio-2", "frb-studio-3"):
        raise ValueError("Expected a frb-studio-1, frb-studio-2 or frb-studio-3 JSON document")
    counts = version == "frb-studio-3"
    fields = dict(scene["signal"])
    if counts and type(fields.get("amplitude")) not in (int, float):
        raise ValueError("Expected a numeric amplitude in counts")
    parts = fields.pop("components")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 12:
        raise ValueError("Expected one to twelve components")
    components = tuple(ComponentConfig(**part) for part in parts)
    signal = SignalConfig(**fields, components=components)
    nf = signal.channel_count
    nt = round((signal.time_stop_ms - signal.time_start_ms) / signal.time_resolution_ms)
    if counts:
        max_nf, max_nt, max_samples = 8192, 250_000, 160_000_000
    else:
        max_nf, max_nt, max_samples = 4096, 25_000, 4_501_000
    if nf > max_nf or not 1 <= nt <= max_nt or nf * nt > max_samples:
        raise ValueError("Scene exceeds the supported browser grid")
    trial, = scene["comparison_dm_pc_cm3"]
    display = scene["display"]
    if counts and ("calibration" in display or "noise" in display):
        raise ValueError("Legacy calibration and noise fields are invalid in frb-studio-3")
    noise_key = "noise_counts" if counts else "noise"
    noise = display.get(noise_key)
    if type(noise) not in (int, float) or not np.isfinite(noise) or noise < 0:
        raise ValueError(f"Expected finite nonnegative {noise_key}")
    if not np.isfinite(trial) or trial < 0:
        raise ValueError("Expected a finite, nonnegative trial DM")
    rho, nbit, dtype = 0.0, None, np.float64
    if version != "frb-studio-1":
        nbit = display.get("nbit", None if counts else 8)
        rho = display.get("rho", 0.0)
        if type(nbit) is not int or not (1 <= nbit <= 16 or (counts and nbit == 32)):
            raise ValueError("Expected an integer nbit from 1 to 16" + (" or 32" if counts else ""))
        if type(rho) not in (int, float) or not 0 <= rho <= 0.95:
            raise ValueError("Expected a noise correlation rho from 0 to 0.95")
        max_code = (1 << nbit) - 1
        dtype = np.min_scalar_type(max_code)
        if counts:
            baseline = display.get("baseline_counts")
            if type(baseline) not in (int, float) or not 0 <= baseline <= max_code:
                raise ValueError("Expected baseline_counts within the n-bit range")
    df = (signal.frequency_max_mhz - signal.frequency_min_mhz) / nf
    freq = signal.frequency_min_mhz + (np.arange(nf) + 0.5) * df
    gains = scintillation_gain(nf, freq[1] - freq[0], display["bandwidth"],
                               display["depth"], signal.random_seed)
    for part in components:
        if part.spectral_fwhm_mhz is None:
            continue
        half = part.spectral_fwhm_mhz / 2
        if (part.center_freq_mhz - half < signal.frequency_min_mhz or
                part.center_freq_mhz + half > signal.frequency_max_mhz):
            warnings.warn("Observed band truncates Gaussian envelope FWHM", SamplingWarning)

    # Keep the working arrays bounded even for many components with long tails.
    # Each slab still uses the Python generator's native time and channel grid.
    raw = np.empty((nf, nt), dtype=dtype)
    corrected = np.empty((nf, nt), dtype=np.float64)
    previous = None
    innovation_scale = np.sqrt(1.0 - rho * rho)
    block_count = min(nf // 2, 1 + (nf * nt - 1) // 400_000)
    for channels in np.array_split(np.arange(nf), block_count):
        start, stop = int(channels[0]), int(channels[-1]) + 1
        rows = np.zeros((stop-start, nt), dtype=np.float64)
        slab = replace(signal, channel_count=stop-start,
                       frequency_min_mhz=signal.frequency_min_mhz + start * df,
                       frequency_max_mhz=signal.frequency_min_mhz + stop * df)
        for part in components:
            # A slab is intentionally smaller than the full observing band.
            # Report physical band clipping against the full grid only.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Observed band truncates Gaussian",
                                        category=SamplingWarning)
                simulation = simulate(replace(slab, components=(part,)))
            rows += simulation.intensity
        rows *= gains[start:stop, None]
        if noise:
            z = _noise(signal.random_seed, start * nt, rows.size).reshape(rows.shape)
            if rho:
                # One independent recursion per time bin, continuous across slabs.
                for channel in z:
                    if previous is not None:
                        channel[:] = rho * previous + innovation_scale * channel
                    previous = channel
            rows += noise * z
        if counts:
            # The baseline and receiver noise are outside the scintillation gain.
            rows = np.floor(np.clip(rows + baseline, 0, max_code) + 0.5)
        elif nbit is not None:
            # Legacy v2 maps a fixed [-0.25, 1.75] range to unsigned codes.
            rows = np.clip(np.floor((rows + 0.25) * (max_code / 2) + 0.5), 0, max_code)
        raw[start:stop] = rows
        # Interpolate the recorded values in float so fractions and NaNs survive.
        sampled = replace(simulation, intensity=rows)
        corrected[start:stop] = dedisperse(sampled, trial)
    return dict(raw=raw, dedispersed=corrected, time_ms=sampled.time_ms,
                frequency_mhz=freq, gains=gains,
                metadata_json=json.dumps(scene, ensure_ascii=False, allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path, help="JSON exported from FRB Studio")
    parser.add_argument("--output", type=Path, required=True, help="New .npz archive")
    args = parser.parse_args()
    if args.output.suffix != ".npz" or args.output.exists():
        parser.error("Choose a new .npz file")
    try:
        scene = json.loads(args.scene.read_text(encoding="utf-8"))
        arrays = render_scene(scene)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as stream:
            np.savez_compressed(stream, **arrays)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
        parser.error(str(exc))
    print(f"Saved {args.output} with {arrays['raw'].shape} samples (frequency, time)")


if __name__ == "__main__":
    main()
