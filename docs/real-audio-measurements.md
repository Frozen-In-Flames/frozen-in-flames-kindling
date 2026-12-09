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

## V29: the phonics layer (December 2026)

The owner's diagnosis of the numbers above, stated when they
landed: you need to form vowels before you can form words; if you
cannot form words, convert the vowels into their phonics. V29
builds that layer and re-runs this document's measurements against
it. What the layer is: each target vowel is converted to its
phonics representation, the phoneme plus its formant structure
(F1/F2/F3 targets and the transitions between them, including locus
keys from neighbouring voiced consonants), in one published table
shared by both stacks (`kindling/vocals/phonics.py`,
`web/js/phonics.js`). The Python renderer renders that trajectory;
the web identifier judges against that representation.

### Identification, re-measured (defect 1: CLOSED)

Identification now scores two terms separately against each
candidate's reference render: level (the formant pattern after one
global log shift is removed) and shape (the trajectory). A
challenger replaces the read vowel only if it also clears the
decisiveness bar: at most 0.6 of the runner-up candidate's total
(`DECISIVE_RATIO`, stated here before the numbers it judges). The
same takes, the same estimator, the same fixtures:

| take | truth | V28 produced | V29 produced | exception V28 | exception V29 |
|------|-------|--------------|--------------|---------------|---------------|
| boat | OW | OW | OW | no | no |
| go | OW | OW | OW | no | no |
| note | OW | OW | OW | no | no |
| show | OW | AW | OW | no | no |
| soul | OW | EY | OW | YES | no |
| cool | UW | AW | UW | YES | no |
| house | AW | AW | AW | no | no |

All seven takes now agree with the vowel actually sung, and no
take mints an exception. Two of the three corrections are the
identification layer itself (soul, cool); the third is a reading
correction: the web G2P read "show" by its "ow" team rule (AW)
while the Python G2P has always carried the word as an exception
(SH OW), and the web dictionary now carries it too, so the stacks
agree on the word before identification starts.

Why the bar holds where the old rule failed: on these takes the
winning candidate's winner-to-runner-up ratio is 0.86 or higher
(soul 0.92, boat 0.90, go 0.94, note 0.94, show 0.95, cool 0.86,
house 1.00), which is to say the estimator cannot separate the
field on a single list-read take, and under V29 an inseparable
field cannot rewrite a reading. Where separation is real it is not
close: the synthetic "frozen" case (a produced OW against a read
AA, V27 suite) wins at 0.06 of its runner-up and still mints its
exception, and the fabricated near-tie and clear-win cases are
pinned in tests-web/v29.test.mjs. The misses above are now
regression assertions in tests-web/real-take.test.mjs section 6
(18/18; the section only recorded in V28).

### Calibration ratios, re-measured (defect 2: unchanged)

| measurement | V28 | V29 | bar |
|-------------|-----|-----|-----|
| boat end-to-end ratio | 0.930 | 0.930 | < 1.0 |
| go end-to-end ratio | 0.934 | 0.934 | < 1.0 |
| note transfer ratio | 0.935 | 0.935 | < 1.0 |
| house specificity ratio | 1.031 | 1.031 | >= 1.0 |

The fit's targets did not move in V29, so the ratios did not move;
identification no longer interferes with them, which is the change.
The distance to the synthetic suite's 0.5 bar is not closed: the
estimator still compresses these takes toward one region of the
space (every take measures F1 within 450-670 Hz whatever vowel was
sung), and the fit still saturates its clamp against that. This
stays on the record as an open item, next to the per-word track
measurability limit from section 6.

### Intelligibility, re-measured (the harness unchanged)

Same fixtures, same ASR instrument (faster-whisper base, local
copy), same held-out set, same negative controls, same thresholds
stated in advance (real voice at or under 0.25; rendered vocals are
read against the same 0.25 lyric-fidelity target in targets.yaml):

| quantity | V28 | V29 | target |
|----------|-----|-----|--------|
| real voice held-out mean WER | 0.113 | 0.113 | <= 0.25 |
| rendered vocals mean WER | 1.000 | 1.000 | <= 0.25 |

Per-clip rendered WER is 1.0 on all twelve clips in both versions;
the full per-clip record is regenerated by the suite into
tests/fixtures/voice/intelligibility-results.json. The hypotheses
changed in character (V29 hears isolated fragments: "So" on C7,
"Shuffle, Shuffle" on C6, "oop oop oop oop" on C4, against V28's
fricative strings), but no held-out line recovered an additional
word, and the mean did not move.

What did move, measurably, is the vowel structure in the rendered
signal, which is what this version claimed to change: at a fixed
pitch the rendered energy ratio between the high-F2 region
(1900-2700 Hz) and the low-F2 region (650-1050 Hz) orders by the
phonics targets (IY 0.052, UW 0.017, AA 0.005), and an OW render's
F2 arrival-band energy ratio rises from 0.138 in its early window
to 0.391 in its late window, the glide travelling in the audio.
Pinned in tests/test_phonics.py. The honest summary is the same
shape as V28's: the instrument, the fixtures, and the real voice
did not move, the renderer's vowels now carry their identity, and
identity alone does not make a harmonic reference synth a voice.
Everything beyond vowel identity (consonant articulation,
amplitude and pitch dynamics, the temporal texture ASR is trained
on) is what a learned model behind the VocalRenderer interface
remains the path to, and the renderer's metadata warning still
states the measured 1.000 plainly.

### Suites at V29

Python 258 passed with the ASR instrument installed (247 at V28;
the increment is the phonics suite and the updated honesty pin).
Web: v26 80/80, v27 31/31, v29 17/17, real-take 18/18. CI now runs
the v29 and real-take suites alongside v26 and v27. Cache-bust
tags moved to ?v=9 across the web app and suites.
