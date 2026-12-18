# FRB Lab

[中文说明](README.zh-CN.md) · [Theory and parameters (中文)](原理与参数.md) · [Interactive demo](https://thinking-park.pages.dev/static/frb-lab/)

FRB Lab is a Python simulator for fast radio burst (FRB) dynamic spectra. It builds a burst from one or more sub-bursts and models how propagation and instrumental sampling change its shape. You can examine each component separately or inject the combined signal into Stokes I data to study how a search responds to different morphologies.

## Model

### 1. Intrinsic emission

**Pulse profile and drift.** At each frequency, component $`i`$ has a Gaussian time profile. Let $`u`$ be the time relative to the pulse center, $`W_i`$ the full width at half maximum (FWHM) and $`b_i`$ the peak time at the reference frequency $`\nu_r`$.

```math
G_i(u)=\exp\left[-4\ln 2\left(\frac{u}{W_i}\right)^2\right],
\qquad T_i(\nu)=b_i+s_i(\nu-\nu_r).
```

For a drifting pulse, the slope $`s_i`$ is the reciprocal of the drift rate $`r_i=d\nu/dt`$. Setting `drift_rate=0` sets $`s_i=0`$. At −20 MHz/ms, the peak arrives 1 ms later for every 20 MHz drop in frequency.

**Spectral envelope.** A Gaussian $`Q_i`$ concentrates the emission in a band. A power law $`P_i`$ weights the emission toward higher or lower frequencies.

```math
Q_i(\nu)=\exp\left[-4\ln 2\left(\frac{\nu-\nu_i}{B_i}\right)^2\right],
\qquad P_i(\nu)=\left(\frac{\nu}{\nu_{s,i}}\right)^{\alpha_i}.
```

The Gaussian has center frequency $`\nu_i`$ and FWHM $`B_i`$. The power law has spectral index $`\alpha_i`$ and reference frequency $`\nu_{s,i}`$. Each component can use either function or their product as its envelope $`S_i`$.

**Superposition.** The overall amplitude $`A`$ scales the burst, and $`a_i`$ weights each component. Adding intensities at each time and frequency gives the intrinsic dynamic spectrum.

```math
I_0(t,\nu)=A\sum_{i=1}^{N} a_i S_i(\nu)\,G_i\bigl(t-T_i(\nu)\bigr).
```

### 2. Propagation

**Dispersion.** All components share one dispersion measure (DM). Cold plasma delays low frequencies more than high frequencies. Relative to $`\nu_r`$, the delay and the dispersed signal are

```math
\begin{aligned}
L_D(\nu)&=K\,\mathrm{DM}\left(\nu^{-2}-\nu_r^{-2}\right),\\
I_D(t,\nu)&=I_0\bigl(t-L_D(\nu),\nu\bigr).
\end{aligned}
```

With frequency in MHz, DM in pc cm⁻³ and time in ms, $`K=4.148808\times10^6`$. Dedispersion at the correct DM removes this common delay while preserving intrinsic drift.

**Scattering.** Radiation traveling along longer paths produces a tail at late times. Each channel is convolved with a causal, unit-area exponential. The scattering time is $`\tau_s`$ at frequency $`\nu_s`$, and $`\beta`$ sets the frequency dependence.

```math
\begin{aligned}
\tau_\nu&=\tau_s\left(\frac{\nu}{\nu_s}\right)^{-\beta},\\
I_{\mathrm{sc}}(t,\nu)&=\int_0^\infty I_D(t-v,\nu)\,\frac{e^{-v/\tau_\nu}}{\tau_\nu}\,dv.
\end{aligned}
```

Scattering preserves the pulse area over an infinite time window. A zero scattering time bypasses the convolution.

**Scintillation.** All components share a frequency-dependent gain. In channel $`j`$, the complex Gaussian field $`E_j`$ has independent real and imaginary parts, each with mean zero and variance 1/2. The [scintillation model](src/modulation.py) correlates the field across channels and produces gains with mean one.

```math
\begin{aligned}
m_j&=1+d\left(|E_j|^2-1\right),\\
\operatorname{Cov}(m_j,m_k)&=d^2\exp\left(-\frac{|\nu_j-\nu_k|}{B_{\mathrm{sc}}}\right).
\end{aligned}
```

The modulation depth $`d`$ ranges from 0 to 1. At a frequency separation of $`B_{\mathrm{sc}}`$, the gain covariance falls to 1/e of its zero-lag value. This bandwidth is independent of the scattering time in the model.

### 3. Instrument response

**Sampling.** `simulate` evaluates the signal at bin centers. The [instrument model](src/instrument.py) instead averages over channel $`j`$ and time bin $`n`$ to account for the finite channel width $`\Delta\nu`$ and integration time $`\Delta t`$.

```math
R_{jn}=\frac{1}{\Delta\nu\,\Delta t}
\int_{\nu_j-\Delta\nu/2}^{\nu_j+\Delta\nu/2}
\int_{t_n-\Delta t/2}^{t_n+\Delta t/2} I_{\mathrm{sc}}(t,\nu)\,dt\,d\nu.
```

**Baseline and noise.** Let $`R_{jn}`$ be the noiseless sample and $`B`$ the baseline. The optional scintillation gain multiplies only the signal. Each output sample then receives independent Gaussian noise with standard deviation $`\sigma_{\mathrm N}`$.

```math
X_{jn}=B+m_j R_{jn}+\epsilon_{jn},
\qquad \epsilon_{jn}\sim\mathcal{N}(0,\sigma_{\mathrm N}^2).
```

`observe` uses $`m_j=1`$. [Scene replay](examples/render_scene.py) applies the optional gain after sampling at bin centers and before adding receiver noise.

**Quantization.** The default output is floating point. In $`b`$-bit integer mode, the instrument maps the input range $`[L,U]`$ to integer codes, rounds to the nearest code and clips out-of-range values.

```math
C_{jn}=\operatorname{clip}\left(
\left\lfloor\frac{X_{jn}-L}{U-L}(2^b-1)+\frac12\right\rfloor,
0,2^b-1\right).
```

### Eight example morphologies

All panels share one intensity scale. Each template has DM = 500 pc cm⁻³ and an intrinsic temporal FWHM of 2 ms per component. Only the dispersion delay has been removed. The examples omit scintillation and receiver noise.

![Eight simulated dynamic spectra with time on the horizontal axis, frequency on the vertical axis and intensity shown in color.](docs/templates.png)

| Template | Model choice relative to P01 | Effect on the dynamic spectrum |
| --- | --- | --- |
| P01 | One Gaussian component centered at 1250 MHz with a spectral FWHM of 50 MHz | A single narrowband pulse |
| P02, P03 | Move the center to 1125 or 1375 MHz | The pulse moves down or up in frequency |
| P04, P05 | Increase the spectral FWHM to 150 MHz or use a power law with index zero | The pulse spans a wider range or fills the observing band |
| P06 | Set the scattering time to 3 ms at 1250 MHz | The peak falls and a tail extends to later times |
| P07 | Set the intrinsic drift rate to −20 MHz/ms | Lower frequencies arrive later, even after dedispersion |
| P08 | Add a second component 4 ms later with relative amplitude 0.7 | Two pulses occupy the same frequency band |

## Usage

### Generate a dynamic spectrum with Python

Run from the repository root. The example was tested with Python 3.12.

```bash
python -m pip install -r requirements.txt
python src/frb_simulator.py --config configs/drift.yaml --output outputs/drift.npz
```

[drift.yaml](configs/drift.yaml) defines three sub-bursts centered at 1400, 1250 and 1100 MHz. Edit the widths, bandwidths, time offsets and drift rates in `components` to create new morphologies. This command produces noiseless samples at bin centers in arbitrary linear intensity units, without absolute flux calibration.

Read the total dynamic spectrum and its components with NumPy.

```python
import numpy as np

with np.load("outputs/drift.npz", allow_pickle=False) as burst:
    time_ms = burst["time_ms"]
    frequency_mhz = burst["frequency_mhz"]
    intensity = burst["intensity"]              # (128, 3400)
    components = burst["component_intensity"]   # (3, 128, 3400)
```

`intensity` has shape **frequency × time**. Summing `components` along its first axis recovers the total intensity. The [injection example](examples/inject_demo.py) takes a Stokes I background in **time × frequency** order.

<a id="rebuilding-the-offline-page"></a>

### Interactive demo

[Try FRB Lab on Thinking Park](https://thinking-park.pages.dev/static/frb-lab/) or [download the offline page](https://github.com/AstroHyne/FRB-Lab/blob/site/FRB-Lab.html). Compare spectra before and after dedispersion, explore how model parameters shape a pulse and compare simulations with [observed bursts](docs/observations.md).

[16 presets](src/morphologies.py) · [Numerical validation](docs/validation.md) · [Build dependencies](.github/workflows/publish.yml) · [Third-party notices](NOTICE.md)

The original code, documentation and reference outputs are public for inspection. No open-source license has been granted for these materials.
