"""No voice at all: silence as long as a speaker would need. For layout work and for the tests."""
from __future__ import annotations

from ..audio import RATE, pcm_to_wav, silence
from ..markup import comma_pause, plain, translate
from .base import Speech, spoken

NAME, PAID, KEY = "silent", False, None
DEFAULTS = {"characters_per_second": 15.0}


def provider_text(text: str, voice: dict) -> str:
    return translate(spoken(text, voice), language=voice["language"], emphasis=plain,
                     pause=lambda _n, before: comma_pause(before))


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    sent = provider_text(text, voice)
    pcm = silence(max(0.6, len(sent) / float(voice["characters_per_second"])) + 0.15)
    return Speech(pcm_to_wav(pcm, RATE), None, len(sent), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    return []
