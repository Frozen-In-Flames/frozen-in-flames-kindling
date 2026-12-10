"""Sung-expression transforms (V32): measured effects, pinned.

V31 left belt, breathiness, whisper, legato, vibrato quality, and
long-note stability UNPROVEN because the model graph has no input
for them. V32 implements each as a post-model transformation
(kindling/vocals/sung.py). These tests pin the acoustic effect of
each transform on synthetic voiced material (no weights needed)
and, when the artist's model is available, on real renders.
Intelligibility spot-checks against the novel-line set are in
docs/real-audio-measurements.md (V32 section).
"""

import numpy as np
import pytest

from kindling.vocals import LearnedVocalRenderer, phonemize
from kindling.vocals.alignment import align_lyric_line
from kindling.vocals.learned import _f0_track, estimate_f0
from kindling.vocals.sung import (
    band_share,
    belt_transform,
    breathiness_transform,
    build_pitch_contour,
    extend_sustain,
    measure_vibrato,
    periodicity_at,
    spectral_tilt_db_per_octave,
    whisper_transform,
)

SR = 22050


def _voiced(seconds=2.0, f0=150.0):
    """Harmonic stack with formant-ish weighting and an envelope."""
    t = np.arange(int(seconds * SR)) / SR
    x = np.zeros_like(t)
    for harmonic, gain in ((1, 1.0), (2, 0.6), (3, 0.45), (5, 0.25),
                           (8, 0.12), (13, 0.06), (21, 0.03)):
        x += gain * np.sin(2 * np.pi * f0 * harmonic * t)
    env = np.minimum(1.0, t / 0.05) * np.minimum(1.0, (seconds - t) / 0.05)
    return 0.3 * x * env


# ------------------------------------------------------------ belt
def test_belt_identity_at_zero_and_tilt_rises():
    x = _voiced()
    assert np.array_equal(belt_transform(x, SR, 0.0), x)
    base_tilt = spectral_tilt_db_per_octave(x, SR)
    belted = belt_transform(x, SR, 1.0)
    # Presence shelf: tilt moves toward flat by more than 1 dB/oct
    # and the 2 to 5 kHz share at least doubles.
    assert spectral_tilt_db_per_octave(belted, SR) > base_tilt + 1.0
    assert band_share(belted, SR, 2000, 5000) \
        > 2.0 * band_share(x, SR, 2000, 5000)
    # RMS matched: the control is timbre, not loudness.
    assert abs(np.sqrt(np.mean(belted ** 2))
               - np.sqrt(np.mean(x ** 2))) < 0.01


