"""Regenerate the local browser presets after editing the Python examples."""
from dataclasses import asdict
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from frb_simulator import resolved_components
from morphologies import PRESETS, preset


def collect():
    result = {}
    for name, title in PRESETS.items():
        model = preset(name)
        signal = asdict(model)
        # Quote the browser's scattering time at the timing reference while
        # preserving the template's scattering time in every channel.
        signal["scattering_ms"] = model.scattering_ms * (
            model.reference_frequency_mhz / model.scattering_ref_freq_mhz
        ) ** (-model.scattering_index)
        signal["scattering_ref_freq_mhz"] = model.reference_frequency_mhz
        signal["components"] = [asdict(c) for c in resolved_components(model)]
        result[name] = dict(title=title, signal=signal)
    return result


def export():
    data = json.dumps(collect(), ensure_ascii=False, allow_nan=False, indent=2)
    (HERE / "presets.js").write_text(
        "// Generated from src/morphologies.py by web/export_presets.py\n"
        "globalThis.FRBPresets = " + data + ";\n", encoding="utf-8")


if __name__ == "__main__":
    export()
