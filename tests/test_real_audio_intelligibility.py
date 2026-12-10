"""Held-out intelligibility measurement on real audio (V28).

Part 7's acceptance path is: render a line, transcribe the isolated
vocals with a real ASR model, and score word error rate against the
lyric text. Until now that path had no ASR plugged into it, so the
only intelligibility numbers in the suite came from the deterministic
proxy. This module plugs a real ASR (faster-whisper) into the
TranscriptionModel interface and runs the path on audio whose ground
truth exists independently of the system:

  * held-out REAL voice samples: clips from the voice owner's own
    recorded corpus that the calibration work never touched
    (tests/fixtures/voice/heldout/, split documented in that
    directory's README). ASR WER against the corpus transcript is
    the reference point: how intelligible the real voice is to the
    same instrument.
  * RENDERED lines for the same texts from the reference renderer,
    scored identically. The gap between the two numbers is the
    measured lyric-fidelity state of the current renderer.

Thresholds, stated before the results they judge:
  * real-voice mean WER <= 0.25 (the Part 1 placeholder threshold
    that wer_report carries and targets.yaml now owns);
  * rendered mean WER >= 0.9 and greater than the real-voice mean
    (the reference renderer declares itself "not an intelligible
    singing voice"; the measurement must show that gap, and a
    future learned renderer is what closes it);
  * negative controls: hypotheses scored against the WRONG texts
    must average WER >= 0.8 and above the correct pairing; silence
    must score WER 1.0; white noise at 0 dB SNR must raise the mean
    WER on the control subset. A measurement that cannot fail is
    not a measurement.

V29: the procedure is unchanged in every particular (same fixtures,
same ASR, same held-out set, same controls, same thresholds). What
changed is the renderer under test: its vowels are now formed by the
phonics layer (kindling/vocals/phonics.py), each target vowel
converted to its phoneme plus its F1/F2/F3 targets and transitions
and rendered as a defined formant trajectory. The outcome is
recorded next to V28's in docs/real-audio-measurements.md.

V30: the procedure is unchanged again. What changed is the source
under the phonics layer: the harmonic stack is replaced by a
source-filter voice (kindling/vocals/source.py: LF glottal pulse,
formant resonator cascade, articulated consonant segments). The
outcome is recorded next to V29's in the same document: the
rendered mean WER is 1.046 against the 0.25 target, so the
tripwire below still holds and still means what it says.

V31: the procedure is unchanged for the real voice and the
reference renderer, and the learned renderer (the owner's trained
Piper/VITS voice model behind the same VocalRenderer interface,
kindling/vocals/learned.py) is measured alongside on the same
texts, same notes (pitch 60, 120 bpm, seed 7), same instrument.
Two disclosures belong with its number. First, the harness texts
are corpus clips C1..C10, F1, F11, and those recordings are in the
voice model's training corpus (aries-voice-tts corpus/, 63 items):
for the learned renderer this set is therefore NOT held out, and
its harness number must not be read as a held-out result. The
generalization measure is the novel-line set below: sentences
written for this measurement, never in the training corpus,
rendered and scored identically. Second, the English G2P rule set
was rebuilt in V31 (the learned model renders the phonemes it is
given, so G2P errors are word errors); the reference renderer's
number is re-measured under the new G2P and recorded next to
V30's 1.046, not silently substituted for it.

The suite skips cleanly when no ASR is installed: the instrument is
a measurement tool, not an engine dependency. To run it:
    pip install faster-whisper
    KINDLING_ASR_MODEL=/path/to/model pytest tests/test_real_audio_intelligibility.py
Measured numbers from the reference run live in
tests/fixtures/voice/intelligibility-results.json and
docs/real-audio-measurements.md.
"""

from __future__ import annotations

import json
import os
import re
import wave
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("faster_whisper", reason="ASR instrument not installed")

from faster_whisper import WhisperModel  # noqa: E402

from kindling.vocals import (  # noqa: E402
    LearnedVocalRenderer,
    ReferenceVocalRenderer,
    phonemize,
)
from kindling.vocals.alignment import align_lyric_line  # noqa: E402
from kindling.vocals.intelligibility import (  # noqa: E402
    TranscriptionModel,
    word_error_rate,
    wer_report,
)

FIXTURES = Path(__file__).parent / "fixtures" / "voice" / "heldout"
RESULTS = Path(__file__).parent / "fixtures" / "voice" / "intelligibility-results.json"
DEGRADED_SUBSET = ["C1", "C3", "C7"]

