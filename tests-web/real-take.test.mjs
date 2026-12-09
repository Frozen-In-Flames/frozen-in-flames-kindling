// Kindling V28: word calibration on REAL recorded takes.
//
// V27 proved the calibration solver on mock samples fabricated with
// the synth itself, which is partly circular: the estimator, the
// solver, and the sample all live in the same synthetic world. This
// suite runs the identical pipeline on real audio: single-word takes
// cut from the voice owner's own recorded corpus (see
// tests/fixtures/voice/README.md for provenance), scored against
// ground truth that exists independently of the system (the word he
// actually said).
//
// Thresholds are stated BEFORE the results they judge, here and in
// each section. The claims asserted are the design's own claims:
//   * the quality gate accepts a clean real take and refuses real
//     silence, writing no calibration data on a refusal;
//   * differential identification names the vowel the owner actually
//     produced on the words asserted below;
//   * a correction fitted from a real take moves the render measurably
//     closer to that take (endpoint-distance ratio < 1.0);
//   * corrections aggregate across words and transfer to a word with
//     no take of its own (ratio < 1.0), as offsets only;
//   * the fit is specific: it does not pull the render toward a
//     different word's take (wrong-take ratio >= 1.0).
// One V27 bar is deliberately NOT asserted: the synthetic end-to-end
// bar (ratio <= 0.5). On real takes the measured ratios are ~0.93.
// That gap is a finding, recorded in docs/real-audio-measurements.md,
// not a threshold this suite quietly lowers: the assertion here is
// the directional claim the design makes, and the magnitude shortfall
// stays on the record.
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { synthVocalNote } from "../web/js/render.js?v=9";
import { mulberry32, freqToMidi } from "../web/js/audio.js?v=9";
import { analyzeWordSample } from "../web/js/analysis.js?v=9";
import {
  calibrationSummary, resolveNoteCalibration, readingForWord,
} from "../web/js/calibration.js?v=9";
import { solveWordCalibration } from "../web/js/calibrate.js?v=9";

const SR = 44100;
const FIXTURES = new URL("../tests/fixtures/voice/takes/", import.meta.url);
let pass = 0, fail = 0;
const check = (name, cond, detail = "") => {
  if (cond) { pass++; console.log(`ok   - ${name}`); }
  else { fail++; console.log(`FAIL - ${name} ${detail}`); }
};
const record = (name, value) => console.log(`rec  - ${name}: ${value}`);

function loadWav(name) {
  const buf = readFileSync(new URL(name, FIXTURES));
  let off = 12, dataOff = -1, dataLen = 0;
  while (off < buf.length - 8) {
    const id = buf.toString("ascii", off, off + 4);
    const len = buf.readUInt32LE(off + 4);
    if (id === "data") { dataOff = off + 8; dataLen = len; break; }
    off += 8 + len + (len % 2);
  }
  const out = new Float32Array(dataLen / 2);
  for (let i = 0; i < out.length; i++) out[i] = buf.readInt16LE(dataOff + i * 2) / 32768;
  return out;
}
const sha = (name) => createHash("sha256").update(readFileSync(new URL(name, FIXTURES))).digest("hex").slice(0, 12);

const W3 = [1, 1, 0.5];
const logDist = (a, b) => Math.sqrt(a.reduce((s, v, i) => s + W3[i] * Math.log(v / b[i]) ** 2, 0));
const avgMeasure = (makeBuf) => {
  let acc = null;
  for (const seed of [11, 22, 33]) {
    const m = analyzeWordSample(makeBuf(seed), SR);
    if (!m.ok) return null;
    if (!acc) acc = { early: [0, 0, 0], late: [0, 0, 0], median: [0, 0, 0] };
    for (let j = 0; j < 3; j++) {
      acc.early[j] += m.nucleus.early[j] / 3;
      acc.late[j] += m.nucleus.late[j] / 3;
      acc.median[j] += m.nucleus.median[j] / 3;
    }
  }
  return acc;
};
const endpointDist = (a, b) => 0.5 * (logDist(a.early, b.early) + logDist(a.late, b.late));

function solveReal(word) {
  const mono = loadWav(`${word}.wav`);
  const measurement = analyzeWordSample(mono, SR);
  const res = solveWordCalibration({
    calibration: null, word, mono, sampleRate: SR,
    observedTargets: [], source: "uploaded", audioSha: sha(`${word}.wav`),
  });
  return { mono, measurement, res };
}
function endToEnd(word, calibration, takeMono) {
  const reading = readingForWord(word);
  const nuc = reading.groups.findIndex(g => g.nucleus >= 0);
  const phonemes = reading.groups[nuc].phonemes;
  const meas = analyzeWordSample(takeMono, SR);
  const midi = Math.round(freqToMidi(meas.nucleus.f0));
  const dur = Math.max(0.5, Math.min(1.1, meas.wordDur || 0.65));
  const cal = resolveNoteCalibration(calibration, { word, chunkIndex: nuc, phonemes });
  const smp = avgMeasure(() => takeMono);
  const cor = avgMeasure(s => synthVocalNote(
    { syllable: "", phonemes, midi, dur, word, chunkIndex: nuc, cal }, mulberry32(s), {}));
  const pln = avgMeasure(s => synthVocalNote(
    { syllable: "", phonemes, midi, dur }, mulberry32(s), {}));
  return { ratio: endpointDist(cor, smp) / endpointDist(pln, smp), cal, phonemes };
}

