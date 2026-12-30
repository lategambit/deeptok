"""Piper, https://github.com/OHF-Voice/piper1-gpl: a free voice that runs on your own computer.

The first run downloads the voice (about 60 MB) from Hugging Face into ~/.cache/deeptok/piper. Only the two
default voices are downloaded, because their checksums are known. Other voices work if you put them there.
Piper reports no word times; voice.py estimates them from the length of the words.
"""
from __future__ import annotations

import io
import os
import re
import wave
from pathlib import Path

from .. import DeeptokError, downloads
from ..markup import comma_pause, plain, translate
from .base import Speech, spoken

NAME, PAID, KEY = "piper", False, None
DEFAULTS = {"voice_id": "", "speed": 1.0}
# Both were trained on free recordings: LJ Speech is public domain, Thorsten-Voice is CC0.
VOICES = {"en": "en_US-ljspeech-medium", "de": "de_DE-thorsten-medium"}
_LOADED: dict = {}


def voices_dir() -> Path:
    return Path(os.environ.get("DEEPTOK_PIPER_DIR") or downloads.cache_dir() / "piper")


def _name(voice: dict) -> str:
    name = voice["voice_id"] or VOICES.get(voice["language"])
    if not name:
        raise DeeptokError(f"piper: no default voice for language {voice['language']!r}. Pick one from "
                           "https://huggingface.co/rhasspy/piper-voices and set it as voice_id, "
                           "for example fr_FR-siwis-medium. Check its licence in the MODEL_CARD.")
    # The name becomes part of a file path, and script.json may come from somebody else.
    if not re.fullmatch(r"[a-z]{2,3}_[A-Z]{2}-[A-Za-z0-9_]+-(x_low|low|medium|high)", str(name)):
        raise DeeptokError(f"piper: {name!r} is not a voice name. It looks like en_US-ljspeech-medium.")
    return name


def _load(name: str):
    if name in _LOADED:
        return _LOADED[name]
    try:
        from piper import PiperVoice
    except ImportError as e:
        raise DeeptokError("Piper is not installed. Run: python -m pip install -r requirements.txt") from e
    model = voices_dir() / f"{name}.onnx"
    if name in downloads.PIPER:
        for item in downloads.PIPER[name]:
            downloads.fetch(item, voices_dir())
    elif not (model.is_file() and model.with_name(model.name + ".json").is_file()):
        raise DeeptokError(f"piper: Deeptok downloads only voices whose checksum it knows: {', '.join(downloads.PIPER)}. "
                           f"To use {name}, download {model.name} and {model.name}.json yourself from "
                           f"https://huggingface.co/rhasspy/piper-voices into {model.parent}")
    _LOADED[name] = PiperVoice.load(str(model))
    return _LOADED[name]


def provider_text(text: str, voice: dict) -> str:
    return translate(spoken(text, voice), language=voice["language"], emphasis=plain,
                     pause=lambda _n, before: comma_pause(before))


def synthesize(text: str, voice: dict, before: str = "", after: str = "") -> Speech:
    engine = _load(_name(voice))
    from piper import SynthesisConfig
    sent = provider_text(text, voice)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        engine.synthesize_wav(sent, w, syn_config=SynthesisConfig(length_scale=1 / float(voice["speed"])))
    return Speech(buffer.getvalue(), None, len(sent), sent)


def list_voices(voice: dict, language: str) -> list[dict]:
    raise DeeptokError("Piper voices are listed at https://huggingface.co/rhasspy/piper-voices "
                       "(listen: https://rhasspy.github.io/piper-samples).")
