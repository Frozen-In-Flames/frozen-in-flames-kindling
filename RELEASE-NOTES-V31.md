# V31: the learned renderer

## What changed

- New `kindling/vocals/learned.py`: `LearnedVocalRenderer`, the
  owner's own trained Piper/VITS voice model behind the existing
  `VocalRenderer` interface. Kindling decides the phoneme sequence,
  the stress marks, the total line duration (fitted through the
  model's length scale), and the pitch contour (TD-PSOLA after the
  model). The model decides per-phoneme durations inside the line
  and renders the sound. Output matches the reference contract:
  stereo, 48000 Hz, same metadata shape plus provenance.
- The English G2P rule set in `kindling/vocals/g2p.py` is rebuilt:
  suffix allomorphs (-ed, -s, -ing, -ies), digraph classes,
  r-controlled vowels, silent-e and open-syllable lengthening,
  unstressed reduction, function-word stress, stress heuristics,
  and a small irregular-word lexicon. Syllables now carry their word
  and word index, which the learned renderer uses for word
  boundaries.
- The intelligibility harness measures the learned renderer
  alongside the real voice and the reference renderer, same
  fixtures, same instrument, same negative controls, plus a
  novel-line set for generalization. New contract tests in
  `tests/test_learned_renderer.py`; G2P readings pinned in
  `tests/test_vocals.py`.
- Optional dependency: `pip install 'kindling[learned]'` adds
  onnxruntime. The core install is unchanged.
- Docs: V31 section in `docs/real-audio-measurements.md`, learned
  renderer section in `docs/vocals.md`, VERSIONS entry, targets
  status, README threshold line corrected.

## Why

V30's record bounded the remaining intelligibility gap as the
rule-based formant-synthesis class distance from real-voice
phonetic detail, with the learned model behind the interface as
the path. The owner's trained voice model already existed in
`aries-voice-tts`; V31 drives it from Kindling's control surface
instead of leaving the interface's learned slot empty.

Design choices were measured before they were built. The exported
graph takes phoneme ids and three scales only: no pitch input, no
per-phoneme duration input. Whole-line rendering with a fitted
length scale and TD-PSOLA pitch measured best; resample pitch
shift destroyed intelligibility (WER 0.784) and word-by-word
placement broke coarticulation (0.448). Kindling's pre-V31 G2P
driving the model measured WER 1.298, because the model renders
the phonemes it is given and the old readings were wrong; that is
why the G2P rebuild is part of this version. No harness or novel
content word was added as a G2P exception.

## Provenance

The model is the artist's: fine-tuned from the Piper
`en_US-amy-medium` base checkpoint on his own recorded corpus
(`aries-voice-tts` corpus, 63 items), epoch 499 ONNX at 22050 Hz.
That is training, not cloning. The weights (63 MB, all rights
reserved by the artist) are not committed to this repository;
they are distributed in the `aries-voice-tts` repository and its
Offline Kit release. The renderer loads them from a caller path,
the `KINDLING_VOICE_MODEL` environment variable, or a sibling
checkout, records the weights hash in every render's metadata,
and names the fetch route when they are absent. The reference
renderer remains in the repo as the control.

## Measured

Unchanged harness (faster-whisper base, pitch 60, 120 bpm,
seed 7), target WER at or below 0.25 stated in advance:

| quantity | V29 | V30 | V31 |
|----------|-----|-----|-----|
| real voice held-out mean WER | 0.113 | 0.113 | 0.113 |
| reference renderer mean WER | 1.000 | 1.046 | 1.167 |
| learned renderer, harness texts | n/a | n/a | 0.244 |
| learned renderer, novel lines | n/a | n/a | 0.101 |

Disclosure: the harness clips are recordings from the voice
model's training corpus, so the learned harness number is not a
held-out result. The novel lines were written for this
measurement and never in training; their mean of 0.101 meets the
0.25 target on the generalization measure. A second full run
measured novel 0.067 and harness 0.227; the instrument varies run
to run on identical deterministic renders, and both runs sit
under the target. The reference number is re-measured under the
rebuilt G2P and recorded next to V30's, not substituted for it.

Pitch: PSOLA contour honored at MIDI 48 and 60 within about 25
cents at novel WER 0.067 in the pitch experiment; MIDI 72
measured novel WER 0.163. Timing: line duration fitted within 2
percent of the musical span; a word held to a 6.0 second span hit
the length-scale clamp and rendered 3.90 seconds with the
shortfall stated in metadata.

## UNPROVEN, stated plainly

Sung timbre (this is a speech model at musical timing and pitch;
intelligibility is measured, singing quality is not), belt,
breathiness, whisper, and legato (no model input drives them;
setting them warns as unhonored), vibrato quality, per-phoneme
timing (model-internal), Spanish quality, and long-note
stability beyond the length-scale clamp. Calibration ratios and
the 0.5 synthetic bar are unchanged; the web stack and demo do
not change in V31.

## Suites

Python 281 passed with the ASR instrument and the voice model
available; 273 passed and 3 skipped without them. Web: v26
80/80, v27 31/31, v29 17/17, real-take 18/18.
