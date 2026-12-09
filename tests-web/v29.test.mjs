// Kindling V29 (web v9): the phonics layer.
//
// Thresholds are stated BEFORE the results they judge, in the header
// of each section. What V29 changes, and what these sections pin:
//  1. A vowel's phonics form is its phoneme plus its formant
//     structure: steady targets for monophthongs, a two-target
//     trajectory for diphthongs, at the renderer's own key times.
//  2. Identification scores that structure in two terms, level
//     (shift-invariant) and shape (the trajectory), against reference
//     renders measured through the same estimator, or canonical
//     warped targets when no reference exists.
//  3. A challenger replaces the read vowel only when it is decisive
//     over the field, not merely better than the incumbent: at most
//     DECISIVE_RATIO of the runner-up's total. The fabricated cases
//     below pin both sides of that bar: a clear winner mints, a
//     near-tie holds. The real-take side of the same bar is pinned
//     in real-take.test.mjs (the V28 exception-minting misses).
import {
  VOWEL_FORMANTS, DIPHTHONG_FORMANTS,
} from "../web/js/phonemes.js?v=9";
import {
  phonicsFor, candidatePoints, phonicsTerms, scoreByPhonics, CANDIDATE_VOWELS,
} from "../web/js/phonics.js?v=9";
import {
  identifyProducedVowel, decideProduced, DECISIVE_RATIO,
} from "../web/js/calibration.js?v=9";

let pass = 0, fail = 0;
const check = (name, cond, detail = "") => {
  if (cond) { pass++; console.log(`ok   - ${name}`); }
  else { fail++; console.log(`FAIL - ${name} ${detail}`); }
};
const near = (a, b, eps) => Math.abs(a - b) <= eps;

// ---------------------------------------------------------------------
// 1. Phonics forms. Thresholds: a diphthong's keys are exactly its
// two published targets at u = 0.22 and u = 0.85; a monophthong's key
// is its published target; a consonant has no phonics form.
{
  const ow = phonicsFor("OW");
  check("OW is a glide", ow?.kind === "glide");
  check("OW keys sit at the renderer's key times",
    ow.keys.length === 2 && near(ow.keys[0].u, 0.22, 1e-9) && near(ow.keys[1].u, 0.85, 1e-9));
  check("OW keys are its two published targets",
    ow.keys[0].f.every((v, j) => v === DIPHTHONG_FORMANTS.OW[0][j]) &&
    ow.keys[1].f.every((v, j) => v === DIPHTHONG_FORMANTS.OW[1][j]));
  const iy = phonicsFor("IY");
  check("IY is steady at its published target",
    iy?.kind === "steady" && iy.keys[0].f.every((v, j) => v === VOWEL_FORMANTS.IY[j]));
  check("a consonant has no phonics form", phonicsFor("K") === null);
  check("the candidate field is every vowel in the tables",
    CANDIDATE_VOWELS.length ===
      Object.keys(VOWEL_FORMANTS).length + Object.keys(DIPHTHONG_FORMANTS).length);
}

// ---------------------------------------------------------------------
// 2. The two terms. Thresholds: an observation sitting exactly on a
// candidate's expected points scores under 0.01 total; the same
// observation scored against a steady candidate that only matches
// its endpoint pays a shape term over 0.1 (the glide is part of the
// phoneme); a uniform log shift of the whole observation is removed
// by the level term (under 0.01 against its own candidate).
{
  const owPts = candidatePoints("OW", null, []);
  const obs = { early: owPts.early.slice(), late: owPts.late.slice() };
  const self = phonicsTerms(obs, owPts);
  check("an exact match scores ~0 total", self.total < 0.01, `total=${self.total}`);
  const uwPts = { early: owPts.late.slice(), late: owPts.late.slice() };
  const asSteady = phonicsTerms(obs, uwPts);
  check("a glide scored as steady pays shape > 0.1", asSteady.shape > 0.1,
    `shape=${asSteady.shape.toFixed(3)}`);
  const shifted = {
    early: obs.early.map(v => v * 1.3), late: obs.late.map(v => v * 1.3),
  };
  const shiftedSelf = phonicsTerms(shifted, owPts);
  check("a uniform shift is absorbed by the level term", shiftedSelf.level < 0.01,
    `level=${shiftedSelf.level.toFixed(4)}`);
  check("the shift is reported, not hidden", near(shiftedSelf.shift, Math.log(1.3), 0.01),
    `shift=${shiftedSelf.shift.toFixed(3)}`);
  const scores = scoreByPhonics({ nucleus: obs }, []);
  check("scoreByPhonics covers the whole field",
    Object.keys(scores).length === CANDIDATE_VOWELS.length);
  check("scoreByPhonics ranks the true vowel first",
    Object.entries(scores).sort((a, b) => a[1].total - b[1].total)[0][0] === "OW");
}

// ---------------------------------------------------------------------
// 3. Decisiveness. Fabricated references: every candidate's expected
// points are the sample's own endpoints offset on F1 only, so shape
// is 0 and the total is set by the offset (total ~= 0.49 * offset).
// Thresholds: a challenger at ~0.02 total against a runner-up at
// ~0.20 mints; a challenger at ~0.10 against a runner-up at ~0.11
// (ratio above DECISIVE_RATIO) holds to the read vowel even though
// it beats the incumbent by the margin rule.
{
  const base = { early: [500, 1100, 2400], late: [460, 1000, 2350] };
  const mkRefs = (offsets) => {
    const refs = {};
    for (const ph of CANDIDATE_VOWELS) {
      const d = offsets[ph] ?? 0.6;
      const pt = [base.early.map((v, j) => v * Math.exp(j === 0 ? d : 0)),
                  base.late.map((v, j) => v * Math.exp(j === 0 ? d : 0))];
      refs[ph] = { early: pt[0], late: pt[1], median: pt[0] };
    }
    return refs;
  };
  const measurement = { nucleus: base };
  const clearRefs = mkRefs({ EY: 0.04, AY: 0.4, OW: 0.6 });
  const clear = decideProduced({
    measurement, observedTargets: [], references: clearRefs, currentVowel: "OW",
  });
  check("a decisive challenger replaces the reading", clear.ph === "EY" && !clear.heldByMargin,
    `ph=${clear.ph} held=${clear.heldByMargin}`);
  const tieRefs = mkRefs({ EY: 0.2, AY: 0.225, OW: 0.42 });
  const tieId = identifyProducedVowel(measurement, [], tieRefs);
  check("the near-tie winner is EY on points", tieId.ph === "EY", tieId.ph);
  check("the near-tie ratio is above the decisiveness bar",
    tieId.score > DECISIVE_RATIO * tieId.runnerUp.score,
    `ratio=${(tieId.score / tieId.runnerUp.score).toFixed(2)}`);
  const tie = decideProduced({
    measurement, observedTargets: [], references: tieRefs, currentVowel: "OW",
  });
  check("a near-tie challenger is held to the read vowel",
    tie.ph === "OW" && tie.heldByMargin, `ph=${tie.ph} held=${tie.heldByMargin}`);
  const own = decideProduced({
    measurement, observedTargets: [], references: clearRefs, currentVowel: "EY",
  });
  check("the read vowel winning outright is not a hold",
    own.ph === "EY" && !own.heldByMargin);
}

console.log(`RESULT v29: ${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
