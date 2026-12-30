"""Numbers as English and German words, for the listening check."""
from __future__ import annotations

_EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
       "seventeen eighteen nineteen").split()
_EN_TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()
_DE = ("null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn "
       "siebzehn achtzehn neunzehn").split()
_DE_TENS = "- - zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig".split()
_LARGE = {"en": [(10**12, "trillion", "trillion"), (10**9, "billion", "billion"), (10**6, "million", "million")],
          "de": [(10**12, "Billion", "Billionen"), (10**9, "Milliarde", "Milliarden"), (10**6, "Million", "Millionen")]}
LIMIT = 10**15


def _english(n: int) -> str:
    """0 to 999,999"""
    if n < 20:
        return _EN[n]
    if n < 100:
        return _EN_TENS[n // 10] + (f"-{_EN[n % 10]}" if n % 10 else "")
    size, name = (100, "hundred") if n < 1000 else (1000, "thousand")
    return f"{_english(n // size)} {name}" + (f" {_english(n % size)}" if n % size else "")


def _german(n: int) -> str:
    """0 to 999,999, written as one word"""
    if n < 20:
        return _DE[n]
    if n < 100:
        one = {0: "", 1: "einund"}.get(n % 10, f"{_DE[n % 10]}und")
        return one + _DE_TENS[n // 10]
    size, name = (100, "hundert") if n < 1000 else (1000, "tausend")
    count = _german(n // size)
    if count.endswith("eins"):
        count = count[:-1]                       # einhundert, einhunderteintausend
    return count + name + (_german(n % size) if n % size else "")


def cardinal(n: int, language: str) -> str:
    """Raises ValueError outside of 0 to LIMIT."""
    if not 0 <= n < LIMIT:
        raise ValueError(n)
    small = _english if language == "en" else _german
    parts = []
    for size, one, many in _LARGE[language]:
        count, n = divmod(n, size)
        if count:
            word = "eine" if language == "de" and count == 1 else small(count)
            parts.append(f"{word} {one if count == 1 else many}")
    if n or not parts:
        parts.append(small(n))
    return " ".join(parts)


def year(n: int, language: str) -> str:
    """1100 to 2099: nineteen eighty-nine, neunzehnhundertneunundachtzig"""
    century, rest = divmod(n, 100)
    if n % 1000 < 10 and n >= 2000 or language == "de" and n >= 2000:
        return cardinal(n, language)
    if language == "de":
        return f"{_german(century)}hundert" + (_german(rest) if rest else "")
    return f"{_english(century)} " + ("hundred" if not rest else f"oh-{_EN[rest]}" if rest < 10 else _english(rest))


def decimal(whole: str, fraction: str, language: str) -> str:
    """The digits after the point are read one by one."""
    names, point = (_EN, "point") if language == "en" else (_DE, "Komma")
    return " ".join([cardinal(int(whole), language), point, *(names[int(d)] for d in fraction)])
