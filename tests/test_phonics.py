"""Tests for the phonics layer (V29) and the renderer's use of it.

Thresholds are stated before the results they judge, per test. The
layer's contract: a target vowel becomes its phoneme plus its formant
structure (F1/F2/F3 targets and transitions), and the renderer
renders that trajectory. These tests pin the representation (tables,
key times, interpolation), the syllable conversion (nucleus, locus
keys from neighbouring voiced consonants), and the audible
consequence (the rendered spectrum orders itself by the phonics
targets, deterministically).
"""

import numpy as np
import pytest

from kindling.vocals import (
    formants_at,
    is_phonics_vowel,
    phonics_for_syllable,
    vowel_keys,
)
from kindling.vocals.controls import default_performance
from kindling.vocals.phonics import (
    CONSONANT_LOCI,
    DIPHTHONG_FORMANTS,
    VOWEL_FORMANTS,
)
from kindling.vocals.renderer import SAMPLE_RATE, _vowel_tone


# --- The representation ------------------------------------------------

def test_steady_vowel_keys_are_its_published_target():
    keys = vowel_keys("IY")
    assert keys, "IY must have phonics keys"
    assert all(k["f"] == VOWEL_FORMANTS["IY"] for k in keys)


def test_diphthong_keys_are_its_two_targets_at_the_glide_times():
    keys = vowel_keys("OW")
    assert [k["u"] for k in keys] == [0.22, 0.85]
    assert keys[0]["f"] == DIPHTHONG_FORMANTS["OW"][0]
    assert keys[1]["f"] == DIPHTHONG_FORMANTS["OW"][1]


def test_consonants_and_unknowns_have_no_vowel_keys():
    assert vowel_keys("K") is None
    assert vowel_keys("ZZ") is None
    assert not is_phonics_vowel("K")
    assert is_phonics_vowel("OW") and is_phonics_vowel("A")  # en + es


def test_formants_at_endpoints_and_glide_midpoint():
    keys = vowel_keys("OW")
    a, b = DIPHTHONG_FORMANTS["OW"]
    assert formants_at(keys, 0.0) == a          # clamped to first key
    assert formants_at(keys, 1.0) == b          # clamped to last key
    mid = formants_at(keys, 0.5)
    # Log-space interpolation: the midpoint F2 sits between the two
    # targets, nearer the geometric than the arithmetic mean.
    assert a[1] < mid[1] < b[1]
    assert abs(np.log(mid[1]) - 0.5 * (np.log(a[1]) + np.log(b[1]))) > 0.01


def test_formants_at_rejects_empty_keys():
    with pytest.raises(ValueError):
        formants_at([], 0.5)


# --- Syllable conversion -------------------------------------------------

def test_syllable_nucleus_and_coda_locus():
    out = phonics_for_syllable({"phonemes": ["S", "OW", "L"]})
    assert out["nucleus"] == 1 and out["nucleus_phoneme"] == "OW"
    # The coda L postures the tract: its locus is the last key.
    assert out["keys"][-1]["u"] == 1.0
    assert out["keys"][-1]["f"] == CONSONANT_LOCI["L"]


def test_syllable_onset_locus_and_plain_diphthong():
    out = phonics_for_syllable({"phonemes": ["W", "OW", "T"]})
    assert out["keys"][0]["u"] == 0.0
    assert out["keys"][0]["f"] == CONSONANT_LOCI["W"]
    plain = phonics_for_syllable({"phonemes": ["HH", "AW", "S"]})
    assert [k["u"] for k in plain["keys"]] == [0.22, 0.85]  # no loci


def test_vowelless_syllable_has_no_trajectory():
    out = phonics_for_syllable({"phonemes": ["S", "T"]})
    assert out["nucleus"] == -1 and out["keys"] == []


# --- The renderer renders the trajectory ---------------------------------

def _band_ratio(tone: np.ndarray, hi=(1900, 2700), lo=(650, 1050)) -> float:
    seg = tone[len(tone) // 3: 2 * len(tone) // 3]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
    freqs = np.fft.rfftfreq(len(seg), 1 / SAMPLE_RATE)

    def energy(band):
        return spec[(freqs >= band[0]) & (freqs < band[1])].sum()

    return energy(hi) / energy(lo)


def test_rendered_spectrum_orders_by_the_phonics_targets():
    # IY's F2 (2290) sits in the high band, UW's (870) in the low
    # band: the rendered energy ratio must order IY above UW.
    perf = default_performance()
    ratios = {}
    for ph in ("IY", "UW"):
        keys = phonics_for_syllable({"phonemes": [ph]})["keys"]
        tone = _vowel_tone(130.0, 0.4, perf, np.random.RandomState(3), keys)
        ratios[ph] = _band_ratio(tone)
    assert ratios["IY"] > 2 * ratios["UW"], ratios


def test_rendered_vowel_is_deterministic_with_keys():
    perf = default_performance()
    keys = phonics_for_syllable({"phonemes": ["B", "OW", "T"]})["keys"]
    a = _vowel_tone(130.0, 0.3, perf, np.random.RandomState(5), keys)
    b = _vowel_tone(130.0, 0.3, perf, np.random.RandomState(5), keys)
    assert np.array_equal(a, b)


def test_rendered_glide_moves_the_spectrum():
    # OW's F2 glides 840 -> 1020. Threshold, stated before the
    # measurement: the energy ratio between the F2 arrival band
    # (950-1150 Hz) and the departure band (720-900 Hz) at least
    # doubles from the early window to the late window. The
    # trajectory must be in the signal, not just in the table.
    perf = default_performance()
    keys = phonics_for_syllable({"phonemes": ["OW"]})["keys"]
    tone = _vowel_tone(130.0, 0.6, perf, np.random.RandomState(3), keys)
    n = len(tone)

    def arrival_ratio(seg):
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        freqs = np.fft.rfftfreq(len(seg), 1 / SAMPLE_RATE)
        arr = spec[(freqs >= 950) & (freqs < 1150)].sum()
        dep = spec[(freqs >= 720) & (freqs < 900)].sum()
        return arr / dep

    early = arrival_ratio(tone[int(n * 0.08): int(n * 0.30)])
    late = arrival_ratio(tone[int(n * 0.70): int(n * 0.92)])
    assert late > 2 * early, (early, late)
