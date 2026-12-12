"""Harmonic paradigms (V33): named, reusable harmony structures.

Aries's direction after the V32 report: "Maybe if Kindling had ways
to do Harmonic Paradigms then it would solve that current issue you
were saying." The V32 issue a paradigm can address is sung quality:
a voice harmonizing with itself in a structured paradigm reads as
singing in a way a single speech-model line does not. It does not
address Spanish (that needs Spanish training material for the
voice), and whether the result sounds like singing remains a
listening judgment; what this module makes measurable is whether
the harmony voices land on the notes the paradigm intends, whether
the stack is consonant and in key, and whether the lead stays
intelligible with the harmonies present.

Before V33 the `harmonies` performance control was a fixed chromatic
shift (a major third above every note, whatever the key). That is
not a paradigm; it is the negative control this module keeps for
measurement (`chromatic_parallel`), because a metric that cannot
tell a paradigm from a chromatic shift is not a metric.

A paradigm here is a first-class named rule: given a scale, an
optional chord progression, and the lead melody, it produces harmony
voices with stated voice-leading behavior. Paradigms operate in
diatonic step space (scale degrees, octave aware), so a third above
the lead is a major or minor third as the key dictates, never a
fixed semitone count. Chromatic lead notes are snapped to the
nearest scale tone before the rule applies (ties snap down), and the
snap is reported, so a chromatic passing tone gets a diatonic
harmony and the record says so.

There was no scale or chord theory code in the repository to reuse
(checked: the only pitch arithmetic was sampler semitone shifting),
so the theory lives here, small and testable: seven-note scales,
diatonic triads and sevenths, and the paradigm registry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

# Seven-note scales as semitone intervals from the tonic.
SCALE_MODES: Dict[str, Tuple[int, ...]] = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "natural_minor": (0, 2, 3, 5, 7, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
}

# Interval classes (semitones mod 12) counted consonant for the
# stack metric: unison/octave, minor and major thirds, perfect
# fifth, minor and major sixths. Seconds, the tritone, and sevenths
# count dissonant. The perfect fourth (5) is counted dissonant
# against the lead, as in two-voice counterpoint; quartal paradigms
# therefore score lower on this metric by design, which the record
# states rather than hides.
CONSONANT_CLASSES = {0, 3, 4, 7, 8, 9}


class Scale:
    """A seven-note scale anchored at a tonic MIDI pitch.

    Diatonic step space: step 0 is the tonic pitch itself, step 7
    the tonic an octave up, step -1 the degree below the tonic.
    """

    def __init__(self, tonic: int = 60, mode: str = "major"):
        if mode not in SCALE_MODES:
            raise ValueError(
                f"unknown scale mode {mode!r}. Known: {sorted(SCALE_MODES)}")
        self.tonic = int(tonic)
        self.mode = mode
        self.intervals = SCALE_MODES[mode]

    @property
    def pitch_classes(self) -> List[int]:
        return [(self.tonic + iv) % 12 for iv in self.intervals]

    def pitch_at_step(self, step: int) -> int:
        octave, degree = divmod(int(step), 7)
        return self.tonic + 12 * octave + self.intervals[degree]

    def step_of(self, pitch: int) -> Tuple[int, int, int]:
        """(step, snapped_pitch, offset) for a lead pitch.

        offset is pitch minus snapped_pitch: 0 when the note is in
        the scale, nonzero for a chromatic note. Ties (a chromatic
        note equidistant from two scale tones, possible where the
        scale has a whole step) snap down.
        """
        # Search a window around the pitch; steps are monotonic in
        # pitch, so the nearest snapped pitch is nearby.
        approx = round((pitch - self.tonic) / 12.0 * 7)
        best_step, best_pitch, best_dist = None, None, None
        for step in range(approx - 8, approx + 9):
            candidate = self.pitch_at_step(step)
            dist = abs(candidate - pitch)
            if best_dist is None or dist < best_dist:
                best_step, best_pitch, best_dist = step, candidate, dist
        return best_step, best_pitch, pitch - best_pitch

    def contains(self, pitch: int) -> bool:
        return (pitch - self.tonic) % 12 in self.intervals

    def degree_pitch_classes(self, degree: int,
                             quality: str = "triad") -> List[int]:
        """Pitch classes of the diatonic chord on a 1-based degree."""
        if not 1 <= degree <= 7:
            raise ValueError(f"chord degree must be 1..7, got {degree}")
        if quality not in ("triad", "seventh"):
            raise ValueError(f"chord quality must be 'triad' or "
                             f"'seventh', got {quality!r}")
        steps = [degree - 1, degree + 1, degree + 3]
        if quality == "seventh":
            steps.append(degree + 5)
        return [self.pitch_at_step(s) % 12 for s in steps]

    def describe(self) -> Dict[str, Any]:
        return {"tonic": self.tonic, "mode": self.mode,
                "pitch_classes": self.pitch_classes}


def _steps_of(lead: Sequence[int], scale: Scale) -> Tuple[List[int], List[int]]:
    steps, offsets = [], []
    for pitch in lead:
        step, _snapped, offset = scale.step_of(int(pitch))
        steps.append(step)
        offsets.append(offset)
    return steps, offsets


def _step_voice(lead: Sequence[int], scale: Scale,
                step_offset: int) -> List[int]:
    steps, _ = _steps_of(lead, scale)
    return [scale.pitch_at_step(s + step_offset) for s in steps]


def _pedal_voice(lead: Sequence[int], scale: Scale,
                 degree: int) -> List[int]:
    """Constant pedal on a scale degree, placed below the lead.

    The pedal pitch is the highest pitch of that degree at or below
    (lowest lead note minus a third), so it sits under the melody
    without crossing it. It does not move when the lead moves; that
    stillness against the moving lead is the paradigm.
    """
    floor = min(lead) - 4
    step = degree - 1
    while scale.pitch_at_step(step + 7) <= floor:
        step += 7
    while scale.pitch_at_step(step) > floor:
        step -= 7
    pedal = scale.pitch_at_step(step)
    return [pedal] * len(lead)


def _expand_progression(progression: Sequence[Dict[str, Any]],
                        n_notes: int) -> List[Dict[str, Any]]:
    """Per-note chord list from progression entries.

    Each entry is {"degree": 1..7, "quality": "triad"|"seventh",
    "span_notes": k}. Entries without span_notes cover one note.
    A progression shorter than the line cycles; a longer one is
    truncated. Both are stated in the paradigm metadata by the
    caller, never silently invented here.
    """
    expanded: List[Dict[str, Any]] = []
    for entry in progression:
        span = int(entry.get("span_notes", 1))
        if span < 1:
            raise ValueError(f"progression span_notes must be >= 1, "
                             f"got {span}")
        expanded.extend([entry] * span)
    if not expanded:
        raise ValueError("chord_tone paradigm needs a progression")
    if len(expanded) >= n_notes:
        return expanded[:n_notes]
    return [expanded[i % len(expanded)] for i in range(n_notes)]


def _chord_tone_voice(lead: Sequence[int], scale: Scale,
                      progression: Sequence[Dict[str, Any]],
                      side: str) -> List[int]:
    """Nearest chord tone on one side of the lead, voice-led.

    Candidates are chord tones strictly above (side="above") or
    strictly below (side="below") the lead note, within an octave.
    Among candidates the voice chooses the one closest to its
    previous note (smallest leap), which is the voice-leading rule;
    the first note takes the candidate closest to the lead. The
    voice never doubles the lead in unison and never crosses to
    the other side.
    """
    chords = _expand_progression(progression, len(lead))
    voice: List[int] = []
    prev: Optional[int] = None
    for pitch, chord in zip(lead, chords):
        pcs = scale.degree_pitch_classes(int(chord["degree"]),
                                         chord.get("quality", "triad"))
        candidates = []
        for cand in range(pitch - 12, pitch + 13):
            if cand % 12 not in pcs or cand == pitch:
                continue
            if side == "above" and pitch < cand <= pitch + 12:
                candidates.append(cand)
            if side == "below" and pitch - 12 <= cand < pitch:
                candidates.append(cand)
        if not candidates:
            raise ValueError(
                f"no chord tone {side} lead pitch {pitch} for chord "
                f"{chord}; refusing to guess")
        if prev is None:
            choice = min(candidates, key=lambda c: abs(c - pitch))
        else:
            choice = min(candidates,
                         key=lambda c: (abs(c - prev), abs(c - pitch)))
        voice.append(choice)
        prev = choice
    return voice


def _contrary_voice(lead: Sequence[int], scale: Scale,
                    octave_down: bool = False) -> List[int]:
    """Mirror the lead's diatonic motion around the tonic degree.

    The axis is the tonic step nearest the first lead note. When the
    lead rises a step, the harmony falls a step. The optional second
    voice is the mirror an octave lower.
    """
    steps, _ = _steps_of(lead, scale)
    axis_step = round(steps[0] / 7.0) * 7
    drop = 7 if octave_down else 0
    return [scale.pitch_at_step(2 * axis_step - s - drop) for s in steps]


@dataclass
class Paradigm:
    name: str
    description: str
    voice_rules: List[Callable[..., List[int]]] = field(default_factory=list)
    needs_progression: bool = False

    @property
    def max_voices(self) -> int:
        return len(self.voice_rules)


def _paradigms() -> Dict[str, Paradigm]:
    def steps(offset: int) -> Callable[..., List[int]]:
        return lambda lead, scale, prog=None: _step_voice(lead, scale, offset)

    registry = [
        Paradigm(
            "diatonic_third",
            "Voices a diatonic third above, then a third below, then "
            "a third above at the octave. The third is major or "
            "minor as the key dictates; parallel motion with the "
            "lead, always in scale.",
            [steps(2), steps(-2), steps(9)]),
        Paradigm(
            "diatonic_sixth",
            "Voices a diatonic sixth below, then a sixth above. "
            "Same pitch classes as the third paradigm at a wider "
            "spacing, so the stack opens up around the lead.",
            [steps(-5), steps(5)]),
        Paradigm(
            "octave_double",
            "Octave doubling above, then below. Pitch-exact: a "
            "chromatic lead note is doubled chromatically, because "
            "the paradigm is identity at the octave, not diatonic "
            "motion.",
            [lambda lead, scale, prog=None: [p + 12 for p in lead],
             lambda lead, scale, prog=None: [p - 12 for p in lead]]),
        Paradigm(
            "fifth_pedal",
            "A constant dominant pedal under the moving lead, then "
            "a tonic pedal below it. The harmony stands still; the "
            "lead creates the tension and release against it.",
            [lambda lead, scale, prog=None: _pedal_voice(lead, scale, 5),
             lambda lead, scale, prog=None: _pedal_voice(lead, scale, 1)]),
        Paradigm(
            "chord_tone",
            "Harmony voices take chord tones of the given "
            "progression, one above and one below the lead, each "
            "choosing the candidate with the smallest leap from "
            "its previous note. Follows the harmony of the song "
            "instead of the shape of the melody.",
            [lambda lead, scale, prog=None: _chord_tone_voice(
                lead, scale, prog, "above"),
             lambda lead, scale, prog=None: _chord_tone_voice(
                lead, scale, prog, "below")],
            needs_progression=True),
        Paradigm(
            "contrary_motion",
            "The harmony mirrors the lead's diatonic motion around "
            "the tonic degree: lead up a step, harmony down a step. "
            "Second voice is the mirror an octave lower.",
            [lambda lead, scale, prog=None: _contrary_voice(lead, scale),
             lambda lead, scale, prog=None: _contrary_voice(
                 lead, scale, octave_down=True)]),
        Paradigm(
            "quartal_stack",
            "Stacked diatonic fourths above the lead, then a fourth "
            "below. Open, modern spacing; the fourth against the "
            "lead counts dissonant in the consonance metric, which "
            "is stated in the record.",
            [steps(3), steps(6), steps(-4)]),
    ]
    return {p.name: p for p in registry}


PARADIGMS: Dict[str, Paradigm] = _paradigms()
PARADIGM_NAMES = sorted(PARADIGMS)


def consonance_metrics(lead: Sequence[int],
                       voices: Sequence[Sequence[int]],
                       scale: Scale) -> Dict[str, Any]:
    """Interval distribution and consonance of a harmony stack.

    Reports the interval-class histogram against the lead, the
    consonant fraction (CONSONANT_CLASSES), and the fraction of
    harmony pitches inside the scale. The chromatic-shift control
    scores a perfect consonant fraction at +4 semitones and fails
    scale membership, which is why both numbers are reported.
    """
    histogram: Dict[str, int] = {}
    total = consonant = in_scale = 0
    for voice in voices:
        for lead_pitch, harm_pitch in zip(lead, voice):
            interval_class = (harm_pitch - lead_pitch) % 12
            histogram[str(interval_class)] = \
                histogram.get(str(interval_class), 0) + 1
            total += 1
            if interval_class in CONSONANT_CLASSES:
                consonant += 1
            if scale.contains(harm_pitch):
                in_scale += 1
    return {
        "interval_class_histogram": histogram,
        "consonant_fraction": round(consonant / total, 4) if total else 0.0,
        "scale_membership_fraction": round(in_scale / total, 4) if total else 0.0,
        "harmony_notes": total,
    }


def apply_paradigm(name: str, lead_pitches: Sequence[int], scale: Scale,
                   progression: Optional[Sequence[Dict[str, Any]]] = None,
                   voice_count: Optional[int] = None) -> Dict[str, Any]:
    """Run a paradigm over a lead melody.

    Returns the harmony voices (MIDI pitches per lead note), the
    intervals against the lead, any chromatic lead notes that were
    snapped, and the consonance metrics of the stack.
    """
    if name not in PARADIGMS:
        raise ValueError(
            f"unknown harmonic paradigm {name!r}. Known: {PARADIGM_NAMES}")
    paradigm = PARADIGMS[name]
    lead = [int(p) for p in lead_pitches]
    if not lead:
        raise ValueError("paradigm needs at least one lead note")
    if paradigm.needs_progression and not progression:
        raise ValueError(
            f"paradigm {name!r} follows a chord progression; pass "
            f"progression=[{{'degree': 1}}, ...] in the harmony spec")
    count = paradigm.max_voices if voice_count is None else int(voice_count)
    if not 1 <= count <= paradigm.max_voices:
        raise ValueError(
            f"paradigm {name!r} provides {paradigm.max_voices} "
            f"voice(s); voice_count must be in "
            f"[1, {paradigm.max_voices}], got {voice_count}")
    voices = [rule(lead, scale, progression)
              for rule in paradigm.voice_rules[:count]]
    _steps, offsets = _steps_of(lead, scale)
    snapped = [{"note_index": i, "lead_pitch": lead[i], "offset": offsets[i]}
               for i in range(len(lead)) if offsets[i] != 0]
    return {
        "paradigm": name,
        "description": paradigm.description,
        "scale": scale.describe(),
        "lead_pitches": lead,
        "voices": voices,
        "intervals_semitones": [[h - lead[i] for i, h in enumerate(voice)]
                                for voice in voices],
        "chromatic_lead_notes_snapped": snapped,
        "consonance": consonance_metrics(lead, voices, scale),
    }


def chromatic_parallel(lead_pitches: Sequence[int],
                       semitones: int = 4) -> List[List[int]]:
    """The negative control: fixed chromatic shift, ignoring key.

    This is what the pre-V33 `harmonies` control did. It exists so
    the metrics can be shown to discriminate: at +4 semitones every
    interval is a major third (consonant by interval class) while
    the harmony leaves the scale on most degrees.
    """
    return [[int(p) + semitones for p in lead_pitches]]


# ------------------------------------------------------------ spec handling
DEFAULT_HARMONY_LEVEL = 0.45
DEFAULT_HARMONY_SPREAD = 0.6
# Pan positions per harmony voice at spread 1.0, alternating sides
# so two voices bracket the lead instead of stacking on one side.
_PAN_PATTERN = (-0.7, 0.7, -0.35, 0.35)


def resolve_harmony_spec(lyric_line: Dict[str, Any],
                         performance: Dict[str, Any],
                         lead_pitches: Sequence[int],
                         ) -> Optional[Dict[str, Any]]:
    """Merge the line's harmony spec with performance controls.

    Musical context (paradigm, tonic, mode, progression) comes from
    lyric_line["harmony"]; performance controls (harmonies count,
    harmony_paradigm, harmony_level, harmony_spread) set how much
    of it is sung and how wide. The line spec wins where both speak.
    Returns None when no harmony is requested. When harmony is
    requested without a key, the tonic defaults to the first lead
    note's pitch class in major and the assumption is reported in
    the spec's warnings, never buried.
    """
    line_spec = dict(lyric_line.get("harmony") or {})
    paradigm_name = (line_spec.get("paradigm")
                     or performance.get("harmony_paradigm"))
    voices = line_spec.get("voices", performance.get("harmonies", 0))
    if paradigm_name in (None, "none") and not voices:
        return None
    if paradigm_name in (None, "none"):
        paradigm_name = "diatonic_third"
    if paradigm_name not in PARADIGMS:
        raise ValueError(
            f"unknown harmonic paradigm {paradigm_name!r}. "
            f"Known: {PARADIGM_NAMES}")
    if not voices:
        voices = 1
    warnings: List[str] = []
    tonic = line_spec.get("tonic")
    if tonic is None:
        tonic = int(lead_pitches[0]) if lead_pitches else 60
        warnings.append(
            "harmony key not specified: tonic assumed from the "
            "first lead note in major; pass harmony={'tonic': ..., "
            "'mode': ...} on the line to state the key")
    scale = Scale(tonic=int(tonic), mode=line_spec.get("mode", "major"))
    level = float(line_spec.get("level",
                                performance.get("harmony_level",
                                                DEFAULT_HARMONY_LEVEL)))
    spread = float(line_spec.get("spread",
                                 performance.get("harmony_spread",
                                                 DEFAULT_HARMONY_SPREAD)))
    if not 0.0 <= level <= 1.0:
        raise ValueError(f"harmony level must be in [0, 1], got {level}")
    if not 0.0 <= spread <= 1.0:
        raise ValueError(f"harmony spread must be in [0, 1], got {spread}")
    result = apply_paradigm(paradigm_name, lead_pitches, scale,
                            progression=line_spec.get("progression"),
                            voice_count=int(voices))
    result["level"] = level
    result["spread"] = spread
    result["voice_mix"] = [
        {"gain": round(level / (len(result["voices"]) ** 0.5), 4),
         "pan": round(spread * _PAN_PATTERN[i % len(_PAN_PATTERN)], 4),
         "breathiness_offset": 0.10,
         "belt_scale": 0.5}
        for i in range(len(result["voices"]))]
    result["warnings"] = warnings
    return result
