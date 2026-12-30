"""What the provider modules share."""
from __future__ import annotations

import base64
from dataclasses import dataclass

from .. import DeeptokError
from ..markup import PUNCTUATION, apply_lexicon, resolve_tokens


@dataclass
class Speech:
    """audio is a complete WAV or MP3 file. words is a list of {"word", "start", "end"} in seconds,
    or None if the service does not measure words. characters is what the service charges for."""
    audio: bytes
    words: list[dict] | None
    characters: int
    sent: str


def spoken(text: str, voice: dict) -> str:
    """Resolves "shown|spoken" first, then the lexicon of this voice. The markup stays."""
    return apply_lexicon(resolve_tokens(text), voice.get("lexicon"))


def voice_id(voice: dict) -> str:
    value = str(voice.get("voice_id") or "").strip()
    if not value:
        name = voice["provider"]
        raise DeeptokError(
            f'{name}: no voice chosen. List the voices with `python -m deeptok voices {name} --language '
            f'{voice["language"]}` and put the id into script.json: "voice": {{"provider": "{name}", '
            f'"voice_id": "..."}}')
    return value


def check_length(length: int, limit: int, provider: str) -> None:
    if length > limit:
        raise DeeptokError(f"{provider}: a sentence has {length} characters, the limit is {limit}. "
                           "Split it into two sentences.")


def words_from_characters(characters: list[str], starts: list[float], ends: list[float]) -> list[dict]:
    """Groups character times (ElevenLabs) into word times."""
    words: list[dict] = []
    buffer: list[tuple[str, float, float]] = []

    def close() -> None:
        if buffer:
            word = "".join(c for c, _, _ in buffer).strip(PUNCTUATION)
            if word:
                words.append({"word": word, "start": round(buffer[0][1], 3), "end": round(buffer[-1][2], 3)})
        buffer.clear()

    for c, start, end in zip(characters, starts, ends):
        if c.isspace():
            close()
        else:
            buffer.append((c, float(start), float(end)))
    close()
    return words


def words_from_lists(words: list[str], starts: list[float], ends: list[float]) -> list[dict]:
    """Parallel lists (Inworld, Cartesia). Some services report tags such as <break/> as words."""
    result = []
    for word, start, end in zip(words, starts, ends):
        core = word.strip().strip(PUNCTUATION)
        if core and not core.startswith("<"):
            result.append({"word": core, "start": round(float(start), 3), "end": round(float(end), 3)})
    return result


def b64(text: str) -> bytes:
    return base64.b64decode(text)
