# Real-voice fixtures

Every WAV in this directory is a real recording of the voice owner's
own voice (Aries Hilton), taken from the corpus he recorded for his
voice model (the aries-voice-tts training corpus: Harvard sentences,
a phoneme word list, and directed line reads, 44.1 kHz mono). These
are not synthesized. Ground truth text for every clip is known from
the corpus transcript file, which is what makes measurement against
them possible.

## takes/ (used by tests-web/real-take.test.mjs)

Single-word takes cut from the corpus word-list recording (clip B1,
a read list of English words). Cut boundaries are the midpoints
between neighbouring words, located with ASR word timestamps
(faster-whisper base). Each take is one real spoken word:

- boat.wav, go.wav, note.wav, show.wav, soul.wav, cool.wav, house.wav:
  the word in the filename, spoken by the owner.
- gap.wav: the quietest 0.7 s window of the same recording (real
  silence between words), the negative control.

Regenerate with `tools/extract_voice_fixtures.py` (needs the corpus
and an ASR model; see the tool's header).

## heldout/ (used by tests/test_real_audio_intelligibility.py)

Whole corpus clips that the calibration work never touches: the
held-out set for the intelligibility measurement. `manifest.json`
maps each clip id to its ground-truth text (the corpus transcript).

- C1..C10: Harvard sentences, one per clip.
- F1: "Enemy spotted." F11: "Victory."

The split is the discipline: B1 supplied every calibration take;
these clips were never used to fit anything, so scoring ASR against
their known text is a held-out measurement, not a training score.