def test_belt_compression_flattens_envelope():
    t = np.arange(2 * SR) / SR
    x = _voiced() * (0.3 + 0.7 * (np.sin(2 * np.pi * 0.5 * t) > 0))
    def dynamics(y):
        w = int(SR * 0.01)
        env = np.sqrt(np.mean(y[:len(y) // w * w].reshape(-1, w) ** 2,
                              axis=1))
        return np.percentile(env, 95) / np.percentile(env, 50)
    assert dynamics(belt_transform(x, SR, 1.0)) < dynamics(x)


# ------------------------------------------------------------ breathiness
def test_breathiness_adds_aspiration_and_dry_removes_it():
    x = _voiced()
    assert np.array_equal(breathiness_transform(x, SR, 0.0), x)
    breathy = breathiness_transform(x, SR, 1.0, seed=7)
    dry = breathiness_transform(x, SR, -1.0, seed=7)
    assert band_share(breathy, SR, 5000, 10000) \
        > band_share(x, SR, 5000, 10000)
    assert band_share(dry, SR, 5000, 10000) \
        < band_share(x, SR, 5000, 10000)
    # Aspiration is noise: periodicity at the pitch lag falls.
    assert periodicity_at(breathy, SR, 150.0) \
        < periodicity_at(x, SR, 150.0)
    # Deterministic under the seed.
    assert np.array_equal(breathy,
                          breathiness_transform(x, SR, 1.0, seed=7))


# ------------------------------------------------------------ whisper
def test_whisper_removes_voicing_keeps_envelope():
    x = _voiced()
    assert np.array_equal(whisper_transform(x, SR, 0.0), x)
    whispered = whisper_transform(x, SR, 1.0, seed=7)
    # Periodicity at the pitch lag collapses...
    assert periodicity_at(whispered, SR, 150.0) \
        < 0.5 * periodicity_at(x, SR, 150.0)
    # ...while the spectral envelope (band shares) is retained
    # within a factor of two in the formant region.
    for lo, hi in ((300, 1000), (1000, 3000)):
        ratio = band_share(whispered, SR, lo, hi) \
            / band_share(x, SR, lo, hi)
        assert 0.4 < ratio < 2.5, (lo, hi, ratio)
    half = whisper_transform(x, SR, 0.5, seed=7)
    assert periodicity_at(whispered, SR, 150.0) \
        < periodicity_at(half, SR, 150.0) \
        < periodicity_at(x, SR, 150.0)


# ------------------------------------------------------------ legato
def test_legato_glides_instead_of_stepping():
    spans = [(0.0, 1.0, 261.63), (1.0, 2.0, 523.25)]
    def max_step(legato):
        contour = build_pitch_contour(spans, 2.0, 2.0, legato, 0, 0)
        ts = np.arange(0.8, 1.4, 0.01)
        cents = np.array([1200 * np.log2(contour(t) / 261.63)
                          for t in ts])
        return np.abs(np.diff(cents)).max(), cents
    step, _ = max_step(0.0)
    glide, cents = max_step(0.7)
    full, _ = max_step(1.0)
    assert step > 1000          # an octave in one 10 ms frame
    assert glide < step / 4     # measured about 149 cents
    assert full < glide
    # The glide still arrives: within 150 cents of target by
    # 150 ms after the boundary at the default legato.
    assert cents[35] > 1050


# ------------------------------------------------------------ vibrato
def test_vibrato_delayed_onset_and_measured_rate():
    contour = build_pitch_contour([(0.0, 6.0, 261.63)], 6.0, 6.0,
                                  legato=0.7, vibrato_rate_hz=5.5,
                                  vibrato_depth_cents=35.0)
    ts = np.arange(0, 6.0, 0.01)
    cents = np.array([1200 * np.log2(contour(t) / 261.63) for t in ts])
    # No vibrato in the first 0.22 s of the note.
    assert np.abs(cents[:22]).max() < 1.0
    # Full depth once established, at the set rate.
    measured = measure_vibrato(cents[100:500], 100.0)
    assert abs(measured["rate_hz"] - 5.5) < 0.3
    assert abs(measured["depth_cents"] - 35.0) < 6.0
    assert measured["regularity"] > 0.9


def test_measure_vibrato_negative_controls():
    # Straight tone with drift: no dominant rate, low regularity.
    t = np.arange(400) / 100.0
    drift = 30.0 * t / t.max()
    measured = measure_vibrato(drift, 100.0)
    assert measured["regularity"] < 0.5
    # Random jitter: depth without regularity.
    rng = np.random.RandomState(3)
    measured = measure_vibrato(rng.randn(400) * 20.0, 100.0)
    assert measured["regularity"] < 0.5


# ------------------------------------------------------------ long notes
def test_extend_sustain_exact_duration_no_click():
    x = _voiced(seconds=1.5, f0=130.0)
    y, info = extend_sustain(x, SR, 4.5, _f0_track)
    assert info is not None
    assert abs(len(y) / SR - 6.0) < 0.01
    # No click: the largest sample step stays within the range the
    # original waveform itself produces.
    assert np.abs(np.diff(y)).max() \
        < 2.0 * np.abs(np.diff(x)).max()
    # Pitch continuity: median F0 of the stretched middle matches.
    middle = y[int(2.0 * SR):int(4.0 * SR)]
    assert abs(1200 * np.log2(estimate_f0(middle, SR) / 130.0)) < 60


def test_extend_sustain_refuses_without_steady_segment():
    rng = np.random.RandomState(1)
    noise = 0.2 * rng.randn(SR)
    y, info = extend_sustain(noise, SR, 2.0, _f0_track)
    assert info is None
    assert np.array_equal(y, noise)


# ------------------------------------------------------------ real renders
def _real_renderer():
    try:
        return LearnedVocalRenderer()
    except Exception as exc:
        pytest.skip(f"learned voice model unavailable: {exc}")


def _line(text, pitch=60, duration_beats=0.9):
    syllables = phonemize(text, "en")
    notes = [{"pitch": pitch, "start_beats": float(i),
              "duration_beats": duration_beats}
             for i in range(len(syllables))]
    line = align_lyric_line(text, notes, language="en")
    line["bpm"] = 120.0
    return line


def test_real_held_note_reaches_six_seconds():
    renderer = _real_renderer()
    line = align_lyric_line(
        "home.", [{"pitch": 60, "start_beats": 0.0,
                   "duration_beats": 12.0}], language="en")
    line["bpm"] = 120.0
    out = renderer.render_line("voice_aries", line, {}, seed=7)
    meta = out["metadata"]
    assert meta["target_duration_s"] == 6.0
    # V31 rendered 3.90 s against this span and reported the
    # shortfall; V32 lands on the span by sustain extension.
    assert abs(meta["rendered_duration_s"] - 6.0) < 0.05
    assert meta["sustain_extension"] is not None
    mono = out["audio"]["samples"][:, 0]
    f0 = estimate_f0(mono, 48000)
    assert abs(1200 * np.log2(f0 / 261.63)) < 100


def test_real_vibrato_measured_on_held_note():
    renderer = _real_renderer()
    line = align_lyric_line(
        "home.", [{"pitch": 60, "start_beats": 0.0,
                   "duration_beats": 12.0}], language="en")
    line["bpm"] = 120.0
    out = renderer.render_line("voice_aries", line, {}, seed=7)
    mono = out["audio"]["samples"][:, 0]
    idx = np.where(np.abs(mono) > 1e-4)[0]
    seg = mono[idx[0]:idx[-1] + 1]
    f0s, hop = _f0_track(seg, 48000)
    cents = np.array([1200 * np.log2(f / 261.63) if f > 0 else np.nan
                      for f in f0s])
    middle = cents[int(1.0 / hop):int(5.0 / hop)]
    middle = middle[~np.isnan(middle)]
    measured = measure_vibrato(middle, 1.0 / hop)
    # Set 5.5 Hz / 35 cents; measured on the render at V32 as
    # 5.5 Hz / about 34 cents with regularity above 0.99.
    assert abs(measured["rate_hz"] - 5.5) < 0.6
    assert 20.0 < measured["depth_cents"] < 55.0
    assert measured["regularity"] > 0.6


def test_real_expression_controls_honored():
    renderer = _real_renderer()
    line = _line("Music carries memory farther than the road "
                 "can travel.")
    base = renderer.render_line("voice_aries", line, {}, seed=7)
    belted = renderer.render_line("voice_aries", line,
                                  {"belt": 0.8}, seed=7)
    whispered = renderer.render_line("voice_aries", line,
                                     {"whisper": 1.0}, seed=7)
    for out in (belted, whispered):
        warnings = " ".join(out["metadata"]["warnings"])
        assert "not honored" not in warnings
    assert belted["metadata"]["expression"]["belt"] == 0.8
    base_mono = base["audio"]["samples"][:, 0]
    belt_mono = belted["audio"]["samples"][:, 0]
    assert band_share(belt_mono, 48000, 2000, 5000) \
        > band_share(base_mono, 48000, 2000, 5000)
    assert periodicity_at(whispered["audio"]["samples"][:, 0],
                          48000, 261.63) \
        < periodicity_at(base_mono, 48000, 261.63)
