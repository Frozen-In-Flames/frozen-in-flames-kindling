"""Harmonic paradigm tests (V33).

The contract pinned here: paradigms are named rules over diatonic
step space, so a third above the lead is major or minor as the key
dictates; every paradigm's voices stay in scale (octave doubling
excepted by design, since it is pitch-exact); chromatic lead notes
snap and the snap is reported; the chord-tone paradigm follows a
progression with smallest-leap voice leading; the chromatic-shift
negative control measures worse on scale membership than any
paradigm, proving the metrics discriminate; and both renderers
honor the harmony spec with stems, level, and pan in the metadata.
"""

import math

import numpy as np
import pytest

from kindling.vocals import (
    PARADIGM_NAMES,
    ReferenceVocalRenderer,
    Scale,
    apply_paradigm,
    chromatic_parallel,
    consonance_metrics,
    phonemize,
    resolve_harmony_spec,
)
from kindling.vocals.alignment import align_lyric_line
from kindling.vocals.controls import validate_performance
from kindling.vocals.learned import estimate_f0

C_MAJOR_SCALE = [60, 62, 64, 65, 67, 69, 71, 72]
A_MINOR_SCALE = [57, 59, 60, 62, 64, 65, 67, 69]
PROGRESSION = [{"degree": 1, "span_notes": 4},
               {"degree": 5, "span_notes": 4}]


def _apply(name, lead=C_MAJOR_SCALE, tonic=60, mode="major", **kw):
    if name == "chord_tone":
        kw.setdefault("progression", PROGRESSION)
    return apply_paradigm(name, lead, Scale(tonic, mode), **kw)


# ------------------------------------------------------------ scale math
def test_scale_step_space_round_trips():
    scale = Scale(60, "major")
    assert [scale.pitch_at_step(s) for s in range(8)] == C_MAJOR_SCALE
    assert scale.pitch_at_step(-1) == 59  # degree below the tonic
    assert scale.pitch_at_step(7) == 72
    for pitch in C_MAJOR_SCALE:
        step, snapped, offset = scale.step_of(pitch)
        assert snapped == pitch and offset == 0
        assert scale.pitch_at_step(step) == pitch


def test_scale_rejects_unknown_mode():
    with pytest.raises(ValueError):
        Scale(60, "locrian-ish")


def test_chromatic_lead_snaps_down_on_ties_and_reports():
    result = _apply("diatonic_third", lead=[60, 61, 66], voice_count=1)
    # 61 is equidistant from 60 and 62: snaps down to the tonic,
    # so its third is E. 66 snaps to 65, third is A.
    assert result["voices"][0] == [64, 64, 69]
    snapped = result["chromatic_lead_notes_snapped"]
    assert [s["note_index"] for s in snapped] == [1, 2]
    assert all(s["offset"] == 1 for s in snapped)


# ------------------------------------------------------------ paradigms
def test_diatonic_third_is_major_or_minor_as_key_dictates():
    major = _apply("diatonic_third", voice_count=1)
    assert major["voices"][0] == [64, 65, 67, 69, 71, 72, 74, 76]
    assert major["intervals_semitones"][0] == [4, 3, 3, 4, 4, 3, 3, 4]
    minor = _apply("diatonic_third", lead=A_MINOR_SCALE, tonic=57,
                   mode="natural_minor", voice_count=1)
    assert minor["voices"][0] == [60, 62, 64, 65, 67, 69, 71, 72]
    assert minor["intervals_semitones"][0] == [3, 3, 4, 3, 3, 4, 4, 3]


def test_diatonic_sixth_spacing():
    result = _apply("diatonic_sixth")
    assert result["voices"][0][0] == 52   # sixth below middle C
    assert result["voices"][1][0] == 69   # sixth above
    assert result["consonance"]["consonant_fraction"] == 1.0


def test_octave_double_is_pitch_exact_even_chromatic():
    result = _apply("octave_double", lead=[60, 61, 66])
    assert result["voices"] == [[72, 73, 78], [48, 49, 54]]


def test_fifth_pedal_stands_still_under_moving_lead():
    result = _apply("fifth_pedal")
    assert result["voices"][0] == [55] * 8   # dominant pedal, G below
    assert result["voices"][1] == [48] * 8   # tonic pedal below it
    assert max(result["voices"][0]) < min(C_MAJOR_SCALE)


