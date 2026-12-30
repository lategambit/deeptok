"""Pronunciation and markup for spoken sentences.

    Barcelona|Barsselona   captions show the left side, the voice says the right side
    45|forty_five          "_" stands for a space on the spoken side
    *not*                  emphasis
    /                      a short pause (with a space on both sides)

Every speech service understands something else, so each provider translates the markup with its own
rules. The mechanics are in translate().
"""
from __future__ import annotations

import html
import itertools
import re
from typing import Callable

PUNCTUATION = ".,;:!?…\"'„“”‚‘’«»()[]–—"


# --- "shown|spoken" -------------------------------------------------------------------------

def split_tokens(sentence: str) -> list[tuple[str, str]]:
    """'344|three_hundred goals.' -> [('344', 'three hundred'), ('goals.', 'goals.')]

    Markup is removed from the shown side. Pauses belong to no word and are dropped here.
    """
    pairs = []
    for token in sentence.split():
        if token == "/":
            continue
        shown, _, spoken = token.partition("|")
        spoken = (spoken or shown).replace("_", " ") if "|" in token else shown
        shown = shown.replace("*", "")
        # Punctuation after the spoken side belongs to the shown side as well.
        tail = re.search(r"[.,;:!?…\"”“’')\]]*$", spoken.replace("*", "")).group()
        if tail and not shown.endswith(tail):
            shown += tail
        pairs.append((shown, spoken))
    return pairs


def shown_text(sentence: str) -> str:
    return " ".join(shown for shown, _ in split_tokens(sentence))


def resolve_tokens(text: str) -> str:
    """Keeps the spoken side of every "shown|spoken" token. Markup around it survives."""
    parts = re.split(r"(\s+)", text)
    for i, token in enumerate(parts):
        if "|" not in token:
            continue
        prefix = re.match(r"^[*„\"'‚(\[]*", token).group()
        shown, spoken = token[len(prefix):].split("|", 1)
        spoken = spoken.replace("_", " ")
        # "*Barcelona*|Barsselona": the closing star hangs on the shown side but belongs to the
        # emphasis, so it moves to the spoken side, in front of any punctuation.
        if shown.endswith("*") and "*" not in spoken:
            core, tail = re.fullmatch(r"(.*?)([.,;:!?…\"“”'»)\]]*)", spoken).groups()
            spoken = f"{core}*{tail}"
        parts[i] = prefix + spoken
    return "".join(parts)


def apply_lexicon(text: str, lexicon: dict[str, str] | None) -> str:
    """Replaces whole words, longest entry first, in a single pass. Case matters."""
    if not lexicon:
        return text
    words = "|".join(re.escape(w) for w in sorted(lexicon, key=len, reverse=True))
    return re.sub(rf"(?<!\w)(?:{words})(?!\w)", lambda m: lexicon[m.group(0)], text)


# --- Emphasis and pauses ----------------------------------------------------------------------

# "*word*" or "*two words*": no space right after the opening and before the closing star.
_EMPHASIS = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]*?[^*\s])\*(?![\w*])")
# A "/" is a pause only with a space (or the end) behind it: "km/h" and "1/2" are not pauses.
_PAUSE = re.compile(r"(?:(?<=[\s.,;:!?…])|^)/(?=\s|$)")

_UNITS = {
    "de": {"km/h": "Kilometer pro Stunde", "km/s": "Kilometer pro Sekunde",
           "m/s²": "Meter pro Quadratsekunde", "m/s": "Meter pro Sekunde",
           "kg/m³": "Kilogramm pro Kubikmeter", "g/cm³": "Gramm pro Kubikzentimeter"},
    "en": {"km/h": "kilometers per hour", "km/s": "kilometers per second",
           "m/s²": "meters per second squared", "m/s": "meters per second",
           "kg/m³": "kilograms per cubic meter", "g/cm³": "grams per cubic centimeter"},
}
_FRACTION = {"de": "durch", "en": "over"}
_TIMES = {"de": "mal", "en": "times"}


def upper(word: str) -> str:
    """ElevenLabs v4 and Inworld TTS-2 read capital letters as emphasis."""
    return word.upper()


def plain(word: str) -> str:
    return word


def comma_pause(before: str) -> str:
    """For services without a pause tag: a comma, unless there is punctuation already."""
    return "" if re.search(r"[.,;:!?…]\s*$", before) else ","


def without_slashes(language: str) -> Callable[[str], str]:
    """ElevenLabs v4 and Inworld read text between two slashes as phonetic spelling (IPA).
    So units are written out, 1/2 becomes "1 over 2", and any other slash becomes a space."""
    units = _UNITS.get(language, {})

    def replace(text: str) -> str:
        if units:
            pattern = "|".join(re.escape(u) for u in sorted(units, key=len, reverse=True))
            text = re.sub(rf"(?<![^\W\d_])(?:{pattern})(?![\w²³/])", lambda m: units[m.group(0)], text)
        text = re.sub(r"\b(\d{4})/(\d{2})\b", r"\1 \2", text)          # season 2014/15
        text = re.sub(r"(?<=\d)\s*/\s*(?=\d)", f" {_FRACTION.get(language, ' ')} ", text)
        return re.sub(r"\s*/\s*", " ", text)
    return replace


def translate(text: str, *, language: str, emphasis: Callable[[str], str],
              pause: Callable[[int, str], str], slashes: Callable[[str], str] | None = None) -> str:
    """Translates the markup for one service.

    emphasis(word)        replacement for *word*
    pause(number, before) replacement for "/". number counts from 0, before is the text so far.
    slashes(piece)        handles the other "/" between two pauses, so that our own tags stay intact
    """
    text = _EMPHASIS.sub(lambda m: emphasis(m.group(1)), text)
    # Remaining stars: a multiplication sign between numbers, otherwise a typo. None is sent as is.
    text = re.sub(r"(?<=\d)\s*\*\s*(?=\d)", f" {_TIMES.get(language, 'x')} ", text).replace("*", "")
    counter = itertools.count()
    pieces = _PAUSE.split(text)
    if slashes:
        pieces = [slashes(p) for p in pieces]
    result = pieces[0]
    for piece in pieces[1:]:
        mark = pause(next(counter), result) if result.strip() else ""   # no pause at the very start
        result = result.rstrip() + mark + " " + piece.lstrip()
    result = re.sub(r"[ \t]{2,}", " ", result)
    return re.sub(r" +([,.;:!?])", r"\1", result).strip()


def plain_text(text: str, language: str) -> str:
    """The spoken words without markup."""
    return translate(resolve_tokens(text), language=language, emphasis=plain,
                     pause=lambda _n, before: comma_pause(before))


def count_characters(text: str) -> int:
    """Characters a service charges for: text without tags, each pause counts as one."""
    pauses = len(re.findall(r"<break\b", text))
    return len(html.unescape(re.sub(r"<[^>]+>", "", text))) + pauses
