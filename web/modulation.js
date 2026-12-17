// Stationary one-scale modulation for a noiseless intensity spectrum.
// df_mhz is the spacing between channel centers. bandwidth_mhz is the
// intensity covariance e-folding scale. Apply gain[k] at every time in
// channel k, before adding noise. No channel integration, time evolution
// or normalization over this particular band. See src/modulation.py.
globalThis.FRBModulation = function (nchan, df_mhz, bandwidth_mhz, depth, seed) {
  "use strict";
  if (!Number.isSafeInteger(nchan) || nchan < 1) {
    throw new RangeError("nchan must be a positive integer");
  }
  if (!Number.isInteger(seed) || seed < 0 || seed > 0xffffffff) {
    throw new RangeError("seed must be an unsigned 32-bit integer");
  }
  if (![df_mhz, bandwidth_mhz, depth].every(Number.isFinite) ||
      df_mhz <= 0 || bandwidth_mhz <= 0 || depth < 0 || depth > 1) {
    throw new RangeError("Use positive spacing and bandwidth in MHz and depth in [0, 1]");
  }
  const gain = new Float64Array(nchan);
  if (depth === 0) return gain.fill(1);
  let state = seed;
  function uniform() {
    // Weyl counter with the MurmurHash3 fmix32 finalizer.
    state = (state + 0x9e3779b9) >>> 0;
    let z = state;
    z = Math.imul(z ^ (z >>> 16), 0x85ebca6b);
    z = Math.imul(z ^ (z >>> 13), 0xc2b2ae35);
    return ((z ^ (z >>> 16)) >>> 0) / 4294967296 + 0.5 / 4294967296;
  }

  // Field correlation squared gives the normalized intensity covariance.
  const step = df_mhz / bandwidth_mhz;
  const correlation = Math.exp(-0.5 * step);
  const innovation = Math.sqrt(-Math.expm1(-step));
  let real = 0, imag = 0;
  for (let k = 0; k < nchan; k++) {
    const radius = Math.sqrt(-Math.log(uniform())) * (k ? innovation : 1);
    const phase = 2 * Math.PI * uniform();
    real = correlation * real + radius * Math.cos(phase);
    imag = correlation * imag + radius * Math.sin(phase);
    gain[k] = 1 - depth + depth * (real * real + imag * imag);
  }
  return gain;
};
