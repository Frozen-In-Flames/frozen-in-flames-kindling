"""Glottal voice source and formant filter (V30).

V29 gave the renderer's vowels their phonics identity (formant
targets and trajectories), and the identification defect closed,
but the rendered vocals still measured ASR WER 1.000 against the
0.25 lyric-fidelity target. The V30 diagnosis
(docs/real-audio-measurements.md) measured why, on the renderer's
own output against the owner's real takes of the same lines:

  * envelope dynamics nearly flat (10 ms RMS p95/p50 of 1.2 to 1.4
    rendered, 6.4 and 16.2 real): a static harmonic stack has no
    consonant gaps, no transients, no syllable dynamics;
  * energy piled at the fundamental (52 to 64 percent of rendered
    energy below 300 Hz, against 6 to 37 percent real; the 1 to
    2 kHz band carried 4 to 5 percent rendered, 21 to 33 percent
    real): eight sine harmonics at the sung pitch top out near
    2.1 kHz, so the upper formants had almost nothing to shape;
  * consonants held 14 to 16 percent of syllable time, lumped
    before the vowel, so codas never landed and stops were a
    single burst with no closure, voicing bar, or aspiration;
  * no glottal source at all: no pulse waveform, no open and
    close asymmetry, no cycle-synchronous aspiration, and the
    2 to 8 kHz band measured noise-flat where a voice is
    structured.

This module is the source half of a source-filter voice, driven by
the phonics layer's trajectories exactly as before:

  * GlottalSource: an LF-model (Liljencrants-Fant) glottal pulse
    train. The pulse is solved, not drawn: for each parameter set
    (Tp peak-flow time, Te closure instant, Ta return-phase
    constant, all as fractions of the period) the growth factor
    and return rate are found by bisection so the flow is
    non-negative, peaks once, and returns to zero at the period
    end, with the excitation spike at Te normalized to Ee = 1.
    Belt presses the pulse (earlier closure, faster return);
    breathiness opens it (later closure, slower return) and adds
    aspiration.
  * aspiration: noise gated by the pulse's own open phase, so
    breath rides the cycle the way it does in a real voice,
    scaled by the breathiness control.
  * formant_filter: the tract half. A cascade of two-pole
    resonators (F1/F2/F3 from the phonics track, plus fixed
    F4/F5 presence resonators) with plausible bandwidths,
    coefficients updated in short blocks along the trajectory and
    state carried across blocks, so formants are resonances the
    source excites, not weights painted on harmonics. The same
    cascade shapes noise for whisper and aspiration segments:
    one filter for every excitation, as in a real tract.

Deterministic: the pulse template is a closed-form solve, the
filter is linear, and all noise comes from the caller's seeded
generator.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import lfilter, lfilter_zi

# ------------------------------------------------------------------
# LF glottal pulse
# ------------------------------------------------------------------

_TEMPLATE_N = 4096


def lf_parameters(belt: float = 0.0, breathiness: float = 0.15) -> Tuple[float, float, float]:
    """(Tp, Te, Ta) as period fractions for a performance.

    Modal voice sits at Tp 0.52, Te 0.66, Ta 0.055. Belt presses
    the voice (closure earlier, return faster, spectrum flatter);
    breathiness opens it (closure later, return slower). Values
    are clamped to the range the LF solve balances in.
    """
    tp = 0.52 - 0.04 * belt
    te = 0.66 - 0.08 * belt + 0.05 * breathiness
    ta = 0.055 - 0.025 * belt + 0.03 * breathiness
    te = min(0.74, max(0.55, te))
    ta = min(0.10, max(0.02, ta))
    ta = min(ta, 0.45 * (1.0 - te))
    return tp, te, ta


def _solve_lf(tp: float, te: float, ta: float) -> Tuple[float, float, float]:
    """Solve (alpha, eps, E0) for one LF parameter set, Ee = 1.

    eps comes from Ta's definition (the return phase's mean decay
    time equals Ta), alpha from the zero-net-flow condition over
    one period, E0 from continuity of E at Te. Both solves are
    bisections on monotone functions; failure raises rather than
    returning an unbalanced pulse.
    """
    D = 1.0 - te
    wg = math.pi / tp

    def mean_decay(eps: float) -> float:
        e = math.exp(-eps * D)
        return ((1.0 - e) / eps - D * e) / (1.0 - e)

    lo, hi = 1e-4, 2000.0
    if not (mean_decay(lo) > ta > mean_decay(hi)):
        raise ValueError(f"LF return constant {ta} unsolvable for Te {te}")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if mean_decay(mid) > ta:
            lo = mid
        else:
            hi = mid
    eps = 0.5 * (lo + hi)

    e_te = math.exp(-eps * D)
    e2_te = -(1.0 / (eps * ta)) * (1.0 - e_te)
    a2 = -(1.0 / (eps * ta)) * ((1.0 - e_te) / eps - D * e_te)

    def a1(alpha: float) -> float:
        e0 = e2_te / (math.exp(alpha * te) * math.sin(wg * te))
        def big_f(t: float) -> float:
            return (math.exp(alpha * t)
                    * (alpha * math.sin(wg * t) - wg * math.cos(wg * t))
                    / (alpha * alpha + wg * wg))
        return e0 * (big_f(te) - big_f(0.0))

    lo, hi = -5.0, 80.0
    flo, fhi = a1(lo) + a2, a1(hi) + a2
    if flo * fhi > 0:
        raise ValueError(f"LF growth unsolvable for {(tp, te, ta)}")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if (a1(mid) + a2) * flo > 0:
            lo = mid
        else:
            hi = mid
    alpha = 0.5 * (lo + hi)
    e0 = e2_te / (math.exp(alpha * te) * math.sin(wg * te))
    return alpha, eps, e0


class GlottalSource:
    """A solved LF pulse template, rendered at any pitch track.

    The template is one period on a fine phase grid: E (the flow
    derivative, which is what the tract is driven by) and U (the
    flow itself, normalized to a 0..1 openness used to gate
    aspiration). Rendering is phase interpolation, so vibrato and
    pitch motion come from the caller's per-sample f0 track and
    the pulse shape is period-exact by construction.
    """

    def __init__(self, belt: float = 0.0, breathiness: float = 0.15):
        self.belt = float(belt)
        self.breathiness = float(breathiness)
        self.tp, self.te, self.ta = lf_parameters(belt, breathiness)
        self.alpha, self.eps, self.e0 = _solve_lf(self.tp, self.te, self.ta)
        wg = math.pi / self.tp
        ph = np.arange(_TEMPLATE_N) / _TEMPLATE_N
        e = np.empty(_TEMPLATE_N)
        open_m = ph < self.te
        e[open_m] = (self.e0 * np.exp(self.alpha * ph[open_m])
                     * np.sin(wg * ph[open_m]))
        d = 1.0 - self.te
        e[~open_m] = (-(1.0 / (self.eps * self.ta))
                      * (np.exp(-self.eps * (ph[~open_m] - self.te))
                         - math.exp(-self.eps * d)))
        self._e = e
        u = np.cumsum(e)
        u = u - u.min()
        self._openness = u / (u.max() + 1e-12)
        self._peak = float(np.max(np.abs(e))) + 1e-12

    def render(self, f0_track: np.ndarray, sample_rate: int) -> Tuple[np.ndarray, np.ndarray]:
        """(excitation, openness) for a per-sample f0 track in Hz.

        Excitation is scaled so the closure spike peaks at 1.0, and
        carries the source spectral tilt: a first-difference
        component blended in at a weight set by phonation (pressed
        voices are brighter). The bare LF derivative concentrates
        its harmonics low (measured H1/H9 of 26.8 dB); formant
        synthesizers have always carried an explicit tilt control
        (Klatt's TL) for exactly this reason, and with the tilt the
        rendered IY F2 peak lands about 18 dB under F1 instead of
        the 28 dB the V29 harmonic stack measured. Samples with f0 <= 0 render silence (unvoiced spans
        are the caller's noise path, not the glottis).
        """
        f0 = np.asarray(f0_track, dtype=float)
        phase = np.cumsum(np.maximum(f0, 0.0)) / sample_rate
        frac = phase - np.floor(phase)
        idx = frac * _TEMPLATE_N
        i0 = np.floor(idx).astype(int) % _TEMPLATE_N
        i1 = (i0 + 1) % _TEMPLATE_N
        w = idx - np.floor(idx)
        exc = (self._e[i0] * (1 - w) + self._e[i1] * w) / self._peak
        tilt = 0.6 + 0.8 * self.belt
        if tilt > 0:
            d = np.diff(exc, prepend=exc[0]) / (2 * math.sin(math.pi * 1000.0 / sample_rate))
            exc = exc + tilt * d
            exc = exc / (np.max(np.abs(exc)) + 1e-12)
        opn = self._openness[i0] * (1 - w) + self._openness[i1] * w
        exc = np.where(f0 > 0, exc, 0.0)
        return exc, opn


_SOURCE_CACHE: Dict[Tuple[float, float], GlottalSource] = {}


def glottal_source(belt: float = 0.0, breathiness: float = 0.15) -> GlottalSource:
    key = (round(float(belt), 3), round(float(breathiness), 3))
    if key not in _SOURCE_CACHE:
        _SOURCE_CACHE[key] = GlottalSource(*key)
    return _SOURCE_CACHE[key]


# ------------------------------------------------------------------
# Formant filter (the tract)
# ------------------------------------------------------------------

# Bandwidths for F1/F2/F3 (Hz), and the fixed presence resonators
# F4/F5 with their bandwidths. A real tract's upper formants are
# far less pitch-dependent than the vowel-defining three; fixing
# them is the standard reference-synth choice and is what carries
# energy into the 3 to 5 kHz band the harmonic stack never reached.
FORMANT_BANDWIDTHS = (90.0, 110.0, 140.0)
PRESENCE_FORMANTS = ((3400.0, 260.0), (4600.0, 320.0))

_BLOCK = 64


def _resonator_coeffs(freq: float, bw: float, sample_rate: int) -> Tuple[np.ndarray, np.ndarray]:
    """Two-pole resonator, Klatt convention (b0 = 1 - r^2).

    In a cascade, per-stage peak normalization compounds the other
    stages' stopband loss (measured: about 120 dB through five
    stages). The Klatt convention keeps the stages' relative
    formant balance physical (peaks within a few dB of each other);
    formant_filter restores the overall level with one makeup gain
    per call, computed from the cascade's own response.
    """
    freq = min(max(freq, 40.0), sample_rate * 0.46)
    r = math.exp(-math.pi * bw / sample_rate)
    theta = 2 * math.pi * freq / sample_rate
    a = np.array([1.0, -2 * r * math.cos(theta), r * r])
    b = np.array([1.0 - r * r])
    return b, a


def _cascade_gain_at(coeffs: List[Tuple[np.ndarray, np.ndarray]],
                     freq: float, sample_rate: int) -> float:
    """|H(freq)| of the whole cascade, for the makeup gain."""
    w = 2 * math.pi * freq / sample_rate
    gain = 1.0
    for b, a in coeffs:
        re = a[0] + a[1] * math.cos(w) + a[2] * math.cos(2 * w)
        im = -a[1] * math.sin(w) - a[2] * math.sin(2 * w)
        gain *= abs(b[0]) / max(1e-12, math.hypot(re, im))
    return gain


def formant_filter(samples: np.ndarray, track: np.ndarray,
                   sample_rate: int,
                   bandwidths: Tuple[float, ...] = FORMANT_BANDWIDTHS,
                   presence: bool = True) -> np.ndarray:
    """Run excitation through the time-varying formant cascade.

    track: (n, 3) per-sample F1/F2/F3 in Hz (the phonics layer's
    trajectory). Coefficients are re-solved every _BLOCK samples
    from the block's median formants and filter state carries
    across blocks, so the trajectory is continuous. Presence
    resonators (fixed F4/F5) are part of the cascade, not a
    post-effect.
    """
    x = np.asarray(samples, dtype=float)
    n = len(x)
    if n == 0:
        return x.copy()
    track = np.asarray(track, dtype=float)
    n_stages = 3 + (len(PRESENCE_FORMANTS) if presence else 0)
    states: List[Optional[np.ndarray]] = [None] * n_stages
    # One makeup gain per call: the inverse of the cascade's gain at
    # the track's median F1, so the caller's level calibration is
    # stable while the trajectory moves inside the call.
    med_all = np.median(track, axis=0)
    base_coeffs = [_resonator_coeffs(med_all[k], bandwidths[k], sample_rate) for k in range(3)]
    if presence:
        base_coeffs += [_resonator_coeffs(f, bw, sample_rate) for f, bw in PRESENCE_FORMANTS]
    makeup = 1.0 / max(1e-9, _cascade_gain_at(base_coeffs, float(med_all[0]), sample_rate))
    makeup = min(makeup, 1e7)
    y = np.zeros(n)
    for start in range(0, n, _BLOCK):
        end = min(n, start + _BLOCK)
        med = np.median(track[start:end], axis=0)
        coeffs = [_resonator_coeffs(med[k], bandwidths[k], sample_rate) for k in range(3)]
        if presence:
            coeffs += [_resonator_coeffs(f, bw, sample_rate) for f, bw in PRESENCE_FORMANTS]
        out = x[start:end] * makeup
        for s, (b, a) in enumerate(coeffs):
            if states[s] is None:
                states[s] = lfilter_zi(b, a) * out[0]
            out, states[s] = lfilter(b, a, out, zi=states[s])
        y[start:end] = out
    # Radiation characteristic: the lips radiate the derivative of
    # the tract output, a +6 dB/octave rise. Without it the measured
    # spectral tilt of a steady vowel was -8.7 dB/octave against the
    # real voice's -3.0 to -3.9; with it, -2.6. Gain is normalized
    # at 1 kHz so the stage changes shape, not calibration.
    rad = np.diff(y, prepend=y[0]) / (2 * math.sin(math.pi * 1000.0 / sample_rate))
    return rad


def shaped_noise(rng: np.random.RandomState, n: int, sample_rate: int,
                 bumps: List[Tuple[float, float, float]],
                 floor: float = 0.04) -> np.ndarray:
    """White noise with a spectral envelope, built in the frequency
    domain. bumps: (centre Hz, width in octaves, gain). Deterministic
    for a seeded rng. Used for fricatives and bursts, whose identity
    is their noise spectrum.
    """
    if n <= 0:
        return np.zeros(0)
    white = rng.randn(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    env = np.full(len(freqs), floor)
    for centre, width_oct, gain in bumps:
        env = env + gain * np.exp(-0.5 * (np.log2(np.maximum(freqs, 1.0) / centre) / width_oct) ** 2)
    out = np.fft.irfft(spec * env, n)
    peak = np.max(np.abs(out)) + 1e-12
    return out / peak
