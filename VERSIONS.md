# Build versions

Each version implements one part of the build manual (`docs/BUILD_MANUAL.md`), in order. Nothing is skipped.

- **V1**: Part 1. Product definition
- **V2**: Part 2. Architecture
- **V3**: Part 3. The Musical Scene
- **V4**: Part 4. Data pipeline
- **V5**: Part 5. Audio representation
- **V6**: Part 6. Song planning and rendering
- **V7**: Part 7. Vocals and lyrics
- **V8**: Part 8. Voice characters
- **V9**: Part 9. Virtual instruments
- **V10**: Part 10. Audio-to-preset inverse rendering
- **V11**: Part 11. Artist profile
- **V12**: Part 12. Editing engine
- **V13**: Part 13. Mix, mastering, and export
- **V14**: Part 14. Interface, API, and DAW integration
- **V15**: Part 15. Project state, versioning, and reproducibility
- **V16**: Part 16. Training program
- **V17**: Part 17. Evaluation program
- **V18**: Part 18. Deployment and operations
- **V19**: Part 19. Consent, provenance, privacy, and safety
- **V20**: Part 20. Team and resources
- **V21**: Part 21. Risks and mitigations
- **V22**: Part 22. Build sequence
- **V23**: Part 23. Release checklist
- **V24**: Functional milestone A. Upload / save / use loop: on-disk asset
  library (voice, instrument, preset), render-from-library song builds,
  extended CLI, proven with real audio (228 tests green)
- **V25**: Vocal separation (classical DSP). `kindling/assets/separate.py`:
  center-channel plus REPET-style repeating-background cues, numpy/scipy
  only, no learned models. Opt-in `separate_vocals` flag on
  `analyze_reference`; honest SDR/SIR eval on synthetic mixtures
  (vocal +18.7 dB SDR, +23.6 dB SIR). `docs/vocal-separation.md`.
  voice_aries v1 deliberately unchanged.
- **V26** (web app v7): Words you can hear. The owner's design, in his
  framing: the words are generated first in shaped noise, then retuned to
  the voice profile, so the text keeps a base of real English and the
  biometric adaptation is a layer on top, never a substitute. New phoneme
  layer (`web/js/phonemes.js`): rule-based grapheme-to-phoneme with a
  130-entry exception dictionary, 39-phoneme inventory, letter-span
  alignment with the existing syllable timing. The renderer
  (`web/js/render.js`) is now a formant-track synth: onsets, nucleus, and
  codas time-proportioned per note, F1/F2/F3 gliding between phoneme
  targets, per-phoneme excitation (harmonic source, band-shaped noise, or
  both). The profile retune is a bounded warp (at most 25% of the
  log-space distance toward the profile's nearest observed vowel,
  formants clamped to 180-3800 Hz); the pre-V26 behavior, where the
  profile replaced the lyric's vowel outright, is removed and pinned by a
  regression test. Whisper mode renders the whole line on noise excitation
  alone. Web DSP suite: `tests-web/v26.test.mjs`, 80/80. Python engine
  untouched (238/238); its parity port of the phoneme layer is a
  documented follow-up. Measured outcomes and honest limits:
  `RELEASE-NOTES-V26.md`.
- **V27** (web app v8): Word calibration. The owner's design, in his
  framing: upload a sample of his voice for each of the words the
  reading struggles with, and mathematically inverse-render a solution
  for the failed words from that data. New modules
  (`web/js/calibration.js`, the pure data layer, and
  `web/js/calibrate.js`, the renderer-backed solver): for a selected
  voice, the app lists calibration targets (words the rules read
  unaided, words matching known-miss patterns, and every word in the
  current Compose lyrics), takes one recorded or uploaded sample per
  word, and fits it. The fit is differential: candidate vowels are
  rendered in the word's own context at the sample's pitch and measured
  with the same estimator as the sample, so estimator bias cancels;
  per-formant response gains are probed, and per-phoneme log-space
  corrections are solved and aggregated across the voice's samples, so
  a correction learned from one word helps other words sharing the
  phoneme. Two products per accepted sample: a verified exception when
  the produced vowel clearly differs from the read one (the read vowel
  is the null hypothesis; a challenger must beat it clearly), and an
  inverse fit (formant deltas plus duration scalars). The renderer
  applies a ladder: the word's own solved track, then aggregated
  phoneme offsets, then the V26 bounded warp, then canonical. A quality
  gate refuses clipped, too short, too noisy, or nucleus-less takes
  with a plain-language reason and writes no calibration data. The
  calibration layer is JSON inside the voice profile (schema in
  `RELEASE-NOTES-V27.md`), so a future Python port can consume the
  identical data. It is a calibration layer stored as data, not a
  trained model, and the product copy says so. Web DSP suite:
  `tests-web/v27.test.mjs`, 31/31, including a zero-offset negative
  control and exact V26 render pins; V26 suite still 80/80; Python
  engine untouched (238/238). Measured outcomes and honest limits:
  `RELEASE-NOTES-V27.md`.
