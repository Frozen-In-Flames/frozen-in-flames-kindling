"""Regenerate the real-voice test fixtures from the owner's corpus.

The fixtures under tests/fixtures/voice/ are real recordings of the
voice owner's own voice, cut from the corpus he recorded for his
voice model. This tool reproduces them:

  takes/   single-word takes cut from the corpus word-list clip (B1)
           at ASR word-timestamp midpoints, plus the quietest 0.7 s
           window of that recording as a silence control.
  heldout/ whole clips (Harvard sentences C1..C10, line reads F1 and
           F11) copied untouched, with manifest.json carrying each
           clip's ground-truth text from the corpus transcript file.

Usage:
  python tools/extract_voice_fixtures.py --corpus DIR --model DIR

--corpus is the training-dataset directory (metadata.csv + wavs/).
--model is a local faster-whisper model directory (or a hub name).
Requires the faster-whisper package; it is a fixture-generation
tool, not part of the shipped engine, so the dependency lives here
and not in pyproject.toml.
"""

from __future__ import annotations

import argparse
import json
import os
import wave

import numpy as np

TAKE_WORDS = ["boat", "go", "note", "show", "soul", "cool", "house"]
HELD_OUT = ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9",
            "C10", "F1", "F11"]


def load_wav(path):
    with wave.open(path) as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0, sr


def save_wav(path, samples, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


def resample(x, sr_in, sr_out=16000):
    n_out = int(round(len(x) * sr_out / sr_in))
    spec = np.fft.rfft(x)
    y = np.zeros(n_out // 2 + 1, dtype=complex)
    m = min(len(spec), len(y))
    y[:m] = spec[:m]
    return (np.fft.irfft(y, n_out) * (n_out / len(x))).astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(__file__), "..", "tests", "fixtures", "voice"))
    args = ap.parse_args()

    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device="cpu", compute_type="int8")

    wavs = os.path.join(args.corpus, "wavs")
    audio, sr = load_wav(os.path.join(wavs, "B1.wav"))
    segments, _ = model.transcribe(resample(audio, sr), language="en",
                                   word_timestamps=True, beam_size=1)
    words = [{"word": w.word.strip().lower().strip(","),
              "start": round(float(w.start), 3),
              "end": round(float(w.end), 3)}
             for s in segments for w in (s.words or [])]

    takes_dir = os.path.join(args.out, "takes")
    os.makedirs(takes_dir, exist_ok=True)
    for target in TAKE_WORDS:
        i = next(i for i, w in enumerate(words) if w["word"] == target)
        w = words[i]
        start = (words[i - 1]["end"] + w["start"]) / 2 if i else max(0.0, w["start"] - 0.15)
        end = (w["end"] + words[i + 1]["start"]) / 2 if i < len(words) - 1 else w["end"] + 0.15
        save_wav(os.path.join(takes_dir, f"{target}.wav"),
                 audio[int(start * sr):int(end * sr)], sr)
        print(f"take {target}: {start:.2f}..{end:.2f}")

    win, hop = int(0.7 * sr), int(0.1 * sr)
    best, best_rms = 0, float("inf")
    for s in range(0, len(audio) - win, hop):
        r = float(np.sqrt(np.mean(audio[s:s + win] ** 2)))
        if r < best_rms:
            best, best_rms = s, r
    save_wav(os.path.join(takes_dir, "gap.wav"), audio[best:best + win], sr)
    print(f"gap: rms {best_rms:.5f}")

    meta = {}
    for line in open(os.path.join(args.corpus, "metadata.csv")):
        parts = line.rstrip("\n").split("|")
        if len(parts) >= 2:
            meta[parts[0]] = parts[1]
    held_dir = os.path.join(args.out, "heldout")
    os.makedirs(held_dir, exist_ok=True)
    manifest = {}
    for cid in HELD_OUT:
        clip, csr = load_wav(os.path.join(wavs, f"{cid}.wav"))
        save_wav(os.path.join(held_dir, f"{cid}.wav"), clip, csr)
        manifest[cid] = meta[cid]
    with open(os.path.join(held_dir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"held out: {len(manifest)} clips")


if __name__ == "__main__":
    main()
