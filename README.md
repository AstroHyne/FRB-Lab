# FRB Lab

[中文说明](README.zh-CN.md) · [Model parameters (中文)](原理与参数.md) · [Interactive demo](https://thinking-park.pages.dev/static/frb-lab/)

FRB Lab is a Python simulator for fast radio burst (FRB) dynamic spectra. It builds a burst from one or more sub-bursts, then models propagation and instrumental sampling. You can inspect each component separately or inject the combined signal into Stokes I data to study how a search responds to different burst morphologies.

## How the model produces different burst shapes

The eight reference templates below share a dispersion measure (DM) of 500 pc cm⁻³ and an intrinsic time width of 2 ms at half maximum for each component. The figure removes the cold-plasma dispersion delay and retains intrinsic drift and scattering. All panels share one intensity scale.

![Eight simulated dynamic spectra with time on the horizontal axis, frequency on the vertical axis and intensity shown in color.](docs/templates.png)

| Template | Model choice relative to P01 | Effect on the dynamic spectrum |
| --- | --- | --- |
| P01 | One Gaussian component centered at 1250 MHz with a spectral FWHM of 50 MHz | A single narrowband pulse |
| P02, P03 | Move the center to 1125 or 1375 MHz | The pulse moves down or up in frequency |
| P04, P05 | Increase the spectral FWHM to 150 MHz or use a power law with index zero | The pulse spans a wider range or fills the observing band |
| P06 | Set the scattering time to 3 ms at 1250 MHz | The peak falls and a tail extends to later times |
| P07 | Set the intrinsic drift rate to −20 MHz/ms | Lower frequencies arrive later, even after dedispersion |
| P08 | Add a second component 4 ms later with relative amplitude 0.7 | Two pulses occupy the same frequency band |

### 1. Intrinsic emission

At a given frequency $\nu$, each sub-burst has a Gaussian time profile. Adding the component intensities gives the intrinsic dynamic spectrum

$$
I_0(t,\nu)=A\sum_{i=1}^{N} a_i S_i(\nu)
\exp\!\left[-4\ln 2\left(\frac{t-t_i(\nu)}{W_i}\right)^2\right].
$$

$A$ scales the entire burst. Component $i$ has relative amplitude $a_i$, temporal full width at half maximum (FWHM) $W_i$ and pulse center $t_i(\nu)$. Its spectral envelope $S_i(\nu)$ can be a Gaussian, a power law or their product. For a Gaussian spectrum, the center frequency and spectral FWHM set the position and extent of the pulse along the frequency axis.

Let $t_0$ be the reference time and $\delta t_i$ the component offset at the reference frequency $\nu_{\mathrm{ref}}$. For a nonzero intrinsic drift rate $r_i=d\nu/dt$,

$$
t_i(\nu)=t_0+\delta t_i+\frac{\nu-\nu_{\mathrm{ref}}}{r_i}.
$$

Setting `drift_rate=0` omits the last term. In P07 the pulse center at 1225 MHz follows the center at 1275 MHz by $(1225-1275)/(-20)=2.5$ ms. A sequence of components can also step downward in frequency if later components have lower center frequencies, even when each component has zero internal drift.

### 2. Propagation and sampling

All components share the same DM. Dispersion shifts each center by $\Delta t_{\mathrm{DM}}=K\,\mathrm{DM}\,(\nu^{-2}-\nu_{\mathrm{ref}}^{-2})$, where $K=4.148808\times10^6$ for frequencies in MHz, DM in pc cm⁻³ and delays in ms. Dedispersion at the correct DM removes this common delay, leaving the intrinsic slope in P07.

Scattering convolves the pulse with a causal, unit-area exponential whose time scale varies as $\tau(\nu)=\tau_s(\nu/\nu_s)^{-\beta}$. The convolution preserves the time integral in each channel over an infinite window. A finite observation can miss part of the tail.

The [`simulate` function](src/frb_simulator.py) evaluates the model at bin centers and returns a **frequency × time** array in arbitrary linear intensity units, without absolute flux calibration. The [instrument model](src/instrument.py) can average over each channel and time bin before adding noise and quantizing. The [injection module](src/injection.py) adds a scaled signal to a copy of a **time × frequency** Stokes I background.

## Generate a burst with Python

Run from the repository root. The example was tested with Python 3.12.

```bash
python -m pip install -r requirements.txt
python src/frb_simulator.py --config configs/drift.yaml --output outputs/drift.npz
```

[drift.yaml](configs/drift.yaml) defines three sub-bursts centered at 1400, 1250 and 1100 MHz with drift rates of −20, −16 and −12 MHz/ms, respectively. The output stores the sample coordinates in `time_ms` and `frequency_mhz`, the combined dynamic spectrum in `intensity`, and the propagated sub-bursts in `component_intensity`. Edit the `components` list to construct a new morphology.

[16 presets](src/morphologies.py) · [Injection example](examples/inject_demo.py) · [Numerical validation](docs/validation.md) · [Third-party notices](NOTICE.md)

<a id="rebuilding-the-offline-page"></a>

## Interactive demo

[FRB Lab on Thinking Park](https://thinking-park.pages.dev/static/frb-lab/) visualizes the model. Compare spectra before and after dedispersion, explore how pulse width, spectral shape, drift and scattering affect the signal, and compare simulated morphologies with [observed bursts](docs/observations.md). [Offline version](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html) · [Build dependencies](.github/workflows/publish.yml)

The original code, documentation and reference outputs are public for inspection. No open-source license has been granted for these materials.
