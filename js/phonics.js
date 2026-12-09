// Phonics layer (V29). The owner's diagnosis when the V28 numbers
// landed: you need to form vowels before you can form words; if you
// cannot form words, convert the vowels into their phonics.
//
// A vowel's phonics representation is its phoneme plus its formant
// structure: the F1/F2/F3 targets and the transition between them.
// phonemes.js already carries that structure as data (steady targets
// for monophthongs, two-target trajectories for diphthongs); this
// module makes it the thing identification runs against.
//
// V28 identification compared the sample's raw measured endpoints
// against reference renders' raw measured endpoints, one combined
// distance. On real takes that minted exceptions over correct
// readings ("soul" read as EY, "cool" as AW): the estimator compresses
// and shifts a real voice's formants in ways a single endpoint
// distance cannot tell apart from a different vowel. Identification
// here scores a candidate on the two terms that make up a phoneme's
// structure, separately:
//   level: how far the sample's formant pattern sits from the
//     candidate's, after removing one global log shift (vocal tracts
//     differ in size; a phoneme is its relative structure, not its
//     absolute Hz in one reference voice). The candidate's expected
//     pattern comes from its reference render measured through the
//     same estimator when one exists, so estimator bias is shared by
//     both sides; otherwise from its canonical targets, warped.
//   shape: how far the sample's trajectory (early to late, per
//     formant, in log space) sits from the candidate's trajectory.
//     A glide is part of the phoneme: OW moves, UW holds still, and
//     the shape term is where that is judged.
// The total is the two terms combined. Neither term alone is the
// identification; the structure is both.

import {
  VOWEL_FORMANTS, DIPHTHONG_FORMANTS, warpVowelTarget,
} from "./phonemes.js?v=9";

const LOG_W = [1, 1, 0.5]; // F3 is estimated noisily; it advises, not rules

// The phonics form of one vowel phoneme: its trajectory keys over
// its own span (u in [0, 1]), at the same key positions the renderer
// uses for the same phoneme (render.js buildFormantTrack).
export function phonicsFor(ph) {
  if (DIPHTHONG_FORMANTS[ph]) {
    const [a, b] = DIPHTHONG_FORMANTS[ph];
    return {
      ph, kind: "glide",
      keys: [{ u: 0.22, f: a.slice() }, { u: 0.85, f: b.slice() }],
    };
  }
  if (VOWEL_FORMANTS[ph]) {
    return { ph, kind: "steady", keys: [{ u: 0.5, f: VOWEL_FORMANTS[ph].slice() }] };
  }
  return null;
}

export const CANDIDATE_VOWELS = [
  ...Object.keys(VOWEL_FORMANTS), ...Object.keys(DIPHTHONG_FORMANTS),
];

// The candidate's expected observation: the endpoints identification
// compares the sample against. With a reference render measured
// through the same estimator (calibrate.js builds one per candidate),
// those measured endpoints carry the estimator's bias on both sides.
// Without one, the canonical phonics trajectory, warped into the
// voice's observed space, is the expectation.
export function candidatePoints(ph, references = null, observedTargets = []) {
  const ref = references ? references[ph] : null;
  if (ref) {
    return DIPHTHONG_FORMANTS[ph]
      ? { early: ref.early, late: ref.late }
      : { early: ref.median, late: ref.median };
  }
  const spec = phonicsFor(ph);
  if (!spec) return null;
  if (spec.kind === "glide") {
    return {
      early: warpVowelTarget(spec.keys[0].f, observedTargets),
      late: warpVowelTarget(spec.keys[1].f, observedTargets),
    };
  }
  const c = warpVowelTarget(spec.keys[0].f, observedTargets);
  return { early: c, late: c.slice() };
}

// The two phonics terms for one candidate against one measured
// nucleus ({early, late}). Level removes the best single global log
// shift before measuring what is left; shape compares trajectories.
export function phonicsTerms(observation, points) {
  const sample = [observation.early, observation.late];
  const cand = [points.early, points.late];
  let ssum = 0, wsum = 0;
  const ratios = [];
  for (let k = 0; k < 2; k++) {
    for (let j = 0; j < 3; j++) {
      const r = Math.log(sample[k][j] / cand[k][j]);
      ratios.push([r, LOG_W[j]]);
      ssum += LOG_W[j] * r;
      wsum += LOG_W[j];
    }
  }
  const shift = ssum / wsum;
  let lss = 0;
  for (const [r, w] of ratios) lss += w * (r - shift) ** 2;
  const level = Math.sqrt(lss / wsum);
  let sss = 0, sw = 0;
  for (let j = 0; j < 3; j++) {
    const ds = Math.log(sample[1][j] / sample[0][j]);
    const dc = Math.log(cand[1][j] / cand[0][j]);
    sss += LOG_W[j] * (ds - dc) ** 2;
    sw += LOG_W[j];
  }
  const shape = Math.sqrt(sss / sw);
  return { total: Math.sqrt(level * level + shape * shape), level, shape, shift };
}

// Score every candidate vowel against one measured nucleus, in
// phonics terms: { PH: { total, level, shape, shift } }.
export function scoreByPhonics(measurement, observedTargets, references = null) {
  const out = {};
  for (const ph of CANDIDATE_VOWELS) {
    const points = candidatePoints(ph, references, observedTargets);
    if (points) out[ph] = phonicsTerms(measurement.nucleus, points);
  }
  return out;
}
