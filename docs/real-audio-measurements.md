# Real-audio measurements (V28)

Every prior proof in this repo ran on audio the system itself
synthesized: V27's calibration proof fabricated its samples with the
renderer, so the estimator, the solver, and the evidence all lived
in the same synthetic world. This document records the first
measurements taken on real audio: the voice owner's own recorded
corpus, with ground truth that exists independently of the system.
Fixtures and provenance: `tests/fixtures/voice/README.md`.
Reproduce the fixtures with `tools/extract_voice_fixtures.py`.

## 1. Word calibration on real takes

Pipeline under test: the V27 web calibration path, unchanged
(`analyzeWordSample` quality gate, differential vowel identification,
probed-gain inverse fit, renderer application ladder). Takes are
single words cut from the owner's read word list (corpus clip B1) at
ASR word-timestamp midpoints. Suite: `tests-web/real-take.test.mjs`
(12 passed, 0 failed). Distances are the V27 endpoint distance
(weighted log-formant distance between measured nucleus landmarks,
averaged over three renders per variant).

| Measurement | Result |
|---|---|
| Quality gate on the real "boat" take | accepted |
| Quality gate on real silence (same recording) | refused: "nearly silent"; no calibration data written |
| "boat" produced vowel (truth: OW) | OW identified, no exception minted |
| "go" produced vowel (truth: OW) | OW identified, no exception minted |
| "boat" end-to-end ratio (calibrated vs plain render, distance to the real take) | 0.930 |
| "go" end-to-end ratio | 0.934 |
| Transfer: "boat"+"go" offsets applied to "note" (never calibrated), ratio vs its real take | 0.935 |
| Specificity: "boat" calibration measured against the "house" take (wrong take) | 1.031 (no pull toward the wrong take) |

### What did not hold on real audio

- **The V27 synthetic end-to-end bar (ratio <= 0.5) is not met.**
  Real ratios are ~0.93: the correction direction is right and the
  improvement is real, but the fitted deltas saturate the solver's
  +/-0.40 log clamp on every formant, so the fit can only move part
  of the way toward a real voice. The synthetic proof overstated
  the effect by roughly an order of magnitude.
- **Vowel identification is unreliable on real list-read takes.**
  Of five probed words, the identifier was right on two: "show"
  (truth OW) was identified as AW, "soul" (truth OW) as EY, "cool"
  (truth UW) as AW. On "show" and "cool" the wrong identification
  minted exceptions that rewrite a correct reading. The margin gate
  that holds near-ties to the read vowel on synthetic samples does
  not protect real ones. This is the weakest part of the V27 design
  as it meets real audio, and it is recorded here as a defect
  finding, not smoothed over.
- **A per-word track can make a note unmeasurable.** Calibrating
  "note" from its own take produced a solved track whose render the
  analyzer itself refuses ("no steady voice found"). The aggregated
  phoneme-offsets path (the transfer row above) does not have this
  problem. Per-word tracks on real takes should be treated as
  suspect until this is understood.

## 2. Held-out intelligibility (ASR word error rate)

Instrument: faster-whisper (Whisper base, int8, CPU) plugged into
the Part 7 `TranscriptionModel` seat, scored with the repo's own
`wer_report` / `word_error_rate`. Held-out set: corpus clips C1..C10
(Harvard sentences), F1, F11, never used by any calibration.
Rendered lines: the same texts through the reference vocal renderer
(one note per syllable, pitch 60, 120 bpm, seed 7), transcribed from
the isolated vocal. Suite: `tests/test_real_audio_intelligibility.py`
(5 passed; skips when no ASR is installed). Full per-clip record:
`tests/fixtures/voice/intelligibility-results.json`.

| Measurement | WER |
|---|---|
| Real voice, held out (mean of 12 clips) | 0.113 |
| Real voice, punctuation-normalized (mean) | 0.030 |
| Rendered vocals, same texts (mean) | 1.000 |
| Wrong-pairing control (hypotheses vs rotated texts) | 1.609 |
| Silence control | 1.000 |
| Degradation control, 0 dB SNR white noise (subset C1/C3/C7) | 0.158 vs 0.083 clean |

Reading of the numbers:

- The real voice is intelligible to the instrument (0.113 against
  the repo's raw WER, which counts punctuation: "Victory." vs
  "Victory!" alone costs F11 a full 1.0; normalized, the mean is
  0.030). The measurement instrument and the ground truth agree.
- The reference renderer is, as its own metadata states, not an
  intelligible singing voice: ASR recovers essentially nothing from
  its isolated vocals (every line at or above WER 1.0 in every run;
  the nonsense hypotheses Whisper produces for guide tones vary
  between runs, the recorded run's mean is 1.000, and an earlier
  run of the identical procedure measured 1.116, with no line in
  either run below 1.0). The
  lyric-fidelity target (targets.yaml: ASR WER <= 0.25 on isolated
  vocals) is therefore **not met by the current renderer**, and is
  met by the real voice the system is built to serve. Closing that
  gap is the learned vocal model's job; it plugs into the same
  `VocalRenderer` interface and will be scored by this same suite.
- Controls behave as controls must: wrong pairings fail loudly
  (1.609), silence scores a full 1.0, and degrading the audio raises
  the error rate. One per-clip exception, recorded for honesty: on
  C7 the noisy decode scored better than the clean one (0.125 vs
  0.250); the control is asserted on the subset mean, where the
  direction holds.

## 3. What this changes

- The calibration architecture works end to end on real audio:
  gate, fit, aggregation, and transfer all function, and the
  corrections measurably help. Its identification stage and its
  effect size do not yet match the synthetic proof, and the
  per-word track path has a real defect. All three are now measured
  facts with suites that will catch regressions or improvements.
- Lyric fidelity is now a number with an instrument, a held-out
  set, and a target, instead of a proxy and a placeholder. The
  number for the shipped renderer is bad, and it is printed here
  rather than rounded down.
