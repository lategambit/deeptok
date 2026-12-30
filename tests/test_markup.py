import pytest

from deeptok import markup


def test_split_tokens_shown_and_spoken():
    assert markup.split_tokens("Now 45|forty_five million. / *Not* less|lesss.") == [
        ("Now", "Now"), ("45", "forty five"), ("million.", "million."), ("Not", "*Not*"), ("less.", "lesss.")]


def test_closing_brackets_and_quotes_stay_in_the_captions():
    assert markup.shown_text('(Barcelona|Barsselona) and "Oslo|Osslo".') == '(Barcelona) and "Oslo".'


def test_resolve_tokens_keeps_markup_and_punctuation():
    assert markup.resolve_tokens("*45|forty* goals") == "*forty* goals"
    assert markup.resolve_tokens("(Barcelona|Barsselona)") == "(Barsselona)"
    assert markup.resolve_tokens("*Barcelona*|Barsselona, then") == "*Barsselona*, then"


def test_lexicon_whole_words_longest_first_single_pass():
    lexicon = {"York": "Jork", "New York": "Nu York"}
    assert markup.apply_lexicon("New York, York, Yorkshire", lexicon) == "Nu York, Jork, Yorkshire"


def test_plain_text():
    assert markup.plain_text("That is *not* / free. / Is it?", "en") == "That is not, free. Is it?"
    assert markup.plain_text("/ Hello", "en") == "Hello"
    assert markup.plain_text("Take 5 * 3 and a *typo", "en") == "Take 5 times 3 and a typo"
    assert markup.plain_text("Nimm 5 * 3", "de") == "Nimm 5 mal 3"


@pytest.mark.parametrize("language, expected", [
    ("en", "With 3 meters per second, 1 over 2 of season 2014 15 and or 5 kilometers per hour"),
    ("de", "With 3 Meter pro Sekunde, 1 durch 2 of season 2014 15 and or 5 Kilometer pro Stunde"),
])
def test_without_slashes(language, expected):
    text = "With 3 m/s, 1/2 of season 2014/15 and/or 5 km/h"
    assert markup.without_slashes(language)(text) == expected


def test_count_characters_ignores_tags():
    assert markup.count_characters('Hello <break time="400ms"/> you') == len("Hello  you") + 1
    assert markup.count_characters("A &amp; B") == 5
