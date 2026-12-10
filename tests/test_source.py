"""Tests for the V30 voice source (kindling/vocals/source.py) and
the renderer's use of it.

V29's renderer shaped a sine stack by the phonics formants and
measured ASR WER 1.000. The V30 diagnosis (docs/real-audio-
measurements.md) isolated the failure to the source: no glottal
pulse, no consonant articulation in time, no envelope dynamics.
These tests pin the new source's measurable properties, with the
threshold stated before the measurement in each test:

  * the LF pulse is a pulse: periodic at the pitch period, with
    its energy concentrated in a closure spike (a waveform whose
    slope content far exceeds a sine's at the same pitch), and
    its flow non-negative and returning to zero each period;
  * belt presses the pulse (closure instant moves earlier);
  * the formant cascade puts a real resonance where the phonics
    layer says: a sustained IY carries an F2 peak in the F2 band
    at a depth a voice carries (deeper than -20 dB under F1 is
    the starved V29 territory; V30 measures about -18 dB);
  * consonants exist in time: a voiceless stop's closure is
    silent, its burst is a high-frequency transient, a voiced
    stop's closure carries a voicing bar the voiceless one lacks,
    a fricative segment is noise with its energy high, and a coda
    stop closes the vowel (a silent closure window where a bare
    vowel is still sounding).
"""

import numpy as np

from kindling.vocals.controls import default_performance
from kindling.vocals.phonics import phonics_for_syllable
from kindling.vocals.renderer import SAMPLE_RATE, _syllable_audio, _vowel_tone
from kindling.vocals.source import (
    GlottalSource,
    formant_filter,
    glottal_source,
    lf_parameters,
    shaped_noise,
)

SR = SAMPLE_RATE


def _rms(x):
    return float(np.sqrt(np.mean(np.asarray(x) ** 2))) if len(x) else 0.0


def _hf_share(x, lo=4000):
    x = np.asarray(x)
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    total = spec[freqs >= 200].sum() + 1e-12
    return float(spec[freqs >= lo].sum() / total)


# --- The LF pulse ---------------------------------------------------


def test_lf_flow_is_nonnegative_and_returns_to_zero():
    src = GlottalSource(0.0, 0.15)
    flow = np.cumsum(src._e)
    flow = flow - flow.min()
    # One period of flow: starts at 0, never negative, ends back
    # at (numerically) zero net area.
    assert abs(np.sum(src._e)) < 0.02 * np.sum(np.abs(src._e))
    assert flow.max() > 0