def test_chord_tone_follows_progression_with_small_leaps():
    result = _apply("chord_tone")
    above, below = result["voices"]
    # I chord (C E G) for four notes, V chord (G B D) for four.
    assert above == [64, 64, 67, 67, 71, 71, 74, 74]
    assert below == [55, 55, 55, 55, 55, 59, 59, 62]
    # Voice leading: no leap larger than a third inside a voice,
    # common tones held where the chord allows.
    for voice in result["voices"]:
        leaps = [abs(b - a) for a, b in zip(voice, voice[1:])]
        assert max(leaps) <= 4
    # Never unison with the lead, never crossed to the wrong side.
    assert all(h > lead for h, lead in zip(above, C_MAJOR_SCALE))
    assert all(h < lead for h, lead in zip(below, C_MAJOR_SCALE))


def test_chord_tone_needs_progression_and_cycles_short_ones():
    with pytest.raises(ValueError):
        apply_paradigm("chord_tone", C_MAJOR_SCALE, Scale(60, "major"))
    result = apply_paradigm("chord_tone", C_MAJOR_SCALE, Scale(60, "major"),
                            progression=[{"degree": 1}], voice_count=1)
    assert len(result["voices"][0]) == len(C_MAJOR_SCALE)


def test_contrary_motion_mirrors_around_tonic():
    result = _apply("contrary_motion", voice_count=1)
    assert result["voices"][0] == [60, 59, 57, 55, 53, 52, 50, 48]
    # Lead rises every step; harmony falls every step.
    voice = result["voices"][0]
    assert all(b < a for a, b in zip(voice, voice[1:]))


def test_quartal_stack_is_fourths_and_scores_as_such():
    result = _apply("quartal_stack", voice_count=2)
    assert result["voices"][0][0] == 65   # fourth above C
    assert result["voices"][1][0] == 71   # another fourth
    # Fourths against the lead count dissonant in the metric; the
    # paradigm is in scale and the record says both.
    assert result["consonance"]["scale_membership_fraction"] == 1.0
    assert result["consonance"]["consonant_fraction"] < 0.5


def test_every_paradigm_stays_in_scale_in_major_and_minor():
    for name in PARADIGM_NAMES:
        if name == "octave_double":
            continue  # pitch-exact by design, pinned above
        for lead, tonic, mode in [(C_MAJOR_SCALE, 60, "major"),
                                  (A_MINOR_SCALE, 57, "natural_minor")]:
            result = _apply(name, lead=lead, tonic=tonic, mode=mode)
            assert result["consonance"]["scale_membership_fraction"] == 1.0, \
                (name, mode, result["voices"])


def test_voice_count_bounds_and_unknown_paradigm():
    with pytest.raises(ValueError):
        _apply("diatonic_sixth", voice_count=3)
    with pytest.raises(ValueError):
        _apply("diatonic_third", voice_count=0)
    with pytest.raises(ValueError):
        apply_paradigm("parallel_tritones", C_MAJOR_SCALE, Scale(60, "major"))


def test_octave_crossing_lead_keeps_paradigm_shape():
    lead = [71, 72, 74, 76]  # crosses the tonic octave
    result = _apply("diatonic_third", lead=lead, voice_count=1)
    assert result["voices"][0] == [74, 76, 77, 79]


# ------------------------------------------------------------ negative control
def test_chromatic_control_measures_worse_than_paradigms():
    scale = Scale(60, "major")
    control = consonance_metrics(
        C_MAJOR_SCALE, chromatic_parallel(C_MAJOR_SCALE, 4), scale)
    # Every interval is a major third, so interval consonance alone
    # cannot tell the control from a paradigm...
    assert control["consonant_fraction"] == 1.0
    # ...but half its notes leave the key. Every diatonic paradigm
    # stays in scale on the same lead.
    assert control["scale_membership_fraction"] == 0.5
    for name in PARADIGM_NAMES:
        if name == "octave_double":
            continue
        result = _apply(name)
        assert result["consonance"]["scale_membership_fraction"] \
            > control["scale_membership_fraction"], name


