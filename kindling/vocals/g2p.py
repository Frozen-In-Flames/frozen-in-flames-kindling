"""Grapheme-to-phoneme with per-language handling (Part 7).

SUPPORTED_LANGUAGES lists exactly what the reference implementation covers;
every language is tested separately. English uses letter-to-sound rules with
an exception lexicon, syllabification, stress heuristics, and elision.
Spanish uses its near-phonetic spelling plus real stress rules. Learned G2P
models plug into the Phonemizer interface later; the interface is the
contract, these are the reference implementations.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple

ARPABET_VOWELS = {"IY", "IH", "EY", "EH", "AE", "AA", "AO", "OW", "UW", "UH",
                  "AH", "AY", "AW", "OY", "ER", "AX"}


class Phonemizer(ABC):
    """Contract for per-language pronunciation."""

    @property
    @abstractmethod
    def language(self) -> str:
        """BCP 47 code."""

    @property
    @abstractmethod
    def language_name(self) -> str:
        pass

    @abstractmethod
    def phonemize(self, text: str) -> List[Dict]:
        """Text to a list of syllables.

        Each syllable: {"graphemes": str, "phonemes": [str],
        "stress": 0|1|2}. Stress 1 is primary.
        """


# ---------------------------------------------------------------- English
# V31: the learned vocal renderer made the G2P the measured bottleneck
# (the model faithfully renders the phonemes it is given, so a wrong
# reading is a wrong word). The rules below are general English
# letter-to-sound classes (silent-e with soft c/g, r-controlled
# vowels, -ed/-s allomorphs, doubled-consonant collapse, unstressed
# reduction, open-syllable lengthening) plus a small exception lexicon
# of irregular function words. No measurement-set word is an exception:
# the harness and novel lines are read by the same general rules as
# any other text.
_EN_SYLLABLE_EXCEPTIONS = {
    # word: [[(graphemes, [phonemes], stress)], ...]
    "every": [[("e", ["EH"], 1)], [("very", ["V", "R", "IY"], 0)]],
    "family": [[("fa", ["F", "AE"], 1)], [("mi", ["M"], 0)],
               [("ly", ["L", "IY"], 0)]],
    "different": [[("di", ["D", "IH"], 1)], [("ffe", ["F"], 0)],
                  [("rent", ["R", "AH", "N", "T"], 0)]],
    "business": [[("busi", ["B", "IH", "Z"], 1)],
                 [("ness", ["N", "AH", "S"], 0)]],
    "beside": [[("be", ["B", "IH"], 0)], [("side", ["S", "AY", "D"], 1)]],
}

# Irregular words the rules cannot derive: function words and common
# irregulars. Value: (phonemes, stress). Stress 0 marks function words
# that carry no primary stress in a line.
_EN_EXCEPTIONS = {
    "the": (["DH", "AH"], 0), "a": (["AH"], 0), "an": (["AE", "N"], 0),
    "of": (["AH", "V"], 0), "to": (["T", "UW"], 0),
    "and": (["AE", "N", "D"], 0), "is": (["IH", "Z"], 0),
    "are": (["AA", "R"], 0), "was": (["W", "AH", "Z"], 0),
    "were": (["W", "ER"], 0), "you": (["Y", "UW"], 0),
    "i": (["AY"], 1), "we": (["W", "IY"], 0), "she": (["SH", "IY"], 0),
    "he": (["HH", "IY"], 0), "they": (["DH", "EY"], 0),
    "this": (["DH", "IH", "S"], 0), "that": (["DH", "AE", "T"], 0),
    "than": (["DH", "AE", "N"], 0), "then": (["DH", "EH", "N"], 0),
    "there": (["DH", "EH", "R"], 0), "their": (["DH", "EH", "R"], 0),
    "them": (["DH", "EH", "M"], 0), "with": (["W", "IH", "DH"], 0),
    "two": (["T", "UW"], 1), "one": (["W", "AH", "N"], 1),
    "once": (["W", "AH", "N", "S"], 1), "said": (["S", "EH", "D"], 1),
    "says": (["S", "EH", "Z"], 1), "have": (["HH", "AE", "V"], 0),
    "has": (["HH", "AE", "Z"], 0), "do": (["D", "UW"], 0),
    "does": (["D", "AH", "Z"], 0), "done": (["D", "AH", "N"], 1),
    "gone": (["G", "AO", "N"], 1), "come": (["K", "AH", "M"], 1),
    "some": (["S", "AH", "M"], 0), "love": (["L", "AH", "V"], 1),
    "move": (["M", "UW", "V"], 1), "prove": (["P", "R", "UW", "V"], 1),
    "heart": (["HH", "AA", "R", "T"], 1), "eye": (["AY"], 1),
    "buy": (["B", "AY"], 1), "guy": (["G", "AY"], 1),
    "through": (["TH", "R", "UW"], 0),
    "thought": (["TH", "AO", "T"], 1), "though": (["DH", "OW"], 0),
    "tough": (["T", "AH", "F"], 1), "enough": (["IH", "N", "AH", "F"], 1),
    "laugh": (["L", "AE", "F"], 1), "half": (["HH", "AE", "F"], 1),
    "could": (["K", "UH", "D"], 0), "would": (["W", "UH", "D"], 0),
    "should": (["SH", "UH", "D"], 0), "who": (["HH", "UW"], 0),
    "whole": (["HH", "OW", "L"], 1), "choir": (["K", "W", "AY", "R"], 1),
    "la": (["L", "AA"], 1), "women": (["W", "IH", "M", "AH", "N"], 1),
    "woman": (["W", "UH", "M", "AH", "N"], 1),
    "busy": (["B", "IH", "Z", "IY"], 1),
    "sugar": (["SH", "UH", "G", "ER"], 1),
    "sure": (["SH", "UH", "R"], 1), "friend": (["F", "R", "EH", "N", "D"], 1),
    "people": (["P", "IY", "P", "AH", "L"], 1),
    "height": (["HH", "AY", "T"], 1), "weight": (["W", "EY", "T"], 1),
    "eight": (["EY", "T"], 1), "great": (["G", "R", "EY", "T"], 1),
    "break": (["B", "R", "EY", "K"], 1), "steak": (["S", "T", "EY", "K"], 1),
    "head": (["HH", "EH", "D"], 1), "bread": (["B", "R", "EH", "D"], 1),
    "dead": (["D", "EH", "D"], 1), "ready": (["R", "EH", "D", "IY"], 1),
    "heavy": (["HH", "EH", "V", "IY"], 1),
    "steady": (["S", "T", "EH", "D", "IY"], 1),
    "weather": (["W", "EH", "DH", "ER"], 1),
    "leather": (["L", "EH", "DH", "ER"], 1),
    "blood": (["B", "L", "AH", "D"], 1), "flood": (["F", "L", "AH", "D"], 1),
    "door": (["D", "AO", "R"], 1), "floor": (["F", "L", "AO", "R"], 1),
    "poor": (["P", "UH", "R"], 1), "machine": (["M", "AH", "SH", "IY", "N"], 1),
    "police": (["P", "AH", "L", "IY", "S"], 1),
    "give": (["G", "IH", "V"], 1), "get": (["G", "EH", "T"], 1),
    "girl": (["G", "ER", "L"], 1), "gift": (["G", "IH", "F", "T"], 1),
    "begin": (["B", "IH", "G", "IH", "N"], 1),
    "again": (["AH", "G", "EH", "N"], 1),
    "against": (["AH", "G", "EH", "N", "S", "T"], 1),
    "city": (["S", "IH", "T", "IY"], 1),
    "science": (["S", "AY", "AH", "N", "S"], 1),
    "quiet": (["K", "W", "AY", "AH", "T"], 1),
    "choir": (["K", "W", "AY", "R"], 1),
    "island": (["AY", "L", "AH", "N", "D"], 1),
    "listen": (["L", "IH", "S", "AH", "N"], 1),
    "often": (["AO", "F", "AH", "N"], 1),
    "answer": (["AE", "N", "S", "ER"], 1),
    "sword": (["S", "AO", "R", "D"], 1),
    "debt": (["D", "EH", "T"], 1), "doubt": (["D", "AW", "T"], 1),
    "subtle": (["S", "AH", "T", "AH", "L"], 1),
    "age": (["EY", "JH"], 1), "engage": (["IH", "N", "G", "EY", "JH"], 1),
    "own": (["OW", "N"], 1), "shown": (["SH", "OW", "N"], 1),
    "known": (["N", "OW", "N"], 1), "grown": (["G", "R", "OW", "N"], 1),
    "blown": (["B", "L", "OW", "N"], 1), "flown": (["F", "L", "OW", "N"], 1),
    "thrown": (["TH", "R", "OW", "N"], 1),
    "our": (["AA", "R"], 0), "hour": (["AW", "ER"], 1),
    "these": (["DH", "IY", "Z"], 0), "those": (["DH", "OW", "Z"], 0),
    "whose": (["HH", "UW", "Z"], 0), "owned": (["OW", "N", "D"], 1), "from": (["F", "R", "AH", "M"], 0),
    "as": (["AE", "Z"], 0), "or": (["AO", "R"], 0),
    "his": (["HH", "IH", "Z"], 0), "even": (["IY", "V", "AH", "N"], 1),
    "evil": (["IY", "V", "AH", "L"], 1), 
    "hours": (["AW", "ER", "Z"], 1),
}

# Monosyllabic function words carry no primary stress in a line.
_EN_FUNCTION = {"it", "in", "on", "at", "by", "for", "from", "as",
                "if", "or", "but", "can", "will", "may", "might",
                "must", "shall", "had", "am", "be", "been", "my",
                "your", "her", "its", "me", "him", "us", "an", "the",
                "a", "of", "to", "and", "is", "are", "was", "were",
                "you", "we", "she", "he", "they", "than", "with",
                "have", "has", "do", "does", "could", "would",
                "should", "who", "though", "through", "some", "our"}

# Words whose "oo" is UH, not UW (the book/look class).
_EN_OO_SHORT = {"book", "look", "cook", "took", "shook", "foot", "good",
                "wood", "stood", "wool", "hood", "brook", "crook",
                "notebook", "cookbook", "textbook", "footstep",
                "childhood", "neighborhood", "understood"}
# Words whose "ea" is EH, not IY, beyond the exceptions above.
_EN_EA_SHORT = {"instead", "spread", "thread", "breath", "death",
                "health", "wealth", "meant", "sweat", "threat",
                "pleasure", "measure", "treasure", "feather",
                "heaven", "jealous", "weapon", "deaf", "dread",
                "tread", "sweater", "leather", "weather", "steady",
                "ready", "heavy", "head", "bread", "dead"}
# Unstressed prefixes: stress falls on the following syllable and the
# prefix vowel reduces.
_EN_PREFIXES = ("around", "above", "alone", "asleep", "awake", "alive",
                "ago", "arrive", "arena", "apart", "aside", "abroad",
                "because", "become", "before", "begin", "between",
                "behind", "below", "beside", "beyond", "believe",
                "belong", "besides", "complete", "compare", "compose",
                "contain", "collect", "correct", "connect", "confess",
                "confirm", "conclude", "consider", "continue",
                "computer", "condition", "control", "concert",
                "remember", "together", "another", "horizon",
                "tomato", "potato", "banana", "canoe", "police",
                "machine", "guitar", "hotel", "upon", "until",
                "unless", "support", "supply", "surprise", "success",
                "suggest", "suppose", "surround", "survive")

_VOWEL_LETTERS = set("aeiou")
_VOICELESS = {"P", "K", "F", "TH", "S", "SH", "CH", "T"}


def _en_stem_for_suffix(word: str, suffix_len: int) -> str:
    """Stem spelling for -ed/-ing: undouble, restore silent e."""
    stem = word[:-suffix_len]
    if len(stem) >= 2 and stem[-1] == stem[-2] and stem[-1] not in "aeiou":
        return stem[:-1]  # stopped -> stop, hopping -> hop
    # VCe with the e dropped by the suffix: faced -> face, making -> make
    if re.search(r"[aeiou][^aeiouwxy]$", stem) and \
            not re.search(r"[aeiou]{2}[^aeiou]$", stem):
        return stem + "e"
    return stem


def _en_word_phonemes(word: str) -> List[str]:
    """Letter-to-sound rules for one lowercase word (V31 rule set)."""
    if word in _EN_EXCEPTIONS:
        return list(_EN_EXCEPTIONS[word][0])
    if word in _EN_SYLLABLE_EXCEPTIONS:
        return [p for group in _EN_SYLLABLE_EXCEPTIONS[word]
                for syl in group for p in syl[1]]

    # ---- suffixes with allomorphs, resolved before the core scan
    suffix: List[str] = []
    stem = word
    if word.endswith("ing") and len(word) > 4 and word not in (
            "king", "ring", "sing", "string", "spring", "thing",
            "during", "morning", "evening", "ceiling"):
        stem = _en_stem_for_suffix(word, 3)
        suffix = ["IH", "NG"]
    elif word.endswith("ied") and len(word) > 3:
        return _en_word_phonemes(word[:-3] + "y") + ["D"]
    elif word.endswith("ed") and len(word) > 3 and word not in (
            "red", "bed", "shed", "hundred", "naked", "wicked"):
        stem = _en_stem_for_suffix(word, 2)
        base = _en_word_phonemes(stem)
        if base and base[-1] in ("T", "D"):
            return base + ["IH", "D"]
        if base and base[-1] in _VOICELESS:
            return base + ["T"]
        return base + ["D"]
    elif word.endswith("ies") and len(word) > 3:
        stem = word[:-3] + "y"
        suffix = ["Z"]
    elif word.endswith(("sses", "xes", "zes", "ches", "shes")):
        stem = word[:-2]
        suffix = ["IH", "Z"]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")) \
            and len(word) > 2 and word not in ("yes", "gas", "bus"):
        stem = word[:-1]
        base = _en_word_phonemes(stem)
        if base and base[-1] in _VOICELESS:
            return base + ["S"]
        return base + ["Z"]
    elif word.endswith("ly") and len(word) > 3 and word not in (
            "fly", "ply", "apply", "reply", "supply", "imply", "july",
            "family", "belly", "jelly", "silly", "fully"):
        stem = word[:-2]
        if stem.endswith("i"):
            stem = stem[:-1] + "y"
        suffix = ["L", "IY"]
    if suffix:
        return _en_word_phonemes(stem) + suffix
    return _en_core_phonemes(word)


def _en_core_phonemes(word: str) -> List[str]:
    """Core scan: ordered grapheme rules with vowel context."""
    w = word
    n = len(w)
    out: List[str] = []
    i = 0

    def at(k: int) -> str:
        return w[k] if 0 <= k < n else ""

    def rest(k: int) -> str:
        return w[k:]

    # Silent final e lengthens the vowel before one consonant (make,
    # rice, large) and softens a preceding c/g. It is consumed here
    # and the lengthening applied when that vowel is scanned.
    silent_e_at = -1
    if n > 2 and w.endswith("e") and w[-2] not in "aeiou" and \
            not w.endswith(("ee", "ye", "oe", "ue", "ie")):
        silent_e_at = n - 1
    long_vowel_at = -1
    if silent_e_at > 0:
        # the vowel two letters back, if a single vowel letter
        j = silent_e_at - 2
        if j >= 0 and w[j] in "aeiou" and (j == 0 or w[j - 1] not in "aeiou"):
            long_vowel_at = j

    while i < n:
        if i == silent_e_at:
            i += 1
            continue
        c = w[i]
        r = rest(i)

        # ---- multi-letter consonant graphemes
        if r.startswith("tch"):
            out.append("CH"); i += 3; continue
        if r.startswith("dge"):
            out.append("JH"); i += 3; continue
        if r.startswith("sch"):
            out.extend(["S", "K"]); i += 3; continue
        if r.startswith("tion"):
            out.extend(["SH", "AH", "N"]); i += 4; continue
        if r.startswith("sion"):
            prev = out[-1] if out else ""
            out.extend(["ZH" if prev in ("N", "R") else "SH", "AH", "N"])
            i += 4; continue
        if r.startswith("cian"):
            out.extend(["SH", "AH", "N"]); i += 4; continue
        if r.startswith("tience"):
            out.extend(["SH", "AH", "N", "S"]); i += 6; continue
        if r.startswith("tient"):
            out.extend(["SH", "AH", "N", "T"]); i += 5; continue
        if r.startswith("ture"):
            out.extend(["CH", "ER"]); i += 4; continue
        if r.startswith("sure") and i > 0:
            out.extend(["ZH", "ER"]); i += 4; continue
        if r.startswith("ience"):
            out.extend(["IY", "AH", "N", "S"]); i += 5; continue
        if r.startswith("ient"):
            out.extend(["IY", "AH", "N", "T"]); i += 4; continue
        if r.startswith("ious"):
            out.extend(["IY", "AH", "S"]); i += 4; continue
        if r.startswith("eous"):
            out.extend(["IY", "AH", "S"]); i += 4; continue
        if r.startswith("ough"):
            out.append("AO"); i += 4; continue
        if r.startswith("augh"):
            out.append("AO"); i += 4; continue
        if r.startswith("eigh"):
            out.append("EY"); i += 4; continue
        if r.startswith("igh"):
            out.append("AY"); i += 3; continue
        if r.startswith("sh"):
            out.append("SH"); i += 2; continue
        if r.startswith("ch"):
            # ch is K in the Greek class (chorus, echo, school handled
            # above), SH in the French class, CH elsewhere.
            if w in ("chorus", "echo", "chemistry", "chemical",
                     "character", "chaos", "anchor", "stomach",
                     "mechanic", "technical", "orchestra"):
                out.append("K")
            elif w in ("machine", "chef", "champagne", "chicago",
                       "mustache", "parachute"):
                out.append("SH")
            else:
                out.append("CH")
            i += 2; continue
        if r.startswith("th"):
            # Voiced between vowels and before final e (other,
            # breathe, smooth); voiceless elsewhere (think, bath).
            prev_c = w[i - 1] if i > 0 else ""
            next_c = at(i + 2)
            if i + 2 == silent_e_at:
                out.append("DH")  # breathe, bathe, soothe
            elif i > 0 and prev_c in "aeiour" and next_c in "aeiou" \
                    and w not in ("author", "method", "anthem",
                                  "athlete", "cathedral", "mathematics",
                                  "sympathy", "empathy", "apathy",
                                  "therapy", "theory", "thermal",
                                  "thesis", "ethics", "ethnic"):
                out.append("DH")  # other, mother, farther, together
            elif r == "th" and w == "smooth":
                out.append("DH")
            else:
                out.append("TH")
            i += 2; continue
        if r.startswith("ph"):
            out.append("F"); i += 2; continue
        if r.startswith("wh"):
            out.append("W"); i += 2; continue
        if r.startswith("wr") and i == 0:
            out.append("R"); i += 2; continue
        if r.startswith("kn") and i == 0:
            out.append("N"); i += 2; continue
        if r.startswith("gn") and (i == 0 or i + 2 == n):
            out.append("N"); i += 2; continue
        if r.startswith("ps") and i == 0:
            out.append("S"); i += 2; continue
        if r.startswith("ck"):
            out.append("K"); i += 2; continue
        if r.startswith("ng"):
            if rest(i).startswith("ngle"):
                out.extend(["NG", "G", "AH", "L"]); i += 5; continue
            nxt_ng = at(i + 2)
            if nxt_ng in "eiy" and not r.startswith("nging"):
                if w in ("anger", "finger", "hunger", "longer",
                         "younger", "stronger", "linger"):
                    out.extend(["NG", "G"]); i += 2; continue
                # engine, engineer, angel, danger, range, change
                out.extend(["N", "JH"]); i += 2; continue
            out.append("NG"); i += 2; continue
        if r.startswith("nk"):
            out.extend(["NG", "K"]); i += 2; continue
        if r.startswith("qu"):
            out.extend(["K", "W"]); i += 2; continue
        if r.startswith("gu") and at(i + 2) in "aeiou":
            out.append("G"); i += 2; continue
        if r.startswith("sc") and at(i + 2) in "eiy":
            out.append("S"); i += 2; continue
        if r.startswith("mb") and i + 2 == n:
            out.append("M"); i += 2; continue
        if r.startswith("mn") and i + 2 == n:
            out.append("M"); i += 2; continue

        # ---- doubled consonants collapse (tell, packed via ck, glass)
        if c not in "aeiou" and at(i + 1) == c and c not in "aeiouy":
            if c == "c" and at(i + 2) in "eiy":
                out.extend(["K", "S"]); i += 2; continue
            # fall through to single-letter handling, skip the twin
            single = _en_single_consonant(w, i, silent_e_at)
            out.extend(single); i += 2; continue

        # ---- vowels
        if c in "aeiou":
            phones, consumed = _en_vowel(w, i, long_vowel_at, silent_e_at)
            out.extend(phones); i += consumed; continue
        if c == "y":
            phones, consumed = _en_y(w, i)
            out.extend(phones); i += consumed; continue

        # ---- single consonants
        out.extend(_en_single_consonant(w, i, silent_e_at))
        i += 1
    return out


def _en_single_consonant(w: str, i: int, silent_e_at: int) -> List[str]:
    c = w[i]
    nxt = w[i + 1] if i + 1 < len(w) else ""
    # soft c/g before e/i/y, including before a silent final e
    # (rice, juice, large, page, city, pencil).
    soft_next = (bool(nxt) and nxt in "eiy") or (i + 1 == silent_e_at)
    if c == "c":
        return ["S"] if soft_next else ["K"]
    if c == "g":
        if soft_next and w not in ("get", "give", "girl", "gift",
                                   "begin", "together", "target",
                                   "forget", "finger", "hunger",
                                   "anger", "tiger", "eager"):
            return ["JH"]
        return ["G"]
    if c == "x":
        # GZ between vowels (exam, exact), KS elsewhere.
        prev = w[i - 1] if i > 0 else ""
        if prev and prev in "aeiou" and nxt and nxt in "aeiou":
            return ["G", "Z"]
        return ["K", "S"]
    if c == "s":
        prev = w[i - 1] if i > 0 else ""
        if prev and prev in "aeiou" and nxt and nxt in "aeiouy" and w not in (
                "music", "basic", "basis", "crisis", "analysis",
                "emphasis", "oasis", "census", "also", "person"):
            return ["Z"]  # easy, reason, season, poison, design
        if nxt == "e" and i + 2 >= len(w) and prev and prev in "aeiou" and w not in (
                "house", "mouse", "course", "horse", "else", "false",
                "sense", "dense", "tense", "pulse", "response",
                "expense", "intense", "immense", "defense", "offense",
                "license", "practice", "promise", "premise", "purpose",
                "purchase", "surface", "increase", "decrease",
                "release", "base", "case", "face", "place", "race",
                "space", "trace", "grace", "pace", "chase", "please"):
            return ["Z"]  # cheese, noise, raise, choose, lose, wise
        if w == "please":
            return ["Z"]
        return ["S"]
    if c == "l":
        # Silent l classes: walk/talk (alk), calm/palm (alm),
        # half/calf (alf), folk/yolk (olk).
        prev = w[i - 1] if i > 0 else ""
        rest = w[i + 2:]
        if prev == "a" and nxt == "k" and rest in (
                "", "ed", "er", "ers", "ing", "s", "y"):
            return []
        if prev == "a" and nxt == "m" and rest in ("", "ed", "ing", "s"):
            return []
        if prev == "a" and nxt == "f" and rest in ("", "s", "way"):
            return []
        if prev == "o" and nxt == "k" and rest in ("", "s"):
            return []
        return ["L"]
    return {"b": ["B"], "d": ["D"], "f": ["F"], "h": ["HH"],
            "j": ["JH"], "k": ["K"], "l": ["L"], "m": ["M"],
            "n": ["N"], "p": ["P"], "q": ["K"], "r": ["R"],
            "t": ["T"], "v": ["V"], "w": ["W"],
            "z": ["Z"]}.get(c, [])


def _en_y(w: str, i: int):
    """y as consonant, final vowel, or medial vowel."""
    n = len(w)
    if i == 0 or (i > 0 and w[i - 1] in "aeiou" and i + 1 < n
                  and w[i + 1] in "aeiou"):
        return ["Y"], 1
    if i == n - 1:
        # Polysyllabic final y is IY (easy, victory); monosyllabic
        # final y is AY (fly, sky). The -ply/-apply class is AY.
        vowels_before = sum(1 for ch in w[:i] if ch in "aeiou")
        if vowels_before == 0 or w.endswith(("ply", "fy", "dy")) and \
                w in ("apply", "reply", "supply", "imply", "deny",
                      "rely", "july"):
            return ["AY"], 1
        return ["IY"], 1
    if w[i + 1] == "e" and i + 2 == n:
        return ["AY"], 2  # bye, dye, rye (eye is an exception)
    # medial y: AY in type/cycle (y + consonant + e, or by-), else IH
    if re.match(r"y[^aeiou]e$", w[i:]):
        return ["AY"], 1
    return ["IH"], 1


def _en_vowel(w: str, i: int, long_vowel_at: int, silent_e_at: int):
    """One vowel grapheme at position i. Returns (phonemes, consumed)."""
    n = len(w)
    c = w[i]
    r = w[i:]
    nxt = w[i + 1] if i + 1 < n else ""
    prev = w[i - 1] if i > 0 else ""

    # ---- r-controlled vowels (before digraph handling)
    if nxt == "r" and not r.startswith(("rry", "rre")):
        after_r = w[i + 2] if i + 2 < n else ""
        if c == "a":
            if r.startswith("arr"):
                return ["AE", "R"], 3  # carry, marry, barrier
            if after_r == "e" or r.startswith(("ary", "are")):
                # care, share, rare, library (ary handled by stress)
                if r.startswith("ary"):
                    return ["EH", "R"], 2
                return ["EH", "R"], 2
            if i == 0 and n > 3:
                return ["AH", "R"], 2  # arrive, arena (unstressed)
            return ["AA", "R"], 2  # dark, park, star, garbage
        if c == "e":
            if r.startswith("ere"):
                return ["EH", "R"], 2  # there class; here is EH R too
            if r.startswith("ear"):
                if w in ("bear", "wear", "tear", "pear", "swear"):
                    return ["EH", "R"], 3
                if w in ("earth", "learn", "heard", "search", "early",
                         "earn", "pearl"):
                    return ["ER"], 3
                return ["IH", "R"], 3  # hear, near, dear, engineer
            if r.startswith("eer"):
                return ["IH", "R"], 3
            return ["ER"], 2  # her, teacher, silver, dinner
        if c == "i":
            if r.startswith("ire"):
                return ["AY", "R"], 2  # fire, wire, entire
            return ["ER"], 2  # bird, birch, first, circle
        if c == "o":
            if prev == "w":
                return ["ER"], 2  # word, work, world, worse, worth
            if r.startswith(("ore", "oar", "oor", "our")):
                return ["AO", "R"], 3 if r.startswith(("oar", "oor", "our")) else 2
            if after_r == "y" and any(ch in "aeiou" for ch in w[:i]):
                return ["AH", "R"], 2  # memory, victory, history
            if i + 2 >= n and any(ch in "aeiou" for ch in w[:i]):
                return ["ER"], 2  # doctor, actor, harbor (unstressed)
            return ["AO", "R"], 2  # for, morning, before, born, corn
        if c == "u":
            if r.startswith("ure"):
                return ["UH", "R"], 2  # pure, cure (sure is exception)
            return ["ER"], 2  # turn, burn, journey via our, purple

    # ---- vowel digraphs
    if r.startswith("eer"):
        return ["IH", "R"], 3  # engineer, deer, cheer
    if r.startswith("ear"):
        if w in ("bear", "wear", "tear", "pear", "swear"):
            return ["EH", "R"], 3
        if w in ("earth", "learn", "heard", "search", "early",
                 "earn", "pearl", "heart"):
            return ["ER"], 3
        return ["IH", "R"], 3  # hear, near, dear, clear
    if c == "a" and r == "age" and len(w) > 5 and \
            not w.endswith("rage"):
        return ["IH", "JH"], 3  # garbage, village, message, language
    if r.startswith("ai"):
        if r.startswith("air"):
            return ["EH", "R"], 3
        if r.startswith("ain") and i + 3 >= n:
            return ["AH", "N"], 3  # mountain, captain, certain
        return ["EY"], 2
    if r.startswith("ay"):
        return ["EY"], 2
    if r.startswith("au") or r.startswith("aw"):
        return ["AO"], 2
    if r.startswith("ea"):
        if r.startswith("ear"):
            pass  # handled in r-controlled above via e+ar? no: ea+r
        if w in _EN_EA_SHORT:
            return ["EH"], 2
        return ["IY"], 2  # easy, sheet, team, read
    if r.startswith("ee"):
        return ["IY"], 2
    if r.startswith("ei"):
        if w in ("ceiling", "seize", "either", "neither", "leisure"):
            return ["IY"], 2
        return ["EY"], 2  # vein, eight via eigh, weight exception
    if r.startswith("ey"):
        if i + 2 >= n:
            return ["IY"], 2  # money, journey, valley, key
        return ["EY"], 2
    if r.startswith("ew"):
        return (["UW"] if prev in "rlj" else ["Y", "UW"]), 2
    if r.startswith("ie"):
        if i + 2 >= n:
            return ["AY"], 2  # pie, lie, tie
        return ["IY"], 2  # field, piece, brief, believe
    if r.startswith("oa"):
        return ["OW"], 2  # boat, road, coat
    if r.startswith("oe"):
        return ["OW"], 2  # canoe, toe, goes
    if r.startswith("oi") or r.startswith("oy"):
        return ["OY"], 2
    if r.startswith("oo"):
        if w in _EN_OO_SHORT or any(w.startswith(s) for s in
                                    ("book", "look", "cook", "foot",
                                     "good", "wood")):
            return ["UH"], 2
        return ["UW"], 2  # smooth, moon, school, glue class below
    if r.startswith("ou"):
        if w.startswith("journ"):
            return ["ER"], 3  # journey, journal
        if r.startswith("our"):
            return ["AO", "R"], 3  # four, course, source, journey ER
        if w in ("soul", "shoulder", "poultry", "mould", "boulder"):
            return ["OW"], 2
        if w in ("touch", "young", "country", "double", "trouble",
                 "couple", "cousin", "enough", "tough", "rough"):
            return ["AH"], 2
        if w in ("you", "group", "soup", "route", "wound"):
            return ["UW"], 2
        return ["AW"], 2  # round, house, mountain, count, around
    if r.startswith("ow"):
        # AW in the town/down/power class; OW final and elsewhere
        # (show, slow, window, yellow, follow, own class exceptions).
        if r.startswith("own") and w not in (
                "own", "shown", "known", "grown", "blown", "flown",
                "thrown", "owned", "ownership"):
            return ["AW"], 2  # town, down, brown, crown, downtown
        if w in ("owl", "howl", "growl", "prowl", "scowl", "fowl",
                               "power", "flower", "tower", "shower",
                               "cower", "towel", "vowel", "bowel"):
            return ["AW"], 2
        return ["OW"], 2  # show, slow, window, yellow, bowls
    if r.startswith("ue"):
        if prev in "rlj" or w in ("glue", "blue", "true", "clue",
                                  "flue", "sue"):
            return ["UW"], 2
        return ["Y", "UW"], 2  # value, argue, continue
    if r.startswith("ui"):
        if w in ("build", "built", "guilt", "guitar"):
            return ["IH"], 2
        return ["UW"], 2  # juice, fruit, suit
    if r.startswith("ua"):
        return ["AH"], 2  # guard via gu, language second syllable
    if r.startswith("eo"):
        return ["IY", "AH"], 2
    if r.startswith("ia"):
        return ["IY", "AH"], 2  # piano, media, diamond AY AH approx
    if r.startswith("io"):
        if r.startswith("ion"):
            return ["AY", "AH", "N"], 3  # lion; tion handled earlier
        return ["IY", "OW"], 2  # radio, studio
    if r.startswith("iu"):
        return ["IY", "AH"], 2

    # ---- single vowels
    # Silent-e lengthening (make, rice, note, cute, scene).
    if i == long_vowel_at:
        if c == "a":
            return ["EY"], 1
        if c == "e":
            return ["IY"], 1
        if c == "i":
            return ["AY"], 1
        if c == "o":
            if nxt == "v" and w.endswith("ove") and w not in (
                    "move", "prove", "approve", "improve", "remove"):
                return ["AH"], 1  # above, glove, shove, dove, love
            return ["OW"], 1
        if c == "u":
            return (["UW"] if prev in "rlj" else ["Y", "UW"]), 1

    # Unstressed prefix vowels reduce before any lengthening rule:
    # initial a- (around, above, canoe, asleep) and be-/de-/re-
    # (beside, before, because, decide, remember, return).
    if c == "a" and i <= 1 and n > 2 and w.startswith(_EN_PREFIXES) \
            and all(ch not in "aeiou" for ch in w[:i]):
        return ["AH"], 1  # around, above, canoe, banana class
    if c == "e" and i == 1 and n > 3 and (
            w.startswith(_EN_PREFIXES)
            or (w.startswith(("be", "de", "re")) and len(w) > 4
                and w[3] in "aeiou")):
        return ["IH"], 1

    # Open syllable: single vowel + single consonant + vowel lengthens
    # (paper, tiger, open, frozen, music, even, final, silent), with
    # the common short classes held back (river, lemon, model, body,
    # study, cover, never, seven, level, travel, camel, salad...).
    if i + 2 < n and nxt not in "aeiou" and w[i + 2] in "aeiou" and \
            not (nxt == "v" and c == "o") and \
            w not in ("river", "silver", "never", "ever", "seven",
                      "level", "lemon", "melon", "model", "body",
                      "copy", "study", "cover", "other", "mother",
                      "brother", "money", "honey", "travel", "camel",
                      "salad", "planet", "rapid", "solid", "valid",
                      "limit", "visit", "habit", "credit", "edit",
                      "engine", "imagine", "examine", "determine",
                      "medicine", "opposite", "chocolate", "separate",
                      "moderate", "delicate", "candidate", "private",
                      "climate", "pirate", "senate", "palace", "surface",
                      "purchase", "cabbage", "village", "message",
                      "language", "manage", "damage", "average",
                      "courage", "garbage", "package", "storage",
                      "vintage", "sausage", "baggage", "cottage"):
        # Only lengthen when this syllable can carry stress: first
        # vowel of the word, or after an unstressed prefix.
        first_vowel = all(ch not in "aeiou" for ch in w[:i])
        if first_vowel and c != "e":
            # e is excluded: enemy, energy, elephant, eleven read EH
            # or IH here, and even/evil are exceptions.
            return {"a": ["EY"], "i": ["AY"],
                    "o": ["OW"], "u": (["UW"] if prev in "rlj"
                                       else ["Y", "UW"])}[c], 1

    # Unstressed reduction: a/o/u in non-initial syllables and final
    # position reduce to AH; e/i reduce to IH. Initial a- in the
    # prefix class reduces (around, above, canoe, asleep).
    if c == "a":
        if i == 0 and n > 2 and w.startswith(_EN_PREFIXES):
            return ["AH"], 1
        if i == n - 1:
            return ["AH"], 1  # sofa, comma, banana final
        if prev == "w":
            if nxt == "l":
                return ["AO"], 1  # wall, walk, walnut
            if nxt == "n" or w[i + 1:i + 3] in ("tch", "sh", "sp",
                                                "ff", "dd", "ll"):
                return ["AA"], 1  # want, watch, wash, wasp, wallet
            if w.startswith("water"):
                return ["AO"], 1
            return ["AE"], 1  # wag, wax, wagon
        if nxt == "l" and (i + 2 >= n or w[i + 2] not in "aeiou"):
            return ["AO"], 1  # all, ball, walk, talk, salt
        if any(ch in "aeiou" for ch in w[:i]):
            # non-initial a: AH in unstressed syllables (lemons class
            # is o; banana second a, animal, capital, general)
            if re.search(r"(al|an|ar|age|ate|ace)$", w) or \
                    w.endswith(("ical", "inal", "onal", "eral")):
                return ["AH"], 1
            return ["AE"], 1
        return ["AE"], 1
    if c == "e":
        if i == n - 1:
            if not any(ch in "aeiou" for ch in w[:i]):
                return ["IY"], 1  # she, he, we, me, be
            return [], 1  # final e silent
        if r.startswith("eful"):
            return [], 1  # careful, useful, hopeful, grateful
        if i >= 3 and prev in "tmfs" and nxt not in "aeiou" and \
                any(ch in "aoiu" for ch in w[:i - 1]):
            return [], 1  # compound-boundary e: notebook, something,
            # homework, baseball, lifetime, sometimes
        if i == 1 and n > 4 and w.startswith(("be", "de", "re")) \
                and w[3] in "aeiou":
            return ["IH"], 1  # decide, remember, return (not depth)
        if any(ch in "aeiou" for ch in w[:i]):
            return ["IH"], 1  # chicken, enemy second, pencils class
        return ["EH"], 1
    if c == "i":
        if i == n - 1:
            return ["IY"], 1  # taxi, mini
        if r.startswith("ign"):
            return ["AY"], 1  # sign, design (gn handled at g)
        if r.startswith(("ild", "ind")) and not r.startswith("indow"):
            return ["AY"], 1  # wild, child, find, kind
        return ["IH"], 1
    if c == "o":
        if any(ch in "aeiou" for ch in w[:i]):
            return ["AH"], 1  # lemons, victory, memory, harmony
        if nxt in "g" or r.startswith(("ong", "off", "oft", "oss",
                                       "ost", "offee", "office")):
            return ["AO"], 1  # dog, hog, long, song, soft, cost
        if w.startswith(("com", "con", "col", "cor")) and n > 4:
            return ["AH"], 1  # complete, contain, collect, correct
        return ["AA"], 1  # box, hot, top, stop, clock
    if c == "u":
        if w.startswith(("sup", "sur", "suc", "sug", "un")) and i == 1 \
                or w.startswith("un") and i == 0:
            return ["AH"], 1
        return ["AH"], 1  # bus, cup, sun, punch, truck, under
    return [], 1


def _en_syllabify(word: str, phonemes: List[str]) -> List[Dict]:
    """Split phonemes into syllables around vowel nuclei (max-onset lite)."""
    vowel_idx = [i for i, p in enumerate(phonemes) if p in ARPABET_VOWELS]
    if not vowel_idx:
        return [{"graphemes": word, "phonemes": phonemes, "stress": 1}]
    syllables = []
    boundaries = [0]
    for v in range(1, len(vowel_idx)):
        gap = vowel_idx[v] - vowel_idx[v - 1] - 1
        cut = vowel_idx[v - 1] + 1 + max(0, gap - 1)
        boundaries.append(cut)
    boundaries.append(len(phonemes))
    for s in range(len(boundaries) - 1):
        part = phonemes[boundaries[s]:boundaries[s + 1]]
        syllables.append({"graphemes": word, "phonemes": part, "stress": 0})
    # Stress: suffix classes first, then unstressed prefixes, then the
    # default first-syllable primary. Function-word exceptions carry
    # their own stress and never reach here.
    n_syl = len(syllables)
    if n_syl == 1:
        syllables[0]["stress"] = 1
        return syllables
    if word.endswith(("tion", "sion", "cian", "ic", "ical", "ity",
                      "ian", "ial")):
        primary = n_syl - 2
    elif word.endswith(("eer", "ee", "ese", "ette", "oon", "ade",
                        "aire", "ique")):
        primary = n_syl - 1
    elif word.startswith(_EN_PREFIXES):
        primary = 1  # around, above, canoe, beside, computer class
    elif len(word) > 5 and word.startswith(
            ("be", "de", "re", "pre", "pro", "con", "com", "per",
             "for")):
        primary = 1
    else:
        primary = 0
    primary = max(0, min(primary, n_syl - 1))
    syllables[primary]["stress"] = 1
    if primary >= 2:
        syllables[0]["stress"] = 2
    return syllables


def _en_word_syllables(word: str) -> List[Dict]:
    if word in _EN_SYLLABLE_EXCEPTIONS:
        out = []
        for group in _EN_SYLLABLE_EXCEPTIONS[word]:
            for graphemes, phones, stress in group:
                out.append({"graphemes": word, "phonemes": list(phones),
                            "stress": stress})
        return out
    if word in _EN_EXCEPTIONS:
        phones, stress = _EN_EXCEPTIONS[word]
        syllables = _en_syllabify(word, list(phones))
        for s in syllables:
            s["stress"] = 0
        if syllables:
            syllables[0]["stress"] = stress
        return syllables
    syllables = _en_syllabify(word, _en_word_phonemes(word))
    if word in _EN_FUNCTION:
        for s in syllables:
            s["stress"] = 0
    return syllables



class EnglishG2P(Phonemizer):
    @property
    def language(self) -> str:
        return "en"

    @property
    def language_name(self) -> str:
        return "English (rule-based reference)"

    def phonemize(self, text: str) -> List[Dict]:
        out = []
        for word_index, word in enumerate(
                re.findall(r"[a-zA-Z']+", text.lower())):
            for syl in _en_word_syllables(word.replace("'", "")):
                syl["word"] = word
                syl["word_index"] = word_index
                out.append(syl)
        return out


# ---------------------------------------------------------------- Spanish
# V32 fixes, measured against the learned renderer: n-tilde was
# dropped entirely (nina for the word with the palatal nasal), the
# syllable cut split the ch/ll/rr digraphs (moc-hi-la), gu ate its
# glide before a/o (guarda read without the w), and articles and
# prepositions carried primary stress. Each is pinned in
# tests/test_vocals.py.
_ES_SINGLE = {
    "a": ["A"], "b": ["B"], "c": ["K"], "d": ["D"], "e": ["E"], "f": ["F"],
    "g": ["G"], "h": [], "i": ["I"], "j": ["X"], "k": ["K"], "l": ["L"],
    "m": ["M"], "n": ["N"], "ñ": ["NY"], "o": ["O"], "p": ["P"],
    "q": ["K"], "r": ["R"],
    "s": ["S"], "t": ["T"], "u": ["U"], "ü": ["W"], "v": ["B"],
    "w": ["W"], "x": ["K", "S"],
    "y": ["Y"], "z": ["S"],
}
_ES_DIGRAPHS = [("ch", ["CH"]), ("ll", ["Y"]), ("rr", ["RR"]), ("qu", ["K"])]
_ES_VOWELS = set("aeiou")
_ES_DIPHTHONGS = {"ia", "ie", "io", "iu", "ua", "ue", "ui", "uo", "ai", "au",
                  "ei", "eu", "oi", "ou"}
# Keep the diaeresis: it marks a pronounced glide (gue with u-umlaut
# is G W E, plain gue is G E), so it must survive accent stripping.
_ACCENT_STRIP = str.maketrans("áéíóú", "aeiou")
# Articles, prepositions, and clitics carry no primary stress.
_ES_UNSTRESSED = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "en",
    "que", "y", "a", "con", "por", "para", "su", "mi", "tu", "al",
    "del", "lo", "le", "les", "me", "te", "se", "nos", "o", "e", "u",
}
# Two-consonant onsets that stay together at a syllable boundary.
_ES_ONSET_CLUSTERS = {
    "pr", "pl", "br", "bl", "tr", "dr", "cr", "cl", "gr", "gl",
    "fr", "fl",
}


def _es_consonant_units(text: str) -> List[Tuple[int, int]]:
    """Split a consonant span into units; digraphs are one unit."""
    units = []
    i = 0
    while i < len(text):
        pair = text[i:i + 2]
        if pair in ("ch", "ll", "rr", "qu", "gu"):
            units.append((i, i + 2))
            i += 2
        else:
            units.append((i, i + 1))
            i += 1
    return units


def _es_syllabify(word: str) -> List[Dict]:
    plain = word.translate(_ACCENT_STRIP)
    # find vowel nuclei, keeping diphthongs together
    nuclei = []
    i = 0
    chars = list(plain)
    while i < len(chars):
        if chars[i] in _ES_VOWELS:
            pair = "".join(chars[i:i + 2])
            # accented i/u breaks the diphthong (hacia vs hacía)
            if pair in _ES_DIPHTHONGS and not (i < len(word) and word[i] in "íú"
                                               or i + 1 < len(word) and word[i + 1] in "íú"):
                nuclei.append((i, i + 2))
                i += 2
            else:
                nuclei.append((i, i + 1))
                i += 1
        else:
            i += 1
    syllables = []
    prev_end = 0
    for n_i, (ns, ne) in enumerate(nuclei):
        next_ns = nuclei[n_i + 1][0] if n_i + 1 < len(nuclei) else len(chars)
        if n_i + 1 < len(nuclei):
            # Consonant units between nuclei (digraphs count once):
            # the last unit starts the next syllable, plus the unit
            # before it when the two form a valid onset cluster.
            span = plain[ne:next_ns]
            units = _es_consonant_units(span)
            if not units:
                cut = ne
            elif len(units) >= 2 and span[units[-2][0]:units[-1][1]] \
                    in _ES_ONSET_CLUSTERS:
                cut = ne + units[-2][0]
            else:
                cut = ne + units[-1][0]
        else:
            cut = len(chars)
        syllables.append({"start": prev_end, "end": cut})
        prev_end = cut
    if prev_end < len(chars) and syllables:
        syllables[-1]["end"] = len(chars)
    # phonemes per syllable, keeping the plain-text span for stress lookup
    result = []
    for syl in syllables:
        chunk = plain[syl["start"]:syl["end"]]
        phones: List[str] = []
        j = 0
        while j < len(chunk):
            # gu: the u is silent before e/i (guerra) and a glide
            # before a/o (guarda); u-umlaut is always the glide and
            # is handled as a single letter below.
            if chunk.startswith("gu", j):
                nxt = chunk[j + 2] if j + 2 < len(chunk) else ""
                phones.append("G")
                if nxt in "ao":
                    phones.append("W")
                j += 2
                continue
            matched = False
            for grapheme, ph in _ES_DIGRAPHS:
                if chunk.startswith(grapheme, j):
                    phones.extend(ph)
                    j += len(grapheme)
                    matched = True
                    break
            if matched:
                continue
            ch = chunk[j]
            nxt = chunk[j + 1] if j + 1 < len(chunk) else ""
            if ch == "c" and nxt in "ei":
                phones.append("S")
            elif ch == "g" and nxt in "ei":
                phones.append("X")
            else:
                phones.extend(_ES_SINGLE.get(ch, []))
            j += 1
        result.append({"graphemes": chunk, "phonemes": phones, "stress": 0,
                       "_span": (syl["start"], syl["end"])})
    # stress: function words carry none; else explicit accent, else
    # penultimate if ends in vowel/n/s, else final
    if plain in _ES_UNSTRESSED:
        for syl in result:
            del syl["_span"]
        return result
    stressed = None
    for k, ch in enumerate(word):
        if ch in "áéíóú":
            stressed = k
            break
    if stressed is not None:
        for syl in result:
            s, e = syl["_span"]
            if s <= stressed < e:
                syl["stress"] = 1
    else:
        idx = -2 if plain[-1] in "aeiouns" else -1
        if len(result) >= abs(idx):
            result[idx]["stress"] = 1
        elif result:
            result[-1]["stress"] = 1
    for syl in result:
        del syl["_span"]
    return result


class SpanishG2P(Phonemizer):
    @property
    def language(self) -> str:
        return "es"

    @property
    def language_name(self) -> str:
        return "Spanish (rule-based reference)"

    def phonemize(self, text: str) -> List[Dict]:
        out = []
        for word_index, word in enumerate(
                re.findall(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]+", text.lower())):
            if word == "y":
                # The conjunction is a vowel, and unstressed.
                syllables = [{"graphemes": "y", "phonemes": ["I"],
                              "stress": 0}]
            else:
                syllables = _es_syllabify(word)
            for syl in syllables:
                syl["word"] = word
                syl["word_index"] = word_index
                out.append(syl)
        return out


SUPPORTED_LANGUAGES: Dict[str, Phonemizer] = {
    "en": EnglishG2P(),
    "es": SpanishG2P(),
}


def phonemize(text: str, language: str = "en") -> List[Dict]:
    """Phonemize text in a supported language. Raises for the rest: no
    silent fallback, no fake pronunciation."""
    try:
        engine = SUPPORTED_LANGUAGES[language]
    except KeyError:
        raise ValueError(
            f"language {language!r} not supported. Supported: {sorted(SUPPORTED_LANGUAGES)}")
    return engine.phonemize(text)
