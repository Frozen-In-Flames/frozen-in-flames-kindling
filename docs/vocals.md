# Vocals and lyrics (Part 7)

Vocals are the hardest quality challenge, so they are their own system.

## Pronunciation (per-language G2P)

`kindling.vocals.g2p` phonemizes text into syllables with phonemes and
stress. Supported languages, tested separately and listed explicitly:

- **en**: English. Letter-to-sound rules with an exception lexicon,
  syllabification, stress heuristics, and elision ("every" is two
  syllables).
- **es**: Spanish. Near-phonetic mapping with real stress rules, including
  accent-marked stress and diphthong handling.

Any other language raises instead of guessing. Learned G2P models plug into
the `Phonemizer` interface.

## Alignment

`align_line()` aligns syllables to melody notes at syllable level: one
syllable per note normally, melisma when notes outnumber syllables, and
explicit unassigned status (with a warning, never silent) when syllables
outnumber notes. Every alignment carries a confidence.

## Expressive controls

`validate_performance()` covers all required controls: dynamics,
breathiness, vibrato rate and depth, belt, whisper, phrasing legato,
timing push/lay-back, doubles, and harmonies (voice count, paradigm,
level, and spread; see Harmonic paradigms below). Unknown or
out-of-range values raise instead of degrading silently.

## Reference vocal renderer

`ReferenceVocalRenderer` renders one lyric line deterministically with
the V30 source-filter voice: an LF-model glottal pulse train through a
formant resonator cascade, consonants articulated as timed segments,
the phonics layer as the control surface. It is honest about its
limits in its own metadata: measured rendered WER at the 1.0 floor
against the 0.25 lyric-fidelity target, so prosody and control path
only, not an intelligible singing voice. It stays in the repo as the
reference implementation and the measurement control.

## Learned vocal renderer (V31, sung expression V32, harmonic paradigms V33)

`LearnedVocalRenderer` drives the voice owner's own trained Piper/VITS
voice model (`aries-voice-tts`, fine-tuned from the Piper
`en_US-amy-medium` base checkpoint on his own recorded corpus:
training, not cloning) behind the same `VocalRenderer` interface.
Kindling decides the phoneme sequence, stress marks, total line
duration (fitted through the model's length scale), and pitch contour
(TD-PSOLA after the model, because the graph has no pitch input); the
model decides per-phoneme durations and renders the sound. The
weights are the artist's and are not committed here; they load from a
caller path, `KINDLING_VOICE_MODEL`, or a sibling `aries-voice-tts`
checkout, and need the optional `onnxruntime` dependency
(`pip install 'kindling[learned]'`). Measured intelligibility,
including the training-contamination disclosure for the harness set
and the novel-line generalization measure (mean WER 0.082 against the
0.25 target at V32), is recorded in
`docs/real-audio-measurements.md`.

The graph has no input for belt, breathiness, whisper, or legato,
so V32 implements them as measured post-model transforms
(`kindling/vocals/sung.py`): belt is a presence shelf plus envelope
compression, breathiness is envelope-gated aspiration relative to
the model's own baseline, whisper is cepstral-envelope resynthesis
(formant envelope kept, voicing removed), legato glides the pitch
contour between notes, and vibrato has a delayed per-note onset.
Held notes past the length-scale clamp stretch the steady vowel by
TD-PSOLA grain repetition. Every control extreme stays under the
0.25 WER target on novel lines. Sung timbre as a listening judgment
and Spanish quality (measured mean WER 0.928; the model was trained
on an English corpus) remain UNPROVEN and are named as such in the
render metadata.

## Harmonic paradigms (V33)

`kindling/vocals/harmony.py` defines paradigms as named, reusable
harmony rules over diatonic step space: `diatonic_third`,
`diatonic_sixth`, `octave_double`, `fifth_pedal`, `chord_tone`
(follows a chord progression with smallest-leap voice leading),
`contrary_motion`, and `quartal_stack`. A third above the lead is
major or minor as the key dictates; chromatic lead notes snap to
the nearest scale tone and the snap is reported in the metadata.
Musical context travels on the line: `line["harmony"] =
{"paradigm": ..., "tonic": 60, "mode": "major", "voices": 2,
"progression": [{"degree": 1, "span_notes": 4}, ...]}`.
Performance controls set the amount: `harmonies` (voice count),
`harmony_paradigm`, `harmony_level` (default 0.45, harmonies sit
behind the lead), and `harmony_spread` (stereo placement). Both
renderers honor the spec; harmony voices sing the same phonemes
and timing at paradigm pitches, with added breathiness, halved
belt, and offset vibrato, and stems are returned beside the mix
so each voice can be measured. Measured pitch accuracy,
consonance against the chromatic-shift negative control, and
lead intelligibility with harmonies present are recorded in
`docs/real-audio-measurements.md` (V33). Paradigms structure the
stack; they do not by themselves prove sung timbre, and they do
not address Spanish, which needs Spanish training material.

## Line-level regeneration

`regenerate_line()` changes one lyric line: re-phonemize, re-align to the
line's notes, re-render only that line. The scene carries the new text and
alignment, the returned audio covers exactly the line's time range, and
every other line is listed as unchanged. Part 12 generalizes this into the
editing engine.

## Intelligibility

- `word_error_rate()` is the real WER computation.
- `TranscriptionModel` is the ASR interface; `wer_report()` runs the true
  acceptance path (transcribe, then score) and refuses to invent a
  transcript without a model.
- `ReferenceIntelligibility` runs deterministic proxy checks (syllable
  onset count, voicing ratio) and flags lines below threshold. Every report
  states it is a proxy. It flags the reference renderer's output, which is
  the system working as intended.

Blinded vocal-quality ratings by trained vocalists follow
`docs/listening-protocol.md`.
