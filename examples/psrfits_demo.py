"""Demonstrate the separate eight-bit writer on a small synthetic PSRFITS file."""

import argparse
from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from frb_simulator import load_config
from psrfits_fixture import synthetic
from psrfits_injection import InjectionEvent, inject


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="A new directory for the demo files")
    directory = parser.parse_args().directory
    if directory.exists():
        parser.error("Choose a new directory")
    directory.mkdir(parents=True)
    source = synthetic(directory / "synthetic.fits")
    destination = directory / "synthetic_injected.fits"
    config, _ = load_config(ROOT / "configs" / "full.yaml")
    # Use a small DM so the pulse fits the 128 ms fixture.
    config = replace(config, reference_toa_ms=45.0, dm_pc_cm3=2.0,
                     intrinsic_fwhm_ms=2.0, event_id="synthetic_writer_test")
    event = InjectionEvent(config, amplitude=3.2)
    record = inject([source], [destination], [event], directory / "truth.json",
                    time_convention="file", quadrature=16)
    stats = record["joint_written_signal"]
    print(f"Written {destination}")
    print(f"Clipped fraction {stats['clipping_fraction']:.5g}")
    print(f"Relative integrated bias {stats['relative_integrated_bias']:.5g}")


if __name__ == "__main__":
    main()
