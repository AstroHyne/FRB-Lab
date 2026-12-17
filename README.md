# FRB Lab

**[Try FRB Lab on Thinking Park ↗](https://thinking-park.pages.dev/static/frb-lab/)** · [中文说明](README.zh-CN.md) · [Offline HTML](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html) · [Observation credits](docs/observations.md)

Simulate a fast radio burst and see how it would appear in a radio telescope. Adjust dispersion, scattering, scintillation and receiver noise, then compare the raw and dedispersed dynamic spectra. The interactive lab runs entirely in your browser in English or Chinese.

**Try this first.** Choose the three-component downward-drift preset. Unlink the dispersion measures (DMs), leave the input at 80 and set the trial DM to 75 pc cm⁻³. Link them again. The extra delay from the DM mismatch disappears, while the intrinsic drift remains.

## Python simulator and injection tools

Generate dispersed fast radio bursts (FRBs), integrate them over instrumental time and frequency bins, and add a scaled signal to a copy of a digital Stokes I array. The generator supports Gaussian and power-law spectra, intrinsic frequency drift, scattering, and multiple components with a common dispersion measure (DM).

This directory contains the signal model and an independent injection interface. It runs on a CPU with synthetic inputs. DRAFTS, its weights, observed FAST data and search results are outside this package.

## Interactive FRB Lab

Download [FRB-Lab.html](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html) using GitHub’s **Download raw file** button and open it offline in a browser. Each visit starts in English. Use **English / 中文** in the header to switch languages without changing the simulation or the selected observation. Choose one of 16 templates or generate a random example. Enter pulse widths in ms and spectral widths in MHz. When widths differ, editing the first component scales the others in proportion, preserving the template's relative weights and time offsets. A nonzero spectral index on a Gaussian switches to a Gaussian times a power law.

DM, scattering and [scintillation](src/modulation.py) are separate propagation settings and keep the selected template. In linked mode, editing either DM updates both values. Restoring the link adopts the input DM. The preview uses the input DM to predict the dispersion delay between the two half-maximum frequencies of a Gaussian fitted to the on-pulse spectrum. It leaves the bandwidth and delay blank if the width is unresolved or either crossing lies outside the sampled band.

The observation view compares 23 dedispersed windows from four telescopes with single- and multi-component fits. Each observed window is baseline-subtracted per channel and divided by its own peak pixel. The fitted and residual maps share that dimensionless scale. Below-baseline values can be negative. The original receiver counts cannot be reconstructed from these processed windows. See [data credits, processing, fit limitations and redistribution notes](docs/observations.md). The offline HTML and `web/observed.js` both embed the reduced arrays. Run `python examples/fit_observations.py` to reproduce the fits from these arrays.

### Counts and sampling

The simulator uses **counts** throughout the signal model. It has no absolute flux calibration. Time, frequency and DM retain their physical units. At the default 8 bits, the template coefficient $A$, baseline $B$ and pre-quantization noise standard deviation $\sigma$ are 128, 32 and 4 counts, respectively. All three can be adjusted. $A$ scales the intrinsic template. The recorded peak also depends on the spectrum, overlapping components, propagation and receiver sampling. For example, at a noiseless sample with a unit template value and no propagation effects, the receiver records $32+128=160$ counts.

Both diagnostic plots subtract the same baseline, the mean count across all channels in the background intervals reserved at the start and end of the raw record. The dynamic spectra and the raw CSV retain the baseline. The time profile averages dedispersed counts over all channels. The half-maximum points of a single Gaussian fit define a common time window. The spectrum averages each channel over samples in that window. Both plots use counts. Dashed curves show single Gaussian fits and shading marks their full widths at half maximum. Drift, secondary pulses and scattering tails can change the fitted bandwidth by moving part of the signal outside the window.

The preview samples the model at bin centers. Each pre-quantization value $x$ is the propagated pulse multiplied by the scintillation gain, plus the baseline and Gaussian noise. The simulator draws independent, zero-mean Gaussian noise for each time and frequency sample using a common standard deviation. The preview excludes radio interference. The preview and its random examples are separate from the paper's native-channel integration and DRAFTS experiment and carry no population weights.

The browser offers unsigned bit depths of 1, 2, 4, 8, 16 and 32. For bit depth $b$, the maximum count is $M=2^b-1$. The receiver records $\lfloor\min(M,\max(0,x))+0.5\rfloor$. Changing the bit depth multiplies $A$, $B$ and $\sigma$ by the ratio of the new to the previous maximum count, preserving their fractions of full scale. Linear interpolation during dedispersion and averaging across channels can produce fractional counts. With the same parameters and grid, reusing a seed reproduces the noise and scintillation patterns.

### Exports and replay

CSV exports only the complete **raw integer counts before dedispersion**, with frequencies in MHz down the first column and times in ms across the first row. PNG saves both panels. YAML supplies the source parameters, grid and trial DM to `load_config`. For a full replay, export the JSON scene and run this command from the project root after installing the core dependencies.

```bash
python examples/render_scene.py frb-scene.json --output outputs/scene.npz
```

In `frb-studio-3`, `signal.amplitude`, `display.baseline_counts` and `display.noise_counts` store $A$, $B$ and $\sigma$ in counts. In the replay archive, `raw` holds unsigned integer counts and `dedispersed` holds floating-point counts, with NaN outside the recorded window. Both arrays use the full **(frequency, time)** grid. The archive also includes `time_ms`, `frequency_mhz`, scintillation `gains` and `metadata_json`. The replay script preserves the original algorithms for `frb-studio-1` and `frb-studio-2`. The injection API below takes its background in **(time, frequency)** order.

### Publishing to Thinking Park

Edit the sources on `main` and push. [GitHub Actions](https://github.com/AstroHyne/FRB-Lab/actions/workflows/publish.yml) rebuilds the bilingual guide, presets and standalone page, then runs the web and observation tests. Only successful builds update the [site branch](https://github.com/AstroHyne/FRB-Lab/tree/site). Its `REVISION` file identifies the source commit. Thinking Park serves that build at the same URL after caches refresh. The blog includes a static fallback for upstream outages.

The root `FRB-Lab.html` is a local build output. Edit `web/`, `src/` and the guide sources instead. For direct UI changes, open `web/index.html` locally to preview them.

### Rebuilding the offline page

Install the Python dependencies with `python -m pip install -r requirements.txt markdown-it-py==2.2.0 mdit-py-plugins==0.3.0` and the math renderer with `npm ci --prefix web`. After editing the [Chinese Markdown guide](原理与参数.md), update the [English guide](web/guide-source.en.html) and run `python web/typeset.py --from-md` with `markdown-it-py` and `mdit-py-plugins` installed. To typeset both HTML sources directly, run `python web/typeset.py`. KaTeX pre-renders the formulas and embeds the fonts. Run `python web/build.py` to bundle the [web sources](web) and [Python presets](src/morphologies.py) into the offline HTML.

With Playwright installed, run `node tests/browser_ui.cjs` from this directory to exercise the controls, plots, language switch, observation filters and downloads offline. Set `CHROME_BIN` to a local Chromium executable or use Playwright's Chromium.

![Eight dispersed burst models plotted after correcting the injected DM](docs/templates.png)

The panels share an intensity scale. Only the cold-plasma delay has been removed. P07 retains its intrinsic slope and P06 retains its scattering tail. For display, the plot samples every fourth channel and interpolates in time. Numerical tests use the native samples before interpolation.

## Quick start

Run these commands from the directory containing this file. Python 3.12 was used for the checks. The code uses Python 3.10 or newer syntax.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python examples/inject_demo.py --family P07 --rho 10
python examples/check_templates.py --family P01
```

The first example adds one burst to synthetic Gaussian noise in 64 contiguous channels near the signal center. The background has 32,768 time samples at 0.049152 ms. The demo prints the target norm, the delivered projection and quality checks. It uses only a narrow subband to keep the array small. The second command checks one template over all 4096 channels without using any noise or telescope files.

To save an example and inspect the actual increment, use a new output name.

```bash
python examples/inject_demo.py --family P07 --rho 10 --output outputs/p07.npz
```

```python
import json
import numpy as np

with np.load("outputs/p07.npz", allow_pickle=False) as data:
    added = data["injected"] - data["background"]
    times = data["time_ms"]           # sample centers
    channels = data["frequency_mhz"]  # channel centers
    report = json.loads(data["report_json"].item())
    print(added.shape, report["delivery_ok"], report["ingress_snr"])
```

The archive also stores the physical model in `config_json`. Use the saved time and frequency arrays for the actual grid. The point-sampling defaults inside the signal configuration serve a different purpose.

## From a signal model to an injection

Run this snippet from the project root. For other observation grids pass the measured channel centers and sample interval explicitly.

```python
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, str(Path("src").resolve()))
from injection import family_signal, sparse_template, inject_float32

signal = family_signal("P07", toa_ms=132.7104)
freq = 1250.0 + np.arange(-32, 32) * 0.1220703125
dt = 0.049152
index, unit, meta = sparse_template(signal, freq, dt, order=8)

rng = np.random.default_rng(2026)
background = rng.normal(160, 6, (32768, len(freq))).astype(np.float32)
out, report = inject_float32(background, signal, freq, dt, target_snr=10)
assert report["delivery_ok"]
```

- `index[k]` holds native sample numbers for channel `k`. Each entry of `unit[k]` is a bin-averaged intensity before amplitude scaling. Index zero starts at time zero. Validate the bounds in `meta` before indexing any finite array manually.
- The array supplied to `inject_float32` has shape **(time, frequency)**. Use ascending, uniformly spaced centers in MHz, a sample duration in ms and complete rows of 1024 samples by default. Add AA and BB in a sufficiently wide data type before calling the function. Input arrays remain unchanged.
- The sparse evaluator assumes unit model amplitude, a 1500 MHz arrival reference and scattering proportional to frequency to the power of −4 with its scale specified at 1250 MHz. It checks support and quadrature resolution. Recheck convergence for new parameters or a new grid.
- A successful delivery means the signal was added within the specified tolerances. Measuring recovery requires an independent search and a rule for associating its output with the injected event.

### Strength convention

For a unit-amplitude template $T_i$ and a target $\rho$, the added signal is $s_i=A T_i$ with

$$
A = \frac{\rho}{\sqrt{\sum_i w_i T_i^2}}, \qquad
\rho_{\rm in} = \frac{\sum_i w_i\,\Delta X_i\,s_i}{\rho}.
$$

The noise scale is 1.4826022185 times the temporal median absolute deviation of the original background, measured separately per row and channel. We use $w_i=1/\sigma_i^2$ where the scale is positive. Cells with zero scale receive the signal but carry zero weight. $\Delta X_i$ is the actual increment after float32 addition. The report calls the input norm `target_snr` and the delivered projection `ingress_snr`. Neither gives a blind-search signal-to-noise ratio or a calibrated fluence.

The template must fit inside the supplied block and retain at least 0.9999 of its modeled in-band integral. The `delivery_ok` flag requires a relative projection error below $10^{-4}$ and an absolute error below $10^{-4}$ digital units in every added cell.

## Other sampling and file formats

| Goal | Entry point | Output |
| --- | --- | --- |
| Explore a custom model | `python src/frb_simulator.py --config configs/drift.yaml --output outputs/drift.npz` | Values at bin centers, arrival tracks, spectra, configuration and metadata |
| Integrate on an explicit rectangular grid | `instrument.sample_signal(signal, grid)` | Time edges, frequency edges, an array with shape (component, channel, time) and coverage metadata |
| Add noise or quantize a synthetic observation | `instrument.observe` | Simulated observation and diagnostics |
| Generate a paper template | `injection.family_signal` and `injection.sparse_template` | Native indices and unit-amplitude bin averages |
| Add an event to a digital background | `injection.inject_float32` | A float32 copy and a delivery report |
| Exercise the optional integer writer | `python examples/psrfits_demo.py outputs/fits_demo` | Synthetic PSRFITS input, a separate 8-bit output and a JSON truth record |

The ten YAML files illustrate the continuous model and point sampling. Their parameters may differ from the eight benchmark families. The point-sampling command can replace an existing output file. Choose a fresh path. For a custom integrated observation, load the model with `frb_simulator.load_config`, define an `instrument.InstrumentConfig` using the outer frequency edges and time interval, then sum the component array over axis 0 and apply the desired amplitude. The bin integrator uses the model directly.

The PSRFITS example needs Astropy. It uses a short synthetic observation and a small DM to illustrate quantization. The reader supports unsigned 8-bit SEARCH data with specific I, AABB, AA+BB and AABBCRCI layouts. Check the time convention, coverage, scaling, clipping and written increments for any new file layout. The paper's completeness experiment uses the floating-point path.

## Reproduce the numerical checks

```bash
python -m pip install -r requirements-dev.txt
python web/build.py
python -m pytest -q
python examples/check_templates.py --convergence --plot outputs/templates.png
```

The last command integrates eight templates, compares them against [reference values](docs/reference_templates.csv) and draws the gallery. The largest template is P06, with 4096 × 3898 retained bins. Allow about 1 GiB of free memory for the full convergence run. Omit `--plot` to run without Matplotlib or `--convergence` to skip the 16-node calculation.

The reference grid has channel centers $1000 + 0.1220703125 k$ MHz for $k=0,\ldots,4095$ and a sampling interval of 0.049152 ms. The first component arrives at 1500 MHz at 132.7104 ms, measured from the leading edge of sample zero. All eight families have DM 500 pc cm⁻³ and component FWHM 2 ms. The benchmark compares indices, peak, integral and unweighted norm to the reference. It also compares the sparse integrator with the general sampler at channels 0, 1024, 2048, 3072 and 4095. The optional convergence test doubles the number of frequency quadrature nodes from 8 to 16. Roundoff varies by platform, so the discrepancies are checked against a tolerance of $10^{-10}$.

## Attribution and license

The original code, documentation and reference outputs are public for inspection. No open-source license is granted for those materials. See [third-party notices](NOTICE.md) and [numerical validation](docs/validation.md).
