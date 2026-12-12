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

## V30: the voice source (December 2026)

V29 closed vowel identification and gave the renderer's vowels
their identity, and the rendered WER did not move: 1.000. V30
starts from a diagnosis of that failure, measured on the
renderer's own output against the owner's real takes of the same
lines (C1 and C7, rendered exactly as the harness renders them):

| measured property | real voice | V29 renderer |
|-------------------|------------|--------------|
| envelope dynamics (10 ms RMS p95/p50) | 6.4 / 16.2 | 1.4 / 1.2 |
| energy below 300 Hz | 36.5% / 6.0% | 63.9% / 52.1% |
| energy in 1 to 2 kHz | 21.2% / 33.4% | 3.9% / 4.6% |
| spectral flatness, 2 to 8 kHz | 0.44 / 0.46 | 0.78 / 0.79 |

Four defects, all in the source, none in the phonics layer:

1. No temporal structure: a static harmonic stack has no
   consonant gaps, no transients, and nearly flat dynamics, so
   there is nothing for a listener or an ASR to segment on.
2. Energy piled at the fundamental: eight sine harmonics at the
   sung pitch top out near 2.1 kHz, so the upper formants the
   phonics layer defines had almost no excitation to shape.
3. Consonants held 14 to 16 percent of syllable time, lumped into
   one segment before the vowel: codas never landed, and a stop
   was a single 30 ms burst with no closure, no voicing bar, and
   no aspiration over the voice-onset interval.
4. No glottal source: no pulse waveform, no open and close
   asymmetry, no cycle-synchronous aspiration. What high band
   energy existed measured noise-flat, where a voice is
   structured.

### What V30 builds

A source-filter voice (`kindling/vocals/source.py`), with the
phonics layer kept as the control surface:

* An LF-model glottal pulse train. The pulse is solved per
  performance (Tp, Te, Ta from the belt and breathiness
  controls): growth and return rate found by bisection so the
  flow is non-negative, peaks once, and returns to zero each
  period. A spectral tilt rides the source (the bare LF
  derivative measures H1/H9 of 26.8 dB; formant synthesizers
  carry an explicit tilt for this reason), and aspiration noise
  is gated by the pulse's own open phase.
* A formant resonator cascade (two-pole resonators in the Klatt
  convention, bandwidths 90/110/140 Hz, fixed F4/F5 presence
  resonators, one makeup gain per call from the cascade's own
  response) with a radiation stage. Measured on a steady vowel:
  spectral tilt -2.6 dB/octave against the real voice's -3.0 to
  -3.9 (the same cascade measured -8.7 before the radiation
  stage was added), and the IY F2 peak at about -18 dB under F1,
  where V29's stack measured -28 dB.
* Consonants as timed segments in their real positions, at
  natural durations scaled together when a note is short: stop
  closures (silent, or a voicing bar at gate 0.22 on voiced
  stops), place-shaped bursts, aspiration through the tract
  posture of the coming vowel, fricatives as spectrally shaped
  noise with glottal voicing mixed into the voiced ones,
  affricates as closure plus frication, nasals as murmur,
  liquids and glides as formant transitions, codas after the
  vowel where they belong. Stress is amplitude structure:
  unstressed nuclei sit at gate 0.55 against 1.0 stressed.

The source's properties are pinned in tests/test_source.py (12
tests: pulse periodicity 0.909 at the pitch lag against a 0.8
bar, pulse sharpness over a sine, closure silence, burst and
fricative high-band shares, the voicing bar, the coda closure
window, the F2 depth bar).

### The same measurements, after the source change

| measured property | real voice | V29 | V30 |
|-------------------|------------|-----|-----|
| envelope dynamics, C1 / C7 | 6.4 / 16.2 | 1.4 / 1.2 | 2.8 / 2.2 |
| energy below 300 Hz, C1 / C7 | 36.5% / 6.0% | 63.9% / 52.1% | 17.4% / 26.7% |
| energy in 1 to 2 kHz, C1 / C7 | 21.2% / 33.4% | 3.9% / 4.6% | 9.4% / 10.0% |
| spectral flatness 2 to 8 kHz, C1 / C7 | 0.44 / 0.46 | 0.78 / 0.79 | 0.16 / 0.18 |

Every diagnosed source defect moved the right way. Two honest
qualifications: the renders now carry more 4 to 8 kHz energy
than the fixtures do (the owner's takes are band-limited
recordings; the share is frication, and it is not a target to
match), and the line dynamics, while doubled, remain flatter
than the real voice's.

