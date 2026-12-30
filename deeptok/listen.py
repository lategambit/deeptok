"""Listening check: does a machine understand what the voice says, and is the loudness right?

    word errors    share of words that differ between the script and a Whisper transcript (0 = perfect)
    loudness       integrated loudness (target -16 LUFS) and true peak (at most -1 dBTP)
    long silences  pauses above 1.2 s; only those planned with "pause_after" are allowed
    tempo          spoken words per second without the long pauses

Whisper does NOT get the script as a hint. Otherwise it would hear what it is supposed to read, and
swallowed words would go unnoticed.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from . import DeeptokError, audio, downloads, numbers

WHISPER_RATE = 16000
LIMITS = {"word_errors": 0.08, "loudness": -16.0, "loudness_tolerance": 1.5, "true_peak": -1.0, "silence": 1.2}
TEMPO = {"de": (1.8, 2.8)}       # words per second; German words are longer
TEMPO_DEFAULT = (1.8, 3.4)

_ABBREVIATIONS = {
    "de": [(r"(?<!\w)Mio(?:\.|(?!\w))", "Millionen"), (r"(?<!\w)Mrd(?:\.|(?!\w))", "Milliarden"),
           (r"(?<!\w)z\.\s?B\.", "zum Beispiel"), (r"(?<!\w)d\.\s?h\.", "das heißt"),
           (r"(?<!\w)bzw\.", "beziehungsweise"), (r"(?<!\w)usw\.", "und so weiter"), (r"(?<!\w)ca\.", "circa"),
           (r"%", "Prozent"), (r"€", "Euro"), (r"\$", "Dollar"), (r"°C", "Grad Celsius"), (r"&", "und")],
    "en": [(r"(?<!\w)e\.\s?g\.", "for example"), (r"(?<!\w)i\.\s?e\.", "that is"), (r"(?<!\w)vs\.?(?!\w)", "versus"),
           (r"%", "percent"), (r"€", "euros"), (r"\$", "dollars"), (r"°C", "degrees Celsius"), (r"&", "and")],
}
# Numbers with thousands separators and decimals, as each language writes them.
_NUMBER = {"de": re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?(?!\d)|\d+(?:,\d+)?"),
           "en": re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:\.\d+)?")}


def _number_as_words(raw: str, language: str) -> str:
    digits = raw.replace(".", "").replace(",", ".") if language == "de" else raw.replace(",", "")
    try:
        if "." in digits:
            return numbers.decimal(*digits.split("."), language)
        value = int(digits)
        # Four digits without a separator are usually a year: "1989" -> "nineteen eighty-nine".
        year = raw.isdigit() and 1100 <= value <= (1999 if language == "de" else 2099)
        return (numbers.year if year else numbers.cardinal)(value, language)
    except ValueError:                       # too large: the digits stay
        return raw


def normalise(text: str, language: str = "en") -> str:
    """Brings script and transcript into the same form, so that only real mistakes count."""
    text = unicodedata.normalize("NFC", text)
    for pattern, word in _ABBREVIATIONS.get(language, []):
        text = re.sub(pattern, f" {word} ", text, flags=re.IGNORECASE)
    if language in _NUMBER:
        text = _NUMBER[language].sub(lambda m: f" {_number_as_words(m.group(), language)} ", text)
    text = re.sub(r"(?<=[^\W\d_])-(?=[^\W\d_])", "", text)       # hyphens inside words
    text = re.sub(r"['’`´]", "", text)                           # it's -> its
    text = re.sub(r"[^\w\s]|_", " ", text).casefold()
    if language == "de":                                         # Whisper writes "1" for ein, eine, eins ...
        text = re.sub(r"\bein(?:s|e|en|em|er|es)\b", "ein", text)
    if language == "en":                                         # "two hundred and five" == "two hundred five"
        text = re.sub(r"\b(hundred|thousand|million)\s+and\s+", r"\1 ", text)
    return " ".join(text.split())


def expected_words(sentences: list[str], language: str) -> tuple[list[str], list[frozenset]]:
    """The spoken words, and for each word the spellings that also count as right.

    For "Barcelona|Barsselona" the voice says "barsselona", but Whisper writes "barcelona" if it
    understood the name. That is exactly what we want to know, so both count.
    """
    words: list[str] = []
    alternatives: list[frozenset] = []
    buffer: list[str] = []

    def flush() -> None:
        for word in normalise(" ".join(buffer), language).split():
            words.append(word)
            alternatives.append(frozenset())
        buffer.clear()

    for token in " ".join(sentences).split():
        if token == "/":
            continue
        if "|" not in token:
            buffer.append(token.replace("*", ""))
            continue
        flush()
        shown, spoken = token.replace("*", "").split("|", 1)
        said, seen = normalise(spoken.replace("_", " "), language).split(), normalise(shown, language).split()
        for word in said:
            words.append(word)
            alternatives.append(frozenset(seen) if len(said) == len(seen) == 1 else frozenset())
    flush()
    return words, alternatives


def align(expected: list[str], heard: list[str], alternatives: list[frozenset] | None = None) -> tuple[int, list[dict]]:
    """Levenshtein distance on words, plus the list of differences.

    distance[i][j] is the smallest number of changes that turns the first i expected words into the
    first j heard words. Replacing, dropping and adding a word cost 1 each. A different word boundary
    ("ice cream" and "icecream") is free: that is spelling, not a mistake of the voice.
    """
    alternatives = alternatives or [frozenset()] * len(expected)
    n, m = len(expected), len(heard)
    distance = [[0] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i == j == 0:
                continue
            ways = []
            if i and j:
                same = expected[i - 1] == heard[j - 1] or heard[j - 1] in alternatives[i - 1]
                ways.append((distance[i - 1][j - 1] + (not same), i - 1, j - 1, "same" if same else "replaced"))
            if i:
                ways.append((distance[i - 1][j] + 1, i - 1, j, "missing"))
            if j:
                ways.append((distance[i][j - 1] + 1, i, j - 1, "extra"))
            for a, b in ((2, 1), (1, 2), (2, 2)):
                if i >= a and j >= b and "".join(expected[i - a:i]) == "".join(heard[j - b:j]):
                    ways.append((distance[i - a][j - b], i - a, j - b, "joined"))
            best = min(ways, key=lambda w: w[0])
            distance[i][j], back[i][j] = best[0], best[1:]
    differences = []
    i, j = n, m
    while i or j:
        pi, pj, kind = back[i][j]
        if kind in ("replaced", "missing", "extra"):
            differences.append({"kind": kind, "expected": expected[i - 1] if kind != "extra" else None,
                                "heard": heard[j - 1] if kind != "missing" else None})
        i, j = pi, pj
    return distance[n][m], differences[::-1]


# --- Measurements -----------------------------------------------------------------------------

def _value(match: re.Match | None) -> float | None:
    return None if match is None or "inf" in match.group(1) else float(match.group(1))


def loudness(path: Path) -> tuple[float | None, float | None]:
    """(integrated loudness in LUFS, true peak in dBTP)"""
    log = audio.ffmpeg("-i", str(path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-").stderr.decode(errors="replace")
    summary = log[log.rfind("Summary:"):] if "Summary:" in log else ""
    return (_value(re.search(r"I:\s+(-?[\d.]+|-?inf)\s+LUFS", summary)),
            _value(re.search(r"Peak:\s+(-?[\d.]+|-?inf)\s+dBFS", summary)))


def silences(path: Path, minimum: float, duration: float) -> list[tuple[float, float]]:
    """All parts below -35 dB that last longer than `minimum`, as (start, length)."""
    log = audio.ffmpeg("-i", str(path), "-af", f"silencedetect=noise=-35dB:d={minimum}", "-f", "null", "-").stderr
    found, start = [], None
    for line in log.decode(errors="replace").splitlines():
        if m := re.search(r"silence_start:\s*(-?[\d.]+)", line):
            start = max(0.0, float(m.group(1)))
        elif (m := re.search(r"silence_end:\s*([\d.]+)", line)) and start is not None:
            found.append((round(start, 2), round(float(m.group(1)) - start, 2)))
            start = None
    if start is not None:
        found.append((round(start, 2), round(duration - start, 2)))
    return found


def unplanned(found: list[tuple[float, float]], timing: dict) -> list[tuple[float, float]]:
    """Long silences that do not lie in a planned pause of timing.json."""
    planned = [(s["sentences"][-1]["end"], s["end"]) for s in timing["scenes"] if s["pause_after"]]
    # The recording fades out before the planned pause and the next scene starts a little later.
    return [(start, length) for start, length in found
            if not any(a - 0.6 <= start and start + length <= b + 0.8 for a, b in planned)]


def transcribe(path: Path, language: str, model: str) -> tuple[str, list[tuple[float, float]]]:
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise DeeptokError("The listening check needs faster-whisper. Run: "
                           "python -m pip install -r requirements-check.txt") from e
    if model == "small":
        folder = downloads.cache_dir() / "whisper-small"
        for item in downloads.WHISPER_SMALL:
            downloads.fetch(item, folder)
    else:
        folder = Path(model)
        if not (folder / "model.bin").is_file():
            raise DeeptokError(f"--model must be \"small\" or a folder with a faster-whisper model, not {model!r}")
    # FFmpeg decodes the file, because faster-whisper's own decoder breaks with some PyAV versions.
    raw = audio.ffmpeg("-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(WHISPER_RATE), "-").stdout
    segments, _ = WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True).transcribe(
        np.frombuffer(raw, dtype=np.float32), language=language, word_timestamps=True, beam_size=5,
        condition_on_previous_text=False)          # keeps Whisper from repeating itself
    texts, words = [], []
    for segment in segments:
        texts.append(segment.text.strip())
        words += [(float(w.start), float(w.end)) for w in segment.words or []]
    return " ".join(texts), words


def tempo(words: list[tuple[float, float]], pauses: list[tuple[float, float]]) -> float:
    if not words:
        return 0.0
    first, last = words[0][0], words[-1][1]
    paused = sum(max(0.0, min(s + d, last) - max(s, first)) for s, d in pauses)
    spoken = last - first - paused
    return round(len(words) / spoken, 2) if spoken > 0 else 0.0


def check(script: dict, timing: dict, voice_track: Path, model: str = "small") -> dict:
    language = script["language"]
    transcript, times = transcribe(voice_track, language, model)
    expected, alternatives = expected_words([s for scene in script["scenes"] for s in scene["sentences"]], language)
    errors, differences = align(expected, normalise(transcript, language).split(), alternatives)
    lufs, peak = loudness(voice_track)
    found = silences(voice_track, LIMITS["silence"], timing["duration"])
    result = {"word_errors": round(min(1.0, errors / max(1, len(expected))), 3), "loudness": lufs, "true_peak": peak,
              "tempo": tempo(times, found), "unplanned_silences": unplanned(found, timing),
              "differences": differences, "transcript": transcript}
    return {**result, "problems": judge(result, language)}


def judge(result: dict, language: str) -> list[str]:
    problems = []
    if result["word_errors"] > LIMITS["word_errors"]:
        problems.append(f"{result['word_errors']:.0%} of the words differ (limit {LIMITS['word_errors']:.0%})")
    if result["loudness"] is None or abs(result["loudness"] - LIMITS["loudness"]) > LIMITS["loudness_tolerance"]:
        problems.append(f"loudness {result['loudness']} LUFS, target {LIMITS['loudness']:.0f} ± {LIMITS['loudness_tolerance']}")
    if result["true_peak"] is not None and result["true_peak"] > LIMITS["true_peak"]:
        problems.append(f"true peak {result['true_peak']} dBTP, limit {LIMITS['true_peak']:.0f}")
    if result["unplanned_silences"]:
        problems.append("unplanned silence at " + ", ".join(f"{s} s ({d} s long)" for s, d in result["unplanned_silences"]))
    low, high = TEMPO.get(language, TEMPO_DEFAULT)
    if not low <= result["tempo"] <= high:
        problems.append(f"tempo {result['tempo']} words per second, usual are {low} to {high}")
    return problems
