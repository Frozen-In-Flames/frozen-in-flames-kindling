# V28: Real-audio proof

## Why

Two of this system's load-bearing proofs were still missing, and
both were missing in the same way: they had only ever run on audio
the system made itself.

- V27's word calibration was proven on mock samples fabricated
  with the same synth the solver fits, a partly circular proof.
  Nothing had ever run the pipeline on a real recorded take.
- Part 7's intelligibility acceptance path (render a line,
  transcribe the isolated vocals with ASR, score word error rate)
  had the computation and the interface but no ASR plugged into
  it, so lyric fidelity was a proxy score and a placeholder.

V28 builds both measurements on the one authority that is not the
system: the voice owner's own recorded corpus, with ground truth
text that exists independently of anything Kindling computed.
Fixtures, provenance, and the calibration/held-out split are
documented in `tests/fixtures/voice/README.md`; fixtures
regenerate from the corpus with `tools/extract_voice_fixtures.py`.
The full numbers live in `docs/real-audio-measurements.md`.

## What was built

- **Real-take calibration suite** (`tests-web/real-take.test.mjs`,
  12/12). The V27 pipeline, unchanged, on real single-word takes
  cut from the owner's read word list: quality gate accepts a real
  take and refuses real silence writing no data; differential
  identification confirms the produced vowel on "boat" and "go";
  fitted corrections bring the renders measurably closer to the
  real takes (endpoint-distance ratios 0.930 and 0.934);
  corrections from two takes aggregate and transfer to "note",
  a word with a real take that was never calibrated on (0.935);
  and the fit is specific, showing no pull toward a different
  word's take (wrong-take ratio 1.031).
- **ASR intelligibility suite**
  (`tests/test_real_audio_intelligibility.py`, 5/5 with the
  instrument installed, skipping cleanly without it).
  faster-whisper (Whisper base, int8, CPU) plugged into the
  `TranscriptionModel` interface, scoring the repo's own
  `wer_report` on held-out real clips and on rendered lines for
  the same texts, with wrong-pairing, silence, and noise
  degradation controls. The measured record is committed at
  `tests/fixtures/voice/intelligibility-results.json`.
- **The lyric-fidelity target is set.** `targets.yaml` carried it
  as TBD while `wer_report` scored against a placeholder that
  said targets.yaml owns the number. It owns it now: ASR WER
  <= 0.25 on isolated vocals, faster-whisper base, measured per
  `docs/real-audio-measurements.md`.

## Measured outcomes (the honest version)

- Real voice, held out: **WER 0.113** (0.030 punctuation
  normalized). The instrument reads the owner's real voice well;
  the ground truth and the instrument agree.
- Rendered vocals, same texts: **WER 1.000**. The reference
  renderer is not an intelligible singing voice, exactly as its
  own metadata has always stated, and now that is a measured
  number against a set target instead of a warning label. The
  target is not met by the current renderer. A learned vocal
  model is what meets it, through the same interface, scored by
  this same suite.
- Calibration on real takes helps, and by less than the
  synthetic proof promised: ratios ~0.93 against the V27 mock
  bar of 0.5, with fitted deltas saturating the solver's clamp.
- Vowel identification on real takes is unreliable: "show",
  "soul", and "cool" were misidentified (AW, EY, AW against
  truths OW, OW, UW), and two of the misses minted exceptions
  that rewrite correct readings. Recorded as a defect finding
  in the measurements doc.
- A per-word solved track can render a note the analyzer itself
  refuses (found on "note"); the aggregated-offsets path does
  not show this. Also recorded as a defect finding.

## Limits, stated plainly

- One corpus, one voice, read speech. The calibration takes are
  list-read words, not sung takes; V27 already notes formants do
  not depend on pitch, and sung-take calibration remains
  unmeasured.
- The intelligibility suite needs an ASR model download to run;
  without one it skips, so CI stays green while the committed
  results file carries the measured record.
- Whisper's decodes of guide-tone renders are unstable nonsense
  by nature; every line scored at or above WER 1.0 in every run,
  but the exact garbage varies, and the rendered mean with it
  (1.000 in the recorded run, 1.116 in an earlier one).