# ------------------------------------------------------------ spec resolution
def test_resolve_spec_defaults_and_assumption_warning():
    perf = validate_performance({"harmonies": 2})
    spec = resolve_harmony_spec({}, perf, [62, 64])
    assert spec["paradigm"] == "diatonic_third"
    assert len(spec["voices"]) == 2
    assert spec["level"] == 0.45 and spec["spread"] == 0.6
    assert any("tonic assumed" in w for w in spec["warnings"])
    # Pans bracket the lead.
    pans = [v["pan"] for v in spec["voice_mix"]]
    assert pans[0] < 0 < pans[1]
    # Gain per voice falls as voices are added.
    one = resolve_harmony_spec({}, validate_performance({"harmonies": 1}),
                               [62, 64])
    assert one["voice_mix"][0]["gain"] > spec["voice_mix"][0]["gain"]


def test_resolve_spec_none_when_not_requested():
    assert resolve_harmony_spec({}, validate_performance({}), [60]) is None


def test_controls_validate_harmony_fields():
    perf = validate_performance({"harmony_paradigm": "fifth_pedal",
                                 "harmony_level": 0.3,
                                 "harmony_spread": 1.0})
    assert perf["harmony_paradigm"] == "fifth_pedal"
    with pytest.raises(ValueError):
        validate_performance({"harmony_level": 1.5})
    with pytest.raises(ValueError):
        validate_performance({"harmony_paradigm": 3})


# ------------------------------------------------------------ render contract
def _melody_line(harmony=None):
    text = "Frozen fire and melting ice can share the same bright window."
    syllables = phonemize(text, "en")
    steps = [0, 2, 4, 5, 7, 5, 4, 2]
    notes = [{"pitch": 60 + steps[i % len(steps)],
              "start_beats": float(i), "duration_beats": 0.9}
             for i in range(len(syllables))]
    line = align_lyric_line(text, notes, language="en")
    line["bpm"] = 120.0
    if harmony:
        line["harmony"] = harmony
    return line


def test_reference_renderer_harmony_stems_and_metadata():
    line = _melody_line({"paradigm": "diatonic_third", "tonic": 60,
                         "mode": "major", "voices": 2})
    out = ReferenceVocalRenderer().render_line("voice_aries", line, {},
                                              seed=7)
    assert set(out["stems"]) == {"lead", "harmony_1", "harmony_2"}
    harmony = out["metadata"]["harmony"]
    assert harmony["paradigm"] == "diatonic_third"
    assert harmony["voices"][0][:4] == [64, 65, 67, 69]
    # Stems sum to the mix (same peak gain applied to both).
    summed = sum(s["samples"] for s in out["stems"].values())
    assert np.allclose(summed, out["audio"]["samples"], atol=1e-9)
    # Harmony sits behind the lead at the default level.
    lead_rms = float(np.sqrt(np.mean(out["stems"]["lead"]["samples"] ** 2)))
    harm_rms = float(np.sqrt(np.mean(
        out["stems"]["harmony_1"]["samples"] ** 2)))
    assert harm_rms < lead_rms


def test_reference_renderer_lead_only_has_no_stems():
    out = ReferenceVocalRenderer().render_line(
        "voice_aries", _melody_line(), {}, seed=7)
    assert "stems" not in out
    assert out["metadata"]["harmony"] is None


def test_harmony_stem_pitch_tracks_paradigm():
    # Long notes so each harmony note has a measurable steady middle.
    text = "Oh oh oh oh."
    syllables = phonemize(text, "en")
    lead = [60, 64, 67, 64][:len(syllables)]
    notes = [{"pitch": p, "start_beats": float(2 * i),
              "duration_beats": 1.9} for i, p in enumerate(lead)]
    line = align_lyric_line(text, notes, language="en")
    line["bpm"] = 60.0
    line["harmony"] = {"paradigm": "diatonic_third", "tonic": 60,
                       "mode": "major", "voices": 1}
    out = ReferenceVocalRenderer().render_line(
        "voice_aries", line, {"vibrato_depth_cents": 0}, seed=7)
    stem = out["stems"]["harmony_1"]["samples"].mean(axis=1)
    sr = out["stems"]["harmony_1"]["sample_rate"]
    targets = out["metadata"]["harmony"]["voices"][0]
    for i, target in enumerate(targets):
        start = int((2 * i + 0.7) * sr)
        segment = stem[start:int((2 * i + 1.7) * sr)]
        measured = estimate_f0(segment, sr)
        assert measured > 0, (i, target)
        cents = abs(1200 * math.log2(
            measured / (440.0 * 2 ** ((target - 69) / 12))))
        assert cents < 60, (i, target, measured, cents)
