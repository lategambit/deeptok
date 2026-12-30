import pytest

from deeptok import listen
from deeptok.listen import align, expected_words, normalise

GOOD = {"word_errors": 0.03, "loudness": -16.2, "true_peak": -1.5, "tempo": 2.3, "unplanned_silences": []}


@pytest.mark.parametrize("language, raw, expected", [
    ("en", "It's 5% of $20, isn't it?", "its five percent of dollars twenty isnt it"),
    ("en", "439,804 km", "four hundred thirtynine thousand eight hundred four km"),
    ("en", "in 1989", "in nineteen eightynine"),
    ("en", "two hundred and five", "two hundred five"),
    ("de", "45 Mio. €", "fünfundvierzig millionen euro"),
    ("de", "2,6 Wörter z. B. eine Straße", "zwei komma sechs wörter zum beispiel ein strasse"),
    ("de", "im Jahr 1989", "im jahr neunzehnhundertneunundachtzig"),
    ("fr", "Déjà vu !", "déjà vu"),
])
def test_normalise(language, raw, expected):
    assert normalise(raw, language) == expected


@pytest.mark.parametrize("text, language, words", [
    ("0", "en", "zero"), ("1,000,001", "en", "one million one"), ("2005", "en", "two thousand five"),
    ("1905", "en", "nineteen ohfive"), ("2024", "en", "twenty twentyfour"), ("0.05", "en", "zero point zero five"),
    ("1.000.000", "de", "ein million"), ("401.000", "de", "vierhunderteintausend"), ("121", "de", "einhunderteinundzwanzig"),
    ("1200", "de", "zwölfhundert"), ("2024", "de", "zweitausendvierundzwanzig"), ("9" * 20, "en", "9" * 20),
])
def test_numbers_as_words(text, language, words):
    assert normalise(text, language) == words


def test_expected_words_accept_both_spellings():
    words, alternatives = expected_words(["Barcelona|Barsselona / *paid* 45|forty_five."], "en")
    assert words == ["barsselona", "paid", "forty", "five"]
    assert alternatives[0] == {"barcelona"} and alternatives[1] == frozenset()
    assert align(words, ["barcelona", "paid", "forty", "five"], alternatives) == (0, [])


def test_align_names_the_differences():
    assert align("the value of the best choice".split(), "the value the best choices".split()) == (2, [
        {"kind": "missing", "expected": "of", "heard": None},
        {"kind": "replaced", "expected": "choice", "heard": "choices"}])
    assert align(["a"], ["a", "b"]) == (1, [{"kind": "extra", "expected": None, "heard": "b"}])
    assert align(["ice", "cream"], ["icecream"]) == (0, [])
    assert align([], []) == (0, [])


def test_tempo_ignores_long_pauses():
    words = [(0.0, 0.5), (0.5, 1.0), (3.0, 3.5), (3.5, 4.0)]
    assert listen.tempo(words, []) == 1.0
    assert listen.tempo(words, [(1.0, 2.0)]) == 2.0
    assert listen.tempo([], []) == 0.0


def test_unplanned_silences():
    timing = {"scenes": [{"pause_after": 2.6, "end": 12.6, "sentences": [{"end": 10.0}]},
                         {"pause_after": 0.0, "end": 20.0, "sentences": [{"end": 20.0}]}]}
    assert listen.unplanned([(9.8, 3.1), (15.0, 1.5)], timing) == [(15.0, 1.5)]


def test_judge():
    assert listen.judge(GOOD, "en") == []
    assert listen.judge({**GOOD, "loudness": None}, "en")
    bad = {"word_errors": 0.2, "loudness": -25.0, "true_peak": 0.1, "tempo": 5.0, "unplanned_silences": [(3.0, 2.0)]}
    assert len(listen.judge(bad, "en")) == 5
