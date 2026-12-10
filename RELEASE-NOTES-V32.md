# V32: sung quality, working the V31 UNPROVEN list

## What changed

- New `kindling/vocals/sung.py`: measured post-model transforms
  for the controls the model graph has no input for. Belt is a
  presence-shelf spectral lift plus envelope compression,
  RMS-matched. Breathiness mixes envelope-gated aspiration noise
  relative to the control's default (the model's own aspiration
  is the baseline; below the default the aspiration band is
  attenuated). Whisper is cepstral-envelope resynthesis: the
  formant envelope is kept, the harmonic comb and phase coherence
  are removed. Legato glides the pitch contour between note
  targets in the log-frequency domain. Vibrato has a delayed
  onset inside each note and ramps to full depth, so held notes
  sing with vibrato and short notes stay nearly straight.
- Long notes past the length-scale clamp: the steady vowel
  segment is stretched by TD-PSOLA grain repetition (WSOLA
  aligned, dwelling in the steadiest part of the vowel) inside
  the vowel, so onset and coda keep their shape. A word held to
  a 6.0 second span now renders 6.0 seconds; V31 rendered 3.90
  and reported the shortfall. When no steady segment exists the
  shortfall is still reported, never faked.
- Spanish G2P fixes, each measured first: the palatal nasal was
  dropped entirely, the syllable cut split the ch/ll/rr digraphs,
  gu ate its glide before a/o, articles and prepositions carried
  primary stress, syllables carried no word boundaries, and a
  diphthong syllable got two stress marks in the symbol stream.
- Tests: `tests/test_sung.py` pins each transform's acoustic
  effect and the held-note and vibrato measurements; Spanish
  readings pinned in `tests/test_vocals.py`.
- Docs: V32 section in `docs/real-audio-measurements.md`, learned
  renderer section in `docs/vocals.md`, VERSIONS entry, targets
  status.

## Why

V31 met the lyric-fidelity target on novel lines and left sung
timbre, belt, breathiness, whisper, legato, vibrato quality,
Spanish quality, and long-note stability UNPROVEN, with the
controls warning as unhonored. That list is this version's work
order: implement each item with a measurement proving the
effect, or prove why the current model and control surface
cannot do it and record the exact blocker.

Two designs were measured and rejected on the way. Looping a
short vowel chunk to extend a held note stamped its repetition
rate onto the envelope (about 8 Hz, reading as false vibrato);
grain stretch does not. Phase randomization alone for whisper
left the harmonic comb in the magnitude spectrum, so periodicity
at the pitch lag survived; cepstral liftering removes it. The
first breathiness mix measured novel-line WER 0.395 at the
control's extreme, above the 0.25 target, so the mix was
reduced and re-measured at 0.082 before shipping.

## Provenance

Unchanged from V31. The model is the artist's: fine-tuned from
the Piper `en_US-amy-medium` base checkpoint on his own recorded
corpus (`aries-voice-tts` corpus, 63 items), epoch 499 ONNX at
22050 Hz. That is training, not cloning. The weights (63 MB, all
rights reserved by the artist) are not committed to this
repository; they are distributed in the `aries-voice-tts`
repository and its Offline Kit release. The transforms in this
version are signal processing on the model's output; they do not
change what the model was trained on.

## Measured

Unchanged harness (faster-whisper base, pitch 60, 120 bpm,
seed 7), target WER at or below 0.25 stated in advance:

| quantity | V31 | V32 |
|----------|-----|-----|
| real voice held-out mean WER | 0.113 | 0.113 |
| reference renderer mean WER | 1.167 | 1.167 |
| learned renderer, harness texts | 0.244 | 0.205 |
| learned renderer, novel lines | 0.101 | 0.082 |

The harness-text number still carries its disclosure: those
clips are in the model's training corpus. The novel lines were
never in training. The instrument varies run to run on identical
deterministic renders (V31's two runs measured novel 0.101 and
0.067; a V32 variant run measured base novel 0.052), and every
run sits under the target. The reference number moves the same
way and stays at the floor.

Controls, novel-line mean WER at each setting (same lines, same
instrument): base 0.052 in that run, belt at 1.0 measured 0.101,
breathiness at 1.0 measured 0.082, breathiness at 0 measured
0.067, whisper at 0.5 measured 0.235, whisper at 1.0 measured
0.222, vibrato off 0.067, belt 0.7 with breathiness 0.65
measured 0.032. On a melody with pitch movement, legato 0
measured 0.128 and legato at the 0.7 default measured 0.082:
the glide helps intelligibility as well as smoothness. Every
control extreme stays under the 0.25 target; whisper is the
closest to it, which is recorded rather than rounded away.

Acoustic effects on one novel line: belt moves spectral tilt
from -6.3 to -3.7 dB per octave and the 2 to 5 kHz energy share
from 0.034 to 0.150. Breathiness at 1.0 moves the 5 to 10 kHz
share from 0.003 to 0.011; at 0 it falls to 0.001. Whisper at
1.0 takes periodicity at the pitch lag from 0.347 to -0.014,
which is unvoiced, while the formant envelope is retained.

Vibrato on a 6.0 second held note, set 5.5 Hz and 35 cents:
measured 5.5 Hz, 33.6 cents, regularity 0.995. With vibrato off
the same measurement reads depth 16.5 cents at regularity 0.103,
so the instrument distinguishes vibrato from drift. Legato: the
largest pitch step at an octave note boundary falls from 1102
cents per 10 ms frame at legato 0 to 149 cents at the default.

Long note: target 6.0 seconds, rendered 6.0 seconds, steady
vowel segment stretched by a factor of about 29. Envelope
coefficient of variation over the held middle is 0.087,
periodicity at pitch 0.77, and the largest sample step in the
render sits in the original coda release, not at a join. ASR
hears the held word as a long vowel ("Haaaau!"): duration,
pitch, and join quality are measured, and the word identity at
that extreme is stated as partial, not claimed.

Spanish: six novel Spanish lines through the learned renderer,
scored by the same instrument with its Spanish setting, measure
mean WER 0.928. The G2P defects above are fixed and pinned, and
the number barely moves, because the blocker is the model: it
was trained on an English corpus, and Spanish symbol sequences
are out of its distribution. Mapping Spanish vowels to the
nearest English symbols measured 0.833 against 0.867 on the same
three lines, inside instrument variance and less Spanish, so it
was not shipped. Spanish quality remains UNPROVEN with the exact
blocker named: it needs Spanish training material for the voice,
not another transform.

## UNPROVEN, stated plainly

Sung timbre as a listening judgment. The measurable parts moved
(pitch contour smoothness, sustained-vowel stability, vibrato
rate and depth in the usual sung ranges, held-note duration),
and the spectral centroid of a held vowel still darkens across
the note (about 1190 to 760 Hz over four seconds, reduced from
1199 to 653 by the dwell mapping, not eliminated), because the
stretch dwells in a speech vowel that was heading for its coda.
There is no sung reference in the corpus to measure against:
the owner's takes are spoken list reads and sentences. A speech
model shaped by transforms does not gain a singer's formant
tuning or register behavior, and no instrument here has made
the listening judgment. Per-phoneme timing remains
model-internal. Spanish remains UNPROVEN for the reason above.
Calibration ratios and the 0.5 synthetic bar are unchanged; the
web stack and demo do not change in V32.

## Suites

Python 295 passed with the ASR instrument and the voice model
available; 284 passed and 6 skipped without them. Web: v26
80/80, v27 31/31, v29 17/17, real-take 18/18.