### Intelligibility, re-measured (the harness unchanged)

Same fixtures, same ASR instrument (faster-whisper base, local
copy), same held-out set, same negative controls, same 0.25
lyric-fidelity target stated in advance:

| quantity | V28 | V29 | V30 | target |
|----------|-----|-----|-----|--------|
| real voice held-out mean WER | 0.113 | 0.113 | 0.113 | <= 0.25 |
| rendered vocals mean WER | 1.000 | 1.000 | 1.046 | <= 0.25 |

The target is not met. Per-clip rendered WER is 1.0 on nine of
twelve clips and above 1.0 on three (C6 1.143, C7 1.125, C9
1.286); the mean above 1.0 is insertion error, because the ASR
now produces more words than the line contains. No held-out line
recovered. The full per-clip record is regenerated by the suite
into tests/fixtures/voice/intelligibility-results.json;
hypotheses vary slightly between runs (a V28-documented property
of the instrument on this audio), and the WER floor does not.

What changed is the character of the failure, for the third time.
V28's hypotheses were fricative strings. V29's were isolated
fragments. V30's are fluent, word-shaped hallucinations with the
right syllable counts and occasional near-miss content: C1 hears
"Oh, you're sick, and I sleep on the snowflames" (the slid /
smooth / planks region is in there, wrong), C7 hears "smash,
throw" inside its output for "The box was thrown beside the
parked truck", C9 hears a grammatical sentence for "Four hours
of steady work faced us". Isolated words show the same shape:
"sheet" is heard as "shoot" (the consonants land, the front
vowel reads as back), "boat", "show", "soul", and "house" all
read as "Oh". The instrument now hears a voice singing
something; it does not hear the words.

A control bounds the interpretation. The web demo's independent
formant synth (a separate implementation, segment-articulated
since V26) was rendered through the same instrument on the same
terms: "sheet" transcribed empty and C1 as "BEEP BEEP BEEP BEEP
BEEP BEEP BEEP". The V30 renderer is ahead of the independent
implementation on every line, and both sit at the same WER
floor. The remaining gap is therefore not one more missing
component in the source: it is the distance between rule-based
formant synthesis (whose formant bandwidths, coarticulation
depth, and spectral fine structure are approximations) and the
phonetic detail ASR models learned from real voices, at a sung
pitch and a slow syllable rate that are themselves far from the
instrument's training distribution. That is the gap a learned
model behind the VocalRenderer interface exists to close, and
the renderer's metadata warning states the measured 1.046
plainly.

### Calibration, unchanged

V30 does not touch the web stack, so the identification and
calibration measurements of section V29 stand as recorded:
identification closed on all seven real takes, calibration
ratios 0.930 / 0.934 / 0.935 / 1.031, the 0.5 synthetic bar
still open. The web suites re-ran green at V30 (below).

### Suites at V30

Python 270 passed with the ASR instrument installed (258 at V29;
the increment is the 12 source tests), 265 passed and 1 skipped
without it. Web: v26 80/80, v27 31/31, v29 17/17, real-take
18/18, all unchanged. The intelligibility harness's own tripwire
(rendered mean WER at or above 0.9, the record that the reference
renderer is not an intelligible singing voice) still holds and
was not rewritten.

## V31: the learned renderer behind the interface

V30's recorded conclusion was that the remaining gap is the
rule-based formant-synthesis class distance from real-voice
phonetic detail, and that the learned model behind the
`VocalRenderer` interface is the path. V31 builds that renderer:
`kindling/vocals/learned.py`, `LearnedVocalRenderer`, driving the
voice owner's own trained Piper/VITS voice model
(`aries-voice-tts`, epoch 499 ONNX at 22050 Hz, fine-tuned from
the Piper `en_US-amy-medium` base checkpoint on his own recorded
corpus, 63 items). That is training, not cloning: the weights
were learned from his recordings and are his. They are not
committed to this repository (63 MB, all rights reserved by the
artist); they are distributed in the `aries-voice-tts` repository
and its Offline Kit release, and the renderer loads them from a
caller path, the `KINDLING_VOICE_MODEL` environment variable, or a
sibling checkout. The reference renderer stays in the repo as the
control.

### The control surface, measured before it was built

