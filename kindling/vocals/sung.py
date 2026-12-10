"""Sung-expression transforms for the learned renderer (V32).

V31 drove the owner's trained speech model at musical timing and
pitch and left belt, breathiness, whisper, legato, vibrato quality,
sung timbre, and long-note stability UNPROVEN: the exported graph
has no input for any of them. V32 works that list from the control
surface that does exist. Every transform here is a real, measured
signal transformation applied after the model (and after the
TD-PSOLA pitch contour where order matters), never a renamed
no-op:

* belt: presence-shelf spectral lift plus envelope compression,
  RMS-matched so the control is timbre and pressed intensity, not
  loudness. Measured effect: spectral tilt rises toward flat and
  the 2 to 5 kHz energy share multiplies.
* breathiness: aspiration noise band-shaped to 0.7 to 7.5 kHz and
  gated by the voice's own envelope, mixed relative to the
  control's default (the model's own aspiration is the baseline;
  below the default the aspiration band is attenuated instead).
  Measured effect: high-band share rises and periodicity falls.
* whisper: phase-randomized resynthesis. Each frame keeps its
  magnitude spectrum (the formant envelope that carries the words)
  and loses its phase coherence (the voicing), with a slight
  upward tilt because a whisper has no low harmonic stack.
  Measured effect: periodicity at the pitch lag collapses while
  the spectral envelope is retained.
* legato: the pitch contour glides between note targets in the
  log-frequency domain with a time constant set by the control,
  instead of stepping. Measured effect: the largest frame-to-frame
  pitch change at a note boundary falls with the control.
* vibrato: delayed onset per note (a held note earns its vibrato;
  a short note stays nearly straight, as sung), then a ramp to
  full depth. Rate and depth are the control's, in the usual sung
  ranges by default (5.5 Hz, 35 cents).
* long notes: when the length-scale fit clamps and the line
  renders short of its musical span, the steady vowel segment is
  stretched by TD-PSOLA grain repetition inside the vowel, so
  onset and coda survive and the held note reaches its span.
  Measured effect: duration lands on target with no click at the
  joins and pitch continuity across them. (Chunk looping was
  tried first and rejected on measurement: repeating a short
  chunk stamps its repetition rate onto the envelope.)

Intelligibility of each transform is spot-checked against the
V31 novel-line set in docs/real-audio-measurements.md (V32
section); the acoustic effects are pinned in tests/test_sung.py.
What these transforms cannot do is also stated there: they shape
a speech model's output, they do not give it a singer's formant
tuning or register behavior, and sung timbre as a listening
judgment remains open.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np


# ------------------------------------------------------------ utilities
def _fft_shape(x: np.ndarray, sr: int,
               gain_fn: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    n = len(x)
    if n == 0:
        return x
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    return np.fft.irfft(spec * gain_fn(freqs), n)


def _envelope(x: np.ndarray, sr: int, ms: float = 25.0) -> np.ndarray:
    w = max(1, int(sr * ms / 1000.0))
    return np.sqrt(np.convolve(x ** 2, np.ones(w) / w, mode="same") + 1e-12)


def _rms_match(y: np.ndarray, reference: np.ndarray) -> np.ndarray:
    denom = float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0
    if denom <= 1e-12:
        return y
    return y * (float(np.sqrt(np.mean(reference ** 2))) / denom)


def spectral_tilt_db_per_octave(x: np.ndarray, sr: int) -> float:
    """Log-power slope over octave bands, 300 Hz to 4.8 kHz."""
    x = np.asarray(x, dtype=float)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    pts = []
    for centre in (300, 600, 1200, 2400, 4800):
        mask = (freqs >= centre / 1.414) & (freqs < centre * 1.414)
        pts.append((math.log2(centre),
                    10.0 * math.log10(float(spec[mask].mean()) + 1e-20)))
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    return float(np.polyfit(xs, ys, 1)[0])


def band_share(x: np.ndarray, sr: int, lo: float, hi: float) -> float:
    """Share of total (50 Hz to Nyquist) energy inside [lo, hi)."""
    x = np.asarray(x, dtype=float)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    total = spec[(freqs >= 50) & (freqs < sr / 2)].sum()
    if total <= 0:
        return 0.0
    return float(spec[(freqs >= lo) & (freqs < hi)].sum() / total)


def periodicity_at(x: np.ndarray, sr: int, f0_hz: float) -> float:
    """Mean normalized autocorrelation at the expected pitch lag.

    Unlike a max-over-lags peak, this reads near zero on noise: it
    measures voicing at the pitch the contour asked for.
    """
    if f0_hz <= 0:
        return 0.0
    lag = int(round(sr / f0_hz))
    win = int(0.04 * sr)
    hop = int(0.01 * sr)
    values = []
    for start in range(0, max(1, len(x) - win), hop):
        frame = np.asarray(x[start:start + win], dtype=float)
        if len(frame) < win:
            break
        frame = frame - frame.mean()
        if np.sqrt(np.mean(frame ** 2)) < 0.01:
            continue
        corr = np.correlate(frame, frame, mode="full")[len(frame) - 1:]
        corr = corr / (corr[0] + 1e-12)
        if lag < len(corr):
            values.append(corr[lag])
    return float(np.mean(values)) if values else 0.0


# ------------------------------------------------------------ belt
def belt_transform(x: np.ndarray, sr: int, amount: float) -> np.ndarray:
    """Pressed, brighter phonation: presence shelf + compression.

    amount 0 is the identity. RMS is matched to the input so the
    measured effect is spectral balance and envelope shape.
    """
    x = np.asarray(x, dtype=float)
    if amount <= 0 or len(x) == 0:
        return x

    def gain(freqs: np.ndarray) -> np.ndarray:
        db = np.zeros_like(freqs)
        rise = (freqs > 800) & (freqs < 3500)
        db[rise] = 9.0 * amount * (np.log2(freqs[rise] / 800.0)
                                   / math.log2(3500.0 / 800.0))
        hold = (freqs >= 3500) & (freqs < 8000)
        db[hold] = 9.0 * amount
        fall = freqs >= 8000
        db[fall] = 9.0 * amount * np.maximum(
            0.0, 1.0 - np.log2(freqs[fall] / 8000.0) / 2.0)
        db[freqs < 150] -= 3.0 * amount
        return 10.0 ** (db / 20.0)

    y = _fft_shape(x, sr, gain)
    env = _envelope(y, sr, ms=30.0)
    voiced = env[env > 0.01]
    if len(voiced):
        ref = float(np.percentile(voiced, 90))
        lift = np.clip((ref / np.maximum(env, 1e-6)) ** (0.35 * amount),
                       1.0, 3.0)
        lift = np.where(env > 0.005, lift, 1.0)
        y = y * lift
    return _rms_match(y, x)


# ------------------------------------------------------------ breathiness
def breathiness_transform(x: np.ndarray, sr: int, amount: float,
                          seed: int = 7) -> np.ndarray:
    """Aspiration relative to the model's own baseline.

    amount in [-1, 1]: positive mixes envelope-gated aspiration
    noise (0.7 to 7.5 kHz) into the voiced signal; negative
    attenuates the aspiration band for a drier tone. Zero is the
    identity, which is where the control's default sits.
    """
    x = np.asarray(x, dtype=float)
    if amount == 0 or len(x) == 0:
        return x
    if amount < 0:
        dry = -amount

        def gain(freqs: np.ndarray) -> np.ndarray:
            db = np.zeros_like(freqs)
            mask = freqs > 4000
            db[mask] = -6.0 * dry * np.minimum(
                1.0, np.log2(freqs[mask] / 4000.0))
            return 10.0 ** (db / 20.0)

        return _fft_shape(x, sr, gain)
    rng = np.random.RandomState(seed)
    noise = rng.randn(len(x))

    def bandpass(freqs: np.ndarray) -> np.ndarray:
        g = np.zeros_like(freqs)
        mask = (freqs > 700) & (freqs < 7500)
        g[mask] = np.sin(np.pi * (np.log2(freqs[mask] / 700.0)
                                  / math.log2(7500.0 / 700.0))) ** 0.5
        return g

    noise = _fft_shape(noise, sr, bandpass)
    env = _envelope(x, sr)
    gate = np.clip(env / (float(np.percentile(env, 90)) + 1e-12),
                   0.0, 1.0) ** 0.7
    noise = _rms_match(noise * gate, x)
    return _rms_match(x + noise * 0.22 * amount, x)


# ------------------------------------------------------------ whisper
def whisper_transform(x: np.ndarray, sr: int, amount: float,
                      seed: int = 7) -> np.ndarray:
    """Unvoiced resynthesis: formant envelope kept, voicing removed.

    Phase randomization per STFT frame destroys pitch periodicity
    while retaining each frame's magnitude spectrum, which is the
    acoustic structure of a whisper. amount blends against the
    voiced original; 1 is fully unvoiced. RMS matched.
    """
    x = np.asarray(x, dtype=float)
    if amount <= 0 or len(x) == 0:
        return x
    rng = np.random.RandomState(seed + 101)
    win, hop = 1024, 256
    window = np.hanning(win)
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    tilt = 0.4 + 0.6 * np.minimum(1.0, freqs / 1500.0)
    y = np.zeros(len(x) + win)
    norm = np.zeros(len(x) + win)
    for start in range(0, len(x), hop):
        frame = np.zeros(win)
        seg = x[start:start + win]
        frame[:len(seg)] = seg
        mag = np.abs(np.fft.rfft(frame * window))
        # Cepstral liftering: keep the slow spectral envelope (the
        # formants) and discard the harmonic comb (the voicing).
        # Phase randomization alone leaves the comb in the
        # magnitude, and periodicity at the pitch lag survives it,
        # measured at V32.
        log_mag = np.log(mag + 1e-8)
        cepstrum = np.fft.irfft(log_mag, win)
        lifter = np.zeros(win)
        keep = 24
        lifter[:keep] = 1.0
        lifter[-keep + 1:] = 1.0
        envelope = np.exp(np.fft.rfft(cepstrum * lifter).real)
        mag = envelope * tilt
        phase = rng.uniform(-np.pi, np.pi, len(mag))
        noise_frame = np.fft.irfft(mag * np.exp(1j * phase), win)
        y[start:start + win] += noise_frame * window
        norm[start:start + win] += window ** 2
    y = y[:len(x)] / np.maximum(norm[:len(x)], 1e-6)
    y = _rms_match(y, x)
    return _rms_match((1.0 - amount) * x + amount * y, x)


# ------------------------------------------------------------ pitch contour
def build_pitch_contour(note_spans: List[Tuple[float, float, float]],
                        target_s: float, rendered_s: float,
                        legato: float, vibrato_rate_hz: float,
                        vibrato_depth_cents: float,
                        ) -> Callable[[float], float]:
    """Melody contour in render time: legato glide plus vibrato.

    note_spans are (start_s, end_s, freq_hz) in musical time; render
    time maps onto musical time proportionally, as in V31. The
    target pitch is smoothed in the log-frequency domain with a
    one-pole time constant of legato * 0.10 s (legato 0 steps
    between notes, legato 1 glides over roughly 0.3 s). Vibrato
    starts after a 0.22 s delay inside each note and ramps to full
    depth over 0.35 s, so held notes sing with vibrato and short
    notes stay nearly straight.
    """
    if not note_spans:
        return lambda t: 0.0
    scale = (rendered_s / target_s) if target_s > 0 else 1.0
    # Sample the stepwise target in cents at 200 Hz and smooth it.
    duration = max(rendered_s, note_spans[-1][1] * scale) + 0.05
    rate = 200.0
    n = int(duration * rate) + 1
    cents = np.zeros(n)
    for i in range(n):
        musical_t = (i / rate) / scale if scale else i / rate
        freq = note_spans[-1][2]
        for span_start, span_end, span_freq in note_spans:
            if span_start <= musical_t < span_end:
                freq = span_freq
                break
        cents[i] = 1200.0 * math.log2(freq / 440.0)
    tau = max(0.002, legato * 0.10)
    alpha = 1.0 - math.exp(-1.0 / (rate * tau))
    smoothed = np.empty(n)
    acc = cents[0]
    for i in range(n):
        acc += alpha * (cents[i] - acc)
        smoothed[i] = acc
    # Note starts in render time, for the vibrato delay.
    note_starts = [span[0] * scale for span in note_spans]

    def target_hz(t: float) -> float:
        idx = min(n - 1, max(0, int(t * rate)))
        value = smoothed[idx]
        if vibrato_rate_hz > 0 and vibrato_depth_cents > 0:
            start = 0.0
            for candidate in note_starts:
                if candidate <= t:
                    start = candidate
                else:
                    break
            into_note = t - start
            ramp = min(1.0, max(0.0, (into_note - 0.22) / 0.35))
            if ramp > 0:
                value += (math.sin(2.0 * math.pi * vibrato_rate_hz * t)
                          * vibrato_depth_cents * ramp)
        return 440.0 * (2.0 ** (value / 1200.0))

    return target_hz


def measure_vibrato(cents_series: np.ndarray, frame_rate_hz: float,
                    ) -> Dict[str, float]:
    """Rate, depth, and regularity of a pitch-deviation series.

    cents_series is F0 deviation in cents at frame_rate_hz, already
    restricted to voiced frames of a held note. Regularity is the
    share of spectral power at the dominant rate: a clean vibrato
    concentrates its power there, drift and jitter do not.
    """
    x = np.asarray(cents_series, dtype=float)
    if len(x) < 16:
        return {"rate_hz": 0.0, "depth_cents": 0.0, "regularity": 0.0}
    x = x - np.mean(x)
    # Remove linear drift so the spectrum reads the oscillation.
    t = np.arange(len(x)) / frame_rate_hz
    slope, intercept = np.polyfit(t, x, 1)
    x = x - (slope * t + intercept)
    depth = float((np.percentile(x, 95) - np.percentile(x, 5)) / 2.0)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / frame_rate_hz)
    band = (freqs >= 3.0) & (freqs <= 9.0)
    if not band.any() or spec[band].sum() <= 0:
        return {"rate_hz": 0.0, "depth_cents": depth, "regularity": 0.0}
    peak = int(np.argmax(spec[band]))
    rate = float(freqs[band][peak])
    total = float(spec[(freqs >= 0.5) & (freqs <= 12.0)].sum())
    near = float(spec[(freqs >= rate - 0.5) & (freqs <= rate + 0.5)].sum())
    return {"rate_hz": rate, "depth_cents": depth,
            "regularity": near / total if total > 0 else 0.0}


# ------------------------------------------------------------ long notes
def extend_sustain(x: np.ndarray, sr: int, needed_s: float,
                   f0_track: Callable[[np.ndarray, int],
                                      Tuple[np.ndarray, float]],
                   ) -> Tuple[np.ndarray, Optional[Dict[str, Any]]]:
    """Extend a held vowel by TD-PSOLA stretch of its steady part.

    Finds the longest steady voiced run and stretches the trimmed
    region inside it by grain repetition at the pitch period, so
    the onset and the coda keep their original shape and the total
    duration grows by exactly needed_s. Returns the original
    audio and None when no steady segment exists to stretch: the
    caller then reports the shortfall instead of faking it.
    """
    x = np.asarray(x, dtype=float)
    needed = int(round(needed_s * sr))
    if needed <= 0 or len(x) < int(0.2 * sr):
        return x, None
    f0s, hop_s = f0_track(x, sr)
    env = _envelope(x, sr, ms=10.0)
    frame_env = np.array([
        env[min(len(env) - 1, int(i * hop_s * sr))]
        for i in range(len(f0s))])
    steady = (f0s > 0) & (frame_env > 0.35 * float(frame_env.max()))
    # Longest steady run, in frames.
    best_start, best_len, run_start = 0, 0, None
    for i, flag in enumerate(list(steady) + [False]):
        if flag and run_start is None:
            run_start = i
        if not flag and run_start is not None:
            if i - run_start > best_len:
                best_start, best_len = run_start, i - run_start
            run_start = None
    if best_len * hop_s < 0.18:
        return x, None
    run_f0 = f0s[best_start:best_start + best_len]
    run_f0 = run_f0[run_f0 > 0]
    if not len(run_f0):
        return x, None
    f0_med = float(np.median(run_f0))
    period = max(8, int(round(sr / f0_med)))
    run_start_s = best_start * hop_s
    run_end_s = (best_start + best_len) * hop_s
    # Stretch region: the steady run trimmed at both ends so the
    # vowel identity is established before the stretch and the
    # release into the coda stays original.
    trim = min(0.04, 0.2 * (run_end_s - run_start_s))
    region_start = int((run_start_s + trim) * sr)
    region_end = int((run_end_s - trim) * sr)
    region = x[region_start:region_end]
    if len(region) < 8 * period:
        return x, None
    # TD-PSOLA duration stretch of the region: grains of two pitch
    # periods, synthesis spacing one period (pitch unchanged),
    # analysis position advancing slowly through the region. Grain
    # repetition is period-synchronous, so unlike chunk looping it
    # stamps no low repetition rate onto the held note (measured
    # at V32: looping a 0.146 s chunk modulated the envelope at
    # about 8 Hz and read as false vibrato).
    target_len = len(region) + needed
    grain_len = 2 * period
    window = np.hanning(grain_len)
    stretched = np.zeros(target_len + grain_len)
    norm = np.zeros(target_len + grain_len)
    n_grains = int(target_len // period) + 1
    prev_grain: Optional[np.ndarray] = None
    for g in range(n_grains):
        synth_centre = g * period
        frac = synth_centre / max(1, target_len)
        # Dwell in the middle of the region: the analysis position
        # moves slowly through the vowel's steadiest part and
        # faster at the edges, so the held vowel keeps its timbre
        # instead of darkening toward the coda posture across the
        # whole note (measured spectral-centroid drift at V32).
        dwell = frac + 0.75 * math.sin(2.0 * math.pi * frac) \
            / (2.0 * math.pi)
        analysis_centre = int(dwell * (len(region) - 1))
        if prev_grain is not None:
            # WSOLA alignment: shift the analysis centre within
            # half a period to maximize correlation with the
            # previous grain's overlap, so grains add in phase
            # without the centre jumping between local peaks
            # (peak snapping measured as click-sized sample steps;
            # no alignment measured as roughness that broke the
            # vibrato regularity reading).
            reference = prev_grain[period:]
            best_offset, best_corr = 0, None
            for offset in range(-period // 2, period // 2, 2):
                start = analysis_centre + offset - grain_len // 2
                candidate = np.zeros(period)
                glo = max(0, start)
                ghi = min(len(region), start + period)
                if ghi > glo:
                    candidate[glo - start:glo - start + (ghi - glo)] = \
                        region[glo:ghi]
                corr = float(np.dot(candidate, reference))
                if best_corr is None or corr > best_corr:
                    best_offset, best_corr = offset, corr
            analysis_centre += best_offset
        grain = np.zeros(grain_len)
        s0 = analysis_centre - grain_len // 2
        glo, ghi = max(0, s0), min(len(region), s0 + grain_len)
        grain[glo - s0:glo - s0 + (ghi - glo)] = region[glo:ghi]
        prev_grain = grain
        d0 = synth_centre - grain_len // 2 + period
        stretched[d0:d0 + grain_len] += grain * window
        norm[d0:d0 + grain_len] += window
    stretched = stretched[period:period + target_len]
    norm = norm[period:period + target_len]
    mask = norm > 0.2
    stretched[mask] = stretched[mask] / np.maximum(norm[mask], 0.2)
    # Match the region's RMS so the held vowel neither swells nor
    # fades against its own onset and coda.
    stretched = _rms_match(stretched, region)
    # Splice: head and tail keep their original shape; short
    # crossfades at both joins. Total length grows by `needed`.
    overlap = min(int(0.015 * sr), len(region) // 4)
    y = np.concatenate([x[:region_start], stretched, x[region_end:]])
    if overlap > 0:
        fade = np.linspace(0.0, 1.0, overlap)
        join1 = region_start
        y[join1:join1 + overlap] = (
            x[region_start:region_start + overlap] * (1.0 - fade)
            + stretched[:overlap] * fade)
        join2 = region_start + target_len
        y[join2 - overlap:join2] = (
            stretched[target_len - overlap:target_len] * (1.0 - fade)
            + x[region_end - overlap:region_end] * fade)
    info = {
        "method": "td-psola stretch of the steady vowel segment",
        "steady_start_s": round(float(run_start_s), 3),
        "steady_end_s": round(float(run_end_s), 3),
        "stretch_region_s": round(float(len(region) / sr), 3),
        "stretch_factor": round(float(target_len / len(region)), 2),
        "f0_median_hz": round(f0_med, 1),
        "extended_by_s": round(float(needed / sr), 3),
    }
    return y, info
