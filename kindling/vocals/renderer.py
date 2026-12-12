"""Reference vocal renderer (Part 7).

Renders one lyric line from aligned syllables with full expressive
control. The control surface is the phonics layer
(kindling.vocals.phonics, V29): each target vowel is converted to
its phoneme plus its formant structure (F1/F2/F3 targets and the
transitions between them, including locus keys from neighbouring
voiced consonants).

Since V30 the source the phonics layer drives is a source-filter
voice (kindling.vocals.source), replacing the V29 harmonic stack.
The V29 diagnosis (docs/real-audio-measurements.md) measured the
stack's failure on the renderer's own output: envelope dynamics
nearly flat, energy piled at the fundamental with the upper
formants starved, consonants lumped before the vowel so codas
never landed, and no glottal source at all. V30 renders:

  * a glottal pulse train (LF model, solved per performance) with
    cycle-synchronous aspiration, through a time-varying formant
    resonator cascade with a radiation stage: the phonics
    trajectory is now a tract the source excites;
  * consonants as timed segments in their real positions: stop
    closures (with a voicing bar on voiced stops), bursts shaped
    by place of articulation, aspiration over the voice-onset
    interval, fricatives as spectrally shaped noise with voicing
    mixed in on the voiced ones, affricates as closure plus
    frication, nasals as murmur, liquids and glides as formant
    transitions out of and into the vowel;
  * per-phoneme amplitude envelopes and stress weighting, so a
    line has the temporal structure a listener (or an ASR) can
    segment.

What it is NOT is a learned singing voice: a learned model plugs
into the VocalRenderer interface later, and the intelligibility
checker (intelligibility.py) scores this renderer against the
lyric-fidelity target on the record in
docs/real-audio-measurements.md, where the V30 number is printed
next to V28's and V29's.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np

from kindling.interfaces import VocalRenderer as VocalRendererABC
from kindling.vocals.controls import validate_performance
from kindling.vocals.harmony import resolve_harmony_spec
from kindling.vocals.g2p import ARPABET_VOWELS
from kindling.vocals.phonics import (
    CONSONANT_LOCI,
    formants_at,
    is_phonics_vowel,
    phonics_for_syllable,
)
from kindling.vocals.source import formant_filter, glottal_source, shaped_noise

SAMPLE_RATE = 48000

_FRICATIVES = {"S", "Z", "SH", "ZH", "F", "V", "TH", "DH", "HH", "X"}
_STOPS = {"P", "B", "T", "D", "K", "G"}
_VOICED_STOPS = {"B", "D", "G"}
_NASALS = {"M", "N", "NG", "NY"}
_LIQUIDS_GLIDES = {"L", "R", "W", "Y", "RR"}
_AFFRICATES = {"CH", "JH"}

# Natural segment durations (seconds) at reference tempo. Stops are
# closure + burst + voice-onset aspiration; the renderer scales all
# consonant durations together when a note is too short to hold
# them, and the vowel takes what remains.
_CLOSURE = {"P": 0.075, "B": 0.055, "T": 0.080, "D": 0.060, "K": 0.085, "G": 0.065,
            "CH": 0.060, "JH": 0.055}
_VOT = {"P": 0.055, "B": 0.012, "T": 0.065, "D": 0.014, "K": 0.070, "G": 0.016,
        "CH": 0.010, "JH": 0.010}
_BURST_S = 0.014
_FRIC_DUR = {"S": 0.115, "Z": 0.100, "SH": 0.120, "ZH": 0.105, "F": 0.090,
             "V": 0.080, "TH": 0.085, "DH": 0.075, "HH": 0.055, "X": 0.090,
             "CH": 0.095, "JH": 0.090}
_CONS_DUR = {"M": 0.085, "N": 0.080, "NG": 0.090, "NY": 0.090,
             "L": 0.075, "R": 0.070, "W": 0.060, "Y": 0.055, "RR": 0.100}

# Fricative noise spectra: (centre Hz, width in octaves, gain) bumps
# for shaped_noise, plus an overall segment gain. Sibilants are
# strong and high, /f/ and /th/ weak and diffuse, as measured on
# real fricatives; the voiced fricatives add glottal voicing
# through the gate instead of more noise.
_FRIC_SPEC = {
    "S": ([(6500, 0.55, 1.0), (4200, 0.7, 0.45)], 0.55),
    "Z": ([(6500, 0.55, 0.9), (4200, 0.7, 0.4)], 0.45),
    "SH": ([(3500, 0.6, 1.0), (6000, 0.6, 0.4)], 0.58),
    "ZH": ([(3500, 0.6, 0.9), (6000, 0.6, 0.35)], 0.48),
    "F": ([(7000, 0.9, 0.55)], 0.30),
    "V": ([(7000, 0.9, 0.5)], 0.26),
    "TH": ([(6000, 1.0, 0.45)], 0.22),
    "DH": ([(6000, 1.0, 0.4)], 0.20),
    "X": ([(3000, 0.8, 0.8), (5200, 0.8, 0.35)], 0.38),
}
# Stop bursts by place: labial diffuse and weak, alveolar high,
# velar compact in the mid band.
_BURST_SPEC = {
    "P": ([(1200, 1.1, 0.6)], 0.45), "B": ([(1200, 1.1, 0.55)], 0.40),
    "T": ([(5500, 0.7, 0.9), (3000, 0.8, 0.4)], 0.55),
    "D": ([(5500, 0.7, 0.8), (3000, 0.8, 0.35)], 0.48),
    "K": ([(2200, 0.55, 1.0), (1200, 0.7, 0.4)], 0.55),
    "G": ([(2200, 0.55, 0.9), (1200, 0.7, 0.35)], 0.48),
    "CH": ([(3500, 0.6, 0.9)], 0.50), "JH": ([(3500, 0.6, 0.8)], 0.44),
}
_VOICED_FRIC_GATE = {"Z": 0.45, "ZH": 0.45, "V": 0.4, "DH": 0.4}
_NEUTRAL = [500.0, 1200.0, 2400.0]


def _midi_to_freq(pitch: int) -> float:
    return 440.0 * (2.0 ** ((pitch - 69) / 12.0))


def _track_array(keys: List[Dict[str, Any]], n: int) -> np.ndarray:
    """Per-sample (n, 3) formant track from phonics keys.

    Evaluated on a coarse grid through formants_at (the phonics
    layer's own interpolation) and linearly interpolated in log
    space between grid points: the same trajectory, sampled.
    """
    if n <= 0:
        return np.zeros((0, 3))
    step = 8
    us = np.arange(0, n, step) / max(1, n - 1)
    if us[-1] < 1.0:
        us = np.append(us, 1.0)
    grid = np.array([formants_at(keys, float(u)) for u in us])
    xs = np.arange(len(us)) * step
    xs[-1] = n - 1
    out = np.empty((n, 3))
    sample_idx = np.arange(n)
    for k in range(3):
        out[:, k] = np.exp(np.interp(sample_idx, xs, np.log(grid[:, k])))
    return out


def _f0_track(freq: float, n: int, perf: Dict[str, Any]) -> np.ndarray:
    t = np.arange(n) / SAMPLE_RATE
    rate_hz = perf["vibrato_rate_hz"]
    if rate_hz > 0:
        # Vibrato fades in after onset, as a singer's does (the web
        # renderer ramps it the same way); full-depth vibrato from
        # the first sample smears every formant the ASR needs.
        ramp = np.clip((t - 0.06) / 0.12, 0.0, 1.0)
        vib = np.sin(2 * math.pi * rate_hz * t) * (perf["vibrato_depth_cents"] / 1200.0) * ramp
        return freq * (2.0 ** vib)
    return np.full(n, freq)


def _smooth_gate(gate: np.ndarray, ms: float = 3.0) -> np.ndarray:
    """Soften gate steps so segment boundaries do not click."""
    k = max(1, int(SAMPLE_RATE * ms / 1000.0))
    kernel = np.exp(-0.5 * (np.arange(-3 * k, 3 * k + 1) / k) ** 2)
    kernel /= kernel.sum()
    return np.convolve(gate, kernel, mode="same")


def _vowel_tone(freq: float, dur_s: float, perf: Dict[str, Any],
                rng: np.random.RandomState,
                keys: List[Dict[str, Any]] = None) -> np.ndarray:
    """One vowel segment: glottal source through the formant tract.

    The phonics keys are the control surface (as in V29); the V30
    change is everything underneath them: an LF pulse train with
    cycle-synchronous aspiration excites a resonator cascade with
    a radiation stage, instead of a sine stack weighted by the
    formants.
    """
    n = max(16, int(dur_s * SAMPLE_RATE))
    if not keys:
        keys = [{"u": 0.3, "f": list(_NEUTRAL)}, {"u": 0.7, "f": list(_NEUTRAL)}]
    track = _track_array(keys, n)
    src = glottal_source(perf["belt"], perf["breathiness"])
    exc, openness = src.render(_f0_track(freq, n, perf), SAMPLE_RATE)
    voiced = formant_filter(exc, track, SAMPLE_RATE)
    whisper = perf["whisper"]
    out = voiced * (1.0 - whisper)
    asp_gain = perf["breathiness"] * 0.5
    if asp_gain > 0.01:
        asp = formant_filter(rng.randn(n) * (0.25 + 0.75 * openness),
                             track, SAMPLE_RATE)
        out = out + asp * asp_gain * (1.0 - whisper)
    if whisper > 0.0:
        hiss = formant_filter(rng.randn(n), track, SAMPLE_RATE)
        out = out + hiss * whisper * 0.9
    peak = np.max(np.abs(out)) + 1e-9
    out = out / peak * 0.8
    attack = min(n, int(SAMPLE_RATE * 0.02))
    release = min(n, int(SAMPLE_RATE * 0.05))
    env = np.ones(n)
    env[:attack] = np.linspace(0, 1, attack)
    env[-release:] *= np.linspace(1, 0, release)
    return out * env


def _natural_dur(ph: str) -> float:
    if ph in _CLOSURE:
        return _CLOSURE[ph] + _BURST_S + _VOT[ph] + (_FRIC_DUR[ph] if ph in _AFFRICATES else 0.0)
    if ph in _FRIC_DUR:
        return _FRIC_DUR[ph]
    return _CONS_DUR.get(ph, 0.05)


def _syllable_audio(syllable: Dict[str, Any], freq: float, dur_s: float,
                    perf: Dict[str, Any], rng: np.random.RandomState) -> np.ndarray:
    phones = list(syllable.get("phonemes", []))
    nuc = -1
    for i, p in enumerate(phones):
        if is_phonics_vowel(p):
            nuc = i
            break
    if nuc < 0:
        # No nucleus: a consonant cluster carries the note. Render
        # its fricatives and bursts in sequence over the span.
        return _vowelless(phones, dur_s, rng)
    onset, coda = phones[:nuc], phones[nuc + 1:]
    vowel_ph = phones[nuc]
    keys = phonics_for_syllable(syllable)["keys"]
    if not keys:
        keys = [{"u": 0.3, "f": list(_NEUTRAL)}, {"u": 0.7, "f": list(_NEUTRAL)}]
    vowel_start = formants_at(keys, 0.0)
    vowel_end = formants_at(keys, 1.0)

    # Segment plan: (kind, phoneme, natural duration). The vowel's
    # duration is what the consonants leave.
    plan: List = [(("cons"), ph, _natural_dur(ph)) for ph in onset]
    cons_total = sum(d for _k, _p, d in plan) + sum(_natural_dur(ph) for ph in coda)
    budget = dur_s * 0.55
    scale = min(1.0, budget / cons_total) if cons_total > 0 else 1.0
    plan = [(k, ph, max(0.010, d * scale)) for k, ph, d in plan]
    coda_plan = [(("cons"), ph, max(0.010, _natural_dur(ph) * scale)) for ph in coda]
    cons_taken = sum(d for _k, _p, d in plan + coda_plan)
    vowel_dur = max(0.03, dur_s - cons_taken)
    plan.append((("vowel"), vowel_ph, vowel_dur))
    plan += coda_plan

    n = max(16, int(round(sum(d for _k, _p, d in plan) * SAMPLE_RATE)))
    bounds = []
    t = 0
    for kind, ph, d in plan:
        start = int(round(t * SAMPLE_RATE))
        t += d
        bounds.append((kind, ph, start, min(n, int(round(t * SAMPLE_RATE)))))

    # Formant track over the whole syllable, in absolute span
    # fractions: the vowel's phonics keys land inside the vowel
    # segment; liquids, glides, and nasals contribute their locus
    # postures; the rest is bridged by the interpolation.
    vowel_seg_idx = [k for k, _p, _d in plan].index("vowel")
    abs_keys: List[Dict[str, Any]] = []
    for seg_i, (kind, ph, s0, s1) in enumerate(bounds):
        u0, u1 = s0 / n, s1 / n
        if kind == "vowel":
            for k in keys:
                abs_keys.append({"u": u0 + k["u"] * (u1 - u0), "f": list(k["f"])})
        elif ph in CONSONANT_LOCI:
            locus = list(CONSONANT_LOCI[ph])
            if seg_i < vowel_seg_idx:
                abs_keys.append({"u": u0, "f": locus})
                abs_keys.append({"u": u1, "f": list(vowel_start)})
            else:
                abs_keys.append({"u": u0, "f": list(vowel_end)})
                abs_keys.append({"u": u1, "f": locus})
    if not abs_keys or abs_keys[0]["u"] > 0.0:
        abs_keys.insert(0, {"u": 0.0, "f": list(vowel_start)})
    if abs_keys[-1]["u"] < 1.0:
        abs_keys.append({"u": 1.0, "f": list(vowel_end)})
    abs_keys.sort(key=lambda k: k["u"])
    track = _track_array(abs_keys, n)

    # Voiced path: one phase-continuous glottal train, gated per
    # segment (voicing bar in voiced closures, partial voicing in
    # voiced fricatives, silence in voiceless closures).
    src = glottal_source(perf["belt"], perf["breathiness"])
    exc, openness = src.render(_f0_track(freq, n, perf), SAMPLE_RATE)
    gate = np.zeros(n)
    # Stress is amplitude structure, not a garnish: real lines run
    # 6 to 10 dB between stressed and unstressed syllables, and the
    # V30 diagnosis measured the renderer's line dynamics far
    # flatter than the real voice's. Unstressed nuclei sit well
    # under stressed ones.
    stress_gain = {0: 0.55, 1: 1.0, 2: 1.15}.get(syllable.get("stress", 0), 0.7)
    for kind, ph, s0, s1 in bounds:
        if kind == "vowel":
            gate[s0:s1] = stress_gain
        elif ph in _NASALS or ph in _LIQUIDS_GLIDES:
            gate[s0:s1] = 0.9
        elif ph in _VOICED_FRIC_GATE:
            gate[s0:s1] = _VOICED_FRIC_GATE[ph]
        elif ph in _STOPS or ph in _AFFRICATES:
            closure_n = int((s1 - s0) * _CLOSURE[ph] / _natural_dur(ph))
            if ph in _VOICED_STOPS or ph == "JH":
                gate[s0:s0 + closure_n] = 0.22
    gate = _smooth_gate(gate)
    whisper = perf["whisper"]
    voiced = formant_filter(exc * gate, track, SAMPLE_RATE) * (1.0 - whisper)
    out = voiced
    asp_gain = perf["breathiness"] * 0.35
    if asp_gain > 0.01:
        asp = formant_filter(rng.randn(n) * (0.25 + 0.75 * openness) * (gate > 0.05),
                             track, SAMPLE_RATE)
        out = out + asp * asp_gain * (1.0 - whisper)
    if whisper > 0.0:
        hiss = formant_filter(rng.randn(n), track, SAMPLE_RATE)
        out = out + hiss * whisper * 0.9

    # Noise path: frication, bursts, and stop aspiration, each in
    # its own segment and its own spectrum.
    noise = np.zeros(n)
    for kind, ph, s0, s1 in bounds:
        if kind == "vowel":
            continue
        seg_n = s1 - s0
        if seg_n <= 0:
            continue
        if ph in _STOPS or ph in _AFFRICATES:
            c_n = int(seg_n * _CLOSURE[ph] / _natural_dur(ph))
            b0 = s0 + c_n
            b1 = min(s1, b0 + int(_BURST_S * SAMPLE_RATE))
            if b1 > b0:
                bumps, gain = _BURST_SPEC[ph]
                burst = shaped_noise(rng, b1 - b0, SAMPLE_RATE, bumps)
                dec = np.exp(-np.arange(b1 - b0) / (SAMPLE_RATE * 0.006))
                noise[b0:b1] += burst * dec * gain
            if b1 < s1 and ph in _AFFRICATES:
                # Affricates release into frication, not aspiration.
                bumps, gain = _FRIC_SPEC["SH" if ph == "CH" else "ZH"]
                fric = shaped_noise(rng, s1 - b1, SAMPLE_RATE, bumps)
                env = np.ones(s1 - b1)
                atk = min(len(env), int(SAMPLE_RATE * 0.008))
                env[:atk] = np.linspace(0, 1, atk)
                noise[b1:s1] += fric * env * gain
            elif b1 < s1:
                # Voice-onset interval: aspiration shaped by the
                # tract posture the vowel is about to take.
                seg_track = np.tile(np.array(vowel_start), (s1 - b1, 1))
                seg = formant_filter(rng.randn(s1 - b1), seg_track, SAMPLE_RATE)
                env = np.sin(np.linspace(0, math.pi, s1 - b1)) ** 1.5
                noise[b1:s1] += seg / (np.max(np.abs(seg)) + 1e-9) * env * 0.30
        elif ph == "HH":
            seg_track = np.tile(np.array(vowel_start), (seg_n, 1))
            seg = formant_filter(rng.randn(seg_n), seg_track, SAMPLE_RATE)
            env = np.sin(np.linspace(0, math.pi, seg_n)) ** 1.5
            noise[s0:s1] += seg / (np.max(np.abs(seg)) + 1e-9) * env * 0.30
        elif ph in _FRIC_SPEC:
            bumps, gain = _FRIC_SPEC[ph]
            fric = shaped_noise(rng, seg_n, SAMPLE_RATE, bumps)
            env = np.ones(seg_n)
            atk = min(seg_n, int(SAMPLE_RATE * 0.010))
            rel = min(seg_n, int(SAMPLE_RATE * 0.015))
            env[:atk] = np.linspace(0, 1, atk)
            env[-rel:] *= np.linspace(1, 0, rel)
            noise[s0:s1] += fric * env * gain
    out = out + noise

    peak = np.max(np.abs(out)) + 1e-9
    if peak > 0.85:
        out = out / peak * 0.85
    fade = min(n // 2, int(SAMPLE_RATE * 0.002))
    if fade > 0:
        out[:fade] *= np.linspace(0, 1, fade)
        out[-fade:] *= np.linspace(1, 0, fade)
    return out


def _vowelless(phones: List[str], dur_s: float,
               rng: np.random.RandomState) -> np.ndarray:
    """A syllable with no vowel: sequence its consonants over the span."""
    n = max(16, int(dur_s * SAMPLE_RATE))
    out = np.zeros(n)
    if not phones:
        return out
    per = n // len(phones)
    for i, ph in enumerate(phones):
        s0, s1 = i * per, (i + 1) * per if i < len(phones) - 1 else n
        if ph in _FRIC_SPEC:
            bumps, gain = _FRIC_SPEC[ph]
            out[s0:s1] += shaped_noise(rng, s1 - s0, SAMPLE_RATE, bumps) * gain
        elif ph in _STOPS:
            bumps, gain = _BURST_SPEC[ph]
            burst = shaped_noise(rng, s1 - s0, SAMPLE_RATE, bumps)
            out[s0:s1] += burst * np.exp(-np.arange(s1 - s0) / (SAMPLE_RATE * 0.01)) * gain
        else:
            out[s0:s1] += rng.randn(s1 - s0) * 0.05
    return out * 0.6


class ReferenceVocalRenderer(VocalRendererABC):
    """Deterministic reference vocal renderer."""

    @property
    def component_name(self) -> str:
        return "Vocal renderer"

    @property
    def supported_tiers(self) -> List[str]:
        return ["draft", "studio", "hosted"]

    def render_line(self, voice_id: str, lyric_line: Dict[str, Any],
                    performance: Dict[str, Any], seed: int) -> Dict[str, Any]:
        """lyric_line: output of align_lyric_line (has "alignment")."""
        perf = validate_performance(performance)
        rng = np.random.RandomState(seed)
        beat_s = 60.0 / lyric_line.get("bpm", 120.0)
        push_s = perf["timing_push_ms"] / 1000.0

        entries = lyric_line.get("alignment", [])
        total_beats = max((e["end_beats"] or 0) for e in entries) if entries else 0
        total_s = total_beats * beat_s + 0.5
        n = int(total_s * SAMPLE_RATE)
        mix = np.zeros(n)

        rendered_syllables = 0
        for entry in entries:
            if entry["status"] == "unassigned":
                continue
            notes = entry["notes"]
            start_s = (entry["start_beats"] or 0) * beat_s + push_s
            legato_overlap = 0.03 * perf["phrasing_legato"]
            for n_i, note in enumerate(notes):
                dur_s = note["duration_beats"] * beat_s + legato_overlap
                freq = _midi_to_freq(note["pitch"])
                tone = _syllable_audio(entry["syllable"], freq, dur_s, perf, rng)
                tone = tone * (0.4 + 0.6 * perf["dynamics"])
                start = int(max(0, start_s + n_i * note["duration_beats"] * beat_s) * SAMPLE_RATE)
                end = min(n, start + len(tone))
                if end > start:
                    mix[start:end] += tone[:end - start]
            rendered_syllables += 1

        # Doubles: detuned copies of the lead.
        out = mix
        if perf["doubles"]:
            shifted = np.roll(mix, int(SAMPLE_RATE * 0.015))
            out = out + shifted * 0.3 * perf["doubles"] / 2

        # Harmonic paradigms (V33): harmony voices rendered per
        # note at paradigm pitches (kindling/vocals/harmony.py),
        # replacing the pre-V33 fixed chromatic resample. Same
        # syllables, paradigm pitch per note, level and pan from
        # the spec so the stack sits behind the lead.
        lead_notes = [(entry, note) for entry in entries
                      if entry["status"] != "unassigned"
                      for note in entry["notes"]]
        harmony = resolve_harmony_spec(
            lyric_line, perf, [note["pitch"] for _e, note in lead_notes])
        harmony_warnings: List[str] = []
        stems = None
        if harmony is None:
            peak = float(np.max(np.abs(out))) if len(out) else 0.0
            if peak > 0.95:
                out = out / peak * 0.95
            stereo = np.stack([out, out * 0.9], axis=1)
        else:
            harmony_warnings = harmony.pop("warnings")
            stereo = np.stack([out, out * 0.9], axis=1)
            stems = {"lead": stereo.copy()}
            legato_overlap = 0.03 * perf["phrasing_legato"]
            for v_index, voice_pitches in enumerate(harmony["voices"]):
                mix_spec = harmony["voice_mix"][v_index]
                voice_perf = dict(perf)
                voice_perf["breathiness"] = min(
                    1.0, perf["breathiness"]
                    + mix_spec["breathiness_offset"])
                voice_perf["belt"] = perf["belt"] * mix_spec["belt_scale"]
                harm = np.zeros(n)
                for (entry, note), pitch in zip(lead_notes, voice_pitches):
                    dur_s = note["duration_beats"] * beat_s + legato_overlap
                    tone = _syllable_audio(entry["syllable"],
                                           _midi_to_freq(pitch), dur_s,
                                           voice_perf, rng)
                    tone = tone * (0.4 + 0.6 * perf["dynamics"])
                    # Note start within its entry: entries carry one
                    # note in the common case; melisma notes follow
                    # in sequence from the entry start.
                    offset_beats = sum(
                        other["duration_beats"]
                        for other in entry["notes"][:entry["notes"].index(note)])
                    start = int(max(0, ((entry["start_beats"] or 0)
                                        + offset_beats) * beat_s + push_s)
                                * SAMPLE_RATE)
                    end = min(n, start + len(tone))
                    if end > start:
                        harm[start:end] += tone[:end - start]
                angle = (mix_spec["pan"] + 1.0) * np.pi / 4.0
                stem = np.stack([harm * mix_spec["gain"] * np.cos(angle),
                                 harm * mix_spec["gain"] * np.sin(angle)],
                                axis=1)
                stereo = stereo + stem
                stems[f"harmony_{v_index + 1}"] = stem
            peak = float(np.max(np.abs(stereo))) if len(stereo) else 0.0
            if peak > 0.95:
                gain = 0.95 / peak
                stereo = stereo * gain
                stems = {k: v * gain for k, v in stems.items()}

        result: Dict[str, Any] = {
            "audio": {"samples": stereo, "sample_rate": SAMPLE_RATE},
            "metadata": {
                "voice_id": voice_id, "seed": seed,
                "performance": perf,
                "syllables_rendered": rendered_syllables,
                "harmony": harmony,
                "warnings": [
                    "reference renderer: glottal source-filter voice "
                    "(V30: LF pulse source, formant resonator cascade, "
                    "articulated consonant segments) driven by the "
                    "phonics layer (defined formant trajectories); "
                    "measured ASR word error rate 1.046 against the "
                    "0.25 lyric-fidelity target (every held-out clip "
                    "at or above 1.0), so not an intelligible "
                    "singing voice yet (docs/real-audio-measurements.md). "
                    "A learned vocal model plugs into this interface.",
                ] + harmony_warnings,
            },
        }
        if stems is not None:
            result["stems"] = {
                name: {"samples": stem, "sample_rate": SAMPLE_RATE}
                for name, stem in stems.items()}
        return result
