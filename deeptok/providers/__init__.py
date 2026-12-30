"""One interface for all speech services.

Every provider module has:
    NAME, PAID, KEY       its name, whether it costs money, the environment variable for its key
    DEFAULTS              settings that script.json can override in "voice"
    provider_text(text, voice)                        the sentence as the service receives it
    synthesize(text, voice, before, after) -> Speech
    list_voices(voice, language) -> [{"id", "name", "gender"}]      (free of charge)
"""
from __future__ import annotations

from types import ModuleType

from .. import DeeptokError
from . import azure, cartesia, elevenlabs, inworld, piper, silent
from .base import Speech

PROVIDERS: dict[str, ModuleType] = {m.NAME: m for m in (piper, elevenlabs, inworld, cartesia, azure, silent)}

__all__ = ["PROVIDERS", "Speech", "get", "settings"]


def get(name: str) -> ModuleType:
    try:
        return PROVIDERS[name]
    except (KeyError, TypeError):
        raise DeeptokError(f"Unknown voice provider {name!r}. Known: {', '.join(PROVIDERS)}") from None


LIMITS = {"speed": (0.25, 4), "characters_per_second": (1, 100), "timeout": (1, 3600)}


def _check_setting(name: str, value, default) -> None:
    """A setting must have the same type as its default. Where the default is null, it is a number."""
    number = type(value) in (int, float) and 0 <= value <= 1_000_000
    if name == "lexicon":
        ok = isinstance(value, dict) and all(k and isinstance(v, str) for k, v in value.items())
        wanted = 'an object such as {"Barcelona": "Barsselona"}'
    elif name in LIMITS:                             # tiny values would ask for hours of audio
        low, high = LIMITS[name]
        ok = (number and low <= value <= high) or (value is None and default is None and name == "speed")
        wanted = f"a number from {low} to {high}"
    elif isinstance(default, bool):
        ok, wanted = isinstance(value, bool), "true or false"
    elif isinstance(default, str) or name == "provider":
        ok, wanted = isinstance(value, str), "text in quotation marks"
    else:
        ok, wanted = number or (value is None and default is None), "a number from 0 to 1000000"
    if not ok:
        raise DeeptokError(f'voice: "{name}" must be {wanted}')


def settings(voice: dict, language: str) -> dict:
    """The provider's defaults plus the "voice" part of script.json."""
    module = get(voice.get("provider", "piper"))
    unknown = set(voice) - set(module.DEFAULTS) - {"provider", "lexicon", "timeout"}
    if unknown:
        raise DeeptokError(f"Unknown voice setting for {module.NAME}: {', '.join(sorted(unknown))}. "
                           f"Known: {', '.join(sorted({*module.DEFAULTS, 'lexicon', 'timeout'}))}")
    for name, value in voice.items():
        _check_setting(name, value, module.DEFAULTS.get(name))
    return {**module.DEFAULTS, "language": language, **voice, "provider": module.NAME}
