# Kindling V29: The Phonics Layer

December 2026. V29 acts on the owner's diagnosis of the V28
measurements, stated when those numbers landed: you need to form
vowels before you can form words; if you cannot form words, convert
the vowels into their phonics.

## Why

V28 put real numbers on the table (docs/real-audio-measurements.md).
The owner's real voice, held out, scored ASR WER 0.113 against the
0.25 lyric-fidelity bar. The reference renderer scored 1.000: the
instrument heard nothing. Two defects were recorded alongside:

1. Vowel identification on real takes was unreliable. Show was read
   AW for a sung OW, soul was produced as EY, cool as AW, and the
   soul and cool misses minted calibration exceptions over readings
   that were already right.
2. The Python renderer's vowels were harmonic stacks with a fixed
   spectral rolloff. They carried no formant structure, so they
   carried no vowel identity for anything downstream to hear.

Both defects are the same defect seen from two sides: the system
worked with vowel labels where it needed vowel structure. V29 puts
the structure in, once, as a layer both stacks share.

## What was built

**The phonics representation** (`kindling/vocals/phonics.py`,
`web/js/phonics.js`). A vowel's phonics form is its phoneme plus its
formant structure: F1/F2/F3 targets for monophthongs, a two-target
trajectory for diphthongs keyed at the same span positions the
renderer uses (u = 0.22 and u = 0.85), evaluated by log-space
smoothstep interpolation. Neighbouring nasals, liquids, and glides
contribute locus keys at the syllable edges, so a trajectory starts
from the onset consonant's posture and travels toward the coda's
instead of starting cold. The tables are the published adult
reference targets the web phoneme layer already carried; the Python
layer now carries the same values, plus the Spanish five-vowel set
for the bilingual G2P. One set of numbers, both stacks.

**The Python renderer renders the trajectory**
(`kindling/vocals/renderer.py`). Each syllable's nucleus is
converted by `phonics_for_syllable`, and the harmonic source is
shaped per-sample by the moving F1/F2/F3, with the same resonance
weighting the web renderer uses. What changed in the signal is
measurable: at a fixed pitch, the rendered energy ratio between the
high-F2 region (1900-2700 Hz) and the low-F2 region (650-1050 Hz)
orders by the phonics targets (IY 0.052, UW 0.017, AA 0.005), and an
OW render's F2 arrival-band energy ratio rises from 0.138 early to
0.391 late, the glide travelling in the audio, not just in the
table. Pinned in `tests/test_phonics.py` (11 tests).

**Identification runs against the phonics representation**
(`web/js/phonics.js`, `web/js/calibration.js`). V28 scored one
combined endpoint distance between the sample and each candidate's
reference render. V29 scores the two terms that make up a phoneme's
structure, separately: level, the formant pattern distance after one
global log shift is removed (a phoneme is its relative structure,
not its absolute Hz in one voice), and shape, the trajectory
distance (a glide is part of the phoneme: OW moves, UW holds still).
Candidates are still judged against reference renders measured
through the same estimator, so estimator bias is shared by both
sides; the terms are what changed. The decision rule gained a
second bar alongside the margin rule that has stood since V27: a
challenger must also be decisive over the field, scoring at most
0.6 of the runner-up candidate's total (DECISIVE_RATIO). The
measured cases sit far from the bar on both sides: a vowel rendered
by this synth and measured back wins at 0.06 of its runner-up,
while every ambiguous real take in the V28 set sits at 0.86 or
above. A winner inside the field's noise is a ranking, not an
identification, and a single take that cannot tell two vowels apart
no longer rewrites a reading.

**Reading parity for "show".** The web G2P read "show" as AW by its
"ow" team rule; the Python G2P has always carried it as an
exception (SH OW). The web exception dictionary now carries it too,
so both stacks read the word the same way.

## Measured outcomes

Full record in docs/real-audio-measurements.md, V29 section. The
V28 harness ran unchanged: same fixtures, same ASR instrument, same
held-out set, same negative controls, same 0.25 bar stated in
advance.

- Vowel identification on the real takes: show OW, soul OW, cool
  UW, all correct, and zero exceptions minted across all seven
  probed takes (V28: three misses, two exceptions minted). The
  defect is closed, and the misses are now regression assertions in
  tests-web/real-take.test.mjs (18/18), with the decisiveness bar
  pinned on fabricated cases in tests-web/v29.test.mjs (17/17).
  Synthetic exception minting still works where it should: the V27
  "frozen" case, a clear produced OW against a read AA, still mints
  (v27 suite 31/31, v26 suite 80/80).
- Calibration end-to-end ratios on the real takes are unchanged:
  boat 0.930, go 0.934, note transfer 0.935, house specificity
  1.031. The fit's targets did not move; identification no longer
  interferes with them. The gap to the 0.5 synthetic bar is not
  closed by this version and stays on the record as an open item
  (the estimator compresses these takes toward one region of the
  space, and the fit still saturates its clamp against that).
- Intelligibility: real voice 0.113 (unchanged, as it must be: the
  instrument and the fixtures did not move). Rendered vocals 1.000,
  unchanged, against the 0.25 target. The phonics layer gives the
  renderer's vowels their identity; it does not make a harmonic
  reference synth into a voice, and the number says so. The
  hypotheses changed in character (isolated vowel-like fragments,
  "So" and "Oh", where V28 heard fricative noise), but no held-out
  line recovered a single additional word, and the renderer's own
  metadata warning still states the measured 1.000 plainly.
- Suites: Python 258 passed with the ASR instrument installed (247
  at V28), node v26 80/80, v27 31/31, v29 17/17, real-take 18/18.
  CI now runs the v29 and real-take web suites alongside v26 and
  v27.

## Limits

- Rendered-vocal intelligibility is not improved by this version,
  measured on the unchanged harness. What a learned vocal model
  behind the VocalRenderer interface remains the path to is
  everything beyond vowel identity: consonant articulation,
  amplitude and pitch dynamics, the temporal texture ASR is trained
  on. The phonics layer is the representation such a model consumes
  and the one its output can be identified against.
- Identification on the real takes now resolves by holding readings
  the field cannot separate, which is the honest outcome for single
  list-read takes measured through a compressing estimator. It does
  not prove the estimator can separate these vowels in this voice;
  the winner-to-runner-up ratios (0.86 to 1.00) say it mostly
  cannot, yet.
- The calibration fit still saturates its plus or minus 0.40 clamp
  on boat and go, and the end-to-end ratios still sit near 0.93
  against the 0.5 synthetic bar. Both stay open, recorded in the
  measurements doc.