// ---------------------------------------------------------------------
// 1. Quality gate on real audio. A clean real take is accepted; the
// real silence window from the same recording is refused with a
// reason, and the refusal writes no calibration data.
{
  const boat = solveReal("boat");
  check("real boat take accepted by the quality gate", boat.measurement.ok,
    boat.measurement.reason || "");
  const gap = loadWav("gap.wav");
  const refused = solveWordCalibration({
    calibration: null, word: "boat", mono: gap, sampleRate: SR,
    observedTargets: [], source: "uploaded",
  });
  check("real silence refused with a reason",
    !!refused.refused && /silent/i.test(refused.refused), refused.refused || "accepted");
  const sum = calibrationSummary(refused.calibration);
  check("refusal writes no exceptions or offsets",
    sum.rejected === 1 && Object.keys(refused.calibration.exceptions).length === 0 &&
    Object.keys(refused.calibration.phonemeOffsets).length === 0);
}

// ---------------------------------------------------------------------
// 2. Identification against ground truth. The owner said "boat" and
// "go"; both are OW words and the rules already read them as OW, so
// the claim is narrow and checkable: differential identification
// confirms the produced vowel is the one actually in the recording.
const solved = {};
for (const word of ["boat", "go"]) {
  solved[word] = solveReal(word);
  check(`${word}: produced vowel identified as OW`,
    solved[word].res.produced?.ph === "OW", solved[word].res.produced?.ph || "refused");
  check(`${word}: no exception minted (reading was already right)`,
    !solved[word].res.exception);
}

// ---------------------------------------------------------------------
// 3. End to end on real takes. Threshold: the calibrated render's
// endpoint distance to the real take is less than the plain render's
// (ratio < 1.0). The V27 synthetic bar (<= 0.5) is printed alongside
// as a record; it is not met on real audio and is not asserted.
for (const word of ["boat", "go"]) {
  const { ratio } = endToEnd(word, solved[word].res.calibration, solved[word].mono);
  record(`${word} end-to-end ratio (real take)`, ratio.toFixed(3));
  check(`${word}: calibrated render closer to the real take than plain (ratio < 1.0)`,
    ratio < 1.0, `ratio=${ratio.toFixed(3)}`);
}

// ---------------------------------------------------------------------
// 4. Transfer on real audio. Calibrate "boat", then "go" (two real
// takes, one shared vowel), then resolve "note", which has a real
// take but was never calibrated on. Threshold: offsets only (no
// track, no reading override), and the transferred render is closer
// to the real note take than the plain render (ratio < 1.0).
{
  let cal = solved.boat.res.calibration;
  const goMono = loadWav("go.wav");
  cal = solveWordCalibration({
    calibration: cal, word: "go", mono: goMono, sampleRate: SR,
    observedTargets: [], source: "uploaded",
  }).calibration;
  const noteMono = loadWav("note.wav");
  const { ratio, cal: resolved } = endToEnd("note", cal, noteMono);
  record("note transfer ratio (real takes)", ratio.toFixed(3));
  check("note resolves aggregated offsets only",
    !!resolved?.offsets?.OW && !resolved.track && !resolved.phonemes,
    JSON.stringify({ offsets: !!resolved?.offsets, track: !!resolved?.track }));
  check("transferred correction brings note closer to its real take (ratio < 1.0)",
    ratio < 1.0, `ratio=${ratio.toFixed(3)}`);
}

// ---------------------------------------------------------------------
// 5. Specificity (negative control). Boat's calibration, measured
// against the real take of a DIFFERENT word ("house", a different
// vowel), must not improve: wrong-take ratio >= 1.0. A fit that pulls
// every render toward every take would be a magnet, not a fit.
{
  const houseMono = loadWav("house.wav");
  const reading = readingForWord("boat");
  const nuc = reading.groups.findIndex(g => g.nucleus >= 0);
  const phonemes = reading.groups[nuc].phonemes;
  const boatMeas = analyzeWordSample(solved.boat.mono, SR);
  const midi = Math.round(freqToMidi(boatMeas.nucleus.f0));
  const dur = Math.max(0.5, Math.min(1.1, boatMeas.wordDur || 0.65));
  const cal = resolveNoteCalibration(solved.boat.res.calibration,
    { word: "boat", chunkIndex: nuc, phonemes });
  const wrong = avgMeasure(() => houseMono);
  const cor = avgMeasure(s => synthVocalNote(
    { syllable: "", phonemes, midi, dur, word: "boat", chunkIndex: nuc, cal }, mulberry32(s), {}));
  const pln = avgMeasure(s => synthVocalNote(
    { syllable: "", phonemes, midi, dur }, mulberry32(s), {}));
  const ratio = endpointDist(cor, wrong) / endpointDist(pln, wrong);
  record("boat calibration vs house take (wrong-take ratio)", ratio.toFixed(3));
  check("calibration does not pull the render toward the wrong take (ratio >= 1.0)",
    ratio >= 1.0, `ratio=${ratio.toFixed(3)}`);
}

// ---------------------------------------------------------------------
// 6. Identification regression (V29). In V28 this section only
// recorded: the identifier missed on all three probed words (show
// read AW for a sung OW, soul produced EY, cool produced AW) and the
// soul and cool misses minted exceptions over correct readings. V29
// identification runs against the phonics representation (level and
// shape terms, decisiveness over the field), and "show" is read OW
// in this stack's exception dictionary as it already was in the
// Python G2P's. Thresholds, stated before the results: all three
// words identify as the vowel actually sung, and none of them mints
// an exception.
for (const [word, truth] of [["show", "OW"], ["soul", "OW"], ["cool", "UW"]]) {
  const { res } = solveReal(word);
  check(`${word}: produced vowel identified as ${truth}`,
    !res.refused && res.produced?.ph === truth,
    res.refused ? `refused: ${res.refused}` : res.produced?.ph);
  check(`${word}: no exception minted`, !res.exception,
    res.exception ? JSON.stringify(res.exception.phonemesByChunk) : "");
}

console.log(`RESULT real-take: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
