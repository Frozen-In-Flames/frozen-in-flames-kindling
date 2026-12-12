"""Vocals and lyrics (Build Manual Part 7).

Vocals are the hardest quality challenge, so they are their own system:
syllable-level lyric alignment with per-language pronunciation, line-level
regeneration, expressive controls, automatic intelligibility reporting, and
explicit multilingual support. The reference implementations are
deterministic and rule-driven; learned models (neural G2P, singing
synthesis, ASR) plug into the same interfaces.
"""

from kindling.vocals.g2p import SUPPORTED_LANGUAGES, phonemize
from kindling.vocals.controls import default_performance, validate_performance
from kindling.vocals.alignment import align_line
from kindling.vocals.phonics import (
    formants_at,
    is_phonics_vowel,
    phonics_for_syllable,
    vowel_keys,
)
from kindling.vocals.source import formant_filter, glottal_source, shaped_noise
from kindling.vocals.renderer import ReferenceVocalRenderer
from kindling.vocals.learned import LearnedVocalRenderer
from kindling.vocals.harmony import (
    PARADIGM_NAMES,
    PARADIGMS,
    Scale,
    apply_paradigm,
    chromatic_parallel,
    consonance_metrics,
    resolve_harmony_spec,
)
from kindling.vocals.intelligibility import (
    IntelligibilityReport,
    word_error_rate,
)

__all__ = [
    "SUPPORTED_LANGUAGES",
    "phonemize",
    "default_performance",
    "validate_performance",
    "align_line",
    "formants_at",
    "is_phonics_vowel",
    "phonics_for_syllable",
    "vowel_keys",
    "formant_filter",
    "glottal_source",
    "shaped_noise",
    "ReferenceVocalRenderer",
    "LearnedVocalRenderer",
    "PARADIGM_NAMES",
    "PARADIGMS",
    "Scale",
    "apply_paradigm",
    "chromatic_parallel",
    "consonance_metrics",
    "resolve_harmony_spec",
    "IntelligibilityReport",
    "word_error_rate",
]
