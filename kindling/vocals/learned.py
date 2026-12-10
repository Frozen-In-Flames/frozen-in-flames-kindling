"""Learned vocal renderer (V31): the owner's trained voice model
behind the VocalRenderer interface.

Design, measured before it was built (docs/real-audio-measurements.md,
V31 section):

* The model is the owner's own Piper/VITS voice model
  (aries-voice-tts, epoch 499 ONNX, 22050 Hz), fine-tuned from the
  Piper en_US-amy-medium base checkpoint on his own recorded corpus.
  That is training, not cloning: the weights were learned from his
  recordings and are his. The weights are not committed to this
  repository (63 MB, all rights reserved by the artist); they are
  distributed in the aries-voice-tts repository and its Offline Kit
  release, and this renderer loads them from a path the caller
  supplies, the KINDLING_VOICE_MODEL environment variable, or a
  sibling aries-voice-tts checkout.
* The exported graph takes exactly three inputs: phoneme ids, their
  length, and three scales (noise, length, duration noise). There is
  no pitch input and no per-phoneme duration input. So the control
  surface is split honestly:
    - Kindling decides the phoneme sequence (G2P + phonics syllable
      structure), the stress marks, the total line duration (fitted
      through the length scale), and the pitch contour.
    - The model decides per-phoneme durations inside the line and
      renders the sound.
    - Pitch is applied after the model by TD-PSOLA to the melody
      contour. Measured: PSOLA to middle C (261.6 Hz, an octave over
      the model's natural register) keeps the line intelligible
      (WER 0.182 harness / 0.135 novel with espeak phonemes in the
      design experiment), where resampling pitch shift destroys it
      (0.784 / 0.424) and word-by-word placement breaks coarticulation
      (0.448 / 0.252). Whole-line rendering with a fitted length
      scale and PSOLA pitch is therefore the design.
* Determinism: at zero noise scales the graph is deterministic
  (verified byte-identical across runs), so the default noise scales
  are zero and the seed is recorded but does not perturb the render.
  Non-zero noise scales make the graph stochastic in a way the seed
  cannot control; the metadata says so when they are used.
* What this is not: a singing model. It is a speech model driven at
  musical timing and pitch. V32 works the V31 UNPROVEN list from
  the control surface that exists (kindling/vocals/sung.py): belt,
  breathiness, and whisper are measured post-model transforms,
  legato glides the pitch contour between notes, vibrato has a
  delayed per-note onset, and a held note past the length-scale
  clamp is extended by TD-PSOLA stretch of its steady
  vowel. Sung timbre as a listening judgment, per-phoneme timing,
  and Spanish quality remain open in the V32 record.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from kindling.interfaces import VocalRenderer as VocalRendererABC
from kindling.vocals.controls import validate_performance
from kindling.vocals.sung import (
    belt_transform,
    breathiness_transform,
    build_pitch_contour,
    extend_sustain,
    whisper_transform,
)

MODEL_SAMPLE_RATE = 22050
OUTPUT_SAMPLE_RATE = 48000

# The published model, pinned by hash so a render can state exactly
# which weights produced it (aries-voice-tts model/manifest.json).
KNOWN_MODEL_SHA256 = (
    "5c15d20cfd8b0d4aa052040209aa04fc994cc0d7e95397b3e9130898e3452506")
MODEL_PROVENANCE = {
    "model": "aries-hilton.onnx (Piper/VITS architecture, epoch 499)",
    "trained_on": ("the voice owner's own recorded corpus "
                   "(aries-voice-tts corpus/, 63 items)"),
    "base_checkpoint": "en_US-amy-medium (Piper, rhasspy/piper-checkpoints)",
    "method": ("fine-tuned on the owner's recordings: training, "
               "not cloning; the weights are the artist's"),
    "weights_distribution": ("not in this repository; distributed in "
                             "Frozen-In-Flames/aries-voice-tts and its "
                             "Offline Kit release (all rights reserved "
                             "by the artist)"),
}

# ARPABET (Kindling G2P) to the espeak IPA symbols the model was
# trained on. Stress and length marks are added by syllable stress,
# matching the espeak conventions in the training data: primary stress
# before the nucleus, long vowels marked in stressed syllables, ER as
# a long central vowel when stressed and r-colored schwa when not,
# AH reduced to schwa when unstressed.
_VOWEL_SYMBOLS = {
    "IY": ["i"], "IH": ["ɪ"], "EY": ["eɪ"], "EH": ["ɛ"], "AE": ["æ"],
    "AA": ["ɑ"], "AO": ["ɔ"], "OW": ["oʊ"], "UW": ["u"], "UH": ["ʊ"],
    "AY": ["aɪ"], "AW": ["aʊ"], "OY": ["ɔɪ"], "AX": ["ə"],
    "A": ["a"], "E": ["e"], "I": ["i"], "O": ["o"], "U": ["u"],
}
_CONSONANT_SYMBOLS = {
    "P": ["p"], "B": ["b"], "T": ["t"], "D": ["d"], "K": ["k"],
    "G": ["ɡ"], "F": ["f"], "V": ["v"], "TH": ["θ"], "DH": ["ð"],
    "S": ["s"], "Z": ["z"], "SH": ["ʃ"], "ZH": ["ʒ"], "HH": ["h"],
    "CH": ["t", "ʃ"], "JH": ["d", "ʒ"], "M": ["m"], "N": ["n"],
    "NG": ["ŋ"], "L": ["l"], "R": ["ɹ"], "W": ["w"], "Y": ["j"],
    "X": ["x"], "RR": ["ɹ"], "NY": ["ɲ"],
}
_LONG_WHEN_STRESSED = {"IY", "UW"}


def syllable_symbols(syllable: Dict[str, Any]) -> List[str]:
    """One Kindling syllable to model symbols, stress mark included."""
    phones = list(syllable.get("phonemes", []))
    stress = syllable.get("stress", 0)
    out: List[str] = []
    stress_marked = False
    for idx, ph in enumerate(phones):
        if ph in _VOWEL_SYMBOLS or ph in ("AH", "ER"):
            # One stress mark per syllable, before its first vowel:
            # a diphthong syllable (Spanish "sie", "puer") carries
            # two vowel phonemes and must not be marked twice.
            if not stress_marked:
                if stress == 1:
                    out.append("ˈ")
                elif stress == 2:
                    out.append("ˌ")
                stress_marked = True
            if ph == "AH":
                out.append("ʌ" if stress else "ə")
            elif ph == "ER":
                out.extend(["ɜ", "ː"] if stress == 1 else ["ɚ"])
            else:
                out.extend(_VOWEL_SYMBOLS[ph])
                if ph in _LONG_WHEN_STRESSED and stress == 1:
                    out.append("ː")
                # R-colored length: AA/AO before R carry the long mark
                # in the training symbols (dark, four).
                if ph in ("AA", "AO") and idx + 1 < len(phones) \
                        and phones[idx + 1] == "R":
                    out.append("ː")
        elif ph in _CONSONANT_SYMBOLS:
            out.extend(_CONSONANT_SYMBOLS[ph])
        else:
            raise ValueError(
                f"phoneme {ph!r} has no symbol in the learned "
                f"renderer's map; refusing to guess a pronunciation")
    return out


def line_symbols(entries: List[Dict[str, Any]],
                 text: str = "") -> List[str]:
    """Aligned syllable entries to one model symbol sequence.

    Word boundaries come from the syllables' word_index (G2P) with a
    grapheme-change fallback for hand-built alignments. Sentence
    punctuation from the lyric text is carried as the final symbol,
    as in the training data.
    """
    out: List[str] = []
    prev_word: Any = None
    for entry in entries:
        if entry.get("status") == "unassigned":
            continue
        syl = entry["syllable"]
        word_key = syl.get("word_index", syl.get("graphemes"))
        if prev_word is not None and word_key != prev_word:
            out.append(" ")
        out.extend(syllable_symbols(syl))
        prev_word = word_key
    stripped = text.strip()
    if stripped.endswith((".", "!", "?")):
        out.append(stripped[-1])
    elif stripped:
        out.append(".")
    return out


def _midi_to_freq(pitch: float) -> float:
    return 440.0 * (2.0 ** ((pitch - 69) / 12.0))


def _resample_fft(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float64)
    n_out = int(round(len(x) * sr_out / sr_in))
    spec = np.fft.rfft(x)
    y = np.zeros(n_out // 2 + 1, dtype=complex)
    m = min(len(spec), len(y))
    y[:m] = spec[:m]
    return np.fft.irfft(y, n_out) * (n_out / len(x))


# ---------------------------------------------------------------- PSOLA
def _f0_track(x: np.ndarray, sr: int) -> Tuple[np.ndarray, float]:
    """Framewise F0 by autocorrelation; 0 marks unvoiced frames."""
    win = int(0.04 * sr)
    hop = int(0.01 * sr)
    frames = max(1, (len(x) - win) // hop + 1) if len(x) > win else 1
    f0s = np.zeros(frames)
    for fi in range(frames):
        start = fi * hop
        frame = x[start:start + win].astype(float)
        if len(frame) < win:
            frame = np.pad(frame, (0, win - len(frame)))
        frame = frame - frame.mean()
        if np.sqrt(np.mean(frame ** 2)) < 0.01:
            continue
        corr = np.correlate(frame, frame, mode="full")[len(frame) - 1:]
        corr = corr / (corr[0] + 1e-12)
        lo, hi = int(sr / 600), int(sr / 70)
        if hi >= len(corr):
            continue
        lag = lo + int(np.argmax(corr[lo:hi]))
        if corr[lag] > 0.45:
            f0s[fi] = sr / lag
    return f0s, hop / sr


def estimate_f0(x: np.ndarray, sr: int) -> float:
    """Median voiced F0, for pitch-honoring measurement."""
    f0s, _ = _f0_track(np.asarray(x, dtype=float), sr)
    voiced = f0s[f0s > 0]
    return float(np.median(voiced)) if len(voiced) else 0.0


def psola_pitch(x: np.ndarray, sr: int,
                target_hz: Callable[[float], float]) -> np.ndarray:
    """TD-PSOLA pitch contour: same duration, formants preserved.

    target_hz(t) gives the desired F0 at time t in voiced regions.
    Unvoiced regions keep the original samples. This is the measured
    pitch path for the learned renderer (see module docstring).
    """
    x = np.asarray(x, dtype=float)
    if len(x) < int(0.05 * sr):
        return x.copy()
    f0s, hop_s = _f0_track(x, sr)

    def f0_at(t: float) -> float:
        idx = min(len(f0s) - 1, max(0, int(t / hop_s)))
        return float(f0s[idx])

    # Analysis pitch marks at local peaks, spaced by local period.
    marks: List[int] = []
    t = 0.02
    duration = len(x) / sr
    while t < duration - 0.02:
        f = f0_at(t)
        period = 1.0 / f if f > 0 else 0.01
        centre = int(t * sr)
        radius = max(1, int(period * sr * 0.5))
        lo, hi = max(0, centre - radius), min(len(x), centre + radius)
        mark = lo + int(np.argmax(np.abs(x[lo:hi]))) if hi > lo else centre
        if marks and mark <= marks[-1]:
            mark = marks[-1] + int(period * sr)
        marks.append(mark)
        t = mark / sr + period
    if not marks:
        return x.copy()
    marks_arr = np.array(marks)

    out = np.zeros(len(x) + sr)
    norm = np.zeros(len(x) + sr)
    t = 0.02
    while t < duration - 0.02:
        f = f0_at(t)
        idx = int(np.searchsorted(marks_arr, int(t * sr)))
        candidates = [marks[j] for j in (idx - 1, idx)
                      if 0 <= j < len(marks)]
        if not candidates:
            break
        mark = min(candidates, key=lambda m: abs(m - t * sr))
        period_a = 1.0 / f if f > 0 else 0.01
        grain_len = max(16, int(2 * period_a * sr))
        s0 = mark - grain_len // 2
        grain = np.zeros(grain_len)
        lo, hi = max(0, s0), min(len(x), s0 + grain_len)
        grain[lo - s0:lo - s0 + (hi - lo)] = x[lo:hi]
        window = np.hanning(grain_len)
        d0 = int(t * sr) - grain_len // 2
        if d0 < 0:
            grain, window = grain[-d0:], window[-d0:]
            d0 = 0
        out[d0:d0 + len(grain)] += grain * window
        norm[d0:d0 + len(grain)] += window
        target = target_hz(t)
        t += (1.0 / target) if (f > 0 and target > 0) else 0.01
    y = out[:len(x)]
    n = norm[:len(x)]
    mask = n > 0.2
    y[mask] = y[mask] / np.maximum(n[mask], 0.2)
    y[~mask] = x[~mask]
    return y


# ---------------------------------------------------------------- model
def resolve_model_path(model_path: Optional[str] = None) -> Path:
    """Find the voice model weights, or raise with the fetch route."""
    candidates: List[Path] = []
    if model_path:
        if Path(model_path).is_file():
            return Path(model_path)
        raise FileNotFoundError(
            f"learned vocal model weights not found at {model_path}. "
            f"Fetch aries-hilton.onnx and aries-hilton.onnx.json from "
            f"Frozen-In-Flames/aries-voice-tts (model/ in the repo, or "
            f"the Offline Kit release assets); the weights are the "
            f"artist's and are not committed to this repository")
    candidates: List[Path] = []
    env = os.environ.get("KINDLING_VOICE_MODEL")
    if env:
        candidates.append(Path(env))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root.parent / "aries-voice-tts" / "model"
                      / "aries-hilton.onnx")
    candidates.append(Path.home() / "workspace" / "aries-voice-tts"
                      / "model" / "aries-hilton.onnx")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "learned vocal model weights not found. They are not committed "
        "to this repository (the artist's weights, distributed with "
        "the voice). Fetch aries-hilton.onnx and aries-hilton.onnx.json "
        "from Frozen-In-Flames/aries-voice-tts (model/ in the repo, or "
        "the Offline Kit release assets), then pass model_path=..., "
        "set KINDLING_VOICE_MODEL, or place an aries-voice-tts checkout "
        "beside this repository. Looked in: "
        + ", ".join(str(c) for c in candidates))


class LearnedVocalRenderer(VocalRendererABC):
    """The owner's trained voice model behind VocalRenderer.

    Parameters beyond the interface: model_path / config_path locate
    the ONNX weights and their phoneme config; noise scales default
    to zero for deterministic renders; pitch_mode is "psola" (melody
    contour applied after the model, the measured default) or
    "natural" (the model's own register, spoken delivery).
    """

    def __init__(self, model_path: Optional[str] = None,
                 config_path: Optional[str] = None,
                 noise_scale: float = 0.0,
                 noise_w_scale: float = 0.0,
                 pitch_mode: str = "psola",
                 session: Any = None,
                 config: Optional[Dict[str, Any]] = None):
        if pitch_mode not in ("psola", "natural"):
            raise ValueError(f"pitch_mode must be 'psola' or 'natural', "
                             f"got {pitch_mode!r}")
        self.pitch_mode = pitch_mode
        self.noise_scale = float(noise_scale)
        self.noise_w_scale = float(noise_w_scale)
        self._session = session
        self._config = config
        self._model_path: Optional[Path] = None
        if session is None:
            try:
                import onnxruntime  # noqa: F401
            except ImportError as exc:
                raise ImportError(
                    "the learned vocal renderer needs onnxruntime "
                    "(pip install 'kindling[learned]' or "
                    "pip install onnxruntime); the reference renderer "
                    "needs no learned runtime") from exc
            self._model_path = resolve_model_path(model_path)
        elif model_path:
            self._model_path = Path(model_path)
        if config is None and self._model_path is not None:
            cfg_path = Path(config_path) if config_path else Path(
                str(self._model_path) + ".json")
            if not cfg_path.is_file():
                raise FileNotFoundError(
                    f"model config not found at {cfg_path}; the "
                    f".onnx.json phoneme config ships beside the "
                    f"weights in aries-voice-tts")
            self._config = json.loads(cfg_path.read_text())
        if self._config is None:
            raise ValueError("config or a model path with a sibling "
                             ".onnx.json is required")

    @property
    def component_name(self) -> str:
        return "Vocal renderer"

    @property
    def supported_tiers(self) -> List[str]:
        return ["draft", "studio", "hosted"]

    # ------------------------------------------------------------ model
    def _load_session(self):
        if self._session is None:
            try:
                import onnxruntime as ort
            except ImportError as exc:
                raise ImportError(
                    "the learned vocal renderer needs onnxruntime "
                    "(pip install 'kindling[learned]' or "
                    "pip install onnxruntime); the reference renderer "
                    "needs no learned runtime") from exc
            self._session = ort.InferenceSession(
                str(self._model_path), providers=["CPUExecutionProvider"])
        return self._session

    def _model_sha256(self) -> Optional[str]:
        if self._model_path is None or not self._model_path.is_file():
            return None
        digest = hashlib.sha256()
        with open(self._model_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _synthesize(self, symbols: List[str],
                    length_scale: float) -> np.ndarray:
        """One model call: symbols in, mono float audio out."""
        id_map = self._config["phoneme_id_map"]
        seq = [id_map["^"][0]]
        for symbol in symbols:
            if symbol not in id_map:
                raise ValueError(
                    f"symbol {symbol!r} is not in the model's phoneme "
                    f"map; refusing to drop it silently")
            seq.extend([0, id_map[symbol][0]])
        seq.extend([0, id_map["$"][0]])
        session = self._load_session()
        scales = np.array([self.noise_scale, length_scale,
                           self.noise_w_scale], dtype=np.float32)
        output = session.run(None, {
            "input": np.array([seq], dtype=np.int64),
            "input_lengths": np.array([len(seq)], dtype=np.int64),
            "scales": scales,
        })[0]
        return np.asarray(output, dtype=np.float64).reshape(-1)

    # ------------------------------------------------------------ render
    def render_line(self, voice_id: str, lyric_line: Dict[str, Any],
                    performance: Dict[str, Any], seed: int) -> Dict[str, Any]:
        perf = validate_performance(performance)
        entries = [e for e in lyric_line.get("alignment", [])
                   if e.get("status") != "unassigned"]
        if not entries:
            raise ValueError("learned renderer: no aligned syllables "
                             "to render")
        bpm = float(lyric_line.get("bpm", 120.0))
        beat_s = 60.0 / bpm
        start_beat = min(e["start_beats"] or 0 for e in entries)
        end_beat = max(e["end_beats"] or 0 for e in entries)
        target_s = max(0.1, (end_beat - start_beat) * beat_s)
        symbols = line_symbols(entries, lyric_line.get("text", ""))

        # Timing: fit the length scale to the line's musical duration.
        # The graph has no per-phoneme duration input, so this global
        # fit is the timing control the interface can honestly claim;
        # per-phoneme durations inside the line are the model's.
        length_scale = 1.0
        audio = self._synthesize(symbols, length_scale)
        for _ in range(3):
            actual_s = len(audio) / MODEL_SAMPLE_RATE
            if abs(actual_s - target_s) / target_s < 0.02:
                break
            length_scale *= target_s / actual_s
            length_scale = min(4.0, max(0.25, length_scale))
            audio = self._synthesize(symbols, length_scale)
        rendered_s = len(audio) / MODEL_SAMPLE_RATE

        # Long notes (V32): past the length-scale clamp the model
        # cannot stretch further, so the steady vowel is extended
        # by TD-PSOLA grain stretch inside the vowel, keeping
        # onset and coda. If no steady segment exists, the
        # shortfall is reported, never faked.
        sustain_info = None
        if rendered_s < target_s * 0.85:
            audio, sustain_info = extend_sustain(
                audio, MODEL_SAMPLE_RATE, target_s - rendered_s,
                _f0_track)
            rendered_s = len(audio) / MODEL_SAMPLE_RATE

        warnings: List[str] = []
        if abs(rendered_s - target_s) / target_s > 0.15:
            warnings.append(
                f"line duration {rendered_s:.2f}s against musical "
                f"target {target_s:.2f}s: the length scale hit its "
                f"usable range"
                + ("" if sustain_info else
                   " and no steady vowel segment could be stretched"))
        if self.noise_scale or self.noise_w_scale:
            warnings.append(
                "non-zero noise scales: the model graph is stochastic "
                "and the seed does not control it, so this render is "
                "not reproducible")

        # Pitch: melody contour by PSOLA after the model, or natural.
        pitches = [note["pitch"] for e in entries for note in e["notes"]]
        if self.pitch_mode == "psola" and pitches:
            note_spans = []
            for e in entries:
                for note in e["notes"]:
                    note_spans.append((
                        ((note["start_beats"] or 0) - start_beat) * beat_s,
                        ((note["start_beats"] or 0)
                         + note["duration_beats"] - start_beat) * beat_s,
                        _midi_to_freq(note["pitch"])))

            # Legato glide between note targets and delayed-onset
            # per-note vibrato (V32, kindling/vocals/sung.py).
            target_hz = build_pitch_contour(
                note_spans, target_s, rendered_s,
                legato=perf["phrasing_legato"],
                vibrato_rate_hz=perf["vibrato_rate_hz"],
                vibrato_depth_cents=perf["vibrato_depth_cents"])
            audio = psola_pitch(audio, MODEL_SAMPLE_RATE, target_hz)
        elif pitches:
            warnings.append(
                "pitch_mode='natural': the melody pitch is not honored; "
                "the model speaks in its own register")

        # Expression transforms (V32): the graph has no input for
        # belt, breathiness, or whisper, so each is a measured
        # post-model transformation (sung.py), applied in the order
        # belt, breathiness, whisper so whisper unvoices the rest.
        # Breathiness is relative to its default, which is the
        # model's own aspiration baseline.
        expression: Dict[str, Any] = {}
        if perf["belt"] > 0:
            audio = belt_transform(audio, MODEL_SAMPLE_RATE,
                                   perf["belt"])
            expression["belt"] = perf["belt"]
        breath_delta = perf["breathiness"] - 0.15
        if breath_delta != 0:
            amount = (breath_delta / 0.85 if breath_delta > 0
                      else breath_delta / 0.15)
            audio = breathiness_transform(audio, MODEL_SAMPLE_RATE,
                                          amount, seed=seed)
            expression["breathiness"] = perf["breathiness"]
        if perf["whisper"] > 0:
            audio = whisper_transform(audio, MODEL_SAMPLE_RATE,
                                      perf["whisper"], seed=seed)
            expression["whisper"] = perf["whisper"]
        expression["phrasing_legato"] = perf["phrasing_legato"]
        expression["vibrato_rate_hz"] = perf["vibrato_rate_hz"]
        expression["vibrato_depth_cents"] = perf["vibrato_depth_cents"]

        audio = audio * (0.4 + 0.6 * perf["dynamics"])
        if perf["doubles"]:
            shifted = np.roll(audio, int(MODEL_SAMPLE_RATE * 0.015))
            audio = audio + shifted * 0.3 * perf["doubles"] / 2
        if perf["harmonies"]:
            ratio = 2.0 ** (4 / 12.0)  # diatonic third above
            base = _midi_to_freq(pitches[0]) if pitches else 130.0
            harmony = psola_pitch(audio, MODEL_SAMPLE_RATE,
                                  lambda t: base * ratio)
            audio = audio + harmony * min(1.0, perf["harmonies"] / 2)

        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak > 0.95:
            audio = audio / peak * 0.95

        # Place on the line's timeline at the output rate, stereo,
        # matching the reference renderer's contract.
        total_s = end_beat * beat_s + 0.5
        n_out = int(total_s * OUTPUT_SAMPLE_RATE)
        mono = _resample_fft(audio, MODEL_SAMPLE_RATE, OUTPUT_SAMPLE_RATE)
        start_s = start_beat * beat_s + perf["timing_push_ms"] / 1000.0
        start_idx = max(0, int(start_s * OUTPUT_SAMPLE_RATE))
        if start_idx + len(mono) > n_out:
            n_out = start_idx + len(mono)
        mix = np.zeros(n_out)
        mix[start_idx:start_idx + len(mono)] += mono
        stereo = np.stack([mix, mix * 0.9], axis=1)

        sha = self._model_sha256()
        if sha is not None and sha != KNOWN_MODEL_SHA256:
            warnings.append(
                "model weights hash differs from the published "
                "aries-voice-tts epoch 499 model; provenance of this "
                "render is the supplied file, recorded by hash")
        return {
            "audio": {"samples": stereo, "sample_rate": OUTPUT_SAMPLE_RATE},
            "metadata": {
                "voice_id": voice_id,
                "seed": seed,
                "performance": perf,
                "syllables_rendered": len(entries),
                "renderer": "learned (owner-trained Piper/VITS voice "
                            "model behind the VocalRenderer interface)",
                "model_provenance": dict(MODEL_PROVENANCE),
                "model_sha256": sha,
                "model_sample_rate": MODEL_SAMPLE_RATE,
                "phonemes": [p for e in entries
                             for p in e["syllable"].get("phonemes", [])],
                "symbols": symbols,
                "length_scale": round(float(length_scale), 4),
                "target_duration_s": round(float(target_s), 3),
                "rendered_duration_s": round(float(rendered_s), 3),
                "pitch_mode": self.pitch_mode,
                "requested_pitches": pitches,
                "expression": expression,
                "sustain_extension": sustain_info,
                "warnings": warnings + [
                    "learned speech model driven at musical timing and "
                    "pitch, with measured expression transforms "
                    "(belt, breathiness, whisper, legato, vibrato, "
                    "long-note sustain): intelligibility and the "
                    "transforms' acoustic effects are measured in "
                    "docs/real-audio-measurements.md (V31, V32); sung "
                    "timbre as a listening judgment, per-phoneme "
                    "timing, and Spanish quality remain UNPROVEN",
                ],
            },
        }
