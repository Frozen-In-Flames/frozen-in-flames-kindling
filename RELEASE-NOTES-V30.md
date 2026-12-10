# Kindling V30: The Voice Source

December 2026. V29 gave the renderer's vowels their phonics
identity, and the identification defect closed. The rendered
vocals still measured ASR word error rate 1.000 against the 0.25
lyric-fidelity target. V30 is the version that goes after the
reason, which the V29 record already pointed at: everything
underneath the vowel identity was still a harmonic stack, and a
stack is not a voice source.

## Why

The diagnosis was measured, not guessed, on the renderer's own
output against the owner's real takes of the same lines
(docs/real-audio-measurements.md, V30 section). Four defects, all
in the source:

1. Envelope dynamics nearly flat (10 ms RMS p95/p50 of 1.2 to 1.4
   rendered, 6.4 and 16.2 real). No consonant gaps, no
   transients, nothing to segment on.
2. Energy piled at the fundamental (52 to 64 percent below
   300 Hz, against 6 to 37 percent real; the 1 to 2 kHz band at
   4 to 5 percent against 21 to 33 percent). Eight sine
   harmonics top out near 2.1 kHz, so the upper formants the
   phonics layer defines had almost nothing to shape.
3. Consonants held 14 to 16 percent of syllable time, lumped
   before the vowel. Codas never landed. A stop was one 30 ms
   burst: no closure, no voicing bar, no aspiration.
4. No glottal source at all: no pulse waveform, no open and
   close asymmetry, no cycle-synchronous aspiration, and the
   2 to 8 kHz band measured noise-flat where a voice is
   structured.

## What was built

**The glottal source** (`kindling/vocals/source.py`). An
LF-model pulse train, solved rather than drawn: for each
performance (Tp, Te, Ta from the belt and breathiness controls)
the growth factor and return rate are found by bisection so the
flow is non-negative, peaks once, and returns to zero at the
period end. A spectral tilt rides the source, the standard
formant-synth control for the LF derivative's low harmonic
concentration; with it, the rendered IY F2 peak lands about
18 dB under F1, where the V29 stack measured 28 dB. Aspiration
noise is gated by the pulse's own open phase, so breath rides
the cycle.

**The tract** (same module). A cascade of two-pole resonators
in the Klatt convention (bandwidths 90/110/140 Hz for F1/F2/F3,
fixed F4/F5 presence resonators, coefficients re-solved in
short blocks along the trajectory with state carried across
blocks, one makeup gain per call from the cascade's own
response), closed by a radiation stage. The phonics layer's
trajectories now drive resonances instead of weighting
harmonics. A steady vowel's spectral tilt measures -2.6 dB per
octave against the real voice's -3.0 to -3.9.

**Consonant articulation** (`kindling/vocals/renderer.py`).
Every consonant is a timed segment in its real position, at
natural durations scaled together when a note is short. Stop
closures are silent, or carry a voicing bar on voiced stops.
Bursts are shaped by place of articulation. The voice-onset
interval is aspiration filtered through the tract posture of
the coming vowel. Fricatives are spectrally shaped noise with
glottal voicing mixed into the voiced ones. Affricates are
closure plus frication. Nasals are murmur through their locus
posture; liquids and glides are formant transitions into and
out of the vowel; codas render after the vowel, where they
belong. Stress is amplitude structure: unstressed nuclei sit
well under stressed ones, and vibrato fades in after onset the
way a singer's does.

The new source's properties are regression-pinned in
tests/test_source.py: pulse periodicity and sharpness, flow
balance, closure silence, burst and fricative high-band energy,
the voicing bar, the coda closure window, the F2 depth bar.

## The measurement, unchanged harness

Same fixtures, same faster-whisper instrument, same held-out
set, same negative controls, same 0.25 target stated in
advance:

| quantity | V28 | V29 | V30 | target |
|----------|-----|-----|-----|--------|
| real voice held-out mean WER | 0.113 | 0.113 | 0.113 | <= 0.25 |
| rendered vocals mean WER | 1.000 | 1.000 | 1.046 | <= 0.25 |

The target is not met, and this release does not claim
otherwise. Per-clip rendered WER is 1.0 on nine of twelve clips
and above 1.0 on three, where the excess is insertion error:
the ASR now produces more words than the line contains. No
held-out line recovered.

What the source change did, measured: every diagnosed defect
moved the right way (dynamics doubled, sub-300 Hz pileup gone,
upper formants energized, consonants articulated in time), and
the failure changed character for the third time. V28's ASR
heard fricative strings; V29's heard isolated fragments; V30's
hears fluent, word-shaped hallucinations with the right
syllable counts and occasional near-miss content, and isolated
words land their consonants while front vowels still read as
back ("sheet" heard as "shoot"). A control run bounds the
reading: the web demo's independent formant synth, measured on
the same terms, transcribed "sheet" as silence and the first
line as "BEEP BEEP BEEP BEEP BEEP BEEP BEEP". The remaining gap
is the distance between rule-based formant synthesis and the
phonetic detail ASR learned from real voices. That is what a
learned model behind the VocalRenderer interface is for, and
the renderer's metadata warning prints the measured 1.046
plainly, as it printed 1.000 before.

Calibration and identification are untouched in V30 (the web
stack did not change, and its suites re-ran green), so the V29
record stands: identification closed on all seven real takes,
ratios 0.930 / 0.934 / 0.935 / 1.031, the 0.5 synthetic bar
still open. The web demo is unchanged in this version.

## Suites

Python 270 passed with the ASR instrument (258 at V29; the
increment is the 12 source tests), 265 passed and 1 skipped
without it. Web: v26 80/80, v27 31/31, v29 17/17, real-take
18/18.