The exported graph takes exactly three inputs: phoneme ids, their
length, and three scales (noise, length, duration noise). There
is no pitch input and no per-phoneme duration input. Design
experiments on the harness texts and on novel lines (below)
measured the options:

| Approach | Harness WER | Novel WER |
|----------|-------------|-----------|
| Model with its native espeak phonemes, natural timing | 0.134 | 0.120 |
| Whole line, length scale fitted to musical timing | 0.174 | 0.052 |
| Fitted timing plus TD-PSOLA pitch to 261.6 Hz (MIDI 60) | 0.182 | 0.135 |
| Fitted timing plus resample pitch shift | 0.784 | 0.424 |
| Word-by-word rendering placed on note spans | 0.448 | 0.252 |
| Kindling's pre-V31 G2P driving the model, natural timing | 1.298 | 1.326 |

Three conclusions. The model is intelligible when the phonemes
are right. Resampling pitch shift destroys intelligibility
because the formants move with the pitch; TD-PSOLA preserves
them. Word-by-word placement breaks coarticulation and measures
worse than whole-line rendering. And Kindling's old G2P was the
bottleneck: the model faithfully rendered wrong phonemes (rice
with a final K, she with EH). So V31 also rebuilds the English
G2P rule set in `kindling/vocals/g2p.py`: suffix allomorphs,
digraph classes, r-controlled vowels, silent-e lengthening,
open-syllable lengthening, unstressed reduction, function-word
stress, and stress heuristics, with a small irregular-word
lexicon. No harness or novel content word was added as an
exception; the readings come from general classes.

The shipped design follows the measurements. Kindling decides
the phoneme sequence, the stress marks, the total line duration
(fitted through the length scale, iterated to within 2 percent),
and the pitch contour (TD-PSOLA after the model). The model
decides per-phoneme durations inside the line and renders the
sound. At zero noise scales the graph is deterministic
(byte-identical across runs, verified), so zero is the default
and the seed is recorded without perturbing the render.

### Intelligibility, re-measured (the harness unchanged)

Same fixtures, same ASR instrument, same held-out set, same
negative controls, same 0.25 lyric-fidelity target stated in
advance. The learned renderer is measured alongside on the same
texts and the same notes (pitch 60, 120 bpm, seed 7).

One disclosure governs the learned renderer's harness number:
the harness clips C1 to C10, F1, and F11 are recordings from the
voice model's own training corpus, so for this renderer the set
is not held out and its number is not a held-out result. The
generalization measure is a novel-line set: six sentences
written for this measurement, never in the training corpus,
rendered and scored identically.

| quantity | V29 | V30 | V31 | target |
|----------|-----|-----|-----|--------|
| real voice held-out mean WER | 0.113 | 0.113 | 0.113 | <= 0.25 |
| reference renderer mean WER | 1.000 | 1.046 | 1.167 | <= 0.25 |
| learned renderer, harness texts (training-contaminated) | n/a | n/a | 0.244 | <= 0.25 |
| learned renderer, novel lines (generalization) | n/a | n/a | 0.101 | <= 0.25 |

The reference renderer's V31 number is a re-measurement under
the rebuilt G2P, recorded next to V30's 1.046 rather than
substituted for it; it remains at the WER floor, and the harness
tripwire (reference mean at or above 0.9) still holds. The
learned renderer's novel-line mean of 0.101 meets the 0.25
target on text the model never trained on. That is the claim,
stated with its basis: intelligible rendered lyrics at musical
timing and pitch, measured on novel lines. The harness number
0.244 is reported for the side-by-side record and carries its
contamination label wherever it appears.

