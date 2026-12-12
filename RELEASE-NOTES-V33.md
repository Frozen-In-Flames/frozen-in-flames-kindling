# V33: harmonic paradigms

## What changed

- New `kindling/vocals/harmony.py`: harmonic paradigms as named,
  reusable rules over diatonic step space. A paradigm maps a scale,
  an optional chord progression, and the lead melody to harmony
  voices with stated voice-leading behavior:
  - `diatonic_third`: third above, third below, third above at the
    octave. The third is major or minor as the key dictates.
  - `diatonic_sixth`: sixth below, sixth above, wider spacing.
  - `octave_double`: octave above, octave below, pitch-exact.
  - `fifth_pedal`: constant dominant pedal, then tonic pedal,
    under the moving lead.
  - `chord_tone`: chord tones of a given progression above and
    below the lead, each voice choosing the candidate with the
    smallest leap from its previous note.
  - `contrary_motion`: the harmony mirrors the lead's diatonic
    motion around the tonic degree.
  - `quartal_stack`: stacked diatonic fourths.
  Chromatic lead notes snap to the nearest scale tone before the
  rule applies, and the snap is reported in the metadata. There
  was no scale or chord theory code in the repository to reuse, so
  the theory (seven-note scales, diatonic triads and sevenths)
  lives in this module, small and testable.
- Both renderers honor the paradigm. Musical context travels on
  the line (`line["harmony"]` with paradigm, tonic, mode, voices,
  progression); performance controls set the amount (`harmonies`
  voice count, `harmony_paradigm`, `harmony_level` default 0.45,
  `harmony_spread` default 0.6). Harmony voices sing the same
  phonemes and timing at paradigm pitches, behind the lead by
  level and pan, with added breathiness, halved belt, and offset
  vibrato. Stems are returned beside the mix. The learned renderer
  synthesizes the model once per line; harmony voices are pitch
  and expression variants of that one synthesis, stated in the
  metadata. Lead-only renders follow the V32 path unchanged.
- This replaces the pre-V33 `harmonies` behavior, which was a
  fixed chromatic shift (a major third above every note, whatever
  the key). That shift is kept in the module as
  `chromatic_parallel`, the negative control the metrics are
  checked against.
- Tests: `tests/test_harmony.py` (21 tests) pins paradigm rules
  across major and natural minor, chromatic snapping, octave
  crossings, chord-tone voice leading, the negative control, spec
  resolution, and the render contract with stems.

## Why

The owner's direction after the V32 report: "Maybe if Kindling had
ways to do Harmonic Paradigms then it would solve that current
issue you were saying." The V32 issues were sung timbre (a speech
model at musical timing; listening judgment UNPROVEN) and Spanish
(WER 0.928, English-trained model). Harmonic paradigms address
the sung side: a voice harmonizing with itself in a structured
paradigm reads as singing in a way a single speech-model line
does not. They do not fix Spanish, which still needs Spanish
training material for the voice, and they do not by themselves
prove sung timbre; that judgment remains the owner's ears. What
this version proves is that the harmony voices land on the notes
the paradigm intends, that the stack is consonant and in key
where the paradigm says it should be, and that the lead stays
intelligible with the harmonies present.

## Provenance

Unchanged from V31 and V32. The model is the artist's: fine-tuned
from the Piper `en_US-amy-medium` base checkpoint on his own
recorded corpus (`aries-voice-tts` corpus, 63 items), epoch 499
ONNX at 22050 Hz. That is training, not cloning. The weights
(63 MB, all rights reserved by the artist) are not committed to
this repository; they are distributed in the `aries-voice-tts`
repository and its Offline Kit release. Harmony voices are pitch
and expression variants of the same model output; they do not
change what the model was trained on.

## Measured

Harmony pitch accuracy, learned renderer stems, one sustained
note per render, lead pitches 60/64/67/69 in C major, vibrato and
legato at 0, autocorrelation F0 over the middle of each note:
mean absolute error per paradigm between 2.0 cents (fifth pedal)
and 8.2 cents (octave double); diatonic third 4.6, diatonic sixth
3.5, chord tone 4.6, contrary motion 3.6, quartal stack 4.3. The
largest single error is 45.6 cents (octave double above lead 69,
target 81). 63 of 64 harmony notes measured; one stem segment
read unvoiced to the estimator and is counted, not hidden.

Consonance over a C major scale lead, all voices: diatonic third,
diatonic sixth, and octave double measure consonant fraction 1.0
and scale membership 1.0. Fifth pedal 0.625 consonant (the lead
creates tension against the pedal by design), chord tone 0.5
(seconds against non-chord lead notes), contrary motion 0.625,
quartal stack 0.0 (fourths against the lead count dissonant in
the metric, stated in the module). Every paradigm's scale
membership is 1.0. The negative control, the pre-V33 fixed +4
semitone shift, measures consonant fraction 1.0 and scale
membership 0.5 on the same lead: interval consonance alone
cannot tell it from a paradigm, scale membership can, which is
why both numbers are reported.

Lead intelligibility with harmonies present, novel lines under
harness conditions (pitch 60, 120 bpm, seed 7, faster-whisper
base), default harmony level: lead alone 0.067 in this run,
diatonic third one voice 0.082, diatonic third two voices 0.143,
chord tone two voices 0.113. All under the pre-stated 0.25
target. Harmonies cost intelligibility and the cost is on the
record; two voices cost more than one.

Regression gate, harness unchanged: | quantity | V32 | V33 |
|----------|-----|-----|
| real voice held-out mean WER | 0.113 | 0.113 |
| reference renderer mean WER | 1.167 | 1.238 |
| learned renderer, harness texts | 0.205 | 0.205 |
| learned renderer, novel lines | 0.082 | 0.082 |

Lead-only renders follow the V32 path unchanged. The real
voice and learned-renderer numbers are identical to V32's; the
reference renderer number moved within its known instrument
variance (1.167 in the standalone harness run, 1.238 in the
full-suite run; V32 recorded the same spread, 1.286 then 1.167),
still at the floor the tripwire asserts. The harness-text number still
carries its disclosure: those clips are in the model's training
corpus. The novel lines were never in training.

## UNPROVEN, stated plainly

Sung timbre as a listening judgment. Paradigms give the stack
structure, measured pitch accuracy, and measured consonance;
whether it sounds like singing is the owner's call, and there is
still no sung reference in the corpus to measure against.
Spanish is unchanged: measured 0.928 mean WER at V32, blocker is
the English-trained model, and harmony voices in Spanish would
harmonize unintelligible lead. It needs Spanish training
material, not a paradigm. Per-phoneme timing remains
model-internal, so harmony voices share the lead's phoneme
timing exactly; independent harmony phrasing is not claimed.
Calibration ratios and the 0.5 synthetic bar are unchanged; the
web stack and demo do not change in V33.

## Suites

Python 316 passed with the ASR instrument and the voice model available (295 at V32; the increment is the 21 harmonic paradigm tests), 305 passed and 6 skipped without them. Web: v26 80/80, v27 31/31, v29 17/17, real-take 18/18, all unchanged. The web demo does not change in V33, so no demo deploy accompanies this version.