# Novel lines for the learned renderer: written for this measurement,
# never in the voice model's training corpus. This is the learned
# renderer's generalization set; the harness clips above are in its
# training data and are labeled as such in the record.
NOVEL_LINES = [
    "The silver river bends around the quiet mountain town.",
    "She packed a yellow notebook and two pencils for the journey.",
    "Frozen fire and melting ice can share the same bright window.",
    "We counted seven stars above the harbor before dinner.",
    "The engineer tested the bridge with careful hands and patience.",
    "Music carries memory farther than the road can travel.",
]


def _load_wav(path: Path):
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0, sr


def _resample(x: np.ndarray, sr_in: int, sr_out: int = 16000) -> np.ndarray:
    n_out = int(round(len(x) * sr_out / sr_in))
    spec = np.fft.rfft(x)
    y = np.zeros(n_out // 2 + 1, dtype=complex)
    m = min(len(spec), len(y))
    y[:m] = spec[:m]
    return (np.fft.irfft(y, n_out) * (n_out / len(x))).astype(np.float32)


def _normalized(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).split()


def _normalized_wer(reference: str, hypothesis: str) -> float:
    return word_error_rate(" ".join(_normalized(reference)),
                           " ".join(_normalized(hypothesis)))


class FasterWhisperASR(TranscriptionModel):
    """faster-whisper plugged into the Part 7 TranscriptionModel seat."""

    def __init__(self, model_path: str):
        self._model_path = model_path
        self._model = WhisperModel(model_path, device="cpu",
                                   compute_type="int8")

    @property
    def model_id(self) -> str:
        name = os.path.basename(os.path.normpath(self._model_path))
        if "base" in name:
            return "faster-whisper base (int8, CPU)"
        return f"faster-whisper {name} (int8, CPU)"

    def transcribe(self, audio: np.ndarray, sample_rate: int,
                   language: str) -> str:
        mono = np.asarray(audio, dtype=np.float32)
        if mono.ndim == 2:
            mono = mono.mean(axis=1)
        segments, _ = self._model.transcribe(
            _resample(mono, sample_rate), language=language, beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()


@pytest.fixture(scope="module")
def asr():
    model_path = os.environ.get("KINDLING_ASR_MODEL", "base")
    try:
        return FasterWhisperASR(model_path)
    except Exception as exc:  # model not downloaded / not loadable
        pytest.skip(f"ASR model unavailable: {exc}")


@pytest.fixture(scope="module")
def manifest():
    return json.loads((FIXTURES / "manifest.json").read_text())


@pytest.fixture(scope="module")
def measured(asr, manifest):
    """Run the full measurement once; every test asserts on the record."""
    renderer = ReferenceVocalRenderer()
    try:
        learned = LearnedVocalRenderer()
    except Exception:
        learned = None  # weights are the artist's, not in this repo
    rows = []
    for clip_id, text in manifest.items():
        audio, sr = _load_wav(FIXTURES / f"{clip_id}.wav")
        real = wer_report(text, asr, audio, sr, "en")
        syllables = phonemize(text, "en")
        notes = [{"pitch": 60, "start_beats": float(i), "duration_beats": 0.9}
                 for i in range(len(syllables))]
        line = align_lyric_line(text, notes, language="en")
        line["bpm"] = 120.0
        out = renderer.render_line("voice_aries", line, {}, seed=7)
        rendered = wer_report(text, asr, out["audio"]["samples"],
                              out["audio"]["sample_rate"], "en")
        row = {
            "id": clip_id, "text": text,
            "real_wer": real["wer"], "real_hypothesis": real["hypothesis"],
            "real_wer_normalized": round(_normalized_wer(text, real["hypothesis"]), 3),
            "rendered_wer": rendered["wer"],
            "rendered_hypothesis": rendered["hypothesis"],
        }
        if learned is not None:
            learned_out = learned.render_line("voice_aries", line, {},
                                              seed=7)
            learned_rep = wer_report(
                text, asr, learned_out["audio"]["samples"],
                learned_out["audio"]["sample_rate"], "en")
            row["learned_wer"] = learned_rep["wer"]
            row["learned_hypothesis"] = learned_rep["hypothesis"]
        rows.append(row)
    record = {
        "asr_model": asr.model_id,
        "clips": rows,
        "real_mean_wer": round(float(np.mean([r["real_wer"] for r in rows])), 3),
        "rendered_mean_wer": round(float(np.mean([r["rendered_wer"] for r in rows])), 3),
    }
    if learned is not None:
        record["learned_mean_wer"] = round(
            float(np.mean([r["learned_wer"] for r in rows])), 3)
        record["learned_harness_note"] = (
            "harness clips C1..C10, F1, F11 are in the voice model's "
            "training corpus; this number is not a held-out result. "
            "See novel_lines for the generalization measure.")
        novel_rows = []
        for text in NOVEL_LINES:
            syllables = phonemize(text, "en")
            notes = [{"pitch": 60, "start_beats": float(i),
                      "duration_beats": 0.9}
                     for i in range(len(syllables))]
            line = align_lyric_line(text, notes, language="en")
            line["bpm"] = 120.0
            out = learned.render_line("voice_aries", line, {}, seed=7)
            rep = wer_report(text, asr, out["audio"]["samples"],
                             out["audio"]["sample_rate"], "en")
            novel_rows.append({"text": text, "learned_wer": rep["wer"],
                               "learned_hypothesis": rep["hypothesis"]})
        record["novel_lines"] = novel_rows
        record["learned_novel_mean_wer"] = round(
            float(np.mean([r["learned_wer"] for r in novel_rows])), 3)
    RESULTS.write_text(json.dumps(record, indent=1))
    return record


def test_real_voice_held_out_wer(measured):
    """The real voice, held out, is intelligible to the instrument."""
    assert measured["real_mean_wer"] <= 0.25, measured["real_mean_wer"]
    for row in measured["clips"]:
        assert row["real_wer"] <= 1.0  # recorded per clip in the results file


def test_rendered_vocals_measure_unintelligible(measured):
    """The reference renderer's gap is measured, not asserted away.

    V29 included: with the phonics layer forming its vowels the
    renderer still measures unintelligible on this instrument (mean
    WER 1.000 against the 0.25 bar, recorded in
    docs/real-audio-measurements.md). This assertion is the tripwire:
    the day a renderer actually approaches the bar, it fails here
    and forces the record to be rewritten rather than passing in
    silence."""
    assert measured["rendered_mean_wer"] >= 0.9, measured["rendered_mean_wer"]
    assert measured["rendered_mean_wer"] > measured["real_mean_wer"]


def test_learned_renderer_measured(measured):
    """The learned renderer, same harness, number on the record.

    Skips when the artist's weights are not available locally (they
    are not committed to this repository). The harness number is
    training-contaminated for this renderer (see module docstring);
    the assertion that carries the claim is the novel-line mean
    against the same 0.25 lyric-fidelity target.
    """
    if "learned_mean_wer" not in measured:
        pytest.skip("learned voice model weights not available")
    assert measured["learned_mean_wer"] < measured["rendered_mean_wer"]
    assert measured["learned_novel_mean_wer"] <= 0.25, \
        measured["learned_novel_mean_wer"]


def test_wrong_pairing_control(measured):
    """Scoring hypotheses against the wrong texts must fail loudly."""
    rows = measured["clips"]
    wrong = [word_error_rate(rows[i]["text"],
                             rows[(i + 1) % len(rows)]["real_hypothesis"])
             for i in range(len(rows))]
    assert float(np.mean(wrong)) >= 0.8
    assert float(np.mean(wrong)) > measured["real_mean_wer"]


def test_silence_control(asr, manifest):
    report = wer_report(manifest["C1"], asr,
                        np.zeros(44100, dtype=np.float32), 44100, "en")
    assert report["wer"] == 1.0
    assert report["hypothesis"] == ""


def test_degradation_control(asr, manifest, measured):
    """0 dB SNR white noise raises the mean WER on the control subset."""
    rng = np.random.RandomState(3)
    clean, degraded = [], []
    by_id = {r["id"]: r for r in measured["clips"]}
    for clip_id in DEGRADED_SUBSET:
        audio, sr = _load_wav(FIXTURES / f"{clip_id}.wav")
        rms = float(np.sqrt(np.mean(audio ** 2)))
        noise = rng.randn(len(audio)).astype(np.float32) * rms
        rep = wer_report(manifest[clip_id], asr, audio + noise, sr, "en")
        clean.append(by_id[clip_id]["real_wer"])
        degraded.append(rep["wer"])
    assert float(np.mean(degraded)) > float(np.mean(clean)), (degraded, clean)
