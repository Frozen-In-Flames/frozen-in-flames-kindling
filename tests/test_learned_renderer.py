"""Learned renderer contract tests (V31).

The contract pinned here: phoneme-to-symbol conversion with stress
marks, deterministic renders at zero noise, musical timing honored
through the length-scale fit, PSOLA pitch honoring, output format
matching the reference renderer (stereo, 48000 Hz), unhonored
controls reported instead of silently accepted, and provenance in
the metadata. Real-model tests skip when the artist's weights are
not available locally; they are not committed to this repository.
"""

import json

import numpy as np
import pytest

from kindling.vocals import LearnedVocalRenderer, phonemize
from kindling.vocals.alignment import align_lyric_line
from kindling.vocals.learned import (
    MODEL_SAMPLE_RATE,
    estimate_f0,
    line_symbols,
    resolve_model_path,
    syllable_symbols,
)


def _line(text="Music carries memory farther than the road can travel.",
          pitch=60):
    syllables = phonemize(text, "en")
    notes = [{"pitch": pitch, "start_beats": float(i),
              "duration_beats": 0.9} for i in range(len(syllables))]
    line = align_lyric_line(text, notes, language="en")
    line["bpm"] = 120.0
    return line


class _FakeSession:
    """Deterministic stand-in honoring the graph's I/O contract.

    Duration scales with the length scale input, as the real graph's
    does, so the timing fit is exercised without the weights.
    """

    def run(self, _outputs, feeds):
        length_scale = float(feeds["scales"][1])
        n = int(MODEL_SAMPLE_RATE * 2.0 * length_scale)
        t = np.arange(n) / MODEL_SAMPLE_RATE
        audio = 0.3 * np.sin(2 * np.pi * 130.0 * t)
        return [audio.reshape(1, 1, 1, n).astype(np.float32)]


def _fake_config():
    symbols = set(" ^$.,!?ˈˌː")
    for text in ["The birch canoe slid on the smooth planks.",
                 "Music carries memory farther than the road can travel."]:
        for syl in phonemize(text, "en"):
            symbols.update(syllable_symbols(syl))
    return {"phoneme_id_map": {s: [i + 1] for i, s in enumerate(sorted(symbols))}}


def _fake_renderer(**kwargs):
    return LearnedVocalRenderer(session=_FakeSession(),
                                config=_fake_config(), **kwargs)


def test_symbol_conversion_stress_and_reduction():
    syls = phonemize("around the quiet mountain", "en")
    entries = [{"syllable": s, "status": "aligned"} for s in syls]
    symbols = line_symbols(entries, "around the quiet mountain.")
    joined = "".join(symbols)
    assert "əɹ" in joined          # unstressed AH reduces to schwa
    assert "ˈaʊ" in joined         # stress mark before the nucleus
    assert "ðə" in joined          # function word unstressed
    assert symbols[-1] == "."      # sentence punctuation carried
    assert " " in symbols          # word boundaries carried


def test_unknown_phoneme_refused():
    with pytest.raises(ValueError):
        syllable_symbols({"phonemes": ["QQ"], "stress": 1})


def test_missing_model_error_names_fetch_route(monkeypatch, tmp_path):
    monkeypatch.setenv("KINDLING_VOICE_MODEL", str(tmp_path / "nope.onnx"))
    monkeypatch.setattr("kindling.vocals.learned.Path.home",
                        staticmethod(lambda: tmp_path))
    with pytest.raises(FileNotFoundError) as exc:
        resolve_model_path(str(tmp_path / "also-nope.onnx"))
    assert "aries-voice-tts" in str(exc.value)


def test_fake_render_contract():
    renderer = _fake_renderer()
    out = renderer.render_line("voice_aries", _line(), {}, seed=7)
    samples = out["audio"]["samples"]
    assert out["audio"]["sample_rate"] == 48000
    assert samples.ndim == 2 and samples.shape[1] == 2
    meta = out["metadata"]
    assert meta["target_duration_s"] > 0
    # Timing fit: rendered duration within 15 percent of musical span.
    assert abs(meta["rendered_duration_s"] - meta["target_duration_s"]) \
        / meta["target_duration_s"] < 0.15
    assert meta["model_provenance"]["method"].startswith("fine-tuned")
    assert "training, not cloning" in meta["model_provenance"]["method"]
    assert any("UNPROVEN" in w for w in meta["warnings"])


def test_fake_render_deterministic():
    renderer = _fake_renderer()
    first = renderer.render_line("voice_aries", _line(), {}, seed=7)
    second = renderer.render_line("voice_aries", _line(), {}, seed=99)
    # Zero noise scales: seed recorded, render byte-identical.
    assert np.array_equal(first["audio"]["samples"],
                          second["audio"]["samples"])


def test_expression_controls_honored_and_recorded():
    # V32: belt, breathiness, whisper, and legato are measured
    # post-model transforms (kindling/vocals/sung.py), no longer
    # reported unhonored. The metadata records what was applied.
    renderer = _fake_renderer()
    out = renderer.render_line(
        "voice_aries", _line(),
        {"belt": 0.8, "whisper": 0.5, "breathiness": 0.8,
         "phrasing_legato": 0.2}, seed=7)
    warnings = " ".join(out["metadata"]["warnings"])
    assert "not honored" not in warnings
    expression = out["metadata"]["expression"]
    assert expression["belt"] == 0.8
    assert expression["whisper"] == 0.5
    assert expression["breathiness"] == 0.8
    assert expression["phrasing_legato"] == 0.2


def test_noise_scales_warn_not_reproducible():
    renderer = _fake_renderer(noise_scale=0.667)
    out = renderer.render_line("voice_aries", _line(), {}, seed=7)
    assert any("not reproducible" in w
               for w in out["metadata"]["warnings"])


def _real_renderer():
    try:
        return LearnedVocalRenderer()
    except Exception as exc:
        pytest.skip(f"learned voice model unavailable: {exc}")


def test_real_model_render_deterministic_and_timed():
    renderer = _real_renderer()
    line = _line()
    first = renderer.render_line("voice_aries", line, {}, seed=7)
    second = renderer.render_line("voice_aries", line, {}, seed=7)
    assert np.array_equal(first["audio"]["samples"],
                          second["audio"]["samples"])
    meta = first["metadata"]
    assert abs(meta["rendered_duration_s"] - meta["target_duration_s"]) \
        / meta["target_duration_s"] < 0.15
    assert meta["model_sha256"] is not None
    assert first["audio"]["sample_rate"] == 48000


def test_real_model_pitch_honored():
    renderer = _real_renderer()
    out = renderer.render_line("voice_aries", _line(pitch=60), {}, seed=7)
    mono = out["audio"]["samples"].mean(axis=1)
    f0 = estimate_f0(mono, 48000)
    cents = abs(1200 * np.log2(f0 / 261.63))
    assert cents < 100, f"median F0 {f0:.1f} Hz, {cents:.0f} cents off"