- **V28**: Real-audio proof. The two measurements the earlier
  versions owed, taken on the voice owner's own recorded corpus
  instead of audio the system synthesized. The V27 calibration
  pipeline runs unchanged on real single-word takes
  (`tests-web/real-take.test.mjs`, 12/12): the gate accepts real
  takes and refuses real silence, corrections fitted from real
  takes measurably close the distance to those takes (ratios
  ~0.93, not the synthetic suite's 0.5), aggregated offsets
  transfer to an uncalibrated word on real audio, and the fit is
  specific to its take. Vowel identification on real takes is
  unreliable (2 of 5 probed words), and that is recorded as a
  defect finding, not smoothed over. Part 7's ASR path gets its
  instrument at last: faster-whisper plugged into the
  TranscriptionModel seat, scoring held-out real voice clips at
  WER 0.113 against the renderer's 1.000 on the same texts
  (`tests/test_real_audio_intelligibility.py`, 5/5 with the
  instrument installed, skipping cleanly without it). The
  lyric-fidelity threshold moves from TBD to the measured standard
  in `targets.yaml`. Full record: `docs/real-audio-measurements.md`
  and `RELEASE-NOTES-V28.md`.
- **V29**: The phonics layer. The owner's diagnosis of the V28
  numbers: form vowels before words; convert the vowels into their
  phonics. New shared layer (`kindling/vocals/phonics.py`,
  `web/js/phonics.js`): each target vowel becomes its phoneme plus
  its formant structure, F1/F2/F3 targets and transitions, with
  locus keys from neighbouring voiced consonants, one published
  table for both stacks. The Python renderer now renders that
  trajectory instead of a static harmonic recipe (spectral ordering
  and glide travel pinned in `tests/test_phonics.py`). Web vowel
  identification runs against the phonics representation: level
  (shift-invariant) and shape (trajectory) terms scored separately
  against reference renders, plus a decisiveness bar over the field
  (a challenger must score at most 0.6 of the runner-up's total to
  rewrite a reading). The V28 identification defect is closed on the
  real takes (show OW, soul OW, cool UW, zero exceptions minted;
  regression-pinned in `tests-web/real-take.test.mjs`, 18/18, and
  `tests-web/v29.test.mjs`, 17/17), and the web G2P reads "show" as
  OW, matching the Python G2P. Calibration ratios on real takes are
  unchanged (0.930 / 0.934 / 0.935 / 1.031; the 0.5 bar stays open).
  The V28 intelligibility harness ran unchanged: real voice 0.113,
  rendered vocals 1.000 against the 0.25 lyric-fidelity target, not
  met; the phonics layer gives the renderer's vowels their identity,
  and the number records that identity alone does not make it a
  voice. Python suite 258 passed with the ASR instrument; web v26
  80/80, v27 31/31. Full record: `docs/real-audio-measurements.md`
  and `RELEASE-NOTES-V29.md`.
- **V30**: The voice source. The V29 record left the rendered
  WER at 1.000 with the gap isolated to the renderer's sound
  source; V30 measures that gap first (flat envelope dynamics,
  energy piled at the fundamental, consonants lumped pre-vowel
  at 14 to 16 percent of syllable time, no glottal source) and
  then replaces the source. New `kindling/vocals/source.py`: an
  LF-model glottal pulse train solved per performance (bisection
  on the flow-balance conditions), with a phonation spectral
  tilt and cycle-synchronous aspiration, through a time-varying
  formant resonator cascade (Klatt convention, fixed F4/F5
  presence resonators, radiation stage). The renderer articulates
  consonants as timed segments in position (closures, voicing
  bars, place-shaped bursts, voice-onset aspiration, shaped
  frication, nasal murmur, liquid and glide transitions, codas
  after the vowel) with stress as amplitude structure. The
  phonics layer is unchanged and remains the control surface.
  Source properties pinned in `tests/test_source.py` (12 tests).
  The V28 intelligibility harness ran unchanged: real voice
  0.113, rendered vocals 1.046 against the 0.25 lyric-fidelity
  target, not met; every held-out clip at or above 1.0, the
  excess over 1.0 being insertion error in fluent word-shaped
  hypotheses. A control render through the web demo's
  independent formant synth scored the same floor (silence and
  "BEEP" strings), bounding the gap as the formant-synthesis
  class distance from ASR's phonetic detail, not a missing
  component. Calibration and identification untouched (web stack
  unchanged, suites green). Python suite 270 passed with the ASR
  instrument; web v26 80/80, v27 31/31, v29 17/17, real-take
  18/18. Full record: `docs/real-audio-measurements.md` and
  `RELEASE-NOTES-V30.md`.

- **V31**: The learned renderer. The V30 record bounded the
  remaining gap as the formant-synthesis class distance and named
  the learned model behind the `VocalRenderer` interface as the
  path; V31 builds it. New `kindling/vocals/learned.py`:
  `LearnedVocalRenderer` drives the owner's own trained Piper/VITS
  voice model (aries-voice-tts epoch 499, fine-tuned from
  en_US-amy-medium on his own corpus: training, not cloning;
  weights distributed with the voice, not committed here) with
  Kindling phonemes, stress marks, a length scale fitted to the
  line's musical duration, and a TD-PSOLA pitch contour, because
  the exported graph has no pitch or per-phoneme duration input.
  The English G2P rule set is rebuilt (suffix allomorphs, digraph
  classes, r-controlled vowels, reduction, function-word stress),
  since the model renders the phonemes it is given and the old
  G2P measured WER 1.298 driving it. The V28 harness ran
  unchanged: real voice 0.113, reference renderer 1.167
  re-measured under the new G2P (V30: 1.046), learned renderer
  0.244 on the harness texts with the disclosure that those clips
  are in the model's training corpus, and 0.101 on novel lines
  never in training, meeting the 0.25 lyric-fidelity target on
  the generalization measure. Pitch honored by PSOLA at MIDI 48
  and 60 within about 25 cents at WER 0.067; long-note stretch
  clamps at length scale 4.0 with the shortfall in metadata.
  Sung timbre, belt, breathiness, whisper, and vibrato quality
  remain UNPROVEN. Web stack and demo unchanged. Full record:
  `docs/real-audio-measurements.md` and `RELEASE-NOTES-V31.md`.

- **V32**: Sung quality, working the V31 UNPROVEN list. New
  `kindling/vocals/sung.py`: belt (presence shelf plus envelope
  compression, RMS matched), breathiness (envelope-gated
  aspiration relative to the model's own baseline, attenuated
  below the default), whisper (cepstral-envelope resynthesis:
  formant envelope kept, harmonic comb and phase coherence
  removed), legato pitch glide between note targets, and
  delayed-onset per-note vibrato. Long notes past the
  length-scale clamp stretch the steady vowel by TD-PSOLA grain
  repetition inside the vowel: a word held to 6.0 s renders
  6.0 s (V31: 3.90 s with the shortfall reported), joins and
  stability measured, chunk looping rejected on measurement
  after it stamped its repetition rate onto the envelope.
  Spanish G2P defects found by measuring Spanish first (palatal
  nasal dropped, digraphs split by the syllable cut, gu glide
  eaten, function words stressed, no word boundaries, double
  stress marks on diphthongs) are fixed and pinned. The harness
  ran unchanged: real voice 0.113, reference renderer 1.167,
  learned renderer 0.205 on the harness texts with the
  training-contamination disclosure, 0.082 on novel lines,
  meeting the 0.25 target. Every control extreme stays under
  the target on novel lines (belt 0.101, breathiness 0.082,
  whisper 0.222 at full; the first breathiness mix measured
  0.395 and was reduced before shipping). Vibrato measured on a
  held note at 5.5 Hz and 33.6 cents against 5.5 and 35 set.
  Spanish measured mean WER 0.928 on six novel lines: the
  blocker is the English-trained model, named exactly, and
  Spanish stays UNPROVEN. Sung timbre as a listening judgment
  stays UNPROVEN, with the measurable parts (contour smoothness,
  sustained stability, centroid drift on long notes) on record.
  Web stack and demo unchanged. Full record:
  `docs/real-audio-measurements.md` and `RELEASE-NOTES-V32.md`.

- **V33**: Harmonic paradigms, the owner's direction after the
  V32 report. New `kindling/vocals/harmony.py`: named paradigm
  rules over diatonic step space (diatonic third, diatonic sixth,
  octave double, fifth pedal, chord tone over a progression with
  smallest-leap voice leading, contrary motion, quartal stack),
  with seven-note scale theory built in the module because the
  repository had none to reuse. Both renderers honor the line's
  harmony spec and the harmony controls (voice count, paradigm,
  level, spread); harmony voices sing the same phonemes and
  timing at paradigm pitches behind the lead, stems returned
  beside the mix. This replaces the pre-V33 fixed chromatic
  shift, kept as the negative control: on a C major scale lead it
  measures consonant fraction 1.0 and scale membership 0.5,
  while every paradigm measures scale membership 1.0. Harmony
  pitch accuracy on learned-renderer stems: mean absolute error
  2.0 to 8.2 cents per paradigm, largest single error 45.6
  cents, 63 of 64 notes measured. Lead intelligibility with
  harmonies at default level, novel lines: lead alone 0.067 in
  that run, third one voice 0.082, third two voices 0.143, chord
  tone two voices 0.113, all under the 0.25 target. Regression
  gate: harness unchanged (real voice 0.113, reference 1.238
  within its instrument variance, learned 0.205 harness texts
  with the training-contamination disclosure, 0.082 novel
  lines, learned and real numbers identical to V32).
  Paradigms do not fix Spanish (still 0.928, needs Spanish
  training material) and sung timbre remains a listening
  judgment. Web stack and demo unchanged. Full record:
  `docs/real-audio-measurements.md` and `RELEASE-NOTES-V33.md`.