Per-clip learned WER on the harness texts: C1 0.5 ("The birch
can no slim smooth planks": canoe is read with OW, a known G2P
defect in the final -oe class), C2 0.0, C3 0.1, C4 0.111, C5
0.0, C6 0.0, C7 0.25 ("inside the park truck" for "beside the
parked truck"), C8 0.25, C9 0.0, C10 0.222, F1 0.5, F11 1.0
(the punctuation artifact the real voice also scores:
"Victory!" against "Victory."). Novel lines: 0.0, 0.091,
0.091, 0.111, 0.2, 0.111. Two full suite runs of this
measurement are on record: the instrument varies run to run on
identical deterministic renders (harness 0.227 then 0.244,
novel 0.067 then 0.101, reference 1.182 then 1.167). Both runs
sit under the 0.25 target on the novel set; the table above
carries the later run, which is the regenerated record.
The full record is regenerated by the suite into
`tests/fixtures/voice/intelligibility-results.json`, contamination
note included.

### Pitch, timing, and long notes, measured

Novel lines at three melody pitches, PSOLA contour applied:

| Condition | Novel mean WER | Median F0 error |
|-----------|---------------|-----------------|
| Natural register (no pitch control) | 0.113 | about 128 Hz, roughly an octave below MIDI 60 |
| PSOLA to MIDI 48 (130.8 Hz) | 0.067 | +9 to +23 cents |
| PSOLA to MIDI 60 (261.6 Hz) | 0.067 | -5 to -14 cents |
| PSOLA to MIDI 72 (523.3 Hz) | 0.163 | -24 cents (spot line) |

Timing: the length-scale fit lands the rendered line within 2
percent of the musical span in the measured renders. A slow
line stretched to an 8.3 second span rendered at 8.255 seconds
and transcribed exactly (WER 0.0). The limit is real and
measured: a single word held to a 6.0 second span hit the
length-scale clamp (4.0) and rendered 3.90 seconds, with the
shortfall stated in the render metadata. Long-note stability
beyond that clamp is UNPROVEN, and the renderer says so instead
of stretching silently.

### What remains UNPROVEN

- Sung timbre. This is a speech model driven at musical timing
  and pitch. Intelligibility at pitch is measured above; whether
  it sounds like singing is a listening judgment no instrument
  here has made.
- Belt, breathiness, whisper, legato: no model input drives
  them. Setting them produces a metadata warning naming them
  unhonored, never silent acceptance.
- Vibrato: the contour modulates the PSOLA target, but vibrato
  quality is unmeasured.
- Per-phoneme timing: model-internal, scaled globally. The
  interface claim is line duration and pitch contour, nothing
  finer.
- Spanish: symbol mapping exists, the model is English-trained,
  quality UNPROVEN.
- Calibration ratios and the 0.5 synthetic bar: unchanged from
  V29/V30 (web stack untouched). The identification closure
  stands.

### Suites at V31

Web suites unchanged and green: v26 80/80, v27 31/31, v29
17/17, real-take 18/18. The web demo does not change in V31, so
no demo deploy accompanies this version. Python counts are
recorded in `RELEASE-NOTES-V31.md`.

## V32: sung quality, working the V31 UNPROVEN list

V31 met the lyric-fidelity target on novel lines and left sung
timbre, belt, breathiness, whisper, legato, vibrato quality,
Spanish quality, and long-note stability UNPROVEN, the controls
warning as unhonored because the exported graph has no input for
them. V32 works that list from the control surface that exists:
measured post-model transforms in `kindling/vocals/sung.py`, a
legato pitch contour, delayed-onset vibrato, and TD-PSOLA stretch
for held notes past the length-scale clamp. Each item below is
either implemented with its measurement, or closed with the exact
blocker. Nothing was accepted silently and no control is a
renamed no-op: every transform's acoustic effect is pinned in
`tests/test_sung.py`.

### Intelligibility, re-measured (the harness unchanged)

Same fixtures, same ASR instrument, same held-out set, same
negative controls, same 0.25 lyric-fidelity target stated in
advance. The learned renderer's defaults changed in one respect:
vibrato now has a delayed per-note onset and the pitch contour
glides between notes at the default legato. On the harness's
single-pitch notes the glide has nothing to glide between; the
vibrato change is real and the number below includes it.

| quantity | V30 | V31 | V32 | target |
|----------|-----|-----|-----|--------|
| real voice held-out mean WER | 0.113 | 0.113 | 0.113 | <= 0.25 |
| reference renderer mean WER | 1.046 | 1.167 | 1.167 | <= 0.25 |
| learned renderer, harness texts (training-contaminated) | n/a | 0.244 | 0.205 | <= 0.25 |
| learned renderer, novel lines (generalization) | n/a | 0.101 | 0.082 | <= 0.25 |

The contamination disclosure from V31 stands unchanged: the
harness clips are in the voice model's training corpus, so that
number is not a held-out result; the novel lines are the
generalization measure. The instrument varies run to run on
identical deterministic renders (V31 measured novel 0.101 and
0.067 in two runs; a V32 variant run measured the base novel
mean at 0.052), and every run sits under the target. Two V32
harness runs measured the learned numbers identically (0.205
harness, 0.082 novel) and the reference renderer at 1.286 and
1.167; the table carries the second run, which is the
regenerated record. The reference number stays at the floor
either way, and its tripwire assertion still holds.

### The controls, measured

Novel-line mean WER at each setting, same lines and instrument
as the harness novel set. The base row is the variant run's own
base, recorded so the comparisons are inside one run.

| setting | novel mean WER |
|---------|---------------|
| base (defaults) | 0.052 |
| belt 1.0 | 0.101 |
| breathiness 1.0 | 0.082 |
| breathiness 0.0 | 0.067 |
| whisper 0.5 | 0.235 |
| whisper 1.0 | 0.222 |
| vibrato off | 0.067 |
| belt 0.7 with breathiness 0.65 | 0.032 |
| legato 0, melody with pitch movement | 0.128 |
| legato 0.7 (default), same melody | 0.082 |
| legato 1.0, same melody | 0.082 |

Every control extreme stays under the 0.25 target. Two honest
qualifications. Whisper is the closest to the target, at both
half and full: unvoicing costs intelligibility even with the
formant envelope retained, and the number says so. And the
first breathiness mix did not pass: at the control's extreme it
measured 0.395, above target, so the aspiration mix was reduced
and re-measured at 0.082 before shipping. A control that
destroys the words at its extreme is not honored, it is broken;
the measurement caught it and the mix changed.

Acoustic effects on one novel line, base against each transform:

| quantity | base | belt 1.0 | breathiness 1.0 | breathiness 0.0 | whisper 1.0 |
|----------|------|----------|-----------------|-----------------|-------------|
| spectral tilt, dB per octave | -6.3 | -3.7 | -5.1 | -6.5 | -3.8 |
| energy share 2 to 5 kHz | 0.034 | 0.150 | 0.063 | 0.034 | 0.082 |
| energy share 5 to 10 kHz | 0.003 | 0.020 | 0.011 | 0.001 | 0.008 |
| periodicity at the pitch lag | 0.347 | 0.307 | 0.317 | 0.349 | -0.014 |

Belt is the pressed, brighter balance it claims to be (tilt
toward flat, presence share multiplied, envelope compressed,
RMS matched so it is not loudness). Breathiness adds aspiration
in both directions from the model's own baseline. Whisper takes
periodicity to zero, which is unvoiced, while retaining the
spectral envelope; phase randomization alone left the harmonic
comb in the magnitude and periodicity survived it, so the
shipped transform lifter-filters the cepstrum to keep the
formant envelope and discard the comb.

Legato: the largest pitch step at an octave note boundary is
1102 cents per 10 ms frame at legato 0, 149 cents at the 0.7
default, 109 cents at legato 1.0, and the contour still arrives
within 150 cents of target 150 ms after the boundary at the
default. The melody WER rows above show the glide also helps
the words.

### Vibrato, measured

The V31 contour ramped vibrato in once from the line start, at
full depth on short notes and held notes alike. V32 delays the
onset 0.22 s inside each note and ramps over 0.35 s. On a 6.0
second held note at the defaults (5.5 Hz, 35 cents), the
rendered F0 deviation over the held middle measures rate 5.5
Hz, depth 33.6 cents, regularity 0.995 (share of spectral power
at the dominant rate). Those sit inside the usual sung ranges
(about 4.5 to 6.5 Hz, tens of cents). Negative control: the
same render with vibrato off measures depth 16.5 cents at
regularity 0.103, so the measurement distinguishes vibrato from
drift and jitter, and the synthetic controls in the test suite
pin the same distinction.

### Long notes past the clamp

V31: a word held to a 6.0 second span hit the length-scale
clamp (4.0) and rendered 3.90 seconds, shortfall in metadata.
V32 stretches the steady vowel segment by TD-PSOLA grain
repetition inside the vowel, WSOLA aligned, dwelling in the
steadiest part of the region. The same span now renders 6.0
seconds. The steady region measured 0.159 s and was stretched
by a factor of about 29. Join and stability checks on the
render: envelope coefficient of variation 0.087 over the held
middle, periodicity at pitch 0.77, largest sample step 0.134
located in the original coda release at 5.59 s rather than at
a join (99.9th percentile step 0.039). ASR hears the held word
as a long vowel ("Haaaau!"): duration, pitch continuity, and
join quality are measured and met, and word identity at that
extreme is partial, stated here instead of claimed.

Chunk looping was tried first and rejected on measurement:
repeating a 0.146 s vowel chunk modulated the envelope at about
8 Hz and read as false vibrato (7.8 Hz) in the F0 track, and
varying the repeat lengths did not remove it. Grain repetition
is period-synchronous and stamps no low repetition rate.

### Sung timbre: what moved, what blocks the rest

Measured against the owner's real takes where they exist, with
the limit stated first: the corpus takes are spoken list reads
and sentences, not sung lines, so there is no sung ground truth
in this repo to measure timbre against. What can be measured:

* Pitch-contour smoothness: the step-to-glide change above. A
  sung line does not teleport between pitches; now neither does
  the contour, at a rate the legato control sets.
* Sustained-vowel stability: envelope variation 0.087 and
  periodicity 0.77 across a four-second held middle, F0 median
  within about 5 cents of target.
* Formant behavior on long notes: the spectral centroid of the
  held vowel darkens from about 1190 to 760 Hz across four
  seconds. The dwell mapping reduced the drift (linear mapping
  measured 1199 to 653 Hz) and did not eliminate it, because
  the stretch dwells in a speech vowel that was articulated
  heading for its coda. A singer holds a vowel posture; the
  model never produced one to hold.
* Onset shape: attack times on single words are in the same
  range as the real takes (rendered "go" about 120 ms to 90
  percent of peak envelope; real takes measured 30 to 305 ms
  across three words), too small a sample to claim more.

The blocker for the rest is exact: this is a speech model.
Transforms shape its output; they do not give it a singer's
formant tuning, register behavior, or vowel postures held
independent of consonant context, and no instrument here has
made the listening judgment. Sung timbre stays UNPROVEN as a
listening judgment, with the measurable parts above now on
record instead of asserted.

### Spanish, measured

The phonics layer carries a Spanish five-vowel set and the G2P
has real stress rules, so Spanish was measured rather than
assumed. Six novel Spanish lines, written for this measurement,
rendered through the learned renderer and scored by the same
instrument with its Spanish setting:

| line | WER |
|------|-----|
| El río plateado cruza la ciudad tranquila. | 0.857 |
| La música lleva la memoria más lejos que el camino. | 0.900 |
| Contamos siete estrellas sobre el puerto antes de la cena. | 0.900 |
| La niña pequeña guarda un libro amarillo en su mochila. | 1.000 |
| El fuego y el hielo comparten la misma ventana brillante. | 0.800 |
| Nosotros cantamos una canción nueva bajo la luna llena. | 1.111 |
| mean | 0.928 |

That is unintelligible, and the record says so. The
measurement did find and fix real G2P defects on the way: the
palatal nasal was dropped entirely, the syllable cut split the
ch/ll/rr digraphs, gu ate its glide before a/o, articles and
prepositions carried primary stress, Spanish syllables carried
no word boundaries, and a diphthong syllable received two stress
marks in the symbol stream. Each fix is pinned in
tests/test_vocals.py. The number barely moved, because the
blocker is the model: it was fine-tuned on an English corpus,
and Spanish symbol sequences are out of its distribution.
Alternatives measured and not shipped: mapping Spanish vowels
to the nearest English symbols scored 0.833 against 0.867 on
the same three lines, inside instrument variance and less
Spanish; changing tempo and using the model's natural register
did not rescue two test lines either (0.7 to 2.0 across
conditions). Spanish quality remains UNPROVEN, and what it
needs is named: Spanish training material for the voice, not
another transform.

### What remains UNPROVEN

- Sung timbre as a listening judgment, for the reasons above.
- Spanish quality: measured 0.928 mean WER, blocker is the
  English-trained model.
- Per-phoneme timing: model-internal, scaled globally, as in
  V31.
- Calibration ratios and the 0.5 synthetic bar: unchanged from
  V29 to V31 (web stack untouched). The identification closure
  stands.

### Suites at V32

Python 295 passed with the ASR instrument and the voice model
available (281 at V31; the increment is the 12 sung-expression
tests and 2 Spanish G2P tests), 284 passed and 6 skipped
without them. Web: v26 80/80, v27 31/31, v29 17/17, real-take
18/18, all unchanged. The web demo does not change in V32, so
no demo deploy accompanies this version.

## V33: harmonic paradigms

The owner's direction after the V32 report: "Maybe if Kindling had
ways to do Harmonic Paradigms then it would solve that current
issue you were saying." The V32 issues were sung timbre (listening
judgment UNPROVEN) and Spanish (0.928, English-trained model).
Paradigms address the sung side; they do not fix Spanish and do
not by themselves prove sung timbre. What is measured here is
whether harmony voices land on paradigm notes, whether the stack
is consonant and in key, and whether the lead stays intelligible
with harmonies present.

