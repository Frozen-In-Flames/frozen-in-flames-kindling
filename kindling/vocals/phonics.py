"""Phonics layer (V29).

The owner's diagnosis, stated when the V28 measurements landed: you
need to form vowels before you can form words; if you cannot form
words, convert the vowels into their phonics. V28's renderer shaped
its vowels as plain harmonic stacks with a fixed spectral rolloff:
no formant structure, so no vowel identity, and the ASR instrument
recovered nothing (WER 1.000 against the 0.25 lyric-fidelity target).

This module is the layer that sits between the lyric's vowel targets
(the phoneme score from g2p) and the renderer. It converts each
target vowel into its phonics representation: the phoneme plus its
formant structure, F1/F2/F3 targets and the transitions between
them, expressed as timed keyframes over the vowel's own span
(u in [0, 1]). The renderer then renders a phoneme sequence with
defined formant trajectories instead of a static harmonic recipe.

The formant values are the standard published adult reference
targets, the same table the web implementation carries
(web/js/phonemes.js), so the two stacks describe the same vowels.
Diphthongs are two-target trajectories (a glide from the first
target to the second, keyed at the same u positions the web
renderer uses). Neighbouring nasals, liquids, and glides contribute
locus keys at the edges: a real vowel's formants travel from the
onset consonant's posture and toward the coda's, and the trajectory
says so instead of starting cold at the target.

Deterministic, dependency-free, and shared by every consumer: the
renderer renders from these keys, and tests measure against them.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

# Monophthongs: one formant target [F1, F2, F3] in Hz.
VOWEL_FORMANTS: Dict[str, List[float]] = {
    "IY": [270, 2290, 3010], "IH": [390, 1990, 2550],
    "EH": [530, 1840, 2480], "AE": [660, 1720, 2410],
    "AA": [730, 1090, 2440], "AO": [570, 840, 2410],
    "UH": [440, 1020, 2240], "UW": [300, 870, 2240],
    "AH": [520, 1190, 2390], "ER": [490, 1350, 1690],
    "AX": [500, 1200, 2400],  # schwa: the neutral centre of the space
}

# Diphthongs: a two-target trajectory [from, to].
DIPHTHONG_FORMANTS: Dict[str, List[List[float]]] = {
    "AY": [[730, 1090, 2440], [390, 1990, 2550]],
    "AW": [[730, 1090, 2440], [440, 1020, 2240]],
    "OY": [[570, 840, 2410], [390, 1990, 2550]],
    "EY": [[530, 1840, 2480], [390, 1990, 2550]],
    "OW": [[570, 840, 2410], [440, 1020, 2240]],
}

# Spanish monophthongs (g2p 'es' phoneme names): published reference
# values for the five-vowel system.
ES_VOWEL_FORMANTS: Dict[str, List[float]] = {
    "A": [700, 1220, 2600], "E": [500, 1800, 2500],
    "I": [280, 2250, 3000], "O": [450, 900, 2400],
    "U": [320, 800, 2300],
}

# Formant postures of the voiced consonants that border a vowel and
# bend its edges (nasals, liquids, glides), from the same published
# table the web phoneme layer carries. Obstruents contribute no
# locus: the tract is closed or constricted, not postured.
CONSONANT_LOCI: Dict[str, List[float]] = {
    "M": [250, 950, 2100], "N": [250, 1050, 2300], "NG": [260, 1150, 2500],
    "L": [360, 1300, 2600], "R": [470, 1180, 1620],
    "W": [300, 870, 2240], "Y": [270, 2290, 3010],
}

# Keyframe positions (u, fraction of the vowel segment) for a
# diphthong's two targets: the glide leaves the first target early
# and settles on the second before the segment ends. These mirror
# web/js/render.js buildFormantTrack so both stacks shape the same
# trajectory.
_GLIDE_FROM_U = 0.22
_GLIDE_TO_U = 0.85
_STEADY_KEYS = (0.3, 0.7)


def is_phonics_vowel(ph: str) -> bool:
    return ph in VOWEL_FORMANTS or ph in DIPHTHONG_FORMANTS \
        or ph in ES_VOWEL_FORMANTS


def vowel_keys(ph: str) -> Optional[List[Dict[str, Any]]]:
    """The phonics trajectory of one vowel phoneme, on its own span.

    Returns [{u, f: [F1, F2, F3]}] or None when the phoneme has no
    formant structure of its own (a consonant, or an unknown name).
    """
    if ph in DIPHTHONG_FORMANTS:
        a, b = DIPHTHONG_FORMANTS[ph]
        return [{"u": _GLIDE_FROM_U, "f": list(a)},
                {"u": _GLIDE_TO_U, "f": list(b)}]
    target = VOWEL_FORMANTS.get(ph) or ES_VOWEL_FORMANTS.get(ph)
    if target is None:
        return None
    return [{"u": u, "f": list(target)} for u in _STEADY_KEYS]


def phonics_for_syllable(syllable: Dict[str, Any]) -> Dict[str, Any]:
    """Convert one syllable's phoneme list into its phonics form.

    Returns {
      "phonemes": [...],            # unchanged, in order
      "nucleus": int,               # index of the vowel, or -1
      "nucleus_phoneme": str|None,
      "keys": [{u, f}],             # formant trajectory over the
                                    # vowel segment, locus keys from
                                    # neighbouring voiced consonants
                                    # included at the edges
    }
    A syllable with no vowel gets keys=[] and nucleus=-1; the
    renderer falls back to its consonant path for it, as before.
    """
    phones = list(syllable.get("phonemes", []))
    nuc = -1
    for i, p in enumerate(phones):
        if is_phonics_vowel(p):
            nuc = i
            break
    if nuc < 0:
        return {"phonemes": phones, "nucleus": -1,
                "nucleus_phoneme": None, "keys": []}
    keys = vowel_keys(phones[nuc]) or []
    if nuc > 0 and phones[nuc - 1] in CONSONANT_LOCI:
        keys = [{"u": 0.0, "f": list(CONSONANT_LOCI[phones[nuc - 1]])}] + keys
    if nuc + 1 < len(phones) and phones[nuc + 1] in CONSONANT_LOCI:
        keys = keys + [{"u": 1.0, "f": list(CONSONANT_LOCI[phones[nuc + 1]])}]
    keys.sort(key=lambda k: k["u"])
    return {"phonemes": phones, "nucleus": nuc,
            "nucleus_phoneme": phones[nuc], "keys": keys}


def formants_at(keys: List[Dict[str, Any]], u: float) -> List[float]:
    """The formant triple at span fraction u.

    Log-space interpolation with a smoothstep between keys (a
    trajectory, not a staircase), clamped to the end keys outside
    their range. Mirrors web/js/render.js trackAt.
    """
    if not keys:
        raise ValueError("formants_at needs at least one key")
    if u <= keys[0]["u"]:
        return list(keys[0]["f"])
    if u >= keys[-1]["u"]:
        return list(keys[-1]["f"])
    for a, b in zip(keys, keys[1:]):
        if a["u"] <= u <= b["u"]:
            t = (u - a["u"]) / max(1e-9, b["u"] - a["u"])
            t = t * t * (3 - 2 * t)
            return [math.exp(math.log(fa) + t * (math.log(fb) - math.log(fa)))
                    for fa, fb in zip(a["f"], b["f"])]
    return list(keys[-1]["f"])


def formant_track(keys: List[Dict[str, Any]], us) -> List[List[float]]:
    """formants_at over a sequence of u values (one per sample)."""
    return [formants_at(keys, float(u)) for u in us]