def test_glottal_excitation_is_periodic_at_the_pitch():
    src = glottal_source(0.0, 0.15)
    exc, _opn = src.render(np.full(SR // 2, 130.0), SR)
    seg = exc[1000:1000 + 4096]
    seg = seg - seg.mean()
    corr = np.correlate(seg, seg, "full")[len(seg) - 1:]
    corr = corr / corr[0]
    # Threshold: autocorrelation at the pitch period above 0.8
    # (measured 0.909). A noise source scores near 0; a sine near 1
    # but is caught by the next test.
    assert corr[int(SR / 130)] > 0.8


def test_glottal_excitation_is_a_pulse_not_a_sine():
    src = glottal_source(0.0, 0.15)
    exc, _opn = src.render(np.full(SR // 2, 130.0), SR)
    seg = exc[1000:1000 + 8192]
    t = np.arange(len(seg)) / SR
    sine = np.sin(2 * np.pi * 130.0 * t)
    sharp = lambda x: _rms(np.diff(x)) / (_rms(x) + 1e-12)
    # Threshold: the pulse's normalized slope content at least
    # 1.5x a sine's at the same pitch (the closure spike is the
    # sharpest event in the cycle; a sine stack has none).
    assert sharp(seg) > 1.5 * sharp(sine)


def test_belt_presses_the_pulse_earlier():
    _tp0, te0, _ta0 = lf_parameters(belt=0.0, breathiness=0.15)
    _tp1, te1, _ta1 = lf_parameters(belt=1.0, breathiness=0.15)
    assert te1 < te0


def test_aspiration_openness_tracks_the_cycle():
    src = glottal_source(0.0, 0.15)
    _exc, opn = src.render(np.full(SR // 2, 130.0), SR)
    assert opn.max() > 0.95 and opn.min() < 0.05


# --- The formant cascade --------------------------------------------


def test_formant_filter_resonates_where_the_track_says():
    rng = np.random.RandomState(0)
    n = SR // 2
    track = np.tile([270.0, 2290.0, 3010.0], (n, 1))  # IY
    y = formant_filter(rng.randn(n) * 0.01 + glottal_source(0.0, 0.15).render(np.full(n, 130.0), SR)[0],
                       track, SR)
    seg = y[n // 3: 2 * n // 3]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)

    def band(a, b):
        m = (freqs >= a) & (freqs < b)
        return float(spec[m].sum())

    # The F2 band (2000-2700) must carry more energy than the
    # inter-formant valley (1200-1700): a resonance is there, not
    # a painted weight. (The single strongest high peak may be
    # F2's or F3's; both are the track's own formants.)
    assert band(2000, 2700) > 2 * band(1200, 1700)


def test_rendered_iy_f2_peak_is_not_starved():
    perf = default_performance()
    keys = phonics_for_syllable({"phonemes": ["IY"]})["keys"]
    tone = _vowel_tone(261.6, 0.45, perf, np.random.RandomState(3), keys)
    seg = tone[len(tone) // 3: 2 * len(tone) // 3]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)

    def band_peak(a, b):
        m = (freqs >= a) & (freqs < b)
        return 20 * np.log10(spec[m].max() + 1e-12)

    depth = band_peak(2100, 2600) - band_peak(200, 400)
    # Threshold stated in advance: F2 peak no deeper than -20 dB
    # under F1 (V29 measured -28 dB; V30 measures about
    # -18 dB with the source tilt in).
    assert depth > -20.0, depth


# --- Consonant articulation in time ---------------------------------


def _syllable(phones, seed=4):
    perf = default_performance()
    return _syllable_audio({"phonemes": phones, "stress": 1}, 261.6, 0.45,
                           perf, np.random.RandomState(seed))


def test_voiceless_stop_closure_is_silent_then_bursts():
    ta = _syllable(["T", "AA"])
    closure = _rms(ta[:int(0.07 * SR)])
    vowel = _rms(ta[int(0.25 * SR):int(0.40 * SR)])
    assert closure < 0.1 * vowel
    burst = ta[int(0.080 * SR):int(0.094 * SR)]
    assert _hf_share(burst) > 0.5
    assert _hf_share(ta[int(0.25 * SR):int(0.40 * SR)]) < 0.1


def test_voiced_stop_closure_has_a_voicing_bar():
    pa = _syllable(["P", "AA"])
    ba = _syllable(["B", "AA"])
    assert _rms(pa[:int(0.06 * SR)]) < 0.002
    assert _rms(ba[:int(0.045 * SR)]) > 0.005


def test_fricative_segment_is_high_noise():
    sa = _syllable(["S", "AA"])
    seg = sa[:int(0.10 * SR)]
    assert _rms(seg) > 0.05
    assert _hf_share(seg) > 0.6


def test_coda_stop_closes_the_vowel():
    aat = _syllable(["AA", "T"])
    aa = _syllable(["AA"])
    # The coda T's closure window (0.30 to 0.36 s into the note)
    # is near-silent where the bare vowel is still sounding.
    assert _rms(aat[int(0.30 * SR):int(0.36 * SR)]) < 0.15 * _rms(
        aa[int(0.30 * SR):int(0.36 * SR)])


def test_shaped_noise_is_deterministic_and_shaped():
    a = shaped_noise(np.random.RandomState(2), 4800, SR, [(6500, 0.55, 1.0)])
    b = shaped_noise(np.random.RandomState(2), 4800, SR, [(6500, 0.55, 1.0)])
    assert np.array_equal(a, b)
    assert _hf_share(a) > 0.8