Before V33 the `harmonies` control was a fixed chromatic shift, a
major third above every note whatever the key. It is kept as
`chromatic_parallel`, the negative control. The paradigm engine
(`kindling/vocals/harmony.py`) works in diatonic step space:
diatonic third, diatonic sixth, octave double, fifth pedal,
chord tone over a progression with smallest-leap voice leading,
contrary motion around the tonic, quartal stack. Chromatic lead
notes snap to the nearest scale tone, ties down, and the snap is
reported. Harmony voices sing the same phonemes and timing at
paradigm pitches, behind the lead by level (default 0.45) and
pan (spread default 0.6), with added breathiness, halved belt,
and offset vibrato. The learned renderer synthesizes the model
once per line; harmony voices are pitch and expression variants
of that one synthesis. Stems are returned beside the mix.

### Harmony pitch accuracy

Learned renderer stems, one sustained note per render, lead
pitches 60, 64, 67, 69 in C major, all voices of each paradigm,
vibrato and legato at 0, autocorrelation F0 (widened past 600 Hz
for octave-up voices) over the middle of each note. Mean
absolute error: fifth pedal 2.0 cents, diatonic sixth 3.5,
contrary motion 3.6, quartal stack 4.3, diatonic third 4.6,
chord tone 4.6, octave double 8.2. Largest single error 45.6
cents (octave double above lead 69, target 81). 63 of 64 harmony
notes measured; one stem segment read unvoiced to the estimator
and is counted, not hidden. Two estimator designs were measured
and rejected on the way: autocorrelation with a subharmonic guard
octave-jumped down on bright voices, and harmonic-sum spectral
scoring favored subharmonics. The plain autocorrelation estimator
the repo already uses, widened in range, is what stands.

### Consonance, and the control that proves the metric

Over a C major scale lead, all voices: diatonic third, diatonic
sixth, and octave double measure consonant fraction 1.0 and
scale membership 1.0. Fifth pedal 0.625 consonant (tension
against the pedal is the paradigm), contrary motion 0.625, chord
tone 0.5 (seconds against non-chord lead notes), quartal stack
0.0 (fourths against the lead count dissonant in the metric, as
in two-voice counterpoint; stated in the module). Every
paradigm's scale membership is 1.0, in major and in natural
minor, pinned in tests. The negative control, the pre-V33 fixed
+4 semitone shift on the same lead, measures consonant fraction
1.0 and scale membership 0.5. Interval consonance alone cannot
tell the control from a paradigm; scale membership can. Both
numbers are therefore reported wherever either appears.

### Lead intelligibility with harmonies present

Novel lines under harness conditions (pitch 60, 120 bpm, seed 7,
faster-whisper base), default harmony level: lead alone 0.067 in
this run, diatonic third one voice 0.082, diatonic third two
voices 0.143, chord tone two voices 0.113. All under the
pre-stated 0.25 target, beside V32's lead-alone 0.082. Harmonies
cost intelligibility, two voices more than one, and the cost is
on the record rather than tuned away.

### Regression gate

| quantity | V32 | V33 |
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

### What remains UNPROVEN

- Sung timbre as a listening judgment. Paradigms structure the
  stack with measured pitch accuracy and consonance; whether it
  sounds like singing is the owner's call, and there is still no
  sung reference in the corpus.
- Spanish quality: unchanged from V32 (0.928, English-trained
  model). Harmony voices would harmonize an unintelligible lead.
  It needs Spanish training material, not a paradigm.
- Independent harmony phrasing: per-phoneme timing is
  model-internal, so harmony voices share the lead's timing
  exactly.
- Calibration ratios and the 0.5 synthetic bar: unchanged. The
  web stack and demo do not change in V33.

### Suites at V33

Python 316 passed with the ASR instrument and the voice model available (295 at V32; the increment is the 21 harmonic paradigm tests), 305 passed and 6 skipped without them. Web: v26 80/80, v27 31/31, v29 17/17, real-take 18/18, all unchanged. The web demo does not change in V33, so no demo deploy accompanies this version.
